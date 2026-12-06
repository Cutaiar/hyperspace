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

- **Where:** `hyperspace/analyzer.py:Analyzer.add_band`, `remove_band`, `move_band`; every `lane@<id>:<i>` and `band.<id>.<i>.*`
- **What it does now:** a band's number is its place in the analyzer's strip. Adding a band inserts it in frequency order and removing one closes the gap, so every band above it takes a new number, and every route, sink row and saved knob on those numbers now means the next band.
- **The proper fix:** a band number that is its identity for life (the next free number for a new band, a gap where one was removed, the strip's order kept apart from the numbers; an old show's bands numbered as listed), or routes that name a band (`lane@kick:snap`). Which is the owner's open decision.
- **Cost while it stays:** with analyzers shared by every patch, a band added in one look's analyzer silently moves the routes on it in every other look, and a removed band's routes slide onto its neighbour rather than going dormant.

### analyzer-current-patch-lasts-the-run

- **Where:** `hyperspace/control.py:Control.current`, `Control._landed`
- **What it does now:** which band patch each analyzer is on, and what it landed, is kept for the run only. The analyzer's values are the show's and come back, but after a relaunch its pane says "no patch", the dirty dot is gone, and a band's reset goes to the default strip rather than the patch's.
- **The proper fix:** the show keeps each analyzer's band patch by its id (the install's `modules`, keyed `band.<id>`, read back as the landed reference, as a shared meta group's module is).
- **Cost while it stays:** a reset after a relaunch lands the default strip on a band tuned from a patch; reload asks for the patch to be picked again.

### analyzer-spectrogram

- **Where:** `hyperspace/ui_analyzers.py:body`
- **What it does now:** an analyzer's pane draws its meters, its drive, dynamics and trim and one band's strip, but not the live spectrogram with the bands over it that DECISIONS (Audio) asks for; the band editor that drew it served the analyzer the engine ran itself and went with it.
- **The proper fix:** the spectrogram editor drawn for any analyzer: its history kept while its pane shows it (`Analyzer.show_history`), the bands' edges dragged through `band.<id>.<i>.f` / `.q`, a click selecting through `Control.sel`.
- **Cost while it stays:** a band's centre and Q are set by their sliders only, with no picture of the spectrum to place them against.

### undo-tag-unused

- **Where:** `hyperspace/undo.py:Undo.__init__` (`tag`, `tagged`; `State.tag`, `_differs`, `_restore`)
- **What it does now:** a stack can be given a shape its tagged ids live on, and leaves those ids alone when the shape has changed. No stack is given one: the analyzer the engine ran itself was its only user, and every analyzer's bands are now on its own stack, its layout a mark.
- **The proper fix:** delete `tag`, `tagged`, `State.tag` and the `left` they return, and the words that say a value was left because the bands changed.
- **Cost while it stays:** dead branches in the undo core that every restore walks and every reader has to understand.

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
- **What it does now:** `subject` is one of the `segment.<n>.mode` choices but makes no matte: `_make` refuses it with "subject is not in this build".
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

### graph-keeps-old-words

- **Where:** `hyperspace/graph.py`: the unwired `Wiring` (`hands`, `history`, `extra` with `HandsAt.into`, `placed`, `backdrop`, `backdrop_history`, `run`, `HISTORY_OF`, `HANDS_IN`), `EffectAt.after` / `into`, the old wire table (`wire_node_kind` without `wired`, `WIRE_MAKES`, `WIRE_TAKES`, `media.<c>`, `history`, `ghost`, `echo.<k>`), and the words said over an old `Wiring` (`placement_words`, `output_placement_words`, `graph_words`, `wire_words`, `layer_words`, `hands_words`); their readers outside it (`ui_fx.py`, `ui_media.py`, `ui.py`, `graphview.unreached`'s unwired branch, `graphview`'s look-back wire order)
- **What it does now:** `read_graph` reads only a wired frame and every `GraphSpec` it returns is one, so none of these is reached from a loaded file. They stay because the tests say their pictures as an old `Wiring` and have the tool wire it (`tests-build-wirings-from-old-words`), and the tool's reader (`tools/migration/oldsection.py`) builds that `Wiring` and checks an old wire against the old table. The old table's composite, switch, delay and resize read today's numbered names (`switch.1`): the migration names every id-rule node by today's rule before any older step reads the section (`idrule.loadable`).
- **The proper fix:** once the tests build wired frames in current words, move the unwired `Wiring` fields, the placements and the old wire table into `tools/migration/oldsection.py`, and delete the old-`Wiring` words and the unwired branches of their readers.
- **Cost while it stays:** `Wiring` and `EffectAt` carry fields a live frame never sets, and a reader of `graph.py` meets two vocabularies for one frame.

### tests-build-wirings-from-old-words

- **Where:** the test files that import `tools.migration` outside the migration's own tests (`tests/library/*_lifted.py`, `test_old_file_migration`, `test_schemas_and_ladder`, `test_schema_seven`, `test_migrate_free_run`, `test_migration_boundary`, `test_old_files_refused`): above all `tests/wiredframe.py` (the retired switch states laid over a wiring: `Shows`, `output_wires`, `section`), `tests/support/outputs.py` (`rig` keeps the old words' run for `keep_run` and `with_echoes`; `wired` lands an old section over the rig's effects), and the graph, render and media tests that hand an old `Wiring` or an unwired section to `graphmigrate.wired_wiring` or `oldsection.read`
- **What it does now:** a render or graph test that wants a run of effects builds its wired frame in today's words (`tests/frame_runs.py`: `run`, `of_fx`). The others still say their picture as an old `Wiring` (placements, a history, a backdrop, the retired switch states) or an unwired section and have the tool's migration wire it, so those tests run the migration code although they test the renderer.
- **The proper fix:** build each remaining test's wired frame in current words (`tests/frame_runs.py`, `tests/built.py`'s builders, or a section literal), and keep the migration code to the migration tests.
- **Cost while it stays:** a change to the migration moves render tests that have nothing to do with it, and the render suite cannot run without `tools/migration/`.

### old-schema-test-inputs

- **Where:** `tests/support/loadable.put` and `tests/lifted.py`, which lift a document given an older schema (or an unwired `graph`) through `tools/migration/` before writing it
- **What it does now:** the tests that write a user's file through `put` with `schema=` (or an unwired section) get it as the tool lifts it, so a load test stands on the migration rather than on a document in today's form.
- **The proper fix:** each such test writes today's document (`tests/built.py`), and a test of the lift itself moves to the migration's own tests.
- **Cost while it stays:** a test's input is the lift of an old document rather than the two or three keys it is about.

### bodymask-first-eye-first-copy

- **Where:** `hyperspace/graph.py:BodyMaskNode.polygon` (`PointCloud.placement`)
- **What it does now:** the body's joints go through the cloud's own pose on screen (one copy: the body mask takes the cloud itself, never an instancing node's copies of it) and the camera of the first scene, by number, that draws the cloud (`graph.seen_by`). A cloud copied by an instancing node, or drawn by several scenes through several cameras, is followed only as that one scene would draw the cloud alone.
- **The proper fix:** where the cloud is copied, make one polygon per copy of the instancing node it is drawn through (`MaskPasses.polygon` taking several polygons, or one pass per copy into the same target); a mask per scene where several cameras see the cloud.
- **Cost while it stays:** with the cloud copied, or seen by two cameras, the mask sits where one scene would draw the cloud alone, not on every person the audience sees.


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

### world-spin-is-plane-angles

- **Where:** `hyperspace/view.py:ShapeState` (`ang`, `body`, `held`, `three_d`, `integrate`, `angles`, `set_angles`), `hyperspace/geometry.py` (`rotate4`, `rot_matrix`, `pose_angles`, `view_angles`, `shape_world`), `hyperspace/fractal.py:turn`, `hyperspace/totem.py` (it writes `<target>.phase.*`), `hyperspace/params.py:_shape_spin` (`shape.1.phase.*`)
- **What it does now:** the shape's 4D spin is six plane angles integrated each on its own (`ShapeState.integrate`: `ang[p] += dt · speed · RATE[p] · rate[p]`) and composed in a fixed order (`rot_matrix`), apart from the pose's orientation; the 3D switch folds the 4D turn into a 4×4 `body` on the frame it changes (`held`), so nothing jumps. The phases are params (`shape.1.phase.*`), the totem writes them, and a loadable saves the six angles (`ShapeState.angles`). The pose's pair of quaternions is a 3D turn (qL = qR) only.
- **The proper fix:** the spin is a rate on the pose's 4D orientation: each frame (qL, qR) advance by the exponential of the plane rates' bivector (its left and right isoclinic halves), the 3D switch restricting that bivector to the 3D planes (qL and qR advance alike, w held) so there is no `body`; the phases become the orientation's (a saved pose's angles migrated to its quaternion pair by the tool), and the totem turns the orientation. A scene's layers turn at fractions of the orientation (its power), not of the angles.
- **Cost while it stays:** two representations of the shape's turn, converted by hand (`pose_angles`, `view_angles`, the body fold); a spin of several planes at once follows composed Euler angles, not a steady 4D rotation; a grip or a world offset cannot turn the shape in the W planes. Changing it moves every golden whose spin has non-commuting planes, so it lands with a re-record on the gate Mac.

### world-dive-off-the-pose

- **Where:** `hyperspace/fractal.py` (`Dive.z`, `.w`, `.turn`, `.shift`, `.frame`; `step`, `centre`, `go_inside`, `go_outside`, `fold_flight`, `walk`, `Walk.place`, `_offset_world`), `hyperspace/shapeframe.py:drawn_offset`, `hyperspace/app.py` (`_space`, `_fly`, `_drawn_off`)
- **What it does now:** a fractal's walk places its cells on the CPU from the shape's scale, its position (as `pan`, y down), its turn (as `yaw`, `pitch`) and the dive's own place along the eye's axis and along w (`Dive.z`, `.w`); inside, the space's turn and room placement are the dive's (`Dive.turn`, `.shift`) and the grip's flight is folded into them and into the position by hand (`fold_flight`). The scene pass draws it through the pose's scale and position (`geometry.posed_model`) with the offset in the world's axes (`world.aligned`), the form `go_inside` / `go_outside` take and give back, so `World.to_space` / `to_object` convert at each crossing.
- **The proper fix:** the dive is expressed on the shape's pose: `z` and `w` are its position's z and w (a 4D position), `turn` its orientation, `shift` its offset; `go_inside` / `go_outside` / `fold_flight` become pose operations (a compose, an inverse), the walk reads the pose, and the crossing re-expresses nothing.
- **Cost while it stays:** the fractal keeps a placement of its own beside the pose, converted at every crossing and flight; a change to how the pose is drawn must be mirrored in `fractal.walk`.

### world-pose-written-through-params

- **Where:** `hyperspace/view.py:Placed` (`zoom`, `pan`, `yaw`, `pitch`, `turned`, `turn`), `hyperspace/world.py:pose_ids`, `hyperspace/grip.py:TARGET`, `hyperspace/hands/panel.py:grip`, `hyperspace/ui_pad.py` (`poi_window`, `_totem`), `hyperspace/geometry.py` (`world_points`, `_turn3`, `turn_matrix`, `camera_px_per_unit`), `hyperspace/app.py` (`Mouse`, `_zoom_about`, `_px_per_unit`), `hyperspace/poi.py` (`_write`, `box_for`), `hyperspace/totem.py:_pan`, `hyperspace/gamepad.py:steer`, `hyperspace/render.py:field_px_per_unit`
- **What it does now:** a geometry node's pose is stored as one `world.Pose`, but it is written through its params' forms: `scale`, x and y with y positive down (a shape's `position.*`, a point cloud's `pan.*`: `pose_ids`), `yaw` and `pitch`; and the CPU turns the points by the orientation read back as yaw and pitch (`Placed.turn`, `geometry._turn3`), so a turn about the line of sight would not draw. No mover writes one: every one writes those params. The pose's z has no param. The mouse, the poi and a fitted field convert screen pixels at the world origin's depth through the camera, as if the target stood there. Every mover names its target by node id (`grip.target`, `poi.target`, `totem.target`, `Mouse.target`, `steer(target=)`), but no control sets one: the grip panel, the Poi window and the Totem controls show no target, and the mouse and the sticks have none to show, so each moves `shape.1` unless a param is set by hand or a saved look names another grip target.
- **The proper fix:** a mover writes the pose itself (a pose param group, x, y, z up, the orientation as a quaternion's rotation vector, the scale, migrated by the tool, the point cloud's `pan` with it), the CPU turns the points by the quaternion, and a screen move converts at the target's own depth through the camera of the scene it is drawn in; each mover's target is chosen on its own panel (the grip panel, the Poi window, the Totem controls, a setting for the mouse and the sticks), from the geometry nodes of the deck.
- **Cost while it stays:** a pose moved far toward or away from the camera pans by the wrong amount; a roll cannot be set; the two key spellings of a position (`position`, `pan`) live side by side.
### world-shape-is-a-singleton

- **Where:** `hyperspace/graph.py:ShapeAt` (`_FrameAt`, `n` always 1), `NUMBERED_FRAME_KINDS`, `RESERVED`, the build of `Shape("shape", …)` and the roots' `made.get("shape")`, `Scene._run`, `Shape.prepare`, `Shape.draw`; `hyperspace/graphview.py:ONCE`, `picked`, `picked_name`, `_new_node`; `hyperspace/patches.py:ONE_PER_FRAME`; `hyperspace/grip.py:TARGET`, `hyperspace/poi.py:TARGET`, `hyperspace/totem.py:TARGET`, `hyperspace/gamepad.py:TARGET` (each mover's default target, `shape.1`); `hyperspace/app.py:_space`, `_reroot`, `_fly`, `_shape_of`; `hyperspace/loadable.py` (`shape_state`, the one `state` → `shape.1`); `hyperspace/render.py:face_pic`, `_face_picture`, `_draw_cover_pass`, `draw_posed`, `want_wire`; `hyperspace/ui_graph.py:_wireframe`, `_node_side`; `hyperspace/ui_shape.py:SHAPE`
- **What it does now:** a frame has at most one shape. The picker draws it disabled once there is one (`ONCE`), a second add is refused in words, a spawned patch's shape is never renumbered (`ONE_PER_FRAME`), and the frame entry has no instance number. Beyond the graph, much that shows the shape assumes the one: the movers name their target by node id (the world object is the node's, `shape.1`), but each defaults to `shape.1` and the renderer draws the shape the deck's store holds under `shape.1`; the fractal dive (one `ViewState.dive`), a loadable's one shape state (`state` → `shape.1`), the wireframe preview, and the shape's panel, which reads `shape.1.*` whichever shape node is selected. The scene clears once and every see-through geometry draws over it, and each draw of a shape is handed its own node's faces as its `prepare` left them (`Shape.draw` reads them back by its name), so one shape drawn through several instancing nodes draws whole each time. The renderer still shares slots between shapes, so a second shape node in one scene, built by hand, draws wrongly in two ways: there is one face picture texture (`face_pic`), so a second shape's wired faces overwrite the first's; the scene's faces cover redraws the face buffer as the last shape left it and `draw_posed` zeroes the cover's counts on each draw, so the cover is the last shape's alone. The depth itself is sound: each shape outside the overlap is pixel-identical to it drawn alone, and the depth pass hides only what is behind the other's solid strokes. Shapes are not sorted against each other, so one shape's faint faces (below `DEPTH_ALPHA`, no depth written) are drawn over by the other even where it is behind.
- **The proper fix:** the shape is a geometry node like any other, any number per frame and per scene, each with its own state and pose, placed in the world by its id (`World.sync` already places any number). The scene's prepare and draw keep each geometry's face state, picture and cover contribution as its own.
- **Cost while it stays:** one shape per frame; the dive and the wireframe preview cannot be pointed at anything else.

### world-pattern-is-a-singleton

- **Where:** `hyperspace/graph.py:PatternAt` (`_FrameAt`, `n` always 1), `ONE_PATTERN`, `PATTERN_MEDIA`; `hyperspace/graphview.py:ONCE`, `CHANNEL_SWITCH_PORTS`; `hyperspace/patches.py:ONE_PER_FRAME`; `hyperspace/view.py:pattern_of`, `PATTERN`; `hyperspace/render.py` (`pattern_pic`, the one face program, seed program and pattern clock, `_face_uniforms`, `_face_media`, `_speed`, the swatches); `hyperspace/learn.py:faces_media`; `hyperspace/ui_pattern.py:PATTERN`
- **What it does now:** the faces pattern is one per frame, `pattern.1`: a second is refused in words (`ONE_PATTERN`), the picker draws it disabled once there is one, and a spawned patch's pattern is never renumbered. Its state is its node's (`view.PatternState` under `pattern.1`), but the renderer reads `pattern.1`'s (`view.pattern_of`) for every face, holds one pattern picture and one pattern clock, and the panel reads `pattern.1.*` whichever pattern node is selected.
- **The proper fix:** the pattern is a picture node like any other, any number of them, its state its own; the renderer draws each pattern node from its own state and keeps a clock per node.
- **Cost while it stays:** two shapes cannot show two patterns.

### first-scene-is-named-bare

- **Where:** `hyperspace/graph.py:PARAM_PREFIX`, `param_prefix`, `scene_name`, `_geometry_port`; `hyperspace/patches.py:lift`, `spawn` (a numbered scene never renumbered to the first); and each kind below
- **What it does now:** the id rule (`<kind>.<n>` from 1, params `<node id>.<key>` over the node-state store `ViewState.nodes`) holds for the composite, switch, delay, resize, matte, cut, segment, hand mask, body mask, point cloud, shape, faces pattern, camera and instancing node (`view.ID_RULE_KINDS`), for every effect node (its kind its file, `acid.1`), for every hands node (`hands.1`, its state a `GhostState` in the store), for every keyed node's black is clear (`<node id>.key.*`), and a media channel's params are `channel.<c>.<key>`. For the other kinds the first instance is still stored, named and handled differently from the rest. The first scene is named bare, `scene` (`scene_name`), so a patch's numbered scene is never renumbered to it (`patches.lift`, `spawn`). The first geometry port is `geometry`. Outputs are numbered from `output.1`, though output 1 alone sets the frame's size and samples.
- **The proper fix (the owner's direction):** first-instance handling goes entirely. Every node's id is `<kind>.<n>` numbered from 1, and every instance is named and stored the same way, by its node id, in the node-state store: each kind joins the id rule (`view.node_owner`, `params.NODE_PARAMS` or a declaration of its own as the effects' `fx.declare`), and the migration names it (the camera).
- **Cost while it stays:** each of those kinds carries two code paths and its own prefix (`PARAM_PREFIX`); a migration has to know every exception.

### effect-first-slot-is-the-effect

- **Where:** `hyperspace/graph.py:slot_name`, `split_slot`, `SlotAt`, `Slot`, `EffectAt.slot_list`; `hyperspace/graphview.py` (an effect's port rows, `slot_names`, `add_slot`, `drop_slots`); `tools/migration/idrule.py:node`
- **What it does now:** an effect node `acid.1` draws on as many pictures as its entry's `"slots"`. Its first is the node itself (`acid.1.image` in, `acid.1` out); each further one is `<node id>.slot.<k>` from 2 (`acid.1.slot.2`). The first slot has no name of its own.
- **The proper fix:** every slot named by the id rule from 1 (`acid.1.slot.1`), the effect node holding only the knobs and their field ports, the migration renaming every wire into or out of an effect's own ports.
- **Cost while it stays:** a slot's name depends on whether it is the first; code that walks an effect's pictures treats slot 1 as the node and slot k ≥ 2 as a `Slot`.

### canvas-and-output-ownership-tables

- **Where:** `hyperspace/graphview.py:OWNERS` and its owner functions, `params_of`; `hyperspace/patches.py:_param_rows`, `EYE_KEYS`; `hyperspace/graph.py:PARAM_PREFIX`, `param_prefix`; `hyperspace/params.py:PATCH_GROUPS`, `SHARED_META_GROUPS`, `part_of_id`
- **What it does now:** an id-rule node's (the shape's `shape.1.*`, the faces pattern's, a camera's and an instancing node's among them), an effect node's, a hands node's and a channel's params and every keyed node's black is clear are read off their ids (`view.node_owner`), with no table. The params not under the id rule still say their owner in tables: `OWNERS` (the canvas's ports) sends an output's `output.<n>.*` and the canvas's `output.canvas.*` to their nodes by a rule over the id; `patches._param_rows` restates the canvas's for patch membership through `PARAM_PREFIX`, which maps the canvas to `output.canvas`. Which part a param belongs to (the patch or the meta controller) is decided by its group (a per-node param is the patch's whatever its node).
- **The proper fix:** every kind under the id rule (`first-scene-is-named-bare`), so ownership is read off the id and these tables go; which part a node belongs to is a property of the node.
- **Cost while it stays:** each table must be kept in step by hand (a test holds two of them equal).

### overloaded-words

- **Where:** throughout `hyperspace/`; the sites are named below
- **What it does now:** a few words still name more than one thing. **shape**: the catalog record (`geometry.Shape`), the render node (`graph.Shape`), the world object, a MIDI desk's controls (`desk_shape.Shape`), the grip's inertia factor (`grip.shape`, `Joint.shape`, `shape_clutch`) and a document's form (`patches.*_SHAPE`). **view**: the deck state (`ViewState`), an output window (`outputs.View`), the shape's drawn angles (`geometry.view_angles`, `shape_view`). **eye**: the hands' calibration eye ("reference eye") and `geometry.eye_matrix`, a camera's view-projection. **instances**: the instancing node (`instances.<n>`, its copies), node instances (`is_instance_id`, `fx.instance_of_name`, a graph entry's `"instance"` number) and GPU instance rows. **geometry**: a port type, the `scene.geometry` port (which takes many), a hands layer's and a readout's hands input, and the catalog module. **world**: model space in `geometry.world_points` and `shape_world`, the world of `world.py`, and the `world.*` meta group holding one trigger. **hands**: the hands node `hands.<n>` and the world's palm puppets (`world.HANDS`); the node's params (`hands.<n>.*`) and the Leap tracker's settings (`hands.<setting>`) share the head. **orbit**: a camera's orbit strategy, and copy and media motions. **readout** and **guide**: one thing (`hands.guide`, `Readout`, `Output`'s `readout` input). **layer**, **frame** and **preset** each name three or more things. "scene" means only the render scene node, and its pass: the catalog's are compound shapes (`geometry.compound`, `shapeframe.Compound`), an output's picture mute is `output.<n>.picture`, the shape's draw is `Renderer.draw_shape`; the sticks' default job is steering (`gamepad.steer`), and what undo puts back beside the shape's placement is the dive's framing.
- **The proper fix:** one meaning per word across the code, the ids, the UI and the docs; a rename of a stored form (`graph`'s port names, a `world.*` id, the hands tracker's settings) through the migration, each stored surface lifted and the old form refused in words.
- **Cost while it stays:** names mislead readers and agents, and a rename of one meaning risks hitting another. Each of these is a wide rename of code-only names or of stored ids that every library file and machine table holds, for no change in behaviour.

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

### seq-length-normalized-rows

- **Where:** `hyperspace/sequencer.py:register` (`seq.length`, 1–`STEPS`), read by `hyperspace/routing.py` desk set rows and macro destinations through `set_norm`
- **What it does now:** `seq.length` spans 1–16. A desk set row or a macro endpoint on it stores a fraction of that range, so one saved while the range was 1–8 now picks a different length (3/7 picked four steps, and now picks seven). A patch's own `seq.length` value is in steps and loads unchanged. No factory row or library patch targets it.
- **The proper fix:** a bindings schema bump whose lift tool rewrites every stored normalized value on `seq.length` through the old step count into the new range, with a test that loads an old table and fires the row.
- **Cost while it stays:** a user's own desk button or macro on the length plays a longer pattern than it did, until it is re-set.

### band-rig-one-shape

- **Where:** `hyperspace/bandrig.py` (`ROUTES`, `look_doc`), `tools/band_rig.py`
- **What it does now:** the band rig's players are voices on the one shape a frame may hold (`world-shape-is-a-singleton`): drums drive its scale, position, speed, faces and tilt, the bass the W turns, the guitar the 3D turns, the vocals the phases, the backing track the copies. Each analyzer keeps the default six bands and every route picks its lane by what that band hears; the group cannot carry an analyzer's band layout or strips (`band.<id>.*` are the show's), so a mic is not tuned to its instrument.
- **The proper fix:** after several shapes land, one shape per player, each its own state and pose, the rows retargeted from `shape.1.*` to `shape.<n>.*`; an analyzer device's band layout and strips carried by the group that brings it, so a kick's bands sit on the kick.
- **Cost while it stays:** the players share one body, so a hit from one reads on all of it; a kick's fast lane is the default bass band at 98 Hz, not a band tuned to the drum, and a sustained player's lanes are as slow as the default strips make them.
