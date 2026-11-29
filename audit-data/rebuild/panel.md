# Panel: the rebuilt test suite

The panel part has **989 test functions (1,342 cases) in 73 files** today. They are laid out
the way plans and features added them (`test_plan36_bus.py`, `test_black_is_clear.py`,
`test_node_mode_pad.py`, `test_ui_shell.py`...). The audit kept **502**, marked **70** for a
rewrite, and cut **417** functions (512 cases).

The rebuild has **229 tests in 39 files under `tests/panel/`**, one file per topic of the spec.
Every one of the 572 surviving tests lands in exactly one new test: 48 move as they are,
111 are merges, and 56 are rewrites (a rewrite note, or a merge that takes in one). The other
14 tests are written fresh (`new`) for outcomes that no surviving test proves. 13 tests are
`slow`. The other 216 run in the fast merge gate.

| | before | after |
|---|---|---|
| files | 73 | 39 |
| test functions | 989 | 229 |
| cases | 1,342 | ~830 surviving cases, folded into the 229 |
| new tests | | 14 |
| slow-tier tests | (mixed in) | 13 |

## Layout

```
tests/panel/
  test_widgets_write_the_base.py   8  widgets write the base; ghost and base -> effective      (1)
  test_fine_drag.py                7  Shift = a tenth, no jump, one undo step, FINE             (3)
  test_param_menu.py               4  right-click menu: Learn, Unbind, Route a lane here         (4)
  test_replace_keep_modal.py       7  Replace/Keep, the pair question, the conflict sheet        (5)
  test_click_to_map.py             4  pick a desk control, click a param                         (6)
  test_routing_and_graph.py        5  ROUTING and GRAPH are one table                            (7)
  test_graph_refusals.py           4  refused in words, nothing changes                          (8)
  test_picture_graph_edits.py      8  edits read back clean, one undo step       [1 new]         (9)
  test_wires_and_deletes.py        5  one wire per port; what a delete takes                     (10)
  test_canvas.py                   7  the whole graph drawn; collapse and bundles [1 new]        (11, 16)
  test_add_and_drop_nodes.py       8  picker, numbering, starters, splice, banks [1 new]         (12, 13)
  test_spawn_and_take_over.py      7  spawn, host ports, take-over chip           [2 new]        (14)
  test_groups.py                   2  group edits and refusals                    [2 new]        (15)
  test_layout_and_keys.py          7  positions, tidy, slings, T/0/Delete         [2 new]        (17, 18)
  test_thumbnails.py               3  wanted only when drawn; no output pixel moved              (19)
  test_selection.py                6  graph_selected, the selection's pane                       (20)
  test_side_pane.py                5  one view at a time, PAGE_KEYS, Cmd-[ ]                     (21)
  test_pane_fit.py                 8  inside the pane from SIDE_MIN up                           (22)
  test_widget_ids_and_kit.py       4  unique ids, ##<param id>, HYPERSPACE_KIT=0 [1 new]        (22, 23, 24)
  test_undo_under_the_mouse.py     2  Cmd-Z goes to the stack under the mouse                    (25)
  test_decks.py                    2  the panel's own deck, red off air           [1 new]        (26)
  test_load_and_save_as.py         3  load..., save as, by name, to location                     (27)
  test_patch_strip.py              4  dirty dot, save, New, patches fold                         (28)
  test_media_page.py               6  bins, tabs, live picture, NDI, banner                      (28, 32, 19)
  test_ui_json.py                  2  lenient read, atomic write                                 (29)
  test_control_window.py           4  CONTROLS pinned beside desk/pad; the renderer              (30, 43)
  test_on_screen_desk.py           5  the APC40 from the live table                              (31)
  test_on_screen_pad.py            9  the gamepad from the live table, four views                (31)
  test_outputs_and_system.py       6  what each output shows, why black, SYSTEM                  (32)
  test_players_board.py           13  mouse-only moves, the tray, O and Esc                      (33)
  test_kinect_pane.py              6  asks only through request                                  (34)
  test_analyzer.py                 5  scenes, resets, bands, band editor           [1 new]       (35, 36, 42)
  test_node_mode_saved_form.py     3  lenient, one entry each, written when pointed              (37)
  test_node_mode_map.py           15  what fills, kept, over, refused                            (38)
  test_node_mode_rows.py          15  rows only in the NodeDesk; shadow, decks, modulators       (39)
  test_node_mode_on_graph.py       8  node-mode cables on GRAPH                                  (39)
  test_sequencer_page.py           7  SEND A page and the SEQ grid                               (40)
  test_sinks_and_sources.py        3  Learn sink, FACES + source                  [1 new]        (41)
  test_import_walls.py             2  no modulate, no imgui in graphview          [1 new]        (2, 42)
```

## What each file proves

- **widgets_write_the_base**: under a performer, a fader, toggle, enum, compact slider, pad axis, faces input, macro or route row keeps its base and draws the effective value as a ghost. The readout is base -> effective and names the performer. Mouse drags, double clicks, typed values and chips write the base. Every taper round-trips.
- **fine_drag**: one parametrized test covers a tenth as far on every continuous slider, including one with no param. Another covers no jump at press or release. A drag is one undo step. Integers and toggles are untouched. The tooltip says FINE.
- **param_menu**: a right-click on a widget or its label opens that param's own menu. Learn items appear only where they can act. Unbind removes exactly what is bound. Route a lane here is a lane push, and it is withheld on a meta param.
- **replace_keep_modal**: Replace and Keep go through the table. The pair question comes up on every road, and each answer does what it says. It is asked only when a pole is taken. A stale question closes the modal. Every road uses the panel modal, and Learn holds while it is up. The spawn sheet is drawn first.
- **click_to_map**: a pick maps onto the param clicked next, as one undo step. The pick lets go on a second click, a click on the footer, or after PICK_S. Every page but ROUTING is dimmed while it is held. Controls that cannot be mapped are no target.
- **routing_and_graph**: a route added on ROUTING shows on GRAPH next frame. A pair cable lands the row Learn would make. Each edit is one step. The source and base pickers offer the right things.
- **graph_refusals**: no door lands a row on a meta param. An invariant drag is refused. A bundle or node-mode cable cannot be deleted. A lone performer gets the referee's question.
- **picture_graph_edits**: keying is one step that saves and reloads. So are knob-field depth, bus cuts, hands-through and output picks ("already so" pushes nothing). New entries round-trip. A new test covers loop and port-type refusals.
- **wires_and_deletes**: one wire per port. Deleting a window cuts its bus cables. Deleting a node closes the chain. The camera is never deleted. A cloud's add-to-delete life is covered.
- **canvas**: every wire is a cable. An unreached node is drawn faint. The media area draws its nodes. Every param is a port on one node. Collapsed ends bundle their cables. A new test checks that nodes start collapsed and the state is never saved.
- **add_and_drop_nodes**: a node dropped on a cable is spliced in. The picker numbers new nodes, starters land whole, and the picker lists every effect and cloud device. Banks add and remove in one step, and refuse when full. Lane envelopes are never removed. A new test covers the which-inlet question and a source dropped on a cable.
- **spawn_and_take_over**: the take-over chip and the plain press, scene geometry, and stale or loop cuts. Two new sev-3 tests: a spawn is one step and writes no file; saving a group as a patch never writes over a name.
- **groups**: two new tests, because no surviving test touched panel.15.
- **layout_and_keys**: saved positions are kept and nothing overlaps. Load undo brings the layout back. Show positions, SCALE and slings are covered. New tests cover Turbo Tidy, 0, and the bare-key rule.
- **thumbnails**: only drawn, on-screen nodes are wanted. Each pin shows its own picture. A slow real-GL check shows swatches move no output pixel.
- **selection**: graph_selected is published and drivable. Open on / back work. The selected effect's key toggles, the pad's dial readings and the Kinect-pane routing are covered, as is the app.frame attribute guard.
- **side_pane**: one view at a time. PAGE_KEYS is append-only. Every view can be reached by mouse (slow). Cmd-[ ] walk the views. Controls are found by id after a click.
- **pane_fit**: every section stays inside the pane at three layouts (slow, 9 s today). Long text, tags and chips, and the Kinect, players and camera panes fit. The playlist popup stays on screen. LFOs scroll. The narrow band works.
- **widget_ids_and_kit**: no duplicate ids on any view. ##<param id> labels are kept. Kit-off draws stock widgets with the same ids. A new test checks that one menu draws the same rows on either renderer.
- **undo_under_the_mouse**: the board's meta stack, and the deck's stack off it.
- **decks**: the deck is said wherever its rows are shown, and red off air. A new sev-3 test: moving the deck pointer moves everything the panel reads.
- **load_and_save_as**: a load goes off air by the pads' road. Save as, by name and to location never write over a file.
- **patch_strip**: the dot follows edit, undo, save and load. Edits write no file. New + save is covered, and so is the patches fold.
- **media_page**: bin edits are one step. Tabs are covered. The page never opens a source. NDI asks only on a click. The banner and the library view are covered.
- **ui_json**: a bad file reads as empty. The grip writes side_w and keeps the other keys.
- **control_window**: room arithmetic and closing chips. The desk sits under the pad. The C++ / Python renderer is covered.
- **on_screen_desk / on_screen_pad**: each is lit from the live table and follows an edit. Glyphs and layouts are unique. Labels, views and the NanoVG fallback are covered.
- **outputs_and_system**: what each output shows and why it is black, the footer, SYSTEM lines and alerts, missing devices, the video-sound line, and footer lines.
- **players_board** (13 tests from 59): moves and registers, no-ops, drags that die with the board, the tray, adoption, failures, the on/off chip, the O key, Esc order, and the app's wiring.
- **kinect_pane**: requests only on release or click. Drawing asks nothing. Controls that cannot act ask nothing. Placement is for this run only. Telemetry is covered.
- **analyzer**: reset and Reset all, band rebuild (slow), and the band editor through f/q. A new test covers the analyzer naming (panel.42).
- **node_mode_*** (41 tests from about 130): the saved form, the derived map (fill order, kept, never-taken, meta and reserved, over, refusals, first desk or pad), the rows (never saved, shadow and restore, SHIFT, modulators standing down, chase, decks, enter and undo, Learn), and node-mode cables on GRAPH.
- **sequencer_page**: entering, steps and length, scenes, the light rule, Learn and leaving, the SEQ grid, and the desk diagram.
- **sinks_and_sources**: the FACES + source and ROUTING add are covered. A new test covers Learn sink as a session row.
- **import_walls**: graphview has no imgui. A new test covers no modulate calls, the ui* import rule, ui_diagram and groupwords as leaves, and dkit/dev never imported.

## Gaps

`gaps` is empty: every outcome has at least one rebuilt test. Outcomes with no surviving test got a `new` test:

- **panel.15** (sev 2): group edits had no surviving test. There are two new tests in `test_groups.py`.
- **panel.18** (sev 2): GRAPH's bare keys. New: `test_graphs_keys_fire_only_bare_and_stand_down_for_a_table_row`.
- **panel.42** (sev 1): the analyzer naming and the groupwords leaf, in `test_analyzer.py` and `test_import_walls.py`.

New tests where the surviving tests cover only part of an outcome:

- panel.9 (sev 3): refusing a loop or a wrong port
- panel.14 (sev 3): spawn is one step with no file; save-group-as-patch
- panel.26 (sev 3): the deck pointer is read each time
- panel.2: no modulate, the ui* import rule
- panel.12: the which-inlet question
- panel.16: nodes start collapsed
- panel.17: Turbo Tidy and 0
- panel.24: one menu on both renderers
- panel.41: Learn sink

**Outcomes the readers proposed (spec_missing).** These are placed under the nearest spec outcome. Consider adding them to the spec:

- taper round-trip: panel.1
- desk row edit keeps the pickup: panel.31
- Find NDI: panel.32
- node-mode cables on GRAPH: panel.39
- playlist popup: panel.22
- ROUTING source combo: panel.7
- MEDIA bins and patches fold: panel.28
- MEDIA never opens a source, banner, Find NDI/Send and footer lines: panel.32
- MEDIA thumbnails and FACES swatches: panel.19
- the players tray and the O and Esc keys: panel.33
- app.frame reads only real Panel attributes: panel.20

## Cuts, by reason (417 functions, 512 cases)

- **detail (256 functions, 295 cases)**: tests that pin wording, tooltips, palette colours, pixel geometry, cache call counts or private helpers. The spec rules all of these out.
  - `test_ui_desk.py::test_the_hover_names_glyph_param_layer_and_akais_name` (tooltip strings)
  - `test_wire_take_over.py::test_the_hover_says_the_wires_and_what_stays_refused_too`
  - `test_ui_routing.py::test_the_dark_controls_are_worked_out_again_only_when_the_table_change` (a cache counted by calls)
  - `test_node_desk.py::test_above_layers_is_what_dispatch_answers_first` (an internal helper; the awkward-table test proves the outcome)
  - Most come from `test_ui_pad.py` (27), `test_ui_pane.py` (18), `test_ui_feel.py` (16) and `test_ui_shell.py` (15).
- **dead (105, 141 cases)**: the function is gone from its file, mostly with the test corpus that #533 removed.
  - `test_graphview.py` (19)
  - `test_wire_take_over.py` (15)
  - `test_ui_loadable.py::test_the_dot_is_a_twelve_pixel_disc...`
  - `test_effect_picker.py::test_insert_on_a_cable_splices...`
- **duplicate (36, 56 cases)**: another surviving test proves the same thing by the same road.
  - `test_ui_pane.py::test_the_meter_tags_do_not_touch_at_the_narrowest_pane` (half of the six-bands test)
  - `test_knob_fields.py::test_a_field_dropped_on_a_knobs_row_is_its_port`
  - 8 `test_node_desk.py` cases covered by the awkward-table sweep
- **history (10)**: retired names and pages that are now absent, plan cleanup steps, and old file spellings.
  - `test_graphview.py::test_no_plumbing_words_remain`
  - `test_ui_media.py::test_media_tab_replaces_bitmap`
  - `test_person_words_saved.py::test_the_sections_word_changes_no_byte_of_a_saved_show`
- **insolvent (10)**: tests that cannot fail.
  - `test_ui_seq.py::test_the_page_says_so_without_a_sequencer` (draws with no assert)
  - `test_node_desk.py::test_nothing_changes_for_a_table_with_nothing_pointed` (compares a key to itself)
  - `test_ui_routing.py::test_route_a_lane_here_jumps_to_the_page` (sets the value it asserts)

The challenges overturned 16 verdicts, 8 each way.

Kept on challenge:

- the numbered-backdrop owner rule
- the held-chase visit
- the disabled-invariant fill
- the sling of a promoted mask
- the SEND B cache after a row is switched off
- the Kinect `watch()` call, which gates the device's measurements
- the pad's room arithmetic
- `test_the_app_hands_the_panel_its_meta_controller`, the only test that sees app.py's wiring. The rebuild marks it a rewrite: assert on the built panel rather than app.py's text.

Cut on challenge:

- two role-spelled rows already covered by the awkward-table cases
- the fg-cable tint helper
- a second desk's SEND B note
- a duplicate select-by-code test
- the token's held-state words
- the past-length cell already clicked by the real-mouse test
- a take-over pin case

## Rewrites folded in

All 70 rewrite notes are carried into the new tests' `asserts`. The main themes:

- **Rebuild on `tests/built.py` patches instead of the cut corpus** (party-trip, TRIP, BIG BLUE WAVE). This covers the bus, hands-through, window-delete, cloud, thumbnail, on-screen desk, conflict-sheet and dirty-dot tests.
- **Drop pinned wording.** Assert that a reason, line or label is there, not its sentence. This covers SYSTEM lines, output shows, footer pick, Unbind rows, node-mode pane and chip labels, Kinect telemetry, the players' lines and the invariant refusal.
- **Drop palette, pixel and tuning constants.** These are ROW_H multiples, 4:3 room ratios, NODE_FAINT colours, glyph naming and line counts.
- **Go through public doors.** Use `Edit.place_node`, not `_onto`. Use the pad's readout, not `_well`. Use the real rig, not a SimpleNamespace panel. Drop the AST walk of `app.main`.
- **Fix nearly vacuous asserts.** One is the or-assert in `test_a_board_with_no_list_is_read_only_as_it_was`. Another is the tautological `_mod_text` comparison in `test_tooltip_names_the_performer`.
