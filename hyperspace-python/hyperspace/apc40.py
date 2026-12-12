"""Akai APC40 (mk1) device profile — port name, power-up, LED rules, default map.

Numbers follow Akai's "APC40 Communications Protocol" (rev 1). Channels
are 0-based here; the eight track strips are channels 0–7. The protocol's
numbers, the LED velocities and the layout the panel draws live in the pure
leaf `apc40spec`, re-exported here.

Mode: on open the device is put in Alternate Ableton Live mode (0x42):
every button is momentary, no local banking, and every LED — button
colours and the knob rings — is host-controlled, which is what feedback
needs. On close it is returned to generic mode so it behaves as a plain
controller for the next program.

Controls (in):
  CC  0x10–0x17  device knobs 1–8 (channel = selected track in mode 0x41,
                 channel 0 in 0x42 — the map matches any channel)
  CC  0x30–0x37  track knobs 1–8            CC 0x07  track fader, ch = track
  CC  0x0E       master fader               CC 0x0F  crossfader
  CC  0x2F       cue level — relative, two's complement
  note 0x30–0x34 rec-arm · solo · activator · track select · clip stop, ch = track
  note 0x35–0x39 clip launch rows 1–5, ch = track
  note 0x51      stop all clips              note 0x52–0x56  scene launch 1–5
  note 0x5B–0x5D play · stop · rec           note 0x5E–0x61  up · down · right · left
  note 0x63–0x65 tap tempo · nudge + · nudge −
  note 0x3A–0x41 clip/track · device on/off · ← · → · detail · quant · overdub · metronome
  note 0x57–0x5A pan · send A · B · C        note 0x62  shift

LEDs (out): note velocity on the button's own note. Clip-launch grid:
0 off · 1 green · 2 green blink · 3 red · 4 red blink · 5 yellow · 6 yellow
blink. Every other button: 0 off · 1 on · 2 blink (`blink_of` turns a
row's "on" velocity into its blink; `filled_of` gives a clip pad's third
state — yellow, "something is here, not selected": a bank pad whose slot
holds a loadable patch that is not the loaded one). Knob rings: the knob's
own CC carries the value; CC number + 8 sets the ring style
(0 off · 1 single · 2 volume · 3 pan).

The default map's transport corner is the clock: TAP TEMPO taps
``tempo.tap``, NUDGE +/− step ``tempo.nudge`` by a hundredth of a beat,
METRONOME fires ``lfo.trigger`` — the global LFO trigger — and QUANT steps
the loadable patch bank. METRONOME's LED blinks on the beat through the ordinary ``led``
feedback: one row, no second binding on the note. A trigger's LED is its
press echo unless the param carries a light of its own
(``Registry.trigger(lit=)``), and ``lfo.trigger`` is declared with the
clock's ``on_beat`` — so midi.py's `_lit` reads the beat off the param
and the row stays a plain trigger row that Learn can move like any other.

Two layers under a latched SHIFT. Every MIDI row carries a
``layer``: none is **invariant** (the meta controller defines the control; one
meaning on both layers — the MASTER fader as the master dim, the crossfader
as the decks' (`META_CONTROLS`),
the bank's twenty-four pads — clip rows 1, 4 and 5 (`BANK_PADS`), each a
tap to load and, on an empty slot, a hold to save into it — SHIFT, the
clock and transport corner, OVERDUB as home, the track buttons, the render
toggles on scene launch 1–4 and SAVE on track 8's clip stop, which held
turns a pad's tap into a save into its slot), ``"global"`` is the
SHIFT layer
(the band strip on the device knobs, the hand feel and BPM on track knobs
1–5, the analyzer presets on clip rows 2–3, and the bands' post-drive, the
master dynamics and trim on the track faders), ``"preset"`` is the loaded
patch's own (the factory default below is what a fresh loadable patch
starts with; the track faders are a loadable patch's too, and the default
gives them nothing). A control with no row
on the layer that is up is dark and does nothing; midi.py dispatches and draws by those rules.

The sequencer page (seq_page.py) is not a layer: while SEND A
(invariant) has it up, its rows shadow clip rows 1–5, the clip stops and
scene launch 1–5 on both layers, invariant rows included; the rest of the
desk is as it was. Its lights are `SHADE`'s.

FINE is SEND B held: while it is down a knob moves its param
a tenth as far, and its LED is lit. It is the adapter's (`FINE`, midi.py),
not a map row, and gives way to any row the table puts on SEND B.

The device and track knobs are endless encoders whose position the host
sets with the same CC that draws the ring (`RING_REBASES_KNOB`), so a
knob continues from its ring after a layer switch or a load and needs no
pickup; the faders are real pots and keep soft pickup.
"""

from __future__ import annotations

import mido

from .apc40spec import (  # noqa: F401 — the protocol and the face, re-exported
    CC_CUE,
    CC_FADER,
    CC_MASTER,
    CC_XFADE,
    DEVICE_KNOBS,
    FIELD_ROWS,
    FIELD_Y,
    FINE,
    GREEN,
    GREEN_BLINK,
    LAYOUT,
    LAYOUT_H,
    LAYOUT_W,
    N_ACTIVATOR,
    N_ARM,
    N_CLIP,
    N_CLIPSTOP,
    N_CLIPTRACK,
    N_DETAIL,
    N_DEV_L,
    N_DEV_R,
    N_DEVICE_ON,
    N_DOWN,
    N_LEFT,
    N_MASTER_SEL,
    N_METRO,
    N_NUDGE_M,
    N_NUDGE_P,
    N_OVERDUB,
    N_PAN,
    N_PLAY,
    N_QUANT,
    N_REC,
    N_RIGHT,
    N_SCENE,
    N_SELECT,
    N_SEND_A,
    N_SEND_B,
    N_SEND_C,
    N_SHIFT,
    N_SOLO,
    N_STOP,
    N_STOP_ALL,
    N_TAP,
    N_UP,
    OTHER_BUTTONS,
    RED,
    RED_BLINK,
    RIGHT,
    RING_OFF,
    RING_PAN,
    RING_SINGLE,
    RING_VOLUME,
    SHADE,
    TRACK_KNOBS,
    YELLOW,
    YELLOW_BLINK,
    Control,
    blink_of,
    control_name,
    controls,
    filled_of,
    glyph,
    named,
    shade_of,
)

PORT_MATCH = "APC40"

# The desk's extension to the generic controller (as the DualSense Edge has
# its own): controls reserved for the meta controller, which no
# loadable patch may learn or bind, whatever the table holds on them. See routing's
# `is_invariant`; another desk like it names its own there.
META_CONTROLS = (f"cc:0:{CC_MASTER}", f"cc:0:{CC_XFADE}")

MODE_GENERIC, MODE_LIVE, MODE_LIVE_ALT = 0x40, 0x41, 0x42


def _mode(mode: int) -> mido.Message:
    # F0 47 <dev 7F> 73 60 00 04 <mode> <host version: maj min fix> F7
    return mido.Message("sysex", data=[0x47, 0x7F, 0x73, 0x60, 0x00, 0x04, mode, 1, 0, 0])


def enter() -> list[mido.Message]:
    return [_mode(MODE_LIVE_ALT)]


def leave() -> list[mido.Message]:
    msgs = [mido.Message("note_on", channel=ch, note=n, velocity=0)
            for ch in range(8) for n in range(N_ARM, N_CLIP[-1] + 1)]
    msgs += [mido.Message("note_on", channel=0, note=n, velocity=0)
             for n in range(N_CLIPTRACK, N_NUDGE_M + 1)]
    msgs += [mido.Message("control_change", channel=0, control=n + 8, value=RING_OFF)
             for n in (*DEVICE_KNOBS, *TRACK_KNOBS)]
    return [*msgs, _mode(MODE_GENERIC)]


# A desk that fell back to Generic mode.
# The APC40 starts in Mode 0 whenever it powers up ("The unit defaults to
# Mode 0 on startup", Akai rev 1), and a power cycle under a running app
# can keep the port, so the intro `enter` sends at connect is not sent
# again. In Mode 0 ("Mode 0 Button Type", Akai's inbound table) ACTIVATOR,
# SOLO, RECORD ARM, CLIP/TRACK, DEVICE ON/OFF, ◀ ▶, PAN and SEND A–C are
# toggles the device keeps (one message a press: note-on turning on,
# note-off turning off; a light the host sends sets that state), TRACK
# SELECTION and MASTER send nothing, and the device knobs and the eight
# device buttons send on the channel of the track the device selected
# itself. In Mode 2 every button is momentary and those send on channel 0.
# `fell_back` names the messages Mode 2 never sends — midi.py then sends
# the intro again; `in_channel` reads a device button on any channel as
# the one button it is.
MODE0_TOGGLES = frozenset({N_ARM, N_SOLO, N_ACTIVATOR, N_CLIPTRACK, N_DEVICE_ON, N_DEV_L,
                           N_DEV_R, N_PAN, N_SEND_A, N_SEND_B, N_SEND_C})
DEVICE_BUTTONS = range(N_CLIPTRACK, N_METRO + 1)     # banked by track in Mode 0 only


def fell_back(kind: str, channel: int, number: int, on: bool, held: bool) -> bool:
    """Is this message one the device sends only in Generic mode? A device
    knob or device button on a channel other than 0, or on a Mode-0 toggle
    a note-off with no press held (a release of nothing) or a note-on while
    its last press is still held (a second press with no release). `held`:
    a press on this control is waiting for its release. A button held down
    across a launch or a reconnect reads as one too; the cost is one more
    intro, which changes nothing in Mode 2."""
    if kind == "cc":
        return number in DEVICE_KNOBS and channel != 0
    if kind != "note":
        return False
    if number in DEVICE_BUTTONS and channel != 0:
        return True
    return number in MODE0_TOGGLES and on == held


def in_channel(kind: str, channel: int, number: int) -> int:
    """The channel a message is read on: a device button's is 0, whatever
    track a Mode-0 device had selected (Mode 2 sends them on 0; the map's
    rows name 0). Everything else keeps its own."""
    return 0 if kind == "note" and number in DEVICE_BUTTONS else channel


# Hardware assumption, not hand-checked: in mode
# 0x42 a ring CC sent to a device or track knob also re-bases the encoder,
# so its next turn continues from the value just drawn. midi.py catches a
# ring-feedback row at the value it sends when this is True; when False
# those knobs fall back to soft pickup like the faders.
RING_REBASES_KNOB = True


def is_relative(cc: int) -> bool:
    return cc == CC_CUE


def ring_setup(channel: int, cc: int, style: int) -> list[mido.Message]:
    """Messages that put a knob's ring in a style (0 turns it off)."""
    if cc in DEVICE_KNOBS or cc in TRACK_KNOBS:
        return [mido.Message("control_change", channel=channel, control=cc + 8, value=style)]
    return []


def feedback_for(kind: str, channel: int, number: int) -> dict | None:
    """What feedback a learned control can show, if any."""
    if kind == "cc" and (number in DEVICE_KNOBS or number in TRACK_KNOBS):
        return {"feedback": "ring", "ring": RING_VOLUME}
    if kind == "cc" and number in (CC_FADER, CC_MASTER, CC_XFADE):
        return {"feedback": None, "ring": 0}      # a pot: no light, the map's fader row
    if kind == "note":
        grid = N_CLIP[0] <= number <= N_CLIP[-1]
        return {"feedback": "led", "on": GREEN if grid else 1, "off": 0}
    return None


def degrees_of_freedom() -> list[tuple[str, ...]]:
    """What node mode fills (as `gamepad.degrees_of_freedom`), in order: the
    track knobs, the device knobs, the track faders. Knobs first, since a ring says
    where a param is and re-bases the knob onto it; a fader has to be brought to it.
    MASTER and the crossfader are the meta controller's (`META_CONTROLS`), and CUE
    is a relative encoder, so neither is here. Spelled as the factory rows are."""
    return [*((f"cc:0:{n}",) for n in TRACK_KNOBS),
            *((f"cc:*:{n}",) for n in DEVICE_KNOBS),
            *((f"cc:{k}:{CC_FADER}",) for k in range(8))]


# ---------------------------------------------------------------- default map
# rows in routing.Binding's JSON form: {"source": "cc:<ch|*>:<n>" /
# "note:<ch>:<n>", "target": param id, "op", …}; channel None = any

def _src(kind, number, channel):
    return f"{kind}:{'*' if channel is None else channel}:{number}"


def _cc(param, number, channel=None, *, ring=RING_VOLUME, **kw):
    b = {"source": _src("cc", number, channel), "target": param, "op": "abs",
         "feedback": "ring" if ring else None, "ring": ring}
    b.update(kw)
    return b


def _note(param, number, channel=0, *, op="toggle", on=1, **kw):
    b = {"source": _src("note", number, channel), "target": param, "op": op,
         "feedback": "led", "on": on, "off": 0}
    b.update(kw)
    return b


_KNOB_KEYS = ("trim", "exp", "trn", "pre", "post", "atk", "dec", "thr")
_BAND_PLANES = ("ZW", "XW", "YW", "XY", "XZ", "YZ")  # bands.BANDS[i].pl, SUB→AIR

G, P = "global", "preset"    # the layers; no layer = invariant

# The bank's pads: (note, channel) of slot k — clip row 1 is
# slots 1–8 (the F-keys' eight), rows 4 and 5 slots 9–24. Its length is the
# bank's size on the desk; a test pins it to library.SLOTS (this module
# imports nothing of the app's)
BANK_PADS: list[tuple[int, int]] = [
    *[(N_CLIP[0], k) for k in range(8)],             # row 1: slots 1–8
    *[(N_CLIP[3], k) for k in range(8)],             # row 4: slots 9–16
    *[(N_CLIP[4], k) for k in range(8)]]             # row 5: slots 17–24

# The fresh patch layer's device knobs: D1–D4, the scene
# params not on K1–K8 that act on every loadable patch whatever is switched on —
# the 4D perspective, the shape's turn about the world's up and right — and the face pattern (an
# enum on an absolute knob: it steps through the patterns). D5–D8 stay dark.
# A fresh loadable patch, a file with no `desk` key and every scene-only factory
# loadable patch get these; a loadable patch with knobs of its own replaces all eight
# (loadable.knob_desk)
SCENE = ("shape.1.depth4", "shape.1.orientation.y", "shape.1.orientation.x", "pattern.1.mode")

# The render toggles on scene launch 1–4: invariant rows, so
# points, lines, faces and rotate do the same on both layers and their
# LEDs always show the live state. A saved loadable patch whose desk
# carries those four rows has them dropped quietly at load
# (routing.RETIRED_DESK_ROWS)
TOGGLES = ("shape.1.points", "shape.1.lines", "shape.1.faces", "shape.1.rotate")

# The desk's SAVE button:
# (note, channel) of track 8's clip stop
SAVE: tuple[int, int] = (N_CLIPSTOP, 7)

# The track faders S1–S8: the channel of track
# fader k + 1 is k. On the patch layer they are each loadable patch's own targets,
# bound by its desk like the device knobs (`loadable.track_fader`); no row in
# this map, so no default is inherited and a loadable patch with no fader rows
# leaves them dark. Under SHIFT they are SHIFT_FADERS, the audio strip of the
# analyzer the desk controls (the lowest id's, `params.CTL`)
TRACK_FADERS = range(8)
SHIFT_FADERS = (*(f"band.ctl.{i}.post" for i in range(6)), "band.ctl.dyn", "band.ctl.trim")

DEFAULT_MAP: list[dict] = [
    # device knobs, global layer (SHIFT up): the open band strip, in panel order
    *[_cc(f"band.sel.{k}", cc, layer=G) for k, cc in zip(_KNOB_KEYS, DEVICE_KNOBS)],
    # device knobs 1–4, patch layer: SCENE; 5–8 dark
    *[_cc(t, cc, layer=P) for t, cc in zip(SCENE, DEVICE_KNOBS)],
    # track knobs, patch layer: the view faders (a fresh loadable patch's own eight)
    _cc("shape.1.bright", 0x30, 0, layer=P), _cc("shape.1.speed", 0x31, 0, layer=P),
    _cc("instances.1.count", 0x32, 0, layer=P), _cc("pattern.1.mix", 0x33, 0, layer=P),
    _cc("instances.1.amplitude", 0x34, 0, layer=P), _cc("instances.1.rate", 0x35, 0, layer=P),
    _cc("pattern.1.media_alpha", 0x36, 0, layer=P), _cc("shape.1.scale", 0x37, 0, layer=P),
    # track knobs 1–5, global layer: the hand feel and the clock
    # (the list is these rows, nothing else decides it); 6–8 are free, so dark and dead under SHIFT
    _cc("hands.smooth", 0x30, 0, layer=G), _cc("hands.response", 0x31, 0, layer=G),
    _cc("hands.catch", 0x32, 0, layer=G), _cc("hands.sel.return", 0x33, 0, layer=G),
    _cc("tempo.bpm", 0x34, 0, layer=G),
    # track faders S1–S8, global layer (SHIFT up): per-band output drive on 1–6, the
    # analyzer's dynamics and trim on 7–8 — the audio one latch away. On the patch layer the faders are
    # the loaded patch's (`TRACK_FADERS`): none here, so a fresh loadable patch and
    # every factory one leaves them dark. Soft pickup across the latch
    *[_cc(t, CC_FADER, i, ring=0, layer=G) for i, t in enumerate(SHIFT_FADERS)],
    # MASTER: the master dim — black (down, CC 0) ↔ full; the crossfader: the
    # decks', a DJ mixer's, deck 1 left ↔ deck 2 right (an analyzer's drive is
    # pre-show tuning, on its node's pane).
    # Invariant and reserved (`META_CONTROLS`), soft pickup like every fader, so one
    # parked away from the value does nothing until it is brought to it. That
    # CC 0 is the left end is not hand-checked
    _cc("output.dim", CC_MASTER, 0, ring=0),
    _cc("output.xfade", CC_XFADE, 0, ring=0),
    _cc("shape.1.form", CC_CUE, 0, op="rel", ring=0, layer=P),
    # SHIFT latches the layer (routing's `desk.shift`); its LED is lit while
    # the global layer is up
    _note("desk.shift", N_SHIFT),
    # track buttons, one strip per band
    *[_note("band.select", N_SELECT, i, op="set", value=i) for i in range(6)],
    *[_note(f"shape.1.plane.{pl}", N_ACTIVATOR, i, layer=P) for i, pl in enumerate(_BAND_PLANES)],
    *[_note(f"band.ctl.{i}.fn", N_SOLO, i) for i in range(6)],
    *[_note(f"band.ctl.{i}.reset", N_ARM, i) for i in range(6)],
    # clip grid: the loadable patch bank on rows 1, 4 and 5 (invariant: no layer,
    # so one meaning on both layers, no Learn takes a pad, no loadable patch maps
    # one) · the analyzer presets, the first eleven of the band presets' list
    # (global) · grid motion
    # (loadable patch). Shape selection left rows 4–5 for the cue knob above,
    # which reaches every shape
    *[_note("preset.select", n, ch, op="set", value=k, on=GREEN)
      for k, (n, ch) in enumerate(BANK_PADS)],
    # …and each bank pad held midi.HOLD_S on an empty slot saves the live
    # state there as a new loadable patch — the same row: `preset.select` carries
    # the hold (`Param.held`, midi.py). A filled slot is never written
    # over: the press loads it.
    # SAVE (the two-handed save): track 8's clip stop, held,
    # turns a bank pad's tap into a save into that pad's slot — an empty
    # one as the hold does, a filled one as a NEW loadable patch the slot then
    # points at (`Param.save_into`, midi.py `_save_tap`). Invariant: the
    # same on both layers, as the pads are. Clip stops 1–7 stay free
    _note("desk.save", *SAVE, op="momentary"),
    *[_note("band.preset", N_CLIP[1], k, op="set", value=k, on=YELLOW, layer=G)
      for k in range(8)],
    *[_note("band.preset", N_CLIP[2], k, op="set", value=8 + k, on=YELLOW, layer=G)
      for k in range(3)],
    *[_note("instances.1.motion", N_CLIP[2], 4 + k, op="set", value=k, on=RED, layer=P)
      for k in range(4)],
    # scene launch column: the render toggles, invariant (the same on both
    # layers, their LEDs the live state), and the view reset on the patch layer
    *[_note(pid, n) for pid, n in zip(TOGGLES, N_SCENE)],
    _note("shape.1.reset", N_SCENE[4], layer=P),
    _note("band.reload", N_STOP_ALL),
    # transport and the rest
    _note("audio.play", N_PLAY), _note("audio.stop", N_STOP), _note("audio.mic", N_REC),
    # the clock (tempo.py, lfo.py): TAP TEMPO taps, NUDGE ± shifts the downbeat
    # by a hundredth of a beat, METRONOME is the global LFO trigger — its LED
    # blinks on the beat (the trigger param carries the light; see the docstring)
    _note("tempo.tap", N_TAP), _note("tempo.nudge", N_NUDGE_P, op="step", value=1),
    _note("tempo.nudge", N_NUDGE_M, op="step", value=-1),
    _note("lfo.trigger", N_METRO), _note("preset.next", N_QUANT),
    # OVERDUB is home: it loads the loadable patch the
    # show's startup loadable patch. No layer, so invariant — the same on both layers, no
    # Learn takes it, no loadable patch maps it. Lit while the show names a
    # startup loadable patch (the trigger param carries the light, as METRONOME's does)
    _note("preset.home", N_OVERDUB),
    _note("shape.1.bright", N_UP, op="step", value=3, layer=P),
    _note("shape.1.bright", N_DOWN, op="step", value=-3, layer=P),
    _note("band.select", N_RIGHT, op="step", value=1),
    _note("band.select", N_LEFT, op="step", value=-1),
    _note("audio.restart", N_CLIPTRACK),
    # overlay: master-select floats the render over the screen, pan sends
    # clicks through to what is underneath (the panel stops being clickable)
    _note("output.overlay", N_MASTER_SEL), _note("output.passthrough", N_PAN),
    # SEND A latches the sequencer page (seq_page.py):
    # invariant, lit while the page is up. The page's rows then shadow clip
    # rows 1–5, the clip stops and scene launch 1–5 — the bank, SAVE and
    # the render toggles come back when it is let go
    _note("seq.page", N_SEND_A),
]
