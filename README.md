# Reflect AI

[![Project Video](https://img.shields.io/badge/Watch%20the-Video-FF0000?style=for-the-badge&logo=youtube)](https://youtu.be/5dUVbJu4nWQ)

A smart mirror that **measures your heart rate without contact, using a plain webcam**, recognises
the person in front of it and answers by voice. Everything runs **locally** on a Jetson Orin Nano:
no image and no measurement ever leaves the device.

## My role

**Lead for computer vision and physiological measurement**, the technical core of the project:

- **Camera-based heart rate (rPPG)**: skin extraction on the face, POS method, filtering and
  spectral analysis rewritten in NumPy, quality indicator that rejects unreliable measurements.
- **Face recognition**: identification in 0.44 s, voice-controlled enrolment and deletion,
  per-person measurement history.
- **Validation**: **0.90 bpm mean error against a pulse oximeter** (10 trials, 3 subjects).

**Skills**: Python · signal processing (rPPG, FFT) · OpenCV · MediaPipe · face recognition
(YuNet, SFace) · NVIDIA Jetson · embedded Linux

PPE engineering project 2026, ECE Paris, built as a pair with Walid Bensultana.

<!-- Add a photo or GIF of the mirror here, for example: ![Reflect AI](docs/miroir.jpg) -->

## Results measured on the device

| | |
|---|---|
| Mean error against a pulse oximeter | **0.90 bpm** (10 trials, 3 subjects, 61 to 127 bpm) |
| Maximum error | 3 bpm, the resolution of the method |
| Signal-to-noise ratio | 10.5 dB median |
| Person identification | 0.44 s |
| Voice response latency | 1.63 s |
| Memory used | 3.7 GB out of the board's 8 GB |

## Documentation

The full technical file submitted for the final review (December 2026) is in [`docs/`](docs/)
(in French):

| Document | Content |
|---|---|
| [Final review report](docs/rapport_soutenance_finale.pdf) | Project summary, results, validation against an oximeter |
| [Technical architecture](docs/208_architecture_technique.pdf) | Voice and measurement pipelines, design choices and how they evolved |
| [Acceptance tests](docs/310_cahier_de_recette.pdf) | Tests carried out and compliance with the requirements |
| [Performance indicators](docs/311_indicateurs_de_performance.pdf) | Quantified targets and measured values |
| [Quality and integration](docs/312_qualite_et_integration.pdf) | Module breakdown, interfaces, integration tests on the target |
| [Risk log](docs/207_journal_des_risques.pdf) | Technical risks and mitigations |
| [Demo scenarios](docs/314_scenarios_de_demonstration.pdf) | How the demo runs |
| [Handover kit](docs/313_kit_de_transmission.pdf) | Taking over the prototype in its current state |

## How it works

Skin colour changes by about two thousandths with each heartbeat. The eye cannot see it, but a
camera can.

```
Camera       640 × 480, settings applied before the stream is opened
Face Mesh    468 landmarks; forehead and cheeks isolated (≈ 11,000 skin pixels)
             averaged into three R, G, B values on every frame
POS          projection onto a plane orthogonal to lighting changes:
             the pulse remains, the lighting cancels out
Fourier      peak in the 0.7–4 Hz band over a 20 s window
             -> bpm + SNR; below 5 dB the measurement is rejected and nothing is announced
```

In parallel, **YuNet** locates the face and **SFace** turns it into an embedding, compared by cosine
distance with the enrolled people. Each measurement is stored in that person's history, and the
mirror compares it with **their own usual values** at the same time of day, never with a universal
norm.

Voice: **Whisper** transcribes, then a local language model (**Qwen 2.5 3B** through Ollama) picks
an action among **eleven declared functions** (heart rate, weather, travel time, faces…). The model
cannot run anything else and never sees physiological values. The answer is spoken by **Piper**.

## Repository content

| File | Role |
|---|---|
| `interface.py` | Main program: orchestration, local server, shared state |
| `interface.html` | Full-screen display, served locally |
| `agent.py` | Microphone, threshold calibration, transcription, wake word |
| `assistant.py` | Language model, function table, weather, travel time |
| `voix.py` | Piper speech synthesis |
| `miroir_vision.py` | Vision bridge: identity, measurement, enrolment |
| `suivi_pouls.py` | rPPG pipeline and history, can run on its own for tuning |
| `lieux.py` | Saved places and travel time |
| `fete.py`, `leds.py` | Sound animation and LED ring |
| `installer_service.sh`, `lancer_kiosque.sh` | systemd service install and kiosk display |
| `outils/` | Diagnostic scripts (microphone, threshold, identification delay) |
| `tests/` | Robustness test against voice command injection |

## Installation (Jetson Orin Nano, JetPack 6)

```bash
sudo nvpmodel -m 0 && sudo jetson_clocks      # full power

git clone https://github.com/sachacogo/ReflectIA.git ~/reflect   # the code expects this folder
cd ~/reflect

python3 -m venv ~/reflect-env && source ~/reflect-env/bin/activate
pip install -r requirements.txt

curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:3b

# Face Mesh model (YuNet and SFace download themselves on first launch)
wget https://storage.googleapis.com/mediapipe-models/face_landmarker/face_landmarker/float16/1/face_landmarker.task

# French Piper voice (CC BY 4.0)
mkdir -p modeles_voix && cd modeles_voix
BASE=https://huggingface.co/rhasspy/piper-voices/resolve/main/fr/fr_FR/siwis/medium
wget $BASE/fr_FR-siwis-medium.onnx $BASE/fr_FR-siwis-medium.onnx.json
cd ..

bash installer_service.sh http://localhost:8000   # starts with the session
```

Then, in front of the mirror (the assistant speaks French): « miroir » to wake it up,
« prends mon pouls » (take my pulse), « enregistre le visage de… » (enrol the face of…),
« quel temps fait-il » (what's the weather).

Hardware: Jetson Orin Nano 8 GB, Logitech Brio 100, NVMe SSD, 7-inch screen behind a two-way mirror
film. The camera must have an **infrared filter**: a "NoIR" variant makes the measurement unusable.

## Privacy

Images, face embeddings, audio and measurements stay on the board. The mirror works fully offline;
two optional functions use the network:

- **weather**: sends a city name to Open-Meteo;
- **travel time**: sends the saved addresses to the French national address database (BAN) and to
  OSRM (can be turned off with `TRAJET_REEL = False` in `lieux.py`).

Deleting a face also deletes its history, after a spoken confirmation.

## Limitations

Reflect AI **is not a medical device** and makes no diagnosis: it is a trend indicator. Accuracy was
established on a still subject in good lighting; dim light and movement were not evaluated. Spectral
analysis handles irregular rhythms poorly, and the resolution is 3 bpm, set by the 20 s window.

## Team

- **Sacha Cogo**: computer vision, heart rate measurement, face recognition
- **Walid Bensultana**: voice assistant

## References

- W. Wang et al., *Algorithmic Principles of Remote-PPG*, IEEE TBME 64(7), 2017
- W. Wu, H. Peng, S. Yu, *YuNet: A Tiny Millisecond-level Face Detector*, Machine Intelligence Research 20(5), 2023
- Y. Zhong et al., *SFace: Sigmoid-Constrained Hypersphere Loss*, IEEE TIP 30, 2021
- Y. Kartynnik et al., *Real-time Facial Surface Geometry from Monocular Video on Mobile GPUs*, CVPR Workshop, 2019
- Qwen Team, *Qwen2.5 Technical Report*, arXiv:2412.15115, 2024

## License

MIT, see [`LICENSE`](LICENSE). Copyright (c) 2026 Sacha COGO, Walid Bensultana.
The downloaded models (YuNet, SFace, Face Mesh, Piper voice) keep their own licences.
