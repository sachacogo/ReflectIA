#!/usr/bin/env python3

import shutil
import sys

ASSISTANT = [
    (
        '''MODEL = "qwen2.5:3b"
KEEP_ALIVE = "30m"   # garde le modèle en mémoire : évite le chargement à chaque demande''',
        '''MODEL = "qwen2.5:3b"
KEEP_ALIVE = "30m"   # garde le modèle en mémoire : évite le chargement à chaque demande

# Latence : le prompt demande deux phrases, on plafonne pour que le modèle ne
# parte pas en digression. num_ctx réduit accélère aussi le premier token.
NUM_PREDICT = 80
NUM_CTX = 2048
TEMPERATURE = 0.2'''
    ),
    (
        '''    for chunk in ollama.chat(
        model=MODEL,
        messages=messages,
        tools=list(TOOLS.values()),
        stream=True,
        keep_alive=KEEP_ALIVE,
    ):''',
        '''    for chunk in ollama.chat(
        model=MODEL,
        messages=messages,
        tools=list(TOOLS.values()),
        stream=True,
        keep_alive=KEEP_ALIVE,
        options={"num_predict": NUM_PREDICT, "num_ctx": NUM_CTX,
                 "temperature": TEMPERATURE},
    ):'''
    ),
]

AGENT = [
    (
        '''SILENCE_FIN = 0.8       # secondes de silence qui terminent la phrase (commande)''',
        '''SILENCE_FIN = 0.6       # secondes de silence qui terminent la phrase (commande)'''
    ),
    (
        '''def transcrire(audio, prompt=VOCABULAIRE, beam=5, vad=False):''',
        '''def transcrire(audio, prompt=VOCABULAIRE, beam=1, vad=False):'''
    ),
]

INTERFACE = [
    (
        '''DUREE_AFFICHAGE = 8     # secondes d'affichage d'un résultat avant de repasser en veille''',
        '''DUREE_AFFICHAGE = 5     # secondes d'affichage d'un résultat avant de repasser en veille'''
    ),
    (
        '''    ajouter("assistant", res.get("_ecran") or res["texte"])''',
        '''    print(f"[latence] premier mot {res.get('t_premier_mot', 0):.2f} s | "
          f"total {res.get('t_total', 0):.2f} s")
    ajouter("assistant", res.get("_ecran") or res["texte"])'''
    ),
]


def verifie(chemin, remplacements):
    """Aucun fichier n'est touché tant que tous ne sont pas prêts."""
    source = open(chemin, encoding="utf-8").read()
    manquants = [a for a, _ in remplacements if a not in source]
    if manquants:
        print(f"\n--- {chemin} : {len(manquants)} bloc(s) introuvable(s) ---")
        for a in manquants:
            print("  >>> " + a.splitlines()[0][:90])
        return None
    for ancien, nouveau in remplacements:
        source = source.replace(ancien, nouveau, 1)
    compile(source, chemin, "exec")
    return source


def main():
    if "NUM_PREDICT" in open("assistant.py", encoding="utf-8").read():
        sys.exit("Le patch est deja applique.")

    travaux = [("assistant.py", ASSISTANT), ("agent.py", AGENT),
               ("interface.py", INTERFACE)]
    prets = {}
    for chemin, remplacements in travaux:
        resultat = verifie(chemin, remplacements)
        if resultat is None:
            sys.exit("\nEchec : aucun fichier n'a ete modifie.")
        prets[chemin] = resultat

    for chemin, remplacements in travaux:
        shutil.copy(chemin, chemin + ".avant_vitesse")
        open(chemin, "w", encoding="utf-8").write(prets[chemin])
        print(f"{chemin} : {len(remplacements)} modifications")
    print("""
Modifications :
  assistant.py   num_predict 80, num_ctx 2048, temperature 0.2
  agent.py       beam 5 -> 1, silence de fin 0.8 -> 0.6 s
  interface.py   affichage 8 -> 5 s, et la latence est imprimee

Retour arriere :
  cp assistant.py.avant_vitesse assistant.py
  cp agent.py.avant_vitesse agent.py
  cp interface.py.avant_vitesse interface.py
""")


if __name__ == "__main__":
    main()
