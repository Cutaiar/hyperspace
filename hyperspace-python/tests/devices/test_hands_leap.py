"""The Leap source against a fake ``leap``: connecting, frames, skeletons,
staleness, failures.

`LeapSource` imports the SDK bindings inside its constructor, so a fake
module in `sys.modules["leap"]` is the whole surface it uses. The connect
attempt runs on a thread; `source.connecting.join()` waits for it.
"""

from __future__ import annotations

import math
import sys
import threading
from types import SimpleNamespace as NS

import pytest
from fake_hands import hand as full_hand
from support.hands_leap import Clock, FakeLeap, source

from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands import core as hc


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
    clock.t = 1.0 + hc.STALE_S + 0.01                # no frame for too long: no hands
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
            assert len(digit) == len(hc.BONES) == 4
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
    clock.t = 1.0 + hc.STALE_S + 0.01                # no frame for too long: no skeleton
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


def test_handsio_builds_the_real_source_and_keeps_present_skeletons_only(leap):
    io = HandsIO(HandSettings.from_config(), {"out": "", "mode": "hmd"}, clock=Clock())
    assert isinstance(io.source, hc.LeapSource)
    io.source.connecting.join(5.0)
    conn = leap.connections[-1]
    assert conn.mode == "HMD" and io.out is None and io.out_name == ""
    io.poll(1 / 60)                                  # a frame with nothing seen is fine
    io.close()
    assert conn.disconnected

    clock = Clock()
    io = HandsIO(HandSettings.from_config(), {"out": "", "min_confidence": 0.5}, clock=clock)
    io.source.connecting.join(5.0)
    conn = leap.connections[-1]
    conn.fire("on_tracking_event",
              NS(hands=[full_hand("right"), full_hand("left", conf=0.2)]))
    io.poll(1 / 60)
    assert set(io.skeleton) == {"right"}             # left is under the floor
    assert io.skeleton["right"] is io.source.skeletons()[2]["right"]
    clock.t = hc.STALE_S + 0.01
    io.poll(1 / 60)
    assert io.skeleton == {}
    io.close()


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
