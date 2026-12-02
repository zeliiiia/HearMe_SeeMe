# HearMe_SeeMe

Arduino development and testing project.

## Test sketches

| Folder | Description |
|---|---|
| 01_Screen | TFT touchscreen test |
| 02_Led | RGB LED test |
| 03_Buzzer | Buzzer test |
| 04_Motor | Vibration motor test |
| 05_Help_Button | Help button alarm system |
| 06_Test_Logic | Integrated logic test |

## Hardware

- Arduino MEGA 2560
- TFT touchscreen
- RGB LED module
- Buzzer module
- Vibration motor module
- Push-button module

## Raspberry Pi camera preview (previously tested)

The ESP32-S3 AI Camera V1.1 uses DFRobot's USBWebCamera (OV3660) firmware and
appears on the Raspberry Pi 5 as `ESP UVC Device` (`/dev/video0`). The Pi runs
[`pi/preview_bridge.py`](pi/preview_bridge.py), converts each camera frame to
160x120 RGB565, and sends it to the Arduino Mega over USB serial at 1,000,000
baud. The Mega draws the image on its ILI9341 touchscreen.

- Short press on the Mega button: start or stop the live preview.
- Long press: retain the emergency buzzer, vibration, and red LED behaviour.
- The tested preview rate is about one frame per second on this Mega/TFT setup.

Connect both boards to the Pi using USB data cables. The ESP32-S3 may keep its
3.3 V UART TX/RX and GND wires connected, but **do not connect the V1.1
Gravity `+` pin to the Pi's 3.3 V output**: the board's `+` pin is also a 3.3 V
output. Power the ESP32-S3 through its USB-C port.

On the Pi, `pi/hearme-preview.service` is installed as the `hearme` user's
systemd service. It starts when that user logs in and retries after a failure.
If setting up another Pi with the repository at `/home/hearme/HearMe_SeeMe`,
install the service with:

```bash
mkdir -p ~/.config/systemd/user
cp pi/hearme-preview.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now hearme-preview.service
```

Check it with:

```bash
systemctl --user status hearme-preview.service
```

The UVC preview above was tested, but is not the firmware currently running on
the ESP32-S3. See [NEXT_STEPS.md](NEXT_STEPS.md) for the current integration
state and the remaining work.
