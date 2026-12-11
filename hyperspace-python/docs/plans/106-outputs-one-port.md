# Plan 106 — an output takes one picture

**A plan and its build.** The owner's decision, made: an output takes one
picture and nothing else. Hands are geometry and a mappable input, not
something built into the program's output.

Every fact in §1 was checked against the code at `d3e10a9`.

## 1. What exists today

- **Four ports.** `graph.BUS_PORTS = ("image", "hands", "guide", "depth")`;
  `Output.INPUTS` and the `"output"` row of `WIRED_TAKES` say the same. All
  outputs has the four as inlets and as bus outlets; each window draws four
  bus cables (`graphview.build`), three of them dormant in a new patch.
- **The output composites.** `Output.settle` returns the end and the layer
  on `hands`; `Output.run` hands `Renderer._compose` the layer (plain over by
  `Ghost.composite`, else a `lay` closure: add, screen, depth-aware against
  the `depth` port's scene) and the guide. The blend is the hands entry's
  `laid` (`GraphSpec.laid`, `laid_on`, `Wiring.blend`, `_laid_of`).
- **A presenter window lays the hands itself.** `Handoff.hands`, `.guide`,
  `.alpha`, `.guide_alpha`, `.blend`; `Presenter._compose` steps 3 and 4. A
  depth-aware layer is laid plain over there (the depths stay in the
  renderer's context).
- **The per-window hands mute.** `Switches.hands`, param `output.N.hands`
  (`overlay.register_switches`: never persisted, learnable), launch key
  `hands` of `[[output.screens]]`; read by `Output._muted`,
  `Composite.muted` (`_Build._mute_hands`, DEBT `canvas-shares-hands-mute`),
  `Renderer._compose` (the poi's guide), `ui.output_shows`, `hands_words`.
- **Through.** `graphview.is_through`, `set_through`, `through_refusal`,
  `_drop_through`, `THROUGH_*`; `framewords.through_wires`;
  `graph.through_of`, `through_layer`, `_through_chain`; OUTPUT's
  "hands through the effects" tick. As wiring it is already a composite
  upstream of the effects, plus `ground → output.N.hands`.
- **The guide.** A layer holds its guide unless it splits it out
  (`HandsLayer.split`: always while its hands are also in a scene or an
  effect reads the layer; else while a live effect is downstream). A
  `hands.<n>.guide` wired beside a layer of the same hands is built as that
  layer (`_Build._make`), so it has no picture of its own: only an output's
  `guide` port can read a split-out guide.
- **Groups.** A folded group's node shows a pin per cable that crosses its
  boundary and its thumbnail; its side pane names it and lists its members
  as chips. Nothing shows a member's controls while folded.
- **A new patch** (`graphview.SCENE_CHAIN`) holds no hands. The factory
  frame (`framewords.FACTORY_SECTION`) lays `hands.1.layer` on
  `output.all.hands` and `.guide`.
- **The corpus.** 63 committed loadable patches and one doc asset wire the
  ports: 58 lay `hands.1.layer` on `output.all.hands` and `.guide`; 3
  (world-check) hold the hands in the scene with the layer on
  `output.all.guide`; 2 (hands-glass-only) a guide node on All outputs and a
  second hands layer on `output.2.hands`; 1 (through-one-output) a through
  window. None wires a `depth` port, none holds a bus cut, none names
  `output.N.hands` in a value, route, binding or send. 46 hands entries say
  `"laid": "over"`. `tests/golden/frames/frames.json`, the goldens'
  manifest, names the ports too; it is re-recorded (§6).
- **The picture mute leaves the hands.** With `output.N.picture` off a
  window shows its ground with the hands over (`Output.settle`).
- **Readers of "the run" off the wires.** `graph._through_missing`,
  `ui_fx`'s run, `graphview._frame_order`, `picture_now` / `set_picture`,
  `ui.shows_line`, and the scene and cut-out starters each read what feeds
  `output.all.image` back through its effects.

## 2. What it becomes

1. **`BUS_PORTS = ("image",)`.** `output.N` and `output.all` take `image`
   alone. A window shows its own `image` wire, else All outputs' by its one
   bus cable, else its ground.
2. **The output shows its end.** `Output` loses `hands`, `guide`, `depth`,
   `blend`, `settle`'s layer; `_compose` loses the hands, the guide and
   `lay`; `Handoff` loses `hands`, `guide`, `alpha`, `guide_alpha`, `blend`
   and `Presenter._compose` its steps 3 and 4. A presenter shows a finished
   frame, so depth-aware hands are depth-aware on every window.
3. **The guide is a picture.** `hands.<n>.guide` is always a `HandsGuide`.
   Beside a layer of the same hands it draws nothing and its picture is the
   guide that layer split out (None while the layer holds it); alone it
   draws the guide as today. A composite lays it by `Ghost.composite_guide`.
   The layer's split rule is unchanged.
4. **The blend is the composite's.** The hands entry's `laid`, `GraphSpec.
   laid` / `laid_on`, `Wiring.blend` / `laid_on` and `HandsLayer.laid` go. A
   layer is in the world when a depth composite lays it (`depth_laid`).
5. **The starter "hands over"** (`graphview.STARTERS`, `CABLE_STARTERS`), on
   a picture cable `src → dst`, one undo step:

   ```
   hands.<n> → hands.<n>.layer.hands        hands.<n> → hands.<n>.guide.hands
   src → composite.A.under                  hands.<n>.layer → composite.A.over
   scene.depth → composite.A.depth          (when the graph has a scene; blend depth)
   composite.A → composite.B.under          hands.<n>.guide → composite.B.over
   composite.B → dst
   ```

   `hands.<n>` is the first hands node with no layer, no guide and no wire
   out, else a new one. With no scene behind `src`, composite A is plain
   over and has no depth wire. The nodes land in one folded group, **hands
   over**. Composite B takes the cable's place: dropped on a cable that
   effects follow, those effects bend the hands and the guide alike. The
   guide is last in what the starter spawns, not last in the frame.
6. **A folded group's side pane shows its members' controls**: under its
   member chips, each member that has params gets its rows (`_param_rows`),
   a hands node the HANDS page's own block (`hands.panel` on, opacity,
   style, material, guide). Nothing new on the node itself.
7. **The mute goes.** `Switches.hands`, `output.N.hands`, the screens key,
   `Composite.mute_hands`, `_Build._mute_hands`, OUTPUT's hands tick and
   DEBT `canvas-shares-hands-mute`. The poi's guide goes on every window it
   is drawn for (its own `poi.guide` switch stays).
   **The picture mute mutes the window.** `output.N.picture` off shows the
   ground and nothing over it: the hands are in the picture now. A window
   that showed hands alone by that switch is wired for it instead (its own
   `image` from a hands-over group with nothing under). The tool says so
   for a screens entry with `picture = false`.
8. **The picture behind the overlay.** One helper, `graph.picture_behind`,
   walks a picture back through the composites that lay a hands layer or a
   guide over it; every reader of §1's last bullet reads All outputs' and
   a window's picture through it, so the FX page's run, OUTPUT's "shows",
   a picture pick and the scene starter treat the overlay as part of the
   output's end, not as the picture.
9. **Through goes as a feature.** The OUTPUT tick, `set_through`,
   `through_refusal`, `_drop_through`, `is_through`, `THROUGH_*`,
   `through_wires`, `through_of`, `through_layer`, `_through_chain`,
   `hands_words`, `layer_words`. Hands through the effects is the starter
   dropped on a cable before them.
10. **"The guide is never bent" becomes "the starter puts the guide last".**
   DECISIONS row 295 is rewritten; rows 277, 416, 436, 437 and 291 follow.

## 3. Migration (`tools/migration/outputports.py`)

`hyperspace.loadable/27`, `hyperspace.patch/17`, `hyperspace.bindings/16`.
The app refuses the older forms in words, as for every earlier bump.

**A loadable patch.** For All outputs and for each window a wire or a bus
cut names, the four old ports are resolved as `window_ports` did (own wire,
else the standing bus cable; `ground` is nothing). `(image, hands, guide,
depth)` becomes one picture:

- `hands` set: `composite.A` with the blend the layer was laid by (`laid`
  on its hands entry, through the slots, resizes and delays on the way;
  else over), `image → A.under`, `hands → A.over`, and `depth → A.depth`
  when the blend is depth.
- `guide` set: `composite.B`, over, the picture so far into `under` and the
  guide of the hands node the port named (`hands.<n>.guide`, with
  `hands.<n> → hands.<n>.guide.hands` added where missing) into `over`.
- The result goes into All outputs' `image`; a window whose four ports
  resolve as All outputs' keeps its bus cable; any other window gets its
  own `image` wire (`ground` when it showed nothing and All outputs shows
  something). One overlay is made per distinct `(image, hands, guide,
  depth)`, so windows that showed the same share it.
- Every wire into an output's `hands`, `guide` or `depth` is dropped, every
  bus cut on those ports, and every `laid`.
- The new composites, with the layer, the guide and their hands node where
  nothing else reads them and no group holds them, are one folded group
  **hands overlay**; laid out to the left of the node they feed when the file
  has a layout.

- A layer left reaching nothing (the world-check files: the hands in the
  scene, the layer wired only to carry the guide) loses its `hands` wire.
- A hands entry laid `depth` whose layer a composite already lays keeps
  its look by that composite's blend turned to depth where it was over,
  said in the tool's notes.

**A patch.** Its nodes hold no output; a hands entry's `laid` is dropped,
and an outlet whose `was` names an output's `hands`, `guide` or `depth`
(`patches.lift`) is pointed at that output's `image`.
A patch whose hands entry said a blend other than over says so in the
tool's notes: the blend is its composite's now.

**`output.N.hands`.** A bindings row, a route, a device's send or a macro
sub naming it is dropped and said (the pattern of `handmaskids`): the
switch is per machine and the overlay is per patch, so no row can be
pointed at "the equivalent" from a file that holds no graph. The screens
key `hands` is removed from `config.toml` as text; the app refuses a config
that still holds it, in words.

**The picture.** The tool's existing check (the lifted file and the app's
resave draw the same) runs on files that are both new. That the new wiring
draws what the old output drew is measured once, in this build, while both
paths exist (§5 step 1), and re-proved on the Mac by the goldens (§6).

## 4. A presenter window

Today a presenter window is handed the frame, the layer and the guide and
blends the two over the frame in its own context. After, the composite has
laid them in the renderer's context and the presenter draws one texture.

- **Same picture?** Plain over, add and screen: the same blend, done at the
  frame's size before the fit rather than after it; where the window is not
  the frame's size the two differ by resampling only. Depth-aware: a
  presenter laid it plain over; now it is depth-aware. That is a change and
  the intended one.
- **Cost.** `Composite.paint` paints its `under` into its consumer's
  framebuffer and lays `over` there, so the overlay adds no full-frame pass:
  two blended quads at the frame's size in the renderer's context, where the
  presenter drew two at the window's. A window that took its picture direct
  (`Shown`'s direct paint) still does.
- **Not measurable here.** A cloud session draws with software GL. Frame
  time on the rig is a hand check (§6).

## 5. Steps

Each leaves the fast tier green (`uv run pytest -q` from
`hyperspace-python/`) and `python3 tools/prose_audit.py check` clean.

1. **The graph can say the overlay.** `HandsGuide` as a picture beside its
   layer; a composite lays a guide by `composite_guide`; the run and an
   end's `chained` look through a composite's `under`. *Proves it:* new
   tests in `tests/graph/` — a guide into a composite's `over` beside its
   layer draws the split-out guide once, and nothing while the layer holds
   it; and a measurement, reported in the PR, of the factory frame drawn by
   the old ports against the same frame drawn by the overlay wiring, with
   hands present, direct and through a presenter's hand-off.
2. **The starter and the folded group's controls.** `render_starter`'s
   `hands` branch, the group, `_group_side`'s controls. *Proves it:* tests
   beside the feedback starter's (one undo step, the wires, the group, the
   refusals, the hands node it picks) and a panel test that the folded
   group's pane holds `hands.<n>.on`, `.alpha` and `.guide`, inside the
   pane at `SIDE_MIN` (`tests/panel/test_pane_fit.py`).
3. **The migration, the corpus and the ports, together.** The factory
   frame and the test helpers cannot move while through and the mute still
   read the old ports, so this is one step: `outputports.py`, the three
   schema bumps, the ladder rungs, `machine` and `bindings`; the committed
   corpus, the factory frame, `tools/set_hands_look.py`,
   `tools/drive_world_check.py`, `tools/outputs_shots.py`,
   `tools/golden_frames.py`, `tools/param_surface.py` and the test helpers
   (`wiredframe`, `frame_runs`, `built`); then §2 items 1, 2, 4, 7, 8, 9
   (`app._slots`, `ui._output_blocks`, `set_seen_through`, the signature,
   `DEPTH_TAKES`, the guide-port refusal among them). The tests that drove
   the mute or through are rewritten to the wiring or deleted with what
   they proved. *Proves it:* `tests/library/test_output_ports_lifted.py` — each corpus
   pattern of §1 as an old document, lifted, loaded end to end, idempotent;
   bus cuts; a window that differed; a `/26` file, a `/16` patch, a `/15`
   table and a config with the key each refused in words; `read_graph` refuses a wire into `output.1.hands` in words;
   a new patch's view has one bus cable per window; `Handoff` has no hands;
   the fast tier.
4. **Docs.** ARCHITECTURE (the component table, the node list, the frame
   table, the bus, the mutes, the canvas), DECISIONS (a row for this
   decision; the rows on the outputs' switches, the hands' `laid`, the
   presenter's hand-off, the mutes, the bus and the guide rewritten), DEBT (the entry removed),
   `plans/README.md`. In the same commits as the code where the code moves;
   this step is the sweep for what is left.
5. **Look at it.** `drive-the-app`: a new patch's canvas, hands in the
   scene, the starter unfolded and folded.

## 6. Hand checks on the Mac

- `tools/golden_frames.py`: the rig's states are the window's picture mute
  on and off (`scene+hands`, `none`), named as two of the old eight were;
  the goldens are re-recorded (the slow tier's golden test fails on the Mac
  until they are). Before recording, `tools/golden_frames.py` with no flag
  diffs those sixteen frames against the old goldens: a fixture's
  `scene+hands` frame on a frame-size window should not move a byte.
- Frame time with the overlay on two windows (one direct, one presenter),
  hands present, against `main`.
- Depth-aware hands on the second window: behind the shape where they
  should be.
- `tools/migrate_library.py` on the real library, dry run, then `--apply`;
  a patch that used through; a patch saved with a bus cut on `hands`.
- The glass: a window that showed hands alone (its own `image` wire from a
  hands-only overlay) still does.

The branch removes fields from live `Switches`, `Handoff` and `Output`
objects and adds `HandsGuide.beside`: **restart**, not a hot reload.

## 7. Open points

- `output.N.picture` off no longer leaves the hands on the glass (§2 item
  7). It follows from the decision; it is listed because a rig set up that
  way changes at the next launch.

- A learned desk button on `output.N.hands` is dropped, said by the tool.
  The nearest thing is `hands.<n>.on`, which is the patch's and mutes the
  hands on every window.
- The poi's guide loses its per-window mute with the hands'.

## 8. The boards and the built canvas

The owner's seven design boards ([`boards.html`](assets/106-outputs-one-port/boards.html),
rendered below) are **mockups of the target**, drawn before the build. Beside
boards 2 to 5 is the real canvas, captured from the app by
`tools/app_driver.py` in a cloud session (software GL, no tracker, one
window): a screenshot, to compare with its board.

| Board (mockup) | Built (screenshot) |
|---|---|
| ![board 1](assets/106-outputs-one-port/board-1.png) | — (what the branch removes) |
| ![board 2](assets/106-outputs-one-port/board-2.png) | ![a new patch](assets/106-outputs-one-port/built-new-patch.png) |
| ![board 3](assets/106-outputs-one-port/board-3.png) | ![hands in the scene](assets/106-outputs-one-port/built-hands-in-scene.png) |
| ![board 4](assets/106-outputs-one-port/board-4.png) | ![the overlay, unfolded](assets/106-outputs-one-port/built-overlay-unfolded.png) |
| ![board 5](assets/106-outputs-one-port/board-5.png) | ![the overlay, folded](assets/106-outputs-one-port/built-overlay-folded.png) |
| ![board 6](assets/106-outputs-one-port/board-6.png) | — (a wire from before the group into that window's `image`; not captured: one window here) |
| ![board 7](assets/106-outputs-one-port/board-7.png) | — |

Where the build differs from the boards:

- **Board 5** shows on, alpha and guide on the folded node itself. Built,
  they are on the folded group's side pane (select the node): a folded
  group's node shows pins and a thumbnail, and the pane is where a node's
  controls are. Putting controls on a folded node is a change to every
  group, not asked for here.
- **Board 5's pins** read `picture` and `depth`; built, a folded group names
  a pin by the member port it is (`Composite 1 under`, `Composite 1 depth`).
- **Board 4** calls the starter "hands over this picture"; the menu item is
  **hands over**, under the cable's starters. The group is **hands overlay**
  as drawn.
- **Board 4's note** says the guide is never bent by an effect. That holds
  for what the starter spawns; an effect wired after the group bends it
  (§2 item 5, and board 7's "you could wire an effect after it by hand").

