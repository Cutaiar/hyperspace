"""Rigs for the three undo stacks: `boot` plus deck 2 and the meta controller."""

from types import SimpleNamespace

import pytest

from hyperspace import lfo, undo
from hyperspace.deck import Deck, MetaController
from support.undo import DT, SETTLE, boot


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    second = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, second)
    r.lib.pointer = meta.panel_pointer
    inside = {"meta": False}
    undo.where(lambda: inside["meta"])
    yield SimpleNamespace(r=r, one=r.deck, two=second, meta=meta, inside=inside,
                          reg=r.reg, lib=r.lib)
    undo.by_hand(False)


def go(rig, n: int = SETTLE) -> None:
    """`n` frames of what undo sees: each stack ticked, on the rig's clock."""
    for _ in range(n):
        rig.r.t += DT
        for s in rig.meta.stacks:
            s.tick(rig.r.t)


def here_is_meta(rig, on: bool = True) -> None:
    rig.inside["meta"] = on


def bases(deck) -> dict:
    return deck.reg.snapshot(part="patch")
