"""Events that flow into the main loop from every input path."""
from dataclasses import dataclass
from enum import Enum, auto
from typing import Any


class EventType(Enum):
    BUTTON = auto()   # payload: Button
    SIGN = auto()          # payload: (phrase key, confidence)
    SIGN_ERROR = auto()    # payload: 'not_understood'
    SPEECH = auto()        # payload: transcribed doctor text (str)
    SPEECH_ERROR = auto()  # payload: 'no_connection' | 'no_text'
    QUIT = auto()


class Button(Enum):
    YES = "YES"
    NO = "NO"
    HELP = "HELP"
    REPEAT = "REPEAT"


@dataclass
class Event:
    type: EventType
    payload: Any = None
