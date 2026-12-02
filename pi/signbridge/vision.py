"""Hand tracking (MediaPipe) and conversion of landmarks into a fixed-size feature vector.

Per frame we output 130 numbers: 2 hand slots (Left, Right) x
  [21 landmarks x (x,y,z) relative to the wrist and scaled by palm size] (63)
  + [wrist position in the image (x, y)] (2).
A missing hand is all zeros."""
import time
import urllib.request
from dataclasses import dataclass
from pathlib import Path

import numpy as np

FEATURE_DIM = 130
MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/hand_landmarker/"
             "hand_landmarker/float16/1/hand_landmarker.task")


@dataclass
class HandResult:
    features: np.ndarray      # (130,)
    points: list              # [(x, y)] normalized 0..1, for drawing previews


def features_from_hands(hands) -> "HandResult | None":
    """hands: list of (label 'Left'/'Right', array (21,3) of normalized landmarks)."""
    if not hands:
        return None
    feats = np.zeros(FEATURE_DIM, dtype=np.float32)
    used, points = set(), []
    for label, pts in hands[:2]:
        pts = np.asarray(pts, dtype=np.float32)
        slot = 0 if label == "Left" else 1
        if slot in used:                      # both labelled the same: use the other slot
            slot = 1 - slot
        used.add(slot)
        wrist = pts[0]
        scale = float(np.linalg.norm(pts[9] - pts[0])) + 1e-6     # wrist -> middle knuckle
        rel = (pts - wrist) / scale
        base = slot * 65
        feats[base:base + 63] = rel.reshape(-1)
        feats[base + 63:base + 65] = wrist[:2]
        points.extend((float(p[0]), float(p[1])) for p in pts)
    return HandResult(feats, points)


def ensure_model(path: Path) -> Path:
    path = Path(path)
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        print(f"Downloading the MediaPipe hand model (one time, ~8 MB) to {path} ...")
        urllib.request.urlretrieve(MODEL_URL, path)
    return path


class HandTracker:
    name = "hand tracker"

    def __init__(self, model_path="models/hand_landmarker.task"):
        import mediapipe as mp
        self._mp = mp
        model = ensure_model(Path(model_path))
        vision = mp.tasks.vision
        opts = vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(model_asset_path=str(model)),
            running_mode=vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.5,
            min_tracking_confidence=0.5)
        self._lm = vision.HandLandmarker.create_from_options(opts)
        self._last_ts = 0

    def process(self, frame_bgr) -> "HandResult | None":
        import cv2
        mp = self._mp
        rgb = cv2.cvtColor(cv2.flip(frame_bgr, 1), cv2.COLOR_BGR2RGB)   # selfie view
        img = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        ts = max(int(time.monotonic() * 1000), self._last_ts + 1)       # must increase
        self._last_ts = ts
        res = self._lm.detect_for_video(img, ts)
        if not res.hand_landmarks:
            return None
        hands = []
        for lms, handed in zip(res.hand_landmarks, res.handedness):
            pts = np.array([[p.x, p.y, p.z] for p in lms], dtype=np.float32)
            hands.append((handed[0].category_name, pts))
        return features_from_hands(hands)
