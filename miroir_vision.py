#!/usr/bin/env python3

import difflib
import threading
import time
from datetime import datetime

import cv2
import numpy as np

import suivi_pouls as V

CAMERA = 0
PERIPHERIQUE = "/dev/video0"
EXPOSITION = 320
GAIN = 100
LARGEUR = 640
HAUTEUR = 480
IDENTIFICATION_MAX = 5.0

_verrou = threading.Lock()
_cap = None
_detecteur = None
_encodeur = None
_landmarker = None
_base = {}
_nom = None
_score = 0.0
_t0 = time.monotonic()
_pret = False
_fil = None


def demarrer(camera=CAMERA, peripherique=PERIPHERIQUE, expo=EXPOSITION,
             gain=GAIN):
    global _detecteur, _encodeur, _landmarker, _base, _pret
    global CAMERA, PERIPHERIQUE, EXPOSITION, GAIN
    CAMERA, PERIPHERIQUE = camera, peripherique
    EXPOSITION, GAIN = expo, gain

    yunet, sface = (V.telecharge(n, u) for n, u in V.MODELES.items())
    _detecteur = cv2.FaceDetectorYN.create(str(yunet), "", (320, 320),
                                           score_threshold=0.85)
    _encodeur = cv2.FaceRecognizerSF.create(str(sface), "")
    _landmarker = V.vision.FaceLandmarker.create_from_options(
        V.vision.FaceLandmarkerOptions(
            base_options=V.mp_python.BaseOptions(
                model_asset_path=V.MODELE_VISAGE),
            running_mode=V.vision.RunningMode.VIDEO, num_faces=1))
    _base = V.charge_base()
    _pret = True
    return sorted(_base)


def personnes():
    return sorted(_base)


def recharge_base():
    global _base
    _base = V.charge_base()
    return sorted(_base)


def camera_allumee():
    with _verrou:
        return _cap is not None


def nom():
    with _verrou:
        return _nom


def score():
    with _verrou:
        return _score


def _ouvre():
    global _cap
    cap = cv2.VideoCapture(CAMERA, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, LARGEUR)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HAUTEUR)
    cap.set(cv2.CAP_PROP_FPS, 30)
    if not cap.isOpened():
        return None
    try:
        V.calibre_exposition(cap, PERIPHERIQUE, EXPOSITION, GAIN)
    except TypeError:
        V.calibre_exposition(cap, PERIPHERIQUE)
    with _verrou:
        _cap = cap
    return cap


def _camera():
    with _verrou:
        cap = _cap
    return cap if cap is not None else _ouvre()


def _identifie(cap):
    global _nom, _score
    recents = []
    debut = time.monotonic()
    while time.monotonic() - debut < IDENTIFICATION_MAX:
        ok, image = cap.read()
        if not ok:
            continue
        image = cv2.flip(image, 1)
        visage = V.plus_grand_visage(image, _detecteur)
        if visage is None:
            recents.append(None)
        else:
            trouve, s = V.identifie(V.empreinte(image, visage, _encodeur),
                                    _base)
            recents.append(trouve)
            with _verrou:
                _score = s
        recents = recents[-V.STABILITE:]
        if len(recents) == V.STABILITE and len(set(recents)) == 1:
            with _verrou:
                _nom = recents[0]
            return recents[0]
    with _verrou:
        _nom = None
    return None


def reveiller(sur_identification=None):
    if not _pret:
        return None
    global _nom, _score, _fil
    with _verrou:
        _nom, _score = None, 0.0

    def travail():
        cap = _camera()
        if cap is None:
            return
        trouve = _identifie(cap)
        if sur_identification:
            sur_identification(trouve)

    _fil = threading.Thread(target=travail, daemon=True)
    _fil.start()
    return _fil


def attendre_identification(delai=IDENTIFICATION_MAX + 6.0):
    fil = _fil
    if fil is not None and fil.is_alive():
        fil.join(delai)
    return nom()


def endormir():
    global _cap, _nom, _score
    with _verrou:
        cap, _cap = _cap, None
        _nom, _score = None, 0.0
    if cap is not None:
        cap.release()


def mesurer(duree=V.DUREE_MESURE, sur_seconde=None):
    if not _pret:
        return {"ok": False, "texte": "La chaine de mesure n'est pas prete."}

    cap = _camera()
    if cap is None:
        return {"ok": False,
                "texte": "Je n'arrive pas a allumer la camera."}

    derniere = [-1]

    def afficheur():
        if sur_seconde is None:
            return
        reste = int(round(max(0.0, V.ETAT.lecture()["reste"])))
        if reste != derniere[0]:
            derniere[0] = reste
            sur_seconde(reste)

    personne = attendre_identification()
    bpm, snr, n, perdus = V.mesure_pouls(cap, _landmarker, _t0, duree,
                                         afficheur)

    if bpm is None:
        motif = ("visage perdu trop souvent" if perdus
                 else "trop peu d'images utilisables")
        return {"ok": False, "bpm": None, "snr": None, "nom": personne,
                "echantillons": n, "motif": motif,
                "texte": "Je n'ai pas pu mesurer : restez bien face au "
                         "miroir, sans bouger."}

    retenue = bool(np.isfinite(snr) and snr >= V.SNR_MINIMAL)
    periode = V.periode_de(datetime.now().hour)

    if personne:
        V.ajoute_mesure(personne, bpm, snr, retenue)

    if not retenue:
        texte = (f"Mesure peu fiable, je ne la garde pas. "
                 f"Remettez-vous bien en face, sans bouger.")
        verdict = (f"SNR {snr:+.1f} dB, sous le seuil de "
                   f"{V.SNR_MINIMAL:.0f} dB.")
    elif personne:
        verdict, _ = V.juge(personne, bpm, periode)
        texte = f"{bpm:.0f} battements par minute. {verdict}"
    else:
        verdict = "Je ne sais pas qui vous etes, la mesure n'est pas rangee."
        texte = f"{bpm:.0f} battements par minute. {verdict}"

    return {"ok": True, "bpm": round(float(bpm)), "snr": round(float(snr), 1),
            "nom": personne, "periode": periode, "retenue": retenue,
            "echantillons": n, "images_perdues": perdus,
            "verdict": verdict, "texte": texte}


def plus_proche(demande, seuil=0.65):
    connus = list(_base)
    if not connus:
        return None
    demande = (demande or "").strip().lower()
    if not demande:
        return None
    for n in connus:
        if n.lower() == demande:
            return n
    corr = difflib.get_close_matches(demande, [n.lower() for n in connus],
                                     n=1, cutoff=seuil)
    if not corr:
        return None
    for n in connus:
        if n.lower() == corr[0]:
            return n
    return None


def oublier(demande):
    global _base
    cible = plus_proche(demande)
    if cible is None:
        return None
    base = V.charge_base()
    if cible not in base:
        return None
    del base[cible]
    V.sauve_base(base)
    _base = base
    fichier = V.fichier_de(cible)          # l'historique de pouls part aussi
    try:
        if fichier.exists():
            fichier.unlink()
            print(f"[visage] historique supprime : {fichier}")
    except Exception as e:
        print(f"[visage] historique non supprime : {e}")
    return cible


def enregistrer(nom_personne, sur_avancement=None):
    if not _pret:
        return 0
    global _base
    attendre_identification()
    cap = _camera()
    if cap is None:
        return 0

    def afficheur():
        if sur_avancement:
            sur_avancement(V.ETAT.lecture().get("detail", ""))

    nouvelle = V.enregistre_visage(cap, _detecteur, _encodeur, nom_personne,
                                   afficheur)
    if nouvelle is not None:
        _base = nouvelle
        return len(nouvelle[nom_personne])
    return 0


if __name__ == "__main__":
    print("personnes :", demarrer())
    print("reveil...")
    fil = reveiller(lambda n: print("identifie :", n))
    fil.join()
    print("nom :", nom(), "score :", round(score(), 3))
    if nom():
        print(mesurer(sur_seconde=lambda s: print(" ", s, end="\r")))
    endormir()
