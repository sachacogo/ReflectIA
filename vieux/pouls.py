import argparse
import math
import subprocess
import sys
import time
from collections import deque

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

MODELE_VISAGE = "face_landmarker.task"

FRONT_CENTRE, JOUE_GAUCHE, JOUE_DROITE = 151, 234, 454
CENTRE_JOUE_G, CENTRE_JOUE_D = 50, 280
TAILLE_FRONT, TAILLE_JOUE = 0.30, 0.16

FPS_CIBLE = 30.0
BPM_MIN, BPM_MAX = 42.0, 240.0
DETECTION_CHAQUE_N = 1
EXPOSITION_MAX = 320

POLICE = cv2.FONT_HERSHEY_SIMPLEX
BLANC, GRIS, VERT, ORANGE = (235, 235, 235), (130, 130, 130), (120, 220, 150), (60, 170, 240)


def _v4l2(peripherique, *reglages):
    for r in reglages:
        subprocess.run(["v4l2-ctl", "-d", peripherique, "--set-ctrl", r],
                       capture_output=True)


def _lire_v4l2(peripherique, nom):
    r = subprocess.run(["v4l2-ctl", "-d", peripherique, "--get-ctrl", nom],
                       capture_output=True, text=True)
    try:
        return int(r.stdout.split(":")[1])
    except (IndexError, ValueError):
        return None


def calibre_exposition(cap, peripherique):
    _v4l2(peripherique, "power_line_frequency=1",
          "exposure_dynamic_framerate=0", "auto_exposure=3",
          "white_balance_automatic=1")
    debut = time.monotonic()
    while time.monotonic() - debut < 1.5:
        cap.read()
    expo = _lire_v4l2(peripherique, "exposure_time_absolute")
    blancs = _lire_v4l2(peripherique, "white_balance_temperature")
    expo = min(expo, EXPOSITION_MAX) if expo else EXPOSITION_MAX
    reglages = ["auto_exposure=1", f"exposure_time_absolute={expo}",
                "white_balance_automatic=0"]
    if blancs:
        reglages.append(f"white_balance_temperature={blancs}")
    _v4l2(peripherique, *reglages)
    print(f"Exposition figee a {expo/100:.1f} ms")
    return expo


def _rect(cx, cy, demi, largeur, hauteur):
    x1, x2 = int(max(0, cx - demi)), int(min(largeur, cx + demi))
    y1, y2 = int(max(0, cy - demi)), int(min(hauteur, cy + demi))
    return (x1, y1, x2, y2) if (x2 - x1 >= 5 and y2 - y1 >= 5) else None


def zones_du_visage(points, largeur, hauteur):
    def px(i):
        return points[i].x * largeur, points[i].y * hauteur

    gx, gy = px(JOUE_GAUCHE)
    dx, dy = px(JOUE_DROITE)
    largeur_visage = math.hypot(dx - gx, dy - gy)

    zones = {}
    cx, cy = px(FRONT_CENTRE)
    r = _rect(cx, cy, largeur_visage * TAILLE_FRONT / 2, largeur, hauteur)
    if r:
        zones["front"] = r
    for indice in (CENTRE_JOUE_G, CENTRE_JOUE_D):
        cx, cy = px(indice)
        r = _rect(cx, cy, largeur_visage * TAILLE_JOUE / 2, largeur, hauteur)
        if r:
            zones[f"joue{indice}"] = r
    return zones


def moyenne_peau(image_bgr, zones):
    blocs = [image_bgr[y1:y2, x1:x2].reshape(-1, 3)
             for (x1, y1, x2, y2) in zones.values()]
    if not blocs:
        return None, 0
    pixels = np.concatenate(blocs)
    b, g, r = pixels.mean(axis=0)
    satures = float((pixels >= 250).mean() * 100)
    return np.array([r, g, b], dtype=np.float64), satures


def reechantillonne(temps, signaux, fps):
    grille = np.arange(temps[0], temps[-1], 1.0 / fps)
    return np.stack([np.interp(grille, temps, signaux[:, c])
                     for c in range(3)], axis=1)


def pos(rgb, fps):
    n_total = len(rgb)
    taille = int(1.6 * fps)
    if n_total < taille:
        return np.zeros(n_total)
    P = np.array([[0.0, 1.0, -1.0], [-2.0, 1.0, 1.0]])
    H = np.zeros(n_total)
    for fin in range(taille, n_total + 1):
        debut = fin - taille
        bloc = rgb[debut:fin]
        moyenne = bloc.mean(axis=0)
        moyenne[moyenne == 0] = 1e-9
        S = P @ (bloc / moyenne).T
        ecart = np.std(S[1])
        alpha = np.std(S[0]) / ecart if ecart > 1e-9 else 0.0
        h = S[0] + alpha * S[1]
        H[debut:fin] += h - h.mean()
    return H


def detrend_lineaire(signal):
    n = len(signal)
    if n < 3:
        return signal - signal.mean()
    x = np.arange(n, dtype=np.float64)
    pente, ordonnee = np.polyfit(x, signal, 1)
    return signal - (pente * x + ordonnee)


def passe_bande(signal, fps):
    n = len(signal)
    spectre = np.fft.rfft(signal * np.hanning(n))
    freqs = np.fft.rfftfreq(n, d=1.0 / fps)
    spectre[(freqs < BPM_MIN / 60.0) | (freqs > BPM_MAX / 60.0)] = 0.0
    return np.fft.irfft(spectre, n=n)


def frequence_dominante(signal, fps):
    n = len(signal)
    taille_fft = max(n, int(fps * 60))
    spectre = np.abs(np.fft.rfft(signal * np.hanning(n), n=taille_fft)) ** 2
    freqs = np.fft.rfftfreq(taille_fft, d=1.0 / fps)
    bande = (freqs >= BPM_MIN / 60.0) & (freqs <= BPM_MAX / 60.0)
    if not np.any(bande):
        return None, None
    pic = freqs[bande][np.argmax(spectre[bande])]
    utile = np.zeros_like(freqs, dtype=bool)
    for centre in (pic, 2 * pic):
        utile |= np.abs(freqs - centre) <= 0.2
    utile &= bande
    p_signal, p_bruit = spectre[utile].sum(), spectre[bande & ~utile].sum()
    snr = 10 * np.log10(p_signal / p_bruit) if p_bruit > 0 else float("nan")
    return pic * 60.0, snr


def courbe(signal, largeur, hauteur):
    vue = np.zeros((hauteur, largeur, 3), dtype=np.uint8)
    if len(signal) < 2:
        return vue
    s = signal[-largeur:]
    etendue = np.ptp(s)
    if etendue < 1e-12:
        return vue
    y = hauteur - 1 - ((s - s.min()) / etendue * (hauteur - 6) + 3)
    x = np.linspace(0, largeur - 1, len(s))
    points = np.stack([x, y], axis=1).astype(np.int32)
    cv2.polylines(vue, [points], False, VERT, 1, cv2.LINE_AA)
    return vue


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--camera", type=int, default=0)
    a.add_argument("--video", default="/dev/video0")
    a.add_argument("--fenetre-secondes", type=float, default=20.0)
    a.add_argument("--plein-ecran", action="store_true")
    a.add_argument("--sans-calibration", action="store_true")
    args = a.parse_args()

    options = vision.FaceLandmarkerOptions(
        base_options=mp_python.BaseOptions(model_asset_path=MODELE_VISAGE),
        running_mode=vision.RunningMode.VIDEO, num_faces=1)
    detecteur = vision.FaceLandmarker.create_from_options(options)

    cap = cv2.VideoCapture(args.camera, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        sys.exit("Camera inaccessible.")
    if not args.sans_calibration:
        calibre_exposition(cap, args.video)

    cv2.namedWindow("Pouls", cv2.WINDOW_NORMAL)
    if args.plein_ecran:
        cv2.setWindowProperty("Pouls", cv2.WND_PROP_FULLSCREEN,
                              cv2.WINDOW_FULLSCREEN)

    t0 = time.monotonic()
    temps, mesures = deque(), deque()
    zones, compteur, satures = {}, 0, 0.0
    bpm, snr, signal = None, None, np.zeros(0)
    dernier_calcul, horloge = 0.0, deque(maxlen=30)

    try:
        while True:
            ok, image = cap.read()
            if not ok:
                continue
            image = cv2.flip(image, 1)
            h, w = image.shape[:2]
            maintenant = time.monotonic() - t0
            horloge.append(maintenant)
            compteur += 1

            if compteur % DETECTION_CHAQUE_N == 0 or not zones:
                rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
                mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
                resultat = detecteur.detect_for_video(
                    mp_image, int(maintenant * 1000))
                if resultat.face_landmarks:
                    zones = zones_du_visage(resultat.face_landmarks[0], w, h)
                else:
                    zones = {}
                    temps.clear()
                    mesures.clear()
                    bpm, snr, signal = None, None, np.zeros(0)

            if zones:
                valeur, satures = moyenne_peau(image, zones)
                if valeur is not None:
                    temps.append(maintenant)
                    mesures.append(valeur)

            while temps and maintenant - temps[0] > args.fenetre_secondes:
                temps.popleft()
                mesures.popleft()

            if (len(temps) > FPS_CIBLE * 8
                    and maintenant - dernier_calcul > 0.5):
                dernier_calcul = maintenant
                signaux = reechantillonne(np.asarray(temps),
                                          np.asarray(mesures), FPS_CIBLE)
                signal = passe_bande(
                    detrend_lineaire(pos(signaux, FPS_CIBLE)), FPS_CIBLE)
                bpm, snr = frequence_dominante(signal, FPS_CIBLE)

            vue = image.copy()
            for (x1, y1, x2, y2) in zones.values():
                cv2.rectangle(vue, (x1, y1), (x2, y2), VERT, 2)

            fps = (len(horloge) - 1) / (horloge[-1] - horloge[0]) \
                if len(horloge) > 1 else 0.0
            remplissage = min(1.0, len(temps) / (FPS_CIBLE * args.fenetre_secondes))

            page = np.zeros((h + 170, w, 3), dtype=np.uint8)
            page[:h] = vue
            page[h + 60:h + 120] = courbe(signal, w, 60)

            if bpm is not None:
                couleur = VERT if (snr is not None and np.isfinite(snr)
                                   and snr >= 5) else ORANGE
                cv2.putText(page, f"{bpm:.0f}", (14, h + 46), POLICE, 1.4,
                            couleur, 3, cv2.LINE_AA)
                cv2.putText(page, "bpm", (112, h + 46), POLICE, 0.6, GRIS,
                            1, cv2.LINE_AA)
                cv2.putText(page, f"SNR {snr:+.1f} dB", (175, h + 46),
                            POLICE, 0.7, couleur, 2, cv2.LINE_AA)
            else:
                cv2.putText(page, f"acquisition {remplissage*100:.0f} %",
                            (14, h + 46), POLICE, 0.8, GRIS, 2, cv2.LINE_AA)

            cv2.rectangle(page, (14, h + 130), (w - 14, h + 138), (40, 40, 40), -1)
            cv2.rectangle(page, (14, h + 130),
                          (14 + int((w - 28) * remplissage), h + 138), VERT, -1)
            cv2.putText(page, f"{fps:.0f} im/s   {len(temps)} ech.   "
                              f"satures {satures:.1f} %   q pour quitter",
                        (14, h + 160), POLICE, 0.5, GRIS, 1, cv2.LINE_AA)

            cv2.imshow("Pouls", page)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()
        if bpm is not None:
            print(f"Derniere mesure : {bpm:.1f} bpm   SNR {snr:+.1f} dB")


if __name__ == "__main__":
    main()
