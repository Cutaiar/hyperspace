"""Run, restart, the global trigger, and the seq: lanes the router reads."""

import pytest
from support.modulator_wiring import frame as wiring_frame
from support.modulator_wiring import rig as wiring_rig

from hyperspace import envelope as E
from hyperspace.sequencer import LANES, SPANS, STEPS

from ._3 import at_60fps, frames, rig


def _a_new_epoch_on_the_clock():
    """The clock's trigger, then the sequencer's pass at that time."""
    clock, seq, log = rig()
    clock.nudge = 0.1                                  # the trigger folds it in
    frames(seq, clock, log, at_60fps(0.0, 1.3))
    assert log.indexes()[-1] == 5
    e = clock.epoch
    clock.trigger(1.3)
    assert clock.epoch == e + 1
    frames(seq, clock, log, [1.3])
    assert log.indexes()[-1] == 0 and log.times()[-1] == pytest.approx(1.3)
    frames(seq, clock, log, [1.3 + i / 60 for i in range(1, 20)])
    assert log.indexes()[-1] == 1 and log.times()[-1] == pytest.approx(1.55)


def _lfo_trigger_through_the_router(after_the_pass, no_lfo=False):
    """lfo.trigger fired before the frame's pass fires step 0 that frame at its t; fired
    after it (the panel's chip), it is held and fires step 0 at the next frame's t —
    with no LFO in the patch too."""
    r = wiring_rig()
    if no_lfo:
        r.lfos.set([])
    r.seq.run = True
    r.seq.lanes[0].steps = [(j + 1) / 10 for j in range(STEPS)]   # step j has (j + 1) / 10
    fired = []
    fire = r.envs.fire

    def spy(n, **kw):
        fired.append((n, kw["at"], kw["velocity"]))
        return fire(n, **kw)

    r.envs.fire = spy
    for i in range(78):                                # to 1.3 s: steps 0-5
        wiring_frame(r, i / 60)
    assert fired[-1] == (1, pytest.approx(1.25), 0.6)
    e = r.clock.epoch
    if after_the_pass:
        wiring_frame(r, 1.3)
        n = len(fired)
        r.reg["lfo.trigger"].fire()
        assert r.clock.epoch == e and len(fired) == n  # held for the next frame
        t0 = 1.3 + 1 / 60
    else:
        n = len(fired)
        r.reg["lfo.trigger"].fire()
        t0 = 1.3
    wiring_frame(r, t0)
    assert r.clock.epoch == e + 1
    assert fired[n:] == [(1, pytest.approx(t0), 0.1)]
    for k in range(1, 19):
        wiring_frame(r, t0 + k / 60)
    assert fired[-1] == (1, pytest.approx(t0 + 0.25), 0.2)


@pytest.mark.parametrize("how", ["clock", "before_the_pass", "after_the_pass",
                                 "before_the_pass_no_lfo", "after_the_pass_no_lfo"])
def test_the_global_trigger_fires_step_zero_that_frame_at_its_time(how):
    if how == "clock":
        _a_new_epoch_on_the_clock()
    else:
        _lfo_trigger_through_the_router(how.startswith("after_the_pass"),
                                        no_lfo=how.endswith("no_lfo"))


def test_seq_restart_shifts_the_grid_until_a_global_trigger_clears_it():
    clock, seq, log = rig()
    frames(seq, clock, log, [0.0, 0.1])
    seq.restart()
    frames(seq, clock, log, [0.1])
    assert log.indexes()[-1] == 0 and log.times()[-1] == pytest.approx(0.1)
    frames(seq, clock, log, [0.1 + i / 60 for i in range(1, 20)])
    assert log.times()[2] == pytest.approx(0.35)        # the grid rides 0.1 s late
    clock.trigger(0.5)
    frames(seq, clock, log, [0.5, 0.76])
    assert seq.shift == 0.0
    assert log.times()[-2:] == pytest.approx([0.5, 0.75])


def test_stopped_fires_nothing_and_run_waits_for_the_next_boundary():
    clock, seq, log = rig(run=False)
    frames(seq, clock, log, at_60fps(0.0, 0.6))
    assert log.calls == [] and seq.playhead is None
    seq.run = True                                     # mid step 2
    frames(seq, clock, log, [0.6])
    assert log.calls == [] and seq.playhead == 2
    frames(seq, clock, log, [0.6 + i / 60 for i in range(1, 10)])
    assert log.indexes()[0] == 3 and log.times()[0] == pytest.approx(0.75)


def _release_once_per_lane_on_the_stop_edge():
    clock, seq, log = rig()
    released = []

    def rel(lane, env, at):
        released.append((lane, env, at))

    frames(seq, clock, log, [0.0, 0.1], rel)
    assert released == [] and not seq.stopped
    seq.run = False
    frames(seq, clock, log, [0.3], rel)
    assert seq.stopped and released == [(i, i + 1, 0.3) for i in range(LANES)]
    assert len(log.calls) == 1                         # step 1 at 0.25 did not fire
    frames(seq, clock, log, [0.4], rel)
    assert not seq.stopped and len(released) == LANES


def _a_gate_mode_note_on_the_real_envelopes(stop):
    """Through the router onto the real envelopes: a gate-mode note the pattern opened falls
    from the stop frame; left running it holds its sustain until its gate closes."""
    r = wiring_rig()
    r.seq.span = SPANS.index("4 bars")                 # a step is 1 s at 120 BPM
    r.seq.gate = 1.0                                   # the note's gate: a whole step
    r.seq.run = True
    r.seq.lanes[0].steps = [1.0] + [0.0] * (STEPS - 1)
    e = r.envs.voice(1)
    assert e.mode == E.GATE
    for t in (0.0, 0.1, 0.25):
        wiring_frame(r, t)
    assert e.stage == E.SUSTAIN and e.out == pytest.approx(e.sustain)
    r.seq.run = not stop
    wiring_frame(r, 0.3)
    if stop:
        assert e.stage == E.RELEASE and e.out == pytest.approx(e.sustain)
        wiring_frame(r, 0.3 + e.rel / 2)               # half way down the release
        assert e.out == pytest.approx(e.sustain / 2)
    else:
        assert e.stage == E.SUSTAIN
        wiring_frame(r, 0.3 + e.rel / 2)
        assert e.stage == E.SUSTAIN and e.out == pytest.approx(e.sustain)


@pytest.mark.parametrize("how", ["release_callback", "gate_note_stopped", "gate_note_running"])
def test_stopping_releases_every_lanes_envelope_once(how):
    if how == "release_callback":
        _release_once_per_lane_on_the_stop_edge()
    else:
        _a_gate_mode_note_on_the_real_envelopes(stop=how == "gate_note_stopped")


def test_seq_pulses_carry_the_velocity_on_the_firing_frame_only():
    clock, seq, log = rig()
    frames(seq, clock, log, [0.0])
    assert seq.pulses == [0.1, 0.0, 0.0, 0.0, 0.0]
    frames(seq, clock, log, [0.1])
    assert seq.pulses == [0.0] * LANES

    class Router:
        def __init__(self):
            self.labels, self.rests = {}, {}

        def feed(self, scheme, values):
            self.fed = (scheme, list(values))

    frames(seq, clock, log, [0.26])
    r = Router()
    seq.publish(r)
    assert r.fed == ("seq", [0.2, 0.0, 0.0, 0.0, 0.0])
    assert r.labels["seq"] == [f"Seq {i}" for i in range(1, 6)]
    assert r.rests["seq"] == [0.0] * LANES
