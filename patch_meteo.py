#!/usr/bin/env python3

import shutil
import sys

ANCIEN_APPEL = '''        geo = _json("https://geocoding-api.open-meteo.com/v1/search?"
                    + urllib.parse.urlencode({"name": ville, "count": 1, "language": "fr"}))
        if not geo.get("results"):
            return f"Je ne trouve pas la ville {ville}."
        lieu = geo["results"][0]'''

NOUVEL_APPEL = '''        lieu = _geocode(ville)
        if lieu is None:
            return f"Je ne trouve pas la ville {ville}."'''

ANCRE = 'def get_meteo(ville: str = ""):'

FONCTION = '''import json as _json_mod
import pathlib as _pathlib
import time as _time_mod

_GEOCACHE = _pathlib.Path(__file__).resolve().parent / "geocache.json"
_geo_memoire = None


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


'''


def main():
    chemin = "assistant.py"
    source = open(chemin, encoding="utf-8").read()

    if "_geocode" in source:
        sys.exit("Le patch est deja applique.")
    if ANCIEN_APPEL not in source:
        sys.exit("Le bloc de geocodage ne correspond pas : il a change.")
    if ANCRE not in source:
        sys.exit("Fonction get_meteo introuvable.")

    nouveau = source.replace(ANCIEN_APPEL, NOUVEL_APPEL, 1)
    nouveau = nouveau.replace(ANCRE, FONCTION + ANCRE, 1)

    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_meteo")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print("assistant.py : geocodage mis en cache dans geocache.json")
    print("  premiere demande d'une ville : 2 requetes comme avant")
    print("  toutes les suivantes : 1 seule requete")
    print("Retour arriere : cp assistant.py.avant_meteo assistant.py")


if __name__ == "__main__":
    main()
