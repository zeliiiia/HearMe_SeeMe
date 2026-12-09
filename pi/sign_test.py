"""Quick live test of the recorded movement signs, shown on the Mega screen.

Trains an ExtraTrees model on data/signs at startup (a few seconds), then loops:
do a sign, lower hands -> the Mega shows the guess and its confidence.
Do not run hearme_runtime.py at the same time. Ctrl+C to stop.
"""
import glob
import sys
import threading
import time
from pathlib import Path

import numpy as np
import serial
from sklearn.ensemble import ExtraTreesClassifier

from mega_link import MEGA_GLOB, wait_for
from signbridge.config import Settings
from signbridge.signs import SignCapturer, vectorize
from signbridge.vision import HandTracker
from live_view import ReconnectingCamera

ROOT = Path(__file__).parent
MIN_CONFIDENCE = 0.60   # below this, or NONE: show nothing


def show(port, message):
    port.write(("TEXT:" + message + "\n").encode("ascii"))


class Status:
    """One live status line in the terminal, updated on every camera frame."""

    def __init__(self):
        self.t0 = time.monotonic()
        self.frames = 0
        self.recorded = 0
        self.last_phase = "waiting"

    def __call__(self, frame, res, phase):
        self.frames += 1
        if phase == "recording":
            self.recorded = self.recorded + 1 if self.last_phase == "recording" else 1
        self.last_phase = phase
        fps = self.frames / max(time.monotonic() - self.t0, 1e-6)
        hands = 0 if res is None else len(res.points) // 21
        state = {"waiting": "a espera de mao", "recording": "A GRAVAR GESTO"}.get(phase, phase)
        bar = "#" * self.recorded if phase == "recording" else ""
        sys.stdout.write(f"\r  {state:16s} | maos: {hands} | {fps:4.1f} img/s | {bar:20s}")
        sys.stdout.flush()


def train():
    seqs, labels = [], []
    for d in sorted((ROOT / "data" / "signs").iterdir()):
        for f in d.glob("*.npy"):
            seqs.append(np.load(f))
            labels.append(d.name)
    model = ExtraTreesClassifier(500, random_state=0, n_jobs=-1)
    model.fit(np.stack([vectorize(s) for s in seqs]), labels)
    print(f"Trained on {len(seqs)} examples", flush=True)
    return model


def main():
    model = train()
    tracker = HandTracker(ROOT / "models" / "hand_landmarker.task")
    camera = ReconnectingCamera()
    mega = glob.glob(MEGA_GLOB)[0]
    try:
        with serial.Serial(mega, 1_000_000, timeout=0.1, write_timeout=3) as port:
            try:
                wait_for(port, {"SYSTEM READY"}, 15)
            except TimeoutError:
                print("Mega sent no SYSTEM READY (already running?); continuing", flush=True)
            cap = SignCapturer(camera, tracker, threading.Event(), Settings(),
                               on_frame=Status())
            show(port, "Faz um gesto")
            print("Ready: do a sign, then lower your hands", flush=True)
            while True:
                seq = cap.next_window()
                if seq is None:
                    break
                proba = model.predict_proba(vectorize(seq)[None])[0]
                i = int(np.argmax(proba))
                label, conf = str(model.classes_[i]), float(proba[i])
                ranking = ", ".join(f"{c} {p:.0%}" for c, p in
                                    sorted(zip(model.classes_, proba), key=lambda x: -x[1]))
                shown = label != "NONE" and conf >= MIN_CONFIDENCE
                print(f"\n-> {label} {conf:.0%}   ({ranking})"
                      + ("   SHOWN" if shown else "   ignored"), flush=True)
                show(port, f"{label} {conf:.0%}" if shown else "? (nao reconhecido)")
    finally:
        camera.close()


if __name__ == "__main__":
    main()
