# Plan 100: the world model

The owner's direction (2026-12-04): fix every lie the `world-*` and
`runtime-migrations-outside-the-tool` entries in [`DEBT.md`](../DEBT.md)
record, as separate work groups, before any work on several shapes in one
graph. No backward compatibility: every stored surface is migrated by the
tool, old patches may break, and a test that relies on the old form breaks
and is deleted or rewritten. When this plan is done, nothing in the app is a
vestige of an earlier form.

Each group is sized for one agent to finish and open a PR without running
out of context. Each group names the DEBT entries it closes; its PR deletes
those entries (or the parts it fixed) and their `# DEBT:` pointers.

## The target

- **A world object** is anything placed in the world: every geometry node
  (shape, hands, point cloud) and every camera. Its placement is a
  `world.Pose`: position, orientation (4D where the thing is 4D: the pose's
  pair of quaternions), scale. Any number of each kind, none special.
- **A camera** is one construct: a world object with a pose and a
  projection (field of view). A scene references a camera. Orbit is a
  strategy that writes the camera's pose (orbit about a target point,
  default the origin); it holds no pose of its own.
- **A shape node** owns its state: which shape, its pose, its spin (which
  planes turn, each plane's rate and phase, the play switch), its look
  (brightness, points, lines, their opacities, stroke space, speed, 4D
  depth, the 3D switch), and, when the selected shape is a fractal, the
  fractal's controls. Its node panel shows all of it.
- **Instancing is its own node**: geometry in, geometry out. It owns every
  field and copy control (count, layout, fit, spacing, perspective,
  motion). A geometry node never controls its own copies.
- **The pattern node** owns every faces control (pattern, mix, media
  layer and its path, the eight pattern inputs). The FACES page is deleted.
- **Composites replace the backdrop.** A composite gains an opacity for
  its `under` input; the backdrop kind is deleted.
- **Ids.** Every node's id is `<kind>.<n>`, numbered from 1, as outputs
  already are (`output.1`); there is no first instance with a bare name.
  Every param's id is its node's id followed by its key
  (`shape.1.position.x`, `camera.2.fov`); which node owns a param is read
  off its id, and no ownership table exists. App-wide and room settings
  are their own groups, never filed under a node.
- **`ViewState`** holds the deck: its nodes' states keyed by node id, and
  nothing else. Window settings (`cut_through`) belong to the output.
- **Words.** One meaning each. For "scene": the render scene node keeps
  the name; the analyzer's band presets (`scene.select`,
  `scene.reset_all`, `control.SCENES`) are deleted and load as analyzer
  module presets; the catalog's "Scenes" are compound shapes; an output's
  picture mute is `picture`; `Renderer.draw_scene` is `draw_shape`; the
  hands input's and the hand mask's "scene" choice names a camera; the
  retired `HISTORY_OF` goes.

## Rules for every group

1. **Branch and PR.** One branch and one PR per group, cut from `main`
   after the groups it depends on have merged.
2. **The migration.** A group that changes what is stored adds one step to
   the tool (`tools/migration/`), bumps the schema of each surface it
   changes by one, and runs `tools/migrate_library.py` on the repository's
   `loadable/` folder and the `/13`+ test fixtures in the same PR. The app
   reads only the new form and refuses an older one in words. No alias, no
   load-time rename, no fallback.
3. **Ids in tests.** A test that only names an id the group renamed is
   updated mechanically from the group's id map (a script in the PR, not
   hand edits). A test of behaviour the group removes is deleted. A test
   that breaks for another reason is a finding: fix the code or say why in
   the PR.
4. **Goldens.** Re-recorded on purpose where the group rebuilds what they
   cover (DECISIONS, "Goldens are re-recorded on purpose"); the PR says
   which moved and why.
5. **Comments.** Every comment and docstring in a file the group touches is
   read against the code; a false one is fixed (DEBT `world-stale-statements`).
   `tools/prose_audit.py check` stays green.
6. **Docs.** ARCHITECTURE, DECISIONS and DEBT say what the group built, in
   the same PR.
7. **Done** means the fast tier (`uv run pytest -q`) is green, the
   migration of `loadable/` round-trips (migrate, load, save, a fixed
   point), and the PR lists what broke and what was deleted.

## Groups

The letter is the stream; groups in one stream run in order. Streams A
and H can start at once; see "Order" below.

### A1. `bindings.json` migrates only in the tool

- **Closes:** the `bindings.json` part of `runtime-migrations-outside-the-tool`.
- **Scope:** move `Bindings.load`'s ladder (`/1`–`/3` and none, `midi_map.json`
  and `from_midi_v1`, `Carried`, `legacy6_routes`, `migrate_v1`, `old_words`,
  `OVERLAY_ALIASES`, `migrate_scales`, `_drop_latches`, `backup`, `announce`)
  and `remap_factory`'s tables (`OLD_DIAL`, `THEME_TO_BANK`, `APC_REMAP`,
  `BANK_REMAP`, `RETIRED_ROWS`, `RETIRED_KEY_ROWS`, `GONE_TARGETS`) into
  `tools/migration/bindings.py`; `migrate_library.py` migrates each
  machine's `bindings.json`; the app reads `bindings/4` only.
- **Files:** `hyperspace/routing.py`, `hyperspace/app.py` (the `[midi] map`
  pass), `tools/migration/`, `tools/migrate_library.py`; about 13 test files.

### A2. The library and installs read only their current form

- **Closes:** `install-tuning-old-ids`, `legacy-ghost-n-mirror-id`, the
  library, install and loadable parts of `runtime-migrations-outside-the-tool`.
- **Scope:** the old `presets/` and `projects/` folders, `last_show`,
  `LEGACY_DIRS`, `strays`, `RETIRED_MODULES`, `renamed_session`, the
  `.bak-v2-*` backups, `_held_back`, `mirrors_apart`, `without_unsaved`,
  `Install._take`'s `render:camera` drop, `Library.read`'s `group` stamp,
  the first-run copy of `config.toml` and `midi_map.json`; in
  `loadable.py`, `BMP_PREFIX`, `migrate_scales` on load and the retired
  module labels; `params.py`'s `view.bmp_alpha` alias and `retaper_depths`
  at load; `SHARED_META_KEYS` matched by exact id. The tool moves folders
  and rewrites what these read.
- **Files:** `hyperspace/library.py`, `loadable.py`, `params.py` (those
  parts only), `learn.py`, `apc40.py` (the bitmap alias), `tools/`; about
  10 test files.

### A3. Config, devices, hands, surfaces and overlay read only their current form

- **Closes:** the config, device, hands, surfaces and overlay parts of
  `runtime-migrations-outside-the-tool`.
- **Scope:** `config.load`'s `[overlay]` → `[output]` and `_translate` of
  old device tables; `hands/core.py`'s `hands.json` `/1` and `/2` and their
  backups; `surfaces.py`'s `surfaces/1` and `/2`; the `overlay.*` alias
  params; `fx.retired_specs`. The tool migrates `config.toml`,
  `devices.json`, `hands.json` and `surfaces.json`.
- **Files:** `hyperspace/config.py`, `hands/core.py`, `surfaces.py`,
  `surfacelist.py`, `overlay.py`, `fx.py`, `tools/`; about 10 test files.

### A4. The graph reads only the wired frame

- **Closes:** `graph-reads-old-sections`, the graph part of
  `runtime-migrations-outside-the-tool`.
- **Scope:** give the migration its own reader of old sections under
  `tools/migration/` (the unwired `GraphSpec`, placements, `PLACE_KEYS`,
  `split_wires`, copies, `OLD_ECHOES`, `HistoryAt`, `legacy_dream`, the
  `lookback` entry, `is_old_cloud_wire`, `hands_name` / `layer_name`,
  `NEW_IDS` / `OLD_IDS` / `new_id` / `old_id`, the `ctx.legacy` paths) and
  delete them from `graph.py`; `read_graph` refuses what it does not know.
  Tests that build wirings through the tool keep doing so for now (L1).
- **Files:** `hyperspace/graph.py`, `tools/migration/graphmigrate.py`,
  a new reader module; graph tests.

### H1. Analyzer presets are module presets; the backdrop is a composite

- **Closes:** "scene" meanings 2 and 6 of `world-overloaded-words`.
- **Scope:** delete `scene.select`, `scene.reset_all`, `control.SCENES` and
  `SCENES_DIR`'s special loading; the eleven files load as `band` module
  presets through the ordinary patch path; the APC40's clip grid (which
  sets `scene.select`) opens those presets instead. Give the composite an
  opacity for `under`; delete the backdrop kind (`BackdropAt`,
  `BackdropNode`, `BackdropState`, `backdrop.*` params, `backdrop_alpha`,
  `backdrop_history`, `declare_backdrops`, `LOOP_BACKDROP`, its picker
  item, owners and words); the tool rewrites each backdrop as a composite
  (`scene` → `over`, `image` → `under`, its alpha → the under opacity).
- **Files:** `hyperspace/control.py`, `params.py`, `apc40.py`, `library.py`
  (`scene_doc`), `graph.py` (the builder's `backdrop`, `_back_channel`),
  `graphview.py`, `view.py`, `patches.py`, `ui_media.py`, `tools/`; about 30 test files. If the agent
  finds this too large, the analyzer half and the backdrop half split
  cleanly into two PRs.

### B1. The id rule and the node-state primitive

- **Closes:** the rule half of `world-first-instance-is-special` and of
  `world-ownership-tables-disagree`.
- **Scope:** node ids `<kind>.<n>` from 1 for every kind; param ids
  `<node id>.<key>`; one node-state store on `ViewState` keyed by node id
  replacing the per-kind dicts; params declared per node from that store;
  ownership read off the id: `instance_id`'s first-instance rule,
  `graphview.OWNERS`, `params_of`, `patches._param_rows`, `PARAM_PREFIX`
  and `param_prefix` go. Applied in this group to the kinds whose state is
  already a dict: switch, resize, delay, matte, cut, handmask, bodymask,
  segment, key, cloud. A node's side panel and node mode list exactly its
  own params.
- **Files:** `hyperspace/params.py`, `view.py`, `graph.py` (names,
  `wire_node_kind`), `graphview.py`, `patches.py`, `loadable.py`, `tools/`.

### B2. Effects and slots by the id rule

- **Closes:** the effect and slot part of `world-first-instance-is-special`.
- **Scope:** an effect node is `<file>.<n>` from 1 and its params
  `<node id>.<key>` (no `fx.` prefix, no bare first instance); slots follow
  the same rule; `FxState` keyed by node id; `fx.face_map` moves to the
  shape (D1 places it).
- **Files:** `hyperspace/fx.py`, `ui_fx.py`, `graph.py` (effects, slots),
  `params.py`, `tools/`; effect tests.

### B3. Hands and channels by the id rule

- **Closes:** the hands and channel parts of `world-first-instance-is-special`;
  "hands" in `world-overloaded-words`.
- **Scope:** `hands.<n>` nodes with params `hands.<n>.*` (no `ghost`
  prefix); `Renderer.ghost` stops being hands 1 (every hands node is in
  one store; nothing falls back to "the first"); `Wiring.hands` / `extra`
  merge; `ghost.mirror` becomes the tracker's room setting; the tracker's
  own settings keep a group that cannot be read as a node; channels
  `channel.<c>` with params `channel.<c>.*` (no `media` prefix).
- **Files:** `hyperspace/ghost.py`, `render.py` (the ghost store), `graph.py`,
  `params.py`, `hands/core.py`, `media` modules, `tools/`; hands and media tests.

### D1. The shape node's state and ids

- **Closes:** `world-viewstate-is-not-a-view` (the shape's part),
  `world-camera-ids-are-the-shape` (the shape's ids).
- **Scope:** a shape state in the node store; the shape's `view.*`,
  `rot.*`, `camera.*` and `fx.face_map` ids become `shape.<n>.*`:
  position, orientation, scale (from `camera.zoom/pan/yaw/pitch`), the
  spin (`rot.rate.*`, `rot.phase.*`, `view.plane.*`, `view.speed`,
  `view.rotate` as the shape's own play switch, `rot.reset_w`), the look
  (`view.shape`, `bright`, `depth4`, `points`, `lines`, the opacities,
  `screen_strokes`, `faces`, `three_d`), the fractal controls
  (`view.frac_*`); `camera.reset` becomes the shape's reset;
  `view.cut_through` moves to the output; a loadable's top-level `pose`,
  `fractal` and `dive` keys move into the shape's state. Renderer and
  geometry code read the shape's state, not `ViewState` fields. Every
  writer of the old ids (gamepad, totem, poi, mouse, learn's tables, the
  APC40 map, `routing.keymap` / `padmap` / `factory_desk`,
  `bindings.default.json`, `framewords.FACTORY_SECTION`) names the new
  ones. The instancing fields stay on the shape until E1.
- **Files:** `hyperspace/view.py`, `params.py`, `render.py`,
  `shapeframe.py`, `geometry.py` (readers), `fractal.py`, `app.py`,
  `gamepad.py`, `totem.py`, `poi.py`, `learn.py`, `apc40.py`, `routing.py`
  (tables), `loadable.py`, `tools/`; about 150 test files, rewritten by the
  id-map script.

### D2. The shape's panel, and the old pages go

- **Closes:** the UI part of `world-viewstate-is-not-a-view` and
  `world-camera-ids-are-the-shape`.
- **Scope:** the shape node's panel shows its state in sections (shape,
  transform, spin, look, fractal only while the selected shape is a
  fractal); the VIEW, ROTATION, CAMERA and FRACTAL pages and
  `ui_camera.py`'s `ORBIT` are deleted; the wireframe preview stays on the
  shape's panel.
- **Files:** `hyperspace/ui.py`, `ui_view.py`, `ui_camera.py`,
  `ui_fractal.py`, `ui_fields.py`, `ui_graph.py`, `ui_pane.py`; panel tests.

### F1. The pattern node owns the faces

- **Closes:** the pattern's part of `world-viewstate-is-not-a-view` and
  `world-ownership-tables-disagree`.
- **Scope:** `view.pattern`, `pattern_mix`, `media_*` and `pattern.mod.*`
  become `pattern.<n>.*` in the pattern's state; its panel shows all of
  them; the FACES page (`ui.PAGE_KEYS` "faces", `Panel._page_faces`,
  `ui_pane.SECTIONS`, `ui_patterns.py`) is deleted.
- **Files:** `hyperspace/view.py`, `params.py`, `render.py` (pattern
  uniforms), `graph.py` (`PatternNode`), `ui.py`, `ui_pane.py`,
  `ui_patterns.py`, `tools/`; about 27 test files.

### C1. One camera construct

- **Closes:** `world-camera-ids-are-the-shape` (the camera node),
  `world-scene-camera-is-an-orbit` (storage).
- **Scope:** a `camera.<n>` node: a world object whose pose (position and
  orientation) is stored like any other, plus its field of view; an orbit
  strategy (target point, distance, yaw, pitch) writes that pose; a scene
  names its camera by a wire or a reference; `eye.*` / `eye.<n>.*`,
  `EyeState`, `eye_prefix`, `ViewState.eye_*`, `render:camera`,
  `CAMERA_KEPT`, `FIXTURE_NODES` and the `camera` → `eye` prefix are
  deleted; `eye_matrix` takes a pose and a projection.
- **Files:** `hyperspace/view.py`, `params.py`, `geometry.py`, `render.py`
  (`eye_now`, `FIRST_SCENE`), `graph.py` (`Scene`, `SceneAt`), `graphview.py`,
  `patches.py`, `framewords.py`, `loadable.py`, `world.py`, `tools/`.

### C2. Every consumer uses its scene's camera

- **Closes:** the rest of `world-scene-camera-is-an-orbit`.
- **Scope:** the hands settle through the camera of the scene that draws
  them; a hand mask's and a hands input's camera choice names a camera
  ("scene" meanings 7 and 8); the fractal's cull and depth cue, the poi
  box, the mouse's pixels per unit, `world.box`, `_PanPx` and the shape's
  painter sort and depth cue all take the drawing scene's camera; the
  first scene's pass stops being the renderer's own.
- **Files:** `hyperspace/graph.py` (`Hands`, `hand_polygon`, `Scene`),
  `ghost.py`, `fractal.py`, `render.py`, `poi.py`, `poi_guide.py`, `app.py`;
  render and hands tests.

### E1. The instancing node

- **Closes:** the copies part of `world-shape-transform-five-forms` and
  `world-viewstate-is-not-a-view`.
- **Scope:** an `instances.<n>` node, geometry in and out, owning count,
  layout, fit, spacing, perspective, motion, amplitude, rate and phase;
  the shape and the cloud lose `instances` and `inst_*`; the copies are
  placed relative to the input geometry's pose, one way for every layout
  (the "legacy" path and its dropped world offset go); the tool inserts an
  instancing node between a geometry and its scene wherever copies were
  not the default.
- **Files:** `hyperspace/field.py`, `render.py` (`_copies_of`, `_field`,
  `_legacy_field`), `graph.py` (`Shape`, `PointCloud`, the builder),
  `view.py`, `params.py`, `graphview.py`, `tools/`; about 50 test files.

### I1. The world is the source of truth for drawing

- **Closes:** most of `world-model-not-built` and
  `world-shape-transform-five-forms`.
- **Scope:** every geometry node and camera is a world object, keyed by
  its node id (`KINDS` open, no `SHAPE`); the renderer places each
  geometry by its world pose (the shape's pose replaces `zoom`, `pan`,
  `yaw`, `pitch` and the model matrix built from them; the cloud's
  ad hoc transform goes; the hands' calibration is their pose);
  `shape_home` goes; the 4D spin advances the pose's orientation.
- **Files:** `hyperspace/world.py`, `render.py`, `geometry.py`,
  `shapeframe.py`, `graph.py` (`Shape`, `PointCloud`, `Hands`), `app.py`
  (`_step_world`), `ghost.py`; world and render tests.

### I2. Everything that moves a thing writes its pose

- **Closes:** the rest of `world-model-not-built` and
  `world-shape-transform-five-forms`.
- **Scope:** the grip, the poi, the totem, the gamepad and the mouse write
  a world object's pose and name their target by node id (no implicit
  shape); the fractal dive is expressed on the shape's pose (`Dive`'s
  `z`, `w`, `turn`, `shift` fold into it; `go_inside` / `go_outside` /
  `fold_flight` become pose operations); the 3D switch acts on the pose.
- **Files:** `hyperspace/grip.py`, `poi.py`, `totem.py`, `gamepad.py`,
  `app.py`, `fractal.py`, `world.py`; their tests.

### J1. The remaining renames

- **Closes:** the rest of `world-overloaded-words`.
- **Scope:** "scene" meanings 3, 4, 5 and 9 (compound shape, `picture`,
  `draw_shape`, `HISTORY_OF`); "shape" (the catalog index is
  `shape.<n>.form` or similar, the grip's inertia factor, a desk's
  controls, a document's form); "view" (`outputs.View`, `view_angles`);
  "instances" (GPU rows); "geometry" (the hands layer's and readout's
  input, `geometry.py`'s model-space `world_points`); "legacy"; "orbit";
  readout and guide as one word; "layer", "frame", "preset". Each
  rename's stored form goes through the tool.
- **Files:** wide but shallow; the agent keeps a rename table in the PR.

### L1. Tests in current words

- **Closes:** `tests-build-wirings-from-old-words`, `old-schema-test-inputs`.
- **Scope:** tests build their wired frames in current words; no test
  outside the migration's own imports `tools.migration`; old-schema
  fixtures are replaced by the minimal old document each migration test
  needs. About 65 test files import the tool today; after the groups above
  fewer will.

### K1. The truth pass

- **Closes:** `world-stale-statements` and anything left of the `world-*`
  entries.
- **Scope:** every comment and docstring in every file this plan touched,
  read against the code; dead code and data (`ghost.shared_camera`,
  `ghost.camera`, `HandPose.rots`, the `hyperspace.desk/1` fixtures, any
  left by the groups) deleted; the `world-*` entries gone from DEBT.

### M. Several shapes (after this plan)

`world-shape-is-a-singleton` and `world-pattern-is-a-singleton`: the
picker, the patch spawn and the four renderer faults that entry names.
Planned once the groups above have landed.

## Order

```
A1  A2  A3  A4  H1        (independent: run together)
        │
        B1 ─ B2 ─ B3
              │
              D1 ─ D2
              │
              F1
              │
              C1 ─ C2
              │
              E1
              │
              I1 ─ I2
              │
              J1 ─ L1 ─ K1 ─ (M)
```

B1 waits for A2 and A4 (they touch `params.py`, `loadable.py` and
`graph.py`). D1 frees the word "camera" before C1 takes it. E1 follows D1
and C1 because copies are placed by a pose and seen through a camera. Within
a line, each group starts from `main` after the one before it merges.
