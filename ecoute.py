import sys
import wave
import numpy as np
import sounddevice as sd

MICRO = "pulse"
TAUX = 16000
DUREE = float(sys.argv[1]) if len(sys.argv) > 1 else 4.0
SORTIE = "dernier_dit.wav"

print("parlez pendant %.0f secondes..." % DUREE)
audio = sd.rec(int(DUREE * TAUX), samplerate=TAUX, channels=1,
               dtype="float32", device=MICRO)
sd.wait()
audio = audio.reshape(-1)

crete = float(np.abs(audio).max())
rms = float(np.sqrt((audio ** 2).mean()))
print("crete %.3f    rms %.4f" % (crete, rms))

if crete < 0.02:
    print("rien capte")
elif crete > 0.95:
    print("sature")

pcm = np.clip(audio * 32767.0, -32768, 32767).astype(np.int16)
with wave.open(SORTIE, "wb") as f:
    f.setnchannels(1)
    f.setsampwidth(2)
    f.setframerate(TAUX)
    f.writeframes(pcm.tobytes())
print("ecrit %s   ->  aplay %s" % (SORTIE, SORTIE))

try:
    import agent
except Exception as e:
    print("agent indisponible : %s" % e)
    sys.exit(0)

for beam in (1, 5):
    try:
        texte = agent.transcrire(audio, beam=beam)
    except TypeError:
        try:
            texte = agent.transcrire(audio)
        except Exception as e:
            print("transcrire a echoue : %s" % e)
            break
        print("whisper          : %r" % texte)
        break
    except Exception as e:
        print("transcrire a echoue : %s" % e)
        break
    print("whisper beam=%d   : %r" % (beam, texte))
