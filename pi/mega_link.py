"""Serial link to the Arduino Mega (screen, touch buttons, emergency alarm).

The Mega only exchanges text lines with the Pi: it sends EVENT,... lines and
receives commands such as TEXT:<message> and CAMERA_STOP.
"""
import glob
import time

import serial

MEGA_GLOB = "/dev/serial/by-id/usb-Arduino*Mega*"


def find_one(pattern: str) -> str:
    matches = glob.glob(pattern)
    if len(matches) != 1:
        raise RuntimeError(f"Expected one device matching {pattern}, found {matches}")
    return matches[0]


def wait_for(port: serial.Serial, accepted: set[str], seconds: float) -> str:
    """Read lines until one of `accepted` arrives; other lines are printed."""
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        line = port.readline().decode("utf-8", errors="replace").strip()
        if not line:
            continue
        if line in accepted:
            return line
        print(f"Mega: {line}", flush=True)
    raise TimeoutError(f"Mega did not send {accepted}")
