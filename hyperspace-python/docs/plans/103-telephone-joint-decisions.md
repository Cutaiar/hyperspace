# Plan 103: Hyperspace × Telephone: one set of decisions for the engine boundary, the node descriptions and a language controller

**Status: research and design. Nothing is decided.** Every recommendation below is
mine, and the owner decides. No application code is changed. The branch adds one tool,
`tools/param_surface.py`, its generated output under
[`assets/103-telephone/`](assets/103-telephone/), and this document.

Tags, as in plan 91's brief: **[R]** read in the repository at this branch's base,
**[M]** measured here, **[I]** inferred and not verified. Paths are relative to
`hyperspace-python/hyperspace/` unless they start with `tools/`, `tests/`, `docs/` or
`loadable/`. A reference is a module and a symbol, never a line number (ARCHITECTURE's
rule).

**Telephone** is the owner's natural-language controller for Hyperspace, in another
repository: a small local language model writes a short command language, and a bridge
daemon applies it. This plan reads Telephone's draft against Hyperspace as the code
stands. Telephone is one stakeholder at plan 91's table, not the only one.

---

## 0. The decisions at a glance

| # | Decision | My recommendation | Carried by |
|---|---|---|---|
| D1 | What the boundary exposes to a language client | Performance values, graph edits on picture cables, routes and LFO voices, patch spawn and load off air, and reading the selection. No devices, files, outputs, meta params or transport writes in the first slice. One surface, three channels: snapshot, command batch, change feed. | Hyperspace (the surface), Telephone (the verbs) |
| D2 | Reading state, and how long an id lives | A snapshot in the dump's schema plus live values, owners, graph section, routes, selection and deck. A change feed of **events, not values**. A graph epoch stamps every snapshot: an id is valid only within its epoch. | Hyperspace |
| D3 | Writing | A batch is one undo step (`undo.push` before its first write), landed whole in the scene-setter slot (frame step 2) or refused whole. Conflicts are caught by comparing the base before writing it. A param a performer owns has its **base** written, and the reply says who owns it. | Hyperspace (batch, compare-and-set), Telephone (reading the reply) |
| D4 | Value units | The engine owns every curve. The boundary takes and returns `norm` (0–1 along the taper), the value in real units, and its readout text. Telephone's language writes either `NN%` (norm × 100) or a real value with its unit. Enums are written by choice name, toggles on/off. | Both: the engine already has it; Telephone's grammar changes |
| D5 | Names the model sees | Param ids are the canonical tokens (`kaleido.1.zoom`): they are saved format and stable. Labels and synonyms come from one description source owned by Hyperspace. Telephone keeps only its own pronouns (`selected`, `last`). | Hyperspace (words), Telephone (pronouns) |
| D6 | Descriptions | One source, generated from the code: the tips that exist today, plus two machine-readable additions (synonyms, confusables), exported by `tools/param_surface.py`. It serves the panel, plan 91 clients and Telephone's training data. | Hyperspace |
| D7 | Time (ramps) | An engine-side **glide on the base**, in seconds, beats or bars on the one clock (which follows Link), landing once a frame in the scene-setter slot. It ends when anyone else writes the param, keeps one undo step open, and can be cancelled. No per-frame network writes. Envelopes and LFOs do not serve. | Hyperspace (glide), Telephone (`ramp` maps onto it) |
| D8 | Validation and errors | Return the engine's own refusal words (`graph.wire_error`, `graphview.Edit` refusals, `Owned`, `routing.meta_refusal`, load notes) verbatim with a short machine code. Every command has a dry run (`Edit.wire(dry=True)` already does). | Hyperspace |
| D9 | Cost to the frame | Read the socket without a thread in the device's `poll`, capped per frame as `osc.MAX_DATAGRAMS` caps it. Build snapshots only on request. Never stream values. The bridge polls the change feed at ≤ 2 Hz or subscribes to it, and sends one batch per command. | Hyperspace (budget), Telephone (bridge behaviour) |
| D10 | Show safety | An allowlist enforced **in the engine**: the performance part (`params.part_of == "patch"`) less the frame-cost knobs, on the panel's deck. The meta controller's params, files, devices, outputs, recording and restart are refused in words. Dim, crossfade and tempo only behind a switch the performer turns on. | Hyperspace (enforce), Telephone (mirror in the grammar) |
| D11 | The smallest first slice | Read-only snapshot, change feed and the description export, plus `set` and `ramp` on performance params, batched and undoable. It serves Telephone's language experiment, the VST plugin's R1 and R8, and the test rig. | Both |
| D12 *(added)* | Which deck a command lands on | The deck the panel is on (`MetaController.panel`), named in every reply. | Hyperspace |
| D13 *(added)* | Frame-cost knobs | A `cost` flag on the params that can cost a frame (taps, iterations, copy counts, resolution, dream layer). A language client can't move them, or can only within a cap. | Hyperspace |
| D14 *(added)* | Splices and swaps | A `replace` verb: one landing that splices a new node where an old one was and moves the old one's routes or reports them. Today that is two landings and two undo steps. | Hyperspace (one landing), Telephone (verb) |
| D15 *(added)* | Graph words the model must use | Ports, not only nodes: `between` names a cable (`src → dst.port`), because a node can feed several. | Telephone (grammar), from Hyperspace's port table |

Sections 3.1–3.15 give each row in full.

---

## 1. What this branch adds

### 1.1 The dump

`tools/param_surface.py` builds the registry headless, through `headless.make_app` (registry,
library, router, the LFO, envelope and sequencer banks). Onto it, it adds the meta
controller's declarations that `Deck.build` hooks in: `hands.register`,
`overlay.Output.register`, `deck.register_xfade`, and `ui.Panel._register_panel_params`.
It then declares one node of every id-rule kind (`params.declare_nodes` over
`params.NODE_PARAMS`), a keyed node's black-is-clear knobs (`params.declare_keys`) and media
channel `a` (`params.declare_channels`). Every effect file already has its node `<file>.1`
before a graph lands (`fx.FxState`, "until a loadable patch's graph lands that is node 1 of
every file"). [R, M]

```text
cd hyperspace-python
.venv/bin/python tools/param_surface.py OUT.json                                   # everything
.venv/bin/python tools/param_surface.py --scope patch docs/plans/assets/103-telephone/patch-surface.json
.venv/bin/python tools/param_surface.py --scene loadable/kinetic/kinetic-tunnel.json \
    docs/plans/assets/103-telephone/scene-kinetic-tunnel.json
```

- The full dump is 1,218 params, about 300 KB compact. That is over the 256 KB limit, so
  only the tool and the command are committed for it. [M]
- **`--scope patch`** keeps full records for the 774 performance params, the ones a language
  client may write. The other 444 (the meta controller's) keep a one-line row each: id, kind,
  group, part, flags. That is the keep-out list. It is committed as
  [`patch-surface.json`](assets/103-telephone/patch-surface.json) (259,576 bytes). [M]
- **`--scene`** loads a loadable patch file as the app does and writes its resolved state:
  the graph section as landed, its routes, and every performance param's base, norm,
  readout and owning performer row. It is committed as
  [`scene-kinetic-tunnel.json`](assets/103-telephone/scene-kinetic-tunnel.json). [M]
- Each mode writes the same bytes twice in a row (checked with `cmp`). [M]

**What each param record holds.** The columns are `params.columns`:

- `id` and `pattern` (`acid.<n>.mix`, `channel.<c>.rate`). The pattern is null where it
  equals the id.
- `node` and `node_kind`, the owning node: from `view.node_owner`, with an effect's kind
  shown as `effect:<file>`.
- `kind`, `group`, `part` (`params.part_of`), `label`, and `tip` (an index into `tips`).
- `flags`, one letter each: `p` persist, `m` modulatable, `a` alias, `i` integer, `w` wrap,
  `l` choices are live, `k` drawn as a knob.
- `lo`, `hi`, `steps` (detents), `curve` (taper, log or linear), and `taper` (an index into
  `tapers`). A taper record gives its name in `tapers` or `fx`, its steps, log, its unity
  detent, and its value at 0, ¼, ½ and ¾ of the throw, at the end and at the unity detent.
- `readout` (the formatted text at lo and hi, which carries the unit), `choices` (an index
  into `choices`), and the fresh value as `default`, `default_norm` and `default_text`.

**What the rest of the dump holds.**

- `effects` gives each effect file's label, tip, family, what it makes and takes, its aux,
  hook, pads and clocks.
- `graph` holds:
  - `view.GRAPH_WORDS` and `ID_RULE_KINDS`;
  - the entry kinds (`graph.NODE_KINDS`), `FRAME_KINDS` and `DECLARED`;
  - the port types, and what each kind makes and takes (`WIRED_MAKES`, `WIRED_TAKES`);
  - the pins, switch and bus ports, and the blends;
  - `graphview.STARTERS` and each kind's hover line (`graphview.HOVERS`);
  - every refusal template `graph` words its refusals with (its upper-case string
    constants).

**Not in the dump.** Some params only `app.main` declares, on objects the headless build
doesn't have:

- `record.on` (`media/record.py`, `RECORD_ON`);
- `totem.*` and `poi.*` (`app.py` calls `totem.register` and `poi.register`).

All of these belong to the meta controller and are out of a language client's reach under D10.

### 1.2 The scene

**`loadable/kinetic/kinetic-tunnel.json`** ("Reach in. The picture feeds back on itself into
a tunnel…") is a library loadable patch at schema `/26`. It loads headless with no notes and
no unknown ids. [M] It has:

- **Graph.** The shape `shape.1` with the faces pattern `pattern.1` (plasma, mix 0.8), seen
  through `camera.1`. A feedback loop runs `composite.1 → delay.1 → kaleido.1 →
  hueturn.1 → fade.1 → composite.1.under`, and `composite.1` goes to `output.all`. A
  field chain `line.1`, `rings.1` → `scale.1`, `scale.2` → `combine.1` → `scale.3` feeds
  `hueturn.1.turn`. `hands.1` and its layer go to the output.
- **Eleven routes.**
  - Five hand and pad performers: `hands:gap → fade.1.level`, `hands:twist →
    kaleido.1.swirl`, `hand:right.y → kaleido.1.zoom`, `hand:left.y → kaleido.1.segments`
    (gated by the left index pinch) and `axis:RT → hueturn.1.paint`.
  - Six analyzer lanes on the shape's plane rates.

I chose it because it exercises at once:

- colour (hue turn);
- distortion (kaleidoscope);
- feedback and time (delay, fade);
- a field wired into a knob;
- params already owned by performers;
- the analyzer.

Every worked example in §5 runs on it. No library patch holds a Palette, so Telephone's
"palette 3" phrasing needs a scene of its own (§6.2).

---

## 2. The surface as it is

Each claim cites the code. Where ARCHITECTURE says the same, its section is named.

### 2.1 Node kinds and the id rule

- **Id-rule kinds** (`view.ID_RULE_KINDS`): composite, switch, delay, resize, matte, cut,
  segment, handmask, bodymask, cloud, shape, pattern, camera, instances. A node is
  `<kind>.<n>` from 1 (`view.node_name`). Its params are `<node id>.<key>` over its state in
  the deck's one store `ViewState.nodes`, declared when the graph names the node
  (`params.declare_nodes` over `params.NODE_PARAMS`). The owner is read off the id
  (`view.node_owner`). ARCHITECTURE §3.1.
- **Effect nodes** are `<file>.<n>`, the kind being the effect file (`view.is_effect_kind`,
  the files in `shaders/fx/`). Their params are `<node id>.<key>`, group `fx` (`fx.declare`).
  Their pictures are slots, `<node id>.slot.<k>`, and a wire out of the node itself is
  refused (`graph.EFFECT_MAKES_NOTHING`). There are 45 effect files. [M]
- **Other numbered names.**
  - `hands.<n>`, with `hands.<n>.layer` and `.guide` (`view.HANDS_KIND`).
  - `channel.<c>`, a letter (`view.CHANNEL_KIND`).
  - `scene`, `scene.<n>`.
  - `output.<n>` and `output.all`.
  - The modulation graph's `lfo.<n>`, `env.<n>`, `mod.<n>`, `macro.<n>` and `group.<n>`.
  These are reserved words, not effect names (`view.GRAPH_WORDS`).
- **`shape.1` is every deck's**, whatever its graph holds (`NodeParams.always`, DEBT
  `deck-always-holds-shape-1`).
- **How a new node is numbered.** A new effect takes the lowest number no wire or entry
  holds (`graphview._new_instance`). Other declared kinds take one past the highest
  (`graphview._next`). So **an id can come back as a different node** after a delete, with
  fresh values. This drives D2's epoch.

### 2.2 Param kinds, flags and tapers

- **Kinds** (`params.Kind`): continuous, enum, toggle, trigger, text. In the patch part
  there are 457 continuous, 135 enum, 164 toggle, 15 trigger and 3 text. [M, from the dump]
- **Flags** (`params.Param`):
  - `persist`, `modulatable`, `alias`.
  - `modulatable` is forced off on every meta-part param (`Param.__post_init__`,
    `params.is_meta_id`). It is also off on text params.
  - An alias never persists or modulates. ARCHITECTURE §3.1.
- **The norm.** For a tapered continuous param, `Param.norm` is the taper position over its
  steps (`Param._norm_of`, `_taper_pos`, continuous between detents). For an untapered one it
  is linear or log2 over `lo…hi` (`Param._raw_norm`). For an enum it is index over (n − 1).
- **Setters.**
  - `Param.set_norm` snaps to a detent (`set_position(round(u · steps))`).
  - `Param.set_value` clamps, or wraps for a `wrap` param, then snaps through the taper.
  - `Param.nudge` and `Param.scale` move the base without snapping.
- **Depths are measured along the taper.** "A route's depth, a `set` row's value and a
  macro base subscriber's ends are normalised units" (ARCHITECTURE §3.1). So the engine
  already has a normalised unit that every curve sits behind.
- **The tapers** are in `tapers.py`:
  - `exp_zero`, `exp_pure`, `exp_signed` (an effect's `speed`, ±8× with a stop in the
    middle: `fx.T_SPEED`);
  - `exp_amount` (an effect's `amount` knob: a hard 0, then ten doublings,
    `fx.amount_taper`);
  - `exp_time`, `lin_t`, `lin_db`, `count` (`T_INSTANCES`: 0–64 one at a time, then to
    4096);
  - `T_DEPTH`.

  Detents per param range from 14 (`kaleido.1.segments`) to 400 (every effect `speed`).
  [M]
- **Effect params come from the shader file.** The format is `fx.parse`'s:
  - header lines `@label`, `@tip`, `@family`, `@makes`, `@takes`, `@pair`, `@volume` and
    `@clock`;
  - a uniform line `@param lo hi default [log] [wrap] [amount] [knob] [bipolar|unipolar]
    "Label" tip`, or `@param choice [a|b|…] default "Label" tip`.

  Every effect node also gets `on`, `mix`, `speed` and `blend` (`fx.declare`).

### 2.3 The graph and its refusals

- **A loadable patch's graph is a wired frame**: nodes and a wire list `{"from": node, "to":
  "<node>.<port>"}`. It is read only by `graph.read_graph`, which refuses anything else in
  words (ARCHITECTURE §1, "The graph section is read in two places").
- **Port types** (`graph.PORT_TYPES`): image, mask, geometry, value (declared, no node
  uses it: DEBT `value-port-unbuilt`), field, stack and camera. What each kind makes and
  takes is `graph.WIRED_MAKES` and `graph.WIRED_TAKES`. For an effect, it comes from its file
  (`graph.effect_ports`, `fx.ports`).
- **Every wire refusal is a sentence** (`graph.wire_error`). Some of the templates:
  - "{src} makes a picture, {dst} takes a mask — put a matte between"
    (`PICTURE_INTO_MASK`);
  - "that makes a loop ({path}): wire it through a delay for last frame's picture"
    (`LOOP_PLAIN`);
  - `EFFECT_MAKES_NOTHING`, `GROUND_ONLY_INTO_OUTPUTS`, `SLOT_NOT_DECLARED` and the rest,
    all exported in the dump's `graph.refusals`.
- **The edit verbs** are `graphview.Edit`, which imports no imgui
  (`tests/panel/test_import_walls.py::test_graphview_imports_no_imgui`):
  - `wire(src, dst, dry=False)`, `unwire`;
  - `add_node(kind, file)`, `insert_node(cable, kind, file, inlet)`, `place_node`,
    `drop_node`;
  - `set_node`, `set_key`, `starter`;
  - `spawn` and `splice` (patches);
  - `add_modifier`, `add_voice`, `connect_value` (a route), `subscribe` (a macro);
  - `group` and `ungroup`.

  Each render edit "returns None (done; its words in `said`) or a refusal in words, nothing
  changed". Each lands through `graphview._land`: it reads the new section back with
  `graph.read_graph`, refuses on its first note, pushes **one undo step** (`edit.push(label)`)
  and lands it (`GraphSection.land`). `dry=True` only asks.
- **Deleting an effect closes its chain over it** (`graphview.render_drop`: "an effect and
  its slots lifted first, so the chain closes over it").
- **A kind with several inlets is asked, never guessed** (`Edit.insert_node`: "A kind with
  several inlets is asked which (`inlet`), never guessed").

### 2.4 Base, offset and the one write path (ARCHITECTURE §3)

- **Scene-setters write a param's base.** These are the panel, keys, desk rows, OSC hits,
  loads, undo and the relative writers. Exactly one performer row per param writes an
  offset through `Router.modulate`, the only call to `Param.modulate`
  (`tests/routing/test_import_walls.py::test_only_router_modulate_calls_param_modulate`).
  `Registry.apply` lands base + offsets once a frame. The render stack only reads.
  ARCHITECTURE §3, §3.2.
- **Scene-setters don't compete with performers.** "A knob turned on a hand-owned param
  moves the **return value**, which shows when the hand lets go; it never prompts and is
  never blocked." ARCHITECTURE §3.2.
- **Where writes land in the frame** (`app.frame`, ARCHITECTURE §2):
  - keys at step 1;
  - **devices' rows at step 2, the scene-setter slot** (`devices.poll`; an OSC device's hits
    land here as rows, `osc.OscDevice.act`);
  - macros at step 3;
  - the undo watcher at step 4;
  - feeds at step 8;
  - the pass at step 10, `Registry.apply` at step 11;
  - the panel at step 15. Its edits are "the previous frame's tail".
- **A network input already exists.** `osc.OscDevice` reads a UDP socket **without a
  thread**, non-blocking, in its `poll`, at most `osc.MAX_DATAGRAMS` (512) datagrams a
  frame, "so a flood cannot stall the frame".

### 2.5 One performer per parameter (ARCHITECTURE §3.5)

- `Bindings.owner(pid)` says who owns a param. `Bindings.add` and `bind` raise
  `Owned(existing, new)`. `Bindings.replace_owner` is the one door onto a taken target.
- A load keeps the first performer and lists the rest in `table.dropped` with a reason
  (`routing.referee`).
- `Router.describe(row)` words an owner, for example "hands gap pushes +0.28". [M, from
  the scene dump]
- A loadable patch's route may not perform a meta controller's param
  (`routing.meta_refusal`, `params.is_meta_id`).

### 2.6 Undo (`undo.py`)

- **One step per gesture, whatever wrote it.** A watcher compares a fingerprint of bases and
  table parts once a frame has marked a write (`writes.mark`, `writes.serial`). The step
  closes after `undo.SETTLE_S` (0.4 s) of quiet.
- **A performer makes no step.**
- **A replacing action** (a load, a Learn, Replace) calls `undo.push(label)` before it
  writes.
- **A long gesture holds one step open** (`Undo.keep_open`, `let_close`). The base chase
  and a `turn` row do this.
- **There are three stacks**: one per deck and the meta stack (`deck.meta_stack`), plus
  one per environment device (`undo.install_device`).
- **What is not undone** is listed in ARCHITECTURE §3.10: a tap or typed BPM (the `tempo`
  group is in `undo.EXCLUDED_GROUPS`), the bank, saves, renames and deletes.

### 2.7 Selection, decks and pointers

- **The selection is the panel's.** GRAPH's selected node is `Panel.graph_selected` (None
  for nothing, a cable, a group or several), driven from outside by
  `Panel.select_graph_node`. Its params are `Panel.graph_selected_params`. It is panel
  state, not in the registry.
- **Two fixed decks** (`deck.MetaController`). `output.xfade` decides which is on air
  (`MetaController.follow_fader`). The panel looks at either (`point_panel`).
- **The two verbs are the crossfade** (`MetaController.crossfade(to, seconds)`, a
  `deck.TimedFade` up to `output.xfade_s`, which is at most 30 s) **and `copy_on_air`**.
  A bank load always lands off air (`MetaController.row_load`). ARCHITECTURE §2, "On air
  and off air".

### 2.8 Tempo and Link (ARCHITECTURE §3.9)

- **One clock, the meta controller's** (`tempo.Clock`). Its params are `tempo.bpm`,
  `tempo.meter`, `tempo.nudge` and `tempo.tap`. No load or deck switch moves it.
- `Clock.tap` never moves the downbeat. `lfo.trigger` sets it.
- **Linked to Rekordbox** (`linkfollow.Follower`, `Clock.follow`), the clock takes the
  session's BPM and phase every frame. A typed tempo holds for one frame. So **a language
  client writing `tempo.bpm` while linked is overwritten on the next frame**.
- The link is no param: it is not saved, learned or undone.

### 2.9 LFOs, envelopes, the sequencer

- **LFOs** (`lfo.LFOs`, a `modbank.Bank`): none in a new patch, up to 16, each with a
  stable id. Each has `shape`, `rate`, `sync` (`lfo.SYNCS`: Hz, 4 bars … 1/16), `depth`,
  `phase` and `reset`. Output is `0.5 + 0.5 · depth · wave`.
- **Envelopes** (`envelope.py`): AHDSR, envelopes 1–5 always present, times "log 1 ms –
  8 s" in seconds or beats.
- **The sequencer** (`sequencer.py`): five lanes, each step a toggle `seq.<l>.<s>`, firing
  each lane's envelope. `seq.run` is the transport, never saved.
- All three are **performers**: they reach a param only through a route.

### 2.10 Routes, modifiers and macros

- **A route** is a `routing.Binding` row: `source` (`scheme:address`), `target`, `op`
  (`push` or `position` for a performer), `value` (the depth, in norm), an optional `when`
  gate, `rest` and `motion` (ARCHITECTURE §3.3, §3.4).
- **Schemes are open-ended** (`routing.is_continuous`): `lane@<id>`, `lfo`, `env`, `seq`,
  `mod`, `hand`, `hands`, `axis`, `ext`, and an OSC role.
- **Macros** `macro.1–8` act only through their subscribers. A base subscriber sets a
  param's base over `from → to`; a depth subscriber scales a route (`routing.Macro`, `Sub`,
  ARCHITECTURE §3.6).
- **Modifiers** `mod.<n>` are curve, scale, smooth, combine, threshold and delay
  (`modifiers.py`).

### 2.11 Patches and loadable patches (ARCHITECTURE §3.11)

- **A loadable patch** is a whole look (`loadable.LoadedPatch`). Its load replaces every
  performance base, the routes, the desk layer, macros, modifiers and graph
  (`LoadedPatch.load`). It never touches shared meta params.
- **A patch** is a fragment, spawned and never loaded (`patches.spawn`, `Edit.spawn`):
  - it lands through the doors, as one undo step;
  - a conflict with the host is put on one sheet before anything lands;
  - a host port is an open pin, never attached by itself.
- `Library.list` lists loadable patches by name. `LoadedPatch.notes` holds a load's
  notes in words.

### 2.12 The descriptions that already exist

A sweep of every plan, DECISIONS, the register, DEBT and all 371 remote branches found **no
plan for node and parameter descriptions**. [R] What exists is free text:

- **`Param.tip`.** Every declaration helper takes `tip=`. Per-kind tables include
  `params._DELAY_TIPS`, `_MATTE_TIPS` and `_SEGMENT_TIPS`.
- **Effect files.** `@tip` gives the effect's text and each `@param` line ends in the knob's
  (`fx.EffectSpec.tip`, `ParamSpec.tip`).
- **Node kinds.** `graphview.HOVERS` holds one line per node kind.
- **Face patterns.** `patterns.INPUTS` and `patterns.MODES` hold each input's meaning and
  each mode's description.
- **Where the text is shown.** `ui.Panel._tip` (tooltips), `ui_fx` (the strip),
  `ui_effect_picker` and `graphview.hover_of`.
- **Search.** `previews.matches` (the effect picker's search) is the only place tips double
  as search words. There is no synonym list anywhere.

Coverage is good. **Of 774 performance params, 13 have no tip** [M]:

- `pattern.1.mix`, `.media_alpha`, `.media_amp`, `.media_rate`, `.media_scale`;
- `shape.1.form`, `.bright`, `.speed`, `.depth4`, `.scale`, `.points`, `.lines`,
  `.rotate`.

One related branch is unmerged: `origin/devin/1796957116-tooltip-audit` adds
`tools/tooltip_audit.py`, an inventory of the panel's tooltip copy. It is not a
descriptions feature.

### 2.13 GPU time and frame drops today

- **Per node only.** `render.PassTimer` times each render node with a GL timer query. It
  reads results three frames late and keeps a 60-frame rolling median (`medians()`).
  `Renderer._draw_frame` writes them to `stats["gpu_ms"]`. **There is no whole-frame GPU
  number**: the control window, presenters and thumbnails are not timed.
- **Where the times are shown**: `Panel.gpu_lines` on SYSTEM, the GRAPH node hover
  (`graphview.picture_hover`), and plan 84's **gpu cost** chip (`ui_graph.ease_costs`,
  `rank_costs`, `cost_line`).
- **Nothing writes GPU times to a file.**
- **Apple's GPU caveat** (ENGINEERING.md): on Apple's tile GPU, a query is charged for
  whatever was flushed inside it, so the split between nodes is indicative only.
- **Frame rate and stalls.**
  - FPS is an EMA of frame times in `app.main`, shown on the panel's footer.
  - `watchdog.Watchdog` logs a stall to `<home>/stall.log` when no frame completes for 2 s.
  - **There is no frame-time histogram and no dropped-frame counter.**

---

## 3. The decision table

Each decision gives:

- its options;
- what Telephone needs;
- what plan 91's other stakeholders need (plan 91's list: the panel and GRAPH, registry
  parts, router and banks, decks, undo, library, render graph, pictures, devices, Dylan's
  desk, audio and tempo, NDI/Syphon, hot reload, tests and `headless.py`, the VST plugin,
  and the possible phone, web, multi-person, agent, replay and windowless clients);
- the conflicts between them;
- the cost;
- **my recommendation**;
- which project carries it.

Costs are S (days), M (a week or two) and L (more), for one agent with review. [I]

### 3.1 D1: what the boundary exposes to a language client

**Options.**

- (a) Values only.
- (b) Values and graph edits.
- (c) (b) plus routes, LFO voices and macros.
- (d) (c) plus patches (spawn, load off air), decks (crossfade) and transport (tempo, tap,
  sequencer run).
- (e) Everything the panel can do.

Orthogonally: one surface with three channels (snapshot, commands, change feed), or
separate services.

**What Telephone needs.** Its own examples cover:

- values ("warm this up");
- graph edits ("swap the blur for glow");
- time ("fade the output out over 16 bars");
- relative reads ("not as red as palette 5").

"Pulse it on the beat" needs a route and an LFO. Telephone needs the selection to read,
never to write.

**What the others need.**

- **The VST plugin** (plan 90 §4, on `claude/vst-scope`):
  - R1, a snapshot subscription (patch name, dirty flag, lane labels);
  - R2, commands (`load_patch(blob)`, `get_patch_blob`);
  - R3, a fast ingest channel at 60–120 Hz that must not go through HTTP;
  - R6, a patch blob in and out;
  - R7, loopback-only auth;
  - R8, an event when the user edits the patch.
- **A phone or web controller** [I] needs values and maybe patch loads, not graph edits.
- **The panel** edits everything, directly on the objects, in the same process.
- **Tests and `headless.py`** need everything, in process.

**Conflicts.**

- Telephone wants graph edits; a phone doesn't, and graph edits are the most expensive to
  make safe over a wire.
- The VST plugin's R3 fast channel is a feed (step 8), not a command, and Telephone never
  needs one.
- Transport is the meta controller's (§2.8). A language client changing tempo under Link
  is overwritten each frame.

**Cost.** (a) S. (b) M: `graphview.Edit` already returns words and has `dry`. (c) M:
`Edit.connect_value` and `add_voice` exist. (d) M+: patch spawn needs the conflict sheet's
answer as an argument. (e) L, and that is plan 91's whole question.

**My recommendation.**

- **(c), plus reading everything and loading a patch off air**, as one surface with three
  channels.
- **Snapshot**: request → reply.
- **Commands**: a batch → one reply in words.
- **Change feed**: events.
- Keep R3's fast datagram channel a separate, later piece of plan 91, because its rate and
  ordering differ.
- Leave out of a language client's reach: transport, crossfade and dim, devices, files and
  outputs (D10).

**Carried by.** Hyperspace builds the surface. Telephone's verbs map onto it (§5).

### 3.2 D2: reading state, and how long an id lives

**Options.**

- Snapshot only, polled.
- Snapshot plus a change feed of values.
- Snapshot plus a change feed of **events** (the graph changed, the table changed, a patch
  loaded, the selection moved, a base changed by someone else).
- Stamps: one global counter, a per-node version, or a graph epoch.

**What Telephone needs.**

- To rebuild its grammar and its cached prompt when the graph changes.
- To read current values for relative commands.
- To know a param it observed is unchanged when it writes ("a version stamp on every
  observed node").

**What the others need.**

- The VST plugin's R1 and R8: snapshot events under 1 Hz, and an event on a patch edit.
- The panel needs nothing: it is in process.
- Replay and recording [I] want a value feed, but that is a different, later client.

**Conflicts.**

- A value feed is costly and pointless while performers move values every frame. Hands,
  LFOs and the analyzer write offsets, and `Param.value` changes every frame.
- **Ids are reused** (§2.1): `acid.1` deleted and added again is a new node under the old
  id.
- `writes.serial` is process-wide. It says *that* something wrote a base, not *what*.

**Cost.**

- The snapshot is S. It is the dump's schema (§1.1) plus live values, owners, the graph
  section (`GraphSpec.to_json`), routes (`Bindings.routes`, `Binding.to_json`), the
  selection, the deck and the epoch. The `--scene` mode already builds most of it headless.
- The event feed is S–M. The hooks exist: `GraphSection.on_land`, `Bindings.on_modifiers`,
  `Bank.on_change` and `LoadedPatch.signature`.
- A per-param version is M. Nothing counts per param today.

**My recommendation.**

- **A snapshot on request, and an event feed.**
- **One graph epoch**, an integer bumped by every `GraphSection.land`, every load and every
  undo that restores the section. It stamps every snapshot and every id in it. A command
  carrying an older epoch is refused in words ("the graph changed since you read it; read
  again"). This covers id reuse without per-node versions.
- **Per-param conflicts go to D3's compare-and-set**, not to versions.
- Telephone rebuilds its grammar on `graph` and `table` events and re-reads values before
  any relative command.

**Carried by.** Hyperspace.

### 3.3 D3: writing

**Questions.** Is a multi-step command atomic? Where in the frame does it land? Is it one undo
step? How is a conflict reported? What happens on a param a performer owns?

**Options.**

- Atomic: per verb, per batch, or per command with an explicit commit.
- Landing: a new slot, the scene-setter slot (step 2) as a device's `act`, or the panel's
  tail (step 15).
- Owned params:
  - write the base;
  - refuse;
  - take over through `Bindings.replace_owner`;
  - write an offset.

**What Telephone needs.** One undo step per command, cancel, and a retry on conflict. Its
plan says the bridge owns "validity and state".

**What the others need.**

- **The panel**: writes are scene-setters and never prompt (DECISIONS: "Scene-setters write
  the base and never prompt").
- **Undo**: a replacing action calls `undo.push` first. A watched write is stepped anyway.
- **Dylan's desk and MIDI**: a glide is ended by anyone else's write (`MidiIO._slews`,
  `SLEW_TOL`, ARCHITECTURE §3.2). An outside write must look like any other scene-setter,
  so the desk drops its glide.
- **The VST plugin's R2**: commands at the scene-setter slot. R6: one undo step per load.

**Conflicts.**

- Telephone's draft puts validity in the bridge. Hyperspace already holds every rule in the
  engine, in words (§2.3, §2.5), and the bridge's copy would drift.
- Writing an offset from outside would make Telephone a performer: a second performer,
  which §3.5 forbids.
- Refusing owned params would refuse most of a live scene. In kinetic-tunnel, five of the
  params a person would name are performer-owned (§1.2).

**Cost.** M. A boundary device's `act` runs a batch through the same setters and `Edit`
verbs, with one `undo.push(label)` before its first write. `Edit.spawn` is the precedent for
"through the doors, in load order, as one undo step".

**My recommendation.**

- **The batch is the unit.** It lands whole in step 2, the scene-setter slot, as a device's
  `act`, or it is refused whole before anything is written. Dry-run every graph verb first,
  as `Edit.wire(dry=True)` does.
- **One `undo.push("<intent line>")`**, so the step is named by Telephone's restatement and
  ⌘Z reads it.
- **Compare-and-set.** Each `set` may carry `if <norm>`, the base Telephone read. The engine
  refuses the batch if the base moved more than a detent since. This is the MIDI glide's own
  read-back rule (`SLEW_TOL`), made explicit.
- **Owned params get their base written**, never an offset and never an implicit takeover.
  The reply carries the owner in `Router.describe`'s words ("hands gap pushes +0.28: the
  base is 0.85; the hands ride on it").
- **Taking a param over is its own verb** (`unroute` or `route … replace`), never a side
  effect.

**Carried by.**

- Hyperspace: the batch, the compare-and-set, the owner in the reply.
- Telephone: the bridge stops owning validity. It owns the queue, the status display and
  cancel.

### 3.4 D4: value units

**Options.**

- (a) Telephone's 0–100 integers, mapped by the bridge (its draft: "the bridge maps them to
  engine values, including log and wrap-around curves").
- (b) The engine's `norm`.
- (c) Real units.
- (d) Both (b) and (c), with the readout text.

**What Telephone needs.** A small, closed numeric grammar the model can't get wrong. Relative
reasoning ("less red than") over readable values. Units in phrases people say ("eight
segments", "90 degrees", "16 bars").

**What the others need.**

- **Routes, macros, sinks and the desk** all speak norm already (§2.2). The VST plugin's
  32 knobs are 0–1.
- **The panel** shows the readout (`Param.text`). A phone or web controller wants norm for a
  fader and text for a label.

**Conflicts.**

- **(a) duplicates every taper in the bridge.** It is wrong for the signed exponential
  speed, the zero-safe `amount` taper, `count` and `T_DEPTH`, and it drifts on every taper
  change. A taper change is migrated in Hyperspace (`tools/migration/retaper.py`), never in
  a client.
- **0–100 is coarse on some params.** On an effect's `speed`, 400 detents and exponential
  around a stop, 50 is stop, 55 is +0.016×, 57 is +0.021× and 60 is +0.031× [M].
- **0–100 is the wrong form for some kinds.** "Eight segments" is
  `kaleido.1.segments` at 43, which a model must compute. Enums by index break when choices
  change, and choices are live for some (`preset.select`, `audio.device`).

**Cost.** S on the engine side: `set_norm`, `set_value` and `text` exist. M on Telephone's
side: grammar and training data.

**My recommendation.** **(d).** The engine owns every curve. The boundary accepts:

- `norm` (float 0–1);
- `value` (real units, through `set_value`, clamped or wrapped and snapped);
- an enum by **choice name**;
- a toggle as on/off.

It returns all three forms and the detent it landed on.

Telephone's language writes either:

- `NN%`, meaning norm × 100. It keeps 0–100 for "a bit more" and "halfway".
- A number in the param's own unit, where the readout has one (`8`, `90°`, `124 bpm`,
  `2.0×`, `0.75`). The grammar takes the range from the dump's `lo`, `hi` and `readout`.

The bridge maps nothing.

**Carried by.** Hyperspace: already there, plus the reply's three forms. Telephone: the
grammar and the bridge, which drops its curves.

### 3.5 D5: names

**Options.**

- (a) Hyperspace ids (`acid.1.mix`).
- (b) Panel words (labels such as "Kaleidoscope 1 zoom"; `groupwords.py`; `GLOSSARY.md`).
- (c) A separate alias layer maintained in Telephone.
- (d) Ids as tokens, with words attached from one source in Hyperspace.

**What Telephone needs.** The model must emit something the grammar can enumerate. It must
understand "the kaleidoscope", "the tunnel", "palette 3" and "the glow".

**What the others need.**

- **Saved files**: a `persist=True` param's id is file format (REVIEW.md, "A saved id or key
  is part of a file format"). Ids are the most stable names there are.
- **The glossary**, signed by the owner, is the concept words: deck, patch, crossfade,
  dim, field, trail… (`docs/GLOSSARY.md`). Labels are panel copy and change with polish.
- **Plan 91's other clients** need ids.

**Conflicts.**

- Labels change with copy edits and would silently break a trained model.
- Ids aren't words.
- `groupwords.py` covers only three groups (band, analyzer, loadable), so it isn't a
  vocabulary.

**Cost.** S for (a) and (d)'s tokens. M for the words, which is D6.

**My recommendation.** **(d).**

- The grammar emits ids (`kaleido.1.zoom`, `palette.3.a1_hue`). Node words map onto them:
  `palette.3` *is* "palette 3", the instance numbers people say.
- Words (label, synonyms, a one-line description) come from D6's source and go into the
  prompt and the training data. The glossary's words win where they apply.
- Telephone keeps only its pronouns: `selected` (from the snapshot's `Panel.graph_selected`)
  and `last` (from the reply's `Edit.added`).

**Carried by.** Hyperspace: ids and words. Telephone: pronouns.

### 3.6 D6: descriptions, one source

**Options.**

- (a) Telephone's own ontology file.
- (b) A new hand-written catalogue in Hyperspace (JSON or YAML).
- (c) The text that exists, kept where it is (§2.12), plus machine-readable additions beside
  each declaration, exported by a tool.

**What Telephone needs.** For every node type and param:

- what it does to the picture;
- synonyms;
- confusable pairs;
- the unit.

New effects should reach it without retraining, through the prompt.

**What the others need.**

- **The panel**: tooltips, which the tooltip-audit branch wraps at 65 characters.
- **The effect picker's search** (`previews.matches`).
- **Plan 91 clients**: a phone or web UI wants labels and help.
- **The VST plugin's R1**: lane labels.
- **Hot reload**: an effect file edited live re-declares its params (`fx.FxState.on_specs`).
  The descriptions must follow the file, not a separate catalogue.

**Conflicts.**

- (a) forks the truth: an effect added in Hyperspace is unknown to Telephone until someone
  edits two repositories.
- (b) duplicates 761 existing tips and drifts from the shader.
- A tooltip has to be short; training text wants more. I don't think that conflict is real:
  the tips today are already one to three plain sentences (§4.2).

**Cost.** M for (c):

- Two new effect-file directives, `@words` (synonyms) and `@confuse <other key or
  effect> "<how they differ>"`, parsed by `fx.parse` and kept out of
  `EffectSpec.signature`, as `@family` is.
- A `words=` keyword on the registry's declaration helpers for non-effect params.
- The tool exports them.
- A CI test, like the shader rule tests, that every effect has a `@tip` and every
  performance param a `tip`.
- Filling the 13 missing tips.

**My recommendation.** **(c): one source**, the code's own declarations. The source:

- **Format.** It is generated JSON in the dump's schema. The `tip`, `words` and `confuse`
  fields sit beside `label`, `lo`, `hi` and the readout.
- **Where it lives.** In the effect files and the `tip=` / `words=` of each declaration.
  The JSON is generated, never edited.
- **Versioning.** It is versioned with the code, and carries `schema` plus a hash of the
  effect files and `params.py`.
- **A new effect** brings its own description in its header, and it reaches a running
  Telephone through the change feed's `effects` event and the snapshot.

The panel, plan 91 clients and Telephone's training data all read this one export.

**Carried by.** Hyperspace.

### 3.7 D7: time and ramps

**Options.**

- (a) The bridge writes every frame over the network (Telephone's draft).
- (b) An envelope or LFO routed to the param.
- (c) An engine-side timed move on the base.
- (d) Per-kind special cases (the crossfade's `TimedFade`, and nothing else).

**What Telephone needs.** "Fade the output out over 16 bars". Beat-synced, cancellable, one
undo step, never costing a frame.

**What the others need.**

- **The MIDI desk's knob glide** is this mechanism already, for one adapter: a scene-setter
  that writes the base towards a target, ended by anyone else's write (`MidiIO._aim`,
  `_glide`, `_slews`).
- **The crossfade** has its own timed form, `deck.TimedFade`, in seconds.
- **A phone or web controller** [I] would want the same "go there over N" verb.

**Conflicts.**

- (a) costs a network write per frame, lands wherever the socket read falls, jitters with
  the transport, and leaves a half-done ramp when the bridge dies.
- (b) envelopes are performers: a route onto the param would **displace** a hand or band
  that owns it (one performer per param). Their times stop at 8 s or 8 beats.
- An LFO is periodic and can't hold its end.

**Cost.** M. The move would be:

- a list of active glides on the deck, stepped in the scene-setter slot (step 2, or just
  after the macros at step 3) on `tempo.Clock`'s beat, which follows Link, so a bar-long
  ramp stays on the bar;
- written through `Param.set` (so it marks, and undo sees it);
- ended by a read-back difference beyond a detent (the glide's rule), by `cancel`, or by a
  load;
- holding one undo step open (`Undo.keep_open`), closed at the end.

Wrap params take the short way round (`Param.nudge`'s wrap). Enums and toggles don't ramp:
they switch at the end.

**My recommendation.** **(c).** Units are seconds, beats or bars. Bars use `tempo.meter`'s
beats per bar (`Clock.bar`). The crossfade keeps its own verb (D10). (b) stays available as
"pulse" and "breathe" phrasings, which are routes (§5).

**Carried by.** Hyperspace: the glide. Telephone: `ramp … over N bars` maps onto it, and the
bridge never interpolates.

### 3.8 D8: validation and errors

**Options.**

- (a) Codes only.
- (b) The engine's words.
- (c) Both.

**What Telephone needs.** The model reads the failure and recovers, by asking or by trying
another command. The status display shows it.

**What the others need.**

- **The panel** already shows these words.
- **A web or phone UI** wants codes to branch on.
- **Tests** match on both.

**Conflicts.** None that I found. Refusal in words is the engine's style throughout
(ARCHITECTURE §1: an old file is refused "in words naming `tools/migrate_library.py`"), and
the words read well to a language model: "put a matte between" is a recovery plan.

**Cost.** S. The words exist:

- `graph.wire_error`, and `graphview.Edit`'s returns and `said`;
- `routing.Owned`, `routing.meta_refusal` and `routing.base_refusal`;
- the learn refusals (`learn.blocked`);
- `LoadedPatch.notes`;
- `patches.spawn`'s conflicts.

**My recommendation.** **(c).** Each refusal is `{code, words, at}`. `words` is the
engine's sentence verbatim, `code` a short stable slug (`owned`, `meta`, `wire-type`,
`loop`, `no-node`, `stale-epoch`, `moved`, `cost`). Successful replies carry `said` too
("hueturn.1 added", "already so"). Every verb takes `dry`.

**Carried by.** Hyperspace.

### 3.9 D9: what the boundary may cost a frame

**What Telephone needs.** Never to cost Hyperspace a frame (its goal 1).

**What the others need.**

- **The frame budget** is a must-not-change (plan 91, question 7). 60 fps for recording is
  owner-stated (DECISIONS: "60fps is really really important").
- **The VST plugin's R3** at 60–120 Hz is the heaviest client.

**Options.**

- A thread with a lock.
- A socket read on the frame thread (the OSC precedent).
- A separate process that applies writes through a queue.

**Conflicts.**

- Python 3.14 has the GIL on in this build (plan 91's brief, [M] there), so a server thread
  still shares the interpreter with the frame.
- JSON-encoding a full snapshot is not free [I: not measured here; ~1,200 params of text].

**Cost.** S–M.

**My recommendation.**

- **On the engine side.**
  - Read the socket non-blocking in the boundary device's `poll`, capped per frame like
    `osc.MAX_DATAGRAMS`.
  - Run at most one command batch per frame.
  - Build snapshots only on request, and time them (target under 1 ms on the frame thread,
    else move the encode to a worker over a copy) [I].
  - Emit events only when `writes.serial`, the graph epoch or the table moved, which undo
    already checks each frame.
- **On Telephone's side.**
  - Subscribe to events, or poll at ≤ 2 Hz.
  - Read a snapshot only on an event or before a command.
  - Send one batch per command.
  - Never send per-frame writes (D7).
  - Run the model at low priority on capped CPU cores or the Neural Engine. Unified memory
    means the model's memory traffic competes with the GPU's: measure it (§6.3).

**Carried by.** Both.

### 3.10 D10: show safety

**What a language client must never touch, and how that is enforced.**

**Options.**

- (a) A denylist in Telephone's grammar.
- (b) An allowlist in the engine.
- (c) Both.

**What Telephone needs.** A grammar that never offers what will be refused, so the model
never learns to try.

**What the others need.**

- **The meta controller's layer rule**: "Neither layer may leak into the other"
  (`docs/GLOSSARY.md`); a loadable patch's route never drives a meta param
  (`routing.meta_refusal`).
- **The room**: `output.dim` is the master dim, the desk's blackout. `output.xfade` cuts
  between decks.
- **Files**: saves, renames and deletes are not undoable (ARCHITECTURE §3.10).
- **Devices**: the device list is not undoable either (ARCHITECTURE §3.7, the removal
  sheet).

**Conflicts.**

- Telephone's own example "fade the output out over 16 bars" is the master dim or the
  crossfade, both the meta controller's.
- **Frame-cost knobs** are performance params and look harmless, but can drop frames:
  - `bloom.<n>.taps`, `prism.<n>.taps`, `zoomblur.<n>.taps`;
  - `mandel.<n>.iters`, `.size`, `.interior`, `.tier`;
  - `instances.<n>.count` (to 4,096 copies);
  - `shape.1.frac_detail`, `.frac_far`;
  - `delay.<n>.depth` (frames kept in GPU memory);
  - `resize.<n>.size`, `segment.<n>.quality`;
  - `dream.<n>.layer`, which rebuilds the net.

  That breaks Telephone's goal 1.

**Cost.** S for the allowlist, which `params.part_of` gives. S for a `cost` flag on the
handful of knobs above (D13).

**My recommendation.** **(c), with the engine as the authority.**

- **Allowed.** The performance part (`part_of(p) == "patch"`) on the panel's deck, less any
  param flagged `cost`. Graph edits and routes in the loaded patch. Loading a patch **off
  air**.
- **Refused in words** (`meta` code):
  - every meta-part param: `output.*`, `tempo.*`, `hands.*`, `band.*`, `audio.*`,
    `preset.*`, `desk.*`, `ui.*`, `app.restart`, `edit.*`, `record.on`;
  - file operations: save, rename, delete, the trash;
  - the device list and sinks.
- **Behind a switch the performer turns on** (owner's call): the crossfade, the dim and
  tempo. Telephone's grammar is generated from the same allowlist (the dump's `meta` rows
  are the keep-out list), so it never offers a refused id.

**Carried by.** Hyperspace enforces. Telephone mirrors.

### 3.11 D11: the smallest first slice that serves two real consumers

Plan 91 asks this as question 8.

**Telephone's first experiments** (§6) need:

- the surface to mirror (this dump);
- a scene (`scene-kinetic-tunnel.json`);
- a way to measure frame cost.

**None of them needs a live boundary yet**: the language experiment drives a *mock* engine.

**My recommendation: two steps.**

1. **Now, done by this branch.** The generated surface and scene, which a mock engine
   loads. Telephone's language experiment can start.
2. **The first live slice.** A loopback-only boundary device with:
   - `snapshot`;
   - an `events` feed (graph, table, load, selection, external base change);
   - the description export;
   - `batch` with `set` (norm, value, choice), `ramp` (D7), `dry` and compare-and-set,
     one undo step, refusals in words.

   No graph edits yet.

The second step serves:

- **Telephone**: its first live test, values only.
- **The VST plugin's R1 and R8**: snapshot and edit events, with R7's loopback-and-token
  auth.
- **`headless.py` and the tests**: the same batch runs in process.

Graph edits, routes and patches follow as the second live slice, once the first has shown
its frame cost.

**Carried by.** Both.

### 3.12 D12: which deck a command lands on

**Options.**

- The deck on air.
- The deck off air.
- The panel's deck (`MetaController.panel`).
- Named in each command.

**What Telephone needs.** "Warm this up" acts on what the performer is looking at.

**What the others need.** The bank always loads off air (`MetaController.row_load`). The
panel looks at either deck (`point_panel`).

**Conflict.** On air is what the room sees. Editing it live is the point, but a mistake is
public.

**My recommendation.** The panel's deck by default. Every reply names the deck in
`MetaController.words` and says whether it is on air. A load is always off air.

**Carried by.** Hyperspace.

### 3.13 D13: frame-cost knobs

D10 sets out the conflict.

**My recommendation.**

- A `cost` flag on `Param` for the params named in §3.10, declared beside them. In effect
  files it would be `@param … cost`, or a header line `@cost taps`.
- A language client gets either a refusal or a cap (the default, or 2× it).
- The panel could show the same flag on GRAPH's gpu cost chip.

**Cost.** S. **Carried by.** Hyperspace.

### 3.14 D14: splices and swaps

**What happens today.** "Swap the kaleidoscope for a zoom burst" is two landings:

1. `Edit.insert_node(cable, "effect", "zoomblur")`;
2. `Edit.drop_node("kaleido.1")`.

Deleting closes the chain (§2.3). That makes two undo steps. The routes on `kaleido.1.*`
stay in the table, pointing at ids that are gone, so they go dormant (`fx.declare`:
"Bindings to an id that goes away go dormant").

**My recommendation.**

- A `replace` verb in `graphview.Edit`: one landing, the new node spliced where the old one
  sat, one undo step.
- The old node's routes are moved onto the new node's params of the same key where one
  exists (`mix`, `speed`, an `amount`). They are **reported** where none does.
- Until the verb exists, a batch (D3) gives the two landings one undo step.

**Cost.** M. **Carried by.** Hyperspace.

### 3.15 D15: cables, not node pairs

**The problem.** Telephone's grammar has `create <type> between <src> and <dst>` over
"directly connected pairs". In Hyperspace:

- a node can feed several ports of one node (`scene → composite.1.under` and
  `composite.1.over`);
- a node can feed several nodes (`composite.1 → output.all.image` and `delay.1.image` in
  the scene);
- an effect's picture leaves from its slot (`kaleido.1.slot.1`), not the node.

**My recommendation.**

- `between` names a **cable**, `<src> to <dst>.<port>`.
- The grammar offers only cables in the snapshot's wire list, with slots written as their
  node. The engine resolves the slot (`graph.effect_of`).
- A node with several inlets is asked, never guessed, as `Edit.insert_node` does: the
  model's `ask`.

**Cost.** S. **Carried by.** Telephone, from the dump's port tables.

---

## 4. Telephone's ontology, distilled

**How this list was made.** Each line is read from the effect file's code and its `@param`
text, or from the declaration in `params.py` and the module it writes. It is not read from
the param's name. The full text of every tip is in the dump (`params.tips`). This is the
subset worth exposing to a language controller, grouped as a person names things.
Instance numbers are written `<n>`.

### 4.1 How it should relate to the planned node descriptions

There is no planned descriptions feature (§2.12). **This ontology should not be a file of
its own.** It is what D6's single source would export:

- the groups below as a `@family`-like word on each kind;
- the lines as the tips, which already exist for all but 13 params;
- the synonyms and confusable pairs as the two new fields.

One source serves the panel's tooltips, plan 91's clients and Telephone's training data.
This section is the seed for those fields.

### 4.2 What to expose, by what a person would call it

**Every effect** (`<effect>.<n>.*`, `fx.declare`):

- **on**: whether the pass runs; off, its input passes through.
- **mix**: wet/dry against its own input, 0 untouched, 1 full effect.
- **speed**: the rate of the effect's own clock, negative runs it backwards, the middle
  stops it. It is not the effect's strength.
- **blend**: how its output lands on its input. Mix replaces, add and screen brighten,
  multiply darkens.

**The shape** ("the shape", "the polytope", "the wireframe"; `shape.1.*`, `params._shape_look`,
`_shape_spin`, `_shape_place`):

- **form**: which of 110 shapes is drawn (tesseract, 600-cell, Klein bottle, Menger
  sponge…).
- **bright**: multiplies the shape's line and point brightness, 0.13× to 4×. It never
  reaches off.
- **speed**: how fast the whole shape spins.
- **rate.\<plane\>**: one plane's spin rate, negative reverses. The analyzer usually drives
  these.
- **plane.\<plane\>**: whether that plane turns at all.
- **rotate**: play or pause the spin.
- **depth4**: the 4D perspective. Low is extreme inside-out distortion, high flattens the
  4D shape towards its shadow.
- **scale**: the shape's size in the world.
- **position.x/y/z, orientation.x/y/z**: where it sits and how it is turned (not spun).
- **points, lines, faces**: which parts are drawn.
- **points_alpha, lines_alpha, faces_opacity**: their opacities. Opaque faces hide what is
  behind them and show the pattern as colour.
- **three_d**: freezes the 4D rotation so it turns as a rigid 3D body.
- **frac_dive**: dives into or climbs out of a fractal shape, in levels a second.

**The faces' pattern** (`pattern.1.*`, `patterns.INPUTS`, `MODES`):

- **mode**: which of 17 patterns fills the faces.
- **mix**: how much of the pattern shows on the faces.
- **The eight inputs** `mod.0`–`mod.7`, in order: SCALE (element size), GLOW (how brightly
  it burns), WARP (how far its lines bend), SPEED (how fast it moves), COLOUR (how much
  colour), SHARP (hard or soft edges), HUE (turns its palette round the wheel) and SPREAD
  (how differently each face plays).

**The camera** (`camera.<n>.*`):

- **distance**: nearer means stronger perspective and a bigger picture.
- **fov**: wider shows more, smaller.
- **yaw, pitch**: walk round or over the target.
- **target.x/y/z**: what it looks at.

**Copies** (`instances.<n>.*`):

- **count**: how many copies.
- **layout**: grid, hex, ring, cubic and lattices.
- **spacing**: how far apart.
- **motion, amplitude**: how the copies move.

**Colour:**

- **Hue turn** (`hueturn.<n>`):
  - **turn**: degrees the hues are rotated round the wheel, brightness kept;
  - **paint**: 0 turns the existing colours, 1 repaints by brightness in the turning hue
    (makes a white wireframe rainbow);
  - **sat**: 0 grey to 2 twice as vivid;
  - its **speed** keeps the hue cycling.
- **Palette** (`palette.<n>`, starts at mix 0):
  - **mode**: compress squeezes every colour into a slice of the HSV wheel; gradient maps
    brightness through a ramp of up to four colours;
  - **hue_from, hue_to**: the hue arc kept;
  - **hue_turn**: rotates the arc;
  - **sat_from/to, val_from/to**: where the least and most saturated, darkest and brightest
    land (below `from` inverts);
  - **a1–a4 hue, sat, val**: the ramp's colours, a1 darkest, a4 lightest. **"The darks" is
    `a1`, and only in gradient mode.**
- **Colour** (`colour.<n>`): a flat-colour generator.
  - **hue**: in turns, 0 red, 1/3 green, 2/3 blue;
  - **saturation, value**;
  - **spin**: turns the hue on its own.
- **Trip colour** (`tripcolour.<n>`): the green channel pumps with brightness on a slow
  sine, so white swings magenta to green.
  - **amount**;
  - **pulse**: the sine's rate.
- **Oil slick** (`oilslick.<n>`): thin-film rainbow tint.
  - **amount**: how strongly it tints;
  - **glow, halo**: the rainbow haze thrown off lit parts, and its reach in px;
  - **scale, bands, rings**: swirl size, rainbow repeats, bands round the centre;
  - **drift**: crawl speed;
  - **ground**: over black too.
- **Curve** (`curve.<n>`):
  - **shape**: + keeps only the brights (contrast), − lifts the darks;
  - **invert**.
- **Grain** (`grain.<n>`):
  - **amount**, **size**: film grain depth and coarseness;
  - **tone**: film-like (midtones only) vs flat noise;
  - **colour**;
  - **steps, dither**: posterise into a printed screen.

**Light and glow:**

- **Bloom** (`bloom.<n>`, adds): bright parts spill light into the dark around them.
  - **amount**: how much spill is added back;
  - **threshold**: how bright a pixel must be to spill;
  - **knee**: how gradually it comes in;
  - **radius**: how far, px;
  - **falloff**: veil (low) vs tight rim (high).
- **Glimmer** (`glimmer.<n>`, adds): four-point glints that flare on lit parts.
  - **amount**: brightness;
  - **density**: how many;
  - **size**;
  - **halo** (labelled Reach): how far from the light they appear;
  - **ground**: over black, a starfield.
- **Fractals** (`fractals.<n>`, screen): a glowing folded trig lattice out of the bright
  parts.
  - **amount**;
  - **cells**: lattice density;
  - **size**: swelling;
  - **halo**;
  - **ground**.
- **Edges** (`edges.<n>`): line art of brightness changes.
  - **threshold**: keeps only the sharper lines;
  - **glow**: a ring round each line;
  - **colour**: white, source, or by direction.
- **Plasma** (`plasma.<n>`, a generator under the scene).
  - **level**: brightness;
  - **scale**: wave size;
  - **fold**: ribbons to marbling;
  - **bands**: contour stripes.

**Distortion:**

- **Kaleidoscope** (`kaleido.<n>`):
  - **segments**: mirrored wedges;
  - **zoom**: below 1 each wedge sees more of the frame;
  - **swirl**: twist growing with the radius.
- **Trip warp** (`warp.<n>`): the frame swims, the rim more than the centre.
  - **amount**;
  - **scale**: heave vs fine ripple;
  - **drift**: how fast.
- **Acid** (`acid.<n>`): heaves and rolls more with distance from the centre.
  - **bend**: vertical heave;
  - **twist**: roll;
  - **reach**: how fast it builds outward;
  - **breathe**: zoom pulse.
- **Wave** (`wave.<n>`): one aimed waveform pushing pixels.
  - **amount**, **waves** (how many);
  - **along**: line, rings or spokes;
  - **push**: slide (shear) or squeeze;
  - **shape**: sine, triangle, square, saw or noise;
  - **steps**: slabs;
  - **angle**, **drift**, **split** (colour fringe), **cx/cy**.
- **Wobble** (`wobble.<n>`): heat-haze rows and columns.
  - **amount**, **freq**;
  - **swirl**: curls the ripples.
- **Shake** (`shake.<n>`): the camera on a speaker cabinet.
  - **amount**: the throw;
  - **rate**: shakes a second;
  - **motion**: buzz, circle, punch or jolt;
  - **hard**: sine vs snap;
  - **smear**: motion blur;
  - **split**: colour fringe.
- **Blocks** (`blocks.<n>`): a grid of cells, each moved by a number.
  - **action**: shift, zoom, stretch, turn, bulge or swap;
  - **rule**: how the number runs over the grid;
  - **amount**, **cell** (size), **group**, **drift**, **split**.
- **Displace** (`displace.<n>`): pixels pushed by a second picture or a field.
  - **amount**, **mode**, **angle**, **split**.
- **Zoom burst** (`zoomblur.<n>`): radial streaks from a centre. This is the only blur-like
  effect.
  - **amount**: how far the smear reaches;
  - **cx/cy**: the centre;
  - **glow**: brightening as it spreads.
- **Deconverge** (`deconverge.<n>`): red, green and blue split apart.
  - **amount** (px);
  - **radial**: widening to the rim.
- **Prism** (`prism.<n>`): a lens's spectrum smear.
  - **amount**;
  - **rim**: the same everywhere vs only the edge;
  - **tilt**: a straight split;
  - **fringe**: deepens the split colours.
- **Double vision** (`doublevision.<n>`): ghost copies on a slow circle.
  - **amount**: offset;
  - **ghost**: weight;
  - **copies**.
- **Grow** (`grow.<n>`): organic growth pushing pixels.
  - **grow**: how far along;
  - **mode**: what grows;
  - **amount**, **push**, **scale**, **flow**, **shade**.
- **Wave Table** (`wavetable.<n>`): stamps of the picture dragged along paths.
  - **pos**: how far along;
  - **mode**, **scale**, **density**, **length**, **brush**, **trail**, **flow**.

**Time and feedback:**

- **Fade** (`fade.<n>`):
  - **level**: how much of the picture stays. In a feedback loop it is the decay: higher
    is a longer tunnel or trail.
- **Delay** (`delay.<n>`):
  - **every, frames, hz**: how often it takes a picture, including on the tempo;
  - **depth**: how many it keeps, for a trail or read.
- **Trail** (`trail.<n>`):
  - **level**: the newest copy's strength;
  - **fade**: seconds for a copy to halve;
  - **lay**: over or add.
- **Read** (`read.<n>`):
  - **at**: how many frames back it shows.
- **Composite** (`composite.<n>`):
  - **under_alpha**: how opaque its under picture lies over the ground.

**Generators:**

- **Test card** (`testcard.<n>`): grid, circle, cross and colour bars.
- **Mandelbrot** (`mandel.<n>`). Expose only:
  - **zoom**;
  - **slice**: Mandelbrot to Julia;
  - **power**;
  - **pan_x, pan_y, dive**: drives, in view heights a second;
  - **cycle**: colour bands.

**Masks** (`matte.<n>`, `cut.<n>`, `segment.<n>`, `handmask.<n>`, `bodymask.<n>`, and a node's
black-is-clear knobs `<node>.key.*`). Expose their on and invert, amount and feather, and
leave the rest to the panel.

**Modulation:**

- **LFO** (`lfo.<n>`):
  - **shape**: the wave;
  - **sync**: Hz, or a bar division locked to the clock;
  - **rate**: Hz when free;
  - **depth**: how far it swings;
  - **phase**: offset in the cycle.
- **Macro** (`macro.<n>`): one knob that sets other params through its subscribers. It does
  nothing alone.
- **Envelope** (`env.<n>`): attack, decay, sustain, release in seconds or beats; `fire`.
- **Sequencer**: `seq.<lane>.<step>` on or off; `seq.swing`; `seq.span`.

### 4.3 Confusable pairs

| People say | Could mean | How they differ |
|---|---|---|
| "speed", "faster" | an effect's `speed` · `shape.1.speed` · `shape.1.rate.<P>` · an effect's `drift`, `rate`, `flow`, `pulse` · `pattern.1.mod.3` (SPEED) | An effect's `speed` scales its own clock, everything it animates. `drift`, `flow` and `rate` are one motion inside it. The shape's speed is its spin. |
| "brighter", "glow" | `shape.1.bright` · `bloom.amount` · `pattern.1.mod.1` (GLOW) · `glimmer.amount` · `plasma.level` · `colour.value` · `edges.glow` | The shape's lines, the spill around light, the faces' pattern, glints, a generator's level, a flat colour, line art's ring. |
| "bloom" | the Bloom effect · the face pattern mode `bloom` | The effect spills light. The pattern draws petals (the Bloom tip says so). |
| "bigger", "zoom" | `shape.1.scale` · `camera.<n>.distance`, `fov` · `kaleido.zoom` · `mandel.zoom` · `pattern.1.mod.0` (SCALE) · an effect's `scale` | The shape's size in the world, the camera, the kaleidoscope's fold, the fractal's depth, the pattern's element size, an effect's own pattern size. |
| "scale" | `shape.1.scale` · the **Scale** field effect (`scale.<n>.mul`) · every effect's `scale` knob | The Scale effect multiplies a field, and in the scene it feeds the hue turn. It does not resize anything. |
| "fade", "decay", "trails" | `fade.level` · `trail.fade` · `trail.level` · `delay.depth` · an effect's `mix` · `output.dim` · the crossfade | Fade's level is the feedback decay. Trail's fade is seconds per halving. Mix is wet and dry. The dim and the crossfade are the meta controller's. |
| "colour", "warmer", "hue" | `hueturn.turn` · `palette.hue_turn`, `hue_from/to` · `colour.hue`/`spin` · `pattern.1.mod.6` (HUE) · `tripcolour.amount` | Rotate every hue, constrain to an arc, a flat colour, the faces' palette, a pumping tint. |
| "saturation", "more vivid" | `hueturn.sat` · `palette.sat_from/to` · `colour.saturation` · `pattern.1.mod.4` (COLOUR) | Multiplies the result, remaps the range, a flat colour's, the pattern's colourfulness. |
| "split", "chromatic", "rainbow edges" | `deconverge` · `prism` · `split` on wave, blocks, displace and shake | Three hard channels, a lens's spectrum, a fringe riding one motion. |
| "shake", "wobble", "warp", "swim" | `shake` · `wobble` · `warp` · `acid` · `wave` | Whole-frame throw, heat-haze ripples, noise swimming harder at the rim, a heave growing from the centre, an aimed wave. |
| "blur" | `zoomblur` (radial only) · `shake.smear` · `bloom` (glow) | **There is no blur effect.** "Swap the blur for glow" has no blur to swap: ask. |
| "turn", "rotate" | `shape.1.orientation.*` · `shape.1.rate.<P>` · `camera.yaw` · `kaleido.swirl` · `hueturn.turn` | A pose, a spin, the camera, a twist, a hue. |
| bloom's knobs | `amount` · `threshold` · `knee` · `radius` · `falloff` | How much spill, what spills, how gradually, how far, what shape. Telephone's own example of a confusable family. |
| "amount" | every `amount` | Each is in its own unit: frame heights (warp, wave, shake), px (deconverge), a multiplier (bloom). Several are the zero-safe log taper, so 50% is far from half. |

### 4.4 What to keep out

- **Meta settings.** Every param whose part is `shared_meta` or `per_deck_meta`: the
  dump's 444 `meta` rows.
- **UI state.** `ui.*` and `edit.undo`/`redo`.
- **Aliases.** `band.ctl.*` and `band.sel.*`, flag `a`.
- **Non-modulatable patch internals.**
  - `grip.target`, `grip.clutch`, `grip.shape_clutch` (text lane addresses);
  - `pad.dial.*`;
  - `seq.<l>.env` (wiring);
  - `shape.1.phase.*` (runtime angles, not persisted);
  - `shape.1.frac_additive`.
- **Expert wiring blocks.** The field effects (line, rings, spokes, point, noise, octaves,
  cells, cellaction, waveform, combine, scale, tofield) should be readable and settable
  but never created by default. Their meaning is in what they feed, which the model can't
  see without the graph.
- **Show-safety risks.**
  - The frame-cost knobs (D13).
  - `dream.<n>.*`: it needs the worker, and its layer rebuilds the net.
  - Triggers with file side effects: `preset.save*`.
  - `shape.1.reset` and `frac_top`: allowed, but they jump the look, so ask first.
- **Media.** `channel.<c>.*` paths and transport: a language client has no business
  picking files.

---

## 5. The command language, revised against Hyperspace

### 5.1 Verbs

**Carried over:**

- **`get <node> [<group>]`**: reads base, norm, readout and owner.
- **`defaults <type>`**: reads the dump's fresh values for a kind.
- **`ask "<question>"`** and **`abort <reason>`**: unchanged.

**Changed:**

- **`set <param> <value>`**. The value is `NN%`, a number in the param's unit, a choice
  name, or `on`/`off` (D4). It may carry `if NN%`, the compare-and-set (D3).
- **`ramp <param> <value> over <n> seconds|beats|bars`**: the engine's glide (D7). No
  per-frame writes. Enums and toggles switch at the end.
- **`create <type> [on <src> to <dst>.<port>]`**: a cable, not a node pair (D15). The new
  node is `last`.
- **`link <src> to <dst>.<port>`, `unlink <src> from <dst>.<port>`**: ports named.
- **`delete <node>`**: an effect's chain closes over it (§2.3). The reply lists routes left
  dormant.

**Missing, and added:**

- **`replace <node> with <type>`**: D14.
- **`route <source> to <param> [push|position] <depth>% [replace]`** and **`unroute
  <param>`**. Sources are `lfo <n>`, `env <n>`, `macro <n>`, `band <analyzer> <i>`, and the
  hand, pad and OSC lanes the snapshot lists. `replace` is the only way onto an owned param.
- **`lfo [<n>] <shape> <sync> [depth NN%]`**: adds or sets an LFO voice (`Edit.add_voice`,
  `lfo.<n>.*`). The reply names its id.
- **`macro <n> to <value>`**: a `set` on `macro.<n>`.
- **`load <patch>`**: loads a library patch **off air** (`MetaController.row_load`).
- **`spawn <patch> [on <cable>]`**: a patch fragment (`patches.spawn`). A conflict is a
  refusal listing the conflict sheet's rows.
- **`select <node>`**: `Panel.select_graph_node`. It moves only what the panel shows.
- **`undo`**: the deck's stack, one step.
- **`cancel`**: ends running glides and drops queued commands.
- **Only behind the performer's switch** (D10):
  - **`crossfade to <deck|0–100%> over <n> seconds|bars`**: `MetaController.crossfade`,
    bars through the clock, capped at `output.xfade_s` (30 s);
  - **`copy on air`**;
  - **`tempo <bpm>`**, refused while linked to Rekordbox (§2.8).

**Not needed:**

- **`get` per param.** `get <node>` returns all of a node's params.
- **Explicit version stamps on each verb.** The batch carries the epoch, and `if` carries
  the base (D2, D3).

### 5.2 Fifteen worked examples on `kinetic-tunnel`

Each example gives the English, then the model's commands, then what changes. Values are
measured on the loaded scene with the engine's own setters (`Param.set_norm`) [M]. "Owned"
means a performer row owns the param (§1.2).

1. **"Slow the colour cycling right down."**
   ```text
   intent: hue turn's clock almost stopped
   set hueturn.1.speed 55%
   ```
   `hueturn.1.speed`: +0.10× → **+0.016×** (norm 0.684 → 0.55).

   The signed exponential taper: 50% is "stop", so "right down" is a few percent above it.

2. **"Eight wedges in the kaleidoscope."**
   ```text
   intent: kaleidoscope to 8 segments
   set kaleido.1.segments 8
   ```
   `kaleido.1.segments`: 2 → **8**. That is 43% in norm, which the model doesn't have to
   compute.

   **Owned** by `hand:left.y`, a position row gated by the left index pinch. The base is
   set. The reply: "hand left.y positions while hand:left.pinch.index; pinch to take it".

3. **"Make the tunnel longer."**
   ```text
   intent: more feedback: fade keeps more of each frame
   set fade.1.level 0.85
   ```
   `fade.1.level`: 0.70 → **0.85**.

   **Owned** by `hands:gap` (push +0.28). The reply: "hands gap pushes +0.28: the base is
   0.85, the hands ride on it". Pulling the hands apart still adds.

4. **"Flood it with colour."**
   ```text
   intent: repaint brightness in the turning hue
   set hueturn.1.paint 0.8
   ```
   `hueturn.1.paint`: 0.45 → **0.80**.

   **Owned** by `axis:RT` (push +0.75). The trigger still floods further.

5. **"Turn the colours a quarter way round."**
   ```text
   intent: hue turn +90°
   get hueturn.1
   ```
   The bridge returns `turn 0° (field-wired: line → … → scale.3 into turn)`.
   ```text
   set hueturn.1.turn 90
   ```
   `hueturn.1.turn`: 0° → **90°** (25%).

   A field is wired into this knob (`scale.3.slot.1 → hueturn.1.turn`), so the field's
   bands ride on top of the base (value + depth × field, `graph.WIRE_DEPTH`). The reply says
   so. The `get` first is what lets the model read that.

6. **"Brighter shape."**
   ```text
   intent: shape lines brighter
   set shape.1.bright 2.0
   ```
   `shape.1.bright`: 1.60× → **2.00×** (norm 0.736 → 0.80). The detent lands exactly
   (`tapers.T_BRIGHT`).

7. **"Spin slower, and push it further into 4D."**
   ```text
   intent: slower spin, deeper 4D
   set shape.1.speed 0.25; set shape.1.depth4 1.8
   ```
   - `shape.1.speed`: 0.350 → **0.250**.
   - `shape.1.depth4`: 2.60 → **1.80**. Lower depth is more 4D distortion
     (`tapers.T_DEPTH`).

   This is one batch and one undo step.

8. **"Warm this up."** (with `kaleido.1` selected)
   ```text
   intent: warmer colour on the selected node
   ask "The kaleidoscope has no colour of its own. Warm the hue turn (hueturn.1) towards red and orange, or add a Palette after it?"
   ```
   Nothing changes. The ontology says kaleido has no colour param. Guessing hueturn would
   act on a node the performer didn't select.

9. **"Add a glow."**
   ```text
   intent: bloom on the final picture
   create bloom on composite.1 to output.all.image
   ```
   - The graph gets `composite.1 → bloom.1.slot.1.image` and `bloom.1.slot.1 →
     output.all.image`.
   - `bloom.1.*` are declared at their defaults (amount 0.8, threshold 0.4, radius 20 px)
     and `bloom.1.on` is switched on (`Edit.insert_effect`).

   One undo step. `composite.1` also feeds `delay.1.image`, so the glow stays out of the
   feedback loop. Naming the cable is what says so (D15).

10. **"Swap the kaleidoscope for a zoom burst."**
    ```text
    intent: replace kaleidoscope with zoom burst in the loop
    replace kaleido.1 with zoomblur
    ```
    - `zoomblur.1` is spliced `delay.1 → zoomblur.1.slot.1.image → hueturn.1.slot.1.image`,
      and `kaleido.1` goes.
    - The routes `hands:twist → kaleido.1.swirl`, `hand:right.y → kaleido.1.zoom` and
      `hand:left.y → kaleido.1.segments` have no same-named knob on zoomblur, so they go
      dormant and are listed.

    Today this is `create zoomblur on delay.1 to kaleido.1.image; delete kaleido.1`, two
    landings in one batch (D14).

11. **"Swap the blur for glow."**
    ```text
    intent: replace a blur with a glow
    ask "There's no blur in this look. Add a bloom (glow) on the output, or turn the kaleidoscope's swirl down?"
    ```
    Nothing changes. There is no blur effect (§4.3).

12. **"Pulse the brightness on every beat."**
    ```text
    intent: LFO on the quarter note into shape brightness
    lfo sine 1/4 depth 60%; route lfo 1 to shape.1.bright push 30%
    ```
    - `lfo.1` is added, with `lfo.1.shape` sine, `lfo.1.sync` 1/4 and `lfo.1.depth` 0.6.
    - A route `lfo:0 → shape.1.bright` push 0.3 is added.

    One undo step. `shape.1.bright` has no owner, so no `replace` is needed. The beat is the
    clock's, which follows Rekordbox when linked.

13. **"Breathe the swirl slowly."**
    ```text
    intent: slow LFO on kaleidoscope swirl
    ask "Both hands' twist drives the swirl now. Replace it with a slow LFO, or keep the hands?"
    ```
    Nothing changes. `kaleido.1.swirl` is owned by `hands:twist`. `route … replace` is the
    only way onto it, and taking a performer's param is the performer's call.

14. **"Fade the output out over 16 bars."**
    ```text
    intent: fade to black over 16 bars
    abort "Fading the output is the meta controller's (output.dim, the crossfade); turn on 'transport' for Telephone to allow it"
    ```
    Nothing changes under D10's default. With the switch on, it becomes `crossfade to
    black over 16 bars` (deck 2 empty) or a dim glide on `output.dim`. 16 bars at 120 BPM
    in 4/4 is 32 s, past `output.xfade_s`'s 30 s, so the crossfade form is refused in words
    and the dim form is the one that works. That is an open question (§7).

15. **"Load the comet on the other deck and bring it in over 8 bars."**
    ```text
    intent: kinetic-comet off air, crossfade in over 8 bars
    load kinetic-comet; crossfade to other over 8 bars
    ```
    - `kinetic-comet` loads into the deck off air.
    - `output.xfade` then glides over 8 bars, 16 s at 120 BPM (`tempo.bpm` reads 120 in a
      fresh home [M]).

    The crossfade needs the transport switch. The load alone does not.

---

## 6. Inputs for Telephone's experiments

### 6.1 What the mock engine must mirror

- **The surface.**
  - [`patch-surface.json`](assets/103-telephone/patch-surface.json): every performance param
    with kind, range, steps, taper (sampled), choices, default, readout and tip.
  - The `meta` rows are the keep-out list.
  - The graph section gives node kinds, ports, makes and takes, pins, refusal templates and
    hover lines.
- **The rules to mirror, as the engine has them.**
  - `set_norm` snaps to the nearest detent (`round(u · steps)`), and `set_value`
    clamps, wraps and snaps.
  - An enum is set by its choice.
  - A param with an owner takes the base and reports the owner.
  - An effect delete closes its chain.
  - An add takes the lowest free effect number, or one past the highest of other kinds.
  - A wire that breaks the type table or makes a loop with no delay is refused in the
    template's words.
  - A meta param is refused.
- **The replies.** `said`, `{code, words}` refusals, `Edit.added` as `last`, and the epoch.

### 6.2 The scene

- [`scene-kinetic-tunnel.json`](assets/103-telephone/scene-kinetic-tunnel.json) is the
  resolved state of `loadable/kinetic/kinetic-tunnel.json`: the graph section, eleven
  routes, and 329 performance values with base, norm, readout and owner. A mock engine
  starts from it.
- For Telephone's palette examples, add a Palette to the tunnel in the mock:
  `create palette on hueturn.1 to fade.1.image`, then `set palette.1.mode gradient; set
  palette.1.mix 1`. No library patch has one.
- More scenes come from the same command:
  - `loadable/kinect/kinect-mirror.json`: 16 nodes, 34 wires, the largest graph in the
    library;
  - `loadable/kinetic/kinetic-clay.json`: masks and a trail;
  - the `distort/` set: one distortion each.

### 6.3 Measuring Hyperspace's GPU time and frame drops today

**What exists** (§2.13):

- per-node GPU medians on SYSTEM (`Panel.gpu_lines`) and on GRAPH's **gpu cost** chip,
  whose head line totals the timed nodes;
- FPS on the footer;
- stalls in `<home>/stall.log`.

**What doesn't exist:**

- a whole-frame GPU time;
- a frame-time log;
- a dropped-frame count.

**For the host-headroom experiment, without code changes:**

- **Hyperspace's own numbers.** Run the scene, light gpu cost, and photograph the head
  line and SYSTEM every minute.
- **The GPU's busy fraction and memory bandwidth**, from macOS: Activity Monitor's GPU
  History, `sudo powermetrics --samplers gpu_power,bandwidth` (bandwidth on Apple silicon
  only), or Instruments' Metal System Trace [I: not checked on this Mac].
- **Audio dropouts**: Rekordbox's and FL Studio's own counters.

**With a small Hyperspace change** (S, recommended before the experiment):

- an env var that logs each frame's wall time, `sum(gpu_ms)` and the count of frames over
  1/60 s to a CSV in the home;
- the same numbers on SYSTEM.

That gives the percentiles a headroom claim needs. It would be a DEBT-free addition beside
`HYPERSPACE_FRAMES` in `app.main`.

### 6.4 Tools that could drive a heavy, repeatable scene

- **`tools/app_driver.py`** runs the real app with a scripted mouse and keys and writes
  frames. Pattern a script on `tools/drive_gpu_cost.py`, which loads a show, lights the gpu
  cost chip and toggles Bloom. It needs a window (the Mac, or Xvfb).
- **`HYPERSPACE_FRAMES=n`** closes the app after n frames, for fixed-length runs.
- **`tools/mandel_bench.py`** (8 ms and 16 ms budgets) and **`tools/fractal_bench.py`**
  time GPU passes with timer queries offscreen on the Mac, with `--json`.
  **`tools/pattern_cost.py`** times the face patterns.
- **`tools/golden_frames.py`** draws fixture looks at a pinned clock. It is repeatable but
  untimed.
- **Heavy scenes.**
  - `kinect-mirror` for graph size.
  - `kinetic-tunnel` with `shape.1.form` set to `4D Vicsek cross` and the faces on.
    DECISION-REGISTER row 884 measured about 21 ms for field-wave-slow's scene node sorted
    (a 4D Vicsek cross) against about 8 ms additive.
  - `field-wave-slow`, the owner's scene from plan 91's UI-cost figure, **is not in the
    repository** (it appears only in comments and the register). Ask the owner for it.

---

## 7. Open questions for the owner

1. **Transport for a language client.** May Telephone ever touch the crossfade, the dim or
   tempo (D10)? If yes: behind a switch on the panel, per session, or per command with a
   confirm?
2. **Which deck.** The panel's deck (my D12), or always off air with a crossfade to take it?
3. **Owned params.** Is "write the base, say who owns it" right (D3)? Or should a language
   command pause the performer for the length of a ramp?
4. **Words in the effect files.** Do `@words` and `@confuse` belong in the shader headers,
   or would you rather keep the headers lean and put descriptions in a side file per
   effect?
5. **Frame-cost knobs.** Refuse them, or cap them (D13)? Who sets the caps?
6. **`replace`.** Should the moved routes follow by key name (D14), or always be reported
   and left for the performer?
7. **The ramp's undo.** One step for the whole glide (my D7), or one step at the start only?
8. **Fading over 16 bars** is past the crossfade's 30 s ceiling at most tempos. Raise
   `output.xfade_s`'s range, or let a dim glide do it?
9. **`field-wave-slow`.** Where is it, and may it be added to the library as the profiling
   scene?
10. **The first live slice's transport** (plan 91, question 6). Is a loopback TCP or
    WebSocket with a token file (the VST plugin's R7) acceptable for both clients?
11. **Telephone's status display.** Should Hyperspace also show the intent line (for
    example as a toast through `lib.say`) so the room operator sees what the controller
    did?
12. **The two other sessions** plan 91 names ("Hyperspace architecture exploration", "Scope
    a Hyperspace VST plugin"). Their findings were not available here. Do they change D1
    or D9?
