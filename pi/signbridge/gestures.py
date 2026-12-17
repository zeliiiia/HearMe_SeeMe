"""Sign reading with Google's pretrained MediaPipe Gesture Recognizer (no training).

Thumb up = YES, thumb down = NO, open palm = HELP, fist = PAIN, pointing up =
WATER, victory = TOILET. Holding the open palm for 3 s starts the emergency
alarm. A sign is accepted when the
same gesture wins most of the last frames, so a passing hand shape is ignored.

Model (one time, ~8 MB), from the pi folder:
    curl -Lo models/gesture_recognizer.task \
      https://storage.googleapis.com/mediapipe-models/gesture_recognizer/gesture_recognizer/float16/1/gesture_recognizer.task
"""
import sys
import threading
import time
from collections import Counter, deque

import cv2

from .pose_signs import features

MODEL_URL = ("https://storage.googleapis.com/mediapipe-models/gesture_recognizer/"
             "gesture_recognizer/float16/1/gesture_recognizer.task")

# MediaPipe gesture name -> phrase key. Other gestures are shown but not said.
GESTURES = {"Thumb_Up": "YES", "Thumb_Down": "NO", "Open_Palm": "HELP",
            "Closed_Fist": "PAIN", "Pointing_Up": "WATER", "Victory": "TOILET"}
EMERGENCY_KEY = "HELP"         # held this long -> emergency alarm
EMERGENCY_HOLD_S = 3.0
HOLD_GAP_S = 0.5               # a short drop-out does not reset the hold

# Words for the status line on the screen and in the terminal.
NAMES = {
    "YES": "YES", "NO": "NO", "HELP": "HELP", "PAIN": "PAIN", "WATER": "WATER",
    "TOILET": "TOILET", "NONE": "no sign",
    "Thumb_Up": "thumb up", "Thumb_Down": "thumb down", "Open_Palm": "open hand",
    "Closed_Fist": "fist", "Pointing_Up": "pointing up", "Victory": "victory",
    "ILoveYou": "I love you", "None": "hand, no sign",
}


def make_recognizer(model_path):
    import mediapipe as mp
    vision = mp.tasks.vision
    opts = vision.GestureRecognizerOptions(
        base_options=mp.tasks.BaseOptions(model_asset_path=str(model_path)),
        running_mode=vision.RunningMode.VIDEO,
        num_hands=1,
        # Lower than the defaults (0.5): at 50 cm - 1 m the hand is small
        # in the 320 x 240 image and would often be dropped.
        min_hand_detection_confidence=0.3,
        min_hand_presence_confidence=0.3,
        min_tracking_confidence=0.3)
    return mp, vision.GestureRecognizer.create_from_options(opts)


POSE_MIN = 0.55       # our classifier's probability needed for a frame to vote


class GestureListener:
    """Reads frames from `feed` in its own thread.

    on_sign(key, share)  a sign was accepted (share = winning frames / window)
    on_status(text)      what the camera sees changed (for the screen)
    on_emergency()       the open palm was held for EMERGENCY_HOLD_S
    """

    def __init__(self, feed, model_path, on_sign, on_status, on_emergency,
                 window=8, votes_needed=5, min_score=0.35, cooldown_s=0.4,
                 pose_model=None):
        self.feed = feed
        self.model_path = str(model_path)
        self.on_sign, self.on_status = on_sign, on_status
        self.on_emergency = on_emergency
        self.pose = pose_model           # our trained classifier, or None (Google names)
        self.window, self.votes_needed = window, votes_needed
        self.min_score, self.cooldown_s = min_score, cooldown_s
        self.last_hands = 0.0            # time a hand was last seen (sign mode timeout)
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()

    def stop(self):
        self._stop.set()

    def _make_recognizer(self):
        return make_recognizer(self.model_path)

    def _run(self):
        mp, recognizer = self._make_recognizer()
        recent = deque(maxlen=self.window)
        cooldown_until = 0.0
        last_ts = 0
        last_status = None
        frames, t0 = 0, time.monotonic()
        hold_start = hold_last = 0.0      # open palm held (emergency)
        hold_fired = False
        last_said = None                  # same sign again only after it changes
        pending_status, status_frames = None, 0
        seen, hands, stats_t = 0, 0, time.monotonic()

        while not self._stop.is_set():
            frame = self.feed.read()
            if frame is None:                      # sign mode is off
                recent.clear()
                last_status = None
                frames, t0 = 0, time.monotonic()
                hold_start, hold_fired = 0.0, False
                last_said = None              # a new sign session starts clean
                pending_status, status_frames = None, 0
                continue

            rgb = cv2.cvtColor(cv2.flip(frame, 1), cv2.COLOR_BGR2RGB)
            ts = max(int(time.monotonic() * 1000), last_ts + 1)
            last_ts = ts
            res = recognizer.recognize_for_video(
                mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb), ts)

            name, score, key = None, 0.0, None
            if res.hand_landmarks:
                self.last_hands = time.monotonic()
                if self.pose:
                    sign, score = self.pose.predict(
                        features(res.hand_landmarks[0], res.handedness[0][0].category_name))
                    name = sign
                    if sign != "NONE" and score >= POSE_MIN:
                        key = sign
                elif res.gestures:
                    top = res.gestures[0][0]
                    name, score = top.category_name, top.score
                    key = GESTURES.get(name) if score >= self.min_score else None
            recent.append(key)

            # Status line: only after 3 frames the same, so it does not flicker
            # (each change is a redraw on the Mega).
            if not name:
                status = "Looking for hands..."
            elif self.pose and key is None and name != "NONE":
                status = f"Not sure ({score:.0%})"   # seen, but below POSE_MIN: no action
            else:
                status = f"Seeing: {NAMES.get(name, name)}"
            status_frames = status_frames + 1 if status == pending_status else 1
            pending_status = status
            if status != last_status and status_frames >= 3:
                last_status = status
                self.on_status(status)

            seen += 1
            hands += bool(name)
            if time.monotonic() - stats_t >= 5:
                print(f"\n  [hand found in {hands}/{seen} frames]", flush=True)
                seen, hands, stats_t = 0, 0, time.monotonic()
            if key != last_said and not any(k == last_said for k in recent):
                last_said = None              # the sign changed or the hand left

            frames += 1
            fps = frames / max(time.monotonic() - t0, 1e-3)
            sys.stdout.write(f"\r  camera: {NAMES.get(name, '-') if name else '-':14s} "
                             f"{score:4.0%} | {fps:4.1f} img/s   ")
            sys.stdout.flush()

            now = time.monotonic()
            if key == EMERGENCY_KEY:
                if not hold_start or now - hold_last > HOLD_GAP_S:
                    hold_start, hold_fired = now, False
                hold_last = now
                if not hold_fired and now - hold_start >= EMERGENCY_HOLD_S:
                    hold_fired = True
                    print("\n-> open palm held: EMERGENCY", flush=True)
                    self.on_emergency()
            elif hold_start and now - hold_last > HOLD_GAP_S:
                hold_start, hold_fired = 0.0, False

            if now < cooldown_until:
                continue
            votes = Counter(k for k in recent if k)
            if votes:
                best, count = votes.most_common(1)[0]
                if count >= self.votes_needed and best != last_said:
                    print(f"\n-> sign {best} ({count}/{self.window} frames)", flush=True)
                    self.on_sign(best, count / self.window)
                    last_said = best
                    recent.clear()
                    cooldown_until = time.monotonic() + self.cooldown_s
