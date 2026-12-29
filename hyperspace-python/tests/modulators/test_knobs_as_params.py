"""The modulators' knobs as registry params: declared, modulatable, persisted, and the pattern."""

import pytest

from hyperspace import envelope as E
from hyperspace.envelope import Envelope
from hyperspace.lfo import SHAPES, SYNCS, LFOs
from hyperspace.lfo import register as register_lfo
from hyperspace.params import Kind, Registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.sequencer import SPANS, STEPS
from hyperspace.tempo import METERS, Clock
from hyperspace.tempo import register as register_tempo

from ._3 import Log, registered

approx = pytest.approx


def env(**kw):
    """Linear, round numbers: attack 1, hold 0.5, decay 1, sustain 0.5, release 2."""
    base = {"attack": 1.0, "hold": 0.5, "decay": 1.0, "sustain": 0.5, "rel": 2.0, "curve": 0.0}
    base.update(kw)
    return Envelope(**base)


KNOB_KINDS = {
    "mode": Kind.ENUM, "attack": Kind.CONTINUOUS, "hold": Kind.CONTINUOUS,
    "decay": Kind.CONTINUOUS, "sustain": Kind.CONTINUOUS, "release": Kind.CONTINUOUS,
    "curve": Kind.CONTINUOUS, "sync": Kind.ENUM, "retrig": Kind.ENUM,
    "amount": Kind.CONTINUOUS, "velocity": Kind.CONTINUOUS,
    "attack_curve": Kind.CONTINUOUS, "decay_curve": Kind.CONTINUOUS,
    "release_curve": Kind.CONTINUOUS,
}


def test_every_envelope_knob_is_a_modulatable_persistent_param():
    reg, e = Registry(), Envelope()
    E.declare(reg, 3, e)
    ids = {f"env.3.{k}" for k in (*E.KNOBS, "fire", "gate")}
    assert set(reg.ids()) == ids and len(ids) == 16
    for k, kind in KNOB_KINDS.items():
        p = reg[f"env.3.{k}"]
        assert (p.kind, p.group, p.persist, p.modulatable) == (kind, "env", True, True), k
        assert p.label == f"env 3 {k.replace('_curve', ' bend')}"
    assert reg["env.3.fire"].kind is Kind.TRIGGER and reg["env.3.fire"].modulatable
    g = reg["env.3.gate"]
    assert g.kind is Kind.TOGGLE and g.modulatable and not g.persist
    for k in ("attack", "hold", "decay", "release"):
        p = reg[f"env.3.{k}"]
        assert (p.lo, p.hi, p.log) == (0.001, 8.0, True)
    assert reg["env.3.mode"].names == ["gate", "one-shot"]
    assert reg["env.3.sync"].names == ["s", "beats"]
    assert reg["env.3.retrig"].names == ["legato", "reset"]
    assert set(reg.snapshot()) == {f"env.3.{k}" for k in E.KNOBS}
    n = len(reg)
    E.declare(reg, 3, e)                       # a second call is a no-op
    assert len(reg) == n


def test_the_envelope_params_write_the_voice():
    reg, e = Registry(), Envelope()
    E.declare(reg, 1, e)
    reg["env.1.attack"].set_value(2.0)
    reg["env.1.mode"].set(1)
    reg["env.1.curve"].set_value(-0.5)
    assert (e.attack, e.mode, e.curve) == (2.0, E.ONE_SHOT, -0.5)
    reg["env.1.sync"].set(1)
    assert e.sync == 1
    reg.restore({"env.1.decay": 0.5})
    assert e.decay == 0.5


def test_a_modulated_fire_fires_once_per_rising_edge():
    reg, e = Registry(), env()
    E.declare(reg, 1, e)
    p = reg["env.1.fire"]
    for u in (1.0, 1.0, 0.0, 1.0):
        p.modulate(u)
        reg.apply()
    assert e.note == 0 and len(e.events) == 2  # two rising edges
    e.step(0.0)
    assert e.note == 2


def test_the_gate_toggle_acts_only_on_its_edges():
    reg, e = Registry(), env(rel=1.0)
    E.declare(reg, 1, e)
    g = reg["env.1.gate"]
    g.set(True)
    e.step(0.0)
    assert e.step(3.0) == approx(0.5) and e.stage == E.SUSTAIN
    g.set(False)
    e.step(3.0 + 1e-9)
    assert e.stage == E.RELEASE

    reg, e = Registry(), env()
    E.declare(reg, 1, e)
    g = reg["env.1.gate"]
    for u in (1.0, 1.0, 1.0):                  # written every frame, fired once
        g.modulate(u)
        reg.apply()
    assert e.held and len(e.events) == 1
    g.modulate(0.0)
    reg.apply()
    assert not e.held and [ev[2] for ev in e.events] == [0, 1]   # fire, release


def _lfo_rig():
    reg = Registry()
    c = Clock(now=lambda: 0.0)
    lfos = LFOs(seed=1)
    register_tempo(reg, c)
    register_lfo(reg, lfos, c)
    register_lfo(reg, lfos, c)                  # idempotent
    return reg, c, lfos


def test_every_lfo_knob_is_modulatable_and_persistent_and_the_triggers_ownable():
    reg, c, _ = _lfo_rig()
    ids = [p.id for p in reg.group("lfo")]
    assert ids[0] == "lfo.trigger"
    for n in range(1, 5):
        for k in ("shape", "rate", "sync", "depth", "phase", "reset"):
            assert f"lfo.{n}.{k}" in reg
    knobs = [p for p in reg.group("lfo") if p.kind is not Kind.TRIGGER]
    assert len(knobs) == 20 and all(p.modulatable and p.persist for p in knobs)
    triggers = [p for p in reg.group("lfo") if p.kind is Kind.TRIGGER]
    assert len(triggers) == 5 and all(p.modulatable for p in triggers)
    rate = reg["lfo.1.rate"]
    assert rate.log and (rate.lo, rate.hi) == (0.01, 20.0)
    assert reg["lfo.1.shape"].names == SHAPES and reg["lfo.1.sync"].names == SYNCS
    assert "lfo.1.reset" not in reg.snapshot("lfo") and "lfo.1.depth" in reg.snapshot("lfo")
    # the trigger carries the beat light the METRONOME LED shows
    trig = reg["lfo.trigger"]
    c.tick(0.0)
    assert trig.get() is True
    c.tick(0.25)
    assert trig.get() is False


def test_the_tempo_group_keeps_bpm_out_of_the_patch():
    reg = Registry()
    c = Clock(now=lambda: 0.0)
    register_tempo(reg, c)
    register_tempo(reg, c)                      # idempotent
    bpm, tap, nudge = reg["tempo.bpm"], reg["tempo.tap"], reg["tempo.nudge"]
    assert bpm.kind is Kind.CONTINUOUS and bpm.persist and bpm.lo == 20 and bpm.hi == 300
    assert tap.kind is Kind.TRIGGER and not tap.modulatable
    assert nudge.kind is Kind.CONTINUOUS and not nudge.persist and (nudge.lo, nudge.hi) == (-0.5, 0.5)
    assert {p.group for p in reg.group("tempo")} == {"tempo"}
    bpm.set_value(100.0)
    assert c.bpm == 100.0
    nudge.step(1)                                # the APC's NUDGE +: a hundredth
    assert c.nudge == pytest.approx(0.01)
    c.tick(1.0)
    tap.fire()
    c.tick(1.5)
    tap.fire()
    assert c.bpm == pytest.approx(120.0)
    meter = reg["tempo.meter"]
    assert meter.kind is Kind.ENUM and meter.persist and not meter.modulatable
    meter.set(METERS.index("7/8"))
    assert c.beats_per_bar == 7
    # a nudge doesn't come back at launch; the tempo and the meter do
    assert reg.snapshot("tempo") == {"tempo.bpm": 120.0, "tempo.meter": METERS.index("7/8")}


def test_a_performer_on_tap_tempo_is_dormant_but_one_on_the_trigger_fires():
    reg, c, lfos = Registry(), Clock(now=lambda: 0.0), LFOs()
    register_tempo(reg, c)
    register_lfo(reg, lfos, c)
    assert not reg["tempo.tap"].modulatable and reg["lfo.trigger"].modulatable
    table = Bindings([Binding("ext:0", "tempo.tap", "push", 1.0),
                      Binding("ext:1", "lfo.trigger", "push", 1.0)])
    router = Router(reg, table)
    for k, u in enumerate((0.0, 1.0, 0.0, 1.0)):       # two rising edges each
        c.tick(1.0 + k * 0.5)
        router.feed("ext", [u, u])
        router.modulate()
        reg.apply()
        if u:
            assert c.t0 == pytest.approx(1.0 + k * 0.5)   # the trigger fired
    assert c.taps == []                                  # tap tempo never did


def test_the_sequencer_registers_its_grid_and_globals():
    reg, _, _ = registered()
    ids = [p.id for p in reg.group("seq")]
    want = [f"seq.{l}.{s}" for l in range(1, 6) for s in range(1, STEPS + 1)]
    want += [f"seq.{l}.{k}" for l in range(1, 6) for k in ("mute", "env")]
    want += ["seq.span", "seq.length", "seq.swing", "seq.gate", "seq.run", "seq.step",
             "seq.columns", "seq.trigger"]
    assert sorted(ids) == sorted(want) and len(ids) == 5 * (STEPS + 2) + 8
    assert all(reg[f"seq.{l}.{s}"].kind is Kind.TOGGLE for l in range(1, 6)
               for s in range(1, STEPS + 1))
    assert reg["seq.span"].names == SPANS
    assert reg["seq.trigger"].kind is Kind.TRIGGER
    snap = reg.snapshot("seq")
    assert "seq.3.5" in snap and "seq.2.mute" in snap and "seq.1.env" in snap
    assert {"seq.span", "seq.length", "seq.swing"} <= set(snap)
    assert "seq.run" not in snap and "seq.step" not in snap   # the pattern is, the transport not
    assert "seq.columns" not in snap                           # the meter's, read only
    assert not reg["seq.step"].modulatable and not reg["seq.1.env"].modulatable
    assert not reg["seq.columns"].modulatable


def test_the_step_params_and_the_sequencer_stay_in_sync():
    reg, clock, seq = registered()
    reg["seq.2.3"].set(True)
    assert seq.lanes[1].steps[2] == 1.0 and reg["seq.2.3"].value is True
    seq.lanes[1].steps[4] = 0.6                        # a velocity a toggle press keeps
    reg["seq.2.5"].set(True)
    assert seq.lanes[1].steps[4] == 0.6
    reg["seq.2.3"].set(False)
    assert seq.lanes[1].steps[2] == 0.0
    reg["seq.4.mute"].set(True)
    assert seq.lanes[3].mute
    assert reg["seq.3.env"].value == 3
    missing = reg.restore({"seq.3.env": 9.0, "seq.length": 3.0, "seq.swing": 0.9,
                           "seq.span": 0, "seq.run": True})
    assert missing == []
    assert seq.lanes[2].env == 9 and seq.length == 3 and isinstance(seq.length, int)
    assert seq.swing == 0.5 and seq.span == 0 and seq.run is True
    assert reg["seq.step"].value == 0                  # nothing stepped yet: stopped
    seq.lanes[1].steps = [1.0] * STEPS
    log = Log()
    clock.tick(0.4)
    seq.step(0.4, clock, log)                          # 16ths at 120: s = 3.2, length 3
    assert reg["seq.step"].value == 3                  # swing 0.5: step 3 starts at 3.5
    reg["seq.trigger"].fire()                          # held: lands on the next step
    assert seq.pending
    clock.tick(0.45)
    seq.step(0.45, clock, log)
    assert seq.playhead == 0 and log.calls[-1][2] == pytest.approx(0.45)
    assert reg["seq.trigger"].get() is True            # lit on step 0
    assert clock.beat(0.45) == pytest.approx(0.9)      # the clock never moved
