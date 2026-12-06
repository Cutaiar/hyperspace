"""The Mandelbrot hook: its numpy oracles, its drives and measured rates, and
its GL objects, on the chain and the renderer."""

from __future__ import annotations

import math

import numpy as np
import pytest
from support.mandel import _drawn, _wired

from hyperspace import mandel as M
from hyperspace.fx import FxState

from ._13 import (
    JULIA,
    SEA,
    SEAHORSE,
    H,
    Rig,
    Tex,
    W,
    apart,
    brightness_change,
    counts,
    held,
    mismatch,
    oracle,
    twin_direct,
    values,
)


@pytest.fixture
def rig(ctx):
    r = Rig(ctx)
    yield r
    r.release()


@pytest.mark.slow
def test_a_render_too_wide_for_the_packed_pass_draws_without_the_skip(ctx):
    """5120×1080 at Size 1080 needs 320 tiles × 64 = 20 480 px across, over
    a 16 384 px limit: the pass draws the picture without the skip rather
    than fail its target."""
    r = Rig(ctx, 160, 128)
    try:
        kw = {"iters": 400.0, "zoom": 1.0, "centre_x": -0.5, "skip": 0}
        with_skip = r.steps(**kw)
        assert r.stats["skip"]
        r.chain.mandel.max_px = 10 * M.BORDER - 1     # one px short of 10 tiles
        without = r.steps(**kw)
        assert not r.stats["skip"] and not r.stats["skip_valid"]
        assert mismatch(with_skip, without) < 0.01
    finally:
        r.release()
    gl = M.Gl()
    gl.max_px = 16384
    assert gl.fits(None, 4096) and not gl.fits(None, 5120)


@pytest.mark.slow
@pytest.mark.parametrize("flip", [False, True], ids=["direct", "flipped"])
def test_switched_off_after_drawing_unwired_it_leaves_the_ground(ctx, flip):
    """An unwired Mandelbrot drawn, then switched
    off with the wiring as it was, left its last picture on the output —
    its paint wrote nothing. Off, it clears to the ground, on a direct
    output and on a flipped one (the cached-texture path)."""
    r, s, vs = _wired(ctx, [("mandel.1.slot.1", "output.1.image")],
                      {"mandel": {"on": True, "iters": 64.0, "output": 1}}, flip=flip)
    assert _drawn(ctx, r, s, vs).max() > 100
    r.fx.state.values["mandel.1"]["on"] = False
    assert _drawn(ctx, r, s, vs).max() < 5


def test_the_drives_run_only_while_the_effect_draws():
    st = FxState()
    v = st.values["mandel.1"]
    v.update(pan_y=1.0)
    st.advance(0.5)
    assert v["centre_y"] == 0.0
    v["on"] = True
    st.advance(0.5)
    assert v["centre_y"] == pytest.approx(0.5 * M.VIEW)


def test_the_picture_is_the_same_a_second_and_two_hours_in(rig):
    kw = {"centre_x": SEAHORSE.real, "centre_y": SEAHORSE.imag, "zoom": 1e6, "iters": 300.0}
    rig.v.update(kw)
    rig.chain.run_one("mandel.1", rig.src, rig.out, 1.0, opaque=1)
    early = rig.shot()
    rig.chain.run_one("mandel.1", rig.src, rig.out, 7231.9, opaque=1)
    late = rig.shot()
    assert np.array_equal(early, late)


def test_a_deep_julia_view_off_zero_is_its_oracle(rig):
    v = {"slice": 1.0, "c_x": 0.0, "c_y": 0.0, "centre_x": 1.0, "centre_y": 0.0,
         "zoom": 1e9, "iters": 512.0, "skip": 1}
    got = rig.steps(**v)
    assert rig.stats["perturb"]
    want = oracle(rig.v)
    assert (want < 0).mean() > 0.2 and (want >= 0).mean() > 0.2    # the circle crosses it
    assert mismatch(got, want) < 0.05


def test_a_drive_after_rest_measures_where_the_terms_are_now():
    """Measure at c = 0.156i, let the drive rest, set c to −0.8 + 0.156i by
    hand, start again: the first frame moves at the rate measured there,
    not at the old one."""
    spec = FxState().specs["mandel.1"]
    v = values(**dict(JULIA, c_x=0.0, c_drive_x=1.0))
    M.advance(spec, v, 1 / 60)                   # measured at c = 0.156i
    v["c_drive_x"] = 0.0
    M.advance(spec, v, 1 / 60)                   # at rest
    v["c_x"], v["c_drive_x"] = -0.8, 1.0
    x = v["c_x"]
    M.advance(spec, v, 1 / 60)
    fresh = values(**dict(JULIA, c_drive_x=1.0))
    M.advance(spec, fresh, 1 / 60)
    assert v["c_x"] - x == pytest.approx(fresh["c_x"] - JULIA["c_x"], rel=1e-9)


def test_a_drive_at_rest_writes_nothing_and_a_term_stays_in_range():
    spec = FxState().specs["mandel.1"]
    v = values()
    before = dict(v)
    M.advance(spec, v, 0.5)
    assert v == before
    v = values(centre_x=2.4, pan_x=1.0, zoom=0.5)
    M.advance(spec, v, 10.0)
    assert v["centre_x"] == 2.5


@pytest.mark.slow
def test_a_drive_held_an_hour_moves_by_the_view_and_no_more():
    """An hour of frames at 60 fps with Pan held at 10⁹×: the centre has gone
    the distance the rate says, to 0.01% — float64 rounds each frame's tiny
    step the same way, so the speed is that little off, steadily, and nothing
    jumps (nearer 10¹³× the step nears the centre's last digit: the deep
    tier's reach) — and a step of the drive an hour in moves the
    picture on screen as a step a second in does."""
    spec = FxState().specs["mandel.1"]
    v = values(zoom=1e9, centre_x=-0.75, pan_x=0.01)
    for _ in range(3600 * 60):
        M.advance(spec, v, 1 / 60)
    h = M.view_height(1e9)
    assert (v["centre_x"] + 0.75) / h == pytest.approx(0.01 * 3600, rel=1e-3)
    moved = []
    for when in (v, values(zoom=1e9, centre_x=-0.75)):
        w = dict(when, pan_x=0.02)          # one step up the drive
        x0 = w["centre_x"]
        M.advance(spec, w, 1 / 60)
        moved.append((w["centre_x"] - x0) / h)
    assert moved[0] == pytest.approx(moved[1], rel=1e-6)


def test_a_drive_moves_the_picture_through_the_pass(rig):
    rig.v.update(pan_x=1.0)
    rig.shot(iters=32.0)
    rig.chain.run_one("mandel.1", rig.src, rig.out, 0.2, opaque=1)
    assert rig.v["centre_x"] == pytest.approx(-0.5 + 0.2 * M.VIEW)


def test_a_new_reference_redraws_the_same_picture(rig):
    """The reference is kept until a term changes or it leaves the view. Deep
    in, a pan that carries the reference out of the view remakes it at the
    new centre: panning back shows the same picture to float32's error, so a
    remade reference never jumps the frame."""
    v = values(zoom=1e6)
    ref = M.Reference(q=complex(v["centre_x"], v["centre_y"]), key=M.terms_key(v), tex=Tex())
    assert not ref.stale(v, 1.5)
    v["centre_x"] += 0.4 * M.view_height(1e6)        # a pan inside the view
    assert not ref.stale(v, 1.5)
    v["centre_x"] += 0.5 * M.view_height(1e6)        # out of it
    assert ref.stale(v, 1.5)
    for k, x in (("c_x", 0.1), ("power", 3), ("iters", 1000), ("slice", 0.5), ("z0_y", 0.2)):
        w = values(zoom=1e6)
        w[k] = x
        assert ref.stale(w, 1.5), k
    kw = {"centre_x": SEAHORSE.real, "centre_y": SEAHORSE.imag, "zoom": 1e6, "iters": 400.0}
    a = rig.steps(**kw)
    rig.shot(centre_x=SEAHORSE.real + 5 * M.view_height(1e6))
    rig.shot(centre_x=SEAHORSE.real + 0.45 * M.view_height(1e6))   # reference there, in view
    refs = rig.stats["references"]
    b = rig.steps(centre_x=SEAHORSE.real)
    assert rig.stats["references"] == refs and refs >= 2
    assert mismatch(a, b) < 0.05


def test_a_pan_and_dive_move_by_the_view_at_any_depth():
    """A pan moves the picture the same on screen at any depth. Dive doubles;
    on the Mandelbrot slice c is unused (R -> inf), so its drive keeps the
    view-height rate, one view height a second; z0 there is an off-screen
    term, moved by the view times its measured scale, never faster than the
    view."""
    spec = FxState().specs["mandel.1"]
    moved = []
    for zoom in (1.0, 1e6):
        v = values(zoom=zoom, centre_x=-0.5, pan_x=1.0)
        M.advance(spec, v, 0.1)
        moved.append((v["centre_x"] + 0.5) / M.view_height(zoom))   # in view heights
    assert moved == pytest.approx([0.1, 0.1])
    v = values(zoom=1e3, dive=0.25, c_drive_y=-1.0, z0_drive_x=0.5)
    c_y, z0_x = v["c_y"], v["z0_x"]
    M.advance(spec, v, 1.0)
    assert v["zoom"] == pytest.approx(2e3)
    h = M.view_height(2e3)
    assert v["c_y"] == pytest.approx(c_y - h)
    assert 0.0 < v["z0_x"] - z0_x <= 0.5 * h * (1 + 1e-9)


def test_a_step_of_a_drive_moves_nothing_until_the_next_frame(rig):
    rig.v.update(zoom=1e5, centre_x=SEAHORSE.real, centre_y=SEAHORSE.imag, iters=200.0)
    before = rig.shot()
    rig.v["pan_x"] = 0.5             # the knob moves; no frame time has passed
    assert np.array_equal(rig.shot(), before)


def test_an_unused_term_and_pan_keep_their_rates_and_the_rate_never_jumps():
    spec = FxState().specs["mandel.1"]
    h = M.view_height(1.7)
    v = values(**dict(JULIA, slice=0.0, centre_x=-0.5, c_drive_x=1.0))   # c is the screen
    before = v["c_x"]
    M.advance(spec, v, 0.5)
    assert v["c_x"] - before == pytest.approx(0.5 * h)          # unused: the view-height rate
    j = values(**JULIA)
    p = dict(j, pan_x=1.0)
    M.advance(spec, p, 0.5)
    assert p["centre_x"] == pytest.approx(0.5 * h)              # pan as it was
    j = dict(j, c_drive_x=1.0)
    steps = []
    for _ in range(120):
        x = j["c_x"]
        M.advance(spec, j, 1 / 60)
        steps.append(j["c_x"] - x)
    steps = np.array(steps)
    assert (steps > 0).all()
    assert (steps[1:] / steps[:-1]).max() < 2.0                 # eased: no jump


def test_c_on_a_julia_slice_is_slowed_to_what_the_picture_takes():
    """The owner's view: a Julia slice at zoom 1.7, where a view height is
    1.8 units of c and 0.03 of c tears the set apart. A second of the c
    drive at full throw used to move c by 1.8; now by its measured share,
    well under a tenth of the view — and that second changes the picture
    within ×10 of a quarter-second of pan, where the view-height rate changed it
    many times as much."""
    v = values(**JULIA)
    h = M.view_height(1.7)
    moved = held(v, "c_drive_x")["c_x"] - v["c_x"]
    assert 0.0 < moved < 0.1 * h
    pan = brightness_change(v, "centre_x", 0.25 * h)
    term = brightness_change(v, "c_x", moved)
    assert pan / 10 < term < pan * 10, (term, pan)


def test_deep_in_the_perturbation_tier_is_its_twin_and_near_the_oracle(rig):
    """At the seahorse, 1e6: the GPU perturbation tier against numpy's float32
    perturbation and the float64 oracle, beating the direct tier; and with
    the inside coloured, against the same rule in float32 and float64."""
    got = rig.steps(centre_x=SEAHORSE.real, centre_y=SEAHORSE.imag, zoom=1e6, iters=600.0,
                    skip=1)
    assert rig.stats["perturb"]
    v = rig.v
    ref = M.reference_orbit(SEAHORSE, 0j, 2, 600)
    off = M.offsets(W, H, 1e6)
    n, ins, _ = M.perturbed_counts(ref, off, 0, 2, 600,
                                   periodic_eps=M.view_height(1e6) / H * M.PERIOD_EPS)
    assert mismatch(got, counts(n, ins)) < 0.03
    assert mismatch(got, oracle(v)) < 0.12
    direct = rig.steps(tier=1)
    assert mismatch(direct, oracle(v)) > 2 * mismatch(got, oracle(v))

    zoom, iters = 1e6, 3000
    got = rig.steps(centre_x=SEA.real, centre_y=SEA.imag, zoom=zoom, iters=float(iters),
                    interior=1, tier=2, skip=0)
    assert rig.stats["perturb"]
    off = M.offsets(W, H, zoom)
    eps = M.view_height(zoom) / H * M.PERIOD_EPS
    ref = M.reference_orbit(SEA, 0j, 2, iters)
    n, _, _ = M.perturbed_counts(ref, off, 0, 2, iters, periodic_eps=eps, settle=True)
    n0, i0 = M.escape_counts(SEA + off, 0j, 2, iters, periodic_eps=eps, settle=True)
    assert i0.mean() > 0.3
    got = np.where(got < 0, 0.0, got)           # rig.steps reads a count of 0 as -1
    assert apart(got, n) < 0.05
    assert apart(got, n0) < 0.08


def test_deep_periodicity_compares_parts_and_finds_no_false_inside(rig):
    """At Centre (0, 1), 10¹², every pixel escapes. Subtracting two float32 z's
    (each Z + δ, δ's digits gone) read them as one cycle and painted it black;
    the check compares (Zₘ − Z_saved) + (δ − δ_saved)."""
    q, zoom = 1j, 1e12
    off = M.offsets(W, H, zoom)
    ref = M.reference_orbit(q, 0j, 2, 512)
    eps = M.view_height(zoom) / H * M.PERIOD_EPS
    n, ins, _ = M.perturbed_counts(ref, off, 0, 2, 512, periodic_eps=eps)
    n0, in0 = M.escape_counts(q + off, 0, 2, 512)
    assert not in0.any() and not ins.any()
    assert mismatch(counts(n, ins), counts(n0, in0)) < 0.02
    got = rig.steps(centre_x=0.0, centre_y=1.0, zoom=zoom, iters=512.0, skip=1)
    assert rig.stats["perturb"] and not (got < 0).any()
    assert mismatch(got, counts(n0, in0)) < 0.05


@pytest.mark.slow
def test_how_it_computes_never_changes_what_it_shows(ctx):
    """Size, Tier and Skip black choose how the picture is made, not what it is
    (so `tests/render/test_effect_clocks_and_tapers.py` holds them at their defaults): at the
    sweep's own 320×200, every Size is the output itself; direct and
    perturbation agree at zoom 1 to float32's error; the skip moves only
    pixels of the inside."""
    r = Rig(ctx, 320, 200)
    try:
        kw = {"iters": 200.0, "cycle": 4096.0, "zoom": 1.0}
        base = r.steps(size=0, tier=1, skip=0, **kw)
        for size in range(len(M.SIZES)):
            assert np.array_equal(r.steps(size=size, tier=1, skip=0), base), size
            assert r.stats["size"] == (320, 200)
        assert mismatch(r.steps(size=0, tier=2, skip=0), base) < 0.02
        assert np.mean(r.steps(size=0, tier=1, skip=1) != base) < 0.002
    finally:
        r.release()


def test_inside_black_coloured_and_the_ramp(rig):
    kw = {"iters": 200.0, "cycle": 64.0, "skip": 1}
    black = rig.shot(interior=0, output=0, **kw)
    coloured = rig.shot(interior=1)
    inside = black[..., 0] == 0
    assert inside.mean() > 0.1
    assert coloured[inside][:, 0].max() > 0
    ramp = rig.shot(interior=0, output=1)
    assert np.abs(ramp[..., 0] - ramp[..., 2]).max() > 0.2      # coloured, not grey
    assert np.all(ramp[inside][:, :3] == 0)
    assert np.all(black[..., 0] == black[..., 1])               # steps: grey


@pytest.mark.parametrize(("label", "q", "zoom", "kw"), [
    ("seahorse", SEAHORSE, 1e6, {}),
    ("deeper", SEAHORSE, 1e9, {}),
    ("julia", 0.30 + 0.45j, 1e5, {"slice": 1.0}),
    ("tilt", -0.7436 + 0.1318j, 1e5, {"slice": 0.4}),
    ("cubic", -0.5279 + 0.6189j, 1e6, {"power": 3}),
])
def test_perturbation_in_float64_is_the_oracle(label, q, zoom, kw):
    """The recurrence, the binomial expansion and the rebase together: δ against
    a reference, all in float64, counts what the direct float64 iteration
    counts."""
    v = values(**kw)
    p, iters = int(v["power"]), 800
    off = M.offsets(48, 32, zoom)
    s = float(v["slice"])
    c_ref, z_ref = M.terms(q, v)
    ref = M.reference_orbit(c_ref, z_ref, p, iters)
    n, ins, _ = M.perturbed_counts(ref, (1 - s) * off, s * off, p, iters, dtype=np.complex128)
    c, z0 = M.terms(q + off, v)
    n0, in0 = M.escape_counts(c, z0, p, iters)
    assert mismatch(counts(n, ins), counts(n0, in0)) < 0.02, label


def test_the_binomial_without_an_array_is_the_difference_for_every_power(rig):
    """p = 2's closed form and the walked powers for the rest, through the
    pass deep in: each power against its float32 twin."""
    for p in (2, 3, 5):
        zoom = 3e5
        q = complex(-0.1, 0.85) if p > 2 else SEA
        got = rig.steps(centre_x=q.real, centre_y=q.imag, zoom=zoom, iters=300.0, power=p,
                        skip=1, tier=2)
        ref = M.reference_orbit(q, 0j, p, 300)
        n, ins, _ = M.perturbed_counts(ref, M.offsets(W, H, zoom), 0, p, 300,
                                       periodic_eps=M.view_height(zoom) / H * M.PERIOD_EPS)
        assert mismatch(got, counts(n, ins)) < 0.05, p


@pytest.mark.parametrize("kw", [
    {},
    {"power": 4, "centre_x": 0.0},
    {"slice": 1.0, "centre_x": 0.0},
    {"slice": 0.5, "z0_x": 0.2},
    {"interior": 1, "iters": 600.0, "centre_x": -0.5, "centre_y": 0.0, "zoom": 1.0},
], ids=["mandelbrot", "power-4", "julia", "tilt", "coloured-inside"])
def test_the_direct_tier_is_its_float32_twin_and_the_oracle(rig, kw):
    if kw.get("interior"):
        # the coloured inside is how fast a point settles: the settle oracle
        v = values(skip=1, cycle=4096.0, **kw)
        got = rig.steps(**{k: v[k] for k in v if k != "on"})
        assert not rig.stats["perturb"]
        q = complex(-0.5, 0.0) + M.offsets(W, H, 1.0)
        n0, _ = M.escape_counts(q, 0j, 2, 600,
                                periodic_eps=M.view_height(1.0) / H * M.PERIOD_EPS, settle=True)
        got = np.where(got < 0, 0.0, got)
        assert apart(got, n0) < 0.05
        return
    v = values(iters=300.0, skip=1, cycle=4096.0, **kw)
    got = rig.steps(**{k: v[k] for k in v if k not in ("on",)})
    assert not rig.stats["perturb"]
    assert mismatch(got, twin_direct(rig.v)) < 0.02
    assert mismatch(got, oracle(rig.v)) < 0.05


@pytest.mark.slow
@pytest.mark.parametrize("how", ["delete", "module-reload", "chain-reload"])
def test_the_mandel_gl_objects_are_freed_on_delete_and_reload(rig, how):
    rig.shot(iters=32.0)
    gl = rig.chain.mandel
    st = gl.states["mandel.1"]
    assert st.border.tex is not None            # the skip ran: three targets made
    if how == "delete":
        rig.st.hold([])                         # a patch without it lands
        rig.chain.tick()
        assert "mandel.1" not in rig.chain.mandel.states
        assert st.border.tex is None and st.tiles.tex is None and st.ref.tex is None
    elif how == "module-reload":
        class Old(M.Gl):        # what a live Gl is once mandel.py is reloaded
            pass

        gl.__class__ = Old
        rig.chain.tick()
        assert rig.chain.mandel is None and st.border.tex is None and gl.tiles_prog is None
        rig.shot()              # made again, by the module as it is now
        assert type(rig.chain.mandel) is M.Gl
    else:
        rig.chain.on_reload()
        assert rig.chain.mandel is None and st.border.tex is None
        rig.shot()
        assert rig.chain.mandel is not None


def test_the_measured_scale_follows_the_picture_across_views():
    """R (`sensitivity`) against the picture: a step of R·d in c changes it
    about as much as a pan of d, over Julia views where the view-height rate (the
    view height, for both) was off by orders of magnitude."""
    for cx, cy, zoom, cen in [(-0.1, 0.65, 20.0, (0.3, 0.1)), (0.285, 0.01, 300.0, (0.31, 0.12)),
                              (-0.4, 0.6, 20.0, (0.3, 0.1))]:
        v = values(slice=1.0, c_x=cx, c_y=cy, zoom=zoom, centre_x=cen[0], centre_y=cen[1],
                   iters=400.0)
        r = M.sensitivity(v)["c"]
        d = 0.01 * M.view_height(zoom)
        assert r < 1.0
        pan = brightness_change(v, "centre_x", d)
        term = brightness_change(v, "c_x", r * d)
        assert pan / 6 < term < pan * 6, (cx, cy, zoom, term, pan)


def test_the_oracle_counts_known_points():
    c = np.array([0, -1, -2, 0.25, 1, 0.5j * 3, -0.75 + 0.1j])
    n, inside = M.escape_counts(c, 0, 2, 200)
    assert list(inside) == [True, True, True, True, False, False, False]
    # c = 1: 0, 1, 2, 5, 26, 677 — past |z|² > 10⁴ at the fifth step (n = 4), so
    # the smooth count is 4 + 1 − log₂ log 677
    assert n[4] == pytest.approx(5 - math.log2(math.log(677)))


def test_the_reference_orbit_is_the_iteration_and_ends_past_the_bail():
    ref = M.reference_orbit(0.5 + 0.5j, 0j, 2, 1000)
    z = 0j
    for k in range(1, len(ref)):
        z = z * z + (0.5 + 0.5j)
        assert ref[k] == z
    assert abs(ref[-1]) ** 2 > M.BAIL and abs(ref[-2]) ** 2 <= M.BAIL
    assert len(M.reference_orbit(-0.1 + 0.1j, 0j, 2, 300)) == 301   # inside: the whole cap


@pytest.mark.parametrize("p", [2, 3, 5, 8])
def test_the_smooth_count_holds_for_every_power(p):
    c = np.linspace(1.0, 1.6, 2000).astype(np.complex128) * np.exp(0.3j)
    n, inside = M.escape_counts(c, 0, p, 500)
    assert not inside.any() and np.all(np.abs(np.diff(n)) < 0.5)


@pytest.mark.slow
def test_with_nothing_wired_in_it_draws_the_whole_frame(ctx):
    """The owner's report: mandel → output.1 with nothing into mandel.1.image
    was black, with no note. It paints the whole frame from nothing, so it
    draws — the same picture as with a picture wired in (at mix 1 that
    picture is not seen) — and an ordinary effect with no input still reads
    nothing."""
    on = {"mandel": {"on": True, "iters": 64.0, "output": 1}}
    r, s, vs = _wired(ctx, [("mandel.1.slot.1", "output.1.image")], on)
    alone = _drawn(ctx, r, s, vs)
    assert alone.max() > 100, "the frame is black with nothing wired in"
    g = r._graph
    assert "mandel.1.slot.1" in g.nodes and g.nodes["mandel.1.slot.1"].inputs["image"] is None
    assert "mandel.1.slot.1" not in g.dormant
    r2, s2, vs2 = _wired(ctx, [("scene", "mandel.1.slot.1.image"), ("mandel.1.slot.1", "output.1.image")], on)
    fed = _drawn(ctx, r2, s2, vs2)
    assert np.abs(alone - fed).max() <= 2.0
    r3, s3, vs3 = _wired(ctx, [("acid.1.slot.1", "output.1.image")], {"acid": {"on": True}})
    assert _drawn(ctx, r3, s3, vs3).max() < 5


def test_without_the_rebase_a_reference_that_escapes_early_glitches():
    """The reference at a point that escapes early: in float32, as the shader
    runs, δ grows to the size of z and loses its precision unless the rebase
    carries the pixel back to the orbit's start."""
    q, zoom, iters = SEAHORSE + 2e-5, 1e5, 800
    off = M.offsets(48, 32, zoom)
    ref = M.reference_orbit(q, 0j, 2, iters)
    assert len(ref) < 200                         # this reference escapes early
    n0, in0 = M.escape_counts(q + off, 0, 2, iters)
    on = M.perturbed_counts(ref, off, 0, 2, iters)
    off_rule = M.perturbed_counts(ref, off, 0, 2, iters, rebasing=False)
    good = mismatch(counts(*on[:2]), counts(n0, in0))
    bad = mismatch(counts(*off_rule[:2]), counts(n0, in0))
    assert good < 0.1 and on[2] > 0
    assert bad > 2 * good


def test_z0_at_zero_on_the_mandelbrot_slice_does_not_lurch():
    """z₀ = 0 has a first derivative of 0 (z₁ = z₀² + c), which read as a
    term the picture ignores and ran at a whole view a second: 15 frames at
    full throw took z₀ to 0.75. A used term the measure cannot read starts
    at `TERM_RATE` of the view; only an unused one keeps the full rate."""
    spec = FxState().specs["mandel.1"]
    v = values(z0_drive_x=1.0)
    for _ in range(15):
        M.advance(spec, v, 1 / 60)
    h = M.view_height(v["zoom"])
    assert 0.0 < v["z0_x"] <= M.TERM_RATE * h * 0.25 + 1e-12
    r = M.sensitivity(values())
    assert r["c"] == math.inf and math.isfinite(r["z0"])


@pytest.mark.slow
def test_the_render_size_keeps_the_aspect_and_upscales_into_the_output(ctx):
    assert M.render_size(0, 1920, 1080) == (960, 540)
    assert M.render_size(1, 1920, 1080) == (1440, 810)
    assert M.render_size(2, 1920, 1080) == (1920, 1080)
    assert M.render_size(2, 3840, 2160) == (1920, 1080)
    assert M.render_size(0, 640, 480) == (640, 480)
    r = Rig(ctx, 960, 720)
    try:
        px = r.shot(size=0, iters=48.0, skip=1)
        assert r.stats["size"] == (720, 540)
        assert px[..., 0].max() > 0 and np.all(px[..., 3] == 1.0)
        r.shot(size=2)
        assert r.stats["size"] == (960, 720)
    finally:
        r.release()
