"""
lieux.py - les lieux enregistrés par l'utilisateur (maison, travail + 2 lieux perso) et le temps de trajet.

- Les adresses sont stockées EN LOCAL dans profil.json (jamais lues à voix haute, jamais affichées).
- Trajet RÉEL (distance et durée de route) : adresse -> coordonnées (Base Adresse Nationale, sans clé)
  puis itinéraire (OSRM, sans clé). SANS circulation en temps réel : on ne parle jamais de bouchons.
- Si le réseau ou l'API ne répond pas, on retombe sur une estimation SIMULÉE, clairement étiquetée.
- Les adresses SORTENT du miroir pendant le calcul (envoyées à ces deux services) : à déclarer (RGPD).

/!\\ profil.json contient des données personnelles : ne PAS le mettre sur GitHub (voir .gitignore).
"""

import json
import re
import urllib.parse
import urllib.request
import zlib
from datetime import datetime, timedelta
from pathlib import Path

FICHIER = Path(__file__).parent / "profil.json"
MAX_LIEUX = 4                      # maison + travail + 2 lieux perso
TRAJET_REEL = True                 # False : tout simulé (démo hors ligne, tests)
TIMEOUT = 5                        # secondes d'attente maximum par appel réseau
URL_ADRESSE = "https://api-adresse.data.gouv.fr/search/"
URL_ROUTE = "https://router.project-osrm.org/route/v1/driving/"
USER_AGENT = "ReflectAI-miroir/1.0 (projet etudiant)"
TRAFIC_SIMULE = not TRAJET_REEL    # gardé pour la compatibilité avec assistant.py

# Adresses FICTIVES, utilisées tant que personne n'a rien enregistré
PAR_DEFAUT = {
    "maison": "12 rue des Lilas, 75011 Paris",
    "travail": "37 quai de Grenelle, 75015 Paris",
}
BASE = ("maison", "travail")
ALIAS = {
    "domicile": "maison", "chez moi": "maison", "appartement": "maison",
    "boulot": "travail", "bureau": "travail", "taf": "travail", "lieu de travail": "travail",
}
AFFICHAGE = {"maison": "la maison", "travail": "le travail"}

_ARTICLES = r"^(?:(?:mon|ma|mes|le|la|les|un|une|au|aux|à la|chez)\s+|(?:l|à l)['’]\s*)+"


def normaliser(nom: str) -> str:
    n = (nom or "").lower().strip(" .,:;!?\"'«»")
    if n in ALIAS:
        return ALIAS[n]
    n = re.sub(_ARTICLES, "", n).strip()
    n = re.sub(r"^adresses?\s+(?:de la |de l['’]|du |des |de |d['’])", "", n).strip()   # « l'adresse du café » -> café
    return ALIAS.get(n, n)


_UNITES = {"un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8,
           "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15, "seize": 16}
_DIZAINES = {"vingt": 20, "vingts": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60}
_VOIES = r"(?:rue|avenue|boulevard|place|chemin|impasse|allée|quai|route|cours|square|passage|villa|cité)"


def _nombre_en_chiffres(mots: list):
    """['vingt', 'deux'] -> 22 ; ['dix'] -> 10. None si ce n'est pas un nombre (jusqu'à 99)."""
    total, i = 0, 0
    mots = [m for m in mots if m != "et"]
    if not mots:
        return None
    if mots[0] in _DIZAINES:
        total, i = _DIZAINES[mots[0]], 1
        if mots[0] == "vingt" and i < len(mots) and mots[i] in ("dix",):   # (quatre-vingt-dix)
            pass
    elif mots[0] == "quatre" and len(mots) > 1 and mots[1].startswith("vingt"):
        total, i = 80, 2
    if i < len(mots) and mots[i] in _UNITES and (i == 0 or total):
        total += _UNITES[mots[i]]
        i += 1
    elif i < len(mots) and mots[i] == "dix" and total in (60, 80):
        total += 10
        i += 1
    return total if total and i == len(mots) else None


def nettoyer_adresse(adr: str) -> str:
    """Corrige les erreurs typiques de la dictée : « dix boulevards à rago » -> « 10 boulevard arago »."""
    a = (adr or "").lower().strip(" .,;!?")
    a = re.sub(r"^(?:le|la|au|aux|du|à|a)\s+(?=\d)", "", a)           # « au 5 rue... » -> « 5 rue... »
    m = re.match(r"^((?:[a-zéèê]+[\s-]+){1,4}?)(" + _VOIES + r"s?)\b(.*)$", a)
    if m:                                   # nombre écrit en lettres avant le type de voie
        mots = [w for w in re.split(r"[\s-]+", m.group(1).strip()) if w]
        n = _nombre_en_chiffres(mots)
        if n is not None:
            a = f"{n} {m.group(2)}{m.group(3)}"
    a = re.sub(r"\b(" + _VOIES + r")s\b", r"\1", a)                  # « boulevards » -> « boulevard »
    a = re.sub(r"\b(" + _VOIES + r")\s+à\s+(\w+)", r"\1 a\2", a)   # « boulevard à rago » -> « boulevard arago »
    return re.sub(r"\s+", " ", a).strip()


def _charger() -> dict:
    try:
        return json.loads(FICHIER.read_text(encoding="utf-8"))["lieux"]
    except Exception:
        return dict(PAR_DEFAUT)


def _sauver(lieux: dict):
    FICHIER.write_text(json.dumps({"lieux": lieux}, ensure_ascii=False, indent=2), encoding="utf-8")


def noms() -> list:
    """Noms des lieux (jamais les adresses) : maison, travail, puis les lieux perso."""
    lieux = _charger()
    return [n for n in BASE if n in lieux] + [n for n in lieux if n not in BASE]


def adresse(nom: str):
    return _charger().get(normaliser(nom))


def trouver_nom(texte: str):
    """Cherche dans une phrase un lieu connu (ou un alias comme « boulot »). None si rien."""
    t = texte.lower()
    for n in noms():
        if n not in BASE and re.search(r"(?<!\w)" + re.escape(n) + r"(?!\w)", t):
            return n
    for mot in list(ALIAS) + list(BASE):
        if re.search(r"(?<!\w)" + re.escape(mot) + r"(?!\w)", t):
            return normaliser(mot)
    return None


def preparer(nom: str, adr: str):
    """Nettoie et vérifie, SANS rien enregistrer. Renvoie (ok, message d'erreur, nom, adresse nettoyée)."""
    n, adr = normaliser(nom), nettoyer_adresse(adr)
    if len(n) < 2 or len(adr) < 4:
        return False, "Je n'ai pas bien compris le nom ou l'adresse du lieu.", n, adr
    lieux = _charger()
    if n not in lieux and len(lieux) >= MAX_LIEUX:
        return False, (f"Vous avez déjà {MAX_LIEUX} lieux : {', '.join(noms())}. "
                       "Dites « supprime » suivi du nom pour en retirer un."), n, adr
    return True, "", n, adr


def ajouter(nom: str, adr: str):
    """Renvoie (ok, phrase à dire)."""
    ok, erreur, n, adr = preparer(nom, adr)
    if not ok:
        return False, erreur
    lieux = _charger()
    nouveau = n not in lieux
    lieux[n] = adr
    _sauver(lieux)
    return True, f"C'est noté, {n} est {'enregistré' if nouveau else 'mis à jour'}."


def supprimer(nom: str):
    n = normaliser(nom)
    lieux = _charger()
    if n in BASE:
        return False, "Je garde la maison et le travail, mais vous pouvez changer leur adresse."
    if n not in lieux:
        return False, f"Je ne connais pas de lieu appelé {n}."
    del lieux[n]
    _sauver(lieux)
    return True, f"C'est fait, {n} est supprimé."


# ---------- Temps de trajet ----------
_coords = {}          # cache en mémoire : adresse -> (longitude, latitude)


def _get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
        return json.loads(r.read().decode("utf-8"))


_labels = {}          # cache : adresse saisie -> adresse trouvée par la BAN (pour la confirmation)


def _localiser(adresse_txt: str):
    """Renvoie ((longitude, latitude), adresse_trouvée) ou None si introuvable. Lève une exception si le réseau est coupé."""
    if adresse_txt in _coords:
        return _coords[adresse_txt], _labels.get(adresse_txt, adresse_txt)
    d = _get_json(f"{URL_ADRESSE}?{urllib.parse.urlencode({'q': adresse_txt, 'limit': 1})}")
    feats = d.get("features") or []
    if not feats or feats[0].get("properties", {}).get("score", 0) < 0.4:
        return None
    lon, lat = feats[0]["geometry"]["coordinates"]
    _coords[adresse_txt] = (lon, lat)
    _labels[adresse_txt] = feats[0].get("properties", {}).get("label") or adresse_txt
    return _coords[adresse_txt], _labels[adresse_txt]


def geocoder(adresse_txt: str):
    """Adresse -> (longitude, latitude) via la Base Adresse Nationale (adresses françaises). None si introuvable."""
    r = _localiser(adresse_txt)
    return r[0] if r else None


def verifier_adresse(adresse_txt: str):
    """Pour la confirmation : ("ok", adresse trouvée) | ("introuvable", None) | ("inconnu", None) si pas de réseau."""
    if not TRAJET_REEL:
        return "inconnu", None
    try:
        r = _localiser(adresse_txt)
    except Exception:
        return "inconnu", None
    return ("ok", r[1]) if r else ("introuvable", None)


def trajet_reel(depart: str, arrivee: str):
    """Durée et distance de route (voiture), SANS trafic en temps réel (OSRM). None si une adresse est introuvable.
    Lève une exception si le réseau ou l'API ne répond pas."""
    a, b = geocoder(depart), geocoder(arrivee)
    if a is None or b is None:
        return None
    d = _get_json(f"{URL_ROUTE}{a[0]},{a[1]};{b[0]},{b[1]}?overview=false")
    route = d["routes"][0]
    minutes = max(1, round(route["duration"] / 60))
    return {"minutes": minutes, "normal": minutes, "distance": max(1, round(route["distance"] / 1000))}


def _trafic_simule(depart: str, arrivee: str) -> dict:
    base = 12 + zlib.crc32((depart + arrivee).encode("utf-8")) % 28       # 12 à 39 minutes, stable
    h = datetime.now().hour + datetime.now().minute / 60
    if 7 <= h < 9.5 or 16.5 <= h < 19.5:
        facteur = 0.55           # heure de pointe
    elif 12 <= h < 14:
        facteur = 0.2
    else:
        facteur = 0.05
    return {"minutes": base + round(base * facteur), "normal": base, "distance": round(base * 0.6)}


def duree_texte(minutes: int) -> str:
    """47 -> « 47 minutes » ; 60 -> « 1 heure » ; 347 -> « 5 heures 47 » (pour la voix)."""
    h, m = divmod(int(minutes), 60)
    if h == 0:
        return f"{m} minute{'s' if m > 1 else ''}"
    return f"{h} heure{'s' if h > 1 else ''}" + (f" {m:02d}" if m else "")


def trajet(nom: str):
    """Renvoie un dict (lieu, minutes, retard, distance, arrivee, simulation, introuvable)
    ou None si le lieu est inconnu. Départ = la maison (ou le travail pour rentrer chez soi).
    simulation=True : estimation factice (mode hors ligne ou réseau en panne), annoncée comme telle.
    retard=0 en mode réel : pas de circulation en direct."""
    n = normaliser(nom or "travail")
    lieux = _charger()
    if n not in lieux:
        return None
    depart = "travail" if n == "maison" else "maison"
    dep, arr = lieux.get(depart, ""), lieux[n]
    t, simulation = None, True
    if TRAJET_REEL:
        try:
            t = trajet_reel(dep, arr)
            simulation = False
            if t is None:
                return {"lieu": n, "introuvable": True}
        except Exception:
            t = None                 # réseau coupé, quota, API en panne : on retombe sur l'estimation
    if t is None:
        t = _trafic_simule(dep, arr)
    arrivee = datetime.now() + timedelta(minutes=t["minutes"])
    return {"lieu": n, "minutes": t["minutes"], "normal": t["normal"],
            "retard": max(0, t["minutes"] - t["normal"]) if simulation else 0,
            "distance": t["distance"], "arrivee": arrivee.strftime("%H:%M"),
            "heure": arrivee.hour, "minute": arrivee.minute,
            "simulation": simulation, "trafic": simulation,
            "duree": duree_texte(t["minutes"]), "tres_loin": (not simulation) and t["distance"] > 100}


# ---------- Saisie au clavier : python lieux.py ----------
# Plus fiable que la voix pour une adresse (Whisper se trompe sur les numéros et les noms de rues).
if __name__ == "__main__":
    print(f"Fichier : {FICHIER}\n")
    while True:
        print("Lieux enregistrés :")
        for n, a in _charger().items():
            print(f"  - {n} : {a}")
        nom = input("\nNom du lieu à ajouter ou modifier (maison, travail, salle de sport...)\n"
                    "ou « supprime X » ; Entrée pour quitter > ").strip()
        if not nom:
            break
        if nom.lower().startswith("supprim"):
            print(supprimer(nom.split(" ", 1)[1] if " " in nom else "")[1], "\n")
            continue
        adr = input("Adresse complète (numéro, rue, code postal, ville) > ").strip()
        print(ajouter(nom, adr)[1], "\n")