"""Newer files refused, older files climbed through the one ladder, and the first save keeps a backup."""

from __future__ import annotations

import copy
import json
import math
import shutil
from pathlib import Path
from types import SimpleNamespace

import pytest
from conftest import boot_home
from support.graph_frame import views

from hyperspace import framewords as W
from hyperspace import graph as G
from hyperspace import headless, library, patches
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.fx import FxState, retaper_of
from hyperspace.library import LOADABLE, NEWER_WORDS, Library, LibraryError
from hyperspace.params import Kind, build_registry
from hyperspace.routing import Bindings as _Bindings
from hyperspace.routing import Router as _Router
from hyperspace.view import ViewState
from tools.migration import cameraids, fragments, shows, slotids
from tools.migration import graphmigrate as M

from ._2 import make

ROOT = Path(__file__).resolve().parents[2]
KINETIC = ROOT / "loadable" / "kinetic"
DISTORT = ROOT / "loadable" / "distort"
CANDIDATES = ROOT / "tests" / "fixtures" / "macro-candidates"


def _put(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    return path


def _w(a: str, b: str) -> dict:
    return {"from": a, "to": b}


# ---------------------------------------------------------------- newer files

@pytest.mark.parametrize("kind", ["install", "loadable"])
def test_a_file_from_a_newer_build_is_refused_with_update_words(tmp_path, kind):
    assert "uv sync" in NEWER_WORDS
    if kind == "install":
        lib = Library(tmp_path, period=0.0)
        with pytest.raises(LibraryError, match="git pull and uv sync"):
            lib.install._take({"schema": "hyperspace.install/2"}, None, "room.json")
        return
    rig = boot_home(tmp_path / "h")
    path = _put(tmp_path / "h/loadable/next.json",
                {"schema": "hyperspace.loadable/26", "name": "next"})
    body = path.read_text()
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        rig.lib.read(LOADABLE, "next")
    assert path.read_text() == body


def test_a_bad_or_other_kind_file_is_refused_and_the_rest_still_lists(tmp_path):
    lib = make(tmp_path).lib
    d = tmp_path / "patches" / "view"
    d.mkdir(parents=True)
    (d / "broken.json").write_text("{not json")
    (d / "future.json").write_text(json.dumps({"schema": "hyperspace.preset/11", "name": "F",
                                               "group": "view", "values": {}}))
    (d / "other.json").write_text(json.dumps({"schema": patches.SCHEMA, "name": "O",
                                              "group": "camera", "values": {}}))
    assert lib.list("view") == ["broken", "F", "O"]  # listed by name, or by file
    with pytest.raises(LibraryError, match="broken.json"):
        lib.load("view", "broken")
    with pytest.raises(LibraryError, match="newer"):
        lib.load("view", "F")
    with pytest.raises(LibraryError, match="a patch of the camera group, not a patch of the view"):
        lib.load("view", "O")
    with pytest.raises(LibraryError, match="no patch"):
        lib.load("view", "nope")


# ---------------------------------------------------------------- copies become slots

OLD = {"frame": "wired",
       "nodes": [{"kind": "hands", "laid": "over"},
                 {"kind": "effect", "file": "acid"},
                 {"kind": "composite"},
                 {"kind": "copy", "of": "acid.1"},
                 {"kind": "copy", "of": "acid.2", "instance": 2},
                 {"kind": "copy", "of": "acid.1", "instance": 3},
                 {"kind": "copy", "of": "teapot.1", "instance": 4}],
       "wires": [_w("shape", "scene.geometry"), _w("scene", "acid.1.image"),
                 _w("acid.1", "output.all.image"),
                 _w("scene", "acid.2.image"), _w("acid.2", "output.4.image"),
                 _w("scene", "composite.1.under"), _w("hands.1.layer", "composite.1.over"),
                 _w("hands.1", "hands.1.layer.hands"),
                 _w("composite.1", "copy.image"), _w("scene", "copy.aux"),
                 _w("copy", "output.2.image"),
                 _w("composite.1", "copy.2.image"), _w("copy.2", "copy.3.image"),
                 _w("copy.3", "output.3.image"),
                 _w("scene", "copy.4.image"), _w("copy.4", "output.5.image")],
       "keys": ["copy.3", "acid.1"]}


def test_an_old_patch_with_copies_opens_with_them_as_effect_slots():
    # a section's copies of one effect instance, lowest copy instance first, become that
    # effect's next slots; a copy of no effect the section holds is dropped with its wires
    got, renames, notes = M.slots_of_copies(copy.deepcopy(OLD))
    assert renames == {"copy": "acid.1.slot.2", "copy.2": "acid.2.slot.2",
                       "copy.3": "acid.1.slot.3"}
    assert notes == [M.COPY_DROPPED.format(name="copy.4", of="teapot.1")]
    assert [e for e in got["nodes"] if e["kind"] in ("effect", "copy")] == [
        {"kind": "effect", "file": "acid", "slots": 3},
        {"kind": "effect", "file": "acid", "instance": 2, "slots": 2}]
    assert got["wires"] == [
        *OLD["wires"][:8],
        _w("composite.1", "acid.1.slot.2.image"), _w("scene", "acid.1.slot.2.aux"),
        _w("acid.1.slot.2", "output.2.image"),
        _w("composite.1", "acid.2.slot.2.image"), _w("acid.2.slot.2", "acid.1.slot.3.image"),
        _w("acid.1.slot.3", "output.3.image")]
    assert got["keys"] == ["acid.1.slot.3", "acid.1"]
    spec = G.read_graph(slotids.document({"graph": M.todays_names(got)})["graph"])
    assert spec.notes == ()
    assert spec.slots == (G.SlotAt("acid.1", 1), G.SlotAt("acid.1", 2), G.SlotAt("acid.1", 3),
                          G.SlotAt("acid.2", 1), G.SlotAt("acid.2", 2))
    # the frame builds an effect pass per copy, each its effect's, on the picture the copy took
    g = G.build_graph(views(5), spec.wiring(), effects=("acid.1", "acid.2"))
    for name, effect, src in (("acid.1.slot.2", "acid.1", "composite.1"),
                              ("acid.2.slot.2", "acid.2", "composite.1"),
                              ("acid.1.slot.3", "acid.1", "acid.2.slot.2")):
        n = g.nodes[name]
        assert isinstance(n, G.Effect) and n.effect == effect and n.inputs["image"].name == src
    assert g.nodes["acid.1.slot.2"].inputs["aux"].name == "scene"
    # a section with no copy is the same object back
    assert M.slots_of_copies(got)[0] is got

    # a copy past the most slots is dropped and said
    past = {"frame": "wired", "nodes": [{"kind": "copy", "of": "acid.1", "instance": k}
                                        for k in range(1, G.MAX_SLOTS + 1)],
            "wires": [_w("scene", "acid.1.image"), _w("acid.1", "output.all.image")]}
    got, renames, notes = M.slots_of_copies(past)
    assert len(renames) == G.MAX_SLOTS - 1
    assert notes == [M.COPY_PAST_SLOTS.format(name=f"copy.{G.MAX_SLOTS}", of="acid.1",
                                              most=G.MAX_SLOTS)]
    assert G.read_graph(slotids.document({"graph": got})["graph"]).notes == ()

    # `/11` -> `/12`: places and group memberships of the copies dropped, a `/12` passes as it is
    doc = {"schema": M.ELEVEN_SCHEMA, "name": "copies", "values": {},
           "graph": copy.deepcopy(OLD),
           "layout": {"render:acid.1": [1, 2], "render:copy": [3, 4], "render:copy.3": [5, 6]},
           "groups": [{"id": "group.1", "name": "g", "open": False,
                       "nodes": ["render:copy", "render:acid.1"]}]}
    fwd = M.forward(copy.deepcopy(doc), {})
    assert fwd.doc["schema"] == M.TWENTY_FIVE_SCHEMA == M.SAVE_SCHEMA
    assert fwd.migrated == M.SLOTS_MIGRATED_NOTE.format(old=M.ELEVEN_SCHEMA,
                                                        new=M.TWENTY_FIVE_SCHEMA)
    assert fwd.migrate_notes == (M.COPY_DROPPED.format(name="copy.4", of="teapot.1"),)
    assert fwd.doc["graph"] == slotids.document({"graph": cameraids.section(
        M.todays_names(M.slots_of_copies(OLD)[0]))})["graph"]
    assert fwd.doc["layout"] == {"render:acid.1": [1, 2]}
    assert fwd.doc["groups"][0]["nodes"] == ["render:acid.1"]
    again = M.forward(copy.deepcopy(fwd.doc), {})
    assert again.doc == fwd.doc and again.migrated == "" and again.migrate_notes == ()

    # a keyed copy's knobs and node-mode pointer follow it to its slot
    keyed = {"schema": M.ELEVEN_SCHEMA, "name": "keyed", "graph": copy.deepcopy(OLD),
             "values": {"copy.key.level": 0.7, "copy.2.key.soft": 0.3, "view.bright": 1.0},
             "routes": [{"source": "lane:0", "target": "copy.key.level", "op": "push"}],
             "node_mode": [{"player": 1, "controller": "midi", "node": "render:copy"}]}
    got = M.forward(copy.deepcopy(keyed), {}).doc
    assert got["graph"]["keys"] == ["acid.1.slot.3", "acid.1.slot.1"]
    assert got["values"] == {"acid.1.slot.2.key.level": 0.7, "acid.2.slot.2.key.soft": 0.3,
                             "shape.1.bright": 1.0}
    assert got["routes"][0]["target"] == "acid.1.slot.2.key.level"
    assert got["node_mode"][0]["node"] == "render:acid.1"
    frag = {"schema": "hyperspace.patch/2", "name": "f",
            "nodes": [{"kind": "effect", "file": "acid"}, {"kind": "copy", "of": "acid"}],
            "wires": [_w("acid.1", "copy.image")], "keys": ["copy"],
            "values": {"copy.key.level": 0.7}}
    new = fragments.forward(frag)
    assert new["keys"] == ["acid.1.slot.2"] and new["values"] == {"acid.1.slot.2.key.level": 0.7}
    assert patches.check(new) == []


def test_an_old_fragment_with_a_copy_reads_as_slots():
    old = {"schema": "hyperspace.patch/2", "name": "two looks",
           "nodes": [{"kind": "effect", "file": "acid"}, {"kind": "copy", "of": "acid"}],
           "wires": [_w("acid.1", "copy.image")],
           "ports": [{"id": "in", "type": "image", "to": "acid.1.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "copy", "was": "output.2.image"}],
           "layout": {"render:acid.1": [0, 0], "render:copy": [1, 0]},
           "keys": ["copy"]}
    new = fragments.forward(old)
    assert new["schema"] == patches.SCHEMA
    assert new["nodes"] == [{"kind": "effect", "file": "acid", "slots": 2}]
    assert new["wires"] == [_w("acid.1.slot.1", "acid.1.slot.2.image")]
    assert new["ports"][1]["from"] == "acid.1.slot.2" and new["ports"][0]["to"] == "acid.1.slot.1.image"
    assert new["layout"] == {"render:acid.1": [0, 0]} and new["keys"] == ["acid.1.slot.2"]
    assert patches.check(new) == []
    assert fragments.forward(new) == new


# ---------------------------------------------------------------- point clouds

def test_old_point_clouds_open_as_the_patchs_own_cloud_nodes():
    section = {"frame": "wired", "nodes": [],
               "wires": [{"from": "shape", "to": "scene.geometry"},
                         {"from": "scene", "to": "output.all.image"}]}
    doc = {"schema": M.TWELVE_SCHEMA, "graph": section, "values": {"cloud.size": 4.0},
           "routes": [{"source": "band:bass", "target": "cloud.size"}]}
    was = json.dumps(doc, sort_keys=True)
    out, notes, n = M.thirteen(doc, ("scan", "desk"))
    assert json.dumps(doc, sort_keys=True) == was                     # pure
    assert n == 2 and out["values"] == {"cloud.size": 4.0, "cloud.2.size": 4.0}
    assert notes == [M.CLOUD_ROWS_NOTE.format(rows="cloud.size", others="cloud.2")]
    # a section that never names the scene draws no cloud, and gains none
    bare = {**doc, "graph": {"frame": "wired", "nodes": [], "wires": []}}
    assert M.thirteen(bare, ("scan",))[2] == 0
    # a `/13` is never migrated again
    fwd = M.forward({**out, "schema": M.THIRTEEN_SCHEMA}, {}, clouds=("scan", "desk", "x"))
    assert [e for e in fwd.doc["graph"]["nodes"] if e["kind"] == "cloud"] == \
        [e for e in out["graph"]["nodes"] if e["kind"] == "cloud"]


# ---------------------------------------------------------------- Hue cycle

def _section(wires, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": "shape", "to": "scene.geometry"},
                      {"from": "pattern", "to": "shape.faces"}, *wires]}


def _doc(**rest):
    section = _section([{"from": "scene", "to": "huecycle.1.image"},
                        {"from": "huecycle.1", "to": "output.all.image"}],
                       [{"kind": "effect", "file": "huecycle"}])
    return {"schema": "hyperspace.loadable/17", "name": "t", "graph": section, **rest}


def _plain():
    doc = _doc(
        values={"huecycle.1.on": True, "huecycle.1.paint": 0.4, "huecycle.1.spread": 2.0,
                "huecycle.1.rings": 0.25, "huecycle.1.speed": 0.5},
        routes=[{"source": "lane:0", "target": "huecycle.1.spread", "op": "push", "value": 0.4},
                {"source": "lane:1", "target": "huecycle.1.paint", "op": "push", "value": 0.3},
                {"source": "lane:2", "target": "huecycle.1.rings", "op": "push", "value": 0.3}],
        desk=[{"source": "cc:*:23", "target": "huecycle.1.spread", "op": "abs"},
              {"source": "cc:*:24", "target": "huecycle.1.spread", "op": "set", "value": 0.5}],
        macros={"macro.1": {"label": "m", "subs": [
            {"base": "huecycle.1.spread", "from": 0.0, "to": 1.0},
            {"base": "huecycle.1.paint", "from": 0.2, "to": 0.8}]}},
        layout={"render:huecycle.1": [10, 20]},
        groups=[{"id": "group.1", "name": "g", "nodes": ["render:huecycle.1"]}])
    got, notes = M.hue_turns(doc)
    assert "huecycle" not in json.dumps(got)
    v = got["values"]
    assert v["hueturn.1.paint"] == 0.4 and v["hueturn.1.speed"] == 0.5 and v["hueturn.1.on"]
    assert "hueturn.1.spread" not in v and "hueturn.1.rings" not in v
    assert v["scale.1.mul"] == 0.75 and v["scale.2.mul"] == 0.25      # 1 - Rings, Rings
    assert v["scale.3.mul"] == 2.0                                       # Spread
    assert v["line.1.angle"] == pytest.approx(math.pi / 4) and v["rings.1.scale"] == 2.0
    routes = {r["source"]: r for r in got["routes"]}
    assert routes["lane:0"]["target"] == "scale.3.mul" and routes["lane:0"]["value"] == 0.2
    assert routes["lane:1"]["target"] == "hueturn.1.paint" and routes["lane:1"]["value"] == 0.3
    assert "lane:2" not in routes                                         # Rings: left out
    desk = {r["source"]: r for r in got["desk"]}
    assert desk["cc:*:23"]["target"] == "scale.3.mul"                  # kept, said
    assert desk["cc:*:24"]["value"] == 0.75        # Spread 2 (norm 0.5) is x 2 (norm 0.75)
    subs = got["macros"]["macro.1"]["subs"]
    assert subs[0] == {"base": "scale.3.mul", "from": 0.5, "to": 1.0}
    assert subs[1]["base"] == "hueturn.1.paint"
    assert got["layout"] == {"render:hueturn.1": [10, 20]}
    assert got["groups"][0]["nodes"] == ["render:hueturn.1"]
    assert any("Hue turn now" in n for n in notes)
    assert any("places the bands' Scale ×" in n for n in notes)
    assert any("left out" in n for n in notes)
    turn = next(w for w in got["graph"]["wires"] if w["to"] == "hueturn.1.turn")
    assert turn == {"from": "scale.3", "to": "hueturn.1.turn", "depth": 360.0}


def _keyed():
    doc = _doc(values={"huecycle.1.on": True, "huecycle.1.key.level": 0.2})
    doc["graph"]["keys"] = ["huecycle.1"]
    got, _ = M.hue_turns(doc)
    assert got["graph"]["keys"] == ["hueturn.1"]
    assert got["values"]["hueturn.1.key.level"] == 0.2 and "huecycle" not in json.dumps(got)


def _second_instance():
    section = _section([{"from": "scene", "to": "huecycle.2.image"},
                        {"from": "huecycle.2", "to": "output.all.image"},
                        {"from": "hands.1.layer", "to": "huecycle.2.slot.2.image"},
                        {"from": "huecycle.2.slot.2", "to": "output.1.image"}],
                       [{"kind": "effect", "file": "huecycle", "instance": 2, "slots": 2},
                        {"kind": "effect", "file": "hueturn"}, {"kind": "effect", "file": "line"}])
    got, _ = M.hue_turns({"graph": section, "values": {"huecycle.2.paint": 0.1}})
    pairs = {(w["from"], w["to"]) for w in got["graph"]["wires"]}
    assert {("scene", "hueturn.2.image"), ("hueturn.2.slot.2", "output.1.image"),
            ("hands.1.layer", "hueturn.2.slot.2.image"), ("line.2", "scale.1.image")} <= pairs
    assert {"kind": "effect", "file": "hueturn", "instance": 2, "slots": 2} in got["graph"]["nodes"]
    assert got["values"]["hueturn.2.paint"] == 0.1
    spec = G.read_graph(slotids.document({"graph": M.todays_names(got["graph"])})["graph"],
                        effects=set(FxState().specs))
    assert not spec.notes, spec.notes


def _knobs_only():
    doc = {"graph": _section([{"from": "scene", "to": "output.all.image"}]),
           "values": {"huecycle.1.on": False, "huecycle.1.paint": 0.2,
                      "huecycle.1.spread": 1.0},
           "macros": {"macro.1": {"label": "m",
                                  "subs": [{"base": "huecycle.1.speed", "from": 0, "to": 1}]}}}
    got, notes = M.hue_turns(doc)
    assert got["values"] == {"hueturn.1.on": False, "hueturn.1.paint": 0.2}
    assert got["macros"]["macro.1"]["subs"][0]["base"] == "hueturn.1.speed"
    assert got["graph"] == doc["graph"] and notes


def _field_wired():
    doc = _doc(values={"huecycle.1.on": True})
    doc["graph"]["nodes"].append({"kind": "effect", "file": "noise"})
    doc["graph"]["wires"] += [{"from": "noise.1", "to": "huecycle.1.spread", "depth": 0.5},
                              {"from": "noise.1", "to": "huecycle.1.rings", "depth": 0.25}]
    got, _ = M.hue_turns(doc)
    wires = got["graph"]["wires"]
    assert {"from": "noise.1", "to": "scale.3.mul", "depth": 0.5} in wires
    assert {"from": "noise.1", "to": "scale.2.mul", "depth": 0.25} in wires       # Rings
    assert {"from": "noise.1", "to": "scale.1.mul", "depth": -0.25} in wires        # 1 - Rings
    assert not any(w["to"].endswith((".spread", ".rings")) for w in wires)
    spec = G.read_graph(slotids.document({"graph": M.todays_names(got["graph"])})["graph"],
                        effects=set(FxState().specs))
    assert not spec.notes, spec.notes


def _spread_push_without_depth():
    doc = _doc(values={"huecycle.1.on": True},
               routes=[{"source": "lane:0", "target": "huecycle.1.spread", "op": "push"}])
    got, _ = M.hue_turns(doc)
    assert got["routes"][0] == {"source": "lane:0", "target": "scale.3.mul", "op": "push",
                                "value": 0.5}


def _spread_position_row():
    # a position sets the knob's place: kept, said, as an abs row
    doc = _doc(values={"huecycle.1.on": True},
               routes=[{"source": "lane:0", "target": "huecycle.1.spread", "op": "position",
                        "value": 0.8}])
    got, notes = M.hue_turns(doc)
    assert got["routes"][0]["value"] == 0.8 and got["routes"][0]["target"] == "scale.3.mul"
    assert any("places the bands' Scale ×" in n for n in notes)


HUE_CASES = [_plain, _keyed, _second_instance, _knobs_only, _field_wired,
             _spread_push_without_depth, _spread_position_row]


@pytest.mark.parametrize("case", HUE_CASES, ids=lambda f: f.__name__.strip("_").replace("_", "-"))
def test_a_retired_hue_cycle_opens_as_hue_turn_and_its_fields(case):
    case()


def test_a_document_without_hue_cycle_passes_through_unchanged():
    doc = {"graph": _section([{"from": "scene", "to": "output.all.image"}]), "values": {}}
    assert M.hue_turns(doc) == (doc, [])
    assert M.hue_turns(doc)[0] is doc


def test_a_hue_cycle_fragment_retires_through_its_ladder():
    doc = {"schema": "hyperspace.patch/3", "name": "p",
           "nodes": [{"kind": "effect", "file": "huecycle"}],
           "wires": [],
           "ports": [{"id": "in", "type": "image", "to": "huecycle.1.image", "was": "scene"},
                     {"id": "out", "type": "image", "from": "huecycle.1", "was": "output.all.image"}],
           "values": {"huecycle.1.spread": 0.5}}
    got = fragments.forward(doc)
    assert "huecycle" not in json.dumps(got)
    assert got["ports"][0]["to"] == "hueturn.1.slot.1.image"
    assert got["ports"][1]["from"] == "hueturn.1.slot.1"
    assert {"from": "scale.3.slot.1", "to": "hueturn.1.turn", "depth": 360.0} in got["wires"]
    assert patches.check(got) == []


# ---------------------------------------------------------------- hands through the effects

def test_hands_through_the_effects_runs_through_every_pass_and_slot():
    sec = {"frame": "wired", "nodes": [{"kind": "effect", "file": "acid", "slots": 2}],
           "wires": [_w("shape.1", "scene.geometry"), _w("hands.1", "hands.1.layer.hands"),
                     _w("scene", "acid.1.slot.1.image"), _w("scene", "acid.1.slot.1.aux"),
                     _w("acid.1.slot.1", "acid.1.slot.2.image"),
                     _w("hands.1.layer", "acid.1.slot.2.aux"),
                     _w("acid.1.slot.2", "output.all.image"),
                     _w("hands.1.layer", "output.all.hands")]}
    got = W.through_wires(G.read_graph(sec), 2)
    assert [e for e in got if "kind" in e][1:] == [
        {"kind": "effect", "file": "acid", "slots": 4}]
    wires = [(w["from"], w["to"]) for w in got if "kind" not in w]
    assert ("composite.1", "acid.1.slot.3.image") in wires
    assert ("scene", "acid.1.slot.3.aux") in wires
    assert ("acid.1.slot.3", "acid.1.slot.4.image") in wires
    assert ("hands.1.layer", "acid.1.slot.4.aux") in wires
    assert ("acid.1.slot.4", "output.2.image") in wires


# ---------------------------------------------------------------- the shipped patches

_FILES_OF_FX = FxState().files


def _only_look_back_notes(warning: str) -> bool:
    """No warning, or only notes from the look-back's conversion to public parts."""
    return not warning or (M.is_parts_note(warning) and "unknown id" not in warning
                           and "graph:" not in warning)


def _not_hue(notes) -> list:
    return [n for n in notes if "Hue cycle" not in n]


def _retapered(pid: str) -> bool:
    return retaper_of(pid, _FILES_OF_FX) is not None


def _read_candidate(path: Path) -> dict:
    """The candidate as a load reads it: through the one ladder."""
    specs = {n: (s.order, s.mix) for n, s in _FILES_OF_FX.items()}
    return M.forward(json.loads(path.read_text()), specs).doc


def _opens_kinetic(path: Path, tmp_path: Path) -> None:
    doc = json.loads(path.read_text())
    assert doc["name"] == path.stem
    folder = tmp_path / library.LOADABLE / "kinetic"
    folder.mkdir(parents=True)
    shutil.copy(path, folder / path.name)
    app = headless.make_app(tmp_path)
    missing = app.loaded_patch.load(f"kinetic/{path.stem}")
    assert missing == []
    assert _only_look_back_notes(app.lib.warning)
    # what lands is the document as the look-back's migration rewrites it: every row and value
    fwd = M.forward(doc, {})
    assert len(fwd.doc["routes"]) == len(doc["routes"])
    doc = fwd.doc
    live = {(b.source, b.target) for b in app.router.table.routes()}
    for row in doc["routes"]:
        assert (row["source"], row["target"]) in live, row
    for pid, value in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(value), pid


def _opens_distortion(path: Path, tmp_path: Path) -> None:
    doc = json.loads(path.read_text())
    assert doc["name"] == path.stem
    folder = tmp_path / library.LOADABLE / "distort"
    folder.mkdir(parents=True)
    shutil.copy(path, folder / path.name)
    app = headless.make_app(tmp_path)
    missing = app.loaded_patch.load(f"distort/{path.stem}")
    assert missing == []
    assert not app.lib.warning
    live = {(b.source, b.target) for b in app.router.table.routes()}
    for row in doc["routes"]:
        assert (row["source"], row["target"]) in live, row
    for pid, value in doc["values"].items():
        assert app.reg[pid].base == pytest.approx(value), pid


def _opens_candidate(path: Path, tmp_path: Path) -> None:
    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True)
    for f in sorted(CANDIDATES.glob("*.json")):
        shutil.copyfile(f, home / "loadable" / f.name)
    rig = boot_home(home)
    doc = _read_candidate(path)
    assert _not_hue(rig.loaded_patch.load(path.stem)) == []
    assert _not_hue(rig.loaded_patch.notes) == [] and rig.loaded_patch.desk_notes == []
    table = rig.router.table
    assert table.dropped == []
    assert [b.to_json() for b in table.routes()] == doc["routes"]
    assert table.macros_doc() == doc["macros"]          # no subscriber dropped
    # the file is one scene: landing the macros at their resting positions moves no base
    # off the file's own value
    for pid, v in doc["values"].items():
        p = rig.reg[pid]
        if p.kind is Kind.CONTINUOUS and not _retapered(pid):
            assert p.norm == pytest.approx(p._norm_of(v), abs=1e-4), (path.stem, pid)


SHIPPED = [pytest.param(opens, p, id=f"{p.parent.name}/{p.stem}")
           for opens, folder in ((_opens_kinetic, KINETIC), (_opens_distortion, DISTORT),
                                 (_opens_candidate, CANDIDATES))
           for p in sorted(folder.glob("*.json"))]


@pytest.mark.slow
@pytest.mark.parametrize(("opens", "path"), SHIPPED)
def test_the_shipped_patches_open_through_the_ladder_with_no_note(opens, path, tmp_path):
    opens(path, tmp_path)


def _bare(home):
    """A library over an empty home with the desk's shared meta params — the
    pad's feel among them (routing._register_pad_feel, through the Router)."""
    chain = Analyzer(Analyser())
    lib = Library(home, period=0.0)
    reg = build_registry(ViewState(), Control(chain), SimpleNamespace(chain=chain), lib.install)
    table = _Bindings()
    _Router(reg, table)
    lib.attach(reg)
    return lib, table


def test_the_tool_renames_an_old_stick_spring_and_the_install_opens_as_it_was(tmp_path):
    """An install saved before the stick spring's knobs became duration and
    bounce holds `desk.pad.hz` / `.damp`: the tool writes them as today's ids
    (`shows.install_tidy`, a fixed point after), and the install then opens
    with no unknown ids and the same spring, clean."""
    lib, table = _bare(tmp_path)
    pr = lib.install
    pr.save("old")
    show = pr.path
    doc = json.loads(show.read_text())
    for k in ("desk.pad.duration", "desk.pad.bounce"):
        doc["tuning"].pop(k)
    doc["tuning"].update({"desk.pad.hz": 4.0, "desk.pad.damp": 0.3, "desk.pad.feel": 2})
    new = shows.install_tidy(doc)
    assert "desk.pad.hz" not in new["tuning"] and "desk.pad.damp" not in new["tuning"]
    assert (new["tuning"]["desk.pad.duration"], new["tuning"]["desk.pad.bounce"]) == \
        pytest.approx((0.25, 0.7))
    assert shows.install_tidy(new) is None
    show.write_text(json.dumps(new))
    lib.warning = ""
    assert pr.load(show) == [] and lib.warning == ""
    m = table.pad_feel
    assert m.mode == "spring" and (m.hz, m.damp) == pytest.approx((4.0, 0.3))
    assert not pr.is_dirty()
