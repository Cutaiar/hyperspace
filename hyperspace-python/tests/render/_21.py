"""Helpers of the second-deck tests: a wired colour, delay and read look,
drawn through the real renderer, a hue a frame."""

from __future__ import annotations

import colorsys

import numpy as np
from support.graph_faces import _faces, _fbo, _px

from hyperspace import graph as G
from hyperspace.fx import FxState
from hyperspace.outputs import OutputDraw, Switches

HUES = [0.0, 1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6]


def wired(*pairs, nodes=("colour", "read")):
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": n} for n in nodes] + [{"kind": "delay"}],
            "wires": [{"from": a, "to": b} for a, b in pairs]}


READ = wired(("colour.1.slot.1", "delay.1.image"), ("delay.1", "read.1.slot.1.stack"), ("read.1.slot.1", "output.1.image"),
             ("delay.1", "output.2.image"))


def _spec(section):
    return G.read_graph(section, effects=set(FxState().specs))


def _rig(ctx, section, depth=4, frames=1, values=None):
    from hyperspace.render import Renderer
    from hyperspace.view import DelayState

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = _spec(section)
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["colour.1"].update({"on": True, "saturation": 1.0, "value": 1.0})
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update({"on": True, **v})
    s = _faces()
    s.nodes["delay.1"] = DelayState(depth=depth, frames=frames)
    return r, s


def _draw(ctx, r, s, hue, t):
    r.fx.state.values["colour.1"]["hue"] = hue
    vs = [OutputDraw(Switches(), (32, 24), target=_fbo(ctx, 32, 24)) for _ in range(2)]
    r.draw_outputs(s, 32, 24, 1.0, vs, t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target)[12, 16, :3] for v in vs]


def _hue_rgb(h):
    return np.array([round(c * 255) for c in colorsys.hsv_to_rgb(h, 1.0, 1.0)])
