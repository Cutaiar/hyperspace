"""The field of copies: the layouts (GRID, HEX, RING and the 3D lattices), the
fit to the screen, the snapped zoom, the painter's order between copies, the
cull, the integrated field rate and the frames the field draws."""

from __future__ import annotations

import ast
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.faces_view import copies_of, faces_view, pattern_state
from support.outputs import with_echoes

from hyperspace import field as F
from hyperspace.view import (
    INST_PERIOD,
    MEDIA_PERIOD,
    SHAPE,
    InstancesState,
    ShapeState,
    ViewState,
    shape_of,
)
from tools.migration.graphmigrate import wired_wiring

from . import _7 as H

ASPECTS = ((1600, 900), (1000, 1000), (900, 1600), (1200, 900))
LATTICES = sorted(F.LAYOUTS_3D)
PKG = Path(__file__).resolve().parents[2] / "hyperspace"
DT = 1 / 60
RATES = ("rate", "media_rate")
# a string that reaches a rate: the attribute's name (getattr, vars) or
# its param id (reg[...]) — exactly; a uniform or a message that merely
# contains one is not a read
RATE_NAMES = {*RATES, "instances.1.rate", "pattern.1.media_rate"}
PLACEMENT = ("zoom", "pan", "yaw", "pitch")


def _view(n, layout=0, **kw) -> ViewState:
    """`n` copies in `layout` (the instancing node's state, `copies_of`),
    `kw` its fields or, for the placement (`zoom`, `pan`, `yaw`, `pitch`),
    the shape's."""
    s = faces_view(count=n, layout=layout)
    for k, v in kw.items():
        setattr(shape_of(s) if k in PLACEMENT else copies_of(s), k, v)
    return s


def _field(s, w, h, **kw):
    """`field.field` of a deck's copies (`copies_of`) about its shape's placement."""
    return F.field(copies_of(s), w, h, shape_of(s), **kw)


def _nearest(p):
    d = np.sqrt(((p[:, None, :] - p[None, :, :]) ** 2).sum(axis=-1))
    np.fill_diagonal(d, np.inf)
    return d.min(axis=1)


def _inside(rows, w, h, radius):
    r = radius * rows[:, 2]
    return ((rows[:, 0] - r >= -1e-3) & (rows[:, 0] + r <= w + 1e-3)
            & (rows[:, 1] - r >= -1e-3) & (rows[:, 1] + r <= h + 1e-3))


def _outside(rows, w, h, radius):
    r = radius * rows[:, 2]
    return ((rows[:, 0] + r <= 1e-3) | (rows[:, 0] - r >= w - 1e-3)
            | (rows[:, 1] + r <= 1e-3) | (rows[:, 1] - r >= h - 1e-3))


def _run(s: ViewState, frames: int) -> list[tuple[float, float]]:
    out = []
    for _ in range(frames):
        s.integrate(DT)
        out.append((copies_of(s).phase, pattern_state(s).media_phase))
    return out


def _max_step(a: np.ndarray, b: np.ndarray) -> float:
    """The farthest any copy moved between two frames' rows, px."""
    return float(np.hypot(*(b[:, :2] - a[:, :2]).T).max())


def _rate_reads(name: str) -> list[int]:
    """Lines in `name` that reach a rate: an attribute `.inst_rate` /
    `.media_rate`, or a string naming one — `getattr(s, "media_rate")`,
    `vars(s)["inst_rate"]`, the param ids `reg["instances.1.rate"]`. A
    docstring (a string standing alone as a statement) is prose, not a read."""
    tree = ast.parse((PKG / name).read_text())
    prose = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
    return [n.lineno for n in ast.walk(tree)
            if (isinstance(n, ast.Attribute) and n.attr in RATES)
            or (isinstance(n, ast.Constant) and id(n) not in prose and n.value in RATE_NAMES)]


def _border(img, px=1):
    """The brightest pixel within `px` of the frame's edge."""
    return max(img[:px, :, :3].max(), img[-px:, :, :3].max(),
               img[:, :px, :3].max(), img[:, -px:, :3].max())


def test_a_ball_grows_and_a_copy_never_moves():
    """Fit off, a lattice grows from the centre, nearest first, and the
    first n of a bigger field are the field of n."""
    for layout in LATTICES:
        big = F.lattice(1500, layout)
        r = np.sqrt((big * big).sum(axis=1))
        assert (np.diff(r) >= -1e-9).all(), F.NAMES[layout]
        for n in (1, 2, 13, 100, 777):
            assert np.array_equal(F.lattice(n, layout), big[:n]), (F.NAMES[layout], n)


def test_a_brick_takes_the_screens_shape_about_the_centre():
    """Fit on, a lattice is the screen's shape: wider than tall on a wide
    screen, taller on a tall one, centred."""
    for layout in LATTICES:
        for aspect in (16 / 9, 9 / 16):
            p = F.lattice(600, layout, (aspect, 1.0, 1.0))
            lo, hi = p.min(axis=0), p.max(axis=0)
            assert np.allclose((lo + hi) / 2, 0.0, atol=1e-9)
            ext = hi - lo
            assert (ext[0] > ext[1]) == (aspect > 1), (F.NAMES[layout], aspect, ext)
    cube = F.lattice(4096, F.LAYOUT_CUBIC, (1.0, 1.0, 1.0))     # 16³ on a square screen
    assert all(len(np.unique(np.round(cube[:, k], 6))) == 16 for k in range(3))


def test_every_instancing_nodes_motion_integrates_its_own_rate():
    s = faces_view(rate=1.0)
    s.nodes["instances.2"] = InstancesState(rate=2.0)
    s.integrate(0.5)
    assert s.nodes["instances.2"].phase == pytest.approx(1.0)
    assert copies_of(s).phase == pytest.approx(0.5)
    s.seed_phases(3.0)
    assert s.nodes["instances.2"].phase == pytest.approx(6.0)
    assert copies_of(s).phase == pytest.approx(3.0)


@pytest.mark.parametrize("layout", LATTICES, ids=[F.NAMES[k] for k in LATTICES])
def test_a_lattice_is_drawn_far_to_near_through_its_perspective(layout):
    """A lattice: far copies first (the painter's order between copies),
    nearer ones larger and brighter; Field depth 0 is one size for all;
    the camera turns the field."""
    s = _view(200, layout, yaw=0.5, pitch=0.3)
    rows = _field(s, 1600, 900)
    k, a = rows[:, 2].astype(np.float64), rows[:, 3].astype(np.float64)
    assert len(rows) == 200
    assert (np.diff(k) >= -1e-5).all()              # far (small) to near (large)
    assert (np.diff(a) >= -1e-5).all() and a.max() == pytest.approx(1.0)
    assert a.min() == pytest.approx(0.25, abs=1e-6)
    flat = _field(_view(200, layout, yaw=0.5, pitch=0.3, perspective=0.0), 1600, 900)
    assert np.allclose(flat[:, 2], 1.0)
    turned = _field(_view(200, layout, yaw=1.2, pitch=0.3), 1600, 900)
    assert not np.allclose(np.sort(turned[:, 0]), np.sort(rows[:, 0]))
    # every motion moves it, and the eye stays put
    for motion in (1, 2, 3):
        m = _field(_view(200, layout, motion=motion, amplitude=0.5, phase=1.0),
                    1600, 900)
        assert np.isfinite(m).all() and not np.allclose(np.sort(m[:, 0]), np.sort(
            _field(_view(200, layout), 1600, 900)[:, 0]))


@pytest.mark.parametrize("motion", (1, 2, 3))
def test_a_rate_step_changes_the_slope_never_the_position(motion):
    """A knob step on a rate moves the slope and never the phase; ten
    seconds in at rate 1, the field's rate nudged to 1.5 in one frame: the
    copies move no further across the step than one frame's motion at the
    new rate."""
    s = faces_view(rate=1.0, media_rate=1.0)
    _run(s, 60)
    assert copies_of(s).phase == pytest.approx(1.0) and pattern_state(s).media_phase == pytest.approx(1.0)
    before = (copies_of(s).phase, pattern_state(s).media_phase)
    copies_of(s).rate, pattern_state(s).media_rate = 6.0, 0.0           # a knob step on each
    assert (copies_of(s).phase, pattern_state(s).media_phase) == before  # the step alone moves nothing
    s.integrate(DT)
    assert copies_of(s).phase - before[0] == pytest.approx(6.0 * DT)   # the new slope
    assert pattern_state(s).media_phase == pytest.approx(before[1])               # rate 0: it stands
    _run(s, 59)
    assert copies_of(s).phase == pytest.approx(1.0 + 6.0)

    s = faces_view(count=19, layout=0, motion=motion, amplitude=0.5,
                  rate=1.0)
    _run(s, 600)
    w, h = 1600, 900
    before = _field(s, w, h)
    copies_of(s).rate = 1.5
    s.integrate(DT)
    across = _max_step(before, _field(s, w, h))
    # one frame's motion at the new rate, measured after the step
    steps = []
    for _ in range(30):
        a = _field(s, w, h)
        s.integrate(DT)
        steps.append(_max_step(a, _field(s, w, h)))
    assert across <= max(steps) * 1.05 + 1e-3, (across, max(steps))
    # and the harness can see a jump: t × rate would have moved them
    t = 600 * DT
    old = _field(faces_view(count=19, layout=0, motion=motion, amplitude=0.5,
                            phase=(t + DT) * 1.5), w, h)
    assert _max_step(before, old) > 3 * max(steps)


@pytest.mark.slow
def test_any_count_layout_and_motion_gives_finite_copies_and_draws(request):
    """No copies is two empty arrays and one copy the centre, in every layout;
    a layout `inst_positions` does not know is GRID; nothing is NaN; the
    field rows are finite at every count, layout, fit and motion; and 0 to
    100 copies draw in every layout and motion at the amp's top, with no GL
    error."""
    from hyperspace.render import Renderer

    for layout in (*range(9), -1, 99):
        for n in (-3, 0):
            gx, gy = F.inst_positions(n, layout)
            assert gx.shape == (0,) and gy.shape == (0,) and gx.dtype == np.float32
        gx, gy = F.inst_positions(1, layout)
        assert np.array_equal(gx, [0.0]) and np.array_equal(gy, [0.0])
        for n in range(1, 101):
            gx, gy = F.inst_positions(n, layout)
            assert len(gx) == len(gy) == n and np.isfinite(gx).all() and np.isfinite(gy).all()
        if layout in (0, -1, 99):
            for n in (2, 9, 50):
                assert all(np.array_equal(a, b) for a, b in
                           zip(F.inst_positions(n, layout), F.inst_positions(n, F.LAYOUT_GRID)))

    for layout in (*range(9), -1, 42):
        for fit in (False, True):
            for motion in (0, 1, 2, 3):
                for n in (0, 1, 2, 5, 64, 4096):
                    s = _view(n, layout, fit=fit, motion=motion, amplitude=1.0,
                              spacing=0.5, perspective=1.0, zoom=3.0, phase=2.0)
                    rows = _field(s, 640, 400)
                    assert rows.dtype == np.float32 and rows.shape[1] == 4
                    assert len(rows) == n and np.isfinite(rows).all(), (layout, fit, motion, n)
                    assert (rows[:, 2] > 0).all() and (rows[:, 3] > 0).all()
    assert math.isclose(F.MAX_INSTANCES, 4096)

    ctx = request.getfixturevalue("ctx")    # the rows above need no GL
    r = Renderer(ctx)
    s = H._layout_view(0, amplitude=1.0, rate=6.0, faces=False, mode=0)
    for layout in (0, 1, 2):
        for motion in (0, 1, 2, 3):
            copies_of(s).layout, copies_of(s).motion = layout, motion
            for n in range(101):
                copies_of(s).count = n
                _, offs = H._scene(ctx, r, s, t=1.3 + n / 30)
                assert all(np.isfinite(o).all() and len(o) == max(n, 1) for o in offs), (
                    layout, motion, n)


@pytest.mark.slow
@pytest.mark.parametrize("layout", range(3, 9))
def test_every_lattice_draws(ctx, layout):
    """Each 3D lattice draws its copies through the camera, turned by yaw,
    fitted and not, with no GL error."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    a, _ = H._scene(ctx, r, H._layout_view(60, layout, 0, zoom=0.25))
    b, _ = H._scene(ctx, r, H._layout_view(60, layout, 0, zoom=0.25, yaw=1.0))
    c, _ = H._scene(ctx, r, H._layout_view(60, layout, 0, fit=True))
    for img in (a, b, c):
        assert img[..., :3].max() > 20
    assert not np.array_equal(a, b)


@pytest.mark.slow
@pytest.mark.parametrize("layout", (F.LAYOUT_HEX, F.LAYOUT_RING, *LATTICES),
                         ids=[F.NAMES[k] for k in (F.LAYOUT_HEX, F.LAYOUT_RING, *LATTICES)])
def test_every_layout_puts_neighbours_one_cell_apart(layout):
    if layout in LATTICES:
        # every point's nearest neighbour one cell away, none closer, in a
        # ball and in a brick — and each has its own coordination (the
        # number at that distance)
        want = {F.LAYOUT_CUBIC: 6, F.LAYOUT_BCC: 8, F.LAYOUT_FCC: 12, F.LAYOUT_HCP: 12,
                F.LAYOUT_HEXPRISM: 8, F.LAYOUT_DIAMOND: 4}
        for box in (None, (16 / 9, 1.0, 1.0)):
            p = F.lattice(400, layout, box)
            assert p.shape == (400, 3) and np.isfinite(p).all()
            assert np.allclose(_nearest(p), 1.0, atol=1e-9), (F.NAMES[layout], box)
        # the centre point of a ball has its whole first shell
        p = F.lattice(400, layout)
        d = np.sqrt((p * p).sum(axis=1))
        assert np.array_equal(p[0], [0, 0, 0])
        assert (np.abs(d - 1.0) < 1e-9).sum() == want[layout], F.NAMES[layout]
    elif layout == F.LAYOUT_HEX:
        # a honeycomb spiral: every copy's nearest neighbour one cell away;
        # whole hexagons at 7, 19 and 37 centred on the middle; and a copy
        # never moves as the count grows
        def pts(n):
            gx, gy = F.inst_positions(n, F.LAYOUT_HEX)
            assert gx.dtype == np.float32 and gy.dtype == np.float32 and len(gx) == n
            return np.stack([gx, gy], axis=1).astype(np.float64)

        for n in (7, 19, 37):
            p = pts(n)
            d = np.hypot(*(p[:, None, :] - p[None, :, :]).transpose(2, 0, 1))
            np.fill_diagonal(d, np.inf)
            assert np.allclose(d.min(axis=1), 1.0, atol=1e-5), n
            assert d.min() > 1 - 1e-5                         # no two copies closer than a cell
            assert np.allclose(p.mean(axis=0), 0.0, atol=1e-5), n
            assert np.array_equal(p[0], [0.0, 0.0])
            # a whole hexagon: the outer ring all at one hex distance
            ring = (n == 7 and 1) or (n == 19 and 2) or 3
            assert (np.hypot(p[:, 0], p[:, 1]) <= ring + 1e-5).all()
        big = pts(100)
        for n in range(1, 100):
            assert np.array_equal(pts(n), big[:n]), n
        # each count's rings: 1 + 6 + 12 + 18 — the 7th copy closes ring 1, the 19th ring 2
        r = np.hypot(big[:, 0], big[:, 1])
        assert (r[1:7] > 0.99).all() and (r[1:7] < 1.01).all()
        assert (r[7:19] > 1.7).all() and (r[7:19] < 2.01).all()
    else:
        # RING: every copy at one radius about the centre, neighbours one
        # cell apart, copy 0 at the top and the next clockwise on screen
        # (y is down)
        for n in (2, 3, 12, 100):
            gx, gy = F.inst_positions(n, F.LAYOUT_RING)
            assert gx.dtype == np.float32 and len(gx) == n
            p = np.stack([gx, gy], axis=1).astype(np.float64)
            radius = 1.0 / (2.0 * math.sin(math.pi / n))
            assert np.allclose(np.hypot(p[:, 0], p[:, 1]), radius, atol=1e-4), n
            step = np.hypot(*(np.roll(p, -1, axis=0) - p).T)
            assert np.allclose(step, 1.0, atol=1e-4), n
            assert np.allclose(p.mean(axis=0), 0.0, atol=1e-4), n
            assert abs(p[0, 0]) < 1e-6 and p[0, 1] < 0          # copy 0 at the top
        gx, gy = F.inst_positions(2, F.LAYOUT_RING)             # half a cell above and below
        assert np.allclose(gx, 0, atol=1e-6) and np.allclose(gy, [-0.5, 0.5], atol=1e-6)
        gx, gy = F.inst_positions(3, F.LAYOUT_RING)
        assert gx[1] > 0 and gy[1] > 0                          # clockwise: then lower right
        gx, gy = F.inst_positions(12, F.LAYOUT_RING)
        assert gx[3] > 0 and abs(gy[3]) < 1e-5                  # a quarter turn: at three o'clock


@pytest.mark.slow
def test_every_motion_moves_every_layout(ctx):
    """Each motion displaces the copies in each layout, by no more than its
    amplitude in cells, and the frames differ from the still field."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    # the offsets are the field's in the shape's own frame, in px (field.CELL
    # of the shorter side a cell, at scale 1); the renderer takes them to the
    # world through the default eye (render.CELL shape radii a cell) and the
    # shape's pose
    cell = F.CELL * min(H.LW, H.LH)
    for layout in (0, 1, 2):
        for n in (7, 12):
            still, (o_still, *_) = H._scene(ctx, r, H._layout_view(n, layout, 0))
            for motion in (1, 2, 3):
                moved = []
                for t in (2.0, 2.7):
                    img, (o, *_) = H._scene(ctx, r, H._layout_view(n, layout, motion), t=t)
                    d = np.hypot(*(o - o_still).T)
                    assert d.max() > 0.05 * cell, (layout, n, motion, t)
                    assert d.max() <= 0.4 * cell * 1.07 + 1e-3, (layout, n, motion, t)
                    moved.append(o)
                assert not np.array_equal(img, still), (layout, n, motion)
                assert not np.array_equal(*moved), (layout, n, motion)     # and it moves in time
    # RIPPLE on a ring: every copy at one distance, so it breathes as one
    _, (o_still, *_) = H._scene(ctx, r, H._layout_view(12, 2, 0))
    _, (o, *_) = H._scene(ctx, r, H._layout_view(12, 2, 3))
    radial = np.hypot(*o.T) - np.hypot(*o_still.T)
    assert np.allclose(radial, radial[0], atol=1e-3) and abs(radial[0]) > 0.02 * cell


def test_fit_off_is_the_field_as_it_was():
    """Fit off, flat: about the centre at the camera's zoom and pan, a cell
    apart, one scale, full alpha — copies past the edge are the camera's."""
    for layout in (F.LAYOUT_GRID, F.LAYOUT_HEX, F.LAYOUT_RING):
        s = _view(30, layout, zoom=0.5, pan=[12.0, -7.0])
        rows = _field(s, 800, 600)
        gx, gy = F.inst_positions(30, layout)
        cell = F.CELL * 600 * 0.5
        assert np.allclose(rows[:, 0], 400 + 12 + gx * cell, atol=1e-3)
        assert np.allclose(rows[:, 1], 300 - 7 + gy * cell, atol=1e-3)
        assert np.allclose(rows[:, 2], 0.5) and np.allclose(rows[:, 3], 1.0)
    s = _view(1, zoom=2.5, pan=[5.0, 6.0])
    assert np.array_equal(_field(s, 800, 600), [[405.0, 306.0, 2.5, 1.0]])
    assert _field(_view(0), 800, 600).shape == (0, 4)
    s = _view(30, spacing=2.0)
    wide = _field(s, 800, 600)
    assert np.allclose(wide[:, :2] - [400, 300], 2 * (_field(_view(30), 800, 600)[:, :2]
                                                     - [400, 300]), atol=1e-3)


@pytest.mark.slow
@pytest.mark.parametrize("layout", range(9), ids=F.NAMES)
def test_fit_puts_every_copy_whole_on_the_screen(request, layout):
    """Fit on, still, at zoom 1: every copy's widest pose inside the
    screen, at every count, aspect and camera turn — nothing is cut. A
    field that runs off the screen without Fit (a lit edge) has, with it,
    the frame's edge as the ground all round, wide and tall."""
    from hyperspace.render import Renderer

    for w, h in ASPECTS:
        radius = F.SHAPE_EXTENT / 2 * F.CELL * min(w, h) + F.PAD_PX
        for n in (1, 2, 3, 7, 12, 50, 333):
            for yaw, pitch in ((0.0, 0.0), (0.7, -0.4)):
                s = _view(n, layout, fit=True, yaw=yaw, pitch=pitch)
                rows = _field(s, w, h)
                assert len(rows) == n
                assert _inside(rows, w, h, radius).all(), (n, w, h, yaw)
    # and the camera's zoom out and pan cannot push it off
    s = _view(40, layout, fit=True, zoom=0.2, pan=[300.0, -200.0])
    radius = F.SHAPE_EXTENT / 2 * F.CELL * 900
    assert _inside(_field(s, 1600, 900), 1600, 900, radius).all()

    ctx = request.getfixturevalue("ctx")    # the rows above need no GL
    r = Renderer(ctx)
    for w, h in ((H.LW, H.LH), (H.LH, H.LW)):
        for n in (5, 12, 40):
            s = H._layout_view(n, layout, 0, zoom=1.0, yaw=0.3, pitch=0.2)
            fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])
            fbo.use()
            ctx.viewport = (0, 0, w, h)
            try:
                r.draw_scene(s, w, h, t_now=2.0, copies=copies_of(s))
                off = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(h, w, 4)
                copies_of(s).fit = True
                r.draw_scene(s, w, h, t_now=2.0, copies=copies_of(s))
                on = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(h, w, 4)
            finally:
                fbo.release()
            assert ctx.error == "GL_NO_ERROR"
            if layout != 2 and n > 5:            # a ring of 12 or 40 is past the screen
                assert _border(off) > 20, (layout, n, w, h)      # cut without Fit
            assert on[..., :3].max() > 20 and _border(on) == 0, (layout, n, w, h)


@pytest.mark.slow
def test_grid_layout_is_the_frame_it_was(ctx, monkeypatch):
    """GRID is today's four lines moved into a function: the same float32
    positions at every count, and the same frame, still and in each motion,
    as a renderer whose positions come from the frozen lines."""
    import hyperspace.render as R

    for n in range(2, 101):
        gx, gy = F.inst_positions(n, F.LAYOUT_GRID)
        fx, fy = H._frozen_grid(n)
        assert gx.dtype == np.float32 and gy.dtype == np.float32, n
        assert np.array_equal(gx, fx) and np.array_equal(gy, fy), n
    r = R.Renderer(ctx)
    asked = []
    for n in (2, 3, 9, 16, 100):
        for motion in (0, 1, 2, 3):
            s = H._layout_view(n, F.LAYOUT_GRID, motion)
            got, offs = H._scene(ctx, r, s)
            with monkeypatch.context() as m:
                m.setattr(F, "inst_positions", lambda k, layout: (asked.append(k),
                                                                 H._frozen_grid(k))[1])
                want, want_offs = H._scene(ctx, r, s)
            assert asked[-1] == n                           # the frozen lines drew `want`
            assert want[..., :3].max() > 20, (n, motion)
            assert np.array_equal(got, want), (n, motion)
            assert len(offs) == 1 and all(np.array_equal(a, b) for a, b in zip(offs, want_offs))
            assert offs[0].shape == (n, 2)


@pytest.mark.slow
def test_instances_grid(ctx):
    from hyperspace.render import render_offscreen

    s = faces_view(count=9, nodes={SHAPE: ShapeState.at(form=0, ang=list(H.VIEW["ang"]),
                                                           zoom=0.25)})
    img = render_offscreen(s, 800, 600, ctx=ctx)
    assert ctx.error == "GL_NO_ERROR"
    assert img.max() > 0
    # nine copies spread wider than one: lit pixels in all four quadrants
    for ys, xs in ((slice(0, 300), slice(0, 400)), (slice(0, 300), slice(400, 800)),
                   (slice(300, 600), slice(0, 400)), (slice(300, 600), slice(400, 800))):
        assert img[ys, xs].max() > 0, "instance grid missing from a quadrant"


@pytest.mark.slow
def test_one_copy_is_the_frame_it_was(ctx):
    """With an effect, the echoes (a tracer) and the ghost hands on, a count
    of 1, 1.0, 1.9 and True draws the same bits as 1, and 0 and 2 do not."""
    from hyperspace.render import Renderer

    def frames(n):
        r = H._dim_renderer(ctx, echoes=True)
        return H._inst_frames(ctx, r, [n, n, n])

    want = frames(1)
    assert want[..., :3].max() > 100
    for n in (1.0, 1.9, True):
        assert np.array_equal(frames(n), want), n
    assert not np.array_equal(frames(2), want)
    assert not np.array_equal(frames(0), want)
    r = Renderer(ctx)
    H._inst_frames(ctx, r, [1])
    assert r.scene_pass_of("scene").copies == 1


@pytest.mark.parametrize("t", (0.0, 2.0, 37.5))
def test_seeding_then_integrating_is_rate_times_t(t):
    """`seed_phases(t)` (a pinned clock's start: the golden harness, the
    shot tools) then k frames of `integrate` read (t + k·dt) · rate,
    wrapped."""
    s = faces_view(rate=1.4, media_rate=0.7)
    s.seed_phases(t)
    _run(s, 30)
    end = t + 30 * DT
    assert copies_of(s).phase == pytest.approx((end * 1.4) % INST_PERIOD, abs=1e-9)
    assert pattern_state(s).media_phase == pytest.approx((end * 0.7) % MEDIA_PERIOD, abs=1e-9)


def test_the_pose_places_every_layout_one_way():
    """Every layout, fitted or not, is handed to the pass in the shape's own
    frame: its pose's scale and position (`geometry.model_matrix`) take
    those rows to where the field lays the copies about the shape — one way
    for every layout, so whatever the pose carries (the grip's offset with
    it) moves the whole field."""
    from hyperspace.geometry import model_matrix
    from hyperspace.render import SCALE, Renderer, _PanPx

    r = SimpleNamespace()
    r._field = lambda *a: Renderer._field(r, *a)
    w, h = 800, 600
    ppu = SCALE * min(w, h)
    vp = np.eye(4)
    for layout in range(9):
        for fit in (False, True):
            s = _view(12, layout, fit=fit, zoom=0.7, pan=[0.3, -0.2], yaw=0.4, pitch=0.2)
            sh, c = shape_of(s), copies_of(s)
            m = model_matrix(sh.zoom, sh.pan)
            rows = Renderer._copies_of(r, c, w, h, np.zeros((0, 3)), vp, 1.0, m, sh)
            world = np.c_[rows[:, :2], np.zeros(len(rows)), np.ones(len(rows))] @ m.T
            want = F.field(c, w, h, _PanPx(sh, ppu))     # (its position in px)
            assert len(rows) == len(want) == 12, (layout, fit)
            assert np.allclose(world[:, 0], (want[:, 0] - w / 2) / ppu, atol=1e-4), (layout, fit)
            assert np.allclose(world[:, 1], -(want[:, 1] - h / 2) / ppu, atol=1e-4), (layout, fit)
            assert np.allclose(rows[:, 2] * sh.zoom, want[:, 2], atol=1e-4), (layout, fit)
    # one copy, fit off, is the shape itself: at its own origin, scale 1
    one = _view(1)
    rows = Renderer._copies_of(r, copies_of(one), w, h, np.zeros((0, 3)), vp, 1.0,
                               model_matrix(), shape_of(one))
    assert np.array_equal(rows, [[0.0, 0.0, 1.0, 1.0]])


def test_the_cull_drops_only_copies_wholly_off_screen():
    s = _view(4096, F.LAYOUT_GRID)                  # 64 × 64 cells about a 1.4-cell screen
    w, h = 800, 600
    radius = 0.5 * F.CELL * 600
    every = _field(s, w, h)
    kept = _field(s, w, h, radius_px=radius)
    assert len(every) == 4096 and 0 < len(kept) < 40
    assert not _outside(kept, w, h, radius).any()
    dropped = every[~np.isin(every[:, 0] + 1j * every[:, 1], kept[:, 0] + 1j * kept[:, 1])]
    assert _outside(dropped, w, h, radius).all()
    # a field of thousands at zoom 1 costs what it shows
    for layout in range(9):
        rows = _field(_view(4096, layout), w, h, radius_px=radius)
        assert len(rows) < 400, F.NAMES[layout]


@pytest.mark.parametrize("name", ("render.py", "field.py"))
def test_the_draw_reads_the_phase_never_the_rate(name):
    """No `t * media_rate` / `t * copies.rate`: the draw reads no rate at
    all — the host integrated it into the phase."""
    assert _rate_reads(name) == [], f"{name} reads a rate (lines {_rate_reads(name)})"


@pytest.mark.slow
def test_the_face_picture_follows_instances_and_zero(ctx):
    """Nine copies: per face every copy's faces carry the picture; in screen
    mapping there is one picture behind the whole field. No copies: no
    face pass runs at all."""
    from hyperspace.fx import SCREEN
    from hyperspace.render import Renderer

    FW, FH = H.FW, H.FH
    card = H._card()
    field = {"count": 9, "zoom": 0.42}
    base_r = H._carded(Renderer(ctx), card)
    base = H._fdraw(ctx, base_r, H._face_view(**field))
    inside = H._cover(ctx, base_r)
    r = H._carded(Renderer(ctx, fx=H._aimed("plasma")), card)
    got = H._fdraw(ctx, r, H._face_view(**field))
    assert np.array_equal(got[~inside], base[~inside])
    cell = min(FW, FH) * 0.72 * 0.42
    yy, xx = np.mgrid[0:FH, 0:FW]
    for k in range(9):                               # every copy's own patch of the window
        cx, cy = FW / 2 + (k % 3 - 1) * cell, FH / 2 + (k // 3 - 1) * cell
        patch = inside & (np.abs(xx - cx) < cell / 2) & (np.abs(yy - cy) < cell / 2)
        assert patch.sum() > 300, k
        changed = np.abs(got[patch] - base[patch])[:, :3].sum(axis=1) > 0
        assert changed.mean() > 0.5, f"copy {k} does not show the picture"

    r = H._carded(Renderer(ctx, fx=H._shown()), card)
    hue = H._hue(H._fdraw(ctx, r, H._face_view(card, face_map=SCREEN, **field)))
    clear = H._cover(ctx, r) & (np.abs(xx - FW / 2) > 6) & (np.abs(yy - FH / 2) > 6)
    for name, where in (("r", (xx < FW / 2) & (yy < FH / 2)), ("g", (xx > FW / 2) & (yy < FH / 2)),
                        ("b", (xx < FW / 2) & (yy > FH / 2)), ("y", (xx > FW / 2) & (yy > FH / 2))):
        assert (clear & where).sum() > 300 and (hue[clear & where] == name).all(), name

    r = H._carded(Renderer(ctx, fx=H._aimed("plasma")), card)
    calls = []
    H._count_pictures(r, calls)
    zero = H._fdraw(ctx, r, H._face_view(count=0), frames=2)
    assert calls == [] and H._unused(r) and not zero[..., :3].any()
    one = H._fdraw(ctx, r, H._face_view(count=1))
    assert len(calls) == 1 and one[..., :3].any()


def test_the_phases_run_while_the_turn_is_paused():
    """`playing` pauses the turn; the copies' motion and the path still run."""
    s = faces_view(rate=1.0, nodes={SHAPE: ShapeState(playing=False)})
    _run(s, 30)
    assert copies_of(s).phase == pytest.approx(0.5) and pattern_state(s).media_phase == pytest.approx(0.5)


@pytest.mark.parametrize("motion", (1, 2, 3))
@pytest.mark.parametrize("layout", (0, 3))
def test_the_wrap_is_a_whole_period_and_moves_no_copy(motion, layout):
    """The phases wrap so they never grow, at a period of every use (the
    path reads ph and 2·ph; the field ph, 0.7·ph and 0.9·ph); the field drawn
    at the phase just past the wrap is the field drawn at the unwrapped
    phase: the wrap is invisible."""
    for k in (1.0, 2.0):
        assert math.isclose(math.sin(k * MEDIA_PERIOD), 0.0, abs_tol=1e-12)
    for k in (1.0, 0.7, 0.9):
        assert math.isclose(math.sin(k * INST_PERIOD), 0.0, abs_tol=1e-12)
        assert math.isclose(math.cos(k * INST_PERIOD), 1.0, abs_tol=1e-12)
    s = faces_view(rate=6.0, media_rate=6.0)
    for _ in range(60 * 20):                        # 20 s at the top of the knob
        s.integrate(DT)
        assert 0.0 <= copies_of(s).phase < INST_PERIOD and 0.0 <= pattern_state(s).media_phase < MEDIA_PERIOD
    assert copies_of(s).phase == pytest.approx((6.0 * 20) % INST_PERIOD, abs=1e-9)

    def at(ph):
        return _field(faces_view(count=19, layout=layout, motion=motion,
                                 amplitude=0.5, phase=ph), 1600, 900)
    for ph in (0.3, 2.0):
        assert np.allclose(at(ph), at(ph + INST_PERIOD), atol=1e-2)


@pytest.mark.slow
def test_thousands_of_copies_draw_from_one_vec4_each(ctx):
    """4096 copies of the 120-cell, faces, lines and points on: the copies
    are one vec4 each in the instance buffer — the GPU draws the rest. The
    far copies are there."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    s = H._layout_view(4096, 0, 0, form=15, zoom=0.02)
    img, offs = H._scene(ctx, r, s)
    assert r._copies == 4096 and offs[0].shape == (4096, 2)
    assert r._ibuf.size == 4096 * 4 * 4
    assert r._face_verts > 0
    lit = img[..., :3].max(axis=2) > 10
    assert lit[:H.LH // 6].any() and lit[-H.LH // 6:].any()         # the field reaches top and bottom
    assert lit[:, :H.LW // 6].any() and lit[:, -H.LW // 6:].any()   # and both sides


@pytest.mark.slow
def test_zero_and_one_copies_draw_the_same_and_zero_only_the_ground(ctx):
    """`draw_scene` enters a layout only above one copy: 0 draws only the
    ground and 1 one copy at the centre, the same bits in every layout, with
    or without a motion. With points, lines and faces all on and the count at
    0, every pixel is the ground and no face vertex is left for the cover
    pass; a see-through ground stays the ground too; nonsense below the floor
    is zero; and the scene comes straight back at 1, the same bits."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    for n in (0, 1):
        want, _ = H._scene(ctx, r, H._layout_view(n, 0, 0))
        for layout in range(9):
            for motion in (0, 1, 3):
                got, offs = H._scene(ctx, r, H._layout_view(n, layout, motion))
                assert np.array_equal(got, want), (n, layout, motion)
                if n == 1:
                    assert len(offs) == 1 and all(o.shape == (1, 2) and not o.any() for o in offs)
                else:
                    assert offs == [] and not got[..., :3].any()
        if n == 1:
            assert want[..., :3].max() > 20

    r = Renderer(ctx)
    one = H._inst_frames(ctx, r, [1])
    # the scene is there at 1
    assert one[..., :3].max() > 100 and r.scene_pass_of("scene").face_verts > 0
    zero = H._inst_frames(ctx, r, [0])
    assert r.scene_pass_of("scene").face_verts == 0
    assert not zero[..., :3].any() and (zero[..., 3] == 255).all()   # opaque black: the ground
    # a see-through ground stays the ground too (overlay)
    r.bg_alpha = 0.0
    assert not H._inst_frames(ctx, r, [0]).any()
    r.bg_alpha = 1.0
    # nonsense below the floor (a hand-edited loadable patch) is zero, not a raise
    assert not H._inst_frames(ctx, r, [-3])[..., :3].any()
    # and the scene comes straight back: the same bits as before the zero
    assert np.array_equal(H._inst_frames(ctx, r, [1]), one)


@pytest.mark.slow
def test_zero_instances_still_runs_the_history_and_the_effects(ctx):
    """At 0 only the scene pass is empty. A generator effect still paints;
    the history composites and captures (the echoes of the last drawn
    frames fade over the empty scene); the ghost hands and the dim run; every frame ends on its
    target."""
    from hyperspace.fx import FxState
    from hyperspace.graph import Wiring
    from hyperspace.render import Renderer
    from tools.migration.graphmigrate import wiring_of

    # a generator on an empty scene: the frame is not black
    fx = FxState()
    fx.values["plasma.1"]["on"] = True
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(wiring_of(fx))  # its run, as a load lands it
    plasma = H._inst_frames(ctx, r, [0, 0])
    assert r.stats["fx_on"] and r.scene_pass_of("scene").face_verts == 0
    assert plasma[..., :3].mean() > 5 and (plasma[..., :3].max(axis=2) > 20).mean() > 0.5

    # the echoes (a tracer)
    r = Renderer(ctx)
    with_echoes(r, Wiring())
    r.fx.state.values["trail.1"]["level"] = 0.8
    H._inst_frames(ctx, r, [1, 1, 1], spin=0.2)                    # fill the history
    trail = [H._inst_frames(ctx, r, [0], t0=2.1 + k / 30)[..., :3] for k in range(3)]
    assert r.scene_pass_of("scene").face_verts == 0
    assert trail[0].max() > 20, "the echoes of the drawn frames show over the empty scene"
    assert trail[0].sum() > trail[2].sum()                       # and fade
    gone = H._inst_frames(ctx, r, [0] * 12, t0=3.0)
    assert gone[..., :3].max() <= 2                              # the history turned over: black

    # the ghost hands and the dim over an empty scene
    hands = H._inst_frames(ctx, H._dim_renderer(ctx, effect=False), [0, 0])
    assert hands[..., :3].max() > 60 and (hands[..., :3].max(axis=2) > 20).mean() < 0.5
    r = H._dim_renderer(ctx, effect=False)
    r.dim = 0.5
    dimmed = H._inst_frames(ctx, r, [0, 0])
    assert np.abs(dimmed[..., :3] - hands[..., :3] * 0.5).max() <= 1


def test_zooming_a_fitted_grid_snaps_to_whole_cells():
    """Zoom in on a fitted grid: the screen shows whole rows and columns,
    its edges on cell boundaries — every copy wholly in or wholly out —
    and the field fills it edge to edge in even cells."""
    w, h = 1600, 900
    radius = F.SHAPE_EXTENT / 2 * F.CELL * min(w, h)
    for layout in (F.LAYOUT_GRID, F.LAYOUT_HEX):
        for zoom in (1.0, 1.3, 2.0, 3.7, 8.0, 40.0):
            for pan in ([0.0, 0.0], [130.0, -45.0], [-1e5, 1e5]):
                s = _view(240, layout, fit=True, zoom=zoom, pan=pan)
                rows = _field(s, w, h)
                ins, outs = _inside(rows, w, h, radius), _outside(rows, w, h, radius)
                if layout == F.LAYOUT_GRID:
                    assert (ins | outs).all(), (zoom, pan)
                assert ins.sum() >= 1
    # the grid at zoom 1: columns × rows of even cells, the screen's edges
    # half a cell from the outer copies
    s = _view(12, F.LAYOUT_GRID, fit=True)
    rows = _field(s, w, h)
    xs, ys = np.unique(np.round(rows[:, 0], 3)), np.unique(np.round(rows[:, 1], 3))
    assert np.allclose(xs, (np.arange(4) + 0.5) * w / 4) and np.allclose(ys, (np.arange(3) + 0.5) * h / 3)
    # zoom 2 on 8 × 8: 4 × 4 whole cells, centred
    s = _view(64, F.LAYOUT_GRID, fit=True, zoom=2.0)
    rows = _field(s, 1000, 1000)
    shown = rows[_inside(rows, 1000, 1000, radius)]
    assert len(shown) == 16
