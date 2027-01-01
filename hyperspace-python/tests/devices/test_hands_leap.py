"""The Leap source against a fake ``leap``: connecting, frames, skeletons,
staleness, failures.

`LeapSource` imports the SDK bindings inside its constructor, so a fake
module in `sys.modules["leap"]` is the whole surface it uses. The connect
attempt runs on a thread; `source.connecting.join()` waits for it.
"""

from __future__ import annotations

import math
import os
import signal
import subprocess
import sys
import threading
from pathlib import Path
from types import SimpleNamespace as NS

import pytest
from fake_hands import hand as full_hand
from support.hands_leap import Clock, FakeLeap, source
from support.wire import Engine

from devices._12 import until
from hyperspace import detected, leapsource, sources
from hyperspace.channelnative import Standing
from hyperspace.hands import HandSettings, HandsIO, leapwire
from hyperspace.hands import core as hc
from hyperspace.handslink import RemoteHands
from tools.local_source import LocalLink

TESTS = Path(__file__).resolve().parents[1]


@pytest.fixture()
def leap(monkeypatch):
    fake = FakeLeap()
    monkeypatch.setitem(sys.modules, "leap", fake)
    return fake


def v3(x, y, z):
    return NS(x=x, y=y, z=z)


def hand(side="right", conf=1.0, y=200.0):
    return NS(type=NS(name=side.capitalize()), confidence=conf, grab_strength=0.0,
              pinch_strength=0.0, grab_angle=0.0, pinch_distance=80.0,
              palm=NS(position=v3(0.0, y, 0.0), normal=v3(0.0, -1.0, 0.0),
                      direction=v3(0.0, 0.0, -1.0), width=0.0))


def _floats(x):
    """Every leaf of a skeleton, which must be a plain float."""
    if isinstance(x, dict):
        return [v for k in x.values() for v in _floats(k)]
    if isinstance(x, (list, tuple)):
        return [v for k in x for v in _floats(k)]
    return [x]


def test_the_source_connects_on_a_thread_and_a_refusal_stays_off(leap):
    src, conn = source(leap, "screentop")
    assert isinstance(src.connecting, threading.Thread) and not src.connecting.is_alive()
    assert conn.connected and conn.mode == "ScreenTop"
    assert src.status == "connected" and src.on

    leap.refuse = RuntimeError("no service")
    src, conn = source(leap)
    assert src.status == "RuntimeError: no service" and not src.on
    assert not conn.connected and src.latest()[2] == {}


def test_a_tracking_frame_gives_features_and_a_skeleton_per_side_that_go_stale(leap):
    clock = Clock()
    src, conn = source(leap, clock=clock)
    conn.fire("on_device_event", NS())
    assert src.status == "tracking" and src.on
    assert src.latest() == (0, -1.0, {})
    clock.t = 1.0
    conn.fire("on_tracking_event", NS(hands=[hand("right"), hand("left", y=150.0)]))
    seq, t, hands = src.latest()
    assert (seq, t) == (1, 1.0) and set(hands) == {"left", "right"}
    feats, conf = hands["right"]
    assert feats["y"] == 200.0 and conf == 1.0 and math.isclose(feats["roll"], 0.0)
    clock.t = 1.0 + leapwire.STALE_S + 0.01                # no frame for too long: no hands
    assert src.latest() == (1, 1.0, {})

    clock = Clock()
    src, conn = source(leap, clock=clock)
    clock.t = 1.0
    conn.fire("on_tracking_event",
              NS(hands=[full_hand("right", "fist", (90.0, 210.0, 5.0)),
                        full_hand("left", "open", (-90.0, 190.0, 0.0))]))
    seq, t, skel = src.skeletons()
    assert (seq, t) == src.latest()[:2] == (1, 1.0) and set(skel) == {"left", "right"}
    for side, sk in skel.items():
        assert len(sk["digits"]) == len(hc.DIGITS) == 5
        for digit in sk["digits"]:
            assert len(digit) == len(leapwire.BONES) == 4
            for bone in digit:
                assert len(bone["prev"]) == len(bone["next"]) == 3 and len(bone["rot"]) == 4
                assert bone["width"] > 0
        feats = src.latest()[2][side][0]
        assert sk["palm"] == (feats["x"], feats["y"], feats["z"])   # the same hand
        assert len(sk["normal"]) == len(sk["direction"]) == 3 and sk["width"] == 85.0
        assert sk["arm"] is not None and len(sk["arm"]["prev"]) == 3
        # nothing the SDK owns survives the callback: plain floats throughout
        assert all(type(v) is float for v in _floats(sk))
    assert skel["right"]["palm"] == (90.0, 210.0, 5.0)
    # the fingertip is the distal bone's far end, as pinches() reads it
    tip = skel["right"]["digits"][1][3]["next"]
    f = full_hand("right", "fist", (90.0, 210.0, 5.0)).index.distal.next_joint
    assert tip == (f.x, f.y, f.z)
    clock.t = 1.0 + leapwire.STALE_S + 0.01                # no frame for too long: no skeleton
    assert src.skeletons() == (1, 1.0, {})

    # two hands of one side: the more confident one, features and skeleton alike
    clock = Clock()
    src, conn = source(leap, clock=clock)
    conn.fire("on_tracking_event",
              NS(hands=[full_hand("right", conf=0.3, at=(0.0, 100.0, 0.0)),
                        full_hand("right", conf=0.9, at=(0.0, 300.0, 0.0))]))
    skel = src.skeletons()[2]
    assert list(skel) == ["right"] and skel["right"]["palm"][1] == 300.0
    assert src.latest()[2]["right"][0]["y"] == 300.0     # the same hand as the features


class Remote:
    """The tracker's program's own code (`leapsource.TrackerSource`) and the engine's end of it, with
    no channel between."""

    def __init__(self, leap, mode="desktop", clock=None):
        self.clock = clock or Clock()
        self.tracker, self.conn = source(leap, clock=self.clock)
        self.link = LocalLink("leap:0", lambda wire: leapsource.TrackerSource(wire, self.tracker))
        self.hands = RemoteHands(self.link, mode, self.clock)


def test_the_hands_come_from_the_trackers_program_in_the_mode_asked_for(leap):
    r = Remote(leap, "hmd")
    io = HandsIO(HandSettings.from_config(), {"out": "", "mode": "hmd"}, source=r.hands, clock=r.clock)
    r.conn.fire("on_tracking_event", NS(hands=[full_hand("right")]))
    assert r.tracker.snapshot()[0] == 0, "nothing is read before the engine has asked"
    io.poll(1 / 60)
    assert r.conn.mode == "HMD" and io.skeleton == {} and io.out_name == ""
    shown = [full_hand("right", "fist", (90.0, 210.0, 5.0)), hand("left", y=150.0)]
    r.conn.fire("on_tracking_event", NS(hands=shown))
    io.poll(1 / 60)
    assert r.hands.on and io.status == "tracking" and set(io.skeleton) == {"left", "right"}
    _, _, hands, skel = r.tracker.snapshot()
    _, _, came, came_skel = r.hands.snapshot()
    assert came["left"] == hands["left"] and came_skel["left"] == skel["left"], "a palm with no digits"
    assert _floats(came_skel["right"]) == pytest.approx(_floats(skel["right"]))
    assert {k: pytest.approx(v) for k, v in hands["right"][0].items()} == came["right"][0]
    r.clock.t = leapwire.STALE_S + 0.01              # no frame for too long: no hands
    io.poll(1 / 60)
    assert io.skeleton == {}
    io.close()
    assert not r.tracker.wanted, "let go with the device"

    io = HandsIO(HandSettings.from_config(), {"out": "", "min_confidence": 0.5}, source=r.hands, clock=r.clock)
    r.hands._met = 0
    io.poll(1 / 60)
    r.conn.fire("on_tracking_event", NS(hands=[full_hand("right"), full_hand("left", conf=0.2)]))
    io.poll(1 / 60)
    assert set(io.skeleton) == {"right"}             # left is under the floor


def test_the_real_program_and_its_death(tmp_path):
    hub = sources.Hub()
    e = Engine(tmp_path, patch=None, hub=hub).start(hz=120)
    hands = RemoteHands(hub.link("leap:0"))
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (TESTS, TESTS.parent)))}
    p = subprocess.Popen([sys.executable, "-c", "from support import hardware; hardware.hands()", "--dir", str(e.dir),
                          "--supervised"], stdin=subprocess.PIPE, env=env)
    try:
        assert until(lambda: set(hands.snapshot()[2]) == {"left", "right"}, 20), hands.status
        seq, _, _, skel = hands.snapshot()
        assert hands.on and len(skel["right"]["digits"]) == 5
        assert until(lambda: hands.snapshot()[0] > seq + 5)
        os.kill(p.pid, signal.SIGKILL)
        assert until(lambda: hands.status == "no tracker", 10) and hands.snapshot()[2] == {}
    finally:
        p.kill()
        p.wait()
        e.close()


def test_a_tracker_is_listed_as_the_leap_while_its_source_is_there():
    hub = sources.Hub()
    hub.take([(b"a", Standing("leap:0", True, ()))], [], None)
    d = detected.Detector(usb=None, start=False)
    assert d.take(detected.hands_scan(hub)())
    assert [(e["role"], e["kind"]) for e in d.entries] == [("leap", "hands")]


@pytest.mark.parametrize("event, arg", [("on_error", ValueError("bad frame")),
                                        ("on_connection_lost_event", NS()),
                                        ("on_device_lost_event", NS())])
def test_a_bad_skeleton_or_sdk_error_never_costs_the_hands(leap, event, arg):
    src, conn = source(leap)
    h = full_hand("right")
    del h.index.metacarpal.prev_joint               # bindings missing a joint
    conn.fire("on_tracking_event", NS(hands=[h]))
    assert src.latest()[2]["right"][0]["y"] == 200.0   # the axes still get the frame
    assert src.skeletons()[2] == {}

    # a tracking frame after a bad status makes the source live and feeds the router
    clock = Clock()
    src, conn = source(leap, clock=clock)
    conn.fire("on_device_event", NS())
    conn.fire(event, arg)
    assert not src.on
    clock.t = 1.0
    conn.fire("on_tracking_event", NS(hands=[hand("right")]))
    assert src.status == "tracking" and src.on

    class Router:
        def __init__(self):
            self.labels, self.names, self.gates, self.rests, self.fed = {}, {}, {}, {}, {}

        def feed(self, scheme, values):
            self.fed[scheme] = values

    settings = HandSettings.from_config({})
    io = HandsIO(settings, {"out": ""}, source=src, out=NS(send=lambda m: None),
                 clock=clock)
    router = Router()
    io.poll(1 / 60, None, router)
    assert router.fed["hand"] is not None
