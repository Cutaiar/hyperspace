# Undo: the rebuilt suite

Undo is the safety net under every edit. Each gesture or replacing action is one step. Cmd/Ctrl+Z puts back only what differs. There is one stack per deck and one for the meta controller, and a latch stops a stack you just came to from taking anything back until you change something there.

## Before and after

| | before | after |
|---|---|---|
| files | 8 (test_undo, test_undo_latch, test_undo_hand, test_undo_stacks, test_base_chase, test_on_off_air, test_meta_controller, test_plan31_wiring) | 14 under `tests/undo/` |
| test functions | 157 (165 cases) | 105 |
| kept / rewritten / cut | 123 / 3 / 31 functions (130 / 3 / 32 cases) | 80 as-is, 17 merges (from 43 functions), 3 rewrites, 5 new |
| slow tier | 2 corpus walks of about 20 s each, plus about 6 tests over 1 s | 8 marked slow; the two rewrites run for a couple of seconds over patches from `tests/built.py` |

All 126 surviving functions land in exactly one new test. `suite_audit.py validate` prints `ok`.

## Layout

```
tests/undo/
  test_gestures.py          9   one gesture = one step; settle time; glide; unticked edit at the press; LIMIT
  test_what_is_watched.py  10   performers, round-off, idle app, unwatched/persist=False params, no-mark changes (+1 new)
  test_restore.py           7   only what differs; rows keep or reset runtime state; macros; banks; scene follow-ups; dive (+1 new)
  test_actions_and_loads.py 7   named pushes, nested pushes, what undoing a load puts back
  test_redo.py              3   redo, and actions that cost neither a step nor the redo
  test_bands.py             3   band reshapes are no step; band values only onto their layout
  test_held_controls.py    13   base chase / clutch: one step per hold, ledger, what ends a hold, deck 2
  test_stacks.py           11   three stacks, per-deck Cmd+Z, off-air edits, meta rows (+1 new: players)
  test_where_you_are.py     2   which stack the mouse position picks (one parametrized test)
  test_latch.py            16   the latch rule and what is or is not a focus event
  test_latch_by_hand.py     7   typed values, keys in a field, controller rides with a field live
  test_on_air.py           10   the room latches on air changes and other-deck loads; honest Cmd+Z wording
  test_status.py            2   the footer shows the right stack's words
  test_safety_net.py        5   raising stacks never break a frame; leaf module; hot reload (+2 new)
```

## What each file proves

- **test_gestures**: undo.1, undo.2, undo.9, undo.10. A drag, a desk CC sweep, a toggle, a typed value and a count taken to zero are each one step. A pause longer than SETTLE_S makes two steps. The longest glide is still one step, and SLEW_MAX_S stays under SETTLE_S. A press puts back an edit the tick has not seen yet. The stack holds 100 steps.
- **test_what_is_watched**: undo.3, undo.11, undo.24, undo.25. Hands, LFOs, round-off within the tolerance and an idle app make no step. The clock, output switches and rot.phase are never put back. Camera and fractal settings are steps. `alike` works as the spec says. New: a change made without a write mark is still seen.
- **test_restore**: undo.4, undo.5, undo.13, undo.15, undo.16. Undoing a slider does not re-run a load. A row that stayed keeps its catch, and a row that comes back picks up afresh. Macros do not re-land after an undo. An envelope add comes back with its bank membership. A scene pick undoes as one meta step with its band preset name. New: under a dive, undo keeps the follow moves.
- **test_actions_and_loads**: undo.6, undo.7. A load is one step whichever way it arrives. Undoing a load puts back values, routes, desk, macros and the loaded name, and a save after that writes the earlier patch. A show and its startup patch are one step each. A push in the same frame is the same action. A load after an action is its own step.
- **test_redo**: undo.8. Redo puts back what undo took and a new edit clears it. A refused unbind or a no-op load costs no step and keeps the redo.
- **test_bands**: undo.12. Adding, removing or moving a band makes no step. Strip values go back only onto their own layout, and the status says when they were left out. A band preset load undoes whole.
- **test_held_controls**: undo.13, undo.14 (and undo.17/18 for deck 2). One hold is one step, and an empty hold costs nothing. An undo or an action ends a hold. A held step opens no latch. The chase ledger is never counted twice. The chase's step stays on deck 2's own stack.
- **test_stacks**: undo.17, undo.18, undo.22. The three stacks watch separate params. Cmd+Z takes back only the panel's deck's edit, and meta edits go on the meta stack. Off-air edits and bus cuts stay on their own deck. In a playlist section there is nothing to undo, and with nothing installed undo does nothing. Meta rows write bindings.json. New: a refused players step is said and stays on the stack.
- **test_where_you_are**: undo.17. One parametrized test covers each mouse position (meta section, mixed section, canvas, off panel, alias param, selected meta node) and checks which stack `here()` picks. A second test checks that META_SECTIONS are real sections.
- **test_latch**: undo.19, undo.21, undo.27. Coming to a stack latches it, and the first landing push opens it all the way down. Refusals move no history and do not split a gesture. A step that closes empty opens nothing. A mouse passing over is no focus event. A controller opens only the stack in focus. Clear leaves the latch as it was.
- **test_latch_by_hand**: undo.19. Typed commits (slider via Enter or Tab, fader, raw slider, macro label, renames) are the person's own change and take focus to the param's stack. Keys and modifiers in a live field, and a controller ride while the field is live, are not.
- **test_on_air**: undo.20, undo.21. A pad load, copy_on_air, a copy onto an empty deck, a real load still open at the press, and a fade on or off air each latch the room in place. A failed load, or a load of the look already there, shuts nothing. The status names Cmd+Z only where the press would take the load back.
- **test_status**: undo.26. The footer shows the newest words, from the stack of the panel's own deck.
- **test_safety_net**: undo.23, undo.28, undo.29. One raising stack does not stop the frame. A raising `where()` counts as outside a meta section. undo.py imports nothing from the package. New: an exception in any module call is printed, shown on the status line, and the caller carries on. New: a hot reload keeps the stacks and focus.

## Gaps

No outcome is left as a bare gap. Five outcomes had no surviving test, or only a partial one, and each gets a `new` test:

- **undo.23** (sev 3): an exception in push / push_on / push_meta / keep_open / let_close / undo / redo is printed and said, and the caller goes on. Until now only a raising `where()` and a raising tick were covered.
- **undo.16**: undo under a running dive. Nothing covered it, and it also covers the dive part of undo.3.
- **undo.24**: changes seen without a write mark (enums with computed choices, macros, re-declared params).
- **undo.28**: hot reload of undo.py.
- **undo.22**: the players half (put_players, a refused step that stays, the player-screen split). Only the meta rows were covered.

There are thin spots, but none is a gap. Nothing proves undo.26's "a label that cannot be formatted never fails the step" (severity 1). undo.27's "clear forgets every step and ends any hold" is covered only through the latch.

## Reader-flagged behaviour placed here

Four base-chase tests protect a behaviour the reader logged as `new.1`: the chase through the real router, NaN lanes, the ledger after a route goes, and the dirty dot on commit. This spec has no `new.1` outcome, so they sit in `test_held_controls.py` under undo.13 or undo.14. The registry or routing spec may want to own them.

## Cuts (31 functions, 32 cases)

- **duplicate (18 cases)**: the same rule already proved in a test that was kept.
  - `test_slew_max_stays_under_the_undo_settle_time`: an alias of the slew test.
  - `test_a_scroll_in_a_field_is_no_hand`, `test_a_tapered_slider_typed_reports_too`, `test_the_real_panel_a_slider_typed_takes_the_focus`: the same hand rule through another input.
  - `test_the_mouse_passing_over_a_section_leaves_the_deck_open`, `test_a_pad_with_the_mouse_over_a_section_still_shuts_the_room`, `test_a_real_load_latches_the_room_as_it_lands`: a latch case already in a kept story.
  - `test_the_step_closes_on_the_undo_the_press_opened_it_on`: pinned private `_kept`. The deck-2 chase test covers it.
- **history (7)**: six `test_undo_stacks.py` tests removed in the corpus cut (#533), such as `test_the_dot_is_per_deck` and `test_a_corpus_walk_a_decks_stack_holds_no_meta_param`. Also `test_the_panel_says_when_the_person_is_working_it`, which a challenge overturned to cut.
- **detail (6)**: private flags and wording the spec lists as not outcomes.
  - `test_a_cursor_left_in_a_text_field_is_no_hand` and `test_the_mouse_and_a_live_item_still_count` (the `_hand` flag).
  - `test_a_refusal_is_one_line_and_each_press_says_it_once` (said_at).
  - `test_the_words_name_each_stack_from_birth` (exact strings).
  - `test_the_instances_own_undo_knows_no_latch`.
  - `test_the_meta_table_has_no_decks_table_face` (a check that a retired name is gone).
- **dead (1)**: `test_a_finished_test_leaves_no_hand_and_no_load_behind` tests a conftest helper.

## Rewrites

- `test_a_count_taken_to_zero_is_undone`: drop the exact label text and assert only the step and the restored count.
- `test_a_performers_round_off_lights_no_dot` (22 s) and `test_an_idle_app_makes_no_step` (20 s): both walked the removed corpus. They are rebuilt over one or two patches from `tests/built.py` running for a few seconds, and stay slow tier.
