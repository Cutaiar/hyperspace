"""A dive saved, loaded, undone and crossed in and out; the fractal controls as
the look's own.

The app's own steps, once a frame, in its order: `app._space` (in or out),
`app._reroot`, the world's step, `app._fly` (the flight folded into the view).
What is drawn is read as the renderer composes it: the walk's points through
`geometry.posed_model` with `shapeframe.drawn_offset`."""

from __future__ import annotations

import json
from types import SimpleNamespace

import numpy as np
import pytest
from support.loadable import boot as boot_patch
from support.loadable import put
from support.turns import turned
from support.undo import DT, frames, settle
from support.undo import boot as boot_deck

from hyperspace import app, fractal, geometry, grip, shapeframe
from hyperspace import world as W
from hyperspace.loadable import shape_state
from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of

WD, HT = 960, 540

OFFSETS = {
    "turned": W.Pose.turn3(W.qexp([0.3, 0.9, -0.2])),
    "turned and moved in depth": W.Pose.turn3(W.qexp([0.2, 0.5, -0.3]), (0.2, -0.1, 0.3)),
}


def _deck(shape: ShapeState) -> ViewState:
    """A deck whose shape is `shape`."""
    return ViewState(nodes={SHAPE: shape})


def _host(name: str, pose=None, **kw) -> SimpleNamespace:
    s = ShapeState.at(form=geometry.shape_index(name), yaw=0.4, pitch=0.25, pan=[0.04, -0.03])
    s.ang = [0.3, 0.7, 1.1, 0.2, 0.0, 0.1]
    for k, v in turned(kw).items():
        setattr(s, k, v)
    wd = W.World.default()
    wd.sync({"shape.1": W.Pose()})
    if pose is not None:
        wd.objects["shape.1"].offset = pose
    wd.box = (2.9, 1.65, 1.0)                     # a 16:9 output through the default eye
    wd.sync({"shape.1": s.pose})
    return SimpleNamespace(view=_deck(s), world=wd)


def _drawn_off(h):
    return shapeframe.drawn_offset(shape_of(h.view), h.world, "shape.1")


def _drawn(h, x_top) -> np.ndarray:
    """Where points of the shape (its top frame) are drawn now."""
    s = shape_of(h.view)
    spec = fractal.spec_of(s.form)
    r = spec.ratio
    x = np.array(x_top, dtype=np.float64)
    for k in s.dive.path:
        x = (x - (1.0 - r) * spec.centres[k]) / r
    off = _drawn_off(h)
    P, _, _, _ = fractal.walk(spec, s, WD, HT, off).place(x)
    m = geometry.posed_model(s.pose, off)
    return P @ m[:3, :3].T + m[:3, 3]


def _world_frame(h) -> None:
    """The app's fractal steps of one frame, the world's step left out (no
    physics: nothing moves the offset but a crossing)."""
    app._space(h, None)
    app._reroot(h, None)
    if h.world.objects["shape.1"].bounded:
        h.world.sync({"shape.1": shape_of(h.view).pose})
    app._fly(h, None)


def _points(seed=3):
    rng = np.random.default_rng(seed)
    return np.c_[rng.uniform(-0.4, 0.4, (5, 3)), np.zeros(5)]


def _field(world, oid, y):
    """The velocity of drawn points y under the body's motion: in the home's
    frame, turned and scaled into the world (object), or the world's (space)."""
    obj, b = world.objects[oid], world.bodies[oid]
    w = b.spin_l
    if obj.bounded:
        r = W.rot3(obj.home.ql)
        c = obj.home.apply(obj.offset.position)[:3]
        return np.cross(r @ w, y - c) + obj.home.scale * (r @ b.velocity[:3])
    return np.cross(w, y - obj.offset.position[:3]) + b.velocity[:3]


def _flown(h):
    """Inside, flown a little: the flight's baseline away from the identity."""
    shape_of(h.view).zoom = 3.0
    _world_frame(h)
    assert shape_of(h.view).dive.inside
    app._fly(h, None)
    h.world.objects["shape.1"].offset = W.Pose.turn3(W.qexp([0.1, 0.3, 0.0]), (0.2, 0.0, 0.1))
    app._fly(h, None)


def _dive_somewhere(rig, name="Sierpinski tetrahedron"):
    reg, view = rig.reg, rig.view
    reg["shape.1.form"].set(geometry.shape_index(name))
    shape_of(view).dive.reset()
    shape_of(view).zoom = 1.3
    for _ in range(50):
        shape_of(view).zoom *= 1.12
        app._space(SimpleNamespace(view=view, world=None), None)
        fractal.step(shape_of(view), reg, shapeframe.drawn_offset(shape_of(view)), sid="shape.1")
    for axis, v in zip("xyz", (0.1, 0.3, -0.2), strict=True):
        reg[f"shape.1.orientation.{axis}"].set(v)
    shape_of(view).dive_turn = W.rot3(W.qexp([0.2, -0.1, 0.05]))
    shape_of(view).dive.shift = np.array([0.1, -0.05, 0.2])
    assert shape_of(view).dive.inside and len(shape_of(view).dive.path) >= 4


def _cells(**kw) -> int:
    s = ShapeState.at(form=geometry.shape_index("Menger sponge"), yaw=0.45, pitch=0.3)
    for k, v in turned(kw).items():
        setattr(s, k, v)
    s.zoom = 2.5
    wk = fractal.walk(fractal.spec_of(s.form), s, WD, HT)
    return len(wk.line_s)


def _view(name: str, spin: bool = False, **kw) -> ShapeState:
    s = ShapeState.at(form=geometry.shape_index(name), yaw=0.45, pitch=0.3, zoom=1.3)
    s.ang = [0.3, 0.7, 1.1, 0.2, 0.0, 0.1]
    s.playing = spin
    for k, v in kw.items():
        setattr(s, k, v)
    return s


def _p(s) -> np.ndarray:
    return fractal.place(s)


def _frame(s, dt: float) -> None:
    """A frame as the app runs it, with no world: the turn, the crossing, the
    dive and the re-root."""
    s.integrate(dt)
    app._space(SimpleNamespace(view=_deck(s), world=None), None)
    s.reroot(None, None, dt)


def _diving(name: str = "Menger sponge", frames: int = 60, rate: float = 1.0) -> ShapeState:
    s = _view(name, frac_dive=rate)
    for _ in range(frames):
        _frame(s, 0.1)
    assert s.dive.path
    return s


def _turn(R: np.ndarray, u=(0.0, 0.0, 0.0)) -> np.ndarray:
    F = np.eye(4)
    F[:3, :3], F[:3, 3] = R, u
    return F


def _off_air(s, dt: float = 0.1) -> None:
    """A frame of a deck off air: no crossing (`app._space`), the re-root only."""
    s.integrate(dt)
    s.reroot(None, None, dt)


def _undoboot_patch(tmp_path):
    r = boot_deck(tmp_path / "home")
    r.reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    shape_of(r.view).dive.reset()
    settle(r)
    return r


def _run(r, n: int) -> None:
    """`n` frames in app.frame's order, the dive's step last."""
    for _ in range(n):
        frames(r)
        app._space(SimpleNamespace(view=r.view, world=None), r.reg)
        shape_of(r.view).reroot(r.reg, None, DT, sid="shape.1")


def test_a_camera_an_undo_restores_is_taken_as_it_is():
    """An undo or redo writes zoom and pan back together; the deck's restore
    (`deck._unseen`) has the dive take them as they are on the next step, not
    as a zoom about the middle since the view it last saw."""
    from hyperspace import deck
    s = _view("Menger sponge", frac_dive=1.0)
    for _ in range(35):
        _frame(s, 0.1)
    s.frac_dive = 0.0
    _frame(s, 0.1)
    zoom, pan, path = s.zoom, list(s.pan), list(s.dive.path)
    s.zoom *= 1.05                                   # a gesture, within the cell
    _frame(s, 1 / 60)
    assert s.dive.path == path and s.pan != pan
    s.zoom, s.pan = zoom, list(pan)                  # the undo's restore
    deck._unseen(s)
    _frame(s, 1 / 60)
    assert (s.zoom, s.pan, s.dive.path) == (zoom, pan, path)


def test_a_crossing_keeps_the_body_moving_as_it_was():
    """In and out again, a coasting body's drawn velocity field is what it
    was: the same rigid motion, taken about another point."""
    h = _host("Sierpinski tetrahedron", OFFSETS["turned and moved in depth"])
    b = h.world.body("shape.1", W.Body(boxed=True))
    b.velocity = np.array([0.3, -0.1, 0.05, 0.0])
    b.spin3([0.2, -0.4, 0.1])
    y = np.array([[0.4, 0.1, -0.2], [-1.0, 0.7, 0.3]])
    want = _field(h.world, "shape.1", y)
    shape_of(h.view).zoom = 2.5
    h.world.sync({"shape.1": shape_of(h.view).pose})
    want = _field(h.world, "shape.1", y)
    _world_frame(h)
    assert shape_of(h.view).dive.inside and not b.boxed and np.allclose(b.inertia, np.eye(3))
    assert np.allclose(_field(h.world, "shape.1", y), want)
    shape_of(h.view).zoom = 1.0
    shape_of(h.view).dive.last = 1.0              # (no ease home this frame: the crossing alone)
    _world_frame(h)
    assert not shape_of(h.view).dive.inside
    assert np.allclose(_field(h.world, "shape.1", y), want)


def test_a_deck_switch_and_back_moves_nothing():
    """The other deck on air turns the world's shape back into an object;
    this deck back on air takes the space again — and its next fold reads
    the rewritten flight afresh."""
    h = _host("Menger sponge", OFFSETS["turned"])
    _flown(h)
    X = _points()
    before = _drawn(h, X)
    other = SimpleNamespace(view=_deck(ShapeState(form=3)), world=h.world)
    app._space(other, None)                          # the other deck on air
    assert h.world.objects["shape.1"].bounded
    _world_frame(h)                                         # back
    assert not h.world.objects["shape.1"].bounded
    app._fly(h, None)
    assert np.allclose(_drawn(h, X), before, atol=1e-12)


@pytest.mark.slow
@pytest.mark.parametrize("case", ["saved inside", "made off air", "at the top", "from before"])
def test_a_dive_round_trips_through_a_loadable_patch(tmp_path, case):
    """Saved inside, a loadable patch keeps the dive (`dive`) and a load puts
    the view back where it was: path, depth, turn, room placement. A dive made
    off air (a path and no `inside`) is saved all the same; a patch at the top
    writes no dive; a file with no `dive` loads at the top of its fractal."""
    rig = boot_patch(tmp_path)
    if case == "saved inside":
        _dive_somewhere(rig)
        d = shape_of(rig.view).dive
        s = shape_of(rig.view)
        kept = (list(d.path), s.depth, float(s.pose.position[3]), list(s.orientation),
                d.shift.copy(), s.dive_turn.copy())
        zoom, pan = shape_of(rig.view).zoom, list(shape_of(rig.view).pan)
        path = rig.loaded_patch.save_as("Deep")
        doc = json.loads(path.read_text())
        dive = shape_state(doc)["dive"]
        assert dive["shape"] == "Sierpinski tetrahedron" and dive["path"] == kept[0]
        rig.reg["shape.1.reset"].fire()
        assert not shape_of(rig.view).dive.inside
        rig.loaded_patch.load("Deep")
        d = shape_of(rig.view).dive
        s = shape_of(rig.view)
        assert d.inside and d.path == kept[0]
        assert (s.depth, float(s.pose.position[3])) == pytest.approx(kept[1:3])
        assert np.allclose(s.orientation, kept[3]) and np.allclose(d.shift, kept[4])
        assert np.allclose(s.dive_turn, kept[5])
        assert shape_of(rig.view).zoom == pytest.approx(zoom) and shape_of(rig.view).pan == pytest.approx(pan)
    elif case == "made off air":
        reg, view = rig.reg, rig.view
        reg["shape.1.form"].set(geometry.shape_index("Sierpinski tetrahedron"))
        shape_of(view).zoom = 1.3
        for _ in range(60):                          # the off-air road: the re-root alone
            shape_of(view).zoom *= 1.1
            shape_of(view).reroot(reg, sid="shape.1")
        assert shape_of(view).dive.path and not shape_of(view).dive.inside
        doc = json.loads(rig.loaded_patch.save_as("Off air").read_text())
        assert shape_state(doc)["dive"]["path"] == shape_of(view).dive.path
        path = list(shape_of(view).dive.path)
        rig.reg["shape.1.reset"].fire()
        rig.loaded_patch.load("Off air")
        assert shape_of(rig.view).dive.path == path
    elif case == "at the top":
        rig.reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
        doc = json.loads(rig.loaded_patch.save_as("Top").read_text())
        assert "dive" not in shape_state(doc)
    else:
        _dive_somewhere(rig)
        put(rig.home, "Old", values={"shape.1.form": geometry.shape_index("Sierpinski tetrahedron"),
                                     "shape.1.scale": 1.2})
        rig.loaded_patch.load("Old")
        d = shape_of(rig.view).dive
        assert not d.inside and d.path == [] and shape_of(rig.view).pose.position[3] == 0.0


def test_a_dive_saved_under_a_route_holding_another_fractal_comes_back(tmp_path):
    """The file names the shape's base, the dive the fractal drawn (a route
    holding it): reloaded with the route still holding, the dive lands."""
    rig = boot_patch(tmp_path)
    p = rig.reg["shape.1.form"]
    menger = geometry.shape_index("Menger sponge")
    p.set(menger)
    p.modulate(0.0)
    p.apply()                                       # a route holds the Menger sponge
    p.set(geometry.shape_index("Sierpinski tetrahedron"))   # the base elsewhere
    assert shape_of(rig.view).form == menger
    view = rig.view
    shape_of(view).zoom = 1.3
    for _ in range(40):
        shape_of(view).zoom *= 1.12
        shape_of(view).reroot(None)
    path = list(shape_of(view).dive.path)
    assert path
    doc = json.loads(rig.loaded_patch.save_as("Held dive").read_text())
    assert shape_state(doc)["dive"]["shape"] == "Menger sponge"
    shape_of(view).dive.reset()
    # the load's last step, with the route still holding the Menger sponge
    assert rig.loaded_patch._land_dive(shape_state(doc)["dive"], "shape.1") == ""
    assert shape_of(rig.view).form == menger and shape_of(rig.view).dive.path == path


def test_a_dive_saves_and_loads_with_or_without_its_framing(tmp_path):
    """No framing: no `frame` key, so a dive saved before reads unchanged. A
    framing made mid-dive is saved and loaded: the dive resumes framed, past
    the first frame (which takes the loaded view as it is), and goes on framed."""
    d = fractal.Dive(path=[1, 2], inside=True)
    assert "frame" not in d.to_json("Menger sponge")
    d.frame = np.array([0.1, 0.0, 0.0, 0.0])
    doc = d.to_json("Menger sponge")
    assert doc["frame"] == [0.1, 0.0, 0.0, 0.0]
    e = fractal.Dive()
    assert e.from_json(doc, "Menger sponge") == "" and np.allclose(e.frame, d.frame)
    del doc["frame"]
    assert e.from_json(doc, "Menger sponge") == "" and not e.frame.any()

    rig = boot_patch(tmp_path)
    reg, view = rig.reg, rig.view
    reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    shape_of(view).dive.reset()
    shape_of(view).zoom = 1.3

    def frame(dt: float = 0.1) -> None:
        reg.apply()
        view.integrate(dt)
        app._space(SimpleNamespace(view=_deck(view), world=None), reg)
        shape_of(view).reroot(reg, None, dt, sid="shape.1")

    reg["shape.1.frac_dive"].set(1.0)
    for _ in range(60):
        frame()
    reg["shape.1.position.x"].set(reg["shape.1.position.x"].base + 0.1)
    for _ in range(5):
        frame()
    fr = shape_of(view).dive.frame.copy()
    assert fr[0] == pytest.approx(0.1)
    doc = json.loads(rig.loaded_patch.save_as("Framed").read_text())
    assert shape_state(doc)["dive"]["frame"] == pytest.approx(list(fr))
    rig.reg["shape.1.reset"].fire()
    assert not shape_of(view).dive.frame.any()
    rig.loaded_patch.load("Framed")
    assert np.allclose(shape_of(view).dive.frame, fr)
    for _ in range(3):                               # past the first frame
        frame()
    assert np.allclose(shape_of(view).dive.frame, fr)
    late = []
    for _ in range(100):                             # ten levels on, framed still
        frame()
        if shape_of(view).zoom > 0.8 * fractal.Z_IN:
            late.append(np.linalg.norm(_p(shape_of(view))[:3] - fr[:3]) / shape_of(view).zoom)
    assert np.allclose(shape_of(view).dive.frame, fr)
    assert late and max(late) < 0.45


def test_a_fist_closed_across_the_crossing_keeps_its_hold():
    """A joint holding the shape is taken again as the shape crosses: the
    hand's target is the pose as now written, so nothing snaps."""
    h = _host("Menger sponge", OFFSETS["turned"])
    hand = h.world.objects["hand.right"]
    hand.home = W.Pose.turn3(W.qexp([0.1, 0.2, 0.0]), (0.5, -0.2, 0.3))
    hand.present = True
    j = h.world.joint("shape.1", W.Joint("hand.right", "hand.left"))
    j.rel = hand.home.inverse().compose(h.world.objects["shape.1"].pose)
    shape_of(h.view).zoom = 2.5
    h.world.sync({"shape.1": shape_of(h.view).pose})
    j.rel = hand.home.inverse().compose(h.world.objects["shape.1"].pose)
    _world_frame(h)
    assert shape_of(h.view).dive.inside
    target = hand.home.compose(j.rel)
    pose = h.world.objects["shape.1"].pose
    assert np.allclose(target.position, pose.position) and np.allclose(
        np.abs(target.ql @ pose.ql), 1.0)


def test_a_flight_inside_is_turned_about_where_the_room_put_the_shape():
    """The room placement the shape brought in turns with the flight, so a
    turn of the space is rigid about the middle of the screen."""
    h = _host("Menger sponge", OFFSETS["turned and moved in depth"], zoom=2.5)
    _world_frame(h)
    assert shape_of(h.view).dive.inside and shape_of(h.view).dive.shift.any()
    X = _points()
    before = _drawn(h, X)
    R = W.Pose.turn3(W.qexp([0.0, 0.4, 0.0]))
    h.world.objects["shape.1"].offset = R
    app._fly(h, None)
    assert np.allclose(_drawn(h, X), before @ R.model3()[:3, :3].T, atol=1e-9)


def test_a_flight_moves_its_framing_rigidly():
    """A turn and a move with a framing already made: the framing's point (the
    cell's middle, at mid + frame) goes where the flight takes it — turned
    about the middle and moved — and w, which a flight does not reach, stays."""
    s = _diving()
    fr = np.array([0.12, -0.05, 0.03, 0.02])
    s.dive.frame = fr.copy()
    fractal.fold_flight(s, None, np.eye(4), epoch=1)
    R, u = W.rot3(W.qexp([0.2, -0.4, 0.3])), np.array([0.05, 0.1, -0.02])
    fractal.fold_flight(s, None, _turn(R, u), epoch=1)
    want = fr.copy()
    want[:3] = R @ fr[:3] + u
    assert np.allclose(s.dive.frame, want, atol=1e-12)


def test_a_flight_that_only_turns_leaves_no_framing():
    """A grab that only turns the space, the rooted cell off the middle: the
    turn is about the middle of the screen, which a pan is not — the framing
    stays none (it was the cell's offset turned, read as a pan), and the dive
    after it still lands each cell's middle on the screen's."""
    s = _diving()
    s.pan = [s.pan[0] + 0.3, s.pan[1] - 0.2]                 # the cell well off the middle
    fractal.centre(s, None, None, 0.0)
    s.dive.frame = np.zeros(4)
    fractal.fold_flight(s, None, np.eye(4), epoch=1)            # (the first fold reads the pose)
    R = W.rot3(W.qexp([0.0, 0.0, 0.6]))
    fractal.fold_flight(s, None, _turn(R), epoch=1)
    assert np.allclose(s.dive.frame, 0.0, atol=1e-12), s.dive.frame
    late = []
    for _ in range(100):
        _frame(s, 0.1)
        if s.zoom > 0.8 * fractal.Z_IN:
            late.append(np.linalg.norm(_p(s)[:3]) / s.zoom)
    assert np.allclose(s.dive.frame, 0.0, atol=1e-12)
    assert late and max(late) < 0.45


@pytest.mark.parametrize(("bad", "said"), [({"detail": "lots"}, "would not read"),
                                           ({"detail": 99.0}, "held to")])
def test_a_fractal_setting_that_cannot_land_is_said(tmp_path, bad, said):
    rig = boot_patch(tmp_path)
    put(rig.home, "Odd", values={"shape.1.form": geometry.shape_index("Menger sponge")},
        state={"shape.1": {"fractal": bad}})
    rig.loaded_patch.load("Odd")
    assert any(said in n for n in rig.loaded_patch.notes)


def test_a_load_under_a_route_holding_the_shape_says_why_its_dive_waits(tmp_path):
    """A route holds the live shape on another: the load's dive is read for
    the shape it landed, and said, not dropped in silence."""
    rig = boot_patch(tmp_path)
    p = rig.reg["shape.1.form"]
    p.set(3)
    p.modulate(0.0)
    p.apply()                                        # held at shape 3
    menger = geometry.shape_index("Menger sponge")
    put(rig.home, "Held", values={"shape.1.form": menger},
        state={"shape.1": {"dive": {"shape": "Menger sponge", "path": [0, 1]}}})
    rig.loaded_patch.load("Held")
    assert int(p.base) == menger and shape_of(rig.view).form == 3
    assert any("route holds the shape" in n for n in rig.loaded_patch.notes)


_TETRA = "Sierpinski tetrahedron"
_FRAMED = fractal.Dive(path=[1, 2], inside=True).to_json("Menger sponge")
BAD_DIVES = [
    ("a framing that is not four numbers", "Menger sponge", {**_FRAMED, "frame": [0.1, 0.0, 0.0]}),
    ("a framing that is a word", "Menger sponge", {**_FRAMED, "frame": "near"}),
    ("a framing with a word in it", "Menger sponge", {**_FRAMED, "frame": [0.1, "x", 0.0, 0.0]}),
    ("a framing with a bool in it", "Menger sponge", {**_FRAMED, "frame": [0.1, True, 0.0, 0.0]}),
    ("a framing past any dive", "Menger sponge", {**_FRAMED, "frame": [1e13, 0.0, 0.0, 0.0]}),
    ("another shape's path", _TETRA, {"shape": "Menger sponge", "path": [0, 1]}),
    ("no cell 9", _TETRA, {"shape": _TETRA, "path": [0, 9]}),
    ("a path too long", _TETRA, {"shape": _TETRA, "path": [0] * 5000}),
    ("a w not finite", _TETRA, {"shape": _TETRA, "path": [0], "w": "nan"}),
    ("json's Infinity in the path", _TETRA, {"shape": _TETRA, "path": [float("inf")]}),
    ("a path that is not a list", _TETRA, {"shape": _TETRA, "path": "0123"}),
    ("a path of bools", _TETRA, {"shape": _TETRA, "path": [True, 1]}),
    ("a path of fractions", _TETRA, {"shape": _TETRA, "path": [1.5]}),
    ("a w that is a bool", _TETRA, {"shape": _TETRA, "path": [0], "w": True}),
    ("a w past any dive", _TETRA, {"shape": _TETRA, "path": [0], "w": 1e300}),
    ("a shift of two numbers", _TETRA, {"shape": _TETRA, "path": [0], "shift": [0, 0]}),
    ("a dive that is a string", _TETRA, "not a dive"),
]


@pytest.mark.slow
@pytest.mark.parametrize(("shape", "bad"), [c[1:] for c in BAD_DIVES],
                         ids=[c[0] for c in BAD_DIVES])
def test_a_malformed_dive_is_refused_whole_and_said(tmp_path, shape, bad):
    """Refused, said, the view at the top: from_json errors and leaves the dive
    empty, and the rest of the patch landed: a bad dive never raises out of a
    load half done."""
    e = fractal.Dive()
    assert e.from_json(bad, shape) and not e.path and not e.frame.any()
    rig = boot_patch(tmp_path)
    put(rig.home, "Bad", values={"shape.1.form": geometry.shape_index(shape),
                                 "shape.1.scale": 2.5}, state={"shape.1": {"dive": bad}})
    rig.loaded_patch.load("Bad")
    assert shape_of(rig.view).zoom == pytest.approx(2.5) and rig.loaded_patch.current == "Bad"
    d = shape_of(rig.view).dive
    assert not d.inside and d.path == []
    assert any("dive" in n for n in rig.loaded_patch.notes)


def test_a_pan_made_during_a_dive_stays_made():
    """Diving, a pan (or a flight) is kept as the performer's framing
    (`Dive.frame`): the settle steers each new cell's middle to where the pan
    put it, not back to the screen's middle — the dive never stops."""
    a, b = _view("Menger sponge", frac_dive=1.0), _view("Menger sponge", frac_dive=1.0)
    for _ in range(60):
        _frame(a, 0.1)
        _frame(b, 0.1)
    a.pan = [a.pan[0] + 0.1, a.pan[1]]               # one nudge of the stick, then let go
    for _ in range(100):                             # ten levels on, still diving
        _frame(a, 0.1)
        _frame(b, 0.1)
    assert a.dive.frame == pytest.approx([0.1, 0.0, 0.0, 0.0])
    if a.dive.path == b.dive.path:                   # the same cells: the pan is all that differs
        # (kept, not damped away: the zoom about the middle scales it a little
        # over the level, as it does the settle's own lag)
        d = _p(a)[:2] - _p(b)[:2]
        assert 0.08 < d[0] < 0.3 and abs(d[1]) < 0.01, d
    # and either way the cell's middle ends each level by the framing
    late = []
    for _ in range(100):
        _frame(a, 0.1)
        if a.zoom > 0.8 * fractal.Z_IN:
            late.append(np.linalg.norm(_p(a)[:3] - a.dive.frame[:3]) / a.zoom)
    assert late and max(late) < 0.45


@pytest.mark.parametrize("kind", ["view", "world"])
def test_a_reset_inside_brings_the_space_home_and_moves_nothing(kind):
    """A view reset inside brings the space home (the shape an object again,
    its offset the identity); a world reset rewrites the flight to the
    identity, so the next fold reads it afresh and moves nothing drawn."""
    if kind == "view":
        h = _host("Sierpinski tetrahedron", OFFSETS["turned"], zoom=3.0)
        _world_frame(h)
        assert shape_of(h.view).dive.inside
        shape_of(h.view).dive.reset()
        shape_of(h.view).zoom, shape_of(h.view).pan = 1.0, [0.0, 0.0]
        _world_frame(h)
        obj = h.world.objects["shape.1"]
        assert obj.bounded and obj.offset.is_identity() and not shape_of(h.view).dive.inside
    else:
        h = _host("Menger sponge", OFFSETS["turned"])
        _flown(h)
        X = _points()
        before = _drawn(h, X)
        h.world.reset()
        app._fly(h, None)
        assert np.allclose(_drawn(h, X), before, atol=1e-12)


def test_a_shape_export_carries_the_fractal_settings(tmp_path):
    """*Save as patch* reads the look's
    parts; the fractal's settings are in them, so a spawned shape draws as
    exported."""
    rig = boot_patch(tmp_path)
    reg = rig.reg
    reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    reg["shape.1.frac_detail"].set(2.0)
    _spec, _table, values, _layout = rig.loaded_patch.parts()
    assert values["shape.1.frac_detail"] == pytest.approx(2.0)
    assert "shape.1.frac_far" in values and "shape.1.frac_near" in values


def test_an_endless_dive_clipped_to_the_longest_path_saves_and_loads():
    """Past `MAX_PATH` levels the outermost go (never drawn, `ABOVE`): the
    picture is the same, and a save of it still loads."""
    s = _view("Menger sponge", frac_dive=1.0)
    for _ in range(40):
        _frame(s, 0.1)
    s.dive.path[:0] = [0] * (fractal.MAX_PATH - len(s.dive.path))
    spec = fractal.spec_of(s.form)
    g0, _, _, _ = fractal.frame(spec, s, WD, HT)
    for _ in range(20):
        _frame(s, 0.1)
    assert len(s.dive.path) == fractal.MAX_PATH
    g1, _, _, _ = fractal.frame(spec, s, WD, HT)
    assert g1["m"] > 100 and g0["m"] > 100
    saved = s.dive.to_json("Menger sponge")
    loaded = fractal.Dive()
    assert loaded.from_json(saved, "Menger sponge") == ""
    assert loaded.path == s.dive.path


def test_an_off_air_climb_out_drops_the_framing():
    """Off air nothing runs `go_outside`, so the step drops the framing once
    the view has climbed out and eased home, as on air: a second dive with no
    pan is centred, not framed by the first dive's pan."""
    s = _view("Menger sponge", frac_dive=2.0)
    for _ in range(80):
        _off_air(s)
    assert s.dive.path and not s.dive.inside
    s.pan = [s.pan[0] + 0.1, s.pan[1]]
    for _ in range(20):
        _off_air(s)
    assert s.dive.frame[0] == pytest.approx(0.1)
    s.frac_dive = -2.0
    for _ in range(250):
        _off_air(s)
    assert not s.dive.path and s.zoom == pytest.approx(fractal.Z_HOME)
    assert not s.dive.frame.any()
    s.frac_dive = 2.0                                # dived again, no pan
    late = []
    for _ in range(150):
        _off_air(s)
        if len(s.dive.path) > 10 and s.zoom > 0.8 * fractal.Z_IN:
            late.append(np.linalg.norm(_p(s)[:3]) / s.zoom)
    assert not s.dive.frame.any()
    assert late and max(late) < 0.45, max(late)


def test_an_off_air_dive_centres_where_its_room_placement_draws_it():
    """A loaded dive with a room placement (`Dive.shift`) dived off air
    (`app._reroot_off_air`) goes as the same dive on air with no world."""
    def loaded() -> ShapeState:
        s = _view("Menger sponge", frac_dive=1.0)
        doc = fractal.Dive(path=[3, 7], inside=True).to_json("Menger sponge")
        doc["shift"] = [0.5, -0.2, 0.0]
        assert s.dive.from_json(doc, "Menger sponge") == ""
        s.dive.shape = int(s.form)
        return s
    a, b = loaded(), loaded()
    for _ in range(120):
        a.integrate(0.1)
        b.integrate(0.1)
        app._reroot(SimpleNamespace(view=_deck(a), world=None), None, 0.1)
        app._reroot_off_air(SimpleNamespace(view=_deck(b), reg=None), 0.1)
    assert a.dive.path == b.dive.path and len(a.dive.path) > 5
    assert np.allclose(_p(a), _p(b), atol=1e-12) and a.zoom == b.zoom


@pytest.mark.slow
def test_an_unrelated_undo_leaves_the_framing(tmp_path):
    """An undo that writes no camera param leaves the framing as it is."""
    r = _undoboot_patch(tmp_path)
    r.reg["shape.1.frac_dive"].set(1.0)
    _run(r, 60)
    pan = r.reg["shape.1.position.x"]
    pan.set(pan.base + 0.1)
    _run(r, 60)
    detail = r.reg["shape.1.frac_detail"]
    detail.set(detail.base + 0.3)
    _run(r, 60)
    r.undo.undo()
    _run(r, 30)
    assert shape_of(r.view).dive.frame[0] == pytest.approx(0.1)


def test_detail_reach_and_near_move_the_walk():
    """`shape.1.frac_detail`: up, more cells split; down, fewer; 1, the fractal's
    own. Reach and Near move the walk's far and near, held to a floor."""
    assert _cells(frac_detail=0.5) < _cells() < _cells(frac_detail=2.0)

    s = ShapeState.at(form=geometry.shape_index("Sierpinski tetrahedron"), yaw=0.45, pitch=0.3)
    s.zoom = 3.0
    spec = fractal.spec_of(s.form)
    base = fractal.walk(spec, s, WD, HT)
    s.frac_far = 1.5
    deeper = fractal.walk(spec, s, WD, HT)
    assert deeper.far == pytest.approx(base.far + 1.5) and deeper.cue[0] < base.cue[0]
    assert len(deeper.line_s) >= len(base.line_s)
    s.frac_far, s.frac_near = 0.0, 0.8
    nearer = fractal.walk(spec, s, WD, HT)
    assert nearer.near == pytest.approx(base.near + 0.8)
    s.frac_far = -5.0                                 # held to a floor, never inside out
    assert fractal.walk(spec, s, WD, HT).far == pytest.approx(0.2)


def test_inside_a_4d_fractal_the_flight_travels_through_its_space():
    """Inside a 4D fractal a move goes before the 4D divide (dragging
    inside travels through the fractal's 4D space): the
    point at the middle of the screen moves with the hand, a point nearer
    or farther along w by more or less."""
    h = _host("Sierpinski 5-cell", zoom=3.0)
    _world_frame(h)
    assert shape_of(h.view).dive.inside
    d0 = (shape_of(h.view).depth, shape_of(h.view).pan[0])
    h.world.objects["shape.1"].offset = W.Pose.turn3(W.qexp([0.0, 0.0, 0.0]), (0.2, 0.0, 0.1))
    app._fly(h, None)
    assert shape_of(h.view).pan[0] == pytest.approx(d0[1] + 0.2)
    assert shape_of(h.view).depth == pytest.approx(d0[0] + 0.1)


def test_inside_the_grip_keeps_no_box_and_no_shaped_inertia():
    """Inside, the space: the grip neither boxes it nor shapes its inertia,
    whatever its params say; outside both act."""
    h = _host("Menger sponge")
    state = grip.GripState(on=True, inertia=True)
    grip.apply(h.world, state, lambda a: True)
    b, j = h.world.bodies["shape.1"], h.world.joints["shape.1"]
    assert b.boxed and j.inertia and j.shaping
    shape_of(h.view).zoom = 2.5
    _world_frame(h)
    grip.apply(h.world, state, lambda a: True)
    assert not b.boxed and not j.inertia and not j.shaping


def test_moving_a_fractal_setting_dirties_the_look(tmp_path):
    rig = boot_patch(tmp_path)
    reg = rig.reg
    reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    rig.loaded_patch.save_as("Clean")
    before = rig.loaded_patch.signature()
    reg["shape.1.frac_far"].set(1.0)
    assert rig.loaded_patch.signature() != before


def test_the_fractal_controls_are_the_looks_own_under_the_fractal_key(tmp_path):
    """Detail, Reach, Near and Dive are saved with the look, under its `fractal`
    key (not in its values), and land with it; Additive is not saved. A key
    with no "dive" loads it at 0. A fractal look writes the key, and so does
    any whose settings are not the fractal's own (they apply once its shape
    is a fractal); a look without it draws the fractal's own settings."""
    rig = boot_patch(tmp_path)
    reg = rig.reg
    reg["shape.1.form"].set(geometry.shape_index("Menger sponge"))
    reg["shape.1.frac_detail"].set(1.8)
    reg["shape.1.frac_far"].set(0.75)
    reg["shape.1.frac_near"].set(-0.25)
    reg["shape.1.frac_additive"].set(True)
    doc = json.loads(rig.loaded_patch.save_as("Detailed").read_text())
    assert shape_state(doc)["fractal"] == {"detail": 1.8, "far": 0.75, "near": -0.25, "dive": 0.0}
    assert not any(k.startswith("view.frac_") for k in doc["values"])
    reg["shape.1.frac_detail"].set(1.0)
    rig.loaded_patch.load("Detailed")
    assert shape_of(rig.view).frac_detail == pytest.approx(1.8) and shape_of(rig.view).frac_far == pytest.approx(0.75)
    assert shape_of(rig.view).frac_near == pytest.approx(-0.25)

    reg["shape.1.frac_dive"].set(0.75)
    path = rig.loaded_patch.save_as("Endless")
    doc = json.loads(path.read_text())
    assert shape_state(doc)["fractal"]["dive"] == 0.75 and "shape.1.frac_dive" not in doc["values"]
    reg["shape.1.frac_dive"].set(0.0)
    rig.loaded_patch.load("Endless")
    assert shape_of(rig.view).frac_dive == 0.75
    put(rig.home, "Before", values={"shape.1.form": geometry.shape_index("Menger sponge")},
        state={"shape.1": {"fractal": {"detail": 1.0, "far": 0.0, "near": 0.0}}})
    rig.loaded_patch.load("Before")
    assert shape_of(rig.view).frac_dive == 0.0

    reg["shape.1.form"].set(3)
    for k in ("detail", "far", "near", "dive"):
        reg[f"shape.1.frac_{k}"].set(1.0 if k == "detail" else 0.0)
    assert "fractal" not in shape_state(json.loads(rig.loaded_patch.save_as("Cube").read_text()))
    reg["shape.1.frac_detail"].set(2.0)              # kept for when it is a fractal again
    got = shape_state(json.loads(rig.loaded_patch.save_as("Cube").read_text()))
    assert got["fractal"]["detail"] == 2.0
    put(rig.home, "Old fractal", values={"shape.1.form": geometry.shape_index("Menger sponge")})
    rig.loaded_patch.load("Old fractal")
    assert (shape_of(rig.view).frac_detail, shape_of(rig.view).frac_far,
            shape_of(rig.view).frac_near) == (1.0, 0.0, 0.0)


def test_the_shape_goes_inside_once_it_no_longer_fits_the_box():
    """Inside once the shape's reach passes the box's room; out again only
    under `FIT_OUT` of it — a zoom riding the edge doesn't flip it."""
    h = _host("Menger sponge")
    s = shape_of(h.view)
    zooms = []
    for z in np.linspace(1.0, 2.0, 41):
        s.zoom = float(z)
        _world_frame(h)
        zooms.append((float(z), s.dive.inside))
    went = next(z for z, inside in zooms if inside)
    assert 1.4 < went < 1.8                         # the box's 1.65 across the shorter side
    s.zoom = went * 0.97                            # just under: still inside
    _world_frame(h)
    assert s.dive.inside
    s.zoom = went * 0.85
    _world_frame(h)
    assert not s.dive.inside


@pytest.mark.slow
def test_two_edits_during_a_dive_are_two_steps(tmp_path):
    """A dive at a constant rate writes shape.1.scale's base every frame
    (`Param.follow`), which the watcher does not count: two slider
    edits a second apart are two steps, and undoing the second takes back that
    one alone — and does not yank the dive back to where it stood."""
    r = _undoboot_patch(tmp_path)
    r.reg["shape.1.frac_dive"].set(1.0)
    _run(r, 60)
    n = len(r.undo.stack)
    detail = r.reg["shape.1.frac_detail"]
    d0 = detail.base
    detail.set(d0 + 0.2)
    _run(r, 60)                                      # a second on, still diving
    detail.set(d0 + 0.4)
    _run(r, 60)
    assert len(r.undo.stack) == n + 2, [s.label for s in r.undo.stack]
    assert r.undo.stack[-1].label.startswith("Detail")
    path = list(shape_of(r.view).dive.path)
    zoom = shape_of(r.view).zoom
    r.undo.undo()
    assert detail.base == pytest.approx(d0 + 0.2)
    assert shape_of(r.view).dive.path == path and shape_of(r.view).zoom == pytest.approx(zoom)
    _run(r, 30)                                      # and the dive goes on from there
    assert len(shape_of(r.view).dive.path) > len(path)
    r.undo.undo()
    assert detail.base == pytest.approx(d0)


def test_two_loads_within_the_settle_time_undo_one_at_a_time(tmp_path):
    """A second load before the first's step has settled: its step holds the
    camera as the first load left it, not as it was before both."""
    r = _undoboot_patch(tmp_path)
    r.reg["shape.1.form"].set(geometry.shape_index("Tesseract"))
    r.reg["shape.1.scale"].set(1.0)
    settle(r)
    for name, zoom in (("Two", 2.0), ("Three", 3.0)):
        put(r.home, name, values={"shape.1.form": geometry.shape_index("Tesseract"),
                                  "shape.1.scale": zoom})
    r.loaded_patch.load("Two")
    frames(r, 6)                                     # well within SETTLE_S
    r.loaded_patch.load("Three")
    settle(r)
    assert r.reg["shape.1.scale"].base == pytest.approx(3.0)
    r.undo.undo()
    assert r.reg["shape.1.scale"].base == pytest.approx(2.0)
    r.undo.undo()
    assert r.reg["shape.1.scale"].base == pytest.approx(1.0)


@pytest.mark.slow
def test_undoing_a_load_puts_the_camera_back_as_it_was(tmp_path):
    """A load replaces the dive (another life): undoing it puts the camera
    back as it was, not with the loaded dive's motion carried onto it."""
    r = _undoboot_patch(tmp_path)
    r.reg["shape.1.form"].set(geometry.shape_index("Tesseract"))
    r.reg["shape.1.scale"].set(1.0)
    r.reg["shape.1.position.x"].set(0.0)
    settle(r)
    zoom, pan = r.reg["shape.1.scale"].base, r.reg["shape.1.position.x"].base
    put(r.home, "Sponge", values={"shape.1.form": geometry.shape_index("Menger sponge"),
                                  "shape.1.scale": 1.0},
        state={"shape.1": {"fractal": {"detail": 1.0, "far": 0.0, "near": 0.0, "dive": 1.0}}})
    r.loaded_patch.load("Sponge")
    _run(r, 180)                                     # three levels in, past re-roots
    assert len(shape_of(r.view).dive.path) >= 2
    r.undo.undo()
    assert r.reg["shape.1.form"].base == geometry.shape_index("Tesseract")
    assert r.reg["shape.1.scale"].base == pytest.approx(zoom)
    assert r.reg["shape.1.position.x"].base == pytest.approx(pan, abs=1e-12)


@pytest.mark.slow
@pytest.mark.parametrize("steady_route", [False, True], ids=["no route", "a steady route on Pan X"])
def test_undoing_a_pan_takes_its_framing_back(tmp_path, monkeypatch, steady_route):
    """An undo writes the camera's bases back, and the dive's framing with them
    (`deck.DiveFrame`): an undone pan's framing does not come back once the dive
    resumes, and a redo brings it back. A steady route on Pan X (its effective
    pan lands at the next `apply`) is not read as a pan the other way."""
    r = _undoboot_patch(tmp_path)
    pan = r.reg["shape.1.position.x"]
    if steady_route:
        feed = r.router.modulate

        def modulate(*a, **k):
            feed(*a, **k)
            pan.modulate(0.01)                       # a steady offset, every frame
        monkeypatch.setattr(r.router, "modulate", modulate)
    r.reg["shape.1.frac_dive"].set(1.0)
    _run(r, 60)
    pan.set(pan.base + 0.1)
    _run(r, 60)
    framed = pytest.approx(0.1, abs=1e-6) if steady_route else pytest.approx(0.1)
    assert shape_of(r.view).dive.frame[0] == framed
    if not steady_route:
        assert r.undo.stack[-1].label.startswith("Position X")
    r.undo.undo()
    _run(r, 60)
    if steady_route:
        assert np.allclose(shape_of(r.view).dive.frame, 0.0, atol=1e-6), shape_of(r.view).dive.frame
    else:
        assert not shape_of(r.view).dive.frame.any(), shape_of(r.view).dive.frame
    r.undo.redo()
    _run(r, 60 if steady_route else 5)
    assert shape_of(r.view).dive.frame[0] == framed


@pytest.mark.slow
def test_undoing_a_pause_resumes_from_the_paused_view(tmp_path):
    """Dive at +1 for a while, paused in the cell it is in, the pause undone:
    the rate comes back and the camera stays where the pause left it (to a
    frame's motion), not where the last step before the dive had it."""
    r = _undoboot_patch(tmp_path)
    rate = r.reg["shape.1.frac_dive"]
    rate.set(1.0)
    _run(r, 60)                                      # (that edit's step closes)
    _run(r, 180)                                     # three levels on
    rate.set(0.0)
    _run(r, 60)
    s = shape_of(r.view)
    zoom, p, path = s.zoom, _p(s), list(s.dive.path)
    r.undo.undo()
    assert rate.base == pytest.approx(1.0)
    assert s.dive.path == path
    assert s.zoom == pytest.approx(zoom, rel=0.05)
    assert np.allclose(_p(s), p, atol=0.05 * s.zoom), (_p(s), p)
