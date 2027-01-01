"""The ghost hands: drawn in the shape's camera, in every style, with the
guide a picture of its own.

The hands' calibration is fitted to the meta controller's reference eye, so hands drawn in
the scene scale with the shape and hands in a scene of their own keep their size; every style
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
from support.ghost import H, W, both, tracker
from support.hands_node import IN_SCENE, _rig
from support.outputs import rig, run, views, wviews
from support.params import make
from wiredframe import Shows, Thru

from hyperspace import framewords, ghost
from hyperspace import geometry as geo
from hyperspace import ghost as G
from hyperspace import outputs as O
from hyperspace.fx import FxState
from hyperspace.ghost import GhostState
from hyperspace.ghost import register as declare_ghost
from hyperspace.hands import HandSettings, HandsIO, room
from hyperspace.hands import core as hc
from hyperspace.hands.leapwire import skeleton
from hyperspace.params import SHARED_META_GROUPS, Registry, declare_nodes, part_of
from hyperspace.render import Renderer
from hyperspace.view import CameraState
from render._17 import (
    BOX,
    EIGHT,
    boxed_io,
    drawn_solid,
    frame,
    guide_alpha,
    guided_poses,
    guided_src,
    hand_mask,
    io_index,
    ndc,
    palm_only,
    routed_rig,
    shot,
    span,
    values,
)

# ---------------------------------------------------------------- no GL


def test_the_params_are_the_looks_but_the_mirror_off_by_default_and_learnable(tmp_path):
    reg = make(tmp_path)[0]
    # a hands node's look is the loadable patch's; the mirror the tracker's, the room's
    assert "hands.node" not in SHARED_META_GROUPS
    declare_nodes(reg, "hands", ["hands.1"])
    declare_nodes(reg, "guide", ["hands.1.guide"])
    reg.node_state["hands.1"].__dict__.update(vars(GhostState()))   # (the neutral draw)
    for pid in ("hands.1.on", "hands.mirror", "hands.1.guide.show",
                "hands.1.guide.tethers", "hands.1.style", "hands.1.material"):
        p = reg[pid]
        want = "shared_meta" if pid == "hands.mirror" else "patch"
        assert p.persist and part_of(p) == want, pid
        # only the switch may follow a hand or an LFO; the rest are
        # settings (still learnable on the desk)
        assert p.modulatable is (pid == "hands.1.on"), pid
    assert reg["hands.1.on"].value is False
    # how opaque the hands are laid is the composite's that lays them, a
    # patch param a hand or an LFO may drive
    assert not [p.id for p in reg if p.id.startswith("hands.1.") and "alpha" in p.id]
    declare_nodes(reg, "composite", ["composite.1"])
    over = reg["composite.1.over_alpha"]
    assert over.persist and part_of(over) == "patch" and over.modulatable
    assert 0.0 < over.value <= 1.0
    assert G.GUIDES[reg["hands.1.guide.show"].value] == "OFF"
    assert reg["hands.1.guide.tethers"].value is False
    # the guide's params are its own node's, never its hands node's
    assert "hands.1.guide" not in reg and "hands.1.tethers" not in reg
    assert reg["hands.1.guide.show"].group == G.GUIDE_GROUP != reg["hands.1.on"].group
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
    """The app starts every hands node in the show look — on, BONES, PLAIN, laid at 50% by the hands-over starter's composites —
    while `GhostState()` stays the neutral draw."""
    st = G.show_look()
    assert st.on and framewords.HANDS_ALPHA == 0.5
    assert set(vars(st)) == {"on", "mirror", "style", "material", "draw"}
    assert st.draw == 0                                  # solid
    assert G.STYLES[st.style] == "BONES" and G.MATERIALS[st.material] == "PLAIN"
    held = G.GhostState(mirror=True, style=2)
    assert G.show_look(held) is held and held.mirror and held.on
    assert G.STYLES[held.style] == "BONES"
    bare = G.GhostState()
    assert not bare.on and bare.style == 0 and bare.material == 0 and bare.draw == 0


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


@pytest.mark.parametrize("mode", sorted(room.MODES))
@pytest.mark.parametrize("boxed", [False, True], ids=["explicit", "set on the tracker"])
def test_the_calibration_frames_the_padded_box_on_the_reference_picture(mode, boxed):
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
    vp, _ = G.through_eye(G.calibration(box, m), G.CAL_ASPECT)
    st = np.array([(x, y, z) for x in box[0] for y in box[1] for z in box[2]]) @ m.T
    lo, hi = st.min(0) - G.PAD, st.max(0) + G.PAD
    corners = np.array([(x, y, z, 1.0) for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                        for z in (lo[2], hi[2])])
    clip = corners @ vp.T
    cn = clip[:, :3] / clip[:, 3:]
    assert (clip[:, 3] > 0).all() and (np.abs(cn) <= 1.0 + 1e-6).all()
    # and it fills: some corner touches the frame's edge
    assert np.abs(cn[:, :2]).max() > 0.99


def test_desktop_keeps_left_on_the_left_and_mirror_flips_it():
    def vp_of(m):
        return G.through_eye(G.calibration(BOX, m), 1.5)[0]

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
    """No GL: the box is fitted into the world against the meta controller's
    reference eye whatever the loadable patch's; through a zoomed eye the hands'
    picture scales about the centre as the shape's does (the scene's
    camera), and the reference eye's picture — a scene's with no camera wired —
    does not move."""
    m, box = ghost.basis("desktop"), ghost.box_of(None)
    # no argument takes an eye: nobody can pass the loadable patch's back in
    assert list(inspect.signature(ghost.calibration).parameters) == ["box", "m", "units"]
    ref = ghost.calibration(box, m)
    zoom = CameraState(fov=30.0)
    assert np.allclose(ghost.calibration(box, m).model3(), ref.model3())
    lo, hi = ghost.stage_box(box, m)
    pts = np.array([lo, hi, (lo + hi) / 2 + [30.0, 20.0, 0.0]])

    def ndc2(vp, q):
        c = np.c_[q, np.ones(len(q))] @ vp.T
        return c[:, :2] / c[:, 3:4]

    base, _ = ghost.through_eye(ghost.calibration(box, m), 1.6)
    zoomed, _ = ghost.through_eye(ghost.calibration(box, m), 1.6, zoom)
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
    vp, _ = ghost.through_eye(ghost.calibration(BOX, m, u), 1.5)
    a = ndc(vp, np.array([[100.0, 200.0, 0.0]]))[0]
    b = ndc(geo.eye_matrix(1.5, 1.0), np.array([[1.0, 0.0, 0.0]]))[0]
    assert a == pytest.approx(b)


def test_the_tracker_is_fitted_once_until_the_room_changes(monkeypatch):
    """`ghost.fitted` fits a tracker once and keeps the fit on it while
    its mode, the mirror, its box and its units stand — however many hands
    nodes, frames, eyes or outputs ask — and fits again when one moves."""
    fits = []
    real = ghost.calibration
    monkeypatch.setattr(ghost, "calibration", lambda *a: fits.append(a) or real(*a))
    src = tracker()
    m, a = ghost.fitted(src)
    for _ in range(3):
        assert ghost.fitted(src)[1] is a
    assert len(fits) == 1 and np.array_equal(m, ghost.basis("desktop"))
    ghost.fitted(src, True)                                     # the mirror
    src.units = hc.Units(mm=150.0, origin=(0.0, 200.0, 0.0), tilt=10.0)
    ghost.fitted(src, True)
    ghost.fitted(src, True)
    src.cfg = {**src.cfg, "mode": "screentop"}                  # another mode
    ghost.fitted(src, True)
    assert len(fits) == 4
    # the world's palms and the hands' placement read the same fit
    from hyperspace import app

    placed = app.placements(NS(nodes={"hands.1": ghost.GhostState()}), src, True)
    assert placed["hands.1"] is ghost.fitted(src, True)[1] and len(fits) == 4


def test_the_reference_eye_frames_the_padded_box_on_a_sixteen_by_nine_picture():
    """The hands draw through the shape's eye after the calibration
    (`through_eye`). From the box it frames the padded box on a 16:9 picture (`ghost.CAL_ASPECT`, the party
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
    ref, _ = ghost.through_eye(ghost.calibration(BOX, m), ghost.CAL_ASPECT)
    c = ndc(ref, corners)
    assert (np.abs(c[:, :2]) <= 1.0 + 1e-9).all() and (np.abs(c[:, 2]) < 1).all()
    assert np.abs(c[:, :2]).max() == pytest.approx(1.0, abs=1e-9)
    cal = ghost.calibration(BOX, m)
    for aspect in (16 / 9, 1.0, 9 / 16):
        vp, eye = ghost.through_eye(ghost.calibration(BOX, m), aspect)
        assert np.allclose(ghost.calibration(BOX, m).model3(), cal.model3())
        # the same world: on any landscape picture the box's height is the same
        if aspect >= 1.0:
            assert ndc(vp, corners)[:, 1] == pytest.approx(c[:, 1], abs=1e-9)
        assert ndc(vp, ((lo + hi) / 2)[None])[0, :2] == pytest.approx([0.0, 0.0], abs=1e-12)
        # the eye is above and behind the hands, tilted by ELEVATION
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
                        right.joints, right.widths)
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
def test_hands_in_the_scene_scale_with_the_shape_and_their_own_scene_keeps_its_size(ctx):
    """Drawn: widening the loadable patch's eye (47.6° →
    60°, out, so nothing leaves the frame) shrinks the shape, and the hands
    drawn in the scene shrink with it by the same ratio; the hands in a
    scene of their own with no camera wired (the reference eye) are the
    same picture, pixel for pixel, whatever the eye."""
    wide = 60.0
    ratio = math.tan(math.radians(geo.EYE_FOV) / 2) / math.tan(math.radians(wide) / 2)
    shape = [span(shot(ctx, _rig(ctx, None, hands=False), f)) for f in (geo.EYE_FOV, wide)]
    scene = [span(shot(ctx, _rig(ctx, IN_SCENE, shape=False), f))
             for f in (geo.EYE_FOV, wide)]
    for (w0, h0), (w1, h1) in (shape, scene):
        assert w1 / w0 == pytest.approx(ratio, rel=0.06)
        assert h1 / h0 == pytest.approx(ratio, rel=0.06)
    own = [shot(ctx, _rig(ctx, None, shape=False), f) for f in (geo.EYE_FOV, wide)]
    assert np.array_equal(own[0], own[1]) and span(own[0])[0] > 20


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
        gh.state.on = True
        gh.state.style, gh.state.material = G.STYLES.index("BONES"), mat
        gh.source = NS(skeleton=skel, cfg={"mode": "desktop"})
        px, _ = drawn_solid(ctx, gh, (320, 200), frames=3)
        assert (px[..., 3] > 0).sum() > 300, G.MATERIALS[mat]
        seen.append(px.tobytes())
    assert len(set(seen)) == len(G.MATERIALS)


@pytest.mark.slow
@pytest.mark.parametrize("style", range(1, 9))
def test_every_style_behaves_as_the_hands_in_every_state(ctx, style):
    """A style is drawn into the same hands' scene, so the
    eight states hold for it as for HANDS — 3 = 4 and 7 = 8, six pictures,
    the style alone on the ground in 5, bent by the effects in 2 and 6 —
    and with the guide on and a through pipeline the guide is its own
    picture, unbent: the same pixels over and through."""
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
    solid = guide_alpha(r) == 255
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
        gh.state.on = True
        gh.state.style = G.STYLES.index("MESH")
        gh.state.material = G.MATERIALS.index(name)
        gh.source = src
        _, d = drawn_solid(ctx, gh, (320, 200))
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
def test_one_settled_frame_draws_the_same_hands_into_every_scene_that_binds_it(ctx):
    """`settle` steps the hands once a frame and `draw_solid` draws what it
    settled into whatever framebuffer is bound — every scene that draws the
    hands gets the same bytes, the fades not stepped again — and draws no
    guide. With nothing settled (no hand), `draw_solid` says so and
    touches nothing."""
    def ground():
        fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)],
                              depth_attachment=ctx.depth_renderbuffer((W, H)))
        fbo.use()
        ctx.viewport = (0, 0, W, H)
        ctx.clear(0.1, 0.2, 0.3, 1.0, depth=1.0)
        return fbo

    def px(fbo):
        return np.frombuffer(fbo.read(components=4), dtype=np.uint8).copy()

    gh = Renderer(ctx).ghost_of("hands.1")
    gh.state.on, gh.source = True, tracker()
    for k in range(4):
        now = gh.settle(1.0 + k / 30, W / H)
    assert now is not None and gh.now is now
    first = ground()
    assert gh.draw_solid(now)
    want = px(first)
    assert not np.array_equal(want, px(ground()))                 # the hands drew
    for _ in range(2):
        got = ground()
        assert gh.draw_solid(gh.now)
        assert ctx.fbo is got and ctx.viewport == (0, 0, W, H)
        assert np.array_equal(px(got), want)
    assert gh.guide_tex is None                                  # the hands draw no guide
    gh.source = tracker({})                                      # no hand: nothing settled
    for k in range(20):
        gh.settle(2.0 + k / 30, W / H)
    assert gh.now is None
    empty = ground()
    assert not gh.draw_solid(gh.now)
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
        return frame(ctx, src=src, renderer=r, guide=1, tethers=tethers)

    gimbals, _ = shot_(False)
    tethered, r = shot_(True)
    diff = np.abs(tethered[..., :3].astype(int) - gimbals[..., :3]).sum(axis=2) > 30
    assert diff[:, : W // 4].sum() > 50 and diff[:, 3 * W // 4:].sum() > 20   # both edges
    assert tethered[..., 3].min() == 255 and r.ghost_of("hands.1").error == ""
    r2 = Renderer(ctx)
    r2.hands_router = router
    plain, _ = frame(ctx, src=src)
    no_guide, _ = frame(ctx, src=src, renderer=r2, tethers=True)     # no guide: no tethers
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
        out, _ = frame(ctx, src=src, guide=g)
        diff = np.abs(out[..., :3].astype(int) - plain[..., :3]).sum(axis=2) > 30
        assert diff.sum() > 300, G.GUIDES[g]
        assert out[..., 3].min() == 255


@pytest.mark.slow
def test_the_guide_is_a_picture_of_its_own_apart_from_the_hands(ctx):
    """In every style the hands drawn solid are the same bytes whatever the guide
    says, and the guide is its own picture (`draw_guide` into `guide_tex`),
    drawn behind the hands' depth for HANDS: where a palm hides an ON HAND
    gauge, the guide picture is empty. With the guide off there is no guide
    picture, and no style reads the guide: a pose's parts are the same with
    its guide rows or without."""
    poses, _, _ = guided_poses()
    for p in poses:
        assert p.guide[0] and p.guide[1]
        bare = G.HandPose(p.side, p.palm, p.normal, p.direction, p.width, p.joints, p.widths,
                          p.fade, p.colour)
        for fn in G.PARTS:
            assert repr(fn(p)) == repr(fn(bare))
    src = guided_src()

    def drawn(guide, style=0):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on, gh.state.style = True, style
        gh.source = src
        hands, _ = drawn_solid(ctx, gh)                         # faded fully in
        drew = gh.draw_guide((W, H), gh.now, G.GuideState(show=guide))
        rd = lambda t: np.frombuffer(t.read(), dtype=np.uint8).reshape(H, W, 4).astype(int)
        return gh, hands, (rd(gh.guide_tex) if drew else None)

    seen = set()
    for style in range(len(G.STYLES)):
        _, hands, none = drawn(0, style)
        assert none is None
        _, same, ro = drawn(2, style)
        assert np.array_equal(same, hands), G.STYLES[style]
        assert ro is not None and ro[..., 3].max() == 255
        seen.add(hands.tobytes())
    assert len(seen) == len(G.STYLES)                             # a different picture each

    _, hands_only, _ = drawn(0)
    gh, _, ro = drawn(2)
    # on the palm: partly hidden by it — where the hands are solid, little of the gauge shows
    solid_hands = hands_only[..., 3] == 255
    assert (ro[..., 3] == 255).sum() > 150
    assert ((ro[..., 3] > 0) & solid_hands).sum() < (ro[..., 3] > 0).sum()
    assert not gh.draw_guide((W, H), gh.now, G.GuideState(show=0))   # asked for nothing
    assert gh.guide_tex is None


@pytest.mark.slow
@pytest.mark.parametrize("guide", [1, 2], ids=["beside", "on hand"])
@pytest.mark.parametrize("style", ["HANDS", "BONES"])
def test_the_guide_is_drawn_plain_and_unbent_under_every_material_and_effect(
        ctx, style, guide):
    """The guide shows what the hands are sending, not part of the
    look: the hands take the material, the guide's own picture does not —
    under every material its pixels are the PLAIN ones while the hands
    change. Laid over the picture after the effects (the factory frame),
    the effects never bend it: its pixels are the same with the effects on
    as with none."""
    src = guided_src({"right": both(right="open")["right"]})
    seen = {}
    for mat in range(len(G.MATERIALS)):
        gh = Renderer(ctx).ghost_of("hands.1")
        gh.state.on = True
        gh.state.style, gh.state.material = G.STYLES.index(style), mat
        gh.source = src
        hands, _ = drawn_solid(ctx, gh)
        assert gh.draw_guide((W, H), gh.now, G.GuideState(show=guide))
        rd = lambda t: np.frombuffer(t.read(), dtype=np.uint8).reshape(H, W, 4).astype(int)
        seen[mat] = hands, rd(gh.guide_tex)
    plain_hands, plain_guide = seen[0]
    assert (plain_guide[..., 3] == 255).sum() > 150
    for mat in range(1, len(G.MATERIALS)):
        hands, guide_px = seen[mat]
        assert not np.array_equal(hands, plain_hands), G.MATERIALS[mat]   # the hands changed
        # where a glass palm hides an ON HAND gauge the guide picture is empty, so only the
        # pixels both draw are compared; a gauge beside the hand is never hidden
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

    r = make_rig(effects=("warp.1", "kaleido.1"), guide=guide)
    bent, = run(ctx, r, views(ctx, O.Switches()))
    solid = guide_alpha(r) == 255
    assert solid.sum() > 150
    r0 = make_rig(effects=(), guide=guide)
    plain, = run(ctx, r0, views(ctx, O.Switches()))
    assert np.array_equal(bent[solid], plain[solid])
    assert not np.array_equal(bent, plain)                    # the effects ran


@pytest.mark.slow
@pytest.mark.parametrize("src", ["off", "no hand", "hands switch off"])
def test_through_with_no_hand_showing_draws_the_same(ctx, src):
    S = O.Switches
    r = rig(ctx)
    sw = [S(), Thru()]
    if src == "off":
        r.ghost_of("hands.1").state.on = False
    elif src == "no hand":
        r.hands_tracker().skeleton = {}
    else:
        sw = [Shows(hands=False), Thru(hands=False)]
    a, b = run(ctx, r, wviews(ctx, r, *sw))
    assert np.array_equal(a, b), src
    assert r.ghost_of("hands.1").guide_tex is None, src


def test_a_reloaded_fit_is_fitted_again_at_once(monkeypatch):
    """The tracker's kept fit names the functions that made it: a reload of
    the ghost's module (a new `calibration`) fits again, nothing else moved."""
    src = tracker()
    _, a = ghost.fitted(src)
    real = ghost.calibration
    monkeypatch.setattr(ghost, "calibration", lambda *x: real(*x))
    _, b = ghost.fitted(src)
    assert b is not a and np.allclose(b.model3(), a.model3())


def test_level_drawn_hands_turns_the_drawn_hands_by_the_rooms_levelling_only_while_on():
    """The tracker's **Level drawn hands**: off, the drawn hands are as the
    sensor sees them, whatever the room's levelling; on, the fit is that
    levelling after the mode's basis — the room lanes' own frame — and
    flipping it back fits again."""
    src = tracker()
    c, s = math.cos(math.radians(12.0)), math.sin(math.radians(12.0))
    src.level = ((c, -s, 0.0), (s, c, 0.0), (0.0, 0.0, 1.0))     # a sensor rolled 12°
    src.settings = hc.HandSettings()
    plain_m, plain = ghost.fitted(src)
    assert np.array_equal(plain_m, ghost.basis("desktop"))
    src.settings.level_drawn = True
    m, cal = ghost.fitted(src)
    assert np.allclose(m, np.asarray(src.level) @ ghost.basis("desktop"))
    assert np.allclose(m, np.asarray(room.frame("desktop", src.level)))
    assert cal is not plain
    src.level = None                                # no levelling: nothing to turn by
    assert np.array_equal(ghost.fitted(src)[0], ghost.basis("desktop"))


def test_level_drawn_hands_is_the_trackers_switch_and_off_by_default():
    reg = Registry()
    settings = hc.HandSettings()
    hc.register(reg, settings)
    p = reg["hands.level_drawn"]
    assert p.value is False and not p.modulatable and p.group == hc.GROUP
    p.set(True)
    assert settings.level_drawn is True
