"""The phases of a zoom that never ends.

A zoom into shapes nested in shapes draws levels, numbered from the one the
view stands on: the dive is `depth` levels in, its whole part the root's
number and its fraction how far the view is toward the next. Everything a
level shows is a function of its number below the root and of phases that
are kept in a period, so the picture a whole period further in is the same
picture and nothing grows with time.

Two turns a level can take, each a function of its number j below the root:

- a constant twist per level: `(j − fract(depth)) × twist + turn`, `turn` the
  integral of dive × twist. With the twist still, a level keeps its place as
  the dive passes it; a twist step turns a level by its depth × the step.
- a spin that grows with depth: `j × spin + carry`. `carry` (`carried_step`)
  holds what a continuous function of the two wrapped phases cannot: each
  level turns at (its depth below the dive) × the spin's rate, through the
  dive passing a level and the spin wrapping.

The effects' `@clock` lines (fx.py) and a nested shape (nest.py) both keep
their phases by these.
"""

from __future__ import annotations

import math
from dataclasses import dataclass


def carried_step(ladder: tuple[float, float], source: tuple[float, float]) -> float:
    """One frame's step of a carried phase, from its ladder's and its source's
    (phase before, step). The ladder counts levels of a zoom and the source is
    a phase s; level j below the ladder's whole part reads `j * s + carried`,
    and this step is the one that turns every level at (its depth below the
    ladder's phase) x the source's rate: nothing where the ladder stands, more
    the deeper, and unbroken as the ladder passes a whole number and every
    level's j moves by one."""
    d0, dd = ladder
    s0, ds = source
    k0 = math.floor(d0)
    return -(d0 + 0.5 * dd - k0) * ds + (math.floor(d0 + dd) - k0) * (s0 + ds)


@dataclass
class Ladder:
    """A dive's phases: `depth` in levels, kept in [0, period); `turn`, the
    integral of dive × twist, in the twist's unit, kept in [0, 360); `spin`,
    in turns, kept in [0, 1), and its `carry`."""

    depth: float = 0.0
    turn: float = 0.0
    spin: float = 0.0
    carry: float = 0.0

    def advance(self, dt: float, dive: float, twist: float, spin: float,
                period: float = 2.0) -> None:
        """The phases `dt` seconds on, at `dive` levels a second, `twist`
        degrees a level and `spin` turns a second."""
        dd, ds = dt * dive, dt * spin
        self.carry = (self.carry + carried_step((self.depth, dd), (self.spin, ds))) % 1.0
        self.depth = (self.depth + dd) % period
        self.turn = (self.turn + dd * twist) % 360.0
        self.spin = (self.spin + ds) % 1.0

    @property
    def root(self) -> int:
        """The root's number: the level the view stands on."""
        return math.floor(self.depth)

    @property
    def toward(self) -> float:
        """How far the view is from the root toward the next level, 0 … 1."""
        return self.depth - math.floor(self.depth)
