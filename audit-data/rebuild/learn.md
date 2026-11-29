# learn: the rebuilt suite

Learn is how a person maps a control onto a param without editing a file. That covers the armed learn and what completes it, desk, hand, pad, pair and sink learns, the Replace / Keep and pair questions, click-to-map, Unbind, and the one route table (row_for, land_moved).

## Before and after

| | before | after |
|---|---|---|
| test functions | 90 in 15 files spread across feature and plan files | 60 in 10 files under `tests/learn/` |
| kept / rewritten / cut | 67 / 2 / 21 | - |
| how the 69 survivors land | - | 40 as-is, 15 merges (built from 32), 2 rewrites, 3 new |
| slow tier | - | 2 tests, each about 1 s (`test_every_learn_road_is_one_undo_step...` and `test_a_refused_answer_leaves_every_stack...`) |

## Layout

```
tests/learn/
  test_arming.py                  4   what can be armed, what completes it, arming starts clean   (learn.1-3)
  test_desk_learn.py              3   knob / button bound into the loaded patch; SAVE refused     (learn.4, 7, 21, 25)
  test_click_to_map.py            4   pick then param; cannot_show; the ranked offer             (learn.5, 8, 23, 24)
  test_what_cannot_be_learned.py  7   meta params, unfollowable settings, stick drift            (learn.6, 14)
  test_route_table.py            14   row_for: push / position / lane / LFO / pair, land_moved    (learn.9-11, 26)
  test_one_axis_one_param.py      4   one axis drives one param; Replace / Keep                  (learn.12, 13)
  test_pad_and_sink_rows.py       4   pad / D-pad meta rows in bindings.json; Learn sink         (learn.15, 19)
  test_pairs.py                  17   two presses on one pad, keep both / take over, undo stacks (learn.16-18)
  test_unbind.py                  2   what Unbind removes and its one undo step                  (learn.20)
  test_status_line.py             1   one status line per outcome                                (learn.22)
```

## What each file proves

- **test_arming.py**: each want is completed only by its own source kind (desk, a hand, pad, role, @role, bare). `wants()` is desk followed by each device's wants, and an unknown want raises. A pair arm takes pad controls and never a stick or a CC. Arming again forgets a held pair question and the first pole. `test_accepts_by_want` is rewritten to drop its hot-reload `getattr` tail.
- **test_desk_learn.py**: a desk learn with no adapter lands one patch-layer row. That row uses the profile's op, writes no file, is one undo step, bumps redraw_serial, says what was let go and calls the mapped hook. Every learn road is one Ctrl+Z (slow tier). desk.save takes no learned control.
- **test_click_to_map.py**: a picked blocked control (invariant or global layer) or a meta param is refused in the knob learn's words, the control stays picked and nothing is left armed. cannot_show gives a reason for each group. `ranked` orders tiers as routed, moved, on, desked, then the rest. It is pure and never offers a param the patch cannot show.
- **test_what_cannot_be_learned.py**: these refusals are said in words and change nothing: deck.chase (the words name Learn pad), master.trim (a desk arm ends, a bare arm waits), the band.sel alias, preset.select, a pair arm on a meta param, and hand learns onto settings. Stick drift never ends a pad learn. That test is parametrized over a meta param and a non-modulatable toggle.
- **test_route_table.py**: covers row_for case by case:
  - centred_target
  - a centred axis lands a push at the learn depth (frames played)
  - a pair counts as centred
  - a one-sided axis on a one-sided param is the fader
  - a one-sided axis on a zero-centred param pushes up
  - discrete and whole-number targets keep position (merged)
  - lanes and LFOs land as calm pushes
  - every new route gets the default feel except an envelope
  - a full sweep: every modulatable param takes every axis kind (rewritten under an honest name)
  - the eye framing
  - the PUSH_DEPTH / hands default agree

  It also holds two new tests, for the room-lane turn and for land_moved.
- **test_one_axis_one_param.py**: an axis drives one param. Re-learning it only refreshes the gate, under either name of the lane (merged with the numbered-row test). Rows already in the table are never rewritten. An owned target is held, and Replace / Keep settles it. That test is parametrized over a hand owner and an LFO owner.
- **test_pad_and_sink_rows.py**: a button or hat lands a meta row by the param's kind (Share folded in). It replaces the button's old row and keeps the param's other rows. A button on one pole splits a pair. Learn sink writes a send row at once and takes the port from whatever used it before.
- **test_pairs.py**: two presses on one pad make a pair, and a pair on a toggle is refused. Rows that do not conflict do not ask (one parametrized test from three). The pair's own lane and another deck's route are not conflicts. Take over removes the pole rows. A press after keep both or take over moves the right params (merged). A take over that shares a pole splits the pair and keeps sign, gate and scale (merged). On undo stacks:
  - a refused answer pushes nothing (two tests, one of them slow)
  - a cancel is no step
  - bindings.json is written once
  - the words name the stack (merged)
  - a meta pole is a meta-stack step
  - a patch route is a step on each stack
  - one answer is one Z
  - the meta push comes last under the latch
- **test_unbind.py**: Unbind removes rows by kind, never removes a meta row and drops a held question whose owner it removed. It is one undo step, or none when nothing goes.
- **test_status_line.py**: one new test (see below).

## Gaps (filled with `new` tests)

No outcome is left under `gaps`. Three outcomes had no surviving test, so each now has a new test:

- **learn.10** (sev 2) `test_a_room_lane_onto_a_wrapping_target_is_a_turn_gated_by_the_same_hands_grab`: onto a wrapping target, row_for lands a turn at depth 1 with no feel, gated by the same hand's grab unless a gate is named. Onto other continuous targets it lands the position fader.
- **learn.11** (sev 2) `test_a_repointed_route_lands_as_row_for_would`: when land_moved moves a route to the other hand, an auto fist clutch follows, a picked gate stays, a turn on a target that no longer wraps becomes that target's row, and any other moved row keeps its op, depth and feel.
- **learn.22** (sev 1) `test_each_learn_outcome_is_one_status_line_and_the_count_moves`: Learn.last and the refused flag are set for both a landing and a refusal, and said_n bumps on a repeat.

Thin spots that are covered but worth knowing:
- learn.5 (sev 3) is proven only through the picked-control road. The knob-learn version was cut as a duplicate.
- learn.21 is proven only for the desk road.

## Cuts (21), by reason

- **duplicate (15)**: the same outcome is already held by a kept test.
  - `test_base_chase.py::test_a_knob_is_refused_in_words`: the CC twin of the button refusal, with no words asserted.
  - `test_meta_rule.py::test_learn_keeps_the_rules_words_and_not_the_flags`: the hand/stick meta refusal is already asserted elsewhere.
  - `test_paired_axes.py::test_a_pair_learn_sharing_a_pole_leaves_the_other_moving`: the same split with the order swapped.
  - `test_paired_axes.py::test_a_plain_learn_pad_is_one_press_one_row`: the challenger overturned this to cut.
  - Several tests in `test_learn.py` and `test_pair_consent.py` (knob learn into the loaded patch, unbind, pick-then-map, meta stack on take over) that already left their files with the corpus cut in #533.
- **dead (5)**: no longer in the tree, or rode the retired corpus. Examples: `test_desk_coverage.py::test_the_offer_reads_routes_and_macros_as_routed`, `test_layer_boundary.py::test_neither_the_menu_nor_hover_to_map_offers_the_class`, `test_plan36_lookback_dream.py::test_click_to_map_offers_a_migrated_tracers_trail_knobs`.
- **detail (1)**: `test_person_words.py::test_every_door_says_a_blocked_control_in_one_set_of_words`. It pinned the exact blocked_words sentences and a private helper.
