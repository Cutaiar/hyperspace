"""A load says, rather than fails on, what a patch may not carry, and never rewrites the file."""

# ruff: noqa: F811 — `rig` is the midi fixture, taken as an argument

import json

import numpy as np
import pytest
from built import patch
from support.analyzer import feed
from support.loadable import boot, put
from support.midi import leds, rig  # noqa: F401 — the fixture

from hyperspace import apc40
from hyperspace.bands import CEIL
from hyperspace.learn import Learn
from hyperspace.routing import Binding
from hyperspace.view import shape_of

from ._carry1 import FADER, load_fixture

# a loadable patch whose desk holds the four factory toggle rows on scene
# launch 1-4 (dropped quietly at load: the meta controller's rows do the same
# job) and a row on track 8's clip stop, the desk's SAVE (dropped with a note)
OLD_DESK = patch(
    "OLD DESK",
    graph={"frame": "wired", "nodes": [{"kind": "camera"}],
           "wires": [{"from": "camera.1", "to": "scene.camera"},
                     {"from": "shape.1", "to": "scene.geometry"},
                     {"from": "scene", "to": "output.all.image"}]},
    values={"shape.1.points": True, "shape.1.lines": False, "shape.1.faces": True,
            "shape.1.rotate": False, "shape.1.scale": 1.1},
    desk=[{"source": "cc:0:48", "target": "shape.1.bright", "op": "abs", "feedback": "ring"},
          {"source": "cc:0:55", "target": "shape.1.scale", "op": "abs", "feedback": "ring"},
          *({"source": f"note:0:{n}", "target": f"shape.1.{k}", "op": "toggle",
             "feedback": "led"}
            for n, k in zip((82, 83, 84, 85), ("points", "lines", "faces", "rotate"),
                            strict=True)),
          {"source": "note:0:86", "target": "shape.1.reset", "op": "toggle", "feedback": "led"},
          {"source": "note:7:52", "target": "shape.1.reset", "op": "toggle",
           "feedback": "led"}])
TOGGLES = (("shape.1.points", apc40.N_SCENE[0]), ("shape.1.lines", apc40.N_SCENE[1]),
           ("shape.1.faces", apc40.N_SCENE[2]), ("shape.1.rotate", apc40.N_SCENE[3]))
WORDS = "band.analyzer.gain is the meta controller's"


def _lanes(router, n=64):
    """The `analyzer` device's lanes fed to `router`, every lane at its ceiling."""
    feed(router, np.full(n, CEIL))


def test_ids_a_patch_may_not_carry_are_dropped_with_a_note_and_the_rest_lands(tmp_path):
    rig = boot(tmp_path / "a")
    put(rig.home, "NOISY",
        values={"shape.1.form": 6, "tempo.bpm": 150.0, "band.analyzer.gain": 2.0, "nebula.glow": 0.3},
        routes=[{"source": "key:X", "target": "shape.1.faces", "op": "toggle"},
                {"source": "hand:7", "target": "shape.1.bright", "op": "push", "value": 0.2},
                {"source": "hand:8", "target": "shape.1.bright", "op": "push", "value": 0.4}])
    assert rig.loaded_patch.load("NOISY") == ["nebula.glow"]
    notes = rig.loaded_patch.notes
    assert "tempo.bpm is the meta controller's, ignored" in notes
    assert "band.analyzer.gain is the meta controller's, ignored" in notes
    assert "1 unknown id(s): nebula.glow" in notes
    assert "dropped key:X → shape.1.faces (toggle): not a performer row" in notes
    assert any(n.startswith("dropped hand:8 → shape.1.bright") for n in notes)
    assert rig.lib.warning.startswith("patch NOISY: ")
    assert shape_of(rig.view).form == 6 and [b.source for b in rig.router.table.routes()] == ["hand:7"]



def test_routes_onto_settings_or_meta_params_drop_with_a_note_and_the_file_is_untouched(tmp_path):
    rig = boot(tmp_path)
    path = put(rig.home, "MIRRORED", graph={"frame": "wired", "nodes": [{"kind": "hands"}],
                                            "wires": [{"from": "hands.1",
                                                       "to": "hands.1.guide.hands"}]},
               routes=[
        {"source": "hand:right.x", "target": "hands.mirror", "op": "position"},
        {"source": "hand:left.roll", "target": "hands.1.guide.show", "op": "position"},
        {"source": "lfo:0", "target": "hands.1.guide.tethers", "op": "push", "value": 0.5},
        {"source": "hand:right.y", "target": "instances.1.amplitude", "op": "position"}])
    before = (path.read_bytes(), path.stat().st_mtime_ns)
    rig.loaded_patch.load("MIRRORED")
    table = rig.router.table
    for pid in ("hands.mirror", "hands.1.guide.show", "hands.1.guide.tethers"):
        assert not table.routes_to(pid), pid
    assert table.owner("instances.1.amplitude").source == "hand:right.y"
    notes = rig.loaded_patch.notes
    assert ("dropped hand:right.x → hands.mirror: hands.mirror is the meta controller's, "
            "tuned before the show; no patch row may drive it") in notes
    assert "dropped hand:left.roll → hands.1.guide.show: not modulatable" in notes
    assert "dropped lfo:0 → hands.1.guide.tethers: not modulatable" in notes
    assert (path.read_bytes(), path.stat().st_mtime_ns) == before
    assert rig.reg["hands.mirror"].value is False

    # a saved row on a meta param drops with a note, and a later save removes it
    r, home = rig, rig.home
    path = put(home, "LEANS", routes=[
        {"source": "hand:left.y", "target": "band.analyzer.gain", "op": "push", "value": 0.375},
        {"source": "axis:RX", "target": "band.analyzer.dyn", "op": "push", "value": 0.2},
        {"source": "hand:right.y", "target": "shape.1.speed", "op": "push", "value": 0.45}],
        desk=[{"source": "cc:0:48", "target": "tempo.bpm", "op": "abs"},
              {"source": "cc:0:49", "target": "shape.1.bright", "op": "abs"}],
        macros={"macro.1": {"subs": [
            {"depth": {"source": "hand:left.y", "target": "band.analyzer.gain"}, "from": 0.0, "to": 1.0},
            {"base": "shape.1.bright", "from": 0.0, "to": 0.5}]}})
    before = path.read_bytes()
    r.loaded_patch.load("LEANS")
    table, notes = r.router.table, r.loaded_patch.notes
    assert any(n.startswith("dropped hand:left.y → band.analyzer.gain: " + WORDS) for n in notes)
    assert any(n.startswith("dropped axis:RX → band.analyzer.dyn: band.analyzer.dyn is") for n in notes)
    assert any(n.startswith("dropped cc:0:48 → tempo.bpm: tempo.bpm is") for n in notes)
    assert any("depth subscriber on hand:left.y → band.analyzer.gain" in n for n in notes)
    assert [b.target for b in table.routes()] == ["shape.1.speed"]
    assert [b.target for b in table.desk()] == ["shape.1.bright"]
    assert path.read_bytes() == before and not r.lib.is_dirty("loadable")
    r.lib.save_as("loadable", "LEANS")
    doc = json.loads(path.read_text())
    assert [x["target"] for x in doc["routes"]] == ["shape.1.speed"]
    assert [x["target"] for x in doc["desk"]] == ["shape.1.bright"]
    assert doc["macros"]["macro.1"]["subs"] == [{"base": "shape.1.bright", "from": 0.0, "to": 0.5, "id": 2}]
    r.loaded_patch.load("LEANS")
    assert not [n for n in r.loaded_patch.notes if "meta controller" in n]


def test_a_row_scaled_by_a_meta_param_loads_and_moves_only_its_target(tmp_path):
    r = boot(tmp_path)
    put(r.home, "SCALED", routes=[
        {"source": "lane@analyzer:0", "target": "shape.1.bright", "op": "push", "value": 0.5,
         "rest": 0.0, "scale": "band.analyzer.gain"}])
    assert r.loaded_patch.load("SCALED") == []
    assert not [n for n in r.loaded_patch.notes if "band.analyzer.gain" in n]
    assert [b.scale for b in r.router.table.routes()] == ["band.analyzer.gain"]
    gain, bright = r.reg["band.analyzer.gain"], r.reg["shape.1.bright"]
    bright.set_norm(0.25)
    table = r.router.table
    table.set_routes([])
    table.add(Binding("lane@analyzer:0", "shape.1.bright", "push", 0.5, rest=0.0, scale="band.analyzer.gain"))
    moved = {}
    for at in (0.0, 1.0):
        gain.set(at)
        _lanes(r.router)
        r.router.modulate()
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
        lrn.arm("band.analyzer.gain")
        lrn.learn_source(arg)
        assert lrn.refused and WORDS in lrn.last and lrn.learning is None
        assert lrn.pending is None and not table.routes_to("band.analyzer.gain")
    elif door == "modifier":
        m = table.add_modifier("scale", ("hand:left.y",), r.reg)
        with pytest.raises(ValueError, match=WORDS):
            table.add(Binding(m.address, "band.analyzer.gain", "push", 0.3))
    else:
        p = r.reg["band.analyzer.gain"]
        p.set_norm(0.5)
        table.bindings.append(Binding("lane@analyzer:0", "band.analyzer.gain", arg, 1.0))
        for _ in range(2):
            _lanes(r.router)
            r.router.modulate()
            r.reg.apply()
        assert p.norm == pytest.approx(0.5) and not p.modulated


def test_retired_and_invariant_desk_rows_drop_and_the_rest_loads(rig):
    lib, t = rig.loaded_patch.lib, rig.midi.table
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    (lib.home / "loadable" / "old-desk.json").write_text(
        json.dumps(OLD_DESK))
    lib.loaded_patch.load("OLD DESK")
    assert lib.current("loadable") == "OLD DESK"
    assert lib.loaded_patch.desk_notes == [
        ("dropped note:7:52 → shape.1.reset: that control is invariant, the meta controller's")]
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
    t.bindings.append(Binding(f"cc:0:{FADER}", "shape.1.speed", "abs", ring=0))
    lib = load_fixture(rig)
    assert lib.loaded_patch.desk_notes == [
        (f"dropped cc:0:{FADER} → shape.1.points_alpha: that control is invariant, the "
         "meta controller's")]
