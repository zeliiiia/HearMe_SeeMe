"""Pi runtime: ESP camera/USB audio, Mega TFT, ASL phrases and REPEAT speech.

Run only after flashing hearme_camera_audio on the ESP and training signs.joblib.
"""
import argparse
import glob
import queue
import threading
import time
import wave
from pathlib import Path

import numpy as np
import serial

from preview_bridge import MEGA_GLOB, rgb565_bytes, send_frame, wait_for
from signbridge.config import PhraseBook, Settings
from signbridge.events import EventType
from signbridge.signs import SignClassifier, SignListener
from signbridge.stt import LocalTranscriber
from signbridge.vision import HandTracker
from uart_camera import UartCamera

ROOT = Path(__file__).parent


class CameraFeed:
    def __init__(self):
        self.camera = UartCamera()
        self.latest = None
        self.sign_frames = queue.Queue(maxsize=2)
        self.active = threading.Event()
        self.stopped = threading.Event()
        self.error = None
        self.thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self.thread.start()

    def _run(self):
        while not self.stopped.is_set():
            if not self.active.wait(0.1):
                continue
            try:
                frame = self.camera.read()
                self.latest = frame
                if self.sign_frames.full():
                    try:
                        self.sign_frames.get_nowait()
                    except queue.Empty:
                        pass
                self.sign_frames.put_nowait(frame)
            except Exception as exc:
                self.error = exc
                self.active.clear()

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


def speak_wav(key):
    import sounddevice as sd
    path = ROOT / "audio" / f"{key.lower()}.wav"
    with wave.open(str(path), "rb") as wav:
        rate = wav.getframerate()
        channels = wav.getnchannels()
        if wav.getsampwidth() != 2:
            raise RuntimeError("Expected 16-bit WAV")
        samples = np.frombuffer(wav.readframes(wav.getnframes()), dtype=np.int16)
    sd.play(samples.reshape(-1, channels), rate, device=audio_device("output"), blocking=True)


def transcribe_once(result_queue):
    try:
        import sounddevice as sd
        # Five seconds after REPEAT; the microphone is the ESP's onboard PDM mic.
        samples = sd.rec(5 * 16000, samplerate=16000, channels=1,
                         dtype="int16", device=audio_device("input"))
        sd.wait()
        import io
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(16000)
            wav.writeframes(samples.tobytes())
        model = LocalTranscriber(model_size="tiny.en", language="en")
        result_queue.put(("text", model.transcribe(out.getvalue()) or "Could not hear"))
    except Exception as exc:
        result_queue.put(("text", f"Audio error: {exc}"))


def display_text(port, text):
    clean = " ".join(text.replace("\n", " ").split())[:100]
    port.write(("TEXT:" + clean + "\n").encode("utf-8"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--model", type=Path, default=ROOT / "models" / "signs.joblib")
    args = parser.parse_args()
    if not args.model.exists():
        raise RuntimeError("No trained ASL model. Collect YES/NO/HELP/NONE and train first.")
    phrases = PhraseBook(ROOT / "config" / "phrases.json")
    feed = CameraFeed()
    tracker = HandTracker(ROOT / "models" / "hand_landmarker.task")
    classifier = SignClassifier.load(args.model)
    events = queue.Queue()
    listener = SignListener(feed, tracker, classifier, events, Settings())
    results = queue.Queue()
    feed.start()
    listener.start()
    mega_matches = glob.glob(MEGA_GLOB)
    if len(mega_matches) != 1:
        raise RuntimeError(f"Expected one Mega: {mega_matches}")
    try:
        with serial.Serial(mega_matches[0], 1_000_000, timeout=0.05, write_timeout=3) as port:
            wait_for(port, {"SYSTEM READY"}, 15)
            preview = False
            last_preview = 0
            print("Ready: short press for ASL, REPEAT on touchscreen to transcribe")
            while True:
                line = port.readline().decode("utf-8", errors="replace").strip()
                if line == "EVENT,CAMERA_START":
                    preview = True
                    feed.active.set()
                elif line in {"EVENT,CAMERA_STOP", "EVENT,EMERGENCY_START"}:
                    preview = False
                    feed.active.clear()
                elif line == "EVENT,REPEAT":
                    if preview:
                        port.write(b"CAMERA_STOP\n")
                        preview = False
                        feed.active.clear()
                    display_text(port, "Listening to the doctor...")
                    threading.Thread(target=transcribe_once, args=(results,), daemon=True).start()
                if feed.error:
                    raise feed.error
                try:
                    event = events.get_nowait()
                except queue.Empty:
                    event = None
                if event and preview and event.type == EventType.SIGN:
                    key, confidence = event.payload
                    if key in {"YES", "NO", "HELP"}:
                        port.write(b"CAMERA_STOP\n")
                        preview = False
                        feed.active.clear()
                        phrase = phrases.by_key(key)
                        display_text(port, phrase.text)
                        print(f"ASL {key}: {confidence:.0%}")
                        threading.Thread(target=speak_wav, args=(key,), daemon=True).start()
                try:
                    kind, value = results.get_nowait()
                    display_text(port, value)
                except queue.Empty:
                    pass
                if preview and feed.latest is not None and time.monotonic() - last_preview >= 1:
                    send_frame(port, rgb565_bytes(feed.latest))
                    last_preview = time.monotonic()
    finally:
        listener.stop()
        feed.close()


if __name__ == "__main__":
    main()
