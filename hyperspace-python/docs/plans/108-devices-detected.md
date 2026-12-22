# Plan 108 — devices are detected, and the meta controller saves itself

**A design, not a build** (2026-12-15, rewritten 2026-12-16 with the owner's
answers). The direction, in the owner's terms:

- **Two things are on the screen: the meta controller and the patch.** Those
  are the model. Install, show, rig and environment are not: each is an
  in-between object that hides state. They go.
- **Patches are ephemeral.** Load one, play a minute or two, move on, or
  compose something onto it and move on. Nothing about a device may need
  setting up again after a patch change.
- **Hyperspace is live, improvised performance software.** Audio
  reactivity is set up at the start of a night and runs all night. Every
  patch played hooks into it.
- **The meta controller is per Mac and saves itself.** There is no Save for
  it and nothing to open.
- **Everything needed to use a device is in a spawnable patch** (a group, in
  `<library>/patches/`, synced through Drive like every other patch). No
  per-Mac setup stands between a group and a working device, except facts
  about a physical unit on that Mac (a Leap's calibration).
- **Devices are a universal registry of what Hyperspace supports.** Plug a
  supported device into any Mac and it shows up on GRAPH and works.
- **Persistent setups are low stakes.** If analyzers get into a bad state,
  delete their group and spawn it again, and in a minute everything is
  hooked up as before.

## 0. The case this plan has to make work

1. Claude is asked for "a node group of analyzers for a full band on the
   Scarlett 18i20" and writes it to `<library>/patches/`.
2. Dan picks it from GRAPH's spawnable patches and plugs in the Scarlett.
   The analyzers appear, listening to the Scarlett's inputs, in the meta
   controller.
3. Dan flips decks and loads patch after patch all night. The analyzers
   never stop, and every patch whose rows name their lanes (`lane@kick:2`)
   reacts to them.
4. Something goes wrong with the analyzers. Dan deletes the group and spawns
   it again. Same analyzer ids, the group's known-good tuning; every patch's
   rows are live again with no rewiring. About a minute.
5. Dylan unplugs the Scarlett from Dan's Mac, plugs it into his, picks the
   same group on his Mac. It works the same.

Each section below says what makes a step of this work.

## 1. The model

| thing | what it holds | where | saved |
|---|---|---|---|
| **A patch** | A look: values, effects, routes on device rows. | `<library>/loadable/`, shared. | By you, as now. |
| **A spawnable patch (a group)** | Something to compose: look members (nodes, routes) and **meta members** (analyzers, an OSC input, desk rows on meta params). The way to use a device. | `<library>/patches/`, shared through Drive, as now. | By you (Save as patch, Update patch), as now. |
| **The meta controller** | Everything that keeps running across patches: the analyzers and the groups they came from, tempo, the hands' settings, the desk's rows, players, the pads' bank, the DAW bridge, MIDI-out, OSC. | `<home>/machine.json`, namespace `meta`. This Mac's. | **By itself.** |
| **Device settings** | Per-unit facts about this Mac's hardware: calibration, a Kinect's options, a display's output, fullscreen and flips, which serial is which seat. | `<home>/machine.json`, namespace `devices`. This Mac's. | By itself. |
| **The catalog** | Every supported device type: how it is recognised, its role, its inputs, its defaults. | Code. | A commit. |
| **Connected devices** | What is plugged in now. | Memory. | Never: the hardware answers. |

**Saving:** patches and groups are saved when you save them; everything else
saves itself, on this Mac.

**Where a thing goes:** if it must keep running when the patch changes, the
meta controller's. If it belongs to one look, the patch's. If it is a fact
about one physical unit on this Mac, a device setting. To carry any of it to
another Mac or keep it for later, put it in a group. Whether a device exists
is never stored.

**A spawn lands each member where it lives:** look members in the deck's
patch, meta members in the meta controller. The group stays one thing on
GRAPH while any of its members are there.

## 2. What is there now

Every piece of state that survives a patch change, on `main` at `4ae9b4e`:

| state | file | shared or per Mac | written |
|---|---|---|---|
| Meta controller values (tempo, hands, analyzer tuning, output) | install `tuning` | shared, one of many installs | **only on Save install** |
| Pads' bank, startup patch, playlist, band strip modules | install | shared | on a pad save (the document as last loaded or saved) |
| Which devices exist; analyzer, bridge, OSC, MIDI-out definitions | `<library>/devices.json` | shared, belongs to no install | automatically, through Drive |
| A display's output, fullscreen, flips | `<library>/displays.json` | shared | automatically |
| The desk's meta controller rows | `<home>/bindings.json` | per Mac | automatically |
| Who holds which controller | `<home>/players.json` | per Mac | automatically |
| Device on/off; last-seen list | `devices.here.json`, `devices.last.json` | per Mac | automatically |
| The Leap's box | `<home>/hands.json` | per Mac | by calibration |
| Recording preset | `<home>/record.here.json` | per Mac | automatically |
| Last install, recent patches, launch, panel, window places | `<home>/machine.json` (`machinestore`) | per Mac | automatically |
| Library path, record folder, dream, trackpad, device and output seeds | `<home>/config.toml` | per Mac | by hand, read at launch |

- **The installs in the library** are five, all unnamed (`untitled`,
  `untitled 4` to `untitled 7`), each with one or two patches in its bank,
  no startup patch and no playlist. One holds tuning for the default
  `analyzer`; none holds tuning for the band analyzers (`ac-drums`, `vox`,
  …), which run on their defaults.
- **One analyzer is spread over three files with three save rules:** it
  exists in `devices.json`, its tuning is in the install, and a desk row on it
  is in `bindings.json`.
- **A spawn of a group with analyzers today** lands the interface and its
  analyzers in `devices.json` (`graphview.land_spawn_devices`). A role the
  list has is used, not replaced; one set up differently is a row of the
  spawn's sheet. The group's interface entry names a CoreAudio device
  (`full-band-blackhole`: `"role": "bh", "device": "BlackHole 16ch"`), and
  the shared list names a different one under the same role (`bh` = "Volt
  276").
- **`machine.json`** (`machinestore.py`): one file, a namespace per owner
  (`OWNERS`: `library`, `panel`, `windows`), one lenient reader, one writer
  that merges an owner's keys under a lock and replaces the file whole.
- **Where patches name a device role:** Kinect patches as a node's `device`
  and in sources (`"device": "room"`, `cloud:room`, `kinect:room/depth`);
  desk rows a MIDI desk's role (`note@ddj-flx4`); analyzer lanes the
  analyzer's id (`lane@vox`); pad rows the player (`pad@p2:A`).

## 3. The meta controller's state

`<home>/machine.json`, a new owner `meta`:

```json
{"schema": "hyperspace.machine/1",
 "meta": {
   "values":    {"tempo.bpm": 124.0, "hands.smooth": 0.4, "band.kick.gain": 0.8},
   "groups":    {"scarlett-full-band": {"patch": "audio/scarlett-full-band",
                                        "members": ["kick", "snare", "bass", "gtr", "vox"]}},
   "analyzers": {"kick": {"source": "scarlett-18i20", "taps": [[1, 1.0]], "name": "kick"},
                 "vox":  {"source": "scarlett-18i20", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"}},
   "osc":       {},
   "midi_out":  {},
   "bridge":    {"send": ["lane@kick:*"], "encoding": "pitch"},
   "desk":      [{"src": "cc@apc40:48", "op": "set", "target": "band.vox.gain"}],
   "players":   {"p1": ["edge"], "p2": ["xbox"]},
   "bank":      ["distort/wave-petals", "kinect-mirror", null],
   "startup":   "kinect-mirror",
   "playlist":  null
 },
 "devices": {}, "library": {}, "panel": {}, "windows": {}, "record": {}, "dream": {}, "trackpad": {}}
```

- **What folds in:** the install's `tuning` (as `values`), `bank`, `startup`,
  `plays`, `modules`; the analyzer, OSC, MIDI-out and bridge entries of
  `devices.json`; `bindings.json` (as `desk`); `players.json`. Each keeps its
  own keys; this plan moves them and does not redesign them.
- **The schema stays `hyperspace.machine/1`:** a new namespace is keys an
  older build's reader ignores and its writer keeps (it merges its own
  namespace and leaves the rest), so no bump is needed.
- **`groups`** remembers which meta members each spawned group landed, so
  the group can be deleted, updated or spawned again as one thing.
- **Saving itself:** every change marks `meta` dirty; a worker writes it
  through `machinestore.write` at most once every `SAVE_S` (2 s) after the
  last change, and at quit. The frame thread never touches the disk. A crash
  loses at most the last `SAVE_S`.
- **Undo** stays the meta controller's own stack. Undo changes the state,
  and the state saves itself.
- **Launch:** read `meta`, open what is connected, land the patch
  `library.launch_opens` says.

**What goes with the install:** `library.Install` as a document,
`<library>/installs/`, `install_open` / `install_new` / `install_save`, the
panel's install menu, `machine.json`'s `last_install`, an install load's
undo, and "show" in UI words and ARCHITECTURE.

## 4. Groups that carry devices (steps 1, 2, 4, 5)

A group's document gains an `analyzers` key in place of today's `devices`
(and `osc` where it carries one). It names devices **only by catalog role**,
never by a CoreAudio name or a Mac's setup:

```json
{"schema": "hyperspace.patch/18",
 "name": "scarlett full band",
 "analyzers": {
   "kick":  {"source": "scarlett-18i20", "taps": [[1, 1.0]], "name": "kick",
             "tuning": {"layout": {"bands": […]}, "gain": 0.9}},
   "snare": {"source": "scarlett-18i20", "taps": [[2, 1.0]], "name": "snare"},
   "bass":  {"source": "scarlett-18i20", "taps": [[5, 0.5], [6, 0.5]], "name": "bass"},
   "gtr":   {"source": "scarlett-18i20", "taps": [[7, 0.5], [8, 0.5]], "name": "guitar"},
   "vox":   {"source": "scarlett-18i20", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"}
 },
 "nodes": [], "routes": []}
```

- **The schema stays `hyperspace.patch/18`** (the current one when this was
  built): `analyzers` is a key an older build refuses in words, and both
  Macs run one build. `tuning`'s `layout` is a band layout object, as the
  analyzer's `band.<id>.layout` holds it.
- **Spawn:** each analyzer lands in `meta.analyzers` under the group's id, with
  the group's tuning, and `meta.groups` records the group. If the Scarlett
  is plugged in, they listen at once; if not, they wait ("waiting for
  scarlett-18i20") and start when it is.
- **Ids are the contract with patches.** A patch's rows name `lane@kick:2`.
  Spawning the same group always gives the same ids, so every patch that
  names them is live again with no rewiring. Ids are never renamed on spawn.
- **Spawning over what is there replaces it.** An analyzer id the meta
  controller already has is replaced by the group's definition and tuning,
  and the GRAPH says which ones. That is the repair: no sheet, no "keep
  mine". It replaces today's rule that a role the list has is used and a
  difference is a row of the spawn's sheet (DECISIONS: "A device member is
  landed once, by role").
- **Delete the group:** its analyzers leave the meta controller, and the
  rows on their lanes rest. One undo step, with no question asked. The low
  stakes come from respawn and undo, not from a warning.
- **Tuning made during the night** lives in the meta controller and saves
  itself. **Update patch** on the group writes it back into the group's file,
  so the next spawn, on any Mac, starts from it.
- **Another Mac:** the group is in the library, so Dylan's Mac lists it. It
  names `scarlett-18i20`, which is the same role on every Mac. Spawning it
  there gives the same analyzers with the same ids.
- **Writing a group by hand or by Claude.** The group format is documented
  in ARCHITECTURE. `tools/group_check.py <file>` checks a group without the
  device present: every `source` is a catalog role, every tap's channel is
  within that model's inputs, ids are well formed, the tuning reads. A group
  that passes spawns.

## 5. The catalog (steps 2 and 5)

One module, `hyperspace/devicecatalog.py` (`catalog.py` is the shape
catalog): one record per supported device type,
gathering what is scattered today (`pads/models.py`, `apc40.py`'s
`PORT_MATCH` and profile, the generic MIDI profile, `devicelist.slug` /
`midi_entry` / `pad_entry`, `devices.kinds()`).

```python
@dataclass(frozen=True)
class Model:
    id: str                 # "apc40", "edge", "scarlett-18i20", "kinect-360", "leap"
    name: str               # what GRAPH shows: "Scarlett 18i20", "Xbox 360 Kinect"
    kind: str               # the device class, as devices.kinds()
    bus: str                # "midi" | "pad" | "audio" | "usb" | "camera" | "display"
    match: Callable[[Found], bool]   # a CoreAudio name, a port name, a USB id
    role: str               # the first unit's role; the second is "<role>-2"
    inputs: int = 0         # an audio interface's input channels (18 for the 18i20)
    positional: bool = False         # units sit in different places (Kinect, Leap, camera, display)
    defaults: dict = field(default_factory=dict)   # a unit's settings with no override
```

- **Records to start with:** the pads in `pads/models.py`, the APC40, the
  DDJ-FLX4, the Leap, the Scarlett 18i20, the Volt 276, BlackHole 16ch, the
  Xbox 360 Kinect (`kinect-360`), and the Xbox One Kinect (`kinect-one`)
  once its kind is on `main`.
- **Each bus but USB has a generic model,** so any MIDI port, pad, audio
  input, camera or display shows up, with its role the slug of its name (a
  pad with no name, `pad-vvvv-pppp`). Pads are one bus (`pad`) whichever
  road reads them (GLFW, HID, libusb); the Leap and the Kinects are on the
  `usb` bus, matched by USB id. A model
  adds a name, a profile, its inputs or defaults.
- **Supporting a device is a PR.** CI checks that roles are unique, no two
  models match one found device (a fixture of real names and USB ids), and
  every role a group or fixture patch in the repository names is in the
  catalog.

## 6. Connected devices

- Detection per bus: MIDI ports, HID pads, CoreAudio, cameras, NDI and
  Syphon on a worker; GLFW pads and displays on the main thread, where GLFW
  must be asked, as today. **The Leap and the Kinect are found by USB id**
  (libusb, as `kinect.py` already enumerates Kinects), so a Mac without
  their SDK never imports it; the SDK is loaded when one is found. A found
  device takes the first model that matches, else the bus's generic one.
- **The role is what the device is,** the same on every Mac. Plugged in is
  on: it opens, publishes, and is a node on GRAPH. Unplugged, its node
  greys and the rows on it rest until it is back. There is no adopt step and
  no on/off: the player board's tray only assigns a controller to a player.
- **Seats.** Two units of one model are `<role>` and `<role>-2`. Pads are
  alike, so first-found is fine. A positional model's units are told apart
  by serial: this Mac's device settings say which serial is which seat, and
  with none the order is by serial.
- **Primaries** with no player holding the kind are the first by role.
- **Not devices:** analyzers, the DAW bridge, MIDI-out and OSC are the meta
  controller's (§3); a recorded point cloud (`cloud`) is a patch's media
  source; the panel's control server (`control`) is the app's own.

## 7. Device settings

`machine.json`, namespace `devices`, keyed by role (displays by label):

```json
"devices": {
  "leap":       {"mode": "desktop", "calibration": {"box": [[-120, 80, -90], [120, 380, 110]]}},
  "kinect-360": {"serial": "A00366A17971042A", "colors": true},
  "displays":   {"EPSON PJ": {"target": "output.1", "fullscreen": true, "flip_x": true,
                              "window": {"x": 0, "y": 0}},
                 "Built-in": {"target": "control"}}
}
```

- **The Leap's whole calibration** (decided 2026-12-17): everything
  `hands.json` held — the box, the ranges, the units, and the room's mode and
  level — goes under `devices.leap.calibration`, as the same
  `hyperspace.hands/3` document. It all describes how the Leap is physically
  set up on that Mac; the room's levelling belongs to its tracking mode.
- **A unit's settings are the catalog's `defaults` with this Mac's entry laid
  over them, key by key.** Only what differs from the default is written.
- **Displays:** which output a display shows is the display's setting.
  `displays.json`'s rows and `windows.displays`' spots merge here, by label.
- **Folds in:** `hands.json`, `displays.json`, `windows.displays`, the
  device options in `config.toml`'s `[[devices]]`. Later, stereo calibration.
- **Never needed to make a group work.** A group spawns and its analyzers
  run with no device settings at all.

## 8. `config.toml` and `record.here.json` fold in

`config.toml` goes. Its sections become keys of their owners in
`machine.json`:

| `config.toml` | `machine.json` |
|---|---|
| `[library] path` | `library.path` |
| `[record]` | `record` (with `record.here.json`'s preset and sound) |
| `[dream]`, `[trackpad]`, `[totem]`, `[segment]`, `[poi]` | the namespace of that name |
| `[output]`'s app-wide keys (overlay, keep_awake, render, bg, alpha, passthrough, on_start, unplug_hold_s) | `output` |
| `[[output.screens]]` (each output's picture, dim, Syphon and NDI names) | `output.screens`, keyed by output number |
| `[output]` monitor / control_monitor / fullscreen | seeds of `devices.displays`, as before; kept in `output` |
| `[[devices]]` | gone: detected hardware, the app's own (NDI, Syphon, cameras, the control server: always on, the control server off by `devices.control.enabled`), `devices.<role>` laid over a listed entry (the Leap's mode, dofs, MIDI out in `devices.leap`), recorded clouds as each patch's media source, and the meta controller's bridge / OSC / MIDI-out |

(The owner chose the `output` namespace and the app's own entries,
2026-12-17. `[totem]`, `[segment]` and `[poi]` were config sections this
plan had not listed. Recorded clouds as a patch's media source are not
built: DEBT `clouds-in-the-device-list`.)

- **Editing:** the SYSTEM page edits these keys, which `machine.json` saves
  (not built: DEBT `config-keys-not-on-the-system-page`).
  A hand edit of `machine.json` while the app runs may be overwritten by the
  app's next write, so hand edits are for when it is closed. `config.toml`'s
  re-read while running goes: it was the device registry's watch of the
  file (`DeviceRegistry.watch`), not `hotreload.py`.
- `config.py`'s template and its checks move to the owners' keys; the
  checking of values (a bad one is a note and its default stands) stays.

## 9. Role renames, with today's list

| role today | what it is | catalog role | named in patches? | rewrite |
|---|---|---|---|---|
| `edge`, `xbox`, `apc40` | DualSense Edge, Xbox pad, APC40 | same | — | none |
| `ddj-flx4` | DDJ-FLX4 | same | `note@ddj-flx4` | none |
| `leap` | Leap Motion | `leap` | — | none |
| `joy` | any Nintendo pad | `joycon-l`, `joycon-r` or `procon`, by unit | pad rows name the player | `meta.players` only |
| `p2` | any pad, named like player 2 | the plugged pad's model | as above | `meta.players` only |
| `camera` | a camera | its model, else the slug of its name | media sources naming it | patches using it |
| `room` | Xbox 360 Kinect | **`kinect-360`** | `"device": "room"`, `cloud:room`, `kinect:room/depth` | **every Kinect patch** |
| `room2` | Xbox One Kinect (`kind = "kinect2"`) | **`kinect-one`** | patches using it | patches using it |
| `bh` | Volt 276 (list), BlackHole 16ch (groups) | `volt-276`, `blackhole-16ch` | analyzers' `source` | analyzers and groups |
| `ac-drums`, `vox`, … | analyzers | ids unchanged | `lane@vox:3` | none |

## 10. Migration (`tools/migrate_library.py`)

**Once, from whichever Mac runs it first, on the library:**

1. Device roles in every patch and group rewritten (§9), each rewrite listed.
2. Each group's `devices` becomes `analyzers`: the interface entry dropped,
   each analyzer's `source` set to the catalog role of the interface the
   entry named.
3. `devices.json`'s analyzers written as one group,
   `patches/from-device-list.json`, so they can be spawned on either Mac.
4. `<library>/installs/` and `displays.json` moved into `<library>/.migrated/`,
   a hidden folder the app never reads (the run's backup holds them too):
   step 5 and 6 on the *other* Mac read its last install and the display
   rows from there, so they can't simply be removed by the first Mac's run.
   `devices.json` stays while it holds what is not hardware and not yet the
   meta controller's (the bridge, OSC, MIDI-out, the Leap's entry). Every
   patch an install's bank named is still in the library.

**On each Mac, on its home:**

5. `meta` from this Mac's last-opened install (`tuning`, `bank`, `startup`,
   `plays`, `modules`), `bindings.json`, `players.json` (roles rewritten),
   and the analyzers, bridge, OSC and MIDI-out of `devices.json`. With no
   install, the defaults.
6. `devices` from `hands.json`, `displays.json`, `windows.displays` and
   `config.toml`'s device keys; `library`, `record`, `dream`, `trackpad`
   from `config.toml` and `record.here.json`.
7. The old files backed up and removed; the app reads none of them.

A test runs both halves on a library and a home holding every kind, end to
end.

## 11. What goes

- **Files:** `devices.json`, `devices.here.json`, `devices.last.json`,
  `displays.json`, `bindings.json`, `players.json`, `hands.json`,
  `record.here.json`, `config.toml`, `<library>/installs/`.
- **Code:** `devicelist.py`, `displays.py`'s shared sync, `sharedfile.py`,
  `library.Install` as a document, `config.py`'s TOML reading and
  hot re-read, `config.DEFAULT_DEVICES`, adopting, the spawn sheet's
  "environment's setup or the group's" rows.
- **Words:** install, show, rig, environment, in UI text, ARCHITECTURE and
  DECISIONS.
- **DEBT:** `device-list-edit-lost-without-library`.

## 12. Tests that prove step 0

- Spawn a group of five analyzers on a fake 18-input `scarlett-18i20`; load
  a patch whose rows name `lane@kick:2`; the rows move.
- Load another patch on the other deck and flip; the analyzers' state is
  untouched.
- Change an analyzer's tuning; delete the group; spawn it again; the ids and
  the group's tuning are back, and the patch's rows move with no edit.
- Spawn with no Scarlett; the analyzers wait; connect it; they run.
- Two homes (two Macs) and one library: spawn the group on each; both have
  the same analyzers.
- `group_check.py` accepts a well-formed group and refuses one naming an
  unknown role or a channel past the model's inputs.

## 13. Work packages

| WP | what | size |
|---|---|---|
| A | `meta` namespace: the state, the self-saving worker, launch from it; the install removed | 3–4 d |
| B | `devicecatalog.py`: models, generic models per bus, inputs, defaults, CI fixture | 2–3 d |
| C | Detection feeding `DeviceRegistry`; roles from the catalog; seats; the tray as assignment only | 3–4 d |
| D | Groups with meta members: spawn into `meta`, replace on respawn, delete as one undo step, Update patch from `meta`; `group_check.py` | 3–4 d |
| E | `devices` namespace: defaults plus overrides; the Leap's box and displays moved onto it | 2 d |
| F | `config.toml` and `record.here.json` into `machine.json`; the SYSTEM page editing them | 2–3 d |
| G | Migration (§10) and its end-to-end test | 3 d |
| H | Deleting the old files' code and tests; the §12 tests | 2–3 d |
| I | ARCHITECTURE (the group format), DECISIONS (rows overturned: the install, "controllers are composed in the app", "a device member is landed once, by role", the shared folder holding displays, analyzer settings saved with the show), DEBT | 1 d |

About 21–27 days. A comes first: it removes the install, and every other
package lands state in `meta`.

## 14. Decided

The owner's answers (2026-12-16):

1. **Respawn replaces** existing analyzers with the group's definition and
   tuning, without asking.
2. **Analyzer ids are shared across groups:** the group spawned last owns an
   id, and patches follow it.
3. **Kinect patch files keep their names;** only the roles inside them are
   rewritten (`room` → `kinect-360`, `room2` → `kinect-one`).
4. **Per Mac:** each Mac's meta controller, including the pads' bank and the
   desk's rows, is its own. Setups move between Macs as groups.
5. **No other installs are kept** beyond the backup: they hold nothing that
   is not already in the library (§2).

## 15. Before and during the build

- **Real device names.** The catalog's `match` and its CI fixture need the
  strings the Macs actually report: CoreAudio names (the Scarlett 18i20, the
  Volt 276, BlackHole 16ch), MIDI port names (APC40, DDJ-FLX4), USB ids
  (the Leap, both Kinects, each pad). WP B ships `tools/device_probe.py`,
  which prints them; it is run once on each Mac with the devices plugged in,
  and its output becomes the fixture. A cloud session can't see the
  hardware.
- **One integration branch, one migration.** Every work package lands on
  `claude/beautiful-keller-xwnr5a`, and only that merges to `main`, so each Mac runs
  `tools/migrate_library.py --apply` once. Both Macs move to the new build
  together: an older build left running writes old roles back into
  patches it saves.
- **Order:** B (catalog and probe) and A (the meta controller, the install
  removed) first and in parallel; then C (detection) and E (device
  settings); then D (groups), which needs A, B and C; then F (config); G
  (migration) and H (deletions, §12 tests) last; I (docs) with each.
- **Hand checks on the Macs** before the merge, which no test here can make:
  the Scarlett found and its group spawned on both Macs; the Kinects found
  with no SDK prompt on a Mac without one; the Leap's calibration kept;
  displays coming back on their projectors; a respawn in under a minute.
