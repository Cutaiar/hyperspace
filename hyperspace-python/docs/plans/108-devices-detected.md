# Plan 108 — devices are detected, and the meta controller saves itself

**A design, not a build** (2026-12-15, rewritten 2026-12-16 with the owner's
answers). The direction, in the owner's terms:

- **Two things are on the screen: the meta controller and the patch.** Those
  are the model. Install, show, rig and environment are not: each is an
  in-between object that hides state from the person using the program. They
  go.
- **Patches are ephemeral.** Load one, play a minute or two, move on, or
  compose something onto it and move on. Nothing about a device may need
  setting up again after a patch change.
- **What persists between patches is the meta controller's,** and the meta
  controller saves itself. There is no Save for it and nothing to open: one
  meta controller per Mac, always the one on the screen.
- **Devices are a universal registry of what Hyperspace supports.** Plug a
  supported device into any Mac and it shows up on GRAPH and works.
- **What a physical unit needs that can't be detected** (a Leap's
  calibration, a Kinect's options, later stereo calibration, a display's
  output, fullscreen and flips) has a sane default in code and a per-Mac
  override in the `devices` section of this Mac's settings file.
- **Analyzers are not in the patch.** They keep running across patch
  changes, as the meta controller's.

The facts in §1 come from a read of `main` at `4ae9b4e` and of the library's
`devices.json` and three patches on 2026-12-16. Check each against the code
before relying on it. Where they disagree, the code is right.

## 0. The model

| thing | what it holds | where | saved |
|---|---|---|---|
| **A patch** | A look: values, effects, routes on device rows, groups composed on. | `<library>/loadable/`, shared by both Macs. | By you (Save, a pad save), as now. |
| **The meta controller** | Everything that keeps running across patches: tempo, the hands' settings, **the analyzers and their tuning**, the desk's rows, players and who holds what, the pads' bank, the DAW bridge, MIDI-out, OSC. | `<home>/machine.json`, namespace `meta`. This Mac's. | **By itself**, a moment after every change and at quit. |
| **Device settings** | Per-unit overrides of the catalog's defaults: calibration, a Kinect's options, a display's output and flips, which serial is which seat. | `<home>/machine.json`, namespace `devices`. This Mac's. | By itself. |
| **The catalog** | Every supported device type: how it is recognised, its role, its defaults. | Code. | A commit. |
| **Connected devices** | What is plugged in now. | Memory. | Never saved: the hardware answers. |

**One rule for saving:** a patch is saved when you save it; everything else
saves itself, on this Mac. There is no third kind.

**One rule for where a thing goes:** if it must keep running when the patch
changes, it is the meta controller's. If it belongs to one look, it is the
patch's. If it is a fact about one physical unit on this Mac, it is a device
setting. Whether a device exists is never stored.

**Swapping persistent setups is composing,** not opening a file. A group in
the library ("band analyzers on the Volt", "Kinect over the stage", "FLX4
deck controls") is spawned onto GRAPH. Its patch-side members land in the
deck's patch, and its persistent members (analyzers, an OSC input) land in
the meta controller. Removing them is deleting their nodes. Every setup you
can swap in is therefore a visible group, and the state it leaves behind is
visible nodes.

## 1. What is there now

Every piece of state that survives a patch change, on `main`:

| state | file | shared or per Mac | written |
|---|---|---|---|
| Meta controller values (tempo, hands, analyzer tuning, output) | install `tuning` | shared, one of many installs | **only on Save install** |
| Pads' bank, startup patch, playlist, band strip modules | install | shared | on a pad save (the document as last loaded or saved) |
| Which devices exist; analyzer, bridge, OSC, MIDI-out definitions | `<library>/devices.json` | shared, belongs to no install | automatically (read–merge–write through Drive) |
| A display's output, fullscreen, flips | `<library>/displays.json` | shared | automatically |
| The desk's meta controller rows | `<home>/bindings.json` | per Mac | automatically, at once |
| Who holds which controller | `<home>/players.json` | per Mac | automatically |
| Device on/off; last-seen list | `devices.here.json`, `devices.last.json` | per Mac | automatically |
| The Leap's box | `<home>/hands.json` | per Mac | by calibration |
| Recording preset | `<home>/record.here.json` | per Mac | automatically |
| Last install, recent patches, launch, panel, window places | `<home>/machine.json` (`hyperspace.machine/1`, `machinestore`) | per Mac | automatically |
| Library path, seeds, options | `<home>/config.toml` | per Mac | by hand, read at launch |

- **An install** (`<library>/installs/<name>.json`, `hyperspace.install/2`,
  `library.Install`) is the meta controller's saved file, any number of them,
  one open. A launch opens the one this Mac opened last. The panel offers
  Open, New, Save and Save as (`install_open`, `install_new`,
  `install_save`). A pad save writes the file as it was last loaded or saved
  (`Install.write`), so **live tuning is lost unless Save install is
  pressed**. Two Macs on one install: the later save wins. "Show" is the old
  name of an install (`hyperspace.project`, refused and lifted by the tool),
  still in UI words and ARCHITECTURE.
- **The environment** is the code's word for the device list. The panel's
  tooltips call it "the rig's" (`ui_routing.REMOVAL_TIP`,
  `ui_graph.OUTSIDE_TIP`).
- **One analyzer is spread over three files with three save rules:** it
  exists in `devices.json` (automatic, shared, no install), its tuning is in
  the install (by hand, per install), and the desk row controlling it is in
  `bindings.json` (automatic, per Mac).
- **`machine.json`** (`machinestore.py`) is one file with a namespace per
  owner (`OWNERS`: `library`, `panel`, `windows`), one lenient reader and
  one writer that merges an owner's keys under a lock and replaces the file
  whole through a temporary file. `windows.displays` holds a window's spot
  per display label.
- **The library's list today** (18 entries): `edge`, `xbox`, `joy`
  (Nintendo), `p2` (any pad), `apc40`, `ddj-flx4`, `leap`, `camera`, `room`
  (Kinect), `room2` (`kind = "kinect2"`), `bh` (audio-in, "Volt 276"), six
  analyzers on `bh` or `audio`, `bridge` (off). The group
  `full-band-blackhole` uses `bh` for a different interface, BlackHole 16ch.
- **Where patches name a device role:** Kinect patches as a node's `device`
  and in sources (`"device": "room"`, `cloud:room`); desk rows a MIDI desk's
  role (`note@ddj-flx4`); analyzer lanes the analyzer's id (`lane@vox`); pad
  rows the **player** (`pad@p2:A`), not the pad.

## 2. The meta controller's state

**Where:** `<home>/machine.json`, a new owner `meta` in `machinestore.OWNERS`.

```json
{"schema": "hyperspace.machine/2",
 "meta": {
   "values":    {"tempo.bpm": 124.0, "hands.smooth": 0.4, "band.vox.gain": 0.8},
   "analyzers": {"vox":  {"source": "volt-276", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"},
                 "kick": {"source": "volt-276", "taps": [[1, 1.0]], "name": "kick"}},
   "osc":       {"phone": {"axes": ["/x", "/y"], "hits": ["/hit"], "rest": 0.5}},
   "midi_out":  {"daw":   {"port": "IAC Bus 1", "carries": "leap"}},
   "bridge":    {"send": ["lane@vox:*"], "encoding": "pitch"},
   "desk":      [{"src": "cc@apc40:48", "op": "set", "target": "band.vox.gain"}],
   "players":   {"p1": ["edge"], "p2": ["xbox"]},
   "bank":      ["distort/wave-petals", "kinect-mirror", null],
   "startup":   "kinect-mirror",
   "playlist":  "friday",
   "modules":   {"band": "four-piece"}
 },
 "devices": { "…": "§5" },
 "library": {}, "panel": {}, "windows": {}}
```

- **What folds in:** the install's `tuning` (as `values`), `bank`,
  `startup`, `plays`, `modules`; the analyzer, OSC, MIDI-out and bridge
  entries of `devices.json`; `bindings.json` (as `desk`); `players.json`.
  Each keeps its own schema of keys inside its key; this plan moves them and
  does not redesign them.
- **Saving itself.** Every change marks the namespace dirty. A worker writes
  it through `machinestore.write` at most once every `SAVE_S` (2 s) after
  the last change, and once at quit. The frame thread never touches the
  disk. A crash loses at most the last `SAVE_S`. The home is local disk, so
  there is no stall to wait for.
- **Undo** stays as it is: the meta controller's own stack
  (`undo.installed_meta`, renamed). Undo changes the state, and the state
  saves itself.
- **Per Mac.** Each Mac's meta controller is its own: the analyzers tap the
  interface plugged into that Mac, the desk's rows answer that Mac's desk.
  Nothing about it is shared through Drive, so there is no merge, no hold
  and no last-writer race between Macs. What both Macs share is patches and
  groups (the library). Getting Mac A's analyzers onto Mac B is spawning the
  same group on B.
- **Launch:** read `meta`, open the devices that are connected, land the
  patch `library.launch_opens` says (`startup` now read from `meta`).

**What goes with the install:** `library.Install` as a file kind,
`<library>/installs/`, `install_open` / `install_new` / `install_save`, the
panel's install menu, `machine.json`'s `last_install`, an install load's
undo, and "show" in UI words and ARCHITECTURE.

## 3. The catalog

One module, `hyperspace/catalog.py`: one record per supported device type,
gathering what is scattered today (`pads/models.py`, `apc40.py`'s
`PORT_MATCH` and profile, the generic MIDI profile, `devicelist.slug` /
`midi_entry` / `pad_entry`, `devices.kinds()`).

```python
@dataclass(frozen=True)
class Model:
    id: str                 # "apc40", "edge", "joycon-l", "kinect", "leap", "volt-276"
    kind: str               # the device class, as devices.kinds()
    bus: str                # "midi" | "hid" | "audio" | "leap" | "kinect" | "camera" | "display" | …
    match: Callable[[Found], bool]   # a port name, a USB id, a CoreAudio name
    role: str               # the first unit's role; the second is "<role>-2"
    positional: bool = False         # units sit in different places (Kinect, Leap, camera, display)
    defaults: dict = field(default_factory=dict)   # a unit's settings with no override
```

- **Each bus has a generic model,** so any MIDI port, pad, audio input,
  camera or display shows up, its role the slug of its name (`ddj-flx4`,
  `blackhole-16ch`) or `pad-vvvv-pppp`. A model adds a better name, a
  profile, a layout or defaults.
- **Supporting a device is a PR.** CI checks that roles are unique, no two
  models match one found device (a fixture of real names and USB ids), and
  every role a factory or fixture patch names is one the catalog produces.

## 4. Connected devices

- Detection per bus on a worker (MIDI ports, GLFW and HID pads, CoreAudio,
  the Leap, the Kinect, cameras, displays, NDI and Syphon). A found device
  takes the first model that matches, else the bus's generic one.
- **The role is what the device is,** the same on both Macs. Plugged in is
  on: it opens, publishes, and is a node on GRAPH. Unplugged, its node greys
  and its rows rest until it is back. There is no adopt step and no on/off:
  the player board's tray only assigns a controller to a player.
- **Seats.** Two units of one model are `<role>` and `<role>-2`. Pads are
  alike, so first-found is fine. A **positional** model's units are told
  apart by serial: this Mac's device settings say which serial is which
  seat, and with none the order is by serial, which is stable.
- **Primaries** with no player holding the kind are the first by role.
- **What is not plugged in is not a device:** analyzers, the DAW bridge,
  MIDI-out and OSC are the meta controller's (§2); a recorded point cloud
  (`cloud`) is a patch's media source, like a video file; the panel's
  control server (`control`) is the app's own.

## 5. Device settings

`machine.json`, namespace `devices`, keyed by role (displays by label):

```json
"devices": {
  "leap":     {"mode": "desktop", "calibration": {"box": [[-120, 80, -90], [120, 380, 110]]}},
  "kinect":   {"serial": "A00366A17971042A", "colors": true, "label": "room"},
  "kinect-2": {"serial": "A00362A08822104A"},
  "displays": {
    "EPSON PJ": {"target": "output.1", "fullscreen": true, "flip_x": true, "window": {"x": 0, "y": 0}},
    "Built-in": {"target": "control"}
  }
}
```

- **A unit's settings are the catalog's `defaults` with this Mac's entry laid
  over them, key by key.** Only what differs from the default is written.
- **`label`** is a name shown on GRAPH. It is never an address: rows and
  patches use the role.
- **Displays:** which output a display shows is the display's setting (the
  owner's answer). `displays.json`'s rows and `windows.displays`' spots merge
  here, by label. `displays.json` leaves the library.
- **Folds in:** `hands.json`, `displays.json`, `windows.displays`, a Kinect
  entry's options. Later, stereo calibration.

## 6. What goes

- **Files:** `devices.json`, `devices.here.json`, `devices.last.json`,
  `displays.json`, `bindings.json`, `players.json`, `hands.json`, and
  `<library>/installs/`.
- **Code:** `devicelist.py`, `displays.py`'s shared sync, `sharedfile.py`
  (nothing else uses it), `library.Install` as a document, `[[devices]]` and
  `config.DEFAULT_DEVICES`, adopting, `patches.DEVICE_KINDS` /
  `device_plan` / `land_spawn_devices` (a spawn lands analyzers in the meta
  controller instead).
- **Words:** install, show, rig, environment, in UI text, ARCHITECTURE and
  DECISIONS.
- **DEBT:** `device-list-edit-lost-without-library`.

`config.toml` and `record.here.json` are left alone by this plan (§10.3).

## 7. Spawning and removing

- A group's analyzers land in `meta.analyzers` by id. An id already there is
  used, never copied (DECISIONS: "A device member is landed once, by role").
  One that differs in taps or source is a row of the spawn's sheet, as now.
- A group's `devices` key becomes `analyzers` (plus `osc` where a group
  carries one), with `source` naming the catalog role of the interface.
- Deleting an analyzer node (after asking, as now) removes it from the meta
  controller. Its lanes' rows rest.
- **Save as group** from selected analyzer nodes writes their definitions and
  tuning into a library group, which is how a setup moves to the other Mac
  or is kept for later.

## 8. Role renames, with today's list

| role today | what it is | catalog role | named in patches? | rewrite |
|---|---|---|---|---|
| `edge`, `xbox`, `apc40` | DualSense Edge, Xbox pad, APC40 | same | — | none |
| `ddj-flx4` | DDJ-FLX4 (generic MIDI) | same (slug of its port) | `note@ddj-flx4` | none |
| `leap` | Leap Motion | `leap` | — | none |
| `joy` | any Nintendo pad | `joycon-l`, `joycon-r` or `procon`, by unit | pad rows name the player | `meta.players` only |
| `p2` | any pad, named like player 2 | the plugged pad's model | as above | `meta.players` only |
| `camera` | a camera | its model, else the slug of its name | media sources naming it | patches using it |
| `room` | Kinect v1 | `kinect` (label "room" in settings) | `"device": "room"`, `cloud:room`, `kinect:room/depth` | **every Kinect patch** |
| `room2` | `kind = "kinect2"` | the catalog's role for that model | unknown | patches using it |
| `bh` | Volt 276 (list), BlackHole 16ch (groups) | `volt-276`, `blackhole-16ch` | analyzers' `source` only | analyzers and groups |
| `ac-drums`, `vox`, … | analyzers | ids unchanged | `lane@vox:3` | none |

## 9. Migration (`tools/migrate_library.py`, on each Mac)

1. **The meta controller from the install this Mac opened last**
   (`machine.json`'s `last_install`): `tuning`, `bank`, `startup`, `plays`,
   `modules` into `meta`. With none, the defaults.
2. **From `devices.json`:** analyzers, OSC, MIDI-out and bridge into `meta`,
   with `source` and role rewrites from §8. Controllers are dropped: they
   are detected.
3. **This Mac's** `bindings.json` into `meta.desk`, `players.json` into
   `meta.players` (roles rewritten), `hands.json`, `displays.json` and
   `windows.displays` into `devices`.
4. **Patches and groups in the library:** device roles rewritten (§8); a
   group's `devices` becomes `analyzers`. This runs once, from whichever Mac
   migrates first; the second finds them done.
5. **Other installs** (not the last opened): each one's analyzers and tuning
   are written as a library group, `groups/from-install-<name>`, so nothing
   is lost and any of them can be spawned. Their banks are written as
   playlists.
6. Every old file is backed up and removed; the app reads none of them. A
   test migrates a library and a home holding every kind, end to end.

## 10. Work packages

| WP | what | size |
|---|---|---|
| A | `meta` namespace: the state, the self-saving worker, launch from it; the install's parts moved in; install verbs and panel menu removed | 3–4 d |
| B | `catalog.py`: models, generic models per bus, defaults, CI fixture | 2–3 d |
| C | Detection feeding `DeviceRegistry`; roles from the catalog; seats; the tray as assignment only | 3–4 d |
| D | Analyzers, OSC, MIDI-out, bridge from `meta`; spawn and delete onto `meta`; `cloud` as a media source; `control` off the device table | 2–3 d |
| E | `devices` namespace: defaults plus overrides; the Leap's box, displays and window spots moved onto it | 2 d |
| F | Migration (§9) and its end-to-end test | 3 d |
| G | Deleting `devicelist.py`, `sharedfile.py`, the install document and their tests; tests for detection, seats, self-saving | 2–3 d |
| H | ARCHITECTURE, DECISIONS (rows overturned: the install, "controllers are composed in the app", the shared folder holding displays, analyzer settings saved with the show), DEBT | 1 d |

About 18–23 days. A is first: it removes the install, and every other
package lands state in `meta`.

## 11. Decisions for the owner

1. **Per Mac, with groups to carry setups between Macs.** Each Mac's meta
   controller is its own and nothing of it syncs; a setup moves as a group.
   Is that right, or must both Macs share one meta controller live?
2. **Other installs become groups and playlists (§9.5).** Is that the right
   way to keep them, or are they dropped after the backup?
3. **`config.toml` and `record.here.json`.** Fold them into `machine.json`
   in this plan, or leave them for one of their own?
4. **The Kinect rewrite (§8).** `room` → `kinect` in every Kinect patch,
   with "room" kept as a label?
