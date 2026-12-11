"""A saved dive's place along z as its shape's `position.z` and its turn as
the shape's own (`tools/migration/diveids.py`), and the app reads only
today's form."""

from __future__ import annotations

import copy
import math

import numpy as np
import pytest
from support.loadable import put
from support.undo import boot, frames

from hyperspace import fractal, schema
from hyperspace import geometry as G
from hyperspace import world as W
from hyperspace.routing import Binding
from hyperspace.view import shape_of
from tools.migration import diveids, loadables

SPONGE = G.shape_index("Menger sponge")
DIVE_TURN = W.rot3(W.qexp([0.2, -0.1, 0.3]))


def _twenty_five() -> dict:
    return {"schema": "hyperspace.loadable/25", "name": "Deep", "note": "",
            "values": {"shape.1.form": SPONGE, "shape.1.scale": 0.8,
                       "shape.1.position.z": 0.25, "shape.1.orientation.y": 0.4},
            "routes": [], "desk": [], "macros": {},
            "state": {"shape.1": {"dive": {
                "shape": "Menger sponge", "path": [3, 7], "z": 0.5, "w": 0.0,
                "turn": [float(x) for x in DIVE_TURN.ravel()],
                "shift": [0.1, -0.05, 0.2]}}}}


def test_a_saved_dive_folds_its_place_into_the_pose_and_keeps_its_turn_apart():
    doc = _twenty_five()
    out = loadables.migrate(copy.deepcopy(doc)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    v = out["values"]
    assert v["shape.1.position.z"] == pytest.approx(0.75)
    assert v["shape.1.orientation.y"] == 0.4 and "shape.1.orientation.x" not in v
    assert out["state"]["shape.1"]["dive_turn"] == [float(x) for x in DIVE_TURN.ravel()]
    dive = out["state"]["shape.1"]["dive"]
    assert dive == {"shape": "Menger sponge", "path": [3, 7], "w": 0.0,
                    "shift": [0.1, -0.05, 0.2]}
    assert diveids.document(out) is out
    assert loadables.migrate(copy.deepcopy(out)).doc == out
    assert "tools/migrate_library.py" in schema.refusal(doc, where="t")


def test_the_lifted_dive_loads_inside_at_its_pose(tmp_path):
    out = loadables.migrate(_twenty_five()).doc
    r = boot(tmp_path / "home")
    put(tmp_path / "home", "Deep", **{k: x for k, x in out.items() if k != "name"})
    r.lib.load("loadable", "deep")
    s = shape_of(r.view)
    assert s.dive.inside and s.dive.path == [3, 7]
    assert s.depth == pytest.approx(0.75)
    assert np.allclose(s.turn(), W.rot3(W.qexp([0.0, 0.4, 0.0])), atol=1e-9)
    assert np.allclose(s.dive_turn, DIVE_TURN, atol=1e-12)
    assert np.allclose(s.dive.shift, [0.1, -0.05, 0.2])


def _ry(a: float) -> np.ndarray:
    return W.rot3(W.qexp([0.0, a, 0.0]))


def _drawn(s) -> np.ndarray:
    S = s.spin_matrix(1.0, G.is_3d(s.form))
    return (fractal.turn(s).T @ np.linalg.inv(S))[:3, :3]


def test_a_lifted_dive_turn_holds_under_a_route(tmp_path):
    D = _ry(0.25) @ W.rot3(W.qexp([0.1, 0.0, 0.0]))
    old = {"schema": "hyperspace.loadable/25", "name": "Deep", "note": "",
           "values": {"shape.1.form": G.shape_index("Menger sponge")},
           "routes": [], "desk": [], "macros": {},
           "state": {"shape.1": {"dive": {"shape": "Menger sponge", "path": [3], "z": 0.0,
                                          "w": 0.0, "turn": [float(x) for x in D.ravel()],
                                          "shift": [0.0, 0.0, 0.0]}}}}
    out = loadables.migrate(old).doc
    assert out["state"]["shape.1"]["dive_turn"] == pytest.approx(list(D.ravel()))
    assert not any(k.startswith("shape.1.orientation") for k in out["values"])
    r = boot(tmp_path / "home")
    put(tmp_path / "home", "Deep", **{k: v for k, v in out.items() if k != "name"})
    r.lib.load("loadable", "deep")
    s = shape_of(r.view)
    s.playing = False
    assert s.dive.inside
    r.table.add(Binding("hand:0", "shape.1.orientation.y", "position", 1.0))
    frames(r, 4, hand=lambda t: [(0.4 + math.pi) / (2.0 * math.pi)] * 8)
    assert np.allclose(_drawn(s), D @ _ry(0.4), atol=1e-9)
