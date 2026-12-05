"""Stills decoded once on the pool: never on the caller, never waited for."""

from __future__ import annotations

import threading
import time

import numpy as np
import pytest
from PIL import Image
from support.media_render import RED, Still, _draw, _media, _renderer, _rgba

from hyperspace.media import source, still
from hyperspace.media.frame import MediaFrame, to_rgba
from hyperspace.view import SHAPE, ShapeState
from tools.migration.graphmigrate import wired_wiring


def _wait(s):
    deadline = time.monotonic() + 5.0
    while s.status == source.FETCHING and time.monotonic() < deadline:
        time.sleep(0.01)


def test_a_still_is_fetching_then_ready_after_one_pool_decode(monkeypatch, tmp_path):
    def slow(path, cap):
        time.sleep(0.3)
        return to_rgba(np.zeros((4, 4, 3), np.uint8))

    monkeypatch.setattr(still, "_load", slow)
    s = still.StillSource("file:x.png", tmp_path / "x.png")
    t0 = time.monotonic()
    s.open()
    assert time.monotonic() - t0 < 0.02
    assert s.latest() is None and s.status == source.FETCHING
    deadline = time.monotonic() + 1.0
    while s.status == source.FETCHING and time.monotonic() < deadline:
        time.sleep(0.01)
    assert s.status == source.READY and s.latest().size == (4, 4)
    s.close()


def test_a_huge_still_is_capped(tmp_path):
    p = tmp_path / "big.png"
    Image.new("RGB", (4000, 3000), (10, 20, 30)).save(p)
    s = still.StillSource("file:big.png", p)
    s.open()
    _wait(s)
    assert s.latest().size == (1440, 1080)
    s.close()


@pytest.mark.slow
def test_a_heic_still_opens(tmp_path):
    pillow_heif = pytest.importorskip("pillow_heif")
    p = tmp_path / "a.heic"
    pillow_heif.from_pillow(Image.new("RGB", (32, 16), (200, 100, 50))).save(str(p))
    s = still.StillSource("file:a.heic", p)
    s.open()
    _wait(s)
    assert s.status == source.READY and s.latest().pixels.shape == (16, 32, 4)
    s.close()


@pytest.mark.slow
def test_a_still_that_will_not_decode_is_an_error(tmp_path):
    p = tmp_path / "bad.png"
    p.write_text("not an image")
    s = still.StillSource("file:bad.png", p)
    s.open()
    _wait(s)
    assert s.status.startswith("error: ")
    assert s.latest() is None
    s.close()


class Late(Still):
    """A still whose decode lands on another thread `delay` s after `start`:
    None until then — the frame thread must draw on without it."""

    def __init__(self, pixels: np.ndarray):
        super().__init__(pixels)
        self.ready: MediaFrame | None = None

    def start(self, delay: float) -> threading.Thread:
        def land():
            time.sleep(delay)
            self.ready = self.f
        t = threading.Thread(target=land, name="media-fake-late", daemon=True)
        t.start()
        return t

    def latest(self):
        self.reads += 1
        return self.ready


def _back(r, c: str = "a"):
    """`r` with channel `c` wired under the scene."""
    from dataclasses import replace

    r.old_wiring = replace(r.old_wiring, backdrop=c, backdrop_history=False)
    r.wiring = wired_wiring(r.old_wiring, "off")
    return r


def _empty(**kw):
    """A view with nothing of the shape drawn."""
    from hyperspace.view import ViewState

    return ViewState(**kw, nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)})


@pytest.mark.slow
def test_the_render_never_waits_for_a_still(ctx):
    late = Late(_rgba(16, 9))
    r = _back(_renderer(ctx, _media(a=late)))
    s = _empty()
    _draw(ctx, r, s)                                    # programs built, graph made
    t0 = time.perf_counter()
    late.start(0.3)
    for _ in range(20):
        (pic,) = _draw(ctx, r, s)
    took = time.perf_counter() - t0
    assert took < 0.3, took
    assert late.ready is None and (pic[..., :3] == 0).all()
    deadline = time.monotonic() + 3.0
    while late.ready is None and time.monotonic() < deadline:
        time.sleep(0.01)
    (pic,) = _draw(ctx, r, s)
    assert (pic[..., :3] == RED).all()
