# Plan 108 — devices are detected, not listed

**A design, not a build** (2026-12-15). The owner's direction: there are too
many layers between patches, the meta controller and devices. Keep the meta
controller and the patches. Keep analyzers as groups of nodes composed onto a
patch, pointing at a device. Make devices a universal registry of what
Hyperspace supports: plug a supported device into any Mac running Hyperspace
and it shows up in the graph and works, with no configuration. No "rig", no
"show", no "environment" as places where a device exists on one setup and not
on another.

The facts in §1 come from a read of the code at `ac71ef0`. Check each against
the code before relying on it. Where they disagree, the code is right.

## 0. The model: four things, no layers

| thing | what it is | where it lives | how it changes |
|---|---|---|---|
| **The catalog** | Every device type Hyperspace supports: how it is recognised, what it is called, what it offers (ports, profile, layout). | Code, in the repository. | A commit. Every Mac on that build sees the same catalog, all at once. |
| **Connected devices** | What is plugged into *this* Mac right now, matched against the catalog. | Memory only. | Plugging in and unplugging. |
| **Patches** | Looks, and everything that *uses* a device: routes on its rows, analyzers pointed at it, OSC / MIDI-out / tape nodes. | The library, as now. | Editing a patch. |
| **The meta controller** | Players, who holds which controller, the desk, plus whatever a device remembers about itself (§6). | As now. | The panel and the desk. |

A device is either in the catalog or not supported. Whether it is there is
the hardware's answer, never a file's. Nothing in the library lists devices.

## 1. What this replaces

- **The device list.** `<library>/devices.json` (`devices/1`, `devicelist.py`,
  862 lines): a shared list of entries, written by the app, synced by Drive
  with read–merge–write, holds and edit fights. `[[devices]]` in
  `config.toml` seeds it. `<home>/devices.here.json` says on or off per Mac.
  `<home>/devices.last.json` is the fallback when Drive is gone. ARCHITECTURE
  and DECISIONS call this list **the environment**.
- **Adopting.** A new controller waits in the player board's tray until it is
  dragged to a player. The drag adds it to the list (`DeviceList.adopt`).
- **Analyzers live in the environment, not in the patch.** An analyzer is a
  device-list entry (`kind = "analyzer"`, `source`, `taps`, `name`;
  `AnalyzerDevice`, `devices.py:1857`). Spawning a group lands its analyzers
  in the shared list (`patches.DEVICE_KINDS`, `device_plan`,
  `graphview.land_spawn_devices`), where they outlive the patch. Their
  settings (`band.<id>.*`) are meta controller state, "saved with the show"
  (DECISIONS: "An analyzer device's settings are saved with the show"; D9
  "The analyzer is session"). Plan 99: "switching patches never touches the
  audio analysis".
- **Kinds** (`devices.kinds()`): `midi`, `gamepad`, `hands`, `kinect`,
  `camera`, `audio-in` (hardware); `ndi`, `syphon` (found on the network);
  `bridge`, `osc`, `midi-out`, `cloud`, `analyzer`, `control` (things the app
  opens or computes, which are not plugged in).
- **What the catalog already is, scattered:** `pads/models.py` (pad models by
  USB id, layouts, glyphs), `apc40.py` (`PORT_MATCH`, the profile), the
  `generic` MIDI profile, `devicelist.midi_entry` / `pad_entry` / `slug` (role
  from what a device *is*), `kinds()` (kind → class).

## 2. The catalog

One module, `hyperspace/catalog.py`, holds one record per supported device
type. It gathers what is scattered above; it does not replace the per-device
code (`apc40.py`, `pads/`, `kinect.py`, …), which the records point at.

```python
@dataclass(frozen=True)
class Model:
    id: str                 # "apc40", "xbox", "dualsense", "scarlett-18i20", "leap", "kinect-v1"
    kind: str               # the device class, as `devices.kinds()`
    bus: str                # "midi" | "hid" | "audio" | "leap" | "usb" | "camera" | "ndi" | "syphon"
    match: Callable[[Found], bool]   # recognises a found device: a port name, a USB id, a CoreAudio name
    role: str               # the role a unit gets: "apc40", "xbox", "scarlett"
    profile: str = ""       # a MIDI desk's profile, a pad's layout, …
    channels: tuple[str, ...] = ()   # an interface's channel names, when the model knows them
```

- **Generic models close each bus.** Any MIDI port no model matches is
  `generic-midi`, its role the slug of its port name. Any pad is a
  `generic-pad`, role `pad-vvvv-pppp`. Any audio input is `generic-audio`,
  role the slug of its name. So any device on a bus Hyperspace reads shows
  up. A model only adds a better name, a profile or a layout.
- **Supporting a new device is a PR** that adds a record, plus its code if it
  needs any. That is the one universal list, updated atomically, the same on
  every Mac on that build.
- **The CI check** is that every record's `role` is unique, no two models
  match the same found device (a fixture of real port names and USB ids per
  model), and every role a factory or fixture patch names is one the catalog
  can produce.

## 3. Connected devices

- **Detection, per bus, on a worker:** MIDI ports (`midiports`), pads (GLFW
  plus HID), CoreAudio inputs (`sounddevice.query_devices`, `audio.py:74`),
  the Leap, the Kinect, cameras, NDI and Syphon (already scanned by
  `media/`). Each found device is matched to the first catalog model that
  takes it, else that bus's generic model.
- **A role is what the device is, never when it came.** This rule exists
  today (`devicelist.py` docstring) and becomes the whole of naming. A second
  unit of one model is `<role>-2`, a seat: two units of one model are alike
  to a row, as pads are today. Both Macs give the same device the same role.
- **Plugged in is on.** It opens, publishes its ports, and appears as a GRAPH
  node. Unplugged, it closes, its node goes grey, and rows on it rest until it
  returns, as a missing role's rows do today. There is no per-Mac on/off; a
  Mac without a Leap simply finds none.
- **The registry** (`DeviceRegistry`) is fed by detection, not by a list:
  `relist` becomes "the connected set changed".
- **Primaries without a list order.** Today `primaries_of` takes the first
  enabled entry of a kind in list order. With players, a player's controller
  already decides its qualifier (`qualifiers_of`: player 1's is bare). With
  nobody holding one, the primary is the first by role name: `xbox` before
  `xbox-2`. That is deterministic and the same on both Macs.

## 4. What is not plugged in becomes a patch node

| kind today | becomes |
|---|---|
| `analyzer` | an analyzer node in the patch (§5) |
| `bridge`, `osc` | an OSC node in the patch: its address, its in lanes, its out sinks |
| `midi-out` | a MIDI-out node in the patch (the hands' DAW out is one) |
| `cloud` | a tape node in the patch: a recorded cloud played as a source |
| `control` | not a device: the control server is the app's, opened at launch |

Each one is something a patch uses, so it travels with the patch that uses it
and nowhere else.

## 5. Analyzers in the patch

- An analyzer is a node (in a group, as now) whose fields are the
  `AnalyzerDevice` entry's: `device` (a connected device's role, or the
  engine's `mic` / `file` / `mix`), `taps`, `name`, and its band settings
  (`band.<id>.*`). Its lanes are `lane@<id>:n` inside that patch.
- **The engine runs each distinct analysis once.** Two patches (both decks)
  holding an analyzer on the same device with the same taps and settings
  share one `audio.Listener`. An analysis runs while any loaded patch holds
  it and stops when none does.
- **Spawning a group** puts its analyzers in the deck's patch, like any other
  member. `DEVICE_KINDS`, `device_plan`, `land_spawn_devices` and the
  environment's-setup-versus-group's sheet go.
- **This overturns** D9 ("The analyzer is session"), the DECISIONS row that
  analyzer settings are saved with the show, the row "a device member lands
  in the environment", and plan 99's rule that switching patches never
  touches the analysis. What it costs: loading a patch that drops an analyzer
  stops that analysis, so its envelopes start again from rest when a later
  patch brings it back.

## 6. What a device remembers about itself

Some facts are about a physical unit, are set in the app, and can't be
detected:

- the Leap's interaction box (`hands.json`, `calibration`);
- a display's flips and fullscreen, and which output it shows (`displays.json`);
- a pad's light colour and player number (already the meta controller's,
  via `players.json`).

These are **settings, never a list**. A setting never decides whether a
device exists; a device with none uses defaults. Proposed: one file per
device role, `<library>/device-settings/<role>.json`, written only when
the device's settings change in the app. One file per role means two Macs
touch different files, so there is no merge machinery: the later write wins.
Displays get the same treatment, keyed by the display's label
(`placement.labels`), as `displays.json` rows are today.

## 7. What goes

- `devicelist.py`, `devices.json`, `devices.here.json`, `devices.last.json`,
  `[[devices]]` in `config.toml` and `config.DEFAULT_DEVICES`;
- adopting: the tray's drag only assigns a controller to a player;
- `patches.DEVICE_KINDS`, `device_plan`, `land_spawn_devices`;
- DEBT `device-list-edit-lost-without-library` (nothing is pending);
- the words "environment" (for the device list) and "show" (for the meta
  controller's saved state) in ARCHITECTURE and DECISIONS. The meta
  controller's state is the meta controller's state.

## 8. Migration (`tools/migrate_library.py`)

1. **Controllers** (`midi`, `gamepad`, `hands`, `kinect`, `camera`,
   `audio-in`): dropped from storage. A role a patch's rows name that the
   catalog would not produce (a `[[devices]]` seed's `pad`, a hand-written
   role) is rewritten in those rows to the catalog's role, and the tool
   lists each rewrite.
2. **Analyzers:** each is copied into every patch whose rows name its lanes,
   with its `band.<id>.*` settings from the meta controller's state. An
   analyzer no patch names is reported and dropped.
3. **`bridge`, `osc`, `midi-out`, `cloud`:** copied as nodes into the patches
   whose rows use them, with the same rule.
4. **Settings:** the hands' calibration and each `displays.json` row become
   `device-settings/` files.
5. The old files are backed up and renamed, and the app then reads none of
   them. A test migrates a library holding every kind, end to end.

## 9. Work packages

| WP | what | size |
|---|---|---|
| A | `catalog.py`: models for today's supported devices, generic models per bus, CI fixture of found devices | 2–3 d |
| B | Detection feeding `DeviceRegistry`; roles from the catalog; primaries by role name; the tray as assignment only | 3–4 d |
| C | Analyzer, OSC, MIDI-out and tape as patch nodes; the engine sharing identical analyses; spawn without device landing | 5–7 d |
| D | Device settings per role; hands calibration and displays moved onto it | 2–3 d |
| E | Migration and its end-to-end test | 2–3 d |
| F | Deleting `devicelist.py` and its tests; tests for detection, catalog matching, shared analyses | 2–3 d |
| G | ARCHITECTURE, DECISIONS (overturned rows named), DEBT | 1 d |

About 17–24 days. C is the largest and the riskiest: it moves the analyzers
across the patch / meta controller line.

## 10. Decisions for the owner

1. **Analyzers in the patch (§5).** This overturns D9 and plan 99's "switching
   patches never touches the analysis". Is losing analysis continuity across
   a patch change, for an analyzer the new patch doesn't hold, acceptable?
2. **OSC, MIDI-out and tape as patch nodes (§4).** Or should any of them be
   meta controller state, because they are the same across every look?
3. **Device settings (§6).** Are per-role settings files in the library the
   right home for calibration and display flips, or should they be part of
   the meta controller's state?
4. **Which output a display shows.** Is that a device setting (it stays with
   the projector), or part of the patch?
5. **Roles in existing patches.** Is rewriting hand-made roles to the
   catalog's names (§8.1) acceptable?
