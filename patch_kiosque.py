import io
import pathlib
import re
import shutil
import sys

CIBLE = pathlib.Path(sys.argv[1] if len(sys.argv) > 1
                     else pathlib.Path.home() / "lancer_kiosque.sh").resolve()

FLAGS = [
    "--disable-background-networking",
    "--disable-component-update",
    "--disable-sync",
    "--no-default-browser-check",
    "--no-first-run",
    "--disable-features=OptimizationHints,Translate,MediaRouter",
    "--safebrowsing-disable-auto-update",
    "--metrics-recording-only",
    "--disable-domain-reliability",
]

BINAIRES = ("chromium-browser", "chromium", "google-chrome-stable",
            "google-chrome", "chrome")


def main():
    if not CIBLE.exists():
        print(f"introuvable : {CIBLE}")
        return
    s = io.open(CIBLE, encoding="utf-8").read()

    if "--disable-background-networking" in s:
        print("deja applique")
        return

    lignes = s.split("\n")
    cible_i = None
    for i, l in enumerate(lignes):
        nu = l.strip()
        if nu.startswith("#"):
            continue
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", nu):
            continue                      # affectation de variable, pas un appel
        for b in BINAIRES:
            if re.search(r"(^|[\s/\"'])" + re.escape(b) + r"($|[\s\\\"'])", nu):
                cible_i = i
                binaire = b
                break
        if cible_i is not None:
            break

    if cible_i is None:
        print("aucune ligne de lancement du navigateur trouvee, rien fait")
        print("lignes du fichier :")
        for i, l in enumerate(lignes[:40], 1):
            print(f"  {i:3} {l}")
        return

    copie = CIBLE.with_suffix(CIBLE.suffix + ".avant_reseau")
    if not copie.exists():
        shutil.copy2(CIBLE, copie)
        print(f"  sauvegarde : {copie.name}")

    l = lignes[cible_i]
    ajout = " " + " ".join(FLAGS)
    m = re.search(r"(^|[\s/\"'])" + re.escape(binaire) + r"($|[\s\\\"'])", l)
    pos = m.end(0) - (1 if m.group(2) else 0)
    lignes[cible_i] = l[:pos] + ajout + l[pos:]

    io.open(CIBLE, "w", encoding="utf-8").write("\n".join(lignes))
    print(f"ligne {cible_i + 1} : {len(FLAGS)} options ajoutees apres '{binaire}'")
    print("  " + lignes[cible_i].strip()[:160])


if __name__ == "__main__":
    print(f"fichier : {CIBLE}")
    main()
