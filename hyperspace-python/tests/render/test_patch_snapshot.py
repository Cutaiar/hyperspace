"""A patch's thumbnail is a small copy of its deck's picture, read back without a wait on the
GPU, encoded and written off the frame thread."""

from __future__ import annotations

import io
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.thumbnails import SIZE, S, _px, _renderer, _views

from hyperspace import patchthumb
from hyperspace.library import Library, thumb_path
from hyperspace.outputs import SHOT_PX, SHOTS, Snapshot, thumb_size

moderngl = pytest.importorskip("moderngl")


def _picture(ctx, size=(1920, 1080)):
    """A texture of `size`: red in its top half, green in its bottom (GL's rows: bottom first)."""
    w, h = size
    px = np.zeros((h, w, 4), np.uint8)
    px[: h // 2] = (0, 255, 0, 255)
    px[h // 2:] = (255, 0, 0, 255)
    return ctx.texture(size, 4, px.tobytes())


def _no_blocking_reads(monkeypatch):
    """A texture's or a framebuffer's `read()` waits for the GPU: neither may be called."""
    def blocked(*a, **k):
        raise AssertionError("a blocking read in the frame")
    monkeypatch.setattr(moderngl.Texture, "read", blocked)
    monkeypatch.setattr(moderngl.Framebuffer, "read", blocked)


def test_a_snapshot_is_a_thumbnail_sized_copy_read_from_a_pixel_buffer(ctx, monkeypatch):
    snap = Snapshot(ctx)
    src = _picture(ctx)
    target = ctx.framebuffer(color_attachments=[ctx.texture((8, 8), 4)])
    target.use()
    _no_blocking_reads(monkeypatch)
    assert snap.start("a", src)
    assert ctx.fbo is target                       # the frame's target is bound again
    assert snap.flying == 1
    ((key, size, data),) = snap.collect()
    assert key == "a" and size == (SHOT_PX, 180) == thumb_size((1920, 1080), SHOT_PX)
    assert len(data) == size[0] * size[1] * 4 and snap.flying == 0
    px = np.frombuffer(data, np.uint8).reshape(180, 320, 4)
    assert tuple(px[10, 160]) == (0, 255, 0, 255)                 # GL's rows: the bottom first
    assert tuple(px[170, 160]) == (255, 0, 0, 255)
    assert snap.collect() == [] and snap.error == ""

    # a picture smaller than a thumbnail is not scaled up, and of another shape keeps it
    assert snap.start("small", _picture(ctx, (96, 64)))
    assert snap.start("tall", _picture(ctx, (540, 960)))
    assert not snap.start("third", src)                           # `SHOTS` in flight at most
    assert snap.flying == SHOTS
    assert [(k, s) for k, s, _ in snap.collect()] == [("small", (96, 64)), ("tall", (180, 320))]
    snap.close()
    assert ctx.error == "GL_NO_ERROR"


def test_the_png_is_opaque_and_the_right_way_up():
    from PIL import Image

    px = np.zeros((4, 6, 4), np.uint8)
    px[:2] = (0, 255, 0, 0)                        # the bottom rows, see-through
    px[2:] = (255, 0, 0, 255)
    im = Image.open(io.BytesIO(patchthumb.encode((6, 4), px.tobytes())))
    assert im.format == "PNG" and im.size == (6, 4) and im.mode == "RGB"
    assert im.getpixel((0, 0)) == (255, 0, 0) and im.getpixel((0, 3)) == (0, 255, 0)


def test_a_renderer_asked_starts_the_snapshot_at_its_frames_end_and_draws_the_same(
        ctx, monkeypatch):
    r = _renderer(ctx)
    views = _views(ctx)
    for k in range(3):
        r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0 + k / 60)
    plain = [_px(v.target) for v in views]
    stats = {k: v for k, v in r.stats.items() if k != "gpu_ms"}

    r2 = _renderer(ctx)
    r2.shot = snap = Snapshot(ctx)
    views2 = _views(ctx)
    for k in range(3):
        if k == 2:
            r2.want_shot("look")
        read, fread = moderngl.Texture.read, moderngl.Framebuffer.read
        _no_blocking_reads(monkeypatch)
        r2.draw_outputs(S, *SIZE, 1.0, views2, t_now=1.0 + k / 60)
        monkeypatch.setattr(moderngl.Texture, "read", read)
        monkeypatch.setattr(moderngl.Framebuffer, "read", fread)
    assert r2.shot_wants == [] and r2.shot_error == ""
    for a, b in zip(plain, [_px(v.target) for v in views2], strict=True):
        np.testing.assert_array_equal(a, b)        # the outputs are the bytes they were
    assert {k: v for k, v in r2.stats.items() if k != "gpu_ms"} == stats
    ((key, size, data),) = snap.collect()
    assert key == "look" and size == SIZE          # never above the picture's own size
    shot = np.frombuffer(data, np.uint8).reshape(SIZE[1], SIZE[0], 4)
    out1 = plain[0].reshape(SIZE[1], SIZE[0], 4)
    assert shot[..., :3].any() and (shot[..., 3] == 255).all()
    # output 1's picture, before its window's dim: the same picture, softened by the pass
    lit = lambda a: a[..., :3].astype(float).mean()
    assert abs(lit(shot) - lit(out1)) < 6.0


def test_the_snapshot_is_the_decks_picture_whatever_the_window_does_to_it(ctx):
    from hyperspace.outputs import OutputDraw, Switches

    def shot_of(switches):
        r = _renderer(ctx)
        r.shot = snap = Snapshot(ctx)
        r.want_shot("k")
        view = OutputDraw(switches, SIZE,
                          target=ctx.framebuffer(color_attachments=[ctx.renderbuffer(SIZE, 4)]))
        r.draw_outputs(S, *SIZE, 1.0, [view], t_now=1.0)
        ((_k, _size, data),) = snap.collect()
        return np.frombuffer(data, np.uint8)

    plain = shot_of(Switches())
    dark = shot_of(Switches(dim=0.0, flip_x=True))
    assert plain.reshape(-1, 4)[:, :3].any()
    np.testing.assert_array_equal(plain, dark)


def test_an_ask_nothing_can_answer_is_dropped_and_costs_no_frame(ctx):
    r = _renderer(ctx)
    views = _views(ctx)
    r.want_shot("k")                               # no `Snapshot` handed over
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    assert r.shot_wants == []

    class Broken:
        def start(self, key, src):
            raise RuntimeError("the readback is broken")
    r.shot = Broken()
    r.want_shot("k")
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.1)          # never raises into the frame
    assert "broken" in r.shot_error


def test_a_save_ends_as_a_png_beside_the_patch(ctx, tmp_path):
    """The whole road: the library's ask, the deck's renderer, the snapshot, the worker's write."""
    from PIL import Image

    lib = Library(tmp_path, period=0.0)
    owner = object()
    lib.loaded_patch = owner
    path = tmp_path / "loadable" / "look.json"
    path.parent.mkdir()
    path.write_text("{}")
    r = _renderer(ctx)
    other = NS(loaded_patch=object(), renderer=NS(want_shot=lambda key: pytest.fail("not its deck")))
    thumbs = patchthumb.PatchThumbs(lib, lambda: [other, NS(loaded_patch=owner, renderer=r)],
                                    Snapshot(ctx))
    views = _views(ctx)

    lib.want_thumb(path)
    assert not thumbs.begin_frame()                # the ask goes to the deck that saved
    assert r.shot_wants == [path]
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.0)
    assert not thumb_path(path).exists()           # nothing read back in the frame it was asked
    thumbs.begin_frame()                           # the next frame collects; a worker writes
    thumbs.wait()
    with Image.open(thumb_path(path)) as im:
        assert im.format == "PNG" and im.size == SIZE
        assert np.asarray(im.convert("RGB")).any()
    assert thumbs.error == "" and sorted(p.name for p in path.parent.iterdir()) == [
        "look.json", "look.png"]
    # the deck off air waiting for one is said, so its host draws it
    off = NS(loaded_patch=owner, renderer=r)
    lib.want_thumb(path)
    thumbs.decks = lambda: [off]
    assert thumbs.begin_frame(off)
    r.draw_outputs(S, *SIZE, 1.0, views, t_now=1.1)
    assert not thumbs.begin_frame(off)
    thumbs.wait()
    thumbs.close()
