"""Helpers of the mask-wire tests: the matte graph, its renderer, the
views it draws to and the mask readers."""

from __future__ import annotations

import numpy as np

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches
from support.graph_faces import _fbo, _px, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

MATTE = {"kind": "matte"}
BLACK = (0, 0, 0)
SIZE = (64, 48)
OUT = [("channel.a", "matte.1.image"), ("matte.1", "output.2.image")]


def _views(n=2, size=(64, 48)):
    return [OutputDraw(Switches(), size) for _ in range(n)]


def _renderer(ctx, media=None, pairs=OUT, nodes=(MATTE,)):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)),
                        effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _draw(ctx, r, s, size=SIZE, n=2):
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(vs[1].target)


def _mask(r, name="matte.1"):
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == f"{name}#mask"]
    assert len(keys) == 1, keys
    return r._frames[keys[0]][0]


def _mask_px(tex) -> np.ndarray:
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w)[::-1].astype(int)


def _ramp(w=64, h=48) -> np.ndarray:
    """Black at the left to white at the right."""
    px = _rgba(w, h, BLACK)
    px[..., :3] = np.linspace(0, 255, w).round().astype(np.uint8)[None, :, None]
    return px
