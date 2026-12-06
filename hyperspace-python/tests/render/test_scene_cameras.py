"""Every consumer of a camera takes the camera of the scene it serves: inside a
scene's pass that scene's (`ScenePass.camera`), outside any pass the camera of
the scene the main output shows (`graph.shown_camera`), else the default
camera — by the camera's pose and projection, never an orbit's distance."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import app, fractal, geometry, ghost, poi, shapeframe
from hyperspace import graph as G
from hyperspace import world as worlds
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.render import Renderer, field_px_per_unit
from hyperspace.view import (
    DEFAULT_CAMERA,
    SHAPE,
    CameraState,
    Orbit,
    ShapeState,
    ViewState,
)

SIZE = (160, 100)
TESSERACT = 3                     # (geometry.SHAPES[3], the tesseract)
CUBE = next(i for i, s in enumerate(geometry.SHAPES) if geometry.is_3d(i))
FRACTAL = next(i for i in range(len(geometry.SHAPES)) if fractal.spec_of(i) is not None)


def _camera(distance=2 * geometry.EYE_DISTANCE, yaw=0.6, pitch=-0.2, fov=40.0, target=None):
    cam = CameraState(fov=fov, orbit=Orbit(distance=distance, yaw=yaw, pitch=pitch,
                                           target=list(target or (0.0, 0.0, 0.0))))
    cam.aim()
    return cam


def _section(*wires: dict, nodes=()) -> dict:
    return {"frame": "wired", "nodes": list(nodes), "wires": list(wires)}


SECOND = ({"kind": "scene", "instance": 2}, {"kind": "camera", "instance": 2})
# output 1 shows scene.2, seen through camera.2; output 2 the first scene, no camera
SHOWS_SECOND = _section({"from": "shape.1", "to": "scene.geometry"},
                        {"from": "shape.1", "to": "scene.2.geometry"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "scene.2", "to": "output.1.image"},
                        {"from": "scene", "to": "output.2.image"}, nodes=SECOND)


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _draw(ctx, s, section, n=2, r=None):
    r = Renderer(ctx) if r is None else r
    r.wiring = G.read_graph(section).wiring()
    vs = [OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(n)]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return r


def _graph(section, n=2):
    return G.build_graph([OutputDraw(Switches(), SIZE) for _ in range(n)],
                         G.read_graph(section).wiring())


def test_the_main_output_shows_a_scene_and_its_camera_serves_what_runs_outside_a_pass(ctx):
    cam = _camera(fov=geometry.EYE_FOV)
    s = ViewState(nodes={SHAPE: ShapeState(form=TESSERACT), "camera.2": cam})
    g = _graph(SHOWS_SECOND)
    assert G.shown_scene(g, 1).name == "scene.2" and G.shown_scene(g, 2).name == "scene"
    assert G.shown_camera(g, s) is cam and G.shown_camera(g, s, 2) is DEFAULT_CAMERA
    # a camera not yet in the store, an output showing no scene, no graph: the default
    assert G.shown_camera(g, ViewState()) is DEFAULT_CAMERA
    assert G.shown_camera(_graph(_section(), n=1), s) is DEFAULT_CAMERA
    assert G.shown_camera(None, s) is DEFAULT_CAMERA

    world = worlds.World.default()
    r = Renderer(ctx)
    r.world = world
    _draw(ctx, s, SHOWS_SECOND, r=r)
    assert r.shown_camera(s) is cam and app.shown_camera(r, s) is cam
    # outside any scene's pass the current camera is the shown scene's
    assert r.camera_now(s) is cam
    # the hand rig's box and the poi's are what that camera sees at the origin
    assert world.box == tuple(poi.box_for(*SIZE, cam))
    assert world.box[0] == pytest.approx(2 * poi.box_for(*SIZE)[0])
    # the mouse moves the shape by that camera's px per unit
    assert app._px_per_unit(cam, *SIZE) == pytest.approx(
        geometry.px_per_unit(*SIZE, cam.fov, cam.orbit.distance))
    assert app._px_per_unit(None, *SIZE) == geometry.px_per_unit(*SIZE)


def test_a_fitted_field_fills_the_same_cells_on_screen_through_a_nearer_camera(ctx):
    from hyperspace.view import InstancesState
    r = Renderer(ctx)
    copies = InstancesState(count=9, fit=True)
    place = ShapeState()
    model = geometry.posed_model(place.pose)
    none = np.zeros((0, 3))
    px = {}
    for d in (geometry.EYE_DISTANCE, geometry.EYE_DISTANCE / 2):
        cam = _camera(distance=d, yaw=0.0, pitch=0.0, fov=geometry.EYE_FOV)
        vp = geometry.eye_matrix(*SIZE, cam.pose, cam.fov)
        inst = r._copies_of(copies, *SIZE, none, vp, 1.0, model, place, camera=cam)
        ppu = geometry.camera_px_per_unit(*SIZE, cam.pose, cam.fov)
        # each copy's centre and its size on screen, in px
        px[d] = np.c_[inst[:, :2] * ppu, inst[:, 2] * ppu]
    near, far = px[geometry.EYE_DISTANCE / 2], px[geometry.EYE_DISTANCE]
    assert len(far) == 9 and near == pytest.approx(far, rel=1e-5)
    # the default camera lays it out as with none given, bit for bit
    vp = geometry.eye_matrix(*SIZE)
    assert np.array_equal(r._copies_of(copies, *SIZE, none, vp, 1.0, model, place,
                                       camera=DEFAULT_CAMERA),
                          r._copies_of(copies, *SIZE, none, vp, 1.0, model, place))


def test_the_main_output_shows_a_delayed_scene_and_its_camera():
    cam = _camera()
    s = ViewState(nodes={"camera.2": cam})
    g = _graph(_section({"from": "shape.1", "to": "scene.2.geometry"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "scene.2", "to": "delay.1.image"},
                        {"from": "delay.1", "to": "output.1.image"},
                        nodes=(*SECOND, {"kind": "delay"})), n=1)
    assert G.shown_scene(g, 1).name == "scene.2"
    assert G.shown_camera(g, s) is cam
    # a delay fed back into itself ends the walk
    g = _graph(_section({"from": "delay.1", "to": "delay.1.image"},
                        {"from": "delay.1", "to": "output.1.image"},
                        nodes=({"kind": "delay"},)), n=1)
    assert G.shown_scene(g, 1) is None


def test_a_camera_is_read_by_its_pose_not_its_orbit():
    # an orbit about a point off the origin: the origin is nearer or farther
    # than the orbit's distance, and the camera is turned
    off = _camera(distance=geometry.EYE_DISTANCE, yaw=0.0, pitch=0.0, target=(0.0, 0.0, -2.0))
    assert geometry.origin_depth(off.pose) == pytest.approx(geometry.EYE_DISTANCE - 2.0)
    assert geometry.camera_px_per_unit(*SIZE, off.pose, off.fov) == pytest.approx(
        geometry.px_per_unit(*SIZE, off.fov, geometry.EYE_DISTANCE - 2.0))
    # the default camera's numbers are the old ones, bit for bit
    assert geometry.origin_depth(None) == geometry.EYE_DISTANCE
    assert geometry.origin_depth(DEFAULT_CAMERA.pose) == geometry.EYE_DISTANCE
    assert geometry.camera_px_per_unit(*SIZE) == geometry.px_per_unit(*SIZE)
    assert field_px_per_unit(*SIZE, DEFAULT_CAMERA) == geometry.SCALE * min(SIZE)
    assert field_px_per_unit(*SIZE, None) == geometry.SCALE * min(SIZE)
    far = _camera(yaw=0.0, pitch=0.0, fov=geometry.EYE_FOV)
    assert field_px_per_unit(*SIZE, far) == pytest.approx(geometry.SCALE * min(SIZE) / 2)


def test_the_shapes_painter_sort_and_depth_cue_are_each_cameras():
    s = ShapeState.at(form=CUBE, yaw=0.3, pitch=0.2)
    plain = shapeframe.frame(s, *SIZE)
    # the default camera, or any looking down the world's −z: the depth toward +z
    assert np.array_equal(shapeframe.frame(s, *SIZE, None, DEFAULT_CAMERA).pd, plain.pd)
    assert shapeframe.seen_from(DEFAULT_CAMERA) is None
    # a camera round the side: the depth along its own back axis
    side = _camera(distance=geometry.EYE_DISTANCE, yaw=math.pi / 2, pitch=0.0)
    back = shapeframe.seen_from(side)
    assert back == pytest.approx([1.0, 0.0, 0.0], abs=1e-12)
    got = shapeframe.frame(s, *SIZE, None, side)
    assert got.pd == pytest.approx(got.P @ back)
    assert not np.allclose(got.pd, plain.pd)
    # a 4D shape's cue stays its w, whichever camera
    four = ShapeState(form=TESSERACT)
    assert np.array_equal(shapeframe.frame(four, *SIZE, None, side).pd,
                          shapeframe.frame(four, *SIZE).pd)


def test_a_scene_through_another_camera_poses_the_shape_again(ctx):
    side = _camera(distance=geometry.EYE_DISTANCE, yaw=math.pi / 2, pitch=0.0)
    s = ViewState(nodes={SHAPE: ShapeState.at(form=CUBE, yaw=0.3), "camera.2": side})
    seen = []
    r = Renderer(ctx)
    real = r.pose_shape

    def spy(s, w, h, dpr=1.0, t_now=None, camera=None, name="shape.1"):
        seen.append(camera)
        return real(s, w, h, dpr, t_now, camera, name)
    r.pose_shape = spy
    _draw(ctx, s, SHOWS_SECOND, r=r)
    assert sorted(map(id, seen)) == sorted((id(side), id(DEFAULT_CAMERA)))
    assert r.stats["posed"] == 2


def test_a_fractal_is_culled_and_cued_through_the_cameras_pose():
    s = ShapeState(form=FRACTAL, frac_additive=False)
    seen = fractal.walk(fractal.spec_of(FRACTAL), s, *SIZE, None, DEFAULT_CAMERA)
    assert seen.at is not None and np.array_equal(seen.eye_at, [0.0, 0.0, geometry.EYE_DISTANCE])
    assert seen.dist == geometry.EYE_DISTANCE
    assert np.array_equal(seen.line_s, fractal.walk(fractal.spec_of(FRACTAL), s, *SIZE).line_s)
    # where the default camera stands, turned to look away: nothing is in front of it
    away = CameraState(pose=worlds.Pose([0.0, 0.0, geometry.EYE_DISTANCE],
                                        [0.0, 1.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0]))
    wk = fractal.walk(fractal.spec_of(FRACTAL), s, *SIZE, None, away)
    assert len(seen.line_s) and not len(wk.line_s)
    # round the side, at the same distance: the cells are culled in that
    # camera's frustum and cued by their range from where it stands
    side = _camera(distance=geometry.EYE_DISTANCE, yaw=math.pi / 2, pitch=0.0)
    wk = fractal.walk(fractal.spec_of(FRACTAL), s, *SIZE, None, side)
    assert len(wk.line_s) and np.allclose(wk.eye_at, side.pose.position[:3])
    _, P, _, pd = fractal.geometry_of(wk)
    world = P * float(s.zoom)
    rng = np.linalg.norm(world - wk.eye_at, axis=1)
    want = np.clip(-np.log2(rng / wk.dist), -wk.far, wk.top)
    assert pd == pytest.approx(want, abs=1e-9)


def _fit():
    poses = [NS(side="left", joints=_tips((-0.5, -0.5, 0), (-0.5, 0.5, 0)), fade=1.0),
             NS(side="right", joints=_tips((0.5, -0.5, 0), (0.5, 0.5, 0)), fade=1.0)]
    return ghost.Settled(poses, np.eye(4), None, fit=(worlds.Pose(), 1.0))


def _tips(thumb, index):
    j = np.zeros((5, 5, 3))
    j[0, 4], j[1, 4] = thumb, index
    return j


def test_a_hand_mask_sees_the_tips_through_the_camera_wired_into_it():
    mask = {"kind": "handmask"}
    g = _graph(_section({"from": "hands.1", "to": "handmask.1.hands"},
                        {"from": "camera.2", "to": "handmask.1.camera"},
                        {"from": "scene", "to": "cut.1.image"},
                        {"from": "handmask.1", "to": "cut.1.mask"},
                        {"from": "cut.1", "to": "output.1.image"},
                        nodes=({"kind": "hands"}, mask, {"kind": "camera", "instance": 2},
                               {"kind": "cut"})), n=1)
    assert g.nodes["handmask.1"].camera == "camera.2"
    g = _graph(_section({"from": "hands.1", "to": "handmask.1.hands"},
                        {"from": "handmask.1", "to": "cut.1.mask"},
                        {"from": "scene", "to": "cut.1.image"},
                        {"from": "cut.1", "to": "output.1.image"},
                        nodes=({"kind": "hands"}, mask, {"kind": "cut"})), n=1)
    assert g.nodes["handmask.1"].camera is None       # (none: the hands layer's)
    now = _fit()
    near = G.hand_polygon(now, DEFAULT_CAMERA, (100, 100))[0]
    far = G.hand_polygon(now, _camera(yaw=0.0, pitch=0.0, fov=geometry.EYE_FOV),
                         (100, 100))[0]
    # twice as far through the same lens: the polygon is half the size about the middle
    assert np.ptp(far, axis=0) == pytest.approx(np.ptp(near, axis=0) / 2, rel=1e-6)
    assert np.allclose(far.mean(axis=0), near.mean(axis=0))


def test_a_hands_node_settles_through_the_camera_of_the_scene_that_draws_it():
    hands = {"kind": "hands"}
    # drawn by scene.2 alone: its camera
    g = _graph(_section({"from": "shape.1", "to": "scene.geometry"},
                        {"from": "hands.1", "to": "scene.2.geometry"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "scene", "to": "output.1.image"},
                        {"from": "scene.2", "to": "output.2.image"}, nodes=(hands, *SECOND)))
    assert g.nodes["hands.1"].seen_through == "camera.2"
    cam = _camera()
    frame = NS(camera_of=G.Frame.camera_of.__get__(NS(nodes={"camera.2": cam})))
    assert g.nodes["hands.1"].camera(frame) is cam
    # drawn by both: the first scene's (by number), the other sees the same
    # poses through its own (`Settled.through`)
    g = _graph(_section({"from": "hands.1", "to": "scene.geometry"},
                        {"from": "hands.1", "to": "scene.2.geometry"},
                        {"from": "camera.1", "to": "scene.camera"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "scene", "to": "output.1.image"},
                        {"from": "scene.2", "to": "output.2.image"},
                        nodes=(hands, {"kind": "camera"}, *SECOND)))
    assert g.nodes["hands.1"].seen_through == "camera.1"
    # in no scene, its layer laid depth-aware against scene.2's depth: that camera
    g = _graph(_section({"from": "shape.1", "to": "scene.2.geometry"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "hands.1", "to": "hands.1.layer.hands"},
                        {"from": "scene.2", "to": "composite.1.under"},
                        {"from": "hands.1.layer", "to": "composite.1.over"},
                        {"from": "scene.2.depth", "to": "composite.1.depth"},
                        {"from": "composite.1", "to": "output.1.image"},
                        nodes=(hands, *SECOND, {"kind": "composite", "blend": "depth"})), n=1)
    assert g.nodes["hands.1"].seen_through == "camera.2"
    # in none and laid plain: the default camera
    g = _graph(_section({"from": "hands.1", "to": "hands.1.layer.hands"},
                        {"from": "hands.1.layer", "to": "output.1.image"}, nodes=(hands,)), n=1)
    assert getattr(g.nodes["hands.1"], "seen_through", None) is None


def test_a_cloud_outside_a_pass_is_placed_through_the_camera_of_the_scene_that_draws_it():
    cloud = {"kind": "cloud", "device": "k"}
    g = _graph(_section({"from": "cloud.1", "to": "scene.2.geometry"},
                        {"from": "camera.2", "to": "scene.2.camera"},
                        {"from": "scene.2", "to": "output.1.image"}, nodes=(cloud, *SECOND)),
               n=1)
    node = g.nodes["cloud.1"]
    assert node.seen_through == "camera.2"
    cam = _camera()
    frame = NS(r=NS(), w=SIZE[0], h=SIZE[1],
               camera_of=G.Frame.camera_of.__get__(NS(nodes={"camera.2": cam})))
    assert G.seen_by(frame, node) is cam
    assert np.array_equal(G.eye_of_frame(frame, node),
                          geometry.eye_matrix(*SIZE, cam.pose, cam.fov))


def test_every_scenes_pass_is_its_own_and_the_renderers_is_none_of_them(ctx):
    r = Renderer(ctx)
    own = r.scene_pass_now()
    assert r._scene_passes() == {}
    first, second = r.scene_pass_of("scene"), r.scene_pass_of("scene.2")
    assert own is not first and own is not second
    with r.scene_pass("scene") as sp:
        assert sp is first and r.scene is first.target
    assert r.scene_pass_now() is own
    # the first scene's pass goes when its scene does, as any other's
    r.drop_scene_passes({"scene.2"})
    assert list(r._scene_passes()) == ["scene.2"] and r.scene_pass_now() is own
    assert r._all_passes() == [own, second]
