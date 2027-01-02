"""Refusals: meta params, settings no hand can follow, and the drift that must
not end a learn."""

from types import SimpleNamespace as NS

import pytest
from support.analyzer import engine
from support.loadable import boot as loadable_boot
from support.midi import FakeIn, FakeOut
from support.pad_learn import ScriptedPad
from support.pad_learn import rig as pad_rig  # noqa: F401 — the fixture
from support.presses import learn_from
from support.undo import boot

from hyperspace import apc40, gamepad, ui_routing
from hyperspace.control import Control
from hyperspace.learn import PAIR_SPRING_WANT, Learn
from hyperspace.library import Library
from hyperspace.params import CHASE_PARAM, build_registry, declare_nodes
from hyperspace.render import ViewState
from hyperspace.routing import Bindings
from tools.local_desk import desk

WORDS = "band.analyzer.gain is the meta controller's"


@pytest.fixture()
def rig(tmp_path):
    audio, _ = engine()
    control = Control(audio)
    lib = Library(tmp_path)
    reg = build_registry(ViewState(), control, audio, lib.meta_state)
    table = Bindings.load(tmp_path / "desk.json")
    return NS(reg=reg, control=control, table=table, learn=Learn(reg, table))


@pytest.fixture()
def chase_rig(tmp_path):
    return boot(tmp_path / "home")


def desk_rig(home):
    """The app's construction with a MIDI adapter over fake ports on the same
    table and one shared Learn; the table written once so a later write
    would show."""
    r = loadable_boot(home)
    table = r.router.table
    table.write()
    r.learn = Learn(r.reg, table)
    r.inp, r.out = FakeIn(), FakeOut()
    r.midi = desk(r.reg, table, inp=r.inp, out=r.out, learner=r.learn)
    r.path = table.path
    r.on_disk = (table.path.read_text(), table.path.stat().st_mtime_ns)
    return r


def test_a_desk_learn_on_a_per_deck_meta_param_is_refused_naming_the_pad_road(chase_rig):
    """Refused, in words that say where its road is."""
    chase_rig.learn.arm(CHASE_PARAM)
    assert not chase_rig.learn.learn_control("note:0:94")
    assert "Learn pad" in chase_rig.learn.last
    assert [b.source for b in chase_rig.table.bindings if b.target == CHASE_PARAM] == ["pad:VIEW"]


def test_a_desk_learn_on_a_meta_param_ends_while_a_bare_arm_waits_for_a_pad_button(tmp_path):
    """The desk's patch layer is refused, wherever the control. A pad button is
    the meta controller's own row, which stays allowed: the learn it answers
    was armed bare, so the refusal leaves it armed for that."""
    r = loadable_boot(tmp_path)
    table = r.router.table
    lrn = Learn(r.reg, table)
    rows = list(table.bindings)
    lrn.arm("band.analyzer.trim", "desk")
    assert lrn.learn_control("cc:3:16") is False
    assert lrn.refused and "band.analyzer.trim is the meta controller's" in lrn.last
    assert lrn.learning is None and table.bindings == rows
    lrn.arm("band.analyzer.trim")
    assert lrn.learn_control("cc:3:16") is False and lrn.learning == "band.analyzer.trim"
    assert lrn.learn_pad_button("pad:S") is True
    assert any(b.source == "pad:S" and b.target == "band.analyzer.trim" for b in table.bindings)


def test_a_hand_learn_on_a_band_alias_is_refused_as_the_band_is(rig):
    """`band.sel.*` is a non-modulatable alias the router skips, and the
    route would go on the band it stands for. A band is the meta controller's,
    so the learn is refused in words, whichever is selected."""
    lrn, t, reg = rig.learn, rig.table, rig.reg
    assert reg["band.sel.thr"].alias and not reg["band.sel.thr"].modulatable
    rig.control.selb = 2
    lrn.arm("band.sel.thr")
    lrn.learn_source("hand:7")
    assert t.owner("band.sel.thr") is None and t.owner("band.analyzer.2.thr") is None
    assert lrn.refused and "band.analyzer.2.thr is the meta controller's" in lrn.last
    # the rule is the registry's (Registry.real), the one the panel's
    # widgets read through; a registry without one learns the alias as armed
    assert reg.real(reg["band.sel.thr"]) is reg["band.analyzer.2.thr"]
    assert Learn(reg, t).target_for("band.sel.thr").id == "band.analyzer.2.thr"
    reg.real_of = None
    reg.meta_reg.real_of = None           # the meta controller declares the rule
    assert Learn(reg, t).target_for("band.sel.thr").id == "band.sel.thr"


def test_no_desk_or_hand_learn_lands_on_the_preset_bank(tmp_path):
    """`preset.select`'s 24 choices
    would spread a knob mostly over empty slots, and no door lands one. `preset.*` is meta,
    one per `Deck`, so `learn_control` refuses it in the rule's words, still table-clean;
    a hand or a stick is refused the same way; the desk rows' combo doesn't offer it; and
    no factory row reads a knob onto it. A step or a pad on the bank still skips empties."""
    r = desk_rig(tmp_path)
    table, lrn, reg = r.router.table, r.learn, r.reg
    before = [b.to_json() for b in table.bindings]
    lrn.arm("preset.select", "desk")
    assert not lrn.learn_control("cc:0:48", apc40)
    assert lrn.refused and "not learned" in lrn.last
    lrn.arm("preset.select")
    lrn.learn_source("hand:right.pitch")
    assert lrn.refused and "not learned" in lrn.last
    assert [b.to_json() for b in table.bindings] == before
    assert not ui_routing.desk_target(reg["preset.select"])
    rows = [b for b in table.bindings if b.target == "preset.select"]
    assert rows and all(b.op == "set" for b in rows)


def test_a_pair_learn_on_a_meta_param_lands_nothing_and_says_the_rule(tmp_path):
    """`ui.py`'s "Learn pair (spring)" sits inside `_desk_target`, False on every meta
    param, so the flag is never read there and the menu is as it was. A learn armed for
    it anyway ends at the rule, not the flag."""
    r = loadable_boot(tmp_path)
    for pid in ("band.analyzer.gain", "band.analyzer.0.post", "tempo.bpm"):
        assert not ui_routing.desk_target(r.reg[pid]) and ui_routing.pad_target(r.reg[pid])
    lrn = Learn(r.reg, r.router.table)
    lrn.arm("band.analyzer.gain", PAIR_SPRING_WANT)
    assert lrn.learn_pair("pair:hat.N/hat.S")
    assert lrn.refused and WORDS in lrn.last
    assert not r.router.table.routes_to("band.analyzer.gain")


def test_a_hand_learn_on_a_setting_is_refused_naming_the_road_that_can(rig):
    """`hands.mirror`, a guide's `.show` and `.tethers` and a hands node's
    `.style` are not modulatable. A hand completing a learn armed on one (the panel
    never offers Learn hand there; a bare arm can still get here) makes no
    row, holds no question, ends the learn and says why in a line the
    performer can read; a modulatable ghost param still learns."""
    lrn, t = rig.learn, rig.table
    declare_nodes(rig.reg, "hands", ["hands.1"])             # a hands node the graph holds
    declare_nodes(rig.reg, "guide", ["hands.1.guide"])       # …and its guide
    lrn.arm("hands.mirror", "hand:right")               # the room's: the meta controller's
    lrn.learn_source("hand:right.x")
    assert lrn.refused and lrn.learning is None and t.owner("hands.mirror") is None
    assert "hands.mirror is the meta controller's" in lrn.last
    for pid in ("hands.1.guide.show", "hands.1.guide.tethers", "hands.1.style"):
        n = len(t.bindings)
        lrn.arm(pid, "hand:right")
        lrn.learn_source("hand:right.x")
        assert lrn.refused and lrn.pending is None and lrn.learning is None, pid
        assert t.owner(pid) is None and len(t.bindings) == n, pid
        label = rig.reg[pid].label
        assert lrn.last == (f"{label} can't follow a hand (not modulatable) — not learned; "
                            "Learn desk puts it on a button"), pid
    lrn.arm("hands.1.on", "hand:right")
    lrn.learn_source("hand:right.y")
    assert not lrn.refused and t.owner("hands.1.on").source == "hand:right.y"


def _setting(reg):
    return next(p.id for p in reg if not p.modulatable and p.kind.name in ("TOGGLE", "TRIGGER"))


def _meta_road(request, tmp_path):
    """The app's construction with a bare Learn over its table."""
    r = loadable_boot(tmp_path)
    return r.reg, r.router.table, Learn(r.reg, r.router.table)


def _setting_road(request, tmp_path):
    """A registry and table with the router's lanes, and its Learn."""
    rig = request.getfixturevalue("pad_rig")
    return rig.reg, rig.table, rig.learn


STICK = [1.0, 0.0, 0.0, 0.0, -1.0, -1.0]                  # a stick, well past drift


@pytest.mark.parametrize("road, which, button, axes, source", [
    (_meta_road, "band.analyzer.gain", gamepad.A, STICK, "pad:S"),        # a meta param
    (_setting_road, None, gamepad.GUIDE, None, "pad:GUIDE"),       # a setting no hand can drive
])
def test_stick_drift_never_ends_a_pad_learn_a_button_can_land(
        request, tmp_path, road, which, button, axes, source):
    """The adapters ask `routable` before reading an axis, so a stick past drift
    leaves the learn armed and a button still lands it."""
    reg, table, lrn = road(request, tmp_path)
    declare_nodes(reg, "hands", ["hands.1"])                 # a hands node the graph holds
    declare_nodes(reg, "guide", ["hands.1.guide"])           # …and its guide
    pid = which or _setting(reg)
    assert lrn.routable(reg["shape.1.bright"])
    assert not lrn.routable(reg[pid]) and not lrn.routable(None)
    assert not lrn.routable(reg["hands.1.guide.show"])                # not modulatable
    pad = ScriptedPad()
    pad.frame()
    lrn.arm(pid, "pad")
    pad.frame(axes=STICK)
    assert learn_from(pad, lrn) is False
    assert lrn.learning == pid and not lrn.refused and table.owner(pid) is None
    pad.frame(held={button}, axes=axes)
    assert learn_from(pad, lrn) is True
    assert any(b.source == source and b.target == pid for b in lrn.table.bindings)
