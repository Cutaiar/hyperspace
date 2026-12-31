# ruff: noqa: F811 — `rig` is taken from support.midi as each test's fixture argument
"""Knob glide: with `desk.slew` above 0 an abs row on a continuous, non-integer
param glides to where `set_norm` would put it, and arrives `desk.slew` after the
last message; at slew 0 every write is immediate."""

from __future__ import annotations

import pytest
from support.midi import GLIDE, K_MIX, TICK, cc, note, push, rig, shift, slew_rig  # noqa: F401

from devices._4 import row, sent_cc
from hyperspace import apc40, routing
from hyperspace.params import Kind
from hyperspace.routing import Binding
from hyperspace.view import shape_of

SHIFT = apc40.N_SHIFT


def test_a_glide_arrives_desk_slew_after_the_last_message_where_set_norm_would(rig):
    # one message, eight frames: the base moves on every poll, by the same
    # amount each time, between detents on the way, and on the poll GLIDE after
    # the message it is exactly what `set_norm(u)` gives: the detent
    mix = rig.reg["pattern.1.mix"]
    mix.set_norm(0.0)
    at = slew_rig(rig)
    at(TICK, cc(K_MIX, 90))                        # the message: lands at TICK + GLIDE
    seen = [mix.norm]
    for k in range(2, 9):
        at(k * TICK)
        seen.append(mix.norm)
    # a straight line from the previous poll (t = 0) to the landing
    span, target = TICK + GLIDE, round(90 / 127 * 100) / 100
    assert seen == pytest.approx([target * k * TICK / span for k in range(1, 9)], abs=1e-12)
    steps = [b - a for a, b in zip([0.0, *seen], seen, strict=False)]
    assert all(s == pytest.approx(steps[0], abs=1e-12) and s > 0 for s in steps)
    assert sum(abs(u * 100 - round(u * 100)) > 0.01 for u in seen) >= 6   # between detents
    assert "pattern.1.mix" in rig.midi._slews
    at(9 * TICK)                                    # GLIDE after the message: the landing
    landed = mix.value
    assert rig.midi._slews == {} and mix.position() == 71 and mix.norm == 0.71
    mix.set_norm(90 / 127)                          # the write smoothing-off makes
    assert mix.value == landed
    at(10 * TICK)
    assert mix.value == landed                      # and it rests

    # a turn is many messages: each re-aims the one glide from where the
    # base has got to, no jump back to an old target and none on to the new
    # one, and it lands GLIDE after the last. A second control on the same
    # param re-aims the same glide: one per param.
    mix.set_norm(0.0)
    rig.midi.table.add(Binding("cc:0:60", "pattern.1.mix", "abs", layer="preset",
                               pickup=False))
    at = slew_rig(rig)
    at(TICK, cc(K_MIX, 127))
    at(2 * TICK)
    at(3 * TICK)
    up = mix.norm
    assert 0.3 < up < 0.4
    at(4 * TICK, cc(K_MIX, 0))                     # turned back: from here, downward
    assert 0.0 < mix.norm < up and up - mix.norm < 0.1
    s = rig.midi._slews["pattern.1.mix"]
    at(5 * TICK, cc(60, 127))                      # the other control takes the same glide
    assert list(rig.midi._slews) == ["pattern.1.mix"]
    assert rig.midi._slews["pattern.1.mix"] is s
    low = mix.norm
    for k in range(6, 13):
        at(k * TICK)
        assert mix.norm > low
        low = mix.norm
    at(13 * TICK)                                   # GLIDE after the last message
    assert mix.norm == 1.0 and rig.midi._slews == {}

    # real knob messages land alike with smoothing on and off, on a tapered,
    # a logarithmic and a wrapped param
    table, drawn = rig.midi.table, 0
    for k, pid in enumerate(("shape.1.bright", "shape.1.frac_detail", "shape.1.orientation.y")):
        p = rig.reg[pid]
        assert p.kind is Kind.CONTINUOUS and not p.integer
        number = apc40.TRACK_KNOBS[k]                # one with a ring, and no other row
        for b in table.dispatch("cc", 0, number):
            table.remove(b)
        table.add(Binding(f"cc:0:{number}", pid, "abs", layer="preset", pickup=False,
                          feedback="ring"))
        for v in (0, 1, 2, 31, 40, 63, 64, 65, 100, 125, 126, 127):
            rig.reg["desk.slew"].set(0.0)
            p.set_norm(0.5)
            rig.midi.poll()
            rig.out.sent.clear()
            push(rig, cc(number, v))
            immediate, ring = (p.norm, p.value), sent_cc(rig, number)
            assert ring in ([], [round(p.norm * 127)]), (pid, v)    # change-gated
            drawn += bool(ring)
            p.set_norm(v / 127)                     # the write is set_norm's, bit for bit
            assert (p.norm, p.value) == immediate, (pid, v)
            p.set_norm(0.5)
            at = slew_rig(rig)
            p.set_norm(0.5)
            at(TICK)
            rig.out.sent.clear()
            at(2 * TICK, cc(number, v))
            # the ring sent ahead of the glide is the ring sent after the write
            assert sent_cc(rig, number) == ring, (pid, v)
            if immediate[0] != 0.5:
                assert p.norm != immediate[0], (pid, v)       # still on its way
            for j in range(3, 14):
                at(j * TICK)
            assert (p.norm, p.value) == immediate, (pid, v)
            assert sent_cc(rig, number) == ring, (pid, v)      # and nothing after it
    assert drawn >= 30


def test_only_abs_rows_on_continuous_params_glide(rig):
    """With smoothing on: the cue knob (`rel`) and a `rel64` encoder step
    detents at once, a note `set` lands at once, and an `abs` row on an
    enum, on a toggle and on an integer param (`instances.1.count`: its steps
    are the integers) writes the value in the poll that reads it."""
    reg, t = rig.reg, rig.midi.table
    for src, target, op in (("cc:0:60", "pattern.1.mix", "rel64"),
                            ("cc:0:61", "shape.1.form", "abs"),
                            ("cc:0:62", "shape.1.faces", "abs"),
                            ("note:0:120", "pattern.1.mix", "set")):
        t.add(Binding(src, target, op, value=0.25, layer="preset", pickup=False))
    assert reg["shape.1.form"].kind is Kind.ENUM and reg["shape.1.faces"].kind is Kind.TOGGLE
    assert reg["instances.1.count"].integer
    at = slew_rig(rig)
    mix = reg["pattern.1.mix"]
    mix.set_norm(0.5)
    at(TICK)
    shape_of(rig.view).form = 5
    at(2 * TICK, cc(apc40.CC_CUE, 1))              # rel: the cue knob
    assert shape_of(rig.view).form == 6
    at(3 * TICK, cc(60, 64 + 3))                   # rel64: three detents
    assert mix.norm == pytest.approx(0.53)
    at(4 * TICK, note(120))                         # a note `set`
    assert mix.value == pytest.approx(0.25)
    at(5 * TICK, cc(61, 127))                       # abs on an enum
    assert reg["shape.1.form"].norm == 1.0
    faces = reg["shape.1.faces"].value
    at(6 * TICK, cc(62, 0 if faces else 127))       # abs on a toggle
    assert reg["shape.1.faces"].value is (not faces)
    inst = reg["instances.1.count"]
    at(7 * TICK, cc(0x32, 127))                     # abs on an integer param
    assert inst.norm == 1.0 and inst.value == inst.hi
    assert rig.midi._slews == {}


def test_at_slew_0_every_write_is_immediate(rig):
    slew, mix = rig.reg["desk.slew"], rig.reg["pattern.1.mix"]
    slew.set(9.0)                                   # clamped to the maximum
    assert rig.midi.table.slew == routing.SLEW_MAX_S
    slew.set(0.0)
    for v in (100, 3, 64):
        push(rig, cc(K_MIX, v))
        assert mix.position() == round(v / 127 * 100) and mix.norm == mix.position() / 100


def test_anyone_elses_write_ends_the_glide_and_a_moving_param_is_written_at_once(rig):
    # the panel, a key, an undo: a write the adapter did not make ends the
    # glide the next poll, and that value stands
    mix = rig.reg["pattern.1.mix"]
    mix.set_norm(0.0)
    at = slew_rig(rig)
    at(TICK, cc(K_MIX, 127))
    at(2 * TICK)
    assert 0.0 < mix.norm < 1.0 and rig.midi._slews
    mix.set(mix._value_of_norm(0.6234))             # someone else, between detents
    theirs = mix.value
    for k in range(3, 14):
        at(k * TICK)
        assert mix.value == theirs and rig.midi._slews == {}
    # and the knob takes it again from there (the ring re-based it)
    at(14 * TICK, cc(K_MIX, 0))
    assert mix.norm < 0.6234 and rig.midi._slews
    for k in range(15, 26):
        at(k * TICK)
    assert rig.midi._slews == {}

    # `rot.phase.*` is the integrator's angle and moves every frame while its
    # plane turns, so a glide on it would look foreign-written the next poll,
    # be dropped, and never arrive. The first message finds that out (one
    # partial step); from then on the knob writes the phase at once, as with
    # smoothing off. A param that holds still is unaffected.
    view = rig.view
    phase = rig.reg["shape.1.phase.XY"]
    rig.midi.table.add(Binding("cc:0:60", "shape.1.phase.XY", "abs", layer="preset", pickup=False))
    at = slew_rig(rig)

    def turning(t, *msgs):                         # the plane turns between polls
        shape_of(view).ang[0] += 0.01
        at(t, *msgs)

    turning(TICK, cc(60, 127))
    assert "shape.1.phase.XY" in rig.midi._slews
    turning(2 * TICK)
    assert rig.midi._slews == {} and rig.midi._restless == {"shape.1.phase.XY"}
    turning(3 * TICK, cc(60, 32))                  # now: where set_norm puts it, this poll
    landed = phase.value
    phase.set_norm(32 / 127)
    assert phase.value == pytest.approx(landed) and rig.midi._slews == {}
    mix.set_norm(0.0)
    turning(4 * TICK)                              # (the ring re-bases the knob there)
    turning(5 * TICK, cc(K_MIX, 127))              # a still param glides as ever
    assert 0.0 < mix.norm < 1.0 and list(rig.midi._slews) == ["pattern.1.mix"]


def test_a_glide_under_a_performer_moves_the_return_value(rig):
    """A knob on a param a performer holds is still a scene-setter: the
    glide writes the base (`Param.set`, then `set_norm`) under a live
    position-style offset, the effective value stays the performer's all
    the way, and when the performer leaves the param is where the knob
    put it."""
    reg, mix = rig.reg, rig.reg["pattern.1.mix"]
    mix.set_norm(0.0)
    at = slew_rig(rig)
    hand = 0.9                                      # where the hand holds the param

    def perform(t, *msgs):                         # the frame: midi, the performer, apply
        at(t, *msgs)
        mix.modulate(hand - mix.norm)               # a position row lands the reading
        reg.apply()

    perform(TICK)
    assert mix.modulated and mix.eff_norm == pytest.approx(hand)
    bases = []
    perform(2 * TICK, cc(K_MIX, 50))
    for k in range(3, 10):
        bases.append(mix.norm)
        assert mix.modulated and mix.eff_norm == pytest.approx(hand)
        perform(k * TICK)
    assert bases == sorted(bases) and len(set(bases)) == len(bases)   # the base glides
    perform(10 * TICK)
    assert mix.norm == 0.39 and mix.eff_norm == pytest.approx(hand)
    assert rig.midi._slews == {}
    reg.apply()                                     # the hand leaves: the knob's value
    assert not mix.modulated and mix.value == pytest.approx(0.39)


@pytest.mark.slow
@pytest.mark.parametrize("same_poll", [True, False], ids=["with the message", "mid-glide"])
def test_a_load_ends_every_glide_but_a_shared_meta_params(rig, same_poll):
    """A pad that loads a loadable patch, in the poll of a knob message or
    mid-glide: the load's desk replacement is followed before the glides
    step, so the patch param's glide is gone and the value the load left
    stands, while MASTER's and the crossfader's glides arrive and their
    faders keep their hold."""
    reg, t = rig.reg, rig.midi.table
    mix, dim, xf = reg["pattern.1.mix"], reg["output.dim"], reg["output.xfade"]
    mix.set_norm(0.3)
    reg.trigger("test.load", "Load", lambda: t.set_desk(t.desk()))   # a load that moves nothing
    t.add(Binding("note:0:121", "test.load", "toggle"))
    push(rig, cc(apc40.CC_MASTER, 127), cc(apc40.CC_XFADE, round(xf.norm * 127)))
    master = next(b for b in t.bindings if b.target == "output.dim")
    cross = next(b for b in t.bindings if b.target == "output.xfade")
    assert master.caught and cross.caught and dim.value == 1.0
    far = 0 if xf.norm > 0.5 else 127
    at = slew_rig(rig)
    knobs = (cc(K_MIX, 127), cc(apc40.CC_MASTER, 0), cc(apc40.CC_XFADE, far))
    if same_poll:
        at(TICK, *knobs, note(121))
        held = 0.3
        assert mix.norm == held
    else:
        at(TICK, *knobs)
        at(2 * TICK)
        held = mix.norm
        assert 0.3 < held < 1.0 and set(rig.midi._slews) == {mix.id, dim.id, xf.id}
        at(3 * TICK, note(121))
        assert mix.norm == held
    assert set(rig.midi._slews) == {dim.id, xf.id}
    for k in range(4, 14):
        at(k * TICK)
        assert mix.norm == held
    assert dim.norm == 0.0 and xf.norm == round(far / 127 * 100) / 100
    assert rig.midi._slews == {} and master.caught and cross.caught


@pytest.mark.parametrize("how", ["slew 0", "port lost", "close"])
def test_slew_0_the_port_going_or_close_lands_every_glide(rig, how):
    """Each road out lands every glide on the detent the knob was sending it
    to, and leaves a glide someone else has ended where they put it."""
    reg = rig.reg
    mix, amp, rate = reg["pattern.1.mix"], reg["instances.1.amplitude"], reg["instances.1.rate"]
    dim = reg["output.dim"]
    push(rig, cc(apc40.CC_MASTER, 127))
    for p in (mix, amp, rate):
        p.set_norm(0.0)
    at = slew_rig(rig)
    at(TICK)
    at(2 * TICK, cc(K_MIX, 90), cc(0x34, 40), cc(0x35, 127), cc(apc40.CC_MASTER, 64))
    at(3 * TICK)
    assert set(rig.midi._slews) == {mix.id, amp.id, rate.id, dim.id}
    assert 0 < mix.norm < 0.71 and 0 < amp.norm < 0.31 and 0.5 < dim.norm < 1.0
    rate.set_norm(0.02)                             # someone else's: stands
    if how == "slew 0":
        reg["desk.slew"].set(0.0)
        at(4 * TICK)
    elif how == "port lost":
        rig.midi.link.desk.ports.close()  # the device is gone
        at(4 * TICK)
        assert not rig.midi.on
    else:
        rig.midi.close()
    assert (mix.norm, amp.norm, rate.norm, dim.norm) == (0.71, 0.31, 0.02, 0.5)
    assert rig.midi._slews == {}


def test_a_layer_switch_leaves_a_glide_to_finish(rig):
    """A glide belongs to the param, not to the control: SHIFT latched
    mid-glide redraws the desk for the global layer (the knob's ring now
    shows the global row's base) and the patch-layer param still arrives
    on its detent. Back on the patch layer its ring shows where it landed;
    a redraw during a glide shows the glide's target."""
    reg, t = rig.reg, rig.midi.table
    mix, ret = reg["pattern.1.mix"], reg["hands.sel.return"]
    assert row(rig, "hands.sel.return", "global").number == K_MIX
    mix.set_norm(0.0)
    at = slew_rig(rig)
    at(TICK, cc(K_MIX, 127))
    at(2 * TICK)
    mid = mix.norm
    rig.out.sent.clear()
    at(3 * TICK, note(SHIFT), note(SHIFT, 0))       # the global layer, mid-glide
    assert t.layer == "global" and mid < mix.norm < 1.0 and mix.id in rig.midi._slews
    assert sent_cc(rig, K_MIX)[-1] == round(ret.norm * 127)       # the new layer's ring
    was = ret.norm
    for k in range(4, 9):
        at(k * TICK)
        assert mix.norm > mid
        mid = mix.norm
    at(9 * TICK)
    assert mix.norm == 1.0 and rig.midi._slews == {} and ret.norm == was
    rig.out.sent.clear()
    at(10 * TICK, note(SHIFT), note(SHIFT, 0))      # back: the ring shows where it landed
    assert t.layer == "preset" and sent_cc(rig, K_MIX)[-1] == 127
    # a redraw with a glide in flight draws the target, not the base on its way
    at(11 * TICK, cc(K_MIX, 0))
    rig.out.sent.clear()
    at(12 * TICK, note(SHIFT), note(SHIFT, 0))
    at(13 * TICK, note(SHIFT), note(SHIFT, 0))
    assert 0.0 < mix.norm < 1.0 and sent_cc(rig, K_MIX)[-1] == 0
    for k in range(14, 24):
        at(k * TICK)
    assert mix.norm == 0.0
