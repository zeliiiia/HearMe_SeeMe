# ASL and speech integration: current state

This is work in progress. Do not start `pi/hearme_runtime.py` as a service yet.

## Sign recognition: WORK IN PROGRESS (2026-12-09)

Working on the hardware:
- Camera frames now reach the Pi over the ESP's **USB-C cable** (USB CDC),
  which also carries the audio. `pi/uart_camera.py` finds the ESP by
  `/dev/serial/by-id/usb-*HearMeSeeMe*` and only falls back to `/dev/ttyAMA0`.
  `python3 camera_check.py`: PONG, ~28 fps, hand found in 92% of frames.
- The GPIO UART link (`/dev/ttyAMA0`) never answered at any baud rate,
  probably wiring. Not needed while USB works. Baud lowered to 921600.
- ESP firmware is flashed from the Pi with `arduino-cli` (board settings at the
  top of the `.ino`). Hold BOOT, press RST, release BOOT, then upload.
- The old `hearme-preview` user service was disabled on the Pi.

Not good enough yet:
- Recorded movement signs in `pi/data/signs/` (YES 44, NO/HELP/NONE 60 each).
  Cross-validated accuracy: 72% with the SVM, 78% with ExtraTrees. Live
  confidence is mostly 30-60%; NO and HELP sometimes reach 65-83%.
- Main cause: MediaPipe loses the moving hand in 30-45% of the frames of a
  sign window, and windows are only ~1 s (~14 frames). Left/right hand
  labels also swap.
- The ESP dropped off USB twice during tests (13:58, 14:32); check the cable.

Tools added:
- `pi/sign_test.py`: trains ExtraTrees at startup and shows each guess on the
  Mega screen (>= 60% and not NONE), with a live status line in the terminal.
- `pi/live_view.py`: browser view of the camera with hand points
  (`http://hearme-pi.local:8000`).
- `pi/collect_on_device.py --fast`: shorter pauses between examples.

Next ideas: light from the front, 50-80 cm from the camera, a 1.5 s window,
switch the runtime model to ExtraTrees, or use held hand shapes (per-frame
vote) instead of movements.

## Verified on the hardware

- An earlier revision of the Mega firmware was flashed and verified: the Pi sent
  `TEXT:How are you feeling?` and the Mega replied `TEXT_OK`.
- The ESP32-S3 is running the first `esp32/hearme_camera_audio` build. The Pi
  recognizes its integrated microphone and SPK output as a USB audio device
  named `HearMeSeeMe Audio`.
- After setting USB playback volume to 50/50 with `amixer`, the attached SPK
  audibly played the generated `I need help` phrase.
- MediaPipe hand tracking and faster-whisper `tiny.en` were installed on the Pi.
  The hand model loaded. Offline transcription returned `I need help.` for a
  generated audio sample.

## Changed since, not yet flashed or tested

- **Mega firmware**: the emergency alarm now stays on until a second long press
  or a touch on the screen; text from the Pi is kept during an emergency or the
  sign screen and shown afterwards; the screen has four buttons (YES, NO, LISTEN,
  REPEAT); the camera preview was removed (the camera is only used to read signs).
- **Pi runtime**: no more frames to the Mega; three camera errors in a row close
  sign mode and show `Camera not available`; YES/NO touches are spoken; LISTEN
  records until the doctor stops talking; REPEAT repeats the last phrase or
  doctor text; the speech model is loaded once at startup.
- **Round 2**: sign mode stays on after a sign (new `SIGN:` command draws the
  phrase on the sign screen) and closes after 60 s without hands; text screens
  have their own state with a BACK button and word-wrapped size 2 text; the
  sign screen ignores touches; the startup button check now fails if the
  button is pressed or stuck; serial lines are read without blocking; the
  phrase list is YES, NO and HELP, with their WAV paths in `phrases.json`.
- The touch areas of the buttons (and BACK) use the provisional calibration
  (`TS_MINX`... in the firmware); check that each button registers.
- `pi/requirements.txt` lists the packages without versions: run `pip freeze`
  on the Pi and pin them.

## Not yet working or verified

- The Pi received no camera frame on `/dev/ttyAMA0` at 2 Mbaud, despite the
  reported crossed TX/RX wiring. The latest ESP source adds USB CDC as another
  frame transport, but **that revision has not been flashed or tested**.
  To diagnose the UART: send `P` and expect `PONG`, try a lower baud rate first,
  check `dtparam=uart0=on` and that no serial console uses `ttyAMA0` (on the
  Pi 5 the debug port is `ttyAMA10`).
- A five-second recording through the ESP microphone yielded an inaccurate
  transcription (`Surround here.`). LISTEN now waits for speech and stops on
  silence, but the microphone level (`MIC_GAIN = 6` on the ESP may clip) still
  needs a recorded-sample test.
- There are no recorded training examples or trained ASL model. The intended
  first vocabulary is YES, NO and HELP, plus an idle/non-sign class.
- The Pi runtime has not been started on hardware.

## Next steps

1. Flash the new Mega firmware and check every screen: main screen buttons,
   sign screen (send `SIGN:Yes` from a serial monitor), text screen and BACK
   (send `TEXT:Hello`), emergency on/off with the button and with a touch.
2. Rebuild and flash the latest ESP firmware source, then verify its USB CDC
   serial device and request one JPEG frame. If USB CDC and USB audio cannot
   coexist on this board, diagnose the GPIO UART link (see above) or choose
   another camera transport.
3. Record a known spoken phrase from the onboard microphone to a WAV file,
   check volume and clipping (if the peaks hit the maximum, lower `MIC_GAIN`
   on the ESP from 6 to 3 or 4), then test offline transcription. Configure the
   USB playback volume on startup so the SPK stays audible after reboot.
4. Use `pi/collect_on_device.py` to gather varied examples of YES, NO, HELP
   and NONE from the real camera, with hands lowered between examples. Train
   with `pi/train_signs.py` and inspect per-class validation results. Test with
   a second signer before treating the model as usable.
5. Run `pi/hearme_runtime.py` manually and go through the table in the README.
6. Only after these hardware checks, add a systemd service for the runtime
   (`loginctl enable-linger` so it starts without a login) and test a reboot.

The ESP32-S3 V1.1 Gravity `+` pin is a 3.3 V output. Keep it disconnected from
the Pi's 3.3 V output. TX/RX and GND may remain connected; power the ESP through
USB-C.
