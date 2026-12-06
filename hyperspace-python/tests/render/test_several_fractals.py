"""Every shape node that is a fractal dives on its own: the app's dive steps
run for each, against its own params, its own world object and its own undo
framing, and a save keeps each one's fractal settings and dive under its id."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from support.undo import boot, settle

from hyperspace import app, deck, fractal, geometry, loadable
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.control import Control
from hyperspace.params import build_registry, declare_nodes
from hyperspace.view import ShapeState, ViewState

SPONGE = geometry.shape_index("Menger sponge")


def _two() -> tuple[ViewState, object]:
    view = ViewState()
    chain = Analyzer(Analyser())
    reg = build_registry(view, Control(chain), SimpleNamespace(chain=chain))
    declare_nodes(reg, "shape", ["shape.1", "shape.2"])
    for sid in ("shape.1", "shape.2"):
        reg[f"{sid}.form"].set(SPONGE)
        reg[f"{sid}.frac_dive"].set(1.5 if sid == "shape.2" else 0.0)
    return view, reg


def _frames(view, reg, n: int, dt: float = 0.1) -> None:
    h = SimpleNamespace(view=view, world=None)
    for _ in range(n):
        reg.apply()
        view.integrate(dt)
        app._space(h, reg)
        app._reroot(h, reg, dt)


def test_each_fractal_shape_dives_through_its_own_params():
    view, reg = _two()
    one, two = view.nodes["shape.1"], view.nodes["shape.2"]
    assert isinstance(one, ShapeState) and isinstance(two, ShapeState)
    _frames(view, reg, 80)
    assert two.dive.path and not one.dive.path          # only the diving one went in
    # the re-root moved shape.2's scale back down its band, onto its own base
    assert reg["shape.2.scale"].base == pytest.approx(two.zoom)
    assert reg["shape.1.scale"].base == pytest.approx(1.0)
    assert one.zoom == pytest.approx(1.0)


def test_the_undo_framing_is_each_shapes_own():
    view, reg = _two()
    _frames(view, reg, 60)
    frame = deck.DiveFrame(view)
    assert set(frame.ids) == {pid for sid in ("shape.1", "shape.2")
                              for pid in (*fractal.place_ids(sid), *fractal.turn_ids(sid))}
    took = frame.take()
    assert set(took) == {"shape.1", "shape.2"}
    assert took["shape.2"]["cell"][0] > 0 and took["shape.1"]["cell"][0] == 0
    view.nodes["shape.2"].dive.frame[:] = 9.0
    frame.put(took)
    assert list(view.nodes["shape.2"].dive.frame) == list(took["shape.2"]["frame"])
    # a diving shape's own follows are kept, whichever other shape stands still
    later = frame.take()
    later["shape.2"] = {**later["shape.2"], "diving": True}
    assert deck.DiveFrame.continues(took, later)
    assert not deck.DiveFrame.continues(took, {"shape.1": later["shape.1"]})


def test_a_save_keeps_each_shapes_fractal_and_dive_under_its_id(tmp_path):
    r = boot(tmp_path / "home")
    r.reg["shape.1.form"].set(SPONGE)
    settle(r)
    lp = r.loaded_patch
    assert lp._fractal_part("shape.1") == {"detail": 1.0, "far": 0.0, "near": 0.0, "dive": 0.0}
    r.reg["shape.1.frac_detail"].set(1.5)
    doc = json.loads(loadable.dumps(lp.document("p")))
    own = loadable.shape_state(doc, "shape.1")
    assert own["fractal"]["detail"] == 1.5 and "spin" in own
    assert not any(loadable.is_fractal_id(k) for k in doc["values"])
    assert loadable.is_fractal_id("shape.2.frac_far") and not loadable.is_fractal_id("shape.2.far")
