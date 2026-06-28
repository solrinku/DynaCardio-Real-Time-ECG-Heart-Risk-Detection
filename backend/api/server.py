"""
server.py — no RabbitMQ version
FastAPI server: polls features queue, runs inference, streams to UI via WebSocket.

Usage:
    python -m api.server
"""

import asyncio
import json
import os
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path
from typing import Optional

import joblib
import numpy as np
import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from loguru import logger

load_dotenv(Path(__file__).parent.parent / ".env")

QUEUE_HOST   = "http://localhost:5672"
MODEL_PATH   = Path(os.getenv("MODEL_PATH", "./models/risk_classifier.joblib"))
LE_PATH      = Path("./models/label_encoder.joblib")
COLS_PATH    = Path("./models/feature_columns.json")
POLL_INTERVAL = 0.2
HISTORY_SIZE  = 500

RISK_COLORS = {"low": "#00e676", "medium": "#f5c842", "high": "#ff4f4f"}


def load_model():
    if not MODEL_PATH.exists():
        logger.warning("Model not found — using heuristic fallback. Run scripts/train_model.py first.")
        return None, None, None
    model = joblib.load(MODEL_PATH)
    le    = joblib.load(LE_PATH)
    with open(COLS_PATH) as f:
        cols = json.load(f)
    logger.info(f"Model loaded: classes={le.classes_}")
    return model, le, cols


model, label_encoder, FEATURE_COLS = load_model()


def predict(features: dict):
    if model is None:
        pct   = features.get("pct_abnormal", 0)
        score = min(0.97, pct / 30.0 + features.get("lf_hf_ratio", 1.0) / 10.0)
        tier  = "low" if score < 0.33 else "medium" if score < 0.66 else "high"
        return tier, round(score, 3)
    X      = np.array([[features.get(c, 0.0) for c in FEATURE_COLS]])
    pred   = model.predict(X)[0]
    proba  = model.predict_proba(X)[0]
    tier   = label_encoder.inverse_transform([pred])[0]
    weights = {"low": 0.1, "medium": 0.5, "high": 1.0}
    score  = float(sum(proba[i] * weights.get(c, 0.5)
                       for i, c in enumerate(label_encoder.classes_)))
    return tier, round(min(0.99, score), 3)


def consume_features():
    req = urllib.request.Request(f"{QUEUE_HOST}/consume/ecg.features", method="GET")
    try:
        resp = urllib.request.urlopen(req, timeout=5)
        return None if resp.status == 204 else json.loads(resp.read())
    except Exception:
        return None


# ── App ────────────────────────────────────────────────────────────────────

app = FastAPI(title="DynaCardio API")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

FRONTEND = Path(__file__).parent.parent.parent
if (FRONTEND / "index.html").exists():
    app.mount("/app", StaticFiles(directory=str(FRONTEND), html=True), name="frontend")

history:   deque              = deque(maxlen=HISTORY_SIZE)
clients:   set[WebSocket]     = set()
latest:    Optional[dict]     = None


@app.websocket("/ws")
async def ws_endpoint(ws: WebSocket):
    await ws.accept()
    clients.add(ws)
    logger.info(f"Client connected ({len(clients)} total)")
    for item in list(history)[-30:]:
        try:    await ws.send_text(json.dumps(item))
        except: break
    try:
        while True:
            await ws.receive_text()
    except WebSocketDisconnect:
        clients.discard(ws)
        logger.info(f"Client disconnected ({len(clients)} remaining)")


async def broadcast(msg: dict):
    dead = set()
    text = json.dumps(msg)
    for ws in clients:
        try:    await ws.send_text(text)
        except: dead.add(ws)
    clients.difference_update(dead)


@app.get("/health")
def health():
    return {"status": "ok", "model": model is not None,
            "history": len(history), "clients": len(clients)}

@app.get("/history")
def get_history(limit: int = 100):
    return {"windows": list(history)[-limit:]}

@app.get("/latest")
def get_latest():
    return latest or {"error": "no data yet"}


def consumer_thread(loop: asyncio.AbstractEventLoop):
    global latest
    logger.info("Consumer thread started — polling ecg.features…")
    while True:
        features = consume_features()
        if features is None:
            time.sleep(POLL_INTERVAL)
            continue
        try:
            tier, score = predict(features)
            result = {
                "type":          "window",
                "record_id":     features.get("record_id", "?"),
                "window_idx":    features.get("window_idx", 0),
                "timestamp_sec": features.get("timestamp_sec", 0),
                "wall_time":     features.get("wall_time", ""),
                "hr_bpm":        round(features.get("mean_hr_bpm", 0)),
                "rmssd":         round(features.get("rmssd", 0), 1),
                "sdnn":          round(features.get("sdnn", 0), 1),
                "pnn50":         round(features.get("pnn50", 0), 1),
                "lf_hf_ratio":   round(features.get("lf_hf_ratio", 1.0), 2),
                "pct_abnormal":  round(features.get("pct_abnormal", 0), 1),
                "risk_score":    score,
                "risk_tier":     tier,
                "risk_color":    RISK_COLORS[tier],
            }
            history.append(result)
            latest = result
            asyncio.run_coroutine_threadsafe(broadcast(result), loop)
            logger.info(f"[{result['record_id']}] win {result['window_idx']:>4d} | "
                        f"HR={result['hr_bpm']} | risk={tier.upper()} ({score:.2f})")
        except Exception as e:
            logger.error(f"Inference error: {e}")


@app.on_event("startup")
async def startup():
    loop = asyncio.get_event_loop()
    threading.Thread(target=consumer_thread, args=(loop,), daemon=True).start()
    logger.info("DynaCardio API server ready")


if __name__ == "__main__":
    uvicorn.run("api.server:app",
                host=os.getenv("API_HOST", "0.0.0.0"),
                port=int(os.getenv("API_PORT", 8000)),
                reload=False)
