# Reflect AI

Miroir sans tain qui mesure la fréquence cardiaque **sans contact**, reconnaît la personne devant lui et
répond à la voix — le tout **sur la carte**, sans qu'aucune donnée personnelle ne quitte l'appareil.

Projet PPE Technique 2026 — ECE Paris — `#PPE27-P-3450`

---

## Ce que ça fait

Vingt secondes devant le miroir suffisent. Pas de bracelet, pas de capteur au doigt, rien à porter.

| | |
|---|---|
| Écart moyen contre oxymètre | **0,90 bpm** sur 10 essais, 3 sujets, 61–127 bpm |
| Écart maximal | 3 bpm — soit la résolution de la méthode |
| Identification | 0,44 s |
| Latence vocale | 1,63 s |
| Empreinte mémoire | 3,7 Go sur les 8 Go de la carte |
| Trafic réseau pendant une mesure | **aucun paquet émis par l'application** |

## Comment ça marche

La couleur de la peau varie d'environ deux millièmes au rythme du cœur. Trop peu pour l'œil, assez pour une caméra.

```
Face Mesh  ->  468 points, front et joues isolés
           ->  11 000 pixels de peau moyennés en trois nombres
POS        ->  projection des trois canaux sur un plan orthogonal aux
               variations d'éclairage : le pouls survit, la lumière s'annule
Fourier    ->  un pic unique dans la bande 0,70–4,00 Hz
           ->  bpm + rapport signal/bruit ; sous 5 dB, rien n'est annoncé
```

En parallèle, YuNet localise le visage et SFace en produit une empreinte de 128 nombres,
comparée par distance cosinus aux personnes enregistrées.

Un modèle de langage local (Qwen 2.5 3B) interprète les demandes vocales — mais **il ne voit
jamais la moindre valeur physiologique**. Il choisit une action parmi dix fonctions déclarées,
rien de plus.

## Contenu de ce dépôt

| Fichier | Rôle |
|---|---|
| `vision.py` | Point d'entrée de la chaîne vision |
| `face_detection` | Détection et reconnaissance du visage |
| `pouls` | Extraction du signal cardiaque |

> Ce dépôt ne contient que la chaîne vision. L'orchestration, l'assistant vocal, la synthèse
> et l'interface vivent sur la carte et n'y ont pas encore été portés.

## Matériel

Jetson Orin Nano 8 Go · Logitech Brio 100 · SSD NVMe · écran 7 pouces derrière un film sans tain

La caméra doit avoir un **filtre infrarouge**. Une variante « NoIR » contamine les trois canaux
et rend la mesure inopérante.

## Confidentialité

Aucune image, aucune empreinte de visage, aucune mesure ne sort de l'appareil. La seule requête
réseau du système entier est la météo, qui envoie un nom de ville. Le miroir fonctionne sans elle.

La suppression d'un visage efface également l'historique de mesures associé, et exige une
confirmation vocale explicite.

## Limites assumées

Reflect AI **n'est pas un dispositif médical** et ne pose aucun diagnostic. Il produit un
indicateur de tendance, comparé à l'habitude de la personne — jamais à une norme.

La justesse est établie sur sujet immobile et correctement éclairé. La dégradation hors de ces
conditions n'est pas bornée. L'analyse spectrale décrit mal les rythmes irréguliers.

## Équipe

Sacha Cogo · Walid Bensultana · Matteo Jouault · Valentin Mertens · Nathan Rullaud · Arthur Soupiron

## Références

- W. Wang et al., *Algorithmic Principles of Remote-PPG*, IEEE TBME 64(7), 2017
- W. Wu, H. Peng, S. Yu, *YuNet: A Tiny Millisecond-level Face Detector*, Machine Intelligence Research 20(5), 2023
- Y. Zhong et al., *SFace: Sigmoid-Constrained Hypersphere Loss*, IEEE TIP 30, 2021
- Y. Kartynnik et al., *Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs*, CVPR Workshop, 2019
- Qwen Team, *Qwen2.5 Technical Report*, arXiv:2412.15115, 2024
