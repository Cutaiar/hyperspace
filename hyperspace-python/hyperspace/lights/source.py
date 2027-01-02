"""Lighting as a source and a sink: its own process, a client of the control API.

- **Out**: it watches the light params (`spec.PARAMS`) on the engine's fast
  feed, renders each link's fixtures and sends a universe when it changes, at
  most `MAX_HZ` a second, and again every `KEEPALIVE_S` while it stands still,
  which receivers need to know the source is alive.
- **In**: each input link is a client of its own, named ``dmx`` with the link's
  name as its instance, so its channels are the lanes
  ``control:dmx-<link>.<channel>`` at every run, which routes and Learn read as
  any lane.

The rig is `rig.read`, looked at again every `RIG_S`; a link that changed is
closed and opened again. A link that will not open or send says why in the
status and is tried again every `RETRY_S`.

The engine starts it while a rig exists (`sourcewatch.LightsWatch`) and holds its
stdin: it goes at end of file.

    python -m hyperspace.lights.source --dir <the engine's control folder>
"""

from __future__ import annotations

import argparse
import sys
import threading
import time
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from ..library import home as machine_home
from ..surface.wire.client import Engine, EngineError
from . import artnet, rig, sacn, spec, usbpro

MAX_HZ = 44.0           # what a full DMX512 universe can carry
KEEPALIVE_S = 1.0
RIG_S = 0.5
RETRY_S = 2.0
SILENT_S = 3.0          # an input this long without a packet is silent
REFRESH_S = 0.4         # an unmoved lane is said again this often, so it is not stale
PROTOCOLS = {"sacn": sacn, "artnet": artnet, "usbpro": usbpro}


def looks(feed: Mapping[str, Mapping[str, Any]]) -> tuple[dict[int, spec.Look], float, bool]:
    """(each group's look, the master, blacked out) as the feed last said them."""
    def value(pid: str, default: float) -> float:
        got = feed.get(pid)
        return default if got is None else float(got.get("eff", default))

    patch = (value("light.colour.hue", 0.0), value("light.colour.sat", 0.0))
    out = {}
    for n in range(1, spec.GROUPS + 1):
        own = value(f"light.{n}.colour", 0.0) > 0.5
        hue, sat = ((value(f"light.{n}.hue", 0.0), value(f"light.{n}.sat", 0.0))
                    if own else patch)
        out[n] = spec.Look(value(f"light.{n}.dimmer", 0.0), spec.colour(hue, sat),
                           value(f"light.{n}.strobe", 0.0))
    return out, value("rig.master", 1.0), value("rig.blackout", 0.0) > 0.5


class Link:
    """One link open: its adapter, and what it has sent or heard. `connect`
    is a way to a session with the engine, for an input."""

    def __init__(self, name: str, entry: Mapping[str, Any], connect: Callable[[str], Any],
                 now: float) -> None:
        self.name, self.entry, self.connect = name, dict(entry), connect
        self.spec: spec.Link | None = None
        self.io: Any = None
        self.engine: Any = None        # an input's own session
        self.error = ""
        self.retry_at = now
        self.sent, self.sent_at = b"", float("-inf")
        self.heard_at = float("-inf")
        self.said: dict[str, float] = {}
        self.said_at = float("-inf")
        self.open(now)

    def open(self, now: float) -> None:
        try:
            self.spec = spec.link(self.entry)
            module = PROTOCOLS[self.spec.protocol]
            if self.spec.direction == "out":
                self.io = module.Out(self.spec)
            else:
                self.engine = self.connect(self.name)
                self.io = module.In(self.spec)
            self.error = ""
        except (OSError, ValueError, EngineError) as e:
            self.fail(e, now)

    def fail(self, e: Exception, now: float) -> None:
        self.close()
        self.error = str(getattr(e, "strerror", None) or e)
        self.retry_at = now + RETRY_S

    def close(self) -> None:
        io, self.io = self.io, None
        engine, self.engine = self.engine, None
        for thing in (io, engine):
            if thing is not None:
                try:
                    thing.close()
                except OSError:
                    pass

    def status(self, now: float) -> str:
        if self.error or self.io is None or self.spec is None:
            return f"error: {self.error}"
        if self.spec.direction == "out":
            return self.io.words
        return self.io.words + ("" if now - self.heard_at <= SILENT_S else "  ·  silent")

    def step(self, feed: Mapping[str, Mapping[str, Any]], now: float) -> None:
        """One turn: an output sends what `feed` comes to, an input says what arrived."""
        if self.io is None:
            if now >= self.retry_at:
                self.open(now)
            return
        assert self.spec is not None
        try:
            if self.spec.direction == "out":
                self._send(feed, now)
            else:
                self._hear(now)
        except (OSError, EngineError) as e:
            self.fail(e, now)

    def _send(self, feed: Mapping[str, Mapping[str, Any]], now: float) -> None:
        # nothing is sent before the engine has said the params: no flash of defaults
        if self.spec is None or not feed or now - self.sent_at < 1.0 / MAX_HZ:
            return
        group_looks, master, blackout = looks(feed)
        data = spec.levels(self.spec.fixtures, group_looks, master, blackout)
        if data != self.sent or now - self.sent_at >= KEEPALIVE_S:
            if self.io.send(data):
                self.sent, self.sent_at = data, now
            else:
                self.sent = b""         # unsaid: offered again next turn

    def _hear(self, now: float) -> None:
        self.engine.poll()
        if self.spec is None:
            return
        got = self.io.read()
        if got is not None:
            self.heard_at = now
        # a silent source's lanes are left to go stale, holding their last values
        if now - self.heard_at > SILENT_S:
            return
        refresh = now - self.said_at >= REFRESH_S
        if got is None and not refresh:
            return
        values = {str(i + 1): v / 255.0 for i, v in enumerate(got[:self.spec.channels])} \
            if got is not None else self.said
        for lane, v in values.items():
            if refresh or self.said.get(lane) != v:
                self.engine.ingest(lane, v)
        self.said = dict(values)
        if refresh:
            self.said_at = now


class Rig:
    """The links of this Mac's rig, kept as the file has them."""

    def __init__(self, machine: Path, connect: Callable[[str], Any]) -> None:
        self.machine, self.connect = machine, connect
        self.links: dict[str, Link] = {}
        self.read_at = float("-inf")
        self.said: dict[str, str] | None = None

    def step(self, feed: Mapping[str, Mapping[str, Any]], now: float) -> None:
        if now - self.read_at >= RIG_S:
            self.read_at = now
            self._follow(rig.read(self.machine), now)
        for link in self.links.values():
            link.step(feed, now)
        status = {name: link.status(now) for name, link in self.links.items()}
        if status != self.said:
            self.said = status
            rig.say(self.machine, status)

    def _follow(self, entries: Mapping[str, Mapping[str, Any]], now: float) -> None:
        for name in [n for n, link in self.links.items() if entries.get(n) != link.entry]:
            self.links.pop(name).close()
        for name, entry in entries.items():
            if name not in self.links:
                self.links[name] = Link(name, entry, self.connect, now)

    def close(self) -> None:
        for link in self.links.values():
            link.close()
        self.links = {}


def run(engine: Any, lights: Rig, stop: threading.Event) -> None:
    """Drive `lights` from `engine`'s feed until `stop`."""
    engine.subscribe(list(spec.PARAMS))
    while not stop.is_set():
        engine.poll()
        lights.step(engine.feed, time.monotonic())
        stop.wait(1.0 / (MAX_HZ * 2))


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Send and hear stage lighting for the engine.")
    ap.add_argument("--dir", required=True, help="the engine's control folder")
    ap.add_argument("--supervised", action="store_true", help="go when stdin ends, as it does with the engine")
    args = ap.parse_args(argv)
    stop = threading.Event()

    def until_eof() -> None:
        sys.stdin.buffer.read()
        stop.set()

    if args.supervised:
        threading.Thread(target=until_eof, name="engine-pipe", daemon=True).start()
    engine = Engine.connect(args.dir, name=rig.CLIENT, read=False)
    lights = Rig(machine_home(), lambda name: Engine.connect(args.dir, name="dmx", instance=name, read=False))
    try:
        run(engine, lights, stop)
    finally:
        lights.close()
        engine.close()


if __name__ == "__main__":
    main()
