"""The Canvas node on GRAPH: the meta controller's own, a cable from output 1
by default, a picture wired into it in that cable's place; its on and alpha
are meta params no file holds."""

from __future__ import annotations

from support.graph_wires import _edit_rig
from support.graphview import views

from hyperspace import graph as G
from hyperspace import graphview, outputs, params, ui_graph
from hyperspace.outputs import Switches
from hyperspace.params import Registry
from hyperspace.routing import Bindings
from tools.migration.graphmigrate import wired_wiring

CANVAS = f"render:{G.CANVAS}"


def _view(*pairs, reg=None):
    spec = G.read_graph({"frame": "wired", "nodes": [],
                         "wires": [{"from": a, "to": b} for a, b in pairs]})
    assert not spec.notes, spec.notes
    g = G.build_graph(views(Switches()), wired_wiring(spec.wiring()))
    return graphview.build(Bindings(), reg or Registry(), None, None, g, spec)


def _follows(view):
    return [c for c in view.cables if c.ref == G.CANVAS_FOLLOWS]


def test_the_canvas_is_the_meta_controllers_node_fed_by_output_1_by_default():
    view = _view(("channel.a", "output.all.image"))
    node = next(n for n in view.nodes if n.id == CANVAS)
    assert node.label == "Canvas" and graphview.outside(node)
    assert graphview.area_of(node) == graphview.OUTPUTS_AREA
    (c,) = _follows(view)
    assert (c.src_port, c.dst_port) == ("rout:output.1", "rin:canvas/image")
    assert c.label == graphview.FOLLOWS_SAID
    assert G.CANVAS not in graphview.unreached(view.spec)


def test_a_picture_wired_into_the_canvas_takes_the_default_cables_place():
    view = _view(("channel.a", "output.all.image"), ("channel.b", "canvas.image"))
    assert not _follows(view)
    (c,) = [c for c in view.cables if c.dst_port == "rin:canvas/image"]
    assert c.ref == G.Wire("channel.b", "canvas.image") and c.type == graphview.IMAGE


def test_the_default_cable_stays_and_wiring_output_1_back_restores_it(tmp_path):
    rig, stub, edit, pushed = _edit_rig(tmp_path / "edit")
    assert edit.unwire("output.1", "canvas.image") == graphview.FOLLOWS_STAYS
    assert edit.wire("output.1", "canvas.image") == graphview.FOLLOWS_ALREADY
    assert pushed == []
    assert edit.wire("scene", "canvas.image") is None
    assert G.Wire("scene", "canvas.image") in stub.wiring.wires
    assert edit.wire("output.1", "canvas.image") is None
    assert edit.said == graphview.FOLLOWS_AGAIN
    assert not [w for w in rig.loaded_patch.graph.spec.wires if w.node == G.CANVAS]
    # and output 1's picture goes nowhere else
    assert "makes nothing to wire on" in edit.wire("output.1", "output.2.image")


def test_deleting_the_canvas_takes_its_wire_and_leaves_the_node(tmp_path):
    rig, _stub, edit, _pushed = _edit_rig(tmp_path / "edit")
    assert edit.wire("scene", "canvas.image") is None
    assert edit.drop_node("canvas") is None and edit.said == graphview.CANVAS_UNWIRED
    assert not [w for w in rig.loaded_patch.graph.spec.wires if w.node == G.CANVAS]
    assert edit.drop_node("canvas") is None
    assert edit.said == graphview.NOTHING_TO_DELETE.format(what="the Canvas")


def test_the_canvas_params_are_the_meta_controllers_on_its_node_and_never_saved():
    reg, state = Registry(), outputs.CanvasState()
    assert (state.on, state.alpha) == (True, 0.75)
    ids = outputs.register_canvas(reg, state)
    assert ids == ["output.canvas.on", "output.canvas.alpha", "output.canvas.fit"]
    for pid in ids:
        assert params.is_shared_meta_id(pid) and not reg[pid].persist
    reg["output.canvas.on"].set(False)
    reg["output.canvas.alpha"].set(2.0)
    assert (state.on, state.alpha) == (False, 1.0)
    # a row onto one of them is drawn on the Canvas node, not an output's
    rule = graphview.OWNERS["output"]
    assert [rule(pid, None) for pid in ids] == [G.CANVAS] * 3
    assert reg["output.canvas.fit"].choices == ["fill", "fit", "stretch"] and state.fit == 0
    # and each is a row of the Canvas node, with no row routed onto it
    node = next(n for n in _view(("channel.a", "output.all.image"), reg=reg).nodes
                if n.id == CANVAS)
    assert [p.param for p in node.ports if p.param] == [
        "output.canvas.on", "output.canvas.alpha", "output.canvas.fit"]
    assert rule("output.2.dim", None) == "output.2"


def test_the_picture_behind_fills_its_area_and_only_the_overhang_is_cut():
    """A picture narrower than the canvas is cut top and bottom, a wider one at
    its sides, the same aspect not at all — never a bar beside it."""
    from pytest import approx

    from hyperspace import ui_graph
    assert ui_graph.backdrop_cover((1600, 1000), (800, 500)) == ((0.0, 0.0), (1.0, 1.0))
    (u0, v0), (u1, v1) = ui_graph.backdrop_cover((1600, 1000), (1000, 500))   # a wider canvas
    assert (u0, u1) == (0.0, 1.0) and (v0, v1) == approx((0.1, 0.9))
    (u0, v0), (u1, v1) = ui_graph.backdrop_cover((1600, 1000), (400, 500))    # a narrower one
    assert (v0, v1) == (0.0, 1.0) and (u0, u1) == approx((0.25, 0.75))


def test_the_canvas_fit_places_the_picture_whole_cut_or_bent():
    from hyperspace import ui_graph
    at, area, pic = (10.0, 20.0), (1000.0, 500.0), (1600, 1000)
    whole = ((0.0, 0.0), (1.0, 1.0))
    a, b, *uv = ui_graph.backdrop_placed("fill", at, area, pic)
    assert (a, b) == (at, (1010.0, 520.0)) and tuple(uv) == ui_graph.backdrop_cover(pic, area)
    a, b, *uv = ui_graph.backdrop_placed("fit", at, area, pic)
    assert (a, b) == ((110.0, 20.0), (910.0, 520.0)) and tuple(uv) == whole    # bars beside it
    a, b, *uv = ui_graph.backdrop_placed("stretch", at, area, pic)
    assert (a, b) == (at, (1010.0, 520.0)) and tuple(uv) == whole


def test_the_canvas_keeps_its_selection_view_and_stands_for_no_section():
    view = _view(("channel.a", "output.all.image"))
    node = next(n for n in view.nodes if n.id == CANVAS)
    assert ui_graph.page_node(node) is None and ui_graph.home_page(node) is None
