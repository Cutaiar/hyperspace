# ruff: noqa: F811 — `rig` is taken from support.midi as each test's fixture argument
"""Desk feedback shows the engine: rings show the base, LEDs the selection and the
beat, every light is change-gated, and a redraw darkens what no row draws."""

from __future__ import annotations

import pytest
from support import band_presets
from support.analyzer import seat
from support.midi import K_MIX, TICK, cc, note, push, rig, shift, slew_rig  # noqa: F401

from devices._4 import rings, sent_cc, sent_notes
from hyperspace import apc40, ui_routing
from hyperspace.midi import PICKUP_TOL
from hyperspace.routing import Binding
from hyperspace.view import shape_of


def test_a_ring_shows_the_base_and_never_chases_a_performer(rig):
    """A knob on a performed param is a scene-setter. The ring tracks p.norm,
    the base, so a performer moving the effective value sends nothing, the base
    moving does, and the knob itself turns the base while the performer's
    offset stays exactly where it was."""
    reg, b = rig.reg, rig.reg["shape.1.bright"]

    def bright_rings():
        return [m.value for m in rig.out.sent
                if m.type == "control_change" and m.control == 0x30]

    def perform(u):                   # the router's frame: offset in, apply, feedback
        b.modulate(u)
        reg.apply()
        rig.midi.poll()

    b.set_norm(0.5)
    rig.midi.poll()
    rig.out.sent.clear()
    for u in (0.1, 0.2, 0.3):         # only the offset moves
        perform(u)
    assert b.modulated and b.eff_norm == pytest.approx(0.8, abs=1e-3) and bright_rings() == []
    b.set_norm(0.25)                  # the base moves (a fader, a loadable patch)
    perform(0.3)
    assert bright_rings() == [round(0.25 * 127)]
    assert b.eff_norm == pytest.approx(0.55, abs=1e-3)
    # the knob: caught at the base's value, then turned: the base follows
    # it, the performer's 0.3 rides on top, the ring shows the knob
    rig.out.sent.clear()
    target = round(0.25 * 127)
    push(rig, cc(0x30, target))
    perform(0.3)
    push(rig, cc(0x30, target + 40))
    perform(0.3)
    assert b.norm == pytest.approx((target + 40) / 127, abs=PICKUP_TOL)
    assert b.eff_norm - b.norm == pytest.approx(0.3, abs=1e-3)
    assert bright_rings()[-1] == round(b.norm * 127)
    reg.apply()                       # the performer leaves: the knob's value shows
    assert not b.modulated and b.norm == pytest.approx((target + 40) / 127, abs=PICKUP_TOL)

    # during a glide the ring CC is the knob's own target, the message a desk
    # without smoothing sends, on the same poll, never the base in flight, so
    # the encoder is left where the hand has it. The whole turn's ring
    # messages are the ones smoothing-off sends.
    mix = reg["pattern.1.mix"]
    row = next(x for x in rig.midi.bindings if x.target == "pattern.1.mix")
    turn = [70, 71, 73, 76, 80, 90, 127, 126, 64, 63, 0]

    def play(seconds):
        mix.set_norm(0.0)
        at = slew_rig(rig, seconds)
        rig.out.sent.clear()
        hw = []
        for k, v in enumerate(turn, start=1):
            at(k * TICK, cc(K_MIX, v))
            hw.append((row.caught, row.last_hw))
        for k in range(len(turn) + 1, len(turn) + 12):
            at(k * TICK)
        return rings(rig), hw, mix.value

    off = play(0.0)
    rig.out.sent.clear()
    mix.set_norm(0.0)
    at = slew_rig(rig)
    rig.out.sent.clear()
    at(TICK, cc(K_MIX, 90))                        # one message, looked at closely
    target = round(round(90 / 127 * 100) / 100 * 127)
    assert rings(rig) == [target] and mix.norm < 0.2          # the ring is ahead of the base
    assert row.caught and row.last_hw == target / 127         # the knob's own position
    for k in range(2, 12):
        at(k * TICK)
    assert rings(rig) == [target]                             # nothing more: no lagging value
    on = play(0.125)
    assert on == off and len(on[0]) >= 8
    assert all(caught for caught, _hw in on[1])


def test_feedback_is_change_gated(rig):
    b = rig.reg["shape.1.bright"]
    sent = [m for m in rig.out.sent if m.type == "control_change" and m.control == 0x30]
    assert len(sent) == 1 and sent[0].value == round(b.norm * 127)  # sent on connect
    rig.out.sent.clear()
    rig.midi.poll()
    rig.midi.poll()
    assert not [m for m in rig.out.sent if m.type == "control_change" and m.control == 0x30]
    b.set_norm(0.25)  # moved by something else: the ring follows
    rig.midi.poll()
    sent = [m for m in rig.out.sent if m.type == "control_change" and m.control == 0x30]
    assert sent[-1].value == round(0.25 * 127)


def test_select_and_analyzer_preset_leds_and_the_band_rings_show_the_selection(rig):
    seat(rig.reg, rig.audio)
    push(rig, note(apc40.N_SELECT, channel=4))
    assert rig.control.selb == 4
    lit = {(m.channel, m.note): m.velocity for m in rig.out.sent if m.type == "note_on"}
    assert lit[(4, apc40.N_SELECT)] == 1
    assert lit[(0, apc40.N_SELECT)] == 0
    band_presets.seed(rig.home)
    shift(rig)                                    # the analyzer presets are the global layer's
    push(rig, note(apc40.N_CLIP[1], channel=3))   # the list's fourth
    assert rig.control.on_preset() == band_presets.NAMES[3]
    rig.midi.poll()
    lit = {(m.channel, m.note): m.velocity for m in rig.out.sent if m.type == "note_on"}
    assert lit[(3, apc40.N_CLIP[1])] == apc40.YELLOW
    push(rig, note(apc40.N_CLIP[2], channel=1))   # the list's tenth
    assert rig.control.on_preset() == band_presets.NAMES[9]

    # the strip's rings are the global layer's, which is still up
    def ring(ccn):
        return [m.value for m in rig.out.sent
                if m.type == "control_change" and m.control == ccn][-1]

    assert rig.midi.table.layer == "global"
    rig.reg["band.analyzer.0.thr"].set_norm(0.1)
    rig.reg["band.analyzer.2.thr"].set_norm(0.9)
    rig.control.selb = 0
    rig.midi.poll()
    assert ring(0x17) == round(0.1 * 127)
    rig.control.selb = 2
    rig.midi.poll()
    assert ring(0x17) == round(0.9 * 127)


def test_metronome_fires_the_trigger_and_blinks_on_the_beat(rig):
    """One row on the note: the press is the global LFO trigger, and its
    LED follows the beat through the light the trigger param carries."""
    c = rig.clock
    c.tick(3.3)
    push(rig, note(apc40.N_METRO), note(apc40.N_METRO, 0))
    assert c.t0 == 3.3

    def led():
        return [m.velocity for m in rig.out.sent
                if m.type == "note_on" and m.note == apc40.N_METRO][-1]

    assert led() == 1                            # on the downbeat: lit
    c.tick(3.3 + 0.25)                           # half a beat at 120: dark
    rig.midi.poll()
    assert led() == 0
    c.tick(3.3 + 0.5)                            # the next beat
    rig.midi.poll()
    assert led() == 1
    assert len(rig.midi.table.route("note", 0, apc40.N_METRO)) == 1


def test_a_load_relights_the_whole_desk_and_a_control_with_no_row_goes_dark(rig):
    """A load re-sends every drawn light and ring. A control whose last row on
    the up layer goes is sent dark, by a load with a smaller desk and by the
    ROUTING page's x, not left showing the old state while it does nothing."""
    t, view = rig.midi.table, rig.view
    # view.plane.ZW (activator 1) and instances.1.rate: preset-only (the
    # render toggles on scene launch 1-4 are invariant)
    points, knob6 = apc40.N_ACTIVATOR, 0x35
    rig.reg["shape.1.plane.ZW"].set(True)
    rig.midi.poll()
    assert sent_notes(rig, points)[-1] > 0                           # lit
    assert sent_cc(rig, knob6 + 8)[-1] != apc40.RING_OFF             # a ring style
    # a load that changes nothing re-sends every drawn ring and light
    rig.out.sent.clear()
    t.set_desk(t.desk())
    rig.midi.poll()
    for b in t.active():
        if b.feedback == "ring":
            assert sent_cc(rig, b.number, b.channel or 0), b.source
        elif b.feedback == "led" and b.kind == "note":
            assert sent_notes(rig, b.number, b.channel or 0), b.source
    # ... and sends dark every button and knob of the layout no active row draws
    drawn = {b.control for b in t.active() if b.feedback}
    undrawn = [Binding(c.source, "", "toggle") for c in apc40.LAYOUT
               if c.source.startswith("note:") or c.kind == "knob"]
    undrawn = [c for c in undrawn if c.control not in drawn]
    assert len(undrawn) > 10
    for c in undrawn:
        if c.kind == "note":
            assert 0 in sent_notes(rig, c.number, c.channel or 0), c.source
        else:
            for off in apc40.ring_setup(c.channel or 0, c.number, apc40.RING_OFF):
                assert off.value in sent_cc(rig, off.control, off.channel), c.source
    # a load whose desk leaves both unmapped
    rig.out.sent.clear()
    t.set_desk([{"source": f"note:0:{apc40.N_SCENE[4]}", "target": "shape.1.faces",
                 "op": "toggle", "feedback": "led", "on": 1}])
    rig.midi.poll()
    assert sent_notes(rig, points) == [0]
    assert sent_cc(rig, knob6 + 8) == [apc40.RING_OFF]
    shape_of(view).faces = True
    rig.midi.poll()
    faces = apc40.N_SCENE[4]
    assert sent_notes(rig, faces)[-1] == 1
    # the page's x on the one row left
    rig.out.sent.clear()
    t.remove(next(b for b in t.desk() if b.number == faces))
    ui_routing._desk_edited(t)
    rig.midi.poll()
    assert sent_notes(rig, faces) == [0]
    rig.out.sent.clear()
    rig.midi.poll()
    assert sent_notes(rig, faces) == []                              # and stays dark
