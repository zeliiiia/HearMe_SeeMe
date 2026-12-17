"""Collect YES/NO/HELP/NONE training examples on the assembled device.

Do not run hearme_runtime.py at the same time. Watch the Mega screen: it shows
which gesture to demonstrate and the sample count. Lower hands between examples.
"""
import argparse
import glob
import threading
import time
from dataclasses import replace
from pathlib import Path

import numpy as np
import serial

from mega_link import MEGA_GLOB, wait_for
from signbridge.config import Settings
from signbridge.signs import SignCapturer
from signbridge.vision import HandTracker
from uart_camera import UartCamera

ROOT = Path(__file__).parent


def show(port, message):
    port.write(("TEXT:" + message + "\n").encode("ascii"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--keys", nargs="+", default=["YES", "NO", "HELP", "NONE"])
    parser.add_argument("--fast", action="store_true",
                        help="shorter pauses between examples (0.5 s instead of 1.5 + 3 s)")
    args = parser.parse_args()
    mega = glob.glob(MEGA_GLOB)
    if len(mega) != 1:
        raise RuntimeError(f"Expected one Mega: {mega}")
    settings = Settings()
    if args.fast:
        settings = replace(settings, sign_cooldown_s=0.5, sign_release_wait_s=1.0)
    tracker = HandTracker(ROOT / "models" / "hand_landmarker.task")
    camera = UartCamera()
    try:
        with serial.Serial(mega[0], 1_000_000, timeout=0.1, write_timeout=3) as port:
            wait_for(port, {"SYSTEM READY"}, 15)
            cap = SignCapturer(camera, tracker, threading.Event(), settings)
            for key in args.keys:
                out = ROOT / "data" / "signs" / key
                out.mkdir(parents=True, exist_ok=True)
                for index in range(args.samples):
                    show(port, f"{key} {index + 1}/{args.samples}")
                    print(f"Show {key} {index + 1}/{args.samples}; lower hands after signing", flush=True)
                    if index == 0:
                        time.sleep(2 if args.fast else 5)
                    sequence = cap.next_window()
                    if sequence is None:
                        raise RuntimeError("Capture stopped")
                    np.save(out / f"{int(time.time() * 1000)}.npy", sequence)
                show(port, f"{key} done")
                time.sleep(4)
            show(port, "Training data saved")
    finally:
        camera.close()


if __name__ == "__main__":
    main()
