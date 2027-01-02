"""Any controller flies a camera by routes alone: a pad's sticks and triggers,
or a handheld controller's tilt, routed onto `camera.<n>.fly.*` through the
real `Router`, move the params' effective values and the flown pose, and the
twin-stick set (`routing.flight_rows`) takes its axes off the sticks' steering
job."""

from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.analyzer import engine
from support.presses import deliver
from support.totem import FakePad

from hyperspace import devices, gamepad, routing
from hyperspace.control import Control
from hyperspace.flight import Sphere
from hyperspace.library import Library
from hyperspace.pads import gesture
from hyperspace.pads.models import MODELS
from hyperspace.params import build_registry, declare_nodes
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.view import ViewState

from ._5 import ScriptedPad

DT = 1 / 60
CAM = "camera.1"
REST = [0.0, 0.0, 0.0, 0.0, -1.0, -1.0]          # raw axes: LX LY RX RY LT RT
LX, LY, RX, RY, LT, RT = range(6)


class Tilt(FakePad):
    """A handheld controller's motion sensors, a DualSense's: tilted by
    gravity's direction in its own frame."""

    model = MODELS["dualsense"]

    def hold(self, accel, n=150) -> None:
        for _ in range(n):
            self.motion.step((0.0, 0.0, 0.0), accel, DT)


@pytest.fixture()
def rig(tmp_path):
    audio, _ = engine()
    view = ViewState()
    reg = build_registry(view, Control(audio), audio, Library(tmp_path).meta_state)
    declare_nodes(reg, "camera", [CAM])
    table = Bindings.load(tmp_path / "desk.json")
    router = Router(reg, table)
    cam = view.nodes[CAM]
    cam.aim_sandbox(Sphere((0.0, 0.0, 0.0), 40.0))      # room to fly in the free zone
    reg[f"{CAM}.fly"].set(True)
    pad = ScriptedPad()
    tilt = Tilt()
    motion = devices.PadDevice("pad", {"controller": "dualsense"})
    motion.io = tilt
    rig = NS(reg=reg, table=table, router=router, view=view, cam=cam, pad=pad, tilt=tilt,
             now=0.0)

    def frames(n=60, axes=REST):
        for _ in range(n):
            rig.now += DT
            pad.frame(axes=axes)
            deliver(router, pad, rig.now)
            motion.feed(router.sources)
            router.modulate(DT, rig.now)
            reg.apply()
            view.integrate(DT)
    rig.frames = frames
    return rig


def _axes(**moved) -> list[float]:
    raw = list(REST)
    for name, v in moved.items():
        raw[globals()[name]] = v
    return raw


def value(rig, key: str) -> float:
    return rig.reg[f"{CAM}.fly.{key}"].value


def _middle(rig) -> None:
    """The aircraft back in the middle of its sandbox, as it is turned: room
    for the next move before the turn-back takes a share of it."""
    rig.cam.flight.p = np.zeros(3)


def _frame(cam) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The camera's nose, up and right, world axes."""
    nose, up, right = cam.flight.axes()
    return nose, up, right


def test_the_twin_stick_set_is_five_pushes_each_on_its_own_param():
    rows = routing.flight_rows(CAM)
    assert [(b.source, b.target, b.op, b.value) for b in rows] == [
        ("axis:RX", "camera.1.fly.roll", "push", 1.0),
        ("axis:RY", "camera.1.fly.pitch", "push", -1.0),
        ("axis:LX", "camera.1.fly.yaw", "push", 1.0),
        ("axis:RT", "camera.1.fly.throttle", "push", 0.5),
        ("axis:LT", "camera.1.fly.brake", "push", 1.0)]
    assert [b.source for b in routing.flight_rows("camera.2", "p2")][:1] == ["axis@p2:RX"]
    kept, dropped = routing.referee(rows)
    assert kept == rows and dropped == []


def test_a_pads_sticks_and_triggers_fly_the_camera_through_the_router(rig):
    rig.table.set_routes([*rig.table.routes(), *routing.flight_rows(CAM)])
    assert rig.table.dropped == []
    rig.frames()
    # every route's axis is off the sticks' steering job
    lanes = {gamepad.LANES[i] for i in rig.router.claimed("axis")}
    assert {"RX", "RY", "LX", "RT", "LT"} <= lanes
    # at rest: the stick centred, the lever at its base
    for key, want in (("roll", 0.0), ("pitch", 0.0), ("yaw", 0.0), ("throttle", 0.5),
                      ("brake", 0.0)):
        assert value(rig, key) == pytest.approx(want, abs=1e-6), key
    cruise = rig.cam.flight.speed

    _middle(rig)
    rig.frames(60, axes=_axes(RT=1.0))                     # the right trigger: full throttle
    assert value(rig, "throttle") == pytest.approx(1.0, abs=1e-3)
    assert rig.reg[f"{CAM}.fly.throttle"].base == pytest.approx(0.5)   # the lever stays
    assert rig.cam.flight.speed > cruise + 0.1
    rig.frames(60, axes=_axes(LT=1.0))                     # the left trigger: brake
    assert value(rig, "brake") == pytest.approx(1.0, abs=1e-3)
    assert rig.cam.flight.speed < cruise
    rig.frames(30)

    _middle(rig)
    rig.frames(axes=_axes(RX=1.0))                         # right stick right: roll right
    assert value(rig, "roll") == pytest.approx(1.0, abs=1e-3)
    assert rig.cam.controls.roll == pytest.approx(value(rig, "roll"))
    _, _, right = _frame(rig.cam)
    assert right[1] < -0.3                                 # the right wing down
    for _ in range(3):                                     # let go: the wings level
        _middle(rig)
        rig.frames(60)
    assert value(rig, "roll") == pytest.approx(0.0, abs=1e-3)
    assert abs(_frame(rig.cam)[2][1]) < 0.1

    _middle(rig)
    nose0 = _frame(rig.cam)[0]
    rig.frames(30, axes=_axes(RY=1.0))                     # pulled back: the nose lifts
    assert value(rig, "pitch") == pytest.approx(1.0, abs=1e-3)
    assert _frame(rig.cam)[0][1] > nose0[1] + 0.2
    rig.frames(30)

    _middle(rig)
    nose0, _, right0 = _frame(rig.cam)
    rig.frames(30, axes=_axes(LX=1.0))                     # left stick right: the nose swings right
    assert value(rig, "yaw") == pytest.approx(1.0, abs=1e-3)
    assert float(np.dot(_frame(rig.cam)[0], right0)) > 0.2
    at = rig.cam.pose.position[:3]
    assert np.linalg.norm(at) <= 40.0 and np.all(np.isfinite(at))


def test_a_handheld_controllers_tilt_rolls_and_pitches_the_camera(rig):
    rows = [Binding("motion:roll", f"{CAM}.fly.roll", "push", 1.0),
            Binding("motion:pitch", f"{CAM}.fly.pitch", "push", 1.0),
            *[b for b in routing.flight_rows(CAM) if not b.target.endswith((".roll", ".pitch"))]]
    rig.table.set_routes([*rig.table.routes(), *rows])
    assert rig.table.dropped == []
    rig.tilt.hold((0.0, 1.0, 0.0))                         # held flat, face up
    rig.frames()
    assert value(rig, "roll") == pytest.approx(0.0, abs=1e-3)
    assert value(rig, "pitch") == pytest.approx(0.0, abs=1e-3)

    t = np.radians(30.0)
    rig.tilt.hold((-np.sin(t), np.cos(t), 0.0))            # right side down 30 degrees
    rig.frames(45)
    want = 30.0 / gesture.TILT_DEG
    assert value(rig, "roll") == pytest.approx(want, abs=0.02)
    assert rig.cam.controls.roll == pytest.approx(value(rig, "roll"))
    assert _frame(rig.cam)[2][1] < -0.2                    # banked right

    rig.tilt.hold((0.0, np.cos(t), -np.sin(t)))            # level, far edge up 30 degrees
    nose0 = _frame(rig.cam)[0]
    rig.frames(30)
    assert value(rig, "roll") == pytest.approx(0.0, abs=0.02)
    assert value(rig, "pitch") == pytest.approx(want, abs=0.02)
    assert _frame(rig.cam)[0][1] > nose0[1]                # the nose lifts
