"""The APC40: modes on open and close, falling back to power-up mode, its default map."""

import pytest
from support import band_presets
from support.hands_turn import GRAB, YAW, Run, closing, fist
from support.hands_turn import app as turn_app  # noqa: F401
from support.midi import note, push, rig, shift  # noqa: F401

from hyperspace import apc40, apc40wire, routing
from hyperspace.params import Kind
from hyperspace.routing import TURN_OP, Binding


def intros(r) -> list[int]:
    return [list(m.data)[6] for m in r.out.sent if m.type == "sysex"]


def test_open_puts_the_desk_in_alternate_ableton_mode(rig):  # noqa: F811
    first = rig.out.sent[0]
    assert first.type == "sysex" and list(first.data)[:6] == [0x47, 0x7F, 0x73, 0x60, 0, 4]
    assert list(first.data)[6] == apc40wire.MODE_LIVE_ALT


def test_a_desk_that_fell_back_to_generic_mode_is_put_back_once(rig):  # noqa: F811
    """The release of a press a desk learn took is not a note-off with
    no press: it puts nothing back and does nothing."""
    rig.midi.learner.arm("shape.1.points")
    push(rig, note(apc40.N_SOLO, 127, 2), note(apc40.N_SOLO, 0, 2))
    assert len(intros(rig)) == 1


def test_the_default_map_binds_real_params_one_control_per_key(rig):  # noqa: F811
    band_presets.seed(rig.home)             # the analyzer rows open the repository's presets
    ids = set(rig.reg.ids())
    for b in rig.midi.bindings:
        assert b.target in ids, b
        if b.op == "set" and rig.reg[b.target].kind is Kind.ENUM:
            assert 0 <= int(b.value) < len(rig.reg[b.target].names), b
    keys = [(b.key, b.layer) for b in rig.midi.bindings]      # one row per layer
    assert len(keys) == len(set(keys))


def test_only_track_eights_clip_stop_is_reserved(rig):  # noqa: F811
    """An empty bank pad held saves into its own slot, so the clip-stop buttons have no row on
    either layer: dark, doing nothing, and open to Learn (not invariant)
    for toggles and the like. Track 8's is the desk's SAVE, invariant; the
    other seven stay free."""
    t, n = rig.midi.table, apc40.N_CLIPSTOP
    assert apc40.SAVE == (n, 7)
    (save,) = t.route("note", 7, n)
    assert (save.target, save.layer) == (routing.SAVE_PARAM, None)
    for under_shift in (False, True):
        if under_shift:
            shift(rig)
        for k in range(7):
            assert t.route("note", k, n) == [] and t.dispatch("note", k, n) == []
            assert not t.is_invariant(Binding(f"note:{k}:{n}", "shape.1.points", "toggle",
                                              layer="preset"))
            assert apc40.glyph(f"note:{k}:{n}") == f"G6·{k + 1}"
    assert "preset.save_new" in rig.reg               # still a param, learnable anywhere
    # a loadable patch's desk may map the row now: nothing is dropped
    assert t.set_desk([{"source": f"note:0:{n}", "target": "shape.1.points", "op": "toggle",
                        "feedback": "led"}]) == []


def test_no_performer_row_moves_a_meta_controller_param(turn_app, tmp_path):  # noqa: F811
    """A real room lane and a closed clutch, which turn a patch's param through the
    same script: only the flag stops the row on `band.analyzer.gain`."""
    gain, bright = turn_app.reg["band.analyzer.gain"], turn_app.reg["shape.1.bright"]
    gain.set_norm(0.5)
    bright.set_norm(0.5)
    for pid in ("band.analyzer.gain", "shape.1.bright"):
        turn_app.table.bindings.append(Binding(YAW, pid, TURN_OP, when=GRAB))
    Run(turn_app, tmp_path, closing() + [fist(yaw=float(k)) for k in range(31)],
        target="band.analyzer.gain")
    assert bright.norm > 0.5                                # the script does turn
    assert gain.norm == pytest.approx(0.5)
