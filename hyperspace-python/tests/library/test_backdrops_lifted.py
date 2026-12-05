"""The tool lifts each backdrop to the composite it was: `scene` into `over`,
`image` into `under`, its alpha the composite's under alpha, its canvas
node and rows following; the app refuses the files that still hold one."""

from __future__ import annotations

import pytest

from hyperspace import graph as G
from hyperspace import patches, schema
from tools.migration import backdrops, fragments
from tools.migration import graphmigrate as M


def _thirteen(**rest):
    section = {"frame": "wired",
               "nodes": [{"kind": "composite"}, {"kind": "backdrop", "instance": 2}],
               "wires": [{"from": "shape", "to": "scene.geometry"},
                         {"from": "scene", "to": "backdrop.scene"},
                         {"from": "channel.a", "to": "backdrop.image"},
                         {"from": "backdrop", "to": "composite.under"},
                         {"from": "scene", "to": "backdrop.2.scene"},
                         {"from": "channel.b", "to": "backdrop.2.image", "depth": 1.0},
                         {"from": "backdrop.2", "to": "composite.over"},
                         {"from": "composite", "to": "output.all.image"}],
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
    assert out["schema"] == M.SAVE_SCHEMA == schema.SAVE_SCHEMA == "hyperspace.loadable/14"
    assert fwd.migrated == M.BACKDROPS_MIGRATED_NOTE.format(old="hyperspace.loadable/13",
                                                            new=M.SAVE_SCHEMA)
    sec = out["graph"]
    assert sec["nodes"] == [{"kind": "composite"}, {"kind": "composite", "instance": 3},
                            {"kind": "composite", "instance": 2}]
    assert {(w["from"], w["to"]) for w in sec["wires"]} >= {
        ("scene", "composite.2.over"), ("channel.a", "composite.2.under"),
        ("composite.2", "composite.under"), ("scene", "composite.3.over"),
        ("channel.b", "composite.3.under"), ("composite.3", "composite.over")}
    assert {"from": "channel.b", "to": "composite.3.under", "depth": 1.0} in sec["wires"]
    assert sec["keys"] == ["channel.a", "composite.3"]
    assert out["values"] == {"composite.2.under_alpha": 0.75, "composite.3.under_alpha": 0.25}
    assert out["routes"][0]["target"] == "composite.3.under_alpha"
    assert out["layout"] == {"render:composite.2": [1, 2], "render:composite.3": [3, 4]}
    assert out["groups"][0]["nodes"] == ["render:composite.2"]
    spec = G.read_graph(sec)
    assert spec.notes == () and [c.name for c in spec.composites()] == [
        "composite", "composite.2", "composite.3"]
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
    assert fwd.doc["values"] == {"view.speed": 0.5} and fwd.doc["desk"] == []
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
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/5"
    assert out["nodes"] == [{"kind": "channel", "channel": "a"}, {"kind": "composite"}]
    assert out["wires"] == [{"from": "channel.a", "to": "composite.under"}]
    assert out["values"] == {"composite.under_alpha": 0.5}
    assert [p.get("to", p.get("from")) for p in out["ports"]] == ["composite.over", "composite"]
    assert out["layout"] == {"render:composite": [0, 0]}
    assert patches.check(out) == []
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)


def test_the_app_reads_no_backdrop():
    assert "backdrop" not in G.FRAME_KINDS and "backdrop" not in G.NUMBERED_FRAME_KINDS
    assert "backdrop" not in G.RESERVED and "backdrop" not in G.WIRED_TAKES
    assert "backdrop" not in patches.MAY_HOLD
    assert schema.refusal({"schema": "hyperspace.loadable/13"}, where="x.json") == \
        schema.old_words("x.json", "hyperspace.loadable/13", schema.SAVE_SCHEMA)
    with pytest.raises(G.GraphError):
        G.read_graph({"frame": "wired", "nodes": [{"kind": "backdrop"}]})
