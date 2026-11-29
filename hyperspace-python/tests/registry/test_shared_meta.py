"""The meta controller: one set of params shared by reference, once-a-frame landing, the lead,
the dial readings."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.pad_learn import ScriptedPad
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import lfo, tempo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Deck, MetaController
from hyperspace.ghost import GhostState
from hyperspace.ghost import register as declare_ghost
from hyperspace.params import (
    PER_DECK_META,
    Kind,
    MetaRegistry,
    Param,
    build_meta,
    build_patch,
    is_shared_meta_id,
    part_of,
)
from hyperspace.routing import Binding, Bindings
from hyperspace.view import ViewState
from registry._1 import two_decks


def test_every_deck_holds_the_same_shared_param_objects():
    """`build_meta` once, `build_patch` per deck: every
    shared meta param is one `Param` object in both decks' registries (a base
    written through one is the room's), declared once whichever deck
    declares it, and dropped from both when the meta controller drops it; each
    deck's patch params are its own."""
    chain = Analyzer(Analyser())
    control, audio = Control(chain), NS(chain=chain)
    meta_reg = build_meta(control, audio)
    a = build_patch(ViewState(), meta_reg=meta_reg)
    b = build_patch(ViewState(), meta_reg=meta_reg)
    assert isinstance(meta_reg, MetaRegistry) and a.meta_reg is meta_reg is b.meta_reg
    # the very same objects, in the meta registry's order
    shared_a = [p for p in a if meta_reg.get(p.id) is p]
    shared_b = [p for p in b if meta_reg.get(p.id) is p]
    assert len(shared_a) == len(meta_reg) == len(shared_b)
    assert all(x is y is z for x, y, z in zip(shared_a, shared_b, meta_reg, strict=True))
    assert a["master.gain"] is b["master.gain"] is meta_reg["master.gain"]
    assert a["view.bright"] is not b["view.bright"]
    assert "view.bright" not in meta_reg
    # a per-deck meta param is each deck's own
    assert part_of(a["deck.chase"]) == PER_DECK_META
    assert a["deck.chase"] is not b["deck.chase"] and "deck.chase" not in meta_reg
    a["master.gain"].set(1.7)
    assert b["master.gain"].base == pytest.approx(1.7)
    a["view.bright"].set(0.3)
    assert b["view.bright"].base != pytest.approx(0.3)
    # a shared meta param declared on one deck is the meta controller's, and the other's
    clock = tempo.Clock()
    tempo.register(a, clock)
    assert a["tempo.bpm"] is b["tempo.bpm"] is meta_reg["tempo.bpm"]
    tempo.register(b, clock)                # declared once: the meta controller has it already
    assert b["tempo.bpm"] is meta_reg["tempo.bpm"]
    with pytest.raises(ValueError):         # …and a second declaration is refused
        b.continuous("tempo.bpm", "BPM", lambda: 1.0, lambda v: None, group="tempo")
    # the mirror's one setting reaches both decks' hands states
    a["ghost.mirror"].set(True)
    states = a["ghost.mirror"].room.states
    assert len(states) == 2 and all(st.mirror for st in states)
    # the mirror is the meta controller's even though its group is a deck's
    assert a["ghost.mirror"] is b["ghost.mirror"] is meta_reg["ghost.mirror"]
    assert a["ghost.alpha"] is not b["ghost.alpha"]
    # the aliases the meta controller declares are answered from any deck
    assert a.real(a["band.sel.f"]) is meta_reg.real(meta_reg["band.sel.f"])
    # a band removed leaves every deck
    gone = next(p.id for p in meta_reg if p.id.startswith("band.0."))
    with pytest.warns(UserWarning, match="is shared"):
        assert a.remove(gone) is None and gone in a and gone in meta_reg
    meta_reg.remove(gone)
    assert gone not in meta_reg and gone not in a and gone not in b
    # the meta controller never takes a deck's param
    with pytest.raises(ValueError):
        meta_reg.continuous("view.x", "x", lambda: 0.0, lambda v: None, group="view")


def test_the_meta_registry_refuses_a_patch_or_per_deck_param_and_a_duplicate():
    meta_reg = MetaRegistry()
    with pytest.raises(ValueError, match="closes over one deck"):
        meta_reg.add(Param("deck.x", "x", Kind.TOGGLE, group="deck"))
    with pytest.raises(ValueError, match="performance param"):
        meta_reg.add(Param("view.x", "x", Kind.TOGGLE, group="view"))
    # each param's part is its own, by the param
    meta_reg, a, b = two_decks()
    assert part_of(a["ghost.mirror"]) == "shared_meta"
    assert part_of(a["view.bright"]) == "patch"
    # a second declaration of a meta controller id on any deck is refused
    with pytest.raises(ValueError, match="duplicate param id master.gain"):
        b.continuous("master.gain", "x", lambda: 0.0, lambda v: None, group="master")


class _Two:
    """Two real decks over one meta controller, deck 1 from the rig."""

    def __init__(self, home):
        self.rig = boot(home)
        self.a = self.rig.deck
        self.b = Deck.beside(self.a)
        self.meta = self.a.meta_reg


@pytest.fixture()
def two(tmp_path):
    return _Two(tmp_path / "home")


def test_a_decks_remove_of_a_shared_param_warns_and_keeps_it(two):
    """The one door: `Registry.remove` on a deck keeps a shared param, whatever
    the caller; the meta controller's own remove takes it from every deck."""
    pid = next(p.id for p in two.meta if is_shared_meta_id(p.id))
    param = two.meta[pid]
    with pytest.warns(UserWarning, match=f"{pid} is shared"):
        assert two.a.reg.remove(pid) is None and two.b.reg.remove_prefix(pid) == []
    assert two.a.reg[pid] is param and two.b.reg[pid] is param and two.meta[pid] is param
    assert two.meta.remove(pid) is param
    assert pid not in two.a.reg and pid not in two.b.reg and pid not in two.meta


@pytest.mark.slow
def test_the_shared_mirror_reaches_every_live_deck_including_a_rebuilt_one():
    """The mirror's value lives on the meta controller's param (`ghost.RoomSetting`),
    read there; every deck's hands state follows it, a deck built later too."""
    meta_reg = two_decks()[0]
    ga, gb = GhostState(), GhostState()
    a = build_patch(ViewState(), ghost=ga, meta_reg=meta_reg)
    b = build_patch(ViewState(), ghost=gb, meta_reg=meta_reg)
    p = meta_reg["ghost.mirror"]
    assert a["ghost.mirror"] is p and b["ghost.mirror"] is p
    p.set(True)
    assert p.value is True and ga.mirror is True and gb.mirror is True
    fresh = GhostState()                          # a deck rebuilt after the setting
    c = build_patch(ViewState(), ghost=fresh, meta_reg=meta_reg)
    assert fresh.mirror is True and c["ghost.mirror"] is p
    p.set(False)
    assert ga.mirror is False and gb.mirror is False and fresh.mirror is False and p.value is False
    extra = GhostState()                          # an extra hands node follows it too
    declare_ghost(c, extra, 2)
    assert "ghost.2.mirror" not in c and extra.mirror is False
    p.set(True)
    assert extra.mirror is True and fresh.mirror is True


def test_the_lead_is_the_first_follower_until_named_and_must_follow():
    meta_reg, stale, _b = two_decks()
    assert meta_reg.on_air_reg is stale                 # nobody named: the first
    live = build_patch(ViewState(), meta_reg=meta_reg)
    meta_reg.on_air_reg = live
    assert meta_reg.on_air_reg is live
    with pytest.raises(ValueError):
        meta_reg.on_air_reg = build_patch(ViewState())        # not a follower


def test_a_param_landed_by_the_modulation_pass_is_not_landed_again():
    meta_reg, a, b = two_decks()
    # one mark for every deck of the meta controller, a new one each frame
    mark = a.begin_frame()
    assert b.begin_frame() == mark == a.frame == b.frame == meta_reg.frame
    assert a.begin_frame() == mark + 1 == b.begin_frame()
    mark = a.frame
    bright, faces, speed = a["view.bright"], a["view.faces"], a["view.speed"]
    bright.set_value(1.0)
    faces.set(False)
    base_speed = speed.base
    # the pass lands two of them under the mark
    bright.modulate(0.2)
    bright.apply(mark)
    landed = bright.value
    assert landed > 1.0
    faces.modulate(0.8)
    faces.apply(mark)
    assert faces.value is True
    speed.modulate(0.1)                         # not landed by the pass
    a.apply()
    assert bright.value == landed and bright.modulated      # the base is not restored
    assert faces.value is True                                # the toggle is not flipped back
    assert speed.value != base_speed and speed.modulated      # every other one lands, once
    once = speed.value
    assert a.landed is None                                   # the mark is closed
    # the next apply with no pass before it lands everything: nothing is held, all let go
    a.apply()
    assert bright.value == pytest.approx(1.0) and not bright.modulated
    assert faces.value is False and not faces.modulated
    assert speed.value == pytest.approx(base_speed) and once != speed.value
    # only the lead deck lands the shared params
    shared = meta_reg["master.gain"]
    assert meta_reg.on_air_reg is a
    assert a.lands(shared) and not b.lands(shared)
    assert a.lands(a["view.bright"]) and b.lands(b["view.bright"])
    meta_reg.on_air_reg = b
    assert b.lands(shared) and not a.lands(shared)
    assert not is_shared_meta_id("view.bright") and is_shared_meta_id("master.gain")


def _two_dial_decks(home, launch=None):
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


def test_each_deck_has_its_own_dial_readings_and_swap_trades_them(tmp_path):
    # the readings are the patch's and swap trades them through the params
    t = _two_dial_decks(tmp_path / "a")
    reg = t.one.reg
    left = reg["pad.dial.left"]
    assert left.persist and part_of(left) == "patch" and not left.modulatable
    assert reg.dial_modes == gp.DIAL_DEFAULT
    left.set(1)
    assert reg.dial_modes == {"L": "blend", "R": "blend"}
    reg["pad.dial.right"].set(0)
    reg["pad.dial.swap"].fire()
    assert reg.dial_modes == {"L": "petal", "R": "blend"}
    assert "pad.dial.left" in reg.snapshot(part="patch")
    assert "pad.dial.left" not in reg.snapshot(part="shared_meta")
    # they start at the launch readings
    launched = _two_dial_decks(tmp_path / "launch", {"L": "blend", "R": "petal"})
    assert launched.one.reg.dial_modes == launched.two.reg.dial_modes == {"L": "blend", "R": "petal"}
    # a meta row may drive a patch param: it swaps only the deck the pad is on
    t = _two_dial_decks(tmp_path / "b")
    row = t.one.table.add(Binding("pad:VIEW", "pad.dial.swap", "fire"))
    assert row is not None and row in t.two.table.bindings
    pad = ScriptedPad()
    pad.frame()
    t.two.router.pad(pad)
    pad.frame(held={gp.VIEW})
    t.two.router.pad(pad)
    assert t.two.reg.dial_modes == {"L": "blend", "R": "petal"}
    assert t.one.reg.dial_modes == gp.DIAL_DEFAULT
    # a swap is one undo step on its own deck and none on the other
    t = _two_dial_decks(tmp_path / "c")
    for d in (t.one, t.two):
        d.undo.tick(1.0)
        d.undo.tick(2.0)
    held = len(t.one.undo.stack)
    t.two.reg["pad.dial.swap"].fire()
    t.two.undo.tick(3.0)
    t.two.undo.tick(9.0)
    assert t.two.reg.dial_modes == {"L": "blend", "R": "petal"}
    assert t.two.undo.undo() is True
    assert t.two.reg.dial_modes == gp.DIAL_DEFAULT
    assert len(t.one.undo.stack) == held and t.one.reg.dial_modes == gp.DIAL_DEFAULT
