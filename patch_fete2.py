"""Elargit la detection de « c'est la fete » aux transcriptions approximatives.

Whisper rend « fete » par fete, faite, fait, fit, fetes... On accepte ces
variantes, mais seulement apres une tournure qui ne laisse pas de doute
(« c'est la », « on fait la », « lance la », « mode »), pour que « il fait
beau » ou « ca fait combien » ne declenchent rien.
"""

import io
import pathlib
import re
import shutil
import sys

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "assistant.py"

# variantes de « fete » telles que Whisper les ecrit
FETE = r"f(?:[êe]tes?|aites?|ait|its?|ete)"

MOTIF_NEUF = (
    r'    if re.search(r"(?:c[\'’ ]?est|on\s+fait|fai(?:re|sons)|lance|'
    r'commence)\s+la\s+' + FETE + r'\b|'
    r'mets?\s+l[\'’ ]?ambiance|fiesta|mode\s+' + FETE + r'\b", t):'
)


def main():
    if not PY.exists():
        print(f"introuvable : {PY}")
        return
    s = io.open(PY, encoding="utf-8").read()

    if "faire_la_fete" not in s:
        print("lance d'abord patch_fete.py")
        return
    if "aites?" in s:
        print("deja applique")
        return

    m = re.search(r'^    if re\.search\(r"[^"]*f\[\\u00ea.*?\n(?:.*?\n)??.*?\):$',
                  s, re.M)
    if m is None:
        m = re.search(r'^    if re\.search\(r"[^"]*?f\[[^"]*?\]te[^"]*?"\s*,\s*t\):$',
                      s, re.M)
    if m is None:
        bloc = re.search(r'^    if re\.search\((?:.|\n)*?\), t\):$|'
                         r'^    if re\.search\(r"(?:[^"]|"\s*\n\s*\')*?", t\):$',
                         s, re.M)
        m = bloc
    if m is None:
        print("motif de la fete introuvable, rien fait")
        print("montre :  grep -n 'faire_la_fete' -B2 -A2 assistant.py")
        return

    copie = PY.with_suffix(PY.suffix + ".avant_fete2")
    if not copie.exists():
        shutil.copy2(PY, copie)
        print(f"  sauvegarde : {copie.name}")

    s = s[:m.start()] + MOTIF_NEUF + s[m.end():]
    io.open(PY, "w", encoding="utf-8").write(s)

    import ast
    ast.parse(s)
    print("motif elargi : fete, fetes, faite, faites, fait, fit, fits, ete")


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    main()

