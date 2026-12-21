import re
import subprocess
import sys
import numpy as np
import sounddevice as sd

MICRO = "Brio 100"
TAUX = 16000
DUREE = 4.0
PALIERS = [70, 85, 100, 115, 130]


def source():
    sortie = subprocess.run(["pactl", "list", "sources", "short"],
                            capture_output=True, text=True).stdout
    for ligne in sortie.splitlines():
        if "rio" in ligne and "monitor" not in ligne:
            return ligne.split("\t")[1]
    return None


def volume(nom, pct):
    subprocess.run(["pactl", "set-source-volume", nom, "%d%%" % pct],
                   capture_output=True, text=True)


def mesure():
    audio = sd.rec(int(DUREE * TAUX), samplerate=TAUX, channels=1,
                   dtype="float32", device=MICRO)
    sd.wait()
    audio = audio.reshape(-1)
    return float(np.abs(audio).max()), float(np.sqrt((audio ** 2).mean()))


src = source()
if src is None:
    print("source pulseaudio introuvable")
    sys.exit(1)
print("source : %s" % src)
print("placez-vous a la distance du miroir et parlez a chaque palier\n")

resultats = []
for pct in PALIERS:
    volume(src, pct)
    sd.sleep(400)
    print("gain %3d %%  -> parlez %.0f s..." % (pct, DUREE))
    crete, rms = mesure()
    etat = "ok"
    if crete > 0.95:
        etat = "SATURE"
    elif crete < 0.15:
        etat = "faible"
    print("            crete %.3f   rms %.4f   %s\n" % (crete, rms, etat))
    resultats.append((pct, crete, rms, etat))

print("resume")
for pct, crete, rms, etat in resultats:
    print("  %3d %%   crete %.3f   rms %.4f   seuil mini requis %.4f   %s"
          % (pct, crete, rms, rms / 3.0, etat))

bons = [r for r in resultats if r[1] <= 0.95 and r[2] > 0]
if bons:
    choix = max(bons, key=lambda r: r[2])
    print("\nmeilleur rms sans saturation : gain %d %%" % choix[0])
    print("pour le fixer :  pactl set-source-volume %s %d%%" % (src, choix[0]))
