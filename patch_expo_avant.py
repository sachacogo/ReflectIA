#!/usr/bin/env python3

import re
import shutil
import sys

NOUVELLE = '''def _ouvre():
    global _cap
    # Les reglages v4l2 ne sont pris en compte que si le flux n'est PAS encore
    # ouvert : la Brio 100 ignore tout changement d'exposition en cours de
    # streaming. On regle donc AVANT cv2.VideoCapture, pas apres.
    reglages = ("auto_exposure=1,power_line_frequency=1,"
                "exposure_dynamic_framerate=0,white_balance_automatic=0")
    if EXPOSITION > 0:
        reglages += ",exposure_time_absolute=%d,gain=%d" % (EXPOSITION, GAIN)
    subprocess.run(["v4l2-ctl", "-d", PERIPHERIQUE, "--set-ctrl", reglages],
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    cap = cv2.VideoCapture(CAMERA, cv2.CAP_V4L2)
    cap.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
    cap.set(cv2.CAP_PROP_FRAME_WIDTH, LARGEUR)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, HAUTEUR)
    cap.set(cv2.CAP_PROP_FPS, 30)
    cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)
    if not cap.isOpened():
        return None
    for _ in range(8):
        cap.read()

    lu = subprocess.run(["v4l2-ctl", "-d", PERIPHERIQUE, "--get-ctrl",
                         "exposure_time_absolute,gain"],
                        capture_output=True, text=True).stdout.replace("\\n", " ")
    print("[camera] " + lu.strip())

    with _verrou:
        _cap = cap
    return cap
'''


def main():
    chemin = "miroir_vision.py"
    source = open(chemin, encoding="utf-8").read()

    if "pris en compte que si le flux" in source:
        sys.exit("Le patch est deja applique.")

    debut = source.find("def _ouvre():")
    if debut < 0:
        sys.exit("_ouvre() introuvable dans miroir_vision.py")
    fin = source.find("def _camera():", debut)
    if fin < 0:
        sys.exit("_camera() introuvable : la structure du fichier a change.")

    nouveau = source[:debut] + NOUVELLE + "\n\n" + source[fin:]
    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_expo")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    expo = re.search(r"^EXPOSITION = (\d+)", nouveau, re.M)
    gain = re.search(r"^GAIN = (\d+)", nouveau, re.M)
    print("miroir_vision.py : _ouvre() regle la camera AVANT d'ouvrir le flux")
    print("Valeurs actuelles : EXPOSITION = {}, GAIN = {}".format(
        expo.group(1) if expo else "?", gain.group(1) if gain else "?"))
    print("EXPOSITION = 0 relance le balayage automatique (plus lent).")
    print("Retour arriere : cp miroir_vision.py.avant_expo miroir_vision.py")


if __name__ == "__main__":
    main()
