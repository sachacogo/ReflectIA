#!/usr/bin/env python3

import shutil
import sys

CHEMIN = "suivi_pouls.py"

NOUVELLE = '''def calibre_exposition(cap, peripherique, expo_forcee=0, gain=150,
                       cible=110.0):
    _v4l2(peripherique, "power_line_frequency=1",
          "exposure_dynamic_framerate=0", "auto_exposure=1",
          "white_balance_automatic=0")

    if expo_forcee > 0:
        _v4l2(peripherique, f"exposure_time_absolute={expo_forcee}",
              f"gain={gain}")
        for _ in range(8):
            cap.read()
        return expo_forcee

    retenu = (160, 0, 1e9, 0.0)
    for essai, amplification in ((80, 0), (160, 0), (250, 50), (320, 100),
                                 (320, 150), (320, 200), (320, 255)):
        _v4l2(peripherique, f"exposure_time_absolute={essai}",
              f"gain={amplification}")
        time.sleep(0.35)
        image = None
        for _ in range(8):
            ok, image = cap.read()
        if image is None:
            continue
        luminosite = float(image.mean())
        if abs(luminosite - cible) < retenu[2]:
            retenu = (essai, amplification, abs(luminosite - cible),
                      luminosite)
        if luminosite >= cible:
            break

    _v4l2(peripherique, f"exposure_time_absolute={retenu[0]}",
          f"gain={retenu[1]}")
    print(f"Calibration : expo {retenu[0]/10:.1f} ms, gain {retenu[1]}, "
          f"luminosite {retenu[3]:.0f}")
    return retenu[0]
'''

ANCIENS_ARGS = '    a.add_argument("--duree", type=float, default=DUREE_MESURE)'
NOUVEAUX_ARGS = (ANCIENS_ARGS + "\n"
                 '    a.add_argument("--expo", type=int, default=0)\n'
                 '    a.add_argument("--gain", type=int, default=150)\n'
                 '    a.add_argument("--cible", type=float, default=110.0)')

ANCIEN_APPEL = "    expo = calibre_exposition(cap, args.video)"
NOUVEL_APPEL = ("    expo = calibre_exposition(cap, args.video, args.expo,\n"
                "                              args.gain, args.cible)")


def main():
    source = open(CHEMIN, encoding="utf-8").read()

    if "expo_forcee" in source:
        sys.exit("Le patch est deja applique.")

    debut = source.find("def calibre_exposition")
    if debut < 0:
        sys.exit("calibre_exposition introuvable.")
    marque = "    return expo\n"
    fin = source.find(marque, debut)
    if fin < 0:
        sys.exit("Fin de la fonction introuvable.")
    fin += len(marque)

    if ANCIENS_ARGS not in source or ANCIEN_APPEL not in source:
        sys.exit("Les lignes d'arguments ou l'appel ont change.")

    shutil.copy(CHEMIN, CHEMIN + ".avant")
    nouveau = source[:debut] + NOUVELLE + source[fin:]
    nouveau = nouveau.replace(ANCIENS_ARGS, NOUVEAUX_ARGS)
    nouveau = nouveau.replace(ANCIEN_APPEL, NOUVEL_APPEL)
    open(CHEMIN, "w", encoding="utf-8").write(nouveau)

    compile(nouveau, CHEMIN, "exec")
    print("Patch applique. Sauvegarde : " + CHEMIN + ".avant")


if __name__ == "__main__":
    main()
