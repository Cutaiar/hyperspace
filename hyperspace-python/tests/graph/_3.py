"""Helpers the delay, resize, matte, cut and segment tests of this part share."""

from __future__ import annotations

import numpy as np
from support.graph_faces import Still, _faces, _fbo, _media, _px, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import view
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, CutState, MatteState, ResizeState, ShapeState

RESIZE = {"kind": "resize"}
WIDE = (160, 90)


def wired_renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    """A renderer over a wired frame: `pairs`, then the factory frame's wires."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_node_counts(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=nodes), effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def resize_views(ctx, size, n=2):
    return [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]


def draw_frame(ctx, r, s, vs, size, k=0):
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]


def resize_state(**kw) -> view.ViewState:
    return _faces(nodes={"resize.1": ResizeState(**kw)})


def own(r, size=None):
    """The resize's own-size frame targets (their keys), or the one at `size`."""
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "resize.1#own"]
    if size is None:
        return keys
    return r._frames[("resize.1#own", size)][0]


def half_floats(tex) -> np.ndarray:
    w, h = tex.size
    return np.frombuffer(tex.read(), np.float16).reshape(h, w, 4)[::-1].astype(float)


# ---------------------------------------------------------------- mattes and cuts

WHITE = (255, 255, 255)
BLACK = (0, 0, 0)
SIZE = (64, 48)
COLOUR = (200, 100, 50)
BLUE = (0, 0, 255)
CUT = {"kind": "cut"}
MATTE = {"kind": "matte"}
COMPOSITE = {"kind": "composite"}
# channel a: the mask's picture (dark left, bright right); b: what is cut;
# c: what lies under
MASKED = [("channel.a", "matte.1.image"), ("matte.1", "cut.1.mask"), ("channel.b", "cut.1.image")]


def matte_state(**kw) -> view.ViewState:
    resize = kw.pop("resize", None)
    s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                              "matte.1": MatteState(**kw)})
    if resize is not None:
        s.nodes["resize.1"] = resize
    return s


def halves(left, right, w=64, h=48, alpha=(255, 255)) -> np.ndarray:
    px = _rgba(w, h, left, right=right)
    px[:, : w // 2, 3] = alpha[0]
    px[:, w // 2:, 3] = alpha[1]
    return px


def passes(out) -> tuple[bool, bool]:
    """(the left half white, the right half white) - each else black."""
    h, w = out.shape[:2]
    lo, ro = out[h // 2, w // 4, :3], out[h // 2, 3 * w // 4, :3]
    for px in (lo, ro):
        assert tuple(px) in (WHITE, BLACK), px
    return tuple(lo) == WHITE, tuple(ro) == WHITE


def cut_sources(**over):
    got = {"a": Still(halves((20, 20, 20), (230, 230, 230))),
           "b": Still(_rgba(*SIZE, COLOUR)), "c": Still(_rgba(*SIZE, BLUE))}
    got.update(over)
    return _media(**{k: v for k, v in got.items() if v is not None})


def cut_renderer(ctx, media, pairs, nodes=(CUT, MATTE)):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)),
                        effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def cut_state(cut=None, matte=None, resize=None) -> view.ViewState:
    s = view.ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                              "matte.1": matte or MatteState(),
                              "cut.1": cut or CutState()})
    if resize is not None:
        s.nodes["resize.1"] = resize
    return s


def cut_draw(ctx, r, s, size=SIZE, n=2):
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(vs[1].target)


def cut_px(r, key="cut.1#cut") -> np.ndarray:
    """The cut's own picture (its frame target), rows top first."""
    tex = r._frames[key][0]
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def left_right(px):
    h, w = px.shape[:2]
    return px[h // 2, w // 4], px[h // 2, 3 * w // 4]


def top_bottom(px):
    h, w = px.shape[:2]
    return px[h // 4, w // 2], px[3 * h // 4, w // 2]


def left_half(w=32, h=24) -> np.ndarray:
    """A matte passing the left half (rows top first, as a worker's)."""
    m = np.zeros((h, w), np.uint8)
    m[:, : w // 2] = 255
    return m
