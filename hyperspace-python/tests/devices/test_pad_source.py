"""A pad held by a program of its own (`padsource`), over the channel: what it says and hears, and the
real program, its presses and its death."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from pathlib import Path

import pytest
from support.pads_hid import EDGE, FakeDev
from support.pads_joycon_real import calibration as joycon_calibration
from support.pads_local import Joysticks, Plugged
from support.pads_nintendo import JOYCON_L, FakeJoyCon
from support.pads_sony import CALIBRATION, usb_report
from support.wire import Engine

import hyperspace.gamepad as gp
from devices._6 import one_turn
from devices._12 import until
from hyperspace import sources
from hyperspace.pads import frames, sony

DT = 1 / 60


def entry(plugged, **how) -> gp.Pad:
    pad = gp.Pad(hid=True, usb=True, **how)
    pad.attach(plugged.claims())
    pad.poll(DT)
    return pad


def test_a_press_and_its_release_between_two_frames_are_both_met(monkeypatch):
    sticks = Joysticks(monkeypatch, 0)
    plugged = Plugged()
    pad = entry(plugged)
    source = next(iter(plugged.links.values())).source
    for now in (1, 0, 1, 0):
        sticks.at[0].buttons[gp.A] = now
        sticks.at[0].hats[0] = gp.HATS["N"] * now
        source.step()
    seen = []
    for _ in range(6):
        pad.poll(DT)
        seen.append((pad.pressed(gp.A), pad.released(gp.A), pad.hat_pressed(gp.HATS["N"])))
    assert seen == [(True, False, True), (False, True, False)] * 2 + [(False, False, False)] * 2


def test_no_report_s_turn_is_lost_to_the_step_it_is_said_in():
    plugged = Plugged([EDGE])
    pad = entry(plugged)
    (r,) = plugged.readers
    source = next(iter(plugged.links.values())).source
    raw = bytes(usb_report())
    whole = bytearray(raw)
    whole[16:22] = (1000).to_bytes(2, "little", signed=True) + bytes(2) + (-7).to_bytes(2, "little", signed=True)
    for k in range(301):
        whole[28:32] = (k * 12000).to_bytes(4, "little")        # 4 ms on its own clock
        r._take(bytes(whole))
        if k % 7 == 0:
            source.step()
    pad.poll(DT)
    reader = pad.hid_pad
    reader.take_turn()
    assert reader.take_turn() == ((0.0, 0.0, 0.0), 0)
    turned, n = [0.0, 0.0, 0.0], 0
    for k in range(301, 601):
        whole[28:32] = (k * 12000).to_bytes(4, "little")
        r._take(bytes(whole))
        if k % 7 == 0:
            source.step()
            reader.latest()
            by, m = reader.take_turn()
            turned, n = [a + b for a, b in zip(turned, by, strict=True)], n + m
    source.step()
    reader.latest()
    by, m = reader.take_turn()
    want = [300 * v for v in one_turn(r, bytes(whole), 0.004)]
    assert n + m == 300
    assert [a + b for a, b in zip(turned, by, strict=True)] == pytest.approx(want, abs=1e-5)


def test_a_pads_calibration_and_its_outputs_cross_whole():
    plugged = Plugged([EDGE], opener=lambda i: FakeDev())
    pad = entry(plugged)
    (r,) = plugged.readers
    r.calibration, r.transport = sony.calibration(CALIBRATION), "usb"
    r._take(bytes(usb_report(p7=0x28)))
    pad.poll(DT)
    assert pad.hid_pad.calibration == r.calibration and pad.link == "usb" and pad.down(gp.A)
    shown = sony.Effects((1, 2, 3), 1, 5, 1, 0.25, 0.5, sony.Trigger("pulse", 0.25, 0.5, 9.0), sony.Trigger("resist", 0.5, 1.0))
    pad.send_effects(shown)
    assert r._want == shown
    cal = joycon_calibration()
    assert frames.calibration_read(frames.calibration_json(cal)) == cal
    for unit in ((0x54C, 0xDF2, "hid", "0a1b", "DualSense Edge"), (None, None, "glfw", "3", "a pad: (odd) name/x")):
        assert frames.parse(frames.unit(*unit)) == unit
    assert frames.parse("nonsense") is None


def test_a_pad_gone_quiet_is_lost_and_what_it_held_is_up():
    plugged = Plugged([JOYCON_L], opener=lambda i: FakeJoyCon())
    plugged.found.append(EDGE)
    plugged.look()
    pad = entry(plugged, controller="edge")
    r = plugged.readers[-1]
    r._take(bytes(usb_report(p7=0x28)))
    pad.poll(DT)
    assert pad.on and pad.pressed(gp.A)
    r._raw_t -= 10                                      # nothing for ten seconds
    pad.poll(DT)
    assert not pad.on and not pad.down(gp.A)
    r._take(bytes(usb_report()))
    pad.poll(DT)
    assert pad.on and not pad.down(gp.A) and not pad.pressed(gp.A)
    plugged.found.remove(EDGE)                          # unplugged, and in again
    plugged.look()
    pad.poll(DT)
    assert not pad.on
    plugged.found.append(EDGE)
    plugged.look()
    pad.poll(DT)
    plugged.readers[-1]._take(bytes(usb_report(p7=0x28)))
    pad.poll(DT)
    assert pad.on and pad.pressed(gp.A)


def _run(folder: Path) -> subprocess.Popen:
    tests = Path(__file__).parents[1]
    return subprocess.Popen([sys.executable, "-c", "from support import hardware; hardware.pads()", "--dir", str(folder),
                             "--supervised"], stdin=subprocess.PIPE,
                            env={**os.environ, "PYTHONPATH": f"{tests}{os.pathsep}{tests.parent}"})


def test_the_program_reads_the_pads_and_its_death_lets_go_of_what_they_held(tmp_path):
    e = Engine(tmp_path, patch=None, more=[{"role": "pad", "kind": "gamepad", "enabled": True},
                                           {"role": "p2", "kind": "gamepad", "enabled": True}], hub=sources.Hub()).start(hz=120)
    programs = [_run(e.dir)]
    try:
        pads = [e.devices.get(r) for r in ("pad", "p2")]
        assert until(lambda: all(d.status == "connected" for d in pads), 20)
        assert {d.io.source for d in pads} == {"glfw", "hid"}, "each its own"
        assert until(lambda: all(d.io.down(gp.A) for d in pads), 10)
        os.kill(programs[-1].pid, signal.SIGKILL)
        assert until(lambda: all(d.status == "lost" for d in pads), 10), "its end is seen"
        assert not any(d.io.down(gp.A) for d in pads)
        programs.append(_run(e.dir))
        assert until(lambda: all(d.status == "connected" for d in pads), 20)
        programs[-1].stdin.close()
        assert programs[-1].wait(10) == 0, "it goes with its engine"
    finally:
        for p in programs:
            p.kill()
            p.wait()
        e.close()


@pytest.mark.parametrize("road, key", [("hid", "a260de93"), ("hid", "1c507263"), ("glfw", 0), ("usb", "")])
def test_a_units_name_is_read_back_as_it_was_made(road, key):
    assert frames.parse(frames.unit(0x054C, 0x0DF2, road, key, "A pad")) == (0x054C, 0x0DF2, road, str(key), "A pad")
