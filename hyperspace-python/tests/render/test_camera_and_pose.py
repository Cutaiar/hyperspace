"""The one camera, the depth cue, the 3D switch and the saved pose."""

import json
import math

import numpy as np
import pytest
from support.camera import GOLDEN, _draw, _view, golden_views

from hyperspace import geometry as G
from hyperspace import loadable
from hyperspace import world as W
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
            ang = G.drawn_angles(i, v["ang"])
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
    sh, v0 = shape_of(s), golden_views()[0]
    px, py, _, _ = G.project_h(V, sh.ang, v0["yaw"], v0["pitch"], w=w, h=h)
    img, _ = _draw(ctx, s, w, h)
    for x, y in zip(px, py):
        r, g, _, _ = img[int(y), int(x)]
        assert r > 40 and r > 2 * g, (x, y, img[int(y), int(x)])   # a far point is dim
    # panned a unit right and zoomed: where eye_project puts each one, the
    # shape moved in the world and seen in perspective
    img, _ = _draw(ctx, _view(pan=[1.0, 0.0], zoom=1.3), w, h)
    ex, ey = G.eye_project(V, sh.ang, v0["yaw"], v0["pitch"], w=w, h=h,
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

    base = render_offscreen(_deck(ShapeState.at(form=3, ang=list(VIEW["ang"]))), 600, 400, ctx=ctx)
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
        s.ang, s.orientation = list(ang), [0.0, yaw, 0.0]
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
    img = render_offscreen(_deck(ShapeState.at(form=i, ang=list(ang))), w=600, h=400, ctx=ctx)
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


def test_one_plane_alone_turns_by_its_angle():
    """Each plane's turn as a quaternion pair is `rot_matrix` of that plane
    alone, and the integrator turning one plane draws it at its phase."""
    for p in range(6):
        ang = [0.0] * 6
        ang[p] = 0.83
        assert np.allclose(W.pair_matrix(W.plane_turn(ang)), G.rot_matrix(ang), atol=1e-12)
        s = ShapeState(form=3, planes=[q == p for q in range(6)], speed=1.0)
        for _ in range(7):
            s.integrate(0.1)
        assert np.allclose(s.spin_matrix(), G.rot_matrix(s.ang), atol=1e-12)


def test_several_planes_turn_as_one_steady_rotation():
    """The spin is the exponential of the plane rates' bivector: two frames
    of dt are one frame of 2·dt, and the turn after t is the plane rates × t
    turned at once (`world.plane_turn`), whatever planes are on."""
    s = ShapeState(form=3, planes=[True] * 6, speed=1.0, rate=[1.0, -0.5, 2.0, 0.7, 1.3, -1.1])
    t = ShapeState(form=3, planes=[True] * 6, speed=1.0, rate=list(s.rate))
    for _ in range(4):
        s.integrate(0.05)
    t.integrate(0.2)
    assert np.allclose(s.spin_matrix(), t.spin_matrix(), atol=1e-12)
    rates = [0.2 * G.RATE[p] * s.rate[p] for p in range(6)]
    assert np.allclose(s.spin_matrix(), W.pair_matrix(W.plane_turn(rates)), atol=1e-12)


def test_a_phase_written_turns_the_spin_on_its_plane():
    """A phase param reads the plane's phase and a write turns the spin on
    that plane by the difference: the angles set plane by plane from rest
    are `rot_matrix` of them."""
    s = ShapeState(form=3)
    ang = [0.3, -0.7, 1.1, 0.5, -0.9, 1.3]
    for p, a in enumerate(ang):
        s.set_phase(p, a)
    assert np.allclose(s.spin_matrix(), G.rot_matrix(ang), atol=1e-12)
    assert s.ang == pytest.approx(ang)
    s.set_phase(0, 0.3 + 2 * math.pi)                # a whole turn more: the same turn
    assert np.allclose(s.spin_matrix(), G.rot_matrix(ang), atol=1e-12)


def test_a_phase_wrapping_from_pi_to_minus_pi_moves_no_fractional_part():
    """A modulated phase that crosses ±π turns nothing at any fraction of the
    turn (a compound shape's layers), and −π written reads back −π."""
    s = ShapeState(form=3)
    s.set_phase(0, math.pi - 0.01)
    s.set_phase(0, math.pi)
    half = s.spin_of(0.5)
    s.set_phase(0, -math.pi)
    assert math.remainder(s.phase(0), 2 * math.pi) == pytest.approx(-math.pi)
    for a, b in zip(s.spin_of(0.5), half):
        assert np.allclose(a, b, atol=1e-12)
    s.set_phase(0, -math.pi + 0.01)
    assert s.offsets[0] == pytest.approx(math.pi + 0.01)


def test_a_saved_spin_loads_to_the_same_turn():
    """A save writes the pair the shape is drawn at (`saved_spin`) and a
    load sets it (`set_spin`): the shape is drawn where it was, before the
    next frame and after it, 4D shapes and 3D ones, the 3D switch either way."""
    four = [i for i in range(len(G.SHAPES)) if not G.is_3d(i) and not G.SHAPES[i].layers][:3]
    three = [i for i in range(len(G.SHAPES)) if G.is_3d(i) and not G.SHAPES[i].layers][:2]
    rng = np.random.default_rng(7)
    for three_d in (False, True):
        for i in four + three:
            v = ShapeState(form=i, planes=[True] * 6)
            v.ang = list(rng.uniform(-3, 3, 6))
            v.integrate(0.3)
            v.three_d = three_d
            v.integrate(0.5)
            want = G.shape_screen(i, v.spin_matrix, v.turn(), d4=v.depth4)[:2]
            ql, qr = ([loadable.spin_number(x) for x in q] for q in v.saved_spin())
            w = ShapeState(form=i, planes=[True] * 6, three_d=three_d)
            w.set_spin(ql, qr)
            got = G.shape_screen(i, w.spin_matrix, w.turn(), d4=w.depth4)[:2]
            assert all(np.allclose(a, b, atol=1e-5) for a, b in zip(got, want)), i
            v.integrate(0.2)
            w.integrate(0.2)
            want = G.shape_screen(i, v.spin_matrix, v.turn(), d4=v.depth4)[:2]
            got = G.shape_screen(i, w.spin_matrix, w.turn(), d4=w.depth4)[:2]
            assert all(np.allclose(a, b, atol=1e-5) for a, b in zip(got, want)), i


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
    px, py, pd, _ = G.shape_screen(3, s.spin_matrix, s.turn(), d4=s.depth4)
    return np.stack([px, py, pd], axis=1)


def test_the_3d_switch_holds_w_and_turns_the_shape_rigidly():
    """With the 3D switch on only XY, XZ and YZ turn the spin, qL and qR
    alike: every corner keeps its w, so the 4D divide scales it by the same
    factor whatever the 3D turn and its distance from the centre stays; a
    W plane's phase written moves nothing; going on or off moves nothing."""
    s = ShapeState(form=3, planes=[True] * 6, speed=1.0)
    s.integrate(0.9)
    before = _drawn(s)
    s.three_d = True
    assert np.allclose(_drawn(s), before), "on: no jump"
    V = G.geom(3)["V"]
    w0 = (V @ s.spin_matrix().T)[:, 3]
    r0 = np.linalg.norm(G.project3(V @ s.spin_matrix().T, [0.0] * 6), axis=1)
    w_phases = list(s.ang[3:6])
    for _ in range(3):
        s.integrate(0.6)
        assert np.allclose((V @ s.spin_matrix().T)[:, 3], w0)
        assert np.allclose(np.linalg.norm(G.project3(V @ s.spin_matrix().T, [0.0] * 6), axis=1),
                           r0)
    assert s.ang[3:6] == w_phases                         # the W planes stopped
    held = _drawn(s)
    s.ang[3] += 1.0                                     # a route on a W phase
    assert np.allclose(_drawn(s), held), "while it holds, W moves nothing"
    s.three_d = False
    assert np.allclose(_drawn(s), held), "off: no jump"
    s.integrate(0.5)
    assert not np.allclose((V @ s.spin_matrix().T)[:, 3], w0)   # the W planes go on


def test_the_shapes_placement_is_its_pose():
    """`shape.1.scale`, `.position.*` and `.orientation.*` read and write the
    shape's `world.Pose`: its scale, its position (y up: the param's y
    negated) and its orientation, a rotation vector; a value set reads back
    the same, and a turn yaw about y then pitch about x is `turn_matrix`'s."""
    s = ShapeState()
    s.zoom, s.pan, s.depth, s.orientation = 1.7, [0.25, -0.5], 0.75, [0.1, 0.3, -1.2]
    assert (s.zoom, s.pan, s.depth, s.orientation) == (1.7, [0.25, -0.5], 0.75, [0.1, 0.3, -1.2])
    assert s.pose.scale == 1.7 and np.array_equal(s.pose.position, [0.25, 0.5, 0.75, 0.0])
    assert np.allclose(s.pose.rotation4()[:3, :3], W.rot3(W.qexp([0.1, 0.3, -1.2])), atol=1e-12)
    t = ShapeState(pose=s.pose)
    assert t.orientation == pytest.approx([0.1, 0.3, -1.2], abs=1e-12)
    s.zoom = 0.5                                      # a new scale keeps the turn as written
    assert s.orientation == [0.1, 0.3, -1.2]
    u = ShapeState.at(yaw=0.3, pitch=-1.2)
    assert np.allclose(u.turn(), G.turn_matrix(0.3, -1.2), atol=1e-12)
