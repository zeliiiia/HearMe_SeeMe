"""Step-by-step check of the ESP32-S3 camera link and hand detection.

Run on the Pi (with hearme_runtime.py stopped):
    python3 camera_check.py              # auto: USB CDC, else /dev/ttyAMA0
    python3 camera_check.py --port /dev/ttyAMA0

Saves camera_check.jpg so you can see what the camera sees.
"""
import argparse
import time
from pathlib import Path

from uart_camera import UartCamera

ROOT = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port")
    parser.add_argument("--frames", type=int, default=30)
    args = parser.parse_args()

    camera = UartCamera(args.port)
    print(f"1) Port: {camera.path}")
    try:
        ok = camera.ping()
        print(f"2) PING -> {'PONG ok' if ok else 'NO REPLY'}")
        if not ok:
            print("   ESP not answering: check firmware flashed, cable/port, baud.")
            return

        jpeg = camera.read_jpeg()
        (ROOT / "camera_check.jpg").write_bytes(jpeg)
        print(f"3) Frame ok: {len(jpeg)} bytes -> camera_check.jpg")

        start, good = time.monotonic(), 0
        for _ in range(args.frames):
            try:
                camera.read()
                good += 1
            except RuntimeError as exc:
                print(f"   frame error: {exc}")
        elapsed = time.monotonic() - start
        print(f"4) {good}/{args.frames} frames, {good / elapsed:.1f} fps")

        model = ROOT / "models" / "hand_landmarker.task"
        if not model.exists():
            print("5) Skipped hand test: models/hand_landmarker.task missing")
            return
        from signbridge.vision import HandTracker
        tracker = HandTracker(model)
        print("5) Show a hand to the camera for 5 s...")
        seen, total, end = 0, 0, time.monotonic() + 5
        while time.monotonic() < end:
            total += 1
            if tracker.process(camera.read()) is not None:
                seen += 1
        print(f"   hand detected in {seen}/{total} frames")
    finally:
        camera.close()


if __name__ == "__main__":
    main()
