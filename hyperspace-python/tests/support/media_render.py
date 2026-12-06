"""Media render test doubles: the still source, the `MediaState` over fake
sources, and the offscreen renderer and draw helpers."""

from __future__ import annotations

import frame_runs
import numpy as np

from hyperspace import graph as G
from hyperspace.media.channels import MediaState
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState, shape_of
from support.faces_view import faces_view

from .media_channels import EIGHT

RED = (255, 0, 0)


def _rgba(w: int, h: int, top=RED, bottom=None) -> np.ndarray:
    """A w×h still, top row first: `top` above, `bottom` (default: `top`) below."""
    px = np.zeros((h, w, 4), np.uint8)
    px[..., 3] = 255
    px[: h // 2, :, :3] = top
    px[h // 2:, :, :3] = bottom if bottom is not None else top
    return px


class Still:
    """A still that is there at once: the same frame every read."""

    kind, timed, duration, status = "still", False, 0.0, "ready"

    def __init__(self, pixels: np.ndarray):
        self.f = MediaFrame(pixels, 1.0, 0)
        self.reads = 0

    def open(self) -> None:
        pass

    def close(self) -> None:
        pass

    def want(self, t: float) -> None:
        pass

    def latest(self):
        self.reads += 1
        return self.f


def _media(**sources) -> MediaState:
    """The eight channels with `sources` (channel → fake source) on slot 0."""
    by_id = {f"file:/fake/{c}.png": s for c, s in sources.items()}
    m = MediaState(opener=lambda sid, resolver: by_id[sid], letters=EIGHT)
    for c in sources:
        m.assign(c, 0, f"file:/fake/{c}.png")
    m.poll(0.0, 0.0)
    return m


def _fbo(ctx, w, h):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])


def _px(f) -> np.ndarray:
    w, h = f.size
    return np.frombuffer(f.read(components=4), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _renderer(ctx, media=None, pairs=()):
    """A renderer over `media`, hands off, wired with the factory frame and
    `pairs` over it (`frame_runs.over`); `frame(r, **kw)` rewires it with
    `frame_runs.section`'s words `kw` and the same pairs."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    r.pairs = tuple(pairs)
    return frame(r)


def frame(r, **kw):
    """`r` wired with `frame_runs.section(**kw)` and its pairs over it."""
    r.wiring = G.read_graph(frame_runs.over(frame_runs.section(**kw), *r.pairs)).wiring()
    import _eq  # TEMP-EQ
    _ow = G.Wiring(wires=tuple(G.Wire(a.replace("channel.", "media."), b) for a, b in r.pairs), backdrop=kw.get("backdrop", ""))  # TEMP-EQ
    _eq.same(_ow, r.wiring)  # TEMP-EQ
    return r


def _shape(**kw):

    s = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                         yaw=0.4, pitch=0.25, faces=True)})
    shape = shape_of(s)
    for k, v in kw.items():
        setattr(shape if hasattr(shape, k) else s, k, v)
    return s


def _draw(ctx, r, s, size=(96, 64), views=None, frames=1):
    vs = views or [View(Switches(), size, target=_fbo(ctx, *size))]
    for k in range(frames):
        r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]
