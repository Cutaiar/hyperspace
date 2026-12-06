"""The graph-faces GL harness: fake stills over a real `MediaState`, a
renderer wired from a section's pairs, and the framebuffer helpers that read
what it drew."""

from __future__ import annotations

import frame_runs
import numpy as np
import pytest

from hyperspace import graph as G
from hyperspace.media.channels import MediaState
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState
from support.faces_view import faces_view

from .media_channels import EIGHT

moderngl = pytest.importorskip("moderngl")

RED = (255, 0, 0)


def _rgba(w: int, h: int, colour=RED, right=None) -> np.ndarray:
    px = np.zeros((h, w, 4), np.uint8)
    px[..., 3] = 255
    px[..., :3] = colour
    if right is not None:
        px[:, w // 2:, :3] = right
    return px


class Still:
    """A still that is there at once (or, `gone`, a feed lost)."""

    kind, timed, duration, status = "still", False, 0.0, "ready"

    def __init__(self, pixels: np.ndarray):
        self.f = MediaFrame(pixels, 1.0, 0)
        self.gone = False

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def want(self, t: float) -> None:
        pass

    def latest(self):
        return None if self.gone else self.f


def _media(**sources) -> MediaState:
    by_id = {f"file:/fake/{c}.png": s for c, s in sources.items()}
    m = MediaState(opener=lambda sid, resolver: by_id[sid], letters=EIGHT)
    for c in sources:
        m.assign(c, 0, f"file:/fake/{c}.png")
    m.poll(0.0, 0.0)
    return m


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _px(f) -> np.ndarray:
    w, h = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _faces(**kw):

    nodes = kw.pop("nodes", {})
    shape = ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4, pitch=0.25,
                          faces=True, lines=False, points=False, bright=2.0, zoom=1.6)
    return faces_view(media_scale=1.0, **kw, nodes={SHAPE: shape, **nodes})


def _empty(**kw):

    nodes = kw.pop("nodes", {})
    return faces_view(**kw, nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                                  **nodes})


def _renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    """A renderer over `media` whose wiring is the factory frame with
    `pairs` wired over it and `nodes` declared (`frame_runs.over`)."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(frame_runs.over(frame_runs.section(), *pairs, nodes=nodes),
                        effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    import _eq  # TEMP-EQ

    from tools.migration import oldsection as O  # TEMP-EQ
    from tools.migration.graphmigrate import wired_wiring  # TEMP-EQ
    _od = lambda x: O.old_id(x) if O.old_id(x) != x else (f"{O.old_id(x.rpartition('.')[0])}.{x.rpartition('.')[2]}" if "." in x else x)  # TEMP-EQ
    _old = [(O.old_id(a), "shape.faces" if b == "shape.1.faces" else _od(b)) for a, b in pairs]  # TEMP-EQ
    _spec = O.read(section(("frame", "fx.image"), *_old, nodes=nodes), effects=set(st.specs))  # TEMP-EQ
    assert not _spec.notes, _spec.notes  # TEMP-EQ
    if ("channel.a", "acid.2.image") not in pairs: _eq.same(wired_wiring(_spec.wiring()), r.wiring)  # TEMP-EQ
    return r


def _draw(ctx, r, s, size=(160, 120), views=None, frames=1):
    vs = views or [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(frames):
        r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]
