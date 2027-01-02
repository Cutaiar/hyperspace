"""The OSC device: a device made from its entry alone. A phone
app's faders (``/x``, ``/y``) are continuous sources under the role
(``phone:x``), its pads (``/hit``) triggers with a velocity delivered as
rows; `lost` after a silence and back on the next message.

Every message is sent in-process by `pythonosc`'s own client to 127.0.0.1 on
an ephemeral port the device bound itself (``port = 0``), so no fixed port
can be busy and nothing leaves the machine. Every home is a scratch one; the
routes come from a fixture loadable patch
(tests/fixtures/osc/phone-routes.json).
"""

from __future__ import annotations

import math
import shutil
import socket
import time
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from conftest import boot_home
from pythonosc.udp_client import SimpleUDPClient
from support.presses import press_momentary

from hyperspace import deviceentry, devices, learn, osc, oscin, oscsource, routing, tempo
from hyperspace.routing import Binding
from hyperspace.surface import status
from tools.local_source import LocalHub

FIXTURE = Path(__file__).resolve().parent.parent / "fixtures" / "osc" / "phone-routes.json"

PHONE = {"role": "phone", "kind": "osc", "host": "127.0.0.1", "port": 0,
         "axes": ["/x", "/y"], "hits": ["/hit", "/pad"]}


def _show(tmp_path, entry: dict = PHONE, *, loadable: bool = True):
    """The app's construction order over a scratch home, with the device
    entry `entry` checked as the registry's are (`deviceentry.checked`) and
    nothing else (no library): the registry made from that entry alone, handed
    to the router and the Learn as app.main does, opened, the fixture loadable
    patch loaded."""
    home = tmp_path / "home"
    (home / "loadable").mkdir(parents=True)
    shutil.copyfile(FIXTURE, home / "loadable" / FIXTURE.name)
    entries, problems, said = deviceentry.checked([entry], home)
    cfg = {"notes": [*problems, *said]}
    app = boot_home(home)
    lrn = learn.Learn(app.reg, app.router.table, lane=app.router.lane)
    rig = devices.DeviceRegistry(
        entries,
        devices.Context(reg=app.reg, table=app.router.table, learn=lrn, home=home,
                        notes=cfg.setdefault("notes", []),
                        sources=LocalHub(oscin.IN, oscsource.OscSource)))
    app.router.use(rig)
    lrn.devices = rig
    rig.open_all()
    if loadable:
        assert app.loaded_patch.load(FIXTURE.stem) == []
        assert app.loaded_patch.notes == [] and app.router.table.dropped == []
    return NS(app=app, rig=rig, learn=lrn, cfg=cfg, home=home, now=[0.0])


def _client(s, role: str = "phone") -> SimpleUDPClient:
    d = s.rig.get(role)
    d.poll(0.0, 0.0)                    # (the program says which port it took)
    return SimpleUDPClient("127.0.0.1", d.io.port)


def _frame(s, dt: float = 1 / 60) -> None:
    """One frame's device slots and modulation pass, on the test's clock."""
    s.now[0] += dt
    s.rig.poll(dt, s.now[0], router=s.app.router, learn=s.learn)
    s.rig.feed(s.app.router)
    s.app.router.modulate(dt=dt)
    s.app.reg.apply()


def _until(s, cond, what: str, wait: float = 2.0) -> None:
    """Frames until `cond()` — a datagram on localhost lands within
    microseconds, but never inside the send call itself."""
    end = time.monotonic() + wait
    while True:
        _frame(s)
        if cond():
            return
        if time.monotonic() > end:
            raise AssertionError(f"no {what} within {wait} s")
        time.sleep(0.002)



def test_an_osc_entry_alone_adds_the_device_and_a_fader_moves_a_routed_param(tmp_path):
    s = _show(tmp_path)
    reg, router = s.app.reg, s.app.router
    d = s.rig.get("phone")
    assert isinstance(d, osc.OscDevice) and d.kind == "osc"
    assert d.schemes == d.feeds == ("phone",) and d.rows == ("phone",)
    assert s.cfg["notes"] == []
    # the role is the scheme: the page offers it, a Learn can be armed for it
    assert router.schemes() == ("lfo", "env", "seq", "phone")
    assert s.learn.wants() == ("desk", "phone")
    assert [p.address for p in d.sources] == ["phone:x", "phone:y", "phone:hit", "phone:pad"]
    assert [p.kind for p in d.sources] == ["value", "value", "trigger", "trigger"]
    assert all(p.velocity for p in d.sources if p.kind == "trigger")
    # nothing heard: `lost`, the routes dormant, the camera where the loadable patch put it
    yaw0, pitch0 = reg["shape.1.orientation.y"].norm, reg["shape.1.orientation.x"].norm
    for _ in range(5):
        _frame(s)
    assert d.status == "lost" and router.feeds["phone"] is None
    assert not reg["shape.1.orientation.y"].modulated and not reg["shape.1.orientation.x"].modulated
    # published like the hands' lanes: names, labels, rests
    assert router.names["phone"] == {"x": 0, "y": 1}
    assert router.labels["phone"] == ["x", "y"] and router.rests["phone"] == [0.0, 0.0]
    # a message to /x moves the param routed from phone:x
    c = _client(s)
    c.send_message("/x", 0.8)
    _until(s, lambda: reg["shape.1.orientation.y"].modulated, "phone:x on shape.1.orientation.y")
    assert d.status == "connected"
    assert reg["shape.1.orientation.y"].eff_norm == pytest.approx(0.8, abs=1e-6)
    assert reg["shape.1.orientation.y"].norm == pytest.approx(yaw0)              # the base never moves
    # /y has not been sent: its lane reads NaN and its push row stays dormant
    assert math.isnan(router.feeds["phone"][1]) and not reg["shape.1.orientation.x"].modulated
    c.send_message("/y", 1.0)
    _until(s, lambda: reg["shape.1.orientation.x"].modulated, "phone:y on shape.1.orientation.x")
    assert reg["shape.1.orientation.x"].eff_norm == pytest.approx(min(1.0, pitch0 + 0.25), abs=1e-6)
    assert status.device_lines(s.rig) == [
        f"phone  ·  osc  ·  connected  ·  4 sources  ·  UDP 127.0.0.1:{d.io.port}  ·  /y 1"]
    s.rig.apply([])                                   # the entry removed from the list
    assert d.io is None and d.status == "lost"
    router = s.app.router
    # gone from the router: no held value, and no longer offered on ROUTING
    for d in (router.feeds, router.labels, router.rests, router.names):
        assert "phone" not in d
    assert "phone" not in router.schemes()


def test_a_device_whose_role_is_clock_opens_and_its_fader_moves_a_param_beside_the_tempo(tmp_path):
    s = _show(tmp_path, {**PHONE, "role": "clock", "axes": ["/beat"]}, loadable=False)
    table, router = s.app.router.table, s.app.router
    table.set_routes([Binding("clock:beat", "shape.1.bright", "push", 0.5)])
    (d,) = s.rig.devices
    assert not d.status.startswith("error")
    _client(s, "clock").send_message("/beat", 1.0)
    _until(s, lambda: router.feeds.get("clock") is not None, "the fader")
    tempo.Clock().publish(router.sources)
    assert float(router.feeds["clock"][0]) == 1.0 and len(router.feeds["clock"]) == 1
    _until(s, lambda: s.app.reg["shape.1.bright"].modulated, "the route")


def test_an_axis_is_the_first_number_mapped_from_range_and_clamped():
    lay = osc.Layout({"axes": ["/acc"], "range": [-10, 10], "rest": {"/acc": 0.5}})
    assert lay.rests == [0.5] and lay.names == ["acc"]
    assert [lay.norm(v) for v in (-10, 0, 10, 99)] == [0.0, 0.5, 1.0, 1.0]
    assert oscin.number(["a", True, 3, 0.5]) == 3.0 and oscin.number(["a"]) is None
    assert oscin.number([float("nan"), 0.25]) == 0.25


def test_connected_within_timeout_and_held_while_silent_unless_hold_false(tmp_path):
    s = _show(tmp_path / "held", {**PHONE, "timeout": 2.0})
    reg, router = s.app.reg, s.app.router
    d = s.rig.get("phone")
    c = _client(s)
    c.send_message("/x", 0.6)
    _until(s, lambda: d.status == "connected", "the first message")
    s.now[0] += 1.9
    _frame(s)
    assert d.status == "connected"
    s.now[0] += 0.2                                  # 2.1 s of silence
    _frame(s)
    assert d.status == "lost"
    # held: a phone fader left alone keeps its place
    assert router.feeds["phone"][0] == pytest.approx(0.6, abs=1e-6)
    assert reg["shape.1.orientation.y"].eff_norm == pytest.approx(0.6, abs=1e-6)
    c.send_message("/x", 0.2)
    _until(s, lambda: d.status == "connected", "the next message")
    assert reg["shape.1.orientation.y"].eff_norm == pytest.approx(0.2, abs=1e-6)

    # hold = false: the routes go in a silence
    s = _show(tmp_path / "dormant", {**PHONE, "timeout": 1.0, "hold": False})
    reg, router = s.app.reg, s.app.router
    d = s.rig.get("phone")
    c = _client(s)
    c.send_message("/x", 0.6)
    _until(s, lambda: reg["shape.1.orientation.y"].modulated, "the route")
    s.now[0] += 1.5
    _frame(s)
    assert d.status == "lost" and router.feeds["phone"] is None
    assert not reg["shape.1.orientation.y"].modulated
    c.send_message("/y", 0.4)                        # back; /x not resent: still dormant
    _until(s, lambda: d.status == "connected", "the next message")
    _frame(s)
    assert math.isnan(router.feeds["phone"][0]) and not reg["shape.1.orientation.y"].modulated


def test_a_hit_fires_its_rows_by_velocity(tmp_path):
    """`/hit` is a trigger: its rows act through the table like a pad
    button's — a toggle flips on a press, `abs` lands the velocity (the
    message's first number), a velocity of 0 presses nothing."""
    s = _show(tmp_path)
    reg, table = s.app.reg, s.app.router.table
    table.add(Binding("phone:hit", "shape.1.points", "toggle"))
    table.add(Binding("phone:hit", "shape.1.bright", "abs"))
    points = reg["shape.1.points"].value
    c = _client(s)
    c.send_message("/hit", 0.3)
    _until(s, lambda: reg["shape.1.points"].value != points, "the toggle")
    assert reg["shape.1.bright"].norm == pytest.approx(0.3, abs=1e-6)
    c.send_message("/hit", 0.0)                      # a release: nothing toggles, abs lands 0
    _until(s, lambda: reg["shape.1.bright"].norm == 0.0, "the release")
    assert reg["shape.1.points"].value != points
    c.send_message("/hit", [])                       # no argument: velocity 1
    _until(s, lambda: reg["shape.1.points"].value == points, "the second press")
    assert reg["shape.1.bright"].norm == pytest.approx(1.0)
    # an address the entry does not list is heard (connected) and does nothing
    c.send_message("/elsewhere", 1.0)
    _until(s, lambda: s.rig.get("phone").message.startswith("/elsewhere"), "the stray")
    assert reg["shape.1.points"].value == points


def _chasing(s):
    """A phone hit held on the base chase, BACK's row beside it."""
    from hyperspace.params import CHASE_PARAM

    s.app.router.table.add(Binding("phone:hit", CHASE_PARAM, "momentary"))
    c = _client(s)
    c.send_message("/hit", 1.0)
    _until(s, lambda: s.app.reg.chasing, "the press")
    return c


def test_a_momentary_hit_holds_until_0_silence_the_row_going_or_close(tmp_path):
    # the sender dies mid press: it lets go at its silence
    s = _show(tmp_path / "dies")
    d = s.rig.get("phone")
    _chasing(s)
    _frame(s, dt=d.timeout / 2)
    assert s.app.reg.chasing, "not silent long enough"
    _frame(s, dt=d.timeout)
    assert d.status == "lost" and not s.app.reg.chasing
    assert not d._pressed

    # a dead sender does not block another button's release
    s = _show(tmp_path / "other")
    d = s.rig.get("phone")
    _chasing(s)
    p = s.app.reg["deck.chase"]
    press_momentary(p, "pad:VIEW", True)        # BACK down too
    _frame(s, dt=d.timeout * 2)
    assert s.app.reg.chasing, "BACK still holds it"
    press_momentary(p, "pad:VIEW", False)
    assert not s.app.reg.chasing

    # a release lets go at once and the sender is forgotten
    s = _show(tmp_path / "release")
    d = s.rig.get("phone")
    c = _chasing(s)
    c.send_message("/hit", 0.0)
    _until(s, lambda: not s.app.reg.chasing, "the release")
    assert not d._pressed

    # a row going under the press lets go
    s = _show(tmp_path / "row")
    _chasing(s)
    table = s.app.router.table
    table.remove(next(b for b in table.bindings if b.source == "phone:hit"))
    _frame(s)
    assert not s.app.reg.chasing

    # the device closed mid press lets go
    s = _show(tmp_path / "close")
    d = s.rig.get("phone")
    _chasing(s)
    d.close()
    assert not s.app.reg.chasing


def test_a_busy_udp_port_is_the_devices_error_until_it_frees(tmp_path, monkeypatch):
    """The port is one this test holds itself (ephemeral), so nothing else on
    the machine can make the test pass or fail."""
    monkeypatch.setattr(oscsource, "AGAIN_S", 0.0)
    blocker = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    blocker.bind(("127.0.0.1", 0))
    port = blocker.getsockname()[1]
    try:
        entry = {"role": "phone", "kind": "osc", "enabled": True, "host": "127.0.0.1",
                 "port": port, "axes": ["/x"]}
        rig = devices.DeviceRegistry([entry], devices.Context(sources=LocalHub(oscin.IN, oscsource.OscSource)))
        rig.open_all()
        d = rig.get("phone")
        rig.poll(1 / 60, 0.0)
        assert d.status.startswith("error: UDP ") and f":{port}" in d.status
    finally:
        blocker.close()
    rig.poll(1 / 60, 0.0)
    assert d.status == "lost" and d.io.port == port
    rig.close()


def test_a_learn_for_the_role_takes_a_hit_as_a_row_and_a_moved_fader_as_a_route(tmp_path):
    s = _show(tmp_path)
    reg, table, lrn = s.app.reg, s.app.router.table, s.learn
    c = _client(s)
    points = reg["shape.1.points"].value
    lrn.arm("shape.1.points", "phone")
    c.send_message("/pad", 1.0)
    _until(s, lambda: lrn.learning is None, "the hit learn")
    (row,) = [b for b in table.bindings if b.source == "phone:pad"]
    assert (row.target, row.op) == ("shape.1.points", "toggle")
    assert reg["shape.1.points"].value == points        # the learning press acts on nothing
    assert "phone:pad" in routing.bindings_path(s.home).read_text()     # the meta controller's, as a pad's
    c.send_message("/pad", 1.0)
    _until(s, lambda: reg["shape.1.points"].value != points, "the learned row")
    # a fader moved from its rest becomes a route
    lrn.arm("shape.1.bright", "phone")
    c.send_message("/x", 0.05)                       # not far enough from its rest
    _until(s, lambda: s.rig.get("phone").message.startswith("/x"), "the nudge")
    assert lrn.learning == "shape.1.bright"
    c.send_message("/x", 0.9)
    _until(s, lambda: lrn.learning is None, "the fader learn")
    assert table.owner("shape.1.bright").source == "phone:x"
