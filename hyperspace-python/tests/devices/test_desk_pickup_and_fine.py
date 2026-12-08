# ruff: noqa: F811 — `rig`, `build` and the fixtures of `_4` are taken as each test's argument
"""Soft pickup and catch on the desk, and FINE: a fader waits for its param's value,
a knob's ring re-bases the encoder, a layer switch, a load and a reconnect each say
what stays caught, and FINE (SEND B held) moves each knob a tenth as far."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from support.analyzer import seat
from support.device_inputs import APC, LAUNCH, build, entries, frame  # noqa: F401
from support.midi import K_MIX, TICK, cc, note, push, rig, shift, slew_rig  # noqa: F401
from support.undo import boot, frames, settle

from devices._4 import (
    DESK,
    FINE,
    Encoder,
    fine_leds,
    pointed,  # noqa: F401
    row,
    send,
    sent_cc,
)
from hyperspace import apc40, midi, undo
from hyperspace.midi import PICKUP_TOL
from hyperspace.routing import SHIFT_PARAM, Binding

SHIFT = apc40.N_SHIFT
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "desk-faders"
FADER = apc40.CC_FADER


def load_fixture(rig, name="faders.json"):
    lib = rig.loaded_patch.lib
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / name, lib.home / "loadable" / name)
    lib.loaded_patch.load("FADERS")
    rig.midi.poll()
    return lib


def at(rig, pid) -> int:
    """The CC value that puts a fader on `pid`'s value."""
    return round(rig.reg[pid].norm * 127)


def push_port(r, port: str, *msgs) -> None:
    r.bus.ports[port].queue.extend(msgs)
    frame(r)


# ---------------------------------------------------------------- pickup

def test_an_abs_fader_does_nothing_until_it_reaches_its_params_value(rig):
    seat(rig.reg, rig.audio)
    # a knob exactly on its value is caught and follows
    b = rig.reg["shape.1.bright"]
    b.set_norm(0.5)
    target = round(0.5 * 127)
    push(rig, cc(0x30, target))       # exactly on it
    assert b.norm == pytest.approx(target / 127, abs=PICKUP_TOL)
    push(rig, cc(0x30, target + 20))
    assert b.norm == pytest.approx((target + 20) / 127, abs=PICKUP_TOL)

    # MASTER is the master dim on both layers, CC 0 black. A launch is at full
    # with the fader wherever it was left: parked at the left it does nothing
    # until it is brought up to the value; then it follows.
    dim = rig.reg["output.dim"]
    m = next(x for x in rig.midi.bindings if x.source == f"cc:0:{apc40.CC_MASTER}")
    assert (m.target, m.op, m.layer, m.pickup, m.feedback) == ("output.dim", "abs", None,
                                                               True, None)
    # invariant: a loadable patch's row on the control would never act
    assert rig.midi.table.is_invariant(Binding(m.source, "shape.1.bright", "abs", layer="preset"))
    assert dim.value == 1.0 and not m.caught
    for v in (0, 0, 3, 40, 90, 120):               # parked at black, then on the way up
        push(rig, cc(apc40.CC_MASTER, v))
        assert dim.value == 1.0 and not m.caught, v
    push(rig, cc(apc40.CC_MASTER, 127))             # reached it
    assert m.caught and dim.value == 1.0
    push(rig, cc(apc40.CC_MASTER, 64))
    assert dim.value == pytest.approx(64 / 127, abs=PICKUP_TOL)
    shift(rig)                                     # the same on the global layer
    assert m.caught
    push(rig, cc(apc40.CC_MASTER, 20))
    assert dim.value == pytest.approx(20 / 127, abs=PICKUP_TOL)
    push(rig, cc(apc40.CC_MASTER, 0))               # the left end
    assert dim.value == 0.0 and dim.text() == "black"
    push(rig, cc(apc40.CC_MASTER, 127))
    assert dim.value == 1.0
    # the panel's fader moved it: pickup again, no jump
    dim.set_norm(0.5)
    rig.midi.poll()
    assert not m.caught
    push(rig, cc(apc40.CC_MASTER, 126))
    assert dim.value == pytest.approx(0.5)
    push(rig, cc(apc40.CC_MASTER, 40))              # swept through it
    assert dim.value == pytest.approx(40 / 127, abs=PICKUP_TOL)

    # across SHIFT: S1 set on the patch layer, then SHIFT latched, the same
    # fader, now band.ctl.0.post's, does not jump the band to where the fader
    # stands; it moves the band once it reaches the band's value. Back on the
    # patch layer, the opacity waits likewise.
    load_fixture(rig)
    reg = rig.reg
    push(rig, cc(FADER, at(rig, "shape.1.points_alpha")), cc(FADER, 120))
    assert reg["shape.1.points_alpha"].norm == pytest.approx(120 / 127, abs=0.01)
    shift(rig)
    band = reg["band.analyzer.0.post"].norm
    assert abs(band - 120 / 127) > 0.05                    # the band is somewhere else
    push(rig, cc(FADER, 118))                              # moved, not across the band
    assert reg["band.analyzer.0.post"].norm == pytest.approx(band)
    here = at(rig, "band.analyzer.0.post")
    push(rig, cc(FADER, here))                             # reaches it: caught
    push(rig, cc(FADER, here + 3))
    assert reg["band.analyzer.0.post"].norm == pytest.approx((here + 3) / 127, abs=0.02)
    assert reg["shape.1.points_alpha"].norm == pytest.approx(120 / 127, abs=0.01)
    here += 3
    shift(rig)                                             # back: the opacity waits
    push(rig, cc(FADER, here + 1 if here < 100 else here - 1))
    assert reg["shape.1.points_alpha"].norm == pytest.approx(120 / 127, abs=0.01)


def test_a_fader_moved_while_its_row_is_off_picks_up_again(rig):
    """A disabled row's messages are passed over, and the fader
    travels without its param. Re-enabled, its next message must not write
    the whole distance: the row picks up again from where the fader is."""
    b = rig.reg["shape.1.bright"]
    r = next(x for x in rig.midi.bindings if x.target == "shape.1.bright" and x.kind == "cc")
    b.set_norm(0.5)
    mid = round(0.5 * 127)
    push(rig, cc(0x30, mid))
    assert r.caught
    r.enabled = False
    push(rig, cc(0x30, 120))                  # moved while the row is off
    assert b.norm == pytest.approx(mid / 127, abs=PICKUP_TOL)
    assert not r.caught and r.last_hw == pytest.approx(120 / 127)
    r.enabled = True
    push(rig, cc(0x30, 118))                  # no jump from 0.5 to 0.93
    assert b.norm == pytest.approx(mid / 127, abs=PICKUP_TOL)
    push(rig, cc(0x30, 90), cc(0x30, mid))    # brought back through the value: caught
    assert r.caught
    push(rig, cc(0x30, mid - 10))
    assert b.norm == pytest.approx((mid - 10) / 127, abs=PICKUP_TOL)


def test_a_layer_switch_jumps_knobs_to_the_layer_and_leaves_faders_to_pick_up(rig, build):
    reg = rig.reg
    smooth, bright, gain = reg["hands.smooth"], reg["shape.1.bright"], reg["output.dim"]
    smooth.set_norm(0.2)
    bright.set_norm(0.7)
    gain.set_norm(0.5)
    rig.midi.poll()
    push(rig, cc(apc40.CC_MASTER, 64))            # the fader caught at its value
    fader = row(rig, "output.dim")
    assert fader.caught
    # SHIFT: track knob 1 is hand smoothing now: its ring is drawn and the
    # encoder re-based there, so the next turn continues from the ring
    rig.out.sent.clear()
    shift(rig)
    ring = round(smooth.norm * 127)
    assert sent_cc(rig, 0x30)[-1] == ring
    knob = row(rig, "hands.smooth")
    assert knob.caught and knob.last_hw == pytest.approx(ring / 127)
    push(rig, cc(0x30, ring + 10))
    assert smooth.norm == pytest.approx((ring + 10) / 127, abs=PICKUP_TOL)
    assert bright.norm == pytest.approx(0.7, abs=PICKUP_TOL)       # the patch row is inert
    # and back: brightness's ring, re-based, continues from 0.7
    rig.out.sent.clear()
    shift(rig)
    ring = round(bright.norm * 127)
    assert sent_cc(rig, 0x30)[-1] == ring
    push(rig, cc(0x30, ring - 20))
    assert bright.norm == pytest.approx((ring - 20) / 127, abs=PICKUP_TOL)
    # the fader: invariant, never re-based by a switch: still caught, and
    # a base moved behind it (a loadable patch, the panel) still needs a pickup
    assert fader.caught
    push(rig, cc(apc40.CC_MASTER, 70))
    assert gain.norm == pytest.approx(70 / 127, abs=PICKUP_TOL)
    gain.set_norm(0.95)
    rig.midi.poll()
    push(rig, cc(apc40.CC_MASTER, 20))
    assert gain.norm == pytest.approx(0.95, abs=PICKUP_TOL)       # not caught: no jump
    assert apc40.RING_REBASES_KNOB

    # a layer switch re-arms pickup on the faders of the desk whose latch
    # flipped, never another's: the layer serial is per role
    r = build(entries())
    t = r.table
    second = Binding("cc@launch:0:30", "instances.1.amplitude", "abs", layer="preset")
    t.add(second)
    amp = r.reg["instances.1.amplitude"]
    push_port(r, LAUNCH, cc(30, round(amp.norm * 127)))    # on the value: caught
    assert second.caught
    io = r.devices.get("launch").io
    switches: list[dict] = []
    real = io.redraw
    io.redraw = lambda **k: switches.append(k) or real(**k)
    serial = t.layer_serial_of("launch")
    push_port(r, APC, note(SHIFT), note(SHIFT, 0))
    assert r.reg[SHIFT_PARAM].value is True and t.layer_of("apc40") == "global"
    frame(r)
    assert t.layer_serial_of("launch") == serial and switches == [] and second.caught
    t.set_layer("global", "launch")                   # its own latch flips: it redraws
    frame(r)
    assert t.layer_serial_of("launch") == serial + 1
    assert switches == [{"load": False, "switch": True}]


@pytest.mark.slow
def test_a_load_clears_a_faders_catch_only_when_its_param_moved(rig, tmp_path):
    t, reg = rig.midi.table, rig.reg
    post = reg["output.dim"]
    post.set_norm(0.5)
    rig.midi.poll()
    push(rig, cc(apc40.CC_MASTER, 64))
    fader = row(rig, "output.dim")
    assert fader.caught
    post.set_norm(0.9)            # the load moves the base under the fader ...
    t.set_desk(t.desk())          # ... and replaces the desk
    rig.midi.poll()
    assert not fader.caught
    assert all(b.caught for b in t.active() if b.feedback == "ring")   # the knobs re-based
    push(rig, cc(apc40.CC_MASTER, 30))  # far below the new base: nothing
    assert post.norm == pytest.approx(0.9, abs=PICKUP_TOL)
    push(rig, cc(apc40.CC_MASTER, 127))  # swept through it: caught
    assert post.norm == pytest.approx(1.0)

    # a load re-arms every fader the new desk binds, whether or not it moved
    # their param; the crossfader's dim and MASTER (invariant, never moved by
    # a loadable patch) keep their hold
    speed = Binding(f"cc:0:{apc40.CC_FADER}", "shape.1.speed", "abs", layer="preset")
    for b in [x for x in t.bindings if x.source == speed.source]:
        t.bindings.remove(b)                                          # free S1 for the test
    t.set_desk([*t.desk(), speed])
    rig.midi.poll()
    reg["shape.1.speed"].set_norm(0.5)
    reg["output.xfade"].set_norm(0.5)
    post.set_norm(0.5)
    rig.midi.poll()
    push(rig, cc(apc40.CC_FADER, 64), cc(apc40.CC_XFADE, 64), cc(apc40.CC_MASTER, 64))
    s1 = next(b for b in t.desk() if b.source == speed.source)
    xf = next(b for b in t.bindings if b.target == "output.xfade")
    master = row(rig, "output.dim")
    assert s1.caught and xf.caught and master.caught
    t.set_desk(t.desk())                       # a load that moves neither param
    rig.midi.poll()
    s1 = next(b for b in t.desk() if b.source == speed.source)
    assert not s1.caught and xf.caught and master.caught
    push(rig, cc(apc40.CC_FADER, 65))         # where the fader already is: caught at once
    assert s1.caught

    # undoing a desk row (`set_desk(load=False)`) redraws, but nothing was
    # loaded: the layer that is up stays up and every fader keeps its catch.
    # The default door is a load: the layer drops and a moved fader loses its catch.
    r = boot(tmp_path / "home")
    t, reg, u = r.table, r.reg, r.undo
    reg["output.dim"].set_norm(0.5)
    frames(r)
    r.inp.queue.append(cc(apc40.CC_MASTER, 64))
    frames(r)
    fader = next(b for b in t.midi() if b.target == "output.dim")
    assert fader.caught and fader.layer is None
    settle(r)
    u.clear()
    knob = next(b for b in t.desk() if b.kind == "cc" and b.feedback == "ring")
    was = [b.to_json() for b in t.desk()]
    undo.push("unmap a knob")                          # the ROUTING page's x
    t.remove(knob)
    t.redraw_serial += 1
    settle(r)
    assert len(u.stack) == 1 and knob.control not in {b.control for b in t.active()}
    # SHIFT latched: the global layer is up when the undo comes
    r.inp.queue += [note(SHIFT), note(SHIFT, 0)]
    frames(r)
    assert t.layer == "global"
    serials = (t.desk_serial, t.layer_serial, t.redraw_serial)
    r.out.sent.clear()
    assert u.undo()
    assert [b.to_json() for b in t.desk()] == was
    assert (t.desk_serial, t.layer_serial) == serials[:2] and t.redraw_serial == serials[2] + 1
    assert t.layer == "global" and fader.caught
    frames(r)                                          # the adapter follows: a redraw...
    assert r.out.sent and t.layer == "global" and fader.caught      # ...and nothing dropped
    r.inp.queue.append(cc(apc40.CC_MASTER, 30))
    frames(r)
    assert reg["output.dim"].norm == pytest.approx(30 / 127, abs=PICKUP_TOL)   # still caught
    # back on the patch layer the restored knob is drawn again
    r.inp.queue += [note(SHIFT), note(SHIFT, 0)]
    r.out.sent.clear()
    frames(r)
    restored = next(b for b in t.desk() if b.source == knob.source)
    assert sent_cc(r, restored.number, restored.channel or 0)[-1:] == [
        round(reg[restored.target].norm * 127)]
    # the same rows through the default door are a load
    r.inp.queue += [note(SHIFT), note(SHIFT, 0)]
    frames(r)
    assert t.layer == "global"
    reg["output.dim"].set_norm(0.9)
    t.set_desk(t.desk())
    frames(r)
    assert t.layer == "preset" and t.desk_serial == serials[0] + 1 and not fader.caught
    # the dropping rules are the same under both: a row on an invariant control goes
    notes = t.set_desk([*t.desk(), Binding(fader.source, "shape.1.bright", "abs")], load=False)
    assert len(notes) == 1 and "invariant" in notes[0]
    assert [b.to_json() for b in t.desk()] == was


def test_a_meta_fader_keeps_its_catch_across_a_deck_move(pointed):
    """A shared meta param is one object on both decks: the fader on it is still caught."""
    meta, one, two, midi = pointed.meta, pointed.one, pointed.two, pointed.r.midi
    gain = one.reg["output.dim"]
    assert two.reg["output.dim"] is gain
    gain.set_norm(0.5)
    midi.poll()
    one.table.add(Binding("cc:0:60", "shape.1.speed", "abs", layer="preset", pickup=False))
    r = next(b for b in midi.table.bindings if b.source == "cc:0:14")      # MASTER's
    pos = round(gain.norm * 127)
    send(pointed, cc(14, pos), cc(14, pos + 1), cc(60, 90))
    midi._land_all()
    assert r.caught is True
    assert "output.dim" in midi._writes and "shape.1.speed" in midi._writes
    meta.point(DESK, two)
    midi.poll()
    assert "output.dim" in midi._writes and "shape.1.speed" not in midi._writes
    assert r.caught is True                                # the same row on both tables
    was = gain.norm
    send(pointed, cc(14, pos + 3))
    midi._land_all()
    assert gain.norm > was                                   # no re-catch to wait for


def test_a_reconnect_forgets_where_every_fader_was(rig):
    """A fader moved while the cable was out must not
    read as a crossing. S1 caught under SHIFT at 110; the band set back to
    0.5 from the panel; a power-up; the fader pulled to ~10 while unplugged;
    SHIFT latched: the first move to 12 leaves the band alone (no position
    is known, so only an on-value catch counts). The same for MASTER, an
    invariant fader, through the power-up alone."""
    reg = rig.reg
    seat(reg, rig.audio)
    band, gain = reg["band.analyzer.0.post"], reg["output.dim"]
    shift(rig)
    band.set_norm(0.5)
    gain.set_norm(0.5)
    rig.midi.poll()
    push(rig, cc(FADER, 64), cc(FADER, 110), cc(apc40.CC_MASTER, 64),
         cc(apc40.CC_MASTER, 110))
    assert band.norm == pytest.approx(110 / 127, abs=0.01)
    assert gain.norm == pytest.approx(110 / 127, abs=0.01)
    shift(rig)                                             # back to the patch layer
    band.set_norm(0.5)
    gain.set_norm(0.5)
    rig.midi.poll()
    rig.midi._enter()                                      # a power-up (a reconnect)
    shift(rig)
    push(rig, cc(FADER, 12), cc(apc40.CC_MASTER, 12))      # moved while unplugged
    assert band.norm == pytest.approx(0.5)
    assert gain.norm == pytest.approx(0.5)
    push(rig, cc(FADER, 64), cc(FADER, 70))                # brought to the value: caught
    assert band.norm == pytest.approx(70 / 127, abs=0.01)


def test_a_coarse_message_in_the_releases_batch_is_read_as_pickup(rig):
    """The encoder has wandered a few steps past the
    param's ring during fine; a coarse message that arrives in the same
    batch as the release is read as pickup, and the ring re-bases after."""
    mix = rig.reg["pattern.1.mix"]
    mix.set_norm(0.4)
    rig.midi.poll()
    knob = Encoder(rig)
    push(rig, note(FINE))
    knob.turn(10)
    held = mix.norm
    assert knob.pos != round(held * 127)            # it has wandered
    push(rig, note(FINE, 0), cc(K_MIX, knob.pos + 1))
    assert mix.norm == held
    knob._follow()
    assert knob.pos == round(held * 127)            # re-based on the param


def test_a_fader_keeps_its_catch_through_a_glide(rig):
    """Soft pickup is unchanged: the glide's own writes are the adapter's
    (`_note_written`), so `_uncatch_moved` never reads them as "moved
    without us" and a caught fader stays caught while its value arrives;
    a fader that has not reached its param's value starts no glide."""
    dim, gain = rig.reg["output.dim"], rig.reg["output.xfade"]
    x = next(b for b in rig.midi.bindings if b.source == f"cc:0:{apc40.CC_MASTER}")
    m = next(b for b in rig.midi.bindings if b.target == "output.xfade")
    push(rig, cc(apc40.CC_MASTER, 127))             # brought up to the value: caught
    assert x.caught and x.pickup and dim.value == 1.0
    step = slew_rig(rig)
    step(TICK, cc(apc40.CC_MASTER, 0))
    seen = []
    for k in range(2, 9):
        step(k * TICK)
        seen.append(dim.norm)
        assert x.caught, k
    assert seen == sorted(seen, reverse=True) and 0.0 < seen[-1] < seen[0] < 1.0
    step(9 * TICK)
    assert dim.value == 0.0 and x.caught and rig.midi._slews == {}
    step(10 * TICK, cc(apc40.CC_MASTER, 64))          # still caught: it follows, gliding
    assert x.caught and 0.0 < dim.norm < 0.2
    # the crossfader has not been brought to its value: nothing
    was = gain.value
    assert m.pickup and not m.caught
    far = 0 if gain.norm > 0.5 else 127
    step(11 * TICK, cc(apc40.CC_XFADE, far))
    assert not m.caught and gain.value == was and "output.xfade" not in rig.midi._slews
    for k in range(12, 24):
        step(k * TICK)
    assert gain.value == was and dim.norm == round(64 / 127 * 100) / 100


# ---------------------------------------------------------------- FINE

def test_fine_moves_a_knob_a_tenth_as_far(rig):
    """Ten detents coarse move pattern.1.mix ten MIDI steps; the same
    ten with FINE held move it one, between detents, the ring re-basing the
    encoder on the way."""
    mix = rig.reg["pattern.1.mix"]
    mix.set_norm(0.4)
    rig.midi.poll()
    knob = Encoder(rig)
    knob.turn(10)                                   # coarse: ten MIDI steps, on detents
    assert mix.norm == pytest.approx(0.4 + 10 / 127, abs=0.02)
    mix.set_norm(0.4)
    rig.midi.poll()
    push(rig, note(FINE))
    assert rig.reg[midi.FINE_PARAM].value
    knob.turn(10)
    assert mix.norm == pytest.approx(0.4 + 10 / 127 / midi.FINE_DIV, abs=1e-9)
    assert abs(mix.norm * 100 - round(mix.norm * 100)) > 0.01       # between detents
    knob.turn(-4)
    assert mix.norm == pytest.approx(0.4 + 6 / 127 / midi.FINE_DIV, abs=1e-9)
    assert rig.midi._slews == {}
    push(rig, note(FINE, 0))

    # at an end stop the encoder sends its end again for each detent; each
    # one is a step that way, and a circular param wraps
    mix.set_norm(0.99)
    rig.midi.poll()
    knob = Encoder(rig)
    push(rig, note(FINE))
    knob.turn(30)
    assert mix.norm == pytest.approx(1.0)
    mix.set_norm(0.01)
    rig.midi.poll()
    knob.turn(-30)
    assert mix.norm == pytest.approx(0.0)
    yaw = rig.reg["shape.1.orientation.y"]                     # D2 on the patch layer
    assert yaw.wrap
    yaw.set_norm(0.99)
    rig.midi.poll()
    Encoder(rig, 0x11).turn(30)
    assert yaw.norm < 0.5                           # past the end, round to the start
    push(rig, note(FINE, 0))

    # a coarse detent starts a glide and the ring (so the encoder) shows its
    # target; a fine detent then lands the glide there and moves on from it,
    # never back from the value in flight
    mix.set_norm(0.4)
    slew_rig(rig)                                   # the clock stays at 0: the glide waits
    knob = Encoder(rig)
    knob.turn(1)                                    # ring 51 -> 52: aimed at 0.41
    assert "pattern.1.mix" in rig.midi._slews and mix.norm == pytest.approx(0.4)
    push(rig, note(FINE))
    knob.turn(1)
    assert mix.norm == pytest.approx(0.41 + 1 / 127 / midi.FINE_DIV, abs=1e-9)
    assert rig.midi._slews == {}


def test_fine_leaves_discrete_targets_and_faders_coarse(rig):
    pattern = rig.reg["pattern.1.mode"]               # D4, an enum on the patch layer
    push(rig, cc(0x13, 0))
    push(rig, note(FINE))
    push(rig, cc(0x13, 127))
    assert pattern.value == len(pattern.names) - 1
    dim = rig.reg["output.dim"]                     # MASTER: a pot, soft pickup
    dim.set_norm(0.0)
    push(rig, cc(apc40.CC_MASTER, 0), cc(apc40.CC_MASTER, 127))
    assert dim.norm == pytest.approx(1.0)


def test_fines_led_is_lit_while_held(rig):
    mark = len(rig.out.sent)
    push(rig, note(FINE))
    push(rig, note(FINE, 0))
    assert fine_leds(rig, mark) == [1, 0]
    mark = len(rig.out.sent)
    rig.midi.poll()
    shift(rig)
    assert fine_leds(rig, mark) == []              # change-gated; a layer switch keeps it
    push(rig, note(FINE))
    mark = len(rig.out.sent)
    rig.midi.redraw(load=True)                     # a load darkens the desk, then relights it
    assert fine_leds(rig, mark) == [0, 1]
    assert "fine" in rig.midi.desk_log.lines()[0]


def test_letting_go_of_fine_continues_the_next_coarse_turn_with_no_jump(rig, monkeypatch):
    # on release the knob's ring is re-sent, so the encoder sits on the
    # param again and the next coarse detent is one step from there
    mix = rig.reg["pattern.1.mix"]
    mix.set_norm(0.4)
    rig.midi.poll()
    knob = Encoder(rig)
    push(rig, note(FINE))
    knob.turn(10)
    held = mix.norm
    mark = len(rig.out.sent)
    push(rig, note(FINE, 0))
    assert not rig.reg[midi.FINE_PARAM].value
    assert [m.value for m in rig.out.sent[mark:]
            if m.type == "control_change" and m.control == K_MIX] == [round(held * 127)]
    knob.turn(1)
    assert mix.norm == pytest.approx(round((round(held * 127) + 1) / 127 * 100) / 100)
    assert abs(mix.norm - held) < 2 / 100                   # one coarse step, no jump

    # a desk that does not re-base lets go of the catch on release, so the
    # next turn picks up instead of jumping
    monkeypatch.setattr(apc40, "RING_REBASES_KNOB", False)
    b = next(x for x in rig.midi.bindings if x.target == "pattern.1.mix")
    mix.set_norm(50 / 127)
    rig.midi.poll()
    push(rig, cc(K_MIX, 50))
    push(rig, note(FINE))
    before = mix.norm
    push(rig, cc(K_MIX, 60))
    assert mix.norm == pytest.approx(before + 10 / 127 / midi.FINE_DIV)
    push(rig, note(FINE, 0))
    assert not b.caught
    push(rig, cc(K_MIX, 61))                       # far from the value: soft pickup
    assert mix.norm == pytest.approx(before + 10 / 127 / midi.FINE_DIV)

    # a load under a held FINE still lets go on release
    mix.set_norm(50 / 127)
    rig.midi.poll()
    push(rig, cc(K_MIX, 50))                       # on the value: caught
    assert b.caught
    push(rig, note(FINE))
    push(rig, cc(K_MIX, 60))
    held = mix.norm
    rig.midi.redraw(load=True)
    push(rig, note(FINE, 0))
    assert not b.caught
    push(rig, cc(K_MIX, 61))                       # far from the value: soft pickup
    assert mix.norm == held


def test_fine_gives_way_to_an_enabled_row_on_send_b(rig):
    lines = rig.reg["shape.1.lines"]
    fine = rig.reg[midi.FINE_PARAM]
    table = rig.midi.table
    # a row landing on SEND B while FINE is held still lets go of it on the release
    push(rig, note(FINE))
    landing = Binding(f"note:0:{FINE}", "shape.1.lines", "toggle", feedback="led")
    table.bindings.append(landing)
    push(rig, note(FINE, 0))
    assert not fine.value
    table.remove(landing)

    # a reconnect lets go of FINE, and an enabled row on SEND B takes it
    push(rig, note(FINE))
    rig.midi._enter()                               # a reconnect: the press is forgotten
    assert not fine.value
    was = lines.value
    table.bindings.append(landing)
    push(rig, note(FINE), note(FINE, 0))
    assert lines.value != was and not fine.value
    table.remove(landing)

    # a row switched off on the ROUTING page does not take it; switched on, it does
    off = Binding(f"note:0:{FINE}", "shape.1.lines", "toggle", feedback="led", enabled=False)
    table.bindings.append(off)
    was = lines.value
    push(rig, note(FINE))
    assert fine.value and lines.value == was
    push(rig, note(FINE, 0))
    table.enable(off)
    push(rig, note(FINE), note(FINE, 0))
    assert not fine.value and lines.value != was
