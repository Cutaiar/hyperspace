"""A pad's frame and its Learn with no device between, and a press from a device that is not there."""

from __future__ import annotations

from typing import Any

import hyperspace.gamepad as gp
from hyperspace.routing import Router, held_by
from hyperspace.surface.controller import Bare, Door, Hand


def deliver(router: Router, pad: Any, *a: Any, **how: Any) -> None:
    """`Router.pad`, by a hand on that router's own registry and table."""
    hand = router.__dict__.setdefault("_a_hand", Hand("pad", bare=Bare(router.reg, router.table)).on(None))
    router.pad(pad, *a, hand=hand, **how)


def learn_from(pad: Any, learn: Any, **how: Any) -> bool:
    """`gamepad.learn_from`, through the door a device completes `learn` by."""
    bare = Bare(getattr(learn, "reg", None), getattr(learn, "table", None), learn)
    return gp.learn_from(pad, Door(Hand("pad", bare=bare), learn), **how)


def press_momentary(p: Any, source: str, down: bool) -> None:
    on = held_by(p, source, down)
    if on is not None:
        p.set(on)
