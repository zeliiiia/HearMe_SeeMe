"""Doctor-speech path (own thread so buttons never freeze while we record/transcribe):
wait for voice -> record until silence -> ignore if speaker playing -> Wi-Fi? -> cloud STT -> event."""
import logging
import threading
import time
from queue import Queue

from .events import Event, EventType

log = logging.getLogger(__name__)


class SpeechListener:
    def __init__(self, mic, stt, events: Queue, is_speaker_playing, is_online, settings):
        self.mic, self.stt, self.events = mic, stt, events
        self.is_speaker_playing, self.is_online, self.cfg = is_speaker_playing, is_online, settings
        self._stop = threading.Event()
        self._thread = None

    def start(self):
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _loop(self):
        while not self._stop.is_set():
            try:
                self.step()
            except Exception:
                log.exception("speech loop error")
                time.sleep(1)

    def step(self):
        """One cycle. Separate from the loop so it can be unit-tested."""
        while self.is_speaker_playing() and not self._stop.is_set():
            time.sleep(0.05)                       # "Is the speaker playing?" -> ignore
        audio = self.mic.wait_and_record(self._stop, self.cfg.silence_end_s)
        if audio is None:
            return
        if self.is_speaker_playing():              # speaker started during recording: it was us
            return
        if not self.is_online():
            self.events.put(Event(EventType.SPEECH_ERROR, "no_connection"))
            return
        try:
            text = self.stt.transcribe(audio)
        except Exception as e:                     # includes the 5 s timeout
            log.warning("transcription failed: %s", e)
            text = None
        if text:
            self.events.put(Event(EventType.SPEECH, text))
        else:
            self.events.put(Event(EventType.SPEECH_ERROR, "no_text"))
