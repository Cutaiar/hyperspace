"""The box: a shape's drawn centre stays whole on screen while its physics runs on."""

from __future__ import annotations

import numpy as np
import pytest

from world._2 import frame, palm, rigged


def test_a_thrown_shape_is_held_to_the_box_while_its_physics_runs_on():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0))
    w.box = (1.5, 1.0, 2.0)
    b = w.bodies["shape.1"]
    b.velocity = np.array([3.0, 0.0, 0.0, 0.0])
    for _ in range(60):
        frame(w, st, gates, 1 / 60, {})
    assert w["shape.1"].pose.position[0] == pytest.approx(1.5 - 1.0)  # at the edge, whole
    assert b.place[0] == pytest.approx(3.0, rel=1e-3)               # the physics ran on
    # taking hold there captures what is drawn: nothing jumps, the physics comes back
    gates["hand:right.grab"] = True
    hand_palm = palm([0, 0, 0, 1], (1.0, 0.0, 0.0))
    frame(w, st, gates, 1 / 60, {"right": hand_palm})
    assert w["shape.1"].pose.position[0] == pytest.approx(0.5)
    assert b.place[0] == pytest.approx(0.5)


def test_a_parked_shape_stays_whole_inside_the_box():
    w, st, gates = rigged(1.0, zoom=0.5, pan=(0.0, 0.0))
    w.box = (2.0, 1.2, 2.0)
    w.bodies["shape.1"].velocity = np.array([-20.0, 20.0, 0.0, 0.0])
    for _ in range(60):
        frame(w, st, gates, 1 / 60, {})
    at = w["shape.1"].pose.position
    assert at[0] == pytest.approx(-(2.0 - 0.5)) and at[1] == pytest.approx(1.2 - 0.5)


def test_a_home_outside_the_box_is_not_pulled_in():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(3.0, 0.0))
    w.box = (1.5, 1.0, 2.0)
    frame(w, st, gates, 1 / 60, {})
    assert w["shape.1"].pose.position[0] == pytest.approx(3.0)
