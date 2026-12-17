"""Record our own examples of each sign with the device's camera.

Stop hearme_runtime.py first (both need the camera and the Mega).
    python3 collect_poses.py                       # every sign, 20 s each
    python3 collect_poses.py --signs WATER TOILET --seconds 15
The screen says which sign to show. While recording, keep the sign but move
the hand a little: closer and further (50 cm - 1 m), left and right, tilted.
Run it again with another person or another light: examples are added, not
replaced. Then: python3 train_poses.py
"""
import argparse
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import serial

from mega_link import MEGA_GLOB, MegaWriter, find_one, wait_for
from signbridge.gestures import make_recognizer
from signbridge.pose_signs import CLASSES, features
from uart_camera import UartCamera

ROOT = Path(__file__).parent
DATA = ROOT / "data" / "poses.npz"

HOW = {
    "YES": "thumb up", "NO": "thumb down", "HELP": "open hand",
    "PAIN": "closed fist", "WATER": "index finger up", "TOILET": "V sign (two fingers)",
    "NONE": "NO sign: relaxed hand, wave, scratch, move around",
}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--signs", nargs="+", default=CLASSES, choices=CLASSES)
    parser.add_argument("--seconds", type=float, default=20.0)
    args = parser.parse_args()

    mp, recognizer = make_recognizer(ROOT / "models" / "gesture_recognizer.task")
    camera = UartCamera()
    port = serial.Serial(find_one(MEGA_GLOB), 1_000_000, timeout=0.1, write_timeout=3)
    try:
        wait_for(port, {"SYSTEM READY"}, 8)
    except TimeoutError:
        pass
    mega = MegaWriter(port)

    old = np.load(DATA) if DATA.exists() else None
    session = int(old["session"].max()) + 1 if old is not None else 0
    X, y = [], []
    last_ts = 0

    def frame_points():
        nonlocal last_ts
        try:
            frame = camera.read()
        except Exception as exc:
            print(f"\ncamera: {exc}", flush=True)
            time.sleep(0.2)
            return None
        rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
        last_ts = max(int(time.monotonic() * 1000), last_ts + 1)
        res = recognizer.recognize_for_video(
            mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), last_ts)
        if not res.hand_landmarks:
            return None
        return features(res.hand_landmarks[0], res.handedness[0][0].category_name)

    try:
        for sign in args.signs:
            mega.text(f"Next: {sign} = {HOW[sign]}. Get ready...")
            for n in (3, 2, 1):
                sys.stdout.write(f"\r{sign} ({HOW[sign]}) in {n}...   ")
                sys.stdout.flush()
                end = time.monotonic() + 1
                while time.monotonic() < end:
                    frame_points()           # keep the tracker warm
            mega.text(f"Recording {sign}: {HOW[sign]}. Move the hand a little.")
            got, seen, end = 0, 0, time.monotonic() + args.seconds
            while time.monotonic() < end:
                f = frame_points()
                seen += 1
                if f is not None:
                    X.append(f)
                    y.append(sign)
                    got += 1
                sys.stdout.write(f"\r{sign}: {got} examples ({seen} frames), "
                                 f"{end - time.monotonic():4.1f} s left   ")
                sys.stdout.flush()
            print(flush=True)
        mega.text("Recording finished. Thank you!")
    finally:
        camera.close()
        time.sleep(0.5)
        port.close()

    if not X:
        print("No hand was seen: nothing saved.")
        return
    X, y = np.array(X), np.array(y)
    s = np.full(len(y), session)
    if old is not None:
        X = np.concatenate([old["X"], X])
        y = np.concatenate([old["y"], y])
        s = np.concatenate([old["session"], s])
    DATA.parent.mkdir(exist_ok=True)
    np.savez(DATA, X=X, y=y, session=s)
    counts = {c: int((y == c).sum()) for c in CLASSES}
    print(f"Saved {len(y)} examples in {DATA} (session {session}): {counts}")
    print("Next: python3 train_poses.py")


if __name__ == "__main__":
    main()
