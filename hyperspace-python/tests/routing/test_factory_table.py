"""The factory meta table a fresh install gets."""

# ruff: noqa: F811

import json
import math
import re
from pathlib import Path

import pytest
from support.meta_controller import _pointed
from support.pad_learn import ScriptedPad, rig  # noqa: F401
from support.routing import rig as registry_rig
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import apc40, routing, tempo, undo
from hyperspace import app as app_module
from hyperspace.routing import (
    MOD_OPS,
    SCHEMA,
    SLEW_MAX_S,
    Binding,
    Bindings,
    factory_desk,
    is_meta_row,
)
from tools.migration.bindings import OVERLAY_ALIASES

from ._carry1 import _layer_by_plan, _old_map

UP, DOWN = gp.HAT_UP, gp.HAT_DOWN


def test_the_factory_table_binds_only_real_params(tmp_path):
    r = registry_rig(tmp_path=tmp_path, full=True)
    t = Bindings.factory()
    routing.register_desk(r.reg, t)                     # SHIFT's param, as a Router does
    ids = set(r.reg.ids())
    assert t.bindings
    for b in t.bindings:
        assert b.target in ids, b
        assert b.op in routing.OPS, b
        if b.op in MOD_OPS:
            assert r.reg[b.target].modulatable, b
    keys = [(b.key, b.layer) for b in t.bindings if b.scheme != "lane"]
    assert len(keys) == len(set(keys))                  # one row per control per layer
    assert t.mods() == []                               # no performer rows: the house presets carry them
    assert routing.referee(t.bindings)[1] == []           # one owner per target
    assert routing.seed_factory(t.bindings)[1] == []     # the factory table is current


def test_bindings_default_json_is_the_factory_table():
    f = routing.FACTORY_FILE
    assert f.parent.name == "hyperspace" and "library" not in f.parts
    doc = json.loads(f.read_text())
    assert doc == Bindings.factory().to_json() and doc["schema"] == SCHEMA
    assert re.search(r'^  \{"source": "key:RIGHT"', f.read_text(), re.MULTILINE)
    t = Bindings.from_json(doc)
    assert t.notes == [] and t.dropped == []
    assert all(routing.is_meta_row(b) for b in t.bindings) and t.macros == {}


def test_a_deleted_reserved_row_comes_back_and_a_changed_one_stays():
    table = Bindings.factory("apc40")
    gone = f"cc:0:{apc40.CC_XFADE}"
    rows = [b for b in table.bindings if b.is_midi and b.source != gone]
    got, notes = routing.seed_factory(rows)
    (row,) = [b for b in got if b.source == gone]
    assert row.target == "output.xfade" and row.ring == 0 and row.pickup
    assert any(gone in n and "reserved" in n for n in notes)
    assert routing.seed_factory(got)[1] == []
    mine = [routing.Binding(gone, "shape.1.bright", "abs"), *rows]
    assert [b.target for b in routing.seed_factory(mine)[0] if b.source == gone] == ["shape.1.bright"]


def test_a_generic_table_gains_no_apc_rows():
    rows, notes = routing.seed_factory([], "generic")
    assert not [b for b in rows if b.is_midi] and not [n for n in notes if "APC40" in n]
    rows, _ = routing.seed_factory([], "apc40")
    assert any(b.target == "preset.select" for b in rows)


def _no_factory_pad_row_loads_a_loadable_or_taps_the_tempo(rig):
    """On the factory table neither the d-pad's left / right nor B, X and BACK walk
    or tap, however long they are held; the APC keeps TAP TEMPO and the keyboard
    (not a controller) B."""
    pad, r, reg = ScriptedPad(), rig.router, rig.reg
    tempo.register(reg, tempo.Clock())
    walked, tapped = [], []
    reg["preset.list.prev"].fire = lambda: walked.append(-1)
    reg["preset.list.next"].fire = lambda: walked.append(1)
    reg["tempo.tap"].fire = lambda: tapped.append(1)
    for hat in (gp.HAT_LEFT, gp.HAT_RIGHT):
        pad.frame(hat=hat)
        r.pad(pad, now=1.0)
        pad.frame(hat=hat)
        r.pad(pad, now=2.0 + routing.HOLD_S)
    points, strokes = reg["shape.1.points"].value, reg["shape.1.screen_strokes"].value
    for button in (gp.B, gp.X, gp.VIEW):
        pad.frame()
        r.pad(pad, now=5.0)
        pad.frame(held={button})
        r.pad(pad, now=5.0)
    assert reg["shape.1.points"].value != points
    assert reg["shape.1.screen_strokes"].value != strokes
    assert tapped == [] and walked == []
    targets = {b.target for b in routing.padmap()}
    assert "tempo.tap" not in targets
    assert not {t for t in targets if t.startswith("preset.") and t != "preset.save_new"}
    rows = {(b.source, b.target) for b in Bindings.factory().bindings}
    assert ("key:B", "tempo.tap") in rows                       # not a controller: stays
    assert (f"note:0:{apc40.N_TAP}", "tempo.tap") in rows       # it lives on the APC
    assert sum(b.target == "tempo.tap" for b in Bindings.factory().bindings) == 2   # no Edge row


def _back_chases_and_start_is_free_on_the_generic_rows(rig):
    """Hold-to-save is the Edge's only. The generic rows have
    nothing on START, and holding it does nothing; BACK holds the base chase."""
    rows = {b.source: (b.target, b.op) for b in routing.padmap()}
    assert "pad:MENU" not in rows
    assert rows["pad:VIEW"] == ("deck.chase", "momentary")
    pad, r = ScriptedPad(), rig.router
    saved = []
    rig.reg["preset.save_new"].fire = lambda: saved.append(1)
    pad.frame(held={gp.MENU})
    r.pad(pad, now=1.0)
    pad.frame(held={gp.MENU})
    r.pad(pad, now=1.0 + routing.HOLD_S)
    assert saved == []


def _the_right_stick_click_resets_the_4d_spin(rig):
    """`shape.1.reset_w` (the right-stick click): the W planes' rates and
    angles to 0; the other three planes keep theirs."""
    reg = rig.reg
    view = reg["shape.1.reset"]                 # (present: the left click's twin)
    assert view is not None
    for name in ("XY", "XZ", "YZ", "XW", "YW", "ZW"):
        reg[f"shape.1.rate.{name}"].set(3.0)
        reg[f"shape.1.phase.{name}"].set(1.0)
    pad, r = ScriptedPad(), rig.router
    pad.frame(held={gp.RSTICK})
    r.pad(pad)
    for name in ("XW", "YW", "ZW"):
        assert reg[f"shape.1.rate.{name}"].value == 0.0
        assert reg[f"shape.1.phase.{name}"].value == 0.0
    for name in ("XY", "XZ", "YZ"):
        assert reg[f"shape.1.rate.{name}"].value == 3.0
        assert math.isclose(reg[f"shape.1.phase.{name}"].value, 1.0)


def _the_factory_pairs_act_exactly_as_they_did(rig):
    """`hat:N/S -> shape.1.bright +-3` and `pad:LB/RB -> shape.1.form +-1`
    stay two rows, the same two, stepping once per press."""
    rows = {(b.source, b.target, b.op, b.value) for b in rig.table.bindings}
    assert {("hat:N", "shape.1.bright", "step", 3), ("hat:S", "shape.1.bright", "step", -3),
            ("pad:LB", "shape.1.form", "step", -1), ("pad:RB", "shape.1.form", "step", 1)} <= rows
    assert not rig.table.of("pair")
    pad = ScriptedPad()
    bright, shape = rig.reg["shape.1.bright"], rig.reg["shape.1.form"]
    pad.frame()
    rig.router.pad(pad, 0.0)
    pos = bright.position()
    pad.frame(hat=UP)
    rig.router.pad(pad, 0.1)
    assert bright.position() == pos + 3
    rig.router.pad(pad, 0.2)                 # held: `prev_hat` still 0, as a frame's scripted
    pad.frame(hat=UP)
    rig.router.pad(pad, 0.3)
    pad.frame()
    rig.router.pad(pad, 0.4)
    pos = bright.position()
    pad.frame(hat=DOWN)
    rig.router.pad(pad, 0.5)
    assert bright.position() == pos - 3
    pad.frame()
    rig.router.pad(pad, 0.6)
    was = shape.base
    pad.frame(held={gp.RB})
    rig.router.pad(pad, 0.7)
    assert shape.base == was + 1
    pad.frame()
    rig.router.pad(pad, 0.8)
    pad.frame(held={gp.LB})
    rig.router.pad(pad, 0.9)
    assert shape.base == was


@pytest.mark.parametrize(
    "scenario",
    [_no_factory_pad_row_loads_a_loadable_or_taps_the_tempo,
     _back_chases_and_start_is_free_on_the_generic_rows,
     _the_right_stick_click_resets_the_4d_spin,
     _the_factory_pairs_act_exactly_as_they_did],
    ids=lambda f: f.__name__.strip("_"))
def test_the_factory_pad_rows_do_what_the_pad_promises(rig, scenario):
    scenario(rig)


def test_register_desk_declares_the_desk_params_once_per_meta_controller(tmp_path):
    p = _pointed(boot(tmp_path / "home"))
    try:
        for pid in ("desk.shift", "desk.save", "desk.fine", "desk.slew"):
            assert pid in p.one.reg
            assert p.one.reg[pid] is p.two.reg[pid], pid     # one declaration for both decks
        for pid in ("desk.shift", "desk.save", "desk.fine"):
            param = p.one.reg[pid]
            assert not param.persist and not param.modulatable, pid
        assert not p.one.reg["desk.slew"].modulatable
        # a second call with another table finds each already declared
        other = Bindings.factory()
        before = {pid: p.one.reg[pid] for pid in ("desk.shift", "desk.save", "desk.fine",
                                                  "desk.slew")}
        routing.register_desk(p.one.reg, other)
        assert all(p.one.reg[pid] is param for pid, param in before.items())
        p.one.reg["desk.shift"].set(True)
        assert other.layer != "global"
        # the slew clamps under its maximum
        slew = p.one.reg["desk.slew"]
        slew.set(SLEW_MAX_S * 10)
        assert slew.value == pytest.approx(SLEW_MAX_S)
        slew.set(-1.0)
        assert slew.value == 0.0
    finally:
        undo.install(None)


def test_the_default_map_is_sorted_by_the_layer_tables():
    rows = [Binding.from_json(d) for d in apc40.DEFAULT_MAP]
    have = {(b.source, b.target): b.layer for b in rows}
    old = _old_map()
    assert len(old) == 113
    # the sixteen shape pads of clip rows 4 and 5 are gone —
    # those pads are the bank's slots 9–24, invariant (the cue knob keeps
    # shape selection); the other 97 old rows are sorted by the layer tables
    far = [f"note:{ch}:{n}" for n, ch in apc40.BANK_PADS[8:]]
    gone = [(s, "shape.1.form") for s in far]
    assert len(gone) == 16 and set(gone) < set(old) and not set(gone) & set(have)
    for pair in old:                                       # every old row left, sorted
        if pair in gone:
            continue
        pair = (pair[0], OVERLAY_ALIASES.get(pair[1], pair[1]))
        assert pair in have, pair
        assert have[pair] == _layer_by_plan(pair[0]), pair
    renamed = {(s, OVERLAY_ALIASES.get(t, t)) for s, t in old}
    new = [b for b in rows if (b.source, b.target) not in set(old) | renamed]
    # the new rows: SHIFT, invariant, and the global track knobs — which
    # are data, rows in the map: hand feel and BPM on 1–5, 6–8 free
    assert [(b.source, b.target, b.layer) for b in new] == [
        # device knobs 1–4 on the patch layer: SCENE
        *[(f"cc:*:{cc}", t, "preset") for t, cc in zip(apc40.SCENE, apc40.DEVICE_KNOBS)],
        ("cc:0:48", "hands.smooth", "global"), ("cc:0:49", "hands.response", "global"),
        ("cc:0:50", "hands.catch", "global"), ("cc:0:51", "hands.sel.return", "global"),
        ("cc:0:52", "tempo.bpm", "global"),
        (routing.SHIFT_SOURCE, routing.SHIFT_PARAM, None),
        # clip rows 4 and 5: the bank's slots 9–24, invariant
        *[(s, "preset.select", None) for s in far],
        # SAVE on track 8's clip stop, invariant
        (f"note:7:{apc40.N_CLIPSTOP}", routing.SAVE_PARAM, None),
        (f"note:0:{apc40.N_OVERDUB}", "preset.home", None),   # home
        (routing.SEQ_PAGE_SOURCE, routing.SEQ_PAGE_PARAM, None)]  # SEND A
    assert not [b for b in rows if b.layer == "global" and b.number in (0x35, 0x36, 0x37)
                and b.kind == "cc"]
    # the patch layer's device knobs: SCENE on 1–4, 5–8 dark
    assert [(b.number, b.target) for b in rows if b.layer == "preset" and b.kind == "cc"
            and b.number in apc40.DEVICE_KNOBS] == list(zip(apc40.DEVICE_KNOBS, apc40.SCENE))
    assert apc40.SCENE == ("shape.1.depth4", "shape.1.yaw", "shape.1.pitch", "pattern.1.mode")
    # QUANT is invariant, and so is the patch row
    assert have[(f"note:0:{apc40.N_QUANT}", "preset.next")] is None
    assert {have[(f"note:{k}:{apc40.N_CLIP[0]}", "preset.select")] for k in range(8)} == {None}
    assert [(b.source, b.value) for b in rows if b.target == "preset.select"] == [
        (f"note:{ch}:{n}", float(k)) for k, (n, ch) in enumerate(apc40.BANK_PADS)]
    # the factory file carries the layers
    doc = json.loads(routing.FACTORY_FILE.read_text())
    assert {"source": "cc:0:52", "target": "tempo.bpm", "op": "abs", "feedback": "ring",
            "layer": "global"} in doc["bindings"]


def _library_verb(pid):
    """`preset.*`: the whole group is refused."""
    return pid.startswith("preset.")


def test_no_factory_row_or_shipped_file_carries_a_load_or_save_row():
    """The factory's load rows are all invariant and its save rows are keys, so the
    meta controller's; no shipped JSON's `desk` or `routes` has one."""
    rows = [b for b in factory_desk() if _library_verb(b.target)]
    assert len(rows) > 24 and all(b.layer is None for b in rows)
    assert all(is_meta_row(b) for b in Bindings.factory().bindings if _library_verb(b.target))
    files = [*Path(app_module.__file__).parent.rglob("*.json")]
    assert files
    for f in files:
        try:
            doc = json.loads(f.read_text())
        except ValueError:
            continue
        if not isinstance(doc, dict):
            continue
        for row in (*(doc.get("desk") or ()), *(doc.get("routes") or ())):
            target = row.get("target") if isinstance(row, dict) else None
            assert not (target and _library_verb(target)), (f, row)
