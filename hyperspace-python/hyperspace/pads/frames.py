"""One pad's state as its program says it over the channel (`padsource`) and the engine reads it
(`padlink`): the ports' names, the outputs as numbers, and a calibration as JSON.

A leaf of the pads' own modules."""

from __future__ import annotations

import re
from dataclasses import asdict
from typing import Any

from . import nintendo, sony
from .lanes import HATS
from .models import CANON

BUTTONS = {f"pad:{name}": i for name, i in CANON.items()}       # an event port each
DIRECTIONS = {f"hat:{name}": bit for name, bit in HATS.items()}
AXES, TOUCH, SENSORS = 6, 8, 6                                  # how many numbers each port says
TURN = 4                                # a turn's three angles, in millionths of a degree, and its reports
MICRO = 1e6
EFFECTS = 16
MODES = ("off", "resist", "pulse")      # a trigger's (`sony.Trigger.mode`)

ROADS = ("hid", "glfw", "usb")
_UNIT = re.compile(rf"(?:([0-9a-f]{{4}}):([0-9a-f]{{4}}))?/({'|'.join(ROADS)})(\S*) (.*)")


def unit(vid: int | None, pid: int | None, road: str, key: object, name: str) -> str:
    """What a pad's source is called after its bus: its USB id, the road it is read by, which of them
    it is there, and its name."""
    ids = "" if vid is None or pid is None else f"{vid:04x}:{pid:04x}"
    return f"{ids}/{road}{key} {name}"


def parse(said: str) -> tuple[int | None, int | None, str, str, str] | None:
    """`unit`'s parts, or None."""
    got = _UNIT.fullmatch(said)
    if got is None:
        return None
    v, p, road, key, name = got.groups()
    return int(v, 16) if v else None, int(p, 16) if p else None, road, key, name


def effects_flat(e: sony.Effects) -> list[float]:
    def trigger(t: sony.Trigger) -> list[float]:
        return [float(MODES.index(t.mode)), t.start, t.strength, t.freq]
    return [*map(float, e.light), float(e.brightness), float(e.players), float(e.mic), e.rumble_low, e.rumble_high,
            *trigger(e.left), *trigger(e.right)]


def effects_read(v: tuple[float, ...]) -> sony.Effects:
    def trigger(t: tuple[float, ...]) -> sony.Trigger:
        return sony.Trigger(MODES[int(t[0]) % len(MODES)], *t[1:])
    r, g, b, brightness, players, mic = (round(x) for x in v[:6])
    return sony.Effects((r, g, b), brightness, players, mic, v[6], v[7], trigger(v[8:12]), trigger(v[12:16]))


def calibration_json(cal: Any) -> dict[str, Any] | None:
    return None if cal is None else asdict(cal)


def calibration_read(doc: dict[str, Any] | None) -> Any:
    """A `sony.Calibration`, or a `nintendo.Calibration` where it says the sticks'."""
    if doc is None:
        return sony.Calibration()
    gyro, accel = (tuple((float(b), float(s)) for b, s in doc[k]) for k in ("gyro", "accel"))
    if "left" not in doc:
        return sony.Calibration(gyro=gyro, accel=accel, nominal=bool(doc["nominal"]))
    left, right = (nintendo.StickCal(**{n: int(x) for n, x in doc[k].items()}) for k in ("left", "right"))
    return nintendo.Calibration(left=left, right=right, gyro=gyro, accel=accel, nominal=bool(doc["nominal"]),
                                user_stick=bool(doc["user_stick"]))
