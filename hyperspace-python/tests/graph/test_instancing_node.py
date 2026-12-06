"""The instancing node: geometry in (a shape or a point cloud), its copies
out into a scene, laid out about the geometry's pose one way for every layout;
its params its own, read off their ids; the picker adds it."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.faces_view import copied
from support.graph_edit import free_rig
from support.outputs import H, W, px, rig, views

from hyperspace import graph as G
from hyperspace import graphview
from hyperspace.field import LAYOUT_CUBIC
from hyperspace.outputs import Switches
from hyperspace.view import SHAPE, InstancesState, ShapeState, ViewState
from hyperspace.world import Pose

ALL = "output.all.image"


def _wire(src: str, dst: str) -> str | None:
    return G.wire_error(G.Wire(src, dst),
                        G._WireCtx(instancers=frozenset({"instances.1", "instances.2"}),
                                   clouds=frozenset({"cloud.1"})))


def test_it_takes_a_shape_or_a_cloud_and_goes_into_a_scene_alone():
    assert _wire("shape.1", "instances.1.geometry") is None
    assert _wire("cloud.1", "instances.1.geometry") is None
    assert _wire("instances.1", "scene.geometry") is None
    assert _wire("instances.1", "scene.2.geometry") is not None     # (no scene.2 declared)
    for src in ("hands.1", "instances.2"):
        assert _wire(src, "instances.1.geometry") == G.INSTANCES_TAKES.format(
            dst="instances.1.geometry"), src
    assert _wire("scene", "instances.1.geometry") == G.INSTANCES_TAKES.format(
        dst="instances.1.geometry")
    assert _wire("instances.1", ALL).startswith("instances.1 makes geometry")
    assert _wire("instances.1", "bodymask.1.cloud") is not None
    assert "no instances.3 node" in _wire("shape.1", "instances.3.geometry")


def test_a_section_declares_it_by_its_entry_and_wires_it_between_the_shape_and_the_scene():
    sec = {"frame": "wired", "nodes": [{"kind": "instances"}, {"kind": "instances", "instance": 2}],
           "wires": [{"from": "shape.1", "to": "instances.1.geometry"},
                     {"from": "instances.1", "to": "scene.geometry"},
                     {"from": "instances.2", "to": "scene.geometry"},
                     {"from": "scene", "to": ALL}]}
    spec = G.read_graph(sec)
    assert spec.notes == ()
    assert [x.name for x in spec.instancers] == ["instances.1", "instances.2"]
    assert spec.to_json()["nodes"] == sec["nodes"]
    g = G.build_graph(views_of(), spec.wiring())
    node = g.nodes["instances.1"]
    assert isinstance(node, G.Instances) and not node.SOLID
    assert isinstance(node.inputs["geometry"], G.Shape)
    scene = next(n for n in g.order if isinstance(n, G.Scene))
    assert scene.geometries() == [node]
    # one fed by nothing builds nothing, and says why
    assert "instances.2" not in g.nodes
    assert g.dormant["instances.2"] == G.INSTANCES_UNFED.format(name="instances.2")


def views_of():
    return [NS(index=0, switches=Switches(), size=(W, H), through=None)]


def test_a_clouds_instancing_node_is_solid_as_the_cloud_is():
    cloud = G.PointCloud("cloud.1", "scan")
    assert G.Instances("instances.2", geometry=cloud).SOLID
    assert not G.Instances("instances.1", geometry=G.Shape(SHAPE)).SOLID


def _frame(ctx, r, s, t=2.0):
    vs = views(ctx, Switches())
    r.draw_outputs(s, W, H, 1.0, vs, t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return px(ctx, vs[0].target)


def _view(**copies) -> ViewState:
    return ViewState(nodes={SHAPE: ShapeState.at(form=10, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                 yaw=0.4, pitch=0.25, zoom=0.4),
                            "instances.1": InstancesState(**copies)})


def test_the_shape_draws_its_copies_through_the_node_and_one_copy_is_the_shape(ctx):
    """One copy through the node is the frame of the shape wired straight into
    the scene, byte for byte; nine draw nine; none draws the ground."""
    plain = rig(ctx, effects=(), hands=False)
    want = _frame(ctx, plain, _view())
    r = rig(ctx, effects=(), hands=False)
    r.wiring = copied(r.wiring)
    assert np.array_equal(_frame(ctx, r, _view()), want)
    nine = _frame(ctx, r, _view(count=9))
    assert r.scene_pass_of("scene").copies == 9 and not np.array_equal(nine, want)
    zero = _frame(ctx, r, _view(count=0))
    assert r.scene_pass_of("scene").copies == 0 and not zero[..., :3].any()


def _wired(ctx, *pairs, media=None, nodes=()):
    """A renderer, hands off, wired with exactly `pairs`, instancing nodes 1
    and 2 and `nodes` (`_4.wired_renderer`)."""
    from ._4 import wired_renderer

    return wired_renderer(ctx, media, pairs, [{"kind": "instances"},
                                              {"kind": "instances", "instance": 2}, *nodes])


def _two(**second) -> ViewState:
    s = _view(count=9)
    s.nodes["instances.2"] = InstancesState(**second)
    return s


@pytest.mark.parametrize("order", ["nine first", "none first"])
def test_two_instancing_nodes_of_one_shape_draw_both_into_one_scene(ctx, order):
    """A scene with no solid geometry clears once: an instancing node of the
    shape drawn after another adds to it, and one of no copies takes nothing
    away, whichever comes first."""
    one = _wired(ctx, ("shape.1", "instances.1.geometry"), ("instances.1", "scene.geometry"),
                 ("scene", ALL))
    want = _frame(ctx, one, _view(count=9))
    assert one.scene_pass_of("scene").copies == 9 and want[..., :3].any()
    feeds = [("instances.1", "scene.geometry"), ("instances.2", "scene.geometry")]
    if order == "none first":
        feeds.reverse()
    r = _wired(ctx, ("shape.1", "instances.1.geometry"), ("shape.1", "instances.2.geometry"),
               *feeds, ("scene", ALL))
    assert np.array_equal(_frame(ctx, r, _two(count=0)), want)
    both = _frame(ctx, r, _two(count=4, spacing=2.0))
    assert both[..., :3].astype(int).sum() > want[..., :3].astype(int).sum()


def test_two_instancing_nodes_of_a_textured_shape_draw_its_picture_both_times(ctx):
    """With solid geometry in the scene, the shape's wired faces picture is
    handed to each instancing node's draw of it, not to the first alone."""
    from support.graph_faces import Still, _faces, _media, _rgba

    r = _wired(ctx, ("channel.a", "kaleido.1.slot.1.image"), ("kaleido.1.slot.1", "shape.1.faces"),
               ("shape.1", "instances.1.geometry"), ("shape.1", "instances.2.geometry"),
               ("hands.1", "scene.geometry"), ("instances.1", "scene.geometry"),
               ("instances.2", "scene.geometry"), ("scene", ALL),
               media=_media(a=Still(_rgba(16, 9))),
               nodes=[{"kind": "effect", "file": "kaleido"}])
    seen = []
    real = r.draw_posed

    def spy(*a, **k):
        seen.append((r._pic, r._face_plain))
        return real(*a, **k)
    r.draw_posed = spy
    s = _faces(nodes={"instances.1": InstancesState(count=4),
                      "instances.2": InstancesState(count=4, spacing=2.0)})
    _frame(ctx, r, s)
    assert r.face_error == ""
    assert r._graph.nodes["scene"].geometries()[0].SOLID
    assert len(seen) == 2
    assert all(pic is not None and not plain for pic, plain in seen), seen
    assert seen[0] == seen[1]


def test_the_shape_behind_an_instancing_node_keeps_its_thumbnail(ctx, monkeypatch):
    """A geometry's thumbnail is the scene that draws it: the shape copied by
    an instancing node is drawn by that scene still, and so is the node."""
    from hyperspace.outputs import PreviewTextures

    monkeypatch.setattr(PreviewTextures, "due", lambda self, name, how, now: True)
    r = rig(ctx, effects=(), hands=False)
    r.wiring = copied(r.wiring)
    for _ in range(2):
        r.thumbs.want({"shape.1": graphview.SCENE_PIC, "instances.1": graphview.SCENE_PIC})
        _frame(ctx, r, _view(count=4))
    for name in ("shape.1", "instances.1"):
        tex = r.thumbs.get(name)
        assert tex is not None, name
        assert np.frombuffer(tex.read(), np.uint8).reshape(-1, 4)[:, :3].max() > 20, name


class _World:
    """The world's offset on the shape object (`World.offset`): a move."""

    def __init__(self, dx: float):
        self.box = None
        self.move = Pose((dx, 0.0, 0.0))

    def offset(self, name):
        return self.move if name == "shape.1" else None


@pytest.mark.parametrize("copies", [{"count": 7, "layout": 0},
                                    {"count": 7, "layout": 0, "fit": True},
                                    {"count": 27, "layout": LAYOUT_CUBIC}],
                         ids=["a flat field", "a fitted field", "a lattice"])
def test_the_grips_offset_moves_every_layout(ctx, copies):
    """The pose places the whole field, so the world's offset on the shape
    (the grip's) moves a flat field, a fitted one and a lattice alike: the
    frame moved right is the frame of before, shifted."""
    r = rig(ctx, effects=(), hands=False)
    r.wiring = copied(r.wiring)
    still = _frame(ctx, r, _view(**copies))
    r.world = _World(0.6)
    moved = _frame(ctx, r, _view(**copies))
    assert not np.array_equal(moved, still)

    def centre_x(img):
        lit = img[..., :3].max(axis=2) > 20
        return float(np.nonzero(lit)[1].mean())
    assert centre_x(moved) > centre_x(still) + 10


def test_the_picker_adds_an_instancing_node_with_its_params(tmp_path):
    free, e, _pushed = free_rig(tmp_path, ("scene", ALL))
    assert ("instances", None, "instances") in graphview.picker(e)
    assert graphview.PICKER_GROUP["instances"] == "scene"
    assert e.add_node("instances") is None and e.added == "instances.1"
    spec = free.loaded_patch.graph.spec
    assert [x.name for x in spec.instancers] == ["instances.1"]
    assert free.reg["instances.1.count"].value == 1
    assert e.wire("rout:shape.1", "rin:instances.1/geometry") is None
    assert e.wire("rout:instances.1", "rin:scene/geometry") is None
    wires = {(w.src, w.dst) for w in free.loaded_patch.graph.spec.wires}
    assert {("shape.1", "instances.1.geometry"), ("instances.1", "scene.geometry")} <= wires
    assert graphview.drop_refusal("instances.1") == graphview.GEOMETRY_NODE.format(
        label=graphview.label_of("instances.1"))
