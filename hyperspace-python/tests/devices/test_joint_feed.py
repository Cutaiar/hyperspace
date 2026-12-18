"""The joint lanes: the first person a Kinect v2 finds, read joint by joint into
0–1 lanes a route can land on a knob (`people:first/r_wrist.x`). The body is a
stand-in with the published shape (`joint`, `joint_confidence`, `confidence`)."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace.bodyspec import J, NJ
from hyperspace.jointfeed import JointLanes
from hyperspace.kinect2 import Kinect2Device
from hyperspace.kinect2spec import Options


class Body:
    def __init__(self, confidence: float = 1.0, **at: tuple[float, float, float]):
        self.confidence = confidence
        self.state, self.seen, self.id = "tracking", 10, 1
        self.joints = np.full((NJ, 3), np.nan)
        self.joint_confidence = np.zeros(NJ)
        for name, p in at.items():
            self.joints[J[name]] = p
            self.joint_confidence[J[name]] = 1.0

    def joint(self, name):
        return self.joints[J[name]]


def lane(lanes: JointLanes, name: str) -> float:
    return lanes.values[lanes.index[f"first/{name}"]]


def test_a_joint_lands_its_place_on_0_to_1_about_the_middle():
    lanes = JointLanes(centre=(0.0, 1.0), reach=0.5)
    assert lanes.read(Body(r_wrist=(0.25, 1.0, 2.0)))
    assert lane(lanes, "r_wrist.x") == pytest.approx(0.75)
    assert lane(lanes, "r_wrist.y") == pytest.approx(0.5)
    assert np.isnan(lane(lanes, "head.x"))


def test_a_lane_is_clamped_past_the_reach():
    lanes = JointLanes()
    lanes.read(Body(head=(5.0, -5.0, 1.0)))
    assert (lane(lanes, "head.x"), lane(lanes, "head.y")) == (1.0, 0.0)


def test_a_false_person_under_the_minimum_is_not_read():
    lanes = JointLanes()
    assert not lanes.read(Body(confidence=0.04, head=(1.8, 0.5, -2.0)))
    assert not lanes.read(None)
    assert np.all(np.isnan(lanes.values))


def test_a_joint_not_seen_keeps_its_place():
    lanes = JointLanes()
    lanes.read(Body(l_wrist=(0.5, 0.0, 1.0)))
    lanes.read(Body())
    assert lane(lanes, "l_wrist.x") == pytest.approx(0.75)


def test_the_ports_are_a_lane_each_folded_by_joint():
    ports = JointLanes().ports("people")
    assert len(ports) == 2 * NJ
    assert ports[0].address == "people:first/pelvis.x" and ports[0].group == "pelvis"
    assert all(p.rest == 0.5 for p in ports)


class Tracker:
    def __init__(self, people=()):
        self.people = tuple(people)
        self.asked = 0

    def want(self):
        self.asked += 1

    def close(self):
        pass


class Sources:
    def __init__(self):
        self.names, self.labels, self.rests, self.feeds = {}, {}, {}, {}

    def feed(self, scheme, values):
        self.feeds[scheme] = values


def _kinect(role="kinect-one", **entry):
    d = Kinect2Device(role, {"kind": "kinect2", **entry})
    d._o = Options.of(entry)
    return d


def test_a_kinect_v2_publishes_lanes_only_with_lanes_on_and_asks_for_the_people_then():
    off = _kinect()
    off.people_tracker = Tracker()
    off.poll(1 / 30, 0.0)
    src = Sources()
    off.feed(src)
    assert src.feeds == {} and off.people_tracker.asked == 0
    assert [p.address for p in off.sources] == ["cloud:kinect-one"]

    on = _kinect(lanes=True, lanes_y=1.0, lanes_reach=0.5)
    on.people_tracker = Tracker([Body(r_wrist=(0.25, 1.0, 2.0))])
    on.poll(1 / 30, 0.0)
    src = Sources()
    on.feed(src)
    assert on.people_tracker.asked == 1
    assert src.names["people"]["first/r_wrist.x"] == 2 * J["r_wrist"]
    got = src.feeds["people"]
    assert got[src.names["people"]["first/r_wrist.x"]] == pytest.approx(0.75)
    assert any(p.address == "people:first/r_wrist.y" for p in on.sources)
    on.close()
    assert src.feeds == {} and src.names == {}


def test_a_second_kinect_v2_publishes_its_lanes_under_its_role():
    second = _kinect("kinect-one-2", lanes=True)
    second.qualify("kinect-one-2")
    assert second.feeds == ("people@kinect-one-2",)


def test_the_lane_settings_are_checked():
    assert Options.of({"lanes": True, "lanes_reach": 0.7}).lanes_reach == 0.7
    for bad in ({"lanes": "yes"}, {"lanes_reach": 0}, {"lanes_x": "a"}):
        with pytest.raises(ValueError):
            Options.of(bad)
