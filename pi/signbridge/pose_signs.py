"""Our own sign classifier, trained on our hands, on top of MediaPipe's hand points.

MediaPipe finds the hand and its 21 points well; its built-in gesture names
did not fit our hands at 50 cm - 1 m. So the hand points are turned into a
small feature vector and a classifier trained on examples recorded with the
device's own camera (collect_poses.py, train_poses.py) picks the sign.
"""
from pathlib import Path

import numpy as np

CLASSES = ["YES", "NO", "HELP", "PAIN", "WATER", "TOILET", "NONE"]
TIPS = [4, 8, 12, 16, 20]          # thumb, index, middle, ring, little finger tips


CHAINS = [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [0, 9, 10, 11, 12],
          [0, 13, 14, 15, 16], [0, 17, 18, 19, 20]]   # wrist -> each finger tip


def normalised_points(landmarks, handedness: str) -> np.ndarray:
    """21 hand points, wrist at (0, 0, 0), scaled by the wrist -> middle-finger
    base length (so distance to the camera does not matter). A left hand is
    mirrored so both hands look the same. Orientation is kept on purpose:
    thumb up and thumb down differ only in it."""
    p = np.array([[l.x, l.y, l.z] for l in landmarks], dtype=np.float32)
    if handedness == "Left":
        p[:, 0] = -p[:, 0]
    return p


def features_from_points(p: np.ndarray) -> np.ndarray:
    """(21, 3) points -> feature vector: points, fingertip distances, how far
    each tip reaches, the bend of every finger joint and each finger's direction."""
    p = p - p[0]
    p = p / (float(np.linalg.norm(p[9])) or 1.0)
    tips = [np.linalg.norm(p[a] - p[b]) for i, a in enumerate(TIPS) for b in TIPS[i + 1:]]
    reach = [np.linalg.norm(p[t]) for t in TIPS]
    bends, dirs = [], []
    for c in CHAINS:
        for a, b, d in zip(c, c[1:], c[2:]):
            v1, v2 = p[a] - p[b], p[d] - p[b]
            bends.append(float(v1 @ v2) / (np.linalg.norm(v1) * np.linalg.norm(v2) + 1e-6))
        v = p[c[-1]] - p[c[1]]
        dirs.extend(v / (np.linalg.norm(v) + 1e-6))
    return np.concatenate([p.ravel(), tips, reach, bends, dirs]).astype(np.float32)


def features(landmarks, handedness: str) -> np.ndarray:
    return features_from_points(normalised_points(landmarks, handedness))


class PoseClassifier:
    def __init__(self, model, classes):
        self.model, self.classes = model, list(classes)

    @classmethod
    def load(cls, path: Path):
        import joblib
        data = joblib.load(path)
        model = data["model"]
        if hasattr(model, "n_jobs"):
            model.set_params(n_jobs=1)   # one frame at a time: threads only add delay
        return cls(model, data["classes"])

    @property
    def labels(self):
        return list(self.model.classes_)

    def proba(self, feats: np.ndarray) -> np.ndarray:
        """Probability of every sign, in the order of `labels`."""
        return self.model.predict_proba(feats.reshape(1, -1))[0]

    def predict(self, feats: np.ndarray):
        """-> (sign, probability)."""
        probs = self.model.predict_proba(feats.reshape(1, -1))[0]
        i = int(np.argmax(probs))
        return self.model.classes_[i], float(probs[i])
