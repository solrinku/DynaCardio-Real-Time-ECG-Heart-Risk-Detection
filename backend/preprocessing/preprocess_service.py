"""
preprocess_service.py — no RabbitMQ version
Polls the Python queue server for raw ECG windows,
extracts features, pushes to features queue.
"""

import json
import os
import time
import urllib.request
from pathlib import Path

import neurokit2 as nk
import numpy as np
from dotenv import load_dotenv
from loguru import logger
from scipy.signal import butter, sosfiltfilt

load_dotenv(Path(__file__).parent.parent / ".env")

QUEUE_HOST = "http://localhost:5672"
POLL_INTERVAL = 0.2  # seconds between polls when queue is empty


def consume(queue: str):
    req = urllib.request.Request(f"{QUEUE_HOST}/consume/{queue}", method="GET")
    try:
        resp = urllib.request.urlopen(req, timeout=5)
        if resp.status == 204:
            return None
        return json.loads(resp.read())
    except Exception:
        return None


def publish(queue: str, data: dict):
    body = json.dumps(data).encode()
    req  = urllib.request.Request(
        f"{QUEUE_HOST}/publish/{queue}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=5)


# ── Signal processing ──────────────────────────────────────────────────────

def bandpass(signal, fs, low=0.5, high=40.0):
    nyq = fs / 2.0
    sos = butter(4, [low/nyq, high/nyq], btype="band", output="sos")
    return sosfiltfilt(sos, signal)


def detect_r_peaks(signal, fs):
    _, info = nk.ecg_peaks(signal, sampling_rate=fs, method="pantompkins1985")
    return np.array(info["ECG_R_Peaks"])


def rr_intervals(r_peaks, fs):
    if len(r_peaks) < 2:
        return np.array([])
    return np.diff(r_peaks) / fs * 1000.0


def hrv_time(rr):
    if len(rr) < 3:
        return dict(mean_rr=0.0, sdnn=0.0, rmssd=0.0, pnn50=0.0, cv_rr=0.0)
    mean_rr = float(np.mean(rr))
    sdnn    = float(np.std(rr, ddof=1))
    diff    = np.diff(rr)
    rmssd   = float(np.sqrt(np.mean(diff**2)))
    pnn50   = float(np.mean(np.abs(diff) > 50) * 100)
    cv_rr   = sdnn / mean_rr if mean_rr > 0 else 0.0
    return dict(mean_rr=round(mean_rr,2), sdnn=round(sdnn,2),
                rmssd=round(rmssd,2), pnn50=round(pnn50,2), cv_rr=round(cv_rr,4))


def hrv_freq(rr):
    if len(rr) < 8:
        return dict(lf_power=0.0, hf_power=0.0, lf_hf_ratio=1.0)
    try:
        out = nk.hrv_frequency(rr, sampling_rate=4, show=False)
        lf  = float(out.get("HRV_LF",  [0.0])[0])
        hf  = float(out.get("HRV_HF",  [0.0])[0])
        return dict(lf_power=round(lf,4), hf_power=round(hf,4),
                    lf_hf_ratio=round(lf/hf, 3) if hf > 0 else 1.0)
    except Exception:
        return dict(lf_power=0.0, hf_power=0.0, lf_hf_ratio=1.0)


def qrs_morph(signal, r_peaks, fs):
    if len(r_peaks) == 0:
        return dict(mean_r_amp=0.0, mean_qrs_width_ms=0.0)
    hw = int(0.08 * fs)
    amps, widths = [], []
    for rp in r_peaks:
        seg = signal[max(0,rp-hw):min(len(signal),rp+hw)]
        if not len(seg): continue
        pk = float(np.max(np.abs(seg)))
        amps.append(pk)
        above = np.where(np.abs(seg) > 0.2*pk)[0]
        if len(above) >= 2:
            widths.append((above[-1]-above[0]) / fs * 1000)
    return dict(mean_r_amp=round(float(np.mean(amps)) if amps else 0.0, 4),
                mean_qrs_width_ms=round(float(np.mean(widths)) if widths else 0.0, 2))


def extract(window: dict):
    fs     = window["fs"]
    signal = np.array(window["lead_ii"], dtype=np.float64)
    if len(signal) < fs * 2:
        return None

    filtered = bandpass(signal, fs)
    try:
        r_peaks = detect_r_peaks(filtered, fs)
    except Exception:
        r_peaks = np.array([])

    rr  = rr_intervals(r_peaks, fs)
    td  = hrv_time(rr)
    fd  = hrv_freq(rr)
    qrs = qrs_morph(filtered, r_peaks, fs)
    mean_hr = round(60_000 / td["mean_rr"], 1) if td["mean_rr"] > 0 else 0.0

    return {
        "record_id":        window["record_id"],
        "window_idx":       window["window_idx"],
        "timestamp_sec":    window["timestamp_sec"],
        "wall_time":        window["wall_time"],
        "n_beats":          window["n_beats"],
        "n_abnormal":       window["n_abnormal"],
        "pct_abnormal":     window["pct_abnormal"],
        "detected_r_peaks": len(r_peaks),
        "mean_hr_bpm":      mean_hr,
        **td, **fd, **qrs,
    }


# ── Main loop ──────────────────────────────────────────────────────────────

def run():
    logger.info("Preprocessing service started — polling ecg.raw queue…")
    while True:
        window = consume("ecg.raw")
        if window is None:
            time.sleep(POLL_INTERVAL)
            continue
        try:
            features = extract(window)
            if features:
                publish("ecg.features", features)
                logger.info(f"[{features['record_id']}] win {features['window_idx']:>4d} | "
                            f"HR={features['mean_hr_bpm']:.0f} | "
                            f"RMSSD={features['rmssd']:.1f}ms | "
                            f"LF/HF={features['lf_hf_ratio']:.2f}")
        except Exception as e:
            logger.error(f"Feature extraction failed: {e}")


if __name__ == "__main__":
    run()
