"""
replay_service.py — no RabbitMQ version
Reads MIT-BIH and pushes windows to the Python queue server.
"""

import argparse
import json
import os
import time
import urllib.request
from dataclasses import dataclass, asdict
from pathlib import Path

import numpy as np
import wfdb
from dotenv import load_dotenv
from loguru import logger

load_dotenv(Path(__file__).parent.parent / ".env")

QUEUE_HOST = "http://localhost:5672"
MITBIH_DIR = Path(os.getenv("MITBIH_DIR", "./data/mitdb"))
WINDOW_SEC = int(os.getenv("WINDOW_SEC", 5))

BEAT_CLASS_MAP = {
    "N": "normal", ".": "normal", "L": "normal", "R": "normal",
    "e": "normal", "j": "normal",
    "V": "abnormal", "F": "abnormal", "f": "abnormal",
    "A": "abnormal", "a": "abnormal", "J": "abnormal",
    "S": "abnormal", "E": "abnormal", "Q": "abnormal",
    "/": "paced",    "!": "abnormal",
}


def publish(queue: str, data: dict):
    body = json.dumps(data).encode()
    req  = urllib.request.Request(
        f"{QUEUE_HOST}/publish/{queue}",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    urllib.request.urlopen(req, timeout=5)


def replay(record_id: str, speed: float = 1.0, loop: bool = True):
    path   = str(MITBIH_DIR / record_id)
    record = wfdb.rdrecord(path)
    ann    = wfdb.rdann(path, "atr")
    fs     = record.fs

    names    = [n.upper() for n in record.sig_name]
    lead_idx = names.index("MLII") if "MLII" in names else 0

    win_size = WINDOW_SEC * fs
    n_wins   = record.sig_len // win_size
    interval = WINDOW_SEC / speed

    ann_map = {s: sym for s, sym in zip(ann.sample, ann.symbol) if sym in BEAT_CLASS_MAP}

    logger.info(f"Replaying record {record_id} at {speed}x speed — one window every {interval:.1f}s")

    iteration = 0
    while True:
        for i in range(n_wins):
            t0    = time.monotonic()
            start = i * win_size
            end   = start + win_size

            raw     = record.p_signal[start:end, lead_idx]
            sig_max = np.abs(raw).max()
            if sig_max > 0:
                raw = raw / sig_max

            beats      = [{"sample": int(s-start), "symbol": sym, "class": BEAT_CLASS_MAP[sym]}
                          for s, sym in ann_map.items() if start <= s < end]
            n_beats    = len(beats)
            n_abnormal = sum(1 for b in beats if b["class"] == "abnormal")
            pct_abn    = round(n_abnormal / n_beats * 100, 1) if n_beats > 0 else 0.0

            window = {
                "record_id":        record_id,
                "window_idx":       i + iteration * n_wins,
                "timestamp_sec":    round(start / fs, 3),
                "fs":               fs,
                "lead_ii":          raw.tolist(),
                "beat_annotations": beats,
                "n_beats":          n_beats,
                "n_abnormal":       n_abnormal,
                "pct_abnormal":     pct_abn,
                "wall_time":        time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }

            try:
                publish("ecg.raw", window)
                logger.info(f"[{record_id}] win {window['window_idx']:>4d} | "
                            f"t={window['timestamp_sec']:>7.1f}s | "
                            f"{n_beats} beats | {pct_abn:.0f}% abnormal")
            except Exception as e:
                logger.error(f"Publish failed: {e} — is queue_server.py running?")

            sleep_for = max(0.0, interval - (time.monotonic() - t0))
            time.sleep(sleep_for)

        if not loop:
            break
        iteration += 1
        logger.info(f"Record {record_id} looping — pass {iteration}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--record", default=os.getenv("REPLAY_RECORD", "100"))
    parser.add_argument("--speed",  type=float, default=float(os.getenv("REPLAY_SPEED", 1.0)))
    parser.add_argument("--no-loop", action="store_true")
    args = parser.parse_args()
    replay(str(args.record), args.speed, not args.no_loop)
