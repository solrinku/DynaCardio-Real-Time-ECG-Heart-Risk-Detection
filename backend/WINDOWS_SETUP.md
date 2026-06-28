# DynaCardio — Windows Setup Guide

## What you need to install (one time)

### 1. Python 3.11
Download from https://www.python.org/downloads/
During install → check "Add Python to PATH"

Verify:
```
python --version
```

### 2. RabbitMQ
RabbitMQ needs Erlang first, then RabbitMQ itself.

Step 1 — Install Erlang:
  https://www.erlang.org/downloads
  Download the Windows installer (OTP 26 or later), run it.

Step 2 — Install RabbitMQ:
  https://www.rabbitmq.com/install-windows.html
  Download the Windows installer, run it.
  RabbitMQ installs as a Windows Service and starts automatically.

Verify RabbitMQ is running — open in browser:
  http://localhost:15672
  Login: guest / guest
  (If that page doesn't load, see Troubleshooting below)

### 3. Git (if you don't have it)
https://git-scm.com/download/win

---

## Project setup

Open a Command Prompt (cmd) or PowerShell in your project folder:

```
cd C:\Users\YourName\dynacardio\backend
```

Create a virtual environment:
```
python -m venv venv
venv\Scripts\activate
```

You should see (venv) at the start of your prompt.

Install dependencies:
```
pip install -r requirements.txt
```

Copy the env file:
```
copy .env.example .env
```

Open .env in Notepad and check the paths look right (defaults should work).

---

## Download MIT-BIH data (one time)

```
python scripts\download_data.py
```

This downloads ~100 MB from PhysioNet into .\data\mitdb\
Takes about 1–2 minutes.

---

## Train the model (one time, after data download)

```
python scripts\train_model.py
```

Takes 5–10 minutes. Saves the model to .\models\risk_classifier.joblib

---

## Running the pipeline

You need 3 terminal windows, all with the venv activated.

Open Terminal 1 — API server:
```
cd C:\Users\YourName\dynacardio\backend
venv\Scripts\activate
python -m api.server
```
Leave this running. You should see: "Uvicorn running on http://0.0.0.0:8000"

Open Terminal 2 — Preprocessing service:
```
cd C:\Users\YourName\dynacardio\backend
venv\Scripts\activate
python -m preprocessing.preprocess_service
```
Leave this running. You should see: "Preprocessing service listening on 'ecg.raw'"

Open Terminal 3 — Replay service:
```
cd C:\Users\YourName\dynacardio\backend
venv\Scripts\activate
python -m replay.replay_service --record 100 --speed 1.0
```
This starts streaming ECG data. You'll see a log line every 5 seconds.

Then open the dashboard:
  frontend\index.html  — double-click to open in browser
  OR go to http://localhost:8000/app

---

## Stopping everything

In each terminal press Ctrl+C to stop the service.
To deactivate the venv: type `deactivate`

---

## Troubleshooting

RabbitMQ management page (http://localhost:15672) not loading:
  Open Start → search "RabbitMQ Command Prompt"
  Run: rabbitmq-plugins enable rabbitmq_management
  Then restart the service:
    net stop RabbitMQ
    net start RabbitMQ

"python is not recognized":
  Python is not on your PATH.
  Go to Windows Settings → Apps → Python → Modify → check "Add to PATH"
  Then restart your terminal.

"ModuleNotFoundError: No module named 'wfdb'":
  Make sure your venv is activated — you should see (venv) in your prompt.
  Run: pip install -r requirements.txt

"ConnectionRefusedError" from RabbitMQ in the Python services:
  RabbitMQ isn't running.
  Open Services (Win+R → services.msc) → find RabbitMQ → Start.

Data download fails / PhysioNet timeout:
  Try again — PhysioNet occasionally rate-limits.
  Or download manually from: https://physionet.org/content/mitdb/1.0.0/
  Extract into backend\data\mitdb\

---

## Folder structure after setup

dynacardio\
├── index.html                  ← open this in browser
└── backend\
    ├── .env
    ├── requirements.txt
    ├── data\
    │   └── mitdb\              ← MIT-BIH records downloaded here
    ├── models\
    │   └── risk_classifier.joblib
    ├── replay\
    │   └── replay_service.py
    ├── preprocessing\
    │   └── preprocess_service.py
    ├── api\
    │   └── server.py
    └── scripts\
        ├── download_data.py
        └── train_model.py
