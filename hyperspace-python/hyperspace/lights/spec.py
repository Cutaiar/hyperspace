"""What lighting means, apart from any protocol: fixtures, the links that
carry them, and the 512 levels a set of group looks comes to.

A **fixture** is a layout of channels from `address` (1 to 512) and the light
group it belongs to. A layout is a string with one letter a channel:

    d  dimmer        r g b  red, green, blue    w  white    a  amber
    s  strobe        f      held at full        0  held at zero

With a ``d`` the colour channels carry the colour at full and ``d`` the
brightness; without one the colour channels are scaled by the brightness. White
and amber are taken out of red, green and blue, so the mix stays the colour.

A **link** is one universe on one protocol, in one direction. Pure: the
standard library alone."""

from __future__ import annotations

import colorsys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

CHANNELS = 512
GROUPS = 4
LETTERS = "drgbwasf0"
PROTOCOLS = ("sacn", "artnet", "usbpro")
DIRECTIONS = ("out", "in")
# what an output watches: the ids `params` declares
PARAMS = ("light.colour.hue", "light.colour.sat",
          *(f"light.{n}.{p}" for n in range(1, GROUPS + 1)
            for p in ("dimmer", "colour", "hue", "sat", "strobe")),
          "rig.master", "rig.blackout")
UNIVERSES = {"sacn": (1, 63999), "artnet": (0, 32767), "usbpro": (1, 1)}
IN_CHANNELS = 32          # the most channels one input offers as sources: a client's lanes


@dataclass(frozen=True)
class Look:
    """What one group does now: `dimmer` and `strobe` on 0–1, `rgb` each 0–1."""

    dimmer: float = 0.0
    rgb: tuple[float, float, float] = (1.0, 1.0, 1.0)
    strobe: float = 0.0


@dataclass(frozen=True)
class Fixture:
    layout: str
    address: int
    group: int = 1

    def doc(self) -> dict[str, Any]:
        return {"layout": self.layout, "address": self.address, "group": self.group}


@dataclass(frozen=True)
class Link:
    protocol: str = "sacn"
    direction: str = "out"
    universe: int = 1
    host: str = ""                   # one receiver's address; "" is every one (sACN multicast, Art-Net broadcast)
    serial: str = ""                 # the adapter's serial device (usbpro)
    channels: int = IN_CHANNELS      # an input's sources: channels 1 to this
    fixtures: tuple[Fixture, ...] = ()

    def doc(self) -> dict[str, Any]:
        """The link as it is saved."""
        out: dict[str, Any] = {"protocol": self.protocol, "direction": self.direction,
                               "universe": self.universe}
        if self.protocol == "usbpro":
            out["serial"] = self.serial
        else:
            out["host"] = self.host
        if self.direction == "in":
            out["channels"] = self.channels
        else:
            out["fixtures"] = [f.doc() for f in self.fixtures]
        return out


def colour(hue: float, sat: float) -> tuple[float, float, float]:
    """The colour of `hue` (turns) at `sat`, at full brightness."""
    return colorsys.hsv_to_rgb(hue % 1.0, _unit(sat), 1.0)


def _unit(x: float) -> float:
    return 0.0 if not x > 0.0 else min(float(x), 1.0)     # NaN reads as 0


def _int(entry: Mapping[str, Any], key: str, default: int, lo: int, hi: int, what: str) -> int:
    v = entry.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise ValueError(f"{what}{key} = {v!r} is not {lo} to {hi}")
    return v


def fixture(entry: Any) -> Fixture:
    """A fixture's saved form, checked: ValueError says what is wrong."""
    if not isinstance(entry, Mapping):
        raise ValueError(f"a fixture is a table, not {entry!r}")  # noqa: TRY004 - said as a refusal
    layout = entry.get("layout", "rgb")
    if not isinstance(layout, str) or not layout or any(c not in LETTERS for c in layout):
        raise ValueError(f"layout = {layout!r} is not a string of the letters {LETTERS}")
    if len(layout) > CHANNELS:
        raise ValueError("a layout is at most 512 channels")
    address = _int(entry, "address", 1, 1, CHANNELS, "")
    if address + len(layout) - 1 > CHANNELS:
        raise ValueError(f"{layout} at {address} runs past channel {CHANNELS}")
    return Fixture(layout, address, _int(entry, "group", 1, 1, GROUPS, ""))


def link(entry: Mapping[str, Any]) -> Link:
    """A link's saved form, checked: ValueError says what is wrong."""
    protocol = entry.get("protocol", "sacn")
    if protocol not in PROTOCOLS:
        raise ValueError(f"protocol = {protocol!r} is not one of {', '.join(PROTOCOLS)}")
    direction = entry.get("direction", "out")
    if direction not in DIRECTIONS:
        raise ValueError(f"direction = {direction!r} is not out or in")
    lo, hi = UNIVERSES[protocol]
    host, serial = entry.get("host", ""), entry.get("serial", "")
    if not isinstance(host, str):
        raise ValueError(f"host = {host!r} is not an address")  # noqa: TRY004
    if not isinstance(serial, str) or (protocol == "usbpro" and not serial):
        raise ValueError("a usbpro link needs serial, the adapter's /dev/cu.usbserial-…")
    raw = entry.get("fixtures", [])
    if not isinstance(raw, Sequence) or isinstance(raw, str):
        raise ValueError(f"fixtures = {raw!r} is not a list")  # noqa: TRY004
    return Link(protocol, direction, _int(entry, "universe", lo, lo, hi, ""), host.strip(),
                serial.strip(), _int(entry, "channels", IN_CHANNELS, 1, IN_CHANNELS, ""),
                tuple(fixture(f) for f in raw))


def levels(fixtures: Sequence[Fixture], looks: Mapping[int, Look], master: float = 1.0,
           blackout: bool = False) -> bytes:
    """The universe's 512 levels. Channels no fixture names are 0. Where two
    fixtures overlap the later one stands. `blackout` is `master` 0: a channel
    held at full (a fixture's mode) stays."""
    out = bytearray(CHANNELS)
    top = 0.0 if blackout else _unit(master)
    for f in fixtures:
        look = looks.get(f.group, Look())
        bright = _unit(look.dimmer) * top
        r, g, b = (_unit(c) for c in look.rgb)
        w = a = 0.0
        if "w" in f.layout:
            w = min(r, g, b)
            r, g, b = r - w, g - w, b - w
        if "a" in f.layout:                          # amber is red with half as much green
            a = min(r, 2.0 * g)
            r, g = r - a, g - a / 2.0
        # a dimmed fixture's colour is full while any light may leave it, and dark with the master
        scale = (1.0 if top > 0.0 else 0.0) if "d" in f.layout else bright
        value = {"d": bright, "r": r * scale, "g": g * scale, "b": b * scale, "w": w * scale,
                 "a": a * scale, "s": 0.0 if top == 0.0 else _unit(look.strobe), "f": 1.0, "0": 0.0}
        for i, c in enumerate(f.layout):
            out[f.address - 1 + i] = int(value[c] * 255.0 + 0.5)
    return bytes(out)
