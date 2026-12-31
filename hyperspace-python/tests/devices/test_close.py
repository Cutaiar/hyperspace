# ruff: noqa: F811 — `build` and the rigs are taken from support as each test's fixture argument
"""Quit and restart close every device, last listed first, best-effort."""

from __future__ import annotations

import sys
import threading
import time
from types import SimpleNamespace
from types import SimpleNamespace as NS

import mido
import pytest
from support.device_inputs import APC, build, entries, frame  # noqa: F401
from support.hands_leap import FakeLeap, source
from support.meta_controller import DESK, _pointed
from support.midi import note
from support.midi import rig as midi_rig  # noqa: F401
from support.pad_learn import ScriptedPad
from support.pad_learn import rig as pad_rig  # noqa: F401
from support.pads_nintendo import JOYCON_L, FakeJoyCon, full_report
from support.undo import boot

import hyperspace.gamepad as gp
from hyperspace import apc40wire, devices, undo
from hyperspace.pads import hid, nintendo
from hyperspace.params import CHASE_PARAM
from hyperspace.routing import Binding


class Fake(devices.Base):
    """A device that logs every call under its role; `raise_in` names the
    call that raises."""

    kind = "fake"
    schemes = ("fake",)

    def __init__(self, role: str, log: list[str], *, raise_in: str | None = None):
        super().__init__(role, io=object())
        self.log, self.raise_in = log, raise_in

    def _hit(self, name: str) -> None:
        self.log.append(f"{self.role}.{name}")
        if name == self.raise_in:
            raise RuntimeError("boom")

    def poll(self, dt: float, now: float) -> None:
        self._hit("poll")

    def act(self, router) -> None:
        self._hit("act")

    def close(self) -> None:
        self.io = None
        self._hit("close")


@pytest.fixture()
def chase_rig(tmp_path):
    return boot(tmp_path / "home")


@pytest.fixture()
def meta_rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


@pytest.fixture()
def leap(monkeypatch):
    fake = FakeLeap()
    monkeypatch.setitem(sys.modules, "leap", fake)
    return fake


def _note(on: bool, number: int = 94, channel: int = 0):
    kind = "note_on" if on else "note_off"
    return mido.Message(kind, channel=channel, note=number, velocity=127 if on else 0)


def _row_on_desk(rig, src: str = "note:0:94") -> Binding:
    """A person's row on a desk button, as `meta.desk` may hold one."""
    return rig.table.add(Binding(src, CHASE_PARAM, "momentary"))


def test_close_runs_last_listed_first_and_a_raising_close_is_a_note():
    log: list[str] = []
    reg = devices.DeviceRegistry(devices=[Fake("a", log), Fake("b", log, raise_in="close"),
                                          Fake("c", log)])
    notes = reg.notes
    reg.close()
    assert log == ["c.close", "b.close", "a.close"]
    assert notes == ["fake: RuntimeError: boom"]
    assert all(d.io is None for d in reg) and reg.adapter("fake") is None
    log.clear()
    reg.poll(1 / 60, 0.0, router=object())                 # closed: nothing runs
    assert log == []


def test_a_pad_closed_lets_go_of_what_its_buttons_held_and_stops_its_reader(pad_rig):
    rig = pad_rig
    pad = ScriptedPad()
    pad.frame(held={gp.VIEW})
    d = devices.PadDevice("pad", None, devices.Context(reg=rig.reg), io=pad)
    d.act(rig.router)
    assert rig.reg.chasing
    d.close()
    assert not rig.reg.chasing and d.io is None
    # a device that never acted closes as ever
    devices.PadDevice("pad", None, devices.Context(reg=rig.reg), io=ScriptedPad()).close()

    d = devices.PadDevice("pad", None, devices.Context(reg=rig.reg), io=ScriptedPad())
    closed = []
    d.io.close = lambda: closed.append(1)
    d._router = NS(pad_lost=lambda _role: 1 / 0)
    with pytest.raises(ZeroDivisionError):
        d.close()
    assert closed == [1] and d.io is None

    stopped = threading.Event()
    t = threading.Thread(target=stopped.wait, daemon=True)
    t.start()
    usb = SimpleNamespace(close=stopped.set, _thread=t, latest=lambda: None)
    pad = gp.Pad(usb=True)
    pad.usb_pad, pad.source, pad.buttons = usb, "usb", [1, 0]
    assert pad.on
    pad.close()
    assert stopped.is_set() and not t.is_alive()
    assert pad.usb_pad is None and pad.source is None and not pad.on and pad.buttons == []
    pad.close()                                             # twice is fine
    gp.Pad(usb=False).close()                               # never started: nothing to stop


def test_a_desk_closed_lets_go_of_its_presses_and_returns_to_generic_mode(chase_rig, midi_rig):
    rig = chase_rig
    _row_on_desk(rig)
    rig.inp.queue.append(_note(True))
    rig.midi.poll()
    assert rig.reg.chasing
    rig.midi.close()
    assert not rig.reg.chasing and not rig.reg[CHASE_PARAM].__dict__["_pressed_by"]

    rig = midi_rig
    rig.out.sent.clear()
    rig.midi.close()
    assert rig.out.sent[-1].type == "sysex"
    assert list(rig.out.sent[-1].data)[6] == apc40wire.MODE_GENERIC
    assert not rig.midi.on


def test_a_momentary_held_when_the_desk_moves_is_let_go_on_the_deck_it_held(meta_rig):
    rig = meta_rig
    meta, one, two = rig.meta, rig.one, rig.two
    one.table.add(Binding("note:0:70", "shape.1.lines", "momentary", layer="preset"))
    one.reg["shape.1.lines"].set(False)
    two.reg["shape.1.lines"].set(True)
    rig.r.inp.queue.extend([note(70)])
    rig.r.midi.poll()
    assert one.reg["shape.1.lines"].value is True
    meta.point(DESK, two)
    rig.r.midi.poll()
    assert one.reg["shape.1.lines"].value is False and two.reg["shape.1.lines"].value is True


def test_the_leap_closes_and_swallows_a_failing_disconnect(leap):
    src, conn = source(leap)
    src.close()
    assert conn.disconnected
    src2, conn2 = source(leap)
    conn2.raise_on_disconnect = True
    src2.close()                                     # no exception
    assert not conn2.disconnected


def test_closing_a_joycon_reader_cuts_its_connect_sequence_short():
    deaf = FakeJoyCon(deaf={nintendo.SUB_MODE: 99, nintendo.SUB_IMU: 99,
                            nintendo.SUB_VIBRATION: 99}, answer=False)
    r = hid.HidPad(JOYCON_L, start=False, opener=lambda i: deaf)
    t = threading.Thread(target=r._run, daemon=True)
    t0 = time.monotonic()
    t.start()
    time.sleep(0.05)
    r.close()
    t.join(0.5)
    assert not t.is_alive() and time.monotonic() - t0 < 0.6
    assert not r.alive
    pro = nintendo.decode(full_report(b5=0x02 | 0x04, rstick=(2048 + 700, 2048)), "pro")
    assert pro.hat == 1 | 2 and pro.axes[gp.AX_RX] > 0.4
