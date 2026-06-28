# DynaCardio — Real-Time ECG Heart Risk Detection

A end-to-end time-series ML pipeline that ingests ECG signals, extracts cardiac features, classifies arrhythmia risk in real time, and streams results to a live monitoring dashboard.

Built without any wearable hardware — uses the PhysioNet MIT-BIH Arrhythmia Database replayed as a live stream.

![Risk Monitor](https://img.shields.io/badge/status-live-00e676?style=flat-square)
![Python](https://img.shields.io/badge/python-3.11+-blue?style=flat-square)
![XGBoost](https://img.shields.io/badge/model-XGBoost-orange?style=flat-square)

---

## Architecture

```
MIT-BIH Dataset (PhysioNet)
        │
        ▼
 Replay Service          ← streams one 5s window/sec to queue
        │
        ▼
 Python Queue Server     ← lightweight HTTP queue (no RabbitMQ needed)
        │
        ▼
 Preprocessing Service   ← bandpass filter → R-peaks → HRV features
        │
        ▼
 Inference Service       ← XGBoost classifier → risk tier (low/med/high)
        │
        ▼
 FastAPI + WebSocket     ← streams results to browser in real time
        │
        ▼
 Live Dashboard          ← scrolling ECG trace + metrics + alert system
```

---

## Features

- **Live scrolling ECG trace** — phosphor-green oscilloscope display with grid overlay
- **Real-time HRV metrics** — RMSSD, SDNN, pNN50, LF/HF ratio updated every 5 seconds
- **XGBoost risk classifier** — trained on 16,245 windows from 45 MIT-BIH records
- **Alert system** — banner + anomaly flash when arrhythmia pattern detected
- **Window history** — scrollable log of every inference result with timestamps
- **Patient profiles** — switch between MIT-BIH records mid-session

---

## Signal Processing Pipeline

Each 5-second ECG window goes through:

1. **Bandpass filter** (0.5–40 Hz) — removes baseline wander and high-frequency noise
2. **R-peak detection** — Pan-Tompkins algorithm via neurokit2
3. **RR interval extraction** — inter-beat timing in milliseconds
4. **HRV time-domain features** — RMSSD, SDNN, pNN50, mean RR, CV
5. **HRV frequency-domain features** — LF power, HF power, LF/HF ratio
6. **QRS morphology** — mean R amplitude, mean QRS width

---

## ML Model

- **Algorithm:** XGBoost classifier
- **Training data:** 16,245 windows from 45 MIT-BIH records
- **Features:** 15 HRV + morphology features per window
- **Labels:** low / medium / high risk (derived from % abnormal beats per window)
- **Validation:** 5-fold stratified cross-validation

Beat class mapping from MIT-BIH annotations:
- Normal: N, L, R, e, j
- Abnormal: V (PVC), A (APB), F, S, E, Q
- Risk label: <5% abnormal = low, 5–20% = medium, >20% = high

---

## Dataset

**MIT-BIH Arrhythmia Database** (PhysioNet)
- 48 half-hour ECG recordings
- 2-lead, 360 Hz sampling rate
- Beat-by-beat arrhythmia annotations
- Free download, no credentialing required

Notable records for demo:
- Record 100 — normal sinus rhythm
- Record 208 — heavy PVC burden, frequent risk spikes
- Record 119 — atrial fibrillation episodes

---

## Setup (Windows)

### Prerequisites
- Python 3.11+
- Git

### Install

```bash
cd backend
setup.bat
```

### Download data (one time, ~70 MB)

```bash
venv\Scripts\activate
python scripts\download_data.py
```

Or download directly:
```
https://physionet.org/static/published-projects/mitdb/mit-bih-arrhythmia-database-1.0.0.zip
```
Extract into `backend\data\mitdb\`

### Train model (one time, ~10 min)

```bash
python scripts\train_model.py
```

### Run

```bash
start_all.bat
```

Opens 4 terminal windows automatically. Then open `index.html` in your browser.

### Verify

- Queue server: http://localhost:5672/status
- API health: http://localhost:8000/health
- Latest inference: http://localhost:8000/latest

---

## Project Structure

```
dynacardio/
├── index.html                      # Live dashboard UI
└── backend/
    ├── queue_server.py             # Lightweight HTTP message queue
    ├── start_all.bat               # One-click startup (Windows)
    ├── setup.bat                   # First-time setup
    ├── requirements.txt
    ├── data/
    │   └── mitdb/                  # MIT-BIH records (.dat .hea .atr)
    ├── models/
    │   └── risk_classifier.joblib  # Trained XGBoost model
    ├── replay/
    │   └── replay_service.py       # Streams MIT-BIH as live feed
    ├── preprocessing/
    │   └── preprocess_service.py   # Signal processing + feature extraction
    ├── api/
    │   └── server.py               # FastAPI + WebSocket inference server
    └── scripts/
        ├── download_data.py
        └── train_model.py
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Signal processing | scipy, neurokit2 (Pan-Tompkins) |
| ML model | XGBoost, scikit-learn |
| API server | FastAPI, uvicorn |
| Real-time transport | WebSocket |
| Message queue | Python HTTP queue (custom) |
| Data | PhysioNet MIT-BIH (wfdb) |
| Frontend | Vanilla JS, Canvas API |

---

## Interview Notes

> "I used PhysioNet's MIT-BIH Arrhythmia Database and built a replay layer that streams it at real-time pace — one 5-second window per second — so the inference and alerting pipeline works identically to how it would against a real device feed. The signal processing chain mirrors what you'd run on actual wearable data: bandpass filtering, Pan-Tompkins R-peak detection, HRV feature extraction, then XGBoost classification. The whole thing is async and event-driven — the same pattern you'd use in production."
