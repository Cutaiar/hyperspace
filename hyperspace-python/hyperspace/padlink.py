"""A pad as the engine has it: what its program (`padsource`) says, as the reader a pad entry borrows
(`gamepad.Pad`), and the hub it borrows from.

Imports `channelnative`, `sources` and the pads' own modules."""

from __future__ import annotations

import json
from typing import Any

from .channelnative import DOWN, HELD, SAID, TURNED, UP
from .pads import frames, models, nintendo, sony
from .pads.lanes import HATS
from .sources import Hub, Link, Said

_PORTS = {**{n: (False, i) for n, i in frames.BUTTONS.items()}, **{n: (True, b) for n, b in frames.DIRECTIONS.items()}}
_HATS = tuple(HATS.values())
TWICE = ("hid", "glfw")      # the roads that one pad may be there by at once


class RemotePad:
    """One pad, from its source. `road` is how it is read there, `key` which of that road's it is."""

    def __init__(self, link: Link):
        self.link = link
        vid, pid, self.road, self.key, self._name = frames.parse(link.unit) or (None, None, "glfw", "", link.unit)
        self.vid, self.pid = vid, pid
        self.model = models.MODELS["x360"] if self.road == "usb" else models.by_ids(vid, pid)
        self.nintendo = self.model.family == "nintendo"
        self.axis_map = nintendo.axis_map_for(models.nintendo_kind(self.model.id)) if self.nintendo else None
        self.calibration: Any = sony.Calibration()
        self._met = 0
        self._state: dict[str, Any] = {}
        self._waiting: list[Said] = []      # said, and not a frame's yet
        self._sent: tuple | None = None
        self.standing: set[tuple[bool, int]] = set()    # held as they were met at the last look, not pressed in it:
        self._forget()                                  # (is it the D-pad's, which)

    def _forget(self) -> None:
        self._buttons = [0] * models.N_CANON
        self._hat = 0
        self._axes = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]
        self._touch, self._sensors = (0.0,) * frames.TOUCH, (0.0,) * frames.SENSORS
        self._sticks: tuple = ()
        self._turn, self._reports = [0, 0, 0], 0

    alive = property(lambda self: self.link.open)
    name = property(lambda self: str(self._state.get("name", "")) or self._name)
    transport = property(lambda self: str(self._state.get("transport", "")))
    note = property(lambda self: str(self._state.get("note", "")))
    recentred = property(lambda self: bool(self._state.get("recentred")))

    def _meet(self) -> None:
        """The program is asked to read it, once each time it comes."""
        if self.link.open and self.link.met != self._met and self.link.say("settings", b'{"open": true}'):
            self._met, self._sent = self.link.met, None
            self._waiting.clear()
            self._state = {}
            self._forget()

    def latest(self) -> sony.Frame | None:
        """The pad as it is now, None while it says nothing. What was said since the last look is
        taken up to where a button that has moved in it moves again, and the rest at the next: a
        press and its release are never one look's."""
        self._meet()
        self._waiting += self.link.take()
        self.standing = set()
        moved: set[str] = set()
        n = 0
        for n, said in enumerate(self._waiting, 1):
            if said.port in _PORTS and said.what in (DOWN, UP):
                if said.port in moved:
                    n -= 1
                    break
                moved.add(said.port)
            self._hear(said)
        del self._waiting[:n]
        s = self._state
        if not self.link.open or not s.get("live"):
            return None
        a, b = (sony.Touch(bool(t[0]), int(t[1]), int(t[2]), int(t[3])) for t in (self._touch[:4], self._touch[4:]))
        gx, gy, gz, ax, ay, az = (int(x) for x in self._sensors)
        return sony.Frame(
            sony.USB_IN if s["full"] else sony.BT_SIMPLE, list(self._buttons), self._hat, list(self._axes), (a, b),
            (gx, gy, gz), (ax, ay, az), battery=s["battery"], charging=s["charging"], raw_sticks=self._sticks)

    def _hear(self, said: Said) -> None:
        port, v = said.port, said.value
        if port in _PORTS:
            hat, i = _PORTS[port]
            down = said.what != UP
            if said.what == HELD:
                self.standing.add((hat, i))
            if hat:
                self._hat = self._hat | i if down else self._hat & ~i
            else:
                self._buttons[i] = int(down)
        elif port == "turn":
            if said.what == TURNED:
                self._turn = [a + b for a, b in zip(self._turn, v[:3], strict=True)]
                self._reports += v[3]
        elif port == "state" and said.what == SAID:
            self._state = json.loads(v)
            self.calibration = frames.calibration_read(self._state["calibration"])
        elif port == "axes":
            self._axes = list(v)
        elif port == "touch":
            self._touch = v
        elif port == "sensors":
            self._sensors = v
        elif port == "sticks":
            self._sticks = (v[:2], v[2:])

    def take_turn(self) -> tuple[tuple[float, float, float], int]:
        """As `hid.HidPad.take_turn`."""
        x, y, z = (a / frames.MICRO for a in self._turn)
        n, self._turn, self._reports = self._reports, [0, 0, 0], 0
        return (x, y, z), n

    def send(self, effects: sony.Effects) -> None:
        key = effects.key()
        if key != self._sent and self._met:
            self._sent = key
            self.link.set("effects", *frames.effects_flat(effects))

    def close(self) -> None:
        self.link.say("settings", json.dumps({"open": False}).encode())
        self._met = 0
        self._state = {}


class PadHub:
    """Every pad whose source is there, lent to the pad entries: in list order, each keeps the one it
    holds while it may, else has the first free one it may read (`models.matches`)."""

    def __init__(self, hub: Hub | None = None):
        self.hub = hub if hub is not None else Hub()
        self.readers: dict[str, RemotePad] = {}
        self.held: dict[str, Any] = {}      # a reader's name → the `gamepad.Pad` that has it

    @property
    def note(self) -> str:
        return next((f"{r.name}: {r.note}" for r in self.readers.values() if r.note and r.alive), "")

    def take(self, pad: Any, spec: str | None) -> RemotePad | None:
        for name in [n for n, p in self.held.items() if p is pad]:
            r = self.readers[name]
            if r.alive and self._may(pad, spec, r):
                return r
            del self.held[name]
            if r.alive:
                r.close()
        for link in self.hub.units("pad"):
            r = self.readers.get(link.name)
            if r is None:
                r = self.readers[link.name] = RemotePad(link)
            if link.name not in self.held and self._may(pad, spec, r):
                self.held[link.name] = pad
                return r
        return None

    def _may(self, pad: Any, spec: str | None, r: RemotePad) -> bool:
        """May this entry read that pad: at its computer, by a road it takes, of a kind it names, and
        not one another entry is pinned to."""
        pin = getattr(pad, "joystick", None)
        index = int(r.key) if r.road == "glfw" and r.key.isdigit() else None
        pinned = {p.joystick for p in getattr(getattr(pad, "claims", None), "order", ()) if p is not pad}
        return (r.link.machine == getattr(pad, "at", "") and self._free(pad, pin, r)
                and not (r.road == "hid" and not pad.hid) and not (r.road == "usb" and not pad.usb)
                and (index == pin if pin is not None else index is None or index not in pinned)
                and models.matches(spec, r.model, r.vid, r.pid))

    def _free(self, pad: Any, pin: int | None, r: RemotePad) -> bool:
        """May it be read by that road? A pad that hidapi and GLFW both see is there twice, and nothing
        tells which of one's is which of the other's: so those of a kind are read by one road at a time,
        hidapi's where an entry does not say otherwise."""
        if r.vid is None or r.road not in TWICE:
            return True

        def alike(machine: str, vid: int | None, pid: int | None, road: str) -> bool:
            return (machine, vid, pid) == (r.link.machine, r.vid, r.pid) and road in TWICE and road != r.road
        there = [(k.machine, *got[:3]) for k in self.hub.units("pad") if (got := frames.parse(k.unit)) is not None]
        if r.road == "glfw" and pad.hid and pin is None and any(alike(*k) for k in there):
            return False
        return not any(p is not pad and (o := self.readers[n]).alive and alike(o.link.machine, o.vid, o.pid, o.road)
                       for n, p in self.held.items())

    def release(self, pad: Any) -> None:
        for name in [n for n, p in self.held.items() if p is pad]:
            del self.held[name]
            self.readers[name].close()

    def close(self) -> None:
        for name in list(self.held):
            self.readers[name].close()
        self.held.clear()
