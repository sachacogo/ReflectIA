# Reflect AI

Miroir connecté qui **mesure le pouls sans contact avec une simple webcam**, reconnaît la personne
devant lui et répond à la voix. Tout tourne **en local** sur une Jetson Orin Nano : aucune image et
aucune mesure ne quitte l'appareil.

## Mon rôle

**Responsable de la vision et de la mesure physiologique**, le cœur technique du projet :

- **Mesure du pouls par caméra (rPPG)** : extraction de la peau du visage, méthode POS, filtrage et
  analyse spectrale réécrits en NumPy, indicateur de qualité qui rejette les mesures douteuses.
- **Reconnaissance faciale** : identification en 0,44 s, enrôlement et suppression à la voix,
  historique des mesures par personne.
- **Validation** : **0,90 bpm d'écart moyen contre un oxymètre de pouls** (10 essais, 3 sujets).

**Compétences** : Python · traitement du signal (rPPG, FFT) · OpenCV · MediaPipe · reconnaissance
faciale (YuNet, SFace) · NVIDIA Jetson · Linux embarqué

Projet PPE technique 2026, ECE Paris, réalisé en binôme avec Walid Bensultana.

<!-- Photo ou GIF du miroir à ajouter ici, par exemple : ![Reflect AI](docs/miroir.jpg) -->

## Résultats mesurés sur la carte

| | |
|---|---|
| Écart moyen contre un oxymètre de pouls | **0,90 bpm** (10 essais, 3 sujets, 61 à 127 bpm) |
| Écart maximal | 3 bpm, soit la résolution de la méthode |
| Rapport signal sur bruit | 10,5 dB en médiane |
| Identification de la personne | 0,44 s |
| Latence de la réponse vocale | 1,63 s |
| Mémoire utilisée | 3,7 Go sur les 8 Go de la carte |

## Documentation

Le dossier technique complet remis pour la soutenance finale (décembre 2026) est dans [`docs/`](docs/) :

| Document | Contenu |
|---|---|
| [Rapport de soutenance finale](docs/rapport_soutenance_finale.pdf) | Synthèse du projet, résultats, validation contre oxymètre |
| [Architecture technique](docs/208_architecture_technique.pdf) | Chaînes vocale et de mesure, choix et évolutions |
| [Cahier de recette](docs/310_cahier_de_recette.pdf) | Tests réalisés et conformité aux exigences |
| [Indicateurs de performance](docs/311_indicateurs_de_performance.pdf) | Objectifs chiffrés et valeurs mesurées |
| [Qualité et intégration](docs/312_qualite_et_integration.pdf) | Découpage en modules, interfaces, tests d'intégration sur la cible |
| [Journal des risques](docs/207_journal_des_risques.pdf) | Risques techniques et parades |
| [Scénarios de démonstration](docs/314_scenarios_de_demonstration.pdf) | Déroulé de la démonstration |
| [Kit de transmission](docs/313_kit_de_transmission.pdf) | Reprendre le prototype dans son état actuel |

## Comment ça marche

La couleur de la peau varie d'environ deux millièmes au rythme du cœur. C'est invisible à l'œil,
mais une caméra le capte.

```
Caméra       640 × 480, réglages appliqués avant l'ouverture du flux
Face Mesh    468 points ; front et joues isolés (≈ 11 000 pixels de peau)
             moyennés en trois valeurs R, G, B à chaque image
POS          projection sur un plan orthogonal aux variations d'éclairage :
             le pouls reste, la lumière s'annule
Fourier      pic dans la bande 0,7–4 Hz sur une fenêtre de 20 s
             -> bpm + SNR ; sous 5 dB, la mesure est rejetée et rien n'est annoncé
```

En parallèle, **YuNet** localise le visage et **SFace** en tire une empreinte, comparée par distance
cosinus aux personnes enregistrées. Chaque mesure est rangée dans l'historique de la personne, et le
miroir la compare à **ses propres habitudes** au même moment de la journée, jamais à une norme
universelle.

Côté voix : **Whisper** transcrit, puis un modèle de langage local (**Qwen 2.5 3B** via Ollama)
choisit une action parmi **onze fonctions déclarées** (pouls, météo, trajets, visages…). Le modèle ne
peut rien exécuter d'autre et ne voit jamais les valeurs physiologiques. La réponse est prononcée par
**Piper**.

## Contenu du dépôt

| Fichier | Rôle |
|---|---|
| `interface.py` | Programme principal : orchestration, serveur local, état partagé |
| `interface.html` | Affichage plein écran, servi en local |
| `agent.py` | Micro, calibrage du seuil, transcription, mot d'activation |
| `assistant.py` | Modèle de langage, table de fonctions, météo, trajets |
| `voix.py` | Synthèse vocale Piper |
| `miroir_vision.py` | Pont vision : identité, mesure, enrôlement |
| `suivi_pouls.py` | Chaîne rPPG et historique, utilisable seule pour les réglages |
| `lieux.py` | Lieux enregistrés et temps de trajet |
| `fete.py`, `leds.py` | Animation sonore et anneau de LEDs |
| `installer_service.sh`, `lancer_kiosque.sh` | Installation en service systemd et affichage en kiosque |
| `outils/` | Scripts de diagnostic (micro, seuil, délai d'identification) |
| `tests/` | Test de résistance aux injections de commandes vocales |

## Installation (Jetson Orin Nano, JetPack 6)

```bash
sudo nvpmodel -m 0 && sudo jetson_clocks      # pleine puissance

git clone https://github.com/sachacogo/ReflectIA.git ~/reflect   # le code attend ce dossier
cd ~/reflect

python3 -m venv ~/reflect-env && source ~/reflect-env/bin/activate
pip install -r requirements.txt

curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b

# Modèle Face Mesh (YuNet et SFace se téléchargent seuls au premier lancement)
wget https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task

# Voix française Piper (CC BY 4.0)
mkdir -p modeles_voix && cd modeles_voix
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium
wget $BASE/fr_FR-siwis-medium.onnx $BASE/fr_FR-siwis-medium.onnx.json
cd ..

bash installer_service.sh http://localhost:8000   # démarre avec la session
```

Puis, devant le miroir : « miroir » pour le réveiller, « prends mon pouls », « enregistre le visage de… »,
« quel temps fait-il ».

Matériel : Jetson Orin Nano 8 Go, Logitech Brio 100, SSD NVMe, écran 7 pouces derrière un film sans
tain. La caméra doit avoir un **filtre infrarouge** : une variante « NoIR » rend la mesure inopérante.

## Confidentialité

Les images, les empreintes de visage, l'audio et les mesures restent sur la carte. Le miroir
fonctionne entièrement hors ligne ; deux fonctions optionnelles utilisent le réseau :

- **météo** : envoie un nom de ville à Open-Meteo ;
- **temps de trajet** : envoie les adresses enregistrées à la Base Adresse Nationale et à OSRM
  (désactivable avec `TRAJET_REEL = False` dans `lieux.py`).

Supprimer un visage efface aussi l'historique associé, après confirmation vocale.

## Limites

Reflect AI **n'est pas un dispositif médical** et ne pose aucun diagnostic : c'est un indicateur de
tendance. La justesse est établie sur un sujet immobile et correctement éclairé ; la lumière tamisée
et le mouvement n'ont pas été évalués. L'analyse spectrale décrit mal les rythmes irréguliers, et la
résolution est de 3 bpm, fixée par la fenêtre de 20 s.

## Équipe

- **Sacha Cogo** : vision, mesure du pouls, reconnaissance faciale
- **Walid Bensultana** : assistant vocal

## Références

- W. Wang et al., *Algorithmic Principles of Remote-PPG*, IEEE TBME 64(7), 2017
- W. Wu, H. Peng, S. Yu, *YuNet: A Tiny Millisecond-level Face Detector*, Machine Intelligence Research 20(5), 2023
- Y. Zhong et al., *SFace: Sigmoid-Constrained Hypersphere Loss*, IEEE TIP 30, 2021
- Y. Kartynnik et al., *Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs*, CVPR Workshop, 2019
- Qwen Team, *Qwen2.5 Technical Report*, arXiv:2412.15115, 2024
