# ruff: noqa: F811 — `build` and the rigs are taken from support as each test's fixture argument
"""One device's failure stays its own: a raising step, a refused or failed
open, the retry schedule, and a desk that is not plugged in."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.device_inputs import APC, build, entries, frame  # noqa: F401
from support.midi import cc
from support.pads_hid import EDGE

import hyperspace.gamepad as gp
from hyperspace import apc40, devices, midiports
from hyperspace.hands import HandSettings
from hyperspace.pads import hid
from hyperspace.surface import status


class Fake(devices.Base):
    """A device that logs every call under its role; `raise_in` names the
    call that raises; `open_fails` makes `open` raise until cleared."""

    kind = "fake"
    schemes = ("fake",)

    def __init__(self, role: str, log: list[str], *, raise_in: str | None = None,
                 open_fails: bool = False, opened: bool = True):
        super().__init__(role, io=object() if opened else None)
        self.log, self.raise_in, self.open_fails = log, raise_in, open_fails

    def _hit(self, name: str) -> None:
        self.log.append(f"{self.role}.{name}")
        if name == self.raise_in:
            raise RuntimeError("boom")

    def open(self) -> None:
        self._hit("open")
        if self.open_fails:
            raise RuntimeError("no port")
        self.io = object()

    def poll(self, dt: float, now: float) -> None:
        self._hit("poll")

    def learn(self, learn) -> bool:
        self._hit("learn")
        return False

    def act(self, router) -> None:
        self._hit("act")

    def feed(self, router) -> None:
        self._hit("feed")

    def send(self, reg, analyzer) -> None:
        self._hit("send")

    def close(self) -> None:
        self.io = None
        self._hit("close")


class Lost(Fake):
    """An open device whose hardware is not there: it looks for it itself."""

    @property
    def status(self) -> str:
        return "lost"


class Flip(devices.Base):
    """A device whose hardware comes and goes inside its adapter, as a
    `MidiDevice`'s does (`Ports.retry`): `on` is the adapter's."""

    kind = "midi"
    schemes = ("cc", "note", "pitch")

    def __init__(self, role: str):
        super().__init__(role, io=object())
        self.on = False
        self.polls = 0

    @property
    def status(self) -> str:
        return "connected" if self.on else "lost"

    def poll(self, dt, now):
        self.polls += 1


def test_a_raise_in_one_devices_poll_or_feed_is_its_error_line_and_the_rest_run():
    log: list[str] = []
    a, b = Fake("a", log, raise_in="poll"), Fake("b", log, raise_in="feed")
    reg = devices.DeviceRegistry(devices=[a, b])
    reg.poll(1 / 60, 1.0, router=object())
    assert log == ["a.poll", "b.poll", "b.act"]
    assert a.status == "error: RuntimeError: boom" and b.status == "connected"
    assert reg.error == "fake: RuntimeError: boom"
    reg.feed(object())
    assert b.status == "error: RuntimeError: boom" and reg.error == "fake: RuntimeError: boom"
    a.raise_in = b.raise_in = None
    reg.poll(1 / 60, 2.0, router=object())
    assert reg.error == "" and a.status == "connected"
    reg.feed(object())
    assert b.status == "connected"


def test_a_broken_said_hook_is_a_note_never_the_frames_end():
    d = Flip("apc40")
    rig = devices.DeviceRegistry(devices=[d], notes=[])

    def boom(role, was, now):
        raise RuntimeError("no status line")
    rig.said = boom
    rig.open_all()
    d.on = True
    rig.poll(1 / 60, 0.0)
    assert any("no status line" in n for n in rig.notes)


def _bad_tape(tmp_path, capsys, bad):
    path = tmp_path / "tape.json"
    if bad == "not a tape":
        path.write_text('{"schema": "something else"}')
    entry = {"role": "leap", "kind": "hands", "enabled": True, "out": "", "tape": str(path)}
    cfg = {"notes": ["config: an earlier note"]}
    reg = devices.DeviceRegistry([entry], devices.Context(hand_settings=HandSettings.from_config({}),
                                                         notes=cfg["notes"]))
    reg.open_all()
    assert reg.adapter("hands") is None and reg.get("leap").status.startswith("error: ")
    assert cfg["notes"][0] == "config: an earlier note" and len(cfg["notes"]) == 2
    note = cfg["notes"][1]
    assert note.startswith("hands: ") and str(path) in note
    assert note in capsys.readouterr().err
    fresh: list[str] = []                                              # no notes yet
    devices.DeviceRegistry([entry], devices.Context(hand_settings=HandSettings.from_config({}),
                                                    notes=fresh)).open_all()
    assert fresh == [note]


OSC_BAD = [
    ({"role": "cc"}, "role 'cc' is a scheme the app already reads"),
    ({"role": "lfo"}, "role 'lfo' is a scheme the app already reads"),
    ({"role": "control"}, "role 'control' is a scheme the app already reads"),
    ({"axes": ["x"]}, "axes: 'x' is not an OSC address"),
    ({"axes": ["/x", "/x"]}, "axes: /x is listed twice"),
    ({"axes": ["/x"], "hits": ["/x"]}, "/x is both an axis and a hit"),
    ({"rest": "low"}, "rest for /x = 'low' is not a number"),
    ({"range": [1, 1]}, "range = [1, 1] is not [low, high]"),
    ({"port": 70000}, "port = 70000 is not a UDP port"),
    ({"timeout": "5"}, "timeout = '5' is not a positive number of seconds"),
    ({"timeout": 0}, "timeout = 0 is not a positive number of seconds"),
]


def _bad_osc(entry, why):
    full = {"role": "phone", "kind": "osc", "enabled": True, "host": "127.0.0.1", "port": 0,
            "axes": ["/x"], **entry}
    rig = devices.DeviceRegistry([full], notes=[])
    rig.open_all()
    (d,) = list(rig)
    assert d.status.startswith("error: ValueError: ") and why in d.status, d.status
    rig.close()


def _refused_hid_open(monkeypatch):
    monkeypatch.setattr(gp.glfw, "joystick_present", lambda j: False)

    def refuse(info):
        raise OSError("open failed")
    claims = gp.Claims()
    claims.hub = hid.HidHub(start=False, enumerate_=lambda v, p: [EDGE], opener=refuse,
                            start_readers=False)
    claims.hub.scan()
    r = next(iter(claims.hub.readers.values()))
    r._run()                                              # the open fails, the reader dies
    claims.hub.scan()
    dev = devices.PadDevice("pad", {"controller": "edge"})
    dev.io = gp.Pad(hid=True, controller="edge")
    dev.io.attach(claims, "pad")
    dev.io.poll(1 / 60)
    assert "open failed" in dev.last


@pytest.mark.parametrize("case", [
    pytest.param(("tape", "missing"), id="tape-missing"),
    pytest.param(("tape", "not a tape"), id="tape-not-a-tape"),
    *(pytest.param(("osc", entry, why), id=f"osc-{i}") for i, (entry, why) in enumerate(OSC_BAD)),
    pytest.param(("hid",), id="hid-open-refused"),
])
def test_a_bad_entry_or_refused_open_of_any_kind_is_its_error_line(
        tmp_path, capsys, monkeypatch, case):
    if case[0] == "tape":
        _bad_tape(tmp_path, capsys, case[1])
    elif case[0] == "osc":
        _bad_osc(case[1], case[2])
    else:
        _refused_hid_open(monkeypatch)


def test_a_failed_open_is_said_once_and_retried_on_the_ports_schedule():

    log: list[str] = []
    notes: list[str] = []
    clock = SimpleNamespace(t=100.0)
    d = Fake("a", log, open_fails=True, opened=False)
    lost = Lost("b", log)
    reg = devices.DeviceRegistry(devices=[d, lost], clock=lambda: clock.t, notes=notes)
    reg.entries = [{"role": "a", "kind": "fake", "enabled": True},
                   {"role": "b", "kind": "fake", "enabled": True}]
    seen: list[int] = []
    reg.listeners.append(lambda: seen.append(len(reg)))
    reg.open_all()
    assert d.status == "error: RuntimeError: no port" and notes == ["fake: no port"]
    assert log == ["a.open"] and seen == [2]
    assert lost.status == "lost" and "b.open" not in log            # open, looking itself
    # tried again on the Ports schedule: 2 s, five times, then every 10 s
    tries = [100.0]
    for _ in range(8):
        reg.poll(1 / 60, 0.0, router=object())              # not yet
        assert log.count("a.open") == len(tries)
        clock.t = tries[-1] + (devices.RETRY_S if len(tries) <= devices.RETRY_FAST
                               else devices.RETRY_SLOW_S)
        reg.poll(1 / 60, 0.0, router=object())
        tries.append(clock.t)
        assert log.count("a.open") == len(tries), tries
    assert notes == ["fake: no port"]                       # said once
    assert "a.poll" not in log                              # never polled while shut
    assert "b.open" not in log and "b.close" not in log     # the lost one is left to itself…
    assert log.count("b.poll") == 16                        # …and polled every frame
    d.open_fails = False
    clock.t += devices.RETRY_SLOW_S
    reg.poll(1 / 60, 0.0, router=object())
    assert d.status == "connected" and seen == [2, 2]       # the listener re-points
    assert log[-5:] == ["a.open", "a.poll", "a.act", "b.poll", "b.act"]   # …runs this very frame
    # the schedule is midiports.Ports'
    assert (devices.RETRY_S, devices.RETRY_FAST, devices.RETRY_SLOW_S) == (
        midiports.RECONNECT_S, midiports.RECONNECT_FAST, midiports.RECONNECT_SLOW_S)
    assert [devices.retry_after(n) for n in range(9)] == [midiports.retry_after(n) for n in range(9)]


def test_a_desk_missing_at_launch_is_lost_its_rows_wait_and_it_comes_up_with_its_lights(build):
    r = build(entries(), plug=())
    apc, launch = r.devices.get("apc40"), r.devices.get("launch")
    assert (apc.status, launch.status) == ("lost", "lost")
    assert [ln.split("  ·  ")[2] for ln in status.device_lines(r.devices)] == ["lost", "lost"]
    n = len(apc.io.bindings)
    assert n > 100                                    # the desk's rows wait in the table
    frame(r)
    io = apc.io
    port = r.bus.plug(APC)
    io.link.desk.ports._next_try = 0.0                          # its retry is due
    frame(r)
    assert apc.status == "connected" and apc.io is io and len(io.bindings) == n
    assert port.sent[0].type == "sysex"               # the power-up, then the lights
    toggles = {m.note: m.velocity for m in port.sent if m.type == "note_on" and m.channel == 0}
    assert toggles[apc40.N_SCENE[2]] == (1 if r.reg["shape.1.faces"].value else 0)
    assert len(port.sent) > 50
    r.bus.ports[APC].queue.extend([cc(apc40.CC_MASTER, 127), cc(apc40.CC_MASTER, 64)])
    frame(r)                                          # and its rows act
    assert r.reg["output.dim"].value < 1.0
    # a generic entry with no port is an error line, never the first port there
    r2 = build(entries(launch=False) + [{"role": "nano", "kind": "midi", "enabled": True,
                                        "profile": "generic"}], plug=(APC,))
    assert r2.devices.get("nano").status.startswith("error: ValueError: the generic profile")
    bad = build([{"role": "x", "kind": "midi", "enabled": True, "profile": "akai"}], plug=())
    assert bad.devices.get("x").status == "error: ValueError: no MIDI profile 'akai'; one of " \
        "apc40, generic"


@pytest.mark.parametrize("step", ["open", "learn", "act", "send"])
def test_a_raise_in_open_learn_act_or_send_is_that_devices_error_line(step):
    log: list[str] = []
    a, b = Fake("a", log, raise_in=step, opened=False), Fake("b", log, opened=False)
    reg = devices.DeviceRegistry(devices=[a, b], notes=[])
    reg.open_all()
    if step == "open":
        assert a.status == "error: RuntimeError: boom"
        assert reg.notes == ["fake: boom"]               # an open's raise is said as a note
        assert "b.open" in log and b.status == "connected"
        reg.poll(1 / 60, 0.0, router=object(), learn=object())
        assert "b.poll" in log and "b.learn" in log and "b.act" in log
        assert "a.poll" not in log and a.status == "error: RuntimeError: boom"
        return
    reg.poll(1 / 60, 0.0, router=object(), learn=object())
    if step == "send":
        assert a.status == "connected" and reg.error == ""
        reg.send(object())
    assert a.status == "error: RuntimeError: boom"
    assert reg.error == "fake: RuntimeError: boom"
    assert f"b.{step}" in log and b.status == "connected"
    assert f"a.{step}" in log
