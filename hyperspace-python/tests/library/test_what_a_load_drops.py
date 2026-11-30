"""A load says, rather than fails on, what a patch may not carry, and never rewrites the file."""

# ruff: noqa: F811 — `rig` is the midi fixture, taken as an argument

import json
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from lifted import lifted
from support.loadable import boot, put
from support.midi import leds, rig  # noqa: F401 — the fixture

from hyperspace import apc40
from hyperspace.bands import CEIL
from hyperspace.learn import Learn
from hyperspace.routing import Binding
from library._1 import ONE_HAND, TWO_HANDS, Two

from ._carry1 import FADER, load_fixture

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "desk-trust"
TOGGLES = (("view.points", apc40.N_SCENE[0]), ("view.lines", apc40.N_SCENE[1]),
           ("view.faces", apc40.N_SCENE[2]), ("view.rotate", apc40.N_SCENE[3]))
WORDS = "master.gain is the meta controller's"


def _lanes(n=64):
    """What `Router.modulate` reads of an analyzer: every lane at its ceiling."""
    return SimpleNamespace(lanes=np.full(n, CEIL))


def test_ids_a_patch_may_not_carry_are_dropped_with_a_note_and_the_rest_lands(tmp_path):
    rig = boot(tmp_path / "a")
    put(rig.home, "NOISY",
        values={"view.shape": 6, "tempo.bpm": 150.0, "scene.select": 2, "nebula.glow": 0.3},
        routes=[{"source": "key:X", "target": "view.faces", "op": "toggle"},
                {"source": "hand:7", "target": "view.bright", "op": "push", "value": 0.2},
                {"source": "hand:8", "target": "view.bright", "op": "push", "value": 0.4}])
    assert rig.loaded_patch.load("NOISY") == ["nebula.glow"]
    notes = rig.loaded_patch.notes
    assert "tempo.bpm is the meta controller's, ignored" in notes
    assert "scene.select is the meta controller's, ignored" in notes
    assert "1 unknown id(s): nebula.glow" in notes
    assert "dropped key:X → view.faces (toggle): not a performer row" in notes
    assert any(n.startswith("dropped hand:8 → view.bright") for n in notes)
    assert rig.lib.warning.startswith("patch NOISY: ")
    assert rig.view.shape == 6 and [b.source for b in rig.router.table.routes()] == ["hand:7"]

    # the old per-deck mirror id is ignored with a note, not unknown, with or without the node
    two = Two(tmp_path / "b")
    for graph in (TWO_HANDS, ONE_HAND):
        doc = json.loads(put(two.home, "Old", graph=graph,
                             values={"ghost.2.mirror": True}).read_text())
        two.rig.lib.warning = ""
        two.a.loaded_patch.load_doc(doc, None)
        notes = two.a.loaded_patch.notes
        assert "ghost.2.mirror is the meta controller's, ignored" in notes
        assert not [n for n in notes if "unknown" in n] and "unknown" not in two.rig.lib.warning
        assert "ghost.2.mirror" not in two.a.reg


def test_routes_onto_settings_or_meta_params_drop_with_a_note_and_the_file_is_untouched(tmp_path):
    rig = boot(tmp_path)
    path = put(rig.home, "MIRRORED", routes=[
        {"source": "hand:right.x", "target": "ghost.mirror", "op": "position"},
        {"source": "hand:left.roll", "target": "ghost.guide", "op": "position"},
        {"source": "lfo:0", "target": "ghost.tethers", "op": "push", "value": 0.5},
        {"source": "hand:right.y", "target": "view.inst_amp", "op": "position"}])
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    rig.loaded_patch.load("MIRRORED")
    table = rig.router.table
    for pid in ("ghost.mirror", "ghost.guide", "ghost.tethers"):
        assert not table.routes_to(pid), pid
    assert table.owner("view.inst_amp").source == "hand:right.y"
    notes = rig.loaded_patch.notes
    assert ("dropped hand:right.x → ghost.mirror: ghost.mirror is the meta controller's, "
            "tuned before the show; no patch row may drive it") in notes
    assert "dropped hand:left.roll → ghost.guide: not modulatable" in notes
    assert "dropped lfo:0 → ghost.tethers: not modulatable" in notes
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert rig.reg["ghost.mirror"].value is False

    # a saved row on a meta param drops with a note, and a later save removes it
    r, home = rig, rig.home
    path = put(home, "LEANS", routes=[
        {"source": "hand:left.y", "target": "master.gain", "op": "push", "value": 0.375},
        {"source": "axis:RX", "target": "master.dyn", "op": "push", "value": 0.2},
        {"source": "hand:right.y", "target": "view.speed", "op": "push", "value": 0.45}],
        desk=[{"source": "cc:0:48", "target": "tempo.bpm", "op": "abs"},
              {"source": "cc:0:49", "target": "view.bright", "op": "abs"}],
        macros={"macro.1": {"subs": [
            {"depth": {"source": "hand:left.y", "target": "master.gain"}, "from": 0.0, "to": 1.0},
            {"base": "view.bright", "from": 0.0, "to": 0.5}]}})
    before = path.read_bytes()
    r.loaded_patch.load("LEANS")
    table, notes = r.router.table, r.loaded_patch.notes
    assert any(n.startswith("dropped hand:left.y → master.gain: " + WORDS) for n in notes)
    assert any(n.startswith("dropped axis:RX → master.dyn: master.dyn is") for n in notes)
    assert any(n.startswith("dropped cc:0:48 → tempo.bpm: tempo.bpm is") for n in notes)
    assert any("depth subscriber on hand:left.y → master.gain" in n for n in notes)
    assert [b.target for b in table.routes()] == ["view.speed"]
    assert [b.target for b in table.desk()] == ["view.bright"]
    assert path.read_bytes() == before and not r.lib.is_dirty("loadable")
    r.lib.save_as("loadable", "LEANS")
    doc = json.loads(path.read_text())
    assert [x["target"] for x in doc["routes"]] == ["view.speed"]
    assert [x["target"] for x in doc["desk"]] == ["view.bright"]
    assert doc["macros"]["macro.1"]["subs"] == [{"base": "view.bright", "from": 0.0, "to": 0.5}]
    r.loaded_patch.load("LEANS")
    assert not [n for n in r.loaded_patch.notes if "meta controller" in n]


def test_a_row_scaled_by_a_meta_param_loads_and_moves_only_its_target(tmp_path):
    r = boot(tmp_path)
    put(r.home, "SCALED", routes=[
        {"source": "lane:0", "target": "view.bright", "op": "push", "value": 0.5,
         "rest": 0.0, "scale": "master.gain"}])
    assert r.loaded_patch.load("SCALED") == []
    assert not [n for n in r.loaded_patch.notes if "master.gain" in n]
    assert [b.scale for b in r.router.table.routes()] == ["master.gain"]
    gain, bright = r.reg["master.gain"], r.reg["view.bright"]
    bright.set_norm(0.25)
    table = r.router.table
    table.set_routes([])
    table.add(Binding("lane:0", "view.bright", "push", 0.5, rest=0.0, scale="master.gain"))
    moved = {}
    for at in (0.0, 1.0):
        gain.set(at)
        r.router.modulate(_lanes())
        r.reg.apply()
        moved[at] = bright._norm_of(bright.value)
    assert moved[0.0] == pytest.approx(0.25) and moved[1.0] == pytest.approx(0.75)
    assert gain.value == 1.0 and not gain.modulated


@pytest.mark.parametrize("door, arg", [
    ("learn", "hand:left.y"),
    ("learn", "axis:RX"),
    ("modifier", None),
    ("row", "push"),
    ("row", "position"),
])
def test_no_door_lets_a_performer_row_move_a_meta_param(tmp_path, door, arg):
    r = boot(tmp_path)
    table = r.router.table
    if door == "learn":
        lrn = Learn(r.reg, table)
        lrn.arm("master.gain")
        lrn.learn_source(arg)
        assert lrn.refused and WORDS in lrn.last and lrn.learning is None
        assert lrn.pending is None and not table.routes_to("master.gain")
    elif door == "modifier":
        m = table.add_modifier("scale", ("hand:left.y",), r.reg)
        with pytest.raises(ValueError, match=WORDS):
            table.add(Binding(m.address, "master.gain", "push", 0.3))
    else:
        p = r.reg["master.gain"]
        p.set_norm(0.5)
        table.bindings.append(Binding("lane:0", "master.gain", arg, 1.0))
        for _ in range(2):
            r.router.modulate(_lanes())
            r.reg.apply()
        assert p.norm == pytest.approx(0.5) and not p.modulated


def test_retired_and_invariant_desk_rows_drop_and_the_rest_loads(rig):
    lib, t = rig.loaded_patch.lib, rig.midi.table
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    (lib.home / "loadable" / "old-desk.json").write_text(
        json.dumps(lifted(json.loads((FIXTURES / "old-desk.json").read_text()))))
    lib.loaded_patch.load("OLD DESK")
    assert lib.current("loadable") == "OLD DESK"
    assert lib.loaded_patch.desk_notes == [
        ("dropped note:7:52 → camera.reset: that control is invariant, the meta controller's")]
    assert [b.source for b in t.desk()] == ["cc:0:48", "cc:0:55", "note:0:86"]
    for (pid, n), want in zip(TOGGLES, (True, False, True, False), strict=True):
        assert bool(rig.reg[pid].value) is want
        (b,) = [x for x in t.active() if x.number == n and x.kind == "note"]
        assert b.layer is None
    rig.midi.poll()
    assert [leds(rig, n)[-1] for _p, n in TOGGLES] == [1, 0, 1, 0]
    assert not lib.is_dirty("loadable")


def test_a_loadable_row_on_an_owners_invariant_fader_drops_with_the_invariant_note(rig):
    """Where the owner kept a fader invariant, a loadable patch's row on it is
    dropped with the invariant note, as on any invariant control."""
    t = rig.midi.table
    for b in [x for x in t.bindings if x.source == f"cc:0:{FADER}"]:
        t.bindings.remove(b)
    t.bindings.append(Binding(f"cc:0:{FADER}", "view.speed", "abs", ring=0))
    lib = load_fixture(rig)
    assert lib.loaded_patch.desk_notes == [
        (f"dropped cc:0:{FADER} → view.points_alpha: that control is invariant, the "
         "meta controller's")]
