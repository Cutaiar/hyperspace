# Plan 104: the engine boundary, a remote control receiver, and the control window out of the render process

**Status: a plan, decided.** The owner has answered every question. The decisions
are rows in DECISIONS.md, under "The control API". Every recommendation not marked as
the owner's is mine. No application code changes. This branch adds one tool,
`tools/panel_reach.py`, its generated output under
[`assets/104-engine-boundary/`](assets/104-engine-boundary/), and this document.

Tags, as in plans 91 and 103: **[R]** read in the code at this branch's base, **[M]**
measured here, **[I]** inferred and not verified. **[W]** marks a fact about a library
or the OS that I recalled from its documentation and did not check here. Paths are
relative to `hyperspace-python/hyperspace/` unless they start with `tools/`, `tests/`
or `docs/`. A reference names a module and a symbol, never a line number, except for
DECISIONS rows, which have no ids (`DECISIONS.md` line N).

**Inputs, not authority.** Plan 103 (Telephone's joint decisions D1–D15), plan 91's
brief (branch `engine-boundary-brief`), plan 90 §4 (the VST plugin's R1–R8, branch
`claude/vst-scope`) and plan 95 (the DAW plugin spike) are read here as statements of
need. Where they disagree with the code, the code wins.

---

## 0. At a glance

**The owner's goal.** A network-addressable control surface, the *remote control
receiver*. HTTP was the first word for it, but the transport is open (§0.1). Its first consumer is Telephone. The same surface must serve the
VST/DAW plugin, a phone and a second Mac, and, in principle, the whole control window
must be able to run in another process from the one that renders.

**What this reverses.** Plan 91's brief records the owner as "not ready to decouple
the UI from the renderer". The structural audit's UI-decoupling phase was rejected in
plan 58 §6 because "`dkit` is orthogonal, and no preparation is wanted" for that wave,
not because the split was judged wrong. DECISIONS line 33 still reads "One Python
process: a moderngl renderer, sounddevice capture and an imgui control panel". This
plan proposes replacing that row (§7.1).

**The shape I recommend.**

1. **One client API, in the engine, that every controller uses, the panel included.**
   It has three channels, as plan 103 D1 proposed: a **snapshot**, a **command
   batch**, and an **event feed**. Two more channels sit beside them: **fast feeds**
   (values and lanes a client has subscribed to, latest-wins) and **pictures**
   (textures in process, shared surfaces on one Mac, and encoded streams across
   machines later).
2. **Commands land in the scene-setter slot (frame step 2), whole or not at all.**
   Each batch is one undo step, carries a compare-and-set guard, and returns the
   engine's own refusal words. `graphview.Edit` is already this shape and becomes
   the API's core, not a panel module.
3. **Questions move into the engine.** Replace/Keep, the patch-conflict sheet, the
   device-removal sheet and an armed Learn become engine-held question objects
   that any client may answer. `learn.Learn.pending` already works this way.
4. **The panel moves in four steps:** first behind a ratcheted import wall, then onto
   a mirror, then onto a transport, and only then into its own process. Each step
   ships on its own. Two panels on one engine are supported from the start, and
   everything runs on one machine for now (§0.1). Telephone's first slice is built
   on the same API in the first phase, so the API is proven by an outside consumer
   before the panel relies on it.

### 0.1 What the owner has answered

| Question | The owner's answer | What changes in this plan |
|---|---|---|
| A client and a desk write the same base in one frame (§3.2) | **Last writer wins.** An unlikely edge case, not to be a point of contention | No tie rule and no test to pin today's order. The client slot runs last in the scene-setter slot, so a panel write still lands after a desk's, as today |
| Two full panels live at once (§3.3) | **Yes, and gracefully: it need not be polished, but it must never crash or break.** Node positions on the graph need not be shared between panels; they can be each panel's own state | Two panels is a Phase 1 requirement with its own tests (§3.3, §5). GRAPH's layout becomes panel-local (§3.3) |
| Networked machines (§3.7, §3.8) | **Deferred.** Build primitives that would work across a network, but assume one machine. No LAN, no second Mac, no live pictures to another machine yet | Phase 2 is loopback only. The phone, the second Mac and encoded pictures move to "Later" (§4) |
| The transport (§3.8) | **Not sold on HTTP or WebSocket.** Open to any option that is fast, low-latency and reliable, with a well-developed ecosystem that is easy to integrate. Then: **"ZeroMQ sounds good"**; browsers are not a priority, but explicitly not supporting them is a concern | §3.8 compares the transports and leans to ZeroMQ, which the spike (P0.5) confirms or overturns. Browsers reach the engine through a bridge process that speaks HTTP and WebSocket to the browser and ZeroMQ to the engine (§3.8, "Browsers"), proven by a small page in Phase 2 (P2.5) |

### 0.2 What the owner decided on the rest

| # | Decision | The owner's answer |
|---|---|---|
| E1 | DECISIONS "One Python process…" | **Replaced** by "the control window is a client of the engine's control API" (§7.1) |
| E2 | `graphview` | **The engine's edit layer**, and `ui_graph`'s decision logic moves into it |
| E3 | Where a command lands | **The scene-setter slot**, through a `ClientsDevice` polled last; the last writer wins (§3.2) |
| E4, E5 | Undo and questions | **In the engine**: a command carries its undo step; the panel's modals become engine questions (§3.4, §3.5) |
| — | The saved layout | **As recommended**: the patch file keeps a self-contained section of node positions as the starting layout; a load gives every panel the file's, a save writes the saving panel's (§3.3) |
| — | Undo with several clients | **As recommended**: shared stacks, each step labelled with its client (§3.4) |
| — | Who answers a question | **As recommended**: the asker by default, any `panel`-role client may answer, and a client may ask to be refused rather than asked (§3.5) |
| — | Navigation and page | **UI state, each panel's own**: every panel (the Python window, the plugin, a browser) keeps its own navigation and its own key bindings for it; none of it is engine state or shared between panels (§3.6) |
| E6, E7 | Transport and threads | **ZeroMQ, checked against gRPC by the spike** (P0.5); a browser bridge beside it (§3.8) |
| — | A windowless engine | **Yes, a goal**: a lightweight daemon that is Hyperspace on the system, and an easy CLI against it: stand the engine up, record headlessly or feed Syphon, then go away (§3.9) |
| E8 | Phase 1's wall | **A ratchet** first (§4) |
| — | Names | **`surface`** for the client API, **`hyperspace.control/1`** for the protocol |
| — | Plan 91's other sessions | **They change nothing.** This boundary subsumes all the network-addressable boundary work planned before it (plan 91's brief, plan 90's "control surface") |
| — | The plugin's window | **B with D**: a native control surface built from JUCE components, drawn generically from the snapshot's descriptions, plus a button that brings the full Python panel forward as its own window. Not the panel's pixels, and not a second copy of the panel in C++ (§3.12) |

---

## 1. Who has a stake, and what each needs from the split

This is plan 91's table, narrowed to what the split changes. Each row says what the
stakeholder reads, what it writes, how fast it needs both, and what it must never see.

| Stakeholder | Reads | Writes | Rate / latency | Must never |
|---|---|---|---|---|
| **The panel** (all pages, GRAPH) | every visible param's base, offset and owner each frame; table rows; lanes; device status; GPU stats; thumbnails, previews and the ON AIR inset | bases, rows, graph edits, library ops, device ops, learn, undo | 60 Hz reads, one-frame writes, drags at 60 Hz | lag the picture; lose a drag's undo grouping |
| **Telephone** (plan 103) | a snapshot, the change events, descriptions | `set`/`ramp` batches, later graph edits | < 2 Hz events, one batch per utterance | touch files, devices, outputs or meta params (103 D10) |
| **VST/DAW plugin** (plan 90 §4) | R1: name, dirty flag, lane labels, status (< 1 Hz); R8: an edited-patch event | R2: rare commands; R3: a 60–120 Hz host feed, latest-wins, "must not go through HTTP"; R4: audio; R6: a patch blob in and out | R5: the host's monotonic clock | R7: be driven by any local process without a token |
| **DAW plugin spike** (plan 95) | the panel's pixels, offscreen, at a requested size | imgui input; slot gestures (begin/perform/end) | 60 Hz pixels, input at once | embed Python in the DAW |
| **A second panel on the same Mac** (the owner's: must work) | what the first panel reads | what the first panel writes | as the panel | crash, or break the first panel |
| **Phone** [I] (deferred: the owner's) | a page of controls and a small picture | bases, a few verbs | 10–30 Hz, LAN | reach files or devices |
| **Second Mac** [I] (deferred: the owner's) | the whole panel, pictures included | everything the panel writes | 60 Hz over the LAN | hold up the render Mac's frame |
| **Dylan's desk, OSC, MIDI** | (unchanged) | bases at step 2, feeds at step 8 | as today | change because of this plan |
| **Tests, `headless.py`, `tools/app_driver.py`** | the API without GL | commands | synchronous | need a window to drive a command |
| **Hot reload** (`hotreload.HotReloader`) | | | | lose a socket or a client's session on reload |
| **The show** | | | 60 fps on output 1 (DECISIONS line 339: recording at a constant 60 fps) | stall on a client; let a client crash the engine |

**The conflicts that shape the design.**

- *The panel against everyone else on read rate.* The panel reads hundreds of live
  values every frame (§2). Telephone and the plugin want events at under 2 Hz. One
  channel cannot serve both, so the read model has two parts: events for structure,
  and a subscribed fast feed for values.
- *The plugin's R3 against plan 103 D9's "never stream values".* Both hold: R3 is an
  **ingest** stream into a feed lane (a performer's input), and D9 is about
  **egress**. They are different channels.
- *Plan 95's "the panel we have today" against a rebuilt client.* The spike's pixel
  path (the panel drawn offscreen into shared memory, with input injected) is a
  remote *display* of the in-process panel. It needs no client API at all. It is a
  quick route to the plugin window but not to separability. I keep it as Phase 2's
  fallback (§4, P2.6), not as the architecture.
- *The second Mac against frame cost.* A panel across the LAN needs encoded pictures.
  Encoding on the render Mac costs GPU and CPU (NDI out already reads back through
  two PBOs, `media.publish.NdiOut`). The owner has deferred networked machines, so
  this conflict waits. The primitives below are chosen so that it can be met later
  without a new protocol.

---

## 2. The inventory: how the panel reaches into the engine

### 2.1 How it was made

`tools/panel_reach.py` is an AST pass over the 42 panel modules. These are the
`ui*.py` modules, `graphview.py` and `hands/panel.py`: 42,366 lines [M]. Every other
module of the package counts as the engine, except the panel's own libraries
(`dkit`, `imgui_gl`, `fonts`). ARCHITECTURE §1's Panel row also lists `control.py`.
The tool counts it as engine, because `app.main` builds `control.Control` and hands
it to the panel's constructor, and the registry declares its params
(`ui.build_registry`).

A **site** is one maximal expression evaluated against the engine. Its root is one of
these:

- an import (`routing.TAB_KEYS`);
- a handle the app sets on the panel (`panel.router`, `self.reg`; the list is
  `HANDLES`, read off the assignments in `app.main`'s `panel_setup`);
- a function parameter named or annotated for an engine object;
- a local bound from any of these.

A call into a panel function that itself writes the engine counts as a write at the
call (a "widget" site: `panel._slider(pid)`), one level deep.

A site is a **write** if it is assigned, deleted or passed to `setattr`, or if its
call ends in a verb (`set`, `push`, `wire`, `land`, …). A query suffix (`wire_error`,
`kind_of`) makes it a read. Its **class** comes from what its root stands for,
refined by the words on the chain. Both rules are heuristics over names.

`getattr(x, "name")` reads as `x.name`; a bare name is resolved to the function
nested nearest the caller; a subscript or a membership test on a local that holds an
engine object counts.

To check them, I read a random sample of 40 write sites: about 30 were real writes
into the engine [M]. The rest were mostly `graphview` building its own description
objects, which a name rule cannot tell from the engine's. To check recall, every
line in the panel that calls `.set(` or `.set_base(`: 40 of 43 are found [M]. The
three it misses are locals bound through a helper the pass does not follow. Treat
the counts as ±25 %; their **proportions** are what the plan rests on. Run the tool
again and its numbers replace these:

```text
.venv/bin/python tools/panel_reach.py docs/plans/assets/104-engine-boundary
```

Output: [`summary.json`](assets/104-engine-boundary/summary.json) (counts by class,
by module, by engine module, the widest functions, the panel's flow state, and the
engine's reaches back into the panel). The second file,
[`writes.tsv`](assets/104-engine-boundary/writes.tsv), lists every write site with
module, line, function, class and chain.

### 2.2 The numbers [M]

**5,312 sites: 4,544 reads and 768 writes.** The panel imports **62 engine modules**.
The roots: 1,393 imports, 578 handles, 2,916 locals and 425 widget calls.

| Class | Reads | Writes | What it is |
|---|---:|---:|---|
| param | 650 | 256 | `Param` objects read for base, offset, owner, names and readout, and set through widgets |
| table/route | 788 | 96 | `Bindings` rows, macros, modifiers, LFO/envelope/sequencer voices |
| graph | 907 | 120 | the graph section, `graphview` model, `view` shapes, projection surfaces (`ui_surface`) |
| library/file | 291 | 86 | `Library`, loadable patches, patches, the playlist, GRAPH's saved layout |
| device | 582 | 83 | `DeviceRegistry`, pad, desks, Kinect, hands, displays and their surfaces |
| learn | 129 | 52 | `Learn` arm, unbind, pair asks |
| picture/texture | 103 | 1 | thumbnails, previews, the ON AIR inset, media cells, the canvas tap |
| stats/meters/lanes | 114 | 4 | GPU stats, analyzers' chains, watchdog lines |
| clock/tempo | 36 | 3 | `tempo.Clock` |
| deck/crossfade | 110 | 8 | `MetaController`, pointers, players, `overlay.Output` |
| undo | 19 | 59 | `undo.push` by hand, and the functions that wrap it |
| static | 807 | 0 | constants, types, pure word functions (`graph` 222, `library` 78, `params` 52, `gamepad` 52) |
| modal/question, selection/ui-state | 8 | 0 | these live on the panel, not the engine (§2.3) |

The undo row deserves a note. The 59 writes are hand-written `undo.push` calls plus
the panel functions that wrap them (`ui_graph.render_edit`, `ui_graph.group_edit`,
`ui_routing.add_modifier`). In today's panel, **undo is a chore of the caller, not
part of the command**. The structural audit found the same thing (its §5: 17 sites in
`ui_*.py` plus 5 in `ui_graph.py`). Most `graphview.Edit` verbs already push their
own step in `graphview._land`.

**By module** (sites, reads/writes; the full table is in `summary.json`):

| Module | Lines | Engine modules imported | Reads | Writes | Mostly |
|---|---:|---:|---:|---:|---|
| `graphview` | 7,602 | 16 | 1,207 | 81 | graph, static, table, param |
| `ui` | 3,716 | 18 | 537 | 75 | param (widgets), stats, learn |
| `ui_routing` | 2,372 | 11 | 429 | 89 | table/route |
| `ui_surface` | 884 | 3 | 367 | 134 | projection surfaces, dragged, committed to the displays |
| `ui_graph` | 8,366 | 15 | 317 | 131 | library (layouts), param, device, graph, undo, pictures |
| `ui_desk` | 1,296 | 5 | 263 | 15 | table, device |
| `ui_pad` | 1,023 | 5 | 225 | 14 | device, param, table |
| `ui_loadable` | 1,096 | 4 | 138 | 31 | library |
| `ui_fields` | 1,800 | 4 | 75 | 17 | param (widgets) |
| 14 modules | — | 0–2 | 0–13 | 0–4 | already near-clean: `ui_kit`, `ui_knobs`, `ui_menu`, `ui_pad_nvg`, `ui_dial`, `ui_diagram`, `ui_switcher`, `ui_knob_lab`, `ui_palette`, `ui_strip`, `ui_effect_picker`, `ui_lfo`, `ui_pane`, `ui_pad_lab` |

`ui_graph` (8,366 lines) has fewer sites than `graphview` because it reaches the
engine *through* `graphview`. The GRAPH page is therefore closer to a client of a
command layer than its size suggests.

### 2.3 The panel's own flow state [M] [R]

The tool counts assignments to the panel's flow attributes (`summary.json`,
`panel_flow_state`, which also reads the string keys of the state dicts the panel
keeps): `page`, `_picking`, `_file_dialog`, `_fine_drag` and the other drags,
`dialog_error`, `graph_selected`/`graph_selected_at`, `removal_question`,
`spawn_question`, the routing state's `prompt` and `pair`, `_hands_sel`.
Read against the code:

- **Questions the panel holds.**
  - `ui.Panel.spawn_question` (the patch-conflict sheet) and
    `ui.Panel.removal_question` (the device-removal sheet) are set in `ui_graph` and
    settled by `ui_graph.settle_sheet` and `settle_removal`.
  - The Replace/Keep prompt is `ui_routing._state(panel)["prompt"]`, set by
    `ui_routing.ask`. The pair question is `["pair"]`, set by `ask_pair`.
  - All four are drawn by `ui_routing.modal`.
  - The fifth question is already the engine's: `learn.Learn.pending`, answered by
    `resolve_pending`.
- **The selection.** `ui.Panel.graph_selected` is published every frame by
  `ui_graph.publish` and set from outside by `Panel.select_graph_node`. A
  controller's node mode reads it as "the panel's selection"
  (`nodemode.enter_refusal`). **The engine depends on a panel fact.**
- **Page state.** `ui.Panel.page` is also a param, `ui.page`, which a binding's `set`
  may write (`ui.PAGE_KEYS` is append-only, REVIEW.md). The GRAPH editor's state is
  in `panel._graph` (`ui_graph.STATE`), and the routing page's in
  `panel._routing_state`.
- **The file dialog** (`Panel.open_file_dialog`, portable_file_dialogs) opens on the
  machine the panel runs on. The library is on the machine the engine runs on.

### 2.4 The engine reaching back into the panel [M]

`summary.json`, `engine_reaches_back`:

- **`app`** imports `ui`, `ui_kit` and `ui_media`, and touches 41 panel attributes.
  It sets the handles, and it reads `restart_requested`, `canvas_px`,
  `in_meta_section` and `draw`. `app.Keys` reads key state "across both windows",
  gated on imgui's `want_capture_keyboard`.
- **`loadable` imports `graphview`**: `SCENE_NODES`, `SCENE_CHAIN`, `new_layout`,
  `param_ids`, `bank_ids`. A module of the engine depends on the "panel's" model.

Put together with `tests/panel/test_import_walls.py::test_graphview_imports_no_imgui`,
**`graphview` is already the engine's edit layer in all but name** [I]. This is
decision E2.

### 2.5 The hardest cases

Ranked by what each costs to put across a process line [I, from the code read for
each].

1. **Pictures the panel draws from the render context.**
   - The GRAPH backdrop (`panel.preview`, an `outputs.Preview` on the render context).
   - The ON AIR inset (`panel.monitor`).
   - The node thumbnails (`Renderer.thumbs`, `outputs.PreviewTextures`, through
     `ui_graph.picture_sources`).
   - The effect picker's previews (`Renderer.previews`).
   - The wire thumbnail and the media cells (`ui_media._image`).

   All of these work because every window shares the root window's context
   (`app._windows` passes `root` as the share). Out of process, every one needs a
   picture transport (§3.7).
2. **`panel:graph`, a picture flowing the other way.** The engine renders a picture
   the *panel* draws: `outputs.CanvasTap` is replayed by `replay.grab` after
   `impl.render`, and `media.panel.PanelSource` reads it through `outputs.Lease`. Out
   of process, the panel publishes its canvas and the engine reads it as a live
   source. `media/syphon.py` (`SyphonSource`) already reads Syphon on the render
   side [R], so on one Mac this is "publish the canvas over Syphon" [I].
3. **Per-frame reads of live `Param` objects in every widget.** `ui.Panel._slider`,
   `_combo`, `_check` and `_mod_dot` read `p.base`, `p.names` and `p.modulated` each
   frame, and `_learn_frame` reads the armed state per control. The read model must
   give the panel these for every *visible* control at frame rate, without a snapshot
   per frame.
4. **Drags.** `ui_surface` alone has 134 write sites: corner pins, mesh warp and slices
   dragged at 60 Hz (`ui_surface._canvas`, `_warp_canvas`, `_slice_rows`). DEBT
   `surface-undo` records that these edits are no undo step. The fine drag
   (`Panel._fine_drag`) and the knob widgets are the same pattern. A drag must be a
   gesture (begin, perform many times, end) carrying one undo step, as the plugin's
   slots also need (plan 95 S3).
5. **Undo by hand** (§2.2) and **`ui.Panel.in_meta_section`**, which `undo.where`
   reads to decide which stack ⌘Z steps. Undo targets a stack the *panel* chooses
   from what it is showing.
6. **Keys.** `app.Keys` merges both windows' key state for `router.keys` (frame step
   1), gated on imgui's typing flag. In another process, the panel's keys must arrive
   as events, ordered before step 1.
7. **The modals and the selection** (§2.3).
8. **The GRAPH editor's layout writes.** Node positions are written into the graph
   section's layout (`graphview.new_layout`, layout units). They are saved format,
   and every drag of a node is a write.

---

## 3. The target architecture

Each subsection gives the options, what the stakeholders need, the conflicts, the cost
(S = days, M = a week or two, L = more, for one agent with review [I]), **my
recommendation**, and who decides.

### 3.1 The client API

**What it is.** A Python package inside the engine. Call it `surface` [I: the name is
the owner's]. It is the only thing a client calls. In process it is plain calls; over
a transport it is the same calls encoded.

**Commands.** A command is a verb with arguments, a client id and an optional guard.
The verbs come from code that exists today:

- **Values:** `set(pid, norm|value|choice)`, `nudge`, `ramp(pid, to, over)` (103 D7's
  engine-side glide), `press(trigger)`. These land through `Param.set*`, the one
  scene-setter path (ARCHITECTURE §3.2).
- **Graph:** every `graphview.Edit` verb, as it stands. These are `wire`, `unwire`,
  `insert_node`, `drop_node`, `set_node`, `spawn`, `splice`, `land_group`, `group`
  and `move_group`, plus the value verbs `connect`, `disconnect`, `add_modifier` and
  `add_voice`. Each already returns None, a `Refusal`, an `Ask` or a
  `learn.PairAsk`, offers `dry=True`, and lands one undo step through
  `graphview._land`.
- **Table:** the table's own doors (`Bindings.add`, `bind`, `enable`,
  `replace_owner`, ARCHITECTURE §3.5), never a direct write into `table.macros`. The
  structural audit §5 names `ui_routing`'s `table.macros.setdefault` and
  `macros_serial += 1` as the counter-example.
- **Library:** load, save, save as, rename, trash, spawn a patch, a playlist step;
  later a patch blob in and out (VST R6).
- **Devices:** open, close, remove (through the removal question), calibrate.
- **Learn:** arm, disarm, unbind, answer.
- **Decks:** point a holder's pointer, crossfade, take (behind 103 D10's switch).
- **Undo:** `undo(stack)`, `redo(stack)`.
- **Questions:** `answer(question_id, choice)`.

A **batch** is a list of commands landed whole or refused whole, as one undo step
(103 D3).

**Read model.**

- **Snapshot.** This is 103 D2's: the `tools/param_surface.py` schema plus live base,
  norm, readout and owner (`Bindings.owner`, `Router.describe`), the graph section,
  routes, decks, devices' status lines, and the open questions. Every snapshot is
  stamped with an **epoch**, which the graph section's landing bumps, and a **serial**
  (`writes.serial`). It is built on request only.
- **Events.** What changed, not values: a param's base was written (id, by whom), the
  graph landed (new epoch), rows changed, a question opened or was answered, a device
  changed status, a patch loaded, the deck pointed elsewhere. A client that misses
  events asks for a snapshot.
- **Fast feeds.** A client subscribes to a set of ids. Each frame it is sent the
  base, effective value, owner mark and learn mark of only those ids that changed,
  latest-wins, droppable. The same mechanism carries lanes and stats (GPU ms, meters,
  the analyzer chains). The panel subscribes to what is visible this frame. Telephone
  subscribes to nothing.
- **Descriptions.** 103 D6's export: static, versioned, fetched once per build.

**Static vocabulary.** The 807 static reads (§2.2) are constants, enums and pure word
functions: `params.Kind`, `graph.NODE_KINDS`, `framewords`, `groupwords`, the refusal
templates. These are not engine *state*. I recommend the wall allow the panel to
import named pure leaves (modules that import nothing from the package, as
`tests/walls.py` already measures), so they need no API at all.

**Options.**

- A: one RPC per widget per frame.
- B: commands plus snapshot, events and fast feeds (above).
- C: a replicated object graph (the client holds proxies of `Param`, `Bindings` and
  so on).

**Needs.** The panel needs per-frame values. Telephone needs batches and events. The
plugin needs R1/R2/R8 on events and R3 on ingest.

**Conflict.** C is the least panel rewrite, but it makes every engine class a wire
format and breaks the "one write path" rule silently.

**Cost.** B is L in total, but it is spread over phases.

**My recommendation: B.**

The package is `surface` and the protocol `hyperspace.control/1` (the owner's).
Whether descriptions ship inside the snapshot or are fetched apart is settled when
P1.4 measures the snapshot's size.

### 3.2 Where commands land in the frame

**Today** [R]:

- The panel writes in place at step 15 (`draw_panel`), after `reg.apply` (step 11).
  Its bases therefore land on the objects at the next frame's step 11.
- Devices write bases at step 2 (`devices.DeviceRegistry.poll`, "the scene-setter
  slot").
- `undo.tick` (step 4) sees a write through `writes.serial`.

**Options.**

- A: a new `ClientsDevice` in `DeviceRegistry`, polled at step 2 like the OSC device,
  which drains each client's queue capped per frame.
- B: a slot of its own before step 1, so a client's command and a key edge in the
  same frame are ordered.
- C: keep the in-process panel at step 15 and land only remote clients at step 2.

**Needs.**

- 103 D3 and plan 90 R2 both name the scene-setter slot.
- The panel needs its write visible in the next frame's picture. A or B gives the
  same one-frame latency as today: queued at step 15, landed at step 2, applied at
  step 11.
- Show safety needs one place where the allowlist is enforced.

**Conflicts.**

- A changes *when* the panel's write lands in the frame, from step 15 to step 2.
  The owner's rule is that the last writer wins and the tie is not worth a rule
  (§0.1). The `ClientsDevice` is polled after every other device, so a client's
  write in a frame still lands after a desk's, as the panel's does today.
- C keeps two write paths, which defeats the point.

**Cost.** A is S–M. The landing itself is a short drain loop, but the ordering test
and the panel's queueing are real work.

**My recommendation: A**, the `ClientsDevice` polled last. Between clients, commands
land in the order they arrived, so the last writer wins there too. Ramps (103 D7)
are stepped at the same slot. A drag gesture's *perform* updates the queued value
latest-wins, so a 120 Hz mouse costs one write per frame.

### 3.3 Identity and concurrency across clients

**What exists** [R]:

- `deck.MetaController` keeps a pointer per holder (`pointer(holder)`): KEYS and
  MOUSE start on air, each player's controller on its duty's deck, and the panel has
  `panel_pointer`, moved by `point_panel`.
- `pointer.Through` makes `ui.Panel.reg`, `router` and the other handles read
  through the panel's pointer.
- One performer per param is enforced by `Bindings.owner` and `Owned`
  (ARCHITECTURE §3.5). Scene-setters never compete with performers.

**Proposal.**

- **A client is a holder.** Each connection gets a client id and a pointer of its own
  (`MetaController.pointer(client)`). The panel's pointer becomes the in-process
  panel client's. A command names no deck: it lands on its client's pointer's deck,
  and the reply names the deck (103 D12).
- **Scene-setters only.** A client writes bases. A client that needs to *perform*
  (the plugin's R3 host lanes, a phone's XY pad held under a finger) feeds a lane
  (`Router.feed`) at step 8, and a row in the table makes it a performer. That keeps
  one performer per param with no new rule.
- **Conflicts between clients:**
  - *Last write wins* on bases, as between the panel and a desk today.
  - *Compare-and-set* is available per command: "set X to 0.4 if its base is still
    0.6". It is refused in words with the current value.
  - An *epoch guard* on every id-bearing command: an id from an old epoch is refused.
- **The selection becomes the engine's, per holder.** The panel publishes its
  selection as a command (`select(node)`) into its holder's state. Node mode reads
  the selection of the holder whose controller enters it, so `nodemode` stops
  reading the panel. Telephone's `selected` pronoun (103 D5) reads the same thing.
- **Capabilities per client.** A token grants a role: `panel` (everything),
  `performer` (103 D10's allowlist), or `plugin` (R1–R8). The allowlist is enforced
  in the engine.

**Two panels at once (the owner's: yes, gracefully).** The owner's bar is that two
panels on one engine never crash and never break each other. They need not be
polished. Each panel has its own pointer, selection, page and editor state. They
share the engine's state and see each other's writes through events. What can go
wrong, and what holds it:

| Failure | What holds it |
|---|---|
| A panel acts on a node, row or question the other just removed | Every id-bearing command carries its epoch. A stale id is refused in words, never raised. The panel re-reads its snapshot and drops the stale selection, as `ui_graph.settle` already does when a load lands without the selected node |
| Two panels answer the same question | The first answer wins. The second gets "already answered" with the answer given |
| A panel's mirror drifts from the engine | Events carry the write serial. A panel that sees a gap asks for a snapshot |
| Undo steps from two panels interleave on one stack | Accepted (§3.4): each step is labelled with its client, and ⌘Z on either panel steps the shared stack |
| One panel's per-frame reads slow the frame for both | Each fast feed costs only the ids that panel subscribed to and only those that changed (§3.11) |
| One panel crashes | Phase 3: the engine drops its session and keeps rendering. In Phases 1–2, the second panel is a test client in the same process, so a crash there is a test failure |

**GRAPH's layout is panel-local (the owner's).** Today a node's position is part of
the loadable patch (`loadable.LAYOUT_KEY`, read by `loadable.read_positions`; a new
node's position comes from `graphview.new_layout`), so dragging a node is an engine
write. Under this plan:

- Dragging a node changes only that panel's layout. It is not a command, not an
  undo step, and not sent to other panels.
- A node added by any client comes with the engine's suggested position
  (`graphview.new_layout`). Each panel places it there unless it has its own.
- **The file keeps its layout.** A load gives every panel the file's layout. A save
  writes the layout of the panel that saved; a save from a client with no layout
  (Telephone, the plugin) keeps the file's [I]. This keeps the file format as it is
  (REVIEW.md, "a saved id or key is part of a file format").

**Cost.** M, plus S for the two-panel tests (§5).

**My recommendation:** a pointer and a selection per client, as above, with presence
events ("panel 2 is on deck B, has `kaleido.1` selected"), so each panel can show
the other's selection if it wants to [I].

### 3.4 Undo ownership

**What exists** [R]:

- Three stacks: `MetaController.stacks` is the two decks' plus the meta stack. The
  analyzer devices have their own (`undo.install_device`, `deck.DeviceStacks`).
- `Undo.tick` closes a step after `SETTLE_S` of quiet, and `writes.mark` lets an idle
  frame cost one comparison (DECISIONS lines 760 and 766).
- `undo.push` targets the stack `undo.where` chose from `Panel.in_meta_section`.

**Options.**

- A: per-client undo stacks.
- B: the shared stacks, with the step labelled by its client.
- C: B plus "undo only my last step" as a later verb.

**Needs.** The panel needs ⌘Z to do what it does today. Telephone needs "undo that"
to undo its batch (103 D3). The plugin's R6 load is one step.

**Conflicts.** A breaks the "one truth" rule: two stacks restoring the same base
diverge. B means a Telephone batch and a panel drag interleave on one stack.

**Cost.** B is M, mostly moving `undo.push` out of the panel into commands. C is S
on top.

**My recommendation: B now, C if Telephone needs it.**

- Every command pushes its own step. The 59 undo write sites in the panel go to
  zero, enforced by the Phase 1 ratchet.
- `undo(stack)` names its stack. The panel computes the stack from what it shows,
  as `in_meta_section` does today, and sends it.
- A held gesture uses `Undo.keep_open` and `let_close`, as the turn row does.

### 3.5 Questions in the engine, not panel modals

**Proposal.** A `Question` is engine state:

- a stable id, the client and holder that caused it;
- its words, its choices (with a default and which choice is destructive);
- the pending command it guards, and an optional timeout.

The questions:

- Replace/Keep becomes the Question of the refused bind (`Owned`).
- The pair ask is `learn.PairAsk`.
- The conflict sheet is the spawn's question, from `ui_graph`'s `spawn_question`
  logic moved into `graphview`.
- The removal sheet is the device removal's question.
- An armed Learn is a standing Question with "cancel".

Any client with the capability may answer. The events announce a question and its
answer. The panel draws whatever questions are open, where `ui_routing.modal` draws
them today.

**Needs.** Telephone must be able to read a refusal and decline (103 D8). The plugin
must never block on a question it cannot draw [I].

**Conflict.** A question opened by Telephone shows up on the room's panel. Should
the panel answer it?

**My recommendation:** a question belongs to its asker by default, any `panel`-role
client may answer, and a client may ask for "refuse rather than ask". Telephone
asks for that.

**Cost.** M: `learn.Learn.pending` is the template.

### 3.6 Selection and page state

**The owner's decision:** navigation is UI state. Each panel keeps its own page,
view, focus and history, and its own key bindings to move between them: the Python
control window, the plugin's window and a browser page each bind their own keys.
None of it is engine state, and none of it is shared between panels. Only the
selection is published (§3.3), because node mode and Telephone read it.

What that changes [R]:

- Today the panel declares its navigation as registry params (`ui.Panel._register_panel_params`:
  `ui.panel`, `ui.cheatsheet`, `ui.desk`, `ui.pad_diagram`, `ui.pad_view`, `ui.page`,
  `ui.tab.0`–`ui.tab.9`, `ui.tab.prev`, `ui.tab.next`), so the engine's key rows can
  reach them. The default bindings do: `bindings.default.json` routes keys to
  `ui.panel`, `ui.cheatsheet` and every `ui.tab.*`.
- Under this decision those params leave the engine's registry and become the panel's
  own key bindings. The engine's `router.keys` no longer sees them.
- **A row on `ui.*` in a saved `bindings.json` is a file format** (REVIEW.md: "a key
  in … `bindings.json` is part of a file format"). The move needs the three things
  REVIEW.md asks for: a mapping that reads an old file's `ui.*` rows into the panel's
  bindings, a backup before the first rewrite, and a test that opens an old file end
  to end. `ui.PAGE_KEYS` stays append-only for the same reason.
- A desk button that turns a page is then a panel binding. With two panels, each
  panel decides whether it listens. That is P1.13.

### 3.7 Pictures across the boundary

**In process (Phases 1–2).** No change. The panel keeps drawing the render context's
textures through the shared context, but obtains them through the API
(`picture(kind, id) -> texture handle`) rather than `panel.renderer.thumbs`.

**Same Mac, separate process.**

- *Option S1: Syphon.* `media.publish.SyphonOut` already publishes a GL texture with
  no readback [R], and `media/syphon.py` already reads one [R]. Syphon's server and
  client share an IOSurface [W]. Cost per picture is one server per surface, or a
  texture atlas so thumbnails share one server.
- *Option S2: raw IOSurface* through PyObjC, with the surfaces' ids sent as events.
  This is cheaper per thumbnail, with no Syphon directory, but it is new code that
  touches ObjC [I].
- *Option S3: shared memory* with readback (plan 95's choice for the plugin). It is
  simple and portable, but every frame read back costs bandwidth on the render
  thread.

**Across machines (deferred: the owner's).** For later: NDI is already in the build
(`media/ndi.py` in, `media.publish.NdiOut` out, read back through two PBOs on a
thread). The other choice is H.264 or MJPEG over the transport. Thumbnails across
machines should be small JPEGs at a low rate, not video [I]. Nothing in this plan
builds them. The one thing it keeps for them is that a picture is requested by name
(`picture(kind, id)`), so a later transport can answer with an encoded stream
instead of a surface.

**Which pictures, at what rate** [I]:

| Picture | Size | Rate | Same Mac | Across machines (later) |
|---|---|---|---|---|
| ON AIR inset, GRAPH backdrop | output-sized | 60 Hz | S1 or S2 | NDI (opt-in) |
| node thumbnails | ~100 px, many | ≤ 15 Hz | atlas on S1/S2 | JPEG atlas |
| effect picker previews | ~100 px | on open | atlas | JPEG |
| media cells | small | ≤ 15 Hz | atlas | JPEG |
| `panel:graph` (panel → engine) | canvas | 60 Hz | Syphon into `SyphonSource` | NDI into the engine |

**My recommendation:** a **picture-transport spike** in Phase 0. It should measure
S1 with an atlas against S2 on the owner's Mac for:

- the ON AIR inset at 60 Hz;
- 40 thumbnails at 15 Hz;
- `panel:graph` in reverse.

It should report the GPU and frame-time cost on the render side. Until the spike
reports, Phase 3 is not sized. Two panels on one Mac read the same surfaces, so a
second panel costs no extra render-side picture work under S1 or S2 [I]; the spike
checks this.

### 3.8 Transport, encoding, discovery and auth

**The owner's terms.** One machine for now. The transport is open: it must be fast,
low-latency and reliable, with a well-developed ecosystem that is easy to integrate.
Primitives built now should work across a network later without a new protocol.

**What the transport must carry** (from §3.1 and §1):

| Channel | Direction | Shape | Needs |
|---|---|---|---|
| Commands and replies | client → engine → client | request/reply, ordered per client | reliable, in order, a reply per batch |
| Snapshots | engine → client | large reply, on request | reliable; can be 100s of kB |
| Events | engine → client | a stream, ordered | reliable, in order; a gap is detectable |
| Fast feeds | engine → client | a stream per subscription | latest-wins, may drop |
| Fast ingest (R3) | client → engine | a stream | latest-wins, may drop; "must not go through HTTP" (plan 90 R3); host timestamps (R5) |
| Pictures | engine ↔ client | surfaces, not bytes (§3.7) | out of band on one Mac |

**The protocol names no transport.** Its messages are `hello`, `batch`, `reply`,
`snapshot`, `event`, `subscribe`, `feed` and `ingest`. They are defined once, with
a schema and a version (§3.10), and encoded by one codec. JSON first; msgpack if the
spike asks. A transport is an adapter that moves those messages, and the
`surface` package never imports one. The in-process panel uses a loopback adapter
with no sockets. That is what keeps a later network adapter from needing a new
protocol.

**The options** [W, from each project's documentation as I recall it; the spike
checks the claims that matter]:

| Option | Fits the channels | Ecosystem: Python (engine, Telephone [I]), C++ (the JUCE plugin), TypeScript, Swift | On the frame thread | One machine → network later | Costs |
|---|---|---|---|---|---|
| **ZeroMQ** (`pyzmq`, `cppzmq`, `zeromq.js`; libzmq underneath) | all of them, with patterns built in: ROUTER/DEALER for commands and replies, PUB/SUB for events and feeds, a conflating socket for latest-wins (`ZMQ_CONFLATE`, one-part messages only), PULL for ingest | mature in all four; a brokerless C library with bindings everywhere | sockets polled without blocking (`zmq.NOBLOCK`, `zmq.Poller`), so no thread of the engine's own; libzmq does its I/O on its own threads in C, off the GIL | the same code on `ipc://` (Unix socket) now, `tcp://` later | no browser client; no auth on `ipc://` beyond file permissions (fine for R7 on one machine); CURVE encryption exists for later; framing is ours, no schema of its own |
| **WebSocket** (`websockets` on asyncio, or `wsproto` with no I/O of its own) | commands, events, feeds on one connection; latest-wins is ours; ingest needs a second socket or datagrams | universal, and the only option a browser speaks; JUCE needs a third-party client [I] | `wsproto` can run non-blocking on the frame thread; `websockets` wants an asyncio loop on a thread | the same code on loopback and the network; TLS later | TCP head-of-line blocking for feeds (plan 90 §3.1 rejects it for R3); per-message framing cost; no schema |
| **gRPC** (`grpcio`, protobuf) | commands as unary calls, events and feeds as server streams, ingest as a client stream | first-class codegen for Python, C++, TypeScript (grpc-web, through a proxy), Swift; typed schema across languages | `grpcio` runs its own threads; the frame thread drains a queue | the same code on a Unix socket and TCP | a heavy dependency; generated modules and hot reload need care [I]; HTTP/2 head-of-line blocking for feeds; the browser needs a proxy |
| **OSC over UDP** (`osc.py`, `pythonosc`, already in the build) | ingest and feeds | wide in music software | already polled at step 2 (`osc.Server.read`, `MAX_DATAGRAMS`) | yes | not reliable, unordered, no replies: wrong for commands and events |
| **A Unix socket with our own framing** (plan 95's newline-delimited JSON) | all of them, built by hand | nothing to depend on | non-blocking reads at step 2, as OSC | a TCP socket later, same framing | we own the reconnects, the back-pressure and the latest-wins logic |

**My lean: ZeroMQ, confirmed or overturned by the spike.**

- It is the only option whose patterns cover every channel above, latest-wins feeds
  and drop-old ingest included. With the others we would write those ourselves.
- `ipc://` now and `tcp://` later is the owner's "primitives that would work across
  a network", with no change but the address.
- The engine needs no thread of its own to serve it. That keeps plan 103 D9's
  "no thread", and DECISIONS line 329's "nothing blocks the frame thread" at once.
- Its cost is reach: a browser cannot open a ZeroMQ socket. The answer is a bridge,
  below, not a second protocol.

WebSocket alone would be the choice if browser reach mattered more than the
patterns. gRPC would be the choice if one typed schema across Python, C++ and Swift
mattered most.

**Browsers: a bridge, not a second protocol.** A browser speaks HTTP and WebSocket
only. The owner does not need browsers yet, but does not want them ruled out. They
are not ruled out, because the protocol names no transport (above): every message
is the same JSON whatever carries it, so a bridge only moves messages from one
transport to the other. It translates nothing.

```text
 browser ──HTTP: hello, snapshot, batch──▶ ┌────────┐ ──DEALER: batch──────────▶ ┌────────┐
         ◀─WebSocket: events, feeds──────── │ bridge │ ◀─SUB: events, feeds─────── │ engine │
                                            └────────┘                           └────────┘
```

- **It is a separate process, a client of the engine like any other.** The engine
  stays as it is, with ZeroMQ only and no thread of its own. The bridge holds a
  token and a role (§3.3). Each browser behind it is its own client, so the
  allowlist, the deck pointer, the epoch guard and the two-panel rules all apply to
  a browser unchanged. A crashed bridge costs the engine nothing.
- **Its size** is small [I]: an HTTP and WebSocket server (Python's `websockets`
  or `aiohttp`, or a Node server with `zeromq.js`) and one DEALER and one SUB socket
  per browser. Commands go through as they are, replies come back to the browser
  that asked, and events and feeds are forwarded. Feeds stay latest-wins: the
  bridge keeps only the newest value per id for a browser that reads slowly, so a
  slow browser never backs up the engine.
- **The codec stays browser-friendly.** It is JSON, or msgpack, which browsers read
  with a small library. It never becomes a format only Python and C++ can read.
- **It is kept honest by a test, not a promise.** Phase 2 builds the bridge and one
  small page (P2.5): read the snapshot, follow the events, send a `set`. A test
  drives the bridge from a WebSocket client in CI. Without that, "browsers could
  work" would rot unnoticed.
- **It is also the network door later.** When the owner takes networked control up,
  the bridge (or ZeroMQ's `tcp://` with CURVE) is where a phone or another machine
  comes in. The engine's own sockets can stay on `ipc://`.

ZeroMQ has drafts for carrying it over WebSocket itself (ZWS) and JavaScript ports of
it [W]. I would not rely on them: a bridge we own is smaller than a dependency that
is not widely used.

**The transport spike (P0.5): ZeroMQ against gRPC** (the owner's). Build the same
three messages (a `batch` with its `reply`, an `event` stream, a 60 Hz `feed` of 200
ids) on ZeroMQ and on gRPC, against a stub engine that runs a 60 Hz frame. WebSocket
is not raced: browsers come in through the bridge either way. Measure, on the owner's Mac:

- the round trip of a batch on loopback, p50 and p99;
- the frame thread's cost per frame with 0, 1, 2 and 4 clients attached;
- what a client dropped or stalled does to the frame;
- the effort to write a client in Python (Telephone) and in C++ (a JUCE stub for the
  plugin).

The owner picks from the numbers.

**Threads.** The GIL is on in this build (plan 91 [M]). With ZeroMQ the engine polls
its sockets at step 2 and needs no thread of its own. With WebSocket (`websockets`)
or gRPC, one I/O thread owns the sockets and moves bytes into queues, and the frame
thread parses and lands. With either, snapshots are built on the frame thread,
because they read live state.

**Discovery and auth, one machine.** A per-user file holding the endpoint and a
token, readable only by the user (plan 90 R7). On `ipc://` or a Unix socket, the
socket file's permissions already do most of that work. The token still names the
client's role (§3.3).

**Later, networked machines (deferred: the owner's).** Discovery on the LAN
(Bonjour), pairing, and encryption (CURVE for ZeroMQ, TLS for the others) are not
built. They are listed only so the protocol leaves room for them: `hello` carries a
token and a role whatever the transport.

### 3.9 The process and window model

**What exists** [R]:

- A hidden root window holds the render context, and the frame goes to an
  `Offscreen` (DECISIONS line 862, "the picture depends on no display"). Every
  window is a `Presenter`.
- The control window is a second window in the same share group (`app._windows`),
  drawn by `draw_panel`. `main` keeps `imgui.new_frame()`, `impl.render`, the swaps
  and `glfw.poll_events()` around `frame`.
- `app.FRONT_SIGNAL` (SIGURG) is the one control channel from outside today
  (`hyperspace-raycast/hyperspace.sh`).

**Target.**

- **The engine process** owns the root window, the output windows, audio, devices
  and the frame loop. It can run with no control window (`--no-panel`), and it keeps
  rendering when a client disconnects.
- **The panel process** is the same package, started as `hyperspace panel` [I]. It
  has its own GLFW window, its own GL context (no shared context with the engine),
  imgui, and the client API over the transport. Its frame loop is its own. It can
  redraw at the display's rate without costing the render frame.
- **Keys.** Keys the panel window sees go to the engine as key events, which land
  ahead of step 1 (`router.keys`). `app.Keys` reads the panel client's key state
  alongside the output window's. `want_capture_keyboard` stays a panel fact and
  travels with the event.
- **Supervision.** The engine starts the panel process, restarts it if it crashes,
  and reports it in the event feed. A panel that crashes leaves the picture
  untouched. ⌘R (`app.restart`) restarts the engine. A panel-only restart is new.
- **macOS.** GLFW's window and event calls must run on the main thread [W]. Each
  process has its own main thread, so two processes satisfy this. Threads within one
  process cannot.

**Conflicts.**

- The DECISIONS row "the panel is the window, not a window in it" (line 870, row
  808) is about layout inside the control window, and it survives.
- Plan 95's offscreen-panel-into-shared-memory route is the in-process alternative
  for the plugin. It does not need the panel out of process, but it keeps the
  panel's cost on the render frame.

**My recommendation:** two processes for Phase 3, the engine as the parent.

**A windowless engine is a goal (the owner's).** A lightweight daemon runs on the
system and *is* Hyperspace; everything else issues commands against it. An easy CLI
stands the engine up, records something headlessly or feeds a Syphon feed, and goes
away:

```text
hyperspace engine start [--no-window]     # the daemon, one per user
hyperspace load kinetic/kinetic-tunnel    # a loadable patch, by its library name
hyperspace record --preset hd --for 30s   # output 1 to a file (media/record.py)
hyperspace publish syphon on              # output 1 as a Syphon server
hyperspace set kaleido.1.zoom 40%         # any command the API takes
hyperspace engine stop
hyperspace panel                          # the control window, a client
```

[I: the verbs are an illustration; the CLI is a client of `surface` like any other.]

- **One daemon per user**: a lock file and the endpoint in the per-user directory
  (plan 90 §3.7's singleton, R7's token file). A second `engine start` finds the
  first and says so.
- **The CLI is a client**, not a second way into the engine: each verb is a
  `hello`, a batch, a reply, then it exits. A verb that waits (a recording of 30 s)
  follows the event feed until its event arrives.
- **What exists already** [R]: the picture depends on no display (DECISIONS line 862:
  a hidden root window holds the render context, the frame goes to an `Offscreen`),
  so the engine can render with no window shown. `media.record` records output 1, and
  `media.publish.SyphonOut` publishes it.
- **What does not** [I]: on macOS a GLFW window, even hidden, needs a session with a
  window server, so a daemon started over SSH with nobody logged in gets no GL
  context. A context with no window at all (CGL on macOS) is the proper fix, and it
  is later work. A logged-in user's daemon works with the hidden root window.
- **The panel becomes optional.** `hyperspace panel` attaches a control window, and
  closing it leaves the daemon running. That is Phase 3's supervision (P3.4), seen
  from the other side.

### 3.10 Hot reload and protocol versioning

**Hot reload** [R]: `HotReloader.poll` re-executes modules and re-classes live objects.
Module-level caches must survive a reload (REVIEW.md), and new fields on live objects
need a restart.

The rules:

- The server's sockets, queues and sessions live on objects listed in the reloader's
  targets, never in module globals a reload replaces.
- A test reloads `surface` with a client connected and checks the session and the
  socket survive. `tests/host/test_hot_reload.py` is where it goes.
- The panel process hot-reloads its own modules. A protocol change it cannot speak
  makes it reconnect after a reload.

**Versioning.**

- A `hello` exchanges the protocol name and version (`hyperspace.control/1`, after
  `tools/param_surface.py`'s `hyperspace.param-surface/1`), the build, and the
  client's role.
- Additive changes keep the version. A removal or a rename bumps it, and the engine
  answers an old client with a refusal in words.
- Param ids are already saved format (REVIEW.md "a saved id or key is part of a file
  format"), so their rules carry over to the API unchanged.
- Both Macs sharing a library run one build (REVIEW.md's precedent), so in practice
  one version is live at a time.

**Cost.** S on top of the server.

### 3.11 Frame cost

**Today** [R, plan 91]: the panel's CPU cost was about 5.75 ms a frame on
`field-wave-slow` at an older main, and 3.8 ms with a draft that has since been
superseded. I did not re-measure it here: there is no display or GPU in this
container.

**What the boundary costs the frame:**

| Item | Where | Budget |
|---|---|---|
| draining commands | step 2 | capped per frame, as `MAX_DATAGRAMS` caps OSC |
| events | after step 15, from the write serial and landed epochs | O(changes) |
| fast feeds | after step 11, only the subscribed ids that changed | O(subscribed changes) |
| snapshots | on request, built on the frame thread | measured, and refused if asked for more often than a cap |
| pictures | render side | opt-in per stream (§3.7) |
| encoding and sockets | the transport's own threads (libzmq's), or one I/O thread for WebSocket or gRPC (§3.8) | off the frame |

**What the split gives back:** with the panel in its own process (Phase 3), its
imgui build and draw, 4–6 ms by plan 91's figures, leave the render frame. Those
were the owner's words behind plan 91: "the UI out of the hot path".

**Held by:**

- a frame-time test, `tools/drive_gpu_cost.py`-style, on the owner's Mac per phase,
  with the scene `field-wave-slow` or plan 103 §6.2's;
- a unit test that the drain stops at its cap;
- a test that an idle client costs no snapshot.

### 3.12 What the DAW plugin's window shows

**The question** (the owner's). A VST3 or AU plugin is handed a native view inside
the host's window to draw in (an `NSView` on macOS) [W]. Plan 95 proposed drawing
today's panel offscreen and sending its pixels into that view, with the mouse and keys
sent back. The owner rejects that as the architecture, and asked what the
alternative is. Specifically: would the Python UI run inside FL Studio or Ableton?

**No.** Plan 95 already ruled that out [R]:

- GLFW cannot adopt a view the host owns.
- Every plugin instance would share one Python interpreter inside the host.
- A crash in Python would take the DAW down with it.

The plugin is always a small native program (JUCE, C++) in the host's process. The
question is what it draws.

**The options:**

| Option | What the plugin's window is | For | Against |
|---|---|---|---|
| **A. Pixels** (plan 95) | today's panel, drawn offscreen by the engine and shown as an image; input sent back and replayed into imgui | the whole panel at once, no new UI | the owner rejects it; latency on every click; resizing, focus, text entry and the host's own keys all go through a picture; the panel's cost stays on the render frame |
| **B. A native control surface** (JUCE components) | a compact, purpose-built UI drawn by the plugin itself: the patch name, the slots and their labels, a few performance knobs, the status, "Open the panel" | native look, feel and keys inside every DAW; uses only `surface` (snapshot, events, fast feeds, batches) over ZeroMQ (`cppzmq`); tiny; no picture transport | a second UI to write and keep in step; it is not the whole panel |
| **C. A web view** (JUCE's `WebBrowserComponent`) [W] | a web page served by the browser bridge (§3.8) inside the plugin's view | the same page serves the plugin, a browser and later a phone: one UI, three places; quick to iterate | a web UI to build; a browser engine inside every plugin instance; the bridge must be running |
| **D. A window beside the plugin** | the plugin's view holds a small strip (status, slots) and a button; the full control window is the panel process, brought forward and kept above the DAW | the whole real panel, no second copy; the panel process already exists after Phase 3 | a separate window, not inside the DAW's; window ordering across two apps needs care |
| *E. Embedding the panel's window* | the panel process's window placed inside the host's view | the real panel inside the DAW | macOS does not let one process put its view inside another's [W, as I recall; the spike would confirm]; ruled out |

**The owner's decision: B, in JUCE components, together with D.** The plugin's own view is a native control
surface over `surface`, holding what a person needs while the DAW has focus: the
patch, the slots, the knobs the session uses, and the status. The plugin binds its
own keys (§3.6). A button brings the full Python panel forward as its own window for
deep editing.

- This needs no picture transport.
- It puts nothing Python-shaped into the DAW.
- It reuses the panel process Phase 3 builds anyway.

**B is drawn from data, so the UI is never kept in two languages.** The owner's
concern is maintaining the same UI in Python and C++. B avoids it because the plugin
knows no particular param. The engine owns every name, range, taper, choice and
readout (plan 103 D4, D6), and the snapshot carries them. The plugin has a handful of
widget kinds and renders whatever the snapshot describes:

- a knob for a continuous param;
- a toggle;
- a choice;
- a trigger;
- a status line.

So a new param or node needs no plugin change. The Python panel stays the one place
for full editing.

**JUCE components, not Dear ImGui in C++** (the owner's). Dear ImGui could run in the
plugin, through a `juce::OpenGLContext` and an input backend written for JUCE's
events. JUCE's own components behave natively in every host for keyboard focus,
Retina scaling and accessibility, which is the lower risk.

C (a web view) stays possible later through the browser bridge, if a phone or browser
UI becomes real. It would render the same generic surface.

**Cost.** B is M once `surface` and the ZeroMQ transport exist (P2.4 plus a JUCE
UI). D is S after Phase 3.

**Decided:** B in JUCE components, with D.

---

## 4. The phases

Each phase ships on its own and leaves main green. Sizes are for one agent with review
[I].

### Phase 0: inventory, decisions, and two spikes

| Item | Size | Notes |
|---|---|---|
| P0.1 This plan and `tools/panel_reach.py` | done here | |
| P0.2 The owner answers §8, and the DECISIONS rows of §7.1 land | done | the rows are in DECISIONS.md under "The control API" |
| P0.3 **Picture-transport spike** on the owner's Mac (§3.7): Syphon with an atlas against raw IOSurface, inset at 60 Hz, 40 thumbnails at 15 Hz, `panel:graph` reversed; render-side cost | M | runs in parallel with all of Phase 1; gates Phase 3's sizing |
| P0.4 *(dropped: the owner rules last writer wins, so today's tie needs no test)* | — | |
| P0.5 **Transport spike** (§3.8): a batch and its reply, an event stream and a 60 Hz feed of 200 ids on ZeroMQ and gRPC, against a stub engine at 60 Hz; loopback round trip p50/p99, frame-thread cost with 0, 1, 2 and 4 clients, a stalled client's effect, and the effort of a Python and a C++ client | M | runs in parallel with P1.1–P1.4, which need no transport; gates P1.5 and P2.1 |

**Unblocks:** Phase 1.

**Done when:** both spikes' numbers are in `docs/plans/assets/104-engine-boundary/`
and the owner has confirmed ZeroMQ, or chosen gRPC, from them. The decisions are
already DECISIONS rows.

### Phase 1: the API in process, Telephone's slice on it, the panel behind a ratchet

| Item | Size | Notes |
|---|---|---|
| P1.1 `graphview` declared the engine's edit layer: ARCHITECTURE moves it out of the Panel row; its panel-only helpers (layout drawing aids) stay in `ui_graph` | S | E2 |
| P1.2 The `surface` package: command and batch types, refusals with codes (103 D8), dry run, compare-and-set, epoch, client ids and capabilities, the allowlist (103 D10) | M | |
| P1.3 `ClientsDevice` landing at step 2, capped per frame; `ramp` as an engine glide (103 D7); a frame-order test updated (`tests/host/test_frame_order.py`) | M | E3 |
| P1.4 Snapshot (the `param_surface` schema plus live values), events from the write serial and the epoch, a fast-feed subscription | M | |
| P1.5 **Telephone's first slice** (103 D11) on P1.2–P1.4, over a loopback transport: snapshot, events, `set` and `ramp` batches | M | the API's first outside consumer; needs P2.1's minimal server or a test harness (see below) |
| P1.6 Undo in the command: every `Edit` verb and every new verb pushes its own step; the stack named per command | M | E4 |
| P1.7 Questions as engine state (§3.5): Replace/Keep and the pair ask first (`learn` already holds them), then the spawn and removal sheets moved from `ui_graph` into `graphview` | M | E5 |
| P1.8 **The ratchet**: a test that runs `tools/panel_reach.py`'s scan and fails if any panel module's count of non-static engine sites, or of `undo` writes, rises above a committed baseline (as `tools/prose_audit.py baseline` does for prose) | S | E8 |
| P1.9 Page migrations, one PR per page, each lowering the baseline: the 14 near-clean modules first, then the widgets in `ui.Panel` (`_slider`, `_combo`, `_check`, `_mod_dot`, `_learn_frame`), then `ui_loadable`, `ui_routing`, `ui_desk`, `ui_pad`, `ui_surface` (gestures), and GRAPH last | L (many S) | can run as several parallel sessions, one per page |
| P1.10 The selection published as a command; node mode reads the holder's selection, not the panel's | S | removes §2.4's dependency |
| P1.11 GRAPH's layout made panel-local (§3.3): node drags leave the command path; the engine suggests a new node's position; a save writes the saving panel's layout | S–M | the owner's |
| P1.13 Navigation leaves the engine (§3.6): the `ui.*` params become the panel's own key bindings; an old `bindings.json`'s `ui.*` rows read into them, with a backup before the first rewrite and an end-to-end test of an old file | M | the owner's; a file-format change |
| P1.12 **Two clients at once** (§3.3): every stale id refused in words, questions answered once, a gap in events heals by a snapshot; a test that runs two panel mirrors and a Telephone stub against one engine with interleaved random commands for many frames, and asserts no exception and that each mirror matches the engine's snapshot at the end | M | the owner's "never crash"; the second *window* comes in Phase 3 |

Two corrections to the expected shape:

- **Telephone's slice needs a transport in Phase 1.** Telephone is another repository
  and another process. I recommend pulling a minimal form of P2.1 (the transport the
  spike picked, on one machine, with the token file) into Phase 1 for Telephone
  alone, while the panel stays in process.
- **"The panel talks only to the client API, enforced by an import wall" cannot
  hold on the first day of Phase 1.** There are 5,312 sites (§2.2). Phase 1 ends when
  the ratchet reaches zero non-static sites outside the named pure leaves. Only then
  does it become a wall: a test in `tests/panel/test_import_walls.py`, beside
  `test_graphview_imports_no_imgui`, that no panel module imports an engine module
  but `surface` and the leaves.

**Unblocks:** Telephone's experiments on the real engine; the plugin's R1, R2 and R8;
the test rig driving commands without a window (`headless.make_app` plus `surface`).

**Risks:**

- **Per-frame reads become calls.** A widget that read `p.base` now asks the mirror,
  and a careless mirror costs a dict lookup per control per frame. P1.4's fast feed
  must write into a local mirror that the widgets read.
- **Monkeypatching tests.** Plan 58 §6 counted 73 `monkeypatch.setattr(module, …)`
  uses that can miss silently after a split. Page migrations move code between
  modules, so each PR must run the panel suite before and after.
- **Undo semantics drift.** Steps the panel grouped by hand may split or merge. The
  undo tests (`tests/undo/`) and `tools/undo_demo.py` are run per migration.

**Done when:**

- Telephone sets and ramps a performance param on a running engine through the
  API, and "undo that" undoes the batch.
- The two-client test (P1.12) passes.
- The ratchet is at zero and the wall test holds.
- No panel module calls `undo.push`.

### Phase 2: the transport on one machine, and outside clients attach

| Item | Size | Notes |
|---|---|---|
| P2.1 The server on the transport P0.5 picked, on one machine only (`ipc://` or loopback), token file (R7), `hello` and versioning, hot-reload survival test | M | its minimal form is pulled into Phase 1 for Telephone |
| P2.2 Fast ingest into a feed lane (R3, `host`), latest-wins, with host timestamps (R5): on the picked transport if it has a drop-old channel (ZeroMQ does), else datagrams read as `osc.py` reads | M | |
| P2.3 The in-process panel's API calls routed through the same encoder in a test mode, so the encoded API is exercised by the full panel suite | S | catches what JSON cannot carry before Phase 3 |
| P2.4 The VST plugin attaches: R1, R2, R6 (patch blob in and out), R8 | M | |
| P2.5 **The browser bridge** (§3.8, "Browsers"): a separate process; HTTP for `hello`, snapshot and batch; WebSocket for events and feeds, latest-wins per browser; one page that reads the snapshot, follows events and sends a `set`; a CI test that drives it from a WebSocket client | S–M | keeps browsers possible without making them a priority |
| P2.6 The plugin's window (§3.12): a generic control surface in JUCE components over `surface`, drawn from the snapshot's descriptions (knob, toggle, choice, trigger, status), with a button that brings the panel process forward (D, after P3.1) | M | the owner's |
| P2.7a **The daemon and the CLI** (§3.9): `hyperspace engine start/stop` with one daemon per user (lock file, endpoint and token in the per-user directory); `load`, `record`, `publish syphon`, `set`; the engine with no window shown | M | the owner's; needs P2.1 |
| P2.7 Pictures on one Mac, the spike's winner, for outside clients first (a thumbnail feed) | M | after P0.3 |

**Unblocks:** Telephone and the plugin on the same engine at once, on one machine.

**Risks:**

- A client floods commands; the per-frame cap and the per-client queue bound must
  hold.

**Done when:** two outside clients (Telephone and the plugin) drive the engine while
the in-process panel shows their writes, with no frame over budget in the frame-time
run.

### Phase 3: the panel out of process

| Item | Size | Notes |
|---|---|---|
| P3.1 A panel process: its own GLFW window and GL context, imgui, the API over the transport; `app.main` split into an engine main and a panel main | L | |
| P3.2 Pictures: the inset, the backdrop, thumbnails and previews over the spike's transport; `panel:graph` published by the panel and read by the engine as a live source | L | sized after P0.3 |
| P3.3 Keys as events into step 1; `app.Keys` fed by the panel client | M | |
| P3.4 Supervision: start, restart and report the panel; the engine's `--no-panel`; a test that kills the panel mid-frame and the engine keeps rendering | M | |
| P3.5 File dialogs: on one Mac the panel process opens the native dialog itself and sends the path (the library is on the same disk) | S | a library browser over the API is only needed across machines, later |
| P3.6 The in-process mode kept as an option (the panel client in the engine's process) until the owner retires it | S | rollback |
| P3.7 **Two panel processes on one engine**: start a second `hyperspace panel`; a test that runs two, edits from both, kills one, and checks the other and the picture carry on | M | the owner's "never crash"; P1.12 made the engine side safe |

**Risks:**

- **Pictures cost.** Sizing waits for the spike.
- **Two event loops on macOS.** Each process has its own main thread, but focus,
  `app.FRONT_SIGNAL` and window ordering between two apps need care.
- **Tests that read the panel and the engine in one process.** `tests/ui_driver.py`
  and `tools/app_driver.py` keep the in-process mode for exactly this (P3.6).

**Done when:** the owner runs a show with the panel in its own process, the panel is
killed and restarted mid-show with no frame dropped on output 1, and the recording
stays at a constant 60 fps; and two panels run against one engine without either
breaking.

### Later: networked machines (deferred by the owner)

Not planned in detail. None of it needs a new protocol, because the protocol names
no transport (§3.8) and pictures are asked for by name (§3.7). What it would take:

- a network adapter for the transport (`tcp://` for ZeroMQ), discovery (Bonjour),
  pairing and encryption;
- encoded pictures (NDI or video) and a JPEG thumbnail atlas;
- a library browser over the API in place of the native file dialog;
- a phone client, which can be a web page through the browser bridge (P2.5).

### What runs in parallel

- P0.3 (pictures) runs beside everything in Phase 1. P0.5 (transport) runs beside
  P1.1–P1.4, which need no transport.
- P1.2–P1.4 come first. After them, P1.5 (Telephone), P1.6 (undo), P1.7 (questions)
  and P1.9 (pages) are independent, and the pages can be one session each.
- P2.2 (UDP ingest) needs only P1.2 and can start in Phase 1.
- P2.4 (the plugin) needs P2.1 and P1.4.
- P1.11 (local layout) and P1.12 (two clients) need P1.2–P1.4 and are independent of
  the page migrations.

---

## 5. What must not change, and the test that holds it

| Invariant | How each phase is held | Test |
|---|---|---|
| **Show safety** | P1: an allowlist enforced in the engine per client role; a `performer`-role command on a meta param or a file op is refused in words. P2: tokens; one machine only. P3: a panel crash never stops the frame | new: `tests/surface/test_allowlist.py`; new in P3: kill-the-panel test |
| **Two panels never crash or break each other** (the owner's) | P1: stale ids refused in words; questions answered once; mirrors heal by snapshot. P3: one panel process killed while the other edits | new: P1.12's interleaved two-client test; P3.7's two-process test |
| **The frame budget; 60 fps recording** | the per-frame drain cap; no snapshot unless asked; I/O off the frame thread; a frame-time run per phase on the owner's Mac | new: drain cap unit test; the recording tests (`tests/media/test_recording.py`) unchanged |
| **The frame order** | the client slot inside step 2, nothing else moves | `tests/host/test_frame_order.py` updated once, in P1.3 |
| **Hot reload** | server state on reload targets; a client survives a reload | `tests/host/test_hot_reload.py` gains a connected-client case |
| **The goldens' pictures** | nothing in the render path changes; the goldens run unchanged every phase | `tests/golden/` |
| **WYSIWYG graphs** | every graph edit is an `Edit` verb landing the graph section, so the file is what is drawn; no client keeps a hidden edge. A panel-local layout moves nodes, never edges | `tests/graph/`, `tests/panel/test_picture_graph_edits.py`, plus an API test that a client's `wire` lands in the section |
| **One performer per param; base and offset** | clients are scene-setters; a performing client feeds a lane; `Param.modulate` keeps its one call site | `tests/routing/test_one_performer.py`, `tests/routing/test_import_walls.py::test_only_router_modulate_calls_param_modulate`, and a new test that no `surface` module calls `modulate` |
| **Undo reaches single edits** (DECISIONS line 760) | each command one step; a gesture one step | `tests/undo/`, plus a per-verb "one step" test in `tests/surface/` |
| **Saved formats** | ids and keys unchanged; the API reads and writes the same files | `tests/library/`, REVIEW.md's file-format rules |

---

## 6. What the split changes in how the engine is built, broadly

1. **The panel stops being a trusted in-process writer.** Today it is one of the
   scene-setters that writes in place (ARCHITECTURE §3.2: "panel widgets
   (`Param.set*`)"). Under this plan it is a client whose commands land at step 2
   like a desk's.
2. **`graphview` and the routing page's edit logic become the engine's command layer.**
   The structural audit's §5 counted about 500 lines of decision logic in `ui_graph`
   that bypass `Edit`. Those lines move into `graphview`.
3. **Undo becomes part of the command**, not a chore of the caller.
4. **Questions become engine state.**
5. **The engine gains an outward state model** (snapshot, events, epoch, serial)
   that it does not need for itself today. `writes.serial` and the graph landing are
   its seeds.
6. **Pictures get a transport interface** even in process, so a texture handle
   becomes "a picture by name".
7. **`app.main` splits** into an engine main (frame loop, windows for output) and a
   panel main (control window, imgui), with the in-process mode as the two run
   together.

---

## 7. Rows and entries this plan proposes

### 7.1 DECISIONS

Landed with this plan, all the owner's (2026-12-11):

- **Platform**, the first row is rewritten: "The control window is a client of the
  engine's control API…".
- **A new section, "The control API (plan 104)"**, holds the rest. It covers
  `graphview` as the engine's edit layer, the landing slot and last writer wins,
  undo and questions in the engine, several panels, the layout section, navigation
  as panel state, one machine and the transport, the browser bridge, the daemon and
  its CLI, the ratchet, and this boundary subsuming the earlier ones.

### 7.2 DEBT, expected

- `panel-reach-ratchet`: the panel still reaches into the engine at N sites, counted
  by `tools/panel_reach.py` and held by the ratchet. The proper fix is P1.9 to zero.
- `in-process-pictures`: in process, the panel draws render-context textures through
  the shared context. The proper fix is P3.2.
- `one-machine-only`: the transport, pictures and file dialogs assume one machine.
  The proper fix is "Later: networked machines" (§4).

---

## 8. Open questions for the owner

None. Every question is answered (§0.1, §0.2).
