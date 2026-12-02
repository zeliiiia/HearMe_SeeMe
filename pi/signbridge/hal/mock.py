"""Laptop stand-ins for the hardware. Everything prints to the terminal."""
import shutil
import subprocess
import sys
import textwrap
import threading
import time
from queue import Queue

from ..events import Button, Event, EventType
from .base import Audio, ButtonInput, Camera, Led, Microphone, Screen, Vibration

COLORS = {"green": "\033[92m", "red": "\033[91m", "blue": "\033[94m",
          "white": "\033[97m", "off": "\033[0m"}


class MockScreen(Screen):
    name = "screen"

    def check(self): return True

    def show(self, text, large=False):
        lines = text.splitlines() or [""]
        if large:  # small screen: big font means few characters per line
            lines = [w for l in lines for w in textwrap.wrap(l, 22)] or [""]
        width = max(len(l) for l in lines) + 4
        print("â" + "â" * width + "â")
        for l in lines:
            print("â  " + l.ljust(width - 2) + "â")
        print("â" + "â" * width + "â")


class MockLed(Led):
    name = "led"

    def check(self): return True

    def set(self, color, blinking=False):
        c = COLORS.get(color, "")
        blink = " (blinking)" if blinking else ""
        print(f"{c}[LED {color}{blink}]{COLORS['off']}")


class MockVibration(Vibration):
    name = "vibration"

    def check(self): return True

    def pulse(self, times=1):
        print(f"[VIBRATE x{times}]")


class MockAudio(Audio):
    name = "audio"

    def __init__(self, fake_duration_s: float = 1.5):
        self._dur = fake_duration_s
        self._until = 0.0

    def check(self): return True

    def play(self, audio_file, text=None):
        print(f"[AUDIO â¶ {audio_file}]")
        self._until = time.monotonic() + self._dur

    def is_playing(self):
        return time.monotonic() < self._until


class MockButtons(ButtonInput):
    """Keyboard stands in for the 5 push buttons: y n m h r, then Enter. q quits.
    'd some text' simulates the doctor's transcribed speech (no mic needed)."""
    name = "buttons"
    KEYMAP = {"y": Button.YES, "n": Button.NO, "m": Button.MED,
              "h": Button.HELP, "r": Button.REPEAT}

    def __init__(self):
        self._running = False

    def check(self): return True

    def start(self, events: Queue):
        self._running = True
        threading.Thread(target=self._loop, args=(events,), daemon=True).start()

    def stop(self):
        self._running = False

    def _loop(self, events: Queue):
        for line in sys.stdin:
            if not self._running:
                return
            k = line.strip().lower()
            if k == "q":
                break
            if line.strip().lower().startswith("d "):
                events.put(Event(EventType.SPEECH, line.strip()[2:]))
            elif k in self.KEYMAP:
                events.put(Event(EventType.BUTTON, self.KEYMAP[k]))
        events.put(Event(EventType.QUIT))


class NullMic(Microphone):
    """No microphone: just blocks until stopped. Use 'd text' in the terminal instead."""
    name = "microphone"

    def check(self): return True

    def wait_and_record(self, stop, silence_s, max_s=20.0):
        stop.wait()
        return None


class NullCamera(Camera):
    name = "camera"

    def check(self): return True

    def read(self):
        time.sleep(0.05)
        return None


class SpokenAudio(Audio):
    """Laptop only: actually speaks the phrase with the system voice (Mac 'say',
    Windows SAPI, Linux espeak). Falls back to a silent timer if none is available."""
    name = "audio"

    def __init__(self, fake_duration_s: float = 1.5):
        self._proc = None
        self._until = 0.0
        self._dur = fake_duration_s

    def check(self): return True

    def _command(self, text):
        if sys.platform == "darwin":
            return ["say", text]
        if sys.platform.startswith("win"):
            t = text.replace("'", "''")
            return ["powershell", "-NoProfile", "-Command",
                    "Add-Type -AssemblyName System.Speech; "
                    f"(New-Object System.Speech.Synthesis.SpeechSynthesizer).Speak('{t}')"]
        for exe in ("espeak-ng", "espeak"):
            if shutil.which(exe):
                return [exe, text]
        return None

    def play(self, audio_file, text=None):
        print(f"[AUDIO â¶ speaking: {text or audio_file}]")
        cmd = self._command(text) if text else None
        if cmd:
            self._proc = subprocess.Popen(cmd)
        else:
            self._proc = None
            self._until = time.monotonic() + self._dur

    def is_playing(self):
        if self._proc is not None:
            return self._proc.poll() is None
        return time.monotonic() < self._until
