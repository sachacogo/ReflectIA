#!/usr/bin/env python3

import shutil
import sys

ANCIEN = ("      document.getElementById('cLib').textContent = "
          "e.bpm != null ? 'bpm · dernière mesure' : 'Pouls';")

NOUVEAU = ("      document.getElementById('cLib').textContent = "
           "e.bpm == null ? 'Pouls'\n"
           "        : (e.snr != null ? 'bpm · SNR ' + e.snr + ' dB'\n"
           "                         : 'bpm · dernière mesure');")


def main():
    chemin = "interface.html"
    source = open(chemin, encoding="utf-8").read()

    if "e.snr != null" in source:
        sys.exit("Le patch est deja applique.")
    if ANCIEN not in source:
        sys.exit("Ligne cLib introuvable dans interface.html : elle a change.")

    nouveau = source.replace(ANCIEN, NOUVEAU, 1)

    shutil.copy(chemin, chemin + ".avant_snr")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print("interface.html : SNR affiche sous le bpm")
    print("Retour arriere : cp interface.html.avant_snr interface.html")


if __name__ == "__main__":
    main()
