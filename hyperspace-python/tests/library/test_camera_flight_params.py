"""A camera node's flight params, `camera.<n>.fly` and `camera.<n>.fly.*`: their
ranges, defaults and what a save keeps, read off the id as every camera param
is, and a patch saved without them opening exactly as it did."""

import numpy as np
import pytest
from support.analyzer import engine
from support.loadable import boot

from hyperspace import loadable, params, view
from hyperspace.control import Control
from hyperspace.paramspec import Kind
from hyperspace.view import CameraState, ViewState, orbit_pose

FLY = ("fly", "fly.roll", "fly.pitch", "fly.yaw", "fly.throttle", "fly.brake",
       "fly.level", "fly.recall", "fly.endless", "fly.portals", "fly.portal_size",
       "fly.portal_reach")
# key: (kind, lo, hi, default, saved)
WANT = {
    "fly": (Kind.TOGGLE, None, None, False, True),
    "fly.roll": (Kind.CONTINUOUS, -1.0, 1.0, 0.0, False),
    "fly.pitch": (Kind.CONTINUOUS, -1.0, 1.0, 0.0, False),
    "fly.yaw": (Kind.CONTINUOUS, -1.0, 1.0, 0.0, False),
    "fly.throttle": (Kind.CONTINUOUS, 0.0, 1.0, 0.5, True),
    "fly.brake": (Kind.CONTINUOUS, 0.0, 1.0, 0.0, False),
    "fly.level": (Kind.TOGGLE, None, None, True, True),
    "fly.recall": (Kind.TOGGLE, None, None, False, False),
    "fly.endless": (Kind.TOGGLE, None, None, False, True),
    "fly.portals": (Kind.CONTINUOUS, 0, 3, 2, True),
    "fly.portal_size": (Kind.CONTINUOUS, 128.0, 1024.0, 384.0, True),
    "fly.portal_reach": (Kind.CONTINUOUS, 0.1, 1.0, 0.5, True),
}
# what a lane may not ride: a portal count or size that moves rebuilds pictures
STILL = {"fly.portals", "fly.portal_size"}


@pytest.fixture()
def reg():
    audio, _ = engine()
    r = params.build_registry(ViewState(), Control(audio), audio)
    params.declare_nodes(r, "camera", ["camera.1", "camera.2"])
    return r


def test_each_camera_has_the_flight_params_with_their_ranges_defaults_and_saves(reg):
    assert set(FLY) <= set(params.CAMERA_KEYS)
    for n in (1, 2):
        for key, (kind, lo, hi, default, saved) in WANT.items():
            p = reg[f"camera.{n}.{key}"]
            assert p.kind is kind and p.group == "camera", p.id
            assert p.modulatable is (key not in STILL), p.id
            assert p.base == default and p.persist is saved, p.id
            if lo is not None:
                assert (p.lo, p.hi) == (lo, hi), p.id
    snap = reg.snapshot(group="camera")
    assert {k for k in FLY if f"camera.1.{k}" in snap} == {k for k in FLY if WANT[k][4]}
    assert reg["camera.1.fly.portals"].integer and reg["camera.1.fly.portal_size"].log


@pytest.mark.parametrize("key", FLY)
def test_a_flight_param_is_its_cameras_by_its_id(key):
    pid = f"camera.3.{key}"
    assert view.node_owner(pid) == "camera.3"
    assert params.node_of_param(pid) == "camera.3" and params.is_node_param(pid)
    assert not view.before_id_rule(pid)


def test_the_params_write_the_cameras_controls_and_its_mode(reg):
    cam = params.node_store(reg)["camera.1"]
    assert isinstance(cam, CameraState)
    for key, v in (("roll", 0.5), ("pitch", -0.25), ("yaw", 1.0), ("throttle", 0.8),
                   ("brake", 0.3)):
        reg[f"camera.1.fly.{key}"].set(v)
        assert getattr(cam.controls, key) == pytest.approx(v)
    reg["camera.1.fly.level"].set(False)
    reg["camera.1.fly.recall"].set(True)
    assert (cam.controls.level, cam.controls.recall) == (False, True)
    for key, attr, v in (("portals", "portal_limit", 3), ("portal_size", "portal_size", 512.0),
                         ("portal_reach", "portal_reach", 0.3)):
        reg[f"camera.1.fly.{key}"].set(v)
        assert getattr(cam, attr) == pytest.approx(v)
    assert isinstance(cam.portal_limit, int)
    reg["camera.1.fly.endless"].set(True)
    assert cam.endless
    was = cam.pose
    reg["camera.1.fly"].set(True)
    assert cam.fly and cam.flight is not None and np.allclose(cam.pose.position, was.position)
    reg["camera.1.yaw"].set(1.0)                          # the orbit moves; the camera doesn't
    assert np.allclose(cam.pose.position, was.position)
    reg["camera.1.fly"].set(False)
    assert cam.flight is None
    assert np.allclose(cam.pose.position, orbit_pose(cam.orbit.distance, 1.0).position)


def _old(doc: dict) -> dict:
    """`doc` as a build before the flight params saved it: no `camera.<n>.fly*`."""
    values = {k: v for k, v in doc["values"].items() if ".fly" not in k}
    return dict(doc, values=values)


def test_a_patch_saved_without_flight_opens_as_it_did_and_a_flying_one_round_trips(tmp_path):
    rig = boot(tmp_path)
    lp, reg = rig.loaded_patch, rig.reg
    lp.new()
    reg["camera.1.yaw"].set(0.7)
    reg["camera.1.distance"].set(6.0)
    reg["camera.1.fly"].set(True)
    reg["camera.1.fly.throttle"].set(0.9)
    reg["camera.1.fly.level"].set(False)
    reg["camera.1.fly.roll"].set(0.6)
    reg["camera.1.fly.recall"].set(True)
    reg["camera.1.fly.endless"].set(True)
    reg["camera.1.fly.portals"].set(1)
    reg["camera.1.fly.portal_size"].set(256.0)
    doc = lp.document(loadable.UNTITLED_PATCH)
    saved = {k: v for k, v in doc["values"].items() if k.startswith("camera.1.fly")}
    assert saved == {"camera.1.fly": True, "camera.1.fly.throttle": pytest.approx(0.9),
                     "camera.1.fly.level": False, "camera.1.fly.endless": True,
                     "camera.1.fly.portals": 1, "camera.1.fly.portal_size": pytest.approx(256.0),
                     "camera.1.fly.portal_reach": pytest.approx(0.5)}
    old = _old(doc)
    assert not [k for k in old["values"] if ".fly" in k]

    # the old file: the orbit it saved, no flight, every flight control at its default
    unknown = lp.load_doc(old)
    assert unknown == [] and not [n for n in rig.lib.warning.split(";") if "fly" in n]
    cam = rig.view.nodes["camera.1"]
    assert not cam.fly and cam.flight is None
    assert np.allclose(cam.pose.position, orbit_pose(6.0, 0.7).position)
    assert np.allclose(cam.pose.ql, orbit_pose(6.0, 0.7).ql)
    kept = [k for k in FLY if WANT[k][4]]
    assert {k: reg[f"camera.1.{k}"].base for k in kept} == {k: WANT[k][3] for k in kept}

    # this build's file: flying again, its lever and wings where they were saved
    lp.load_doc(doc)
    cam = rig.view.nodes["camera.1"]
    assert cam.fly and cam.flight is not None
    assert cam.controls.throttle == pytest.approx(0.9) and cam.controls.level is False
    assert np.allclose(cam.pose.position, orbit_pose(6.0, 0.7).position)
    assert cam.endless and cam.portal_limit == 1 and cam.portal_size == pytest.approx(256.0)

    # a flying file from before the endless cell: flying, bounded, its portals at their defaults
    endless = ("fly.endless", "fly.portals", "fly.portal_size", "fly.portal_reach")
    walled = dict(doc, values={k: v for k, v in doc["values"].items()
                               if not k.endswith(endless)})
    assert lp.load_doc(walled) == []
    cam = rig.view.nodes["camera.1"]
    assert cam.fly and cam.flight is not None and not cam.endless and cam.portals == ()
    assert (cam.portal_limit, cam.portal_size, cam.portal_reach) == (2, 384.0, 0.5)
