# Hyperspace (Python)

The active re-platform of Hyperspace: a real-time 4D polytope visualizer with
audio-reactive rotation. Replaces the original single-file
[`hyperspace-web/`](../hyperspace-web/) version, which is preserved for
reference and used as the renderer test oracle.

## Get started

On an Apple Silicon Mac, clone the repository, open a coding agent (Claude
Code or the like) in it, and paste this:

```text
Get Hyperspace running on this Mac. Be brief: a line per step, no summaries.

1. Run `uname -sm`. If it does not print `Darwin arm64`, stop and warn me that
   Hyperspace runs only on Apple Silicon Macs. Do nothing else.
2. Make sure these exist, installing only what is missing:
   - Xcode Command Line Tools (`xcode-select -p`; else `xcode-select --install`
     and wait for me to finish its dialog)
   - Homebrew (`brew --version`; else give me the install command from brew.sh
     to run myself)
   - uv (`uv --version`; else `brew install uv`)
3. `cd hyperspace-python`. If `/Applications/Ultraleap Hand Tracking.app`
   exists, run `uv sync`. If not, run `uv sync --no-group hands`.
4. Start the app in the background: `uv run --no-sync hyperspace --laptop`.
   A render window and a control window should open. If it exits or logs an
   error in its first 15 seconds, show me the error and fix it.
5. Tell me in three lines or fewer: what you installed, that it is running,
   and that SYSTEM → Setup & files → Cheat sheet shows the keys. Work only in
   `hyperspace-python/`; the repository's other folders are not part of the app.
```

By hand, the same thing:

```bash
xcode-select --install          # once; skip if already installed
brew install uv
cd hyperspace-python
uv sync --no-group hands        # plain `uv sync` once Ultraleap Hand Tracking is installed
uv run --no-sync hyperspace --laptop
```

Optional, for the Mandelbrot effect: `brew install rust`, then
`tools/build_mandel.sh`. It compiles the search that keeps a deep view on its
landmark; without it the app does the same search in Python, slowly enough to drop a
frame. Run it again when a pull changes `native/hs_mandel/`.

Optional, for the Kinect's body fit: the same Rust, then `tools/build_body.sh`.
It compiles the work of fitting a skeleton to each cloud; without it the app does
the same work in Python, about five times slower and too slow for the sensor's 30
a second in the harder poses. Run it again when a pull changes `native/hs_body/`.

The `hands` group compiles against Ultraleap Hand Tracking, so a plain
`uv sync` (and a plain `uv run`, which syncs first) fails on a Mac without
it. Everything but the hands runs without that group.

## An app to give someone

`uv run python tools/make_dist.py` on an Apple Silicon Mac builds
`dist/Hyperspace.dmg`, and the `app` workflow keeps one for every change to the
build. It needs no Python, Homebrew or download on the Mac that runs it. It is
not notarised, so after dragging it to Applications, run this once there:

```bash
xattr -dr com.apple.quarantine /Applications/Hyperspace.app
```

Its log is `~/Hyperspace/app.log`. Dream has GoogLeNet alone, and the
Ultraleap hands are left out.

## Quickstart

Requires macOS on Apple Silicon with [`uv`](https://docs.astral.sh/uv/)
installed (`brew install uv`). Setting up a new Mac — microphone permission,
capturing the Mac's own sound, the APC40, the Ultraleap hands, FL Studio
over IAC, a second screen — is [`docs/SETUP.md`](docs/SETUP.md).

```bash
uv sync --no-group hands   # plain `uv sync` once Ultraleap Hand Tracking is installed
uv run --no-sync pytest -q       # the test suite
uv run --no-sync hyperspace      # opens the render window and the control window
uv run --no-sync hyperspace --laptop   # no projector: the render output stays a plain window
```

### The engine in the background

One engine per user can run with no one at the panel: started from a
terminal, it serves the control API (Telephone, the command line) and goes
away when told. Its runtime files (the lock, `engine.log`, `control.json` and
`owner.json`) are in `~/.hyperspace/control`: written when it starts, removed
when it stops, never edited.

```bash
uv run hyperspace engine start --no-window   # no window shown; output 1 is drawn all the same
uv run hyperspace engine status              # its pid, its endpoint, who is connected
uv run hyperspace load --air kinetic/kinetic-tunnel   # on air; with no --air, onto the deck off air
uv run hyperspace set kaleido.1.zoom 40%     # 40% a norm, a number its own units, a word a choice
uv run hyperspace record --format hd --for 30s
uv run hyperspace publish syphon on          # output 1 as a Syphon server, this run
uv run hyperspace engine stop
```

Each verb prints the engine's answer and exits 0 when it landed, 1 when
the engine refused it (in its own words), 3 when no engine runs. Without
`--no-window` the engine is the app with its windows, serving the same.
On a Mac the engine needs someone logged in at the Mac even with no window
shown: started over SSH with no one logged in, it says so and does not start.

The manual — every config key, page, key binding, the APC40 map, the
files the app keeps in `~/Hyperspace` — is
[`docs/ENGINEERING.md`](docs/ENGINEERING.md).

### Dream worker

The look-back's Deep Dream worker is part of the app: `uv sync` installs
torch with everything else, and `dream.enabled` in `~/Hyperspace/machine.json`
defaults to on. The
pretrained weights are read from `~/Hyperspace/weights`, else torch's hub
cache, and downloaded there on first use. If the worker cannot start the
app runs the echoes alone and says why — the red banner at the bottom of
the control window, the SYSTEM page and the LOOKBACK page. Turn it off
with `"dream": {"enabled": false}` in `machine.json`, with the app closed.

### When the render freezes

The app keeps `~/Hyperspace/stall.log`: a 2 s stall of the whole loop, a
render draw that raised, a render output that stopped presenting for 2 s
while the panel runs, and a frame that began on a stranded framebuffer
each append every thread's stack, with the time and the loaded preset.
`kill -USR1 $(pgrep -x Hyperspace)` from another terminal dumps
on demand. The process is named Hyperspace, so
`pkill -x Hyperspace` quits it; the Dock still calls it python.
`uv run python tools/make_apps.py` builds the Mac app bundles, which give the
engine and the panel their own names and icons in the Dock: the engine's process
is then `Hyperspace Engine` (use that name in the two commands above) and the
panel's is `Hyperspace Controls`. Build again after moving the checkout or changing the
Python version; `--remove` goes back. The SYSTEM page shows the log's line once it has entries; a
live render error is a red banner at the bottom of the control window.

## Layout

- `hyperspace/` — the package, one process. In the middle, the parameter
  registry (`params`, `tapers`) that every input path drives; around it
  the routing table (`routing`, the referee and the per-frame modulation
  pass; `learn` holds an armed Learn for MIDI and hands alike), the
  sources (`audio` + `analysis` + `analyzer` + `bands`; `lfo` + `tempo`;
  `modbank`, `envelope` and `sequencer`, the envelopes and the step
  sequencer;
  `hands/`; `bridge`), the input adapters (`midi` + `apc40`, `gamepad`),
  the render stack (`geometry`, `view`, `render`, `glsl`, `fx`, `lookback`,
  `dream`, `overlay`, `shaders/`), the panel (`ui`, `ui_bands`,
  `ui_routing`, `ui_feel`, `ui_graph`, `ui_lfo`, `ui_seq`, `ui_fx`, `ui_lookback`, `ui_loadable`,
  `hands/panel`, `control`), the devices (`devicecatalog` and `detected`,
  which find them; `devices`, which runs them; `devicesettings`), the library
  and this Mac's store (`library`, `machinestore`, `metastore`, `config`)
  and the host (`app`, `hotreload`). Who owns
  what and who may write a parameter: [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
- `tests/` — pytest suite plus committed `golden/` traces recorded from
  `hyperspace-web/hyperspace.html` (the oracle for geometry and audio
  parity) and `legacy_chain.py`, the frozen six-band chain the analyzer
  follows within the parity tolerance (DECISIONS, Audio).
- `tools/` — `record_golden.py` (re-records goldens via Playwright against
  the HTML oracle), `compare_render.py` (side-by-side diff),
  `gen_test_audio.py`, `midi_probe.py` (echoes what a controller sends;
  lights an APC40), `hands_probe.py` (every hand axis live; `--calibrate`
  sweeps the box), `device_probe.py` (every device each bus reports, as
  the device catalog reads it), `control_shots.py` / `fx_shots.py`
  (screenshots for the docs), `dream_bench/`, and the two benchmarks:
  `bench.py` (the engine and the panel) and `bench_hw.py` (the dream, Vision,
  cameras, Syphon and recording, on the Mac's own hardware); when to run
  which is in [`ENGINEERING.md`](docs/ENGINEERING.md) §16.
- `docs/` — [`SETUP.md`](docs/SETUP.md) a new Mac,
  [`ENGINEERING.md`](docs/ENGINEERING.md) the manual,
  [`ARCHITECTURE.md`](docs/ARCHITECTURE.md) the structure,
  [`DECISIONS.md`](docs/DECISIONS.md) and
  [`DECISION-REGISTER.md`](docs/DECISION-REGISTER.md) the reasons,
  [`TESTING-GUIDE.md`](docs/TESTING-GUIDE.md) what a person still has to
  check, [`AUDIT-2026-09.md`](docs/AUDIT-2026-09.md) the open findings,
  [`AUDIT-STRUCTURE-2026-10.md`](docs/AUDIT-STRUCTURE-2026-10.md) a dated record of the code's shape,
  and [`plans/`](docs/plans/) short records of what each recent plan built
  and the numbered hand checks.

## Re-recording golden traces

The `record_golden.py` and `compare_render.py` tools drive
`hyperspace-web/hyperspace.html` in headless Chromium. To run them:

```bash
uv run playwright install chromium   # one-time, ~150 MB
uv run python tools/record_golden.py
```

Consuming committed traces (which `pytest` does) needs neither Playwright nor
Chromium.

## Operating it

Everything the panel can set is a named parameter in `hyperspace/params.py`
(`shape.1.bright`, `band.2.atk`, …). Keys, the gamepad, MIDI, the hands and
the analyzer's lanes all drive those parameters through one binding table
(`hyperspace/routing.py`), so any audio band, hand axis, LFO, envelope
or step-sequencer lane can modulate any parameter. The cheat sheet is in
SYSTEM → Setup & files; right-click any control in the panel to learn a desk
control or a hand onto it, or to unbind it.

A **loadable patch** is one whole performance moment — the look, its
routes, the APC40's preset layer and the macros — saved when you save it,
and a load replaces all of it without touching the **meta controller**:
whatever keeps running when the patch changes (tempo, the hands' feel, the
analyzers, the outputs, and the desk's pads, a bank of twenty-four loadable
patches that F1–F8 and the APC40's clip rows load). The meta controller is
this Mac's and saves itself, in `~/Hyperspace/machine.json`; there is
nothing to open or save for it. Devices are detected, never listed: a
supported unit plugged in appears on GRAPH and its rows play, unplugged
its node greys. Nothing ships with the app: the library is the owner's,
in the one folder `library.path` in `machine.json` names (the shared
Google Drive folder; unset, no patch is saved — never into
`~/Hyperspace`), as plain JSON the running app follows when you edit it.
A group (a spawnable patch) carries its analyzers to another Mac. The analyzer's
eleven presets are band module presets in `patches/band/`; copy them into
the library with `uv run python tools/copy_patches.py band`.

The control window is GRAPH, always drawn, with a side pane that shows
one section at a time — Output · View · Faces · Media · Camera · Lookback ·
FX · Audio · Analyzer · Routing · LFO · Seq · Hands · Loadable · System ·
Players · Playlist · Fractal — or the selected node's panel. The render
window is pure output; more render outputs,
overlay mode, the APC40's two layers and everything else are in
[`docs/ENGINEERING.md`](docs/ENGINEERING.md).
