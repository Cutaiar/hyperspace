"""What the renderer draws: each node at its world pose, its pose composed with
the world's offset, and no offset is the pose alone byte for byte."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.turns import turned

from hyperspace import app
from hyperspace import geometry as G
from hyperspace import world as W
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from world._2 import home, placed

from ._1 import _rot3

RNG = np.random.default_rng(59)


def _draw(ctx, s, world=None, w=600, h=400):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.world = world
    tex = ctx.texture((w, h), 4)
    dep = ctx.depth_texture((w, h))
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    try:
        r.draw_shape(s, w, h, t_now=0.0)
        assert ctx.error == "GL_NO_ERROR"
        return fbo.read(components=4), r._scene_mats
    finally:
        for res in (fbo, tex, dep):
            res.release()


def _view(**kw) -> ViewState:
    s = ViewState(nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.1, 0.2, 0.4, 0.5, 0.6], yaw=0.4,
                                              pitch=0.2, faces=True, lines=True, points=True)})
    shape = shape_of(s)
    for k, v in turned(kw).items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s


def test_the_world_places_the_shape_node_at_its_pose_with_y_up():
    w = W.World.default()
    sh = ShapeState.at(zoom=1.5, pan=[0.25, -0.5], yaw=0.3)
    h = NS(world=w, view=NS(nodes={SHAPE: sh}), renderer=NS(hands_devices=None))
    app._step_world(h, 1 / 60)
    got = w["shape.1"].home
    assert got is sh.pose and w["shape.1"].kind == "shape"
    assert got.scale == 1.5 and np.allclose(got.position, (0.25, 0.5, 0.0, 0.0))
    want = np.eye(4)
    want[0, 0] = want[1, 1] = want[2, 2] = 1.5
    want[:3, 3] = (0.25, 0.5, 0.0)
    assert np.array_equal(G.posed_model(got), want)    # the turn is the CPU's
    app._step_world(NS(world=None), 1 / 60)          # no world: nothing to do


def test_the_pose_drawn_is_home_then_offset():
    w = placed()
    w.home("shape.1", home(2.0, (0.5, 0.25)))
    q = W.qexp([0.0, 0.0, 0.3])
    w["shape.1"].offset = W.Pose.turn3(q, (0.1, 0.0, 0.0))
    pts = RNG.normal(size=(6, 3))
    want = (np.c_[pts, np.ones(6)] @ (home(2.0, (0.5, 0.25)).model3()
                                      @ w["shape.1"].offset.model3()).T)[:, :3]
    assert np.allclose(w.pose("shape.1").apply(pts)[:, :3], want)


def test_no_offset_is_the_poses_scale_and_position_exactly():
    for zoom, pan, yaw in ((1.0, (0.0, 0.0), 0.0), (2.3, (0.7, -1.1), 0.8)):
        old = np.eye(4)
        old[0, 0] = old[1, 1] = old[2, 2] = zoom
        old[0, 3], old[1, 3] = pan[0], -pan[1]
        assert np.array_equal(G.posed_model(home(zoom, pan, yaw)), old)
        assert np.array_equal(G.posed_model(home(zoom, pan, yaw), None), old)
    assert placed().offset("shape.1").is_identity()
    assert W.aligned(placed().offset("shape.1"), W.qexp([0.0, 0.8, 0.0])) is None


def test_the_offset_acts_in_the_turned_poses_frame_and_the_draw_is_that_pose():
    """The renderer turns the points by the pose's turn on the CPU and
    composes the rest on the GPU (`posed_model` with the offset `aligned`):
    together, exactly the world's pose, home ∘ offset."""
    at = home(1.3, (0.4, -0.2), yaw=0.7, pitch=-0.3)
    w = placed(at)
    w["shape.1"].offset = W.Pose.turn3(W.qexp([0.3, 0.1, -0.2]), (0.3, 0.0, 0.1), 1.2)
    pts = RNG.normal(size=(5, 3))
    turned = pts @ W.rot3(at.ql).T
    model = G.posed_model(at, W.aligned(w.offset("shape.1"), at.ql))
    drawn = (np.c_[turned, np.ones(5)] @ model.T)[:, :3]
    assert np.allclose(drawn, w.placed("shape.1", at).apply(pts)[:, :3])
    # an offset along x moves the shape along its own turned x
    w["shape.1"].offset = W.Pose((0.3, 0.0, 0.0))
    moved = w.placed("shape.1", at).position[:3] - at.position[:3]
    assert np.allclose(moved, at.scale * W.rot3(at.ql) @ (0.3, 0.0, 0.0))
    back = W.unaligned(W.aligned(w["shape.1"].offset, at.ql), at.ql)
    assert np.allclose(back.position, w["shape.1"].offset.position)


def test_a_turned_offset_turns_each_vertex_about_the_shapes_own_centre():
    """On the CPU, as the shader does it (`eye_project`): a turn of the offset
    turns the shape about its own centre, then the home places it."""
    V = G.geom(3)["V"]
    q = W.qexp([0.2, -0.4, 0.3])
    off = W.Pose.turn3(q, (0.3, -0.2, 0.5))
    zoom, pan = 1.4, (0.6, 0.2)
    got = G.eye_project(V, [0.1] * 6, 0.3, 0.2, place=home(zoom, pan), offset=off.model3())
    P, _, _ = G.model_points(V, [0.1] * 6, 0.3, 0.2)
    moved = (P @ _rot3(q).T + (0.3, -0.2, 0.5)) * zoom + (pan[0], -pan[1], 0.0)
    mvp = G.eye_matrix(1200, 800)
    c = np.c_[moved, np.ones(len(moved))] @ mvp.T
    assert np.allclose(got[0], 600 + c[:, 0] / c[:, 3] * 600)
    assert np.allclose(got[1], 400 - c[:, 1] / c[:, 3] * 400)

    # the depth cue: turned with a 3D shape, a 4D shape's w left alone
    q = W.qexp([0.0, 1.3, 0.0])
    off = W.Pose.turn3(q).model3()
    three = next(i for i in range(len(G.SHAPES)) if G.is_3d(i) and "layers" not in G.geom(i))
    P, _, pd = G.shape_model(three, G.angles_spin([0.0] * 6), G.turn_matrix(0.3, 0.2))
    assert np.allclose(pd, P[:, 2])
    assert np.allclose(G.turned_depth(three, P, pd, off), (P @ W.rot3(q).T)[:, 2])
    four = next(i for i in range(len(G.SHAPES)) if not G.is_3d(i) and "layers" not in G.geom(i))
    P4, _, pd4 = G.shape_model(four, G.angles_spin([0.1] * 6), G.turn_matrix(0.3, 0.2))
    assert np.array_equal(G.turned_depth(four, P4, pd4, off), pd4)


@pytest.mark.slow
@pytest.mark.parametrize("kw", [{}, {"instances": 7, "zoom": 0.6},
                                {"instances": 9, "inst_fit": True}])
def test_the_default_world_draws_every_frame_byte_for_byte_as_none(ctx, kw):
    none = _draw(ctx, _view(**kw))
    assert _draw(ctx, _view(**kw), placed()) == none


@pytest.mark.slow
def test_an_offset_moved_in_x_and_y_is_a_pan(ctx):
    """At zoom 1 an offset's x and y are a pan's (y the other way up): the
    same matrix, the same frame, to the byte."""
    w = placed()
    w["shape.1"].offset = W.Pose((0.5, 0.25, 0.0))
    moved = _draw(ctx, _view(yaw=0.0, pitch=0.0), w)
    panned = _draw(ctx, _view(yaw=0.0, pitch=0.0, pan=[0.5, -0.25]))
    assert moved == panned
    assert moved != _draw(ctx, _view(yaw=0.0, pitch=0.0))


@pytest.mark.slow
def test_an_offset_turn_and_z_reach_the_frame_and_the_cull(ctx):
    w = placed()
    w["shape.1"].offset = W.Pose.turn3(W.qexp([0.0, 0.6, 0.0]), (0.0, 0.0, 0.4))
    v = _view()
    img, mats = _draw(ctx, v, w)
    model = np.frombuffer(mats[1], dtype="f4").reshape(4, 4).T
    at = shape_of(v).pose
    assert np.allclose(model, G.posed_model(at, W.aligned(w["shape.1"].offset, at.ql)),
                       atol=1e-6)
    assert img != _draw(ctx, _view())[0]
    # a field of copies with the offset turning it: a copy is kept when its
    # box, turned, is in view, so the turned field is drawn whole
    many = _view(instances=7, zoom=0.5)
    img2, _ = _draw(ctx, many, w)
    assert np.frombuffer(img2, dtype=np.uint8).reshape(400, 600, 4)[..., :3].any()
