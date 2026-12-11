"""A ramp: an engine-side glide on a param's base, stepped once a frame in the
scene-setter slot, so a client sends one command and never a write a frame.

A `Glide` moves a continuous param's base from where it was to its goal, by
straight steps in the param's norm (the short way round on a wrapped range),
over a time in seconds or in beats on the one clock (`tempo.Clock.beat`,
which follows Link; bars are beats × the meter's beats to the bar, fixed when
the ramp starts). A choice or a toggle holds still and switches at the end.
The last step lands the goal exactly, as `set` would.

It ends early, writing nothing more, when:

- anyone else writes the param: its base reads more than a detent from what
  the glide last wrote (a choice or a toggle: any change), the rule a desk's
  knob glide keeps;
- it is cancelled (`cancel`);
- the param goes (a load, a node deleted): the registry no longer holds it.

The glides a batch starts share one undo step, held open while any of them
runs (`Hold`, `undo.keep_open`) and closed when the last ends.

Imports `params` and `undo`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import undo
from ..params import Kind, Param


@dataclass
class Hold:
    """The undo step a batch's glides keep open: `stack` the deck's `Undo`
    (None: none held), `live` how many of its glides still run."""

    stack: Any = None
    live: int = 0
    held: bool = False

    def ended(self) -> None:
        """Something else closed the step (an undo, another hold): the glides
        run on, under no step of their own."""
        self.held = False

    def done(self) -> None:
        """One of its glides ended; the last closes the step."""
        self.live -= 1
        if self.live <= 0 and self.held and self.stack is not None:
            self.held = False
            undo.let_close(self.stack)


@dataclass
class Glide:
    """`param` on `deck` from norm `start` to norm `goal`, over `length` in
    `unit` (``s`` or ``beats``) from `t0`; `final` lands the goal exactly."""

    param: Param
    deck: Any
    client: str
    start: float
    goal: float
    t0: float
    length: float
    unit: str
    final: Callable[[], Any]
    hold: Hold
    last: float = field(init=False)
    ended: bool = field(default=False, init=False)

    def __post_init__(self) -> None:
        self.last = self.start

    def at(self, now: float) -> float:
        """The clock's reading in this glide's unit."""
        if self.unit == "beats":
            clock = getattr(self.deck, "clock", None)
            return float(clock.beat()) if clock is not None else now
        return now

    def interrupted(self) -> bool:
        """Has anyone else written the param since this glide last did?"""
        p = self.param
        if self.deck.reg.get(p.id) is not p:
            return True
        steps = max(p.steps, 1)
        now = p.norm
        if p.kind is not Kind.CONTINUOUS:
            return round(now * steps) != round(self.last * steps)
        d = abs(now - self.last)
        d = min(d, 1.0 - d) if p.wrap else d
        return d > 1.0 / steps + 1e-9

    def step(self, now: float) -> bool:
        """One frame's move; True when the glide is over."""
        if self.ended:
            return True
        if self.interrupted():
            return self.end()
        k = (self.at(now) - self.t0) / self.length if self.length > 0 else 1.0
        if k >= 1.0:
            self.final()
            return self.end()
        p = self.param
        if p.kind is Kind.CONTINUOUS:
            d = self.goal - self.start
            if p.wrap:
                d = (d + 0.5) % 1.0 - 0.5           # the short way round
            u = self.start + d * max(k, 0.0)
            u = u % 1.0 if p.wrap else min(max(u, 0.0), 1.0)
            p.set(p._value_of_norm(u))
            self.last = p.norm
        return False

    def end(self) -> bool:
        if not self.ended:
            self.ended = True
            self.hold.done()
        return True
