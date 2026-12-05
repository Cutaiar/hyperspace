"""The ghost hands: drawn in the shape's camera, in every style, with the
guide in a layer of its own.

The hands' calibration is fitted to the environment's reference eye, so hands drawn in
the scene scale with the shape and a hands layer keeps its size; every style
draws from the same tracked poses under any material; the guide and tethers
stay plain and unbent; with ghost off or no hand visible nothing is drawn.
Offscreen renders from synthetic hands; no window, screen or tracker.
"""

from __future__ import annotations

import inspect
import math
from itertools import pairwise
from types import SimpleNamespace as NS

import numpy as np
import pytest
from fake_hands import hand
from support.ghost import H, W, both, hand_mask, tracker
from support.hands_node import BEHIND, _rig
from support.outputs import rig, run, views, wviews
from support.params import make
from wiredframe import Thru

from hyperspace import geometry as geo
from hyperspace import ghost
from hyperspace import ghost as G
from hyperspace import outputs as O
from hyperspace.fx import FxState
from hyperspace.ghost import GhostState
from hyperspace.ghost import register as declare_ghost
from hyperspace.graph import HandsAt, Wiring
from hyperspace.hands import HandSettings, HandsIO, skeleton
from hyperspace.hands import core as hc
from hyperspace.params import SHARED_META_GROUPS, Registry, declare_nodes, part_of
from hyperspace.render import Renderer
from hyperspace.view import CameraState
from render._17 import (
    BOX,
    EIGHT,
    boxed_io,
    frame,
    guided_poses,
    guided_src,
    io_index,
    ndc,
    palm_only,
    readout_alpha,
    routed_rig,
    shot,
    span,
    today,
    values,
)

# ---------------------------------------------------------------- no GL


def test_the_params_are_the_looks_but_the_mirror_off_by_default_and_learnable(tmp_path):
    reg = make(tmp_path)[0]
    # a hands node's look is the loadable patch's; the mirror the tracker's, the room's
    assert "ghost" not in SHARED_META_GROUPS
    declare_nodes(reg, "hands", ["hands.1"])
    reg.node_state["hands.1"].__dict__.update(vars(GhostState()))   # (the neutral draw)
    for pid in ("hands.1.on", "hands.1.alpha", "hands.mirror", "hands.1.guide", "hands.1.tethers",
                "hands.1.style"):
        p = reg[pid]
        want = "shared_meta" if pid == "hands.mirror" else "patch"
        assert p.persist and part_of(p) == want, pid
        # only the switch and the opacity may follow a
        # hand or an LFO; the rest are settings (still learnable on the desk)
        assert p.modulatable is (pid in ("hands.1.on", "hands.1.alpha")), pid
    assert reg["hands.1.on"].value is False and 0.0 < reg["hands.1.alpha"].value <= 1.0
    assert G.GUIDES[reg["hands.1.guide"].value] == "OFF" and reg["hands.1.tethers"].value is False
    assert reg["hands.1.style"].names == G.STYLES and G.STYLES[reg["hands.1.style"].value] == "HANDS"


def test_a_node_on_a_bare_registry_declares_the_one_mirror_and_follows_it():
    reg = Registry()
    extra, main = GhostState(), GhostState()
    declare_ghost(reg, "hands.2", extra)
    assert "hands.mirror" in reg and "hands.2.mirror" not in reg
    assert reg["hands.mirror"].group == "hands"          # the tracker's
    declare_ghost(reg, "hands.1", main)
    reg["hands.mirror"].set(True)
    assert extra.mirror is True and main.mirror is True


def test_the_show_look_is_bones_in_plain_on_at_50_and_the_bare_state_stays_neutral():
    """The app starts every hands node as the show's
    ghost hands — on, BONES, PLAIN, 50% — while `GhostState()` stays the neutral draw."""
    st = G.show_look()
    assert st.on and st.alpha == 0.5
    assert G.STYLES[st.style] == "BONES" and G.MATERIALS[st.material] == "PLAIN"
    held = G.GhostState(mirror=True, guide=1)
    assert G.show_look(held) is held and held.mirror and held.guide == 1 and held.on
    bare = G.GhostState()
    assert not bare.on and bare.style == 0 and bare.material == 0


def test_the_box_is_the_calibrated_ranges_else_the_defaults():
    assert G.box_of(None) == ((-220.0, 220.0), (100.0, 350.0), (-100.0, 100.0))
    io = HandsIO(HandSettings.from_config({"dofs": ["x", "y", "roll"]}), {}, source=NS(
        latest=lambda: (0, 0.0, {})), out=NS(send=print))
    st = {a.name: s for a, s in zip(io.axes, io.state)}
    st["left.x"].lo, st["left.x"].hi = -180.0, 10.0
    st["right.x"].lo, st["right.x"].hi = -5.0, 160.0
    st["right.y"].lo, st["right.y"].hi = 120.0, 300.0
    (x, y, z) = G.box_of(io)
    assert x == (-180.0, 160.0)
    assert y == (min(120.0, st["left.y"].lo), max(300.0, st["left.y"].hi))
    assert z == (-100.0, 100.0)                      # no z axis in this setup: the default
    # only right.x in the setup: the left hand's side of the box is its
    # default range, not dropped
    io = HandsIO(HandSettings.from_config({"dofs": ["x"]}), {}, source=NS(
        latest=lambda: (0, 0.0, {})), out=NS(send=print))
    io.settings.axes[:] = [a for a in io.axes if a.side == "right"]
    io.state[:] = io.state[1:]
    io.state[0].lo, io.state[0].hi = 10.0, 150.0
    x = G.box_of(io)[0]
    assert x[0] <= -200.0 and x[1] == 150.0


@pytest.mark.parametrize("mode", sorted(G.MODES))
@pytest.mark.parametrize("aspect", [16 / 9, 4 / 3, 0.6])
@pytest.mark.parametrize("boxed", [False, True], ids=["explicit", "set on the tracker"])
def test_the_ghost_camera_frames_the_padded_box(mode, aspect, boxed):
    m = G.basis(mode)
    if boxed:
        # with a box, `box_of` is the box — and the axis ranges for a coordinate it leaves open
        spec = {"x": (-262.0, 262.0), "y": (71.5, 402.0), "z": (-148.0, 131.0)}
        io = boxed_io(None)
        before = G.box_of(io)
        assert before == ((-220.0, 220.0), (100.0, 350.0), (-100.0, 100.0))   # no box: today's
        io.box = spec
        assert G.box_of(io) == ((-262.0, 262.0), (71.5, 402.0), (-148.0, 131.0))
        io.box = {**spec, "y": None}                  # open: that coordinate's axis ranges
        st = {a.name: s for a, s in zip(io.axes, io.state)}
        st["right.y"].lo, st["right.y"].hi = 120.0, 300.0
        assert G.box_of(io) == ((-262.0, 262.0), (100.0, 350.0), (-148.0, 131.0))
        io.box = {"x": None, "y": None, "z": None}
        assert G.box_of(io) == G.box_of(boxed_io(None, dofs=("x", "y", "z"))) == before
        # a source with a box and no axes (and one from before a hot reload, with neither)
        assert G.box_of(NS(box={**spec, "z": None})) == ((-262.0, 262.0), (71.5, 402.0),
                                                         (-100.0, 100.0))
        assert G.box_of(NS()) == before
        io.box = spec
        box = G.box_of(io)
    else:
        box = ((-150.0, 140.0), (110.0, 330.0), (-90.0, 80.0))
    vp, _ = G.camera(box, m, aspect)
    st = np.array([(x, y, z) for x in box[0] for y in box[1] for z in box[2]]) @ m.T
    lo, hi = st.min(0) - G.PAD, st.max(0) + G.PAD
    corners = np.array([(x, y, z, 1.0) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                        for z in (lo[2], hi[2])])
    clip = corners @ vp.T
    cn = clip[:, :3] / clip[:, 3:]
    assert (clip[:, 3] > 0).all() and (np.abs(cn) <= 1.0 + 1e-6).all()
    # and it fills: some corner touches the frame's edge
    assert np.abs(cn[:, :2]).max() > 0.99


@pytest.mark.parametrize("camera", ["ghost", "shared"])
def test_desktop_keeps_left_on_the_left_and_mirror_flips_it(camera):
    def vp_of(m):
        if camera == "ghost":                         # one camera, mirrored or not
            return G.camera(G.box_of(None), G.basis("desktop"), 1.5)[0]
        return G.shared_camera(BOX, m, 1.5)[0]

    def screen(p, mirror):
        m = G.basis("desktop", mirror)
        c = np.append(m @ np.asarray(p), 1.0) @ vp_of(m).T
        return c[0] / c[3], c[1] / c[3]

    left, right = (-100.0, 200.0, 0.0), (100.0, 200.0, 0.0)
    assert screen(left, False)[0] < 0 < screen(right, False)[0]
    assert screen(left, True)[0] > 0
    plain, mirror = screen((150.0, 220.0, 0.0), False), screen((150.0, 220.0, 0.0), True)
    assert plain[0] == pytest.approx(-mirror[0]) and plain[1] == pytest.approx(mirror[1])
    assert (G.basis("sideways") == G.basis("desktop")).all()


def test_the_hands_calibration_is_the_meta_reference_eye():
    """No GL: the box is fitted into the world against the environment's
    reference eye whatever the loadable patch's; through a zoomed eye the hands'
    picture scales about the centre as the shape's does (the scene's
    camera), and the reference eye's picture — a layer's — does not move."""
    m, box = ghost.basis("desktop"), ghost.box_of(None)
    # no argument takes an eye: nobody can pass the loadable patch's back in
    assert list(inspect.signature(ghost.calibration).parameters) == ["box", "m", "units"]
    ref = ghost.calibration(box, m)
    zoom = CameraState(fov=30.0)
    cal_zoomed = ghost.through_eye(ref, 1.6, zoom)
    assert np.allclose(cal_zoomed[0], ghost.shared_camera(box, m, 1.6, camera=zoom)[0])
    lo, hi = ghost.stage_box(box, m)
    pts = np.array([lo, hi, (lo + hi) / 2 + [30.0, 20.0, 0.0]])

    def ndc2(vp, q):
        c = np.c_[q, np.ones(len(q))] @ vp.T
        return c[:, :2] / c[:, 3:4]

    base, _ = ghost.shared_camera(box, m, 1.6)
    zoomed, _ = ghost.shared_camera(box, m, 1.6, camera=zoom)
    ratio = math.tan(math.radians(geo.EYE_FOV) / 2) / math.tan(math.radians(30.0) / 2)
    assert ndc2(zoomed, pts) == pytest.approx(ndc2(base, pts) * ratio)
    # the shape's points through the same two eyes scale by the same ratio
    world = np.array([[1.0, 0.0, 0.0, 1.0], [0.0, -0.7, 0.0, 1.0]])
    a = world @ geo.eye_matrix(1.6, 1.0).T
    b = world @ geo.eye_matrix(1.6, 1.0, None, 30.0).T
    assert b[:, :2] / b[:, 3:] == pytest.approx(a[:, :2] / a[:, 3:] * ratio)


def test_a_calibration_in_mm_puts_the_hands_at_that_scale():
    """`mm` millimetres make one shape unit: a point that far right of the
    origin (with no tilt) lands where the shape's unit point does."""
    m = ghost.basis("desktop")
    u = hc.Units(mm=100.0, origin=(0.0, 200.0, 0.0), tilt=0.0)
    cal = ghost.calibration(BOX, m, u)
    p = ghost.leap_to_world(cal, m) @ np.array([100.0, 200.0, 0.0, 1.0])
    assert p[:3] == pytest.approx([1.0, 0.0, 0.0])
    vp, _ = ghost.shared_camera(BOX, m, 1.5, u)
    a = ndc(vp, np.array([[100.0, 200.0, 0.0]]))[0]
    b = ndc(geo.eye_matrix(1.5, 1.0), np.array([[1.0, 0.0, 0.0]]))[0]
    assert a == pytest.approx(b)


def test_the_ghost_fits_its_calibration_once_until_the_meta_changes(monkeypatch):
    """`Ghost.calibrated` fits once and keeps it while the box,
    the basis and the units stand — whatever the eye or the output's shape
    — and fits again when one of them moves."""
    fits = []
    real = ghost.calibration
    monkeypatch.setattr(ghost, "calibration", lambda *a: fits.append(a) or real(*a))
    gh = ghost.Ghost.__new__(ghost.Ghost)            # no GL: the cache alone
    m, box = ghost.basis("desktop"), ghost.box_of(None)
    a = gh.calibrated(box, m)
    for _ in range(3):
        assert gh.calibrated(box, m) is a
    assert len(fits) == 1
    gh.calibrated(box, ghost.basis("desktop", True))        # the mirror
    u = hc.Units(mm=150.0, origin=(0.0, 200.0, 0.0), tilt=10.0)
    gh.calibrated(box, m, u)
    gh.calibrated(box, m, u)
    gh.calibrated(((-1.0, 1.0), (0.0, 2.0), (-1.0, 1.0)), m, u)  # another box
    assert len(fits) == 4


def test_the_shared_camera_frames_the_padded_box_like_the_ghost_camera():
    """The hands draw through `shared_camera`: the shape's
    eye after the calibration. From the box it frames the padded box as
    `camera` frames it on a 16:9 picture (`ghost.CAL_ASPECT`, the party
    projector's; a square frame on the shorter side would draw the hands
    at two thirds of their size on a landscape output):
    its centre at the picture's centre, every corner in a 16:9 frame, the
    box touching its edge. The calibration is the room's, not an
    output's: the box lands at the same place in the world whatever the
    output's shape (a portrait output sees it cut at the sides)."""
    m = ghost.basis("desktop")
    lo, hi = ghost.stage_box(BOX, m)
    corners = np.array([(x, y, z) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                        for z in (lo[2], hi[2])])
    ref, _ = ghost.shared_camera(BOX, m, ghost.CAL_ASPECT)
    c = ndc(ref, corners)
    assert (np.abs(c[:, :2]) <= 1.0 + 1e-9).all() and (np.abs(c[:, 2]) < 1).all()
    assert np.abs(c[:, :2]).max() == pytest.approx(1.0, abs=1e-9)
    cal = ghost.calibration(BOX, m)
    for aspect in (16 / 9, 1.0, 9 / 16):
        vp, eye = ghost.shared_camera(BOX, m, aspect)
        assert np.allclose(ghost.calibration(BOX, m).model3(), cal.model3())
        # the same world: on any landscape picture the box's height is the same
        if aspect >= 1.0:
            assert ndc(vp, corners)[:, 1] == pytest.approx(c[:, 1], abs=1e-9)
        assert ndc(vp, ((lo + hi) / 2)[None])[0, :2] == pytest.approx([0.0, 0.0], abs=1e-12)
        # the eye is above and behind the hands, as the ghost camera stands
        centre = (lo + hi) / 2
        back = (eye - centre) / np.linalg.norm(eye - centre)
        e = math.radians(ghost.ELEVATION)
        assert back == pytest.approx([0.0, math.sin(e), math.cos(e)], abs=1e-9)
        # up stays up, right stays right
        assert ndc(vp, (centre + [0, 50, 0])[None])[0, 1] > 0
        assert ndc(vp, (centre + [50, 0, 0])[None])[0, 0] > 0


def test_every_style_draws_from_the_same_poses():
    """Each style is a pure function of one pose (no GL): something for
    every hand, a different picture from every other style, the same
    parts for the same pose, and openness read from the pose alone — 0 a
    fist, 1 open — which PALMS' orb and CAGE's size follow."""
    poses, _, _ = guided_poses()
    assert G.STYLES == ["HANDS", "JOINTS", "PALMS", "CAGE", "MARIONETTE", "MESH",
                        "LEAP HAND", "LOW POLY", "BONES"]
    assert len(G.PARTS) == len(G.STYLES) and G.PARTS[0] is G.hands_parts
    for p in poses:
        drawn = []
        for name, fn in zip(G.STYLES, G.PARTS):
            a, b = fn(p), fn(p)
            assert repr(a) == repr(b), name                       # pure
            spheres, _, _ = a
            assert spheres, name
            assert all(np.all(np.isfinite(c)) and r > 0 for c, r in spheres), name
            drawn.append(repr(a))
        assert len(set(drawn)) == len(G.STYLES)
    left, right = poses                                           # left open, right a fist
    assert G.openness(left) == 1.0 and G.openness(right) == 0.0
    orb = lambda p: G.palms_parts(p)[0][0][1]
    cage = lambda p: np.ptp(np.array([c for c, _ in G.cage_parts(p)[0]]), axis=0).max()
    assert orb(left) / left.width > orb(right) / right.width
    assert cage(left) > 1.5 * cage(right)
    # the cage turns with the palm: a palm rolled a quarter turn turns its corners
    m = np.array([[1.0, 0, 0], [0, 0, -1.0], [0, 1.0, 0]])
    turned = G.HandPose(right.side, right.palm, m @ right.normal, right.direction, right.width,
                        right.joints, right.widths, right.rots, right.basis)
    a = np.array([c for c, _ in G.cage_parts(right)[0]]) - right.palm
    b = np.array([c for c, _ in G.cage_parts(turned)[0]]) - right.palm
    assert not np.allclose(a, b)
    # out-of-range or junk style indexes draw HANDS
    for bad in (-1, len(G.STYLES), 99, "x", None):
        assert G.style_parts(bad) is G.hands_parts


def test_the_guide_lights_what_the_table_routes(tmp_path):
    """The owner's case: rows on the left hand, none on the right — the
    left gauge lit, the right one dark, by name or by lane index."""
    router, io = routed_rig(tmp_path, ["hand:left.x", "hand:left.roll",
                                       f"hand:{io_index('left.pitch')}"])
    assert G.routed_names(router, io) == {"left.x", "left.roll", "left.pitch"}
    for st in io.state:
        st.follow.y = 0.5
    left, right = (G.guide_values(io, s, G.routed_names(router, io)) for s in ("left", "right"))
    assert {f for f, v in left.items() if v[3]} == {"x", "roll", "pitch"}
    assert not any(v[3] for v in right.values()) and set(right) == set(left)
    b = router.table.bindings[0]
    b.enabled = False                               # a disabled row drives nothing
    assert "left.x" not in G.routed_names(router, io)
    assert G.routed_names(None, io) is None         # no table: everything lit
    assert all(v[3] for v in G.guide_values(io, "right", None).values())


def test_a_tether_names_what_its_mark_drives_from_a_fixed_anchor(tmp_path):
    router, io = routed_rig(tmp_path, ["hand:left.x", "hand:left.y", "hand:left.pinch.index"])
    router.table.bindings.append(type(router.table.bindings[0])(
        "hand:left.y", "shape.1.speed", "push"))
    rows = G.routed_rows(router, io)
    assert rows == {"left.x": ["Brightness"], "left.y": ["Brightness", "Speed"],
                    "left.pinch.index": ["Brightness"]}
    vals = values()
    anchors_a, anchors_b = {}, {}
    G.guide("left", vals, [False] * 4, np.zeros(3), 100.0, G.basis("desktop"), 1.0, anchors_a)
    G.guide("left", values(x=0.95, roll=0.9), [True] * 4, np.zeros(3), 100.0,
            G.basis("desktop"), 1.0, anchors_b)
    assert all(np.allclose(anchors_a[k], anchors_b[k]) for k in anchors_a)   # never the ball
    teth = G.tethers("left", rows, anchors_a)
    assert [t[2] for t in teth] == ["Brightness", "Brightness · Speed", "Brightness"]
    assert np.allclose(teth[0][0], (-100.0, 0.0, 0.0))     # the left hand's x line's outer end
    assert teth[0][1] == G.AXIS_RGB["x"] and teth[2][1] == G.PINCH_RGB
    assert G.tethers("right", rows, anchors_a) == []       # nothing routed on the right
    long = G.tethers("left", {"left.x": ["A very long parameter label indeed", "and more"]},
                     anchors_a)
    assert len(long[0][2]) == G.TETHER_LABEL_MAX and long[0][2].endswith("…")


@pytest.mark.slow
@pytest.mark.parametrize("case", ["lost", "outside the box"])
def test_a_hand_that_leaves_fades_out_where_it_was_and_comes_back_up(case):
    """A hand lost, or tracked but outside the box (absent to the ghost too:
    no dim ghost), fades over FADE_OUT where it left, and rises again."""
    if case == "lost":
        side, stay = "left", "right"
        src = tracker()
        gh = G.Ghost(ctx=None, state=G.GhostState(on=True))
        gh.source = src
        seen = gh.step(0.0)
        assert {s for s, _, _ in seen} == {"left", "right"}
        for k in range(1, 20):
            gh.step(k / 60)
        assert gh.sides["left"].fade == 1.0
        last = src.skeleton["left"]

        def leave():
            src.skeleton = {"right": src.skeleton["right"]}       # the left hand leaves

        def hold():
            pass

        def back():
            src.skeleton = both()
            gh.step(t + 1 / 60)
            assert 0.0 < gh.sides["left"].fade < 1.0              # back, fading up
    else:
        side, stay = "right", "left"
        io = boxed_io({"x": (-200.0, 200.0), "y": (80.0, 400.0), "z": (-150.0, 150.0)})
        gh = G.Ghost(ctx=None, state=G.GhostState(on=True))
        gh.source = io
        inside = (hand("left", "open", (-90.0, 210.0, 0.0)),
                  hand("right", "fist", (90.0, 200.0, 0.0)))
        for k in range(20):
            io.source.put(*inside)
            io.poll(1 / 60)
            seen = gh.step(k / 60)
        assert {s for s, _, _ in seen} == {"left", "right"} and gh.sides["right"].fade == 1.0
        last = io.skeleton["right"]

        def leave():
            io.source.put(inside[0], hand("right", "fist", (300.0, 200.0, 0.0)))  # tracked, out
            io.poll(1 / 60)

        def hold():
            assert set(io.skeleton) == {"left"} and io.outside["right"]["x"] == 300.0

        def back():
            io.source.put(*inside)                    # back inside: fading up
            io.poll(1 / 60)
            assert 0.0 < {s: f for s, _, f in gh.step(t + 1 / 60)}["right"] <= 1.0
    fades, t = [], 20 / 60
    while gh.sides[side].fade > 0.0:
        leave()
        hold()
        seen = {s: (sk, f) for s, sk, f in gh.step(t)}
        if side in seen:
            assert seen[side][0] is last              # held where it was, not frozen live
        if case != "lost":
            assert seen[stay][1] == 1.0
        fades.append(gh.sides[side].fade)
        t += 1 / 60
    assert len(fades) >= int(G.FADE_OUT * 60) - 1       # over FADE_OUT, not one frame
    assert all(a > b for a, b in pairwise(fades))
    assert side not in {s for s, _, _ in gh.step(t)}   # gone: no dim ghost
    back()


@pytest.mark.slow
def test_off_or_no_tracker_shows_nothing_and_forgets():
    gh = G.Ghost(ctx=None, state=G.GhostState(on=False))
    gh.source = tracker()
    assert gh.poses(0.0, 1.5) is None
    gh.state.on = True
    gh.source = None
    assert gh.poses(0.0, 1.5) is None
    gh.source = tracker({})
    assert gh.poses(0.0, 1.5) is None
    gh.source = tracker()
    poses, _, _ = gh.poses(0.1, 1.5)
    assert [p.side for p in poses] == ["left", "right"]
    assert poses[0].joints.shape == (5, 5, 3)
    gh.state.on = False
    gh.poses(0.2, 1.5)
    assert all(sd.fade == 0.0 and sd.skel is None for sd in gh.sides.values())


# ---------------------------------------------------------------- GL


@pytest.mark.slow
def test_a_depth_laid_hands_layer_is_in_the_world_through_the_eye(ctx):
    """A hands layer laid depth-aware compares its
    depth with the scene's, so it is drawn through the scene's eye — it
    scales with the shape as the eye widens, and behind the shape at a
    non-default eye the texels it hides show the picture under them
    exactly (one projection for both depths). Laid plain over it keeps the
    reference eye."""
    wide = 60.0
    ratio = math.tan(math.radians(geo.EYE_FOV) / 2) / math.tan(math.radians(wide) / 2)
    alone = [span(shot(ctx, _rig(ctx, Wiring(blend="depth"), shape=False), f))
             for f in (geo.EYE_FOV, wide)]
    (w0, h0), (w1, h1) = alone
    assert w1 / w0 == pytest.approx(ratio, rel=0.06) and h1 / h0 == pytest.approx(ratio, rel=0.06)
    depth = shot(ctx, _rig(ctx, Wiring(blend="depth"), BEHIND), wide)
    over = shot(ctx, _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), BEHIND), wide)   # (in the scene)
    bare = shot(ctx, _rig(ctx, None, BEHIND, hands=False), wide)
    hidden = np.abs(depth - bare).sum(axis=2) == 0
    drawn = np.abs(over - bare).sum(axis=2) > 0                          # where hands fall
    assert (hidden & drawn).sum() > 50   # behind the shape, hidden where the shape is nearer


@pytest.mark.slow
def test_hands_in_the_scene_scale_with_the_shape_and_a_layer_keeps_its_size(ctx):
    """Drawn: widening the loadable patch's eye (47.6° →
    60°, out, so nothing leaves the frame) shrinks the shape, and the hands
    drawn in the scene shrink with it by the same ratio; the hands drawn
    as a layer are the same picture, pixel for pixel, whatever the eye."""
    wide = 60.0
    ratio = math.tan(math.radians(geo.EYE_FOV) / 2) / math.tan(math.radians(wide) / 2)
    shape = [span(shot(ctx, _rig(ctx, None, hands=False), f)) for f in (geo.EYE_FOV, wide)]
    scene = [span(shot(ctx, _rig(ctx, Wiring(hands=(HandsAt(1, "scene"),)), shape=False), f))
             for f in (geo.EYE_FOV, wide)]
    for (w0, h0), (w1, h1) in (shape, scene):
        assert w1 / w0 == pytest.approx(ratio, rel=0.06)
        assert h1 / h0 == pytest.approx(ratio, rel=0.06)
    layer = [shot(ctx, _rig(ctx, None, shape=False), f) for f in (geo.EYE_FOV, wide)]
    assert np.array_equal(layer[0], layer[1]) and span(layer[0])[0] > 20


@pytest.mark.slow
def test_a_palm_only_hand_draws_in_every_style(ctx):
    """A skeleton with no digits (bindings that gave none): every style
    still draws the hand — a palm orb (HANDS: its palm disc, as ever) —
    on both sides of the frame."""
    poses, _, _ = guided_poses(palm_only(), guide=0)
    for p in poses:
        assert not len(p.joints)
        for name, fn in zip(G.STYLES, G.PARTS):
            spheres, _, tris = fn(p)
            assert spheres or tris, name
            if name != "HANDS":
                assert any(np.allclose(c, p.palm) and r >= 0.3 * p.width
                           for c, r in spheres), name
    base, _ = frame(ctx)
    for style in range(len(G.STYLES)):
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.style = style
        out, _ = frame(ctx, src=tracker(palm_only()), renderer=r)
        changed = np.abs(out[..., :3].astype(int) - base[..., :3]).sum(axis=2) > 30
        assert changed[:, : W // 2].sum() > 100 and changed[:, W // 2:].sum() > 100, style
        assert r.ghost_of("hands.1").error == ""


@pytest.mark.slow
def test_an_open_hand_and_a_fist_differ(ctx):
    open_ = hand_mask(ctx, tracker(both(right="open")))
    fist = hand_mask(ctx, tracker(both(right="fist")))
    right = (slice(None), slice(W // 2, None))
    assert open_[right].sum() > fist[right].sum() * 1.2   # the fingers stretched out
    assert np.array_equal(open_[:, : W // 2], fist[:, : W // 2])   # the left one did not move


@pytest.mark.slow
def test_every_material_draws_the_same_bones_differently(ctx):
    """`hands.1.material` changes what the hands are made of, not what is
    drawn: the same style and the same poses, a different picture each
    time, and every one of them still a hand's worth of pixels."""
    skel = {"left": skeleton(hand("left", "open", (-90.0, 210.0, 0.0))),
            "right": skeleton(hand("right", "fist", (90.0, 200.0, 10.0)))}
    seen = []
    for mat in range(len(G.MATERIALS)):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.alpha = True, 1.0
        gh.state.style, gh.state.material = G.STYLES.index("BONES"), mat
        gh.source = NS(skeleton=skel, cfg={"mode": "desktop"})
        for k in range(3):
            assert gh.layer((320, 200), 1.0 + k / 30)
        px = np.frombuffer(gh.tex.read(), dtype=np.uint8).reshape(200, 320, 4)
        assert (px[..., 3] > 0).sum() > 300, G.MATERIALS[mat]
        seen.append(px.tobytes())
    assert len(set(seen)) == len(G.MATERIALS)


@pytest.mark.slow
@pytest.mark.parametrize("style", range(1, 9))
def test_every_style_behaves_as_the_hands_in_every_state(ctx, style):
    """A style is drawn into the same hands' layer, so the
    eight states hold for it as for HANDS — 3 = 4 and 7 = 8, six pictures,
    the style alone on the ground in 5, bent by the effects in 2 and 6 —
    and with the guide on and a through pipeline the guide is the readout
    layer, unbent: the same pixels over and through."""
    fx = ("warp.1", "kaleido.1")
    r = rig(ctx, effects=fx, guide=1)
    r.ghost_of("hands.1").state.style = style
    p = run(ctx, r, wviews(ctx, r, *EIGHT))
    s1, s2, s3, s4, s5, s6, s7, s8 = p
    assert np.array_equal(s3, s4) and np.array_equal(s7, s8), G.STYLES[style]
    assert len({a.tobytes() for a in p}) == 6
    assert s5[..., :3].max() > 100 and s7[..., :3].max() == 0
    cover = s5[..., :3].max(axis=2) > 0
    assert np.abs(s6[cover] - s5[cover])[..., :3].sum() > 20_000      # bent
    solid = readout_alpha(r) == 255
    assert solid.sum() > 150
    for through, over in ((s2, s1), (s6, s5)):
        assert np.array_equal(through[solid], over[solid])


@pytest.mark.slow
def test_glass_leaves_the_scene_visible_through_the_hand(ctx):
    """Hands inside the scene are solid and drawn before the shape
    (DECISIONS: order-independent transparency, deferred), so a GLASS
    hand that only lowered its alpha would still write depth across its whole
    silhouette and hide whatever was behind it. GLASS
    writes depth at its edges and nowhere else, so the scene shows
    through the middle; PLAIN still fills the silhouette."""
    io = HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                 out=NS(send=print))
    src = NS(skeleton={"right": skeleton(hand("right", "open", (90.0, 200.0, 10.0)))},
             cfg={"mode": "desktop"}, axes=io.axes, state=io.state, gates=io.gates)
    written = {}
    for name in ("PLAIN", "GLASS"):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.alpha = True, 1.0
        gh.state.style = G.STYLES.index("MESH")
        gh.state.material = G.MATERIALS.index(name)
        gh.source = src
        for k in range(4):
            assert gh.layer((320, 200), 1.0 + k / 30)
        d = np.frombuffer(gh.depth.read(), dtype="f4").reshape(200, 320)
        written[name] = d < 1.0                      # nearer than the far plane
    assert written["PLAIN"].sum() > 0, "the hand never drew"
    # every pixel GLASS writes is one PLAIN writes: it opens holes, never spreads
    assert not (written["GLASS"] & ~written["PLAIN"]).any()
    # and it leaves a real part of the silhouette open for the scene
    opened = int((written["PLAIN"] & ~written["GLASS"]).sum())
    assert opened > 0, "GLASS still fills the silhouette"


@pytest.mark.slow
def test_on_draws_both_hands_and_off_is_the_old_frame_exactly(ctx):
    base, _ = frame(ctx)                               # no tracker at all: today's frame
    off, _ = frame(ctx, src=tracker(), on=False)
    assert np.array_equal(off, base)
    empty, _ = frame(ctx, src=tracker({}), on=True)    # on, but no hand in the box
    assert np.array_equal(empty, base)
    on, _ = frame(ctx, src=tracker(), on=True)
    changed = np.abs(on[..., :3].astype(int) - base[..., :3]).sum(axis=2) > 30
    left, right = changed[:, : W // 2].sum(), changed[:, W // 2:].sum()
    assert left > 400 and right > 400, (left, right)   # one hand on each side
    # both near-white: the left a little cool, the right a little warm
    l_px = on[:, : W // 2][changed[:, : W // 2]].astype(int)
    r_px = on[:, W // 2:][changed[:, W // 2:]].astype(int)
    assert l_px[:, 2].mean() > l_px[:, 0].mean() and r_px[:, 0].mean() > r_px[:, 2].mean()
    assert r_px[:, 1].mean() > 0.7 * r_px[:, 0].mean()        # not red: a white


@pytest.mark.slow
def test_one_layer_composites_onto_many_targets_as_draw_does(ctx):
    """`layer` renders the hands once, `composite` lays them
    over any number of targets — each the same bytes `draw` leaves — and
    `tex` is the layer only while one was drawn. With nothing to show,
    `layer` says so and `composite` touches nothing."""
    def ground():
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)])
        fbo.use()
        ctx.viewport = (0, 0, W, H)
        ctx.clear(0.1, 0.2, 0.3, 1.0)
        return fbo

    def px(fbo):
        return np.frombuffer(fbo.read(components=4), dtype=np.uint8).copy()

    a = Renderer(ctx).ghost_of("hands.1")
    a.state.on, a.state.alpha, a.source = True, 0.7, tracker()
    want = ground()
    assert a.draw(want, (0, 0, W, H), 1.0)
    b = Renderer(ctx).ghost_of("hands.1")
    b.state.on, b.state.alpha, b.source = True, 0.7, tracker()
    assert b.tex is None
    assert b.layer((W, H), 1.0) and b.tex is not None and b.tex.size == (W, H)
    for _ in range(2):
        got = ground()
        assert b.composite(got, (0, 0, W, H), opaque=True)
        assert ctx.fbo is got and ctx.viewport == (0, 0, W, H)
        assert np.array_equal(px(got), px(want))
        got.release()
    assert b.readout is None                           # no readout asked for: one layer
    b.source = tracker({})                             # no hand: no layer, nothing composited
    assert not b.layer((W, H), 2.0) and b.tex is None
    empty = ground()
    assert not b.composite(empty, (0, 0, W, H))
    assert np.array_equal(px(empty), px(ground()))
    assert ctx.error == "GL_NO_ERROR"


@pytest.mark.slow
def test_tethers_draw_only_when_toggled_and_keep_the_alpha(ctx, tmp_path):
    router, io = routed_rig(tmp_path, ["hand:left.x", "hand:left.roll", "hand:right.y"])
    for st in io.state:
        st.follow.y = 0.6
    src = NS(skeleton=both(), cfg={"mode": "desktop"}, axes=io.axes, state=io.state,
             gates=io.gates, layout=io.layout, frame=io.frame)

    def shot_(tethers):
        r = Renderer(ctx)
        r.hands_router = router
        r.ghost_of("hands.1").state.guide, r.ghost_of("hands.1").state.tethers = 1, tethers
        return frame(ctx, src=src, renderer=r)

    gimbals, _ = shot_(False)
    tethered, r = shot_(True)
    diff = np.abs(tethered[..., :3].astype(int) - gimbals[..., :3]).sum(axis=2) > 30
    assert diff[:, : W // 4].sum() > 50 and diff[:, 3 * W // 4:].sum() > 20   # both edges
    assert tethered[..., 3].min() == 255 and r.ghost_of("hands.1").error == ""
    r2 = Renderer(ctx)
    r2.hands_router = router
    r2.ghost_of("hands.1").state.guide, r2.ghost_of("hands.1").state.tethers = 0, True     # no guide: no tethers
    plain, _ = frame(ctx, src=src)
    no_guide, _ = frame(ctx, src=src, renderer=r2)
    assert np.array_equal(no_guide, plain)


@pytest.mark.slow
def test_the_effects_never_touch_the_hands(ctx):
    """With every pixel of the hands solid (alpha 1), the hands come out
    the same with the FX chain on as off — while the rest of the frame
    changes — and the look-back history (the scene texture) never sees them."""
    src = tracker()
    mask = hand_mask(ctx, src)
    inner = hand_mask(ctx, src, solid=True)          # not the antialiased rim
    assert inner.sum() > 500
    plain, r0 = frame(ctx, src=src)
    fx = FxState()
    fx.values["warp.1"]["on"] = True
    effected, r1 = frame(ctx, src=src, fx=fx)
    assert r1.stats["fx_on"]
    outside = ~mask
    assert np.abs(effected[outside].astype(int) - plain[outside]).sum() > 1000   # FX ran
    assert np.array_equal(effected[inner], plain[inner])                          # not on the hands
    # the scene texture — what the history captures — holds no hand
    _, r2 = frame(ctx, src=src, on=False)
    for r in (r0, r2):
        r.scene_pass_of("scene").target.tex.use()
    scene_on = np.frombuffer(r0.scene_pass_of("scene").target.tex.read(), dtype=np.uint8)
    scene_off = np.frombuffer(r2.scene_pass_of("scene").target.tex.read(), dtype=np.uint8)
    assert np.array_equal(scene_on, scene_off)


@pytest.mark.slow
def test_the_hands_add_coverage_and_never_touch_an_opaque_alpha(ctx):
    # Overlay mode: the hands must show on the desktop, so on a see-through
    # ground the composite adds their coverage to the ground's alpha
    r = Renderer(ctx)
    r.bg_alpha = 0.0
    out, _ = frame(ctx, src=tracker(), renderer=r)
    mask = hand_mask(ctx, tracker())
    assert out[..., 3][mask].max() == 255
    # an opaque ground's alpha is the frame's with no hands
    base, _ = frame(ctx)
    for alpha in (1.0, 0.4):
        on, _ = frame(ctx, src=tracker(), alpha=alpha)
        assert np.array_equal(on[..., 3], base[..., 3])
        assert on[..., 3].min() == 255


@pytest.mark.slow
def test_the_guide_draws_beside_and_on_the_hand_and_keeps_the_alpha(ctx):
    src = guided_src()
    plain, _ = frame(ctx, src=src)
    for g in (1, 2):
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.guide = g
        out, _ = frame(ctx, src=src, renderer=r)
        diff = np.abs(out[..., :3].astype(int) - plain[..., :3]).sum(axis=2) > 30
        assert diff.sum() > 300, G.GUIDES[g]
        assert out[..., 3].min() == 255


@pytest.mark.slow
def test_the_guide_is_its_own_layer_apart_from_the_hands(ctx):
    """In every style the hands' layer with the guide split off is the
    same bytes as a ghost with no guide, and the guide is in `readout`,
    drawn behind the hands' depth: where the one-layer picture shows the
    guide, the readout shows the same colour; where a palm hides an ON HAND
    gauge, the readout is empty. With the guide off there is no readout, and
    no style reads the guide: a pose's parts are the same with its guide
    rows or without."""
    poses, _, _ = guided_poses()
    for p in poses:
        assert p.guide[0] and p.guide[1]
        bare = G.HandPose(p.side, p.palm, p.normal, p.direction, p.width, p.joints, p.widths,
                          p.rots, p.basis, p.fade, p.colour)
        for fn in G.PARTS:
            assert repr(fn(p)) == repr(fn(bare))
    src = guided_src()

    def layers(guide, readout, style=0):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.alpha, gh.state.guide, gh.state.style = True, 1.0, guide, style
        gh.source = src
        for k in range(4):                                # faded fully in
            assert gh.layer((W, H), 1.0 + k / 30, readout=readout)
        rd = lambda t: np.frombuffer(t.read(), dtype=np.uint8).reshape(H, W, 4).astype(int)
        return gh, rd(gh.tex), (rd(gh.readout) if gh.readout is not None else None)

    seen = set()
    for style in range(len(G.STYLES)):
        _, hands, none = layers(0, True, style)
        assert none is None
        _, split, ro = layers(2, True, style)
        assert np.array_equal(split, hands), G.STYLES[style]
        assert ro is not None and ro[..., 3].max() == 255
        seen.add(hands.tobytes())
    assert len(seen) == len(G.STYLES)                             # a different layer each

    _, hands_only, none = layers(0, True)
    assert none is None                                   # no guide: no readout
    for guide in (1, 2):
        _, single, none = layers(guide, False)
        assert none is None
        gh, hands, ro = layers(guide, True)
        assert np.array_equal(hands, hands_only), G.GUIDES[guide]
        solid = ro[..., 3] == 255
        assert solid.sum() > 150
        assert np.abs(ro[solid] - single[solid]).max() <= 1
        if guide == 2:                                    # on the palm: partly hidden by it
            hidden = (single[..., 3] == 255) & (np.abs(single - hands_only).sum(axis=2) == 0) \
                & (hands_only[..., 3] == 255)
            assert hidden.sum() > 500 and ro[hidden][..., 3].max() == 0
        gh.layer((W, H), 1.2, readout=False)              # asked for nothing: back to one layer
        assert gh.readout is None


@pytest.mark.slow
@pytest.mark.parametrize("guide", [1, 2], ids=["beside", "on hand"])
@pytest.mark.parametrize("style", ["HANDS", "BONES"])
def test_the_guide_is_drawn_plain_and_unbent_under_every_material_and_effect(
        ctx, style, guide):
    """The guide is a readout of what the hands are sending, not part of the
    look: the hands take the material and the effects, the guide's own
    layer does not. Under every material its pixels are the PLAIN ones
    while the hands change; with the hands through the effects the guide
    is the same pixels as over them and as the single-layer frame; not
    needed (no through, no guide, no effect on) no readout is drawn."""
    src = guided_src({"right": both(right="open")["right"]})
    seen = {}
    for mat in range(len(G.MATERIALS)):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.alpha, gh.state.guide = True, 1.0, guide
        gh.state.style, gh.state.material = G.STYLES.index(style), mat
        gh.source = src
        for k in range(4):
            assert gh.layer((W, H), 1.0 + k / 30, readout=True)
        rd = lambda t: np.frombuffer(t.read(), dtype=np.uint8).reshape(H, W, 4).astype(int)
        seen[mat] = rd(gh.tex), rd(gh.readout)
    plain_hands, plain_guide = seen[0]
    assert (plain_guide[..., 3] == 255).sum() > 150
    for mat in range(1, len(G.MATERIALS)):
        hands, guide_px = seen[mat]
        assert not np.array_equal(hands, plain_hands), G.MATERIALS[mat]   # the hands changed
        # where a glass palm hides an ON HAND gauge the readout is empty, so only the
        # pixels both layers draw are compared; a gauge beside the hand is never hidden
        both_solid = (guide_px[..., 3] == 255) & (plain_guide[..., 3] == 255)
        assert both_solid.sum() > 150, (style, G.MATERIALS[mat])
        assert np.array_equal(guide_px[both_solid], plain_guide[both_solid]), (
            style, G.MATERIALS[mat])
        if guide == 1:
            assert np.array_equal(guide_px, plain_guide), (style, G.MATERIALS[mat])

    def make_rig(**kw):
        r = rig(ctx, **kw)
        r.ghost_of("hands.1").state.style = G.STYLES.index(style)
        return r

    fx = ("warp.1", "kaleido.1")
    r = make_rig(effects=fx, guide=guide)
    over, through, alone = run(ctx, r, wviews(ctx, r, O.Switches(), Thru(), Thru(scene=False)))
    assert r.stats["readout"] is True and r.ghost_of("hands.1").readout is not None
    solid = readout_alpha(r) == 255
    assert solid.sum() > 150
    for img in (through, alone):
        assert np.array_equal(img[solid], over[solid])
    single = today(ctx, make_rig(effects=fx, guide=guide))         # the guide in the hands' layer
    assert np.array_equal(over[solid], single[solid])
    # not needed: no through pipeline — today's frame, no readout drawn
    r2 = make_rig(effects=fx, guide=guide)
    a, b = run(ctx, r2, views(ctx, O.Switches(), O.Switches(picture=False)))
    assert r2.ghost_of("hands.1").readout is None and r2.stats["readout"] is False
    assert np.array_equal(a, single)
    # …or no guide
    r3 = make_rig(effects=fx)
    run(ctx, r3, wviews(ctx, r3, O.Switches(), Thru()))
    assert r3.ghost_of("hands.1").readout is None and r3.stats["readout"] is False
    # …or no effect on: through is over, and the readout is not split
    r4 = make_rig(effects=(), guide=guide)
    a, b = run(ctx, r4, wviews(ctx, r4, O.Switches(), Thru()))
    assert r4.ghost_of("hands.1").readout is None and np.array_equal(a, b)


@pytest.mark.slow
@pytest.mark.parametrize("src", ["off", "no hand", "hands switch off"])
def test_through_with_no_hand_showing_draws_the_same(ctx, src):
    S = O.Switches
    r = rig(ctx)
    sw = [S(), Thru()]
    if src == "off":
        r.ghost_of("hands.1").state.on = False
    elif src == "no hand":
        r.hands_source.skeleton = {}
    else:
        sw = [S(hands=False), Thru(hands=False)]
    a, b = run(ctx, r, wviews(ctx, r, *sw))
    assert np.array_equal(a, b), src
    assert r.ghost_of("hands.1").readout is None, src
