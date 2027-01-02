"""Effects' clocks advance once a frame and never jump: a `@clock` is parsed,
integrated and bound by the host, no shipped shader multiplies time by a
param, a knob step is the same size an hour in, and the speed and amount
tapers."""

from __future__ import annotations

import itertools
import math
import os
import shutil
import time

import frame_runs
import numpy as np
import pytest
import uv_flow
from shader_lint import TIME_UNIFORMS, findings

from hyperspace import fx
from hyperspace import render as R
from hyperspace.fx import (
    FX_DIR,
    ClockSpec,
    FxChain,
    FxState,
    SpecError,
    declare,
    parse,
)
from hyperspace.params import Registry
from hyperspace.view import SHAPE, ShapeState, ViewState

from ._11 import aimed, face_view, fdraw

# warp at an amount that shows: its default 0.2 moves the field ~2 px at most
WARP_SEEN = {"amount": 2.0}

# a scroll: the frame slides along x at `rate` screens a second (x speed)
CLOCKED = """// @label Scroll
// @speed 1
// @clock u_scroll rate
uniform float u_rate;    // @param 0 8 1 "Rate" screens a second
uniform float u_gain;    // @param 0 2 1 "Gain"
vec4 effect(vec2 uv) { return src(uv + vec2(u_scroll * 0.1, 0.0)) * u_gain; }
"""
# the same look written the old way: the shader multiplies the phase
TWIN = CLOCKED.replace("// @clock u_scroll rate\n", "").replace("u_scroll", "u_phase * u_rate")
WRAPPED = """// @label Pulse
// @clock u_beat rate tau
uniform float u_rate;    // @param 0 8 1 "Rate"
vec4 effect(vec2 uv) { return src(uv) * (0.5 + 0.5 * sin(u_beat)); }
"""


def write(d, name, text):
    (d / f"{name}.glsl").write_text(text)
    t = time.time() + len(list(d.iterdir()))
    os.utime(d / f"{name}.glsl", (t, t))


@pytest.fixture()
def fxdir(tmp_path):
    d = tmp_path / "fx"
    d.mkdir()
    shutil.copy(FX_DIR / "_lib.glsl", d / "_lib.glsl")
    write(d, "scroll", CLOCKED)
    write(d, "twin", TWIN)
    write(d, "pulse", WRAPPED)
    return d


# ---------------------------------------------------------------- the directive

def test_parse_reads_a_clock():
    s = parse("scroll", CLOCKED)
    assert s.clocks == [ClockSpec(uniform="u_scroll", rate="rate", period=None)]
    assert [p.key for p in s.params] == ["rate", "gain"]      # a clock declares no param
    assert parse("pulse", WRAPPED).clocks == [ClockSpec("u_beat", "rate", math.tau)]
    # the rate may be written as its uniform; a period as a number
    s = parse("x", "// @clock u_t u_rate 1.0\n" + WRAPPED.replace("// @clock u_beat rate tau\n", ""))
    assert s.clocks == [ClockSpec("u_t", "rate", 1.0)]


@pytest.mark.parametrize("line, why", [
    ("// @clock u_t", "wants <u_uniform> <rate-param>"),
    ("// @clock u_t rate 1 2", "wants <u_uniform> <rate-param>"),
    ("// @clock t rate", "u_lower_snake"),
    ("// @clock u_phase rate", "already has it"),
    ("// @clock u_time rate", "already has it"),
    ("// @clock u_t nope", "no @param of this file"),
    ("// @clock u_t speed", "no @param of this file"),       # speed is u_phase's already
    ("// @clock u_rate rate", "taken"),                        # a param's uniform
    ("// @clock u_t rate\n// @clock u_t gain", "taken"),       # twice
    ("// @clock u_t rate 0", "> 0"),
    ("// @clock u_t rate -1", "> 0"),
    ("// @clock u_t rate inf", "finite"),                       # `x %= inf` is inf for x < 0
    ("// @clock u_t rate 1e999", "finite"),
    ("// @clock u_t rate nan", "finite"),
    ("// @clock u_t rate soon", "bad period"),
    ("// @clock u_t rate*nope", "no @param of this file"),     # every factor is a param
    ("// @clock u_t rate*", "empty factor"),                    # nothing after a `*`
    ("// @clock u_t *rate", "empty factor"),
    ("// @clock u_t rate**gain", "empty factor"),
    ("// @clock u_t rate * tau", "empty factor"),               # a dropped factor, not a
    ("// @clock u_t rate * 6.28", "empty factor"),              # ... rate of `tau` or `6.28`
    ("// @clock u_t rate*u_rate", "twice"),                     # the same param twice
])
def test_parse_refuses_a_bad_clock(line, why):
    src = CLOCKED.replace("// @clock u_scroll rate", line).replace("u_scroll", "u_t")
    with pytest.raises(SpecError, match=why):
        parse("scroll", src)


def test_a_rate_may_be_a_product_of_params(fxdir):
    """`@clock u_t rate*gain`: the phase runs at speed x rate x gain, each
    word resolved as a single rate's is."""
    s = parse("scroll", CLOCKED.replace("// @clock u_scroll rate", "// @clock u_scroll rate*u_gain"))
    assert s.clocks == [ClockSpec("u_scroll", "gain*rate", None)]   # sorted: one spelling
    assert s.clocks[0].factors == ("gain", "rate")
    assert parse("scroll", CLOCKED).clocks[0].factors == ("rate",)
    swapped = parse("scroll", CLOCKED.replace("// @clock u_scroll rate",
                                              "// @clock u_scroll gain*rate"))
    assert swapped.signature() == s.signature()
    write(fxdir, "scroll", CLOCKED.replace("// @clock u_scroll rate", "// @clock u_scroll rate*gain"))
    st = FxState(fxdir)
    st.values["scroll.1"].update(speed=2.0, rate=3.0, gain=0.5)
    st.advance(0.5)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(1.5)        # 0.5 x 2 x 3 x 0.5


def test_the_file_may_not_declare_the_clocks_uniform():
    src = CLOCKED.replace("uniform float u_gain;", "uniform float u_scroll;\nuniform float u_gain;")
    with pytest.raises(SpecError, match="leave the uniform undeclared"):
        parse("scroll", src)
    # a declaration in the code, not on a @param line, is still one
    src = CLOCKED.replace("vec4 effect", "uniform float u_scroll;\nvec4 effect")
    with pytest.raises(SpecError, match="leave the uniform undeclared"):
        parse("scroll", src)
    # a comment that mentions the declaration is not one
    src = CLOCKED.replace("vec4 effect", "// fx.py adds `uniform float u_scroll;` for us\n"
                          "/* as if uniform float u_scroll; */\nvec4 effect")
    assert parse("scroll", src).clocks[0].uniform == "u_scroll"


# ---------------------------------------------------------------- the state

def test_a_clock_integrates_speed_times_rate_and_wraps(fxdir):
    st = FxState(fxdir)
    assert st.clocks == {"scroll.1": {"u_scroll": 0.0}, "twin.1": {}, "pulse.1": {"u_beat": 0.0}}
    st.values["scroll.1"].update(speed=2.0, rate=3.0)
    st.values["pulse.1"].update(speed=1.0, rate=4.0)
    st.advance(0.5)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(3.0)        # 0.5 x 2 x 3
    assert st.phase["scroll.1"] == pytest.approx(1.0)                     # u_phase as before
    assert st.clocks["pulse.1"]["u_beat"] == pytest.approx(2.0)
    st.values["scroll.1"]["rate"] = 0.0                                   # a stilled rate holds
    st.values["pulse.1"]["rate"] = 8.0
    st.advance(0.5)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(3.0)
    assert st.clocks["pulse.1"]["u_beat"] == pytest.approx((2.0 + 4.0) % math.tau)
    st.values["pulse.1"]["rate"] = -20.0                                  # backwards wraps too
    st.advance(0.5)
    assert 0.0 <= st.clocks["pulse.1"]["u_beat"] < math.tau

    shipped = FxState()
    shipped.values["warp.1"]["speed"] = 2.0
    shipped.values["acid.1"]["speed"] = -1.0
    shipped.advance(0.5)
    shipped.values["warp.1"]["speed"] = 0.0    # freezing keeps the phase where it was
    shipped.advance(0.5)
    assert shipped.phase["warp.1"] == pytest.approx(1.0)
    assert shipped.phase["acid.1"] == pytest.approx(-1.0)


def test_a_knob_step_changes_the_rate_and_never_the_phase(fxdir):
    """The phase after a step is where it was plus the new rate x dt: no
    `phase x delta-rate` term."""
    st = FxState(fxdir)
    st.values["scroll.1"]["rate"] = 1.0
    for _ in range(600):
        st.advance(1 / 60)
    before = st.clocks["scroll.1"]["u_scroll"]
    assert before == pytest.approx(10.0)
    st.values["scroll.1"]["rate"] = 1.1
    st.advance(1 / 60)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(before + 1.1 / 60)
    # the twin's shader reads u_phase x rate: the same step moves it by phase x 0.1
    assert st.phase["twin.1"] * 1.1 - st.phase["twin.1"] * 1.0 == pytest.approx(1.0, abs=0.01)


def test_an_edit_keeps_a_clock_it_keeps_and_forgets_one_it_drops(fxdir):
    st = FxState(fxdir)
    st.values["scroll.1"]["rate"] = 1.0
    st.advance(1.0)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(1.0)
    write(fxdir, "scroll", CLOCKED.replace('"Gain"', '"Loudness"'))     # the clock stays
    assert st.poll() == {"scroll.1"}
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(1.0)
    write(fxdir, "scroll", CLOCKED.replace("u_scroll", "u_slide"))      # renamed: starts over
    st.poll()
    assert st.clocks["scroll.1"] == {"u_slide": 0.0}
    (fxdir / "scroll.glsl").unlink()                                   # gone: forgotten
    st.poll()
    assert "scroll" not in st.clocks and "scroll" not in st.values


def test_an_instance_has_its_own_clock(fxdir):
    st = FxState(fxdir)
    st.set_node_counts({"scroll": 2})
    st.values["scroll.1"]["rate"] = 1.0
    st.values["scroll.2"]["rate"] = 2.0
    st.advance(1.0)
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(1.0)
    assert st.clocks["scroll.2"]["u_scroll"] == pytest.approx(2.0)
    st.set_node_counts({})
    assert "scroll.2" not in st.clocks


def test_advance_to_moves_the_clocks_once_per_frame_time():
    st = FxState()
    st.values["warp.1"]["speed"] = 2.0
    assert st.advance_to(5.0) == 0.0                         # the first call: no dt yet
    assert st.advance_to(5.1) == pytest.approx(0.1)
    assert st.advance_to(5.1) == 0.0                         # a second node, same frame
    assert st.phase["warp.1"] == pytest.approx(0.2)
    assert st.advance_to(9.0) == 0.25                        # a stall is clamped
    assert st.advance_to(8.0) == 0.0                         # and time never runs back
    assert st.phase["warp.1"] == pytest.approx(0.7)
    old = FxState()                                          # a state without the later fields, as after a hot reload
    del old._t_last
    assert old.advance_to(1.0) == 0.0 and old.advance_to(1.5) == 0.25


def test_later_passes_of_one_drawn_frame_visit_no_effect(monkeypatch):
    """The first call of a drawn frame moves the clocks; the rest of its calls
    return at once. Another frame, another time, or a call outside a frame
    visits every effect, though no time has passed."""
    st = FxState()
    st.values["warp.1"]["speed"] = 2.0
    moves: list[float] = []
    real = FxState.advance
    monkeypatch.setattr(FxState, "advance", lambda self, dt: (moves.append(dt), real(self, dt))[1])
    st.advance_to(5.0, 1)
    assert [st.advance_to(5.1, 2) for _ in range(3)] == pytest.approx([0.1, 0.0, 0.0])
    assert moves == pytest.approx([0.0, 0.1]) and st.phase["warp.1"] == pytest.approx(0.2)
    st.advance_to(5.1, 3)                                    # the same time drawn again
    st.advance_to(5.1)
    st.advance_to(5.1)                                       # no frame: a preview, a tool
    st.advance_to(5.1, 3)
    assert moves == pytest.approx([0.0, 0.1, 0.0, 0.0, 0.0, 0.0])
    assert st.phase["warp.1"] == pytest.approx(0.2)
    del st._moved                                            # a state from before a hot reload
    assert st.advance_to(5.2, 4) == pytest.approx(0.1)


@pytest.mark.slow
def test_two_chains_or_nodes_in_a_frame_run_the_clocks_once(ctx):
    """Two effect nodes run at one frame time (`run_one`), and both chains
    through the renderer: every phase is what one alone gives, not double
    speed."""
    def run(two: bool) -> dict:
        st = FxState()
        for n, speed in (("warp", 2.0), ("plasma", -1.0), ("acid", 0.5)):
            st.values[n if "." in n else f"{n}.1"].update(on=True, speed=speed)
        chain = FxChain(ctx, st)
        (src, _), (_, dst) = chain.pool((16, 16))
        for k in range(5):
            t = 3.0 + k * 0.1
            chain.run_one("warp.1", src, dst, t)
            if two:                                   # a second node, the same frame
                chain.run_one("plasma.1", src, dst, t)
        return dict(st.phase)

    one, two = run(False), run(True)
    assert one["warp.1"] == pytest.approx(0.8) and one["plasma.1"] == pytest.approx(-0.4)
    assert two == pytest.approx(one)

    def phases(split: bool):
        fx_state = aimed("plasma", speed=1.5) if split else FxState()
        fx_state.values["plasma.1"].update(on=True, speed=1.5)
        fx_state.values["warp.1"].update(on=True, speed=-2.0)
        r = R.Renderer(ctx, fx=fx_state)
        fdraw(ctx, r, face_view(), frames=7, t=3.0)
        assert bool(getattr(r, "_pools", {})) is split       # a faces' run ran
        return dict(fx_state.phase)

    one, two = phases(False), phases(True)
    assert one["plasma.1"] == pytest.approx(1.5 * 6 / 30) and one["warp.1"] == pytest.approx(-0.4)
    assert two == pytest.approx(one)


@pytest.mark.slow
def test_one_clock_reaches_the_patterns_and_the_effects(ctx):
    """The renderer's clock is the frame's one `t`, pinned by `t_now` or
    read once from perf_counter, and the effect chain runs on that same
    number rather than on a clock of its own."""

    r = R.Renderer(ctx)
    seen = []
    r.fx.state.values["warp.1"]["on"] = True
    r.wiring = frame_runs.of_fx(r.fx.state)
    r.fx.run_one = lambda name, src, dst, t: seen.append(t)
    fbo = ctx.framebuffer(color_attachments=[ctx.texture((64, 48), 4)])
    fbo.use()
    r.draw(ViewState(nodes={SHAPE: ShapeState(form=3)}), 64, 48, t_now=2.5)
    assert seen == [2.5]
    r._t0 -= 100.0                              # the free-running clock, moved on
    r.draw(ViewState(nodes={SHAPE: ShapeState(form=3)}), 64, 48)
    assert 100.0 <= seen[1] < 101.0 and seen[1] == pytest.approx(r.now(), abs=0.5)
    fbo.release()


@pytest.mark.slow
def test_the_clock_reaches_the_shader(ctx, fxdir):
    """The uniform fx.py declares is bound each pass: a scroll of 0.25
    screens reads the source a quarter of the way along."""
    st = FxState(fxdir)
    st.values["scroll.1"].update(on=True, rate=1.0)
    chain = FxChain(ctx, st)
    assert chain.compile_all() == {}
    (src, _), (_, dst) = chain.pool((uv_flow.W, uv_flow.H))
    src.write(uv_flow.uv_source().tobytes())
    chain.run_one("scroll.1", src, dst, 1.0)
    chain.run_one("scroll.1", src, dst, 3.5)                            # dt is clamped to 0.25
    chain.run_one("scroll.1", src, dst, 3.75)                           # ... twice: 0.5 s at rate 1
    assert st.clocks["scroll.1"]["u_scroll"] == pytest.approx(0.5)
    field = uv_flow.decode(dst.read(components=4, dtype="f2"))
    # a scroll of 0.05 screens: each pixel sampled 16 px to its right
    middle = field[uv_flow.H // 2, 40:200, 0] - (np.arange(40, 200) + 0.5)
    assert np.allclose(middle, 0.05 * uv_flow.W, atol=0.5)
    chain.release()


@pytest.mark.slow
def test_the_ported_rate_knobs_step_continuously_an_hour_in(ctx):
    """A small step of a rate an hour in moves the field no further than its
    drift; warp's scale is no rate: a step re-zooms the noise cells about the
    centre. A re-zoom by a fraction f moves the noise pattern by f*r at
    radius r, so the field moves by at most about f x the frame's
    half-diagonal (the warp's displacement field does not fold), with a
    margin of 2; and the hour plays no part: with the clock standing at the
    same place, the step is the same at ten seconds as an hour in, to within
    the harness's still-frame jitter."""
    for effect, param, before, after, values in [
        ("warp", "drift", 1.0, 1.1, WARP_SEEN),
        ("tripcolour", "pulse", 1.5, 1.6, {}),
        ("warp", "speed", 1.0, 2.0, WARP_SEEN),
    ]:
        r = uv_flow.run(ctx, FxState(), effect, param, before, after, values=values)
        assert r.continuous(), (effect, param, r)
        if param == "speed":
            assert r.step < 1.0, r                          # ~0.36 px: the drift, doubled

    radius = math.hypot(uv_flow.W, uv_flow.H) / 2
    for after in (3.03, 3.3):
        r = uv_flow.run(ctx, FxState(), "warp", "scale", 3.0, after, values=WARP_SEEN)
        assert r.step <= 2.0 * (after / 3.0 - 1.0) * radius, r
        # and it slides on: neither frozen nor jumping after the step
        assert 0.01 < min(r.after) and max(r.after) < r.bound(), r
    at = {"u_drift_t": 3613.7 * 3.0 * 1.0}                          # an hour's scroll at 3, 1
    early = uv_flow.run(ctx, FxState(), "warp", "scale", 3.0, 3.3, values=WARP_SEEN, phase=10.3,
                        clocks=at)
    late = uv_flow.run(ctx, FxState(), "warp", "scale", 3.0, 3.3, values=WARP_SEEN, clocks=at)
    jitter = max(*early.rest, *late.rest)
    assert abs(late.step - early.step) <= 2.0 * jitter, (early, late)


# ---------------------------------------------------------------- the time lint

# (shader, param symbol) -> why it is still there. Empty: a new product fails.
ALLOWLIST: dict[tuple[str, str], str] = {
}

# the patterns' param symbols: a mode reads its inputs only through these
PATTERN_ACCESSORS = {"m_scale", "m_glow", "m_warp", "m_speed", "m_colour", "m_sharp", "m_hue",
                     "m_spread"}
PATTERN_PROGRAMS = {
    "face": (R.FACE_FS_HEAD, R.FACE_FS_TAIL),
    "seed": (R.SEED_FS_HEAD, R.SEED_FS_TAIL),
    "tile": (R.TILE_FS_HEAD, R.SEED_FS_TAIL),
}


def effect_pairs(name: str, source: str) -> set[tuple[str, str]]:
    """The (effect, param uniform) products in one effect file: its @param
    uniforms are the params; u_time, u_phase and its @clock uniforms are
    the times. No exemption: a param a `@clock` integrates multiplied into
    `u_phase` again is a jump, and `u_drift_t * u_drift` is the rate applied twice."""
    spec = parse(name, source)
    params = {p.uniform for p in spec.params}
    times = set(TIME_UNIFORMS) | {c.uniform for c in spec.clocks}
    return {(name, p) for f in findings(source, params, times) for p in f.params}


def pattern_pairs() -> set[tuple[str, str]]:
    """The products in the face programs as render.py assembles them
    around patterns.glsl (the face, the seed, the tile)."""
    src = R.PATTERNS_GLSL.read_text()
    out: set[tuple[str, str]] = set()
    for head, tail in PATTERN_PROGRAMS.values():
        full = R._face_fragment(head, src, tail)
        out |= {("patterns", p) for f in findings(full, PATTERN_ACCESSORS) for p in f.params}
    return out


def test_no_shipped_shader_multiplies_time_by_a_param_beyond_the_allowlist():
    """Every effect file and the patterns, against the allowlist exactly:
    a new product is a failure (integrate it with `@clock`); a pair no
    shader has any more is a stale entry to delete."""
    found: set[tuple[str, str]] = set()
    for name, spec in FxState().files.items():
        found |= effect_pairs(name, spec.source)
    found |= pattern_pairs()
    new = found - set(ALLOWLIST)
    stale = set(ALLOWLIST) - found
    assert not new, f"a shader multiplies time by a param: {sorted(new)} — integrate it (@clock)"
    assert not stale, f"ported: delete from ALLOWLIST: {sorted(stale)}"


HEAD = 'uniform float u_a; // @param 0 1 0.5 "A"\nuniform float u_b; // @param 0 1 0.5 "B"\n'


def pairs(body: str, clocks: str = "", top: str = "") -> set[str]:
    src = f"{clocks}{HEAD}{top}vec4 effect(vec2 uv) {{\n{body}\nreturn src(uv);\n}}\n"
    return {p for _, p in effect_pairs("t", src)}


# a formal parameter takes its call sites' taint, and a function's result
# carries what it returns
FUNCS = ("float shape(vec2 p, float T) { return cos(p.x + T * u_a); }\n"
         "float clock() { return u_phase * 2.0; }\n")
CLOCK = "// @clock u_t a\n"


@pytest.mark.parametrize("body, clocks, top, want", [
    ("float t = u_phase * u_a;", "", "", {"u_a"}),                      # the direct product
    ("float t = u_a * u_phase;", "", "", {"u_a"}),                      # either side
    ("float t = u_time * u_b;", "", "", {"u_b"}),                       # the wall clock too
    ("float t = u_phase / u_a;", "", "", {"u_a"}),                      # a division is a rate
    ("float t = u_phase; t *= u_a;", "", "", {"u_a"}),                  # a compound product
    ("float r = u_a; r *= u_phase;", "", "", {"u_a"}),                  # ... with the param on the left
    ("float r = u_a; r /= u_phase;", "", "", set()),                    # a param over time is no rate
    ("#define K (u_a * 2.0)\nfloat x = u_phase * K;", "", "", {"u_a"}),  # an object-like macro, expanded
    ("switch (int(u_b)) { case 1: { float t = u_phase * u_a; } break; default: break; }",
     "", "", {"u_a"}),                                                  # inside a switch
    ("float x; switch (int(u_b)) { case 0: x = u_phase * u_a; break; case 1: x = 1.0; }",
     "", "", {"u_a"}),
    ("float t = u_phase * 20.0; float x = sin(t * u_a);", "", "", {"u_a"}),    # through an alias
    ("float t = u_phase; vec2 p = (uv + vec2(t) * 0.1) * u_a;", "", "", {"u_a"}),  # a constructor is glass
    ("float r = u_a * 2.0; float x = u_phase * r;", "", "", {"u_a"}),  # a param alias too
    ("float t = u_phase * u_a; vec2 p = (uv + t) * u_b;", "", "", {"u_a", "u_b"}),  # warp's shape
    ("float x = u_a * sin(u_phase);", "", "", set()),                   # an amplitude, bounded
    ("float x = u_phase * 0.05 + u_a;", "", "", set()),                 # a phase offset
    ("float x = mod(u_phase, u_a);", "", "", set()),                    # a wrap
    ("float x = u_phase * TAU; float y = sin(uv.x * u_a + x);", "", "", set()),  # a constant rate
    ("vec2 h = hash22(uv); float x = sin(u_phase * (1.5 + h.y));", "", "", set()),  # a hash, no param
    ("float x = u_a * u_b;", "", "", set()),                            # no time at all
    # products through a user function are found
    ("float T = u_phase; float s = shape(uv, T); float c = clock() * u_b; vec4 q = src(uv) * s * c;",
     "", FUNCS, {"u_a", "u_b"}),
    # a @clock uniform is a time and nothing is exempt
    ("vec2 p = uv + vec2(u_t) * 0.1;", CLOCK, "", set()),
    ("vec2 p = uv + vec2(u_t * u_b) * 0.1;", CLOCK, "", {"u_b"}),
    ("float t = u_phase * u_a;", CLOCK, "", {"u_a"}),                   # the host integrates `a` too
    ("float t = u_time * u_a;", CLOCK, "", {"u_a"}),
    ("float t = u_phase * u_b;", CLOCK, "", {"u_b"}),
    ("vec2 p = uv + vec2(u_t * u_a) * 0.1;", CLOCK, "", {"u_a"}),       # the rate applied twice
    ("float t = u_t; t *= u_a;", CLOCK, "", {"u_a"}),
    ("float t = (u_phase + u_t) * u_a;", CLOCK, "", {"u_a"}),
])
def test_the_time_lint_finds_a_time_times_a_param_and_nothing_else(body, clocks, top, want):
    assert pairs(body, clocks, top) == want


def test_a_ported_shader_that_brings_the_product_back_is_flagged():
    """Warp and tripcolour as ported, with the old line put back beside the
    clock: every factor of the clock's rate is found again."""
    files = FxState().files
    warp = files["warp"].source
    assert effect_pairs("warp", warp) == set()
    back = warp.replace("vec2 p = centred(uv);",
                        "vec2 p = centred(uv);\n    float t = u_phase * u_drift;\n"
                        "    p += vec2(t) * 0.1 * u_scale;")
    assert back != warp
    assert effect_pairs("warp", back) == {("warp", "u_drift"), ("warp", "u_scale")}
    trip = files["tripcolour"].source
    assert effect_pairs("tripcolour", trip) == set()
    pulse = trip.replace("sin(u_pulse_t)", "sin(u_phase * u_pulse)")
    assert pulse != trip
    assert effect_pairs("tripcolour", pulse) == {("tripcolour", "u_pulse")}


# ---------------------------------------------------------------- the step an hour in

EARLY = (0.137, 0.71, 7.3, 23.1, 61.7, 97.9)    # phases, seconds at speed 1
LATE = (3613.7, 7231.9)                          # an hour and two in; not round
FACTOR = 4.0
FX_FLOOR_PX = 0.5
FX_FRACTION = 0.01                               # of a detent, for a float param
PATTERN_FLOOR = 0.5                              # levels of 255
PATTERN_FRACTION = 0.1
PATTERN_SIZE = 64
WALL_T0 = 100.0                                  # u_time where a speed of 0 leaves it


def grows(early: float, late: float, floor: float) -> bool:
    return late > FACTOR * early + floor


def declared(state: fx.FxState) -> Registry:
    """A registry with `state`'s effects declared on it: the knobs whose
    `Param.step` is the detent measured here, bound to `state.values`."""
    r = Registry()
    fx.declare(r, state)
    return r


# the shipped effects, read once for the module (collection and every test)
_SHIPPED = fx.FxState()
EFFECTS = sorted(_SHIPPED.files)


@pytest.fixture(scope="module")
def shipped() -> tuple[fx.FxState, Registry]:
    """The shipped effects declared once for the module (no GL: each test
    makes its chain on its own `ctx` and releases it). Every test leaves
    the values as it found them."""
    return _SHIPPED, declared(_SHIPPED)


# ---------------------------------------------------------------- effects

# choices that pick how an effect computes its picture, not what it shows: held
# at their defaults here, since every setting of them is the same field (each
# setting multiplies the passes this sweep runs). Mandelbrot's Size
# (its lines; a no-op at this test's 320×200), Tier (float32 direct or
# perturbation, the same picture to float32's error) and Skip black (the inside
# filled without iterating) — `tests/render/test_mandelbrot.py` holds each to the picture
# (`test_how_it_computes_never_changes_what_it_shows`). Its own long-horizon
# continuity — no clock read, drives that hold an hour, a remade reference that
# never jumps the frame — is held there too ("continuity at long horizons").
HOW = {"mandel": ("size", "tier", "skip")}
# Nest's Shape, Alternates with, Fit and Style pick what is drawn, each from the
# same four wrapped clocks; Spins picks which clock a level reads. The sweep
# runs under every Spins with the others at their defaults
# (`tests/render/test_nest.py` holds the dive and the spin to no jump in every style).
# Cymatics' and Plate's Shape and Material pick the plate, which no clock reads:
# Shimmer's is their one clock, read the same on every plate. Their sweep runs
# under every Look (Out) with those at their defaults (`tests/render/test_cymatics.py`
# holds each shape and material to the plate's physics).
DRAWN = {"nest": ("shape", "other", "fit", "style"),
         "cymatics": ("shape", "material"), "plate": ("shape", "material")}


def detent(r: Registry, state: fx.FxState, name: str, key: str) -> tuple[float, float]:
    """`key`'s value and one detent on, by the registry's own `Param.step`
    (the taper, log or linear, wrapped or not) — one down from the top,
    where a step up is a no-op. Leaves the value as it found it."""
    v = state.values[name]
    par = r[f"{name}.{key}"]
    before = v[key]
    par.step(1)
    if v[key] == before:
        par.step(-1)
    after = v[key]
    v[key] = before
    return before, after


def small_step(r: Registry, state: fx.FxState, name: str, key: str,
               fraction: float = FX_FRACTION) -> tuple[float, float]:
    """`key`'s value and a `fraction` of one detent on (`detent`); a whole
    detent for an integer."""
    before, after = detent(r, state, name, key)
    p = next((p for p in state.specs[name].params if p.key == key), None)
    if p is not None and p.integer:
        return before, after
    d = after - before
    if p is not None and p.wrap and abs(d) > (p.hi - p.lo) / 2:    # stepped over the seam
        d -= np.sign(d) * (p.hi - p.lo)
    return before, before + d * fraction


def wall(phase: float, speed: float) -> float:
    """The wall time (`u_time`) at which `phase` stands at `speed`: the
    same set, so a `u_time × param` product is as late as the phase; at
    speed 0 the phase never moved, and the wall clock is `WALL_T0`."""
    return phase / abs(speed) if speed else WALL_T0


def effect_report(ctx, state: fx.FxState, r: Registry, name: str,
                  keys=None) -> dict[str, list[tuple[float, float]]]:
    """key → [(early, late)] step sizes, px, one pair per setting of the
    effect's choices, for effect `name` on `state`
    (declared on `r`): every amount-type param but the one stepped at half
    its range, so the effect shows (their defaults are calm); a
    second picture on the aux input (`uv_flow.uv_mirror`)."""
    name = name if "." in name else f"{name}.1"         # (a file's first node)
    spec = state.specs[name]
    v = state.values[name]
    rest = dict(v)
    keys = keys or [*(["speed"] if spec.timed else []),
                    *[p.key for p in spec.params if not p.choices]]
    chain = fx.FxChain(ctx, state)
    aux = ctx.texture((uv_flow.W, uv_flow.H), 4, dtype="f2")
    out = {}
    try:
        (src, _), (_, dst) = chain.pool((uv_flow.W, uv_flow.H))
        src.write(uv_flow.uv_source().tobytes())
        aux.write(uv_flow.uv_mirror().tobytes())
        held = (*HOW.get(name, ()), *DRAWN.get(name.split(".")[0], ()))
        choices = [p for p in spec.params if p.choices and p.key not in held]
        for key in keys:
            # under every setting of the effect's choices (a knob may act
            # in one mode only: blend's key is the luma key's)
            for pick in itertools.product(*(range(len(c.choices)) for c in choices)):
                v.clear()
                v.update(rest)
                v.update({p.key: p.hi / 2 for p in spec.params if p.amount and p.key != key})
                v.update({c.key: i for c, i in zip(choices, pick, strict=True)})
                v.update(on=True, mix=1.0)
                a, b = small_step(r, state, name, key)
                speed = v["speed"]
                e = max(uv_flow.jump(chain, src, dst, name, key, a, b, ph, wall(ph, speed), aux)
                        for ph in EARLY)
                l = min(uv_flow.jump(chain, src, dst, name, key, a, b, ph, wall(ph, speed), aux)
                        for ph in LATE)
                out.setdefault(key, []).append((e, l))
        assert not chain.errors, chain.errors
    finally:
        v.clear()
        v.update(rest)
        aux.release()
        chain.release()
    return out


# Mandelbrot's sweep (twenty knobs under four settings of its choices, each
# at 512 steps) runs near three minutes on a software GL, past the run's
# per-test timeout, whose thread method ends the whole worker.
SLOW_EFFECTS = {"mandel": 480}


@pytest.mark.slow
@pytest.mark.parametrize("name", [
    pytest.param(n, marks=pytest.mark.timeout(SLOW_EFFECTS[n])) if n in SLOW_EFFECTS else n
    for n in EFFECTS])
def test_every_knob_of_every_effect_steps_the_same_an_hour_in(ctx, shipped, name):
    """Each param's small step, late against early: no growth. A failure
    names the param and both sizes; the fix is the shader's: integrate a
    rate (`// @clock`) or add a time offset after the param scales the
    coordinate, never before."""
    state, r = shipped
    report = effect_report(ctx, state, r, name)
    bad = {k: [(round(e, 3), round(l, 3)) for e, l in pairs if grows(e, l, FX_FLOOR_PX)]
           for k, pairs in report.items()}
    bad = {k: x for k, x in bad.items() if x}
    assert not bad, f"{name}: a step lands further the longer the set runs " \
                    f"(key: (early px, late px)): {bad}"


# ---------------------------------------------------------------- the tapers

@pytest.fixture(scope="module")
def reg():
    r = Registry()
    declare(r, FxState())
    return r


def test_speed_and_amount_params_are_on_their_tapers(reg):
    """Every flagged amount param sits on its amount taper, every timed effect's
    `speed` is on `T_SPEED`, and `mix` and the shape params keep their
    ranges."""
    state = FxState()
    amounts = {f"{n}.{p.key}": p for n, spec in state.specs.items()
               for p in spec.params if p.amount}
    assert amounts
    for pid, p in amounts.items():
        par = reg[pid]
        assert par.taper is fx.amount_taper(p.hi), pid
        assert (par.lo, par.steps) == (0.0, 200) and par.taper.map(par.steps) == par.hi, pid
    speeds = {p.id for p in reg if p.taper is fx.T_SPEED}
    assert speeds == {f"{n}.speed" for n, spec in state.specs.items() if spec.timed}
    for pid in speeds:
        p = reg[pid]
        assert (p.lo, p.hi, p.steps) == (-8.0, 8.0, 400)
    tapered = {p.id for p in reg if p.taper is not None}
    assert tapered == set(amounts) | speeds
    for pid in ("warp.1.mix", "warp.1.scale", "warp.1.drift", "kaleido.1.swirl",
                "hueturn.1.paint", "zoomblur.1.glow"):
        assert reg[pid].taper is None, pid
    assert reg["warp.1.scale"].log


def test_a_seven_bit_knob_reaches_a_twentieth_of_the_speed_and_the_amount(reg):
    """An APC knob (128 values through `set_norm`) lands 0.05x and 5 % of an
    amount's range within a step; on linear ranges 0.05x was 0.003 of the
    throw, under one MIDI value."""
    speed, amount = reg["warp.1.speed"], reg["warp.1.amount"]
    hits = [speed.base for k in range(128) if (speed.set_norm(k / 127) or True)
            and 0.045 <= speed.base <= 0.055]
    assert hits, "no knob value lands 0.05×"
    speed.set_norm(0.5)
    assert speed.base == 0.0 and speed.text() == "stop"
    speed.set_norm(1.0)
    assert speed.base == 8.0 and speed.text() == "+8.00×"
    speed.set_norm(0.0)
    assert speed.base == -8.0
    hits = [amount.base for k in range(128) if (amount.set_norm(k / 127) or True)
            and 0.09 <= amount.base <= 0.11]
    assert hits, "no knob value lands 5 % of warp amount"
    amount.set_norm(0.0)
    assert amount.base == 0.0 and amount.text() == "0"
    assert fx.fmt_speed(0.05) == "+0.050×" and fx.fmt_speed(-0.25) == "-0.25×"
    assert fx.fmt_amount(0.0016) == "0.0016" and fx.fmt_amount(16) == "16"


@pytest.mark.parametrize("pid", ["flow.1.detail", "cells.1.scale"])
def test_a_log_params_readout_tells_its_low_values_apart(reg, pid):
    """A log range reaching down past its readout's decimals never prints a
    value as zero, and each quarter of the travel reads differently."""
    p = reg[pid]
    shown = []
    for u in (0.0, 0.25, 0.5, 0.75, 1.0):
        p.set_norm(u)
        assert float(p.text()) == pytest.approx(p.base, rel=0.006)
        shown.append(p.text())
    assert len(set(shown)) == len(shown), shown
