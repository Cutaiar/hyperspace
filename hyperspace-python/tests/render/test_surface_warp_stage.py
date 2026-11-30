"""Step 6 for a warped slice: drawn as its mesh. A grid that bends nothing draws as the pin
does through its homography; a known bend lands known pixels; the mesh shows each window
pixel the picture's point `evaluate` puts there, within a pixel; slices stay in list order
and masks over them; the buffers are kept, and made again on an edit, a resize and a
reload."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import surfaces as S
from hyperspace.outputs import Handoff, Presenter
from hyperspace.surfaces import Grid, Mask, Slice, Surface

moderngl = pytest.importorskip("moderngl")

W, H = 80, 60
PIN = ((0.1, 0.05), (0.85, 0.15), (0.95, 0.9), (0.05, 0.8))
LEFT = ((0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0))
SQUARE = ((0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75))


def _quadrants(w: int = W, h: int = H) -> np.ndarray:
    """Top row first: red top-left, green top-right, blue bottom-left, white bottom-right."""
    px = np.zeros((h, w, 4), np.uint8)
    px[..., 3] = 255
    px[: h // 2, : w // 2, 0] = 255
    px[: h // 2, w // 2:, 1] = 255
    px[h // 2:, : w // 2, 2] = 255
    px[h // 2:, w // 2:, :3] = 255
    return px


class Rig:
    def __init__(self, ctx, picture: np.ndarray):
        self.ctx = ctx
        self.h, self.w = picture.shape[:2]
        self.src = ctx.texture((self.w, self.h), 4, np.ascontiguousarray(picture[::-1]).tobytes())
        self.out = ctx.framebuffer(color_attachments=[ctx.texture((self.w, self.h), 4)])
        self.pres = Presenter(ctx)

    def show(self, surface: Surface, **more) -> np.ndarray:
        ho = Handoff(self.src, (self.w, self.h), (0, 0, self.w, self.h), surface=surface, **more)
        self.pres.present(ho, (self.w, self.h), target=self.out)
        assert self.ctx.error == "GL_NO_ERROR"
        img = np.frombuffer(self.out.read(components=4), np.uint8)
        return img.reshape(self.h, self.w, 4)[::-1].astype(int)


@pytest.fixture
def rig(ctx):
    r = Rig(ctx, _quadrants())
    yield r
    r.pres.release()


def _at(img: np.ndarray, x: float, y: float) -> np.ndarray:
    h, w = img.shape[:2]
    return img[min(int(y * h), h - 1), min(int(x * w), w - 1)]


def test_a_grid_that_bends_nothing_draws_as_the_pin_does(rig):
    for masks in ((), (Mask(SQUARE),), (Mask(SQUARE, feather=6.0, invert=True),)):
        flat = rig.show(Surface(slices=(Slice(dst=PIN),), masks=masks))
        for curve in S.CURVES:
            warped = rig.show(Surface(slices=(S.warped(Slice(dst=PIN), 3, 2, curve),), masks=masks))
            assert np.abs(warped - flat).max() <= 1


def test_a_grid_that_bends_nothing_draws_as_the_pin_does_on_a_see_through_ground(rig):
    two = (Slice(dst=LEFT), Slice(src=SQUARE, dst=PIN))
    flat = rig.show(Surface(slices=two), bg_alpha=0.0)
    warped = rig.show(Surface(slices=(two[0], S.warped(two[1], 2, 2))), bg_alpha=0.0)
    assert np.abs(warped - flat).max() <= 1


def test_a_known_bend_lands_known_pixels(rig):
    """The middle column of a 2 × 1 linear grid pushed right by a tenth: the picture's
    middle, where red meets green, lands at 0.6 of the window, and each half is stretched
    or squeezed evenly."""
    off = [(0.0, 0.0), (0.1, 0.0), (0.0, 0.0)] * 2
    sl = Slice(grid=Grid(2, 1, "linear", tuple(off)))
    assert S.evaluate(sl, 0.5, 0.3) == pytest.approx((0.6, 0.3))
    img = rig.show(Surface(slices=(sl,)))
    for y in (0.1, 0.4):
        assert tuple(_at(img, 0.57, y)[:3]) == (255, 0, 0)
        assert tuple(_at(img, 0.63, y)[:3]) == (0, 255, 0)
    for y in (0.6, 0.9):
        assert tuple(_at(img, 0.57, y)[:3]) == (0, 0, 255)
        assert tuple(_at(img, 0.63, y)[:3]) == (255, 255, 255)
    row = img[int(0.25 * H), :, 0]
    assert (row[1: int(0.6 * W) - 1] == 255).all() and (row[int(0.6 * W) + 1: -1] == 0).all()


def test_each_window_pixel_shows_the_point_the_curve_puts_there_within_a_pixel(ctx):
    """A picture whose red is its column and green its row: each covered window pixel reads
    back the picture point it shows, and `evaluate` puts that point within a pixel of it."""
    n = 256
    ramp = np.zeros((n, n, 4), np.uint8)
    ramp[..., 0] = np.arange(n)[None, :]
    ramp[..., 1] = np.arange(n)[:, None]
    ramp[..., 3] = 255
    r = Rig(ctx, ramp)
    try:
        off = [(0.0, 0.07 * np.sin(np.pi * c / 4) * (0.5 + 0.5 * row / 2))
               for row in range(3) for c in range(5)]
        sl = Slice(dst=PIN, grid=Grid(4, 2, "spline", tuple(off)))
        img = r.show(Surface(slices=(sl,)))
        worst, seen = 0.0, 0
        for y in range(8, n - 8, 6):
            for x in range(8, n - 8, 6):
                at = S.unbend(sl, ((x + 0.5) / n, (y + 0.5) / n))
                if at is None or not (0.03 < at[0] < 0.97 and 0.03 < at[1] < 0.97):
                    continue
                s = (img[y, x, 0] + 0.5) / n, (img[y, x, 1] + 0.5) / n
                p = np.array(S.evaluate(sl, *s)) * n
                worst = max(worst, float(np.hypot(p[0] - x - 0.5, p[1] - y - 0.5)))
                seen += 1
        assert seen > 600 and worst < 1.5
    finally:
        r.pres.release()


def test_slices_stay_in_list_order_whichever_is_warped(rig):
    bent = S.warped(Slice(src=((0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5))), 2, 2)  # green
    red = Slice(src=((0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5)), dst=LEFT)
    under = rig.show(Surface(slices=(bent, red)))
    assert tuple(_at(under, 0.25, 0.5)[:3]) == (255, 0, 0)
    assert tuple(_at(under, 0.75, 0.5)[:3]) == (0, 255, 0)
    over = rig.show(Surface(slices=(red, bent)))
    assert tuple(_at(over, 0.25, 0.5)[:3]) == (0, 255, 0)


def test_masks_lie_over_a_warped_slice(rig):
    s = Surface(slices=(S.warped(Slice(), 2, 2),), masks=(Mask(SQUARE),))
    img = rig.show(s)
    assert tuple(_at(img, 0.3, 0.3)) == (255, 0, 0, 255)
    assert tuple(_at(img, 0.1, 0.1)) == (0, 0, 0, 255)
    clear = rig.show(s, bg_alpha=0.0)
    assert tuple(_at(clear, 0.1, 0.1)) == (0, 0, 0, 0)


def test_the_mesh_is_kept_and_made_again_on_an_edit_a_resize_and_a_reload(rig):
    pres = rig.pres
    sl = S.warped(Slice(dst=PIN), 3, 3)
    s = Surface(slices=(sl,))
    rig.show(s)
    first = pres._meshes[0]
    assert first[0] == (sl, (W, H))
    rig.show(Surface(slices=(S.warped(Slice(dst=PIN), 3, 3),)))     # equal, not the same
    assert pres._meshes[0] is first
    edited = S.with_points(sl, {5: (0.4, 0.3)})
    rig.show(Surface(slices=(edited,)))
    assert pres._meshes[0] is not first and pres._meshes[0][0][0] == edited
    edited_mesh = pres._meshes[0]
    big = rig.ctx.framebuffer(color_attachments=[rig.ctx.texture((W * 2, H * 2), 4)])
    pres.present(Handoff(rig.src, (W, H), (0, 0, W * 2, H * 2), surface=Surface(slices=(edited,))),
                 (W * 2, H * 2), target=big)
    assert pres._meshes[0] is not edited_mesh and pres._meshes[0][0][1] == (W * 2, H * 2)
    before = rig.show(s)
    old = pres._meshes[0]
    pres.on_reload()
    after = rig.show(s)
    assert pres._meshes[0] is not old and np.array_equal(before, after)
    rig.show(Surface(slices=(Slice(dst=PIN),)))                     # no warp left
    assert pres._meshes == {}


def test_a_warped_slices_feather_ramps_in_from_its_border_as_a_flat_ones_does(rig):
    feathered = Slice(dst=LEFT, feather=12.0)
    flat = rig.show(Surface(slices=(feathered,)), bg_alpha=0.0)
    warped = rig.show(Surface(slices=(S.warped(feathered, 2, 2),)), bg_alpha=0.0)
    cover = warped[H // 2, : W // 2, 3]                   # alpha: the cover, on no ground
    assert cover[0] < 40 and cover[W // 4] == 255 and (np.diff(cover[: W // 4]) >= 0).all()
    assert np.abs(warped[..., 3] - flat[..., 3]).max() <= 24


def test_a_warped_slice_that_is_off_is_not_drawn(rig):
    under = Slice(src=SQUARE)
    off = S.warped(Slice(dst=LEFT, on=False), 2, 2)
    assert np.array_equal(rig.show(Surface(slices=(under, off))), rig.show(Surface(slices=(under,))))
    assert rig.pres._meshes == {}
