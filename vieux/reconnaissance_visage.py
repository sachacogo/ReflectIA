import argparse
import sys
import time
import urllib.request
from collections import deque
from pathlib import Path

import cv2
import numpy as np

DEPOT = "https://media.githubusercontent.com/media/opencv/opencv_zoo/main/models"
MODELES = {
    "face_detection_yunet_2023mar.onnx":
        f"{DEPOT}/face_detection_yunet/face_detection_yunet_2023mar.onnx",
    "face_recognition_sface_2021dec.onnx":
        f"{DEPOT}/face_recognition_sface/face_recognition_sface_2021dec.onnx",
}
TAILLE_MINI = 100_000
EMPREINTES = Path("empreintes.npz")
SEUIL = 0.363
NB_ECHANTILLONS = 12
STABILITE = 8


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


def charge_modeles():
    yunet, sface = (telecharge(n, u) for n, u in MODELES.items())
    return (cv2.FaceDetectorYN.create(str(yunet), "", (320, 320),
                                      score_threshold=0.85),
            cv2.FaceRecognizerSF.create(str(sface), ""))


def charge_base():
    if not EMPREINTES.exists():
        return {}
    d = np.load(EMPREINTES, allow_pickle=True)
    return {nom: d[nom] for nom in d.files}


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
    return (meilleur, score) if score >= SEUIL else (None, score)


def ouvre(indice):
    cap = cv2.VideoCapture(indice, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 640)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 480)
    if not cap.isOpened():
        sys.exit("Camera inaccessible.")
    return cap


def ecris(image, texte, couleur, y=24, echelle=0.6):
    cv2.putText(image, texte, (12, y), cv2.FONT_HERSHEY_SIMPLEX, echelle,
                couleur, 2, cv2.LINE_AA)


def cadre(image, visage, texte, couleur):
    x, y, w, h = visage[:4].astype(int)
    cv2.rectangle(image, (x, y), (x + w, y + h), couleur, 2)
    cv2.putText(image, texte, (x, max(22, y - 8)),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, couleur, 2, cv2.LINE_AA)


def enregistrer(nom, detecteur, encodeur, indice):
    base = charge_base()
    cap = ouvre(indice)
    cv2.namedWindow("Enregistrement", cv2.WINDOW_NORMAL)
    recoltees, dernier = [], 0.0
    try:
        while len(recoltees) < NB_ECHANTILLONS:
            ok, image = cap.read()
            if not ok:
                continue
            image = cv2.flip(image, 1)
            visage = plus_grand_visage(image, detecteur)
            if visage is None:
                ecris(image, "aucun visage", (130, 130, 130))
            else:
                cadre(image, visage,
                      f"{len(recoltees)}/{NB_ECHANTILLONS}", (60, 170, 240))
                if time.monotonic() - dernier > 0.4:
                    dernier = time.monotonic()
                    recoltees.append(empreinte(image, visage, encodeur))
            cv2.imshow("Enregistrement", image)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if not recoltees:
        sys.exit("Aucune empreinte capturee.")

    base[nom] = np.array(recoltees, dtype=np.float32)
    np.savez(EMPREINTES, **base)
    m = base[nom] @ base[nom].T
    coherence = float(m[np.triu_indices(len(m), k=1)].mean())
    print(f"{nom} : {len(recoltees)} empreintes, coherence {coherence:.3f}")
    if coherence < 0.6:
        print("Empreintes dispersees, refaites avec un meilleur eclairage.")


def reconnaitre(detecteur, encodeur, indice):
    base = charge_base()
    if not base:
        sys.exit("Personne n'est enregistre. Lancez --enregistrer d'abord.")
    print(f"{len(base)} connue(s) : {', '.join(base)}")

    cap = ouvre(indice)
    cv2.namedWindow("Reconnaissance", cv2.WINDOW_NORMAL)
    recents, annonce, durees = deque(maxlen=STABILITE), None, deque(maxlen=30)

    try:
        while True:
            ok, image = cap.read()
            if not ok:
                continue
            image = cv2.flip(image, 1)
            visage = plus_grand_visage(image, detecteur)

            if visage is None:
                recents.append(None)
                ecris(image, "aucun visage", (130, 130, 130))
            else:
                t0 = time.monotonic()
                nom, score = identifie(empreinte(image, visage, encodeur), base)
                durees.append((time.monotonic() - t0) * 1000)
                recents.append(nom)
                cadre(image, visage, f"{nom or 'inconnu'}  {score:.3f}",
                      (120, 220, 150) if nom else (130, 130, 130))
                ecris(image, f"encodage {sum(durees)/len(durees):.0f} ms",
                      (235, 235, 235))

                if len(recents) == STABILITE and len(set(recents)) == 1:
                    if recents[0] != annonce:
                        annonce = recents[0]
                        print(f"  {annonce or 'inconnu'}   {score:.3f}")

            cv2.imshow("Reconnaissance", image)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), 27):
                break
    except KeyboardInterrupt:
        pass
    finally:
        cap.release()
        cv2.destroyAllWindows()


def main():
    a = argparse.ArgumentParser()
    a.add_argument("--enregistrer", metavar="NOM")
    a.add_argument("--oublier", metavar="NOM")
    a.add_argument("--liste", action="store_true")
    a.add_argument("--camera", type=int, default=0)
    args = a.parse_args()

    if args.liste:
        base = charge_base()
        for nom, v in base.items():
            print(f"  {nom:<20} {len(v)} empreintes")
        if not base:
            print("  Personne n'est enregistre.")
        return

    if args.oublier:
        base = charge_base()
        if args.oublier not in base:
            sys.exit(f"{args.oublier} n'est pas enregistre.")
        del base[args.oublier]
        np.savez(EMPREINTES, **base)
        print(f"{args.oublier} oublie.")
        return

    detecteur, encodeur = charge_modeles()
    if args.enregistrer:
        enregistrer(args.enregistrer, detecteur, encodeur, args.camera)
    else:
        reconnaitre(detecteur, encodeur, args.camera)


if __name__ == "__main__":
    main()
