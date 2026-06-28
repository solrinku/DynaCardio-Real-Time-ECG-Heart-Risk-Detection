"""
download_data.py
----------------
Downloads the MIT-BIH Arrhythmia Database from PhysioNet.
Run once before starting the pipeline.

Usage:
    python scripts/download_data.py
"""

import os
import wfdb

# MIT-BIH records that exist (not all numbers between 100-234 are present)
MITBIH_RECORDS = [
    100, 101, 102, 103, 104, 105, 106, 107, 108, 109,
    111, 112, 113, 114, 115, 116, 117, 118, 119,
    121, 122, 123, 124,
    200, 201, 202, 203, 205, 207, 208, 209,
    210, 212, 213, 214, 215, 217,
    219, 220, 221, 222, 223, 228,
    230, 231, 232, 233, 234,
]

DATA_DIR = "./data/mitdb"


def download():
    os.makedirs(DATA_DIR, exist_ok=True)
    print(f"Downloading MIT-BIH Arrhythmia Database → {DATA_DIR}")
    print("This is ~100 MB and takes a minute or two.\n")

    wfdb.dl_database("mitdb", dl_dir=DATA_DIR)

    # Verify a few records loaded correctly
    for rec_id in [100, 200, 119]:
        rec = wfdb.rdrecord(f"{DATA_DIR}/{rec_id}")
        ann = wfdb.rdann(f"{DATA_DIR}/{rec_id}", "atr")
        print(f"  ✓ Record {rec_id}: {rec.sig_len} samples @ {rec.fs} Hz, "
              f"{len(ann.sample)} beat annotations")

    print(f"\nDownload complete. {len(MITBIH_RECORDS)} records available.")


if __name__ == "__main__":
    download()
