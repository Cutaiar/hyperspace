"""The source of this computer's sound inputs: a program of its own that captures through PortAudio
and speaks only the channel, so a busy frame holds up no capture, and an interface need not be
plugged into the engine's computer.

    python -m hyperspace.audiosource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). Every input device is offered as a
source called ``audio:<its name>`` (`InputSource`), which captures only what is asked for. It
declares:

- ``channels``: a value as wide as the input has channels. Nothing is said on it.
- ``settings`` (out): JSON, ``{"who", "open", "channels", "rate"}``: capture so many channels at this
  rate for ``who``, or stop. Each ``who`` has a stream of its own, so an analyzer and a recording
  may hear one input at two rates.
- ``state``: JSON, ``{"who", "error"}``: a stream that would not open, or that stopped, in words.
- ``<who>/<rate>/<channels>``: the sound captured for ``who``, declared as it is first asked for.

**The list.** PortAudio reads the devices once, as it starts, so it is started again to look, and
only while nothing is captured: starting it again would end every stream. An interface plugged in
while another is heard is offered once that one is let go.

Imports nothing of the engine's but `channelnative`."""

from __future__ import annotations

import json
import sys
import threading
from pathlib import Path
from typing import Any

import numpy as np
import sounddevice as sd

from .channelnative import MESSAGE, SAID, VALUE, Source
from .sourceprogram import engine, run

TICK_S = 0.005          # how often what the engine asks is looked at
LOOK_S = 3.0            # how often the devices are listed


def inputs() -> dict[str, int]:
    """The devices that take sound in, by name (the first of each), and their channels."""
    out: dict[str, int] = {}
    for d in sd.query_devices():
        if d["max_input_channels"] > 0:
            out.setdefault(str(d["name"]), int(d["max_input_channels"]))
    return out


class InputSource:
    """One input device as a source over `link` (`channelnative.Source`, or what stands in for one)."""

    def __init__(self, link: Any, name: str, channels: int):
        self.link, self.name, self.channels = link, name, channels
        link.port("channels", VALUE, width=channels)
        self._settings = link.port("settings", MESSAGE, out=True)
        self._state = link.port("state", MESSAGE)
        self._sounds: dict[str, int] = {}
        self.streams: dict[str, Any] = {}       # who is captured for → the stream

    def step(self) -> None:
        self.listen()
        for who, stream in list(self.streams.items()):
            if not getattr(stream, "active", True):
                self._close(who)
                self._say(who, f"{self.name} went away")

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                m = json.loads(h.value)
                self._close(m["who"])
                if m.get("open"):
                    self._open(m["who"], int(m["channels"]), int(m["rate"]))

    def _open(self, who: str, channels: int, rate: int) -> None:
        name = f"{who}/{rate}/{channels}"
        port = self._sounds.get(name)
        if port is None:
            port = self._sounds[name] = self.link.sound_port(name, rate, channels)

        def heard(block: np.ndarray, frames: int, _time: Any, _status: Any, port: int = port) -> None:
            self.link.sound(port, block, frames / rate)
        try:
            index = next(i for i, d in enumerate(sd.query_devices())
                         if d["name"] == self.name and d["max_input_channels"] > 0)
            stream = sd.InputStream(device=index, channels=channels, samplerate=rate, callback=heard)
            stream.start()
        except StopIteration:
            self._say(who, f"{self.name} is not there")
        except Exception as e:  # noqa: BLE001 — any device failure is the engine's to say
            self._say(who, str(e) or type(e).__name__)
        else:
            self.streams[who] = stream

    def _say(self, who: str, error: str) -> None:
        self.link.say(self._state, json.dumps({"who": who, "error": error}).encode())

    def _close(self, who: str) -> None:
        stream = self.streams.pop(who, None)
        if stream is not None:
            try:
                stream.stop()
                stream.close()
            except Exception as e:  # noqa: BLE001 — a stream gone with its device
                print(f"audio: {self.name}: {e}", file=sys.stderr, flush=True)

    def close(self) -> None:
        for who in list(self.streams):
            self._close(who)


def main(argv: list[str] | None = None) -> int:
    def work(folder: Path, over: threading.Event) -> None:
        address, token = engine(folder)
        here: dict[str, InputSource] = {}
        ticks, said = 0, ""
        try:
            while not over.is_set():
                if ticks % round(LOOK_S / TICK_S) == 0 and not any(s.streams for s in here.values()):
                    try:
                        if ticks:
                            sd._terminate()
                            sd._initialize()
                        names, why = inputs(), ""
                    except Exception as e:  # noqa: BLE001 — no sound system: nothing to offer
                        names, why = {}, f"{type(e).__name__}: {e}"
                    if why and why != said:
                        print(f"audio: {why}", file=sys.stderr, flush=True)
                    said = why
                    for name in [n for n, s in here.items() if names.get(n) != s.channels]:
                        here.pop(name).link.close()
                    for name, channels in names.items():
                        if name not in here:
                            here[name] = InputSource(Source(address, f"audio:{name}", token), name, channels)
                ticks += 1
                for s in here.values():
                    s.step()
                over.wait(TICK_S)
        finally:
            for s in here.values():
                s.close()
                s.link.close()
    return run("audiosource", "this computer's sound inputs, as sources", work, argv)


if __name__ == "__main__":
    sys.exit(main())
