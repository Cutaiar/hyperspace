"""A handful of panel tests run again with direct calls into the control
API, as the app's in-process panel makes them. CI runs the rest of
tests/panel/ encoded, each call through the wire's JSON
(tests/conftest.py's `encoded_panel`); these keep the direct path
exercised there: a write from a knob, ⌘Z under the mouse on and off the
players board, the patch strip's dirty dot and live edits, and the deck
pointer moving every read."""

from __future__ import annotations

from . import test_decks, test_patch_strip, test_undo_under_the_mouse, test_widgets_write_the_base

test_a_drag_or_double_click_on_the_kits_knobs_faders_and_pad_writes_their_base = (
    test_widgets_write_the_base.test_a_drag_or_double_click_on_the_kits_knobs_faders_and_pad_writes_their_base)
test_cmd_z_over_the_players_board_is_the_meta_stack = (
    test_undo_under_the_mouse.test_cmd_z_over_the_players_board_is_the_meta_stack)
test_off_the_board_cmd_z_is_the_decks_stack = test_undo_under_the_mouse.test_off_the_board_cmd_z_is_the_decks_stack
test_the_dirty_dot_follows_edits_undo_save_and_load = (
    test_patch_strip.test_the_dirty_dot_follows_edits_undo_save_and_load)
test_edits_change_the_live_table_and_write_no_patch_file = (
    test_patch_strip.test_edits_change_the_live_table_and_write_no_patch_file)
test_moving_the_panels_deck_pointer_moves_everything_it_reads = (
    test_decks.test_moving_the_panels_deck_pointer_moves_everything_it_reads)


def test_this_files_panel_clients_call_the_api_directly(encoded_panel):
    from hyperspace import ui_client

    assert ui_client.PanelClient.__init__.__module__ == "hyperspace.ui_client"
