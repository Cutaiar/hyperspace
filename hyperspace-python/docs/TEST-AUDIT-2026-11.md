# Test audit, November 2026

Each test was read against a spec of the architecture part it protects. The spec lists the outcomes that matter to someone using the app: what breaks, and how badly (severity 1 to 3). For each test the question was whether it proves one of those outcomes through the app's own code. Tests that do are kept, or kept with a rewrite. Tests that do not are cut, with a reason. Two challengers then tried to refute every verdict, one against the cuts and one against the keeps. Last, the kept tests were regrouped into a new layout under `tests/<part>/`, one file per topic of the spec.

All **15 parts** now have verdicts. The library was audited in an earlier pass, and its results are carried over unchanged. The other **14 parts** were audited in this pass: panel, registry, routing, learn, devices, audio, modulators, world, graph, media, undo, render, host, contracts.

Source data, all on the `test-audit/data` branch under `audit-data/`: `verdicts.json` (from `tools/suite_audit.py tally`), `spec/<part>.json`, `rebuild/<part>.json` and `.md`, `challenges/<unit>.{cuts,keeps}.json`, and `units/`. Nothing in `tests/` has been changed. This report covers the verdicts and the planned layout only.

## The numbers

Counts are test cases (one per parametrized case), as the tally reports them, unless a column says functions.

| | cases | functions |
|---|---:|---:|
| Suite before | 10,046 | 6,455 |
| Kept as they are | 6,269 | 4,046 |
| Kept, to be rewritten | 513 | 335 |
| Cut | 3,264 | 2,074 |
| Not judged | 0 | 0 |

The 4,381 kept and rewritten functions fold into **2,568 tests in 323 files** under `tests/<part>/`. 68 of those tests are written fresh for outcomes no kept test proved, and 386 are on the slow tier.

### By part

| part | cases before | kept | rewritten | cut | cut % | functions before | tests after | files after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Library (earlier pass) | 787 | 499 | 33 | 255 | 32% | 624 | 165 | 20 |
| Panel | 1,342 | 754 | 76 | 512 | 38% | 989 | 229 | 39 |
| Registry | 191 | 142 | 9 | 40 | 21% | 134 | 68 | 11 |
| Routing | 498 | 338 | 21 | 139 | 28% | 412 | 171 | 23 |
| Learn | 118 | 75 | 2 | 41 | 35% | 90 | 60 | 10 |
| Devices | 1,278 | 961 | 51 | 266 | 21% | 1,052 | 367 | 54 |
| Audio | 109 | 96 | 1 | 12 | 11% | 96 | 63 | 15 |
| Modulators | 169 | 143 | 3 | 23 | 14% | 136 | 89 | 11 |
| World | 87 | 79 | 0 | 8 | 9% | 77 | 59 | 11 |
| Graph | 1,368 | 330 | 142 | 896 | 65% | 768 | 180 | 38 |
| Media | 332 | 282 | 12 | 38 | 11% | 318 | 231 | 23 |
| Undo | 165 | 130 | 3 | 32 | 19% | 157 | 105 | 14 |
| Render | 2,620 | 1,909 | 34 | 677 | 26% | 981 | 491 | 27 |
| Host | 477 | 290 | 22 | 165 | 35% | 383 | 199 | 14 |
| Contracts | 505 | 241 | 104 | 160 | 32% | 238 | 91 | 13 |
| **total** | **10,046** | **6,269** | **513** | **3,264** | **32%** | **6,455** | **2,568** | **323** |

### Cuts by reason

| part | dead | history | detail | duplicate | insolvent | total |
|---|---:|---:|---:|---:|---:|---:|
| Library | 12 | 133 | 61 | 47 | 2 | 255 |
| Panel | 141 | 10 | 295 | 56 | 10 | 512 |
| Registry | 1 | 30 | 8 | 1 | 0 | 40 |
| Routing | 8 | 62 | 31 | 32 | 6 | 139 |
| Learn | 15 | 0 | 1 | 25 | 0 | 41 |
| Devices | 24 | 39 | 149 | 46 | 8 | 266 |
| Audio | 0 | 1 | 4 | 6 | 1 | 12 |
| Modulators | 1 | 8 | 5 | 9 | 0 | 23 |
| World | 5 | 1 | 1 | 1 | 0 | 8 |
| Graph | 632 | 96 | 139 | 24 | 5 | 896 |
| Media | 1 | 5 | 23 | 8 | 1 | 38 |
| Undo | 1 | 7 | 6 | 18 | 0 | 32 |
| Render | 157 | 28 | 320 | 168 | 4 | 677 |
| Host | 70 | 4 | 75 | 13 | 3 | 165 |
| Contracts | 66 | 25 | 56 | 11 | 2 | 160 |
| **total cases** | **1,134** | **449** | **1,174** | **465** | **42** | **3,264** |
| total functions | 392 | 317 | 1,010 | 313 | 42 | 2,074 |

- **dead**: its subject is gone or lives only under `tests/` (a removed function, a cut corpus, a harness helper).
- **history**: a migration rung, retired name or plan step the app is already past.
- **detail**: pins wording, a constant, a default or an internal that no outcome rests on.
- **duplicate**: another kept test proves the same thing by the same road.
- **insolvent**: cannot fail on any change of behaviour.

## Read this before building

Every judged function was checked against the tree at `5cbf02b` (main) for a `def` of its name in its file. Of the functions missing there, all but one exist at 93d7c47, the commit before the corpus cut (#533, 1c89dd0): the unit files list the suite as it stood then.

- **583 of the 2,074 cut functions are already gone.** Cutting them deletes nothing. The largest shares: graph 201, panel 122, library 106. Many of the dead verdicts say so themselves ("no longer in the file"). At main, 1,491 cut functions remain to delete.
- **337 of the 4,381 kept or rewritten functions are also gone from main.** All of them exist at 93d7c47, so the rebuild can still take their bodies from history, but an "as-is" move cannot find them in today's tree. By part: library 179, graph 54, panel 35, undo 26, devices 19, registry 10, routing 7, host 6, media 1.
- The host challenger caught the same thing for 11 host keeps: it cut them because the reader had judged bodies from 93d7c47 that main no longer has. No other part's challenger did so, and the rest stand as keeps.
- The tally's "rewrite" is the reader's verdict. The rebuild's `how: rewrite` is the designer's plan for a new test, so the two counts differ.

## Library (earlier pass, carried over)

787 cases (624 functions) in 3 units: **499 kept, 33 rewritten, 255 cut**. The rebuild is **165 tests in 20 files** under `tests/library/` (10 slow; 51 moved as-is, 95 merges, 16 rewrites, 3 new).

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

## Panel

1,342 cases (989 functions) in 9 units: **754 kept, 76 rewritten, 512 cut**. The rebuild is **229 tests in 39 files** under `tests/panel/` (13 slow; 48 moved as-is, 111 merges, 56 rewrites, 14 new).

### Spec

The control window: GRAPH always drawn, a side pane that shows one view at a time, every widget a view onto one registry param, the right-click menu with Learn / Unbind, the Replace / Keep modal, the on-screen desk and pad, the players board, and the headless pieces it drives.

The spec has 43 outcomes (8 severity 3, 32 severity 2, 3 severity 1). The severity-3 ones:

- **panel.5** The Replace / Keep question (and the pair and spawn-conflict questions) is drawn every frame before anything else, whatever page is up, with the panel hidden too.
- **panel.9** A picture-graph edit on GRAPH lands only if the new section reads back clean, as one undo step.
- **panel.14** Spawning a saved patch onto the canvas is one undo step through the ordinary doors and writes no file.
- **panel.26** The panel shows the deck its own pointer is on and says which deck, red off air.
- **panel.27** GRAPH's deck row loads a patch onto the deck off air, refused while the crossfader is between its ends.
- **panel.28** A patch strip shows the name and dirty dot; save writes over the loaded patch's own file; edits write no file.
- **panel.29** `<machine>/ui.json` is read leniently and written atomically.
- **panel.37** Node mode's saved form reads any file without failing and keeps one entry per player and controller kind.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_widgets_write_the_base.py` | 25 | 8 (1 slow) | every widget writes the param base; a modulated one shows base, ghost and base -> effective | 1, 4, 22, 23 |
| `test_fine_drag.py` | 22 | 7 | Shift for a tenth as far, no jump, one undo step, FINE in the tooltip | 3 |
| `test_param_menu.py` | 10 | 4 | the right-click menu: id, performers, Learn, Unbind, Route a lane here | 4, 7, 8, 22 |
| `test_replace_keep_modal.py` | 20 | 7 | the Replace / Keep and pair questions: always drawn, held learn, withdrawn when stale | 5, 7, 8, 14 |
| `test_click_to_map.py` | 9 | 4 (2 slow) | picking a desk control on screen and mapping it onto a param | 6 |
| `test_routing_and_graph.py` | 8 | 5 | ROUTING and GRAPH as two views of one table | 5, 7 |
| `test_graph_refusals.py` | 10 | 4 | GRAPH edits that cannot be made are refused in words and change nothing | 8, 11, 16 |
| `test_picture_graph_edits.py` | 13 | 8 (1 slow) | a picture-graph edit lands only if the section reads clean, as one undo step | 8, 9, 10, 20, 22, 28, 32 |
| `test_wires_and_deletes.py` | 7 | 5 | one wire per port; what a delete takes and what it keeps | 9, 10, 13 |
| `test_canvas.py` | 16 | 7 | the canvas is the whole graph; collapsed nodes and bundles | 11, 13, 16, 17, 20, 39 |
| `test_add_and_drop_nodes.py` | 17 | 8 | the picker, starters, numbering, splicing onto a cable, LFO and envelope banks | 12, 13 |
| `test_spawn_and_take_over.py` | 15 | 7 | spawning a saved patch; host ports; the take-over chip; saving a group as a patch | 9, 10, 14 |
| `test_groups.py` | 0 | 2 | group, ungroup, rename, open/close, move | 15 |
| `test_layout_and_keys.py` | 6 | 7 (1 slow) | positions, Turbo Tidy, framing, slings; GRAPH's own keys | 17, 18 |
| `test_thumbnails.py` | 7 | 3 (1 slow) | pictures on GRAPH: wanted only when drawn and on screen; no output pixel moved | 11, 19 |
| `test_selection.py` | 11 | 6 | GRAPH's selection: published, drivable, shown in the side pane | 20, 21, 34 |
| `test_side_pane.py` | 13 | 5 (1 slow) | one view at a time, PAGE_KEYS, walking views, reaching every view by mouse | 21, 23, 35 |
| `test_pane_fit.py` | 26 | 8 (1 slow) | every section stays inside the pane at every width from SIDE_MIN | 21, 22, 28, 32, 34 |
| `test_widget_ids_and_kit.py` | 8 | 4 | imgui ids, ##<param id>, and HYPERSPACE_KIT=0 | 22, 23, 24, 40 |
| `test_undo_under_the_mouse.py` | 5 | 2 | Cmd-Z goes to the stack of what is under the mouse | 25, 33 |
| `test_decks.py` | 3 | 2 | the panel shows its own deck and says which; red off air | 26, 31 |
| `test_load_and_save_as.py` | 13 | 3 | GRAPH's deck row: load..., save as, save as name, save to location | 27 |
| `test_patch_strip.py` | 8 | 4 | the dirty dot, save, New, the patches fold; edits write no file | 28 |
| `test_media_page.py` | 13 | 6 | MEDIA: bins, tabs, the live picture, NDI, the banner, the library view | 19, 28, 32 |
| `test_ui_json.py` | 3 | 2 | <machine>/ui.json: read leniently, written atomically | 22, 29 |
| `test_control_window.py` | 9 | 4 | CONTROLS pinned in the window beside the desk and pad; the imgui renderer | 21, 30, 31, 43 |
| `test_on_screen_desk.py` | 15 | 5 | the APC40 drawn from the live table | 30, 31 |
| `test_on_screen_pad.py` | 24 | 9 | the gamepad drawn from the live table; its four views | 31, 39 |
| `test_outputs_and_system.py` | 14 | 6 | OUTPUT and SYSTEM say what is shown, what is black, every device and alert | 32 |
| `test_players_board.py` | 49 | 13 | the players board: mouse-only moves through the meta controller, the tray, keys | 25, 33 |
| `test_kinect_pane.py` | 12 | 6 | a Kinect's pane asks through request and shows telemetry | 34 |
| `test_analyzer.py` | 10 | 5 (1 slow) | analyzer scenes, resets, bands, the band editor; the analyzer's name | 35, 36, 42 |
| `test_node_mode_saved_form.py` | 6 | 3 | node mode's saved form: lenient read, one entry each, written only when pointed | 37, 38, 39 |
| `test_node_mode_map.py` | 56 | 15 (3 slow) | a controller's node-mode map is derived: what fills, what is kept, what is over, what is refused | 38, 39 |
| `test_node_mode_rows.py` | 47 | 15 (1 slow) | node mode's rows: only in the NodeDesk, shadowing and restoring, decks, modulators | 3, 37, 38, 39, 40 |
| `test_node_mode_on_graph.py` | 19 | 8 | node mode's rows drawn on GRAPH as their own cables | 8, 11, 20, 31, 39 |
| `test_sequencer_page.py` | 18 | 7 | the APC40 sequencer page and the on-screen SEQ grid | 31, 40 |
| `test_sinks_and_sources.py` | 4 | 3 | Learn sink, FACES + source, ROUTING add | 41 |
| `test_import_walls.py` | 1 | 2 | what the panel may import and call | 2, 42 |
| **total** | **572** | **229** | | |

### Gaps

`rebuild/panel.json` lists no gap. Three outcomes had no surviving test and get new ones: panel.15 (group edits, two tests), panel.18 (GRAPH's bare keys) and panel.42 (the analyzer naming and the groupwords leaf). New tests also fill the uncovered halves of panel.9, .14 and .26 (all severity 3) and of panel.2, .12, .16, .17, .24 and .41.

The readers flagged eleven behaviours the spec does not name (among them the taper round trip, Find NDI, the playlist popup, the players tray and its O / Esc keys). Each is filed under the nearest panel outcome until the spec claims it.

### Cuts, by reason

**detail** (295 cases, 256 functions). For example:

- `test_aux_ports.py::test_with_no_effect_state_to_ask_every_port_is_drawn`: asserts only the fallback of aux_shown for a bare object() stand-in, a private choice no outcome depends on
- `test_black_is_clear.py::test_which_nodes_can_be_keyed`: pins graphview.keyable's list of kinds, which the node-menu test already shows for scene vs shape
- `test_control.py::test_depth_taper_default`: pins one tuned taper value (position 100 is 2.6)

**dead** (141 cases, 105 functions). For example:

- `test_aux_ports.py::test_the_aux_port_only_where_the_file_reads_it_or_a_wire_goes_in`: the function is no longer in the file (the corpus cut #533 removed it)
- `test_graphview.py::test_a_change_of_canvas_size_moves_no_node`: the test is no longer in the file; the corpus cut removed it
- `test_nodemode.py::test_a_load_with_no_key_points_at_nothing`: already gone from tests/ (built on the cut corpus loadables)

**duplicate** (56 cases, 36 functions). For example:

- `test_control_widgets.py::test_points_plane_sets_its_x_and_y`: same pad drag as the Prism test on another effect, plus a pad-table pin
- `test_knob_fields.py::test_a_field_dropped_on_a_knobs_row_is_its_port`: pins knob_pin's pin-id strings; the drop-on-a-row outcome is proved by wiring onto param:fx.wave.amount through Edit.wire
- `test_meta_controller.py::test_the_first_desk_carries_the_sequencer_page`: asserts the page object's reg attribute follows the desk, which the other test proves by steps landing on the desk's deck

**history** (10 cases, 10 functions). For example:

- `test_graphview.py::test_no_plumbing_words_remain`: asserts retired names (PLUMBING, FrameNode, canvas_name ...) are absent from graphview, a plan's cleanup step
- `test_person_words_saved.py::test_the_sections_word_changes_no_byte_of_a_saved_show`: monkeypatches META_SECTION back to the retired word 'session' to check a rename left the bytes alone
- `test_seq_page.py::test_older_files_get_send_a_unless_it_is_taken`: tests the plan-31 top-up of older bindings files, a migration step; bindings loading is the routing part's

**insolvent** (10 cases, 10 functions). For example:

- `test_mask_thumbnails.py::test_a_box_with_no_mask_says_why_on_the_page`: only asserts box_lines was called with some non-empty text and the node has MASK_PIC thumb; it never checks a reason is said
- `test_node_desk.py::test_nothing_changes_for_a_table_with_nothing_pointed`: calls _modgraph_key twice and compares it to itself, so it cannot fail on any change
- `test_ui_lfo.py::test_the_page_draws_every_shape_and_sync`: draws frames with no assertion at all, so it fails only on an exception

## Registry

191 cases (134 functions) in 2 units: **142 kept, 9 rewritten, 40 cut**. The rebuild is **68 tests in 11 files** under `tests/registry/` (2 slow; 21 moved as-is, 36 merges, 6 rewrites, 5 new).

### Spec

The one address space for everything settable: every Param with its stable id, kind, taper, flags and patch / meta layer, its base and this frame's offsets, landed as base + offsets once a frame (`params.py`); `tapers.py`, the position-to-value map every fader and saved depth is measured along; and `writes.py`, how every road that moves a base tells undo.

The spec has 28 outcomes (8 severity 3, 19 severity 2, 1 severity 1). The severity-3 ones:

- **registry.3** A NaN or infinity never reaches a base or crashes the frame.
- **registry.4** Base and effective: each frame `apply` writes base + the sum of this frame's offsets.
- **registry.5** Every scene-setter writes the base while a param is modulated, and every reader shows the base.
- **registry.13** Every param is in exactly one layer (patch, shared meta, per-deck meta) by one rule.
- **registry.14** `snapshot` gives the base of every persisted param, never what a performer adds; `restore` sets each by its kind.
- **registry.15** The meta controller's params are one set shared by reference by every deck.
- **registry.16** Each param lands at most once a frame.
- **registry.23** `build_registry` declares the whole surface under stable ids, with no duplicate.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_tapers.py` | 6 | 6 | tapers: the position <-> value map every fader and saved depth is measured along | 1, 2, 8, 9, 14 |
| `test_base_and_landing.py` | 9 | 8 | base and effective: modulate, apply, let go, folding object writes, non-finite values, detents vs modulation, discrete hysteresis | 3, 4, 5, 6, 7, 8, 14, 25 |
| `test_kinds_and_steps.py` | 9 | 5 | each kind's normalised interface: norm, step, wrap and clamp, nudge and scale, the has-predicate walk | 5, 9, 10, 11, 12 |
| `test_flags_and_layers.py` | 14 | 6 | what a param is for: flags, the patch / shared-meta / per-deck-meta layer rule | 12, 13, 14, 22 |
| `test_snapshot_and_restore.py` | 5 | 3 | what a patch holds: snapshot by group, ids and part, restore, and the saved units marker | 13, 14, 27 |
| `test_shared_meta.py` | 10 | 7 (1 slow) | the meta controller: one set of params shared by reference, once-a-frame landing, the lead, the dial readings | 13, 15, 16, 22, 25 |
| `test_base_chase.py` | 17 | 10 | the base chase (deck.chase) and taking another deck's running state | 5, 15, 18, 19, 25 |
| `test_node_params.py` | 9 | 5 | params declared from a patch graph's nodes and the instance naming rule | 20, 21 |
| `test_surface.py` | 14 | 8 (1 slow) | the declared surface: build_registry's stable ids, live getters, aliases, the bank, add and remove | 11, 14, 17, 23, 24, 25 |
| `test_writes.py` | 20 | 9 | telling undo there was a write: marks on every base road, Observed settings | 4, 6, 25, 26 |
| `test_import_walls.py` | 1 | 1 | the import walls ARCHITECTURE names | 28 |
| **total** | **114** | **68** | | |

### Gaps

No gap. Five outcomes had no surviving test and get new ones: registry.2, .6, .7, .16 (severity 3, the frame mark) and .19. Still only partly covered: registry.17 (a trigger that adds or removes params during apply), registry.24 (only `band.sel` is tested), registry.12 ("trigger never persists" rests on the flags test).

### Cuts, by reason

**history** (30 cases, 10 functions). For example:

- `test_camera.py::test_every_corpus_pan_lands_inside_the_new_range`: converts the old px corpus files and pins party-mandala 190/324; a one-way migration result
- `test_hue_turn.py::test_an_old_speed_depth_is_retapered_as_hue_cycles`: checks the old-file depth retaper through RETIRED_SPECS; a one-way migration
- `test_joycon_v0.py::test_the_old_rows_on_those_controls_are_not_heard`: checks retired rows on LP/RP/LSTICK do nothing

**detail** (8 cases, 8 functions). For example:

- `test_base_chase.py::test_an_untouched_path_lands_as_it_did`: asserts private _trim, _pos, _chase of a path the base-chase never touched; the landing value is covered by the modulation tests
- `test_dial.py::test_the_params_restate_the_pads_readings`: compares two module constants with each other and the id strings
- `test_params.py::test_scene_names_match_loadables`: compares the scene.select names with the SCENES constant it is built from

**dead** (1 cases, 1 functions). For example:

- `test_layer_boundary.py::test_the_test_fails_on_neither_and_on_both`: tests layer_faults, a helper defined in the test file itself

**duplicate** (1 cases, 1 functions). For example:

- `test_base_chase.py::test_a_source_flickering_after_the_release_stays_put`: gap-and-return after release is the same ledger rule as the source leaving

## Routing

498 cases (412 functions) in 4 units: **338 kept, 21 rewritten, 139 cut**. The rebuild is **171 tests in 23 files** under `tests/routing/` (1 slow; 78 moved as-is, 65 merges, 21 rewrites, 7 new).

### Spec

How every source reaches a parameter: Binding rows (keys, pad, MIDI desk layers, sinks, performer routes), the referee that keeps one performer per param and keeps loadable patches off meta params, `bindings.json` (the meta controller's rows only, backed up before any rewrite), and each deck's Router with its dependency-ordered modulation pass.

The spec has 41 outcomes (3 severity 3, 35 severity 2, 3 severity 1). The severity-3 ones:

- **routing.8** A loop with no delay in it is refused without hanging the frame; its last cable is kept off with a note.
- **routing.17** `bindings.json` holds only the meta controller's rows, in the newest schema.
- **routing.18** No backup, no rewrite: a load that changes `bindings.json` copies it first, and leaves it alone when it cannot.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_push_position_turn.py` | 11 | 8 | the three performer ops a route does in the modulation pass: push, position, turn | 1, 2, 3, 4, 5 |
| `test_when_a_row_acts.py` | 7 | 4 | dormancy: a row acts only while its source is live, its gate is open and its target may be driven | 4, 6, 11, 20 |
| `test_macros.py` | 8 | 6 | macros: depth subscribers scale routes, base subscribers follow the macro's base | 5, 7, 26 |
| `test_modulation_graph.py` | 13 | 10 | the modulation pass as a dependency-ordered graph: order, loops, delays and when the plan is rebuilt | 2, 7, 8, 9, 10, 11, 12 |
| `test_modifiers.py` | 21 | 17 | the modifiers: what each kind computes, the mod:<n> lane it publishes, and how they live in the patch | 7, 9, 11, 12, 13, 17 |
| `test_one_performer.py` | 6 | 6 | the referee: one performer per param, at the door and on every load | 2, 14, 15 |
| `test_meta_boundary.py` | 11 | 4 | the wall between a loadable patch and the meta controller's params | 16, 38 |
| `test_bindings_file.py` | 17 | 11 | bindings.json: the meta controller's rows only, backed up before any rewrite, and older files brought forward | 16, 17, 18, 19, 38 |
| `test_rows_saved.py` | 7 | 2 | a Binding row saved and read back | 17, 20, 31 |
| `test_keys.py` | 6 | 3 | keys and the discrete ops a row does on its target | 21, 22 |
| `test_pad_buttons.py` | 34 | 14 | the pad's buttons: momentary, hold and learn presses, per pad and per deck | 4, 22, 23, 29, 35 |
| `test_pad_pairs.py` | 15 | 9 | pair addresses: two buttons read as one lane | 4, 23, 29, 34, 39 |
| `test_midi_desk.py` | 11 | 9 | the MIDI desk: dispatch by device and layer, set_desk, and the lights | 22, 24, 25, 27, 29 |
| `test_sinks.py` | 4 | 3 | sink rows: what goes out to the bridge each frame | 7, 17, 28 |
| `test_sources.py` | 8 | 6 | the shared sources: the address grammar, resolution, and each deck's own layer and clock | 12, 14, 24, 29, 30 |
| `test_motion.py` | 20 | 14 | the motion kernels and a row's feel | 1, 2, 31, 32, 33 |
| `test_players.py` | 21 | 11 | players: who holds which controller, its address, and players.json | 29, 34, 35 |
| `test_player_undo.py` | 25 | 9 | a player move or give as one step on the meta undo stack (reader-flagged outcome, filed under routing.34) | 4, 34, 35 |
| `test_decks_and_pointers.py` | 36 | 13 | which deck a controller acts on: pointers, holders, and what follows a player | 4, 29, 30, 34, 35 |
| `test_factory_table.py` | 8 | 6 | the factory meta table a fresh install gets | 22, 23, 24, 38 |
| `test_pinch.py` | 0 | 1 | the trackpad pinch | 36 |
| `test_legacy6.py` | 0 | 1 | Legacy 6 parity with the reference drive | 37 |
| `test_import_walls.py` | 7 | 4 (1 slow) | what routing and its leaves may import | 39, 40, 41 |
| **total** | **296** | **171** | | |

### Gaps

No gap. Four outcomes had no surviving test and get new ones: routing.27 (the light rule), .33 (copy carries the followers), .36 (the pinch) and .37 (Legacy 6 parity, on a short synthetic trace in place of the cut golden sweep). Still only partly covered: routing.2, .24 and .29.

### Cuts, by reason

**history** (62 cases, 45 functions). For example:

- `test_calm_lanes.py::test_a_calm_push_keeps_its_depth_and_a_fader_becomes_a_push`: tests tools/calm_lanes.py, a one-time rewrite of the owner's library (2026-11-02); no spec outcome depends on it
- `test_desk.py::test_an_old_bindings_file_is_sorted_in_memory_and_its_loadable_rows_carried`: loads a schema-2 bindings file that no Mac still holds; routing is at bindings/4
- `test_desk_faders.py::test_an_older_meta_file_moves_the_fader_rows_to_shift_once`: migrates a pre-plan-24 bindings.json one time; the owner's file has long since moved

**duplicate** (32 cases, 27 functions). For example:

- `test_format_lane.py::test_nsew_is_one_idempotent_word_map`: pad-word renaming is proved end to end on the owner's bindings by the first-launch test
- `test_layer_boundary.py::test_every_factory_row_on_the_class_is_the_meta_controllers`: a subset of the factory-rows-on-a-meta-param check
- `test_macros.py::test_a_scale_on_a_meta_param_is_left_alone`: the kept master.gain scale is also asserted in the patch-param scale test, plus a corpus-count check

**detail** (31 cases, 31 functions). For example:

- `test_desk_coverage.py::test_the_loadable_layer_is_the_three_strips_and_the_maps_loadable_controls`: pins the glyph list of a reporting tool's layer, no outcome of the router or desk
- `test_desk_faders.py::test_lines_and_points_opacity_are_patch_params_at_one`: asserts the defaults and range of two view params, not a routing outcome
- `test_desk_findings.py::test_in_alternate_mode_the_activator_is_one_press_a_flip`: baseline of the simulated desk in alternate mode, an adapter detail

**dead** (8 cases, 7 functions). For example:

- `test_modifiers.py::test_the_modifiers_strip_draws_its_blocks_and_routing_points_to_graph`: draws ROUTING's modifier strip, which the real page no longer draws; modifiers are edited on GRAPH
- `test_on_off_air.py::test_is_invariant_parses_nothing_once_it_has_seen_a_control`: no function of this name is in tests/test_on_off_air.py any more; the unit file is stale for it
- `test_players.py::test_every_corpus_loadable_lands_as_before_with_players_and_a_list`: the test and the corpus it walked are gone from the repo after the corpus cut, so nothing runs it

**insolvent** (6 cases, 6 functions). For example:

- `test_node_mode_pad.py::test_one_accessor_for_what_runs_and_the_panel_names_the_stick`: ends on `describe(...) or describe(...)` which is always true, and the rest checks the performers/performer_of accessors, not an outcome
- `test_players.py::test_main_builds_the_players_before_the_devices_and_moves_none`: asserts substrings of app.main's source text; no behaviour is exercised
- `test_routing.py::test_legacy_planedrive_is_the_reference_formula`: compares legacy_planedrive to the same inline formula, never the legacy6 routes the outcome is about

## Learn

118 cases (90 functions) in 1 unit: **75 kept, 2 rewritten, 41 cut**. The rebuild is **60 tests in 10 files** under `tests/learn/` (2 slow; 44 moved as-is, 11 merges, 2 rewrites, 3 new).

### Spec

How a person maps a control onto a param without editing a file: one armed param shared by every adapter, the held Replace / Keep and pair questions, the picked desk control, Learn sink and Unbind, the one table of what a new route lands as (`row_for`, `land_moved`), and the click-to-map offer.

The spec has 26 outcomes (7 severity 3, 16 severity 2, 3 severity 1). The severity-3 ones:

- **learn.4** A desk learn binds one patch-layer row into the loaded patch, with the right encoding, writing no file.
- **learn.5** A desk learn on an invariant control, or with the global layer up, is refused in words and stays armed.
- **learn.6** No learn by any road makes a patch row on a meta param.
- **learn.7** The desk's SAVE takes no learned control; a held-only param refuses a CC.
- **learn.13** A hand or stick learn onto another performer's target is held for Replace / Keep.
- **learn.15** A pad or D-pad learn lands a meta row in `bindings.json` at once, with no undo step and no patch dirt.
- **learn.20** Unbind removes the patch's rows and routes on the param as one undo step, and never a meta row.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_arming.py` | 5 | 4 | arming: what can be armed, what completes an armed learn, and how arming starts clean | 1, 2, 3, 16 |
| `test_desk_learn.py` | 3 | 3 (1 slow) | desk learn: a knob, fader or button bound into the loaded patch, and what the desk refuses | 4, 7, 12, 13, 21, 25 |
| `test_click_to_map.py` | 5 | 4 | click-to-map: picking a control then a param, and the ranked offer of what a patch can show | 5, 6, 8, 23, 24 |
| `test_what_cannot_be_learned.py` | 8 | 7 | refusals: meta params, settings no hand can follow, and the drift that must not end a learn | 6, 14, 15, 16 |
| `test_route_table.py` | 13 | 14 | the one table of what a hand, stick, lane or LFO learn lands as (row_for, land_moved) | 3, 9, 10, 11, 13, 26 |
| `test_one_axis_one_param.py` | 6 | 4 | one learned axis drives one param, and a performer's target is asked for (Replace / Keep) | 12, 13 |
| `test_pad_and_sink_rows.py` | 5 | 4 | meta rows in bindings.json: pad button and D-pad learns, and Learn sink | 15, 19 |
| `test_pairs.py` | 22 | 17 (1 slow) | pair learns: two presses on one pad, the keep both / take over question, and which undo stack it lands on | 15, 16, 17, 18 |
| `test_unbind.py` | 2 | 2 | Unbind: what it removes, what it never removes, and its undo step | 13, 20 |
| `test_status_line.py` | 0 | 1 | what a learn says: one status line per outcome | 22 |
| **total** | **69** | **60** | | |

### Gaps

No gap. Three outcomes had no surviving test and get new ones: learn.10, .11 and .22. Thin: learn.5 (severity 3) is proven only through the picked-control road, because the knob-learn version was cut as a duplicate; learn.21 only for the desk road.

### Cuts, by reason

**duplicate** (25 cases, 15 functions). For example:

- `test_base_chase.py::test_a_knob_is_refused_in_words`: same refusal of a desk learn on deck.chase as the button test, only with a CC and with no words asserted
- `test_layer_boundary.py::test_a_bare_arm_still_waits_for_a_pad_button`: no longer in tests/test_layer_boundary.py (removed with the corpus cut in #533); the outcome is held by the named test
- `test_learn.py::test_a_hand_learn_writes_a_route_into_the_loaded_loadable`: no longer in tests/test_learn.py; the hand route landing in the table with no file is held by the named test

**dead** (15 cases, 5 functions). For example:

- `test_desk_coverage.py::test_the_offer_reads_routes_and_macros_as_routed`: no longer in tests/test_desk_coverage.py; it read a corpus patch's routes and the corpus was cut in #533
- `test_layer_boundary.py::test_a_pad_learn_on_a_load_still_lands_and_loads_off_air`: no longer in tests/test_layer_boundary.py (removed with the corpus cut in #533)
- `test_learn.py::test_a_knob_learn_replaces_an_any_channel_row_on_the_same_knob`: no longer in tests/test_learn.py; it rode a corpus patch's rows

**detail** (1 cases, 1 functions). For example:

- `test_person_words.py::test_every_door_says_a_blocked_control_in_one_set_of_words`: pins the exact blocked_words sentences and a private _table_name helper; the outcome (refused, said which control and why) is asserted through learn_control and pick in other tests

## Devices

1,278 cases (1,052 functions) in 9 units: **961 kept, 51 rewritten, 266 cut**. The rebuild is **367 tests in 54 files** under `tests/devices/` (25 slow; 123 moved as-is, 202 merges, 39 rewrites, 3 new).

### Spec

Every input and output the meta controller lists: the device registry that opens each behind its own entry, polls, feeds and sends in the frame's three slots, retries and watches the shared `devices.json`; and each kind's adapter (MIDI desks, gamepads of every road, hands, OSC, point clouds, Kinect, displays, the totem and the poi).

The spec has 44 outcomes (10 severity 3, 32 severity 2, 2 severity 1). The severity-3 ones:

- **devices.1** One device's exception never stops the frame.
- **devices.2** Each listed device opens behind its own entry and is retried on a schedule.
- **devices.4** The device list can change while the app runs.
- **devices.5** Quit and restart close every device, last listed first, best-effort.
- **devices.13** Looking for MIDI ports never crashes the app.
- **devices.19** Holds and the two-handed save never lose a patch.
- **devices.30** `hands.json` keeps the box's calibration, and an older file is backed up first.
- **devices.36** `devices.json`, shared by both Macs, never renumbers or loses a role.
- **devices.37** No disk on the frame thread.
- **devices.39** A display can be unplugged and plugged back mid-show.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_one_device_fails_alone.py` | 8 | 6 | a device's exception, a failed open, the retry schedule and a lost device (devices.1, 2) | 1, 2, 9, 23, 32, 33 |
| `test_entries_and_list_changes.py` | 12 | 7 (1 slow) | each entry one device, and the list changing while the app runs (devices.3, 4) | 1, 3, 4, 7, 8, 24, 27 |
| `test_close.py` | 9 | 6 | quit and restart close every device, last listed first, best-effort (devices.5) | 5, 6, 19, 21, 23, 25 |
| `test_frame_slots_and_decks.py` | 15 | 8 | the three frame slots in list order, and each device acting on the deck its pointer is on (devices.6) | 6, 9, 11, 12, 14, 17, 19, 20, 25, 29 |
| `test_schemes_and_ownership.py` | 6 | 3 (1 slow) | the schemes, wants and rows the registry hands out, and which desk owns the bare rows (devices.7, 8) | 7, 8, 36 |
| `test_coming_and_going.py` | 12 | 7 | devices connecting, lost or off are said once and listened for; the SYSTEM lines and the patch's wanted devices (devices.9) | 2, 4, 9 |
| `test_sinks.py` | 22 | 11 | sink rows seeded once, and the bridge and midi-out sinks sending effective values out (devices.10, 11) | 1, 10, 11, 12, 13, 31 |
| `test_bridge_in.py` | 6 | 4 | the DAW bridge's ext lanes coming in (devices.12) | 12 |
| `test_midi_ports.py` | 17 | 9 | looking for MIDI ports never crashes the app (devices.13) | 13, 38 |
| `test_desk_dispatch.py` | 11 | 7 | which rows a desk message goes to: invariant, the layer that is up, a second desk, the desk log (devices.14) | 8, 14, 15, 16, 18, 21 |
| `test_desk_ops.py` | 15 | 6 (1 slow) | each desk op writes the base as it says, and every op is a scene-setter (devices.15) | 15, 16, 18, 19, 21 |
| `test_desk_pickup_and_fine.py` | 25 | 13 (1 slow) | soft pickup, the APC40 knob catch, layer switches, loads and reconnects; FINE (devices.16) | 6, 14, 16, 17, 18, 19, 21 |
| `test_desk_glide.py` | 14 | 8 (1 slow) | knob glide with desk.slew above 0, and no glide at 0 (devices.17) | 5, 15, 16, 17, 18 |
| `test_desk_feedback.py` | 8 | 5 | rings, LEDs and bank pads show the engine; redraws darken what no row draws (devices.18) | 15, 17, 18 |
| `test_desk_holds_and_save.py` | 13 | 5 (1 slow) | holds, bank pads and the two-handed save never lose a patch (devices.19) | 14, 19, 21 |
| `test_desk_learn.py` | 15 | 7 | a desk Learn: candidates, the APC40 at once, a generic desk listening (devices.20) | 8, 14, 16, 20 |
| `test_apc40_profile.py` | 8 | 5 | the APC40: modes on open and close, falling back to power-up mode, its default map (devices.21) | 14, 20, 21 |
| `test_idle_lights.py` | 18 | 8 | idle lights: when they start, what counts as a touch, yield_to apps, ending dark (devices.22) | 5, 22 |
| `test_pads_xbox_and_usb.py` | 14 | 5 | Xbox pads over GLFW and the wired 360 over libusb read in the pad vocabulary (devices.23) | 23 |
| `test_pads_sony.py` | 18 | 9 | DualSense and Edge over hidapi USB and Bluetooth, and GLFW where hidapi cannot load (devices.23) | 23, 24, 27 |
| `test_pads_nintendo.py` | 30 | 14 (3 slow) | Joy-Cons and the Pro Controller: setup, flash calibration, drift, sleep and wake (devices.23) | 1, 2, 23, 27, 41 |
| `test_pad_tapes.py` | 4 | 3 | a recorded pad tape plays as a pad (devices.23) | 1, 23 |
| `test_pad_roles.py` | 18 | 5 | which pad is which role: controller specs, joystick pins, the lent USB reader, layouts (devices.24) | 3, 23, 24, 41 |
| `test_pad_rows_and_camera.py` | 6 | 3 | a pad's rows each frame and the steering pad's camera job (devices.25) | 6, 23, 24, 25, 41 |
| `test_pad_dial.py` | 9 | 4 | a stick read as a dial: eight sectors, petal or blend (devices.25) | 25 |
| `test_pad_node_mode.py` | 10 | 3 | a pad's node-mode map from its model, and its rows as pushes (devices.25) | 24, 25 |
| `test_pad_learn.py` | 15 | 6 | learn pad: buttons, axes, dials, touch and tilt, pairs, and what a learn ignores (devices.26) | 3, 7, 26 |
| `test_pad_touch_and_motion.py` | 13 | 6 | a Sony pad's touch: and motion: lanes, and a pad's natural pairs (devices.27) | 7, 27, 28 |
| `test_pad_outputs.py` | 8 | 4 | a pad with outputs is a sink: effects, change-gating, encodings (devices.28) | 5, 28 |
| `test_hands_shaping.py` | 17 | 7 | the twelve palm axes shaped: rotations, dead zones, curves, envelopes, springs; pinch switches (devices.29) | 29 |
| `test_hands_box.py` | 12 | 5 | the interaction box: absent outside it with a BOX_EDGE margin, sweeping it (devices.29) | 29, 30 |
| `test_hands_rows.py` | 18 | 7 | hand rows: release when the hand leaves, catch on return, pinch gates, named addresses (devices.29) | 29, 31 |
| `test_hands_learn.py` | 13 | 4 | a hand Learn completes from that hand's axis moving LEARN_MOVE (devices.29) | 29 |
| `test_hands_dance_and_grab.py` | 18 | 6 | the dance lanes and the two grabs after the older lanes (devices.29) | 29 |
| `test_hands_leap.py` | 9 | 4 | the Leap source: connecting, frames, skeletons, staleness, failures (devices.29) | 1, 29, 31, 32 |
| `test_hands_room_lanes.py` | 21 | 8 | the six room lanes per hand: angles in the room's frame, the pole cone, the seam, NaN when no frame (devices.29) | 29 |
| `test_hands_turn.py` | 47 | 14 (2 slow) | a turn row on a room lane, clutched by its grab: turning, wrapping, cuts, undo steps, re-pointing, saving (devices.29) | 29 |
| `test_hands_json.py` | 22 | 7 | hands.json keeps the box's calibration as hyperspace.hands/3, with a backup of an older file (devices.30) | 30 |
| `test_hands_daw.py` | 13 | 6 | the hands' DAW out: layouts, encodings, rate and hysteresis, presence and pinch notes (devices.31) | 11, 29, 31, 38 |
| `test_hand_tapes.py` | 7 | 4 (1 slow) | a hand tape plays as the camera, on a loop, never levelled (devices.32) | 32 |
| `test_hands_drawn.py` | 10 | 6 (6 slow) | the hands drawn in the scene or as a layer, the mirror and the flips (devices.32, ghost hands; no spec outcome of its own) | 1, 32 |
| `test_osc.py` | 12 | 7 | an OSC device added by its entry alone: axes, hits, connected, ports, learn (devices.33) | 2, 5, 7, 33 |
| `test_point_clouds.py` | 7 | 5 | point clouds on the registry, the cloud file, cloud devices playing at their own rate (devices.34) | 1, 2, 7, 34 |
| `test_kinect.py` | 17 | 9 (1 slow) | a Kinect publishes its cloud and pictures, placement per run, a missing or silent sensor (devices.35) | 2, 34, 35 |
| `test_kinect_requests.py` | 25 | 9 (2 slow) | nothing moves the Kinect by itself: requests checked, clamped, served on its thread; sink rows (devices.35) | 35 |
| `test_device_list_roles.py` | 23 | 10 | devices.json never renumbers or loses a role; both Macs converge (devices.36) | 3, 4, 36, 37, 38 |
| `test_device_list_disk.py` | 14 | 8 (1 slow) | no disk on the frame thread: a stalled or unmounted drive, quitting (devices.37) | 4, 36, 37, 38 |
| `test_device_list_seed_and_on_off.py` | 15 | 5 | config.toml seeds the list once per Mac; on / off is each Mac's (devices.38) | 36, 37, 38 |
| `test_display_hotplug.py` | 30 | 13 | a display unplugged and plugged back mid-show: hide, hold, close in order, come back (devices.39) | 1, 39 |
| `test_control_window_and_rows.py` | 17 | 5 | the control window is never hidden; display rows act here, the other Mac's wait; numbers by uid (devices.40) | 40 |
| `test_totem.py` | 32 | 13 | the totem: the first motion pad turns the shape's planes and tilts the pan; off, nothing jumps (devices.41) | 23, 25, 41, 42 |
| `test_poi.py` | 29 | 11 | the poi: a weight on a string from the pad's handle, written as home + offset, held to the screen (devices.42) | 42 |
| `test_poi_guide.py` | 7 | 4 (1 slow) | the poi's guide drawn over each output after the hands (devices.42) | 42 |
| `test_import_walls.py` | 5 | 3 (2 slow) | devices.py the one importer of adapters; the hands package liftable (devices.43, 44) | 43, 44 |
| **total** | **819** | **367** | | |

### Gaps

No gap. New tests cover facets nothing reached: devices.1 (a raise in open, learn, act or send; the old tests raised only in poll and feed), devices.37 (the board saying a stalled drive, and the launch wait) and devices.38 (a new controller adopts nothing until dragged to a player). Thin: devices.5 and devices.43.

### Cuts, by reason

**detail** (149 cases, 143 functions). For example:

- `test_bridge.py::test_rate_zero_sends_every_frame_it_changes`: rate = 0 meaning unlimited is a config corner the spec does not state; the rate limit itself is held by the neighbouring test
- `test_cloud_node.py::test_the_listed_roles_are_the_cloud_devices_of_the_registry`: pins the graph.cloud_roles helper against namespace stubs and a raising iterable; the cloud node's behaviour is held by the graph tests
- `test_device_wants.py::test_wants_builds_no_ports`: patches MidiDevice.sources and DeviceRegistry.lines to raise so wants must not call them; an internal cost choice with the same result either way

**duplicate** (46 cases, 45 functions). For example:

- `test_base_chase.py::test_a_cc_row_on_it_records_no_press_and_a_lost_desk_lets_go`: sets the param by hand, calls private _let_go_held and asserts it is off, the same let-go the cable-pulled test proves through poll
- `test_bridge.py::test_capacity`: the room arithmetic is proven end to end by the dropped-slots test
- `test_clouds.py::test_an_off_cloud_entry_opens_nothing`: a disabled entry becoming an off device is the generic rule proven for every kind

**history** (39 cases, 18 functions). For example:

- `test_bridge.py::test_bridge_is_off_by_default`: reads the old [bridge] config table, which the spec says is translated away; the bridge is a [[devices]] entry now
- `test_cloud_migration.py::test_an_old_show_gets_a_cloud_node_and_wire_per_device_it_drew`: loads a hand-built hyperspace.loadable/12 file to check the /12 to /13 migration; old-schema reading is not supported
- `test_devices.py::test_todays_meta_as_a_devices_list_equals_the_old_tables`: checks that the old [midi] table equals a [[devices]] block, a migration step and its note

**dead** (24 cases, 19 functions). For example:

- `test_clouds.py::test_the_fixture_is_what_the_committed_generator_writes`: checks that a test fixture matches the tools script that made it; the subject lives only under tests and tools
- `test_devicelist.py::test_the_stalled_test_would_catch_a_frame_that_blocks`: tests the Stalled harness defined in the test file by injecting regressions, no app outcome
- `test_hotplug.py::test_a_flap_doesnt_resize_output_1s_frame`: the function is no longer in tests/test_hotplug.py; commit 1c89dd0 removed it

**insolvent** (8 cases, 8 functions). For example:

- `test_devicelist.py::test_two_desks_of_one_name_are_one_to_mido_so_an_ordinal_could_open_nothing`: monkeypatches rtmidi and asserts mido's own get_devices and _open_port behaviour, no app code runs
- `test_hands.py::test_hands_page_draws_live_and_offline`: draws frames and asserts nothing
- `test_hands_dance.py::test_the_fixture_routes_every_new_source_once`: compares the fixture file with a constant in the same test file

## Audio

109 cases (96 functions) in 1 unit: **96 kept, 1 rewritten, 12 cut**. The rebuild is **63 tests in 15 files** under `tests/audio/` (2 slow; 43 moved as-is, 16 merges, 1 rewrites, 3 new).

### Spec

The audio source (input device, file playback, or the media mix), drained once a frame through a Web-Audio-equivalent FFT into the N-band analyzer whose lanes in [0, CEIL) every `lane:` route reads. It owns the band layout, the per-band strips and scenes, and the spectrum history the band editor draws.

The spec has 22 outcomes (3 severity 3, 17 severity 2, 2 severity 1). The severity-3 ones:

- **audio.5** A layout of 1 to 16 bands round-trips, so a saved band patch listens to the same bands.
- **audio.10** A curve reads from a tag in any case, a Curve or an index; band names are kept as stored.
- **audio.18** A device or file that cannot open leaves the engine off, returns False, and never raises.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_reference_parity.py` | 4 | 3 (1 slow) | the legacy six-band chain matches the frozen reference and the recorded traces | 1 |
| `test_lanes_in_range.py` | 5 | 4 | every lane stays finite in [0, CEIL), quiet bands read 0, soft_ceil keeps loud louder | 2, 3 |
| `test_normalisation.py` | 2 | 2 (1 slow) | AUTO and MANUAL normalisation per band | 4, 12 |
| `test_band_layout.py` | 5 | 7 | the band layout: save and load, add, remove, move, retune, coupling order, curve tags and the saved indices | 5, 6, 7, 8, 10, 11 |
| `test_band_weights.py` | 6 | 6 | where a band listens: edges, curves, bins | 9, 12 |
| `test_spectrum_history.py` | 2 | 2 | the spectrum history and band curves the band editor draws | 13 |
| `test_scenes.py` | 4 | 3 | scenes and strips landing on the analyzer's bands | 11, 12 |
| `test_band_controls.py` | 11 | 6 | the analyzer's band params on the panel: scene combo, strip loads, reset and undo, band edits through the registry | 5, 6, 11, 12 |
| `test_analyzer_words.py` | 10 | 3 | what the panel calls the analyzer, and the saved band ids | 5, 10 |
| `test_engine_frame.py` | 4 | 5 | the ring, the once-a-frame drain and step, and what the engine publishes | 14, 15, 21 |
| `test_sources.py` | 6 | 3 | switching source, failing to open, stopping | 14, 17, 18 |
| `test_file_playback.py` | 4 | 4 | the file transport | 14, 17, 19 |
| `test_devices.py` | 5 | 4 | the input device list | 20 |
| `test_listen_to_the_mix.py` | 15 | 10 | listening to the media mix | 16, 17 |
| `test_import_boundary.py` | 1 | 1 | the audio stack's imports | 22 |
| **total** | **84** | **63** | | |

### Gaps

No gap. Three outcomes had no test and get new ones: audio.10 (curve tags, severity 3), audio.11 (index order) and audio.21 (`publish`). Still only partly covered: audio.4, .6, .16 and .18. Five reader-proposed outcomes (panel band params, the analyzer's words, two mixer cases, meta-param keys) are filed under the nearest audio outcome and belong to other parts.

### Cuts, by reason

**duplicate** (6 cases, 6 functions). For example:

- `test_audio.py::test_loopback_detection`: is_loopback on three names; the loopback pick is proved through the engine device list and LOOPBACK_NAMES is not an outcome
- `test_audio_boundary.py::test_the_chain_runs_with_no_host_at_all`: lanes in [0, CEIL) over a tone, as the 16-band sweep test proves more strongly
- `test_audio_mix.py::test_the_engines_mix_rate_is_the_mixers`: asserts a constant equality that the mix-ring test also asserts through a.rate

**detail** (4 cases, 4 functions). For example:

- `test_analyzer.py::test_legacy_layout_bins_match_the_reference_rounding`: asserts private _wlo/_whi/_w arrays against band_bins; the reference parity is held by the bit-exact test and band_bins by test_audio's rounding test
- `test_analyzer_words.py::test_no_param_of_the_analyzer_is_called_band_alone`: pins a label choice of each band param, a cosmetic
- `test_analyzer_words.py::test_the_analyzer_node_counts_its_bands`: pins the exact summary string '0 bands · 0 patched' of an empty node

**history** (1 cases, 1 functions). For example:

- `test_audio_mix.py::test_the_mixer_without_a_listener_is_v2_unchanged`: checks the mixer plays with tap None, a plan-45 V2 regression guard already implied by every media mixer test

**insolvent** (1 cases, 1 functions). For example:

- `test_analyzer_words.py::test_the_registry_keeps_its_docstring`: asserts the Registry docstring text, which no outcome reads

## Modulators

169 cases (136 functions) in 2 units: **143 kept, 3 rewritten, 23 cut**. The rebuild is **89 tests in 11 files** under `tests/modulators/` (0 slow; 61 moved as-is, 25 merges, 3 rewrites, 0 new).

### Spec

The modulation sources the app makes itself: the LFO bank, the AHDSR envelope bank, the five-lane eight-step sequencer, and the one tap-tempo clock with its trigger epoch. They publish the `lfo:`, `env:` and `seq:` lanes, and their knobs are ordinary registry params.

The spec has 24 outcomes (4 severity 3, 19 severity 2, 1 severity 1). The severity-3 ones:

- **modulators.6** Voices keep stable 1-based ids that never compact; a gap publishes NaN.
- **modulators.8** Bank membership round-trips through the loadable patch and undo.
- **modulators.9** Every voice's knobs are registry params, declared with the voice and dropped with it.
- **modulators.22** Every sequencer step is a toggle param stored as a velocity; the pattern is persisted.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_tempo_clock.py` | 8 | 3 | the tap-tempo clock: taps, BPM, and a downbeat that never moves on a tempo change | 1, 2 |
| `test_trigger_and_reset.py` | 8 | 6 | the global trigger and per-LFO resets: landing on phase 0 at the right step | 2, 3, 4 |
| `test_lfo_wave.py` | 9 | 9 | what an LFO outputs: shapes, depth, rate, divisions, phase and sync switching | 4, 5 |
| `test_bank_membership.py` | 15 | 13 | bank membership: stable ids, gaps, caps, and round-trips through patch and undo | 6, 7, 8, 9, 11, 22 |
| `test_bank_stepping.py` | 7 | 5 | each voice stepping at its own node and publishing to the router the same frame | 10, 11, 21, 23 |
| `test_envelope_shape.py` | 12 | 10 | what an envelope outputs: stages, curve, hold, one-shot, velocity, amount and beats mode | 12, 15 |
| `test_envelope_notes.py` | 19 | 12 | envelope fires as timed events and the notes they open: stamps, gates, legato, owners, modes | 13, 14, 20 |
| `test_sequencer_grid.py` | 16 | 12 | the step grid read off the clock: timing, swing, length, mute, gates, stalls and nudges | 1, 17, 18 |
| `test_sequencer_transport.py` | 10 | 7 | run, restart, the global trigger, and the seq: lanes the router reads | 3, 19, 20, 21 |
| `test_knobs_as_params.py` | 12 | 11 | the modulators' knobs as registry params: declared, modulatable, persisted, and the pattern | 8, 9, 13, 16, 19, 22, 23 |
| `test_boundary.py` | 4 | 1 | the modulators stay leaves: what each module may import | 24 |
| **total** | **120** | **89** | | |

### Gaps

No gap: every one of the 24 outcomes has at least one rebuilt test, and no new test was needed.

### Cuts, by reason

**duplicate** (9 cases, 9 functions). For example:

- `test_envelope.py::test_negative_curve_is_fast_out_of_the_corner`: only orders shape() at one point for three curves, which the curve parametrization already proves with exact values
- `test_lfo_boundary.py::test_they_run_with_no_host_at_all`: range, labels and rests published through a stub router that the real-Router chain test already checks, and the import walk covers the boundary
- `test_plan31_review.py::test_a_gate_note_switched_to_one_shot_still_releases`: same claim as the next test, that a note keeps its fire-time mode, with the manual release path as the only difference

**history** (8 cases, 1 functions). For example:

- `test_plan31_wiring.py::test_anything_of_plan_31_saves_in_six`: pins the loadable schema string and a plan-31 name; the persistence outcome is held by the carries-the-pattern test and the schema belongs to the library

**detail** (5 cases, 5 functions). For example:

- `test_envelope_boundary.py::test_it_runs_with_no_host_at_all`: pins a fake clock that has only a bpm attribute and re-asserts rise and fall that the stage tests already prove; the import walk covers the boundary
- `test_person_words.py::test_the_banks_refusal_says_what_truly_frees_an_id`: asserts the refusal's sentence stays the same across a removal and a restart, wording that the spec says is not an outcome
- `test_sequencer.py::test_a_hot_reload_swap_keeps_k_last_and_fires_nothing_twice`: guards the dev hot-reloader swapping a class mid-run, which the spec lists as a development convenience

**dead** (1 cases, 1 functions). For example:

- `test_plan31_wiring.py::test_seq_demo_is_the_pattern_and_plays_once_play_is_pressed`: the function no longer exists in tests/test_plan31_wiring.py, so the unit file entry is stale

## World

87 cases (77 functions) in 1 unit: **79 kept, 0 rewritten, 8 cut**. The rebuild is **59 tests in 11 files** under `tests/world/` (4 slow; 47 moved as-is, 11 merges, 0 rewrites, 1 new).

### Spec

The one registry of things drawn in the scene (the shape and the two hands), each drawn as home composed with an offset, with bodies, joints and puppets moving the offsets at a fixed physics step; and the grip, the hand rig that hangs the shape on a spring from a hand.

The spec has 27 outcomes (2 severity 3, 23 severity 2, 2 severity 1). The severity-3 ones:

- **world.8** Physics advances in fixed steps, carries the remainder, is capped per frame, and never runs backwards.
- **world.16** A body gone non-finite is put home and still, said once, and the frame goes on.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_poses.py` | 6 | 5 | pose and quaternion maths: compose, invert, apply, the 3D/4D turns and the quaternion helpers | 1, 3, 4 |
| `test_drawing.py` | 8 | 7 (3 slow) | what the renderer draws: home from the camera, home composed with offset, and no offset is the old picture byte for byte | 1, 3, 5 |
| `test_objects_and_registries.py` | 6 | 5 | what the world holds: the default objects, the registries' rules, the hot-reload targets and the import boundary | 2, 6, 8, 17, 18, 20 |
| `test_fractal_crossing.py` | 0 | 1 | crossing into a fractal and back out without moving what is drawn | 19 |
| `test_hands.py` | 5 | 4 | the hands: palms seen by the tracker become hand objects with home, presence, velocity and spin | 7 |
| `test_physics_step.py` | 8 | 7 | the fixed physics step and a free body: frame-rate independence, coasting under drag, the spin ceiling and the non-finite guard | 4, 8, 9, 13, 16, 24 |
| `test_rigid_body.py` | 8 | 7 | the rigid body: angular momentum, precession, and inertia shaped by two hands with the skater | 14 |
| `test_holding.py` | 10 | 9 (1 slow) | holding the shape: the clutch captures without a jump, the weld, the springs below coupling 1, and letting go | 10, 11, 24 |
| `test_box.py` | 3 | 3 | the box: a shape's drawn centre stays whole on screen while its physics runs on | 12 |
| `test_home_and_reset.py` | 7 | 5 | going home: the homing spring, the grip off, a new look, and world.reset | 1, 15, 17, 22, 23 |
| `test_grip_params_and_lanes.py` | 8 | 6 | the grip on a deck: its params, how the host sets it on the world, its clutch addresses and the grip:* lanes | 21, 24, 25, 26, 27 |
| **total** | **69** | **59** | | |

### Gaps

No gap. world.19 (crossing into a fractal and back out) had no test at all and gets one new test.

### Cuts, by reason

**dead** (5 cases, 5 functions). For example:

- `test_grip.py::test_each_deck_has_its_own_grip_and_a_patch_without_one_loads_it_off`: this function is not in tests/test_grip.py now (the unit file is stale on it), so there is no body to protect an outcome; test_headless_make_app_has_the_grip and the params test cover the registration
- `test_world.py::test_log_and_exp_round_trip`: Pose.log and Pose.exp are called by nothing in the app (spec not_outcomes)
- `test_world.py::test_renormalize_makes_both_quaternions_unit_again`: Pose.renormalized has no caller in hyperspace/

**history** (1 cases, 1 functions). For example:

- `test_world.py::test_the_world_check_patches_load_whole_and_stand_still`: reruns hand checks 659-660 on fixture patches and asserts view/ghost params the loadable and graph parts own, not a world rule

**detail** (1 cases, 1 functions). For example:

- `test_world.py::test_fit_and_the_3d_lattices_take_no_offset`: pins that the fit field ignores the offset, a register-row limitation of the renderer's field path that no spec outcome requires

**duplicate** (1 cases, 1 functions). For example:

- `test_grip.py::test_a_hot_reload_reclasses_each_decks_grip`: asserts one tuple is in deck.targets(); the swap-target list and watched modules are what test_deck checks, and the world.targets reclass is in the world reload test

## Graph

1,368 cases (768 functions) in 7 units: **330 kept, 142 rewritten, 896 cut**. The rebuild is **180 tests in 38 files** under `tests/graph/` (14 slow; 46 moved as-is, 65 merges, 61 rewrites, 8 new).

### Spec

`graph.py`, the render graph: it reads a loadable patch's wired `graph` section, refuses what it cannot honour wire by wire in words, builds only the nodes the wires reach, and evaluates them once a frame in dependency order. The GRAPH page's editing roads are filed here too.

The spec has 32 outcomes (7 severity 3, 21 severity 2, 4 severity 1). The severity-3 ones:

- **graph.1** A wired section written by `GraphSpec.to_json` and read again is the same spec.
- **graph.2** A section this build cannot read is refused with `GraphError` and a reason in words.
- **graph.6** A wire that closes a loop is refused and points at a delay; a loop through a delay is legal.
- **graph.7** WYSIWYG: only nodes a drawn wire reaches are built; the empty frame is the outputs, black.
- **graph.8** A window's ports resolve in one place: its own wire, else the bus cable, else its ground.
- **graph.11** `Graph.order` puts every node after what it reads; `evaluate` runs each node once a frame.
- **graph.26** A failure costs only its own part; every other output still draws.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_save_and_load.py` | 16 | 7 (2 slow) | a wired section written by GraphSpec.to_json reads back as the same spec, every node kind included | 1, 2 |
| `test_unreadable_sections.py` | 7 | 2 | a section the build cannot read raises GraphError with a reason and fills nothing in | 2 |
| `test_refused_wires.py` | 19 | 8 | a wire the build cannot honour is dropped with a note naming it, and the rest of the section stands | 2, 3, 4, 5, 6, 28 |
| `test_wire_types.py` | 9 | 3 | typed wires: masks and fields promote into pictures, a picture is refused from mask, field and stack ports | 4, 19, 24 |
| `test_loops.py` | 11 | 5 | a loop wire is refused pointing at a delay; a loop through a delay is legal and reads last frame | 6, 17 |
| `test_what_is_built.py` | 12 | 4 | WYSIWYG: only nodes a drawn wire reaches are built; the empty frame is the outputs, black; generators run unfed | 7, 14, 18 |
| `test_windows_and_the_bus.py` | 7 | 4 | a window's ports resolve once: its wire, else the bus cable, else its ground; closed windows are dormant | 8, 9, 24, 25 |
| `test_rebuilds_and_mutes.py` | 8 | 3 | the graph is keyed on the window count and the Wiring alone; mutes are read each frame | 7, 9, 10, 13, 18, 22 |
| `test_order_and_evaluate.py` | 4 | 3 | Graph.order puts every node after what it reads; evaluate runs each node once a frame | 4, 11, 13, 15 |
| `test_switch.py` | 8 | 4 | a switch passes only the input its select picks, makes only that branch, and never rebuilds on a move | 7, 12 |
| `test_effects.py` | 10 | 8 | effects: off reads through, a shared effect is made once into a held texture, a missing file is dormant, instances and slots | 2, 3, 11, 13, 15, 25 |
| `test_knob_fields.py` | 5 | 6 (1 slow) | a field wired into a knob is taken with its depth; knobs that cannot take one say why | 1, 15, 16, 30 |
| `test_delay.py` | 21 | 8 | a delay is z^-1 at its own size: last frame's input, nothing after nothing, its rate, its reset | 6, 17, 18 |
| `test_resize.py` | 7 | 4 | a resize makes its picture once a frame at its own size, cropped and filtered | 18 |
| `test_mattes.py` | 11 | 4 | a matte makes a one-channel mask at the maker's size by alpha, luma or chroma, with key, soft, feather and invert | 19, 20 |
| `test_cuts.py` | 14 | 6 | a cut passes its picture where the mask passes, premultiplied clear elsewhere, and is its picture untouched with no mask | 18, 19, 24 |
| `test_segment.py` | 15 | 7 | a segment shows the newest matte landed; before, off, on error or without a worker fg is the input whole | 19, 20, 23 |
| `test_hand_mask.py` | 10 | 5 | a hand mask is the fingertip polygon through the chosen camera, passing nothing and saying why without two hands | 1, 4, 19, 21, 24 |
| `test_keys.py` | 7 | 4 | a keyed node's black is made clear once for every consumer; keys round-trip and are written only when present | 2, 12, 22 |
| `test_scenes_and_composites.py` | 13 | 9 | scenes draw solids then the see-through shape; composites lay over/under by blend; hands are laid at an output | 1, 2, 7, 8, 23, 24, 27 |
| `test_shown_ends.py` | 2 | 2 | each distinct picture has one Shown end: direct into a single plain window, else one frame texture all users show | 25 |
| `test_failures.py` | 0 | 1 | a failure costs only its own part: caught, recorded, and every other output still draws | 26 |
| `test_point_cloud.py` | 6 | 3 | a cloud node draws its device's latest points posed and copied as the shape, or nothing and says why | 26, 27 |
| `test_signature_and_words.py` | 3 | 3 | the signature fingerprints what each output shows; GRAPH and OUTPUT words are read off the wires | 29, 30 |
| `test_boundaries.py` | 1 | 2 | graph.py stays a render-stack module that writes no param; its channel list is media's | 31, 32 |
| `test_node_params.py` | 11 | 3 | each graph node's params come with its node and go with it, and land in the renderer's view state | 12, 17, 18, 19, 20, 21 |
| `test_frame_targets.py` | 3 | 2 | sized frame textures are made once, reused while used and released after, so a flick or a load allocates nothing per frame | 7, 12, 18 |
| `test_mask_thumbnails.py` | 5 | 2 | a GRAPH mask thumbnail is grey and the right way up, and moves no output pixel and feeds no worker twice | 19, 20 |
| `test_instances.py` | 7 | 4 | numbered instances: a second effect or hands node is its own params, clock and place, and a name that reads as an instance is refused | 1, 2, 3 |
| `test_editor_edits.py` | 10 | 5 (1 slow) | GRAPH page edits land through the patch's graph section as one undo step; refused edits say why and change nothing (panel.9) | 3, 6, 12, 13, 15, 22 |
| `test_editor_deletes.py` | 9 | 5 (2 slow) | what a GRAPH delete takes: a wire, a node with its entry and wires, an effect's slots; the window keeps its ground (panel.10) | 3, 7, 8, 15 |
| `test_editor_splice.py` | 22 | 8 (1 slow) | any picture node dropped on a picture cable is spliced in; several inlets ask; a source takes the cable over (panel.12) | 3, 4, 30 |
| `test_editor_picker_and_starters.py` | 10 | 4 | the picker adds nodes on no wire, numbered and switched on; starters land as one undo step (panel.13) | 1, 3, 6, 7 |
| `test_editor_routes.py` | 20 | 9 | ROUTING and GRAPH are one table: a cable into a mod pin lands the row Learn would make (panel.7, panel.8) | 3, 30 |
| `test_editor_canvas.py` | 10 | 7 (1 slow) | the canvas draws the whole graph and its head fits the page (panel.11, panel.16, panel.17) | 8, 30 |
| `test_editor_modulators.py` | 12 | 3 | GRAPH draws envelopes and the sequencer, and adds or removes LFOs and envelopes through their banks | 3, 30 |
| `test_editor_groups.py` | 25 | 9 (5 slow) | group, ungroup, rename, open, fold and drag edit the patch's groups as one undo step; membership stays right on every road (panel.15) | 1, 3, 7, 29, 30 |
| `test_editor_spawn.py` | 13 | 4 (1 slow) | a saved patch spawns onto the canvas as one undo step through the ordinary doors; save as patch writes that one file (panel.14) | 2, 3, 30 |
| **total** | **383** | **180** | | |

### Gaps

No gap. Eight new tests: graph.13, .14, .16, .22, .23, .26 (severity 3: until now only the cloud case of "a failure costs only its own part" was proven), .29 and .32. Thinnest after the rebuild: graph.9 and graph.25.

### Cuts, by reason

**dead** (632 cases, 162 functions). For example:

- `test_golden_frames.py::test_every_corpus_loadable_has_every_state_recorded_and_nothing_else`: the function is no longer in the file; the corpus and its recorded states were cut
- `test_graph_effects.py::test_the_value_port_type_exists_and_no_node_uses_it`: pins the unused VALUE port type, its docstring words and modgraph's imports; the spec lists VALUE as not an outcome
- `test_graph_faces.py::test_faces_unwired_draw_as_today`: no longer in test_graph_faces.py: removed with the corpus cut (#533), it drew the party-faces rig

**detail** (139 cases, 129 functions). For example:

- `test_backdrops_numbered.py::test_the_alpha_resolver_reads_the_view_field_or_the_backdrops_state`: calls the internal alpha_of helper with a stub view; no outcome of the app depends on its shape
- `test_black_is_clear.py::test_a_channel_straight_into_the_backdrop_is_keyed_too`: asserts media.alpha_of/keyed/keeps_alpha attributes; the pixel test of a keyed channel under a backdrop covers the outcome
- `test_blocks_patch.py::test_a_saved_blocks_look_draws_the_same_as_its_patch`: holds the Blocks shader file equal to a five-node patch built in a test helper; an effect-file equivalence, not an outcome of the graph

**history** (96 cases, 66 functions). For example:

- `test_cloud_migration.py::test_an_old_show_draws_its_cloud_as_the_same_look_written_in_13`: the function is no longer in the file (it is 100 lines now); it was the /12 to /13 migration draw
- `test_effect_slots.py::test_two_migrated_copies_build_the_frame_the_slots_build`: checks the retired copy node migrated to slots by slots_of_copies; the migration ladder belongs to the library part
- `test_graph.py::test_depth_aware_wiring_hands_each_composite_and_output_the_scenes_depth`: uses the legacy Wiring(blend='depth') field; depth ports are held on wired sections elsewhere

**duplicate** (24 cases, 23 functions). For example:

- `test_backdrops_numbered.py::test_every_backdrop_reads_a_keyed_channel_as_the_first_does`: asserts keyed/keeps_alpha/alpha_of attributes of built nodes; the same outcome is proved in pixels
- `test_graph_cut.py::test_a_cut_must_be_declared`: same undeclared-numbered-node rule and footprint as the matte case
- `test_graph_edit.py::test_an_unwired_instance_one_saves_with_its_entry_on_or_off`: loads the deleted party-trip preset to check an unwired effect keeps its entry across save, which the faint test proves with an inline section

**insolvent** (5 cases, 5 functions). For example:

- `test_graph_copy_paste.py::test_copy_then_paste_adds_a_slot_to_the_effect_and_selects_it`: stubs the chord, selection, add_render and select_node, so it only proves that the key handler calls its own stub
- `test_graph_edit.py::test_a_lifted_drag_draws_its_lit_cable_border_and_join`: monkeypatches onto_plan and asserts st['onto_lit'] is the plan the mock returned, so the lit-cable claim is the mock's own return
- `test_graph_groups.py::test_a_dragged_patch_lights_a_cable_it_can_splice_into_and_lands_on_release`: replaces cable_near and spawn with stubs, then asserts the stub was called with the arguments the test set

## Media

332 cases (318 functions) in 3 units: **282 kept, 12 rewritten, 38 cut**. The rebuild is **231 tests in 23 files** under `tests/media/` (35 slow, 5 live; 176 moved as-is, 40 merges, 12 rewrites, 3 new).

### Spec

Stills, video files, live feeds (NDI, Syphon, cameras) and the GRAPH canvas turned into frames on eight channels a-h, each a bin of sixteen source ids with a slot and a transport, uploaded as textures the renderer fits. It also owns the media folder, the video soundtrack and the mixer, and publishing over Syphon and NDI.

The spec has 45 outcomes (10 severity 3, 33 severity 2, 2 severity 1). The severity-3 ones:

- **media.1** Any id a slot names becomes a source without raising (unknown ids are a black source).
- **media.2** A file still downloading or gone is never opened.
- **media.3** The patch's `media` section round-trips the eight bins.
- **media.4** Moving a slot switches the channel's source on the next poll, never decoding on the frame thread.
- **media.5** `Channels.poll` never raises for a source's sake.
- **media.13** App exit is bounded.
- **media.19** A video's close joins its threads within one second.
- **media.24** The mixer's callback never blocks and never raises.
- **media.28** The media folder is scanned off the frame thread, with download-aware status.
- **media.38** A channel's frame becomes a texture only when something in the frame reads it.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_opening_sources.py` | 7 | 5 | Any id a slot names becomes a source, and a source that fails is black with a reason, never a raise | 1, 5 |
| `test_bins_in_the_patch.py` | 7 | 6 | The eight channels and their bins, saved in and loaded from the patch | 3, 44 |
| `test_slot_switching.py` | 5 | 5 (1 slow) | Moving a slot switches the channel, off the frame thread | 4, 8, 13 |
| `test_files_coming_and_going.py` | 4 | 3 | What a channel shows as files download, arrive, change and go, and what the MEDIA banner names as missing | 2, 6, 7 |
| `test_transport.py` | 16 | 11 | How the transport moves the playhead, and what it says about that motion | 8, 9, 10 |
| `test_decks_share_sources.py` | 3 | 5 | Two decks over one set of sources: each read once a frame, sound only from the deck on air | 11, 12 |
| `test_frames_and_workers.py` | 7 | 5 | What a frame is, how it crosses threads, and the workers that do the slow jobs | 14, 15, 16 |
| `test_closing_and_exit.py` | 18 | 15 (4 slow) | Closing sources, the mixer and the workers within the one exit deadline | 4, 13, 14, 19, 20, 21, 23 |
| `test_stills.py` | 5 | 5 (3 slow) | Stills decoded once on the pool | 4, 17 |
| `test_video.py` | 10 | 7 | Video decode to the wanted time, and the scrub proxy | 1, 18, 20 |
| `test_soundtrack.py` | 25 | 16 | A video soundtrack: read only when asked, decoded in the video time, held in a bounded window | 19, 20, 21, 24 |
| `test_play_audio_toggle.py` | 12 | 11 | The per-channel play-audio toggle and gain, and the voices they hand the mixer | 5, 21, 22, 23, 25 |
| `test_mixer_stream.py` | 7 | 4 | The one output stream: opened late, off the frame thread, kept, and reopened when it fails | 5, 23 |
| `test_mixer_callback.py` | 12 | 9 | The audio callback never blocks, never raises, sums and clips, and feeds the analyzer | 22, 23, 24, 26, 27 |
| `test_sound_follows_the_transport.py` | 27 | 23 | Each voice read by a head slaved to its transport: in order at rate 1, slewed, cut, held | 8, 9, 21, 25, 26 |
| `test_sound_without_clicks.py` | 12 | 10 | Levels glide: fades at voices, windows, loop seams and track ends | 21, 26 |
| `test_media_folder.py` | 26 | 17 | The shared and local media folders: scan, cloud placeholders, twins, adding and thumbnails | 2, 3, 6, 7, 28, 29, 30 |
| `test_live_feeds.py` | 19 | 18 (2 slow) | Live feeds (NDI, Syphon, cameras): shared holders, holding and losing, discovery, each kind | 6, 7, 31, 32, 33, 34, 35, 36 |
| `test_graph_canvas.py` | 11 | 11 | panel:graph, the GRAPH canvas as a GPU frame source | 6, 10, 31, 37 |
| `test_textures_and_fit.py` | 17 | 17 (15 slow) | Turning channel frames into textures only when read, and fitting them into the frame | 10, 11, 35, 38, 39, 40, 44 |
| `test_channels_in_the_graph.py` | 9 | 9 (6 slow) | A channel wired into the graph: wire ends, the faces pattern and effect aux inputs | 38, 44 |
| `test_publishing.py` | 19 | 17 (9 slow) | Publishing outputs over Syphon and NDI, and turning NDI on and off from the panel | 41, 42 |
| `test_hot_reload.py` | 3 | 2 | A hot reload of the media modules keeps what is running | 45 |
| **total** | **281** | **231** | | |

### Gaps

**media.43** (severity 1): importing `hyperspace.app` pulls in none of the heavy media libraries. No media test proves it; the spec points at `tests/test_app_boundary.py`, which is in the host part. Three new tests fill other outcomes.

### Cuts, by reason

**detail** (23 cases, 23 functions). For example:

- `test_media_audio.py::test_a_right_sized_buffer_is_handed_over_without_a_copy`: unit-tests the private video._Buffer growth and handover, not an audible or visible outcome.
- `test_media_channels.py::test_assign_still_refuses_a_non_id`: only checks assign raises ValueError on a malformed id, an API choice; bad ids in a patch are covered by the bins round trip test.
- `test_media_core.py::test_error_text_is_bounded`: pins the 160-char truncation of error text, diagnostic wording the spec excludes.

**duplicate** (8 cases, 8 functions). For example:

- `test_media_channels.py::test_rapid_switching_with_slow_closes_stays_fast_and_balances`: same rapid switching plus slow close already proved by the 500-flip balance test and the slow-close frame-thread test.
- `test_media_loadable.py::test_build_registry_takes_a_media_state`: only shows reg.media is the given state and a rate param writes it, which test_channel_params_registered already asserts
- `test_media_mixer.py::test_the_callback_reads_into_its_own_buffers`: asserts the mixer's private buffer identities; the allocate-nothing-once-warm outcome is proven in the varispeed test

**history** (5 cases, 4 functions). For example:

- `test_media_loadable.py::test_bmp_alpha_is_an_alias_of_media_alpha`: the retired view.bmp_alpha alias; the spec marks the view.bmp_* params as retired (test no longer in the current file)
- `test_media_loadable.py::test_bmp_file_dropped_with_note`: checks the retired view.bmp_file drop note, which the spec lists as not an outcome
- `test_media_loadable.py::test_loadable_without_media_keeps_every_value_in_six`: checks a /6 save against a fixture base minus retired view.bmp_*, lookback and dream ids; the test is gone from the current file and its subject is a schema step past

**dead** (1 cases, 1 functions). For example:

- `test_live_lock.py::test_the_wait_for_the_lock_is_not_timed`: tests the live-device lock in tests/live_lock.py and conftest, a harness that exists only under tests/; no app outcome.

**insolvent** (1 cases, 1 functions). For example:

- `test_media_panel.py::test_the_app_builds_the_source_on_the_canvas_tap`: the main assertions are substrings of app.py's own source text, which pass with the code unrun

## Undo

165 cases (157 functions) in 2 units: **130 kept, 3 rewritten, 32 cut**. The rebuild is **105 tests in 14 files** under `tests/undo/` (8 slow; 80 moved as-is, 17 merges, 3 rewrites, 5 new).

### Spec

The safety net under every edit: once a frame it watches the bases of the params a person sets and the loaded patch's table, turns each gesture or replacing action into one step, and on Cmd/Ctrl+Z puts back only what differs. One stack per deck and one for the meta controller.

The spec has 29 outcomes (8 severity 3, 19 severity 2, 2 severity 1). The severity-3 ones:

- **undo.1** One gesture is one step, whatever wrote it.
- **undo.3** A performer makes no step.
- **undo.4** A restore puts back only what differs, through the registry's and table's own doors.
- **undo.6** A replacing action (load, home, Learn, Unbind, delete, Replace) pushes its named step before it changes anything.
- **undo.8** Redo puts back exactly what undo took; an action that changes nothing costs neither a step nor the redo.
- **undo.17** One stack per deck and one for the meta controller; Cmd+Z acts on the panel's deck's stack.
- **undo.18** A load into the deck the panel is not on opens its step on that deck's stack.
- **undo.23** The safety net never breaks a load or a frame.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_gestures.py` | 9 | 9 (1 slow) | what one step is: a gesture of any writer opens, stays open and closes after the settle time; the stack's bound | 1, 2, 4, 8, 9, 10 |
| `test_what_is_watched.py` | 9 | 10 (5 slow) | what makes no step: performers, round-off, an idle app, unwatched and unpersisted params, and changes seen without a write mark | 3, 6, 11, 19, 24, 25 |
| `test_restore.py` | 7 | 7 | what a restore puts back: only what differs, rows with their runtime state, macros, modifiers and banks, its own follow-ups absorbed, the dive kept | 1, 3, 4, 5, 6, 11, 13, 15, 16 |
| `test_actions_and_loads.py` | 7 | 7 (1 slow) | replacing actions and loads: a named step pushed before the change, nested pushes, what undoing a load puts back | 4, 6, 7, 9 |
| `test_redo.py` | 4 | 3 | redo, and what costs neither a step nor the redo | 8, 17 |
| `test_bands.py` | 3 | 3 | the band layout: reshapes are no step, band values go back only onto their layout, a band preset load undoes whole | 6, 12 |
| `test_held_controls.py` | 16 | 13 | held controls (the base chase, a turn row's clutch): one step per hold, the ledger undone with its base, what ends a hold, the chase on its own deck | 7, 13, 14, 17, 18, 19 |
| `test_stacks.py` | 12 | 11 | one stack per deck and one for the meta controller: what each watches, Cmd+Z on the panel's deck, loads on the other deck, the meta controller's rows and players | 1, 6, 11, 17, 18, 19, 22 |
| `test_where_you_are.py` | 8 | 2 | which stack Cmd+Z reaches, chosen by the section or param under the mouse | 17 |
| `test_latch.py` | 18 | 16 | the latch: focus coming to a stack shuts it, the first landing push opens it, what is and is not a focus event | 1, 6, 8, 19, 21, 22, 27 |
| `test_latch_by_hand.py` | 14 | 7 | the person's own change: typing and keys in a field, a controller ridden while a field is live, every typing writer | 6, 19 |
| `test_on_air.py` | 14 | 10 (1 slow) | the room: on-air changes and loads on the other deck latch the panel's stack in place, and the words promise Cmd+Z only where it is true | 18, 19, 20, 21 |
| `test_status.py` | 2 | 2 | what the footer shows after an undo or redo | 17, 26 |
| `test_safety_net.py` | 3 | 5 | the safety net never breaks a frame or a load; a leaf module that survives a hot reload | 1, 23, 28, 29 |
| **total** | **126** | **105** | | |

### Gaps

No gap. New tests: undo.23 (severity 3, every module-level entry point printing and going on; only a raising `where()` and tick were covered), undo.16 (undo under a running dive), undo.22 (the players half), undo.24 and undo.28. Thin: nothing proves undo.26's "a label that cannot be formatted never fails the step".

### Cuts, by reason

**duplicate** (18 cases, 18 functions). For example:

- `test_base_chase.py::test_the_step_closes_on_the_undo_the_press_opened_it_on`: pins the private _kept and base_chase(steps=) wiring; the deck-2 test below shows the same outcome through the real param setter
- `test_on_off_air.py::test_the_chase_on_the_deck_off_air_works_and_stays_there`: asserts only that deck 2 chases and deck 1 does not, no undo content; shown better by the deck-2 chase test
- `test_undo.py::test_slew_max_stays_under_the_undo_settle_time`: a module-level alias of the test above, the same function and footprint

**history** (7 cases, 6 functions). For example:

- `test_undo_stacks.py::test_a_corpus_walk_a_decks_stack_holds_no_meta_param`: no longer in tests/test_undo_stacks.py (removed in the corpus cut, #533); it walked the corpus loading patches on each deck.
- `test_undo_stacks.py::test_a_decks_undo_never_relands_the_meta_controllers_strip`: no longer in tests/test_undo_stacks.py (removed in the corpus cut, #533); it checked a deck undo leaves the band name alone.
- `test_undo_stacks.py::test_a_load_is_a_step_on_its_decks_stack_and_recovers_a_mistake`: no longer in tests/test_undo_stacks.py (removed in the corpus cut, #533); it checked a load undone on its own deck.

**detail** (6 cases, 6 functions). For example:

- `test_undo_hand.py::test_a_cursor_left_in_a_text_field_is_no_hand`: asserts only the private undo._hand flag stays false; the outcome is shown by the controller-in-a-field test via focus
- `test_undo_latch.py::test_a_refusal_is_one_line_and_each_press_says_it_once`: asserts said_at stays unchanged, bookkeeping for the footer that the spec lists as not an outcome
- `test_undo_stacks.py::test_the_meta_table_has_no_decks_table_face`: asserts MetaTable lacks certain attributes, a retired-name absence check and not an outcome

**dead** (1 cases, 1 functions). For example:

- `test_undo_latch.py::test_a_finished_test_leaves_no_hand_and_no_load_behind`: tests the conftest leave_no_undo teardown helper, which lives only under tests/

## Render

2,620 cases (981 functions) in 9 units: **1,909 kept, 34 rewritten, 677 cut**. The rebuild is **491 tests in 27 files** under `tests/render/` (247 slow; 375 moved as-is, 85 merges, 27 rewrites, 4 new).

### Spec

The render stack: the live objects the registry writes turned into pictures through the passes the graph's nodes call (shapes and fractals, face patterns, effect files, delays, masks, the segment and dream workers, the ghost hands, and each output's compose, dim, mix and present).

The spec has 44 outcomes (9 severity 3, 31 severity 2, 4 severity 1). The severity-3 ones:

- **render.1** Every fixture patch, in every output state, draws its recorded golden frame byte for byte.
- **render.2** A failure costs only its own part.
- **render.3** The render target is bound again on every exit of `draw_outputs`, a raise included.
- **render.4** A shader edit that fails to compile keeps the last good program drawing and says why.
- **render.5** `geometry.SHAPES` is append-only.
- **render.22** An effect is one GLSL file: its params, clocks and ports come from the file.
- **render.31** A segment worker never blocks the frame.
- **render.32** The dream never blocks the frame.
- **render.37** Each output gets its picture: fit, capped, presented in its own window.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_golden_frames.py` | 2 | 2 (2 slow) | the saved looks draw their golden frames, and nothing that is off moves a byte | 1 |
| `test_a_failure_costs_only_its_part.py` | 18 | 10 (8 slow) | a raising pass costs only its own part and the window is bound again on every exit | 2, 3, 4, 38 |
| `test_shader_edits.py` | 13 | 10 (8 slow) | a shader edit that fails keeps the last good program drawing and says why | 4, 22, 23, 44 |
| `test_shapes.py` | 32 | 27 (9 slow) | the shape catalogue: append-only indices, honest 3D or 4D, and what shapeframe hands the scene pass | 5, 6, 7, 8, 12, 13, 14 |
| `test_camera_and_pose.py` | 15 | 11 (5 slow) | the one camera, the depth cue, the 3D switch and the saved pose | 7, 8, 9, 14 |
| `test_fractal_dive.py` | 27 | 20 (3 slow) | diving a fractal: re-roots, the endless dive and the wheel, with no jump | 10, 11, 12 |
| `test_fractal_cells.py` | 9 | 6 (4 slow) | where the GPU and the cull put a fractal's cells | 11, 17 |
| `test_fractal_saved_dive.py` | 41 | 31 (7 slow) | a dive saved, loaded, undone and crossed in and out; the fractal controls as the look's own | 12 |
| `test_scene_pass.py` | 10 | 8 (8 slow) | the scene pass: solid then see-through, depth, the cut-through blend and each scene its own camera | 14, 15, 16, 17 |
| `test_field_of_copies.py` | 33 | 25 (12 slow) | the field of copies: layouts, fit, cull and the integrated field rate | 17, 18 |
| `test_face_patterns.py` | 31 | 26 (17 slow) | the faces' picture and the eight pattern inputs, modes and clock | 15, 18, 19, 20, 23, 24 |
| `test_effect_files.py` | 28 | 16 (1 slow) | an effect is one GLSL file: parsing, params, ports, hot reload | 22, 25, 27 |
| `test_effect_pass.py` | 35 | 23 (22 slow) | an effect's pass: off is bit-identical, on runs over its input, and what the shipped effects draw | 1, 15, 23 |
| `test_effect_clocks_and_tapers.py` | 25 | 19 (5 slow) | effects' clocks advance once a frame and never jump; the speed and amount tapers | 22, 24, 25 |
| `test_field_wires.py` | 22 | 19 (16 slow) | fields wired into a pass or a knob | 26 |
| `test_mandelbrot.py` | 37 | 30 (7 slow) | the Mandelbrot hook: its oracle, its drives, its GL objects | 2, 23, 24, 27 |
| `test_delays.py` | 17 | 14 (14 slow) | delays and their stacks | 2, 24, 28, 29, 30, 38 |
| `test_masks.py` | 15 | 11 (11 slow) | the mask passes: matte, key, feather, cut | 1, 23, 29, 30 |
| `test_segment_and_dream_workers.py` | 29 | 25 (18 slow) | the segment and dream workers never block the frame | 2, 23, 31, 32, 44 |
| `test_old_file_migration.py` | 42 | 39 (2 slow) | old look-backs and dreams open as the same look in public parts | 33 |
| `test_ghost_hands.py` | 38 | 31 (18 slow) | the ghost hands: in the shape's camera, every style, the guide | 7, 14, 34, 35 |
| `test_hand_meshes.py` | 10 | 9 (1 slow) | rigged hand models read from .glb and skinned to the joints | 36 |
| `test_outputs.py` | 26 | 20 (16 slow) | each output's picture and its last steps: fit, cap, hands, mix, flips, dim | 15, 23, 35, 37, 38 |
| `test_output_switches.py` | 21 | 14 | the output switches and window cover as rig settings | 38, 39 |
| `test_graph_pictures.py` | 43 | 39 (29 slow) | GRAPH's thumbnails, canvas tap and the effect picker's previews cost the frame only what the page asks | 1, 2, 4, 26, 30, 40, 41, 42 |
| `test_decks.py` | 1 | 2 (2 slow) | a second renderer shares the first's context and clock | 29, 43 |
| `test_boundary.py` | 5 | 4 (2 slow) | the render stack reads parameters and imports no writer | 44 |
| **total** | **625** | **491** | | |

### Gaps

**render.21** (severity 1, FACES swatches drawn only while asked): left as a gap here; its one kept test is placed in the panel part. New tests fill render.1 (severity 3: no render test drew the goldens; the new one is slow), render.16, render.41 and render.43. Many reader-proposed outcomes (numbered backdrops, the shape menu, dream layer order, the migrations, the field rate, the endless dive and others) are filed under the nearest render outcome.

### Cuts, by reason

**detail** (320 cases, 233 functions). For example:

- `test_blocks_patch.py::test_every_blocks_look_is_the_patch_up_to_rounding`: pins that the Blocks file equals a test-built primitive patch within rounding (6 s); a convenience-equals-patch rule, with saved looks held by the goldens and the sibling trip/wave patch tests the same shape
- `test_camera.py::test_the_scene_target_carries_a_depth_attachment`: checks SceneTarget's depth texture and resolve fbo wiring, which the spec calls internal to the scene pass
- `test_catalog.py::test_a_scene_layer_dots_only_its_shapes_corners`: pins the private _build_scene/_scene_style p_alpha array layout

**duplicate** (168 cases, 57 functions). For example:

- `test_camera.py::test_project_is_still_the_oracle`: asserts project equals project_h on one shape; the same equality is checked for every shape in the core test
- `test_catalog.py::test_a_compound_shares_its_corners`: vertex counts and unit radius of the compounds are held by the counts and well-formed tests
- `test_curve_and_ramp.py::test_the_smooth_ramp_is_plan_87s_and_the_default`: the smooth ramp against smoothstep is the widest-ramp case of the oracle test

**dead** (157 cases, 44 functions). For example:

- `test_cover_into_a_cut.py::test_the_migrated_acid_scene_is_drawn`: no such function exists in test_cover_into_a_cut.py any more (the file ends at line 83); the unit entry is stale
- `test_dream_migration.py::test_an_old_dream_file_loads_whole_through_the_library`: loads corpus/loadable/party-wake.json, deleted from the tree by the corpus cut
- `test_effect_slots.py::test_two_slots_of_one_effect_draw_what_two_copies_drew`: drew with the golden rig (legacy6), which the corpus cut removed; the test is gone from the tree

**history** (28 cases, 18 functions). For example:

- `test_dream_effect.py::test_the_lookback_pages_slot_keeps_its_index_and_shows_fx`: checks the retired LOOKBACK page's slot in PAGE_KEYS, a UI step of a plan, covered by the pane section tests
- `test_fx.py::test_an_effect_file_with_an_order_line_still_parses`: the @order line that only an old patch's absent order meant; parse already covers it in test_parse_reads_the_header_and_params
- `test_fx_prismatic.py::test_palette_is_still_the_last_order_of_the_three_added_here`: guards a plan-era ordering rule (palette is highest @order) between four named files, not an app outcome

**insolvent** (4 cases, 4 functions). For example:

- `test_camera.py::test_a_shape_through_the_eye_draws_without_error`: asserts np.isfinite on a uint8-derived int array, which cannot fail; only the GL error check can
- `test_field_lib.py::test_the_edges_are_minus_one_and_one`: asserts a Python arithmetic identity with no app code
- `test_fx.py::test_the_browser_draws_every_strip`: body only loops frames of the FX page asserting nothing but that listed is non-empty; it fails only on an exception (and it is already deleted from test_fx.py)

## Host

477 cases (383 functions) in 4 units: **290 kept, 22 rewritten, 165 cut**. The rebuild is **199 tests in 14 files** under `tests/host/` (13 slow; 119 moved as-is, 61 merges, 16 rewrites, 3 new).

### Spec

The one process around everything else: `app.main` builds the windows, the hidden root render context, both decks and the meta controller, the devices, media, dream worker and library, then runs `app.frame`, the one place the frame order exists, with every step guarded. Around the loop it owns window placement, keys, quitting and restarting, hot reload, the watchdog and the crossfade between decks.

The spec has 50 outcomes (17 severity 3, 29 severity 2, 4 severity 1). The severity-3 ones:

- **host.3** Each guarded block of the frame catches its own exception.
- **host.5** Q quits and Esc never does; Cmd+R restarts; Cmd+[ / Cmd+] step the pane's history.
- **host.7** Every way out leaves by one door and runs one teardown.
- **host.8** Ctrl-C asks the loop to quit; a second one exits at once.
- **host.9** Cmd+R saves, closes, and execs the same interpreter with the same arguments.
- **host.10** The Mac stays out of screensaver and display sleep for the run.
- **host.15** A broken save never kills the app (hot reload).
- **host.20** The watchdog never stops the show.
- **host.21** Each window opens where `config.toml` or `windows.json` says.
- **host.27** `displays.json` is merged row by row, so both Macs converge.
- **host.28** With the library folder missing at launch the show still starts.
- **host.31** The picture depends on no display: a hidden root window holds the render context.
- **host.32** A window swaps only a whole picture it was just given.
- **host.34** At the crossfader's on-air end the deck on air draws alone, the same bytes as one deck.
- **host.37** On air follows the crossfader's side without flapping at the middle.
- **host.39** A bank verb loads into the deck off air, refused mid-fade.
- **host.47** The library the app opens is `[library] path`'s, never the home as a stand-in.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_frame_order.py` | 19 | 18 | the one frame: its documented order, the crossfader first, the guards that keep it going, the off-air deck's pass and the bands handed to the renderer | 1, 2, 3, 4, 5, 14, 24, 38, 44, 45 |
| `test_keys_and_mouse.py` | 11 | 8 | the keys (Q, Esc, Cmd+R, Cmd+[ ], depth ride) and the mouse on output 1's window | 5, 6, 9, 41 |
| `test_leaving.py` | 16 | 14 (2 slow) | every way out: the one teardown and its order, Ctrl-C, Cmd+R's exec and keep-awake | 7, 8, 9, 10, 11, 46 |
| `test_boundary.py` | 7 | 6 (1 slow) | what importing and launching the app opens: the gated adapters, the cold modules' imports and the config's device readings | 11, 12, 42 |
| `test_hot_reload.py` | 19 | 14 (1 slow) | hot reload: the watched list, what a save re-classes, a broken save, and the target list | 13, 14, 15, 16 |
| `test_watchdog.py` | 12 | 11 (1 slow) | the stall log, render errors and stalls, and the watchdog never stopping the show | 3, 18, 19, 20 |
| `test_placement.py` | 38 | 24 | where each window opens, how screens are named, windows.json, and GRAPH's first zoom | 7, 9, 21, 22, 23, 25, 29 |
| `test_display_rows.py` | 43 | 25 | the display rows: what each display shows, the shared displays.json, the library away, the seed from config.toml and which library opens | 21, 22, 24, 26, 27, 28, 29, 30, 47 |
| `test_windows_and_presenting.py` | 31 | 19 | opening the outputs, the hidden root, what a window presents, and pacing the loop | 19, 22, 24, 26, 31, 32, 33 |
| `test_on_air.py` | 19 | 12 | on air and the crossfader: the side, a crossing, timed fades and hand moves, the meta controls, and refusals between ends | 2, 37, 38, 39, 41 |
| `test_fade_picture.py` | 22 | 15 (3 slow) | what the outputs draw through a fade: the off-air deck's draw and mix, the panel's backdrop and the warm draw | 34, 35, 41 |
| `test_decks.py` | 30 | 20 (1 slow) | the two decks: Deck.build, the deck beside, every holder's pointer, copy on air to off air, the dream lend and media between decks | 1, 2, 5, 16, 36, 40, 41, 42, 43, 46 |
| `test_graph_tap.py` | 14 | 12 (4 slow) | panel:graph: the canvas replay and the grab | 49, 50 |
| `test_headless.py` | 0 | 1 | the headless rig the tools resave patches through | 48 |
| **total** | **281** | **199** | | |

### Gaps

**host.17** (severity 1, hot classes add nothing to the object layout): no test proves it and none was designed. New tests fill host.43, .44 and .48. Thin: host.20, .30 and .39 rest on one test each, and no test actually execs a Cmd+R restart (host.9 rests on the key test and the teardown tests).

### Cuts, by reason

**detail** (75 cases, 64 functions). For example:

- `test_app_boundary.py::test_a_later_output_is_the_configs_and_never_overlay`: pins _later_output's field mapping and overlay refusal on a Slot, an internal choice with no spec outcome
- `test_deck.py::test_the_build_keeps_mains_order`: string-indexes Deck.build's source lines; a correct reorder or refactor that keeps outcomes breaks it
- `test_deck_crossfade.py::test_system_names_the_deck_off_air_and_says_when_the_backdrop_draws_it`: checks the SYSTEM page's exact wording strings, which the spec excludes

**dead** (70 cases, 18 functions). For example:

- `test_deck_fade.py::test_a_deck_beside_leaves_the_library_the_strip_and_undo_with_the_first`: this function is no longer in tests/test_deck_fade.py (removed by the corpus cut)
- `test_root_frame.py::test_a_render_on_two_displays_with_different_flips`: this function no longer exists in test_root_frame.py (the file has one test, the crossfade-on-another-shape test, not in this unit); the unit entry is stale
- `test_app_boundary.py::test_the_app_starts_with_knob_smoothing_at_80_ms_and_a_show_keeps_its_own`: launches a rig and checks desk.slew is 80 ms, clean, kept when saved and reset on new (absent from the current file, judged from 93d7c47) *(cut by the challenger)*

**duplicate** (13 cases, 13 functions). For example:

- `test_app_relative.py::test_orbit_under_a_performer_moves_the_base_by_its_delta`: only drives Param.nudge under modulate/apply, which is params code, not an app function
- `test_deck.py::test_main_builds_its_deck_once_and_the_frame_order_is_unchanged`: repeats ORDER as a literal list and adds AST and source-text checks of main
- `test_deck_fade.py::test_half_white_over_black_reads_half_within_one_step`: the linear-mix test reads the pass at 0.25 and 1.0 on the same renderer path

**history** (4 cases, 4 functions). For example:

- `test_deck.py::test_a_deck_built_the_old_way_and_the_new_way_reach_the_same_state`: compares Deck.build to a copy of the pre-D1 boot at 749be48, a plan's refactor proof (absent from the current file)
- `test_deck_crossfade.py::test_main_moves_nothing_and_calls_no_verb`: checks main's source has no meta verbs, plan D5c's neutral wiring before D5d wired them, plus source strings
- `test_displays.py::test_no_old_words`: greps displays.py and ui_displays.py for retired words

**insolvent** (3 cases, 3 functions). For example:

- `test_app_boundary.py::test_the_config_defaults_shut_overlay`: asserts the DEFAULTS constant is False and that _overlay_allowed of that same dict is False
- `test_deck.py::test_mains_hooks_name_a_missing_dependency`: asserts two message strings exist in app.main's source text and runs nothing
- `test_deck_crossfade.py::test_main_puts_the_meta_wires_on_both_renderers`: asserts three source substrings of app.main and runs nothing

## Contracts

505 cases (238 functions) in 2 units: **241 kept, 104 rewritten, 160 cut**. The rebuild is **91 tests in 13 files** under `tests/contracts/` (10 slow, 1 live; 44 moved as-is, 35 merges, 6 rewrites, 6 new).

### Spec

The repository's own machinery: the merge gate (`tests.yml`, `sweeps.yml`, the shared setup action, `ci_shard`), the type ratchet, `wait_green`, the harness's isolation and hang guards (conftest, `live_lock`, `gl_probe`), the source-level walls and word checks, the doc tails' union merge, and the audit tool itself.

The spec has 26 outcomes (8 severity 3, 12 severity 2, 6 severity 1). The severity-3 ones:

- **contracts.1** Every test runs against its own temporary home.
- **contracts.3** A hung test fails alone and names itself.
- **contracts.5** A test that opens a real GLFW window probes `glfw.init()` in a child first and skips with the reason.
- **contracts.9** The merge gate runs on every PR and push to main.
- **contracts.10** `ci_shard` puts every test file in exactly one shard, deterministically.
- **contracts.12** The fast tier and lint run on a Linux sync without the hands and dream groups.
- **contracts.16** `wait_green` exits 0 only for a green run on the given PR head.
- **contracts.17** `wait_green` can only read.

### Rebuilt layout

"Before" counts the kept and rewritten functions that fold into each new file; "after" counts its tests.

| file | before | after | what it proves | outcomes |
|---|---:|---:|---|---|
| `test_isolation.py` | 0 | 4 (1 slow) | what keeps a test off the owner's machine: its own home, no real MIDI or joysticks, a hang that fails alone, one GL context per test | 1, 2, 3, 6 |
| `test_gl_probe.py` | 7 | 5 (1 slow) | the GLFW probe a window test runs before opening a window | 5 |
| `test_live_lock.py` | 15 | 9 (4 slow) | the per-account lock live tests take turns through | 4 |
| `test_tiers_and_shards.py` | 10 | 9 | which tier a test is in, and how the fast tier is split over CI's shards | 7, 8, 10, 11, 25 |
| `test_merge_gate.py` | 2 | 3 | what tests.yml and the shared setup make the merge gate check | 9, 12 |
| `test_type_ratchet.py` | 35 | 14 (1 slow) | the type ratchet: what counts as a new complaint, what can't be judged, and how the baseline moves | 9, 13, 14, 15 |
| `test_walls.py` | 11 | 4 | the import walls of ARCHITECTURE, checked over the source | 20 |
| `test_doc_tails.py` | 14 | 9 | the union-merged doc tails, the checks on what a union can hide, and sort_register | 18, 19 |
| `test_person_words.py` | 5 | 4 | the retired words kept out of what a person reads | 21 |
| `test_wait_green.py` | 33 | 11 | wait_green's exit codes and its read-only reach | 16, 17, 25 |
| `test_tools.py` | 17 | 10 | the repository's tools: arguments, the library-writing tools' care, the leapc build | 24, 25 |
| `test_kept_for_other_parts.py` | 9 | 8 (4 slow) | whole-app checks whose outcomes belong to the host and media specs (hot reload, quit signals, the keyed ramp), filed under the nearest contracts outcome until those parts claim them | 3, 7, 20 |
| `test_audit_tool.py` | 0 | 1 | suite_audit's own checks on the audit files | 22 |
| **total** | **158** | **91** | | |

### Gaps

Two gaps, both severity 1: **contracts.23** (`suite_audit areas` files each test under exactly one part, and `--keep` keeps parts already read) has no test; **contracts.26** (the parity net stays frozen) has none, because the three `test_golden.py` checks were cut as history: they only compare recorded files with themselves. New tests fill contracts.1, .3, .12 (all severity 3), .22, .2 and .6. Partly covered: contracts.11 and .20.

### Cuts, by reason

**dead** (66 cases, 11 functions). For example:

- `test_camera.py::test_the_pan_range_keeps_a_routed_pan_as_far_as_it_was`: the function no longer exists in tests/test_camera.py (removed with the corpus cut)
- `test_desk_templates.py::test_the_template_code_is_gone`: only checks retired names are absent via hasattr
- `test_faces_map.py::test_every_mode_has_a_line_and_a_ranked_list_of_other_modes`: the file tests/test_faces_map.py no longer exists

**detail** (56 cases, 48 functions). For example:

- `test_black_is_clear.py::test_every_key_pass_shares_one_ramp`: asserts the key ramp constant appears in two shader strings and a tuple of names, an internal layout choice
- `test_blocks_patch.py::test_the_saved_looks_are_found`: asserts only that a glob helper returns at least five files, a sanity guard for its sibling tests
- `test_camera.py::test_there_are_three_golden_views`: counts a helper list of golden view sizes, protects no outcome

**history** (25 cases, 8 functions). For example:

- `test_golden.py::test_audio_manifest`: checks the recorded audio manifest is well formed (plan-00 exit check); it never runs the chain
- `test_mask_thumbnails.py::test_no_shipped_patch_saves_a_layout_with_a_mask_node`: a row 777 measure scanning test fixtures for a layout with a matte or segment node
- `test_on_off_air.py::test_the_leftover_words_are_gone`: asserts retired words are absent from two docstrings

**duplicate** (11 cases, 11 functions). For example:

- `test_cloud_test_patch.py::test_the_readme_copies_into_the_library_the_config_names`: asserts one file landed after a first copy, which the never-overwritten test also does before its stronger checks
- `test_hot_reload_app.py::test_the_decks_views_hold_their_fields_on_a_cold_base`: asserts which base class DeckLibrary inherits and that it has no __slots__, a structure the real re-class test already proves works
- `test_layer_boundary.py::test_no_module_is_on_two_sides`: sides being disjoint is implied by every_module_is_on_the_wall using one _home lookup per module

**insolvent** (2 cases, 2 functions). For example:

- `test_person_words.py::test_rig_is_a_word_again`: matches the 'session' regex against a string that has no 'session' in it; it can only pass and checks nothing of the app
- `test_person_words.py::test_what_preset_left_is_still_there`: PRESET_LEFT is empty so `not want - _presets()` subtracts from an empty counter and cannot fail

## What the challengers changed

Two challengers re-read every verdict: the cut lens re-read 2,091 proposed cuts and the keep lens 4,364 proposed keeps and rewrites. They overturned **64 cuts** (restored to keep) and **47 keeps** (cut). An overturn had to name a concrete break: a change to the app that every other kept test would let through. Upheld verdicts mostly carry a one-line stock reason ("body protects the named outcome" alone appears 726 times), so the files record the reasoning behind overturns, not behind upholds.

| part | cuts re-read | restored | keeps re-read | cut |
|---|---:|---:|---:|---:|
| Library | 238 | 4 | 386 | 6 |
| Panel | 417 | 8 | 572 | 8 |
| Registry | 22 | 3 | 112 | 1 |
| Routing | 121 | 6 | 291 | 1 |
| Learn | 20 | 0 | 70 | 1 |
| Devices | 238 | 9 | 814 | 4 |
| Audio | 14 | 2 | 82 | 0 |
| Modulators | 17 | 1 | 119 | 0 |
| World | 8 | 0 | 69 | 0 |
| Graph | 389 | 7 | 379 | 3 |
| Media | 39 | 4 | 279 | 2 |
| Undo | 31 | 1 | 126 | 1 |
| Render | 363 | 11 | 618 | 4 |
| Host | 96 | 5 | 287 | 11 |
| Contracts | 78 | 3 | 160 | 5 |
| **total** | **2091** | **64** | **4364** | **47** |

### Library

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

### Panel

**Cuts restored (8).** Each with the break the challenger named:

- `test_backdrops_numbered.py::test_a_backdrops_alpha_is_on_its_node` (had been cut as detail). Break: _backdrop_owner is edited (or OWNERS refactored) so backdrop.2.alpha resolves to 'backdrop' instead of 'backdrop.2'; selecting the second backdrop on GRAPH then shows no alpha knob and the first backdrop's pane carries the second's alpha, so the numbered backdrop cannot be adjusted from its own node. No kept test checks ownership of a numbered backdrop's param.
- `test_node_desk.py::test_a_chase_held_into_a_visit_keeps_its_ledger_too` (had been cut as duplicate). Break: base_chase(False) released while node mode holds the param (or enter during a held chase) drops or mis-commits the chase offset, so the param jumps on leave. Kept tests commit before entering and never release in-visit, so none catches it; this one fails on the eff_norm == shown assertion after leave.
- `test_node_desk.py::test_a_disabled_invariant_row_gives_its_knob_to_the_fill` (had been cut as duplicate). Break: above_layers/the fill starts counting a disabled invariant row as holding its knob: K1 is left empty and the first param is pushed down or into fit.over. The awkward-table test still passes because every remaining row dispatches correctly and every param is filled/kept/over; this test's rows()[0] is K1 -> params[0] assertion fails.
- `test_plan39_graph.py::test_a_promoted_mask_into_a_switch_left_of_it_runs_back_by_design` (had been cut as detail). Break: a refactor of graphview.returns narrows the `taken` test to c.type == IMAGE (dropping MASK, the plan 39 T5 line); a matte wired into a switch left of it is no longer a sling but a cable drawn straight back through the nodes, and Turbo Tidy counts it as a backwards cable across areas; nothing kept fails
- `test_ui_desk.py::test_the_cached_map_follows_a_row_on_send_b_switched_off` (had been cut as duplicate). Break: Bindings.enable stops bumping rows_serial (or _key drops it): disabling a row from ROUTING leaves the on-screen desk lit with that row's param, and SEND B never goes back to Fine, so the owner reads a stale map and learns onto the wrong control; the edit test still passes because bind and remove change the row count
- `test_ui_kinect.py::test_the_pane_tells_the_device_it_is_looked_at` (had been cut as detail). Break: ui_kinect.body drops the dev.watch() call (or guards it wrongly) in a refactor; the pane still draws, all other kept Kinect tests pass, but on a real sensor the telemetry (nearest, median, share) and radar stay empty while the pane is open
- `test_ui_pad.py::test_the_pad_takes_the_top_of_the_desks_column` (had been cut as duplicate). Break: A change to ui_pad.room (e.g. dropping the panel_x clamp or widening the pad) makes the on-screen pad draw over the CONTROLS panel and hide its controls; no kept test checks the pad window's right edge against the panel.
- `test_ui_players.py::test_the_app_hands_the_panel_its_meta_controller` (had been cut as insolvent). Break: a refactor of app.py drops or renames the `panel.meta = meta` line. The live app then has no players board, the O key does nothing and GRAPH's head reads panel.meta.point_panel on None. Every rig test still passes because each one sets panel.meta itself.

**Keeps cut (8).**

- `test_mask_thumbnails.py::test_a_fg_cable_tints_from_the_foreground_only_while_lit` (now detail). tint_wants/cable_tints pin a cable-colouring helper; panel.19 names no tint, and the thumbnail-wanted rule is proved by the other mask tests
- `test_node_desk.py::test_a_first_desks_row_spelling_its_own_role_takes_its_freedom` (now duplicate). the awkward-table case 'qualified mapping' builds the same cc@role row on K1 and its checks (the row still dispatches and is not under, every param filled/kept/over exactly once, filled controls reach only their param) fail if the role spelling were not read as taking the freedom
- `test_node_desk.py::test_an_invariant_row_spelling_its_own_role_keeps_its_control` (now duplicate). the awkward-table case 'qualified invariant' puts a cc@role invariant row on K3 and fails the same way if the fill takes its control (the row would stop dispatching)
- `test_ui_desk.py::test_a_second_desks_row_on_the_same_note_leaves_fine_alone` (now detail). asserts only that a launch-qualified row on the SEND B note leaves is_fine true, a rule of the MIDI adapter's role filter; panel.31 (diagram from the live table) is already proved by the sibling SEND B tests and the diagram-follows-an-edit test
- `test_ui_pane.py::test_a_selection_by_code_leaves_the_view_and_its_chip_is_its_name` (now duplicate). Same behaviour as test_selecting_a_node_by_code_does_not_move_the_view (select by code while a section is up leaves the view); the extra chip-name check is icon/wording detail.
- `test_ui_players.py::test_a_token_shows_each_controller_as_itself_and_whether_it_is_there` (now detail). held() state and glyph words are what the board draws per controller; panel.33 is about moves, and no spec outcome depends on on/lost/off/gone naming or the glyph key
- `test_ui_seq.py::test_columns_past_length_are_inert` (now duplicate). toggle_step is called only from the cell, which already skips a disabled past-length cell; the real-mouse test clicks a past-length column and asserts nothing toggles. The rest (lit past-length cell shows no playhead) is drawing detail
- `test_wire_take_over.py::test_a_cut_outlets_pin_opens_though_its_member_feeds_another_port` (now duplicate). open_ports with warp feeding both ports reads closed, then reads the outlet's pin open once acid holds the taken port while warp feeds only the other; test_a_member_feeding_another_port_leaves_its_other_pin_open asserts the same open_ports reads (warp on output.1, acid on output.all gives out.2 open; warp on both gives none) through the real press

### Registry

**Cuts restored (3).** Each with the break the challenger named:

- `test_base_chase.py::test_a_negative_offset_is_the_same_rule` (had been cut as duplicate). Break: Edit _came_home so the trim<0 branch never lets the trim rise (e.g. return trim unconditionally). After a chase release on a negative push, the source going home then moves the look by the full amount, which the look-stands guarantee forbids. The kept positive tests and the swing test (jump <= source movement) still pass.
- `test_writes.py::test_a_fingerprint_thrown_away_takes_no_mark_with_it` (had been cut as detail). Break: Someone moves the _seen/_reading update from _saw() into _fingerprint() (a natural tidy). Then _flush, restore or any caller that takes a fingerprint and drops it consumes a pending write mark; the next tick sees no new mark, skips the fingerprint, and the edit is missing from undo.
- `test_writes.py::test_rows_that_do_not_mark_are_read_every_frame` (had been cut as detail). Break: A refactor of Undo._saw/_still drops the _marking(type(row)) check and trusts the write serial for every row. A table whose rows are a plain class (not watched Observed) is then edited in place, the serial does not move, the idle fast path skips the fingerprint, and the edit never becomes an undo step.

**Keeps cut (1).**

- `test_writes.py::test_the_oracle_hears_an_unmarked_write` (now detail). it tests the suite's own undo_oracle fixture (a conftest harness hook), not an app outcome; it asserts only that the oracle prints a line for a write the app is forbidden to make, and no undo step or user-visible behaviour follows. The oracle's value is in the other tests it guards.

### Routing

**Cuts restored (6).** Each with the break the challenger named:

- `test_desk_findings.py::test_a_device_knob_on_a_track_channel_tells_too` (had been cut as detail). Break: fell_back's `if kind == 'cc': return number in DEVICE_KNOBS and channel != 0` is dropped or narrowed, for example to channel 0 only. A power-cycled desk then turns a device knob on a track channel and is never put back. Its knobs keep sending Mode-0 channels and its rows go dead. The put-back and QUANT tests still pass.
- `test_desk_findings.py::test_the_re_entry_is_rate_limited` (had been cut as detail). Break: midi.MidiIO._reenter loses its `now - last < REENTER_S` guard (a refactor of the _reentered bookkeeping). A desk still in Generic mode then re-sends the mode SysEx and every LED on each stray message, which floods the device during a burst of presses. Only this test sees it (three note-offs, two intros).
- `test_joycon_v0.py::test_an_edge_on_any_table_saves_and_no_other_pad_gets_it_from_the_layout` (had been cut as detail). Break: The Edge model's layout drops its (MENU, preset.save_new, hold) row, or the layout stops being consulted when the table has no MENU row. An owner whose rebound table lacks pad:MENU can no longer hold-save from the Edge. The kept hold-to-save test still sees fired == [1] from the table row.
- `test_joycon_v0.py::test_sl_and_sr_step_the_shape_in_both_modes` (had been cut as detail). Break: JOYCON.layout / joycon-r layout loses or retargets the SL/SR rows (a models.py edit), or Router.pad stops giving the layout precedence under the totem. SL/SR then do nothing, or fire the factory row they were meant to replace. No kept test presses them against the real model.
- `test_pad_learn.py::test_the_10_14_layout_goes_straight_to_the_newest` (had been cut as duplicate). Break: A data edit to PAD_LAYOUTS (drop or mistype the hat:W/hat:E view.speed step -4/4 rows, or the pad:E/pad:W preset.list.next/prev rows) leaves a still-bindings/3 file from the 10-14 layout with its d-pad speed steps and B/X list walk after load. The older-file test and THE_LAST_LAYOUT tests use none of these keys, so nothing kept fails.
- `test_players.py::test_controller_of_finds_a_row_s_device` (had been cut as duplicate). Break: The hands device stops publishing its 'hand' scheme (or controller_of's scheme lookup is refactored and misses it). Learning hand:right.grab on deck 2 no longer moves the hands pointer there, so the hands keep driving deck 1 while the new row sits dead on deck 2. test_mapping_a_controller_on_the_other_deck_moves_it_there and test_the_same_axis_learned_again use pad and axis rows only, so they pass.

**Keeps cut (1).**

- `test_players.py::test_a_controller_given_while_it_was_gone_goes_back_as_it_came` (now duplicate). the final undo in the gone-then-there test (hands UNPLUGGED at give time, undone while still unplugged, lands on player 1) and the second undo in the there-then-gone test already prove a give made while the controller was gone goes back as it came

### Learn

**Keeps cut (1).**

- `test_paired_axes.py::test_a_plain_learn_pad_is_one_press_one_row` (now duplicate). one press on a pad-armed learn completing with learning None and no pair is already asserted by every case in test_a_button_learns_a_meta_row_by_the_params_kind; the no-pair assertion is trivially true when the pad want never makes pairs

### Devices

**Cuts restored (9).** Each with the break the challenger named:

- `test_desk_trust.py::test_the_system_page_helper_reads_the_log` (had been cut as detail). Break: ui.desk_log_lines is edited to read the wrong attribute or return []; the SYSTEM page's desk log goes blank while every DeskLog test stays green.
- `test_desk_trust.py::test_the_two_handed_save_works_ten_times_in_a_row` (had been cut as duplicate). Break: A change makes bank-pad taps under a latched SHIFT load or do nothing instead of saving (or a save flips the layer); the two-handed save silently fails on the global layer and no kept test notices.
- `test_hotplug.py::test_the_stall_watch_with_windows_coming_and_going` (had been cut as duplicate). Break: RenderWatch is changed so an empty outputs list (every display unplugged mid-show) reads as not presentable, or a closed window's dark record survives its return. Unplugging every display raises a false render stall banner, or the returning output is warned at once. test_one_dark_output and test_no_output_presenting both list two live outputs, so they pass.
- `test_hotplug.py::test_twins_both_out_and_back_in_turn_keep_their_jobs_by_the_macs_id` (had been cut as duplicate). Break: A refactor of placement.labels/Hotplug drops each uid's remembered number once its display is gone. With both twins unplugged and the right one plugged back first, it takes TV #1 and the job of output 1 lands on the wrong monitor. The either-twin test still passes, because the left returns to the lowest free number anyway.
- `test_kinect.py::test_a_stream_that_starts_silent_is_started_again` (had been cut as detail). Break: A change to Sensor.read stops restarting a video stream that never sent a frame (or drops the start call, or swallows a failed start). Depth keeps flowing so the sensor looks alive, but the colour or infrared picture never arrives and no Fault is raised; no kept test notices.
- `test_pads_nintendo.py::test_rumble_and_the_player_lights_encode_as_the_notes_say` (had been cut as detail). Break: Changing _amp_code or rumble_bytes so a nonzero amplitude encodes to zero or a wrong band, or breaking output_reports' rumble prefix, leaves the Joy-Con never rumbling. Kept tests compare writes to rumble_bytes itself, so they stay green.
- `test_pads_sony.py::test_output_reports_carry_the_effects` (had been cut as detail). Break: A change to output_report that drops the F0_HAPTICS/F2_RUMBLE_V2 flags, swaps C_RUMBLE_LOW/HIGH, or mis-places the trigger blocks leaves the pad ignoring rumble or resisting the wrong trigger. Kept tests pin only the RGB offset, rumble 0 and T_OFF on close, and the BT frame/CRC, so none would fail.
- `test_pads_sony.py::test_trigger_effects_are_the_official_forms` (had been cut as detail). Break: Changing trigger_block (zone mask, strength packing, pulse mode byte or frequency) makes adaptive-trigger resistance wrong or dead. No kept test checks a resist or pulse block beyond the mode byte 0x21.
- `test_poi.py::test_a_hard_swing_over_3_g_is_a_reading_not_a_still_pad` (had been cut as detail). Break: Someone narrows the over-VALID_G branch in poi.step (poi.py:510) so a reading above 3 g is treated as a stalled/still pad and zeroes the hand velocity: a hard throw of the Joy-Con stops the shape dead mid-swing. No kept test drives accel over 3 g and checks the wrist moves.

**Keeps cut (4).**

- `test_hands_dance.py::test_the_routing_page_offers_the_new_sources_by_name` (now detail). the routing page's source labels ('hand R curl ind') and describe text are display strings owned by the routing part; devices.29 only needs the lanes published, which the scheme and lane tests hold
- `test_hands_grab.py::test_the_routing_page_offers_the_grab_as_a_gate` (now duplicate). it pins ui_routing label strings ('L grab') and the 'while R grab' description; the grab being published as a gate lane is already proved by the adapter publish test
- `test_hands_leap.py::test_a_failed_open_is_said_once_and_retried` (now duplicate). the said-once-on-stderr and retry-on-schedule behaviour of bridge.OutPort is proved end to end by the lost-DAW-port test (backend refusing, count of 'no backend' on stderr == 1, retried each RECONNECT_S, reopened); 'HandsIO opens no port' is also asserted by test_hands_io_builds_the_real_source_by_default_and_closes_it
- `test_idle_lights.py::test_the_probes_crossfader_twitch_is_not_a_touch` (now duplicate). feeds the same recorded FLX4 twitch bytes with the same timing straight into is_touch; the desk test pushes them through a real MidiIO (which calls is_touch) and also proves a pad press still ends the animation, so any is_touch regression fails there too

### Audio

**Cuts restored (2).** Each with the break the challenger named:

- `test_core.py::test_dynamics_spread_matches_reference` (had been cut as duplicate). Break: A shared constant or window change in bands.py or analysis.py moves both chains equally, so the bit-exact test passes. The reference sd per band at dyn=1 and dyn=0 on brickwalled drifts by more than 0.08 and this test fails.
- `test_core.py::test_golden_coarse_agreement` (had been cut as duplicate). Break: An edit to a shared bands constant (say COUPLE or FAST_A) or to the Analyser front end moves Analyzer and LegacyChain together. test_legacy_layout_is_bit_exact still passes, and the show no longer matches the reference. The gate-prover trace comparison (settled band means within 0.30, gated bands exactly 0) is what fails.

### Modulators

**Cuts restored (1).** Each with the break the challenger named:

- `test_modbank.py::test_the_lfo_knobs_are_the_modgraphs` (had been cut as detail). Break: an agent adds a knob to lfo.py (LFOs.KNOBS, declared as a modulatable persistent param) without adding it to modgraph.LFO_KNOBS; the registry tests pass, but the knob has no port on the LFO's node, so a route or LFO owning it does not take effect the same frame

### Graph

**Cuts restored (7).** Each with the break the challenger named:

- `test_black_is_clear.py::test_a_keyed_picture_through_a_switch_keeps_its_alpha` (had been cut as detail). Break: A change makes _keeps/laid_over stop walking through switches. A keyed channel picked by a switch into Fade over another picture loses its alpha, and its black paints opaque over the under. The through-effect pixel test has no switch, and the pick test picks the unkeyed input. Rewrite this to draw pixels rather than assert keeps_alpha.
- `test_black_is_clear.py::test_screen_is_appended_to_the_blends` (had been cut as detail). Break: A refactor drops "screen" from graph.BLENDS or the composite reader. A saved patch with a screen composite is then refused or reopens as over. The lay pixel test still passes because it bypasses read_graph.
- `test_graph_fixes_h2.py::test_its_write_asks_for_the_stack_though_its_reader_is_not_drawn` (had been cut as detail). Break: DelayWrite.run drops the read_as_stack/delay_stack ask (or _Build._stacks stops marking the delay) so a Trail/Read reader behind an unpicked switch or off output leaves the stack unrecorded; when the reader is drawn again the trail starts empty instead of holding the frames it should have kept. No kept test draws a stack reader undrawn.
- `test_graph_masks.py::test_declare_mattes_comes_and_goes` (had been cut as detail). Break: declare_mattes is changed to rebuild state on every call or to leave a removed matte's params and matte_state behind: re-landing the same graph resets a matte's key and soft to defaults, and a deleted matte's knobs linger and are saved
- `test_graph_masks.py::test_masks_is_a_leaf` (had been cut as duplicate). Break: an agent adds `from .masks import MaskPasses` to graph.py for convenience; every kept test still passes, but graph.py is now bound to the GL pass module instead of reaching it through frame.r.mask_passes(), so the renderer's cached and reloaded passes are bypassed
- `test_graph_masks.py::test_the_registry_writes_the_view_states_mattes` (had been cut as detail). Break: build_registry stops sharing view.mattes (e.g. builds its own dict): the desk and panel matte knobs set values that the renderer never reads, so a matte's key, soft and feather do nothing on the picture while every other test stays green
- `test_person_words.py::test_a_clouds_wire_is_no_bus_cable` (had been cut as detail). Break: is_fixture_wire is widened (or is_bus loosened) to take a cloud -> scene.geometry wire: render_unwire then routes deleting that cable on the GRAPH page into _cut_bus, which records a bus cut and leaves the wire in the section, so the cable cannot be removed. No kept test unwires a cloud wire or asserts these predicates.

**Keeps cut (3).**

- `test_graph_handmask.py::test_the_graph_builds_the_hand_mask_on_its_hands_node` (now duplicate). asserts only internal Graph.order index and node.inputs identity; the outcome (a cut keyed by the hand mask passes the scene inside the polygon, ground outside) is proved end to end through build_graph by test_the_hand_mask_cuts_a_picture, and ordering is graph.11's own tests
- `test_graph_masks.py::test_a_picture_into_a_mask_port_names_the_matte` (now duplicate). identical wire (channel.a into cut.mask) and identical note, plus the through-a-matte case, is asserted by the cut test
- `test_graph_resize.py::test_nearest_keeps_hard_pixels` (now duplicate). filter distinction (nearest hard pixels, linear blends) is proven by the rewritten linear_mipmaps test: nearest gives only 0/1 on 512 stripes at 32x reduction (plain bilinear would give 0.5), linear gives 0.5; a nearest-as-linear or linear-as-nearest break fails it

### Media

**Cuts restored (4).** Each with the break the challenger named:

- `test_media_folder.py::test_conflict_copies_are_listed` (had been cut as duplicate). Break: A scan-time name filter (a regex, or a skip of conflict copies) drops files named like 'a (1).png'. The browser then hides ready files, and no kept test lists such a name: copy_to_shared makes 'pic (1).png' but never scans for it.
- `test_media_live.py::test_the_live_kinds_are_registry_kinds_that_feed_nothing` (had been cut as detail). Break: someone drops "ndi"/"syphon"/"camera" from devices.kinds() (or a config read change rejects them); a [[devices]] kind = "ndi" entry is then an unknown kind, no scan ever runs, and the owner's NDI/Syphon/camera feeds never appear, while the loopback and fake-kind tests still pass
- `test_media_mixer.py::test_the_closer_gets_what_the_mixer_left_of_the_budget` (had been cut as duplicate). Break: Channels.close passes the full budget to drain instead of what the mixer left (budget minus elapsed); a slow stream abort plus a hung source close then takes about twice CLOSE_BUDGET_S and Quit overruns its bound, with every kept close test still green
- `test_media_varispeed.py::test_a_block_of_another_size_is_warmed_once` (had been cut as detail). Break: Someone removes or mis-guards the `if len(self._mix) != frames: self._warm(frames)` re-warm in Mixer._callback (or _warm stops sizing a buffer from frames). A CoreAudio device that hands PortAudio a block other than 240 frames then makes every _voice raise on a shape mismatch: errors climbs each block and the video sound is silent for the whole show. No kept test calls the callback at another size, so nothing else fails.

**Keeps cut (2).**

- `test_media_core.py::test_a_fetching_file_opens_as_black_fetching` (now duplicate). it calls the real adapters.open_source with a fetching resolver and asserts a black fetching source; the channel test does the same through adapters.open_source and also proves nothing opens and it opens once ready.
- `test_media_folder.py::test_dataless_flag_is_fetching` (now duplicate). same SF_DATALESS stat patch on a file, asserting status fetching; the covered_by test does that and also checks no path and the move to ready.

### Undo

**Cuts restored (1).** Each with the break the challenger named:

- `test_undo_stacks.py::test_the_meta_sections_are_named_and_exist` (had been cut as detail). Break: An edit drops 'output' (or 'audio') from ui.META_SECTIONS, or adds 'graph'/'view'. Cmd+Z in the Output section then acts on the deck's stack instead of the meta stack (or the reverse), so it undoes a deck edit from the meta controller's screen. Kept tests pass because they only use analyzer/hands/loadable.

**Keeps cut (1).**

- `test_undo_stacks.py::test_the_panel_says_when_the_person_is_working_it` (now duplicate). presses the real mouse and checks undo._hand is set for the press and release frame then clear; test_undo_hand's mouse test does the same on a live slider and also covers the held frames

### Render

**Cuts restored (11).** Each with the break the challenger named:

- `test_fractal_dive.py::test_a_crossing_out_goes_by_the_centred_pose` (had been cut as detail). Break: app._space passes the raw (uncentred) pan to fractal.wants_inside after an orbit. A shape that still overflows the box leaves the space and pops back to a bounded object, so the picture jumps; no kept test orbits at the top.
- `test_fractal_dive.py::test_the_cpu_and_the_gpu_paths_draw_deep_in_a_dive` (had been cut as duplicate). Break: A change to Walk/instances (path-cumulative transform, cull, float32 cast of the rows) that yields NaN/inf or zero cells once the path is hundreds of levels deep. The dive state stays finite and every kept test passes, but the picture goes empty or noisy deep in an endless dive.
- `test_ghost.py::test_a_hand_the_setup_has_no_axis_for_is_still_in_frame` (had been cut as duplicate). Break: box_of is edited to take only the calibrated axes it finds and drop the default for a side the setup has no axis for; with a right-only setup the box x becomes (10,150), the left hand is outside it and fades out, while the kept test (left x calibrated, z wholly absent) still passes
- `test_handmesh.py::test_the_rest_pose_skins_to_itself` (had been cut as duplicate). Break: bone_matrices builds each bone's frame with a different up vector (or the palm matrix gains a scale) so joint positions still land within 1e-6 but the skinned mesh is twisted or resized even for a hand equal to the model's own rest pose; only the rest-pose identity check fails
- `test_mandel.py::test_a_reload_of_the_module_drops_the_old_objects` (had been cut as detail). Break: A change removes or breaks the class check in chain.tick. After mandel.py is edited live, the old Gl instance and its GL objects stay in use, so the edit never takes effect or old objects meet new code and raise every frame. The fx on_reload test still passes.
- `test_mandel.py::test_the_reference_is_kept_until_a_term_changes_or_it_leaves_the_view` (had been cut as detail). Break: A refactor drops a term from terms_key, or stale() stops comparing it. A c, z0 or power change deep in (perturbation tier) then keeps the old reference orbit, and the picture turns to blocky noise. No kept test sees it.
- `test_mandel.py::test_without_the_rebase_a_reference_that_escapes_early_glitches` (had been cut as detail). Break: A refactor of perturbed_counts (and the shader's matching rebase) drops or never triggers the rebase. A deep view centred on a point that escapes early then shows glitched blocks, and every other kept test still passes.
- `test_overlay.py::test_monitor_chosen_beforehand_is_the_target` (had been cut as duplicate). Break: apply() starts moving or resizing the plain window to the chosen monitor (or overlay ignores a monitor set before it was turned on); the projector window jumps screens as soon as a screen is picked in the panel, and no kept overlay test sets a monitor while the window is plain
- `test_palette.py::test_one_hue_and_a_wide_slice` (had been cut as duplicate). Break: a refactor of the hue fold in palette.glsl that takes the shortest arc or collapses from==to (e.g. 0..270 mapped as 0..-90) leaves pixels on the far side of the arc or a degenerate slice; red, yellow and wrap tests all stay under 180 degrees and still pass
- `test_render.py::test_only_a_shapes_corners_are_dotted` (had been cut as detail). Break: render.py stops honouring geom()['corners'] (dots every V row, e.g. in a refactor of the point-vertex build): the snub icosidodecadodecahedron and other shapes with face-only points show 60 stray dots on their faces, and no kept test or golden fixture notices.
- `test_thumbnails.py::test_a_thumbnails_size_is_its_long_side_at_the_pictures_aspect` (had been cut as detail). Break: thumb_size is refactored to return the source size (or a square, or an uncapped scale): every thumbnail is then a full-resolution copy, or squashed, at 25 Hz per wanted node, so GRAPH open costs the projector frame its rate. All kept tests use pictures below 192 px and compare against thumb_size itself, so none fails.

**Keeps cut (4).**

- `test_catalog.py::test_the_star_pokes_through_the_tesseract` (now detail). asserts one scene's look (star tips past the inner cube, glome outside) from layer scales; render.13 is layers-at-their-spins, which test_a_scene_is_its_layers_in_order and test_a_scene_turns_each_layer_at_its_own_angles already prove; the composition is the owner's eye
- `test_dream_migration.py::test_neutral_grades_bring_no_part` (now duplicate). the default dream has neutral grades and that test already asserts the exact node set (no hueturn/palette/curve)
- `test_field.py::test_the_flat_fit_takes_whole_rows` (now detail). pins exact fit_dims choices (4x2 for 7, 'visual equation') and row centring, a layout tuning no spec outcome states; every copy whole on screen is held by the fit test
- `test_fx_palette.py::test_every_palette_param_takes_a_route` (now duplicate). Re-proves what test_a_lane_rides_an_effect_param proves: an fx param declared by fx.declare is modulatable and a route moves the state while the base stays. Iterating palette's params only repeats the same declare path, and the Router feed belongs to routing; the order/target skip is a retired-id leftover.

### Host

**Cuts restored (5).** Each with the break the challenger named:

- `test_app_boundary.py::test_main_hands_the_router_its_envelopes_and_sequencer` (had been cut as detail). Break: A refactor of Deck.build drops or misplaces router.use_bank(envs, clock) / router.use_sequencer(seq, envs). Every envelope stays at rest and the step sequencer never fires, with the frame order unchanged and the stub frame tests green. No kept test builds a rig through Deck.build and steps an envelope or the sequencer (test_plan31_wiring and test_modbank wire their own Router by hand; the only kept check through boot is the LFO one in test_undo). The cut should be a rewrite that builds a Deck and shows an envelope or the sequencer stepping in router.modulate, not a source-text check.
- `test_deck_fade.py::test_the_media_side_polls_the_decks_off_air_on_one_read` (had been cut as duplicate). Break: MediaIO.poll stops calling state.sources.begin_frame() (or calls it after the polls). Every deck then re-polls each feed on every read, or never sees a new frame, so a camera or Syphon feed is read twice a frame. The crossfade test stubs begin_frame as a no-op and the kept channel test calls src.begin_frame() itself, so no kept test notices.
- `test_placement.py::test_an_ordinal_goes_before_a_screen_really_called_that` (had been cut as duplicate). Break: match is edited to return -1 (or the first of the family) when the ordinal exceeds the family instead of falling through to the exact-name step. Every kept test still passes (out-of-range 'MStar #3' still gives -1), but a config monitor naming a lone screen whose real name ends in ' #2' is no longer found and the window opens at the last position.
- `test_replay.py::test_a_begin_that_fails_is_aborted_too` (had been cut as duplicate). Break: grab is refactored so tap.begin sits outside the try that aborts, leaving only the draw inside it. A texture that cannot be made raises in begin, the outer except sets tap.error, but abort never runs. The control window's framebuffer stays bound to the tap and the next frames draw into it. The torn-draw test still passes.
- `test_replay.py::test_a_canvas_resize_leaves_a_held_frame_whole` (had been cut as duplicate). Break: the tap's resize is refactored to refit every slot to the new canvas size, or to reuse a leased slot, so a held frame's texture is released or resized in place. The held-at-rate-0 test never resizes and passes, but a channel frozen on panel:graph goes blank or the wrong size when the pane is dragged.

**Keeps cut (11).**

- 11 keeps whose bodies are not in main: the corpus cut (1c89dd0, #533) removed them, and the reader had judged them from 93d7c47. Now dead: `test_the_app_starts_with_knob_smoothing_at_80_ms_and_a_show_keeps_its_own`, `test_a_deck_beside_changes_nothing_on_air_and_lands_what_one_deck_lands`, `test_a_copy_is_one_step_on_the_off_air_stack_and_its_undo_puts_the_look_back`, `test_a_copy_of_unsaved_edits_is_dirty_and_a_clean_look_clean`, `test_a_real_save_on_the_deck_off_air_keeps_its_spec`, `test_a_warm_draw_compiles_now_and_leaves_the_picture_as_it_was`, `test_copy_then_every_patch_param_of_both_decks_equal_each_frame`, `test_copy_then_xfade_1_is_deck_1_at_0`, `test_no_meta_param_jumps_at_the_middle`, `test_the_mix_either_side_of_the_middle_is_one_picture`, `test_the_preview_road_draws_at_the_preview_size_and_reuses_a_fades_frame`.

### Contracts

**Cuts restored (3).** Each with the break the challenger named:

- `test_live_lock.py::test_each_holder_is_counted_on_its_own` (had been cut as detail). Break: wait_for is simplified to one elapsed counter instead of per-holder. A run that waited behind a holder naming no run, or a queue of other runs' holders, then meets a new holder and skips its live tests at once instead of waiting WAIT_S for that holder. Every kept lock test uses a single fixed holder, so all still pass.
- `test_quit_signal.py::test_the_handlers_are_installed_before_the_windows_and_again_before_the_loop` (had been cut as detail). Break: A refactor moves the first _install_quit_signals() below glfw.init (or drops the re-install before the loop). Ctrl-C during the seconds of startup, or after a driver installed its own SIGINT handler, is a KeyboardInterrupt traceback again and the teardown (windows.json, close_all) is skipped. The end-to-end test signals only once the loop is running on Xvfb, and the host-4 handler tests call the function directly, so both stay green.
- `test_type_ratchet.py::test_the_settings_the_baseline_was_made_under_are_there` (had been cut as detail). Break: An edit sets typeCheckingMode to off (or adds a pyrightconfig.json or reportXxx=false) in pyproject. Pyright reports fewer or no complaints, test_no_new_complaint_in_the_app passes with only a 'gone' warning, and the type gate stops catching new type errors while CI stays green.

**Keeps cut (5).**

- `test_doc_numbers.py::test_a_check_cell_that_disagrees_is_caught` (now detail). It exercises check_cell_wrong on five strings, a detector for the same cell convention that contracts.18 does not name; no listed merge damage depends on it.
- `test_doc_numbers.py::test_a_rows_check_cell_agrees_with_its_section` (now detail). Check-cell vs Judge-it agreement is not among the contracts.18 conditions (duplicate numbers, empty heading, two verdicts, row/section pairing, cell count, check outside group); it polices a cell convention only from row 673 on.
- `test_gl_probe.py::test_a_probe_that_times_out_names_the_alert_and_the_guide` (now duplicate). A stubbed timeout asserting STUCK and its wording (cap, ENGINEERING section number); the real-child test already proves a hung child ends at the cap with the STUCK reason, and wording is not the outcome.
- `test_wait_green.py::test_a_child_process_exits_with_the_code` (now duplicate). runs the real script as a child and asserts exit 3 for a moved head; the bare-python test does the same under -I -S (stricter) with the same stub and same exit, so the sys.exit(main()) wiring is proven there; the extra one-gh-call check is also pinned by test_another_head_at_the_start_is_3_and_never_reads_ci
- `test_wait_green.py::test_a_last_sleep_stops_at_the_deadline` (now detail). pins the exact sleep list [10,10,5] at a patched 25 s deadline; overshooting the 10 minute appear wait by one 5 s poll is no spec outcome (poll cadence is a not_outcome) and the slow-gh test already tolerates that slack

## Not audited in this pass

The library was not re-audited in this pass. Its verdicts, spec, rebuild and challenges come from the earlier pass and are reported here unchanged: 787 cases (624 functions) in 3 units. The other 14 parts were all audited in this pass, so no part of the suite is left without verdicts: the tally judged 10,046 of 10,046 cases and reports 0 units missing.

Nothing in `tests/` has been changed, and the new suite has not been built.
