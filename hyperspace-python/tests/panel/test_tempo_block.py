"""The clock's block on GRAPH's head (ui_tempo): the pad, its rail, and where it sits."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui

from hyperspace import idle_lights, linkfollow, ui_graph, ui_tempo
from hyperspace.surface.tempo import reading
from hyperspace.tempo import GAP, METERS, Clock

from ._3 import pane  # noqa: F401


def test_the_pad_taps_on_the_press_not_the_release(pane):  # noqa: F811
    r, d = pane
    d.run(d.move(ui_tempo.TAP), d.press(True))
    assert len(r.clock.taps) == 1
    assert ui_tempo.pressed(reading(r.clock), held=True)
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
    # at the right, its card from the head's top
    assert pad[0] > chip[2] and pad[1] - ui_graph.CARD_PAD <= chip[1]
    assert pad[2] == pytest.approx(d.rects[ui_tempo.TRIGGER][0] - ui_tempo.RAIL_GAP)
    assert not ui_graph.blocks_beside(3 * (ui_tempo.BLOCK_W + ui_graph.TEMPO_GAP) - 1)
    assert ui_graph.blocks_beside(3 * (ui_tempo.BLOCK_W + ui_graph.TEMPO_GAP))


def test_the_details_chip_measures_the_page_not_the_rows_beside_the_block(pane,  # noqa: F811
                                                                         monkeypatch):
    _r, d = pane
    page: list[float] = []
    chip: list[float] = []
    beside, real = ui_graph.blocks_beside, ui_graph.beside_chip
    monkeypatch.setattr(ui_graph, "blocks_beside",
                        lambda w, *a: page.append(w) or beside(w, *a))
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
    assert ui_tempo.burst_words(reading(c)) == "BPM" and not ui_tempo.pressed(reading(c))
    c.tap()                                      # the key's B or the APC: the same clock
    assert ui_tempo.pressed(reading(c)) and ui_tempo.burst_words(reading(c)) == "1 tap"
    c.tick(1.5)
    c.tap()
    assert ui_tempo.burst_words(reading(c)) == "2 taps"
    c.tick(1.5 + ui_tempo.PRESS_S)
    assert not ui_tempo.pressed(reading(c))
    c.tick(1.5 + GAP + 0.01)
    assert ui_tempo.burst_words(reading(c)) == "BPM"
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


def test_the_link_row_links_the_clock_says_what_it_hears_and_unlinks(pane,  # noqa: F811
                                                                     monkeypatch):
    r, d = pane
    made: list[linkfollow.Follower] = []
    real = linkfollow.Follower

    def follower(*_a, **_k):
        made.append(real(sockets=(None, None)))
        return made[-1]

    monkeypatch.setattr(linkfollow, "Follower", follower)
    monkeypatch.setattr(idle_lights, "AppWatch", lambda names: None)
    pad, row = d.rects[ui_tempo.TAP], d.rects[ui_tempo.LINK]
    assert row[1] > pad[3] and row[0] == pytest.approx(pad[0])   # under the pad, its left
    assert ui_tempo.link_words(reading(r.clock)) == ui_tempo.LINK_WORDS
    d.run(d.click(ui_tempo.LINK), d.park())
    assert r.clock.link is made[0]
    assert ui_tempo.link_words(reading(r.clock)) == "Listening for Link…"
    d.run(d.click(ui_tempo.LINK), d.park())
    assert r.clock.link is None and made[0].mcast is None


def test_linked_the_pad_says_link_where_it_said_tap():
    c = Clock(bpm=120.0, now=lambda: 0.0)
    assert not ui_tempo.linked(reading(c))

    class Session:
        linked = True

        def poll(self, t):
            return 128.0, t * 128 / 60

    c.link = Session()
    assert ui_tempo.linked(reading(c))
    c.tick(1.0)
    assert c.bpm == 128.0


@pytest.mark.parametrize("position, sign, norm", [(50, 1, 0.51), (50, -1, 0.49), (100, 1, 1.0),
                                                  (0, -1, 0.0)])
def test_a_nudge_step_asks_for_one_detent_held_to_the_ends(position, sign, norm):
    assert ui_tempo.nudge_norm(position, 100, sign) == pytest.approx(norm)


def test_beside_the_cards_the_heads_words_are_on_a_row_under_the_chips(pane, monkeypatch):  # noqa: F811
    _r, d = pane
    seen: list[float] = []
    real = imgui.text_disabled

    def spy(s):
        if " nodes" in s and " wires" in s:
            seen.append(imgui.get_cursor_screen_pos().y)
        return real(s)

    monkeypatch.setattr(imgui, "text_disabled", spy)
    d.run(d.wait(1))
    assert seen and seen[-1] >= d.rects["graph.canvas"][3]
