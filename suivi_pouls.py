"""
Reflect AI — suivi du pouls par personne.

Le miroir reconnaît qui est devant lui, mesure son pouls à la demande,
range la mesure dans l'historique de cette personne, et dit si elle
s'écarte de ses habitudes.

Le point important : il n'y a PAS de seuil universel. Un pouls de 48 est
normal pour un sportif et inquiétant pour quelqu'un d'autre. Ce qu'on
compare, c'est la mesure du jour à l'habitude DE CETTE PERSONNE, au même
moment de la journée. C'est ce que permet un miroir de salle de bain et
qu'un objet porté n'importe où ne permet pas : même lieu, même heure,
même lumière, donc une référence stable.

Trois garde-fous, tous indispensables :

  1. Une mesure de mauvaise qualité n'entre pas dans l'historique.
     Le SNR décide. Une fausse alerte coûte plus cher qu'une mesure en moins.

  2. Aucune alerte tant que la référence n'est pas constituée.
     Avec trois mesures, l'écart-type ne veut rien dire.

  3. Les périodes de la journée sont séparées. Le pouls du matin au lever
     n'a rien à voir avec celui du soir ; les mélanger élargirait la
     référence au point de ne plus rien détecter.

Ceci est un indicateur de bien-être. Ce n'est pas un dispositif médical et
cela ne remplace pas un avis médical.

Fichiers produits :
    mesures/<nom>.csv      une ligne par mesure, lisible dans un tableur

Commandes, tapées dans la console pendant que le programme tourne :
    <Entrée>          mesure le pouls de la personne reconnue
    historique        statistiques de la personne reconnue
    tous              statistiques de tout le monde
    q                 quitter

Usage :
    export DISPLAY=:1
    python3 suivi_pouls.py --fenetre
    python3 suivi_pouls.py --web
    python3 suivi_pouls.py --historique Sacha      # sans camera
"""
import argparse
import csv
import math
import subprocess
import sys
import threading
import time
import urllib.request
from collections import deque
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2
import numpy as np
import mediapipe as mp
from mediapipe.tasks import python as mp_python
from mediapipe.tasks.python import vision

# --- Modèles -----------------------------------------------------------
MODELE_VISAGE = "face_landmarker.task"
DEPOT = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODELES = {
    "face_detection_yunet_2023mar.onnx":
        f"{DEPOT}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        f"{DEPOT}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
TAILLE_MINI = 100_000
EMPREINTES = Path("empreintes.npz")
DOSSIER = Path("mesures")

# --- Reconnaissance ----------------------------------------------------
SEUIL_VISAGE = 0.363
STABILITE = 8
NB_ECHANTILLONS = 12

# --- Mesure ------------------------------------------------------------
FRONT_CENTRE, JOUE_GAUCHE, JOUE_DROITE = 151, 234, 454
CENTRE_JOUE_G, CENTRE_JOUE_D = 50, 280
TAILLE_FRONT, TAILLE_JOUE = 0.30, 0.16
FPS_CIBLE = 30.0
BPM_MIN, BPM_MAX = 42.0, 240.0
DETECTION_CHAQUE_N = 1
EXPOSITION_MAX = 320
DUREE_MESURE = 20.0

# --- Décision ----------------------------------------------------------
SNR_MINIMAL = 5.0          # en dessous, la mesure est rejetée
MINIMUM_REFERENCE = 5      # mesures nécessaires avant toute alerte
ECARTS_TYPES = 2.5         # au-delà, on signale un écart
BORNES_ABSOLUES = (45.0, 110.0)   # filet de sécurité, au repos

PERIODES = (("matin", 5, 12), ("apres-midi", 12, 18), ("soir", 18, 29))

POLICE = cv2.FONT_HERSHEY_SIMPLEX
BLANC, GRIS, SOMBRE = (235, 235, 235), (130, 130, 130), (70, 70, 70)
VERT, ORANGE, ROUGE = (120, 220, 150), (60, 170, 240), (70, 70, 220)


# ===========================================================================
# État partagé
# ===========================================================================
class Etat:
    def __init__(self):
        self.verrou = threading.Lock()
        self.nom = None
        self.score = 0.0
        self.image = None
        self.mode = "veille"            # veille, mesure
        self.message = "Placez-vous devant le miroir."
        self.detail = ""
        self.bpm = None
        self.snr = None
        self.verdict = ""
        self.couleur_verdict = GRIS
        self.reste = 0.0
        self.fps = 0.0

    def maj(self, **champs):
        with self.verrou:
            for cle, valeur in champs.items():
                setattr(self, cle, valeur)

    def lecture(self):
        with self.verrou:
            return dict(self.__dict__)


ETAT = Etat()
FIN = threading.Event()
COMMANDE = {"action": None}


# ===========================================================================
# Diffusion web
# ===========================================================================
class Diffusion:
    def __init__(self):
        self.verrou = threading.Lock()
        self.jpeg = None
        self.active = False

    def publie(self, page):
        if not self.active:
            return
        ok, buf = cv2.imencode(".jpg", page, [cv2.IMWRITE_JPEG_QUALITY, 75])
        if ok:
            with self.verrou:
                self.jpeg = buf.tobytes()

    def lis(self):
        with self.verrou:
            return self.jpeg


DIFFUSION = Diffusion()


class Serveur(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        if self.path != "/flux":
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            self.wfile.write(
                b"<html><head><title>Reflect AI</title></head>"
                b"<body style='margin:0;background:#000;text-align:center'>"
                b"<img src='/flux' style='max-width:100%;max-height:100vh'>"
                b"</body></html>")
            return
        self.send_response(200)
        self.send_header("Content-Type",
                         "multipart/x-mixed-replace; boundary=image")
        self.end_headers()
        try:
            while not FIN.is_set():
                jpeg = DIFFUSION.lis()
                if jpeg:
                    self.wfile.write(b"--image\r\nContent-Type: image/jpeg\r\n"
                                     b"Content-Length: " +
                                     str(len(jpeg)).encode() + b"\r\n\r\n" +
                                     jpeg + b"\r\n")
                time.sleep(0.05)
        except (BrokenPipeError, ConnectionResetError):
            pass


def demarre_web(port):
    DIFFUSION.active = True
    serveur = ThreadingHTTPServer(("0.0.0.0", port), Serveur)
    threading.Thread(target=serveur.serve_forever, daemon=True).start()
    try:
        adresses = subprocess.run(["hostname", "-I"], capture_output=True,
                                  text=True).stdout.split()
    except OSError:
        adresses = []
    for a in adresses:
        if not a.startswith("172."):
            print(f"Miroir visible sur : http://{a}:{port}")
    print()


# ===========================================================================
# Historique : un fichier CSV par personne
# ===========================================================================
def periode_de(heure):
    for nom, debut, fin in PERIODES:
        if debut <= heure < fin or (fin > 24 and heure < fin - 24):
            return nom
    return "soir"


def fichier_de(nom):
    DOSSIER.mkdir(exist_ok=True)
    sur = "".join(c if c.isalnum() or c in "-_" else "_" for c in nom)
    return DOSSIER / f"{sur}.csv"


def ajoute_mesure(nom, bpm, snr, retenue):
    chemin = fichier_de(nom)
    nouveau = not chemin.exists()
    with chemin.open("a", newline="", encoding="utf-8") as f:
        ecrivain = csv.writer(f)
        if nouveau:
            ecrivain.writerow(["date", "heure", "periode", "bpm", "snr",
                               "retenue"])
        maintenant = datetime.now()
        ecrivain.writerow([maintenant.strftime("%Y-%m-%d"),
                           maintenant.strftime("%H:%M:%S"),
                           periode_de(maintenant.hour),
                           f"{bpm:.1f}", f"{snr:.1f}",
                           "oui" if retenue else "non"])


def lit_mesures(nom):
    chemin = fichier_de(nom)
    if not chemin.exists():
        return []
    lignes = []
    with chemin.open(newline="", encoding="utf-8") as f:
        for ligne in csv.DictReader(f):
            if ligne.get("retenue") != "oui":
                continue
            try:
                lignes.append({"date": ligne["date"], "heure": ligne["heure"],
                               "periode": ligne["periode"],
                               "bpm": float(ligne["bpm"]),
                               "snr": float(ligne["snr"])})
            except (KeyError, ValueError):
                continue
    return lignes


def reference(nom, periode):
    """Moyenne et dispersion des mesures retenues, pour cette période."""
    valeurs = [m["bpm"] for m in lit_mesures(nom) if m["periode"] == periode]
    if not valeurs:
        return None
    a = np.array(valeurs)
    return {"n": len(a), "moyenne": float(a.mean()),
            "ecart_type": float(a.std(ddof=1)) if len(a) > 1 else 0.0,
            "mini": float(a.min()), "maxi": float(a.max())}


def juge(nom, bpm, periode):
    """Compare la mesure à l'habitude de la personne. Renvoie (texte, couleur)."""
    ref = reference(nom, periode)
    bas, haut = BORNES_ABSOLUES

    if ref is None or ref["n"] < MINIMUM_REFERENCE:
        vus = 0 if ref is None else ref["n"]
        texte = (f"Reference en cours : {vus}/{MINIMUM_REFERENCE} mesures "
                 f"du {periode}.")
        if not (bas <= bpm <= haut):
            return texte + " Valeur hors des bornes usuelles au repos.", ORANGE
        return texte, GRIS

    ecart = bpm - ref["moyenne"]
    dispersion = max(ref["ecart_type"], 2.0)      # plancher : le bruit de mesure
    z = ecart / dispersion

    if abs(z) <= ECARTS_TYPES and bas <= bpm <= haut:
        return (f"Conforme a votre habitude du {periode} "
                f"({ref['moyenne']:.0f} bpm, ecart {ecart:+.0f}).", VERT)

    sens = "au-dessus" if ecart > 0 else "en-dessous"
    return (f"Ecart notable : {abs(ecart):.0f} bpm {sens} de votre habitude "
            f"du {periode} ({ref['moyenne']:.0f} bpm sur {ref['n']} mesures).",
            ROUGE)


def affiche_statistiques(nom):
    mesures = lit_mesures(nom)
    if not mesures:
        print(f"  {nom} : aucune mesure retenue.")
        return
    a = np.array([m["bpm"] for m in mesures])
    print(f"\n  {nom} — {len(a)} mesures retenues")
    print(f"    moyenne generale : {a.mean():.1f} bpm "
          f"(de {a.min():.0f} a {a.max():.0f})")
    for periode, _, _ in PERIODES:
        ref = reference(nom, periode)
        if ref:
            print(f"    {periode:<12} {ref['moyenne']:6.1f} bpm   "
                  f"ecart-type {ref['ecart_type']:4.1f}   n = {ref['n']}")
    for m in mesures[-5:]:
        print(f"      {m['date']} {m['heure']}  {m['bpm']:5.1f} bpm  "
              f"SNR {m['snr']:+.1f} dB")


# ===========================================================================
# Modèles
# ===========================================================================
def telecharge(nom, url):
    chemin = Path(nom)
    if chemin.exists() and chemin.stat().st_size > TAILLE_MINI:
        return chemin
    print(f"Telechargement de {nom}...", end="", flush=True)
    urllib.request.urlretrieve(url, chemin)
    if chemin.stat().st_size < TAILLE_MINI:
        chemin.unlink()
        sys.exit("\nPointeur Git LFS au lieu du modele.")
    print(f" {chemin.stat().st_size/1e6:.1f} Mo")
    return chemin


def charge_base():
    if not EMPREINTES.exists():
        return {}
    d = np.load(EMPREINTES, allow_pickle=True)
    return {nom: d[nom] for nom in d.files}


def sauve_base(base):
    np.savez(EMPREINTES, **base)


def empreinte(image, visage, encodeur):
    v = encodeur.feature(encodeur.alignCrop(image, visage))
    v = v.flatten().astype(np.float32)
    n = np.linalg.norm(v)
    return v / n if n > 0 else v


def plus_grand_visage(image, detecteur):
    h, w = image.shape[:2]
    detecteur.setInputSize((w, h))
    _, visages = detecteur.detect(image)
    if visages is None or len(visages) == 0:
        return None
    return visages[np.argmax(visages[:, 2] * visages[:, 3])]


def identifie(vecteur, base):
    meilleur, score = None, -1.0
    for nom, connues in base.items():
        s = float(np.max(connues @ vecteur))
        if s > score:
            meilleur, score = nom, s
    return (meilleur, score) if score >= SEUIL_VISAGE else (None, score)


# ===========================================================================
# Traitement du signal — identique a proto_final.py
# ===========================================================================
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
        return None
    b, g, r = np.concatenate(blocs).mean(axis=0)
    return np.array([r, g, b], dtype=np.float64)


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


# ===========================================================================
# Caméra
# ===========================================================================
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


def calibre_exposition(cap, peripherique, expo_forcee=0, gain=150,
                       cible=110.0):
    _v4l2(peripherique, "power_line_frequency=1",
          "exposure_dynamic_framerate=0", "auto_exposure=1",
          "white_balance_automatic=0")

    if expo_forcee > 0:
        _v4l2(peripherique, f"exposure_time_absolute={expo_forcee}",
              f"gain={gain}")
        for _ in range(8):
            cap.read()
        return expo_forcee

    retenu = (160, 0, 1e9, 0.0)
    for essai, amplification in ((80, 0), (160, 0), (250, 50), (320, 100),
                                 (320, 150), (320, 200), (320, 255)):
        _v4l2(peripherique, f"exposure_time_absolute={essai}",
              f"gain={amplification}")
        time.sleep(0.35)
        image = None
        for _ in range(8):
            ok, image = cap.read()
        if image is None:
            continue
        luminosite = float(image.mean())
        if abs(luminosite - cible) < retenu[2]:
            retenu = (essai, amplification, abs(luminosite - cible),
                      luminosite)
        if luminosite >= cible:
            break

    _v4l2(peripherique, f"exposure_time_absolute={retenu[0]}",
          f"gain={retenu[1]}")
    print(f"Calibration : expo {retenu[0]/10:.1f} ms, gain {retenu[1]}, "
          f"luminosite {retenu[3]:.0f}")
    return retenu[0]


# ===========================================================================
# Console
# ===========================================================================
def console():
    print("\nEntree           mesurer le pouls de la personne reconnue")
    print("nouveau <nom>    enregistrer le visage devant la camera")
    print("historique / tous / liste / oublier <nom> / q\n")
    while not FIN.is_set():
        try:
            brut = input().strip()
        except (EOFError, KeyboardInterrupt):
            FIN.set()
            return
        ligne = brut.lower()

        if ligne in ("q", "quit", "exit"):
            FIN.set()
            return
        if brut == "":
            COMMANDE["action"] = "mesurer"
        elif ligne == "historique":
            COMMANDE["action"] = "historique"
        elif ligne == "tous":
            for nom in charge_base():
                affiche_statistiques(nom)
            print()
        elif ligne == "liste":
            base = charge_base()
            for nom, v in base.items():
                print(f"  {nom:<20} {len(v)} empreintes")
            if not base:
                print("  Personne n'est enregistre.")
        elif ligne.startswith("nouveau "):
            nom = brut[8:].strip()
            if not nom:
                print("  Donnez un nom : nouveau Walid")
                continue
            COMMANDE["action"] = "enregistrer"
            COMMANDE["nom"] = nom
            print(f"  {nom} : placez-vous devant la camera.")
        elif ligne.startswith("oublier "):
            cible = brut[8:].strip()
            base = charge_base()
            if cible not in base:
                print(f"  {cible} n'est pas enregistre.")
                continue
            del base[cible]
            sauve_base(base)
            COMMANDE["action"] = "recharger"
            print(f"  {cible} oublie.")
        else:
            print("  Commandes : Entree, nouveau <nom>, historique, tous, "
                  "liste, oublier <nom>, q")


# ===========================================================================
# Affichage
# ===========================================================================
def enveloppe(texte, echelle, epaisseur, largeur_max):
    lignes, courante = [], ""
    for mot in texte.split():
        essai = (courante + " " + mot).strip()
        (lg, _), _ = cv2.getTextSize(essai, POLICE, echelle, epaisseur)
        if lg > largeur_max and courante:
            lignes.append(courante)
            courante = mot
        else:
            courante = essai
    if courante:
        lignes.append(courante)
    return lignes


def dessine(vue, largeur=1280, hauteur=720):
    page = np.zeros((hauteur, largeur, 3), dtype=np.uint8)

    cv2.putText(page, time.strftime("%H:%M"), (60, 110), POLICE, 2.6,
                BLANC, 3, cv2.LINE_AA)
    cv2.putText(page, time.strftime("%d/%m/%Y"), (60, 150), POLICE, 0.7,
                GRIS, 1, cv2.LINE_AA)

    if vue["nom"]:
        cv2.putText(page, vue["nom"], (60, 215), POLICE, 1.1, VERT, 2,
                    cv2.LINE_AA)

    if vue["bpm"] is not None and vue["mode"] != "mesure":
        texte = f"{vue['bpm']:.0f}"
        cv2.putText(page, texte, (60, 330), POLICE, 2.4, BLANC, 3, cv2.LINE_AA)
        (lg, _), _ = cv2.getTextSize(texte, POLICE, 2.4, 3)
        cv2.putText(page, "bpm", (70 + lg, 330), POLICE, 0.8, GRIS, 1,
                    cv2.LINE_AA)
        if vue["snr"] is not None:
            cv2.putText(page, f"SNR {vue['snr']:+.1f} dB", (70 + lg, 365),
                        POLICE, 0.6, SOMBRE, 1, cv2.LINE_AA)

    y = 430 if vue["bpm"] is not None else 300
    for ligne in enveloppe(vue["message"], 1.0, 2, largeur - 560)[:2]:
        cv2.putText(page, ligne, (60, y), POLICE, 1.0, BLANC, 2, cv2.LINE_AA)
        y += 44
    for ligne in enveloppe(vue["verdict"], 0.7, 2, largeur - 560)[:3]:
        cv2.putText(page, ligne, (60, y), POLICE, 0.7, vue["couleur_verdict"],
                    2, cv2.LINE_AA)
        y += 32

    image = vue["image"]
    if image is not None:
        w, h = 480, 360
        x0, y0 = largeur - w - 60, 200
        page[y0:y0 + h, x0:x0 + w] = cv2.resize(image, (w, h))
        cv2.rectangle(page, (x0 - 1, y0 - 1), (x0 + w, y0 + h), SOMBRE, 1)
        if vue["mode"] == "mesure":
            msg = f"restez immobile — {max(0.0, vue['reste']):.0f} s"
            (lg, _), _ = cv2.getTextSize(msg, POLICE, 0.8, 2)
            cv2.putText(page, msg, (x0 + (w - lg) // 2, y0 + h + 40),
                        POLICE, 0.8, BLANC, 2, cv2.LINE_AA)

    cv2.putText(page, vue["detail"], (60, hauteur - 60), POLICE, 0.5,
                SOMBRE, 1, cv2.LINE_AA)
    cv2.putText(page, f"{vue['fps']:.0f} im/s   indicateur de bien-etre, "
                      "ne remplace pas un avis medical",
                (60, hauteur - 25), POLICE, 0.5, SOMBRE, 1, cv2.LINE_AA)
    return page


# ===========================================================================
def mesure_pouls(cap, landmarker, t0, duree, afficheur):
    """Acquiert pendant `duree` secondes et renvoie (bpm, snr, images)."""
    temps, mesures = deque(), deque()
    zones, compteur, sans_visage = {}, 0, 0
    debut = time.monotonic()

    while time.monotonic() - debut < duree and not FIN.is_set():
        ok, image = cap.read()
        if not ok:
            continue
        image = cv2.flip(image, 1)
        h, w = image.shape[:2]
        maintenant = time.monotonic() - t0
        compteur += 1

        if compteur % DETECTION_CHAQUE_N == 0 or not zones:
            rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
            mp_image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
            resultat = landmarker.detect_for_video(mp_image,
                                                   int(maintenant * 1000))
            if resultat.face_landmarks:
                zones = zones_du_visage(resultat.face_landmarks[0], w, h)
            else:
                zones = {}
                temps.clear()
                mesures.clear()
                sans_visage += 1

        if zones:
            valeur = moyenne_peau(image, zones)
            if valeur is not None:
                temps.append(maintenant)
                mesures.append(valeur)

        vignette = image.copy()
        for (x1, y1, x2, y2) in zones.values():
            cv2.rectangle(vignette, (x1, y1), (x2, y2), VERT, 2)
        ETAT.maj(image=vignette,
                 reste=duree - (time.monotonic() - debut),
                 detail=f"{len(temps)} echantillons")
        afficheur()

    if len(temps) < FPS_CIBLE * 8:
        return None, None, len(temps), sans_visage

    signaux = reechantillonne(np.asarray(temps), np.asarray(mesures), FPS_CIBLE)
    H = passe_bande(detrend_lineaire(pos(signaux, FPS_CIBLE)), FPS_CIBLE)
    bpm, snr = frequence_dominante(H, FPS_CIBLE)
    return bpm, snr, len(temps), sans_visage


def enregistre_visage(cap, detecteur, encodeur, nom, afficheur):
    """Capture plusieurs empreintes espacées, puis les range dans la base."""
    recoltees, dernier = [], 0.0
    debut = time.monotonic()

    while len(recoltees) < NB_ECHANTILLONS and not FIN.is_set():
        if time.monotonic() - debut > 60:
            break                            # on n'attend pas indéfiniment
        ok, image = cap.read()
        if not ok:
            continue
        image = cv2.flip(image, 1)
        visage = plus_grand_visage(image, detecteur)
        vignette = image.copy()

        if visage is None:
            ETAT.maj(image=vignette, mode="enregistrement",
                     message=f"{nom} : placez-vous devant la camera.",
                     detail=f"{len(recoltees)}/{NB_ECHANTILLONS}")
        else:
            x, y, w, h = visage[:4].astype(int)
            cv2.rectangle(vignette, (x, y), (x + w, y + h), ORANGE, 2)
            ETAT.maj(image=vignette, mode="enregistrement",
                     message=f"{nom} : tournez un peu la tete.",
                     detail=f"{len(recoltees)}/{NB_ECHANTILLONS}")
            # On espace les captures : douze fois la même pose ne
            # reconnaîtrait que cette pose.
            if time.monotonic() - dernier > 0.4:
                dernier = time.monotonic()
                recoltees.append(empreinte(image, visage, encodeur))
        afficheur()

    ETAT.maj(mode="veille", detail="")
    if len(recoltees) < NB_ECHANTILLONS:
        print(f"  Enregistrement interrompu ({len(recoltees)} empreintes).")
        return None

    base = charge_base()
    base[nom] = np.array(recoltees, dtype=np.float32)
    sauve_base(base)

    m = base[nom] @ base[nom].T
    coherence = float(m[np.triu_indices(len(m), k=1)].mean())
    print(f"  {nom} enregistre : {len(recoltees)} empreintes, "
          f"coherence interne {coherence:.3f}")
    if coherence < 0.6:
        print("  ATTENTION : empreintes dispersees. Refaites avec un "
              "meilleur eclairage et moins de mouvement.")
    return base


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--camera", type=int, default=0)
    a.add_argument("--video", default="/dev/video0")
    a.add_argument("--web", action="store_true")
    a.add_argument("--port", type=int, default=8080)
    a.add_argument("--fenetre", action="store_true")
    a.add_argument("--plein-ecran", action="store_true")
    a.add_argument("--duree", type=float, default=DUREE_MESURE)
    a.add_argument("--expo", type=int, default=0)
    a.add_argument("--gain", type=int, default=150)
    a.add_argument("--cible", type=float, default=110.0)
    a.add_argument("--historique", metavar="NOM")
    args = a.parse_args()

    if args.historique:
        affiche_statistiques(args.historique)
        return

    if args.web:
        demarre_web(args.port)

    yunet, sface = (telecharge(n, u) for n, u in MODELES.items())
    detecteur = cv2.FaceDetectorYN.create(str(yunet), "", (320, 320),
                                          score_threshold=0.85)
    encodeur = cv2.FaceRecognizerSF.create(str(sface), "")
    landmarker = vision.FaceLandmarker.create_from_options(
        vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(model_asset_path=MODELE_VISAGE),
            running_mode=vision.RunningMode.VIDEO, num_faces=1))

    base = charge_base()
    if base:
        print(f"{len(base)} personne(s) connue(s) : {', '.join(base)}")
    else:
        print("Personne n'est encore enregistre. Tapez :  nouveau Sacha")

    cap = cv2.VideoCapture(args.camera, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        sys.exit("Camera inaccessible.")
    expo = calibre_exposition(cap, args.video, args.expo,
                              args.gain, args.cible)
    print(f"Exposition figee a {expo/10:.1f} ms")

    if args.fenetre:
        try:
            cv2.namedWindow("Reflect AI", cv2.WINDOW_NORMAL)
        except cv2.error as e:
            sys.exit(f"Fenetre impossible ({e}).\n"
                     "Essayez : export DISPLAY=:1   ou utilisez --web")
        if args.plein_ecran:
            cv2.setWindowProperty("Reflect AI", cv2.WND_PROP_FULLSCREEN,
                                  cv2.WINDOW_FULLSCREEN)

    def afficheur():
        page = dessine(ETAT.lecture())
        DIFFUSION.publie(page)
        if args.fenetre:
            cv2.imshow("Reflect AI", page)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                FIN.set()

    threading.Thread(target=console, daemon=True).start()

    t0 = time.monotonic()
    recents, annonce, horloge = deque(maxlen=STABILITE), None, deque(maxlen=30)

    try:
        while not FIN.is_set():
            ok, image = cap.read()
            if not ok:
                continue
            image = cv2.flip(image, 1)
            horloge.append(time.monotonic())
            fps = (len(horloge) - 1) / (horloge[-1] - horloge[0]) \
                if len(horloge) > 1 else 0.0

            visage = plus_grand_visage(image, detecteur)
            vignette = image.copy()
            if visage is None:
                recents.append(None)
                ETAT.maj(nom=None, score=0.0, image=vignette, fps=fps,
                         mode="veille")
            else:
                nom, score = identifie(empreinte(image, visage, encodeur), base)
                recents.append(nom)
                x, y, w, h = visage[:4].astype(int)
                cv2.rectangle(vignette, (x, y), (x + w, y + h),
                              VERT if nom else GRIS, 2)
                ETAT.maj(score=score, image=vignette, fps=fps, mode="veille")
                if len(recents) == STABILITE and len(set(recents)) == 1:
                    if recents[0] != annonce:
                        annonce = recents[0]
                        ETAT.maj(nom=annonce, bpm=None, snr=None, verdict="",
                                 couleur_verdict=GRIS,
                                 message=(f"Bonjour {annonce}. Appuyez sur "
                                          "Entree pour mesurer."
                                          if annonce else
                                          "Je ne vous connais pas encore."))

            action = COMMANDE["action"]
            COMMANDE["action"] = None

            if action == "recharger":
                base = charge_base()
                recents.clear()
                annonce = None
                ETAT.maj(nom=None, bpm=None, snr=None, verdict="",
                         message="Placez-vous devant le miroir.")

            elif action == "enregistrer":
                nom = COMMANDE.get("nom")
                nouvelle = enregistre_visage(cap, detecteur, encodeur,
                                             nom, afficheur)
                if nouvelle is not None:
                    base = nouvelle
                    recents.clear()
                    annonce = None
                    ETAT.maj(nom=None, bpm=None, snr=None, verdict="",
                             message=f"{nom} est enregistre.")

            elif action == "historique":
                if annonce:
                    affiche_statistiques(annonce)
                else:
                    print("  Personne n'est reconnu.")

            elif action == "mesurer":
                if not annonce:
                    print("  Personne reconnue : aucune. Mesure annulee.")
                    ETAT.maj(message="Je dois d'abord vous reconnaitre.")
                else:
                    periode = periode_de(datetime.now().hour)
                    print(f"\n  Mesure de {annonce} ({periode})...")
                    ETAT.maj(mode="mesure", bpm=None, snr=None, verdict="",
                             message=f"Mesure en cours, {annonce}.")
                    bpm, snr, n, perdus = mesure_pouls(
                        cap, landmarker, t0, args.duree, afficheur)
                    ETAT.maj(mode="veille", reste=0.0)

                    if bpm is None:
                        motif = ("visage perdu trop souvent"
                                 if perdus else "trop peu d'images utilisables")
                        print(f"  Mesure impossible : {motif} ({n} echantillons).")
                        ETAT.maj(message="Mesure impossible. Restez bien face "
                                         "au miroir.", verdict="",
                                 couleur_verdict=ORANGE)
                    else:
                        retenue = bool(np.isfinite(snr) and snr >= SNR_MINIMAL)
                        ajoute_mesure(annonce, bpm, snr, retenue)
                        print(f"  {bpm:.1f} bpm   SNR {snr:+.1f} dB   "
                              f"{n} echantillons   "
                              f"{'retenue' if retenue else 'REJETEE'}")
                        if not retenue:
                            ETAT.maj(bpm=bpm, snr=snr,
                                     message="Mesure peu fiable.",
                                     verdict=f"SNR {snr:+.2f} dB, sous le seuil "
                                             f"de {SNR_MINIMAL:.0f} dB. "
                                             "Non retenue. A refaire.",
                                     couleur_verdict=ORANGE)
                        else:
                            texte, couleur = juge(annonce, bpm, periode)
                            print(f"  {texte}")
                            ETAT.maj(bpm=bpm, snr=snr,
                                     message=f"{annonce} : {bpm:.0f} bpm.",
                                     verdict=texte, couleur_verdict=couleur)
                        ETAT.maj(detail=f"fichier : {fichier_de(annonce)}")

            afficheur()
    except KeyboardInterrupt:
        pass
    finally:
        FIN.set()
        cap.release()
        cv2.destroyAllWindows()
        print("\nFin.")


if __name__ == "__main__":
    main()
