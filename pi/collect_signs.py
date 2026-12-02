"""Record training examples for each sign with your webcam.

  python collect_signs.py                 # YES, NO, HELP and idle, 30 examples each
  python collect_signs.py --keys YES NO   # only some
  python collect_signs.py --camera-index 1

A preview window shows what the camera sees (dots = detected hands).
For each example: bring your hands into view and sign; it records 1 second,
then waits for you to drop your hands. Press q in the window to quit.
Vary things a little between examples (distance, angle, speed, hand position)."""
import argparse
import threading
import time
from pathlib import Path

import cv2
import numpy as np

from signbridge.config import PhraseBook, Settings
from signbridge.hal.camera import OpenCvCamera
from signbridge.signs import IDLE_LABEL, SignCapturer
from signbridge.vision import HandTracker

HINTS = {   # common ASL descriptions - confirm the real signs with an ASL signer!
    "YES": "fist (S handshape) nodding up and down, like a head nodding",
    "NO": "index + middle finger snap shut onto the thumb",
    "HELP": "fist with thumb up resting on the flat other palm, both lift upward",
    "PAIN": "both index fingers pointing at each other, twisting/jabbing",
    "WATER": "W handshape (3 fingers up) tapping the chin",
    "BATHROOM": "T handshape (thumb between index and middle) shaking side to side",
    "THANKS": "flat hand, fingertips at the chin, moving forward and down",
    IDLE_LABEL: "NOT a sign: move your hands naturally, wave, scratch, adjust, rest them",
}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--keys", nargs="*", default=None)
    ap.add_argument("--samples", type=int, default=30)
    ap.add_argument("--camera-index", type=int, default=0)
    ap.add_argument("--data", default="data/signs")
    args = ap.parse_args()

    root = Path(__file__).parent
    phrases = PhraseBook(root / "config" / "phrases.json")
    keys = args.keys or ["YES", "NO", "HELP", IDLE_LABEL]
    cfg = Settings()

    cam = OpenCvCamera(args.camera_index)
    if not cam.check():
        raise SystemExit("Camera not available (check permissions / --camera-index).")
    tracker = HandTracker(root / "models" / "hand_landmarker.task")
    stop = threading.Event()
    status = {"text": ""}

    def preview(frame, res, phase):
        img = cv2.flip(frame, 1)
        h, w = img.shape[:2]
        if res:
            for x, y in res.points:
                cv2.circle(img, (int(x * w), int(y * h)), 3, (0, 255, 0), -1)
        color = (0, 0, 255) if phase == "recording" else (255, 255, 255)
        cv2.putText(img, status["text"], (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.putText(img, "RECORDING" if phase == "recording" else "show your hands",
                    (10, h - 15), cv2.FONT_HERSHEY_SIMPLEX, 0.8, color, 2)
        cv2.imshow("collect signs (q = quit)", img)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            stop.set()

    cap = SignCapturer(cam, tracker, stop, cfg, on_frame=preview)
    for key in keys:
        out = Path(args.data) / key
        out.mkdir(parents=True, exist_ok=True)
        have = len(list(out.glob("*.npy")))
        print(f"\n=== {key}: {HINTS.get(key, '')}")
        print(f"(already have {have} examples)")
        input("Press Enter, then bring your hands into view... ")
        for i in range(1, args.samples + 1):
            status["text"] = f"{key}  {i}/{args.samples}"
            seq = cap.next_window()
            if seq is None:
                raise SystemExit("Stopped.")
            np.save(out / f"{int(time.time() * 1000)}.npy", seq)
            print(f"  saved {i}/{args.samples}", end="\r")
        print()
    cam.close()
    cv2.destroyAllWindows()
    print("\nDone. Next: python train_signs.py")
