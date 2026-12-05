"""A saved look with several scenes: each declared, each its own camera and target."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.graph_masks import _views

from hyperspace import graph as G
from hyperspace import graphview, params
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.view import SHAPE, CameraState, Orbit, ShapeState, ViewState, orbit_pose

SIZE = (160, 100)
TURN = math.radians(60)
TESSERACT = 3                     # (geometry.SHAPES[3], the tesseract)


def _two(*extra: dict, nodes=({"kind": "scene", "instance": 2},)) -> dict:
    """One tesseract, seen by two scenes, each into its own output."""
    return {"frame": "wired", "nodes": list(nodes), "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "shape.1", "to": "scene.2.geometry"},
        {"from": "scene", "to": "output.1.image"}, {"from": "scene.2", "to": "output.2.image"},
        *extra]}


def _one(*extra: dict) -> dict:
    return {"frame": "wired", "nodes": [], "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "scene", "to": "output.1.image"},
        *extra]}


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _px(f) -> np.ndarray:
    w, h = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _draw(ctx, s, section, n=2):
    """(renderer, each output's pixels) of one frame of `section`."""
    from hyperspace.outputs import Switches, View
    from hyperspace.render import Renderer
    r = Renderer(ctx)
    r.wiring = G.read_graph(section).wiring()
    vs = [View(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(n)]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return r, [_px(v.target) for v in vs]


def test_a_camera_entry_brings_its_params_over_its_state_and_its_orbit_writes_its_pose():
    chain = Analyzer(Analyser())
    view = ViewState()
    reg = params.build_registry(view, Control(chain), NS(chain=chain))
    # no camera is the registry's own: a camera's params come with its node
    assert not any(p.id.startswith(("eye.", "camera.")) for p in reg)
    got = params.declare_nodes(reg, "camera", ["camera.1", "camera.2"])
    assert sorted(got) == sorted(f"camera.{n}.{k}" for n in (1, 2) for k in params.CAMERA_KEYS)
    assert all(reg[f"camera.1.{k}"].group == "camera" for k in params.CAMERA_KEYS)
    # a new camera is the default camera, on +z of the world's origin
    cam = view.nodes["camera.2"]
    assert isinstance(cam, CameraState) and cam.fov == CameraState().fov
    assert np.array_equal(cam.pose.position, orbit_pose().position)
    # the orbit writes the pose: round its target, looking at it
    reg["camera.2.yaw"].set(TURN)
    reg["camera.2.target.x"].set(1.0)
    assert cam.orbit.yaw == pytest.approx(TURN)
    want = orbit_pose(cam.orbit.distance, TURN, 0.0, (1.0, 0.0, 0.0))
    assert np.allclose(cam.pose.position, want.position)
    assert np.allclose(cam.pose.ql, want.ql)
    # a camera no longer named goes, with its state; the others stay
    assert sorted(params.declare_nodes(reg, "camera", ["camera.1"])) == sorted(
        f"camera.2.{k}" for k in params.CAMERA_KEYS)
    assert "camera.2" not in view.nodes and "camera.1.fov" in reg
    # a camera's params are read off its id: no ownership table
    assert graphview.node_owner("camera.2.yaw") == "camera.2"
    assert "eye" not in graphview.OWNERS

    # adding a scene makes the next one, seeing what the first sees
    doc = _one({"from": "hands.1", "to": "scene.geometry"})
    assert graphview.next_scene(doc) == 2
    seen = graphview._seen_copied(doc, "scene.2")
    assert seen == ["shape.1", "hands.1"]
    assert [w for w in doc["wires"] if w["to"] == "scene.2.geometry"] == [
        {"from": "shape.1", "to": "scene.2.geometry"}, {"from": "hands.1", "to": "scene.2.geometry"}]
    assert graphview.next_scene({"nodes": [{"kind": "scene", "instance": 2}]}) == 3


def test_a_bad_scene_instance_refuses_the_load_and_an_undeclared_wire_is_said():
    for n in (0, -1, True, "2"):
        with pytest.raises(G.GraphError):
            G.read_graph({"frame": "wired", "nodes": [{"kind": "scene", "instance": n}]})
    spec = G.read_graph(_two(nodes=()))
    assert any('no scene.2 node in this graph (add one: {"kind": "scene", "instance": 2})'
               in n for n in spec.notes)


def _turned() -> CameraState:
    cam = CameraState(orbit=Orbit(yaw=TURN))
    cam.aim()
    return cam


SECOND_CAMERA = ({"kind": "camera", "instance": 2},
                 {"from": "camera.2", "to": "scene.2.camera"})


def test_two_scenes_draw_one_world_from_two_cameras(ctx):
    # one tesseract seen by two scenes, each into its own output through its own
    # camera (the first's: none wired, the default camera), its CPU half (turn,
    # projection, painter sort, depth cue) made once that frame for each camera
    s = ViewState(nodes={SHAPE: ShapeState(form=TESSERACT), "camera.2": _turned()})
    section = _two(SECOND_CAMERA[1], nodes=({"kind": "scene", "instance": 2}, SECOND_CAMERA[0]))
    r, (front, side) = _draw(ctx, s, section)
    assert r.stats.get("posed") == 2                       # once a camera, not once a frame
    # two scenes through one camera pose it once
    r1, _ = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), _two())
    assert r1.stats.get("posed") == 1
    assert (front[..., :3] > 0).sum() > 100 and (side[..., :3] > 0).sum() > 100
    assert not np.array_equal(front, side)                 # two angles
    # each is what one scene draws through that eye: the first, at rest...
    _, (alone,) = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), _one(), n=1)
    assert np.array_equal(front, alone)
    # ...and the second, the tesseract seen from 60 degrees round: the same as
    # the first scene seeing through that camera (the orbit is the camera's alone)
    _, (turned,) = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT),
                                               "camera.2": _turned()}),
                         {"frame": "wired", "nodes": [SECOND_CAMERA[0]],
                          "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                    {"from": "camera.2", "to": "scene.camera"},
                                    {"from": "scene", "to": "output.1.image"}]}, n=1)
    assert np.array_equal(side, turned)

    # each scene has its own target, dropped with the scene
    r, _ = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), _two())
    one, two = r.scene_pass_of("scene"), r.scene_pass_of("scene.2")
    assert one is not two and one.target.tex is not None and two.target.tex is not None
    assert one.target.tex is not two.target.tex
    # (outside a scene's run the current pass is the renderer's own, no scene's)
    assert r.scene is not one.target and r.scene is not two.target
    from hyperspace.outputs import Switches, View
    r.wiring = G.read_graph(_one()).wiring()
    r.draw_outputs(ViewState(nodes={SHAPE: ShapeState(form=TESSERACT)}), *SIZE, 1.0,
                   [View(Switches(), SIZE, target=_fbo(ctx, *SIZE))], t_now=2.0)
    assert "scene.2" not in r._scene_passes()

    # a keyed scene's cover masks its own pass, by name
    for keyed in ("scene", "scene.2"):
        doc = _two({"from": "scene.2.cover", "to": "cut.1.mask"}, {"from": "scene", "to": "cut.1.image"},
                   {"from": "scene.cover", "to": "cut.2.mask"}, {"from": "scene.2", "to": "cut.2.image"},
                   nodes=({"kind": "scene", "instance": 2}, {"kind": "cut"},
                          {"kind": "cut", "instance": 2}))
        doc["wires"] = [w for w in doc["wires"] if not w["to"].startswith("output.")]
        doc["wires"] += [{"from": "cut.1", "to": "output.1.image"},
                         {"from": "cut.2", "to": "output.2.image"}]
        doc["keys"] = [keyed]
        assert G.read_graph(doc).notes == ()
        g = G.build_graph(_views(), G.read_graph(doc).wiring())
        assert g.nodes["scene(cover)"].of() == "scene" and g.nodes["scene.2(cover)"].of() == "scene.2"
        r, (one, two) = _draw(ctx, ViewState(nodes={SHAPE: ShapeState(form=TESSERACT, faces=True)}),
                              doc)
        assert "scene(key)" not in r._scene_passes() and "scene.2(key)" not in r._scene_passes()
        assert (one[..., :3] > 0).any() and (two[..., :3] > 0).any()
