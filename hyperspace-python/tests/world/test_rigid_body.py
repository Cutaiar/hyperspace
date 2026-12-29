"""The rigid body: angular momentum, precession, and inertia shaped by two hands
with the skater effect."""

from __future__ import annotations

import math

import numpy as np
import pytest

from hyperspace import world as W
from world._2 import frame, quat, rigged, shaping


def test_a_symmetric_body_precesses_at_the_analytic_rate():
    """Torque free, symmetric about its third axis, spinning slightly off it:
    in the body ω's cross part turns at Ω = (I₃ − I₁) / I₁ · ω₃."""
    for i1, i3, w3 in ((1.0, 2.0, 3.0), (2.0, 1.0, 4.0), (1.0, 3.5, -2.0)):
        # shaped, its clutch open: the inertia set here stays locked in the body
        w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), drag=0.0, inertia=True)
        b = w.bodies["shape.1"]
        b.inertia = np.diag([i1, i1, i3])
        w["shape.1"].offset = W.Pose.turn3(quat())
        r0 = W.rot3(w["shape.1"].offset.ql)
        b.spin3(r0 @ np.array([0.1, 0.0, w3]))
        ts, angs = [], []
        for k in range(1, 121):
            frame(w, st, gates, 1 / 60, {})
            wb = W.rot3(w["shape.1"].offset.ql).T @ b.spin_l
            ts.append(k / 60)
            angs.append(math.atan2(wb[1], wb[0]))
            assert wb[2] == pytest.approx(w3, rel=1e-4)            # ω₃ constant
        rate = np.polyfit(ts, np.unwrap(angs), 1)[0]
        assert rate == pytest.approx((i3 - i1) / i1 * w3, rel=1e-3)


def test_an_even_inertia_gives_no_gyroscopic_term():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), drag=0.0)
    b = w.bodies["shape.1"]
    b.spin3((0.3, -1.1, 2.0))
    for _ in range(120):
        frame(w, st, gates, 1 / 60, {})
    assert b.spin_l == pytest.approx((0.3, -1.1, 2.0), abs=1e-12)


def test_the_angular_momentum_of_a_free_uneven_body_is_kept():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), drag=0.0, inertia=True)
    b = w.bodies["shape.1"]
    b.inertia = np.diag([1.0, 2.0, 3.0])          # three inertias: tumbling, L still kept
    b.spin3((0.4, 2.0, 0.3))

    def mom():
        r = W.rot3(w["shape.1"].offset.ql)
        return r @ b.inertia @ r.T @ b.spin_l
    l0, i0 = mom(), b.inertia.copy()
    for _ in range(240):
        frame(w, st, gates, 1 / 60, {})
    assert np.array_equal(b.inertia, i0)
    assert mom() == pytest.approx(l0, abs=1e-9)
    assert not np.allclose(b.spin_l, (0.4, 2.0, 0.3), atol=1e-3)   # and ω has moved


def test_the_palms_line_shapes_the_inertia_within_its_clamp():
    d = np.array([0.0, 3.0, 4.0])                 # length 5, along (0, .6, .8)
    i = W.shaped_inertia(d, 1.0, span=10.0)       # m = 0.5: 1.5 along n
    n = d / 5.0
    assert i @ n == pytest.approx(1.5 * n)
    perp = np.array([1.0, 0.0, 0.0])
    assert i @ perp == pytest.approx(perp)
    assert np.linalg.eigvalsh(W.shaped_inertia(d, 50.0, span=5.0)).max() == pytest.approx(4.0)
    assert np.linalg.eigvalsh(W.shaped_inertia(d, -50.0, span=5.0)).min() == pytest.approx(0.25)
    assert np.array_equal(W.shaped_inertia((0, 0, 0), 2.0), np.eye(3))


def test_the_inertia_shaped_in_the_room_locks_into_the_body_when_its_clutch_opens():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), inertia=True, shape=1.0)
    w["shape.1"].offset = W.Pose.turn3(W.qexp([0, 0, 0.7]))
    gates["hand:left.grab"] = True
    shaping(w, st, gates, W.SPAN)                 # m = 1: 2 along x, in the room
    b = w.bodies["shape.1"]
    r = W.rot3(w["shape.1"].offset.ql)
    assert r @ b.inertia @ r.T == pytest.approx(np.diag([2.0, 1.0, 1.0]), abs=1e-9)
    gates["hand:left.grab"] = False
    locked = b.inertia.copy()
    shaping(w, st, gates, 0.5 * W.SPAN, 30)       # the hands move: nothing changes now
    assert np.array_equal(b.inertia, locked)


@pytest.mark.parametrize(("skater", "spin", "rel", "keeps_momentum"),
                         [(True, 3.0, 1e-6, True), (False, 1.5, 1e-9, False)])
def test_the_skater_keeps_angular_momentum_and_off_it_keeps_the_spin(
        skater, spin, rel, keeps_momentum):
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), inertia=True, shape=1.0,
                          skater=skater)
    gates["hand:left.grab"] = True
    shaping(w, st, gates, W.SPAN)                 # 2 along x
    b = w.bodies["shape.1"]
    b.spin3((1.5, 0.0, 0.0))                      # spinning about the palms' line
    l0 = 2.0 * 1.5
    shaping(w, st, gates, 1e-12, 120)             # hands together: even, 1 along x
    assert b.spin_l[0] == pytest.approx(spin, rel=rel)
    if keeps_momentum:
        r = W.rot3(w["shape.1"].offset.ql)
        assert (r @ b.inertia @ r.T @ b.spin_l)[0] == pytest.approx(l0, rel=1e-6)


def test_a_large_inertia_change_is_spread_over_several_frames():
    w, st, gates = rigged(1.0, zoom=1.0, pan=(0.0, 0.0), inertia=True, shape=3.0)
    gates["hand:left.grab"] = True
    b = w.bodies["shape.1"]
    shaping(w, st, gates, W.SPAN, 1)              # one frame: 1 → 4 asked
    first = b.inertia[0, 0]
    assert 1.0 < first < 1.2                      # INERTIA_RATE / 60 of the way, about
    shaping(w, st, gates, W.SPAN, 60)
    assert b.inertia[0, 0] == pytest.approx(4.0)
