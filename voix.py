import pathlib
import subprocess

import numpy as np
import sounddevice as sd

VOIX_ACTIVEE = True
VITESSE = 1.0
SILENCE_PHRASE = 0.2
VOLUME = 1.0

_DOSSIER = pathlib.Path(__file__).resolve().parent / "modeles_voix"
_MODELE = _DOSSIER / "fr_FR-siwis-medium.onnx"

_voix = None
_config = None
_charge = False


def _charger():
    global _voix, _config, _charge
    if _charge:
        return _voix
    _charge = True
    if not _MODELE.exists():
        print("[voix] modele absent : %s" % _MODELE)
        return None
    try:
        try:
            from piper_tts import PiperVoice, SynthesisConfig
        except ImportError:
            from piper import PiperVoice, SynthesisConfig
        _voix = PiperVoice.load(str(_MODELE))
        _config = SynthesisConfig(length_scale=VITESSE,
                                  volume=VOLUME,
                                  sentence_silence=SILENCE_PHRASE)
        print("[voix] piper pret : %s" % _MODELE.name)
    except Exception as e:
        print("[voix] piper indisponible : %s" % e)
        _voix = None
    return _voix


def _secours(texte):
    try:
        subprocess.run(["espeak-ng", "-v", "fr", "-s", "150", texte],
                       capture_output=True, timeout=30)
    except Exception as e:
        print("[voix] aucun moteur disponible : %s" % e)


def parler(texte, local_uniquement=False, au_debut=None):
    if not VOIX_ACTIVEE or not texte or not texte.strip():
        return
    v = _charger()
    if v is None:
        if au_debut:
            au_debut()
        _secours(texte)
        return
    flux = None
    try:
        for morceau in v.synthesize(texte, _config):
            audio = np.asarray(morceau.audio_float_array, dtype="float32")
            if audio.size == 0:
                continue
            if flux is None:
                if au_debut:
                    au_debut()
                flux = sd.OutputStream(samplerate=morceau.sample_rate,
                                       channels=1, dtype="float32")
                flux.start()
            flux.write(audio)
    except Exception as e:
        print("[voix] echec de synthese : %s" % e)
        if flux is None and au_debut:
            au_debut()
        if flux is None:
            _secours(texte)
    finally:
        if flux is not None:
            try:
                flux.stop()
                flux.close()
            except Exception:
                pass


def prechauffer():
    v = _charger()
    if v is None:
        return False
    try:
        for _ in v.synthesize("bonjour", _config):
            break
        return True
    except Exception:
        return False


if __name__ == "__main__":
    import sys
    phrase = " ".join(sys.argv[1:]) or \
        "Bonjour Sacha, ton pouls est de soixante-douze battements par minute."
    parler(phrase)
