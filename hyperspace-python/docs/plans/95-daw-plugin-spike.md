# Plan 95 — the DAW plugin, a spike: the real panel in an FL Studio or Live plugin window

**Spike, planned** (2026-11-29). Nothing is built. Mac first; Windows later.
Size M: about a week to a week and a half of sessions, run on the owner's
Mac with FL Studio open as the live debug surface. If 95 is taken by the
time this is picked up, renumber it.

A spike answers questions; it does not ship. Its code lives on a spike
branch and in `prototypes/daw-plugin/`, and is not merged into the app.
What lands is the findings (S5), and the decisions they settle written into
`DECISIONS.md` by the plan that builds the plugin properly.

## The ask

The owner wants a DAW — FL Studio first, Ableton Live too — to be the
**host program** for Hyperspace, so automation clips, FL's virtual
controllers and Live's automation lanes and MIDI map drive any learnable
control in Hyperspace.

The UX, the owner's:

- **No window cycling.** With the plugin in a project, FL is the one
  program the performer looks at. The plugin's window, docked or floating
  in FL, shows **the Hyperspace control panel we have today** — not a
  reduced or rebuilt one. The visuals are the Hyperspace output windows, as
  now (the projector, a second screen).
- **Learn to host.** The gesture is the one Hyperspace and FL already share:
  right-click a param in the panel, pick **Expose to host** (working name),
  and it is now something the DAW can automate and link. In FL that means
  *Tools ▸ Last tweaked ▸ Create automation clip / Link to controller*
  works on it; in Live, *Configure*, the automation lanes and MIDI map do.
- **Virtual controllers.** FL's controller plugins (Fruity X-Y Controller,
  Envelope Controller, Peak Controller, Formula Controller…) and its
  *Link to controller* reach a Hyperspace param through the plugin.

## What the code has (read 2026-11-29)

- **The registry is the one surface.** Every settable thing is a `Param`
  with a stable id, a kind and a taper, so every continuous param has a
  0–1 face (`ARCHITECTURE.md` §3.1) — what a plugin parameter is. Params
  come and go at run time (`Registry.add` / `remove`, effect instances, up
  to 16 LFOs), and a plugin's parameter list is fixed when the host loads
  it: hence a fixed pool of **slots**, each mapped to a param.
- **Devices are the edge.** A new input or output is a `Device` and one
  line in the kind table, never an edit to `app.py`; the core imports no
  adapter (`DECISIONS.md`). A DAW connects only through optional devices.
  The plugin's Hyperspace half is a device: a feed or rows in, a sink out.
- **The DAW link today** is `bridge.py`: MIDI over an IAC bus, 16 `ext:`
  lanes in by pitch bend, sink rows out. It needs a lane Learned on both
  sides and has no window.
- **Learn and the param menu.** `ui.py` draws the right-click menu
  (`begin_popup_context_item`); `Panel._learn_sinks` is the model for a new
  submenu that lands a meta row at once (`Learn.learn_sink`).
- **The panel can already run without a person at it.**
  `tools/app_driver.py` runs the real app and captures the control window's
  frames as it swaps; `tests/ui_driver.Driver` feeds imgui synthetic input
  (`io.add_mouse_pos_event`, `add_mouse_button_event`, `add_key_event`,
  `add_input_character`). The remote panel is those two, live.
- **The control window** is a GLFW window sharing the root GL context
  (`app.py`, `ctrl_win`), drawn by `imgui_gl.ControlRenderer`
  (imgui_bundle's GLFW input, imgui's C++ OpenGL 3 draw). Its layout follows
  the window's size (`ui.panel_rect`). App shortcuts are polled from GLFW,
  not imgui (`app.py`'s `Keys`) — they will not see keys that arrive
  through the plugin.

## The design the spike tests

**Hyperspace stays its own process.** The plugin is thin native code in
the DAW's process. Running Python, GLFW and the renderer inside FL was
weighed and dropped: a host hands a plugin a native view to draw into on
the host's UI thread, GLFW cannot adopt a view it did not make, two plugin
instances would share one interpreter, and a Hyperspace crash would take
the DAW session with it.

```text
 FL Studio / Live (one process)                Hyperspace (its own process)
 ┌──────────────────────────────┐              ┌────────────────────────────────────┐
 │ plugin (VST3, JUCE)          │   pixels     │ control panel drawn into an FBO     │
 │  editor view ◀──────────────────── shm ─────│  (control window hidden)            │
 │  mouse / keys / text / size ───── socket ──▶│  → imgui io events                  │
 │  slots 1…N (host params) ◀──────▶ socket ──▶│  host device: slot ⇄ param rows     │
 └──────────────────────────────┘              │ output windows: the visuals, as now │
                                               └────────────────────────────────────┘
```

- **Pixels**: Hyperspace draws the panel into a framebuffer of the size
  (and scale) the plugin's view asks for, reads it back into POSIX shared
  memory, and bumps a frame counter. The plugin draws the newest frame on
  its view's vsync. Readback is the spike's road (simple, measurable); an
  IOSurface shared between the GL texture and a `CALayer` is the
  zero-copy road, taken only if S5's numbers say the readback costs.
- **Input**: one Unix domain socket, newline-delimited JSON for the spike:
  mouse position, buttons, wheel, keys with modifiers, text input, view
  size and backing scale, focus. Hyperspace feeds them to imgui the way
  `Driver` does, and does not read GLFW input for the panel in this mode.
- **Slots**: the plugin declares N automatable parameters, `Slot 1` … `Slot
  N`, each 0–1. Hyperspace owns the map slot → param id, names the slot
  after the param (the plugin asks the host to refresh the names), and
  sends edits back with begin / perform / end gestures so the host's
  *last tweaked*, automation record and *Configure* see them.
- **The plugin** is a VST3 audio effect that passes its audio through
  untouched, so it sits on any track in FL or Live. JUCE for the spike: it
  copes with FL's and Live's quirks, gives VST3 and AU from one project,
  and has the most worked examples. nih-plug (Rust) is the alternative if
  JUCE's licence or weight disappoints; Live has no CLAP, so VST3 is
  required either way.

## Build order

Each step ends with what the owner checks by hand at the Mac, in FL first.

### S0 — preflight: a JUCE plugin in FL and Live, and the keyboard (½ day)

Xcode, CMake and a JUCE checkout on the Mac. Build a stock JUCE audio
effect whose editor holds a text field, a slider and a key-event log.
Load it in FL and in Live.

**Checks.** It loads and its window opens docked and floating in FL. Typed
text reaches the field in FL and in Live; Space, Tab, arrows, Enter, Esc
and Cmd-shortcuts — which reach the plugin, which the host takes. This is
the riskiest unknown (hosts, Live especially, keep keys for their own
shortcuts), and it is cheap to learn first.

### S1 — the panel drawn offscreen and driven from outside (1–2 days)

In Hyperspace, a `--remote-panel <socket>` mode: the control window is
created hidden; each frame the panel draws into an FBO at the requested
size × scale, is read back into shared memory, and the socket's events go
to imgui. Proven first **without a DAW**, by a small Python viewer (a GLFW
window that shows the shared frame and forwards its own input), so the
Hyperspace half is debugged on its own.

**Checks.** The viewer shows the live panel; clicks, drags on a slider,
Ctrl/Cmd-click to type a value, the right-click menu, the node editor's
pan and drag, scroll, all work. Resizing the viewer relays the panel out
(`ui.panel_rect`). Retina is sharp. Readback time per frame, read off
SYSTEM's timings.

### S2 — the panel in the plugin window (2–3 days)

The JUCE plugin's editor is an `NSView` whose layer shows the shared frame
on vsync, and forwards mouse, wheel, keys, text and size over the socket.
The plugin connects to a Hyperspace already running in `--remote-panel`
mode; with none, the view says so (who launches whom is a question for
after, below).

**Checks.** In FL: the panel in the plugin window, driven entirely from
there, the control window never shown. Docked and floating, resized. What
S0 found about keys, confirmed on the real panel. Input-to-pixel latency
felt and measured (a timestamp through the round trip). Closing and
reopening the plugin window; quitting Hyperspace with the window open
(the plugin survives and says so).

### S3 — slots and Expose to host (2 days)

Eight slots. In Hyperspace, a spike device (`host`) holds the slot map and
the param menu gains **Expose to host ▸** (the next free slot, or a
chosen one). Values in from the host, edits out with gestures, slot names
out. Two readings of what an incoming host value does, switchable, because
which is right is the question the owner wanted the spike to answer:

- **A, the host writes the base**, as a desk fader does: a scene-setter
  row; a panel edit is sent to the host as a gesture and comes back as the
  value. This is how a plugin's own UI and its automation usually share a
  parameter.
- **B, the host is a performer**: a `position` row at depth 1 under the
  referee, writing the offset; the base is the panel's. Cheapest to try:
  it is the shape `ext:` and OSC axes already have.

**Checks.** In FL: expose `view.bright`; it appears as a named parameter;
move it in the panel, then *Tools ▸ Last tweaked ▸ Create automation clip*
— the clip plays it back. *Link to controller* from a Fruity X-Y
Controller and from a hardware knob. An automation clip and the panel
fighting: what each of A and B feels like. Undo in Hyperspace while
automation plays. In Live: the slot under *Configure*, automation lane
recorded from a panel drag, MIDI map. Whether each host shows a renamed
slot without reloading the plugin.

### S4 — stretch: the host's clock (½ day, only if S0–S3 ran to time)

The plugin sends the host's tempo, play state and beat position each
block; Hyperspace's tempo clock follows them. **Check:** an LFO synced to
tempo stays on the beat with FL's transport across a tempo change.

### S5 — findings (½ day)

`docs/plans/assets/95-daw-plugin/findings.md`: what worked in which host,
the keyboard map, latency and readback cost, A versus B as the owner felt
it, slot renaming per host, and a recommended answer to each open question
below — ready for the plan that builds the plugin properly to carry into
`DECISIONS.md`.

## Not in the spike

Windows (its pixel road is a shared D3D or GL texture, not IOSurface); AU;
IOSurface zero-copy unless S5 asks; the plugin launching Hyperspace; saving
the show in the DAW project; several plugin instances; app shortcuts that
`Keys` polls from GLFW; signing and notarising; DAW audio into
Hyperspace's analyzer through the plugin (worth its own plan: it would
replace a loopback device).

## Open questions the spike feeds

1. **Base or offset** for a host value (A or B above), and what the panel
   shows for a param the host owns.
2. **How many slots**, and whether a slot is chosen or the next free one.
3. **Lifecycle**: does the plugin start Hyperspace, attach to one running,
   or both; what one Hyperspace does with two plugin instances (two roles,
   by the device rule).
4. **The DAW project as the show's home**: does the plugin's saved state
   carry the show (or its name), so reopening the FL project restores the
   look and the slot map.
5. **Where Expose to host lives in the menu** beside Learn ▸ and Learn
   sink ▸, and whether exposing is one row both ways or a route plus a
   sink.
6. **The keyboard**: which keys the panel gets inside each host, and what
   replaces the GLFW-polled shortcuts there.
7. **The bridge's future**: whether `bridge.py`'s MIDI lanes stay for
   other programs once the plugin exists.
