"""A camera node flies: with `fly` off its orbit places it as ever; on, an
aircraft (`flight.Flight`) seeded where the camera stands writes its pose once
a frame (`ViewState.integrate`), inside a sandbox sphere in the world it never
leaves, which eases toward the goal the host fits round its scenes."""

from __future__ import annotations

import math
from dataclasses import replace
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import app, flight
from hyperspace.view import (
    SANDBOX,
    CameraState,
    Orbit,
    ViewState,
    orbit_pose,
)

DT = 1 / 60


def _camera(**orbit) -> CameraState:
    cam = CameraState(orbit=Orbit(**orbit))
    cam.aim()
    return cam


def _view(*cams: CameraState) -> ViewState:
    return ViewState(nodes={f"camera.{i + 1}": c for i, c in enumerate(cams)})


def _at(cam: CameraState) -> np.ndarray:
    return np.asarray(cam.pose.position[:3])


def _same_pose(a, b) -> bool:
    return np.allclose(a.position, b.position, atol=1e-12) and np.allclose(a.ql, b.ql, atol=1e-12) \
        and np.allclose(a.qr, b.qr, atol=1e-12)


def test_a_camera_not_flying_is_its_orbit_and_integrate_leaves_it():
    cam = _camera(distance=5.0, yaw=0.4, pitch=-0.3, target=[1.0, 0.5, -2.0])
    want = orbit_pose(5.0, 0.4, -0.3, (1.0, 0.5, -2.0))
    assert not cam.fly and cam.flight is None and _same_pose(cam.pose, want)
    view = _view(cam)
    for _ in range(30):
        view.integrate(DT)
    assert _same_pose(cam.pose, want)
    cam.orbit.yaw = 1.0
    cam.aim()
    assert _same_pose(cam.pose, orbit_pose(5.0, 1.0, -0.3, (1.0, 0.5, -2.0)))


@pytest.mark.parametrize("orbit", [
    {},                                                   # the default camera, inside the default sandbox
    {"distance": 3.0, "yaw": 2.0, "pitch": 0.7},
    {"distance": 30.0, "yaw": -1.0, "pitch": -0.4},       # far outside it
    {"distance": 2.0, "target": [0.0, 1.0, 0.0]},
], ids=["default", "inside", "outside", "off-centre"])
def test_flight_on_starts_where_the_orbit_stood_and_off_lands_back_on_the_orbit(orbit):
    cam = _camera(**orbit)
    was = cam.pose
    cam.fly_mode(True)
    assert cam.fly and cam.flight is not None
    assert _same_pose(cam.pose, was) or (
        np.allclose(cam.pose.position, was.position, atol=1e-9)
        and abs(abs(float(np.dot(cam.pose.ql, was.ql))) - 1.0) < 1e-9)
    # the aircraft starts inside its sandbox
    assert np.linalg.norm(_at(cam) - cam.sandbox.centre) <= cam.sandbox.radius * (1 + 1e-9)
    cam.fly_mode(True)                                    # on again: the same aircraft
    first = cam.flight
    cam.fly_mode(True)
    assert cam.flight is first
    view = _view(cam)
    for _ in range(20):
        view.integrate(DT)
    assert not np.allclose(_at(cam), was.position[:3])     # it flies
    cam.fly_mode(False)
    assert cam.flight is None and _same_pose(cam.pose, cam.orbit.pose())


def test_the_orbit_writes_nothing_while_the_camera_flies():
    cam = _camera()
    cam.fly_mode(True)
    view = _view(cam)
    view.integrate(DT)
    flown = cam.pose
    cam.orbit.distance = 9.0
    cam.aim()
    assert cam.pose is flown
    cam.fly_mode(False)
    assert _same_pose(cam.pose, orbit_pose(9.0))


def test_a_goal_set_before_the_first_step_seeds_in_it_without_a_jump():
    cam = _camera(distance=12.0)
    was = cam.pose
    cam.fly_mode(True)
    goal = flight.Sphere((0.0, 0.0, 0.0), 2.0)
    assert cam.aim_sandbox(goal)
    assert cam.sandbox_goal == goal
    # the sandbox is the goal's, widened to hold the camera where it stands
    assert cam.sandbox.centre == goal.centre and cam.sandbox.radius > goal.radius
    assert np.allclose(cam.pose.position, was.position)
    view = _view(cam)
    for _ in range(int(4 / DT)):                          # it eases in to the goal
        view.integrate(DT)
    assert cam.sandbox.radius == pytest.approx(2.0, rel=1e-3)
    assert np.linalg.norm(_at(cam)) <= 2.0 * (1 + 2e-3)


@pytest.mark.parametrize("bad", [
    flight.Sphere((0.0, 0.0, 0.0), 0.0), flight.Sphere((0.0, 0.0, 0.0), -1.0),
    flight.Sphere((math.nan, 0.0, 0.0), 1.0), flight.Sphere((0.0, 0.0, 0.0), math.inf),
    None, NS(centre=(0.0, 0.0), radius=1.0),
])
def test_a_goal_that_is_no_sphere_is_refused_and_the_goal_stays(bad):
    cam = _camera()
    assert not cam.aim_sandbox(bad)
    assert cam.sandbox_goal == SANDBOX


def test_a_control_or_a_frame_that_is_no_finite_number_never_reaches_the_pose():
    cam = _camera()
    cam.fly_mode(True)
    view = _view(cam)
    view.integrate(DT)
    cam.controls.roll, cam.controls.throttle = math.nan, math.inf
    for dt in (DT, math.nan, -DT, math.inf, 0.0, 5.0, DT):
        view.integrate(dt)
        assert np.all(np.isfinite(cam.pose.position)) and np.all(np.isfinite(cam.pose.ql))
    # an aircraft gone bad holds the last pose and flies on from it
    held = cam.pose
    cam.flight.p = np.array([math.nan, 0.0, 0.0])
    view.integrate(DT)
    assert np.allclose(cam.pose.position, held.position) and cam.flight is not None
    assert np.all(np.isfinite(cam.flight.p))


def _contained(cam: CameraState) -> float:
    """How far out in its sandbox the camera stands, of the radius."""
    return float(np.linalg.norm(_at(cam) - np.asarray(cam.sandbox.centre)) / cam.sandbox.radius)


@pytest.mark.parametrize("centre,radius", [
    ((0.0, 0.0, 0.0), 4.0), ((3.0, -2.0, 7.0), 0.75), ((-40.0, 5.0, 0.0), 60.0),
], ids=["default", "small-off-centre", "large"])
def test_random_controls_for_thousands_of_frames_never_leave_the_sandbox(centre, radius):
    rng = np.random.default_rng(int(radius * 100))
    cam = _camera(distance=radius * 0.5 + 0.1, target=list(centre))
    cam.aim_sandbox(flight.Sphere(centre, radius))
    cam.fly_mode(True)
    view = _view(cam)
    c = cam.controls
    worst, travelled, last = 0.0, 0.0, _at(cam)
    for k in range(3000):
        if k % 20 == 0:                                  # a pilot who changes their mind
            c.roll, c.pitch, c.yaw = rng.uniform(-1, 1, 3)
            c.throttle, c.brake = rng.uniform(0, 1), rng.uniform(0, 1) * (rng.random() < 0.2)
            c.level, c.recall = rng.random() < 0.7, rng.random() < 0.05
        view.integrate(DT * rng.uniform(0.5, 2.0))
        worst = max(worst, _contained(cam))
        travelled += float(np.linalg.norm(_at(cam) - last))
        last = _at(cam)
    assert worst <= 1.0 + 1e-9
    assert travelled > radius                             # it went somewhere


def test_a_sandbox_that_moves_and_resizes_mid_flight_carries_the_aircraft_inside():
    rng = np.random.default_rng(7)
    cam = _camera()
    cam.fly_mode(True)
    view = _view(cam)
    c = cam.controls
    c.throttle = 1.0
    goals = [flight.Sphere((0.0, 0.0, 0.0), 4.0), flight.Sphere((10.0, 0.0, -3.0), 1.0),
             flight.Sphere((10.0, 2.0, -3.0), 25.0), flight.Sphere((-5.0, -5.0, 5.0), 0.2)]
    worst = 0.0
    for k in range(4000):
        if k % 500 == 0:
            assert cam.aim_sandbox(goals[(k // 500) % len(goals)])
        if k % 15 == 0:
            c.roll, c.pitch, c.yaw = rng.uniform(-1, 1, 3)
        before = cam.sandbox
        view.integrate(DT)
        # no frame moves the sandbox further than its easing allows
        step = 1.0 - math.exp(-3.0 * DT)
        gap = np.linalg.norm(np.subtract(cam.sandbox_goal.centre, before.centre))
        assert np.linalg.norm(np.subtract(cam.sandbox.centre, before.centre)) <= gap * step + 1e-9
        worst = max(worst, _contained(cam))
    assert worst <= 1.0 + 1e-9
    # once settled, the aircraft is in the goal's sphere, in world units
    for _ in range(int(5 / DT)):
        view.integrate(DT)
    g = cam.sandbox_goal
    assert np.linalg.norm(_at(cam) - np.asarray(g.centre)) <= g.radius * (1 + 1e-3)


def test_each_flying_camera_flies_on_its_own():
    one, two, still = _camera(), _camera(yaw=1.0), _camera(yaw=-1.0)
    one.fly_mode(True)
    two.fly_mode(True)
    two.controls.roll = 1.0
    view = _view(one, two, still)
    kept = still.pose
    for _ in range(60):
        view.integrate(DT)
    assert _same_pose(still.pose, kept)
    assert not np.allclose(one.pose.ql, two.pose.ql)


# ---- the host: each flying camera's sandbox goal from its scenes (`sandbox.fit`)

_GRAPH = object()


def _host(view, graph=_GRAPH):
    return NS(view=view, world=object(), renderer=NS(_graph=graph))


@pytest.fixture()
def fit(monkeypatch):
    """A stand-in `sandbox.fit(graph, view, world, camera_name)`, recording its calls."""
    calls, answers = [], {}

    def fit(graph, view, world, camera_name, *, clouds=None):
        calls.append(camera_name)
        got = answers.get(camera_name)
        if isinstance(got, Exception):
            raise got
        return got
    monkeypatch.setattr(app, "sandbox", NS(fit=fit))
    return NS(calls=calls, answers=answers)


def test_the_host_fits_each_flying_cameras_sandbox_and_none_leaves_the_goal(fit):
    flying, other, still = _camera(), _camera(), _camera()
    flying.fly_mode(True)
    other.fly_mode(True)
    view = _view(flying, other, still)
    fit.answers["camera.1"] = flight.Sphere((1.0, 2.0, 3.0), 5.0)
    app._fit_sandboxes(_host(view))
    assert fit.calls == ["camera.1", "camera.2"]          # the one not flying is not fitted
    assert flying.sandbox_goal == flight.Sphere((1.0, 2.0, 3.0), 5.0)
    assert other.sandbox_goal == SANDBOX                  # nothing to bound: the goal stays


def test_the_host_fits_nothing_before_a_graph_is_built_or_while_none_flies(fit):
    cam = _camera()
    app._fit_sandboxes(_host(_view(cam)))
    cam.fly_mode(True)
    app._fit_sandboxes(_host(_view(cam), graph=None))
    assert fit.calls == []


def test_a_fit_that_raises_is_the_frames_error_and_the_integrator_still_runs(fit, monkeypatch):
    cam = _camera()
    cam.fly_mode(True)
    fit.answers["camera.1"] = RuntimeError("no bounds")
    with pytest.raises(RuntimeError):
        app._fit_sandboxes(_host(_view(cam)))
    src = __import__("inspect").getsource(app.frame)
    fits, integrates = src.index("_fit_sandboxes(h)"), src.index("h.view.integrate(dt)")
    assert fits < integrates
    assert '_err("camera.sandbox", e)' in src[fits:integrates]


def test_the_host_and_the_real_fit_keep_a_flying_camera_round_the_shapes_it_sees():
    from hyperspace import graph as G
    from hyperspace.view import ShapeState
    from hyperspace.world import World

    far = ShapeState()
    far.pose = replace(far.pose, position=np.array([6.0, 0.0, 0.0, 0.0]))
    cam = _camera()
    view = ViewState(nodes={"shape.1": ShapeState(), "shape.2": far, "camera.1": cam,
                            "camera.2": _camera()})
    scene = G.Scene("scene", geometries=[G.Shape("shape.1"), G.Shape("shape.2")],
                    camera="camera.1")
    graph = NS(nodes={"scene": scene, "shape.1": scene.inputs["geometry"],
                      "shape.2": scene.inputs["geometry.2"]})
    h = NS(view=view, world=World(), renderer=NS(_graph=graph, cloud_source=None))
    cam.fly_mode(True)
    rng = np.random.default_rng(3)
    for k in range(1200):
        app._fit_sandboxes(h)
        if k % 30 == 0:
            cam.controls.roll, cam.controls.pitch, cam.controls.yaw = rng.uniform(-1, 1, 3)
        view.integrate(DT)
    g = cam.sandbox_goal
    assert g != SANDBOX and g.centre[0] == pytest.approx(3.0, abs=0.5)    # round both shapes
    assert np.linalg.norm(_at(cam) - np.asarray(g.centre)) <= g.radius * (1 + 1e-3)
    assert view.nodes["camera.2"].sandbox_goal == SANDBOX                 # not flying: not fitted
