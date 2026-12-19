"""Ajoute la fonction vocale « c'est la fete » a assistant.py.

Cinq points touches :
  1. le prompt systeme (regle de routage)
  2. la definition de la fonction
  3. la table TOOLS
  4. les mots-cles de rapprochement
  5. le routage de secours

La fete demarre avec 2,5 s de retard, le temps que la voix annonce
« C'est la fete ! » sans se superposer a la musique.
"""

import io
import pathlib
import re
import shutil
import sys

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "assistant.py"

LIGNE_PROMPT = (
    '    "oublier, supprimer ou effacer le VISAGE de quelqu\'un -> oublier_visage ; "\n'
    '    "faire la fete, mettre l\'ambiance, \'c\'est la fete\' -> faire_la_fete. "\n'
)
ANCIENNE_LIGNE = (
    '    "oublier, supprimer ou effacer le VISAGE de quelqu\'un -> oublier_visage. "\n'
)

FONCTION = '''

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
'''

ANCRE_TOOLS = '    "oublier_visage": oublier_visage,\n}'
TOOLS_NEUF = '    "oublier_visage": oublier_visage,\n    "faire_la_fete": faire_la_fete,\n}'

ANCRE_MOTS = '    "oublier_visage": r"visage|reconna|t[êe]te",\n}'
MOTS_NEUF = ('    "oublier_visage": r"visage|reconna|t[êe]te",\n'
             '    "faire_la_fete": r"f[êe]te|ambiance|party|fiesta",\n}')

ANCRE_SECOURS = '    t = texte.lower()\n'
SECOURS_NEUF = (
    '    t = texte.lower()\n'
    '    # La fete en premier : aucun de ces mots n\'appartient a une autre famille.\n'
    '    if re.search(r"c[\'\u2019 ]?est la f[\u00eae]te|'
    'fai(?:re|t|sons) la f[\u00eae]te|'
    'mets? l[\'\u2019 ]?ambiance|fiesta|'
    'mode f[\u00eae]te|lance la f[\u00eae]te", t):\n'
    '        return ("faire_la_fete", {})\n'
)


def main():
    if not PY.exists():
        print(f"introuvable : {PY}")
        return
    s = io.open(PY, encoding="utf-8").read()

    if "faire_la_fete" in s:
        print("deja applique")
        return

    manquants = []
    if ANCIENNE_LIGNE not in s:
        manquants.append("ligne du prompt (oublier_visage)")
    if ANCRE_TOOLS not in s:
        manquants.append("table TOOLS")
    if ANCRE_MOTS not in s:
        manquants.append("mots-cles")
    if ANCRE_SECOURS not in s:
        manquants.append("routage de secours")
    if manquants:
        print("ancres introuvables :", ", ".join(manquants))
        print("rien n'a ete modifie")
        return

    copie = PY.with_suffix(PY.suffix + ".avant_fete")
    if not copie.exists():
        shutil.copy2(PY, copie)
        print(f"  sauvegarde : {copie.name}")

    s = s.replace(ANCIENNE_LIGNE, LIGNE_PROMPT, 1)
    print("  1/5 prompt systeme")

    # la fonction, juste avant la table TOOLS
    i = s.index("# ---------- Outils : seules ces fonctions")
    s = s[:i] + FONCTION.strip("\n") + "\n\n\n" + s[i:]
    print("  2/5 fonction faire_la_fete")

    s = s.replace(ANCRE_TOOLS, TOOLS_NEUF, 1)
    print("  3/5 table TOOLS")

    s = s.replace(ANCRE_MOTS, MOTS_NEUF, 1)
    print("  4/5 mots-cles")

    s = s.replace(ANCRE_SECOURS, SECOURS_NEUF, 1)
    print("  5/5 routage de secours")

    io.open(PY, "w", encoding="utf-8").write(s)

    import ast
    ast.parse(s)
    n = len(re.findall(r'^\s{4}"\w+": \w+,$',
                       s[s.index("TOOLS = {"):s.index("}", s.index("TOOLS = {"))],
                       re.M))
    print(f"ok — la table declare maintenant {n} fonctions")


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    main()
