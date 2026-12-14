"""The decks' block on GRAPH's head (ui_decks): the tiles, the rail, the fader under them."""

from __future__ import annotations

import pytest

from hyperspace import ui_decks, ui_graph, ui_record, ui_tempo


def test_a_decks_share_of_the_mix_follows_the_fader():
    assert ui_decks.share(0, 0.0) == 1.0 and ui_decks.share(1, 0.0) == 0.0
    assert ui_decks.share(0, 0.25) == pytest.approx(0.75)
    assert ui_decks.share(1, 0.25) == pytest.approx(0.25)
    assert ui_decks.share(1, 7.0) == 1.0 and ui_decks.share(0, -1.0) == 1.0


def test_a_deck_says_its_name_and_whether_it_is_on_air():
    assert ui_decks.deck_words("deck 1", True) == "deck 1 · on air"
    assert ui_decks.deck_words("deck 2", False) == "deck 2 · off air"


def test_three_blocks_sit_beside_the_rows_only_where_the_rows_keep_their_room():
    across = ui_graph.blocks_w((ui_decks.BLOCK_W, ui_record.BLOCK_W, ui_tempo.BLOCK_W))
    assert across == (ui_decks.BLOCK_W + ui_record.BLOCK_W + ui_tempo.BLOCK_W
                      + 2 * ui_graph.TEMPO_GAP)
    least = across + ui_graph.TEMPO_GAP + ui_graph.HEAD_ROWS_MIN
    assert ui_graph.blocks_beside(least, across)
    assert not ui_graph.blocks_beside(least - 1, across)


def test_a_card_is_its_block_and_the_padding_around_it():
    assert ui_graph.card_w(ui_tempo.BLOCK_W) == ui_tempo.BLOCK_W + 2 * ui_graph.CARD_PAD
