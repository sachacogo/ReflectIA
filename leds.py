"""Anneau WS2812B piloté en SPI (broche 19) sur Jetson Orin Nano.

Trois modes, au choix dans MODE ci-dessous :

    "mesure"     les LEDs s'allument pour la mesure du pouls seulement
    "camera"     elles s'allument dès que la caméra s'ouvre : reconnaissance
                 ET mesure
    "permanent"  elles restent allumées tant que le service tourne

Le module se dégrade proprement : si spidev manque ou si le bus n'est pas
accessible, les appels ne font rien et le miroir fonctionne comme avant.
"""

import atexit
import threading
import time

MODE = "mesure"
NB_LEDS = 30
LUMINOSITE = 0.35
STABILISATION = 0.6        # secondes avant de capturer, le temps que la
                           # lumière se stabilise sur le visage

_BIT_0 = 0b11000000
_BIT_1 = 0b11111000
_RESET = [0] * 250

_verrou = threading.Lock()
_spi = None
_dispo = False
_allume = False


def _ouvrir():
    global _spi, _dispo
    if _spi is not None:
        return _dispo
    try:
        import spidev
        _spi = spidev.SpiDev()
        _spi.open(0, 0)
        _spi.max_speed_hz = 6_400_000
        _spi.mode = 0
        _dispo = True
    except Exception as e:
        print(f"[leds] indisponibles : {e}")
        _spi = False
        _dispo = False
    return _dispo


def _ecrire(r, g, b):
    if not _ouvrir():
        return
    trame = list(_RESET)
    for _ in range(NB_LEDS):
        for octet in (g, r, b):
            trame += [_BIT_1 if octet & (1 << (7 - i)) else _BIT_0
                      for i in range(8)]
    try:
        _spi.writebytes2(trame + _RESET)
    except Exception as e:
        print(f"[leds] ecriture impossible : {e}")


def allumer(luminosite=None):
    """Blanc fixe. Rend True si les LEDs viennent de s'allumer."""
    global _allume
    with _verrou:
        if _allume:
            return False
        v = int(255 * (LUMINOSITE if luminosite is None else luminosite))
        _ecrire(v, v, v)
        _allume = _dispo
        return _allume


def eteindre():
    global _allume
    with _verrou:
        if not _allume:
            return
        _ecrire(0, 0, 0)
        _allume = False


def allumer_et_stabiliser(luminosite=None):
    """Allume, puis attend que l'éclairage se stabilise avant de rendre la main.

    N'attend que si les LEDs viennent réellement de s'allumer : inutile de
    retarder la mesure quand elles brûlent déjà, ou quand il n'y en a pas.
    """
    if allumer(luminosite):
        time.sleep(STABILISATION)


def sur_etat(etat=None, camera=None):
    """Point d'entrée unique, appelé à chaque changement d'état du miroir."""
    if MODE == "permanent":
        return
    if MODE == "mesure":
        if etat == "mesure":
            allumer_et_stabiliser()
        elif etat is not None:
            eteindre()
    elif MODE == "camera":
        if camera is True:
            allumer_et_stabiliser()
        elif camera is False:
            eteindre()


def demarrer():
    """À appeler une fois au lancement du service."""
    if MODE == "permanent":
        allumer()
        print(f"[leds] mode permanent, {int(LUMINOSITE * 100)} %")
    else:
        _ouvrir()
        print(f"[leds] mode {MODE}, {int(LUMINOSITE * 100)} %, "
              f"stabilisation {STABILISATION} s")


@atexit.register
def _fermer():
    try:
        eteindre()
        if _spi:
            _spi.close()
    except Exception:
        pass


if __name__ == "__main__":
    import sys
    niveau = float(sys.argv[1]) if len(sys.argv) > 1 else LUMINOSITE
    print(f"blanc a {int(niveau * 100)} % — Ctrl+C pour eteindre")
    allumer(niveau)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        eteindre()
        print("eteintes")
