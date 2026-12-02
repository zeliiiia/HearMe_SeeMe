"""Send the ESP32-S3 USB camera preview to the Mega's TFT over serial."""

import argparse
import glob
import sys
import time

import cv2
import numpy as np
import serial


WIDTH = 160
HEIGHT = 120
BLOCK_BYTES = 2048
CAMERA_GLOB = "/dev/v4l/by-id/usb-Espressif_ESP_UVC_Device_*-video-index0"
MEGA_GLOB = "/dev/serial/by-id/usb-Arduino*Mega*"


def find_one(pattern: str) -> str:
    matches = glob.glob(pattern)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one device matching {pattern}, found {matches}")
    return matches[0]


def read_line(port: serial.Serial, deadline: float) -> str:
    while time.monotonic() < deadline:
        raw = port.readline()
        if raw:
            line = raw.decode("utf-8", errors="replace").strip()
            if line:
                if line != "ACK":
                    print(f"Mega: {line}", flush=True)
                return line
    raise TimeoutError("No reply from Arduino Mega")


def wait_for(port: serial.Serial, accepted: set[str], seconds: float) -> str:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = read_line(port, deadline)
        if line in accepted:
            return line
        if line in {"FRAME_ERROR", "NO_CAM", "EVENT,EMERGENCY_START", "EVENT,CAMERA_STOP"}:
            raise RuntimeError(f"Mega interrupted frame transfer: {line}")
    raise TimeoutError(f"Mega did not send {accepted}")


def rgb565_bytes(frame: np.ndarray) -> bytes:
    small = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_AREA)
    blue = small[:, :, 0].astype(np.uint16)
    green = small[:, :, 1].astype(np.uint16)
    red = small[:, :, 2].astype(np.uint16)
    rgb565 = ((red >> 3) << 11) | ((green >> 2) << 5) | (blue >> 3)
    return rgb565.astype("<u2", copy=False).tobytes()


def test_pattern() -> np.ndarray:
    frame = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
    colors = [(0, 0, 255), (0, 255, 0), (255, 0, 0), (255, 255, 255)]
    for index, color in enumerate(colors):
        frame[:, index * 40:(index + 1) * 40] = color
    return frame


def send_frame(port: serial.Serial, payload: bytes) -> bool:
    port.write(b"FRAME\n")
    if wait_for(port, {"READY", "NO_CAM"}, 3) != "READY":
        raise RuntimeError("Mega is not in camera mode")
    for offset in range(0, len(payload), BLOCK_BYTES):
        port.write(payload[offset:offset + BLOCK_BYTES])
        response = wait_for(port, {"ACK", "STOP", "EVENT,CAMERA_STOP",
                                   "EVENT,EMERGENCY_START"}, 3)
        if response != "ACK":
            return False
    return True


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-pattern", action="store_true")
    parser.add_argument("--frames", type=int, default=0, help="0 means run continuously")
    parser.add_argument("--auto-start", action="store_true", help="start preview without the button")
    args = parser.parse_args()

    camera = None
    if not args.test_pattern:
        camera = cv2.VideoCapture(find_one(CAMERA_GLOB), cv2.CAP_V4L2)
        camera.set(cv2.CAP_PROP_FOURCC, cv2.VideoWriter_fourcc(*"MJPG"))
        camera.set(cv2.CAP_PROP_FRAME_WIDTH, 320)
        camera.set(cv2.CAP_PROP_FRAME_HEIGHT, 240)
        if not camera.isOpened():
            raise RuntimeError("ESP UVC camera could not be opened")

    try:
        with serial.Serial(find_one(MEGA_GLOB), 1000000, timeout=0.1,
                           write_timeout=3) as port:
            wait_for(port, {"SYSTEM READY"}, 15)
            active = args.auto_start
            if active:
                port.write(b"CAMERA_START\n")
                wait_for(port, {"EVENT,CAMERA_START"}, 3)
            else:
                print("Waiting for a short press of the Mega button", flush=True)
            count = 0
            while args.frames == 0 or count < args.frames:
                if not active:
                    line = read_line(port, time.monotonic() + 3600)
                    if line == "EVENT,CAMERA_START":
                        active = True
                    continue
                if args.test_pattern:
                    frame = test_pattern()
                else:
                    ok, frame = camera.read()
                    if not ok:
                        raise RuntimeError("ESP UVC camera stopped sending frames")
                start = time.monotonic()
                active = send_frame(port, rgb565_bytes(frame))
                count += 1
                print(f"Frame {count}: {time.monotonic() - start:.2f}s", flush=True)
                while port.in_waiting:
                    line = read_line(port, time.monotonic() + 1)
                    if line in {"EVENT,CAMERA_STOP", "EVENT,EMERGENCY_START"}:
                        active = False
    finally:
        if camera is not None:
            camera.release()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except Exception as exc:
        print(f"Preview failed: {exc}", file=sys.stderr)
        raise SystemExit(1)
