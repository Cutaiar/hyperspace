"""A ramp: an engine-side glide on a param's base, stepped once a frame in the
scene-setter slot, so a client sends one command and never a write a frame.

A `Glide` moves a continuous param's base from where it was to its goal, by
straight steps in the param's norm (the short way round on a wrapped range),
over a time in seconds or in beats on the one clock (`tempo.Clock.beat`,
which follows Link; bars are beats × the meter's beats to the bar, fixed when
the ramp starts). Its progress is the time it has seen pass, frame by frame:
a clock that goes back (a downbeat triggered, a nudge) moves it nowhere that
frame, and it goes on from where it was. A choice or a toggle holds still and
switches at the end. The last step lands the goal exactly, as `set` would.

It ends early, writing nothing more, when:

- anyone else writes the param: its base reads more than a detent from what
  the glide last wrote (a choice or a toggle: any change), the rule a desk's
  knob glide keeps;
- it is cancelled (`cancel`), or a new ramp starts on the param;
- the param goes (a load, a node deleted): the registry no longer holds it.

A ramp is a command with a target. Its batch's undo step closes when the
batch lands, holding the base before and the target (`value`): the glide
registers on the undo stack that watches its param (`undo.Undo.glide`), which
reads the param at its target while the glide runs and nobody else has
written it, so the frames between are the command's own and open no step. A
restore that writes the param ends the glide, so an undo mid-ramp cancels it
and puts the before back.

`Hold` is the undo steps a client's gesture holds open (`undo.keep_open`),
from its ``begin`` to its ``end``.

Imports `params` and `undo`."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import undo
from ..params import Kind, Param


@dataclass
class Hold:
    """The undo steps a client's gesture keeps open: `stacks`, the `Undo`s
    held (none: no step held)."""

    stacks: list[Any] = field(default_factory=list)

    def ended(self, stack: Any) -> None:
        """Something else closed the step held on `stack` (an undo, another
        hold, an action's push): the gesture goes on under no step there; a
        step held on another stack stays held."""
        self.stacks = [u for u in self.stacks if u is not stack]

    def close(self) -> None:
        """The gesture is over: every step it holds closes."""
        stacks, self.stacks = self.stacks, []
        for u in stacks:
            undo.let_close(u)


@dataclass
class Glide:
    """`param` on `deck` from norm `start` to norm `goal`, over `length` in
    `unit` (``s`` or ``beats``); `final` lands the goal exactly, writing
    `value` (what `Param.set` is handed, the target as the undo stacks read
    it). `stacks`: the undo stacks it is registered on (`Undo.glide`)."""

    param: Param
    deck: Any
    client: str
    start: float
    goal: float
    length: float
    unit: str
    final: Callable[[], Any]
    value: Any = None
    stacks: list[Any] = field(default_factory=list)
    seen: float = 0.0                  # the time it has seen pass, in `unit`
    last: float = field(init=False)    # the norm it last wrote
    ended: bool = field(default=False, init=False)
    landed: bool = field(default=False, init=False)          # it reached its goal
    _then: float | None = field(default=None, init=False)   # the clock's last reading

    def __post_init__(self) -> None:
        self.last = self.start

    def at(self, now: float) -> float:
        """The clock's reading in this glide's unit."""
        if self.unit == "beats":
            return float(self.deck.clock.beat())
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

    def begin(self, now: float) -> None:
        """Start counting from the clock as it reads now."""
        self._then = self.at(now)

    def step(self, now: float) -> bool:
        """One frame's move; True when the glide is over."""
        if self.ended:
            return True
        if self.interrupted():
            return self.end()
        t = self.at(now)
        if self._then is not None:
            self.seen += max(t - self._then, 0.0)
        self._then = t
        k = self.seen / self.length if self.length > 0 else 1.0
        if k >= 1.0:
            try:
                self.final()
                self.landed = True
            finally:
                self.end()
            return True
        p = self.param
        if p.kind is Kind.CONTINUOUS:
            d = self.goal - self.start
            if p.wrap:
                d = (d + 0.5) % 1.0 - 0.5           # the short way round
            u = self.start + d * k
            u = u % 1.0 if p.wrap else min(max(u, 0.0), 1.0)
            p.set(p._value_of_norm(u))
            self.last = p.norm
        return False

    def end(self, *, settle: bool = False) -> bool:
        """It writes nothing more, and the stacks read its param as it is.
        `settle`: it ended by no one's write or command (it raised), so the
        stacks settle where it stopped (`Undo.unglide`)."""
        if not self.ended:
            self.ended = True
            stacks, self.stacks = self.stacks, []
            for u in stacks:
                u.unglide(self, settle=settle)
        return True
