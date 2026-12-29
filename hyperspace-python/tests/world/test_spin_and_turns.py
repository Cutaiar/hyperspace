"""The spin's quaternion pair and a mover's turn of a pose: a compound
shape's layers keep their own fraction of the turn past a whole one, the 3D
part of a pair holds no W turn, and a mover composes its turn onto the
orientation its params hold, in the world's axes."""

from __future__ import annotations

import numpy as np

from hyperspace import geometry as G
from hyperspace import world as W
from hyperspace.view import ShapeState


class _P:
    def __init__(self, v: float):
        self.base = v

    def set(self, v: float) -> None:
        self.base = v


def test_a_movers_turn_is_composed_onto_the_orientation_in_the_worlds_axes():
    params = [_P(0.0), _P(0.3), _P(0.0)]
    W.turn_params(params, (0.2, 0.0, 0.0))
    got = W.rot3(W.qexp([p.base for p in params]))
    want = W.rot3(W.qexp([0.2, 0.0, 0.0])) @ W.rot3(W.qexp([0.0, 0.3, 0.0]))
    assert np.allclose(got, want, atol=1e-12)
    assert np.linalg.norm([p.base for p in params]) <= np.pi + 1e-12


def test_a_compound_layer_keeps_its_fraction_past_a_whole_turn():
    i = next(k for k, s in enumerate(G.SHAPES)
             if s.layers and any(L.spin not in (1.0,) for L in s.layers))
    f, flat = next(k for k in G.spin_keys(i) if k[0] != 1.0)
    s = ShapeState(form=i, planes=[True, False, False, False, False, False], speed=1.0)
    for _ in range(60):                       # well past a whole turn of XY
        s.integrate(0.25)
    t = s.ang[0]
    assert t > 2 * np.pi
    assert np.allclose(s.spin_matrix(f, flat), G.rot_matrix([f * t, 0, 0, 0, 0, 0]), atol=1e-9)


def test_the_3d_part_of_a_pair_holds_no_w_turn():
    pair = W.plane_turn([0.3, -0.2, 0.5, 0.7, 0.4, -0.6])
    q, r = W.three_part(pair)
    assert np.allclose(q, r)
    R3 = W.pair_matrix((q, r))
    assert np.allclose(R3[:, 3], [0, 0, 0, 1], atol=1e-12)
    three = W.plane_turn([0.3, -0.2, 0.5, 0.0, 0.0, 0.0])
    assert np.allclose(W.pair_matrix(W.three_part(three)), W.pair_matrix(three), atol=1e-12)
    s = ShapeState(form=3)
    s.ang = [0.3, -0.2, 0.5, 0.7, 0.4, -0.6]
    s.reset_w()
    assert np.allclose(s.spin_matrix()[:, 3], [0, 0, 0, 1], atol=1e-12)
    assert s.ang[3:] == [0.0, 0.0, 0.0]
