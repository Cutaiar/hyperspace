# Plan 104 P1.9: the page migrations, one brief per page

Each brief below is one session's work and one PR. They follow plan 104's
order (§4, P1.9): the near-clean modules first, then the widgets in
`ui.Panel`, then the other pages by size, then `ui_loadable`, `ui_routing`,
`ui_desk`, `ui_pad`, `ui_surface`, and GRAPH last. Paths are relative to
`hyperspace-python/`. Counts are `tools/panel_reach.py`'s ratchet at the
pilot's commit: **reaches** are a module's direct sites into the engine that
are not constants or types.

Briefs in the same group can run in parallel sessions: each lowers its own
module's line in `tools/panel_reach_baseline.json`, written one module per
line so they merge.

---

## 0. For every brief

**Start from.** `main` with these merged: P1.1 (#681), P1.2 (#682), P1.3 (#684),
P1.4 (#686), P1.6 (#688), P1.8 (#687) and the pilot page, the panel's client
and `ui_palette` (#689). If one is still open, branch from the pilot's branch,
`claude/surface-p1-9-pilot`, and say so in the PR.

**Read first.** The root `CLAUDE.md` and `REVIEW.md`. In ARCHITECTURE, the
**Control API** row and the **Panel** row. In DECISIONS, "The control API".
DEBT `panel-reach-ratchet`. Then the pilot: `hyperspace/ui_client.py` and the
`ui_palette` diff, which is the pattern.

**The pattern.** A page reaches the engine only through the panel's client,
`ui_client.of(panel)`, a `PanelClient`:

- **Read** a value with `client.base(pid)`, the base in its own units, or
  `client.entry(pid)` (`norm`, `value`, `eff`, `owned`, `learning`, `text`).
  Never read `panel.reg[pid]` for a value.
- **Write** with `client.send(Command(...), label=...)` for a click, and
  `client.drag(key, Command(...), label=...)` for anything held: knobs,
  sliders, pads, scrolls. A drag is one undo step. Never call `Param.set*`
  and never call `undo.push` or `undo.by_hand` from the page: the command
  carries its own step.
- **Verbs that exist**: `set` (by `norm`, `value`, `choice` or `on`, with an
  `if` guard), `nudge`, `press`, `ramp`, `cancel`, `undo` and `redo` with a
  named `stack`, `wire`, `unwire` and `drop`. Plus `Surface.snapshot`,
  `describe`, `events` and the fast feed.
- **A verb that does not exist** (a library op, a device op, a table door, a
  Learn arm, a picture): add it to `hyperspace/surface/` in the same PR, with
  tests in `tests/surface/`. Land it through the engine's own door (the
  table's `add`, `bind`, `enable` and `replace_owner`; `Library`'s verbs;
  `Learn.arm`), never by writing into an engine object. Refuse it in the
  engine's words, take `dry`, and put it under the role allowlist in
  `surface/clients.py` (most new verbs are `panel`-only). If the verb opens a
  question (Replace/Keep, a conflict sheet, a removal sheet), it waits for
  P1.7: leave that write as it is and say so.
- **Static reads stay.** Constants, enums, types and pure word functions
  (`params.Kind`, `graph.NODE_KINDS`, `groupwords`) are not counted.

**Done when.**

- The module's count is lower, `.venv/bin/python tools/panel_reach.py
  baseline` has locked it in, and the baseline is committed. Never raise it.
- The page's own tests pass before and after (`tests/panel/…`), with the
  rig's client (`tests/support/ui_shell.build_rig` makes one).
- These pass: the fast tier, `ruff`, the type ratchet
  (`pytest --all tests/contracts/test_type_ratchet.py::test_no_new_complaint_in_the_app`),
  `python3 tools/prose_audit.py check` and `tests/contracts/test_panel_reach.py`
  (`--all`).
- `/code-review` has run and its findings are fixed. The PR is a draft until
  then.
- ARCHITECTURE's Panel row names the page as on the client, and its .html
  follows if the map changes.

**Must not change** (plan 104 §5): show safety, the frame budget and 60 fps
for recording, hot reload, the golden frames, WYSIWYG graphs, one performer
per param, base against offset, and undo reaching single edits (a drag is one
step, a click is one step). Run `tests/undo/` and `tools/undo_demo.py` when a
page's writes change.

---

## 1. The near-clean modules

These are already at zero and need no brief: `ui_kit`, `ui_knobs`,
`ui_menu`, `ui_pad_nvg`, `ui_dial`, `ui_diagram`, `ui_switcher`.

### 1.1 `ui_lfo` (1 reach)
Reads `clock.bpm` to show an LFO's period. Read `tempo.bpm` with
`client.base("tempo.bpm")` instead. **Done:** 0.

### 1.2 `ui_palette`, the rest (2)
The pilot moved its values and writes. Two reaches are left.
- `_param` hands `Param` objects to `panel._tip`, `_ctx` and `_learn_frame`.
  These go with §2.
- `pinch.natural()` is the trackpad's scroll direction. It is panel input,
  so propose (in the PR, for the owner) counting `pinch` as a panel library
  in `tools/panel_reach.py` (`LIBS`). That is a measure change, so bump
  `RATCHET_SCHEMA`.
**Done:** 0 after §2.

### 1.3 `ui_pad_lab` (3)
Reads `gamepad.HATS` and `nintendo.player_leds()`, a pad model's static
layout. Check whether they are pure. If so, move them into a leaf the panel
may import (no engine import), or have them classed static. **Done:** 0.

### 1.4 `ui_knob_lab` (4)
Reads `panel.reg` for a label and writes `p.set()`. Write through
`client.send(Command("set", pid, {...}))`; take the label from
`Surface.describe` (fetch once and keep it on the client). **Done:** 0.

### 1.5 `ui_pane` (6)
- `library._read_json`, `_json_text` and `_write_text` keep the pane's own
  settings file. That is panel state: move it into a panel module, or a
  panel-side helper with no engine import.
- `panel.reg["ui.page"].set(k)` is navigation. P1.13 makes navigation the
  panel's own state, so leave this site for P1.13 unless P1.13 has merged.
- `undo.by_hand` goes once the page writes by commands.
**Done:** 0 or 1, the `ui.page` site waiting on P1.13.

### 1.6 `ui_effect_picker` (9)
All its reaches are `previews` (`pv.PREVIEW_W`, `families()`, `matches()`,
the thumbnails' rects). It needs pictures by name (plan 104 §3.7: a texture
handle from `picture(kind, id)`). Add a `Surface.picture(by, kind, id)` that
returns the in-process texture handle, which the shared GL context makes
drawable. Add `describe`-style reads for the families and the search. Keep
the sizes static. **Done:** 0.

### 1.7 `ui_strip` (13)
The library's strip: current patch, previous and next, overwrite, reset, and
the default name. It needs library verbs, each `panel`-only, through
`Library`'s own calls, one undo step where the library has one:
- `load` (by name, off air by default per 103 D12);
- `save`, `save_as` and `reset`;
- `step` (the playlist's previous and next);
- the snapshot's `patch` and a `library` read (kinds, current, the default
  name).
**Done:** 0.

## 2. The widgets in `ui.Panel` (part of `ui`, 541)

`_slider`, `_combo`, `_check`, `_mod_dot`, `_learn_frame`, `_tip`, `_ctx` and
`_fader` (with `ui_fields`' `field`, `choice`, `inline_fader`,
`_write_norm` and `_held`, 78). Every page draws params through these, so
this one PR moves most of the count.
- **Reads.** A widget takes a param id. It reads its value and marks from
  `client.entry(pid)`, and its label, tip, range, choices and kind from the
  descriptions (`Surface.describe`, fetched once per build and again on a
  `graph` event, kept on the client as `client.describe(pid)`).
- **Writes.** A slider or a knob is a `client.drag`, and a combo or a check
  is a `client.send`.
- **Modulation dot and ghost.** Use `entry["eff"]` against `entry["norm"]`,
  and `entry["owned"]` for the owner.
- **The learn frame.** Use `entry["learning"]`. Arming is a new `learn` verb:
  `arm(pid, want)`, `disarm`, `unbind`, all `panel`-only, through
  `Learn.arm` and the table's doors. Replace/Keep waits for P1.7.
- `_real` (aliases) resolves in the engine. Make `describe` say an alias's
  target, and write the target.
- Measure the panel's frame on the owner's Mac before and after
  (`tools/drive_gpu_cost.py`). The fast feed costs about 3 µs per id per
  frame in this container.
**Done:** `ui_fields` 0, `ui` lower by the widgets' sites, every page's tests
green.

## 3. The other pages, smallest first

Each brief: replace reads with `client.entry` / `base`, writes with
`send` / `drag`, and add the verbs named.

### 3.1 `ui_instances` (7)
Param reads, and `field.is_3d()`, a pure question on a value: compute it
from the mirror's value, or make `field.is_3d` a leaf function the panel may
call.

### 3.2 `ui_camera` (11)
Param reads, and `view.orbit_pose` for the orbit's handle. Have the camera
node's pose come by the fast feed, or compute it panel-side from the mirror's
values (it is a pure function of them).

### 3.3 `ui_spectrogram` (12)
Lanes and meters (`centre_q`, `edges`) and a hand-written `undo.by_hand`.
Extend the fast feed to lanes and stats, as plan 104 §3.1 says (ids like
`lane@<id>:<i>`, `stats.gpu_ms`), latest-wins. Write the drags with
`client.drag`.

### 3.4 `ui_playlist` (14)
Playlist and library writes (`Playlist().save`, `install.play_at_launch`).
Add playlist verbs (`panel`-only): `save`, `play`, `stop`, `step`,
`play_at_launch`.

### 3.5 `ui_shape` (17)
Graph reads of `fractal.spec_of`, `SHAPES` and `geom()`. Most are static
tables: check `_refine` classes them, or move the tables to a leaf. The
param reads go to the mirror.

### 3.6 `ui_pad_views` (23)
A pad model's layout and glyphs (`models`, `gesture`, `nintendo`). These
are static per model: a leaf or `describe`. The table read
(`axis_map_of`) is a `routes` read from the snapshot.

### 3.7 `ui_analyzers` (26, 2 undo)
An analyzer's controls and lanes (`panel.audio`, `panel.control`). Its params
go through the mirror and commands, and its meters through §3.3's lane feed.
Its two `undo.push` calls become commands. Band add and remove are device
verbs with the device stack (`push_device`): add `analyzer` verbs, `panel`
only.

### 3.8 `ui_browse` (33)
The patches' file explorer: library reads and the deck off air. Add a
`library` read (folders, items, current) and the verbs of §1.7. File dialogs
stay panel-side (plan 104 §3.9, P3.5).

### 3.9 `ui_feel` (36)
`motion`'s curves and settle times are pure functions: a leaf the panel may
import. The values go through the mirror.

### 3.10 `ui_interface` (36)
An audio interface's channel names and taps (`interface_map`). The
validations are pure and can be a leaf. The writes are device verbs
(`rename_channel`, `retap`), `panel`-only, through `DeviceList`'s edits.

### 3.11 `ui_kinect` (37)
`KinectDevice.request` and the crop quads (`graphview.set_cloud_crop`).
Add `device` verbs (`request`) and a `crop` graph verb through the edit
layer, with a dry run.

### 3.12 `ui_pattern` (51, 1 undo)
The faces pattern: params, table rows, learn and the renderer's swatches.
Rows go through the table verbs (`route`, `unroute`, `enable`) added here,
`panel`-only, through `Bindings`' doors. The swatches are pictures by name
(§1.6). Learn is as §2.

### 3.13 `ui_tempo` (51)
`tempo.*` params go to the mirror and commands; tap and trigger are `press`.
The Link state's words (`clock.link.words()`) are a new `tempo` read,
through the snapshot or the fast feed.

### 3.14 `ui_fx` (57)
Graph reads (`wire_node_kind`, `effect_of`, `slot_name`, ports) and learn.
Most of the graph reads are pure word functions over a section: take them
from the snapshot's `graph` and the descriptions. Slot verbs (`add_slot`,
`drop` of a slot) go through the edit layer.

### 3.15 `ui_displays` (60)
The displays' rows and windows (`run.store.set`, `window_on`). Add
`display` verbs (`panel`-only) through `DisplayList`'s edits. The windows'
state is a `displays` read.

### 3.16 `hands/panel.py` (64)
The hands' page: params, devices, rows. Params go through the mirror and
commands, the hands' device state through a device read, and rows as §3.12.

### 3.17 `ui_seq` (66, 2 undo)
The sequencer's steps and lanes (`panel.seq`, `panel.envs`). Each step's
toggle and each lane's binding are commands (the step params exist; add a
`bind_lane` table verb). Its `undo.push` calls go.

### 3.18 `ui_players` (75)
Who holds what (`panel.meta`, the players' duties, the device models). Add
`player` verbs (`move_player`, `register`) through `MetaController`'s own,
`panel`-only, on the meta stack.

### 3.19 `ui_media` (85, 2 undo)
Media channels, bins, the folder and the pictures. Pictures by name (§1.6).
Add media verbs (`bin_add`, `bin_remove`, `transport`) through
`Channels`' doors. The folder is a `media` read.

## 4. The large pages

### 4.1 `ui_loadable` (104)
The loadable patches' page: list, load, save, rename, trash, folders. Add the
library verbs of §1.7 plus `rename`, `trash`, `restore` and `move`
(`panel`-only). They are not undoable (ARCHITECTURE §3.10), so they are
refused to every other role. Spawning a patch waits for P1.7, because it
opens the conflict sheet.

### 4.2 `ui_routing` (432, 6 undo)
ROUTING: the table's rows, macros, modifiers and LFO voices. Every edit goes
through the table's own doors (`Bindings.add`, `bind`, `enable`,
`replace_owner`, `move_route`, `remove`, `add_modifier`,
`set_modifier_input`, `remove_modifier`) as `table` verbs, `panel`-only, one
undo step each. Plan 104 §3.1 names `table.macros.setdefault` and
`macros_serial += 1` as the counter-example to remove. Replace/Keep and the
pair ask are questions (P1.7): this brief waits for P1.7.

### 4.3 `ui_desk` (245)
The desk diagram: the table's layers and serials, device state, learn and
picks. The layer and page reads come from the snapshot's routes and an
event; `table.layer`'s flips are a `layer` verb. Learn's picks are `learn`
verbs (§2). The desk's LEDs and rings stay the MIDI adapter's.

### 4.4 `ui_pad` (200)
The pad diagram: `table.node_rows()`, `gamepad.layout_for()`, rows and
params. Rows come from the snapshot's routes, and layouts are static (§3.6).
Node mode's rows need the selection published (P1.10), so this waits for
P1.10.

### 4.5 `ui_surface` (429)
Projection surfaces: corner pins, mesh warp and slices, dragged at 60 Hz
(DEBT `surface-undo`: today no undo step). Add `surface` verbs through
`SurfaceList`'s edits, each a `client.drag` gesture, so a drag becomes one
undo step on the meta stack. That fixes `surface-undo`: delete its DEBT entry
in the same PR. Measure that a 60 Hz drag costs one write a frame.

### 4.6 GRAPH, `ui_graph` (1,235, 5 undo)
Last, in several PRs. Plan 104 §6.2: `ui_graph`'s decision logic moves into
`graphview` (the edit layer):
- `onto_plan`, `put_onto`, `render_edit`, `group_edit`, `_act`;
- the spawn's conflict sheet and the removal sheet, which are P1.7's
  questions.

Then each canvas action is an edit-layer verb sent as a command. Node
positions are panel-local (P1.11). The thumbnails, the backdrop and the ON
AIR inset are pictures by name (§1.6). The selection is a command (P1.10).
Split this into one PR per kind of action: cables, nodes, groups, the
picker, the side pane.

## 5. Last

When every count is zero, the ratchet becomes an import wall
(`tests/panel/test_import_walls.py`): no panel module imports an engine
module but `surface` and the named leaves. Delete DEBT `panel-reach-ratchet`
in that PR.
