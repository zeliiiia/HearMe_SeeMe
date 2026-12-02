"""Laptop runner.

  python main.py                                  # buttons only; 'd text' fakes the doctor
  python main.py --mic laptop --stt local         # + doctor speech (free, offline Whisper)
  python main.py --camera laptop --speak          # + ASL signs, and phrases spoken out loud
  python main.py --mic laptop --stt local --camera laptop --speak --verbose   # everything

Keys (+Enter): y n m h r = buttons, q = quit.
"""
import argparse
import logging
from pathlib import Path

from signbridge.app import App
from signbridge.config import PhraseBook, Settings
from signbridge.hal import build_hardware
from signbridge.stt import CloudTranscriber, FakeTranscriber, LocalTranscriber, has_internet

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--mic", choices=["null", "laptop"], default="null")
    ap.add_argument("--mic-device", type=int, default=None)
    ap.add_argument("--stt", choices=["none", "fake", "cloud", "local"], default="none")
    ap.add_argument("--camera", choices=["null", "laptop"], default="null")
    ap.add_argument("--camera-index", type=int, default=0)
    ap.add_argument("--signs-model", default="models/signs.joblib")
    ap.add_argument("--speak", action="store_true", help="say phrases out loud")
    ap.add_argument("--verbose", action="store_true", help="show sign guesses and confidence")
    args = ap.parse_args()
    logging.basicConfig(level=logging.WARNING)
    if args.verbose:
        logging.getLogger("signbridge").setLevel(logging.INFO)

    root = Path(__file__).parent
    cfg = Settings()
    if args.stt == "cloud":
        stt = CloudTranscriber(cfg.stt_timeout_s)
    elif args.stt == "local":
        stt = LocalTranscriber()
    elif args.stt == "fake":
        stt = FakeTranscriber()
    else:
        stt = None

    tracker = classifier = None
    if args.camera == "laptop":
        model = root / args.signs_model
        if not model.exists():
            print(f"No trained sign model at {model}.\n"
                  "Run  python collect_signs.py  then  python train_signs.py  first. "
                  "Continuing without signs.")
        else:
            from signbridge.signs import SignClassifier
            from signbridge.vision import HandTracker
            tracker = HandTracker(root / "models" / "hand_landmarker.task")
            classifier = SignClassifier.load(model)

    hw = build_hardware("mock", mic=args.mic, mic_device=args.mic_device,
                        camera=args.camera, camera_index=args.camera_index, speak=args.speak)
    app = App(hw, PhraseBook(root / "config" / "phrases.json"), cfg, stt=stt,
              check_online=has_internet if args.stt == "cloud" else (lambda: True),
              tracker=tracker, classifier=classifier)
    print("Keys: y n m h r, 'd <text>' = fake doctor speech, q = quit (Enter after each)")
    app.run()
