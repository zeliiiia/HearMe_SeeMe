"""Pi runtime: ESP camera (sign reading) and USB audio, Mega screen and buttons.

  Short press of the Mega button -> sign language mode: the Pi reads YES / NO /
                                    HELP signs from the camera. Each recognised
                                    sign is shown and said, and the mode stays on
                                    until the button is pressed again or no hands
                                    are seen for 60 s. The camera image itself is
                                    never shown; the camera is only an input.
  Long press                     -> emergency alarm (handled by the Mega alone;
                                    the HELP sign only says "I need help").
  YES / NO (touch)               -> show the phrase and say it out loud.
  LISTEN (touch)                 -> record the doctor until they stop talking,
                                    then show what they said.
  REPEAT (touch)                 -> repeat the last thing: the patient's last
                                    phrase (shown and said again) or the
                                    doctor's last text (shown again).

Run only after flashing hearme_camera_audio on the ESP and training signs.joblib.
"""
import argparse
import queue
import threading
import time
import wave
from pathlib import Path

import numpy as np
import serial

from mega_link import MEGA_GLOB, find_one, wait_for
from signbridge.config import PhraseBook, Settings
from signbridge.events import EventType
from signbridge.hal.laptop_mic import LaptopMic
from signbridge.signs import SignClassifier, SignListener
from signbridge.stt import LocalTranscriber
from signbridge.vision import HandTracker
from uart_camera import UartCamera

ROOT = Path(__file__).parent
CAMERA_MAX_FAILURES = 3               # consecutive read errors before giving up
SIGN_IDLE_TIMEOUT_S = 60.0            # close sign mode after this long without hands

# LISTEN: wait up to 8 s for the doctor to start, stop after 1 s of silence,
# never record more than 15 s.
LISTEN_START_TIMEOUT_S = 8.0
LISTEN_SILENCE_S = 1.0
LISTEN_MAX_S = 15.0


class CameraFeed:
    """Reads camera frames in the background while sign language mode is on."""

    def __init__(self):
        self.camera = UartCamera()
        self.sign_frames = queue.Queue(maxsize=2)
        self.active = threading.Event()
        self.stopped = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def start_signing(self):
        # Drop frames left over from the previous session.
        while not self.sign_frames.empty():
            try:
                self.sign_frames.get_nowait()
            except queue.Empty:
                break
        self.active.set()

    def stop_signing(self):
        self.active.clear()

    def _run(self):
        failures = 0
        while not self.stopped.is_set():
            if not self.active.wait(0.1):
                failures = 0
                continue
            try:
                frame = self.camera.read()
            except Exception as exc:
                # One bad frame (cut JPEG, UART timeout) is not a failure.
                failures += 1
                print(f"Camera read failed ({failures}/{CAMERA_MAX_FAILURES}): {exc}",
                      flush=True)
                if failures >= CAMERA_MAX_FAILURES:
                    self.error = exc
                    self.active.clear()
                    failures = 0
                time.sleep(0.2)
                continue
            failures = 0
            if self.sign_frames.full():
                try:
                    self.sign_frames.get_nowait()
                except queue.Empty:
                    pass
            self.sign_frames.put_nowait(frame)

    def read(self):
        if not self.active.is_set():
            time.sleep(0.1)
            return None
        try:
            return self.sign_frames.get(timeout=0.5)
        except queue.Empty:
            return None

    def close(self):
        self.stopped.set()
        self.active.set()
        self.thread.join(timeout=3)
        self.camera.close()


def audio_device(direction):
    import sounddevice as sd
    key = "max_input_channels" if direction == "input" else "max_output_channels"
    choices = [(i, dev) for i, dev in enumerate(sd.query_devices())
               if dev[key] > 0 and "HearMeSeeMe" in dev["name"]]
    if len(choices) != 1:
        raise RuntimeError(f"Expected ESP USB {direction} audio device, found {choices}")
    return choices[0][0]


_speak_lock = threading.Lock()


def speak_wav(path, playing):
    """Play a 16-bit WAV on the ESP speaker; `playing` is set meanwhile."""
    import sounddevice as sd
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        if wav.getsampwidth() != 2:
            raise RuntimeError("Expected 16-bit WAV")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    with _speak_lock:
        playing.set()
        try:
            sd.play(samples.reshape(-1, channels), rate,
                    device=audio_device("output"), blocking=True)
        finally:
            playing.clear()


def send_line(port, command, text):
    """Send `command:` + text (one line, at most 100 characters) to the Mega."""
    clean = " ".join(text.replace("\n", " ").split())[:100]
    port.write((command + ":" + clean + "\n").encode("utf-8"))


def display_text(port, text):
    """Text screen with BACK. The Mega keeps it for later during the emergency
    or the sign screen."""
    send_line(port, "TEXT", text)


class Runtime:
    """Reacts to Mega events, recognised signs and finished transcriptions."""

    def __init__(self, port, feed, listener, phrases, events, stt, mic):
        self.port, self.feed, self.listener = port, feed, listener
        self.phrases, self.events, self.stt, self.mic = phrases, events, stt, mic
        self.spoken_keys = set(phrases.keys())   # phrases with a WAV
        self.results = queue.Queue()     # ("doctor" | "error", text)
        self.signing = False             # sign language mode is on
        self.signing_since = 0.0
        self.last = None                 # ("phrase", key) or ("doctor", text), for REPEAT
        self.listening = threading.Event()
        self.playing = threading.Event()

    # ---- sign language mode ------------------------------------------------
    def start_signing(self):
        self.signing = True
        self.signing_since = time.monotonic()
        self.feed.start_signing()

    def stop_signing(self, tell_mega):
        if self.signing and tell_mega:
            self.port.write(b"CAMERA_STOP\n")
        self.signing = False
        self.feed.stop_signing()

    def check_sign_timeout(self):
        if not self.signing:
            return
        last_seen = max(self.signing_since, self.listener.capturer.last_hands)
        if time.monotonic() - last_seen >= SIGN_IDLE_TIMEOUT_S:
            print(f"Sign mode closed: no hands for {SIGN_IDLE_TIMEOUT_S:.0f} s", flush=True)
            self.stop_signing(tell_mega=True)

    # ---- outputs -------------------------------------------------------------
    def show(self, text):
        """On the sign screen while signing (mode stays on), else the text screen."""
        if self.signing:
            send_line(self.port, "SIGN", text)
        else:
            display_text(self.port, text)

    def say(self, key):
        """Show a phrase and say it (YES/NO touch, REPEAT or a recognised sign)."""
        phrase = self.phrases.by_key(key)
        self.last = ("phrase", key)
        self.show(phrase.text)
        threading.Thread(target=speak_wav, args=(ROOT / phrase.audio, self.playing),
                         daemon=True).start()

    def listen(self):
        if self.listening.is_set():
            return                           # already listening: ignore the new touch
        self.listening.set()
        self.stop_signing(tell_mega=True)
        display_text(self.port, "Listening to the doctor...")
        threading.Thread(target=self._transcribe, daemon=True).start()

    def _transcribe(self):
        try:
            while self.playing.is_set():     # do not record our own voice
                time.sleep(0.05)
            wav = self.mic.wait_and_record(threading.Event(), LISTEN_SILENCE_S,
                                           max_s=LISTEN_MAX_S,
                                           start_timeout_s=LISTEN_START_TIMEOUT_S)
            if wav is None:
                self.results.put(("error", "No speech heard"))
                return
            text = self.stt.transcribe(wav)
            self.results.put(("doctor", text) if text else ("error", "Could not hear"))
        except Exception as exc:
            self.results.put(("error", f"Audio error: {exc}"))
        finally:
            self.listening.clear()

    def repeat(self):
        if self.last is None:
            self.show("Nothing to repeat yet")
        elif self.last[0] == "phrase":
            self.say(self.last[1])
        else:
            self.show(self.last[1])

    # ---- inputs --------------------------------------------------------------
    def on_mega_line(self, line):
        if line == "EVENT,CAMERA_START":
            self.start_signing()
        elif line in {"EVENT,CAMERA_STOP", "EVENT,EMERGENCY_START"}:
            self.stop_signing(tell_mega=False)
        elif line in {"EVENT,YES", "EVENT,NO"}:
            self.say(line.split(",")[1])
        elif line == "EVENT,LISTEN":
            self.listen()
        elif line == "EVENT,REPEAT":
            self.repeat()

    def poll(self):
        self.check_sign_timeout()

        if self.feed.error:
            print(f"Camera not available: {self.feed.error}", flush=True)
            self.feed.error = None
            self.stop_signing(tell_mega=True)
            display_text(self.port, "Camera not available")

        try:
            event = self.events.get_nowait()
        except queue.Empty:
            event = None
        if (event and self.signing and event.type == EventType.SIGN
                and event.payload[0] in self.spoken_keys):
            key, confidence = event.payload
            print(f"ASL {key}: {confidence:.0%}", flush=True)
            self.say(key)                    # sign mode stays on

        try:
            kind, text = self.results.get_nowait()
        except queue.Empty:
            return
        if kind == "doctor":
            self.last = ("doctor", text)
        display_text(self.port, text)        # waits on the Mega if the patient is signing


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, default=ROOT / "models" / "signs.joblib")
    args = parser.parse_args()
    if not args.model.exists():
        raise RuntimeError("No trained ASL model. Collect YES/NO/HELP/NONE and train first.")
    phrases = PhraseBook(ROOT / "config" / "phrases.json")

    # Load the speech model once (it takes seconds on the Pi).
    stt = LocalTranscriber(model_size="tiny.en", language="en")
    mic = LaptopMic(device=audio_device("input"))
    print("Measuring room noise: keep quiet for a moment...", flush=True)
    mic.calibrate()

    feed = CameraFeed()
    tracker = HandTracker(ROOT / "models" / "hand_landmarker.task")
    classifier = SignClassifier.load(args.model)
    events = queue.Queue()
    listener = SignListener(feed, tracker, classifier, events, Settings())
    feed.start()
    listener.start()
    try:
        with serial.Serial(find_one(MEGA_GLOB), 1_000_000, timeout=0.05,
                           write_timeout=3) as port:
            wait_for(port, {"SYSTEM READY"}, 15)
            runtime = Runtime(port, feed, listener, phrases, events, stt, mic)
            print("Ready: short press = signs, LISTEN = doctor, REPEAT = repeat",
                  flush=True)
            while True:
                line = port.readline().decode("utf-8", errors="replace").strip()
                if line:
                    runtime.on_mega_line(line)
                runtime.poll()
    finally:
        listener.stop()
        feed.close()


if __name__ == "__main__":
    main()
