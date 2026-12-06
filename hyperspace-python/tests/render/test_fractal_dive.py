"""Diving a fractal: re-roots, the endless dive and the wheel, with no jump."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace import app, fractal, geometry, shapeframe
from hyperspace import world as W
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.params import build_registry
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of

EVERY = pytest.mark.parametrize("name", list(fractal.FRACTALS))
BOTH = pytest.mark.parametrize("name", ["Menger sponge", "Sierpinski 5-cell"])
WD, HT = 960, 540

OFFSETS = {
    "none": W.Pose(),
    "moved": W.Pose.turn3(W.qexp([0.0, 0.0, 0.0]), (0.3, -0.1, 0.0)),
    "turned": W.Pose.turn3(W.qexp([0.3, 0.9, -0.2])),
    "turned and moved in depth": W.Pose.turn3(W.qexp([0.2, 0.5, -0.3]), (0.2, -0.1, 0.3)),
}


def _deck(shape: ShapeState) -> ViewState:
    """A deck whose shape is `shape`."""
    return ViewState(nodes={SHAPE: shape})



def _view(name: str, spin: bool = False, **kw) -> ShapeState:
    s = ShapeState.at(form=geometry.shape_index(name), yaw=0.45, pitch=0.3, zoom=1.3)
    s.ang = [0.3, 0.7, 1.1, 0.2, 0.0, 0.1]
    s.playing = spin
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def _zoomed_view(zoom: float = 1.0, name: str = "Sierpinski tetrahedron") -> ShapeState:
    s = ShapeState.at(form=geometry.shape_index(name), zoom=zoom)
    s.ang = [0.3, 0.7, 1.1, 0.0, 0.0, 0.0]
    s.orientation = ShapeState.at(yaw=0.4, pitch=0.25).orientation
    return s


def _reg(s: ViewState):
    chain = Analyzer(Analyser())
    return build_registry(_deck(s), Control(chain), SimpleNamespace(chain=chain))


def _world(s: ViewState) -> np.ndarray:
    """Where the frame's points are in the world, each rounded to a key."""
    _, P, _, _ = fractal.frame(fractal.spec_of(s.form), s, WD, HT)
    q = max(s.zoom, 1e-3) * P + np.array([s.pan[0], -s.pan[1], 0.0])
    return np.unique(np.round(q, 6), axis=0)


def _p(s) -> np.ndarray:
    return np.array([s.pan[0], -s.pan[1], s.dive.z, s.dive.w])


def _rooted(spec, x: np.ndarray, was: list[int], now: list[int]) -> np.ndarray:
    """Points `x` in the frame of the cell `was` roots, in the frame of `now`'s."""
    r = spec.ratio
    n = 0
    while n < min(len(was), len(now)) and was[n] == now[n]:
        n += 1
    for k in reversed(was[n:]):                      # up to the common ancestor
        x = r * x + (1.0 - r) * spec.centres[k]
    for k in now[n:]:                                # and down
        x = (x - (1.0 - r) * spec.centres[k]) / r
    return x


def _q(s, x: np.ndarray) -> np.ndarray:
    """Where the view puts points `x` of its rooted cell (4D, before the
    divide: everything after it is a function of this)."""
    return max(float(s.zoom), 1e-3) * (x @ fractal.turn(s)) + _p(s)


def _under_middle(s) -> np.ndarray:
    return ((-_p(s)) / max(float(s.zoom), 1e-3)) @ fractal.turn(s).T


def _frame(s, dt: float) -> None:
    """A frame as the app runs it, with no world: the turn, the crossing, the
    dive and the re-root."""
    s.integrate(dt)
    app._space(SimpleNamespace(view=_deck(s), world=None), None)
    s.reroot(None, None, dt)


def _frame_reg(s, reg, dt: float) -> None:
    reg.apply()
    s.integrate(dt)
    app._space(SimpleNamespace(view=_deck(s), world=None), reg)
    s.reroot(reg, None, dt, sid="shape.1")


def _long_dive(name: str, levels: int, rate: float = 2.0, dt: float = 0.1,
               spin: bool = False, settle_after: int = 10) -> ShapeState:
    """A dive at `rate`: no re-root moves a point, the zoom stays in its band;
    holding a point ("point"), once settled it never leaves the middle; on
    the cell's middle ("cell"), that middle stays near the screen's."""
    held_point = fractal.SETTLE_ON == "point"
    s = _view(name, spin=spin, frac_dive=rate)
    spec = fractal.spec_of(s.form)
    held = None                                      # the point under the middle, once settled
    worst_jump = worst_drift = 0.0
    for _ in range(int(levels / (rate * dt)) + 1):
        s.integrate(dt)
        app._space(SimpleNamespace(view=_deck(s), world=None), None)
        # the dive and the zoom about the middle
        fractal.centre(s, None, None, dt)
        # the re-root on its own: every point where it was
        path = list(s.dive.path)
        x = _under_middle(s) + np.array([[0.0, 0, 0, 0], [0.2, -0.1, 0.05, 0],
                                         [-0.15, 0.1, 0.1, 0.03]])
        before = _q(s, x)
        fractal.step(s, None, None, 0.0)
        after = _q(s, _rooted(spec, x, path, s.dive.path))
        worst_jump = max(worst_jump, float(np.abs(after - before).max()) / s.zoom)
        assert np.all(np.isfinite(after)) and s.zoom < fractal.Z_IN
        if s.dive.path:
            assert s.zoom >= fractal.Z_IN * spec.ratio * fractal.Z_SLACK * 0.999
        # settled: the point under the middle stays there, or the rooted
        # cell's middle near the screen's
        if len(s.dive.path) >= settle_after and not held_point:
            # (steered in over each level: by its end, within under half the
            # cell's reach of the screen's middle)
            off_middle = np.linalg.norm(_p(s)[:3]) / s.zoom
            assert off_middle < fractal.OUTSIDE
            if s.zoom > 0.8 * fractal.Z_IN:
                assert off_middle < 0.45, off_middle
        if len(s.dive.path) >= settle_after and held_point:
            if held is not None:
                hx, hp = held
                worst_drift = max(worst_drift, float(np.abs(
                    _q(s, _rooted(spec, hx, hp, s.dive.path))).max()) / s.zoom)
            held = (_under_middle(s), list(s.dive.path))
    assert worst_jump < 1e-9, worst_jump
    # (a float holds a point on the fractal only so far, so the dive keeps
    # nudging it back on: well under a pixel a frame, 1e-4 of the zoom being
    # about a fiftieth of one at 1080 lines)
    assert worst_drift < 1e-4, worst_drift
    return s


def _host(name: str, pose) -> SimpleNamespace:
    s = _view(name, pan=[0.04, -0.03])
    wd = W.World.default()
    wd.sync({"shape.1": W.Pose()})
    wd.objects["shape.1"].offset = pose
    wd.box = (2.9, 1.65, 1.0)
    wd.sync({"shape.1": s.pose})
    return SimpleNamespace(view=_deck(s), world=wd)


def _grab_host(name: str, pose=None, **kw) -> SimpleNamespace:
    s = ShapeState.at(form=geometry.shape_index(name), yaw=0.4, pitch=0.25, pan=[0.04, -0.03])
    s.ang = [0.3, 0.7, 1.1, 0.2, 0.0, 0.1]
    for k, v in kw.items():
        setattr(s, k, v)
    wd = W.World.default()
    wd.sync({"shape.1": W.Pose()})
    if pose is not None:
        wd.objects["shape.1"].offset = pose
    wd.box = (2.9, 1.65, 1.0)                     # a 16:9 output through the default eye
    wd.sync({"shape.1": s.pose})
    return SimpleNamespace(view=_deck(s), world=wd)


def _drawn_off(h):
    return shapeframe.drawn_offset(shape_of(h.view), h.world, "shape.1")


def _drawn(h, x_top) -> np.ndarray:
    """Where points of the shape (its top frame) are drawn now."""
    s = shape_of(h.view)
    spec = fractal.spec_of(s.form)
    r = spec.ratio
    x = np.array(x_top, dtype=np.float64)
    for k in s.dive.path:
        x = (x - (1.0 - r) * spec.centres[k]) / r
    off = _drawn_off(h)
    P, _, _, _ = fractal.walk(spec, s, WD, HT, off).place(x)
    m = geometry.posed_model(s.pose, off)
    return P @ m[:3, :3].T + m[:3, 3]


def _app_frame(h) -> None:
    """The app's fractal steps of one frame, the world's step left out (no
    physics: nothing moves the offset but a crossing)."""
    app._space(h, None)
    app._reroot(h, None)
    if h.world.objects["shape.1"].bounded:
        h.world.sync({"shape.1": shape_of(h.view).pose})
    app._fly(h, None)


def _points(seed=3):
    rng = np.random.default_rng(seed)
    return np.c_[rng.uniform(-0.4, 0.4, (5, 3)), np.zeros(5)]


def test_a_crossing_out_goes_by_the_centred_pose(monkeypatch):
    """At the top, a turn since the last step (an orbit) moves the pan about
    the middle. Whether the view crosses out goes by that centred pose alone:
    where only the uncentred one would fit, the view stays inside."""
    s = _view("Menger sponge", zoom=1.0, pan=[0.2, 0.0])
    reg = _reg(s)
    h = SimpleNamespace(view=_deck(s), world=None)
    while not s.dive.inside:
        reg["shape.1.scale"].set(reg["shape.1.scale"].base * 1.03)
        _frame_reg(s, reg, 1 / 60)
    assert not s.dive.path and fractal.about_middle(s)
    r = s.orientation
    s.orientation = [r[0], r[1] + 0.2, r[2]]         # an orbit frame: the pivot is pending
    raw = list(s.pan)
    # the uncentred pose fits the box (wants out), the centred one does not
    monkeypatch.setattr(fractal, "wants_inside", lambda v, box, off=None: list(v.pan) != raw)
    app._space(h, reg)
    assert s.dive.inside


@pytest.mark.slow
@EVERY
def test_a_dive_reroots_without_moving_a_point_and_the_zoom_stays_under_z_in(name):
    # a re-root moves nothing in the world
    s = _zoomed_view(fractal.Z_IN * 1.01, name)
    f = fractal.spec_of(s.form)
    s.pan = [0.3, -0.2]
    before = _world(s)
    for depth in range(1, 6):
        s.reroot()
        assert len(s.dive.path) == depth and s.zoom < fractal.Z_IN
        after = _world(s)
        # (the top cell's own outline is all a deeper root may add or drop)
        both = {tuple(r) for r in before} & {tuple(r) for r in after}
        assert len(both) >= len(before) - len(f.V) and len(both) >= len(after) - len(f.V)
        s.zoom /= f.ratio
        fractal.centre(s)            # (the zoom about the middle, not a re-root)
        before = _world(s)

    # the zoom never runs out
    s = _zoomed_view(name=name)
    reg = _reg(s)
    for _ in range(600):
        reg["shape.1.scale"].scale(1.05)
        reg.apply()
        s.integrate(1 / 60)
        s.reroot(reg, sid="shape.1")
        assert s.zoom < fractal.Z_IN
        assert reg["shape.1.scale"].base == s.zoom
        assert max(abs(s.pan[0]), abs(s.pan[1])) < 11.0
    assert len(s.dive.path) > 20
    g, _, _, _ = fractal.frame(fractal.spec_of(s.form), s, WD, HT)
    assert 100 < g["m"] <= fractal.BUDGET + len(fractal.spec_of(s.form).E)

    # sixty levels in at a fixed rate: no jump, the zoom in its band, the cell centred
    s = _long_dive(name, 60)
    assert len(s.dive.path) >= 58


@pytest.mark.parametrize(("a", "b"), [("Menger sponge", "Sierpinski tetrahedron"),
                                      ("Sierpinski tetrahedron", "Sierpinski 5-cell")])
def test_a_fractal_switched_for_another_mid_dive_starts_at_its_top(a, b):
    """The path indexes the first fractal's cells: the second starts over
    instead of raising every frame."""
    h = _grab_host(a)
    for _ in range(40):
        shape_of(h.view).zoom *= 1.12
        _app_frame(h)
    assert len(shape_of(h.view).dive.path) >= 2
    shape_of(h.view).form = geometry.shape_index(b)
    shape_of(h.view).zoom = 1.0
    _app_frame(h)
    _app_frame(h)
    assert shape_of(h.view).dive.shape == shape_of(h.view).form and not shape_of(h.view).dive.path


@pytest.mark.parametrize("name", ["Menger sponge", "Sierpinski 5-cell", "Octahedron flake"])
def test_a_grabbed_view_dives_and_reroots_without_a_jump(name):
    """A moved and turned shape (the grip's offset) dived into by the
    rate: across its crossing into the space and every re-root after, every
    point is drawn where it was."""
    h = _host(name, W.Pose.turn3(W.qexp([0.2, 0.5, -0.3]), (0.2, -0.1, 0.3)))
    shape_of(h.view).frac_dive = 1.5
    X = _points()
    reroots = 0
    for _ in range(120):
        app._space(h, None)
        fractal.centre(shape_of(h.view), None, _drawn_off(h), 0.1)
        if h.world.objects["shape.1"].bounded:
            h.world.sync({"shape.1": shape_of(h.view).pose})
        before, path = _drawn(h, X), list(shape_of(h.view).dive.path)
        app._reroot(h, None)
        app._fly(h, None)
        reroots += shape_of(h.view).dive.path != path
        after = _drawn(h, X)
        scale = max(1.0, float(np.abs(before).max()))
        assert np.allclose(after, before, atol=1e-9 * scale), np.abs(after - before).max()
    assert shape_of(h.view).dive.inside and reroots >= 10


@pytest.mark.slow
@BOTH
def test_a_long_dive_of_hundreds_of_levels_stays_finite_and_never_jumps(name):
    """Three hundred levels on the cell's middle: no frame jumps, the numbers
    stay small (float64 never runs out: the view is a rooted cell's, whatever
    the depth), and both draw paths have cells to draw, every number finite."""
    assert fractal.SETTLE_ON == "cell"
    s = _long_dive(name, 300)
    assert len(s.dive.path) >= 298
    assert max(abs(s.pan[0]), abs(s.pan[1]), abs(s.dive.z), abs(s.dive.w)) < 11.0
    spec = fractal.spec_of(s.form)
    g, P, _, pd = fractal.frame(spec, s, WD, HT)
    assert g["m"] > 100 and np.isfinite(P).all() and np.isfinite(pd).all()
    rows = fractal.instances(fractal.walk(spec, s, WD, HT))
    assert len(rows["lines"]) > 10 and np.isfinite(rows["lines"]).all()


@BOTH
def test_a_negative_rate_climbs_back_out_to_the_whole_shape(name):
    """Dived in, then the rate turned down: out of every cell, the shape eased
    home to the middle at zoom 1, and held there however long it stays down."""
    s = _view(name, frac_dive=2.0)
    for _ in range(150):
        _frame(s, 0.1)
    assert len(s.dive.path) >= 25
    s.frac_dive = -2.0
    for _ in range(250):
        _frame(s, 0.1)
    assert not s.dive.path and not s.dive.inside
    assert s.zoom == pytest.approx(fractal.Z_HOME)
    assert np.allclose(_p(s), 0.0, atol=1e-9)
    zoom = s.zoom
    for _ in range(30):
        _frame(s, 0.1)
    assert s.zoom == zoom


@pytest.mark.parametrize("pid", ["shape.1.scale", "shape.1.position.x"])
def test_a_reroot_then_a_source_letting_go_keeps_the_picture(pid):
    """The source holding a camera param lets go the frame after a re-root:
    the base it restores has the re-root's move in it (`Param.follow`), so
    the camera and the dive's path still agree."""
    s = ShapeState.at(form=geometry.shape_index("Sierpinski tetrahedron"), yaw=0.4, pitch=0.25)
    reg = _reg(s)
    p = reg[pid]
    s.zoom, s.pan = 4.1, [0.05, -0.02]
    for _ in range(2):
        p.modulate(0.0)
        p.apply()
    fractal.step(s, reg, sid="shape.1")
    assert s.dive.path
    zoom, pan = s.zoom, list(s.pan)
    p.apply()                                       # no source this frame: let go
    assert s.zoom == pytest.approx(zoom) and s.pan == pytest.approx(pan)


@pytest.mark.parametrize("pid", ["shape.1.scale", "shape.1.position.x"])
def test_a_reroot_under_modulation_lands_once(pid):
    """A modulated camera param adopts the re-root's move into its base once,
    at its next apply: the move is written to the view alone, not applied
    twice."""
    s = ShapeState.at(form=geometry.shape_index("Sierpinski tetrahedron"), yaw=0.4, pitch=0.25)
    reg = _reg(s)
    p = reg[pid]
    s.zoom, s.pan = 4.1, [0.05, -0.02]
    for _ in range(2):                              # held by a zero-valued source
        p.modulate(0.0)
        p.apply()
    fractal.step(s, reg, sid="shape.1")
    assert s.dive.path
    zoom, pan = s.zoom, list(s.pan)
    for _ in range(3):
        p.modulate(0.0)
        p.apply()
    assert s.zoom == pytest.approx(zoom) and s.pan == pytest.approx(pan)
    assert p.base == pytest.approx(s.zoom if pid == "shape.1.scale" else s.pan[0])


def test_a_shape_that_is_no_fractal_is_left_alone():
    # the dive rate means nothing to another shape
    s = ShapeState.at(form=geometry.shape_index("Tesseract"), zoom=1.3, frac_dive=2.0)
    for _ in range(20):
        _frame(s, 0.1)
    assert s.zoom == 1.3

    # no re-root touches its view
    s = ShapeState.at(form=3, zoom=37.0)
    s.pan = [1.5, -2.0]
    s.reroot()
    assert (s.zoom, s.pan, s.dive.path, s.dive.z) == (37.0, [1.5, -2.0], [], 0.0)
    assert fractal.spec_of(3) is None

    # switching to it leaves the space
    h = _grab_host("Sierpinski tetrahedron", zoom=3.0)
    _app_frame(h)
    assert shape_of(h.view).dive.inside
    shape_of(h.view).form = 3
    _app_frame(h)
    assert h.world.objects["shape.1"].bounded and not shape_of(h.view).dive.inside


@BOTH
@pytest.mark.parametrize("settle", ["cell", "point"])
def test_a_spinning_dive_turns_about_the_middle(name, settle, monkeypatch):
    """With the shape spinning: the turn is taken about the middle of the
    screen, not the rooted cell's (a held point stays held)."""
    monkeypatch.setattr(fractal, "SETTLE_ON", settle)
    _long_dive(name, 30, spin=True)


def test_a_wheel_notch_that_takes_the_view_back_outside_holds_the_middle():
    """Inside at the top, panned, a notch out that makes the shape fit the box
    again: the middle's pivot the wheel left to the step is taken before the
    crossing out, so the pan scales with the zoom as about the middle."""
    from hyperspace import poi
    s = _view("Menger sponge", zoom=1.0, pan=[0.2, 0.0])
    reg = _reg(s)
    h = SimpleNamespace(view=_deck(s), world=None)
    while not s.dive.inside:                         # in: too big for the box
        reg["shape.1.scale"].set(reg["shape.1.scale"].base * 1.03)
        _frame_reg(s, reg, 1 / 60)
    assert not s.dive.path
    out = 0
    while s.dive.inside and out < 200:               # notches out until it fits again
        z0, x0, last = s.zoom, s.pan[0], s.dive.last
        app._zoom_about(reg["shape.1.scale"], reg["shape.1.position.x"], reg["shape.1.position.y"],
                        s,
                        -0.2, WD / 2, HT / 2, WD, HT)
        reg.apply()
        s.integrate(1 / 60)
        app._space(h, reg)
        s.reroot(reg, None, 1 / 60, sid="shape.1")
        out += 1
    assert not s.dive.inside and poi.DEFAULT_BOX is not None
    # about the middle (× zoom ratio), then eased home as at the top any
    # zoom out is (`fractal.step`)
    ease = (s.zoom - fractal.Z_HOME) / (min(last, fractal.Z_IN) - fractal.Z_HOME)
    assert s.pan[0] == pytest.approx(x0 * s.zoom / z0 * min(max(ease, 0.0), 1.0), rel=1e-6)


def test_a_wheel_zoom_at_the_middle_inside_a_dive_is_about_the_middle():
    """Inside a dive the step takes a zoom about the middle of the screen; the
    wheel at the middle adds no pan of its own, so the point under the middle
    stays and no framing is made."""
    s = _view("Menger sponge", frac_dive=1.0)
    reg = _reg(s)
    for _ in range(70):
        _frame_reg(s, reg, 0.1)
    reg["shape.1.frac_dive"].set(0.0)
    _frame_reg(s, reg, 0.1)
    reg["shape.1.position.x"].set(reg["shape.1.position.x"].base + 0.05)    # the cell off the middle
    _frame_reg(s, reg, 0.1)
    fr = s.dive.frame.copy()
    spec = fractal.spec_of(s.form)
    x, path = _under_middle(s), list(s.dive.path)
    assert fractal.about_middle(s)
    app._zoom_about(reg["shape.1.scale"], reg["shape.1.position.x"], reg["shape.1.position.y"],
                    s,
                    -1.0, WD / 2, HT / 2, WD, HT)               # a notch out, at the middle
    _frame_reg(s, reg, 1 / 60)
    assert s.dive.path == path
    assert np.allclose(s.dive.frame, fr, atol=1e-12)
    assert np.abs(_q(s, _rooted(spec, x, path, s.dive.path))).max() / s.zoom < 1e-9


def test_a_wheel_zoom_outside_a_fractal_is_about_the_cursor_as_before():
    s = ShapeState.at(form=geometry.shape_index("Tesseract"), zoom=1.3, pan=[0.2, 0.1])
    reg = _reg(s)
    assert not fractal.about_middle(s)
    app._zoom_about(reg["shape.1.scale"], reg["shape.1.position.x"], reg["shape.1.position.y"],
                    s,
                    -1.0, WD / 2, HT / 2, WD, HT)
    reg.apply()
    f = s.zoom / 1.3
    assert s.pan == pytest.approx([0.2 * f, 0.1 * f])


def test_a_zoom_in_that_only_slows_a_climb_is_about_the_middle():
    """Dive at −1 with a zoom in each frame that slows the climb but does not
    turn it: the frame's zoom is outward all told, so it is taken about the
    middle and nothing settles — the point under the middle stays."""
    s = _view("Menger sponge", frac_dive=1.0)
    reg = _reg(s)
    for _ in range(70):
        _frame_reg(s, reg, 0.1)
    reg["shape.1.frac_dive"].set(0.0)
    _frame_reg(s, reg, 0.1)
    reg["shape.1.position.x"].set(reg["shape.1.position.x"].base + 0.05)    # the cell off the middle
    _frame_reg(s, reg, 0.1)
    while s.zoom < 0.9 * fractal.Z_IN:               # room to climb within the cell
        reg["shape.1.scale"].set(reg["shape.1.scale"].base * 1.05)
        _frame_reg(s, reg, 1 / 60)
    spec = fractal.spec_of(s.form)
    x, path = _under_middle(s), list(s.dive.path)
    reg["shape.1.frac_dive"].set(-1.0)
    for _ in range(30):
        z0 = s.zoom
        reg["shape.1.scale"].set(reg["shape.1.scale"].base * 1.015)  # slows the climb
        _frame_reg(s, reg, 1 / 60)
        assert s.zoom < z0                           # outward all told
    assert s.dive.path == path
    assert np.abs(_q(s, _rooted(spec, x, path, s.dive.path))).max() / s.zoom < 1e-9


@EVERY
def test_all_the_way_out_is_the_whole_shape_centred(name):
    s = _zoomed_view(name=name)
    for _ in range(300):
        s.zoom *= 1.05
        s.integrate(1 / 60)
        s.reroot()
    assert s.dive.path
    for _ in range(400):
        s.zoom /= 1.05
        s.reroot()
    assert not s.dive.path and s.dive.z == 0.0
    assert s.zoom < 1.0 and np.allclose(s.pan, 0.0, atol=1e-9)


@EVERY
def test_an_object_is_never_rerooted(name):
    """The invariant the design rests on: whenever the view has gone into a
    cell, it is inside and the world's shape is the space."""
    h = _grab_host(name, OFFSETS["turned and moved in depth"])
    seen = False
    for f in [1.15] * 40 + [1 / 1.15] * 40:
        shape_of(h.view).zoom *= f
        _app_frame(h)
        if shape_of(h.view).dive.path:
            seen = True
            assert shape_of(h.view).dive.inside and not h.world.objects["shape.1"].bounded
    assert seen
    assert not shape_of(h.view).dive.inside and h.world.objects["shape.1"].bounded


@pytest.mark.slow
@EVERY
@pytest.mark.parametrize("pose", list(OFFSETS))
def test_nothing_jumps_going_in_down_and_out(name, pose):
    """Zoomed in from the whole shape, many levels down, and all the way back
    out, the app's steps each frame: across each crossing (object to space and
    back) and each re-root, every point is drawn where it was. The offset is
    the grip's (moved, turned); 4D fractals alike. (Out of the last cell and
    still zooming out, the shape eases back to the middle of the screen on
    purpose, `fractal.step`: those frames move the picture and are left out.)"""
    h = _grab_host(name, OFFSETS[pose])
    X = _points()
    crossings = reroots = 0
    for f in [1.12] * 45 + [1 / 1.12] * 45:
        shape_of(h.view).zoom *= f
        if h.world.objects["shape.1"].bounded:
            h.world.sync({"shape.1": shape_of(h.view).pose})
        fractal.centre(shape_of(h.view), None, _drawn_off(h))     # (the zoom about the middle)
        before = _drawn(h, X)
        inside, path = shape_of(h.view).dive.inside, list(shape_of(h.view).dive.path)
        last = shape_of(h.view).dive.last
        _app_frame(h)
        crossings += shape_of(h.view).dive.inside != inside
        reroots += shape_of(h.view).dive.path != path
        if not shape_of(h.view).dive.path and shape_of(h.view).zoom < last and last > fractal.Z_HOME:
            continue                                    # the ease home
        after = _drawn(h, X)
        scale = max(1.0, float(np.abs(before).max()))
        assert np.allclose(after, before, atol=1e-9 * scale), np.abs(after - before).max()
    assert crossings >= 2 and reroots >= 4


def test_reset_and_to_the_top_leave_the_dive():
    s = _zoomed_view(fractal.Z_IN * 9)
    reg = _reg(s)
    s.reroot(reg, sid="shape.1")
    assert s.dive.path
    reg["shape.1.reset"].fire()
    assert not s.dive.path and s.zoom == 1.0

    s = ShapeState.at(form=geometry.shape_index("Sierpinski tetrahedron"), yaw=0.4, pitch=0.25)
    reg = _reg(s)
    for _ in range(40):
        s.zoom *= 1.15
        fractal.step(s, reg, sid="shape.1")
    assert s.dive.path
    turn = s.orientation
    reg["shape.1.frac_top"].fire()
    assert not s.dive.path and s.zoom == 1.0 and list(s.pan) == [0.0, 0.0] and s.orientation == turn


def test_the_dive_rate_is_a_param_a_route_drives():
    """`shape.1.frac_dive` is the look's own, routable: a source on it dives, and
    shape.1.scale's base follows each re-root."""
    s = _view("Menger sponge")
    reg = _reg(s)
    p = reg["shape.1.frac_dive"]
    assert p.persist and p.modulatable and (p.lo, p.hi) == (-2.0, 2.0)
    for _ in range(60):
        p.modulate(0.25)                              # a quarter up the range: +1 level/s
        reg.apply()
        s.integrate(0.1)
        app._space(SimpleNamespace(view=_deck(s), world=None), None)
        s.reroot(reg, None, 0.1, sid="shape.1")
        assert reg["shape.1.scale"].base == pytest.approx(s.zoom)
    assert s.frac_dive == pytest.approx(1.0) and abs(len(s.dive.path) - 6) <= 1


def test_the_dive_runs_at_its_rate_and_holds_at_zero():
    """Levels a second: one level is × 1 / ratio on the zoom; at rate 0 the
    view holds still."""
    s = _view("Menger sponge", frac_dive=1.5)
    for _ in range(100):
        _frame(s, 0.1)
    assert abs(len(s.dive.path) - 15) <= 1

    s = _view("Menger sponge", frac_dive=1.0)
    for _ in range(40):
        _frame(s, 0.1)
    s.frac_dive = 0.0
    zoom, pan, path = s.zoom, list(s.pan), list(s.dive.path)
    for _ in range(20):
        _frame(s, 0.1)
    assert s.zoom == pytest.approx(zoom, rel=1e-12) and s.dive.path == path
    assert s.pan == pytest.approx(pan, abs=1e-12)
