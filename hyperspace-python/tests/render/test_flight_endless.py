"""An endless flight wraps by whole periods and never turns back; the portals it
shows are the neighbours across the faces it is near."""

import numpy as np
import pytest

from hyperspace import flight
from hyperspace.portal import portals


def _fly(steps, rng, endless=True):
    f = flight.Flight(p=[0.5, -0.2, 0.9], q=flight.look_at([0, 0, 0], [1, 0.2, -0.3]))
    c = flight.Controls(throttle=1.0)
    for i in range(steps):
        if i % 60 == 0:
            c.roll, c.pitch, c.yaw = rng.uniform(-1, 1, 3).tolist()
        f.step(c, 1 / 60, endless=endless)
        yield f


def test_an_endless_position_stays_in_the_cube_whatever_the_controls():
    rng = np.random.default_rng(3)
    for f in _fly(6000, rng):
        assert np.all(np.abs(f.p) <= 1.0 + 1e-12)


def test_an_endless_flight_keeps_its_heading_across_a_face():
    f = flight.Flight(p=[0.999, 0.0, 0.0], q=flight.look_at([0, 0, 0], [1, 0, 0]))
    nose0, _, _ = f.axes()
    f.step(flight.Controls(throttle=1.0, level=False), 0.1, endless=True)
    nose1, _, _ = f.axes()
    assert f.p[0] < 0.0, "it comes in at the opposite face"
    assert np.allclose(nose0, nose1, atol=1e-6)


def test_the_wall_does_not_slow_or_turn_an_endless_flight():
    f = flight.Flight(p=[0.0, 0.0, 0.95], q=flight.look_at([0, 0, 0.95], [0, 0, 5]))
    for _ in range(120):
        f.step(flight.Controls(throttle=1.0, level=False), 1 / 60, endless=True)
    assert f.speed > 0.9 * flight.ENVELOPE.v_max * 0.9


def test_a_wrap_moves_the_position_by_exactly_a_period():
    f = flight.Flight(p=[0.0, 0.0, 0.0])
    f.p = np.array([1.25, -1.5, 0.3])
    f.wrap()
    assert np.allclose(f.p, [-0.75, 0.5, 0.3])


def test_a_pose_outside_the_cube_is_wrapped_and_not_turned_toward_the_centre():
    sphere = flight.Sphere((0, 0, 0), 10.0)
    q = flight.look_at([0, 0, 0], [0, 0, 1])
    f = flight.Flight.from_pose(sphere, [25.0, 0.0, 0.0], q, endless=True)
    assert np.allclose(f.p, [0.5, 0.0, 0.0]) and np.allclose(f.q, q)


def test_no_portal_deep_in_the_cell_and_one_at_a_face():
    assert portals([0.0, 0.0, 0.0], 10.0, reach=0.5) == []
    got = portals([0.9, 0.0, 0.0], 10.0, reach=0.5)
    assert [(q.axis, q.sign) for q in got] == [(0, 1)]
    assert got[0].shift == (-20.0, 0.0, 0.0)
    assert 0.0 < got[0].weight < 1.0


def test_the_nearest_face_comes_first_and_the_limit_holds():
    got = portals([0.95, -0.8, 0.0], 5.0, reach=0.5, limit=1)
    assert [(q.axis, q.sign) for q in got] == [(0, 1)]
    both = portals([0.95, -0.8, 0.0], 5.0, reach=0.5, limit=3)
    assert [(q.axis, q.sign) for q in both] == [(0, 1), (1, -1)]
    assert both[1].shift == (0.0, 10.0, 0.0)


def test_the_weight_is_one_at_the_face_and_falls_to_zero_at_the_reach():
    assert portals([1.0, 0, 0], 1.0, reach=0.4)[0].weight == pytest.approx(1.0)
    assert portals([0.6, 0, 0], 1.0, reach=0.4) == []


@pytest.mark.parametrize("bad", [[np.nan, 0, 0], [0, 0, np.inf]])
def test_a_non_finite_position_shows_nothing(bad):
    assert portals(bad, 1.0) == []
    assert portals([0.9, 0, 0], 0.0) == []
    assert portals([0.9, 0, 0], 1.0, limit=0) == []
