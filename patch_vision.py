#!/usr/bin/env python3

import shutil
import sys

ASSISTANT = [
    (
        '''MODEL = "qwen2.5:3b"
KEEP_ALIVE = "30m"   # garde le modèle en mémoire : évite le chargement à chaque demande''',
        '''MODEL = "qwen2.5:3b"
KEEP_ALIVE = "30m"   # garde le modèle en mémoire : évite le chargement à chaque demande

# Qui la caméra reconnaît devant le miroir. Mis à jour par interface.py à chaque
# réveil. Le modèle le reçoit comme contexte : il peut dire le prénom, mais il
# n'a toujours aucun moyen de produire une valeur de santé.
PERSONNE = None


def qui_est_la(nom):
    """Déclare qui la reconnaissance faciale a identifié (None = inconnu)."""
    global PERSONNE
    PERSONNE = nom


def _contexte_personne() -> str:
    if PERSONNE:
        return (f"La caméra du miroir reconnaît {PERSONNE} devant elle. "
                f"Tu t'adresses donc à {PERSONNE} et tu peux l'appeler par son "
                f"prénom, sans en faire trop.")
    return ("La caméra ne reconnaît pas la personne devant le miroir. "
            "Ne l'appelle par aucun prénom et ne devine pas son identité.")'''
    ),
    (
        '''def mesurer_pouls() -> str:
    """Mesure le pouls de l'utilisateur avec la caméra du miroir."""
    # TODO : brancher la chaîne rPPG (Sacha). Valeur factice pour l'instant.
    return "Votre pouls est de 72 battements par minute."''',
        '''def mesurer_pouls() -> str:
    """Mesure le pouls de l'utilisateur avec la caméra du miroir."""
    # Le texte final est produit par la mesure elle-même (interface.py).
    # Aucune valeur de santé ne doit sortir du modèle de langage.
    return "Je prends votre pouls, restez immobile."'''
    ),
    (
        '''    debut = time.time()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": texte},
    ]''',
        '''    debut = time.time()
    messages = [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "system", "content": _contexte_personne()},
        {"role": "user", "content": texte},
    ]'''
    ),
]

INTERFACE = [
    (
        '''import voix         # la voix du miroir''',
        '''import voix         # la voix du miroir
import miroir_vision  # reconnaissance faciale et mesure du pouls (rPPG)'''
    ),
    (
        '''SIMULATION = True       # True : la mesure du pouls est simulée (20 s + valeur factice), et c'est écrit à l'écran''',
        '''SIMULATION = False      # la mesure vient de la caméra : POS, FFT, SNR'''
    ),
    (
        '''    "bpm": None,
    "camera": False,''',
        '''    "bpm": None,
    "snr": None,
    "nom": None,                # qui la caméra reconnaît (None = inconnu)
    "camera": False,'''
    ),
    (
        '''def reinitialiser():
    # La météo et le dernier pouls restent affichés dans leurs widgets entre deux questions.
    maj(etat="veille", transcription="", reponse="", message="", camera=False)''',
        '''def reinitialiser():
    # La météo et le dernier pouls restent affichés dans leurs widgets entre deux questions.
    miroir_vision.endormir()          # la caméra s'éteint au retour en veille
    assistant.qui_est_la(None)
    maj(etat="veille", transcription="", reponse="", message="",
        camera=False, nom=None)


def identifie(nom):
    """Appelé par la reconnaissance faciale quand elle a conclu."""
    assistant.qui_est_la(nom)
    maj(nom=nom)
    print(f"[visage] {nom or 'inconnu'}")'''
    ),
    (
        '''# ---------- Mesure du pouls ----------
def faire_mesure(res: dict):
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
        '''# ---------- Mesure du pouls ----------
def faire_mesure(res: dict):
    """Chaîne rPPG réelle : caméra, POS, FFT, SNR, historique par personne.
    Le chiffre ne vient jamais du modèle de langage."""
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
        res["texte"] = r["texte"]            # le texte lu vient de la mesure
        maj(etat="bpm", bpm=r.get("bpm"), snr=r.get("snr"),
            reponse=r["texte"])
        duree = DUREE_AFFICHAGE'''
    ),
    (
        '''            reinitialiser()
            reste = agent.attendre_mot_activation(seuil)''',
        '''            reinitialiser()
            reste = agent.attendre_mot_activation(seuil)
            # La caméra s'allume et identifie pendant que l'utilisateur parle
            miroir_vision.reveiller(identifie)'''
    ),
    (
        '''if __name__ == "__main__":
    threading.Thread(target=boucle_voix, daemon=True).start()''',
        '''if __name__ == "__main__":
    print("Chargement de la chaîne vision...")
    try:
        connus = miroir_vision.demarrer()
        print(f"Visages connus : {', '.join(connus) or 'aucun'}")
    except Exception as e:
        print(f"[vision] indisponible : {type(e).__name__} : {e}")
    threading.Thread(target=boucle_voix, daemon=True).start()'''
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
    print(f"{chemin} : {len(remplacements)} modifications "
          f"(sauvegarde : {chemin}.avant)")
    return True


def main():
    if "miroir_vision" in open("interface.py", encoding="utf-8").read():
        sys.exit("Le patch est deja applique.")
    ok = applique("assistant.py", ASSISTANT)
    ok = applique("interface.py", INTERFACE) and ok
    if not ok:
        sys.exit("\nEchec : rien n'a ete modifie pour les fichiers en erreur.")
    print("""
Fait :
  - la mesure du pouls vient de la camera, plus du modele de langage
  - la reconnaissance faciale demarre des le mot d'activation
  - le modele sait qui est devant lui : il peut dire le prenom
  - la camera s'eteint au retour en veille
""")


if __name__ == "__main__":
    main()
