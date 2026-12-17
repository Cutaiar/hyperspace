"""An endless flight's portals: a camera near a face of its cell sees the
neighbour cell through it, drawn as the same scene through a camera moved by
one period, small, laid behind the scene's own picture at the portal's weight.
A camera that is not endless, or deep in its cell, draws exactly what it drew
without them."""

from __future__ import annotations

import copy

import numpy as np
import pytest

from hyperspace import flight, fractal, geometry
from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.portal import Portal, picture_size, portals
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, CameraState, ShapeState, ViewState
from hyperspace.world import Pose

SIZE = (160, 100)
TESSERACT = 3                     # (geometry.SHAPES[3], the tesseract)
R = 3.0                           # the cell's half-width, world units
EAST = flight.look_at([0.0, 0.0, 0.0], [1.0, 0.0, 0.0])      # the nose along +x
NORTH = flight.look_at([0.0, 0.0, 0.0], [0.0, 0.0, -1.0])    # the nose along −z


def _section(*wires: dict, nodes=()) -> dict:
    return {"frame": "wired", "nodes": list(nodes), "wires": list(wires)}


ONE = _section({"from": "shape.1", "to": "scene.geometry"},
               {"from": "camera.1", "to": "scene.camera"},
               {"from": "scene", "to": "output.1.image"},
               nodes=({"kind": "camera", "instance": 1},))
# scene.2 through camera.2 on output 2; scene through camera.1 on output 1
TWO = _section({"from": "shape.1", "to": "scene.geometry"},
               {"from": "shape.1", "to": "scene.2.geometry"},
               {"from": "camera.1", "to": "scene.camera"},
               {"from": "camera.2", "to": "scene.2.camera"},
               {"from": "scene", "to": "output.1.image"},
               {"from": "scene.2", "to": "output.2.image"},
               nodes=({"kind": "scene", "instance": 2}, {"kind": "camera", "instance": 1},
                      {"kind": "camera", "instance": 2}))


def _flying(p, q, endless=True, limit=2, reach=0.5, size=96.0) -> CameraState:
    """A camera flying at unit position `p` turned `q` in the cell of
    half-width R about the origin."""
    cam = CameraState()
    cam.sandbox = cam.sandbox_goal = flight.Sphere((0.0, 0.0, 0.0), R)
    cam.portal_limit, cam.portal_reach, cam.portal_size = limit, reach, size
    cam.fly, cam.endless = True, endless
    cam.flight = flight.Flight(p=p, q=q, speed=flight.ENVELOPE.v_min)
    cam._land(cam.flight)
    cam._aim_portals()
    return cam


def _view(**cams) -> ViewState:
    return ViewState(nodes={SHAPE: ShapeState(form=TESSERACT), **cams})


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _draw(ctx, s, section=ONE, r=None, n=1):
    """The frame's output pictures (RGBA, rows top first) and the renderer."""
    r = Renderer(ctx) if r is None else r
    r.wiring = G.read_graph(section).wiring()
    vs = [OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE)) for _ in range(n)]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    pics = [np.frombuffer(v.target.read(components=4), np.uint8).reshape(SIZE[1], SIZE[0], 4)
            for v in vs]
    return pics, r


def _lit(pic) -> int:
    return int((pic[..., :3].max(axis=2) > 8).sum())


def test_a_camera_that_is_not_endless_draws_as_it_did_and_names_no_portal(ctx):
    cam = _flying([0.95, 0.0, 0.0], EAST, endless=False)
    assert cam.portals == () and cam.portal_views == ()
    plain = CameraState(fov=cam.fov, pose=cam.pose)
    (a,), r = _draw(ctx, _view(**{"camera.1": cam}))
    (b,), _ = _draw(ctx, _view(**{"camera.1": plain}))
    assert np.array_equal(a, b)
    assert "portal" not in r.stats
    assert set(r._scene_passes()) == {"scene"}


def test_deep_in_its_cell_an_endless_camera_draws_no_portal(ctx):
    cam = _flying([0.1, -0.2, 0.3], NORTH)
    assert cam.portals == ()
    plain = CameraState(fov=cam.fov, pose=cam.pose)
    (a,), r = _draw(ctx, _view(**{"camera.1": cam}))
    (b,), _ = _draw(ctx, _view(**{"camera.1": plain}))
    assert np.array_equal(a, b)
    assert set(r._scene_passes()) == {"scene"}
    got = r.stats["portal"]
    assert got["count"] == 0 and got["edges"] == 0 and got["main_edges"] > 0


def test_near_a_face_the_neighbour_shows_beyond_the_wall(ctx):
    # at x = 0.9 R looking along +x the shape at the origin is behind the
    # camera: all the main pass sees is empty; the neighbour's copy, at 2R,
    # is ahead through the +x face
    cam = _flying([0.9, 0.0, 0.0], EAST)
    (p,) = cam.portals
    assert (p.axis, p.sign) == (0, 1) and 0.0 < p.weight < 1.0
    assert np.allclose(cam.portal_views[0].pose.position[:3],
                       cam.pose.position[:3] + np.array([-2.0 * R, 0.0, 0.0]))
    assert np.array_equal(cam.portal_views[0].pose.ql, cam.pose.ql)
    plain = CameraState(fov=cam.fov, pose=cam.pose)
    (none,), _ = _draw(ctx, _view(**{"camera.1": plain}))
    (shown,), r = _draw(ctx, _view(**{"camera.1": cam}))
    assert _lit(none) == 0
    assert _lit(shown) > 50
    got = r.stats["portal"]
    assert got["count"] == 1 and got["size"] == list(picture_size(SIZE, 96.0))
    assert got["weights"] == [pytest.approx(p.weight)] and got["edges"] > 0
    assert set(r._scene_passes()) == {"scene", "scene#portal.1"}


def test_a_portal_is_shown_at_its_weight(ctx):
    # nearer the face the neighbour is brighter
    faint = _flying([0.6, 0.0, 0.0], EAST)
    strong = _flying([0.97, 0.0, 0.0], EAST)
    assert faint.portals[0].weight < strong.portals[0].weight
    # the same picture at two weights: the camera at `strong`'s place
    weak = copy.copy(strong)
    weak.portals = (Portal(0, 1, 0.25, strong.portals[0].shift),)
    (a,), _ = _draw(ctx, _view(**{"camera.1": strong}))
    (b,), _ = _draw(ctx, _view(**{"camera.1": weak}))
    sa, sb = int(a[..., :3].astype(int).sum()), int(b[..., :3].astype(int).sum())
    assert 0 < sb < sa


def test_portals_zero_draws_none(ctx):
    cam = _flying([0.95, 0.0, 0.0], EAST, limit=0)
    assert cam.portals == () and cam.portal_views == ()
    (pic,), r = _draw(ctx, _view(**{"camera.1": cam}))
    assert _lit(pic) == 0 and r.stats["portal"]["count"] == 0


def test_a_corner_shows_up_to_the_limit_nearest_first(ctx):
    cam = _flying([0.95, 0.8, -0.9], EAST, limit=3, reach=0.5)
    assert [p.axis for p in cam.portals] == [0, 2, 1]
    cam2 = _flying([0.95, 0.8, -0.9], EAST, limit=2, reach=0.5)
    assert [p.axis for p in cam2.portals] == [0, 2]
    _, r = _draw(ctx, _view(**{"camera.1": cam}))
    assert r.stats["portal"]["count"] == 3
    assert {"scene#portal.1", "scene#portal.2", "scene#portal.3"} <= set(r._scene_passes())


def test_the_graph_spec_is_not_touched_and_the_real_camera_serves_outside_the_pass(ctx):
    spec = G.read_graph(ONE)
    before = spec.to_json()
    cam = _flying([0.9, 0.0, 0.0], EAST)
    r = Renderer(ctx)
    r.wiring = spec.wiring()
    s = _view(**{"camera.1": cam})
    vs = [OutputDraw(Switches(), SIZE, target=_fbo(ctx, *SIZE))]
    r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0)
    assert spec.to_json() == before
    assert {n.name for n in r._graph.nodes.values() if isinstance(n, G.Scene)} == {"scene"}
    assert r.shown_camera(s) is cam and r.camera_now(s) is cam
    assert r.scene_pass_of("scene").camera is cam
    assert r.scene_pass_of("scene#portal.1").camera is cam.portal_views[0]
    assert r.scene_pass_of("scene#portal.1").twin is cam


def test_two_scenes_on_two_cameras_each_show_their_own_portals(ctx):
    near = _flying([0.9, 0.0, 0.0], EAST)
    deep = _flying([0.0, 0.0, 0.45], NORTH)
    assert deep.portals == ()
    (a, b), r = _draw(ctx, _view(**{"camera.1": near, "camera.2": deep}), TWO, n=2)
    assert _lit(a) > 50 and _lit(b) > 0
    assert set(r._scene_passes()) == {"scene", "scene.2", "scene#portal.1"}
    assert r.stats["portal"]["count"] == 1


def test_a_portal_pass_shares_its_cameras_pose_of_a_shape(ctx):
    cam = _flying([0.9, 0.0, 0.0], EAST)
    _, r = _draw(ctx, _view(**{"camera.1": cam}))
    assert r.stats["posed"] == 1


def test_the_portal_camera_is_where_the_camera_is_once_it_has_crossed():
    """At a face the portal's camera, wrapped back into the cell, is the
    camera after it crosses: the picture through the portal becomes the
    picture itself."""
    rng = np.random.default_rng(7)
    for _ in range(200):
        axis = int(rng.integers(3))
        sign = 1 if rng.random() < 0.5 else -1
        p = rng.uniform(-0.6, 0.6, 3)
        p[axis] = sign * 0.999
        nose = rng.normal(size=3)
        nose[axis] = sign * abs(nose[axis]) + sign
        cam = _flying(p, flight.look_at([0.0, 0.0, 0.0], nose), limit=1, reach=0.5)
        (port,) = cam.portals
        assert (port.axis, port.sign) == (axis, sign)
        seen_from = cam.portal_views[0].pose
        crossed = copy.deepcopy(cam.flight)
        crossed.p = crossed.p + crossed.axes()[0] * 0.01
        before = cam.sandbox.to_world(crossed.p)
        crossed.wrap()
        after, q = crossed.pose(cam.sandbox)
        assert np.allclose(after, before + np.asarray(port.shift), atol=1e-9)
        # the portal's camera moved as the camera moves is the camera crossed
        step = cam.sandbox.to_world(crossed.p) - (cam.pose.position[:3] + np.asarray(port.shift))
        assert np.allclose(seen_from.position[:3] + step, after, atol=1e-9)
        assert np.array_equal(seen_from.ql, cam.pose.ql) and np.allclose(q, cam.pose.ql)


def test_an_endless_flight_through_the_integrator_stays_in_its_cube_with_its_portals():
    cam = _flying([0.2, 0.1, -0.3], EAST, limit=3, reach=0.5)
    cam.controls = flight.Controls(throttle=1.0, level=False)
    s = _view(**{"camera.1": cam})
    rng = np.random.default_rng(11)
    shown = 0
    for i in range(4000):
        if i % 90 == 0:
            cam.controls.roll, cam.controls.pitch, cam.controls.yaw = rng.uniform(-1, 1, 3)
        s.integrate(1 / 60)
        p = cam.flight.p
        assert np.all(np.abs(p) <= 1.0 + 1e-12)
        assert np.allclose(cam.pose.position[:3], cam.sandbox.to_world(p))
        want = portals(p, cam.sandbox.radius, 0.5, 3)
        assert cam.portals == tuple(want)
        assert len(cam.portal_views) == len(cam.portals)
        for port, view in zip(cam.portals, cam.portal_views, strict=True):
            assert np.allclose(view.pose.position[:3],
                               cam.pose.position[:3] + np.asarray(port.shift))
            assert view.fov == cam.fov and np.array_equal(view.pose.ql, cam.pose.ql)
        shown += bool(cam.portals)
    assert shown > 100


def test_endless_or_flight_off_clears_the_portals():
    cam = _flying([0.95, 0.0, 0.0], EAST)
    assert cam.portals
    cam.endless_mode(False)
    assert cam.portals == () and cam.portal_views == ()
    cam.endless_mode(True)
    assert cam.portals
    cam.fly_mode(False)
    assert cam.portals == () and cam.portal_views == () and cam.flight is None


def test_a_portal_picture_keeps_the_frames_aspect_and_never_outgrows_it():
    assert picture_size((1920, 1080), 384) == (384, 216)
    assert picture_size((1080, 1920), 384) == (216, 384)
    assert picture_size((160, 100), 1024) == (160, 100)
    assert picture_size((160, 100), float("nan")) == (1, 1)


def test_the_pose_of_a_moved_camera_is_the_same_for_every_shape_but_a_fractal(ctx):
    r = Renderer(ctx)
    s = _view()
    assert not r.pose_reads_place(s, SHAPE)
    frac = next(i for i in range(len(geometry.SHAPES))
                if fractal.spec_of(i) is not None)
    s.nodes[SHAPE].form = frac
    assert r.pose_reads_place(s, SHAPE)
    a = CameraState(pose=Pose(np.array([0.5, 0.0, 4.0]), np.array(NORTH), np.array(NORTH)))
    b = CameraState(pose=Pose(np.array([-5.5, 1.0, 4.0]), np.array(NORTH), np.array(NORTH)))
    s.nodes[SHAPE].form = TESSERACT
    pa = r.pose_shape(s, *SIZE, 1.0, 2.0, a)
    pb = r.pose_shape(s, *SIZE, 1.0, 2.0, b)
    assert np.array_equal(pa.lverts, pb.lverts)
