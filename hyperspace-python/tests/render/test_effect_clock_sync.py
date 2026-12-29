"""A timed effect's clock runs free at its speed, or locked to a division of the
tempo or to an LFO's cycle; an effect that does not move with time has no clock
params at all."""

from __future__ import annotations

import math

import pytest

from hyperspace.fx import FX_DIR, FxState, declare, parse
from hyperspace.lfo import LFOs
from hyperspace.modspec import CLOCK_DIVISIONS, CLOCK_MODES
from hyperspace.params import Registry
from hyperspace.tempo import Clock

FREE, TEMPO, BY_LFO = range(len(CLOCK_MODES))
CLOCK_KEYS = ("speed", "clock", "division", "lfo")

SCROLL = """// @cycle 4
// @clock u_scroll rate
uniform float u_rate;    // @param 0 8 1 "Rate"
vec4 effect(vec2 uv) { return src(uv + vec2(u_scroll + u_phase, 0.0)); }
"""


def rig(tmp_path, bpm=120.0):
    (tmp_path / "_lib.glsl").write_text((FX_DIR / "_lib.glsl").read_text())
    (tmp_path / "scroll.glsl").write_text(SCROLL)
    fx = FxState(tmp_path)
    clock, lfos = Clock(bpm, now=lambda: 0.0), LFOs(n=1)
    fx.follow(clock, lfos)
    return fx, fx.values["scroll.1"], clock, lfos


def at(fx, clock, t):
    clock.tick(t)
    fx.advance(0.0)
    return fx.phase["scroll.1"], fx.clocks["scroll.1"]["u_scroll"]


def test_only_an_effect_that_moves_with_time_has_clock_params():
    fx = FxState()
    reg = Registry()
    declare(reg, fx)
    for name, moves in (("kaleido.1", True), ("warp.1", True), ("bloom.1", False),
                        ("palette.1", False)):
        assert [f"{name}.{k}" in reg for k in CLOCK_KEYS] == [moves] * len(CLOCK_KEYS), name
        assert f"{name}.mix" in reg


def test_a_phase_named_only_in_a_comment_is_no_clock():
    src = "// u_phase\n/* u_phase */\nvec4 effect(vec2 uv) { return src(uv); }\n"
    assert not parse("still", src).timed


@pytest.mark.parametrize("division, beats", [("1 bar", 4.0), ("1/4", 1.0), ("1/16", 0.25)])
def test_on_tempo_one_cycle_takes_the_division_and_starts_on_the_downbeat(tmp_path, division, beats):
    fx, v, clock, _ = rig(tmp_path)
    v["clock"], v["division"] = TEMPO, CLOCK_DIVISIONS.index(division)
    clock.trigger(10.0)
    assert at(fx, clock, 10.0) == pytest.approx((0.0, 0.0))
    one = beats * 0.5           # seconds at 120 bpm
    assert at(fx, clock, 10.0 + one) == pytest.approx((4.0, 4.0))


def test_the_trigger_puts_a_synced_clock_back_on_the_one(tmp_path):
    fx, v, clock, _ = rig(tmp_path)
    v["clock"] = TEMPO
    at(fx, clock, 0.7)
    clock.trigger(1.3)
    assert at(fx, clock, 1.3) == pytest.approx((0.0, 0.0))


def test_a_rate_step_while_synced_changes_the_rate_and_not_the_place(tmp_path):
    fx, v, clock, _ = rig(tmp_path)
    v["clock"] = TEMPO
    _, before = at(fx, clock, 33.0)
    v["rate"] = 3.0
    assert at(fx, clock, 33.0)[1] == pytest.approx(before)
    assert at(fx, clock, 35.0)[1] - before == pytest.approx(3.0 * 4.0)     # one bar


def test_on_an_lfo_the_clock_follows_its_cycles(tmp_path):
    fx, v, clock, lfos = rig(tmp_path)
    v["clock"], v["lfo"] = BY_LFO, 1
    lf = lfos[0]
    lf.rate = 0.25
    for k in range(5):                      # four seconds: one cycle
        t = float(k)
        clock.tick(t)
        lfos.begin(t, clock)
        lfos.step_one(0, 0.0 if k == 0 else 1.0, t, clock)
        fx.advance(0.0)
    assert fx.phase["scroll.1"] == pytest.approx(4.0 * lf.cycles)
    assert lf.cycles == pytest.approx(1.0)


def test_a_removed_lfo_holds_the_clock_still(tmp_path):
    fx, v, clock, _ = rig(tmp_path)
    v["clock"], v["lfo"] = BY_LFO, 9
    fx.phase["scroll.1"] = 2.5
    clock.tick(1.0)
    fx.advance(1.0)
    assert fx.phase["scroll.1"] == 2.5


def test_free_again_it_carries_on_from_where_the_sync_left_it(tmp_path):
    fx, v, clock, _ = rig(tmp_path)
    v["clock"] = TEMPO
    was, _ = at(fx, clock, 5.0)
    v["clock"], v["speed"] = FREE, 1.0
    fx.advance(0.1)
    assert fx.phase["scroll.1"] == pytest.approx(was + 0.1)
    assert math.isfinite(fx.clocks["scroll.1"]["u_scroll"])
