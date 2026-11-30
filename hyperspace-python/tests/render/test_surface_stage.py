"""Step 6 of a window's present: the picture through a display's surface. A surface that
changes nothing draws byte for byte as none; a pin puts each part of the picture where its
homography says; outside every slice and where a mask lets no light through is the ground;
masks join and cut; slices drawn in list order, each with its feathered edge, an off or
refused one skipped; the test card and the handles; what is made again and what is kept."""

from __future__ import annotations

import numpy as np
import pytest

from hyperspace import surfaces as S
from hyperspace.outputs import MARK_CORNER, MARK_SELECTED, Handoff, Presenter
from hyperspace.surfaces import WHOLE, Mask, Slice, Surface

moderngl = pytest.importorskip("moderngl")

W, H = 80, 60
LEFT = ((0.0, 0.0), (0.5, 0.0), (0.5, 1.0), (0.0, 1.0))
PIN = ((0.1, 0.05), (0.85, 0.15), (0.95, 0.9), (0.05, 0.8))
SQUARE = ((0.25, 0.25), (0.75, 0.25), (0.75, 0.75), (0.25, 0.75))


def _quadrants() -> np.ndarray:
    """W×H, top row first: red top-left, green top-right, blue bottom-left, white
    bottom-right, opaque."""
    px = np.zeros((H, W, 4), np.uint8)
    px[..., 3] = 255
    px[: H // 2, : W // 2, 0] = 255
    px[: H // 2, W // 2:, 1] = 255
    px[H // 2:, : W // 2, 2] = 255
    px[H // 2:, W // 2:, :3] = 255
    return px


@pytest.fixture
def rig(ctx):
    src = ctx.texture((W, H), 4, np.ascontiguousarray(_quadrants()[::-1]).tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    pres = Presenter(ctx)
    yield ctx, src, out, pres
    pres.release()


def _show(rig, **more) -> np.ndarray:
    ctx, src, out, pres = rig
    ho = Handoff(src, (W, H), (0, 0, W, H), **more)
    pres.present(ho, (W, H), target=out)
    assert ctx.error == "GL_NO_ERROR"
    return np.frombuffer(out.read(components=4), np.uint8).reshape(H, W, 4)[::-1]


def _at(img: np.ndarray, x: float, y: float) -> np.ndarray:
    """The pixel at window fractions (x, y) from the top-left."""
    return img[min(int(y * H), H - 1), min(int(x * W), W - 1)].astype(int)


def test_a_surface_that_changes_nothing_is_the_same_bytes_as_none(rig):
    plain = _show(rig)
    assert np.array_equal(plain, _quadrants())
    for s in (Surface(), Surface(on=False, slices=(Slice(dst=PIN),),
                                 masks=(Mask(SQUARE),))):
        assert np.array_equal(_show(rig, surface=s), plain)
    assert rig[3]._stage is None                      # step 6 never ran


def test_a_whole_window_pin_with_a_mask_leaves_the_picture_exact_inside(rig):
    img = _show(rig, surface=Surface(masks=(Mask(((-0.5, -0.5), (1.5, -0.5), (1.5, 1.5),
                                                   (-0.5, 1.5))),)))
    assert np.array_equal(img, _quadrants())


def test_a_pin_onto_the_left_half_squeezes_the_picture_there_and_the_rest_is_ground(rig):
    img = _show(rig, surface=Surface(slices=(Slice(dst=LEFT),)))
    assert tuple(_at(img, 0.12, 0.25)) == (255, 0, 0, 255)       # red, top-left of the half
    assert tuple(_at(img, 0.38, 0.25)) == (0, 255, 0, 255)
    assert tuple(_at(img, 0.12, 0.75)) == (0, 0, 255, 255)
    assert tuple(_at(img, 0.38, 0.75)) == (255, 255, 255, 255)
    assert (img[:, W // 2 + 1:, :3] == 0).all() and (img[:, W // 2 + 1:, 3] == 255).all()


def test_each_part_of_the_picture_lands_where_the_homography_puts_it(rig):
    img = _show(rig, surface=Surface(slices=(Slice(dst=PIN),)))
    h = S.homography(WHOLE, PIN)
    want = {(0.25, 0.25): (255, 0, 0), (0.75, 0.25): (0, 255, 0),
            (0.25, 0.75): (0, 0, 255), (0.75, 0.75): (255, 255, 255)}
    for p, rgb in want.items():
        assert tuple(_at(img, *S.apply(h, p))[:3]) == rgb
    assert tuple(_at(img, 0.02, 0.98)[:3]) == (0, 0, 0)         # outside the pin


def test_a_slice_takes_its_own_part_of_the_picture(rig):
    green = ((0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5))
    img = _show(rig, surface=Surface(slices=(Slice(src=green),)))
    inner = img[3:-3, 3:-3]
    assert (inner[..., 1] == 255).all() and (inner[..., 0] == 0).all()


def test_outside_a_slice_is_see_through_on_a_see_through_ground(rig):
    img = _show(rig, surface=Surface(slices=(Slice(dst=LEFT),)), bg_alpha=0.0)
    assert (img[:, W // 2 + 1:] == 0).all()
    assert (img[:, : W // 2 - 1, 3] == 255).all()


def test_a_mask_lets_light_through_inside_and_an_inverted_one_cuts_it_away(rig):
    inside = _show(rig, surface=Surface(masks=(Mask(SQUARE),)))
    assert tuple(_at(inside, 0.3, 0.3)) == (255, 0, 0, 255)
    assert tuple(_at(inside, 0.1, 0.1)) == (0, 0, 0, 255)
    cut = _show(rig, surface=Surface(masks=(Mask(SQUARE, invert=True),)))
    assert tuple(_at(cut, 0.3, 0.3)) == (0, 0, 0, 255)
    assert tuple(_at(cut, 0.1, 0.1)) == (255, 0, 0, 255)


def test_plain_masks_join_and_an_inverted_one_cuts_from_them(rig):
    a = Mask(((0.0, 0.0), (0.4, 0.0), (0.4, 1.0), (0.0, 1.0)))
    b = Mask(((0.6, 0.0), (1.0, 0.0), (1.0, 1.0), (0.6, 1.0)))
    hole = Mask(((0.0, 0.0), (1.0, 0.0), (1.0, 0.2), (0.0, 0.2)), invert=True)
    img = _show(rig, surface=Surface(masks=(a, b, hole)))
    assert _at(img, 0.2, 0.4)[0] == 255 and _at(img, 0.8, 0.4)[1] == 255      # both pass
    assert _at(img, 0.5, 0.4)[:3].sum() == 0                                    # between them
    assert _at(img, 0.2, 0.1)[:3].sum() == 0 and _at(img, 0.8, 0.1)[:3].sum() == 0


def test_a_feathered_edge_ramps_across_its_width(rig):
    img = _show(rig, surface=Surface(masks=(Mask(((0.5, -1.0), (2.0, -1.0), (2.0, 2.0),
                                                   (0.5, 2.0)), feather=20.0),)))
    row = img[H // 4 * 3, :, 0].astype(int)            # white below: the ramp is in red
    edge = W // 2
    ramp = row[edge - 10: edge + 10]
    assert row[edge - 15] == 0 and row[edge + 15] == 255
    assert (np.diff(ramp) >= 0).all() and 0 < ramp[10] < 255


def test_the_test_card_shows_its_corners_through_the_surface(rig):
    img = _show(rig, testcard=True)
    assert tuple(_at(img, 0.02, 0.02)[:3]) == (255, 38, 38)          # top-left red
    assert _at(img, 0.98, 0.02)[1] == 255 and _at(img, 0.02, 0.98)[2] < 50
    pinned = _show(rig, testcard=True, surface=Surface(slices=(Slice(dst=LEFT),)))
    assert pinned[:, W // 2 + 1:, :3].max() == 0
    assert _at(pinned, 0.48, 0.02)[1] == 255                          # its top-right, green


def test_handles_are_drawn_over_the_picture(rig):
    img = _show(rig, marks=((0.5, 0.5, MARK_SELECTED), (0.2, 0.2, MARK_CORNER)))
    assert tuple(_at(img, 0.5, 0.5)[:3]) == (255, 255, 255)          # filled on white anyway
    ring = img[int(0.2 * H), int(0.2 * W) + 9]
    assert (ring[:3] >= 240).all()
    centre = img[int(0.2 * H), int(0.2 * W)]
    assert tuple(centre[:3]) == (255, 0, 0)                           # the ring is hollow


def test_the_mask_is_made_once_and_again_on_a_change_or_a_resize(rig):
    ctx, src, _, pres = rig
    s = Surface(masks=(Mask(SQUARE),))
    _show(rig, surface=s)
    first = pres._mask[1]
    _show(rig, surface=s)
    assert pres._mask[1] is first
    _show(rig, surface=Surface(masks=(Mask(SQUARE, feather=4.0),)))
    assert pres._mask[1] is not first
    big = ctx.framebuffer(color_attachments=[ctx.texture((W * 2, H * 2), 4)])
    pres.present(Handoff(src, (W, H), (0, 0, W * 2, H * 2), surface=s), (W * 2, H * 2), target=big)
    assert pres._stage[0] == (W * 2, H * 2) and pres._mask[0][1] == (W * 2, H * 2)


def test_a_reload_rebuilds_the_surface_programs_in_their_own_context(rig):
    pres = rig[3]
    s = Surface(slices=(Slice(dst=LEFT),))
    before = _show(rig, surface=s)
    old = pres._staged["surf"]
    pres.on_reload()
    after = _show(rig, surface=s)
    assert pres._staged["surf"] is not old and np.array_equal(before, after)


def test_a_pin_whose_window_origin_is_past_its_vanishing_line_still_shows_inside(rig):
    """A corner dragged in far enough puts the window's origin across the homography's
    vanishing line; inside the pin the picture still shows."""
    dst = ((0.4, 0.4), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))
    img = _show(rig, surface=Surface(slices=(Slice(dst=dst),)))
    h = S.homography(WHOLE, dst)
    assert tuple(_at(img, *S.apply(h, (0.75, 0.75)))[:3]) == (255, 255, 255)
    assert tuple(_at(img, *S.apply(h, (0.25, 0.75)))[:3]) == (0, 0, 255)


RED_Q = ((0.0, 0.0), (0.5, 0.0), (0.5, 0.5), (0.0, 0.5))      # the picture's red quarter
GREEN_Q = ((0.5, 0.0), (1.0, 0.0), (1.0, 0.5), (0.5, 0.5))
WHITE_Q = ((0.5, 0.5), (1.0, 0.5), (1.0, 1.0), (0.5, 1.0))
LEFT_60 = ((0.0, 0.0), (0.6, 0.0), (0.6, 1.0), (0.0, 1.0))
RIGHT_60 = ((0.4, 0.0), (1.0, 0.0), (1.0, 1.0), (0.4, 1.0))


def test_where_two_slices_overlap_the_later_in_the_list_is_on_top(rig):
    red, green = Slice(RED_Q, LEFT_60), Slice(GREEN_Q, RIGHT_60)
    img = _show(rig, surface=Surface(slices=(red, green)))
    assert tuple(_at(img, 0.5, 0.5)[:3]) == (0, 255, 0)
    assert tuple(_at(img, 0.2, 0.5)[:3]) == (255, 0, 0)
    assert tuple(_at(img, 0.8, 0.5)[:3]) == (0, 255, 0)
    swapped = _show(rig, surface=Surface(slices=(green, red)))
    assert tuple(_at(swapped, 0.5, 0.5)[:3]) == (255, 0, 0)


def test_a_feathered_slice_ramps_from_its_edge_inwards(rig):
    img = _show(rig, surface=Surface(slices=(Slice(WHITE_Q, LEFT, feather=10.0),)))
    row = img[H // 2, :, 0].astype(int)
    edge = W // 2
    assert row[edge - 12] == 255 and row[edge + 2] == 0
    ramp = row[edge - 10: edge]
    assert (np.diff(ramp) <= 0).all() and 0 < ramp[5] < 255
    assert img[H // 2, 0, 0] < 40                       # the window's edge is the slice's too


def test_a_slice_that_is_off_or_refused_is_skipped_and_the_rest_draw(rig):
    bow = ((0.5, 0.0), (1.0, 1.0), (1.0, 0.0), (0.5, 1.0))
    right = ((0.5, 0.0), (1.0, 0.0), (1.0, 1.0), (0.5, 1.0))
    for other in (Slice(dst=bow), Slice(dst=right, on=False)):
        img = _show(rig, surface=Surface(slices=(Slice(dst=LEFT), other)))
        assert tuple(_at(img, 0.12, 0.25)) == (255, 0, 0, 255)
        assert (img[:, W // 2 + 1:, :3] == 0).all()
