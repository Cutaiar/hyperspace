"""The one camera, the depth cue, the 3D switch and the saved pose."""

import json
import math

import numpy as np
import pytest
from support.camera import GOLDEN, _draw, _view, golden_views

from hyperspace import geometry as G
from hyperspace import loadable
from hyperspace.geometry import SHAPES, geom, project
from hyperspace.render import render_offscreen
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from hyperspace.world import Pose as WPose

HEART = next(i for i, s in enumerate(G.SHAPES) if s.name == "Heart")
SIZES = ((1200, 800), (960, 600), (600, 960), (1920, 1080), (1000, 1000))
VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}


def _deck(shape: ShapeState) -> ViewState:
    """A deck whose shape is `shape`."""
    return ViewState(nodes={SHAPE: shape})


def worst_vertex_error(dtype) -> float:
    worst = 0.0
    for v in golden_views():
        for i in range(len(G.SHAPES)):
            V = G.geom(i)["V"]
            ang = G.view_angles(i, v["ang"])
            for w, h in (v["size"], *SIZES):
                px, py, _, _ = G.project_h(V, ang, v["yaw"], v["pitch"], w=w, h=h)
                ex, ey = G.eye_project(V, ang, v["yaw"], v["pitch"], w=w, h=h, dtype=dtype)
                worst = max(worst, float(np.abs(ex - px).max()), float(np.abs(ey - py).max()))
    return worst


@pytest.mark.slow
def test_each_point_is_drawn_where_the_projection_puts_it(ctx):
    # the tesseract's golden view: a lit pixel near every projected vertex
    ref = json.loads((GOLDEN / "03-tesseract.json").read_text())
    view = ref["views"][1]
    s = ShapeState.at(form=3, ang=list(view["ang"]), yaw=view["yaw"], pitch=view["pitch"])
    w, h = ref["viewport"]["width"], ref["viewport"]["height"]
    img = render_offscreen(_deck(s), w, h, ctx=ctx)
    g = geom(3)
    px, py, _ = project(g["V"], view["ang"], view["yaw"], view["pitch"], w=w, h=h)
    for x, y in zip(px, py):
        xi, yi = round(x), round(y)
        patch = img[max(yi - 3, 0) : yi + 4, max(xi - 3, 0) : xi + 4]
        assert patch.max() > 40, f"nothing rendered near projected vertex ({xi},{yi})"

    # the 5-cell's five points alone: the pixel under each vertex's
    # project_h position is lit red
    w, h = 600, 400
    s = _view()
    V = G.geom(0)["V"]
    sh = shape_of(s)
    px, py, _, _ = G.project_h(V, sh.ang, sh.yaw, sh.pitch, w=w, h=h)
    img, _ = _draw(ctx, s, w, h)
    for x, y in zip(px, py):
        r, g, _, _ = img[int(y), int(x)]
        assert r > 40 and r > 2 * g, (x, y, img[int(y), int(x)])   # a far point is dim
    # panned a unit right and zoomed: where eye_project puts each one, the
    # shape moved in the world and seen in perspective
    img, _ = _draw(ctx, _view(pan=[1.0, 0.0], zoom=1.3), w, h)
    ex, ey = G.eye_project(V, sh.ang, sh.yaw, sh.pitch, w=w, h=h,
                            place=WPose((1.0, 0.0, 0.0), scale=1.3))
    assert not np.allclose(ex - px, ex[0] - px[0])     # not a 2D shift
    for x, y in zip(ex, ey):
        assert img[int(y), int(x)][0] > 40, (x, y)


@pytest.mark.parametrize("i", range(len(G.SHAPES)), ids=lambda i: G.SHAPES[i])
def test_project_is_project_h_without_the_divisor(i):
    """The parity oracle and the renderer's transform are one function:
    equal to the bit on every shape, not just on the traces."""
    g = G.geom(i)
    ang, yaw, pitch = [0.3, 0.1, 0.7, 0.2, 0.5, 0.9], 0.4, -0.2
    px, py, pd = G.project(g["V"], ang, yaw, pitch, d4=3.1, w=1000, h=700)
    hx, hy, hd, wc = G.project_h(g["V"], ang, yaw, pitch, d4=3.1, w=1000, h=700)
    assert np.array_equal(px, hx) and np.array_equal(py, hy) and np.array_equal(pd, hd)
    assert wc.shape == pd.shape and np.all(wc > 0)


def test_the_default_eye_lands_every_vertex_within_half_a_pixel_of_project_h():
    """Every shape at the three golden views, at the traces' 1200x800 and
    five other sizes: the matrix path in float64 is project_h to a
    millionth of a pixel, and in float32 (the vertex shader's arithmetic)
    well inside half a logical pixel."""
    assert worst_vertex_error(np.float64) < 1e-6
    assert worst_vertex_error(np.float32) < 0.5 * 1e-2      # 1/100 of the bar


@pytest.mark.slow
def test_zoom_scales_about_the_world_origin_and_pan_moves_in_world_units(ctx):
    """shape.1.scale / camera.pan are the shape's world transform: the
    origin goes where the pan puts it, pan.y positive is down the screen,
    and a vertex at depth 0 lands zoom x as far out."""
    V = np.array([[0.0, 0.0, 0.0, 0.0], [1.0, 0.0, 0.0, 0.0]])
    w, h = 960, 600
    unit = G.px_per_unit(w, h)
    px, py = G.eye_project(V, [0.0] * 6, 0.0, 0.0, w=w, h=h, place=WPose((1.0, -0.5, 0.0)))
    assert (px[0], py[0]) == pytest.approx((w / 2 + unit, h / 2 + 0.5 * unit))
    px, py = G.eye_project(V, [0.0] * 6, 0.0, 0.0, w=w, h=h, place=WPose(scale=0.5))
    assert px[1] - w / 2 == pytest.approx(0.5 * unit) and py[1] == pytest.approx(h / 2)
    # the zoom is in the world, not on the picture: a deep vertex is seen
    # in perspective at its scaled depth
    D = np.array([[1.0, 0.0, 0.5, 0.0]])          # a vertex toward the eye
    old_x, _, _, _ = G.project_h(D, [0.0] * 6, 0.0, 0.0, w=w, h=h)
    new_x, _ = G.eye_project(D, [0.0] * 6, 0.0, 0.0, w=w, h=h, place=WPose(scale=2.0))
    assert abs((new_x[0] - w / 2) - 2.0 * (old_x[0] - w / 2)) > 10.0

    base = render_offscreen(_deck(ShapeState(form=3, ang=list(VIEW["ang"]))), 600, 400, ctx=ctx)
    # pan is in world units: 150 px at 600x400 through the default eye
    # (min(w, h)*SCALE = 120 px a unit at the origin)
    panned = render_offscreen(
        _deck(ShapeState.at(form=3, ang=list(VIEW["ang"]), pan=[150.0 / 120.0,
                                                                0.0])), 600, 400, ctx=ctx
    )
    # panning right moves the lit centroid right by ~the pan distance
    ys, xs = np.nonzero(base.max(axis=2) > 8)
    ys2, xs2 = np.nonzero(panned.max(axis=2) > 8)
    assert abs((xs2.mean() - xs.mean()) - 150) < 4
    assert abs(ys2.mean() - ys.mean()) < 4


@pytest.mark.slow
def test_a_3d_shape_cues_depth_toward_the_camera_however_the_camera_turns():
    # the cue is the depth the 3D divide reads, camera included: a camera
    # yawed half round draws what the shape turned half round in XZ draws.
    def frame(ang, yaw=0.0):
        s = ShapeState(form=HEART, playing=False)
        s.ang, s.yaw = list(ang), yaw
        return render_offscreen(_deck(s), 96, 96).astype(int)

    turned = frame([0.0, math.pi, 0.0, 0.0, 0.0, 0.0])
    assert np.abs(turned - frame([0.0] * 6, yaw=math.pi)).mean() < 0.1
    V = G.geom(HEART)["V"]
    assert np.array_equal(G.view_depth(V, [0.0] * 6, 0.0, 0.0), V[:, 2])   # at rest: z


@pytest.mark.slow
@pytest.mark.parametrize("name,ang", [("Flow mark", [0.0] * 6),
                                      ("Orbit", [0.0, 0.0, math.pi / 2, 0.0, 0.0, 0.0])])
def test_a_shape_flat_toward_the_eye_draws_at_full_weight(ctx, name, ang):
    # the Flow mark at rest and the Orbit stood face-on have no depth toward
    # the eye; the depth cue's floor (render.DEPTH_FLOOR) draws them as
    # bright as a shape's nearest edge, not at the cue's dimmest
    i = next(k for k, s in enumerate(SHAPES) if s.name == name)
    img = render_offscreen(_deck(ShapeState(form=i, ang=list(ang))), w=600, h=400, ctx=ctx)
    assert img.max() >= 200


@pytest.mark.slow
def test_the_depth_floor_leaves_a_deep_shape_as_it_was(ctx, monkeypatch):
    # a shape deeper than the floor at this pose draws the same with the
    # floor at 0, byte for byte: only near-flat moments are touched
    from hyperspace import render
    s = ShapeState.at(form=3, **VIEW)                   # the tesseract, deep at any pose
    with_floor = render_offscreen(_deck(s), w=300, h=200, ctx=ctx)
    monkeypatch.setattr(render, "DEPTH_FLOOR", 0.0)
    assert np.array_equal(render_offscreen(_deck(s), w=300, h=200, ctx=ctx), with_floor)


@pytest.mark.parametrize("plane", range(6))
def test_a_loaded_pose_turns_on_as_the_saved_shape_did(plane):
    """An angle past pi/2 on any plane (cos < 0) saves as that plane's own
    fold, not another Euler branch of the same matrix, so after a load the
    integrator turns every plane the way it turned: save, load, one frame
    draws what the unloaded shape draws a frame on."""
    shape = next(i for i in range(len(G.SHAPES)) if not G.is_3d(i) and not G.SHAPES[i].layers)
    ang = [0.1] * 6
    ang[plane] = 2.0
    v = ShapeState(form=shape, ang=list(ang), planes=[True] * 6)
    w = ShapeState(form=shape, planes=[True] * 6)
    w.set_angles([loadable.pose_angle(a) for a in v.angles()])
    assert w.ang == pytest.approx(ang, abs=1e-6)
    for s in (v, w):
        s.integrate(0.25)
    a = G.shape_view(shape, v.ang, 0.0, 0.0, flat=v.held, body=v.body)[:2]
    b = G.shape_view(shape, w.ang, 0.0, 0.0, flat=w.held, body=w.body)[:2]
    assert all(np.allclose(x, y, atol=1e-2) for x, y in zip(a, b))


def test_a_saved_pose_reads_back_to_the_same_shape():
    """`geometry.pose_angles` is `rot_matrix`'s inverse on SO(4): any six
    angles, and any rotation at all, read back to the same matrix. Then
    `ShapeState.angles` folds `body` into six angles and `set_angles` lands them
    with no body and the switch not holding: the shape is drawn where it
    was both before the next `integrate` and after it, for 4D shapes and
    3D ones, the switch either way."""
    rng = np.random.default_rng(43)
    for _ in range(300):
        R = G.rot_matrix(rng.uniform(-math.pi, math.pi, 6))
        assert np.allclose(G.rot_matrix(G.pose_angles(R)), R, atol=1e-12)
    for _ in range(300):
        q, r = np.linalg.qr(rng.normal(size=(4, 4)))
        q = q @ np.diag(np.sign(np.diag(r)))
        if np.linalg.det(q) < 0:
            q[:, 0] *= -1
        assert np.allclose(G.rot_matrix(G.pose_angles(q)), q, atol=1e-12)
    assert G.pose_angles(np.eye(4)) == [0.0] * 6
    assert all(math.copysign(1.0, a) > 0 for a in G.pose_angles(np.eye(4)))   # no -0.0

    four = [i for i in range(len(G.SHAPES)) if not G.is_3d(i)][:3]
    three = [i for i in range(len(G.SHAPES)) if G.is_3d(i)][:2]
    rng = np.random.default_rng(7)
    for three_d in (False, True):
        for i in four + three:
            v = ShapeState(form=i, ang=list(rng.uniform(-3, 3, 6)), planes=[True] * 6)
            v.integrate(0.3)
            v.three_d = three_d
            v.integrate(0.5)
            v.integrate(0.2)
            want = G.shape_view(i, v.ang, 0.1, 0.2, flat=v.held, body=v.body)[:2]
            pose = v.angles()
            assert all(-math.pi <= a <= math.pi for a in pose)
            w = ShapeState(form=i, three_d=three_d)
            w.set_angles(pose)
            assert w.body is None and not w.held
            got = G.shape_view(i, w.ang, 0.1, 0.2, flat=w.held, body=w.body)[:2]
            assert all(np.allclose(a, b, atol=1e-9) for a, b in zip(got, want)), i
            w.playing = False
            w.integrate(0.0)
            assert w.held == three_d
            got = G.shape_view(i, w.ang, 0.1, 0.2, flat=w.held, body=w.body)[:2]
            assert all(np.allclose(a, b, atol=1e-9) for a, b in zip(got, want)), i


def test_rate_multiplies_the_integrator():
    view = ViewState()
    shape_of(view).planes = [True] + [False] * 5
    shape_of(view).ang = [0.0] * 6
    shape_of(view).rate[0] = 2.0
    view.integrate(0.1)
    doubled = shape_of(view).ang[0]
    shape_of(view).ang = [0.0] * 6
    shape_of(view).rate[0] = 1.0
    view.integrate(0.1)
    assert doubled == pytest.approx(2 * shape_of(view).ang[0])
    shape_of(view).rate[0] = -1.0
    shape_of(view).ang = [0.0] * 6
    view.integrate(0.1)
    assert shape_of(view).ang[0] < 0


def _drawn(s):
    """Where the renderer puts the tesseract's corners for view s."""
    px, py, pd, _ = G.shape_view(3, s.ang, s.yaw, s.pitch, d4=s.depth4,
                                 flat=s.held, body=s.body)
    return np.stack([px, py, pd], axis=1)


def test_the_3d_switch_holds_the_pose_and_turns_it_rigidly():
    s = ShapeState(form=3, planes=[True] * 6, speed=1.0)
    s.integrate(0.8)
    before = _drawn(s)
    s.three_d = True
    s.integrate(0.0)                                    # the frame it goes on
    assert s.held
    assert np.allclose(_drawn(s), before), "on: no jump"
    w, xyz = list(s.ang[3:6]), list(s.ang[:3])
    s.integrate(0.7)
    assert s.ang[3:6] == w and s.ang[:3] != xyz         # 3D planes on, W stopped
    held = _drawn(s)
    s.ang[3] += 1.0                                     # a route on a W angle
    assert np.allclose(_drawn(s), held), "while it holds, W moves nothing"
    s.three_d = False
    s.integrate(0.0)                                    # the frame it goes off
    assert not s.held
    assert np.allclose(_drawn(s), held), "off: no jump"
    s.integrate(0.5)
    assert s.ang[3:6] != w                              # the W planes go on

    # w is held: every corner keeps its w, so the 4D divide scales it by
    # the same factor whatever the 3D turn, and distances from the centre stay
    s = ShapeState(form=3, planes=[True] * 6, speed=1.0)
    s.integrate(0.9)
    s.three_d = True
    s.integrate(0.0)
    radii = lambda: np.linalg.norm(
        G.project3(G.geom(3)["V"] @ s.body.T, G.view_angles(3, s.ang, s.held)), axis=1)
    r0 = radii()
    w0 = (G.geom(3)["V"] @ s.body.T)[:, 3]
    for _ in range(3):
        s.integrate(0.6)
        assert np.allclose(radii(), r0)
        assert np.allclose((G.geom(3)["V"] @ s.body.T)[:, 3], w0)


def test_the_shapes_placement_is_its_pose():
    """`shape.1.scale`, `.position.*`, `.yaw` and `.pitch` read and write the
    shape's `world.Pose`: its scale, its position (y up: the param's y
    negated) and its orientation, the turn `geometry._camera` makes; a value
    set reads back the same, and an orientation set on the pose reads back as
    its angles."""
    s = ShapeState()
    s.zoom, s.pan, s.yaw, s.pitch = 1.7, [0.25, -0.5], 0.3, -1.2
    assert (s.zoom, s.pan, s.yaw, s.pitch) == (1.7, [0.25, -0.5], 0.3, -1.2)
    assert s.pose.scale == 1.7 and np.array_equal(s.pose.position, [0.25, 0.5, 0.0, 0.0])
    assert np.allclose(s.pose.rotation4()[:3, :3], G.turn_matrix(0.3, -1.2), atol=1e-12)
    t = ShapeState(pose=s.pose)
    assert (t.yaw, t.pitch) == pytest.approx((0.3, -1.2), abs=1e-12)
    s.zoom = 0.5                                      # a new scale keeps the turn's angles
    assert (s.yaw, s.pitch) == (0.3, -1.2)
