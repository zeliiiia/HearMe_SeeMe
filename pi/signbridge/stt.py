"""Speech-to-text backends + connectivity check."""
import io
import logging
import os
import socket
import wave
from abc import ABC, abstractmethod

log = logging.getLogger(__name__)


def has_internet(timeout: float = 1.0) -> bool:
    try:
        socket.create_connection(("1.1.1.1", 443), timeout=timeout).close()
        return True
    except OSError:
        return False


class Transcriber(ABC):
    @abstractmethod
    def transcribe(self, wav_bytes: bytes):
        """Return text, or None if nothing intelligible. May raise on errors."""


class CloudTranscriber(Transcriber):
    """OpenAI speech-to-text. Needs OPENAI_API_KEY and billing credit."""
    URL = "https://api.openai.com/v1/audio/transcriptions"

    def __init__(self, timeout_s: float = 5.0, api_key=None, model=None, language=None):
        self.key = (api_key or os.environ.get("OPENAI_API_KEY") or "").strip()
        if not self.key:
            raise RuntimeError("Set the OPENAI_API_KEY environment variable first.")
        self.model = model or os.environ.get("STT_MODEL", "whisper-1")
        self.language = language if language is not None else os.environ.get("STT_LANGUAGE", "")
        self.timeout_s = timeout_s

    def transcribe(self, wav_bytes):
        import requests
        data = {"model": self.model, "response_format": "text"}
        if self.language:
            data["language"] = self.language
        r = requests.post(self.URL, headers={"Authorization": f"Bearer {self.key}"},
                          files={"file": ("speech.wav", wav_bytes, "audio/wav")},
                          data=data, timeout=self.timeout_s)
        if not r.ok:
            log.warning("OpenAI error %s: %s", r.status_code, r.text[:200])
            r.raise_for_status()
        return r.text.strip() or None


class LocalTranscriber(Transcriber):
    """Free, offline Whisper via faster-whisper. First run downloads the model.
    STT_MODEL: tiny / base / small (add .en for English-only, e.g. base.en)."""

    def __init__(self, model_size=None, language=None):
        from faster_whisper import WhisperModel
        self.model_size = model_size or os.environ.get("STT_MODEL", "base")
        self.language = (language if language is not None
                         else os.environ.get("STT_LANGUAGE", "")) or None
        print(f"Loading speech model '{self.model_size}' (first time downloads it)...")
        self.model = WhisperModel(self.model_size, device="cpu", compute_type="int8")

    def transcribe(self, wav_bytes):
        import numpy as np
        with wave.open(io.BytesIO(wav_bytes)) as w:          # our mic records 16 kHz mono
            samples = np.frombuffer(w.readframes(w.getnframes()), dtype=np.int16)
        audio = samples.astype(np.float32) / 32768.0
        segments, _ = self.model.transcribe(audio, language=self.language,
                                            vad_filter=True, beam_size=1)
        text = " ".join(s.text.strip() for s in segments).strip()
        return text or None

    def transcribe_audio(self, audio, prompt=None):
        """Float32 16 kHz mono samples -> text ('' if nothing). Used live, so it
        skips the VAD filter and keeps the search small for speed."""
        segments, _ = self.model.transcribe(audio, language=self.language,
                                            beam_size=1, vad_filter=False,
                                            condition_on_previous_text=False,
                                            initial_prompt=prompt)
        return " ".join(s.text.strip() for s in segments).strip()


class FakeTranscriber(Transcriber):
    def __init__(self, text="Please go to Room 2"):
        self.text = text

    def transcribe(self, wav_bytes):
        return self.text
