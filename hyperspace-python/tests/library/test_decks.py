"""The library seen from a deck: loads and saves on its own deck, pads land off air."""

import json
import math
from types import SimpleNamespace as NS

import pytest
from support.meta_controller import _pointed
from support.pad_learn import ScriptedPad
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import lfo, loadable, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.library import LOADABLE
from hyperspace.params import build_meta
from hyperspace.routing import Bindings


def at(deg: float, r: float = 1.0) -> tuple[float, float]:
    """(x, y) — right and up — of a stick `deg` clockwise from straight up."""
    t = math.radians(deg)
    return r * math.sin(t), r * math.cos(t)


NEAR_NE = at(30)                      # petal holds one sector; blend shares two


def _two_decks(home, launch=None):
    """Two decks as `app.main` builds them: the launch readings on the meta controller's
    registry before any deck's is built."""
    r = boot(home)
    meta_reg = build_meta(r.control, NS(chain=r.chain))
    meta_reg.dial_launch = launch
    first = Deck.build(library=r.lib, control=r.control, audio=NS(chain=r.chain),
                       table=lambda reg: Bindings([]), meta_reg=meta_reg,
                       startup=False, install=False)
    second = Deck.beside(first, lfos=lfo.LFOs(seed=1))
    meta = MetaController(first, second, mix=r.mix)
    r.lib.pointer = meta.panel_pointer
    return NS(lib=r.lib, one=first, two=second, meta=meta)


def _flip(deck, *, left: int, right: int, name: str):
    """A loadable patch of `name` on `deck` with those readings, its path."""
    deck.reg["pad.dial.left"].set(left)
    deck.reg["pad.dial.right"].set(right)
    return deck.loaded_patch.save_as(name)


class Pad(ScriptedPad):
    """A scripted pad its device can poll: no hardware to read."""

    def poll(self) -> None:
        pass


def _pointed_pads(t, *roles):
    """A pad device per role, each on its own pointer, as `app.main` points them."""
    from hyperspace import devices

    ctx = devices.Context(reg=t.one.reg, table=t.one.table)
    made = [devices.PadDevice(role, None, ctx, io=Pad()) for role in roles]
    for d in made:
        d.point(t.meta.pointer(d.role), t.meta.panel_pointer)
    return made


def _reads(dev) -> list[float]:
    """Stick `dev`'s left stick a little past N, polled: its left dial's lanes."""
    dev.io.frame(axes=[NEAR_NE[0], -NEAR_NE[1], 0.0, 0.0, -1.0, -1.0])
    dev.poll(1 / 60, 0.0)
    return dev.io.dials()[:gp.DIAL]


@pytest.fixture()
def rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def _look(deck) -> dict:
    """What a loadable patch is, on one deck: nothing here may move when the other acts."""
    t = deck.table
    return {"bases": deck.reg.snapshot(part="patch"),
            "routes": [b.to_json() for b in t.routes()],
            "desk": [b.to_json() for b in t.desk()],
            "name": deck.loaded_patch.current,
            "landing": deck.loaded_patch.landing[1],
            "labels": dict(deck.loaded_patch.labels),
            "lit": deck.loaded_patch.active_slot,
            "steps": [s.label for s in deck.undo.stack]}


@pytest.mark.parametrize("pad_on, other", [("one", "two"), ("two", "one")])
def test_a_load_on_one_deck_leaves_everything_the_other_deck_shows(tmp_path, pad_on, other):
    t = _two_decks(tmp_path / "home")
    here, there = getattr(t, pad_on), getattr(t, other)
    path = _flip(there, left=1, right=0, name="BLEND LEFT")
    assert json.loads(path.read_text())["values"]["pad.dial.left"] == 1
    there.reg["pad.dial.left"].set(0)
    there.reg["pad.dial.right"].set(1)
    (dev,) = _pointed_pads(t, "pad")
    t.meta.point("pad", here)
    before = _reads(dev)
    assert dev.io.dial_modes == gp.DIAL_DEFAULT
    assert there.loaded_patch.load("BLEND LEFT") == []
    assert there.reg.dial_modes == {"L": "blend", "R": "petal"}   # it landed, there
    assert here.reg.dial_modes == gp.DIAL_DEFAULT                 # and not here
    assert _reads(dev) == before and dev.io.dial_modes == gp.DIAL_DEFAULT
    # the same pad moved over reads that deck: its stick's lanes change with it
    t.meta.point("pad", there)
    after = _reads(dev)
    assert dev.io.dial_modes == {"L": "blend", "R": "petal"} and after != before
    assert [v > 0 for v in before].count(True) == 1 and [v > 0 for v in after].count(True) == 2


def test_a_new_patch_on_a_deck_is_one_undo_step_there(rig):
    one, two, lib = rig.one, rig.two, rig.r.lib
    before, prior = _look(one), _look(two)
    two.loaded_patch.new()
    assert two.loaded_patch.current == loadable.UNTITLED_PATCH and two.undo.stack
    assert _look(one) == before and lib.current(LOADABLE) == before["name"]
    # one step there: undo puts back its name and bases, redo brings the new patch back
    after = _look(two)
    assert two.undo.undo()
    now = _look(two)
    assert now["name"] == prior["name"] and now["bases"] == prior["bases"]
    assert _look(one) == before
    assert two.undo.redo()
    assert _look(two) == after
    assert _look(one) == before
