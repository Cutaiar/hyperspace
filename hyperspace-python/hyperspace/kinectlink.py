"""A Kinect as the engine has it: what its program (`kinectsource`) says over the channel, as the
`open`, `read`, `apply`, `close` and `focal` a device's thread asks of a sensor (`KinectDevice`).

`RemoteSensor` is used on that one thread and holds one connection, from `open` to `close`. Opening
asks the program for the sensor and returns at once: while it opens (`opening`) there is nothing to
read. What the program could not do is raised by `read` in its own words.

A picture lies in the memory the program wrote it in, one of a few places, so none is kept for
long here but the newest colour.

Imports `channelnative`, `sources` and the Kinects' numbers."""

from __future__ import annotations

import json
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict, replace
from typing import Any

import numpy as np

from .channelnative import SAID
from .kinectspec import QUIET_S, Fault
from .sources import Link

WAIT_S = 0.05           # one wait for a depth picture: how soon a close is seen
EVERY = 1000.0          # wanted as often as the sensor makes them
TOGETHER_S = 0.012      # pictures of one frame are made this close together, at most
GONE = "the Kinect's own program is not running (it is started again)"
NONE = "no Kinect found (its power and its USB cable)"


class RemoteSensor:
    """`find` gives the sensor's link, None while no program has it."""

    def __init__(self, find: Callable[[], Link | None], o: Any):
        self.o = o
        self.focal = 0.0
        self.opening = False
        self.ir_wanted = False          # the infrared read with every depth, shown or not (the people's)
        self.ir: np.ndarray | None = None       # …the last read's, the depth's own frame
        self._find = find
        self._link: Link | None = None
        self._met = 0
        self._ask = ""
        self._why = ""
        self._info: dict[str, Any] = {}
        self._answers: list[tuple[str, Any, str]] = []
        self._rgb: np.ndarray | None = None
        self._rgb_at = 0.0
        self._late: tuple[np.ndarray, float] | None = None      # an infrared picture ahead of its depth

    def open(self) -> None:
        link = self._link = self._find()
        if link is None:
            raise Fault(NONE)
        link.take()
        self._met = link.met
        self._ask = uuid.uuid4().hex
        for port in ("depth", "color"):
            link.want(port, EVERY)
        said = {"ask": self._ask, "open": True, "options": asdict(self.o)}
        if not link.say("settings", json.dumps(said).encode()):
            raise Fault(GONE)
        self.opening = True

    def read(self) -> tuple[np.ndarray, np.ndarray | None] | None:
        """The next depth picture and the newest video one, as the sensor's own `read` gives them;
        None with no new depth within `WAIT_S`."""
        link = self._link
        if link is None or not link.open or link.met != self._met:
            raise Fault(GONE)
        self._hear(link)
        if self._why:
            raise Fault(self._why)
        if self.opening:
            time.sleep(WAIT_S / 2)
            return None
        link.want("ir", EVERY if self.ir_wanted or self.o.video == "ir" else 0.0)
        got = link.picture("depth", WAIT_S)
        now = time.monotonic()
        if got is None:
            return None
        depth, age = got
        made = now - age
        if (color := link.picture("color")) is not None:
            self._rgb, self._rgb_at = color[0], now
        ir = self._infrared(link, made)
        self.ir = ir if self.ir_wanted else None
        if self.o.video == "ir":
            self._rgb, self._rgb_at = (ir, now) if ir is not None else (self._rgb, self._rgb_at)
        if self.o.video == "off" or now - self._rgb_at > 1.5 * QUIET_S:
            self._rgb = None            # no moving point wears a stopped picture
        return depth, self._rgb

    def _infrared(self, link: Link, made: float) -> np.ndarray | None:
        """The infrared picture made with the depth of `made`."""
        got, self._late = self._late, None
        if got is None and (new := link.picture("ir")) is not None:
            got = new[0], time.monotonic() - new[1]
        if got is None or got[1] < made - TOGETHER_S:
            return None
        if got[1] > made + TOGETHER_S:
            self._late = got            # the next depth's
            return None
        return got[0]

    def _hear(self, link: Link) -> None:
        for said in link.take():
            if said.what != SAID:
                continue
            m = json.loads(said.value)
            if said.port == "state" and m.get("ask") == self._ask:
                self.opening, self._why = bool(m.get("opening")), str(m.get("error") or "")
                self.focal = float(m.get("focal") or 0.0)
            elif said.port == "info" and m.get("ask") == self._ask:
                self._info = m["info"]
            elif said.port == "answer" and m.get("ask") == self._ask:
                if m["kind"] == "video" and not m["said"]:
                    self._chose(m["value"])
                self._answers.append((m["kind"], m["value"], m["said"]))

    def _chose(self, mode: str) -> None:
        self.o = replace(self.o, colors=mode == "color", infrared=mode == "ir")
        self._rgb = self._late = None

    def apply(self, kind: str, value: Any) -> None:
        """Ask the sensor for something: what came of it is in `answers`, later."""
        if self._link is not None:
            self._link.say("request", json.dumps({"ask": self._ask, "kind": kind, "value": value}).encode())

    def answers(self) -> list[tuple[str, Any, str]]:
        """What was asked and has been done since, in order: kind, value, and why not ("": done)."""
        got, self._answers = self._answers, []
        return got

    def info(self) -> dict[str, Any]:
        """What the telemetry reads of the sensor, as the program last said."""
        info = dict(self._info)
        if info.get("accel") is not None:
            info["accel"] = tuple(info["accel"])
        return info

    def close(self) -> None:
        link, self._link = self._link, None
        self._rgb = self.ir = self._late = None
        if link is not None:
            for port in ("depth", "color", "ir"):
                link.want(port, 0.0)
            link.say("settings", json.dumps({"ask": self._ask, "open": False}).encode())
