import io
import pathlib
import shutil
import sys

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "interface.py"

DEBUT = "# --- apercu camera pendant l'enregistrement d'un visage ---"
FIN = "# --- fin apercu ---"
ANCRE = "def maj(**kw):"


def main():
    s = io.open(PY, encoding="utf-8").read()
    if "_demarrer_apercu" not in s:
        print("bloc absent : lance d'abord patch_apercu.py")
        return
    i = s.find(DEBUT)
    j = s.find(FIN)
    if i == -1 or j == -1:
        print("marqueurs introuvables, rien fait")
        return
    j = s.index("\n", j) + 1
    bloc = s[i:j]
    reste = s[:i] + s[j:]

    k = reste.find(ANCRE)
    if k == -1:
        print("ancre 'def maj' introuvable, rien fait")
        return
    if reste.find(DEBUT) != -1:
        print("bloc encore present apres retrait, rien fait")
        return
    if k < reste.find("_demarrer_apercu()"):
        pass

    copie = PY.with_suffix(PY.suffix + ".avant_deplacement")
    if not copie.exists():
        shutil.copy2(PY, copie)
        print(f"  sauvegarde : {copie.name}")

    neuf = reste[:k] + bloc.rstrip("\n") + "\n\n\n" + reste[k:]
    neuf = neuf.replace("\n\n\n\n\n", "\n\n\n")
    io.open(PY, "w", encoding="utf-8").write(neuf)

    import ast
    ast.parse(neuf)
    ligne_bloc = neuf[:neuf.find(DEBUT)].count("\n") + 1
    ligne_appel = neuf[:neuf.find("_demarrer_apercu()")].count("\n") + 1
    print(f"bloc deplace en ligne {ligne_bloc}, appel en ligne {ligne_appel}")
    print("ok : le bloc est maintenant defini avant son usage.")


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    main()
