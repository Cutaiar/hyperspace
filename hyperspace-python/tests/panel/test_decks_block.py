"""The decks' block on GRAPH's head (ui_decks): the tiles, the rail, the fader under them."""

from __future__ import annotations

import pytest

from hyperspace import ui_decks, ui_graph, ui_tempo


def test_a_decks_share_of_the_mix_follows_the_fader():
    assert ui_decks.share(0, 0.0) == 1.0 and ui_decks.share(1, 0.0) == 0.0
    assert ui_decks.share(0, 0.25) == pytest.approx(0.75)
    assert ui_decks.share(1, 0.25) == pytest.approx(0.25)
    assert ui_decks.share(1, 7.0) == 1.0 and ui_decks.share(0, -1.0) == 1.0


def test_a_deck_says_its_name_and_whether_it_is_on_air():
    assert ui_decks.deck_words("deck 1", True) == "deck 1 · on air"
    assert ui_decks.deck_words("deck 2", False) == "deck 2 · off air"


CARDS = [("patch", 248.0), ("canvas", 248.0), ("decks", 240.0), ("record", 174.0),
         ("tempo", 234.0)]


def test_the_heads_cards_are_whole_while_they_fit_and_give_way_to_bars_in_order():
    whole = ui_graph.blocks_w(w for _k, w in CARDS)
    assert whole == sum(w for _k, w in CARDS) + 4 * ui_graph.TEMPO_GAP
    assert ui_graph.head_bars(whole, CARDS) == set()
    width, bars = whole, set()
    for key in ui_graph.COLLAPSE:           # a pixel short each time: the next one gives way
        bars.add(key)
        assert ui_graph.head_bars(width - 1, CARDS) == bars
        width -= dict(CARDS)[key] - ui_graph.BAR_W
        assert ui_graph.head_bars(width, CARDS) == bars
    assert ui_graph.head_bars(0.0, CARDS) == {k for k, _w in CARDS}


def test_only_the_cards_there_are_give_way():
    two = [("patch", 248.0), ("tempo", 234.0)]
    assert ui_graph.head_bars(300.0, two) == {"patch"}
    assert ui_graph.head_bars(100.0, two) == {"patch", "tempo"}


def test_a_card_is_its_block_and_the_padding_around_it():
    assert ui_graph.card_w(ui_tempo.BLOCK_W) == ui_tempo.BLOCK_W + 2 * ui_graph.CARD_PAD


def _decks(yours: int, on_air: int) -> dict:
    return {"decks": [{"name": f"deck {i + 1}", "yours": i == yours, "on_air": i == on_air}
                      for i in (0, 1)], "fading": False}


def test_a_deck_key_names_the_deck_to_go_to_or_none_when_the_panel_is_on_it():
    assert ui_decks.deck_for(_decks(0, 0), "other") == 2
    assert ui_decks.deck_for(_decks(1, 0), "other") == 1
    assert ui_decks.deck_for(_decks(0, 0), "on_air") is None
    assert ui_decks.deck_for(_decks(0, 0), "off_air") == 2
    assert ui_decks.deck_for(_decks(1, 0), "on_air") == 1
    assert ui_decks.deck_for(_decks(1, 0), "off_air") is None
