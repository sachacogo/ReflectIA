#!/usr/bin/env python3

import argparse
import collections
import csv
import json
import os
import re
import subprocess
import statistics
import threading
import time
import unicodedata
import urllib.request
from datetime import datetime

import cv2
import numpy as np

TAUX = 16000
BLOC = 1280
SILENCE_FIN = 0.7
PAROLE_MAX = 8.0
PAROLE_MIN = 0.4
SEUIL_PAROLE = 0.020
TAMPON_BLOCS = 25

DOSSIER = os.path.dirname(os.path.abspath(__file__))
BASE_VISAGES = os.path.join(DOSSIER, "empreintes.npz")
DOSSIER_HISTORIQUE = os.path.join(DOSSIER, "historique")
MODELE_YUNET = os.path.join(DOSSIER, "face_detection_yunet_2023mar.onnx")
MODELE_SFACE = os.path.join(DOSSIER, "face_recognition_sface_2021dec.onnx")
MODELE_MAILLAGE = os.path.join(DOSSIER, "face_landmarker.task")

SEUIL_VISAGE = 0.363
FRAMES_CONCORDANTES = 8
IDENTIFICATION_MAX = 6.0

LARGEUR = 1280
HAUTEUR = 720
CADENCE = 30.0
FENETRE_POULS = 20.0
BANDE = (0.7, 4.0)
REGIONS = ((151, 0.060, 0.035), (50, 0.045, 0.030), (280, 0.045, 0.030))

SNR_MINIMAL = 5.0
MINIMUM_REFERENCE = 5
ECARTS_TYPES = 2.5
BORNES_ABSOLUES = (45.0, 110.0)
PERIODES = (("matin", 5, 12), ("apres-midi", 12, 18), ("soir", 18, 29))

OLLAMA = "http://127.0.0.1:11434/api/chat"
EXPOSITION_MAX = 320
ATTENTE_LECTURE = 6.0

BLANC = (230, 230, 230)
GRIS = (130, 130, 130)
VERT = (120, 230, 150)
ORANGE = (90, 180, 250)
POLICE = cv2.FONT_HERSHEY_DUPLEX

SYSTEME = (
    "Tu es l'assistant d'un miroir connecte. Tu reponds en francais, en deux "
    "phrases au maximum, sans formule de politesse. Aucune donnee ne quitte le "
    "miroir. Si on te demande une mesure de pouls ou un historique, dis "
    "simplement que tu t'en occupes."
)


def sans_accents(texte):
    plat = unicodedata.normalize("NFD", texte)
    return "".join(c for c in plat if unicodedata.category(c) != "Mn")


class FluxAudio:

    def __init__(self, peripherique):
        commande = ["arecord", "-q", "-f", "S16_LE", "-r", str(TAUX),
                    "-c", "1", "-t", "raw"]
        if peripherique:
            commande[1:1] = ["-D", peripherique]
        self.proc = subprocess.Popen(commande, stdout=subprocess.PIPE,
                                     stderr=subprocess.DEVNULL)
        self.file = collections.deque(maxlen=TAMPON_BLOCS)
        self.actif = True
        threading.Thread(target=self._boucle, daemon=True).start()

    def _boucle(self):
        taille = BLOC * 2
        while self.actif:
            donnees = self.proc.stdout.read(taille)
            if not donnees or len(donnees) < taille:
                break
            self.file.append(donnees)

    def bloc(self):
        while not self.file and self.actif:
            time.sleep(0.004)
        if not self.file:
            return np.zeros(BLOC, dtype=np.int16)
        return np.frombuffer(self.file.popleft(), dtype=np.int16)

    def vide(self):
        self.file.clear()

    def ferme(self):
        self.actif = False
        try:
            self.proc.terminate()
        except Exception:
            pass


class Interface:

    def __init__(self, largeur, hauteur, plein_ecran, actif):
        self.largeur = largeur
        self.hauteur = hauteur
        self.actif = actif
        self.etat = "veille"
        self.nom = None
        self.question = ""
        self.reponse = ""
        self.pouls = ""
        self.couleur_pouls = BLANC
        self.apercu = None
        self.niveau = 0.0
        if not self.actif:
            return
        cv2.namedWindow("reflect", cv2.WINDOW_NORMAL)
        if plein_ecran:
            cv2.setWindowProperty("reflect", cv2.WND_PROP_FULLSCREEN,
                                  cv2.WINDOW_FULLSCREEN)
        else:
            cv2.resizeWindow("reflect", largeur, hauteur)

    def ecris(self, toile, texte, x, y, echelle, couleur, epaisseur=1):
        cv2.putText(toile, sans_accents(texte), (x, y), POLICE, echelle,
                    couleur, epaisseur, cv2.LINE_AA)

    def decoupe(self, texte, echelle, epaisseur, maximum):
        mots = sans_accents(texte).split()
        lignes = []
        courante = ""
        for mot in mots:
            essai = (courante + " " + mot).strip()
            (largeur, _), _ = cv2.getTextSize(essai, POLICE, echelle,
                                              epaisseur)
            if largeur > maximum and courante:
                lignes.append(courante)
                courante = mot
            else:
                courante = essai
        if courante:
            lignes.append(courante)
        return lignes

    def dessine(self):
        if not self.actif:
            return
        toile = np.zeros((self.hauteur, self.largeur, 3), dtype=np.uint8)
        marge = int(self.largeur * 0.06)
        utile = self.largeur - 2 * marge
        maintenant = datetime.now()

        echelle_heure = self.hauteur / 180.0
        self.ecris(toile, maintenant.strftime("%H:%M"), marge,
                   int(self.hauteur * 0.18), echelle_heure, BLANC, 3)
        jours = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi",
                 "dimanche")
        mois = ("janvier", "fevrier", "mars", "avril", "mai", "juin",
                "juillet", "aout", "septembre", "octobre", "novembre",
                "decembre")
        date = "{} {} {}".format(jours[maintenant.weekday()], maintenant.day,
                                 mois[maintenant.month - 1])
        self.ecris(toile, date, marge, int(self.hauteur * 0.235),
                   self.hauteur / 700.0, GRIS, 1)

        if self.nom:
            texte = self.nom
            echelle = self.hauteur / 600.0
            (largeur_texte, _), _ = cv2.getTextSize(sans_accents(texte),
                                                    POLICE, echelle, 1)
            self.ecris(toile, texte, self.largeur - marge - largeur_texte,
                       int(self.hauteur * 0.12), echelle, GRIS, 1)

        y = int(self.hauteur * 0.40)
        if self.etat != "veille":
            self.ecris(toile, self.etat, marge, y, self.hauteur / 750.0,
                       GRIS, 1)
        y += int(self.hauteur * 0.065)

        if self.etat == "a l'ecoute":
            hauteur_barre = int(self.hauteur * 0.012)
            pleine = int(min(1.0, self.niveau / 0.3) * utile)
            cv2.rectangle(toile, (marge, y - hauteur_barre),
                          (marge + utile, y), (40, 40, 40), -1)
            if pleine > 0:
                cv2.rectangle(toile, (marge, y - hauteur_barre),
                              (marge + pleine, y), VERT, -1)
            y += int(self.hauteur * 0.05)

        if self.question:
            for ligne in self.decoupe(self.question, self.hauteur / 820.0, 1,
                                      utile):
                self.ecris(toile, ligne, marge, y, self.hauteur / 820.0, GRIS,
                           1)
                y += int(self.hauteur * 0.048)
            y += int(self.hauteur * 0.018)

        if self.reponse:
            for ligne in self.decoupe(self.reponse, self.hauteur / 640.0, 1,
                                      utile):
                self.ecris(toile, ligne, marge, y, self.hauteur / 640.0, BLANC,
                           1)
                y += int(self.hauteur * 0.060)

        if self.pouls:
            self.ecris(toile, self.pouls, marge,
                       int(self.hauteur * 0.92), self.hauteur / 700.0,
                       self.couleur_pouls, 1)

        if self.apercu is not None:
            cible = int(self.largeur * 0.18)
            petit = cv2.resize(self.apercu,
                               (cible, int(cible * self.apercu.shape[0]
                                           / self.apercu.shape[1])))
            h, w = petit.shape[:2]
            x0 = self.largeur - w - 12
            y0 = self.hauteur - h - 12
            toile[y0:y0 + h, x0:x0 + w] = petit

        cv2.imshow("reflect", toile)
        cv2.waitKey(1)

    def veille(self):
        self.etat = "veille"
        self.nom = None
        self.question = ""
        self.reponse = ""
        self.pouls = ""
        self.apercu = None
        self.niveau = 0.0
        self.dessine()

    def ferme(self):
        if self.actif:
            cv2.destroyAllWindows()


def capture_parole(flux, seuil, interface):
    flux.vide()
    morceaux = []
    debut = time.time()
    dernier_son = None
    crete_max = 0.0
    while True:
        bloc = flux.bloc()
        morceaux.append(bloc)
        crete = float(np.abs(bloc).max()) / 32768.0
        crete_max = max(crete_max, crete)
        if interface is not None:
            interface.niveau = crete
            interface.dessine()
        maintenant = time.time()
        ecoule = maintenant - debut
        if crete >= seuil:
            dernier_son = maintenant
        if ecoule >= PAROLE_MAX:
            break
        if dernier_son is None:
            if ecoule >= 2.5:
                return None, ecoule, crete_max
            continue
        if ecoule >= PAROLE_MIN and maintenant - dernier_son >= SILENCE_FIN:
            break
    audio = np.concatenate(morceaux).astype(np.float32) / 32768.0
    duree = len(audio) / float(TAUX)
    if crete_max < seuil:
        return None, duree, crete_max
    return audio, duree, crete_max


class Reveil:

    def __init__(self, mot, seuil):
        from openwakeword.model import Model
        import openwakeword.utils
        self.seuil = seuil
        try:
            self.modele = Model(wakeword_models=[mot],
                                inference_framework="onnx")
        except Exception:
            openwakeword.utils.download_models()
            self.modele = Model(wakeword_models=[mot],
                                inference_framework="onnx")

    def entend(self, bloc):
        return max(self.modele.predict(bloc).values()) > self.seuil

    def oublie(self):
        self.modele.reset()


def v4l2_applique(peripherique, reglages):
    if not reglages:
        return
    args = ",".join("{}={}".format(c, v) for c, v in reglages.items())
    subprocess.run(["v4l2-ctl", "-d", peripherique, "--set-ctrl", args],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def v4l2_lit(peripherique, controle):
    sortie = subprocess.run(["v4l2-ctl", "-d", peripherique,
                             "--get-ctrl", controle],
                            capture_output=True, text=True)
    try:
        return int(sortie.stdout.strip().split(":")[1])
    except Exception:
        return None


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


def calibre_exposition(capture, peripherique):
    v4l2_applique(peripherique, {"auto_exposure": 3,
                                 "exposure_dynamic_framerate": 0,
                                 "power_line_frequency": 1})
    debut = time.time()
    while time.time() - debut < 1.5:
        capture.read()
    expo = v4l2_lit(peripherique, "exposure_time_absolute") or EXPOSITION_MAX
    expo = max(1, min(int(expo), EXPOSITION_MAX))
    v4l2_applique(peripherique, {"auto_exposure": 1,
                                 "exposure_time_absolute": expo,
                                 "white_balance_automatic": 0})
    return expo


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
        if not os.path.exists(BASE_VISAGES):
            return
        donnees = np.load(BASE_VISAGES, allow_pickle=True)
        cles = list(donnees.keys())
        cle_noms = next((c for c in cles
                         if c in ("noms", "labels", "names", "nom")), None)
        cle_vecteurs = next((c for c in cles
                             if c in ("empreintes", "vecteurs", "embeddings",
                                      "features", "signatures")), None)
        if cle_noms is None or cle_vecteurs is None:
            print("Base de visages illisible (cles : {}), elle est ignoree."
                  .format(", ".join(cles)))
            return
        self.noms = [str(n) for n in donnees[cle_noms]]
        self.empreintes = donnees[cle_vecteurs].astype(np.float32)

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
        vecteur = self.encodeur.feature(aligne)
        return np.asarray(vecteur, dtype=np.float32).reshape(-1)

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


def identifie(capture, visages, interface):
    debut = time.time()
    votes = collections.deque(maxlen=FRAMES_CONCORDANTES)
    while time.time() - debut < IDENTIFICATION_MAX:
        ok, image = capture.read()
        if not ok:
            continue
        visage = visages.detecte(image)
        nom = None
        score = 0.0
        if visage is not None:
            nom, score = visages.compare(visages.empreinte(image, visage))
            if score < SEUIL_VISAGE:
                nom = None
        votes.append(nom)
        if interface is not None:
            if interface.apercu is not None or interface.avec_apercu:
                apercu = image.copy()
                if visage is not None:
                    x, y, w, h = [int(v) for v in visage[:4]]
                    cv2.rectangle(apercu, (x, y), (x + w, y + h), VERT, 2)
                interface.apercu = apercu
            interface.dessine()
        if len(votes) == FRAMES_CONCORDANTES:
            premier = votes[0]
            if premier is not None and all(v == premier for v in votes):
                return premier, time.time() - debut
            if all(v is None for v in votes):
                return None, time.time() - debut
    return None, time.time() - debut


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
    for indice, fx, fy in REGIONS:
        cx = int(points[indice].x * largeur)
        cy = int(points[indice].y * hauteur)
        dx = max(4, int(largeur_visage * fx))
        dy = max(4, int(largeur_visage * fy))
        x0, x1 = max(0, cx - dx), min(largeur, cx + dx)
        y0, y1 = max(0, cy - dy), min(hauteur, cy + dy)
        if x1 > x0 and y1 > y0:
            masque[y0:y1, x0:x1] = 1
    if int(masque.sum()) < 200:
        return None, 0.0
    pixels = image[masque == 1].astype(np.float32)
    satures = float((pixels.max(axis=1) >= 250).mean() * 100.0)
    bleu = pixels[:, 0].mean()
    vert = pixels[:, 1].mean()
    rouge = pixels[:, 2].mean()
    return (rouge, vert, bleu), satures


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
        normalise = bloc / moyennes
        projete = projection @ normalise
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


def mesure_pouls(capture, maillage, peripherique, interface,
                 duree=FENETRE_POULS):
    expo = calibre_exposition(capture, peripherique)
    horodatages = []
    traces = []
    satures = 0.0
    perdus = 0
    debut = time.time()
    while time.time() - debut < duree:
        ok, image = capture.read()
        if not ok:
            continue
        instant = time.time()
        points = maillage.points(image)
        if points is None:
            perdus += 1
        else:
            valeurs, part_saturee = moyennes_rgb(image, points)
            if valeurs is not None:
                horodatages.append(instant)
                traces.append(valeurs)
                satures = part_saturee
        if interface is not None:
            restant = max(0.0, duree - (instant - debut))
            if points is None:
                interface.etat = "visage perdu, revenez au centre"
            else:
                interface.etat = "mesure en cours, {:.0f} s".format(restant)
            if interface.avec_apercu:
                interface.apercu = image.copy()
            interface.dessine()
    if len(horodatages) < int(8 * CADENCE):
        return None, None, satures, expo
    matrice = reechantillonne(horodatages, traces, CADENCE)
    if matrice is None:
        return None, None, satures, expo
    brut = pos(matrice, CADENCE)
    if brut is None:
        return None, None, satures, expo
    filtre = bande_passante(brut, CADENCE)
    bpm, snr = bpm_et_snr(filtre, CADENCE)
    return bpm, snr, satures, expo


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
        manque = MINIMUM_REFERENCE - connues
        return ("Pas encore de reference pour le {} : {} mesures fiables sur "
                "les {} necessaires, encore {} a faire."
                .format(periode, connues, MINIMUM_REFERENCE, manque))
    ecart = bpm - ref["moyenne"]
    dispersion = max(ref["ecart_type"], 2.0)
    normalise = abs(ecart / dispersion)
    if normalise <= ECARTS_TYPES and bas <= bpm <= haut:
        return ("Conforme a votre habitude du {} : moyenne de {:.0f} sur {} "
                "mesures.".format(periode, ref["moyenne"], ref["n"]))
    if not (bas <= bpm <= haut):
        return ("Valeur hors des bornes retenues ({:.0f}-{:.0f}), a reprendre."
                .format(bas, haut))
    return ("Ecart inhabituel pour le {} : {:.0f} en moyenne, soit {:.1f} "
            "ecarts-types. Une seule mesure ne prouve rien, reprenez-la au "
            "calme.".format(periode, ref["moyenne"], normalise))


def resume_historique(nom):
    lignes = lit_historique(nom)
    fiables = [l for l in lignes if l["snr"] >= SNR_MINIMAL]
    if not fiables:
        return "Aucune mesure fiable enregistree pour le moment."
    morceaux = []
    for periode, _, _ in PERIODES:
        valeurs = [l["bpm"] for l in fiables if l["periode"] == periode]
        if valeurs:
            morceaux.append("{} : {:.0f} bpm sur {} mesures"
                            .format(periode, statistics.fmean(valeurs),
                                    len(valeurs)))
    derniere = fiables[-1]
    return ("{} mesures fiables. {}. Derniere : {:.0f} bpm le {}."
            .format(len(fiables), " ; ".join(morceaux) or "aucune moyenne",
                    derniere["bpm"],
                    derniere["horodatage"].replace("T", " a ")))


class Transcription:

    def __init__(self, taille, appareil, calcul):
        from faster_whisper import WhisperModel
        self.modele = WhisperModel(taille, device=appareil,
                                   compute_type=calcul)
        self.modele.transcribe(np.zeros(TAUX, dtype=np.float32),
                               language="fr", beam_size=1)

    def texte(self, audio):
        segments, _ = self.modele.transcribe(
            audio, language="fr", beam_size=1, vad_filter=False,
            condition_on_previous_text=False, temperature=0.0)
        return " ".join(s.text.strip() for s in segments).strip()


def interroge_slm(modele, messages, delai=120):
    corps = {"model": modele, "messages": messages, "stream": False,
             "keep_alive": -1,
             "options": {"temperature": 0.2, "num_predict": 70,
                         "num_ctx": 2048, "top_p": 0.9}}
    requete = urllib.request.Request(
        OLLAMA, data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(requete, timeout=delai) as reponse:
        charge = json.loads(reponse.read().decode("utf-8"))
    return (charge.get("message", {}).get("content", "").strip(),
            charge.get("eval_count", 0))


def prechauffe_slm(modele):
    corps = {"model": modele, "messages": [{"role": "user", "content": "ok"}],
             "stream": False, "keep_alive": -1,
             "options": {"num_predict": 1, "num_ctx": 2048}}
    requete = urllib.request.Request(
        OLLAMA, data=json.dumps(corps).encode("utf-8"),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(requete, timeout=180) as reponse:
            reponse.read()
        return True
    except Exception:
        return False


MOTS_POULS = ("pou", "pous", "poul", "pouls", "poux", "pool", "pulse", "coeur", "cardiaque", "cardio", "battement", "battements", "bpm", "rythme")
MOTS_HISTORIQUE = ("historique", "habitude", "mesures", "moyenne",
                   "derniere fois", "evolution")
MOTS_HEURE = ("heure",)


def contient(texte, mots):
    return any(re.search(r"\b" + m + r"\b", texte) for m in mots)


def intention(texte):
    minuscule = sans_accents(texte).lower()
    if contient(minuscule, MOTS_POULS):
        return "pouls"
    if contient(minuscule, MOTS_HISTORIQUE):
        return "historique"
    if contient(minuscule, MOTS_HEURE):
        return "heure"
    return None


def action_pouls(nom, capture, maillage, peripherique, interface):
    if nom is None:
        return ("Je ne sais pas qui vous etes, je ne peux pas ranger la "
                "mesure. Enregistrez-vous d'abord.")
    bpm, snr, satures, expo = mesure_pouls(capture, maillage, peripherique,
                                           interface)
    if interface is not None:
        interface.etat = ""
    if bpm is None:
        return "Mesure impossible, pas assez d'images du visage."
    print("  [bpm {:.1f} | snr {:.1f} dB | satures {:.1f} % | expo {:.1f} ms]"
          .format(bpm, snr, satures, expo / 10.0))
    if interface is not None:
        interface.pouls = "{:.0f} bpm   snr {:.1f} dB".format(bpm, snr)
        interface.couleur_pouls = VERT if snr >= SNR_MINIMAL else ORANGE
    if snr < SNR_MINIMAL:
        return ("Mesure peu fiable, {:.1f} dB sous le seuil de {:.0f}, je ne "
                "la garde pas. Plus de lumiere et moins de mouvement."
                .format(snr, SNR_MINIMAL))
    periode = periode_de(datetime.now().hour)
    enregistre(nom, bpm, snr, periode)
    return "{:.0f} battements par minute. {}".format(bpm,
                                                     juge(nom, bpm, periode))


def enregistre_visage(capture, visages, nom, interface, nombre=5):
    pris = 0
    debut = time.time()
    while pris < nombre and time.time() - debut < 25.0:
        ok, image = capture.read()
        if not ok:
            continue
        visage = visages.detecte(image)
        if visage is None:
            continue
        visages.ajoute(nom, visages.empreinte(image, visage))
        pris += 1
        print("  [prise {}/{}]".format(pris, nombre))
        if interface is not None:
            interface.etat = "prise {} sur {}".format(pris, nombre)
            interface.apercu = image.copy()
            interface.dessine()
        time.sleep(0.6)
    return pris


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


def patiente(interface, duree):
    debut = time.time()
    while time.time() - debut < duree:
        if interface is not None and interface.actif:
            interface.dessine()
            time.sleep(0.05)
        else:
            time.sleep(0.1)


def boucle(options):
    peripherique_video = "/dev/video{}".format(options.camera)

    print("Chargement.")
    visages = Visages()
    maillage = Maillage()
    reveil = Reveil(options.mot, options.seuil)
    transcription = Transcription(options.whisper, options.appareil,
                                  options.calcul)
    if not prechauffe_slm(options.slm):
        print("Attention : Ollama n'a pas repondu, la premiere question sera "
              "lente.")
    flux = FluxAudio(options.micro)

    interface = Interface(options.ecran[0], options.ecran[1],
                          options.plein_ecran, not options.sans_affichage)
    interface.avec_apercu = options.apercu
    interface.veille()

    connus = ", ".join(sorted(set(visages.noms))) or "aucun"
    print("Visages connus : {}".format(connus))
    print("En veille. Dites le mot d'activation ({}).".format(options.mot))

    try:
        while True:
            flux.vide()
            reveil.oublie()
            while not reveil.entend(flux.bloc()):
                interface.dessine()
            print("\n  [mot d'activation entendu]")

            interface.etat = "je vous regarde"
            interface.dessine()

            capture = ouvre_camera(options.camera)
            if capture is None:
                print("  [camera indisponible]")
                interface.veille()
                continue

            nom, duree_identification = identifie(capture, visages, interface)
            interface.nom = nom
            if nom:
                print("  [identifie : {} en {:.2f} s]"
                      .format(nom, duree_identification))
            else:
                print("  [non identifie en {:.2f} s]"
                      .format(duree_identification))

            interface.etat = "a l'ecoute"
            interface.apercu = None
            interface.dessine()

            audio, duree_parole, crete = capture_parole(flux, options.parole,
                                                        interface)
            if audio is None:
                print("  [rien entendu, crete {:.3f}, retour en veille]"
                      .format(crete))
                capture.release()
                interface.veille()
                continue

            interface.etat = "je transcris"
            interface.niveau = 0.0
            interface.dessine()

            depart = time.time()
            texte = transcription.texte(audio)
            duree_transcription = time.time() - depart
            if not texte:
                print("  [transcription vide, retour en veille]")
                capture.release()
                interface.veille()
                continue
            print('  Vous : "{}"   [{:.1f} s de parole, transcription {:.2f} s]'
                  .format(texte, duree_parole, duree_transcription))
            interface.question = texte

            quoi = intention(texte)
            duree_slm = 0.0
            tokens = 0
            depart = time.time()
            if quoi == "pouls":
                interface.etat = "mesure en cours"
                interface.dessine()
                reponse = action_pouls(nom, capture, maillage,
                                       peripherique_video, interface)
            elif quoi == "historique":
                interface.etat = "je consulte votre historique"
                interface.dessine()
                reponse = (resume_historique(nom) if nom else
                           "Je ne sais pas qui vous etes, pas d'historique.")
            elif quoi == "heure":
                reponse = "Il est {}.".format(datetime.now().strftime("%H h %M"))
            else:
                interface.etat = "je reflechis"
                interface.dessine()
                messages = [{"role": "system", "content": SYSTEME}]
                if nom:
                    messages.append({"role": "system",
                                     "content": "La personne devant le miroir "
                                                "est " + nom + "."})
                messages.append({"role": "user", "content": texte})
                debut_slm = time.time()
                try:
                    reponse, tokens = interroge_slm(options.slm, messages)
                except Exception as erreur:
                    reponse = "Le modele de langage n'a pas repondu."
                    print("  [erreur slm : {}]".format(erreur))
                duree_slm = time.time() - debut_slm
            duree_action = time.time() - depart - duree_slm

            print("  Miroir : {}".format(reponse))
            print("  [parole {:.1f} s | transcription {:.2f} s | slm {:.2f} s "
                  "({} tokens) | action {:.2f} s]"
                  .format(duree_parole, duree_transcription, duree_slm, tokens,
                          duree_action))
            print("  [latence hors action : {:.2f} s]"
                  .format(duree_transcription + duree_slm))

            capture.release()
            interface.etat = ""
            interface.reponse = reponse
            interface.apercu = None
            patiente(interface, ATTENTE_LECTURE)
            interface.veille()
            print("\n  [camera eteinte, retour en veille]")
    except KeyboardInterrupt:
        print("\nArret.")
    finally:
        flux.ferme()
        interface.ferme()


def console(options):
    visages = Visages()
    interface = Interface(options.ecran[0], options.ecran[1],
                          options.plein_ecran, not options.sans_affichage)
    interface.avec_apercu = True
    interface.dessine()
    print("commandes : nouveau <nom> | liste | oublier <nom> | quitte")
    try:
        while True:
            try:
                ligne = input("> ").strip()
            except EOFError:
                return
            if not ligne:
                continue
            morceaux = ligne.split(None, 1)
            commande = morceaux[0].lower()
            argument = morceaux[1].strip() if len(morceaux) > 1 else ""
            if commande in ("quitte", "quitter", "q"):
                return
            if commande == "liste":
                for nom in sorted(set(visages.noms)):
                    total = sum(1 for n in visages.noms if n == nom)
                    score = coherence(visages, nom)
                    if score is None:
                        print("  {} : {} empreinte".format(nom, total))
                    else:
                        print("  {} : {} empreintes, coherence {:.2f}{}"
                              .format(nom, total, score,
                                      "  (a refaire)" if score < 0.6 else ""))
                continue
            if commande == "oublier" and argument:
                print("  oublie" if visages.oublie(argument)
                      else "  nom inconnu")
                continue
            if commande == "nouveau" and argument:
                capture = ouvre_camera(options.camera)
                if capture is None:
                    print("  camera indisponible")
                    continue
                print("  regardez la camera, bougez un peu la tete")
                interface.nom = argument
                pris = enregistre_visage(capture, visages, argument, interface)
                capture.release()
                interface.apercu = None
                interface.etat = ""
                interface.dessine()
                print("  {} empreintes pour {}".format(pris, argument))
                score = coherence(visages, argument)
                if score is not None:
                    print("  coherence interne {:.2f}{}"
                          .format(score, "  (a refaire)" if score < 0.6
                                  else ""))
                continue
            print("  commandes : nouveau <nom> | liste | oublier <nom> | "
                  "quitte")
    finally:
        interface.ferme()


def taille_ecran(valeur):
    try:
        largeur, hauteur = valeur.lower().split("x")
        return (int(largeur), int(hauteur))
    except Exception:
        raise argparse.ArgumentTypeError("format attendu : 1920x1080")


def main():
    analyseur = argparse.ArgumentParser()
    analyseur.add_argument("--mot", default="alexa")
    analyseur.add_argument("--seuil", type=float, default=0.5)
    analyseur.add_argument("--parole", type=float, default=SEUIL_PAROLE)
    analyseur.add_argument("--micro", default="plughw:CARD=Webcam,DEV=0")
    analyseur.add_argument("--camera", type=int, default=0)
    analyseur.add_argument("--whisper", default="base")
    analyseur.add_argument("--appareil", default="cpu")
    analyseur.add_argument("--calcul", default="int8")
    analyseur.add_argument("--slm", default="qwen2.5:3b")
    analyseur.add_argument("--ecran", type=taille_ecran, default=(1280, 720))
    analyseur.add_argument("--plein-ecran", action="store_true")
    analyseur.add_argument("--apercu", action="store_true")
    analyseur.add_argument("--sans-affichage", action="store_true")
    analyseur.add_argument("--inscription", action="store_true")
    options = analyseur.parse_args()
    if options.inscription:
        console(options)
    else:
        boucle(options)


if __name__ == "__main__":
    main()
