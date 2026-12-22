"""A field of copies nested in itself (`field.nested`): the levels' sizes
about the centre, the dive's seamless loop, the cap, and the depth the host
integrates."""

from __future__ import annotations

import numpy as np
import pytest
from support.faces_view import copies_of, faces_view

from hyperspace import field as F
from hyperspace.view import shape_of

W, H = 1600, 900
CENTRE = (W / 2, H / 2)


def _rows(count=1, layout=0, **kw):
    s = faces_view(count=count, layout=layout)
    for k, v in kw.items():
        setattr(copies_of(s), k, v)
    return F.field(copies_of(s), W, H, shape_of(s))


def test_one_level_is_the_field_as_it_is():
    for count, layout in ((1, 0), (12, 0), (40, F.NAMES.index("fcc"))):
        plain = _rows(count, layout)
        assert np.array_equal(_rows(count, layout, levels=1, ratio=0.3, depth=0.4), plain)


def test_one_copy_nests_about_the_centre_each_level_a_ratio_smaller():
    rows = _rows(1, levels=4, ratio=0.5)
    assert rows.shape == (4, 4)
    assert np.allclose(rows[:, :2], CENTRE)
    assert np.allclose(rows[:, 2], rows[0, 2] * 0.5 ** np.arange(4))
    assert np.allclose(rows[:, 3], 1.0)


@pytest.mark.parametrize("layout", ("grid", "ring", "cubic", "diamond"))
def test_a_level_is_the_whole_field_scaled_about_the_centre(layout):
    i = F.NAMES.index(layout)
    plain = _rows(9, i).astype(np.float64)
    rows = _rows(9, i, levels=3, ratio=0.4).astype(np.float64)
    assert len(rows) == 3 * len(plain)
    for j, lv in enumerate(np.split(rows, 3)):
        s = 0.4 ** j
        assert np.allclose(lv[:, :2] - CENTRE, (plain[:, :2] - CENTRE) * s, atol=1e-2)
        assert np.allclose(lv[:, 2], plain[:, 2] * s, rtol=1e-5)
        assert np.allclose(lv[:, 3], plain[:, 3], rtol=1e-5)


def test_the_nest_follows_the_pan():
    s = faces_view(count=1)
    copies_of(s).levels = 3
    shape_of(s).pan = (120.0, -40.0)
    rows = F.field(copies_of(s), W, H, shape_of(s))
    assert np.allclose(rows[:, :2], (W / 2 + 120.0, H / 2 - 40.0))


def test_a_whole_level_deeper_is_the_same_picture():
    a = _rows(7, 1, levels=5, ratio=0.6, depth=0.0)
    for depth in (1.0, 3.0, -2.0):
        assert np.allclose(_rows(7, 1, levels=5, ratio=0.6, depth=depth), a)
    mid = _rows(7, 1, levels=5, ratio=0.6, depth=0.37)
    assert np.allclose(_rows(7, 1, levels=5, ratio=0.6, depth=4.37), mid)


def _drawn(rows):
    """What a frame shows of `rows`: each copy's place, scale and alpha, the
    unseen (alpha under a thousandth) dropped."""
    return rows[rows[:, 3] > 1e-3]


@pytest.mark.parametrize("ratio", (0.3, 0.7, 0.95))
def test_a_dive_never_jumps_across_a_level(ratio):
    """Just short of a whole level and just past it are one picture: the
    level leaving the outside has faded out, the one arriving inside has not
    yet faded in, and every other level stands where its neighbour stood."""
    e = 1e-4
    before = _drawn(_rows(1, levels=6, ratio=ratio, depth=1.0 - e))
    after = _drawn(_rows(1, levels=6, ratio=ratio, depth=e))
    assert len(before) == len(after) == 6
    assert np.allclose(before[:, 2], after[:, 2], rtol=1e-3)
    assert np.allclose(before[:, 3], after[:, 3], atol=1e-3)


def test_the_outermost_level_fades_as_it_grows_and_the_innermost_fades_in():
    rows = _rows(1, levels=4, ratio=0.5, depth=0.25)
    assert len(rows) == 5
    assert rows[0, 2] == pytest.approx(rows[1, 2] * 2.0)       # grown past the field
    assert rows[0, 3] == pytest.approx(0.75)
    assert rows[-1, 3] == pytest.approx(0.25)
    assert np.allclose(rows[1:-1, 3], 1.0)


def test_a_nest_never_draws_more_than_the_most_copies():
    rows = _rows(1500, levels=F.LEVELS_MOST, ratio=0.9, depth=0.5)
    assert 1500 < len(rows) <= F.MAX_INSTANCES
    assert len(rows) % 1500 == 0                               # whole levels only
    assert len(_rows(F.MAX_INSTANCES, levels=8, depth=0.5)) <= F.MAX_INSTANCES


def test_a_level_grown_off_the_screen_is_not_drawn_and_leaves_room_for_more():
    s = faces_view(count=400)
    c = copies_of(s)
    c.levels, c.ratio, c.spacing = 12, 0.5, 2.0
    every = F.field(c, W, H, shape_of(s))
    on_screen = F.field(c, W, H, shape_of(s), radius_px=40.0)
    assert len(on_screen) < len(every)
    r = 40.0 * on_screen[:, 2]
    assert ((on_screen[:, 0] + r >= 0) & (on_screen[:, 0] - r <= W)).all()


def test_the_ratio_is_held_inside_its_ends():
    assert np.allclose(_rows(1, levels=3, ratio=5.0)[:, 2],
                       _rows(1, levels=3, ratio=F.RATIO_MOST)[:, 2])
    assert np.allclose(_rows(1, levels=3, ratio=-1.0)[:, 2],
                       _rows(1, levels=3, ratio=F.RATIO_LEAST)[:, 2])


def test_the_host_integrates_the_dive_into_the_depth_and_wraps_it():
    s = faces_view(count=1)
    c = copies_of(s)
    c.dive = 0.5
    for _ in range(60):
        s.integrate(1 / 60)
    assert c.depth == pytest.approx(0.5)
    for _ in range(90):
        s.integrate(1 / 60)
    assert c.depth == pytest.approx(0.25)
    c.dive = -1.0
    s.integrate(0.5)
    assert c.depth == pytest.approx(0.75)
    s.seed_phases(3.3)
    assert c.depth == pytest.approx((3.3 * -1.0) % 1.0)


def test_a_step_on_the_dive_changes_how_fast_it_falls_never_where_it_is():
    s = faces_view(count=1)
    c = copies_of(s)
    c.levels, c.dive = 5, 0.3
    for _ in range(40):
        s.integrate(1 / 60)
    was = c.depth
    c.dive = 3.0
    assert c.depth == was
