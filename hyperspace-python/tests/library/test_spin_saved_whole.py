"""What a loadable patch keeps of a shape's spin: a compound shape's layers
come back where they were after any number of turns, phase offsets that go
back leave the spin as it was."""

from __future__ import annotations

import json

import numpy as np
from support.undo import boot, settle

from hyperspace import geometry as G
from hyperspace import loadable
from hyperspace.view import shape_of

CELESTIAL = G.shape_index("Celestial tesseract")


def _drawn(shape) -> dict:
    return {k: shape.spin_matrix(*k) for k in shape.drawn_keys()}


def test_a_compound_shape_saved_after_a_whole_turn_loads_with_every_layer_where_it_was(tmp_path):
    r = boot(tmp_path / "home")
    r.reg["shape.1.form"].set(CELESTIAL)
    settle(r)
    s = shape_of(r.view)
    s.planes = [True, False, True, True, False, False]
    s.speed = 1.0
    for _ in range(200):                       # past a whole turn of every plane on
        s.integrate(0.1)
    assert max(s.phases) > 2 * np.pi
    want = _drawn(s)
    assert any(f != 1.0 for f, _ in want)
    r.loaded_patch.save_as("Turned")
    s.ang = [0.0] * 6                         # the spin moved away
    r.lib.load("loadable", "turned")
    got = _drawn(shape_of(r.view))
    for k, m in want.items():
        assert np.allclose(got[k], m, atol=1e-6), k
    doc = json.loads((tmp_path / "home" / "loadable" / "turned.json").read_text())
    spin = loadable.shape_state(doc)["spin"]
    assert {(x["spin"], x["flat"]) for x in spin["layers"]} == {
        k for k in G.spin_keys(CELESTIAL) if k != (1.0, False)}


def test_phase_offsets_released_together_leave_the_spin_where_it_was(tmp_path):
    r = boot(tmp_path / "home")
    reg = r.reg
    reg["shape.1.form"].set(3)
    reg["shape.1.rotate"].set(False)
    settle(r)
    s = shape_of(r.view)
    s.ang = [0.3, -0.2, 0.5, 0.7, 0.4, -0.6]
    start = s.spin_matrix()
    xy, xw = reg["shape.1.phase.XY"], reg["shape.1.phase.XW"]
    for _ in range(3):                        # two routes offset XY and XW
        xy.modulate(0.2)
        xw.modulate(0.15)
        reg.apply()
    assert not np.allclose(s.spin_matrix(), start)
    reg.apply()                               # both let go in the same frame
    assert np.allclose(s.spin_matrix(), start, atol=1e-9)
