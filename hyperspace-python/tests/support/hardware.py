"""The source programs of this computer's hardware, run for real over hardware that is made up: each
function is a program's `main` with its library's place taken. Run as
``python -c "from support import hardware; hardware.kinects()" --dir …``."""

from __future__ import annotations

import sys
import threading
import time
from pathlib import Path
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


def pads() -> None:
    """`padsource` with two pads of its own, both with A held: GLFW's joystick 0, and a DualSense by hidapi."""
    from hyperspace import padsource, padwire
    from hyperspace.pads import hid
    from support.pads_hid import EDGE, FakeDev
    from support.pads_sony import usb_report

    class Dev(FakeDev):
        def read(self, n, timeout=0):
            time.sleep(timeout / 1000 and 0.004)
            return list(usb_report(p7=0x28)) if timeout > 1 else []

    g = padwire.glfw
    padwire.start_glfw = lambda: ""
    g.poll_events = g.terminate = lambda: None
    g.joystick_present = lambda j: j == 0
    g.get_joystick_name, g.get_joystick_guid = lambda j: b"Xbox", lambda j: b"030000005e040000130b000009050000"
    g.get_joystick_buttons = lambda j: ([1] + [0] * 15, 16)
    g.get_joystick_hats, g.get_joystick_axes = lambda j: ([0], 1), lambda j: ([0.0] * 4 + [-1.0, -1.0], 6)
    usbbus.units = list
    hid.available, hid.pad_devices = lambda: True, lambda enumerate_=None: [EDGE]
    hid.open_path = lambda path, shared: Dev()
    sys.exit(padsource.main(sys.argv[1:]))


def rekordbox() -> None:
    """`rekordboxsource` with a deck at 120 playing, its beat 0 where the monotonic clock's 0 is."""
    from hyperspace import rekordboxsource
    rekordboxsource.RekordboxSource.__init__.__defaults__ = (
        lambda: NS(poll=lambda _t: (120.0, time.perf_counter() * 2), words=lambda: "Deck 1 · 120.00", found=True,
                   close=lambda: None),)
    sys.exit(rekordboxsource.main(sys.argv[1:]))


def syphon_out() -> None:
    """`syphonsink` with servers that write down what they were told, beside the engine's folder."""
    from hyperspace import syphonsink
    told = Path(sys.argv[sys.argv.index("--dir") + 1]).parent / "told"

    def server(name: str) -> NS:
        def say(what: str) -> None:
            with told.open("a") as f:
                f.write(f"{what}\n")
        return NS(surface=lambda w, h: 7, publish=lambda: say(name), stop=lambda: say("stopped"))
    syphonsink.Sink.__init__.__defaults__ = (server,)
    syphonsink.run_loop = lambda: None
    sys.exit(syphonsink.main(sys.argv[1:]))


def cameras() -> None:
    """`camerasource` with two cameras: one of 1920 by 1080, one of 8 by 6."""
    from hyperspace import camerasource

    class Reader:
        def __init__(self, w: int, h: int):
            self.px, self.n = np.zeros((h, w, 3), np.uint8), 0

        def open(self) -> None:
            pass

        def read(self):
            time.sleep(0.03)
            self.n += 1
            self.px[:] = self.n % 250
            return self.px

        def close(self) -> None:
            pass
    camerasource.Cameras.find = lambda self, settings: {"Big": lambda: Reader(1920, 1080), "Small": lambda: Reader(8, 6)}
    sys.exit(camerasource.main(sys.argv[1:]))
