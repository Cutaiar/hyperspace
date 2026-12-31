"""GRAPH's cards down the rail at the page's left (along its top on a narrow page), the bars
they give way to, and what the page says, on the status line."""

from __future__ import annotations

import itertools

import pytest
from imgui_bundle import imgui

from hyperspace import ui, ui_graph, ui_kit, ui_loadable, ui_nav, ui_tempo

from ._3 import SLID, _st, pane  # noqa: F401


def test_the_rail_and_the_pane_are_the_pages_whole_height_over_the_canvas_edges(
        pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    (px, py), (_pw, ph) = st["details_rect"]
    (cx, cy), (cw, ch) = r.panel.canvas_px[:2]
    assert py == pytest.approx(cy) and ph == pytest.approx(ch)   # the pane: the canvas's height
    # flush with the window's sides, under the top bar
    assert (cx, cy) == (0.0, ui_graph.TOP_H) and cw == imgui.get_io().display_size.x
    # the pane over the canvas's edge, as far in from the page's as the rail's cards are
    assert px + _pw == pytest.approx(cx + cw - ui_graph.RAIL_PAD)
    assert st["pane_takes"] == ("beside", _pw + ui_graph.TEMPO_GAP + ui_graph.RAIL_PAD)
    assert st["head_bars"] == set()
    rail = st["rail_takes"]
    assert 0 < rail < px - cx                                    # canvas shows between the two
    for key in ("graph.canvas", ui_tempo.TAP, ui_tempo.TRIGGER):
        assert cx <= d.rects[key][0] and d.rects[key][2] <= cx + rail, key   # every card on the rail
    assert d.rects[ui_tempo.TAP][3] < d.rects["graph.canvas"][1]     # stacked: the clock first


def test_the_top_bar_holds_both_toggles_alike_and_the_patchs_name_between_them(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    rail, side = d.rect(ui_graph.RAIL_ID), d.rect(ui_graph.TOGGLE_ID)
    width = imgui.get_io().display_size.x
    assert rail[1] == side[1] and rail[3] - rail[1] == side[3] - side[1] == ui_graph.TOGGLE
    assert 0.0 < rail[1] and rail[3] < ui_graph.TOP_H           # one row, over the three surfaces
    assert rail[0] == pytest.approx(width - side[2])            # as far in from each end
    # the pane's button is the bar's whether the pane is open or shut: nothing of the pane is left
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert not ui_nav.value(r.panel, "ui.side") and d.rect(ui_graph.TOGGLE_ID) == side
    assert st["details_rect"][1] == (1.0, 1.0) and st["pane_takes"] == ("beside", 0.0)
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(SLID))
    assert ui_nav.value(r.panel, "ui.side")


def test_the_rail_shut_is_a_bar_wide_and_a_bar_opens_its_card_beside_it(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    canvas, open_w = r.panel.canvas_px[:2], st["rail_takes"]
    d.run(d.click(ui_graph.RAIL_ID), d.park(), d.wait(2))
    assert not ui_nav.value(r.panel, "ui.rail")
    # sliding shut: its bars already, at its left edge, the rail still wider than them
    assert "graph.canvas" not in d.rects and ui_graph.bar_id("canvas") in d.rects
    assert 0.0 < st["rail_t"] < 1.0
    d.run(d.wait(SLID))
    assert st["head_bars"] == {"patch", "canvas", "tempo"}       # every card this rig has
    assert "graph.canvas" not in d.rects and ui_tempo.TAP not in d.rects
    assert r.panel.canvas_px[:2] == canvas                       # the canvas is where it was
    sx = canvas[0][0] + st["rail_takes"]
    assert st["rail_takes"] < open_w
    bars = [d.rects[ui_graph.bar_id(key)] for key in ("tempo", "patch", "canvas")]
    for a, b in itertools.pairwise(bars):
        assert a[3] < b[1] and a[2] - a[0] == ui_graph.BAR_W     # down the rail, none over another
    assert bars[0][2] < sx                                       # on the strip
    taps = len(r.clock.taps)
    d.run(d.click(ui_graph.bar_id("tempo")), d.wait(2))
    assert d.rects[ui_tempo.TAP][0] > bars[0][2]                 # the whole card, at its right
    d.run(d.move(ui_tempo.TAP), d.press(True), d.press(False), d.park())
    assert len(r.clock.taps) == taps + 1
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert ui_tempo.TAP not in d.rects
    d.run(d.click(ui_graph.RAIL_ID), d.park(), d.wait(SLID))
    assert ui_nav.value(r.panel, "ui.rail") and st["head_bars"] == set()
    assert r.panel.canvas_px[:2] == canvas and st["rail_takes"] == open_w


def test_this_mac_keeps_whether_the_rail_was_left_shut(pane):  # noqa: F811
    r, d = pane
    machine = r.lib.machine
    d.run(d.click(ui_graph.RAIL_ID), d.park(), d.wait(SLID))
    assert ui_graph.read_open(machine, "rail_open") is False
    assert ui_graph.read_open(machine) is not False              # the side pane's: its own key
    d.run(d.click(ui_graph.RAIL_ID), d.park(), d.wait(SLID))
    assert ui_graph.read_open(machine, "rail_open") is True


def test_a_page_too_short_for_every_card_lays_the_first_to_go_across_the_rail(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    imgui.get_io().display_size = imgui.ImVec2(1600, 470)
    d.run(d.wait(2))
    assert st["head_bars"] == {"canvas"}
    bar, tap = d.rects[ui_graph.bar_id("canvas")], d.rects[ui_tempo.TAP]
    assert bar[3] - bar[1] == ui_graph.BAR_W and bar[2] - bar[0] > tap[2] - tap[0]
    (_cx, cy), (_cw, ch) = r.panel.canvas_px[:2]
    assert bar[3] <= cy + ch


def test_a_narrow_page_has_the_cards_as_a_head_along_its_top(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    imgui.get_io().display_size = imgui.ImVec2(600, 900)
    d.run(d.wait(2))
    assert ui_graph.RAIL_ID not in d.rects
    assert st["head_bars"] == {"canvas"}                         # 600 px: one gives way
    bar, tap = d.rects[ui_graph.bar_id("canvas")], d.rects[ui_tempo.TAP]
    assert bar[2] - bar[0] == ui_graph.BAR_W and bar[2] < tap[0]     # one row, left to right
    (_cx, cy), _size = r.panel.canvas_px[:2]
    assert bar[3] <= cy                                          # the canvas under it


def _status_texts(d, monkeypatch) -> list[tuple[str, tuple[float, float, float, float]]]:
    seen: list[tuple[str, tuple[float, float, float, float]]] = []
    real = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored",
                        lambda col, text: seen.append((text, (col.x, col.y, col.z, col.w)))
                        or real(col, text))
    d.run(d.wait(1))
    return seen


def _rgba(c) -> tuple[float, float, float, float]:
    return (c.x, c.y, c.z, c.w)


def test_what_graph_says_is_on_the_status_line_and_a_refusal_stands_in_the_warning_colour(
        pane, monkeypatch):  # noqa: F811
    r, d = pane
    st = _st(r)
    y = r.panel.canvas_px[0][1]
    st["said"] = "cables: 2 cut"
    seen = _status_texts(d, monkeypatch)
    assert ("·  cables: 2 cut", _rgba(ui.FAINT)) in seen
    st["note"] = "a cable cannot end where it starts"
    seen = _status_texts(d, monkeypatch)
    assert ("·  a cable cannot end where it starts", _rgba(ui.WARN)) in seen
    assert not any("cables: 2 cut" in text for text, _c in seen[-6:])
    assert r.panel.canvas_px[0][1] == y                         # a message moves no node
    # it stands past the slot's seconds, until the next edit clears it
    r.panel._msg["at"] = -ui.MESSAGE_S
    seen = _status_texts(d, monkeypatch)
    assert ("·  a cable cannot end where it starts", _rgba(ui.WARN)) in seen


NAME = "a patch with a long name"


@pytest.mark.parametrize("width", [1600, 900, 540, 420])
def test_the_top_bar_keeps_its_order_and_overlaps_nothing_at_any_width(pane, monkeypatch, width):  # noqa: F811
    r, d = pane
    imgui.get_io().display_size = imgui.ImVec2(width, 900)
    monkeypatch.setattr(ui_loadable, "_loaded", lambda *_a, **_k: {"current": NAME})
    monkeypatch.setattr(ui_loadable, "deck_edited", lambda _p: True)
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: [("·  1 device missing", "apc40", None)])
    st = _st(r)
    for note in ("", "no", "a refusal far too long for the room a top bar has at any width " * 4):
        st["note"] = note
        d.run(d.wait(2))
        seen = []
        real = imgui.text_colored

        def spy(col, text, _seen=seen, _real=real):
            _real(col, text)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            if hi.y <= ui_graph.TOP_H:
                _seen.append((lo.x, hi.x, text))
        draw = ui_kit.mod("draw")

        def label(dl, x, y, text, *a, _seen=seen, _real=draw.label, **k):
            w = _real(dl, x, y, text, *a, **k)
            if y < 1.0 and text == NAME:
                _seen.append((x, x + w, text))
            return w
        with monkeypatch.context() as m:
            m.setattr(imgui, "text_colored", spy)
            m.setattr(draw, "label", label)
            d.run(d.wait(1))
        bar = sorted(set(seen))
        assert bar[0][2] == NAME and bar[-1][2].endswith("FPS")
        assert any("device" in t or t.startswith("·  1") for _a, _b, t in bar)
        assert not note or any(t.startswith(("·  no", "·  a ref", "·  a", "·  …")) for _a, _b, t in bar)
        assert all(a[1] <= b[0] for a, b in itertools.pairwise(bar)), bar
        assert bar[-1][1] <= d.rect(ui_graph.TOGGLE_ID)[0]


def test_too_many_standing_warnings_fold_into_a_count(pane, monkeypatch):  # noqa: F811
    r, d = pane
    lines = [(f"·  output {n} is not open on this Mac, whatever is wired to it", "", None)
             for n in range(1, 9)]
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: lines[:1])
    assert ("·  output 1 is not open on this Mac, whatever is wired to it"
            in [t for t, _c in _status_texts(d, monkeypatch)])
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: lines)
    assert "·  8 warnings" in [t for t, _c in _status_texts(d, monkeypatch)]
    assert r.panel._standing_shown(1.0e6) == lines              # all the room: every one in words


def test_the_count_on_a_narrow_page_still_takes_the_click_of_a_warning_it_folded(pane, monkeypatch):  # noqa: F811
    r, d = pane
    went = []
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: [
        ("·  1 device missing", "leap", None),
        ("·  1 channel missing media", "C: clip", ("media.missing", lambda: went.append("c")))])
    imgui.get_io().display_size = imgui.ImVec2(480, 900)
    assert "·  2 warnings" in [t for t, _c in _status_texts(d, monkeypatch)]
    d.run(d.click("media.missing"), d.wait(1))
    assert went == ["c"]
    ((_words, hover, _click),) = r.panel._standing_shown(300.0)
    assert hover.splitlines() == ["1 device missing", "1 channel missing media", "",
                                  "click: 1 channel missing media"]


def test_a_hot_reloads_error_is_a_line_of_the_banner_while_it_stands(pane):  # noqa: F811
    r, _d = pane
    assert r.panel.alerts() == []
    r.panel.hot_error = "ui_graph.py:12: invalid syntax"
    assert r.panel.alerts() == [ui.HOT_ERROR.format(error="ui_graph.py:12: invalid syntax")]
    r.panel.dismiss_alerts()                                    # live: no dismiss takes it down
    assert r.panel.alerts() == [ui.HOT_ERROR.format(error="ui_graph.py:12: invalid syntax")]
    r.panel.hot_error = ""
    assert r.panel.alerts() == []
