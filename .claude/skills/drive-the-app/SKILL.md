---
name: drive-the-app
description: See a Hyperspace change working without a person at the Mac — render frames offscreen, drive the real panel with the mouse and keys by control id, capture both windows, cut a demo video. Use when asked to demo, screenshot, record or check by eye a change to the renderer or the panel, in a cloud session or on the Mac.
---

# Drive the app

Three tools, lightest first. Pick the one that answers the question; a
picture is not a test, so when an assertion can say it, write the
assertion.

## 0. The machine

On the Mac, `uv sync` and go. In a cloud session the setup hook
(`.claude/hooks/session-start.sh`, registered in `.claude/settings.json`)
makes the machine CI tests on. If it did not run:

```bash
apt-get install -y --no-install-recommends libasound2-dev libportaudio2 libgl-dev \
  libgl1-mesa-dri libglx-mesa0 libegl1 xvfb xauth fonts-dejavu-core glslang-tools
export UV_NO_GROUP="hands dream"     # keep it set: `uv run` re-syncs the groups otherwise
cd hyperspace-python && uv sync --locked
Xvfb :99 -screen 0 1920x1080x24 & export DISPLAY=:99
```

The fast tier (`uv run pytest -q`) is green there; a red test is yours.

## 1. Pictures of the renderer: offscreen

`moderngl.create_context(standalone=True)`, a framebuffer, `Renderer.draw`
with `t_now` pinned — no window, no panel, deterministic. For a strip of
states or a quick look at a layout. Examples: `tools/instances_shots.py`,
`render.render_offscreen`. Advance rotation with `ViewState.integrate(dt)`
yourself, at the video's frame rate.

## 2. A panel control in a test: `tests/ui_driver.py`

The headless rig (`tests/support/ui_shell.build_rig`) plus a `Driver`:

```python
d = Driver(step=lambda: shape_frame(r.panel))   # the shape node selected: its panel
d.record(monkeypatch.setattr)            # notes every widget's rect by its id
d.run(d.click("view.inst_fit"), d.park())
d.run(d.pick("view.inst_layout", NAMES.index("FCC")))
d.run(d.enter("view.instances", 12))
```

`tests/panel/test_widgets_write_the_base.py` is the worked example. Prefer it to a new
`_click` helper and a hand-wrapped widget in a test file.

## 3. The whole app: `tools/app_driver.py`

```bash
uv run python tools/app_driver.py tools/drive_instances.py --out <scratch>/run
```

An engine (`--engine --no-panel`, a runtime folder of its own) and a panel
process, the two as they run for a person. A script `script(d, panel, h)` of
the same `Driver` actions is stepped once a panel frame; every 2nd frame of
each window lands in `<out>/<window>/NNNNN.png` (the panel's `controls`, the
engine's output windows, each numbered by its own process), with `frames.json`
(frame, window, mouse — imgui draws no cursor, so overlay one from it) and
`report.json`. `tools/drive_instances.py` is the worked example.

- **Edit as a panel does**: `yield from h.set(pid, value)`, `h.add(kind)`,
  `h.wire`, `h.unwire`, `h.load(name)`, `h.send(Command(...))`.
- **What only the engine can do** (a stand-in device, a pilot that writes
  every frame, a check of engine state) is a function `fn(e, ...)` of the same
  script file: `got = yield from h.engine("fn", ...)` runs it in the engine's
  process after a frame (`e.host` is `app.Host`, `e.state` lasts the run), and
  a generator is stepped once a frame. `h.start` does not wait for it.
  `tools/drive_node_mode.py` and `drive_flight.py` show it.
- `uv run python tools/control_shots.py [--mod | --bands | --hands] --out <dir>`
  pictures each page of the panel.
- Off macOS there is no Syphon: the panel draws a checkerboard where it shows
  the engine's pictures (backdrop, thumbnails, inset). The engine's window
  frames are the real picture.

## 4. A panel on an engine that runs: `tools/panel_harness.py`

```sh
uv run hyperspace engine start
uv run python tools/panel_harness.py tools/drive_panel_pages.py --out <scratch>/pages
uv run hyperspace engine stop
```

The same harness and `script(d, panel, h)`, joining the engine that runs,
beside its own panel: `h`'s `section`, `select`, `chord`, `shot` and `watch`
(what flickers), with timings in `report.json`. Use it for first opens, reads
that block and pictures that drop out on a running show's engine.

- It joins that engine, with this user's library. Look, don't edit,
  unless the engine is one you started on a home of your own
  (`HYPERSPACE_HOME`, `HYPERSPACE_ENGINE`).
- A real window on the primary screen: ask before opening one on a Mac in use.
- A chord goes to the panel's key reader, past macOS. A file drop and a native
  dialog are not driven.

## Driving rules

- **Find controls by id**, never by coordinates: the text after `##` —
  the param id for everything `ui.py` draws for a param; a side pane
  view's chip is `pane.<key>`, the sections menu's chip `pane.sections`
  (its rows are `pane.<key>` too, once it is open). A missing id raises with what was
  drawn: read it, it names the right one.
- **There are no pages**: GRAPH is always drawn and the rest are
  sections of its side pane, shown one at a time.
  `panel.go_page(PAGE_KEYS.index("seq"))` shows one (GRAPH's
  slot is the selection); a node's panel is the selection, so
  `panel.select_graph_node("render:shape.1")` shows the shape's (its
  transform, spin, look, fractal and copies). Do that a frame or two
  before looking for its controls. A body can be taller than the pane: the
  driver's actions scroll a control into view first (`Driver.reveal`).
- **Menus and exact values by keyboard**: `pick` opens a combo and walks
  it with the arrow keys; `enter` Ctrl+clicks a slider and types (Cmd on a
  Mac, where imgui swaps the two: the driver sends `d.ctrl`). A tapered
  slider takes its detent, not its readout (`view.instances`: 153 is 299).
  `slide` is for showing a drag, not for landing a value.
- **Input lands a frame late**; every action yields between move, press
  and release. Do not set a value and read it back in the same frame.
- **`park()`** after an action, or a tooltip covers the next shot.

## A known start

- `app_driver.py` makes a fresh home (`--home` keeps one) whose
  `machine.json` names an empty library, `<home>/library`, and turns the
  dream off. Its meta controller has no devices of its own (no bridge, OSC,
  MIDI-out or recorded cloud). Devices are detected, never configured: the
  app lists whatever the buses report, which is nothing in a cloud session
  and whatever is plugged in on the Mac. A Leap is never listed, so no hands
  run.
- An empty library opens the default patch: a tesseract turning in the
  scene, no node placed on the canvas. A script loads or builds the patch
  it shows.
- To give a run a device the buses don't report, write it into the home
  before the run, with the app closed: a recorded point cloud is an entry
  of `meta.clouds` in `<home>/machine.json` (`tools/drive_body.py --home
  <home>` writes one); a stand-in controller is set up in the engine's
  process by one of the script's engine functions
  (`tools/drive_players.py`, `drive_node_mode_pad.py`).
- A loadable patch brings its own placement: set `shape.1.scale`, `yaw`,
  `pitch`, `position.x` / `.y` in the script before judging framing.
- Load a loadable patch with `yield from h.load(name)`.

## A video

```bash
ffmpeg -framerate 30 -i run/controls/%05d.png ...        # or compose frames in PIL first
ffmpeg -i in.mp4 -c:v libx264 -preset slow -b:v 3200k -pass 1 -an -f null /dev/null
ffmpeg -i in.mp4 -c:v libx264 -preset slow -b:v 3200k -pass 2 -pix_fmt yuv420p \
  -movflags +faststart out.mp4
```

Dense wireframes are noise to an encoder: constant quality made 270 MB of
2½ minutes; two-pass at ~3 Mbps made 60 MB that reads the same. Keep
videos out of the repository — send the file to the person.

## What a headless run cannot tell you

- **Speed.** Off the Mac, GL is Mesa's software rasteriser: the app's FPS
  readout (~20) and `PassTimer`'s GPU times say nothing about the show Mac.
  Measure CPU-side cost by stubbing the draw calls; leave frame rate to a
  hand check on the Mac (`docs/TESTING-GUIDE.md`).
- **Golden frames** run on "Apple M3 Max" only and skip elsewhere.

## Not this way

- **Dear ImGui Test Engine.** It is in imgui-bundle, and it drives widgets
  by label — but from Python only under imgui-bundle's own runners
  (HelloImGui, ImmApp): its scripts run on a second thread and need the GIL
  handed over from C++. Started from the app's own GLFW loop it deadlocks
  in the first `new_frame`. `ui_driver` is the stand-in.
- **Coordinates and feedback loops on sliders**: they miss by a row,
  overshoot, and break when the layout moves.

## A demo of an effect

`tools/distort_demo.py` is the worked example, and `docs/DISTORTION.md`
("Showing an effect") says why each part is there: one captioned segment
per idea, the real pass (`FxChain.run_one`) over the scene, the same pass
over a test card in the corner, a meter for whatever drives Amount, and a
contact sheet of one still per segment. Copy it for a new effect; send
the video with a table of the nodes and what was not checked.
