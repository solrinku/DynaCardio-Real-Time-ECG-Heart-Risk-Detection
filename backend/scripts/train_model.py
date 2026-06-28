import json
from pathlib import Path
from collections import Counter

import joblib
import numpy as np
import pandas as pd
import wfdb
from loguru import logger
from scipy.signal import butter, sosfiltfilt
from sklearn.metrics import classification_report
from sklearn.model_selection import StratifiedKFold, cross_val_score
from sklearn.preprocessing import LabelEncoder
from xgboost import XGBClassifier

BASE_DIR   = Path(__file__).parent.parent
MITBIH_DIR = BASE_DIR / "data" / "mitdb"
MODEL_DIR  = BASE_DIR / "models"
WINDOW_SEC = 5

MITBIH_RECORDS = [
    100,101,102,103,104,105,106,107,108,109,
    111,112,113,114,115,116,117,118,119,
    121,122,123,124,
    200,201,202,203,205,207,208,209,
    210,212,213,214,215,217,
    219,220,221,222,223,228,
    230,231,232,233,234,
]

BEAT_CLASS_MAP = {
    "N":"normal",  ".":"normal",  "L":"normal",  "R":"normal",
    "e":"normal",  "j":"normal",
    "V":"abnormal","F":"abnormal","f":"abnormal",
    "A":"abnormal","a":"abnormal","J":"abnormal",
    "S":"abnormal","E":"abnormal","Q":"abnormal",
    "/":"paced",   "!":"abnormal",
}

FEATURE_COLS = [
    "n_beats","n_abnormal","pct_abnormal","detected_r_peaks",
    "mean_hr_bpm","mean_rr","sdnn","rmssd","pnn50","cv_rr",
    "lf_power","hf_power","lf_hf_ratio",
    "mean_r_amp","mean_qrs_width_ms",
]


def bandpass(signal, fs):
    nyq = fs / 2.0
    sos = butter(4, [0.5/nyq, 40.0/nyq], btype="band", output="sos")
    return sosfiltfilt(sos, signal)


def detect_r_peaks(signal, fs):
    try:
        import neurokit2 as nk
        _, info = nk.ecg_peaks(signal, sampling_rate=fs, method="pantompkins1985")
        return np.array(info["ECG_R_Peaks"])
    except Exception:
        return np.array([])


def rr_intervals(r_peaks, fs):
    if len(r_peaks) < 2:
        return np.array([])
    return np.diff(r_peaks) / fs * 1000.0


def hrv_time(rr):
    if len(rr) < 3:
        return {"mean_rr":0.0,"sdnn":0.0,"rmssd":0.0,"pnn50":0.0,"cv_rr":0.0}
    mean_rr = float(np.mean(rr))
    sdnn    = float(np.std(rr, ddof=1))
    diff    = np.diff(rr)
    rmssd   = float(np.sqrt(np.mean(diff**2)))
    pnn50   = float(np.mean(np.abs(diff) > 50) * 100)
    cv_rr   = sdnn / mean_rr if mean_rr > 0 else 0.0
    return {"mean_rr":round(mean_rr,2),"sdnn":round(sdnn,2),
            "rmssd":round(rmssd,2),"pnn50":round(pnn50,2),"cv_rr":round(cv_rr,4)}


def hrv_freq(rr):
    if len(rr) < 8:
        return {"lf_power":0.0,"hf_power":0.0,"lf_hf_ratio":1.0}
    try:
        import neurokit2 as nk
        out = nk.hrv_frequency(rr, sampling_rate=4, show=False)
        lf  = float(out.get("HRV_LF", [0.0])[0])
        hf  = float(out.get("HRV_HF", [0.0])[0])
        ratio = round(lf/hf, 3) if hf > 0 else 1.0
        return {"lf_power":round(lf,4),"hf_power":round(hf,4),"lf_hf_ratio":ratio}
    except Exception:
        return {"lf_power":0.0,"hf_power":0.0,"lf_hf_ratio":1.0}


def qrs_morph(signal, r_peaks, fs):
    if len(r_peaks) == 0:
        return {"mean_r_amp":0.0,"mean_qrs_width_ms":0.0}
    hw = int(0.08 * fs)
    amps, widths = [], []
    for rp in r_peaks:
        seg = signal[max(0,rp-hw):min(len(signal),rp+hw)]
        if not len(seg):
            continue
        pk = float(np.max(np.abs(seg)))
        amps.append(pk)
        above = np.where(np.abs(seg) > 0.2*pk)[0]
        if len(above) >= 2:
            widths.append((above[-1]-above[0]) / fs * 1000)
    return {"mean_r_amp":round(float(np.mean(amps)) if amps else 0.0, 4),
            "mean_qrs_width_ms":round(float(np.mean(widths)) if widths else 0.0, 2)}


def extract_features(signal, fs, n_beats, n_abnormal):
    filtered = bandpass(signal, fs)
    r_peaks  = detect_r_peaks(filtered, fs)
    rr       = rr_intervals(r_peaks, fs)
    td       = hrv_time(rr)
    fd       = hrv_freq(rr)
    qrs      = qrs_morph(filtered, r_peaks, fs)
    pct_abn  = round(n_abnormal / n_beats * 100, 1) if n_beats > 0 else 0.0
    mean_hr  = round(60000.0 / td["mean_rr"], 1) if td["mean_rr"] > 0 else 0.0
    result   = {"n_beats":n_beats,"n_abnormal":n_abnormal,
                "pct_abnormal":pct_abn,"detected_r_peaks":len(r_peaks),
                "mean_hr_bpm":mean_hr}
    result.update(td)
    result.update(fd)
    result.update(qrs)
    return result


def pct_to_risk(pct):
    if pct < 5:
        return "low"
    if pct < 20:
        return "medium"
    return "high"


def build_dataset():
    rows = []
    for rec_id in MITBIH_RECORDS:
        hea = MITBIH_DIR / (str(rec_id) + ".hea")
        dat = MITBIH_DIR / (str(rec_id) + ".dat")
        if not hea.exists() or not dat.exists():
            logger.warning("Record {} incomplete, skipping".format(rec_id))
            continue
        try:
            record = wfdb.rdrecord(str(MITBIH_DIR / str(rec_id)))
            ann    = wfdb.rdann(str(MITBIH_DIR / str(rec_id)), "atr")
        except Exception as e:
            logger.error("Load failed {}: {}".format(rec_id, e))
            continue

        fs       = record.fs
        win_size = WINDOW_SEC * fs
        n_wins   = record.sig_len // win_size
        names    = [n.upper() for n in record.sig_name]
        ch       = names.index("MLII") if "MLII" in names else 0
        ann_map  = {s: sym for s, sym in zip(ann.sample, ann.symbol)
                    if sym in BEAT_CLASS_MAP}

        for i in range(n_wins):
            start  = i * win_size
            end    = start + win_size
            signal = record.p_signal[start:end, ch]
            beats  = [(s, sym) for s, sym in ann_map.items() if start <= s < end]
            n_b    = len(beats)
            n_abn  = sum(1 for _, sym in beats if BEAT_CLASS_MAP[sym] == "abnormal")
            try:
                feats = extract_features(signal, fs, n_b, n_abn)
            except Exception as e:
                logger.warning("Feature fail rec={} win={}: {}".format(rec_id, i, e))
                continue
            feats["record_id"]  = str(rec_id)
            feats["risk_label"] = pct_to_risk(feats["pct_abnormal"])
            rows.append(feats)

        logger.info("Record {}: {} windows".format(rec_id, n_wins))

    df = pd.DataFrame(rows)
    logger.info("Dataset: {} windows\n{}".format(len(df), df["risk_label"].value_counts()))
    return df


def train(df):
    X  = df[FEATURE_COLS].fillna(0).values
    le = LabelEncoder()
    y  = le.fit_transform(df["risk_label"])

    counts  = Counter(y.tolist())
    total   = len(y)
    weights = {cls: total / (len(counts) * cnt) for cls, cnt in counts.items()}
    sw      = np.array([weights[yi] for yi in y])

    model = XGBClassifier(
        n_estimators=300,
        max_depth=5,
        learning_rate=0.05,
        subsample=0.8,
        colsample_bytree=0.8,
        min_child_weight=3,
        eval_metric="mlogloss",
        random_state=42,
        n_jobs=-1,
    )

    cv     = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_score(model, X, y, cv=cv, scoring="f1_weighted")
    logger.info("5-fold CV F1: {:.3f} +/- {:.3f}".format(scores.mean(), scores.std()))

    model.fit(X, y, sample_weight=sw)
    report = classification_report(y, model.predict(X), target_names=le.classes_)
    logger.info("\n" + report)

    MODEL_DIR.mkdir(exist_ok=True)
    joblib.dump(model, MODEL_DIR / "risk_classifier.joblib")
    joblib.dump(le,    MODEL_DIR / "label_encoder.joblib")
    with open(MODEL_DIR / "feature_columns.json", "w") as f:
        json.dump(FEATURE_COLS, f, indent=2)
    with open(MODEL_DIR / "training_report.txt", "w") as f:
        f.write("CV F1: {:.3f} +/- {:.3f}\n\n{}".format(scores.mean(), scores.std(), report))

    logger.info("Model saved to {}".format(MODEL_DIR / "risk_classifier.joblib"))


if __name__ == "__main__":
    logger.info("Building dataset from MIT-BIH...")
    df = build_dataset()
    MODEL_DIR.mkdir(exist_ok=True)
    df.to_csv(MODEL_DIR / "features_dataset.csv", index=False)
    logger.info("Training XGBoost...")
    train(df)
    logger.info("Done! Run start_all.bat to launch the pipeline.")