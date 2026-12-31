"""A desk Learn: candidates, the APC40 at once, a generic desk listening."""

from types import SimpleNamespace as NS

import mido
import pytest
from support.faces_view import copies_of
from support.midi import FakeIn, FakeOut, cc, note, push, rig, shift  # noqa: F401

from hyperspace import apc40, midi
from hyperspace.midi import heard_as
from hyperspace.routing import ABS14
from hyperspace.surface import desks
from hyperspace.view import pattern_of, shape_of
from tools.local_desk import desk

FADER = apc40.CC_FADER


@pytest.fixture()
def flx(rig):  # noqa: F811
    """A generic desk (the FLX4 as the generic profile sees it) on the rig's
    registry and table, as a second role, with a clock the test moves."""
    rig.midi.table.midi_roles = ("apc40", "flx4")      # the APC40 is the first desk
    inp, out = FakeIn(), FakeOut()
    now = [0.0]
    io = desk(rig.reg, rig.midi.table, port="DDJ-FLX4", profile="generic", inp=inp,
                out=out, learner=rig.midi.learner, role="flx4")
    io.clock = lambda: now[0]
    rig.midi.table.slew = 0.0

    def send(*msgs, at=None):
        if at is not None:
            now[0] = at
        inp.queue.extend(msgs)
        io.poll()
    return NS(io=io, send=send, out=out, lrn=rig.midi.learner, table=rig.midi.table,
              reg=rig.reg)


def _learned(f, pid):
    return [b for b in f.table.bindings if b.target == pid and b.device == "flx4"]


def faders_lit(t) -> dict[str, str]:
    """{glyph: target} of the track faders the desk shows now."""
    lit = desks.lit(t)
    return {g: lit[g].target for g in (f"S{k + 1}" for k in range(8)) if g in lit}


def test_an_armed_learn_takes_the_next_cc_as_a_patch_layer_row(rig, tmp_path):  # noqa: F811
    """The learned row is a patch-layer row in the live table; the file is not written."""
    m = rig.midi
    path = tmp_path / "midi_map.json"
    before = path.read_text() if path.exists() else None
    m.learner.arm("instances.1.amplitude")
    assert m.learner.learning == "instances.1.amplitude"
    push(rig, cc(0x57, 40))                   # send-A knob-ish: an unused CC
    assert m.learner.learning is None
    b = m.binding_for("instances.1.amplitude")
    assert b is not None and b.kind == "cc" and b.number == 0x57 and b.op == "abs"
    assert b.layer == "preset" and "CC 87" in b.describe()
    # the learning message itself did not move the param
    assert copies_of(rig.view).amplitude == 0.25
    # the old track-knob binding for the same param is gone
    assert not any(x.target == "instances.1.amplitude" and x.number == 0x34 for x in m.bindings)
    # and nothing went to disk
    assert (path.read_text() if path.exists() else None) == before

    m.learner.arm("pattern.1.mix")
    push(rig, cc(0x30, 64))                   # the brightness knob
    assert not [x for x in m.bindings if x.target == "shape.1.bright" and x.kind == "cc"]
    assert m.binding_for("shape.1.bright").kind == "note"  # its step buttons survive
    assert m.binding_for("pattern.1.mix").number == 0x30
    m.unbind("pattern.1.mix")
    assert m.binding_for("pattern.1.mix") is None
    push(rig, cc(0x30, 10))                   # now nothing listens
    assert pattern_of(rig.view).mix == 1.0


def test_a_note_learns_a_toggle_and_its_release_does_nothing(rig):  # noqa: F811
    m = rig.midi
    free = apc40.N_CLIP[2]                    # clip row 3, track 4: free on both layers
    m.learner.arm("shape.1.lines")
    push(rig, note(free, 0, channel=3))       # a release is not a binding
    assert m.learner.learning == "shape.1.lines"
    push(rig, note(free, channel=3))
    b = next(x for x in m.bindings if x.target == "shape.1.lines" and x.number == free)
    assert b.kind == "note" and b.channel == 3 and b.feedback == "led" and b.on == apc40.GREEN
    push(rig, note(free, 0, channel=3), note(free, channel=3))
    assert not shape_of(rig.view).lines                  # was True by default, flipped once


def _hand_learn(rig):  # noqa: F811
    """Armed for a hand, the desk is not listening for the learn: K1 turns and
    Brightness moves, a pad toggles its param, the learn is still armed and no
    row was added or replaced."""
    m, lrn, bright = rig.midi, rig.midi.learner, rig.reg["shape.1.bright"]
    for x in m.bindings:
        x.pickup = False
    rows = [(b.to_json(), b.layer) for b in m.table.bindings]
    lrn.arm("shape.1.depth4", "hand:left")
    push(rig, cc(0x30, 20))
    low = bright.norm
    push(rig, cc(0x30, 110))
    assert bright.norm > low and bright.norm == pytest.approx(110 / 127, abs=0.02)
    # a patch-layer pad (activator 1; the render toggles are invariant)
    plane = rig.reg["shape.1.plane.ZW"].value
    pad = next(b for b in m.table.desk() if b.target == "shape.1.plane.ZW" and b.kind == "note")
    push(rig, note(pad.number, channel=pad.channel or 0), note(pad.number, 0, channel=pad.channel or 0))
    assert rig.reg["shape.1.plane.ZW"].value != plane
    assert lrn.learning == "shape.1.depth4" and lrn.want == "hand:left" and not lrn.refused
    assert [(b.to_json(), b.layer) for b in m.table.bindings] == rows
    # the hand then completes it; the knob had no part in it
    lrn.learn_source("hand:left.roll")
    assert lrn.learning is None and m.table.owner("shape.1.depth4").source == "hand:left.roll"
    # no knob learned: depth's one desk row is the fresh layer's D1 (apc40.SCENE)
    assert [b.source for b in m.table.desk() if b.target == "shape.1.depth4" and b.is_midi] \
        == ["cc:*:16"]


def _desk_learn(rig):  # noqa: F811
    """Armed for the desk, an invariant control is not a candidate: it does its
    one job. A fader moves its param, SHIFT latches (and latches back), TAP
    taps, and the learn is still armed, unrefused, the table untouched; a
    release is never a candidate; then a knob the loadable patch may map lands
    it, and that message is not dispatched."""
    m, lrn, reg = rig.midi, rig.midi.learner, rig.reg
    for x in m.bindings:
        x.pickup = False
    rows = [(b.to_json(), b.layer) for b in m.table.bindings]
    lrn.arm("shape.1.depth4", "desk")
    post = reg["output.xfade"]                                # the crossfader
    push(rig, cc(apc40.CC_XFADE, 0))                        # a fader's jitter
    low = post.norm
    push(rig, cc(apc40.CC_XFADE, 127))
    assert post.norm > low
    assert lrn.learning == "shape.1.depth4" and not lrn.refused and lrn.last == ""
    shift(rig)                                               # SHIFT latches through it
    assert m.table.layer == "global" and lrn.learning == "shape.1.depth4"
    shift(rig)
    assert m.table.layer == "preset" and lrn.learning == "shape.1.depth4"
    taps = len(rig.clock.taps)
    tap = next(b for b in m.table.midi() if b.target == "tempo.tap" and b.layer is None)
    push(rig, note(tap.number, channel=tap.channel or 0), note(tap.number, 0, channel=tap.channel or 0))
    assert lrn.learning == "shape.1.depth4" and len(rig.clock.taps) == taps + 1
    assert [(b.to_json(), b.layer) for b in m.table.bindings] == rows
    depth4, bright = reg["shape.1.depth4"].norm, reg["shape.1.bright"].norm
    push(rig, cc(0x30, 100))                                 # K1: the loadable patch's to map
    assert lrn.learning is None and "learned shape.1.depth4 ← K1 (track knob 1)" in lrn.last
    assert "B16" not in lrn.last                             # Brightness keeps its buttons
    assert reg["shape.1.depth4"].norm == depth4 and reg["shape.1.bright"].norm == bright
    assert [b.source for b in m.table.desk() if b.target == "shape.1.depth4"] == ["cc:0:48"]


@pytest.mark.parametrize("scenario", [_desk_learn, _hand_learn])
def test_invariant_controls_shift_and_tap_do_their_job_under_a_learn(rig, scenario):  # noqa: F811
    scenario(rig)


def test_a_track_fader_is_learnable_on_the_patch_layer_with_pickup(rig):  # noqa: F811
    """S1 is the loadable patch's, so the on-screen desk offers it and
    a desk learn on CC 7 lands a patch-layer pickup row with no ring."""
    t, m = rig.midi.table, rig.midi
    s1 = next(c for c in apc40.LAYOUT if c.glyph == "S1")
    assert t.layer == "preset" and desks.mappable(t, s1.source) is None
    m.learner.arm("shape.1.lines_alpha", "desk")
    push(rig, cc(FADER, 40))
    (b,) = [x for x in t.desk() if x.target == "shape.1.lines_alpha"]
    assert (b.source, b.op, b.layer, b.pickup) == (f"cc:0:{FADER}", "abs", "preset", True)
    assert (b.feedback, b.ring) == (None, 0)               # no light: the map's fader row
    assert faders_lit(t)["S1"] is not None
    shift(rig)
    assert desks.mappable(t, s1.source) is not None             # SHIFT up: the meta controller's layer


HEARD = [
    ([(0, 19, 64), (0, 51, 3)], (0, 19, ABS14)),                      # MSB, then its LSB
    ([(0, 51, 3), (0, 19, 64), (0, 51, 9)], (0, 19, ABS14)),          # an LSB first
    ([(1, 33, 65), (1, 33, 65), (1, 33, 66)], (1, 33, "rel64")),      # a jog: +1 again
    ([(1, 33, 63), (1, 33, 63)], (1, 33, "rel64")),
    ([(0, 16, 1), (0, 16, 1), (0, 16, 2)], (0, 16, "rel")),           # two's complement
    ([(0, 16, 127), (0, 16, 127)], (0, 16, "rel")),
    ([(0, 7, 60), (0, 7, 61), (0, 7, 62)], (0, 7, "abs")),            # a knob never repeats
    ([(0, 7, 90)], (0, 7, "abs")),                                    # one message: abs
    ([(0, 7, 100), (0, 7, 100)], (0, 7, "abs")),                      # repeated, far from 0/64
    ([(0, 19, 64), (1, 51, 3)], (0, 19, "abs")),                      # an LSB on another channel
    ([(0, 40, 64), (0, 72, 3)], (0, 40, "abs")),                      # CC 40 has no LSB
]


def _cue_encoder_is_rel(rig):  # noqa: F811
    rig.midi.learner.arm("instances.1.count")
    push(rig, cc(apc40.CC_CUE, 1))
    assert rig.midi.binding_for("instances.1.count").op == "rel"


def _heard_as_reads_each_message_run(_):
    for msgs, want in HEARD:
        assert heard_as(msgs) == want, msgs


def _a_fader_pair_is_abs14(f):
    f.lrn.arm("instances.1.amplitude", "desk")
    f.send(cc(19, 64), cc(51, 3), at=0.0)
    assert f.lrn.learning == "instances.1.amplitude" and not _learned(f, "instances.1.amplitude")   # still listening
    f.send(cc(19, 64), cc(51, 9), at=0.05)
    f.send(at=midi.LISTEN_S + 0.01)
    (b,) = _learned(f, "instances.1.amplitude")
    assert (b.source, b.op) == ("cc@flx4:0:19", ABS14)
    assert f.lrn.learning is None and "14-bit" in f.lrn.last
    assert f.out.sent == []                       # a generic desk is sent nothing


def _a_jog_is_rel64_and_steps(f):
    f.lrn.arm("instances.1.amplitude", "desk")
    f.send(cc(33, 65, channel=1), cc(33, 65, channel=1), cc(33, 66, channel=1), at=0.0)
    f.send(at=midi.LISTEN_S + 0.01)
    (b,) = _learned(f, "instances.1.amplitude")
    assert (b.source, b.op) == ("cc@flx4:1:33", "rel64")
    p = f.reg["instances.1.amplitude"]
    before = p.value
    f.send(cc(33, 66, channel=1))
    assert p.value != before


def _a_plain_knob_is_abs(f):
    f.lrn.arm("instances.1.amplitude", "desk")
    f.send(cc(7, 60), cc(7, 61), at=0.0)
    f.send(at=midi.LISTEN_S + 0.01)
    (b,) = _learned(f, "instances.1.amplitude")
    assert (b.source, b.op) == ("cc@flx4:0:7", "abs")


def _a_note_is_learned_at_once(f):
    f.lrn.arm("shape.1.points", "desk")
    f.send(mido.Message("note_on", channel=0, note=11, velocity=127), at=0.0)
    assert f.lrn.learning is None and _learned(f, "shape.1.points")


@pytest.mark.parametrize("fixture, scenario", [
    ("rig", _cue_encoder_is_rel),
    (None, _heard_as_reads_each_message_run),
    ("flx", _a_fader_pair_is_abs14),
    ("flx", _a_jog_is_rel64_and_steps),
    ("flx", _a_plain_knob_is_abs),
    ("flx", _a_note_is_learned_at_once),
])
def test_the_learned_op_is_the_one_the_control_spoke(request, fixture, scenario):
    scenario(request.getfixturevalue(fixture) if fixture else None)


def test_a_learn_disarmed_while_listening_writes_nothing(flx):
    f = flx
    f.lrn.arm("instances.1.amplitude", "desk")
    f.send(cc(19, 64), cc(51, 3), at=0.0)
    f.lrn.arm(None)
    f.send(at=1.0)
    assert not _learned(f, "instances.1.amplitude")
