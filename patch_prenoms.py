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
    """Enregistre le visage de la personne devant le miroir sous un prenom.

    Args:
        nom: prenom de la personne a enregistrer
    """
    return "Enregistrement du visage en cours."


def oublier_visage(nom: str) -> str:
    """Oublie le visage d'une personne deja enregistree.

    Args:
        nom: prenom de la personne a oublier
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
        '''    "supprimer_lieu": r"supprim|efface|oublie|retire|enl[èe]ve",
}''',
        '''    "supprimer_lieu": r"supprim|efface|oublie|retire|enl[èe]ve",
    "enregistrer_visage": r"visage|reconna|t[êe]te",
    "oublier_visage": r"visage|reconna|t[êe]te",
}'''
    ),
    (
        '''def _routage_secours(texte: str):
    """Filet de sécurité : renvoie (outil, arguments) d'après des mots-clés, ou None."""
    t = texte.lower()''',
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
    # Visages : testé avant les lieux, « enregistre » appartient aux deux familles
    if re.search(r"\\bvisages?\\b|\\breconna[iî]|\\bt[êe]te\\b", t):
        prenom = _prenom_final(texte)
        if re.search(r"oubli|supprim|efface|retire|enl[èe]ve", t):
            return ("oublier_visage", {"nom": prenom})
        if re.search(r"enregistr|retien|retenir|m[ée]moris|ajoute|apprend|"
                     r"nouveau|nouvelle|connais", t):
            return ("enregistrer_visage", {"nom": prenom})'''
    ),
]

INTERFACE = [
    (
        '''    elif res["action"] == "get_trajet" and res.get("donnees"):''',
        '''    elif res["action"] == "enregistrer_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        prenom = prenom[:1].upper() + prenom[1:] if prenom else ""
        if not prenom:
            res["texte"] = "Je n'ai pas compris le prenom."
        else:
            deja = miroir_vision.plus_proche(prenom)
            maj(etat="mesure", camera=True, secondes_restantes=0)
            ajouter("assistant", f"J'enregistre {prenom}. "
                                 "Regardez le miroir et bougez un peu la tete.")
            n = miroir_vision.enregistrer(deja or prenom)
            maj(camera=False)
            if n:
                res["texte"] = (f"{deja or prenom} est enregistre, "
                                f"{n} empreintes.")
            else:
                res["texte"] = "Je n'ai pas reussi a voir le visage."
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] enregistrement : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "oublier_visage":
        prenom = (res.get("arguments") or {}).get("nom", "").strip()
        efface = miroir_vision.oublier(prenom)
        if efface:
            res["texte"] = f"{efface} est oublie."
        else:
            res["texte"] = (f"Je ne connais personne qui ressemble a "
                            f"{prenom}." if prenom
                            else "Je n'ai pas compris le prenom.")
        maj(etat="reponse", reponse=res["texte"], nom=None)
        print(f"[visage] suppression : {res['texte']}")
        duree = DUREE_AFFICHAGE

    elif res["action"] == "get_trajet" and res.get("donnees"):'''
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
    shutil.copy(chemin, chemin + ".avant2")
    for ancien, nouveau in remplacements:
        source = source.replace(ancien, nouveau, 1)
    compile(source, chemin, "exec")
    open(chemin, "w", encoding="utf-8").write(source)
    print(f"{chemin} : {len(remplacements)} modifications")
    return True


def main():
    if "enregistrer_visage" in open("assistant.py", encoding="utf-8").read():
        sys.exit("Le patch est deja applique.")
    ok = applique("assistant.py", ASSISTANT)
    ok = applique("interface.py", INTERFACE) and ok
    if not ok:
        sys.exit("\nEchec : rien n'a ete modifie pour les fichiers en erreur.")
    print("\nDis : « miroir, enregistre le visage de Walid »")
    print("     « miroir, oublie le visage de Walid »")


if __name__ == "__main__":
    main()
