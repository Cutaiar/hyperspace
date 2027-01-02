"""A Kinect held by a program of its own (`kinectsource`) and had by the engine over the channel
(`kinectlink`): its pictures, its requests and its failures, and either side going away."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace as NS
from typing import ClassVar

import numpy as np
import pytest
from support.wire import Engine

from devices._12 import Steered, program, until
from hyperspace import channelnative, kinect, kinectsource, kinectspec, sources, usbbus
from hyperspace.kinectspec import Fault, Options

TESTS = Path(__file__).resolve().parents[1]


def run(main: str, folder: Path) -> subprocess.Popen:
    """A program of `support.hardware`, as the engine starts one."""
    env = {**os.environ, "PYTHONPATH": os.pathsep.join((str(TESTS), str(TESTS.parent)))}
    return subprocess.Popen([sys.executable, "-c", f"from support import hardware; hardware.{main}()",
                             "--dir", str(folder), "--supervised"], stdin=subprocess.PIPE, env=env)


# ---- which sensors there are ----

def test_every_sensor_on_the_bus_is_offered_by_its_place_or_its_serial(monkeypatch):
    def unit(pid, serial=""):
        return NS(idVendor=kinectspec.USB_VENDOR, idProduct=pid, serial=serial)
    monkeypatch.setattr(usbbus, "serial", lambda dev: dev.serial)
    old, one, hub = kinectspec.USB_CAMERA, kinectspec.USB_ONE, kinectspec.USB_ONE_ADAPTOR
    assert kinectsource.offered([unit(old), NS(idVendor=1, idProduct=old), unit(old)], set()) == ["kinect:0", "kinect:1"]
    known: set[str] = set()
    assert kinectsource.offered([unit(hub), unit(one)], known) == ["kinect2:#0"]
    assert kinectsource.offered([unit(hub), unit(one, "77")], known) == ["kinect2:77"]
    assert kinectsource.offered([unit(hub), unit(one)], known) == [], "just plugged back: the next look reads it"
    assert kinectsource.offered([unit(hub)], known) == [kinectsource.ADAPTOR]


# ---- the sensor's words, with no channel between ----

class Held(Steered):
    """A sensor that notes how it was opened."""

    made: ClassVar[list] = []

    def __init__(self, o):
        super().__init__(o=o)
        Held.made.append(self)

    def info(self):
        return {"accel": (1.0, 2.0, 3.0), "frames": {}, "video": self.o.video}


def test_the_sensor_is_opened_by_the_entrys_options_and_let_go_with_the_device():
    Held.made.clear()
    ctx = program("kinect:0", Held)
    d = kinect.KinectDevice("room", {"colors": True, "near": 0.9}, ctx)
    assert Held.made == [], "nothing is opened before it is asked for"
    d.open()
    try:
        assert until(lambda: d.status == "connected")
        assert Held.made[0].o == Options(colors=True, near=0.9)
        assert until(lambda: d.telemetry.accel == (1.0, 2.0, 3.0))
    finally:
        d.close()
    ctx.sources.links["kinect:0"].take()         # (the program's next look)
    assert Held.made[0].closed.is_set() and len(Held.made) == 1


def test_what_the_program_cannot_do_is_the_devices_status_and_it_is_asked_again(monkeypatch):
    monkeypatch.setattr(kinect, "RETRY_S", 0.05)
    tried = []

    class Busy(Held):
        def open(self):
            tried.append(1)
            if len(tried) < 3:
                raise Fault("another app holds the Kinect")
    d = kinect.KinectDevice("room", {}, program("kinect:0", Busy))
    d.open()
    try:
        assert until(lambda: d.status == "error: another app holds the Kinect")
        assert until(lambda: d.status == "connected") and len(tried) == 3
    finally:
        d.close()
    d = kinect.KinectDevice("room", {"index": 1}, program("kinect:0", Held))
    d.open()
    try:
        assert until(lambda: d.status.startswith("error: no Kinect found"))
    finally:
        d.close()


def test_a_sensor_that_takes_long_to_open_is_waited_for(monkeypatch):
    monkeypatch.setattr(kinect, "STALL_S", 0.1)
    ctx = program("kinect:0", Held)
    link = ctx.sources.links["kinect:0"]
    opening = time.monotonic() + 0.5
    real = link.source.step
    link.source.step = lambda: time.monotonic() > opening and real()
    d = kinect.KinectDevice("room", {}, ctx)
    d.open()
    try:
        assert until(lambda: d.status == "connected")
        assert d.telemetry.reconnects == 0
    finally:
        d.close()


# ---- the program, over the real channel ----

@pytest.fixture()
def real(tmp_path) -> Iterator[NS]:
    if not channelnative.built():
        if os.environ.get("CI"):
            pytest.fail(channelnative.WHY_NOT)
        pytest.skip(channelnative.WHY_NOT)
    hub = sources.Hub()
    entries = [{"role": f"k{i}", "kind": "kinect", "enabled": True, "index": i, "colors": True} for i in (0, 1)]
    e = Engine(tmp_path, patch=None, more=entries, hub=hub).start(hz=120)
    running: list[subprocess.Popen] = []

    def start() -> subprocess.Popen:
        running.append(run("kinects", e.dir))
        return running[-1]
    yield NS(e=e, hub=hub, start=start, d=e.devices.get("k0"), other=e.devices.get("k1"))
    for p in running:
        if p.poll() is None:
            p.kill()
        p.wait()
        p.stdin.close()
    e.close()


def test_a_kinects_cloud_and_pictures_come_from_its_program_and_outlive_it(real):
    r, d = real, real.d
    first = r.start()
    assert until(lambda: d.status == "connected" and d.cloud is not None, 20)
    assert r.other.status in ("error: another app holds the Kinect", "error: " + str(r.other._fault))
    # the picture is whole, of one frame, and new ones go on coming
    c = d.cloud
    assert c.n == (kinectspec.W // 2) * (kinectspec.H // 2)
    z = np.unique(c.points[:, 2])
    assert len(z) == 1 and 0.0 < 2.0 - z[0] < 2.1
    assert until(lambda: d.cloud.frame > c.frame + 20, 10) and until(lambda: d.cloud.colors is not None)
    pic = d.media_sources()["kinect:k0/color"]
    pic.open()
    assert until(lambda: pic.latest() is not None, 5)
    assert len(np.unique(pic.latest().pixels[..., :3])) == 1
    # a request goes there and what came of it comes back
    assert d.request("led", 1) == ""
    assert until(lambda: d.telemetry.led == "1" and d.telemetry.said == "sent led 1", 5)
    assert d.request("ir", 20) == ""
    assert until(lambda: d.telemetry.said == "ir: not one of mine", 5)
    assert d.telemetry.model == "made up" and d.telemetry.accel == (0.0, 9.8, 0.0)

    first.send_signal(signal.SIGKILL)
    assert until(lambda: d.status.startswith("error: ") and d.cloud is None, 5), "a dead program left a frozen person"
    r.start()
    assert until(lambda: d.status == "connected" and d.cloud is not None, 20)
    assert not r.e.errors
    # the engine's end of the pipe closed is the engine gone
    last = r.start()
    time.sleep(1.0)
    last.stdin.close()
    assert last.wait(timeout=10) == 0


def test_nothing_is_read_for_a_device_that_is_closed(real):
    r, d = real, real.d
    r.start()
    assert until(lambda: d.status == "connected", 20)
    began = time.monotonic()
    d.close()
    assert time.monotonic() - began < 1.0, "a close waits for no program"
    link = r.hub.link("kinect:0")
    time.sleep(0.3)
    assert link.picture("depth", 0.2) is None
