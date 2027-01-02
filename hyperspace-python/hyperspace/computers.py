"""Other computers: which ones this one is paired with, and by what keys.

A source (`sources`) may run on another computer than the engine. The two are paired once, by a
code the engine's panel shows and a person types at the other (`hyperspace sources pair`); from
then on each knows the other by its public key, all that passes between them is encrypted, and the
other's sources come and go as this computer's own do.

**What is kept.** The secret key is `KEY_FILE` in the machine home, mode 0600, made when it is first
needed; whoever has it is this computer, so it goes nowhere else. The rest is the ``computers``
namespace of ``machine.json``::

    "paired": {"<public key>": "studio"}                            the computers let in here
    "engine": {"host": "stage.local", "key": "…", "name": "stage"}  the one this computer's sources go to

**The engine's end** is `Computers`, which the frame thread asks. It listens only while a computer is
paired, at `PORT` on every network this one is on, and takes a pairing at `PAIR_PORT` only while a
code is shown. A paired computer's programs say what their hardware does and hear what the engine
sets; they can command nothing (`native/hs_channel/src/intake.rs`).

Imports `channelnative`, `machinestore` and the pads' names (`pads.frames`)."""

from __future__ import annotations

import contextlib
import os
import platform
import re
import secrets
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, NamedTuple

from . import machinestore
from .channelnative import Card, Keys, keys, pair
from .pads import frames

KEY_FILE = "computer.key"
PORT, PAIR_PORT = 47800, 47801
CODE_S = 300.0                  # how long a code is good
PAIRED, ENGINE = "paired", "engine"
WORDS = {"kinect": "Kinect", "kinect2": "Kinect v2", "leap": "Ultraleap"}   # a bus whose units have no name of their own


def name() -> str:
    """What this computer is called at the other."""
    said = re.sub(r"[^A-Za-z0-9 _-]+", "-", platform.node().partition(".")[0]).strip("- ")
    return said[:40] or "computer"


def host() -> str:
    """How another computer on this network finds this one: its name, which a Mac answers to."""
    node = platform.node().partition(".")[0] or "localhost"
    return f"{node}.local" if sys.platform == "darwin" else node


def own_keys(home: Path) -> Keys:
    """This computer's keys, made the first time."""
    path = Path(home) / KEY_FILE
    with contextlib.suppress(FileNotFoundError):
        public, secret = path.read_text().split()
        return Keys(public, secret)
    made = keys()
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write(f"{made.public}\n{made.secret}\n")
    return made


def _kept(home: Path, what: str) -> dict[str, Any]:
    got = machinestore.read(home, machinestore.COMPUTERS).get(what)
    return got if isinstance(got, dict) else {}


def paired(home: Path) -> list[Card]:
    """The computers let in here."""
    return [Card(k, n) for k, n in _kept(home, PAIRED).items() if isinstance(n, str) and len(k) == 40]


class Engine(NamedTuple):
    """The engine on another computer that this one's sources go to."""

    host: str
    key: str
    name: str


def engine(home: Path) -> Engine | None:
    got = _kept(home, ENGINE)
    try:
        return Engine(str(got["host"]), str(got["key"]), str(got["name"]))
    except KeyError:
        return None


def pair_with(home: Path, host: str, code: str) -> Engine:
    """Pair this computer with the engine at `host`, which shows `code`. Waits for it; raises
    `RuntimeError` in words."""
    got = pair(f"tcp://{host}:{PAIR_PORT}", code, Card(own_keys(home).public, name()))
    at = Engine(host, got.key, got.name)
    machinestore.write(home, machinestore.COMPUTERS, {ENGINE: at._asdict()})
    return at


def leave(home: Path) -> None:
    """This computer's sources go to no other's engine any more."""
    machinestore.write(home, machinestore.COMPUTERS, {ENGINE: {}})


class Computers:
    """The engine's end. `follow` once a frame; the rest as a person asks."""

    # the buses that are there whenever their program runs, with nothing plugged in
    PROGRAMS = ("osc", "rekordbox", "feeds")

    def __init__(self, home: Path | None, *, clock: Callable[[], float] = time.monotonic,
                 ports: tuple[int, int] = (PORT, PAIR_PORT)):
        self.home, self.clock, self.ports = home, clock, ports
        self.cards = paired(home) if home is not None else []
        self.intake: Any = None
        self.hub: Any = None
        self.at = ""                    # where it listens, and where a pairing is taken
        self.pairing_at = ""
        self.code = ""                  # the one shown now
        self.until = 0.0
        self.error = ""                 # why it does not listen, or how the last pairing ended

    def follow(self, server: Any) -> None:
        """`server` is the control server now open, or None (`surface.wire.server.Server`)."""
        intake = getattr(server, "intake", None)
        if intake is not self.intake:
            self.intake, self.hub = intake, getattr(server, "hub", None)
            self.at = self.pairing_at = self.code = ""
            if intake is not None:
                self._listen()
        if self.code:
            self._look()

    def _listen(self) -> None:
        """Let in who is paired, and listen while anyone is."""
        self.intake.admit_machines(self.cards)
        if self.home is None or bool(self.at) == bool(self.cards):
            return
        try:
            self.at = self.intake.listen(f"tcp://*:{self.ports[0]}" if self.cards else "",
                                         own_keys(self.home).secret)
        except (RuntimeError, OSError) as e:
            self.error = f"not listening for other computers: {e}"

    def _look(self) -> None:
        """How the pairing goes."""
        how = self.intake.pairing()
        if how.guest is not None:
            self._keep(how.guest)
        elif not how.open:
            self.stop("too many wrong codes: pair again for a new one")
        elif self.clock() >= self.until:
            self.stop("the code was not used in time")

    def _keep(self, guest: Card) -> None:
        taken = {c.name for c in self.cards if c.key != guest.key}
        n, called = 1, guest.name
        while called in taken:
            n += 1
            called = f"{guest.name}-{n}"
        why = self._write([*(c for c in self.cards if c.key != guest.key), Card(guest.key, called)])
        self.stop(why)

    def _write(self, cards: list[Card]) -> str:
        """`cards` are those paired from now on; why not, in words."""
        try:
            machinestore.write(self.home, machinestore.COMPUTERS, {PAIRED: {c.key: c.name for c in cards}})
        except OSError as e:
            return str(e)
        self.cards = cards
        self._listen()
        return ""

    def pair(self) -> str:
        """Show a new code and take the computer that knows it; why not, in words."""
        if self.intake is None or self.home is None:
            return "this engine serves no control, so no other computer can be paired"
        code = f"{secrets.randbelow(10**6):06d}"
        try:
            self.pairing_at = self.intake.pair(f"tcp://*:{self.ports[1]}", code,
                                               Card(own_keys(self.home).public, name()))
        except (RuntimeError, OSError) as e:
            return f"no pairing: {e}"
        self.code, self.until, self.error = code, self.clock() + CODE_S, ""
        return ""

    def stop(self, why: str = "") -> None:
        """No code is shown any more."""
        self.code = self.pairing_at = ""
        self.error = why
        if self.intake is not None:
            self.intake.pair("", "", None)

    def forget(self, key: str) -> str:
        """The computer with this key is let in no more; why not, in words."""
        if all(c.key != key for c in self.cards):
            return "no such computer is paired"
        return self._write([c for c in self.cards if c.key != key])

    def read(self) -> dict[str, Any]:
        """As the SYSTEM page draws it: this computer's ``name`` and ``host``; the ``code`` shown and the seconds
        ``left`` of it; ``error``; and ``paired``, each one's ``key``, ``name`` and the ``sources``
        it has here now."""
        links = self.hub.links.values() if self.hub is not None else ()
        here: dict[str, list[str]] = {}
        for link in list(links):
            if link.open and link.machine:
                bus = link.name.partition(":")[0]
                if bus not in self.PROGRAMS:
                    pad = frames.parse(link.unit) if bus == "pad" else None
                    here.setdefault(link.machine, []).append(pad[-1] if pad else WORDS.get(bus) or link.unit)
        return {"name": name(), "host": host(), "code": self.code, "left": max(0, round(self.until - self.clock())) if self.code else 0,
                "error": self.error,
                "paired": [{"key": c.key, "name": c.name, "sources": here.get(c.name, [])} for c in self.cards]}

    def targets(self) -> list[tuple]:
        return [(self, "computers", "Computers")]
