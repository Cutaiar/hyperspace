# Graph: the rebuilt test suite

The graph part has **768 test functions (1,368 cases) in 55 files** today. They are laid out
the way plans and features added them (`test_plan36_seven.py`, `test_graph_fixes_h2.py`,
`test_black_is_clear.py`, `test_graph_free.py`...). The audit kept **288**, marked **95** for a
rewrite, and cut **385** functions (896 cases). Challenges overturned 10 readings: 7 to keep, 3 to cut.

The rebuild has **180 tests in 38 files under `tests/graph/`**. Every one of the 383 surviving
functions lands in exactly one new test: 46 move as they are, 65 are merges, and 61 are rewrites
(a rewrite note, or a merge that takes one in). 8 tests are written fresh (`new`) for outcomes no
surviving test proves. 14 tests are `slow`, each because its sources add up to more than a second
or it is the random group sweep. The other 166 run in the fast merge gate.

| | before | after |
|---|---|---|
| files | 55 | 38 (29 render graph, 9 GRAPH editor) |
| test functions | 768 | 180 |
| cases | 1,368 | ~470 surviving cases, folded into the 180 |
| new tests | | 8 |
| slow-tier tests | (mixed in) | 14 |

**Tier rule used.** Most GL pixel tests here take 0.07 to 0.3 s each, so they stay `fast`. If they
were all `slow`, the merge gate would lose almost every proof of what graph.py draws. A test is
`slow` only when the tests merged into it take over 1 s in total (from the inventory's timings)
or it is a property sweep.

## Layout

```
tests/graph/
  # the render graph (graph.py): one file per group of spec outcomes
  test_save_and_load.py            7  to_json / read_graph round trips, every kind      (1)       [2 slow]
  test_unreadable_sections.py      2  GraphError with a reason, nothing filled in        (2)
  test_refused_wires.py            8  dropped wire + note, rest stands; one-wire ports;  (3, 5, 28)
                                      look-backs and placements
  test_wire_types.py               3  mask/field promotion; picture refused from mask,   (4)
                                      field, stack, depth
  test_loops.py                    5  loop refused pointing at a delay; delay loop legal (6)
  test_what_is_built.py            4  WYSIWYG reach; empty = outputs; unfed generators   (7, 14)   [1 new]
  test_windows_and_the_bus.py      4  own wire, else bus cable, else ground; BusCuts;    (8, 9)
                                      closed windows
  test_rebuilds_and_mutes.py       3  keyed on window count + Wiring; per-window mutes   (10)
  test_order_and_evaluate.py       3  dependency order, Graph.add raises, wire order     (11)
  test_switch.py                   4  only the pick is made; select is a lookup          (12)
  test_effects.py                  8  off reads through, held pool texture, missing      (13, 15)  [1 new]
                                      file, instances, slots
  test_knob_fields.py              6  field into a knob with depth; refusals; Wave look  (16)      [1 new] [1 slow]
  test_delay.py                    8  z^-1, nothing after nothing, rate, reset, cover    (17)
  test_resize.py                   4  own size once a frame, crop, filter                (18)
  test_mattes.py                   4  alpha/luma/chroma, key/soft/feather/invert, flip   (19)
  test_cuts.py                     6  passes where the mask passes, clear elsewhere,     (19)
                                      untouched with no mask
  test_segment.py                  7  fg whole until a matte; workers; motion mode       (20)
  test_hand_mask.py                5  fingertip polygon, no polygon without two hands    (21)
  test_keys.py                     4  one KeyNode for every consumer; keys written only  (22)      [1 new]
                                      when present
  test_scenes_and_composites.py    9  faces, solids before see-through, blends, hands    (23, 24)  [1 new]
                                      laid at an output
  test_shown_ends.py               2  one end per picture; direct or via a texture       (25)
  test_failures.py                 1  a failure costs only its own part                  (26)      [1 new]
  test_point_cloud.py              3  posed and copied as the shape; says why it's empty (27)
  test_signature_and_words.py      3  signature; GRAPH/OUTPUT words read off the wires   (29, 30)  [1 new]
  test_boundaries.py               2  render-stack imports only; MEDIA_CHANNELS          (31, 32)  [1 new]
  test_node_params.py              3  declare_* params come and go, write the ViewState  (12,17-21)
  test_frame_targets.py            2  sized textures reused, freed after a load          (12, 18)
  test_mask_thumbnails.py          2  thumbnails grey and the right way up; no output    (19, 20)
                                      pixel moved
  test_instances.py                4  acid.2 / ghost.2 are their own; decimal names      (1, 2, 3)
                                      refused
  # the GRAPH page editor: off-spec for this part (see below)
  test_editor_edits.py             5  edits land through the section, one undo step      [1 slow]
  test_editor_deletes.py           5  what a delete takes                                 [2 slow]
  test_editor_splice.py            8  drop on a cable splices, asks, or refuses           [1 slow]
  test_editor_picker_and_starters.py 4 picker, numbering, starters
  test_editor_routes.py            9  ROUTING and GRAPH are one table
  test_editor_canvas.py            7  ground wires, pad, far/near, fit_box, the head      [1 slow]
  test_editor_modulators.py        3  envelopes, sequencer lanes, banks
  test_editor_groups.py            9  group edits, membership, round trip, fold           [5 slow]
  test_editor_spawn.py             4  spawn, splice, wire as saved, save as patch         [1 slow]
```

## What each file proves

- **test_save_and_load**: every frame kind (scene, pattern, backdrop.N, delay, resize, echo,
  effects, slots, mattes, cuts, segments, switches, hands with `laid`) written by `to_json` reads back
  equal. The cut-out, mask and segment patches load, save and reload to an equal spec. An absent
  effect's wires survive a save. A grouped patch builds the same signature as its ungrouped twin.
- **test_unreadable_sections**: one parametrized table of wired-frame refusals. Each raises
  GraphError and no other exception. No message text is pinned. An unknown kind lands black with a
  note, and the file is kept as written.
- **test_refused_wires**: undeclared nodes, `frame`/`fx`, old ids (named by their new id),
  geometry outside the scene, ground outside an output, a ninth switch input, and a depth on a
  picture wire are each dropped with a note while the rest stands. Two wires into one port are both
  refused. scene.geometry keeps its order. A live frame refuses look-backs and placements, and
  `placements=True` still reads them.
- **test_wire_types**: a matte goes into any picture port through one shared MaskPicture, at the
  consumer's size by cover. A picture into a mask, knob, stack, depth or geometry port is refused,
  naming the converter.
- **test_loops**: a loop is refused through plain wires, an aux port, or a delay into itself, and
  the words name faces, backdrop or plain. A loop through a delay is legal and never samples its
  own target. The feedback starter's trail fades to clear.
- **test_what_is_built**: the empty frame is only the outputs, and an unwired Wiring raises. Reach
  runs back from the outputs, and a delay counts only once something reads it. Every kind of node
  that no wire reaches, or that nothing feeds, has no node and is dormant with "fed by nothing".
- **test_windows_and_the_bus**: `window_ports` takes the window's own wire, else the bus cable,
  else nothing. BusCuts round-trip. A wired window moves no other window's pixels.
  `wanted_windows` asks for the windows a section wires to.
- **test_rebuilds_and_mutes**: graph_key is the window count only. Mutes, toggles and crop values
  reuse the graph, and a new Wiring rebuilds it. A hands mute strips only the chain that one window
  alone reads.
- **test_order_and_evaluate**, **test_switch**, **test_effects**, **test_delay**,
  **test_resize**: the frame mechanics. Nodes run in dependency and wire order. Only the picked
  switch input is made. An off effect reads through with no pass. A shared effect runs once into a
  held texture. A delay shows last frame and shows nothing after a frame of nothing; its rate
  (frames, Hz, tempo) never stalls, a load resets it and a rebuild keeps it. A resize renders once a
  frame at its own size.
- **test_mattes**, **test_cuts**, **test_segment**, **test_hand_mask**: what masks pass, by
  pixels. Every consumer lands a mask the right way up. A cut with no mask, or with a mask that
  makes nothing, is its picture byte for byte. A segment shows the whole picture until a matte
  lands. A hand mask with fewer than two whole hands passes nothing and says why.
- **test_keys**, **test_scenes_and_composites**, **test_shown_ends**, **test_point_cloud**:
  - Keys: one KeyNode serves every consumer, and keys are written only when present.
  - Scenes and composites: blends are proven by pixels, and numbered backdrops keep their own alphas.
  - Shown ends: two windows of one picture share one end.
  - Point clouds: a missing cloud draws nothing, raises nothing and says why.
- **test_node_params**, **test_frame_targets**, **test_mask_thumbnails**, **test_instances**:
  spec gaps that readers found tests for. The node params are the `declare_*` params of switch,
  delay, resize, segment, matte and hand mask. Sized textures are not reallocated. Thumbnails move
  no output pixel. Numbered instances keep their own values and clocks. Each test is tagged with
  the nearest graph outcome.

### The editor files are off-spec

About 135 surviving tests (test_graph_edit, test_graph_groups, test_graph_seq, test_graph_head,
test_graph_fit, test_graph_far, test_graph_hot) prove the **GRAPH page editor** in graphview.py
and ui_graph.py. That covers routes from the canvas, splicing, groups, spawn and the head. The
graph spec has no outcome for the editor. Readers proposed them as `spec_missing` and pointed at
panel.7 to panel.17. These tests were assigned to the graph unit, and the validator only takes
spec ids, so the nine `test_editor_*.py` files tag each test with the nearest graph outcome:
mostly graph.3 (refused in words, nothing changed) and graph.30 (what GRAPH shows is read off the
wires). Read those tags as placeholders. **Recommendation:** when the suite is built, move these
nine files into `tests/panel/`, whose rebuild already has matching topics (test_routing_and_graph,
test_graph_refusals, test_picture_graph_edits, test_add_and_drop_nodes, test_groups,
test_spawn_and_take_over). Then re-tag them with panel outcomes.

## New tests (gaps filled)

| outcome | sev | new test |
|---|---|---|
| graph.14 | 2 | an unfed generator placed alone draws, and runs_unfed, Effect.generates, unfed and hungry agree (only implied before, through mattes and cuts) |
| graph.13 | 2 | effect clocks advance once a frame with two outputs (nothing held the "double speed" break) |
| graph.16 | 2 | a 13th field knob on one effect is refused |
| graph.22 | 2 | a key naming no node is dropped with a note |
| graph.23 | 2 | two scenes of one shape pose it once a frame, and the plain look adds no face pass |
| graph.26 | **3** | a raising face pass, hands, layer, delay write, end or output is recorded and the other output still draws. The only surviving proof was the cloud case |
| graph.29 | 1 | a rename keeps the signature (only "a change changes it" was held) |
| graph.32 | 1 | MEDIA_CHANNELS equals media's list, and channel.h is wireable |

No outcome is left under `gaps`. Thinnest after the rebuild: graph.9 (opening a window adds its
chain; held only by graph_key and wanted_windows) and graph.25 (two tests).

## Cuts, by reason (385 functions, 896 cases)

- **dead (162)**: tests whose fixtures went with the corpus cut (#533), or which no longer exist in
  their file. 37 come from `test_graph_legible.py` and 26 from `test_graph_areas.py`, which drew the
  GRAPH page over the party-trip corpus patch. Others: `test_graph_migrate::test_every_section_loads_as_a_wired_frame`
  (it ran over shipped presets that are gone), `test_graph_frame::test_a_mute_never_rebuilds` (no
  longer in its file).
- **detail (129)**: tests that pin internals: node names, `run_of`, TIMED/SOLID attributes, head
  chip order, the STARTERS list. Examples: `test_cloud_node::test_a_wired_cloud_is_the_scenes_first_geometry...`
  (node attributes; the draw tests hold the behaviour), `test_graph_hover::test_the_tint_switch_is_off_by_default...`,
  `test_graph_frame::test_the_hands_guide_is_its_layers_own...`.
- **history (66)**: the pre-/7 vocabulary and the migration ladder, which the spec lists as not an
  outcome of this part and which belongs to the library part. 17 come from `test_graph_migrate.py`
  and 14 from `test_graph_placement.py`. Examples: `test_graph_placement::test_both_keys_at_once_are_refused`,
  `test_effect_slots::test_two_migrated_copies_build_the_frame_the_slots_build`.
- **duplicate (23)**: the same rule proven elsewhere, for example
  `test_graph_cut::test_a_cut_must_be_declared` (same as the matte case, now one parametrized
  test) and `test_knob_fields::test_a_slot_reads_its_effects_knob_fields` (the first case of the
  hue-turn slot test).
- **insolvent (5)**: tests that only prove their own mocks. `test_graph_copy_paste::test_copy_then_paste_adds_a_slot...`
  stubs the handler it tests, and `test_graph_edit::test_a_lifted_drag_draws_its_lit_cable_border_and_join`
  asserts the mock's return value.

## Rewrites worth knowing about

- Many group, spawn and route tests load corpus patches that were deleted (party-noita,
  party-trip, lfo-breathe, delay-trails). They are rebuilt on `tests/built.py` patches or inline
  sections.
- The switch tests and several graph_json tests build through pre-/7 `wired_wiring` or `preset/5`
  docs. They now start from a wired frame.
- Assertions on exact sentences, schema strings (`hyperspace.loadable/13`), `G.SINKS`, pool counts
  and `_progs` are dropped in favour of the behaviour they stood for.
