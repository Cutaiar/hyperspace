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

### action-log-reads-every-param

- **Where:** `hyperspace/surface/actions.py:_values` (a `WIDE` command, a key's or a controller's trigger, and a context record)
- **What it does now:** while the action log runs, a button, a load, an undo and a key or controller that fires a trigger read every param of the deck twice on the frame thread (about 1.5 ms a read for 700 params on a Linux container) to find what moved, and a new patch or graph reads them once more.
- **The proper fix:** take the changed bases from the write marks (`writes`) or from the undo step the command pushed, and read those alone.
- **Cost while it stays:** a few milliseconds on a frame that already does a button's or a load's work, only while logging.

### action-log-taps-param-writes

- **Where:** `hyperspace/writes.py:tap`, told by `hyperspace/params.py:Param.set` and `Registry.trigger`; `hyperspace/surface/actions.py:watcher`, `Heard`; the ``watch`` argument of `hyperspace/devices.py:DeviceRegistry.poll`
- **What it does now:** keys and every controller but a MIDI desk write params without a command (DECISIONS, "Everything live enters the engine by one channel"), so the action log hears them by being told of every write and trigger made during the keys' and each controller's turn.
- **The proper fix:** as each input comes to send commands, `Surface.land` logs it as it logs a panel's batches; with the last one, delete the tap, the watcher and the ``watch`` argument.
- **Cost while it stays:** the log takes such a controller's move from its effect, not from what was asked, and every `Param.set` looks for a tap.

### config-toml-reader

- **Where:** `hyperspace/config.py:read_toml`, `loads`, `older_form`, `MIGRATE_WORDS`, `OLDER_SECTIONS`, `OLDER_KEYS`, `OLDER_SCREEN_KEYS`, `FILE`; the tests that build a config from TOML text (`config.loads`, `config.read_toml`)
- **What it does now:** the app reads its config from the machine store alone (`config.load`), but the TOML reader and the older-form checks stay in `config.py`, because `tools/migration` lifts an older `config.toml` through them and several tests write a config as TOML text (`tests/library/test_config.py`, and the output, dream, trackpad and placement tests). No device list is read from it: an older config's `[[devices]]` is the migration's (`tools/migration/machine.py:config_devices`).
- **The proper fix:** move `read_toml`, `loads`, `older_form` and the older-form constants into `tools/migration/machine.py`; give the tests a helper that builds a config from a dict through `config.from_sections`.
- **Cost while it stays:** `config.py` carries a reader the app never calls, and a reader of it meets two forms of one config.

### old-file-names-in-the-app

- **Where:** `hyperspace/routing.py:FILE`, `old_midi_map`, `MIDI_MAP_WORDS`, `MIDI_MAP_UNSEEN_WORDS`, `refusal`'s default `where`, `Bindings.load`; `tools/retaper_routes.py`; `tests/routing/test_bindings_file.py` (the old MIDI map tests); `tests/contracts/test_retired_files.py:KNOWN`
- **What it does now:** a launch with no `meta.desk` looks in the home for an old MIDI map (``midi_map.json``, or the one an old ``config.toml`` names under ``[midi] map``) and, if one waits, refuses the desk's table in words naming `tools/migrate_library.py`, so nothing writes a ``meta.desk`` before the tool has read the map. `routing.FILE` (``bindings.json``) is the old table's name, which `tools/migration` and `tools/retaper_routes.py` read; `retaper_routes.py` is a step of the migration that lives beside it as a tool.
- **The proper fix:** move `FILE`, `old_midi_map` and the old map's words into `tools/migration/bindings.py`, and `tools/retaper_routes.py` into `tools/migration/`; the app refuses nothing for a map it never reads (the migration reads it into `meta.desk` whenever it runs); lower `KNOWN` in the contract test to match.
- **Cost while it stays:** the app's launch path reads a retired file to decide whether to refuse the desk's rows, and a reader of `routing.py` meets the old file's name beside the store's.

### render-graph-placement-leftovers

- **Where:** `hyperspace/graph.py`: `Output.folds`, `Output._stood_down`, the fold branch of `Output.run`, `Effect.fold`, `FieldEffect.fold`, `Graph.folds`, `Graph.stood`, `Graph.placed_names`, the `folded` term in `Graph.pool`, the `folds` check in `Shown.run`, and the `after` parameter of `Node` / `Effect`, which the build never passes
- **What it does now:** none of it can fire. A graph section cannot place an effect into an output (an entry's `after` / `into` keys are refused) and the build wires every `Output` straight to its `Shown` end, so `Output.folds` is always empty, `Graph.folds()` is always false, nothing writes `Graph.stood`, `Node.after` is always `()`, and nothing reads `Graph.placed_names`.
- **The proper fix:** delete the fold path (`Output.folds` / `_stood_down` and the fold branch of `run`, `Effect.fold` / `FieldEffect.fold`, `Graph.folds` / `stood` / `placed_names`, the `folds` condition in `Shown.run`, the `folded` term in `Graph.pool`), drop `Node.after`, rename `Effect.placed` to what it means (on a wire, or in All outputs' run), and rewrite or delete the tests that build an `Output` over an `Effect` by hand.
- **Cost while it stays:** about 100 lines of branches that read as if an output could carry effects of its own; a reader of `Output.run`, `Shown.run` and `Graph.pool` has to work out that they never run.

### golden-manifest-old-states

- **Where:** `tests/golden/frames/frames.json`, read by `tests/render/test_golden_frames.py` (`MANIFEST`) and `tools/golden_frames.py`
- **What it does now:** the manifest was recorded under the old output states: 8 states (scene / hands / through), fixture graphs with `hands.layer`, `output.all.hands` / `.guide` and bare node names, 64 goldens. The tool draws `STATES` (the picture mute on or off, hands absent or present) from wired-frame fixtures. Off the gate Mac the test skips on the renderer, so nothing sees the drift.
- **The proper fix:** on the gate Mac ("Apple M3 Max"), `uv run python tools/golden_frames.py --record`, check the contact sheet, and commit the manifest and pictures with each frame's reason.
- **Cost while it stays:** the golden-frame test protects nothing: on the Mac a render regression is buried among frames that moved because the manifest is stale.

### config-keys-not-on-the-system-page

- **Where:** `hyperspace/ui_system.py`, `hyperspace/config.py:load`
- **What it does now:** the config's keys (`output`, `record`'s folder, `dream`, `trackpad`, `totem`, `segment`, `poi`, `library.path`) are set by a hand edit of `machine.json` with the app closed; the SYSTEM page shows the config's notes and error but edits none of the keys.
- **The proper fix:** a SYSTEM page section per namespace that edits its keys through `machinestore.write`, checked as `config.load` checks them, each saying whether it applies now or at the next launch.
- **Cost while it stays:** changing a config key means quitting the app and editing JSON by hand.

### clouds-in-the-meta-controller

- **Where:** `hyperspace/library.py:MetaState.clouds`, `hyperspace/devices.py:CloudDevice`
- **What it does now:** a recorded point cloud plays as a `cloud` entry the meta controller holds (``meta.clouds`` in `machine.json`, role → its fields), set by a hand edit of that file with the app closed.
- **The proper fix:** a recorded cloud is a media source of the patch that plays it (a cloud node naming its file), so no device entry holds it.
- **Cost while it stays:** a cloud is set up by editing JSON, on each Mac.

### spawn-device-fields-beyond-an-analyzers

- **Where:** `hyperspace/graphview.py:land_spawn_devices`, `hyperspace/detected.py:DeviceSet.update`, `hyperspace/patches.py:DEVICE_FIELDS`
- **What it does now:** nothing in the build writes a group's `devices` key any more (the band rig and the interface groups write `analyzers`), but a group file that has one still reads: its device members land as the meta controller's analyzers; an interface is listed only by the analyzers that tap it, by its catalog role. Taking a group's setup sets an analyzer's `source`, `taps` and `name`; a differing interface's `device` or `channels` is not applied.
- **The proper fix:** drop the `devices` key from the patch schema (the migration already rewrites it as `analyzers`), and with it `device_plan`, `land_spawn_devices` and the question that offers a group's setup.
- **Cost while it stays:** a reader meets two ways a group carries analyzers, and one question whose interface half does nothing.

### meta-state-in-an-install-files-shape

- **Where:** `hyperspace/library.py:MetaState` (`_take`, `_take_meta`, `to_doc`, `write`, `mark`), the install file's constants beside it (`INSTALL_SCHEMA`, `INSTALLS`, `install_refusal`, `install_stem`, `installs`)
- **What it does now:** the meta controller's state is `MetaState` (`lib.meta_state`), saved in the machine store (`metastore`), but it still takes that state as a document in the old install file's shape (`_take` over an `INSTALL_SCHEMA` dict, which `tools/migrate_library.py` also feeds it), and keeps that file's in-memory fields no launch sets (`name`, `note`, `path`, `stem`, `ident`, the mark's head), so an undo mark keeps its shape. `to_doc`, which nothing calls, still writes the install file's form.
- **The proper fix:** `MetaState` takes the store's namespace directly; drop the fields no launch sets, the mark's head that carries them, and `to_doc`; move the install file's constants and its reader into `tools/migration/shows.py`.
- **Cost while it stays:** a reader of `MetaState` meets the old file's schema and fields; the dead fields cost a few bytes in every undo mark.

### command-palette-commands-by-hand

- **Where:** `hyperspace/ui_command.py:command_entries` (and `node_entries`, `patch_entries`, `_row`, `_cards`)
- **What it does now:** the palette's commands are a list written out in the palette: each names its words, its icon, the key it repeats and a function that pokes the page that owns the action (`ui_graph._state(...)["tidy"]`, `ui_nav.put`, `ui_pane.show`). Nothing that writes the engine is on it (new, save, the crossfade). It also reads three pages through their private names (`ui_graph._state`, `ui_loadable._loaded`, `ui_media._image_cover`, `ui_patch_browser._card`).
- **The proper fix:** one registry of the panel's actions (an id, its words, its key from the live tables, whether it can run now, what it does), which the palette lists, the cheat sheet prints and the key rows fire, so an action is declared once by the page that owns it; and public reads on the three pages for what the palette draws.
- **Cost while it stays:** a new action or a moved key reaches the palette only when someone edits its list, so the list and the key hints drift from the app; a hint is wrong on a Mac whose `navigation.json` or bindings moved the key.

### stamp-depth-at-copy-centre

- **Where:** `hyperspace/copystamps.py:COPY_VS`
- **What it does now:** a small copy shown by a stamp is tested against the scene's depth as one flat quad at the copy's centre. Where something solid drawn before the field (solid hands) passes through such a copy, the whole copy is in front of it or behind it, and not stroke by stroke. A copy that passes wholly before or behind it is right.
- **The proper fix:** a depth beside each stamp (the nearest stroke's, from the camera's axis) written to the atlas, and the copy's fragments tested at the centre's depth moved by it.
- **Cost while it stays:** copies of up to 16 px radius pop in front of or behind a solid hand moving through a heavy field, where their strokes would cross its surface one at a time.

### relief-mesh-shapes-only

- **Where:** `hyperspace/render.py:Renderer._draw_cells` (its cover closure), `Renderer._draw_relief`
- **What it does now:** `scene.relief` draws the faces of mesh shapes only; a fractal's faces are drawn from its cells on the GPU (`fractal_gl`), and its cover closure draws nothing into the relief, so a Drape over a fractal shows nothing.
- **The proper fix:** a relief program for the cells (`fractal_gl.FACE_VS`'s placement, `render.RELIEF_VS`'s height, the cell's own centre and reach) drawn by the same closure with `relief=True`.
- **Cost while it stays:** a fractal can't be draped; the Drape over one is transparent.

### upright-faces-mesh-only

- **Where:** `hyperspace/render.py:Renderer.pose_shape` (`face_turns`, `turn_uv`, `FaceTurns`, `_screen_px`)
- **What it does now:** `shape.1.face_turn` turns each face's uvs on the CPU, every pose, from the face's map to the screen through the shape's own centre. A fractal's faces are placed on the GPU (`_draw_cells`) and are not turned; every copy of a field takes the turn measured at the shape's centre, not its own place.
- **The proper fix:** measure the turn per copy and per fractal cell, in the face vertex shader (`render.FACE_VS`, `fractal_gl.FACE_VS`) from the projected corners of each triangle's face, or hand it a per-face angle texture.
- **Cost while it stays:** on a fractal the switch does nothing; on a wide field under a near camera, far copies read slightly off upright.

### face-handoff-one-camera

- **Where:** `hyperspace/render.py:FaceTurns`, `FaceIds`, `handoff_seen`, held per shape node on the `Renderer` (`_face_turns`, `_face_ids`)
- **What it does now:** the hand-off's held turns are one set per shape, stepped by the first pose at each clock time; a second camera's pose at the same time reuses them though it sees the faces at other turns. With the faces at any opacity, how much each face is seen mixes in its screen coverage from an id pass drawn through the first camera that draws the pose, read on the next frame — one frame late, and one id target for every shape, so with two hand-off shapes each reads the other's pass and falls back to its depth cue. A held front face that turns over in 4D keeps the way round it had, so it reads mirrored until it falls back from the front.
- **The proper fix:** hold the turns and draw the id pass per (shape, camera), one id target each; for a front face that turns over, cross-fade the two ways round instead of holding one.
- **Cost while it stays:** a scene through a second camera hands off at the first camera's front; two opaque hand-off shapes at once see no coverage; a see-through hand-off still jumps at about one front change in ten (a mirrored front face). The id pass is one more draw of the faces at FACE_ID_PX² and a 36 KB read a frame while opaque faces hand off, unmeasured on the Mac.

### system-status-lines-unread

- **Where:** `hyperspace/surface/status.py:read` (``gpu``, ``devices``, ``wanted``, ``publish``)
- **What it does now:** the status read builds each of these twice a frame while SYSTEM is drawn: once as the joined lines the old page printed, once as the rows `ui_system` draws its cards from (``gpu_decks``, ``device_rows``, ``wanted_rows``, ``publish_rows``). Nothing in the app reads the line forms any more; the control API still returns them, and `tests/surface/test_status_lines.py` holds their words.
- **The proper fix:** drop the line forms from `read` (and `gpu_lines`, `device_lines`, `devices.wanted_lines`, `publish.lines` where nothing else calls them), or make them a separate read for a text-only client, and move their tests onto the rows.
- **Cost while it stays:** a few string joins per device and output each frame SYSTEM is open, and two forms of one fact for a reader of the API to choose between.

### bumble-libusb-pin

- **Where:** `pyproject.toml` `[tool.uv] override-dependencies`
- **What it does now:** bumble 0.0.236 pins `libusb-package==1.0.26.4` exactly; the override installs the project's `>=1.0.30.0` for it too. bumble calls only `libusb_package.get_library_path` and `libusb_package.find`, which are the same in both, and the dongle opens, loads its firmware and pairs with 1.0.30.
- **The proper fix:** a bumble release that allows libusb-package 1.0.30 (a request upstream), then drop the override.
- **Cost while it stays:** a bumble upgrade is not checked against its own libusb pin; after one, open the dongle (`tools/wmr_probe.py --dongle usb:2357:0604 --list`) before trusting it.

### cost-knobs-by-pattern

- **Where:** `hyperspace/surface/clients.py:COST_KNOBS`
- **What it does now:** the knobs that can cost a frame (taps, iterations, copy counts, frames held in GPU memory, resolution, the dream's layer) are named by an id pattern in the control API, and a performer's command on one is refused.
- **The proper fix:** a `cost` flag on `Param`, declared beside each such param (`@param … cost` in an effect file, a keyword on the registry's declaration helpers), which the allowlist reads, and which GRAPH's GPU chip can show.
- **Cost while it stays:** a new frame-cost knob, or a renamed one, is open to a performer until someone adds it to the pattern.

### chase-detent-trim

- **Where:** `hyperspace/params.py:Param._commit`, `params._came_home`
- **What it does now:** a whole-number param's base is a detent, so a commit of the base chase leaves the part of the played offset between that detent and where the push stood in the trim. The trim can then be larger than the played offset, or of the other sign, and `_came_home` takes that part off at the first landing after the release: the look's target moves by less than one step with the played source held still. Alone the detent's hysteresis hides it; beside a modulator the swing can cross a step one frame early or late.
- **The proper fix:** keep the remainder apart from the trim (its own number on the param, emptied wherever the base is replaced, carried by `Registry.take_running` and an undo's state as the trim is), so the trim is always between zero and the played offset.
- **Cost while it stays:** `tests/registry/test_base_chase.py::test_letting_go_beside_a_modulator_jumps_nothing` leaves whole-number params out; a freeze on a stepped continuous param with an LFO on it can show a one-step difference for a frame after the release.

### bridge-session-polls

- **Where:** `hyperspace/browser/bridge.py:Session._run`
- **What it does now:** each browser's session thread takes its queued requests, then waits on the engine with `Engine.poll(TICK_S)`, in turn: a request from the browser waits up to `TICK_S` (10 ms) before its thread takes it, and an idle session wakes a hundred times a second.
- **The proper fix:** the session thread waits on one `zmq.Poller` over its engine sockets and an inproc socket the HTTP threads signal when they queue a request, so a request wakes it at once and an idle session sleeps; the client's `_read` taking a poller of the caller's would let it.
- **Cost while it stays:** up to 10 ms on each request a browser sends, and a wake every 10 ms for each open session (`MAX_SESSIONS` at most).

### client-batch-joins-held-step

- **Where:** `hyperspace/surface/engine.py:Surface._push`
- **What it does now:** a client's batch that lands while a step is held open on its stack (a person's held control such as a `turn` row or the base chase, or another client's gesture) pushes no step of its own and lands in the held one, under that holder's label. So client B's write during client A's gesture is A's to undo, and B's undo is refused `not-yours`.
- **The proper fix:** let a held step and a client's own step coexist: the batch's step pushed beside the held one without closing it (a stack holding more than one open step), or the batch's writes recorded as a step of their own once the hold lets go.
- **Cost while it stays:** the per-command rule (DECISIONS, "Interpolation is the engine's alone, and undo is per command") has this exception: a command sent during someone else's held gesture is not its sender's own step.

### engine-needs-window-server

- **Where:** `hyperspace/app.py:main` (`--no-window`: `_root_window`, `_windows`), `hyperspace/daemon.py:no_display`
- **What it does now:** the engine with no window shown still makes a GLFW window, hidden: the root window that holds the render context. On macOS any GLFW window needs a logged-in session's window server, so an engine started over SSH with no one logged in does not start; it says so in words.
- **The proper fix:** a render context with no window at all (CGL on macOS, EGL on Linux) when no window is shown.
- **Cost while it stays:** the Mac must be logged in for the engine to run, even headless.

### cli-publish-unconfirmed

- **Where:** `hyperspace/cli.py:do_publish`
- **What it does now:** `hyperspace publish` reports that the ask landed and the name the output will publish under. The publisher is made at the next frame; if it fails there (Syphon's server, an NDI sender), the failure is said only on the engine's log, its SYSTEM page and the publisher's line, not to the command line.
- **The proper fix:** an event when an output's publishers change or fail, which the command line waits for as `record` waits for `recorder`.
- **Cost while it stays:** a publish that fails at the frame reads as done from the command line.

### control-token-names-no-role

- **Where:** `hyperspace/surface/wire/server.py:Server._hello`
- **What it does now:** the control server makes one token at each open and writes it to `control.json`; any client holding it may say hello in any role the `control` entry's `roles` admit (`performer` and `plugin` by default; `panel` only when listed). The token proves the client is this user's, not which role it was granted. The per-user engine's entry (`owner = true`) adds an owner's token, written only to `owner.json` (mode 0600), which admits any role and alone may send `quit`: the command line says hello with it as `panel`.
- **The proper fix:** a token per role (or per client), issued by the engine, so the token itself names the role (plan 104 §3.3) and a client cannot raise its own role by asking; the discovery file then holds only what its reader may use.
- **Cost while it stays:** a local process that can read the user's files can claim any admitted role. Harmless while only `performer` and `plugin` are admitted (the same allowlist bar, the `plugin` role adding a whole patch out and in: `patch_out`, and `patch_in` off air unless it says `air`, which lands the blob's graph and frame-cost knobs as any load does, though the role's own `set` and graph verbs are refused them), but an entry that admits `panel` admits it to every reader of the file.

### plugin-opens-no-panel

- **Where:** `hyperspace-vst/src/Editor.cpp:Editor`
- **What it does now:** the DAW plugin's window has no button that brings the Python panel forward; the person switches to it themselves.
- **The proper fix:** a verb the `plugin` role may send that raises the panel's window (and starts the panel process where the engine supervises one that is closed), and a button that sends it.
- **Cost while it stays:** DECISIONS' "a button brings the Python panel forward for full editing" is not built; full editing is a window switch away.

### plugin-stays-on-its-first-deck

- **Where:** `hyperspace-vst/src/EngineLink.cpp:EngineLink::onSnapshot`
- **What it does now:** the plugin's session stays on the deck the panel was on when it said hello, and it has no verb to move it. Its lanes feed both decks.
- **The proper fix:** let the `plugin` role `point` its own session at a deck, and a choice of deck in the plugin's window.
- **Cost while it stays:** with two decks in use, the project's patches always load on that one deck; changing it means reconnecting the plugin with the other deck on the panel.

### edited-compares-the-whole-patch

- **Where:** `hyperspace/surface/read.py:Watch._edited`
- **What it does now:** the `edited` event is found by comparing the deck's whole loaded patch (`LoadedPatch.signature`, about 1 ms on Linux for `kinetic-tunnel`) against the one last said: at most every `EDITED_S` (1 s) of frame time once the write serial, the graph epoch or the table moved, every `EDITED_IDLE_S` (5 s) otherwise, and only while a client other than a panel is connected. A move the frame's marks do not see (a node dragged on GRAPH, which is the panel's layout) is said up to 5 s late, and any write (a meta param, a crossfade) triggers a compare even when the patch did not change.
- **The proper fix:** a dirty mark the patch's own writers move (a serial per part of the loaded patch: its values, rows, graph section, layout, groups, bins), so `edited` and the strip's dirty dot read a number, and the signature is compared only when that number moved.
- **Cost while it stays:** while a plugin or a performer is connected, one frame a second spends about one signature (1–2 ms on Linux, more on a large patch) while anything is being written, and one every five seconds when idle.

### interface-fold-session-only

- **Where:** `hyperspace/ui_graph.py:view_of`, `hyperspace/graphview.py:interfaces`
- **What it does now:** whether an interface's analyzers are drawn is the interface node's expanded state, which is page state like every node's (the page's expanded nodes, handed to `Surface.graph`): every launch and every reload of the page starts folded.
- **The proper fix:** a saved key for it beside the meta controller's GRAPH positions (`meta.layout` in `machine.json`), which is a change to a stored format: a mapping that reads the old form, a backup before the first rewrite, and a test that opens an old `machine.json` end to end.
- **Cost while it stays:** a person who works with an interface's analyzers drawn unfolds them again each launch.

### migration-analyzer-id-taken

- **Where:** `tools/migration/analyzerids.py:collision`, `tools/migrate_library.py:main`
- **What it does now:** a Mac whose old device list (`devices.json` in the library, or `config.toml`'s `[[devices]]`) already holds a device of its own as `analyzer` while a file still names the old analyzer by bare ids is refused whole, in words, before any file is written: the old analyzer would become `analyzer` too, and the two analyzers' settings and lanes would merge.
- **The proper fix:** a free id for the old analyzer (`analyzer-2`), chosen once per run and threaded through every surface the tool rewrites — device lists, tunings, loadable patches, patches, bindings rows and sinks, sends and GRAPH positions — kept the same across a run that stops partway and a second run.
- **Cost while it stays:** such a Mac's files are lifted only after the person renames that device and its ids by hand.

### analyzer-bands-by-position

- **Where:** `hyperspace/analyzer.py:Analyzer.add_band`, `remove_band`, `move_band`; every `lane@<id>:<i>` and `band.<id>.<i>.*`
- **What it does now:** a band's number is its place in the analyzer's strip. Adding a band inserts it in frequency order and removing one closes the gap, so every band above it takes a new number, and every route, sink row and saved knob on those numbers now means the next band.
- **The proper fix:** a band number that is its identity for life (the next free number for a new band, a gap where one was removed, the strip's order kept apart from the numbers; the bands already saved numbered as listed), or routes that name a band (`lane@kick:snap`). Which is the owner's open decision.
- **Cost while it stays:** with analyzers shared by every patch, a band added in one look's analyzer silently moves the routes on it in every other look, and a removed band's routes slide onto its neighbour rather than going dormant.

### analyzer-current-patch-lasts-the-run

- **Where:** `hyperspace/control.py:Control.current`, `Control._landed`
- **What it does now:** which band patch each analyzer is on, and what it landed, is kept for the run only. The analyzer's values are the meta controller's and come back, but after a relaunch its pane says "no patch", the dirty dot is gone, and a band's reset goes to the default strip rather than the patch's.
- **The proper fix:** the meta controller keeps each analyzer's band patch by its id (`meta.modules`, keyed `band.<id>`, read back as the landed reference, as a shared meta group's module is).
- **Cost while it stays:** a reset after a relaunch lands the default strip on a band tuned from a patch; reload asks for the patch to be picked again.

### learn-steps-unlabelled

- **Where:** `hyperspace/surface/learns.py` (`unbind`, `map`, `bind`)
- **What it does now:** the undo step `unbind` or `map` lands in is the one `Learn.unbind` or `Learn.learn_control` pushes, labelled as the Learn labels it ("unbind shape.1.bright"), not with the client that sent it.
- **The proper fix:** Learn's pushes take a label from their caller, and the control API passes `<client>: <label>`, as `questions.Asked.settle` does for a Replace.
- **Cost while it stays:** with two panels on one deck the undo list does not say which panel unbound or mapped; a non-panel role could not undo such a step as its own, but none may send these verbs.

### player-steps-unlabelled

- **Where:** `hyperspace/surface/players.py` (`move_player`, `register`)
- **What it does now:** the undo step a player verb lands in is the one `MetaController.move_player` or `register` pushes, labelled as the meta controller labels it ("player 2 to off air"), not with the client that sent it; the surface closes it when the verb lands.
- **The proper fix:** the meta controller's pushes take a label from their caller, and the control API passes `<client>: <label>`, keeping the words the board's ⌘Z line says.
- **Cost while it stays:** with two panels on one engine the meta stack does not say which panel moved a player; no other role may send these verbs.

### panel-first-open-placeholders

- **Where:** `hyperspace/surface/wire/remote.py:RemoteSurface._read`, `hyperspace/ui_client.py:placeholder`
- **What it does now:** a panel in its own process never waits for a read while it draws: a read its mirror lacks answers "not yet" and is asked with the frame's other first asks once the frame is drawn. So a section's first open, and a page come back to after `LAPSE_S`, draws its reads as nothing until their answers come, a frame later: a param as an unlabelled, empty continuous control (whatever its kind), a listing empty, a reading's block not drawn. A read a page asks only once another's answer is in (a description's family after the HANDS reading, a folder's listing after the library's) waits a frame more, so a section fills in over as many frames as its reads are deep (up to four in the cloud's wire tests: GRAPH and HANDS).
- **The proper fix:** read a section's reads ahead before it opens (on hover over its chip, or the sections' descriptions as the panel connects), so the first frame it draws already holds them.
- **Cost while it stays:** a section's first open fills in over a few frames (16–80 ms), its controls drawn empty, and in the wrong shape for an enum or a toggle, until their descriptions come. The panel's frame never stalls for it.

### shape-map-laid-out-in-a-panel-frame

- **Where:** `hyperspace/ui_shape_map.py:model` (`build`, `layout`)
- **What it does now:** the first frame that draws the shape map (the shape node's side pane, the atlas or the node view) runs the whole force layout of the catalog in the panel's draw, once a panel process.
- **The proper fix:** lay the map out before it is first drawn, off the panel's loop or a few steps a frame, the map left undrawn until it is ready.
- **Cost while it stays:** the panel freezes for hundreds of milliseconds the first time the map is drawn.

### wire-spectrum-whole

- **Where:** `hyperspace/surface/wire/server.py:encode` (`_listed`)
- **What it does now:** a client over the wire that watches an analyzer's spectrum (`spectrum@<id>`, `surface.streams`) is sent the whole 240 × 256 history in dB as JSON lists, and the server republishes a session's whole feed whenever anything in it changed, so at 60 Hz that is about 600 KB encoded on the frame thread a frame. The panel reads it in process, as arrays, and pays nothing of this.
- **The proper fix:** send a spectrum as the columns written since the client's last (a ring delta) or pooled, in a binary frame, encoded off the frame thread, and publish only the ids that changed.
- **Cost while it stays:** a remote client watching a spectrum costs the engine's frame several milliseconds, so none should until a remote panel needs one.

### a-device-class-for-each-controller

- **Where:** `hyperspace/devices.py` (`kinds`), `tests/contracts/test_one_way_in.py` (`KINDS`)
- **What it does now:** what a controller says comes over the channel, by port, but what it means is a device class of its own in the engine, whose rows have a scheme of their own (`cc:`, `pad:`, `hand:`).
- **The proper fix:** rows that name any source's ports alike, so a new controller is a program and its rows.
- **Cost while it stays:** every new kind of controller needs engine code.

### new-input-while-another-is-heard

- **Where:** `hyperspace/audiosource.py:main`
- **What it does now:** PortAudio reads the list of inputs once, as it starts, and starting it again ends every stream, so the program looks again only while it captures nothing. An interface plugged in while another is heard is not listed until that one is let go.
- **The proper fix:** hear of a new device from the system (CoreAudio's device-list listener), and capture each input in a process or a PortAudio of its own, or through CoreAudio directly.
- **Cost while it stays:** in a show that listens to one interface, a second one plugged in is not seen until the first is unplugged or its analyzers are taken out.

### no-build-check-between-computers

- **Where:** `native/hs_channel/src/wire.rs` (the hello), `hyperspace/computers.py`
- **What it does now:** a computer that plays another's engine has to run the same build of Hyperspace; nothing checks it. Messages of another build are passed over where they do not read.
- **The proper fix:** the channel's version in a source's hello, an engine that refuses another and says so on the computer's card on SYSTEM.
- **Cost while it stays:** after a pull on one of the two, a controller over there may be silent, or its pictures not come, with nothing that says why.

### a-moved-unit-takes-a-new-seat

- **Where:** `hyperspace/detected.py:Detector.take`
- **What it does now:** a seat is a unit's at its computer, for the run. A controller unplugged here and plugged into a paired computer while the engine runs is a second one (`apc40-2`), since its own seat is kept for it here.
- **The proper fix:** a seat whose unit is gone is given to one of the same model that arrives at another computer.
- **Cost while it stays:** the rows of `apc40` wait until it is plugged in where it was, or the engine starts again.

### ingest-lanes-by-session-id

- **Where:** `hyperspace/surface/wire/server.py:Server._hello` (`Session.prefix`), `hyperspace/ingest.py:Lanes.put`
- **What it does now:** a client that says an `instance` in its hello feeds `control:<name>-<instance>.<lane>`, the same at every run. One that says none feeds under the name it said hello with, or under its session's id (`name.2`, …) when another live session already feeds under that name. A row saved on a lane (a patch's route, or a desk row in `meta.desk`) names that prefix.
- **The proper fix:** every client that ingests says an instance it keeps across runs, as the DAW plugin does; then a hello without one can be refused for ingest.
- **Cost while it stays:** two clients named alike that say no instance feed `name` and `name.2` in the order they said hello, so a saved row may follow the other one next run; such a client that reconnects before the engine has found its old peer gone (up to `PROBE_S`, or libzmq's heartbeat timeout over TCP) feeds under its id for that session, and its rows read nothing until it connects again.

### graph-json-whole-on-the-frame

- **Where:** `hyperspace/surface/graphread.py:read_json` (`graphmodel.view_json`, `wire.server.encode`)
- **What it does now:** when a client in another process reads GRAPH and its view's shape is new to it (a load, a spawn, an edit that adds or removes a node or a cable, an undo of one, other nodes opened), the engine writes the whole view as JSON on the frame thread and encodes it there: 146–208 KB, about 3.6 ms on Linux for the largest (kinect-mirror: tables 0.3 ms, writing 2.3, encoding 0.3 by orjson, send 0.4; `tools/graph_json_cost.py`, its **wire** column). The writing (`graphmodel.view_json`, Python) is now most of it. A frame whose shape held writes a kilobyte or less.
- **The proper fix:** send only what changed between two shapes, keyed by node and cable id: the server compares the view of the shape the client holds with the new one (about 0.5 ms for kinect-mirror; one added route changes 5 of its 63 nodes and 1 of its 210 cables) and the client's `Held` applies the change and makes its tables again, the whole view kept for a load, a first read and a client that holds no shape the server kept. A worker thread is no fix while the engine's Python holds the GIL: a worker writing the view stretched the frame thread's own work from 0.8 ms to 4–5 ms. The owner chose the C encoder, `orjson` (built: the encoding went from 1.4 ms to 0.3), and not the shape delta (DECISIONS, "GRAPH's whole view is written on the frame thread, not on a worker").
- **Cost while it stays:** a structural edit costs a remote panel's engine one frame about 3.5 ms longer on Linux than a frame whose shape held (to measure on the Mac: `.venv/bin/python tools/graph_json_cost.py`, its **wire** column).

### graph-built-whole-on-a-shape-change

- **Where:** `hyperspace/surface/graphread.py:read` (`graphview.build`, `graphview.values`)
- **What it does now:** every shape change (a load, an edit that adds or removes a node, a cable or a group, an undo of one, other nodes opened) builds the edit layer's view and the client's copy again on the frame thread, every node and cable, keeping from the client's last build only what is read off ids (`graphview.Reuse`: each param's render node and port group, whether a layered row is shadowed): 5–10 ms on Linux (kinect-mirror 8.7 ms where a build from nothing is 12.4 on the same machine; `tools/graph_json_cost.py`, its **build** column), for every panel. Of kinect-mirror's: the client's copy (`values`) 2.4 ms, the cables 1.3, the closing `refresh` 1.0, the params 1.0, the render nodes 0.9.
- **The proper fix:** build what the change touched, the rest of the last view kept. `build` cannot do it by sections: each writes into nodes the others made (a row's source adds a port to a device's node, the params hang theirs on the render nodes, the last pass counts every node's cables and sets what is idle and faint), so it takes `build` made of builders per node and per cable, each with the inputs it reads named. The client's copy (`values`) reads more than its node: a node's words and `NodeRef` read the live object behind it (a point cloud's words, which `build` sets each time; the effect files' ports), so a client node is kept only once those are among its inputs.
- **Cost while it stays:** a structural edit's frame is about 8 ms longer on Linux than a frame whose shape held, by edit kind 5–10 ms and a load 8–13 ms on the five patches `tools/graph_build_cost.py` reads (to measure on the Mac: `.venv/bin/python tools/graph_build_cost.py`; `tools/graph_json_cost.py`, its **build** column, for a route).

### panel-keys-read-in-step-2

- **Where:** `hyperspace/surface/wire/server.py:Server._handle` (its ``keys`` op), `hyperspace/app.py:Keys.begin`
- **What it does now:** a panel in another process sends its window's keys as a ``keys`` message; the server reads it with every other request, in the scene-setter slot (`ControlDevice.poll`, step 2), and keeps it on the session; `Keys.begin` reads it at the next frame's step 1. So a key pressed in a panel window reaches the key rows up to one engine frame later than the same key pressed in an output window, which `Keys` polls at step 1.
- **The proper fix:** read the ``keys`` messages that have arrived ahead of step 1 (a read of the command socket before the key rows, taking only ``keys`` and leaving the rest for step 2), or a socket of their own read there.
- **Cost while it stays:** a panel's key rows fire about a frame (16 ms at 60 Hz) later than the same key pressed in an output window.

### panel-window-ignores-display-rows

- **Where:** `hyperspace/displays.py:wanted` (`Wanted.control`, `floats`), `hyperspace/app.py:_windows` (`control=`), `_save_windows` (`ctrl_win`), `hyperspace/hotplug.py:Hotplug` (`ctrl_win`, `_control`, `_move_control`), `hyperspace/panelmain.py:_monitor`, `placed`
- **What it does now:** a display's row may say it shows the control window, and nothing follows it: the engine has no control window, and a panel's process places its own where this Mac kept it, else on `output.control_monitor` (`panelmain._monitor`). The engine's code that places, saves, moves and floats a control window (`_windows` with `control`, `Hotplug` with a `ctrl_win`) runs only in tests.
- **The proper fix:** the engine says the rows' control display to a panel, which places and moves its window by it (`Hotplug`'s control logic moving to the panel's side), or the rows lose the control-window target; either way the engine's control-window code goes.
- **Cost while it stays:** choosing "control window" for a display does nothing, a panel whose display is unplugged goes where macOS puts it, and the engine carries window code no launch runs.

### output-window-keys-miss-panel-rows

- **Where:** `hyperspace/ui_keys.py:frame`, `hyperspace/app.py:frame` (its claim of `surface.keys.PANEL_CHORDS`)
- **What it does now:** a panel hears only its own window's keys: its own rows (H the panel, the number row, ``-`` and ``=``, Tab the other deck, ⌘K), its page history (⌘[ / ⌘]) and ⌘V hear nothing pressed in an output window. The engine still claims ⌘V and ⌘[ / ⌘] pressed in an output window, so brightness never hears them; they do nothing.
- **The proper fix:** the engine says the presses made in its output windows as events (key, modifiers), and the panel hears them through its client as it hears the desk's presses (`PanelClient.take_presses`), its rows and chords settled as they are for its own window's.
- **Cost while it stays:** a person with an output window focused must click the panel's window before its keys work.

### panel-paste-writes-the-media-folder

- **Where:** `hyperspace/ui_media.py:paste`, `_clipboard_job`
- **What it does now:** ⌘V reads the clipboard in the panel's process and, for a picture, writes it as a PNG into the media folder's local folder (`MediaFolder.local`, from the media read), then sends that path as a drop. It relies on the panel and the engine sharing one disk.
- **The proper fix:** the panel sends the picture's bytes in a command (or the engine reads the clipboard itself on the ``paste`` verb), and the engine writes the file in its own folder.
- **Cost while it stays:** a panel on another machine could not paste a picture; on one Mac, the panel process writes into a folder the engine owns.

### shared-picture-names-per-mac

- **Where:** `hyperspace/media/shared.py:PREFIX` (`Shared.__init__`'s `prefix`)
- **What it does now:** a picture a client asks for is published under a name fixed per Mac: `hyperspace onair` for output 1, `hyperspace nodes <deck>`, `hyperspace effects <deck>`, `hyperspace thumbs <deck>`, `hyperspace swatches <deck>` and `hyperspace patches <deck>` for a deck's atlases (`… page <n>` for a page past the first), `hyperspace wire <deck>`, `hyperspace channel <deck> <channel>` and `hyperspace backdrop <deck>` for its whole pictures, and a panel process's GRAPH canvas under `hyperspace panel graph`.
- **The proper fix:** the name says which engine publishes it as well, from `publish.machine_name()` and the engine's pid, and the `picture` reply names it as it does now, so a client reads the one it asked.
- **Cost while it stays:** two engines on one Mac publish under the same Syphon names, and a client may read the other engine's picture; an engine may read the other engine's panel's canvas.

### shared-atlas-copies

- **Where:** `hyperspace/media/shared.py:Shared._draw`
- **What it does now:** each atlas a client in another process reads is made by copying its source's textures into its cells, a draw per cell whose picture changed since the atlas's last publish, at most `NODES_HZ` a second: the node thumbnails (`outputs.PreviewTextures`, a texture per node), the effect picker's tiles (`previews.EffectPreviews`, an atlas per file, the cell drawn copied), the media folder's and the loadable patches' thumbnails (an uploaded texture each) and a pattern node's swatches (a texture per mode). The sources are still made a texture per picture, as a reader on the render context takes them.
- **The proper fix:** `PreviewTextures` draws each thumbnail straight into its cell of one atlas texture and hands out a cell (texture and rectangle) instead of a texture per node; the shared atlas is that texture, and `_draw` goes.
- **Cost while it stays:** one more draw per changed picture at up to 15 Hz while a client holds the atlas (all 40 cells: about 2 ms a publishing frame on llvmpipe; three atlases of 40 changed cells, a panel process with every picture page open, 2.2 ms of `Shared.frame` CPU at p99 and 0.05 ms at p50; the spike measured the whole node atlas's Syphon publish at 0.05 ms on the Mac), and a texture per node besides the atlas. The effect tiles, the media and patch thumbnails and the swatches would need their own sources to draw into cells of one atlas.

### panel-pictures-off-macos

- **Where:** `hyperspace/media/remote.py:for_this_mac`, `engine_shared`, `Loopback`
- **What it does now:** off macOS the shared pictures cross no process: a server published in the panel's own process is read as it is (the tests run engine and panel in one process), and one the engine publishes from another process reads as a test pattern at the answer's size.
- **The proper fix:** a transport that crosses processes off macOS, behind the same publisher and reader seams: shared memory with a readback, as the picture spike's S3.
- **Cost while it stays:** a panel process on Linux shows test patterns where the engine's pictures would be; only the stand-in's tests and CI see that case, since the app's panel process is macOS's.

### kinect-crop-lands-the-whole-list

- **Where:** `hyperspace/ui_kinect.py:_crop`, the graph verb `crop` (`graphview.set_cloud_crop`)
- **What it does now:** the pane lays the field it slid over the quads it last read and sends the whole list; the verb replaces the cloud node's crop with it, whatever it held by then.
- **The proper fix:** a verb that sets one field of one quad, or adds or removes one, against the list the client read (a revision, or the quad's old value as `if`), refused in words when it has moved.
- **Cost while it stays:** two panels editing the same patch's crop within a frame or two of each other keep only the later list.

### desk-words-for-the-pad

- **Where:** `hyperspace/ui_desk.py:text`, `_edge`, which `hyperspace/ui_pad.py` calls
- **What it does now:** the pad diagram reads its rows through the client (`Surface.pad`, `ui_pad.Row`), but works a row's words out itself: it hands `ui_desk.text` a stand-in over the client's params (`ui_pad._Params`), and `text` asks `surface.desks.says` of the row over it, in the panel's process; `_edge` keys a row's node mode by the row object's `id`. The desk diagram reads its rows' words and node mode in the engine's read (`Surface.desk`).
- **The proper fix:** the pad read carries each row's words and node mode, as the desk read does; then `text`'s registry argument and `_edge` go.
- **Cost while it stays:** the words a pad row prints are worked out in the panel's process, over a stand-in registry, so a change to how `surface.desks.says` reads a param has two callers to keep right.
### panel-copies-of-pure-helpers

- **Where:** `hyperspace/ui_pad_lab.py:joycon_lights` (a copy of `pads.nintendo.player_leds`), `hyperspace/hands/panel.py:grip` (the clutches' hints, the holding and the other hand's grab, a copy of `grip.GripState.default_clutch` and `default_shape_clutch`), `hyperspace/ui.py:Panel.player_learns` (a player's controller's want, `learn.ONLY` and its role, a copy of `learn.only_want`)
- **What it does now:** the panel computes these itself rather than import an engine module, so that its reach into the engine falls. `tests/panel/test_on_screen_pad.py::test_the_lab_lights_a_joycon_as_its_driver_does_for_every_mask` holds the lights to the driver's.
- **The proper fix:** name the pure leaves the panel may import (no state, no import from the package) in `tools/panel_reach.py`'s `PURE`, which the import wall allows, move `player_leds` into such a leaf, and have both sides call them.
- **Cost while it stays:** two spellings of one rule each: a change to the Joy-Con's lights, to which grab a clutch defaults to or to how a want names one controller has to be made twice.

### panel-nav-learn

- **Where:** `hyperspace/ui_nav.py` (`check`, `combo`), `<home>/navigation.json`
- **What it does now:** the panel's navigation controls (the cheat sheet, desk diagram and pad diagram switches, the pad view's drop-down) have no right-click menu and no Learn, and nothing lists the panel's own rows: a key, desk or pad row on navigation is added or changed by editing `navigation.json` by hand, read at the next launch.
- **The proper fix:** a Learn and a listing of the panel's own: Learn on a navigation control waits for a key, a desk note or a pad button (the `pressed` events) and writes the row into the panel's table and file; the panel's rows are listed beside the engine's and edited there.
- **Cost while it stays:** the owner cannot put a desk button or a key on a section, the cheat sheet or a diagram from the panel, as they could while these were params.

### loadable-nav-rows

- **Where:** a loadable patch's patch-layer desk rows (`loadable.py`, `tools/migration/loadables.py`)
- **What it does now:** a patch-layer row onto a navigation id (`ui.cheatsheet`, `ui.desk`, … — made only by a Learn onto one of those switches with the patch layer up) is kept in the patch and goes dormant: no param of the engine's has the id, and the tool does not lift a loadable's rows into the panel's table.
- **The proper fix:** decide whether a patch may move the panel at all; if so, the panel reads a loaded patch's rows on navigation ids as its own while the patch is loaded; if not, the tool drops them with a note and a loadable schema bump.
- **Cost while it stays:** such a row, if any library holds one, silently does nothing.

### undo-reads-everything-while-a-dive-moves

- **Where:** `hyperspace/params.py:Param.follow` (called by `fractal._land`), `hyperspace/undo.py:Undo._still`
- **What it does now:** `follow` marks a write, so in every frame a fractal's view moves (a dive rate, a zoom, a pan) `Undo.tick` takes its whole fingerprint, though the follows make no step.
- **The proper fix:** let a follow move a base without moving `writes.serial`, and keep the fingerprint undo holds right about the drift some other way.
- **Cost while it stays:** inside a moving fractal the frame pays for a read of every watched setting, which the marks exist to avoid.

### undo-tag-unused

- **Where:** `hyperspace/undo.py:Undo.__init__` (`tag`, `tagged`; `State.tag`, `_differs`, `_restore`)
- **What it does now:** a stack can be given a shape its tagged ids live on, and leaves those ids alone when the shape has changed. No stack is given one: the analyzer the engine ran itself was its only user, and every analyzer's bands are now on its own stack, its layout a mark.
- **The proper fix:** delete `tag`, `tagged`, `State.tag` and the `left` they return, and the words that say a value was left because the bands changed.
- **Cost while it stays:** dead branches in the undo core that every restore walks and every reader has to understand.

### private-multitouch

- **Where:** `hyperspace/multitouch.py` (the whole module), read by `hyperspace/ui_graph.py:_scroll`, switched on by `trackpad.multitouch` in `machine.json` (`hyperspace/config.py`), started in `hyperspace/panelmain.py:main`
- **What it does now:** the GRAPH canvas can pan and zoom from one trackpad gesture, which it does by binding the private `MultitouchSupport.framework` through `ctypes` and reading every contact's position out of an undocumented per-contact record, 96 bytes on this Mac, at about 125 Hz. The public API cannot do it: macOS arbitrates a touch into a scroll or a magnify and never both, holds that lane until the fingers lift, and sends magnify events with no touches on them, so there is no centroid to pan by. Because the record is undocumented, every frame is checked before it is read — the frame number and timestamp the callback is handed must also be in the record's bytes and a position must be in [0, 1] — and the first frame that fails is the last one read for the rest of the run.
- **The proper fix:** there may not be one. No public API reports simultaneous contacts on a trackpad; `NSEvent`'s touches are only on gesture events, and magnify events carry none. The fix would be Apple shipping a trackpad API that does not arbitrate, or the canvas going without simultaneous pan and zoom. Until then the only honest improvement is narrowing what is believed: the module already reads four fields of the record and ignores the rest. The pad's own dimensions come from `MTDeviceGetSensorSurfaceDimensions`, which is the same private framework but a documented-shaped call, and a device that will not answer it leaves distances unscaled rather than guessed.
- **Cost while it stays:** a macOS update that moves a field in the record is a silent change in a private struct. What it looks like here is one line on stderr (`multitouch: a contact frame is not the layout this build knows`) and the trackpad behaving exactly as it does with the flag off — the two-finger scroll pans and the pinch zooms, one at a time — so a show does not stop, but the feature is gone until the offsets are measured again against a real trackpad. The flag is off by default, so nothing ships depending on it, and a machine that never sets it runs no private code at all. The canvas also ignores the turn the module reports, since `imgui_node_editor` has no canvas rotation to give it.

### surface-canvas-geometry-only

- **Where:** `hyperspace/ui_surface.py:_canvas` (the wall and the source), `_warp_canvas`
- **What it does now:** the editor's canvases draw the window's outline, the slices' quads and the masks over a plain ground, not the picture: the source canvas shows where each slice's `src` sits but not what part of the picture that is. The projector itself shows the picture (or the test card) with the handles on it.
- **The proper fix:** the stage texture (steps 1–4 of the display's present), or output N's `Preview`, drawn under the source canvas's handles, and the presented picture under the wall's.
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

- **Where:** `hyperspace/shaders/fx/noise.glsl`, `octaves.glsl` and `swirl.glsl` (their `@clock u_drift_t drift*scale`); `hyperspace/shaders/fx/_lib.glsl:perlin`
- **What it does now:** the drift clock has no period, so the noise's sampling coordinate grows without bound in a float32. Octaves multiplies it by up to 128 for its finest octave. Past about 2^16 cells, sampling moves in 1/128-cell steps. Past 2^23 it has no fraction left and `perlin` returns 0 there, while that octave still counts in Octaves' normalisation. At Scale 2, Drift 1 and 5 octaves this takes about 5.7 h; at Scale 64, Drift 8 and 8 octaves the finest octaves coarsen within seconds.
- **The proper fix:** a lattice hash that repeats every P cells, and the drift clock wrapped to P cells (`@clock … period`). Every octave's coordinate is 2^k × the coarsest one's, so each wraps at a multiple of P with no seam. P must be large enough that octave k's repeat (P / 2^k coarse cells) doesn't show, yet small enough to keep the coordinate's fraction. Splitting each octave's drift into whole and fractional cells before the hash is the alternative.
- **Cost while it stays:** at high Scale × Drift, a long set loses Octaves' finest detail, then Noise's and Swirl's.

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

### both-layers-modules

- **Where:** `tests/contracts/test_walls.py:BOTH_LAYERS` and `META_NAMES`; the modules listed in `BOTH_LAYERS`: `hyperspace/params.py`, `routing.py`, `routing_sources.py`, `library.py`, `undo.py`, `learn.py`, `outputs.py`, `groupwords.py`, `hot_slots.py`, `writes.py`, `listening.py` (the patch's `Tag` and the meta controller's `Inputs`)
- **What it does now:** each of these modules holds classes of both the patch layer and the meta layer (for example `params.MetaRegistry`, `routing.MetaTable`, `library.MetaMarks`), which an import cannot tell apart. The boundary test cannot classify them as one side, so `META_NAMES` lists the meta layer's names and `test_a_patch_module_reaches_the_meta_controller_only_through_the_surface` checks what a patch module takes from them.
- **The proper fix:** split each module by layer, so the boundary test can check imports directly and `BOTH_LAYERS` and `META_NAMES` go away.
- **Cost while it stays:** the guard is by name prefix, so a meta-layer name that does not start with a `META_NAMES` prefix crosses unseen; the attribute-handle test covers only the listed handles.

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
- **Cost while it stays:** a frame in such poses takes the search, a second settle and a second match more: a few milliseconds compiled (`bodynative`). In Python, where the library is not built, about 55 ms, so the worker drops frames and fits about 18 a second while they last.

### skeleton-touching-furniture

- **Where:** `hyperspace/skeleton.py:foreground`
- **What it does now:** the person is the part of the depth picture standing in front of its surroundings. A person touching the furniture beside them (sitting on a couch, a hand on its arm) is one surface with it: no person is found until they step away, or, while tracking, a blob bigger than a person is cut to the points near the body (`CENTROIDS_MAX`, `BODY_REACH`), which keeps the furniture within 25 cm of them.
- **What a crop does about it:** crop quads (`crops.py`, on the patch's cloud node) placed by hand in front of the furniture take it out of the picture before the fit reads it, and the person is found: on the owner's recording `b` with two quads round the couch, sitting on it went from 13 of 110 frames tracked to 109. Without quads, or in a room nobody has cropped, the person touching furniture is still lost.
- **The proper fix:** a background learned per pixel (the farthest depth seen while the person moves) beside the parts, so nothing has to be placed by hand.
- **Cost while it stays:** each room's furniture has to be cropped in the Kinect pane, in each patch that fits a body there; uncropped, about a second of no body each time the person brushes a couch's arm, and none while they sit on it.

### kinect2-body-fit-tuned-on-the-360

- **Where:** `hyperspace/skeleton.py` (`JUMP`, `JUMP_Z2`, the flying-pixel ramp, `FLOOR_*`), reached from `hyperspace/kinect2.py` through `KinectDevice._made`
- **What it does now:** the Kinect v2's cloud is fitted with the thresholds measured on the 360's structured-light depth: its depth step grows with distance squared (`JUMP_Z2`), and its flying pixels are ramps. A time-of-flight sensor's noise is another shape (flying pixels along every edge, multipath on shiny surfaces, a near limit of 0.5 m), and it has no accelerometer, so `skeleton.up_from_accel` gives the fit no up and it finds up from the floor alone.
- **The proper fix:** give the fit an up for a sensor with no accelerometer (the floor's normal found once and held, or a placement), then fit the v2's recordings (`tools/kinect2_probe.py record`, then `tools/body_replay.py`) and give the fit's thresholds per sensor, carried on the cloud's view, as the focal length already is. Several people are found by another tracker beside the fit (`peopletrack`), which is not this.
- **Cost while it stays:** measured, the body fit does not work on a Kinect v2. On a 30 s take in a furnished room it held a door jamb at the picture's edge as the person (tracking 1.00) and touched the person in one frame of 20; with that strip cropped it found nobody. The take is on the owner's Mac (`~/Hyperspace/kinect2-spike/take.npz`, 329 MB).

### people-depth-from-a-window

- **Where:** `hyperspace/people.py:lift` (`window_depths`, `Settings.window`, `Settings.depth_gate`)
- **What it does now:** a joint's depth is the median of the readings in a 7 × 7 square of the depth picture round it. A joint at a limb's edge (a wrist, an ankle, a hand against the body) can take its square's median from what is behind or in front of it; only a depth more than `depth_gate` (1 m) off the torso's is dropped.
- **The proper fix:** take each joint's depth from the person's own pixels: the nearest cluster of the square's readings, or a person mask (Vision's instance mask stops at four people, so a depth segmentation seeded at the torso), then measure on recorded takes of real people against a tape.
- **Cost while it stays:** a limb's joint can sit up to a metre behind or in front of where it is, on the edge of an arm or a leg; a body mask's polygon and anything reading that joint jump with it. Unmeasured on real people.

### people-false-finds-inside-the-far

- **Where:** `hyperspace/people.py:cut_picture`, `lift`, `Tracks.step`
- **What it does now:** depth is what tells the pose model's false people from real ones: the cut (`Settings.cut`) hides what lies outside its range or reads no depth, and the lift asks for enough confident joints whose depth is in range and near the torso's. Furniture or a plant inside the far that reads depth is still shown to the model and can be kept as a person, and a surface that reads none is cut from a real person as much as from a chair.
- **The proper fix:** tell a person from a thing that stands still (a learned background of the room's depth, or a track dropped when no joint ever moves), and measure it on takes (`tools/kinect2_people_take.py`) that include clothes dark in infrared.
- **Cost while it stays:** a false person can be seen in the pane, take a track number and, while it is the one found in the most frames (`people.first`), be the one the body mask and the joint lanes follow.

### people-identity-by-nearest-centroid

- **Where:** `hyperspace/people.py:Tracks.step`
- **What it does now:** each person found is given the number of the nearest track by the centroid of their joints, greedily, nearest pair first, never across 0.6 m; one not matched starts a new number, and a track not seen coasts 0.5 s.
- **The proper fix:** predict each track forward by its speed before matching, match by an optimal assignment over a cost of the whole pose (not one point), and keep a lost track's number for someone who comes back where it was lost; measured on takes of people crossing.
- **Cost while it stays:** two people crossing or passing close can swap numbers, and one who leaves and comes back (or is hidden for more than half a second) gets a new number. Nothing reads a number yet but the pane and `people.first`, whose body changes person when its holder is lost.

### hwload-private-ioreport

- **Where:** `hyperspace/hwload.py:_IOReport`
- **What it does now:** reads the Neural Engine's and GPU's energy and the GPU's residency through `libIOReport.dylib`, a private macOS library with no headers, declared by hand over ctypes, its channel names (`ANE…`, `GPU Energy`, `GPUPH`) as an M3 Max on macOS 26 names them.
- **The proper fix:** none public gives this without root; check the channel names on each new chip and macOS, or read them from a table keyed by the chip when they differ.
- **Cost while it stays:** a macOS update or another chip can rename or drop a channel; the card then shows "—" with the reason, and nothing else depends on it.

### kinect2-opencl-deprecated

- **Where:** `hs_freenect2.cpp` ("auto": OpenCL, then the CPU)
- **What it does now:** the Kinect v2's depth is decoded by OpenCL, which Apple deprecated in 2018 and still ships in macOS 26.
- **The proper fix:** libfreenect2's depth kernels ported to Metal; nobody has done it.
- **Cost while it stays:** none until a macOS drops OpenCL; then "auto" falls back to the CPU: 15 fps at 0.55 cores.

### kinect-crop-on-the-cloud

- **Where:** `graph.CloudAt.crop` (a cloud node's `"crop"` key), `crops.py`, the Kinect device's depth cut
- **What it does now:** a patch's crop quads are a key on its cloud node, edited in the Kinect pane, and applied on the Kinect's device thread in numpy: a per-pixel depth limit made once per set of quads (about 7 ms) and one comparison a pixel each frame (0.1 ms).
- **The proper fix (the owner's direction):** a crop is geometry: its own node wired into the cloud's crop port, a volume of hyperplanes closed by a flat floor and ceiling (or anything bounded), so its properties are instanced and edited in its own selection panel; the cloud node's `crop` key becomes a migration into that node. Set inclusion for any bounded volume runs as GPU compute off the frame thread. On the Mac, OpenGL stops at 4.1 (no compute shaders), so the compute side is Metal (wgpu, or torch on MPS, already a dependency) or fragment passes in a context shared with the display's; and graphics memory gets one owner that other threads post work to (an active object), each frame drawing the newest result committed, as devices already publish by one reference swap.
- **Cost while it stays:** a crop is quads only, one patch's cloud node per Kinect edited from the pane, and a change of quads costs about 7 ms on the device thread (a depth frame may be dropped while a slider is dragged).

### world-dive-shift-off-the-offset

- **Where:** `hyperspace/fractal.py` (`Dive.shift`, `go_inside`, `go_outside`, `fold_flight`), `hyperspace/shapeframe.py:drawn_offset`, `hyperspace/world.py` (`World.to_space`, `to_object`), `hyperspace/app.py` (`_space`, `_fly`)
- **What it does now:** a fractal's dive is its shape's pose (scale, 4D position) and the shape's own space turn (`ShapeState.dive_turn`), but the room placement the shape had as an object when the view went inside is kept on the dive (`Dive.shift`, a move in world units after the divide) and drawn by `drawn_offset` while inside. The world object's offset restarts at the identity at the crossing (`World.to_space`) and carries the grip's flight, which `fold_flight` folds into the pose each frame by its change since the last fold (`Dive.flown`).
- **The proper fix:** the shift is the world object's offset: `to_space` keeps it, `drawn_offset` reads only the world's offset, and the flight's change is folded into the pose while the offset is written back to the shift each frame (the body's place and a joint's hold re-taken), so the crossing hands nothing between the two.
- **Cost while it stays:** a crossing converts the shift to and from the object's offset (`go_inside`, `go_outside`); what is drawn after a fractal's walk inside is the dive's, not the world's.

### world-pose-written-through-params

- **Where:** `hyperspace/app.py` (`Mouse`, `_zoom_about`, `_px_per_unit`), `hyperspace/poi.py` (`_write`, `box_for`), `hyperspace/render.py:field_px_per_unit`, `hyperspace/geometry.py:camera_px_per_unit`
- **What it does now:** every mover writes a node's pose through its pose params (`world.pose_ids`: `position.*`, `orientation.*`, `scale`), the turns composed in the world's axes (`world.turn_params`). The mouse, the poi and a fitted field convert screen pixels at the world origin's depth through the camera, as if the target stood there.
- **The proper fix:** a screen move converts at the target's own depth (its pose's position seen through the camera of the scene it is drawn in: `geometry.eye_matrix` of that camera, the target's depth before it).
- **Cost while it stays:** a pose moved far toward or away from the camera (`position.z`, or a camera dollied in) pans by the wrong amount under the mouse and the poi.

### deck-always-holds-shape-1

- **Where:** `hyperspace/params.py:NODE_PARAMS` (the shape's `always`), `params.build_patch`, the deck's own controls and maps that name `shape.1.*` (`bindings.default.json`, `apc40.SCENE`, `gamepad.steer`'s default target, `world.MOVER_TARGET`)
- **What it does now:** `shape.1` is every deck's, whatever its graph holds: its state and params are declared with the registry, in its order, so a save writes its `values` among the rest and the factory maps can name it.
- **The proper fix:** the deck keeps no shape its graph does not hold: `shape.1`'s params declared by the graph like any shape's, the factory maps naming their target by the controls' target pickers (as the movers already do) and the save's value order read off the graph.
- **Cost while it stays:** a deck whose graph has no `shape.1` still carries its params and state, and the first shape is special in the registry's order.
### shapes-unsorted-against-each-other

- **Where:** `hyperspace/graph.py:Scene._run`, `hyperspace/render.py:draw_posed` (`_depth_pass`)
- **What it does now:** a scene draws its see-through geometries one after another in its wire order, each painter-sorted within itself and depth-tested against what solid depth is there. Each shape outside the overlap is pixel-identical to it drawn alone, and each keeps its own faces, picture, pattern and cover; but where two overlap, one shape's faint faces (below `DEPTH_ALPHA`, no depth written) are drawn over by the other even where it is behind.
- **The proper fix:** the scene sorts the see-through primitives of all its shapes together (one painter order over every shape's faces, edges and points), or draws them order-independent.
- **Cost while it stays:** two shapes that interpenetrate show the later-wired one's faint faces in front of the other's wherever they overlap. A flying camera (`camera.<n>.fly`) sees two see-through geometries from every side, so the wire order is wrong from the side where the later-wired one is behind.

### first-scene-is-named-bare

- **Where:** `hyperspace/graph.py:PARAM_PREFIX`, `param_prefix`, `scene_name`, `_geometry_port`; `hyperspace/patches.py:lift`, `spawn` (a numbered scene never renumbered to the first); and each kind below
- **What it does now:** the id rule (`<kind>.<n>` from 1, params `<node id>.<key>` over the node-state store `ViewState.nodes`) holds for the composite, switch, delay, resize, matte, cut, segment, hand mask, body mask, point cloud, shape, faces pattern, camera and instancing node (`view.ID_RULE_KINDS`), for every effect node (its kind its file, `acid.1`), for every hands node (`hands.1`, its state a `GhostState` in the store), for every keyed node's black is clear (`<node id>.key.*`), and a media channel's params are `channel.<c>.<key>`. For the other kinds the first instance is still stored, named and handled differently from the rest. The first scene is named bare, `scene` (`scene_name`), so a patch's numbered scene is never renumbered to it (`patches.lift`, `spawn`). The first geometry port is `geometry`. Outputs are numbered from `output.1`, though output 1 alone sets the frame's size and samples.
- **The proper fix (the owner's direction):** first-instance handling goes entirely. Every node's id is `<kind>.<n>` numbered from 1, and every instance is named and stored the same way, by its node id, in the node-state store: each kind joins the id rule (`view.node_owner`, `params.NODE_PARAMS` or a declaration of its own as the effects' `fx.declare`), and the migration names it (the camera).
- **Cost while it stays:** each of those kinds carries two code paths and its own prefix (`PARAM_PREFIX`); a migration has to know every exception.

### canvas-and-output-ownership-tables

- **Where:** `hyperspace/graphview.py:OWNERS` and its owner functions, `params_of`; `hyperspace/patches.py:_param_rows`; `hyperspace/graph.py:PARAM_PREFIX`, `param_prefix`; `hyperspace/params.py:PATCH_GROUPS`, `SHARED_META_GROUPS`, `part_of_id`
- **What it does now:** an id-rule node's (the shape's `shape.1.*`, the faces pattern's, a camera's and an instancing node's among them), an effect node's, a hands node's and a channel's params and every keyed node's black is clear are read off their ids (`view.node_owner`), with no table. The params not under the id rule still say their owner in tables: `OWNERS` (the canvas's ports) sends an output's `output.<n>.*` and the canvas's `output.canvas.*` to their nodes by a rule over the id; `patches._param_rows` restates the canvas's for patch membership through `PARAM_PREFIX`, which maps the canvas to `output.canvas`. Which part a param belongs to (the patch or the meta controller) is decided by its group (a per-node param is the patch's whatever its node).
- **The proper fix:** every kind under the id rule (`first-scene-is-named-bare`), so ownership is read off the id and these tables go; which part a node belongs to is a property of the node.
- **Cost while it stays:** each table must be kept in step by hand (a test holds two of them equal).

### overloaded-words

- **Where:** the stored ids and the wide code-only names below
- **What it does now:** the code-only meanings each have their own name (DECISIONS, "One meaning per word in code"). These still carry two: **shape**: the grip's inertia factor (`grip.shape`, `grip.shape_clutch`, `GripState.shape`, `Joint.shape`, `world.shaped_inertia`), and a generic desk's file of heard controls (`desk_heard.FILE`, `desk-shapes.json`, schema `desk-shapes/1`). **hands**: the hands node `hands.<n>` and the Leap tracker's settings (`hands.<setting>`, group `hands`) share the head. **geometry**: a port type, the scene's `geometry` port (which takes many), and `geometry.py`, which holds the catalog and the projection both. **eye**: the hands' reference eye and the camera's `geometry.eye_matrix` / `EYE_*`. **instances**: the instancing node's kind (`instances.<n>`) beside a numbered node's `"instance"` key in a graph entry. **layer**: a routing table's layer (`"global"` / `"preset"`), a compound form's `Layer`s and a saved spin's `layers`, `dream.layer`. **frame**: a time step, the graph section (`"frame": "wired"`), `graph.Frame` (one evaluation), a media frame. **preset**: module presets (`hyperspace.preset`, `presets/`), the bank's `preset.*` params, the routing layer `"preset"`. **view**: `graphview.View` (the canvas's) and `skeleton.View` (a depth camera's intrinsics) beside `ViewState`. **orbit**: the catalog's "Orbit" form (a great circle) beside the camera's orbit.
- **The proper fix:** one name each, a stored one through one migration step: `grip.heft` / `grip.heft_clutch` (loadable values and references, patches, `meta.desk`, device sends, the `grip` group's presets); `tracker.<setting>` for the tracker's settings (`meta.desk`, `meta.values`, `bindings.default.json`, learn tables); `desk-controls.json` moved by the machine step; `geometry.py` split into the catalog and the projection; the camera's constants and matrix as `CAMERA_*` / `camera_matrix`; the routing layers as `"shared"` / `"patch"`; the bank's params as `bank.*`; the compound form's parts as `parts`; the graph section's key and `graph.Frame` under words that do not say frame.
- **Cost while it stays:** a reader meets one word for two things at these sites, and a rename of one meaning risks hitting the other. Each stored one moves a schema of every library file or machine table it touches, for no change in behaviour.

### lfo-trigger-id

- **Where:** `hyperspace/lfo.py:register` (`lfo.trigger`, group `lfo`), `hyperspace/graphview.py:ON_GROUP`, `hyperspace/ui_tempo.py:TRIGGER`
- **What it does now:** the global trigger, which sets the meta controller's downbeat, keeps the id `lfo.trigger` and the patch group `lfo`, and each deck registers its own copy, because it also restarts that deck's synced LFOs and their per-LFO reset offsets. The panel draws it with the clock's controls and GRAPH puts it on the tempo node by name.
- **The proper fix:** a shared meta param `tempo.trigger` that only calls `Clock.trigger`, with each LFO dropping its reset offset when it sees `clock.epoch` move and holding a late trigger itself; the bindings file, the APC40's map, ⇧B and any loadable patch route renamed through a mapping that reads an old file as it was, with a backup before the first rewrite and a test that opens an old `meta.desk` end to end.
- **Cost while it stays:** the trigger's id and group say LFO, so a param list, a route row and a Learn message name an LFO control for what is the clock's; a route onto it is a patch's row on each deck rather than one meta row; and a special case in `graphview` moves its port onto the tempo node.

### hands-overlay-by-group-name

- **Where:** `hyperspace/graph.py:overlay_composites`, `HANDS_GROUP`; `hyperspace/graphview.py:Edit.rename_group`
- **What it does now:** the composites the build's run, the FX page, OUTPUT's picture and `hands_words` see through are those of the loaded patch's groups *named* "hands overlay". Renaming that group (or naming another group so) changes what they see through, with nothing said.
- **The proper fix:** a group entry carries its kind (`"kind": "hands overlay"`, written by the starter and the migration, kept by a rename), read by `overlay_composites`; the name is then only words. A loadable patch bump with a migration that gives the existing groups their kind.
- **Cost while it stays:** a performer who renames the folded hands group sees the FX page and OUTPUT name the overlay's composite as the picture, and the frame's run starts after it, until the name is put back.

### tidy-guide-cable-crosses

- **Where:** `hyperspace/graphview.py:_ranks`, `flow`; `tests/panel/test_layout_and_keys.py::test_turbo_tidy_lays_out_by_flow_and_keeps_zoom_and_place`
- **What it does now:** with the hands laid over a picture and the group open, Turbo Tidy puts a hands node's guide in the column after its hands node, four columns left of the composite that lays it on, and its cable is drawn across the composite that lays the hands' scene on. The test that no picture cable is laid over a node leaves that one cable out.
- **The proper fix:** the flow layout places a node that only adapts a source (a guide) beside its one consumer and gives a cable that skips columns the lane it was ranked into, so the drawn curve follows it. Moving every node with slack right (tried) moves the crossing to the hands node's own cable.
- **Cost while it stays:** one cable drawn over one node after Tidy on an open hands overlay; folded, as the starter and the migration leave it, the group is one node and nothing crosses.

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
- **What it does now:** the band rig's players are voices on the one shape a frame may hold (`world-shape-is-a-singleton`): drums drive its scale, position, speed, faces and tilt, the bass the W turns, the guitar the 3D turns, the vocals the phases, the backing track the copies. Each analyzer keeps the default six bands and every route picks its lane by what that band hears; the group cannot carry an analyzer's band layout or strips (`band.<id>.*` are the meta controller's), so a mic is not tuned to its instrument.
- **The proper fix:** after several shapes land, one shape per player, each its own state and pose, the rows retargeted from `shape.1.*` to `shape.<n>.*`; an analyzer device's band layout and strips carried by the group that brings it, so a kick's bands sit on the kick.
- **Cost while it stays:** the players share one body, so a hit from one reads on all of it; a kick's fast lane is the default bass band at 98 Hz, not a band tuned to the drum, and a sustained player's lanes are as slow as the default strips make them.

### sliders-in-older-strips

- **Where:** `hyperspace/paramspec.py:Widget`, `hyperspace/params.py:Param.widget`, and the effect files counted in `tests/contracts/test_no_new_sliders.py`
- **What it does now:** a continuous param that says nothing is drawn as a slider, and most effect files say nothing, so their strips are rows of sliders in file order.
- **The proper fix:** each strip gone through by hand (knobs, sections, squares for positions), looked at at the side pane's width, and its count lowered; then a knob where nothing is said, and a `slider` flag for the few that should slide.
- **Cost while it stays:** the older strips are harder to read and play than the new ones, and a change that copies its neighbour copies a slider.

### radio-ring-reads-as-an-amount

- **Where:** `hyperspace/apc40.py:ring_style`, `hyperspace/midi.py:MidiIO._detent`
- **What it does now:** a row on a radio param keeps the ring style a row is made with, the filled arc, and every radio param wraps, an ordered one too.
- **The proper fix:** a single-dot ring for a radio param, and a param's own say on whether it wraps.
- **Cost while it stays:** the ring reads as how much rather than which.

### palette-hue-rows-stay-sliders

- **Where:** `hyperspace/ui_fx.py:strip` (the packed `_hue/_sat/_val` and `_from/_to/_turn` rows), `hyperspace/shaders/fx/palette.glsl`
- **What it does now:** the Palette's wrapping params (`hue_turn`, `a1_hue` … `a4_hue`) are drawn by its colour views, and in its plain-slider view as sliders in packed rows beside their saturation, value or slice ends; none carries the `knob` flag.
- **The proper fix:** a packed row that can hold a knob among its sliders (a hue knob beside its sat and val sliders, the slice's turn as a knob after from → to), then the flag on those params.
- **Cost while it stays:** the Palette's hue params slide while every other wrapping hue or angle in the strips turns.

### record-first-two-channels

- **Where:** `hyperspace/media/record.py:_Writer._sound`, `hyperspace/media/record.py:_DeviceCapture`
- **What it does now:** a recording's sound source with more than two channels (an audio interface, an `audio-in` bus) gives the file its first two; a device captured for the recording opens at most two channels.
- **The proper fix:** a channel pair (or a mixdown) chosen beside the sound on the OUTPUT page, kept in `machine.json`'s `record` namespace, and the device's stream opened at the channels the pair needs.
- **Cost while it stays:** an interface whose show mix is not on inputs 1–2 records the wrong channels; the workaround is a loopback device (BlackHole) carrying the mix.

### record-plain-mp4

- **Where:** `hyperspace/media/record.py:_Writer._open`
- **What it does now:** the file is a plain MP4, whose index is written when the recording stops. A recording cut short by a crash, a force-quit or a power cut leaves a `.mp4.part` no player opens.
- **The proper fix:** a fragmented MP4 (`movflags=frag_keyframe+empty_moov`), playable up to its last fragment, checked against Instagram's upload and the editors the owner uses; or a periodic `.mov` with a recovery remux at the next launch.
- **Cost while it stays:** a crash loses the whole take, not its last second.

### thumbnail-off-air-cold-frame

- **Where:** `hyperspace/deck.py:Fade.snapshot`, `hyperspace/app.py:_draw_render`
- **What it does now:** a deck off air that is saved while nothing draws it is drawn once for its thumbnail. A look that builds over frames (feedback, a look-back, a video still opening) is caught on its first frame.
- **The proper fix:** draw the waiting deck for a short run of frames at the snapshot's size before the picture is taken, within a frame budget the deck on air is never charged for.
- **Cost while it stays:** the thumbnail of such a patch saved off air is dark or bare until it is saved or retaken on air; `tools/backfill_thumbnails.py --redo` retakes them warm.

### thumbnail-not-trashed-on-overwrite

- **Where:** `hyperspace/library.py:Library.write_thumb`, `hyperspace/library.py:Library._move_thumb`
- **What it does now:** a new thumbnail replaces the old one with no copy kept, and a thumbnail carried by a rename or a move is left behind when a PNG already sits at the place it would go.
- **The proper fix:** trash the replaced picture beside the patch copy a save trashes, and on a carry trash the picture in the way.
- **Cost while it stays:** restoring an overwritten patch from the trash brings back its file with the newer save's picture until it is retaken; a rename onto a slug that has a stray PNG shows that stray as the patch's picture.

### bindings-factory-by-hand-lists

- **Where:** `hyperspace/routing.py:seed_factory` (`APC_NEW_ROWS`, `META_CONTROLS`, `KEY_NEW_ROWS`), `Bindings`' load and save
- **What it does now:** `meta.desk` is the whole table. A factory row reaches a Mac whose `meta.desk` already holds a table only if it is in one of three hand-kept lists, added in memory where its control or chord is free; a factory pad row, any other factory desk row and a changed default on a control in use never arrive, and a seeded row the owner deletes is added again at the next load.
- **The proper fix:** `meta.desk` as an overlay on the factory table, as `navigation.json` is (`ui_nav.merged`): the factory rows always load, the store holds differences. The app writes the table on every edit, so this takes differences-only saving, a deleted factory row recorded as one switched off, and a schema bump with a migration of the tables in use.
- **Cost while it stays:** every new factory row needs an entry in one of the lists or it reaches no Mac that has a table; a default cannot be changed for such a machine; a deleted factory key or desk row of those lists cannot stay deleted.

### flight-fixed-clip-planes

- **Where:** `hyperspace/geometry.py:EYE_NEAR`, `EYE_FAR`, `eye_matrix` (every caller takes the defaults: `graph.py`, `render.py`, `ghost.py`, `poi_guide.py`)
- **What it does now:** every camera's near and far planes are the constants 0.05 and 1000 world units, whatever its sandbox's size.
- **The proper fix:** a flying camera's near and far follow its sandbox (near a fraction of the radius, far past the far side), with the depth range checked against what the scene's depth test needs.
- **Cost while it stays:** a sandbox under about half a world unit across cuts the content the camera flies close to; one past a few hundred units in radius cuts its far side.

### flight-fitted-field-through-the-camera

- **Where:** `hyperspace/render.py:Renderer._copies_of`, `field_px_per_unit`
- **What it does now:** a fitted instance field (`instances.<n>.fit`) is laid out through the camera it is drawn through, by that camera's field of view and the world origin's depth before it.
- **The proper fix:** a fitted field is laid out through the reference camera (the default camera) while the camera that draws it flies, as `sandbox.fit` already lays it out.
- **Cost while it stays:** a flying camera re-lays a fitted field out every frame as it moves: the copies grow, shrink and move with the camera's distance to the origin, and the sandbox fitted round them no longer matches what is drawn.

### flight-lattices-flat

- **Where:** `hyperspace/field.py:field` (its rows: a centre on screen, a scale and an alpha), `hyperspace/render.py:Renderer._copies_of`
- **What it does now:** a 3D lattice's copies are laid in the geometry's plane, each at a 2D centre with a scale and fade from its depth (the field's own `perspective`), not at a 3D position.
- **The proper fix:** an instance field's copies get true 3D positions in the geometry's frame, drawn through the camera like any geometry.
- **Cost while it stays:** a camera flown round or through a 3D lattice sees a flat sheet of copies, its depth only painted on.

### flight-sandbox-sphere-only

- **Where:** `hyperspace/sandbox.py:fit`, `hyperspace/flight.py:Sphere`
- **What it does now:** the sandbox is the bounding sphere of what the camera's scenes draw.
- **The proper fix:** an ellipsoid or a box round the content: the same unit sphere under a scale per axis and a turn (`Sphere.to_world` / `to_unit` become that affine map), the flight model unchanged.
- **Cost while it stays:** a flat layout (a grid of copies, a wide ring) leaves most of its sphere empty, so the camera spends much of its flight far above or below the content.

### flight-hands-reference-eye

- **Where:** `hyperspace/ghost.py:calibration` and the hands' placement (`through_eye`, `Settled.ref`); `hyperspace/sandbox.py:members` (a hands node is no member)
- **What it does now:** the hands are placed in the world by a calibration fitted to the reference eye (the default camera at `EYE_DISTANCE`), whatever camera sees them, and the sandbox does not bound them.
- **The proper fix:** decide what hands mean for a flying camera (riding with the camera as a cockpit's, or a place in the world the sandbox includes) and calibrate or bound them to it.
- **Cost while it stays:** a flying camera that leaves the reference eye's place sees the hands from the side or behind, or not at all, and a person's reach no longer maps to what is in front of them.

### flight-sandbox-on-air-only

- **Where:** `hyperspace/app.py:_fit_sandboxes`
- **What it does now:** the host fits the sandbox goal only for the on-air deck's flying cameras; an off-air deck's flying camera flies on in the goal it last had (the default sphere about the origin until it is fitted).
- **The proper fix:** fit each deck's flying cameras against that deck's own graph and world, as the off-air integrate already runs per deck (`_off_air`).
- **Cost while it stays:** a camera flown off air is bounded by a stale or default sphere, so it can wander away from what its scenes draw until its deck goes on air.

### probe-no-cpu-per-pass

- **Where:** `hyperspace/probe.py:passes`, `hyperspace/surface/seen.py:_passes`
- **What it does now:** `hyperspace probe passes` says each node's GPU time (the renderer's timer-query median over the last 60 frames) and no CPU time per pass, because the renderer keeps none; `probe sample` says where the whole frame thread's CPU goes, by stack, not by node.
- **The proper fix:** a per-node CPU timer in the renderer's pass loop (one `perf_counter` pair a node, kept beside `PassTimer`'s medians) read by `status.gpu_rows`, once its cost on the frame is measured.
- **Cost while it stays:** a node that is slow on the CPU (a Python hook, an upload) shows as cheap in `passes`; it can be found only by sampling.

### probe-old-engine-by-status

- **Where:** `hyperspace/probe.py:state`, `activity`, `_parts`
- **What it does now:** an engine that does not list the `probe` read (an older build) is asked by `status`, `decks`, `analyzers` and a snapshot instead, which cannot say the undo depth, the patch of the deck the client is not on, the people found or the analyzers' levels (`missing` lists them), and costs the frame the whole SYSTEM status read.
- **The proper fix:** delete the fallback once no engine in use lacks the `probe` read.
- **Cost while it stays:** a second path through `probe.py` that only an old engine takes, and `status`'s extra cost (its device rows, and the Vision hardware sampler while a people tracker is listed) on each ask.

### pass-timer-reads-at-lag-3

- **Where:** `hyperspace/render.py:PassTimer.end_frame` (`LAG`), `PassTimer.__init__`; `tools/glguard_allow.json`
- **What it does now:** the render graph's GPU timer begins and ends a time query around every node each frame and reads each frame's results `LAG` (3) frames later with `q.elapsed`, which waits if the result is not ready (moderngl cannot ask first). On the show Mac a read 3 frames late still waited for the field range while a read 8 late did not (ARCHITECTURE §2, "GL calls that wait"), and Apple GPUs sample time only at stage boundaries, so each query may split the frame's render encoders. Its first read, at construction, waits once per renderer.
- **The proper fix:** place a `gpu.Fence` after each frame's queries and read them only once it is done, skipping a frame that is not ready (the reads as `gpu.Deferred` work at `gpu.TIMER` priority); and, if the Mac shows the queries cost GPU time (plan 113 §8.1 H1), time one frame in N or only while SYSTEM or GRAPH's **gpu cost** chip is open.
- **Cost while it stays:** every frame may wait for the GPU in `end_frame` when the queue is deeper than 3 frames, and every node may pay an encoder split; both are unmeasured on the Mac.

### late-reads-at-a-fixed-lag

- **Where:** `hyperspace/media/publish.py:NdiOut._read` (NDI out, the pack read one frame later), `hyperspace/media/record.py:Nv12Pass.read`, `Recorder._hand` (the recorder, one frame later), `hyperspace/outputs.py:Snapshot.start`, `Snapshot.collect` (thumbnails and previews, one frame later), `hyperspace/outputs.py:PreviewTextures._hue_start`, `_hue_collect` (the previews' hue, one frame later), `hyperspace/mandel.py:SkipGate.read` (`SKIP_LAG` 3 passes), `hyperspace/render.py:FaceIds.draw`, `FaceIds.counts` (`FACE_ID_LAG` 2 fills); `tools/gpu_wall.json`
- **What it does now:** each packs a GPU result into a buffer (or ends a query) itself, outside the GPU layer, and reads it a fixed number of frames or calls later. A read sooner than the GPU's queue is deep waits for the queue.
- **The proper fix:** each moves onto `gpu.LateRead` (the field range's road): the pack through the layer, the read once its fence says the GPU has finished, else on a later frame; the timing-free ones (the previews' hue, thumbnails) also through `gpu.Deferred`.
- **Cost while it stays:** NDI out, a recording and a patch thumbnail can each make a frame wait for the queue while it runs; the Mandelbrot skip and the faces' counts can wait on deep-queue patches.

### mask-readback-on-the-frame

- **Where:** `hyperspace/masks.py:MaskPasses.readback` (called by `graph.py`'s segment and Vision nodes)
- **What it does now:** builds the source's mipmaps, draws it down and reads it into a NumPy array with `fbo.read_into(array)` on the frame thread, which on the show Mac waits for the GPU's whole queue on each request. Packing into a buffer and reading it on the next call measured worse (34 frames ≥ 100 ms against 0), because the next call comes before the queue has drained past the pack.
- **The proper fix:** pack through `gpu.LateRead` (a ring of them, one per request in flight) and hand the bytes to the worker once `take` returns them.
- **Cost while it stays:** every Vision or segmentation request costs the frame the GPU's queue (§5.1 H3 measures it on flow/flow-obstacle).

### style-weights-licence

- **Where:** `hyperspace/styleweights.py`
- **What it does now:** each machine downloads the network from its authors' own address. Their repository is Apache-2.0; it does not say whether that covers the checkpoint.
- **The proper fix:** the authors' or Google's word on the checkpoint, or a network trained for Hyperspace on its own visuals.
- **Cost while it stays:** the weights may not be put in the app's download or passed on, and a machine with no internet has no Style until its `style.npz` is copied in by hand.

### style-rate-unmeasured

- **Where:** `hyperspace/stylenet.py`, `hyperspace/stylework.py`
- **What it does now:** the network has run on a CPU alone. Its rate on the show Mac and on the RX 6900 XT is an estimate (about 24 to 35 ms a picture on the Mac with nothing else drawing), and nobody has seen it beside a show.
- **The proper fix:** `tools/style_bench.py` on both machines, alone and beside a running patch, and Quality's sizes set by what it says.
- **Cost while it stays:** a show patch with a Style on may drop frames, and Quality may start on the wrong choice.

### transfer-weights-licence

- **Where:** `hyperspace/transferweights.py`
- **What it does now:** each machine downloads the network's parts from Hugging Face. Stable Diffusion 1.5 is under CreativeML OpenRAIL-M, whose use restrictions travel with it; the brightness ControlNet and the one-step LoRA have terms of their own, which nobody has read for shipping the app.
- **The proper fix:** each part's licence read and recorded, and any that forbids it replaced, before Hyperspace is given to others with Transfer in it.
- **Cost while it stays:** the weights may not be put in the app's download, and a machine with no internet has no Transfer until `weights/transfer/` is copied in by hand.

### transfer-rate-unmeasured

- **Where:** `hyperspace/transfernet.py`, `hyperspace/transferwork.py`
- **What it does now:** the network has run on a CPU alone. Its rate on the show Mac and on the RX 6900 XT is an estimate, a few pictures a second, and so is Quality's choice of sizes. Smoothing mixes picture by picture, so it lasts longer on a slower machine.
- **The proper fix:** `tools/transfer_bench.py` on both machines, alone and beside a running patch; Quality's sizes set by it, and Smoothing counted in seconds.
- **Cost while it stays:** a patch with a Transfer on may drop frames, and one tuned on one machine is steadier or jumpier on another.

### transfer-look-faults

- **Where:** `hyperspace/transfernet.py`
- **What it does now:** at full Amount a shape can show with the footage through it; over a plain part (a clear sky) shapes lie flat, and come and go as the control moves; a faint patch stays faint; low Material makes things of its own (wheels, windows); Detail weakens or strengthens the whole as well as choosing its sizes.
- **The proper fix:** judged by playing it: a push evened out again after Detail, a gate on plain footage, and steadiness that follows the footage's motion.
- **Cost while it stays:** some footage and controls need their settings looked for, and a few give nothing good.

### dream-picture-round-trip

- **Where:** `hyperspace/dreamhook.py` (the picture read into the worker's host array, `gl.fbo.read_into(buf)`; the result written from memory, `gl.result.write(array)`)
- **What it does now:** each submit reads the dream's input picture back into client memory, and each result is uploaded from client memory, both on the frame thread, both GL calls that wait for the GPU's queue on the show Mac.
- **The proper fix:** the picture through `gpu.LateRead`, as `mask-readback-on-the-frame`; the result through `gpu.upload`.
- **Cost while it stays:** a patch with the dream on waits for the queue twice per dream step.

### uploads-from-memory

- **Where:** `hyperspace/mandel.py:RefOrbit` (`self.tex.write(bytes)`), `hyperspace/media_tex.py:MediaTextures.preview` (`slot.tex.write(array)`), `hyperspace/graph.py`'s segment node (`tex.write(up.tobytes())`)
- **What it does now:** each writes a texture straight from client memory (`glTexSubImage2D` from a pointer), which on the show Mac waits for the GPU's queue; a camera frame did so for 11 ms until it went through a buffer. The segment mask measured 0.03 ms at its size.
- **The proper fix:** each through `gpu.upload`, as `media_tex.MediaTextures` uploads a channel's frame.
- **Cost while it stays:** a Mandelbrot dive's orbit change and an open channel preview can each make a frame wait.

### gpu-queue-unbounded

- **Where:** `hyperspace/app.py:main`'s loop (`root.pacer.end_frame`), the render work no drawable paces (offscreen outputs, the atlas, GRAPH's pictures, thumbnails)
- **What it does now:** only the swaps pace the loop, so work drawn but never presented can let the CPU queue more than the drawables' 2–3 frames of GPU commands. On `flow/flow-obstacle` the frame thread blocks in draw calls with the queue full (p50 22.7 ms, 140 of 2342 frames over 40 ms) while the GPU timer reports about 4 ms of passes.
- **The proper fix:** find what fills the queue (plan 113 §8.1 H1–H4); then bound it in the GPU layer: a `gpu.Fence` placed each frame, and the frame thread holding the next frame back only while the GPU is more than a set number of frames behind.
- **Cost while it stays:** every wait for the GPU lasts as long as the queue is deep, so no fixed lag is safe, and a GPU-heavy patch hitches with no single cause in its stacks.

### control-slot-over-budget

- **Where:** `hyperspace/surface/device.py` (the clients' drain), `hyperspace/surface/wire/server.py` (serve and land)
- **What it does now:** with two clients attached, the control server's slot measured p99 4.73 ms on the show Mac against its 2 ms line (plan 112 E1; 0.92 ms with none); the landing's hard stop is `BUDGET_MS` (4 ms).
- **The proper fix:** measure where the slot's time goes with two clients under `tools/hitchtrace.py --ms 8` (plan 113 §8.4) and cut it: the undo snapshot per batch was most of it on Linux.
- **Cost while it stays:** each attached client costs the frame up to about 2.5 ms at p99, so a show with Telephone and the panel process attached leaves less of the frame for drawing.

### warm-up-hangs

- **Where:** start-up (`app.main` until the first presented frames) and `loadable.LoadedPatch.load`
- **What it does now:** the first 20 s after an engine starts run at 5–10 fps with half-second hangs, and a patch load brings about one 250 ms hang, on the show Mac (plan 112 R0). Shaders, pipelines, atlases and models are made at first use, inside a running frame.
- **The proper fix:** find each first-use cost (plan 113 §8.2 H5–H8, `tools/hitchtrace.py --from-start`) and do it at launch or at the load, behind a load screen, before the first frame that is shown.
- **Cost while it stays:** a restart or a patch change in a show is visible as stutter.

### stat-on-the-frame-thread

- **Where:** `hyperspace/library.py:Library._walked`, `default_name`, `_files` (asked by the library's read, `surface/library.py`); `hyperspace/watchdog.py:Watchdog.counts` (asked by `surface/status.py:read`)
- **What it does now:** with the panel drawn, or a client reading the library, each read of the library's list stats every folder of loadable patches, a few files beside them, and the stall log: about 13 `os.stat` calls a frame, on the frame thread. Each lets go of the interpreter lock, and waits up to 5 ms for it beside a busy Python thread. (The watched files are not among them: `filewatch` looks at those.) Which callers the show Mac still has is not measured.
- **The proper fix:** keep the walk and `default_name`'s answer while `filewatch.serial("library", …)` stands still, once every write into the tree goes through `Library._sync`, so a write of the app's own is listed at once; read the log's size where it is written. Then `hyperspace probe sample` on the Mac for what is left.
- **Cost while it stays:** a slow disk or a cloud-synced folder can stretch a frame by the length of a `stat` while the library's list is on screen.

### library-files-read-on-the-frame-thread

- **Where:** `hyperspace/library.py:Library.load`, `read`, `_doc`
- **What it does now:** a load, and any read of a patch file that is new or whose mtime moved, opens and parses the file on the thread that asks, which for the app's commands is the frame thread.
- **The proper fix:** read and parse on a worker (as `filework.Worker` keeps a stalled disk off the frame), and land the parsed document between frames.
- **Cost while it stays:** a stalled cloud-synced library (a file not yet downloaded, a drive not answering) freezes the picture until the read returns.

### stall-log-blind-below-two-seconds

- **Where:** `hyperspace/watchdog.py` (`LIMIT`), `hyperspace/app.py:main`
- **What it does now:** the stall log records a whole-loop stall only after 2 s, so a 50–500 ms hitch leaves nothing.
- **The proper fix:** write each of the GPU layer's hitch rows (`gpu.Stages.hitches`, which `probe stages` reads from memory) over a lower threshold (250 ms) to the stall log as a `hitch` entry, with every thread's stack, from the watchdog's thread.
- **Cost while it stays:** a show's hitch leaves no trace unless someone was tracing.

### plain-launch-replaces-the-engine

- **Where:** `hyperspace/cli.py` (a launch with no verb), `hyperspace/daemon.py` (the engine's lock)
- **What it does now:** a plain `hyperspace` launch is a whole engine of its own and replaces the one `hyperspace engine start` made, closing it (plan 112 R0); `tools/hitchtrace.py` does the same, so a running engine is stopped first.
- **The proper fix:** a plain launch that finds an engine running attaches a panel to it, or refuses in words naming `hyperspace engine stop`.
- **Cost while it stays:** a second launch before a show closes the engine the show was started with.

### buffer-writes-in-flight

- **Where:** `hyperspace/render.py:Renderer._upload_posed`, `Renderer._rows_into_ibuf`; `hyperspace/ghost.py:Geometry.draw`, `TetherLabels._render`; `hyperspace/graph.py:_CloudGL.upload`; `hyperspace/fractal_gl.py:CellDraw.upload`; `tools/gpu_wall.json`
- **What it does now:** each writes a vertex or instance buffer from memory every frame (or on a change), outside the GPU layer, into storage a draw queued in an earlier frame may still read. GL then waits or copies; how Apple's GL over Metal does it is not measured.
- **The proper fix:** each writes through the layer: fresh storage first (`orphan`), as `gpu.upload` does for a texture, or a ring of buffers whose slot's fence is done.
- **Cost while it stays:** a per-frame write may wait for the GPU on a deep queue (plan 113 D4 asks the Mac whether it does).

### lock-search-on-the-frame

- **Where:** `hyperspace/mandel.py:_seek`
- **What it does now:** the first move of a term in a view that is not centred on a landmark searches the view for one on the render thread. Compiled (`mandelnative`) that is under 0.1 ms at the median and 4 ms at worst over the dive points on a cloud machine; in Python, where the library is not built, 2.5 ms and 100 ms.
- **The proper fix:** none needed once every install has the library; without it, a search on a worker, drawing the terms as they were until it answers.
- **Cost while it stays:** without the library, a dropped frame or more when a hand first takes a term after a free pan or zoom.

### reach-off-a-landmark

- **Where:** `hyperspace/mandel.py:Reach._round`
- **What it does now:** a term's safe range follows the lock's landmark, or the one the view is centred on. A view on neither (after a free pan, before the first move of a term) shows none and says so, as a search of the view for one in Python takes up to about 100 ms.
- **The proper fix:** where the library is built, search the view as the lock does (`_seek`): it takes a few ms at most.
- **Cost while it stays:** no range in such a view until Snap, Next or, with Lock on, the first move.

### wire-unreached-by-words

- **Where:** `hyperspace/surface/wire/remote.py:_unreached`; `hyperspace/surface/wire/server.py:Server._read`, `READ_BUSY`
- **What it does now:** the server answers a read its request's time did not reach, or one it skipped as too dear for the time left, as a ``busy`` refusal in the words `READ_BUSY`. The panel tells that apart from a read the engine reached and refused ``busy`` itself (a read asked faster than it allows) by comparing the words, since only a reached read takes its turn at the back of the next request.
- **The proper fix:** give the server's own answer a form of its own on the wire (a refusal code such as ``unreached``, or a field beside ``r``), read by `answer_of` into a distinct value.
- **Cost while it stays:** a change to `READ_BUSY`'s words that `remote.py` does not see makes the panel treat every unreached read as reached, so reads behind a dear one can starve again; `test_a_budget_that_reaches_one_read_a_request_refreshes_every_read_within_as_many_requests` fails if they do.

### gil-held-dump-waits-in-its-side-file

- **Where:** `hyperspace/watchdog.py` (`Watchdog._collect`, `_arm`, the SIGUSR1 registration)
- **What it does now:** faulthandler's dumps (`kill -USR1`, the GIL-held timer) go to the process's side files (`stall.log.<pid>.usr1|timer.<moved>`), and the watchdog's thread moves them into `stall.log`. While the process holds the GIL, that thread cannot run. So a dump of a hang inside a C call stays in its side file until the process lets go, or until the next launch moves it. Until then, read it with `cat <home>/stall.log.<pid>.*`.
- **The proper fix:** move the dumps without Python, for example with a small C helper thread (or a child process holding the side files' descriptors) that copies a side file into the log under the log's `flock` once it stops growing.
- **Cost while it stays:** during a GIL-held hang, `stall.log` itself shows nothing new. The dump is whole, but in the side file beside the log.

### panel-swap-hitches-unexplained

- **Where:** `hyperspace/panelmain.py` (the swap, `glfw.swap_buffers`), `hyperspace/frametimes.py` (`PanelFrames`)
- **What it does now:** on the show Mac, under a load average of 30–40, the panel process showed 115–200 ms frames with most of the time in `swap`. Nothing in the code says why: with the default pacing the swap interval is 0, so the swap should not wait on the display. Each hitch now carries, for the part that took it, `cpu_ms` and `preempted`, plus `frame_cpu_ms` and `load` (`probe panels`). These tell three causes apart. `cpu_ms` near the part's length means the driver was working. Little CPU means the loop thread was not running. A high `load` with many forced switches then means it waited for a CPU; a low `load` means it waited on the GPU or the window server. On macOS `preempted` counts the whole process's switches (`preempted_of`), so there it is the weaker sign and `load` the stronger. Nothing is changed until a calm Mac says which it is.
- **The proper fix:** run the check on a calm Mac (load under 4, nothing else drawing): `hyperspace engine start --panel process`, the panel open on GRAPH with the inset shown for 60 s, then `hyperspace probe panels` three times, 20 s apart. No swap hitch over 50 ms means the hitches were load: close this entry. Swap hitches on a calm Mac with low `cpu_ms` are a wait on the window server: try `--pace vsync` against `paced` (`probe panels` again), and look at the GL context's swap behaviour while the window is occluded. Swap hitches with high `cpu_ms` are driver work: sample the panel during one with `hyperspace probe sample --panel`.
- **Cost while it stays:** the panel may hitch for 100–200 ms under load, and nobody knows whether a calm show Mac does too.

### pacing-quality-checked-only-live

- **Where:** `tests/contracts/test_picture_spike.py` (`test_a_pacing_cell_on_a_calm_machine_reads_and_shows_most_frames_at_the_displays_rate`), `tools/picture_spike/pacing.py`
- **What it does now:** CI checks only that a pacing cell's frames are published, read and shown in order. How well the panel keeps pace (the share of frames it reads and shows, its rate) is checked only by a `live` test, which CI does not run, because real processes on a shared runner do not keep time.
- **The proper fix:** run the cell on a simulated clock shared by the engine and the panel, so its shares and rate are the same whatever the runner gives it, and assert them in the fast tier.
- **Cost while it stays:** a change that slows the panel's pacing, without breaking it, passes CI until someone runs `pytest -m live` on a calm machine.

### channel-seek-same-position

- **Where:** `hyperspace/ui_media.py:_transport_line` (the position track's press)
- **What it does now:** a channel's playhead seeks only when `channel.<c>.pos` changes by more than `media.spec.POS_LATCH` (`Transport.step`), so a press on the side pane's position track at the position last written would not seek. The pane first writes a value `2 × POS_LATCH` off it, then the drag writes where the pointer is.
- **The proper fix:** an engine verb that seeks channel `c` to a position whatever `pos` was (`Surface`, the wire, `Channels`), which the track sends on a press; `pos` stays a latch for routes.
- **Cost while it stays:** a press at the last position moves the position param by two millionths of the clip, which an undo step and a route reading `pos` see.

### bench-hw-not-run-on-a-mac

- **Where:** `tools/bench_hw.py` (every case but `alone` and `record`)
- **What it does now:** the on-hardware benchmark has run only on Linux, where its dream, Vision, camera, Syphon and MLX cases are skipped. Their patches, timers and drivers are tested with fakes (`tests/contracts/test_bench_hw.py`); the real ones have never run. The minute a run is said to take is an estimate.
- **The proper fix:** on a calm show Mac, run `uv run python tools/bench_hw.py --ref HEAD` (the same code twice). Every case should be measured, none `BROKEN` or `skipped`, with "no change past the noise"; fix what is not, correct the time in `docs/ENGINEERING.md`, and delete this entry.
- **Cost while it stays:** a first run may find a case broken, or a threshold that flags noise as a change.

### rekordbox-reader-unmeasured

- **Where:** `rekordboxfollow.py`, `rbscreen.py`, `rbgrid.py`
- **What it does now:** the beat's phase from the elapsed text and the beatgrid has not been scored against the beat on a playing deck, and the follower and its source process have not run against Rekordbox. Its fields are found by Rekordbox's English tooltips and the tree's order in the 2-deck layout; the 4-deck layout has not been read since a synced deck's tempo block was found, and `WIDE` as a tempo range is a guess.
- **The proper fix:** at the decks, run `tools/rekordbox_ax_spike.py` (`discover`, `watch`, `phase`) and hold the results to its pass marks; then TESTING-GUIDE L211. Fix what fails, and delete this entry.
- **Cost while it stays:** the phase may be off by a constant or a drift (nudge takes up a constant); a layout, language or version of Rekordbox may read nothing; Rekordbox has been seen to lose its window from the accessibility tree.

### rekordbox-followed-deck-is-a-guess

- **Where:** `rekordboxfollow.Follower._look`
- **What it does now:** follows the deck it already follows while that plays, else the first that does, whichever is MASTER or audible. The MASTER button's title, value and help read the same either way. A title is looked up once, in the copy of the library made at the first lookup.
- **The proper fix:** find what in the tree marks the master deck (or take the faders and crossfader for the audible one) and follow it; copy the library again when a title is not found.
- **Cost while it stays:** through a transition the clock holds the outgoing deck's tempo until it stops; a track imported after linking gives its tempo alone.

### laid-over-stops-at-switch-delay-resize

- **Where:** `hyperspace/graph.py:_Build.laid_over`
- **What it does now:** it follows a picture to a composite's `over` through effects, cuts and segments only. A scene that gets there through a switch, a delay or a resize clears to the window's ground, and an effect before one of them does not keep see-through.
- **The proper fix:** follow those three nodes' picture paths too, make the ground each paints when it has no picture see-through where it is laid over, and pin each path in `tests/graph/test_scenes_and_composites.py`.
- **Cost while it stays:** on an opaque window such a scene covers the whole of the composite's `under`, so the layering looks like a replace.

### lights-untried-on-hardware

- **Where:** `hyperspace/lights/`
- **What it does now:** sACN, Art-Net and the Enttec USB Pro messages are written to their published shapes and tested against this code's own reading of them (a pseudo-terminal stands in for the adapter); no fixture, node, console or adapter has been tried.
- **The proper fix:** on the show Mac, drive a fixture by each of the three, receive from a console, and fix what differs.
- **Cost while it stays:** a rig may read nothing, or colours may be wrong.

### lights-protocol-gaps

- **Where:** `hyperspace/lights/sacn.py`, `artnet.py`, `source.py`
- **What it does now:** there is no RDM (nothing discovers or addresses a fixture); Art-Net answers no ArtPoll, so a console that only finds nodes by polling will not list Hyperspace; two sACN sources of one universe are not merged by priority, the later packet stands; only channels 1 to 32 of an input are sources; there are four groups and no pan or tilt; a sACN or Art-Net input takes any sender on the network.
- **The proper fix:** RDM over the USB Pro and Art-Net (ArtTodRequest, ArtRdm); an ArtPollReply; priority merging; more lanes a client; motion as params of a group.
- **Cost while it stays:** addresses are set on the fixtures and typed in; some consoles need the computer's address typed; moving heads cannot be aimed.

### lights-rig-written-by-the-panel

- **Where:** `hyperspace/ui_lights.py`, `lights/rig.py`
- **What it does now:** the panel writes `machine.json`'s `lights` namespace and reads `lights.status.json` itself, not through the control API.
- **The proper fix:** a verb and a read on the control API, which the panel and the command line use.
- **Cost while it stays:** a panel on another computer cannot set up the engine's rig.
