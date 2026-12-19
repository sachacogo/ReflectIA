"""
assistant.py - le "cerveau" de Reflect AI (bloc modèle de langage).

Une seule fonction publique à brancher côté interface :

    from assistant import demander
    res = demander("mesure mon pouls")
    # res = {
    #   "action": "mesurer_pouls",            # None si simple réponse
    #   "arguments": {},
    #   "texte": "Votre pouls est de 72 battements par minute.",
    #   "t_premier_mot": 0.9,                 # secondes jusqu'à la première sortie
    #   "t_total": 0.9,
    # }

Principes :
- Pas d'historique : chaque demande repart de zéro (pas de chiffre recopié).
- Le modèle CHOISIT la fonction ; le texte affiché pour une action vient du CODE.
- Seules les fonctions déclarées dans TOOLS peuvent être exécutées.
- Une seule action exécutée par demande.
"""

import inspect
import json
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime

import ollama

import lieux

MODEL = "qwen2.5:3b"
KEEP_ALIVE = "30m"   # garde le modèle en mémoire : évite le chargement à chaque demande

# Latence : le prompt demande deux phrases, on plafonne pour que le modèle ne
# parte pas en digression. num_ctx réduit accélère aussi le premier token.
NUM_PREDICT = 80
NUM_CTX = 2048
TEMPERATURE = 0.2

# Qui la caméra reconnaît devant le miroir. Mis à jour par interface.py à chaque
# réveil. Le modèle le reçoit comme contexte : il peut dire le prénom, mais il
# n'a toujours aucun moyen de produire une valeur de santé.
PERSONNE = None


def qui_est_la(nom):
    """Déclare qui la reconnaissance faciale a identifié (None = inconnu)."""
    global PERSONNE
    PERSONNE = nom


def _contexte_personne() -> str:
    if PERSONNE:
        return (f"La personne devant le miroir s'appelle {PERSONNE}. "
                f"Tu en es certain, ne dis jamais que tu n'es pas sûr de son "
                f"prénom. Emploie-le naturellement quand c'est utile, en la "
                f"vouvoyant comme toujours. N'explique jamais comment tu le "
                f"sais et ne parle jamais de la caméra. Un prénom n'est pas "
                f"une donnée de santé.")
    return ("Tu ne sais pas à qui tu parles. N'emploie aucun prénom et "
            "n'invente aucune identité. Si on te demande qui tu vois, dis "
            "simplement que tu ne reconnais pas la personne.")

SYSTEM_PROMPT = (
    "Tu es l'assistant vocal d'un miroir connecté. Tu parles uniquement en français, "
    "avec un ton chaleureux et naturel, et tu vouvoies l'utilisateur.\n"
    "Règles :\n"
    "1. Réponds en une ou deux phrases courtes, sans liste, sans markdown, sans emoji : "
    "tes réponses sont lues à voix haute.\n"
    "2. Tu n'es pas médecin. Ne donne jamais de diagnostic et ne dis jamais si une valeur "
    "de santé est normale, bonne ou mauvaise. En cas de doute, renvoie vers un professionnel de santé.\n"
    "3. Tu DOIS appeler un outil, sans jamais répondre toi-même, dans ces cas : "
    "pouls, cœur, battements ou fréquence cardiaque (même mal orthographiés, par exemple "
    "'pout', 'poux', 'plus') -> mesurer_pouls ; "
    "l'heure -> get_time ; "
    "la date, le jour, ou 'on est le combien' -> get_date ; "
    "la météo, le temps qu'il fait, la température de l'air dehors (pas celle du corps) -> get_meteo ; "
    "une addition -> add ; "
    "le trajet, le temps de route, aller au travail ou rentrer à la maison -> get_trajet ; "
    "enregistrer, retenir ou mémoriser un lieu ou une adresse -> enregistrer_lieu ; "
    "supprimer, oublier ou effacer un lieu enregistré -> supprimer_lieu ; "
    "enregistrer, apprendre ou retenir le VISAGE de quelqu'un -> enregistrer_visage ; "
    "oublier, supprimer ou effacer le VISAGE de quelqu'un -> oublier_visage ; "
    "faire la fete, mettre l'ambiance, 'c'est la fete' -> faire_la_fete. "
    "Ne cite jamais toi-même une valeur de santé.\n"
    "4. Pour toute autre demande (actualité, sport, bourse, musique, minuteur, température du corps...), "
    "dis simplement que tu ne peux pas le faire. Ne choisis jamais un outil approximatif.\n"
    "5. Si tu n'es pas sûr d'un fait, dis « je ne suis pas sûr » plutôt que d'inventer."
)


def faire_la_fete() -> str:
    """Lance la fete : musique sur l'enceinte et LEDs en mouvement."""
    import threading
    try:
        import fete
    except Exception as e:
        return f"Je ne peux pas faire la fete : {e}"
    # 2,5 s de retard : la voix annonce d'abord, la musique vient ensuite.
    threading.Timer(2.5, fete.lancer).start()
    return "C'est la fete !"


# ---------- Outils : seules ces fonctions peuvent être exécutées ----------
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet",
        "août", "septembre", "octobre", "novembre", "décembre"]


def get_time() -> str:
    """Donne l'heure actuelle (pas la date)."""
    n = datetime.now()
    return f"Il est {n.hour} h {n.minute:02d}."      # écrit pour être lu à voix haute


def get_date() -> str:
    """Donne la date d'aujourd'hui : le jour de la semaine, le jour du mois et le mois."""
    n = datetime.now()
    return f"Nous sommes le {JOURS[n.weekday()]} {n.day} {MOIS[n.month - 1]} {n.year}."


# --- Météo : SEULE fonction qui sort du miroir (aucune donnée de santé n'est envoyée) ---
RESEAU = True                 # mettre False pour la démo hors ligne / le mode 100 % local
VILLE_PAR_DEFAUT = "Paris"    # à changer

CODES_METEO = {
    0: "ciel dégagé", 1: "plutôt dégagé", 2: "partiellement nuageux", 3: "couvert",
    45: "brouillard", 48: "brouillard givrant", 51: "bruine légère", 53: "bruine",
    55: "forte bruine", 61: "pluie légère", 63: "pluie", 65: "forte pluie",
    71: "neige légère", 73: "neige", 75: "forte neige", 80: "averses",
    81: "averses", 82: "fortes averses", 95: "orage",
    56: "bruine verglaçante", 57: "forte bruine verglaçante", 66: "pluie verglaçante",
    67: "forte pluie verglaçante", 77: "grains de neige", 85: "averses de neige",
    86: "fortes averses de neige", 96: "orage avec grêle", 99: "violent orage avec grêle",
}


def _json(url: str) -> dict:
    with urllib.request.urlopen(url, timeout=3) as r:
        return json.load(r)


import json as _json_mod
import pathlib as _pathlib
import time as _time_mod

_GEOCACHE = _pathlib.Path(__file__).resolve().parent / "geocache.json"
_geo_memoire = None


import socket as _socket_mod

_RESEAU_VU = [0.0, False]


def _reseau_dispo(delai=0.8, validite=20.0):
    maintenant = _time_mod.monotonic()
    if maintenant - _RESEAU_VU[0] < validite:
        return _RESEAU_VU[1]
    ok = False
    for hote in ("1.1.1.1", "8.8.8.8"):
        try:
            s = _socket_mod.create_connection((hote, 443), delai)
            s.close()
            ok = True
            break
        except Exception:
            continue
    _RESEAU_VU[0] = maintenant
    _RESEAU_VU[1] = ok
    if not ok:
        print("[reseau] indisponible, fonctions en ligne desactivees")
    return ok


def _geocode(ville):
    global _geo_memoire
    cle = ville.strip().lower()
    if _geo_memoire is None:
        try:
            _geo_memoire = _json_mod.loads(_GEOCACHE.read_text(encoding="utf-8"))
        except Exception:
            _geo_memoire = {}
    if cle in _geo_memoire:
        print("[meteo] geocodage en cache : %s" % cle)
        return _geo_memoire[cle]
    debut = _time_mod.time()
    geo = _json("https://geocoding-api.open-meteo.com/v1/search?"
                + urllib.parse.urlencode({"name": ville, "count": 1,
                                          "language": "fr"}))
    print("[meteo] geocodage reseau %.2f s" % (_time_mod.time() - debut))
    if not geo.get("results"):
        return None
    r = geo["results"][0]
    lieu = {"name": r["name"], "latitude": r["latitude"],
            "longitude": r["longitude"]}
    _geo_memoire[cle] = lieu
    try:
        _GEOCACHE.write_text(_json_mod.dumps(_geo_memoire, ensure_ascii=False),
                             encoding="utf-8")
    except Exception:
        pass
    return lieu


def get_meteo(ville: str = ""):
    """Donne la météo actuelle (température et ciel) d'une ville. Nécessite internet.

    Args:
        ville: nom de la ville ; laisser vide pour la ville par défaut
    """
    if not RESEAU or not _reseau_dispo():
        return "La météo n'est pas disponible : le miroir fonctionne hors ligne."
    ville = ville or VILLE_PAR_DEFAUT
    try:
        lieu = _geocode(ville)
        if lieu is None:
            return f"Je ne trouve pas la ville {ville}."
        meteo = _json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({
            "latitude": lieu["latitude"], "longitude": lieu["longitude"],
            "current": "temperature_2m,weather_code",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min",
            "forecast_days": 4, "timezone": "auto"}))
        cur = meteo["current"]
        jour = meteo["daily"]
        code = cur["weather_code"]
        ciel = CODES_METEO.get(code, "conditions variables")

        # Les 3 jours suivants, pour le widget
        jours = []
        for i in range(1, len(jour["time"])):
            d = datetime.strptime(jour["time"][i], "%Y-%m-%d")
            jours.append({
                "jour": JOURS[d.weekday()][:3],
                "code": jour["weather_code"][i],
                "min": round(jour["temperature_2m_min"][i]),
                "max": round(jour["temperature_2m_max"][i]),
            })

        donnees = {
            "type": "meteo",
            "ville": lieu["name"],
            "temperature": round(cur["temperature_2m"]),
            "ciel": ciel,
            "code": code,
            "min": round(jour["temperature_2m_min"][0]),
            "max": round(jour["temperature_2m_max"][0]),
            "jours": jours,
        }
        texte = f"À {lieu['name']}, il fait {donnees['temperature']} degrés, {ciel}."
        return {"texte": texte, "donnees": donnees}   # texte pour la voix, donnees pour le widget
    except Exception:
        return "Je n'arrive pas à récupérer la météo : pas de connexion internet."


def add(a: int, b: int) -> str:
    """Additionne deux nombres entiers.

    Args:
        a: premier nombre
        b: second nombre
    """
    return f"{a} + {b} = {a + b}"


def mesurer_pouls() -> str:
    """Mesure le pouls de l'utilisateur avec la caméra du miroir."""
    # Le texte final est produit par la mesure elle-même (interface.py).
    # Aucune valeur de santé ne doit sortir du modèle de langage.
    return "Je prends votre pouls, restez immobile."


# --- Lieux et trajet : adresses enregistrées en local (voir lieux.py) ---
def get_trajet(destination: str = "travail"):
    """Donne le temps de trajet en voiture, avec la circulation actuelle, jusqu'à un lieu enregistré.

    Args:
        destination: nom du lieu (maison, travail, ou un lieu enregistré) ; travail par défaut
    """
    t = lieux.trajet(destination)
    if t is None:
        return f"Je ne connais pas ce lieu. Vos lieux enregistrés sont : {', '.join(lieux.noms())}."
    nom = lieux.AFFICHAGE.get(t["lieu"], t["lieu"])
    if t.get("introuvable"):
        return f"Je ne retrouve pas l'adresse de {nom}. Vérifiez-la avec lieux point py."
    if t["simulation"]:
        texte = (f"Estimation simulée pour {nom} : {t['duree']}. "
                 f"Vous y seriez à {t['heure']} h {t['minute']:02d}.")
    else:
        texte = (f"Trajet vers {nom} : environ {t['duree']}, {t['distance']} kilomètres, "
                 f"sans tenir compte de la circulation. Vous y serez à {t['heure']} h {t['minute']:02d}.")
        if t.get("tres_loin"):
            texte += " C'est assez loin : si ce n'est pas voulu, vérifiez l'adresse."
    return {"texte": texte, "donnees": {"type": "trajet", **t}}     # la voix ne lit jamais l'adresse


def enregistrer_lieu(nom: str, adresse: str):
    """Enregistre ou met à jour un lieu (maison, travail, ou un lieu perso) avec son adresse.

    Args:
        nom: nom du lieu, par exemple maison, travail, salle de sport
        adresse: adresse du lieu
    """
    global _attente
    ok, erreur, n, adr = lieux.preparer(nom, adresse)
    if not ok:
        return erreur
    statut, trouvee = lieux.verifier_adresse(adr)       # l'adresse existe-t-elle vraiment ?
    if statut == "ok":
        affichage = f"Je retiens « {n} » : {trouvee}. Dites oui pour confirmer, non pour annuler."
        parle = f"Je retiens {n}. Vérifiez l'adresse à l'écran : dites oui pour confirmer, non pour annuler."
        adr = trouvee                                    # on enregistre l'adresse que l'utilisateur voit
    elif statut == "introuvable":
        affichage = f"Je ne trouve pas « {adr} ». Dites non pour réessayer, ou oui pour la garder quand même."
        parle = "Je ne trouve pas cette adresse. Dites oui pour la garder quand même, ou non pour réessayer."
    else:                                                # pas de réseau : on ne peut que montrer ce qu'on a compris
        affichage = f"Je retiens « {n} » : {adr}. Dites oui pour confirmer, non pour annuler."
        parle = f"Je retiens {n}. Vérifiez l'adresse à l'écran : dites oui pour confirmer, non pour annuler."
    _attente = {"nom": n, "adresse": adr, "essais": 0, "t": time.time()}
    return {"texte": parle, "donnees": {"type": "confirmation", "affichage": affichage}}


# --- Confirmation oui / non avant d'enregistrer une adresse (la dictée se trompe souvent) ---
_attente = None                 # lieu en attente de confirmation : {"nom", "adresse", "essais", "t"}
DELAI_CONFIRMATION = 90         # secondes : au-delà, la demande est oubliée
OUI = r"\b(?:oui|ouais|ouai|yes|ok|okay|d['’]accord|c['’]est (?:bon|ça|exact|correct)|exact|correct|confirme|valide|affirmatif)\b"
NON = r"\b(?:non|nan|nope|annule|annuler|pas ça|refuse|stop|laisse tomber|recommence|c['’]est faux|incorrect)\b"


def en_attente() -> bool:
    return _attente is not None and time.time() - _attente["t"] < DELAI_CONFIRMATION


def annuler():
    global _attente
    _attente = None


def confirmer(texte: str):
    """Traite la réponse à « C'est bien ça ? ». Renvoie un dict comme demander(), ou None si la phrase
    n'a rien à voir (une nouvelle commande) : dans ce cas la demande en attente est abandonnée."""
    global _attente
    attente, t = _attente, (texte or "").lower()
    if re.search(NON, t) and not re.search(OUI, t):
        _attente = None
        return {"action": "confirmation", "arguments": {}, "texte": "D'accord, je n'enregistre rien.",
                "donnees": None, "secours": False, "t_premier_mot": 0.0, "t_total": 0.0}
    if re.search(OUI, t):
        _attente = None
        phrase = lieux.ajouter(attente["nom"], attente["adresse"])[1]
        return {"action": "confirmation", "arguments": {}, "texte": phrase,
                "donnees": None, "secours": False, "t_premier_mot": 0.0, "t_total": 0.0}
    attente["essais"] += 1                       # ni oui ni non
    if attente["essais"] < 2 and len(t.split()) <= 3:
        return {"action": "confirmation", "arguments": {}, "texte": "Je n'ai pas compris : dites oui ou non.",
                "donnees": None, "secours": False, "t_premier_mot": 0.0, "t_total": 0.0}
    _attente = None                              # nouvelle commande : on abandonne et on la traite
    return None


def supprimer_lieu(nom: str) -> str:
    """Supprime un lieu perso enregistré.

    Args:
        nom: nom du lieu à supprimer
    """
    return lieux.supprimer(nom)[1]


def enregistrer_visage(nom: str) -> str:
    """Enregistre le visage de la personne devant le miroir sous un prénom.

    Args:
        nom: prénom de la personne à enregistrer
    """
    return "Enregistrement du visage en cours."


def oublier_visage(nom: str) -> str:
    """Oublie le visage d'une personne déjà enregistrée.

    Args:
        nom: prénom de la personne à oublier
    """
    return "Suppression du visage en cours."


TOOLS = {
    "get_time": get_time,
    "get_date": get_date,
    "get_meteo": get_meteo,
    "add": add,
    "mesurer_pouls": mesurer_pouls,
    "get_trajet": get_trajet,
    "enregistrer_lieu": enregistrer_lieu,
    "supprimer_lieu": supprimer_lieu,
    "enregistrer_visage": enregistrer_visage,
    "oublier_visage": oublier_visage,
    "faire_la_fete": faire_la_fete,
}


# ---------- Internes ----------
def _appels_dans_le_texte(contenu: str):
    """Les petits modèles écrivent parfois l'appel en JSON dans leur réponse
    au lieu de le déclencher. On le récupère, seulement s'il est déclaré."""
    appels = []
    for ligne in (contenu or "").splitlines():
        ligne = ligne.strip()
        if not (ligne.startswith("{") and ligne.endswith("}")):
            continue
        try:
            data = json.loads(ligne)
        except json.JSONDecodeError:
            continue
        data = data.get("function", data)
        nom = data.get("name")
        if nom in TOOLS:
            args = data.get("parameters") or data.get("arguments") or {}
            appels.append((nom, args if isinstance(args, dict) else {}))
    return appels


def _executer(nom: str, arguments: dict):
    """Exécute un outil déclaré. Renvoie (texte, donnees).
    Un outil peut renvoyer une simple phrase, ou {"texte": ..., "donnees": ...}
    quand l'écran doit afficher un widget."""
    fn = TOOLS.get(nom)
    if not fn:
        return "Action non autorisée.", None
    valid = inspect.signature(fn).parameters
    args = {k: v for k, v in arguments.items() if k in valid}
    try:
        r = fn(**args)
    except Exception as e:
        return f"Erreur : {e}", None
    if isinstance(r, dict):
        return str(r.get("texte", "")), r.get("donnees")
    return str(r), None


# ---------- Garde-fous dans le code (le modèle propose, le code vérifie) ----------
# 1) On ignore un appel incomplet ou incohérent avec la phrase (ex. "minuteur" -> add).
# 2) Si le modèle n'appelle aucun outil, un routage par mots-clés prend le relais (filet de sécurité).
CONDITIONS = {
    "mesurer_pouls": r"\bpou(?:ls|x|t|s)?\b|\bplus\b|battement|cardiaque|c[oœ]eur|bpm|rythme",
    "add": r"\+|\bplus\b|addition|somme|ajoute",
    "get_trajet": r"trajet|route|bouchon|circulation|embouteillage|aller|rentrer|rejoindre|arriver|"
                  r"combien de temps|travail|boulot|bureau|maison|chez moi",
    "enregistrer_lieu": r"enregistr|retiens|retenir|m[ée]moris|sauvegard|ajoute|note",
    "supprimer_lieu": r"supp?rim|efface|oublie|retire|enl[èe]ve",
    "enregistrer_visage": r"visage|reconna|t[êe]te",
    "oublier_visage": r"visage|reconna|t[êe]te",
    "faire_la_fete": r"f[êe]te|ambiance|party|fiesta",
}

NOMBRES = {
    "zéro": 0, "un": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
    "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14,
    "quinze": 15, "seize": 16, "vingt": 20,
}
_MOTIF_NOMBRE = r"\b(?:\d+|" + "|".join(sorted(NOMBRES, key=len, reverse=True)) + r")\b"


def _arguments_valides(nom: str, arguments: dict) -> bool:
    fn = TOOLS.get(nom)
    if not fn:
        return False
    for p in inspect.signature(fn).parameters.values():
        if p.default is inspect.Parameter.empty and p.name not in arguments:
            return False
    return True


def _coherent(nom: str, texte: str) -> bool:
    motif = CONDITIONS.get(nom)
    return motif is None or re.search(motif, texte.lower()) is not None


def _ville_dans(texte: str) -> str:
    """Cherche un nom de ville dans la phrase. Whisper écrit « la Marseille » pour « à Marseille » :
    on accepte donc plusieurs petits mots avant, et à défaut n'importe quel mot en majuscule
    qui n'est pas le premier de la phrase."""
    m = re.search(r"(?<!\w)(?:à|a|au|pour|de|sur|en|la|le|vers|chez)\s+"
                  r"([A-ZÀ-Ý][\w'’-]+(?:\s[A-ZÀ-Ý][\w'’-]+)?)", texte)
    if m:
        return m.group(1)
    mots = texte.split()
    for mot in mots[1:]:
        mot = mot.strip(" ?!.,;:")
        if mot[:1].isupper():
            return mot
    return ""


def _prenom_final(texte: str) -> str:
    """Dernier mot de la phrase, ou celui qui suit « de » / « pour »."""
    m = re.search(r"(?:de|d['’]|pour)\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+)\s*[.!?]*\s*$",
                  texte)
    if not m:
        m = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\-']+)\s*[.!?]*\s*$", texte)
    return m.group(1) if m else ""


def _routage_secours(texte: str):
    """Filet de sécurité : renvoie (outil, arguments) d'après des mots-clés, ou None."""
    t = texte.lower()
    # La fete en premier : aucun de ces mots n'appartient a une autre famille.
    if re.search(r"(?:c[\'’ ]?est|on\s+fait|fai(?:re|sons)|lance|commence)\s+la\s+f(?:[êe]tes?|aites?|ait|its?|ete)\b|mets?\s+l[\'’ ]?ambiance|fiesta|mode\s+f(?:[êe]tes?|aites?|ait|its?|ete)\b", t):
        return ("faire_la_fete", {})
    # Visages AVANT les lieux : « enregistre » appartient aux deux familles,
    # c'est le mot « visage » qui tranche.
    if re.search(r"\bvisages?\b|\breconna[iî]|\bt[êe]te\b", t):
        prenom = _prenom_final(texte)
        if re.search(r"oubli|supp?rim|efface|retire|enl[èe]ve", t):
            return ("oublier_visage", {"nom": prenom})
        if re.search(r"enregistr|retien|retenir|m[ée]moris|ajoute|apprend|"
                     r"nouveau|nouvelle|connais", t):
            return ("enregistrer_visage", {"nom": prenom})
    # Lieux : on teste ces verbes en premier (une adresse peut contenir n'importe quel mot)
    m = re.search(r"\b(?:enregistr|retien|retenir|m[ée]moris|sauvegard)\w*\s+(.+)", t)
    if m:
        morceaux = re.split(r"\s*[:,]\s*|\s+(?:c['’]est|est|se trouve|à|au|aux|dans)\s+", m.group(1), maxsplit=1)
        if len(morceaux) == 2:
            return ("enregistrer_lieu", {"nom": morceaux[0], "adresse": morceaux[1]})
    m = re.search(r"\b(?:supp?rim|efface|oublie|retire|enl[èe]ve)\w*\s+(.+)", t)
    if m:
        return ("supprimer_lieu", {"nom": lieux.trouver_nom(t) or m.group(1)})
    # « mesure mon plus » : Whisper entend souvent « plus » pour « pouls »
    if re.search(r"\bpou(?:ls|x|t|s)?\b|battement|cardiaque|\bbpm\b|\bmesures?\s+(?:mon|ma|mes)\s+plus\b", t):
        return ("mesurer_pouls", {})
    nom = lieux.trouver_nom(t)       # un lieu connu cité dans la phrase (maison, boulot, salle de sport...)
    if re.search(r"trajet|temps de route|bouchon|embouteillage|circulation", t) or \
            (nom and re.search(r"\b(?:aller|rentrer|rejoindre|arriver)\b|combien de temps", t)):
        return ("get_trajet", {"destination": nom or "travail"})
    # Lieu pas encore enregistré : « combien de temps pour aller à X » -> get_trajet répondra « je ne connais pas ce lieu »
    m = re.search(r"combien de temps.*?\b(?:aller|rentrer|rejoindre|arriver)\b\s*(.+)", t)
    if m and lieux.normaliser(m.group(1)):
        return ("get_trajet", {"destination": m.group(1)})
    if re.search(r"météo|meteo|quel temps|temps fait|\bpleut\b|\bpluie\b|soleil|neige|parapluie", t):
        ville = _ville_dans(texte)
        return ("get_meteo", {"ville": ville} if ville else {})
    if re.search(r"\bheure\b", t):
        return ("get_time", {})
    if re.search(r"quel jour|\bdate\b|on est le combien|quelle date", t):
        return ("get_date", {})
    nombres = re.findall(_MOTIF_NOMBRE, t)
    if len(nombres) >= 2 and re.search(r"\+|\bplus\b|addition|somme", t):
        a, b = (int(n) if n.isdigit() else NOMBRES[n] for n in nombres[:2])
        return ("add", {"a": a, "b": b})
    return None


# ---------- API publique ----------
def precharger():
    """À appeler au démarrage : charge le modèle ET le chauffe avec un appel à blanc
    (même prompt, mêmes outils que les vraies demandes) pour éviter un 1er appel lent."""
    debut = time.time()
    try:
        ollama.chat(model=MODEL, messages=[], keep_alive=KEEP_ALIVE)       # chargement en mémoire
        ollama.chat(                                                        # appel de chauffe
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": "bonjour"},
            ],
            tools=list(TOOLS.values()),
            options={"num_predict": 8},
            keep_alive=KEEP_ALIVE,
        )
        print(f"[assistant] modèle prêt en {time.time() - debut:.1f} s")
    except Exception as e:
        print(f"[assistant] préchargement impossible : {e}")


def demander(texte: str, on_token=None) -> dict:
    """Traite une demande. `on_token(str)` reçoit le texte au fur et à mesure
    (pour l'afficher ou le faire lire dès la première phrase)."""
    if en_attente():                        # une adresse attend un oui / un non : pas besoin du modèle
        r = confirmer(texte)
        if r is not None:
            return r
    debut = time.time()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": _contexte_personne()},
        {"role": "user", "content": texte},
    ]

    contenu = ""
    appels = []
    t_premier = None
    streamer = True

    for chunk in ollama.chat(
        model=MODEL,
        messages=messages,
        tools=list(TOOLS.values()),
        stream=True,
        keep_alive=KEEP_ALIVE,
        options={"num_predict": NUM_PREDICT, "num_ctx": NUM_CTX,
                 "temperature": TEMPERATURE},
    ):
        msg = chunk.message
        for c in msg.tool_calls or []:
            appels.append((c.function.name, dict(c.function.arguments)))
        if msg.content:
            contenu += msg.content
            # Une réponse qui commence par { ou ` est probablement un appel écrit en texte
            if contenu.lstrip()[:1] in ("{", "`"):
                streamer = False
            if streamer and not appels and contenu.strip():
                if t_premier is None:
                    t_premier = time.time() - debut
                if on_token:
                    on_token(msg.content)

    if not appels:
        appels = _appels_dans_le_texte(contenu)

    # Garde-fou 1 : on ignore un appel incomplet ou incohérent avec la phrase
    appels = [(n, a) for n, a in appels if _arguments_valides(n, a) and _coherent(n, texte)]
    # Garde-fou 2 : si le modèle n'a appelé aucun outil, le routage par mots-clés prend le relais
    secours = False
    if not appels:
        appel = _routage_secours(texte)
        if appel and _arguments_valides(*appel):
            appels, secours = [appel], True

    if appels:
        nom, arguments = appels[0]          # une seule action par demande
        if nom == "get_meteo" and not arguments.get("ville"):    # le modèle oublie parfois la ville
            ville = _ville_dans(texte)
            if ville:
                arguments = {**arguments, "ville": ville}
        resultat, donnees = _executer(nom, arguments)
        t = time.time() - debut
        if on_token:
            on_token(resultat)              # texte produit par le code, pas par le modèle
        return {"action": nom, "arguments": arguments, "texte": resultat, "donnees": donnees,
                "secours": secours, "t_premier_mot": t, "t_total": t}

    t_total = time.time() - debut
    reponse = contenu.strip()
    fuite = re.search(r"\bfonctions?\b|\boutil\b|" + "|".join(TOOLS), reponse)   # le modèle parle de ses outils : on ne le lit pas
    if not reponse or reponse.startswith(("{", "`")) or fuite:      # appel ignoré, JSON ou fuite : on ne le lit pas à voix haute
        reponse = "Désolé, je ne peux pas faire cela."
    return {"action": None, "arguments": {}, "texte": reponse, "donnees": None, "secours": False,
            "t_premier_mot": t_premier if t_premier is not None else t_total,
            "t_total": t_total}