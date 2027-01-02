"""Helpers the Kinect tests of this part share: stand-in sensors (one that
replays frames, one that streams and takes requests), a stand-in libfreenect,
and the binding-table doubles a sink row is read through."""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace as NS

import numpy as np

from hyperspace import devices, kinect, kinectsource, routing, sources
from tools.local_source import LocalLink

F = 575.0
O = kinect.Options


def until(fn, s: float = 3.0) -> bool:
    end = time.monotonic() + s
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.005)
    return False


def depth_at(*pixels, shape=(480, 640)) -> np.ndarray:
    d = np.zeros(shape, np.uint16)
    for row, col, mm in pixels:
        d[row, col] = mm
    return d


class FakeSensor:
    """Frames from a list, then nothing (or the fault it is given)."""

    def __init__(self, frames, fault=None, open_fault=None):
        self.frames, self.fault, self.open_fault = list(frames), fault, open_fault
        self.focal = F
        self.closed = threading.Event()

    def open(self):
        if self.open_fault:
            raise self.open_fault

    def read(self):
        if self.frames:
            return self.frames.pop(0)
        if self.fault:
            raise self.fault
        time.sleep(0.005)
        return None

    def close(self):
        self.closed.set()


class Steered:
    """A sensor that streams one picture every few ms and takes requests."""

    def __init__(self, picture=None, fail=(), gate=None, fault=None, o=None):
        self.picture = picture if picture is not None else depth_at((240, 320, 2000))
        self.focal = F
        self.o = o or O()
        self.applied: list[tuple[str, str, object]] = []
        self.polled = 0
        self.fail, self.gate, self.fault = set(fail), gate, fault
        self.closed = threading.Event()
        self.entered = threading.Event()

    def open(self):
        pass

    def read(self):
        time.sleep(0.004)
        return self.picture, None

    def poll(self, now):
        self.polled += 1

    def apply(self, kind, value):
        self.applied.append((threading.current_thread().name, kind, value))
        self.entered.set()
        if self.gate is not None:
            self.gate.wait(3)
        if kind in ("reconnect",) and self.fault:
            raise self.fault
        if kind in self.fail:
            return f"{kind}: libfreenect said -1"
        return ""

    def info(self):
        return {"model": "1414", "tilt": 1.0, "tilt_status": "stopped", "accel": (0.0, 9.8, 0.0),
                "frames": {"depth": 0, "video": 3}, "restarts": 2, "can": {"tilt": "", "led": ""}}

    def close(self):
        self.closed.set()



def device(*sensors, **entry):
    made = iter(sensors)
    return kinect.KinectDevice("room", entry, sensor=lambda o: next(made))


def program(name: str, make=None) -> devices.Context:
    """A context in which sensor `name` (``kinect:0``) is held by its program's own code
    (`kinectsource.SensorSource`), with no channel between; `make` its sensor's class."""
    hub = sources.Hub()
    kind = name.partition(":")[0]
    hub.links[name] = LocalLink(name, lambda wire: kinectsource.SensorSource(wire, kind, make=make))
    return devices.Context(sources=hub)


def live(d) -> None:
    assert until(lambda: d.status == "connected")
    assert until(lambda: d.telemetry.live)


class Lib:
    """freenect_* functions that record their calls. `motor_opens`: whether
    a device opened with the motor part takes."""

    def __init__(self, motor_opens=True, enabled=3, accel=(-0.38, 9.44, 0.2), tilt=1.0):
        self.calls: list[tuple] = []
        self.motor_opens, self.enabled, self.accel, self.tilt = motor_opens, enabled, accel, tilt
        self.subs = 0
        self.missing: set[str] = set()
        self.status = 0

    def __getattr__(self, name):
        if not name.startswith("freenect_") or name.removeprefix("freenect_") in self.missing:
            raise AttributeError(name)

        def call(*a):
            self.calls.append((name.removeprefix("freenect_"), *a))
            return getattr(self, "_" + name.removeprefix("freenect_"), lambda *a: 0)(*a)
        return call

    def _select_subdevices(self, ctx, sub):
        self.subs = sub

    def _num_devices(self, ctx):
        return 1

    def _open_device(self, ctx, dev, i):
        return -1 if (self.subs & 1 and not self.motor_opens) else 0

    def _camera_to_world(self, dev, x, y, z, bx, by):
        bx._obj.value, by._obj.value = 0.5, 0.5

    def _enabled_subdevices(self, ctx):
        return self.enabled

    def _get_tilt_state(self, dev):
        return 1

    def _get_tilt_degs(self, st):
        return self.tilt

    def _get_tilt_status(self, st):
        return self.status

    def _get_mks_accel(self, st, bx, by, bz):
        bx._obj.value, by._obj.value, bz._obj.value = self.accel

    def _get_ir_brightness(self, dev):
        return 30

    def _get_exposure(self, dev, b):
        b._obj.value = 10000
        return 0

    def named(self, *names):
        return [c for c in self.calls if c[0] in names]


MOVES = ("set_tilt_degs", "set_led", "set_ir_brightness", "set_flag", "set_exposure")


class Rows:
    """A binding table's sinks, as `routing.sink_values` reads them."""

    def __init__(self, *rows):
        self.rows = rows

    def sinks(self, role=None, *, enabled=True):
        return [b for b in self.rows if b.is_sink and (role is None or b.sink[0] == role)]


def sink_row(role, k, param):
    return routing.Binding(f"param:{param}", routing.sink_target(role, k), routing.SINK_OP)


class Reg:
    def __init__(self, **norm):
        self.norm = norm

    def get(self, pid):
        n = self.norm.get(pid)
        return None if n is None else NS(kind=None, eff_norm=n)


def sink_device(*rows, sensor=None):
    s = sensor or Steered()
    d = kinect.KinectDevice("room", {}, devices.Context(table=Rows(*rows)), sensor=lambda o: s)
    return d, s


