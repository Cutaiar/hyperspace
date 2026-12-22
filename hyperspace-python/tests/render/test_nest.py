"""The Nest generator: shapes inside shapes, each as large as fits its parent,
and a dive and a spin that never jump — and the carried clock that makes the
incremented spin possible."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace.fx import ClockSpec, FxChain, FxState, SpecError, parse
from hyperspace.ladder import carried_step

moderngl = pytest.importorskip("moderngl")

W, H = 160, 120

CARRIED = """// @clock u_dive_t dive 2
// @clock u_spin_t spin 1
// @clock u_carry_t u_spin_t down u_dive_t
uniform float u_dive;  // @param -4 4 1 "Dive"
uniform float u_spin;  // @param -1 1 0 "Spin"
vec4 effect(vec2 uv) { return vec4(fract(u_dive_t + u_spin_t + u_carry_t)); }
"""


def render(ctx, st: FxState) -> np.ndarray:
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, bytes(W * H * 4))
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    chain.run_one("nest.1", src, out, 0.0, opaque=1)
    assert ctx.error == "GL_NO_ERROR" and st.errors == {}
    px = np.frombuffer(out.read(components=4), dtype=np.uint8).reshape(H, W, 4).copy()
    for o in (src, out, *out.color_attachments):
        o.release()
    return px


def nest(**values) -> FxState:
    st = FxState()
    st.values["nest.1"].update(on=True, **values)
    return st


def at(px: np.ndarray, x: float, y: float) -> int:
    """The red of the pixel at (x, y) in frame heights from the middle, y up."""
    return int(px[int(H * (0.5 + y)), int(W * 0.5 + H * x), 0])


def test_a_carried_clock_is_parsed_with_its_sources_period():
    s = parse("nest", CARRIED)
    assert s.clocks[2] == ClockSpec("u_carry_t", "u_spin_t down u_dive_t", 1.0,
                                    source="u_spin_t", ladder="u_dive_t")


@pytest.mark.parametrize("line,why", [
    ("// @clock u_carry_t u_spin_t down u_nope_t", "no plain @clock above"),
    ("// @clock u_carry_t u_nope_t down u_dive_t", "no plain @clock above"),
    ("// @clock u_carry_t u_spin_t down u_spin_t", "one clock"),
    ("// @clock u_carry_t u_dive_t down u_spin_t\n// @clock u_c2_t u_carry_t down u_dive_t",
     "no plain @clock above"),                       # a carried clock is no source
    ("// @clock u_spin_t u_spin_t down u_dive_t", "taken"),
    ("// @clock u_phase u_spin_t down u_dive_t", "already has it"),
    ("// @clock u_carry_t Spin down u_dive_t", "u_lower_snake"),
])
def test_parse_refuses_a_bad_carried_clock(line, why):
    with pytest.raises(SpecError, match=why):
        parse("nest", CARRIED.replace("// @clock u_carry_t u_spin_t down u_dive_t", line))


def test_a_carried_clock_wants_a_source_with_a_period():
    src = CARRIED.replace("u_spin_t spin 1", "u_spin_t spin")
    with pytest.raises(SpecError, match="has no period"):
        parse("nest", src)


def test_every_level_turns_at_its_depth_times_the_spin_through_every_wrap():
    """Level k of a dive at depth D turns at (k − D) × the spin's rate. The
    shader's reading of it — (k − ⌊D⌋) × spin + carried — follows that through
    the dive passing whole numbers both ways and both clocks wrapping."""
    st = nest(dive=1.7, spin=0.31)
    v, clocks = st.values["nest.1"], st.clocks
    rng = np.random.default_rng(3)
    depth, level, want = 0.0, 5, 0.0
    for i in range(4000):
        if i == 2000:
            v.update(dive=-2.3, spin=-0.77)
        dt = float(rng.uniform(0.001, 0.05))
        d_step, s_step = v["dive"] * dt, v["spin"] * dt
        want += (level - (depth + 0.5 * d_step)) * s_step
        depth += d_step
        st.advance(dt)
        c = clocks["nest.1"]
        assert c["u_dive_t"] == pytest.approx(depth % 2.0, abs=1e-6)
        j = level - math.floor(depth)
        got = j * c["u_spin_t"] + c["u_carry_t"]
        assert math.cos(math.tau * (got - want)) == pytest.approx(1.0, abs=1e-6)


def test_a_carried_step_is_nothing_while_its_source_stands_and_its_ladder_stays():
    assert carried_step((0.4, 0.2), (0.3, 0.0)) == 0.0
    # the ladder passes a whole number: every level's j drops by one, and the
    # carried phase takes up the source's phase
    assert carried_step((0.9, 0.2), (0.3, 0.0)) == pytest.approx(0.3)
    assert carried_step((1.1, -0.2), (0.3, 0.0)) == pytest.approx(-0.3)


def test_a_triangle_in_a_triangle_and_a_square_in_a_square(ctx):
    # the root is white with a corner up, half the frame's height in radius;
    # each level in is the other tone, turned, as large as fits
    tri = render(ctx, nest(dive=0.0))
    assert at(tri, 0.0, 0.45) == 255        # the root, above its child
    assert at(tri, 0.0, -0.2) == 0          # the child: half the size, corner down
    assert at(tri, 0.0, 0.1) == 255         # the grandchild's top corner reaches 0.125
    assert at(tri, 0.0, -0.3) == 0          # below the root's foot: its parent
    sq = render(ctx, nest(dive=0.0, shape=1, twist=45.0))
    assert at(sq, 0.0, 0.4) == 255          # the root, a diamond
    assert at(sq, 0.2, 0.2) == 0            # the child, a square of half side 0.25
    assert at(sq, 0.0, 0.2) == 255          # the grandchild, a diamond of radius 0.25
    assert at(sq, 0.3, 0.3) == 0            # outside the root: its parent


def test_incircle_fit_keeps_one_size_whatever_the_twist(ctx):
    # a square's incircle is 1/√2 of it: the child's corner on the axis is at
    # 0.5/√2 whatever the twist, where touching would let a twisted child grow
    px = render(ctx, nest(dive=0.0, shape=1, twist=0.0, fit=1))
    assert at(px, 0.0, 0.33) == 0 and at(px, 0.0, 0.38) == 255


@pytest.mark.parametrize("spins", [0, 1, 2])
@pytest.mark.parametrize("style", [0, 1, 2])
def test_the_dive_and_the_spin_never_jump(ctx, spins, style):
    """Through the dive passing levels and the spin wrapping, no frame differs
    from the last by more than a frame of steady motion does."""
    # incircle: one size of level whatever the turn, so steady motion is steady
    st = nest(dive=2.3, spin=0.9, twist=27.0, shape=1, fit=1, spins=spins, style=style)
    last, steps = render(ctx, st), []
    for _ in range(140):
        st.advance(1.0 / 240.0)
        px = render(ctx, st)
        steps.append(float(np.abs(px.astype(int) - last.astype(int)).mean()))
        last = px
    c = st.clocks["nest.1"]
    assert c["u_dive_t"] < 2.0 and max(steps) > 0.0
    assert max(steps) < 3.0 * float(np.median(steps)) + 1.0


def test_a_twist_step_moves_no_level_further_however_long_the_dive_has_run(ctx):
    late = nest(dive=1.0, twist=20.0, shape=1, style=0)
    for _ in range(400):
        late.advance(0.25)                  # 100 levels in
    early = nest(dive=1.0, twist=20.0, shape=1, style=0)
    early.advance(0.0)

    def step(st):
        a = render(ctx, st)
        st.values["nest.1"]["twist"] = 20.5
        return float(np.abs(render(ctx, st).astype(int) - a.astype(int)).mean())
    assert step(late) == pytest.approx(step(early), rel=0.25, abs=0.5)
