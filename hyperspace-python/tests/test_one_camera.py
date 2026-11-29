"""Plan 43 C2 — one orbit camera (the owner, 2026-11-02; register rows 555,
572–576): the eye (`eye.fov`, `eye.distance`) is the loadable patch's beside
`camera.*`, modulatable; every save is `hyperspace.preset/9` and records
the spin's pose (`pose`, `view.body` folded in), which a load sets; an old
loadable patch takes the eye its old show held; the hands' calibration is fitted
to the rig's reference eye, so hands drawn in the scene scale with the
shape and a hands layer keeps its size; the migration tool moves a
library (the retaper first, a backup, the shows' eye kept as
``.bak-v2-eye``).

Every library here is a scratch one under tmp_path; nothing reads or
writes ~/Hyperspace (conftest's HYPERSPACE_HOME)."""

from __future__ import annotations

import importlib.util
import json
import math
import os
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from test_loadable import boot

from hyperspace import geometry as G
from hyperspace import ghost, graphmigrate, graphview, headless, loadable
from hyperspace import library as L
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.learn import Learn
from hyperspace.params import (
    PATCH_GROUPS,
    PLANES,
    POSE_IDS,
    SHARED_META_GROUPS,
    build_registry,
    part_of,
)
from hyperspace.routing import Bindings
from hyperspace.view import ViewState

ROOT = Path(__file__).resolve().parents[1]
OLD_PATCH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash.json"
EYE = {"eye.fov": 30.0, "eye.distance": 5.0}
CAMERA_AT = [40, 50]


def old_show(**extra) -> dict:
    """A show from before C2 (`hyperspace.project/2`): the eye in its
    meta controller, the camera node's GRAPH position in its layout."""
    return {"schema": L.PROJECT_V2, "name": "rig", "bank": [None] * 8,
            "session": {"tempo.bpm": 128.0, **EYE},
            "layout": {"render:camera": CAMERA_AT, "device:apc40": [1, 2]}, **extra}


def _write(path: Path, doc: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, indent=1) + "\n")
    return path


# ---------------------------------------------------------------- the params


def test_the_eye_is_the_looks_and_the_pose_is_no_base(tmp_path):
    """Row 555: the eye leaves the meta controller for the patch part, ids
    kept; the pose's ids are the six phases, which stay `persist=False` —
    no base, so no undo step and no dirty dot as the turn moves."""
    assert "eye" in PATCH_GROUPS and "eye" not in SHARED_META_GROUPS
    assert POSE_IDS == tuple(f"rot.phase.{n}" for n in PLANES)
    rig = boot(tmp_path)
    snap = rig.reg.snapshot(part="patch")
    for pid in POSE_IDS:
        p = rig.reg[pid]
        assert not p.persist and pid not in snap and part_of(p) == "patch"
    assert {"eye.fov", "eye.distance"} <= set(snap)


# ---------------------------------------------------------------- the pose


def test_pose_angles_reads_back_any_turn():
    """`geometry.pose_angles` is `rot_matrix`'s inverse on SO(4): any six
    angles, and any rotation at all (a body is no product of six angles
    by construction), read back to the same matrix."""
    rng = np.random.default_rng(43)
    for _ in range(300):
        R = G.rot_matrix(rng.uniform(-math.pi, math.pi, 6))
        assert np.allclose(G.rot_matrix(G.pose_angles(R)), R, atol=1e-12)
    for _ in range(300):
        q, r = np.linalg.qr(rng.normal(size=(4, 4)))
        q = q @ np.diag(np.sign(np.diag(r)))
        if np.linalg.det(q) < 0:
            q[:, 0] *= -1
        assert np.allclose(G.rot_matrix(G.pose_angles(q)), q, atol=1e-12)
    assert G.pose_angles(np.eye(4)) == [0.0] * 6
    assert all(math.copysign(1.0, a) > 0 for a in G.pose_angles(np.eye(4)))   # no −0.0


@pytest.mark.parametrize("three_d", [False, True])
def test_a_saved_pose_draws_the_same_shape_whichever_way_the_switch_stands(three_d):
    """`ViewState.pose` folds `body` into six angles; `set_pose` lands them
    with no body and the switch not holding — the shape is drawn where it
    was both before the next `integrate` and after it (the switch then
    folds a fresh body), for 4D shapes and 3D ones."""
    four = [i for i in range(len(G.SHAPES)) if not G.is_3d(i)][:3]
    three = [i for i in range(len(G.SHAPES)) if G.is_3d(i)][:2]
    rng = np.random.default_rng(7)
    for i in four + three:
        v = ViewState(shape=i, ang=list(rng.uniform(-3, 3, 6)), planes=[True] * 6)
        v.integrate(0.3)
        v.three_d = three_d
        v.integrate(0.5)
        v.integrate(0.2)
        want = G.shape_view(i, v.ang, 0.1, 0.2, flat=v.held, body=v.body)[:2]
        pose = v.pose()
        assert all(-math.pi <= a <= math.pi for a in pose)
        w = ViewState(shape=i, three_d=three_d)
        w.set_pose(pose)
        assert w.body is None and not w.held
        got = G.shape_view(i, w.ang, 0.1, 0.2, flat=w.held, body=w.body)[:2]
        assert all(np.allclose(a, b, atol=1e-9) for a, b in zip(got, want)), i
        w.playing = False
        w.integrate(0.0)
        assert w.held == three_d
        got = G.shape_view(i, w.ang, 0.1, 0.2, flat=w.held, body=w.body)[:2]
        assert all(np.allclose(a, b, atol=1e-9) for a, b in zip(got, want)), i


# ---------------------------------------------------------------- old files


def test_the_shows_mark_carries_its_old_eye(tmp_path):
    home = tmp_path / "lib"
    _write(home / "projects" / "rig.hyp.json", old_show())
    rig = boot(home, show="rig")
    pr = rig.lib.install
    mark = pr.mark()
    pr.old_eye, pr.camera_at = {}, None
    pr.remark(mark)
    assert pr.old_eye == EYE and pr.camera_at == CAMERA_AT


def test_show_without_eye_is_pure():
    doc = old_show()
    out = L.show_without_eye(doc)
    assert out["session"] == {"tempo.bpm": 128.0} and out["layout"] == {"device:apc40": [1, 2]}
    assert doc["session"]["eye.fov"] == 30.0                    # untouched
    assert L.show_without_eye(out) is None
    only = L.show_without_eye({**doc, "layout": {"render:eye": [3, 4]}})
    assert "layout" not in only


# ---------------------------------------------------------------- the eye: modulatable, on GRAPH, held


def test_a_hand_axis_learns_onto_the_eye_and_breathes_the_framing(tmp_path):
    """Row 574 (row 182 overturned): Learn and the referee accept a
    performer on the eye; a lane's offset rides on the base, in the fov's
    own linear range (its taper unchanged, review 4)."""
    chain = Analyzer(Analyser())
    view = ViewState()
    reg = build_registry(view, Control(chain), NS(chain=chain), L.Library(tmp_path).install)
    table = Bindings.load(tmp_path / "bindings.json", legacy_midi=None)
    lrn = Learn(reg, table)
    for pid, axis in (("eye.fov", "hand:right.y"), ("eye.distance", "hand:left.y")):
        lrn.arm(pid, axis.partition(".")[0])
        lrn.learn_source(axis)
        assert not lrn.refused and table.owner(pid).source == axis, (pid, lrn.last)
    p = reg["eye.fov"]
    base = p.base
    p.modulate(0.1)
    p.apply()
    assert view.eye_fov == pytest.approx(base + 0.1 * (p.hi - p.lo), rel=1e-6)
    assert p.base == pytest.approx(base)
    p.apply()                                                    # let go: the base back
    assert view.eye_fov == pytest.approx(base)


def test_a_layer_is_in_the_world_only_when_laid_depth_aware():
    """Review 2.1: `HandsLayer.in_world` — laid depth-aware at an output
    (`laid` "depth") or by a depth composite (`depth_laid`, set by the
    build) — and nothing else."""
    from hyperspace.graph import HandsLayer
    layer = HandsLayer("hands.layer")
    assert not layer.in_world
    for laid in ("over", "add"):
        layer.laid = laid
        assert not layer.in_world
    layer.laid = "depth"
    assert layer.in_world
    other = HandsLayer("hands.2.layer")
    other.depth_laid = True
    assert other.in_world


def test_a_fresh_hands_layer_has_its_downstream():
    """Review 3.2: `HandsLayer.__init__` sets `downstream` (the effects
    reading it, `_Build._split`) — the `in_world` property sits after it."""
    from hyperspace.graph import HandsLayer
    layer = HandsLayer("hands.layer")
    assert layer.downstream == () and layer.readout == "downstream"
    assert layer.depth_laid is False and not layer.in_world


def test_the_layer_behind_a_picture_is_found_through_every_pass():
    """Review 3.3: one walk (`graph.layers_behind`) for how a layer is laid
    on at an output and for which layer a depth composite lays — through
    an effect, a resize, a switch's inputs and a delay's write — so a
    layer behind a resize laid depth-aware is marked in the world too."""
    from hyperspace import graph as gr
    layer = gr.HandsLayer("hands.layer")
    layer.laid = "depth"
    resized = gr.ResizeNode("resize", image=layer)
    assert gr.layers_behind(resized) == [layer]
    assert gr._laid_of(resized) == "depth"
    warped = gr.Effect("warp", image=resized)
    assert gr.layers_behind(warped) == [layer]
    other = gr.HandsLayer("hands.2.layer")
    switch = gr.SwitchNode("switch", in1=warped, in3=other)
    assert gr.layers_behind(switch) == [layer, other]
    write = gr.DelayWrite("delay#write", "delay", image=switch)
    read = gr.Delay("delay")
    assert gr.layers_behind(read) == []                        # (no write map: unknown)
    assert gr.layers_behind(read, {"delay": write}) == [layer, other]
    assert gr.layers_behind(gr.ResizeNode("r2", image=None)) == []
    loop = gr.ResizeNode("loop")                                 # a cycle ends
    loop.inputs["image"] = loop
    assert gr.layers_behind(loop) == []


def test_one_reader_of_a_shows_camera_and_its_backup_is_remembered(tmp_path):
    """Reviews 3.4 and 3.5: `library.show_eye` is the one reader of what a
    show kept of the camera (`kept_eye` reads the backups with it,
    `headless.show_seed` builds its seed with it); `kept_eye` remembers what
    it found per show file and folder state — a copy rewritten in place is
    not read again — and looks again once the folder changes."""
    assert L.show_eye(old_show()) == (EYE, CAMERA_AT)
    assert L.show_eye({"layout": {"render:eye": [3, 4]}}) == ({}, [3, 4])
    assert L.show_eye(None) == ({}, None)
    assert headless.show_seed({"session": {}}, EYE, CAMERA_AT)["session"] == EYE
    show = _write(tmp_path / "projects" / "rig.hyp.json", {"session": {}})
    assert L.kept_eye(show) == ({}, None)
    bak = _write(tmp_path / "projects" / "rig.hyp.json.bak-v2-eye", old_show())
    assert L.kept_eye(show) == (EYE, CAMERA_AT)               # (a new file: looked again)
    mtime = bak.parent.stat().st_mtime_ns
    bak.write_text("not json")                                 # in place: the folder stands
    os.utime(bak.parent, ns=(mtime, mtime))
    assert L.kept_eye(show) == (EYE, CAMERA_AT)               # remembered, not re-read
    bak.unlink()
    assert L.kept_eye(show) == ({}, None)


def test_nine_leaves_values_that_are_no_map_to_the_load():
    """Review 3.7: a `values` that is no map is left as it is (the load's
    own reading refuses or reads it); a non-number eye is never written."""
    odd = {"schema": "hyperspace.preset/7", "values": ["not", "a", "map"]}
    assert graphmigrate.nine(odd, EYE)["values"] == ["not", "a", "map"]
    out = graphmigrate.nine({"schema": "hyperspace.preset/7", "values": {}},
                            {"eye.fov": "wide", "eye.distance": 5.0, "tempo.bpm": 1.0})
    assert out["values"] == {"eye.distance": 5.0}


def test_the_camera_node_is_the_looks():
    """GRAPH: the camera is no fixture node any more — its position is the
    loadable patch's and its refusal says it is the look's one camera."""
    assert "camera" not in graphview.FIXTURE_KINDS and "camera" in graphview.ALWAYS_KINDS
    cam = graphview.VNode("render:camera", "render", "Camera")
    assert graphview.home(cam) == graphview.PATCH_SECTION
    got, why = graphview.spec_name("render:camera")
    assert got is None and why == graphview.CAMERA_KEPT.format(label="Camera")


def test_the_hands_calibration_is_the_meta_reference_eye():
    """Row 575, no GL: the box is fitted into the world against the rig's
    reference eye whatever the loadable patch's; through a zoomed eye the hands'
    picture scales about the centre as the shape's does (the scene's
    camera), and the reference eye's picture — a layer's — does not move."""
    import inspect
    m, box = ghost.basis("desktop"), ghost.box_of(None)
    # no argument takes an eye: nobody can pass the loadable patch's back in
    assert list(inspect.signature(ghost.calibration).parameters) == ["box", "m", "units"]
    ref = ghost.calibration(box, m)
    cal_zoomed = ghost.through_eye(ref, m, 1.6, 30.0)
    assert np.allclose(cal_zoomed[0], ghost.shared_camera(box, m, 1.6, fov=30.0)[0])
    lo, hi = ghost.stage_box(box, m)
    pts = np.array([lo, hi, (lo + hi) / 2 + [30.0, 20.0, 0.0]])

    def ndc(vp, q):
        c = np.c_[q, np.ones(len(q))] @ vp.T
        return c[:, :2] / c[:, 3:4]

    base, _ = ghost.shared_camera(box, m, 1.6)
    zoomed, _ = ghost.shared_camera(box, m, 1.6, fov=30.0)
    ratio = math.tan(math.radians(G.EYE_FOV) / 2) / math.tan(math.radians(30.0) / 2)
    assert ndc(zoomed, pts) == pytest.approx(ndc(base, pts) * ratio)
    # the shape's points through the same two eyes scale by the same ratio
    world = np.array([[1.0, 0.0, 0.0, 1.0], [0.0, -0.7, 0.0, 1.0]])
    a = world @ G.eye_matrix(1.6, 1.0).T
    b = world @ G.eye_matrix(1.6, 1.0, 30.0).T
    assert b[:, :2] / b[:, 3:] == pytest.approx(a[:, :2] / a[:, 3:] * ratio)


def test_the_ghost_fits_its_calibration_once_until_the_meta_changes(monkeypatch):
    """Review 7: `Ghost.calibrated` fits once and keeps it while the box,
    the basis and the units stand — whatever the eye or the output's shape
    — and fits again when one of them moves."""
    from hyperspace.hands import core as hc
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


# ---------------------------------------------------------------- the migration tool


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def same_picture(path, *, library=None, show=None):
    return ["x"] * 8, []


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


# ---------------------------------------------------------------- the hands, drawn (GL)


def _shot(ctx, r, eye_fov):
    """Four frames of `draw_outputs` with the eye at `eye_fov`: output 1."""
    from test_outputs import H, W, px, scene_view, views

    from hyperspace import outputs as O
    s = scene_view()
    s.lines, s.bright = True, 1.6
    if getattr(r, "_no_shape", False):
        s.instances = 0
    s.eye_fov = eye_fov
    vs = views(ctx, O.Switches())
    for k in range(4):
        s.ang = [a + 0.05 for a in s.ang]
        r.draw_outputs(s, W, H, 1.0, vs, t_now=2.0 + k / 30)
    assert ctx.error == "GL_NO_ERROR"
    return px(ctx, vs[0].target)


def _span(pic) -> tuple[int, int]:
    """The width and height of what was drawn over the black ground."""
    ys, xs = np.nonzero(np.abs(pic[..., :3]).sum(axis=2) > 0)
    assert len(xs) > 50
    return int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)


def test_hands_in_the_scene_scale_with_the_shape_and_a_layer_keeps_its_size(ctx):
    """Row 575 / hand check 433, drawn: widening the loadable patch's eye (47.6° →
    60°, out, so nothing leaves the frame) shrinks the shape, and the hands
    drawn in the scene shrink with it by the same ratio; the hands drawn
    as a layer are the same picture, pixel for pixel, whatever the eye."""
    from test_hands_node import _rig

    from hyperspace.graph import Wiring
    wide = 60.0
    ratio = math.tan(math.radians(G.EYE_FOV) / 2) / math.tan(math.radians(wide) / 2)
    shape = [_span(_shot(ctx, _rig(ctx, None, hands=False), f)) for f in (G.EYE_FOV, wide)]
    scene = [_span(_shot(ctx, _rig(ctx, Wiring(hands="scene"), shape=False), f))
             for f in (G.EYE_FOV, wide)]
    for (w0, h0), (w1, h1) in (shape, scene):
        assert w1 / w0 == pytest.approx(ratio, rel=0.06)
        assert h1 / h0 == pytest.approx(ratio, rel=0.06)
    layer = [_shot(ctx, _rig(ctx, None, shape=False), f) for f in (G.EYE_FOV, wide)]
    assert np.array_equal(layer[0], layer[1]) and _span(layer[0])[0] > 20


def test_a_layer_laid_depth_aware_is_in_the_world_through_the_loadables_eye(ctx):
    """Review 2.1 (the ruling): a hands layer laid depth-aware compares its
    depth with the scene's, so it is drawn through the scene's eye — it
    scales with the shape as the eye widens, and behind the shape at a
    non-default eye the texels it hides show the picture under them
    exactly (one projection for both depths). Laid plain over it keeps the
    reference eye (the test above)."""
    from test_hands_node import BEHIND, _rig

    from hyperspace.graph import Wiring
    wide = 60.0
    ratio = math.tan(math.radians(G.EYE_FOV) / 2) / math.tan(math.radians(wide) / 2)
    alone = [_span(_shot(ctx, _rig(ctx, Wiring(blend="depth"), shape=False), f))
             for f in (G.EYE_FOV, wide)]
    (w0, h0), (w1, h1) = alone
    assert w1 / w0 == pytest.approx(ratio, rel=0.06) and h1 / h0 == pytest.approx(ratio, rel=0.06)
    depth = _shot(ctx, _rig(ctx, Wiring(blend="depth"), BEHIND), wide)
    over = _shot(ctx, _rig(ctx, Wiring(hands="scene"), BEHIND), wide)   # (in the scene)
    bare = _shot(ctx, _rig(ctx, None, BEHIND, hands=False), wide)
    hidden = np.abs(depth - bare).sum(axis=2) == 0
    drawn = np.abs(over - bare).sum(axis=2) > 0                          # where hands fall
    assert (hidden & drawn).sum() > 50   # behind the shape, hidden where the shape is nearer


# ---------------------------------------------------------------- review fixes


@pytest.mark.parametrize("plane", range(6))
def test_a_loaded_pose_turns_on_as_the_saved_shape_did(plane):
    """Review 3.1: an angle past π/2 on any plane (cos < 0) saves as that
    plane's own fold, not another Euler branch of the same matrix — so
    after a load the integrator turns every plane the way it turned:
    save → load → one frame draws what the unloaded shape draws a frame on."""
    shape = next(i for i in range(len(G.SHAPES)) if not G.is_3d(i) and not G.SHAPES[i].layers)
    ang = [0.1] * 6
    ang[plane] = 2.0
    v = ViewState(shape=shape, ang=list(ang), planes=[True] * 6)
    w = ViewState(shape=shape, planes=[True] * 6)
    w.set_pose([loadable.pose_angle(a) for a in v.pose()])
    assert w.ang == pytest.approx(ang, abs=1e-6)
    for s in (v, w):
        s.integrate(0.25)
    a = G.shape_view(shape, v.ang, 0.0, 0.0, flat=v.held, body=v.body)[:2]
    b = G.shape_view(shape, w.ang, 0.0, 0.0, flat=w.held, body=w.body)[:2]
    assert all(np.allclose(x, y, atol=1e-2) for x, y in zip(a, b))


def test_an_old_show_with_the_camera_under_its_old_id_and_no_eye(tmp_path):
    """Reviews 2 and 3: a show whose layout holds the camera under the old
    canvas id (`render:eye`) and whose meta controller holds no eye — the position
    is the old loadable patches' (`camera_at`), never the show's; its write drops it
    and keeps the file first as ``.bak-v2-eye``."""
    home = tmp_path / "lib"
    show = _write(home / "projects" / "rig.hyp.json",
                  {**old_show(), "session": {"tempo.bpm": 128.0},
                   "layout": {"render:eye": [7, 8], "device:apc40": [1, 2]}})
    before = show.read_bytes()
    rig = boot(home, show="rig")
    pr = rig.lib.install
    assert pr.camera_at == [7, 8] and pr.old_eye == {}
    assert not any(k in pr.layout for k in graphmigrate.CAMERA_NODES)
    assert L.show_without_eye(json.loads(before)) is not None
    pr.save()
    doc = json.loads(show.read_text())
    assert doc["layout"] == {"device:apc40": [1, 2]}
    assert (home / "projects" / "rig.hyp.json.bak-v2-eye").read_bytes() == before
    assert headless.show_seed(json.loads(before)) == {
        "schema": L.PROJECT_V2, "name": headless.SEED_SHOW, "session": {},
        "layout": {"render:camera": [7, 8]}}


