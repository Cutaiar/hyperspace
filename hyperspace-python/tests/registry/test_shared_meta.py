"""The meta controller's params: one set shared by reference between every deck, landed once
a frame by the deck on air, and each deck's own dial readings."""

from __future__ import annotations

from types import SimpleNamespace
from types import SimpleNamespace as NS

import pytest
from support.pad_learn import ScriptedPad, rig  # noqa: F401 — the fixture, re-exported
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import lfo, tempo
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.deck import Deck, MetaController
from hyperspace.params import (
    CHASE_PARAM,
    Kind,
    MetaRegistry,
    Param,
    build_meta,
    build_patch,
    declare_nodes,
    is_shared_meta_id,
    part_of,
)
from hyperspace.routing import Binding, Bindings
from hyperspace.view import ViewState


def _two_decks():
    chain = Analyzer(Analyser())
    meta_reg = build_meta(Control(chain), SimpleNamespace(chain=chain))
    return (meta_reg, build_patch(ViewState(), meta_reg=meta_reg),
            build_patch(ViewState(), meta_reg=meta_reg))


def test_every_deck_holds_the_same_shared_param_objects():
    meta_reg, a, b = _two_decks()
    assert isinstance(meta_reg, MetaRegistry) and a.meta_reg is meta_reg is b.meta_reg
    shared = [p.id for p in meta_reg]
    for deck in (a, b):
        assert [p.id for p in deck if p.id in meta_reg] == shared      # the same order
        assert all(deck[pid] is meta_reg[pid] for pid in shared)
    assert a["master.gain"] is b["master.gain"] is meta_reg["master.gain"]
    assert a["shape.1.bright"] is not b["shape.1.bright"]
    assert "shape.1.bright" not in meta_reg
    assert a[CHASE_PARAM] is not b[CHASE_PARAM] and CHASE_PARAM not in meta_reg
    a["master.gain"].set(1.7)
    assert b["master.gain"].base == pytest.approx(1.7)
    a["shape.1.bright"].set(0.3)
    assert b["shape.1.bright"].base != pytest.approx(0.3)
    # a shared meta param declared on one deck is the meta controller's, and the other's
    clock = tempo.Clock()
    tempo.register(a, clock)
    assert a["tempo.bpm"] is b["tempo.bpm"] is meta_reg["tempo.bpm"]
    tempo.register(b, clock)                # declared once: the meta controller has it already
    assert b["tempo.bpm"] is meta_reg["tempo.bpm"]
    with pytest.raises(ValueError):         # ...and a second declaration is refused
        b.continuous("tempo.bpm", "BPM", lambda: 1.0, lambda v: None, group="tempo")
    # the mirror's one setting reaches both decks' hands states
    declare_nodes(a, "hands", ["hands.1"])
    declare_nodes(b, "hands", ["hands.1"])
    a["hands.mirror"].set(True)
    states = a["hands.mirror"].room.states
    assert len(states) == 2 and all(st.mirror for st in states)
    # the mirror is the tracker's, the meta controller's
    assert a["hands.mirror"] is b["hands.mirror"] is meta_reg["hands.mirror"]
    assert a["hands.1.alpha"] is not b["hands.1.alpha"]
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
    meta_reg, a, b = _two_decks()
    with pytest.raises(ValueError, match="closes over one deck"):
        MetaRegistry().add(Param("deck.x", "x", Kind.TOGGLE, group="deck"))
    with pytest.raises(ValueError, match="performance param"):
        meta_reg.add(Param("view.x", "x", Kind.TOGGLE, group="view"))
    assert part_of(a["hands.mirror"]) == "shared_meta" == part_of(meta_reg["master.gain"])
    assert part_of(a["shape.1.bright"]) == "patch"
    assert part_of(a[CHASE_PARAM]) != "patch" and part_of(a[CHASE_PARAM]) != "shared_meta"
    for deck in (a, b):
        with pytest.raises(ValueError, match="duplicate param id master.gain"):
            deck.continuous("master.gain", "x", lambda: 0.0, lambda v: None, group="master")


@pytest.fixture()
def two(tmp_path):
    r = boot(tmp_path / "home")
    a = r.deck
    return NS(a=a, b=Deck.beside(a), meta=a.meta_reg)


def test_a_decks_remove_of_a_shared_param_warns_and_keeps_it(two):
    pid = next(p.id for p in two.meta if is_shared_meta_id(p.id))
    param = two.meta[pid]
    with pytest.warns(UserWarning, match=f"{pid} is shared"):
        assert two.a.reg.remove(pid) is None and two.b.reg.remove_prefix(pid) == []
    assert two.a.reg[pid] is param and two.b.reg[pid] is param and two.meta[pid] is param
    assert two.meta.remove(pid) is param
    assert pid not in two.a.reg and pid not in two.b.reg and pid not in two.meta


@pytest.mark.slow
def test_the_shared_mirror_reaches_every_live_deck_including_a_rebuilt_one():
    meta_reg, _a, _b = _two_decks()
    a = build_patch(ViewState(), meta_reg=meta_reg)
    b = build_patch(ViewState(), meta_reg=meta_reg)
    declare_nodes(a, "hands", ["hands.1"])
    declare_nodes(b, "hands", ["hands.1"])
    first, second = a.node_state["hands.1"], b.node_state["hands.1"]
    p = meta_reg["hands.mirror"]
    assert p.group == "hands"                 # the tracker's room setting
    p.set(True)
    assert p.value is True and first.mirror is True and second.mirror is True
    c = build_patch(ViewState(), meta_reg=meta_reg)
    declare_nodes(c, "hands", ["hands.1"])
    fresh = c.node_state["hands.1"]
    assert fresh.mirror is True and c["hands.mirror"] is p
    p.set(False)
    assert p.value is False
    assert first.mirror is False and second.mirror is False and fresh.mirror is False
    declare_nodes(c, "hands", ["hands.1", "hands.2"])
    extra = c.node_state["hands.2"]
    assert "hands.2.mirror" not in c and extra.mirror is False
    p.set(True)
    assert extra.mirror is True and fresh.mirror is True and first.mirror is True


def test_the_lead_is_the_first_follower_until_named_and_must_follow():
    meta_reg, stale, _b = _two_decks()
    assert meta_reg.on_air_reg is stale                 # nobody named: the first
    live = build_patch(ViewState(), meta_reg=meta_reg)
    meta_reg.on_air_reg = live
    assert meta_reg.on_air_reg is live
    with pytest.raises(ValueError):
        meta_reg.on_air_reg = build_patch(ViewState())        # not a follower


def _cell(reg, pid, kind="continuous", order=None, **kw):
    """A param over a one-cell object that counts the writes it gets (and notes its id in
    `order` when given)."""
    cell, puts = [0.5 if kind == "continuous" else False], []

    def put(v):
        puts.append(v)
        if order is not None:
            order.append(pid)
        cell[0] = v
    p = getattr(reg, kind)(pid, pid, lambda: cell[0], put, **kw)
    return p, puts


def test_a_param_landed_by_the_modulation_pass_is_not_landed_again():
    meta_reg, a, b = _two_decks()
    gain, _ = _cell(meta_reg, "master.room", group="master")
    knob, knob_puts = _cell(a, "view.knob", group="view")
    flip, flip_puts = _cell(a, "view.flip", "toggle", group="view")
    other, other_puts = _cell(a, "view.other", group="view")
    # one mark for every deck of the meta controller
    mark = a.begin_frame()
    assert b.begin_frame() == mark and meta_reg.frame == mark
    for p, u in ((knob, 0.2), (flip, 1.0), (other, 0.1)):
        p.modulate(u)
    # the modulation pass lands the params a later node reads, under the mark
    knob.apply(mark)
    flip.apply(mark)
    assert knob.value == pytest.approx(0.7) and flip.value is True
    a.apply()
    b.apply()
    assert knob.value == pytest.approx(0.7), "the offset is not doubled"
    assert flip.value is True and len(flip_puts) == 1, "the toggle is not flipped twice"
    assert len(knob_puts) == 1, "no base restored twice"
    # every other modulated param lands, and the mark is closed
    assert other.value == pytest.approx(0.6) and len(other_puts) == 1
    assert a.landed is None and b.landed is None
    # the next frame's mark is a new one, so every param lands again
    mark2 = a.begin_frame()
    assert mark2 == mark + 1 and b.begin_frame() == mark2
    knob.modulate(0.3)
    a.apply()
    assert knob.value == pytest.approx(0.8)
    # no route moves a shared param; only the lead lands them, and every deck lands its own
    assert not gain.modulatable
    assert a.lands(gain) and not b.lands(gain)
    assert a.lands(knob) and b.lands(b["shape.1.bright"])
    meta_reg.on_air_reg = b
    assert b.lands(gain) and not a.lands(gain) and a.lands(knob)
    # a frame with no pass before it lands everything: the order is the registry's
    order = []
    p1, _ = _cell(b, "view.first", group="view", order=order)
    p2, _ = _cell(b, "view.second", group="view", order=order)
    for p in (p2, p1):
        p.modulate(0.1)
    b.apply()
    assert order == ["view.first", "view.second"]


def _dial_decks(home):
    """Two decks as `app.main` builds them over one meta controller."""
    r = boot(home)
    meta_reg = build_meta(r.control, NS(chain=r.chain))
    meta_reg.dial_launch = None
    first = Deck.build(library=r.lib, control=r.control, audio=NS(chain=r.chain),
                       table=lambda reg: Bindings([]), meta_reg=meta_reg,
                       startup=False, install=False)
    second = Deck.beside(first, lfos=lfo.LFOs(seed=1))
    meta = MetaController(first, second, mix=r.mix)
    r.lib.pointer = meta.panel_pointer
    return NS(lib=r.lib, one=first, two=second, meta=meta)


def test_each_deck_has_its_own_dial_readings_and_swap_trades_them(rig, tmp_path):  # noqa: F811
    reg = rig.reg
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

    # a swap by a pad's row acts on the deck the pad is on, and on no other
    t = _dial_decks(tmp_path / "pad")
    assert t.one.reg["pad.dial.left"] is not t.two.reg["pad.dial.left"]
    row = t.one.table.add(Binding("pad:VIEW", "pad.dial.swap", "fire"))
    assert row is not None and row in t.two.table.bindings
    pad = ScriptedPad()
    pad.frame()
    t.two.router.pad(pad)
    pad.frame(held={gp.VIEW})
    t.two.router.pad(pad)
    assert t.two.reg.dial_modes == {"L": "blend", "R": "petal"}
    assert t.one.reg.dial_modes == gp.DIAL_DEFAULT

    # and is one undo step on its own deck, none on the other
    t = _dial_decks(tmp_path / "undo")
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
