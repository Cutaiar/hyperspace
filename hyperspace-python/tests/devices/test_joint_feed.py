"""The joints device: a depth sensor's body read joint by joint into 0–1 lanes
a route can land on a knob (`skel:r_wrist.x`). The body is a stand-in with the
published shape (`joint`, `joint_confidence`), handed over the registry's `body`."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import devices
from hyperspace.bodyspec import J, NJ
from hyperspace.jointfeed import JointsDevice, Layout


class Body:
    def __init__(self, confidence: float = 1.0, **at: tuple[float, float, float]):
        self.confidence = confidence
        self.joints = np.full((NJ, 3), np.nan)
        self.joint_confidence = np.zeros(NJ)
        for name, p in at.items():
            self.joints[J[name]] = p
            self.joint_confidence[J[name]] = 1.0

    def joint(self, name):
        return self.joints[J[name]]


class Registry:
    def __init__(self):
        self.body_now = None
        self.asked = []

    def body(self, role, source="fit"):
        self.asked.append((role, source))
        return self.body_now


class Router:
    def __init__(self):
        self.names, self.labels, self.rests, self.feeds = {}, {}, {}, {}
        self.fed = {}

    def feed(self, scheme, values):
        self.fed[scheme] = values


def _device(**entry):
    reg = Registry()
    d = JointsDevice("skel", {"kind": "joints", "device": "room2", **entry},
                     devices.Context(devices=reg))
    d.open()
    return d, reg


def _frame(d, t=0.0):
    d.poll(1 / 60, t)
    r = Router()
    d.feed(r)
    return r


def test_a_joint_lands_its_place_on_0_to_1_about_the_centre():
    d, reg = _device(joints=["r_wrist"], centre=[0.0, 1.0], reach=0.5)
    reg.body_now = Body(r_wrist=(0.25, 1.0, 2.0))
    r = _frame(d)
    assert r.names["skel"] == {"room2/first/r_wrist.x": 0, "room2/first/r_wrist.y": 1}
    assert r.rests["skel"] == [0.5, 0.5]
    np.testing.assert_allclose(r.fed["skel"], [0.75, 0.5])
    assert reg.asked == [("room2", "people")]


def test_a_lane_is_clamped_past_the_reach():
    d, reg = _device(joints=["head"], reach=1.0)
    reg.body_now = Body(head=(5.0, -5.0, 1.0))
    np.testing.assert_allclose(_frame(d).fed["skel"], [1.0, 0.0])


def test_no_body_yet_feeds_nothing_and_the_device_is_lost():
    d, reg = _device()
    assert _frame(d).fed["skel"] is None
    assert d.status == "lost"


def test_a_joint_not_seen_holds_its_place_unless_the_entry_says_not():
    held, reg = _device(joints=["l_wrist"])
    reg.body_now = Body(l_wrist=(0.5, 0.0, 1.0))
    _frame(held)
    reg.body_now = Body()
    got = _frame(held, 0.1).fed["skel"]
    np.testing.assert_allclose(got, [0.75, 0.5])
    loose, reg = _device(joints=["l_wrist"], hold=False)
    reg.body_now = Body(l_wrist=(0.5, 0.0, 1.0))
    _frame(loose)
    reg.body_now = Body()
    assert _frame(loose, 0.1).fed["skel"] is None


def test_it_is_connected_while_a_body_is_read_and_lost_after_the_timeout():
    d, reg = _device(timeout=1.0)
    reg.body_now = Body(l_wrist=(0, 0, 1))
    _frame(d, 5.0)
    assert d.status == "connected"
    reg.body_now = None
    d.poll(1 / 60, 7.0)
    assert d.status == "lost"


def test_the_sources_are_a_port_a_lane():
    d, _ = _device(joints=["l_wrist", "r_wrist"])
    assert [p.address for p in d.sources] == [
        "skel:room2/first/l_wrist.x", "skel:room2/first/l_wrist.y",
        "skel:room2/first/r_wrist.x", "skel:room2/first/r_wrist.y"]
    assert {p.group for p in d.sources} == {"l_wrist", "r_wrist"}
    fit, _ = _device(joints=["head"], source="fit")
    assert fit.sources[0].address == "skel:room2/fit/head.x"


@pytest.mark.parametrize("entry", [
    {"joints": ["elbow"]}, {"joints": []}, {"joints": ["head", "head"]}, {"reach": 0},
    {"centre": [0]}, {"source": "magic"}, {"device": ""}])
def test_a_bad_entry_is_refused_in_words(entry):
    d = JointsDevice("skel", {"kind": "joints", "device": "room2", **entry},
                     devices.Context(devices=Registry()))
    with pytest.raises(ValueError):
        d.open()


def test_the_role_is_the_scheme_and_the_kind_is_known():
    assert devices.kind_class("joints") is JointsDevice
    assert JointsDevice.publishes("skel") == (("skel",), ("skel",), ())
    with pytest.raises(ValueError):
        JointsDevice("lfo", {"device": "x"}, devices.Context(devices=Registry())).open()
    assert Layout({}).joints == ("l_wrist", "r_wrist")


def test_a_false_person_under_the_minimum_is_not_read():
    d, reg = _device(joints=["head"])
    reg.body_now = Body(confidence=0.04, head=(1.8, 0.5, -2.0))
    assert _frame(d).fed["skel"] is None
    assert d.status == "lost"
    reg.body_now = Body(confidence=0.4, head=(0.0, 0.0, -1.0))
    np.testing.assert_allclose(_frame(d, 0.1).fed["skel"], [0.5, 0.5])
