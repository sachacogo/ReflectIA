#!/usr/bin/env python3

import shutil
import sys

ANCIENNE_CONST = '''FREQ = 16000              # Whisper attend du 16 kHz'''
NOUVELLE_CONST = '''FREQ = 16000              # Whisper attend du 16 kHz

# Micro utilise, designe par son NOM et non par son numero : le numero de carte
# change a chaque rebranchement, le nom non. None = peripherique par defaut du
# systeme, a eviter sur le miroir (le defaut se deplace tout seul).
MICRO = "Brio 100"'''

ANCIEN_FLUX = ('        with sd.InputStream(samplerate=FREQ, channels=1, '
               'dtype="float32", blocksize=n) as flux:')
NOUVEAU_FLUX = ('        with sd.InputStream(samplerate=FREQ, channels=1, '
                'dtype="float32", blocksize=n,\n'
                '                            device=MICRO) as flux:')

ANCIEN_FLUX2 = ('    with sd.InputStream(samplerate=FREQ, channels=1, '
                'dtype="float32", blocksize=n) as flux:')
NOUVEAU_FLUX2 = ('    with sd.InputStream(samplerate=FREQ, channels=1, '
                 'dtype="float32", blocksize=n,\n'
                 '                        device=MICRO) as flux:')


def main():
    chemin = "agent.py"
    source = open(chemin, encoding="utf-8").read()

    if "MICRO =" in source:
        sys.exit("Le patch est deja applique.")
    if ANCIENNE_CONST not in source:
        sys.exit("Ligne FREQ introuvable dans agent.py.")

    nombre = source.count(ANCIEN_FLUX) + source.count(ANCIEN_FLUX2)
    if nombre == 0:
        sys.exit("Aucun sd.InputStream trouve : la ligne a change.")

    nouveau = source.replace(ANCIENNE_CONST, NOUVELLE_CONST, 1)
    nouveau = nouveau.replace(ANCIEN_FLUX, NOUVEAU_FLUX)
    nouveau = nouveau.replace(ANCIEN_FLUX2, NOUVEAU_FLUX2)

    compile(nouveau, chemin, "exec")
    shutil.copy(chemin, chemin + ".avant_micro")
    open(chemin, "w", encoding="utf-8").write(nouveau)

    print(f"agent.py : {nombre} flux audio fixes sur MICRO = \"Brio 100\"")
    print("Pour changer de micro, une seule ligne a modifier en tete d'agent.py.")
    print("Retour arriere : cp agent.py.avant_micro agent.py")


if __name__ == "__main__":
    main()
