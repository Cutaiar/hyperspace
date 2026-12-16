# Plan 108 — devices are detected, not listed

**A design, not a build** (2026-12-15, revised 2026-12-16 with the owner's
answers). The direction:

- Patches are ephemeral: load one, play a minute or two, move on, or compose
  something onto it and move on. Nothing about a device may need setting up
  again after a patch change.
- Keep the meta controller and the patches. **Analyzers stay out of the
  patch**: they keep working across patch changes.
- Devices are a universal registry of what Hyperspace supports. Plug a
  supported device into any Mac and it shows up in the graph and works.
- No "rig", no "show", no "environment": no in-between object where a device
  exists on one setup and not on another.
- What a physical unit needs that can't be detected (a Leap's calibration,
  later stereo calibration, a display's output, fullscreen and flips) has a
  sane default and a per-Mac override, in a `devices` section of one settings
  file on that Mac.

The facts in §1 come from a read of the code at `ac71ef0` and of the
library's `devices.json` and three patches on 2026-12-16. Check each against
the code before relying on it. Where they disagree, the code is right.

## 0. The model

| thing | what it is | where it lives | lifetime |
|---|---|---|---|
| **The catalog** | Every device type supported: how it is recognised, its role name, what it offers, its default settings. | Code. | A commit; the same on every Mac on that build. |
| **Connected devices** | What is plugged into this Mac now, matched to the catalog. | Memory. | Plugging in and out. |
| **This Mac's settings** | Per-Mac overrides of a device's defaults: calibration, a display's output and flips, which unit is which seat. | `<home>/settings.json`, section `devices`. | Edited in the app. |
| **The meta controller** | Everything that keeps running across patch changes: players and who holds what, the desk, **the analyzers and their tuning**, the DAW bridge, MIDI-out and OSC. | The open install, as now. | Across patches. |
| **Patches** | Looks: values, effects, routes on device rows, groups composed on. | The library, as now. | A minute or two. |

**The rule for where a thing goes:** if it must keep running when the patch
changes, it is the meta controller's. If it belongs to one look, it is the
patch's. If it is a fact about a physical unit on this Mac, it is a setting.
Whether a device exists is never stored anywhere: the hardware answers.

**Composing device behaviour onto a patch** is groups (`patches/`), as now:
a group of routes on a device's rows ("FLX4 deck controls", "Kinect mirror")
spawned onto whatever patch is loaded. Standing behaviour that must survive
every patch change (the desk's controls, the analyzers) is the meta
controller's.

## 1. What is there now

- **The device list** (`devicelist.py`, `<library>/devices.json`, `devices/1`)
  is shared through Drive with read–merge–write, holds and edit fights.
  `[[devices]]` in `config.toml` seeds it, `<home>/devices.here.json` says on
  or off per Mac, and `<home>/devices.last.json` is the fallback when Drive is
  gone. ARCHITECTURE and DECISIONS call it the environment.
- **An analyzer is split across two files.** Its definition (`kind =
  "analyzer"`, `source`, `taps`, `name`) is a device-list entry; its tuning
  (`band.<id>.*`: layout, drive, dynamics, trim, band strips) is the open
  install's (DECISIONS: "An analyzer device's settings are saved with the
  show"). A spawn lands a group's analyzers in the device list
  (`graphview.land_spawn_devices`).
- **The install** (`<library>/installs/<name>.json`, `hyperspace.install/2`)
  is the meta controller's saved state. The bank autosaves it
  (`Install.write`, writing the document as held). There can be several; a
  launch opens the one this Mac opened last.
- **Per-Mac files are scattered:** `config.toml` (TOML), `bindings.json`,
  `hands.json` (the Leap's box), `windows.json`, `players.json`,
  `devices.here.json`, `devices.last.json`, `record.here.json`. And
  `displays.json` (a display's output, fullscreen, flips) is in the
  **library**, shared by both Macs. There is no single settings JSON.
- **The library's list today** has 18 entries: `edge`, `xbox`, `joy`
  (Nintendo), `p2` (any pad), `apc40`, `ddj-flx4`, `leap`, `camera`, `room`
  (Kinect), `room2` (`kind = "kinect2"`, which no build on `main` knows),
  `bh` (audio-in, "Volt 276"), six analyzers on `bh` or `audio`, and `bridge`
  (off).
- **The same role names two different interfaces.** `bh` is the Volt 276 in
  the shared list and BlackHole 16ch in the `full-band-blackhole` group's
  `devices`.
- **Where patches name a device role:** Kinect patches name the Kinect's role
  as a node's `device` (`kinect-mirror.json`: `"device": "room"`) and in
  sources (`cloud:room`, `kinect:room/depth`). Desk rows name a MIDI desk's
  role (`flx4-deck-flash.json`: `note@ddj-flx4`). Analyzer lanes name the
  analyzer's id (`lane@analyzer`, `lane@vox`), not the interface. Pad rows
  name the **player** (`pad@p2:A`: player 2's pad, `qualifiers_of`), not the
  pad's role.

## 2. The catalog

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
    role: str               # the role of the first unit; the second is "<role>-2"
    positional: bool = False         # units sit in different places (Kinect, Leap, camera, display)
    defaults: dict = field(default_factory=dict)   # the settings a unit has with no override
```

- **Each bus has a generic model,** so any MIDI port, pad, audio input,
  camera or display shows up: its role the slug of its name (`ddj-flx4`,
  `blackhole-16ch`, `volt-276`), or `pad-vvvv-pppp`. A model only adds a
  better name, a profile, a layout or defaults.
- **Supporting a device is a PR.** CI checks that roles are unique, no two
  models match one found device (a fixture of real names and USB ids), and
  every role a factory or fixture patch names is one the catalog can
  produce.

## 3. Connected devices

- Detection per bus on a worker (MIDI ports, GLFW and HID pads, CoreAudio,
  the Leap, the Kinect, cameras, displays, NDI and Syphon). A found device
  takes the first model that matches, else the bus's generic one.
- **The role is what the device is.** It is the same on both Macs. Plugged
  in is on: it opens, publishes, and is a node on GRAPH. Unplugged, its rows
  rest until it's back. There is no adopt step: the player board's tray only
  assigns a controller to a player.
- **Seats.** Two units of one model are `<role>` and `<role>-2`. For pads,
  units are alike, so first-found order is fine, as today. For a
  **positional** model (two Kinects pointed at different places), the order
  must not swap between launches. Each unit is recognised by its serial
  number, and this Mac's settings say which serial is which seat
  (`devices.kinect.serial`, §5). With no setting, the order is by serial,
  which is stable.
- **Primaries** with no player holding the kind are the first by role
  (`xbox` before `xbox-2`), which replaces list order.

## 4. The meta controller owns what persists across patches

The device list's non-hardware entries move into the open install, beside
what the meta controller already saves there.

| today | becomes | why |
|---|---|---|
| `analyzer` entries | the install's `analyzers`: id, `source` (a device role, or `mic` / `file` / `mix` / `audio`), `taps`, `name`. Their tuning (`band.<id>.*`) is already the install's. | Analysis keeps running across patch changes. Definition and tuning end up in one file. |
| `bridge` (the DAW bridge: analyzer lanes and params out to FL Studio as MIDI, `ext:` lanes in) | the install's | A DAW link must not change when the look does. |
| `midi-out` (the hands' DAW out; sink rows) | the install's | Its sink rows are already the meta controller's (`bindings.json`). |
| `osc` (a phone or laptop sending OSC on a UDP port) | the install's: role, addresses, rests. Its UDP port is a setting (§5). | Its hit rows are already the meta controller's; routes on its axes stay in patches. |
| `cloud` (a recorded point cloud played as if it were a Kinect) | a patch's media source, like a video file | It's content for a look, not hardware. |
| `control` (the panel's control server) | the app's own, opened at launch | It was never a device. |

**Spawning a group with analyzers** adds them to the open install's
analyzers, by id, as it adds them to the device list today: an id already
there is used, never copied (DECISIONS: "A device member is landed once, by
role"). The patch's `devices` key becomes `analyzers`.

## 5. This Mac's settings: `<home>/settings.json`

One JSON file per Mac. This plan creates it with a `devices` section; the
other per-Mac files can move into it later (§9).

```json
{
  "schema": "hyperspace.settings/1",
  "devices": {
    "leap":    {"calibration": {"box": [[-120, 80, -90], [120, 380, 110]]}},
    "kinect":  {"serial": "A00366A17971042A"},
    "kinect-2": {"serial": "A00362A08822104A"},
    "osc":     {"port": 9000},
    "displays": {
      "EPSON PJ":  {"target": "output.1", "fullscreen": true, "flip_x": true},
      "Built-in":  {"target": "control"}
    }
  }
}
```

- **A unit's settings are the catalog's `defaults` with this Mac's
  `devices.<role>` laid over them, key by key.** Only what differs from the
  default is written. A role with no entry uses the defaults.
- **Displays** are keyed by label (`placement.labels`), as `displays.json`
  rows are today. Which output a display shows is the display's setting
  (the owner's answer), so it stays with the projector on this Mac.
  `displays.json` leaves the library.
- **What moves in:** `hands.json` (the Leap's box), `displays.json`, and a
  stereo rig's calibration when one exists. **What goes:**
  `devices.here.json` and `devices.last.json`.
- **No sync.** It is this Mac's file, so there is nothing to merge and no
  stalled Drive to wait for.

## 6. What goes

- `devicelist.py`, `devices.json`, `devices.here.json`, `devices.last.json`,
  `[[devices]]` and `config.DEFAULT_DEVICES`, adopting;
- `displays.json` in the library, and `sharedfile.py` if nothing else uses it;
- DEBT `device-list-edit-lost-without-library`;
- "environment" and "show" as words for the device list and the meta
  controller's saved state, in ARCHITECTURE and DECISIONS.

## 7. Migration (`tools/migrate_library.py`)

1. **Analyzers, bridge, midi-out, osc** from `devices.json` into every
   install in `<library>/installs/`, beside the tuning those installs already
   hold.
2. **Group patches' `devices`** become `analyzers`; their interface entries
   (`bh` = BlackHole 16ch) are dropped, and their analyzers' `source` is
   rewritten to the catalog role of the interface the entry named
   (`blackhole-16ch`).
3. **Device roles in patches** rewritten to the catalog's (§8 has today's
   list), and each rewrite listed.
4. **`players.json`** (who holds which pad) rewritten to the catalog roles.
5. **Settings:** `hands.json` and this Mac's `displays.json` rows into
   `settings.json`. That step runs on each Mac, since settings are per Mac.
6. Old files backed up and renamed; the app reads none of them. A test
   migrates a library holding every kind, end to end.

## 8. Role renames, with today's list

| role today | what it is | catalog role | named in patches? | rewrite |
|---|---|---|---|---|
| `edge`, `xbox`, `apc40` | DualSense Edge, Xbox pad, APC40 | same | no change | none |
| `ddj-flx4` | DDJ-FLX4 (generic MIDI) | same (slug of its port) | `note@ddj-flx4` | none |
| `leap` | Leap Motion | `leap` | — | none |
| `joy` | any Nintendo pad | `joycon-l`, `joycon-r` or `procon`, by unit | pad rows name the player, not the pad | `players.json` only |
| `p2` | any pad, named like player 2 | the plugged pad's model | as above | `players.json` only; a device no longer shares a player's name |
| `camera` | a camera | its model, else the slug of its name | media sources that name it | patches using it |
| `room` | Kinect v1 | `kinect` | `"device": "room"`, `cloud:room`, `kinect:room/depth` | **every Kinect patch** |
| `room2` | `kind = "kinect2"` | `kinect2` once the kind is on `main` | unknown | patches using it |
| `bh` | Volt 276 (list) / BlackHole 16ch (groups) | `volt-276` / `blackhole-16ch` | analyzers' `source` only | analyzers and group patches |
| `ac-drums`, `vox`, … | analyzers | ids unchanged | `lane@vox:3` | none |

So the rewrite that matters is the Kinect patches, plus the analyzers'
sources. Everything else is unchanged or touches one file.

The rewrite is the only option consistent with DECISIONS ("no affordances for
backwards compatibility"). An alias table would bring back a stored list. If
a friendly name like "room" matters, it can be a per-Mac **label** in
settings (`devices.kinect.label = "room"`), shown on GRAPH and never used as
an address.

## 9. Work packages

| WP | what | size |
|---|---|---|
| A | `catalog.py`: models for today's devices, generic models per bus, defaults, CI fixture | 2–3 d |
| B | Detection feeding `DeviceRegistry`; roles from the catalog; seats by serial for positional models; primaries by role; the tray as assignment only | 3–4 d |
| C | The install's `analyzers`, `bridge`, `midi-out`, `osc`; spawn landing into the install; `cloud` as a media source; `control` off the device table | 2–3 d |
| D | `settings.json` with `devices`; the Leap's box and displays moved onto it; defaults plus override | 2 d |
| E | Migration (§7) and its end-to-end test | 2–3 d |
| F | Deleting `devicelist.py`, `displays.json`'s shared sync and their tests; tests for detection, matching, seats | 2–3 d |
| G | ARCHITECTURE, DECISIONS, DEBT | 1 d |

About 14–19 days.

## 10. Decisions for the owner

1. **Analyzers are per install.** Each install has its own analyzers, and a
   new install starts with only the default `analyzer` on `audio`. Two Macs
   on one install share them through that install's file, which is written
   whole: an analyzer edited on both Macs at once keeps the later save. Is
   that acceptable, or should there be one meta controller state per library
   rather than several installs?
2. **The Kinect rewrite (§8).** Should Kinect patches be rewritten from
   `room` to `kinect` (and given a label "room" in settings), or is a
   catalog role other than the model's name wanted for positional devices?
3. **Fold the rest of the per-Mac files into `settings.json` now,** or only
   devices now and `config.toml`, `windows.json`, `record.here.json` later?
