"""Pi runtime: ESP camera and USB audio, Mega screen, touch and button.

  SIGNS (touch) or short press -> sign mode: Google's gesture recognizer reads
                                  thumb up = YES, thumb down = NO, open hand =
                                  HELP, fist = PAIN, pointing up = WATER,
                                  victory = TOILET. Holding the open hand for
                                  3 s starts the emergency alarm.
                                  Each sign is shown on the screen and
                                  said on the speaker. The mode stays on until
                                  STOP / the button, or 60 s without hands.
  Long press                    -> emergency alarm (handled by the Mega alone).
  YES / NO (touch)              -> the Mega shows the phrase, the Pi says it.
  LISTEN (touch)                -> live transcript: the doctor's words appear
                                  on the screen while they speak, until STOP
                                  or 12 s of silence.
  REPEAT (touch)                -> says "Can you repeat, please?" (the patient
                                  asks the doctor to say it again).

The terminal shows what the camera sees and what the microphone hears.

One time, from the pi folder, download the gesture model:
    curl -Lo models/gesture_recognizer.task \
      https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
Speech model: STT_MODEL=tiny.en (default, fastest) or base.en (more accurate).
"""
import argparse
import os
import queue
import threading
import time
import wave
from pathlib import Path

import numpy as np
import serial

from mega_link import MEGA_GLOB, MegaWriter, find_one, wait_for
from signbridge.config import PhraseBook
from signbridge.gestures import MODEL_URL, GestureListener
from signbridge.hal.laptop_mic import LaptopMic
from signbridge.live_stt import LiveSession
from signbridge.pose_signs import PoseClassifier
from signbridge.stt import LocalTranscriber
from uart_camera import UartCamera

ROOT = Path(__file__).parent
CAMERA_MAX_FAILURES = 3               # consecutive read errors before giving up
SIGN_IDLE_TIMEOUT_S = 60.0            # close sign mode after this long without hands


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


def set_speaker_volume():
    """Full volume on the ESP sound card. A fresh Pi starts it at about 50 %
    (-23 dB), which makes the small speaker hard to hear."""
    import subprocess
    for control in ("PCM,0", "PCM,1"):
        subprocess.run(["amixer", "-q", "-c", "Audio", "sset", control, "100%"],
                       check=False, capture_output=True)


_speak_lock = threading.Lock()
_speak_cancel = threading.Event()   # set to cut the phrase that is playing


def speak_wav(path, playing):
    """Play a 16-bit WAV on the ESP speaker; `playing` is set meanwhile.

    The sound is written in 0.1 s pieces so a newer phrase can cut it short
    (cancel_speech). sd.stop() from another thread is not used: it can hang
    for ever while a blocking play is running, which froze the whole program."""
    import sounddevice as sd
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        if wav.getsampwidth() != 2:
            raise RuntimeError("Expected 16-bit WAV")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    samples = samples.reshape(-1, channels)
    step = rate // 10
    with _speak_lock:
        _speak_cancel.clear()
        playing.set()
        try:
            with sd.OutputStream(samplerate=rate, channels=channels, dtype="int16",
                                 device=audio_device("output")) as out:
                for i in range(0, len(samples), step):
                    if _speak_cancel.is_set():
                        break
                    out.write(np.ascontiguousarray(samples[i:i + step]))
        except Exception as exc:
            print(f"\nSpeaker error: {exc}", flush=True)
        finally:
            playing.clear()


def cancel_speech():
    _speak_cancel.set()


class Runtime:
    """Reacts to Mega events, recognised signs and the live transcript."""

    def __init__(self, mega, feed, phrases, stt, mic_device, threshold):
        self.mega, self.feed, self.phrases = mega, feed, phrases
        self.stt, self.mic_device, self.threshold = stt, mic_device, threshold
        self.signs = queue.Queue()       # (key, share) from the gesture thread
        self.signing = False
        self.signing_since = 0.0
        self.session = None              # LiveSession while LISTEN is on
        self.last = None                 # ("phrase", key) or ("doctor", text), for REPEAT
        self.playing = threading.Event()
        self.restarting = False          # LISTEN is restarting after "repeat"
        self.gestures = None             # set in main()

    # ---- sign mode ---------------------------------------------------------
    def start_signing(self):
        self.stop_listening()
        self.signing = True
        self.signing_since = time.monotonic()
        self.feed.start_signing()
        print("\nSign mode ON", flush=True)

    def stop_signing(self, tell_mega):
        if self.signing:
            print("\nSign mode OFF", flush=True)
            if tell_mega:
                self.mega.send("CAMERA_STOP")
        self.signing = False
        self.feed.stop_signing()

    def check_sign_timeout(self):
        if not self.signing:
            return
        last_seen = max(self.signing_since, self.gestures.last_hands)
        if time.monotonic() - last_seen >= SIGN_IDLE_TIMEOUT_S:
            print(f"\nSign mode closed: no hands for {SIGN_IDLE_TIMEOUT_S:.0f} s", flush=True)
            self.stop_signing(tell_mega=True)

    def on_gesture_emergency(self):
        if self.signing:
            self.mega.send("EMERGENCY_START")   # the Mega answers EVENT,EMERGENCY_START

    def on_gesture_status(self, text):
        if self.signing:
            self.mega.status(text)

    # ---- speaking ------------------------------------------------------------
    def say(self, key, show=True):
        """Say a phrase on the speaker; `show` also draws it on the Mega."""
        phrase = self.phrases.by_key(key)
        self.last = ("phrase", key)
        if show:
            self.mega.say(key, phrase.text)
        print(f"\nSay: {phrase.text}", flush=True)
        cancel_speech()                       # a new sign cuts the previous phrase short
        threading.Thread(target=speak_wav, args=(ROOT / phrase.audio, self.playing),
                         daemon=True).start()

    # ---- live transcript ----------------------------------------------------
    def start_listening(self):
        self.stop_signing(tell_mega=False)
        if self.session and self.session.running():
            return
        print("\nLISTEN: speak now", flush=True)
        self.session = LiveSession(
            self.stt, self.mic_device, self.threshold, self.playing.is_set,
            on_update=self.mega.live, on_status=self.mega.status,
            on_end=self._listen_ended)
        self.session.start()

    def _restart_listening(self):
        self.restarting = True               # the old session's end is not shown
        deadline = time.monotonic() + 3
        while self.session and self.session.running() and time.monotonic() < deadline:
            time.sleep(0.05)                 # let the old session close
        time.sleep(0.2)
        self.restarting = False
        self.start_listening()

    def stop_listening(self):
        if self.session and self.session.running():
            self.session.stop()

    def _listen_ended(self, text, note):
        print(f"\nLISTEN finished{': ' + note if note else ''}", flush=True)
        if text:
            self.last = ("doctor", text)
        if not self.restarting:
            self.mega.listen_end(note)

    # ---- inputs --------------------------------------------------------------
    def on_mega_line(self, line):
        if line.startswith("EVENT,"):
            print(f"\nMega: {line[6:]}", flush=True)
        if line == "EVENT,CAMERA_START":
            self.start_signing()
        elif line == "EVENT,CAMERA_STOP":
            self.stop_signing(tell_mega=False)
        elif line == "EVENT,EMERGENCY_START":
            self.stop_signing(tell_mega=False)
            self.stop_listening()
        elif line in {"EVENT,YES", "EVENT,NO"}:
            self.say(line.split(",")[1], show=False)   # the Mega already shows it
        elif line == "EVENT,LISTEN":
            self.start_listening()
        elif line == "EVENT,LISTEN_STOP":
            self.stop_listening()
        elif line == "EVENT,REPEAT_LISTEN":
            # Long press while listening: ask to repeat, then a fresh transcript.
            self.stop_listening()
            self.say("REPEAT", show=False)
            threading.Thread(target=self._restart_listening, daemon=True).start()
        elif line == "EVENT,REPEAT":
            self.say("REPEAT", show=False)   # the patient asks the doctor to repeat

    def poll(self):
        self.check_sign_timeout()

        if self.feed.error:
            print(f"\nCamera not available: {self.feed.error}", flush=True)
            self.feed.error = None
            self.stop_signing(tell_mega=True)
            self.mega.text("Camera not available")

        try:
            key, share = self.signs.get_nowait()
        except queue.Empty:
            return
        if self.signing and key in self.phrases.keys():
            self.say(key)                    # sign mode stays on


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--gesture-model", type=Path,
                        default=ROOT / "models" / "gesture_recognizer.task")
    args = parser.parse_args()
    if not args.gesture_model.exists():
        raise RuntimeError(f"No gesture model. Download it first:\n"
                           f"  curl -Lo {args.gesture_model} {MODEL_URL}")
    phrases = PhraseBook(ROOT / "config" / "phrases.json")

    # Load the speech model once (it takes seconds on the Pi).
    stt = LocalTranscriber(model_size=os.environ.get("STT_MODEL", "tiny.en"), language="en")
    set_speaker_volume()
    mic_device = audio_device("input")
    mic = LaptopMic(device=mic_device)
    print("Measuring room noise: keep quiet for a moment...", flush=True)
    mic.calibrate()

    feed = CameraFeed()
    feed.start()
    gestures = None
    try:
        with serial.Serial(find_one(MEGA_GLOB), 1_000_000, timeout=0.05,
                           write_timeout=3) as port:
            try:
                wait_for(port, {"SYSTEM READY"}, 15)
            except TimeoutError:
                print("Mega sent no SYSTEM READY (already running?); continuing", flush=True)
            mega = MegaWriter(port)
            runtime = Runtime(mega, feed, phrases, stt, mic_device, mic.threshold)
            pose_path = ROOT / "models" / "poses.joblib"
            pose = PoseClassifier.load(pose_path) if pose_path.exists() else None
            print("Signs: our trained model" if pose else
                  "Signs: Google gesture names (run collect_poses.py + train_poses.py)",
                  flush=True)
            gestures = GestureListener(
                feed, args.gesture_model, pose_model=pose,
                on_sign=lambda key, share: runtime.signs.put((key, share)),
                on_status=runtime.on_gesture_status,
                on_emergency=runtime.on_gesture_emergency)
            runtime.gestures = gestures
            gestures.start()
            print("Ready: SIGNS / short press = signs, LISTEN = live transcript, "
                  "REPEAT = repeat", flush=True)
            while True:
                line = port.readline().decode("utf-8", errors="replace").strip()
                if line:
                    runtime.on_mega_line(line)
                runtime.poll()
    finally:
        if gestures:
            gestures.stop()
        feed.close()


if __name__ == "__main__":
    main()
