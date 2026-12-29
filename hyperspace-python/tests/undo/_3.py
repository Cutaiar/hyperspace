"""Helpers the latch and on-air undo tests share: the ⌘Z press, a change, the refusal words,
an old step of the room's, an old meta step and a fade across."""

from support.undo_stacks import go, here_is_meta

from hyperspace import undo

BRIGHT = "shape.1.bright"
META = "hands.smooth"


def press(rig) -> None:
    rig.reg["edit.undo"].fire()


def change(reg, pid: str = BRIGHT, n: int = 3) -> None:
    reg[pid].step(n)


def refused_on(u, verb: str, where: str) -> None:
    assert u.latched
    assert u.status == f"nothing to {verb} here yet: make a change {where} first"


def meta_step(rig):
    """An old meta step, made by hand; then the person lets go."""
    undo.by_hand(True)
    here_is_meta(rig)
    change(rig.reg, META)
    go(rig)
    undo.by_hand(False)
    here_is_meta(rig, False)


def room_step(rig):
    """A step of the room's, open to ⌘Z. Returns the param and its value before."""
    p = rig.one.reg[BRIGHT]
    was = p.base
    change(rig.one.reg)
    go(rig)
    assert not rig.one.undo.latched
    return p, was


def fade_across(rig):
    rig.meta.mix.xfade = 1.0
    assert rig.meta.follow_fader()
