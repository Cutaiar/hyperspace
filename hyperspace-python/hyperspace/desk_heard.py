"""A generic desk's knobs and faders, as heard: what node mode fills on a desk whose
profile declares none (`generic`).

A profile that knows its device (`apc40`) lists its freedoms in code
(`degrees_of_freedom`). A generic desk has no list until it is played: every CC it sends
is heard here (`HeardControls.hear`), and a control is added once it has said what it is:

  * CC n (n < 32) whose messages come back to back with CC n + 32's on the same channel
    is a 14-bit fader or knob, ``abs14`` on CC n (MIDI 1.0's pair, as `midi.heard_as`);
    that CC n + 32 is then no control of its own. Moved apart, the two are two controls.
  * A control that sends one value twice running is a relative encoder or a jog (an
    absolute control sends only when it moved): never added.
  * Anything else that has sent `MIN_DISTINCT` values is ``abs``.

None of this is decided before `MIN_MSGS` messages, so a 14-bit pair's LSB has time to
arrive and an encoder time to repeat. Controls are kept in the order they were first
confirmed: node mode fills them in that order, so moving the desk's controls left to right
once gives a left-to-right map.

**Where it is kept.** ``<home>/desk-shapes.json``, this Mac's, keyed by the port the entry
names (the hardware, not the role: a role is a row address, the heard controls are what the box is).
Read once at open; every new control is merged into the file on a worker of its own, so the
frame thread never waits on a disk. An entry with no port, or no home, keeps its controls for
the run only.

Imports nothing of the package but `sharedfile`.
"""

from __future__ import annotations

import json
import threading
from itertools import pairwise
from pathlib import Path

from .sharedfile import Worker, put

FILE = "desk-shapes.json"
SCHEMA = "desk-shapes/1"
LSB_OFFSET = 32        # MIDI 1.0: CC n + 32 is CC n's low 7 bits
MIN_MSGS = 6           # messages a control sends before it is judged
MIN_DISTINCT = 3       # values an absolute control has sent by then (a button's CC sends two)
KEEP = 16              # values held per control while it is undecided
ABS, ABS14 = "abs", "abs14"

_worker = Worker("heard desk controls")
_lock = threading.Lock()


def _read(path: Path) -> dict:
    """The file's desks, {} when it is absent, unreadable or another format's."""
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("desks"), dict):
        return {}
    return doc["desks"]


def _valid(rows) -> list[tuple[str, str]]:
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("source"), str) and r.get("op") in (ABS, ABS14):
            out.append((r["source"], r["op"]))
    return out


def _merge_into(path: Path, port: str, controls: list[tuple[str, str]]) -> None:
    """Read, add what `controls` has that the file's entry for `port` lacks, write."""
    with _lock:
        desks = _read(path)
        have = _valid(desks.get(port))
        known = {s for s, _ in have}
        merged = have + [(s, op) for s, op in controls if s not in known]
        # a control the file has as abs that this run heard as a 14-bit pair's LSB goes
        lsbs = _lsbs(merged)
        merged = [(s, op) for s, op in merged if s not in lsbs]
        if merged == have:
            return
        desks[port] = [{"source": s, "op": op} for s, op in merged]
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            put(path, json.dumps({"schema": SCHEMA, "desks": desks}, indent=2) + "\n")
        except OSError:
            pass


def _cc(source: str) -> tuple[int, int] | None:
    scheme, _, rest = source.partition(":")
    ch, _, n = rest.partition(":")
    if scheme != "cc" or not ch.isdigit() or not n.isdigit():
        return None
    return int(ch), int(n)


def _lsbs(controls: list[tuple[str, str]]) -> set[str]:
    """The sources that are a 14-bit control's low half."""
    out = set()
    for s, op in controls:
        at = _cc(s)
        if op == ABS14 and at is not None:
            out.add(f"cc:{at[0]}:{at[1] + LSB_OFFSET}")
    return out


class HeardControls:
    """One desk's heard controls: `controls`, (bare source, op) in the order confirmed."""

    def __init__(self, port: str | None = None, home: Path | str | None = None):
        self.port = port
        self.path = Path(home) / FILE if home is not None and port else None
        self.controls: list[tuple[str, str]] = (
            _valid(_read(self.path).get(port)) if self.path is not None else [])
        self._values: dict[tuple[int, int], list[int]] = {}
        self._pairs: dict[tuple[int, int], int] = {}     # MSB → times its LSB came beside it
        self._prev: tuple[int, int] | None = None
        self._rejected: set[tuple[int, int]] = set()
        self._rev = 0

    @property
    def serial(self) -> int:
        """Moves whenever the controls change: one added, or a low half replaced by its
        14-bit pair (what a cache of the rows keys on)."""
        return self._rev

    def freedoms(self) -> list[tuple[str, ...]]:
        """What node mode fills, as a profile's `degrees_of_freedom` spells them."""
        return [(s,) for s, _ in self.controls]

    def op_of(self, source: str) -> str:
        """The op a row on bare `source` reads it with: ``abs14`` for a 14-bit control."""
        return next((op for s, op in self.controls if s == source), ABS)

    def hear(self, ch: int, number: int, value: int) -> bool:
        """One CC from the desk. True when it confirmed a control just now.

        A 14-bit pair is told by its halves arriving back to back, message after message,
        never by both having been heard at some time: two separate controls n and n + 32
        meet only where one gesture ends and the next begins."""
        key, prev = (ch, number), self._prev
        self._prev = key
        lo = number - LSB_OFFSET if number >= LSB_OFFSET else number
        beside = (prev is not None and prev != key and prev[0] == ch and lo < LSB_OFFSET
                  and {prev[1], number} == {lo, lo + LSB_OFFSET})
        if beside:
            self._pairs[(ch, lo)] = self._pairs.get((ch, lo), 0) + 1
            if number != lo:
                return False                # the low half: its MSB is the control
        if key in self._rejected or self._known(key):
            return False
        vals = self._values.setdefault(key, [])
        vals.append(value)
        del vals[:-KEEP]
        if len(vals) < MIN_MSGS:
            return False
        if number < LSB_OFFSET and self._pairs.get(key, 0) * 2 >= len(vals):
            op = ABS14
        elif any(a == b for a, b in pairwise(vals)):
            self._rejected.add(key)         # an encoder or a jog
            self._values.pop(key, None)
            return False
        elif len(set(vals)) >= MIN_DISTINCT:
            op = ABS
        else:
            return False
        self._values.pop(key, None)
        source = f"cc:{ch}:{number}"
        lsb = f"cc:{ch}:{number + LSB_OFFSET}" if op == ABS14 else None
        self.controls = [c for c in self.controls if c[0] != lsb]
        self.controls.append((source, op))
        self._rev += 1
        self._save()
        return True

    def _known(self, key: tuple[int, int]) -> bool:
        source = f"cc:{key[0]}:{key[1]}"
        return any(s == source for s, _ in self.controls)

    def _save(self) -> None:
        if self.path is None or self.port is None:
            return
        path, port, controls = self.path, self.port, list(self.controls)
        _worker.give(lambda: _merge_into(path, port, controls))


def wait(timeout: float | None = None) -> bool:
    """True once every write given so far has landed (a quit, a test)."""
    return _worker.wait(timeout)
