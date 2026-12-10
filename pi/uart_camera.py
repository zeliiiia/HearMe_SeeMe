"""Read JPEG frames from the DFR1154 camera (ESP32-S3 AI Camera V1.1).

Firmware protocol: send F; receive FRM + little-endian uint32 length + JPEG.
Send P; receive PONG.

The same protocol works over two transports:
  - USB CDC (preferred): the ESP's USB-C cable, which already carries the
    microphone and speaker. Shows up as /dev/serial/by-id/usb-*HearMeSeeMe*.
  - GPIO UART (fallback): ESP GPIO43/44 -> Pi /dev/ttyAMA0 at 921600 baud (HEARME_CAMERA_BAUD).

Set HEARME_CAMERA_PORT to force a port (for example /dev/ttyAMA0).
"""
import glob
import os
import struct
import time

import cv2
import numpy as np
import serial

ESP_USB_GLOB = "/dev/serial/by-id/usb-*HearMeSeeMe*"
UART_PATH = "/dev/ttyAMA0"
UART_BAUD = int(os.environ.get("HEARME_CAMERA_BAUD", "921600"))  # must match the ESP firmware


def find_camera_port() -> str:
    forced = os.environ.get("HEARME_CAMERA_PORT")
    if forced:
        return forced
    usb = sorted(glob.glob(ESP_USB_GLOB))
    if usb:
        return usb[0]
    return UART_PATH


class UartCamera:
    def __init__(self, path=None, baudrate=UART_BAUD):
        self.path = path or find_camera_port()
        self.port = serial.Serial(self.path, baudrate, timeout=2, write_timeout=2)
        time.sleep(0.2)
        self.port.reset_input_buffer()

    def ping(self) -> bool:
        self.port.reset_input_buffer()
        self.port.write(b"P")
        return self.port.read(4) == b"PONG"

    def read_jpeg(self, attempts=3) -> bytes:
        """Retry after leftovers of an earlier frame (e.g. a killed previous run)."""
        for attempt in range(attempts):
            try:
                return self._read_jpeg_once()
            except RuntimeError:
                if attempt == attempts - 1:
                    raise
                time.sleep(0.2)          # let the ESP finish sending the old frame
                self.port.reset_input_buffer()

    def _read_jpeg_once(self) -> bytes:
        self.port.reset_input_buffer()
        self.port.write(b"F")
        header = self.port.read(7)
        if len(header) != 7 or header[:3] != b"FRM":
            raise RuntimeError(f"Camera on {self.path} did not return frame header: {header!r}")
        length = struct.unpack("<I", header[3:])[0]
        if not 100 <= length <= 200_000:
            raise RuntimeError(f"Invalid JPEG size: {length}")
        data = self.port.read(length)
        if len(data) != length:
            raise RuntimeError(f"Incomplete JPEG: {len(data)}/{length} bytes")
        return data

    def read(self):
        frame = cv2.imdecode(np.frombuffer(self.read_jpeg(), np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError("Invalid JPEG from camera")
        return frame

    def close(self):
        self.port.close()
