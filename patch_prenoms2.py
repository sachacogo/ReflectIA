#!/usr/bin/env python3

import shutil
import sys

ASSISTANT = [
    (
        '''    "supprimer, oublier ou effacer un lieu enregistré -> supprimer_lieu. "''',
        '''    "supprimer, oublier ou effacer un lieu enregistré -> supprimer_lieu ; "
    "enregistrer, apprendre ou retenir le VISAGE de quelqu'un -> enregistrer_visage ; "
    "oublier, supprimer ou effacer le VISAGE de quelqu'un -> oublier_visage. "'''
    ),
    (
        '''TOOLS = {
    "get_time": get_time,''',
        '''def enregistrer_visage(nom: str) -> str:
    """Enregistre le visage de la personne devant le miroir sous un prénom.

    Args:
        nom: prénom de la personne à enregistrer
    """
    return "Enregistrement du visage en cours."


def oublier_visage(nom: str) -> str:
    """Oublie le visage d'une personne déjà enregistrée.

    Args:
        nom: prénom de la personne à oublier
    """
    return "Suppression du visage en cours."


TOOLS = {
    "get_time": get_time,'''
    ),
    (
        '''    "supprimer_lieu": supprimer_lieu,
}''',
        '''    "supprimer_lieu": supprimer_lieu,
    "enregistrer_visage": enregistrer_visage,
    "oublier_visage": oublier_visage,
}'''
    ),
    (
        '''    "supprimer_lieu": r"supp?rim|efface|oublie|retire|enl[èe]ve",
}''',
        '''    "supprimer_lieu": r"supp?rim|efface|oublie|retire|enl[èe]ve",
    "enregistrer_visage": r"visage|reconna|t[êe]te",
    "oublier_visage": r"visage|reconna|t[êe]te",
}'''
    ),
    (
        '''def _routage_secours(texte: str):
    """Filet de sécurité : renvoie (outil, arguments) d'après des mots-clés, ou None."""
    t = texte.lower()
    # Lieux : on teste ces verbes en premier (une adresse peut contenir n'importe quel mot)''',
        '''def _prenom_final(texte: str) -> str:
    """Dernier mot de la phrase, ou celui qui suit « de » / « pour »."""
    m = re.search(r"(?:de|d['’]|pour)\\s+([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\\-']+)\\s*[.!?]*\\s*$",
                  texte)
    if not m:
        m = re.search(r"([A-Za-zÀ-ÿ][A-Za-zÀ-ÿ\\-']+)\\s*[.!?]*\\s*$", texte)
    return m.group(1) if m else ""


def _routage_secours(texte: str):
    """Filet de sécurité : renvoie (outil, arguments) d'après des mots-clés, ou None."""
    t = texte.lower()
    # Visages AVANT les lieux : « enregistre » appartient aux deux familles,
    # c'est le mot « visage » qui tranche.
    if re.search(r"\\bvisages?\\b|\\breconna[iî]|\\bt[êe]te\\b", t):
        prenom = _prenom_final(texte)
        if re.search(r"oubli|supp?rim|efface|retire|enl[èe]ve", t):
            return ("oublier_visage", {"nom": prenom})
        if re.search(r"enregistr|retien|retenir|m[ée]moris|ajoute|apprend|"
                     r"nouveau|nouvelle|connais", t):
            return ("enregistrer_visage", {"nom": prenom})
    # Lieux : on teste ces verbes en premier (une adresse peut contenir n'importe quel mot)'''
    ),
]

INTERFACE = [
    (
        '''# ---------- Boucle principale (voix) ----------
def traiter(user: str):''',
        '''# ---------- Confirmation vocale d'un prénom ----------
SEUIL_MICRO = None


def confirmer_prenom(prenom: str) -> bool:
    """Fait répéter le prénom compris. Vrai seulement sur un oui franc.
    Un silence, un « non » ou une réponse incomprise annulent."""
    question = f"J'ai compris {prenom}. C'est bien ça ?"
    ajouter("assistant", question)
    maj(etat="reponse", reponse=question)
    voix.parler(question, local_uniquement=True)     # un prénom ne sort pas du miroir
    agent.bip()
    maj(etat="ecoute")
    reponse, _, _ = agent.ecouter(seuil=SEUIL_MICRO)
    if not reponse:
        print("[confirmation] rien entendu, on annule")
        return False
    print(f"[confirmation] réponse : « {reponse} »")
    ajouter("user", reponse)
    t = reponse.lower()
    if re.search(assistant.NON, t):      # le refus est testé en premier
        return False
    return re.search(assistant.OUI, t) is not None


# ---------- Boucle principale (voix) ----------
def traiter(user: str):'''
    ),
    (
        '''    elif res["action"] == "get_trajet" and res.get("donnees"):''',
        '''    elif res["action"] == "enregistrer_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        prenom = prenom[:1].upper() + prenom[1:] if prenom else ""
        if not prenom:
            res["texte"] = "Je n'ai pas compris le prénom."
        elif not confirmer_prenom(prenom):
            res["texte"] = "D'accord, j'annule. Redites-moi le prénom."
        else:
            cible = miroir_vision.plus_proche(prenom) or prenom
            maj(etat="mesure", camera=True, secondes_restantes=0)
            ajouter("assistant", f"J'enregistre {cible}. "
                                 "Regardez le miroir et bougez un peu la tête.")
            voix.parler(f"J'enregistre {cible}. Bougez un peu la tête.",
                        local_uniquement=True)
            n = miroir_vision.enregistrer(cible)
            maj(camera=False)
            res["texte"] = (f"{cible} est enregistré, {n} empreintes." if n
                            else "Je n'ai pas réussi à voir le visage.")
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] enregistrement : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "oublier_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        cible = miroir_vision.plus_proche(prenom)
        if cible is None:
            res["texte"] = (f"Je ne connais personne qui ressemble à {prenom}."
                            if prenom else "Je n'ai pas compris le prénom.")
        elif not confirmer_prenom(cible):
            res["texte"] = "D'accord, je n'efface rien."
        else:
            efface = miroir_vision.oublier(cible)
            res["texte"] = (f"{efface} est oublié." if efface
                            else "Je n'ai pas réussi à effacer.")
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] suppression : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "get_trajet" and res.get("donnees"):'''
    ),
    (
        '''def boucle_voix():
    print("Calibrage du micro (reste silencieux un instant)...")
    seuil = agent.calibrer()''',
        '''def boucle_voix():
    global SEUIL_MICRO
    print("Calibrage du micro (reste silencieux un instant)...")
    seuil = agent.calibrer()
    SEUIL_MICRO = seuil'''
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
    shutil.copy(chemin, chemin + ".avant_prenoms")
    for ancien, nouveau in remplacements:
        source = source.replace(ancien, nouveau, 1)
    compile(source, chemin, "exec")
    open(chemin, "w", encoding="utf-8").write(source)
    print(f"{chemin} : {len(remplacements)} modifications")
    return True


def main():
    src = open("interface.py", encoding="utf-8").read()
    if "miroir_vision" not in src:
        sys.exit("Applique d'abord patch_vision.py.")
    if "enregistrer_visage" in open("assistant.py", encoding="utf-8").read():
        sys.exit("Le patch est deja applique.")
    ok = applique("assistant.py", ASSISTANT)
    ok = applique("interface.py", INTERFACE) and ok
    if not ok:
        sys.exit("\nEchec : rien n'a ete modifie pour les fichiers en erreur.")
    print("""
Dis maintenant :
  « miroir, enregistre le visage de Sacha »
      -> « J'ai compris Sacha. C'est bien ca ? »   [bip]
      -> « oui »  : il enregistre
      -> « non »  : il annule
  « miroir, oublie le visage de Walid »   (confirmation aussi)

Le mot « visage » est obligatoire : c'est lui qui distingue un visage
d'une adresse.
""")


if __name__ == "__main__":
    main()
