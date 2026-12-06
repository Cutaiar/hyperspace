"""Helpers of the segment tests: a fake worker, the renderer wired over it,
the view state and the draw/read helpers."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from hyperspace import graph as G
from hyperspace import view
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, SegmentState, ShapeState
from support.graph_faces import Still, _fbo, _media, _px, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

SEGMENT = {"kind": "segment"}
FIXTURE = Path(__file__).parent.parent / "fixtures" / "presets" / "segment-motion.json"

SIZE = (64, 48)
COLOUR = (200, 100, 50)
BLUE = (0, 0, 255)


class FakeWorker:
    """The worker's shape (segment.SegmentWorker) with a matte the test
    sets: what it was fed, by index and quality, and whether it is closed."""

    def __init__(self, result: np.ndarray | None = None):
        self.submits: list[tuple[np.ndarray, int, str]] = []
        self.error = ""
        self.closed = False
        self.index = 0
        self.result = None
        if result is not None:
            self.set(result)

    def set(self, mask: np.ndarray) -> None:
        self.index += 1
        self.result = (mask, self.index, (mask.shape[1], mask.shape[0]))

    def wants(self) -> bool:
        return not self.closed

    def input_size(self, src, quality=None):
        return (32, 24)

    def submit(self, frame, index, quality=None):
        self.submits.append((np.array(frame), index, quality))

    def latest(self):
        return self.result

    def said(self) -> str:
        return self.error or ("fake fast" if self.result else "waiting for fake fast")

    def stop(self) -> None:
        self.closed = True

    def close(self, timeout: float = 1.0) -> None:
        self.closed = True

    alive = False


def _top(w=32, h=24) -> np.ndarray:
    """A matte passing the top half, rows top first (the orientation's)."""
    m = np.zeros((h, w), np.uint8)
    m[: h // 2] = 255
    return m


def _renderer(ctx, media, pairs, nodes=(SEGMENT,), worker=None, cfg=None):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    made: list[str] = []
    if worker is not None:
        r.segment_cfg = {} if cfg is None else cfg

        def factory(c, name):
            made.append(name)
            return worker

        r.segment_factory = factory
    r.made = made
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)),
                        effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _s(**seg) -> view.ViewState:
    from hyperspace.view import ViewState

    return ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                            "segment.1": SegmentState(**seg)})


def _draw(ctx, r, s, size=SIZE, n=2, t=2.0, views=None):
    vs = views or [OutputDraw(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]
    r.draw_outputs(s, *size, 1.0, vs, t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]


def _sources(**over):
    got = {"a": Still(_rgba(*SIZE, COLOUR)), "c": Still(_rgba(*SIZE, BLUE))}
    got.update(over)
    return _media(**{k: v for k, v in got.items() if v is not None})
