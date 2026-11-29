"""A booted app with a second deck, every holder pointed at deck 1."""

from types import SimpleNamespace

from hyperspace import lfo
from hyperspace.deck import Deck, MetaController

DESK = "apc40"


def _pointed(r) -> SimpleNamespace:
    """`boot` plus deck 2, and every holder there is headless given its
    pointer, as `app.main` does: all on deck 1."""
    second = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, second)
    r.meta_undo = meta.undo                # (`boot`'s stood in until there was a meta controller)
    r.lib.pointer = meta.panel_pointer
    r.midi.point(meta.pointer(DESK), meta.panel_pointer)
    return SimpleNamespace(r=r, meta=meta, one=r.deck, two=second)
