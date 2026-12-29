"""The model as values (`graphmodel`): its type words are the render graph's,
and a client's copy of a view names the same nodes, pins and cables, its
`ref`s values and its readings the engine view's."""

from __future__ import annotations

from hyperspace import graph as rgraph
from hyperspace import graphmodel, graphview
from hyperspace.routing import Binding


def test_the_models_type_words_are_the_render_graphs():
    assert (graphmodel.IMAGE, graphmodel.MASK, graphmodel.GEOMETRY, graphmodel.FIELD,
            graphmodel.STACK, graphmodel.CAMERA) == (
        rgraph.IMAGE, rgraph.MASK, rgraph.GEOMETRY, rgraph.FIELD, rgraph.STACK, rgraph.CAMERA)
    assert graphview.VNode is graphmodel.VNode and graphview.wiring is graphmodel.wiring


def test_a_copy_names_the_same_graph_and_follows_its_readings():
    row = Binding("lfo:1", "t.x", "position", 0.5)
    wire = rgraph.Wire("acid.1", "output.all.image")
    a = graphmodel.VNode("render:acid.1", "render", "acid 1")
    b = graphmodel.VNode("lfo.1", "lfo", "LFO 1", [graphmodel.VPort("out:lfo:0", "out", graphmodel.OUT)])
    cables = [graphmodel.VCable("route:lfo:1>t.x", "out:lfo:0", "mod:t.x", ref=row),
              graphmodel.VCable("render:acid.1>output.all.image", "rout:acid.1", "rin:output.all/image",
                                graphmodel.IMAGE, ref=wire, kind="render")]
    view = graphmodel.View(nodes=[a, b], cables=cables, pins={"out:lfo:0": ("lfo.1", "out:lfo:0")})
    held = graphview.values(view, epoch=3)
    assert [n.id for n in held.nodes] == [n.id for n in view.nodes] and held.epoch == 3
    assert held.pins == view.pins and held.node("lfo.1").ports[0] is b.ports[0]
    route, render = held.cables
    assert route.ref == graphmodel.RowRef("lfo:1", "t.x", "position", 0.5, meta=False)
    assert render.ref == graphmodel.WireRef("acid.1", "output.all.image")
    assert (render.ref.node, render.ref.port) == ("output.all", "image")
    view.cables[0].live, view.cables[0].dormant, view.nodes[1].up = 0.4, True, False
    graphview.refresh_values(held, view)
    assert (route.live, route.dormant, held.nodes[1].up) == (0.4, True, False)
    assert route.ref.key == graphmodel.row_key(row)
    words = graphview.node_ref(row)
    assert graphmodel.is_a(words, "Binding") and not graphmodel.is_a(words, "Sub")
