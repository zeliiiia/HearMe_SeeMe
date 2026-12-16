"""Live transcription: the doctor's words appear on the screen while they speak.

The microphone is read all the time in a callback (so nothing is lost while
Whisper works). While someone speaks, the current sentence is transcribed
again about once a second and sent as grey "partial" text. After a short
pause the sentence is transcribed one last time and added to the final text.

The session ends when STOP is touched, after IDLE_END_S without speech, or
after MAX_SESSION_S.
"""
import queue
import threading
import time
from collections import deque

import numpy as np

RATE = 16000
FRAME = 480                   # 30 ms
FRAME_S = FRAME / RATE

PAUSE_END_S = 0.7             # a pause this long closes the sentence
PARTIAL_EVERY_S = 0.9         # how often the open sentence is transcribed again
MIN_PARTIAL_S = 0.6           # do not transcribe less audio than this
MAX_SENTENCE_S = 10.0         # close very long sentences anyway
FIRST_SPEECH_TIMEOUT_S = 10.0 # nobody started talking
IDLE_END_S = 12.0             # nobody talked for this long after the last sentence
MAX_SESSION_S = 180.0

# Whisper sometimes invents these on noise or very short audio.
HALLUCINATIONS = {"", ".", "you", "you.", "thank you.", "thanks for watching!"}


class LiveSession:
    """One LISTEN session. Callbacks are called from the session thread.

    on_update(final_text, partial_text)
    on_status(text)
    on_end(final_text, note)
    """

    def __init__(self, transcriber, device, threshold, is_playing,
                 on_update, on_status, on_end):
        self.stt = transcriber
        self.device = device
        self.threshold = threshold
        self.is_playing = is_playing
        self.on_update, self.on_status, self.on_end = on_update, on_status, on_end
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.final = []

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def running(self):
        return self._thread.is_alive()

    def _text(self, frames):
        audio = np.concatenate(frames).astype(np.float32)
        text = self.stt.transcribe_audio(audio, prompt=" ".join(self.final[-2:]) or None)
        text = (text or "").strip()
        return "" if text.lower() in HALLUCINATIONS else text

    def _run(self):
        import sounddevice as sd
        chunks = queue.Queue()

        def callback(indata, frames, time_info, status):
            x = indata[:, 0].copy()
            chunks.put(x - x.mean())      # the ESP mic has a constant offset (~0.24)

        note = ""
        try:
            with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                                blocksize=FRAME, device=self.device, callback=callback):
                note = self._loop(chunks)
        except Exception as exc:
            note = f"Audio error: {exc}"
        finally:
            self.on_end(" ".join(self.final), note)

    def _loop(self, chunks):
        start = last_voice = time.monotonic()
        preroll = deque(maxlen=10)          # 0.3 s before the voice starts
        sentence, speaking, loud, quiet = [], False, 0, 0
        last_partial = 0.0
        self.on_status("Listening...")

        while not self._stop.is_set():
            now = time.monotonic()
            if now - start >= MAX_SESSION_S:
                return "Time limit reached"
            if not speaking:
                limit = IDLE_END_S if self.final else FIRST_SPEECH_TIMEOUT_S
                if now - last_voice >= limit:
                    return "" if self.final else "No speech heard"

            try:
                x = chunks.get(timeout=0.2)
            except queue.Empty:
                continue

            if self.is_playing():           # our own speaker: ignore it
                sentence, speaking, loud, quiet = [], False, 0, 0
                preroll.clear()
                last_voice = now
                continue

            rms = float(np.sqrt(np.mean(x ** 2)))
            voiced = rms > self.threshold

            if not speaking:
                preroll.append(x)
                loud = loud + 1 if voiced else 0
                if loud >= 3:
                    speaking, quiet = True, 0
                    sentence = list(preroll)
                    last_partial = now
                    self.on_status("Hearing...")
                continue

            sentence.append(x)
            if voiced:
                last_voice = now
                quiet = 0
            else:
                quiet += 1
            length = len(sentence) * FRAME_S

            if quiet * FRAME_S >= PAUSE_END_S or length >= MAX_SENTENCE_S:
                text = self._text(sentence)
                if text:
                    self.final.append(text)
                    print(f"\nDoctor: {text}", flush=True)
                self.on_update(" ".join(self.final), "")
                self.on_status("Listening...")
                sentence, speaking, loud, quiet = [], False, 0, 0
                preroll.clear()
                last_voice = time.monotonic()
            elif now - last_partial >= PARTIAL_EVERY_S and length >= MIN_PARTIAL_S:
                partial = self._text(sentence)
                last_partial = time.monotonic()
                if partial:
                    print(f"\r  ... {partial[-70:]:70s}", end="", flush=True)
                    self.on_update(" ".join(self.final), partial)
        return ""
