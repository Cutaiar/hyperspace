"""A fake `sounddevice`: streams that hand their callback to the test."""

from types import SimpleNamespace
from typing import ClassVar

import numpy as np
import pytest

from hyperspace import audio as A
from hyperspace import audiosource, soundin, sources
from tools.local_source import LocalLink

DEVICES = [
    {"name": "MacBook Pro Microphone", "max_input_channels": 1},
    {"name": "Speakers", "max_input_channels": 0},
    {"name": "BlackHole 2ch", "max_input_channels": 2},
]


class FakeStream:
    """One PortAudio stream: remembers its arguments, exposes its callback."""

    opened: ClassVar[list["FakeStream"]] = []

    def __init__(self, *, callback, samplerate, channels, device=None, fail=False):
        if fail:
            raise RuntimeError("no such device")
        self.callback, self.samplerate, self.channels, self.device = callback, samplerate, channels, device
        self.running = False
        self.closed = False
        self.active = True
        FakeStream.opened.append(self)

    def start(self):
        self.running = True

    def stop(self):
        self.running = False
        self.active = False

    def close(self):
        self.closed = True

    # ---- the test drives the callback ----

    def push(self, samples):
        """Capture: hand `samples` in as if PortAudio had recorded them."""
        block = np.asarray(samples, dtype=np.float64)
        if block.ndim == 1:                       # one signal: on every channel alike
            block = np.repeat(block[:, None], self.channels, axis=1)
        self.callback(block, len(block), None, None)

    def pull(self, frames):
        """Playback: ask for `frames`; return what the engine wrote."""
        out = np.zeros((frames, 1))
        self.callback(out, frames, None, None)
        return out[:, 0]


@pytest.fixture
def fake_sd(monkeypatch):
    FakeStream.opened = []
    devices = [dict(d) for d in DEVICES]

    def query_devices(device=None):
        return devices if device is None else devices[device]

    sd = SimpleNamespace(
        query_devices=query_devices,
        InputStream=FakeStream,
        OutputStream=lambda **kw: FakeStream(**kw),
        devices=devices,
    )
    monkeypatch.setattr(A, "sd", sd)
    monkeypatch.setattr(audiosource, "sd", sd)
    monkeypatch.setattr(A, "Inputs", lambda hub=None: soundin.Inputs(SoundHub()))
    return sd


class SoundHub(sources.Hub):
    """The fake `sounddevice`'s inputs, each its real source (`audiosource.InputSource`) with no
    channel between."""

    def units(self, bus: str) -> list[sources.Link]:
        here = audiosource.inputs()
        for name, channels in here.items():
            if f"audio:{name}" not in self.links:
                self.links[f"audio:{name}"] = LocalLink(
                    f"audio:{name}", lambda wire, name=name, n=channels: audiosource.InputSource(wire, name, n))
        return [link for name in here if (link := self.links[f"audio:{name}"]).open]
