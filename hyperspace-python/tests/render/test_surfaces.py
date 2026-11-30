"""A display's surface as data: the corners a homography maps, the window point a picture
point lands on and back, the rows the file holds and what is refused in them."""

from __future__ import annotations

import ast
import json
import math
from pathlib import Path

import numpy as np
import pytest

from hyperspace import surfaces as S
from hyperspace.surfaces import WHOLE, Mask, Slice, Surface

PIN: S.Quad = ((0.05, 0.1), (0.9, 0.02), (0.97, 0.95), (0.02, 0.88))


def test_a_homography_maps_each_corner_onto_its_corner():
    h = S.homography(WHOLE, PIN)
    for a, b in zip(WHOLE, PIN, strict=True):
        assert S.apply(h, a) == pytest.approx(b, abs=1e-12)


def test_the_whole_picture_on_the_whole_window_is_the_identity_matrix():
    assert np.allclose(S.homography(WHOLE, WHOLE), np.eye(3))


def test_corners_in_a_line_fix_no_homography():
    with pytest.raises(ValueError, match="no homography"):
        S.homography(WHOLE, ((0, 0), (0.5, 0.5), (1, 1), (0.25, 0.25)))


def test_a_window_point_goes_back_to_the_picture_point_that_lands_there():
    sl = Slice(src=((0.2, 0.1), (0.8, 0.1), (0.8, 0.9), (0.2, 0.9)), dst=PIN)
    surface = Surface(slices=(sl,))
    fwd = S.homography(sl.src, sl.dst)
    for p in ((0.3, 0.3), (0.5, 0.5), (0.7, 0.85)):
        assert S.through(surface, S.apply(fwd, p)) == pytest.approx(p, abs=1e-9)


def test_a_window_point_on_no_slice_shows_nothing_and_the_topmost_slice_wins():
    low = Slice(dst=((0, 0), (0.6, 0), (0.6, 1), (0, 1)))
    high = Slice(src=((0.5, 0), (1, 0), (1, 1), (0.5, 1)), dst=((0.4, 0), (0.8, 0), (0.8, 1), (0.4, 1)))
    surface = Surface(slices=(low, high))
    assert S.through(surface, (0.9, 0.5)) is None
    assert S.through(surface, (0.5, 0.5)) == pytest.approx((0.625, 0.5))  # the later slice
    assert S.through(surface, (0.2, 0.5)) == pytest.approx((1 / 3, 0.5))


def test_identity_is_the_whole_picture_on_the_whole_window_with_no_mask_or_off():
    assert Surface().identity
    assert not Surface(slices=(Slice(dst=PIN),)).identity
    assert not Surface(masks=(Mask(((0, 0), (1, 0), (0, 1))),)).identity
    assert Surface(on=False, slices=(Slice(dst=PIN),)).identity
    assert S.through(Surface(on=False, slices=(Slice(dst=PIN),)), (0.1, 0.2)) == (0.1, 0.2)


def test_the_words_say_what_it_does():
    assert Surface().words() == ""
    assert Surface(slices=(*S.split(3, True)[:2], Slice(dst=PIN, on=False))).words() \
        == "3 slices · 1 not drawn"
    assert Surface(slices=(Slice(dst=PIN),), masks=(Mask(((0, 0), (1, 0), (0, 1))),) * 2).words() \
        == "pinned · 2 masks"
    assert Surface(on=False, slices=(Slice(dst=PIN),)).words() == "off"


@pytest.mark.parametrize(("quad", "why"), [
    (((0, 0), (1, 0), (1, 1)), "four corners"),
    (((0, 0), (1, 0), (0, 1), (1, 1)), "cross"),                 # a bow tie
    (((0, 0), (1, 0), (0.2, 0.2), (0, 1)), "cross"),             # folded in
    (((0, 0), (1, 0), (1, 1), (0, float("nan"))), "pair of numbers"),
    (((0, 0), (1, 0), (1, 1), (0, 5)), "pair of numbers"),
    (((0, 0), (1e-5, 0), (1e-5, 1e-5), (0, 1e-5)), "no area"),
])
def test_a_quad_that_is_not_convex_or_not_there_is_refused_in_words(quad, why):
    assert why in S.quad_refusal(quad)


def test_a_quad_wound_either_way_is_kept():
    assert S.quad_refusal(PIN) == ""
    assert S.quad_refusal(tuple(reversed(PIN))) == ""


def test_a_row_reads_back_as_it_was_written():
    s = Surface(on=False, slices=(Slice(dst=PIN), Slice(src=PIN, name="top", on=False,
                                                        feather=12.0)),
                masks=(Mask(((0.1, 0.1), (0.9, 0.1), (0.5, 0.9)), 6.0, True),))
    row = json.loads(json.dumps(S.row_of(s, 12.5)))
    back, said = S.read(row)
    assert back == s and said == []
    assert row["at"] == 12.5


def test_a_row_with_bad_parts_keeps_the_rest_and_says_what_it_dropped():
    row = {"slices": [{"dst": [[0, 0], [1, 0], [0, 1], [1, 1]]}, {"dst": [list(p) for p in PIN]}],
           "masks": [{"points": [[0, 0], [1, 1]]}, {"points": [[0, 0], [1, 0], [0, 1]],
                                                    "feather": 1e9, "invert": "yes"}]}
    s, said = S.read(row)
    assert s.slices == (Slice(dst=PIN),)
    assert s.masks == (Mask(((0, 0), (1, 0), (0, 1)), S.MAX_FEATHER, False),)
    assert said == ["slice 1 left out: its corners cross or fold in: a quad has to stay convex",
                    "mask 1 left out: a mask is at least three points"]


def test_a_slice_without_name_on_or_feather_reads_with_their_defaults():
    s, said = S.read({"slices": [{"dst": [list(p) for p in PIN]}]})
    (sl,) = s.slices
    assert (sl.name, sl.on, sl.feather) == ("", True, 0.0) and said == []
    odd, _ = S.read({"slices": [{"name": 7, "on": "no", "feather": -3},
                                {"name": "x" * 99, "on": False, "feather": float("inf")}]})
    assert [(s.name, s.on, s.feather) for s in odd.slices] == [("", True, 0.0),
                                                              ("x" * S.MAX_NAME, False, 0.0)]


def test_a_row_with_no_slice_left_shows_the_whole_picture():
    s, said = S.read({"slices": [{"src": "x"}], "on": True})
    assert s.slices == (Slice(),) and s.identity and said


@pytest.mark.parametrize("row", [None, [], "x", {}, {"slices": "x", "masks": 3}])
def test_anything_in_a_row_reads_as_a_surface(row):
    s, _ = S.read(row)
    assert isinstance(s, Surface) and s.slices


def test_a_moved_corner_that_would_fold_the_quad_is_not_taken():
    assert S.moved(WHOLE, 2, (0.9, 0.95)) == ((0, 0), (1, 0), (0.9, 0.95), (0, 1))
    assert S.moved(WHOLE, 2, (0.1, 0.1)) is None


def test_mask_edits_add_replace_and_remove():
    m1, m2 = Mask(((0, 0), (1, 0), (0, 1))), Mask(((0, 0), (1, 1), (0, 1)))
    s = S.with_mask(Surface(), 5, m1)
    assert s.masks == (m1,)
    s = S.with_mask(s, 0, m2)
    assert s.masks == (m2,)
    assert S.with_mask(s, 0, None).masks == ()


def test_an_off_or_refused_slice_is_not_drawn_and_the_mouse_goes_through_the_rest():
    left = Slice(dst=((0, 0), (0.5, 0), (0.5, 1), (0, 1)))
    over = Slice(dst=WHOLE, on=False)
    flat = Slice(dst=((0, 0), (1, 0), (1, 0), (0, 0)))
    s = Surface(slices=(left, over, flat))
    assert S.drawn(s) == (left,)
    assert S.through(s, (0.25, 0.5)) == pytest.approx((0.5, 0.5))
    assert S.through(s, (0.75, 0.5)) is None
    assert S.drawn(Surface(on=False, slices=(left,))) == (Slice(),)


def test_identity_needs_its_one_slice_on_and_hard_edged():
    assert Surface(slices=(Slice(name="all"),)).identity
    assert not Surface(slices=(Slice(on=False),)).identity
    assert not Surface(slices=(Slice(feather=4.0),)).identity


@pytest.mark.parametrize("across", [True, False])
def test_split_cuts_the_whole_picture_in_n_rectangles_each_where_it_is(across):
    got = S.split(3, across)
    assert [s.name for s in got] == ["1 of 3", "2 of 3", "3 of 3"]
    for i, s in enumerate(got):
        assert s.src == s.dst and S.quad_refusal(s.src) == ""
        lo, hi = (s.src[0][0], s.src[1][0]) if across else (s.src[0][1], s.src[3][1])
        assert (lo, hi) == pytest.approx((i / 3, (i + 1) / 3))
    assert S.through(Surface(slices=got), (0.4, 0.7)) == pytest.approx((0.4, 0.7))
    assert len(S.split(99, across)) == S.MAX_SLICES and len(S.split(0, across)) == 1


def test_corners_within_reach_are_welded_and_move_as_one():
    a, b = S.split(2, True)
    size = (1000, 500)
    assert S.welded((a, b), (0, 1), size, 4.0) == ((0, 1), (1, 0))   # the shared top
    assert S.welded((a, b), (0, 0), size, 4.0) == ((0, 0),)
    nudged = Slice(b.src, S.moved(b.dst, 0, (0.503, 0.0)))           # 3 px off: still welded
    assert S.welded((a, nudged), (0, 1), size, 4.0) == ((0, 1), (1, 0))
    s = S.moved_corners(Surface(slices=(a, b)), ((0, 1), (1, 0)), (0.6, 0.1))
    assert s.slices[0].dst[1] == s.slices[1].dst[0] == (0.6, 0.1)
    assert S.moved_corners(Surface(slices=(a, b)), ((0, 1),), (-0.5, 0.9)) is None   # folds a


def test_a_corner_dragged_near_another_slices_corner_snaps_onto_it():
    a, b = S.split(2, True)
    far = Slice(b.src, S.moved(b.dst, 0, (0.7, 0.2)))
    size = (1000, 500)
    assert S.snapped((a, far), ((0, 1),), (0.705, 0.21), size, 12.0) == (0.7, 0.2)
    assert S.snapped((a, far), ((0, 1),), (0.6, 0.21), size, 12.0) == (0.6, 0.21)
    assert S.snapped((a, far), ((0, 1), (1, 0)), (0.705, 0.21), size, 12.0) == (0.705, 0.21)


def test_a_gl_matrix_is_column_major():
    h = np.arange(9, dtype=float).reshape(3, 3)
    assert S.gl_matrix(h) == (0, 3, 6, 1, 4, 7, 2, 5, 8)
    assert all(math.isfinite(v) for v in S.gl_matrix(S.homography(WHOLE, PIN)))


def test_surfaces_is_a_leaf():
    tree = ast.parse(Path(S.__file__).read_text())
    names = {a.name.split(".")[0] for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    names |= {n.module.split(".")[0] for n in ast.walk(tree)
              if isinstance(n, ast.ImportFrom) and n.module and n.level == 0}
    assert names <= {"__future__", "math", "dataclasses", "numpy"}
    assert not any(isinstance(n, ast.ImportFrom) and n.level for n in ast.walk(tree))
