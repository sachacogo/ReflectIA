import io
import pathlib
import re
import shutil
import sys
import time

DOSSIER = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
PY = DOSSIER / "interface.py"
HTML = DOSSIER / "interface.html"

BLOC_PY = '''

# --- apercu camera pendant l'enregistrement d'un visage ---------------------
import base64 as _b64
import threading as _th

import cv2 as _cv

import suivi_pouls as _sp

_APERCU = _th.Event()


def _fil_apercu():
    while _APERCU.is_set():
        img = _sp.ETAT.lecture().get("image")
        if img is not None:
            try:
                petite = _cv.resize(img, (320, 240))
                ok, buf = _cv.imencode(".jpg", petite,
                                       [_cv.IMWRITE_JPEG_QUALITY, 70])
                if ok:
                    maj(apercu=_b64.b64encode(buf).decode())
            except Exception:
                pass
        _APERCU.wait(0.2)
    maj(apercu=None)


def _demarrer_apercu():
    if _APERCU.is_set():
        return
    _APERCU.set()
    _th.Thread(target=_fil_apercu, daemon=True).start()


def _arreter_apercu():
    _APERCU.clear()
# --- fin apercu -------------------------------------------------------------
'''

CSS = '''
  #apercu { position: fixed; bottom: 24px; right: 24px; width: 320px;
            border-radius: 12px; display: none; z-index: 60;
            box-shadow: 0 8px 28px rgba(0,0,0,.6); }
'''

JS = '''
    var _ap = document.getElementById('apercu');
    if (_ap) {
      if (e.apercu) { _ap.src = 'data:image/jpeg;base64,' + e.apercu; _ap.style.display = 'block'; }
      else { _ap.style.display = 'none'; _ap.removeAttribute('src'); }
    }
'''

ANCRE_JS = "cc.classList.toggle('actif', e.etat === 'mesure' || e.etat === 'bpm');"
ANCRE_APPEL = "n = miroir_vision.enregistrer(cible)"


def lire(p):
    return io.open(p, encoding="utf-8").read()


def ecrire(p, s):
    io.open(p, "w", encoding="utf-8").write(s)


def sauvegarder(p):
    copie = p.with_suffix(p.suffix + ".avant_apercu")
    if not copie.exists():
        shutil.copy2(p, copie)
        print(f"  sauvegarde : {copie.name}")


def patch_py():
    s = lire(PY)
    if "_demarrer_apercu" in s:
        print("interface.py : deja applique")
        return False
    if ANCRE_APPEL not in s:
        print("interface.py : ancre introuvable, rien fait")
        return False
    sauvegarder(PY)
    s = s.rstrip("\n") + "\n" + BLOC_PY

    def remplace(m):
        indent = m.group(1)
        return (f"{indent}_demarrer_apercu()\n"
                f"{indent}try:\n"
                f"{indent}    {ANCRE_APPEL}\n"
                f"{indent}finally:\n"
                f"{indent}    _arreter_apercu()")

    s, n = re.subn(r"^([ \t]*)" + re.escape(ANCRE_APPEL) + r"[ \t]*$",
                   remplace, s, count=1, flags=re.M)
    if n != 1:
        print("interface.py : appel non remplace, rien fait")
        return False
    ecrire(PY, s)
    print("interface.py : fil d'apercu ajoute, appel encadre")
    return True


def patch_html():
    s = lire(HTML)
    if "id=\"apercu\"" in s or "id='apercu'" in s:
        print("interface.html : deja applique")
        return False
    if ANCRE_JS not in s:
        print("interface.html : ancre introuvable, rien fait")
        return False
    sauvegarder(HTML)
    s = s.replace(ANCRE_JS, ANCRE_JS + "\n" + JS.strip("\n"), 1)
    if "</style>" in s:
        s = s.replace("</style>", CSS + "</style>", 1)
    if "</body>" in s:
        s = s.replace("</body>", '  <img id="apercu" alt="">\n</body>', 1)
    else:
        s = s.rstrip() + '\n<img id="apercu" alt="">\n'
    ecrire(HTML, s)
    print("interface.html : balise, style et rendu ajoutes")
    return True


if __name__ == "__main__":
    print(f"dossier : {DOSSIER}")
    a = patch_py()
    b = patch_html()
    print("termine." if (a or b) else "rien a faire.")
