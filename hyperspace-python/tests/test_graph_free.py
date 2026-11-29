"""Plan 33 G and R: the free graph's vocabulary, then the run from wires.

New wire ends (`frame`, `fx.image`, `pattern`, `shape.faces`,
`backdrop.image`, `switch`), a wire from a channel into an effect as a
branch instead of a refusal, and `reaches` / `run_of` read off the wires
(data only). Then T3: the renderer builds each pipeline's run from the
loadable patch graph's wires `frame → … → fx.image`, an effect on no wire has no
node. Row 394 (the owner, 2026-10-25): every loadable patch, whatever its schema,
saves as `/6` and that save is a fixed point — what replaced the
byte-identical-to-an-older-build saves (Review Focus 1, R10). The pictures
are test_golden_frames.py's.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path

import pytest

from hyperspace import graph as G
from hyperspace.graphmigrate import wired_wiring

REFUSAL = ("fx.image takes the run from frame; to replace an output's picture wire it "
           "into output.N.image")


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def test_a_channel_into_an_effect_is_a_branch_not_a_refusal():
    spec = G.read_graph(section(("media.a", "acid.2.image")))
    assert not spec.notes
    assert G.Wire("media.a", "acid.2.image") in spec.wires
    assert "acid.2" not in G.reaches(spec)
    assert spec.wiring().placed == ()            # not shortened to `after media.a`


def test_a_branch_to_the_faces_reaches():
    spec = G.read_graph(section(("media.a", "acid.2.image"), ("acid.2", "tripcolour.2.image"),
                                ("tripcolour.2", "shape.faces")))
    assert not spec.notes
    assert G.reaches(spec) >= {"media.a", "acid.2", "tripcolour.2"}


def test_the_run_is_read_from_frame_to_fx():
    spec = G.read_graph(section(("frame", "acid.image"), ("acid", "wobble.image"),
                                ("wobble", "fx.image")))
    assert not spec.notes
    assert G.run_of(spec) == ("acid", "wobble")
    assert G.reaches(spec) >= {"frame", "acid", "wobble"}


def test_the_faces_run_and_a_switch_ends_a_run():
    spec = G.read_graph(section(("pattern", "acid.image"), ("acid", "shape.faces")))
    assert G.run_of(spec, "pattern", "shape.faces") == ("acid",)
    assert G.run_of(spec) == ()
    sw = G.read_graph(section(("frame", "switch.in1"), ("switch", "acid.image"),
                              ("acid", "fx.image"), nodes=[{"kind": "switch"}]))
    assert G.run_of(sw) == ()


def test_fx_image_refuses_a_branch_not_from_frame():
    spec = G.read_graph(section(("media.a", "acid.2.image"), ("acid.2", "fx.image")))
    assert any(n.endswith(REFUSAL) for n in spec.notes), spec.notes
    ctx = G._WireCtx(wires=(G.Wire("media.a", "acid.2.image"),))
    assert G.wire_error(G.Wire("acid.2", "fx.image"), ctx) == REFUSAL
    ok = G._WireCtx(wires=(G.Wire("frame", "acid.2.image"),))
    assert G.wire_error(G.Wire("acid.2", "fx.image"), ok) is None
    assert G.wire_error(G.Wire("frame", "fx.image"), ok) is None


def test_a_loop_through_aux_is_refused():
    spec = G.read_graph(section(("acid.2", "tripcolour.2.image"),
                                ("tripcolour.2", "acid.2.aux")))
    assert any("makes a loop" in n and "acid.2" in n for n in spec.notes), spec.notes
    loops = G.wire_loops([G.Wire("acid.2", "tripcolour.2.image"),
                          G.Wire("tripcolour.2", "acid.2.aux")])
    assert len(loops) == 2


def test_reserved_names_are_no_effect():
    for name in ("frame", "fx", "pattern", "shape", "backdrop", "switch", "switch.2"):
        assert G.wire_node_kind(name) == name.partition(".")[0]
    with pytest.raises(ValueError):
        G.EffectAt("frame", 1, after="scene")
    assert G.wire_node_kind("acid") == "effect"
    assert G.wire_node_kind("frames") == "effect"


def test_a_switch_takes_eight_pictures():
    nodes = [{"kind": "switch"}]
    spec = G.read_graph(section(("media.a", "switch.in1"), ("media.h", "switch.in8"),
                                ("switch", "pattern.media"), nodes=nodes))
    assert not spec.notes
    assert G.reaches(spec) >= {"media.a", "media.h", "switch"}
    ctx = G._WireCtx(switches=frozenset({"switch"}))
    why = G.wire_error(G.Wire("media.a", "switch.in9"), ctx)
    assert why == "switch has no port 'in9' (it takes in1, …, in8)"
    spec = G.read_graph(section(("media.a", "switch.in9"), nodes=nodes))
    assert any("switch has no port 'in9'" in n for n in spec.notes)


def test_a_switch_is_a_node_kind_that_may_stand_alone():
    spec = G.read_graph({"nodes": [{"kind": "switch"}, {"kind": "switch", "instance": 2}]})
    assert [s.name for s in spec.switches] == ["switch", "switch.2"]
    assert spec.to_json() == {"nodes": [{"kind": "switch"}, {"kind": "switch", "instance": 2}]}
    assert G.reaches(spec) == frozenset()
    with pytest.raises(G.GraphError):
        G.read_graph({"nodes": [{"kind": "switch"}, {"kind": "switch"}]})
    assert G.SINKS == ("output", "fx", "shape", "pattern", "backdrop", "history")


# ---------------------------------------------------------------- R: the run from wires (T3)

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"loadable": ROOT / "tests" / "fixtures" / "presets",
           "merge-31-32": ROOT / "tests" / "fixtures" / "merge-31-32",
           # R15 (final review): a /4 whose GRAPH layout is in the canvas's
           # old ids (render:media.a, render:hands …), as the owner's are
           "old-layout": ROOT / "tests" / "fixtures" / "old-canvas-layout"}
# R14 → R19: a route on each channel choice (a /4 and a /2): they load
# with a switch (T5) and save as /6 with it (row 394)
DRIVEN = ROOT / "tests" / "fixtures" / "plan33-driven"


def test_the_wiring_holds_the_run_and_leaves_its_wires_out():
    """A section that says a run: `Wiring.run` is it, in wire order, and
    its wires are no edge (a middle effect is not shortened to D1's
    `after`); the faces' run is edges (T4) and a channel straight into the
    backdrop is the wiring's backdrop; an effect that reaches nothing has no
    wire built. A section with no run's head says none (None: the stack,
    until T7)."""
    spec = G.read_graph(section(("frame", "a.image"), ("a", "b.image"), ("b", "c.image"),
                                ("c", "fx.image"), ("media.b", "backdrop.image"),
                                ("pattern", "kaleido.image"), ("kaleido", "shape.faces"),
                                ("media.a", "acid.2.image"), ("history", "palette.image"),
                                ("palette", "output.2.image"),
                                nodes=[{"kind": "effect", "file": "acid", "instance": 2}]))
    assert not spec.notes
    w = spec.wiring()
    assert w.run == ("a", "b", "c") and w.placed == () and w.backdrop == "b"
    assert w.wires == (G.Wire("pattern", "kaleido.image"), G.Wire("kaleido", "shape.faces"),
                       G.Wire("history", "palette.image"), G.Wire("palette", "output.2.image"))
    assert G.read_graph(section(("frame", "fx.image"))).wiring().run == ()
    assert G.read_graph(section(("hands", "output.2.hands"))).wiring().run is None
    assert G.Wiring().run is None


# the bytes plan 33/34 saved for six `/5` sources (recorded by 0cbbc15) —
# old files now, read like any other (row 394)


def _six(raw: bytes, name: str) -> dict:
    """A save's document, checked for the newest schema in today's words."""
    doc = json.loads(raw)
    assert doc["schema"] == "hyperspace.loadable/13", name
    graph = doc.get("graph")
    assert isinstance(graph, dict) and graph.get(G.FRAME_KEY) == G.WIRED_FRAME, name
    from hyperspace import graphmigrate as M

    assert not [k for k in doc["values"] if M.retired(k)], name
    lay = doc.get("layout") or {}
    assert lay == M.renamed_layout(lay), name            # today's canvas ids
    return doc


def test_the_driven_channel_sources_keep_their_switches_through_six(tmp_path):
    """R19 (row 350): a route on `view.media` / `backdrop.channel` loads as a
    switch; saved, the `/6` carries the switch node, its routes on the
    select and the select at the old pick (`DRIVEN`'s two)."""
    for k, path in enumerate(sorted(DRIVEN.glob("*.json"))):
        doc = _six(saved_bytes(tmp_path / str(k), "driven", path), path.name)
        assert [n for n in doc["graph"]["nodes"] if n["kind"] == "switch"], path.name
        assert all(r["target"].endswith(".select") for r in doc["routes"]), path.name


def saved_bytes(home: Path, kind: str, path: Path) -> bytes:
    """`path` loaded into a scratch library at `home` (copied in as a
    loadable patch of its own, whatever `kind`) and saved untouched under the name
    it loaded as: the bytes on disk (`headless.resave`, the road
    tools/migrate_library.py takes)."""
    from hyperspace import headless

    raw, _, _ = headless.resave(path, home)
    return raw


def main_run(spec) -> tuple[str, ...]:
    """The main run of a wired frame (plan 35 T3: every load's): the
    effects from the look-back into All outputs."""
    return G.run_back(spec, "output.all.image")


MISSING_RUN = (("frame", "foo.image"), ("foo", "acid.image"), ("acid", "fx.image"))


def test_a_run_reads_through_an_effect_file_this_machine_lacks():
    """R27: `frame → foo → acid → fx.image` with no `foo` on this machine
    is no refused run: the section's run keeps foo (no note), and the
    renderer draws `frame → acid → fx.image`, foo dormant and named."""
    from test_graphview import views

    from hyperspace.outputs import Switches
    spec = G.read_graph(section(*MISSING_RUN), effects={"acid", "wobble"})
    assert spec.notes == ()
    assert G.run_of(spec) == ("foo", "acid")
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("acid", "wobble"))
    assert g.run == ("acid",)
    assert [e.effect for e in G._effects_of(g.outputs[0].inputs["image"].inputs["image"])
            ] == ["acid"]
    assert "no foo effect in this build" in g.dormant["foo"]
    # a wire on a missing effect that is no run's stays refused
    branch = G.read_graph(section(("frame", "fx.image"), ("media.a", "foo.image"),
                                  ("foo", "output.2.image")), effects={"acid"})
    assert len(branch.notes) == 2 and all("no foo effect" in n for n in branch.notes)


def test_the_missing_effects_wires_survive_a_save(tmp_path):
    """R27: a loadable patch whose run names `foo`, loaded on a machine without
    it, loads with no note and saves its wires unchanged, so the Mac that
    has foo still has its run (row 394: in the `/6` frame)."""
    from test_plan31_wiring import make_app

    app = make_app(tmp_path)
    doc = {"schema": "hyperspace.preset/5", "name": "t", "graph": section(*MISSING_RUN),
           "values": {"fx.acid.on": True}}
    assert app.loaded_patch.load_doc(doc) == [] and app.loaded_patch.notes == []
    assert main_run(app.loaded_patch.graph.spec) == ("foo", "acid")
    out = app.loaded_patch.document("t")
    assert out["schema"] == "hyperspace.loadable/13"
    assert main_run(G.read_graph(out["graph"])) == ("foo", "acid")


def _loaded(ctx, tmp_path, slug: str | None = None, doc: dict | None = None):
    """The app's loadable patches over a scratch library, a renderer attached as
    app.py attaches it, and `slug` (or `doc`) loaded."""
    from test_plan31_wiring import make_app

    from hyperspace.render import Renderer

    app = make_app(tmp_path)
    r = Renderer(ctx, fx=app.reg.fx_state)
    app.loaded_patch.graph.attach(r)
    if slug is not None:
        app.lib.load("loadable", slug)
    if doc is not None:
        assert app.loaded_patch.load_doc(doc) == []
    return app, r


def _effect_nodes(g) -> list:
    return [n for n in g.nodes.values() if isinstance(n, G.Effect)]


moderngl = pytest.importorskip("moderngl")


def test_the_run_order_is_the_wire_order(ctx, tmp_path):
    """`frame → wobble → acid → fx.image`: wobble runs before acid however
    their orders sort them."""
    from test_outputs import run, views

    from hyperspace.outputs import Switches

    doc = {"schema": "hyperspace.preset/2", "name": "t",
           "graph": section(("frame", "wobble.image"), ("wobble", "acid.image"),
                            ("acid", "fx.image")),
           "values": {"fx.acid.on": True, "fx.acid.order": 1, "fx.wobble.on": True,
                      "fx.wobble.order": 90}}
    _, r = _loaded(ctx, tmp_path, doc=doc)
    run(ctx, r, views(ctx, Switches()), frames=1)
    g = r._graph
    assert list(g.run) == ["wobble", "acid"]
    end = g.outputs[0].inputs["image"]
    assert [e.effect for e in G._effects_of(end.inputs["image"])] == ["wobble", "acid"]
    order = [n.name for n in g.order]
    assert order.index("wobble") < order.index("acid")
    assert r.stats["effects"] == ["wobble", "acid"]


def test_an_unreached_effect_is_never_run(ctx, tmp_path):
    """`media.a → acid.2.image` alone: acid.2 reaches nothing, so it has no
    node and never runs, on or not (row 349) — and no channel is read for it."""
    from test_outputs import run, views

    from hyperspace.outputs import Switches

    doc = {"schema": "hyperspace.preset/2", "name": "t",
           "graph": section(("media.a", "acid.2.image"),
                            nodes=[{"kind": "effect", "file": "acid", "instance": 2}]),
           "values": {"fx.acid.2.on": True, "fx.acid.on": True}}
    app, r = _loaded(ctx, tmp_path, doc=doc)
    assert app.reg["fx.acid.2.on"].value
    run(ctx, r, views(ctx, Switches()), frames=2)
    g = r._graph
    assert "acid.2" not in {n.effect for n in _effect_nodes(g)}
    assert "acid.2" not in r.stats["effects"] and "acid" in r.stats["effects"]
    assert not [n for n in g.nodes if n.startswith("media.")]


def test_a_wired_effect_whose_file_goes_reads_through_and_returns(ctx, tmp_path):
    """Review Focus 3: `acid.glsl` removed from the effects folder while
    acid is wired in the run — the folder watch picks it up, the graph is
    built again with no acid node (the run reads through it: the picture is
    the run without acid), a dormant note names it, nothing raises and the
    wires stay; put back, the node is back."""
    import numpy as np
    from test_outputs import run, views

    from hyperspace.fx import FX_DIR, FxState
    from hyperspace.outputs import Switches
    from hyperspace.render import Renderer

    folder = tmp_path / "fx"
    shutil.copytree(FX_DIR, folder)
    st = FxState(folder)
    for n in ("acid", "warp"):
        st.values[n]["on"] = True
    r = Renderer(ctx, fx=st)
    spec = G.read_graph(section(("frame", "warp.image"), ("warp", "acid.image"),
                                ("acid", "fx.image")))
    r.wiring = wired_wiring(spec.wiring())
    vs = views(ctx, Switches())
    with_acid = run(ctx, r, vs, frames=2)[0]
    end = r._graph.outputs[0].inputs["image"]          # (plan 35 T4: where `fx` was)
    assert [e.effect for e in G._effects_of(end.inputs["image"])] == ["warp", "acid"]
    gone = folder / "acid.glsl"
    kept = gone.read_bytes()
    gone.unlink()
    assert "acid" in st.poll() and "acid" not in st.specs
    got = run(ctx, r, vs, frames=2)[0]
    g = r._graph
    assert [e.effect for e in G._effects_of(g.outputs[0].inputs["image"].inputs["image"])
            ] == ["warp"]
    assert g.dormant["acid"].endswith("no acid effect in this build")
    assert spec.wiring().run == ("warp", "acid") and G.Wire("acid", "fx.image") in spec.wires
    assert not np.array_equal(got, with_acid)
    # the run without acid, from a state of its own stepped the same frames
    # (the clocks: two frames, then two more from the same start)
    bare = FxState(folder)
    bare.values["warp"]["on"] = True
    plain = Renderer(ctx, fx=bare)
    plain.wiring = wired_wiring(G.read_graph(section(("frame", "warp.image"),
                                        ("warp", "fx.image"))).wiring())
    pvs = views(ctx, Switches())
    run(ctx, plain, pvs, frames=2)
    assert np.array_equal(got, run(ctx, plain, pvs, frames=2)[0])
    gone.write_bytes(kept)
    os.utime(gone, (1, 1))                             # a stamp the watch has not seen
    assert "acid" in st.poll() and "acid" in st.specs
    st.values["acid"]["on"] = True
    run(ctx, r, vs, frames=1)
    end = r._graph.outputs[0].inputs["image"]          # (plan 35 T4: where `fx` was)
    assert [e.effect for e in G._effects_of(end.inputs["image"])] == ["warp", "acid"]
    assert "acid" not in r._graph.dormant


# ---------------------------------------------------------------- no shortcut in a free section
# The owner, 2026-10-24: a glimmer wired only `zoomblur → glimmer.image`
# drew on the output (split_wires shortened the wire to D1's `after
# zoomblur`) while GRAPH drew it faint and the FX page said "reaches
# nothing". In a section with a `frame` run a wire is a wire: nothing comes
# out of glimmer, so it reaches nothing and is not drawn — all three agree.


def test_an_explicit_after_still_places_in_a_free_section():
    spec = G.read_graph(section(("frame", "fx.image"),
                                nodes=[{"kind": "effect", "file": "palette", "after": "hands"},
                                       {"kind": "effect", "file": "acid", "instance": 2,
                                        "after": "scene"}]))
    assert not spec.notes
    placed = {e.name: e.where for e in spec.wiring().placed}
    assert placed == {"palette": ("after", "hands"), "acid.2": ("after", "scene")}
    from test_graphview import views

    from hyperspace.outputs import Switches
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()), effects=("palette", "acid", "acid.2"))
    assert {"palette", "acid.2"} <= {n.effect for n in _effect_nodes(g)}
