#!/usr/bin/env python3

import re
import shutil
import sys

NOUVEAU = '''import os as _os
import subprocess as _sp


def _source_micro(motif="Brio"):
    try:
        sortie = _sp.run(["pactl", "list", "sources", "short"],
                         capture_output=True, text=True, timeout=5).stdout
    except Exception:
        return None
    for ligne in sortie.splitlines():
        champs = ligne.split("\\t")
        if len(champs) > 1 and motif.lower() in champs[1].lower() \\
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

MICRO = "pulse"'''


def main():
    chemin = "agent.py"
    source = open(chemin, encoding="utf-8").read()

    if "_source_micro" in source:
        sys.exit("Le patch est deja applique.")

    motif = re.compile(r'^MICRO = .*$', re.MULTILINE)
    if not motif.search(source):
        sys.exit("Ligne MICRO introuvable dans agent.py : lancez patch_micro.py d'abord.")

    nouveau = motif.sub(lambda m: NOUVEAU, source, count=1)

    if "device=MICRO" not in nouveau:
        sys.exit("device=MICRO absent des flux audio : patch_micro.py pas applique.")

    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_audio")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print("agent.py : micro route par pulseaudio, source Brio resolue au demarrage")
    print("Retour arriere : cp agent.py.avant_audio agent.py")


if __name__ == "__main__":
    main()
