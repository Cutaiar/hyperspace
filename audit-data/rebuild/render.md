# render: rebuilt test layout

**Before:** 981 test functions (2620 cases with parametrization) in 80 files, the biggest being
`test_render.py`, `test_mandel.py`, `test_fractal_dive.py`, `test_fractal_grab.py`, `test_ghost.py`,
`test_outputs.py` and `test_fx.py`. The verdicts were 597 keep, 28 rewrite and 356 cut. The challenges
overturned 15 verdicts: 11 became keeps and 4 became cuts.

**After:** 491 tests in 27 files under `tests/render/`. All 625 surviving tests are placed, each in
exactly one new test:

| how | tests | kept tests placed |
|---|---|---|
| moved as they are (`as-is`) | 375 | 375 |
| several merged into one (`merge`) | 85 | 223 |
| rewritten to its note (`rewrite`) | 27 | 27 |
| new | 4 | 0 |

Tiers: 247 tests are slow and 244 are fast. A test is slow if it is already marked
slow/golden/sweep/live, if it takes a second or more, or if it draws a GPU frame. The render part is
mostly pictures, so about half of it lands in the slow tier. The fast merge gate still holds the
geometry, the dive maths, parsing, the clocks, the migrations, the workers and the output switches.

## Layout

```
tests/render/                        tests slow  spec outcomes (render.N)
  test_golden_frames.py                  2    2   1        golden frames (NEW), post pass off = plain scene
  test_a_failure_costs_only_its_part.py 10    8   2, 3     a raising pass costs only its part; target rebound
  test_shader_edits.py                  10    8   4        failed compiles keep the last good program
  test_shapes.py                        27    9   5, 6, 13 append-only catalogue, 3D/4D, shapeframe
  test_camera_and_pose.py               11    5   7, 8, 9  one camera, depth cue, 3D switch, saved pose
  test_fractal_dive.py                  20    3   10       re-roots, endless dive, wheel, no jump
  test_fractal_cells.py                  6    4   11       GPU placement and the cull
  test_fractal_saved_dive.py            31    7   12       dive save/load/undo/crossing, fractal controls
  test_scene_pass.py                     8    8   14-16    solid/see-through, depth, cut-through, scenes (NEW)
  test_field_of_copies.py               25   12   17       layouts, fit, cull, integrated field rate
  test_face_patterns.py                 26   17   18-20    face picture, 8 inputs, modes, pattern clock
  test_effect_files.py                  16    1   22       parse, params, ports, poll, field library
  test_effect_pass.py                   23   22   23       off is bit-identical; shipped effects' pictures
  test_effect_clocks_and_tapers.py      19    5   24, 25   clocks once a frame, time lint, tapers
  test_field_wires.py                   19   16   26       fields into passes and knobs
  test_mandelbrot.py                    30    7   27       oracle twins, drives, GL objects
  test_delays.py                        14   14   28, 29   delay pairs and stacks, Read, Trail
  test_masks.py                         11   11   30       matte, key, feather, cut
  test_segment_and_dream_workers.py     25   18   31, 32   workers never block the frame
  test_old_file_migration.py            39    2   33       look-back and dream migrations
  test_ghost_hands.py                   31   18   34, 35   hands in the shape's camera, styles, guide
  test_hand_meshes.py                    9    1   36       .glb read and skinning
  test_outputs.py                       20   16   37, 38   fit, cap, presenters, flips, dim
  test_output_switches.py               14    0   39       rig settings, fullscreen and overlay cover
  test_graph_pictures.py                39   29   40-42    thumbnails, canvas tap (NEW), previews
  test_decks.py                          2    2   43       deck 2 shares context and clock (NEW)
  test_boundary.py                       4    2   44       import boundary
```

## What each file proves

- **golden_frames**: every fixture loadable patch draws its golden frame byte for byte at the pinned
  pattern time. This test is new. The kept golden-frame tests belong to graph and library, and render
  had none of its own. The file also checks that the post pass, when off, equals a plain draw_scene read.
- **a_failure_costs_only_its_part**: a raising hands pass, hands build, view, GPU timer or face pass
  leaves the frame it would have drawn without that part, with the error recorded. Every exit of
  draw_outputs leaves the window bound.
- **shader_edits**: a broken patterns/effect/dim/ghost shader keeps the last good program and says
  which line. A reload rebuilds the face, seed and wire programs. The face shaders pass the strict
  compilers.
- **shapes**: indices and vertex construction match the recorded traces. A rewrite drops the markdown
  table parse and the hard-coded 110. Platonic/Kepler/polytope counts hold, a 3D shape sits at w = 0,
  and shapeframe gives each shape what the scene pass computed.
- **camera_and_pose**: each point is drawn where project_h puts it. Zoom and pan act in world units.
  The depth floor and the full-weight plane figure hold. The 3D switch holds the pose, and a saved
  pose reads back exactly.
- **fractal_dive / fractal_cells / fractal_saved_dive**: a dive re-roots without moving a point or
  running out of zoom, runs at its rate and climbs out. The GPU places cells where Walk.place does,
  and the cull reads the world offset. Dives save, load, refuse whole when malformed, undo, and cross
  inside and out without a snap.
- **scene_pass**: depth is the nearest visible surface. World strokes scale with the zoom; this is
  rewritten to read the frame, not private buffers. Cut-through is taken only on a see-through window.
  A new test poses a shape once for two scenes.
- **field_of_copies**: neighbours are one cell apart in every layout. Fit keeps copies whole, the cull
  drops only copies wholly off screen, and 0 and 1 copies agree. The field rate is integrated, so a
  knob step changes the slope and not the position.
- **face_patterns**: with nothing on the faces the frame is the old one and no face target exists. The
  face picture maps per face and by screen. The eight inputs and the modes keep their order and each
  moves every mode. SPEED is integrated, and only METER and PULSE read the bands.
- **effect_files / effect_pass / effect_clocks_and_tapers / field_wires / mandelbrot**: the effect
  framework from header to pixel:
  - effect_files: parsing and its refusals, declaring params, polls and hot reloads, and the field
    library against numpy.
  - effect_pass: an effect that is off is bit-identical to no effect. Blends match numpy. Each shipped
    effect at rest is its input (one parametrized test over nine). The palette, curve and colour
    effects draw what they promise.
  - effect_clocks_and_tapers: clocks advance once a frame and never jump. The time lint finds a time
    multiplied by a param. The tapers hold.
  - field_wires: fields wired into passes and into knobs.
  - mandelbrot: the oracle twins, the drives, and freeing the GL objects.
- **delays / masks**: Read, Trail, the depth budget and the stack's rate. The history is turned once a
  frame and never holds the dim; both of those are rewritten to look at the stack instead of node
  names. Mattes, keys and feathers match their numpy oracles.
- **segment_and_dream_workers**: submit never waits and the latest wins. An error is said and then
  cleared. The dream effect submits only when the worker is ready, once a frame.
- **old_file_migration**: old look-backs and dreams open as the same look in public parts, once, with
  their rows, macros and fragment ports retargeted. The migrated trail matches the old pass.
- **ghost_hands / hand_meshes**: calibration through the shared camera, every style from the same
  poses, and the guide plain and unbent (rewritten to compare pixels instead of spying on draw).
  Fades and mirror. The .glb models skin to every tracked joint.
- **outputs / output_switches**: fit and cap. Letterboxed later outputs keep the hands registered. A
  presenter shows what a view shows. Flips mirror once inside the fit rect. Dim is master × own, last.
  The output switches are rig settings, and fullscreen and overlay are a borderless cover that
  restores the window.
- **graph_pictures**: the outputs are byte-identical whatever the GRAPH page asks for (one test over
  thumbnails, cards, unwired thumbnails and the wireframe). Thumbnails are copied 25 times a second,
  spread over frames, and dimmed and dropped on time. Previews are made lazily within the budget. A
  new test covers the canvas tap's lease.
- **decks**: the per-deck delay budget, plus a new test that deck 2 shares the context and clock and
  takes the running clocks.
- **boundary**: the render stack imports no registry writer, outputs.py and handmesh.py are leaves, and
  the core never imports the dream worker.

## Gaps and new tests

- **render.1** (severity 3): no render test drew the goldens. New:
  `test_every_fixture_patch_draws_its_golden_frame_byte_for_byte` (slow).
- **render.16** (severity 2, scenes as cameras): nothing survived. New:
  `test_two_scenes_pose_a_shared_shape_once_and_draw_it_through_each_eye`.
- **render.41** (severity 2, canvas tap leases): nothing survived. New:
  `test_the_canvas_tap_never_shows_a_torn_or_freed_picture`.
- **render.43** (severity 2, deck 2): only the per-deck delay budget proved it. New:
  `test_a_second_deck_shares_the_context_and_the_clock_and_takes_the_running_clocks`.
- **render.21** (severity 1, FACES swatches): left as a gap. Its one kept test,
  `test_ui_patterns.py::test_swatches_draw_only_while_the_page_asks_and_leave_the_frame_as_it_was`,
  is placed in the panel part.

The readers named outcomes the spec lacks (`spec_missing`). Their tests are filed under the nearest spec
outcome:

| missing outcome | filed under |
|---|---|
| numbered backdrops | render.15 |
| shape menu | render.5 |
| dream layer order | render.32 |
| look-back and dream migrations | render.33 |
| shipped effects' identities, palette, curve | render.23 |
| guide tethers, show look | render.35 |
| saved pose | render.9 |
| flipped mouse | render.38 |
| window cover | render.39 |
| wireframe | render.40 |
| field rate | render.17 |
| endless dive, dive framing, fractal controls, loads undo | render.10 / render.12 |

A later spec pass should promote these to outcomes of their own.

## Merges, a few examples (85 in all; exact origins in render.json)

| new test | built from |
|---|---|
| effect_pass: each shipped effect at rest is its input | 9 identity tests across curve, distort, prismatic, testcard, wavetable |
| effect_files: each field-library function matches its numpy oracle | the 10 `test_field_lib.py` GPU oracle tests |
| graph_pictures: outputs are the same bytes whatever the page asks for | thumbnails, card, unwired thumbs, shape wireframe identity tests |
| failure: a raising hands pass costs no output its frame or dim | 3 tests in test_outputs/test_render |
| fractal_saved_dive: a dive round-trips through a loadable patch | 4 fractal_grab save/load cases |
| outputs: dim scales from black to the frame, opaque alpha kept | 3 dim tests (one a rewrite) |
| output_switches: overlay shut by default, every road respects it | 3 overlay tests |

## Cuts (356 functions, 677 cases), by reason

- **detail (233 functions, 320 cases)**: these pin a tuning choice, wording, or a private counter that
  no outcome states. Examples:
  - `test_fx_prismatic.py::test_prisms_fringe_only_takes_the_colour_further_out` (a look, not a
    rule).
  - `test_outputs.py::test_two_outputs_with_the_same_switches_run_the_chain_once` (counts
    stats chain_runs).
  - `test_golden_frames.py::test_each_node_has_a_rolling_median_in_ms`.
  - `test_field.py::test_pan_on_a_fitted_grid_moves_a_whole_cell`.

  Most come from test_mandel (25), test_fx (21), test_fx_prismatic (19) and test_fx_distort (18).
- **duplicate (57 functions, 168 cases)**: another kept test proves the same thing. Examples:
  - `test_camera.py::test_project_is_still_the_oracle` (the core test checks every shape).
  - `test_handmesh.py::test_on_a_real_hands_joints_the_fingertips_land` (weaker than the 1e-6 joint
    check).
  - `test_render.py::test_faces_render`.
  - `test_thumb_rate.py::test_a_node_that_stops_dims_and_is_lit_the_frame_it_makes_one_again`.
- **dead (44 functions, 157 cases)**: these are mostly gone from the tree with the corpus cut (#533).
  Examples:
  - the whole of `test_field_examples.py`.
  - `test_root_frame.py::test_a_flip_a_dim_and_a_later_output_all_come_through`.
  - `test_on_off_air.py::test_on_gl_a_bus_cable_cut_off_air_stays_off_the_picture_on_air`.
  - `test_lookback_migration.py::test_an_old_look_back_file_loads_migrated_with_no_unknown_id`.

  The unit entries are stale for these.
- **history (18 functions, 28 cases)**: these guard plan-era rules or retired surfaces. Examples:
  - `test_overlay.py::test_legacy_overlay_ids_are_views`.
  - `test_fx_prismatic.py::test_palette_is_still_the_last_order_of_the_three_added_here`.
  - `test_hue_turn.py::test_the_patch_draws_hue_cycle`.
  - `test_render.py::test_stats_name_the_ends`.
- **insolvent (4)**: these cannot fail. Examples:
  - `test_camera.py::test_a_shape_through_the_eye_draws_without_error` (isfinite on ints).
  - `test_field_lib.py::test_the_edges_are_minus_one_and_one` (Python arithmetic only).
  - `test_overlay.py::test_nothing_happens_until_apply`.
