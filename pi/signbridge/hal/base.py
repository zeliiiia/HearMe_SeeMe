"""Hardware abstraction layer: interfaces only. Real Pi drivers implement these later."""
from abc import ABC, abstractmethod
from queue import Queue


class Device(ABC):
    name = "device"

    @abstractmethod
    def check(self) -> bool:
        """Return True if the module responds (startup check)."""


class Screen(Device):
    @abstractmethod
    def show(self, text: str, large: bool = False) -> None: ...


class Led(Device):
    @abstractmethod
    def set(self, color: str, blinking: bool = False) -> None: ...


class Vibration(Device):
    @abstractmethod
    def pulse(self, times: int = 1) -> None: ...


class Audio(Device):
    @abstractmethod
    def play(self, audio_file: str, text: str | None = None) -> None:
        """Pi: plays audio_file. Laptop: may speak `text` with the system voice."""

    @abstractmethod
    def is_playing(self) -> bool: ...


class ButtonInput(Device):
    @abstractmethod
    def start(self, events: Queue) -> None:
        """Begin pushing Button events into the queue (non-blocking)."""

    @abstractmethod
    def stop(self) -> None: ...


class Microphone(Device):
    @abstractmethod
    def wait_and_record(self, stop, silence_s: float, max_s: float = 20.0,
                        start_timeout_s: float | None = None):
        """Block until someone speaks, record until `silence_s` of silence,
        return WAV bytes. Return None if `stop` (threading.Event) is set, if
        nobody started talking within `start_timeout_s`, or if the sound was
        too short to be speech."""


class Camera(Device):
    @abstractmethod
    def read(self):
        """Return one BGR frame (numpy array) or None if no frame is available."""

    def close(self) -> None:
        pass
