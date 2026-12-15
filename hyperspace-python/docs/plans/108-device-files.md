# Plan 108 — one file per device, in layers

**A design, not a build** (2026-12-15). Asked for: a better way to manage
devices and their integrations than one `devices.json` in the Google Drive
library. The direction from the discussion: change the granularity first (one
standard document per device, as patches already are one per patch), and let
the repository and the library each hold device documents, read as layers.

The facts in §1 come from a read of the code at `ac71ef0`. Check each against
the code before relying on it; where they disagree, the code is right.

## 1. What is there now

- **One list, one file.** `<library>/devices.json`, schema `devices/1`:
  `{"schema": "devices/1", "devices": [ {entry}, … ]}` (`devicelist._parse`,
  `_text`). An entry is `{"role", "kind", "enabled"?, …the kind's own keys}`;
  the kind's keys and defaults are `config._kind_defaults` (`MIDI_OUT`, `NDI`,
  `AUDIO_IN`, `ANALYZER`, the hands' `DEFAULTS`, the `DEVICE_TABLES` sections),
  checked by `config._device` / `_pad_keys`.
- **Kinds in use:** `midi`, `midi-out`, `gamepad`, `hands`, `bridge`,
  `audio-in`, `analyzer`, `trigger`, `ndi`, `syphon`, `camera`, `kinect`,
  `cloud`.
- **The app writes it while running:** an adopt from the player board's tray
  (`DeviceList.adopt`), `update` of `EDITABLE` fields, `remove` /
  `remove_many`, the interface pane's analyzer mapping, and a group spawn
  landing its `audio-in` / `analyzer` members (`patches.device_plan`,
  `graphview.land_spawn_devices`).
- **Per-Mac files beside it, in `<home>`:** `devices.here.json` (on or off),
  `devices.last.json` (the list as this Mac last saw it, with adopts still
  unwritten), `players.json` (who holds what).
- **Drive handling in `devicelist.py`:** read–merge–write on every write
  (`_cycle`, `_union`, `_edited`), adopts and edits held for `HOLD_S` (600 s)
  and put back over an older copy, at most `EDIT_FIGHTS` times; a worker so a
  stalled File Provider never reaches the frame thread; `LAUNCH_S`; an
  unreadable list never written over. DEBT `device-list-edit-lost-without-library`
  is a gap in this machinery.
- **List order carries meaning.** `primaries_of` (`devices.py:2046`): the
  first *enabled* entry of a repeatable kind, in list order, is the one whose
  rows are unqualified. `midi_roles`: the desk matching the bindings' profile
  first, then the rest *in list order*. `qualifiers_of` walks list order. This
  is why a new entry goes at the end.
- **An analyzer with no source waits.** `devices.py:1871`: "waiting for
  <source>". A partly synced set of devices is already survivable.

## 2. The device document

One file per device. **The file name is the role**: `<role>.json`. A role
is already restricted to a name without `:` or `@` (`devicelist.slug`), so it
is always a safe file name.

```json
{
  "schema": "hyperspace.device/1",
  "role": "apc40",
  "kind": "midi",
  "order": 20,
  "at": 1765800000.25,
  "enabled": true,
  "profile": "apc40"
}
```

| key | meaning |
|---|---|
| `schema` | `hyperspace.device/1`. A newer schema is refused and never written over (as `_BAD` today). |
| `role` | Must equal the file name without `.json`. A mismatch is refused in words. |
| `kind` | As today. An unknown kind loads as `UnknownDevice` and its file is never rewritten. |
| `order` | **New.** A number. It replaces list position: devices are sorted by `(order, role)` before `primaries_of`, `midi_roles` and `qualifiers_of` see them. Numbers are sparse (steps of 10), so placing a device between two others rewrites only that device's file. |
| `at` | **New.** When this document was last written (epoch seconds). Between two copies of one role in the *same* layer, the later `at` wins. See §4. |
| `enabled` | What a Mac that has never said goes by, as today. Each Mac's own on/off stays in `devices.here.json`. |
| `removed` | **New, optional.** `true` makes a tombstone: the role is listed as removed, hides the same role in lower layers, and is never given out again. A tombstone carries only `schema`, `role`, `removed`, `at`. |
| the kind's keys | **Flat, exactly today's entry keys** (`profile`, `port`, `controller`, `joystick`, `light`, `player`, `device`, `channels`, `rate`, `source`, `taps`, `name`, `carries`, `calibration`, `tape`, …). They are checked by the same `config._device` per kind. |

The kind's keys stay flat rather than nested under a `"config"` key, so an
entry today and a document's body are the same dict. The migration and every
`entry`-reading call site then don't change.

**Examples** (illustrative values):

```json
{"schema": "hyperspace.device/1", "role": "xbox-2", "kind": "gamepad", "order": 40,
 "at": 1765800000.0, "controller": "xbox"}

{"schema": "hyperspace.device/1", "role": "scarlett", "kind": "audio-in", "order": 60,
 "at": 1765800000.0, "device": "Scarlett 18i20 USB", "channels": 18, "rate": 48000}

{"schema": "hyperspace.device/1", "role": "kick", "kind": "analyzer", "order": 61,
 "at": 1765800000.0, "source": "scarlett", "taps": [[1, 1.0]], "name": "Kick"}

{"schema": "hyperspace.device/1", "role": "leap", "removed": true, "at": 1765800000.0}
```

## 3. Layers

Three folders hold the same document type. They are read in this order, and
**a role found in a later layer replaces the whole document from an earlier
one** (no field-by-field merge: what you see in one file is what runs).

| # | layer | where | who writes it | sync |
|---|---|---|---|---|
| 1 | **rig** | the repository: `hyperspace-python/rig/devices/` | people and agents, by PR | git |
| 2 | **library** | `<library>/devices/` | the app (adopt, edit, remove, spawn) | Google Drive, per file |
| 3 | **this Mac** | `<home>/devices/` | the app, only while the library is not there | none |

- **The rig is read-only to the app.** It is the gear the rig is known to
  have, reviewed and checked in CI (§5). The app never writes the checkout.
- **Every app write goes to the library layer.** Editing a rig device copies
  it into the library layer with the change (copy on write). Removing a rig
  device writes a tombstone in the library layer.
- **The library is not there:** writes go to this Mac's layer, and the show
  runs on rig + this Mac + `devices.last.json`'s snapshot of the library
  layer. When the library returns, each file in this Mac's layer moves into
  the library layer (by `at` against any copy there) and is deleted here.
  This closes DEBT `device-list-edit-lost-without-library`: a pending edit is
  a file on disk, not a field in memory.
- **The resolved list** is all layers, by role, the last layer's document
  winning, tombstones dropped, sorted by `(order, role)`. That list is what
  `DeviceRegistry.relist` gets, in the same shape as today.
- **A new role** (`free_role`) avoids every role in every layer, tombstones
  included, plus `players.NAMES` and `config.DAW_ROLE`. Roles are still never
  reused.
- **`order` for a new device** is the largest `order` in the resolved list
  plus 10, so it goes at the end, as today.

**Promoting** a library device into the rig is a tool, not an app button:
`tools/devices.py status` lists library documents that add to or replace a rig
document (and tombstones of rig roles). `tools/devices.py promote <role>…`
moves each into `rig/devices/` in the checkout, ready to commit. A promoted
tombstone deletes the rig file and leaves the tombstone in the rig, so the
role stays reserved. Once the commit is pulled on both Macs, `promote --clean`
deletes the library copies that match the rig. The SYSTEM page shows a line
such as "3 devices not in the rig".

## 4. Sync, per file

What replaces `HOLD_S`, `EDIT_FIGHTS`, `_union` and `_edited`:

- **A write is one whole file** (`sharedfile.put`, temp then rename), with a
  new `at`.
- **Last writer by `at` wins, per role.** If Drive lands an older copy of a
  file we wrote, the worker sees an `at` lower than the one it last wrote for
  that role and writes ours back. This is the hold, kept per file and keyed
  on `at` rather than on a timer. Two Macs editing one role is then
  last-writer-wins, and differing clocks can only change *which* edit wins.
  `displays.json` already takes "the later of each row" this way.
- **Removal is always a tombstone, never a delete.** A delete can be undone by
  an older copy that Drive brings back; a tombstone with a newer `at` cannot.
- **Two Macs adopting one role at once.** Drive keeps both as `xbox-2.json`
  and `xbox-2 (1).json` (conflict copy). The loader recognises the conflict
  name pattern (`library`'s conflict copy listing already does this for
  patches). If the two documents are the same controller (`_same`), it keeps
  the later `at` and deletes the copy. If not, the conflict copy's device is
  re-adopted under a free role and the copy is deleted. In both cases the
  board says so.
- **A spawn or `remove_many` is several files** and can land partly on the
  other Mac. An analyzer whose `source` hasn't arrived already waits
  ("waiting for <source>"). A missing role is already a row that waits. No new
  mechanism is needed.
- **What stays:** the worker (the library layer is still on File Provider),
  stat-based change detection (now a folder listing plus per-file
  stat), `LAUNCH_S`, `STALL_S` and its words, `devices.last.json` as the
  snapshot of the library layer. The rig layer is read on the main thread at
  launch and on relist: it is local disk.

## 5. CI on the rig

A `tools/devices.py check` run in CI, over `rig/devices/`:

1. Each file parses, is `hyperspace.device/1`, its `role` equals its file
   name, and its kind's keys pass `config._device` with no problems.
2. **No role disappears.** Every role in `rig/devices/` on `origin/main` is
   still there in the PR, as a document or a tombstone. This turns "a role is
   never renumbered or reused" into a check.
3. No two rig documents pin the same joystick or name the same MIDI port.
4. Every analyzer's `source` is a rig `audio-in` role. A rig analyzer on a
   library-only interface would be a rig that doesn't stand on its own.
5. Every device role a factory or fixture patch's `devices` key names is
   in the rig, or the check lists it as a warning.

## 6. What does not change

- Patches and groups stay in the Drive library, and a patch's `devices` key
  keeps embedding full entries (a patch is one file that travels). Landing
  a spawn writes library-layer documents for roles that no layer has. Later,
  a group folder could hold `devices/<role>.json` files. That is out of scope.
- `devices.here.json` (on or off), `players.json` and `[[devices]]` as a seed
  keep their roles. The seed now seeds the library layer, once, when no layer
  holds any document.
- Every caller of the resolved list (`DeviceRegistry`, `qualifiers_of`,
  `primaries_of`, `midi_roles`, the graph, the player board) gets the same
  list of entry dicts as today, sorted by `order`.

## 7. Migration

`tools/migrate_library.py` gains a step, under the rule that every stored
surface is migrated by the tool:

1. Back up `<library>/devices.json`.
2. Write `<library>/devices/<role>.json` for each entry, with `order` set to
   (index + 1) × 10, which keeps today's primaries and MIDI order, and with
   `at` set to now.
3. Rename the old file to `devices.json.migrated-<stamp>`. The app then reads
   no `devices.json`, with no fallback, as for every older form.
4. `<home>/devices.last.json` becomes the snapshot format of §4. An old one is
   read once by the tool and its unwritten adopts written into the library
   layer.

The rig starts empty. The owner chooses what goes into it with `tools/devices.py
promote`: probably the APC40, the pads, the Scarlett and its analyzers.

A test opens a `devices/1` file end to end through the tool and checks the
resolved list equals the old list, entry for entry and in order.

## 8. Work packages

| WP | what | size |
|---|---|---|
| A | `hyperspace.device/1`: read, check (reusing `config._device`), write; the conflict-name pattern | 1–2 d |
| B | Layers: resolve rig + library + this Mac by role, tombstones, `order` sort; `free_role` over all layers | 1–2 d |
| C | `devicelist.py` on per-file sync (§4): delete `_union`, `_edited`, `_Waiting`, `_Edit`, `HOLD_S`, `EDIT_FIGHTS`; this Mac's layer when the library is gone | 3–4 d |
| D | Migration step and its end-to-end test | 1 d |
| E | `tools/devices.py` `status` / `promote` / `check`, CI wiring, SYSTEM page line | 1–2 d |
| F | Tests: the `tests/devices/test_device_list_*` files rewritten against files; the order, tombstone and conflict-copy cases | 2–3 d |
| G | Docs: ARCHITECTURE (`devicelist.py` row, the library's files), DECISIONS (the "Controllers are composed in the app" row; a new row for layers), DEBT (close `device-list-edit-lost-without-library`) | 0.5 d |

About 10–15 days. WP C is the risky one: it removes the most code and
changes the most behaviour.

## 9. Decisions for the owner

1. **Is the rig in this public repository?** It would publish the gear list,
   port and interface names. Alternatives are a private `rig` repository
   checked out next to this one, or a submodule.
2. **Are analyzers rig or library?** Analyzer taps are tuned at soundcheck
   and land with groups, which makes them closer to show state than
   inventory. The layers allow either. Should the rig hold the interface and
   its analyzers, or the interface alone?
3. **Whole-document override (proposed) or field merge between layers?**
   A field merge would let the library change one key of a rig device
   without copying it. The cost is that no single file shows what runs.
4. **Last-writer-wins by `at` per device:** is it acceptable that two Macs
   editing the same device within seconds keep the later edit?
5. **`displays.json` next?** It has the same shape: one file per display
   label, the same layers.
6. **The owner's ruling that Drive is the one place** ("Google Drive is the
   canonical location … there should not be another place") was made about
   patches. This plan keeps patches there and puts the rig in git. Does that
   ruling need restating?
