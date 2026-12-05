# HearMe_SeeMe

Portable communication device for patients who cannot speak: the patient signs
(ASL) or touches a button and the device says the phrase out loud; the doctor
speaks and the device shows the words on the screen.

## How the device works

| Action | What happens |
|---|---|
| **Short press** of the button | Sign language mode: the screen shows `SIGN NOW` and the Pi reads YES / NO / HELP signs from the camera. Each recognised sign is shown (`You said: ...`) and said out loud, and the mode **stays on** for the next sign. |
| Short press again | Leaves sign language mode. It also closes by itself after **60 s without hands** in front of the camera. |
| **Long press** (1.5 s) | Emergency: buzzer, vibration and flashing red LED. The alarm **keeps going** after the button is released. |
| Long press again, or **touch the screen** | Stops the emergency. |
| Touch **YES** / **NO** | Shows the phrase and says it out loud. |
| Touch **LISTEN** | Records the doctor until they stop talking (waits up to 8 s for them to start, at most 15 s) and shows the text. |
| Touch **REPEAT** | Repeats the last thing: the patient's last phrase (shown and said again) or the doctor's last text (shown again). |
| Touch **BACK** (on a text screen) | Returns to the main screen. |

The touch buttons work only on the main screen. A text screen (doctor speech,
a phrase or a notice) has only BACK; the sign screen has no touch buttons.

The **HELP sign** only says "I need help". The emergency alarm starts only with
the long press of the physical button, so a misread sign can never set it off.

The camera is only an input for sign recognition: nothing from it is shown on
the screen.

Text that arrives during an emergency, or while the patient is signing, is not
lost: it is shown when that mode ends (on the sign screen a footer says
`New message: press button to read`).

The phrases are listed in `pi/config/phrases.json` (for now YES, NO and HELP).
To add one: add it there with its WAV in `pi/audio/`, then record examples of
the sign and retrain.

The emergency alarm is handled by the Mega alone, so it works even if the Pi
is off or its program has stopped.

## Hardware

- Arduino MEGA 2560 with an ILI9341 TFT touchscreen (MCUFRIEND / WPSH412)
- RGB LED, buzzer, vibration motor and push-button modules
- Raspberry Pi 5
- DFRobot ESP32-S3 AI Camera V1.1 (DFR1154): OV3660 camera, microphone and speaker

Connect the Mega and the ESP32-S3 to the Pi with USB data cables. The ESP sends
camera frames to the Pi over its GPIO43/44 UART (`/dev/ttyAMA0`) and works as a
USB sound card (`HearMeSeeMe Audio`) for the microphone and speaker.

**Do not connect the ESP32-S3 V1.1 Gravity `+` pin to the Pi's 3.3 V output**:
that pin is also a 3.3 V output. TX/RX and GND may stay connected; power the
ESP through its USB-C port.

## Code

| Path | What it is |
|---|---|
| `HearMe_SeeMe_main/` | Mega firmware: screens, button, touch, emergency alarm, serial link to the Pi |
| `esp32/hearme_camera_audio/` | ESP32-S3 firmware: JPEG frames on request + USB audio |
| `pi/hearme_runtime.py` | Program that runs on the Pi with the real hardware |
| `pi/mega_link.py` | Serial helpers for the Mega |
| `pi/collect_on_device.py`, `pi/train_signs.py` | Record sign examples on the device and train the classifier |
| `pi/main.py`, `pi/collect_signs.py` | Laptop version (keyboard instead of buttons, webcam) for development |
| `Test/` | Small sketches that test each module on its own |

## Running on the Pi

Setup, once and with internet (the hand model is not in the repository, so the
device does not need the network on the day of the demo):

```bash
cd ~/HearMe_SeeMe/pi
pip install -r requirements.txt
python3 -c "from signbridge.vision import ensure_model; ensure_model('models/hand_landmarker.task')"
```

The recorded sign examples (`pi/data/signs/`) and the trained classifier
(`pi/models/signs.joblib`) are committed, so everyone uses the same model.
Train on the Pi itself: a model trained with another scikit-learn version may
not load.

```bash
python3 collect_on_device.py        # record YES / NO / HELP / NONE examples
python3 train_signs.py              # -> models/signs.joblib
python3 hearme_runtime.py           # keep the room quiet for the first seconds
```

The runtime has not been installed as a service yet; see
[NEXT_STEPS.md](NEXT_STEPS.md) for what is verified on the hardware and what is not.

## Test sketches

| Folder | Description |
|---|---|
| 01_Screen | TFT touchscreen test |
| 02_Led | RGB LED test |
| 03_Buzzer | Buzzer test |
| 04_Motor | Vibration motor test |
| 05_Help_Button | Help button alarm system |
| 06_Test_Logic | Integrated logic test |
