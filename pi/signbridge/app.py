"""Main state machine / event loop (the 'Wait for an event' hexagon)."""
import logging
import time
from enum import Enum, auto
from queue import Empty, Queue

from .config import PhraseBook, Settings
from .events import Button, Event, EventType
from .hal import Hardware
from .signs import SignListener
from .speech import SpeechListener

log = logging.getLogger(__name__)


class State(Enum):
    STARTUP = auto()
    READY = auto()
    ERROR = auto()
    STOPPED = auto()


class App:
    def __init__(self, hw: Hardware, phrases: PhraseBook, settings: Settings = Settings(),
                 stt=None, check_online=lambda: True, tracker=None, classifier=None):
        self.hw, self.phrases, self.cfg = hw, phrases, settings
        self.stt, self.check_online = stt, check_online
        self.tracker, self.classifier = tracker, classifier
        self.sign_listener = None
        self.online = True
        self.state = State.STARTUP
        self.events: Queue = Queue()
        self.last_phrase = None                    # Phrase, for REPEAT
        self.last_doctor_text: str | None = None   # for REPEAT
        self.listener = None

    @property
    def speaker_playing(self) -> bool:
        return self.hw.audio.is_playing()

    # ---- startup -----------------------------------------------------------
    def startup(self) -> bool:
        self.hw.screen.show("Starting...")
        for attempt in range(1, self.cfg.max_init_retries + 1):
            failed = [d.name for d in self.hw.all() if not d.check()]
            if not failed:
                break
            self.hw.screen.show(f"Error: {', '.join(failed)} not responding\n"
                                f"Retry {attempt}/{self.cfg.max_init_retries}")
            self.hw.led.set("red", blinking=True)
            time.sleep(0.5)
        else:
            self.state = State.ERROR
            return False

        self.online = self.check_online()
        self.hw.screen.show("Full mode" if self.online else
                            "Offline mode: signs and buttons work,\ntranscription disabled")
        self._ready()
        return True

    def _ready(self, show_screen: bool = True):
        self.state = State.READY
        if show_screen:
            self.hw.screen.show("Ready")
        self.hw.led.set("green")

    # ---- main loop ---------------------------------------------------------
    def run(self):
        if not self.startup():
            return
        self.hw.buttons.start(self.events)
        if self.stt is not None:
            self.listener = SpeechListener(self.hw.mic, self.stt, self.events,
                                           lambda: self.speaker_playing, self.check_online, self.cfg)
            self.listener.start()
        if self.tracker is not None and self.classifier is not None:
            self.sign_listener = SignListener(self.hw.camera, self.tracker, self.classifier,
                                              self.events, self.cfg)
            self.sign_listener.start()
        while self.state == State.READY:
            try:
                ev = self.events.get(timeout=0.1)
            except Empty:
                continue
            if ev.type == EventType.QUIT:
                break
            self.handle(ev)
        self.hw.buttons.stop()
        if self.listener:
            self.listener.stop()
        if self.sign_listener:
            self.sign_listener.stop()
        self.hw.camera.close()
        self.state = State.STOPPED

    def handle(self, ev: Event):
        if ev.type == EventType.BUTTON:
            self.on_button(ev.payload)
        elif ev.type == EventType.SPEECH:
            self.on_speech(ev.payload)
        elif ev.type == EventType.SPEECH_ERROR:
            self.on_speech_error(ev.payload)
        elif ev.type == EventType.SIGN:
            self.on_sign(*ev.payload)
        elif ev.type == EventType.SIGN_ERROR:
            self.on_sign_error()

    # ---- sign path ---------------------------------------------------------
    def on_sign(self, key: str, confidence: float):
        log.info("sign accepted: %s (%.0f%%)", key, confidence * 100)
        if key == "HELP":                          # same urgency as the HELP button
            self.on_button(Button.HELP)
            return
        try:
            self.speak(self.phrases.by_key(key))
        except KeyError:
            self.on_sign_error()

    def on_sign_error(self):
        self.hw.screen.show("Not understood,\nplease repeat")
        self.hw.led.set("red")
        self.hw.vibration.pulse(1)
        self.hw.led.set("green")

    # ---- button path -------------------------------------------------------
    def on_button(self, button: Button):
        if button == Button.HELP:
            self.hw.led.set("red")
            self.hw.vibration.pulse(3)
            self.speak(self.phrases.by_key("HELP"))
        elif button == Button.REPEAT:
            self.on_repeat()
        else:
            self.speak(self.phrases.by_key(button.value))

    def on_repeat(self):
        if self.last_phrase is None and self.last_doctor_text is None:
            self.hw.screen.show("Nothing to repeat yet")
            self._ready(show_screen=False)
            return
        if self.last_phrase:
            self.speak(self.last_phrase, show_ready=False)
        if self.last_doctor_text:
            self.hw.screen.show(self.last_doctor_text, large=True)
        self._ready(show_screen=False)

    # ---- doctor-speech path ------------------------------------------------
    def on_speech(self, text: str):
        self.last_doctor_text = text               # saved for REPEAT
        self.hw.screen.show(text, large=True)
        self.hw.led.set("white")
        self.hw.vibration.pulse(2)                 # alert the patient
        self.hw.led.set("green")

    def on_speech_error(self, reason: str):
        if reason == "no_connection":
            self.hw.screen.show("No connection\nuse the buttons")
        else:
            self.hw.screen.show("Could not hear\nask the doctor to repeat")
        self.hw.led.set("red")
        self.hw.vibration.pulse(1)
        self.hw.led.set("green")

    # ---- shared output: show + blue LED + audio + wait --------------------
    def speak(self, phrase, show_ready: bool = True):
        self.last_phrase = phrase
        self.hw.screen.show(phrase.text)
        self.hw.led.set("blue")
        self.hw.audio.play(phrase.audio, phrase.text)
        while self.hw.audio.is_playing():
            time.sleep(0.05)
        if show_ready:
            self._ready()
