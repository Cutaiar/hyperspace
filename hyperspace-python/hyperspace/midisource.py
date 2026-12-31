"""The source of this computer's MIDI controllers: a program of its own that holds their ports and
speaks only the channel, so the engine reads no MIDI and a controller need not be plugged into its
computer.

    python -m hyperspace.midisource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). Every MIDI input is offered to the
engine as a source called ``midi:<port>`` (`offered`), and its port is opened when the engine asks.

**A desk** (`DeskSource`) declares:

- ``settings`` (out, a message): JSON, ``{"open": true, "profile": "apc40", "idle": …}``: hold the
  port, or with ``open`` false let it go. Nothing is read from a port that was not asked for.
- ``state`` (a message): JSON, ``on`` whether the port is held, its ``name``, an ``error`` in words,
  and ``run``, a number that moves each time the device was woken: a reconnect, or a desk put back
  into its mode after a power cycle (``why`` says which). Everything about the device starts again
  then.
- its controls, each named as a mapping row names it. A button (``note:<ch>:<n>``) is pressed and
  let go. A knob or fader is a value from 0 to 127 (``cc:<ch>:<n>``), pitch bend one from 0 to 16383
  (``pitch:<ch>``), and an endless encoder a total of steps. **A CC of a device this program does
  not know is a message of one byte**, not a value: it may be an encoder's steps, a button or half
  of a 14-bit fader, so every one has to arrive, in order.
- its lights (out): ``led:<ch>:<n>`` and ``ring:<ch>:<n>``, a value from 0 to 127, and
  ``style:<ch>:<n>``, a ring's. A device this program does not know has none.

What only the device's own cable can know stays here: the message that puts it in its mode and the
one that takes it out, a power cycle found out, every light sent again after one, and the idle
animation (`idle_lights`), which plays while no hand is on it and gives the lights back.

Imports nothing of the engine's: `channelnative`, `midiports`, `idle_lights` and the devices' own
leaves."""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from collections.abc import Callable, Iterable
from pathlib import Path
from typing import Any

import mido

from . import apc40spec, apc40wire, generic, idle_lights
from .channelnative import BUTTON, MESSAGE, SAID, TOTAL, VALUE, Source
from .midiports import Ports, port_names

# a profile's own side of the cable; one with none is a device this program knows nothing of
WIRES = {"apc40": apc40wire, "generic": None}
IDLE_SETS = {"apc40": apc40spec.IDLE_SET, "generic": generic.IDLE_SET}
OURS = "hyperspace"     # a virtual port of our own is listed as an input too: never a desk
REENTER_S = 2.0         # a desk is put back into its mode at most this often
TICK_S = 0.002          # how often the ports are read, a desk being there
LOOK_S = 1.0            # how often the ports are listed
REST_S = 0.05           # how often anything is looked at with no desk


def offered(names: Iterable[str]) -> list[str]:
    """The MIDI inputs that may be controllers."""
    return [n for n in names if OURS not in n.lower()]


class DeskSource:
    """One MIDI port as a source over `link` (`channelnative.Source`, or what stands in for one).
    `inp` and `out` may be injected."""

    def __init__(self, link: Any, port: str, *, inp: Any = None, out: Any = None,
                 clock: Callable[[], float] = time.monotonic):
        self.link, self.clock = link, clock
        self.ports = Ports(port, port, inp=inp, out=out, clock=clock)
        self.wire: Any = None
        self.idle: idle_lights.IdleLights | None = None
        self.asked: dict[str, Any] | None = None      # the settings held to; None: not to be open
        self.run = 0
        self.lights: dict[tuple[str, int, int], int] = {}      # what the engine set last
        self.down: set[tuple[int, int]] = set()                # the buttons held, as the device says
        self.woken = float("-inf")
        self._on = False
        self._said: dict[str, Any] | None = None
        self._in: dict[tuple[str, int, int], tuple[int, int]] = {}     # a control → its port and kind
        self._outs: dict[int, tuple[str, int, int]] = {}               # a light's port → which
        self._settings = link.port("settings", MESSAGE, out=True)
        self._state = link.port("state", MESSAGE)

    # ---- what the engine asks ----

    def step(self) -> None:
        """One look: what the engine said, then what the device did."""
        self.listen()
        if self.asked is None:
            return
        if not self.ports.on:
            if self._on:
                self._lost()
            if self.ports.retry():
                self._wake("")
        if self.ports.on:
            self._read()
        self._say_state()

    def listen(self) -> None:
        for h in self.link.received():
            if h.port == self._settings and h.what == SAID:
                self._ask(json.loads(h.value))
            elif h.port in self._outs:
                self._light(self._outs[h.port], round(h.value[0]))

    def _ask(self, settings: dict[str, Any]) -> None:
        if not settings.get("open"):
            self.close()
            return
        self._said = None                       # an engine that asks has not heard it, or not lately
        if settings != self.asked:
            self.close()
            self.asked = settings
            self.wire = WIRES.get(str(settings.get("profile")))
            self.idle = idle_lights.from_entry(settings.get("idle"),
                                               default_set=IDLE_SETS.get(str(settings.get("profile"))))
            for kind, channel, number, endless in self.wire.controls() if self.wire is not None else ():
                self._declare(kind, channel, number, TOTAL if endless else BUTTON if kind == "note" else VALUE)
            if self.ports.injected or self.ports.connect():
                self._wake("")
        self._say_state()

    def _say_state(self, why: str = "") -> None:
        now = {"on": self._on, "name": self.ports.name, "error": self.ports.error, "run": self.run}
        if now != self._said or why:
            self._said = now
            self.link.say(self._state, json.dumps({**now, **({"why": why} if why else {})}).encode())

    def _declare(self, kind: str, channel: int, number: int, how: int) -> tuple[int, int]:
        key = (kind, channel, number)
        got = self._in.get(key)
        if got is None:
            name = f"pitch:{channel}" if kind == "pitch" else f"{kind}:{channel}:{number}"
            got = self._in[key] = (self.link.port(name, how), how)
            if self.wire is not None:
                lit = ("led",) if kind == "note" else ("ring", "style") if self.wire.ring_setup(channel, number, 0) else ()
                for light in lit:
                    self._outs[self.link.port(f"{light}:{channel}:{number}", VALUE, out=True)] = (light, channel, number)
        return got

    # ---- the device, there and gone ----

    def _wake(self, why: str) -> None:
        """The device's mode, and every light as the engine has it. What was held is let go: after
        this no release is coming."""
        self._let_go()
        self._on, self.run, self.woken = True, self.run + 1, self.clock()
        if self.wire is not None:
            for m in self.wire.enter():
                self.ports.send(m)
            self._relight()
        if self.idle is not None:
            self.idle.forget_sent()
        self._say_state(why)

    def _lost(self) -> None:
        self._let_go()
        self._on = False

    def _let_go(self) -> None:
        for channel, number in sorted(self.down):
            self.link.up(self._declare("note", channel, number, BUTTON)[0])
        self.down.clear()

    def close(self) -> None:
        """The device left as a plain controller for the next program, and its port let go."""
        self._lost()
        idle, self.idle = self.idle, None
        if idle is not None:
            self._send_idle(idle.end_now())         # no frame of it is left lit
            idle.close()
        if self.asked is not None and self.wire is not None:
            for m in self.wire.leave():
                self.ports.send(m)
        if self.asked is not None:
            self.ports.close()
            self.asked = None
            self.lights.clear()
            self._say_state()

    # ---- its lights ----

    def _light(self, which: tuple[str, int, int], v: int) -> None:
        self.lights[which] = v
        if self._on and not (self.idle is not None and self.idle.running):
            self._send_light(which, v)

    def _send_light(self, which: tuple[str, int, int], v: int) -> None:
        light, channel, number = which
        if light == "led":
            self.ports.send(mido.Message("note_on", channel=channel, note=number, velocity=v))
        elif light == "ring":
            self.ports.send(mido.Message("control_change", channel=channel, control=number, value=v))
        else:
            for m in self.wire.ring_setup(channel, number, v):
                self.ports.send(m)

    def _relight(self) -> None:
        for which, v in self.lights.items():
            self._send_light(which, v)

    def _send_idle(self, messages: Iterable[idle_lights.Message]) -> None:
        for kind, channel, number, v in messages:
            self.ports.send(mido.Message("control_change", channel=channel, control=number, value=v) if kind == "cc"
                            else mido.Message("note_on", channel=channel, note=number, velocity=v))

    def _play_idle(self, touched: bool) -> None:
        idle = self.idle
        if idle is None:
            return
        if touched:
            idle.touched()
        self._send_idle(idle.tick())
        if idle.ended:
            self._relight()

    def _is_touch(self, m: Any) -> bool:
        """Does this message end the idle animation (`IdleLights.is_touch`)? A clock tick never
        does, a fader's twitch doesn't; a press or a SysEx does."""
        idle = self.idle
        if idle is None or m.type in ("clock", "active_sensing"):
            return False
        if m.type == "control_change":
            return idle.is_touch("cc", m.channel, m.control, m.value)
        if m.type == "pitchwheel":
            return idle.is_touch("pitch", m.channel, 0, (m.pitch + 8192) >> 7)
        return True

    # ---- what it did ----

    def _read(self) -> None:
        touched = False
        for m in self.ports.recv():
            touched = self._is_touch(m) or touched
            self._hear(m)
        self._play_idle(touched)

    def _hear(self, m: Any) -> None:
        if m.type == "control_change":
            kind, number, value = "cc", m.control, m.value
        elif m.type in ("note_on", "note_off"):
            kind, number, value = "note", m.note, m.velocity if m.type == "note_on" else 0
        elif m.type == "pitchwheel":
            kind, number, value = "pitch", 0, m.pitch + 8192
        else:
            return
        channel, wire = m.channel, self.wire
        fell = wire is not None and wire.fell_back(kind, channel, number, value > 0, (channel, number) in self.down)
        if fell and self.clock() - self.woken >= REENTER_S:
            print(f"midi: {self.ports.name} had left the app's mode (it sent a Generic-mode message) — put back",
                  file=sys.stderr, flush=True)
            self._wake("mode")
        if wire is not None:
            channel = wire.in_channel(kind, channel, number)
        port, how = self._declare(kind, channel, number,
                                  BUTTON if kind == "note" else VALUE if kind == "pitch" or wire is not None else MESSAGE)
        if how == BUTTON:
            if value > 0:
                self.down.add((channel, number))
                self.link.down(port, value / 127.0)
            if value == 0 or (wire is not None and fell and number in wire.MODE0_TOGGLES):
                # (a toggle's press that gave the fall-back away is a whole press: its release,
                # from a desk in its mode now, never comes)
                self.down.discard((channel, number))
                self.link.up(port)
        elif how == TOTAL:
            self.link.add(port, value if value < 64 else value - 128)
        elif how == MESSAGE:
            self.link.say(port, bytes((value,)))
        else:
            self.link.set(port, float(value))


def _engine(folder: Path) -> tuple[str, str]:
    """Where the engine serving from `folder` is, and the token it lets this user's programs in by."""
    doc = json.loads((folder / "control.json").read_text())
    return doc["cmd"], doc["token"]


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="hyperspace.midisource", description="this computer's MIDI controllers, as sources")
    p.add_argument("--dir", type=Path, required=True, help="the engine's control folder")
    p.add_argument("--supervised", action="store_true", help="go when stdin ends, as it does with the engine")
    args = p.parse_args(argv)
    address, token = _engine(args.dir)
    over = threading.Event()
    if args.supervised:
        def ended() -> None:
            sys.stdin.buffer.read()
            over.set()
        threading.Thread(target=ended, name="engine", daemon=True).start()
    desks: dict[str, DeskSource] = {}
    look, refused = float("-inf"), ""
    try:
        while not over.is_set():
            now = time.monotonic()
            if now >= look:
                look = now + LOOK_S
                seen = port_names()
                if seen.in_why and seen.in_why != refused:
                    print(f"midi: no ports: {seen.in_why}", file=sys.stderr, flush=True)
                refused = seen.in_why
                for name in offered(seen.inputs):
                    if name not in desks:
                        desks[name] = DeskSource(Source(address, f"midi:{name}", token), name)
            for d in desks.values():
                try:
                    d.step()
                except Exception as e:  # noqa: BLE001 — one device never stops the others
                    print(f"midi: {d.ports.name}: {type(e).__name__}: {e}", file=sys.stderr, flush=True)
            over.wait(TICK_S if any(d.asked for d in desks.values()) else REST_S)
    except KeyboardInterrupt:
        pass
    finally:
        for d in desks.values():
            d.close()
            d.link.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
