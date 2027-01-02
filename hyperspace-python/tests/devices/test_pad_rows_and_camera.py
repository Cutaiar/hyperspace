# ruff: noqa: F811 — `build` is a support fixture taken as an argument
"""A pad's rows each frame and the steering pad's steering job: the axis lanes it
feeds, the stick that turns the target unless a route or the totem holds it."""

import math

import pytest
from support.device_inputs import ScriptedPad, build, entries, frame  # noqa: F401
from support.pad_learn import ScriptedPad as LearnPad
from support.totem import rig as totem_rig

import hyperspace.gamepad as gp
from devices._7 import EDGE, driven, lane, learn_rig, stick_rig
from hyperspace import devices
from hyperspace.routing import Binding
from hyperspace.surface.clients import CONTROLLER
from hyperspace.surface.engine import Surface


def test_the_pad_feeds_its_lanes_fires_its_rows_and_its_unrouted_stick_turns_the_target(build, tmp_path):
    # the pad device publishes the axes' names, labels and rests, feeds the axis lanes,
    # delivers its rows and runs the sticks' steering job: a stick no route names turns the target, a
    # routed one leaves its job; Learn pad completes through it and the learning press
    # fires nothing else
    r = build(entries(launch=False) + [{"role": "pad", "kind": "gamepad", "enabled": True,
                                        "usb": False}], plug=())
    d = r.devices.get("pad")
    pad = d.io
    assert isinstance(pad, ScriptedPad) and d.status == "connected" and pad.status == "connected"
    yaw = r.reg["shape.1.orientation.y"]
    y0 = yaw.base
    pad.frame(axes=[1.0, 0.0, 0.0, 0.0, -1.0, -1.0])
    frame(r)
    assert r.router.labels["axis"] == list(gp.LANE_LABELS)   # the six, then the dials
    assert r.router.rests["axis"] == list(gp.LANE_RESTS)
    assert float(r.router.feeds["axis"][0]) == pytest.approx(1.0)
    assert yaw.base > y0                                     # the left stick turns the target
    r.table.add(Binding("axis:LX", "instances.1.amplitude", "position", 1.0))
    y1 = yaw.base
    pad.frame(axes=[1.0, 0.0, 0.0, 0.0, -1.0, -1.0])
    frame(r)
    assert yaw.base == y1                                    # routed: off its steering job
    faces = r.reg["shape.1.faces"].value
    r.learn.arm("shape.1.points", "pad")
    pad.frame()
    pad.frame(held={gp.A})                                   # pad:S is view.faces's
    frame(r)
    assert any(b.source == "pad:S" and b.target == "shape.1.points" for b in r.table.bindings)
    assert r.reg["shape.1.faces"].value == faces                # the learning press only learned
    pad.source = None
    frame(r)
    assert d.status == "lost" and r.router.feeds["axis"] is None

    # defaults author no look: a second pad's unrouted sticks do nothing; the primary's
    # still turn
    rig = learn_rig(tmp_path / "second")
    ctx = devices.Context(reg=rig.reg, table=rig.table)
    one, two = LearnPad(), LearnPad()
    d1 = devices.PadDevice("pad", ctx=ctx, io=one)
    d2 = devices.PadDevice("p2", ctx=ctx, io=two)
    d2.qualifier = "p2"
    yaw = rig.reg["shape.1.orientation.y"]
    y0 = yaw.base
    one.frame()
    two.frame(axes=[1.0, 0, 0, 0, -1, -1])
    for d in (d1, d2):
        d._dt = 1 / 60                                   # (no poll: the pads are scripted)
        d.act(rig.router)
    assert yaw.base == y0                                # p2's stick: no steering job
    assert float(rig.router.feeds["axis@p2"][0]) == pytest.approx(1.0)
    one.frame(axes=[1.0, 0, 0, 0, -1, -1])
    for d in (d1, d2):
        d._dt = 1 / 60                                   # (no poll: the pads are scripted)
        d.act(rig.router)
    assert yaw.base > y0                                 # the primary's turns


def test_a_routed_stick_leaves_the_steering_job():
    reg, router, pad, dev = stick_rig(EDGE)
    pad.frame()
    dev.act(router)
    assert lane(router) == 1.0
    assert reg["shape.1.orientation.y"].base == pytest.approx(0.0, abs=1e-9)   # the route took it off the job

    # not the first pad on its deck: nothing else takes the stick, so a route is heard
    # (Learn accepts `axis@p2:LX`), or the stick would be dead
    reg, router, pad, dev = stick_rig()
    dev.steers = lambda _router: False
    pad.frame()
    dev.act(router)
    assert lane(router) == 1.0
    assert reg["shape.1.orientation.y"].base == pytest.approx(0.0, abs=1e-9)


def test_a_real_joycon_stick_turns_the_target_with_the_totem_off():
    reg, _, _ = driven("rest")
    assert reg["shape.1.orientation.y"].base == pytest.approx(0.0, abs=1e-3)      # at rest: nothing
    assert reg["shape.1.orientation.x"].base == pytest.approx(0.0, abs=1e-3)
    reg, _, _ = driven("stick right")
    assert abs(reg["shape.1.orientation.y"].base) > 1e-3
    reg, _, _ = driven("stick up")
    assert abs(reg["shape.1.orientation.x"].base) > 1e-3
    reg, _, _ = driven("axis:LT")
    assert reg["shape.1.depth4"].base == pytest.approx(totem_rig()[0]["shape.1.depth4"].base, abs=1e-9)

    # a routed stick is heard only with the totem on and turns with it off
    reg, router, pad, dev = stick_rig()
    pad.frame()
    dev.act(router)
    assert math.isnan(lane(router))                           # off: the route lets go...
    yaw = reg["shape.1.orientation.y"].base
    assert yaw != pytest.approx(0.0, abs=1e-6)                # ...and the stick turns the target
    reg["totem.on"].set(True)
    pad.frame()
    dev.act(router)
    assert lane(router) == 1.0                                # on: the route hears it...
    assert reg["shape.1.orientation.y"].base == pytest.approx(yaw, abs=1e-9)   # ...and nothing orbits
    reg["totem.on"].set(False)
    pad.frame()
    dev.act(router)
    assert math.isnan(lane(router))


def test_all_a_pad_writes_is_a_controllers_commands(build, monkeypatch):
    r = build(entries(launch=False, apc=False) + [{"role": "pad", "kind": "gamepad", "enabled": True}], plug=())
    d = r.devices.get("pad")
    sent: list = []
    real = Surface.land

    def land(self, batch, by):
        sent.append((by.role, [(c.verb, c.id) for c in batch.commands]))
        return real(self, batch, by)
    monkeypatch.setattr(Surface, "land", land)
    d.io.frame(held={gp.A}, axes=[1.0, 0.0, 0.0, -1.0, -1.0, -1.0])
    was = {i: r.reg[i].base for i in ("shape.1.faces", "shape.1.orientation.y", "shape.1.scale")}
    frame(r)
    assert {i for i, v in was.items() if r.reg[i].base != v} == set(was)
    assert {role for role, _ in sent} == {CONTROLLER}
    assert ("set", "shape.1.faces") in sent[0][1]
    assert sent[-1][1][-1] == ("nudge", "shape.1.scale") and len(sent[-1][1]) > 1, "a frame of the sticks is one batch"
    sent.clear()
    r.learn.arm("shape.1.points", "pad")
    d.io.frame()
    d.io.frame(held={gp.B})
    frame(r)
    assert any(c == ("complete", "") for _, cs in sent for c in cs) and not r.learn.learning
