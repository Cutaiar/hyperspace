"""A recorded pad tape plays as a pad: written, read back looped on a clock,
refused when its schema is wrong, and delivering every report's turn."""

import json

import pytest
from support.pads_local import Joysticks, Plugged
from support.pads_sony import usb_report

import hyperspace.gamepad as gp
from devices._6 import one_turn, tape
from hyperspace.pads import models
from hyperspace.pads import tape as padtape


def test_a_pad_tape_records_reads_back_and_plays_ahead_of_glfw(tmp_path, monkeypatch):
    path = tmp_path / "edge.jsonl"
    rec = padtape.Recorder(path, "edge", "usb")
    rec.write(bytes(usb_report()), t=0.0)
    rec.note("press the right back button")
    rec.write(bytes(usb_report(p9=0x80)), t=0.5)
    rec.close()
    lines = [json.loads(x) for x in path.read_text().splitlines()]
    assert lines[0] == {"tape": padtape.TAPE_SCHEMA, "model": "edge", "transport": "usb"}
    clock = [100.0]
    tp = padtape.TapePad(path, clock=lambda: clock[0])
    assert tp.model.id == "edge" and tp.length == 0.5
    assert not tp.latest().buttons[models.RP]
    clock[0] += 0.6
    assert tp.latest().buttons[models.RP]
    clock[0] += 0.5                                          # looped
    assert not tp.latest().buttons[models.RP]
    bad = tmp_path / "bad.jsonl"
    bad.write_text(json.dumps({"tape": "something/else"}) + "\n")
    with pytest.raises(ValueError):
        padtape.TapePad(bad)
    # a pad entry with a tape reads it ahead of GLFW
    Joysticks(monkeypatch, 0)
    path = tmp_path / "t.jsonl"
    rec = padtape.Recorder(path, "edge", "usb")
    rec.write(bytes(usb_report(p9=0x80)), t=0.0)
    rec.close()
    pad = gp.Pad(tape=str(path))
    pad.attach(Plugged().claims())
    pad.poll(1 / 60)
    assert pad.source == "tape" and pad.model.id == "edge"
    assert pad.down(gp.RP) and pad.touch_lanes() is not None
    pad.close()
    missing = gp.Pad(tape=str(tmp_path / "nope.jsonl"))
    missing.poll()
    assert not missing.on and "tape" in missing.tape_note


def test_a_bad_tape_is_said_once_and_a_cut_line_is_skipped(tmp_path, monkeypatch):
    path = tmp_path / "cut.jsonl"
    rec = padtape.Recorder(path, "edge", "usb")
    rec.write(bytes(usb_report(p9=0x80)), t=0.0)
    rec.close()
    with path.open("a") as f:
        f.write('{"t": 1.0, "r": "0180')                 # cut mid-line
    pad = gp.Pad(tape=str(path))
    pad.poll(1 / 60)
    assert pad.on and pad.down(gp.RP)
    made = []
    real = padtape.TapePad
    monkeypatch.setattr(padtape, "TapePad", lambda *a, **k: made.append(1) or real(*a, **k))
    gone = gp.Pad(tape=str(tmp_path / "missing.jsonl"))
    for _ in range(5):
        gone.poll(1 / 60)
    assert len(made) == 1 and not gone.on and "tape" in gone.tape_note


def test_a_looping_tape_delivers_every_reports_turn_round_the_seam(tmp_path):
    path, raw = tape(tmp_path, [0.0, 0.01, 0.02, 0.03])     # period 0.04
    now = [0.035]
    tp = padtape.TapePad(path, clock=lambda: now[0])
    tp.t0 = 0.0
    tp.latest()
    turn, n = tp.take_turn()
    assert n == 4
    assert turn[2] == pytest.approx(one_turn(tp, raw, 0.01)[2] * 3)
    now[0] = 0.045                                          # round the seam: report 0 again
    tp.latest()
    turn, n = tp.take_turn()
    assert n == 1 and turn[2] == pytest.approx(one_turn(tp, raw, 0.01)[2])
    now[0] = 0.085                                          # a whole loop on: four reports
    tp.latest()
    turn, n = tp.take_turn()
    assert n == 4 and turn[2] == pytest.approx(one_turn(tp, raw, 0.01)[2] * 4)
    assert tp.take_turn() == ((0.0, 0.0, 0.0), 0)           # nothing new
