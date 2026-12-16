"""Real microphone via sounddevice, with simple energy-based voice detection.
Same class works on the Pi with the USB mic (it is just an ALSA input device)."""
import io
import time
import wave
from collections import deque

import numpy as np

from .base import Microphone

RATE = 16000
FRAME = 480                      # 30 ms
FRAME_S = FRAME / RATE


def _to_wav(frames) -> bytes:
    pcm = (np.clip(np.concatenate(frames), -1, 1) * 32767).astype(np.int16)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


def _rms(x) -> float:
    """Loudness without the constant offset some mics add (the ESP mic sits at ~0.24)."""
    x = x - x.mean()
    return float(np.sqrt(np.mean(x ** 2)))


class LaptopMic(Microphone):
    name = "microphone"

    def __init__(self, device=None, min_speech_s: float = 0.3):
        self.device = device
        self.min_speech_s = min_speech_s
        self.threshold = None    # calibrated on first use

    def check(self) -> bool:
        try:
            import sounddevice as sd
            sd.query_devices(self.device, "input")
            return True
        except Exception as e:
            print(f"[mic check failed] {type(e).__name__}: {e}")
            return False

    def calibrate(self):
        """Measure room noise (~0.5 s) to set the voice threshold. Call it at a
        quiet moment (e.g. at startup); otherwise it runs on first use."""
        import sounddevice as sd
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                            blocksize=FRAME, device=self.device) as stream:
            self._calibrate(stream)

    def _calibrate(self, stream):
        noise = [_rms(stream.read(FRAME)[0][:, 0]) for _ in range(16)]
        self.threshold = max(np.mean(noise) * 3.0, 0.01)

    def wait_and_record(self, stop, silence_s, max_s=20.0, start_timeout_s=None):
        import sounddevice as sd
        with sd.InputStream(samplerate=RATE, channels=1, dtype="float32",
                            blocksize=FRAME, device=self.device) as stream:
            if self.threshold is None:
                self._calibrate(stream)

            preroll = deque(maxlen=10)    # keep 0.3 s before the voice starts
            frames, speaking, loud, quiet, waited = [], False, 0, 0, 0
            while not stop.is_set():
                x = stream.read(FRAME)[0][:, 0]
                x = x - x.mean()
                rms = _rms(x)
                if not speaking:
                    waited += 1
                    if start_timeout_s and waited * FRAME_S >= start_timeout_s:
                        return None                          # nobody started talking
                    preroll.append(x)
                    loud = loud + 1 if rms > self.threshold else 0
                    if loud >= 3:
                        speaking, frames, quiet = True, list(preroll), 0
                else:
                    frames.append(x)
                    quiet = quiet + 1 if rms < self.threshold else 0
                    if quiet * FRAME_S >= silence_s or len(frames) * FRAME_S >= max_s:
                        break
            else:
                return None                                  # stopped
        voiced = len(frames) * FRAME_S - silence_s
        return _to_wav(frames) if voiced >= self.min_speech_s else None
