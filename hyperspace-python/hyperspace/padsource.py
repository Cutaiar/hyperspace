"""The source of this computer's pads: a program of its own that reads them, by whichever road each
takes, and speaks only the channel.

    python -m hyperspace.padsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). A Sony pad and a Joy-Con are read by
hidapi (`pads.hid`), a wired Xbox 360 pad by libusb, any other by GLFW (`padwire`), which also reads a
Sony pad where hidapi is not there. Each is a source called ``pad:`` and `pads.frames.unit`, held only
while the engine asks for it (`PadSource`). It declares:

- ``settings`` (out): JSON, ``{"open"}``: read it, or let it go (its rumble stopped, its triggers free).
- ``effects`` (out): what it shows and does (`pads.frames.effects_flat`).
- ``state``: JSON, ``live`` (it reports), ``full`` (its report carries the touchpad and the sensors),
  ``transport``, ``battery``, ``charging``, ``note``, ``name`` and its ``calibration`` and ``recentred``.
- ``pad:<name>`` and ``hat:<direction>``: a button each, in one vocabulary (`pads.models.CANON`).
- ``axes``: LX LY RX RY LT RT, each from -1 to 1, a trigger resting at -1.
- ``touch``: two fingers, each down or not, its number, and where.
- ``sensors``: the gyro and the accelerometer, as the sensor counts.
- ``turn``: totals, how far it has turned about each of the sensor's axes, every report summed.
- ``sticks``: a Joy-Con's two, as the sensor counts.

Imports nothing of the engine's but `channelnative`, `usbbus` and the pads' own modules."""

from __future__ import annotations

import json
import sys
import threading
import time
import zlib
from collections.abc import Callable
from typing import Any

import glfw

from . import padwire, usbbus
from .channelnative import BUTTON, MESSAGE, MOVED, SAID, TOTAL, VALUE
from .pads import frames, hid, models

TICK_S = 0.002              # how often an open pad's newest report is looked at
REST_S = 0.02
LOOK_S = 1.0                # how often pads coming and going are looked for

Make = Callable[[], Any]


class PadSource:
    """One pad as a source over `link`; `make` opens its reader (`hid.HidPad`, `padwire.GlfwPad`)."""

    def __init__(self, link: Any, make: Make):
        self.link, self.make = link, make
        self.reader: Any = None
        self.wanted = False
        self._next = 0.0                    # one that ended by itself is opened again from here on
        self._settings = link.port("settings", MESSAGE, out=True)
        self._effects = link.port("effects", VALUE, width=frames.EFFECTS, out=True)
        self._state = link.port("state", MESSAGE)
        self._buttons = {i: link.port(name, BUTTON) for name, i in frames.BUTTONS.items()}
        self._hats = {bit: link.port(name, BUTTON) for name, bit in frames.DIRECTIONS.items()}
        self._ports = {name: link.port(name, kind, width=width) for name, kind, width in (
            ("axes", VALUE, frames.AXES), ("touch", VALUE, frames.TOUCH), ("sensors", VALUE, frames.SENSORS),
            ("turn", TOTAL, frames.TURN), ("sticks", VALUE, 4))}
        self._down: set[int] = set()        # the ports of the buttons held
        self._was: dict[str, tuple[float, ...]] = {}
        self._left = [0.0, 0.0, 0.0]        # what of a turn is less than a step
        self._said: dict[str, Any] | None = None

    def step(self) -> None:
        self.listen()
        if self.wanted and self.reader is None and time.monotonic() >= self._next:
            self.reader = self.make()
        r = self.reader
        if r is not None:
            f = r.latest()
            self._say(r, f)
            if f is not None:
                self._hear(r, f)
            elif not getattr(r, "alive", True):
                r.close()
                self.reader, self._next = None, time.monotonic() + LOOK_S

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                self.open(bool(json.loads(h.value).get("open")))
            elif h.port == self._effects and h.what == MOVED and self.reader is not None:
                self.reader.send(frames.effects_read(h.value))

    def open(self, wanted: bool) -> Any:
        """Read it, or let it go; the reader let go of."""
        if wanted and not self.wanted:
            self._said, self._next = None, 0.0
            self._was.clear()
        self.wanted = wanted
        if not wanted and self.reader is not None:
            r, self.reader = self.reader, None
            self._press(set())
            r.close()
            return r
        return None

    def _say(self, r: Any, f: Any) -> None:
        """How it is, when that is another than last said."""
        now = {"live": f is not None, "full": f is not None and f.full, "transport": r.transport,
               "battery": getattr(f, "battery", -1), "charging": getattr(f, "charging", -1), "note": r.note,
               "name": getattr(r, "name", ""),
               "calibration": frames.calibration_json(getattr(r, "calibration", None)),
               "recentred": bool(getattr(r, "recentred", False))}
        if f is None and self._said is not None:
            now |= {k: self._said[k] for k in ("battery", "charging")}
            now["note"] = now["note"] or self._said["note"]     # (why it ended stands while it is opened again)
            self._press(set())              # silent: no release is coming
        if now != self._said:
            self._said = now
            self.link.say(self._state, json.dumps(now).encode())

    def _press(self, down: set[int]) -> None:
        for port in sorted(self._down - down):
            self.link.up(port)
        for port in sorted(down - self._down):
            self.link.down(port)
        self._down = down

    def _set(self, name: str, *now: float) -> None:
        if self._was.get(name) != now:
            self._was[name] = now
            self.link.set(self._ports[name], *now)

    def _hear(self, r: Any, f: Any) -> None:
        self._set("axes", *map(float, f.axes))
        if f.full:
            self._set("touch", *(v for t in f.touches for v in (float(t.down), float(t.id), float(t.x), float(t.y))))
            self._set("sensors", *map(float, (*f.gyro, *f.accel)))
            turn, n = r.take_turn()
            if n:
                steps = []
                for i, angle in enumerate(turn):
                    want = angle * frames.MICRO + self._left[i]
                    steps.append(round(want))
                    self._left[i] = want - steps[-1]
                self.link.add(self._ports["turn"], *steps, n)
        if f.raw_sticks:
            self._set("sticks", *(float(v) for s in f.raw_sticks for v in s))
        self._press({p for i, p in self._buttons.items() if i < len(f.buttons) and f.buttons[i]}
                    | {p for bit, p in self._hats.items() if f.hat & bit})

    def close(self) -> None:
        r = self.open(False)
        join = getattr(r, "join", None)
        if join is not None:
            join()
        self.link.close()


def _ids(info: dict[str, Any]) -> tuple[int, int]:
    return int(info.get("vendor_id") or 0), int(info.get("product_id") or 0)


def hid_unit(info: dict[str, Any]) -> str:
    """What the pad of hidapi's record `info` is called."""
    vid, pid = _ids(info)
    return frames.unit(vid, pid, "hid", f"{zlib.crc32(bytes(info.get('path') or b'')):08x}", models.by_ids(vid, pid).name)


def wired_unit(vid: int, pid: int) -> str:
    return frames.unit(vid, pid, "usb", "", "360 pad")


class Bus:
    """The pads hidapi and libusb see, looked for on a thread of their own, which a look can hold up."""

    def __init__(self) -> None:
        self.units: dict[str, Make] = {}
        self.hid_ids: set[tuple[int, int]] = set()      # what hidapi reads, so GLFW is not asked for it
        self.error = ""
        self._over = threading.Event()
        self._thread = threading.Thread(target=self._run, name="pads", daemon=True)

    def start(self) -> Bus:
        self.look()
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._over.wait(LOOK_S):
            self.look()

    def look(self) -> None:
        units: dict[str, Make] = {}
        ids: set[tuple[int, int]] = set()
        if hid.available():
            try:
                for d in hid.pad_devices():
                    ids.add(_ids(d))
                    units[hid_unit(d)] = lambda d=d: hid.HidPad(d)
                self.error = ""
            except Exception as e:  # noqa: BLE001 — a look that fails is said, and the next one made
                self.error = f"hid: {type(e).__name__}: {e}"
                units, ids = dict(self.units), self.hid_ids
        for dev in usbbus.units():
            if padwire._is_xinput(dev):
                units[wired_unit(int(dev.idVendor), int(dev.idProduct))] = padwire.WiredPad
                break                                   # (the reader takes the first it finds)
        self.units, self.hid_ids = units, ids

    def close(self) -> None:
        self._over.set()
        self._thread.join(1.0)


def offered(bus: Bus, glfw_on: bool) -> dict[str, Make]:
    """Every pad there now, by its unit's name, and what opens it."""
    out = dict(bus.units)
    for j, (name, vid, pid) in (padwire.joysticks() if glfw_on else {}).items():
        if (vid, pid) not in bus.hid_ids:
            model = models.by_ids(vid, pid)
            out[frames.unit(vid, pid, "glfw", j, name or model.name)] = lambda j=j, m=model: padwire.GlfwPad(j, m)
    return out


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event) -> None:
        why = padwire.start_glfw()
        bus = Bus().start()
        said = ""
        pads: dict[str, PadSource] = {}
        look = float("-inf")
        try:
            while not over.is_set():
                if not why:
                    glfw.poll_events()          # (macOS says what came and went here)
                now = time.monotonic()
                if now >= look:
                    look = now + LOOK_S
                    here = offered(bus, not why)
                    for name in [n for n in pads if n not in here]:
                        pads.pop(name).close()
                    for name, make in here.items():
                        if name not in pads:
                            pads[name] = PadSource(engine.source(f"pad:{name}"), make)
                    for note in (why, bus.error):
                        if note and note not in said:
                            said += note
                            print(f"pads: {note}", file=sys.stderr, flush=True)
                for name, p in list(pads.items()):
                    try:
                        p.step()
                    except Exception as e:  # noqa: BLE001 — one pad never stops the others
                        print(f"pads: {name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
                over.wait(TICK_S if any(p.reader is not None for p in pads.values()) else REST_S)
        finally:
            bus.close()
            for p in pads.values():
                p.close()
            if not why:
                glfw.terminate()
    return run("padsource", "this computer's pads, as sources", work, argv)


if __name__ == "__main__":
    sys.exit(main())
