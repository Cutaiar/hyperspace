"""The forces set's field patches (`spawnable/forces/force-fall.json`,
`force-well.json`, `force-gravity.json`) as numbers: each lands on a zero
field, its outlet is read back through the grey promotion, and the push it
adds points where its knobs say; gravity's grows from frame to frame."""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
from support.graph_faces import _faces, _fbo, _px

from hyperspace import graph as G

ROOT = Path(__file__).resolve().parents[2] / "spawnable" / "forces"
ZERO = 9    # the test's own Point and Scale, numbered clear of the patch's


def pushed(ctx, name: str, values: dict, frames: int = 3) -> np.ndarray:
    """The patch's outlet, (rows, cols, xy), after `frames` frames 1/30 s
    apart, with its inlet fed a zero vector field (a Point scaled by 0) and
    `values` over its own."""
    from hyperspace.fx import FxState
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import Renderer

    doc = json.loads((ROOT / f"{name}.json").read_text())
    inlet = next(p for p in doc["ports"] if "to" in p)
    outlet = next(p for p in doc["ports"] if "from" in p)
    assert inlet["type"] == outlet["type"] == G.FIELD
    section = {"frame": "wired",
               "nodes": [*doc["nodes"], {"kind": "effect", "file": "point", "instance": ZERO},
                         {"kind": "effect", "file": "scale", "instance": ZERO}],
               "wires": [{"from": "shape.1", "to": "scene.geometry"},
                         {"from": f"point.{ZERO}.slot.1", "to": f"scale.{ZERO}.slot.1.image"},
                         {"from": f"scale.{ZERO}.slot.1", "to": inlet["to"]},
                         *doc["wires"],
                         {"from": outlet["from"], "to": "output.1.image"}]}
    spec = G.read_graph(section, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.wiring = spec.wiring()
    r.fx.state.hold(spec.effect_names())
    for pid, v in {**doc["values"], f"point.{ZERO}.on": True, f"scale.{ZERO}.on": True,
                   f"scale.{ZERO}.mul": 0.0, **values}.items():
        node, key = pid.rsplit(".", 1)
        r.fx.state.values[node].update({key: v})
    vs = [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120))]
    for k in range(frames):
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0 + k / 30)
    assert ctx.error == "GL_NO_ERROR" and not r.fx.errors, r.fx.errors
    return (_px(vs[0].target)[..., :2].astype(float) / 255 - 0.5) * 2


@pytest.mark.slow
@pytest.mark.parametrize(("angle", "way"), [(4.7124, (0.0, -1.0)), (0.0, (1.0, 0.0))])
def test_fall_adds_one_push_everywhere_along_its_angle(ctx, angle, way):
    v = pushed(ctx, "force-fall", {"line.1.angle": angle, "scale.1.mul": 0.5})
    assert np.allclose(v, np.multiply(way, 0.5), atol=0.02)


@pytest.mark.slow
def test_well_pulls_toward_its_point_and_fades_to_nothing_past_its_reach(ctx):
    v = pushed(ctx, "force-well", {"scale.2.mul": -0.8})
    row, col = v[60, :, 0], v[:, 80, 1]
    # either side of the Point the push points back at it
    assert (row[50:78] > 0.05).all() and (row[83:110] < -0.05).all()
    assert (col[30:58] < -0.05).all() and (col[63:90] > 0.05).all()
    # strongest near the Point, 0 past 0.4 frame heights (48 px of 120)
    assert abs(row[75]) > abs(row[50]) and abs(col[56]) > abs(col[30])
    assert np.allclose(row[:28], 0, atol=0.01) and np.allclose(row[132:], 0, atol=0.01)
    assert np.allclose(col[:8], 0, atol=0.01) and np.allclose(col[112:], 0, atol=0.01)


@pytest.mark.slow
def test_gravity_adds_a_push_that_builds_up_every_sixtieth(ctx):
    # kept whole: the first frame adds 0.05, each 1/30 s after it two sixtieths more
    knobs = {"scale.1.mul": 0.05, "accumulate.1.keep": 1.0}
    for frames, y in ((1, -0.05), (3, -0.25)):
        v = pushed(ctx, "force-gravity", knobs, frames)
        assert np.allclose(v[..., 1], y, atol=0.01) and np.allclose(v[..., 0], 0, atol=0.01)
