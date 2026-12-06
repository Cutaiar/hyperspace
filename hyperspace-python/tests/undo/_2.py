"""Helpers the held-control and stack tests of this part share: the single deck over a routed
hand axis (the base chase's rig), the two-deck rig with the meta controller, and the panel
pointed at deck 2."""

from types import SimpleNamespace

import pytest
from support.meta_controller import _pointed
from support.undo import boot, frames

from hyperspace import lfo, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.routing import Binding
from hyperspace.undo import SETTLE_S


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path / "home")


@pytest.fixture()
def stacks(tmp_path):
    r = boot(tmp_path / "home")
    second = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, second)
    r.lib.pointer = meta.panel_pointer
    inside = {"meta": False}
    undo.where(lambda: inside["meta"])
    yield SimpleNamespace(r=r, one=r.deck, two=second, meta=meta, inside=inside,
                          reg=r.reg, lib=r.lib)
    undo.by_hand(False)


@pytest.fixture()
def pointed(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def routed(r, pid="shape.1.bright"):
    """A hand axis pushing `pid` as the real router drives it. `out_value` is its
    reading (rests at 0.5); the frame loop feeds it."""
    for row in r.table.routes_to(pid):
        r.table.remove(row)
    r.table.add(Binding("hand:0", pid, "push", 1.0, rest=0.5))
    r.out_value = [0.5]
    settle_with(r)
    r.undo.clear()
    return r.reg[pid]


def feed(r):
    return lambda _t: [r.out_value[0]] * 16


def go(r, n=1):
    frames(r, n, hand=feed(r))


def settle_with(r):
    go(r, int(SETTLE_S * 60) + 5)


def beside(r):
    """A second deck over `r`'s meta controller, sources and clock, with the same
    route `routed` gives the first."""
    b = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    b.table.add(Binding("hand:0", "shape.1.bright", "push", 1.0, rest=0.5))
    return b


def go_both(r, b, n=2):
    for _ in range(n):
        go(r)
        b.undo.tick(r.t)
        b.router.modulate(None)
        b.reg.apply()
