"""GRAPH's head beside the full-height side pane: its cards, the bars they give way to, and
what the head no longer says, on the footer."""

from __future__ import annotations

import itertools

import pytest
from imgui_bundle import imgui

from hyperspace import ui, ui_graph, ui_tempo

from ._3 import _st, pane  # noqa: F401


def test_the_pane_is_the_pages_whole_height_and_the_head_stops_short_of_it(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    (px, py), (_pw, ph) = st["details_rect"]
    (_cx, cy), (_cw, ch) = r.panel.canvas_px[:2]
    tap = d.rects[ui_tempo.TAP]
    assert py == pytest.approx(tap[1] - ui_graph.CARD_PAD)      # from the head's top
    assert py + ph == pytest.approx(cy + ch)                    # to the canvas's bottom
    assert cy == pytest.approx(py + ui_graph.card_h(), abs=imgui.get_style().item_spacing.y)
    assert st["head_bars"] == set()
    for key in ("graph.canvas", ui_tempo.TAP, ui_tempo.TRIGGER):
        assert d.rects[key][2] <= px - ui_graph.TEMPO_GAP, key


def test_a_wide_pane_turns_cards_to_bars_and_a_bar_opens_its_card(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    st["side_w"] = 5000.0                    # (held to what leaves the canvas its least)
    d.run(d.wait(2))
    (px, _py), _size = st["details_rect"]
    assert st["head_bars"] == {"patch", "canvas", "tempo"}       # every card this rig has
    assert "graph.canvas" not in d.rects and ui_tempo.TAP not in d.rects
    bars = [d.rects[ui_graph.bar_id(key)] for key in ("patch", "canvas", "tempo")]
    for a, b in itertools.pairwise(bars):
        assert a[2] < b[0]                                       # side by side, none over another
        assert a[2] - a[0] == ui_graph.BAR_W
    assert bars[-1][2] <= px - ui_graph.TEMPO_GAP + 0.5
    taps = len(r.clock.taps)
    d.run(d.click(ui_graph.bar_id("tempo")), d.wait(2))
    assert d.rects[ui_tempo.TAP][1] >= bars[-1][3]               # the whole card, under its bar
    d.run(d.move(ui_tempo.TAP), d.press(True), d.press(False), d.park())
    assert len(r.clock.taps) == taps + 1
    d.run(d.key(imgui.Key.escape), d.wait(2))
    assert ui_tempo.TAP not in d.rects


def test_the_pane_shut_leaves_the_head_its_button_alone(pane):  # noqa: F811
    r, d = pane
    st = _st(r)
    d.run(d.click(ui_graph.TOGGLE_ID), d.park(), d.wait(2))
    (bx, by), (_bw, bh) = st["details_rect"]
    tap, trigger = d.rects[ui_tempo.TAP], d.rects[ui_tempo.TRIGGER]
    assert by == pytest.approx(tap[1] - ui_graph.CARD_PAD) and bh < ui_graph.card_h()
    assert trigger[2] + ui_graph.CARD_PAD == pytest.approx(bx - ui_graph.TEMPO_GAP)


def _footer_texts(d, monkeypatch) -> list[tuple[str, tuple[float, float, float, float]]]:
    seen: list[tuple[str, tuple[float, float, float, float]]] = []
    real = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored",
                        lambda col, text: seen.append((text, (col.x, col.y, col.z, col.w)))
                        or real(col, text))
    d.run(d.wait(1))
    return seen


def _rgba(c) -> tuple[float, float, float, float]:
    return (c.x, c.y, c.z, c.w)


def test_what_graph_says_is_on_the_footer_and_a_refusal_stands_in_the_warning_colour(
        pane, monkeypatch):  # noqa: F811
    r, d = pane
    st = _st(r)
    y = r.panel.canvas_px[0][1]
    st["said"] = "cables: 2 cut"
    seen = _footer_texts(d, monkeypatch)
    assert ("·  cables: 2 cut", _rgba(ui.FAINT)) in seen
    st["note"] = "a cable cannot end where it starts"
    seen = _footer_texts(d, monkeypatch)
    assert ("·  a cable cannot end where it starts", _rgba(ui.WARN)) in seen
    assert not any("cables: 2 cut" in text for text, _c in seen[-6:])
    assert r.panel.canvas_px[0][1] == y                         # a message moves no node
    # it stands past the slot's seconds, until the next edit clears it
    r.panel._msg["at"] = -ui.MESSAGE_S
    seen = _footer_texts(d, monkeypatch)
    assert ("·  a cable cannot end where it starts", _rgba(ui.WARN)) in seen


def test_too_many_standing_warnings_fold_into_a_count(pane, monkeypatch):  # noqa: F811
    r, d = pane
    lines = [(f"·  output {n} is not open on this Mac, whatever is wired to it", "", None)
             for n in range(1, 9)]
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: lines[:1])
    assert ("·  output 1 is not open on this Mac, whatever is wired to it"
            in [t for t, _c in _footer_texts(d, monkeypatch)])
    monkeypatch.setattr(ui.Panel, "_standing", lambda self: lines)
    assert "·  8 warnings" in [t for t, _c in _footer_texts(d, monkeypatch)]
    assert r.panel._standing_shown(1.0e6) == lines              # all the room: every one in words


def test_a_hot_reloads_error_is_a_line_of_the_banner_while_it_stands(pane):  # noqa: F811
    r, _d = pane
    assert r.panel.alerts() == []
    r.panel.hot_error = "ui_graph.py:12: invalid syntax"
    assert r.panel.alerts() == [ui.HOT_ERROR.format(error="ui_graph.py:12: invalid syntax")]
    r.panel.dismiss_alerts()                                    # live: no dismiss takes it down
    assert r.panel.alerts() == [ui.HOT_ERROR.format(error="ui_graph.py:12: invalid syntax")]
    r.panel.hot_error = ""
    assert r.panel.alerts() == []
