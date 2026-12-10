"""Train the sign classifier from data/signs/<KEY>/*.npy  ->  models/signs.joblib"""
import argparse
from collections import Counter
from pathlib import Path

import numpy as np

from signbridge.signs import MIN_VISIBLE, SignClassifier, make_model, vectorize, visibility

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data/signs")
    ap.add_argument("--out", default="models/signs.joblib")
    args = ap.parse_args()

    seqs, labels, skipped = [], [], 0
    for d in sorted(Path(args.data).iterdir()):
        if d.is_dir():
            for f in d.glob("*.npy"):
                seq = np.load(f)
                if visibility(seq) < MIN_VISIBLE:   # hand mostly lost: bad example
                    skipped += 1
                    continue
                seqs.append(seq)
                labels.append(d.name)
    counts = Counter(labels)
    print("Examples per sign:", dict(counts), f"(skipped {skipped} with the hand mostly lost)")
    if len(counts) < 2:
        raise SystemExit("Need at least 2 different signs. Run collect_signs.py first.")
    if min(counts.values()) < 8:
        raise SystemExit("Need at least ~8 examples per sign (30 is better).")

    from sklearn.model_selection import StratifiedKFold, cross_val_predict
    from sklearn.metrics import classification_report

    X = np.stack([vectorize(s) for s in seqs])
    pipe = make_model()
    folds = StratifiedKFold(n_splits=min(5, min(counts.values())), shuffle=True, random_state=0)
    pred = cross_val_predict(pipe, X, labels, cv=folds)
    print("\nHonest accuracy estimate (each example tested by a model that never saw it):")
    print(classification_report(labels, pred, zero_division=0))

    SignClassifier.train(seqs, labels).save(args.out)
    print(f"Saved {args.out}")
