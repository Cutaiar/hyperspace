# Library: the rebuilt test suite

The library part currently has **624 test functions (787 cases) in 56 files**, laid out
the way plans added them (`test_plan31_wiring.py`, `test_format_lane.py`, `test_one_mirror.py`...).
The audit kept **366** and marked **18** for a rewrite. It cut **240** functions (255 cases).

The rebuild has **165 tests in 20 files under `tests/library/`**, one file per topic of the spec.
Every kept test lands in exactly one new test. 3 of the new tests are written fresh (`new`),
for outcomes no kept test proved. 10 are marked `slow`; the other 155 are on the fast merge gate.

| | before | after |
|---|---|---|
| files | 56 | 20 |
| test functions | 624 | 165 |
| cases | 787 | ~532 kept cases, folded into the 165 |
| slow-tier tests | (mixed in) | 10 |

## Layout

```
tests/library/
  test_config.py               8   config.toml defaults, bad values, library path, [[devices]]      (27, 28)
  test_save_and_load.py       10   a saved patch comes back as the same look, newest schema only    (1, 5)
  test_what_a_load_replaces.py 9   a load replaces what it owns, nothing shared; refused whole      (2, 3, 22)
  test_what_a_load_drops.py    8   what a patch may not carry is dropped and said; file untouched   (4)
  test_schemas_and_ladder.py  14   newer refused, /11-/12 climbed, clouds backup on first save       (6, 7, 8)
  test_new_patch.py            6   New = build values, default desk, visible scene chain            (21)
  test_shared_folder.py        6   atomic writes, missing Drive library, no path, stray home        (9, 12, 13)
  test_library_tools.py        6   move_library and the library-rewrite tools                      (12, 8)
  test_trash.py                6   trash before a change, restore never over a file, empty          (10, 11)
  test_names_and_folders.py   12   qualified names, escape refused, rename/move follow, Finder moves (14, 15)
  test_bank.py                13   24 slots, save_new never overwrites, failed install writes       (16, 17, 18)
  test_installs.py             7   install round trip, launch, Home, bank length, launch playlist   (19)
  test_watching.py             3   edits on disk re-applied, our own writes not                     (20)
  test_patch_check.py          5   fragment check and boundary classification                        (23)
  test_lift_and_spawn.py      14   lift renames/ports; spawn renames, conflicts, refusals            (24)
  test_module_patches.py       5   one-group patches and the shipped band scenes                    (25)
  test_playlist.py            20   unattended play, failing safe, controls, edits, undo latch       (26)
  test_decks.py                6   a deck's loads and saves stay on it; pads land off air            (30)
  test_layering.py             3   import walls                                                      (29)
  test_multi_scene_looks.py    4   looks with several scenes, each its own eye and target           (1)
```

## What each file proves

- **test_config.py**: a config.toml that will not parse, or has a scalar where a table belongs, gives the defaults and says so. A bad value becomes its default with a note. The screens list is checked entry by entry. `[library] path` comes out absolute. `--laptop` turns any rig config into one window. `[[devices]]` is checked per entry, and the old device tables are translated into entries.
- **test_save_and_load.py**: the round trip covers values, desk, macros, steps, envelope, media bins, backdrop wires, dial readings, resize values, node mode, the pose and bus cuts. The dot is clean after the load and after the save. A save is /13 and writes effects only where the graph names them. It never writes a row on a meta param. One slow test checks that grouping a run never changes the picture.
- **test_what_a_load_replaces.py**: every param ends up at the file's value or its build value, including under a live chase route. The desk layer and the macros are replaced. Shared meta params and the shared mirror are never touched, by either deck. A load that cannot land is refused whole, and a listener that raises does not fail it.
- **test_what_a_load_drops.py**: meta, unknown and retired ids are dropped with a note. So are routes onto settings or meta params (and the next save removes them), unreadable poses, and retired or invariant desk rows. No door (Learn, a modifier lane, the live table) lets a row move a meta param, though a row may still use one as its scale. Loading never rewrites a file.
- **test_schemas_and_ladder.py**: newer and other-kind files are refused with the update words. /11-/12 effect copies become slots. Point clouds become the patch's own cloud nodes. Hue cycle becomes Hue turn. Look-back folds to its public parts. Shipped patches open with no note (slow). The first save over an old file keeps a clouds backup or is refused.
- **test_new_patch.py**: New gives build values, no routes, the default desk and a visible chain. It inherits nothing from the last look and is one undo step. A file with no graph section opens as the empty frame and says so.
- **test_shared_folder.py**: writes are whole, through a dot-named temp file. A missing Drive library refuses every write and is never created. With no path there is no library. A stray home is said but never read.
- **test_library_tools.py**: `move_library` copies library files only, never over a shared file, and archives the home. A library-rewrite tool writes nothing on a dry run, backs up before `--apply`, and refuses while the app is open.
- **test_trash.py**: a file is copied to the trash before any change. A failed copy refuses a delete or rename. Trash names never collide, and the trash is this Mac's. Restore never writes over a file. Empty deletes only what the trash lists.
- **test_names_and_folders.py**: patches list every folder down. Saves land in the folder as it is spelled on disk. A slash is never a folder and escapes are refused. Rename, move and folder rename keep the bytes, and the bank and installs follow them. Finder moves are followed.
- **test_bank.py**: a slot loads its patch through the one loader. An empty or dangling slot loads nothing and says so. Step and cycle skip empty slots, and the lit slot follows the loaded patch. Names are never guessed. save_new grows a free name and takes the next empty slot; on a full bank it still saves. A slot save writes the live state. An install write that fails leaves the patch saved.
- **test_installs.py**: an install round trips its tuning, modules, bank, startup and plays. Opening one lands its startup patch. A launch opens the install opened last. Home is a clean load and one undo step. The bank is written to its last filled slot and never shorter than eight.
- **test_watching.py**: an edit on disk to the loaded patch or the open install is re-applied at the next poll. Renames, deletes, restores and the trash are never taken for edits.
- **test_patch_check.py**: check refuses each forbidden thing in words. Every frame kind may be held and every meta kind is refused. read classifies the inside, the control rows and the host ports.
- **test_lift_and_spawn.py**: lift renames members to the lowest ids and records ports. Spawn renames nodes and modulation by the host's rules, lands only its own wires and values, and lists every conflict. A kind the host holds one of is refused whole. Wire depth and scene draw order survive. Corpus round trips are slow.
- **test_module_patches.py**: a one-group patch loads layout first, saves as patch/3 and refuses another group's file. The band scenes read through the ladder.
- **test_playlist.py**: an entry loads off air LEAD_S before its fade. Missing entries are skipped and said. When every entry fails, what is on air stays and it retries. An edited file is re-read. Dwell and fade are range-checked. Play, stop and step move the place. Edits go to the file as it is now, by its key. A cart's loads are never undone by cmd-Z. Undo stacks stay bounded (slow). A scene target releases every GL object it made.
- **test_decks.py**: a deck's loads and saves stay on that deck. Pads land off air, and are refused while the fader is between its ends (slow).
- **test_layering.py**: patches.py is a leaf. playlist imports only library. One new test: library never imports config, and sharedfile imports nothing from the package.
- **test_multi_scene_looks.py**: each scene declares its own eye params, and the first scene keeps its ids. A bad scene instance refuses the load. Two scenes draw one world from two eyes.

## Gaps

No outcome is left unproven. Three outcomes had no kept test, so each gets a `new` test:

- **library.13** (sev 3): when config.toml will not parse, the library is where it last was, never the home. New: `test_shared_folder.py::test_a_config_that_will_not_parse_keeps_the_library_where_it_last_was`.
- **library.22** (sev 2): the groups half of this outcome had no test. Undo of a load restores the groups and the group-number floor, numbers are never reused, and a deleted member leaves its group. The load-as-one-undo-step half is covered by merged tests. New: `test_what_a_load_replaces.py::test_a_load_undo_restores_the_previous_groups_and_group_floor`.
- **library.29** (sev 1): only patches.py and playlist.py had a wall test. New: `test_layering.py::test_library_never_imports_config_and_sharedfile_imports_nothing_of_the_package`.

**Tests that belong to other parts' specs.** The readers flagged some kept tests as protecting outcomes that the library spec does not name. Each is placed under its nearest library outcome, so move it once those parts' specs claim it:

- the multi-scene looks file (graph/render)
- the scene-target GL release, in the playlist file (render)
- desk soft pickup, merged into the fader-rows test (desk)
- the meta-param refusal at Learn (routing)
- `--laptop` (host)
- hands-through-effects (graph)

## Cuts, by reason (240 functions, 255 cases)

- **history (125 cases)**: tests of migration rungs and layouts the owner's library has already passed, below /11. These are rungs the spec lists as not outcomes.
  - the px→world `pan_world` conversions in `test_camera.py`
  - the `seven`/`ten` rungs in `test_plan36_*.py` and `test_desk_templates.py`
  - project/3→install/1 in `test_format_lane.py`
  - /2 and /3 branch fixtures in `test_plan31_*`
  - the first-run working-directory copy
  - the presets/ not-moved fallback in `test_save_live.py`
  - reports committed under docs/plans
- **detail (58)**: tests that pin wording, defaults, ranges or internals that no outcome rests on.
  - "stderr is empty for a plain [output]"
  - the argparse spelling of `--laptop`
  - the eye params' tapers and defaults
  - "an unkeyed save writes no keys entry"
- **duplicate (43)**: another kept test proves the same thing through the same road.
  - the fader rows' round trip, which is the desk round trip
  - `test_the_bank_is_twenty_four_and_the_f_keys_eight`, covered by loading every far slot
  - the kinetic README copy, a twin of the distortion one
- **dead (12)**: tests whose subject lives only under `tests/`.
  - the HYPERSPACE_HOME fixture
  - the shape of the `owner_home` fixture
  - the behaviour of the corpus patches
  - the golden tool's own oracle
- **insolvent (2)**: tests that assert nothing a behaviour change would break.
  - `test_a_folder_slot_on_an_older_build...` tests a lookup function defined inside the test itself
  - `test_names_is_settles_one_road` checks only a signature

Challenges overturned 10 verdicts: 6 kept tests were cut and 4 cut tests were kept. Kept on challenge:

- the order in which `MetaController.tick` calls the playlist, which is what keeps loads off air
- the asymmetric step-on test
- the warning when play is pressed with no list
- the only check that `patches.lift` writes the units marker

## Rewrites folded in

All 18 rewrite notes are carried into the new tests' `asserts`:

- Drop source inspection: `test_active_follows...` and `test_next_empty...`.
- Drop schema-constant pins: `VERSIONS` and `WIRED_SCHEMA` in the save test, and the `NO_RUN` set in the corpus round trip.
- Make two spawn tests call `patches.spawn` rather than private renamers (the effect slots).
- Make the install round trip go through `Install.load`.
- Write the empty-frame file in the save schema rather than /7.
- Run grouped goldens on one or two patches rather than every one.
- Keep only the import rule in the playlist wall test.
- Drop the layout asserts in the popup test.
- Prove the pad's save by the file it writes.
