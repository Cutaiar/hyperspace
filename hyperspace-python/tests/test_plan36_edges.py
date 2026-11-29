"""Plan 36 T2 (W2): every hidden edge is a port and a drawn, saved,
deletable cable.

| was read by name                 | now a wire                                  | unwired      |
|----------------------------------|---------------------------------------------|--------------|
| the shape read `pattern`         | `pattern → shape.faces`                     | plain faces  |
| the cover built from the scene   | `scene.cover → cut.mask` (a mask)           | no cover     |
| a layer / guide read `hands`     | `hands → hands.layer.hands` / `.guide.hands`| empty        |
| clouds injected into the scene   | `cloud → scene.geometry` (plan 93: the patch's own)     | no cloud     |
| `depth` auto-wired, one `blend`  | `scene.depth → composite.depth` / an output's, `laid` the layer's | no depth |

Per row: unwired behaves as the table says; wired reproduces what the
builder read by name; the migration (`graphmigrate.drawn_edges`) adds the
wire to a `/4`–`/6` frame; the canvas draws it. The goldens are the proof
that the migrated frames draw what they drew (tests/test_golden_frames.py).

Plan 90 H2: the look-back is retired — the cover (`scene(cover)`) goes into
any mask port (a cut's, here); the migration's rows still read an old
frame's `lookback.cover`."""

from __future__ import annotations

from hyperspace import graph as G
from hyperspace import graphmigrate as M

SIZE = (240, 150)
# (plan 90 H2: the scene shown straight — the look-back that stood between
# is retired)
FRAME = [("shape", "scene.geometry"), ("scene", "output.all.image"),
         ("hands.layer", "output.all.hands"), ("hands.layer", "output.all.guide")]
# a frame in the words before T4 (a `/6` file's: the look-back laid over
# `lookback.image`, recording `lookback.capture`) — a migration's input
OLD_FRAME = [("shape", "scene.geometry"), ("scene", "lookback.image"),
             ("lookback", "output.all.image"), *FRAME[2:], ("scene", "lookback.capture")]
# a cut on the scene into output 1: a mask port for the cover
CUT = [("scene", "cut.image"), ("cut", "output.1.image")]
TRACERS = {"dream.on": True, "dream.mix": 0.0}      # an old file's look-back on, no dream


def wired(*pairs, nodes=()):
    return {"frame": "wired", "nodes": list(nodes),
            "wires": [{"from": a, "to": b} for a, b in pairs]}


def spec_of(*pairs, nodes=()):
    spec = G.read_graph(wired(*pairs, nodes=nodes))
    assert spec.notes == (), spec.notes
    return spec


def cable(view, src: str, dst: str):
    got = [c for c in view.cables if c.kind == "render" and c.src_port == f"rout:{src}"
           and c.dst_port == "rin:{}/{}".format(*dst.rsplit(".", 1))]
    assert len(got) == 1, (src, dst, [(c.src_port, c.dst_port) for c in view.cables
                                      if c.kind == "render"])
    return got[0]


def migrated(section: dict | None = None, values: dict | None = None) -> dict:
    doc = {"values": dict(values or {}), **({"graph": section} if section is not None else {})}
    out, notes = M.seven(doc, {})
    assert not notes, notes
    return out["graph"]


def pairs_of(section: dict) -> list[tuple[str, str]]:
    return [(w["from"], w["to"]) for w in section["wires"]]


def test_the_edge_tables_are_gone():
    """Nothing reads an edge no wire says: the tables and their loop words
    are deleted, and loops are found over the drawn wires alone."""
    for name in ("HIDDEN_EDGES", "IMPLICIT_EDGES", "FRAME_EDGES", "LOOP_FRAME", "sink_loops"):
        assert not hasattr(G, name), name


# ---------------------------------------------------------------- the faces' pattern


def test_the_migration_wires_the_faces_pattern():
    assert ("pattern", "shape.faces") in pairs_of(migrated())
    # a /6 wired frame from before T2 gains it on load …
    assert ("pattern", "shape.faces") in pairs_of(migrated(wired(*FRAME)))
    # … but never over a wire of its own into the faces
    got = pairs_of(migrated(wired(*FRAME, ("channel.b", "shape.faces"))))
    assert [p for p in got if p[1] == "shape.faces"] == [("channel.b", "shape.faces")]
    # (twice is once)
    sec = migrated(wired(*FRAME))
    assert M.drawn_edges(sec) is sec


# ---------------------------------------------------------------- the scene's cover


def test_the_migration_wires_the_cover_where_both_are_reached():
    assert ("scene.cover", "lookback.cover") in pairs_of(migrated(values=TRACERS))
    # no look-back reached: no cover
    got = pairs_of(migrated(wired(("shape", "scene.geometry"), ("scene", "output.all.image"))))
    assert ("scene.cover", "lookback.cover") not in got


# ---------------------------------------------------------------- the hands' layer and guide


def test_the_migration_wires_each_layer_and_guide_its_hands():
    got = pairs_of(migrated({"nodes": [{"kind": "hands", "into": "scene"}]}))
    assert ("hands", "hands.guide.hands") in got
    assert ("hands", "hands.layer.hands") not in got          # (no such layer here)
    got = pairs_of(migrated(wired(*OLD_FRAME, ("hands.2.layer", "output.2.hands"),
                                  nodes=[{"kind": "hands", "instance": 2}])))
    assert {("hands.2", "hands.2.layer.hands"), ("hands", "hands.layer.hands")} <= set(got)
    # a layer whose hands node the section lacks is left to the read's words
    got = pairs_of(migrated(wired(*OLD_FRAME, nodes=[{"kind": "layer", "instance": 3}])))
    assert ("hands.3", "hands.3.layer.hands") not in got


# ---------------------------------------------------------------- the clouds (plan 93: the patch's own)

CLOUDS = [{"kind": "cloud", "device": "scan"}, {"kind": "cloud", "instance": 2, "device": "desk"}]


# ---------------------------------------------------------------- depth and blend


def test_the_migration_wires_the_depth_for_laid_depth():
    got = pairs_of(migrated({"nodes": [{"kind": "hands", "laid": "depth"},
                                       {"kind": "history", "holds": "scene+hands"}]}))
    assert ("scene.depth", "composite.depth") in got
    assert ("scene.depth", "output.all.depth") in got
    assert not [p for p in pairs_of(migrated()) if p[0] == "scene.depth"]
    # a window's own hands wire takes its own depth wire
    got = pairs_of(migrated({"nodes": [{"kind": "hands", "laid": "depth"}],
                             "wires": [{"from": "hands", "to": "output.2.hands"}]}))
    assert {("hands.layer", "output.2.hands"), ("scene.depth", "output.2.depth")} <= set(got)


def test_through_on_a_depth_laid_frame_wires_its_composites_depth():
    spec = G.read_graph(migrated({"nodes": [{"kind": "hands", "laid": "depth"}],
                                  "wires": [{"from": "frame", "to": "acid.image"},
                                            {"from": "acid", "to": "fx.image"}]}))
    got = M.through_wires(spec, 1)
    comp = next(e for e in got if e.get("kind") == "composite")
    assert comp["blend"] == "depth"
    name = "composite" if comp.get("instance", 1) == 1 else f"composite.{comp['instance']}"
    assert {"from": "scene.depth", "to": f"{name}.depth"} in got


# ---------------------------------------------------------------- the old loops

def test_an_old_sections_loop_through_its_frame_is_left_out_by_the_migration():
    doc, notes = M.migrate({"values": {}, "graph": {"wires": [
        {"from": "scene", "to": "pattern.media"}]}}, {})
    assert notes == ["wire scene → pattern.media — " + G.LOOP_FACES.format(
        path="pattern → shape → scene → pattern")]
    assert ("pattern", "shape.faces") in pairs_of(doc["graph"])


