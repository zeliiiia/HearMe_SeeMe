"""Debug view: what the camera sees, the detected hand points and the sign guess.

Stop hearme_runtime.py first (both need the camera). Then on the Pi:
    python3 live_view.py
and open http://hearme-pi.local:8000 in a browser on the same network.
"""
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cv2

from signbridge.config import Settings
from signbridge.signs import SignCapturer, SignClassifier
from signbridge.vision import HandTracker
from uart_camera import UartCamera

ROOT = Path(__file__).parent
PORT = 8000

lock = threading.Lock()
latest_jpeg = b""
last_guess = "-"
history = []


def annotate(frame, res, phase):
    global latest_jpeg
    view = cv2.flip(frame, 1)                      # same selfie view the tracker uses
    h, w = view.shape[:2]
    if res is not None:
        for x, y in res.points:
            cv2.circle(view, (int(x * w), int(y * h)), 3, (0, 255, 0), -1)
    colour = (0, 0, 255) if phase == "recording" else (255, 255, 255)
    cv2.putText(view, "HAND" if res else "no hand", (5, 18),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0) if res else (0, 0, 255), 1)
    cv2.putText(view, phase.upper(), (5, 36), cv2.FONT_HERSHEY_SIMPLEX, 0.5, colour, 1)
    with lock:
        guess = last_guess
    cv2.putText(view, guess, (5, h - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (0, 255, 255), 2)
    ok, buf = cv2.imencode(".jpg", view)
    if ok:
        with lock:
            latest_jpeg = buf.tobytes()


PAGE = b"""<!doctype html><meta charset=utf-8><title>HearMe camera</title>
<style>body{background:#111;color:#eee;font-family:sans-serif;text-align:center}
img{width:640px;max-width:95vw;image-rendering:pixelated;border:1px solid #444}</style>
<h2>HearMe SeeMe - camera</h2><img src=/stream>
<p>Green dots = detected hand. RECORDING = a sign is being captured.</p>
<pre id=h></pre><script>
setInterval(()=>fetch('/guesses').then(r=>r.text()).then(t=>h.textContent=t),500)
</script>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/stream":
            self.send_response(200)
            self.send_header("Content-Type", "multipart/x-mixed-replace; boundary=f")
            self.end_headers()
            try:
                while True:
                    with lock:
                        jpg = latest_jpeg
                    if jpg:
                        self.wfile.write(b"--f\r\nContent-Type: image/jpeg\r\n\r\n" + jpg + b"\r\n")
                    time.sleep(0.07)
            except (BrokenPipeError, ConnectionResetError):
                return
        body = PAGE
        ctype = "text/html"
        if self.path == "/guesses":
            with lock:
                body = "\n".join(reversed(history[-15:])).encode()
            ctype = "text/plain"
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.end_headers()
        self.wfile.write(body)


class ReconnectingCamera:
    """Reopens the ESP port if it resets or drops off USB, instead of crashing."""

    def __init__(self):
        self.camera = None

    def read(self):
        try:
            if self.camera is None:
                self.camera = UartCamera()
                print(f"Camera on {self.camera.path}", flush=True)
            return self.camera.read()
        except Exception as exc:
            print(f"Camera error, retrying: {exc}", flush=True)
            self.close()
            time.sleep(1)
            return None

    def close(self):
        if self.camera is not None:
            try:
                self.camera.close()
            except Exception:
                pass
            self.camera = None


def main():
    global last_guess
    settings = Settings()
    tracker = HandTracker(ROOT / "models" / "hand_landmarker.task")
    classifier = SignClassifier.load(ROOT / "models" / "signs.joblib")
    camera = ReconnectingCamera()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"Open http://hearme-pi.local:{PORT}", flush=True)
    cap = SignCapturer(camera, tracker, threading.Event(), settings, on_frame=annotate)
    try:
        while True:
            seq = cap.next_window()
            if seq is None:
                break
            label, conf = classifier.predict(seq)
            accepted = conf >= settings.sign_confidence and label != "NONE"
            text = f"{label} {conf:.0%}" + ("  -> SAID" if accepted else "  (ignored)")
            print(text, flush=True)
            with lock:
                last_guess = text
                history.append(time.strftime("%H:%M:%S ") + text)
    finally:
        camera.close()
        server.shutdown()


if __name__ == "__main__":
    main()
