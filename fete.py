"""« C'est la fete » : musique sur l'enceinte et LEDs en folie.

Tout tourne dans un fil separe : le miroir reste reactif, et dire
« c'est la fete » une seconde fois arrete la fete en cours.

Audio : joue ~/reflect/fete.wav s'il existe, sinon synthetise une fanfare.
LEDs  : arc-en-ciel tournant. Si leds.py est absent ou le bus indisponible,
        seul le son part — rien ne plante.
"""

import colorsys
import math
import pathlib
import threading
import time

import numpy as np

DUREE = 12.0
LUMINOSITE = 0.35
TOURS_PAR_SECONDE = 0.8
FICHIER = pathlib.Path(__file__).resolve().parent / "fete.wav"

_stop = threading.Event()
_fil = None

# --- fanfare de secours, si aucun fichier n'est fourni ---------------------
# La Do Mi Sol, montee puis descente, sur un rythme sautillant.
_MELODIE = [
    (523.25, 0.16), (659.25, 0.16), (783.99, 0.16), (1046.50, 0.32),
    (783.99, 0.16), (1046.50, 0.48),
    (880.00, 0.16), (1046.50, 0.16), (1174.66, 0.16), (1396.91, 0.48),
    (1046.50, 0.16), (880.00, 0.16), (783.99, 0.16), (659.25, 0.48),
]


def _fanfare(fe=22050):
    """Synthetise la melodie, avec une enveloppe douce pour eviter les clics."""
    morceaux = []
    for freq, duree in _MELODIE:
        n = int(fe * duree)
        t = np.arange(n) / fe
        onde = (0.55 * np.sin(2 * np.pi * freq * t)
                + 0.25 * np.sin(4 * np.pi * freq * t)
                + 0.12 * np.sin(6 * np.pi * freq * t))
        attaque = min(int(0.008 * fe), n // 4)
        chute = min(int(0.05 * fe), n // 2)
        env = np.ones(n)
        env[:attaque] = np.linspace(0, 1, attaque)
        env[-chute:] = np.linspace(1, 0, chute)
        morceaux.append((onde * env * 0.35).astype("float32"))
        morceaux.append(np.zeros(int(fe * 0.02), dtype="float32"))
    return np.concatenate(morceaux), fe


def _jouer():
    try:
        import sounddevice as sd
    except Exception as e:
        print(f"[fete] audio indisponible : {e}")
        return
    try:
        if FICHIER.exists():
            import soundfile as sf
            son, fe = sf.read(str(FICHIER), dtype="float32")
        else:
            son, fe = _fanfare()
        if son.ndim == 1:
            son = son.reshape(-1, 1)
        bloc = 1024
        flux = sd.OutputStream(samplerate=fe, channels=son.shape[1],
                               dtype="float32")
        flux.start()
        for i in range(0, len(son), bloc):
            if _stop.is_set():
                break
            flux.write(son[i:i + bloc])
        flux.stop()
        flux.close()
    except Exception as e:
        print(f"[fete] lecture impossible : {e}")


def _animer():
    try:
        import leds
    except Exception:
        return
    n = getattr(leds, "NB_LEDS", 24)
    debut = time.monotonic()
    try:
        while not _stop.is_set():
            ecoule = time.monotonic() - debut
            if ecoule > DUREE:
                break
            # un arc-en-ciel qui tourne, plus une pulsation sur la luminosite
            decalage = (ecoule * TOURS_PAR_SECONDE) % 1.0
            pulse = 0.65 + 0.35 * abs(math.sin(ecoule * 3.0))
            trame = list(leds._RESET)
            for i in range(n):
                teinte = (i / n + decalage) % 1.0
                r, v, b = colorsys.hsv_to_rgb(teinte, 1.0, 1.0)
                r = int(255 * r * LUMINOSITE * pulse)
                v = int(255 * v * LUMINOSITE * pulse)
                b = int(255 * b * LUMINOSITE * pulse)
                for octet in (v, r, b):
                    trame += [leds._BIT_1 if octet & (1 << (7 - k))
                              else leds._BIT_0 for k in range(8)]
            with leds._verrou:
                if leds._ouvrir():
                    leds._spi.writebytes2(trame + leds._RESET)
                    leds._allume = True
            time.sleep(0.04)
    except Exception as e:
        print(f"[fete] animation interrompue : {e}")
    finally:
        try:
            leds.eteindre()
        except Exception:
            pass


def _fete():
    son = threading.Thread(target=_jouer, daemon=True)
    lum = threading.Thread(target=_animer, daemon=True)
    son.start()
    lum.start()
    son.join(DUREE + 2)
    lum.join(2)
    _stop.set()


def lancer():
    """Demarre la fete, ou l'arrete si elle est deja en cours."""
    global _fil
    if _fil is not None and _fil.is_alive():
        _stop.set()
        return "D'accord, j'arrete la fete."
    _stop.clear()
    _fil = threading.Thread(target=_fete, daemon=True)
    _fil.start()
    return "C'est la fete !"


def arreter():
    _stop.set()


if __name__ == "__main__":
    print(lancer())
    try:
        time.sleep(DUREE + 1)
    except KeyboardInterrupt:
        arreter()
        print("\narrete")
