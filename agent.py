"""
agent.py - voix -> Whisper -> assistant.demander() -> réponse parlée.

Deux modes :
    python agent.py             # mode miroir : en veille, se réveille sur le mot "miroir"
    python agent.py --clavier   # mode test : Entrée = parler, ou tape ton message
"""

import collections
import difflib
import re
import sys
import time
import unicodedata

import numpy as np
import sounddevice as sd
from faster_whisper import WhisperModel

import assistant
import voix

VERSION = "v8"
MODE_CLAVIER = "--clavier" in sys.argv
MODELE_WHISPER = "base"   # "small" est plus précis mais plus lourd (voir slide : tiny/base/small)
FREQ = 16000              # Whisper attend du 16 kHz

# Micro utilise, designe par son NOM et non par son numero : le numero de carte
# change a chaque rebranchement, le nom non. None = peripherique par defaut du
# systeme, a eviter sur le miroir (le defaut se deplace tout seul).
import os as _os
import subprocess as _sp


def _source_micro(motif="Brio"):
    try:
        sortie = _sp.run(["pactl", "list", "sources", "short"],
                         capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    for ligne in sortie.splitlines():
        champs = ligne.split("\t")
        if len(champs) > 1 and motif.lower() in champs[1].lower() \
                and "monitor" not in champs[1]:
            return champs[1]
    return None


_src = _source_micro()
if _src:
    _os.environ["PULSE_SOURCE"] = _src
    _sp.run(["pactl", "set-default-source", _src],
            capture_output=True, text=True)
    print("[micro] source : %s" % _src)
else:
    print("[micro] source Brio introuvable, defaut systeme")

MICRO = "pulse"

# Vocabulaire donné à Whisper (idée de ton ami : il commence par une phrase repérable
# pour détecter le cas où Whisper la recopie par erreur).
VOCABULAIRE = (
    "Conversation avec un miroir connecté. Mots possibles : miroir, pouls, rythme cardiaque, "
    "fréquence cardiaque, bpm, battements par minute, heure, date, aujourd'hui, "
    "météo, température, pluie, soleil, vent."
)
CORRECTIONS = {
    "bébé pm": "bpm",
    "bebe pm": "bpm",
    "b p m": "bpm",
    "rythme cardiac": "rythme cardiaque",
    "métieu": "météo",
}

# ---------- Mot d'activation ----------
MOT_ACTIVATION = "miroir"
TOLERANCE_MOT = 0.75    # 1.0 = exactement "miroir" ; plus bas = plus tolérant (et plus de faux déclenchements)

# ---------- Détection de silence ----------
BLOC = 0.1              # taille d'analyse en secondes
SEUIL_MIN = 0.01        # niveau sonore minimum pour compter comme "parole" (à ajuster)
FACTEUR_BRUIT = 2.4
SEUIL_MAX = 0.045    # plafond : la voix doit toujours passer
PURGE_BLOCS = 25         # blocs jetes a l'ouverture (transitoire du flux)
MESURE_BLOCS = 10       # blocs mesures pour le bruit ambiant
SILENCE_FIN = 1.0       # secondes de silence qui terminent la phrase (commande)
DUREE_MAX = 8.0         # sécurité : on coupe de toute façon (commande)
ATTENTE_PAROLE = 5.0    # si personne ne parle pendant ce temps, on abandonne (commande)
PRE_ROLL = 5            # blocs gardés avant la parole, pour ne pas couper le début
DEBUG_NIVEAU = True    # True pour afficher le seuil et régler le micro

# ---------- Confiance de la transcription ----------
SEUIL_LOGPROB = -1.0    # en dessous, Whisper est trop peu sûr (typique : -0.2 à -0.5 si bien compris)
SEUIL_NO_SPEECH = 0.6   # au-dessus, Whisper pense que ce n'est pas de la parole

print(f"Reflect agent {VERSION} - modèle {assistant.MODEL}")
print("Chargement de Whisper...")
whisper = WhisperModel(MODELE_WHISPER, device="cpu", compute_type="int8")
print("Chargement du modèle de langage en mémoire...")
assistant.precharger()


# ---------- Micro ----------
def calibrer() -> float:
    """Mesure le bruit ambiant et renvoie le seuil de parole."""
    n = int(BLOC * FREQ)
    with sd.InputStream(samplerate=FREQ, channels=1, dtype="float32", blocksize=n,
                        device=MICRO) as flux:
        for _ in range(PURGE_BLOCS):
            flux.read(n)
        niveaux = [float(np.sqrt(np.mean(flux.read(n)[0] ** 2)))
                   for _ in range(MESURE_BLOCS)]
    bruit = float(np.median(niveaux))
    seuil = min(SEUIL_MAX, max(SEUIL_MIN, bruit * FACTEUR_BRUIT))
    if DEBUG_NIVEAU:
        print(f"[micro] bruit ambiant {bruit:.4f} -> seuil {seuil:.4f} "
              f"(min {min(niveaux):.4f} max {max(niveaux):.4f})")
    return seuil


def enregistrer(seuil=None, attente_max=ATTENTE_PAROLE, silence_fin=SILENCE_FIN, duree_max=DUREE_MAX):
    """Écoute jusqu'à la fin d'une phrase. Renvoie (audio, durée) ou (None, 0).
    attente_max=None : attend indéfiniment qu'on parle (mode veille)."""
    if seuil is None:
        seuil = calibrer()
    n = int(BLOC * FREQ)
    pre = collections.deque(maxlen=PRE_ROLL)
    blocs = []
    parole = False
    silence = 0.0
    attente = 0.0
    duree_parole = 0.0

    with sd.InputStream(samplerate=FREQ, channels=1, dtype="float32", blocksize=n,
                        device=MICRO) as flux:
        while True:
            bloc = flux.read(n)[0]
            niveau = float(np.sqrt(np.mean(bloc ** 2)))
            if DEBUG_NIVEAU:
                print(f"[micro] niveau {niveau:.4f} (seuil {seuil:.4f})")

            if niveau > seuil:
                if not parole:
                    blocs = list(pre)
                parole = True
                silence = 0.0
            elif parole:
                silence += BLOC
            else:
                attente += BLOC
                pre.append(bloc)

            if parole:
                blocs.append(bloc)
                duree_parole += BLOC
                if silence >= silence_fin or duree_parole >= duree_max:
                    break
            elif attente_max is not None and attente >= attente_max:
                return None, 0.0

    audio = np.concatenate(blocs)[:, 0]
    return audio, len(audio) / FREQ


def corriger(texte: str) -> str:
    """Nettoie la transcription (idées de ton ami)."""
    if texte.lower().startswith("conversation avec un miroir"):
        return ""            # Whisper a recopié son propre vocabulaire : on ignore
    for faux, juste in CORRECTIONS.items():
        texte = re.sub(re.escape(faux), juste, texte, flags=re.IGNORECASE)
    return texte


def transcrire(audio, prompt=VOCABULAIRE, beam=1, vad=False):
    """Renvoie (texte, logprob le plus bas, no_speech le plus haut)."""
    segments, _ = whisper.transcribe(
        audio, language="fr", initial_prompt=prompt, beam_size=beam,
        vad_filter=vad, temperature=0.0, condition_on_previous_text=False,
    )
    segments = list(segments)
    texte = " ".join(s.text.strip() for s in segments).strip()
    logprob = min((s.avg_logprob for s in segments), default=-9.0)
    no_speech = max((s.no_speech_prob for s in segments), default=1.0)
    return texte, logprob, no_speech


def ecouter(seuil=None):
    """Enregistre puis transcrit une commande. Renvoie (texte, durée enregistrée, durée de transcription).
    texte == None : transcription trop peu sûre."""
    audio, duree = enregistrer(seuil=seuil)
    if audio is None:
        return "", 0.0, 0.0
    debut = time.time()
    texte, logprob, no_speech = transcrire(audio, vad=True)
    t = time.time() - debut
    print(f"[confiance] logprob {logprob:.2f} (seuil {SEUIL_LOGPROB}) | no_speech {no_speech:.2f} (seuil {SEUIL_NO_SPEECH})")
    if logprob < SEUIL_LOGPROB or no_speech > SEUIL_NO_SPEECH:
        return None, duree, t        # on ne l'envoie pas au modèle
    return corriger(texte), duree, t


def bip():
    """Petit son : 'je t'écoute'."""
    try:
        t = np.linspace(0, 0.15, int(FREQ * 0.15), False)
        sd.play((0.2 * np.sin(2 * np.pi * 880 * t)).astype("float32"), FREQ)
        sd.wait()
    except Exception:
        pass


# ---------- Mot d'activation ----------
# >>> C'est CE bloc que Walid remplacera par openWakeWord : il suffit que
# >>> attendre_mot_activation() bloque jusqu'à la détection et renvoie la fin de phrase éventuelle.
def _normaliser(mot: str) -> str:
    mot = unicodedata.normalize("NFD", mot.lower())
    mot = "".join(c for c in mot if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z]", "", mot)


def detecter_mot(texte: str):
    """Cherche 'miroir' (même mal transcrit). Renvoie (trouvé, reste de la phrase)."""
    mots = texte.split()
    for i, m in enumerate(mots):
        n = _normaliser(m)
        if n and difflib.get_close_matches(n, [MOT_ACTIVATION], n=1, cutoff=TOLERANCE_MOT):
            return True, " ".join(mots[i + 1:]).strip(" ,.;:!?")
    return False, ""


def attendre_mot_activation(seuil: float) -> str:
    """Bloque jusqu'à ce que 'miroir' soit prononcé. Renvoie ce qui suit le mot (souvent vide)."""
    while True:
        audio, _ = enregistrer(seuil=seuil, attente_max=None, silence_fin=0.5, duree_max=4.0)
        texte, _, _ = transcrire(audio, prompt="Miroir.", beam=1)
        if DEBUG_NIVEAU:
            print(f"[veille] entendu : « {texte} »")
        trouve, reste = detecter_mot(corriger(texte))
        if trouve:
            return reste


# ---------- Réponse ----------
def repondre(user: str, t_enregistrement=0.0, t_transcription=0.0):
    print("Agent > ", end="", flush=True)
    affiche = []
    try:
        res = assistant.demander(user, on_token=lambda t: (print(t, end="", flush=True), affiche.append(t)))
    except Exception as e:
        print(f"\n[erreur] Impossible de joindre le modèle ({type(e).__name__}). "
              "Vérifie qu'Ollama est lancé (application Ollama ou `ollama serve`).")
        return
    if not affiche:                      # rien n'a été streamé : on affiche le texte final
        print(res["texte"], end="")
    print()
    if res["action"]:
        print(f"[action] {res['action']}({res['arguments']})")
    print(
        f"[latence] enregistrement {t_enregistrement:.1f} s | transcription {t_transcription:.1f} s | "
        f"premier mot {res['t_premier_mot']:.1f} s | total {res['t_total']:.1f} s"
    )
    # Voix : une donnée de santé ne passe jamais par une voix en ligne
    voix.parler(res["texte"], local_uniquement=(res["action"] == "mesurer_pouls"))


# ---------- Programme ----------
def boucle_clavier():
    print("Mode clavier. Écris ton message, ou appuie sur Entrée pour parler. (exit pour quitter)")
    while True:
        user = input("Toi > ").strip()
        t_enr = t_tr = 0.0
        if user == "":
            user, t_enr, t_tr = ecouter()
            if user is None:
                print("Je n'ai pas bien compris, peux-tu répéter ?")
                continue
            if not user:
                print("Je n'ai rien entendu.")
                continue
            print(f"Transcription : « {user} »")
        if user in ("exit", "quit"):
            break
        repondre(user, t_enr, t_tr)


def boucle_miroir():
    print("Calibrage du micro (reste silencieux un instant)...")
    seuil = calibrer()
    print(f"Mode miroir. En veille : dis « {MOT_ACTIVATION} » pour me réveiller. (Ctrl+C pour quitter)")
    try:
        while True:
            reste = attendre_mot_activation(seuil)
            t_enr = t_tr = 0.0
            if len(reste) >= 3:                      # "miroir mesure mon pouls" d'une traite
                user = reste
            else:
                bip()
                print("Je t'écoute...")
                user, t_enr, t_tr = ecouter(seuil=seuil)
                if user is None:
                    print("Je n'ai pas bien compris. Dis « miroir » et répète.")
                    continue
                if not user:
                    print("Je n'ai rien entendu. Retour en veille.")
                    continue
            print(f"Transcription : « {user} »")
            repondre(user, t_enr, t_tr)
            print(f"\nEn veille. Dis « {MOT_ACTIVATION} »...")
    except KeyboardInterrupt:
        print("\nÀ bientôt.")


if __name__ == "__main__":
    boucle_clavier() if MODE_CLAVIER else boucle_miroir()