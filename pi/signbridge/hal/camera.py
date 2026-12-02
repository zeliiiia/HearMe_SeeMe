"""Webcam via OpenCV. On the Pi we'll add a Picamera2 version with the same interface."""
import time

from .base import Camera


class OpenCvCamera(Camera):
    name = "camera"

    def __init__(self, index: int = 0, width: int = 640, height: int = 480):
        self.index, self.width, self.height = index, width, height
        self._cap = None

    def _open(self):
        import cv2
        cap = cv2.VideoCapture(self.index)
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        return cap

    def check(self) -> bool:
        try:
            self._cap = self._open()
            for _ in range(30):                  # cameras need a moment to warm up
                ok, _frame = self._cap.read()
                if ok:
                    return True
                time.sleep(0.1)
            print("[camera check failed] opened but no frames (permission? wrong --camera-index?)")
            return False
        except Exception as e:
            print(f"[camera check failed] {type(e).__name__}: {e}")
            return False

    def read(self):
        ok, frame = self._cap.read()
        return frame if ok else None

    def close(self):
        if self._cap is not None:
            self._cap.release()
