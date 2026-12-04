# Debt

Every shortcut the code knowingly takes, in one place. This is the only
place a shortcut is explained. At the site in the code there is at most a
one-line pointer, `# DEBT: <slug>`.

An entry stays here until the proper fix lands. The change that lands the
fix deletes the entry and its pointers.

## Format

```
### <slug>

- **Where:** `path/to/file.py:function` (and every other site)
- **What it does now:** one or two sentences, present tense.
- **The proper fix:** what doing it right would take.
- **Cost while it stays:** what breaks, misleads or slows down because of it.
```

## Entries

### group-device-keeps-the-environments

- **Where:** `hyperspace/patches.py:device_plan`, `hyperspace/ui_graph.py:land_devices`
- **What it does now:** a group's device member whose role the environment lists, set up differently (another channel, another source), keeps the environment's entry, and the landing says so. There is no way, at the spawn, to take the group's.
- **The proper fix:** the device list taking an update of an entry it holds (`DeviceList` has `adopt` only, and roles never rewritten), and the landing asking, as the conflict sheet does for rows, environment or group, per device.
- **Cost while it stays:** a group re-spawned to put an analyzer back on its saved channel changes nothing; the entry is edited by hand in the device list.

### analyzer-devices-on-graph-groups

- **Where:** `hyperspace/graphview.py:attach_groups`, `hyperspace/patches.py:groupable`
- **What it does now:** a group's device members are listed in its entry (`devices`) but GRAPH does not draw them in the group's frame: an analyzer device is a device node of its own, drawn once it is wired or brought on, and an interface (`audio-in`, no ports) is not drawn at all. A group of devices alone draws nothing on the canvas.
- **The proper fix:** `attach_groups` taking a group's device roles as members (`device:<role>`), folded by default as one node named for the group ("Scarlett 18i20"), unfolded one analyzer node per device with a port per band; the boundary classifying cables from a member device's lanes as the group's outlets; the interface drawn as the group's head.
- **Cost while it stays:** eighteen analyzers wired at once are eighteen loose nodes; the group that brought them can't be folded over them, and its frame doesn't show which devices are its.

### analyzer-rename

- **Where:** `hyperspace/devicelist.py:DeviceList` (no update), `hyperspace/ui_analyzers.py:body`
- **What it does now:** an analyzer device's name on screen is its entry's `name`, set when the entry is written (by hand, or by a group). The panel can't rename one: the shared device list takes adopts and never rewrites an entry it holds.
- **The proper fix:** an update of an entry's own fields (`name`, `taps`, `source`) on `DeviceList`, merged with the other Mac's copy as an adopt is, and a rename field in the analyzer's pane.
- **Cost while it stays:** naming `scar-1` "kick" means editing `devices.json` (or the group that brings it) by hand.

### analyzer-bands-by-position

- **Where:** `hyperspace/analyzer.py:Analyzer.add_band`, `remove_band`, `move_band`; every `lane:<i>`, `lane@<id>:<i>` and `band.<id>.<i>.*`
- **What it does now:** a band's number is its place in the analyzer's strip. Adding a band inserts it in frequency order and removing one closes the gap, so every band above it takes a new number, and every route, sink row and saved knob on those numbers now means the next band.
- **The proper fix:** a band number that is its identity for life (the next free number for a new band, a gap where one was removed, the strip's order kept apart from the numbers; an old show's bands numbered as listed), or routes that name a band (`lane@kick:snap`). Which is the owner's open decision.
- **Cost while it stays:** with analyzers shared by every patch, a band added in one look's analyzer silently moves the routes on it in every other look, and a removed band's routes slide onto its neighbour rather than going dormant.

### analyzer-values-before-its-device

- **Where:** `hyperspace/library.py:Library.restore`, `hyperspace/params.py:build_meta` (`analyzer_params`)
- **What it does now:** an analyzer device's settings exist as params only while the environment lists it. A show opened before its analyzer is listed (the entry added later, or listed on another Mac only) reports those ids as unknown and they are lost from the running show.
- **The proper fix:** the engine holds values for analyzer ids it does not list yet (`band.<id>.*`), and lands them when that analyzer is listed.
- **Cost while it stays:** a show moved to an environment without the analyzer, then saved, drops that analyzer's tuning.

### private-multitouch

- **Where:** `hyperspace/multitouch.py` (the whole module), read by `hyperspace/ui_graph.py:_scroll`, switched on by `[trackpad] multitouch` (`hyperspace/config.py`), started in `hyperspace/app.py:main`
- **What it does now:** the GRAPH canvas can pan and zoom from one trackpad gesture, which it does by binding the private `MultitouchSupport.framework` through `ctypes` and reading every contact's position out of an undocumented per-contact record, 96 bytes on this Mac, at about 125 Hz. The public API cannot do it: macOS arbitrates a touch into a scroll or a magnify and never both, holds that lane until the fingers lift, and sends magnify events with no touches on them, so there is no centroid to pan by. Because the record is undocumented, every frame is checked before it is read — the frame number and timestamp the callback is handed must also be in the record's bytes and a position must be in [0, 1] — and the first frame that fails is the last one read for the rest of the run.
- **The proper fix:** there may not be one. No public API reports simultaneous contacts on a trackpad; `NSEvent`'s touches are only on gesture events, and magnify events carry none. The fix would be Apple shipping a trackpad API that does not arbitrate, or the canvas going without simultaneous pan and zoom. Until then the only honest improvement is narrowing what is believed: the module already reads four fields of the record and ignores the rest. The pad's own dimensions come from `MTDeviceGetSensorSurfaceDimensions`, which is the same private framework but a documented-shaped call, and a device that will not answer it leaves distances unscaled rather than guessed.
- **Cost while it stays:** a macOS update that moves a field in the record is a silent change in a private struct. What it looks like here is one line on stderr (`multitouch: a contact frame is not the layout this build knows`) and the trackpad behaving exactly as it does with the flag off — the two-finger scroll pans and the pinch zooms, one at a time — so a show does not stop, but the feature is gone until the offsets are measured again against a real trackpad. The flag is off by default, so nothing ships depending on it, and a machine that never sets it runs no private code at all. The canvas also ignores the turn the module reports, since `imgui_node_editor` has no canvas rotation to give it.

### surface-undo

- **Where:** `hyperspace/ui_surface.py` (every `_choose`)
- **What it does now:** an edit to a display's surface is chosen at once and is no undo step: ⌘Z does not take back a dragged corner or a removed mask. **reset pin** and dragging back are the only ways back.
- **The proper fix:** each chosen edit a step on the meta controller's undo stack (`deck.MetaController`'s, which watches the meta params and rows), holding the display's row before and after; a drag one step, as a knob's is.
- **Cost while it stays:** a slip while calibrating (a mask removed, a corner dragged far) has to be redone by hand.

### surface-canvas-geometry-only

- **Where:** `hyperspace/ui_surface.py:_canvas` (the wall and the source), `_warp_canvas`
- **What it does now:** the editor's canvases draw the window's outline, the slices' quads and the masks over a plain ground, not the picture: the source canvas shows where each slice's `src` sits but not what part of the picture that is. The projector itself shows the picture (or the test card) with the handles on it.
- **The proper fix:** the stage texture (steps 1–5 of the display's present), or output N's `Preview`, drawn under the source canvas's handles, and the presented picture under the wall's.
- **Cost while it stays:** calibrating needs a view of the projection itself; from the control window alone a mask can't be traced around what the picture shows, and a slice's source is chosen by its coordinates, not by what it frames.

### surface-warp-marks-cap

- **Where:** `hyperspace/ui_surface.py:marks`
- **What it does now:** the projector shows at most `outputs.MAX_MARKS` (128) handles, the selected control points first; a warp of more than 128 points (past 10 × 10 cells, up to 16 × 16's 289) leaves the rest of its points off the projector while they are on the editor's wall.
- **The proper fix:** the marks drawn as instanced quads from a vertex buffer, as the mesh is, rather than looped over a uniform array in `MARKS_FS`, so any number of them fits.
- **Cost while it stays:** on a fine grid, placing a point by eye on the wall means finding it on the editor's canvas, not on the projection.

### surface-reorder-by-arrows

- **Where:** `hyperspace/ui_surface.py:_slice_rows`, `_reorder`
- **What it does now:** a slice moves up or down the draw order one place per click of its ↑ / ↓ button; the list can't be dragged.
- **The proper fix:** a drag-and-drop list (imgui's drag-drop source and target on each row), the ↑ / ↓ kept for the keys.
- **Cost while it stays:** moving a slice from the bottom of a long list to the top takes a click per place.

### backup-twice

- **Where:** `hyperspace/sharedfile.py:backup`, `hyperspace/routing.py:backup`
- **What it does now:** two functions keep a file beside itself before a newer format rewrites it: `routing.backup` (stamped names, a note on stderr) for the bindings and projects, `sharedfile.backup` (numbered names, silent, on the shared file's worker) for `surfaces.json`.
- **The proper fix:** one, in `sharedfile` (no package imports, so `routing` can use it), with the stamped naming, and `routing.backup` calling it.
- **Cost while it stays:** a backup's name differs by file (`.bak-v1-2` against `.bak-v3-20261130-120000`), and a fix to one is not a fix to the other.

### noise-drift-precision

- **Where:** `hyperspace/shaders/fx/noise.glsl` and `octaves.glsl` (their `@clock u_drift_t drift*scale`); `hyperspace/shaders/fx/_lib.glsl:perlin`
- **What it does now:** the drift clock has no period, so the noise's sampling coordinate grows without bound in a float32. Octaves multiplies it by up to 128 for its finest octave. Past about 2^16 cells, sampling moves in 1/128-cell steps. Past 2^23 it has no fraction left and `perlin` returns 0 there, while that octave still counts in Octaves' normalisation. At Scale 2, Drift 1 and 5 octaves this takes about 5.7 h; at Scale 64, Drift 8 and 8 octaves the finest octaves coarsen within seconds.
- **The proper fix:** a lattice hash that repeats every P cells, and the drift clock wrapped to P cells (`@clock … period`). Every octave's coordinate is 2^k × the coarsest one's, so each wraps at a multiple of P with no seam. P must be large enough that octave k's repeat (P / 2^k coarse cells) doesn't show, yet small enough to keep the coordinate's fraction. Splitting each octave's drift into whole and fractional cells before the hash is the alternative.
- **Cost while it stays:** at high Scale × Drift, a long set loses Octaves' finest detail, then Noise's.

### value-port-unbuilt

- **Where:** `hyperspace/graph.py:VALUE` (and `PORT_TYPES`); `hyperspace/modgraph.py:RENDER_VALUE` names it without importing it
- **What it does now:** `VALUE` is a port type beside `IMAGE`, `MASK` and `GEOMETRY`: a scalar or small vector of floats a node publishes once a frame, which the modulation graph (`modgraph.RENDER_VALUE`) may read as a source. No node declares or reads one.
- **The proper fix:** build out the palette's value output (its hue/sat/val slice and the ramp's anchors) for a lights sink, and an image-in `sample` port on the palette that sets its params from a bitmap.
- **Cost while it stays:** the node editor cannot draw value wires between render nodes.

### segment-subject-mode

- **Where:** `hyperspace/graph.py:SegmentNode._make` (and the mode list in the class docstring); `hyperspace/view.py:SEGMENT_MODES`
- **What it does now:** `subject` is one of the `segment.mode` choices but makes no matte: `_make` refuses it with "subject is not in this build".
- **The proper fix:** a subject-segmentation worker alongside the person worker.
- **Cost while it stays:** choosing `subject` yields no matte; `fg` is the input whole and `bg` nothing.

### combobox-popup-ring-clip

- **Where:** `hyperspace/dkit/comp_combobox.py:RING_PAD` (and `combobox`, which sizes and places the popup window with it)
- **What it does now:** `RING_PAD` is 0.0, so the popup window ends at the trigger's edge. ImGui clips a window's draw list to the window, so the 3px focus ring drawn outside the field's box is cut off square when the list is open (visible only when the field was reached by Tab). Inflating the window by 6 on every side fixes the clip but leaves artifacts at the panel's top and bottom edges on a Retina Mac.
- **The proper fix:** do not put the trigger inside the popup. Draw the list as an ordinary window with `no_focus_on_appearing`, so the parent input keeps the caret, and hand-roll the dismissal and z-order the popup stack provides.
- **Cost while it stays:** a cosmetic clipped ring.

### shadow-triple-box-blur

- **Where:** `hyperspace/dkit/draw.py:_blur_layers` (used by `shadow`)
- **What it does now:** approximates a CSS blur with integer-expansion rounded rects weighted by a Gaussian. Chromium (Skia) blurs with three box passes, so the two shapes diverge most against the box's own edge. Half-step layers were tried and do not close the gap.
- **The proper fix:** model the triple box blur in the layer weights.
- **Cost while it stays:** a residual of a few levels at soft shadows (up to 7 levels on the two rows against the box's own edge for shadow-md).

### scrim-backdrop-blur

- **Where:** `hyperspace/dkit/layer.py:SCRIM` (the `blur` entry) and `scrim`; module docstring, "THE BLUR"
- **What it does now:** the browser's modal scrim carries `backdrop-filter: blur(4px)`. A draw list cannot read back the frame, so the kit paints only the 10% black wash; `SCRIM["blur"]` records the gap as a number. A dkit modal reads as less separated from the page than the browser's.
- **The proper fix:** render the page to an offscreen target, blur it and composite (a renderer change). Alternatively a heavier wash, which is an app design decision.
- **Cost while it stays:** modals are less visually separated from the page than the browser's.

### select-closed-typeahead

- **Where:** `hyperspace/dkit/interact.py:select`; `hyperspace/dkit/menu.py` (`KEY_MODEL`, pointer site)
- **What it does now:** on the real Select, typing a character with the panel shut and the trigger focused sets the value to the first label with that prefix, without opening. `interact.select` reads no characters, so a focused closed Select ignores typing. The open panel's typeahead works.
- **The proper fix:** read `input_queue_characters` in the trigger path of `interact.select` and run `next_match` over the items.
- **Cost while it stays:** a keyboard parity gap with the browser's Select.

### legacy-ghost-n-mirror-id

- **Where:** `hyperspace/params.py:SHARED_META_KEYS`
- **What it does now:** `ghost.<n>.mirror` is no param (a hands node's state follows `ghost.mirror`), but an old show may still hold the id. Shared meta is matched on an id's last segment, so `SHARED_META_KEYS` keeps classing that id as the meta controller's, and no look takes it.
- **The proper fix:** once old shows no longer carry `ghost.<n>.mirror` (a migration drops it on read), match shared meta on the exact id and drop the leftover case.
- **Cost while it stays:** shared meta is matched by last segment rather than exact id, so a future `ghost.<n>.<key>` param named `mirror` would be classed as the room's without anyone choosing it.

### family-from-order-band

- **Where:** `hyperspace/previews.py:ORDER_FAMILIES`, `hyperspace/previews.py:family_of`
- **What it does now:** the effect picker groups a file by its own `// @family` line when it has one. Otherwise it falls back to the `ORDER_FAMILIES` table, which maps `@order` bands to family names. Fewer than half the effect files declare `@family`.
- **The proper fix:** give every effect file an `@family` line and delete `ORDER_FAMILIES` and the fallback.
- **Cost while it stays:** a file's family depends on its stack position, so moving an effect in the stack can move it to another family in the picker.

### node-mode-modulators-always-give-way

- **Where:** `hyperspace/node_desk.py` (module docstring; `holding` and the `Router` plan)
- **What it does now:** while a node-mode desk holds a param, every modulator route on it (LFO, envelope, analyzer lane, sequencer, modifier) is left out of the `Router` plan, and it comes back when the desk lets go. There is no way to keep a chosen modulator running under node mode.
- **The proper fix:** a per-patch or per-controller setting that lets chosen modulators keep running while node mode holds their param.
- **Cost while it stays:** a param cannot be modulated and played from a node-mode controller at the same time.

### both-layers-modules

- **Where:** `tests/contracts/test_walls.py:BOTH_LAYERS` and `META_NAMES`; the modules listed in `BOTH_LAYERS`: `hyperspace/params.py`, `routing.py`, `routing_sources.py`, `library.py`, `undo.py`, `learn.py`, `outputs.py`, `groupwords.py`, `hot_slots.py`, `writes.py`
- **What it does now:** each of these modules holds classes of both the patch layer and the meta layer (for example `params.MetaRegistry`, `routing.MetaTable`, `library.MetaMarks`), which an import cannot tell apart. The boundary test cannot classify them as one side, so `META_NAMES` lists the meta layer's names and `test_a_patch_module_reaches_the_meta_controller_only_through_the_surface` checks what a patch module takes from them.
- **The proper fix:** split each module by layer, so the boundary test can check imports directly and `BOTH_LAYERS` and `META_NAMES` go away.
- **Cost while it stays:** the guard is by name prefix, so a meta-layer name that does not start with a `META_NAMES` prefix crosses unseen; the attribute-handle test covers only the listed handles.

### graph-reads-old-sections

- **Where:** `hyperspace/graph.py`: the unwired section's reading (`read_graph` with no `"frame": "wired"`, `GraphSpec.wiring`'s run and placements, `PLACE_KEYS`, `split_wires`), the `copy` entry, the `lookback` kind and its `legacy` read, `OLD_ECHOES`, the old canvas ids (`old_id`, `NEW_IDS`); their callers are `tools/migration/graphmigrate.py` and the tests
- **What it does now:** the app reads only a wired `/13` section, and the migration that lifts an old one lives in `tools/migration/`, but the code that reads an old section's words is still in `graph.py`, because the migration reads old sections through `read_graph` and `GraphSpec`. The app never reaches it: an old file is refused before its section is read, and a wired frame that names one of these words is refused in words.
- **The proper fix:** give the migration a reader of its own for the old section (the unwired `GraphSpec`, placements, copies, the old look-back and the old ids) under `tools/migration/`, and delete those branches from `graph.py`.
- **Cost while it stays:** `graph.py` is longer than the app needs, and a change to the live graph's reader can break the migration's.

### tests-build-wirings-from-old-words

- **Where:** about fifty test files import `tools.migration.graphmigrate` (`wired_wiring`, `wiring_of`, `wiring_for`, `wired_of`) to build a renderer's wiring from the words before the wired frame, and `tests/wiredframe.py` lays the retired switch states over one (`output_wires`, `Shows`)
- **What it does now:** a render or graph test says its picture as an old `Wiring` (a run, placements) and has the tool's migration wire it, so those tests run the migration code although they test the renderer.
- **The proper fix:** build each test's wired frame in current words (`tests/built.py`'s builders, or a section literal), and keep the migration code to the migration tests.
- **Cost while it stays:** a change to the migration moves render tests that have nothing to do with it, and the render suite cannot run without `tools/migration/`.

### old-schema-test-inputs

- **Where:** the fixtures still in an older schema, each read only through the tool's code: `tests/fixtures/camera/`, `desk-trust/old-desk.json`, `driven-saves/`, `merge-31-32/`, `desk-templates/presets/templated.json`, `patches/acid-wash-1.json`; and `tests/support/loadable.put`, which lifts a document given an older schema (or an unwired `graph`) before writing it
- **What it does now:** the migration tests that stood on these files read them through `tools/migration/` (`tests/lifted.py`) and check what the app makes of the result, rather than building a minimal old document in code.
- **The proper fix:** replace each with the smallest old document its test needs, built in the test, and drop the fixture.
- **Cost while it stays:** a test's old input is a file to read rather than the two or three keys it is about.

### install-tuning-old-ids

- **Where:** `hyperspace/library.py:Install._take` (`routing.renamed_session`, the stick spring's `desk.pad.hz` / `.damp` read as today's knobs) and `Install.write` (`SPRING_BACKUP`); `hyperspace/loadable.py:LoadedPatch.load_doc` (`BMP_PREFIX`, the one bitmap file's ids)
- **What it does now:** an install file's tuning, or a current loadable patch's values, that still names one of these old ids is read as it was at load, keyed on the id rather than a schema.
- **The proper fix:** move the renames into the tool's migration (`tools/migration/shows.py`, `loadables.py`) and drop them from the app, as the schema ladders were.
- **Cost while it stays:** two small content-keyed migrations still run at load, against the rule that old files are the tool's.

### bodymask-first-eye-first-copy

- **Where:** `hyperspace/graph.py:BodyMaskNode.polygon` (`PointCloud.placement`, `eye_of_frame` outside a scene pass)
- **What it does now:** the body's joints go through the cloud's first copy on screen and the view's own eye. A cloud wired into a numbered scene (`scene.2`, its own eye) or drawn in several copies is followed only as the first scene's first copy would draw it.
- **The proper fix:** take the eye of the scene the cloud is wired into (its `ScenePass`), and make one polygon per copy (`MaskPasses.polygon` taking several polygons, or one pass per copy into the same target).
- **Cost while it stays:** with the cloud in `scene.2` or copied, the mask sits where the first scene's first copy would be, not on the person the audience sees.


### skeleton-unseen-limbs

- **Where:** `hyperspace/skeleton.py` (`View.seen`, `_unseen`; `TubesToData`, `_confidence`, `search_limbs`, `Skeleton.seed`)
- **What it does now:** a tube outside the picture is unseen: no data term pulls it, so it is placed only by the bones, limits, collisions and rest terms, and a body cut by the picture's bottom edge is seeded at `HEIGHT_DEFAULT` hung from its head. With the sensor at chest height and the person 2–3 m away, the legs below the knees are never seen; they wander and fold to the knee limit.
- **The proper fix:** hold an unseen limb at its last seen pose, or straight down along gravity, with a stronger rest term for unseen joints only; take the height from the seen part (shoulder width, head to pelvis) instead of the default.
- **Cost while it stays:** a body mask whose quad uses the feet (the default, hands and feet) puts its lower corners where the unseen feet were guessed; the height is the default's for anyone whose feet are out of view.

### skeleton-joint-confidence

- **Where:** `hyperspace/skeleton.py:_confidence`, `_weak_limbs`
- **What it does now:** a joint's confidence is the frame's overall fit times its tubes' coverage, so in a hard pose (arms reached towards the sensor, rms 4–5 cm) every joint sits near `LIMB_WEAK` and all four limbs are searched afresh every frame.
- **The proper fix:** a joint's confidence from its own tubes' residuals and coverage only, so only the limb that is wrong is searched.
- **Cost while it stays:** the settle takes about 55 ms a frame in such poses (about 20 ms otherwise), so the worker drops frames and fits about 18 a second while they last.

### skeleton-touching-furniture

- **Where:** `hyperspace/skeleton.py:foreground`
- **What it does now:** the person is the part of the depth picture standing in front of its surroundings. A person touching the furniture beside them (sitting on a couch, a hand on its arm) is one surface with it: no person is found until they step away, or, while tracking, a blob bigger than a person is cut to the points near the body (`CENTROIDS_MAX`, `BODY_REACH`), which keeps the furniture within 25 cm of them.
- **What a crop does about it:** crop quads (`crops.py`, on the patch's cloud node) placed by hand in front of the furniture take it out of the picture before the fit reads it, and the person is found: on the owner's recording `b` with two quads round the couch, sitting on it went from 13 of 110 frames tracked to 109. Without quads, or in a room nobody has cropped, the person touching furniture is still lost.
- **The proper fix:** a background learned per pixel (the farthest depth seen while the person moves) beside the parts, so nothing has to be placed by hand.
- **Cost while it stays:** each room's furniture has to be cropped in the Kinect pane, in each patch that fits a body there; uncropped, about a second of no body each time the person brushes a couch's arm, and none while they sit on it.

### kinect-crop-on-the-cloud

- **Where:** `graph.CloudAt.crop` (a cloud node's `"crop"` key), `crops.py`, the Kinect device's depth cut
- **What it does now:** a patch's crop quads are a key on its cloud node, edited in the Kinect pane, and applied on the Kinect's device thread in numpy: a per-pixel depth limit made once per set of quads (about 7 ms) and one comparison a pixel each frame (0.1 ms).
- **The proper fix (the owner's direction):** a crop is geometry: its own node wired into the cloud's crop port, a volume of hyperplanes closed by a flat floor and ceiling (or anything bounded), so its properties are instanced and edited in its own selection panel; the cloud node's `crop` key becomes a migration into that node. Set inclusion for any bounded volume runs as GPU compute off the frame thread. On the Mac, OpenGL stops at 4.1 (no compute shaders), so the compute side is Metal (wgpu, or torch on MPS, already a dependency) or fragment passes in a context shared with the display's; and graphics memory gets one owner that other threads post work to (an active object), each frame drawing the newest result committed, as devices already publish by one reference swap.
- **Cost while it stays:** a crop is quads only, one patch's cloud node per Kinect edited from the pane, and a change of quads costs about 7 ms on the device thread (a depth frame may be dropped while a slider is dragged).

### lfo-trigger-id

- **Where:** `hyperspace/lfo.py:register` (`lfo.trigger`, group `lfo`), `hyperspace/graphview.py:ON_GROUP`, `hyperspace/ui_tempo.py:TRIGGER`
- **What it does now:** the global trigger, which sets the meta controller's downbeat, keeps the id `lfo.trigger` and the patch group `lfo`, and each deck registers its own copy, because it also restarts that deck's synced LFOs and their per-LFO reset offsets. The panel draws it with the clock's controls and GRAPH puts it on the tempo node by name.
- **The proper fix:** a shared meta param `tempo.trigger` that only calls `Clock.trigger`, with each LFO dropping its reset offset when it sees `clock.epoch` move and holding a late trigger itself; the bindings file, the APC40's map, ⇧B and any loadable patch route renamed through a mapping that reads an old file as it was, with a backup before the first rewrite and a test that opens an old `bindings.json` end to end.
- **Cost while it stays:** the trigger's id and group say LFO, so a param list, ROUTING and a Learn message name an LFO control for what is the clock's; a route onto it is a patch's row on each deck rather than one meta row; and a special case in `graphview` moves its port onto the tempo node.

### canvas-shares-hands-mute

- **Where:** `hyperspace/graph.py:_Build._mute_hands`, `graph.Canvas`
- **What it does now:** a picture wired into both a window and `canvas.image` is one `Shown` end, painted once. A hands composite heading that picture lays nothing over while the window's hands are muted (`Composite.mute_hands`), so the GRAPH backdrop loses the hands too, although the canvas has no mute of its own. The canvas is deliberately not counted as a reader that keeps the hands: that would switch a window's mute off whenever the page asked for its backdrop.
- **The proper fix:** paint the chain a second time for the canvas with the mute left out: its own end, and its own key for every picture and pool texture the chain holds for the frame (`picture`, `Frame.data`), with an effect that keeps state between frames (trail, a delay's write) stepped once, not once per variant.
- **Cost while it stays:** with a hands composite wired to a window and to the canvas, muting that window's hands hides them on the backdrop as well. A canvas wired to its own composite, or to anything the window does not show, is not affected.

### migration-writes-retired-fx-ids

- **Where:** `tools/migration/graphmigrate.py` (`state_values`, `master_switch`, and the look-back and dream steps that call it)
- **What it does now:** lifting an older file into the current schema still writes `fx.on` and `fx.mix` into its values, turns them on and to 1 where a look-back or dream needed the master switch, and notes that it did. The loader drops both ids without a note (`schema.RETIRED_IDS`), so the file loads as if they were not there, and its next save leaves them out.
- **The proper fix:** the tool stops writing the two ids; where a migrated file relied on the master switch off or the master mix below 1, it carries that into each effect's own `on` and `mix` instead, with a note, and the migration tests check the effect values.
- **Cost while it stays:** a freshly lifted file names two ids no build reads until it is saved once; a file whose master switch was off or master mix below 1 now draws its effects at their own settings, brighter or wetter than before, with nothing said.

### kind-tag-off-kit

- **Where:** `hyperspace/ui.py:tag` (the selected node's kind, `ui_graph._name_line`), and `ui.word_chip`'s `slim` size (`ui.SLIM_PAD`, the controllers' chip on the same row)
- **What it does now:** the kind tag is drawn straight onto the draw list in `ui.py` — a rounded rect, an outline, a Lucide icon and the micro face — because dkit has no Badge. The controllers' chip beside it is the kit's Button chrome at a height the kit's size table does not hold, a text line tall, and it carries no chevron to say it opens a menu.
- **The proper fix:** a measured Badge in dkit (`comp_badge.py`, its variants and sizes from the kit's tokens) that `ui.tag` calls; a text-line Button size in `comp_button`'s table, with a trailing chevron slot, that the chip takes instead of its own padding.
- **Cost while it stays:** a change to the kit's radii, borders or type does not reach the tag; the next badge anywhere in the panel is drawn by hand a second time or borrows this one's constants.
