# ASL and speech integration: current state

This is work in progress. Do not start `pi/hearme_runtime.py` as a service yet.

## Verified on the hardware

- The Mega firmware in `HearMe_SeeMe_main/HearMe_SeeMe_main.ino` was flashed and
  verified. The Pi sent `TEXT:How are you feeling?` and the Mega replied `TEXT_OK`.
- The ESP32-S3 is currently running the first `esp32/hearme_camera_audio` build.
  The Pi recognizes its integrated microphone and SPK output as a USB audio
  device named `HearMeSeeMe Audio`.
- After setting USB playback volume to 50/50 with `amixer`, the attached SPK
  audibly played the generated `I need help` phrase.
- MediaPipe hand tracking and faster-whisper `tiny.en` were installed on the Pi.
  The hand model loaded. Offline transcription returned `I need help.` for a
  generated audio sample.

## Not yet working or verified

- The Pi received no camera frame on `/dev/ttyAMA0` at 2 Mbaud, despite the
  reported crossed TX/RX wiring. The latest source adds USB CDC as another
  frame transport, but **that revision has not been flashed or tested**.
- A five-second recording through the ESP microphone yielded an inaccurate
  transcription (`Surround here.`); microphone level, timing and speech quality
  need a recorded-sample test.
- There are no recorded training examples or trained ASL model. The intended
  first vocabulary is YES, NO and HELP, plus an idle/non-sign class.
- The new Pi runtime has not been started on hardware. The old
  `hearme-preview.service` was stopped before the firmware change and remains
  stopped. The previous USB video preview cannot run with the current ESP
  audio firmware.
- The touchscreen REPEAT button's new listen/transcribe behavior has not been
  tested. The firmware now displays `LISTENING...` and emits `EVENT,REPEAT`.

## Next steps

1. Rebuild and flash the latest ESP firmware source, then verify its USB CDC
   serial device and request one JPEG frame. If USB CDC and USB audio cannot
   coexist on this board, diagnose the GPIO UART link or choose another camera
   transport. Keep the prior UVC firmware binaries in
   `~/HearMe_SeeMe/firmware/uvc/` on the Pi for restoration.
2. Record a known spoken phrase from the onboard microphone to a WAV file,
   check volume and clipping, then test offline transcription. Configure the
   USB playback volume on startup so the SPK stays audible after reboot.
3. Use `pi/collect_on_device.py` to gather varied examples of YES, NO, HELP
   and NONE from the real camera, with hands lowered between examples. Train
   with `pi/train_signs.py` and inspect per-class validation results. Test with
   a second signer before treating the model as usable.
4. Run `pi/hearme_runtime.py` manually. Verify short press starts preview,
   each accepted sign shows text and plays the matching phrase, HELP long press
   still raises the physical alarm, and REPEAT records and displays what was
   spoken. Fix the touchscreen calibration if REPEAT does not register.
5. Only after these hardware checks, replace the stopped preview service with
   a service for the integrated runtime and test a reboot.

The ESP32-S3 V1.1 Gravity `+` pin is a 3.3 V output. Keep it disconnected from
the Pi's 3.3 V output. TX/RX and GND may remain connected; power the ESP through
USB-C.
