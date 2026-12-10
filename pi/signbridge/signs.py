"""Sign path: 'hands in front of camera' -> collect ~1 s -> classify -> confidence check."""
import logging
import threading
import time
from pathlib import Path
from queue import Queue

import numpy as np

from .events import Event, EventType
from .vision import FEATURE_DIM

log = logging.getLogger(__name__)
IDLE_LABEL = "NONE"      # optional class: hands moving but NOT signing
MAX_FRAME_GAP_S = 0.5    # a longer pause between frames breaks a sign window


# ---------------- features ----------------
def resample(seq: np.ndarray, t: int = 16) -> np.ndarray:
    """(n, D) -> (t, D) by linear interpolation, so fast and slow signers look alike."""
    seq = np.asarray(seq, dtype=np.float32)
    n = len(seq)
    if n == 1:
        return np.repeat(seq, t, axis=0)
    pos = np.linspace(0, n - 1, t)
    lo = np.floor(pos).astype(int)
    hi = np.minimum(lo + 1, n - 1)
    frac = (pos - lo)[:, None]
    return seq[lo] * (1 - frac) + seq[hi] * frac


def vectorize(seq: np.ndarray, t: int = 16) -> np.ndarray:
    return resample(seq, t).reshape(-1)


# ---------------- classifier ----------------
def make_model():
    # ExtraTrees: 77% vs 72% for the SVM on the recorded signs (cross-validated),
    # and its vote shares work directly as confidence.
    from sklearn.ensemble import ExtraTreesClassifier
    return ExtraTreesClassifier(n_estimators=600, random_state=0, n_jobs=-1)


MIN_VISIBLE = 0.6   # a sign window needs a hand in at least 60% of its frames


def visibility(seq) -> float:
    """Share of frames in a window where a hand was detected."""
    seq = np.asarray(seq)
    return float((np.abs(seq).sum(1) > 0).mean())


class SignClassifier:
    def __init__(self, pipeline):
        self.pipeline = pipeline

    @classmethod
    def train(cls, sequences, labels):
        X = np.stack([vectorize(s) for s in sequences])
        pipe = make_model()
        pipe.fit(X, labels)
        return cls(pipe)

    def predict(self, seq):
        """Return (label, confidence 0..1)."""
        proba = self.pipeline.predict_proba(vectorize(seq)[None])[0]
        i = int(np.argmax(proba))
        return str(self.pipeline.classes_[i]), float(proba[i])

    def save(self, path):
        import joblib
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        joblib.dump(self.pipeline, path)

    @classmethod
    def load(cls, path):
        import joblib
        return cls(joblib.load(path))


# ---------------- capturing one sign window ----------------
class SignCapturer:
    """Used by BOTH the live app and the data-collection script, so training data
    is captured exactly the way live signs are."""

    def __init__(self, camera, tracker, stop: threading.Event, settings,
                 clock=time.monotonic, on_frame=None):
        self.camera, self.tracker, self.stop, self.cfg = camera, tracker, stop, settings
        self.clock, self.on_frame = clock, on_frame
        self.phase = "waiting"
        self._cooldown_until = 0.0
        self._release_deadline = 0.0
        self._released = True
        self.last_hands = 0.0      # clock() of the last frame with hands (idle timeout)

    def _frame(self):
        frame = self.camera.read()
        if frame is None:
            time.sleep(0.01)
            return None
        now = self.clock()
        res = self.tracker.process(frame)
        if res is not None:
            self.last_hands = now
        if self.on_frame:
            self.on_frame(frame, res, self.phase)
        return now, res

    def next_window(self):
        """Block until hands appear (debounced), then return (n_frames, 130) or None if stopped."""
        self.phase = "waiting"
        streak = []
        while not self.stop.is_set():
            got = self._frame()
            if got is None:
                continue
            now, res = got
            if now < self._cooldown_until:           # just finished a sign: ignore
                streak = []
                continue
            if res is None:
                self._released = True                # hands left the picture
                streak = []
                continue
            if not self._released and now < self._release_deadline:
                continue                             # same hands still up: wait for them to leave
            if streak and now - streak[-1][0] > MAX_FRAME_GAP_S:
                streak = []                          # camera was paused: start over
            streak.append((now, res.features))
            if len(streak) >= self.cfg.sign_start_frames:
                seq = self._collect(streak)
                if seq is not None:
                    return seq
                streak = []                          # window broken by a pause: wait again
        return None

    def _collect(self, streak):
        """Record the rest of the window. None if stopped or if the camera paused
        (e.g. sign mode closed mid-window), so old and new frames never mix."""
        self.phase = "recording"
        t0 = streak[0][0]
        now = streak[-1][0]
        feats = [f for _, f in streak]
        while now - t0 < self.cfg.sign_window_s:
            if self.stop.is_set():
                return None
            got = self._frame()
            if got is None:
                continue
            last, (now, res) = now, got
            if now - last > MAX_FRAME_GAP_S:
                self.phase = "waiting"
                return None
            feats.append(res.features if res else np.zeros(FEATURE_DIM, np.float32))
        self._cooldown_until = now + self.cfg.sign_cooldown_s
        self._release_deadline = self._cooldown_until + self.cfg.sign_release_wait_s
        self._released = False
        self.phase = "waiting"
        return np.stack(feats)


# ---------------- live listener thread ----------------
class SignListener:
    def __init__(self, camera, tracker, classifier, events: Queue, settings,
                 clock=time.monotonic):
        self.classifier, self.events, self.cfg = classifier, events, settings
        self._stop = threading.Event()
        self.capturer = SignCapturer(camera, tracker, self._stop, settings, clock)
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
                log.exception("sign loop error")
                time.sleep(1)

    def step(self):
        seq = self.capturer.next_window()
        if seq is None:
            return
        if visibility(seq) < MIN_VISIBLE:      # hand mostly lost: do not guess
            log.info("sign window ignored: hand visible in %.0f%% of frames",
                     visibility(seq) * 100)
            self.events.put(Event(EventType.SIGN_ERROR, "not_understood"))
            return
        label, conf = self.classifier.predict(seq)
        log.info("sign guess: %s (%.0f%%)", label, conf * 100)
        if conf >= self.cfg.sign_confidence:
            if label != IDLE_LABEL:
                self.events.put(Event(EventType.SIGN, (label, conf)))
            # confident idle movement: stay quiet
        else:
            self.events.put(Event(EventType.SIGN_ERROR, "not_understood"))
