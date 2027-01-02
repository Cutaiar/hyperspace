# Hyperspace — architecture

The map of the system: what the parts are, the order a frame runs in,
who may write a parameter, and which test holds each boundary.
How to run, tune and change things is in [`ENGINEERING.md`](ENGINEERING.md);
the reasons behind the calls are in [`DECISIONS.md`](DECISIONS.md) and
[`DECISION-REGISTER.md`](DECISION-REGISTER.md); what is known to be wrong
is in [`AUDIT-2026-09.md`](AUDIT-2026-09.md). The shape of the code as of 2026-10-27 (types,
contracts, where the big files could split, how far the UI is from decoupled) is recorded in
[`AUDIT-STRUCTURE-2026-10.md`](AUDIT-STRUCTURE-2026-10.md), re-measured 2026-11-06. It's a record, not
a plan: [plan 58](plans/58-wave-5.md) §6 rejects its splits and its UI phases, and its header says why.

Two questions this file answers on its own:

1. **Where does a controller's value go each frame?** — §2 and §3.7.
2. **Who may write a parameter?** — §3.2.

[`ARCHITECTURE.html`](ARCHITECTURE.html) is this file's visual companion —
the same component map, frame order and writer classes as a diagrammed page,
plus the band-to-plane map. Open it in a browser.

When a boundary, the frame order or the control model changes, change
this file **and `ARCHITECTURE.html`** in the same PR. Paths are relative to
`hyperspace-python/hyperspace/` unless they start with `tests/` or `docs/`.
A reference is a symbol or a test name, never a line number.

---

## 1. Component map

Hyperspace is one Python process: a parameter **registry** in the middle,
**sources** that feed a **routing table**, a **render stack** that reads
the registry's live objects, a **panel** that edits the registry, and a
**library** that saves and loads it. The graph and the table are edited
through the **edit layer** (`graphview.Edit`), the engine's own verbs,
which the panel calls and which every other client of the engine will
(DECISIONS, "The control API"). `app.py` builds everything once and
runs the one frame loop.

```text
 keys · mouse · devices' rows (pad, MIDI desks, OSC hits) ──▶ Param.set* ──▶ BASE ─┐
 panel widgets · loadable patches · undo ─────────────────────────────▶ Param.set* ──▶ BASE ─┤
                                                                                    ├─▶ Registry.apply() ─▶ live objects ─▶ render stack
 audio lanes · LFOs · envelopes · the sequencer's lanes · devices' feeds ──▶ Router.modulate ─┤  (once a frame)  (ViewState,    (reads only)
                                              (one performer row per param) ▶ OFFSET     │                  FxState, …)
                                                                                         └─▶ sinks (bridge out, hands-daw): effective values out
```

| Component | Modules | Owns | Writes | Boundary (held by) |
|---|---|---|---|---|
| **Registry** | `params.py`, `tapers.py` | every `Param`: id, kind, taper, flags, base, this frame's offsets; the base chase held (`Registry.base_chase`, plan 52); each deck's dial readings (`declare_dial`, `dial_id`, `Registry.dial_modes`, and `MetaRegistry.dial_launch`, row 729) | the live objects, once a frame, in `Registry.apply()` | never imports `midi`, `bridge` or `dream` (`tests/registry/test_import_walls.py::test_the_leaves_import_nothing_and_params_no_adapter`, `tests/render/test_boundary.py::test_the_core_never_imports_the_dream_worker`). It does import `fx`, `ghost`, `geometry`, `bands` and `bandshape` for their state classes and constants |
| **Routing table** | `routing.py`, `routing_sources.py`, `modgraph.py`, `modifiers.py`, `listening.py` | `Binding` rows, `meta.desk` in this Mac's store (`routing.DeskPlace`) (the meta controller's controls), the referee, the desk's layers, the macros, the loadable patch's modifiers (`Bindings.modifiers`) and listening tags (`Bindings.tags`, §3.8a), the per-frame modulation pass — the table as a graph in dependency order (`Router.modgraph`; `modgraph.py` the leaf that sorts it, `modifiers.py` the leaf that steps a modifier); what the sources said this frame — feeds, labels, rests, gates, names, the device registry, the source feel, the clock — in `routing_sources.Sources` (plan 44 D2: shared, fed by the devices and the analyzer), each deck's `Router(reg, table, sources)` the evaluator over it | offsets, through `Router.modulate` → `Param.modulate` (the only call site in the package); bases for key / pad rows (`routing.act`) and macro base subscribers | imports nothing above it — no `ui`, `app`, `hands`, `midi`, `bridge`, `learn`, `dream`, `hotreload`, `library`; `routing_sources.py` below `routing` (no `routing`, `params`, `devices`; it writes no param), and it alone imports `glfw` and `gamepad`, lazily, to resolve key and pad names (`tests/routing/test_import_walls.py::test_routing_imports_nothing_above_it_and_pulls_in_no_adapter`, `::test_the_shared_sources_write_no_param`, `::test_routing_imports_nothing_above_it_and_pulls_in_no_adapter`, `::test_only_router_modulate_calls_param_modulate`) |
| **Learn** | `learn.py` (with `row_for`, what a wire lands; `clutch_of`, a `turn` row's default gate; `land_moved` / `move_route`, a re-pointed room or turn row landing as `row_for` would) | the armed param and what it waits for, the held Replace / Keep question, the picked desk control, Unbind | table rows, through the table's edit doors | imports only `undo`, `params`, `routing`; the device profile and the device registry (what can be armed, the sink ports) arrive as arguments (`tests/learn/test_desk_learn.py::test_a_desk_control_learn_binds_one_patch_row_with_no_file_and_no_adapter`) |
| **Devices** | `devicecatalog.py` (every supported device type, how a found unit is recognised, its role), `sources.py` (the programs that read hardware, as the engine hears them), `computers.py` (the other computers whose programs are let in), `midisource.py`, `kinectsource.py`, `audiosource.py`, `padsource.py`, `leapsource.py`, `oscsource.py`, `rekordboxsource.py`, `camerasource.py`, `ndisource.py`, `syphonsource.py`, `syphonsink.py` (those programs, each in its own process: MIDI controllers, Kinects, sound inputs, pads, the Leap, OSC, Rekordbox's tempo and beat, cameras, NDI, Syphon in and out), `lights/source.py` (the lights program, over `lights/sacn.py`, `artnet.py`, `usbpro.py`, `udp.py`), `sourcewatch.py` (what keeps them running), `detected.py` (what is plugged in, `Detector`, and the registry's store, `DeviceSet`), `devicesettings.py` (this Mac's settings per role), `deviceentry.py` (a device entry checked, its kind's defaults filled in), `devices.py` (the `Device` protocol, `Port`, `DeviceRegistry`, the kind table and each kind's words for the SYSTEM page, a class's `kind_words` read through `kind_words`, `PointCloud`; the pad's `schemes_for`, `SINKS`, `pad_effects`, plan 42), `AudioInDevice` (an audio interface's channels as a source bus the analyzers listen to; it feeds the Router nothing), `AnalyzerDevice` (one of the meta controller's analyzers, a view on its engine `Listener`: its role is its id, `name` what it is called; no controller, `Base.controller`, so no player holds it and `holders` skips it; every analyzer is one of these — there is no other), each kind's adapter: `midi.py` + `apc40.py` / `generic.py` (+ `idle_lights.py`, a desk's idle animation, and `idle_effects.py`, the whole-desk patterns it can play; `desk_heard.py`, a generic desk's knobs and faders as heard), `gamepad.py`, `hands/` (`hands/device.py` the wrapper), `bridge.py`, `osc.py`, `surface/wire/server.py` (the control API's server, which feeds and delivers nothing: its clients' batches land through `DeviceRegistry.clients`), and the host's own `app.Keys` / `app.Mouse` | every input and output the registry's store lists (`detected.DeviceSet`: what is plugged in, the app's own, the meta controller's own devices and analyzers, each detected or own entry with this Mac's settings for its role laid over it, `devicesettings.over`), each opened behind its entry with its pickup state and a status line; the device set's watch and retry; the point clouds (`DeviceRegistry.clouds`), the bodies fitted to them (`DeviceRegistry.body`) and the people found in a depth sensor's picture (`DeviceRegistry.people`) | MIDI rows / pad buttons / OSC hits / keys / mouse: the **base** (scene-setter slot); hands, bridge `ext`, the pad's axes, OSC axes: only `Router.feed` (feed slot); sinks read effective values after `reg.apply` and send them out, writing nothing | `devices.py` is the one importer of every adapter module, each inside its device's `open`; the core never imports `midi`, `bridge`, `osc` (above, and `tests/host/test_frame_order.py`); routing and learn are handed the registry as an argument (`Router.use`, `Learn.devices`); `hands/core.py`, `signal.py`, `tape.py` import nothing from the package and `hands/device.py` and `hands/panel.py` are the only pieces that know the host (`tests/devices/test_import_walls.py`); only `osc.py` and `devices.kinds()` name the OSC device (`tests/devices/test_import_walls.py::test_only_osc_py_and_the_kind_table_name_the_osc_device`) |
| **Audio source** | `audio.py`, `analysis.py`, `analyzer.py`, `bandshape.py`, `bands.py`, `tones.py` (and the tests' `offline.py`) | this Mac's source buses (an `audio-in` device's channels, the mic's, the file's, the mix, and `audio`, AUDIO's pick of them), capture or file playback, the FFT, every analyzer device's N band lanes (`Listener`) and, for one that hears notes, the note it hears | each analyzer device's lanes fed as `lane@<id>`, its note as `tone@<id>`, and their names (`AudioEngine.publish`); the analyzer a desk controls, the lowest id's (`AudioEngine.controls`) | imports only itself, `tapers` and `motion` (`tests/audio/test_import_boundary.py`) |
| **LFOs, envelopes, sequencer and clock** | `modbank.py`, `lfo.py`, `envelope.py`, `sequencer.py`, `tempo.py`, `rekordboxlink.py` | the modulator banks (plan 31: voices by stable id, up to 16 a bank) — the LFOs (none in a new patch, each added as a node; LFO 1–4 in a file with no `"lfos"`) and the envelopes (AHDSR, 1–5 always there for the sequencer's lanes); the step sequencer (five lanes × up to sixteen steps read off the clock); one tap-tempo clock with its trigger epoch, which may follow Rekordbox (`rekordboxlink.Session`) or a DAW's transport (`tempo.Daw`) | `Router.feed("lfo" / "env" / "seq", …)`, their labels and rests (`seq`'s lanes are trigger kinds); the sequencer queues envelope fires stamped with each step's time | `modbank`, `sequencer` and `tempo` import nothing from the package, `lfo` and `envelope` only `modbank`; registry, router and clock arrive as arguments, and the clock reaches its link duck-typed (`tests/modulators/test_boundary.py`) |
| **Render stack** | `geometry.py`, `shapestore.py`, `catalog.py`, `glyphs.py`, `fractal.py`, `fractal_gl.py`, `copystamps.py`, `ladder.py`, `shapeframe.py`, `view.py`, `field.py`, `flight.py`, `sandbox.py`, `graph.py`, `render.py`, `glsl.py`, `fx.py`, `masks.py`, `dream.py`, `segment.py`, `ghost.py`, `handmesh.py`, `surfaces.py`, `outputs.py`, `overlay.py`, `shaders/` | GL resources, `ViewState`, the shared camera (the eye, `eye.*`), the render graph (below), the instance field, the flying cameras' aircraft (`flight.py`) and their sandboxes (`sandbox.py`), the frame history, the dream worker, the segment workers and the mask passes (plan 39), the faces' picture, the one wall clock (`Renderer.now`) | the screen; `ViewState.integrate` writes each shape's spin and each flying camera's pose directly | reads parameters, never writes one: `render.py` and `fx.py` import no `params`, `routing`, `library`, `preset`, `undo`, `control` (`tests/render/test_boundary.py::test_the_render_stack_imports_no_registry`); `outputs.py` imports `moderngl`, `glsl` and `surfaces` (a leaf: numpy and the standard library, `tests/render/test_surfaces.py::test_surfaces_is_a_leaf`) only (`tests/render/test_boundary.py::test_outputs_imports_nothing_from_app_ui_or_params`); `dream` is imported only by `app._open_dream` behind `[dream] enabled` and is the one module that imports `torch` at its top (`tests/render/test_boundary.py::test_the_core_never_imports_the_dream_worker`, which reads `segment.py`'s top-level imports too); plan 39: `masks.py` (the mask passes) imports `moderngl`, `numpy` and `glsl` only (`tests/graph/test_segment.py::test_the_worker_is_fed_what_moved_and_reached_only_through_the_renderer`), and `segment.py` (the segment worker) is imported only inside `Renderer.segmenter`, on a segment's first need — never by `graph.py`, never on `import hyperspace.app`; Vision, `objc` and torch are imported inside the worker's first job (`Backend.open`) |
| **World** (plans 59, 60, 100) | `world.py`, `grip.py` | the world objects (`World.objects`): every geometry node and camera of the on-air deck keyed by its node id (`shape.1`, `cloud.<n>`, `hands.<n>`, `camera.<n>`; its kind read off the id, `kind_of`), placed once a frame by `World.sync` from `app.placements` (each node's pose: a shape's and a cloud's `view.Placed.pose`, a camera's `CameraState.pose`, a hands node's `ghost.calibration`), and the tracker's palms `hand.left`, `hand.right` (puppets); each a `WorldObject` with a `home` (its node's pose) and an `offset` `Pose`, drawn at `World.placed` (home ∘ offset) — the renderer reads each geometry there: the shape (`Renderer.pose_shape`, `shapeframe.drawn_offset`), a point cloud (`PointCloud.placement`), a hands node (`Hands.run` → `Ghost.settle`'s offset); `world.aligned` / `unaligned` turn an offset between its home's frame and the world's axes about the home's position (what `geometry.posed_model` composes after the CPU's turn, and the fractal's crossing form); `pose_ids` names the params a mover writes a node's pose through — and the registries keyed by them — `bodies` (`Body`: velocity, drag, an inertia fixed in the body, `boxed` / `place` for the box), `joints` (`Joint`: the hand rig's spring-damper and its inertia clutch), `puppets` (`Palm`), `clip` (empty); the hand rig's physics (`World._joints`, a rigid body stepped as its angular momentum, `World.box`, `spring_of`, `shaped_inertia`, `rot3`); `WorldObject.bounded` and `World.to_space` / `World.to_object` (a fractal shape crossing between an object and the space a view is inside, its offset, body motion and joint's hold re-expressed so nothing moves, `app._space`); `grip.py`: `GripState` (its `target`, a node id), `grip.register` (the `grip.*` patch group, each deck's: `Deck.build`, `headless.make_app`), `grip.apply` (the on-air deck's grip onto its target's body and joint, the two clutches, a new look or a new target sent home, once a frame), `grip.lanes` / `grip.publish` (the `grip:*` lanes), `lane_closed`, `clutch_of`, `shape_clutch_of`; `Pose` (a 4-vector, the pair qL, qR, a scale; 3D is qL = qR); `World.default` (the palms), `World.frame`, `World.offset`, `World.reset`, `World.targets` (what a hot reload re-classes), `register`; the quaternion helpers `qmul`, `qconj`, `qnorm`, `qexp`, `qlog`, `quat_of`, `left_matrix`, `right_matrix` (`world.reset`, a shared meta trigger). One world on the host, every renderer's (`Renderer.world`) | the poses, in `_step_world` (step 13a); nothing in the registry but through `world.reset`; the renderer sets `World.box` from the scene drawn (as the poi's) | `world` a leaf: imports nothing from the package (`tests/world/test_objects_and_registries.py::test_the_world_and_the_grip_import_only_what_they_may`); `grip` imports only `world`, the lanes and the registry duck-typed; the renderer reads it duck-typed (`Renderer.world`, `World.offset`), and an identity offset is the matrix of the pose's scale and position, byte for byte (`tests/world/test_drawing.py::test_the_default_world_draws_every_frame_byte_for_byte_as_none`); a turned offset turns a 3D shape's depth cue (`geometry.turned_depth`) |
| **Graph** (in the render stack) | `graph.py` | the frame as nodes — geometries (the shape, the hands, a point cloud), the scene, the guide, composites, one effect node per effect instance the loadable patch wires (wherever its wires put it: onto the faces, the pattern, a composite, an output or an `aux`), the pattern and switch nodes, the masks (plan 39: `matte`, `cut`, and `segment` with its `fg` / `bg` / `mask` pins), the history, the outputs — built by `build_graph` from the renderer's `Wiring` alone (a loadable patch's `/7` `graph` section, every edge a wire; a window's ports its own wires, else All outputs' by the meta controller's bus cables), the listed clouds and the effect files present, evaluated once a frame in dependency order; node instances (`ghost.2`, an effect node `acid.2`), the graph JSON's reader (`read_graph`, `NODE_KINDS`) | the screens, through the render stack's passes; nothing in the registry | imports `moderngl`, `numpy`, `geometry`, `outputs` and the node words of `nodespec` only — no `params`, `routing`, `library`, `preset`, `undo`, `control`, `devices`, and neither `masks` nor `segment`, `Vision` or `torch` (plan 39: the passes and the worker are reached duck-typed, `frame.r.mask_passes()`, `frame.r.segmenter(name)`); node methods are `run` / `paint` / `draw` / `image` / `depth`, never `apply`, `modulate`, `snapshot`, `set_value` (`tests/graph/test_boundaries.py::test_graph_imports_only_the_render_stack_and_names_no_write`); the device registry reaches it duck-typed (`Renderer.cloud_source`) |
| **Panel** | `ui.py`, `ui_*.py`, `hands/panel.py`, `control.py` | the panel as a client of the control API (`ui_client.PanelClient`, `panel.client`, made by its process's main, `panelmain`, on a session the engine puts on the meta controller's panel pointer, with `pictures=`, a `media.remote.Pictures` (`for_this_mac(ctx, tap=)`), which the client hands every picture whose answer is a texture (`Pictures.owns`: all but `hue`) and runs first in `frame`; each frame it reads what the engine's launch found (`Surface.launch`, `PanelHost.take_launch`: the config's error and notes, the dream's error, and whether to open the start screen, true for the first session to ask and no other); the panel main paces its loop by `media.remote.Pacing` (`--pace`, else this Mac's `panel.pace` in `machine.json`, `panelmain.pace_of`, a word made a pacing by `media.remote.pacing_of`; `paced`, the default, sleeps `Pictures.wait()` before each frame with the swap not waiting on the display; `vsync` and `late` swap on the display's refresh, `late` reading the pictures after the pages drew, before the render, `Pictures.read`; `shown` is `paced` while `Pictures.shown`, `vsync` while not) and makes the canvas's `outputs.CanvasTap` itself, `replay.grab` after its render as the app does; the client's `share(kind, id, ids, page)` is `Surface.share_picture`: a mirror of the ids a frame reads, fed by its fast feed and read at once the first time, `entry` / `base`; `send`, a batch landed in the next scene-setter slot; `ask`, a batch whose reply the page acts on (a question asked or answered, a graph verb), queued the same way and handed back as an `Asked` settled at the panel's frame after it lands (`PanelClient.hear`), so nothing the panel asks lands outside the slot; `would`, a batch asked dry as a read, latest-wins, one in flight (`ui_client.Dry`); `drag`, a gesture begun by a drag's first write and ended once let go and `linger` seconds have passed with no write; what a frame wrote read back until it lands; `describe(pid)`, a param's description, kept until a `graph`, `params`, `patch` or `gap` event or the panel's move to another deck, an enum whose choices move asked again each frame; `view(pid)`, a `ParamView`, the description and the mirror's entry read under the names a `Param` gives them (its position, norm, readout, steps, choices, effective value in its own units, `value`, and both maps between norm and value, a taper's from its detents); `shape(i)`, what the shape catalog says of a shape node's form (`Surface.shape`); `owner(pid)`, who performs it, read at once for a tooltip; `armed()`, the id a Learn is armed on, read once a frame, for a trigger's Learn frame; `tempo()`, the clock's reading (`Surface.tempo`), read once a frame; `effect(name)` and `effect_ends()`, an effect node as its strip reads it and where the effects end (`Surface.effect`, `effect_ends`); `sequencer()`, the sequencer's reading (`Surface.sequencer`), read once a frame; `ui_client.of` answers the client the panel's host gave it, else None (a test of a page or a tool's screenshot gives a panel one over its own handles, `tests/support/local_client.py`); `alerts()`, `dream_rate()` and `lane_planes(scheme, i)`, read at once: the red banner (its dismiss the `dismiss` verb, landed the next frame), the status line's dream rate and a meter's tooltip; `frame(panel)`, first in `Panel._draw`; the pages on it so far: `ui_palette`'s, `ui_fx`'s and `ui_tempo`'s reads and writes (the tempo block: the clock from `tempo()`, a tap and **one** a `press`, the link the `link` verb; the sequencer's beat light reads the same reading), `ui_instances`' reads (which rows show, by the effective values `ParamView.value` reads), `ui_shape`'s reads, `ui_spectrogram` whole (its history and its bands by the feed's streams, its drags `drag` gestures), `ui_interface`'s reads and edits (an interface's analyzers, through `PanelClient.interface`, `editable`, `band_patch` and the device verbs, each sent with `heard`, the reply's words the pane's), `ui_analyzers` (an analyzer through `PanelClient.analyzer`, `analyzers`, `band_patches` and `band_patch`; its bands added, removed and opened and its band patch opened and saved by the analyzer verbs; its knobs the param widgets; its meters `Panel.meters`, drawn by analyzer id off the `meters@<id>` feed, a click the ``open_band`` verb or, on the analyzer the desk controls, a `set` of `band.select`), `ui_lfo`'s tempo, `ui_knob_lab`'s switch, `ui_strip` (the library's read and verbs), `ui_loadable` (the PRESETS page, the module strips' lists, GRAPH's deck-row new, save and duplicate and the trash: the library's reads `library`, `listing`, `trash`, `lines`, `files` and its verbs, duplicate a ``save_new`` with no name, the save `preset.save_new` presses), `ui_browse` (the library's files read, `load` off air and `save_as`, the key reads; its file dialogs the panel's own; its warnings on the status line through `PanelClient.warn`), `ui_effect_picker` (the effect files and their pictures), `ui_playlist` (the playlist's read and verbs), `ui_seq` (the SEQ page: the grid, the playhead, the lanes and the envelope strips drawn from `sequencer()` (`ui_seq.reading`, an envelope of it `ui_seq.voice`) and the pure `adsr` leaf, a step, the length, a lane's mute and envelope `set` commands through the param widgets' own `_press` and `_set`, `+ env` and × the bank's `add_voice` and `remove_voice`), `ui_pattern` (the faces pattern: what drives an input and a source's name by the table's reads, a `+ <source>` by `route`, which asks Replace / Keep when a performer took the input first, its swatches by name, "all neutral" one batch), `ui_routing`'s writes (a route's add, switch, source, target, feel, op, depth, rest, scale and gate, a desk row's target and ×, a macro's label and subscribers, a modifier's add, inputs and × by the table's verbs, `edit` queued (its reply heard at the panel's next frame) and `drag` for a held slider or a typed label; the Replace / Keep and pair questions those verbs ask drawn and answered by `answer`; a sink's switch and × by `enable` and `unroute`; its routes, macros, modifiers and sinks drawn from the routing read, `PanelClient.routing`; its desk and meta controller sections from the desk lines, `PanelClient.desk_lines`; its head from the library's reads (`library`, `lines`: the patch, its dot, the desk rows the load dropped, a load's error), the Learn's (`learn_state`) and the routing read's notes, save and as by the library's `save` and `save_as`; its param combos and "Route a lane here…" from the params read by rule, `PanelClient.params`; a route GRAPH hands it by its key and a modifier by its id; a deck with no router, the routing read's `router`, draws no page; the modal, `ui_routing.modal`, draws every open question from the engine's (`PanelClient.questions`): a spawn's sheet, a device removal, and a Replace / Keep or a pair's overlap whoever asked it, a client's ``route`` or ``connect`` or a learn, answered by ``answer``, the words said on the status line, `PanelClient.note`), GRAPH's cables (`ui_graph.connect`, `disconnect`, `insert_modifier`, `route_from`, `route_from_new`, a node let go on a cable `put_onto`, a field's depth, the stub's picker `land`) by the cable verbs, queued to the slot and what each says heard at the panel's frame after it lands (`PanelClient.ask`, an `Asked`), a cable named by id under the view's epoch (`ui_graph.cable_send`); a drag held asks ``connect`` dry as a read each frame (`PanelClient.would`: latest-wins, the answer for the pins under the pointer once it has come back, a frame or two after they are reached, allowed until then); the drop's highlight by `PanelClient.onto_refusals` and the stub's picker by `land_choices`, `hands/panel.py` (the HANDS page: the setup's axes and what the tracker sees by the hands read, its settings and the ghost's params through the mirror and commands, "mirror" one batch of sets, a hand row's gate by `gate`, solo, the sweep and the room's levelling by the tracker's verb, a ghost's error by `render_error`; the grip's two clutch fields a `set` by `text` through the mirror, typing held as one drag), `ui_media` (a channel's side pane, its bin and the library picker, the missing-media chip, OUTPUT's NDI out and Record, SYSTEM's media sound: the media reads and verbs, the param picture and the thumbnails by name) `ui_desk` (the desk diagram: the client's `desk()`, `desk_control()` and `desk_offer()` drawn over the pure `apc40spec` layout; a pick, its letting go and a click that completes an armed learn the Learn's `pick` and `complete` verbs, an offer's item `map`; the status line lets go through `ui_desk.let_go(panel, client)`; `ui_desk.text` and `_edge` still work a pad row's words and node mode out in the panel's process, DEBT `desk-words-for-the-pad`) `ui_desk` (the desk diagram: the client's `desk()`, `desk_control()` and `desk_offer()` drawn over the pure `apc40spec` layout; a pick, its letting go and a click that completes an armed learn the Learn's `pick` and `complete` verbs, an offer's item `map`; the status line lets go through `ui_desk.let_go(panel, client)`; `ui_desk.text` and `_edge` still work a pad row's words and node mode out in the panel's process, DEBT `desk-words-for-the-pad`) and `ui_feel` (a feel's shape and live plot, drawn from `motion`'s pure curves and settle times and the `Motion` its caller hands it); `ui_pad_lab` and `ui_pane`'s settings (the `panel` namespace of `machinestore`) reach nothing window and its readouts: the pad as the engine's; `ui_camera`'s reads (where the orbit stands the camera worked out panel-side from the mirror's values, `ui_camera.orbit_position`, the position of `view.orbit_pose`: `tests/panel/test_camera_pane.py`); `ui_pad` and its and `ui_pad_views` (the pad window and its readouts: the pad as it reads now, its rows on the deck, node mode's fill, the dials, the quiet stick and the totem's and the poi's state by the `pad` read, the controls' places and glyphs from the pure `pads.layout`, a click on the totem's or the poi's word a `set` command; the Poi window's dials and switches through the param widgets, its target through `ui.Panel._target_combo`); `ui_kinect` and `ui_kinect2`, which draw the `kinect` read, keep the body or the people asked for by `kinect_ask`, set the sensor and its trackers by the `request`, `place`, `fit` and `people` commands, and read the crop quads by `cloud_crop` and land them by the graph verb `crop`, drawn from the pure `kinectspec`, `kinect2spec`, `cropquads` and `bodyspec`; `ui_players`, the player board: who holds what, each duty's deck and what ⌘Z over the board said are the client's `players` read, and each move (a duty, a controller given) a players verb sent with `heard`, its words said when the reply lands, on the status line through `PanelClient.note` (`warn` for a move `meta.players` did not keep); and the param widgets, `ui.Panel`'s AUDIO page (`_page_audio`: the `audio_source` read, a track by ``play_file``, a dialog that would not open on the status line) SYSTEM's status lines (the reloader's, the stall log's, the GPU blocks, the devices and what the patch wants of them, the outputs published out and the desk log: the `status` read, once a frame; the library's place: the `lines` read's `where`), its gamepad feel (the `feel` read drawn as a `Motion`, a spring picked by `_choose`, its live plot the `pad_feel` read) and the sticks' dials (`_dials`: the `pad` read's `dials`, `dial_names` and raw `axes`), the OUTPUT page (`_page_output`, `_output_blocks`: the `outputs_page` read, each output's block in words; the status line's black outputs, the `black_outputs` read; a picture combo, `_picture_combo`, its picks the `picture_choices` read and a pick the `picture` verb by name, its words a frame later), `ui.Panel`'s `_slider`, `_fader`, `_row`, `_combo`, `_shape_combo` (its groups the `shape_menu` read), `_check`, `_button`, `_lit_button`, `_target_combo` (a mover's target: the `movers` read, a `set` by `text`) and `_path` (a file path's name, cleared by `text`), their tooltip, modulation ghost and dot and Learn frame, `ui_fields`' slider, knob, pad, switch, toggles, select and button fields, `ui_displays`' rows (the `displays` read; a target and a tick are display verbs), and `ui_surface`, a display's surface editor (the `projection` read, its row parsed by the pure `surfaces`; a choice a `surface` command, one step on the meta stack, a drag's frames `held` drafts under one `drag` gesture, one batch a frame, its let-go the choice; what the projector shows, the editor open or closed, a `surface_editor` command; the selection, the mode and the drag under way the panel's own, `ui_surface.Editor`, dropped when the row changes by anything reads now, its rows on the deck, node mode's fill, the dials, the quiet stick and the totem's and the poi's state by the `pad` read, the controls' places and glyphs from the editor's own choice: `tests/host/test_surface_editor.py`): the param menu's Learn items, Unbind, sinks and a desk pick send Learn's verbs (`Panel._learn`, `_arm`), and its lines and items read what drives the drawn param and the one it stands for by `rows` (`PanelClient.target`, an alias's target at once) and the Learn by `learn_state` (the hint, the sides a hand learn offers, the pad, the sink ports, the wants); the status line's message slot (`Panel._message`) reads the library's `lines`, `undo_said` (an undo's or a redo's line, "undid: <step>" by `ui.undo_words`, held while it is `standing`) and `learn_state`, its dim the `output.dim` view, its name the strip's read, a click on an armed learn's line sends `disarm` and on a pick's `ui_desk.let_go(panel, client)`, SYSTEM's learn line reads `learn_state`, and the status line's reload line the `status` read's `reload`; each widget reads a `ParamView` (`Panel._view`, `_view_of` for a param a page still holds) and writes a `set` or `press` command (`Panel._set`, `_choose`, `_press`), a held control's writes one `drag` gesture keyed by the control, so a drag is one undo step; their fader marks are the description's; and the panel's own GRAPH layout, `PanelClient.layout` / `ui_client.layout_of`, a `ui_client.Layout` over the engine's layout maps as the graph read carries them (each named by its owner's token and its serial), which a drag, a node the picker brought on, a group's drag, a hand put down and the tidy write, never the engine's map: no command, no undo step, nothing another panel sees; its entries over a map are put by when a load moves the map's `layout_serial`, and are its own again when an undo of the load puts the serial back (the undo marks carry it); an entry over a node the engine has placed anew since gives way to the engine's place; GRAPH's save as patch carries this panel's positions of the group's nodes in its ``save_patch`` command, and every save of the loadable patches (``save``, ``save_as``, ``save_new``; duplicate is ``save_new`` with no name) this panel's entries over the loaded patch's map and that map's token and serial, `PanelClient.send` adding them, `saved_layout`, written only while the deck's map is still that one; once its entries over either map change it tells the engine, ``keep_layout``, never over a map it has no entry of its own on until it has told of it (`PanelClient._keep_layout`, first in its frame), which a save no client asks for, the desk's, a key's, a press of `preset.save_new`, and the meta controller's own write), imgui state, **its own navigation** (`ui_nav`: the side pane's view `Panel.page` and its history, whether the panel, the cheat sheet, the desk and pad diagrams are up, the pad's readout — none a param of the engine's, DECISIONS "Navigation is each panel's own UI state"; moved by the panel's own rows, `<home>/navigation.json`, `hyperspace.navigation/1`, which the app never writes, the factory's when there is none, a file it does not read refused in words and left alone; its key rows each frame from its window's keys, a chord settled over both tables, `Router.keys(beside=)` / `ui_nav.keys(beside=)`; its chords (⌘V, ⌘[ / ⌘]) claimed on those keys, `ui_keys.claim`, before any row hears them (the engine claims the same ones pressed in a render window, `surface.keys.PANEL_CHORDS`); its window's keys, in a panel process and in the app's own, read by `ui_keys.Reader` (GLFW polled with sticky keys, so a tap between two frames is one press) and sent once a panel frame as a `keys` message, `ui_keys.frame` / `PanelClient.keys`, its own rows hearing the same presses there; the files dropped on its window its own (`ui_media.on_drop`), those dropped on an output window kept for the first panel session, which a `dropped` event names and which reads them (`Surface.dropped`, `Surface.take_dropped`, `PanelClient.take_dropped`), both taken in by `ui_media.poll_intake`; its file dialogs its own process's, `ui_dialog` (a stand-in by `ui_dialog.use`), whose pick reaches the engine as a path in a command or a read (`play_file`, `file_add`, `files` with `at`, which says whether a file is there and the name a save there takes); its desk and pad rows from the API's `pressed` events, `PanelClient.take_presses`, a row on a layer hearing only with that layer up; its LED rows through the API's `light`; each control its desk and pad rows are on claimed through the API's `claim`, so a Learn there is refused in the panel's words (`ui_nav.claims`, `does`); the desk diagram draws them beside the engine's, `ui_desk.lit_cached`; the ids are the old params', `ui.panel` … `ui.tab.next`, so a `set` on `ui.page` is still an index into the append-only `ui.PAGE_KEYS`), page selection, the Replace / Keep modal, the GRAPH page (`ui_graph.py` drawing the deck's graph as values on `imgui_node_editor`: `ui_graph.view_of`, the client's `graph()` read (`PanelClient.graph`, once a frame for the nodes the page has expanded), held as the page's `st["view"]`, each node saying which map holds its place and whether it is outside the loadable patch (`VNode.home`, `outside`), a picture node how it goes onto a cable (`NodeWords.needs`, `never`, `asks`, `source`), a field wire into a knob its depths (`VCable.depths`), and the view its two layout maps as values (`View.layouts`, `graphmodel.LayoutMap`, `library.layout_map`); a collapsed node's lines, a bundle's hover and a drop's words the pure leaf's (`graphmodel.summary`, `bundle_tip`, `onto_words`, `choices_words`, `splice_refusal`); its picker's render items the `picker` read (`PanelClient.picker`), its patches browser the `patches` read (`PanelClient.patches`, asked again when `ui_loadable`'s poll lists another listing), a node's params and the free macros the params read by rule (`node`, `macro`), a pin's Learn block the param menu's by the param's id (`Panel._ctx_learn_block`), a group saved as a patch the ``save_patch`` verb, its words on the head a frame later; the size each thumbnail was copied from the page's own, `st["pictures"]`; its pictures by name (`node`, `hue`, `canvas`: the thumbnails, the cables' tints, the backdrop, output 1's node and the on-air inset), the GPU cost marks (`costs`), the effects that do not compile (`effect_errors`), what the patch wants (`wants`), the selection's settle (`graph_epoch`, `holds`), the decks and the crossfade (`decks`; `crossfade`, `copy_on_air`, `point` sent as commands, the move landing the next frame), the Canvas node's look (its params through the mirror) and the side column's folder (the library's `lines`) all the client's; the trackpad its own libraries' (`pinch`, `multitouch`); its layout and a drop's geometry `ui_graph_layout`; its cables' writes the cable verbs (`ui_graph.cable_send`); its side pane (the selection's controls, `ui_graph._side`) drawn from the read alone, the node's words (`NodeWords`) and the cable's, a shape's wireframe (the `wire` picture) and dive (`dive`), its params the client's views, writing by commands: a value or a switch's pick a `set`, a route's row `ui_routing`'s by its key (`ui_routing._row`) and its × `unroute`, a modifier's block `ui_routing`'s by its id (`ui_routing.modifier_block`), a cloud's device `cloud_device`, the picker's switch over the channels `switch_channels`, each under the read's `epoch` (`ui_graph.side_ask`); a Kinect's pane the `kinect` read by its node's role, and its node mode the `node_mode` read (`PanelClient.node_mode`: its controllers' chip, its "point here" rows, the map under the name) and the `enter_node_mode` and `leave_node_mode` verbs (`ui_graph.enter_node_mode`, `leave_node_mode`, a node mode cable's leave too), landed the next frame, a refusal on the status line; an LFO's scope the `lfo` read (`PanelClient.lfo`, `ui_lfo.reading`), Route from ▸ the `modulators` read and the params read's ``base`` rule (`ui_graph.route_from_items`); its editor context held on the panel; its selection published on the panel as `Panel.graph_selected` / `graph_selected_at`, and in the engine as the panel client's (`ui_graph._published`, a `select` command), its node actions (a node added from the picker, inserted into a cable or deleted, a render node's settings, ⌘V's slot, a picture cable dragged, and a channel's black is clear and the channel a drop on an empty patch adds, `ui_media.set_keyed`, `intake`) the control API's `add_node`, `set_node`, `drop` and `wire`, queued under its view's epoch and what each landed said, and its nodes placed, when its reply is heard (`ui_graph._node_said`, `PanelClient.ask`; asked dry by `PanelClient.would` while a drag holds), and what a node's menu, the picker's banks and macros and a dragged node's cold cables offer the reads `node_menu`, `modulators`, `onto_refusals` and `inlets`, driven from outside by `Panel.select_graph_node`, its params `Panel.graph_selected_params`; CONTROLS pinned to the control window, the whole of it or right of the desk and pad column, by `ui.panel_rect` / `ui.panel_w` (`Panel.panel_rect` this frame; `Panel.panel_left`, its left edge or None while hidden, which `ui_desk.room` and `ui_pad.room` read), shown and hidden by `Panel.open` (H and DEVICE ON/OFF through `ui_nav`, the desk's chip); the desk's × is `ui_desk._close`, the pad's `ui_pad.close`, each bringing a hidden panel back rather than leave the window empty, row 808; the two diagrams' shared geometry in `ui_diagram.py`, a leaf, so each module imports alone, and the knobs' rules in `ui_dial.py`, another: `tests/contracts/test_kept_for_other_parts.py::test_every_module_imports_alone`) | param **bases**: the param widgets, `ui_palette`, `ui_tempo` and the pages on the client through its commands, the other pages through `Param.set*`; table rows through the table's edit doors and `Learn` | only the panel's process (`panelmain`), `hands/panel.py` and the `ui*` modules import `ui*`, and the engine loads no panel module and no imgui (`tests/panel/test_import_walls.py::test_the_panel_never_modulates_and_only_ui_modules_import_ui`); the import wall (`tests/panel/test_import_walls.py`, `tools/panel_reach.py check`): no panel module imports an engine module but the control API, `surface`, the panel's own libraries (`LIBS`: `dkit`, `imgui_gl`, `fonts`, `pinch`, `multitouch`) and the pure leaves (`PURE`: `motion`, `patterns`, `pads.models`, `pads.gesture`, `pads.lanes`, `pads.layout`, `duty`, `bandshape`, `bodyspec`, `cropquads`, `kinectspec`, `adsr`, `apc40spec`, `surfaces`, `tapers`, `field`, `groupwords`, `paramspec`, `nodespec`, `modspec`, `libraryspec`, `hands.spec`, `media.spec`, `graphmodel`, `learnspec`, `undospec`, `routespec` and `frametimes`, each held to the standard library, `PURE_LIBS` and the other leaves: `tests/contracts/test_panel_reach.py`), no panel module writes undo, and its sites into the engine (every direct site the scan finds that is not a constant or a type) are exactly the named exceptions, `EXCEPTIONS`, each a DEBT entry marked at its site, and there are none; a new reach fails it, and an exception resolved is deleted from the list; `ui.Panel` holds no deck handle but `reg`, the registry it was built with, and a panel in a process of its own none at all (`Panel(None, None, client=)`); the panel's client in another process is a `PanelClient` over `surface/wire/remote.py`: `RemoteSurface` answers each read the panel makes at once from a read-through mirror, and the panel never waits for the engine while it draws: a read the mirror lacks (asked for the first time, or again after it lapsed) answers "not yet" (a `Refusal` coded `surface.refusal.NOT_YET`, `remote.not_yet`), which `PanelClient` hands its pages as nothing to draw (`ui_client.not_yet`: a read's None, an empty list; a param a placeholder `ParamView`, `ParamView.placeholder`, unlabelled and empty, which `Panel._set` and `_press` never write; `entry` and `base` None; `describe` a `ui_client.placeholder` it does not keep), and every read a frame answered so is asked in one `read` request once the frame is drawn (`RemoteSurface.flush`, which the panel process's host calls after `panel.draw`, and `tick` too), its own asks first and what is read ahead after them, one such request in flight at a time, so the engine answers them in its next control slot and the next panel frame draws them (DEBT `panel-first-open-placeholders`); the reads that may wait for their answer are only those asked at once on purpose: `read_now` (reached by `PanelClient`'s `now=`, as `library`, `patches` and `band_patch` take it), `files` as a file dialog opens (`AT_ONCE`), a read a batch reply's follow-up makes (`Connection.answering`), and a read an act decides by that the mirror lacks (`PanelClient._acted`: `key_fires` as a chord is pressed, a desk control's click, the palette's recent patches as it opens, a cable let go on a stub or its new node's ports, `land_choices`, a node put on a cable, `inlets`, Delete on a device or a bank voice, `node_menu(act=True)`, and a value an act copies or compares, `view(act=True)`, `base(act=True)`), never taking "not yet" for an empty, None or False answer; bookkeeping that keeps a read's answer across frames keeps nothing while it is not heard and decides once it is (`ui_graph.settle` and `PanelClient.holds`, `ui_graph.onto_refusals`, the strip's listings, the media folder), each reading what a form or dialog copies into fields the user edits, what a landing wrote, or what the person's act needs to do what they meant: GRAPH's update-patch form, the strip's save-as name, an analyzer's band patch save-as name; in the engine's process every read is the engine's at once; `tests/panel/test_reads_never_block.py` holds it, over the real transport, on the first open of GRAPH, every side-pane section and the selection on each node kind with a panel of its own; from its first answer a read returns the last answer, and every read asked since the last refresh is asked again together in one `read` request at the next `tick`, one in flight at a time, so a warm panel frame costs at most about one round trip and a value is a frame or two old; the request names its reads the one the engine reached longest ago first (`_Read.turn`), so with `n` reads asked each is answered within `n` requests however dear the others, a read refused `busy` asked again only while the panel asks it within `LAPSE_FRAMES`, and `RemoteSurface.ages()` is the seconds since each read asked in this frame or the last (GRAPH's view as `graph`; no description, which is not refreshed) had a fresh answer; a description is not asked again straight after its first answer; a read not asked for `FORGET_FRAMES` is let go, one not asked for `LAPSE_FRAMES` and `LAPSE_S` (a page away) answers "not yet" when asked again, never its old answer, and is read afresh with the rest of its page (the lapsed reads last asked within `TOGETHER` frames); a first ask takes its family with it (one param's `describe` or `values`: the ids sharing its first dotted word as the `ids` read lists them, asked as the panel connects and after a stale event), one refused `unfit` never asked again; a description, which the panel keeps itself, is answered with its last answer marked `provisional`, which `PanelClient.describe` uses and does not keep, from a `graph`, `params`, `patch` or `gap` event or a move of the panel's deck until a refresh sent after it answers), the events from the event feed (`events`, a lost one or another log a `gap`), the fast feed from the session's topic (`take_feed`), `subscribe` sent once for the ids asked and "not yet" until answered; a read that takes what it answers asked without waiting and handed out once (`take_dropped`, the paths taken handed out at the next ask; `take_copy`, `ONCE`); GRAPH's view (`RemoteSurface.graph`) read through `Surface.graph_json` into a `graphmodel.Held`, "not yet" until the first view comes and the view held while one with other nodes opened is on its way, each `flush` asking what moved since the shape and serial held, one such read in flight; where a picture is published (`share_picture`, the `picture` op) the last answer returned ("not yet" before the first, which `PanelClient.share` hands the pictures seam as None, asked again at its next frame) and asked again unless an ask is on its way; a ``hue`` picture (numbers) read as any read is, every other picture the client's seam's; `RemoteDevice.send` a `batch` whose reply reaches its `answer` at a later `tick` (one not come within `LOST_S` a refusal `timeout`, `Connection.expire`; GRAPH's read, the first asks, a subscription and a picture's ask likewise after `ASK_S`); `RemoteDevice.keys` a `keys` message with no answer awaited (`Connection.tell`), a refusal of one returned with the next; no panel module pushes an undo step or reports its hand: the engine reports a panel command as the person's change as it lands, for the frame's pushes and stack ticks (`Surface.land`, `undo.by_hand`) |
| **Edit layer** | `graphview.py` | the engine's edits as verbs, for every client of the engine (the panel today): the model of both graphs as nodes, ports and cables (a sink row is a `SINK` cable from the param's own output pin, made once it is sent, or an analyzer's lane pin, into a port on the receiving device's node; `View`, `build`; built again from what a client's last build kept, `Reuse`: each param's render node read off its id, `owner_id`, its port's group, and whether a layered row is shadowed), whether the patch still holds a canvas node (`holds`), the suggested position of a new node (`new_layout`; a spawn's landing places its nodes in the loaded patch's map, the place every panel starts them at), and `Edit`, its verbs. The graph verbs (`wire`, `unwire`, `insert_node`, `drop_node`, `set_node`, `spawn`, `splice`) return None or a refusal in words, with nothing changed, and those that land the graph section do it as one undo step (`graphview._land`; `wire` takes `dry`). The table verbs (`connect`, `disconnect`, `add_modifier`, `add_voice`, `group`) return what they made, a `Refusal`, an `Ask` (the target has a performer; `target`, where a row moves) or a `learn.PairAsk`; their undo step is the caller's, and what each would do is asked first with nothing changed (`refusal`, `connect_asks`, `disconnect_refusal`, `insert_refusal`, `voice_refusal`) | the table through its own calls; the loadable patch's `graph` section, read back and landed (`GraphSection.land`); the patch's groups and layout | imports no imgui and none of the panel's own libraries (`dkit`, `imgui_gl`, `fonts`, `pinch`), and never calls `modulate` (`tests/panel/test_import_walls.py::test_the_edit_layer_imports_no_imgui_and_no_panel_library`, `::test_the_panel_never_modulates_and_only_ui_modules_import_ui`). Its drawing aids (thumbnail sizes, the hover, hit tests near a cable) are still here and serve only the panel |
| **Media** | `media/` (`frame`, `source`, `ids`, `pool`, `adapters`, `still`, `video`, `proxy`, `transport`, `mixer`, `channels`, `folder`, `thumbs`, `live`, `feeds`, `ndi`, `syphon`, `iosurface`, `syphonservers`, `syphonlist`, `syphonclient`, `camera`, `panel`, `publish`, `record`, `shared`, `remote`), `media_tex.py`, `ui_media.py` | the patch's media channels (`MediaState`: bins, sources, transports; which letters, `Channels.hold` from the graph section, `params.declare_channels`), the media folder (`MediaFolder`), live kinds, the built-in `panel:graph` (`media.panel.PanelSource`, 2026-11-02: the GRAPH canvas off `outputs.CanvasTap`, answered by `app.MediaResolver.builtin` before the devices' feeds; `media.live.SharedSource` is what it and `LiveSource` share — holders under one lock, the newest frame, the status words; whether GRAPH is drawing is read from the panel, `Panel.canvas_px`, through `on_page`; with no tap, a `remote` source of the canvas a panel in another process publishes, `media.syphon.SyphonKind.named`, its `wanted` what `pictures.share`'s `graph` tells that panel), the publishers; `media.remote` (a panel process's side of the shared pictures: `Pictures`, the seam its host hands `PanelClient(pictures=)`, which answers every texture picture a page asks for from what the engine publishes, read once a panel frame into the panel's own context (`Feed`: a `SyphonSource` looked at every frame, `MediaTextures` copying it when it changed; the client `media.syphonclient`, the servers found in a `media.syphonlist.Directory`, never waiting), asked of the engine while a page shows it and let go `LET_GO_S` after none does; `Pace`, when the panel's loop reads output 1, half a frame behind its Syphon signals, `Pictures.wait`; `Seen`, the share of its frames read; `GraphOut`, the canvas published while `wanted`; `for_this_mac`, Syphon on macOS, else the in-process stand-in `Loopback` and a test pattern, DEBT `panel-pictures-off-macos`; every kind a page draws crosses: `canvas`, `wire` and `channel` as whole pictures asked by id, each asked again every `WHOLE_S` and as soon as its id changes; `node`, `effect`, `thumb`, `swatch` and `patch` as atlas cells, a frame's names asked a page of `CELLS` at a time (`Pictures._paged`, a name keeping its page while asked); `glyph` drawn by the panel process from its own `glyphs.ShapeGlyphs`, asking the engine nothing); `ui_media.body` (a channel node's side pane on GRAPH, its whole editor: picture, bin, the library as a picker for one cell, transport); `MediaTextures` (a texture per channel the patch has, `keep` releasing a deleted one's at the graph's rebuild; one wrapper per distinct GPU texture — name, size and the source's generation, every channel's together) on the renderer; a keyed channel's black is clear (plan 87: `media_tex.Key`, `key_of`, `FIT_FS`'s key modes, in `Renderer._media_fit` through `_fit_pass`, feathered by `_key_ramp`) | nothing in the registry: `channel.<c>.*` params are read when a channel polls; `MediaTextures` writes textures, `publish` hands finished frames to Syphon / NDI, `record` writes output 1 to a file (`record.on`, never persisted) | `import hyperspace.app` imports none of `av`, `pillow_heif`, `syphon`, `cyndilib`, `AVFoundation`: each adapter library is imported inside the function that opens a source (`tests/host/test_boundary.py`); the render graph reaches a channel duck-typed (`graph.MEDIA_CHANNELS`, the letters a channel may have, held equal to `channels.CHANNELS` by a test; which a patch has, `GraphSpec.channel_letters`); the frame thread never decodes, resizes, scans or joins (below); a `segment` (plan 39) wired straight from a channel whose newest `MediaFrame` has CPU pixels (a camera, NDI) and a cover fit hands the worker that array (`Renderer.media_now`) and no readback runs — the shortcut changes where the worker reads, never what is wired |
| **Library** | `library.py`, `loadable.py`, `patches.py`, `groupmeta.py`, `config.py`; this Mac's store `machinestore.py`, the meta controller's saver `metastore.py` | the library root (`Library.home`: module presets, loadable patches in folders, patches (§3.11), playlists — the home, or the folder `library.path` in `machine.json` names; one tier: nothing ships with the app, every loadable patch is yours), the machine home (`Library.machine`: this Mac's store, `machinestore`; the meta controller in it, `library.MetaState` saved by `metastore`; the trash), the desk's bank of twenty-four (the meta controller's `bank`), this Mac's config (`config.load`: the store's namespaces `config.SECTIONS`, each key checked, a bad one its default with a note) | bases through `Registry.restore`; a loadable patch load replaces the table's performer rows, desk layer and macros | `library` imports `params`, `undo`, `machinestore`, `metastore`, `patches`, `schema` and the pure leaves (`analyzer` lazily), never `config` |
| **Undo** | `undo.py` (with `keep_open` / `let_close` / `keeping`, a step a held control or a clutch keeps open; `watching`, a registry's own `Undo`; `meta_stack`, the meta controller's), `writes.py` (`mark` / `serial`, that a base or a row was written; `landed` / `epoch`, that a graph section landed, which `GraphSection.land` moves on every edit, load and undo of the section and keeps as the section's `epoch`) | the undo and redo stacks, the last settled state | bases (`Registry.restore`) and the table's loadable patch parts, on ⌘Z / Ctrl+Z only | a leaf: imports nothing from the package and never touches `modulate` or `feed` (`tests/undo/test_safety_net.py::test_undo_imports_nothing_from_the_package`) |
| **Control API** | `surface/` (`actions`, `refusal`, `commands`, `clients`, `keys`, `glide`, `schema`, `read`, `streams`, `questions`, `cables`, `desks`, `learns`, `hands`, `kinects`, `library`, `blob`, `media`, `pictures`, `costs`, `onair`, `nodemodes`, `patchpics`, `playlists`, `players`, `gamepads`, `listens`, `rows`, `picks`, `analyzers`, `displays`, `projection`, `seq`, `tempo`, `effects`, `source`, `outputs`, `status`, `seen`, `graphread`, `nodes`, 
`patching`, `engine`, `device`); its one transport, `surface/wire/` (`server`, `client`, and `remote`, the panel's side of it in the panel's own process) | the protocol `hyperspace.control/1`'s messages (`Command`, `Batch`, `Reply`, `Refusal`: each JSON as it stands, a message it cannot read refused in words); the clients that said hello (`Surface.hello`, `bye`: an id no client of the surface has had before, so a step labelled with it is that session's alone, a name with a colon refused; a role, the deck pointer it lands through, a new one on the panel's deck); the show-safety allowlist per role (`Client.may`, `may_write`: a `performer` or `plugin` reaches the performance part less the frame-cost knobs, `COST_KNOBS`, and is refused the meta controller's params, aliases and every verb outside its role, the `plugin` role's verbs being the performer's less the graph's, with `patch_out` and `patch_in`, and `route` and `unroute` from its own lanes alone (`Client.own_lane`, `owns`, by the `prefix` its session feeds under), the cost knobs among what they may drive; a `panel` reaches every param); `ClientsDevice` (the registry's last scene-setter, step 2: `send` queues a batch with the `answer` its reply goes to, at most `QUEUE` waiting a client, else refused `busy`; `poll` lands up to `MAX_BATCHES` a frame, clients taking turns (each client's own in the order it sent them, next the client whose last landing is the longest ago), and once it has spent `BUDGET_MS` only a `panel` client's, at least one a frame; then steps the glides); `Surface.land(batch, by)`: landed for the session `by` its transport hands over, never one the batch names (a batch naming another client is refused, so no client takes another's role); every command checked first (the role, the param, its kind, the value's form, compare-and-set `if`: a continuous base within a detent of what was read, a choice or a toggle on it; the graph epoch of the client's deck, `Surface.epoch_of`, its section's `GraphSection.epoch`), one refusal refusing the batch with nothing written, else one undo step labelled `<client>: <label>` on each stack it touches (its own even when another batch landed this frame, `Undo.push(own=True)`), then each command through `Param.set*`; `dry` stops after the checks. `ramp` (`glide.Glide`): the base glided once a frame towards what `set` would land, over seconds, beats or bars on the deck's clock (at most `MAX_OVER`; the time it has seen pass, so a downbeat triggered mid-ramp neither snaps it back nor stalls it), a choice or a toggle switching at the end; ended by anyone else's write (a read-back beyond a detent), by `cancel`, by a new ramp on the param, or by the param going; a glide that raises ends alone. A batch's step closes when it lands (`undo.landed`), so undo is per command and never waits on the settle time: a person's change after it is a step of its own. A ramp's step holds the before and the target: its glide registers on the stack that watches its param (`Undo.glide`, the meta controller's for a meta param), which reads the param at its target (`Glide.value`, what `set` would write: `Param.value_at_norm`, `value_in_range`) while the glide runs and nobody else has written it, so its frames open no step; a restore that writes the param ends the glide, so an undo mid-ramp cancels it and puts the before back, a redo lands the target at once, and a batch sent while a ramp runs (a `set`, a `cancel`, a new ramp) is a step of its own that undoes alone. A step a held control keeps open (`Undo.keeping`) is left to it, and the batch lands in it, as a turn row's does. `cancel` and a new ramp reach a glide by its `Param`, so a param both decks share has one ramp whichever deck the panel is on. A press lands last in its batch, since it may load a patch. `undo` / `redo` (a batch of its own) take one step on the stack they name, `deck` (the client's deck's) or `meta`; a performer's reach only the newest step on that stack, labelled with its own id, at once: refused `not-yours` when the newest is another's, a person's change still being made among them (`Undo.look` puts a change the tick has not seen on the stack first), and refused while its own gesture still holds that step (a step the stack passes over is put back). **Questions** (`questions.Asked`, `Surface.asked`): what waits on a person's answer is engine state, read once a frame off each deck's Learn: a held learn's Replace / Keep (`Learn.pending`) and a pair's overlap (`Learn.pair_ask`), each a `Question` (`replace_question`, `pair_question`: an id, its words, its choices, the default and the destructive one, who asked, and the `detail` a client draws it by: the param, its label, its performer and the row asking; a pair's, the performer that lets go either way and whether a meta controller's row is on its poles; a pair whose poles moved is read no more), opened and answered as events and listed in the snapshot and by `Surface.open_questions`; while any question is open each deck's Learn is held (`Asked.hold`: no source completes an armed learn), let go once none is; and two a command asks and the engine holds until they are answered: ``spawn`` (the `panel` role's, a graph verb: the library's patch by its slug, at ``at``, spliced into ``into``, `Surface._spawn` over `graphview.spawn_plan` through `Surface.spawn_edit`) that collides with the loadable patch's rows or whose devices are set up differently here asks the spawn's question (`spawn_question`, ``spawn`` / ``cancel``, its conflicts, devices, wants and starting answers in its `detail`), and *spawn* lands it with the answer's ``sides`` (`read_sides`) as one undo step labelled with the client that answered (`graphview.land_spawn`, asked dry first; refused in words, nothing landed, when the loadable patch moved under it); one that collides with nothing lands at once in the batch's step; ``drop`` on a listed interface or analyzer (`device:<role>`, the `panel` role's: `Surface._removal`) asks the device removal (`removal_question`, ``remove`` / ``cancel``, no undo step pushed, no `written` event; a second while one is open asks again for both, the first withdrawn; no device registry, `Surface.devices`, refused in words), *remove* taking the roles out of the meta controller's analyzers in one edit (`graphview.unlist_devices`, `Surface.control`'s band patches forgotten), no undo step; ``route`` onto a param a performer holds asks a route's Replace / Keep (`route_question`, ``replace`` / ``keep``, the param, its performer and the route in its `detail`), and from a pair of controls whose poles have rows the pair's overlap (`route_pair_question`, ``keep both`` / ``take over`` / ``cancel``), landing nothing and withdrawn when the deck's table moves under it (`route_mark`); *replace* lands it through `Bindings.replace_owner`, and *keep both* or *take over* through `learn.settle_pair`, one undo step labelled with the client that answered, *keep* and *cancel* landing nothing; a question asked is a batch of its own; a client that said hello with `refuse_questions` is refused `would-ask` where a command would ask; `answer` (the `panel` role, a batch of its own) settles one still standing (`standing`) through the Learn's own calls (`Asked.settle`: `resolve_pending`, `settle_pair`, each pushing on the question's deck's stack), a Replace one undo step labelled with its client, the first answer winning and a second refused `answered`; one whose cause went (answered on the panel's own modal, a new arm, a load) closes with no choice, and an answer to it is refused as withdrawn. `claim` (a desk or pad control's source with the client's `words`; empty words let it go) makes the control the client's (`MetaTable.claims`, `claimed`, an any-channel claim holding every channel's): `learn.blocked` refuses a Learn onto it in those words, on the desk, the pad (`Learn.learn_pad_button`), the desk diagram's pick and GRAPH; another client's claim on it is refused, and a client's claims go with its `bye`; it writes no param and is no undo step. `light` (a batch's command on a desk note's source, `note:0:59`, with a velocity 0–127) lights that LED where no row of the engine's draws the control (`MetaTable.lights`, drawn by `midi.MidiIO._client_lights` when it changes and again on every redraw); it writes no param, is no undo step and raises no `written` event; a `performer` or `plugin` may not send it. `select` holds the client's selection in the engine (`Client.selected`, `Surface.selection(cid)`, the holder's own: a canvas node as the edit layer names it, a frame node's bare name taken as `render:<name>`, one the patch does not hold or a param's id refused, but a macro's, whose node has its knob's id; the nodes the canvas always draws, All outputs, the Canvas, ground, a channel, an output window, are held whatever the patch names, `graphview.holds`), writes nothing, is no undo step and raises no `written` event; the snapshot says each client's, a change is a `selection` event, and a selection whose node goes is let go (`Surface._let_go`, asked when a deck's graph, table or patch moves). GRAPH's node mode still takes the panel's selection as an argument until GRAPH moves onto the API. A **gesture** (a batch's `gesture` and `phase`): `begin` holds one undo step open (`glide.Hold`, `Undo.keep_open(opens=True)`, so it opens the latch as an action's would), `perform` lands under it, a newer perform of the same gesture taking the place of one still waiting in `ClientsDevice` when it is the client's last batch waiting and alike in `dry` (latest-wins; the one replaced told so in the next slot), `end` closes it, even refused, and may hold no command; a client gone ends its gestures. The graph's verbs `wire`, `unwire`, `drop`, `spawn`, `crop` (a cloud node's crop quads as `cropquads` tables, `graphview.set_cloud_crop`; tables `cropquads.read` refuses are refused `bad-value` in its words) and `picture` (picture port `id`, a window's, All outputs' or the look-back's capture, shows `show`, one of its picks by name, `graphview.set_picture`; a port that is none of them, or a pick it does not offer, refused `bad-value`, a pick it shows already refused `refused`), `cloud_device` (point cloud node `id` draws the cloud device `device` names, "" none, `graphview.set_cloud_device`) and `switch_channels` (a switch over the patch's channels into picture port `id`, `Edit.switch_channels`, its name the result's `added`), each a batch of its own and in no gesture, land through the edit layer (`graphview.Edit`, asked first with `Edit.dry`, under which `graphview._land` checks and lands nothing and `drop_slot` moves no key), the batch's step pushed with `load` so it holds the section; they wait while a step is held on the deck, and a role other than the panel's never reaches an output, All outputs or the canvas, in whatever form the edit layer reads its name (a section name, a canvas pin, a knob's pin). The group verbs (`commands.GROUP_VERBS`, graph verbs the `panel` role's alone: `group`, `ungroup`, `rename_group`, `open_group`, `leave`, `wire_saved`, `take_over`) edit the loaded patch's groups through `graphview.group_verb` (`Surface._group`), asked first on a copy of the groups (`graphview.dry_groups`); their step is named in the edit layer's words ("ungroup pair") unless the batch names it, a verb that changes nothing takes none, and `take_over` lands only the cuts and wires the client read (`Surface.take_over`), else is refused in `graphview.TAKE_OVER_STALE`'s words. A group's place and region on the canvas are the panel's layout, no verb. GRAPH's nodes (`surface/nodes.py`): `add_node` makes what the picker or a cable's insert ▸ lists (`graphview.add_picked`: a render node, `of` its effect file, slot's effect, starter's key or the channels' switch's port, spliced into `into` with `inlet` when given; a `modifier` of kind `of`; an `lfo` or an `env`; a `macro` brought on), the loaded patch's layout taking each new node's start at `at` (`graphview.laid_out`, a starter's run left to right; a node with a place keeps it), the reply naming the canvas ids made (`nodes`) and the places laid (`laid`); `set_node` sets a render node's `draw`, `blend`, `device` or `key` (`graphview.set_node_setting`); `drop` on a modifier, a macro, an LFO or an envelope deletes it through the table or its bank (`Edit.remove_node`, refused first in `graphview.removal_refusal`'s words; the `panel` role's alone); each a graph verb. Their reads, values all: `Surface.node_menu` (a render node's settings, `graphview.node_settings`; whether the removal sheet takes the node; why its delete is kept), `modulators` (the banks' voices and the macros, `graphview.bank_reading`, `macro_reading`, marked where they land on a param), `lfo` (an LFO node's settings, phase and output and its shape sampled over a cycle, what its scope draws), `onto_refusals` (the picture cables no node may go onto, by id) and `inlets`. The cable verbs (`surface/cables.py`, the `panel` role's, each a batch of its own) `connect` (pin ``from`` to pin `id`, either order, `Edit.connect`; ``new``, a bank's scheme, a new voice its source in the same step; ``named``, an idle macro named first), `disconnect`, `insert_modifier` (``kind``), `put_onto` (picture node ``node`` onto the cable, at ``inlet``) and `depth` name pins or a cable of the client's last graph read, and run the edit layer over its own view of the deck that read was made from (`graphread.live`): refused whole in the edit layer's words (`Edit.refusal`, `disconnect_refusal`, `insert_refusal`, `voice_refusal`, or the render edit asked `dry`); a picture cable's step pushed with `load` and waiting while a step is held, a value cable's on the deck's stack; a ``connect`` onto a param a performer holds, or from a pair whose poles have rows (`Edit.connect_asks`), lands nothing and asks the route's question (`route_question`, `route_pair_question`, the moved row's target its `RouteAsk.target`). The read `Surface.land_choices` (a stub's pins, each with why ``connect`` would refuse it) is the panel's. The blob verbs (`surface/blob.py`), each a batch of its own in no gesture, in the `panel` and `plugin` roles: `patch_out` (no id) is the client's deck's loaded patch as one blob in the reply's result, `patch` the text a save writes (`loadable.dumps` of `LoadedPatch.document`), `schema` its version (`schema.SAVE_SCHEMA`), `name`, `dirty`, `unsaved`, the deck; no write, no undo step. `patch_in` (`patch`, that text; `air`) loads it on the client's deck through `Library.land_doc` (the one road in, `_apply_doc`, no path): one undo step labelled `<client>: patch_in <name>` and pushed with `load` on the patch's side, the deck's stack, nothing landing on the meta controller's, so the client's own `undo` takes it back; read as a loadable patch file is (`schema.refusal`: an older schema refused naming `tools/migrate_library.py`, a newer one refused saying to update the build), text that is no JSON object or names no patch, or over `blob.PATCH_MAX` (60 KB as a request carries it, a JSON string escaped to ASCII, each character outside ASCII six bytes, so the request fits the transport's 64 KB message; `patch_out` refuses a patch over it too, since it could not come back in), refused `bad-value`, all before anything lands; refused on a deck on air unless it says `air`; it lands clean against what it loaded and `unsaved` (`LoadedPatch.unsaved`), so `save` is refused and a project's copy never writes over the library's file of its name, nor is it re-applied when that file changes on disk (`Library.poll` leaves an unsaved loadable patch alone); what the load refuses at landing (`LoadedPatch.load_doc` puts back what was there) goes on the library's error line and in the reply. The library's verbs (`surface/library.py`) `load`, `step` (±1 through the group's list), `reset`, `new` (a loadable patch, laid out from `at`), `save` (over the current patch; refused while none is current or it was never opened from a file, `Library.unsaved`) and `save_as`, each on the group its id names, a batch of its own in no gesture and the `panel` role's only, land through `Library`'s own calls on the client's deck's view of the library (`LoadedPatch.lib`): a load, a step, a reset and a new are the library's one undo step on the stack watching the group, a save none; a verb that loads a loadable patch is refused on a deck on air unless it says `air` (with no meta controller the one deck is on air); `load` with `off_air` loads onto the deck off air, whichever deck the client is on, by the meta controller's road (`DeckMetaState.load_named`), refused while the crossfader is between its ends or fading (with no meta controller, onto the one deck); a group a path could take apart is refused; what the library refuses at landing goes on its warning line (`Library.error`) and in the reply; each landed verb is a `library` event. The files' own verbs, no undo step (the trash is their net, §3.10), each a batch of its own and the `panel` role's alone: `rename_patch` (`name`, `to`; a loadable patch or a patch, `Library.rename`), `trash` (`name`, `Library.delete`), `restore` (the trashed file's path as the id, `Library.restore_trash`), `empty_trash` (no id, `Library.empty_trash`), `move` (`name`, `folder`, `Library.move`) and `save_new` (`name`, and `folder` for one leaf in it, `harmless`: `MetaState.save_named`, never over a file); a refusal at landing from a rename, a restore, an empty or a `save_new` goes on the warning line. The files' own verbs, no undo step (the trash is their net, §3.10), each a batch of its own and the `panel` role's alone: `rename_patch` (`name`, `to`; a loadable patch or a patch, `Library.rename`), `trash` (`name`, `Library.delete`), `restore` (the trashed file's path as the id, `Library.restore_trash`), `empty_trash` (no id, `Library.empty_trash`), `move_patch` (`name`, `folder`, `Library.move`) and `save_new` (`name`, and `folder` for one leaf in it, `harmless`: `MetaState.save_named`, never over a file); a refusal at landing from a rename, a restore, an empty or a `save_new` goes on the warning line. `Surface.library(by, group, dirty)` is a strip's read: the current patch and its folder, dirty (not asked without `dirty`: it compares every value), unsaved, the default, the deck's words and whether it is on air; the `panel` role's alone, `Surface.listing(by, group, dirty)` a group's patches by name and `Surface.trash(by)` the trash's files (each its path, group, the group's word, name, when, folder), both listing a folder, asked on a poll, and `Surface.lines(by, dirty)` the library's warning, error and status lines and how many times each was said, why the meta controller's last save failed (`meta`),, read a frame; a files' verb whose folder cannot be listed as it is checked is refused, said on the error line; `Surface.files(by, group, off_air, at)` a file dialog's, read when it opens or answers: the group's folder, the folder of its current patch's file, its patches, the name a new save takes, and the name the file `at` is listed by (`Library.name_at`). `Surface.key_fires(by, key, held, beside)` says whether the deck's live table takes a key press, its chord settled with the client's own rows (`routing.keys_fire`), and `Surface.key_chords(by)` lists the table's key rows, so a client's own key stands down for a learned row. The playlist's verbs (`surface/playlists.py`), each on the id `playlist`, a batch of its own in no gesture and the `panel` role's only, land through the meta controller's `playlist.Playing` (`MetaController.playing`; with no meta controller, the one deck's): `choose` (`Playing.select`), `create` (`Playing.new`, a new empty list, refused at landing when its name resolves to a list there is), `append`, `remove` and `dwell` (an entry by its place and the name the client showed, `Playing.edit`) and `play_at_launch` (`MetaState.play_at_launch`); none is an undo step, since a list's edits are files on no stack; what the playlist refuses at landing goes on the library's warning line and in the reply; each landed verb is a `playlist` event. Play, stop, back and on are the list's own params (`playlist.register`), so no verbs of their own. `Surface.playlist(by)` is the panel's read of the list (`playlists.state`): its name, whether it plays, where it has got to, its entries, whether it starts at launch. Pictures by name (`surface/pictures.py`): `Surface.picture(by, kind, id, at)` is the texture's handle on the render context (which the panel's context shares) and its cell, None while not made; to a client in another process, which cannot sample those, `Surface.share_picture(by, kind, id, ids, page)` (`pictures.share`, any role) names instead the server the picture is published under while the client keeps asking (`media.shared`: `output` `1`; `node` with the node names, or a mapping of thumbnail names to how each is found, their thumbnails as one atlas with each node's cell; `effect` with effect files, the picker's tiles as an atlas, file `id`'s its loop; `thumb` with media sources, the folder's thumbnails as an atlas, the `panel` role's; `swatch` with `<node>:<mode>` ids, a pattern node's swatches as an atlas; `patch` with loadable patches, their thumbnails as an atlas, the `panel` role's; an atlas's pictures past its `CELLS` a `page` at a time, each page an atlas of its own, at most `PAGES`; `wire` `<node>:<px>`, a shape node's wireframe, `channel` `<c>`, a media channel's picture (the `panel` role's), each a whole picture published each frame while held, the answer giving its corners (`uv0`, `uv1`); `canvas` `backdrop`, `output` or `on_air` (the `panel` role's), output 1's server where the canvas's picture is output 1's, else the panel window's backdrop `Preview` published as `backdrop <deck>` (the Canvas node's own picture, or off air the deck's), else no server; a `glyph` is no shared picture: a panel process draws the catalog's glyphs itself; `graph`, the `panel` role's, whether the engine reads `panel:graph` from this panel now (`wanted`, the first panel to ask of those asking, while `Surface.panel_graph`, a `media.panel.PanelSource` with a `remote`, was read in the last `HOLD_S`) and the name to publish the canvas under), its size and its frame count, and is refused with no publisher (off macOS; `media.remote.engine_shared` makes the engine's, a stand-in off macOS); kind `effect`, the effect picker's previews, `EFFECT_W` × `EFFECT_H`, made by the first deck's renderer for the ids `ask_pictures` named; `Surface.effects(by, query)` lists the effect files the client's deck can add, with their labels, tips, families and aux, grouped and searched (`previews.families`), and the one Enter takes; kind `channel`, a media channel's picture as its deck's renderer read it this frame (`Renderer.media_shown`, asked for by `media_watch`), and kind `thumb`, a source's thumbnail from the media folder, decoded on the media pool and handed to the renderer inside a budget (`surface/media.py`); kind `swatch`, `<node>:<mode>`, pattern node `node`'s swatch of a mode, `SWATCH_W` square, its cell GL's way up, drawn by the client's deck's renderer for the node `ask_pictures` named last (`Renderer.want_swatches`, `swatch`); kind `wire`, shape node `id`'s wireframe, asked for as `<node>:<px>` and drawn by the client's deck's renderer at its frame's end while asked (`Renderer.want_wire`, `wire_texture`), its cell GL's way up; `Surface.render_error(by, part)` is the patterns' shader error on one line, "" while it compiles, and for `ghost:<node>` why that hands node's ghost could not build or draw, in its own words. GRAPH's pictures, the `panel` role's alone: kind `node`, a canvas node's thumbnail by the render node it is kept under (`VNode.picture`), as the client's deck's renderer last copied it (`PreviewTextures`: its handle, its size, the size it was copied from, its shade), asked with a mapping of names to how each is found; kind `hue`, a node picture's dominant hue, asked with any names to have the hues read and with none to stop; kind `canvas`, the panel window's two `Preview`s the app hands the surface (`Surface.preview`, `monitor`): `backdrop`, `output` (output 1's as its node shows it, none off air while the backdrop is the Canvas node's own) and `on_air` (the inset); `Surface.thumbnails(by)` the thumbnails' last frame (copied, repainted, kept). `Surface.costs(by, watch)` (`surface/costs.py`, the `panel` role's) is each render node's GPU median, the passes' owners and the timer's note as copies, and with `watch` the renderer's `gpu_watch` set so its next frame says what each node made (`gpu_ran`, `gpu_free`, `gpu_built`); `Surface.effect_errors(by)` each effect node whose file does not load or compile (`effects.errors`); `Surface.wants(by)` what the loaded patch wants that is not here, the devices missing and the output windows nothing shows (`status.wants`); `Surface.holds(by, nid)` whether the loadable patch holds a canvas node (`graphview.holds`), `Surface.graph_epoch(by)` the deck's graph epoch, and `Surface.node_lines(by, nid)` a node's collapsed lines from the client's last graph read (`graphread.lines`). The decks (`surface/onair.py`): `Surface.decks(by)`, the `panel` role's, each deck's name, whether it is on air and whether it is the client's, whether a timed fade runs and why a copy may not (`MetaController.bars_copy`); the verbs, each a batch of its own and the `panel` role's: `crossfade` (no id, `MetaController.crossfade`, no undo step), `copy_on_air` (no id, `MetaController.copy_on_air`, one step on the off-air deck's stack labelled `<client>: copy <look> from on air`, refused in the meta controller's words while both decks are in the picture, at the check and again as it lands; its result says what it did and the ids the deck lacked) and `point` (deck `1` or `2`: the client's own pointer, the panel's through `MetaController.point_panel`; no undo step). Node mode (`surface/nodemodes.py`), the `panel` role's: `Surface.node_mode(by, node)`, the controllers a patch can point at `node` (`NodeDesk.held`), each its role, kind, player, the node it is on, whether its pointer is on this deck, why it may not enter there (`NodeDesk.refusal`) and, while on it, its map in words and the params its rows hold; None on a deck with no node desk; the verbs `enter_node_mode` (`role` onto node `id`, `NodeDesk.enter`, landing through `LoadedPatch.point_node_mode`) and `leave_node_mode` (controller `id` off its node, `LoadedPatch.leave_node_mode`), each a batch of its own and one step on the deck's stack labelled with the client, refused in the node desk's words and while a step is held on the deck (`tests/surface/test_node_mode.py`). The media verbs (`surface/media.py`), the `panel` role's only: `bin_add` (`at`, and `source` or `file`) and `bin_remove` (`at`) land through `Channels.assign` (a file put on the folder's books first), may share a batch with other bin verbs and `set`s (a drop's files and the slot it cues), and push the batch's step as a load, whose marks carry the bins; `file_add` (`MediaFolder.add_file`), `copy_shared` (`MediaFolder.copy_to_shared`, on the pool, how it went read once by `Surface.take_copy`), `find_ndi` (this Mac's `devices.ndi.enabled`, `devicesettings.keep`, then `relist`), `send_ndi` (`publish.ask_ndi`), `send_syphon` (`publish.ask_syphon`: an output's Syphon server, this Mac's choice kept as the store's `output.syphon_chosen` and laid over at a launch, `publish.apply_syphon`; refused in words where Syphon's library is missing, `publish.syphon_missing`) and `record_as` (`Recorder.choose`) are no undo step, all but `file_add` a batch of its own; each landed verb is a `media` event. The media reads: `Surface.media_channels` (each channel's bin, slot, status, playhead, the ids this Mac lacks, whether it is keyed), `media_sound` (the mixer's line), and the `panel` role's `media_files` (the folder's stills and clips, none while the scan's key is the one the client holds), `media_feeds` (the live feeds, whether this Mac looks for NDI), `media_outputs` and `recorder_read`; they reach the folder, device registry, outputs, recorder, audio engine and home `app.main` hands the surface (`Surface.folder`, `devices` …), else the one deck's own. The table's verbs (`surface/rows.py`), the `panel` role's alone and each named by its target param: `route` (a performer row from `source`, or from `lane` of the analyzer the desk controls, its open band with neither, as the meta controller's `Control` on `Surface.control` says; `op` push by default, at `depth`, on the default feel, into the loaded patch), `unroute`, `enable` and `gate` (the routes from `source` into the param, `op` given or not; a gate a switch the deck's sources offer, `when`, or none), `tune` (a route's `depth`, `rest`, `scale`, `feel` and `to_op`; landing on `turn` drops the feel and takes the hand's clutch, `rows.op_cells`), `move` (a route or the loaded patch's desk row re-pointed at `to_target`, or a route's source moved to `to_source`, `learn.move_route`) and `unmap` (the loaded patch's desk row on a control taken out), `label_macro`, `add_sub`, `edit_sub` and `remove_sub` (a macro's label and its base or depth subscribers, `at` a subscriber's place), and `add_modifier` (a modifier of kind `id`), `modifier_input` and `remove_modifier`, land through `Bindings.add`, `remove`, `enable`, `gate`, `tune`, `move_route`, the macro doors (`set_macro_label`, `add_sub`, `set_sub`, `remove_sub`) and the modifier doors (`add_modifier`, `set_modifier_input`, `remove_modifier`, its step carrying the library's marks), one undo step each on the deck's stack (a desk row's change redraws the desk, `Bindings.redraw`); a `route`, `enable` or `move` onto a performed param, or beside a mapping of a pair of controls, lands nothing and asks (a route's Replace / Keep or pair overlap, below). A sink row (a source out to a port) takes `enable` and `unroute` too, writing `meta.desk`, its step on the meta controller's stack. GRAPH's read: `Surface.graph(by, opened)` (`graphread.read`, the `panel` role's alone): the client's deck's graph as values, a `graphmodel.View` whose nodes and cables name what they stand for by `graphmodel` values (`NodeRef`, `RowRef`, `SubRef`, `ModRef`, `WireRef`: `graphview.values`), the spec's wires as `WireRef`s, the nodes the preset-only view draws, whether a patch is loaded and the graph `epoch` its ids are good for, each node with what its side pane says of it (`graphmodel.NodeWords`, `graphview.node_words`: a render node's canvas kind, a frame node's header, the pads its pane draws, a switch's param and input pins, a channel's letter, whether it is the hands page's node, a point cloud's device and the roles its pick offers) and each cable with its words (`VCable.words`, `graphview.cable_words`) and what node mode holds of a route (`VCable.held`, `graphview.routes_held`); the edit layer's view and its copy kept per client and deck, built again only when `graphview.key`, the groups' key or the interfaces `opened` among them move, else the readings refreshed in place on the copy the engine keeps and hands out read-only (`graphview.refresh`, `refresh_values`: the ports shared, a node's layer, a cable's reading, depth, words, dormancy and what node mode holds of it copied); `opened`, the nodes the client expanded, read whole. `Surface.graph_json(by, opened, since)` (`graphread.read_json`, the `panel` role's alone) is the same read for a client in another process: the view as JSON (`View.to_json`, `graphmodel.view_json`: three tables, every node, port and cable once, the view, its groups, clusters and pins naming them by index so what the view shares stays shared; every other value tagged where JSON would lose its type, the references as ``{"$": <class>, …}``, defaults left out), read back equal by `View.from_json`; each answer says the view's ``shape`` (a number new at each build) and ``serial`` (moved by each read that moved a reading: a node's layer up, a port's reading and layer, a cable's reading, depth, words, dormancy and what node mode holds, the view's epoch, landing and layout maps, `graphmodel.view_readings`), and holds the whole view only when `since` (the [shape, serial] the client's `graphmodel.Held` holds) is of another shape, else only the readings that moved (``readings``, `graphmodel.readings_diff`, by table index), else nothing more. Measured on Linux (`tools/graph_json_cost.py`, every loadable patch, the largest view first; the round trip over every loadable patch, `tests/surface/test_graph_json.py`): the whole view is 146–210 KB of JSON (kinect-mirror the largest, 208 KB). A shape change costs the frame thread the build (`graphread.read`, 5–10 ms, built again from what the client's last build kept, `graphview.Reuse`; kinect-mirror 8.7 ms where a build from nothing is 12.4 on the same machine; which every panel's read pays, DEBT `graph-built-whole-on-a-shape-change`) and, for a client in another process, about 4 ms more (DEBT `graph-json-whole-on-the-frame`): the tables and readings 0.2–0.5 ms, the writing (`view_json`, each class's fields and defaults worked out once, `graphmodel._plan`) about 2 ms, the encoding about 1.2 ms and the ROUTER's send about 0.3 ms; the client reads it back in about 3 ms, in its own process. `tests/surface/test_graph_json.py` holds the largest patch's writing and build to a budget in multiples of the encoding's time on the same machine, and a held view to a whole read through random edits, undos and lost answers. A frame whose shape held 0.16 KB with the LFOs running and up to about 1 KB with every node expanded and the panel's frames between, and the JSON read costs the frame thread about 0.15 ms over the direct read (0.9 ms against 0.75 ms collapsed, 1.1 against 1.0 with every node expanded). `Surface.dive(by, name)` (`graphread.dive`, the `panel` role's alone): where the view of shape node `name` is inside its fractal, its path and whether it is inside, as values; `Surface.deck_number(by)`, which deck the client is on, from 1, and `Surface.deck_id(by)`, a number naming that deck while it lives, which the panel follows its descriptions by. Beside it, by value: `Surface.group(by, gid)` (`graphread.group`: what a group's members' rows wait for, its boundary in words, the rows a spawn kept, a spawn's renames and open pins) and `Surface.take_over(by, gid)` (`graphread.take_over`: what its take-over chip would do, `graphview.take_over_values`, read afresh only when the section or the groups move); the panel reads each once a frame (`PanelClient.group`, `PanelClient.take_over`). GRAPH's picker and patches (`patching`, the `panel` role's alone): `Surface.picker(by)`, the picker's render items as values (kind, file, label and group, in the groups' order, `graphview.picker`); `Surface.patches(by)`, the library's patches as the browser lists them (name, slug, title, note, boundary in words, open pins), read again only when the listing or a file's time moved, asked on a poll; the graph verb ``save_patch``, a group written as the library's patch with the layout the client's batch carries (`library.carried` under `saving`, read by `surface.library.carried_arg` with the ``token`` and ``serial`` of the map it was laid over, and written only over that map, `surface.library.carrying`, as the library's ``save``, ``save_as`` and ``save_new`` read and write theirs), dry through `Edit.save_patch`, its naming of the group one undo step; ``keep_layout`` (`patching.keep_layout`), a panel's own positions over its deck's loaded patch's or meta controller's map, named by the map's token and serial, kept on the map's owner for the saves no client asks for (`library.keep`), no undo step, nothing over a map another load moved. Its reads: `Surface.routing(by)` (`rows.routing`: every route's cells with its source's reading and its feel's this frame, the sources and gates offered and where each route's are among them, the macros and their subscribers, the modifiers with their inputs, params and output, the sinks, and the head's notes, the rows the last load's referee refused and why, the table's migration notes and the loops the patch keeps off: what the route rows and listening blocks draw, read once a frame by `PanelClient.routing`), `Surface.rows(by, ids)`, what drives each param (its routes in their router's words, with the macros scaling each, its desk and meta rows by glyph, `rows.glyph`, by name, `learns.row_name`, and by op, `rows.op_words`, a meta row with its layer, the macros that set its base, and the meta controller's sinks sending it out); `source(by, source, lane)`, a source's address and its adapter's name, None for a lane the deck lacks; `gates(by, scheme)`, the switches a row from a scheme may be gated by (a route's own gate is in `rows`, as the row names it and by its switch's address); and, of the params and the graph by shape, `matching(by, pattern)` (the ids a regular expression matches whole, `read.matching`), `wires(by, node)` (where a node's picture is wired, `read.wires`) `movers(by, kinds, held)` (the nodes of those kinds a mover may target, each its id and label, the node held first where the graph has it not, `read.movers`) and `feel(by, scheme)` (a lane scheme's own feel as its router runs it, a `Motion`'s fields, `read.feel`). The audio source (`surface/source.py`): `Surface.audio_source(by)`, what the AUDIO page draws (on, mode, words, rate, error, whether devices are listed and the chosen one's channels, a file's playing, position and duration, the media mixer's state while the videos' sound is the source), read a frame; ``play_file`` (``file``), named by no id, the audio engine playing a track (`AudioEngine.start_file`), a file it cannot play refused at landing in its words, a batch of its own and no undo step, the `panel` role's alone. The SYSTEM page's status lines (`surface/status.py`, the `panel` role's alone): `Surface.status(by)`, the hot reloader's status, error and restart, the stall log's error, line and count, the frame times (`Surface.frames`, `frametimes.FrameTimes.read`), the GPU blocks (the deck on air's, then what the deck off air costs; as data, `gpu_decks`), the device lines and what the loaded patch wants of the devices (as data, `device_rows`, `wanted_rows`; the outputs published and the desk log likewise, `publish_rows`, `desk_rows`), the outputs published out and the desk log, read a frame; the reloader, the watchdog and the fade are the app's, handed to the surface (`Surface.reloader`, `Surface.watchdog`, `Surface.fade`), else a deck's own. `Surface.alerts(by)`, the red banner's lines from the render watch (`watchdog.RenderWatch`, the app's `Surface.render_watch`, else a deck's own; a watch that raises said as a line) and whether a dismiss lets any go; `dismiss`, named by no id, lets the kept ones go (`status.dismiss`), no undo step, refused with no render watch; `Surface.dream_rate(by)`, the dream worker's steps a second; `Surface.lane_planes(by, scheme, index)`, the rotation planes an analyzer's lane drives from the deck's routes (`analyzers.lane_planes`, a meter's tooltip). The render outputs (`surface/outputs.py`, the `panel` role's alone, over the outputs and the render window's overlay the app hands the surface, `Surface.outputs` and `Surface.output`, else the deck's own): `Surface.outputs_page(by)`, what the OUTPUT page draws (the master dim, the driver's refusal of the dim, the scene's size, the overlay window's state, the graph in words and what it builds nowhere this frame, All outputs' block and each output's: its title, whether it is drawn and why not, its present's error, its dim, its picture port and its "shows:" line, what it shows in words, why it is black and where its hands come from, all read off the wired frame, `graphview.page_spec`); `Surface.black_outputs(by)`, the drawn outputs black for a reason other than the master dim, each output's reason kept while what it is made of is the same, read a frame by the status line, kept for each deck while the deck lives; `Surface.picture_choices(by, port)`, what a picture combo offers (`graphview.picture_choices`, each pick by name and in words, and the pick it shows now). A text param is set by `set`'s `text`, the `panel` role's alone (every other role is refused `outside` in words; a text param takes no other form, and no other param takes text), one undo step on its stack. The pad window (`surface/gamepads.py`, the `panel` role's alone): `Surface.pad(by)`, the pad the panel draws (a deck over a panel's `pad`, else the device registry's live gamepad) as it reads now (its buttons and hat, its raw axes, every `axis` lane, touch and motion lanes, tilt, what it is sent, battery, link, source, a Joy-Con's calibration), the model drawn by id, its rows on `by`'s deck by control and by address as data (each its target, op, value, words, `describe`, whether it is the model's own and whether node mode fills it and from the other `Deck`; a pair's poles), node mode's count, the sticks read as dials and their sectors (while the pad is on and reads this deck) and each sector's param by the first enabled `axis` route on it, the quiet stick lanes (`PadDevice.quiet_stick`), the free axes with no built-in job, the rows on an empty bank slot, and the totem's and the poi's state; its rows kept until the table, the model or node mode's rows move; `Surface.pad_feel(by)`, the `axis` lanes as the pad reads them and after the feel, and their names, what the feel plot samples. The pad window (`surface/gamepads.py`, the `panel` role's alone): `Surface.pad(by)`, the pad the panel draws (a deck over a panel's `pad`, else the device registry's live gamepad) as it reads now (its buttons and hat, every `axis` lane, touch and motion lanes, tilt, what it is sent, battery, link, source, a Joy-Con's calibration), the model drawn by id, its rows on `by`'s deck by control and by address as data (each its target, op, value, words, `describe`, whether it is the model's own and whether node mode fills it and from the other `Deck`; a pair's poles), node mode's count, the sticks read as dials and their sectors, the quiet stick lanes (`PadDevice.quiet_stick`), the free axes with no built-in job, the rows on an empty bank slot, and the totem's and the poi's state; its rows kept until the table, the model or node mode's rows move. The hands tracker (`surface/hands.py`, the `panel` role's alone, reached through the device registry the app hands over, `Surface.devices`, else the deck's own): `Surface.hands(by, axis)`, the setup's axes (each its side, feature, MIDI conflict and twin on the other hand), with `axis` its transfer, and what the open tracker sees this frame as data (status, port, the hands in and outside the box, the pinch switches, the box, each axis's live state, solo, sweep and levelling, the dance lanes by address), None with no setup; the verb `hands`, named by the tracker's role, a batch of its own and no undo step: `solo`, `calibrate`, `cancel`, `reset_ranges`, `level`, `clear_level`, refused in the tracker's words while none is open or it would not take the ask. A gesture's newer `perform` takes its older one's place at the queue's end, after what other clients sent in between. A reply carries what each param landed on in its three forms (norm, value, text) and its detent or choice, its performer in `Router.describe`'s words where one owns it, the deck as the panel says it, the epoch and the write serial. The read model (`read`): `Surface.snapshot(by)`, the client's deck as it stands, built only when asked and at most once a client every `SNAPSHOT_S` (each param's base, norm, readout, effective value, performer, whether the client may write it, an armed Learn; the graph section, the routes, the running ramps, the open questions, the client's selection, the clients with their decks and selections, the loaded patch; `lanes`, each lane scheme the deck's router names (`Router.labels`) with each lane's label and the routes from it as the router resolves their sources (`read.lanes`, `Router.lane`: each target's id, op and whether it is enabled; read from the deck's live table, `Bindings`; a lane is read by routes alone, which are the loaded patch's, so no row of the meta controller's desk, `meta.desk`, is among them); `loaded`, the loaded patch as a client draws it (`blob.loaded`: its name, whether it is dirty, compared whole, unsaved, on air, the library's status and warning lines and how many times each was said); stamped with the deck's epoch, the write serial and the event sequence); `Surface.describe(by)`, every param's record in the parameter surface's schema (`schema.param_record`, the one source `tools/param_surface.py` dumps from) less its value, fetched apart from the snapshot because it is about seven times its size, at most once a client every `DESCRIBE_S`; `Surface.describe(by, ids)` (over the wire, the `describe` op with `ids`), those params' records alone, unpaced for a panel (any other role at most `DESCRIBED_MAX` ids, once every `SNAPSHOT_S`), with what a control drawing each needs besides (`read.described`: a continuous param's fader marks, `schema.fader_marks`, its class by `schema.polarity` from its range and its effect file's `@param` line (`schema.effect_spec`), its detent, notches, ticks, the throw a double-click returns it to and a log range's ends; its readouts at the ends it was declared with; a taper's value at each detent; an alias's target as it stands; whether the undo history keeps its base, `watched`); `Surface.events(since)`, the event feed (`read.Watch`, `observe` once a frame in the scene-setter slot, comparing the write serial, each deck's epoch, table mark (a route edited in place among it, `writes.edits(Binding)`), landing and registry serial: `written`, `library`, `playlist`, `serial`, `graph`, `table`, `patch`, `params` (a param added or removed, or the effect files read again: read the descriptions again), `ramp`, `client`, `selection`, `question`, `answered`, `pressed` (a desk note or pad button pressed, its source as a row names it and the layer up on its desk, whatever rows took it: `MetaTable.heard` by `midi.MidiIO` and `Router.pad`, a press a learn took not said, drained once a frame, at most `routing.PRESSES` waiting), `recorder` (the surface's `recorder` tried a start, began taking frames, stopped, failed or finished a file: whether it runs, whether it is still `starting` (its encoder loading), the files it has finished, `Recorder.finished`, and its line, a start tried counted by `Recorder.starts` so a second failure in the same words is said too, the name of the file it records, `Recorder.file`, and of the files it finished last, `Recorder.done`; `hyperspace record` waits for its own file's name there, not for any file finishing), `edited` (a deck's loaded patch differs from when it was last said: its `name` and whether it is now `dirty`; `Watch._edited` compares `LoadedPatch.signature` only while a client other than a panel is connected, at most every `read.EDITED_S` of frame time once the write serial, the epoch or the table moved, else every `EDITED_IDLE_S`, and at once on a landing, a load or a save, said then only when it flips dirty, the load's own `patch` event saying the rest); the last `EVENTS` kept, one `serial` and one `edited` a deck among such events at the end standing for a steady writer's (`read.LATEST`), a reader whose place the log does not hold, or whose `run` names another log, an engine run before a restart, told `gap`), events and never values; `Surface.subscribe(by, ids)` and `take_feed(by)`, a fast feed (`read.Feed`): each watched id's base norm and value, effective norm, whether a source rides it, owner mark, learn mark and readout, and while a source rides it the effective value's readout (`read.entry`; to a panel, a text param's words as its value and readout, its norms 0; to any other role a text param is unwatched), only those that changed, latest-wins, and `Surface.values(by, ids)`, the same read at once (a client's first read of an id) with who performs each in `Router.describe`'s words (`owner`); the feed's streams (`streams`), ids that name no param, subscribed to, read at once and sent when changed as a param's are: a lane `<scheme>:<i>` (`{value, name}`) or every lane of a scheme `<scheme>:*` (`{values, names}`) as the client's deck's router reads them (`Router.feeds`, `labels`; None while the source is not live), and an analyzer's spectrum `spectrum@<id>` (`{db, freqs, seconds}`, its history read off the surface's `audio`, sent when a column was written, over the wire as lists, DEBT `wire-spectrum-whole`), an analyzer keeping its history only while some feed watches its spectrum (`streams.keep_spectra`, on each subscription and once a frame), and an analyzer's meters `meters@<id>` (`{inp, out, names, edges}`: each band's input and output level, name and edges in Hz, sent when a level moved); Learn's verbs (`learns`, the `panel` role's alone, each a batch of its own through the deck's `Learn`: `arm` with a `want`, `disarm`, `unbind` its desk rows and or its routes in the Learn's own undo step named by `learns.row_name`, `sink` on a port, `map` the picked desk control, `pick` a desk control (none: the picked one let go, `idle` its seconds with no click said; a control the sequencer page holds and the FINE button picked never, the Learn saying whose they are; no undo step), `complete` the armed learn by a desk control (`Learn.learn_control`, its own undo step; refused on a sequencer page's control and the FINE button); a `source` that is not words refused `bad-command`; a deck with no Learn refused `no-learn`; none raises a `written` event); the desk as its diagram draws it (`desks`, the `panel` role's alone: `Surface.desk`, the deck's words and, with a table, the first desk's layer, its lit rows as tables built once a `mark` that moves with the table's layer, serials and rows, and what each lit control says, shows and is worth now, `desks.says` and `desks.shows`; the FINE button's row while no row takes it, the sequencer page's header, node mode's count, the deck's words and the one the desk plays; `Surface.desk_control`, what a click on a control would do, `desks.mappable`; `Surface.desk_offer`, a picked control's offer by `learn.ranked` over `routing.desk_target`, kept while the pick, the table, the macros and the loaded patch stand); the desk as its diagram draws it (`desks`, the `panel` role's alone: `Surface.desk`, the deck's words and, with a table, the first desk's layer, its lit rows as tables built once a `mark` that moves with the table's layer, serials and rows, and what each lit control says, shows and is worth now, `desks.says` and `desks.shows`; the FINE button's row while no row takes it, the sequencer page's header, node mode's count, the deck's words and the one the desk plays; `Surface.desk_control`, what a click on a control would do, `desks.mappable`; `Surface.desk_offer`, a picked control's offer by `learn.ranked` over `routing.desk_target`, kept while the pick, the table, the macros and the loaded patch stand; `Surface.desk_lines`, the table's MIDI rows a line each, `desks.lines`: the patch layer's rows, the controls the loaded patch leaves dark (`desks.unmapped`), the meta controller's invariant and global rows, each by glyph, Akai's name, op and target, whether the registry has its target and whether it is the picked control's line on the layer up, built once a signature of the rows' fields); the params a picker offers, by rule (`picks`, the `panel` role's alone: `Surface.params(by, rule, ids=, but=, free=, node=)`, rows of values, each a param's id, label, group and its word, kind, tip, alias, modulatable, why no patch row may drive it and whether it is shared meta; the rules `any`, `route` (modulatable, no alias), `desk` (`routing.desk_target`), `pad`, `base` (a macro's base subscriber, `routing.base_refusal`), `scale` (continuous shared meta), `macro` (with `free`, the knobs doing nothing yet) and `node` (`graphview.param_ids`), kept while the registry's `serial`, the table's macros and the arguments stand; `picks.route_target`, `desk_target` and `pad_target`, the rules as predicates over one param or its view, which the menus ask); `link` (`tempo`, the `panel` role's alone, named by no id, a batch of its own, no undo step and no `written` event): the deck's clock follows Rekordbox (`on` true, `rekordboxlink.connect`) or runs free (`on` false, `rekordboxlink.disconnect`), what already is landing as nothing, a deck with no clock refused `no-clock`; `Surface.sequencer(by)`, the deck's step sequencer and envelope bank as they stand (`seq.reading`, its bank part `seq.bank`: the transport, the playhead, the steps the span holds and those that play, each lane's steps, mute and envelope; the bank's ids, cap, next id and the bank's refusal of an add; each envelope's knobs as it runs on them and its stage, progress, level and gate; JSON), None for a deck with neither; the envelope bank's verbs (`surface/seq.py`, the `panel` role's alone, each a batch of its own, one undo step on the deck's stack): `add_voice` on `env` (`Bank.add`, refused in `Bank.refusal`'s words) and `remove_voice` on `env.<n>` (`seq.voice_of`, the canonical id alone; `Envelopes.remove`, a lane envelope refused in the edit layer's words, `graphview.LANE_ENV_KEPT`; its step carries the library's marks), each checked by `seq.check` and refused `busy` while a step is held on the deck; `Surface.tempo(by)`, the deck's clock as it stands at the frame's time (`tempo.reading`: its tempo, where the beat is in the bar, the beat light, the meter's beats and group starts, the running tap burst and the seconds since its last tap, the Link's words and whether it is linked; JSON, also the snapshot's `tempo`), None for a deck with no clock; the displays' rows (`displays`, the `panel` role's alone, over the `displays.Running` the app hands over, `Surface.display_rows`): `Surface.displays(by)`, each connected display across the desk with its target, its ticks as they show and its window's error, what a row may choose, what keeping the rows said and the notes; `display_target` and `display_tick`, each a batch of its own and no undo step, landing through `DisplayList.set_target` and `Running.tick`, none raising a `written` event; a display's surface (`projection`, the `panel` role's alone, over the same rows' `SurfaceList`): `Surface.projection(by, tag)`, the display's row, its window's size and flips, the rows' refusal and whether the editor is open there (a read that keeps the editor open past `SurfaceList.look`); `surface`, the display's surface chosen through `SurfaceList.set`, one step on the meta controller's stack, which holds every row (`surfacelist.Kept`, `Undo.aside`), or with `held` a drag's draft on `Editing.draft`, so a drag is one gesture of drafts, one batch a frame, and its let-go one step; `surface_editor`, the editor opened or closed and what its window shows (test card, solo, slice, handles), no step; each refused in the rows' words, none raising a `written` event; an interface's analyzers, the meta controller's (`analyzers`, the `panel` role's alone, over the device registry and the band patches' control the app hands the surface, `Surface.devices` and `Surface.control`, or a surface of one deck and no meta controller that deck's): `Surface.interface(by, role)`, whether this Mac may edit the meta controller's analyzers (it has a device set), whether band patches open, the interface's channel count, status, channel labels and its analyzers as rows (`interface_map.rows`), `Surface.editable(by)`, that alone, and `Surface.band_patch(by, role)`, the patch an analyzer is on and whether its bands moved off it; the verbs `rename`, `retap`, `add_analyzer` (on the interface's role, a `patch` to open on it) and `band_patch`, each a batch of its own landed through `DeviceSet.update` / `adopt` (the meta controller's analyzers) then `DeviceRegistry.relist`, or `Control.load_preset` (its own step on the analyzer's stack), no undo step of their own and no `written` event, refused in `interface_map`'s and the device set's words; an analyzer's bands (`analyzers` too, the `panel` role's alone, over the control and the audio engine, or a surface of one deck and no meta controller that deck's): `Surface.analyzers(by)`, every analyzer the audio engine lists by id and label, `Surface.analyzer(by, role)`, one as its pane draws it (label, source, taps, live, whether a desk controls it, its bands' names, its open band), `Surface.band_patches(by)`, the library's band patches by name, and the verbs `add_band` (after the last, through the layout param, `Control.append_band`), `remove_band`, `open_band` (`Control.sel`, no step) and `save_band_patch` (`Control.save_preset`, a refusal said by the library), each a batch of its own, a band added or removed one step on the analyzer's own stack; the players' verbs (`players`, the `panel` role's alone, each a batch of its own, named by the player's number: `move_player` to a `duty` through `MetaController.move_player`, `register` a `role` the players or the device registry name through `MetaController.register`, each in the meta controller's own undo step, labelled as it labels it and closed when it lands, a move that moves nobody closing none, DEBT `player-steps-unlabelled`; refused `no-players` with no meta controller and `no-devices` with no device registry or an unknown controller; none raises a `written` event; a reply carries what the board says of the move: the decks left and reached, whether ⌘Z takes it back, a controller reopened and its rows), and their reads, the `panel` role's alone: `Surface.players(by)`, who holds what, each duty's deck, each pointer's, what `meta.players` said when it was read (`Players.error`), what ⌘Z over the board said, each held controller as the board draws it, and the device set's words, roles and which are on, off the meta controller and the device registry the app hands over (`Surface.devices`), or on a surface of one deck that deck's own; a Kinect's verbs (`kinects`, the `panel` role's alone, each a batch of its own and no undo step, reaching the device by its role through the device registry the app hands over, `Surface.devices`, else the deck's, a device the registry lacks refused `no-node`: `request`, checked by `kinectspec.check` and refused while no sensor is connected, then queued by `KinectDevice.request`; `place`, checked by `kinectspec.placed`, then `KinectDevice.place`, for this run; `fit`, the body tracker's `weights`, `iterations`, `height` and `reseed`, and `people`, the people tracker's `most`, `cut`, `cut_far` and `forget`, each checked against its bounds and refused `refused` by a Kinect without that tracker; none raises a `written` event); `Surface.kinect(by, role)`, what the pane draws of a Kinect (its telemetry, this run's placement, its status, the settings a sink drives, and each tracker's readings and settings, None for one it lacks), which has the device measure for the radar while it is read, and `Surface.kinect_ask(by, role, what)`, the body or the people asked for while it is read, both the `panel` role's alone; `Surface.cloud_crop(by, role)`, the crop quads of the first cloud node of the client's deck's patch naming the device, as tables; `Surface.learning(by)`, the id a Learn is armed on, which marks a control no feed watches (a trigger); `Surface.learn_state(by)`, the Learn as the panel's lines and menu say it (`learns.reading`: the id armed and its want, the controller an `@<role>` want names as the board reads it, a pair learn's + pole, what the last verb said, how many times and whether it was a refusal, the wants, the sink ports, and whether a MIDI adapter, a tracker (its axes' sides) and a live pad are open in the device registry), the `panel` role's alone; `Surface.undo_said(by)`, the words of whichever of the deck's and the meta controller's undo stacks spoke last, when, and whether every stack's history still stands as it was then (`standing`: `Undo.said_over` against `undo.moves`, the count of steps pushed, undone, redone and stacks cleared), the `panel` role's alone; `Surface.effect(by, name)`, an effect node as its file declares it (its file, label, tip, params, pads), its file's error and whether the faces draw, and `Surface.effect_ends(by)`, where every effect's paths end on the loaded graph in the strip's words (`effects`: every role may read both, in process; the wire's ops do not carry them); `Surface.shape_menu(by)`, the catalog as a form's menu groups it (`read.shape_menu`, every role's); `Surface.shape(by, i)`, shape `i` of the catalog (`read.shape`: its names, cells, dimension, family, symmetry, corners and edges as its built geometry counts them, and whether it is a fractal), the build's and so any role's, an index no shape has refused `bad-value`; an alias is read, and a command writes it, as the param it stands for (`read.real`, `Registry.real`), its undo step that param's; a `panel` client's batch is the person's own change (`undo.by_hand`, set as it lands and held through that frame's stack ticks; another client's batch lands with it off), so its step, pushed by the batch, its landing or the tick, takes the undo focus, read in the scene-setter slot so its effective value is the frame before's **Over the wire** (`wire.server.ControlDevice`, the app's own `control` device, `detected.OWN`, its options this Mac's `devices.control` settings; switched off, no socket and no `zmq`): ZeroMQ on one machine, `ipc://` in a folder of mode 0700 (one readable by others refused) or `tcp://127.0.0.1`; `control.json` (mode 0600) beside the sockets names the protocol, the endpoints and a token made at each open; a ROUTER for `hello` (the protocol's name and version exactly, the token, a role its `roles` setting admits, `performer` and `plugin` by default), `snapshot`, `describe`, `subscribe`, `picture` (a shared picture's server, `Surface.share_picture`; `kind`, `id`, `ids` and, for an atlas's page past the first, `page`), `batch`, `keys` (a ``panel`` session's window keys once a panel frame, `surface.keys`: what is down, the presses since its last, its typing and menu flags, what ⌘Z goes by and its own key rows; kept per session on `ClientsDevice.keys`, read by `app.Keys` through `ClientsDevice.panel_keys` ahead of the next frame's key rows, let go when the session ends or after `STALE_S` of silence; answered only when refused, offered in the welcome to a panel alone), `ping`, `bye`, the panel's `read`, the owner's `quit` (below) and a `panel` session's `panel` (how the panel process the engine supervises is, `panelwatch.Watch.read`, with `"do": "restart"` started again first; refused in words when the engine supervises none, `Surface.panels`, and to any other role; named in the welcome's ops to a `panel` session alone), each answered at once but a batch, queued to `ClientsDevice` and answered in the frame it lands; the `welcome` a hello is answered with names the ops (`OPS`; a panel's alone, `PANEL_OPS`, only in a panel's welcome), the verbs the client's role may send, `max_bytes` and `max_commands`, so a client can see what this build takes; a hello in the `panel` role (the owner's token, or `control.json`'s when the entry lists `panel`) makes the panel's session on the engine's side, on the meta controller's panel pointer (`MetaController.panel_pointer`), and its welcome names the reads it may ask (`reads`, `server.READS`: the `Surface` reads `ui_client.PanelClient` calls) and `max_reads`; a `read` is a list of `[name, args, kwargs]`, each asked of the session's client (but `UNASKED`'s, which take none) and answered together in one message, in order: `{"v": value}`, `{"t": type, "v": doc}` for an answer with a `to_json` (read back by that type's `from_json`), or `{"r": refusal}`; a name not in `READS` is refused `bad-command` in words, an answer JSON has no form for (an object with no `to_json`) `unfit`, a read that raises in words, and a request stops reading once it has spent `READS_MS` (4 ms), the rest answered `busy`, and skips a later read whose last cost (`Server.read_costs`, by `_cost_key`) won't fit the time left, the first read always answered, at most `MAX_READS` reads a request; `Server.read_cost` is the frame's reads in ms; the reading is capped a frame (`MAX_MESSAGES`, and `READ_MS` of reading, at least one), a request over `MAX_BYTES` drops its peer, and from any role but `panel` a request over `MAX_REQUEST` is refused in words unread and a batch over `MAX_COMMANDS` commands is refused whole; a PUB of every event the log holds, once, in order, with its `seq` and the log's `run` (published at the next frame's poll, the slot having read them after it); an XPUB of each session's fast feed under its own topic, every watched id as last read, so a conflating SUB loses nothing, held until the session's subscription reaches the server and sent whole at each subscription; a PULL for **ingest**, a performer's input and never a command (a DAW's host lanes, an XY pad held): a message is the session's ingest key (minted at each hello of a role in `INGEST_ROLES`, `performer` and `plugin`, and handed only in its `welcome` with the endpoint, `scheme`, `max_lanes` and the engine's `clock`) then `{"lanes": {<lane>: value | [value, at]}}` (at most `MAX_LANES` entries, else dropped whole), each value on 0–1 into the lane `control:<prefix>.<lane>` (`ingest.SCHEME`, reserved: no unit's role is `control`, `devicecatalog.CONTROL`, and no OSC device may take it, so no device's rows can name these lanes; the welcome says it as `scheme`; a route that reads a lane is the patch's, as an analyzer lane's route is, a desk row that reads one the meta controller's (`meta.desk`), the lane itself is never saved and its value is never an undo step; `Session.prefix`, the welcome's `prefix`: `<name>-<instance>` when the hello says an `instance` (a plugin's id kept in the DAW project, so two named alike never swap, and the same instance again ends its older session), else the name the client said hello with, so one that connects again feeds the lanes its rows name, or its id while another live session holds that name; a lane name of `ingest.LANE` form, no dot, so a client reaches only its own; at most `MAX_LANES` a client; made by its first value, holding its last, gone with its session); latest wins per lane, but a value whose `at` (the sender's monotonic clock) is older than the newest the lane has had never replaces it (one with no `at` stands and leaves it); a message under no live session's key is dropped and counted (`Server.unkeyed`); the frame reads at most `MAX_INGEST` ingest messages for at most `INGEST_MS`, every client's together, and the PULL queues at most `INGEST_HWM` a client (no CONFLATE on it: that keeps one message for every peer together); the lanes are `ingest.Lanes`, outside the surface (which feeds nothing itself): the control server publishes them in the feed slot (`ControlDevice.feed`, every deck alike), lists them as its `sources`, and an armed Learn takes a lane a value moved `LEARN_TRAVEL` from where it was when that arm began (`Lanes.learn`), so a routing row makes a lane a param's performer as an OSC lane is and nothing writes a base. What of it is saved: a route that reads a lane is the patch's, as an analyzer lane's route is (a Learn lands it as one step on the deck's stack); a desk row that reads a lane is the meta controller's (`meta.desk`); the lane itself is never saved; a lane's value is never an undo step. A session is its ROUTER identity's, handed to `Surface.land` as the batch's sender; it ends on `bye`, or when its peer has gone: each session is sent a `here` every `PROBE_S`, which ROUTER_MANDATORY refuses at once for a peer no longer connected (libzmq's heartbeats find a TCP peer gone silent); an idle client keeps its session. At most `MAX_MESSAGES` requests read a frame, a request over `MAX_BYTES` drops its peer; answers and publishes are sent without blocking, and one a full peer cannot take is counted (`Server.drops`), never waited on. With `owner` true (the per-user engine's, laid over by `daemon.control`) a second token, made at each open, is written with the pid and the command endpoint to `owner.json` (mode 0600) beside `control.json`, which names none of it: a hello carrying it is admitted in any role, `panel` included, and its session alone may send `quit`, answered `quitting` before the host's door out (`devices.Context.quit`) is asked to close; another session's `quit` is refused `role` in words, and one with no door `refused`. The sockets, sessions and tokens live on the device's `Server`, a hot-reload target. `wire.client.Engine`, the Python client (it imports nothing of the engine's): reads the token, says hello, reads the snapshot, follows the events (a `seq` out of order or another `run` is a gap, and a snapshot read again), sends batches, `ingest` (a PUSH with CONFLATE, each message every lane it has fed, so it never waits and loses no lane), undoes and redoes at once, waits out a `busy` snapshot | bases only, through `Param.set*` | names no transport (no socket, thread or event-loop import), imports no `ui*`, imgui or `dkit`, never calls `modulate` or `feed` (`tests/surface/test_protocol.py::test_the_surface_names_no_transport_imports_no_panel_and_never_modulates`); the panel's one door into the engine: the panel's import wall allows no other but the named exceptions (`tests/panel/test_import_walls.py`); node mode's read and verbs (`tests/surface/test_node_mode.py`); the allowlist (`tests/surface/test_allowlist.py`); whole or nothing, one undo step (`tests/surface/test_batch.py`); undo and redo, gestures, the graph's verbs (`tests/surface/test_undo_and_graph.py`); last in step 2, the cap, the queue's bound, the ramp (`tests/surface/test_device.py`, `tests/host/test_frame_order.py`); the snapshot, the descriptions, the events and the fast feed, an idle engine building no snapshot and saying nothing (`tests/surface/test_read.py`); a text param's set and words, the movers and the shape menu (`tests/surface/test_text_params.py`); the SYSTEM page's status lines (`tests/surface/test_status_lines.py`); a Kinect's verbs and reads, the crop and its read (`tests/surface/test_kinects.py`); the questions (`tests/surface/test_questions.py`, `tests/surface/test_removal_question.py`, `tests/surface/test_spawn_question.py`, `tests/surface/test_route_question.py`); the library's verbs and read (`tests/surface/test_library.py`), its files' verbs and reads (`tests/surface/test_library_shelf.py`); the playlist's verbs and read (`tests/surface/test_playlists.py`); pictures by name and the effect files (`tests/surface/test_pictures.py`); the table's verbs and reads and the pattern swatches (`tests/surface/test_rows.py`); the media verbs and reads, a channel's picture and a thumbnail by name (`tests/surface/test_media.py`); the sequencer's reading and the bank's (`tests/surface/test_seq.py`); the hands' read and verb (`tests/surface/test_hands.py`); two panels and a language client on one engine, many frames of interleaved random commands on both decks, never raise, refuse every command not taken in words, and end with each mirror and snapshot equal to the engine (`tests/surface/test_two_clients.py`); only `surface/wire/` names a transport, its client imports nothing of the engine's, and `import hyperspace.app` imports neither it nor `zmq` (`tests/surface/test_wire.py`, `tests/host/test_boundary.py`); a client over the real socket: plan 103 §5's values, ramps, cancel, dry, compare-and-set, the epoch, undo of a batch, a gap healed, a stalled or flooding client costing the frame nothing more, a flood of the largest batches holding the landing near its budget and no other client up, a gone client's session ended and an idle one's kept (`tests/surface/test_wire.py`); a reload of the surface with a client connected (`tests/host/test_hot_reload.py::test_a_save_of_the_control_api_keeps_every_client_connected`) |
| **Browser bridge** | `browser/` (`bridge`; the page it serves, `page.html` and `page.js`), run as its own process, `python -m hyperspace.browser.bridge` (its port, role and `--open` on the command line only; it writes no file) | a browser's way to the control API on one machine: an HTTP server on 127.0.0.1 (the page; `POST /hello`, a `hello` the bridge completes with the protocol, the engine's token and its own role, answered by the engine's `welcome` and a `page`, the page's name at the bridge; `POST /p/<page>`, one request answered as the engine answers it) and a WebSocket per page (`/p/<page>/events`: the events in order with their `run` and `seq`, and the fast feed as `{"ids": ...}`), each browser an engine client of its own through `surface/wire/client.py` (its own sockets and session, on a thread of its own); a slow browser's feed kept latest-wins and its events up to `EVENT_MAX`, then a `gap`; who may use it: a token the bridge makes at each start, in the printed address's fragment and then the tab's session storage, sent as the `X-Hyperspace-Token` header on a `POST` and as the WebSocket subprotocol `token.<token>` beside `hyperspace.bridge` (never a cookie, which would reach every server on this machine's loopback), every request's `Host` and a `POST`'s or a WebSocket's `Origin` this bridge's own (`127.0.0.1:PORT` or `localhost:PORT`), a `POST`'s body `application/json`; the engine's token never leaves it | nothing of the engine's: what a browser sends lands through its own engine session, under the engine's allowlist, deck pointer and epoch guard | imports nothing of the engine's (loads `surface/wire/client.py` by its path; `tests/surface/test_browser_bridge.py`), `websockets` only inside a WebSocket's upgrade, and the app imports none of it (`tests/host/test_boundary.py`) |
| **Host** | `app.py` (`--panel process`, the default: the app runs as this user's engine (`--panel process` implies `--engine`), its panel a process of its own, started and supervised by `panelwatch.Watch`; `--panel none` (`--no-panel`) and `--no-window` (which with no `--panel` starts no panel either): no panel started. The engine's process builds no panel, imgui context or control window and imports no panel module; any number of panel processes may attach, each its own session, keys and picture holds), `panelmain.py` (`hyperspace panel`, `python -m hyperspace.panelmain`: the control window as a process of its own, its title, size and fronting signal the hosts' leaf `controlwindow.py` (`TITLE`, `CONTROL_SIZE`, `FRONT_SIGNAL`, `Front`), so it never imports `app`: it finds the engine through the engine's folder, `--dir` or `daemon.folder` (`control.json`, and `owner.json`'s token, which admits the panel role), says hello in the `panel` role over the wire, opens its own GLFW window and GL context, shared with none, and imgui, where its kept place says, else on the config's `control_monitor` (with `--laptop`, which an engine run `--laptop` passes it, on the primary screen, the kept place neither read nor written), builds `ui.Panel(None, None, client=)` with no engine handle, its client a `PanelClient` over `surface/wire/remote.py`'s `RemoteSurface` and `RemoteDevice` (`PanelHost`); its window's swap waits on nothing (swap interval 0) and its frame is paced by the pictures instead: it sleeps `media.remote.Pictures.wait()` first, then imgui's new frame, `PanelHost.keys` (a hook handed the window and the panel; by default `ui_keys.frame` over a `ui_keys.Reader` of its window: its chords claimed, the rest sent to the engine as a `keys` message, its own key rows), `RemoteSurface.tick`, the panel drawn, `replay.grab` of the GRAPH canvas into its own `outputs.CanvasTap` when the engine reads `panel:graph` from it; files dropped on its window are its own (`ui_media.on_drop`); the panel's modules are hot-reloaded in its own process as the engine's are in the engine's (`hotreload.HotReloader` over `PanelHost.targets`, polled before each frame, a save that does not take said on stderr and on the banner, `PanelHost.reload`; `panelmain` itself is cold; the panel's side of the wire, `surface.wire.remote`, is on the watch list and its connection, surface and device are among the targets, so the refusals it makes are the class the pages test for); a page that raises costs its frame, said on the banner and once on stderr; it reads and writes its own preferences: the window's place, `machine.json`'s `windows.control` (`placement`), GRAPH's `panel` namespace (`ui_pane`), `navigation.json` (`ui_nav`); an engine that stops answering, whose process has ended, or that answers `no-client` (one started again in its place, which ZeroMQ reconnects the old socket to) is said on its window and looked for again as a new session, every picture asked of the new engine at once (`Pictures.attach`), its loop waiting on the window's events (`IDLE_S`) while it has none, and a read waiting on an answer gives up once the engine has gone (`Connection.ask`), `--supervised` exiting instead, as on a `bye` the engine sends unasked or the end of its stdin (the supervisor holds it); a signal or its stdin's end makes a read it waits on give up at once and skips the `bye` (`Connection.stopping`), so a stop fits inside the engine's quit (`BYE_S` + `TERM_S` < `app.QUIT_HARD_S`); it says `bye` and exits 0 (`CLOSED`) only when its window is closed (or `--frames` ran out), 1 (`GONE`) on any other end, which a supervisor reads as a panel to start again; the engine's pictures are its client's pictures seam, `media.remote.for_this_mac` on its own GL context (`PanelHost.pictures`, handed to each `PanelClient` it makes); its loop's own frame times are its own record (`PanelHost.times`, a `frametimes.PanelFrames`: each frame split into its parts, its hitches), drawn on its SYSTEM section from the panel's `own_frames` and said to the engine once a second (`say_frames`, the wire's `panel_frames` op); imported by nothing of the engine's), `hotreload.py`, `filewatch.py`, `glfwreads.py`, `placement.py`, `watchdog.py`, `frametimes.py` (the control loop's recent frame times, handed to the surface as `Surface.frames` for SYSTEM's frame-time card), `patchthumb.py` (a saved patch's thumbnail from its deck's picture to the library's file, below) | construction order, the frame loop (plan 59: the world's step, `_step_world`; a palm into the world, `palm_in_world` / `palms_in_world`, through the ghost hands' calibration), the windows and render outputs, the engine's own objects beside the decks (`app.Stage`: the outputs' slots, the recorder, GRAPH's preview and monitor, the displays' rows, the playlist, `app.restart`'s ask, this Mac's panel key rows at launch, which the table's rows settle a chord with while no panel has said its own), which the surface reads and `frame` draws with, the keys (`app.Keys`: every output window's and each panel session's; `Keys.begin` once a frame before step 1, its ⌘Z place `Keys.where`, which `undo.where` reads, and its own rows `Keys.chords`; a panel session's press its only edge), a file dropped on output 1's window handed to the first panel session that draws a window (`Surface.dropped`, `Surface.draws`: the host's own drawn panel, a panel process from its first `keys` message), the hold (plan 38: the program's held wiring, bus cables and values, the preview renderer), the reload watch list, the stall log, where the library is (`library.path` in this Mac's store → `Library(path, machine=home)`) | bases for the relative writers (↑ / ↓; the pad's sticks are the pad device's own, `gamepad.steer`); no key of its own but `app.LOOP_KEYS` | builds the device registry over a `detected.DeviceSet` (`app._open_devices`: every device behind its own entry, what is plugged in listed from the first frame) and the dream worker behind `dream.enabled` (`_open_dream`, the one gate left); `Host.devices`, one close list `Host.adapters == (media, devices, dream_io)` (the media close first); importing `app` imports no gated adapter, no `osc`, no `pythonosc`, no `torch`, no `leap`, and (plan 39) no `hyperspace.segment`, `Vision`, `CoreML` or `torchvision` (`tests/host/test_boundary.py::test_importing_app_leaves_every_gated_adapter_unimported`); the host hands the program renderer the `segment` namespace (`renderer.segment_cfg`) and closes its segment workers beside the dream's, at quit and restart; `placement` is a leaf (`tests/host/test_boundary.py::test_placement_imports_nothing_from_the_package`) |
| **Engine and command line** | `daemon.py`, `cli.py`, `probe.py`, `probe_sample.py`, `panelwatch.py`, `macapp.py` | this user's one engine: its one runtime folder (`~/.hyperspace/control`, the control server's own default, or `$HYPERSPACE_ENGINE`), holding only runtime files, written at a start and removed at a stop: the `flock`ed `engine.lock` (`daemon.hold`, `holder`: the kernel lets it go however the process ends, so a crash leaves nothing held), `engine.log` (kept after a crash or a start that failed, to say why), `control.json`, `owner.json` and the sockets; what it lays over the app's own `control` entry for its run (`daemon.control`: the server on, in that folder, with an owner token, over this Mac's settings for it, the store's `devices.control`; through `detected.DeviceSet`'s `own`, so every relist keeps it, and never kept), and what a dead engine left (`daemon.leftovers`); whether there is a panel, one choice a launch makes (`panelwatch.MODES`, `--panel` `process` or `none` on the app and on `engine start`, `--no-panel` for `none`; `process` by default, `none` with `--no-window`): with `process`, the engine's panel process, supervised (`panelwatch.Watch`, held by the app and handed to the surface as `Surface.panels`: started once the frames run as `python -m hyperspace.panelmain --dir <control folder> --supervised` with `HYPERSPACE_PANEL_ID`, in a session of its own, its stdin a pipe whose end of file is its bye; watched by the thread `panel-watch`, never the frame, a look that raises said on SYSTEM and the watch looking on; a crash, any exit but 0 or a signal, said on the event feed as a `panel` event, `exited` with its code or signal, then started again after a growing wait, `restarted`; `CAP` crashes within `CAP_S` and it is left down, `given_up`; exit 0 is the panel closed at its window, `closed`, not started again; stopped at the engine's quit and before ⌘R's restart, the pipe closed first and a signal only if it stays, `stopped`; `FRONT_SIGNAL` sent on to it; its line on the SYSTEM page, `status.read`'s `panel`, a crash a loud line), the frame's share being `Watch.tick`, a look at a queue; the command line `hyperspace engine start [--no-window] [--panel …|--no-panel] / stop / status` (with the panel's line), `panel` (bare: the engine's supervised panel started again when it supervises one, else a panel process here, `panelmain`; with `panelmain`'s flags, always a panel process here), `panel restart` (the `panel` op's restart, waited for until the watch says it carried that restart out, its `answered` reaching the `asked` the restart was answered with), `load` (onto the deck off air, as a pad loads it; `--air` onto the deck on air), `set`, `undo` / `redo` (`--stack deck|meta`, the panel's step back or again), `record`, `publish`, `probe` (read-only JSON of what SYSTEM and the screen show: `frames`, `passes`, `state`, `stages`, `activity` through the ``probe`` read, each panel process's own frames in `panels` and beside the engine's in `frames`, `sample` through macOS's `sample` on the engine's pid or a panel's; see the `probe.py` row), each a client of the engine as its owner (`owner.json`), landing on the panel's deck: a `set` of a patch's param is a step on that deck's stack, of a meta param on the meta controller's, and a `load` the library's step on the deck's stack; answering in the engine's words with its exit code (0 landed, 1 refused, 2 unread, 3 no engine) | nothing: every verb is a batch through the control API | `app.main --engine` takes the lock before GLFW and lays `daemon.control` over the app's own control entry; `--no-window` opens no window to see (no output window, no display row read or spot saved: output 1 drawn on the root's frame target); the engine draws no panel, and `panel:graph` is the canvas a panel process publishes (`Surface.panel_graph`, a `PanelSource` whose `remote` is the Syphon kind's `named` source for `media.shared.GRAPH`'s server); the engine's shared pictures are `media.remote.engine_shared()` in every mode (Syphon on macOS, a stand-in elsewhere); `--panel process` makes the launch `--engine`, whose owner token, in its folder, the panel process says hello with, so a plain `hyperspace` holds the engine's lock and a second one is refused in words; a panel process told to go (a signal, or its stdin's end) before its loop runs exits at once, so an engine's quit during its panel's startup stays inside `app.QUIT_HARD_S`; `panelwatch` is a leaf of the standard library, watched by the hot reloader (its state on the `Watch`, `targets`), and `cli` imports it only to read `--panel`; the console entry point is `cli.run`, which hands any command line with no verb to `app.run` unchanged; `cli` imports only `daemon` and loads the wire client from its file, nothing of the engine's (`tests/host/test_daemon.py::test_the_command_line_imports_nothing_of_the_engines`); `daemon` is a leaf of the standard library, and `hold` tries the lock for `HOLD_S`, since a `holder` looking takes it shared a moment; the engine for real (`tests/host/test_engine.py`, slow) |

**Everything points at the registry; the registry points at nothing
above it.** Devices and sources feed the router; the router writes
offsets; the panel, the desk and the library write bases; the render
stack only reads.

**Leaves** — modules that import nothing from the package, so anything
may import them: `writes`, `analysis`, `bandshape`, `tapers`, `motion`, `undo` (but for its words, `undospec`), `placement`,
`patterns`, `modbank`, `glsl`, `gamepad`, `apc40spec`, `apc40`,
`generic`, `ddjflx4`, `watchdog`, `frametimes`, `modgraph`, `pointer`, `world`, `surfaces`, `field`, `flight`, `paramspec`, `machinestore`, `filework`,
`nodespec`, `modspec`, `libraryspec`, `learnspec`, `undospec`, `routespec`, `hands/spec.py`, `media/spec.py`, `hands/signal.py`, `hands/tape.py`.
`devices` imports nothing from the package at load: every adapter, and
`routing`, only inside a function. Near-leaves: `fx`
and `masks` (plan 39) import only `glsl`, and `outputs` only `glsl` and `surfaces`; `grip` (plan 60) only `world`; `geometry` only `paramspec`; `shapestore` only `geometry` and `fractal`; `tempo` only `modspec`; `view` `flight`, `geometry`, `fractal`, `morph`, `nodespec`, `writes` and `world`; `sandbox` only `field`, `flight`, `geometry`, `shapeframe`, `view` and `world`; `lfo` and
`envelope` only `modbank` and `modspec` (plan 31), `sequencer` only `modspec` and
`hands/core.py` only `hands/spec.py` (all of them but `outputs`, `masks`, `geometry`
and `tempo` also `writes`, whose `Observed` their settings are;
`hands` and `sequencer` by the owner, 2026-11-25); `modifiers` only
`motion`, `tapers` and `routespec`; `listening` only `bands`, `modspec`, `motion` and `writes`; `routing_sources` only `motion` and `modspec` (plan 44 D2,
`tests/routing/test_import_walls.py`); `metastore` only `machinestore`; `players` only `machinestore` and `duty`; `devicecatalog` only the pure leaves (`kinectspec`, `apc40spec`, `duty`, `pads.models`); `devicesettings` only `devicecatalog` and `machinestore`; `groupmeta` only `devicecatalog` (and `analyzer`, lazily) (`modgraph` is held by
`tests/routing/test_import_walls.py::test_each_leaf_imports_only_its_allowed_neighbours`; `modifiers` by convention
and the hot reloader's order test). The pure leaves of these and of the
engine's subpackages, functions, constants and value types alone, are the panel's to
import: `tools/panel_reach.py`'s `PURE`, which the panel's import wall allows beside
`surface` and the panel's own libraries (`tests/panel/test_import_walls.py`).

### Where state is kept

**Two things are on the screen: the meta controller and the patch.** A patch
(a loadable patch in `<library>/loadable/`, or a group's patch in
`<library>/patches/`, §3.11) is saved when you save it, and it is what the
library shares between Macs. Everything else saves itself, on this Mac: the
meta controller, this Mac's device settings, the panel's settings and the
windows. There is no document that bundles them, nothing to open, and no
Save but a patch's.

**This Mac's memory is one file, and its store is on neither side of the
wall.** `machinestore.py` reads and writes `<machine>/machine.json` (the
machine home: `~/Hyperspace`, or `$HYPERSPACE_HOME`), schema
`hyperspace.machine/1`, one namespace per owner (`machinestore.OWNERS`):

| Namespace | Owner | Holds |
|---|---|---|
| `library` | `library.py` (`config.py` reads `path`) | `path` (where the library is), `recent_patches`, `launch_opens` |
| `meta` | the meta controller: `metastore.py` for `metastore.KEYS`; `meta.desk` by `routing.DeskPlace` (`routing.DESK`); `meta.players` by `players.Players` (`players.KEY`) | below |
| `devices` | `devicesettings.py`; `devices.displays` by `displays.py`, `devices.surfaces` by `surfacelist.py` | this Mac's facts about each physical unit, keyed by role (below) |
| `panel` | `ui_pane.py`; `pace` by `panelmain.py` (`PACE_KEY`, read at its start, written by hand) | the panel's own settings (`graph.side_w`, `graph.side_open`, `graph.rail_open`, …); `pace`, a panel process's pacing (`media.remote.PACINGS`; an unknown word is the default) |
| `windows` | `placement.py` | where each window was |
| `publish` | `media/publish.py` (`load_here`, `save_here`) | `ndi`: each output's NDI sender as this Mac last chose it on the panel (output number → name, "" off), over the `output` namespace's at a launch |
| `output`, `record`, `dream`, `style`, `trackpad`, `totem`, `segment`, `poi` | `config.py` (`config.SECTIONS`; `record` also `media/record.py`'s preset and sound) | this Mac's config: `config.load` reads each at a launch and checks it, a bad value a note with its default standing; only what differs from a default is there |

One lenient reader (`read`: no file, a file that does not parse or a
namespace that is not an object is empty; it never raises) and one writer
(`write`; `keep` where a failure costs only the memory) that merges one
owner's keys under a lock (the process's and a lock on the folder) and
replaces the file whole through a temporary file; a file of another schema
is never written over (`StoreError`, naming `tools/migrate_library.py`).
Nothing is cached: a hand edit is what the next read returns, and a hand
edit is for when the app is closed. The SYSTEM page shows the config's
notes but edits none of its keys (DEBT `config-keys-not-on-the-system-page`).
A new preference is a key in its owner's namespace; a new owner is a name in
`OWNERS`; no new file, reader or writer. The store imports the standard
library alone and holds no engine object, so both sides call it directly:
the library reads its keys when it is made, before a panel exists
(`Library._kept`), and the panel reads and writes its own settings
(`ui_pane.read_doc` / `write_key`) in the folder the `lines` read names
(`machine`). `tools/panel_reach.py` lists it as `SHARED`, which the wall
allows and `tests/contracts/test_panel_reach.py` holds to the standard
library.

**The meta controller saves itself** (`metastore.py`). It is this Mac's:
`library.MetaState` (`lib.meta_state`), the store's `meta` namespace. Its
keys (`metastore.KEYS`):

- `values`: the shared meta params' bases (tempo, the hands, the analyzers'
  tuning `band.<id>.*`, output);
- `modules`: each shared meta group's module preset;
- `bank`: the desk's pads, `library.SLOTS` loadable patch names;
- `startup`: the loadable patch Home and a launch bring up; `plays`: the
  playlist a launch starts;
- `layout`: GRAPH's positions of the meta controller's nodes;
- `analyzers`: id → `{"source", "taps", "name"}`, `source` a catalog role;
- `groups`: each spawned group's meta members by its patch name,
  `{"patch", "members", "name"}` (`groupmeta`, §3.11);
- `bridge`, `osc`, `midi_out`, `clouds`: its own devices
  (`MetaState.device_entries` lists them for the registry; a recorded
  cloud is set by a hand edit, DEBT `clouds-in-the-meta-controller`);
- `inputs`: the named inputs a person pointed at a source, input id →
  address (`listening.Inputs.pointed`, §3.8a); one that fills itself is not
  here.

Two more keys of `meta` are written by their own owners, never by the
saver: `meta.desk` (the meta controller's rows, §3.8) and `meta.players`
(who holds which controller and each player's duty, `players.py`).
`Library` lands the state at `attach` (`MetaState._take_meta`, what the
store says; DEBT `meta-state-in-an-install-files-shape`) and offers it as
it is now (`MetaState.to_meta`) to a `metastore.Saver`
(`Library.offer_meta`: at each library poll, and at once after a bank
change), which compares it with the last offer and hands it to its worker
thread `metastore.SAVE_S` (2 s) after the last change; the worker writes it
through `machinestore.write`, and `Library.close_meta` writes what waits at
quit. A failed write is said and tried again with the next change. The
frame thread never touches the disk. Undo is the meta controller's own
stack (`undo.push_meta`, `MetaState.mark`).

**This Mac's device settings** (`devicesettings.py`, the `devices`
namespace) are facts about one physical unit on this Mac, keyed by role: a
unit's settings are its catalog model's `defaults` with this Mac's entry
laid over them, key by key (`devicesettings.settings`; `keep` writes only
what differs from the default). `devices.leap.calibration` holds the Leap's
whole calibration, a `hyperspace.hands/3` document read and written as a
file is (`devicesettings.Place`). `devices.displays` holds the display rows
(`displays.py`: by display label, target `output.N` / `control` / nothing,
fullscreen, flips) and `devices.surfaces` each display's projection surface
(`surfacelist.py`); both are written off the frame through a
`metastore.Saver` with the `devices` owner. Device settings are never needed
to make a group work: a unit with no entry runs on its model's defaults.
**Whether a device exists is never stored**: devices are detected (§5,
"Devices").

**The action log is the performer's data, not state.** While it runs
(`actions` over the control API, panel role alone; SYSTEM, ⌘K and a badge),
`surface.actions` writes what the person does at the panel to
`<machine>/actions/<when>.jsonl` (`actionlog`): each landed batch of a
panel session, and what the keys (the panel's and the render windows') and
the controllers (a desk, a pad) write and fire, with every changed param's
value before and after, and the patch, graph and routes it happened in.
`Surface.land` is where the batches are taken, a MIDI desk's too. Keys and the
other controllers pass no batch: the frame enters `actions.watcher` around the keys and around each
controller's turn in `DeviceRegistry.poll`, and `Param.set` and a trigger's
`fire` tell it (`writes.tap`, None at every other time). Not logged: refused
and dry batches, reads, other clients' writes, what a performer adds to a
base, the render window's mouse, and the panel's own settings (its pane, its
layout). Nothing in the app reads a
log back. `tools/action_review.py` serves a page on 127.0.0.1 that cuts a
log into stretches and takes a person's words for each, saved beside it
(`<when>.review.json`), and exports pairs of words and `set` commands
(`tools/action_pairs.py`, which says their form).

**Where new state goes.** If it must keep running when the patch changes, it
is the meta controller's (`meta`). If it belongs to one look, it is the
patch's. If it is a fact about one physical unit on this Mac, it is a
device setting (`devices`). To carry any of it to another Mac, or keep it
for later, put it in a group (§3.11). Whether a device exists is never
stored. Supporting a new device type is a catalog record
(`devicecatalog.MODELS`) made from a real probe (`tools/device_probe.py`).

**Retired files are the migration's, never the app's.** The app reads none
of these: `devices.json`, `devices.here.json`, `devices.last.json`,
`<library>/installs/`, `displays.json`, `surfaces.json`, `bindings.json`,
`players.json`, `hands.json`, `config.toml`, `record.here.json`,
`publish.here.json`. Only
`tools/migrate_library.py` and `tools/migration/` (which only it, other
tools and the migration's tests import) read or name them, and
`tests/contracts/test_retired_files.py` fails when any other code names
one, beyond the list it holds, which only shrinks: the tests that still
write a config as TOML (DEBT `config-toml-reader`) and the launch's look
for an old MIDI map (DEBT `old-file-names-in-the-app`). Nothing new is
built on them. No list of devices is built in memory either: the registry's
entries are the `DeviceSet`'s, each checked by `deviceentry.checked`, and the
config holds no device. Each Mac runs
`uv run python tools/migrate_library.py --apply` once.

**Old files are the tool's, never the app's.** The app reads the current
schema of each of its files only — a loadable patch `hyperspace.loadable/28`
(`schema.refusal`), a patch `hyperspace.patch/18` (`patches.forward`),
the meta controller's rows `hyperspace.bindings/18` (`routing.refusal`),
the Leap's calibration `hyperspace.hands/3` (`hands.core.refusal`),
a display's surface `surfaces/3` (`surfaces.read`), the store
`hyperspace.machine/1` — and refuses an older one whole, in words naming
`tools/migrate_library.py`, nothing landed and the file untouched. The
library reads only its own folders (`loadable/`, `patches/`,
`playlists/`), and the meta controller's values and a patch's values only
in today's ids. Every step that lifts an old file lives in
`tools/migration/`, one module per lift (each module's docstring says what
it lifts and from what), `graphmigrate` and `oldsection` among them for the
graph section — which only the tool, other tools and the tests import;
nothing under `hyperspace/` does
(`tests/library/test_old_files_refused.py`, `tests/library/test_machine_files_lifted.py`).
Every test outside the migration's own (each `*_lifted.py`, the ladder's, the
refusals of an old file, the migration boundary, and `tests/lifted.py`, which
lifts an old document for them) builds its frames and documents in today's
words: `tests/frame_runs.py` (the factory look with a run of effects, the
hands in the scene or laid another way, the scene's trail, a backdrop
channel; `over` for a test's own wires, `as_saved` for a section as a save
writes it), `tests/wiredframe.py` (what each window shows — the picture,
the hands over it, the hands before the effects — as its output's own
picture wire), `tests/built.py`
and `support/loadable.put` (a current-schema document only).
`tests/contracts/test_tests_speak_current_words.py` keeps `tools.migration`
to those tests by scanning every test module's imports, a helper's included.

**The graph section is read in two places.** `graph.read_graph` reads only a wired
frame in today's words and refuses anything else in words: a section with
no `"frame": "wired"` (`UNWIRED_SECTION`), an entry kind it does not know
(an old `history`, `lookback`, `echo`, `dream` or `copy` entry), a key a
node does not take (an effect's `after` / `into`, the hands' `into`); a wire
naming `lookback`, an echo or an old id is refused as no node.
`tools/migration/oldsection.py` is the migration's own reader of an older
section — unwired, in the old ids, with placements, the history and the
look-back (`oldsection.read`, `OldSpec`) — which `graphmigrate` reads
every old section through. What the app shares with the migration lives in two near-leaves
that import only `graph` and each other: `schema` (the loadable patch's kind, `SAVE_SCHEMA`, `BUS_KEY`,
`GROUPS_KEY`, `schema_version`, `group_number`, `effect_of`,
`section_effects`) and `framewords` (the factory frame `factory_wiring`,
the scene's pins `DEPTH_PIN` / `COVER_PIN`, the folded look-back's,
dream's and hands overlay's group names and defaults, `merge_entries`).

---

## 2. The frame

`app.main()` is the only entry point. It builds an `app.Host` once and
runs `app.frame(host, now, dt, fps)` in its loop — the one place the
frame order exists. `main` keeps what needs the window system (events,
`imgui.new_frame()`, `now` and `dt`, the swaps).
`tests/host/test_frame_order.py::test_the_frame_runs_in_the_documented_order_and_a_clean_frame_clears_the_toast`
pins this order over stubs:

| # | Step | Writes |
|---|---|---|
| 0 | `clock.tick(now)`, `reloader.poll()`; no polled key quits (the close button, Ctrl+C and the window manager's ⌘Q do); ⌘R restarts (claims R's edge first) | — |
| 1 | `router.keys(keys)` — key rows, R, F1–F8 / ⇧F1–F8, ⌘Z among them; ↑ / ↓ ride `view.depth4` (`_ride_depth`) | bases |
| 2 | `devices.poll(dt, now, router=, learn=)` — **the scene-setter slot**: every open device in the device set's order is polled (`poll`), offered to an armed Learn (`learn`), then delivers its rows (`act`); after the last of them, the control API's clients (`DeviceRegistry.clients`, a `surface.ClientsDevice`): the batches clients sent, each client's in the order it sent them and clients taking turns, at most `MAX_BATCHES` a frame and, past `BUDGET_MS` of landing, a `panel` client's alone, each landed whole or refused whole (`Surface.land`), then every ramp moved one frame (`Surface.step`), so a client's write lands after a desk's and the last writer wins. The pad: `Pad.poll`, `gamepad.learn_from`, `router.pad(pad)` (the `axis` lanes fed, then the button rows), then the sticks' steering job (`gamepad.steer`: each stick or trigger no route names, through `nudge` / `scale`, `router.claimed("axis")`); each MIDI desk: `MidiIO.poll` — the rows of its layer that is up and the invariant rows, knob glides, an armed desk Learn's candidate; the bridge and a `midi-out`: their ports looked for again; an OSC device: its socket read, its hits as rows; a cloud: its frame; the `control` device (`surface.wire.server.ControlDevice`): the events and fast feeds the clients device read the frame before published, then what came since taken from the channel's thread at one call and at most `MAX_MESSAGES` requests read, each batch queued for the clients device, which lands it later in this same slot, then at most `MAX_INGEST` ingest messages for at most `INGEST_MS`, each value into its client's lane (`Server.ingest`). Every ~30 frames the registry also asks its store whether the device set moved, a unit plugged in or the meta controller's devices changed (`DeviceRegistry.watch`). Right after it, `media.poll(dt, now)`: each of the deck's channels checks whether the id at its slot changed (a source opened, the old one queued for the closer thread), steps a timed source's transport and tells its source where to be, and every second asks the resolver again; it decodes, scans and joins nothing | bases (`media.<c>.*` are read, not written) |
| 3 | `router.follow_macros()` — a macro whose base moved sets its base subscribers' bases | bases |
| 4 | `undo.tick(now)` — when a write has marked (`writes.serial`) or one of the few polled parts moved, compares the watched bases and the loadable patch's table with last frame's | nothing |
| 5 | `output.apply()` for every output; `renderer.bg_alpha` and `renderer.dim` handed over | window state |
| 6 | `mouse.poll(shift)` — turn, pan, zoom, as a controller's commands | bases |
| 7 | `audio.step(dt)` (every source bus drained, AUDIO's pick published as `audio`, every analyzer device stepped as one pool), `audio.publish(router)` (each analyzer device's lanes fed as `lane@<id>`), `clock.publish(sources)` (the clock's, `tempo.clock:beat` and `tempo.clock:bar`), `Host.recorder.hear(audio)` (while a recording runs, this frame's samples of its sound to its writer) | lanes |
| 8 | `devices.feed(router)` — **the feed slot**: the hands feed `hand` and `hands` (`HandsIO.poll`, which may complete a hand Learn and makes the frame's DAW messages); the bridge feeds `ext` and publishes its labels and rests; an OSC device feeds its role's axes; the control server feeds `control`, the lanes its clients ingest (`ingest.Lanes.publish`) | feed |
| 9 | the modulator banks and the sequencer, **inside the pass** (step 10): every bank's `begin` and `publish` first (the LFOs, the envelopes — a held global trigger lands and moves `clock.epoch`); then `Router._step_sequencer` — `Sequencer.step` fires each crossed step's envelope (`Envelopes.fire(n, at=t_k, gate=…)`) and feeds `seq`; then the plan, where each voice steps at its own node (`Bank.step_one`), feeding `lfo` and `env` (plan 28 N0, plan 31) | feed |
| 10 | `router.modulate(chain, dt, now)` — the modulation patch (`Router.modgraph`, `modgraph.order`) in dependency order: at a bank voice's node (an LFO's, an envelope's) it steps; at a modifier's it steps the modifier and writes its `mod` lane; at a param's, every live performer row on it calls `p.modulate(offset)`, and a param a later node reads (a `scale`, a macro behind a depth subscriber, an LFO knob, a modifier's own param) is landed there and then (`Param.apply` under the frame's mark) | offsets; the `lfo`, `env`, `seq` and `mod` lanes; the objects of the params the pass reads |
| 11 | `reg.apply()` — base + offsets onto every other live object (a param the pass landed under this frame's mark is skipped) | objects |
| 11a | Plan 44 D4: each deck off air's `router.modulate` and `reg.apply` (a row on a shared meta param a hot reload left standing dormant, row 745, so it reads this frame's meta controller values; no door lets one in, row 743; its macros at step 8's slot, its integrator with the on-air deck's) | that deck's objects |
| 12 | `devices.send(reg, chain)` — **the sink slot**: the bridge sends its sink rows (`routing.sink_values`: effective values, the lanes) through `Bridge.send_values`; `hands-daw` sends the hands' DAW messages and its own sink rows | nothing in the app (MIDI out) |
| 13 | `view.integrate(dt)` — each shape's spin turned by the exponential of dt × its plane rates (`ShapeState.integrate`: its quaternion pairs, only XY, XZ and YZ under the 3D switch), its phases moved with it | an object, directly |
| 13′ | `app._space`, `app._reroot` — plan 64: a self-similar shape's view crosses between outside (the shape an object: the world's offset on it) and inside (too big to keep whole in the hand rig's box, or gone into a cell: the space) — `fractal.wants_inside`, `go_inside` / `go_outside`, `World.to_space` / `to_object`, nothing redrawn — then is re-rooted (`ShapeState.reroot`, `fractal.step`): once its scale passes a level in or out, the same picture from the cell under the middle of the screen (`ShapeState.dive`), the move landed on the bases of that shape's `scale` / `position.*` (`fractal.place_ids`, by the `sid` each step takes), and on the view (a crossing's or a flight's turn on the shape's `dive_turn`, apart from the orientation params a route may hold); only ever inside, so an object is never re-rooted. After the world's step, `app._fly`: inside, the grip's flight of the space folded into the shape's pose (`fractal.fold_flight`). Each runs for every shape node (`app._shape_ids`), each against its own world object; nothing for a shape that is no fractal. Guarded on its own | the view, each shape's placement params' bases, its object's offset and home |
| 13a | `app._step_world(h, dt)` (plan 59), guarded on its own — every geometry node and camera of the on-air deck placed at its node's pose as it landed (`app.placements`, `World.sync`; inside a fractal the shape is the space, its home the identity), then (plan 60) `grip.apply`: the on-air deck's grip (`reg.grip`) onto its target's body, joint and clutches (`grip.lane_closed` on the on-air router), then `World.frame`: the puppets (`app.palms_in_world`: each palm through the ghost hands' calibration, read after `HandsIO.poll`), then the physics (`World.step`: the joints' clutches and inertia, then fixed steps of `world.STEP_S`, at most `MAX_STEPS`, the poi's rule); then `grip.publish`: the `grip:*` lanes for the next frame's routes | the world's poses, never a param |
| 14 | `renderer.bands = app._bands(audio)` — the lanes of the analyzer a desk controls (the lowest id's), out / CEIL, handed to the renderer as a read-only input; then `draw_render` — the render graph evaluated, every render output (below) | the screens |
| 15 | `draw_panel` — the control window | bases, rows |

Rules that follow from the order:

- **Dependency order, no lag** (plan 28, decision 7). Everything a
  performer moves lands in this frame's pass in dependency order:
  `Router.modulate` runs the table as a graph (`modgraph.py`;
  `Router.build_modgraph`, cached as `Router.modgraph` and rebuilt only when
  the table's rows, macros or modifiers, each bank's ids or the registry's
  params change), each node after everything it reads. Its nodes are the
  fed lanes, each bank's voices (the LFOs, the envelopes), the modifiers, the macros and the params; its
  edges a performer row (into a param's `mod`), a row's gate, a `scale`
  or a macro's depth subscriber (into the cable's `depth`), a voice's knob
  params (an envelope's `fire` and `gate` among them), a modifier's inputs and params. An LFO is a source with
  inputs — its knobs land, then it steps; a modifier likewise; a `scale`
  param or a macro behind a depth subscriber lands before the cable that
  reads it. So an LFO owning
  another LFO's depth, a macro scaling a push, a `scale` that is itself
  modulated all land **this frame**
  (`tests/modulators/test_bank_stepping.py::test_an_lfo_owning_another_lfos_depth_changes_its_output_the_same_frame`,
  `tests/routing/test_macros.py::test_a_performer_on_a_macro_moves_only_its_depth_subscribers_the_same_frame`).
  **Nothing reads a stale value but through a delay node**: a loop that
  passes through no `delay` modifier is refused — its last cable in table
  order is kept off (a loop of modifiers alone: its last modifier's input
  on the loop), the row left in the table and the file, a note on
  the status line (`Router.modgraph_notes`;
  `tests/routing/test_modulation_graph.py::test_a_loop_with_no_delay_keeps_its_last_cable_off_with_a_note`).
  A delay that closes a loop runs first and emits its input's lane as it
  stood last frame, so the loop is exactly one frame late; a delay on no
  loop runs after its input and holds it for the next frame
  (`tests/routing/test_modulation_graph.py::test_a_loop_through_a_delay_runs_exactly_one_frame_late`).
  A macro's base subscribers are scene-setters (step 3), not part of the
  order. Only the params something later in the pass reads are landed in
  it; every other param lands in step 11, in registry order, as before. `Param.apply` is idempotent within a frame (`Registry.begin_frame`
  opens a mark, `Registry.apply` closes it): a param the pass landed is
  never applied twice. The readers outside the pass still read last
  frame's objects: `output.apply` (step 5) and the analyzers (step 7). The
  sinks run **after** `apply()` (step 12) and read this frame's effective
  values, so a param sent to the DAW is not a frame behind
  (`tests/devices/test_sinks.py::test_a_routed_param_goes_out_as_its_effective_value_after_apply_only_on_change`,
  `tests/routing/test_sinks.py::test_a_sink_reads_the_effective_norm_or_the_lane_after_apply`).
- **Devices poll with the scene-setters, feed with the sources, send
  after `apply()`** — the three slots of the registry, each over the open
  devices in the device set's order
  (`tests/devices/test_frame_slots_and_decks.py::test_devices_run_poll_learn_act_then_feed_then_send_in_list_order`).
  `ORDER` pins them by stub name: the pad's rows and its steering job, then
  MIDI's rows, then the bridge's ports in step 2; the hands and the
  bridge's `ext` in step 8; the bridge's sink rows in step 12.
- **Base before offset.** Every scene-setter runs before `router.modulate`
  (the panel's edits are the previous frame's tail), so a base write and
  the offsets on it combine in one `apply()`. The one writer after
  `apply()` is `ViewState.integrate`; `Param.apply` adopts that write as a
  delta on the base next frame
  (`tests/registry/test_base_and_landing.py::test_a_write_to_the_object_behind_a_modulated_param_folds_into_the_base`).
- **The undo watcher sits between the scene-setters and the feeds**, so it
  sees every base this frame's keys, devices' rows and macros wrote and no
  performer has run. It writes nothing; `edit.undo` / `edit.redo` are
  key-row triggers in step 1 (`tests/undo/test_what_is_watched.py::test_an_idle_app_makes_no_step`).
- **Guards.** Each device's every step (`DeviceRegistry._guard`: one
  device's exception is its own `error:` line and a line of the red banner, and
  the next device runs; a raising `poll` skips that device's rows for the
  frame), the macro step, the undo tick, steps 7–13 as one block, the
  render draw and the panel draw are each wrapped: hot-reloaded code that
  raises sets `reloader.runtime_error` (cleared by the next clean frame)
  and the loop goes on
  (`tests/host/test_frame_order.py::test_a_raising_step_is_recorded_and_the_rest_of_the_frame_and_both_windows_still_run`,
  `::test_a_raising_adapter_is_a_note_that_survives_the_frame_and_a_clean_frame_clears_it`,
  `tests/devices/test_one_device_fails_alone.py::test_a_raise_in_one_devices_poll_or_feed_is_its_error_line_and_the_rest_run`).
  The key block is not wrapped, so the module-level `undo.push` /
  `undo.undo` / `undo.redo` catch their own exceptions (`undo._guarded`).
  A raising render draw is also `watchdog.RenderWatch`'s: logged to
  `<home>/stall.log` and named on the control window's banner until
  dismissed.
- **A hand outside the interaction box is absent before any lane is
  fed.** `HandsIO.poll` decides presence first — confidence floor, then
  the palm inside the calibration's box (`devices.leap.calibration`, `hands.core.inside`, with a
  Schmitt edge, `HandsIO._in_box`). An absent hand's axes read `NaN`, so
  its rows let go and the base returns that frame; nothing downstream
  knows there is a box
  (`tests/devices/test_hands_box.py::test_a_hand_outside_the_box_reads_absent_everywhere`).
- **Shared meta params are declared before the meta controller lands.** `app.main` calls
  `app._desk_table` (`routing.register_desk`, then
  `slew = routing.SLEW_DEFAULT_S`) and `overlay.register_switches` before
  `library.attach(reg)`, which takes the registry as it stands as "fresh"
  and then lands the meta controller's values from this Mac's store.

### GL calls that wait

On the show Mac (Apple silicon), OpenGL runs over Metal, and some GL calls
return only once the GPU has finished every command queued before them. The
frame thread then waits for however deep the GPU's queue is: 0.13 ms or 11 ms
for the same upload, 0 or 130 ms for the same read. Linux's Mesa does not wait
this way, so a test there never shows the cost. Plan 113 has the model and its
sources.

**The GPU layer (`hyperspace/gpu/`) is the only code that makes such a
call.** Everything else uses its forms, which never wait:

| Kind (`glguard.KINDS`) | moderngl's waiting form | The layer's form |
|---|---|---|
| `readback` | `fbo.read()`; `read_into` an array; a texture's `read`, `read_into` an array | `gpu.LateRead`: `pack_framebuffer` / `pack_texture` now, `take()` on this frame or a later one: the bytes once its fence says the GPU has passed the pack, else None |
| `upload` | a texture's `write` from bytes or an array | `gpu.upload(ctx, tex, data, buf)`: orphan the staging buffer, write it, `tex.write(buf)` |
| `buffer_read` | `buf.read()`, `read_into`, `read_chunks` of a buffer the GPU may still be writing | `LateRead.take` |
| `finish` | `ctx.finish()` | none: `gpu.Fence.done()` asks without waiting |
| `query` | a query's `elapsed`, `samples`, `primitives` before the GPU has finished it | read after a `gpu.Fence` placed behind it is done |

A fence (`gpu.fence`) is ``glFenceSync`` / ``glClientWaitSync`` with a 0
timeout, found by ctypes in the platform's GL library (`LIBS`); with none, a
fence counts `FALLBACK_FRAMES` (8) frames of `gpu.frame()`, the lag measured to
clear the wait. Waiting at once is offered by name alone, for tools, tests and
launch steps: `gpu.read_waiting(obj)`, `LateRead.read_waiting()`.

**The frame's budget is the layer's too.** `app.main` makes one `gpu.Gpu`
(`Host.gpu`, `Surface.gpu`); each frame `begin_frame()`, `app.frame` marks its
stages (`input`, `setters`, `pass`, `render`, `panel`), `run_deferred()` runs
the deferred GPU work (`gpu.Deferred`: thumbnails, previews, readbacks, the
timer's reads, by priority) in what is left of the frame before the swap,
and `end_frame()` closes the frame's row and counts the frame. A frame over
`gpu.HITCH_MS` or with a stage over its budget (`gpu.BUDGETS`) goes into the
hitch log; `hyperspace probe stages` reads the stages against their budgets,
the hitches, the deferred work and the **pressure** (the frame's work over
its budget, smoothed), which a panel in another process reads as the fast
feed `engine@pressure` and slows itself by (`gpu.slowdown`,
`media.remote.Pacing`). The show's own stages are measured, never cut. This is
the engine's loop alone: a panel process's loop is measured in that process
(`frametimes.PanelFrames`) and read with `hyperspace probe panels`; each of
its hitches keeps, for the part that took it, the loop thread's CPU and the
context switches forced on it (the process's on macOS), the thread's CPU
over the frame and the load average, so a long `swap` can be
told apart as work, a machine too loaded to run the loop, or a wait on the
GPU or the window server.

**The wall.** `tools/gpu_wall.py check` (held by
`tests/contracts/test_gpu_wall.py`) reads every module outside the layer for
a waiting call; each one found is in `tools/gpu_wall.json` with the DEBT entry
it stands on, or in the tool's `NOT_GL` with what it is, and the list only
shrinks. At run time `glguard.install(thread)` records every waiting call one
thread makes, by site (``module:qualname``), the layer's own fenced reads
excepted (`glguard.layer()`) and a waiting form of the layer's said at its
caller; `tests/render/test_frame_thread_calls.py` draws every golden fixture
under it against `tools/glguard_allow.json`, which only shrinks too.

**On the Mac**, `tools/hitchtrace.py` runs the engine with a stack dump armed
at each `glfw.poll_events` (faulthandler's C thread, no GIL), so a frame
over its threshold leaves every thread's stack; it pairs the dumps with the
long frames, groups them by their innermost frames of the package, and with
`--guard` times every waiting GL call on the frame thread. `--load` puts its
patch on air, and the run exits 1 when it did not land there; the summary says
the load's outcome and each media channel's status.

**Driving the app.** `tools/app_driver.py` runs a script against an engine
(`--engine --no-panel`, started by `tools/driven_engine.py`, with a runtime
folder of its own) and a panel process (`panelmain.main` in the driver's own
process, stepped from `PanelHost.keys` by `tools/panel_harness.py`). The
script's panel part edits through the panel's client, as a person's clicks
do; what only the engine can do (a stand-in device, a per-frame pilot, a
check of engine state) is a function of the same script that the driver calls
in the engine's process, which runs it after its frame. Each process captures
its own windows. `tools/control_shots.py` is such a script, and
`tools/panel_harness.py` alone joins an engine that already runs.

**The benchmark** is `tools/bench.py`: a real engine and a real panel process
taken through a fixed set of generated patches, each loading one part of
either or both, in about a minute. `--ref main` runs this tree and a git ref
one after the other and marks what changed past the noise; run it on the show
Mac for any change made for, or at risk to, performance. It compares each
loop's work a frame, not its frame time, which the pacing holds at 16.7 ms.

**The on-hardware benchmark** is `tools/bench_hw.py`, for what only a Mac has:
the dream and an MLX load on Metal, Apple Vision on the Neural Engine, a
camera, Syphon and the video encoder, each (but MLX, which the app does not
use) worked by the app's own code beside the same two processes. A change to
any of those is checked with it. It gives each part's job time and what the part costs
the engine and the panel, takes the same `--ref`, needs nothing set up, and
skips with why what this Mac lacks.

### Drawing: the render graph, a picture per output

`app._draw_render` makes output 1 current, builds one `outputs.OutputDraw` per
opened output (output 1's with `target=ctx.screen`, a later output's with
its `Presenter`) and calls `Renderer.draw_outputs(s, w, h, dpr, views)`.
`Renderer.draw` is the same call with one default `OutputDraw` on the bound
framebuffer. `Renderer._draw_frame` settles the frame's size under the
render cap and ticks the effect folder, then **evaluates the render
graph** (`graph.py`): the graph for these views — built by
`graph.build_graph` from the renderer's `Wiring` (the loadable patch's wired
frame; plan 93: its point clouds among its nodes, each naming its device),
and reused until the window count or the wiring change
(`Renderer._graph_for`; a window's mutes
never rebuild it) — runs its nodes once each, in
dependency order settled when it was built (`Graph.order`,
`Graph.evaluate`), each node timed on the GPU (`render.PassTimer`). For
one default output:

```text
GEOMETRY   [cloud.<n>] shape  hands.<n>    draw calls in the scene's camera (`camera.<n>`); a hands
                      node or a cloud is in the scene only if a wire puts it in `scene.geometry`
           instances.<n>      the copies of the shape or the cloud wired into it, drawn by it
                      in its place in the scene (one draw a copy's row, about its pose)
SCENE      scene      the solid geometries first (a cloud, in-scene hands: depth written),
                      then the see-through shape, painter-sorted, depth-tested against them;
                      the face picture first, only while a picture other than the plain
                      pattern is wired into `shape.faces` (plan 33)
LAYER      scene(cover)      the faces' mask, `scene.cover`, only where a wire takes it (a cut's mask)
           scene(relief)     the faces' relief, `scene.relief`, only where a wire takes it: the
                      faces again from the face buffer, solid and depth-tested, each pixel its
                      height toward the eye in its copy's own range (`render.ReliefTarget`),
                      a picture (a Drape's aux); mesh shapes only
           hands.<n>.guide   Ghost.draw_guide: the guide alone, drawn by itself by its own
                      params (`hands.<n>.guide.show`, `.tethers`), through the camera wired
                      into its `camera` (none: the reference eye) — only if a wire reads it
COMPOSITE  composite.<n>   `over` laid on `under`, `under` over the ground at the composite's
                      own `under_alpha` (a channel straight in: its own fit at that alpha);
                      `over` laid at its opacity times the composite's own `over_alpha`;
                      a scene wired into `over` clears see-through — the hands over a
                      finished picture are two of these: a scene drawing only the hands,
                      then their guide
EFFECT     acid.1.slot.1 … acid.1.slot.2 …   one pass per wired slot of an effect
                      instance (each its own picture, the node's one set of knobs, every
                      slot an `Effect` named by it); on, its pass over its input into a
                      pool texture or its consumer; off, its input read through
MASK       matte, segment   (plan 39) a one-channel mask at its maker's size: matte from a picture
                      (luma, alpha, chroma); segment from its worker's model, a frame or two
                      late, or a motion model on the frame thread; cut and segment.fg/.bg are
                      pictures cut by a mask; a mask a picture port reads is promoted (white
                      where it passes, black elsewhere) by an untimed `<mask>(picture)` node
SHOWN      shown(src) one per distinct picture an output shows → the window itself when it is
                      the picture's only consumer at the frame size, else a frame texture
OUTPUT     output.N   its own `image` wire, else `output.all`'s, else the ground, through
                      the window's picture mute; nothing is laid over it; the flips;
                      dim: Renderer.dim × the view's own (Renderer.dim_pass)
EXIT  views[0].target bound again with its rect and blending, a raise included
THEN in app._draw_render: glFlush; each window Presenter.present then swap, output 1's
  from the frame target (`Root.frame`, views[0].target), the pacing window's last;
  each window's handoff carries its display's surface (`app._surfaced`), and a surface
  that changes something is the present's last step (`Handoff` step 5): what steps 1–4
  made, into a texture of the window's size, drawn through the slices and masks — the
  slices that are on and not refused (`surfaces.drawn`), in list order, each over the
  last, its `dst` edge feathered inside it; then the display's masks over them all.
  A slice is drawn one of two ways. With no `grid`, per fragment through the exact
  inverse of its pin's homography: all the slices in one pass (`SURFACE_FS`), as long
  as none is warped. With a `grid` (a warp), as a mesh: `surfaces.tessellate` cuts it
  into `MESH_PER` × `MESH_PER` quads per grid cell on the CPU, each vertex where
  `surfaces.evaluate` puts it, its (u, v) on the slice, and the pin's homogeneous weight
  as its w, so a grid that bends nothing maps exactly as the pin does; the presenter
  keeps each warped slice's vertex and index buffers and vertex array (its own context's)
  until the slice or the window's size changes (`Presenter._mesh`). A surface with a
  warped slice is drawn slice by slice (`Presenter._slice_by_slice`): the ground, each
  slice mixed over it by its cover (dual-source blending, `MESH_FS` for a warped one,
  `SLICE_FS` for a flat one), then the masks mixing the ground back in (`GROUND_FS`),
  which is `SURFACE_FS`'s arithmetic. A warped slice's feather is a ramp in (u, v) near
  its border, measured in window px by the rate (u, v) changes there
```

**On air and off air** (plan 44 D5, the owner, 2026-11-04). `deck.MetaController` owns two
fixed `Deck`s, each a whole look with its own renderer on one context. `output.xfade`, the
desk's crossfader, decides: 0 deck 1 alone, 1 deck 2 alone, on air the one it is closer to
(`follow_fader`). `app.frame` ticks it first of all, so every handle reads the frame's deck
from the frame's first line. Above 0 the other deck draws too and `Renderer._compose` mixes it
before the dim (`deck.Fade`). The panel looks at either (`point_panel`): on the deck off air
its backdrop is that deck's picture (`Fade.preview`: what that deck wires into `canvas.image`,
else its output 1; during a fade always its output 1), output 1 rides a second `Preview` (the
ON AIR inset), and GRAPH frames its canvas red. Two verbs and no others: the crossfade, by
hand or timed, and `copy_on_air`. HOLD, TAKE and DROP are gone (plan 38's program and preview,
`hold.py`), since with two decks there is nothing to hold. No patch reaches the other deck.
One accepted exception (the
owner, 2026-11-06, row 790): with an analyzer on the mix, the on-air deck's video sound reaches
the off-air deck's audio routes, because the analyzer hears what the room hears
(`tests/audio/test_listen_to_the_mix.py`; the toggle says so). Row 702 has the other known limits: the
shared dream worker, and a Drive sync landing on the panel's deck.

A Scene node (and a guide, and the cover) *makes* a texture; the history, composite and
effect nodes *paint* into the framebuffer their consumer hands them, so
nothing is quantised between the look-back and the first effect. The
`Wiring` (a loadable patch's `graph` section) can put the hands inside the
scene or in a scene of their own laid over a picture, and wire the capture
to a picture with the hands laid on; a second hands node or effect instance
is a node of its own. Evaluating the frame as a graph moved no pixel of
the 427 golden frames recorded before it, and making each effect its
own node (plan 30) moved none of the 556 recorded before that, nor did
the modulation graph and the wire list (plan 28) move any of the 580
recorded before them (`tests/render/test_golden_frames.py`).

**Effects as nodes; placement** (plan 30, plan 33). Plan 30 made effects
nodes; plan 33 removed the stack they sat in. Every effect instance is an
`Effect` node (one `image` in, an image out, its params `<name>.*`,
its pass `FxChain.run_one`), and it exists only where the loadable patch's graph
wires it: there is no order and no target. (Plan 33's **run** — the
effects wired from `frame` to `fx.image`, ending in an `Fx` node — is
gone since plan 35's wired frame: an effect is a node wherever its wires
put it, between the scene and an output.) Every instance in a run is a node, on or off,
so a toggle changes no node; an instance or a file changed rebuilds the
graph (`Renderer._graph_for`'s key holds the effect files present, not an
order). Plan 30's
**placement** (`after` / `into` a node by name) is read only by the
one-way migration since plan 36 (`graphmigrate.placed_wires` writes each
as the wires it stood for); in a `/7` frame an entry's `after` / `into`
is dropped with a note (`PLACEMENT_IS_A_WIRE`), the effect where its
wires put it. The textures the effects paint
into are one pool (`FxChain.pool`, sized by `Graph.pool`), and a held
picture is never handed to the consumer that paints into it. The faces
have no chain of their own: their effects are nodes on a branch into
`shape.faces`. The ports are typed
`image`, `mask`, `geometry`, `value` and (plan 67) `field`; `graph.VALUE` is declared for
the palette's lights-out and camera-in ports and no node uses it. A
**mask** (plan 39) is the owner's meaning: a pattern, a pixel passes (1)
or it does not (0), a value between only at an edge a feather or softness
asked for; one channel, 8-bit, at its maker's size. It never rides in a
picture's alpha. Its makers are `matte`, `segment.<n>.mask`, `handmask`, `bodymask` and `scene.cover`;
its takers include `cut.<n>.mask`. **The promotion is one-way:** a
mask may be wired into any picture port and reads there as white
(premultiplied, opaque) where it passes and black elsewhere, fitted by
cover at the consumer's size (`graph.MaskPicture`); a picture is never
read as a mask — wired into a mask port it is refused in words ("… put a
matte between"), and the converter is always a `matte`. A **field** (plan 67 F1, the owner's
"Field is its own wire") is a value or a pair at every pixel: float32 RGBA at
the frame's size, signed, never premultiplied, its .a 0 for a scalar and 1 for
a vector. Effect files make and take one by saying so (`// @makes field`,
`// @takes <port> field`: `fx.ports`, `fx.ports_of`, `graph.effect_ports`); a
field maker is a `graph.FieldEffect`, made once a frame into a float32 target
(`fx.FIELD_TAIL`: raw, no blend, mix or clamp) that every consumer reads; an
effect that reads one has a third port, `field` (unit 3, `field_port(uv)`). Like
a mask, a field wired into a picture port is promoted — grey about the middle,
`graph.FieldPicture`, `FxChain.show_field` — and a picture into a field port is
refused in words naming the converter, To field (`PICTURE_INTO_FIELD`).
**Any knob takes a field** (plan 67 P3, §3.9): a field wired into a knob's port —
named by its key, `wave.amount`; `fx.field_knobs`, so `graph.takes_of` and
`patches.wire_type` type it as every other port — makes that knob `value + depth ×
field` at every pixel, about its value (routes and the panel still set the value).
The accessor is generated: with knobs wired the pass runs a program of its own
(`FxChain._program` keyed by the wired set), whose `fx.knob_declarations` turn each
`u_<key>` into `knob_at(…)` (clamped to the knob's range, wrapped for `wrap`); with
none, the program is the file's string for string. The field arrives in
`run_one(…, knobs=)` from `Effect._knobs` (the builder's `_fields` puts it on the
node, with the wire's `depth`, `graph.WIRE_DEPTH`). A choice, a count, a `@clock`'s
rate and a hooked file's knobs refuse one in words (`fx.knob_refusal`,
`graph.knob_refusal`); up to `fx.KNOB_UNITS` (12) knobs of one effect at once. On
GRAPH the port is drawn once wired, a field cable dropped on the knob's own row
wires it (`graphview.knob_pin`), and its menu's **depth ▸** sets the depth
(`graphview.depth_choices`, `set_wire_depth`). Every slot reads its effect
node's knob fields, as it reads its knobs. **A retired effect** (Hue cycle, plan 67) is
rewritten by the migration's last step, keyed on its file
(`graphmigrate.hue_turns`; a fragment's, `migration.fragments.forward`), and
the steps before it still place it where an old stack ran it
(`graphmigrate.RETIRED_SPECS`).

**The past is the delay's stack** (plan 90 H1, plan 67 §7.1: history is a stack of
T). A delay's **Depth** (`delay.<n>.depth`) is how many of the pictures it takes — at
its own rate, plan 34 D's `every` / `frames` / `hz` — it keeps for a reader; its own
picture stays the last it took, byte for byte. The stack (`stack.DelayStack`) sits
beside the pair and never replaces it: at the turn (`Renderer._turn_delays`) a pair
that took a picture hands it to its stack, one GPU copy (`stack.copy_layer`,
`glCopyTexSubImage3D` through PyOpenGL) into a layer of a half-float **texture array**
— one sampler for every entry (the Mac's GL has sixteen units), not a 3D texture
(2048 px deep at most, and its filtering would blend the ring's seam). A stack is
made only on a reader's ask (`Renderer.delay_stack`) and released when none has asked
for `SIZED_KEEP_FRAMES`; it only grows (a Depth driven down reads fewer); each deck's
stacks hold at most `stack.BUDGET` (1 GiB, `stack.held` by context and renderer), and
past it a delay keeps the frames that fit and says so — never none. Each entry
keeps its age in seconds on the stack's own clock. A **stack port** (`graph.STACK`,
`fx.STACK`) takes a delay and nothing else (`STACK_IS_A_DELAYS`); an effect file
reads one by saying so (`// @takes stack stack`), and only such a file declares the
stack and its helpers (`fx.STACK_HEAD`: `stack_frame`, `stack_at`), bound on unit 2
(the hook's: a stack reader has no hook). The readers are files: **Read** (an echo:
the frame At steps back; a field on At is a time displace) and **Trail** (the kept
frames laid oldest first, weighted `level · ½^(age / fade)`, over by alpha or added).
**The look-back is retired onto them** (H2, row 1175): a saved `lookback` opens as
Curve → Fade (keyed, peak/linear) → Resize (512) → Delay ═► Trail → Cut (a Matte of
its occluder) → Cut (its cover), its echo pins as Reads (`graphmigrate.lookbacks`,
the migration's last step), folded in one group `look-back` (row 1180; the tracers
starter lands its parts so too; named **trail** since H3).

**Flow and Mosh: datamosh on pictures, no codec.** **Flow** (`shaders/fx/flow.glsl`,
`// @makes field`, `// @hook flow`: `flowhook.py`) is the motion in the picture on its
input as a field: a vector of frame heights per 1/60 s, x with the aspect (as `pushed`
and Displace read one), or with Out speed its length as a scalar. Its Python half
keeps on the chain (`FxChain.flow`, `flowhook.Gl`) brightness pyramids of this frame
and the last at a working size (`Size` px across, the input's aspect, `Levels`
halvings, never under 8 px a side) and, once a chain frame, estimates coarse-to-fine
Lucas–Kanade on the GPU (gradient pass, then `Steps` Gauss–Newton refinements over a
`Window`; a pixel whose structure tensor's smaller eigenvalue is under `Detail` keeps
the coarser level's answer), then per instance spreads the finest answer weighted by
that eigenvalue (`Spread`) and holds it against the last (`Hold`, the share kept per
1/60 s: 0 follows, 1 frozen). **One estimate shared:** a pyramid belongs to a picture
and a working size (`flowhook.Pyramid`, `key_of`), so every Flow on one picture with
the same Size and Levels reads one, made by the first to run in the frame, and every
one of them with the same Window, Steps and Detail reads one match; Spread, Hold, Out
and Gain stay each instance's. The picture is named by the node that fed the pass:
`graph.FieldEffect.image` hands `run_one` its input node's `frame.key` as `source`,
which the hook reads as `FxChain.fed_by`. The texture is no name for it, since the
chain's pool hands one texture to several pictures in a frame; a pass with no
`source` (a preview, the card) has a pyramid of its own. Offsets stay in 0 … 1 units
while matching; the held answer is the offset per 1/60 s (this frame's over its
interval, `FxChain.dt`) and the file's pass turns it into motion. A pyramid not
advanced on the chain's last frame has no last frame (its first answer is no
motion); a second pass in one frame draws the answer it has and estimates nothing.
**Frame time:** every effect pass is told `u_dt`, the seconds since the chain's last
frame (`FxChain.dt`: from the first pass of the last chain frame that ran one to the
first of this one, `fx.frame_interval`, 1/60 on the first, a quarter second at most),
and `u_frame`, the chain's frame count (`FxChain._frame`). **Mosh**
(`shaders/fx/mosh.glsl`, no hook) reads its canvas from a delay's **stack** (its own
output through a delay: `@takes stack stack`), its source on its input and the motion
on its field port: each pixel reads the canvas at `uv − Motion × turned(motion) ×
u_dt·60` (Catmull-Rom, or whole pixels per `Block` square) and takes the source where
the Gate (everywhere / moving / still about `Threshold`, a speed per 1/60 s) and
Refresh say, Refresh being the share per 1/60 s (`1 − (1 − refresh)^(u_dt·60)` this
frame), so a patch looks alike at 30, 60 and 120 frames a second and a saved value
means what it did at 60 — by random cells replaced outright (`Heal` cells: a codec's
refresh blocks, both pictures stay sharp, drawn afresh each `u_frame`) or by a blend
(`Heal` fade). An empty stack (the first frame, no delay wired) is the source as it
is: a delay's first-frame picture is its ground, opaque on an opaque window, and
could not be told from black. Refresh, like every float knob, takes a field, so a
mask or a brightness chooses where the source comes back. **Swirl**
(`shaders/fx/swirl.glsl`, a field op: `@takes image field`, `@makes field`) bends a
motion between Flow and Mosh: Curl turns every vector, Swirl adds a push round a
Centre (`@pair`) fading past a Radius, Noise adds a `perlin2` push at a Scale that
its Drift `@clock` slides; all off, the field passes through untouched.
**Accumulate** (`shaders/fx/accumulate.glsl`, a field op with a Python half,
`// @hook accumulate`: `accumhook.py`) is a field that remembers: once a chain frame
per instance it steps what it holds, a float32 pair of targets at the input's size on
the chain (`FxChain.accum`, `accumhook.Gl`), by `v·Keep^s + in·gain(s)` with `s` the
frame's interval in sixtieths and `gain` the exact integral of a push held through
the frame against Keep's decay, so a steady push builds up alike at 30, 60 and 120
frames a second and, Keep under 1, settles at push / −ln Keep; Limit caps its length,
Carry reads it back along its own vector (semi-Lagrangian: what rides on a flow is
carried, a lone patch into still field is not), Mode freezes or empties it. A vector
in is held as a pair, a scalar as its value; a new input size starts it empty, and a
second pass in one chain frame draws what it holds and steps nothing. It is how a push
becomes a speed: the forces set's `force-gravity` is Line → Scale → Accumulate added
to the field that comes in (`spawnable/forces/`). Flow's Size,
Levels, Window, Steps and Spread are cost knobs (`surface.clients.COST_KNOBS`). The
patches that show them are a spawnable set (`spawnable/mosh/`, `tools/copy_patches.py
mosh`; `docs/MOSH.md` lists what is built and what is not)
(`tests/render/test_flow_and_mosh.py`, `tests/library/test_spawnable_sets.py`). `read_graph` refuses a
`lookback` entry as a kind it does not know, and a wire naming one as no node; only the
migration reads an old one (`tools/migration/oldsection.py`).

**The dream is an effect file** (plan 90 H3, rows 1181–1185): `shaders/fx/dream.glsl`
with a Python half, `dreamhook.py` (`// @hook dream`, as the Mandelbrot's). Its pass
pulls the worker's newest result into the instance's texture, and — once a frame, and
only when the worker takes a job (`ready`) — copies its input 1:1 into an RGBA8 target
at the input's own size and reads it back, handing the worker the knobs with the
picture (`params_of`: the worker reads no registry); the file returns the result on
unit 2, its input until one lands; the effect's own `mix` (1) and `blend` (mix) lay it
back. The worker (`dream.py`, torch, behind `dream.enabled`) hangs on
`FxChain.dream_source` (`app._open_dream`; `deck.Fade.lend` moves it between decks)
and dreams RGBA: Hold (`fx.dream.k`) blends what it holds with each picture (1: none),
the gradient gated by the held alpha — alpha is coverage, a keyed input dreams where it
is lit. One live dream: the first instance that runs holds the worker, another passes
through, said (`FxChain.said`, read into its node's words). A saved dream opens as its
chain folded in a group **dream** — Resize (keyed) → Dream → Hue turn / Palette / Curve
→ Fade → Composite over (`graphmigrate.dreams`, after `lookbacks`; `split_retired` and
the fragment ladder too); the starters land the same. The LOOKBACK page is retired:
the dream's knobs are its FX strip.

**The Style is an effect file** too: `shaders/fx/style.glsl`, its Python half
`stylehook.py`. It redraws the picture on `image` in the look of the one on `aux`, which
is why a hook's `run` is handed the aux. No GL call in it waits: the pictures are read
through `gpu.LateRead` and the answer goes up through `gpu.upload`. A picture is kept at
its own size until its answer lands (`Gl.bases`), and the two are drawn together, so what
shows is late and never misregistered. The network's knobs (Mark size, Medium, Fine,
Steady, Freeze, Quality) go with each picture; Colour, Light and Reach are the shader's,
from the answer's alpha, which holds how much detail is at each place, so they act at once
at any rate. The worker (`stylework.StyleWorker`, `FxChain.style_source`) is a **process**,
spawned by the first picture and ended after a minute with none; `deck.Fade` lends it
between the decks apart from the dream. One live style, as one live dream. What it says of
itself is on its node and over its strip (`surface.effects`, `ui_sections`).

**The Transfer is the other network effect**: `shaders/fx/transfer.glsl`, its Python half
`transferhook.py`. Stable Diffusion redraws the footage on `image`, which keeps its
composition, while the picture on `aux` pushes its light and dark. It is a node apart from
the Style; what the two share, how a pair of pictures goes to a worker and the answer
comes back beside the picture it was drawn from, is `pairhook.Pair`, and each has one
live instance. Its worker (`transferwork.TransferWorker`, `FxChain.transfer_source`) is a
`StyleWorker` that runs another loop.

What a picture of footage costs before any control is known is **prepared**: once per
frame, at `transferclip.PER_S` frames a second of the clip. So the worker must know which
frame it is shown. The graph says it (`graph.Effect._clip`, `Channels.clip` →
`FxChain.clip`): the file, the playhead and the fit, only while a media channel is wired
straight into `image`. The worker then reads the file itself, and the frame it prepares is
the file's, never the picture handed over. Any other footage has no such name, and is
prepared each time its picture changes. Prepared frames live in `<library
home>/media-cache/transfer/`, a folder a clip and its settings, made between the live pictures
while the node's Prepare is on; the clips least lately used go first
(`transferclip.make_room`). A cache, never the patch's: deleting it costs only the time.

Its prompt is a **text param the hook declares** (`transferhook.declare`): a `@param` line is
a number, so `fx.declare` hands each hook the instance's values and the registry, and
`FxState._adopt` keeps what a file's own params do not name. It describes the footage.

**Running with no input** (R15, row 1114). An effect's slot nothing is wired
into is never built — unless it is a generator, which `graph.runs_unfed` alone
decides: a file with no input port (`@takes image none`: Point, Rings … the
field generators) or one whose Python half says `GENERATOR` (plan 80: the
Mandelbrot). The builder (`_Build._effect`), the drawn node
(`Effect.generates`), `graph.unfed` and so GRAPH's faint nodes and the FX
pane's groups all read that rule, never their own: an unfed effect wired
onward (`graph.hungry`) is "fed by nothing — wire its input" on both, a
picture effect as a field op, wherever its path leads. Colour (`colour.glsl`,
row 1115) is a picture generator by the first clause: one flat colour on the
HSV cylinder, no input port.

**Wires; outputs as nodes** (plan 28 N4). A loadable patch's graph may also carry
a wire list, `{"from": "<node>", "to": "<node>.<port>"}`: into an
effect's `image`, the history's, a composite's `under` / `over`, or an
output's `image`. D1's `after` / `into` are wires
written short. A wire into `output.<n>.image` gives that output an end
of its own (`graph.Wired`, `wire(output.<n>)`) showing that picture.
(Plan 36: an output no wire names shows nothing, or its bus cable's
picture, never a default; see "The WYSIWYG graph" below.) A load never
writes a switch. The
wires ride in `Wiring`, so the graph is rebuilt when they change. A
refused wire (another type, a missing node or port, two into one port, a
loop) is dropped with a note — the port takes nothing (plan 36: no
default fills it)
(`tests/graph/test_windows_and_the_bus.py::test_a_window_port_is_its_own_wire_else_the_bus_cable_else_nothing`,
`tests/graph/test_refused_wires.py::test_a_refused_wire_takes_nothing_and_the_save_writes_what_runs`,
`tests/graph/test_loops.py::test_a_wire_closing_a_loop_is_refused_and_the_rest_stand`). The GRAPH page edits both this
graph and the modulation (§5).

**The free graph** (plan 33). An effect exists where the loadable patch wires it
and nowhere else. Four new wire ends turn the old params and the stack
into wires: `frame` (a pipeline's picture before its effects), `fx.image`
(the pipeline end's input), `pattern` (the face pattern and its media
layer as a picture; `media` in) and `backdrop` (`image` in), plus
`shape.faces` … `shape.faces4`, the faces' inputs. A loadable patch's **run** is
`frame → acid.image`, `acid → wobble.image`, `wobble → fx.image`
(`graph.run_of`, held in `Wiring.run`); every pipeline draws the same run
on its own picture, and an empty run is the bare `frame → fx.image`. Any
other path of effects and composites is a **branch**: from a channel, the
pattern, the scene or another effect, to a **sink** (`graph.SINKS`: an
output, the faces, the pattern's media layer, the backdrop, the history,
the pipeline end). A node no path leads from to a sink is **unreached**
(`graph.reaches`): kept in the loadable patch, drawn faint, never built. Branches
are made once a frame at the size their consumer asks (`Frame.at(size)`,
`Node.size_for(port, frame)`; the faces ask 1024², a pattern's `media` its
head's size, everything else the frame's) and shared. A shape's `faces`
unwired draw plain; wired straight from a pattern node they draw it per
face with no extra pass; through effects from a pattern, or from anything
else, the picture is painted into that shape's own 1024² target
(`Renderer.face_pics`, by node id) and is `u_pic`. A source that reads
nothing makes the faces show their pattern (none reached: the un-driven
pattern) for that frame. `faces2` … `faces4` are the same again, each in
a target of its own (`graph.face_pic_key`: `<shape>.faces2`) on
`u_pic2` … `u_pic4`, painted only when the shape's face table names them:
`shape.<n>.face_inputs` (all, alternate, cycle) over the inputs wired
makes it each frame (`nodespec.face_table`), and the face shader
picks each fragment's input by its face id (`face_input()`: the table's
entry at the id modulo its length), and
a face whose input has no picture draws the pattern. A camera's picture
reaches faces through a delay, `scene.<n> → delay.<m> → shape.faces<i>`. A channel wired straight into a pattern's `media`
is read raw. A **switch** (`graph.SwitchNode`, eight `IMAGE` inputs,
`switch.<n>.select` declared by `params.declare_nodes`) passes its
picked input through as a cut; `Graph.pulled(frame)` follows only the
picks, so an unselected branch is not made and an unread channel is not
uploaded. **Old loadable patches** are lifted to this graph by the tool
(`graphmigrate.migrate`: the effects that are on, with a mix above 0 or
something driving one of their params, become the frame's run and the faces'
run, each in `(order, name)` order; `view.media`, `backdrop.channel` and
a route onto either become channel wires or a switch). The render side imports none
of this; `graph.py` still imports the render stack only
(`tests/graph/test_save_and_load.py`, `tests/graph/test_scenes_and_composites.py`,
`tests/graph/test_switch.py`). Pictures
unmoved: the 661 goldens before it.

**The wired frame** (plan 35). The three paragraphs above (placement,
wires, the free graph) describe the vocabulary as plan 33 left it; where
they say `frame`, `fx.image`, `history`, `ghost`, `readout`, `media.a` or a
pipeline, read the wired frame's names and wires below (`hands`,
`hands.guide`, `channel.a`; the run is wires into
`output.all.image`). Since plan 35 there is no default graph:
every section the app reads is a **wired frame** (`"frame": "wired"`), and
`graph.build_graph(views, wiring, effects)` builds only what its
wires reach (`graph.reaches`: a path to an output's port or to
`output.all`'s). The frame's own nodes are ordinary: `shape`,
`scene[.n]` (its `geometry` port takes the shape, the hands and the point
clouds, in wire order; its `camera` port takes one camera node — plan 92
phase 2: a scene is a picture of the one world, `scene.<n>` declared by
`{"kind": "scene", "instance": n}`, seen through the camera wired into its
`camera` (`camera.<n>` → `scene.<n>.camera`; none wired: the default camera,
`view.DEFAULT_CAMERA`, `graph.Frame.camera_of`), its pins `scene.<n>.cover` /
`.depth`, its target its own (`render.ScenePass`, whose `camera` is the
scene's this frame; every scene's pass is its own, by its name, and the
renderer's own pass, current outside any scene's run, is none of them); a
shape is posed once a frame for each camera that sees it,
`Renderer.pose_shape` (its 4D turn and projection, and that camera's painter
sort, depth cue and fractal cull: `shapeframe.seen_from`, `fractal.walk`),
and drawn through that camera, `draw_posed`. **Every consumer of a camera
takes the camera of the scene it serves**, by the camera's pose and
projection (`geometry.camera_axes`, `origin_depth`, `camera_px_per_unit`),
never an orbit's distance: inside a scene's pass, that scene's
(`ScenePass.camera`, `Renderer.camera_now`); outside any pass, a geometry
node is drawn through the camera of the first scene by number that draws it
(`graph.seen_by`, its `seen_through` set at the build by
`graph.set_seen_through`: the hands' settle, a body mask's polygon) and the
rest — the mouse's px per unit, the poi's box and guide, the hand rig's box
(`World.box`), the fractal's dive and re-root — through the camera of the
scene output 1's picture shows (`graph.shown_scene`, `graph.shown_camera`,
`Renderer.shown_camera`), else the default camera;
`camera.<n>`, declared by `{"kind": "camera"}` (an id-rule node, any
number, none special): a world object whose `view.CameraState` holds its pose
(a `world.Pose`) and its field of view, its orbit (`view.Orbit`: target,
distance, yaw, pitch) the strategy that writes the pose
(`CameraState.aim`), its params `camera.<n>.fov`, `.distance`, `.yaw`,
`.pitch`, `.target.x/.y/.z` (group `camera`); or, while `camera.<n>.fly` is
on, an aircraft writes the pose instead (`CameraState.flight`, a
`flight.Flight` seeded where the camera stands, `fly_mode`), stepped once a
frame in `ViewState.integrate` (`CameraState.fly_step`) under the
`camera.<n>.fly.roll` / `.pitch` / `.yaw` / `.throttle` / `.brake` /
`.level` / `.recall` params (`CameraState.controls`, a `flight.Controls`),
inside its sandbox (`CameraState.sandbox`, a `flight.Sphere` in world units)
that eases toward the goal the host sets before the integrator each frame
from what the scenes wired to that camera draw (`app._fit_sandboxes`,
`sandbox.fit`, `CameraState.aim_sandbox`); it is state, no render node
(`graphview.CameraNode` stands in on the canvas), its wire of type
`graph.CAMERA`; plan 93: `cloud.<n>`, declared by `{"kind": "cloud",
"device": <role>}`, posed as the shape by its `cloud.<n>.*` params,
`view.CloudState`; `instances.<n>`, declared by `{"kind": "instances"}` (an
id-rule node, any number): geometry in — the shape or a cloud wired into its
`geometry`, nothing else (`graph.INSTANCES_TAKES`) — and geometry out into a
scene's `geometry` in that geometry's place, its `view.InstancesState`
(`instances.<n>.count`, `layout`, `fit`, `spacing`, `perspective`, `motion`,
`amplitude`, `rate`, and `phase`, the rate integrated by the host) the copies
`graph.Instances` hands its geometry's draw (`Shape.draw`, `PointCloud.draw`:
`copies`); a geometry wired into no instancing node draws one copy,
`view.ONE_COPY`; fed by nothing it builds nothing, said), `pattern`,
`hands.<n>` with its
`.guide`, `channel.<c>`, effects and their slots (`acid.1` the
node, holding its knobs and their field ports; `acid.1.slot.1`, `acid.1.slot.2`
… its pictures, each its own `image`, `aux`, `field` and `stack` in and its
picture out, declared by the effect's `"slots"` — one with none — and drawn as
rows of ports on its one node), and the
outputs. `frame`, `fx`, `grounded`, `capture` and `cover` are not nodes of
the section, and there are no pipelines: the old per-pipeline run is wires
and slots. **`Shown`** is the one internal end: one per distinct picture
an output shows, carrying the direct paint into a window and the count of
users per frame through the picture mutes (`Output.settle`). **An output
takes one picture**: it shows its own `image` wire, else **All outputs'**
(`output.all`: a node with the output's one port, no params, always on the
canvas), else its ground (`(0, 0, 0, OutputDraw.bg_alpha)`:
black, or see-through in overlay). **The canvas** (`canvas`, `graph.Canvas`)
is the picture behind the GRAPH page's nodes: the meta controller's own sink
beside the outputs, one `image` port, always on the page with the lock. With
nothing wired in it is output 1's picture (`outputs.Preview` riding output
1's view), drawn as a cable from output 1 (`graph.CANVAS_FOLLOWS`: a fixture
wire of no section, which a delete leaves standing); a picture wired into
`canvas.image` is a wire of the loadable patch's section, takes that cable's
place, and is shown from its own `Shown` end's frame texture
(`Renderer.canvas_tex`), output 1 getting no copy for it (`Preview.own`: the
page's Output 1 node then reads output 1 from `Panel.monitor`, the second
`Preview`, asked for only while that node is on screen). It is made only on a
frame the page asked for it (`Renderer.canvas_wanted` → `Frame.
canvas_wanted`): unasked, nothing pulls the `Canvas` node (`Graph.pulled`),
so what only it reads makes no picture and a delay only it reads records
none (`Graph.canvas_only`: the writes no other consumer reaches) — a wish,
never a rebuild. It never changes what a window shows. Whether it
shows, how strongly, and how it meets a canvas of another shape (fill, fit,
stretch: `ui_graph.backdrop_placed`) are `output.canvas.on`,
`output.canvas.alpha` and `output.canvas.fit` (`outputs.CanvasState`, one
for the app; always rows of the node, `graphview.build`): shared meta, never persisted, not
modulatable. **The mute** is the window's own `output.N.picture` switch,
read every frame (`Frame.users` counts through it), never in a loadable
patch, never a rebuild: off, the window shows its ground. **The hands over
a picture are the patch's own nodes**, never the output's: a hands node
drawn in a scene of its own (`scene.<k>`, no camera wired: the reference
eye) laid over the picture by a composite, and its guide by a second, each
at the composite's `over_alpha` (`framewords.HANDS_ALPHA`, 0.5, as the
starter lays them), which GRAPH's starter **hands over** spawns on a
picture cable as one folded group (`graphview._hands_starter`,
`graph.HANDS_GROUP`). Nothing lays the hands depth-aware.
The guide is last in what the starter spawns, so nothing it spawns bends
it; an effect wired after it does. One window without hands is that
window's own `image` wire from before the overlay; hands switched off
everywhere is the hands node's `hands.<n>.on`. **The overlay is known by
its group, never by what feeds a composite's `over`**: the composites of
the loaded patch's **hands overlay** groups (`graph.overlay_composites`)
are seen through by their `under` — OUTPUT's "shows" and picture pick, the
FX page's run, `hands_words` and the scene starter (`graph.overlays`,
`run_back`, `graphview.picture_port`, `overlay_groups`) treat the overlay
as how the picture is shown, not as the picture, and so does the build's
run (`Wiring.overlays`, which the renderer reads off the loaded patch each
frame, `Renderer.overlays_of`). Ungrouped, those composites are pictures
like any other. **The capture is a sink**: the
internal `Capture` runs once, after every `Shown`, every `DelayWrite` and
every delay's write, and it closes no loop. A node no path reaches is unreached (kept, drawn faint, never
built); a wire into `output.N` past the window count builds nothing and is
reported dormant. **Old loadable patches** are migrated by the tool to the wiring today's frame
drew (`graphmigrate.migrate`: plan 33's run, then `renamed`, then
`wired_section`, written once into All outputs by `frame_wires`), and each
`output_wires` is what one output's switch state adds over that.
`graph.signature(g)` fingerprints the chain behind each output's `image`, the
nodes a frame can show and each delay's write, so two wirings compare without
drawing (`tests/graph/test_signature_and_words.py`). The migration renames the
old ids from one table (`oldsection.new_id`, `old_id`; `graphmigrate.renamed`);
a node's params are `<node id>.<key>` for an id-rule kind,
`graph.param_prefix` for the rest.

**Feedback and the resize** (plan 34, rows 353–371).
Two node kinds on the wired frame: `delay` and `resize`.
**The delay is z⁻¹ in `build_graph`.** `Delay` has no inputs and
paints the read side of a half-float ping-pong pair the renderer holds
under its name (`Renderer.delay_pair`, `render.DelayPair`, swapped by
`Renderer._turn_delays` at the frame's start, kept across rebuilds — not
loads: a loadable patch load resets them, `Renderer.reset_delays` — and
released `SIZED_KEEP_FRAMES` frames after the delay leaves the graph), so
an edge into it is no dependency and a loop through one is legal.
`_Build.build` adds, for each delay the wires reach, a `DelayWrite`
(`<delay>(write)`, timed on SYSTEM); it paints the delay's `image`
into the write side at the input's own size, else the frame's, and an
input that read nothing leaves the pair unwritten (the delay then reads
nothing next frame and the faces show the pattern). **Own size.**
A delay and a resize have a `Node.own_size`, which breaks "the consumer
decides" on purpose: `Node.size_for` asks an own-sized input for its own
size, `Effect` after one runs at it (its pool keyed by that size), and a
consumer of another shape gets the picture fitted by cover through
`Renderer._refit` (`OWN_FIT`; a delay's `#fit` target for a node that binds
a texture). **`ResizeNode`** is built by `_Build._make` only where the wires
reach it, its params from its entry (`params.declare_nodes`, group
`resize`, values in `ViewState.nodes`, read as `Frame.state`); it makes
its picture once a frame, when pulled, into a half-float `(name#own, size)`
target by one `_refit` (crop as a centre and a size, cover/contain/stretch,
mipmapped trilinear past a 2× shrink or nearest) and `_prune_sized` drops
the targets it left; a resize with no input is dormant, and one no wire
takes anywhere is not built (its params stay while its entry does). **The
loop check** reads the drawn wires alone and leaves an edge into a delay out
(`loop_words`: `LOOP_FACES`, `LOOP_PLAIN`). GRAPH draws none of the internals: `delay(write)`
is not a node on the canvas, a delay's `image` port is the pin
`rin:<delay>/image` (`tests/graph/test_delay.py`,
`tests/graph/test_resize.py`, `tests/graph/test_loops.py`).

**The WYSIWYG graph** (plan 36, `hyperspace.preset/7`). The graph on GRAPH
is the whole truth: nothing is filled in at load (`graphmigrate.migrate`'s
fill-in, `wired()`, `Wiring()` as a fallback, "the default placement", the
`into`/`after` keys are gone; a loadable patch with no `graph` section is empty),
no edge is hidden, and a window shows only its own wires.

- **The bus.** All outputs reaches a window only through a drawn cable
  `output.all.image → output.N.image` (one bus port, `graph.BUS_PORTS`). The cables are the meta controller's, and which of them stand is the
  loadable patch's (`graph.BusCuts` as `loadable.LoadedPatch.bus`, saved in
  the loadable patch under `bus` as `{"cut": [...]}`, written only when something is
  cut, in its dirty dot and its load's undo step); the renderer
  reads it through `Renderer.bus_source` (the loadable patches, `LoadedPatch.bus_cuts`), so a
  cut rebuilds the graph. `graph.window_ports(wires, n, bus_cuts)` is the one place
  a window's port is resolved: its own wire, else the standing bus cable,
  else nothing.
- **The cloud's cable.** A cloud device is the meta controller's, so its wire
  into the scene (`cloud → scene.geometry`, `cloud.2 → scene.geometry`, one per
  cloud device of the meta controller's) is drawn on GRAPH like a bus cable
  and stands until the loadable patch cuts it; `BusCuts` holds the cut and
  `graph.is_fixture_wire` names both kinds, so GRAPH cuts and joins them the
  same way. Any other fixture-owned wire is one more set of defaults.
- **Hidden edges, now ports.** `pattern → shape.faces` (unwired: plain
  faces), `hands.1 → hands.1.guide`, `cloud.N → scene.geometry` (plan 93: the patch's own wire,
  its node its own entry), `scene.depth →
  composite.depth` with `blend` a param of each composite. A scene's third
  pin, `scene.relief`, is a picture and goes into any picture port but a
  composite's depth.
- **Schema.** A save writes `schema.SAVE_SCHEMA` only, the one schema the app
  reads; `graphmigrate` lifts older files by an explicit one-way migration, and
  `tools/migrate_library.py` rewrites a library with it. The depths onto
  the effects' retapered params are moved without a schema bump
  (`units["fx.depth"]` marks a file; `tools/retaper_routes.py`, wave 0 T1).
- **A new loadable patch and "preset only".** `LoadedPatch.new` lays `shape → scene →
  output.all.image` and `camera.1 → scene.camera` (the camera is a node the section
  declares, like any other: no scene sees through a camera the graph does not show)
  where GRAPH is looking; `graphview.STARTERS` are
  pre-wired groups the picker adds (a picture cable's menu offers
  `CABLE_STARTERS` on its picture; **feedback**, wave 0 E1, 2026-11-02, is
  a delay loop with a blend spliced in by the insert table —
  `_feedback_starter`, `FEEDBACK_LEVEL`, the `fade` effect its decay, many
  allowed — and a picture node's menu has **add feedback after**,
  `ui_graph.add_feedback_after` over `graphview.picture_feeds`, laid under
  the node's box by `ui_graph.node_below`). `graphview.patch_only(view)` returns
  the ids GRAPH draws (the section's nodes, whatever is cabled to them and
  what feeds those to full depth, every output and every media channel the patch has);
  `ui_graph.hidden_ids` hides the rest without mutating or laying out
  anything, except a node the picker added this session
  (`ui_graph.reveal_node`: page state, never saved, 2026-10-31).
- **Every node GRAPH can draw is in its add menu, or cannot leave the canvas.**
  A window, All outputs and the Canvas node are always drawn: Delete takes
  their wires and leaves the node where it sat. `ground` (a source with no
  entry in the section) is on the canvas while a wire names it; with none it
  is an idle node (`graphview.GROUND_ID`) that the picker's **ground** row
  brings on (`ui_graph.bring_on`). The node editor forgets the position of a
  node whose delete it accepted, so `ui_graph._delete` forgets it too
  (`st["applied"]`) and `_place` sets it again when the node is next drawn
  (`tests/panel/test_add_and_drop_nodes.py`).

**Masks and vision** (plan 39, rows 440–497; the hand mask, rows 1210–1214;
the body mask, rows 1220–1224). Five node kinds, built
by `_Build._make` only where a wire reaches them, their params declared
per instance (`params.declare_nodes`, groups `matte`, `cut`, `segment`,
`handmask`, `bodymask`, the loadable patch's) and read as `Frame.state`; the passes are `masks.MaskPasses` (`Renderer.mask_passes()`,
compiled once, each into its own `_frame_target`, never reading what it writes).

- **`matte.<n>`**: `image` in, a mask out (`MatteNode`, one `MATTE_FS`
  pass at its input's own size, then two separable blur passes when
  `matte.<n>.feather` > 0). `matte.<n>.from` luma / alpha / chroma, `key`, `soft`,
  `invert`, `feather`, `hue`, `sat`. A mask port binds the mask refitted
  by cover to the frame's size (`graph.mask_port`); the promotion and the
  cut fit the native mask themselves, so one mask lands in the same place
  on every consumer.
- **`cut.<n>`**: `image` and `mask` in, a picture out (`CutNode`, one
  `CUT_FS` pass into its own `<name>#cut`): where the mask passes the
  picture, elsewhere premultiplied transparent black scaled by
  `cut.<n>.amount`; `cut.<n>.invert`. No mask, or one making nothing: the picture
  through, byte-identical, no pass.
- **`handmask.<n>`** (rows 1210–1214): a hands node in on `hands`, a mask
  out at the frame's size (`HandMaskNode`, one `POLYGON_FS` pass): the closed
  polygon of the two thumb tips and two index tips (`hand_polygon`), joined
  round their centre, through the camera node wired into its `camera`
  (`camera.<k>` → `handmask.<n>.camera`, `Settled.through`; none wired: the
  reference eye's, `Settled.ref`), `grow`, `feather`, `invert`, faded with the
  fainter hand. One hand or none: a mask that passes nothing, said on the node.
- **`bodymask.<n>`** (rows 1220–1224): a cloud node in on `cloud`, a mask out
  at the frame's size (`BodyMaskNode`, one `POLYGON_FS` pass): the polygon
  four (or five) joints of the body fitted to that cloud make on screen
  (`body_polygon`; which joints, `bodymask.<n>.quad` over `view.BODYMASK_QUADS`),
  each carried as the cloud is drawn — its turn, scale and first copy
  (`PointCloud.placement`) — through the view's eye, joined round their
  centre, `grow`, `feather`, `invert`, faded with the body's confidence.
  Whose body, `bodymask.<n>.body` over `view.BODYMASK_BODIES`, saved with
  the patch: the first person found (the default) or the fitted skeleton.
  The body is `DeviceRegistry.body(role, source)` read through
  `Renderer.cloud_source`, duck-typed; asking for it is what makes the
  device find people or fit one. "people" on a device that finds them (a
  Kinect v2) is the person in view found in the most frames (`people.first`),
  the fit never asked; on one that does not (the 360) it is the fit. The
  polygon is made of the quad's joints that were found, at least three (a
  person's may lack some). No body, no
  points or the cloud off screen: a mask that passes nothing, said on the
  node.
- **`segment.<n>`**: `image` in; pins `segment.<n>.fg`, `.bg` (pictures, each a
  `CUT_FS` pass at the frame's size, `SegmentPin`) and `.mask` (the matte
  at the model's size). `segment.<n>.mode` person (a worker, below) / motion
  (`MOTION_FS` and `LEARN_FS` over a half-float background pair,
  `Renderer.motion_pair(name)`, on the frame thread) / subject (refused in
  words). The node shows the newest matte that has landed; before the
  first, off, on an error, with no worker or with its input reading
  nothing, `fg` is the input whole and `bg` and `mask` nothing, each said
  on the node.
- **The input path.** A person segment submits only when its input moved
  and its worker would take it: the channel's own CPU frame when the wire
  comes straight from a channel with pixels and a cover fit (the
  shortcut), else `MaskPasses.readback` (a trilinear downsample to the
  model's input size, one `read_into`, rows turned to top first).
- **Orientation.** A mask maker may say `rows_top_first(frame)` (a person
  segment's uploaded array does); `graph.mask_of(node, frame)` reads it and
  every pass that samples a mask (`CUT_FS`, `PROMOTE_FS`, the fit) flips by
  `u_flip`.
- **Laid over.** `_Build.laid_over` sees through `cut.<n>.image` and, when a
  segment's `fg` or `bg` is laid over, through `segment.<n>.image`, as through
  an effect: inserting a cut or a segment does not change the picture
  where nothing is cut.
- **The cut-through is a window's** (plan 39 T1): `render.draw_shape` takes
  the squared-alpha cut-through blend only when the window is see-through
  (`Renderer.bg_alpha < 1`), never for a laid-over scene's zero ground, so
  a translucent face over a bright under is honest.

What the order guarantees, each held by tests in `tests/render/test_field_of_copies.py`,
`tests/render/test_delays.py`, `tests/render/test_ghost_hands.py`, `tests/graph/test_order_and_evaluate.py` and
`tests/render/test_golden_frames.py`:

- **Every golden frame is drawn byte for byte**: each fixture loadable patch
  under `tests/fixtures/presets/` (`golden_frames.FIXTURE_LOADABLES`) in every
  output state, hands present, on the gate Mac's renderer ("Apple M3 Max");
  elsewhere, or while no goldens are recorded, the test skips
  (`tests/render/test_golden_frames.py::test_every_fixture_patch_draws_its_golden_frame_byte_for_byte`).
- **The graph is built once per window count and wiring and reused** (a mute rebuilds nothing), its order
  puts dependencies first, and a pipeline no view takes this frame does
  not run (`tests/graph/test_rebuilds_and_mutes.py::test_a_mute_toggle_or_value_reuses_the_graph_and_a_new_wiring_rebuilds_it`,
  `tests/graph/test_order_and_evaluate.py::test_order_puts_dependencies_first_and_ties_in_insertion_order`).
- **The faces' picture is in the scene texture**, so the echoes and the
  dream carry it; the frame's effects never reach the history. With no
  picture wired into `shape.faces` (or only the plain pattern) no face
  pass runs and the frame is bit-identical
  (`test_with_nothing_on_the_faces_no_face_pass_runs_and_the_frame_is_the_old_one`,
  `test_the_echoes_carry_the_faces_effects`, `tests/graph/test_scenes_and_composites.py`).
- **The history holds what it is wired to**: the scene by default —
  never the frame's effects or the dim — or the scene with the hands
  (`test_the_history_never_holds_the_dim`).
- **The effects' clocks advance once a frame** however many chains run
  (`FxState.advance_to`; `test_two_chains_or_nodes_in_a_frame_run_the_clocks_once`).
- **An off effect costs nothing**: it is read through, no pass and no
  texture, and the run draws what the one-block chain drew
  (`tests/graph/test_effects.py::test_an_off_effect_reads_through_and_runs_no_pass`); a held effect's
  texture is never its consumer's target
  (`::test_an_effect_read_twice_runs_once_into_a_held_texture_never_its_consumers_target`).
- **A placed effect folds only its edge**: after the hands their own
  picture and not the scene, into output 2 that output alone, after the scene
  what the history captures; a placement the graph lacks is dormant,
  never in the chain.
- **Two outputs with the same switches share one chain run**; one
  default output is byte for byte the single-window frame.
- **The dim is the last pass**: blending only, no texture; on an opaque
  ground it leaves alpha as it was, on overlay's see-through ground it
  scales alpha too. At 1 it does not run
  (`test_dim_scales_the_colour_from_black_to_the_frame_and_keeps_an_opaque_alpha`,
  `test_each_output_dims_by_master_times_its_own`).
- **A failure costs only its own part.** A raising face pass leaves
  `Renderer.face_error` and the frame as with no face effect; a raising
  hands pass leaves `Ghost.error` and every output still gets its dim; a
  raising pipeline leaves its views on their ground; a raising view
  records `OutputDraw.error`; a raising presenter does not stop the frame; a
  hand or a cloud that raises inside the scene costs the scene nothing
  (`test_a_raising_hands_pass_costs_no_output_its_frame_or_its_dim`,
  `test_a_raising_view_falls_back_to_its_ground_and_the_rest_are_drawn`,
  `tests/devices/test_hands_drawn.py::test_a_raising_hand_draw_costs_the_scene_nothing`,
  `tests/host/test_windows_and_presenting.py::test_a_raising_present_leaves_that_window_on_its_last_frame`).
- **The render target is bound explicitly.** The frame uses half a dozen
  offscreen framebuffers; one left bound would make every later frame draw
  into it while the window swapped a stale picture. `draw_outputs` binds
  `views[0].target` again on every exit.
- **The presenter** (`outputs.Presenter`, one per later output, on its
  own window's context) wraps the renderer's textures by GL name
  (`ctx.external_texture`) — a share group shares textures, never
  framebuffers or vertex arrays — and draws the ground, the frame, the
  hands, the guide and the dim. The `glFlush` before it is what makes
  the second context see this frame's texture
  (`tests/host/test_windows_and_presenting.py::test_the_root_draws_and_flushes_before_any_window_presents_output_1_last`).
- **The render stack reads, never writes.** No node or graph method is
  named `apply`, `modulate`, `snapshot` or `set_value`, and `graph.py`
  imports no registry, routing, library, loadable patch, undo, control or device
  module (`tests/graph/test_boundaries.py::test_graph_imports_only_the_render_stack_and_names_no_write`).
- **The spin is a quaternion pair per way the shape is drawn, and only the
  integrator and the phase params turn it.** `ShapeState.spins` holds (qL,
  qR) for each `geometry.spin_keys` entry of the form: the whole turn, a 3D
  shape's (or a compound's 3D layer's), which no W plane ever turns, and each
  compound layer's own fraction of the turn, turned at that fraction of the
  rates so it never jumps at a whole turn. `ShapeState.integrate` (step 13)
  left-multiplies each by the exponential of the plane rates' bivector
  (`world.plane_turn`: so(4) splits into the left and right so(3)s, so the
  two halves exponentiate apart); a phase written (`shape.<n>.phase.*`,
  `ShapeState.set_phase`) moves that plane's offset (`offsets`), and the
  drawn turn is the integrated pair after the offsets' turn, the planes in
  a fixed order (`ShapeState.spin_of`), so offsets that go back (two routes
  let go in one frame) leave the spin exactly where it was; the 3D switch
  (`three_d`) leaves the W planes out of the integration and of a phase's
  turn, so w is held and the shape turns rigidly in 3D with no fold and no
  jump either way. A save writes the drawn pair and each compound layer's
  own (`saved_spin`, `saved_layers`); a load sets them (`set_spin`). The renderer
  reads the pairs as matrices (`ShapeState.spin_matrix`, through
  `geometry.shape_model`) and writes nothing
  (`tests/render/test_camera_and_pose.py::test_the_3d_switch_holds_w_and_turns_the_shape_rigidly`,
  `tests/world/test_spin_and_turns.py`).
- **The pattern panel's swatches cost nothing unless the page is open.**
  While a page calls `Renderer.want_swatches` (and for `SWATCH_HOLD` = 30
  frames after), `draw_outputs` draws one pattern's swatch a frame, round
  robin, inside its `try/finally`; a failure is `swatch_error` and never
  costs the frame, and the frame's pixels are the same with or without
  them
  (`tests/panel/test_thumbnails.py::test_drawing_swatches_moves_no_output_pixel`).
- **The bands reach the patterns as a render input, not a param.**
  `app.frame` sets `renderer.bands` from `app._bands(audio)` (the lanes of
  the analyzer a desk controls, the lowest id's, as a route reads them, out /
  CEIL; `()` while it rests or with none; it never raises) after the integrator and before the draw, as step 5 hands over
  the dim. The face shaders read it as `u_levels` / `u_nlevels`; only
  METER and PULSE do
  (`tests/render/test_face_patterns.py::test_only_meter_and_pulse_read_the_bands_and_they_show_them`).
  No test pins where in the frame the hand-over happens;
  `test_the_frame_runs_in_the_documented_order_and_a_clean_frame_clears_the_toast` logs no step for it.
- **Opaque unless overlay.** With `output.overlay` false (the default)
  the render window has no transparent framebuffer and `output.overlay`
  refuses to switch on, whatever road asks. Every later output is opaque.
  The first live output's swap waits for the screen (interval 1, `pacing.Pacer`),
  the others' do not; whether that paces two screens without tearing is hand check 107.
- **The picture depends on no display** (SC3a). The renderer's context is the hidden root's
  (`app._root_window`), never destroyed while running; `views[0].target` is an `Offscreen`
  (`outputs.Root.frame`) and says `FRAME_SAMPLES`; every window shows it through a `Presenter`.

---

## 3. The control model

This is the canonical statement. Where another document disagrees, this
section is wrong only if the code is: check the cited symbol or test,
then fix whichever is lying.

Scene-setters write a param's **base**; exactly one performer row per
param writes an **offset** through `Router.modulate`, or, for a `turn` row
(plan 51 O2), the base itself on a kept undo step; `Registry.apply()`
lands `base + offset` on the live object once a frame; the render stack
only reads.

### 3.1 The registry

Every settable thing is a `Param` with a stable id (`shape.1.bright`,
`shape.1.rate.XY`, `band.2.atk`, `acid.1.speed`, `lfo.1.depth`, `macro.3`), a
`params.Kind` — `CONTINUOUS`, `ENUM`, `TOGGLE`, `TRIGGER`, `TEXT` — and a
`get` / `put` pair onto the live object it is a view of.
`params.build_registry` declares the whole surface. Flags:

| Flag | Means |
|---|---|
| `persist` | belongs in a snapshot. Its group puts it in the **performance** part (a loadable patch's `values`) or the **meta controller** part (`meta.values` in this Mac's store): `params.PATCH_GROUPS` / `SHARED_META_GROUPS`, `part_of` — a patch is a complete look; what must keep running when the patch changes is the meta controller's (the eye is performance). On by default; never for triggers. The rotation phases (`shape.1.phase.*`) are `persist=False` — the turn moves every frame, so it is no base — yet a loadable patch saves the spin they turn as the shape's `spin`, its quaternion pair, in its state (`state` → `shape.1`: `loadable.STATE_KEY`, `SPIN_KEY`, `ShapeState.saved_spin`) and a load sets it |
| `modulatable` | a performer may drive it. Off for meta settings (`output.monitor`, `.fullscreen`, `.overlay`, `.passthrough`, `.dim`, every tracker setting `hands.<setting>`), UI state, aliases, `tempo.tap`, `tempo.meter`, the dream params whose change rebuilds something (`dream.gap`, `dream.res`, `dream.layer`), the per-output switches, and `hands.<n>.style`, `hands.mirror` and a guide's `hands.<n>.guide.show` / `.tethers`. A route onto one is dormant; a hand Learn onto one is refused in words (`Learn.learn_source`), and a loadable patch's route onto one is dropped at load with a note (`LoadedPatch.load_doc`) |
| `alias` | a view onto another param (`band.sel.*` follows the selected band); never persists or modulates. `Registry.real` resolves it |

**The id rule and the node-state store.** A node of an id-rule kind
(`view.ID_RULE_KINDS`: composite, switch, delay, resize, matte, cut,
segment, hand mask, body mask, point cloud, shape, faces pattern, camera,
instancing node) is `<kind>.<n>`, numbered
from 1 (`view.node_name`); none is special. Its state lives in the deck's
one store, `ViewState.nodes`, under its id (a `view.DelayState` under
`delay.1`), and its params are `<node id>.<key>` over that state,
declared and dropped as the graph names the node (`params.declare_nodes`
over `params.NODE_PARAMS`, one entry per kind: the state, the keys, the
declaration). A keyed node's black is clear is stored under
`<node id>.key` (`view.key_state_id`), its knobs `<node id>.key.<knob>`
(`params.declare_keys`), whatever the node's kind. Which node a param is
of is read off its id (`view.node_owner`), so the canvas's ports, the side
panel and node mode (`graphview.param_ids`) and a patch's members
(`patches._Members.owns`, `_Renamer.param`) need no table for these kinds;
a per-node param is the patch's part whatever its node
(`params.part_of_id`). The renderer reads the store once a frame
(`graph.Frame.nodes`, `Frame.state`, `ViewState.selects`). **An effect
node** is under the same rule, its kind its effect file
(`view.is_effect_kind`: the effects folder's files and any an `FxState`
met, never a graph word, `view.GRAPH_WORDS`, which `FxState.load` refuses in words): `<file>.<n>` from 1 (`acid.1`), its params `<node id>.<key>`
(`acid.1.mix`, group `fx`, `fx.declare`), its values a `view.EffectState`
in `ViewState.nodes` under its id — `FxState.values` is that store's
effect states (`FxState.bind`, which `params.build_patch` calls with the
view's store), and its phases and clocks are keyed by the same id. Its
pictures are its slots by the id rule, `<node id>.slot.<k>` from 1
(`acid.1.slot.1`); the node itself holds its knobs and their field ports,
and makes no picture (a wire out of it is refused in words,
`graph.EFFECT_MAKES_NOTHING`). A keyed effect's black is clear is its
slot's (`acid.1.slot.1.key.level`), drawn on the effect's node. Its params
are read off their ids (`view.effect_owner`, within `node_owner`), so the
canvas, the side panel, node mode and a patch's members need no table for
it; a slot shows its effect's knobs. **A shape** is under the rule by
its id: `shape.<n>`, any number of them (`graph.ShapeAt`), declared by a
wire naming one or by its entry, its params `shape.<n>.<key>` — its form
(`shape.1.form`), look (`bright`, `depth4`, `points`, `lines`, their
opacities, `screen_strokes`, `faces`, `faces_opacity`, `three_d`,
`face_map`), spin (`plane.<P>`, `rate.<P>`, `phase.<P>`, `speed`,
`rotate` its play switch, `reset_w`), placement (`scale`, `position.x`,
`.y`, `.z`, `orientation.x`, `.y`, `.z`, `reset`) and fractal controls (`frac_*`) —
read off the id (`view.node_owner`), so no table names its owner. Its
state is a `view.ShapeState` in the store under its id
(`view.shape_of`), `params.NODE_PARAMS["shape"]` its declaration: its
form, look, spin (`spins`, `phases`, `rate`, `planes`, `playing`;
`ShapeState.integrate`, `saved_spin` / `set_spin` the loadable patch's
`spin`), its fractal controls and dive (`ShapeState.reroot`,
`fractal.step`), and its placement, one `world.Pose` (`ShapeState.pose`:
scale, position with y up, orientation as the pair of quaternions, qL =
qR), which the params read and write by their names (`world.POSE_KEYS`) —
`zoom` (`scale`), `pan` and `depth` (`position.*`, y down: the pose's y
negated) and `orientation` (`orientation.*`, the rotation vector of its
turn in the world's axes; the vector last written kept beside the
quaternion, `turned`, so a param reads back what it set: `view.Placed`,
which a point cloud's `CloudState` is too). The drawn turn is the
placement's after the spin's: the spin turns the 4D points before the 4D
divide, the placement's 3D turn (which keeps w, so it commutes with the
divide) the 3D ones after it (`geometry.turned_points`). Its params are declared in
four sections (`_shape_look`, `_shape_spin`, `_shape_place`,
`_shape_face_map`, each over the node's id) while the graph holds the
node (`loadable.GraphSection.names`), and go with it, found by their ids
(`params.declare_nodes`, `node_of_param`: they are filed under the
sections' groups, not `shape`). `shape.1` is every deck's whatever its
graph holds (`NodeParams.always`, DEBT `deck-always-holds-shape-1`):
`params.build_patch` declares it in the registry's order, the media
channels' between its sections — the order a save writes `values` in —
and its params are no per-node params. The renderer draws each shape from
its own state (`Renderer.pose_shape` / `draw_posed` by `PosedShape.name`),
and so do `shapeframe`, `field.field` (its `place`), the world step, the
shape's panel (`ui_shape`, by the selected node's id) and its wireframe
(`Renderer.want_wire`); so do the dive steps (step 13′, each shape by
its id), the deck's undo framing (`deck.DiveFrame`: each shape's dive
framing by its id, its `ids` every shape's placement params) and the
loadable patch's state: a save writes every shape's spin, each shape's
fractal settings while it is a fractal or any is not the fractal's own,
and a fractal's dive, under `state` by its id
(`loadable.shape_states`, `fractal_ids`). The graph's
undo mark holds each shape's spin and each pattern's media phase beside
the section (`loadable._Held`, equal to any other so a moving phase is no
undo step), and an undone delete gives them back to the node it makes
again. None reads `ViewState` fields. **Its
copies** are an instancing node's, `instances.<n>` (any number, an id-rule
node), whose params are `instances.<n>.<key>` (group `instances`) over its
`view.InstancesState` in the store, declared while the graph holds the node
(`params.NODE_PARAMS["instances"]`); a point cloud's are the same. The
renderer lays the copies out about the geometry's pose, one way for every
layout (`render.Renderer._copies_of`): each copy's row is in the geometry's
own frame and the pose — its scale, position and the world's offset on it —
places the whole field. `ViewState` holds the node store and nothing else;
no param is under `view.`, a retired head (`view.before_id_rule`).
**A hands node**
is under the same rule: `hands.<n>` from 1 (`hands.1`), declared by its
entry or by a wire naming it, its guide `<node id>.guide`; its params
`<node id>.<key>` — `on`, `style`, `material` and `draw` (solid or as
lines), group `hands.node`, the drawn look's: `ghost.register` through
`params.NODE_PARAMS["hands"]` — over its `ghost.GhostState` in
`ViewState.nodes`, which the loaded patch's graph hands the renderer
(`Renderer.ghost_states`, each drawn by its own `Ghost`, `ghost_of`).
Selecting a hands node on GRAPH shows its own block
(`hands.panel.ghost_node`: on, style, material, draw, and its notes); the
tracker's page, HANDS (its status, the room's mirror, the box, the
pinches, the lanes, calibration and the grip), is its device node's. A guide's params are its own,
`hands.<n>.guide.show` and `hands.<n>.guide.tethers` (group `guide`,
`ghost.register_guide` through `params.NODE_PARAMS["guide"]`), over a
`ghost.GuideState` stored under `hands.<n>.guide` and read by the guide
node as any id-rule node's state (`Frame.state`); they are settings, so
they have no canvas port and their rows are the guide's own block
(`hands.panel.guide_node`), on its side pane and a folded group's. The mirror every hands
node's state follows is the tracker's room setting, `hands.mirror` (group
`hands`, the meta controller's); the tracker's own settings are
`hands.<setting>`, never a number after the head, so none reads as a
node's. **A media channel** is `channel.<c>`, a letter, its params
`channel.<c>.<key>` (group `channel`) over its `media.channels.Channel`;
`node_owner` reads both. The params not yet under the rule (an output's,
the canvas's) keep their ids, their owners in `graphview.OWNERS` and
`patches._param_rows`, and their prefixes in `graph.PARAM_PREFIX` (DEBT `first-scene-is-named-bare`,
`canvas-and-output-ownership-tables`).

**A faces pattern** is under the rule by its id too: `pattern.<n>`, any
number of them (`graph.PatternAt`), its media layer's input
`pattern.<n>.media`, its params `pattern.<n>.<key>` — `mode` (the pattern, an index into
`patterns.MODES`), `mix`, `media_alpha`, `media_scale`, `media_path`,
`media_amp`, `media_rate` and the eight inputs `mod.0` … `mod.7` (group
`pattern`) — read off the id. Its state is a `view.PatternState` in the
store under its id (`view.pattern_of`, a fresh one for faces that read no
pattern node), `params.NODE_PARAMS["pattern"]` its declaration:
unlike the shape's, its params exist only while the graph holds the node
(an entry `{"kind": "pattern"}` or a wire naming it,
`loadable.GraphSection.names`), as any id-rule node's. The renderer reads
each pattern node's state for the faces that read it (the pattern their
wires lead back to, `graph.Shape.pattern`, handed to the draw by
`Shape.prepare`), its picture (`Renderer.pattern_pics`, by node id), its
clock (`Renderer._pattern_clock`, one per node) and its panel's swatches
(`Renderer.want_swatches`); the host integrates each media path
(`ViewState.integrate`, `PatternState.media_phase`). Its panel is
`ui_pattern.py`, by the selected node's id.

A continuous param has a **taper** (`tapers.py`): an integer position ↔
value map, exact on every detent
(`tests/panel/test_widgets_write_the_base.py::test_every_taper_round_trips_a_fader_position`). User setters snap to
detents; the modulation path does not, and a tapered position is
continuous between detents (`Param._taper_pos`), so a sub-detent base
survives under a performer. **A depth is measured along the taper**: a
route's depth, a `set` row's value and a macro base subscriber's ends are
normalised units, and the taper sits between those and the param's real
units — so a taper change changes what every saved depth onto that param
means, and comes with its migration in the same PR (wave 0 T1: the
effects' `speed` and `amount` params, `tools/migration/retaper.py` run by
`tools/migrate_library.py` and `tools/retaper_routes.py`; the app reads
every depth as along the tapers; bases are real units and need none).

**Base vs effective.** `p.value` reads the object (the *effective*
value); `p.base`, `p.norm`, `p.position()` read the setting. They are the
same until the first `modulate()` adopts the object's value as the base;
from then on every setter writes the base and `apply()` writes
`base + Σ offsets`. The first frame no source calls, `apply()` writes the
base back and forgets it
(`tests/registry/test_base_and_landing.py::test_offsets_sum_on_the_base_and_letting_go_writes_the_base_back`).

**`Registry.apply()`** runs once a frame over every modulated param, in
registry order. Per param (`Param.apply`): fold any direct object write
since last frame into the base; `target = base + offsets`; clamp or wrap;
continuous → through the taper; enum → nearest index with a dead-band
(`params.MOD_DEADBAND`); toggle → hysteresis about `MOD_ON` / `MOD_OFF`;
trigger → fire once on the rising edge
(`tests/registry/test_base_and_landing.py::test_discrete_targets_follow_a_lane_with_hysteresis`).

An enum with a `has` predicate (the bank's `preset.select`) is stepped by
`Param._walk`: a step or cycle skips choices that hold nothing.

### 3.2 Who may write a parameter

| Class | Writes | Who | Held by |
|---|---|---|---|
| **Scene-setter** | the **base** | panel widgets (`Param.set*`); key / pad / hat rows (`routing.move` via `Router.keys`, `Router.pad`); MIDI rows of the layer that is up and the invariant rows (`midi.py`, `Bindings.dispatch`), including the knob **glide** (`MidiIO._aim` / `_glide`: a `set` `between` detents, then one on the detent), each landed as a command; a macro's base subscribers (`Router.follow_macros`); `Registry.restore` (module presets, the meta controller's values); a loadable patch load (`LoadedPatch.load`); the relative writers — mouse, sticks, triggers, ↑ / ↓ — via `Param.nudge` / `scale`, which read the base; home (`MetaState.home`); a control-API client's batch and its ramp's glide (`surface.Surface.land`, `Surface.step`); undo and redo (`Undo._restore`) | every setter ends in `Param.set`, which writes the base while modulated (`tests/registry/test_base_and_landing.py::test_every_setter_writes_the_base_and_every_reader_shows_it_under_a_source`, `tests/host/test_keys_and_mouse.py`) |
| **Performer** | an **offset**; a `turn` row, the **base** (`Router._turn`, `Param.set`, plan 51 O2: gated and from a whole-circle lane, one undo step per closure through `Undo.keep_open`) | `Router.modulate` → `Param.modulate`, the only call site | `tests/routing/test_import_walls.py::test_only_router_modulate_calls_param_modulate` (an AST walk). Adapters only `feed` |
| **Object writer** | the live object, bypassing `Param` | `ViewState.integrate` (each shape's spin), `shape.1.reset`, `control.Control`'s resets and their undo, `hands.core.mirror` on the non-modulatable `hands.*` | `Param.apply` folds the delta into the base next frame |

Consequences:

- **Scene-setters don't compete with performers.** A knob turned on a
  hand-owned param moves the **return value**, which shows when the hand
  lets go; it never prompts and is never blocked.
- **Two discrete controls of a pad can be one axis** (plan 56): the address
  declares it, `pair:<+ pole>/<− pole>`, and `Router.pad` feeds its one lane,
  resting at 0.5, into the shared sources, so a route reads it as it reads a stick.
  A `step` row on one acts as the two rows it stands for and stays the meta
  controller's (`tests/routing/test_pad_pairs.py`). A person's row on a pair whose pole is
  mapped asks first (`learn.propose_row`, `learn.settle_pair`, row 754;
  `tests/panel/test_replace_keep_modal.py`).
- **The base chase is the one road from a performer into a base** (plan 52):
  while `deck.chase` is held, `Param.apply` writes what the **played** rows
  landed into the base, on this deck's look params only, and `Param._trim`
  keeps their offset from counting twice. A scene-setter's act by the hand
  that holds it, and one undo step per hold; a performer alone still writes
  only offsets (`tests/undo/test_held_controls.py`).
  - **Played** is the Router's word, said as it calls
    (`Param.modulate(played=b.is_played)`): a row whose source is no
    modulator scheme (`routing_sources.MODULATOR_SCHEMES`), so a pad's
    lanes, a hand's, an OSC device's and a DAW lane, or a modulator's row
    whose `when` is a controller's switch (a pad button, a pinch). The param
    keeps the played rows' share of the frame's offset apart (`_played`,
    `_played_pos`), commits only that, and leaves an LFO's, an envelope's, a
    band's or a modifier's offset riding the base
    (`tests/registry/test_base_chase.py::test_only_the_played_rows_are_committed_and_a_modulator_rides_the_new_base`,
    `tests/routing/test_pad_buttons.py::test_the_chase_commits_the_pads_rows_and_a_modulators_only_behind_a_button`).
  - **A tap is a hold one frame long.** `Router.pad` presses a `momentary`
    row in the scene-setter slot and lets it go on the poll that sees the
    button up, so the frame between lands once under the verb
    (`tests/undo/test_held_controls.py::test_a_tap_seen_by_one_frame_commits_once_and_is_one_step`).
  - **Who holds it:** BACK on every pad (`routing.padmap`), a Joy-Con's L / R
    and the Edge's two back and two Fn buttons (`pads.models.Model.layout`),
    and any button a person's `momentary` row puts on it.
- **A relative writer reads the base**, never the effective value, or the
  whole offset would fold into the base on every drag frame.
- **A glide is the MIDI adapter's own, and anyone else's write ends it.**
  One glide per param (`MidiIO._slews`). Each poll the adapter reads the
  param's norm back; further than `SLEW_TOL` from its own last write means
  someone else set it, and the glide is dropped. A param that moves on its
  own is written at once (`MidiIO._restless`). Only `abs` rows on a
  continuous, non-integer param glide. `desk.slew` at 0, the port going
  away or `MidiIO.close()` lands every glide. `routing.SLEW_MAX_S` is held
  under `undo.SETTLE_S`, so one knob turn is one undo step
  (`tests/devices/test_desk_glide.py::test_anyone_elses_write_ends_the_glide_and_a_moving_param_is_written_at_once`,
  `tests/undo/test_gestures.py::test_the_desk_glide_can_never_outlast_the_settle_time`).
- **MIDI feedback.** A ring shows the base — while a glide runs, the
  glide's target (`MidiIO._ring_norm`) — and never chases a performer, or
  the knob could never catch. An LED on a toggle or an enum `set` row
  reads the effective value (`MidiIO._lit`): it is a state light
  (`tests/devices/test_desk_feedback.py::test_a_ring_shows_the_base_and_never_chases_a_performer`).
- **Triggers.** `lfo.trigger` and every `lfo.N.reset` are ownable (a
  pinch can drop the LFOs on the one). `tempo.tap` is not: a band on tap
  tempo would tap on every transient
  (`tests/modulators/test_knobs_as_params.py::test_a_performer_on_tap_tempo_is_dormant_but_one_on_the_trigger_fires`).
- **A loadable patch's route may perform any modulatable param but a meta
  controller's** (`params.is_meta_id`; `routing.meta_refusal`, register
  rows 743, 746): no row of a loadable patch drives one, and a loadable patch never sets its base.
  The line is `routing.is_meta_row`, so the meta controller's own rows stay.
- **Every param is in exactly one layer** (`params.META_PARTS`): "performance"
  is the patch, "shared_meta" and `PER_DECK_META` the meta controller. "shared_meta" is one
  object on every deck; `PER_DECK_META` (`preset.*`, `deck.chase`, `totem.*`,
  `poi.*`) closes over one deck and stays each deck's own
  (`tests/registry/test_shared_meta.py`, rows 746, 747). The same test holds **the
  wall:** a patch module reaches a module of the meta controller's only through
  its `SURFACE`, the named list of what crosses today and why.
- **The pattern inputs add no writer.** `pattern.1.mod.0–7` are ordinary
  modulatable params with a named meaning each (§5, Face patterns). The
  pattern panel writes their bases like any widget, and its "+ source"
  offer adds a route through the table's edit door
  (`ui_routing.add_route`). The patterns' clock
  (`u_ptime`, SPEED integrated) and the bands (`u_levels`) are the
  renderer's own state, never a param.
- **The output switches add no writer.** `output.N.picture` / `.hands` /
  `.through` / `.dim` (`overlay.register_switches`, one set per opened
  output) are meta settings — not persisted, not modulatable — whose base
  is the slot's `outputs.Switches`; the renderer only reads it
  (`tests/render/test_output_switches.py::test_the_output_switches_are_environment_settings`).
- **Undo is a scene-setter that watches the other scene-setters.** `Param`
  and `Registry` do not know it exists: every road that moves a base or a row
  says only *that* there was a write (`writes.mark`; `Param.set`, `follow`, a
  source taking or leaving a param, and the settings objects themselves,
  `writes.Observed`, for what writes round `Param`), and a frame with no mark
  takes no fingerprint (`Undo._still`). What cannot mark is read every frame
  (`Undo._unmarked`, and the macros, modifiers, banks, players and tag): a
  new setting is polled until its getter is a `writes.cell`. In every test
  each tick takes the fingerprint all the same and an unmarked change fails
  it (`tests/conftest.py::undo_oracle`). It compares
  bases, so a performer moving makes no step; floats compare within
  `undo.REL_TOL` / `ABS_TOL`, so a performer's round-off in the last bits
  makes none either (`tests/undo/test_what_is_watched.py::test_a_performer_moving_makes_no_step`).
  A restore puts back **only what differs** — bases through
  `Registry.restore`, the table's parts through `Bindings.set_routes`,
  `set_desk(rows, load=False)`, `set_macros` — then `Router.sync_macros`,
  so `follow_macros` does not re-land the subscribers over it. It writes
  no offset, no object and no file
  (`tests/undo/test_restore.py::test_undoing_a_slider_does_not_rerun_a_load`).
- **A client's command is one undo step, complete when it lands.** Its batch
  pushes the step before its first write and closes it at the end of the
  landing (`Undo.landed`), in step 2: no settle window, and a person's change
  after it opens its own. **A ramp's interpolation is the engine's**
  (`surface.glide.Glide`, a scene-setter writing the base once a frame), and
  the stack reads a ramp's param at its target while the glide runs and
  nobody else has written it (`Undo.glide`), so the step holds the before
  and the target and the frames between open none. Anyone else's write ends
  the glide, a restore's among them: undoing a ramp's step mid-way cancels it
  and puts the before back, and a redo lands the target at once
  (`tests/surface/test_undo_and_graph.py`, `tests/surface/test_device.py`).
- **`Router.modulate` never checks ownership.** The referee lives in the
  table's edit doors and loaders (§3.5); a table mutated directly could
  still stack two performers on one target.

**One way in.** Everything live is to reach the engine through the control
API, as a client's command or a lane (DECISIONS, "The control API").
`tests/contracts/test_one_way_in.py` holds it to that, by function, library and
device kind: nothing else writes a param, fires a trigger or completes a Learn, and the
engine loads no library that reads a live input. The writers the table
above names as the engine's own (a load, an undo, a macro, a dive's flight)
are its `INTERNAL`.

A MIDI desk is a source: a program (`midisource`) reads the hardware and says
what was done, by port; the engine keeps what it means (the mapping, layers,
pickup, glides, Learn, the lights) in `midi.MidiIO`, whose writes are commands
from a session in the `controller` role. So are a pad (`padsource`, and `gamepad`
with the rows in `Router.pad`), the Ultraleap hands (`leapsource`, and
`hands.core`), an OSC sender (`oscsource`, and `osc`) and the output windows' mouse
and keys, which the engine reads itself as the windows are its own: one hand writes for each
of them (`surface/controller.py`: `Hand`, and `Door` for an armed Learn), and the
lanes they feed are fed by their device class. The role is the engine's own, not one a
hello over the wire may say. Its commands push no undo step (undo gathers a
desk's writes into steps itself) and are not told as `written` events. The
control server comes before the desks in the device set, so what has arrived by
a frame lands in that frame.

A Kinect, a sound input, a camera and an NDI sender are sources too (`kinectsource`, `audiosource`, `camerasource`, `ndisource`; a Syphon server
on this Mac only says where its picture lies, `syphonsource`), and what they send is bulk: pictures and sound, which never go through the frame.
On one machine a picture is written into shared memory the engine reads where it
lies, and only word of it travels; an engine that cannot open that memory is on
another machine, and asks for the picture, packed, in pieces, few at a time, so a
knob never waits behind one. The engine says how often it wants a port, and nothing
travels of one nobody wants. What a picture means (the cloud, the crop, the
trackers) stays in the engine, on the device's own thread.

**Another computer's hardware** plays by the same programs, run there by
`hyperspace sources run` and sent to the engine over the network (`computers`).
The two are paired once, by a code SYSTEM shows and a person types at the other;
after that each knows the other by its public key, and everything between them is
encrypted. The engine listens only while a computer is paired, and by that door
only sources come: a paired computer feeds what it reads and commands nothing. A
unit there is a source named after its computer too (`midi:Akai APC40@studio`), has
the role it has anywhere, and takes the next seat beside one of the same role here.

### 3.3 Sources and rows

A `routing.Binding` is one row: `source` (`scheme:address`), `target` (a
param id), `op`, `value`, `enabled`, and for performers `scale` (a
**meta controller** param only, such as an analyzer's drive `band.<id>.gain`), `when` (a gate), `rest`;
MIDI rows add `pickup`, `feedback`, `on`, `off`, `ring` and `layer` —
absent for an **invariant** control (the meta controller's, one meaning on both
layers), `"global"` (the SHIFT layer) or `"preset"` (the loaded patch's
desk).

| Scheme | Address | Fed by | Reaches the param as |
|---|---|---|---|
| `key:` | a GLFW key name, with modifiers `SHIFT+` / `SUPER+` / `CONTROL+` (`routing.MODIFIERS`) | `Router.keys`, reading `app.Keys` | a discrete op on the base |
| `pad:` / `hat:` | a `gamepad` button / hat name (`gamepad.BUTTONS`, `HATS`; plan 42's `TOUCH`, `LP` / `RP`, `LFN` / `RFN` on a pad that has them, `gamepad.EXTRA_BUTTONS`; a DualSense's buttons by the Xbox names, `pads.models.CANON`). A pad other than the first listed writes its role after `@`: `pad@p2:A` (plan 27 B6) | `Router.pad(…, role)` (times `hold`, lets `momentary` go on the release; each pad fires only its own rows; it also feeds the buttons as gate lanes under the same scheme, `gamepad.held_lanes`, so a route's `when` may name one) | a discrete op on the base |
| `axis:` | `LX` `LY` `RX` `RY` (sticks, rest 0.5) / `LT` `RT` (triggers, rest 0) — `gamepad.AXES`; the sticks as dials, `L.N` … `L.NW` / `R.N` … `R.NW` (rest 0) — `gamepad.DIAL_LANES`, a prototype; a second pad's are `axis@p2:LX`, its own Router key | the pad device: `Router.pad` → `Router.feed("axis")` (`"axis@p2"`), from `Pad.lanes`; names, labels and rests from `gamepad.publish` | performer; a stick or trigger with a route leaves its default steering job (`gamepad.steer`, the first pad's only), a dial lane's route its whole stick (`gamepad.claims`) |
| `cc:` / `note:` / `pitch:` | `channel:number` (`pitch:` channel only; `*` any channel). A desk other than the one that owns the unqualified rows writes its role after `@`: `cc@launch:0:21` (`routing.QUALIFIER`, `Binding.device`; any scheme takes the qualifier since plan 27 B6) | each MIDI desk: `MidiIO._handle` → `Bindings.dispatch(…, role)` → `MidiIO._apply` | `abs` (soft pickup), `abs14` (CC n + its LSB on n + 32, rests between detents), `rel`, `rel64`, `step`, `toggle`, `set`, `momentary`, `fire`, `hold` — all base. A generic desk's Learn listens (`midi.heard_as`) and picks `abs14` / `rel64` / `rel` / `abs` from what the control sent |
| `lane@<id>:` | an analyzer device's band index | fed by `AudioEngine.publish` as `lane@<id>` (out / CEIL; None while its source is not there, so its rows let go), read by `Router.modulate` as any feed; names from the same call | **performer** |
| `tone@<id>:` | `pitch` (the sound as it moves, a MIDI number at concert pitch / 127, 0 while no note sounds), `note` (the note it is held to, the same way, in whole steps), `gate`, `level`, `bend` (0.5 in tune, 0 and 1 a semitone either way): `tones.LANES` | an analyzer whose `band.<id>.notes` is on: `tones.NoteTracker`, stepped by `AudioEngine.step` on the samples its taps hear, fed by `AudioEngine.publish`; None while its source is not there | **performer**; a `keys` modifier reads `pitch` |
| `touch:` / `motion:` (plan 42) | `x` `y` `down` `x2` `y2` `down2` `pinch` `twist` `tap` / `roll` `pitch` `yaw` `spin.roll` `spin.pitch` `spin.yaw` `shake` `energy` (`pads.gesture`); a second pad's `touch@p2:x` | the pad device's `act` (`PadDevice._feed_extras`, after its rows) from `Pad.touch_lanes` / `motion_lanes` — only an entry that may read a Sony pad (`PadDevice.schemes_for`); not live while no finger is down or the pad has no sensors; `down` / `down2` gates, `tap` / `shake` triggers (`Router.lane_kinds`) | performer |
| `hand:` | a name: `left.x` … `right.yaw` as the hands setup's `dofs` (`devices.leap.dofs`) spells them, `left.present`, `left.pinch.index` … `right.pinch.pinky`, the dance sources and the grab (plan 24), `left.room.roll` … `right.room.yaw` (plan 51); a number still reads as that lane | the hands device's feed (`hands.device.HandsDevice` → `HandsIO.poll`) → `Router.feed("hand")`; the name → lane map in `router.names["hand"]` (`hands.core.Layout`) | performer; a pinch or a grab may also gate |
| `hands:` | `gap`, `twist` (both hands) | the same call → `Router.feed("hands")` | performer |
| `ext:` | DAW lane 0 … `in_lanes` − 1 (16 by default) | the bridge device's feed: `Bridge.receive` → `Router.feed("ext")`, `Bridge.publish` (labels "ext 0" …, rests 0) | performer |
| `lfo:` | an LFO's id − 1 (`lfo:0` is LFO 1; none in a new patch, up to 16 ids; a removed id's lane reads NaN, dormant) | `LFOs.publish`, then each LFO's node in the pass (`Bank.step_one`, plan 28, plan 31) | performer |
| `env:` | an envelope's id − 1 (`env:0` is env 1; 1–5 always there, extras to 16) | `Envelopes.publish`, then each envelope's node in the pass; rests 0 | performer |
| `seq:` | a sequencer lane, 0–4 (`seq:0` is lane 1, params `seq.1.*`) | `Router._step_sequencer` → `Sequencer.publish`: the step's velocity on the frame the lane fires, else 0; a trigger kind (`Router.lane_kinds`) | performer; on a trigger param, its rising edge fires it |
| `clock:` | `beat`, `bar` | `tempo.Clock.publish`, each frame beside the analyzers': a pulse, 1 as the beat or bar starts and falling to 0 before the next; rests 0; every deck's, no device's (`devices.NO_DEVICE_SCHEMES`) | performer |
| `mod:` | a modifier's number (`mod:2` is `mod.2`; plan 28 N1) | the modifier's node in the pass (`Router._step_modifier` → `feeds["mod"]`); labels `<n> <kind>`, rests 0; NaN while its input is not live; a `threshold`'s lane is a trigger and a gate (`Router.lane_kinds`) | performer |
| `<role>:` (a new device's) | an OSC address without its `/`: `phone:x`, `phone:1/fader3` | the OSC device's feed → `Router.feed("<role>")`, names, labels, rests; its `hits` as rows under the same scheme in its `act` | performer (axes); a hit row: `fire`, `toggle`, `step`, `set`, `abs`, `momentary` on the base (`OscDevice._fire`) |

**`hand:` lanes only append.** A `hand:` lane is addressed by name, mapped to its index by `hands.core.Layout.index` and published as `router.names["hand"]`, so a row keeps its axis whatever order or subset the setup's `dofs` lists. `hand:<i>` still reads as the lane at index i, so every lane added (the dance sources, the grab switches, the room lanes) goes after the existing ones and no older lane moves.

A **sink row** runs the other way: its source is `param:<id>` (the
param's effective norm) or `lane@<id>:<i>` / `lane@<id>:*` (every band of that analyzer while it is listed, 0 while it rests), its target a sink
port `<role>:<channel>` (`bridge:3`), its op `send` (`routing.SINK_OP`).
It is a meta row, never a performer and never in a loadable patch; the sink
device reads it after `reg.apply` (`routing.sink_values`). A pad with
outputs (plan 42) is a sink too: `<role>:0`–`8` (`devices.SINKS`: light
bar hue, level, whiteness, the two rumble motors, each trigger's
resistance, the player lights, the mic light), one `Effects` a frame over
the pad's identity (`devices.pad_effects`), written by the hid reader only
when it changed. While `record.on` is on, `PadDevice.send` lays the
recording's lights over that (`devices.recording_effects`): the light bar
blinking red, whatever a sink row sends it. A
point cloud
is no scheme at all: `DeviceRegistry.clouds` holds it as `cloud:<role>`,
off the Router.

**There is no fixed list of schemes.** A scheme is continuous unless it
is one the table dispatches as rows (`routing.is_continuous`: not in
`ROW_SCHEMES = ("key", "pad", "hat", "cc", "note", "pitch")`), so a row
on a device this Mac lacks is a dormant performer, never dropped; a row
on a continuous scheme carries only `routing.MOD_OPS = ("push",
"position")` (`Bindings._check` raises otherwise) unless the scheme also
takes rows (an OSC role with hits: `Bindings.row_schemes`, which the
registry extends). *Which* schemes this Mac has, and in what order the
panel offers them, is the registry's, handed to the router as an
argument (`Router.use(registry)`, `Router.schemes()` =
`DeviceRegistry.continuous_schemes()`: `lane`, `lfo`, `env`, `seq` (`devices.BUILTIN_SCHEMES`, `routing.BUILTIN_LANES` for a bare router), then each open
device's `feeds` in the device set's order)
(`tests/devices/test_schemes_and_ownership.py::test_schemes_wants_and_row_schemes_follow_the_listed_devices_in_order`).

**A key press fires only its own chord.** Rows on one key are settled
together: a row fires when its modifiers equal the held modifiers that
some row on that key names. So `key:B` taps and `key:SHIFT+B` triggers,
and ⌘⇧Z fires only `key:SHIFT+SUPER+Z`
(`tests/routing/test_keys.py::test_a_key_fires_only_its_own_chord`). A panel
sends its window's keys with its own typing and menu flags (`surface.keys`),
read ahead of the frame's key rows: a press it made while typing never fires a
row, nor once the typing ends, and one shorter than a frame is still one press
(`tests/surface/test_panel_keys.py`).

**`hold`** is a MIDI note row's op: the target fires once the button has
been down `midi.HOLD_S`, while still held; a tap fires nothing.
`routing.move` ignores it; the timing is the adapter's (`MidiIO._fire_holds`).
All enabled `hold` rows on one target are one control, and on the fire
they and every LED the fire lit blink for `midi.BLINK_S`
(`tests/devices/test_desk_holds_and_save.py::test_a_hold_fires_after_hold_s_and_a_tap_fires_nothing`); the factory map has
no `hold` row since 2026-10-09, but any buttons can be given one. A `set`
row on an enum that declares `held` (`Param.held`) is a press and a hold
at once: the bank pads' `preset.select` rows load on the press and, held
`midi.HOLD_S` on an empty slot, save into it (`MetaState.save_into`; one row
per pad, the new pad blinks).

A named hand address resolves only through the map the hands adapter
published; a name the meta controller lacks is dormant, never another lane, so a meta controller
that reorders the setup's `dofs` keeps every loadable patch on its axes
(`tests/devices/test_hands_rows.py`).

### 3.4 The one path

Every continuous source reaches a parameter through one pass,
`Router.modulate`, once a frame, over the enabled performer rows
(`Bindings.mods`) in **the patch's order** (plan 28: a param's rows run
at its node, after every node it reads — §2's dependency order; ties in
table order). Per row:

1. **Find the lane** (`Router.lane`): a number is the index; a name is
   looked up in `router.names[scheme]`, cached against the map's
   identity. The vector is `feeds[scheme]` (an analyzer's lanes are
   fed as `lane@<id>` like any device's). No vector, an index out of range, or a `NaN` reading
   (a hand out of the box) → the row does nothing this frame.
2. **Gate.** If the row has a `when`, the gate's source must be fed and
   read ≥ 0.5; a gate whose source is not live holds the row shut
   (`Router.gated`).
3. **Depth** `= value × scale × Π (from + m · (to − from))`: `scale` is a
   shared meta param's effective value; each **depth subscriber** of a macro
   naming this row multiplies by its range at `m`, the macro's effective
   value (`Bindings.depth_subs`). A missing scale or macro makes the row
   dormant.
4. **The op.**
   - **push** — `offset = depth · (u − rest)`: added to the base, centred
     where the source rests (`rest`, or the source's published rest via
     `Router.rest_of`: hands their axis rest, LFOs 0.5, an analyzer 0).
     Idle adds nothing (`tests/routing/test_push_position_turn.py::test_a_push_adds_depth_times_deflection_from_the_rest_the_source_publishes`).
   - **position** — `offset = clamp(depth · u, 0, 1) − base_norm`: the
     source *is* the fader; when it lets go the base returns
     (`tests/routing/test_push_position_turn.py::test_a_position_row_spans_the_whole_throw_and_clamps_at_the_ends`).
5. `p.modulate(offset)` — the one call in the package. Range, wrap,
   hysteresis and the return to base are `Param.apply`'s.

A row whose source stops being fed (`Router.feed(scheme, None)`) or
whose gate shuts stops calling `modulate`, and `apply()` writes the base
back that frame.

**What a new hand Learn writes** (`Learn._row`; rows already in a table
or file are never rewritten):

| The target | A centred axis | A one-sided axis (height) | A band lane | An LFO | An envelope | A pad trigger |
|---|---|---|---|---|---|---|
| continuous, range centred on zero (`learn.centred_target`) | `push`, depth D | `push`, depth D | `push`, `learn.LANE_DEPTH` | `push`, depth D | `push`, depth H | `push`, depth H |
| any other continuous param | `push`, depth D | `position`, depth 1 | `push`, `learn.LANE_DEPTH` | `push`, depth D | `push`, depth H | `push`, depth H |
| whole-number | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `push`, depth H |
| enum, toggle, trigger | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 | `position`, depth 1 |

H is the headroom above the base when the row is made, `1 − norm`, and at
least `learn.PUSH_DEPTH`: a full fire or a full squeeze reaches the top of
the range. A pad's trigger (`learn.pad_trigger`: `axis:LT`, `axis:RT`) is
a push on every continuous param because a push rests at the base, which
is what lets the base chase keep what a squeeze added; a fader would follow
the trigger home. Learning a trigger again onto the param it already
faders makes that row the push (`Learn.learn_source`).

D is the meta controller's `hands.learn_depth` (`learn.PUSH_DEPTH` when a caller
names none); a learned push has `rest = None`. Every row the table makes
carries `motion = motion.DEFAULT_ROUTE_FEEL` (the `smooth` spring), the
envelope's row excepted (it keeps auto, `None`).

**Adding a device** is a class and one line in `devices.kinds()`, never
an edit to `app.py` (`osc.py` is the proof:
`tests/devices/test_import_walls.py::test_only_osc_py_and_the_kind_table_name_the_osc_device`).
The class subclasses `devices.Base` and implements only what it has:
`open()` (import its library here, so an `off` entry never imports it;
raise and the registry retries on its schedule), `poll(dt, now)` (read
the hardware; a device whose hardware went away reports `lost` and looks
for it again itself), `act(router)` for discrete controls as rows
through the table, `feed(sources)` for continuous ones — the shared
`routing_sources.Sources` (plan 44 D2) —
`sources.feed("<role>", vector)` (floats in `[0, 1]`, `NaN` for a lane
out of view, `None` when the device is gone) and `sources.labels`,
`sources.rests`, optionally `sources.gates` and `sources.names` (a new dict
whenever its layout changes) — `learn(learn)` to complete a "Learn
<role>", `sinks` and `send(reg, audio)` for an output, `close()`, a
`status` and `last` for its SYSTEM line, and `sources` as `Port`s. Its
role is its scheme (`feeds = schemes = (role,)`; `publishes` says so
before it is made); a row on the role performs with no list to join.
The entry's keys arrive as `self.entry` (config checks only `role`,
`kind`, `enabled`). It never writes a `Param` from `feed`, and nothing
in the core imports it.

### 3.5 One performer per parameter

A **performer** is an enabled row on a continuous scheme with a performer
op (`Binding.is_performer`). A target has at most one:

- `Bindings.owner(pid)` answers who.
- `Bindings.add` and `bind` raise `Owned(existing, new)` when the target
  has a different performer; `Bindings.enable` runs the same check.
- `Bindings.replace_owner(new, *, target=None)` is the **one door** onto
  a taken target. Every *Replace* in the app is that call
  (`ui_routing`, `Learn._place`).
- Every load runs `routing.referee`: first performer per target wins,
  the rest go to `table.dropped` with a reason (`Bindings.from_json`,
  `Bindings.set_routes`).
- Gates do not exempt a row: two rows on one target with different
  pinches are two performers.

Tests: `tests/routing/test_one_performer.py` from `test_a_target_has_one_performer`
through `test_a_load_keeps_the_first_performer_and_lists_the_rest_as_dropped`.

**Learn.** The host owns one `learn.Learn`, built over the live table
whatever devices are listed, and hands it the device registry
(`Learn.devices`). The right-click menu arms a param with what it waits
for (`Learn.arm(pid, want)`); what can be armed is `Learn.wants()`:
`"desk"` (the on-screen desk completes it with no MIDI device at all),
then each open device's `wants` in the device set's order — `"pad"`,
`"hand:left"`, `"hand:right"`, and a new device's role (`"phone"`) —
off devices included; with no registry, `learn.BARE_WANTS`.
`Learn.accepts(source)` is the one question every completer asks; a
desk want completes from any MIDI desk, and the row names which. The
completers:

- **A hand** — `HandsIO._learn` → `Learn.learn_source`: the axis that
  moved, by name, with a pinch held as its gate. A non-modulatable target
  is refused in words. If another performer owns the target the pair is
  parked in `Learn.pending` for the Replace / Keep prompt and nothing is
  written. A landed learn takes the axis's other rows first: one axis,
  one param (`tests/learn/test_one_axis_one_param.py::test_a_learned_axis_drives_one_param`).
- **A desk control** — `Learn.learn_control(source, profile)`, the one
  road onto the desk, called by `MidiIO._learned` with the message and by
  `ui_desk.click` with the control clicked. It binds a **patch-layer**
  row (`Bindings.bind(b, write=False)`), replacing whatever patch-layer
  row was on that control, pushes one undo step and bumps
  `redraw_serial`. On an invariant control or with the global layer up it
  is refused (`learn.blocked`) and **stays armed**. In the adapter an
  invariant control is never a candidate: its message is dispatched as
  usual through an armed learn
  (`tests/devices/test_desk_learn.py::test_invariant_controls_shift_and_tap_do_their_job_under_a_learn`).
  A desk learn never prompts: a desk row is a scene-setter.
- **Click a control, then a param.** With nothing armed, a click on the
  on-screen desk is `Learn.pick(source)`; the next click on a param's
  widget is `Learn.map_picked(pid, profile)` = `arm(pid, "desk")` +
  `learn_control` — the same road.
- **A pad button, or an OSC hit** — `gamepad.learn_from` (or
  `OscDevice.learn`) → `Learn.learn_pad_button`: a meta row in
  `meta.desk`, written at once; a stick, a trigger or an OSC axis →
  `Learn.learn_source`, a route in the loaded patch.
- **A sink port** — not armed at all: the menu's **Learn sink ▸** pick
  is `Learn.learn_sink(pid, port)`, a meta controller sink row written to
  `meta.desk` at once, never a performer and never a prompt
  (`tests/learn/test_pad_and_sink_rows.py::test_learn_sink_sends_a_param_on_a_port_as_a_meta_row_at_once`).

Every desk, hand and stick learn lands in the **loaded patch**: the table changes, the
loadable patch's dirty dot lights (`LoadedPatch.signature`), and no file is written
until a save. **Unbind** is `Learn.unbind(ids, *, desk=True,
routes=True)`: the loaded patch's desk rows and every route on the param
and its real param, as one undo step; a meta row is never removed.
`learn.bound(table, ids)` is what both Unbind and the menu's lines ask.

**The Replace / Keep prompt.** `ui_routing.modal` is drawn first in
`Panel.draw`, on every page, reading whichever question is up (a held
learn, or a panel add / enable / retarget that raised `Owned`).
*Replace* → `replace_owner`; *Keep* → the table is untouched. While a
question is up, the hands learn nothing more
(`tests/panel/test_replace_keep_modal.py::test_replace_swaps_the_owner_through_the_table_and_keep_leaves_it`).
The same modal draws the engine's open questions (a spawn's conflicts, a
device's removal): `ui_routing.engine_question` reads the open one of a kind
off the panel's client (`PanelClient.questions`), `answer_question` answers
it with ``answer`` (queued as every command is, `PanelClient.ask`: the sheet
stays drawn until the engine closes the question, and a second click while
this panel's answer is on its way sends nothing, `ui_routing.answering`), and
`on_answer` keeps what the asking page does once its own question is
answered (its words on the head; a spawn's nodes in hand), run when the
answer's reply is heard. Two clients that answer one question are answered
once: the first answer to land closes it, the other is refused in words. A dropped cable reaches ``spawn``'s
``into`` as its two ends (`ui_graph.cable_ends`).

### 3.6 Chaining, not stacking

Layers come from the graph, never from two rows on one param. Every LFO
knob (`lfo.N.shape/rate/sync/depth/phase`) and every macro (`macro.1–8`)
is an ordinary, ownable, persistent param:

```text
hand:right.y ──position──▶ lfo.1.depth     lfo:0 ──push──▶ shape.1.bright
lane:0 ──push──▶ macro.2     hand:left.y ──position──▶ acid.1.mix   × macro.2's depth subscriber
```

A macro acts only through its **subscribers** (`routing.Macro`, `Sub`;
`Bindings.macros`, `set_macros`; one at a time through the table's macro
doors, `set_macro_label`, `add_sub`, `set_sub` and `remove_sub`, each
moving `macros_serial` so the router re-lands the base subscribers). A
selected macro node's side panel edits all of it (`ui_macro.py`):

- a **base** subscriber `{"base": id, "from": a, "to": b}` sets that
  param's base to `a + m · (b − a)` whenever the macro's *base* or the
  range moves
  (`Router.follow_macros`, frame step 3). It names a persisted,
  non-alias **performance** param; any other is dropped with a note
  (`routing.base_refusal`;
  `tests/routing/test_meta_boundary.py::test_macro_subscribers_on_a_meta_param_are_dropped_with_a_note`).
- a **depth** subscriber `{"depth": {"source", "target"}, "from", "to"}`
  multiplies that route's depth (§3.4 step 3).

**Ranges are params.** Each subscriber's `from` / `to` is four params,
`macro.<k>.s<n>.lo|hi|center|width` (group `macro.range`,
`persist=False`: the macros' document holds them, and undo and the dirty
dot read it), which the router declares (`Router._sync_ranges`) as
subscribers come and go. `n` numbers a subscriber within its macro and is
written (`id`) only where its place does not give it, so a row onto a
range stays on it. A range is held by its ends or, with `"window": true`,
by its centre and width: the pair held is the modulatable one, both write
the same two numbers, and a window keeps its width and stops its centre
where an end would pass a limit (`Sub._span`). A lane on a base
subscriber's range writes no base: the target takes, as an offset, what
the range now says less what it is set to say (`Router._push_ranges`); a
lane on a depth subscriber's is read with the route's depth.
`modgraph` has a `range` edge from each routed range to what it moves
(`tests/routing/test_macros.py::test_a_lane_on_a_range_rides_its_param_and_writes_no_base`).

So a performer that owns a macro moves only its depth subscribers; the
base subscribers follow the knob, the panel or a restore
(`tests/routing/test_macros.py::test_a_performer_on_a_macro_moves_only_its_depth_subscribers_the_same_frame`).
Two macros on one param: the later id wins. The subscribers and the
macros' values belong to the loaded patch; `meta.desk` never holds
them. Since plan 28 the chain lands **the same frame**: an LFO owning
another's depth, a macro scaling a push and a modulated `scale` are read
after they land (§2).

**Modifiers** (plan 28 N1; `modifiers.py`, `Bindings.modifiers`) are the
other way to chain: a value node between sources and a route —
`curve`, `scale`, `smooth`, `combine` (two inputs: the explicit way to
combine two performers, since a param still has one), `threshold` (a
trigger lane, also a gate), `delay` (last frame's input; the one place
a loop may close), `keys` (a pitch lane in, `tone@<id>:pitch`; out, the value
set for that key of the octave, crossing over to the next key's along a
slide by its `blend`, held or let fall between notes, and scaled by the
note's loudness while its `loudness` is on (`modifiers.loudness`: the `level`
lane beside its input); a jump is smoothed
by each route's own feel, or a `smooth`, never by the modifier). Each reads one or two lanes and publishes `mod:<n>`,
which a route sources like any lane, so the Router, Learn, the referee
and the source combos need no other path. Its params `mod.<n>.<p>` are ordinary
patch params (group `mod`), ownable like an LFO's knobs. They
live in the loaded patch (`loadable.MODIFIERS_KEY`), never in
`meta.desk`; a patch may carry them
(§3.11, with the graph region they sit in). A modifier whose input
is not live is dormant: its lane reads NaN and a route on it lets go
(`tests/routing/test_modifiers.py::test_a_modifier_publishes_its_lane_and_routes_on_it_let_go_when_an_input_drops`,
`::test_modifiers_live_in_the_patch_and_never_in_bindings_json`).

### 3.7 Where a controller's value goes

| You move… | It becomes… | Writes |
|---|---|---|
| a panel widget | `Param.set_position` / `set` / `toggle` | base |
| a key with a row (`B`, `⇧B`, `F`, `M`, …) | `Router.keys` → a controller's command (`routing.move`) | base |
| `1`–`9`, `0`, `-`, `=`, `H`, `[`, `]` | the panel's own key rows (`ui_nav.keys`: the factory's, `ui_nav.factory`, unless a row of `navigation.json` is on the key, which stands in its place, switched off when its `enabled` is false; a key the file adds acts the same way) → `ui.tab.<n>`, `ui.tab.prev`, `ui.tab.next` → `ui_switcher.pick` / `step`: the side pane shows the n-th section of the tab row's order (`ui_switcher.order`, the ellipsis's sections after the row's), or the one before or after the one up, round the end; `H` → `ui.panel` | `Panel.page`, `Panel.open`; `]` → `ui.side`, GRAPH's side pane shut or open (`Panel.side_open`, kept for this Mac as `graph.side_open` in the panel's settings), and `[` → `ui.rail`, its controls rail (`Panel.rail_open`, `graph.rail_open`): the panel's state, no param |
| the APC40's DEVICE ON/OFF, DETAIL VIEW | the engine's `pressed` event → the panel's own rows (`ui_nav.frame`: the factory's unless a row of `navigation.json` is on the button on a layer it hears) → `ui.panel`, `ui.cheatsheet`; the LED through the API's `light` | the panel's state, no param |
| `Tab` | the panel's own key row (`ui_nav.keys`) → `ui.deck.other` → `ui_decks.deck_for` → `ui_graph.go_deck`: the client's `point`, the panel on the other deck from the next frame (`ui.deck.on_air` and `ui.deck.off_air` are targets too, on no key); read while a text field is typed into too (`surface.keys.THROUGH`), though not in a menu's search, and no stop on imgui's Tab walk, which the panel turns off for every item (`Panel.draw`: `no_tab_stop`) | which deck the panel shows; nothing on air |
| `⌘K`, `⌘P` | the panel's own key rows (`ui_nav.keys`, `key:SUPER+K` and `key:SUPER+P`, so each chord is settled with the bare key's engine row and `navigation.json` can move it) → `ui.command` / `ui.command.patches` → `ui_command.toggle`: the command palette up from the next frame drawn, on everything or on the patches; again, down. The loop gives the panel's window the keyboard as it opens (`ui_command.asked`), so a chord pressed in a render window opens a field that can be typed into. imgui sees the same press the loop does, so the palette reads no closing key in the frame it opens, and a chord still held when it closes is no new press (`ui_keys.Reader`). While it is up its field has the keyboard, so no key row hears anything, Tab among them (the `keys` message's `menu`), and the palette reads its own keys from imgui | whether the palette is up; nothing in the engine until a row is run |
| `R`, F1–F8, ⇧F1–F8 | key rows (`routing.LOOP_KEY_ROWS`): `shape.1.reset`, `preset.load.k` → `MetaState.load_slot`, `preset.save.k` → `MetaState.save_slot`. Only the first `params.F_KEYS` = 8 slots have keys | base (a trigger) |
| ⌘Z / Ctrl+Z, with ⇧ | key rows → `edit.undo` / `edit.redo` → `undo.undo()` / `undo.redo()`, unless the stack is latched (row 753) | the bases and table parts that differ |
| Home, or the APC40's OVERDUB | `preset.home` → `MetaState.home`: the meta controller's `startup` loadable patch loads (`meta.startup` in this Mac's store; nothing on the panel sets it) | a loadable patch load |
| ⌘R, ⌘[ / ⌘], ↑ / ↓ | loop code (`app.LOOP_KEYS`): restart, the side pane's view history (`ui.PageHistory` of (page, node) views, `ui.view_of` / `ui.go_view`), `_ride_depth` on `view.depth4` | ↑ / ↓: base, relative |
| mouse drag / wheel, a pad stick or trigger | `Mouse.poll`; the pad device's steering job (`gamepad.steer`, in `PadDevice.act`) → `nudge` commands | base, relative |
| a pad button or hat | `Router.pad` → a controller's command (`routing.move`) | base |
| a finger on a Sony pad's touchpad, a tilt or a shake (plan 42) | `touch:` / `motion:` → its performer row → `Router.modulate`; a `tap` or `shake` row onto a trigger param fires it on the rising edge | offset |
| an APC40 knob or fader | the row of the layer that is up, or the invariant row → `Param.set_norm` (a fader after soft pickup; a knob caught at the ring just sent, `apc40.RING_REBASES_KNOB`, hand check 31); smoothed by `desk.slew` | base |
| an APC40 button | the rows its press went to — the release goes there too | base |
| a second MIDI desk's knob or button | its own rows (`cc@<role>:…`), on its own layer (the patch layer: it has no SHIFT) | base |
| an OSC fader / an OSC button | `<role>:<name>` → its performer row → `Router.modulate` / its rows (`OscDevice._fire`) | offset / base |
| SHIFT | the invariant row → `desk.shift`: flips the table's layer; every ring and LED redrawn, a control the layer does not map dark | the table's layer |
| the MASTER fader / the crossfader | invariant rows → `output.dim`, the master dim (CC 0 black — hand check 55), and `output.xfade`, the two decks' fade; meta settings, never saved: a launch starts at full, on deck 1 | base of a meta setting |
| a bank pad (clip rows 1, 4, 5) or a bank button | invariant `set` rows → `preset.select = k` → `MetaState.load_slot(k)` (`apc40.BANK_PADS`: 24 slots, `library.SLOTS`). Lights by `routing.led_level`: loaded, filled, empty | a loadable patch load |
| a hold on an empty bank pad | its invariant `preset.select` row, held → `Param.held` → `MetaState.save_into(k)`: a new loadable patch named from the loaded one (`library.next_name`), into that slot; a filled slot is never written | files, not params; no undo step |
| a row Learn put on `preset.list.next` / `prev` (no factory row since 2026-11-04, row 723) | → `MetaState.walk` → `Library.next` / `prev` on the presets: the library's list (`Library.list`: every loadable patch by name, re-read each step so a new save is in it), wrapping. The APC40's QUANT (`preset.next`) walks the bank's filled slots instead (`MetaState.cycle`) | a loadable patch load |
| a macro's knob | its base → `Router.follow_macros` → each base subscriber's base | base |
| an analyzer band, a hand axis, a pinch, a DAW lane, an LFO | `lane@<id>:` / `hand:` / `ext:` / `lfo:` → its performer row → `Router.modulate` | offset (a pinch may instead gate a row) |
| right-click → Learn hand / Learn desk / click-then-map | `Learn` (§3.5) | the loaded patch's table |
| right-click → Learn pad | `gamepad.learn_from` → `Door.land_button`, a `complete` command (a button: the meta controller's `meta.desk`, written at once) or `Door.land_lane` (a stick or trigger: a route in the loaded patch) | the table |
| right-click → Learn pad on a Sony pad (plan 42) | `gamepad.learn_from`: the touchpad click, the back and Fn buttons as button rows; a finger dragged along x or y, a pinch, a twist, a tap, a tilt from where the pad was held when the learn was armed, or a shake as a route (`gamepad._learn_extra`) | the table |
| right-click → Learn sink ▸ `<role>:<channel>` | `Learn.learn_sink`: a sink row; the sink device sends the param's effective value after `reg.apply` | `meta.desk` (no param) |
| a sink row onto a pad's port, `<role>:0`–`8` (plan 42) | `PadDevice.send` → `devices.pad_effects` → `Pad.send_effects` → the hid reader, written only when it changed | the pad's light bar, lights, rumble, triggers (no param) |
| right-click → Unbind | `Learn.unbind` | the loaded patch's table |
| a route-row edit | the table in place: the loaded patch, its dirty dot | the table |
| a modifier (the GRAPH page's modifier editor) | its node in the pass → its `mod:<n>` lane → the route sourcing it → `Router.modulate` | offset; the modifier itself is the loaded patch's table |
| a cable dragged on the GRAPH page | `graphview.Edit` → the table's own calls (`Bindings.add` / `move_route` / `remove`, a Learn, a macro subscriber, a modifier input) or, for an image cable, a new `graph` section read back and landed (`GraphSection.land`) | the loaded patch's table or graph (a pad setter: `meta.desk`) |
| a loadable patch | `LoadedPatch.load`: every performance base in one `Library.restore`, then the modifiers (`Bindings.set_modifiers`, their params declared), `Bindings.set_routes`, `set_desk`, `set_macros`, the GRAPH page's `layout`, the base subscribers landed (`Router.follow_macros(force=True)`); shared meta params never | bases and the loadable patch's table |
| a module preset, or the meta controller's values at launch | `Library.restore` (the meta controller's: its shared meta part) | base |
| **a picture node dropped on a picture cable**, or a cable's **insert ▸** (GRAPH, 2026-11-01: any kind, not only an effect) | `ui_graph.onto_plan` (what the drag lights is what the drop does) → `put_onto` → `Edit.place_node` (a free node, or one lifted with ⌘: out of its place, its chain closed over it, onto the cable by `graphview.INSERT_PORTS`; a composite or a switch asks its inlet first, a channel takes the cable over) or `insert_node` → `Edit.insert_node` (a new node made and spliced): a new `graph` section read back and landed | the loaded patch's graph, one undo step |
| a cable's **starters ▸ feedback**, or a picture node's **add feedback after** (GRAPH, wave 0 E1, 2026-11-02) | `ui_graph.add_starter("feedback", cable)` / `ui_graph.add_feedback_after` (the cable out of the node, `graphview.picture_feeds` off the spec's wires; several, a submenu) → `Edit.starter("feedback", cable)` → `graphview._feedback_starter`: a new composite (over) onto the cable by the insert table's splice (`_onto`), `composite → delay.<n>.image`, `delay → fade.image`, `fade → composite.<n>.under`, landed; then the fade on at level `FEEDBACK_LEVEL` (0.75) in the same step (`_set_after_landing`); the three laid left to right from the menu's point, or under the node's box (`ui_graph.node_below`; `Edit.placed`, `chain_layout`). From the picker, a scene feeding several picture ports is refused in words | the loaded patch's graph and the fade's values, one undo step |
| **spawn…** a patch, or a patch put on a cable by its **insert ▸ patches…** (GRAPH, plan 40) | `ui_graph.spawn` → the control API's ``spawn`` (`Surface._spawn`, queued, its reply heard at the panel's next frame, `PanelClient.ask`) → `graphview.spawn_plan` (`patches.spawn`) → the engine's spawn question if any (`questions.spawn_question`, drawn by `ui_routing.modal`, answered with ``answer`` and its `sides`) → `graphview.land_spawn` → `Edit.spawn` / `Edit.splice`: the section through `gs.land`, `bank.add`, `add_modifier`, `lib.restore`, `Bindings.add` / `replace_owner`, `bind(write=False)`, `set_macros`, the group (§3.11) | the loaded patch's graph, table, values and `groups`, one undo step; no file |
| **delete** on an interface or an analyzer node (GRAPH: the node's menu, Delete / ⌫) | `ui_graph.remove_devices` → the control API's ``drop`` on each `device:<role>` (`Surface._removal`, the `panel` role's, queued, `PanelClient.ask`) → `graphview.device_removal` (the roles: an interface and the analyzers whose `source` is its role, or the one analyzer; and how many live rows of the loaded patch read a removed analyzer's `lane@<role>:` lanes, as source or gate; several nodes deleted together, or asked while a question is open, are one question, the open one withdrawn) → the engine's removal question (`questions.removal_question`: the devices, `graphview.resting_words`, Remove / Cancel), drawn by `ui_routing.modal` from the engine's open questions (`removal_sheet` / `settle_removal`) and answered with ``answer`` by any panel → `graphview.unlist_devices`: `DeviceSet.remove_many` once (the roles worked out again at that moment, so an analyzer that arrived since the sheet is not orphaned), then `DeviceRegistry.relist` | the meta controller's analyzers on this Mac (`meta.analyzers`, saved by itself); no patch file and no row is touched: a row on a removed analyzer's lanes rests and wakes when the role is listed again. Not an undo step, so the sheet is the safety |
| **a row of the add menu** (GRAPH) | the row's own door (`add_modifier`, `add_voice`, `add_render`, `add_starter`: the control API's `add_node` through `ui_graph._add_node`, its start the menu's point in layout units; `spawn` …), its place the menu's `ui_graph.InHand` point → `pick_up`: the new nodes follow the pointer by `st["carry"]` (`_carry`, read by `_place` and `_laid`), nothing saved; a click on the canvas → `put_down` (each place into this panel's own layout over the map the node lives in, as a drag's drop writes it) → `drop_plan` on what `onto_plan` lit, the splice a second undo step | the add's own, then the panel's own layout (no undo step), then the splice's |
| **wire as saved**, and its take-over chip (GRAPH side pane, wave 3 P3) | `ui_graph.wire_as_saved` → `Edit.wire_as_saved`. The chip: `ui_graph.take_over_plan` → `Edit.take_over_of` → a `graphview.TakeOver` (its words by `graphview.port_said`), pressed through `ui_graph.take_over` → `Edit.wire_taking_over`. Both land through `Edit._saved_pins`. | One undo step; only the chip cuts; its source stays on the canvas, not re-wired. |
| **group N nodes** / **ungroup** / **delete group** (GRAPH's right-click; Delete on a selected group is the same), `+` / `−` on a group | `Edit.group` / `ungroup` / `delete_group` / `set_open` | the loadable patch's `groups` only for group, ungroup and open; delete group also removes each member as `remove_node` does (the chain closed over each), still one undo step |

### 3.8 The meta controller's rows (`meta.desk`)

The rows are the meta table's: `routing.MetaTable` holds
the meta controller's rows, their store's doors (`load`, `to_json`, `write`, the
backup, the old migrations) and the meta controller's own state — the layer latch
per role (`desk.shift`), the slew, the pad's feel, the device registry's
facts (`Sources.follow` writes them there) — and each deck's
`routing.Bindings` holds those rows by reference beside its own (routes,
the patch layer, macros, modifiers), one list for the adapters, the
referee and `dispatch`; a meta row learned on one deck is every
deck's.

`meta.desk` in this Mac's store (`routing.DeskPlace`, `routing.DESK`), schema `routing.SCHEMA`
(`hyperspace.bindings/18`), holds the **meta controller's controls** only — never
a row that moves the panel, which are the panel's own (`<home>/navigation.json`,
`ui_nav`): the keys, the pad, OSC hit rows, the invariant and global-layer MIDI rows,
and the sink rows (with `"sinks_seeded"`, the roles whose
`send` list has been translated). Its top-level `"profile"` says which
MIDI profile its unqualified rows were written for; the desk detected with
that profile owns them (`DeviceRegistry.midi_roles`). Performer
rows, patch-layer rows, macros, modifiers and values are the loaded
loadable patch's and are never written there (`routing.is_meta_row`;
`tests/routing/test_bindings_file.py::test_the_desk_holds_only_the_meta_controllers_rows_one_per_line`).
Learn pad (a pad button or an OSC hit) and Learn sink add meta rows,
and the receiving node's pane switches and removes sink rows, each writing
`meta.desk` at once; the other meta rows are edited by hand in `machine.json`, with the app closed. The
factory meta table is exported to `hyperspace/bindings.default.json`
(`python -m hyperspace.routing`;
`tests/routing/test_factory_table.py::test_bindings_default_json_is_the_factory_table`).

On load (`Bindings.load`) the app reads a `hyperspace.bindings/18` document of
the meta controller's rows and nothing else (`routing.refusal`): an older
schema, a file an earlier build wrote (it holds `pad_layout`), a loadable
patch's part (a performer or patch-layer row, `macros`, `values`), a row
latching a held-only param or scaled by anything but a shared meta param,
or one that won't parse is refused in words on the SYSTEM page
(`Bindings.said`), the table is the factory's, and `MetaTable.refused`
keeps every write of that session off the store
(`tests/routing/test_bindings_file.py::test_anything_but_a_current_table_is_refused_in_words_and_left_untouched`).
A table read is given, in memory, the factory
rows whose control nothing on it uses (`routing.seed_factory`,
`Binding.overlaps`: the APC40's `APC_NEW_ROWS`, a reserved control's row,
the factory keys); the load never writes the store, the next edit does.
`tools/migrate_library.py` lifts an older table (`tools/migration/bindings.py`: the op renames, the
file's own depths along the effect tapers once its rows are read into
today's ops and before any factory row is seeded, the desk's layers, today's words, the route scales, the factory rows that
moved and the pad layouts, a loadable patch's part dropped; a `/16` table read
as it is; then every row on the panel's navigation moved into the panel's
table and the retired `/` cheat-sheet row dropped, `lift`; the panel's
`navigation.json` is written with that table's differences from the factory's
alone, `ui_nav.differences`: a moved row that is not a factory row, and, switched
off, a factory row the older table had taken out or whose key a row of the
engine's holds; no file where there are none), after a copy of each file
beside itself (`<file>.bak-v<schema>`, never over an existing copy), and checks
what it writes is a fixed point of the app's reader
(`tests/routing/test_old_bindings_lifted.py`, `tests/routing/test_navigation_lifted.py`).

### 3.8a Listening tags and named inputs

A route names a source by address, so it holds only where that analyzer is.
A **listening tag** (`listening.Tag`, in `Bindings.tags`) names a kind of
source instead, `audio`, `audio:bass`, `tempo:beat`, and is the patch's:
saved in it as `listens`, carried by its groups, undone on its deck. What
each **named input** is on this Mac is the meta controller's
(`listening.Inputs`, `lib.meta_state.inputs`), one list every deck's table
reads through `MetaTable.inputs`: an input fills itself from the analyzer the
desk controls (`audio.AudioEngine.controls`, the band nearest its centre), or
reads the source a person pointed it at.

`Bindings.matches` joins the two by a fixed rule (`listening.match`), and
`Bindings.heard` makes each match a performer row that `Router.performers`
runs beside the table's. A heard row is derived: never in `Bindings.bindings`,
`routes()` or a file. It is kept from frame to frame, so its follower is, and
a depth edit writes the row in place. It is left out while any route of the
patch names its param, on or off (one performer per param, §3.5). The tag
keeps its place in the deal, so pinning one moves no other.

The inputs that fill themselves are settled per deck by `Bindings.rematch`,
which a load (`LoadedPatch.load_doc`, by `match_load`) and the ``rematch`` verb call; a cable
that drops, or a load on the other deck, moves nothing. What is settled is a
band, not its index (`listening.Place`): it is followed as bands are added,
moved and removed, and while it is gone the nearest by ear stands in. A load's
undo step holds what was settled before it (`State.matched`), and a copy to the
deck off air starts from what the deck on air has (`deck._carry`); a rematch is
no step. A deck that has found no analyzer takes the first that comes. The verbs and the read are
`surface/listens.py`'s; GRAPH draws a match as a cable of kind
`graphmodel.LISTEN`, dashed.

A tag may name an analyzer by its label, `audio:bass@Kick`
(`listening.parts`, `Tag.at`): it gets that analyzer's band nearest the input
(`Inputs.fill_named`), and the input's own source on a Mac with no analyzer of
that name. It is settled with the others, or as the tag is made where its
analyzer is there by then.

**The ribbon** (`ui_ribbon.py`) is one row under the page, along the window's bottom edge:
each analyzer's six inputs, the clock's two, the LFOs, and the connected
controllers. It reads `Surface.automators` once a frame, which also says what
moves each param (`driven`: a named input, a modulator or a player), the word
`ui_ribbon.COLOURS` colours a param's dot, its bar and its cable by. A cell let
go on a param sends ``drive``: the tag, or the route from an LFO, in place of
the param's routes and tag, one step, no question. A controller let go on a
param arms a learn only it completes (`learnspec.ONLY`); on a node,
``enter_node_mode``. While something is held the page is dimmed as for a picked
desk control (`Panel._picking`), and the params say they are under the pointer
through `Panel._ctx_pick`, GRAPH's rows and nodes through
`ui_graph._ribbon_over`. Of two
analyzers of one name a tag by name is the first's, so a band of the later one
is dropped as its lane, a route.

**The tray** (`ui_tray.py`) is a window over the page's bottom right corner,
opened by the arrow at the ribbon's end: a card per connected controller, or
one controller's picture, which its chip opens too. The pictures are the
diagrams' own drawing (`ui_desk._draw`, `ui_pad._draw`) and, for a hands
tracker, a bar per axis. Of the desks, the first MIDI role's APC40 has one and
so does a DDJ-FLX4 (`ddjflx4.LAYOUT`, its cells the tray's own drawing, what
each drives read through `Surface.desk_device`); another shows its name to drag. A pad other than the one
`Surface.pad` reads is drawn at rest. Each control is a `ui_ribbon.Held` of the
ribbon's one drag. A desk control or a pad button lands by ``bind``
(`Learn.bind`: the row, the undo step and the refusals of a learn that heard
it), a continuous axis by ``drive``. While anything is held the tray takes no
input, so what lies under it can be dropped on. A controller dropped on a param
opens its picture until that learn is over, and a click on a control there
completes it.

### 3.9 Tempo, the LFOs, the envelopes and the sequencer

`tempo.Clock` is one free-running clock; `tick(now)` once a frame makes
every call agree on the time. `tap()` sets the BPM and **never moves the
downbeat**; `lfo.trigger` (`⇧B`, the APC40's METRONOME) sets the downbeat
to now and restarts every LFO in a division mode at phase 0 together; Hz
LFOs are untouched. **Tempo is the meta controller's**: one clock for
both decks (`Deck.build` refuses another, `Router._clock_from`), its
`tempo.*` params shared meta params, and a patch load, a new patch, a deck
switch or a crossfade never moves its tempo, downbeat or nudge
(`tests/modulators/test_tempo_clock.py::test_a_tap_changes_a_synced_lfos_rate_not_its_place`,
`tests/library/test_what_a_load_replaces.py::test_tempo_is_one_clock_no_patch_load_or_deck_switch_moves`).
The LFOs and the sequencer only read it. Its **meter** (`tempo.meter`,
`tempo.METERS`) sets the bar: `beats_per_bar` beats, a beat being one tap
whatever its note value, and `groups` / `accents` saying how the bar is felt
(6/8 as 3+3). `Clock.bar`, the LFOs' bar divisions (`lfo.BARS`) and the
sequencer's spans are that many beats; a new meter moves no beat
(`tests/modulators/test_tempo_clock.py::test_a_new_meter_cuts_the_bar_anew_and_moves_no_beat`).
Its controls (`ui_tempo.block`: the tap pad with the tempo, the beat light
and the bar on it; + / −, the meter and **one** down its rail) sit at the
right of GRAPH's head, the last of its cards
(`ui_graph._head`, `head_cards`; at their left the recorder's block, `ui_record.block`, and left of that the decks', `ui_decks.block`; each on a card of its own, `ui_graph._card`, one height, a border and a lifted ground apart from the next), drawn whatever the side pane shows
(`tests/panel/test_tempo_block.py`); the tempo node (`group:tempo`) holds
`tempo.*` and `lfo.trigger` (`graphview.ON_GROUP`) and shows the block,
the bpm slider and nudge − / + when selected (`ui_tempo.view`). `lfo.trigger` keeps its id
(bindings, the APC's map and ⇧B name it) and is registered per deck, since
it also restarts that deck's synced LFOs.

**Linked to Rekordbox** (`rekordboxlink.py`). The link row under the tempo
block (`ui_tempo.link_row`) puts a `rekordboxlink.Session` on the clock
(`Clock.link`, `rekordboxlink.connect`) and takes it off again
(`disconnect`). What it follows is the source `rekordbox:0`, the program
`rekordboxsource`, which reads Rekordbox's window, and only while a clock is
linked. The program says the tempo and the beat every `TOLD_S` and the
channel says when that was, so the beat is carried on from there; one
`STALE_US` old is followed no longer. Rekordbox on a paired Mac is a source
like this one's (`rekordbox:0@<computer>`): the one followed stays so while a
deck of it plays, else the first that one plays on.

The program is three leaves and a loop, and the engine's process imports none
of them. `rbscreen` walks the accessibility tree and finds each deck's fields
by Rekordbox's tooltips and tree order (read only: no AX action or value
set). `rbgrid` finds a track by title in a temporary copy of `master.db` (the
ANLZ files by path where that cannot be read), parses its beatgrid and fits
the playhead to the changes of the 0.1 s elapsed text. `rekordboxfollow`
runs a thread that reads every deck each `SLOW_S` and the followed deck's
elapsed time at `FAST_HZ`, and keeps the last answer for `poll`: the deck's
BPM, and the beat under the fitted playhead, or None where there is no grid
or no good fit, which leaves the clock's phase alone. It follows the deck it
already follows while that plays, else the first that does. Reading needs a
Mac and Accessibility permission; without either the row says so.
`tools/rekordbox_ax_spike.py` measures the same reader and fit on a Mac.

Each `Clock.tick` polls the link and, while it answers, `Clock.follow`
takes its BPM (`set_bpm`, so nothing jumps) and, where the beat is known,
moves the downbeat under half a beat so the clock's beat less its nudge has
the deck's phase. The whole beats stay the clock's: the trigger still places
bar 1 and lands on the deck's nearest beat, the nudge offsets the grid from the DJ's beat, a
tap or typed tempo holds one frame, and a BPM past `BPM_LO`–`BPM_HI` is
clamped and its phase not followed. A follow is no trigger (`epoch` is
unmoved). Silent, the clock runs free at the last tempo and phase. The
link is no param: it is not saved, learned or undone
(`tests/modulators/test_linked_clock.py`,
`tests/modulators/test_rekordbox_link.py`,
`tests/modulators/test_rekordbox_follow.py`,
`tests/panel/test_tempo_block.py`).

**Following a DAW** (`tempo.Daw`). The plugin reads the host's playhead each
audio block and sends it beside its lanes on the ingest socket, as
``"transport"`` (`tempo.Daw.hear` has the form), stamped with the machine's
monotonic clock, which both processes read. The server takes it from a
``plugin`` session alone, keeps the newest in its own `Daw`, and each frame
`Surface.follow_daw` puts that on every deck's clock (`Clock.daw`). While no
link is on the clock, it takes the DAW's tempo and meter, and while the DAW
plays, its beat and bar. A reading 2 s old, or from a session that ended, is
none, and the clock runs free. The plugin's "Send tempo" switch, on unless the
project says otherwise, stops it sending.

`lfo.LFOs` is a modulator bank (`modbank.Bank`, plan 31): **a new patch
has none** (`LFOs.FRESH`; `LoadedPatch.new` and the default patch write
`"lfos": []`), and a file with no `"lfos"` key has LFO 1–4 (`DEFAULT`), as
every patch saved before had. Up to 16, each added from GRAPH's picker or
removed by a stable id that never
compacts (with LFO 2 removed, LFO 3 is still `lfo:2`; the gap's lane is
NaN, so a route left on it is dormant). Membership is the loadable patch's
(`"lfos"`, written only when not `[1, 2, 3, 4]`) and undo's. An LFO's
editor is its node's selection view: the where line and the two-cycle
scope (`ui_lfo.view`) above its knob rows. Each has `shape`, `rate`, `sync` (Hz or a bar division),
`depth`, `phase`, `reset`. Output `u = 0.5 + 0.5 · depth · wave`, rest
0.5. Each LFO steps inside `Router.modulate`, at its own node of the
patch (`LFOs.step_one`, after `LFOs.begin` and `publish`; plan 28), so it
reads its knobs from its own fields **after** every performer on them has
landed this frame (§2); every LFO is a node, so each steps once a frame
whether or not a cable touches it
(`tests/modulators/test_bank_stepping.py::test_an_lfo_owning_another_lfos_depth_changes_its_output_the_same_frame`).
A reset that arrives before its LFO's node this frame lands at phase 0
on that step; one that arrives after its LFO has stepped (`LFO.at`), or a
trigger after the step, lands at exactly phase 0 at the start of the
next step.

**Envelopes** (`envelope.py`, plan 31) are the second bank, `env:<n-1>`,
params `env.<n>.*`: AHDSR voices (`mode` gate · one-shot, the times log
1 ms – 8 s in seconds or beats, one `curve`, `retrig` legato · reset,
`amount`, `velocity`), resting at 0. They are event-driven: `fire(at=…)`
and `release(at=…)` queue an event stamped with its time, and the voice's
step walks the stage boundaries and the events up to the frame's t, so a
fire stamped between two frames renders exactly; a fire with no stamp
(the panel, `Registry.apply`) lands at the next step's t, at level 0
(the LFO rule). Envelopes 1–5 always exist — the sequencer's lanes fire
them — and extras come and go to 16. `fire` and `gate` feed the voice's
node, so a route onto `env.<n>.fire` starts the note this frame.

**The step sequencer** (`sequencer.py`) is five lanes of sixteen cells,
each step a toggle param `seq.<l>.<s>`, over a span of ½–4 bars. The span
sets a step's note value (`PER_QUARTER`: 16ths at ½ bar … halves at 4
bars) and holds as many steps as fit the clock's meter (`columns`: eight
in 4/4, six at 1 bar of 3/4, seven of 7/8, twelve of 12/8); the pattern is
`length`, never past the span (`pattern`). The panel's grid is that many
cells across; the APC page shows eight columns at a time, ◀ / ▶ the first
or second eight (`seq_page.COLS_PARAM`)
(`tests/modulators/test_sequencer_grid.py::test_every_meter_and_span_fits_the_grid_in_whole_steps`). Its
position is the clock's, never integrated —
`s(t) = (clock.beat(t) + shift) · steps_per_beat` — so it cannot drift
from the synced LFOs. Each frame, after every bank's `begin` and before
the plan, it fires every step crossed since the last frame at that step's
exact clock time (tempo's `beat` inverted), odd steps `swing` late, into
the lane's envelope (`seq.<l>.env`, lane l → envelope l by default) with
a gate of `seq.gate` of a step, and pulses the lane's `seq:` trigger
lane. A stall fires only the current step; a backward nudge fires nothing
twice. **`Clock.trigger` bumps `clock.epoch`** and a new epoch fires step
0 that frame at the trigger time, so the global trigger puts the grid on
the one with the LFOs; `seq.trigger` restarts the grid alone. `seq.run`
gates firing only and is never saved; the pattern is the loadable patch's
(`tests/modulators/test_sequencer_transport.py`).

**Lights** (`lights/`). Lighting is split in three. What the lights do is
params: the group `light` is the patch's (a patch colour, and four light
groups each with a brightness, a strobe, and the patch's colour or its own),
`rig.master` and `rig.blackout` the room's (`lights.params`). What is wired is
this Mac's: the `lights` namespace of `machine.json`, links by name, each one
universe on sACN, Art-Net or a USB DMX adapter, out with its fixtures (a
layout of channel letters, an address, a group) or in (`lights.spec`,
`lights.rig`). Changing protocol or venue changes the rig and never a patch.
The protocols run in a program of their own (`lights.source`), a client of the
control API, which the engine starts while a rig exists
(`sourcewatch.LightsWatch`). Out, it watches the params on the fast feed, so it
sees their effective values, and renders and sends each universe. In, each
link is a client named `dmx` with the link as its instance, so its first 32
channels are the lanes `control:dmx-<link>.<channel>` that routes and Learn
read. The panel's Lights section writes the rig file itself
(`ui_lights`), and reads each link's state from `lights.status.json`.

### 3.10 What the model does not promise

Behaviour the code has today that the model does not guard:

- `Router.modulate` checks no ownership at run time (§3.2).
- A loop's cut cable keeps its row enabled in the table: the route row's
  checkbox reads on while only the note says it is off (§2).
- A `hand:<i>` row still reads by index, so one saved by number re-points
  on a meta controller that reorders `dofs`; and the table compares sources as
  strings, so a depth subscriber written for `hand:7` does not scale a row
  on `hand:right.y`.
- A loadable patch saved after a module-preset load moved a param that a macro's
  base subscriber sets does not round-trip it: the reload lands the
  subscriber's value.
- Undo does not take back: a band added, removed or moved; a tap or a
  typed BPM (the `tempo` group is `undo.EXCLUDED_GROUPS`); the bank (a pad
  change is the meta controller's, saved by itself); a save, a rename or a delete
  (the trash is their net); an edit in
  the `undo.ABSORB_FRAMES` frames after a restore; the turn a loadable patch load
  set from its `spin` (the phases are no base).
- A loadable patch's spin is the pair the shape is drawn at and each
  compound layer's own: a load draws what was saved, but the phases read
  back off the whole turn (`geometry.pose_angles`), not as they were.
- Knob smoothing infers a glide's ownership by reading the norm back, not
  from a write counter; a loadable patch load drops a patch param's glide
  without landing it; an uncaught fader's pickup can catch on a value a
  glide is passing through.
- A hand Learn reads "centred" from the axis's `bipolar` flag while a push
  centres on its rest; the two can be set apart on the HANDS page. The
  interaction box is off during a calibration sweep, and the confidence
  floor has no hysteresis.
- A desk learn armed with the global layer up swallows every
  non-invariant control until SHIFT is unlatched or the learn cancelled.
- An `abs` knob learned onto `preset.select` spreads over all twenty-four
  slots and can rest on an empty one (audit R14).
- `routing.is_continuous` is open-ended: a typo'd scheme in a loadable patch
  route is a dormant performer, not a refused row. A hand-written
  `cc@<owner>:…` (the owning desk named) dispatches as that desk's but is
  a different control from its unqualified twin to `Binding.overlaps`.

### 3.11 Patches and groups

The reusable fragment of a look: a **patch**
carries a region of the graph and every row inside it, with its edge.

**The file.** `<library>/patches/<slug>.json`, `hyperspace.patch/18` (an older one the tool lifts), a
document kind of `library.Library` (`PATCHES`, `read_patch`, `save_patch`)
that is listed, renamed and trashed like a loadable patch, but **spawned,
never loaded**. Its keys are the loadable patch's own — `nodes`, `wires`,
`values`, `modifiers`, `routes`, `desk`, `macros`, `lfos`, `envs`,
`layout` — with the patch's own ids, the lowest as if it were alone
(`acid`, `mod.1`, `lfo.1`, envelopes from `env.6`, a macro keeping its
number), its layout relative to its own origin; plus `ports`, the picture,
geometry or mask cables that crossed the edge, each with its type and
`was` (an inlet's source, an outlet's port: `{"id": "in", "type":
"image", "to": "acid.image", "was": "scene"}`); and `analyzers`, the
group's meta members (below). A patch is shared through the library like
every other, so a group is how state reaches another Mac.

**The boundary rule** (`patches.read`, classified at read, not stored
twice). A route or desk row whose source is not one of the patch's own
lanes (`mod:` / `lfo:` / `env:` of an id it holds, a macro it holds) is a
**control row**, kept verbatim — a knob, a hand axis, a band is the absolute
address it is. Everything that reaches the host loadable patch's graph is a
**host port**, kept as its type and the name it was on: the `ports`, and,
derived from the rows, a member lane onto a host param, a host lane onto a
member, a member macro's base subscriber on a host param, a modifier input
read from a host lane. A patch holds any render node a loadable patch file
holds (`patches.MAY_HOLD`, the scene, shape, pattern and cameras among
them), with modifiers, voices and macros; the outputs and the sequencer are
refused in words. It never carries a host param's value (D5). `patches.select` is the
one classifier, shared by `lift`, GRAPH's **Group** and the group node's
pins. `patches.py` is a leaf over the pure pieces: it imports `graph`'s
names, `routing`'s `Binding` and scheme split, `modifiers`, `modbank`,
`lfo` and `envelope` (no app module directly; an AST test holds it).

**The lift** (`patches.lift(spec, table, values, layout, ids) → (doc,
refused)`, pure): the members renamed to the lowest ids with every
reference, the layout rebased, every crossing cable classified. The app's
half is `Edit.save_patch` over `LoadedPatch.parts()`; it writes the one file.

**The spawn** (`patches.spawn(doc, host, at) → Landing`, pure, with
`patches.Host.of(spec, table, banks, held)`): the rename map by the
host's rules (`acid` → `acid.2` by the instance rule, `mod.<next>`, the
banks' next voices, a free macro or a note), the rewritten nodes, wires,
values, modifiers, routes, desk rows and subscribers, the group, the
notes, the wants, and every **conflict** with the host: a desk control a
host patch-layer row overlaps (`Binding.overlaps`), a `hand:` / `axis:`
source a host route already sends to another param, a route onto a param
another performer owns (`Bindings.owner`). It lands only the patch's own
wires: a host port is an **open pin**, never attached by itself (D2).
`Edit.spawn` lands it **through the doors, in load order, as one undo
step** (one `_step` before the first write): the section re-read with the
patch's nodes and wires and landed (`gs.land`, so their params exist),
`bank.add` per voice, `add_modifier`, `lib.restore(values)`,
`Bindings.add` or `replace_owner` per route, `bind(write=False)` per desk
row, `set_macros`, the group and its layout at the drop point. No file is
written; the loadable patch's dirty dot lights. `Edit.splice` does the same and
replaces one picture cable with the patch's inlet and outlet; `Edit.wire_as_saved`
lands a spawned group's `was` cables where the node exists and the port is
free; `Edit.wire_taking_over` is the explicit chip that also cuts what feeds an
outlet's taken port, named on the chip (wave 3 P3).

**The conflict sheet** (D3, D9). With conflicts, the engine asks the
spawn's question (`questions.spawn_question`, its rows in words in its
`detail`) and lands nothing; `ui_routing.modal` draws it as one sheet, ahead of a
Replace / Keep question, and any panel answers it (``answer``, the panel's
picks per row as its `sides`; the first answer wins): a
row per conflict, each on the patch to start, **keep all existing** /
**take all** (control rows only), a device row per group device
(below), the patch's wants, **Spawn** / **Cancel**. The sheet opens for device
rows alone too. While it is up
`Learn.hold` refuses every learn. A row the loadable patch keeps is not added; it
is stored in the group's `kept_by_host` with its words and said on the node
("K1 kept by the loadable patch").

**A group's older `devices` key** still lands, as the meta controller's
analyzers, before the patch's own rows (`graphview.land_spawn_devices`,
over `patches.device_plan`; DEBT `spawn-device-fields-beyond-an-analyzers`):
a role the device set lacks is taken into the meta controller
(`detected.DeviceSet.hold`; a kind other than an analyzer is detection's,
so only its role is taken), and one it holds set up the same is left alone.
An analyzer held and set up differently in `taps`, `source` or `name` is a
device row on the same sheet, **here** / **the group's**, here to start;
**take all** and **keep all existing** do not touch it. Choosing the
group's calls `detected.DeviceSet.update` with the group's values of the
fields that differ. Other entries are untouched.

**The group's meta members** (`groupmeta`): a group's `analyzers`, beside
its look members, are the meta controller's, never a deck's. This is how a
group carries the use of a device, and it is the form to write by hand:

```json
"analyzers": {
  "kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]], "name": "kick",
           "tuning": {"gain": 0.9, "layout": {"bands": [...]}, "0.atk": 0.2}},
  "vox":  {"source": "blackhole-16ch", "taps": [[9, 0.5], [10, 0.5]]}
}
```

- **id**: a role, lower case words joined by dashes, never a bare number.
  **Ids are the contract with patches**: a row names an analyzer's lanes by
  its id (`lane@kick:2`), so a group always lands the same ids and every
  patch whose rows name them is live again.
- **`source`**: the role detection gives an audio input on every Mac: a
  catalog model's (`blackhole-16ch`), else, for any interface the catalog
  has no record of, the slug of its name (`scarlett-18i20-usb`,
  `devicecatalog.role_of`), or one of the engine's own sources
  (`groupmeta.ENGINE_SOURCES`: `mic`, `file`, `mix`, `audio`); never a Mac's
  own name for its interface. No catalog record is needed for a group to
  work on an interface: a record adds a name and an input count to check
  taps against.
- **`taps`**: `[channel, gain]` pairs, the channel 1-based, within the
  model's inputs where the catalog knows them, the gain 0 to 1; several are
  summed to mono.
- **`name`**: what GRAPH calls it. **`tuning`**: what `band.<id>.<key>`
  holds (`gain`, `dyn`, `trim`, `<band>.<key>`, `layout` a band layout
  object).

`groupmeta.refusals` checks it at a spawn, and
`tools/group_check.py <file>` checks a file with no device plugged in.

- **Spawn** (`graphview.land_spawn_meta`, a step on the meta controller's
  stack, linked to the deck's, `undo.link_newest`) puts each analyzer in
  `MetaState.analyzers` under its id (`groupmeta.land`), its tuning as its
  values (held until its device opens), and records the group by its patch
  name in `MetaState.meta_groups` (`meta.groups`).
- **Respawn replaces**: an id the meta controller has is replaced by the
  group's definition and tuning, without asking, and said; the group
  spawned last owns it.
- **GRAPH draws each of the meta controller's groups** as a node of the
  meta section (`graphmodel.META_GROUP`, ``metagroup:<patch>``), whatever
  patch is loaded; its menu has **Delete group** and **Update patch**.
- **Delete group** takes its members out of the meta controller
  (`groupmeta.remove`; the rows on their lanes rest), and with the loaded
  patch's group of that patch, its look members too: a step on each stack,
  one step across both (`undo.link_newest`: undoing or redoing either takes
  the other).
- **Update patch** writes the members as they run, tuning included
  (`groupmeta.members_doc`), with the loaded patch's group of that patch if
  there is one, else into the file's `analyzers` alone, the rest of the
  file as it was.

The registry lists the analyzers and, for each source no device is listed
as and the engine doesn't run itself, an `audio-in` by its role (`groupmeta.entries`, through
`detected.DeviceSet`), which opens the input whose role it is
(`devices.find_role`) and waits ("waiting for <role>") while none is
plugged in.

**The group** (D4, D7). A loadable patch's `groups` (after `layout`, `/8`):
`{"id": "group.1", "name", "patch"?, "nodes": [canvas ids], "open"}`.
It is a fold of the canvas and a list in the file, **never a node of the
renderer**: `graph.build_graph`, the signature and the goldens see the
flat graph. Folded, its internal cables are not drawn — the one sanctioned
exception to "no hidden edges" (plan 36), the owner's — and every crossing
cable is re-ended at one of its pins; `+` opens it in place. Group,
Ungroup, open / fold, rename, a drag of the group, a member leaving are each
one undo step through the marks (`library.Marks` carries `groups` and
`group_high`). A group's number is never reused within a loadable patch's life
(row 563): `LoadedPatch.group_high` is the one authority for the next number —
the file's highest at the load, raised by every list assigned, carried by
the marks so an undone load keeps it. Membership is eager: a member
deleted leaves its group's list in the same operation, by a hook on each
mechanism that changes what the loadable patch holds — `GraphSection.on_land`, the
table's `Bindings.on_modifiers` (every `set_modifiers`), each bank's
`Bank.on_change` — all pointed at `LoadedPatch.settle_groups`, so any road
(GRAPH's delete, a route row's ×, the sequencer page's ×, a spawn, a
restore) settles alike and a draw or a save never finds a dead member to
filter (`live_groups` stays as the save's guard). Every step that removes
a node pushes with the marks, so its undo puts a member back in its group;
a refused load puts the loaded patch's groups and floor back with the rest.

**What the loadable patch wants, and the arrival** (P4). `devices.wants(table,
registry)` lists, per device role, the rows of the loaded patch (enabled
performer routes, patch-layer desk rows, modifier inputs) that the role
would feed, with its state — connected, lost, off, or not on this Mac —
and the rows in words (`routing.row_words`: "K1", "right hand y"). The
role is a row's `@role`, else the first MIDI role, else the scheme's
primary, else the first listed publisher, else `devices.SCHEME_ROLE`
(moved here from `graphview`). It is shown on a group's status line, as
**N devices missing** among the top bar's standing warnings, and on SYSTEM;
`ui_graph.panel_wants` asks it once a frame. `DeviceRegistry.poll`
compares each device's status with last frame's and, on a change, tells
the listeners once and calls `said(role, before, after)`, which app.py
points at `lib.say(devices.arrival(…))`: "apc40 connected — n controls
live". An error on an open device is no change. The bindings themselves
were always dormant and waiting (§3.3); the MIDI relight is unchanged.

---

## 4. Module shapes

One row per module or package: what it is for, the names you would grep
for, and the rule it keeps with the test that holds it. The module's
docstring has the rest.

| Module | For | Names | Rule (held by) |
|---|---|---|---|
| `params.py` | the registry: ids, base vs effective, the once-a-frame `apply()` | `Param` (`follow`, plan 64: the object moved by its owner — a fractal's re-root — the base moving with it once, held or not), `Registry` (`missing`: the ids of a list no param has), `Kind`, `Widget` (`Param.widget`, set by `Registry.continuous(widget=)`: how the panel draws a continuous param where the place may choose, a slider unless it says knob; presentation only, in no file and read by no write), `build_registry`, `PATCH_GROUPS` / `SHARED_META_GROUPS`, `F_KEYS`, `pan_world`, `declare_nodes`, `NODE_PARAMS`, `NodeParams`, `node_store`, `node_ids`, `node_of_param`, `is_node_param`, `declare_keys`, `key_ids` (the id rule's params over the node-state store, §3.1; a cloud's look and pose, its pose by the shape's own helper `_turn_params`; an instancing node's copies, `_instances_params`, `INSTANCES_KEYS`), `is_instance_id` (a hands node past the first), `declare_channels`, `is_media_id`, `declare_scenes`, `is_eye_id`, `EYE_KEYS` (plan 92 phase 2: a scene past the first's eye, `eye.<n>.fov` / `.distance` / `.yaw` / `.pitch`; the first's `eye.fov`, `eye.distance` the view's, no orbit), `retaper_depths` (a document's depths onto the effects' retapered params read as they were; `UNITS` marks a saved one) | never imports an adapter; every persisted group is performance or meta controller (`tests/registry/test_flags_and_layers.py::test_every_param_of_the_app_is_in_exactly_one_layer`); `Kind` keeps its identity across a reload (`tests/host/test_hot_reload.py::test_an_enum_keeps_its_identity_across_a_reload`) |
| `motion.py` | the envelope followers the analyzer is made of, and a damped spring, for any signal; a spring set by perceptual duration and bounce (Apple's model), exactly a frequency and a damping ratio (`spring_hz`, `spring_feel`, the named `SPRINGS`); what a feel does to a jump (`response`, `settle`) | `pole`, `follow`, `spring`, `Motion`, `Follower`, `response`, `settle`, `spring_hz`, `SPRINGS`, `DEFAULT_ROUTE_FEEL` (the feel a new route is made with) | the chain still matches the frozen oracle (`tests/audio/test_reference_parity.py`); the spring is exact at any dt; a response is what a Follower stepping frame by frame lands on; a spring file written as hz / damp reads as the same spring (`tests/routing/test_motion.py`) |
| `tapers.py` | position ↔ value for every fader | `Taper`, `exp_zero`, `exp_pure`, `exp_time`, `lin_t`, `lin_db`, `count`, `exp_signed` (the effects' speed: a hard zero in the middle, exponential either side), `exp_amount` (an amount's zero-safe log: off at 0, then its octaves) | exact round trip on every detent (`tests/panel/test_widgets_write_the_base.py::test_every_taper_round_trips_a_fader_position`, `tests/registry/test_tapers.py`); a leaf of the standard library, the panel's to import (`PURE`) |
| `routing.py` | the table, the file, the referee, the desk's layers, the macros, the modifiers, the modulation pass in dependency order, the banks and the sequencer stepped in it | `Binding` (`is_played`: a row the base chase commits), `Bindings` (`modifiers`, `set_modifiers`, `set_modifier_input`; the listening tags: `tags`, `set_tags`, `rematch`, `match_load`, `match_as`, `matched`, `set_matched`, `input_sources`, `matches`, `heard`, `listener`), `Router` (`modgraph`, `build_modgraph`, `modgraph_notes`, `use_lfos`, `use_bank`, `bank`, `use_sequencer`, `modulate`, `felt_now`, `felt_lanes`), `BANKS`, `BUILTIN_LANES`, `declare_modifiers`, `Macro` / `Sub`, `Owned`, `act`, `referee`, `register_desk`, `led_level`, `LOOP_KEY_ROWS`, `refusal`, `seed_factory`, `flight_rows` (the twin-stick rows that fly a camera) | §3.3–§3.8; imports nothing above it (`tests/routing/test_import_walls.py`); `tests/routing/test_factory_table.py`, `tests/devices/test_desk_dispatch.py`, `tests/routing/test_macros.py`, `tests/devices/test_hands_rows.py` |
| `listening.py` | a listening tag, the named inputs and the fixed rule that matches one to the other (§3.8a) | `Tag`, `Input`, `INPUTS`, `DEAL`, `choices`, `words`, `read`, `with_tag`, `without`, `deal`, `fill`, `Inputs` (`put`, `point`, `fill`, `places`, `pointed`), `Place`, `Matched`, `Match`, `match`, `renamed`, `KEY` | a leaf but for `bands`, `modspec`, `motion` and `writes`: no table, registry or audio engine (`tests/routing/test_listening.py`) |
| `patches.py` | a patch as data (§3.11): the file's refusals, its fragment and boundary, the lift out of a loaded patch, the spawn's landing into another, the one boundary classifier GRAPH's groups share; its `analyzers` (the meta members, `groupmeta`) carried on the landing; a group's older `devices` key read as analyzers, each landed once by role (`DEVICES`, `device_plan`, DEBT `spawn-device-fields-beyond-an-analyzers`) | `DEVICES`, `device_plan` → `DevicePlan`, `device_role`, `check`, `read` → `Patch`, `lift`, `Host` (`of`), `spawn` → `Landing` (`bins`, `full`), `Conflict`, `select`, `crossing`, `side`, `ONE_OWNER`, `SCHEMA`, `MEDIA` | pure: `lift` and `spawn` write nothing; a leaf over the pure pieces (`graph`'s names, `routing`'s `Binding` and scheme split, `modifiers`, `modbank`, `lfo`, `envelope`; no app module imported directly: `tests/library/test_layering.py::test_patches_is_a_leaf`); `spawn` lands only the patch's own wires and only its members' values (`tests/library/test_layering.py`) |
| `modgraph.py` | the modulation graph as data and the order it runs in (plan 28 N0; named `patch.py` until plan 40, D1) | `ModNode`, `ModEdge`, `ModGraph`, `KINDS`, `PORTS`, `LFO_KNOBS`, `ENV_KNOBS`, `ordering`, `order`, `cycles`, `RENDER_VALUE` | a leaf (`tests/routing/test_import_walls.py::test_each_leaf_imports_only_its_allowed_neighbours`); dependencies first, ties in insertion order, no loop but through a delay (`tests/routing/test_modulation_graph.py`) |
| `tones.py` | which note one instrument plays: YIN's pitch over the last 40 ms, and a tracker that holds a note through vibrato and starts one once 30 ms of frames agree | `NoteTracker` (`step`, `rest`, `lanes`, `floor`), `pitch`, `window`, `LANES`, `REST`, `NOTE_TOP` | a leaf of the audio stack: numpy and the standard library (`tests/audio/test_import_boundary.py`); one note at a time |
| `modifiers.py` | the seven modifier kinds as pure steps (plan 28 N1) | `Modifier`, `KINDS`, `PARAMS`, `INPUTS`, `OUT`, `ModState`, `step`, `smooth_motion`, `next_id`, `param_id` | imports only `motion`, `tapers` and `routespec`; the Router declares their params (`routing.declare_modifiers`) and steps them; never in `meta.desk` (`tests/routing/test_modifiers.py`) |
| `learn.py` | arming, completing and refusing a Learn; pick-then-map; a sink pick; Unbind | `row_for`, `whole_circle` (a hand's room lane: `position`, depth 1, no feel; plan 51), `Learn` (`arm`, `wants`, `accepts`, `learn_control`, `learn_source`, `learn_pad_button`, `learn_sink`, `sinks`, `pick`, `map_picked`, `unbind`, `pending`, `last`, `devices`), `BARE_WANTS`, `blocked`, `bound`, `centred_target`, `pad_trigger`, `PUSH_DEPTH`, `LANE_DEPTH` | nothing completes a learn its `want` does not name; a refused desk learn stays armed; a non-modulatable target is refused for a hand; no learn writes a file (`tests/learn/test_route_table.py`) |
| `deck.py` | the deck (plan 44 D1): today's per-deck singletons in one bundle, built in `app.main`'s order | `Deck` (`reg`, `view`, `table`, `router`, `lfos`, `envs`, `seq`, `clock`, `presets`, `graph`, `learn`, `undo`, `marks`, `renderer`, `hold`), `Deck.build`, `Deck.targets`, `DeckHooksMade`, `DiveFrame` (what an undo step holds beside the camera: the dive's framing and life, row 1018); `library.DeckLibrary` and `DeckMetaState` are a deck's views of the one library and meta controller; `MetaController` (plan 44 D5a: the two decks and a `Pointer` per holder; `point`, `point_panel`, `on_air`, `off_air`; `device_undo`), `KEYS`, `MOUSE`; `DeviceStacks` (an undo stack per analyzer device), `DEVICE_GROUPS`, `NoRows`, `LayoutMarks` | one construction order for `app.main` and the headless `tests/support/undo.boot`: the meta controller's objects built between its lines are hooks (`hands`, `outputs`, `panel`, `devices`, `table`) called at their old places, so the registry's order is unmoved; the meta controller's own wiring (the library's band hooks, `control.library`) is the caller's, before `build`; `targets()` lists the deck itself first and the clock it builds; each hook returns its object, threaded by `build` to the hooks after it and recorded on a `DeckHooksMade`; `attach` / `startup` / `install` switch off the process's one-of-a-kind steps for a second deck; a headless deck builds no GL (no renderer, no hold); it changes no behaviour |
| `playlist.py` | the playlist, for a run nobody performs: its file and the playing of one | `Playlist`, `Entry`, `Playing` (`select`, `play`, `stop`, `step`, `tick`, `left`, `edit`, `remove`, `set_dwell`, `add`), `read`, `save`, `register`, `LEAD_S`, and in `library` `PLAYLISTS`, `Library.save_playlist` | the meta controller's and an operator's verb: imports only `library`, and reaches the decks by the arguments it is given; a load through the deck off air's `LoadedPatch.load`, a fade only through `MetaController.crossfade`; nothing of it lands in a look |
| `ui_browse.py` | choosing a patch to load, the meta controller's (register row 857): **open** on GRAPH's patch card opens the library's `loadable/` folder in the Mac's own file dialog (portable_file_dialogs, as MEDIA's and AUDIO's) and a pick lands on the deck off air by the pads' road (`DeckMetaState.load_named`) | `chip`, `open_patches`, `open_save`, `draw`, `take`, `save_at`, `start_dir`, `is_open` | a pick is mapped to its listed name (`Library.name_at`) — to load, and to replace, so the file written is the one the dialog asked about and its name does not change under a pad — and a file that is no patch of the library is refused in words; with no meta controller (a test's panel) it loads onto the panel's deck (`tests/panel/test_load_and_save_as.py`) |
| `ui_loadable.py` (the patch card's save block, and new) | **The save block** (`save_block`) is a pad and its rail, as the decks', the recorder's and the clock's blocks are (`ui_block`). **The pad is save** (`_save_pad`): SAVE in its corner, the loaded patch's name across its middle, the folder it is in under that, a bar along its foot; a press writes the deck over the patch it was loaded from, the old file to the trash (disabled with nothing loaded; a patch never written has no file to go over, so the pad becomes the name field instead). It is the one thing on the card that lights: while the deck has moved off its patch (`deck_edited`, on the list's poll cadence, asked again as a save lands) its ground takes red, its border, its bar and a dot beside SAVE are red and its other corner says EDITED (NO FILE on a patch never written); for `SAVED_S` after a save lands the corner reads SAVED (`saved_words`). **The rail is the ways to a new file**, none of them over one, three quiet chips in the label face down the pad's right (`_save_rail`): **save as** (`begin_save_as`: the pad becomes a name field holding the name one press of duplicate would give, the rail its two answers, **save** lit and **cancel**; `_name_pad`), **save to** (`ui_browse.open_save`, the dialog in save mode, inside the library's patches folder; lit while it is up) and **duplicate** (one press saves as `preset.save_new` does, ``save_new`` with no name carrying the panel's layout, on the panel's deck, a new patch beside the loaded one). **save as** is the control API's `save_new` (`MetaState.save_named`), never over a file, a refused name opening the field again; **save to** is too where the name is free, and where the dialog asked to replace a file it writes the deck over that patch, its old text to the trash (`Library.save_as`). **new** (a blank patch on the panel's deck, its chain laid out where the canvas is looking) is on the row under the block, between **open** and **playlist**: that row is what puts another patch on the deck, the block what writes this one. The pane strip keeps its own save, as and new, and both read the library read's `unsaved` | `save_block`, `_save_pad`, `_save_rail`, `_name_pad`, `save_deck`, `deck_edited`, `saved_words`; `duplicate`, `save_named`, `begin_save_as`; `new_chip`, `new_w`, `_has_new`; `ui_browse.open_save`, `save_at`, `save_name`, `is_saving`, `is_loading`; `library.MetaState.save_named`, `next_save_name` | duplicate's menu is `preset.save_new`'s, so Learn reaches it; `tests/panel/test_load_and_save_as.py` |
| `ui_playlist.py` | the playlist, the meta controller's (plan 44 D6b; register row 858): a **playlist** chip on GRAPH's patch card, lit while one plays, its hover where it has got to, opening the controls in a popup under it, `WIDTH` wide; its entries a list that scrolls, rows `ROW_H` tall, the entry on air kept in view (plan 83) | `chip`, `popup`, `page`, `where`, `label` | lists the library's folders only with a list open, on the poll's cadence; reads the list and edits it through the panel's client (`PanelClient.playlist`, the playlist's verbs), which land through `Playing`; ⌘Z over the popup takes back nothing (it sets `UNDER` as the section under the mouse) |
| `midi.py` + `apc40.py` + `ddjflx4.py` + `generic.py` | the MIDI adapter, one `MidiIO` per desk with its role and profile, over the source that reads it (`sources.Link`, `midisource.py`): it holds no port and imports no MIDI library, and each of its writes is a command landed as a `controller` (`MidiIO._do`, `Surface.land`) (per-desk layered dispatch, feedback, soft pickup, knob glides, holds), the APC40 profile (the default map, `LAYOUT` of every control, LED colours) and the `generic` profile (plain CC / note / pitch, nothing sent back) | `MidiIO` (`role`, `qualifier`, `link`), `Slew`, `HOLD_S`, `BLINK_S`, `PROFILES`; `apc40.DEFAULT_MAP`, `BANK_PADS`, `SCENE`, `LAYOUT`, `named`; `generic.PORT_MATCH`; `idle_lights.IdleLights`, `AppWatch`, `Light`, `SETS`, `PATTERNS`, `flx4`, `from_entry`, `parse_never` (`DeskSource.idle`: the entry's `idle`, played by the source; its whole-desk patterns are `idle_effects.EFFECTS`, made fresh each time one starts; the lights the engine sets wait while it runs, and it darkens what it drew when it ends) | every write is a base write; a note-off goes where its note-on went; a message a row did not apply (a disabled row, a learn candidate) makes that pickup row pick up again (`MidiIO._passed_over`); a source that goes, or whose port does, lets go of every press it held (`tests/devices/test_desk_glide.py`, `tests/devices/test_desk_pickup_and_fine.py`). Every test runs with no real MIDI port (`tests/conftest.py::_no_real_midi`) |
| `devicecatalog.py` | every supported device type and how a plugged-in unit is recognised: a `Model` per type (its name, the `devices.kinds` class that opens it, its bus, its `match`, its role, an audio interface's inputs, whether its units sit in different places, a unit's default settings), a generic model per bus but USB, so any MIDI port, pad, audio input, camera or display is a device; a `Found` is one unit as its bus reports it (`tools/device_probe.py` prints them). Records: the pads, the APC40, the DDJ-FLX4 (its MIDI port; its sound card is a plain audio input, `audio-ddj-flx4`), BlackHole 16ch, the Xbox 360 Kinect, the Xbox One Kinect (`kinect-one`, kind `kinect2`, the retail sensor and the Kinect for Windows v2 by USB id; the adaptor they sit behind is no device); the Scarlett 18i20, the Volt 276 and the Leap are not supported yet (no probe of them; plugged in, the interfaces are plain audio inputs); `tests/fixtures/devices/found.json` holds real units as the Macs report them | `Model`, `Found`, `MODELS`, `GENERIC`, `BY_ID`, `ROLES`, `CONTROL`, `recognise`, `candidates`, `role_of`, `seat`, `inputs_of`, `slug` | a pure leaf (`tools/panel_reach.py`'s `PURE`); roles unique, every kind one the registry opens, no two specific models match one unit of `tests/fixtures/devices/found.json` (`tests/devices/test_device_catalog.py`) |
| `devicesettings.py` | this Mac's device settings, the `devices` namespace of `machine.json` keyed by role: a unit's settings are its model's `defaults` with this Mac's entry laid over them, only what differs kept; a document kept in a setting read and written as a file is (`Place`: the Leap's calibration, `devices.leap.calibration`); a device entry (detected, the app's own or the meta controller's) with this Mac's settings for its role laid over it, a document never (`over`: the Leap's mode, degrees of freedom and MIDI out are `devices.leap`'s keys; the app's own `control` off with `devices.control.enabled` false) | `settings`, `defaults`, `stored`, `keep`, `over`, `Place`, `LEAP`, `CALIBRATION`, `DOCUMENTS` | a leaf but for `machinestore` and `devicecatalog`; read at an open or an edit, never every frame (`tests/devices/test_device_settings.py`) |
| `deviceentry.py` | a device entry, checked: what the registry opens a device behind (a detected unit's, one of the app's own, or one of the meta controller's), its kind's own keys filled from that kind's defaults, a bad role or kind dropped and a bad value a note; an enabled hands entry's `out` becomes a `hands-daw` `midi-out` sink after it | `checked` (which `detected.DeviceSet.checked` calls), `entry`, `kind_defaults`, `daw`, `KEYS`, `GAMEPAD`, `MIDI`, `BRIDGE`, `MIDI_OUT`, `NDI`, `AUDIO_IN`, `ANALYZER`, `DAW_ROLE`, `JOYSTICKS` | a leaf: the standard library, and `pads.models` and `hands.core`'s defaults where it is asked (`tests/devices/test_device_entries.py`); it lists no device |
| `groupmeta.py` | a group's meta members: its analyzers checked (`refusals`), landed in the meta controller by id with their tuning, replacing what has the id (`land`), taken out with their group (`remove`), written back as they run (`members_doc`), and listed for the registry with the interfaces they listen to (`entries`) | `ANALYZERS`, `refusals`, `definition`, `tuning_values`, `land`, `remove`, `members_doc`, `entries`, `loose_setting` | the meta controller's; the caller pushes the meta step, and `MetaState.mark` carries the analyzers and groups (`tests/graph/test_meta_members.py`) |
| `detected.py` | what is plugged in now, as the registry's entries: each unit whose source is there (`sources.Hub.units`: a MIDI controller, a pad, a Kinect, a Leap), looked at on the main thread, each the catalog's model and role, two of a role seated `<role>-2` (an Xbox One Kinect by its USB serial, read by its program, which `kinect2` opens it by; `SERIAL_KINDS`), a unit seen staying for the run; an Xbox One Kinect's adaptor with no sensor behind it said on SYSTEM (`ADAPTOR_ALONE`, through `DeviceSet.fresh_notes`); an entry is the unit's identity (port, `controller`, `index`, `serial`) over its device settings; `DeviceSet`, the registry's store: the meta controller's own devices (bridge, OSC, MIDI-out, recorded clouds: `MetaState.device_entries`), the app's own (`OWN`: NDI, Syphon, cameras, the control API's server, each on unless this Mac's settings say off), then the detected entries and the meta controller's analyzers with the interfaces they tap; an analyzer edit (`update`, `adopt`, `remove_many`) changes the meta controller's analyzers in place, which it saves, and the next `look` relists | `Detector` (`look`, `take`, `entries`), `DeviceSet`, `DETECTED`, `OWN`, `midi_scan`, `kinect_scan`, `pad_scan`, `hands_scan`, `identity`, `sink_ports` | a unit's role is the catalog's, never stored; the engine asks no bus itself (`tests/devices/test_detected.py`) |
| `displays.py` | one row per display, this Mac's, `devices.displays` in `machine.json`: read before the windows; a display's job by its label; written off the frame by a `metastore.Saver`; `wanted`, what the rows and the connected list say should be open; the `output` namespace's window keys a seed, read once into the rows (`seed_rows`) | `DisplayList`, `wanted`, `seed_rows`, `Running` (its doors for a row's ticks: `shown`, what a tick says, the open window's else the row's; `tick`, the row and the window open there at once) | a device setting of this Mac's: only `app`, `hotplug` and the control API's `surface/displays.py` import it, no patch reaches it, and it stays out of `library.py` (`tests/host/test_display_rows.py`) |
| `surfacelist.py` | every display's surface, this Mac's, `devices.surfaces` in `machine.json`, kept as `displays.py` keeps its rows (a row per display by its memory, each with the `at` it was chosen, a choice always later than the row it replaces; written off the frame by a `metastore.Saver`, a write that fails said and tried again); which display the editor is open on and what that window shows for it (`Editing`: the test card, the handles, a drag's draft, the selected slice, solo: that slice alone with the card; the card's warp grid, the selected slice's, `SurfaceList.card`); every row's surface as the meta controller's undo stack holds it and puts it back, chosen again (`Kept`, `Undo.aside`) | `SurfaceList` (`open`, `get`, `row`, `held`, `landed`, `shown`, `card`, `set`, `put_held`, `look`, `sync`, `close`, `refusal`: always "", the store being this Mac's), `Editing`, `Kept`, `stored`, `KEY` | a device setting of this Mac's: only `app` and the control API (`surface.projection`) reach it, no patch does; `app` hands each window's handoff its display's surface (`_surfaced`) after the publishers took the picture (`tests/host/test_surface_rows.py`, `tests/host/test_surface_editor.py`) |
| `surfaces.py` | a display's surface as data: slices (a `src` quad of the picture onto a `dst` quad of the window, by homography; each named, on or off, its `dst` edge feathered; the list is the draw order, a later slice on top) and masks (polygons that let light through, or black it out inverted), in window fractions from the top-left; the file's row read and written, refusals in words; the homography, the slices that are drawn (`drawn`), a window point back to the picture (`through`, the mouse's road on output 1); a slice's warp (`Grid`: cols × rows control points stored as offsets from where the pin puts them, Catmull-Rom or bilinear; `evaluate`, `lattice`, `resample`, `unbend`, its mesh, `tessellate`); the editor's edits: split, welded and snapped corners, a warp's size and control points | `Surface`, `Slice`, `Mask`, `NONE`, `WHOLE`, `SCHEMA`, `OLDER`, `read`, `row_of`, `homography`, `apply`, `slice_maps`, `drawn`, `through`, `inside`, `quad_refusal`, `mask_refusal`, `moved`, `moved_corners`, `with_slice`, `with_slices`, `with_mask`, `split`, `welded`, `snapped`, `gl_matrix`, `Grid`, `CURVES`, `MAX_CELLS`, `MESH_PER`, `MARK_CORNER`, `MARK_POINT`, `MARK_SELECTED`, `MAX_MARKS` (the editor's handles `outputs` draws), `grid_refusal`, `evaluate`, `lattice`, `bend`, `unbend`, `resample`, `control_points`, `with_points`, `warped`, `tessellate`, `card_grid` | a leaf: numpy and the standard library (`tests/render/test_surfaces.py::test_surfaces_is_a_leaf`) |
| `filework.py` | a whole write (a dot-named temp file, then a rename) and a worker no stalled disk can hold up, for the files the desk's heard log keeps | `put`, `Worker` | no GL, no imgui, nothing of the package |
| `midisource.py` + `apc40wire.py` | the program that reads this computer's MIDI controllers, a process of its own the engine starts (`sourcewatch.py`): each MIDI input is offered as the source `midi:<port>`, and its port is opened when the engine asks. Buttons are kept in order, faders are values, an endless encoder a total, and a CC of a device it does not know a message, so every one arrives; the lights are ports that go out. The device's mode, a power cycle found out, every light sent again and the idle animation are here (`apc40wire`: the APC40's messages) | `DeskSource` (`step`, `listen`, `close`), `offered`, `WIRES`, `main` | imports nothing of the engine's but `channelnative`, `midiports`, `idle_lights` and the devices' leaves; the real program killed with a button down, in `tests/devices/test_midi_source.py`. `tools/local_desk.py` is the same source with no channel between, which the desk tests run over |
| `sources.py` | the sources connected to the engine, by name (`<bus>:<unit>`): `Hub`, filled by the control server once a frame, and a `Link` per source, which a program that ends and starts again takes up. What was said waits in the link until its owner takes it; pictures and sound are read from the intake's shelf, on any thread | `Hub` (`link`, `take`, `units`, `shut`), `Link` (`open`, `met`, `port`, `take`, `set`, `say`, `want`, `picture`, `sound`), `Said` | names no device; imports `channelnative` alone; a `Link` is used by the frame thread and one other |
| `computers.py` + `ui_computers.py` | the other computers paired with this one, and the engine on another that this one is paired with: the secret key (`<machine>/computer.key`, mode 0600), who is let in (the store's `computers` namespace), the code of a pairing and how it goes; SYSTEM's section on them, which sends the panel's `computers` verb | `Computers` (`follow`, `pair`, `stop`, `forget`, `read`), `pair_with`, `engine`, `leave`, `own_keys`, `PORT`, `PAIR_PORT`, `CODE_S`; `ui_computers.section` | listens only while one is paired, and for a pairing only while its code is shown (`tests/devices/test_computers.py`; `tools/drive_computers.py` is the whole of it in the real app) |
| `sourcewatch.py` + `sourceprogram.py` | the engine's watch on the programs that read hardware (`PROGRAMS`: MIDI, Kinects, sound inputs, OSC, hands, pads, Link, cameras, NDI), one `panelwatch.Watch` each, but that any end not asked for is a crash and it is never given up; started again when the control server is opened anew (`follow`); with no engine here, `hyperspace sources run` has the same watches follow the engine on another computer (`Afar`); `sourceprogram` is the programs' side: the arguments, where the engine is (`here`, `afar`), and the end with it | `Watches`, `Watch`, `Afar`, `Program`, `PROGRAMS`, `command_for`; `sourceprogram.run`, `Engine` | one program's crash takes no other with it (`tests/devices/test_midi_source.py`, `tests/devices/test_kinect_source.py`, `tests/audio/test_sound_source.py`) |
| `kinectsource.py` + `kinectwire.py` + `kinect2wire.py` + `usbbus.py` | the program that holds this computer's Kinects: each sensor on the USB bus is the source `kinect:<place>` or `kinect2:<serial>`, opened when the engine asks, with the engine's options; its depth, colour and infrared are pictures, its requests are answered in order, its telemetry is said a few times a second. `kinectwire` is the 360 through libfreenect (the streams, a silent one started again, the motor and LED); `kinect2wire` the Xbox One's through `hs_freenect2` (`vendor/freenect2-shim/`, a C ABI over libfreenect2, its depth decoded on this machine by OpenCL or the CPU), its picture resampled into the 360's lens model; libfreenect2's one context is not safe from two threads, so its opens and closes take turns (`CONTEXT`) | `SensorSource`, `offered`, `main`; `kinectwire.Sensor`, `usb_cameras`; `kinect2wire.Sensor`, `PinholeMap`, `pinhole_map`, `resample`, `depth_mm`, `ir_grey`, `shim_paths`, `ABI`, `SHIM_ENV`, `SHIM_DIR`; `usbbus.units`, `serial` | imports nothing of the engine's but `channelnative`, `usbbus` and the Kinects' numbers; each sensor's library is called on its own thread; the real program with a made-up sensor, in `tests/devices/test_kinect_source.py` |
| `kinectlink.py` | a Kinect as the engine has it: what its program says, as the sensor a device's thread opens, reads, asks and closes; a program that ends is an error in words, and the device opens again | `RemoteSensor` (`open`, `opening`, `read`, `apply`, `answers`, `info`, `ir_wanted`, `close`) | on the device's thread alone; holds a picture's memory no longer than a read needs |
| `audiosource.py` | the program that captures this computer's sound inputs through PortAudio: each input is the source `audio:<name>`, with a stream for each listener at the rate and channels it asked for, so an analyzer and a recording hear one input at two rates | `InputSource`, `inputs`, `main` | imports nothing of the engine's but `channelnative`; PortAudio is started again to see a new interface, and only while nothing is captured (DEBT `new-input-while-another-is-heard`; `tests/audio/test_sound_source.py`) |
| `soundin.py` | the sound inputs as the engine hears them: listed, found by name, and opened as a `Capture`, which stands where a source's bus does | `Inputs` (`listed`, `find`, `open`, `open_named`), `Capture` (`ask`, `active`, `drain`, `close`, `begun`, `missed`, `error`), `is_loopback` | imports `channelnative` and `sources`; one capture for each listener and input, asked for again when its source comes back |
| `midiports.py` | the one road for asking the machine which MIDI ports it has: main thread, as often as you like, one real look per `LOOK_S` (audit R15, row 791); an input and an output found by name and opened again when they go (`Ports`), for a desk's source and the bridge | `Ports`, `find_port`, `retry_after`, `port_names(fresh=)` → `PortNames(inputs, outputs, in_why, out_why)` with `.why`; `LOOK_S`, `REFUSED_RETRY_S` | CoreMIDI's refusal of the process's first client is a sentence and never reaches RtMidi, whose answer to it is an abort; only this module lists ports, and an open looks here first (`tests/devices/test_midi_ports.py`) |
| `hands/` | the Ultraleap instrument: twelve shaped axes, presence, eight pinch switches, the dance sources and the grab, the room lanes, the DAW messages (carried out by the `hands-daw` sink; the instrument opens no port), calibration and the interaction box, hand tapes, the HANDS page, the device wrapper | `HandsIO` (`poll`, `outbox`, `carry`, `resync`), `HandSettings`, `Layout`, `Box`, `inside`, `DEFAULTS` (`core.py`); `leapwire.py` (`LeapSource`, Ultraleap's library, `leapsource`'s alone); `frames.py` (a frame as numbers, both ends); `signal.py` (shaping, MIDI encoding); `room.py` (the palm in the room's frame: `Palm`, `angles`, `frame`); `tape.py` (`TapeSource`, `record`); `panel.py` (`page`); `device.py` (`HandsDevice`) | `core.py`, `room.py`, `signal.py`, `tape.py` import nothing from the host; `device.py` and `panel.py` alone know it (`tests/devices/test_import_walls.py`); a hand outside the box is absent for every consumer; the layout is published to the router only on a change (`tests/devices/test_hands_shaping.py`) |
| `modbank.py` | a modulator bank (plan 31): voices by stable 1-based id, never compacted, cap 16; params declared per voice through the kind's `declare`; NaN in a gap; the late-gesture hold | `Bank` (`ids`, `add`, `remove`, `set`, `doc`, `parse`, `next_id`, `can_add`, `bind`, `begin`, `step_one`, `late`, `late_one`, `publish`), `MAX`, `MAX_ID` | a leaf (`tests/modulators/test_boundary.py::test_each_modulator_module_imports_only_its_allowed_leaves`); a route from a removed voice goes dormant, LFO 3 keeps `lfo:2` (`tests/modulators/test_bank_membership.py`) |
| `lfo.py` + `tempo.py` | the LFOs, a bank of up to 16 (none in a new patch, four in a file with no `"lfos"`), and the tap-tempo clock (its `epoch` counts triggers; `link` what it follows) | `LFOs` (a `Bank`: `DEFAULT`, `FRESH`), `LFO`, `declare`, `register`, `N`; `Clock` (`trigger`, `epoch`, `beat`, `follow`, `link`); `pulse`, `Clock.publish` (the `clock:` lanes) | `tempo` imports nothing from the package, `lfo` only `modbank` (`tests/modulators/test_boundary.py`); §3.9 (`tests/modulators/test_lfo_wave.py`, `tests/modulators/test_tempo_clock.py`) |
| `lights/` | stage lighting (§3.9): `spec` (fixtures, links and the levels group looks come to), `rig` (this Mac's links), `params` (the `light.*` and `rig.*` params); `source` and its protocols, the lights program | `spec.levels`, `rig.read`, `rig.write`, `params.register` | `spec` is a pure leaf; the engine imports `spec`, `rig` and `params` alone, never the program or a protocol (`tests/contracts/test_one_way_in.py`) |
| `rekordboxsource.py` + `rekordboxfollow.py` + `rbscreen.py` + `rbgrid.py` + `rekordboxlink.py` | Rekordbox's tempo and beat, read off its window on a Mac (§3.9): `rekordboxfollow` the reader, which the program `rekordboxsource` runs while a clock is linked; it says them as the source `rekordbox:0`, and the channel when that was, on the engine's clock, so `rekordboxlink` carries the beat on to now | `rekordboxlink.Session` (`poll`, `words`, `linked`, `close`), `connect`, `disconnect`; `rekordboxsource.RekordboxSource`; `rekordboxfollow.Follower` (`poll`, `step`, `found`, `words`, `close`) | the reader's modules are leaves (`tests/modulators/test_boundary.py`) that no engine module imports (`tests/contracts/test_one_way_in.py`) |
| `adsr.py` | the curve every stage of an AHDSR envelope travels along, which the envelope runs on and the SEQ page draws | `shape`, `CURVE_POW` | imports nothing, a pure leaf the panel may import (`tools/panel_reach.py` `PURE`, `tests/contracts/test_panel_reach.py::test_every_pure_leaf_imports_only_the_standard_library_and_other_pure_leaves`) |
| `envelope.py` | the envelope generators (plan 31): event-driven AHDSR voices with exact stamped fires, and their bank, `env` — 1–5 always, extras to 16 | `Envelope` (`fire`, `release`, `step`, `set_gate`, `rel`), `Envelopes` (a `Bank`: `fire`, `release`, `LANE_ENVS`), `declare`, `register`, `MODES` | imports only `adsr`, `modbank` and `writes` (`tests/modulators/test_boundary.py`); a sub-frame fire equals the closed form (`tests/modulators/test_envelope_notes.py`) |
| `sequencer.py` | the step sequencer (plan 31): five lanes × up to sixteen steps read off the clock, as many as the span holds in the meter, each crossed step fired at its exact time, the `seq:` trigger lanes | `Sequencer` (`step`, `publish`, `time_of`, `gate_seconds`, `restart`, `playhead`), `Lane`, `register`, `LANES`, `STEPS`, `SPANS` | a leaf (`tests/modulators/test_boundary.py::test_each_modulator_module_imports_only_its_allowed_leaves`); each step fires once at its exact t, a stall no burst, a backward nudge nothing twice (`tests/modulators/test_sequencer_grid.py`) |
| `audio.py` + `analysis.py` + `analyzer.py` + `analyzer_pool.py` + `bands.py` | the analyzer devices' analysis — one `Listener` each, owned by the engine, its taps on one source summed to mono, stepped once a frame after the buses drain, its lanes fed as `lane@<id>` — and this Mac's source buses — an `audio-in` device's every channel (`AudioEngine.attach_bus`; it and the mic are `soundin.Capture`s), the mic's every channel, the file's channels, the mix — each drained once a frame into `AudioEngine.blocks`, and `audio` (`AUDIO_SOURCE`), whichever of mic, file or mix AUDIO runs as one mono channel (the mic's `channel`, the file's channels averaged; a mix whose mixer stopped pushing reads silence); capture or file playback; the FFT, once a frame per source channel a device analyzer taps (`Channel`; a channel silent for a second is skipped); the N-band analyzer whose output is `lanes`, listening to one source mono (the mic's `channel`, the file's channels averaged); every analyzer's bands stepped as one band axis (`analyzer_pool.Pool`, the engine's `pool`; an `Analyzer` stepped alone runs in a pool of its own), each analyzer's state a view into it; `bands.py` is its parts bin | `AudioEngine` (`buses`, `blocks`, `attach_bus`, `detach_bus`, `channel`, `device_channels`, `add_analyzer`, `drop_analyzer`, `listed`, `analyzer`, `analyzers_changed`, `on_analyzers`, `lanes_of`, `channels`, `pool`), `Listener` (`audible`, `mono`), `Channel`, `SILENT_DB`, `SILENT_S`, `id_refusal`, `parse_taps`, `RESERVED_IDS`, `Bus`, `INTERNAL_SOURCES`, `input_devices`, `find_input`, `channel_names`, `Analyser` (`magnitude`, `transform`, `smooth`, `rest`), `to_db`, `Analyzer` (`show_history`, `columns`, `st`), `bandshape` (a leaf: a band's edges and back, `centre_q`, the f and Q ranges, `CURVES`, `weighting`, the most bands `N_MAX`, the soft ceiling's `KNEE` and `CEIL`, which `bands` keeps its names over), `Scratch`, `BandScratch`, `analyzer_pool.Pool`, `VECTOR`, `SEEDS`, `SCRATCH`, `bands.EDITS`, `CEIL` | imports only the stack and `tapers` (`tests/audio/test_import_boundary.py`); the legacy six-band layout follows the frozen oracle within `PARITY_ATOL` (DECISIONS, Audio; `tests/audio/test_reference_parity.py::test_the_legacy_layout_moves_like_the_reference_chain_within_the_parity_tolerance`) |
| `media/mixer.py` | the media mixer (plan 45 V2, V4): every heard channel's video sound summed into one output stream (48 kHz stereo float32), each read by a head slaved to its transport and resampled by its speed | `Mixer` (`feed`, `close`, `line`, `state`, `playing`, `underruns`, `errors`, `_callback`), `Voice`, `BLOCK`, `RETRY_S`, `CEILING`, `HOLD_SPEED`; `Transport.velocity` / `wrap`, `Soundtrack.holds` / `ends_at`, `MediaState._voices`, `Channel.play_audio` / `gain`, `channel.<c>.audio` / `.gain` | **no second time base**: a head is set by the transport (slewed or cut to it each block, stopped when it goes quiet) and read by nothing else (`tests/media/test_sound_follows_the_transport.py`, `tests/media/test_sound_follows_the_transport.py::test_the_callback_starts_at_the_playhead_and_never_moves_the_transport`); once warm the callback allocates nothing a block's size (`test_the_callback_allocates_nothing_once_warm`); nothing opened until a channel's sound is on, the open off the frame thread, the callback never raises (`test_the_stream_opens_when_a_channel_first_asks_for_sound_and_stays_open`, `test_opening_the_stream_never_holds_the_frame_thread`, `test_a_voice_whose_read_raises_is_silence_counted_once`); `sounddevice` imported only at the open; a reload keeps the stream (`test_a_reload_keeps_the_stream_and_reaches_the_new_callback`) |
| `media/shared.py` | the pictures a client in another process on this machine reads from the GPU, by name through the control API (`pictures.share`, the wire's `picture`): `onair`, output 1's picture, riding output 1's view as one more publisher through its tap; the atlases (`ATLASES`) `nodes <deck>` (the thumbnails of the nodes clients named on that deck, `outputs.PreviewTextures`), `effects <deck>`, `thumbs <deck>`, `swatches <deck>` and `patches <deck>`, each of a duck-typed source (`Cells`: `want`, `get`, `mark`, `shade`) asked only while held, at most `CELLS` of its names wanted each frame, those holding a cell first, drawn into one atlas of `GRID` cells of `CELL` texels, a name taking a cell once its source first has its picture, only the cells changed since its last publish drawn, and published only with any, at most `NODES_HZ` a second; an atlas's pages past the first (`atlas_key(…, page)`, `… page <n>`, at most `PAGES`) atlases of their own, each publishing `PAGE_PHASE` of a period after the page before; the whole pictures (`WHOLES`: `wire <deck>`, `channel <deck> <c>`, `backdrop <deck>`, `whole_key`) of a duck-typed source (`Whole`: `want`, `get`, `mark`) asked each frame while held and published when it changed, the answer giving the picture's corners; one publisher per picture whatever the number of clients; a picture published only while a client asked for it in the last `HOLD_S` and not gone (`forget`), its publisher closed and its textures freed after, so a kind nobody holds costs no draw, no copy and no publish | `Shared` (`ask_onair`, `ask_nodes`, `ask_atlas`, `ask_whole`, `ask_graph`, `nothing`, `forget`, `onair`, `frame`, `close`, `server`, `cost_ms`), `Picture`, `NodeCells`, `nodes_key`, `atlas_key`, `whole_key`, `cell_rect`, `cell_answer`, `fitted`, `thumbs_of`, `ONAIR`, `NODES`, `ATLASES`, `WHOLES`, `HOLD_S`, `NODES_HZ`, `CELL`, `GRID`, `CELLS`, `PAGES`, `PAGE_PHASE`, `ATLAS` | made by the app over `publish.SyphonOut` on macOS, over a stand-in elsewhere (`media.remote.engine_shared`), and handed to the surface (`Surface.shared`; with none, `share` refuses); the sources are `surface.pictures`' (`_EffectCells`, `_ThumbCells`, `_SwatchCells`, `_PatchCells`, `_WirePicture`, `_ChannelPicture`, `_PreviewPicture`); the publishers are made by the factory it is handed (a stand-in in tests), on the frame thread with the render context current, never at an ask; `frame` runs after `Renderer.draw_outputs` in `app._draw_render` and leaves the framebuffer, viewport and blending as it found them; what each kind costs the frame, `tools/picture_spike/share_cost.py --kinds` (`tests/media/test_shared_pictures.py`, `tests/panel/test_panel_process_pictures.py`, `tests/surface/test_wire.py`) |
| `media/record.py` | output 1 to a video file: a preset's shape (`reel` 1080×1920, `hd` 1920×1080, both 60 fps H.264, BT.709 limited range, AAC 48 kHz stereo, `.mp4`), a frame of another shape cropped to the centre (`cover`); the frame's slot on the file's grid from the display's rate (`Pace`), so the file is constant frame rate; the picture drawn as NV12 on the GPU (`Nv12Pass`), read through two pixel-pack buffers, handed to the writer thread (`media-record`) in buffers from a fixed pool, dropped when none is free; the writer tries Apple's hardware encoder, then libx264, fills a gap with the frame before, and renames `<name>.mp4.part` once the file is whole; the file is always made on this Mac's disk (`Recorder.work`, `<home>/recording/`) and moved into the recordings folder only when whole, staying where it was made, said, when there is no folder or it cannot be reached; the sound is a source the audio engine has this frame or an input device on its own stream, silence while absent; this Mac's preset and sound in its store's `record` (`load_here`, `save_here`), the recordings folder `record.folder`, with none the library's `recordings/` (`record_folder`) | `Recorder` (`ask`, `take`, `publish`, `hear`, `choose`, `line`, `note`, `close`), `PRESETS`, `Pace`, `Nv12Pass`, `cover`, `audio_choices`, `register` (`record.on`), `record_folder` | a publisher in shape, added to output 1's view by `app._draw_render` only while it records (§ drawing); start and stop on the frame, with the render context current; `av` imported on the writer thread, a device's stream opened on the pool; `publish` never waits on the writer; cold for hot reload (a live writer thread) (`tests/media/test_recording.py`) |
| `geometry.py` | the shapes as vertex, edge and face arrays; whether each is 4D or 3D; scenes of several; the 4D → 3D transform, the shape's world transform and a camera's view-projection (`eye_matrix` of a pose and a field of view); the old 4D → 2D transform as the parity oracle; the volume measures | `SHAPES`, `Shape` (`cells`, `dims`, `family`, `layers`), `Layer`, `geom`, `faces`, `model_points`, `shape_model`, `posed_model` (a pose's scale and position, then the world's offset), `eye_matrix` (a camera at a pose, a field of view), `camera_axes`, `origin_depth`, `camera_px_per_unit` (a camera read by its pose: where it stands and its axes, the world origin's depth before it, px a unit there), `turn_matrix` (plan 93: the shape's turntable as a matrix, a cloud's turn), `eye_project`, `EYE_FOV`, `EYE_DISTANCE`, `PAN_REF_PX`, `project_h`, `project3`, `shape_screen`, `PLANES`, `drawn_angles`, `is_3d`, `rot_matrix`, `view_depth`, `volume_ratio`, `sweep_ratios`, `edge_on_share`, `VOLUME_FLOOR` | the list is append-only and the first 18 shapes' order never changes — the golden traces key on it (`tests/render/test_shapes.py::test_every_shape_is_built_as_it_was_recorded`, `tests/render/test_shapes.py`); a shape draws what it was recorded drawing (`tests/render/test_shapes.py::test_every_shape_is_built_as_it_was_recorded`); a 3D shape sits at w = 0 and only its W angles are dropped, never in place (`::test_a_shape_is_4d_or_3d_and_a_3d_one_sits_at_w_0`, `::test_drawn_angles_drop_the_w_turns_only_for_a_3d_shape`); every 4D shape keeps `VOLUME_FLOOR` through each W plane (`::test_every_4d_shape_clears_the_volume_floor`) |
| `shapestore.py` | every shape's built geometry in one file of this Mac's home, `<home>/shape-cache/shapes.bin`, read at a launch and built, when it is missing, damaged or not this code's, by a process of its own at the lowest priority (`python -m hyperspace.shapestore`), never on a thread of the engine | `start` (what `Deck.build(warm=True)` calls: reads the file, or starts the builder and takes its file when it lands), `Store` (`geom`, `faces`, `triangles`, `uvs`: one shape's parts, read when asked for, each the caller's own), `KEY` / `key_now` (the source of `SOURCES`, Python, numpy, the machine's kind and `FORMAT`), `read`, `write`, `main` (the builder) | sets `geometry.stored`, which `geometry` reads without importing this; what it gives equals what is built to the bit (`tests/render/test_shape_store.py::test_every_shape_reads_back_as_it_is_built`); a file of another key or a damaged one is no store (`::test_a_file_of_another_key_is_not_read`, `::test_a_damaged_file_is_no_store`); a hot reload of any of `SOURCES` drops a store whose key no longer matches (`::test_a_first_launch_builds_the_file_and_a_hot_reload_never_reads_a_stale_one`); a module the shapes come to be built by is added to `SOURCES` |
| `fractal.py` | the self-similar shapes you can zoom into forever (plan 64): a shape named in `FRACTALS` is drawn from geometry made for the frame — walked from the top down, culled to the eye, split until a cell is small on screen — and its view is re-rooted as the zoom grows, so the zoom never runs out | `FRACTALS` (the Sierpinski tetrahedron, the octahedron and icosahedron flakes, the Menger sponge, Cantor dust, the Vicsek cross — the catalog's Fractals family — and three in 4D, the Sierpinski 5-cell, 4D Cantor dust and the 4D Vicsek cross, whose zoom is a scale in 4D before the 4D divide), `Fractal` (its `split`, `far`, `near`, `ink`: how much of a denser fractal is drawn), `build` (a fractal's first levels, what `geometry.geom` holds); with the faces on, `frame` gives every cell's faces too (`tris`, `tri_uv`, `tri_alpha`: each a solid at its own size, so a picture on the faces is there at every scale), `spec_of`, `name_of`, `Dive` (`ShapeState.dive`), `step` (`ShapeState.reroot`, frame step 13′: the cell under the eye where the shape is drawn), `Dive` (`inside`, `shift`, `flown`; `to_json` / `from_json`, the saved dive, row 889; the view's place and turn are the shape's pose: `place` its 4D position, `turn` its spin then orientation, `set_w` its place along w, which no param has; `dive_turn` the space's own turn after the orientation, `ShapeState.dive_turn`; `leave` the dive given up, the coordinates it owns cleared), `wants_inside`, `go_inside`, `go_outside`, `fold_flight`, `drawn_corners` (plan 64, part 2: what a grab holds, outside and inside), `walk` (plan 64: the frame's cells — culled to the eye with the world's offset, split, faded — as a `Walk`, which both paths draw from; `Walk.place` is the oracle `fractal_gl.FRAC_PLACE` is tested against), `frame` / `geometry_of` (the CPU path's geometry, painter sorted: `shapeframe.Fractal`), `instances` (the GPU path's rows: each cell's centre in the view, its radius, its alpha), `turn` | a re-root moves no point in the world (`tests/render/test_fractal_dive.py::test_a_dive_reroots_without_moving_a_point_and_the_zoom_stays_under_z_in`); the zoom stays under `Z_IN` however far in (`::test_a_dive_reroots_without_moving_a_point_and_the_zoom_stays_under_z_in`); all the way out is the whole shape, centred, the path empty (`::test_all_the_way_out_is_the_whole_shape_centred`); any other shape's view is untouched (`::test_a_shape_that_is_no_fractal_is_left_alone`); imports `geometry` only (which imports it back inside `_build_fractal`, at a build); every fractal is in the catalog and the family holds nothing else; the cull reads the world's offset (`tests/render/test_fractal_cells.py::test_the_cull_reads_where_the_fractal_is_drawn`, `::test_the_cull_reads_where_the_fractal_is_drawn`) |
| `shapeframe.py` | plan 64: what the scene pass draws of a shape this frame, one interface for every kind — a fixed shape's cached geometry, a compound shape's layers, a fractal made for the frame, and while a shape node's `morph` switch carries one shape to the next a morph by the node's `morph_mode` (`paramspec.MORPH_MODES`: vertices, the node's `morph.Swarm` drawn by `swarm_frame`, the new shape's edges joined on its particles and the old one's fading on theirs; or points, a cloud of `MORPH_POINTS` points sampled along the old shape's edges, each eased out to its partner on the new one's), as one frame weighted by its `style` (a style with no `f_alpha` weighs every face 1, so a vertices morph into a plain shape makes its faces only when they are drawn); the node's `ShapeState.step_morph` starts it on a change of `form` (a vertices morph retargets the swarm where its particles are, so it is interruptible) and ends it once settled or after `morph_time`, never for a fractal, and a patch load settles it, `settle_morph`, so a loaded shape shows at once) — so `Renderer.draw_shape` asks no shape what it is | `frame` (`Renderer.draw_shape`), `drawn_offset` (the offset composed after the shape: the world's, or inside a fractal its room placement), `provider`, `ShapeFrame` (`g`, `P`, `w4`, `pd`, `cue`, `dens_m`, `zoom_strokes`, `walk`, `faces()`), `Fixed`, `Compound`, `Fractal`, `Morph`, `ease_out`, `swarm_frame` | a pure refactor: every non-fractal shape gets what draw_shape computed before, byte for byte (`tests/render/test_shapes.py::test_the_provider_gives_a_fixed_shape_what_draw_shape_made`); `shape.1.frac_additive` leaves a fixed shape's frame alone (`::test_the_line_order_switch_leaves_a_fixed_shape_alone`); a morph draws as the old shape at its start and the new at its end (`tests/render/test_morph.py`); imports `fractal`, `geometry`, `morph` and `world` only |
| `morph.py` | the vertices morph's particles: `Swarm`, one particle a vertex, each with its identity and place kept across changes of shape; `retarget` hands the new shape's rows to the particles where they are (`match`, a greedy nearest-first matching over one `distances` table, where a row looks again only once its nearest is taken, so a switch between shapes of ~1500 vertices matches in tens of ms), splits a particle off the nearest for a row left over and fades a particle left over into the nearest row; `step` decays each particle's offset from its row exponentially (time constant `morph_time` / 5), the row where the shape is drawn this frame | `Swarm` (`at_rest`, `retarget`, `step`, `settled`), `match`, `distances` (`view.ShapeState.step_morph`, `shapeframe.swarm_frame`) | `tests/render/test_morph.py`: every point reused and the rest split off, the left-over faded, the new edges joined on the particles, a change mid-flight carrying on from where the particles are, the swarm settling into the shape; imports nothing of the package's |
| `ladder.py` | the phases of a zoom that never ends: a dive counted in levels and the turns a level takes by its number below the one the view stands on, each phase kept in a period so nothing grows with time | `carried_step` (the step of the phase a spin that grows with depth needs: read by `FxState.advance` for a `@clock … down …` line) | imports nothing of the package; every level turns at its depth × the spin's rate through the dive passing levels and both phases wrapping (`tests/render/test_nest.py::test_every_level_turns_at_its_depth_times_the_spin_through_every_wrap`) |
| `fractal_gl.py` | plan 64: a fractal's cells on the GPU, in world space — each mesh uploaded once, one instance row a cell, the placement, the view's turn, the 4D divide, the cue and the scene pass's stroke, dot and face rules in the vertex shaders; unsorted, additive (`shape.1.frac_additive`) | `CellDraw` (`Renderer._cells`, made on first use, dropped by `on_reload`), `FRAC_PLACE`, `view_uniforms`, `probe` (the parity probe: transform feedback) | the GPU places every corner where `fractal.Walk.place` does, within float32 (`tests/render/test_fractal_cells.py::test_the_gpu_places_every_corner_where_the_cpu_does`); imports `moderngl`, `fractal` and `geometry` only; render's fragment shaders are handed in, never imported |
| `copystamps.py` | small copies' strokes, drawn from a few drawings of the shape: when the copies of radius `LARGEST` px or less add up to `STROKES_MIN` strokes, the pose's strokes go into an atlas (at each of `LEVELS` sizes, from each of `VIEWS` directions, only those a copy needs) and each small copy is one quad between the two sizes nearest its own. Larger copies, faces, dots, and a field under the threshold are drawn as ever; so is every stroke when strokes are in screen space, the faces are opaque, the window blends its alpha too (`cut_through`), or a small copy's strokes could write depth | `plan` (numpy: which copies, which stamps), `CopyStamps` (`Renderer._stamps`, made on first use, dropped by `on_reload`) | drawn by `Renderer.draw_posed`; imports `moderngl`, `numpy` and `gpu` only (`tests/render/test_small_copies.py`) |
| `patterns.py` | the face patterns' eight inputs and seventeen modes as data: names, meanings, what each input does in each mode | `INPUTS`, `MODES`, `NAMES`, `SCALE` … `SPREAD`, `PATTERN_DEPTH` (the factory routes' depth, `routing` re-exports it), `effect`, `ignores`, `label`, `tip` | imports nothing but the standard library, a pure leaf the panel may import (`tools/panel_reach.py` `PURE`); `params`, `render` and `ui_pattern` read it; `shaders/patterns.glsl`'s accessors and header are held to it, and modes are appended, never inserted (`tests/render/test_face_patterns.py`) |
| `view.py` | `ViewState`, the deck's live look: the node-state store | `ViewState` (`integrate`, `seed_phases`, `nodes`: the node-state store, `selects`), the id rule (`ID_RULE_KINDS`, `node_name`, `node_owner`, `key_state_id`, `KEY_KNOBS`), the per-node states (`ShapeState` — the shape node's form, look, spin, fractal controls, dive and placement, a `world.Pose`: `integrate`, `reroot`, `angles`, `set_angles`, `at`, `placed`; `shape_of`, `SHAPE` —, `PatternState` — the faces pattern node's mode, mix, eight inputs and media layer; `pattern_of`, `PATTERN` —, `SwitchState`, `DelayState`, `ResizeState`, `MatteState`, `CutState`, `HandMaskState`, `BodyMaskState`, `SegmentState`, `KeyState`, `CloudState` — plan 93: a point cloud's look and pose, under the shape's names —, `InstancesState` — an instancing node's copies; `ONE_COPY` —, `CompositeState`), `CameraState` (a camera node's pose and field of view, `aim`; its flight: `fly_mode`, `seed`, `aim_sandbox`, `fly_step`, `SANDBOX`, `SANDBOX_RATE`), `Orbit` (the strategy that writes a camera's pose), `orbit_pose`, `DEFAULT_CAMERA` (what a scene with no camera wired sees through, and a consumer outside any scene when the main output shows none), `RED` | imports `flight`, `geometry`, `fractal`, `writes` and `world`'s `Pose` and quaternion helpers (a crossing named in `tests/contracts/test_walls.py::SURFACE`); no GL, so the registry and tests can hold a view |
| `flight.py` | a flying camera's model: an aircraft's attitude, speed and the unit sphere it cannot leave (free, turn-back band, wall), flown by four rates and two assists | `Flight` (`step`, `pose`, `from_pose`, `axes`, `distance`, `band_depth`), `Controls`, `Envelope` (`ENVELOPE`), `Sphere` (`to_world`, `to_unit`: the one place the unit sandbox meets the world), `look_at` | pure numpy and the standard library, a leaf (`tests/routing/test_import_walls.py::test_each_leaf_imports_only_its_allowed_neighbours`); never leaves the sphere under any controls (`tests/render/test_flight_camera.py`) |
| `sandbox.py` | a flying camera's sandbox: the bounding sphere, with margin, of everything the scenes wired to that camera draw | `fit` (graph, view, world, camera → `flight.Sphere` or None), `members`, `enclose`, `shape_reach`, `MARGIN`, `FLOOR` | pure numpy, no GL; reads the graph the renderer built and the view, writes nothing; called by the host only for a flying camera (`app._fit_sandboxes`) (`tests/render/test_flight_sandbox.py`) |
| `field.py` | the instance field: where each copy goes — the flat layouts, the six 3D lattices, the fit to the screen and its snapped zoom and pan, the painter's order between copies, the cull, and the nest: the whole field drawn again inside itself, level by level, about its centre (`nested`: `levels`, `ratio`, the dive's `depth`) | `field` (per frame: a row of centre, scale, alpha per drawn copy), `nested`, `lattice`, `inst_positions`, `fit_dims`, `NAMES`, `LAYOUTS_3D` (the copies an instancing node's `view.InstancesState` says, about the geometry's placement) | pure numpy and the standard library; no GL, no state but caches; a leaf the panel may import (`PURE`) (`tests/render/test_field_of_copies.py`) |
| `graph.py` | the render graph (§2): node kinds and ports (`IMAGE`, `MASK`, `GEOMETRY`, `VALUE`), evaluation in dependency order, the layers' blends (`BLENDS`: over, add, depth, screen — plan 87; `blend_words`), black is clear on any keyed picture node (plan 87: `GraphSpec.keys`, `Wiring.keys`, `KeyNode`, `_Build._keyed`), the wired frame built from the `Wiring` alone (`build_graph`: only what a wire reaches; each window's ports its own wire else All outputs' by its bus cable, `window_ports`), the effect nodes (plan 90: the look-back retired in H2, a saved one read only by the migration; the dream an effect in H3, an old entry read as it, `legacy_dream`), the hands node, the point-cloud node, the loadable patch's `graph` section, the wiring in words (`graph_words`, `wire_words`, `hands_words`; the old words, placements and the unwired table live in `tools/migration/oldsection.py`: `OldWiring`, `PlacedAt`, `OldHandsAt`) | `Node`, `Graph` (`order`, `evaluate`, `pulled`, `timed`, `timed_in`, `pool`, `dormant`), `Frame`, `Shape`, `Hands`, `PointCloud`, `Instances`, `InstancesAt`, `INSTANCES_TAKES`, `Scene`, `SceneAt` (plan 92 phase 2: `scene.<n>`), `scene_name`, `scene_pin`, `cover_name`, `is_many_port`, `eye_of_frame`, `seen_by`, `set_seen_through`, `shown_scene`, `shown_camera`, `Cover`, `HandsGuide`, `Composite`, `Effect`, `Shown`, `Output` (one port, `image`), `overlays`, `overlay_composites`, `HANDS_GROUP`, `picture_behind`, `hands_words`, `Wiring` (plan 93: `clouds`), `PatternNode`, `SwitchNode`, `Delay`, `DelayWrite` (z⁻¹, plan 34), `ResizeNode` (own size, `Node.own_size`, built by `_Build._make`), `MatteNode`, `MaskPicture`, `CutNode`, `SegmentNode`, `SegmentPin`, `MatteAt`, `CutAt`, `SegmentAt`, `HandMaskNode`, `HandMaskAt`, `hand_polygon` (the hand mask: two hands' thumb and index tips on screen, rows 1210–1214), `BodyMaskNode`, `BodyMaskAt`, `body_polygon` (the body mask: a fitted body's joints on screen, rows 1220–1224), `PointCloud.placement`, `mask_of`, `mask_port`, `segment_pin`, `SEGMENT_PINS`, `PICTURE_INTO_MASK` (plan 39), `DelayAt`, `ResizeAt`, `CloudAt`, `node_name`, `node_number`, `cloud_said` (plan 93), `ChannelAt`, `channel_letter`, `with_channels`, `GraphSpec.channel_letters` (the media channels a patch has), `is_old_cloud_wire` (read only to migrate), `BusCuts`, `BUS_PORTS`, `bus_wire`, `window_ports`, `wire_loops`, `loop_words`, `build_graph`, `graph_key`, `GraphSpec`, `EffectAt`, `CompositeAt`, `SwitchAt`, `Wire`, `wire_error`, `read_graph`, `run_of`, `reaches`, `runs_unfed` (R15's one rule for an effect that runs with nothing wired in: the field generators and plan 80's; the builder, `Effect.generates`, `unfed` and `generators_of` read it), `unfed`, `hungry` (the unfed wired onward: GRAPH's and the FX pane's "fed by nothing", `FED_BY_NOTHING`), `generators_of`, `SINKS`, `RESERVED`, `source_into`, `channel_into`, `graph_words`, `NODE_KINDS`, `PORT_TYPES`, `cloud_roles` | imports the render stack only and names no write (`tests/graph/test_boundaries.py`); a loadable patch's graph it cannot read is a note and is not read — black, nothing filled in (`tests/graph/test_unreadable_sections.py`) |
| `render.py` | the passes the graph's nodes call: face picture, scene (with depth), cover, the hands' lay, composite, outputs, dim; the GPU timer; the patterns' clock and the pattern panel's swatches; the scene's instanced draws (one 3D pass, one vec4 a copy) | `Renderer` (`pose_shape` / `draw_posed` (plan 92 phase 2: the shape's CPU half once a frame, its draw through each scene's eye; `draw_shape` the two), `scene_pass`, `scene_pass_of`, `scene_pass_now`, `eye_now`, `drop_scene_passes` (a pass per scene: `scene`, `cover`, `_pic` … are the current one's), `draw`, `draw_outputs`, `thumbs` (GRAPH's thumbnails, plan 37; the module's `thumb_source` resolves them; an unwired effect's by `unwired_through`, plan 65), `effect_previews` (plan 65), `mask_passes`, `segmenter`, `motion_pair`, `media_now` (plan 39), `_graph_for`, `wiring`, `ghost_of`, `cloud_source`, `lay`, `dim_pass`, `pool_at`, `stats`, `timer`, `gpu_watch` (plan 84: GRAPH's **gpu cost** chip asks a frame at a time; the module's `gpu_made` answers), `now`, `bands`, `_pattern_clock`, `want_swatches`, `swatch`, `pattern_tile`), `PassTimer`, `SceneTarget`, `ScenePass` (a scene's pass, by its name; `Renderer.scene_pass_of`, `scene_pass`, `camera_now`, `shown_camera`), `PosedShape`, `field_px_per_unit` (a fitted field's px a unit through its camera), `DEPTH_ALPHA`, `LAYER_DEPTH_BIAS`, `CELL`, `FaceTarget`, `inst_positions` (re-exported from `field`), `render_offscreen` | imports no registry (`tests/render/test_boundary.py::test_the_render_stack_imports_no_registry`); §2's draw guarantees (`tests/render/test_field_of_copies.py`, `tests/render/test_scene_pass.py`, `tests/render/test_golden_frames.py`) |
| `fx.py` + `shaders/fx/` | post effects as GLSL files whose `// @param` uniforms become params (a line flagged `amount` is on the zero-safe log taper `amount_taper`; a file that moves with time (`EffectSpec.timed`: it reads `u_phase` or has a `@clock`) has a clock — `clock` free · tempo · lfo, `speed` on the signed exponential `T_SPEED`, `division`, `lfo` — and `// @cycle` says how many clock units one cycle of it takes; `retaper_of` says what a route's depth onto one is measured against — wave 0 T1) whose `bipolar` / `unipolar` flag says how the panel draws it, whose `knob` flag registers it with `Widget.KNOB` (part of the signature, so adding it re-declares), whose `// @pair` / `// @volume` lines draw two or three params as one pad (plan 82: drawing only, not in the signature), and whose `// @clock <uniform> <rate-param> [period]` lines are phases the host integrates (the phase's step × the param, wrapped to the period) and binds; one effect's pass for a graph node (every effect is a `graph.Effect` node where the graph wires it), told the frame's interval (`u_dt`) and count (`u_frame`) beside `u_time` | `FxState` (`names`, `live`, `advance_to`, `follow`, `face_map`, `clocks`), `FxChain` (`run_one`, `pool`, `fit_pool`, `ready`, `dt`, `fed_by`), `frame_interval`, `ClockSpec`, `PadSpec`, `pad_of`, `FACE_MAPS`, `declare`, `ports_of`, `hook_of` (a shipped file's `@hook`, read by `graph.runs_unfed`) | an effect is never defined in Python (plan 63: a `// @hook <name>` file's Python half, `HOOKS`, runs its pass and its drives, and declares no param); a broken edit keeps the last good spec; off is bit-identical; `@order` is parsed and read only by `graphmigrate`; `shape.1.face_map` is modulatable (`tests/render/test_effect_files.py`); **no shader multiplies time by a param** — a rate-like param is a `@clock` (row 560; `tests/render/test_effect_clocks_and_tapers.py` holds every shipped shader to it, `tests/uv_flow.py` measures a step) |
| `accumhook.py` + `shaders/fx/accumulate.glsl` | the Accumulate effect's Python half: each instance's held field, float32 at its input's size, stepped once a chain frame by Keep, Limit, Carry and Mode, per 1/60 s at any frame rate, on unit 2 | `run`, `step`, `gain`, `steps`, `tick`, `release`, `MODES`, `State`, `Gl` | imports `moderngl` and `glsl` only; its GL objects live on the chain (`FxChain.accum`), never at module level, so a hot reload drops them and they are made again; a steady push builds alike at 30, 60 and 120 frames a second and Keep settles at push / −ln Keep (`tests/render/test_accumulate.py`) |
| `flowhook.py` + `shaders/fx/flow.glsl` | the Flow effect's Python half: brightness pyramids of this frame and the last per picture and working size, shared by every Flow on that picture (`key_of`, named by the node that fed the pass, `FxChain.fed_by`), coarse-to-fine Lucas–Kanade on the GPU once a chain frame per Window, Steps and Detail, each instance's spread and hold, the answer per 1/60 s on unit 2 | `run`, `climb`, `match`, `estimate`, `key_of`, `tick`, `release`, `working_size`, `level_sizes`, `Pyramid`, `State`, `Gl` | imports `moderngl` and `glsl` only; its GL objects live on the chain (`FxChain.flow`), never at module level, so a hot reload drops them and they are made again; a picture moved by known pixels comes back to within 3 %, alike at 30 and 60 frames a second, and two Flows on one picture estimate once a frame (`tests/render/test_flow_and_mosh.py`) |
| `dreamhook.py` + `dream.py` | the dream effect's Python half (plan 90 H3: readback when the worker is free, the result on unit 2, one live dream, the layer list); the torch worker | `dreamhook.run` / `tick`, `params_of`, `LAYERS`, `LAYER_INFO`; `DreamWorker` | torch only in `dream.py`; nothing in the core imports `dream`; `submit` never blocks the frame (`tests/render/test_segment_and_dream_workers.py`) |
| `stylehook.py` + `stylework.py` + `stylenet.py` + `styleweights.py` | the Style effect's Python half; its worker, a thread that feeds a process over shared memory; the network and the two passes; its weights, read from the authors' TensorFlow checkpoint | `stylehook.run` / `tick`, `params_of`, `SECTIONS`; `StyleWorker` (`submit`, `ready`, `latest`, `lend`, `words`, `close`), `serve`; `Look`, `Net`, `motion`, `by_size`; `weights`, `read_checkpoint` | torch only in `stylenet.py`, which the worker's process alone imports; `submit` never waits; an error, or a process that dies, is said and costs the frame nothing (`tests/render/test_style_effect.py`); a picture's two largest sizes of feature never change (`tests/render/test_style_network.py`); cold for hot reload but for `stylehook` |
| `pairhook.py` | what the Style's and the Transfer's Python halves share: the footage and the patch read together, handed to a worker when it is free, its answer drawn over the picture it was made from | `Pair` (`run`, `tick`, `forget`, `release`, `gl_of`), `Source`, `Gl`, `work_size` | no GL call in it waits; one live instance a hook; a dead or missing worker passes the picture through and says so (`tests/render/test_style_effect.py`) |
| `transferhook.py` + `transferwork.py` + `transfernet.py` + `transferclip.py` + `transferweights.py` | the Transfer effect's Python half; its worker's loop; the network; the footage's file, its prepared frames' places and their cache; its weights, fetched by revision and checked by sha256 | `transferhook.run` / `tick`, `declare`, `params_of`, `SECTIONS`; `TransferWorker`, `Desk` (`frame`, `ahead`, `busy`, `words`); `Net` (`prepare`, `push`, `draw`, `save`, `load`); `Reader`, `frame_at`, `make_room`; `fetch`, `have` | torch only in `transfernet.py`, which the worker's process alone imports; a frame is prepared once however the control moves; Amount 0 is the footage (`tests/render/test_transfer_effect.py`, `tests/render/test_transfer_network.py`); cold for hot reload but for `transferhook` |
| `masks.py` | the mask passes (plan 39): a picture → a mask (luma, alpha, chroma), the separable feather, the promotion (white / black by cover), the cut, the motion matte and its background learn, the worker's downsample, black is clear's key pass (plan 87) | `MaskPasses` (`matte`, `feather`, `promote`, `fit`, `cut`, `motion`, `learn`, `readback`, `polygon`), `POLYGON_FS`, `MAX_POLYGON`, `MATTE_FS`, `BLUR_FS`, `PROMOTE_FS`, `CUT_FS`, `MOTION_FS`, `LEARN_FS`, `DOWN_FS`, `KEY_FS`, `MaskPasses.key`, `cover_scale`, `MOTION_SOFT` | imports `moderngl`, `numpy` and `glsl` only (`tests/graph/test_segment.py::test_the_worker_is_fed_what_moved_and_reached_only_through_the_renderer`); `cover_scale` equals `media_tex.fit_scale(COVER)` (a test); hot-reloadable, before `render` |
| `segment.py` | the segment worker (plan 39): a person matte off the frame thread, one worker per node on the dream's pattern; Apple Vision and torchvision behind one backend shape | `SegmentWorker` (`submit`, `latest`, `wants`, `said`, `stop`, `close`), `VisionBackend`, `TorchBackend`, `pick_backend`, `make_worker`, `find_weights`, `QUALITIES` | imported only by `Renderer.segmenter`; top level numpy and the standard library only, Vision / Quartz / torch inside `open()` and `run()` (`tests/host/test_boundary.py`, `tests/render/test_boundary.py::test_the_core_never_imports_the_dream_worker`); `submit` never blocks, `close` joins within 1 s (`tests/render/test_segment_and_dream_workers.py`); cold for hot reload (live threads) |
| `ghost.py` | the ghost hands — a display, not a source: drawn in the shared camera (the eye and the Leap calibration), solid in a scene (the scene of their own laid over a picture among them); their guide drawn by itself | `Ghost` (`settle`, `layer`, `draw_solid`, `composite`, `guided`, `draw_guide`, `guide_tex`, `composite_guide`, `depth`, `error`), `Settled` (`through`: plan 92 phase 2, the settled hands through another scene's eye), `GhostState`, `GuideState`, `Geometry`, `HandPose`, `STYLES`, `PARTS`, `mesh_model`, `box_of`, `calibration`, `through_eye`, `CAL_ASPECT`, `register` (a hands node's `hands.<n>.*`), `register_guide` (a guide's `hands.<n>.guide.*`), `declare_mirror` (the tracker's `hands.mirror`) | writes no param; off or with no hand it touches no GL state; in the history only when the graph wires it there; `hands.<n>.style`, `hands.<n>.guide.show` / `.tethers` and `hands.mirror` not modulatable (`tests/render/test_ghost_hands.py`, `tests/devices/test_hands_drawn.py`) |
| `handmesh.py` | the rigged hand models the mesh styles draw (`handmodels/`, each with its licence): read from `.glb` with no glTF library, skinned to the tracked joints | `HandModel`, `MODELS`, `models`, `load`, `read_glb`, `bone_matrices`, `rest_joints`, `chirality`, `hand_axes`, `frame`, `PALM`, `MAX_BONES` | a leaf: numpy only (`tests/render/test_boundary.py::test_handmesh_is_a_leaf`); loads each model once a run, kept across a hot reload |
| `catalog.py` | the shape catalog as one graph: the group tree (`TREE`: sections of families; a shape's family is `Form.family`), the descent links between shapes (`DESCENT`, directed, each with how the child is made: truncate, rectify, stellate, prism, fractal, compound …; a compound shape's layers are read from the form) and the kin links (`KIN`, undirected: duals, the same idea a dimension apart, a shared construction); prominence read from the graph (`rank`: a landmark 3, a shape others descend from 2, the rest 1). It orders and relates shapes by name and never renumbers them | `TREE`, `DESCENT`, `KIN`, `LANDMARKS`, `Link`, `menu`, `links`, `rank`, `graph` | imports `geometry` only; every shape in one family, every shape linked, descent acyclic (`tests/render/test_shape_catalog.py`) |
| `pickpics.py` + `pick_images/` | the pictures of an effect param's choices (the Mandelbrot's dive points): an image shipped a param, a cell a choice, made by `tools/pick_pictures.py`; `PickPictures` is a context's cache (`Renderer.pick_pictures`, and a panel process's own, `media.remote`), decoded on a thread after the first ask and uploaded once at a frame's end; picture kind ``pick`` | `PickPictures` (`want`, `make`, `picture`), `pixels`, `cell`, `path` | imports `glyphs` (its `Atlas`) (`tests/render/test_pick_pictures.py`, which fails when the points change and the image does not) |
| `glyphs.py` | the shape map's glyphs: every shape as a small depth-shaded wireframe at one fixed angle, white on clear, drawn on the CPU (`raster`, Pillow) into one atlas (`atlas`, `CELL` px cells, `COLS` across). `ShapeGlyphs` is the renderer's cache (`Renderer.shape_glyphs`): nothing made until the map asks (`want`), then one thread draws the atlas and the renderer uploads it at a frame's end (`make`, from `_for_the_panel`) as one mipmapped RGBA8 texture kept for the session (`ATLAS_BYTES`) | `raster`, `atlas`, `cell_uv`, `ShapeGlyphs` (`want`, `make`, `picture`), `CELL`, `ATLAS_BYTES` | imports `geometry`; reaches the panel as the ``glyph`` picture kind (`surface/pictures.py`, `tests/surface/test_pictures.py`), and a panel in a process of its own makes its own `ShapeGlyphs` in its context (`media.remote.Pictures`), asking the engine nothing |
| `previews.py` | the effect picker's previews (plan 65): every effect file through the test card at its defaults, a still and a 24-frame loop in one atlas a file, made at most `PASSES_PER_FRAME` a frame at the renderer's frame end on a chain and an `FxState` of its own, made again when a file's program changes; the picker's families (`@family`, else the `@order` band) and search | `EffectPreviews` (`want`, `make`, `picture`, `looped`, `failed`, `bytes_kept`), `family_of`, `families`, `matches`, `preview_values`, `ORDER_FAMILIES`, `CARD_EFFECT` | reads the deck's `FxState.files`, writes nothing of the deck's, reaches no output (`tests/render/test_graph_pictures.py`) |
| `outputs.py` | the render outputs as the renderer sees them; the control window's taps on them: output 1's `Preview`, the GRAPH page's node thumbnails (plan 37) and the GRAPH canvas's own tap (`CanvasTap`, 2026-11-02: a pool of textures on the control context, each grab into one no frame holds — a `MediaFrame` carries a `Lease` on its texture, so a frame held at rate 0 names a texture no later grab writes and no resize frees — a lease dropped on any thread is handed back on a deque and counted off on the frame thread; `want` / `take` as `Preview`'s, `begin` / `end` or `abort` round a grab; `Offscreen.fit` makes the new texture before letting the old go) | `Switches`, `route`, `fit`, `OutputDraw`, `Handoff` (step 5: `surface`, `testcard`, `card_grid`, `marks`), `Slot`, `Root`, `FRAME_SAMPLES`, `Presenter` (`SURFACE_FS`, `SURFACE_MASK_FS`, `TESTCARD_FS`, `MARKS_FS`, `MESH_VS`, `MESH_FS`, `SLICE_FS`, `GROUND_FS`, `stage_wanted`), `PIPELINES`, `MAX_OUTPUTS`, `Preview`, `CanvasState`, `register_canvas`, `PreviewTextures`, `CanvasTap`, `Lease`, `fit_size`, `THUMB_PX`, `thumb_size`, `dominant_hue` | imports `moderngl`, `glsl` and `surfaces` only (`tests/render/test_boundary.py::test_outputs_imports_nothing_from_app_ui_or_params`); `route`, `fit` and `fit_size` are pure; a surface that changes nothing presents byte for byte as none (`tests/render/test_surface_stage.py`); a warped slice's grid that bends nothing draws as its pin does, and its mesh within a pixel of `surfaces.evaluate` (`tests/render/test_surface_warp_stage.py`) |
| `hotplug.py` | a display coming and going while the app runs (wave 5 SC3b, rows 813–816): a callback's flag, then between frames the windows follow `displays.wanted`; the hold, the close order, the control window, displays' numbers for the run | `Hotplug` (`start`, `between_frames`, `windows`, `lines`, `others_chose`, `take_others`), `HOLD_S`, `SETTLE_S` | `glfw` is handed in (`tests/devices/test_control_window_and_rows.py`); `Slot.win` only ever holds a live window; reads and writes no file; `--laptop` has none |
| `pacing.py` | what paces the loop (SC3a): the first live display window's swap, a floor under it believing no display's refresh, a 60 Hz timer with nothing to wait on | `Pacer` (`choose`, `swapped`, `end_frame`), `Floor`, `CAP_HZ`, `NO_DISPLAY_HZ`, `BURST` | no imports from the app or the render stack; `glfw` is handed in (`tests/host/test_windows_and_presenting.py`); `choose` between frames only, and it never touches a window not in its list, one already destroyed |
| `replay.py` | draw-list replay (2026-11-02): the GRAPH canvas drawn again from its own imgui draw lists into `outputs.CanvasTap`, after a panel window's own render and before its swap — the filter rule (`keep`: only the page window's own list, by `ImDrawList._owner_name`, as `Panel.canvas_px` records it; a child, a popup, a tooltip, the foreground list are dropped; the side pane's decorations — its ground, border and scrollbar, which imgui draws on the parent's list inside `begin_child` — cut out by the index range the page noted, `spans`), the GL replay with the backend's program and the projection moved onto the canvas rect | `keep`, `canvas_lists`, `spans`, `scissor`, `projection`, `draw_lists`, `framebuffer_size`, `grab`, `BACKEND_ATTRS`, `missing_backend_names`, `check_backend`, `FOREGROUND`, `BACKGROUND` | imports `outputs`, imgui and GL only; the backend's private names `draw_lists` uses are checked on import (`check_backend`: a rename raises there, not as every grab's error); `keep`, `spans`, `scissor`, `projection` are pure (`tests/host/test_graph_tap.py`); the page's note covers the pane's decorations and nothing else (`tests/media/test_graph_canvas.py::test_the_pane_decorations_are_noted_for_the_replay_to_cut_out`); `grab` draws only on a frame the tap was wanted, GRAPH drew and the framebuffer is not empty (the backend skips those frames before scaling the clip rects), a draw that fails is `abort`ed — nothing published — and is the tap's `error`, never the loop's; the viewport is put back after `end` (moderngl's rebind reapplies the one it noted at creation) |
| `imgui_gl.py` | the control window's imgui backend (2026-11-25): `GlfwRenderer`'s input and font textures, the draw in Dear ImGui's own C++ OpenGL 3 backend; with none, as `GlfwRenderer` draws | `ControlRenderer` (`render`, `shutdown`, `native`) | the Python renderer's handles stay, as `replay.py` draws with them, and the clip rects are left in framebuffer pixels after the draw for `replay.grab`; cold (one live object, made at launch) |
| `mandelnative.py` + `native/hs_mandel/` | the Mandelbrot's landmark search, following and safe ranges compiled: a Rust library with no dependencies, built by `tools/build_mandel.sh` into `native/hs_mandel/out/` and loaded with ctypes. `mandel.follow`, `centred`, `_snap_in` and `Reach._round` ask it where it is built; the Python beside each says the same rule, is what the tests hold it to and is what runs without it. Vector code for ARM and x86-64, two f64s a register: a range's rays run four at once, a search's starting points two. | `built`, `follow`, `centred`, `search`, `march`, `Rules`, `ABI`, `say_why_not` | numbers cross and nothing else; every constant is `mandel`'s, handed over in `Rules`; a rule changed in one is changed in both, and `ABI` moves with what crosses; a fault in it is an exception here, never a crash; imports nothing of the package (`tests/render/test_mandel_native.py`, `native/hs_mandel/tests/`) |
| `mandel.py` + `shaders/fx/mandel.glsl` | the Mandelbrot effect's Python half (plan 63): the drives, the tier, the float64 reference orbit, the render size and upscale, the skip's tile passes, and the picture kept at each size it is asked for (`State.kept`, at most `KEPT`): a pass that would draw the same one, by everything `picture_key` says it depends on, copies it; in the perturbation tier the steps every pixel of the view takes alike, to first order, are taken once from the reference orbit and its growth (`shared_steps`), and the shader starts after them; the dive points, the Snap onto a point that repeats for ever (a landmark) and the Next round those of the set as it is, as three unsaved params; the lock, which moves the centre with the landmark as c, z₀ or Slice moves (`hold`, after the drives: a move of a term's base moves the centre's base, a performer's offset only what the pass draws, `shown`; its state is `EffectState.held`, never saved); its strip's sections, and how far each term may go with the picture kept (`Reach`, on `EffectState.reach`: the landmark followed out each way to its wall, or to where it leaves the view by what the lock does not take), worked out once the view rests; the float64 numpy oracles its tests hold the shader to | `run`, `advance`, `declare`, `DIVE_POINTS`, `snap`, `landmarks`, `follow`, `hold`, `shown`, `SECTIONS`, `reading`, `Reach`, `idle`, `picks`, `UNSAID` (read by `fx.unsaid`: what an older file means by a param it leaves out), `reference_orbit`, `binomial_delta`, `rebase`, `escape_counts`, `perturbed_counts`, `tile_flags`, `skip_valid`, `render_size`, `picture_key`, `growth`, `shared_steps`, `Reference`, `Gl` | imports `moderngl`, `numpy` and `glsl` only; its GL objects live on the chain (`FxChain.mandel`), never at module level, so a hot reload keeps them (`tests/render/test_mandelbrot.py`, `test_mandel_dive_points.py`, `test_mandel_lock.py`, `test_mandel_reach.py`, `test_mandel_kept.py`, `test_mandel_shared_steps.py`) |
| `glsl.py` + `shaders/_common.glsl` | the GLSL every shader shares | `QUAD_VS`, `common`, `FALLBACK` | a helper is defined once; a broken edit falls back to `FALLBACK` (`tests/render/test_shader_edits.py::test_the_shared_helpers_are_written_once`) |
| `overlay.py` | where output 1 is and how it looks (window, fullscreen, overlay); the master dim; the per-output switches | `Output` (`register`, `apply`, `allowed`, `dim`), `register_switches` | touches the window system only in `apply()`; meta settings never persist or modulate; overlay only when the config allows (`tests/render/test_output_switches.py`) |
| `ui.py` + `ui_*.py` + `hands/panel.py` | the control window: GRAPH always drawn with its side pane of sections (plan 49; `ui.PAGE_KEYS`, the slots `Panel.page` shows, which a row's `set` on `ui.page` names by index), widgets as views onto params, the right-click menu, the modal, the on-screen desk (`ui_desk.py`) and gamepad (`ui_pad.py`; its readouts — map, faithful, lanes, cockpit — `ui_pad_views.py`, picked by `Panel.pad_view`; faithful and cockpit the lab's drawings, `ui_pad_lab.py`, drawn by NanoVG into a texture, `ui_pad_nvg.py`); the pattern panel is `ui_pattern.py` (`page`, `drivers`, `suggest`, `neutral_all`); a feel beside its knobs is `ui_feel.py` (`sample`, `draw`): its shape from `motion.response` (static: a picture of the knobs; the spring presets' picker draws each one's, `spring_picker`), and the feel working live — the reading and the Router's felt value (`Router.felt_now`, `Router.felt_lanes`), sampled by the panel as it draws; the Router keeps nothing for it | `Panel`, `PAGE_KEYS`, `PageHistory`, `view_of`, `go_view`, `SETTLE_NOTES`; each section body's `page(panel)`; `ui_routing.modal`; `ui_desk.click` | a widget writes only bases; nothing here calls `modulate`; no control passes the pane's edge (`tests/panel/test_pane_fit.py::test_every_section_stays_inside_the_pane_at_every_layout`); no conflicting imgui ids (`tests/panel/test_replace_keep_modal.py`, `tests/panel/test_widget_ids_and_kit.py`, `tests/panel/test_sequencer_page.py`) |
| `ui_analyzers.py` | an analyzer device's body in GRAPH's side pane (its node selected) — the one way an analyzer's bands are opened (its name, the channels it taps and its delete are on its interface's pane, `ui_interface`); the pane's section menu has no analyzer: what it listens to, "controls: this one" on the analyzer a desk controls (`CONTROLS`), its band patch (a combo of the library's band patches, `preset_picker`, reload, save, as: the `band_patch` and `save_band_patch` verbs), the meters (`Panel.meters`, off the `meters@<id>` feed, else each band's lane off the fast feed), its drive, dynamics and trim, its spectrogram (`ui_spectrogram`), a band picker with + / −, and the picked band's strip — each its `band.<id>.*` param's row (`ui_graph._param_row`), except that a run of knob params (`Param.widget`: the master drive, dynamics and trim, and a strip's trim, pre, post, atk, dec, thr, exp and trn, declared `widget="knob"` in `params.build_meta`, the desk's `band.ctl.*` / `band.sel.*` aliases alike) is one form of knob fields, `ui_fx.knobs_per_row` to a row by the pane's width, while centre, Q, curve, transfer and normalise stay a slider or select; with `surface.rows.offered_sources` (an analyzer's lanes in the route picker by its name) and `surface.status.device_lines` (SYSTEM: an analyzer under the interface it hears, `status.ANALYZER_INDENT`) | `body`, `is_analyzer_node`, `read`, `add_band`, `remove_band`, `open_band`, `selected`, `taps_words`, `controls_this`, `listed`, `preset_picker`, `CONTROLS` | a function over the Panel that reaches the engine through the panel's client alone; the open band per analyzer is `Control.sel`, opened by the `open_band` verb; adding a band appends it through `band.<id>.layout` (no number moves); every edit, a band added or removed among them, is a step on the analyzer's own stack (the analyzer verbs, `surface.analyzers`), and ⌘Z over the pane reaches it (`Panel._device_under`) (`tests/panel/test_analyzer_devices_pane.py`, `tests/surface/test_analyzer_bands.py`) |
| `ui_interface.py` | an audio interface's body in GRAPH's side pane (its node selected): its channels by name, its status and why it is lost, and a row per analyzer listening to it — an editable name (Enter or leaving the field keeps it), a toggle chip per channel for the channels it taps (at least one stays; `interface_map.retaps` keeps the gain of every channel that stays, so only an even share is re-evened; a channel the interface lacks is drawn marked and a valid pick drops it; chips wrapped within the pane), its band patch (a combo, changeable any time), a × that asks GRAPH's removal question, and a note where another analyzer taps the same channels (shown, never refused) — and an add-analyzer row: a band patch for the new one and **add**, which lists the next free role on the first untapped channel; control ids `interface.<role>.name`, `.ch.<n>`, `.preset`, `.remove`, and `interface.<interface role>.add`, `.newpreset` | `body`, `is_interface_node`, `read` (the interface and its rows, `PanelClient.interface`; `EMPTY` with no client), `editable`, `name_field` (the one name field: `ui_analyzers.body` draws it for an analyzer of a source that is no interface), `prune_drafts`, `land_preset`, `rename`, `retap`, `add_analyzer` (each sends a device verb, `surface.analyzers`, and the reply's words are the pane's `said`), `remove_analyzer` (a `drop` of the analyzer's node, queued, its refusal said when heard), `toggled`, `state` | a function over the Panel that reaches the engine through the panel's client alone; every edit is a device verb that lands as `DeviceSet.update` or `adopt` (the meta controller's analyzers) and then `DeviceRegistry.relist` (the analyzer reopens, its `Listener` keeps its layout and knobs), so a name, taps and source outlast a relaunch (the meta controller saves itself) and reach another Mac only in a group (§3.11); a band patch is the `band_patch` verb, `Control.load_preset` (picked in `ui_analyzers.preset_picker`), which patch an analyzer is on lasting the run only (`docs/DEBT.md: analyzer-current-patch-lasts-the-run`); with no device set on this engine the rows and the add are drawn disabled; a row scrolled out of the pane is a gap of its last height (so `PanelClient.band_patch`, and `Control.moved` behind it, is asked for the rows shown); a new analyzer starts on no patch (`Control.forget`, also called when `graphview.unlist_devices` removes a role); imports `ui_analyzers`, `ui_client` and `surface`, and asks the removal question through `PanelClient.ask` (`tests/panel/test_interface_pane.py`, `tests/panel/test_pane_fit.py::test_an_interfaces_pane_stays_inside_the_pane_at_every_layout`) |
| `ui_keywheel.py` | a `keys` modifier's twelve values as a wheel in its side pane (`ui_routing.modifier_block`): a slice a key, C up, filled from the hub to what comes out at each pitch (`profile`, so the blend shows) and dragged there, ⇧ fine; the needle the pitch coming in, leaning sharp or flat, as long as the note is loud (`loud` in the routing read: the `level` lane beside it); the slice it is in lit as far out as its output. `settings`: the blend a knob, following loudness and holding the last note a switch each, one with nothing to do disabled. What it drives, how far and on what spring is each cable's own, set with the cable selected and not repeated here | `draw`, `settings`, `angle`, `at`, `reach`, `named`, `profile` | a view: writes by `PanelClient.drag` |
| `ui_spectrogram.py` | an analyzer's live spectrogram with its bands over it, drawn in its pane above the band strip: an implot heat map of the analyzer's history as the panel's client reads it (the feed's `spectrum@<id>`: the last seconds, time across, log frequency up, max-pooled `POOL` × `POOL`), every band a translucent strip between its edges with its weighting curve along the right edge, the selected band red with three drag lines (centre, either edge) and a left-drag box that fits it; a click selects the band under it | `draw`, `Bands`, `fit_box`, `drag_edge`, `clamp_fq`, `band_under`, `pooled` | a function over the Panel and an analyzer's id, on the panel's client alone (no reach into the engine): the bands are its lanes by name (`lane@<id>:*`), each band's f, q and curve the mirror's bases of `band.<id>.<i>.f` / `.q` / `.curve`, and a band's edges and curve `bandshape`'s; no state but the box being dragged, the edge held fixed while the other edge is dragged, and the colormap (`panel.__dict__`); every write is a `set` of the band's own `f` / `q` params, a handle's drag one `drag` gesture and a box one `send`, so each is one step on that analyzer's stack and a band a lane modulates is dragged at its setting; the open band is `Control.sel`; the history is kept only while a feed watches its spectrum, so only while a pane draws it (`surface.streams.keep_spectra`) (`tests/panel/test_analyzer_devices_pane.py`) |
| `ui_env.py` | the envelope editor: `editor` draws one envelope with a drag handle on every point and a bend dot on attack, decay and release, each write a `set` on a param and a drag one gesture; `drawer` holds it over the foot of GRAPH's canvas (`Panel.canvas_free`), opened by `open_drawer` (the SEQ strip's shape) | `ui_seq` |
| `ui_seq.py` | the SEQ page (plan 31): the transport, the 5 × 8 step grid in the APC40's LED palette (the playhead column in the one red, columns past `length` dimmed and inert), each lane's select, mute and envelope picker, and a strip per envelope (one open, the rest folded) | `page`, `toggle_step`, `cell_state`, `fill`, `select_lane`, `open_env`, `add_env`, `remove_env` | a function over the Panel; every cell and knob an ordinary param write; envelopes 1–5 never removed (`tests/panel/test_sequencer_page.py`) |
| `ui_tempo.py` + `ui_lfo.py` | the meta controller's clock on GRAPH's head (the tap pad with the tempo, the beat light and the bar; + / −, the meter and the trigger on its rail; the link row under them), drawn by `ui_graph._head` and, with the bpm slider and nudge − / +, by the tempo node's selection view; the sequencer's beat light; an LFO's where line and two-cycle scope, drawn by its node's selection view above its knobs | `ui_tempo.block`, `view`, `shown`, `segments`, `beats`, `beats_w`, `link_row`; `ui_lfo.view`, `where`, `scope` | functions over the Panel with no state; every chip its param's (hover, menu, learn frame) but the link row, which stands for no param; the scope samples the shape, keeping no history (`tests/panel/test_selection.py`, `tests/panel/test_tempo_block.py`, `tests/panel/test_widget_ids_and_kit.py`) |
| `ui_block.py` | what the head's blocks share: a pad's and its rail's height, the row under them, a pad's corners, inset and ground | `BLOCK_H`, `RAIL_W`, `RAIL_GAP`, `RAIL_STEP_GAP`, `FOOT_H`, `FOOT_GAP`, `PAD_ROUND`, `PAD_INSET`, `SEG_H`, `SURFACE`, `ACCENT`, `HOT_EDGE`, `PRESSED_SEG` | a leaf, imgui alone: `ui_tempo`, `ui_record` and `ui_decks` read it as they are imported, and none of the three reads another's constants then, so each imports alone (`tests/contracts/test_kept_for_other_parts.py`) |
| `ui_decks.py` | the two decks and the crossfade on GRAPH's head, left of the recorder's block and as tall (a tile each deck, one fixed width: its name, on air or off with a dot on the one on air, its share of the mix along its foot, lit solid red while the panel shows it, a click on the other moving the panel; fade, its seconds and copy on air to off air down a rail; `output.xfade` under them, deck 1's end at the left), drawn by `ui_graph._head` whatever the side pane shows; the tiles alone with no `output.xfade` | `ui_decks.block`, `block_w`, `shown`, `tile`, `rail`, `fader_row`, `share`, `deck_words`, `deck_tip`, `copy_on_air` | functions over the Panel with no state; reads `PanelClient.decks` and the fader's view, writes commands (`crossfade`, `copy_on_air`); the move to another deck is the caller's (`ui_graph._arrive`, a `point` at the page's end); nothing drawn with no meta controller (`tests/panel/test_decks_block.py`, `tests/panel/test_load_and_save_as.py`, `tests/panel/test_structured_tips.py`) |
| `ui_record.py` | the meta controller's recorder on GRAPH's head, left of the clock's block and as tall (the pad, `record.on`: the record disc idle; recording, a red border and dot pulsing once a second, the running time and the frame rate the file gets; the preset and the sound for the next recording on its rail, shut while it records; the recorder's line under them), drawn by `ui_graph._head` whatever the side pane shows | `ui_record.block`, `shown`, `pad`, `rail`, `line_row`, `pulse`, `ratio`, `corner_words`, `line_words` | functions over the Panel with no state; reads `PanelClient.recorder` and writes commands (`set` on `record.on`, `record_as`); the pad its param's (menu, learn frame); nothing drawn without a recorder (`tests/panel/test_record_block.py`) |
| `ui_system.py` | the SYSTEM section (`Panel._page_system` delegates to `page`): status cards on the window's draw list, read through `PanelClient.status` — the loud lines (a failed reload, a restart needed, a shared library missing, config's error, the dream's) at the top, never folded; performance (the frame-time card off `frames`, in a panel process named the engine's and amber once its numbers have stood still for `OLD_S`, over a card of the panel's own loop read in this process, `panel_card`; rate, the GPU's share of a frame, stalls, the deck card's stacked GPU bar off `gpu_decks`, the panel's cost folded); a tile per device off `device_rows` and `wanted_rows` (`tiles`: its kind in each row's `words`, the registry's `devices.kind_words`, so the panel keeps no kind table of its own; state by border, brightness and word; analyzers inside their source; a wanted device with no entry dashed; two columns from `TWO_COLUMNS_W`); outputs off `publish_rows` and the mixer's sound; the MIDI desk (knob smoothing, the learn banner, the last presses off `desk_rows`, the log folded); the gamepad's feel; a setup fold titled with the hot reload's state; while a listed Kinect v2 finds people, the Apple Vision cards off `vision` (`vision_card`, `vision_cards`: Vision's cost per picture, what it runs on and its rate; the Neural Engine's power; the GPU's busy share and power). Its sizes and spacing are its own constants on the kit's scale (`dkit.tokens.SPACE`), its colours `ui.py`'s (`CARD`, `SOFT`, `GOOD`, `CAUTION`, `BAD`, …); every word drawn goes through `said`, which tests replace | `page`, `tiles`, `Tile`, `state_of`, `trace_points`, `trace_top`, `gpu_ms`, `said` | imports `ui` and the panel's modules late, inside functions (`ui` imports it in `_page_system`); `tests/panel/test_system_cards.py`, `tests/panel/test_outputs_and_system.py` |
| `ui_pane.py` | GRAPH's side pane as one viewer (plan 49, then 2026-11-07): one view at a time at the pane's full height — the selection's details or one section, each body drawn by its own function under `push_id("pane.<key>")`, scrolling by itself; the view owned by `Panel.page` (set through `ui_nav.go`: GRAPH's slot the selection, `showing`, `section_of`, `slot_of`, `show`), so ⌘[ / ⌘] reach every view; a row of chips over the body (`TABS`: the selection and the six sections no node leads to) and a **sections** menu of the rest (`MENU`), so the mouse reaches every view; a ← chip back from the selected node's section; a page node (`ui_graph.page_node`: the Leap, an output, the meta sections' param groups; an analyzer's device node keeps its selection view, `ui_analyzers.body`) shown as its section in place of the selection (`show`); in the narrow band a section grows the band (`ui_graph.band_height`); the pane shut by its button in its top right corner or `ui.side`'s key (`ui_graph._side_toggle`, `shut_rect`: the canvas has the page, the button stays, no body draws, `undrawn`); the panel's settings on this Mac, the `panel` namespace of `machinestore` (`graph.side_w`, `graph.side_open`), the view itself not kept | `SECTIONS` (each row its body and its groups: the one table of what each section's params are), `TABS`, `MENU`, `draw`, `showing`, `section_of`, `slot_of`, `show`, `where`, `shown`, `timing_line`, `read_doc`, `write_key`; `ui_graph.band_height`, `ui_graph.open_on`, `ui_graph.page_node` | a function over the Panel and GRAPH's page state; a widget keeps its page's label, so the driver and Learn find it by the same id; every view reachable by the mouse and no conflicting imgui ids, view by view (`tests/panel/test_selection.py`) |
| `ui_effect_picker.py` | GRAPH's effect picker (plan 65): the **effects…** row's dialog — tiles of `previews` by family, a search, the hovered tile's loop and tip at the foot — a popup, so `ui_graph._menu_up` swallows the canvas under it | `open_picker`, `draw`, `state`, `specs_of`, `first_match`, `columns`, `KEY`, `TILE`, `SEARCH` | view state only (`st[KEY]`): a pick is the menu row's own action, handed in by `ui_graph.pick_effect` (`tests/panel/test_add_and_drop_nodes.py`) |
| `ui_patch_picker.py` | GRAPH's patch picker: the canvas menu's **spawn…** row's dialog — each spawnable patch drawn as its own wiring (`surface.patching.sketch_of`: nodes at their layout points, tinted by kind, wires, port dots), a gallery or a list, groups by what a patch takes in and gives out (`group_of`: picture → picture, — → control …), a search over name, note, kinds and group, the hovered patch's note at the foot; a pick spawns where the menu opened, or, opened on a picture cable (`insert ▸ patches…`), splices into it | `open_picker`, `state`, `draw`, `answering`, `common_kinds`, `kinds_of`, `chips_of` | view state only (`st[KEY]`); reads the rows `patch_list` hands it, reaches nothing |
| `ui_graph.py` (the page's frame) | **the shell**: **a top bar** `TOP_H` tall across the page (`_top_bar`): the rail's shut / open button at its left, the loaded patch's name (a red dot after it while the deck has moved off it; `loaded_name`, `NAME_SHARE` of the bar at most, whole on its hover), the **status line** (`ui.Panel.status_line`, the next row), the side pane's button at its right — the only place either button is; each button's middle is the shut rail's column of bars, the name stays at the canvas's edge beside the shut rail whatever the rail does, and the rail itself has no frame, only its cards: the first starts level with the canvas's top (`RAIL_LIFT`), and the canvas starts at the rail's edge, the rail's own padding (`RAIL_PAD`) the gap on both its sides. The pane stands `RAIL_PAD` in from the page's right edge, as the rail's cards do from its left, and slides the whole of its width, its gap and that inset, so the canvas's edge reaches the page's as the last of it leaves; the canvas's right corners square off over the end of that slide (`_round_frame`'s `right`). Under it, on a page `WIDE` or wider, three surfaces, each the page's whole height under the bar, flush with the window's left and top edges (`Panel._draw` gives CONTROLS no padding, and the ribbon the last `ui_ribbon.HEIGHT` px: nothing is under it) — the **controls rail** at the left (`_rail`, `rail_width`), the **side pane** at the right (`details_rect`) and the **canvas** showing between. The canvas itself is the page's whole size under both: the page's ground is laid over it to the rail's edge and from `TEMPO_GAP` clear of the pane, and what shows is masked to the surfaces' rounding and bordered (`_round_frame`). So the canvas and its picture (`_backdrop`) never change size or place for either; both slide when shut or opened, on a critically damped spring that keeps its speed through a change of mind (`_slide`, `SLIDE_RATE`), a fit frames the content between them (`fit_box`'s `left` and `pane`; `st["rail_takes"]`, `st["pane_takes"]`), and a click over either is no canvas click (`st["over_details"]`). **The rail stacks the head's cards** (`head_cards`: decks, record, tempo, then the patch's — `_patch_block`: the save pad, which is the loaded patch's name and lights while the deck has moved off it, its rail of save as · save to · duplicate, and under them open · new · playlist — and the canvas's — `_canvas_block`: Turbo Tidy, patches, the canvas menu, the counts). A rail too short for them all turns cards into bars in `COLLAPSE`'s order (`head_bars`, by height: a card is whole or a bar, never squeezed); **shut** (`Panel.rail_open`, `ui.rail`, kept for this Mac as `graph.rail_open` in the panel's settings) it is a strip of bars, and it is laid out as what it is going to be from the moment it is asked: its bars at its left edge while it narrows, its cards while it widens. A bar shows its card's icon and a mark, red while the card is `hot`, and a click opens the whole card in a popup beside it (`_bar`). On a narrower page there is no rail: the cards are one row over the canvas (`_head`, bars by width) and the side pane is a band under it. **The cards say nothing in words**: what the page says is the status line's (`ui_graph.says` → `Panel._message`) | `head_cards`, `head_bars`, `rail_width`, `card_h`, `card_w`, `blocks_w`, `bar_id`, `says`, `COLLAPSE`, `BAR_W`, `RAIL_ID` | the rail and the pane the page's whole height over the canvas's edges, the canvas where it was through a shut and an open; bars in order, and a bar's popup holds its card's live controls; the rail's state kept in this Mac's settings (`tests/panel/test_head_cards.py`, `tests/panel/test_decks_block.py`) |
| `ui.py` (the status line and the banner) | **the one place the panel speaks**: the status line, on the top bar between the patch's name and the side pane's button (`Panel.status_line`), is one message slot from its left (`Panel._message`: the newest of the library's status and warning, the undo's line, the learn's, a page's warning and news, GRAPH's last edit and its refusal, each for `MESSAGE_S`; then what stands — an armed learn, a picked control, GRAPH's refusal until the next edit, the hot reload's status, the last edit's words) and, flush right, the standing warnings (`Panel._standing`: the master dim, black outputs, devices and media the patch lacks, windows not open; folded into a count with the list on its hover where they would take the message's room, `_standing_shown`; one alone is cut there), then the rates (`Panel._rates`). It is drawn before the page's sections, so a line one of them sets shows the next frame. Errors are the red banner (`Panel.alerts`, `_alert_banner`), a strip in front of every window sitting on the ribbon: the render watch's lines, why the dream is off, and a hot reload's or a guarded step's failure (`Panel.hot_error`, set by `app.main` each frame) What is wrong with the loaded patch stands there while it is (`ui_routing.load_notes`). | `Panel._message`, `_standing`, `_standing_shown`, `alerts`, `hot_error`, `HOT_ERROR`, `Standing` | GRAPH's words and refusal on the status line, the fold, the banner's hot-reload line (`tests/panel/test_head_cards.py`); each library line once per saying (`tests/panel/test_outputs_and_system.py`) |
| `graphview.py` + `ui_graph.py` | the GRAPH page (plan 28): the model of both graphs as nodes, ports and cables (since plan 31 a node per LFO and envelope by id, the sequencer's node with five trigger outs, and its `lane` cables — a lane's envelope binding, rebound by a drag, never deleted), its layout and its edits (`graphview`, no imgui); the canvas on `imgui_node_editor`, its menus and the drag / delete dispatch (`ui_graph`); since plan 37 every picture node drawn as its picture, its hover and the tint switch; the shape node's details open on its wireframe, drawn by the renderer (`Renderer.want_wire`); an interface (`audio-in`) and the analyzers whose `source` is its role are one cluster (`VCluster`, `attach_clusters`): one node, its channels as its lines, its analyzers folded into it by default — each lane a cable leaves an outlet on it, the cables re-ended there by `wiring` — and, unfolded (the node expanded, page state only), one node per analyzer with a port per band lane; an analyzer of an internal source (audio, mic, file, mix) or of an interface the registry lacks stays a device node of its own, and an interface is drawn wired or not. A node group's frame does not hold devices (`patches.groupable`): the cluster is the meta controller's, not a group's; selecting the interface's node opens `ui_interface.body` in the side pane, where its analyzers are named, remapped, given a band patch, added and removed | `View`, `VNode`, `VPort`, `VCable`, `VCluster`, `Removal`, `device_removal`, `removal_names`, `resting_words`, `unlist_devices`, `SpawnPlan`, `spawn_plan`, `land_spawn`, `land_spawn_devices`, `spawn_wants`, `spawn_nodes`, `conflict_words`, `device_differs`, `build`, `attach_clusters`, `folded_clusters`, `refresh`, `key`, `groups_key`, `interfaces`, `values`, `node_ref`, `cable_ref`, `row_ref`, `refresh_values`, `OWNERS`, `home`, `device_nodes`, `Edit` (`connect`, `move`, `disconnect`, `insert_modifier`, `wire`, `unwire`, `add_node`, `insert_node`, `place_node`, `drop_node`, `set_node`, `set_cloud_device`; `insert_effect` / `place_effect` the effect wrappers), `cloud_devices`, `cloud_device`, `cloud_device_choices`, `set_cloud_device` (plan 93: a cloud's device ▸, and the same pick as a select in its side pane), `INSERT_PORTS`, `INSERT_MENU`, `insert_ports`, `inlet_choices`, `is_source`, `drop_refusal`, `insert_items`, `onto_refusal`, `onto_sides`, `onto_words`, `Refusal`, `Ask`, `THUMBS`, `thumb_of`; `ui_graph.page`, `view_of`, `picture_hover`, `remove_devices`, `Flames`, `editor`, `start_view`, `keep_corner`, `ask_fit`, `fit_box`, `close`, `CREATE`, `DELETE`, `DELETE_NODE`, `picker`, `picture_port` (a pick lands under the hands laid over a picture), the hands-over starter (`HANDS_SAID`, a folded group's controls on its pane: `ui_graph._group_controls`), `next_scene` (plan 92 phase 2: the next scene, seeing what the first sees), `set_node`, `onto_plan`, `drag_words`, `dropped`, `drop_plan`, `put_onto`, `insert_node`, `insert_effect`, `thumb_wants`, `tint`, `cable_tints`, `wire_px`, `is_pad_node`, `sprout_pin` (a cable let go in EMPTY canvas: the add menu opens there, searched, and what it adds is wired back to the pin the cable came from — the one port that fits taken outright, several asked through the stub's own port picker, and a node that can take nothing from that pin left where it was asked for with the refusal on the head; `_sprout_drag` / `_sprout_menu` / `_sprout_settle`), `add_pressed` / `over_canvas` (**A** over the canvas opens that same add menu at the pointer, no click — `ADD_KEY`, no row in `routing.keymap`, and a row the owner learns onto A takes it back); `Renderer.want_wire`, `wire_texture`; `node_pads` (a node kind's declared pads, `params.NODE_PADS`: a point cloud's pan is one XY pad among the generic param rows, drawn y-reversed like the shape's position), `node_pads` (a node kind's declared pads, `params.NODE_PADS`: a point cloud's pan is one XY pad among the generic param rows, drawn y-reversed like the shape's position), `pad_pan`, `_zoom_now` (the trackpad: two fingers pan the canvas and a pinch zooms it through `pinch.py`, one at a time, because macOS makes a touch a scroll or a magnify and never both; with `[trackpad] multitouch` on, `multitouch.py` reads every contact under that arbitration and one gesture does both — `docs/DEBT.md: private-multitouch`) | `graphview` imports no imgui (`tests/panel/test_import_walls.py::test_the_edit_layer_imports_no_imgui_and_no_panel_library`); one table for the route rows and GRAPH (`tests/panel/test_routing_and_graph.py::test_a_route_added_on_routing_is_a_cable_on_graph_next_frame`); every edit through the table's own calls or a `graph` section read back (`tests/graph/test_editor_routes.py`, `tests/graph/test_windows_and_the_bus.py`); the APC40 drawn, never changed; a thumbnail is made only for a wanted node and moves no output pixel (`tests/render/test_graph_pictures.py`); the shape's wireframe is drawn only while asked for, freed a second after, and moves no output pixel (`tests/render/test_graph_pictures.py`); no cable runs backwards across areas; a node the sprout menu adds is wired back to the pin the drag came from, or its ports are asked (`tests/graph/test_editor_sprout.py`); the canvas's keys fire bare only, A only with the pointer on the canvas (`tests/panel/test_layout_and_keys.py`) |
| `graphmodel.py` | GRAPH's model as values: the nodes, ports, cables, bundles, groups and interface clusters the edit layer builds (`VPort`, `VNode`, `VCable`, `View`, `VBundle`, `VGroup`, `VCluster`), the values a client's view names what each stands for by (`NodeRef`, `RowRef`, `SubRef`, `ModRef`, `WireRef`; `is_a`, `class_names`, `row_key`), the type and pin words, the canvas's units (`SCALE`, `COL_W`, `ROW_H`, `HEAD_H`, `BAND_AIR`, `GAP`), and the pure words on pins and the view (`wiring`, `readings`, `real_pin`, `stub_pin`, `node_of`, `folded`, `folded_clusters`, `visible`, `sections`, `scene_links` …), a collapsed node's lines (`summary`, `switch_pick`, `REACHES_NOTHING`, `FED_BY_NOTHING_LINE`), a layout map as a client reads it (`LayoutMap`), and GRAPH's words on a node, a cable, a menu and a refusal (`bundle_tip`, `onto_sides`, `onto_words`, `choices_words`, `splice_refusal`, `patch_pins`, `INSERT_MENU`, `STARTERS`, `CABLE_STARTERS`, `BANK_WORDS`, `NOTHING_TAKES`, `GROUP_NO_DELETE` …); a client's view as JSON and back (`View.to_json`, `View.from_json`: `view_json`, `from_view_json`, `Tables`, `value_json`, `json_value`), its readings and what moved of them (`view_readings`, `readings_diff`, `apply_readings`), and a client's copy kept from the engine's answers (`Held`) | `View`, `VNode`, `VCable`, `NodeRef`, `RowRef`, `WireRef`, `LayoutMap`, `is_a`, `row_key`, `wiring`, `summary`, `bundle_tip`, `onto_words`, `splice_refusal`, `Held`, `view_json`, `from_view_json` | a leaf of the standard library, the panel's to import (`tools/panel_reach.py`'s `PURE`; `tests/contracts/test_panel_reach.py`); `graphview` re-exports it; its type words are the render graph's (`tests/graph/test_model_values.py`) |
| `ui_graph_layout.py` | GRAPH's drawing aids: the canvas's flow layout of the nodes no layout map holds (`layout`, `auto_layout`, `flow`, a node's `height`, `THUMB_H`; a group one block of it, open or folded, and `regrouped`, what opening or folding a group moves, a `loose` one laid again; `nearest_free`, the spot a node that appears takes among those drawn) and the geometry a drop onto a cable is measured by (`cables_near`, `cable_near`, `drop_reach`, `bezier`) | `layout`, `auto_layout`, `flow`, `height`, `regrouped`, `loose`, `nearest_free`, `cables_near`, `drop_reach`, `THUMB_H` | a panel module: reads the client's view and `graphmodel`'s canvas units and a collapsed node's lines (`graphmodel.summary`), and nothing of the engine |
| `surface/graphread.py` | GRAPH's read (`Surface.graph`, and `Surface.graph_json` as JSON sent only as far as it moved, `read_json`): the edit layer's view of a client's deck and its copy as values, kept per client and deck, built again when what they are made of moves, else refreshed in place; a group of it by value (`Surface.group`) and what its take-over chip would do (`Surface.take_over`) | `read`, `group`, `take_over`, `device_list`, `KEPT` | imports `graphview`, `devices` (what a group waits for) and `surface.gamepads` (the pad the panel draws, a gamepad node's `primary`) |
| `control.py` | the headless analyzer controls: the analyzer a desk controls (`Control.lst`, the lowest id's) and each analyzer's open band (`sel`), adding (in frequency order, `add_band`, or after the last through the layout param, `append_band`), removing and moving its bands, its band patch — opened, reloaded, saved — and a band's reset; `forget` clears a role's patch, landed values and open band when a new analyzer takes it | `Control` | a band patch names no analyzer and lands on whichever opens it, layout first, one step on that analyzer's own stack (`undo.push_device`); a band's reset goes to what the analyzer's current patch landed and never changes the layout (`tests/audio/test_band_controls.py`) |
| `library.py` | the library root (`Library.home`) and the machine home (`Library.machine`), document kinds (loadable patches; patches, spawned never loaded), module presets (none for `NO_PRESETS`: fx, hands), the meta controller (`MetaState`: `to_meta`, `live`, `_take_meta`, `device_entries`, `mark`; `Library.offer_meta`, `close_meta`; it takes its state in an install file's shape, DEBT `meta-state-in-an-install-files-shape`), the bank, the trash — one tier: nothing ships, every loadable patch deletable and renameable | `Library`, `MetaState`, `DeckMetaState`, `Marks`, `SLOTS`, `RENAMABLE`, `to_trash`, `next_name`, `path_slug`, `bank_doc`, `PATCHES`, `read_patch`, `save_patch`, `NO_PRESETS`; GRAPH's layout maps (a loaded patch's `layout`, the meta controller's `meta.layout`: the positions and those the engine suggests for a node a client adds), `gave_layout` (a load moves the map's `layout_serial`, never to a number handed out before: every panel takes the file's; `Marks` and `MetaState.mark` carry the serial, so an undone load gives each panel its arrangement back), `written_layout` (what a save writes: the saving client's, `saving`, a layout a batch carries `carried`, else the one a panel last told the engine, `keep` (the verb ``keep_layout``), else the engine's map; the dirty dots compare the same; a saver is handed the map as a client reads it, `layout_map`, named by its owner's `layout_token`) | a file is copied to the trash before it is overwritten or deleted; a panel's node drag never writes a layout map (`tests/graph/test_layout_per_panel.py`, `tests/library/test_layout_saved_by_a_panel.py`); a load never rewrites the meta controller's store; every write is atomic; a shared library missing at launch is never created and refuses every write; never imports `config` (`tests/library/test_trash.py`, `tests/library/test_what_a_load_replaces.py`, `tests/library/test_shared_folder.py`) |
| `interfaces.py` | the audio interfaces the build knows as groups: one analyzer per input, its `source` the interface's detected role (`Interface.source`, `devicecatalog.audio_role` of the name the system lists it under); `tools/interface_groups.py` writes them into a library | `Interface`, `INTERFACES`, `by_slug`, `analyzers_of`, `group_doc` | the meta controller's side of the patch wall (`tests/contracts/test_walls.py`); every group passes `patches.check` (`tests/graph/test_device_groups.py`) |
| `bandrig.py` | a band on one interface as groups (an analyzer per microphone, whole and by section, each `source` the interface's detected role, `source_of`) and the loadable look that gives each player their own params of the shape; `tools/band_rig.py` writes them into a library, whole and `--rehearse` (every analyzer on one BlackHole 16ch by `REHEARSAL`: a stereo insert tapped on both sides at half gain), and prints FL's routing; `tools/band_soundcheck.py` meters each analyzer's taps from the interface | `Mic`, `SECTIONS`, `MICS`, `ROUTES`, `REHEARSAL`, `group_doc`, `look_doc`, `routes_of`, `analyzers_of`, `source_of`, `taps_of` | a group holds analyzers (`groupmeta`) and no rows (`patches.check` refuses a row that involves no member), so the routes are the look's; no two routes share a target (§3.5); every group passes `patches.check` and the look loads (`tests/graph/test_band_rig.py`) |
| `loadable.py` | the loadable patch document kind: values, routes, desk, macros, the `graph` section (nodes and wires), the modifiers, the banks' membership (`lfos`, `envs`), the GRAPH page's layout, and since plan 40 its `groups` (written only when one exists); since plan 64 its `dive` (written only while the view is inside a fractal, no schema of its own: row 889) and its `fractal` settings (only for a fractal look: row 902); every save `schema.SAVE_SCHEMA`, the one schema a load reads (`schema.refusal`: any other refused whole, in words) | `LoadedPatch` (`load`, `load_doc`, `document`, `signature`, `layout`, `live_groups`, `settle_groups`, `group_high`, `parts`, `banks`), `SAVE_SCHEMA`, `VERSIONS`, `GraphSection`, `GRAPH_KEY`, `MODIFIERS_KEY`, `LAYOUT_KEY`, `GROUPS_KEY`, `DIVE_KEY`, `FRACTAL_KEY`, `read_groups`, `group_entry`, `merge_modifiers` | a load lands every performance base and replaces every performer row, never a shared meta param; a route onto a non-modulatable param is dropped with a note; an older file is refused, nothing landed and the file untouched (`tests/library/test_what_a_load_replaces.py`, `tests/library/test_old_files_refused.py`) |
| `config.py` | this Mac's config: the machine store's namespaces `SECTIONS` (`library`'s `path`, `output` with its outputs keyed by number, `record`, `dream`, `trackpad`, `totem`, `segment`, `poi`) read at a launch and checked, defaults filled in; no device: devices are detected and checked by `deviceentry`; the migration's reader of an older file (`read_toml`, `loads`, `older_form`, DEBT `config-toml-reader`) | `DEFAULTS`, `SECTIONS`, `load`, `numbered`, `read_toml`, `loads`, `from_sections`, `older_form`, `screens`, `number` | a bad value is its default with a note, never a raise (`tests/library/test_config.py`) |
| `undo.py` | undo and redo with no write hook; three stacks, one per `Deck` scoped to its loadable patch (`only`) and the meta controller's, and one more for each device with settings of its own (an analyzer device: `deck.DeviceStacks`, its params alone, its band layout as what is loaded), and `here` says which ⌘Z reaches | `Undo` (`beside`: state a restore of the camera carries, row 1018; `watches_reg`), `watched`, `alike`, `own` (a base with the `Param.follow` moves made since put on, row 1018), `install`, `install_meta`, `install_device`, `device_stack`, `push_device`, `DEVICE`, `here`, `where`, `push`, `push_on`, `push_meta`, `landed` and `look` (a client's command: its step closed when it lands, and the watcher brought up to date before a client's undo), `Undo.glide` / `unglide` (a client's ramp read at its target), `by_hand`, `on_air`, `takes_back`, `SETTLE_S`, `LIMIT` | a leaf but for its words, `undospec` (`tests/undo/test_safety_net.py::test_undo_imports_nothing_from_the_package_but_its_words`); §3.2 (`tests/support/undo`) |
| `groupwords.py` | what the panel calls a param group where that is not its saved key (wave 4 AZ, rows 737–738) | `GroupWords`, `GROUPS`, `group_word`, `group_title`, `group_part`, reached from `undo.py` through `Registry.group_word` | a leaf of the standard library, the panel's to import (`PURE`); `tests/audio/test_analyzer_words.py` |
| `devices.py` | the device registry: the protocol, the ports, today's devices (MIDI, the pad, the bridge, `midi-out`), the point-cloud type, file and device, the list's open / retry / watch / close | `Device`, `Port`, `Context`, `Base`, `OffDevice`, `RefusedDevice`, `MidiDevice`, `PadDevice`, `BridgeDevice`, `MidiOutDevice`, `CloudDevice` (`tracker`, `body`), `PointCloud`, `CloudFile` (`picture`, `gravity`), `CLOUD_VIEW_KEYS`, `write_clouds`, `read_clouds`, `kinds`, `make`, `DeviceRegistry` (`poll`, `feed`, `send`, `continuous_schemes`, `row_schemes`, `midi_roles`, `primaries`, `wants`, `sink_ports`, `clouds`, `body`, `lines`, `watch`, `apply`, `said`), `retry_after`, `WATCH_FRAMES`; what a loadable patch wants (plan 40, §3.11): `wants` → `Want`, `wants_for`, `want_words`, `want_lines`, `missing_chip`, `wanted_lines`, `arrival`, `SCHEME_ROLE` | the one importer of every adapter module, each inside its device's `open` (`tests/host/test_boundary.py::test_importing_app_leaves_every_gated_adapter_unimported`); one device's exception never stops the frame; two enabled devices never feed one Router key — a second pad publishes under its role, a second hands device is refused (`tests/devices/test_entries_and_list_changes.py`) |
| `feedsource.py` + `camerasource.py` + `ndisource.py` + `syphonsource.py` + `media/feeds.py` + `media/syphon.py` | the programs that read this computer's cameras and Syphon servers, and the network's NDI senders. Each offers `feeds:<kind>`, which looks for feeds only while the engine asks, and a source for each feed on a thread of its own, connected to only while a channel holds it, whose pictures (RGBA, at most 1280×720) come on a port for each size. `media/feeds.py` is the engine's end: the kinds list the feeds whose sources are there, any computer's cameras and this one's NDI | `feedsource.Feeds`, `Feed`, `Looker`, `Reader`; `camerasource.Cameras`, `CameraReader`, `MODES`; `ndisource.Senders`, `NdiReader`, `ids_for`; `syphonsource.Servers`, `ServerReader`, `Shown`; `feeds.HubKind`, `LinkReader`; `syphon.SyphonKind`, `SurfaceSource` | the real program killed while its feeds are held, in `tests/media/test_live_feeds.py` |
| `surface/controller.py` | a controller's hand on the engine: a desk's, a pad's, the hands' and an OSC sender's writes as commands in the `controller` role, and an armed Learn completed by one | `Hand` (`do`, `move`, `press`, `let_go`, `nudge`, `on`, `bye`), `On`, `Door`, `Bare` | names no device; `tests/surface/test_controller_role.py`, `tests/contracts/test_one_way_in.py` |
| `padsource.py` + `padwire.py` + `padlink.py` | every pad of this computer read by one program, whichever road it takes: hidapi (`pads/hid.py`), a wired 360 pad by libusb, the rest by GLFW (the Xbox map, or a Sony map without hidapi), which that process starts for itself with no window. Each is a source `pad:<USB id>/<road><which> <name>`, held only while the engine asks: a button each, so that a press and its release between two frames are both met; the gyro's turn a total, so that no report is lost; its outputs a port that goes out. `padlink` is the engine's end, a reader as `gamepad.Pad` borrows one | `PadSource`, `Bus`, `offered`, `main`; `padwire.UsbPad`, `WiredPad`, `GlfwPad`, `decode`; `padlink.PadHub` (`take`, `release`), `RemotePad` | the program imports nothing of the engine's but `channelnative`, `usbbus` and `pads/`; the real program killed with a button down, in `tests/devices/test_pad_source.py`. `tools/local_pads.py` is the same source with no channel between |
| `leapsource.py` + `handslink.py` | the program that holds Ultraleap's tracking service (`hands/leapwire.py`), the source `leap:0` while it sees a tracker: each hand's features and skeleton the newest, each pinch a button; `handslink` is the engine's end, what `hands.core` reads its frames from | `TrackerSource`, `main`; `RemoteHands`, `LOST` | the service's library is imported in the program alone (`tests/devices/test_hands_leap.py`) |
| `osc.py` + `oscin.py` + `oscsource.py` | an OSC sender as a device: axes fed under the role, hits as rows, each write by the device's hand (`surface/controller.py`). The socket is the program `oscsource`'s: the engine says which it wants (`osc:in`), and each is a source `osc:<role>` whose axes are values, newest first, and whose other messages all arrive, in order; `oscin` is the engine's end | `OscDevice`, `Layout`, `TIMEOUT_S`, `DEFAULT_PORT`; `oscin.Listener`; `oscsource.OscSource`, `Sender` | `pythonosc` only in the program; only this module and the kind table name the device (`tests/devices/test_osc.py`, `tests/devices/test_osc_source.py`) |
| `jointfeed.py` | the first person's joints as route lanes (`people:first/r_wrist.x`, the grammar plan 110 §5 proposes for people lanes, 0–1 about a `centre` and a `reach` in metres): `JointLanes` holds and reads them; `kinect2.Kinect2Device` publishes them under its `people` scheme while its setting `lanes` is on (`devices.<role>` in `machine.json`, with `lanes_x`, `lanes_y`, `lanes_reach`), asking for the people while it is | `JointLanes`, `MIN_PERSON`, `MIN_CONFIDENCE` | `bodyspec` and `devices.Port`; no device entry of its own, a detected Kinect is the device |
| `surface/wire/server.py`, `surface/wire/client.py` | the control API over ZeroMQ on one machine: the server as a `control` device read in the scene-setter slot (the token file, `hello`, the requests, `picture` answered with a server's name, `Surface.share_picture`; the events and feeds published, the ingest read) whose lanes it feeds in the feed slot, a Python client of the protocol for a language controller, and the wire's JSON (`encode`, `decode`, `unfit`, which need no socket: orjson's, UTF-8, falling to the standard library's `json` for what orjson writes or reads otherwise, so a message reads back as `encode_json`'s, the standard library's, does), which the server and the panel's side (`remote`) send with; `tests/panel/` runs over the real transport on CI (`HYPERSPACE_WIRE=1`, `tests/support/wire.py`), which puts every panel call and answer through (GRAPH's read as `Surface.graph_json` into a `graphmodel.Held`, as a client in another process reads it) or a plugin (`patch_out`, `patch_in`, `describe` by `ids`) | `ControlDevice`, `Server` (`ingest`, `lanes`, `unkeyed`, `unread`), `Session` (`key`, `prefix`), `DIR`, `DISCOVERY`, `OWNER`, `QUIT_OWNER`, `QUIT_NONE`, `MAX_MESSAGES`, `READ_MS`, `MAX_BYTES`, `MAX_REQUEST`, `MAX_COMMANDS`, `PROBE_S`, `INGEST_ROLES`, `MAX_INGEST`, `INGEST_MS`, `INGEST_HWM`, `KEY_LEN`; `Engine` (`ingest`, and `picture` among its requests), `Reply`, `command`, `discovery`; `encode`, `encode_json`, `decode`, `unfit` | no `zmq`: the sockets are `channelnative.Intake`'s; the client imports nothing of the engine's; the core imports neither but through the kind table (`tests/surface/test_wire.py`, `tests/host/test_boundary.py`) |
| `actionlog.py`, `surface/actions.py`, `ui_actions.py` | the log of what the person does at the panel (§1, "The action log"): the file and its records; the `actions` verb and what each landing gives the log; its controls | the writer's thread touches the disk, the frame never does; a log that raises stops and no batch or key stops with it (`tests/surface/test_action_log.py`) |
| `ingest.py` | the lanes the control API's clients feed (`control:<prefix>.<lane>`, reserved): a store the wire's ingest writes each value into and the control server publishes in the feed slot, every deck alike; a lane made by its first value (a `LANE` name, at most `MAX_LANES` an owner), holding its last, let go by a null (it reads NaN, so its rows stop acting and their params are on their bases, until its next value; a null never makes a lane), gone with its owner, never saved and never an undo step; stale once no value has reached it for `STALE_S` or it is gone (`stale`, which the control device answers for the routing read, `ControlDevice.lane_stale`, so a route row on it dims and says "stale"); latest wins, an older host time never replacing a newer; an armed Learn completed by a lane moved `LEARN_TRAVEL` since the arm began, as the param's fader when its owner's lanes are faders (a DAW plugin's) | `Lanes` (`put`, `drop`, `fader`, `begin`, `stale`, `publish`, `learn`, `ports`), `unpublish`, `SCHEME`, `MAX_LANES`, `LANE`, `STALE_S`, `LEARN_TRAVEL` | imports `devices` only; the surface package calls no `feed`, this module does (`tests/surface/test_protocol.py`, `tests/surface/test_wire.py`) |
| `surface/blob.py` | the loaded patch as one blob, out (`patch_out`) and back in (`patch_in`, one undo step, off air unless `air`, refused whole when its schema is another build's), and what a client draws of it with the snapshot (`loaded`): what a DAW plugin keeps inside its host's project (`docs/plans/assets/104-engine-boundary/plugin-needs.md`) | `VERBS`, `PATCH_MAX`, `check`, `loaded` | `schema`, `library`, `loadable.dumps`, the package's `library` and `refusal`; the surface duck-typed (`tests/surface/test_patch_blob.py`) |
| `browser/bridge.py` | the browser bridge (the component above): the HTTP server and its checks, one `Session` per browser on a thread of its own, the WebSocket's frames through `websockets`' sans-I/O protocol, and `main`, `python -m hyperspace.browser.bridge [--dir] [--port] [--role] [--open]` | `Bridge` (`url`, `start`, `close`, `hello`, `session`), `Session` (`ask`, `take`, `end`), `Handler`, `main`, `wire`, `refusal`, `HEADER`, `SUBPROTOCOL`, `EVENT_MAX`, `IDLE_S`, `MAX_SESSIONS`, `SNDBUF`, `CLOSE_S`, `OPS` | imports nothing of the engine's and the app imports none of it (`tests/surface/test_browser_bridge.py`, `tests/host/test_boundary.py`) |
| `kinect.py` | an Xbox 360 Kinect as a device: its pictures from the program that holds it (`kinectlink.RemoteSensor`), its cloud made on a thread of its own (what is the model's — its kind and media kind, picture size, focal length to start from, sink channels, `Options`, and how a request and a placement are checked — is on `KinectDevice`'s class, so `kinect2.Kinect2Device` is another model by these alone): `cloud:<role>` and the pictures `kinect:<role>/depth`, `/color` and `/ir`; `request` (a FIFO the thread serves; the pane's asks reach it as the control API's `request` command) and `telemetry` (a frozen snapshot) are the only way in to the sensor; the on-air patch's crop quads (`set_crop`, `crops`) cut the depth picture first, so the cloud, the pictures and the tracker's offer never see what they hide, and the radar is measured both as the sensor gave it and cut; each cloud offered, with its depth picture and gravity, to the device's body tracker while asked; the frame loop's trackers are made, closed and offered through three hooks a model may extend (`_new_trackers`, `_close_trackers`, `_find_people`), and on the 360 `_find_people` does nothing: the 360 finds no people. Measured on a model 1414: libfreenect's depth picture is the camera's own view, not mirrored (a person's left hand at the picture's right); the accelerometer's x and z both run against the unmirrored cloud's (`skeleton.up_from_accel`); frames lost on USB show as libfreenect's "Isochronous transfer error" / "Lost too many packets" and as gaps in the camera's own frame clock, which `tools/kinect_profile.py` times beside the device loop's own steps | `KinectDevice` (`request`, `place`, `telemetry`, `tracker`, `body`, `_new_trackers`, `_close_trackers`, `_find_people`), `Telemetry`, `deproject`, `depth_picture`; `Options`, `placed`, `check` and the sensor's numbers, from `kinectspec` | loads no library of the sensor's; only `devices.kinds()` names the device (`tests/devices/test_kinect.py`) |
| `kinect2.py` | an Xbox One Kinect (Kinect v2) as a device of its own kind, `kinect2`: `KinectDevice` with this model's sensor, spec and media kind (`size`, `focal_guess`, `sink_channels` none, `options_type`, `check_request`, `check_place`), so `cloud:<role>`, the pictures `kinect2:<role>/depth`, `/color` and `/ir`, and its own `/people` (`more_pictures`: the infrared as the people's model was given it, cut by the depth; holding it asks for the people), the crop, the body tracker, `request`, `place` and `telemetry` are the 360's; the colour stream started with the sensor and only shown or hidden; the colour camera's exposure and the LED as requests; the people tracker beside the body tracker (`people_tracker`, made and closed with it, `people`): the infrared sent with every depth picture while the people are asked for (`RemoteSensor.ir_wanted`), whatever video is shown, and offered with that depth as the people's picture (`people_picture`, `_find_people`); no motor, no accelerometer | `Kinect2Device` (`people_tracker`, `people`, `people_picture`) | imports `kinect`, `kinect2spec`, `peopletrack` and `skeleton`; only this module and the kind table name the device (`tests/devices/test_kinect2.py`) |
| `cropquads.py` | crop quads as values: rectangles (centre, width, height, yaw, pitch, roll) in a depth sensor's own frame (x to its right, y up, z its depth; not the cloud's, so `centre` and `mirror` do not move them), their axes and corners; a quad as the sensor sees it, a `surfaces.Quad` (`image`); a cloud node's `crop` read, checked and written | `CropQuad`, `read`, `refusal`, `row_of`, `image`, `MAX_QUADS`, `SIZE`, `REACH`, `TURN` | a leaf of the standard library, the panel's to import (`tools/panel_reach.py`'s `PURE`; `tests/contracts/test_panel_reach.py`) |
| `crops.py` | what crop quads hide: a reading whose ray passes through an `on` quad and lies beyond it is dropped, on points (`keep`) and on a depth picture as a per-pixel far limit made once per set of quads (`limits`, cached) and one comparison a frame (`cut`); the quads themselves are `cropquads`', named here too. The quads are the patch's, on the cloud node (`graph.CloudAt.crop`); each frame the on-air deck's are handed to the devices they name (`app.on_air_crops` → `DeviceRegistry.crop` → `set_crop`) | `keep`, `limits`, `cut`, `NONE_MM`, and `cropquads`' names | a leaf: numpy, the standard library and `cropquads`; the patch layer's, imported by the meta controller's devices (`tests/devices/test_kinect_crop.py`, `tests/contracts/test_walls.py`) |
| `kinectspec.py` | the Xbox 360 Kinect's numbers (the depth picture's size and focal length, the radar's range and columns, the bounds of the tilt, the infrared brightness and the exposure, the LED's colours, the flags, the video streams, the placement's settings); an entry's settings checked (`Options`) and a placement changed for this run (`placed`); `check`, a request's value made right or why it is refused | `Options`, `placed`, `check`, `W`, `H`, `FOCAL`, `RADAR_RANGE`, `RADAR_COLS`, `TILT_MAX`, `IR_MIN`, `IR_MAX`, `EXPOSURE_MIN`, `EXPOSURE_MAX`, `LEDS`, `FLAGS`, `VIDEO`, `PLACEMENT` | a leaf of the standard library, the panel's to import (`PURE`) |
| `kinect2spec.py` | the Xbox One Kinect's (Kinect v2's) numbers (the depth picture's size, a focal length until the sensor says, the working range, whether libfreenect2's picture is a mirror image, the infrared's white, the colour camera's exposure, gain and compensation bounds, the LED's settings, the video streams, the pipelines, the placement's settings); an entry's settings checked (`Options`: `serial`, `index`, `pipeline`, `filters` beside the placement and `colors`) and a placement changed for this run (`placed`); `check`, a request's value made right or why it is refused | `Options`, `placed`, `check`, `W`, `H`, `FOCAL`, `SPEC_RANGE`, `FLIPPED`, `IR_WHITE`, `EXPOSURE_MIN`, `EXPOSURE_MAX`, `GAIN_MIN`, `GAIN_MAX`, `COMPENSATION`, `LEDS`, `VIDEO`, `PIPELINES`, `PLACEMENT` | a leaf of the standard library, the panel's to import (`PURE`) |
| `apc40spec.py` | the APC40 mk1's protocol numbers (every note and CC, the LED velocities and ring styles), the velocities a row's light takes (`blink_of`, `filled_of`, `shade_of`), Akai's name for each control and the layout the desk diagram draws (`Control`, `LAYOUT`, `controls`, `glyph`, `named`, `FINE`); `apc40` re-exports every name | `LAYOUT`, `LAYOUT_W`, `LAYOUT_H`, `controls`, `glyph`, `named`, `control_name`, `filled_of`, `shade_of`, `FINE` | a leaf of the standard library, the panel's to import (`PURE`) |
| `bodyspec.py` | a fitted body's joints by name and by index, the heights a person may be, the most a term of the fit's cost may weigh, the tubes the body is made of and the fit's cost terms by name and label (`skeleton` holds its terms to them) | `JOINTS`, `J`, `NJ`, `HEIGHT_MIN`, `HEIGHT_MAX`, `HEIGHT_DEFAULT`, `WEIGHT_MAX`, `TUBES`, `TERMS` | a leaf of the standard library, the panel's to import (`PURE`) |
| `paramspec.py` | the words a param's description and id are spelled in: its kind, how the panel draws a continuous one, the detents across an untapered range, the shape's rotation planes (name and axes, the table `geometry` turns by), a pan's flipped axis, the group black is clear's knobs sit in and a hands guide node's kind; `params` re-exports each | `Kind`, `Widget`, `RAW_STEPS`, `PLANES`, `PLANE_NAMES`, `PAN_FLIP`, `KEY_GROUP`, `GUIDE_KIND` | a leaf of the standard library, the panel's to import (`PURE`) |
| `nodespec.py` | the words a graph node is named by: the kinds whose ids the panel spells, an instances node's keys, the kinds a mover may hold (the words a `movers` read takes), node mode's colour and the shape's points' red, a switch node's inputs and the words for an effect fed by nothing, the meta controller's own render nodes and the canvas's params, and node mode's refusal of a node with no params; `view`, `graph`, `outputs`, `nodemode` and `graphview` re-export them | `SHAPE_KIND`, `PATTERN_KIND`, `CAMERA_KIND`, `INSTANCES_KIND`, `INSTANCES_KEYS`, `GRIP_KINDS`, `POSE_KINDS`, `NODE_MODE_RGB`, `RED`, `SWITCH_PORTS`, `FED_BY_NOTHING`, `WIRE_ITS_INPUT`, `ALL_OUTPUTS`, `GROUND`, `CANVAS`, `CANVAS_ON`, `CANVAS_ALPHA`, `CANVAS_ALPHA_ID`, `CANVAS_FIT_ID`, `CANVAS_FITS`, `NODE_MODE_NO_PARAMS` | a leaf of the standard library, the panel's to import (`PURE`) |
| `learnspec.py` | Learn's words: a pair's two wants, the one-controller want's mark, a band lane's push depth, the answers to a pair that overlaps a mapping and where a meta row's step is; `learn` keeps its names over them | `PAIR_WANT`, `PAIR_SPRING_WANT`, `PAIR_WANTS`, `ONLY`, `LANE_DEPTH`, `KEEP_BOTH`, `TAKE_OVER`, `CANCEL`, `META_UNDO` | a leaf of the standard library, the panel's to import (`PURE`) |
| `undospec.py` | undo's words and numbers: the quiet time that ends a step and the names `undo.where` gives the player board's stack and a device's own; `undo` keeps its names over them | `SETTLE_S`, `BOARD`, `DEVICE` | a leaf of the standard library, the panel's to import (`PURE`) |
| `routespec.py` | a route's words: the performer ops, a modifier's kinds and the keys of the octave a pitch falls on (`keys_at`, which the modifier runs by and the wheel lights by); `routing` and `modifiers` keep their names over them | `TURN_OP`, `MOD_OPS`, `MODIFIER_KINDS`, `KEYS`, `keys_at`, `loudness_of` | a leaf of the standard library, the panel's to import (`PURE`) |
| `modspec.py` | the modulators' and the clock's words: each one's group, the LFO's syncs and rest, an envelope's modes, stages and stage-time range, the sequencer's lane envelopes, the clock's meters; `lfo`, `envelope`, `sequencer` and `tempo` keep their names over them | `LFO_GROUP`, `LFO_SYNCS`, `LFO_REST`, `ENV_GROUP`, `ENV_MODES`, `GATE`, `ONE_SHOT`, `STAGES`, `IDLE` … `RELEASE`, `T_LO`, `T_HI`, `LANE_ENVS`, `SEQ_GROUP`, `TEMPO_GROUP`, `CLOCK_SCHEME`, `METERS` | a leaf of the standard library, the panel's to import (`PURE`); a modulator may import it (`tests/modulators/test_boundary.py`) |
| `machinestore.py` | this Mac's one preference file, `<machine>/machine.json`: a namespace per owner, read leniently, written whole under a lock; a file of another schema reads as empty and is never written over | `FILE`, `SCHEMA`, `OWNERS` (`LIBRARY`, `META`, `DEVICES`, `COMPUTERS`, `PANEL`, `WINDOWS`, and `CONFIG`'s: `OUTPUT`, `RECORD`, …), `read`, `write`, `keep`, `StoreError` | a leaf of the standard library, on neither side of the panel's wall (`SHARED`); nothing cached, so read at a launch or an edit, never every frame (`tests/library/test_machine_store.py`) |
| `metastore.py` | the meta controller saving itself: the `meta` namespace of this Mac's store read whole with every key its type (`read`), and a `Saver` that takes the state as often as it is offered and writes it on a worker `SAVE_S` after the last change, and at `flush` (quit) | `KEYS`, `SAVE_S`, `read`, `Saver` (`seed`, `offer`, `tick`, `pending`, `flush`, `error`) | a leaf but for `machinestore`; the frame thread never writes (`tests/library/test_meta_controller_saves_itself.py`) |
| `libraryspec.py` | the library's words: the document kinds a command names by group, the groups with no module presets, the error a library call raises; `library` keeps its names over them | `LOADABLE`, `PATCHES`, `PLAYLISTS`, `NO_PRESETS`, `LibraryError` (and `INSTALLS`, DEBT `meta-state-in-an-install-files-shape`) | a leaf of the standard library, the panel's to import (`PURE`) |
| `hands/spec.py` | the hands' words and numbers: the tracker's group and sides, its features and their units, the room lanes, the digits, the grab's thresholds, the sweep's margin, an axis's feel params, the tracking modes' bases (the one table: `ghost.basis` reads it through `hands.room`), the room's mirror and the levelling switch by their ids; `hands.core` and `hands.room` keep their names over them | `GROUP`, `MIRROR`, `LEVEL_DRAWN`, `SIDES`, `FEATURES`, `ROOM`, `DIGITS`, `GRAB_CLOSE`, `GRAB_OPEN`, `BOX_MARGIN`, `SHAPE_PARAMS`, `MODES` | a leaf of the standard library inside the instrument, the panel's to import (`PURE`) |
| `media/spec.py` | media's words: a source's statuses, the files a still and a video open, a channel's bin and its empty entry, how long a stopped live feed holds, the panel picture's word with no GRAPH canvas; the media modules keep their names over them | `READY`, `FETCHING`, `MISSING`, `LOST`, `STILL_EXT`, `VIDEO_EXT`, `BIN`, `EMPTY`, `LIVE_HOLD_S`, `OFF_PAGE` | a leaf of the standard library, the panel's to import (`PURE`) |
| `skeleton.py` (plan 94) | one person's skeleton fitted to a point cloud: fifteen joints and fourteen tubes, the pose as the joints' positions; the cloud isolated — the floor from gravity (a flat band with nothing under it, refitted as a plane), then with the depth picture the nearest part standing in front of its surroundings (split at depth jumps and flying-pixel ramps; parts in front of it and touching it join; a part along the picture's sides is the room, and with no part in front there is no person; a blob bigger than a person is cut to the tracked body's surroundings), without a picture the largest voxel blob — and reduced to voxel centroids; a body cut by the picture's bottom or top edge is sized at the default height (hung from its head when only the feet are out), and a tube outside the picture is unseen, not in empty air; composable weighted terms (`TERMS`: centroids → tubes, tubes → data, free space, bones, limits, collisions, prediction, rest, speed) settled by a fixed budget of damped Gauss–Newton steps; a limb search; seeding, coasting, losing and re-seeding; synthetic people drawn into depth pictures | `Skeleton` (`step`, `seed`, `reset`), `Body`, `Fit`, `Suggestions`, `Term`, `TERMS`, `WEIGHTS`, `settle`, `search_limbs`, `reduce`, `Reduced`, `floor_height`, `floor_plane`, `foreground`, `voxels`, `largest_blob`, `up_from_accel`, `View`, `figure`, `figure_depth`, `rest_pose`, `TUBES`; `JOINTS` and the bounds, from `bodyspec` | numpy, `bodyspec` and `bodynative`, which its heavy parts ask where it is built; no state at module level but the constants handed to it (`tests/devices/test_body_skeleton.py`); the meta layer's (`tests/contracts/test_walls.py`) |
| `bodynative.py` + `native/hs_body/` | the body fit's heavy parts compiled: a Rust library with no dependencies, built by `tools/build_body.sh` into `native/hs_body/out/` and loaded with ctypes, which lets the interpreter lock go for each call. `skeleton.foreground`, `voxels`, `_near_tubes`, `search_limbs`, `settle` (over all of `TERMS`), `_confidence` and `_weak_limbs` ask it where it is built; the Python beside each says the same rule, is what the tests hold it to and is what runs without it. The floor (`floor_height`, `floor_plane`), a cloud without a picture (`largest_blob`) and a settle over other terms are Python's alone. | `built`, `foreground`, `voxels`, `near_tubes`, `search_limbs`, `settle`, `confidence`, `weak_limbs`, `scene`, `rules`, `Rules`, `ABI`, `say_why_not` | numbers and arrays cross and nothing else, each array's shape checked first; every constant is `skeleton`'s, handed over in `Rules`; what is chosen is the same exactly, a settled pose to within 1e-10 m; a rule changed in one is changed in both, and `ABI` moves with what crosses; a fault in it is an exception here, never a crash; imports numpy and nothing of the package (`tests/devices/test_body_native.py`, `native/hs_body/tests/`) |
| `channelnative.py` + `native/hs_channel/` | the input channel, a Rust library over ZeroMQ, built by `tools/build_channel.sh` into `native/hs_channel/out/` and loaded with ctypes; not optional: an engine without it opens no control server and says what to run. `link` holds the sockets, and a door of its own for other machines, encrypted by ZeroMQ's CURVE and open to the paired alone; `intake` the engine's end: a thread (``hs-channel``) that takes what comes as it comes, never takes Python's lock, and hands the frame all of it at one call, each client's in turn and bounded by client; it keeps each session's newest feed until its subscriber has it. JSON messages cross to `surface/wire/server.py` unread. A **source**'s messages (`wire`) come in by the same socket and are answered on that thread: `port` (what a source declares, and how each kind of data gives way while it waits), `clock` (the engine's time from a source's clock), `signals` (the two ends as state machines: epochs, numbers, acknowledgements, letting go of what a source that went held), `bulk` (pictures and sound: the newest picture of a port, sound in order with what was missed counted, and a window of pieces for each machine, shared by its sources), `window` (how many: what the quickest round trip lately holds, and one or two more), `pack` (a picture's steps from sample to sample, by zstd: lossless), `segment` (a source's pictures in POSIX shared memory: eight places, each held by the engine until it lets go, the name gone as soon as the engine has looked), `pair` (two machines made known to each other by a short code, over SPAKE2) and `source` (a program's end). Each source has up to three connections, for what is said, pictures and sound. A source is let in by the token in `control.json` or the owner's (`Intake.admit`); what each says goes to `sources.Hub`. `tools/channel_delay.py` measures a knob's delay over a slowed link beside pictures | `Intake` (`take`, `answer`, `reach`, `event`, `newest`, `forget`, `admit`, `set`, `say`, `shelf`, `apart`, and for other machines `listen`, `admit_machines`, `pair`, `pairing`), `keys`, `pair`, `Shelf` (pictures and sound, read on any thread), `Source` (`picture`, `sound`, `wanted`), `Port`, `Limits`, `WHY_NOT`; in Rust `Intake`, `Source`, `SourceEnd`, `EngineEnd` | ZeroMQ in `link` alone, Python in `ffi` alone; `signals` opens no socket and reads no clock, so its tests lose, repeat, delay and cut off every message of a run; shared memory is tried, never configured, and a picture comes the same by either road (`native/hs_channel/tests/`) |
| `bodytrack.py` (plan 94) | the body tracker beside each cloud device: latest-wins offers, fitted only while asked (`want`, `WANT_S`), in a spawned worker process that keeps the person (or on its thread, `process=False`), the `Body` published by one reference swap | `BodyTracker` (`want`, `wanted`, `offer`, `body`, `fit`, `reset`, `rate`, `drops`, `error`, `close`), `serve` | imports `skeleton` and the standard library; `offer` never blocks; cold for hot reload (live threads and a process) (`tests/devices/test_body_tracker.py`) |
| `people.py` | everyone a 2D body-pose model finds in a depth sensor's picture, in 3D: the picture first cut by its own depth (`cut_picture`: kept only where the reading and every one in a `kernel` × `kernel` square round it lie in `near`…the cut's far, no reading outside, the rest a fill, half the picture's mean by default; a separable erosion in numpy, about 0.5 ms or less on 512 × 424), so the model never sees a background past the far or what a crop quad hides; each joint's depth the median of a window of the depth picture under it (no reading skipped), dropped when unsure, unread, outside `near`…`far` or off the torso's depth, a person kept with enough joints; placed by `kinect.deproject`'s model; matched to the last frame's people by nearest 3D centroid within a gate (ids counting up, a track coasting a moment before it goes, the surest kept first); each track's joints smoothed by a one-euro filter; published in the body fit's fifteen joints, read as a fitted `skeleton.Body` is (`joint`, `confidence`, `joints`, `joint_confidence`, `state`) | `Pose`, `Settings`, `Found`, `Person`, `Tracks`, `lift`, `window_depths`, `cut_picture`, `in_range`, `cut_fill`, `FILLS`, `body_joints`, `first`, `POSE_JOINTS`, `P`, `NP`, `BODY_FROM`, `Look` | a leaf: numpy and `bodyspec`, no state at module level (`tests/devices/test_people.py`); a take's people with the cut and without measured by `tools/kinect2_people_take.py` (record, replay through the real `VisionPose`, a contact sheet); the meta layer's (`tests/contracts/test_walls.py`) |
| `peopletrack.py` | the people tracker beside each Kinect v2: latest-wins offers of a picture and its depth, run only while asked (`want`, `WANT_S`, from any thread), the picture cut by its depth before the model sees it while `settings.cut` (`people.cut_picture`, at `settings.cut_far`, else the offer's far; the lift reads the uncut depth), the picture the model saw kept as `given` (the Kinect v2 shows it as `kinect2:<role>/people`, holding which asks for the people), the pose model on the tracker's own thread (native, so the interpreter lock is free while it runs), the people published by one reference swap; the pose model a backend (`open`, `run`, `close` on that thread): `VisionPose`, Apple Vision's `VNDetectHumanBodyPoseRequest` put by name on the Neural Engine, else the GPU, else the CPU (`COMPUTE`), saying which (`device`), through a pooled `CVPixelBuffer` and one `VNSequenceRequestHandler`, each run in its own autorelease pool | `PeopleTracker` (`want`, `wanted`, `offer`, `unoffered`, `people`, `settings`, `reset`, `rate`, `drops`, `found`, `ms`, `cut_ms`, `given`, `device`, `said`, `error`, `close`), `VisionPose`, `pick_backend`, `new_tracker`, `VISION_JOINTS` | imports `people`, numpy and the standard library; pyobjc only inside `VisionPose.open`, on the tracker's thread; `offer` never blocks; cold for hot reload (a live thread) (`tests/devices/test_people_tracker.py`) |
| `hwload.py` | how busy the Neural Engine and GPU are, read without root from IOReport (`/usr/lib/libIOReport.dylib`): the Neural Engine's power, the GPU's power and its share of the last second out of `OFF`; IOReport keeps no busy share for the Neural Engine, so its power stands in. Sampled once a second on a thread of its own while asked (`Sampler.want`, a sample costs about 3 ms), stopping after `IDLE_S` unasked; read by the SYSTEM status (`surface.status.vision`) | `Sampler` (`want`, `load`), `Load`, `figures`, `SAMPLER` | ctypes and pyobjc inside the thread only; cold for hot reload (a live thread); off a Mac `said` says why (`tests/devices/test_hwload.py`) |
| `pads/` (plans 42, 46) | game controllers as one vocabulary: `models.py` a `Model` per kind of pad (its caps, its glyphs, which controls it has), the `controller =` rule and a pad's light by its player's place; `sony.py` the DualSense / Edge report format (input over USB, BT full and BT simple; calibration; output with the BT CRC; trigger effects); `nintendo.py` the Joy-Con / Pro Controller format (report 0x30 by position for the Wii-Remote hold, the flash's stick and sensor calibration and the rest's recentre, HD rumble and the player lights, the connect sequence); `gesture.py` the `touch:` and `motion:` lanes; `lanes.py` the axis and dial lanes (the raw axes' indices `AX_LX` …, a dial's sectors `DIAL` and the axes each stick's dial reads, `DIAL_STICKS`, which `gamepad` keeps its names over), the hat's bits, the Xbox buttons' names, the sticks' deadzone and what each control a source names is called; `layout.py` the face drawn per model, every control at its place with its glyph (`layout_for`, `control_in`, `paired_with`); `hid.py` the hidapi road (a reader thread per pad through its codec; the program's alone); `tape.py` a recorded pad, and the gyro summed (`Turn`); `frames.py` a pad's unit name, ports, outputs and calibration as both ends of the channel write them. A model's own controls are `Model.layout`, heard through `routing.layout_of` in place of the table's on those controls and asked of by `totem.skip_of` (what the totem holds off it) and `totem.own_layout`; `poi.no_position` says whose sensors move no position | `models.MODELS`, `HID_IDS`, `matches`, `may_be_hid`, `parse_spec`, `is_model`, `glfw_ids`; `sony.decode`, `calibration`, `update_version`, `output_report`, `trigger_block`, `Effects`, `Trigger`, `player_bits`; `nintendo.decode`, `calibration`, `recentre`, `setup`, `output_reports`, `rumble_bytes`, `AXIS_MAP`; `models.shown_model`, `nintendo_kind`, `pair_of`; `gesture.Touchpad`, `Motion`, `AxisMap`; `lanes.LANES`, `control_name`; `layout.LAYOUT`, `Control`, `layout_for`, `control_in`; `hid.HidPad`, `pad_devices`, `available`; `tape.TapePad`, `Recorder`, `codec_for` | `models`, `sony`, `nintendo`, `gesture`, `lanes` and `layout` are leaves (the standard library and each other), and the panel may call `models`, `gesture`, `lanes` and `layout` as it reads a constant (`tools/panel_reach.py` `PURE`, `tests/contracts/test_panel_reach.py::test_every_pure_leaf_imports_only_the_standard_library_and_other_pure_leaves`); `hid` imports `hid` only in a scan or an open (`tests/devices/test_pads_sony.py`, `tests/devices/test_pads_nintendo.py`, `tests/devices/test_pad_roles.py`) |
| `gamepad.py` + `bridge.py` | a pad in one vocabulary, borrowed from those whose sources are there (`Claims`, `padlink.PadHub`) or played from a tape; its axes fed as the `axis` lanes, its touchpad and sensors as `touch` / `motion` (`touch_lanes`, `motion_lanes`), its outputs taken as `Effects` (`send_effects`), the sticks' default steering job; the face drawn per model, which model and what a control is called it takes from the `pads` leaves (`layout.layout_for`, `models.shown_model`, `lanes.control_name`); the DAW bridge (`ext` lanes in, its sink rows out as MIDI) and the MIDI out port and gate the sinks share | `Pad` (`open`, `poll`, `close`, `publish`), `publish`, `steer`, `depth_ride`; `Bridge` (`receive`, `publish`, `send_values`, `reconnect`), `Sender`, `OutPort` | the pad never raises when absent; the bridge never writes a `Param` and is off by default (`tests/devices/test_pad_roles.py`, `tests/devices/test_sinks.py`) |
| `app.py` | the entry point: windows and outputs, construction order, the frame loop, the device registry and the dream gate; the media resolver (`MediaResolver`: the folder, the devices' feeds and the built-in `panel:graph`); the signal door (2026-11-11: `_install_quit_signals` makes Ctrl-C set `Quit.at`, which ends the loop, so a signal never unwinds the stack past the teardown, with a kernel alarm behind it for a teardown that wedges; SIGINT alone — SIGTERM stays the kernel's, since no Python handler runs while the main thread is wedged in a native call) | `main`, `Host` (`devices`, `adapters`, `pad`), `frame`, `Keys`, `Mouse`, `MediaResolver`, `close_all`, `Quit`, `_install_quit_signals`, `_arm_hard_exit`, `_restore_quit_signals`, `_draw_render`, `_open_devices`, `_open_dream`, `_command_line` (what a restart runs again: `sys.argv`, or the interpreter's own command line for a `python -c` launch) | §1 Host row, §2 (`tests/host/test_leaving.py`, `tests/host/test_keys_and_mouse.py`) |
| `daemon.py` | this user's one engine: its folder, its lock, its log, what it lays over the control entry | `folder`, `control_dir`, `log_path`, `hold`, `Held`, `holder`, `owner`, `alive`, `leftovers`, `control`, `no_display`, `ENV`, `LOCK`, `LOG`, `OWNER`, `TAKEN_WORDS` | the standard library only (`tests/host/test_daemon.py`) |
| `panelwatch.py` | the panel's place (`MODES`, `flags`) and the engine's watch on its panel process: started, started again after a crash with a growing wait and a cap, closed left closed, stopped at the quit, its events moved to the event feed once a frame | `Watch` (`start`, `restart`, `front`, `tick`, `read`, `close`, `step`, `targets`), `command_for`, `exit_words`, `flags`, `MODES`, `HERE`, `PROCESS`, `NONE`, `DEFAULT_MODE`, `FRONT_SIGNAL`, `CAP`, `CAP_S`, `BACKOFF_S` | the standard library only (`tests/host/test_panel_watch.py`; the kill test, `tests/host/test_panel_killed.py`) |
| `macapp.py` | the Mac app bundles that name the engine and the panel in the Dock, built into the environment by `tools/make_apps.py`: a console entry point (`app.run`, `panelmain.run`, `cli.run` for `hyperspace panel`) execs its own command line into its bundle's launcher, the same pid and pipes; a child starts as a plain Python (`sys.executable`) and enters its own. Never from `main`, so a caller in process is not replaced | `enter`, `inside`, `launcher`, `bundle`, `apps_dir`, `NAMES`, `ENGINE`, `PANEL` | a leaf of the standard library (`tests/host/test_app_bundles.py`) |
| `probe.py` | `hyperspace probe frames|panels|passes|state|stages|activity`: the SYSTEM page's frame-time ring (`frametimes.FrameTimes`, one `add` a loop pass, whole passes of the loop, swap and refresh waits included) summarised over the last seconds (mean, p50, p99, max, counts over 16.7 / 20 / 33.4 ms, the loop's Hz), each deck's GPU ms per node (`render.PassTimer` medians, `status.gpu_rows`; no CPU time per pass is kept) top N, and the state a person reads by eye, through the ``probe`` read (`surface.seen`), or by ``status`` for an engine that lacks it (what it cannot say is listed under ``missing``); ``activity`` is two snapshots a window apart; ``panels`` (and a shorter row each in ``frames``, whose own numbers are the engine's) is a row a panel process, from its last report (the wire's ``panel_frames`` op, kept on its `server.Session` with when it came): its frame times, the parts of a frame, its worst hitches with the part that took each, its stalest read, ``heard_s``, and ``said``, what is wrong in words; one not heard for `SILENT_S` says that, its last numbers apart under ``last``. A panel the engine draws itself has no row: it is the `panel` stage of ``stages``, and such an app is reached only when started with `--engine` | `frames`, `panels`, `panel_row`, `panel_pid`, `passes`, `stages`, `state`, `activity`, `frame_summary`, `pass_summary`, `asked`, `has_probe`, `wall_age`, `ProbeError` | a leaf of the standard library and `frametimes`, loaded by `cli` on a ``probe`` verb only; cold for hot reload (`tests/probe/test_probe_reads.py`) |
| `probe_sample.py` | `hyperspace probe sample`: macOS's `/usr/bin/sample` on the engine's pid (`engine_pid`: the lock holder), or with `--panel` a panel process's (`probe.panel_pid`), its call graph read per thread (the main thread: the one on the main queue, else the report's first, as the engine names its main thread `Hyperspace`), each stack's self time put in a bucket (waiting in a `glXxx`, `run loop`, `cond_wait`, `mach_msg`, `os.stat`, `imgui`, `GL: glXxx`, `Python`, other by library) and rolled into categories; `--from-file` reads a saved report; `sample` suspends the process at each sampling, so a run is short (3 s at 10 ms) | `probe`, `summarise`, `threads`, `bucket`, `run_sample`, `engine_pid` | a leaf of the standard library and `daemon`; cold for hot reload (`tests/probe/test_probe_sample.py`) |
| `cli.py` | the console entry point (`hyperspace`): a verb is a client of the engine, anything else `app.run` | `run`, `main`, `parser`, `start`, `stop`, `status`, `panel_line`, `panel_restart`, `connect`, `wire`, `launcher`, `value_args`, `seconds`, `do_set`, `do_load`, `do_record`, `do_publish`, `sources` (pairs this computer with an engine on another, and runs its programs), `Unreachable`, `OK`, `REFUSED`, `USAGE`, `NO_ENGINE` | imports `daemon` and the wire client's file, nothing of the engine's but for `sources`, which reads hardware (`tests/host/test_daemon.py`) |
| `hotreload.py` | hot reload of every module but the cold core | `HotReloader`, `MODULES` | every module but `app`, `cli`, `probe`, `probe_sample` (the command line's process, never the app's), `hotreload`, `hot_slots`, `offline`, `watchdog`, `segment` (plan 39: its worker threads outlive a reload) and `media.record` (its writer thread outlives a reload) is watched, in dependency order, leaves first (`tests/host/test_hot_reload.py::test_every_package_module_but_the_cold_core_is_watched`, `::test_the_watch_list_is_in_dependency_order`) |
| `filewatch.py` | the looking for edits, in a process of its own: a script of this file (`main`) that stats the files each consumer names every `LOOK_S` and writes one line when a consumer's files moved; `serial(key, entries)` says where they stand, and a consumer (`HotReloader.poll`, `Library.poll`, `FxState.poll`, `Renderer._maybe_reload_patterns`) scans, compares and reloads on the frame thread, at its own place in the frame, only when that moved or nobody is looking | `start`, `serial`, `files`, `folder`, `scan`, `Watch` (`serial`, `close`), `LOOK_S` | a leaf of the standard library, as the process imports nothing else; the consumer's own scan decides what changed, so `entries` cover at least what it stats; None from `serial` (no process, or not scanned yet) means look yourself, and the process's first scan counts as a change, so none falls between the two (`tests/host/test_file_watch.py`) |
| `glfwreads.py` | GLFW's getters (`READS`) bound again so a call keeps the interpreter lock, for every caller of the `glfw` package in the process: the keys, the mouse, `overlay`, imgui's backend; done once after `glfw.init` by `app.main` and `panelmain.main` | `hold`, `held`, `READS` | a leaf of the standard library; `READS` holds only calls that return at once, never one that runs the event loop, waits for the display or the driver, or fires callbacks (`tests/host/test_glfw_reads.py`) |
| `nodemode.py` | node mode's saved form and the fill its rows derive from (plan 57) | `NodeMode`, `Pointing`, `fill`, `Fit`, `fillable` (continuous params, then a desk's dropdowns: plan 86, row 1061), `dropdowns` (a pad's go on its buttons: row 1062), `enter_refusal`, the `node_mode` key | below `preset` and above `routing`; `LoadedPatch.node_mode` holds one per `Deck`, and no rows are saved (`tests/panel/test_node_mode_map.py`) |
| `ddjflx4.py` | the DDJ-FLX4's profile: every control under its printed name with the address it sends (`LAYOUT`, the tray's picture), the order node mode fills them in (`FREEDOMS`) and how each is read (`op_of`); no rows of its own, no lights | `LAYOUT`, `FREEDOMS`, `degrees_of_freedom`, `op_of`, `rank`, `control_name` | a leaf of the standard library, the panel's to import (`PURE`) |
| `desk_heard.py` | a generic desk's knobs and faders as heard: every CC its `MidiIO` reads is classified (a CC n + 32 pair `abs14`, a repeated value an encoder and left out, else `abs` once it has sent three values), kept in the order first confirmed, and merged into this Mac's `<home>/desk-shapes.json` keyed by port, on a worker | `HeardControls` (`hear`, `freedoms`, `op_of`, `serial`), `FILE`, `SCHEMA`, `wait` | `devices.MidiDevice.open` gives a `HeardControls` to a desk whose profile has no `degrees_of_freedom`; `NodeDesk.freedoms` reads the profile's list first, then the shape; the frame thread never touches the file (`tests/devices/test_desk_shape.py`) |
| `node_desk.py` | node mode on a controller: the rows a `Deck`'s loadable patch points its players' first desks and pads at, per deck, and the panel's verbs (plan 53 N1, N2; a pad's are pushes `Router` runs, `node_routes`, and since plan 86 a toggle per dropdown on a free button, `PAD_BUTTONS`, that `Router.pad` fires, `node_buttons`); drawn as `graphview.NODE_MODE` cables in a bundle of their own | `NodeDesk`, `install` |
| `interface_map.py` | an audio interface's analyzers as a map of its channels, pure functions over device-list entries: the taps for a picked set of channels at an even share (`bandrig.taps_of`; `retaps`: an even share stays even, else each channel that stays keeps its gain and a new one takes the mean of those, a channel the interface lacks is dropped), a name checked to print and cut to `NAME_MAX`, the channels a tap list holds, the next free analyzer role, a new analyzer's entry, each analyzer's row with the others that tap the same channels (shown, never refused), channel labels, a checked name | `taps_for`, `retaps`, `gains_of`, `channels_of`, `next_role`, `analyzer_entry`, `rows`, `Row`, `channel_labels`, `validate_name`, `name_is_cut`, `NAME_MAX` | the meta controller's side of the patch wall; imports only `config`, `bandrig` and `players`' `NAMES`; no I/O and no imgui; the pane that draws it (`ui_interface`) reads and writes entries only through the control API's device verbs (`surface.analyzers`), which land through `detected.DeviceSet` on the meta controller's analyzers (`tests/devices/test_interface_map.py`) |
| `ui_ribbon.py` | the ribbon under the page: every analyzer's bands, the clock, the LFOs and the controllers, dragged (or clicked, then a click) onto a param or a node (§3.8a), and the one colour of each named input | `draw`, `holding`, `let_go`, `over_param`, `over_canvas`, `drop`, `colour_of`, `cable_colour`, `shown`, `COLOURS`, `HEIGHT`, `Held` | reads and lands only through the panel's client (`automators`, `players`, `node_mode`; `drive`, `bind`, `enter_node_mode`, the learn); drawn after the page, so a release lands on what that frame found; what it holds is the panel's, in no file |
| `ui_tray.py` | the tray over the page's corner: the connected controllers, and a picture of each whose controls are dragged onto a param (§3.8a) | `draw`, `show`, `shut`, `toggle`, `is_open`, `learning`, `VIEWS` | draws after the page and the ribbon; its controls are the ribbon's `Held`; takes no input while something is held; what is open is the panel's, in no file |
| `ui_players.py` | the player select screen (wave 4 PS, plan 55): the ON AIR and OFF AIR lanes and a token per player, drawn with imgui's draw list, as a side pane section and large in its own window (the status line's chip, O); a move by mouse, and said | `section`, `window`, `status line`, `summary`, `lay_out`, `held`, `move`, `give`, `GLYPHS` | reads and moves only through the panel's client: the `players` read, the `move_player` and `register` verbs (`surface/players.py`), which land through `MetaController.move_player` and `register`; every detected controller has a holder; no stick, pad or desk reaches it; nothing passes the room's edge at any width (`tests/panel/test_players_board.py`) |
| `ui_surface.py` | a display's surface edited from its row in the output section, on the panel's client (`projection`, `surface`, `surface_editor`): the slice list (add, duplicate, delete, rename, on/off, reorder, split in N across or down, solo), each slice's corners on two canvases in the window's shape, the wall (`dst`, other slices' corners within `WELD_PX` welded, ⌥ to pull apart) and the source (`src`), a warp on the selected slice (cols × rows, resampled on a new size, spline or linear, cleared) with its control points on the wall, taken by click, ⇧-click, a box or a whole row or column, dragged, ⌘-dragged to spread or squeeze, or nudged, and the masks' points on the wall, dragged or nudged a projector pixel at a time, a mask drawn point by point; the test card and the handles on the projector while it is open (`SurfaceList.editing`); each choice one step on the meta stack, a drag one | `chip`, `body`, `toggle`, `opened_on`, `marks`, `Editor`, `editor` | through the control API only; while a handle is held it takes the keys from the loop (`imgui.set_next_frame_want_capture_keyboard`) (`tests/host/test_surface_editor.py`) |
| `ui_displays.py` | the output section's rows (wave 5 SC2), at 240 px and up: a display's name, what targets it, fullscreen and flips, what's going on with them | `section`, `words` | on the panel's client: the `displays` read (`PanelClient.displays`) and the `display_target` and `display_tick` verbs; the panel's `Running` is handed on to `ui_surface` alone; opens and closes no window (`tests/host/test_display_rows.py`, `tests/surface/test_displays.py`) |
| `ui_kinect.py` (plan 29, row 1170) | a Kinect's side pane in GRAPH, every slider and select on the kit (`ui_fields.field`, `ui_fields.choice`): tilt, LED, infrared, video and exposure, stream restart / reconnect, placement for this run, the loaded patch's crop quads for this Kinect (on its cloud node: added, picked, placed, turned off, removed, each an edit of the patch, the graph verb `crop` through the panel's client, read back by `PanelClient.cloud_crop`; drawn on the radar as near and far are, with the readings a quad hides in a colour of their own, and as the sensor sees them), telemetry, and last, in a fold closed until opened (`_fold`) so opening it moves nothing above, the body fit (asked while on, the fold open or closed; its state, the skeleton from the front, each term's weight and share, the budget, the height, a re-seed: the tracker's settings for this run, never saved); drawn for a selected `kinect` device node | `body`, `is_kinect_node` | draws `PanelClient.kinect`, asks the sensor only by the `request` and `place` commands, sets the body fit by `fit`, and edits the patch only by the graph verb `crop`; holds no device object, never calls libfreenect, never writes a param or the entry (`tests/panel/test_kinect_pane.py`) |
| `ui_kinect2.py` | a Kinect v2's side pane in GRAPH: `ui_kinect`'s status, radar (at the v2's picture size and working range), streams, placement, crop, telemetry and folded body fit, with this sensor's LED (off, on, blink), video (off, colour, infrared) and the colour camera's exposure (auto with a compensation, or manual time and gain), and after the body fit the people in a fold of their own, closed until opened (asked while on, the fold open or closed; how many seen and kept, what the pose model runs on and costs, each person, everyone from the front, the most kept, forget: the most kept this run's, never saved); drawn for a selected `kinect2` device node | `body`, `is_kinect2_node` | as `ui_kinect`: draws `PanelClient.kinect`, asks the sensor only by `request` and `place`, sets the trackers by `fit` and `people`, edits the patch only by the graph verb `crop` (`tests/panel/test_kinect2_pane.py`) |
| `ui_kit.py` | the panel's bridge to dkit (`hyperspace/dkit`, the measured shadcn kit, whole: its modules and docs, and in `dev/` its tests, gallery and oracles, which the app never imports): imports the kit's modules, loads its faces with `ui.load_fonts`, keeps the kit's `Ui` (its eases, its focus model) on the panel and steps its clock once per imgui frame; the host theme — the kit's token names in the panel's palette (`theme`, from `ui.py`'s names and `apply_style`'s colours, never shadcn's) and the panel's overrides of the kit's measured tables (`tables`, `uictx.Ui.tables`) | `ready`, `begin`, `block`, `end_block`, `load_faces`, `theme`, `tables`, `mod`, `typing_in_menu` (the panel's `keys` message and so every key row stand down for a menu's drawn search field, which ImGui's `want_capture_keyboard` says nothing about: without it a letter typed into the field also fires whatever is learned onto that letter), `ENV` | with `HYPERSPACE_KIT=0`, `ready` is False and every section on the kit draws as it did before (`tests/panel/test_widget_ids_and_kit.py`) |
| `ui_menu.py` | a right-click menu DESCRIBED once (`Menu`: `heading`, `note`, `sep`, `item`, `sub`, each row carrying the action behind it) and drawn by one of two renderers — `draw_imgui`, imgui's own menu items, which the panel's param menus use and which GRAPH falls back to with `HYPERSPACE_KIT=0`, and `draw_kit`, dkit's measured ContextMenu panel with submenus (`dkit/menu.py`, placed by `comp_context_menu.place_at_pointer`). Every canvas menu on GRAPH is built here (`ui_graph._popup`), as is the panel's shared Learn block (`Panel._ctx_learn_block`). A menu may SEARCH (`Menu.search`, Blender's gesture): the kit's panel grows a field at its head (`dkit/menu.py`'s `search`, `query`, `set_query` — drawn, not an `InputText`, so the arrows, Enter and Escape stay the panel's and typeahead goes off) and anything typed flattens every row under it to ONE ranked list, each row carrying the submenus it came from as a dimmed prefix the panel cuts before it cuts the row's own name (`flat`, `crumbs`, `Item.prefix`; ranked by `score` over `dkit.comp_command.command_score`), the panel capped at six rows and scrolling past them (`menu.SEARCH_ROWS`, `search_max_h`); the field takes nothing on the frame the panel appeared, so a menu opened with a letter does not come up with that letter typed into it; a capped panel's rows are clipped with ImGui's own clip rect, so a row scrolled under the field takes no click through it; a row the menu keeps behind a dialog is reachable by name alone (`Row.search_only`, every effect file under the tile picker) and is in the search's list only (`shown`). The imgui renderer has no field and draws the menu it always drew | `Menu`, `Row`, `draw_imgui`, `draw_kit`, `kit_items`, `search`, `flat`, `shown`, `score`, `crumbs` | an action runs AFTER the draw (`Menu.pick` on the id a renderer returns), never from inside the row that drew it; a row's id is the test seam — the one the caller gave is absolute (`spawn.<slug>`, `route_from.lfo.0`, a param's own id) and the imgui renderer writes `label##id` only for those, as the menus it replaced did (`tests/graph/test_editor_routes.py`, `tests/graph/test_editor_picker_and_starters.py`); a search filters to the rows its query names, with their paths, and Enter takes the top match (`tests/panel/test_menu_search.py`) |
| `ui_fields.py` | a param as a kit control, one function per kind — a slider field (continuous: log, tapered with a unity tick, integer, bipolar from its zero), a switch (toggle), a select (enum), joined toggles, a button (trigger), an XY pad or XYZ volume with a knob per axis for an effect's `@pair` / `@volume` or a node pane's declared group (a `flip` reverses a y-down axis on the square, the knob keeping the param's own direction; a plain drag on the square lands each axis on its detent within `ui.DETENT_PX`), and a knob field (a knob with its label and readout beside it) for a continuous param whose `Param.widget` is `Widget.KNOB` — each drawn into a rect and leaving its imgui item last, so the panel's `_ctx`, `_ctx_label`, `_learn_frame`, `_fine`, `_tip` and `_mod_dot` act on it; a form layout (`rows`, `form`; a cell's height may be a function of the width the row gives it, and `pad_cell` is such a cell, one pad over 2 or 3 params that `form` draws itself, so a pane's form holds a pad among its sliders and fits at every pane width); a titled, bordered group (`group`: a thin rounded border round whatever is drawn in it, the title set into the top edge, the content narrowed by its padding both sides so it stays inside the pane; a param label that starts with the title is shown without it, `group_label`, `words_of`, for the slider, knob field, select label, switch and button drawn inside — the param's own label, which its menus and tooltips use, is unchanged; the camera's and the instancing node's panels draw inside one titled with the node's name); `labelled` (any param as a stackable row: an enum's label over its select, which GRAPH's side pane draws every node's params with); `field` and `choice`, a slider field and a select for a value that is no param (a device's pane, `Reading`); and the panel's own widget calls in imgui's flow (`inline_check`, `inline_button`, `inline_fader`, `inline_slider`, `inline_select`, `inline_raw`), each in exactly the room the stock widget had, which `Panel._check`, `_button`, `_fader`, `_slider`, `_combo` and `_raw_slider` use; and the panel's chips, checkboxes and text fields (`chip`, `check`, `text_field`, behind `ui.chip`, `ui.checkbox`, `ui.input_text`) when the kit is there | `slider`, `switch`, `select`, `toggles`, `button`, `any_param`, `labelled`, `field`, `choice`, `rows`, `form`, `group`, `group_label`, `words_of`, `readout`, `inline_check`, `inline_button`, `inline_fader`, `inline_slider`, `inline_select`, `inline_raw`, `chip`, `check`, `text_field`; `Shape`, `shape_of`, `polarity`, `ticks`, `marks`, `pad`, `pad_h`, `pad_cell`, `PadCell`, `knob`, `inline_pad`; `knob_field`, `knob_field_h`, `dial` (the one knob: a knob field's and a pad axis's), `raw_knob` (the same knob for a value that is no param: a cable's amounts, a listening tag's), `is_knob`, `arc`, `at` | its row heights and detent notch are `ui.py`'s (`FIELD_SLIDER_H`, `FIELD_ROW_H`, `FIELD_NOTCH`); plan 82: every continuous fader is drawn by its `Shape` — unipolar, bipolar (from 0, a detent), unity (from 1, a detent), ticks on an integer range (`TICK_GAP`, `DETENT_PX`) — and a pad's knob is its param's own control (`##<id>`, menu, learn), so a route or a learn addresses each axis alone (`tests/panel/test_widgets_write_the_base.py`); **a knob keeps a slider field's whole contract** — `##<id>` last, menu and label menu, learn frame, FINE tooltip, ⇧ fine, a drag pulled onto the detent, a double-click home, Ctrl+click typing in the slider's units (imgui's `temp_input_text`), undo, the effective value, the desk pick's disabled look — and takes its look from the param as a fader does (`tests/panel/test_knob_widget.py`); **the widget is chosen where the control sizes the place**: `any_param`, `labelled`, `height`, `labelled_h`, `form` (a knob cell grown to `knob_field_h`) and `inline_fader` honour `Param.widget`, `slider` always draws a slider, and the one-frame-tall calls (`inline_slider`, so `Panel._slider`, `_row`, `half`) draw a slider whatever the param asks, since their rows are laid out against one frame's height; the effect strip draws a run of knob params as knob fields in a `form` of its own (`ui_fx.knob_runs`); a check's hit is its row (`interact.switch(row=...)`: the kit Switch's stretched hit takes a neighbour's clicks in a row); a long enum's menu is capped and scrolls (`menu.popup(max_h=...)`); `tests/panel/test_param_menu.py`, and the panel's whole suite with the kit on |
| `ui_knobs.py`, `ui_knob_lab.py` | rotary knobs on imgui's draw list, one function per kind — `small`, `taper` (a log scale with its ticks in real units), `bipolar` (a centre detent with a dead zone), `modulated` (base, modulation span, effective value), `stepped`, `endless`, `pickup` (soft pickup), `concentric` (two params, two hit zones), `range_window` — each an `invisible_button` (`##<key>`) taking a value (or a small state) and giving back `(changed, value)`; the pure rules they turn by (`angle`, `turn_angle`, `log_t`, `ticks`, `detent`, `snap`, `wrap`, `ring_index`, `catch`, `window`, `zone`) are `ui_dial.py`'s, a leaf the param knob (`ui_fields.dial`) turns by too, and their strokes are `ui_fields.arc`; `ui_knob_lab.py` the lab window that shows every one, with a knob matrix beside a fader bank, while the panel's `knob_lab` (the SYSTEM section's switch, the panel's own state, never saved) is on | `ui_knobs`: the knobs, `Detent`, `Pickup`, `AMBER`, `CYAN`, `BLUE`; `ui_dial`: the rules, `SWEEP`; `ui_knob_lab`: `window`, `switch`, `Lab` | a prototype: no param's control is drawn by `ui_knobs` (the param knob is `ui_fields.dial`), and the lab's values are its own (`Lab`, on the panel), no param, route or save; `ui.py` imports `ui_knob_lab` lazily, as it does `ui_palette`; `ui_dial` imports nothing of the package (`tests/panel/test_knob_lab.py`, `tests/panel/test_import_walls.py`) |
| `ui_sections.py` | an effect's strip in sections by risk, drawn by `ui_fx.strip` for an effect whose Python half sets them out: each section's folding header with its risk as an icon and a word, its rows as the kit's fields, a continuous param a knob whatever its `widget`, a pair one XY square with a knob an axis, a safe range a region of its knob's ring (`ui_fields.Region`: solid, dashed outside, a tick at a wall, a triangle for one too small to show), idle params dimmed, a picker's choices as picture tiles (those in the set on show, the rest behind a chip) | `draw`, `RISKS`, `region`, `shelf`, `is_switch` | what is folded and shown is the panel's own, never saved; it knows no effect by name (`tests/panel/test_effect_sections.py`) |
| `ui_palette.py` | the Palette effect's colour views, drawn by `ui_fx.strip` under its mode row: compress mode as a slice on a colour wheel with a brightness bar and quick slices; gradient mode as dots on a wheel, a gradient bar with stops and a picker, or grading wheels (shadows to highlights), each with a swatch book; or the plain sliders. Two fingers on a trackpad move a view's handle as a drag would, 1:1 with the fingers (`SCROLL_PX`) and their way under either natural-scrolling setting (`pinch.natural`): a dot or puck in 2D, a hue end round the rim, a bar or ring along it | `view`, `body` | a skin over the params `palette.glsl` declares, no state of its own but the view picked (the panel's `palette_compress_view` and `palette_gradient_view`, its own state, never saved) and the swatches saved this run: every handle writes a base through the panel's client (`ui_client`), a drag one undo step, a handle that sets one param is that param's control (`##<id>`, menu, learn), one that sets several has its own id; a two-finger gesture belongs to the area it began over until the fingers pause `GESTURE_GAP` (the pane's scroll that carries a view under the cursor goes on scrolling the pane; after the pause the view lets go of imgui's longer wheel latch on the pane), and while the cursor rests over a view it owns imgui's wheel keys, so the pane under it stands still; `tests/panel/test_palette_views.py` |
| `ui_shape_map.py` | the shape map: the catalog's graph (`PanelClient.shape_graph`) laid out once (`build`, `layout`: a seeded force layout, families kept clear of each other, each with a territory, `hull`) and shown three ways from one painter (`paint`: a glyph a shape, a tapering branch a descent link in the parent's colour, each link one opaque stroke so crossings and meetings do not add up, a dashed arc a kin link, size a shape's rank). **The atlas** (`open_atlas`, `draw_atlas`): a popup with the whole map, opened by the expand button (Lucide `expand`, its hover "Atlas", `atlas_button`) beside the Shape menu and on the console; scroll pans, a pinch or ⌘-scroll zooms (the canvas hands it the pinch, `offer_pinch`), hovering lights a shape's lineage (`trace`) and fills the card, a click takes the shape and leaves the atlas open, the arrows walk (`step`), a search lights what answers (`matches`), Enter or a double click closes. Its keys go to the map or to the search, the one outlined: `/` or Tab to the search, Tab, Esc or ↓ back with the words kept; Esc is one step back (out of the search, then its words, then the atlas), and the atlas owns Esc and Tab while open (`_own`: imgui acts on neither). Descent and kin are switches; the keys are said in the keys button's hover, never on the frame; the family colours are a palette picked from swatch buttons in its head (`PALETTES`, `_palettes`, ids `shape.map.palette.<name>`; P steps to the next; view state, `PALETTE` at each launch). **The console** (`console`): the map as a strip beside the shape's wireframe in the side pane (`ui_graph._shape_console`), its camera on the node's shape; a click takes a shape and gives the console the keys (outlined): the arrow keys walk the graph and take each shape they land on, until Esc, a click elsewhere or a text field; that Esc does not deselect the node (`holding`, read by `ui_graph.escaped`). **The node view** (`node_body`, `ego`): the shape among its nearest relations in the shape node's body on the canvas, switched by the node's **map** chip (`ui_graph.toggle_map`, view state). There is no cursor apart from the node's form: moving the ring is a click's write (`Panel._choose`) | `build`, `layout`, `hull`, `trace`, `step`, `matches`, `fit`, `ego`, `paint`, `console`, `open_atlas`, `draw_atlas`, `atlas_state`, `node_body`, `offer_pinch`, `KEY`, `NODE`, `SEARCH` | view state only (`panel.__dict__[STATE]`); the graph and the glyphs through the panel's client; ids `shape.map.node.<index>` in the atlas and `<form id>.node.<index>` in the console (`tests/panel/test_shape_map.py`) |
| `ui_clock.py` | the clock controls a timed effect's strip, the shape's spin section, the pattern panel and the instancing panel share: the mode, and beside it the speed knob (free; a pattern's is its SPEED input, which its inputs list leaves out), the division knob or the LFO picker | `draw` |
| `ui_shape.py` | the shape node's panel: what the side pane shows while the shape is selected on the canvas (`ui_graph._node_side` calls `draw` under the wireframe preview and the name line). Its sections, `SECTIONS`: **shape** (the cell count and names, `hero`; the shape menu, `Panel._shape_combo`; the view group's preset strip), **transform** (position, one XY pad drawn y-reversed so up on the pad is up on screen, `params.PAN_FLIP`; scale, yaw, pitch, reset), **spin** (the six planes one joined toggle group, the W planes at a third while they can do nothing, `held_w`; the play switch, the 4D reset, speed, each plane's rate and phase as knobs, two to a row; the rot group's preset strip), **look** (brightness, 4D depth, points, lines, faces, 3D, the opacities, screen strokes, what the faces show), **fractal** only while the form is a fractal (`is_fractal`: levels in, inside or out, the scale, `fractal_lines`; dive, detail, reach, near, Additive, To the top); any other param of the node under **other**. Its copies are an instancing node's panel's (`ui_instances.py`). Every value read through the panel's client by id (`ParamView.value`, the effective value), what the shape is through the client too (`PanelClient.shape`), so it reaches the engine nowhere else; on the kit a form per section (`spec`), without it the stock widgets | `draw`, `SECTIONS`, `shown`, `spec`, `cells`, `hero`, `fractal_lines` | the same `##<param id>`s; every control inside the pane at every layout (`tests/panel/test_pane_fit.py::test_the_shapes_panel_stays_inside_the_pane_at_every_layout`); the fractal section only for a fractal (`tests/panel/test_shape_panel.py`) |
| `ui_macro.py` | a macro node's panel: what the side pane shows while a `macro.<n>` is selected on the canvas (`ui_graph._node_side` calls `draw` under the name line): the label, the knob, what it **sets** and what it **scales**, each range as two knobs with a chip flipping ends and window, and the two adds. Every value read through the client by id | `draw` | `##<param id>`, the range params' among them |
| `ui_instances.py` | an instancing node's panel: what the side pane shows while an `instances.<n>` is selected on the canvas (`ui_graph._node_side` calls `draw` under the name line). Its section, `SECTIONS`: **copies** (the instances group's preset strip; what the copies are of, `of_line`; the count and Fit, and with more than one the layout and the motion, the amplitude and phase while it moves, the spacing, a lattice's perspective; the nest; the clock row of `ui_clock`, `rate` its speed, while anything can move); any other param of the node under **other**. Every value read through the registry by id; on the kit a form (`spec`), without it the stock widgets | `draw`, `SECTIONS`, `spec`, `cells`, `of_line` | the same `##<param id>`s; `tests/panel/test_instances_panel.py`, `tests/panel/test_fine_drag.py` |
| `ui_pattern.py` | the faces pattern node's panel: what the side pane shows while `pattern.1` is selected on the canvas (`ui_graph._node_side` calls `draw` under the name line). Its sections, `SECTIONS`: **pattern** (the mix, the pattern group's preset strip, a chip per mode with a live swatch, the mode on show and its line, ‹ ›, the GLSL error or "Faces is off" with a **faces on** chip), **inputs** (the eight inputs, each with what it does in this mode, what drives it — `drivers` — or a "+ source" offer, `suggest`; **all neutral**), **media** (the layer's alpha, size, path, amp and rate); any other param of the node under **other**. Every value read through the registry by id | `draw`, `SECTIONS`, `drivers`, `suggest`, `neutral_all` | the same `##<param id>`s; `tests/panel/test_widgets_write_the_base.py`, `test_sinks_and_sources.py` |
| `ui_nav.py` | the panel's navigation and the rows that move it: the targets by the ids they had as params (`TARGETS`: `ui.panel`, `ui.cheatsheet`, `ui.desk`, `ui.pad_diagram`, `ui.side`, `ui.rail`, `ui.pad_view`, `ui.page`, `ui.tab.0`–`9`, `ui.tab.prev` / `next`, `ui.command` / `ui.command.patches`, `ui.deck.other` / `on_air` / `off_air`), the panel's table (`Table`, `Row`, `factory`, `refusal`, `dumps`): the factory's rows always, under the differences `<home>/navigation.json` (`hyperspace.navigation/1`) holds (`merged`, `on_source`: a file row stands in place of each factory row on its key and modifiers, or on its desk or pad control on a layer both hear; a row on a free source is added; a row with `enabled` false switches the factory's off and still holds its chord, `_chord`; no file, an empty one and one repeating the factory's rows are one table), and the file a table needs (`differences`, the tool's), its key rows each frame (`keys`, `key_chords`), the desk's and pads' presses the engine says and the LEDs it lights (`frame`, `lights`), the switches and the pad view's drop-down on SYSTEM and the pad's pane (`check`, `combo`) | `TARGETS`, `Table`, `Row`, `factory`, `merged`, `on_source`, `differences`, `refusal`, `dumps`, `table_of`, `act`, `go`, `keys`, `key_chords`, `frame`, `claims`, `does`, `lit`, `is_lit`, `words`, `says`, `led`, `desk_rows`, `check`, `combo` | reaches the engine only through the control API (`tools/panel_reach.py`: no reach); no param of the engine's names navigation (`tests/panel/test_navigation.py`) |
| `ui_switcher.py` | the side pane's view switcher on the kit (`ui_pane.draw` calls `bar` where the kit is there, else `_bar`): `TABS` as one TabsList of Lucide icons, the view's tab lifted with its icon in the one red, a tab's name and live words its tooltip, a dirty dot in its corner; `MENU` as one Select naming the view while it is one of them; the number row's keys and `-` / `=` go through its order (`pick`, `step`) | `bar`, `height`, `ICONS`, `order`, `pick`, `step` | every tab, the Select and each of its rows keep `##pane.<key>` / `##pane.sections` (`tests/panel/test_side_pane.py`) |
| `ui_command.py` | the command palette, a popup over the whole panel drawn from `Panel._draw`: one field over three kinds of row — the canvas's nodes and groups (`node_entries`, off the panel's graph read), the library's loadable patches, this Mac's recent ones first (`patch_entries`), and the panel's commands (`command_entries`: the scopes, the canvas's keys, the side toggles, a section each, the palette's layout) — ranked by the kit's `command_score` (`ranked`), laid out as headed sections or one scope's list (`laid_out`, `SCOPES`; the scope is the field's first character, `@` `#` `>`, which stays in its text: `split`), the matched letters lit (`lit`). Enter on a node is `ui_graph.go_to` (select as a click does, the side pane opened on the selection, centre in what the pane leaves, ring), on a patch `ui_browse.load_named` (off air), on a command what its key does. It is a modal over a dimmed panel, and the canvas moves only on Enter; the patches with no words are the start screen's cards (`ui_patch_browser._card`) | `draw`, `toggle`, `is_open`, `asked`, `Entry`, `ranked`, `split`, `laid_out`, `lit`, `rows_of`, `as_cards` | reaches the engine only through the panel's client and the pages' own calls; a row is `##command.<kind>.<key>`, a card `##command.card.<name>`, the field `##command.query`, the close button `##command.close`; over the start screen, whose modal has the keyboard, the palette reads its own chords and opens in that screen's place (`tests/panel/test_command_palette.py`) |
| `ui_strip.py` | a group's patch strip on the kit (`ui_loadable.strip` hands over where the kit is there): ◀ name ● ▶ one joined group, the dirty dot a segment of its own between the name and ▶ (plan 19 WP5), the actions flush right — save solid red while there is something to write — or on a row of their own where the pane is narrow; every behaviour `ui_loadable`'s (the list, the save-as field, the library calls, the devices-missing chip) | `strip` | the strip's rects recorded under the stock keys (`strip.<group>.<name|next|save|as|reset|new|dot>`); `tests/panel/test_patch_strip.py` |
| `duty.py` | the players' numbers and what a player is on, on air or off air; `players` keeps its names over them | `NUMBERS`, `Duty` | a pure leaf, the standard library only, so the panel names a duty (`tools/panel_reach.py`'s `PURE`) |
| `players.py` | the players, their duties, who holds which controller, on this Mac | `Players`, `Player`, `Duty` (`duty`'s), `KEY` (`meta.players` in this Mac's store) | a leaf but for `duty` and `machinestore`; `deck.MetaController` turns a duty into a `Deck` and moves the pointers, `devices.qualifiers_of` names a pad's rows from it, and no patch holds any of it (`tests/routing/test_players.py`) |
| `pointer.py` | which `Deck` a holder is on (plan 44 D5a) | `Pointer`, `Through` | a leaf, importing nothing of the package; `Through` is a plain attribute until its holder has a pointer, then reads the deck's field and refuses a write (`tests/routing/test_decks_and_pointers.py`) |
| `placement.py` | where the windows open and where they were, the `windows` namespace of this Mac's store | `place`, `screens`, `load` / `save`, `read`, `named`, `kept`, `match`, `resolve`, `settle`, `labels`, `start_zoom`, `window_zoom` | a leaf but for `machinestore`, itself one; a screen by name is resolved once at the launch; a remembered rect is used only when enough of it is on a connected screen (`tests/host/test_placement.py`) |
| `hot_slots.py` | the slots a hot class can't declare over a hot base (row 802); a cold leaf | `DeckLibrarySlots`, `DeckMetaStateSlots` | imports nothing; `library` is its only user; a slot added there needs a restart (`tests/contracts/test_kept_for_other_parts.py`) |
| `frametimes.py` | a loop's recent frame times, the control loop's: a ring of the last `CAP` frames, `app.main` adding each frame's time; `read` the last `SPAN_S` seconds' in ms with their mean, jitter (±1σ), worst and rate; handed to the surface (`Surface.frames`) and read by `surface.status.read` as ``frames``; and a panel process's record of its own loop, `PanelFrames` (the same ring; `at` says the part the loop is in, `timed` and `wrap` charge a call to its own part wherever it is made; `report`, what the panel says to the engine every `REPORT_S`; `worst`, its longest hitches of the last `HITCH_SPAN_S`), and `Changed`, how long a value has stood still | `FrameTimes`, `PanelFrames`, `Changed`, `numbers`, `blamed`, `PARTS`, `SPAN_S`, `CAP`, `BUDGET_MS` | a pure leaf of the standard library, the panel's to import (`PURE`) (`tests/host/test_frame_times.py`) |
| `gpu/` | the GPU layer (§2, "GL calls that wait"): the only code making a GL call that can wait, and the frame's budget. `fence`: ctypes fences asked with a 0 timeout, frames counted with no binding; `late`: `LateRead` (a pack, read once fenced), `read_waiting`; `upload`: an upload through an orphaned buffer; `budget`: `Stages` (each stage's ms, the hitch log, the pressure), `BUDGETS`, `slowdown`; `defer`: `Deferred`, priority work in what is left of a frame; `Gpu` the one engine's | `Gpu`, `LateRead`, `Fence`, `upload`, `read_waiting`, `Stages`, `Deferred`, `BUDGETS`, `slowdown`, `frame`, `tick_frame` | imports moderngl's objects only through what it is handed, numpy and `glguard`; the fence binding and the frame count survive a reload; `tools/gpu_wall.py` keeps waiting calls inside it |
| `glguard.py` | which GL calls that wait for the GPU one thread makes, and from where (§2, "GL calls that wait"): moderngl's waiting methods wrapped on their classes while a guard is installed, each call on the watched thread recorded as (kind, site), timed if asked | `install`, `watching`, `Guard`, `KINDS`, `of_package` | imports moderngl and the standard library alone; cold, like `watchdog` (a reload would wrap its wrappers); nothing is patched while no guard is installed (`tests/render/test_frame_thread_calls.py`) |
| `watchdog.py` | the stall log and the render watch | `Watchdog`, `RenderWatch` | never stops the show; cold, like `app`; each entry lands whole, one write under the log's `flock`, whatever process or thread writes it, faulthandler's dumps (`kill -USR1`, heard from early in `app.main`, and the GIL-held timer) moved in from `stall.log.<pid>.<source>.<moved>` side files, which the next process moves and removes when one was killed first; a `kill -USR1` dump a thread's end cut short is replaced by a whole one as it is moved (`tests/host/test_watchdog.py`) |
| `offline.py` | the tests' offline analysis driver | — | part of the audio stack's boundary (`tests/audio/test_import_boundary.py`) |

---

## 5. Subsystems

How the modules above work together where a feature crosses several.

**Audio → bands → routes → params.** `AudioEngine.step` pulls frames
from its ring buffer through `Analyser` into `Analyzer`, whose `lanes`
(one per band, below `CEIL`) are its `lane@<id>:` source. `AudioEngine.publish`
feeds each listed analyzer's lanes (out / CEIL) and names to the router.
`band.<id>.*` params are views onto each analyzer's objects; `control.Control`
holds each analyzer's open band and its band patch. `Router.modulate` reads
the fed vector for each `lane@<id>:` row.
The band → plane map is routes, not code in the renderer:
the legacy6 loadable patch carries one push row per band of `bands.BANDS`
onto `shape.1.rate.<plane>` — SUB → ZW, BASS → XW, MIDB → YW (the three W
planes), MID → XY, UPR → XZ, AIR → YZ — with each band's `dir` as the
sign. A loadable patch may carry those six rows, and may re-aim them.

**The modulation patch** (plan 28). `Router.build_modgraph` reads the table
— the performer rows, their gates and `scale`s, the macros' subscribers,
each bank voice's knob params (plan 31: the LFOs', the envelopes'), the loadable patch's modifiers — into a `modgraph.ModGraph`;
`modgraph.order` sorts it, `modgraph.cycles` finds the loops, and
`Router._rebuild_modgraph` cuts each loop through no delay (its last cable
in table order off, a note for the status line) and turns the order into
a plan of steps: step a bank voice (`Bank.step_one`: an LFO, an envelope), step a modifier
(`modifiers.step` → its `mod:<n>` lane), run a param's rows and, if a
later step reads it, land it (`Param.apply` under
`Registry.begin_frame`'s mark). The plan is cached until `_modgraph_key`
moves. A modifier is declared into the registry when it is added
(`routing.declare_modifiers`: `mod.<n>.<p>`, group `mod`), held in
`Bindings.modifiers`, saved by the loadable patch (`loadable.MODIFIERS_KEY`, after
`routes`), watched by undo as one table part, and edited on the panel's
GRAPH page.

**The GRAPH page** (plan 28). `graphview.build` makes one `View` from
the table, the registry, the Router, the device registry (read through
the `Device` protocol: `role`, `status`, `sources`, `layers`) and the
render graph the renderer last built (`renderer._graph`); `ui_graph.page`
draws it on one `imgui_node_editor` canvas and rebuilds it only when
`graphview.key` moves, refreshing the readings each frame. A device
with layers is one node per layer (the APC40 as *apc40* and *apc40
(SHIFT)*, its latch read from `Bindings.layer_of`); a role the meta controller lacks is a grey
placeholder. A drag or a delete is dispatched by its pins' type
(`ui_graph.CREATE`, `DELETE`, `DELETE_NODE`) to `graphview.Edit`: a
value or trigger cable becomes the table's own call (`Bindings.add`,
`move_route`, `remove`, a desk or pad Learn, a macro subscriber, a
modifier input), so undo, the loadable patch's dirt, the referee and the
meta controller / loadable patch split are the table's; an image cable becomes a new
`graph` section, read back through `read_graph` and landed by
`GraphSection.land` (one undo step, the renderer rebuilt). `Edit` sends a
request by the type of the pins it joins. Value and trigger pins are handled
by `connect_value`, `disconnect_value` and `remove_value_node`. Image,
geometry or mask pins, render cables and render nodes go to `Edit.wire`,
`Edit.unwire` and `Edit.remove_render_node` (with an optional
`Edit.wire_refusal` for the drag's feedback), looked up by name through
`Edit._render`; an `Edit` without them answers `RENDER_NOT_YET`. Positions
live in the loadable patch's `layout` (the look's nodes) and the meta controller's
(`meta.layout`). The page writes no param but through those calls. Apart from
output 1's backdrop and the node thumbnails below, it draws nothing of the
render (it reads `Renderer._graph`).

**Nodes as pictures** (plan 37). On the GRAPH page, every node that makes
a picture is drawn as that picture, collapsed or expanded: a thumbnail in a
16:9 box at the node's width, under the title line.

- **What is shown.** `graphview.THUMBS` (with `thumb_of` for any kind
  whose `OUTPUT` is `IMAGE`) says how each kind shows a picture:
  - its own picture;
  - for a shape or a cloud, its scene's picture, faint;
  - for a hands node, its layer;
  - for an output, its window: output 1 is the page's existing `Preview`,
    outputs 2–4 are their `Handoff.frame`;
  - for a matte or a segment, its mask in grey (row 777);
  - for an effect that reaches nothing (faint, never built:
    row 349), its input — else the test card — put through it at a
    thumbnail's size beside the graph, at most `UNWIRED_PER_FRAME` a frame
    (`render.unwired_through`, plan 65, row 900).

  The modulation side stays text.
- **Drawn only as far as it reads.** Zoomed out until the words are under
  `ui_graph.FAR_PX` on screen, or off the canvas, a node is drawn from the
  note its last whole draw left (`ui_graph.Sketch`): the same size and
  pins, so the layout and every cable read the same, and no words but its
  title (off the canvas, not that nor its picture).
- **Wanted only on screen.** Each frame, the page `want`s the nodes that
  are drawn (not hidden by **preset only**) and that overlap the
  editor's visible canvas rect (`ui_graph.thumb_wants`).
- **Made at the frame's end.** `Renderer._thumbnails`, called last in
  `_for_the_panel`, asks each wanted node's picture through
  `render.thumb_source`, which goes over `graph.picture`. It never reads a
  node outside `Graph.pulled`. It copies each picture into
  `outputs.PreviewTextures`, a texture keeper beside `Preview` that knows
  nothing of the graph: one 16-tap downsample pass to `THUMB_PX` = 192
  on the long side.
  - At `THUMB_HZ` = 25 a second each, on the keeper's own clock: `take`
    gives only the names `due`, each on a beat of its own (`phase`), so the
    copies are spread over the frames. A name never copied, found another
    way or that made nothing the last time is due at once; a wish not yet
    due waits. Output 1's `Preview` and the backdrop are no thumbnails:
    every frame.
  - While it asks, the GPU timer is muted and the frame's `stats` are
    restored, so the outputs and SYSTEM's per-node lines are the frame's
    own.
  - It flushes the context when it copied anything.
- **Lifetime.** A name unwanted for a second is dropped. A node that made
  nothing when last tried is dimmed (`THUMB_LATE_S` after its last copy),
  then black a second after it; a frame between two beats dims nothing. SYSTEM reports
  `thumbnails · N copied · K repainted · M kept`. A node that painted
  straight into its consumer is repainted at full size for its thumbnail,
  which costs more.
- **The hover.** On the picture, the hover is `ui_graph.picture_hover`:
  the title, `summary`'s lines, `W×H picture`, and `gpu N.NN ms` from
  `Renderer.stats["gpu_ms"]`.
- **The tint switch.** In the head's canvas menu, **pictures · tint cables**
  is off by default and is page state only. Lit,
  `PreviewTextures.want_hues` reads one thumbnail's dominant hue a frame,
  asynchronously (a 16×16 pass into a pixel buffer, collected next frame,
  each node once a second). `ui_graph.tint` then leans each picture
  cable's red by at most 20° toward that hue, and `COLOURS` is unchanged.
- **The flow layout** (2026-11-19). `ui_graph_layout.flow` lays the canvas out
  for `layout`, and so for a tidy, in four steps: columns (`_ranks`: by the
  cables alone, whatever a node's kind — a node one past the deepest node
  feeding it, one fed by nothing just left of the nearest node it feeds,
  one with no cable in the first column; a folded group one item,
  its members laid from its corner), lanes (a cable past a column holds a slot there,
  as tall as its slope sweeps across a node), order (`_order`: barycentre
  sweeps, the fewest crossings kept) and heights (`_heights`: each item
  pulled toward what it connects to, the column's order and spacing held
  by least squares, `_fit_in_order`). The knobs (`FLOW_GAP`, `LANE_H`,
  `LANE_MAX`, `LANE_PULL`, `PICTURE_PULL`, `SWEEPS`, `SETTLE`) sit above
  `_ranks`. It reruns only when the laid-out state changes, never a frame
  at a time: about 10–25 ms for the app's whole chain. It lays every node
  out afresh, so a place it gives may be one a drawn node still holds: a
  node that appears takes the nearest spot to its place that is clear of
  the nodes and groups drawn (`ui_graph._settle`, `nearest_free`), nothing
  on the canvas moves for it, and nothing is searched in a frame where no
  node appears. The page strokes every cable
  itself, pin to pin, under the nodes (`ui_graph.wire_path`,
  `ui_graph._under_nodes`), in the style the canvas menu's wires chips
  pick (`ui_graph.WIRE_STYLES`); a cable that runs back anyway (a loop, a
  node dragged left of what feeds it) loops wider in the default style
  and passes under or over the nodes across its run in the track and step
  styles (`ui_graph.back_way`).

**Shapes: polytopes, surfaces, 3D and 4D.** `geometry.SHAPES` holds 101
shapes, append-only. Three fields say what each one is:

- `Shape.cells` is the polytope's cell count, and **0 marks a surface
  or a 3D shape, not a polytope**. The Clifford torus (shape 18) has
  cells 0 and is a native 4D surface; shapes 19–26 are surfaces built
  from trig equations, each with explicit face cycles (`"F"`).
- `Form.dims` says, honestly, whether it is 4D or 3D (plan 28): 4 —
  real w-extent, shapes 1–18, the 4-polytopes from plan 22's
  shortlist, the Hopf fibration and the Celestial tesseract compound shape; 3 — a 3D shape at w = 0, shapes 19–26 and the rest
  of the catalog. Nothing is invented for a w a shape does not have.
- `Shape.family` is every shape's kind (regular polytopes, Platonic
  solids, compound shapes …). `catalog.py` holds the catalog as one graph:
  `catalog.TREE` orders the families into the sections 4D, 3D and Compound
  shapes (the Shape menu is that tree read in order, `catalog.menu`), and
  `catalog.DESCENT` and `catalog.KIN` relate shapes to each other
  (`catalog.links`); a shape's prominence is read from the graph
  (`catalog.rank`). `Shape.layers` makes a shape a scene of several, and a
  compound shape descends from each shape it layers.

A 3D shape is turned by XY, XZ and YZ only: `drawn_angles` drops its W
angles, so whatever drives the W planes (SUB, BASS and MIDB, with the
map above) does nothing to it. Its depth cue reads its depth toward the
viewer (`view_depth`: z after the shape's turn), since its
w is 0. `render.py` imports `shape_model` (`shape_screen`'s rules through
the one camera: it reads `drawn_angles`, `is_3d` and `view_depth`); nothing
it draws reaches a param (§2, Drawing). Plan 22's lifts (seven shapes
given an invented w) and its mask (the Heart's W planes folded onto 3D
planes) are gone.

**The desk (APC40).** Two layers in one table: the **patch** layer (the
loaded patch's `desk`) and the **global** layer (the meta controller's), plus
**invariant** rows that mean the same on both (SHIFT, the faders, the
crossfader, the bank pads, OVERDUB). SHIFT latches the
layer (`desk.shift`). `Bindings.dispatch` sends a message to the invariant
rows or the up layer's, never both; `Bindings.active` is what the desk
lights and what `ui_desk` draws. A loadable patch load replaces the patch layer
(`Bindings.set_desk`) and drops to it; at the next `MidiIO.redraw`, a
fader's catch is cleared only if its param moved, and every control that
lost its row goes dark. The bank of twenty-four (`library.SLOTS`) is
F1–F8 plus clip row 1 for slots 1–8 (`params.F_KEYS`) and clip rows 4–5
for slots 9–24 (`apc40.BANK_PADS`); the pads are the desk's, set there
alone (the PRESETS page shows none). **Several desks**: each
MIDI entry is a `MidiIO` with its role and profile. One desk owns the
unqualified rows and SHIFT — the first whose profile is `meta.desk`'s
(`DeviceRegistry.midi_roles`, told to the table as `Bindings.midi_roles`
before any desk opens); any other desk's rows are `cc@<role>:…`,
dispatched only to it (`Bindings.serves`), on a layer of its own
(`Bindings.layer_of(role)`, the patch layer: no SHIFT). A loadable patch load
drops every desk to the patch layer. `ui_desk.py` draws the APC40 only.

**Devices.** Devices are detected, never listed: no file holds which
devices exist. `devicecatalog.py` has a `Model` per supported device type
(`MODELS`: the pads of `pads/models.py`, `apc40`, `ddj-flx4`,
`blackhole-16ch`, `kinect-360`, `kinect-one`) and a generic model per bus
(`GENERIC`: MIDI, pad, audio, camera, display; USB has none, so an unknown
USB device is not a device). A found unit (`Found`, what its bus reports)
is the first specific model that matches it, else its bus's generic model
(`recognise`). **A device's role is what it is, the same on every Mac**
(`role_of`): a specific model's role; a generic unit's, the slug of its
name. **Seats**: the second unit of a role is `<role>-2` (`seat`); an Xbox
360 Kinect (`kinect-360`) is seated by its place in libusb's order
(libfreenect's index), an Xbox One Kinect (`kinect-one`) by its USB serial,
a MIDI port keeps the seat it took for the run. `detected.Detector` looks
at the sources that are there, of each bus, on the main thread, and
builds each unit's entry: its role, its kind, what tells the device which
unit it is, over this Mac's settings for the role
(`devicesettings.settings`). Plugged in is on; unplugged, the entry stays
for the run, the device says it is lost, its node greys and the rows on it
rest until it is back. `tools/device_probe.py` prints what each bus
reports; a catalog record and `tests/fixtures/devices/found.json` come from
a real probe on the Macs, never from a guess. The catalog has no Scarlett
or Volt record yet: an interface with none is a generic audio input.

`app.main` builds one `DeviceRegistry` over its store, a
`detected.DeviceSet`, which composes, in order: the meta controller's own
devices (bridge, OSC, MIDI-out, recorded clouds: `MetaState.device_entries`),
the app's own (`detected.OWN`: `ndi`, `syphon`, `camera`, `control`, each on
unless this Mac's settings say off), the detected units, then the meta
controller's analyzers and the audio interfaces they tap
(`groupmeta.entries`). The registry takes a `Context` (the registry, the
table, the Learn, the audio engine, the hands setup, the notes, the home),
opens each device behind its entry and hands the registry to the router
(`Router.use`) and the Learn (`Learn.devices`). A listener re-points what
holds an adapter — the panel's `midi`, `pad` and `hands`, the ghost's
`source` — whenever the device set changes. The registry polls, feeds and
sends in the frame's three slots (§2), retries a device whose `open` raised
on the `Ports` schedule, leaves a `lost` device to reconnect itself, asks
its store every `WATCH_FRAMES` frames whether the set moved (a bad entry
keeps the old entries), and closes every device last opened first in
`Host.adapters`. The SYSTEM page draws `DeviceRegistry.lines()`, one per
device. The hot reloader's swap targets come from
`DeviceRegistry.targets()`.

**Sinks.** A sink port is `<role>:<channel>` (a `Port` in a device's
`sinks`). A sink row (`param:<id>` or `lane@<id>:<i>` / `lane@<id>:*` →
`<role>:<channel>`, op `send`) lives in `meta.desk`; the device's
`send(reg, audio)` runs after `reg.apply`, reads `routing.sink_values`
over the enabled rows on its role and pushes them through
`bridge.Sender` (quantise, change-gate, rate-limit, encode). The bridge
is one device with an `ext` source half and this sink half; a `midi-out`
entry (`hands-daw`) is a sink alone that also carries the hands' DAW
messages (`HandsIO.carry`) and resyncs the DAW after a reconnect. An
entry's old `send` list becomes its rows once
(`DeviceRegistry._seed_sinks`, marked `"sinks_seeded"`).

**Point clouds.** A `devices.PointCloud` (read-only N×3 float32 points,
`t`, a counting `frame`, `bounds`, optional colours) is published on the
registry, not the Router: `DeviceRegistry.clouds` maps `cloud:<role>` to
each open device's latest frame. The `cloud` kind plays a version-1
`.npz` (`write_clouds` / `read_clouds`) at its own rate against the frame
clock. The renderer is handed the registry (`Renderer.cloud_source`);
a `graph.PointCloud` node is the loadable patch's own, added on
GRAPH and naming its device by hand (`{"kind": "cloud", "device": <role>}`,
`graphview.set_cloud_device`, from its side pane's select or its node's menu:
`graphview.cloud_device_choices`), drawn solid in the shared camera where a wire
puts it into a scene (Render graph, below). Nothing is made when a device
connects.

**Hands.** The Leap's program (`leapsource`, read by `handslink.RemoteHands`) or a `TapeSource` gives
features and skeletons; `HandsIO.poll` shapes twelve axes, two presence
lanes, eight pinch switches, the dance sources, the grabs and the room
lanes (`Layout`),
feeds them as `hand` (and the pair as `hands`), publishes the name map,
may complete a Learn, and makes the frame's DAW messages, which wait in
`HandsIO.outbox` for the `hands-daw` sink to carry (the instrument opens
no MIDI port). `hands/device.py`'s `HandsDevice` makes that one call from
the registry's feed slot. Every hands node reads `HandsIO.skeleton` raw
from the tracker its entry names (`"device": <role>`, as a point cloud
names its device; none named, the one hands device listed:
`Renderer.hands_tracker`, `Wiring.device_of`, `DeviceRegistry.hands_tracker`)
and is drawn as a geometry of the render graph (below); they are not a
source. Nothing past the tracker assumes there is one. **The calibration has one owner**, the tracker:
`ghost.fitted(tracker, mirror)` fits its tracking mode's basis (the one
table, `hands.room.MODES`) and `ghost.calibration` once, kept on the
tracker until the mode, the room's mirror, the box, the calibration's units or
the room's levelling it is turned by (only while **Level drawn hands**,
`hands.level_drawn`, is on: `ghost.levelled`) change; every hands node, the world's palms (`app.palms_in_world`) and
the hands' placement (`app.placements`) read it. The room's mirror,
`hands.mirror`, is declared by the hands package (`hands.room.declare_mirror`,
`RoomSetting`) and written into every hands node's state. The hands
setup is this Mac's `devices.leap` options over the hands' defaults
(`app._hand_settings`, `devicesettings.settings`), and its calibration is
`devices.leap.calibration` (`devicesettings.Place`). The Leap is
listed while its program sees a tracker (`detected.hands_scan`).

**Face patterns.** `shaders/patterns.glsl` paints the faces, one of
seventeen modes (`pattern.1.mode`), reading eight inputs, `pattern.1.mod.0–7`
(0–2.6, 1.0 the design). Each input means one kind of change on every
mode — 0 SCALE, 1 GLOW, 2 WARP, 3 SPEED, 4 COLOUR, 5 SHARP, 6 HUE,
7 SPREAD — and `patterns.py` is where the names, the meanings and what
each does per mode live: `params` takes the labels and tips from it, the
pattern panel (`ui_pattern.py`) the per-mode phrases, and the shader reads
the inputs only through named accessors that the tests hold to it. The
factory routes put lane *i* on input *i* at `patterns.PATTERN_DEPTH`
(0.35) on a base of 1, so an input rises by 0.35 × the band's out; the
pattern panel's "+ source" offers use the same depth. SPEED is not read by
any mode: the renderer integrates it into the patterns' clock
(`Renderer._pattern_clock`, `u_ptime`), so a moving SPEED never jumps a
pattern's phase; a synced pattern's clock ("A synced clock", below) takes no
SPEED. METER and PULSE also read the lanes of the analyzer a desk controls directly
(`u_levels`, §2). While the pattern panel is open the renderer draws a
swatch of each mode in turn for its chips.

**Effects.** Each `shaders/fx/*.glsl` file is an effect; each node of it,
`<file>.<n>` from 1 (the id rule, §3.1), has its uniforms as params
`<node id>.<key>` (`acid.1.amount`, `fx.declare`) over its values in the
node store. There is no order, no target and no faces chain: an effect is
a `graph.Effect` node where the loadable patch's graph wires it (the run
`frame → … → fx.image`, a branch onto `shape.1.faces`, `pattern.1.media`,
a composite's `under` or `over`, an output or an `aux`), running its pass
(`FxChain.run_one`) when `FxState.live` says so and reading through when
not. `shape.1.face_map` says whether the faces show a wired picture per face
or in screen space. Each effect runs at its own `on` and `mix`: there
is no bypass or mix over all of them. `fx.on` and `fx.mix` are retired
ids (`schema.RETIRED_IDS`): a saved value, route or desk row on one is
dropped on load without a note. An effect node's selection view is its
strip (`ui_fx.strip`); there is no page listing every effect, and GRAPH
edits structure (§2, "The free graph").

The strip leads with what every effect shares: a vertical mix fader
(`ui_fields.vfader`) beside on, blend and, for a timed file, the clock and the
one control its mode reads. The effect's own params follow at full width. A
node's description (an effect's `@tip`, the tempo node's sentence, a pattern
mode's line) is behind a mark (`ui.info_mark`), not on the pane; what is wrong
or idle is said in words.

**A synced clock.** A timed effect, a shape's spin, a faces pattern and an
instancing node each
have the same three params (`lfo.declare_clock`, their words in `modspec`):
`clock` free · tempo · lfo, `division` and `lfo`, the last two kept as ints.
`lfo.synced_cycles` is the one reading of the source. `ui_clock.draw` is the
one control group, with `speed` and `division` as knobs. The deck gives the
view and its `FxState` the tempo clock and LFO bank (`ViewState.follow`,
`FxState.follow`); without them everything runs free. The LFOs step in
`Router.modulate`, before the effects draw.

A shape's synced spin takes its source's rate and never its place: each plane
on turns by the cycles gone × a full turn × its `rate`, so choosing a source, a
tap or the trigger moves nothing. A synced pattern's clock is the source's
cycle count, a second of the pattern a cycle. An instancing node's one clock
moves both its motion and its dive (`InstancesState.integrate`): synced, the
motion's phase turns once a cycle in place of `rate`, and `dive` is read as
levels a cycle. `lfo.cycles_gone` is how a spin and a field take a source's
rate.

**An effect's clock.** `FxState.advance` moves each node's `u_phase`, and
every `@clock` by that step × its rate param. Free, the step is `speed × dt`.
On tempo the phase is the clock's beat in cycles of the division × the file's
`@cycle`; on an LFO it is that LFO's cycle count × `@cycle`, so a swung rate
or a tap moves the effect with it. A source newly chosen, a new division or
meter and the trigger lock the clocks again, on the downbeat; a rate param
turned while locked changes the rate and not the place. A removed LFO holds
the clock still. An `FxState` with no sources (a picker's preview) runs free.

A strip draws a param whose `Param.widget` is a knob (the `knob` flag on its
`@param` line: `@param 0 6.2832 0 wrap knob "Angle" tip`) as a knob field, not
a slider: consecutive knob params that are no pad's and no packed group's
(`ui_fx.knob_runs`) become one form of knob fields (`ui_fields.form`,
`ui_fields.knob_field`), `ui_fx.knobs_per_row` to a row by the strip's width and
the run split evenly (a short last row keeps its columns), so a run stays inside
the pane at every width from `SIDE_MIN`. Each is the param's own control: menu,
Learn, modulation readout, undo, ⇧ fine and Ctrl+click typing are the knob
field's, and the strip's veil and re-drawn Learn frame cover it as a slider's.
The Palette's grouped rows (`_hue/_sat/_val`, `_from/_to/_turn`) stay sliders.

**A strip in sections.** An effect's Python half may set its strip out in sections by
what a change can do to the picture (`SECTIONS`, read by `fx.sections`: a title, a risk of
`fx.RISKS`, a note, rows of param keys or pairs of them that are one XY square, folded or not); a param no section names is in a last
one, so none is lost. It may also say things of the node as it is (`reading`, read by
`fx.reading`): the keys the picture does not read now (`idle`, dimmed and live), how far a param may
move with the picture kept (`spans`) and how a picker with pictures lays its choices out (`picks`).
Both are in the engine's `surface.effects.effect` read, so the panel holds no effect's name
and touches no engine object (`ui_sections` draws them under the common rows). `reading` runs on
the frame thread inside that read, so only while a strip is on show; a half that must work for
it does a bounded share a read, and none while the node's bases move (`mandel.Reach`: it starts
`REACH_REST` after the last move, `REACH_MS` a read, and drops a round that is overtaken; a read
while a knob turns or a dive runs compares the view and no more).
An effect that sets out none, and every effect without the kit, has its rows in the file's order.

**Render graph.** `graph.build_graph` builds the frame as nodes from
the renderer's `Wiring` alone (plan 35/36: only what a wire reaches; no
switch builds a node, a window's mutes are read each frame), the meta controller's
standing wires (`BusCuts`: the bus cables, the loaded patch's
cuts since plan 44 D3) and the effect
files present (one `Effect` node per wired instance);
`Renderer._graph_for` keeps it
until one of those changes, and `Graph.evaluate` runs it (§2). The shape
and the hands share one camera: the CPU takes the shape to 3D
(`geometry.turned_points`: the spin, the 4D divide, the pose's 3D
turntable), the vertex shaders through `u_model` (`shape.1.scale`,
`shape.1.position.*` in world units) and `u_vp` (the scene's camera:
`geometry.eye_matrix` of its pose and field of view); the
hands through `ghost.through_eye` (the camera, and the Leap calibration in
`devices.leap.calibration` fitted to the meta controller's reference eye), settled once a
frame through the camera of the scene that draws them (`graph.Hands.camera`)
and seen by any other scene through its own (`ghost.Settled.through`). Edges and points are quads with a real depth; the scene
has a depth attachment, the see-through shape writing its visible
surface after its colour; opaque faces (`view.faces_opacity` 1) write
theirs with their colour, before the lines and points. A loadable patch's `graph` section
(`loadable.GraphSection` → `graph.read_graph` → a `GraphSpec`) sets the
renderer's `Wiring` — the hands in the scene or in one of their own,
solid or as lines; the history with or without the hands — the effect instances the chain holds
(`FxState.set_node_counts`), where an effect is placed (`after` /
`into` a node, `Wiring.placed`: plan 30) and the wires (`Wiring.wires`,
outputs as nodes, composites: plan 28); each hands node is its own `Ghost`
(`Renderer.ghost_of`) over its `GhostState` in the node store, so
the render stack never declares a param. The golden frames
(`tools/golden_frames.py`) pin the fixture loadable patches' pictures in
every state to the byte on the gate Mac.

**Outputs.** The store's `output.screens` (keyed by output number, `config.numbered`) lists up to
`outputs.MAX_OUTPUTS` render outputs (no list is one). `app._windows`
makes one `outputs.Slot` per entry: output 1 is the render window, each
later one a window in its share group with its own `Presenter` and its own
`overlay.Output` (no params). Each opened output gets `output.N.*`
switches (`overlay.register_switches`); `placement.py` remembers one rect
per output. `output.N.flip_x` / `.flip_y` (plan 23 WP1) mirror an output's
picture as its last step, inside its fit rect: `SHOW_FS` and the ghost's
`COMPOSITE_FS` on output 1, `PRESENT_FS` (through `Handoff.flip`) on a
later one, never the hands-through pass into the effects. A flipped output
is never drawn direct, and the render window's mouse is mirrored by
output 1's flags (`app.flipped`).

**Loadable patches, the meta controller, the library.** A **loadable patch** is
the performance: values, routes, desk, macros, module labels. The **meta
controller** is this Mac's and saves itself (`metastore`, above): its values,
the desk's bank of loadable patch names, its nodes' positions and a `startup`
loadable patch (kept in the store; nothing on the panel sets it). `Library.home` is the
**library root** — the home, or the folder `library.path` in this Mac's store names
(a cloud-synced folder both Macs may share) — and `Library.machine` the
home for this machine's files; app.main builds `Library(path,
machine=home)` and reads `meta.desk`, the windows' places and the stall log
from the home. What this Mac remembers of the library is the `library`
namespace of its store (`machinestore`, `<machine>/machine.json`). A launch lands the meta
controller the store's `meta` holds; a fresh Mac's is empty, every pad empty
and nothing loaded. Which loadable patch it opens is
this Mac's to say, `Library.launch`, one of `libraryspec.LAUNCH_OPENS`, kept
as the store's `launch_opens` (read when the library is made, written
by `Library.set_launch`, the `launch_opens` verb, which the SYSTEM section's
setup fold sends from its drop-down, `ui_system.launch`, reading it back on
the `lines` read; it takes hold at the next launch) and acted on by
`MetaState.load_launch`, the one call `Deck.build` makes: `startup`, the meta controller's startup patch; `latest`, the
newest of this Mac's recent patches that loads, the startup patch where
none does; `screen`, the startup patch under the panel's start screen
(below). The recent patches are the store's `recent_patches`, a list of
listed names, the newest first, `RECENT_KEPT` at most (`Library.recent`,
`note_recent`): every load of a loadable patch by name (`Library.load`: a
pad, the panel, a playlist, Home) and every save writes it, a rename, a move
and a folder's rename carry a name along (`_follow_many`), a name the
library no longer lists is not read back, a start screen's read is filled
out with the rest of the library by the file written last
(`recent(fill=True)`: a Mac that has loaded nothing still has patches to
show; `load_launch` never takes a filled one), and a launch's own load is left
out (`load_launch` puts the file back as it found it). A loadable patch file is copied to
this Mac's trash, `<machine>/trash/<group>/[<folder>/]`, before a save
overwrites it or a delete removes it (never into a shared
library); the trash is listed, restored and emptied from the PRESETS
page's list. Loadable patches may sit in folders under `loadable/`: the
list walks them and names each `folder/NAME`, and the bank points by
that name. **One tier**: nothing ships with the app and there is
no hidden list — every loadable patch is listed, loaded, renamed and trashed
alike. Writes
are atomic (a dot-named temp file, then `os.replace`), and a cloud
client's conflict copy is listed under its own file stem. A library
folder named but missing at launch (`Library.missing`) is never created:
every list is empty and every write raises `LibraryError`.

**Patch thumbnails.** A loadable patch may have a picture beside it:
`<library>/loadable/[<folder>/]<slug>.png` next to `<slug>.json`
(`library.thumb_path`), a PNG whose long side is `outputs.SHOT_PX` (320) at
the picture's own aspect. The patch file and its schema say nothing of it.

- **The library owns the file and makes no picture.** It lists, watches and
  loads `*.json` only, so a PNG is never a patch, never moves the watch's
  mtime table and never reaches `poll`'s re-apply or a trash copy; writing
  one moves only its folder's mtime, which costs one re-walk of the folder
  list. `Library.write_thumb` is the one writer (atomic, off the frame
  thread, nothing written when the patch's file is gone). The picture goes
  where its patch goes: `rename`, `move`, a folder's rename, `delete` (into
  this Mac's trash beside the trashed patch), `restore_trash`, and a move
  made by hand that `_hand_moves` follows (`Library._move_thumb`: never over
  a file, never an error). A PNG with no patch is left alone and listed
  nowhere; a missing or unreadable one is a placeholder.
- **When one is taken.** Every save of a loadable patch (`Library.save_as`)
  and the `retake` verb ask (`Library.want_thumb`: the patch's file and the
  deck's `LoadedPatch`; the newest `THUMB_WANTS` asks are kept). The save
  has returned before anything is drawn.
- **The snapshot path.** `patchthumb.PatchThumbs.begin_frame` (the host,
  at the start of `_draw_render`) hands each ask to that deck's renderer
  (`Renderer.want_shot`). At the end of the next frame the deck draws,
  `Renderer._snapshot` takes the picture wired into output 1 before the
  window's mute, mirror and dim and before a fade's mix (`_shot_source`),
  so a deck off air gives the same picture as one on air, and
  `outputs.Snapshot.start` scales it into a small target and begins a
  pixel-buffer read. A frame later `Snapshot.collect` maps the buffer, and
  the media pool encodes the PNG (`patchthumb.encode`, Pillow) and writes
  it through the library (`patchthumb.make`). The frame thread never waits
  on the GPU or the disk, and no failure on the way raises into the frame
  or reaches the save: it is a line on stderr and a patch with no picture.
- **A deck nobody draws.** A deck off air is drawn only in a fade or under
  the panel's preview. When it waits for a snapshot and neither drew it,
  `deck.Fade.snapshot` draws it once at the preview's size
  (`outputs.draw_size`) into `Fade.shot_target`.
- **Reading them.** Picture kind `patch` (`surface/patchpics.py`, the
  `panel` role's): the patch's name gives its thumbnail as a texture on the
  client's deck's renderer, decoded on the media pool, keyed by the file's
  mtime (looked at once in `STAT_S` a name), nothing while there is none.
  The `folders` read lists the library's folders, and the `recent` read
  this Mac's recent patches (`surface.library.recent`, the `panel` role's).
- **The browser.** `ui_patch_browser.py` draws the library in the pane's
  patches section, last (over it only the patch's strip, the library's
  warning and error; a device's news is the status line's): the folder it is in
  as a breadcrumb, then one grid: first a tile for each folder directly
  inside (a two by two of its first four patches' thumbnails, its name
  and count), then thumbnail and name for every patch in that folder and
  under it, a placeholder where there is no
  picture, `retake` for the loaded patch, show in Finder
  (`ui_browse.reveal`) and the trash's archive chip
  (`ui_loadable.trash_chip`) on the breadcrumb's line. The strip over it has new, save and
  save as as icon Buttons, and ⌘N, ⌘S and ⌘⇧S do the same from anywhere
  on the panel (`ui_loadable.keys`). A search field under that line
  leaves the tiles that answer its words, the best first (`found`, the
  kit's `command_score`), of the patches here and every folder under
  here; while it is typed in the arrow keys move a selection through the
  grid, Enter opens it, Esc clears, and `/` puts the keyboard in the
  field. Tiles in view are
  asked for first, then a screen and a half of rows each way; a picture
  that arrives on screen fades in. The grid is the one thing that
  scrolls: it takes the height the section has left, or, where that is
  under two rows, is laid out whole and the section scrolls. A
  click sends `load` with `off_air` (`ui_browse.load_named`), the verb a
  pick in the native dialog sends.
- **The start screen.** `ui_patch_browser.start`, from `Panel.draw`, while
  `Panel.start_screen` is up (app.main sets it at a launch whose
  `Library.launch` is `screen`; the panel's own state, never saved): a modal popup
  over the panel of the first `START_SHOWN` recent patches as cards
  (`_card`, `##start.<name>`: a head with an icon and the patch's name over
  its thumbnail, `START_COLS` a row), asked once (`PanelClient.recent`).
  The arrow keys move a ringed selection through the cards
  (`stepped`), on the newest at first; Enter, or a click,
  sends `load` with `air` — the panel's deck at a launch is the one on
  air, and the pick is what the launch opens — and closes it; Esc, its x
  (`ui.close_chip`, the close button any popup can draw beside its title) or a
  click beside it closes it; with no patch in the library it never opens.
- **Patches from before.** `tools/backfill_thumbnails.py` starts an engine
  (`--laptop --engine --no-panel`) and, as its client in the `panel` role,
  loads each patch lacking a picture, lets it draw and sends `retake`. It
  saves nothing and compares every patch file before and after.

**Media (plan 32).** Sources become frames off the frame thread and are
uploaded on it. A Python thread has no Objective-C autorelease pool, so work
on one that calls Apple's frameworks through pyobjc runs each job inside
`objc.autorelease_pool()` (`VisionBackend.run`, `VisionPose`,
`CameraKind.discover`); without it, what the job autoreleases is not freed
while the thread lives. The threads, by owner:

| Thread | Does | Ends |
|---|---|---|
| `media-pool*` (3 workers) | still decode, thumbnails, folder scans, live discovery (`discover()` every 2 s), joins of released live sources | `pool.shutdown` at exit |
| `media-video-<name>` | one video's PyAV decode, driven by `want(pos)` from the transport; stays within one frame of a `close()` | `close()` joins it |
| `media-audio-<name>` (plan 45 V1) | the same video's audio track, PyAV-decoded and resampled to float32 stereo 48 kHz into memory (`video.Soundtrack`), always from the original file; **started only by `enable()`** (something asks for sound; V2's toggle — a window decode demuxes the video's packets too, so an unheard track reads nothing); follows the same `want(pos)` — the transport is the one clock — holding the track whole to 120 s, else a 120 s window around the position, one buffer a window (46 MB; 92 MB while one is re-made); `read(at, n)` from any thread is zeros where nothing is held and never blocks, and `status` is `fetching` whenever the wanted position is outside what is held; nothing plays yet. Both video threads are a `_Follower`: a stop event per start, so a thread `close` gave up on never resumes beside a new one | ends by itself once a whole track is in; `close()` / `disable()` join it within the video's budget |
| `media-live-<id>` | takes a live feed's newest picture off the channel (`feeds.LinkReader`; its program has connected to it and capped it to 1280×720), holding its last frame 1.0 s | released 5 s after nobody holds it, or at exit (1 s in all) |
| `media-proxy` | one cancellable transcode at a time | `proxy.cancel_all()` at exit |
| `media-mixer-open` (plan 45 V2) | opens the mixer's output stream the first time a channel's sound is on (a CoreAudio open off the frame thread) | when the open returns; `Mixer.close` waits 0.5 s for it |
| PortAudio's callback (plan 45 V2) | `Mixer._callback`: sums the voices the frame thread handed in, each from its read head (V4: slewed toward the transport, resampled by its speed); never blocks, never raises, never moves a transport | `Mixer.close` aborts and closes the stream at exit |
| `media-closer` | closes sources a channel dropped, and runs a soundtrack's `disable()` when a channel's sound goes off (plan 45 V2) (a close can sit in `av.open` while a cloud file downloads) | after 2 s idle; `close()` shares a 1.5 s budget |
| `media-folder-probe` (daemon) | the 64 KiB read that decides `ready` or `fetching`, waited for 0.5 s by the scan | when the read returns |
| `media-ndi-out-<name>` | NDI send of the frame the PBO readback left | `close()` joins it |
| `segment-<name>` (plan 39) | one segment node's model (Vision on the Neural Engine, or torch): sleeps on a condition until a frame is submitted, runs the newest (latest wins, drops counted), publishes the matte by one reference swap; an error is kept and said, never raised | stopped, never waited for, `SIZED_KEEP_FRAMES` frames after no graph holds its node (the thread closes its backend itself); `Renderer.close` joins every worker within 1 s at quit and restart |
| `hwload` | samples IOReport once a second for SYSTEM's Apple Vision cards (`hwload.Sampler`) | after `IDLE_S` unasked |
| `panel-watch` | the panel process the engine supervises (`panelwatch.Watch`): starts it, looks at it every `LOOK_S` with a `poll` that never waits, starts it again after a crash, stops it; what it saw goes to the frame through a queue (`Watch.tick`) | `Watch.close`, at the engine's quit, which waits for the stop |
| `source-watch` (one for each program) | the same for a program that reads hardware (`sourcewatch.Watch`) | `Watch.close`, at the engine's quit |
| `file-watch`, `file-watch-heard` | the process that looks at the files hot reload watches (`filewatch.Watch`): the first starts it and writes it the files to look at, so a full pipe never holds the frame; the second reads its lines into a dict; both asleep while no file moves | `Watch.close`, at a quit and before ⌘R's restart: its stdin closed, a kill after `CLOSE_S`; the process goes too at end of file on that pipe, however the engine ends |

The frame thread: `MediaState.poll` (step 2), `MediaTextures` uploads
(a channel is written only when a consumer reads it and its `(frame, t)`
moved; a Syphon rectangle texture is copied on the GPU into a 2D one), the
`media.<c>` node's fit pass (once a frame however many read it), the
composites' own fits of a channel under them and the faces' sampling, `_publish` after the frame (Syphon out:
a copy on the GPU into its server's surface; NDI out: a PBO read issued, the one from a frame ago
copied only if the sender is idle). A source hands its newest frame over
in a `Latest` (a reference swap: a writer never waits, a reader never sees
a torn frame, older frames are dropped). A GPU source (`gl_poll`, Syphon)
is polled only on the frame thread, where the render context is current.
An adapter library's first import (`media.live.need`: `av`, `cyndilib`, `syphon`, …) holds the GIL while its native code loads and its modules compile, tens of seconds on a Mac's first launch, stopping every thread; so off the main thread it is first imported in a child process (`live.warm`), and `app.main` warms video's and NDI's libraries at launch on a thread of their own (`live.prewarm`); an NDI publisher made on the frame thread only looks the library up (`live.installed`), its sender's thread importing it; a recording whose encoder still loads is `record.STARTING`, taking no frame, its clip and clock starting once the writer is ready; the exit and the restart end any child still warming (`live.end_warms`). The engine says `first frame N s after launch` once, on stdout (its log).
**Syphon in** never runs in the engine and is never copied on its way to it.
A Syphon server draws into a surface in the GPU's memory that any process can
look up by its number. The program `syphonsource` lists the servers, connects
to those shown and says each one's surface number on the channel, and again
when a resize makes another; `media.syphon.SurfaceSource` looks it up and
makes it a rectangle texture of the render context (`media.iosurface`), reading
the surface's seed each frame to know whether it was drawn into. So a frame
shows as its pixels land, and while the program is down (SYSTEM says so, and
the event feed) the picture goes on; a feed whose server stopped too is
held `HOLD_S` and is lost. A surface and its texture live as long as a frame
of it is held (`MediaFrame.lease`) and are freed on the frame thread. A server
on a paired Mac has no surface here: that computer's program sends its pixels,
as a camera's (`feeds.LinkReader`). `SyphonKind.named` reads a server by its
name alone: the canvas of a panel in another process.
The servers are listed by `media.syphonlist.Directory`: Syphon changes its
list on the main thread's run loop, which the program runs every step and the
panel's event poll spins, and any thread reads it without waiting;
syphon-python's own `servers`, which spins the asking thread's run loop, is
never read. A server's newest namesake is the one read, so one that comes back
after a crash is found at once. A server whose process was killed never
retires; the program looks up each listed server's CFMessagePort (named by its
uuid, gone with its process) every `ALIVE_S` (`Directory.sweep`) and refuses
one gone `MISSES` sweeps running, letting it back if its port is seen again, so
the feed leaves the list within half a second. The panel reads the engine's
pictures with a client of its own (`media.syphonclient`).

**Syphon out** is a program's too (`syphonsink`), so none of Syphon's code is
in the engine's process. A Syphon server makes the surface its clients read and
only tells them that it was drawn into. So the program makes each server the
engine wants (`media.syphonservers`, a place for each) and says its surface's
number; `publish.SyphonOut` copies the picture into that surface on the GPU,
flushes, and moves the place's count, and the program publishes. That is the
one copy Syphon's own code made before. A program started again makes the
servers and surfaces anew; a picture that stands still is handed over again
(`SyphonOut.missed`). The panel's process publishes its GRAPH canvas with a
server of its own (`media.syphonclient.SyphonOut`).
The panel never opens or reads a source: a channel's side pane draws the
renderer's pictures (`Renderer.media_shown`) and thumbnails the renderer
uploaded for it (`UiTextures`).

**Vision (plan 39).** A `segment` in person mode is the one node whose
picture comes from another thread besides the dream: its worker
(`segment-<name>`, above) is made by `Renderer.segmenter(name)` on the
node's first need from the `segment` namespace (`backend` auto / vision / torch,
`weights_dir`, `device`), kept by node name across rebuilds, each deck's
renderer its own (one with no `segment_cfg` makes no matte). The
frame thread hands it a frame (the channel's own array, or a readback) and
uploads a result only when its index moved, smoothed per result in float
(`segment.<n>.smooth`) and feathered only when the result or the radius
changed. Vision's matte, a fixed 4:3 size per level stretched over the
image, is resampled to the frame's aspect on the worker, and every Vision
run is under its own `objc.autorelease_pool` — the worker is a plain
Python thread with no pool, and without one each job leaked its frame's
NSData copy for the life of the process (~1 MB a job; 140 GB over a
half-hour set with two segment nodes, 2026-11-01;
`tests/render/test_segment_and_dream_workers.py::test_vision_frees_each_jobs_memory`). Motion mode
runs no thread. The node says its state: `256×144 · Vision fast · a frame or
two late · 29 fps`.

**Undo.** `Undo.tick` (frame step 4) compares a fingerprint of the watched
bases (`undo.watched`: persisted, not an alias, not a trigger, not the
`tempo` group), the table's performer and patch-layer rows, the macros
and the band layout; a change opens a step and `SETTLE_S` of quiet closes
it. A replacing action — a load, a Learn, a route row's ×, a reorder — calls
`undo.push(label)` first. `library.Marks` lets an undo of a load put back
what the library calls loaded.

**Hot reload.** `hotreload.MODULES` lists every package module but the
cold core, leaves first; a save re-executes the changed module and every
one after it, then re-classes live instances in place. A dataclass
instance re-classed this way is given any newly added field that has a
default (`hotreload._backfill_dataclass`); `Deck.build` does not re-run, so
what a new `Deck` field should hold on a running deck arrives only with a
restart. `app`,
`hotreload`, `hot_slots`, `offline`, `watchdog` and `segment` (plan 39: its worker
threads outlive a reload) need a restart; `masks` reloads before `render`,
which drops its cached passes (`Renderer.on_reload`).

**What the frame thread does not call.** A call that lets go of the
interpreter lock (an `os.stat`, a `ctypes.CDLL` function) can wait the switch
interval, 5 ms, to get it back while another thread runs Python, so a quiet
frame makes few of them: the watched files are looked at by another process
(`filewatch`), and GLFW's getters keep the lock (`glfwreads`). A new per-frame
read of a file goes through `filewatch.serial`; a new per-frame GLFW getter
goes into `glfwreads.READS` if it meets the rule there.
