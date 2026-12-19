"""
interface.py - écran du miroir (page web locale) branché sur l'agent vocal.

    python interface.py
    -> ouvre http://localhost:8000 ; F11 pour passer en plein écran.

Tout reste en local : le serveur n'écoute que sur cet ordinateur (127.0.0.1).
Ollama doit être lancé.
"""

import json
import leds
import re
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import agent        # charge Whisper et prépare le micro
import assistant    # le cerveau (Ollama)
import lieux        # lieux enregistrés (maison, travail...) et temps de trajet
import voix         # la voix du miroir
import miroir_vision  # reconnaissance faciale et mesure du pouls (rPPG)

PORT = 8000
SIMULATION = False      # la mesure vient de la caméra : POS, FFT, SNR
DUREE_MESURE = 20       # secondes
DUREE_AFFICHAGE = 1.5
DUREE_METEO = 2.0
DUREE_TRAJET = 2.0

DOSSIER = Path(__file__).parent
verrou = threading.Lock()
etat = {
    "parle": False,             # vrai pendant que le miroir parle (anime l'orbe)
    "etat": "veille",           # veille | ecoute | reflechit | mesure | bpm | reponse | incompris | rien | erreur
    "transcription": "",
    "reponse": "",
    "message": "",
    "bpm": None,
    "snr": None,
    "nom": None,                # qui la caméra reconnaît (None = inconnu)
    "camera": False,
    "duree": DUREE_MESURE,
    "secondes_restantes": DUREE_MESURE,
    "simulation": SIMULATION,
    "meteo": None,              # données du widget météo (voir assistant.get_meteo), gardées entre deux questions
    "trajet": None,             # données du widget trajet (gardées entre deux questions)
    "lieux": lieux.noms(),      # noms des lieux enregistrés (jamais les adresses)
    "historique": [             # la conversation affichée en bulles
        {"role": "assistant", "texte": "Bonjour ! Dites « miroir » pour me parler."},
    ],
}
MAX_MESSAGES = 8


# --- apercu camera pendant l'enregistrement d'un visage ---------------------
import base64 as _b64
import threading as _th

import cv2 as _cv

import suivi_pouls as _sp

_APERCU = _th.Event()


def _fil_apercu():
    while _APERCU.is_set():
        img = _sp.ETAT.lecture().get("image")
        if img is not None:
            try:
                petite = _cv.resize(img, (320, 240))
                ok, buf = _cv.imencode(".jpg", petite,
                                       [_cv.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    maj(apercu=_b64.b64encode(buf).decode())
            except Exception:
                pass
        _APERCU.wait(0.1)
    maj(apercu=None)


def _demarrer_apercu():
    if _APERCU.is_set():
        return
    _APERCU.set()
    _th.Thread(target=_fil_apercu, daemon=True).start()


def _arreter_apercu():
    _APERCU.clear()
# --- fin apercu -------------------------------------------------------------


def maj(**kw):
    with verrou:
        etat.update(kw)
    if "etat" in kw or "camera" in kw:
        leds.sur_etat(kw.get("etat"), kw.get("camera"))


def ajouter(role: str, texte: str):
    """Ajoute une bulle à la conversation (on garde les derniers messages seulement)."""
    with verrou:
        etat["historique"] = (etat["historique"] + [{"role": role, "texte": texte}])[-MAX_MESSAGES:]


def reinitialiser():
    # La météo et le dernier pouls restent affichés dans leurs widgets entre deux questions.
    miroir_vision.endormir()          # la caméra s'éteint au retour en veille
    assistant.qui_est_la(None)
    maj(etat="veille", transcription="", reponse="", message="",
        camera=False, nom=None)


def identifie(nom):
    """Appelé par la reconnaissance faciale quand elle a conclu."""
    assistant.qui_est_la(nom)
    maj(nom=nom)
    print(f"[visage] {nom or 'inconnu'}")


# ---------- Mesure du pouls ----------
def faire_mesure(res: dict):
    """Chaîne rPPG réelle : caméra, POS, FFT, SNR, historique par personne.
    Le chiffre ne vient jamais du modèle de langage."""
    maj(etat="mesure", camera=True, duree=DUREE_MESURE,
        secondes_restantes=DUREE_MESURE)
    r = miroir_vision.mesurer(
        duree=DUREE_MESURE,
        sur_seconde=lambda s: maj(secondes_restantes=s))
    maj(camera=False)
    print(f"[pouls] {r}")
    return r


# ---------- Confirmation vocale d'un prénom ----------
SEUIL_MICRO = None


def confirmer_prenom(prenom: str) -> bool:
    """Fait répéter le prénom compris. Vrai seulement sur un oui franc.
    Un silence, un « non » ou une réponse incomprise annulent."""
    question = f"J'ai compris {prenom}. C'est bien ça ?"
    ajouter("assistant", question)
    maj(etat="reponse", reponse=question)
    voix.parler(question, local_uniquement=True)     # un prénom ne sort pas du miroir
    agent.bip()
    maj(etat="ecoute")
    reponse, _, _ = agent.ecouter(seuil=SEUIL_MICRO)
    if not reponse:
        print("[confirmation] rien entendu, on annule")
        return False
    print(f"[confirmation] réponse : « {reponse} »")
    ajouter("user", reponse)
    t = reponse.lower()
    if re.search(assistant.NON, t):      # le refus est testé en premier
        return False
    return re.search(assistant.OUI, t) is not None


# ---------- Boucle principale (voix) ----------
def traiter(user: str):
    maj(etat="reflechit", transcription=user)
    ajouter("user", user)
    try:
        res = assistant.demander(user)
    except Exception as e:
        maj(etat="erreur", message="Je n'arrive pas à joindre le modèle", transcription="")
        ajouter("assistant", "Je n'arrive pas à joindre le modèle.")
        print(f"[erreur] {type(e).__name__} : vérifie qu'Ollama est lancé.")
        time.sleep(4)
        return

    if res["action"] == "mesurer_pouls":
        _demarrer_apercu()
        try:
            r = faire_mesure(res)
        finally:
            _arreter_apercu()
        res["texte"] = r["texte"]            # le texte lu vient de la mesure
        maj(etat="bpm", bpm=r.get("bpm"), snr=r.get("snr"),
            reponse=r["texte"])
        duree = DUREE_AFFICHAGE
    elif res["action"] == "enregistrer_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        prenom = prenom[:1].upper() + prenom[1:] if prenom else ""
        if not prenom:
            res["texte"] = "Je n'ai pas compris le prénom."
        elif not confirmer_prenom(prenom):
            res["texte"] = "D'accord, j'annule. Redites-moi le prénom."
        else:
            cible = miroir_vision.plus_proche(prenom) or prenom
            maj(etat="mesure", camera=True, secondes_restantes=0)
            ajouter("assistant", f"J'enregistre {cible}. "
                                 "Regardez le miroir et bougez un peu la tête.")
            voix.parler(f"J'enregistre {cible}. Bougez un peu la tête.",
                        local_uniquement=True)
            _demarrer_apercu()
            try:
                n = miroir_vision.enregistrer(cible)
            finally:
                _arreter_apercu()
            maj(camera=False)
            res["texte"] = (f"{cible} est enregistré, {n} empreintes." if n
                            else "Je n'ai pas réussi à voir le visage.")
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] enregistrement : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "oublier_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        cible = miroir_vision.plus_proche(prenom)
        if cible is None:
            res["texte"] = (f"Je ne connais personne qui ressemble à {prenom}."
                            if prenom else "Je n'ai pas compris le prénom.")
        elif not confirmer_prenom(cible):
            res["texte"] = "D'accord, je n'efface rien."
        else:
            efface = miroir_vision.oublier(cible)
            res["texte"] = (f"{efface} est oublié : visage et mesures effacés." if efface
                            else "Je n'ai pas réussi à effacer.")
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] suppression : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "get_trajet" and res.get("donnees"):
        maj(etat="trajet", trajet=res["donnees"], reponse=res["texte"])
        duree = DUREE_TRAJET
    elif res["action"] == "get_meteo" and res.get("donnees"):
        maj(etat="meteo", meteo=res["donnees"], reponse=res["texte"])
        duree = DUREE_METEO
    else:
        affichage = (res.get("donnees") or {}).get("affichage") or res["texte"]   # ex. adresse à confirmer : à l'écran seulement
        maj(etat="reponse", reponse=affichage)
        duree = DUREE_AFFICHAGE
        res = {**res, "_ecran": affichage}

    print(f"[latence] premier mot {res.get('t_premier_mot', 0):.2f} s | "
          f"total {res.get('t_total', 0):.2f} s")
    ajouter("assistant", res.get("_ecran") or res["texte"])
    maj(lieux=lieux.noms())          # au cas où un lieu vient d'être enregistré ou supprimé

    # Le miroir parle pendant que l'écran affiche. Une donnée de santé ne passe jamais par la voix en ligne.
    debut = time.time()
    try:                             # l'orbe s'anime dès que le son démarre (pas pendant la génération)
        voix.parler(res["texte"], local_uniquement=(res["action"] == "mesurer_pouls"),
                    au_debut=lambda: maj(parle=True))
    finally:
        maj(parle=False)
    time.sleep(max(0.0, duree - (time.time() - debut)))      # on garde l'affichage le temps prévu


def boucle_voix():
    global SEUIL_MICRO
    print("Calibrage du micro (reste silencieux un instant)...")
    seuil = agent.calibrer()
    SEUIL_MICRO = seuil
    print(f"Prêt. Dis « {agent.MOT_ACTIVATION} ».")
    while True:
        try:
            reinitialiser()
            reste = agent.attendre_mot_activation(seuil)
            # La caméra s'allume et identifie pendant que l'utilisateur parle
            miroir_vision.reveiller(identifie)
            if len(reste) >= 3:                      # « miroir, quelle heure est-il » d'une traite
                user = reste
            else:
                agent.bip()
                maj(etat="ecoute")
                user, _, _ = agent.ecouter(seuil=seuil)
                if user is None:
                    maj(etat="incompris", message="Je n'ai pas bien compris")
                    time.sleep(3)
                    continue
                if not user:
                    maj(etat="rien", message="Je n'ai rien entendu")
                    time.sleep(3)
                    continue
            traiter(user)
            # Une adresse attend « oui » ou « non » : on écoute directement, sans redire « miroir »
            silences = 0
            while assistant.en_attente() and silences < 3:
                agent.bip()
                maj(etat="ecoute", message="Dites oui ou non")
                rep, _, _ = agent.ecouter(seuil=seuil)
                if rep:
                    traiter(rep)
                else:
                    silences += 1
            if assistant.en_attente():
                assistant.annuler()
                ajouter("assistant", "Je n'enregistre rien.")
        except Exception as e:
            maj(etat="erreur", message="Un problème est survenu")
            print(f"[erreur] {type(e).__name__} : {e}")
            time.sleep(3)


# ---------- Serveur de la page ----------
class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/etat"):
            with verrou:
                corps = json.dumps(etat, ensure_ascii=False).encode("utf-8")
            self._repondre(corps, "application/json; charset=utf-8")
        else:
            fichier = DOSSIER / "interface.html"
            if not fichier.exists():
                message = (f"<h2>Fichier introuvable</h2><p>Mets interface.html dans le dossier :<br>"
                           f"<b>{DOSSIER}</b></p>").encode("utf-8")
                self._repondre(message, "text/html; charset=utf-8")
                return
            self._repondre(fichier.read_bytes(), "text/html; charset=utf-8")

    def _repondre(self, corps: bytes, type_mime: str):
        self.send_response(200)
        self.send_header("Content-Type", type_mime)
        self.send_header("Content-Length", str(len(corps)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(corps)

    def log_message(self, *args):   # pas de bruit dans le terminal
        pass


if __name__ == "__main__":
    leds.demarrer()
    print("Chargement de la chaîne vision...")
    try:
        connus = miroir_vision.demarrer()
        print(f"Visages connus : {', '.join(connus) or 'aucun'}")
    except Exception as e:
        print(f"[vision] indisponible : {type(e).__name__} : {e}")
    threading.Thread(target=boucle_voix, daemon=True).start()
    serveur = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    print(f"Écran du miroir : http://localhost:{PORT}  (F11 = plein écran, Ctrl+C pour quitter)")
    threading.Timer(1.0, lambda: webbrowser.open(f"http://localhost:{PORT}")).start()
    try:
        serveur.serve_forever()
    except KeyboardInterrupt:
        print("\nÀ bientôt.")


