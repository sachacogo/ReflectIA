#!/usr/bin/env python3

import shutil
import sys

REMPLACEMENTS_INTERFACE = [
    (
        "import voix         # la voix du miroir",
        "import voix         # la voix du miroir\nimport miroir_vision"
    ),
    (
        "SIMULATION = True       # True : la mesure du pouls est simulée "
        "(20 s + valeur factice), et c'est écrit à l'écran",
        "SIMULATION = False      # la mesure vient de la camera (rPPG)"
    ),
    (
        '''    "bpm": None,
    "camera": False,''',
        '''    "bpm": None,
    "snr": None,
    "nom": None,
    "camera": False,'''
    ),
    (
        '''def reinitialiser():
    # La météo et le dernier pouls restent affichés dans leurs widgets entre deux questions.
    maj(etat="veille", transcription="", reponse="", message="", camera=False)''',
        '''def reinitialiser():
    # La météo et le dernier pouls restent affichés dans leurs widgets entre deux questions.
    miroir_vision.endormir()
    maj(etat="veille", transcription="", reponse="", message="",
        camera=False, nom=None)'''
    ),
    (
        '''def faire_mesure(res: dict):
    """Renvoie le pouls en bpm.
    >>> C'est ICI que Sacha branchera la vraie chaîne rPPG (caméra, POS, FFT)."""
    m = re.search(r"(\\d+)\\s*battements", res["texte"])
    bpm = int(m.group(1)) if m else None
    if SIMULATION:
        maj(etat="mesure", camera=True, duree=DUREE_MESURE, secondes_restantes=DUREE_MESURE)
        for s in range(DUREE_MESURE, 0, -1):
            maj(secondes_restantes=s)
            time.sleep(1)
        maj(camera=False)
    return bpm''',
        '''def faire_mesure(res: dict):
    """Chaine rPPG : camera, POS, FFT, SNR, historique par personne.
    Le chiffre ne vient jamais du modele de langage."""
    maj(etat="mesure", camera=True, duree=DUREE_MESURE,
        secondes_restantes=DUREE_MESURE)
    r = miroir_vision.mesurer(
        duree=DUREE_MESURE,
        sur_seconde=lambda s: maj(secondes_restantes=s))
    maj(camera=False)
    print(f"[pouls] {r}")
    return r'''
    ),
    (
        '''    if res["action"] == "mesurer_pouls":
        bpm = faire_mesure(res)
        maj(etat="bpm", bpm=bpm, reponse=res["texte"])
        duree = DUREE_AFFICHAGE''',
        '''    if res["action"] == "mesurer_pouls":
        r = faire_mesure(res)
        res["texte"] = r["texte"]
        maj(etat="bpm", bpm=r.get("bpm"), snr=r.get("snr"),
            reponse=r["texte"])
        duree = DUREE_AFFICHAGE'''
    ),
    (
        '''            reinitialiser()
            reste = agent.attendre_mot_activation(seuil)''',
        '''            reinitialiser()
            reste = agent.attendre_mot_activation(seuil)
            miroir_vision.reveiller(lambda n: maj(nom=n))'''
    ),
    (
        '''if __name__ == "__main__":
    threading.Thread(target=boucle_voix, daemon=True).start()''',
        '''if __name__ == "__main__":
    print("Chargement de la chaine vision...")
    try:
        connus = miroir_vision.demarrer()
        print(f"Visages connus : {', '.join(connus) or 'aucun'}")
    except Exception as e:
        print(f"[vision] indisponible : {type(e).__name__} : {e}")
    threading.Thread(target=boucle_voix, daemon=True).start()'''
    ),
]

REMPLACEMENTS_ASSISTANT = [
    (
        '''def mesurer_pouls() -> str:
    """Mesure le pouls de l'utilisateur avec la caméra du miroir."""
    # TODO : brancher la chaîne rPPG (Sacha). Valeur factice pour l'instant.
    return "Votre pouls est de 72 battements par minute."''',
        '''def mesurer_pouls() -> str:
    """Mesure le pouls de l'utilisateur avec la caméra du miroir."""
    # Le texte final est produit par la mesure elle-meme (interface.py).
    # Aucune valeur de sante ne doit sortir du modele de langage.
    return "Je prends votre pouls, restez immobile."'''
    ),
]


def applique(chemin, remplacements):
    source = open(chemin, encoding="utf-8").read()
    manquants = [a for a, _ in remplacements if a not in source]
    if manquants:
        print(f"\n--- {chemin} : {len(manquants)} bloc(s) introuvable(s) ---")
        for a in manquants:
            print("  >>> " + a.splitlines()[0][:90])
        return False
    shutil.copy(chemin, chemin + ".avant")
    for ancien, nouveau in remplacements:
        source = source.replace(ancien, nouveau, 1)
    compile(source, chemin, "exec")
    open(chemin, "w", encoding="utf-8").write(source)
    print(f"{chemin} : {len(remplacements)} modifications, "
          f"sauvegarde dans {chemin}.avant")
    return True


def main():
    ok = applique("interface.py", REMPLACEMENTS_INTERFACE)
    ok = applique("assistant.py", REMPLACEMENTS_ASSISTANT) and ok
    if not ok:
        sys.exit("\nRien n'a ete modifie pour les fichiers en echec.")
    print("\nLance maintenant : python3 interface.py")


if __name__ == "__main__":
    main()
