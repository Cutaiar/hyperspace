"""Every mover names the world object it moves by its node id: the grip holds
its target's object, and the poi, the totem, the sticks and the mouse write
their target's pose through its params (`world.pose_ids`)."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import app, gamepad, poi, totem
from hyperspace import grip as R
from hyperspace import world as W
from hyperspace.view import CloudState, ShapeState, ViewState


class _P:
    """A param: its base, set and nudged, within its stops."""

    def __init__(self, v: float = 0.0, lo: float = -100.0, hi: float = 100.0):
        self.base = self.value = v
        self.lo, self.hi = lo, hi
        self.modulated = False

    def set(self, v):
        self.base = self.value = min(self.hi, max(self.lo, float(v)))

    def nudge(self, d):
        was = self.base
        self.set(self.base + d)
        return self.base - was

    def scale(self, k):
        self.set(self.base * k)
        return k

    def get(self):
        return self.value


class _Reg(dict):
    def get(self, pid, default=None):
        return super().get(pid, default)


def _reg(*nodes: str) -> _Reg:
    reg = _Reg()
    for node in nodes:
        for pid in (W.pose_ids(node) or {}).values():
            reg[pid] = _P(1.0 if pid.endswith(".scale") else 0.0, lo=0.01 if
                          pid.endswith(".scale") else -100.0)
    return reg


def test_the_pose_params_of_a_node_are_read_off_its_kind():
    assert W.pose_ids("shape.2") == {"x": "shape.2.position.x", "y": "shape.2.position.y",
                                     "scale": "shape.2.scale", "yaw": "shape.2.yaw",
                                     "pitch": "shape.2.pitch"}
    assert W.pose_ids("cloud.1")["x"] == "cloud.1.pan.x"
    assert W.pose_ids("camera.1") is None and W.pose_ids("hands.1") is None


def test_the_poi_moves_its_target_and_nothing_else():
    reg = _reg("shape.1", "cloud.1")
    st = poi.PoiState(on=True, target="cloud.1")
    st.ball = [0.5, -1.0, poi.HANDLE]
    poi._write(st, reg)
    assert reg["cloud.1.pan.x"].base == pytest.approx(0.5)
    assert reg["cloud.1.pan.y"].base == pytest.approx(1.0)          # y down
    assert reg["shape.1.position.x"].base == 0.0 and reg["shape.1.position.y"].base == 0.0
    poi._release(st, reg)                                             # off: back where it was
    assert reg["cloud.1.pan.x"].base == 0.0 and reg["cloud.1.pan.y"].base == 0.0
    st.target = "camera.1"                                            # no pose params: nothing
    poi._write(st, reg)
    assert all(p.base in (0.0, 1.0) for p in reg.values())


def test_the_totems_tilt_moves_its_target():
    reg = _reg("shape.1", "cloud.2")
    st = totem.TotemState(target="cloud.2", pan=True)
    motion = NS(roll=0.0, pitch=0.0)
    totem._pan(st, motion, reg, 1.0)                                  # the reference
    motion.roll = 20.0
    for _ in range(60):
        totem._pan(st, motion, reg, 1 / 60)
    assert reg["cloud.2.pan.x"].base > 0.0 and reg["shape.1.position.x"].base == 0.0
    totem._give_back_pan(st, reg)
    assert reg["cloud.2.pan.x"].base == pytest.approx(0.0, abs=1e-12)


def test_the_sticks_turn_their_target_and_skip_what_it_has_not():
    reg = _reg("shape.1", "cloud.1")
    pad = NS(on=True, axis=lambda ax: 0.5, trigger=lambda ax: 0.5, lanes=lambda: None)
    router = NS(claimed=lambda scheme: (), felt=lambda *a: None)
    gamepad.steer(pad, router, reg, 0.1, target="cloud.1")           # a cloud has no spin
    assert reg["cloud.1.yaw"].base != 0.0 and reg["cloud.1.pitch"].base != 0.0
    assert reg["cloud.1.scale"].base != 1.0
    assert reg["shape.1.yaw"].base == 0.0 and reg["shape.1.scale"].base == 1.0


def test_the_mouse_binds_its_targets_pose_params():
    reg = _reg("shape.1", "cloud.3")
    view = ViewState(nodes={"shape.1": ShapeState(), "cloud.3": CloudState()})
    m = app.Mouse(None, reg, view, target="cloud.3")
    assert (m.yaw, m.pitch, m.zoom, m.pan_x, m.pan_y) == tuple(
        reg[f"cloud.3.{k}"] for k in ("yaw", "pitch", "scale", "pan.x", "pan.y"))
    none = app.Mouse(None, reg, view, target="camera.1")
    assert none.yaw is None and none.zoom is None


def test_the_grip_holds_its_target_and_a_new_target_sends_the_old_one_home():
    w = W.World.default()
    w.sync({"shape.1": W.Pose(), "cloud.1": W.Pose(scale=0.3)})
    st = R.GripState(on=True, target="shape.1")
    R.apply(w, st, lambda a: False)
    assert "shape.1" in w.joints and "cloud.1" not in w.joints
    w["shape.1"].offset = W.Pose((0.4, 0.0, 0.0))                    # thrown away from home
    st.target = "cloud.1"
    R.apply(w, st, lambda a: False)
    assert "cloud.1" in w.joints and w.joints["shape.1"].homing
    for _ in range(240):
        R.apply(w, st, lambda a: False)
        w.frame(1 / 60, {})
    assert w["shape.1"].offset.is_identity() and "shape.1" not in w.joints
    st.target = "shape.9"                                             # not in the world: holds nothing
    R.apply(w, st, lambda a: False)
    assert "shape.9" not in w.joints
    assert R.lanes(w, st) is None


def test_a_world_offset_on_a_cloud_moves_where_it_draws(monkeypatch):
    import hyperspace.graph as G
    from hyperspace.geometry import eye_matrix

    st = CloudState()
    st.pan = [0.5, 0.0]
    w = W.World.default()
    w.sync({"cloud.1": st.pose})
    copies = np.array([[0.0, 0.0, 1.0, 1.0]], dtype=np.float32)
    r = NS(world=w, _copies_of=lambda *a, **k: copies)
    frame = NS(state=lambda name, d: st, size=(100, 100), w=100, h=100, dpr=1.0, r=r)
    node = G.PointCloud("cloud.1", "")
    monkeypatch.setattr(G, "seen_by", lambda frame, n: NS(pose=None, fov=60.0))
    box = np.array([[-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]])
    vp0, _, inst = node.placement(frame, box, G.ONE_COPY)
    assert np.allclose(vp0, eye_matrix(100, 100, None, 60.0))
    assert inst[0][0] == pytest.approx(0.5)
    w["cloud.1"].offset = W.Pose((0.0, 1.0, 0.0))
    vp1, _, _ = node.placement(frame, box, G.ONE_COPY)
    centre = np.array([0.5, 0.0, 0.0, 1.0])
    moved = np.array([0.5, 0.3, 0.0, 1.0])                           # 1 unit × its 0.3 scale up
    assert np.allclose(vp1 @ centre, vp0 @ moved)
