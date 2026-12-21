import time
import numpy as np
import pathlib
import sys
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))  # modules du miroir
import miroir_vision as V

ESSAIS = 5

if not V.demarrer():
    raise SystemExit("demarrage impossible : le service tient-il la camera ?")

print("placez-vous devant la camera, %d essais\n" % ESSAIS)
print("essai  ouverture  identification  total   resultat")

ouv, ide, tot = [], [], []
for i in range(ESSAIS):
    V.endormir()
    time.sleep(1.5)
    t0 = time.monotonic()
    cap = V._camera()
    t1 = time.monotonic()
    if cap is None:
        print("%5d  camera indisponible" % (i + 1))
        continue
    trouve = V._identifie(cap)
    t2 = time.monotonic()
    a, b = t1 - t0, t2 - t1
    ouv.append(a)
    ide.append(b)
    tot.append(a + b)
    print("%5d  %7.2f s  %12.2f s  %5.2f s   %s (%.3f)"
          % (i + 1, a, b, a + b, trouve or "inconnu", V.score()))

V.endormir()

if tot:
    print()
    print("ouverture camera     moyenne %.2f s   min %.2f   max %.2f"
          % (np.mean(ouv), np.min(ouv), np.max(ouv)))
    print("identification seule moyenne %.2f s   min %.2f   max %.2f"
          % (np.mean(ide), np.min(ide), np.max(ide)))
    print("total                moyenne %.2f s   min %.2f   max %.2f"
          % (np.mean(tot), np.min(tot), np.max(tot)))
    print()
    print("EF7 vise < 1 s : identification seule %s"
          % ("TENU" if np.max(ide) < 1.0 else "ECART"))
    print("           total %s"
          % ("TENU" if np.max(tot) < 1.0 else "ECART"))
