# Setup — a new Mac

From nothing to a running Hyperspace, then each optional part. There is
nothing to list and nothing to open: a device is a device because it is
plugged in, and the meta controller saves itself. What a Mac keeps of its
own is one file, `~/Hyperspace/machine.json` (the home folder;
`$HYPERSPACE_HOME` moves it), and the app does not need it to exist: every
key has a default. The keys a person sets by hand are in its namespaces
`library` (`path`), `output`, `record`, `dream`, `style`, `trackpad`, `totem`,
`segment` and `poi`, and in `devices` (this Mac's settings for one unit).
**Edit `machine.json` with the app closed:** the app writes the file while
it runs and may write over an edit made meanwhile, and the SYSTEM page does
not edit these keys yet (DEBT `config-keys-not-on-the-system-page`). A value
that is not one is a note on the SYSTEM page and its default stands. Every
key is in [`ENGINEERING.md`](ENGINEERING.md) §5.

## The base

- **macOS on Apple Silicon.** The renderer needs OpenGL 4.1, which every
  Mac has; the dream worker runs on MPS.
- **Xcode Command Line Tools**: `xcode-select --install` (git, clang).
- **uv**: `brew install uv` (or uv's own installer). uv provides the
  Python `.python-version` pins and every dependency from `pyproject.toml`
  and the committed `uv.lock`; never pip into a global Python.

```bash
git clone <repo> hyperspace
cd hyperspace/hyperspace-python
uv sync --no-group hands   # everything but the hands
uv run --no-sync hyperspace   # opens the render window and the control window
```

On a machine with no projector or second screen — working on the panel,
the graph and the output preview from a laptop — launch with
`uv run --no-sync hyperspace --laptop` (or `--single`). Output 1 opens as a plain
window on this screen, never fullscreen or floated as the overlay at launch
(the panel and T still can), later outputs are not opened, the controls
come to the front, and this Mac's display rows (`devices.displays`) and its
remembered window spots (`machine.json`'s `windows`) are neither used nor
overwritten.

`uv sync` also fetches Ultraleap's `leap` wrapper from GitHub (pinned to
one commit in `pyproject.toml`) and compiles its `leapc_cffi` module from
`vendor/leapc-cffi` (upstream's at the same commit, patched to build
against whichever Ultraleap Hand Tracking is installed); they are imported
only when the hands run. They are the `hands` dependency group, and torch
the `dream` one: both on by default (`[tool.uv] default-groups`), so plain
`uv sync` installs them; CI leaves them out (`ENGINEERING.md` §16, "CI").
To check the build: `uv run --no-sync pytest -q`.

The `hands` group compiles against Ultraleap Hand Tracking, so on a Mac
without it a plain `uv sync` fails with "No LeapC library found". Until it
is installed ("The Ultraleap hands" below), sync with
`uv sync --no-group hands` and run every `uv run` command here with
`--no-sync`, as `uv run --no-sync hyperspace`: a plain `uv run` syncs every
default group first. Everything but the hands runs without that group.

**Microphone permission.** The first time you press M (or *Listen to
mic* on the AUDIO page) macOS asks whether the app that launched the
process — your terminal or editor — may use the microphone. Allow it. If
you denied it, the bands sit at nothing: turn it on in System Settings →
Privacy & Security → Microphone.

## A Mac that ran an older build

An older build kept its settings in other files (`config.toml`,
`bindings.json`, `hands.json`, an install in the library, a device list
both Macs shared). The app reads none of them: it refuses an old file in
words naming the one tool that lifts it. Run it **once on each Mac**, with
Hyperspace quit on both:

```bash
uv run python tools/migrate_library.py           # a dry run: says what it would do, writes nothing
uv run python tools/migrate_library.py --apply   # backs up the library and the home, then lifts them
```

It lifts this Mac's old files into its `machine.json` — the config into
its namespaces, the desk's rows into `meta.desk`, the Leap's calibration
into `devices.leap.calibration`, the display rows into `devices.displays`,
the install this Mac opened last into its meta controller — and brings the
library's patches to the schemas this build reads. A second run does
nothing. If it cannot tell whether Hyperspace is open, quit it and add
`--closed`. `--help` lists the rest.

## The dream

On by default. torch and torchvision are the `dream` dependency group,
on by default, so plain `uv sync` installs them. The first time the dream
runs it downloads the pretrained weights (VGG16, or GoogLeNet for some
layers) into `~/Hyperspace/weights` unless they are already there or in
torch's hub cache. If the worker cannot start, the dream passes its picture
through, the app says why on the red banner and the SYSTEM page, and the
dream's node says there is no worker. To turn it off, in `machine.json`:

```json
"dream": {"enabled": false}
```

## The Style

The Style effect uses the same `dream` dependency group. The first time one
draws, its network is downloaded (600 MB, kept as 44 MB) into
`~/Hyperspace/weights`; its strip says how far it is. With no internet, copy
another machine's `style.npz` there. To turn it off:
`"style": {"enabled": false}` in `machine.json`.

On a Linux desktop with an AMD card, `uv sync` installs PyTorch's build for
NVIDIA, which runs on the CPU there. Put AMD's in its place, from the ROCm index
PyTorch's own install page gives, and run `uv run --no-sync` from then on, or
the next sync puts the other back. The strip says "on the GPU" once it is right,
and `tools/style_bench.py` how fast.

## The Transfer

The Transfer effect is in the `dream` dependency group too. The first time one
draws, its network (3.7 GB) is downloaded from Hugging Face into
`~/Hyperspace/weights/transfer`; its strip says how far it is, and a download that
stops goes on from there the next time. With no internet, copy another machine's
`weights/transfer` there. Prepared clips go in `media-cache/transfer`, at most
`cache_gb` (40). To turn it off: `"transfer": {"enabled": false}` in `machine.json`.

An AMD card needs the PyTorch above. `tools/transfer_bench.py` says how fast it is.

## The segment

`uv sync` on macOS also installs `pyobjc-framework-vision` (and
`pyobjc-framework-coreml`), which the `segment` node's person mode uses:
Apple Vision on the Neural Engine. It is imported only when a segment first
needs it, inside the worker's first job. The first time a camera is opened
macOS asks whether the terminal may use the camera: allow it (System
Settings → Privacy & Security → Camera if you denied it); without it the
node says `no frame on channel a`. With `backend` set to `"torch"` (or on a
machine without Vision) the fallback is torchvision's LR-ASPP: the first
time it runs it downloads its weights (`lraspp_mobilenet_v3_large`, 13 MB)
into `~/Hyperspace/weights` unless they are already there or in torch's hub
cache, as the dream's are. Nothing to set by default; the keys, with their
defaults:

```json
"segment": {
  "backend": "auto",
  "weights_dir": "",
  "device": "auto"
}
```

`backend` is `"auto"` (Vision on macOS, else torch), `"vision"` or
`"torch"`; `weights_dir` is the torch backend's weights (`""` is the home's
`weights/`); `device` is the torch backend's (`"auto"` is MPS when there,
else the CPU).

## Devices: plug them in

Every device Hyperspace supports is a record in its catalog
(`hyperspace/devicecatalog.py`), and a unit that is plugged in is
recognised and listed by itself: on the SYSTEM page as a tile, on GRAPH as
a node. Plug it in before or after launching. Unplugged, it stays listed
for the run, its node greys and the rows on it rest until it is back.
Nothing about which devices exist is written anywhere.

**A device's role is what it is, the same on every Mac**: `apc40`,
`ddj-flx4`, `dualsense`, `xbox`, `kinect-360`, `kinect-one`,
`blackhole-16ch` …; a second unit of a role is `<role>-2`. A MIDI
controller, a gamepad, an audio input or a camera the catalog has no record
for still works, as its bus's generic device, under the slug of the name
the Mac gives it (a port called "Launch Control XL" is
`launch-control-xl`). A USB device no record names is not a device.

**Who plays which controller** is the PLAYERS section of GRAPH's side
pane: every listed controller is player 1's until someone drags it to
another player. That choice is this Mac's meta controller's, and saves
itself.

**This Mac's settings for one unit** go under its role in `machine.json`'s
`devices` namespace (a DDJ-FLX4's idle lights, a Kinect v2's pipeline).
None is needed to make a device work: with none, a unit runs on its
catalog record's defaults.

**A device the catalog does not know yet** needs a record made from a real
probe, never from a guess. With every device plugged in:

```bash
uv run python tools/device_probe.py --out probe.json
```

prints what each bus reports — MIDI ports, audio inputs, USB vendor and
product ids and serials, pads, cameras, displays — and the model and role
the catalog gives each unit today. Send the file with the request; the
catalog's records and `tests/fixtures/devices/found.json` are made from
such files. The catalog has no record yet for the Focusrite Scarlett or the
UA Volt (each runs as a generic audio input) and none for the Leap (below).

## The APC40

Plug it in (USB). Nothing to set: it is recognised by a MIDI port whose
name contains "APC40" and listed as `apc40`. The desk map is
[`ENGINEERING.md`](ENGINEERING.md) §8. At the desk:

- **Load a loadable patch**: tap a pad in clip rows 1, 4 or 5 (the bank).
- **Save** (the two-handed save): hold **SAVE** — track 8's clip-stop
  button, the last of the row under the grid — and tap a pad. An empty
  pad gets the live look as a new loadable patch; a filled pad gets a new
  one too (TRIP → TRIP 2) and its old one stays in the library. The pad
  blinks. Nothing is ever overwritten or trashed from the desk. Holding an
  empty pad alone also saves into it.
- **SHIFT** latches the second layer: the band strip on the device
  knobs, the hand feel and BPM on track knobs 1–5, the analyzer presets on
  clip rows 2–3, and the sound on the track faders (S1–S6 the bands'
  drive, S7 dynamics, S8 trim). Without SHIFT the knobs and track faders
  are the loaded patch's.
- **Points, lines, faces, rotate** are scene launch 1–4, the same with
  or without SHIFT. The **MASTER** fader is the master dim and the
  **crossfader** fades between the two decks, on both layers.
- **The track buttons, columns 1–6** (one per band): **select** (G7)
  opens that band's strip — the device knobs follow it under SHIFT;
  **solo** (G9) steps that band's transfer curve to the next one; **rec
  arm** (G10) resets that band. **◀ ▶** step the selected band.
- **QUANT** loads the next filled bank slot (the pad's B walks the
  library instead). **STOP ALL** resets every band to the selected scene;
  a second press within 8 s undoes it. **MASTER select** is overlay mode
  and **PAN** its click-through: both do nothing unless `machine.json`'s
  `output` namespace has `"overlay": true`.
- What each press did: the SYSTEM page's **desk log**. If the desk is
  switched off and on while the app runs it comes back in Akai's
  Generic mode (activator, solo and rec-arm latch on the device, track
  select does nothing); within a press or two the app sees a message only
  Generic mode sends and puts it back, and the desk log says so ("back in
  the app's mode"). The press that told it may be lost: press again.

To check the device without the app: `uv run python tools/midi_probe.py`.

## More MIDI controllers

**A second controller** (any knob box): plug it in. It is listed under its
port's name, as a generic desk the app sends nothing to. Right-click a
setting → **Learn desk** and turn one of its knobs. The APC40 keeps SHIFT
and every row it had; the second desk's rows carry its role
(`cc@launch-control-xl:0:21`).

**Idle lights.** A desk's `idle` setting makes its LEDs play an animation
while nobody is using it. It starts on its own once the desk has sent
nothing for `after` seconds, and stops the moment you touch anything. It
never runs while an app in `yield_to` is open (Rekordbox, by default) and
stops when one opens. When it stops, every light it drew goes dark. The
APC40 then redraws its own lights. A DJ app relights its own as its state
changes; on the DDJ-FLX4 a pad-mode press repaints the pads straight away.
In `machine.json`, under the desk's role:

```json
"devices": {
  "ddj-flx4": {"idle": {"lights": "ddj-flx4", "after": 30}}
}
```

All the keys, with their defaults: `"lights": "ddj-flx4", "after": 30,
"pattern": "wave", "each": 20, "shape": "Tesseract", "dither": false,
"yield_to": ["rekordbox"], "never": []`. `lights` is
`"ddj-flx4"` or `"apc40"`; the APC40's can say just `"idle": true`.
`pattern` is one name, a list played in turn (each for `each` seconds; the
next idle spell starts on the one after), or `"all"`:

- `wave` and `breathe`: a brightness per light;
- `wash` (a diagonal band), `ripple`, `wobble` (wiggly ripples), `heat` (a
  drifting heat map), `fireworks`, `hearts` (heart-shaped ripples),
  `heartbeat`, and `zoom` (the outline of `shape`, any shape the app draws,
  turning in 4D and growing from the centre): one animation over the whole
  desk.

On the APC40 the animations colour the clip grid green, yellow and red and
run across every button below it. The knob rings keep showing their values,
because drawing on a ring moves its knob. On the DDJ-FLX4 they run as shapes
in its one colour. `dither` flickers lights fast to fake the brightness in
between. `tools/idle_lights_demo.py` plays any of them on a desk with the
app closed. `never` lists lights to leave alone,
as a row's source names them without the role (`"note:0:11"` is deck 1's
play, `"cc:0:2"` its level meter). With `"yield_to": []` the animation also
runs while Rekordbox is open. Then put every light Rekordbox uses in
`never`, or the animation will cover them. The two apps can share the
device's ports, but each light shows whichever app wrote to it last.
`tools/flx4_led_probe.py` checks all of this on the hardware and writes a
report.

## A phone (OSC)

TouchOSC or any OSC app on the same Wi-Fi: set the app to send to the Mac's
address, port 9000. A phone is not plugged in, so nothing detects it: it is
one of the meta controller's own devices, under `meta.osc` in
`machine.json`, by its role, naming the addresses its faders and buttons
send. With the app closed:

```json
"meta": {
  "osc": {
    "phone": {"port": 9000,
              "axes": ["/1/fader1", "/1/fader2"],
              "hits": ["/1/push1"]}
  }
}
```

The faders are `phone:1/fader1` and `phone:1/fader2`, the button
`phone:1/push1`. Allow Python's incoming connections when macOS asks.
Right-click a setting → **Learn phone**, move a fader.

## Analyzers on an audio interface: groups

An analyzer listens to one audio input's channels and gives lanes
(`lane@kick:2`) that routes read. Analyzers belong to the meta controller,
so they keep running whatever patch is loaded, and they are carried
between Macs as a **group**: a spawnable patch in the library's
`patches/` with an `analyzers` key, beside its look:

```json
"analyzers": {
  "kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]], "name": "kick",
           "tuning": {"gain": 0.9}},
  "vox":  {"source": "blackhole-16ch", "taps": [[9, 0.5], [10, 0.5]]}
}
```

`source` is the role detection gives the interface on every Mac (never a
Mac's own name for it): its catalog model's (`blackhole-16ch`), else the
slug of its name (a Scarlett 18i20 is `scarlett-18i20`; `tools/device_probe.py`
prints it), or an engine source (`mic`, `file`, `mix`, `audio`);
`taps` its channels from 1 with a gain each, `tuning` the analyzer's own
settings. Spawn the group on GRAPH and each analyzer lands in the meta
controller under its id; spawning it again replaces those analyzers
without asking. **Update patch** writes them back as they run. Check a group
with nothing plugged in:

```bash
uv run python tools/group_check.py patches/audio/my-band.json
```

No catalog record is needed for a group to work on an interface; a record
adds a name and an input count that the check holds the taps to.

## Rekordbox's tempo

Press **Link to Rekordbox** under the tempo block. Hyperspace reads
the tempo and the playing time off Rekordbox's window, so Rekordbox needs no
setting, but macOS must allow it: System Settings ▸ Privacy & Security ▸
Accessibility, then turn on Hyperspace (or the terminal that started it). The
row names the deck it follows. "tempo only" means the track's beatgrid was not
found, or the deck has only just started. Press **one** on the downbeat to
place bar 1.

Use a 2-deck layout. Keep Rekordbox's window open. If the row says it can't read Rekordbox, close
any dialog or menu there.

Rekordbox is read on a Mac. One playing on another Mac is followed once that
computer is paired (`hyperspace sources`): the same button, and the row names
the computer.

## Stage lights

In the panel, open OUTPUT and scroll to **lights**. Under **rig**, add a link:

- **sACN** or **Art-Net** over the network: pick the universe, and give the
  node's IP or leave it blank to reach every one.
- **DMX (USB Pro)**: an Enttec DMX USB Pro or an adapter that speaks its
  messages; give its device, `/dev/cu.usbserial-…` (`ls /dev/cu.*`).

Then add its fixtures: the kind, the channel its address starts at, and a
group from 1 to 4. A patch sets the patch colour and each group's brightness;
a group can take its own colour. Route an LFO, a band or `tempo.clock:beat`
onto any of them as onto any param. **Master** and **Blackout** hold across
patches.

A link that **receives** makes its first 32 channels into sources: Learn a
param, then move a channel on the console.

## The Ultraleap hands

The Leap is listed while Ultraleap's tracking service sees it. Its
options and its calibration are this Mac's device settings,
`devices.leap` in `machine.json`. `tools/hands_probe.py` reads it without the
app.

1. Install **Ultraleap Hand Tracking** for macOS and check its control
   panel sees the camera. The `leap` wrapper loads its library from
   `/Applications/Ultraleap Hand Tracking.app/Contents/LeapSDK`; if it is
   installed elsewhere, set `LEAPSDK_INSTALL_LOCATION` to that `LeapSDK`
   folder in the shell that launches the app. The tracking *service* must
   be the app's; the `leapc_cffi` the app ships is not used — `uv sync`
   builds our own for this project's Python, and it is found first on
   `sys.path`. The
   build finds whichever Gemini version is installed, 5 or 6 (the highest
   `libLeapC.<N>.dylib` in the app's `LeapSDK/lib`, else
   `libLeapC.dylib`), and stages that library inside the built package,
   so no environment variable is needed. If `uv sync` fails with "No
   LeapC library found", Hand Tracking is not installed where the build
   looks: install it, or for an SDK in an unusual place re-run `uv sync`
   with `LEAPSDK_INSTALL_LOCATION` set to its `LeapSDK` folder (or
   `LEAPC_LIB_OVERRIDE` / `LEAPC_HEADER_OVERRIDE` naming the library and
   `LeapC.h` files themselves). An `ImportError: Cannot import leapc_cffi
   … Unknown error` at hands start-up means our build is missing from the
   environment and Python fell back to the app's copy (re-run `uv sync`):
   an older Hand Tracking app ships only a Python 3.8 build of it, which
   this project's Python cannot import. If you upgrade Hand Tracking (say 5
   to 6), re-run `uv sync --reinstall-package leapc-cffi` so the module is
   rebuilt against the new library.
2. Only if the camera looks down from above, in `machine.json`:

   ```json
   "devices": {"leap": {"mode": "screentop"}}
   ```

   (`"desktop"`, the default, looks up.)
3. Check the axes live: `uv run python tools/hands_probe.py`.
4. Calibrate once in the place you will play: `uv run python
   tools/hands_probe.py --calibrate 20` (or, once the Leap is listed, the
   HANDS page's **calibrate 20 s**), moving both hands through everything
   they should reach, with nobody else in view. This writes
   `devices.leap.calibration` in `machine.json`.

Only the desktop mode's axes have been measured; with `screentop` or
`hmd` and the hands drawn, the HANDS page says so.

## The Reverb G2 controllers

HP Reverb G2 motion controllers, without the headset, through a **TP-Link
UB500** USB Bluetooth dongle (Realtek RTL8761B, USB id `2357:0604`). The
probe below reads them; the app does not list them. macOS's own Bluetooth
cannot pair them: do not pair them in System Settings.

1. Plug the dongle in, away from USB 3 ports and cables if it can be (a
   short USB 2.0 extension helps). macOS leaves it alone; System Settings
   still shows only the Mac's own Bluetooth.
2. Fetch the dongle's firmware, once per Mac:
   `uv run python tools/wmr_bumble.py --fetch-firmware`.
3. Close any other program that has the dongle open (one at a time), then
   pair each controller once. Start the probe first:

   ```bash
   uv run python tools/wmr_probe.py --dongle usb:2357:0604 --list --scan-s 180
   ```

   then turn the controller on (hold the Windows button), take off the
   battery cover and hold the small button near the wrist strap until the
   ring flashes half on, half off. The probe pairs it and prints its name.
   Do the other one the same way.
4. From then on a controller needs only waking (the Windows button, or
   picking it up) after the program that reads it has started; it
   connects by itself. Each sleeps after lying still for a while.
   The pairing lives in `~/Hyperspace/reverb-g2-keys.json` and
   `reverb-g2-keys-names.json`; delete both to pair again from scratch.
5. Check them live: `uv run python tools/wmr_probe.py --dongle
   usb:2357:0604 --want 2` (a line a second per controller; Ctrl-C ends it
   and prints the timing). `--check --side left` walks one through every
   control.

## The Xbox 360 Kinect

It needs its 12 V adapter and `brew install libfreenect`. Logitech G Hub
claims its camera, and the app then says another app holds the Kinect. Killing
`lghub_agent` alone does not last, because G Hub's tray starts it again; stop
the tray's launch agent first, and load it again afterwards:

```bash
launchctl bootout gui/$(id -u)/com.logi.ghub; pkill -x lghub_agent
launchctl bootstrap gui/$(id -u) /Library/LaunchAgents/com.logi.ghub.plist   # G Hub back
```

## The Kinect v2

An Xbox One Kinect needs the **Kinect Adapter for Windows** (its power and a
USB 3 plug) on a USB 3 port on the Mac itself, never through a hub; it runs
on a USB-C port of an M3 Max MacBook Pro. It shows in System Information as
"Xbox NUI Sensor" (`045e:02c4`, or `045e:02d8` for the Kinect for Windows v2)
at 5 Gb/s, behind two "NuiSensor Adaptor" hubs. Build the driver once per Mac:

```bash
tools/build_freenect2.sh      # libfreenect2 and hs_freenect2, into vendor/freenect2-shim/out/
vendor/freenect2-shim/out/bin/Protonect cl -frames 300   # libfreenect2's own test on OpenCL: its decode times, no viewer
```

The script installs what it needs with Homebrew. libfreenect2 is built
without OpenGL (it opens only on the main thread), so Protonect has no
viewer. Then plug the sensor in: it is listed as `kinect-one` (a second as
`kinect-one-2`), each told apart by its USB serial, so a replug keeps its
role. An adaptor with no sensor behind it is said on the SYSTEM page. Its
`pipeline` setting stays at `"auto"` (OpenCL, then the CPU) unless
`devices.kinect-one.pipeline` in `machine.json` says otherwise.

Select its node on GRAPH for its pane; a cloud node set to `kinect-one`
draws it. Its video switches at once (the colour stream runs from the
start); restart and reconnect each hold its pictures about 5 s: on macOS
every close reboots the sensor. `tools/kinect2_probe.py` says what the
sensor does on this Mac (its steps are in its `--help`). An Xbox 360 Kinect
is `kinect-360`, seated by its place in libusb's order.

## FL Studio (or another DAW) over the IAC bus

1. Audio MIDI Setup → MIDI Studio → **IAC Driver** → tick "Device is
   online". For lanes both out and in, add a second bus: IAC echoes, so
   `in` must never be the bus `out` sends to.
2. The bridge is one of the meta controller's own devices, `meta.bridge` in
   `machine.json`. With the app closed:

   ```json
   "meta": {
     "bridge": {"out": "IAC", "in": ""}
   }
   ```

   `out` is a substring of the bus name the lanes go out on; `in` a second
   bus's name to take lanes in as `ext:0`, `ext:1` …. The rest of its keys
   are in [`ENGINEERING.md`](ENGINEERING.md) §5.

3. In FL Studio take the IAC bus as a MIDI input. By default lane *i* is
   pitch bend on channel *i* + 1 (`"encoding": "cc14"` sends CC pairs
   instead). The bridge's tile on the SYSTEM page shows the port and a
   rising count of messages sent.

What goes out is the meta controller's sink rows (`meta.desk`): the first
launch with the bridge there writes its `send` list (every lane of the
analyzer, by default) as rows once, with a note, and from then on the rows
say. Send any setting out too: right-click it → **Learn sink ▸** → a port
(`bridge:6 · pitch ch7`); the ROUTING page's **sinks** section lists,
switches and removes them.

## A second screen (or more)

Which display shows what is this Mac's: a row per display, chosen on the
OUTPUT page and kept in `devices.displays` — its target (`output.N`, the
control window, or nothing), fullscreen and flips. A display plugged in or
unplugged while the app runs takes or gives back its job with no restart.

On a Mac with no rows yet, the `output` namespace seeds them at the first
launch: one entry per render output, up to four, by output number; the
first is output 1 (it sets the frame's size and paces the loop):

```json
"output": {
  "screens": {
    "1": {"name": "glass", "monitor": 1, "fullscreen": true},
    "2": {"name": "projector", "monitor": 2, "fullscreen": true}
  }
}
```

`monitor` is a screen's exact name (`"MStar"`, `"MStar #2"` for the second
of two), its index (the primary is 0), or -1 for where the window was last.
Once the rows exist the seed is not read again. The OUTPUT page lists each
output and what it shows. Details and the per-output switches are
[`ENGINEERING.md`](ENGINEERING.md) §14.

## Share loadable patches with someone

Two people (or two Macs) can have the same library: whatever either saves
shows up on the other. The shared folder is the **only** place loadable
patches and groups are saved: with no `library.path` in `machine.json` the
app has no library at all — it lists nothing and refuses every save, saying
so in red — and it never saves one into `~/Hyperspace`. A fresh library is
empty: the app starts on a blank patch. The library lives in a cloud-synced
folder; each Mac's own state stays in its home (`~/Hyperspace`).

What is shared, in the library folder: `loadable/` (the loadable patches,
with their thumbnails), `patches/` (the groups and spawnable patches,
module presets such as `patches/band/` among them), `playlists/` and
`media/`. What stays on each Mac, in its home: `machine.json` — the meta
controller (its values, the desk's pads, its rows, the players, the
analyzers, the startup patch), this Mac's device settings and display rows,
the config, and what this Mac remembers (the patches loaded or saved last,
what a launch opens, the panel's settings, where the windows were); delete
a key, or the file, to forget it — and `navigation.json`, `trash/`,
`stall.log`, `weights/`, `media/` (this Mac's own files; shared media go in
the library's `media/`), `media-cache/` and `shape-cache/` (both made again
if deleted). Both Macs run the same build: a
file a newer build wrote is refused by an older one.

What a launch opens is each Mac's choice: SYSTEM → Setup & files → **a
launch opens** (it takes hold at the next launch). **The startup patch**
opens the meta controller's startup patch. **The latest patch** opens the
patch loaded or saved last on this Mac. **The start screen** opens the
startup patch and shows a start screen over the panel: the recent patches
with their thumbnails, a click opens one on air, Esc or a click beside it
closes it.

1. Make a folder in your cloud drive, shared with each other (for
   example `Dropbox/Hyperspace`). On iCloud, mark it "Keep Downloaded";
   on Dropbox, "Available offline". Evicted files are invisible to the
   app.
2. Quit Hyperspace on both Macs. Run
   `uv run python tools/move_library.py ~/Dropbox/Hyperspace` (whoever
   goes second keeps their own copy of any same-named file, and the
   tool says which). It then moves the home's copy aside, into
   `~/Hyperspace/old-local-library-<date>-<time>/`, so `~/Hyperspace`
   holds no library (`--keep` leaves it; nothing is ever deleted;
   `--dry-run` writes nothing).
3. Put the `"library": {"path": …}` line it prints into
   `~/Hyperspace/machine.json` (merged with what the file holds), then
   start Hyperspace.
4. If a "conflicted copy" shows up, load both, keep one, and delete the
   other.

If the folder is ever missing at launch (the drive not mounted), the app
says so, turns saves off and creates nothing: fix it and restart. Details
are in [`ENGINEERING.md`](ENGINEERING.md) §4, "The shared library".

## Re-recording the golden traces (rare)

Only to re-record the parity traces from the retired HTML app:

```bash
uv run playwright install chromium   # one-time, about 150 MB
uv run python tools/record_golden.py
```

Running the tests on committed traces needs neither.
