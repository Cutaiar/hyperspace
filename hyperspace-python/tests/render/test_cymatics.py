"""Cymatics and Plate: a thin plate shaken at one point. On one of its own
frequencies the plate moves in that mode's shape; the frequencies follow
the plate's law (twice as thick or a quarter the area rings twice as high);
a plate shaken at its middle keeps its symmetry; sand gathers on the still
lines at a resonance and lies evenly off one."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace.fx import FxChain, FxState

moderngl = pytest.importorskip("moderngl")

W, H = 240, 180
SQUARE, RECTANGLE, CIRCLE = range(3)
SAND, WATER, LINES = range(3)
STEEL, ALUMINIUM, BRASS, GLASS = range(4)
STEEL_C = 1527.0 * 0.001        # a 1 mm steel plate's stiffness, m²/s (`plate_stiffness`)


def render(ctx, name: str, fields: dict | None = None, **values) -> np.ndarray:
    """Channel 0 of effect `name` at float precision, top row first, the
    plate filling the frame's height. `fields`: knob → (a scalar field,
    top row first, depth) wired into it."""
    st = FxState()
    st.values[f"{name}.1"].update({"on": True, "zoom": 1.0, **values})
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, bytes(W * H * 4))
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4, dtype="f4")])
    knobs = {}
    for key, (f, depth) in (fields or {}).items():
        rgba = np.zeros((H, W, 4), np.float32)
        rgba[..., 0] = f[::-1]
        knobs[key] = (ctx.texture((W, H), 4, rgba.tobytes(), dtype="f4"), depth)
    chain.run_one(f"{name}.1", src, out, 0.0, opaque=1, knobs=knobs or None)
    assert ctx.error == "GL_NO_ERROR" and st.errors == {}
    px = np.frombuffer(out.read(components=4, dtype="f4"), dtype=np.float32)
    px = px.reshape(H, W, 4)[::-1, :, 0].copy()
    for o in (src, out, *out.color_attachments, *(t for t, _ in knobs.values())):
        o.release()
    return px


def square_mode_hz(n: int, m: int, size_cm: float = 24.0) -> float:
    """The frequency of a square steel plate's (n, m) mode, 1 mm thick."""
    a = size_cm / 100
    return 0.5 * math.pi * STEEL_C * (n * n + m * m) / (a * a)


def plate_xy() -> tuple[np.ndarray, np.ndarray]:
    """Each pixel's place across the square plate, 0 … 1 (y up); outside
    the plate past 0 or 1."""
    ys, xs = np.mgrid[0:H, 0:W] + 0.5
    return (xs - W / 2) / H + 0.5, (H / 2 - ys) / H + 0.5


def test_on_one_of_its_frequencies_the_plate_moves_in_that_modes_shape(ctx):
    u = render(ctx, "plate", shape=SQUARE, hz=square_mode_hz(4, 2), q=300.0)
    x, y = plate_xy()
    on = (x > 0) & (x < 1)
    pi = math.pi
    mode = np.cos(4 * pi * x) * np.cos(2 * pi * y) + np.cos(2 * pi * x) * np.cos(4 * pi * y)
    r = np.corrcoef(u[on], mode[on])[0, 1]
    assert abs(r) > 0.99                                  # (4, 2) and its twin (2, 4)
    assert np.abs(u[~on]).max() == 0                      # nothing off the plate


def test_twice_as_thick_rings_twice_as_high(ctx):
    a = render(ctx, "plate", hz=900.0, thick=1.0)
    b = render(ctx, "plate", hz=1800.0, thick=2.0)
    assert np.abs(a).max() > 0.5
    np.testing.assert_allclose(a, b, atol=1e-4)


def test_twice_as_wide_rings_a_quarter_as_high(ctx):
    a = render(ctx, "plate", shape=CIRCLE, hz=760.0, size=24.0, drive_x=0.3)
    b = render(ctx, "plate", shape=CIRCLE, hz=190.0, size=48.0, drive_x=0.3)
    assert np.abs(a).max() > 0.1
    np.testing.assert_allclose(a, b, atol=1e-3)


def test_brass_rings_lower_than_steel_by_its_stiffness(ctx):
    steel = render(ctx, "plate", hz=1500.0, material=STEEL)
    brass = render(ctx, "plate", hz=1500.0 * 1053.0 / 1527.0, material=BRASS)
    np.testing.assert_allclose(steel, brass, atol=1e-4)


def test_a_square_shaken_at_its_middle_keeps_its_quarter_turns(ctx):
    # the middle of the frame is a corner between four pixels
    u = render(ctx, "plate", hz=2400.0, q=20.0)[:, (W - H) // 2:(W + H) // 2]
    assert np.abs(u).max() > 0.3
    np.testing.assert_allclose(u, np.rot90(u), atol=1e-4)
    shaken = render(ctx, "plate", hz=2400.0, q=20.0, drive_x=0.37, drive_y=0.1)
    shaken = shaken[:, (W - H) // 2:(W + H) // 2]
    assert np.abs(shaken - np.rot90(shaken)).max() > 0.1


def test_a_circle_shaken_at_its_middle_rings_in_rings_and_off_it_in_spokes_too(ctx):
    hz = STEEL_C * 7.0156 ** 2 / (2 * math.pi * 0.12 ** 2)    # J0's second ring
    u = render(ctx, "plate", shape=CIRCLE, hz=hz, q=100.0)
    ys, xs = np.mgrid[0:H, 0:W] + 0.5
    r = np.hypot(xs - W / 2, ys - H / 2) / H
    ring = (r > 0.28) & (r < 0.3)                           # one radius, all the way round
    assert np.abs(u).max() > 0.5
    assert u[ring].std() < 0.02 * np.abs(u).max()
    off = render(ctx, "plate", shape=CIRCLE, hz=2200.0, q=100.0, drive_x=0.5)
    assert off[ring].std() > 0.1 * np.abs(off).max()


def test_amplitude_is_how_far_the_swing_goes(ctx):
    swing = render(ctx, "plate", hz=1666.0)
    amplitude = render(ctx, "plate", hz=1666.0, out=1)
    np.testing.assert_allclose(amplitude, np.abs(swing), atol=1e-5)


def test_sand_gathers_on_the_still_lines_at_a_resonance(ctx):
    hz = square_mode_hz(4, 2)
    sand = render(ctx, "cymatics", hz=hz, power=6.0, grain=200.0) > 0.1
    u = np.abs(render(ctx, "plate", hz=hz))
    x, _ = plate_xy()
    still = (u < 0.05) & (x > 0) & (x < 1)
    moving = u > 0.4
    assert sand[still].mean() > 0.2
    assert sand[moving].mean() < 0.01


def test_off_resonance_the_sand_lies_where_it_fell(ctx):
    sand = render(ctx, "cymatics", hz=square_mode_hz(4, 2) * 0.9, power=0.5, grain=200.0) > 0.1
    x, y = plate_xy()
    on = (x > 0.02) & (x < 0.98) & (y > 0.02) & (y < 0.98)
    blocks = sand[:, (W - H) // 2:(W + H) // 2].reshape(6, 30, 6, 30).mean(axis=(1, 3))
    assert sand[on].mean() > 0.1
    assert blocks.std() < 0.25 * blocks.mean()


@pytest.mark.parametrize("look", [SAND, WATER, LINES])
@pytest.mark.parametrize("shape", [SQUARE, RECTANGLE, CIRCLE])
def test_every_look_draws_something_on_the_plate_and_nothing_off_it(ctx, look, shape):
    px = render(ctx, "cymatics", shape=shape, look=look, hz=1100.0, q=8.0, zoom=0.8)
    assert px.max() > 0.5
    assert px[:, :20].max() == 0 and px[:, -20:].max() == 0


@pytest.mark.parametrize("shape", [SQUARE, RECTANGLE, CIRCLE])
def test_the_field_stays_within_its_range_at_a_resonance(ctx, shape):
    swing = render(ctx, "plate", shape=shape, hz=833.0)
    amplitude = render(ctx, "plate", shape=shape, hz=833.0, out=1)
    assert np.abs(swing).max() <= 1.0 + 1e-5
    assert 0.0 <= amplitude.min() and amplitude.max() <= 1.0 + 1e-5


def test_far_below_its_first_frequency_the_plate_barely_moves(ctx):
    lowest = square_mode_hz(2, 0)                     # the first a middle drive sets off
    assert np.abs(render(ctx, "plate", hz=0.12 * lowest)).max() < 0.05
    sand = render(ctx, "cymatics", hz=0.12 * lowest, grain=200.0) > 0.1
    calm = render(ctx, "cymatics", hz=0.12 * lowest, grain=200.0, power=0.0) > 0.1
    assert (sand == calm).all()                       # at its usual Power, no grain moves


def test_a_circle_shaken_past_its_rim_is_shaken_at_the_rim(ctx):
    corner = render(ctx, "plate", shape=CIRCLE, hz=760.0, drive_x=1.0, drive_y=1.0)
    rim = render(ctx, "plate", shape=CIRCLE, hz=760.0, drive_x=0.5 ** 0.5, drive_y=0.5 ** 0.5)
    assert np.abs(rim).max() > 0.1
    np.testing.assert_allclose(corner, rim, atol=1e-4)


def test_a_plate_that_does_not_ring_draws_no_lines(ctx):
    assert render(ctx, "cymatics", look=LINES, hz=20.0).max() == 0
    assert render(ctx, "cymatics", look=LINES, hz=square_mode_hz(4, 2)).max() > 0.5


def test_sand_heaps_only_when_the_plate_throws_it_somewhere(ctx):
    # a circle shaken off its middle, its modes' bound past the throw while
    # its motion stays below it everywhere
    knobs = {"shape": CIRCLE, "drive_x": 0.5, "hz": 170.0, "q": 8.0}
    assert 8.0 * np.abs(render(ctx, "plate", **knobs)).max() < 0.8
    sand = render(ctx, "cymatics", power=8.0, grain=200.0, **knobs) > 0.1
    calm = render(ctx, "cymatics", power=0.0, grain=200.0, **knobs) > 0.1
    assert (sand == calm).all()


def test_a_weak_standing_wave_still_draws_its_lines(ctx):
    knobs = {"shape": CIRCLE, "hz": 248.0, "q": 100.0, "drive_x": 0.62}
    assert 0 < np.abs(render(ctx, "plate", **knobs)).max() < 0.05
    assert render(ctx, "cymatics", look=LINES, **knobs).max() > 0.5


def test_sand_thrown_off_one_place_heaps_on_the_still_lines_beside_it(ctx):
    # shaken off its middle: the middle swings past the throw, the drive point does not
    knobs = {"shape": CIRCLE, "hz": 248.0, "q": 30.0, "drive_x": 0.48}
    u = np.abs(render(ctx, "plate", **knobs))
    assert 12.0 * u.max() > 1.5
    x, y = plate_xy()
    near = np.hypot(x - 0.5, y - 0.5) < 0.45
    still = near & (u < 0.03)
    moving = 12.0 * u > 1.3
    sand = render(ctx, "cymatics", power=12.0, grain=200.0, **knobs) > 0.1
    calm = render(ctx, "cymatics", power=0.0, grain=200.0, **knobs) > 0.1
    assert sand[moving].mean() < 0.02
    assert sand[still].mean() > 1.25 * calm[still].mean()


def test_below_power_1_no_sand_heaps_even_on_a_sharp_resonance(ctx):
    knobs = {"shape": RECTANGLE, "aspect": 0.4, "q": 300.0, "hz": square_mode_hz(2, 0)}
    assert np.abs(render(ctx, "plate", **knobs)).max() > 0.9
    sand = render(ctx, "cymatics", power=0.95, grain=200.0, **knobs) > 0.1
    calm = render(ctx, "cymatics", power=0.0, grain=200.0, **knobs) > 0.1
    assert (sand == calm).all()


def test_a_frequency_varying_across_the_plate_raises_no_false_heaps(ctx):
    # the slope is the modes', not the pixels': neighbours either side of
    # where every mode drops out read no wave between them
    x, _ = plate_xy()
    across = {"hz": ((x - 0.5).astype(np.float32), 20.0)}
    knobs = {"shape": RECTANGLE, "aspect": 0.4, "q": 30.0, "hz": 46.5}
    assert 8.0 * np.abs(render(ctx, "plate", fields=across, **knobs)).max() < 1.0
    sand = render(ctx, "cymatics", fields=across, power=8.0, grain=200.0, **knobs) > 0.1
    calm = render(ctx, "cymatics", fields=across, power=0.0, grain=200.0, **knobs) > 0.1
    assert (sand == calm).all()
