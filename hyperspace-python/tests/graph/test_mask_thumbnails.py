"""A GRAPH mask thumbnail is grey and the right way up, and moves no output
pixel and feeds no worker twice."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_segment import (
    SEGMENT,
    FakeWorker,
    _draw,
    _renderer,
    _s,
    _sources,
    _top,
)

from hyperspace import masks
from hyperspace.graphview import MASK_PIC
from hyperspace.outputs import PreviewTextures, thumb_size

MATTE = {"kind": "matte"}
SEG_WANT = {"segment.1": MASK_PIC}
FG_ONLY = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image")]
moderngl = pytest.importorskip("moderngl")


@pytest.fixture(autouse=True)
def _every_frame(monkeypatch):
    """Each wish is copied at once, whatever the thumbnails' rate."""
    monkeypatch.setattr(PreviewTextures, "due", lambda self, name, how, now: True)


def _thumb(r, name) -> np.ndarray:
    """`name`'s thumbnail, top row first, as the page draws it (GL's rows
    turned: `ui_graph._thumb`)."""
    tex = r.thumbs.get(name)
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w, 4)[::-1].astype(int)


def _wanted(ctx, r, s, name_how, n=2, frames=2):
    """Draw `frames` frames with the thumbnails in `name_how` wanted."""
    px = []
    for k in range(frames):
        r.thumbs.want(name_how)
        px = _draw(ctx, r, s, n=n, t=2.0 + k / 60)
    return px


def _halves(px) -> tuple[int, int]:
    """(the top half's mean, the bottom half's) at the middle column."""
    h, w = px.shape[:2]
    return int(px[h // 4, w // 2, 0]), int(px[3 * h // 4, w // 2, 0])


def _is_grey(px) -> bool:
    return bool((px[..., 0] == px[..., 1]).all() and (px[..., 1] == px[..., 2]).all()
                and (px[..., 3] == 255).all())


def test_a_mask_thumbnail_is_its_matte_in_grey_the_right_way_up(ctx):
    r = _renderer(ctx, _sources(), FG_ONLY, worker=FakeWorker(_top()))
    _wanted(ctx, r, _s(), SEG_WANT)
    assert r.thumbs.count == 1 and r.thumbs.shade("segment.1") == 1.0
    assert r.thumbs.size_of("segment.1") == (32, 24)        # the matte's own, not the frame's
    assert tuple(r.thumbs.get("segment.1").size) == thumb_size((32, 24))
    px = _thumb(r, "segment.1")
    assert _is_grey(px)
    top, bottom = _halves(px)
    assert top == 255 and bottom == 0                     # the worker's first rows on top

    # motion's matte is a GL pass's, first row at the bottom: no flip, and
    # its thumbnail matches what its promotion shows
    pairs = [("channel.a", "segment.1.image"), ("segment.1.mask", "output.2.image")]
    r = _renderer(ctx, _sources(), pairs)
    out = _wanted(ctx, r, _s(mode=1), SEG_WANT)
    px = _thumb(r, "segment.1")
    assert _is_grey(px)
    assert abs(px[..., 0].mean() - out[1][..., 0].mean()) < 2.0

    # a segment making no matte has no thumbnail and no feed
    w = FakeWorker(_top())
    r = _renderer(ctx, _sources(), FG_ONLY, worker=w)
    _wanted(ctx, r, _s(on=False), SEG_WANT)
    assert r.thumbs.count == 0 and w.submits == []        # off: the worker stays asleep
    assert r.thumbs.shade("segment.1") == 0.0


def test_a_wanted_thumbnail_changes_no_output_and_costs_no_readback(ctx, monkeypatch):
    pairs = [("channel.a", "segment.1.image"), ("segment.1.fg", "output.2.image"),
             ("channel.a", "matte.1.image"), ("matte.1", "output.3.image")]
    nodes = (SEGMENT, MATTE)
    plain = _renderer(ctx, _sources(), pairs, nodes=nodes, worker=FakeWorker(_top()))
    want = _renderer(ctx, _sources(), pairs, nodes=nodes, worker=FakeWorker(_top()))
    s = _s()
    for k in range(3):
        t = 2.0 + k / 60
        a = _draw(ctx, plain, s, n=3, t=t)
        want.thumbs.want({**SEG_WANT, "matte.1": MASK_PIC})
        b = _draw(ctx, want, s, n=3, t=t)
        for pa, pb in zip(a, b, strict=True):
            assert np.array_equal(pa, pb), k
    assert want.thumbs.count == 2 and plain.thumbs.count == 0

    reads: list[int] = []
    real = masks.MaskPasses.readback

    def counting(self, *a, **kw):
        reads.append(1)
        return real(self, *a, **kw)

    monkeypatch.setattr(masks.MaskPasses, "readback", counting)
    w = FakeWorker(_top())
    r = _renderer(ctx, _sources(), FG_ONLY, worker=w)
    # the input is a still on a channel, so its frame id does not move and
    # the worker is fed once, by the shortcut, with or without the thumbnail
    _wanted(ctx, r, _s(), SEG_WANT, frames=3)
    assert len(w.submits) == 1 and reads == []
    assert "segment.1#fit" not in r._frames                 # nothing refitted for the thumbnail
    assert r.thumbs.repainted == 0
