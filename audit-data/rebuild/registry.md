# Registry: the rebuilt test suite

The registry is the single address space for everything settable: params, tapers, write marks, the shared meta controller, the base chase, and the node params a patch graph declares. The audit judged its 134 test functions (191 cases) against 28 outcomes in `spec/registry.json`. This page describes what replaces them.

## Before and after

|                 | functions | cases |
|-----------------|-----------|-------|
| before          | 134 (in 26 files, spread across plan- and feature-named files) | 191 |
| kept            | 105 | 142 |
| rewritten       | 9   | 9   |
| cut             | 20  | 40  |
| **after**       | **68 tests in 11 files** (63 built from the 114 survivors, 5 new) | |

Every one of the 114 surviving functions lands in exactly one new test. Two tests are slow: the shared-mirror test (it rebuilds a deck) and the layout-undo test (it loads a patch). The rest belong to the fast merge gate.

## Layout

```
tests/registry/
  test_tapers.py               6   registry.1, 2          round-trip on every detent; each shape's ends and stop
  test_base_and_landing.py     8   registry.3-8           base vs effective, let go, fold, NaN, detents, hysteresis
  test_kinds_and_steps.py      5   registry.9-11          norm/step per kind, wrap vs clamp, nudge/scale, `has` walk
  test_flags_and_layers.py     6   registry.12, 13        flags; the patch / shared meta / per-deck meta rule
  test_snapshot_and_restore.py 3   registry.14, 27        snapshot filters, restore, units marker pass-through
  test_shared_meta.py          7   registry.15, 16, 22    one set by reference, the once-a-frame mark, lead, dials
  test_base_chase.py          10   registry.18, 19        deck.chase ledger; take_running
  test_node_params.py          5   registry.20, 21        instance naming; declare_* comes and goes
  test_surface.py              8   registry.17, 23, 24    build_registry ids, live getters, macros, bank, aliases, remove
  test_writes.py               9   registry.25, 26        marks on every base road; Observed dict/list/cells; reload
  test_import_walls.py         1   registry.28            tapers/writes are leaves; params imports no adapter
```

## What each file proves

- **test_tapers**: one parametrized round-trip test covers every taper shape and every continuous param of a built registry (two old tests merged). One test checks that shipped knob defaults sit one detent from their neighbours. Further tests cover the signed stop, amount off at 0, count reaching every whole count, and a **new** test for exp_zero, exp_pure, lin_db -inf and T_DYN, which nothing proved before.
- **test_base_and_landing**: a NaN or inf offset is dropped and listed in `nonfinite`. Offsets sum on the base, and letting go writes the base back. Setters write the base under a source and readers show the base. An object write is folded into the base. User setters snap to detents and modulation does not. Discrete targets follow a lane with hysteresis. Two tests here are **new**: `follow` moving object and base once without making an undo step, and `restore` landing a sub-detent value raw.
- **test_kinds_and_steps**: wrap and clamp by range (yaw and pitch, merged), enum/toggle/trigger norms, the inert text param, nudge and scale with their returns (merged with their under-modulation twin), and the `has` walk, rewritten so it no longer pins the 23-id preset list.
- **test_flags_and_layers**: one sweep of "every param is in exactly one layer" over both decks and the panel registry, replacing three sweeps. Also: part_of_id agrees with part_of, meta is never modulatable, the per-deck groups are meta (rewritten to drop the preset count), and a meta row is refused on a patch route.
- **test_snapshot_and_restore**: the round trip with unknown ids returned, part snapshots that partition the whole, and a marked document passing through as the same object. That last test merges the retaper and pan_world halves and no longer pins converted numbers.
- **test_shared_meta**: decks hold the same objects, the meta registry refuses a wrong param or a duplicate, a deck's remove warns and keeps the param, the mirror reaches every live deck, the lead rule holds, and dial readings are per deck. One test is **new**: a param landed under `begin_frame`'s mark is not landed again.
- **test_base_chase**: 17 old functions fold into 9 tests, one per rule: what shows goes into the base, nothing moves after the release, flicker, range end, position row, knob under the hold, reach, two decks, and one undo step plus restore. One test is **new**: `take_running` makes the next landing on both decks equal.
- **test_node_params**: the instance naming rule, node-mode rows, one parametrized declare_* lifecycle test (backdrops, keys, mattes, clouds), node params as graph ports, and the shipped cloud-test patch.
- **test_surface**: stable unique ids (every layout row names one), undriven defaults that write their objects, getters after a chain swap, macros, layout as one undo step (rewritten), bank and list triggers, the band.sel alias, and remove handing back the base.
- **test_writes**: idle and performer-only frames take no fingerprint, every write road is looked at once (four tests merged into one parametrized test), folding under a performer marks, redeclaring is looked at, Observed attribute/dict/list/cell behaviour, sequencer and hands settings, and survival across a hot reload.
- **test_import_walls**: rewritten from "core does not import midi" to the full wall: tapers and writes are leaves, and params imports none of midi, bridge or dream.

## Gaps

None are listed under `gaps`. The five uncovered outcomes each got a **new** test: registry.2 (rest of the shapes), registry.6 (follow), registry.7 (raw restore), registry.16 (the frame mark, severity 3) and registry.19 (take_running). A few outcomes are still covered only in part, and the next pass should extend them:
- **registry.17**: a modulated trigger that adds or removes params during apply.
- **registry.24**: the hands.sel families and the meta registry's real_of rules. Only band.sel is tested.
- **registry.12**: modulate on a text param is covered, but "trigger never persists" rests on the flags test only.

The reader flagged one outcome the spec lacks (`new.1`): PRESETS list triggers walk the library list. That outcome is a library-part concern. Its two tests live in `test_surface.py` under registry.11/23 because they drive registry trigger params.

## Cuts (20 functions, 40 cases)

- **history (30 cases)**: one-way migrations and retired controls.
  - test_retaper.py: the five `test_a_migrated_*` / conversion / overshoot tests pin converted depths of unmarked old documents.
  - test_camera.py::test_every_corpus_pan_lands_inside_the_new_range
  - test_hue_turn.py::test_an_old_speed_depth_is_retapered_as_hue_cycles
  - test_joycon_v0.py::test_the_old_rows_on_those_controls_are_not_heard
  - test_on_off_air.py: test_the_output_controls and test_no_tip_still_names_the_hold check that the retired hold, take and drop are gone.
- **detail (8)**: wording, constants and private state.
  - test_dial.py::test_the_params_restate_the_pads_readings and test_params.py::test_scene_names_match_loadables compare a constant with what it builds.
  - test_stroke_space.py and test_video_sound_path.py pin one declaration or one tooltip.
  - test_base_chase.py::test_an_untouched_path_lands_as_it_did asserts private `_trim`/`_pos`.
  - test_writes.py::test_a_registry_that_counts_no_writes_is_read_every_frame and test_the_oracle_hears_an_unmarked_write. The challenge cut the second one.
  - test_params.py::test_the_3d_switch_takes_the_fourth_dimension_out_of_the_view is ViewState, not registry.
- **duplicate (1)**: test_base_chase.py::test_a_source_flickering_after_the_release_stays_put follows the same ledger rule as the source leaving.
- **dead (1)**: test_layer_boundary.py::test_the_test_fails_on_neither_and_on_both tests a helper defined in its own test file.

Three challenges kept tests the reader had cut: test_a_negative_offset_is_the_same_rule, test_rows_that_do_not_mark_are_read_every_frame and test_a_fingerprint_thrown_away_takes_no_mark_with_it. Each is now one case of a merged parametrized test.
