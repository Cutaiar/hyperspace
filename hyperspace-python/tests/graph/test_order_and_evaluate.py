"""Graph.order puts every node after what it reads; evaluate runs each node once a frame."""

from __future__ import annotations

import frame_runs
import pytest
from built import patch
from support.outputs import run, views
from wiredframe import Shows, graph

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches

from ._2 import _effects, _loaded, _names, _run_of

S = Switches
RUN = ("warp.1", "acid.1", "acid.2", "palette.1")


def test_order_puts_dependencies_first_and_ties_in_insertion_order():
    """A node added before its consumer but after an unrelated one keeps
    its place; a node whose dependency was added later still runs after
    it."""
    g = G.Graph()
    shape = g.add(G.Shape("shape"))
    scene = g.add(G.Scene("scene", geometry=shape))
    guide = g.add(G.HandsGuide("hands.1.guide"))
    cover = g.add(G.Cover("scene(cover)", scene=scene))
    cut = g.add(G.CutNode("cut.1", image=scene, mask=cover))
    end = g.add(G.Shown("shown(cut.1)", after=(guide,), image=cut))
    g.add(G.Output("output.1", 0, after=(end,), image=end))
    assert _names(g) == ["shape", "scene", "hands.1.guide", "scene(cover)", "cut.1",
                         "shown(cut.1)", "output.1"]
    assert g.timed == ["scene", "hands.1.guide", "scene(cover)", "cut.1", "shown(cut.1)",
                       "output.1"]


def test_a_bad_port_a_missing_input_or_a_second_node_of_one_name_raises():
    """A port takes nodes of its type only; an unknown port, a dependency
    outside the graph and a second node of one name are refused."""
    g = G.Graph()
    shape = g.add(G.Shape("shape"))
    scene = g.add(G.Scene("scene", geometry=shape))
    cover = g.add(G.Cover("cover", scene=scene))
    assert (scene.OUTPUT, cover.OUTPUT, shape.OUTPUT) == (G.IMAGE, G.MASK, G.GEOMETRY)
    # (a cut takes the same two types)
    with pytest.raises(TypeError, match="takes image, 'cover' makes mask"):
        G.CutNode("cut.1", image=cover, mask=cover)
    with pytest.raises(TypeError, match="takes mask"):
        G.CutNode("cut.1", image=scene, mask=scene)
    with pytest.raises(ValueError, match="no port \\['picture'\\]"):
        G.Composite("c", picture=scene)
    with pytest.raises(ValueError, match="two nodes named 'scene'"):
        g.add(G.Scene("scene", geometry=shape))
    loose = G.Scene("loose", geometry=G.Shape("other"))
    with pytest.raises(ValueError, match="'loose' depends on 'other', not in the graph"):
        g.add(loose)
    # an input left None is allowed (the ground under a composite)
    c = G.Composite("c", under=None, over=scene)
    assert c.inputs == {"under": None, "over": scene, "depth": None} and c.deps() == [scene]
    with pytest.raises(ValueError, match="blend 'multiply'"):
        G.Composite("c", blend="multiply", over=scene)
    # a scene takes any number of geometries, one port each
    two = G.Scene("two", geometries=[G.Hands("h"), G.Shape("s")])
    assert list(two.inputs) == ["geometry", "geometry.2"]
    # a geometry's time is its scene's call (the consumer edge): the
    # node itself is never told it is in a scene
    assert not two.inputs["geometry"].TIMED and two.inputs["geometry"].SOLID
    assert G.Shown("shown", image=scene, after=(cover,)).deps() == [scene, cover]
    assert _names(g) == ["shape", "scene", "cover"]


def test_the_built_run_is_in_wire_order(ctx, tmp_path):
    """All outputs' picture reads the last of a run of effect nodes under
    the hands laid over it, one per instance in the run's wire order
    (`scene → … → composite.8.under`), the first reading the scene; each
    output whose own picture lays the hands before the effects has a slot
    of each (`Slot`, named `warp.1.slot.2`, then `warp.1.slot.3` for the
    next output …) over its composite; none given, the end reads the scene
    under the hands. With every window on its own slots, the run is built
    (All outputs' picture) but no end shows it."""
    spec_doc = frame_runs.over(frame_runs.section(*RUN),
                               nodes=[{"kind": "effect", "file": "acid", "instance": 2}])
    assert G.run_back(G.read_graph(spec_doc), "output.all.image",
                      frame_runs.wiring_of(G.read_graph(spec_doc)).overlays) == tuple(
        G.picture_of(e) for e in RUN)
    shows = [Shows(through=True), Shows(picture=False, through=True)]
    g = graph(shows, spec_doc, effects=tuple(sorted(RUN)))

    assert g.run == RUN
    # (a wiring that says no run has the empty one)
    assert graph(shows, effects=RUN).run == ()
    all_end = f"shown({frame_runs.GUIDE_OVER})"
    assert all_end not in g.nodes and g.nodes["palette.1.slot.1"].inputs["image"] is \
        g.nodes["acid.2.slot.1"]
    assert g.nodes[frame_runs.HANDS_OVER].inputs["under"] is g.nodes["palette.1.slot.1"]
    for end, src, last, k in (("shown(composite.2)", "composite.1", "composite.2", 2),
                              ("shown(composite.4)", "composite.3", "composite.4", 3)):
        names = [f"{e}.slot.{k}" for e in RUN]
        chain = _effects(g, end)
        assert _run_of(g, end) == list(RUN)
        assert [e.name for e in chain] == names
        assert all(isinstance(e, G.Effect) and e.KIND == "effect" for e in chain)
        assert chain[0].inputs == {"image": g.nodes[src], "aux": None}
        assert g.nodes[src].inputs["over"] is g.nodes[frame_runs.HANDS_SCENE]
        assert g.nodes[end].inputs["image"] is g.nodes[last]
        assert g.nodes[last].inputs["under"] is chain[-1]
        assert g.nodes[last].inputs["over"] is g.nodes["hands.1.guide"]
        order = [n.name for n in g.order]
        assert [order.index(n) for n in names] == sorted(order.index(n) for n in names)
        assert order.index(names[-1]) < order.index(end)
    assert all(isinstance(g.nodes[f"{e}.slot.{k}"], G.Effect) for e in RUN for k in (2, 3))
    # none given: no effect node
    bare = G.build_graph([OutputDraw(S(), (10, 10))], frame_runs.run())
    assert bare.nodes[all_end].inputs["image"] is bare.nodes[frame_runs.GUIDE_OVER]
    assert bare.nodes[frame_runs.HANDS_OVER].inputs["under"] is bare.nodes["scene"]
    assert not _effects(bare, all_end)

    # a run written in the file's own wires runs in wire order however the
    # effects' @order sorts them: `scene → wobble → acid`
    doc = patch("t", graph=frame_runs.as_saved(frame_runs.section("wobble.1", "acid.1")),
                values={"acid.1.on": True, "wobble.1.on": True})
    doc["groups"] = frame_runs.groups()
    _, r = _loaded(ctx, tmp_path, doc=doc)
    run(ctx, r, views(ctx, Switches()), frames=1)
    g = r._graph
    assert list(g.run) == ["wobble.1", "acid.1"]
    end = g.outputs[0].inputs["image"]
    assert [e.effect for e in G._run_of(end.inputs["image"], g.wiring.overlays)] == ["wobble.1", "acid.1"]
    order = [n.name for n in g.order]
    assert order.index("wobble.1.slot.1") < order.index("acid.1.slot.1")
    assert r.stats["effects"] == ["wobble.1.slot.1", "acid.1.slot.1"]
