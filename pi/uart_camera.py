"""Read JPEG frames from the DFR1154 camera over Pi GPIO UART.

Firmware protocol: send F; receive FRM + little-endian uint32 length + JPEG.
The USB connection remains available for microphone and speaker audio.
"""
import struct

import cv2
import numpy as np
import serial


class UartCamera:
    def __init__(self, path="/dev/ttyAMA0", baudrate=2_000_000):
        self.port = serial.Serial(path, baudrate, timeout=2, write_timeout=2)

    def read(self):
        self.port.reset_input_buffer()
        self.port.write(b"F")
        header = self.port.read(7)
        if len(header) != 7 or header[:3] != b"FRM":
            raise RuntimeError(f"Camera UART did not return frame header: {header!r}")
        length = struct.unpack("<I", header[3:])[0]
        if not 100 <= length <= 100_000:
            raise RuntimeError(f"Invalid JPEG size: {length}")
        data = self.port.read(length)
        if len(data) != length:
            raise RuntimeError(f"Incomplete JPEG: {len(data)}/{length} bytes")
        frame = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_COLOR)
        if frame is None:
            raise RuntimeError("Invalid JPEG from camera UART")
        return frame

    def close(self):
        self.port.close()
