# ruff: noqa: F811 — fixtures are taken as each test's argument
"""Which rows a desk message goes to: the invariant rows, the layer that is up, a second
desk's own layer, and a note-off that follows its note-on."""

from __future__ import annotations

import pytest
from support import band_presets
from support.analyzer import seat
from support.device_inputs import APC, LAUNCH, build, entries, frame  # noqa: F401
from support.midi import cc, note, push, rig, shift  # noqa: F401

from hyperspace import apc40, midi, routing
from hyperspace.learn import blocked
from hyperspace.midi import PICKUP_TOL
from hyperspace.routing import SHIFT_PARAM, Binding
from hyperspace.view import shape_of

SHIFT = apc40.N_SHIFT


def sent_notes(r, n, channel=0):
    return [m.velocity for m in r.out.sent
            if m.type == "note_on" and m.note == n and m.channel == channel]


def sent_cc(r, n, channel=0):
    return [m.value for m in r.out.sent
            if m.type == "control_change" and m.control == n and m.channel == channel]


def row(r, target, layer="any"):
    return next(b for b in r.midi.bindings
                if b.target == target and (layer == "any" or b.layer == layer))


def push_to(r, port: str, *msgs) -> None:
    r.bus.ports[port].queue.extend(msgs)
    frame(r)


def listened(r, role: str = "launch") -> None:
    """A generic desk's learn listens (midi.LISTEN_S) before it writes the row:
    its clock moves past the window and a frame lands it."""
    io = r.devices.get(role).io
    t0 = io._now()
    io.clock = lambda: t0 + midi.LISTEN_S + 0.01
    frame(r)


def test_invariant_controls_mean_one_thing_on_both_layers(rig):
    t, reg, clock = rig.midi.table, rig.reg, rig.clock
    # MASTER (track faders S1–S8 are layered)
    t.bindings.append(Binding("cc:0:14", "shape.1.speed", "abs", layer="global"))  # can't act
    speed = reg["shape.1.speed"].norm
    for layer in ("preset", "global"):
        assert t.layer == layer
        for x in rig.midi.bindings:
            x.pickup = False
        v = 20 if layer == "preset" else 100
        push(rig, cc(apc40.CC_MASTER, v))
        assert reg["output.dim"].norm == pytest.approx(v / 127, abs=PICKUP_TOL), layer
        assert reg["shape.1.speed"].norm == pytest.approx(speed), layer
        clock.tick(10.0 * (layer == "global") + 1.0)
        push(rig, note(apc40.N_METRO), note(apc40.N_METRO, 0))            # the LFO trigger
        assert clock.t0 == pytest.approx(10.0 * (layer == "global") + 1.0), layer
        push(rig, note(apc40.N_SELECT, channel=3))
        assert rig.control.selb == 3, layer
        rig.control.selb = 0
        shift(rig)
    # the invariant set is the table's layer-None rows, and SHIFT
    assert t.is_invariant(Binding("note:0:98", "x", "toggle"))
    assert t.is_invariant(Binding("cc:0:14", "x", "abs"))          # MASTER
    assert not t.is_invariant(Binding("cc:5:7", "x", "abs"))      # S6: layered
    assert not t.is_invariant(Binding("cc:0:48", "x", "abs"))


def test_an_unmapped_control_is_dark_and_does_nothing_on_either_layer(rig):
    reg = rig.reg
    seat(reg, rig.audio)
    # patch layer: device knobs 5–8 are free in the factory desk (1–4 are
    # apc40.SCENE) — their rings off, their turns dead;
    # the analyzer presets' clip row is dark
    styles = sent_cc(rig, 0x14 + 8)
    assert styles and styles[-1] == apc40.RING_OFF
    post = reg["band.sel.post"].norm                # a param on the global layer
    push(rig, cc(0x14, 5), cc(0x14, 120))
    assert reg["band.sel.post"].norm == pytest.approx(post)
    assert sent_notes(rig, apc40.N_CLIP[1], channel=0)[-1] == 0
    band_presets.seed(rig.home)
    push(rig, note(apc40.N_CLIP[1], channel=4))
    assert rig.control.on_preset() is None
    # global layer: track knobs 6–8 are free — dark and dead, no fall-through
    # to the loadable patch's view faders
    rig.out.sent.clear()
    shift(rig)
    for k in (5, 6, 7):
        assert sent_cc(rig, 0x30 + k + 8) == [apc40.RING_OFF], k
    rate = reg["instances.1.rate"].norm
    push(rig, cc(0x35, 3), cc(0x35, 125))
    assert reg["instances.1.rate"].norm == pytest.approx(rate)
    # and the loadable patch's buttons: dark under SHIFT, and a press does nothing
    # (activator 1, view.plane.ZW: the render toggles on scene launch 1–4
    # are invariant)
    assert sent_notes(rig, apc40.N_ACTIVATOR)[-1] == 0
    plane = rig.reg["shape.1.plane.ZW"].value
    push(rig, note(apc40.N_ACTIVATOR), note(apc40.N_ACTIVATOR, 0))
    assert rig.reg["shape.1.plane.ZW"].value == plane


def test_shift_latches_the_layer_per_desk(rig, build):
    t = rig.midi.table
    assert t.layer == "preset" and sent_notes(rig, SHIFT)[-1] == 0     # dark at power-up
    push(rig, note(SHIFT))
    assert t.layer == "global" and rig.reg["desk.shift"].value is True
    assert sent_notes(rig, SHIFT)[-1] == 1                             # lit while global
    push(rig, note(SHIFT, 0))                                          # the release: nothing
    assert t.layer == "global" and sent_notes(rig, SHIFT)[-1] == 1
    push(rig, note(SHIFT), note(SHIFT, 0))                             # the next press: back
    assert t.layer == "preset" and sent_notes(rig, SHIFT)[-1] == 0
    # the latch is a row like any other: invariant, on the table
    b = row(rig, routing.SHIFT_PARAM)
    assert (b.source, b.layer, b.feedback) == (routing.SHIFT_SOURCE, None, "led")
    rig.reg["desk.shift"].set(True)                                    # the param moves it too
    rig.midi.poll()
    assert t.layer == "global" and sent_notes(rig, SHIFT)[-1] == 1
    # the second desk keeps its own layer: SHIFT is the first role's latch
    r = build(entries())
    t, shift_p = r.table, r.reg[SHIFT_PARAM]
    push_to(r, APC, note(apc40.N_SHIFT), note(apc40.N_SHIFT, 0))
    assert shift_p.value is True and t.layer_of("apc40") == "global"
    assert t.layer_of("launch") == "preset"
    assert blocked(t, "cc:0:21") == "global" and blocked(t, "cc@launch:0:21") is None
    r.learn.arm("instances.1.amplitude", "desk")
    push_to(r, APC, cc(apc40.TRACK_KNOBS[0], 70))      # an APC40 knob: the global layer's
    assert r.learn.learning == "instances.1.amplitude"
    push_to(r, LAUNCH, cc(22, 70))                     # the second desk: learned
    listened(r)
    assert any(x.source == "cc@launch:0:22" for x in t.desk())
    # the second desk's own layer, and D12 across a flip of it
    t.add(Binding("note@launch:0:50", "shape.1.faces", "momentary", layer="preset"))
    t.add(Binding("note@launch:0:50", "shape.1.lines", "momentary", layer="global"))
    faces, lines = r.reg["shape.1.faces"], r.reg["shape.1.lines"]
    l0 = lines.value
    push_to(r, LAUNCH, note(50))
    assert faces.value is True
    t.set_layer("global", "launch")
    assert t.layer_of("launch") == "global" and t.layer_of("apc40") == "global"
    push_to(r, LAUNCH, note(50, 0))                    # the release goes where the press went
    assert faces.value is False and lines.value == l0
    push_to(r, LAUNCH, note(50))
    assert lines.value is True and faces.value is False
    push_to(r, LAUNCH, note(50, 0))
    assert lines.value is False and faces.value is False    # each release let its own go
    t.drop_layer()                                   # a loadable patch load: every desk back
    assert t.layer_of("launch") == "preset" and t.layer_of("apc40") == "preset"
    assert shift_p.value is False


def test_a_note_off_goes_to_the_rows_its_note_on_went_to(rig):
    """The layer is read at the press. A momentary loadable patch button held
    across a SHIFT press releases on the row it pressed, and the global
    row on the same button never hears the release."""
    t, view = rig.midi.table, rig.view
    n = apc40.N_SCENE[4]            # scene launch 1–4 are invariant
    t.set_desk([Binding(f"note:0:{n}", "shape.1.points", "momentary", feedback="led")])
    t.bindings.append(Binding(f"note:0:{n}", "shape.1.lines", "momentary", feedback="led",
                              layer="global"))
    rig.midi.poll()
    shape_of(view).points, shape_of(view).lines = False, True
    push(rig, note(n))                            # pressed on the patch layer
    assert shape_of(view).points is True
    push(rig, note(SHIFT))                        # SHIFT while the button is down
    assert t.layer == "global"
    push(rig, note(n, 0))                         # released on the global layer
    assert shape_of(view).points is False and shape_of(view).lines is True
    push(rig, note(SHIFT, 0))                     # SHIFT's own release does nothing
    assert t.layer == "global" and shape_of(view).points is False and shape_of(view).lines is True
    push(rig, note(n), note(n, 0))                # a press now is the global row's
    assert shape_of(view).lines is False and shape_of(view).points is False


def test_a_patch_load_drops_to_the_patch_layer(rig):
    t, reg = rig.midi.table, rig.reg
    shift(rig)
    assert t.layer == "global"
    notes = t.set_desk([{"source": "cc:*:16", "target": "shape.1.speed", "op": "abs",
                         "feedback": "ring"}])
    assert notes == [] and t.layer == "preset"
    rig.midi.poll()
    assert sent_notes(rig, SHIFT)[-1] == 0
    # the desk is the new one: device knob 1 is the loadable patch's, the old
    # patch-layer rows are gone, the global layer untouched
    assert [(b.source, b.target) for b in t.desk()] == [("cc:*:16", "shape.1.speed")]
    push(rig, cc(0x10, 100))
    assert reg["shape.1.speed"].norm == pytest.approx(100 / 127, abs=PICKUP_TOL)
    bright = reg["shape.1.bright"].norm
    push(rig, cc(0x30, 3))                         # was view.bright's; this desk leaves it dark
    assert reg["shape.1.bright"].norm == pytest.approx(bright)
    assert row(rig, "band.sel.trim", "global").source == "cc:*:16"


def test_shift_layer_controls_drive_the_selected_band(rig):
    """The band strip is the global layer's: dead until
    SHIFT is up. A device knob is an endless encoder the ring re-bases,
    so it continues from the ring it was just sent — no pickup —
    and a band switch re-draws the ring, which re-bases it again."""
    reg, control = rig.reg, rig.control
    seat(reg, rig.audio)
    atk = reg["band.sel.atk"]
    before = atk.norm
    push(rig, cc(0x15, 0))            # the patch layer: nothing there
    assert atk.norm == pytest.approx(before)
    shift(rig)
    push(rig, cc(0x15, 127))          # re-based at the ring: applied at once
    assert atk.norm == pytest.approx(1.0)
    push(rig, cc(0x15, 64))
    assert atk.position() == round(64 / 127 * atk.steps)
    # switching band moves the alias under the knob: the ring is redrawn,
    # and the knob continues from there
    control.selb = 3
    rig.midi.poll()
    b = next(x for x in rig.midi.bindings if x.target == "band.sel.atk")
    assert b.caught and b.last_hw == pytest.approx(round(reg["band.analyzer.3.atk"].norm * 127) / 127)
    push(rig, cc(0x15, 10))
    assert reg["band.analyzer.3.atk"].norm == pytest.approx(10 / 127, abs=PICKUP_TOL)
    # the faders: channel n is band n's post gain, channel 8 the master trim
    assert rig.midi.table.layer == "global"
    for x in rig.midi.bindings:
        x.pickup = False
    push(rig, cc(apc40.CC_FADER, 0, channel=2))
    chain = rig.audio.controls().chain
    assert chain.params[2].post == 0.0
    assert chain.params[1].post == 1.0
    push(rig, cc(apc40.CC_FADER, 0, channel=7))
    assert chain.params[7 - 7].post == 1.0  # channel 8 is master trim
    assert rig.reg["band.analyzer.trim"].position() == 0
