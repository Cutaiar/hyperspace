"""Helpers the undo tests of this part share: the rig of two decks and the meta controller,
and the key press that reaches it."""

from types import SimpleNamespace

import pytest
from support.undo import boot

from hyperspace import lfo, undo
from hyperspace.deck import Deck, MetaController

BRIGHT = "shape.1.bright"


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


def press(rig) -> None:
    rig.reg["edit.undo"].fire()


def change(reg, pid: str = BRIGHT, n: int = 3) -> None:
    reg[pid].step(n)
