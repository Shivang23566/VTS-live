"""
Velocity Transcript - Step 6 (+ velocity features experiment)
Processes every video across our target words into fixed-length,
normalized landmark sequences WITH velocity features, and saves:
    data/processed/X.npy  -> shape (num_samples, 90, 252)
    data/processed/y.npy  -> shape (num_samples,) of string labels

Usage:
    python batch_preprocess.py
"""

import glob
import os
import numpy as np

from preprocess_single import (
    extract_raw_sequence,
    resample_sequence,
    add_velocity_features,
    SEQUENCE_LENGTH,
    FEATURES_PER_FRAME_WITH_VELOCITY,
)
from config import WORD_FOLDERS

OUTPUT_DIR = "data/processed"


def main():
    os.makedirs(OUTPUT_DIR, exist_ok=True)

    X = []
    y = []
    skipped = []

    for word, folder in WORD_FOLDERS.items():
        video_paths = sorted(glob.glob(os.path.join(folder, "*.MOV")))
        print(f"[{word}] Found {len(video_paths)} clips")

        for path in video_paths:
            try:
                raw_sequence = extract_raw_sequence(path)
                if len(raw_sequence) == 0:
                    skipped.append((path, "no frames read"))
                    continue

                fixed_sequence = resample_sequence(raw_sequence, target_length=SEQUENCE_LENGTH)
                final_sequence = add_velocity_features(fixed_sequence)

                if final_sequence.shape != (SEQUENCE_LENGTH, FEATURES_PER_FRAME_WITH_VELOCITY):
                    skipped.append((path, f"unexpected shape {final_sequence.shape}"))
                    continue

                X.append(final_sequence)
                y.append(word)

            except Exception as e:
                skipped.append((path, str(e)))

    X = np.array(X)
    y = np.array(y)

    np.save(os.path.join(OUTPUT_DIR, "X.npy"), X)
    np.save(os.path.join(OUTPUT_DIR, "y.npy"), y)

    print("\n---- Summary ----")
    print(f"Total samples saved: {len(y)}")
    for word in WORD_FOLDERS:
        count = int(np.sum(y == word))
        print(f"  {word}: {count} samples")

    print(f"\nX shape: {X.shape}")
    print(f"y shape: {y.shape}")
    print(f"Saved to: {OUTPUT_DIR}/X.npy and {OUTPUT_DIR}/y.npy")

    if skipped:
        print(f"\n{len(skipped)} clips were skipped:")
        for path, reason in skipped:
            print(f"  {path} -> {reason}")


if __name__ == "__main__":
    main()