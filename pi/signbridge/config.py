"""Settings and the phrase table (phrase number -> text -> audio file)."""
import json
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Phrase:
    id: int
    key: str
    text: str
    audio: str


@dataclass(frozen=True)
class Settings:
    max_init_retries: int = 3        # flowchart fix: no infinite init loop
    sign_confidence: float = 0.60    # ExtraTrees vote share needed to accept a sign
    stt_timeout_s: float = 5.0       # used in step 2
    silence_end_s: float = 1.0       # used in step 2
    sign_window_s: float = 1.0       # how long we watch a sign once hands appear
    sign_start_frames: int = 4       # hands must be seen this many frames in a row (debounce)
    sign_cooldown_s: float = 1.5     # ignore the camera this long after a sign
    sign_release_wait_s: float = 3.0 # then wait for hands to leave (at most this long)


class PhraseBook:
    def __init__(self, path: Path):
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        self._by_key = {}
        self._by_id = {}
        for p in data["phrases"]:
            ph = Phrase(**p)
            self._by_key[ph.key] = ph
            self._by_id[ph.id] = ph

    def by_key(self, key: str) -> Phrase:
        return self._by_key[key]

    def by_id(self, pid: int) -> Phrase:
        return self._by_id[pid]

    def keys(self) -> list[str]:
        return list(self._by_key)
