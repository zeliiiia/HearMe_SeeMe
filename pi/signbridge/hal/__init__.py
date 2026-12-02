from dataclasses import dataclass

from .base import Audio, ButtonInput, Camera, Led, Microphone, Screen, Vibration


@dataclass
class Hardware:
    screen: Screen
    led: Led
    vibration: Vibration
    audio: Audio
    buttons: ButtonInput
    mic: Microphone
    camera: Camera

    def all(self):
        return [self.screen, self.led, self.vibration, self.audio,
                self.buttons, self.mic, self.camera]


def build_hardware(kind: str = "mock", mic: str = "null", mic_device=None,
                   camera: str = "null", camera_index: int = 0,
                   speak: bool = False, **kw) -> Hardware:
    """kind: 'mock' (laptop; screen/LED/vibration print to the terminal).
    mic: 'null' | 'laptop'.  camera: 'null' | 'laptop'.  speak: say phrases out loud."""
    if kind != "mock":
        raise ValueError(f"Unknown hardware kind: {kind} (real Pi drivers come in step 5)")
    from .mock import (MockAudio, MockButtons, MockLed, MockScreen, MockVibration,
                       NullCamera, NullMic, SpokenAudio)
    if mic == "laptop":
        from .laptop_mic import LaptopMic
        microphone = LaptopMic(device=mic_device)
    else:
        microphone = NullMic()
    if camera == "laptop":
        from .camera import OpenCvCamera
        cam = OpenCvCamera(camera_index)
    else:
        cam = NullCamera()
    audio = SpokenAudio(**kw) if speak else MockAudio(**kw)
    return Hardware(MockScreen(), MockLed(), MockVibration(), audio,
                    MockButtons(), microphone, cam)
