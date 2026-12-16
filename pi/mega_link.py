"""Serial link to the Arduino Mega (screen, touch buttons, emergency alarm).

The Mega only exchanges text lines with the Pi: it sends EVENT,... lines and
receives commands such as SAY:, LIVE:, STATUS:, TEXT: and CAMERA_STOP.
"""
import glob
import threading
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


def clean(text: str, limit: int) -> str:
    """One line of plain ASCII (the screen font has no accents), at most `limit`
    characters. Longer text keeps its END, cut at a word."""
    text = " ".join(str(text).replace("|", "/").split())
    text = text.encode("ascii", "replace").decode("ascii")
    if len(text) > limit:
        text = text[-limit:]
        if " " in text:
            text = text.split(" ", 1)[1]
    return text


class MegaWriter:
    """Sends lines to the Mega from any thread, one at a time.

    The Mega reads serial only between screen redraws and its input buffer is
    small, so lines are spaced by `gap` seconds. A newer LIVE or STATUS line
    replaces an older one still waiting: only the latest text matters.
    """
    REPLACEABLE = ("LIVE:", "STATUS:")

    def __init__(self, port: serial.Serial, gap: float = 0.3):
        self.port, self.gap = port, gap
        self._lines = []
        self._cond = threading.Condition()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def send(self, line: str):
        with self._cond:
            for prefix in self.REPLACEABLE:
                if line.startswith(prefix):
                    self._lines = [l for l in self._lines if not l.startswith(prefix)]
            if line.startswith("SAY:"):
                # A recognised sign goes first: waiting status lines are dropped.
                self._lines = [l for l in self._lines if not l.startswith("STATUS:")]
                self._lines.insert(0, line)
            else:
                self._lines.append(line)
            self._cond.notify()

    # Helpers for each command
    def say(self, key, text):
        self.send(f"SAY:{key}|{clean(text, 50)}")

    def live(self, final, partial):
        self.send(f"LIVE:{clean(final, 230)}|{clean(partial, 130)}")

    def listen_end(self, note=""):
        self.send(f"LISTEN_END:{clean(note, 60)}")

    def status(self, text):
        self.send(f"STATUS:{clean(text, 26)}")

    def text(self, message):
        self.send(f"TEXT:{clean(message, 110)}")

    def _run(self):
        while True:
            with self._cond:
                while not self._lines:
                    self._cond.wait()
                line = self._lines.pop(0)
            self.port.write((line + "\n").encode("ascii", "replace"))
            time.sleep(self.gap)
