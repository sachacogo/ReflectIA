#!/usr/bin/env python3

import argparse
import collections
import csv
import os
import queue
import statistics
import subprocess
import threading
import time
import unicodedata
from datetime import datetime

import cv2
import numpy as np

DOSSIER = os.path.dirname(os.path.abspath(__file__))
BASE_VISAGES = os.path.join(DOSSIER, "visages.npz")
BASE_ANCIENNE = os.path.join(DOSSIER, "empreintes.npz")
DOSSIER_HISTORIQUE = os.path.join(DOSSIER, "mesures")
MODELE_YUNET = os.path.join(DOSSIER, "face_detection_yunet_2023mar.onnx")
MODELE_SFACE = os.path.join(DOSSIER, "face_recognition_sface_2021dec.onnx")
MODELE_MAILLAGE = os.path.join(DOSSIER, "face_landmarker.task")

LARGEUR = 1280
HAUTEUR = 720
CADENCE = 30.0
SEUIL_VISAGE = 0.363
FRAMES_CONCORDANTES = 8

FENETRE_POULS = 20.0
BANDE = (0.7, 4.0)
REGIONS = ((151, 0.060, 0.035), (50, 0.045, 0.030), (280, 0.045, 0.030))

SNR_MINIMAL = 5.0
MINIMUM_REFERENCE = 5
ECARTS_TYPES = 2.5
BORNES_ABSOLUES = (45.0, 110.0)
PERIODES = (("matin", 5, 12), ("apres-midi", 12, 18), ("soir", 18, 29))

BLANC = (235, 235, 235)
GRIS = (140, 140, 140)
VERT = (120, 230, 150)
ORANGE = (90, 180, 250)
ROUGE = (90, 90, 240)
POLICE = cv2.FONT_HERSHEY_DUPLEX


def sans_accents(texte):
    plat = unicodedata.normalize("NFD", str(texte))
    return "".join(c for c in plat if unicodedata.category(c) != "Mn")


def v4l2_applique(peripherique, reglages):
    args = ",".join("{}={}".format(c, v) for c, v in reglages.items())
    subprocess.run(["v4l2-ctl", "-d", peripherique, "--set-ctrl", args],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def ouvre_camera(indice):
    capture = cv2.VideoCapture(indice, cv2.CAP_V4L2)
    if not capture.isOpened():
        return None
    capture.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    capture.set(cv2.CAP_PROP_FRAME_WIDTH, LARGEUR)
    capture.set(cv2.CAP_PROP_FRAME_HEIGHT, HAUTEUR)
    capture.set(cv2.CAP_PROP_FPS, CADENCE)
    capture.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    return capture


def applique_reglages(peripherique, expo, gain):
    v4l2_applique(peripherique, {"power_line_frequency": 1,
                                 "exposure_dynamic_framerate": 0,
                                 "auto_exposure": 1,
                                 "white_balance_automatic": 0,
                                 "exposure_time_absolute": expo,
                                 "gain": gain})


class Visages:

    def __init__(self):
        for chemin in (MODELE_YUNET, MODELE_SFACE):
            if not os.path.exists(chemin):
                raise SystemExit("fichier manquant : " + chemin)
        self.detecteur = cv2.FaceDetectorYN.create(
            MODELE_YUNET, "", (LARGEUR, HAUTEUR), 0.8, 0.3, 5000)
        self.encodeur = cv2.FaceRecognizerSF.create(MODELE_SFACE, "")
        self.noms = []
        self.empreintes = np.zeros((0, 128), dtype=np.float32)
        self.charge()

    def charge(self):
        source = BASE_VISAGES
        if not os.path.exists(source):
            source = BASE_ANCIENNE
        if not os.path.exists(source):
            return
        print("base lue : " + os.path.basename(source))
        donnees = np.load(source, allow_pickle=True)
        cles = list(donnees.keys())
        if "noms" in cles and "empreintes" in cles:
            self.noms = [str(n) for n in donnees["noms"]]
            self.empreintes = donnees["empreintes"].astype(np.float32)
            return
        noms = []
        vecteurs = []
        for cle in cles:
            bloc = np.atleast_2d(donnees[cle].astype(np.float32))
            for ligne in bloc:
                noms.append(str(cle))
                vecteurs.append(ligne)
        if vecteurs:
            self.noms = noms
            self.empreintes = np.vstack(vecteurs)

    def sauve(self):
        np.savez(BASE_VISAGES, noms=np.array(self.noms, dtype=object),
                 empreintes=self.empreintes)

    def detecte(self, image):
        hauteur, largeur = image.shape[:2]
        self.detecteur.setInputSize((largeur, hauteur))
        _, visages = self.detecteur.detect(image)
        if visages is None or len(visages) == 0:
            return None
        return max(visages, key=lambda v: v[2] * v[3])

    def empreinte(self, image, visage):
        aligne = self.encodeur.alignCrop(image, visage)
        return np.asarray(self.encodeur.feature(aligne),
                          dtype=np.float32).reshape(-1)

    def compare(self, vecteur):
        if len(self.noms) == 0:
            return None, 0.0
        a = vecteur / (np.linalg.norm(vecteur) + 1e-9)
        base = self.empreintes / (
            np.linalg.norm(self.empreintes, axis=1, keepdims=True) + 1e-9)
        scores = base @ a
        indice = int(np.argmax(scores))
        return self.noms[indice], float(scores[indice])

    def ajoute(self, nom, vecteur):
        self.noms.append(nom)
        self.empreintes = np.vstack([self.empreintes, vecteur.reshape(1, -1)])
        self.sauve()

    def oublie(self, nom):
        garde = [i for i, n in enumerate(self.noms) if n.lower() != nom.lower()]
        if len(garde) == len(self.noms):
            return False
        self.noms = [self.noms[i] for i in garde]
        self.empreintes = self.empreintes[garde]
        self.sauve()
        return True


def coherence(visages, nom):
    indices = [i for i, n in enumerate(visages.noms)
               if n.lower() == nom.lower()]
    if len(indices) < 2:
        return None
    vecteurs = visages.empreintes[indices]
    normes = vecteurs / (np.linalg.norm(vecteurs, axis=1, keepdims=True) + 1e-9)
    scores = []
    for i in range(len(normes)):
        for j in range(i + 1, len(normes)):
            scores.append(float(normes[i] @ normes[j]))
    return statistics.fmean(scores)


class Maillage:

    def __init__(self):
        if not os.path.exists(MODELE_MAILLAGE):
            raise SystemExit("fichier manquant : " + MODELE_MAILLAGE)
        import mediapipe as mp
        from mediapipe.tasks import python as mp_python
        from mediapipe.tasks.python import vision as mp_vision
        self.mp = mp
        options = mp_vision.FaceLandmarkerOptions(
            base_options=mp_python.BaseOptions(
                model_asset_path=MODELE_MAILLAGE),
            running_mode=mp_vision.RunningMode.IMAGE,
            num_faces=1)
        self.detecteur = mp_vision.FaceLandmarker.create_from_options(options)

    def points(self, image):
        rgb = cv2.cvtColor(image, cv2.COLOR_BGR2RGB)
        entree = self.mp.Image(image_format=self.mp.ImageFormat.SRGB, data=rgb)
        resultat = self.detecteur.detect(entree)
        if not resultat.face_landmarks:
            return None
        return resultat.face_landmarks[0]


def moyennes_rgb(image, points):
    hauteur, largeur = image.shape[:2]
    xs = [p.x for p in points]
    largeur_visage = max(1.0, (max(xs) - min(xs)) * largeur)
    masque = np.zeros((hauteur, largeur), dtype=np.uint8)
    boites = []
    for indice, fx, fy in REGIONS:
        cx = int(points[indice].x * largeur)
        cy = int(points[indice].y * hauteur)
        dx = max(4, int(largeur_visage * fx))
        dy = max(4, int(largeur_visage * fy))
        x0, x1 = max(0, cx - dx), min(largeur, cx + dx)
        y0, y1 = max(0, cy - dy), min(hauteur, cy + dy)
        if x1 > x0 and y1 > y0:
            masque[y0:y1, x0:x1] = 1
            boites.append((x0, y0, x1, y1))
    if int(masque.sum()) < 200:
        return None, 0.0, boites
    pixels = image[masque == 1].astype(np.float32)
    satures = float((pixels.max(axis=1) >= 250).mean() * 100.0)
    return ((pixels[:, 2].mean(), pixels[:, 1].mean(), pixels[:, 0].mean()),
            satures, boites)


def reechantillonne(horodatages, traces, cadence):
    duree = horodatages[-1] - horodatages[0]
    if duree <= 1.0:
        return None
    grille = np.arange(0.0, duree, 1.0 / cadence)
    base = np.asarray(horodatages) - horodatages[0]
    canaux = []
    for voie in range(3):
        serie = np.asarray([t[voie] for t in traces], dtype=np.float64)
        canaux.append(np.interp(grille, base, serie))
    return np.vstack(canaux)


def pos(matrice, cadence):
    nombre = matrice.shape[1]
    taille = int(1.6 * cadence)
    if nombre < taille:
        return None
    projection = np.array([[0.0, 1.0, -1.0], [-2.0, 1.0, 1.0]])
    sortie = np.zeros(nombre)
    for fin in range(taille, nombre + 1):
        debut = fin - taille
        bloc = matrice[:, debut:fin]
        moyennes = bloc.mean(axis=1, keepdims=True)
        moyennes[np.abs(moyennes) < 1e-9] = 1e-9
        projete = projection @ (bloc / moyennes)
        ecart1 = float(np.std(projete[0]))
        ecart2 = float(np.std(projete[1]))
        alpha = ecart1 / ecart2 if ecart2 > 1e-12 else 0.0
        combine = projete[0] + alpha * projete[1]
        sortie[debut:fin] += combine - combine.mean()
    return sortie


def bande_passante(signal, cadence):
    from scipy.signal import butter, filtfilt
    bas = BANDE[0] / (cadence / 2.0)
    haut = min(0.99, BANDE[1] / (cadence / 2.0))
    b, a = butter(3, [bas, haut], btype="band")
    return filtfilt(b, a, signal)


def bpm_et_snr(signal, cadence):
    nombre = len(signal)
    if nombre < int(4 * cadence):
        return None, None
    centre = signal - signal.mean()
    spectre = np.abs(np.fft.rfft(centre * np.hanning(nombre)))
    frequences = np.fft.rfftfreq(nombre, d=1.0 / cadence)
    utile = (frequences >= BANDE[0]) & (frequences <= BANDE[1])
    if not utile.any():
        return None, None
    indice = int(np.argmax(np.where(utile, spectre, 0.0)))
    fondamentale = float(frequences[indice])
    puissance = spectre ** 2
    cardiaque = np.zeros_like(frequences, dtype=bool)
    for rang in (1, 2):
        cardiaque |= np.abs(frequences - rang * fondamentale) <= 0.2
    part_signal = float(puissance[utile & cardiaque].sum())
    part_bruit = float(puissance[utile & ~cardiaque].sum())
    if part_bruit <= 0.0:
        return fondamentale * 60.0, 99.0
    return fondamentale * 60.0, 10.0 * np.log10(part_signal / part_bruit)


def periode_de(heure):
    for nom, debut, fin in PERIODES:
        if debut <= heure < fin or debut <= heure + 24 < fin:
            return nom
    return "soir"


def fichier_personne(nom):
    os.makedirs(DOSSIER_HISTORIQUE, exist_ok=True)
    propre = "".join(c for c in sans_accents(nom).lower()
                     if c.isalnum() or c in "-_")
    return os.path.join(DOSSIER_HISTORIQUE, (propre or "inconnu") + ".csv")


def enregistre(nom, bpm, snr, periode):
    chemin = fichier_personne(nom)
    neuf = not os.path.exists(chemin)
    with open(chemin, "a", newline="") as sortie:
        ecrivain = csv.writer(sortie)
        if neuf:
            ecrivain.writerow(["horodatage", "periode", "bpm", "snr"])
        ecrivain.writerow([datetime.now().isoformat(timespec="seconds"),
                           periode, round(bpm, 1), round(snr, 1)])


def lit_historique(nom):
    chemin = fichier_personne(nom)
    if not os.path.exists(chemin):
        return []
    lignes = []
    with open(chemin, newline="") as entree:
        for ligne in csv.DictReader(entree):
            try:
                lignes.append({"horodatage": ligne["horodatage"],
                               "periode": ligne["periode"],
                               "bpm": float(ligne["bpm"]),
                               "snr": float(ligne["snr"])})
            except Exception:
                continue
    return lignes


def reference(nom, periode):
    valeurs = [l["bpm"] for l in lit_historique(nom)
               if l["periode"] == periode and l["snr"] >= SNR_MINIMAL]
    if len(valeurs) < 2:
        return None
    return {"n": len(valeurs), "moyenne": statistics.fmean(valeurs),
            "ecart_type": statistics.stdev(valeurs)}


def juge(nom, bpm, periode):
    bas, haut = BORNES_ABSOLUES
    ref = reference(nom, periode)
    if ref is None or ref["n"] < MINIMUM_REFERENCE:
        connues = ref["n"] if ref else 0
        return ("reference incomplete pour le {} : {} / {} mesures"
                .format(periode, connues, MINIMUM_REFERENCE), GRIS)
    dispersion = max(ref["ecart_type"], 2.0)
    normalise = abs((bpm - ref["moyenne"]) / dispersion)
    if not (bas <= bpm <= haut):
        return ("hors bornes {:.0f}-{:.0f}, a reprendre".format(bas, haut),
                ROUGE)
    if normalise <= ECARTS_TYPES:
        return ("conforme au {} : moyenne {:.0f} sur {} mesures"
                .format(periode, ref["moyenne"], ref["n"]), VERT)
    return ("ecart inhabituel : {:.1f} ecarts-types sur une moyenne de {:.0f}"
            .format(normalise, ref["moyenne"]), ORANGE)


def ecris(toile, texte, x, y, echelle, couleur, epaisseur=1):
    cv2.putText(toile, sans_accents(texte), (x, y), POLICE, echelle, couleur,
                epaisseur, cv2.LINE_AA)


def mesure(capture, maillage, nom, affiche):
    horodatages = []
    traces = []
    satures = 0.0
    perdus = 0
    debut = time.time()
    while time.time() - debut < FENETRE_POULS:
        ok, image = capture.read()
        if not ok:
            continue
        instant = time.time()
        points = maillage.points(image)
        boites = []
        if points is None:
            perdus += 1
        else:
            valeurs, part, boites = moyennes_rgb(image, points)
            if valeurs is not None:
                horodatages.append(instant)
                traces.append(valeurs)
                satures = part
        for x0, y0, x1, y1 in boites:
            cv2.rectangle(image, (x0, y0), (x1, y1), VERT, 1)
        restant = max(0.0, FENETRE_POULS - (instant - debut))
        avance = int((1.0 - restant / FENETRE_POULS) * (LARGEUR - 80))
        cv2.rectangle(image, (40, HAUTEUR - 40), (LARGEUR - 40, HAUTEUR - 30),
                      (50, 50, 50), -1)
        cv2.rectangle(image, (40, HAUTEUR - 40), (40 + avance, HAUTEUR - 30),
                      VERT, -1)
        if points is None:
            ecris(image, "visage perdu", 40, 60, 1.0, ROUGE, 2)
        else:
            ecris(image, "mesure de {} : {:.0f} s".format(nom, restant),
                  40, 60, 1.0, BLANC, 2)
        affiche(image)
        if cv2.waitKey(1) & 0xFF == 27:
            return None, None, satures, perdus
    if len(horodatages) < int(8 * CADENCE):
        return None, None, satures, perdus
    matrice = reechantillonne(horodatages, traces, CADENCE)
    if matrice is None:
        return None, None, satures, perdus
    brut = pos(matrice, CADENCE)
    if brut is None:
        return None, None, satures, perdus
    bpm, snr = bpm_et_snr(bande_passante(brut, CADENCE), CADENCE)
    return bpm, snr, satures, perdus


def inscrit(capture, visages, nom, affiche, nombre=5):
    pris = 0
    debut = time.time()
    dernier = 0.0
    while pris < nombre and time.time() - debut < 30.0:
        ok, image = capture.read()
        if not ok:
            continue
        visage = visages.detecte(image)
        if visage is not None:
            x, y, w, h = [int(v) for v in visage[:4]]
            cv2.rectangle(image, (x, y), (x + w, y + h), VERT, 2)
            if time.time() - dernier > 0.7:
                visages.ajoute(nom, visages.empreinte(image, visage))
                pris += 1
                dernier = time.time()
        ecris(image, "{} : prise {} / {}".format(nom, pris, nombre), 40, 60,
              1.0, BLANC, 2)
        ecris(image, "bougez un peu la tete entre les prises", 40, 100, 0.7,
              GRIS, 1)
        affiche(image)
        if cv2.waitKey(1) & 0xFF == 27:
            break
    return pris


def main():
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument("--camera", type=int, default=0)
    analyseur.add_argument("--expo", type=int, default=320)
    analyseur.add_argument("--gain", type=int, default=150)
    analyseur.add_argument("--plein-ecran", action="store_true")
    options = analyseur.parse_args()

    peripherique = "/dev/video{}".format(options.camera)
    visages = Visages()
    maillage = Maillage()

    capture = ouvre_camera(options.camera)
    if capture is None:
        raise SystemExit("camera indisponible sur " + peripherique)
    applique_reglages(peripherique, options.expo, options.gain)
    for _ in range(8):
        capture.read()

    cv2.namedWindow("reflect", cv2.WINDOW_NORMAL)
    if options.plein_ecran:
        cv2.setWindowProperty("reflect", cv2.WND_PROP_FULLSCREEN,
                              cv2.WINDOW_FULLSCREEN)

    def affiche(image):
        cv2.imshow("reflect", image)

    lignes = queue.Queue()

    def lecteur():
        while True:
            try:
                lignes.put(input().strip())
            except (EOFError, OSError):
                return

    threading.Thread(target=lecteur, daemon=True).start()

    connus = ", ".join(sorted(set(visages.noms))) or "aucun"
    print("Visages connus : {}".format(connus))
    print("expo {:.1f} ms  gain {}".format(options.expo / 10.0, options.gain))
    print("")
    print("Tapez la commande ici puis Entree :")
    print("  m             mesurer le pouls de la personne reconnue")
    print("  n <nom>       enregistrer un nouveau visage")
    print("  h [nom]       historique")
    print("  o <nom>       oublier")
    print("  q             quitter")

    votes = collections.deque(maxlen=FRAMES_CONCORDANTES)
    nom_stable = None
    resultat = ""
    couleur_resultat = BLANC
    expire = 0.0
    compteur = 0
    depart_fps = time.time()
    fps = 0.0

    try:
        while True:
            ok, image = capture.read()
            if not ok:
                continue
            compteur += 1
            if compteur % 15 == 0:
                fps = 15.0 / (time.time() - depart_fps)
                depart_fps = time.time()

            visage = visages.detecte(image)
            nom = None
            score = 0.0
            if visage is not None:
                nom, score = visages.compare(visages.empreinte(image, visage))
                if score < SEUIL_VISAGE:
                    nom = None
                x, y, w, h = [int(v) for v in visage[:4]]
                couleur = VERT if nom else ORANGE
                cv2.rectangle(image, (x, y), (x + w, y + h), couleur, 2)
                ecris(image, "{} {:.2f}".format(nom or "inconnu", score),
                      x, max(24, y - 10), 0.8, couleur, 2)
            votes.append(nom)
            if len(votes) == FRAMES_CONCORDANTES:
                premier = votes[0]
                if all(v == premier for v in votes):
                    nom_stable = premier

            ecris(image, nom_stable or "personne reconnue", 40, 50, 0.9,
                  BLANC if nom_stable else GRIS, 2)
            ecris(image, "{:.1f} im/s".format(fps), LARGEUR - 180, 50, 0.7,
                  GRIS, 1)
            if resultat and time.time() < expire:
                ecris(image, resultat, 40, HAUTEUR - 60, 0.85,
                      couleur_resultat, 2)
            affiche(image)

            touche = cv2.waitKey(1) & 0xFF
            action = ""
            argument = ""
            if touche in (ord("m"), ord("n"), ord("h"), ord("o"), ord("q")):
                action = chr(touche)
            if not lignes.empty():
                morceaux = lignes.get().split(None, 1)
                if morceaux:
                    action = morceaux[0].lower()[:1]
                    argument = morceaux[1].strip() if len(morceaux) > 1 else ""
            if not action:
                continue

            if action == "q" or touche == 27:
                break
            if action == "m":
                if nom_stable is None:
                    resultat = "personne non reconnue, mesure non enregistree"
                    couleur_resultat = ORANGE
                    expire = time.time() + 4
                    continue
                bpm, snr, satures, perdus = mesure(capture, maillage,
                                                   nom_stable, affiche)
                if bpm is None:
                    resultat = "mesure impossible, visage trop souvent perdu"
                    couleur_resultat = ROUGE
                    expire = time.time() + 6
                    continue
                periode = periode_de(datetime.now().hour)
                print("  {} : {:.1f} bpm | snr {:.1f} dB | satures {:.1f} % | "
                      "images perdues {}".format(nom_stable, bpm, snr,
                                                 satures, perdus))
                if snr < SNR_MINIMAL:
                    resultat = ("{:.0f} bpm, snr {:.1f} dB trop faible, non "
                                "enregistre".format(bpm, snr))
                    couleur_resultat = ORANGE
                else:
                    enregistre(nom_stable, bpm, snr, periode)
                    verdict, couleur_resultat = juge(nom_stable, bpm, periode)
                    resultat = "{:.0f} bpm  snr {:.1f} dB  {}".format(
                        bpm, snr, verdict)
                print("  -> " + resultat)
                expire = time.time() + 10
                votes.clear()
            if action == "n":
                nouveau = argument
                if not nouveau:
                    print("  usage : n <nom>")
                if nouveau:
                    pris = inscrit(capture, visages, nouveau, affiche)
                    score = coherence(visages, nouveau)
                    print("  {} empreintes pour {}{}".format(
                        pris, nouveau,
                        "" if score is None
                        else "  coherence {:.2f}{}".format(
                            score, "  (a refaire)" if score < 0.6 else "")))
                    votes.clear()
                    nom_stable = None
            if action == "h":
                cible = argument or nom_stable
                if not cible:
                    print("  personne non reconnue, usage : h <nom>")
                    continue
                passees = lit_historique(cible)
                fiables = [l for l in passees if l["snr"] >= SNR_MINIMAL]
                print("  {} : {} mesures dont {} fiables"
                      .format(cible, len(passees), len(fiables)))
                for periode, _, _ in PERIODES:
                    valeurs = [l["bpm"] for l in fiables
                               if l["periode"] == periode]
                    if valeurs:
                        print("    {:11} {:.0f} bpm sur {} mesures"
                              .format(periode, statistics.fmean(valeurs),
                                      len(valeurs)))
                for ligne in fiables[-5:]:
                    print("    {}  {:.0f} bpm  snr {:.1f}"
                          .format(ligne["horodatage"].replace("T", " "),
                                  ligne["bpm"], ligne["snr"]))
            if action == "o":
                cible = argument
                if not cible:
                    print("  usage : o <nom>")
                if cible:
                    print("  oublie" if visages.oublie(cible)
                          else "  nom inconnu")
                    votes.clear()
                    nom_stable = None
    except KeyboardInterrupt:
        pass
    finally:
        capture.release()
        cv2.destroyAllWindows()
        print("Fin.")


if __name__ == "__main__":
    main()
