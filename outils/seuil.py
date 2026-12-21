import numpy as np
import sounddevice as sd

MICRO = "pulse"
TAUX = 16000
BLOC = 1024

print("entrees vues par portaudio :")
for i, d in enumerate(sd.query_devices()):
    if d["max_input_channels"]:
        print("  %2d  %s" % (i, d["name"]))
print()


def niveaux(duree):
    audio = sd.rec(int(duree * TAUX), samplerate=TAUX, channels=1,
                   dtype="float32", device=MICRO)
    sd.wait()
    audio = audio.reshape(-1)
    n = len(audio) // BLOC
    blocs = audio[:n * BLOC].reshape(n, BLOC)
    return np.sqrt((blocs ** 2).mean(axis=1))


print("silence complet pendant 3 s...")
bruit = niveaux(3.0)
print("  bruit   moyen %.4f   max %.4f" % (bruit.mean(), bruit.max()))
print()

print("dites 'miroir' plusieurs fois pendant 5 s, a la distance du miroir...")
voix = niveaux(5.0)
print("  voix    max %.4f   mediane des blocs actifs %.4f"
      % (voix.max(), np.median(voix[voix > voix.max() * 0.3])))
print()

for facteur in (3.0, 2.5, 2.0, 1.5):
    seuil = max(0.01, float(bruit.mean()) * facteur)
    passent = int((voix > seuil).sum())
    faux = int((bruit > seuil).sum())
    print("facteur %.1f  -> seuil %.4f   blocs de voix au-dessus %3d/%d"
          "   blocs de bruit au-dessus %d"
          % (facteur, seuil, passent, len(voix), faux))

print()
print("il faut des blocs de voix au-dessus et zero bloc de bruit au-dessus")
