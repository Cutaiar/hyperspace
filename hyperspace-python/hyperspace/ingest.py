"""The lanes the control API's clients feed: a performer's input as fast as
its source moves it (a DAW's host lanes, an XY pad held), into the sources
under ``control:<prefix>.<lane>`` (`SCHEME`), where a routing row makes a
lane a performer of a param as an OSC or a MIDI lane is. The scheme is
reserved: no unit's role is ``control`` (`devicecatalog.CONTROL`) and no OSC
device may take it, so no device's rows can mean these lanes. Nothing here
writes a base, and nothing here is saved: a route that reads a lane is the
patch's, a desk row that reads one the meta controller's, the lane itself
never, and a lane's value is never an undo step.

`Lanes` is the store the wire's ingest (`surface.wire.server`) writes each
value into (`put`) and the control device publishes in the feed slot
(`publish`), every deck's alike. A lane is made by its first value: a name
of `LANE` form (no dot, so ``<prefix>.<lane>`` is one owner's), at most
`MAX_LANES` an owner. It holds its last value, as an OSC axis does, and
goes with its owner (`drop`); a lane no value has reached for `STALE_S`,
or one gone, is `stale`, which the panel marks where a route reads it.
Latest wins per lane, except that a value
whose host time `at` is older than the newest the lane has had never
replaces it; a value with no `at` stands and leaves that `at` as it was.
A lane given None is **let go**: it reads NaN, as an axis out of view does, so
every row on it stops acting and its param is back on its base, until the
lane's next value.

A Learn armed while lanes move (`learn`) takes a lane a value moved
`LEARN_TRAVEL` from where it was when that arm began. An owner whose lanes
are faders (`fader`: a DAW plugin's slots) learns each as the param's fader,
end to end, on a target centred on zero too.

Imports `devices` (`Port`) and `devicecatalog` (the scheme's name), nothing else of the app."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Hashable, Mapping
from types import MappingProxyType
from typing import Any

from .devicecatalog import CONTROL
from .devices import Port

SCHEME = CONTROL

MAX_LANES = 32             # the lanes one owner feeds
LANE = re.compile(r"[A-Za-z0-9_-]{1,32}")   # a lane's name: no dot
STALE_S = 1.0             # a lane no value reached for this long is stale: its client stopped or went
LEARN_TRAVEL = 0.25        # a lane this far from where it was when a Learn was armed completes it


def unpublish(sources: Any, scheme: str) -> None:
    """Nothing under `scheme` in `sources`: no lanes, no names."""
    for d in (sources.feeds, sources.labels, sources.rests, sources.names):
        d.pop(scheme, None)


class Lanes:
    """The lanes clients feed under `scheme` (see the module): `order` their names in
    index order, `names` name → index (a new dict whenever a lane comes or
    goes), `values` on 0–1 (NaN: let go), `ats` each lane's newest host time (None: none
    said), `moved` the lanes a value reached since `begin`, `late` the
    values refused for an older host time."""

    def __init__(self, scheme: str = SCHEME) -> None:
        self.scheme = scheme
        self.order: list[str] = []
        self.names: dict[str, int] = {}
        self.values: list[float] = []
        self.ats: list[float | None] = []
        self.moved: set[int] = set()
        self.late = 0
        self.heard: dict[str, float] = {}                  # lane → when a value last reached it (monotonic)
        self.owned: dict[Hashable, dict[str, str]] = {}     # owner → its lane's name → the lane
        self.armed: tuple[Any, dict[str, float]] | None = None

    # on the class, and replaced rather than changed: `Lanes` from before a hot reload have them
    faders: frozenset[Hashable] = frozenset()     # the owners whose lanes are faders
    # owner → the name of a lane it has not made yet → the host time it was let go at
    unmade: Mapping[Hashable, Mapping[str, float]] = MappingProxyType({})

    def fader(self, owner: Hashable) -> None:
        """`owner`'s lanes are faders, for a Learn that takes one."""
        self.faders = self.faders | {owner}

    def begin(self) -> None:
        """A frame's values start: nothing has moved."""
        self.moved = set()

    def put(self, owner: Hashable, prefix: str, name: Any, v: float | None, at: float | None,
            now: float | None = None) -> bool:
        """`owner`'s lane `name` (``<prefix>.<name>``, made by this value)
        given `v` (None: let go), read at host time `at`, reaching the engine at `now`
        (monotonic; None: now). False when the lane cannot be made: a name
        not of `LANE` form, `MAX_LANES` the owner's already, or nothing to let go.
        A lane let go before any value made it stays unmade, and a value read
        before that does not make it: the two may come by different sockets."""
        mine = self.owned.setdefault(owner, {})
        full = mine.get(name)
        if full is None:
            if not isinstance(name, str) or not LANE.fullmatch(name) or len(mine) >= MAX_LANES:
                return False
            let_go = self.unmade.get(owner, {})
            if v is None:
                if at is None or (name not in let_go and len(let_go) >= MAX_LANES):
                    return False
                self.unmade = {**self.unmade, owner: {**let_go, name: max(at, let_go.get(name, at))}}
                return True
            if name in let_go:
                if at is not None and at < let_go[name]:
                    self.late += 1
                    return True
                self.unmade = {**self.unmade, owner: {k: t for k, t in let_go.items() if k != name}}
            full = mine[name] = f"{prefix}.{name}"
            self.names = {**self.names, full: len(self.order)}
            self.order.append(full)
            self.values.append(0.0)
            self.ats.append(None)
        i = self.names[full]
        self.heard[full] = time.monotonic() if now is None else now
        was = self.ats[i]
        if at is not None and was is not None and at < was:
            self.late += 1
            return True
        self.values[i] = math.nan if v is None else 0.0 if v < 0.0 else min(v, 1.0)
        if at is not None:
            self.ats[i] = at
        self.moved.add(i)
        return True

    def drop(self, owner: Hashable) -> None:
        """`owner`'s lanes gone, the others kept in their order (and what
        moved since `begin` among them)."""
        self.faders = self.faders - {owner}
        self.unmade = {o: names for o, names in self.unmade.items() if o != owner}
        mine = self.owned.pop(owner, None)
        if not mine:
            return
        gone = set(mine.values())
        for full in gone:
            self.heard.pop(full, None)
        keep = [i for i, full in enumerate(self.order) if full not in gone]
        now = {old: new for new, old in enumerate(keep)}
        self.order = [self.order[i] for i in keep]
        self.values = [self.values[i] for i in keep]
        self.ats = [self.ats[i] for i in keep]
        self.names = {full: i for i, full in enumerate(self.order)}
        self.moved = {now[i] for i in self.moved if i in now}

    def stale(self, full: str, now: float | None = None) -> bool:
        """Whether lane `full` (``<prefix>.<name>``) is gone, or no value has
        reached it for `STALE_S` by `now` (monotonic; None: now)."""
        heard = self.heard.get(full)
        return heard is None or (time.monotonic() if now is None else now) - heard > STALE_S

    def publish(self, sources: Any) -> None:
        """The lanes under `scheme` in `sources` (the feed slot): their
        names, labels and rests when they changed, then the vector; nothing
        under the scheme while there is no lane."""
        scheme = self.scheme
        if not self.order:
            unpublish(sources, scheme)
            return
        if sources.names.get(scheme) is not self.names:
            sources.labels[scheme] = list(self.order)
            sources.rests[scheme] = [0.0] * len(self.order)
            sources.names[scheme] = self.names
        sources.feed(scheme, self.values)

    @property
    def ports(self) -> tuple[Port, ...]:
        return tuple(Port(full, full, group="clients", scheme=self.scheme) for full in self.order)

    def learn(self, learn: Any) -> None:
        """An armed Learn a lane may complete: one a value moved
        `LEARN_TRAVEL` from where it was when the arm began (a lane made
        since: from its first value) lands a route on it (`surface.controller.Door.land_lane`).
        Arming again, another param or the same, reads the lanes afresh. A lane
        let go is where it was for none: its next value is its first."""
        if learn is None or getattr(learn, "learning", None) is None:
            self.armed = None
            return
        arm = (learn.learning, getattr(learn, "armed_n", 0))
        if self.armed is None or self.armed[0] != arm:
            self.armed = (arm, dict(zip(self.order, self.values, strict=True)))
        if not self.moved or not learn.routable(learn.target_for(learn.learning)):
            return
        was = self.armed[1]
        for i in sorted(self.moved):
            full, v = self.order[i], self.values[i]
            source = f"{self.scheme}:{full}"
            if math.isnan(v):
                was.pop(full, None)
                continue
            if math.isnan(was.get(full, 0.0)):
                was[full] = v
            if abs(v - was.setdefault(full, v)) >= LEARN_TRAVEL and learn.accepts(source):
                learn.land_lane(source, fader=any(full in self.owned.get(o, {}).values()
                                                  for o in self.faders))
                return
