#!/usr/bin/env python3

import shutil
import sys

ANCIENNE_CONST = ("FACTEUR_BRUIT = 3.0     # le seuil = max(SEUIL_MIN, "
                  "bruit ambiant x 3)")
NOUVELLE_CONST = ("FACTEUR_BRUIT = 3.0     # le seuil = max(SEUIL_MIN, "
                  "bruit ambiant x 3)\n"
                  "PURGE_BLOCS = 5         # blocs jetes a l'ouverture "
                  "(transitoire du flux)\n"
                  "MESURE_BLOCS = 10       # blocs mesures pour le bruit ambiant")

ANCIENNE_FONCTION = '''def calibrer() -> float:
    """Mesure le bruit ambiant (0,3 s) et renvoie le seuil de parole."""
    n = int(BLOC * FREQ)
    with sd.InputStream(samplerate=FREQ, channels=1, dtype="float32", blocksize=n,
                        device=MICRO) as flux:
        niveaux = [float(np.sqrt(np.mean(flux.read(n)[0] ** 2))) for _ in range(3)]
    seuil = max(SEUIL_MIN, float(np.mean(niveaux)) * FACTEUR_BRUIT)
    if DEBUG_NIVEAU:
        print(f"[micro] bruit ambiant {np.mean(niveaux):.4f} -> seuil {seuil:.4f}")
    return seuil'''

NOUVELLE_FONCTION = '''def calibrer() -> float:
    """Mesure le bruit ambiant et renvoie le seuil de parole."""
    n = int(BLOC * FREQ)
    with sd.InputStream(samplerate=FREQ, channels=1, dtype="float32", blocksize=n,
                        device=MICRO) as flux:
        for _ in range(PURGE_BLOCS):
            flux.read(n)
        niveaux = [float(np.sqrt(np.mean(flux.read(n)[0] ** 2)))
                   for _ in range(MESURE_BLOCS)]
    bruit = float(np.median(niveaux))
    seuil = max(SEUIL_MIN, bruit * FACTEUR_BRUIT)
    if DEBUG_NIVEAU:
        print(f"[micro] bruit ambiant {bruit:.4f} -> seuil {seuil:.4f} "
              f"(min {min(niveaux):.4f} max {max(niveaux):.4f})")
    return seuil'''


def main():
    chemin = "agent.py"
    source = open(chemin, encoding="utf-8").read()

    if "PURGE_BLOCS" in source:
        sys.exit("Le patch est deja applique.")
    if ANCIENNE_CONST not in source:
        sys.exit("Ligne FACTEUR_BRUIT introuvable dans agent.py.")
    if ANCIENNE_FONCTION not in source:
        sys.exit("La fonction calibrer() ne correspond pas : elle a change.")

    nouveau = source.replace(ANCIENNE_CONST, NOUVELLE_CONST, 1)
    nouveau = nouveau.replace(ANCIENNE_FONCTION, NOUVELLE_FONCTION, 1)

    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_calibre")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print("agent.py : calibrage corrige")
    print("  0,5 s jetees a l'ouverture, 1 s mesuree, mediane au lieu de moyenne")
    print("Retour arriere : cp agent.py.avant_calibre agent.py")


if __name__ == "__main__":
    main()
