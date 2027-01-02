"""The sound inputs as the engine hears them: each is a source (`audiosource`), on this computer or
another, whose name its own then ends in (``Built-in Microphone@studio``). `Inputs` lists them and opens one; a `Capture` is one being heard, and stands where a
source's bus does (`audio.Bus`): drained once a frame for all that has come since.

Imports `sources`."""

from __future__ import annotations

import json
from typing import Any

import numpy as np

from .sources import Hub, Link, told, unit_name

BUS = "audio"
LOOPBACK_NAMES = ("blackhole", "loopback", "soundflower")
GONE = "its source is not there"


def is_loopback(name: str) -> bool:
    n = name.lower()
    return any(key in n for key in LOOPBACK_NAMES)


class Capture:
    """`channels` of the input `name` at `rate`, heard for `who`, from now until `close`. `error`,
    once it is not "", is why it is heard no more. A source that goes and comes back is asked again."""

    def __init__(self, inputs: Inputs, link: Link | None, name: str, channels: int, rate: float, who: str):
        self.name, self.channels, self.rate, self.who = name, channels, float(rate), who
        self.error = "" if link is not None else GONE
        self.begun = False              # something has been heard
        self.missed = 0                 # samples of each channel lost on the way
        self._inputs, self._link = inputs, link
        self._port = f"{who}/{int(rate)}/{channels}"
        self._met = 0

    def ask(self) -> None:
        """Have the source capture it, if it is there and has not been asked."""
        link = self._link
        if link is not None and not self.error and link.open and link.met != self._met:
            said = {"who": self.who, "open": True, "channels": self.channels, "rate": int(self.rate)}
            if link.say("settings", json.dumps(said).encode()):
                self._met = link.met
        self._inputs.hear()
        if link is not None and not self.error:
            link.want(self._port, 1.0)

    @property
    def active(self) -> bool:
        """It is heard, or will be as soon as its source has opened it."""
        self.ask()
        return not self.error and self._link is not None and self._link.open

    @property
    def run(self) -> int:
        """Another number each time its source was found again and asked; 0 while it is not there."""
        return self._met if self._link is not None and self._link.open and not self.error else 0

    def drain(self) -> np.ndarray:
        """All that has come since the last drain, oldest first, `n × channels`."""
        self.ask()
        link = self._link
        if link is not None and not self.error:
            got = link.sound(self._port)
            if got is not None:
                self.begun, self.missed = True, self.missed + got[1]
                return got[0].astype(np.float64)
        return np.empty((0, self.channels))

    def close(self) -> None:
        link, self._link = self._link, None
        self._inputs.captures.pop((self.name, self.who), None)
        if link is not None:
            link.want(self._port, 0.0)
            link.say("settings", json.dumps({"who": self.who, "open": False}).encode())


class Inputs:
    """The sound inputs whose sources are in `hub`."""

    def __init__(self, hub: Hub | None = None):
        self.hub = hub if hub is not None else Hub()
        self.captures: dict[tuple[str, str], Capture] = {}

    def listed(self) -> list[dict[str, Any]]:
        """Those there now: [{index, name, loopback, channels}], `index` the place in this list."""
        out = []
        for link in self.hub.units(BUS):
            port = link.port("channels")
            if port is not None:
                name = unit_name(link.unit, link.machine)
                out.append({"index": len(out), "name": name, "loopback": is_loopback(name), "channels": port.width})
        return out

    def find(self, name: str) -> dict[str, Any] | None:
        """The first whose name holds `name` (case folded), as `listed` says it, or None."""
        key = name.lower()
        return next((d for d in self.listed() if key in d["name"].lower()), None)

    def open_named(self, name: str, most: int, rate: float, who: str) -> Capture | None:
        """The first input whose name holds `name`, at most `most` of its channels; None: not there."""
        d = self.find(name)
        return None if d is None else self.open(d["name"], min(d["channels"], most), rate, who)

    def open(self, name: str, channels: int, rate: float, who: str) -> Capture:
        """The input called `name`, heard for `who`: one capture each."""
        old = self.captures.get((name, who))
        if old is not None:
            old.close()
        link = next((x for x in self.hub.units(BUS) if x.name == f"{BUS}:{name}"), None)
        c = Capture(self, link, name, channels, rate, who)
        self.captures[(name, who)] = c
        c.ask()
        return c

    def hear(self) -> None:
        """What the sources said of the captures, handed to each."""
        for name in {n for n, _ in self.captures}:
            for said in self.hub.link(f"{BUS}:{name}").take():
                m = told(said, who=str, error=str) if said.port == "state" else None
                if m is not None:
                    c = self.captures.get((name, m["who"]))
                    if c is not None:
                        c.error = m["error"]
