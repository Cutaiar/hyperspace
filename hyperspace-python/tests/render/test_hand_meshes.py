"""Rigged hand models read from .glb and skinned to the tracked joints."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from fake_hands import hand

from hyperspace import ghost as G
from hyperspace import handmesh as HM
from hyperspace.hands import skeleton

FIXTURES = Path(__file__).parent.parent / "fixtures"


def _pose(side="right", grip="open", mirror=False, **kw):
    return G.pose(side, skeleton(hand(side, grip, **kw)), G.basis("desktop", mirror))


def test_a_mirrored_model_is_the_other_hand():
    m = HM.models("webxr")["right"]
    w = m.mirrored()
    assert w.side == "left"
    assert np.allclose(w.positions[:, 0], -m.positions[:, 0])
    assert np.array_equal(w.indices.reshape(-1, 3), m.indices.reshape(-1, 3)[:, ::-1])
    assert np.allclose(HM.bone_matrices(w, HM.rest_joints(w)), np.eye(4), atol=1e-9)


def test_a_palm_only_pose_has_no_model():
    p = G.pose("right", {"palm": (0, 200, 0), "normal": (0, -1, 0), "direction": (0, 0, -1),
                         "width": 85.0, "digits": []}, G.basis("desktop"))
    assert G.mesh_model(p, "webxr") is None
    spheres, _, _ = G.mesh_parts(p)
    assert spheres and np.allclose(spheres[0][0], p.palm)


@pytest.mark.parametrize("name", sorted(HM.MODELS))
def test_every_shipped_model_loads_on_both_sides(name):
    ms = HM.models(name)
    assert ms is not None and set(ms) == {"left", "right"}
    for side, m in ms.items():
        assert m.side == side
        assert len(m.names) <= HM.MAX_BONES
        assert m.joints.max() < len(m.names) and m.joints.min() >= 0
        assert np.allclose(m.weights.sum(axis=1), 1.0)
        assert m.indices.max() < len(m.positions)
        # a hand, in mm: a palm to a fingertip is 12-30 cm, model to model
        span = np.ptp(m.positions, axis=0).max()
        assert 120.0 < span < 300.0, span
        # every finger joint the tracker has is in the rig
        slots = {s for s in m.slots.values() if s != HM.PALM}
        assert {(d, k) for d in range(1, 5) for k in range(5)} <= slots
        assert {(0, 2), (0, 3), (0, 4)} <= slots


@pytest.mark.parametrize("name", sorted(HM.MODELS))
@pytest.mark.parametrize("side", ["left", "right"])
def test_every_tracked_joint_lands_where_it_is_tracked(name, side):
    """On a real hand's joints, knuckle to tip, each digit's joints land
    on the tracker's own — not merely near them; and the rest pose skins
    to itself.

    Each finger's metacarpal is driven from the tracker: a finger hung off
    a rigid palm carries its knuckle's offset to the tip (13 mm on the
    pinky, a finger's width). The reference hand, not `fake_hands`, because the synthetic
    metacarpals are all ~78 mm where a real hand's taper 68 → 54, which
    stretches a model's pinky metacarpal past the skinning's own clamp.
    """
    J = np.array(json.loads((FIXTURES / "leap_reference_hand.json")
                            .read_text())["joints"])
    if side == "right":                     # the reference hand is a left one
        J = J * np.array([-1.0, 1.0, 1.0])
    m = HM.models(name)[side]
    R, mats = HM.rest_joints(m), HM.bone_matrices(m, J)
    at = {m.slots[nm]: mats[i] for i, nm in enumerate(m.names) if m.slots[nm] != HM.PALM}
    for d in range(5):
        for k in range(1, 5):               # the thumb's (0, 0) stays on the palm
            if (d, k) not in at:
                continue
            got = at[(d, k)][:3, :3] @ R[d, k] + at[(d, k)][:3, 3]
            assert np.linalg.norm(got - J[d, k]) < 1e-6, (name, side, d, k)
    # the rest pose skins to itself
    assert np.allclose(HM.bone_matrices(m, R), np.eye(4), atol=1e-9)


def test_junk_is_not_a_glb():
    with pytest.raises(ValueError):
        HM.read_glb(b"not a model at all, not even close")


@pytest.mark.parametrize("name", sorted(HM.MODELS))
@pytest.mark.parametrize("grip,kw", [("open", {}), ("fist", {}), ("open", {"spread": 2.2}),
                                     ("open", {"close": 0.5}), ("open", {"roll": 75.0})])
def test_no_digit_drifts_a_finger_width_off(name, grip, kw):
    """Whatever the grip, no joint sits a finger's width (10 mm) from the
    tracked one. The synthetic hand's metacarpals are long enough to work
    the skinning's stretch clamp, so this is a bound, not the equality
    above."""
    p = _pose("right", grip, **kw)
    m = G.mesh_model(p, name)
    R, mats = HM.rest_joints(m), HM.bone_matrices(m, p.joints)
    at = {m.slots[nm]: mats[i] for i, nm in enumerate(m.names) if m.slots[nm] != HM.PALM}
    for d in range(5):
        for k in range(1, 5):
            if (d, k) not in at:
                continue
            got = at[(d, k)][:3, :3] @ R[d, k] + at[(d, k)][:3, 3]
            assert np.linalg.norm(got - p.joints[d, k]) < 10.0, (name, d, k)


@pytest.mark.parametrize("name", sorted(HM.MODELS))
def test_spread_fingers_leave_the_palm_alone(name):
    """Spread fingers fan the tracker's metacarpals; the drawn palm keeps
    its shape and its size."""
    def palm_of(p):
        m = G.mesh_model(p, name)
        return HM.bone_matrices(m, p.joints)[next(i for i, nm in enumerate(m.names)
                                                  if m.slots[nm] == HM.PALM)]
    a, b = _pose("right", spread=1.0), _pose("right", spread=2.2)
    sa = np.linalg.svd(palm_of(a)[:3, :3], compute_uv=False)
    sb = np.linalg.svd(palm_of(b)[:3, :3], compute_uv=False)
    assert np.allclose(sa, sb, rtol=1e-6)
    assert np.allclose(sa, sa[0])                       # a uniform scale: no stretch


def test_the_hand_drawn_is_the_poses_own_handedness():
    """A mirrored stage turns a right hand into a left one: the model
    follows the joints, not the tracker's label."""
    for side in ("left", "right"):
        assert HM.chirality(_pose(side).joints, _pose(side).normal) == side
        mp = _pose(side, mirror=True)
        assert HM.chirality(mp.joints, mp.normal) != side


@pytest.mark.slow
def test_the_mesh_styles_draw(ctx):
    """Each mesh style puts pixels where the hands are, and a different
    picture from the capsules'."""
    from types import SimpleNamespace as NS

    from hyperspace.render import Renderer

    skel = {"left": skeleton(hand("left", "open", (-90.0, 210.0, 0.0))),
            "right": skeleton(hand("right", "fist", (90.0, 200.0, 10.0)))}
    seen = []
    for style in ("HANDS", "MESH", "LEAP HAND", "LOW POLY"):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.alpha, gh.state.style = True, 1.0, G.STYLES.index(style)
        gh.source = NS(skeleton=skel, cfg={"mode": "desktop"})
        for k in range(3):
            assert gh.layer((320, 200), 1.0 + k / 30)
        px = np.frombuffer(gh.tex.read(), dtype=np.uint8).reshape(200, 320, 4)
        assert (px[..., 3] > 0).sum() > 500, style
        seen.append(px.tobytes())
    assert len(set(seen)) == 4
