"""The tap-tempo clock (tempo.py): burst math and a downbeat that a tempo
change never moves."""

import pytest

from hyperspace.lfo import SHAPES, SYNCS, LFOs
from hyperspace.tempo import GAP, METERS, Clock


def taps(clock, bpm, n, start=0.0):
    """n taps at `bpm` from `start`; returns the time of the last one."""
    step = 60.0 / bpm
    for k in range(n):
        clock.tap(start + k * step)
    return start + (n - 1) * step


def burst(bpm, n, start=0.0):
    """The times of n taps at `bpm` from `start`."""
    return [start + k * 60.0 / bpm for k in range(n)]


_AFTER_GAP = GAP + 0.5
_NEW_BURST = burst(90, 4, _AFTER_GAP)
_LATE = _NEW_BURST[-1] + GAP + 0.1
_SIXTY = burst(120, 60)
_EIGHT_MORE = burst(128, 8, _SIXTY[-1] + 60 / 128)


# a float bpm is asserted exactly, an approx one within its tolerance
@pytest.mark.parametrize("times, bpm, n_taps", [
    pytest.param([0.0], 120.0, None, id="one-tap-is-no-interval"),
    pytest.param([0.0, 0.0], 120.0, None, id="two-in-one-instant"),
    pytest.param([0.0, 0.0, *_NEW_BURST], pytest.approx(90.0), 4, id="a-gap-starts-a-new-burst"),
    pytest.param([0.0, 0.0, *_NEW_BURST, _LATE], pytest.approx(90.0), 1, id="too-late-is-a-burst-of-one"),
    pytest.param([0.0, 0.0, *_NEW_BURST, _LATE, *burst(128, 2, _LATE + 60 / 128)],
                 pytest.approx(128.0), 3, id="two-more-make-three-at-128"),
    pytest.param(_SIXTY, pytest.approx(120.0), 60, id="half-a-minute-at-120"),
    pytest.param([*_SIXTY, *_EIGHT_MORE], pytest.approx(128.0), 68, id="eight-at-128-take-over"),
    pytest.param([*_SIXTY, *_EIGHT_MORE, *burst(128, 3, _EIGHT_MORE[-1] + 60 / 128)],
                 pytest.approx(128.0), 71, id="and-stay-there"),
    pytest.param([0.0, 0.05], 300.0, None, id="clamped-high"),
    pytest.param([0.0, 1.9], pytest.approx(60 / 1.9), None, id="slow-but-one-burst"),
])
def test_a_tap_burst_sets_the_bpm_from_its_last_eight_intervals(times, bpm, n_taps):
    c = Clock(bpm=120, now=lambda: 0.0)
    for t in times:
        c.tap(t)
    assert c.bpm == bpm
    if n_taps is not None:
        assert len(c.taps) == n_taps


@pytest.mark.parametrize("nudge, trigger_at, via, bpm, n_taps, t_change, later", [
    pytest.param(0.25, None, "taps", 140.0, 4, 20.0 + 60 / 140, 2 * 60 / 140,
                 id="untriggered-tap"),
    pytest.param(0.0, 10.0, "taps", 150.0, 3, 20.0 + 60 / 150, 2.0, id="retap-no-nudge"),
    pytest.param(0.25, 10.0, "taps", 150.0, 3, 20.0 + 60 / 150, 2.0,
                 id="retap-positive-nudge"),
    pytest.param(-0.4, 10.0, "taps", 150.0, 3, 20.0 + 60 / 150, 2.0,
                 id="retap-negative-nudge"),
    pytest.param(0.0, 0.0, "panel", 90.0, 0, 7.3, 1.0, id="panel-set-bpm"),
])
def test_a_bpm_change_never_moves_the_downbeat(nudge, trigger_at, via, bpm, n_taps, t_change,
                                               later):
    c = Clock(now=lambda: 0.0)
    c.nudge = nudge
    if trigger_at is None:
        assert c.t0 == 0.0                              # construction time
        before10 = c.beat(10.0)
        taps(c, 120, 4, start=10.0)                     # 120 is the default: no change
        assert c.t0 == 0.0 and c.beat(10.0) == pytest.approx(before10)
    else:
        c.trigger(trigger_at)
        assert c.beat(trigger_at) == pytest.approx(0.0, abs=1e-12)
    before = c.beat(t_change)
    if trigger_at is None:                              # 2 beats a second, plus the nudge
        assert before == pytest.approx(t_change * 2.0 + 0.25)
    if via == "taps":
        last = taps(c, bpm, n_taps, start=20.0)
    else:
        c.set_bpm(bpm, t_change)
    assert c.bpm == pytest.approx(bpm) and c.nudge == nudge
    # the beat at the change is what the old tempo brought it to; from there
    # it runs at the new one
    assert c.beat(t_change) == pytest.approx(before, rel=1e-9)
    assert c.beat(t_change + 1.0) == pytest.approx(before + bpm / 60)
    assert c.beat(t_change + later) == pytest.approx(before + later * bpm / 60)
    if trigger_at is None:
        assert c.beat(last) != pytest.approx(0.0, abs=0.05)   # the tap is not the "one"
    if via == "panel":
        c.set_bpm(bpm, 8.0)                             # the same tempo: nothing moves
        assert c.beat(8.0) == pytest.approx(before + 0.7 * bpm / 60)


def test_a_tap_changes_a_synced_lfos_rate_not_its_place():
    # before any trigger a bar-long LFO runs from the clock's construction time
    c, lfos = Clock(now=lambda: 0.0), LFOs()
    bar = lfos[0]
    bar.sync, bar.shape = SYNCS.index("1 bar"), SHAPES.index("saw")
    dt, t = 1 / 60, 0.0
    while t < 3.3 - 1e-9:
        t += dt
        lfos.step(dt, t, c)
    for k in range(4):                                  # taps at 140 between frames
        c.tap(3.3 + k * 60 / 140)
        x = bar.x
        t = 3.3 + k * 60 / 140
        lfos.step(0.0, t, c)
        # continuous: at most the distance the wave ran since the last frame
        assert (bar.x - x) % 1.0 < 60 / 140 * 140 / 60 / 4 + 1e-9
    assert c.t0 != pytest.approx(3.3, abs=0.05)         # no tap became the downbeat
    assert bar.x != pytest.approx(0.0, abs=0.05)

    # a triggered clock: the readout changes, the wave does not jump, and the
    # trigger then zeroes the synced LFO and leaves the Hz one alone
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.trigger(0.0)
    lfos = LFOs()
    bar, hz = lfos[0], lfos[1]
    bar.sync = SYNCS.index("1 bar")
    bar.depth = hz.depth = 1.0
    bar.shape = hz.shape = SHAPES.index("saw")
    hz.rate = 0.7
    t = 0.0
    while t < 3.3 - 1e-9:
        t += dt
        lfos.step(dt, t, c)
    x_bar, x_hz = bar.x, hz.x
    assert 0.0 < x_bar < 1.0
    t2 = 3.3 + 60 / 140
    for k in range(3):
        c.tap(3.3 + k * 60 / 140)
    t = 3.3 + 2 * 60 / 140
    assert c.bpm == pytest.approx(140.0)
    expected = (x_bar + (t2 - 3.3) * 120 / 60 / 4 + (t - t2) * 140 / 60 / 4) % 1.0
    lfos.step(dt, t, c)
    assert bar.x == pytest.approx(expected, abs=1e-9)
    assert bar.x != pytest.approx(0.0, abs=0.05)
    c.tick(t + 0.4)
    lfos.trigger(c)
    lfos.step(dt, t + 0.4, c)
    assert bar.x == 0.0 and bar.out == pytest.approx(0.0)  # saw at -1
    assert hz.x == pytest.approx((x_hz + 2 * dt * 0.7) % 1.0, abs=1e-6)   # two more steps
    assert hz.x != pytest.approx(0.0, abs=0.05)


@pytest.mark.parametrize("meter, n, groups, accents", [
    ("4/4", 4, (4,), (0,)),
    ("3/4", 3, (3,), (0,)),
    ("5/4", 5, (3, 2), (0, 3)),
    ("6/8", 6, (3, 3), (0, 3)),
    ("7/8", 7, (2, 2, 3), (0, 2, 4)),
    ("12/8", 12, (3, 3, 3, 3), (0, 3, 6, 9)),
])
def test_a_meter_sets_the_bars_beats_and_how_it_is_felt(meter, n, groups, accents):
    c = Clock(now=lambda: 0.0)
    c.set_meter(METERS.index(meter))
    assert (c.meter_words, c.beats_per_bar, c.groups(), c.accents()) == (meter, n, groups,
                                                                          accents)
    assert sum(groups) == n


def test_a_new_meter_cuts_the_bar_anew_and_moves_no_beat():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.trigger(0.0)
    t = 3.5                                       # seven beats in
    assert c.bar(t) == pytest.approx(3.0)         # 4/4: beat 4 of bar 2
    c.set_meter(METERS.index("3/4"))
    assert c.beat(t) == pytest.approx(7.0) and c.t0 == 0.0
    assert c.bar(t) == pytest.approx(1.0)         # 3/4: beat 2 of bar 3
    c.set_meter(99)
    assert c.meter_words == METERS[-1]            # out of range is clamped


def test_a_bar_long_lfo_spans_the_bar_in_any_meter():
    c, lfos = Clock(bpm=120.0, now=lambda: 0.0), LFOs()
    c.set_meter(METERS.index("3/4"))
    c.trigger(0.0)
    bar = lfos[0]
    bar.sync, bar.shape = SYNCS.index("1 bar"), SHAPES.index("saw")
    lfos.step(1 / 60, 0.0, c)
    assert bar.x == 0.0
    lfos.step(1 / 60, 0.75, c)                    # a beat and a half at 120: half a 3/4 bar
    assert bar.x == pytest.approx(0.5)
    lfos.step(1 / 60, 1.5, c)                     # three beats: the bar wave is back at 0
    assert bar.x == pytest.approx(0.0)
    c.set_meter(METERS.index("4/4"))
    lfos.step(1 / 60, 2.0, c)                     # four beats: a 4/4 bar, on the one
    assert bar.x == pytest.approx(0.0)
