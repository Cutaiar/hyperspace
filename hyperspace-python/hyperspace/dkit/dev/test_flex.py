"""Flex conformance: every case in flexcases.json, against Chromium.

`flex_oracle.js` lays the cases out in a real browser and writes
flexgolden.json; this asserts `box.flex` agrees. Writing a flex
implementation from a reading of the spec and hoping is exactly the kind of
thing that stays subtly wrong forever — so conformance is a measurement,
the same trick the chrome diff uses.

    node hyperspace/dkit/dev/flex_oracle.js > hyperspace/dkit/dev/flexgolden.json   # regenerate
    uv run python -m pytest hyperspace/dkit/dev/test_flex.py -q

No GL, no display, no browser needed to run the tests — only to regenerate
the golden.
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parent

from hyperspace.dkit.box import Item, Rect, flex, flex_wrap

CASES = json.loads((HERE / "flexcases.json").read_text())["cases"]
GOLDEN = json.loads((HERE / "flexgolden.json").read_text())

# Chromium lays out in LayoutUnit, which is 1/64 px, so its reported rects
# are quantised: space-around over 3 items gave 241.656 (= 15466/64) where
# the exact value is 241.6667. The tolerance is that quantum, not slack —
# anything larger would hide a real disagreement.
TOL = 1.0 / 64 + 1e-6

JUSTIFY = {"flex-start": "start", "flex-end": "end", "center": "center",
           "space-between": "space-between", "space-around": "space-around",
           "space-evenly": "space-evenly"}
ALIGN = {"flex-start": "start", "flex-end": "end", "center": "center",
         "stretch": "stretch"}


def run(c) -> list[Rect]:
    items = []
    for it in c["items"]:
        w, h = it[0], it[1]
        grow = it[2] if len(it) > 2 else 0.0
        shrink = it[3] if len(it) > 3 else 1.0
        least = it[4] if len(it) > 4 else 0.0
        items.append(Item(w, h, grow, shrink, least=least))
    if c.get("wrap"):
        return flex_wrap(Rect(0, 0, *c["box"]), items, gap=c["gap"],
                         line_gap=c.get("line_gap"), justify=JUSTIFY[c["justify"]],
                         align=ALIGN[c["align"]], pad=tuple(c["pad"])).rects
    return flex(Rect(0, 0, *c["box"]), items,
                direction=c["dir"], gap=c["gap"],
                justify=JUSTIFY[c["justify"]], align=ALIGN[c["align"]],
                pad=tuple(c["pad"]))


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_matches_the_browser(case):
    got = run(case)
    want = GOLDEN[case["id"]]
    assert len(got) == len(want)
    for i, (g, w) in enumerate(zip(got, want)):
        assert g.x == pytest.approx(w[0], abs=TOL), f"{case['id']}[{i}].x"
        assert g.y == pytest.approx(w[1], abs=TOL), f"{case['id']}[{i}].y"
        assert g.w == pytest.approx(w[2], abs=TOL), f"{case['id']}[{i}].w"
        assert g.h == pytest.approx(w[3], abs=TOL), f"{case['id']}[{i}].h"


def test_every_case_is_covered_by_the_golden():
    assert {c["id"] for c in CASES} == set(GOLDEN)


def test_empty_is_empty():
    assert flex(Rect(0, 0, 100, 20), []) == []


# ---- wrap: what the browser cannot be asked (the lines, the height, squeeze) ----

def _xw(got) -> list[tuple[float, float, float]]:
    return [(r.x, r.y, r.w) for r in got.rects]


def test_a_row_that_fits_is_one_line_and_as_flex_lays_it():
    items = [Item(40, 20), Item(80, 20, grow=1), Item(24, 20)]
    got = flex_wrap(Rect(10, 5, 300, 0), items, gap=8)
    assert got.lines == [(0, 3)]
    assert got.h == 20
    assert got.rects == flex(Rect(10, 5, 300, 20), items, gap=8)


def test_items_that_do_not_fit_together_take_a_line_each():
    got = flex_wrap(Rect(0, 0, 100, 0), [Item(90, 20), Item(60, 24), Item(70, 18)],
                    gap=8, line_gap=3)
    assert got.lines == [(0, 1), (1, 2), (2, 3)]
    assert _xw(got) == [(0, 0, 90), (0, 23, 60), (0, 50, 70)]
    assert got.h == 20 + 3 + 24 + 3 + 18


def test_an_item_wider_than_the_container_is_alone_on_its_line_and_shrunk_to_it():
    got = flex_wrap(Rect(0, 0, 100, 0), [Item(40, 20), Item(160, 20), Item(40, 20)], gap=8)
    assert got.lines == [(0, 1), (1, 2), (2, 3)]
    assert got.rects[1].x == 0 and got.rects[1].w == 100


def test_a_wide_item_is_not_shrunk_under_its_least():
    got = flex_wrap(Rect(0, 0, 100, 0), [Item(160, 20, least=130)])
    assert got.rects[0].w == 130


def test_grow_shares_each_lines_own_free_space():
    items = [Item(60, 20, grow=1), Item(60, 20), Item(120, 20), Item(30, 20, grow=1)]
    got = flex_wrap(Rect(0, 0, 200, 0), items, gap=8)
    assert got.lines == [(0, 2), (2, 4)]
    assert [r.w for r in got.rects] == [132, 60, 120, 72]
    assert all(r.right <= 200 for r in got.rects)


def test_the_line_gap_is_the_item_gap_unless_given():
    items = [Item(60, 20), Item(60, 20)]
    assert flex_wrap(Rect(0, 0, 100, 0), items, gap=10).h == 50
    assert flex_wrap(Rect(0, 0, 100, 0), items, gap=10, line_gap=0).h == 40


def test_the_height_counts_the_padding_and_no_items_is_no_lines():
    got = flex_wrap(Rect(0, 0, 140, 0), [Item(50, 20)] * 3, gap=4, pad=(6, 10, 6, 10))
    assert got.lines == [(0, 2), (2, 3)]
    assert got.h == 6 + 20 + 4 + 20 + 6
    none = flex_wrap(Rect(0, 0, 140, 0), [])
    assert (none.rects, none.lines, none.h) == ([], [], 0)


def test_squeeze_keeps_on_a_line_what_fits_once_shrunk():
    """At their base sizes the two need 240 of 200: the one that may shrink
    gives up the 40 and both stay on the line; without squeeze the second
    wraps."""
    items = [Item(140, 20, least=64), Item(100, 20, shrink=0, least=100)]
    box = Rect(0, 0, 200, 0)
    assert flex_wrap(box, items).lines == [(0, 1), (1, 2)]
    got = flex_wrap(box, items, squeeze=True)
    assert got.lines == [(0, 2)]
    assert _xw(got) == [(0, 0, 100), (100, 0, 100)]


def test_squeeze_wraps_what_does_not_fit_at_its_least():
    items = [Item(140, 20, least=120), Item(100, 20, shrink=0, least=100)]
    got = flex_wrap(Rect(0, 0, 200, 0), items, squeeze=True)
    assert got.lines == [(0, 1), (1, 2)]
    assert [r.w for r in got.rects] == [140, 100]


@pytest.mark.parametrize("width", (60, 100, 137, 200, 240, 320, 500))
@pytest.mark.parametrize("squeeze", (False, True))
def test_nothing_that_may_shrink_passes_the_containers_right_edge(width, squeeze):
    items = [Item(w, 20, least=min(w, 40), grow=g)
             for w, g in ((90, 0), (30, 1), (260, 0), (45, 0), (45, 2), (120, 0))]
    got = flex_wrap(Rect(7, 0, width, 0), items, gap=6, squeeze=squeeze)
    assert all(r.x >= 7 and r.right <= 7 + width + 1e-9 for r in got.rects)
    assert [i for a, b in got.lines for i in range(a, b)] == list(range(len(items)))


def test_is_fast_enough_for_a_panel():
    """The whole reason this is hand-written rather than Taffy. A panel-sized
    layout must not cost a meaningful slice of a 16.7ms frame — and it is
    cached on container size anyway, so this is the worst case."""
    import time
    items = [Item(120, 20, grow=(i % 3 == 0)) for i in range(40)]
    box = Rect(0, 0, 1440, 34)
    flex(box, items)
    t0 = time.perf_counter()
    for _ in range(2000):
        flex(box, items)
    us = (time.perf_counter() - t0) / 2000 * 1e6
    assert us < 400, f"{us:.0f}us for 40 items is too slow"
    print(f"\n  40-item row: {us:.0f} us  "
          f"({us / 16700 * 100:.2f}% of a frame, uncached)")
