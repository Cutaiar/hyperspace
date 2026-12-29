# Plan 107 — the hands as plain nodes

**A plan, not built.** The owner's decision (2026-12-11): the hand system is
reworked for cleanliness and consistency. Hands laid over a picture are drawn
by an ordinary scene; the hands layer goes; depth-aware laying of the hands
goes with it (hands that pass behind the shape are hands in the scene). The
compact hands control block stays. The grip stays where it is.

The facts in §1 come from three read-throughs of the code at `ee0f69f`; the
line numbers are a starting point and each is to be checked against the code
before it is relied on. Where this plan and the code disagree, the code is
right and the plan is fixed in the same change.

## 1. What exists today

### 1.1 Already in the pattern (leave alone)

- The tracker is a registered device (`hands/device.py`) that feeds the
  router; hand Learn and gates go through the routing table.
- A hands node is an id-rule node, `hands.<n>`, its look in `hands.<n>.*`
  over a `GhostState` in the node store, saved in the patch.
- Hands reach a scene only by a wire; a second scene re-projects them
  (`Settled.through`).
- Hands over a picture is ordinary composites in a folded group, spawned by
  the **hands over** starter (`graphview._hands_starter`,
  `framewords.FACTORY_SECTION`, `HANDS_GROUP`).

### 1.2 Holdovers

**A. The layer and the guide read their neighbours.**

- `HandsLayer.split` and `_Build._split`: whether the layer holds its guide
  depends on a live effect downstream or the same hands being in a scene.
- `HandsGuide.beside`, set in `_Build._make` by looking up the sibling
  `hands.<n>.layer` by name: beside a layer the guide draws nothing and
  shows that layer's `guide_tex`.
- `depth_laid` / `layers_behind`: the layer's camera is the reference eye,
  or the scene's when a depth composite downstream lays it.
- `set_seen_through`: with no scene drawing the hands, their settle camera
  is taken from a depth composite's `depth` input.
- `hands.<n>.alpha` is the hands node's param but is the opacity the layer
  and the guide are laid at (`Ghost._lay`); at 0 `Ghost.poses` also hides
  the in-scene hands.
- "Guide on" is said twice: a guide node wired, and `hands.<n>.guide` not
  off. `hands.<n>.tethers` likewise decides what the guide node draws.
- Functions that recognise "a composite whose `over` is a hands layer or
  guide" by kind: `graph.overlays`, `picture_behind`, `run_back`,
  `_lays_hands`, `_run_of`, `_through_chain`, `hands_words`,
  `in_scene_hands`; `graphview.picture_port`, `picture_now`, `set_picture`.
  They do not agree (`overlays` sees through slots only, `_lays_hands`
  through a key too; `_through_chain` knows no guide; `hands_words` matches
  only `scene.geometry`, missing `scene.2`, `geometry.2` and instancing).
- `read_graph` declares a `hands.<n>` from a layer or guide wire's name and
  requires the hands node the layer is named after; `param_prefix` and
  `graphview.param_ids` give a layer and guide their hands node's params;
  `_RANKS`, `_sig_what` and the root ordering special-case them;
  `render.thumb_source` searches for the first layer.
- The composite lay is written twice: `HandsLayer.lay` / `HandsGuide.lay`
  through `Ghost.composite` (`COMPOSITE_FS`), and `Renderer.lay`
  (`LAYER_FS`).

**B. The hands node reaches the tracker by a side door.**

- `app.py` sets `renderer.hands_source = device_reg.adapter("hands")` (the
  first hands adapter); `Ghost` and the world read `HandsIO.skeleton`,
  `.cfg["mode"]`, `.box`, `.units`, `.outside` off it. A cloud node names
  its device (`{"kind": "cloud", "device": <role>}`).
- One tracker is assumed: `devices.make` refuses a second; `placements`
  gives every `hands.<n>` one pose; `world.PALM_IDS` is a fixed pair.
- `placements` and `palms_in_world` each rebuild `ghost.calibration` every
  frame in `app.py`; `room.MODES` duplicates `ghost.MODES`; the room's
  levelling reaches the room lanes but not `ghost.basis`.
- `hands.mirror` is declared and held by `ghost.py` (`RoomSetting`) and
  copied into every `GhostState.mirror`, though it is the tracker's.

**C. The panel.**

- `ui_graph` shows the whole tracker page when `hands.1` is selected
  (`wired_hands_name(1)`); that page draws every hands node's block.
  `hands.2` gets generic rows.
- `hands.mirror` has a row only in `ghost_node`'s "more" popup, which opens
  only while a hands node is on.
- Solid or lines is a `draw` field on the hands entry, set from the node
  menu; it is not a param.
- Two patterns for a hands node id: `panel._HANDS_ON`,
  `ui_graph.HANDS_NODE_ID`.

**D. Leftovers.**

- No references: `ghost.CapsuleHands`, `ghost.eye_of`. Tools and tests
  only: `Ghost.draw`, `Ghost.layer(settled=False)`, `HandsIO.out`'s direct
  port (`_send`, `_close_port`).
- Hot-reload `getattr` rebuilds in `hands/core.py` (dance, grab, room
  lanes, `save_ranges`, `_finish_calibration`) and `hands/device.py`.
- `cfg["hands"]`, folded from the first hands entry by `config.py`, read
  once by `app._hand_settings`; `calibration` and `tape` resolved twice.
- The hands nodes' params group is named `ghost` (`ghost.GROUP`).
- `frame.stats` keys `layer`, `split_guide`, `in_scene`: written by nodes,
  read only by tests and `tools/golden_frames.py`.
- Stale words: `ghost.py`'s tip "over the render, after every effect" and
  the `Ghost` docstring's "onto each output"; `outputs.py`'s `u_k` comment;
  `Effect.ghost`'s docstring; `hands/panel.py`'s header (a library strip
  that `library.NO_PRESETS` never draws; "every control is a registry
  param"; no Material); `hands/__init__.py` on `out`; `[hands]` wording in
  `device.py`, `tape.py`, `app.py`, `core.py`; ARCHITECTURE's
  `ghost.shared_camera`.
- DECISIONS: the rows "The hands show on the main projection by default"
  and "`hands.<n>.on` says … each output's hands tick" describe a switch
  that is gone; the row naming `ghost.2.*` duplicates the one after it; the
  three-places row still allows "the old `[hands]` table", which another
  row refuses.

## 2. The target

1. **A hands node is geometry and nothing else.** Its params are `on`,
   `style`, `material` and `draw` (solid or lines). It names its tracker.
2. **Hands over a picture is hands in a scene of their own.** The starter
   spawns `hands.<n> → scene.<k>.geometry` with no camera wired (a scene
   with none is seen through `DEFAULT_CAMERA`, which is the reference eye
   bit for bit: the hands keep their size and place on screen whatever the
   patch's camera does), and `scene.<k> → composite.A.over`
   with the picture into `under`. There is no `hands.<n>.layer` kind and no
   depth cable in the group; `depth` stays a composite blend for any other
   picture.
3. **The guide is a node of its own.** `hands.<n>.guide` takes the hands
   and always draws itself; it reads no sibling and no wiring. Its params
   are its own: whether it shows values, the tethers, its opacity.
4. **Opacity is the composite's.** A composite gains an over opacity
   (`composite.<n>.over_alpha`, beside `under_alpha`); the hands'
   opacity is that of the composite that lays them. `hands.<n>.alpha` goes.
5. **Nothing recognises the overlay by kind.** OUTPUT's picture chooser,
   `hands_words`, the FX page and the build's run find the picture behind
   the hands by the **hands overlay** group's `under` cable, not by what
   kind feeds `over` (the build is handed the group's composites:
   `Wiring.overlays`).
6. **The tracker is a source the hands node names**, as a cloud names its
   device; with one tracker the default needs no choosing. The calibration
   has one owner. `hands.mirror` is the tracker's.
7. **Selecting a hands node shows that node.** The tracker page is the
   tracker device node's. Mirror has a row on the tracker page.

## 3. Work, in order

Each step is its own commit (or few), green on the fast tier, `ruff`,
`tools/prose_audit.py check` and `tools/panel_reach.py check` before the
next. Steps 1 and 5–6 move no saved file. Steps 2–4 share one schema bump.

### Step 1 — tidy up (no behaviour, no saved file)

- Delete what §1.2 D lists as unreferenced, after confirming by search;
  move tools and tests off `Ghost.draw` / `layer(settled=False)` /
  `HandsIO.out` if that is small, else leave those and say so.
- Delete the hot-reload rebuilds (a restart is already required after a
  hands change; confirm against `hotreload.py` first).
- Fix the stale words and the four DECISIONS rows; ARCHITECTURE's
  `ghost.shared_camera`.
- One pattern for a hands node id.
- Make the kind-recognisers agree until step 3 removes them, only where a
  test can show the disagreement; otherwise leave them for step 3.

### Step 2 — the guide draws itself, with its own params

- `HandsGuide` always draws (`Ghost.layer(hands=False)`'s path, through the
  camera wired to it or the reference eye); `beside`, `guide_tex`,
  `HandsLayer.split`, `_Build._split`, `split_guide` go.
- Guide params move to the guide node: `hands.<n>.guide.show` (the old
  `hands.<n>.guide` enum's choices), `hands.<n>.guide.tethers`. Routes and
  bindings on the old ids are renamed by the migration.
- Measure before and after: frame time with the overlay on one and two
  windows at the rig's sizes (software GL here for a relative number; the
  Mac number is a hand check).

### Step 3 — the layer becomes a scene

- The starter (`_hands_starter`) and `FACTORY_SECTION` spawn the wiring in
  §2.2. A scene laid on `over` already clears to see-through; confirm, and
  confirm a camera-less scene's `DEFAULT_CAMERA` against the layer's
  reference eye (if equal, the starter spawns no camera node).
- Composite `over_alpha`; `hands.<n>.alpha` removed; `Ghost.poses` no
  longer keyed on alpha.
- Remove `HandsLayer`, `LayerAt`, `depth_laid`, `layers_behind`,
  `set_seen_through`'s depth fallback, `Ghost.composite` / `_lay` /
  `COMPOSITE_FS` where only the layer used them, the layer's own MSAA
  target, and every recogniser in §1.2 A. `picture_port` / `picture_now` /
  `set_picture` / `hands_words` go by the group.
- `read_graph` refuses a `hands.<n>.layer` in words naming
  `tools/migrate_library.py`.
- Picture parity, measured on fixtures before the old path is deleted:
  hands alone over black, over a scene, with each style and material, with
  and without the guide. Expected differences to record, not hide: edge
  smoothing (the layer's own sample count against the scene's), and
  overlapping see-through parts of one hand (the layer overwrote; a scene
  blends). If a style looks wrong for the second reason, say so to the
  owner with the two frames side by side before going on.

### Step 4 — migration and the corpus

- `tools/migration/`: a new step after `outputports`:
  `hands.<n>.layer` → a scene (and camera) feeding the same `over`;
  a composite with blend `depth` whose `over` was a hands layer → `over`,
  its `depth` wire dropped, with a note saying the hands now sit in front
  and how to get them behind the shape; `hands.<n>.alpha` → the laying
  composite's `over_alpha` (several composites: each; none: dropped with a
  note); guide params and routes/bindings renamed; a split-out guide's
  wiring unchanged.
- Schema bumps for loadable, patch and bindings as each is touched; the app
  refuses the older forms in words.
- Migrate the committed corpus with writers that keep each file's
  formatting; `tools/set_hands_look.py`, `tools/golden_frames.py`,
  `tools/outputs_shots.py` follow.

### Step 5 — the tracker as a named source

- A hands entry may carry `"device": <role>`; absent, the one hands device.
  The renderer takes the tracker per hands node from the registry by role;
  `renderer.hands_source` and `hands_router` as renderer-wide fields go.
- One owner for the calibration (built when the room or the mode changes,
  not per frame in `app.py`); one `MODES`; decide by reading whether the
  levelling should reach `ghost.basis` — if it changes where the hands are
  drawn, stop and ask the owner with the two pictures.
- `hands.mirror` declared by the hands package's params, read by the ghost.
- A second tracker stays refused; this step removes what would stop it, it
  does not add it.
- `cfg["hands"]`: the device's entry is read where it is used; the folded
  copy goes.

### Step 6 — the panel

- A selected hands node shows `ghost_node` for that node (the block stays
  hand-built: it hides controls while off, greys tethers, shows the mode
  and build error, fits two lines). The tracker page shows on the tracker
  device node only.
- `hands.mirror` gets a row on the tracker page.
- `draw` becomes the param `hands.<n>.draw`, a row in the block; the menu
  item goes; the entry's `draw` field is migrated in step 4's step.
- The params group `ghost` is renamed `hands.node` (or what the id rule's
  groups use; follow the neighbours) if no saved file names the group; if
  one does, leave it and record it in DEBT.

### Docs, in the same change as each step

ARCHITECTURE (the graph's kinds, the hands section, GRAPH and OUTPUT
rows), DECISIONS (new rows for §2.1–2.7; the layer, alpha, depth-aware and
guide rows rewritten), DEBT (`tidy-guide-cable-crosses` re-read against the
new group; anything left undone gets an entry), `docs/plans/README.md`.

## 4. Checks

- Fast tier, slow tier, `ruff check .`, the type ratchet,
  `tools/prose_audit.py check` (never raise the baseline),
  `tools/panel_reach.py check` (never raise it).
- `drive-the-app`: a new patch; hands in the scene; the starter unfolded
  and folded; a migrated patch that had a depth-laid layer.
- An independent review of the full diff against REVIEW.md before the PR.

## 5. Hand checks on the Mac (the owner's)

- Re-record the goldens that move; every moved frame looked at.
- Frame time with the overlay on two windows against `main`.
- `tools/migrate_library.py` dry run, then `--apply`, on the real library,
  including a patch whose hands were laid depth-aware.
- The hands over a picture at the rig: size and place on screen as before.

## 6. What the owner will notice

- Hands laid over a picture always sit in front; to pass behind the shape
  they go in the scene.
- The hands' opacity is on the composite that lays them (the folded
  group's pane still shows it).
- The guide has its own controls.
- Clicking any hands node shows that node; the tracker's page is on the
  tracker.

## 7. Stop and ask

A choice these points do not settle, that changes what the owner sees or
what a saved file means, is put to the owner with a concrete recommendation
before it is built. Known candidates: a style whose see-through parts read
wrong when blended in a scene (step 3); the levelling reaching the drawn
hands (step 5).

## 8. Build record

Built on `claude/hands-as-plain-nodes`, one commit (or a few) per step of
§3, each green on the fast tier, `ruff check .`,
`tools/prose_audit.py check`, `tools/panel_reach.py check` and the type
ratchet before the next. Baseline before step 1: fast tier 5845 passed,
3 skipped (191 s, four workers, software GL).

### Step 1 — tidy up

- Deleted `ghost.CapsuleHands` and `ghost.eye_of` (no reference left in
  code, tests or tools).
- `Ghost.draw` and `Ghost.layer` stay for this step: the tests' hand mask
  (`tests/support/ghost.py`) and `tools/hands_tape.py` draw through them,
  and step 3 removes the layer they draw. `HandsIO.out` stays: it is the
  instrument's documented injection point (`hands/__init__.py`), and the
  tools that drive the hands without a host (`tools/control_shots.py`)
  and the instrument's own tests use it; moving them is not small.
- The hot-reload rebuilds in `hands/core.py` (`_grabs`, `_rooms`,
  `_layout`, the dance's, the box's, `save_ranges`' and
  `_finish_calibration`'s `getattr`s) and `hands/device.py` are gone:
  `hotreload.py`'s contract is that a changed `__init__` does not re-run
  on a live object and its new attributes wait for a restart, so a
  rebuild in a method only served objects made before those attributes
  existed. `HandsIO.on_tape` keeps its duck test: a reload re-classes
  the tape, so `isinstance` would fail on the live one.
- Stale words fixed: `hands.<n>.on`'s tip, the `Ghost` docstring,
  `outputs.PRESENT_FS`' `u_k`, `Effect.ghost`, `hands/panel.py`'s header
  (no library strip, what is and is not a param, Material),
  `hands/__init__.py` on `out`, the `[hands]` table in `device.py`,
  `tape.py` and `app.py` (`core.py` held none); ARCHITECTURE's
  `ghost.shared_camera` (now `through_eye`) and its `skin_prims` and
  `eye_of`.
- DECISIONS: the duplicate `ghost.2.*` row and "the hands show on the
  main projection by default" removed; `hands.<n>.on`'s row says where
  the hands show is the wiring; the three-places row no longer allows
  the `[hands]` table.
- One pattern for a hands node id: `hands.panel.HANDS_NODE`, which
  `ui_graph` reads (a pattern in `view` would count as a new reach of the
  engine in `tools/panel_reach.py`).
- The kind-recognisers are left as they are for step 3, which removes
  them; no test showed a disagreement worth a fix first.

### Step 2 — the guide draws itself, with its own params

- `HandsGuide` always draws (`Ghost.draw_guide`, which `Ghost.guided`
  feeds the marks and tethers): through the camera wired into a new
  `hands.<n>.guide.camera` port, else the reference eye (`Settled.layer`).
  `beside`, `HandsLayer.split` / `split_guide` / `downstream` /
  `guide_image`, `_Build._split`, `Ghost.layer`'s `split_guide` and
  `hands` arguments and the `split_guide` stat are gone. A layer never
  draws the guide.
- The guide's params are `hands.<n>.guide.show` and
  `hands.<n>.guide.tethers` (group `guide`) over a `ghost.GuideState`
  stored under `hands.<n>.guide`, a node kind of its own in
  `params.NODE_PARAMS`; the guide node reads it as any id-rule node
  reads its state (`Frame.state`). They are settings, so they have no
  canvas port: the guide has a small hand-built block
  (`hands.panel.guide_node`) on its side pane and a folded group's.
- **Differs from §2.3:** the guide has no opacity param of its own. It
  is laid at its hands node's `hands.<n>.alpha` until step 3, then by its
  composite's `over_alpha` (§2.4): one place for an opacity, not two.
- The migration step `tools/migration/handsnodes.py` starts here,
  `hyperspace.loadable/28` and `hyperspace.patch/18`. `bindings.json` is
  not bumped: it keeps the meta controller's rows only, and no hands
  node's or guide's param is one. A guide alone beside hands drawn in a
  scene was seen through that scene's camera (the hands' settle camera);
  the step wires that camera into the guide's `camera` so the marks stay
  on the hands (the three world-check fixtures, `hands-glass-only`,
  `segment-motion`). A guide value whose graph holds no guide of those
  hands is dropped and said (`cloud-test`'s `hands.1.guide: 0`).
- The corpus was lifted from the branch's base by a scratch writer that
  re-renders each file in its own formatting (whole-file styles where one
  reproduces the file exactly, else only the top-level keys that changed,
  each in the style its old value was written in).
- Frame time, the factory overlay with two synthetic hands, software GL
  (Mesa llvmpipe, four cores), median of 30 frames after 5 warm-up, a
  relative number only:

  | | before | after |
  |---|---|---|
  | 1920×1080, guide beside, one window | 48.1 ms | 73.2 ms |
  | 1920×1080, guide beside, two windows | 58.9 ms | 85.7 ms |
  | 1920×1080, guide off, one window | 48.5 ms | 40.8 ms |
  | 1920×1080, guide off, two windows | 57.7 ms | 49.1 ms |
  | 1280×720, guide beside, one window | 30.7 ms | 42.0 ms |
  | 1280×720, guide beside, two windows | 40.9 ms | 46.3 ms |

  With the guide on it is now a picture of its own — a second
  multisampled target cleared, drawn (the hands' depth first, for
  HANDS) and resolved — where before the layer held it whenever no
  effect followed; software GL pays for full-frame passes far more than
  the Mac's GPU, so the rig's number is a hand check (§5).

### Steps 3 and 4 — the layer becomes a scene; migration and the corpus

Built as one commit: the rung, the corpus and the tests that read the
corpus cannot be green apart from the code that reads `/28`.

- The factory frame and the hands-over starter lay `hands.1 → scene.2`,
  `scene.2 → composite.1.over` and the guide by `composite.2`, both
  composites at `over_alpha` 0.5 (`framewords.HANDS_ALPHA`), no camera
  node (§2.2 as corrected above). `HandsLayer`, `LayerAt`, the `layer`
  kind, `wired_layer_name`, `depth_laid`, `layers_behind`, `_lays_hands`,
  `_through_chain`, `Ghost.layer` / `draw` / `tex` / `depth` /
  `composite` / `composite_guide` / `_lay`, the layer's own MSAA target
  and `GhostState.alpha` are gone; `read_graph` refuses `hands.<n>.layer`
  and a `layer` entry in words (`graph.LAYER_GONE`).
- **Differs from §3 step 3:** `ghost.COMPOSITE_FS` stays: the poi's guide
  (`poi_guide.py`) lays itself with it.
- **Differs from §2.5:** the build's run (`Graph.run`, what `frame.fx_on`
  and the chain count read) is seen through the overlay too, by the group:
  the renderer reads the loaded patch's hands overlay composites each
  frame (`Renderer.overlays_of`) into `Wiring.overlays`. Ungrouped, the
  composites are pictures like any other, on every page and in the run.
- The render stat `layer` (and `in_scene`) is one stat, `hands`: the
  hands drew in some scene.
- `tools/migration/handsnodes.py` (the same `/28` rung as step 2): a
  layer → `scene.<k>` (k past every scene the section names, never the
  first: a patch's lands in a graph that has its own) with its entry, its
  wires, keys, layout ids and group members renamed; a depth composite
  laying it → over, its depth wire dropped and said; `hands.<n>.alpha` →
  each laying composite's `over_alpha` (value, a route's or row's id, one
  per composite in a list of ids; nothing laying the hands: dropped and
  said; 0: `hands.<n>.on` false, as 0 hid them in the scene too); laid
  hands with no saved alpha take the show's 0.5. The corpus was lifted
  again from the base by the same scratch writer.
- Picture parity, measured before the layer path was deleted: the
  factory overlay drawn both ways (layer, and hands in `scene.2` laid
  over), 480×320, over black and over the scene, every style with PLAIN
  and HANDS / BONES with every material, guide off and beside. With the
  rig's four frame samples every style and material is byte-identical
  except **GLASS**, whose inner surfaces now blend over one another
  where the layer overwrote them (about 4,200 px of 5,700 differ over
  black, max 128 of 255). With no frame samples the edges differ too (the
  layer had its own 4× MSAA; max 153). The guide rows differed only by the
  guide's opacity, which that measurement's guide ignored (2,729 px, the
  guide's marks); the guide's own draw is step 2's, unchanged. GLASS
  reads more like glass, not wrong, so it is a hand check (§5), not a
  stop: [layer against scene, GLASS](assets/107-hands-as-plain-nodes/glass-layer-vs-scene.png).

### Step 5 — the tracker as a named source

- A hands entry may carry `"device": <role>`; none, the one hands device.
  The renderer finds a node's tracker by that role each time it hands the
  node its `Ghost` (`Renderer.hands_tracker`, `Wiring.device_of`,
  `DeviceRegistry.hands_tracker`); `Renderer.hands_source` is gone, and an
  offscreen render or a tool hands it one tracker as `ghost.OneTracker`.
- **Differs from §3 step 5:** `Renderer.hands_router` stays. It is the
  deck's routing table the guides light, one per renderer because one per
  deck; nothing about it is per hands node.
- The calibration's one owner is the tracker: `ghost.fitted` fits the
  basis and `calibration` once and keeps the fit on the tracker until the
  mode, the mirror, the box or the units change; `Ghost.calibrated` and
  the two per-frame fits in `app.py` (the world's palms, the hands'
  placement) are gone.
- One `MODES`: `hands.room.MODES`; `ghost.basis` imports it where it is
  called, so a module that imports the ghost (the registry, routing) pulls
  in no part of the instrument. The contracts' wall lists the one new
  crossing, `ghost` → `hands.room` (`MODES`, `declare_mirror`).
- `hands.mirror` and its `RoomSetting` are the hands package's
  (`hands.room`); the ghost's states still follow it.
- `cfg["hands"]` is gone: `config.hands_entry` reads the first hands
  device's entry, whose paths the device list already resolved, and the
  config's own second resolution of `calibration` and `tape` went with the
  fold. An older `[hands]` section is still refused whole.
- **The levelling** (`hands.json`'s `room.level`, the stage → room
  rotation the room lanes read) does not reach `ghost.basis`: applied, it
  would turn the drawn hands by the rig's levelling, a change of where the
  hands are drawn. Left as it is and put to the owner (§7).

### Step 6 — the panel

- Selecting any hands node shows `ghost_node` for that node (it showed
  the whole tracker page for `hands.1`); a hands node and its guide have no
  **open on hands** chip. The HANDS page is the tracker device node's and
  draws no hands node's block.
- `hands.mirror` has a row on the tracker page, after the status. The
  block's "more ▸" popup held only the mirror and the notes, so it is now
  "! more ▸", shown only while the node has a note.
- Solid or lines is the param `hands.<n>.draw` (SOLID, LINES; a setting,
  not modulatable), a combo in the block after material; the render node
  menu's "draw solid / lines" items and the entry's `draw` are gone. The
  `/28` rung moves an entry's `draw` to the value (lines: 1), said; the
  app refuses the key in words (`graph.DRAW_IS_A_PARAM`). The graph line
  no longer says "as lines": the words are read off the wiring, and the
  draw is now a value.
- The params group `ghost` is `hands.node`: no committed file names the
  group (a Mac hand check: the owner's library, §5).

### §4 pictures (the real app, driven headless; software GL)

A hands tape (`tests/fixtures/hands/rig.json`) as the one hands device:

- [a new patch](assets/107-hands-as-plain-nodes/new-patch.png): no hands
  node, nothing laid over the scene.
- [hands in the scene, the node selected](assets/107-hands-as-plain-nodes/hands-in-scene-selected.png):
  its own block (on, style, material, draw) on the selection.
- [the hands-over starter, folded](assets/107-hands-as-plain-nodes/hands-over-folded.png):
  one group node; its pane holds the hands' block, both composites' alphas
  (over at 0.50) and the guide's block.
- [the same group open](assets/107-hands-as-plain-nodes/hands-over-open.png):
  `hands.1 → scene.2`, `scene → composite.1.under`, `scene.2 →
  composite.1.over`, the guide by `composite.2`.
- [a `/27` patch whose layer was laid depth-aware, lifted and loaded](assets/107-hands-as-plain-nodes/migrated-depth-laid.png):
  the hands in `scene.2` laid plain over, in front of the shape, at the
  layer's old opacity (0.80) on `composite.1.over_alpha`; the rung's three
  notes said what moved.
- [the levelling question](assets/107-hands-as-plain-nodes/levelling-question.png):
  the factory overlay as built, and with an example levelling turned into
  the ghost's basis.

### The review's fixes

An independent review of the whole diff (REVIEW.md) found, and each was
reproduced before it was fixed, with a test:

- **Hands laid through a switch lost their opacity in the rung.** A switch
  passed its pick's opacity on, so the composite past it laid the hands at
  their alpha; the rung looked only at a composite's `over` wired straight.
  It now walks back through switches; through an effect (which laid at full
  opacity) the alpha is dropped with a note that says so.
- **Differs from step 2's note above:** `bindings.json` is bumped after
  all, to `hyperspace.bindings/17`. A machine's file keeps global-layer
  rows, keys and sinks onto any param, so rows on `hands.<n>.guide`,
  `.tethers` and `.alpha` exist; the guide's are renamed, the opacity's
  dropped and said (`bindings.py:hands_ids`). A device's `send` is lifted
  the same way (`machine.py`).
- Words left from the dropped designs (the layer, "as lines", the group
  `ghost`, the HANDS page's ghost section), and a shot tool reading a gone
  stat.
- The tracker's kept fit names the functions that made it, so a reload of
  the ghost fits again at once.
- **Left, in DEBT:** the overlay is known by its group's name
  (`hands-overlay-by-group-name`).
- A hot reload does not carry this change: `Renderer` gains
  `hands_devices` and `overlays_of`, `HandsAt` and `GhostState` change
  shape. Restart the app.

### The levelling, the owner's answer

The owner chose a switch (2026-12-12): **Level drawn hands**
(`hands.level_drawn`, a tracker setting, off by default) on the tracker's
page under Mirror. On, the drawn hands are turned by the room's levelling
after the mode's basis — the room lanes' own frame (`room.frame`) — so a
flat hand over a tilted sensor is drawn flat; off, as before.
