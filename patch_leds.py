"""Branche leds.py sur interface.py : un seul point d'accroche, maj()."""

import io
import pathlib
import re
import shutil
import sys

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "interface.py"

IMPORT = "import leds"

MAJ_NEUF = '''def maj(**kw):
    with verrou:
        etat.update(kw)
    if "etat" in kw or "camera" in kw:
        leds.sur_etat(kw.get("etat"), kw.get("camera"))
'''

MAJ_ANCIEN = '''def maj(**kw):
    with verrou:
        etat.update(kw)
'''


def main():
    if not PY.exists():
        print(f"introuvable : {PY}")
        return
    s = io.open(PY, encoding="utf-8").read()

    if "leds.sur_etat" in s:
        print("deja applique")
        return
    if MAJ_ANCIEN not in s:
        print("la fonction maj() n'a pas la forme attendue, rien fait")
        print("montre la sortie de :  grep -n 'def maj' -A4 interface.py")
        return

    copie = PY.with_suffix(PY.suffix + ".avant_leds")
    if not copie.exists():
        shutil.copy2(PY, copie)
        print(f"  sauvegarde : {copie.name}")

    # 1. import, juste avant la definition de maj (donc apres les autres imports)
    s = s.replace(MAJ_ANCIEN, MAJ_NEUF, 1)
    if IMPORT not in s:
        m = re.search(r"^(import|from)\s+\S+.*$", s, re.M)
        if m:
            fin = s.index("\n", m.start()) + 1
            s = s[:fin] + IMPORT + "\n" + s[fin:]
        else:
            s = IMPORT + "\n" + s

    # 2. demarrage : juste apres le premier appel de maj() au lancement, ou
    #    a defaut avant le bloc principal
    if "leds.demarrer()" not in s:
        m = re.search(r'^if __name__ == ["\']__main__["\']:\s*$', s, re.M)
        if m:
            fin = s.index("\n", m.start()) + 1
            indent = "    "
            s = s[:fin] + indent + "leds.demarrer()\n" + s[fin:]
        else:
            s = s.rstrip("\n") + "\n\nleds.demarrer()\n"

    io.open(PY, "w", encoding="utf-8").write(s)

    import ast
    ast.parse(s)
    print("interface.py : maj() appelle leds.sur_etat, demarrage ajoute")
    print("mode actuel :", end=" ")
    try:
        t = io.open(DOSSIER / "leds.py", encoding="utf-8").read()
        print(re.search(r'^MODE = "(\w+)"', t, re.M).group(1))
    except Exception:
        print("leds.py introuvable dans ce dossier")


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    main()
