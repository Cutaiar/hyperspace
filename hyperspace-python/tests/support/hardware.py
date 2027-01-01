"""The source programs of this computer's hardware, run for real over hardware that is made up: each
function is a program's `main` with its library's place taken. Run as
``python -c "from support import hardware; hardware.kinects()" --dir …``."""

from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace as NS

import numpy as np

from hyperspace import audiosource, kinectsource, kinectspec, usbbus


class Sensor:
    """A Kinect whose depth is, in every pixel, 1000 mm and the number of its picture; its colour, one
    in two, the same number. It takes the LED's request and a change of video, and no other."""

    def __init__(self, o):
        self.o, self.focal, self.n, self.led = o, 575.0, 0, ""

    def open(self) -> None:
        if self.o.index:
            raise kinectspec.Fault("another app holds the Kinect")

    def read(self):
        time.sleep(0.01)
        self.n += 1
        depth = np.full((kinectspec.H, kinectspec.W), 1000 + self.n % 1000, np.uint16)
        color = np.full((kinectspec.H, kinectspec.W, 3), self.n % 250, np.uint8) if self.o.colors else None
        return depth, color

    def apply(self, kind, value) -> str:
        if kind == "led":
            self.led = str(value)
            return ""
        return f"{kind}: not one of mine"

    def poll(self, now) -> None:
        pass

    def info(self) -> dict:
        return {"model": "made up", "led": self.led, "frames": {"depth": self.n, "video": 0}, "restarts": 0,
                "accel": (0.0, 9.8, 0.0), "can": {"led": ""}, "video": self.o.video}

    def close(self) -> None:
        pass


def kinects() -> None:
    camera = NS(idVendor=kinectspec.USB_VENDOR, idProduct=kinectspec.USB_CAMERA)
    usbbus.units = lambda: [camera, camera]
    kinectsource._sensor = lambda kind: (Sensor, kinectspec.Options)
    sys.exit(kinectsource.main(sys.argv[1:]))


class Stream:
    """An input of two channels: a ramp on the first, its negative on the second, in real time."""

    active = True

    def __init__(self, *, device, channels, samplerate, callback):
        self.channels, self.rate, self.callback = channels, samplerate, callback
        self.over = threading.Event()

    def start(self) -> None:
        threading.Thread(target=self.play, daemon=True).start()

    def play(self) -> None:
        n, size = 0, 480
        while not self.over.wait(size / self.rate):
            x = (np.arange(n, n + size) % 4096).astype(np.float32)
            self.callback(np.stack([x, -x], axis=1)[:, :self.channels], size, None, None)
            n += size

    def stop(self) -> None:
        self.over.set()

    close = stop


def sounds() -> None:
    audiosource.sd = NS(query_devices=lambda: [{"name": "Made Up 2ch", "max_input_channels": 2},
                                               {"name": "Speakers", "max_input_channels": 0}],
                        InputStream=Stream, _terminate=lambda: None, _initialize=lambda: None)
    sys.exit(audiosource.main(sys.argv[1:]))


def hands() -> None:
    """`leapsource` with a made-up tracking service: two hands, a frame every 5 ms."""
    import fake_hands

    from hyperspace import leapsource
    from support.hands_leap import FakeLeap
    fake = sys.modules["leap"] = FakeLeap()

    def play() -> None:
        while True:
            time.sleep(0.005)
            for conn in fake.connections:
                conn.fire("on_tracking_event", NS(hands=[fake_hands.hand("left"), fake_hands.hand("right")]))
    threading.Thread(target=play, daemon=True).start()
    sys.exit(leapsource.main(sys.argv[1:]))
