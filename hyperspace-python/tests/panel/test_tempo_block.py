"""The clock's block on GRAPH's head (ui_tempo): the pad, its rail, and where it sits."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui

from hyperspace import ui_graph, ui_tempo
from hyperspace.tempo import GAP, METERS, Clock

from ._3 import pane  # noqa: F401


def test_the_pad_taps_on_the_press_not_the_release(pane):  # noqa: F811
    r, d = pane
    d.run(d.move(ui_tempo.TAP), d.press(True))
    assert len(r.clock.taps) == 1
    assert ui_tempo.pressed(r.clock, held=True)
    d.run(d.press(False), d.park())
    assert len(r.clock.taps) == 1


def test_the_steps_move_the_bpm_a_whole_beat_or_a_tenth_with_shift(pane):  # noqa: F811
    r, d = pane
    r.clock.set_bpm(120.0)
    d.run(d.click(f"{ui_tempo.BPM}.+"), d.park())
    assert r.clock.bpm == 121.0
    d.run(d.click(f"{ui_tempo.BPM}.−"), d.click(f"{ui_tempo.BPM}.−"), d.park())
    assert r.clock.bpm == 119.0
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_shift, True)
    d.run(d.click(f"{ui_tempo.BPM}.+"))
    io.add_key_event(imgui.Key.mod_shift, False)
    d.run(d.park())
    assert r.clock.bpm == pytest.approx(119.1)


def test_the_meter_chip_opens_every_meter_to_pick_from(pane):  # noqa: F811
    r, d = pane
    d.run(d.click(ui_tempo.METER), d.wait(1))
    picks = [f"{ui_tempo.METER}.{i}" for i in range(len(METERS))]
    assert all(p in d.rects for p in picks)
    d.run(d.click(f"{ui_tempo.METER}.{METERS.index('7/8')}"), d.park())
    assert r.clock.meter_words == "7/8" and r.reg[ui_tempo.METER].text() == "7/8"


def test_one_on_the_rail_puts_the_downbeat_now(pane):  # noqa: F811
    r, d = pane
    epoch = r.clock.epoch
    d.run(d.click(ui_tempo.TRIGGER), d.park())
    assert r.clock.epoch == epoch + 1


def test_the_block_is_beside_the_heads_rows_and_under_them_when_narrow(pane):  # noqa: F811
    _r, d = pane
    pad, chip = d.rects[ui_tempo.TAP], d.rects["graph.canvas"]
    assert pad[0] > chip[2] and pad[1] <= chip[1]          # at the right, from the head's top
    assert pad[2] == pytest.approx(d.rects[ui_tempo.TRIGGER][0] - ui_tempo.RAIL_GAP)
    assert not ui_graph.tempo_beside(3 * (ui_tempo.BLOCK_W + ui_graph.TEMPO_GAP) - 1)
    assert ui_graph.tempo_beside(3 * (ui_tempo.BLOCK_W + ui_graph.TEMPO_GAP))


def test_the_details_chip_measures_the_page_not_the_rows_beside_the_block(pane,  # noqa: F811
                                                                         monkeypatch):
    _r, d = pane
    page: list[float] = []
    chip: list[float] = []
    beside, real = ui_graph.tempo_beside, ui_graph.beside_chip
    monkeypatch.setattr(ui_graph, "tempo_beside", lambda w: page.append(w) or beside(w))
    monkeypatch.setattr(ui_graph, "beside_chip",
                        lambda selected, width, on: chip.append(width) or real(selected, width, on))
    d.run(d.wait(1))
    assert beside(page[-1]) and chip[-1] == page[-1]


@pytest.mark.parametrize("n, accents, width", [(4, (0,), 156.0), (7, (0, 2, 4), 156.0),
                                                (12, (0, 3, 6, 9), 156.0)])
def test_the_bars_segments_fill_the_foot_with_a_wider_gap_where_a_group_starts(n, accents,
                                                                               width):
    segs = ui_tempo.segments(width, n, accents)
    assert len(segs) == n
    x, w = segs[-1]
    assert x + w == pytest.approx(width)
    for k in range(1, n):
        gap = segs[k][0] - (segs[k - 1][0] + segs[k - 1][1])
        assert gap == pytest.approx(ui_tempo.GROUP_GAP if k in accents else ui_tempo.SEG_GAP)


def test_the_pad_says_the_burst_and_lights_for_a_tap_from_anywhere():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    c.tick(1.0)
    assert ui_tempo.burst_words(c) == "BPM" and not ui_tempo.pressed(c)
    c.tap()                                      # the key's B or the APC: the same clock
    assert ui_tempo.pressed(c) and ui_tempo.burst_words(c) == "1 tap"
    c.tick(1.5)
    c.tap()
    assert ui_tempo.burst_words(c) == "2 taps"
    c.tick(1.5 + ui_tempo.PRESS_S)
    assert not ui_tempo.pressed(c)
    c.tick(1.5 + GAP + 0.01)
    assert ui_tempo.burst_words(c) == "BPM"
    assert ui_tempo.bpm_parts(c.bpm) == ("120", ".0")


def test_the_pads_hover_waits_until_the_burst_is_over(pane, monkeypatch):  # noqa: F811
    _r, d = pane
    said: list[str] = []
    monkeypatch.setattr(ui_tempo.ui, "tooltip", said.append)
    d.run(d.move(ui_tempo.TAP), d.wait(2))
    assert ui_tempo.PAD_TIP in said
    said.clear()
    d.run(d.press(True), d.press(False), d.wait(2))
    assert ui_tempo.PAD_TIP not in said


def test_cmd_click_on_the_pad_types_a_tempo_and_taps_nothing(pane):  # noqa: F811
    r, d = pane
    d.run(d.enter(ui_tempo.TAP, 87.5), d.park())
    assert r.clock.bpm == 87.5 and r.clock.taps == []
    assert not ui_tempo.typing(r.panel)
    d.run(d.enter(ui_tempo.TAP, 999), d.park())              # clamped as the clock clamps
    assert r.clock.bpm == 300.0


def test_escape_leaves_the_tempo_as_it_was(pane):  # noqa: F811
    r, d = pane
    r.clock.set_bpm(120.0)
    io = imgui.get_io()
    d.run(d.move(ui_tempo.TAP))
    io.add_key_event(d.ctrl, True)
    d.run(d.press(True), d.press(False))
    io.add_key_event(d.ctrl, False)
    d.run(d.wait(1))
    assert ui_tempo.typing(r.panel)
    d.run(d.type("90"), d.key(imgui.Key.escape), d.park())
    assert r.clock.bpm == 120.0 and not ui_tempo.typing(r.panel)


@pytest.mark.parametrize("text, bpm", [("128", 128.0), (" 93,5 ", 93.5), ("", None),
                                       ("abc", None), ("0", None)])
def test_what_the_field_says_is_a_tempo_or_nothing(text, bpm):
    assert ui_tempo.typed_bpm(text) == bpm
