#!/usr/bin/env python3

import shutil
import sys

ANCRE = "def _geocode(ville):"

FONCTION = '''import socket as _socket_mod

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


'''

ANCIEN_TEST = '''    if not RESEAU:
        return "La météo n'est pas disponible : le miroir fonctionne hors ligne."'''

NOUVEAU_TEST = '''    if not RESEAU or not _reseau_dispo():
        return "La météo n'est pas disponible : le miroir fonctionne hors ligne."'''


def main():
    chemin = "assistant.py"
    source = open(chemin, encoding="utf-8").read()

    if "_reseau_dispo" in source:
        sys.exit("Le patch est deja applique.")
    if ANCRE not in source:
        sys.exit("Fonction _geocode introuvable : lancez patch_meteo.py d'abord.")
    if ANCIEN_TEST not in source:
        sys.exit("Le test RESEAU de get_meteo ne correspond pas : il a change.")

    nouveau = source.replace(ANCRE, FONCTION + ANCRE, 1)
    nouveau = nouveau.replace(ANCIEN_TEST, NOUVEAU_TEST, 1)
    n = nouveau.count("urlopen(url, timeout=5)")
    nouveau = nouveau.replace("urlopen(url, timeout=5)", "urlopen(url, timeout=3)")

    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_horsligne")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print("assistant.py : detection du reseau avant toute requete")
    print("  test direct par adresse IP, 0,8 s maximum, resultat garde 20 s")
    print("  %d timeout(s) HTTP ramene(s) de 5 a 3 s" % n)
    print("Retour arriere : cp assistant.py.avant_horsligne assistant.py")


if __name__ == "__main__":
    main()
