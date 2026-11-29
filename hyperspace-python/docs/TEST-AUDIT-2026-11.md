# Test audit, November 2026

Each test was read against a spec of the part of the app it protects. The
spec lists the outcomes that matter to someone using the app (what breaks,
and how badly). The question for each test was whether it proves one of those
outcomes through the app's own code. Tests that do are kept, or kept with a
rewrite. Tests that do not are cut, and the reason is recorded. The kept tests
are then regrouped into a layout that follows the part as it is built now,
one file per topic of the spec, instead of the files the plans happened to
add.

This pass audited **one part: the library**. The other fourteen parts are
listed under [Not audited in this pass](#not-audited-in-this-pass).

Source data: `~/test-audit-ctrace/verdicts.json` (from
`tools/suite_audit.py tally`), `spec/library.json`, `rebuild/library.json`
and `rebuild/library.md`, and the six challenge files under `challenges/`.

## The numbers

Counts are test cases (one per parametrized case) unless they say
functions.

| | cases | functions |
|---|---:|---:|
| Whole suite before | 10,046 | 6,455 |
| Judged in this pass (library) | 787 | 624 |
| Kept | 499 | 366 |
| Kept, to be rewritten | 33 | 18 |
| Cut | 255 | 240 |
| Not judged (other parts) | 9,259 | 5,831 |

**Library, by part:** 787 cases before; 499 kept, 33 rewritten, 255 cut.
These are also the totals, because the library is the only part judged.

**Cuts by reason (library):**

| reason | cases | functions | meaning |
|---|---:|---:|---|
| history | 133 | 125 | tests a migration rung, folder layout or retired feature the owner's library is already past |
| detail | 61 | 58 | pins wording, a default, a range or an internal that no outcome rests on |
| duplicate | 47 | 43 | another kept test proves the same thing by the same road |
| dead | 12 | 12 | its subject lives only under `tests/` (fixtures, corpus, the test oracle) |
| insolvent | 2 | 2 | asserts nothing that a change in behaviour could break |
| **total** | **255** | **240** | |

**The rebuild:** the library's 624 functions in 56 files become
**165 tests in 20 files under `tests/library/`**. 155 of them are fast and
10 are slow. All 384 kept and rewritten functions fold into exactly one new
test. 3 of the new tests are written fresh for outcomes no kept test proved.

## Library

### Spec

The library is where every saved thing lives and how it comes back:
loadable patches (whole looks, `hyperspace.loadable/13`), patches (spawned
fragments), module patches of one param group, installs (the meta
controller: a bank of 24, startup, tuning), playlists, this Mac's trash, and
`config.toml`. It owns the file half (list, load, save, rename, move,
delete, trash, watch, the shared Drive folder's safety). Through
`LoadedPatch` and the migration ladder it also owns the document half: a
load replaces the whole look, and a save writes it back in the newest schema.

The spec has 30 outcomes. These 19 are severity 3, the worst kind of break:

- **library.1** A saved patch loads back as the same look, with a clean dot.
- **library.2** A load replaces everything the patch owns, and nothing shared (tempo, analyzer, outputs, mirror).
- **library.3** A load that cannot land is refused whole and rolled back, and the app keeps running.
- **library.6** A file from a newer build is refused, with words telling the operator to update, and left untouched.
- **library.7** Pre-/13 patches open as the look they drew, through the one ladder. A /13 file passes through unchanged.
- **library.8** The first save over a pre-/13 file keeps a clouds backup first, or is refused.
- **library.9** Every write is atomic, through a dot-named temp file.
- **library.10** A save that changes a file, a delete or a rename copies the file to this Mac's trash first.
- **library.11** The trash lists newest first. Restore never overwrites a file, and Empty deletes only what the trash lists.
- **library.12** A missing Drive library is never created and refuses writes. With no path there is no library.
- **library.13** When `config.toml` will not parse, the library stays where it last was, never the home.
- **library.14** Folder-qualified names list, save into the right folder, never duplicate, and never escape the library.
- **library.15** Rename, move and folder rename keep the bytes, and the bank and installs follow. Finder moves are followed.
- **library.16** The bank of 24 slots loads through the one loader. An empty or dangling slot says so.
- **library.17** Saving a new patch never writes over a file, and it takes the next empty slot.
- **library.19** An install round trips and opens on its startup patch. A launch opens the last install.
- **library.26** A playlist plays unattended, loads off air, skips failures, and keeps what is on air when all of them fail.
- **library.27** A bad `config.toml` value becomes its default with a note, never a raise.
- **library.30** A deck's loads and saves stay on that deck, and pad loads land off air.

The spec also names what is **not** an outcome: migration rungs below /11,
the exact wording of notes, retired module groups, the not-moved
`presets/`/`projects/` fallbacks, the first-run copy from the working
directory, internal caches and call order, the byte layout of `dumps()`,
hot-reload slot plumbing, and `sharedfile.Worker` threading.

### Rebuilt layout

The "before" column counts the kept and rewritten functions that fold into
each new file. Before the rebuild these were spread across the 56 old files.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_config.py` | 20 | 8 | `config.toml` defaults and bad values, the library path made absolute, `--laptop`, `[[devices]]` checked per entry, and the old device tables translated | 27, 28 |
| `test_save_and_load.py` | 21 | 10 | the full round trip (values, desk, macros, steps, envelope, media, wires, pose, bus cuts); a clean dot; saves are /13 with no meta rows; grouping never changes the picture (slow) | 1, 5 |
| `test_what_a_load_replaces.py` | 16 | 9 | every param at the file's value or its build value, desk and macros replaced, shared meta and mirror untouched, a failed load refused whole | 2, 3, 22 |
| `test_what_a_load_drops.py` | 18 | 8 | meta, unknown and retired ids dropped with a note; no road lets a row move a meta param; a load never rewrites the file | 4 |
| `test_schemas_and_ladder.py` | 30 | 14 | newer and other-kind files refused; /11 and /12 copies become slots; clouds become nodes; Hue cycle becomes Hue turn; look-back folds; the clouds backup on first save | 6, 7, 8 |
| `test_new_patch.py` | 9 | 6 | New gives build values, the default desk and a visible chain, as one undo step; a file with no graph opens as the empty frame | 21 |
| `test_shared_folder.py` | 10 | 6 | atomic writes; a missing Drive library refuses writes and is never created; no path means no library; a stray home is said | 9, 12, 13 |
| `test_library_tools.py` | 12 | 6 | `move_library` and the library-rewrite tools: dry run, backup before `--apply`, refusal while the app is open | 12, 8 |
| `test_trash.py` | 13 | 6 | trash before any change, unique names, restore never over a file, Empty deletes only what is listed | 10, 11 |
| `test_names_and_folders.py` | 28 | 12 | qualified names, escapes refused, rename/move/folder rename followed by the bank and installs, Finder moves | 14, 15 |
| `test_bank.py` | 33 | 13 | 24 slots, empty and dangling slots, step and cycle, `save_new` never overwrites, a full bank still saves, a failed install write leaves the patch saved | 16, 17, 18 |
| `test_installs.py` | 17 | 7 | the install round trip, startup, launch opens the last install, Home, a bank never shorter than eight | 19 |
| `test_watching.py` | 7 | 3 | an edit on disk is re-applied at the next poll; our own writes are not | 20 |
| `test_patch_check.py` | 16 | 5 | the fragment check's refusals; read classifies the inside, the control rows and the host ports | 23 |
| `test_lift_and_spawn.py` | 46 | 14 | lift renames and records ports; spawn renames, lands only its own wires, lists conflicts, refuses singletons; corpus round trips (slow) | 24 |
| `test_module_patches.py` | 9 | 5 | one-group patches, patch/3, the shipped band scenes | 25 |
| `test_playlist.py` | 48 | 20 | loads off air before the fade, failing safe, retry, edits re-read, range checks, the controls, the undo latch, GL release | 26 |
| `test_decks.py` | 20 | 6 | a deck's loads and saves stay on it; pads land off air and are refused mid-fade (slow) | 30 |
| `test_layering.py` | 2 | 3 | the import walls: `patches.py` is a leaf, `playlist` imports only the library, and (new) the library never imports `config` | 29 |
| `test_multi_scene_looks.py` | 9 | 4 | each scene has its own eye params; two scenes draw one world from two eyes | 1 |
| **total** | **384** | **165** | | |

The 18 rewrites keep each test's outcome and change how it is reached. Six
kinds of change:

- Drop source inspection and schema-constant pins (`VERSIONS`,
  `WIRED_SCHEMA`, `NO_RUN`).
- Drive spawn through `patches.spawn` instead of private renamers.
- Round trip installs through `Install.load`.
- Write the empty-frame file in the save schema instead of /7.
- Run grouped goldens on one or two patches instead of every patch.
- Keep only the import rule in the playlist wall test, and prove the pad's
  save by the file it writes.

Some kept tests protect outcomes that belong to other parts' specs. Each is
parked under its nearest library outcome until that part's spec claims it:

- the multi-scene looks (graph and render)
- the GL release of a scene target (render)
- desk soft pickup (desk)
- the meta-param refusal at Learn (routing)
- `--laptop` (host)
- hands-through-effects (graph)

### Gaps

After the rebuild, `rebuild/library.json` lists no outcome as unproven.
Three outcomes had no kept test, and each gets a test written fresh:

- **library.13** (severity 3): when `config.toml` will not parse, the
  library stays where it last was. New:
  `test_shared_folder.py::test_a_config_that_will_not_parse_keeps_the_library_where_it_last_was`.
- **library.22** (severity 2), the groups half: undo of a load restores the
  groups and the group-number floor, and a deleted member leaves its group.
  New:
  `test_what_a_load_replaces.py::test_a_load_undo_restores_the_previous_groups_and_group_floor`.
- **library.29** (severity 1): only `patches.py` and `playlist.py` had a wall
  test. New:
  `test_layering.py::test_library_never_imports_config_and_sharedfile_imports_nothing_of_the_package`.

Until these are written, those three outcomes have no test at all.

### Cuts, by reason

**history** (133 cases, 125 functions). Migration rungs and layouts the
library is already past. The largest group is the 23 functions in
`test_format_lane.py` and `test_migrate_library.py` that drive
`tools/migrate_library.py` over the `presets/` and `projects/` layout. Other
examples:

- `test_camera.py::test_a_loadable_2_pan_in_px_is_read_in_world_units`: the
  px-to-world `pan_world` rung, below /11.
- `test_desk_templates.py::test_ten_drops_the_template_and_its_dark_rows_and_the_labels`:
  the `ten` rung that retired desk templates.
- `test_format_lane.py::test_a_show_as_its_install_keeps_every_live_value`:
  the project/3 to install/1 conversion.
- `test_desk_coverage.py::test_the_committed_report_is_fresh_and_regenerates_byte_identical`:
  holds a report committed under `docs/plans/assets` to the tool's output.

**detail** (61 cases, 58 functions). Pins with no outcome behind them:

- `test_config.py::test_a_file_with_only_output_says_nothing`: asserts only
  that stderr is empty.
- `test_config.py::test_the_laptop_flag_and_its_alias`: the argparse
  spelling of `--laptop` and `--single`.
- `test_camera.py::test_the_eye_params_are_the_loadables_and_default_to_the_old_view`:
  the eye params' ranges, tapers and defaults.
- `test_format_lane.py::test_the_kinds_say_one_thing`: module constants
  equal one another.

**duplicate** (47 cases, 43 functions). The same proof by the same road:

- `test_desk_faders.py::test_the_fader_rows_round_trip_through_save_and_load`:
  fader rows are ordinary desk rows, already covered by the desk round trip.
- `test_library.py::test_the_bank_is_twenty_four_and_the_f_keys_eight`:
  covered by loading every far slot.
- `test_loadable.py::test_a_new_loadable_does_not_depend_on_what_was_loaded`:
  the fresh-values test already runs New after two different patches.
- `test_playlist.py::test_a_huge_number_in_a_real_file_is_only_a_row_left_out`:
  the same rows are parametrized cases of the bad-row test.

**dead** (12). The subject lives only under `tests/`:

- `test_config.py::test_every_test_runs_with_its_own_home`: the
  `HYPERSPACE_HOME` fixture.
- `test_library.py::test_the_owner_home_is_shaped_like_the_owners`: the
  `owner_home` fixture's shape.
- `test_loadable.py::test_lfo_breathes_macro_moves_brightness_up_and_speed_down`:
  the behaviour of a corpus patch.
- `test_golden_frames.py::test_a_value_moved_in_the_resaved_file_moves_the_picture`:
  the golden tool's own oracle.

Four of the 12 functions filed as dead test the `presets/` and `projects/`
not-moved layout (in `test_loadable_folders.py` and `test_move_library.py`).
The spec lists that layout under not-outcomes, so their reason is closer to
history.

**insolvent** (2). These can only fail if the test itself is edited:

- `test_loadable_folders.py::test_a_folder_slot_on_an_older_build_is_a_filled_slot_that_loads_nothing`:
  asserts a lookup function defined inside the test.
- `test_on_off_air.py::test_names_is_settles_one_road`: asserts a signature
  and one empty set.

## What the challengers changed

Two challenger passes tried to refute each verdict. The cut lens re-read
238 proposed cuts, and the keep lens re-read 386 proposed keeps. They
overturned 10 verdicts.

**Cuts restored (4).** For each, the challenger named a concrete change
that would break the app while every other kept test still passed:

- `test_playlist.py::test_two_quick_steps_on_go_on_two` (had been cut as a
  duplicate). The break: in `Playing.step`,
  `if self.stepping or by < 0:` becomes `if by < 0:`. After that, two quick
  presses of `playlist.next` go on one look instead of two, and the back
  test and every single-step test still pass.
- `test_playlist.py::test_play_with_nothing_chosen_says_so` (had been cut as
  detail). The break: drop the guard
  `if self.playlist is None or not self.playlist.entries` in
  `Playing.play`. Then play with no list chosen turns on, and the next
  `MetaController.tick` raises `AttributeError` from the frame loop every
  frame.
- `test_playlist.py::test_it_ticks_after_the_fader_so_it_sees_the_frames_deck_on_air`
  (had been cut as detail). The break: `MetaController.tick` calls
  `self.playing.tick(now)` before `self.follow_fader()`. Then, when a fade
  runs to within `LEAD_S` of its dwell, the next look loads onto the deck
  that is now fully on air, and the projector jumps.
- `test_retaper.py::test_a_patch_carries_the_marker_and_an_old_one_is_read_as_it_was`
  (had been cut as history). The break: `patches.lift` stops writing
  `UNITS_KEY`, or `params.DEPTH_TAPER` is renamed without `patches.UNITS`
  following. Then every patch lifted today is read as pre-taper, and each
  spawn rescales its route depths. Only the pre-taper half of this test is
  history.

**Keeps cut (6).** All six were cut as duplicates of a test that stays:

- `test_kinetic_presets.py::test_the_readme_copies_into_the_library_the_config_names`,
  a twin of the distort set's README test.
- `test_loadable_folders.py::test_a_save_as_a_qualified_name_writes_into_its_folder`,
  covered by the case-folding save test.
- `test_meta_line.py::test_a_newer_file_is_refused_as_an_older_build_refuses_a_ten`,
  marked for rewrite before the challenge. The refusals it would prove are
  already in `test_format_lane.py`, and project/4 is a kind no build writes.
- `test_on_off_air.py::test_a_pad_press_on_the_off_air_deck_reaches_only_it`,
  covered by the parametrized every-verb test.
- `test_plan31_32_merge.py::test_an_older_build_refuses_the_combined_save`,
  the same refusal as a /14 file read through the library.
- `test_scenes_numbered.py::test_a_patchs_scene_spawns_as_the_next_one_its_eye_renamed`,
  covered by its sibling spawn test.

## Not audited in this pass

These 14 parts were not judged. There are no readings for their 31 units,
so the tally has no verdicts for them, and no spec or rebuild was written.
Their 9,259 cases (5,831 functions) stand as they are.

| part | units | functions | cases |
|---|---:|---:|---:|
| render | 4 | 981 | 2,620 |
| graph | 4 | 768 | 1,368 |
| panel | 5 | 989 | 1,342 |
| devices | 5 | 1,052 | 1,278 |
| contracts | 1 | 238 | 505 |
| routing | 2 | 412 | 498 |
| host | 2 | 383 | 477 |
| media | 2 | 318 | 332 |
| registry | 1 | 134 | 191 |
| modulators | 1 | 136 | 169 |
| undo | 1 | 157 | 165 |
| learn | 1 | 90 | 118 |
| audio | 1 | 96 | 109 |
| world | 1 | 77 | 87 |

Nothing in `tests/` has been changed yet. This report covers the verdicts
and the planned layout only.
