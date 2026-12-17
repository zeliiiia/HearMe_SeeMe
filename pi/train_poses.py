"""Train our sign classifier from data/poses.npz (made by collect_poses.py).

The test is honest about time: for every recording of every sign, the first
70 % trains and the last 30 % tests, so near-identical neighbouring frames
are never on both sides.
"""
from pathlib import Path

import joblib
import numpy as np
from sklearn.ensemble import ExtraTreesClassifier
from sklearn.metrics import confusion_matrix

from signbridge.pose_signs import CLASSES, features_from_points

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "poses.npz"
MODEL = ROOT / "models" / "poses.joblib"


def make_model():
    # 400 trees (steady answers). Run on one core: ~27 ms per frame on the Pi,
    # half the time of spreading one frame over all cores.
    return ExtraTreesClassifier(n_estimators=400, class_weight="balanced",
                                min_samples_leaf=2, n_jobs=1, random_state=0)


def main():
    d = np.load(DATA)
    y, s = d["y"], d["session"]
    # The first 63 numbers of every saved example are its 21 hand points, so
    # the features can be recomputed when they change.
    X = np.array([features_from_points(x[:63].reshape(21, 3)) for x in d["X"]])
    present = [c for c in CLASSES if (y == c).any()]
    print("Examples:", {c: int((y == c).sum()) for c in present})

    train = np.zeros(len(y), bool)
    for sess in np.unique(s):
        for c in present:
            idx = np.where((s == sess) & (y == c))[0]
            train[idx[: int(len(idx) * 0.7)]] = True
    test = ~train

    model = make_model().fit(X[train], y[train])
    pred = model.predict(X[test])
    acc = float((pred == y[test]).mean())
    print(f"\nTest accuracy (last 30 % of each recording): {acc:.0%}\n")
    cm = confusion_matrix(y[test], pred, labels=present)
    print("true \\ guess " + " ".join(f"{c[:6]:>6s}" for c in present))
    for c, row in zip(present, cm):
        total = row.sum() or 1
        print(f"{c:12s} " + " ".join(f"{v:6d}" for v in row) + f"   {row[present.index(c)] / total:4.0%}")

    final = make_model().fit(X, y)
    MODEL.parent.mkdir(exist_ok=True)
    joblib.dump({"model": final, "classes": present}, MODEL)
    print(f"\nSaved {MODEL}. Restart hearme_runtime.py to use it.")


if __name__ == "__main__":
    main()
