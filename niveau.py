import sys
import wave
import numpy as np

chemin = sys.argv[1] if len(sys.argv) > 1 else "/tmp/t.wav"
f = wave.open(chemin)
d = np.frombuffer(f.readframes(f.getnframes()), dtype=np.int16)
d = d.astype(np.float32) / 32768.0
crete = float(np.abs(d).max())
rms = float(np.sqrt((d ** 2).mean()))
print("crete %.3f   rms %.4f" % (crete, rms))
if crete < 0.02:
    print("rien capte")
elif crete > 0.95:
    print("sature")
else:
    print("signal present")
