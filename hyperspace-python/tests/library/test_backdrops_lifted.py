"""The tool lifts each backdrop to the composite it was: `scene` into `over`,
`image` into `under`, its alpha the composite's under alpha, its canvas
node and rows following; the app refuses the files that still hold one."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import graph as G
from hyperspace import headless, library, patches, schema
from tools.migration import backdrops, fragments
from tools.migration import graphmigrate as M


def _thirteen(**rest):
    section = {"frame": "wired",
               "nodes": [{"kind": "composite"}, {"kind": "backdrop", "instance": 2}],
               "wires": [{"from": "shape", "to": "scene.geometry"},
                         {"from": "scene", "to": "backdrop.scene"},
                         {"from": "channel.a", "to": "backdrop.image"},
                         {"from": "backdrop", "to": "composite.1.under"},
                         {"from": "scene", "to": "backdrop.2.scene"},
                         {"from": "channel.b", "to": "backdrop.2.image", "depth": 1.0},
                         {"from": "backdrop.2", "to": "composite.1.over"},
                         {"from": "composite.1", "to": "output.all.image"}],
               "keys": ["channel.a", "backdrop.2"]}
    return {"schema": "hyperspace.loadable/13", "name": "t", "graph": section, **rest}


def test_each_backdrop_is_a_composite_numbered_past_the_documents_own():
    doc = _thirteen(values={"backdrop.alpha": 0.75, "backdrop.2.alpha": 0.25},
                    routes=[{"source": "lfo:1", "target": "backdrop.2.alpha", "op": "push"}],
                    layout={"render:backdrop": [1, 2], "render:backdrop.2": [3, 4]},
                    groups=[{"id": "group.1", "name": "g", "open": False,
                             "nodes": ["render:backdrop"]}])
    fwd = M.forward(doc, {})
    out = fwd.doc
    assert out["schema"] == M.SAVE_SCHEMA == schema.SAVE_SCHEMA == "hyperspace.loadable/24"
    assert fwd.migrated == M.BACKDROPS_MIGRATED_NOTE.format(old="hyperspace.loadable/13",
                                                            new=M.SAVE_SCHEMA)
    sec = out["graph"]
    assert sec["nodes"] == [{"kind": "hands"}, {"kind": "composite"}, {"kind": "composite", "instance": 3},
                            {"kind": "composite", "instance": 2}, {"kind": "camera"}]
    assert {(w["from"], w["to"]) for w in sec["wires"]} >= {
        ("scene", "composite.2.over"), ("channel.a", "composite.2.under"),
        ("composite.2", "composite.1.under"), ("scene", "composite.3.over"),
        ("channel.b", "composite.3.under"), ("composite.3", "composite.1.over")}
    assert {"from": "channel.b", "to": "composite.3.under", "depth": 1.0} in sec["wires"]
    assert sec["keys"] == ["channel.a", "composite.3"]
    assert out["values"] == {"composite.2.under_alpha": 0.75, "composite.3.under_alpha": 0.25}
    assert out["routes"][0]["target"] == "composite.3.under_alpha"
    assert out["layout"] == {"render:composite.2": [1, 2], "render:composite.3": [3, 4]}
    assert out["groups"][0]["nodes"] == ["render:composite.2"]
    spec = G.read_graph(sec)
    assert spec.notes == () and [c.name for c in spec.composites()] == [
        "composite.1", "composite.2", "composite.3"]
    # a fixed point: a current file comes back as it is
    assert M.forward(out, {}).doc == out


def test_a_backdrop_alpha_with_no_backdrop_goes_and_says_its_rows():
    doc = {"schema": "hyperspace.loadable/13", "name": "t",
           "graph": {"frame": "wired", "nodes": [], "wires": [
               {"from": "shape", "to": "scene.geometry"},
               {"from": "scene", "to": "output.all.image"}]},
           "values": {"backdrop.alpha": 1.0, "view.speed": 0.5},
           "desk": [{"source": "cc:0:1", "target": "backdrop.alpha", "op": "abs"}]}
    fwd = M.forward(doc, {})
    assert fwd.doc["values"] == {"shape.1.speed": 0.5} and fwd.doc["desk"] == []
    assert backdrops.NO_BACKDROP_NOTE.format(pid="backdrop.alpha", n=1, s="") in \
        fwd.migrate_notes
    assert fwd.migrated == ""


def test_a_patch_with_a_backdrop_lifts_to_a_composite_and_its_port_follows():
    doc = {"schema": "hyperspace.patch/4", "name": "under",
           "nodes": [{"kind": "channel", "channel": "a"}, {"kind": "backdrop"}],
           "wires": [{"from": "channel.a", "to": "backdrop.image"}],
           "values": {"backdrop.alpha": 0.5},
           "ports": [{"id": "in", "type": "image", "to": "backdrop.scene", "was": "scene"},
                     {"id": "out", "type": "image", "from": "backdrop",
                      "was": "output.all.image"}],
           "layout": {"render:backdrop": [0, 0]}}
    out = fragments.forward(doc)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/15"
    assert out["nodes"] == [{"kind": "channel", "channel": "a"}, {"kind": "composite"}]
    assert out["wires"] == [{"from": "channel.a", "to": "composite.1.under"}]
    assert out["values"] == {"composite.1.under_alpha": 0.5}
    assert [p.get("to", p.get("from")) for p in out["ports"]] == ["composite.1.over", "composite.1"]
    assert out["layout"] == {"render:composite.1": [0, 0]}
    assert patches.check(out) == []
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)


def _keyed_thirteen():
    return {"schema": "hyperspace.loadable/13", "name": "keyed",
            "graph": {"frame": "wired", "nodes": [{"kind": "channel", "channel": "a"}],
                      "wires": [{"from": "shape", "to": "scene.geometry"},
                                {"from": "scene", "to": "backdrop.scene"},
                                {"from": "channel.a", "to": "backdrop.image"},
                                {"from": "backdrop", "to": "output.all.image"}],
                      "keys": ["backdrop"]},
            "values": {"backdrop.key.level": 0.73},
            "routes": [{"source": "lfo:1", "target": "backdrop.key.soft", "op": "push",
                        "value": 0.25}]}


def test_a_keyed_backdrops_knobs_and_rows_are_its_composites(tmp_path):
    out = M.forward(_keyed_thirteen(), {}).doc
    assert out["graph"]["keys"] == ["composite.1"]
    assert out["values"] == {"composite.1.key.level": 0.73}
    assert out["routes"][0]["target"] == "composite.1.key.soft"
    # and the app lands them on the composite's knobs
    folder = tmp_path / library.LOADABLE
    folder.mkdir(parents=True)
    (folder / "keyed.json").write_text(json.dumps(out))
    app = headless.make_app(tmp_path)
    assert app.loaded_patch.load("keyed") == []
    assert app.reg["composite.1.key.level"].base == pytest.approx(0.73)
    assert [(b.source, b.target) for b in app.router.table.routes()
            if ".key." in b.target] == [("lfo:1", "composite.1.key.soft")]


def test_a_keyed_backdrop_in_a_patch_spawns_with_its_knobs():
    doc = {"schema": "hyperspace.patch/4", "name": "keyed",
           "nodes": [{"kind": "channel", "channel": "a"}, {"kind": "backdrop"}],
           "wires": [{"from": "channel.a", "to": "backdrop.image"}],
           "keys": ["backdrop"], "values": {"backdrop.key.level": 0.73}}
    out = fragments.forward(doc)
    assert out["keys"] == ["composite.1"] and out["values"] == {"composite.1.key.level": 0.73}
    assert patches.check(out) == []
    landing = patches.spawn(out, patches.Host(names=frozenset({"composite.1"})))
    assert landing.refusal is None
    assert landing.values == {"composite.2.key.level": 0.73}


def test_a_patchs_row_onto_the_hosts_backdrop_is_kept_and_said():
    doc = {"schema": "hyperspace.patch/4", "name": "drives",
           "nodes": [{"kind": "effect", "file": "acid"}], "wires": [],
           "lfos": [{"id": 1}],
           "routes": [{"source": "lfo:1", "target": "backdrop.alpha", "op": "push",
                       "value": 0.5}]}
    notes: list[str] = []
    out = fragments.forward(doc, notes=notes)
    assert out["routes"] == doc["routes"]
    assert notes == [backdrops.HOST_ROW_NOTE.format(key="routes", source="lfo:1",
                                                    pid="backdrop.alpha")]


def _old(back: bool) -> dict:
    values = {"acid.1.on": True, "acid.1.mix": 1.0}
    if back:
        values.update({"backdrop.channel": 1, "backdrop.alpha": 0.5})
    return {"schema": "hyperspace.preset/6", "name": "t", "values": values,
            "graph": {"nodes": [{"kind": "composite"},
                                {"kind": "effect", "file": "acid", "after": "scene"}],
                      "wires": [{"from": "frame", "to": "fx.image"},
                                {"from": "media.b", "to": "composite.1.under"},
                                {"from": "scene", "to": "composite.1.over"},
                                {"from": "composite.1", "to": "output.2.image"}]}}


def test_an_old_effect_after_the_scene_sits_after_the_backdrop_only():
    """An old file's effect placed after the scene: after the scene itself
    when there is no backdrop, though a composite lays the scene over a
    picture; after the backdrop's composite when there is one."""
    pairs = {(w["from"], w["to"]) for w in M.forward(_old(False), {}).doc["graph"]["wires"]}
    assert {("scene", "acid.1.slot.1.image"), ("acid.1.slot.1", "composite.1.over")} <= pairs
    out = M.forward(_old(True), {}).doc
    pairs = {(w["from"], w["to"]) for w in out["graph"]["wires"]}
    assert {("channel.a", "composite.2.under"), ("scene", "composite.2.over"),
            ("composite.2", "acid.1.slot.1.image"), ("scene", "composite.1.over")} <= pairs
    assert out["values"]["composite.2.under_alpha"] == 0.5


def test_a_library_lift_passes_an_old_patchs_odd_row_and_lifts_the_rest(tmp_path):
    """A `patch/4` whose row has a target that is no text (a list) is lifted
    past the backdrop step, never aborting the run; the good patch beside it
    lifts too."""
    folder = tmp_path / "patches"
    folder.mkdir()
    odd = {"schema": "hyperspace.patch/4", "name": "odd", "nodes": [], "wires": [],
           "routes": [{"source": "lfo:1", "target": ["backdrop.alpha"], "op": "push"}]}
    good = {"schema": "hyperspace.patch/4", "name": "good", "nodes": [], "wires": []}
    (folder / "odd.json").write_text(json.dumps(odd))
    (folder / "good.json").write_text(json.dumps(good))
    assert backdrops.fragment(dict(odd), []) == odd
    tools = Path(__file__).resolve().parents[2] / "tools"
    spec = importlib.util.spec_from_file_location("migrate_library_backdrops",
                                                  tools / "migrate_library.py")
    tool = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = tool
    try:
        spec.loader.exec_module(tool)
        todo, _said = tool.group_plan(tmp_path)
    finally:
        del sys.modules[spec.name]
    lifted = {Path(dst).name: json.loads(data) for _, dst, data in todo}
    assert set(lifted) == {"odd.json", "good.json"}
    assert lifted["good.json"]["schema"] == patches.SCHEMA
    assert lifted["odd.json"]["routes"] == odd["routes"]


def test_a_wired_six_with_a_backdrop_puts_an_effect_after_the_scene_after_it():
    """An already-wired `/6` whose backdrop lays the scene over a channel,
    with an effect placed after the scene: the backdrop is a composite
    before the placement is written, and the effect reads that composite and
    feeds what the backdrop fed."""
    doc = {"schema": "hyperspace.preset/6", "name": "t",
           "values": {"acid.1.on": True, "acid.1.mix": 1.0},
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "effect", "file": "acid", "after": "scene"}],
                     "wires": [{"from": "shape", "to": "scene.geometry"},
                               {"from": "channel.a", "to": "backdrop.image"},
                               {"from": "scene", "to": "backdrop.scene"},
                               {"from": "backdrop", "to": "output.all.image"}]}}
    out = M.forward(doc, {}).doc
    pairs = {(w["from"], w["to"]) for w in out["graph"]["wires"]}
    assert {("channel.a", "composite.1.under"), ("scene", "composite.1.over"),
            ("composite.1", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.all.image")} <= pairs
    assert ("composite.1", "output.all.image") not in pairs


def test_the_app_reads_no_backdrop():
    assert "backdrop" not in G.FRAME_KINDS and "backdrop" not in G.NUMBERED_FRAME_KINDS
    assert "backdrop" not in G.RESERVED and "backdrop" not in G.WIRED_TAKES
    assert "backdrop" not in patches.MAY_HOLD
    assert schema.refusal({"schema": "hyperspace.loadable/13"}, where="x.json") == \
        schema.old_words("x.json", "hyperspace.loadable/13", schema.SAVE_SCHEMA)
    with pytest.raises(G.GraphError):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "backdrop"}]})
