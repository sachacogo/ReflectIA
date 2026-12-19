"""Etend l'apercu camera a la mesure du pouls, et le rend plus reactif.

- intervalle 200 ms -> 100 ms
- apercu actif aussi pendant la mesure, pas seulement l'enregistrement
- vignette plus petite a l'ecran (190 px) pour rester hors de l'axe du regard

Prerequis : patch_apercu.py et patch_apercu2.py deja appliques.
"""

import io
import pathlib
import re
import shutil
import sys

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "interface.py"
HTML = DOSSIER / "interface.html"

ANCRE_MESURE = "r = faire_mesure(res)"


def sauvegarder(p, suffixe):
    copie = p.with_suffix(p.suffix + suffixe)
    if not copie.exists():
        shutil.copy2(p, copie)
        print(f"  sauvegarde : {copie.name}")


def patch_py():
    s = io.open(PY, encoding="utf-8").read()
    if "_demarrer_apercu" not in s:
        print("interface.py : lance d'abord patch_apercu.py puis patch_apercu2.py")
        return False

    change = False
    sauvegarder(PY, ".avant_apercu3")

    # 1. cadence du fil
    if "_APERCU.wait(0.2)" in s:
        s = s.replace("_APERCU.wait(0.2)", "_APERCU.wait(0.1)")
        print("  cadence de l'apercu : 200 ms -> 100 ms")
        change = True

    # 2. apercu pendant la mesure
    if re.search(r"_demarrer_apercu\(\)\s*\n\s*try:\s*\n\s*" + re.escape(ANCRE_MESURE), s):
        print("  mesure : deja encadree")
    else:
        m = re.search(r"^([ \t]*)" + re.escape(ANCRE_MESURE) + r"[ \t]*$", s, re.M)
        if not m:
            print(f"  mesure : ancre '{ANCRE_MESURE}' introuvable, non encadree")
        else:
            ind = m.group(1)
            s = s[:m.start()] + (
                f"{ind}_demarrer_apercu()\n"
                f"{ind}try:\n"
                f"{ind}    {ANCRE_MESURE}\n"
                f"{ind}finally:\n"
                f"{ind}    _arreter_apercu()"
            ) + s[m.end():]
            print("  mesure : apercu actif pendant faire_mesure()")
            change = True

    if change:
        io.open(PY, "w", encoding="utf-8").write(s)
        import ast
        ast.parse(s)
    return change


def patch_html():
    s = io.open(HTML, encoding="utf-8").read()
    if 'id="apercu"' not in s:
        print("interface.html : lance d'abord patch_apercu.py")
        return False
    if "width: 190px" in s:
        print("interface.html : deja applique")
        return False
    sauvegarder(HTML, ".avant_apercu3")
    s = s.replace("width: 320px;", "width: 190px;", 1)
    s = s.replace("bottom: 24px; right: 24px;", "bottom: 16px; right: 16px;", 1)
    io.open(HTML, "w", encoding="utf-8").write(s)
    print("  vignette : 320 px -> 190 px, collee au coin")
    return True


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    a = patch_py()
    b = patch_html()
    print("termine." if (a or b) else "rien a faire.")
