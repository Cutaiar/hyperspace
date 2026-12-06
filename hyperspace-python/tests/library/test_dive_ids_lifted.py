"""A saved dive's place along z and its turn as its shape's pose params
(`tools/migration/diveids.py`), and the app reads only today's form."""

from __future__ import annotations

import copy

import numpy as np
import pytest
from support.loadable import put
from support.undo import boot

from hyperspace import geometry as G
from hyperspace import schema
from hyperspace import world as W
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


def test_a_saved_dive_folds_its_place_and_turn_into_the_pose():
    doc = _twenty_five()
    out = loadables.migrate(copy.deepcopy(doc)).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/26"
    v = out["values"]
    assert v["shape.1.position.z"] == pytest.approx(0.75)
    r = [v[f"shape.1.orientation.{a}"] for a in "xyz"]
    assert np.allclose(W.rot3(W.qexp(r)), DIVE_TURN @ W.rot3(W.qexp([0.0, 0.4, 0.0])),
                       atol=1e-12)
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
    assert np.allclose(s.turn(), DIVE_TURN @ W.rot3(W.qexp([0.0, 0.4, 0.0])), atol=1e-9)
    assert np.allclose(s.dive.shift, [0.1, -0.05, 0.2])
