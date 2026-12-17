"""Live test of Google's pretrained MediaPipe Gesture Recognizer (no training).

Hold a hand shape for about a second; the most voted gesture is shown on the
Mega screen. Thumb up = YES, thumb down = NO, open palm = HELP.
Do not run hearme_runtime.py at the same time. Ctrl+C to stop.

Model (one time, ~8 MB):
    curl -Lo models/gesture_recognizer.task \
      https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
"""
import glob
import sys
import time
from collections import Counter, deque
from pathlib import Path

import cv2
import serial

from live_view import ReconnectingCamera
from mega_link import MEGA_GLOB, wait_for

ROOT = Path(__file__).parent
MODEL = ROOT / "models" / "gesture_recognizer.task"

# MediaPipe gesture name -> phrase key. Unlisted gestures are ignored.
GESTURES = {"Thumb_Up": "YES", "Thumb_Down": "NO", "Open_Palm": "HELP"}
WINDOW = 12          # last N frames (~0.7 s at 17 img/s)
VOTES_NEEDED = 9     # same gesture in at least this many of them
MIN_SCORE = 0.5      # per-frame score from the model
COOLDOWN_S = 2.0     # after a gesture is accepted


def show(port, message):
    port.write(("TEXT:" + message + "\n").encode("ascii"))


def make_recognizer():
    import mediapipe as mp
    vision = mp.tasks.vision
    opts = vision.GestureRecognizerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(MODEL)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1)
    return mp, vision.GestureRecognizer.create_from_options(opts)


def main():
    mp, recognizer = make_recognizer()
    camera = ReconnectingCamera()
    recent = deque(maxlen=WINDOW)
    cooldown_until = 0.0
    last_ts = 0
    frames, t0 = 0, time.monotonic()
    with serial.Serial(glob.glob(MEGA_GLOB)[0], 1_000_000, timeout=0.1, write_timeout=3) as port:
        try:
            wait_for(port, {"SYSTEM READY"}, 15)
        except TimeoutError:
            print("Mega sent no SYSTEM READY (already running?); continuing", flush=True)
        show(port, "Polegar cima=SIM baixo=NAO mao aberta=AJUDA")
        print("Ready: thumb up = YES, thumb down = NO, open palm = HELP", flush=True)
        while True:
            frame = camera.read()
            if frame is None:
                continue
            frames += 1
            rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
            ts = max(int(time.monotonic() * 1000), last_ts + 1)
            last_ts = ts
            res = recognizer.recognize_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)
            name, score = "-", 0.0
            if res.gestures:
                top = res.gestures[0][0]
                name, score = top.category_name, top.score
            key = GESTURES.get(name) if score >= MIN_SCORE else None
            recent.append(key)

            fps = frames / (time.monotonic() - t0)
            sys.stdout.write(f"\r  vejo: {name:12s} {score:4.0%} | {fps:4.1f} img/s   ")
            sys.stdout.flush()

            if time.monotonic() < cooldown_until:
                continue
            votes = Counter(k for k in recent if k)
            if votes:
                best, count = votes.most_common(1)[0]
                if count >= VOTES_NEEDED:
                    print(f"\n-> {best} ({count}/{WINDOW} frames)", flush=True)
                    show(port, f"You said: {best}")
                    recent.clear()
                    cooldown_until = time.monotonic() + COOLDOWN_S


if __name__ == "__main__":
    main()
