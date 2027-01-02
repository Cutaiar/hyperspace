"""Routing — the one binding table every source drives the registry through.

Keys, the gamepad, a MIDI controller and the analyzer's lanes share one
table: a list of `Binding` rows, each "this source does this op to
this param", the meta controller's rows persisted in this Mac's store
(`meta.desk`, `DeskPlace`). app.py's
`Keys` / gamepad's `Pad` and midi.py's `MidiIO` are the *adapters*: they
poll hardware and look up the rows of their scheme. The analyzer is a
source like any other, read by the `Router` once per frame.

Sources are one string, ``scheme:address``:

  key:<NAME>       a GLFW key by constant name without KEY_ ("R", "F1",
                   "LEFT_BRACKET", "1"); with modifiers in front,
                   "SHIFT+B", "SUPER+Z", "CONTROL+SHIFT+Z" (MODIFIERS:
                   SHIFT, SUPER, CONTROL). A press fires the rows whose
                   modifiers are exactly the held ones that some row on
                   that key names — so "B" and "SHIFT+B" are two controls,
                   "SUPER+Z" and "SHIFT+SUPER+Z" are two more, and a
                   modifier no row on the key names is ignored. R, F1–F8
                   and ⇧F1–F8, undo and redo are rows (LOOP_KEY_ROWS).
                   Still app.py's own, outside the
                   table: Cmd+R, Q, and the relative writers — ↑/↓,
                   the mouse, and the pad's sticks and triggers while no
                   route names them (they nudge camera params directly)
  pad:<NAME>       a gamepad button by gamepad.py's name ("A", "LB", "LSTICK")
  hat:<DIR>        the d-pad: UP DOWN LEFT RIGHT
  axis:<NAME>      a gamepad axis as a continuous lane in [0, 1]: LX LY RX
                   RY (sticks, resting 0.5, up and right high) and LT RT
                   (triggers, resting 0); and each stick read as a dial,
                   L.N … L.NW / R.N … R.NW (gamepad.DIAL_LANES: the stick's
                   push toward that compass point, resting 0). A route on
                   one takes its stick off the default steering job (app.py)
  cc:<ch>:<n>      MIDI control change n on 0-based channel ch, or * for any
  note:<ch>:<n>    MIDI note n
  pitch:<ch>       MIDI pitch bend
  tone@<id>:<name> the note analyzer `id` hears: pitch, note, gate, level,
                   bend (`tones.LANES`), fed while it hears notes
  lane@<id>:<i>    analyzer `id`'s lane i (an analyzer device's, `audio.Listener`) —
                   continuous, held every frame it is live
  ext:<i>          an external MIDI lane
  lfo:<i>          LFO i's output in [0, 1], resting at 0.5 (lfo.py)
  hand:<name>      an Ultraleap hand lane by name (hands/core.py `Layout`):
                   an axis's output in [0, 1]
                   as the hands' `dofs` spell it (``hand:left.x`` …
                   ``hand:right.yaw``), a hand's presence
                   (``hand:left.present``), a pinch switch
                   (``hand:right.pinch.index`` … ``.pinky``; the `when`
                   gates). Resolved through the map the adapter publishes
                   (`Router.names`): a name the meta controller lacks is dormant.
                   NaN while that hand is out of the box or was never
                   seen, and a NaN reading is not live
  hand:<i>         the hand lane at index i on the meta controller's layout (axes,
                   then presence, then switches) — still read, so an
                   older saved loadable patch plays; nothing writes it any more
  param:<id>       a param's effective value, as a *sink row*'s source:
                   ``{"source": "param:shape.1.bright",
                   "target": "bridge:3", "op": "send"}`` sends it out on a
                   sink port (``<role>:<channel>``); ``lane@<id>:<i>`` and
                   ``lane@<id>:*`` are a sink row's other sources. The
                   meta controller's rows (meta.desk), never performers
                   (`SINK_OP`, `sink_values`)

Numeric addresses are 0-based (``lfo:0`` is "LFO 1", ``hand:0`` the first
axis); param ids are 1-based (``lfo.1.depth``, ``macro.1``).

Ops — what a row does to its target. The first group is the *scene-
setters*: they write the param's base, the value a performer works from
and returns to. The last three are the *performer* ops:

  fire       fire a trigger
  toggle     flip a toggle, next enum choice, or fire a trigger
  step       move `value` detents (signed)
  set        set `value`: an enum choice, a toggle state, a fader's norm
  abs        an absolute MIDI control's position → set_norm (cc / pitch,
             with soft pickup); a trigger fires on the rising half. MIDI
             only: a continuous source never sets the base
  abs14      `abs` read at 14 bits: the row's CC n (n < 32) is the MSB and
             CC n + 32 on the same channel the LSB (MIDI 1.0's pair); the
             adapter applies the pair once both halves are in (midi.py)
  rel/rel64  a relative encoder's delta → step
  momentary  note-on (a pad button's press) sets a toggle on, note-off
             (its release) sets it off
  push       the performer adds to the base: every frame the source is
             live the row calls ``param.modulate(depth · scale · (u −
             rest))`` — `value` the signed depth in norm units, u the
             source's normalized reading, `rest` where the source sits
             idle so that an idle source pushes nothing — the source's
             own, as its adapter publishes it (`Router.rests`: a lane 0,
             a hand axis its configured rest value, an LFO 0.5) unless
             the row overrides it with a number — and `scale` the live
             value of the param the row's `scale` names (an attenuator
             on the depth; 1 when it names none)
  position   the performer *is* the fader: while live the target sits at
             position ``depth · scale · u`` of its throw (clamped to
             [0, 1]), along its own taper and without detents; the base
             returns when the source stops. Depth 1 is the whole control
             whatever its units or curve — what a learned hand is
  turn       the performer turns the base, and it stays: while
             the row acts, ``depth · scale ·`` the source's shortest change
             since the last frame, read as a circle, is added to the target's
             base, wrapped on a wrapping param and clamped on any other
             continuous one. The frame it starts acting it only reads, and a
             frame it does not act (its `when` shut, its source NaN) it
             forgets, so a clutch closing again and a lost hand coming back
             continue from where the target sits with no jump, like lifting a
             mouse. Depth 1 from a whole-circle lane onto a full-circle param
             is one for one. No feel: a follower would glide across the seam.
             It needs a whole-circle source (`whole_circle`) and a `when`, the
             clutch; without either it is dormant, since a linear lane has no
             shortest way and a row that never stops acting would be one undo
             step for ever. One undo step per closure (`Router._turn`)

Push and position go through the same modulate(): position's offset is ``clamp(depth ·
scale · u) − base_norm``, so range, wrap and dormancy are push's. Rows to
unknown or unmodulatable params, or with an unknown scale param, are
dormant no-ops.

Either op's reading first travels with the row's *feel* (`motion`,
motion.py): ``follow`` — the analyzer's own asymmetric envelope, attack
away from the source's rest and release back toward it — or ``spring``,
a damped spring (perceptual duration, bounce). A row with no feel of its own takes
its source's (`Router.feel_of`): for the pad's `axis` lanes the meta controller's
`desk.pad.*`, which the sticks' default steering job reads too
(`Router.felt`); none for every other source. A row's follower starts
where it moves nothing and is dropped the frame the row stops acting.

One performer per parameter — the model::

                       scene-setters (write the BASE, never prompt)
    panel · keys · pad buttons · APC40 · loadable patches · mouse/stick (relative, on base)
                                   │
                                   ▼
   Param ─── base ──────────────────────────────▶ effective = base + offset
                                   ▲
                                   │  ONE route row, ONE per-frame path: Router.modulate
              performer ───────────┘
    lane@<id>:<i> · hand:<name> · ext:<i> · lfo:<i>   op = push | position | turn
                                                  depth · scale (a shared meta param: band.<id>.gain)
                                                  rest (push; the source's, or a number) · when (a gate)

   chaining:  hand:right.y ──position──▶ lfo.1.depth   lfo:0 ──push──▶ shape.1.bright
              lane@kick:0 ──push──▶ macro.2   hand:left.y ──position──▶ acid.1.mix   × macro.2 (depth sub)

A *performer* is an enabled row whose source is a continuous scheme
(`is_continuous`: anything but a key, pad, D-pad or MIDI row — which
continuous schemes there are is the device registry's, `Router.schemes`)
and whose op is in MOD_OPS. A target has at most one:
`Bindings.add` / `bind` raise `Owned(existing, new)` when another enabled
performer already has it (`Bindings.owner`), and the caller asks — the
panel's Replace / Keep prompt (ui_routing.py), which a hand learn reaches
through `learn.Learn.pending` — before `replace_owner` swaps them. The prompt
names the owner as its adapter does (`Router.describe`: "R height
positions", from `labels` / `gates`). A loadable patch or file with two rows on
one target keeps the first and lists the rest in `Bindings.dropped` until
the next edit. Disabled rows don't own. Layering is chaining, never
stacking: a hand owns an LFO's depth, the LFO owns brightness. Scene-
setters never prompt and are never blocked — an APC knob turned on a
hand-owned param moves the value the hand returns to.

Gating (`when`): any row may name a second *fed* source address — one an
adapter hands in with `feed` (hand, ext, lfo, a pad's buttons as ``pad:RP``),
which is where switch-like lanes live; the analyzer's own lanes are not switches at all, so a row
gated on one stays shut. A gate has to read on (≥ 0.5) before the row
acts at all — a pinch switch over a hand axis, so the same movement means
one thing pinched and nothing open. A gated-off row stops modulating and
apply() writes the base back. A gate whose source is not live holds the
row shut, never open: nothing should start moving because a camera was
unplugged. Gates don't exempt a row from the referee: two rows on one
target with different pinches are still two performers.

Lane normalization: ``u = lane / CEIL`` — the analyzer's lanes are in
[0, CEIL) (bands.CEIL, the fader asymptote), so a lane at the asymptote
reads u = 1.0 and nominal (1.0) reads 1 / CEIL. u is not clamped; the
target param clamps to its own range in apply(). An analyzer's drive,
`band.<id>.gain`, is its output gain param; it reaches a route as a
`scale`, which is how the drive fader keeps its meaning on the rotation
routes without also scaling the pattern inputs the reference fed raw.

Frame order (app.py) is fixed: input adapters (keys, pad, MIDI) →
``hands.poll`` (feeds `hand`) → ``output.apply`` → ``mouse.poll`` →
``audio.step`` (the analyzer) → bridge (feeds `ext`) → ``Router.modulate``
(the modulation patch in dependency order: the LFOs step
inside it and feed `lfo`, every live performer row calls modulate, and a
param the pass itself reads lands at once) → ``reg.apply()`` (the rest) →
``integrate`` → ``draw`` → ``panel.draw``. A lane may modulate the
analyzer's own params: the analyzer ran before the pass, so the offset
lands in apply() and the next step() reads it, a frame late. The readers
outside the pass are that and ``output.apply`` (step 5, before it).

Legacy 6 — the parity anchor. The reference drove the planes with
``PLANEDRIVE[plane] = dir · out[i] · DRIVE · gain`` in place of the
constant 1, and its shaders read ``u_bands[i] = out[i]`` (``u_mod[i]``
here). As routes: lane
i → ``shape.1.rate.<plane>`` *push* with depth ``dir · ROT_DEPTH`` scaled by
the analyzer's drive, ``band.<id>.gain``, on a base of 0 (u = out / CEIL and ROT_DEPTH is the depth
that puts CEIL · DRIVE · 8 on the plane at the drive fader's 8×, so the
offset is ``dir · out · DRIVE · gain`` in rate units: a gated band stops
its plane at exactly 0.0); and lane i → ``pattern.1.mod.i`` *push* at
PATTERN_DEPTH on a base of 1 — no longer the reference's ``out`` raw on
0 (the inputs mean one thing each, and at depth 1 a loud
band would pin them all). ``shape.1.rate`` spans ±ROT_RATE_MAX = ±(CEIL ·
DRIVE · 8) — the largest drive the reference could produce — so nothing
clamps at any gain, and the effective rate is the reference's number to
round-off *while the source is live* (a value passes through the
registry's normalized space and back: within an ulp of the range, the
same float32 the GPU sees; params.py says why the range is that wide).
`preset.legacy6_values` gives the loadable patch ``legacy6`` its bases (zeros
for the rates — a push reproduces "audio replaces the constant" only on
0 — and the pattern inputs' 1, as designed). Where the reference spun at 1× the moment the
source stopped, the planes now stop: the base is 0 and the parity anchor
is the driven value, not the idle one.
The house presets carry the same routes on bases of 1, so a plane
keeps its un-driven spin and a lane rides on top.

The store's ``meta.desk`` (`DeskPlace`, schema ``hyperspace.bindings/18``) holds the
**meta controller's controls**: the keys, the pad, and the
invariant and global-layer MIDI rows — never a row that moves the panel
(its page, its windows: the panel's own table, `ui_nav`) — never a performer row, a
patch-layer row, the macros or any values; those are the loaded
loadable patch's (loadable.py), and the table holds them in memory only
(`is_meta_row`, `to_json`):

  {"schema": "hyperspace.bindings/18", "profile": "apc40",
   "bindings": [{"source": "key:RIGHT", "target": "shape.1.form",
                 "op": "step", "value": 1},
                {"source": "cc:*:16", "target": "band.sel.trim", "op": "abs",
                 "feedback": "ring", "layer": "global"},
                {"source": "note:0:98", "target": "desk.shift", "op": "toggle"}, …]}

A MIDI row's `layer` — absent: invariant, the meta controller's control;
"global": the SHIFT layer; "preset": the loaded loadable patch's desk
(`Bindings.dispatch` / `active`, `set_desk`, the latch `desk.shift`). The
macros' subscribers (`Macro`, `Sub`; the base ones followed by
`Router.follow_macros`, the depth ones multiplied in by `Router.modulate`)
are the loadable patch's. A row's `scale` names a shared meta param
(an analyzer's drive, `band.<id>.gain`) or nothing (`scale_refusal`).

Rows carry only what differs from the defaults. `Bindings.load` reads
the file, or builds the factory table when there is none, then gives the
table the factory rows whose controls nothing uses (`seed_factory`), in
memory: the load never writes the file. A file that is not a ``/17``
table of the meta controller's rows (`refusal`) — an older schema, a
loadable patch's part, a file that won't parse — is refused in words and
left as it is; ``tools/migrate_library.py`` lifts an older one.
`bindings_path(home)` says where the file lives; the app always passes the
library home, and the working-directory default is for tests.

The factory meta table is exported to ``hyperspace/bindings.default.json``
(`write_factory`).
"""

from __future__ import annotations

import collections
import copy
import json
import math
import os
import re
import sys
import time
import tomllib
import weakref
from collections.abc import Callable, Iterable
from dataclasses import asdict, dataclass, field, replace
from functools import cache, lru_cache
from pathlib import Path
from typing import Any, NamedTuple, Protocol, cast

import numpy as np

from . import (
    apc40,
    envelope,
    lfo,
    listening,
    machinestore,
    modgraph,
    modifiers,
    motion,
    seq_page,
    writes,
)
from . import undo as undo_steps
from .bands import BANDS, CEIL
from .modifiers import Modifier, ModState
from .motion import CUSTOM, OFF, Follower, Motion

# re-exported: the grammar and the shared sources live there
from .pads.models import FACE_WORDS, HAT_NAMES, HAT_PREFIX, HAT_WORDS, pair_label
from .params import (
    CHASE_PARAM,
    DEPTH_TAPER,
    DEPTH_UNIT,
    DRIVE,
    F_KEYS,
    ROT_RATE_MAX,
    UNITS_KEY,
    Kind,
    Param,
    Registry,
    is_meta_id,
    is_per_deck_meta_id,
    is_shared_meta_id,
    part_of,
    part_of_id,
)
from .patterns import PATTERN_DEPTH  # noqa: F401 — read as routing.PATTERN_DEPTH
from .routespec import MOD_OPS, TURN_OP
from .routing_sources import (  # noqa: F401
    _NO_LANES,
    BUILTIN_LANES,
    CLOCK_SCHEME,
    DECK_SCHEMES,
    MIDI_SCHEMES,
    MODULATOR_SCHEMES,
    PAIR_SCHEME,
    PAIR_SEP,
    QUALIFIER,
    ROW_SCHEMES,
    TONE_SCHEME,
    LaneLayer,
    Layered,
    Sources,
    base_scheme,
    is_continuous,
    nsew,
    pad_controls,
    pair_address,
    pair_lanes,
    pair_poles,
    pole_free,
    qualified,
)
from .view import before_id_rule

SCHEMA = "hyperspace.bindings/18"
SCHEMA_VERSION = 18
FILE = "bindings.json"     # the old file of the rows: tools/migration reads it
# the factory meta table as a file (`write_factory`): what a fresh
# meta.desk holds — outside library/, since it is no group's loadable patch
FACTORY_FILE = Path(__file__).with_name("bindings.default.json")

# the modulator banks (modbank.py) the modulation patch knows,
# by scheme: voice n is the node ``<scheme>:<n-1>`` (its kind the scheme),
# and its knob params ``<scheme>.<n>.<knob>`` (the class's KNOBS) and the
# bank-wide ones (SHARED) feed it. Known here by class, so a bare router
# (no bank handed in) still draws an LFO route's source as an LFO. A new
# kind is one entry here, its scheme in modgraph.KINDS, and its instance
# handed to `Router.use_bank`
BANKS: dict[str, type] = {lfo.LFOs.SCHEME: lfo.LFOs,
                          envelope.Envelopes.SCHEME: envelope.Envelopes}

# the scheme grammar — `BUILTIN_LANES`, `MIDI_SCHEMES`, `ROW_SCHEMES`,
# `QUALIFIER`, `base_scheme`, `qualified`, `is_continuous` — is the shared
# sources' (routing_sources.py), imported above and re-exported
# from here so no importer changes
# a closure's undo step outlives its rows by this long: a tracker dropout and the
# grab's debounce coming back (GRAB_HOLD_S) are the same closure, and a person
# opening and closing a fist takes longer than this
TURN_GRACE_S = 0.15


def whole_circle(source: str) -> bool:
    """A hand's room lane (`hands.room`): the whole circle, its seam
    a jump a push's depth or a feel's glide would make a sweep."""
    head, _, name = source.partition(":")
    return base_scheme(head) == "hand" and ".room." in name


# `hold` is a button row's op: the target fires
# once the button has been down HOLD_S, and a shorter press does nothing
# (a pad's row on a toggle: held it goes on, and on, a press takes it off) —
# the adapter times it (midi.py a note, `Router.pad` a pad button or the
# D-pad); `act` ignores it, so a key row with it does nothing
HOLD_S = 0.6       # midi.HOLD_S is the note's; tests hold the two equal
# a *sink row*: a value going *out* of the app — a param's
# effective norm (``param:<id>``) or an analyzer's lane (``lane@<id>:<i>``, or
# ``lane@<id>:*`` for every lane from the row's channel on) sent to a sink port,
# ``<role>:<channel>`` (a device's `sinks`: the bridge's lane k, a
# `midi-out`'s lane k). Its op is `SINK_OP`; it is the meta controller's
# (meta.desk keeps it), never a performer, never asks
# Replace / Keep, and nothing in the modulation pass reads it — the sink
# device does, after `reg.apply()` (`sink_values`)
SINK_OP = "send"
SINK_SCHEMES = ("param", "lane")
# a 14-bit absolute control (a DJ controller's fader): the row sits on the MSB's
# CC n (n < 32) and the adapter fuses CC n + LSB_OFFSET into it (midi.py)
ABS14 = "abs14"
ABS_OPS = ("abs", ABS14)        # the absolute MIDI reads: soft pickup, glide, catch
LSB_OFFSET = 32                 # MIDI 1.0: CC n's LSB is CC n + 32, n in 0–31
OPS = ("fire", "toggle", "step", "set", "abs", ABS14, "rel", "rel64", "momentary", "hold",
       *MOD_OPS, SINK_OP)
OP_WORDS = {ABS14: "14-bit"}    # an op as a row's line says it, where its name is not words
# the APC40's two layers: a MIDI row's `layer` is None — the
# control is invariant, the meta controller's, one meaning on both layers — or one
# of these. The table's `layer` says which is up; SHIFT latches it.
LAYERS = ("preset", "global")
SHIFT_SOURCE = f"note:0:{apc40.N_SHIFT}"     # always invariant: it is the latch
SHIFT_PARAM = "desk.shift"
# the desk's SAVE: held, a bank pad's tap saves into its slot
# (midi.MidiIO._save_tap); a momentary row on apc40.SAVE, track 8's clip stop
SAVE_PARAM = "desk.save"
# the desk's FINE: held, a knob moves its param FINE_DIV
# times less. `midi.MidiIO` reads the button; it has no row, so a table's row
# on it takes it (`fine_gives_way`)
FINE_PARAM = "desk.fine"
FINE_DIV = 10
# what only a held button may drive: a row that could leave one on is refused
# (`latch_refusal`). By id, because the referee has a row and no registry.
# `desk.fine` is left out: a learned toggle on it is allowed (`midi._follow_fine`)
HELD_ONLY = (SAVE_PARAM, CHASE_PARAM)
# the sequencer page's latch: SEND A, invariant,
# a meta controller toggle (seq_page.register) — while it is on the page's rows
# shadow the clip grid, the clip stops and scene launch 1–5
SEQ_PAGE_PARAM = seq_page.PARAM
SEQ_PAGE_SOURCE = f"note:0:{apc40.N_SEND_A}"
# knob smoothing: how long a value from one of the desk's
# absolute knobs or faders takes to arrive (midi.py's glide). One meta controller
# param for the whole desk. SLEW_MAX_S stays under undo.SETTLE_S by more
# than a slow frame, so one knob turn is still one undo step
# (tests/undo/test_gestures.py pins the two together). A bare table has it off —
# the adapter then applies the knob unsmoothed, to the bit;
# SLEW_DEFAULT_S is what the app sets on its table before the meta
# controller's values land (app.main), so a meta controller that saved the number keeps it.
SLEW_PARAM = "desk.slew"
SLEW_MAX_S = 0.25
SLEW_DEFAULT_S = 0.08
MACRO_PREFIX = "macro."

# key modifiers a row may name in front of the key ("SHIFT+B",
# "CONTROL+SHIFT+Z"); each is a pair of GLFW keys the adapter reports as
# one state (app.Keys.shift / super / control)
MODIFIERS = ("SHIFT", "SUPER", "CONTROL")

# Clip rows 4 and 5 belong to the bank (slots 9–24, apc40.BANK_PADS;
# invariant): (slot, source) of their sixteen pads
FAR_PADS = tuple((k, f"note:{ch}:{n}") for k, (n, ch) in enumerate(apc40.BANK_PADS)
                 if k >= F_KEYS)
# The render toggles on scene launch 1–4 are invariant (apc40.TOGGLES)
TOGGLE_DESK_ROWS: frozenset[tuple[str, str, str, float]] = frozenset(
    (f"note:0:{n}", pid, "toggle", 1.0) for pid, n in zip(apc40.TOGGLES, apc40.N_SCENE))
# Each profile's controls reserved for the meta controller (`Bindings.is_invariant`)
META_CONTROLS: dict[str, tuple[str, ...]] = {"apc40": apc40.META_CONTROLS}
# Factory patch-layer rows the meta controller has since taken, as (source,
# target, op, value): the sixteen shape pads on clip rows 4 and 5 and the four
# render toggles. A loadable patch's `desk` may hold them;
# `Bindings.set_desk` drops such a row without a note (a note means something
# the owner mapped was dropped), while any other row on those controls keeps
# the note.
RETIRED_DESK_ROWS: frozenset[tuple[str, str, str, float]] = frozenset(
    (source, "shape.1.form", "set", float(k - F_KEYS)) for k, source in FAR_PADS
) | TOGGLE_DESK_ROWS
# The APC40 factory rows a table is given where nothing uses the control
# (`seed_factory`), with the words its note says: METRONOME fires the global
# LFO trigger, OVERDUB loads the startup patch, clip rows 4 and 5 load the
# bank's slots 9–24, the render toggles, SAVE on track 8's clip stop, and SEND A
# enters and leaves the sequencer page, latched
APC_NEW_ROWS = (
    (f"note:0:{apc40.N_METRO}", "lfo.trigger", "toggle", 1.0, "base"),
    (f"note:0:{apc40.N_OVERDUB}", "preset.home", "toggle", 1.0, "clip row"),
    *[(source, "preset.select", "set", float(k), "far pads") for k, source in FAR_PADS],
    *[(source, pid, op, value, "desk") for source, pid, op, value in sorted(TOGGLE_DESK_ROWS)],
    (f"note:{apc40.SAVE[1]}:{apc40.SAVE[0]}", SAVE_PARAM, "momentary", 1.0, "desk"),
    (SEQ_PAGE_SOURCE, SEQ_PAGE_PARAM, "toggle", 1.0, "seq page"),
)
# The keys app.py's loop does not handle itself: R resets the camera, F1–F8
# load the loadable patch bank's slots 1–8 (param ids are 0-based), ⇧F1–F8 save
# the live state as them. Cmd+R (restart), Q and ↑ / ↓ stay in the loop.
# Undo and redo are on both ⌘ and Ctrl: ⌘Z / Ctrl+Z fire `edit.undo`,
# ⌘⇧Z / Ctrl+⇧Z fire `edit.redo` — a chord fires only its own row
# (`Router.keys`). Home (fn ← on a laptop) fires `preset.home`, which loads
# the meta controller's startup loadable patch.
LOOP_KEY_ROWS = (
    ("R", "shape.1.reset", "fire"),
    *[(f"F{k + 1}", f"preset.load.{k}", "fire") for k in range(F_KEYS)],
    *[(f"SHIFT+F{k + 1}", f"preset.save.{k}", "fire") for k in range(F_KEYS)],
    ("SUPER+Z", "edit.undo", "fire"), ("SHIFT+SUPER+Z", "edit.redo", "fire"),
    ("CONTROL+Z", "edit.undo", "fire"), ("CONTROL+SHIFT+Z", "edit.redo", "fire"),
    ("HOME", "preset.home", "fire"),
)
# The factory key rows a table is given where the key is free (`seed_factory`).
# No pad row is: a row that was never there may be one the owner deleted, and
# an added row would come back every load.
KEY_NEW_ROWS = (
    ("key:B", "tempo.tap", "fire", 1.0),
    ("key:SHIFT+B", "lfo.trigger", "fire", 1.0),
    *[(f"key:{k}", pid, op, 1.0) for k, pid, op in LOOP_KEY_ROWS],
)

# the legacy rate route: a push on a base of 0 lands the reference's
# drive — a lane at full drive (out = CEIL, gain 8) reaches shape.1.rate's end
# stop when depth · (CEIL · 8 / CEIL) · 2 · ROT_RATE_MAX = CEIL · DRIVE · 8
# →  depth = DRIVE · CEIL / (2 · ROT_RATE_MAX) = 1/16
ROT_DEPTH = DRIVE * CEIL / (2 * ROT_RATE_MAX)


class Owned(Exception):
    """The target already has a performer — `existing` is that row, `new`
    the one that asked. The caller decides: `Bindings.replace_owner(new)`
    or leave the table alone."""

    def __init__(self, existing: Binding, new: Binding | None = None):
        self.existing, self.new = existing, new
        super().__init__(f"{existing.target} is already performed by {existing.describe()}")


# ---------------------------------------------------------------- binding

@dataclass
class Binding(writes.Observed):
    source: str                  # "scheme:address", see the module docstring
    target: str                  # param id
    op: str = "fire"
    value: float = 1.0           # set: the value · step: the detents · push/position: the depth
    enabled: bool = True
    scale: str | None = None     # push/position: a param whose value multiplies the depth
    # a source address ("hand:left.pinch.index") that must read on for this row to apply:
    # a pinch switch gating an axis, so the same hand move means two things
    when: str | None = None
    # push: where the source sits idle — the reading that pushes nothing.
    # None is the source's own rest, resolved every frame from what its
    # adapter publishes (Router.rests / rest_of); a number overrides it
    rest: float | None = None
    # push / position: the feel the reading travels with before it acts
    # (motion.py) — follow (attack / release about rest) or spring. None is
    # the source's own feel (`Router.feel_of`: the pad's for `axis` lanes,
    # none elsewhere); Motion("off") turns that off for this row
    motion: Motion | None = None
    # MIDI controls only (midi.py); other sources ignore them
    pickup: bool = True
    feedback: str | None = None  # "ring" | "led" | None
    on: int = 1                  # led velocity when lit
    off: int = 0                 # led velocity when dark
    ring: int = 2                # ring style for "ring" feedback (profile-defined)
    # the desk layer: None = invariant, the meta controller's control
    # with one meaning on both layers; "global" = SHIFT up; "preset" = the
    # loaded patch's own. MIDI rows only
    layer: str | None = None
    # runtime, never persisted
    caught: bool = field(default=False, repr=False, compare=False)
    last_hw: float | None = field(default=None, repr=False, compare=False)
    last_out: int | None = field(default=None, repr=False, compare=False)
    lit: bool = field(default=False, repr=False, compare=False)

    _RUNTIME = ("caught", "last_hw", "last_out", "lit")

    def __post_init__(self):
        if self.motion is not None and not isinstance(self.motion, Motion):
            self.motion = Motion.from_json(self.motion)   # a file's dict

    # ---- the source, taken apart ----

    @property
    def scheme(self) -> str:
        """The source's scheme without its device qualifier (``cc@launch:0:7``
        → ``cc``, ``axis@p2:LX`` → ``axis``; `device` holds the role)."""
        return base_scheme(self.head)

    @property
    def head(self) -> str:
        """The source before its first ``:``, qualifier and all
        (``axis@p2``): the Router key a continuous row reads its lane
        under."""
        return self.source.split(":", 1)[0]

    @property
    def device(self) -> str:
        """The row's device qualifier — the role after ``@`` — or "" for
        an unqualified row, the scheme's primary device's
        (`Bindings.role_of`). Any scheme takes one."""
        _, at, role = self.head.partition(QUALIFIER)
        return role if at else ""

    @property
    def parts(self) -> list[str]:
        return self.source.split(":")[1:]

    @property
    def bare(self) -> str:
        """The source without its device qualifier (``cc@launch:0:7`` →
        ``cc:0:7``): the control as a device's own profile names it."""
        if not self.device:
            return self.source
        _, _, rest = self.source.partition(":")
        return f"{self.scheme}:{rest}"

    @property
    def key(self) -> str:
        """What identifies the control: the source string."""
        return self.source

    @property
    def is_midi(self) -> bool:
        return self.scheme in MIDI_SCHEMES

    @property
    def kind(self) -> str | None:
        """MIDI: "cc" | "note" | "pitch"; None for any other source."""
        return self.scheme if self.is_midi else None

    @property
    def channel(self) -> int | None:
        """MIDI channel, 0-based; None matches any."""
        if not self.is_midi:
            return None
        ch = self.parts[0] if self.parts else "*"
        return None if ch == "*" else int(ch)

    @property
    def number(self) -> int:
        """MIDI cc number or note; 0 for pitch and for other sources."""
        if not self.is_midi or self.scheme == "pitch" or len(self.parts) < 2:
            return 0
        return int(self.parts[1])

    @property
    def key_name(self) -> str:
        """A key source's GLFW name without its modifiers ("SHIFT+B" → "B")."""
        return self.parts[0].rsplit("+", 1)[-1] if self.parts else ""

    @property
    def modifiers(self) -> frozenset[str]:
        """The modifiers a key row needs held ({"SHIFT"}); empty for the bare key."""
        if self.scheme != "key" or not self.parts:
            return frozenset()
        return frozenset(self.parts[0].upper().split("+")[:-1])

    @property
    def index(self) -> int:
        """A lane-like source's index (lane@kick:3 → 3); −1 when not numeric."""
        try:
            return int(self.parts[0])
        except (IndexError, ValueError):
            return -1

    @property
    def is_modulator_route(self) -> bool:
        """A performer row from a source no controller feeds. It does not keep a param
        out of node mode's fill (`NodeDesk._kept`): it rides on the knob's setting."""
        return self.op in MOD_OPS and self.scheme in MODULATOR_SCHEMES

    @property
    def is_played(self) -> bool:
        """Is this performer row one a person plays: its source a controller's
        (a pad's sticks, triggers, dial lanes, pairs, touchpad and sensors, a
        hand, any device's lanes: every scheme but `MODULATOR_SCHEMES`), or a
        modulator's let through by a controller's switch (its `when` a pad
        button or a pinch). The base chase commits these rows' offsets and
        no other."""
        if self.scheme not in MODULATOR_SCHEMES:
            return True
        if self.when is None:
            return False
        return base_scheme(self.when.partition(":")[0]) not in MODULATOR_SCHEMES

    @property
    def is_sink(self) -> bool:
        """A sink row: a param or a lane sent out to a sink
        port — `target` is ``<role>:<channel>``, not a param id."""
        return self.op == SINK_OP

    @property
    def sink(self) -> tuple[str, int]:
        """A sink row's port as (role, channel); ("", -1) when the target
        names none."""
        got = parse_sink(self.target) if self.is_sink else None
        return got if got is not None else ("", -1)

    @property
    def is_performer(self) -> bool:
        """An enabled performer row (`MOD_OPS`) from a continuous source —
        what owns a target. A disabled row keeps its settings and owns nothing."""
        return self.enabled and is_continuous(self.scheme) and self.op in MOD_OPS

    @staticmethod
    def midi_source(kind: str, channel: int | None, number: int = 0, role: str = "") -> str:
        """A MIDI row's source; `role` qualifies it for a MIDI device other
        than the first listed (``cc@launch:0:7``)."""
        ch = "*" if channel is None else str(int(channel))
        head = f"{kind}{QUALIFIER}{role}" if role else kind
        return f"{head}:{ch}" if kind == "pitch" else f"{head}:{ch}:{int(number)}"

    def matches(self, kind: str, channel: int, number: int) -> bool:
        if self.kind != kind:
            return False
        if self.channel is not None and self.channel != channel:
            return False
        return kind == "pitch" or self.number == number

    def overlaps(self, other: Binding) -> bool:
        """Two MIDI rows on one physical control: the same device (the same
        qualifier), the same kind and number on the same
        channel, or either one on any channel."""
        a, o = _control_of(self.source), _control_of(other.source)
        if a is not None and o is not None:
            if a[0] is None or o[0] != a[0] or o[1] != a[1]:
                return False
            if a[2] is not None and o[2] is not None and a[2] != o[2]:
                return False
            return a[0] == "pitch" or a[3] == o[3]
        if not (self.is_midi and other.kind == self.kind and other.device == self.device):
            return False
        if None not in (self.channel, other.channel) and self.channel != other.channel:
            return False
        return self.kind == "pitch" or self.number == other.number

    def feedback_from(self, profile) -> None:
        """Show what `profile` says this control can show (`feedback_for`: its light,
        its ring, its velocities). `profile` None or a control it has no word on: as is."""
        fb = (profile.feedback_for(self.kind, self.channel, self.number)
              if profile is not None else None)
        if fb:
            self.feedback, self.ring = fb["feedback"], fb.get("ring", self.ring)
            self.on, self.off = fb.get("on", self.on), fb.get("off", self.off)

    @property
    def control(self) -> tuple[str, int, int] | None:
        """The physical control a MIDI row names, for feedback: (kind,
        channel, number), an any-channel row drawn on channel 0."""
        return (self.kind, self.channel or 0, self.number) if self.is_midi else None

    # ---- files ----

    def to_json(self) -> dict:
        d = asdict(self)
        for k in self._RUNTIME:
            d.pop(k)
        # only what differs from the defaults keeps the file readable
        for k in ("value", "enabled", "scale", "when", "rest", "motion", "pickup",
                  "feedback", "on", "off", "ring", "layer"):
            if d[k] == self.__dataclass_fields__[k].default:
                d.pop(k)
        if self.motion is not None:
            d["motion"] = self.motion.to_json()
        # a performer never picks up (hands grab, they never
        # yield) — the field rides on the dataclass but never on the file
        if is_continuous(self.scheme):
            d.pop("pickup", None)
        return d

    @classmethod
    def from_json(cls, d: dict) -> Binding:
        return cls(**{k: v for k, v in d.items() if k in cls.__dataclass_fields__})

    def describe(self, name: str | None = None, gate: str | None = None) -> str:
        """One line for the row: "MIDI CC 48 ch1", "lane 2 pushes +0.5 ×
        band.kick.gain", "hand 7 positions while hand:18". `name` stands in
        for a lane-scheme source's "scheme index" and `gate` for the
        `when` address when the caller knows the adapter's labels —
        `Router.describe` does; here the row knows only its strings."""
        s = self.scheme
        if self.is_sink:
            addr = ":".join(self.parts)
            if s == "lane" and addr == "*":
                what = "every lane" + (f" of {self.device}" if self.device else "")
            else:                        # "lane 3 HIGH", as the ext / LFO rows read
                what = f"{s} {addr}" + (f" {name}" if name else "")
            return f"{what} → {self.target}"
        if self.is_midi:
            ch = "any ch" if self.channel is None else f"ch{self.channel + 1}"
            on = f" on {self.device}" if self.device else ""
            if s == "pitch":
                return f"MIDI pitch bend {ch}{on}"
            what = "CC" if s == "cc" else "note"
            extra = "" if self.op in ("abs", "toggle") else f" {OP_WORDS.get(self.op, self.op)}"
            return f"MIDI {what} {self.number} {ch}{on}{extra}"
        addr = ":".join(self.parts)
        on = f" on {self.device}" if self.device else ""     # a second pad's
        if s == "hat":
            return f"d-pad {HAT_WORDS.get(addr, addr)}{on}"
        lane = is_continuous(s)
        who = (name if name and lane else row_words(f"{s}:{addr}") if s == PAIR_SCHEME
               else f"{s} {addr}") + on
        if s == PAIR_SCHEME and self.op == "step":
            return f"{who} steps ±{abs(self.value):.3g}"
        if lane and self.op in MOD_OPS:
            by = f" × {self.scale}" if self.scale else ""
            when = f" while {gate or self.when}" if self.when else ""
            if self.op == "push":
                return f"{who} pushes {self.value:+.3g}{by}{when}"
            if self.op == TURN_OP:
                dormant = "" if self.when and whole_circle(self.source) else " (dormant)"
                return f"{who} turns {self.value:+.3g}{by}{when}{dormant}"
            depth = "" if self.value == 1.0 else f" {self.value:.3g}"
            return f"{who} positions{depth}{by}{when}"
        return who


# a row is edited in place (the panel, Learn): an edit of what undo compares marks
writes.watch(Binding, *undo_steps.ROW_FIELDS)


_SHIFT = Binding(SHIFT_SOURCE, SHIFT_PARAM, "toggle")    # the latch's control


@lru_cache(maxsize=4096)
def _control_of(source: str) -> tuple[str | None, str, int | None, int] | None:
    """The control a row's `source` names, as `Binding.overlaps` compares
    it: (kind, device, channel, number), parsed once a source; None for a
    MIDI source whose channel or number is not a number."""
    b = Binding(source, "")
    try:
        return (b.kind, b.device, b.channel, b.number)
    except ValueError:
        return None


@lru_cache(maxsize=1024)
def _bare_row(source: str) -> Binding:
    """A control by its address alone, parsed once: asked per port and per row."""
    return Binding(source, "")


@cache
def _reserved(profile: str) -> tuple[Binding, ...]:
    """The profile's `META_CONTROLS`, parsed once, as `_SHIFT` is."""
    return tuple(_bare_row(s) for s in META_CONTROLS.get(profile, ()))


def row_words(row: Binding | str, names=None) -> str:
    """A row's source in words: what a person calls the
    control or the lane, without its device's role — the caller says the
    role. `row` is a `Binding` or its source string. `names(bare source)`
    is the caller's say first: the desk's glyph where a MIDI profile has
    one (``cc:0:48`` → "K1", devices.wants hands it `apc40.glyph`), the
    port's name on the canvas (graphview.cable_words); None or "" falls
    through to the row's own words —

      ``hand:right.y`` → "right hand y"    ``hands:gap`` → "hands gap"
      ``lane@kick:0`` → "analyzer 1"       ``pad:S`` → "pad south"
      ``tone@horn:note`` → "heard note"
      ``hat:N`` → "d-pad up"              ``axis@p2:LX`` → "axis LX"
      ``cc:0:48`` → "CC 48 ch1"            ``pitch:*`` → "pitch bend any ch"
      ``lfo:0`` → "LFO 1"                  ``mod:3`` → "mod.3"
      ``osc1:/fader/1`` → "/fader/1"       anything else → the source

    Pure: reads nothing but its arguments."""
    source = row.source if isinstance(row, Binding) else str(row)
    head, colon, addr = source.partition(":")
    scheme = base_scheme(head)
    bare = f"{scheme}:{addr}" if colon else scheme
    if names is not None:
        said = names(bare)
        if said:
            return str(said)
    if not colon:
        return source
    if scheme == "hand":
        side, _, rest = addr.partition(".")
        if side in ("left", "right"):
            return f"{side} hand {rest.replace('.', ' ')}".rstrip()
        return f"hand {addr.replace('.', ' ')}"
    if scheme == "hands":
        return f"hands {addr.replace('.', ' ')}"
    n = addr.split(":")[0]
    k = int(n) + 1 if n.isdecimal() else None
    if scheme == "lane":
        return f"analyzer {k}" if k is not None else f"analyzer {addr}"
    if scheme == TONE_SCHEME:
        return f"heard {addr}"
    if scheme in ("lfo", "env"):
        return f"{scheme.upper() if scheme == 'lfo' else scheme} {k if k is not None else addr}"
    if scheme == "seq":
        return f"seq lane {k}" if k is not None else f"seq {addr}"
    if scheme == CLOCK_SCHEME:
        return f"every {addr}"
    if scheme == modifiers.SCHEME:
        return modifiers.id_of(f"{scheme}:{addr}") or source
    if scheme == "pad":
        return f"pad {FACE_WORDS.get(addr, addr)}"
    if scheme == "hat":
        return f"d-pad {HAT_WORDS.get(addr, addr.lower())}"
    if scheme == PAIR_SCHEME:
        pos, _, neg = addr.partition(PAIR_SEP)
        return f"pair {pair_label(None, pos, neg)}"
    if scheme == "axis":
        return f"axis {addr}"
    if scheme == "key":
        return f"key {addr}"
    if scheme in MIDI_SCHEMES:
        b = Binding(bare, "")
        try:
            ch = "any ch" if b.channel is None else f"ch{b.channel + 1}"
            num = b.number
        except ValueError:
            return source
        if scheme == "pitch":
            return f"pitch bend {ch}"
        return f"{'CC' if scheme == 'cc' else 'note'} {num} {ch}"
    if addr.startswith("/"):            # an OSC address is itself
        return addr
    return source


def _macro_n(mid: str) -> int:
    tail = mid[len(MACRO_PREFIX):]
    return int(tail) if tail.isdigit() else 0


# ------------------------------------------------------------------- ops

class PadLayout(NamedTuple):
    """A pad model's own controls as rows (`models.Model.layout`): `rows`
    stand in for every table row on `sources`. Empty for a pad with none: its
    table as ever."""

    rows: tuple[Binding, ...] = ()
    sources: frozenset[str] = frozenset()

    def hides(self, b: Binding) -> bool:
        """Is this table row not heard by this pad?"""
        return b.bare in self.sources


NO_LAYOUT = PadLayout()


def _layout_source(control: str, role: str) -> str:
    """A layout row's source: a face or shoulder button by its name (``pad:MENU``),
    a D-pad direction by its control name (``hat.E`` → ``hat:E``), each
    qualified with `role` as a table row is."""
    hat = control in HAT_NAMES
    head, addr = ("hat", control[len(HAT_PREFIX):]) if hat else ("pad", control)
    return f"{head}{QUALIFIER}{role}:{addr}" if role else f"{head}:{addr}"


@cache
def _layout(spec: tuple, role: str) -> PadLayout:
    return PadLayout(tuple(Binding(_layout_source(c, role), t, op, v) for c, t, op, v in spec),
                     frozenset(_layout_source(c, "") for c, _, _, _ in spec))


def layout_of(model, role: str = "") -> PadLayout:
    """`model`'s `PadLayout`, its rows under the qualifier `role` ("" the
    primary pad's bare rows). Asked every frame, so kept by the rows themselves."""
    spec = getattr(model, "layout", ())
    return _layout(spec, role) if spec else NO_LAYOUT


def chord_rows(rows: Iterable[Binding], held: Iterable[str],
               beside: Iterable[str] = ()) -> list[Binding]:
    """Of `rows`, all on one key, those a press with the `held` modifiers
    (`MODIFIERS` names) fires: a row fires when its modifiers **equal** the
    held modifiers that some row on the key names, so ``key:B`` and
    ``key:SHIFT+B`` never hear each other's press and a held modifier no
    row names changes nothing. `beside`: the modifiers another table's rows
    on the key name (the panel's own, `ui_nav`), which count as this
    table's do. `Router.keys` fires these; a panel key asks the same
    question to stand down for a row (`keys_fire`)."""
    rows = list(rows)
    if not rows:
        return []
    used = frozenset(beside).union(*(b.modifiers for b in rows))
    chord = frozenset(m.upper() for m in held) & used
    return [b for b in rows if b.modifiers == chord]


def keys_fire(table_rows: Iterable[Binding], name: str, held: Iterable[str],
              beside: Iterable[str] = ()) -> bool:
    """Does the live table fire anything on key `name` (a GLFW name, "O")
    pressed with the `held` modifiers? A panel key of its own — GRAPH's,
    the picker's ⌘O — asks this and stands down where it is True: a row the
    owner learns onto the key is the owner's.

    A disabled row acts on nothing (`act`), so it holds no key: it still
    claims its chord against the other rows on the key, as it does in
    `Router.keys`, but the press it claims fires nothing and the panel
    keeps it. `beside`: the modifiers the panel's own rows on the key name
    (`chord_rows`)."""
    on_key = [b for b in table_rows if b.scheme == "key" and b.key_name == name.upper()]
    return any(b.enabled for b in chord_rows(on_key, held, beside))


def move(p: Param, op: str, value: float = 1) -> tuple[str, dict[str, Any]] | None:
    """What a button's `op` does to `p`, as the control API's command: its verb and
    arguments, by where `p` is now. A `hold` row does nothing here, as who times the press fires it. None: it does nothing."""
    if p.kind is Kind.TEXT:
        return None
    if op == "step" and p.kind is Kind.CONTINUOUS:
        n = int(value)
        if p.wrap and p.taper is None:
            return "set", {"value": float(p.base or 0.0) + n * (p.hi - p.lo) / p.steps}
        return "set", {"norm": min(max(p.position() + n, 0), p.steps) / p.steps}
    if op == "step" and p.kind is Kind.TOGGLE and not int(value):
        return None
    if p.kind is Kind.TRIGGER:
        return "press", {}
    if op == "set":
        if p.kind is Kind.CONTINUOUS:
            return "set", {"norm": min(max(float(value), 0.0), 1.0)}
        return "set", {"on": bool(value)} if p.kind is Kind.TOGGLE else {"at": int(value)}
    if p.kind is Kind.TOGGLE:
        return ("set", {"on": not p.base}) if op in ("step", "toggle") else None
    if p.kind is Kind.ENUM and op in ("step", "toggle"):
        at = p.moved_to(int(value) if op == "step" else 1, wrap=op == "toggle")
        return None if at is None else ("set", {"at": at})
    return None


# --------------------------------------------------------------- the table

# ---- sink rows ----

def sink_target(role: str, channel: int) -> str:
    """A sink port's address, what a sink row's `target` holds:
    ``bridge:3``."""
    return f"{role}:{int(channel)}"


def parse_sink(target: str) -> tuple[str, int] | None:
    """``<role>:<channel>`` → (role, channel), or None when `target` is not
    one (a role is a name without ``:``, the channel a whole number ≥ 0)."""
    role, colon, ch = str(target).partition(":")
    if not colon or not role or ":" in ch or not ch.isdigit():
        return None
    return role, int(ch)


def sink_refusal(b: Binding) -> str | None:
    """Why a sink row cannot stand, or None: its source must be a param
    (``param:<id>``) or an analyzer's lane (``lane@<id>:<i>``,
    ``lane@<id>:*``), its target a sink port (``<role>:<channel>``)."""
    head, _, addr = b.source.partition(":")
    scheme = base_scheme(head)
    if scheme not in SINK_SCHEMES or not addr or (scheme == "param" and head != scheme):
        return (f"a sink row sends a param or an analyzer's lane (param:<id>, "
                f"lane@<id>:<i>), not {b.source!r}")
    if scheme == "lane" and head == scheme:
        return f"{b.source!r} names no analyzer: lane@<id>:<i> or lane@<id>:*"
    if scheme == "lane" and addr != "*" and not addr.isdigit():
        return f"{b.source!r} is not a lane (lane@<id>:<i> or lane@<id>:*)"
    if scheme == "param" and before_id_rule(addr):
        return (f"{b.source!r} names a node's param by its old id: run "
                f"{MIGRATE_TOOL} to lift it")
    if parse_sink(b.target) is None:
        return f"{b.target!r} is not a sink port (<role>:<channel>)"
    return None


def sink_rows_from_send(role: str, send: Iterable, lanes: int | None = None
                        ) -> tuple[list[Binding], list[str]]:
    """The bridge's ``send`` list as sink rows on `role`
    translated once: (rows, what could not be). Slot k of the
    list — "lane@analyzer:*", "lane@analyzer:3", "param:shape.1.bright" in
    lane order, the stars expanded — becomes the row on ``<role>:<k>``. A
    star is one row, on its first channel, and takes `lanes` channels (the
    default band layout's count when None) before the next entry, as the
    old list did on a meta controller with that many bands (`sink_values`: a row on a
    channel a star also fills wins it)."""
    n = len(BANDS) if lanes is None else int(lanes)
    rows: list[Binding] = []
    bad: list[str] = []
    k = 0
    for spec in send if isinstance(send, list | tuple) else [send]:
        spec = str(spec)
        b = Binding(spec, sink_target(role, k), SINK_OP)
        why = sink_refusal(b)
        if why is not None:
            bad.append(f"{spec!r}: {why}")
            continue
        rows.append(b)
        k += n if spec.endswith(":*") else 1
    return rows, bad


def band_count(audio, scheme: str) -> int:
    """How many bands the analyzer of lane scheme ``lane@<id>`` has while it
    is listed, its lanes resting or not; 0 for none."""
    find = getattr(audio, "analyzer", None)
    lst = find(scheme.partition("@")[2]) if find is not None else None
    return 0 if lst is None else int(lst.chain.n)


def sink_values(rows: Iterable[Binding], reg: Registry, analyzer=None) -> dict[int, float]:
    """This frame's readings for one sink, channel → u in [0, 1] (the
    device clamps and quantises): what its enabled rows send, read after
    `reg.apply()`. ``param:<id>`` is the param's **effective** norm
    (`eff_norm`: base + this frame's modulation; 0 for a trigger or an id
    the registry lacks, as the bridge always sent); ``lane@<id>:<i>`` an
    analyzer's lane as a route reads it, ``lane / CEIL`` (0 while it
    rests); ``lane@<id>:*`` every lane of it from its channel on, its band
    count whether it rests or not, so its lanes fall to 0 while it rests
    (nothing once it is no longer listed). A row on a channel a star also
    fills wins it. `analyzer` is the audio engine (`AudioEngine.lanes_of`)."""
    out: dict[int, float] = {}
    rows = [b for b in rows if b.enabled and b.is_sink]
    if not rows:
        return out
    vector = getattr(analyzer, "lanes_of", None) or (lambda scheme: None)
    seen: dict[str, np.ndarray | None] = {}

    def vec(head: str) -> np.ndarray | None:
        if head not in seen:
            seen[head] = vector(head)
        return seen[head]

    def lane(head: str, i: int) -> float:
        v = vec(head)
        if v is None or not 0 <= i < len(v):
            return 0.0
        return float(v[i])

    for b in rows:                       # the stars first: an explicit row wins its channel
        head, _, addr = b.source.partition(":")
        if addr == "*" and base_scheme(head) == "lane":
            k = b.sink[1]
            v = vec(head)
            n = len(v) if v is not None else band_count(analyzer, head)
            for i in range(n):
                out[k + i] = lane(head, i)
    for b in rows:
        head, _, addr = b.source.partition(":")
        scheme = base_scheme(head)
        if addr == "*" and scheme == "lane":
            continue
        k = b.sink[1]
        if k < 0:
            continue
        if scheme == "lane":
            out[k] = lane(head, int(addr)) if addr.isdigit() else 0.0
        elif scheme == "param":
            p = reg.get(addr)
            out[k] = 0.0 if p is None or p.kind is Kind.TRIGGER else float(p.eff_norm)
    return out


DESK = "desk"     # the store's `meta` key that holds the meta controller's rows


class DeskPlace:
    """The meta controller's rows in this Mac's store (``meta.desk`` of
    ``<machine>/machine.json``), read and written as the table's file would be
    (`exists`, `read_text`, `write_text`, `name`, `parent`). The meta
    controller's own saver (`metastore`) never writes this key."""

    def __init__(self, machine: Path | str):
        self.machine = Path(machine)
        self.parent = self.machine            # where an old MIDI map would wait
        self.name = f"{machinestore.FILE}'s {machinestore.META}.{DESK}"

    def __repr__(self) -> str:
        return f"DeskPlace({str(self.machine)!r})"

    def __eq__(self, other: object) -> bool:
        return isinstance(other, DeskPlace) and other.machine == self.machine

    def __hash__(self) -> int:
        return hash(("desk", self.machine))

    def __fspath__(self) -> str:
        return str(self.machine / machinestore.FILE)

    @property
    def parents(self):
        return (self.machine / machinestore.FILE).parents

    def stat(self):
        """The store file's: what a write of the rows moves."""
        return (self.machine / machinestore.FILE).stat()

    def exists(self) -> bool:
        return DESK in machinestore.read(self.machine, machinestore.META)

    def read_text(self) -> str:
        """The rows' document as text; OSError with none."""
        got = machinestore.read(self.machine, machinestore.META).get(DESK)
        if got is None:
            raise FileNotFoundError(self.name)
        return json.dumps(got)

    def write_text(self, text: str) -> int:
        """`text` (a table's document) as the key; OSError when the store would not take it."""
        machinestore.write(self.machine, machinestore.META, {DESK: json.loads(text)})
        return len(text)


def bindings_path(home: Path | str | None = None) -> Any:
    """Where the table lives: the meta controller's rows in the store under
    `home` (`DeskPlace`), home = the working directory unless told otherwise."""
    return DeskPlace(home if home is not None else ".")


def keymap() -> list[Binding]:
    """The keyboard table app.py used to hold (ui.CHEATSHEET is the human list)."""
    rows = [
        ("RIGHT", "shape.1.form", "step", 1), ("LEFT", "shape.1.form", "step", -1),
        ("SPACE", "shape.1.rotate", "toggle"), ("P", "shape.1.points", "toggle"),
        ("L", "shape.1.lines", "toggle"), ("F", "shape.1.faces", "toggle"),
        ("COMMA", "shape.1.speed", "step", -4), ("PERIOD", "shape.1.speed", "step", 4),
        ("M", "audio.mic", "toggle"), ("K", "audio.play", "toggle"),
        ("G", "output.passthrough", "toggle"),
        ("B", "tempo.tap", "fire"), ("SHIFT+B", "lfo.trigger", "fire"),
        *LOOP_KEY_ROWS,
    ]
    return [Binding(f"key:{k}", pid, op, *arg) for k, pid, op, *arg in rows]


def padmap() -> list[Binding]:
    """Xbox-layout gamepad buttons and the d-pad. A / Y the faces and lines,
    B / X the points and screen strokes, ↑ / ↓ the brightness; the
    left-stick click resets the camera, the right-stick click the 4D spin;
    BACK (``pad:VIEW``), tapped or held, chases the base (`deck.chase`) — but
    on a Sony pad, whose own layout has Create held as Record.
    The rows every controller shares: no row swaps a loadable patch, taps the tempo
    or saves, and ← / → and START are free."""
    rows = [
        ("pad:S", "shape.1.faces", "toggle"), ("pad:E", "shape.1.points", "toggle"),
        ("pad:W", "shape.1.screen_strokes", "toggle"), ("pad:N", "shape.1.lines", "toggle"),
        ("pad:VIEW", CHASE_PARAM, "momentary"),
        ("pad:LB", "shape.1.form", "step", -1), ("pad:RB", "shape.1.form", "step", 1),
        ("pad:LSTICK", "shape.1.reset", "fire"), ("pad:RSTICK", "shape.1.reset_w", "fire"),
        ("hat:N", "shape.1.bright", "step", 3), ("hat:S", "shape.1.bright", "step", -3),
    ]
    return [Binding(src, pid, op, *arg) for src, pid, op, *arg in rows]


def flight_rows(camera: str, role: str = "") -> list[Binding]:
    """The twin-stick rows that fly camera node `camera` (`camera.1`:
    `params._flight_params`) from a pad (`role` its qualifier, "" the
    primary): the right stick rolls (X) and pitches (Y, pulled back lifts
    the nose), the left stick's X yaws, the right trigger opens the throttle
    past its lever (half the range at full squeeze: the default lever's 0.5
    to full) and the left trigger brakes. Every row a push
    about the axis's rest, so a centred stick and released triggers leave
    the bases; each takes its axis off the sticks' steering job
    (`gamepad.steer`)."""
    axis = qualified("axis", role)
    rows = (("RX", "roll", 1.0), ("RY", "pitch", -1.0), ("LX", "yaw", 1.0),
            ("RT", "throttle", 0.5), ("LT", "brake", 1.0))
    return [Binding(f"{axis}:{a}", f"{camera}.fly.{key}", "push", depth) for a, key, depth in rows]


def held_by(p: Param, source: str, down: bool) -> bool | None:
    """A `momentary` row's press or release on a toggle, whichever road it came by (a pad, a desk,
    OSC): what the toggle is to be now, or None, as it is. It stays on while any source holds it, so
    brushing BACK does not end a chase the APC's button is still holding, or the other way about.
    `source` is the row's, which names its device. Kept on the param, the one thing the roads
    share. Who records a press owes `let_go` when its source can no longer release."""
    by = p.__dict__.setdefault("_pressed_by", set())
    if down:
        by.add(source)
        return True
    by.discard(source)
    return None if by else False


def let_go(reg, lost) -> list[Param]:
    """The one door for a source that will never release (a pad gone, a desk's
    cable, an OSC sender silent): every press whose source `lost(source)` says so
    is forgotten; the toggles nothing holds any more, which are to go off. A stale press
    would otherwise keep the toggle up against every later release, and a base
    chase left on goes on writing into the bases. Walks the registry, so a road
    calls it when something is lost, never once a frame."""
    out = []
    for p in reg:
        by = p.__dict__.get("_pressed_by")
        if by:
            gone = {s for s in by if lost(s)}
            by -= gone
            if gone and not by:
                out.append(p)
    return out


def latch_refusal(b: Binding) -> str | None:
    """Why `b` may not drive a held-only param (`HELD_ONLY`), or None: only a
    `momentary` row may — anything that could leave it on (a toggle, a set, a
    key or pad row that fires) would turn every bank pad's tap into a new
    loadable patch (the desk's SAVE) or go on committing the performer
    into the look (the base chase) until something turned it off."""
    if b.target in HELD_ONLY and b.op != "momentary":
        return f"{b.target} takes only a momentary row (held, never latched)"
    return None


def save_missing(rows: Iterable[Binding]) -> str | None:
    """A table with no row on the desk's SAVE because the owner's
    own row holds its control (track 8's clip stop: `seed_factory` adds
    SAVE only where nothing uses the note) — the line that says so on the
    SYSTEM page, so SAVE's absence is never silent. None when SAVE is there
    or its control is free (a table with no APC40 rows)."""
    rows = list(rows)
    if any(b.target == SAVE_PARAM for b in rows):
        return None
    save = Binding(f"note:{apc40.SAVE[1]}:{apc40.SAVE[0]}", SAVE_PARAM, "momentary")
    mine = next((b for b in rows if b.is_midi and b.overlaps(save)), None)
    if mine is None:
        return None
    return (f"SAVE not added: {save.source} is yours ({mine.target}) — the two-handed "
            "save needs track 8's clip stop free")


def seq_missing(rows: Iterable[Binding]) -> str | None:
    """`save_missing`'s line for the sequencer page — a table
    with no row on `seq.page` because the owner's own row holds SEND A —
    so the page's absence is never silent. None when the row is there or
    SEND A is free."""
    rows = list(rows)
    if any(b.target == SEQ_PAGE_PARAM for b in rows):
        return None
    page = Binding(SEQ_PAGE_SOURCE, SEQ_PAGE_PARAM, "toggle")
    mine = next((b for b in rows if b.is_midi and b.overlaps(page)), None)
    if mine is None:
        return None
    return (f"the sequencer page not added: {page.source} is yours ({mine.target}) — "
            "SEND A enters it")


def referee(rows: Iterable[Binding]) -> tuple[list[Binding], list[tuple[Binding, str]]]:
    """First performer per target wins: (kept, [(dropped row, why)]).

    What a loadable patch or a file gets instead of a prompt — the loader asks
    nothing, so the rule is fixed: table order decides. A loadable patch's row on a
    meta controller param (`meta_row_refusal`) goes first,
    on or off: it owns nothing and nothing may keep it.
    """
    kept: list[Binding] = []
    dropped: list[tuple[Binding, str]] = []
    owners: dict[str, Binding] = {}
    for b in rows:
        why = meta_row_refusal(b)
        if why is not None:
            dropped.append((b, why))
            continue
        if b.is_performer:
            cur = owners.get(b.target)
            if cur is not None:
                dropped.append((b, f"{b.target} is already performed by {cur.describe()}"))
                continue
            owners[b.target] = b
        kept.append(b)
    return kept, dropped


LAYER_WORDS = {"preset": "patch"}     # a desk row's `layer`, saved, in a person's words


def layer_word(layer) -> str:
    """A desk layer as a person reads it: the patch layer, the global layer."""
    return LAYER_WORDS.get(layer, str(layer))


def seed_factory(rows: Iterable[Binding], profile: str = "apc40"
                 ) -> tuple[list[Binding], list[str]]:
    """The factory rows a table is given where nothing uses their control:
    the APC40's (APC_NEW_ROWS), a reserved control's meta controller row
    when the table has none there (META_CONTROLS: Learn may not put one
    back), and the factory keys (KEY_NEW_ROWS). A row the owner put on one
    of those controls is never touched. An APC40 row is added only where no
    MIDI row of the table is on its control (`Binding.overlaps`: an
    any-channel row the owner wrote by hand holds every track's pad); a key
    row only where no row holds its chord, however its modifiers are ordered.
    Idempotent. Returns (rows, a note per row added)."""
    out, notes = list(rows), []
    used = {b.source for b in out}
    midi = [b for b in out if b.is_midi]
    for source, target, op, value, label in APC_NEW_ROWS if profile == "apc40" else ():
        new = Binding(source, target, op, value, feedback="led")
        if source in used or any(b.overlaps(new) for b in midi):
            continue
        out.append(new)
        notes.append(f"added {source} → {target} (the APC40 map: {label})")
    for f in factory_desk(profile):
        if (f.source in META_CONTROLS.get(profile, ())
                and not any(b.layer is None and b.overlaps(f) for b in midi)):
            out.append(f)
            notes.append(f"added {f.source} → {f.target} (reserved for the meta controller)")
    # "key:SUPER+SHIFT+Z" holds ⌘⇧Z as "key:SHIFT+SUPER+Z" does
    chords = {(b.key_name, b.modifiers) for b in out if b.scheme == "key"}
    for source, target, op, value in KEY_NEW_ROWS:
        new = Binding(source, target, op, value)
        if source in used or (new.key_name, new.modifiers) in chords:
            continue
        out.append(new)
        notes.append(f"added {source} → {target} (the factory keys)")
    return out, notes


# ---------------------------------------------------------------- macros
#
# One macro concept: a
# macro is a knob, `macro.1–8`, an ordinary param, with a list of
# subscribers. A *base* subscriber is a scene-setter: whenever the macro's
# base moves (a knob, the panel, a restore — never an offset) it sets its
# param's base to `from + m · (to − from)` along the param's own fader
# (`Router.follow_macros`). A *depth* subscriber scales one route: its row's
# depth is multiplied by `from + m · (to − from)` with m the macro's
# effective value, this frame's (`Router.modulate` runs the macro's node
# first) — so a performer riding
# a macro moves its depth subscribers only. Polarity is per subscriber; a
# depth range may cross zero, flipping the route partway through the throw.

# A subscriber's range is four params, ``macro.<k>.s<n>.<key>``, over its two
# stored ends: the ends themselves, and the window's centre and width. The pair
# the range is shown as (`Sub.window`) is the one a lane may drive.
RANGE_GROUP = "macro.range"
RANGE_KEYS = ("lo", "hi", "center", "width")
WINDOW_KEYS = ("center", "width")
DEPTH_REACH = 1.0        # a depth subscriber's ends: -DEPTH_REACH … DEPTH_REACH
_RANGE_ID = re.compile(r"(macro\.\d+)\.s\d+\.(?:lo|hi|center|width)")


def range_id(mid: str, n: int | None, key: str) -> str:
    return f"{mid}.s{n}.{key}"


def range_macro(pid: str | None) -> str | None:
    """The macro whose range param `pid` is, or None."""
    m = _RANGE_ID.fullmatch(pid or "")
    return m.group(1) if m else None


@dataclass
class Sub:
    """One subscriber: `base` names a param, or `depth` names a route by
    (source, target); `lo` / `hi` are the file's `from` / `to`. `window`: the
    range is held by its centre and width, not by its ends. `n` numbers it
    within its macro, for its range params' ids."""
    base: str | None = None
    depth: tuple[str, str] | None = None
    lo: float = 0.0
    hi: float = 1.0
    window: bool = False
    n: int | None = field(default=None, compare=False)
    # its range params by key, while a registry has them
    params: dict = field(default_factory=dict, compare=False, repr=False)

    @property
    def limits(self) -> tuple[float, float]:
        """What the range lives in: a fader's 0…1, or a depth's reach."""
        return (0.0, 1.0) if self.depth is None else (-DEPTH_REACH, DEPTH_REACH)

    def _span(self, lo: float, hi: float) -> tuple[float, float]:
        """`lo`…`hi` as it acts: a window keeps its width and stops its centre
        where an end would pass a limit. (Rounded: a centre put back must not
        read as an edit.)"""
        if self.window:
            bottom, top = self.limits
            half = min(abs(hi - lo), top - bottom) / 2
            mid = min(max((lo + hi) / 2, bottom + half), top - half)
            lo, hi = (mid - half, mid + half) if hi >= lo else (mid + half, mid - half)
        return round(lo, 9), round(hi, 9)

    def stored(self) -> tuple[float, float]:
        """(from, to) as set: the params' bases, whatever is riding them."""
        p = self.params
        if self.window and "center" in p and p["center"].modulated | p["width"].modulated:
            c, w = float(p["center"].base), float(p["width"].base)
            return round(c - w / 2, 9), round(c + w / 2, 9)
        lo, hi = (float(p[k].base) if k in p and p[k].modulated else v
                  for k, v in (("lo", self.lo), ("hi", self.hi)))
        return lo, hi

    @property
    def ridden(self) -> bool:
        """Is a lane on its range this frame?"""
        return any(p.modulated for p in self.params.values())

    def at(self, m: float) -> float:
        """The range's value at `m`, a lane on the range included."""
        lo, hi = self._span(self.lo, self.hi)
        return lo + m * (hi - lo)

    def rest_at(self, m: float) -> float:
        """The range's value at `m` as set."""
        lo, hi = self._span(*self.stored())
        return lo + m * (hi - lo)

    def release(self) -> None:
        """Hand the stored ends their bases back."""
        for p in self.params.values():
            if p.modulated:
                p._held = False
                p.apply()

    def show_as(self, window: bool) -> None:
        """Hold the range by its window or by its ends; neither moves it."""
        if window == self.window:
            return
        self.release()
        if not window:
            self.lo, self.hi = self._span(self.lo, self.hi)
        self.window = window

    def to_json(self) -> dict:
        d: dict = ({"base": self.base} if self.depth is None else
                   {"depth": {"source": self.depth[0], "target": self.depth[1]}})
        lo, hi = self.stored()
        d = {**d, "from": lo, "to": hi}
        if self.window:
            d["window"] = True
        return d

    @classmethod
    def from_json(cls, d: dict) -> Sub:
        lo, hi = float(d.get("from", 0.0)), float(d.get("to", 1.0))
        rest = {"lo": lo, "hi": hi, "window": bool(d.get("window", False)),
                "n": int(d["id"]) if "id" in d else None}
        if "depth" in d:
            dep = d["depth"]
            return cls(depth=(str(dep["source"]), str(dep["target"])), **rest)
        return cls(base=str(d["base"]), **rest)


def base_sub(p) -> Sub:
    """The base subscriber a macro's cable makes on param `p`: `from` where the param sits,
    `to` the top of its fader — or its bottom when it already sits at the
    top — so the knob has a throw from the day it lands: at 0 the scene as
    designed, at 1 the fader's end. The ends stay the performer's to
    edit on the macro's panel."""
    at = float(p.norm)
    return Sub(base=p.id, lo=at, hi=1.0 if at < 1.0 else 0.0)


@dataclass
class Macro:
    label: str = ""
    subs: list[Sub] = field(default_factory=list)

    def number(self) -> None:
        """Give every subscriber a number no other has."""
        taken: set[int] = set()
        for s in self.subs:
            if s.n is not None and s.n not in taken:
                taken.add(s.n)
            else:
                s.n = None
        for s in self.subs:
            if s.n is None:
                s.n = max(taken, default=0) + 1
                taken.add(s.n)

    def to_json(self) -> dict:
        self.number()
        d: dict = {"label": self.label} if self.label else {}
        # (a number is written only where its place does not give it)
        subs = [s.to_json() if s.n == k else {**s.to_json(), "id": s.n}
                for k, s in enumerate(self.subs, 1)]
        return {**d, "subs": subs}

    def meta_subs(self) -> list[str]:
        """The meta params this macro's subscribers name, a depth
        subscriber by its route's target."""
        names = (s.base if s.depth is None else s.depth[1] for s in self.subs)
        return [pid for pid in names if is_meta_id(pid)]

    @classmethod
    def from_json(cls, d: dict) -> Macro:
        m = cls(str(d.get("label", "")), [Sub.from_json(s) for s in d.get("subs", [])])
        # a subscriber with no number written has its place's
        for k, s in enumerate(m.subs, 1):
            if s.n is None:
                s.n = k
        m.number()
        return m

    @property
    def empty(self) -> bool:
        return not self.label and not self.subs


def is_macro(pid: str | None) -> bool:
    return bool(pid) and pid.startswith(MACRO_PREFIX) and pid[len(MACRO_PREFIX):].isdigit()


def macros_of(doc: dict | None) -> dict[str, Macro]:
    """A file's `macros` key as {id: Macro}."""
    return {mid: Macro.from_json(m) for mid, m in (doc or {}).items()}


# the words every door refuses a loadable patch's row on a meta param in
META_WORDS = "{pid} is the meta controller's, tuned before the show; no patch row may drive it"
# ...and on a meta param that is one per `Deck` (`preset.*`, `deck.chase`,
# `totem.*`, `poi.*`): a press of one is a person's, whatever it does
PER_DECK_WORDS = "{pid} is the meta controller's, one per deck, a person's own; no patch's row may drive it"


def meta_refusal(pid: str | None) -> str | None:
    """Why no row of a loadable patch may drive `pid`, or None when one may. The hard
    rule: tuning like an analyzer's drive (`band.<id>.gain`) happens before
    the show, and the refusal says which params belong in the loadable patch. By the
    id (`is_shared_meta_id`), so a table with no registry and a param this build
    has not made yet are still classed; it says what `part_of` says of every
    param a registry holds. And a meta param that is one per `Deck`: from a row a load lands on the other deck
    and a save writes over a slot's file, so a patch's row on `preset.*` would
    be one patch changing another, which the absolute rule forbids; `deck.chase`,
    `totem.*` and `poi.*` are a person's controls, in no look."""
    if is_shared_meta_id(pid):
        return META_WORDS.format(pid=pid)
    return PER_DECK_WORDS.format(pid=pid) if is_per_deck_meta_id(pid) else None


def desk_target(p: Param) -> bool:
    """Can a desk control be put on param `p`? Not on text (a knob cannot set
    it), not on SHIFT's own param, not on the desk's SAVE (a learned toggle or
    key would latch it on, and every bank pad's tap would then make a new
    loadable patch), and not on a meta param (`meta_refusal`): a desk row
    lands on the patch layer. The one rule the desk rows' target combo, the
    menu's "Learn desk" and a picked control's offer go by."""
    return (p.kind is not Kind.TEXT and p.id not in (SHIFT_PARAM, SAVE_PARAM)
            and meta_refusal(p.id) is None)


def meta_row_refusal(b: Binding, target: str | None = None) -> str | None:
    """`meta_refusal` for row `b` (aimed at `target`, when it is moving), but
    only if the row is a loadable patch's. The line is `is_meta_row`, what the
    meta controller's table holds, and no list of ids: a route of any op and
    a patch-layer desk row are a loadable patch's; an invariant or global-layer desk
    row (the APC's MASTER fader on `output.dim`), a key, a pad button and a
    sink are the meta controller's own and stay."""
    return None if is_meta_row(b) else meta_refusal(b.target if target is None else target)


def base_refusal(pid: str, reg: Registry | None = None) -> str | None:
    """Why a macro's base subscriber may not name `pid`, or None when it
    may. A base subscriber is a scene-setter
    a loadable patch carries, so it names a **performance** param — persisted, not
    an alias — never a meta controller one (a loadable patch never moves a meta controller base).
    With a registry the param's own group and flags decide; an id it lacks,
    or no registry, is judged by its group prefix, so a param this build
    has not made yet is kept when its group is a performance one."""
    p = reg.get(pid) if reg is not None else None
    if p is None:
        part = part_of_id(pid)
        if part == "shared_meta":
            return "a meta controller param, never a patch's"
        return None if part == "patch" else "not part of a patch"
    if part_of(p) == "shared_meta":
        return "a meta controller param, never a patch's"
    if p.alias:
        return "an alias, not part of a patch"
    if part_of(p) != "patch" or not p.persist:
        return "not part of a patch"
    return None


def settle_bases(doc: dict | None, reg: Registry | None = None
                 ) -> tuple[dict[str, Macro], list[str]]:
    """A file's `macros` key as {id: Macro}, each base subscriber that may
    not be one (`base_refusal`) dropped with a note, and each depth
    subscriber on a route onto a meta param (`meta_refusal`): no
    such route lands, so there is nothing for it to scale."""
    macros = macros_of(doc)
    notes: list[str] = []
    for mid, m in macros.items():
        keep = []
        for s in m.subs:
            why = base_refusal(s.base, reg) if s.base is not None else None
            depth = meta_refusal(s.depth[1]) if s.depth is not None else None
            if why is not None:
                notes.append(f"dropped {mid}'s base subscriber {s.base}: {why}")
            elif depth is not None:
                notes.append(f"dropped {mid}'s depth subscriber on {s.depth[0]} → "
                             f"{s.depth[1]}: {depth}")
            else:
                keep.append(s)
        m.subs = keep
    return macros, notes


def scale_refusal(b: Binding) -> str | None:
    """Why `b`'s `scale` is not one a stored row may carry, or None. A
    route's scale is the meta controller's attenuator, so it names a shared
    meta param (an analyzer's drive, `band.<id>.gain`); a macro attenuates a route
    as its depth subscriber."""
    if b.scale is None or is_shared_meta_id(b.scale):
        return None
    return (f"{b.source} → {b.target} is scaled by {b.scale}, which is no shared meta "
            "param")


# ---------------------------------------------------------------- the desk

def factory_desk(profile: str = "apc40") -> list[Binding]:
    """The profile's default MIDI map with its layers."""
    return [Binding.from_json(d) for d in apc40.DEFAULT_MAP] if profile == "apc40" else []


PICKUP_TOL = 1.5 / 127   # a knob "reaches" the value within this (midi.py)


def led_lit(b: Binding, p: Param) -> bool:
    """Is a note row's LED on for `p`'s state now — the device's light and
    the on-screen desk's (ui_desk.py) from one rule."""
    if p.kind is Kind.TOGGLE:
        return bool(p.value) if b.op != "set" else bool(p.value) == bool(b.value)
    if p.kind is Kind.ENUM:
        return p.value == int(b.value) if b.op == "set" else b.lit
    if p.kind is Kind.CONTINUOUS and b.op == "set":
        return abs(p.norm - float(b.value)) <= PICKUP_TOL
    if p.kind is Kind.TRIGGER:
        # the press echo, or a light the param carries itself (a trigger
        # declared with `lit=`: the METRONOME LED blinking on the beat)
        return b.lit or bool(p.get())
    return b.lit


def led_level(b: Binding, p: Param) -> int:
    """A note row's light as a level. 2: lit
    (`led_lit`). 1: a `set` row on an enum whose param says that choice
    holds something (`Param.has` — only the bank's `preset.select` does)
    and is not the one selected: a bank pad whose slot is filled. 0: off.
    The device's light (midi.py: the profile's `filled_of` at level 1) and
    the on-screen desk's (ui_desk.py) from one rule."""
    if led_lit(b, p):
        return 2
    has = getattr(p, "has", None)        # (a Param from before a hot reload has none)
    if b.op == "set" and p.kind is Kind.ENUM and has is not None and has(int(b.value)):
        return 1
    return 0


SHADES = ("off", "on", "hit", "muted", "held")


def led_shade(b: Binding, p: Param) -> str:
    """A note row's light by name, one of SHADES: a surface
    page's row says its own (`shade`, seq_page.py: a step "on", "muted" in
    a muted lane, "hit" under the playhead); any other row is `led_level`'s
    — "on" lit, "held" a filled bank pad, "off". The profile turns a shade
    into a velocity (apc40.SHADE); midi.py and ui_desk.py both read this."""
    shade = getattr(b, "shade", None)
    if shade is not None:
        return shade(p)
    return ("off", "held", "on")[led_level(b, p)]


def fine_gives_way(rows: Iterable[Binding], number: int, channel: int) -> bool:
    """Does an enabled row name the FINE button (any layer)? That row is the
    owner's, and the button gives way (an off row does not count). The one
    rule `midi.MidiIO._fine_control` acts on and the desk diagram draws by (`surface.desks`)."""
    return any(b.enabled and b.kind == "note" and b.number == number
               and b.channel in (None, channel) for b in rows)


def register_desk(reg: Registry, table: Bindings) -> None:
    """`desk.shift`: the layer latch as a toggle over the table — on while
    the global layer is up — so SHIFT is a row like any other (a note row
    toggles it, its LED reads it) and a page or key row can reach it too.
    Never saved, never performed. `desk.save`: the desk's SAVE held — a momentary row sets it, and while it is on a bank pad's tap
    saves instead of loading (midi.py); never saved, never performed.
    `desk.fine`: the desk's FINE held, the same shape. And
    `desk.slew`: the table's knob smoothing, a shared meta param
    the meta controller keeps and no loadable patch may name. The first table a registry meets
    keeps each. Every one is a shared meta param (group `desk`),
    so a deck's registry hands it to the meta controller registry and a second
    deck finds it there — declared once; each reads and writes the meta controller
    table (`MetaTable`: the latch, the slew, the pad's feel) through
    whichever deck's table declared it."""
    if SHIFT_PARAM not in reg:
        reg.toggle(SHIFT_PARAM, "Shift", lambda: table.layer == "global",
                   lambda v: table.set_layer("global" if v else "preset"), group="desk",
                   persist=False, modulatable=False,
                   tip="The APC40's SHIFT, latched: on, the desk shows the global layer "
                       "(the analyzer strip, the hand feel, BPM, the analyzer scenes); off, the "
                       "loaded patch's. Loading a patch turns it off.")
    if SAVE_PARAM not in reg:
        # held by the hand on SAVE, never saved: a reconnect lets go of it
        # (midi.MidiIO._enter), so a lost note-off cannot leave it down
        held = [False]
        reg.toggle(SAVE_PARAM, "Save", lambda: held[0],
                   lambda v: held.__setitem__(0, bool(v)), group="desk",
                   persist=False, modulatable=False,
                   tip="The APC40's SAVE (track 8's clip stop): hold it and tap a bank "
                       "pad to save the live state into that slot. An empty slot gets a "
                       "new patch; a filled one gets a new patch too (TRIP → TRIP 2) "
                       "and the old one stays in the patch list. Nothing is ever "
                       "overwritten. SAVE alone does nothing.")
    if FINE_PARAM not in reg:
        fine = [False]                  # (as SAVE's: `midi.HELD_PARAMS` lets go of it)
        reg.toggle(FINE_PARAM, "Fine", lambda: fine[0],
                   lambda v: fine.__setitem__(0, bool(v)), group="desk",
                   persist=False, modulatable=False,
                   tip=f"The desk's FINE button held: a knob moves its value {FINE_DIV} times "
                       "less for the same turn. Let go and the knob carries on from where the "
                       "value is.")
    if SLEW_PARAM not in reg:
        reg.continuous(SLEW_PARAM, "Knob smoothing",
                       lambda: getattr(table, "slew", 0.0),
                       lambda v: setattr(table, "slew", min(max(float(v), 0.0), SLEW_MAX_S)),
                       lo=0.0, hi=SLEW_MAX_S, group="desk", modulatable=False,
                       fmt=lambda v: "off" if v <= 0 else f"{v * 1000:.0f} ms",
                       tip="How long a value from a desk knob or fader takes to arrive. "
                           "Off: it jumps a detent at a time, as before. One setting for "
                           "every knob and fader; buttons and the cue knob are not smoothed.")
    _register_pad_feel(reg, table)
    seq_page.register(reg, table)       # `seq.page`, SEND A's latch


def declare_modifiers(reg: Registry, mods: Iterable[Modifier]) -> None:
    """The modifiers' params on `reg`, the way `fx.declare`
    adds an effect's: every ``mod.*`` param dropped, then ``mod.<n>.<p>``
    for each modifier's kind (`modifiers.PARAMS`), group ``mod`` — a
    patch group, so loadable patch content — modulatable, a view onto the
    modifier's `params`. A route onto one of a modifier that went away
    goes dormant, as for a deleted band."""
    reg.remove_prefix(modifiers.PREFIX)
    g = modifiers.GROUP
    for m in mods:
        for sp in modifiers.PARAMS[m.kind]:
            pid, label = modifiers.param_id(m.id, sp.key), f"mod {m.n} {sp.label}"
            vals, k = m.params, sp.key
            tip = f"{m.kind} {m.n}: {sp.tip}" if sp.tip else ""
            if sp.kind == "toggle":
                reg.toggle(pid, label, lambda v=vals, k=k: v[k] >= 0.5,
                           lambda x, v=vals, k=k: v.__setitem__(k, 1.0 if x else 0.0),
                           group=g, tip=tip)
            elif sp.kind == "enum":
                reg.enum(pid, label, lambda v=vals, k=k: round(v[k]),
                         lambda x, v=vals, k=k: v.__setitem__(k, float(int(x))),
                         list(sp.choices), group=g, tip=tip)
            else:
                reg.continuous(pid, label, lambda v=vals, k=k: v[k],
                               lambda x, v=vals, k=k: v.__setitem__(k, float(x)),
                               lo=sp.lo, hi=sp.hi, group=g, tip=tip, widget=sp.widget)


def _declare_range(reg: Registry, mid: str, s: Sub, label: str, playable: bool) -> None:
    """Subscriber `s`'s four range params on `reg`, over its stored ends; lanes
    may drive the pair it is shown as where the range is `playable`."""
    bottom, top = s.limits
    wide = top - bottom
    fmt = ((lambda v: f"{v * 100:.0f} %") if s.depth is None else (lambda v: f"{v:+.2f}"))

    def centre_put(v: float, s=s) -> None:
        half = (s.hi - s.lo) / 2
        s.lo, s.hi = round(float(v) - half, 9), round(float(v) + half, 9)

    def width_put(v: float, s=s) -> None:
        mid_ = (s.lo + s.hi) / 2
        s.lo, s.hi = round(mid_ - float(v) / 2, 9), round(mid_ + float(v) / 2, 9)

    rows = {"lo": ("at 0", lambda s=s: s.lo, lambda v, s=s: setattr(s, "lo", float(v)), bottom, top),
            "hi": ("at full", lambda s=s: s.hi, lambda v, s=s: setattr(s, "hi", float(v)), bottom, top),
            "center": ("center", lambda s=s: (s.lo + s.hi) / 2, centre_put, bottom, top),
            "width": ("width", lambda s=s: s.hi - s.lo, width_put, -wide, wide)}
    for key, (word, get, put, lo, hi) in rows.items():
        s.params[key] = reg.continuous(
            range_id(mid, s.n, key), f"{label} {word}", get, put, lo=lo, hi=hi, fmt=fmt,
            group=RANGE_GROUP, persist=False, widget="knob",
            modulatable=playable and (key in WINDOW_KEYS) == s.window)


PAD_FEEL = "desk.pad"     # the pad's feel: PAD_FEEL + ".feel" / ".attack" / …


def _register_pad_feel(reg: Registry, table: Bindings) -> None:
    """The pad's feel as six shared meta params over `table.pad_feel` (the
    mode; follow's attack and release; a spring's loadable patch, perceptual
    duration and bounce): the
    motion an `axis` lane travels with when its row names none, and the
    sticks' default steering job's (motion.py). Off, a stick is as it reads."""
    if f"{PAD_FEEL}.feel" in reg:
        return

    def get(k):
        return lambda: getattr(getattr(table, "pad_feel", OFF), k)

    def put(k, lo, hi):
        def set_(v):
            v = min(max(float(v), lo), hi)
            table.pad_feel = replace(getattr(table, "pad_feel", OFF), **{k: v})
        return set_

    reg.enum(f"{PAD_FEEL}.feel", "Stick feel",
             lambda: motion.MODES.index(getattr(table, "pad_feel", OFF).mode),
             lambda i: setattr(table, "pad_feel",
                               replace(getattr(table, "pad_feel", OFF),
                                       mode=motion.MODES[int(i) % len(motion.MODES)])),
             list(motion.MODES), group="desk", modulatable=False,
             tip="How the gamepad's sticks and triggers travel once read — their "
                 "routes (a row with no feel of its own) and their steering job. "
                 "off: as the hardware reads. follow: the analyzer's envelope — "
                 "attack away from rest, release back toward it, so a stick let go "
                 "glides home. spring: a damped spring toward the stick.")
    def ms(v):
        return f"{v * 1000:.0f} ms"
    reg.continuous(f"{PAD_FEEL}.attack", "Stick attack", get("atk"),
                   put("atk", 0.0, motion.ATK_MAX), lo=0.0, hi=motion.ATK_MAX,
                   group="desk", modulatable=False, fmt=ms,
                   tip="follow: how long a stick takes moving away from rest (63 %).")
    reg.continuous(f"{PAD_FEEL}.release", "Stick release", get("rel"),
                   put("rel", 0.0, motion.REL_MAX), lo=0.0, hi=motion.REL_MAX,
                   group="desk", modulatable=False, fmt=ms,
                   tip="follow: how long a stick takes going back toward rest (63 %) — "
                       "long, and the spring's snap becomes a glide.")
    springs = [*motion.SPRINGS, CUSTOM]

    def spring_get():
        m = getattr(table, "pad_feel", OFF)
        name = motion.spring_name(m.dur, m.bounce)
        return springs.index(name if name is not None else CUSTOM)

    def spring_set(i):
        name = springs[int(i) % len(springs)]
        if name != CUSTOM:              # custom: the knobs as they are
            dur, bounce = motion.SPRINGS[name]
            table.pad_feel = replace(getattr(table, "pad_feel", OFF), dur=dur, bounce=bounce)

    # derived from duration and bounce, which persist: it does not
    reg.enum(f"{PAD_FEEL}.spring", "Stick spring", spring_get, spring_set, springs,
             group="desk", modulatable=False, persist=False,
             tip="spring: a named spring — sets the duration and bounce below; "
                 "custom once either is moved off one.")
    reg.continuous(f"{PAD_FEEL}.duration", "Stick duration", get("dur"),
                   put("dur", motion.DUR_MIN, motion.DUR_MAX), lo=motion.DUR_MIN,
                   hi=motion.DUR_MAX, log=True, group="desk", modulatable=False, fmt=ms,
                   tip="spring: its perceptual duration — how long a move feels; "
                       "short is tight, long is lazy.")
    reg.continuous(f"{PAD_FEEL}.bounce", "Stick bounce", get("bounce"),
                   put("bounce", motion.BOUNCE_MIN, motion.BOUNCE_MAX),
                   lo=motion.BOUNCE_MIN, hi=motion.BOUNCE_MAX, group="desk",
                   modulatable=False, fmt=lambda v: f"{v * 100:.0f} %",
                   tip="spring: 0 arrives fastest without overshoot; above 0 it "
                       "overshoots and rings; below 0 it creeps.")



def legacy_planedrive(lanes, gain: float = 1.0) -> np.ndarray:
    """The reference's PLANEDRIVE from six lanes — what the legacy6 routes
    must land on shape.1.rate.* (tests/audio/test_lanes_in_range.py computes it from the
    offline driver's `out`; offline.py itself ends at the lanes)."""
    drive = np.ones(6)
    for i, b in enumerate(BANDS[: len(lanes)]):
        drive[b.plane] = b.dir * lanes[i] * DRIVE * gain
    return drive


def dumps_doc(d: dict) -> str:
    """A bindings document as file text: one row per line, so a diff reads
    as a binding."""
    rows = ",\n".join("  " + json.dumps(b) for b in d["bindings"])
    text = f'{{\n "schema": {json.dumps(d["schema"])},\n'
    text += f' "profile": {json.dumps(d["profile"])},\n'
    if d.get("sinks_seeded"):            # the sinks' `send` lists translated
        text += f' "sinks_seeded": {json.dumps(d["sinks_seeded"])},\n'
    text += f' "bindings": [\n{rows}\n ]'
    if d.get(UNITS_KEY):                 # the depths' units
        text += f',\n {json.dumps(UNITS_KEY)}: {json.dumps(d[UNITS_KEY])}'
    return text + "\n}\n"


def is_meta_row(b: Binding) -> bool:
    """A row `meta.desk` keeps: anything but a performer
    row (push / position, disabled ones too) and a patch-layer MIDI row —
    those are the loaded patch's. A sink row (`SINK_OP`) is
    the meta controller's."""
    # (the layer first: the undo stack reads this for every row, every frame,
    # and `is_midi` parses the source)
    return b.op not in MOD_OPS and not (b.layer == "preset" and b.is_midi)


# what a refused `meta.desk` is told: the tool that lifts an older one
MIGRATE_TOOL = "tools/migrate_library.py"
# midi.py's old map, which the tool reads into a `meta.desk` where none is
MIDI_MAP = "midi_map.json"
MIDI_MAP_WORDS = ("bindings: no meta controller rows yet, but {file} — run " + MIGRATE_TOOL
                  + " to read it into one. Nothing is written until then")
MIDI_MAP_UNSEEN_WORDS = ("bindings: no meta controller rows yet, and the MIDI map an old config.toml "
                         "names can't be looked at ({why}) — fix its [midi] map, or run " + MIGRATE_TOOL
                         + ". Nothing is written until then")


def old_midi_map(home: Path) -> Path | None:
    """The old MIDI map waiting in `home` for the tool, or None: the file
    an old ``config.toml`` left in `home` names in ``[midi] map`` (or in its first
    MIDI ``[[devices]]`` table's `map`), relative to `home`, when the key is there, else
    ``midi_map.json``; only if it exists. None of its rows are
    read, and nothing else of the config. OSError, naming the map, when
    whether it exists can't be told (a ``~user`` no one is, a folder that
    can't be looked into)."""
    name = MIDI_MAP
    try:
        data = tomllib.loads((home / "config.toml").read_text())
    except (OSError, ValueError):
        data = {}
    devices = data.get("devices")
    tables = [data.get("midi"), *(e for e in (devices if isinstance(devices, list) else ())
                                  if isinstance(e, dict) and e.get("kind") == "midi")]
    midi = next((t for t in tables if isinstance(t, dict)), None)
    if isinstance(midi, dict) and isinstance(midi.get("map"), str) and midi["map"]:
        name = midi["map"]
    try:
        old = Path(name).expanduser()
        old = old if old.is_absolute() else home / old
        return old if old.is_file() else None
    except (OSError, RuntimeError) as e:
        raise OSError(f"{name}: {e}") from e


OLD_WORDS = ("{file} is a {schema} file: this build reads " + SCHEMA + " only — run "
             + MIGRATE_TOOL + ". The file is untouched")
BAD_WORDS = ("{file}: {why} — this build reads the meta controller's rows of a " + SCHEMA
             + " file only; " + MIGRATE_TOOL + " lifts an older one. The file is untouched")


def refusal(data: object, *, where: str = FILE) -> str | None:
    """Why `data`, the document of the file `where`, is not a binding table
    this build reads, in words — None when it is: a ``hyperspace.bindings/18``
    table whose rows are all the meta controller's (`is_meta_row`), none
    latching a held-only param (`latch_refusal`) and none scaled by anything
    but a shared meta param (`scale_refusal`), with no ``pad_layout`` (the
    mark of a table an earlier build brought forward at each load). An older
    schema names the tool that lifts it."""
    if not isinstance(data, dict):
        return f"{where}: not a binding table"
    got = data.get("schema")
    if got != SCHEMA:
        kind, _, v = got.rpartition("/") if isinstance(got, str) else ("", "", "")
        if got is None:
            return OLD_WORDS.format(file=where, schema="schema-less")
        if kind == SCHEMA.rpartition("/")[0] and v.isdigit() and int(v) < SCHEMA_VERSION:
            return OLD_WORDS.format(file=where, schema=got)
        return f"{where}: unknown schema {got!r}. The file is untouched"
    rows = data.get("bindings")
    if not isinstance(rows, list) or not all(isinstance(d, dict) and "source" in d
                                             and "target" in d for d in rows):
        return BAD_WORDS.format(file=where, why="a row that is no source → target")
    held = [k for k in ("macros", "values") if k in data]
    if held:
        return BAD_WORDS.format(file=where, why=f"it holds a loadable patch's {held[0]}")
    if "pad_layout" in data:
        return BAD_WORDS.format(file=where, why="an earlier build wrote it (it holds pad_layout)")
    for d in rows:
        b = Binding.from_json(d)
        why = None if is_meta_row(b) else (f"{b.source} → {b.target} ({b.op}) is a "
                                           "loadable patch's row")
        why = why or latch_refusal(b) or scale_refusal(b)
        if why is not None:
            return BAD_WORDS.format(file=where, why=why)
    return None


# the attributes of a deck's table that are the meta table's:
# one value for every deck, read and written through the deck's
# table as before (`Bindings.<name>` is a property onto `meta_table`)
# the presses a meta table keeps for the control API until its frame takes them
PRESSES = 64
META_TABLE_ATTRS = ("path", "profile", "slew", "pad_feel", "said", "midi_roles",
                    "primaries", "row_schemes", "error", "refused", "sinks_seeded", "layer",
                    "layers", "layer_serial", "page", "page_serial")


class MetaTable:
    """The meta controller's half of the binding table: the meta controller's rows
    and the file they live in — `meta.desk`, which holds only them
    (`is_meta_row`: key, pad, hat, invariant and global-layer MIDI rows,
    sink rows) — and the meta controller's own state: the knob smoothing
    (`desk.slew`), the pad's feel, the desk's layer latch per MIDI role
    (`layer`, `layers`, `desk.shift`), the device registry's facts
    (`midi_roles`, `primaries`, `row_schemes`, which `Sources.follow`
    writes here), what the launch found in the file (`said`, `error`,
    `refused`) and the sink roles seeded from the config (`sinks_seeded`).

    One for the meta controller. Each deck's `Bindings` follows it (`follow`) and holds
    its rows by reference beside the deck's own (routes, the desk's loadable patch
    layer, the macros, the modifiers), so a deck's table is still one list;
    a meta row a deck learns, edits or drops is handed to every other
    deck's table at once (`Bindings._share`). The file is read by
    `Bindings.load(path)` into a first deck's table (its `.meta_table` is this
    table) and written here: `to_json`, `dumps`, `write`."""

    # knob smoothing in seconds (`desk.slew`, register_desk; midi.py reads
    # it): the meta controller's — its `values` keep it, meta.desk never does. On
    # the class, so a meta controller from before a hot reload has it too
    slew: float = 0.0
    # the surface page up on the desk (`Bindings.page`): the desk's, so it
    # stays up whichever deck the desk is on. On the class too
    page: object | None = None
    page_serial: int = 0
    # the pad's feel (`pad.feel` …, register_desk): the motion an `axis`
    # lane travels with when its row names none, and the sticks' default
    # steering job's (app.py). The meta controller's, on the class like `slew`
    pad_feel: Motion = OFF
    # what the launch found in the file, in one line, for the SYSTEM page
    # (app.py adds it to the page's notes): the refusal of a file this build
    # does not read, or a factory row not added because the owner's row holds
    # its control (`save_missing`, `seq_missing`). "" when there is nothing to say
    said: str = ""
    # the file was refused (`refusal`): the table is the factory's, and
    # `write` leaves the file as it is until the next launch reads it
    refused: bool = False
    # the MIDI devices' roles (the device registry sets them,
    # `DeviceRegistry.midi_roles`: the desk of this table's profile first,
    # then the device set's order): an unqualified MIDI row is the first
    # one's, another device's rows carry its role (``cc@launch:0:7``).
    # Empty — a bare table, the tests' — every unqualified row is the
    # one desk's, as before
    midi_roles: tuple[str, ...] = ()
    # every other scheme's primary device (the registry sets
    # it, `DeviceRegistry.primaries`): scheme → the role of the first
    # enabled device of its kind in list order, whose rows are unqualified
    # (``pad:S`` is the first pad's; a second pad's carry its role,
    # ``pad@p2:S``). Empty — a bare table — names no role
    primaries: dict[str, str] = {}  # noqa: RUF012 — never mutated: replaced whole
    # the schemes delivered as rows, never read as lanes (`_check`): the
    # table's own kinds, and any a listed device adds (`Router.use`)
    row_schemes: tuple[str, ...] = ROW_SCHEMES

    @property
    def inputs(self) -> listening.Inputs:
        """The named inputs every deck's listening tags match against: the
        library's (`library.MetaState.inputs`, handed over by `Deck.build`),
        else a list of its own."""
        got = self.__dict__.get("_inputs")
        if got is None:
            got = self.__dict__["_inputs"] = listening.Inputs()
        return got

    @inputs.setter
    def inputs(self, inputs: listening.Inputs) -> None:
        self.__dict__["_inputs"] = inputs

    def __init__(self, path: Path | None = None, profile: str = "apc40"):
        self.path = path
        self.profile = profile
        self.error = ""
        self.sinks_seeded: list[str] = []
        self.layer = "preset"
        self.layers: dict[str, str] = {}
        self.layer_serial = 0
        self._tables: list[weakref.ref] = []

    # ---- the decks' tables that follow it ----

    def follow(self, table: Bindings) -> None:
        """`table` holds this session's rows from now on (weakly held: a
        table no router keeps is forgotten). The first is the home: the
        table the file was read into."""
        if any(r() is table for r in self._tables):
            return
        self._tables.append(weakref.ref(table))

    @property
    def tables(self) -> list[Bindings]:
        """The live tables that follow this session, in the order they came."""
        live = [t for r in self._tables if (t := r()) is not None]
        if len(live) != len(self._tables):
            self._tables = [weakref.ref(t) for t in live]
        return live

    @property
    def rows(self) -> list[Binding]:
        """The meta controller's rows, in their order: one list in every deck."""
        tables = self.tables
        return [b for b in tables[0].bindings if is_meta_row(b)] if tables else []

    def set_rows(self, rows: Iterable[Binding]) -> None:
        """An undo's restore: these are the meta controller's rows now, in every deck's
        table, with each table's own after them as `Bindings._share` leaves
        them, and in the file, where a row lives the moment it changes."""
        tables = self.tables
        if not tables:
            return
        home = tables[0]
        home.bindings = [*rows, *(b for b in home.bindings if not is_meta_row(b))]
        home.dropped, home.notes = [], []
        home._share()
        for t in tables:
            t.redraw_serial += 1          # the rings and LEDs, no fader's catch
        home.rows_serial += 1
        self.write()

    def sinks(self, role: str | None = None, *, enabled: bool = True) -> list[Binding]:
        """The sink rows, the meta controller's: of `role`, enabled ones."""
        return [b for b in self.rows if b.is_sink and (not enabled or b.enabled)
                and (role is None or b.sink[0] == role)]

    # ---- the controls as a client hears and lights them ----

    def heard(self, source: str, layer: str | None) -> None:
        """A desk note or a pad button pressed: `source` as a row names it,
        `layer` the layer up on its device at the press (None for a pad). The
        control API says it to its clients (`surface.read.Watch`), whatever
        rows took the press; at most `PRESSES` wait for it."""
        got = self.__dict__.get("presses")
        if got is None:
            got = self.__dict__["presses"] = collections.deque(maxlen=PRESSES)
        got.append((source, layer))

    def take_presses(self) -> list[tuple[str, str | None]]:
        """The presses heard since the last take, in order; emptied."""
        got = self.__dict__.get("presses")
        if not got:
            return []
        out = list(got)
        got.clear()
        return out

    @property
    def claims(self) -> dict[str, tuple[str, str]]:
        """The controls a client's own rows hold (the control API's ``claim``):
        source → (the client's id, what the control does there, in words).
        Learn refuses a claimed control in those words (`learn.blocked`); a
        client's claims go when it does."""
        return self.__dict__.setdefault("client_claims", {})

    def claimed(self, source: str) -> str | None:
        """What a client's claim on the control `source` names says it does,
        or None: an any-channel claim holds every channel's control."""
        claims = self.__dict__.get("client_claims")
        if not claims:
            return None
        got = claims.get(source)
        if got is None:
            b = Binding(source, "", "toggle")
            got = next((w for s, w in claims.items()
                        if b.is_midi and Binding(s, "", "toggle").overlaps(b)), None)
        return None if got is None else got[1]

    @property
    def lights(self) -> dict[str, int]:
        """The desk LEDs a client lit (the control API's ``light``): note
        source → velocity. A row with feedback on the same control draws it
        instead (`midi.MidiIO.feedback`)."""
        return self.__dict__.setdefault("client_lights", {})

    # ---- the file ----

    def to_json(self, rows: Iterable[Binding] | None = None) -> dict:
        """The file's dict: the meta controller's rows only (`is_meta_row`) — never
        a performer row, a patch-layer row, the macros or any values;
        those are a deck's. `rows`: a table's whole list, of
        which the meta controller's are written (default: `rows`)."""
        rows = self.rows if rows is None else rows
        d = {"schema": SCHEMA, "profile": self.profile,
             "bindings": [b.to_json() for b in rows if is_meta_row(b)]}
        seeded = getattr(self, "sinks_seeded", None)
        if seeded:
            d["sinks_seeded"] = list(seeded)
        # the rows' depths are measured along the effect tapers
        d[UNITS_KEY] = {DEPTH_UNIT: DEPTH_TAPER}
        return d

    def dumps(self, rows: Iterable[Binding] | None = None) -> str:
        """The file text: one row per line, so a diff reads as a binding."""
        return dumps_doc(self.to_json(rows))

    def write(self, rows: Iterable[Binding] | None = None) -> None:
        """The meta controller's rows to the file (`to_json`). Nothing is
        written over a file the launch refused (`refused`): it stays as the
        owner had it for the tool that lifts it, and `error` says why."""
        if self.path is None or self.refused:
            return
        if isinstance(self.path, DeskPlace):
            try:
                self.path.write_text(self.dumps(rows))
                self.error = ""
            except OSError as e:
                self.error = f"bindings: {e}"
            return
        try:
            # a temp file beside it, then renamed over: a crash
            # mid-write never leaves half a file)
            tmp = self.path.with_name(f".{self.path.name}.{os.getpid()}.tmp")
            try:
                tmp.write_text(self.dumps(rows))
                tmp.replace(self.path)
            finally:
                tmp.unlink(missing_ok=True)
            self.error = ""
        except OSError as e:
            self.error = f"bindings: {e}"


def _meta_table_attr(name: str) -> property:
    """A deck table's view of the meta table's `name`."""
    return property(lambda self: getattr(self._sess(), name),
                    lambda self, v: setattr(self._sess(), name, v),
                    doc=f"The meta table's `{name}` (`MetaTable`).")


class NodeRows(Protocol):
    """What a table asks of `node_desk.NodeDesk`, which is the meta controller's and above
    this module."""

    def rows(self, role: str | None = None) -> list[Binding]: ...
    def serial(self, role: str | None = None) -> int: ...
    def under(self, b: Binding) -> bool: ...
    def away(self, b: Binding, role: str | None = None) -> bool | None: ...
    def routed(self) -> list[Binding]: ...
    def pressed(self) -> list[Binding]: ...


class Bindings:
    """A deck's table: rows of every scheme, indexed for the adapters.

    In memory the table holds the meta controller's rows — by reference, the
    meta table's (`meta_table`, `MetaTable`) — and this
    deck's own: the loaded patch's performer rows, patch layer, macros
    and modifiers, so `bindings`, `routes()`, `desk()`, `serves`, the
    referee and `dispatch` see one list as they always have. The file
    (`to_json`, `write`) holds only the meta controller's (`is_meta_row`), and
    the meta controller's state (`META_TABLE_ATTRS`: the slew, the pad feel, the layer
    latch, the meta controller facts, what the launch did to the file) is read and
    written through this table onto the meta table."""

    # the loaded patch's modifiers (`modifiers.Modifier`), in
    # id order: a tuple, always replaced whole (`set_modifiers`,
    # `add_modifier`, `remove_modifier`), so a table from before a hot
    # reload reads the class's empty one. The loadable patch's, never the file's:
    # `to_json` writes rows only, and `is_meta_row` is about rows
    modifiers: tuple[Modifier, ...] = ()
    modifiers_serial: int = 0    # bumped by every change: the Router's lanes follow
    # told after every `set_modifiers` — the loadable patch
    # points it at `LoadedPatch.settle_groups`, so a modifier removed by any
    # road leaves its GRAPH group in the same call (class-level: an
    # instance from before a hot reload has it)
    on_modifiers: Callable[[], None] | None = None
    # the loaded patch's listening tags (`listening.Tag`), in the order they
    # deal, one a param; always replaced whole (`set_tags`). `_filled` is what
    # the named inputs filled themselves with at this deck's last match
    # (`rematch`), None before the first
    tags: tuple[listening.Tag, ...] = ()
    _filled: dict[str, str] | None = None
    _places: dict[str, listening.Place] = {}  # noqa: RUF012 — replaced whole, never mutated
    _matched_by: object = None      # which load settled them (`listening.Matched.load`)
    # the surface page up on the first MIDI role's desk: an
    # object with `rows()` (seq_page.SeqPage), or None. Its rows shadow
    # every row on their controls, invariant ones included, while it is up;
    # they are in memory only — never in `bindings`, never saved, never
    # Learnable. `page_serial` counts the flips (`set_page`): midi.py
    # redraws the whole desk on one. The meta table's (`META_TABLE_ATTRS`)

    # (`node_desk.NodeDesk`): the rows this deck's loadable patch's node
    # mode derives for a desk. The deck's own, never the meta table's: one patch's
    # pointing is no row of the other's. Never in `bindings`, so never saved, no
    # learn's, and no pair asks over one (`Learn`). None: no rows
    node_desk: NodeRows | None = None

    # what the launch found in the file (`MetaTable.said`, `error`, `refused`):
    # properties onto the meta table, made from `META_TABLE_ATTRS` below
    said: str
    error: str
    refused: bool

    # the meta table's state (`META_TABLE_ATTRS`) is read and
    # written through this table — one property per name, made from the
    # list below the class (one list, one copy)

    @property
    def meta_table(self) -> MetaTable:
        """The meta table this deck's table follows."""
        return self._sess()

    def _sess(self) -> MetaTable:
        """The meta table — made here, from what the table held itself,
        for a table from before a hot reload (re-classed, never re-inited)."""
        s = self.__dict__.get("_meta_table")
        if s is None:
            s = MetaTable()
            for name in META_TABLE_ATTRS:
                if name in self.__dict__:
                    setattr(s, name, self.__dict__.pop(name))
            self.__dict__["_meta_table"] = s
            s.follow(self)
        return s

    def _share(self) -> None:
        """Hand this table's meta rows to every other deck's table that
        follows the meta controller: one set of `Binding` objects,
        first in each table's list, the deck's own rows after. A no-op with
        one deck."""
        others = [t for t in self._sess().tables if t is not self]
        if not others:
            return
        rows = [b for b in self.bindings if is_meta_row(b)]
        for t in others:
            t.bindings = [*rows, *(b for b in t.bindings if not is_meta_row(b))]
            t.rows_serial = getattr(t, "rows_serial", 0) + 1

    def __init__(self, bindings: Iterable[Binding] = (), *, path: Path | None = None,
                 profile: str | None = None, meta_table: MetaTable | None = None):
        # the meta table this deck's table follows — given,
        # its rows are this table's first (by reference) and `path` and
        # `profile` are its (one naming another is refused: the file is the
        # meta controller's); else a new one over `path` and `profile`
        own = list(bindings)
        shared = False
        if meta_table is None:
            meta_table = MetaTable(path=path, profile=profile or "apc40")
            self.bindings: list[Binding] = own
        elif (path is not None and path != meta_table.path) or (
                profile is not None and profile != meta_table.profile):
            raise ValueError("Bindings(meta_table=): the path and profile are the meta table's — "
                             f"{meta_table.path} / {meta_table.profile}")
        elif meta_table.tables:
            # (a meta row given that the meta controller
            # lacks is shared, never dropped — added after the meta controller's,
            # and handed to every deck by the `_share` below)
            have = meta_table.rows
            known = {json.dumps(b.to_json(), sort_keys=True) for b in have}
            extra = [b for b in own if is_meta_row(b)
                     and json.dumps(b.to_json(), sort_keys=True) not in known]
            self.bindings = [*have, *extra, *(b for b in own if not is_meta_row(b))]
            shared = bool(extra)
        else:
            # (a meta controller no table follows yet holds no rows —
            # the first table to follow it seeds them, its own given ones)
            self.bindings = own
        self.__dict__["_meta_table"] = meta_table
        meta_table.follow(self)
        # what the referee refused from the last loadable patch or file, (row, why),
        # for the status line to show until the next edit
        self.dropped: list[tuple[Binding, str]] = []
        # what the last load did to the table (`load`: a factory row added),
        # shown on the status line next to `dropped` until the next edit
        self.notes: list[str] = []
        # the macros' subscribers, {"macro.N": Macro}
        self.macros: dict[str, Macro] = {}
        self.macros_serial = 0        # bumped by set_macros: Router.follow_macros re-lands
        # a desk replacement redraws every ring and LED and clears the
        # faders' catch: the MIDI adapter watches this
        self.desk_serial = 0
        # an edit of a desk row in place (the panel): a redraw only,
        # never the faders' catch cleared — no base moved
        self.redraw_serial = 0
        # any row edited in place (`enable`, `move_route`, `replace_owner`'s
        # retarget): what a per-frame cache keys on beside the list's identity
        # and length (ui_pad's), so it never scans the rows to notice
        self.rows_serial = 0
        if shared:
            self._share()                 # (the meta rows it added, every deck's)

    # ---- construction ----

    @classmethod
    def factory(cls, profile: str = "apc40", path: Path | None = None) -> Bindings:
        """Keys, pad and the device profile's default MIDI map — its loadable patch
        layer too, the fresh loadable patch's desk, which the file never keeps. No
        performer rows: those are the loaded patch's (the
        house presets carry the legacy6 lane rows)."""
        return cls([*keymap(), *padmap(), *factory_desk(profile)], path=path, profile=profile)

    @classmethod
    def load(cls, path: Path | None, profile: str = "apc40") -> Bindings:
        """The file at `path`, else the factory table; then the factory rows
        a table is given where their controls are free (`seed_factory`), in
        memory only: the load never writes the file, the next edit does.

        The file must be one `refusal` passes: a ``hyperspace.bindings/18``
        table of the meta controller's rows. Any other (an older schema, a
        loadable patch's part, a file that won't parse) is refused in words:
        the table is the factory's, `error` and `said` say why, and the file
        stays as it is (`MetaTable.refused`) for `tools/migrate_library.py`,
        which lifts an older one. With no file but an old MIDI map waiting
        (`old_midi_map`), the table is refused the same way, so no write
        makes a ``meta.desk`` before the tool has read the old map."""
        try:
            old = (old_midi_map(path.parent) if path is not None and not path.exists()
                   else None)
            waits = None if old is None else MIDI_MAP_WORDS.format(file=old)
        except OSError as e:
            waits = MIDI_MAP_UNSEEN_WORDS.format(why=e)
        if waits is not None:
            t = cls.factory(profile, path)
            t.error = t.said = waits
            t.refused = True
            print(t.error, file=sys.stderr)
            return t
        if path is not None and path.exists():
            try:
                t = cls.from_json(json.loads(path.read_text()), path=path)
            except (OSError, ValueError, TypeError, KeyError, AttributeError) as e:
                t = cls.factory(profile, path)
                t.error = t.said = f"bindings: {e}"
                t.refused = True
                print(t.error, file=sys.stderr)
                return t
        else:
            t = cls.factory(profile, path)
        t.bindings, seeded = seed_factory(t.bindings, t.profile)
        t.notes += seeded
        for missing in (save_missing(t.bindings), seq_missing(t.bindings)):
            if missing is not None:      # said every launch, never written: the row is yours
                print(f"bindings: {path}: {missing}", file=sys.stderr)
                t.said = f"{t.said} · {missing}" if t.said else missing
        return t

    @classmethod
    def from_json(cls, data: dict, path: Path | None = None) -> Bindings:
        """A ``hyperspace.bindings/18`` document. One `refusal` refuses raises
        ValueError in its words, like a file that won't parse. Two owners on
        a target keep the first, the rest in `dropped` — the referee, not a
        prompt, since nobody is asking."""
        why = refusal(data, where=path.name if path is not None else FILE)
        if why is not None:
            raise ValueError(why)
        rows = [Binding.from_json(b) for b in data.get("bindings", [])]
        t = cls(rows, path=path, profile=data.get("profile", "apc40"))
        seeded = data.get("sinks_seeded")
        t.sinks_seeded = [str(r) for r in seeded] if isinstance(seeded, list) else []
        t.bindings, t.dropped = referee(t.bindings)
        t.notes = []
        return t

    def to_json(self) -> dict:
        """The file's dict: the meta controller's rows of this table only
        (`MetaTable.to_json`) — never a performer row, a patch-layer
        row, the macros or any values; those are the loaded patch's."""
        return self._sess().to_json(self.bindings)

    def dumps(self) -> str:
        """The file text: one row per line, so a diff reads as a binding."""
        return self._sess().dumps(self.bindings)

    def write(self) -> None:
        """The meta controller's rows to the file (`MetaTable.write`); nothing
        over a file the launch refused."""
        self._sess().write(self.bindings)

    # ---- queries ----

    def of(self, *schemes: str) -> list[Binding]:
        return [b for b in self.bindings if b.scheme in schemes]

    def midi(self) -> list[Binding]:
        return self.of(*MIDI_SCHEMES)

    def mods(self) -> list[Binding]:
        """The enabled performer rows, in table order — the Router's pass."""
        return [b for b in self.bindings if b.op in MOD_OPS and b.enabled]

    def routes(self) -> list[Binding]:
        """Every performer row, disabled ones too — what the matrix lists
        and a loadable patch saves."""
        return [b for b in self.bindings if b.op in MOD_OPS]

    def sinks(self, role: str | None = None, *, enabled: bool = True) -> list[Binding]:
        """The sink rows, in table order: those on `role`'s
        ports (None: every sink), only the enabled ones unless `enabled`
        is False."""
        return [b for b in self.bindings
                if b.is_sink and (role is None or b.sink[0] == role)
                and (b.enabled or not enabled)]

    def owner(self, pid: str) -> Binding | None:
        """The one performer on `pid`, or None — the referee's question."""
        return next((b for b in self.bindings if b.is_performer and b.target == pid), None)

    def route(self, kind: str, channel: int, number: int) -> list[Binding]:
        return [b for b in self.bindings if b.matches(kind, channel, number)]

    def for_param(self, pid: str, schemes: tuple[str, ...] = MIDI_SCHEMES) -> Binding | None:
        return next((b for b in self.bindings if b.target == pid and b.scheme in schemes), None)

    def routes_to(self, pid: str) -> list[Binding]:
        return [b for b in self.bindings if b.op in MOD_OPS and b.target == pid]

    # ---- the desk's devices ----

    def primary_role(self) -> str:
        """The first MIDI role listed — whose rows are unqualified — or ""
        when the table has been told none."""
        roles = getattr(self, "midi_roles", ())
        return roles[0] if roles else ""

    def is_primary(self, role: str | None) -> bool:
        """Is `role` the first MIDI role (None, "" and any role of a table
        told none are)?"""
        roles = getattr(self, "midi_roles", ())
        return not role or not roles or role == roles[0]

    def role_of(self, b: Binding) -> str:
        """The role a row belongs to: its qualifier, else — a MIDI row —
        the first MIDI role's, or — any other row — its
        scheme's primary device's (`primaries`; "" when told none)."""
        if b.device:
            return b.device
        if b.is_midi:
            return self.primary_role()
        return getattr(self, "primaries", {}).get(b.scheme, "")

    def serves(self, role: str | None, b: Binding) -> bool:
        """Is MIDI row `b` the device of `role`'s? An unqualified row is the
        first role's (and so is one qualified with that role's name); any
        other qualified row is its qualifier's only."""
        q = b.device
        if self.is_primary(role):
            return not q or q == role or q == self.primary_role()
        return q == role

    # ---- the desk: two layers under a latched SHIFT ----

    def invariant_rows(self) -> list[Binding]:
        """The enabled MIDI rows with no layer: the meta controller's controls."""
        return [b for b in self.bindings if b.is_midi and b.layer is None and b.enabled]

    def is_invariant(self, b: Binding, rows: list[Binding] | None = None) -> bool:
        """Is `b`'s control invariant — SHIFT (the first role's latch), or
        the control of an enabled layer-None row on the same device
        (`rows`, when the caller has them), or one of the profile's
        controls reserved for the meta controller (`META_CONTROLS`, on the first
        role's desk, as SHIFT, whatever the table holds on it)? A layered row on such a
        control never acts and never lights."""
        if not b.is_midi:
            return False
        bare, primary = _bare_row(b.bare), self.is_primary(b.device)
        if primary and (bare.overlaps(_SHIFT)
                        or any(bare.overlaps(x) for x in _reserved(self.profile))):
            return True
        # a page's control while it is up: the page's, so no Learn takes it.
        # Only for the desk as it stands (`rows` None): given `rows`, the
        # question is the table's own (a loadable patch's desk loaded under the
        # page keeps its rows there)
        if (rows is None and primary
                and any(bare.overlaps(x) for x in self.page_rows)):
            return True
        inv = self.invariant_rows() if rows is None else rows
        return any(x is not b and b.overlaps(x) for x in inv)

    @staticmethod
    def _controls(rows: Iterable[Binding], shift: bool = True) -> tuple[set, set, set]:
        """An index of `rows`' controls for `_on`: (kind, channel, number)
        of the one-channel rows, (kind, number) of the any-channel rows,
        (kind, number) of every row — SHIFT's with them for the first
        role's desk. `rows` are one device's (the qualifier is not in it)."""
        exact: set = set()
        wild: set = set()
        every: set = set()
        for x in (*rows, *((_SHIFT,) if shift else ())):
            k = (x.kind, x.number)
            every.add(k)
            if x.channel is None:
                wild.add(k)
            else:
                exact.add((x.kind, x.channel, x.number))
        return exact, wild, every

    @staticmethod
    def _on(b: Binding, index: tuple[set, set, set]) -> bool:
        """Does `b`'s control overlap one in the index (`Binding.overlaps`)?"""
        exact, wild, every = index
        k = (b.kind, b.number)
        if b.channel is None:
            return k in every
        return k in wild or (b.kind, b.channel, b.number) in exact

    def dispatch(self, kind: str, channel: int, number: int,
                 role: str | None = None) -> list[Binding]:
        """The rows a MIDI message from the device of `role` (None: the
        first MIDI role) goes to now: the invariant rows on its control,
        else the enabled rows of the layer that is up **on that device**
        (the latch is per role) — nothing else (no
        fall-through; a control the up layer does not map does nothing).
        A surface page's rows come first: on a page control
        they are all there is, and a disabled one does nothing. Node mode's
        rows are the patch layer's, ahead of its saved rows on the same
        control: under SHIFT the global layer is as it was, since a patch has
        no say there."""
        if self.is_primary(role):
            page = [b for b in self.page_rows if b.matches(kind, channel, number)]
            if page:
                return [b for b in page if b.enabled]
        rows = [b for b in self.route(kind, channel, number)
                if b.enabled and self.serves(role, b)]
        above = self.above_layers(kind, channel, number, role, rows)    # (one scan a message)
        if above is not None:
            return above
        layer = self.layer_of(role)
        if layer == "preset":
            node = [b for b in self.node_rows(role) if b.matches(kind, channel, number)]
            if node:
                return node
        return [b for b in rows if b.layer == layer]

    def above_layers(self, kind: str, channel: int, number: int, role: str | None = None,
                     rows: Iterable[Binding] | None = None) -> list[Binding] | None:
        """What answers a message ahead of every layer: the enabled invariant rows on its
        control, none at all on SHIFT or a reserved control, or None when the layers
        decide. `dispatch`'s rule, which node mode's fill asks too (`NodeDesk`): a control
        this holds is no degree of freedom, since a row there could never be reached.
        `rows`: a narrower list to look through than the table's, when the caller has one."""
        inv = [b for b in (self.bindings if rows is None else rows)
               if b.layer is None and b.enabled and b.matches(kind, channel, number)
               and self.serves(role, b)]
        if inv:
            return inv
        if self.is_primary(role) and (
                (kind == "note" and channel == 0 and number == _SHIFT.number)
                or any(x.matches(kind, channel, number) for x in _reserved(self.profile))):
            return []                # (their row disabled: still no layer's, `is_invariant`)
        return None

    def active(self, role: str | None = None) -> list[Binding]:
        """The MIDI rows of the device of `role` (None: the first MIDI
        role) that show on it now: every invariant row, and the up layer's
        rows on controls that are not invariant — and, first, a surface
        page's rows, which hide every row on their controls."""
        rows = [b for b in self.midi() if self.serves(role, b)]
        reserved = _reserved(self.profile) if self.is_primary(role) else ()
        index = self._controls([*(b for b in rows if b.layer is None and b.enabled), *reserved],
                               shift=self.is_primary(role))     # once a frame: an index,
        layer = self.layer_of(role)                             # not a pairwise scan
        page = self.page_rows if self.is_primary(role) else []
        if page:
            under = self._controls(page, shift=False)
            rows = [b for b in rows if not self._on(b, under)]
        node = self.node_rows(role) if layer == "preset" else []
        if node:
            under = self._controls(node, shift=False)
            rows = [b for b in rows if b.layer != "preset" or not self._on(b, under)]
        return [*page, *node, *(b for b in rows
                         if b.layer is None or (b.layer == layer and not self._on(b, index)))]

    @property
    def page_rows(self) -> list[Binding]:
        """The rows of the surface page that is up (`page`), else none."""
        return self.page.rows() if self.page is not None else []

    def set_page(self, page: object | None) -> None:
        """Put a surface page up (None: take it down). A flip bumps
        `page_serial`; nothing else about the table changes — the layer,
        the desk and SHIFT stay where they are."""
        if page is not self.page:
            self.page = page
            self.page_serial = getattr(self, "page_serial", 0) + 1

    def node_rows(self, role: str | None = None) -> list[Binding]:
        """The rows node mode derives for the desk of `role` on this deck (N1a,
        `node_desk`), as they stand: the same objects until what they say moves."""
        nd = self.node_desk
        return nd.rows(role) if nd is not None else []

    def under_node_mode(self, b: Binding) -> bool:
        """Is saved row `b` on a control node mode fills now, so it waits (N1a)?"""
        nd = self.node_desk
        return nd is not None and nd.under(b)

    def node_row_away(self, b: Binding, role: str | None = None) -> bool | None:
        """`b` as a picture of a controller asks (`role`; None, the first desk): None when
        node mode did not derive it, else whether that controller is on the other `Deck`
        (`NodeDesk.away`)."""
        nd = self.node_desk
        return nd.away(b, role) if nd is not None else None

    def node_routes(self) -> list[Binding]:
        """The rows node mode runs as routes on this deck (`NodeDesk.routed`): each pad's
        here. Never in `bindings`, so not in `mods`, `routes`, the file or the undo; `Router`
        joins them where it reads those."""
        nd = self.node_desk
        return nd.routed() if nd is not None else []

    def node_buttons(self) -> list[Binding]:
        """The pad button rows node mode fires on this deck (`NodeDesk.pressed`): each cycles a dropdown. Never in `bindings`, so not in the
        file or the undo; `Router.pad` hears them beside the table's."""
        nd = self.node_desk
        pressed = getattr(nd, "pressed", None)      # (a NodeDesk from before a hot reload)
        return pressed() if pressed is not None else []

    def node_rows_serial(self, role: str | None = None) -> int:
        """How many times those rows have changed: a desk redraws on one."""
        nd = self.node_desk
        return nd.serial(role) if nd is not None else 0

    def pad_serves(self, role: str, b: Binding) -> bool:
        """Is row `b` the pad's whose qualifier is `role` ("" the primary)? A second pad's those
        qualified with its role; the primary's the bare ones and, as a desk's `serves`, any
        qualified with the primary's own role (``pad@pad:S``)."""
        if b.device == role:
            return True
        own = getattr(self, "primaries", {}).get("pad", "")
        return not role and bool(own) and b.device == own

    def layer_of(self, role: str | None = None) -> str:
        """The layer up on the device of `role`: the first role's is
        `layer` (SHIFT's, `desk.shift`); another role's is its own, the
        patch layer until something latches it."""
        if self.is_primary(role):
            return self.layer
        return self.__dict__.setdefault("layers", {}).get(role, "preset")

    def set_layer(self, layer: str, role: str | None = None) -> None:
        if layer not in LAYERS:
            raise ValueError(f"no layer {layer!r}; one of {', '.join(LAYERS)}")
        if self.is_primary(role):
            if layer != self.layer:
                self.layer = layer
                self.layer_serial += 1
            return
        layers = self.__dict__.setdefault("layers", {})
        if layers.get(role, "preset") != layer:
            layers[role] = layer
            serials = self.__dict__.setdefault("layer_serials", {})
            serials[role] = serials.get(role, 0) + 1

    def layer_serial_of(self, role: str | None = None) -> int:
        """How many times the layer up on the device of `role` has changed:
        the first role's is `layer_serial` (SHIFT's), another role's its
        own count — so a desk redraws and re-arms its faders' pickup only
        when **its** latch flips (per desk), never on another's."""
        if self.is_primary(role):
            return self.layer_serial
        return self.__dict__.setdefault("layer_serials", {}).get(role, 0)

    def toggle_layer(self, role: str | None = None) -> str:
        """SHIFT's press: the other layer on that device. Returns the one
        now up."""
        self.set_layer("global" if self.layer_of(role) == "preset" else "preset", role)
        return self.layer_of(role)

    def drop_layer(self) -> None:
        """Back to the patch layer on every device — what a loadable patch
        load does."""
        self.set_layer("preset")
        for role in list(self.__dict__.setdefault("layers", {})):
            self.set_layer("preset", role)

    def desk(self) -> list[Binding]:
        """The patch layer's rows — what a loadable patch's `desk` holds."""
        return [b for b in self.bindings if b.is_midi and b.layer == "preset"]

    def set_desk(self, rows: Iterable[Binding | dict], *, load: bool = True) -> list[str]:
        """Replace every patch-layer row with `rows` (layer forced to
        "preset"), dropping with a note each row that is not a MIDI control,
        each on a meta param and each on an invariant control
        — but one of
        `RETIRED_DESK_ROWS` on an invariant control goes without a note:
        it is a factory row of an older desk (the sixteen shape
        pads every earlier loadable patch holds), nothing the owner mapped. Drop
        to the patch layer
        and ask the adapter to redraw the desk and clear the faders'
        catch (`desk_serial`). Returns the notes; the file is not written —
        the desk is the loaded patch's.

        ``load=False`` is an undo's restore (undo.py): the same
        replacement and the same dropping rules, but only a redraw is
        asked for (`redraw_serial`) — the layer that is up stays up and no
        fader's catch is cleared, because nothing was loaded."""
        keep = [b for b in self.bindings if not (b.is_midi and b.layer == "preset")]
        inv = [b for b in keep if b.is_midi and b.layer is None and b.enabled]
        notes: list[str] = []
        new: list[Binding] = []
        for r in rows:
            b = replace(r) if isinstance(r, Binding) else Binding.from_json(r)
            b.layer = "preset"
            if not b.is_midi:
                notes.append(f"dropped {b.source} → {b.target}: not a desk control")
            elif latch_refusal(b) is not None:
                notes.append(f"dropped {b.source} → {b.target} ({b.op}): {latch_refusal(b)}")
            elif self.is_invariant(b, inv):
                if (b.source, b.target, b.op, float(b.value)) in RETIRED_DESK_ROWS:
                    continue
                notes.append(f"dropped {b.source} → {b.target}: that control is "
                             "invariant, the meta controller's")
            elif (why := meta_row_refusal(b)) is not None:
                notes.append(f"dropped {b.source} → {b.target}: {why}")
            else:
                new.append(b)
        self.bindings = keep + new
        if load:
            self.desk_serial += 1
            self.drop_layer()
        else:
            self.redraw_serial = getattr(self, "redraw_serial", 0) + 1
        return notes

    # ---- the macros' subscribers ----

    def macros_doc(self) -> dict:
        """{id: {"label", "subs"}} for every macro that has either — the
        file's `macros` key."""
        return {mid: m.to_json() for mid, m in sorted(self.macros.items(),
                                                     key=lambda kv: _macro_n(kv[0]))
                if not m.empty}

    def set_macros(self, doc: dict | None, reg: Registry | None = None) -> list[str]:
        """Replace every macro's label and subscribers with `doc`'s (the
        `macros` key's shape); the router re-lands the base subscribers on
        its next `follow_macros`. A base subscriber on anything but a
        patch param — a meta controller one above all — is dropped
        (`settle_bases`, judged against `reg` when given). Returns a note
        per subscriber dropped."""
        self.macros, notes = settle_bases(doc, reg)
        self.macros_serial += 1
        return notes

    def set_macro_label(self, mid: str, label: str) -> None:
        """Macro `mid`'s label (the macro made on its first edit)."""
        self.macros.setdefault(mid, Macro()).label = label
        self.macros_serial += 1

    def add_sub(self, mid: str, sub: Sub, reg: Registry | None = None) -> None:
        """A subscriber added to macro `mid` (made on its first edit).
        Raises `ValueError` before anything moves for a base subscriber
        `base_refusal` refuses."""
        if sub.base is not None and (why := base_refusal(sub.base, reg)) is not None:
            raise ValueError(f"{sub.base}: {why}")
        m = self.macros.setdefault(mid, Macro())
        m.subs.append(sub)
        m.number()
        self.macros_serial += 1

    def set_sub(self, mid: str, k: int, reg: Registry | None = None, **cells: Any) -> None:
        """Subscriber `k` of macro `mid` given `cells` (``base``, ``depth``,
        ``lo``, ``hi``, ``window``); a base subscriber's ``base`` and a depth one's
        ``depth`` only. Raises `ValueError` before anything moves for no
        such subscriber, a cell it has not, or a base `base_refusal` refuses."""
        m = self.macros.get(mid)
        if m is None or not 0 <= k < len(m.subs):
            raise ValueError(f"{mid} has no subscriber {k}")
        s = m.subs[k]
        allowed = {"lo", "hi", "window", "depth" if s.depth is not None else "base"}
        bad = sorted(set(cells) - allowed)
        if bad:
            raise ValueError(f"subscriber {k} of {mid} takes {', '.join(sorted(allowed))}, "
                             f"not {', '.join(bad)}")
        if cells.get("base") is not None and (why := base_refusal(cells["base"], reg)) is not None:
            raise ValueError(f"{cells['base']}: {why}")
        if "window" in cells:
            s.show_as(bool(cells.pop("window")))
        if {"lo", "hi"} & set(cells):
            s.release()
        for name, v in cells.items():
            setattr(s, name, v)
        self.macros_serial += 1

    def remove_sub(self, mid: str, k: int) -> Sub:
        """Subscriber `k` of macro `mid` taken out; returns it. Raises
        `ValueError` for no such subscriber."""
        m = self.macros.get(mid)
        if m is None or not 0 <= k < len(m.subs):
            raise ValueError(f"{mid} has no subscriber {k}")
        m.number()
        gone = m.subs.pop(k)
        self.forget_range(mid, gone)
        self.macros_serial += 1
        return gone

    def forget_range(self, mid: str, s: Sub) -> None:
        """A subscriber is going: the rows onto its range go with it."""
        s.release()
        if s.n is None:
            return
        ids = {range_id(mid, s.n, key) for key in RANGE_KEYS}
        if any(b.target in ids for b in self.bindings):
            self.bindings = [b for b in self.bindings if b.target not in ids]
            self.rows_serial = getattr(self, "rows_serial", 0) + 1
        if any(t.param in ids for t in self.tags):
            self.set_tags([t for t in self.tags if t.param not in ids])

    def depth_subs(self, b: Binding) -> list[tuple[str, Sub]]:
        """(macro id, subscriber) for every depth subscriber naming `b`'s route."""
        key = (b.source, b.target)
        return [(mid, s) for mid, m in self.macros.items() for s in m.subs
                if s.depth == key]

    def move_route(self, b: Binding, *, source: str | None = None,
                   target: str | None = None) -> None:
        """Re-point a route's source or target, its depth subscribers with
        it — a subscriber names its route by (source, target), so an edit
        that moved only the row would leave the macro behind. Raises
        `ValueError` before anything moves when a loadable patch's row is aimed at a
        meta param."""
        why = meta_row_refusal(b, target) if target is not None else None
        if why is not None:
            raise ValueError(why)
        old = (b.source, b.target)
        if source is not None:
            b.source = source
        if target is not None:
            b.target = target
        self.rows_serial = getattr(self, "rows_serial", 0) + 1
        if b.is_midi:
            self.redraw(b)
        self._follow_route(old, (b.source, b.target))

    def redraw(self, b: Binding | None = None) -> None:
        """A desk row changed: the MIDI adapter redraws the desk, and only
        redraws (no base moved, so the faders keep their catch)."""
        if b is not None:
            b.last_out = None
        self.redraw_serial = getattr(self, "redraw_serial", 0) + 1

    def _follow_route(self, old: tuple[str, str], new: tuple[str, str] | None) -> None:
        """The route `old` moved to `new` (None: it is gone). While another
        route still has `old`'s pair its subscribers stay; otherwise they
        follow it, or go with it."""
        if old == new or any(x.op in MOD_OPS and (x.source, x.target) == old
                             for x in self.bindings):
            return
        for mid, m in self.macros.items():
            if new is None:
                m.number()
                for s in [s for s in m.subs if s.depth == old]:
                    m.subs.remove(s)
                    self.forget_range(mid, s)
            else:
                for s in m.subs:
                    if s.depth == old:
                        s.depth = new

    # ---- edits ----

    def _lane_only(self, b: Binding) -> bool:
        """Is `b`'s source read only as a lane — continuous, and not a
        scheme some listed device delivers as rows (`row_schemes`)?"""
        if b.scheme == PAIR_SCHEME and b.op == "step":   # `Router.pad`'s row
            return False
        return is_continuous(b.scheme) and b.scheme not in getattr(self, "row_schemes", ())

    def refusal(self, b: Binding) -> str | None:
        """The words `_check` raises `ValueError` with for `b` whoever holds
        its target — a sink's refusal, an op a continuous source has not, a
        row no file may hold, a loadable patch's row on a meta param — or None. Read-only: a caller about to move
        other rows for `b` asks first (a one-owner
        source's other rows go only once `b` is sure to land)."""
        if b.is_sink:
            return sink_refusal(b)
        if self._lane_only(b) and b.op not in MOD_OPS:
            return (f"{b.op!r} is not an op for a {b.scheme} source; "
                    f"one of {', '.join(MOD_OPS)}")
        return latch_refusal(b) or meta_row_refusal(b)

    def _check(self, b: Binding) -> None:
        """The referee: a performer joining the table (or waking up) must
        find its target free, or held by itself. A continuous source has
        no other op — `abs` is MIDI's, the one path is Router.modulate. (A
        scheme a device delivers as rows — `row_schemes`, which the device
        registry extends through `Router.use` — is not continuous here.)"""
        why = self.refusal(b)
        if why is not None:
            raise ValueError(why)
        if b.is_sink or not b.is_performer:      # a value going out: no referee
            return
        cur = next((x for x in self.bindings
                    if x is not b and x.is_performer and x.target == b.target), None)
        if cur is not None:
            raise Owned(cur, b)

    def bind(self, b: Binding, *, write: bool = True) -> list[Binding]:
        """A control drives one param; a param keeps one control per role.

        Drops every row on the same physical control (`Binding.overlaps`:
        an any-channel row on that knob included, so learning ``cc:0:16``
        where the loadable patch has ``cc:*:16`` leaves one row, not two), and the
        param's previous binding in the same role: a knob (any cc or pitch
        binding) when learning a knob, or a button of the same op and value
        when learning a button — so a param's step buttons survive a knob
        learn. Only rows of `b`'s own layer go: a patch-layer learn never takes
        an invariant or a global row with it, nor the reverse. A continuous source's row (a hand learn) is a performer
        like any route: `add` — `Owned` if the target is taken. The file
        is written unless `write` is False (a knob Learn: the row is the
        loaded patch's). Returns the rows dropped.
        """
        why = latch_refusal(b) or meta_row_refusal(b)
        if why is not None:
            raise ValueError(why)
        if not b.is_midi:
            self.add(b)
            if write:
                self.write()
            return []

        def same_role(x: Binding) -> bool:
            # one control per param *per desk*: a knob learned
            # on a second desk leaves the param's knob on the APC40 alone
            if x.target != b.target or not x.is_midi or self.role_of(x) != self.role_of(b):
                return False
            if b.scheme == "note":
                return x.scheme == "note" and x.op == b.op and x.value == b.value
            return x.scheme in ("cc", "pitch")

        # the layers are apart: a row only ever replaces
        # rows of its own layer
        def apart(x: Binding) -> bool:
            return x.layer != b.layer

        gone = [x for x in self.bindings
                if not apart(x) and (x.overlaps(b) or same_role(x))]
        self.bindings = [x for x in self.bindings if not any(x is g for g in gone)]
        self.bindings.append(b)
        self.dropped, self.notes = [], []
        if is_meta_row(b) or any(is_meta_row(g) for g in gone):
            self._share()                 # the meta controller's rows, every deck's
        if write:
            self.write()
        return gone

    def unbind(self, pid: str) -> list[Binding]:
        """Right-click → Unbind: the loaded patch's desk rows on `pid` go
        — the loadable patch is edited, not saved, so no file is
        written; a meta row (invariant or global) stays, it is edited in
        `meta.desk`. Returns the rows removed."""
        gone = [b for b in self.bindings
                if b.target == pid and b.is_midi and b.layer == "preset"]
        self.bindings = [b for b in self.bindings if not any(b is g for g in gone)]
        if gone:
            self.dropped, self.notes = [], []
            self.redraw_serial += 1
        return gone

    def add(self, b: Binding) -> Binding:
        """A route (or any row) added at runtime — the routing matrix's
        edit. Raises `Owned` when the target has another performer."""
        self._check(b)
        self.bindings.append(b)
        self.dropped, self.notes = [], []
        if is_meta_row(b):
            self._share()                 # the meta controller's rows, every deck's
        return b

    def replace_owner(self, new: Binding, *, target: str | None = None) -> Binding | None:
        """The prompt's *Replace*, and the one way a performer takes a
        taken target: whoever performs it *now* goes — read here, at
        commit, not when the question was asked, so a row that landed
        while the prompt was up goes too — and `new` performs it. A row
        not yet in the table is added (a new route, a learn); a row already
        in it is retargeted to `target` when one is given and woken if it
        slept. Returns the row removed (None when the target was free).
        Raises only for what the referee can't allow whatever goes: a bad
        op on a continuous source (`ValueError`), or a second owner still
        standing after the swap (`Owned`), or a loadable patch's row on a meta param
        (`ValueError`), said before anything moves."""
        pid = new.target if target is None else target
        why = meta_row_refusal(new, pid)
        if why is not None:
            raise ValueError(why)
        if self._lane_only(new) and new.op not in MOD_OPS:
            self._check(new)                     # says why, before anything moves
        cur = self.owner(pid)
        if cur is new:
            return None
        if cur is not None:
            self.remove(cur)
        if any(x is new for x in self.bindings):
            old = (new.source, new.target)
            new.target, new.enabled = pid, True
            self.rows_serial = getattr(self, "rows_serial", 0) + 1
            self._check(new)
            self._follow_route(old, (new.source, new.target))
        else:
            new.target = pid
            self.add(new)
        self.dropped, self.notes = [], []
        return cur

    def enable(self, b: Binding, on: bool = True) -> None:
        """A row's checkbox. Waking a row is joining the table as far as
        the referee is concerned — `Owned` if its target was taken while
        it slept; the row stays off."""
        if on and not b.enabled:
            b.enabled = True
            try:
                self._check(b)
            except (Owned, ValueError):
                b.enabled = False
                raise
        b.enabled = on
        self.rows_serial = getattr(self, "rows_serial", 0) + 1
        if not b.is_sink:                 # a sink is no row of the patch's: its notes stay
            self.dropped, self.notes = [], []

    def gate(self, b: Binding, when: str | None) -> None:
        """A row's gate: the switch (a lane address) that has to be held for
        it to act; None: it acts ungated."""
        b.when = when
        self.rows_serial = getattr(self, "rows_serial", 0) + 1
        self.dropped, self.notes = [], []

    TUNED = ("op", "value", "rest", "scale", "motion", "when")   # the cells `tune` sets

    def tune(self, b: Binding, **cells: Any) -> None:
        """A row's cells (`TUNED`: its op, depth, rest, scale, feel and gate)
        set in place. Raises `ValueError` before anything moves for a cell
        it does not set, or for the row they would make that the referee
        refuses (`refusal`): an op its source has not."""
        bad = sorted(set(cells) - set(self.TUNED))
        if bad:
            raise ValueError(f"a row's cells are {', '.join(self.TUNED)}, not {', '.join(bad)}")
        why = self.refusal(replace(b, **cells))
        if why is not None:
            raise ValueError(why)
        for k, v in cells.items():
            setattr(b, k, v)
        self.rows_serial = getattr(self, "rows_serial", 0) + 1
        self.dropped, self.notes = [], []

    def remove(self, b: Binding) -> None:
        """Take a row out; a route's depth subscribers go with it unless
        another route has the same (source, target)."""
        self.bindings = [x for x in self.bindings if x is not b]
        if b.is_midi:
            self.redraw()
        if is_meta_row(b):
            self._share()                 # gone from every deck
        if b.op in MOD_OPS:
            self._follow_route((b.source, b.target), None)
        if not b.is_sink:                 # a sink is no row of the patch's: its notes stay
            self.dropped, self.notes = [], []

    routes_replaced_n = 0     # `set_routes` so far (a load, an undo): a held question

    def set_routes(self, routes: Iterable[Binding]) -> None:
        """Replace every performer row, keeping the input bindings. Two
        rows on one target: the first stays, the rest go to `dropped`."""
        kept, self.dropped = referee(routes)
        self.notes = []
        self.bindings = [b for b in self.bindings if b.op not in MOD_OPS] + kept
        self.routes_replaced_n += 1

    # ---- the listening tags ----

    def set_tags(self, tags: Iterable[listening.Tag]) -> list[str]:
        """Replace every listening tag; returns a note for each left out: one
        on a meta param (`meta_refusal`), or a second on a param."""
        notes: list[str] = []
        kept: dict[str, listening.Tag] = {}
        for t in tags:
            why = meta_refusal(t.param)
            if why is None and t.param in kept:
                why = "it listens already"
            if why is not None:
                notes.append(f"dropped the listening tag on {t.param}: {why}")
                continue
            kept[t.param] = t
        self.tags = tuple(kept.values())
        if self._filled is not None:        # an analyzer named just now, and there
            new = {k: s for k, s in self.meta_table.inputs.fill_named(self.tags).items()
                   if k not in self._filled}
            if new:
                self._filled = {**self._filled, **new}
                self._places = {**self._places, **self.meta_table.inputs.places(new)}
        writes.mark()
        return notes

    def listens_doc(self) -> tuple[listening.Tag, ...]:
        """The tags as the undo holds them (`undo.Undo`)."""
        return self.tags

    def set_listens(self, doc: Iterable[listening.Tag]) -> None:
        self.set_tags(doc)

    def rematch(self) -> None:
        """Fill the named inputs again, for this deck: a load, or a person
        asking. Nothing else moves an input that has a source."""
        inputs = self.meta_table.inputs
        self._settle({**inputs.fill(), **inputs.fill_named(self.tags)})

    def _settle(self, filled: dict[str, str]) -> None:
        self._filled, self._places = filled, self.meta_table.inputs.places(filled)

    def matched(self) -> listening.Matched:
        """What this deck's inputs are settled on, for `set_matched`: a load's
        undo step holds it, and a copy of the deck starts from it."""
        filled = self._fill()
        dealt = listening.deal(self.tags)
        return listening.Matched(filled, self._places, tuple(
            filled.get(listening.at_key(t.name, t.at) if t.at else "", filled.get(dealt[t.param]))
            for t in self.tags), self._matched_by)

    def set_matched(self, was: listening.Matched) -> None:
        """Settle on `was` and not on what a match would find now."""
        self._filled, self._places = dict(was.filled), dict(was.places)
        self._matched_by = was.load

    def match_as(self, other: Bindings) -> None:
        """Settle on what `other`, the table of the deck copied, is settled on."""
        self.set_matched(replace(other.matched(), load=self._matched_by))

    def match_load(self) -> None:
        """`rematch` for a load: its undo step puts back what was settled before."""
        self.rematch()
        self._matched_by = object()

    def _fill(self) -> dict[str, str]:
        """What this deck's inputs filled themselves with, each at its band's
        index now (`listening.Place`), tried again while an
        analyzer is there and an input has none; the dict in hand while that
        changes nothing, for a reader compares it by identity."""
        inputs, held = self.meta_table.inputs, self._filled
        if held is None or (not all(i.id in held for i in listening.INPUTS)
                            and inputs.controls is not None and inputs.controls() is not None):
            got = {**inputs.fill(), **inputs.fill_named(self.tags)}
            if got != held:
                self._settle(got)
        moved = {k: now for k, p in self._places.items() if (now := p.now()) is not p}
        if moved:
            self._places = {**self._places, **moved}
            self._filled = {**(self._filled or {}), **{k: p.source for k, p in moved.items()}}
        return self._filled or {}

    def input_sources(self) -> dict[str, str]:
        """Input id → source on this deck: what a person pointed, over what
        each filled itself with at the last match. While the deck has found no
        analyzer, the first to come fills the audio inputs."""
        inputs, filled = self.meta_table.inputs, self._fill()
        held = self.__dict__.get("_sources_held")
        if held is None or held[0] is not filled or held[1] is not inputs.pointed:
            held = self.__dict__["_sources_held"] = (filled, inputs.pointed,
                                                     {**filled, **inputs.pointed})
        return held[2]

    def matches(self) -> tuple[listening.Match, ...]:
        """Each tag with the input it got and that input's source, whether or
        not a route holds its param (`listening.match`)."""
        if not self.tags:
            return ()
        sources = self.input_sources()
        held = self.__dict__.get("_matches")
        if held is None or held[0] is not self.tags or held[1] is not sources:
            got = listening.match(self.tags, sources)
            held = self.__dict__["_matches"] = (self.tags, sources, got, self._heard_rows(got))
        return held[2]

    def _heard_rows(self, matches: Iterable[listening.Match]) -> list[Binding]:
        """A performer row per match that has a source. A param still on the
        same source by the same op keeps its row, so a depth dragged under a
        playing lane keeps its follower."""
        held = self.__dict__.get("_matches")
        old = {b.target: b for b in held[3]} if held is not None else {}
        out = []
        for m in matches:
            t = m.tag
            if m.source is None:
                continue
            b = old.get(t.param)
            if b is None or (b.source, b.op) != (m.source, t.op):
                b = Binding(m.source, t.param, t.op, t.depth, motion=t.motion)
            else:
                if b.value != t.depth:
                    b.value = t.depth
                if b.motion != t.motion:
                    b.motion = t.motion
            out.append(b)
        return out

    def heard(self) -> list[Binding]:
        """The rows the listening tags run on this deck, in the tags' order:
        each match's, but on a param a route of the patch names, awake or
        asleep, whose tag waits. Never in `bindings`, so not in `mods`,
        `routes` or the file; `Router.performers` joins them."""
        if not self.matches():
            return []
        held = {b.target for b in self.bindings if b.op in MOD_OPS}
        return [b for b in self.__dict__["_matches"][3] if b.target not in held]

    def listener(self, pid: str) -> Binding | None:
        """The row `pid`'s listening tag runs now, or None (`heard`)."""
        return next((b for b in self.heard() if b.target == pid), None)

    # ---- the modifiers ----

    def modifier(self, mid: str) -> Modifier | None:
        return next((m for m in self.modifiers if m.id == mid), None)

    def modifiers_doc(self, reg: Registry | None = None) -> list[dict]:
        """The loadable patch's ``modifiers`` list: each modifier's entry, its
        params at their **bases** in `reg` (a performer riding one never
        reaches the file), else as the modifier holds them."""
        out = []
        for m in self.modifiers:
            bases = {}
            if reg is not None:
                for s in modifiers.PARAMS[m.kind]:
                    p = reg.get(modifiers.param_id(m.id, s.key))
                    if p is not None:
                        bases[s.key] = float(p.base)
            out.append(m.to_json(bases))
        return out

    def set_modifiers(self, doc, reg: Registry | None = None) -> list[str]:
        """Replace every modifier with `doc`'s (the loadable patch's list of
        entries, or Modifier objects), and — given `reg` — their params
        ``mod.<n>.<p>`` with them (`declare_modifiers`). An entry this
        build cannot read, or a second one with an id already taken, is
        dropped; returns a note for each."""
        notes: list[str] = []
        mods: dict[str, Modifier] = {}
        for d in doc or ():
            try:
                m = d if isinstance(d, Modifier) else Modifier.from_json(d)
            except (ValueError, TypeError) as e:
                notes.append(f"dropped a modifier: {e}")
                continue
            if m.id in mods:
                notes.append(f"dropped a second {m.id}")
                continue
            mods[m.id] = m
        self.modifiers = tuple(sorted(mods.values(), key=lambda m: m.n))
        self.modifiers_serial = self.modifiers_serial + 1
        if reg is not None:
            declare_modifiers(reg, self.modifiers)
        if self.on_modifiers is not None:
            self.on_modifiers()
        return notes

    def add_modifier(self, kind: str, inputs: Iterable[str] = (),
                     reg: Registry | None = None, **params: float) -> Modifier:
        """A new modifier of `kind` under the next free id (`next_id`)."""
        m = Modifier(modifiers.next_id(x.id for x in self.modifiers), kind, tuple(inputs),
                     dict(params))
        bases = self.modifiers_doc(reg)            # the others keep their bases
        self.set_modifiers([*bases, m], reg)
        return self.modifier(m.id)

    def set_modifier_input(self, mid: str, k: int, source: str | None,
                           reg: Registry | None = None) -> list[str]:
        """Input `k` of modifier `mid` reads `source` ("" / None: none):
        the modifier replaced whole (`set_modifiers`, every modifier's
        params at their bases in `reg`). The callers push the undo step
        (a modifier's input combo, a cable). Returns its notes."""
        docs = self.modifiers_doc(reg)
        for d in docs:
            if d["id"] == mid:
                ins = list(d["in"])
                ins[k] = source or None
                d["in"] = ins
        return self.set_modifiers(docs, reg)

    def remove_modifier(self, mid: str, reg: Registry | None = None) -> None:
        """Take a modifier out, its params with it, and close the chain
        over it, as deleting an effect does: what fed its
        first input now feeds whatever read its lane — a route through
        `move_route` (op, depth and depth subscribers kept), another
        modifier's input in place. With nothing in its first input, a
        route on its lane stays, dormant, until it is removed or the id
        comes back — as it does when the modifier changes the signal's
        kind (a threshold makes a trigger of a value: what read the
        trigger is not handed the value)."""
        m = self.modifier(mid)
        src = m.inputs[0] if m is not None and m.inputs else ""
        same = m is not None and modifiers.OUT.get(m.kind, modifiers.VALUE) == modifiers.VALUE
        lanes = {x.id: x.address for x in self.modifiers}
        docs = [d for d in self.modifiers_doc(reg) if d["id"] != mid]
        if src and same and src != m.address:
            for b in [b for b in self.bindings if b.source == m.address]:
                self.move_route(b, source=src)
            for d in docs:      # (never a modifier onto its own lane: a loop through it)
                own = lanes.get(d["id"])
                d["in"] = [src if a == m.address and src != own else
                           None if a == m.address else a for a in d["in"]]
        self.set_modifiers(docs, reg)


# ---------------------------------------------------------------- router

# every name of `META_TABLE_ATTRS` is a property of
# a deck's table onto its session — generated from the one list, which
# `Bindings._sess` also migrates on a hot reload
for _name in META_TABLE_ATTRS:
    setattr(Bindings, _name, _meta_table_attr(_name))
del _name


class Router:
    """One deck's evaluator over one table: the adapters' row lookup (keys,
    the pad's buttons) and the per-frame modulation pass.

    What the sources said this frame — the feeds, their labels, rests,
    gates, kinds and names, the device registry, the clock — is `sources`
    (routing_sources.Sources), shared: one `Sources` fed once
    a frame can feed two routers over two registries. A router made
    without one makes its own, so a bare router (the tests') reads and
    feeds as it always did. Every source-side name the router had —
    `feeds`, `labels`, `rests`, `gates`, `names`, `lane_kinds`, `devices`,
    `clock`, `use`, `follow_devices`, `schemes`, `address`, `feed` — reads
    and writes the sources, so every caller keeps working; but the lanes
    this deck makes itself (`DECK_SCHEMES`: its banks', its modifiers') are
    its own layer's (`lanes`), which `feeds`, `labels`, `rests`,
    `gates` and `lane_kinds` read over the sources' and write into, so the
    panel and the pass see this deck's and no other's. What depends on
    the table is the router's own: an address resolves against this
    table's primaries and is cached here (`lane`), a scheme's feel is this
    table's pad feel (`source_feel`, `felt`). `devices` (keyword) is handed
    to the sources' `use`."""

    def __init__(self, reg: Registry, table: Bindings, *, sources: Sources | None = None,
                 devices=None):
        self.reg = reg
        self.table = table
        self.sources = sources if sources is not None else Sources()
        if devices is not None:
            self.use(devices)
        register_desk(reg, table)
        # follow_macros: each macro's base as last acted on, and the table's
        # macros_serial as last seen — a start acts on nothing (the bases
        # the project landed stand) until a macro's base moves
        self._macro_bases: dict[str, float] = {}
        self._range_ends: dict[int, tuple[float, float, bool]] = {}
        self._range_key: tuple = ()
        self._macros_seen = table.macros_serial
        self._sync_ranges()
        self._note_macro_bases()

    # ---- the shared sources (routing_sources.py), read through ----

    @property
    def sources(self) -> Sources:
        """The shared half this router reads. A router re-classed by a
        hot reload has none: it gets its own, holding what that router had
        been fed, so the frame goes on over its own sources."""
        src = self.__dict__.get("_sources")
        if src is None:
            src = self.__dict__["_sources"] = _adopt_sources(self)
            src.follow(self.table)
        return src

    @sources.setter
    def sources(self, src: Sources) -> None:
        self.__dict__["_sources"] = src
        src.follow(self.table)

    @property
    def lanes(self) -> LaneLayer:
        """This deck's own lanes: its banks' and its
        modifiers' (`DECK_SCHEMES`), never in the shared sources. Made here
        too, for a router re-classed by a hot reload."""
        layer = self.__dict__.get("_lanes_own")
        if layer is None:
            layer = self.__dict__["_lanes_own"] = LaneLayer()
        return layer

    @property
    def feeds(self) -> Layered:
        """This deck's lanes over the sources', less those of a controller on
        another deck (`Sources.away_from`): what the pass, a gate, a
        modifier's input and the panel's readings all read, so a row on a player
        elsewhere is dormant by the road a source not live is, and drawn so."""
        src = self.sources
        return Layered(self.lanes.feeds, src.feeds, src.away_from(self))

    @property
    def labels(self) -> Layered:
        return Layered(self.lanes.labels, self.sources.labels)

    @property
    def gates(self) -> Layered:
        return Layered(self.lanes.gates, self.sources.gates)

    @property
    def rests(self) -> Layered:
        return Layered(self.lanes.rests, self.sources.rests)

    @property
    def names(self) -> dict[str, dict[str, int]]:
        return self.sources.names

    @property
    def lane_kinds(self) -> Layered:
        return Layered(self.lanes.lane_kinds, self.sources.lane_kinds)

    @property
    def devices(self):
        return self.sources.devices

    @property
    def clock(self):
        """The one clock every router's banks step on: the sources'.
        Set by the first `use_bank` / `use_sequencer` that hands
        one in when the sources have none; never replaced (`_clock_from`)."""
        return self.sources.clock

    def _clock_from(self, clock) -> None:
        """The sources' clock is the meta controller's one: taken from `clock` when the
        sources have none, and a different clock is refused — a router
        must not move the beat every other router's banks step on."""
        src = self.sources
        if clock is None:
            return
        if src.clock is None:
            src.clock = clock
        elif clock is not src.clock:
            raise ValueError("Router: the sources step every bank on one clock; "
                             "this router was handed another")

    def use(self, devices) -> None:
        """`Sources.use`: ask the device registry from now on."""
        self.sources.use(devices)

    def follow_devices(self) -> None:
        """`Sources.follow_devices`: the registry's meta controller facts, again."""
        self.sources.follow_devices()

    def schemes(self) -> tuple[str, ...]:
        """`Sources.schemes`, the continuous schemes in offer order, then any
        this deck's own layer offers (`mod`, once it has modifiers)."""
        out = self.sources.schemes()
        own = [s for s in self.lanes.labels if s not in out]
        return (*out, *own) if own else out

    def lane(self, source: str) -> tuple[str, int]:
        """(scheme, lane index) that a source address names under this
        table's primaries (`Sources.resolve`), with −1 for an address that
        names no lane — dormant. Cached per address here, against this
        table's primaries and the scheme's published map, so the
        per-frame pass parses nothing."""
        hit = self._lane_cache().get(source)
        if hit is None or self.sources.names.get(hit[0]) is not hit[1]:
            hit = self._resolve_lane(source)
        return hit[0], hit[2]

    def _lane_cache(self) -> dict:
        """The resolved addresses, dropped when this table's primaries are
        a new dict (the device registry republished them)."""
        d = self.__dict__
        prim = getattr(self.table, "primaries", None)
        if d.get("_lanes_prim", _NO_LANES) is not prim:
            d["_lanes_prim"], d["_lanes"] = prim, {}
        return d["_lanes"]

    def _resolve_lane(self, source: str) -> tuple[str, dict | None, int]:
        """`lane`'s cache miss: (scheme, the map it was resolved against, index)."""
        cache = self._lane_cache()
        if len(cache) > 4096:                            # addresses typed at the page, say
            cache = self.__dict__["_lanes"] = {}
        hit = cache[source] = self.sources.resolve(source, getattr(self.table, "primaries", None))
        return hit

    def address(self, scheme: str, i: int) -> str:
        """`Sources.address`: lane `i` of `scheme` as a row names it."""
        return self.sources.address(scheme, i)

    def on_reload(self) -> None:
        """After the reloader re-classes this router: the state the range
        params need, and the table's subscribers made by this module."""
        d = self.__dict__
        d.setdefault("_range_key", ())
        d.setdefault("_range_ends", {})
        self.table.macros = {mid: Macro.from_json(m.to_json())
                             for mid, m in self.table.macros.items()}

    def _note_macro_bases(self) -> None:
        for p in self.reg.group("macro"):
            self._macro_bases[p.id] = float(p.base)
        self._range_ends = {id(s): (*s.stored(), s.window)
                            for m in self.table.macros.values() for s in m.subs}

    def _sync_ranges(self) -> None:
        """The range params follow the table's subscribers, declared afresh
        when one comes, goes or changes the pair it is shown as."""
        reg = self.reg
        macros = self.table.macros
        for m in macros.values():
            if any(s.n is None for s in m.subs):
                m.number()
        subs = [(mid, m, s) for mid, m in sorted(macros.items()) for s in m.subs]
        key = tuple((mid, id(s), s.n, s.window, s.depth is None) for mid, _, s in subs)
        if key == self._range_key and all(
                range_id(mid, s.n, "lo") in reg for mid, _, s in subs if mid in reg):
            return
        self._range_key = key
        for p in reg.group(RANGE_GROUP):
            reg.remove(p.id)
        for mid, m, s in subs:
            s.params.clear()
            macro = reg.get(mid)
            if macro is None:
                continue
            what = s.depth[1] if s.depth is not None else s.base or ""
            target = reg.get(what)
            said = target.label if target is not None else what
            playable = s.depth is not None or target is None or (
                target.modulatable and target.kind not in (Kind.TRIGGER, Kind.TEXT))
            _declare_range(reg, mid, s, f"{m.label or macro.label} → {said}", playable)

    def sync_macros(self) -> None:
        """Mark the macros as they stand — every macro's base and the
        table's `macros_serial` — as acted on, so the next `follow_macros`
        lands nothing. An undo's restore calls it (undo.py): it
        has just put the macros' bases and their subscribers' bases back
        itself, and a re-landing would write the subscribers over the
        values restored."""
        self._macros_seen = self.table.macros_serial
        self._sync_ranges()
        self._note_macro_bases()

    def follow_macros(self, force: bool = False) -> list[str]:
        """The macros' base subscribers, a scene-setter step: once a frame, before the hands and the
        modulation pass, every subscriber whose macro's **base** or whose own
        stored range moved since the last
        call — a knob, the panel, a restore; never a performer's offset —
        sets its param's base to `from + m · (to − from)`
        along that param's fader, without snapping to a detent. Through the
        ordinary base setter, so a performer on the target keeps its offset
        on top. Two macros on one param: the later in id order wins. A
        `set_macros` (or `force`) re-lands every macro. Returns the ids
        written."""
        self._sync_ranges()
        if self.table.macros_serial != self._macros_seen:
            self._macros_seen, force = self.table.macros_serial, True
        written: list[str] = []
        moved_range = False
        for mid in sorted(self.table.macros, key=_macro_n):
            p = self.reg.get(mid)
            if p is None:
                continue
            m = float(p.base)
            turned = force or self._macro_bases.get(mid) != m
            self._macro_bases[mid] = m
            for s in self.table.macros[mid].subs:
                ends = (*s.stored(), s.window)
                was = self._range_ends.get(id(s))
                self._range_ends[id(s)] = ends
                if was is not None and was != ends:
                    moved_range = True
                elif not turned:
                    continue
                if s.base is None:
                    continue
                q = self.reg.get(s.base)
                if q is None:
                    continue
                q = self.reg.real(q)
                if q.kind in (Kind.TRIGGER, Kind.TEXT):
                    continue
                if not self.reg.lands(q):
                    continue                  # (a shared meta param is the lead's)
                q.set(q._value_of_norm(min(1.0, max(0.0, s.rest_at(m)))))
                written.append(q.id)
        if moved_range:
            # what reads the table's ranges by its serial reads them again
            self.table.macros_serial += 1
            self._macros_seen = self.table.macros_serial
        return written

    def _range_push(self, pid: str, ranged: list) -> tuple[Param, float] | None:
        """(param, offset) for a lane on a base subscriber's range: what the
        range now says less what it is set to say, so the base stays the
        knobs'. None when nothing rides it or no lane may drive the param."""
        p = self.reg.get(pid)
        if p is None or not p.modulatable or p.kind in (Kind.TRIGGER, Kind.TEXT):
            return None
        mid, s = ranged[-1]             # two macros on one param: the later wins
        mp = self.reg.get(mid)
        if mp is None or not s.ridden:
            return None
        m = float(cast("float", mp.base))
        clamp = lambda u: min(1.0, max(0.0, u))
        return p, clamp(s.at(m)) - clamp(s.rest_at(m))

    def describe(self, b: Binding) -> str:
        """`Binding.describe` with the adapter's names in place of the
        addresses — "R height positions while R ind", "LFO 1 pushes +0.5 ×
        macro.1" — from `labels` / `gates` where a scheme has published
        them — a named address (``hand:right.roll``) through `lane`;
        otherwise the row's own "hand right.y positions while
        hand:right.pinch.index"."""
        scheme, i = self.lane(b.source)
        names = self.labels.get(scheme) or []
        name = names[i] if 0 <= i < len(names) else None
        gate = None
        if b.when is not None:
            scheme, k = self.lane(b.when)
            gate = next((lb for j, lb in self.gates.get(scheme) or [] if j == k), None)
        return b.describe(name, gate)

    # ---- discrete adapters ----

    def keys(self, keys, beside: Iterable[tuple[str, frozenset[str]]] = (), *, hand: Any) -> None:
        """One frame of keyboard rows, by `hand` (`surface.controller.On`, this deck); `keys` is anything with
        pressed(glfw_key) — an edge, asked once per key — and shift() /
        super() / control() for the modifier state (app.Keys; a keys
        object without one of them reads as "not held").

        Rows on one key are settled together, and a press fires only its
        own chord (`chord_rows` holds that rule): ``key:B`` taps and
        ``key:SHIFT+B`` triggers, neither hearing the other's press;
        ``key:SUPER+Z`` undoes and ``key:SHIFT+SUPER+Z`` redoes, and ⌘⇧Z
        fires the second alone.

        `beside`: another table's key rows on the same keys, as (key name,
        modifiers) — the panel's own (`ui_nav.keys`) — whose modifiers take
        part in the chord rule here as they would in one table.
        """
        others: dict[str, set[str]] = {}
        for name, mods in beside:
            others.setdefault(name, set()).update(mods)
        by_code: dict[int, list[Binding]] = {}
        for b in self.table.of("key"):
            code = self._code(b)
            if code is not None:
                by_code.setdefault(code, []).append(b)
        held: frozenset[str] | None = None
        for code, rows in by_code.items():
            if not keys.pressed(code):
                continue
            if held is None:
                held = frozenset(m for m in MODIFIERS
                                 if getattr(keys, m.lower(), bool)())
            for b in chord_rows(rows, held, others.get(rows[0].key_name.upper(), ())):
                p = self.reg.get(b.target) if b.enabled else None
                if p is not None:
                    hand.move(p, b.op, b.value)

    def pad(self, pad, now: float | None = None, *, buttons: bool = True,
            role: str = "", skip=frozenset(), quiet=frozenset(), hand: Any) -> None:
        """One frame of the gamepad (`pad` a gamepad.Pad): its axes fed as
        the `axis` lanes (None while no pad is on, so their routes let go),
        then its pad / hat rows — unless `buttons` is False (the frame's
        press completed a learn), by `hand` (`surface.controller.On`, this
        deck). A press acts as a note-on does
        (`move`); a `momentary` row lets its toggle go on the release; a
        `hold` row fires once its button has been down HOLD_S (`now`, a
        monotonic clock; a shorter press does nothing). On a toggle the
        hold turns it on, and once it is on a press turns it off at once. The axes' names,
        labels and rests are the pad's to publish (`pad.publish`: gamepad.publish), not this table's.

        `role` is the pad's qualifier: "" for the primary pad
        — the unqualified rows and the `axis` lanes, as ever — or a second
        pad's role, whose lanes are ``axis@<role>`` and whose rows are
        those qualified with it (``pad@p2:S``); each pad hears only its own.

        `skip`: the rows' sources, unqualified (``pad:S``, ``hat:S``),
        that do not fire this frame — the buttons the totem holds while it
        reads this pad (totem.SKIP). A skipped
        `hold` row forgets a press it was timing, so a press that began
        before the skip does not fire when the skip ends mid-press. A
        `momentary` row's press is let go by a skip of its own button, by
        its row going, or by the pad going away (`pad_lost`), whose release
        would never come.

        A pad model with a layout of its own (`layout_of`: a Joy-Con's, a
        DualSense's hold-to-record, the Edge's hold-to-save) hears those rows in place of the table's on the
        same controls.

        `quiet`: the `axis` lanes that read NaN this frame, so their routes
        let go (a Joy-Con's stick while the totem is off: it orbits then)."""
        self.__dict__.setdefault("_pad_hands", {})[role] = hand       # (what lets go when it leaves)
        axis = qualified("axis", role)
        publish = getattr(pad, "publish", None)
        if publish is not None:
            src = self.sources                   # the axes are a source: the shared half's
            publish(src, axis) if role else publish(src)
        if not pad.on:
            self.pad_lost(role)
            return
        lanes = pad.lanes()
        if quiet:
            lanes = [math.nan if i in quiet else v for i, v in enumerate(lanes)]
        self.sources.feed(axis, lanes)
        # the buttons as gates: a route's `when` may name one (``pad:RP``)
        held = qualified("pad", role)
        held_lanes = getattr(pad, "held_lanes", None)       # (a shim pad may have none)
        if held in self.sources.names and held_lanes is not None:
            self.sources.feed(held, held_lanes())
        # each published pair's lane (nothing published, nothing fed)
        pairs = qualified(PAIR_SCHEME, role)
        pair_names = self.sources.names.get(pairs)
        if pair_names:
            self.sources.feed(pairs, pair_lanes(pad, pair_names, skip))
        holds = self._pad_timing(role)
        down_now = self._pad_pressed(role)
        now = time.monotonic() if now is None else now
        # each pad hears its own rows (`Bindings.pad_serves`)
        if buttons:
            for b in self.table.of(PAIR_SCHEME):
                if b.op == "step" and b.enabled and self.table.pad_serves(role, b):
                    self._pair_step(pad, b, skip, hand)
        layout = layout_of(getattr(pad, "model", None), role)
        # node mode's buttons, each cycling a dropdown, beside the table's
        node = getattr(self.table, "node_buttons", None)    # (a `Router` may be handed a shim)
        table_rows = (*self.table.of("pad", "hat"), *(node() if node is not None else ()))
        n_table = len(table_rows)
        rows = (*table_rows, *layout.rows)
        if down_now:                         # a row gone or off under a held button
            for key in down_now - {(b.source, b.target) for b in rows if b.enabled}:
                self._let_go_pad(down_now, key, hand)
        for i, b in enumerate(rows):
            code = self._code(b)
            if code is None or not b.enabled or not self.table.pad_serves(role, b):
                continue
            if i < n_table and layout.hides(b):
                continue                         # not this pad's: nor are its timer or press
            if skip and b.bare in skip:
                if b.op == "hold":
                    holds.pop((b.source, b.target), None)
                elif (b.source, b.target) in down_now:
                    self._let_go_pad(down_now, (b.source, b.target), hand)
                continue
            hat = b.scheme == "hat"
            down = bool(pad.hat & code) if hat else pad.down(code)
            pressed = pad.hat_pressed(code) if hat else pad.pressed(code)
            released = pad.hat_released(code) if hat else pad.released(code)
            if b.op == "hold":
                key = (b.source, b.target)
                if pressed and buttons:
                    p = self.reg.get(b.target)
                    if p is not None and p.kind is Kind.TOGGLE and p.base:
                        hand.do("set", p.id, on=False)       # on: the press itself turns it off
                        holds.pop(key, None)
                    else:
                        holds[key] = now
                elif not down:
                    holds.pop(key, None)
                elif holds.get(key) is not None and now - holds[key] >= HOLD_S:
                    holds[key] = None            # once per press
                    p = self.reg.get(b.target)
                    if p is not None:
                        hand.move(p, "toggle" if p.kind is Kind.TOGGLE else "fire")
                continue
            if b.op == "momentary":
                p = self.reg.get(b.target)
                if p is None:
                    continue
                if p.kind is not Kind.TOGGLE:
                    if pressed and buttons and p.kind is Kind.TRIGGER:
                        hand.move(p, "fire")
                elif pressed and buttons:
                    hand.press(p, b.source, True)
                    down_now.add((b.source, b.target))
                elif released and (b.source, b.target) in down_now:
                    self._let_go_pad(down_now, (b.source, b.target), hand)
                continue
            if pressed and buttons:
                p = self.reg.get(b.target)
                if p is not None:
                    hand.move(p, b.op, b.value)
        if buttons:
            self._heard_pad(pad, role, skip)

    def _heard_pad(self, pad, role: str, skip) -> None:
        """Each button and D-pad direction of the pad pressed this frame, but
        the skipped, said to the meta table (`MetaTable.heard`): what a
        client's own rows hear, whatever rows here took the press."""
        heard = getattr(getattr(self.table, "meta_table", None), "heard", None)
        if heard is None:
            return
        buttons, hats = pad_controls()
        for scheme, names in (("pad", buttons), ("hat", hats)):
            for name, code in names.items():
                if skip and f"{scheme}:{name}" in skip:
                    continue
                if pad.hat_pressed(code) if scheme == "hat" else pad.pressed(code):
                    heard(f"{qualified(scheme, role)}:{name}", None)

    def _pair_step(self, pad, b: Binding, skip, hand: Any) -> None:
        """A `step` row on a pair: each pole's press moves its way,
        as a row on that pole alone would (`move`), + pole first."""
        poles = pair_poles(":".join(b.parts))
        p = self.reg.get(b.target)
        if poles is None or p is None:
            return
        for pole, sign in zip(poles, (1, -1), strict=True):
            if pole_free(pad, pole, skip) and (
                    pad.hat_pressed(pole.code) if pole.hat else pad.pressed(pole.code)):
                hand.move(p, "step", sign * int(b.value))

    def _pad_timing(self, role: str) -> dict:
        """(source, target) → press time (None once fired), one dict per pad."""
        return (self.__dict__.setdefault("_pad_holds", {}) if not role else
                self.__dict__.setdefault("_pad_holds_of", {}).setdefault(role, {}))

    def _pad_pressed(self, role: str) -> set:
        """The (source, target) of each momentary row this pad's button holds."""
        return self.__dict__.setdefault("_pad_rows_down", {}).setdefault(role, set())

    def pad_lost(self, role: str = "") -> None:
        """The pad is gone, asleep, unplugged or its device closed: no release
        is coming. Its lanes off, and all `pad_left` does."""
        self.sources.feed(qualified("axis", role), None)
        held = qualified("pad", role)            # a row gated on a button shuts
        if held in self.sources.names:
            self.sources.feed(held, None)
        pairs = qualified(PAIR_SCHEME, role)     # a pair's route lets go too
        if pairs in self.sources.names:
            self.sources.feed(pairs, None)
        self.pad_left(role)

    def pad_left(self, role: str = "") -> None:
        """The pad has gone, or moved to another deck: no press of
        it stays on this one. Its timers forgotten, what it held let go, the
        steering job's followers start afresh. Its lanes stay: they are the
        shared half's, and the deck it moved to reads them."""
        self._pad_timing(role).clear()
        down = self._pad_pressed(role)
        if down:
            gone = {source for source, _target in down}
            down.clear()
            self.__dict__["_pad_hands"][role].let_go(self.reg, gone.__contains__)
        self.felt(qualified("axis", role), None, 0.0)

    def _let_go_pad(self, down: set, key: tuple[str, str], hand: Any) -> None:
        """One momentary row's button up, or its release lost."""
        down.discard(key)
        p = self.reg.get(key[1])
        if p is not None:
            hand.press(p, key[0], False)

    def claimed(self, scheme: str) -> set[int]:
        """The lanes of `scheme` an enabled route reads — a pad axis with
        one is off its default steering job (gamepad.steer), and so is one node
        mode fills. A named address resolves through what the scheme's
        device has published."""
        return {i for b in self.performers() for s, i in [self.lane(b.source)]
                if s == scheme and i >= 0}

    def performers(self, *, switched_off: bool = False) -> list[Binding]:
        """The rows the pass runs, in order: the table's performer rows (`switched_off`: those
        that are off too, as a graph draws them), then those its listening tags match
        (`Bindings.heard`) and those node mode derives on this deck (`Bindings.node_routes`),
        both in no file. Everything here that asks what runs, asks this."""
        t = self.table
        rows = t.routes() if switched_off else t.mods()
        for name in ("heard", "node_routes"):       # (a `Router` may be handed a shim)
            derived = getattr(t, name, None)
            if derived is not None:
                rows = [*rows, *derived()]
        return rows

    def performer_of(self, pid: str) -> Binding | None:
        """The row performing `pid` now, for the panel's words: a filled stick's, ahead of any
        modulator's riding with it, else the table's owner, else what its tag listens to."""
        node = getattr(self.table, "node_routes", None)
        for b in node() if node is not None else ():
            if b.target == pid:
                return b
        return self.table.owner(pid) or self.table.listener(pid)

    def _code(self, b: Binding) -> int | None:
        """The key / button / hat constant a source names; None if there is none."""
        return self.sources.code(b)

    # ---- continuous sources ----

    def feed(self, scheme: str, values) -> None:
        """This frame's vector for `scheme` (None: not live): into the
        deck's own layer for a deck's scheme, else `Sources.feed`."""
        if scheme in DECK_SCHEMES:
            self.lanes.feeds[scheme] = None if values is None else np.asarray(values, dtype=float)
            return
        self.sources.feed(scheme, values)

    def gated(self, b: Binding, feeds: dict | None = None) -> bool:
        """Is this row allowed to act this frame? (`feeds`: the sources'
        feeds, handed in by the pass so its per-row reads take no hop.)

        A row with no `when` always is. One with `when` waits on that
        source address reading on (≥ 0.5) — a pinch switch, say, so the
        same hand movement can mean two different things. A gate whose
        source is not live holds the row shut rather than open: nothing
        should start moving because a camera was unplugged. Only fed
        sources gate — the analyzer's lanes are not switches and are not
        in `feeds`, so a row gated on one stays shut in both passes
        rather than working in one and not the other. A named gate
        (``hand:right.pinch.index``) is found through `lane`; one the
        adapter's map lacks holds the row shut.
        """
        if b.when is None:
            return True
        scheme, i = self.lane(b.when)
        vec = (self.feeds if feeds is None else feeds).get(scheme)
        if vec is None or not 0 <= i < len(vec):
            return False
        u = float(vec[i])
        return not math.isnan(u) and u >= 0.5

    def rest_of(self, source: str, rests: dict | None = None) -> float:
        """Where `source` rests right now, from its adapter's `rests` — 0
        when the adapter published none (the analyzer's lanes, an unknown
        address). What a push row without a rest of its own is centred on.
        (`rests`: the sources' rests, handed in by the pass.)"""
        scheme, i = self.lane(source)
        rests = (self.rests if rests is None else rests).get(scheme) or []
        return float(rests[i]) if 0 <= i < len(rests) else 0.0

    # ---- motion (motion.py): the feel a reading travels with ----

    def source_feel(self, scheme: str) -> Motion:
        """A scheme's own feel (`Sources.source_feel`'s rule) under this
        table's pad feel (`table.pad_feel`)."""
        return self.sources.source_feel(scheme, getattr(self.table, "pad_feel", OFF))

    def feel_of(self, b: Binding) -> Motion:
        """The motion row `b` runs on its reading: its own, or its source's."""
        return b.motion if b.motion is not None else self.source_feel(b.scheme)

    def felt(self, scheme: str, values, dt: float) -> list[float] | None:
        """`values` — an adapter's lanes for `scheme` — through the scheme's
        own feel (`source_feel`: this table's pad feel for `axis`), one
        follower per lane: what the pad's default steering job reads
        (gamepad.steer). None while that feel is off or `values` is None,
        and the followers are dropped, so the next one starts where the
        source is. The followers are this router's, like its
        rows' movers: another router over the same sources never steps or
        drops them."""
        m = self.source_feel(scheme)
        felt = self.__dict__.setdefault("_felt", {})
        if values is None or not m.on:
            felt.pop(scheme, None)
            return None
        rests = self.rests.get(scheme) or []
        fs = felt.get(scheme)
        if fs is None or len(fs) != len(values):
            fs = felt[scheme] = [Follower(v) for v in values]
        return [f.step(v, dt, m, rests[i] if i < len(rests) else 0.0)
                for i, (f, v) in enumerate(zip(fs, values))]

    def felt_now(self, b: Binding) -> float | None:
        """Row `b`'s reading after its feel, as the last `modulate` left
        it — what the panel's live plot draws (ui_feel); None while the row
        has no follower (no feel, or it did not act)."""
        f = self.__dict__.get("_movers", {}).get((b.source, b.target))
        return None if f is None else f.x

    def felt_lanes(self, scheme: str) -> list[float] | None:
        """`scheme`'s lanes after its own feel, as this router's last `felt`
        left them (the pad's steering job; the SYSTEM page's plot); None while
        that feel is off or nothing has run it."""
        fs = self.__dict__.get("_felt", {}).get(scheme)
        return None if fs is None else [f.x for f in fs]

    def take_running(self, src: Router) -> None:
        """What `src`'s rows and modifiers remember, as this router's, for "copy
        on air to off air" over tables that now hold the same rows: every row's
        follower, the feel's followers, a modifier's memory and its lane, a `turn`
        row's last reading. So neither deck starts its motion afresh from a copy."""
        have, d = src.__dict__, self.__dict__
        for name in ("_movers", "_felt", "_mod_states", "_turns"):
            d[name] = copy.deepcopy(have.get(name, {}))
        for scheme, vec in src.lanes.feeds.items():
            if vec is not None and scheme in self.lanes.feeds:
                self.lanes.feeds[scheme] = copy.copy(vec)

    def _move(self, b: Binding, m: Motion, u: float, p: Param, depth: float,
              dt: float, movers: dict, rests: dict | None = None) -> float:
        """Row `b`'s reading `u` after its motion. A row's follower starts
        where it moves nothing — a push row at its rest, a position row at
        the base — so a source going live glides in from the base."""
        rest = b.rest if b.rest is not None else self.rest_of(b.source, rests)
        key = (b.source, b.target)
        f = movers.get(key)
        if f is None:
            if b.op == "push":
                seed = rest
            else:
                seed = min(1.0, max(0.0, p.norm / depth)) if depth > 0 else u
            f = movers[key] = Follower(seed)
        return f.step(u, dt, m, rest)

    # ---- the modulation patch: the table as a graph, in order ----

    def use_bank(self, bank, clock) -> None:
        """A modulator bank (modbank.Bank: the LFOs) and the
        clock it steps on: from now on its voices step inside `modulate`,
        each at its node of the patch, after the knob params it reads have
        landed, and it feeds its scheme. Its scheme must be in
        `BANKS`. A bare router (the tests') steps no bank, and whatever
        feeds the scheme feeds it. The clock is the sources' one
        (one beat for every deck): `clock` becomes it when the sources
        have none, and a different clock is a ValueError (`_clock_from`)."""
        self._clock_from(clock)
        banks = self.__dict__.setdefault("banks", {})
        banks[bank.SCHEME] = bank

    def use_lfos(self, lfos, clock) -> None:
        """The LFO bank (lfo.LFOs) and its clock: `use_bank`, and `lfos`
        named for the callers that read the bank off the router."""
        self.lfos = lfos
        self.use_bank(lfos, clock)

    def use_sequencer(self, seq, envs, clock=None) -> None:
        """The step sequencer (sequencer.Sequencer) and the
        envelope bank its lanes fire (envelope.Envelopes): from now on it
        steps inside `modulate`, after every bank's `begin` — so a global
        ``lfo.trigger`` held for this frame has moved the clock's epoch and
        the grid re-aligns on the same frame — and before the plan, so the
        envelope nodes later in it see this frame's fires, stamped at each
        step's exact time. It feeds ``seq:<i>``, trigger lanes resting at 0
        (decision 10), which a route can take to any trigger param. `clock`
        None: the sources' one; given, it must be that one (`_clock_from`)."""
        self._clock_from(clock)
        self.sequencer, self.seq_envs = seq, envs

    def _step_sequencer(self, t: float, clock) -> None:
        """The sequencer's frame (`use_sequencer`): its fires and stop
        releases go to the envelope bank by id — one the bank lacks (a lane
        pointed at a removed extra) is a no-op — and its pulses are fed."""
        seq = self.__dict__.get("sequencer")
        if seq is None or clock is None:
            return
        envs = self.__dict__.get("seq_envs")

        # each note holds a gate-mode envelope for `seq.gate` of a step at
        # this frame's bpm and span (a one-shot ignores it), so a pattern
        # of gate envelopes plays notes rather than one held sustain
        gate = seq.gate_seconds(clock) if hasattr(seq, "gate_seconds") else None

        def fire(lane, env, at, velocity):
            if envs is not None:
                envs.fire(env, at=at, velocity=velocity, gate=gate, owner="seq")

        def release(lane, env, at):
            # only a note the pattern opened: a held pad's, a hand's or a
            # fire's note on the same envelope sounds on, its gate still live
            if envs is not None:
                envs.release(env, at=at, owner="seq")

        seq.step(t, clock, fire, release)
        seq.publish(self)                        # its lanes as trigger kinds too

    def bank(self, scheme: str):
        """The bank handed in for `scheme`, or None."""
        return self._banks().get(scheme)

    def _banks(self) -> dict:
        """The banks handed in, by scheme, in the order they came."""
        return self.__dict__.get("banks") or {}

    def _modgraph_key(self) -> tuple:
        """What the patch is made of — the performer rows (each by identity
        and the fields that make edges), the macros' subscribers, the
        modifiers (when the table has them), each bank's ids and the
        registry's add / remove serial — compared each frame, so the patch
        is rebuilt only when one of them changes, never per frame."""
        t = self.table
        rows = tuple((id(b), b.source, b.target, b.op, b.enabled, b.scale, b.when)
                     for b in self.performers(switched_off=True))
        subs = tuple((mid, id(s), s.depth, s.base) for mid, m in t.macros.items() for s in m.subs)
        mods = (getattr(t, "modifiers_serial", 0),
                *((getattr(m, "id", ""), getattr(m, "kind", ""),
                   tuple(getattr(m, "inputs", ()))) for m in _modifiers_of(t)))
        banks = tuple((scheme, tuple(b.ids())) for scheme, b in self._banks().items())
        return (id(t), rows, t.macros_serial, subs, mods, banks,
                getattr(self.reg, "serial", 0))

    def build_modgraph(self) -> modgraph.ModGraph:
        """The modulation graph of this table (modgraph.py's nodes and edges):
        every bank voice (when the router steps the bank: each LFO, by id)
        and modifier first, in their
        order; then per route, in table order, its source, its gate, its
        `scale`, its macros' depth subscribers and its target, with a `mod`
        edge for the row — one cable per route, ``(source, target)`` — and
        a `when` / `depth` edge for each of the rest; the macros' base
        subscribers as `base` edges; each voice's knob params (and the
        bank-wide ones, ``lfo.trigger``) and each modifier's own params, where the patch
        holds them, into their node. A switched-off row's edges are drawn
        disabled. No loop is cut here (`modgraph` does that)."""
        g = modgraph.ModGraph()
        t = self.table
        for scheme, bank in self._banks().items():
            for n in bank.ids():
                g.add(f"{scheme}:{n - 1}", scheme)
        mods = _modifiers_of(t)
        for m in mods:
            g.add(_modifier_node(m), "modifier", delay=getattr(m, "kind", "") == "delay")

        def source(addr: str) -> str:
            scheme, i = self.lane(addr)
            if scheme in BANKS and i >= 0:
                return g.add(f"{scheme}:{i}", scheme).id
            return g.add(addr, "source").id

        def param(pid: str) -> str:
            return g.add(pid, "macro" if is_macro(pid) else "param").id

        for m in mods:
            for inp in getattr(m, "inputs", ()):
                if inp:                                  # "" is an input not chosen yet
                    g.link(source(inp), _modifier_node(m), "in")
        for b in self.performers(switched_off=True):
            cable, on = (b.source, b.target), b.enabled
            src = source(b.source)
            gate = source(b.when) if b.when is not None else None
            scale = param(b.scale) if b.scale is not None else None
            subs = [param(mid) for mid, _ in t.depth_subs(b)]
            dst = param(b.target)
            g.link(src, dst, "mod", cable, on)
            if gate is not None:
                g.link(gate, dst, "when", cable, on)
            if scale is not None:
                g.link(scale, dst, "depth", cable, on)
            for mid in subs:
                g.link(mid, dst, "depth", cable, on)
        for mid in sorted(t.macros, key=_macro_n):
            for s in t.macros[mid].subs:
                if s.base is not None:
                    g.link(param(mid), param(s.base), "base")
                onto = s.depth[1] if s.depth is not None else s.base or ""
                for key in RANGE_KEYS:
                    rid = range_id(mid, s.n, key) if s.n is not None else None
                    if rid in g.nodes:
                        g.link(rid, param(onto), "range")
        voices = [(n.id, n.kind) for n in g.nodes.values() if n.kind in BANKS]
        for nid, scheme in voices:
            cls = BANKS[scheme]
            n = int(nid.split(":")[1]) + 1
            for k in cls.KNOBS:
                if f"{scheme}.{n}.{k}" in g.nodes:
                    g.link(f"{scheme}.{n}.{k}", nid, k)
            for pid, port in cls.SHARED.items():
                if pid in g.nodes:
                    g.link(pid, nid, port)
        for m in mods:
            prefix = f"{getattr(m, 'id', '')}."
            for nid, node in list(g.nodes.items()):
                if node.kind == "param" and nid.startswith(prefix):
                    g.link(nid, _modifier_node(m), nid[len(prefix):])
        return g

    @property
    def modgraph(self) -> modgraph.ModGraph:
        """The table's modulation patch as `modulate` runs it: `build_modgraph`,
        with every loop that passes through no delay modifier broken at its
        last cable in table order — that cable's edges disabled and a note
        in `modgraph_notes` (the status line shows it), the row itself left in
        the table and the file as it is. Cached: rebuilt when `_modgraph_key`
        moves (the table, the banks' ids, the registry's params), with the
        evaluation plan `modulate` walks."""
        d = self.__dict__
        key = self._modgraph_key()
        if d.get("_modgraph_seen") != key:
            self._rebuild_modgraph(key)
        return d["_modgraph"]

    @property
    def modgraph_notes(self) -> list[str]:
        """One note per cable the patch keeps off to break a loop."""
        self.modgraph                                # noqa: B018 — current
        return self.__dict__["_modgraph_notes"]

    @property
    def modgraph_cut(self) -> set[tuple[str, str]]:
        """The cables, ``(source, target)``, kept off to break a loop."""
        self.modgraph                                # noqa: B018 — current
        return self.__dict__["_modgraph_cut"]

    def _forget_lost_rows(self, by_target: dict[str, list]) -> None:
        """A param none of whose rows is left has lost the source its base
        chase ledger was about: a row made later rides in full."""
        had = self.__dict__.get("_row_sources", {})
        now = {t: {b.source for b, _ in rows} for t, rows in by_target.items()}
        self.reg.forget_commits(t for t, was in had.items() if not was & now.get(t, set()))
        self._row_sources = now

    def _break_loops(self, g: modgraph.ModGraph, mod_ids: dict[str, str]
                     ) -> tuple[set[tuple[str, str]], set[tuple[str, str]], list[str]]:
        """Every loop of `g` that passes through no delay, broken in place: the cables kept
        off, the modifier inputs kept off, and a note for each."""
        rank: dict[tuple[str, str], int] = {}
        for k, b in enumerate(self.table.bindings):
            if b.op in MOD_OPS:
                rank[(b.source, b.target)] = k
        mod_rank = {node: modifiers.number(mid) or 0 for node, mid in mod_ids.items()}
        cut: set[tuple[str, str]] = set()
        cut_in: set[tuple[str, str]] = set()     # (input address, modifier node) kept off
        notes: list[str] = []
        while True:
            loops = modgraph.cycles(g)
            if not loops:
                break
            loop = loops[0]
            said = " → ".join([*loop, loop[0]])
            hops = set(zip(loop, [*loop[1:], loop[0]], strict=True))
            on_loop = [e for e in modgraph.ordering(g) if (e.src, e.dst) in hops]
            cables = {e.cable for e in on_loop if e.cable is not None}
            if cables:
                # the loop's last cable in table order
                off = max(cables, key=lambda c: rank.get(c, -1))
                g.edges = [replace(e, enabled=False) if e.cable == off else e for e in g.edges]
                cut.add(off)
                notes.append(f"loop: {said} needs a delay — "
                             f"{off[0]} → {off[1]} is off until it has one")
                continue
            # a loop of modifiers alone (`in` edges carry no cable): the last
            # modifier's input on it, in modifier id order, is kept off — that
            # modifier is dormant until the loop has a delay
            ins = [e for e in on_loop if e.port == "in" and e.dst in mod_rank]
            last = max(ins, key=lambda e: mod_rank[e.dst]) if ins else on_loop[-1]
            g.edges = [replace(e, enabled=False) if e is last else e for e in g.edges]
            cut_in.add((last.src, last.dst))
            who = mod_ids.get(last.dst, last.dst)
            notes.append(f"loop: {said} needs a delay — {who}'s input {last.src} "
                         f"is off until it has one")
        return cut, cut_in, notes

    def _rebuild_modgraph(self, key: tuple) -> None:
        t = self.table
        g = self.build_modgraph()
        mods = _modifiers_of(t)
        mod_ids = {_modifier_node(m): getattr(m, "id", "") for m in mods}
        cut, cut_in, notes = self._break_loops(g, mod_ids)
        # the evaluation plan: per node in order, what `modulate` does there
        banks = self._banks()
        reads = {e.src for e in modgraph.ordering(g)}
        by_target: dict[str, list] = {}
        for b in self.performers():
            if (b.source, b.target) in cut:
                continue
            by_target.setdefault(b.target, []).append((b, tuple(t.depth_subs(b))))
        # a delay closing a loop runs before its input (`modgraph.ordering`):
        # it emits that input's lane as it stands — last frame's value
        live = [e for e in g.edges if e.enabled and e.port == "in"]
        ordered = {id(e) for e in modgraph.ordering(g)}
        early = {e.dst for e in live if id(e) not in ordered}
        dormant = {node for _, node in cut_in}
        plan: list[tuple] = []
        ranged: dict[str, list] = {}
        for mid in sorted(t.macros, key=_macro_n):
            for s in t.macros[mid].subs:
                if s.base is not None:
                    ranged.setdefault(s.base, []).append((mid, s))
        self._forget_lost_rows(by_target)
        for node in modgraph.order(g):
            if node.kind in banks:
                i = int(node.id.split(":")[1])
                if i + 1 in banks[node.kind]:          # a gap, or past the last: no voice
                    plan.append(("bank", node.kind, i))
            elif node.kind == "modifier" and node.id in mod_ids:
                plan.append(("modifier", mod_ids[node.id], node.id in early,
                             node.id in dormant))
            elif node.kind in ("param", "macro"):
                rows = by_target.get(node.id, [])
                land = node.id in reads
                on = ranged.get(node.id, [])
                if rows or land or on:
                    plan.append(("param", node.id, rows, land, on))
        d = self.__dict__
        d["_modgraph"], d["_plan"], d["_modgraph_seen"] = g, plan, key
        d["_modgraph_notes"], d["_modgraph_cut"] = notes, cut | cut_in

    # ---- the modifiers: their output lanes, ``mod:<n>`` ----

    def _reading(self, address: str, feeds: dict | None = None) -> float | None:
        """A source address's reading this frame, as a modifier reads its
        input: the scheme's fed vector; None while it is not live — not
        fed, no such lane, a name the map lacks, NaN."""
        if not address:
            return None
        scheme, i = self.lane(address)
        vec = (self.feeds if feeds is None else feeds).get(scheme)
        if vec is None or not 0 <= i < len(vec):
            return None
        u = float(vec[i])
        return None if math.isnan(u) else u

    def _step_modifier(self, mid: str, dt: float, *, early: bool = False,
                       cut: bool = False) -> float | None:
        """Step one modifier (`modifiers.step`) on its inputs' readings and
        write its output into its ``mod`` lane — the vector
        `_publish_modifiers` publishes. One call per node: the patch
        evaluation calls it in dependency order. An input that is not live
        leaves the node dormant — its lane NaN, so a route on it lets go
        like a route on that source would — and its memory starts afresh
        when the input comes back. Returns the output (None: dormant).

        `early`: a delay that closes a loop, run before its
        input — it emits that input's lane as it stands, last frame's
        value, so the loop is exactly one frame late. `cut`: a modifier
        whose input `modgraph` keeps off to break a loop with no delay: dormant."""
        m = self.table.modifier(mid)
        feeds = self.feeds
        vec = self.lanes.feeds.get(modifiers.SCHEME)
        if m is None or vec is None or not 0 <= m.n < len(vec):
            return None
        states = self.__dict__.setdefault("_mod_states", {})
        reads = [self._reading(a, feeds) for a in m.inputs]
        loud = modifiers.loudness(m)
        if loud is not None:
            reads.append(self._reading(loud))
        if early and m.kind == "delay" and not cut:
            # a delay closing a loop runs before its input: its
            # input's lane as it stands is last frame's value — the loop's
            # one frame; not stepped yet (the loop's first frame), its rest
            out = reads[0] if reads[0] is not None else modifiers.REST
            vec[m.n] = out
            return float(out)
        if cut or any(u is None for u in reads):
            states.pop(mid, None)
            vec[m.n] = math.nan
            return None
        hit = states.get(mid)
        # a key held through silence is its input's: another input starts afresh
        what = (m.kind, tuple(m.inputs) if m.kind == "keys" else None)
        if hit is None or hit[0] != what:
            hit = states[mid] = (what, ModState())
        out = modifiers.step(m, tuple(reads), hit[1], dt)
        if not math.isfinite(out):
            # a non-finite output (an input that read ±inf): not live, and
            # its memory is dropped, so the next finite reading starts afresh
            states.pop(mid, None)
            vec[m.n] = math.nan
            return None
        vec[m.n] = out
        return float(out)

    def _publish_modifiers(self) -> None:
        """The ``mod`` scheme's labels, rests, gates, signal kinds and output
        vector, as an adapter publishes its lanes' — built once the table's
        modifiers change, in this deck's own layer (`lanes`): a
        new vector starts from this router's last outputs. No modifiers:
        the scheme is not offered."""
        mods = self.table.modifiers
        sc = modifiers.SCHEME
        layer = self.lanes
        if not mods:
            layer.drop(sc)
            return
        n = max(m.n for m in mods) + 1
        labels, kinds = [""] * n, [modifiers.VALUE] * n
        for m in mods:
            labels[m.n] = f"{m.n} {m.kind}"
            kinds[m.n] = m.out
        old = layer.feeds.get(sc)
        vec = np.full(n, math.nan)
        if old is not None:                  # last frame's outputs stand until stepped
            vec[:min(n, len(old))] = old[:n]
        layer.feeds[sc] = vec                # written in place per node after this
        layer.labels[sc], layer.rests[sc] = labels, [modifiers.REST] * n
        layer.lane_kinds[sc] = kinds
        # a threshold's fire is a switch a row's `when` can wait on
        layer.gates[sc] = [(m.n, f"mod {m.n} {m.kind}") for m in mods
                           if m.out == modifiers.TRIGGER]

    def _sync_modifiers(self) -> None:
        """Once the table's modifiers change (`modifiers_serial`, and on the
        first pass): their lanes republished (`_publish_modifiers`) and a
        removed modifier's memory dropped. The pass then steps each one at
        its node, in dependency order — `_step_modifier`."""
        serial = getattr(self.table, "modifiers_serial", 0)
        d = self.__dict__
        if d.get("_mods_seen") == serial and (
                not self.table.modifiers or modifiers.SCHEME in self.lanes.feeds):
            return
        d["_mods_seen"] = serial
        self._publish_modifiers()
        live = {m.id for m in self.table.modifiers}
        states = d.setdefault("_mod_states", {})
        for mid in [k for k in states if k not in live]:
            del states[mid]

    def modulate(self, dt: float | None = None, now: float | None = None) -> None:
        """The frame's modulation pass — the one path a continuous source
        has to a param — over the patch **in dependency order**. Every bank begins first (`use_bank`: a held global
        trigger lands), then the sequencer steps (`use_sequencer`: its
        fires queued on the envelopes, its pulses fed); at a voice's node — an LFO's — it steps (`now`
        the frame's time, the clock's when None) and its lane is fed; at a
        modifier's, `_step_modifier`; at a param's, every enabled performer
        row on it whose source is live calls modulate on it — depth =
        value × scale × Π depth subscribers, the follower, push /
        position — and a param that a later node reads (a `scale`, a macro
        behind a depth subscriber, an LFO's knob) is landed **now**
        (`Param.apply` under the frame's mark), so its reader sees this
        frame's value. Every other param lands in `reg.apply()` as before.
        An analyzer's lanes are fed like any device's (``lane@<id>``,
        `AudioEngine.publish`). `dt` is the frame's, for the
        rows' motion (`feel_of`); None, a 60 Hz frame. A row that does not
        act this frame — its source not live, its gate shut — loses its
        follower, and starts afresh. A cable `modgraph` keeps off to break a
        loop does not run. A row on a controller whose player is on
        another deck has no reading here (`feeds`), so it does not act, and
        loses its follower and its turn's reading. A row on a param no lane may
        drive (`Param.modulatable`) does nothing here and keeps no follower. No
        door lets one onto a meta param, but a hot reload leaves one
        standing until the next load."""
        dt = 1 / 60 if dt is None else dt
        reg = self.reg
        self._sync_modifiers()                   # the ``mod:<n>`` lanes
        self._sync_ranges()
        self.modgraph                                # noqa: B018 — the cached plan, current
        plan = self.__dict__["_plan"]
        begin = getattr(self.reg, "begin_frame", None)
        mark = begin() if begin is not None else None
        banks = self._banks()
        fed: dict[str, np.ndarray] = {}
        src = self.sources
        layer = self.lanes
        clock = src.clock
        t = now if now is not None else getattr(clock, "t", 0.0)
        for scheme, bank in banks.items():
            bank.begin(t, clock)
            bank.publish(self)                   # names, rests; each lane as its voice steps
            fed[scheme] = layer.feeds[scheme]
        # after every `begin` (a held global trigger has moved
        # the epoch), before the plan (the envelopes step at their nodes)
        self._step_sequencer(t, clock)
        # this frame's reads: this deck's lanes over the meta controller's
        feeds = self.feeds
        movers = self.__dict__.setdefault("_movers", {})
        moved: set = set()
        # each row's lane — a number, or a name through `names` — from the
        # cache `lane` keeps; a miss or a republished map resolves again
        names, rests = src.names, self.rests
        cache = self._lane_cache()
        for step in plan:
            kind = step[0]
            if kind == "bank":
                lane = fed.get(step[1])
                if lane is not None:
                    i = step[2]
                    lane[i] = banks[step[1]].step_one(i, dt, t, clock)
                continue
            if kind == "modifier":
                self._step_modifier(step[1], dt, early=step[2], cut=step[3])
                continue
            # a ridden range goes last, as a row with no binding
            for b, subs in (*step[2], (None, ())) if step[4] else step[2]:
                if b is None:
                    got = self._range_push(step[1], step[4])
                    if got is None:
                        continue
                    p, x = got
                    position = played = False
                else:
                    hit = cache.get(b.source)
                    if hit is None or names.get(hit[0]) is not hit[1]:
                        hit = self._resolve_lane(b.source)
                        cache = self.__dict__["_lanes"]
                    scheme, _, i = hit
                    vec = feeds.get(scheme)
                    if vec is None or not 0 <= i < len(vec):
                        continue
                    u = float(vec[i])
                    if math.isnan(u):    # this lane's source is out of view
                        continue
                    if b.when is not None and not self.gated(b, feeds):
                        continue         # gate open: apply() writes the base back
                    p = reg.get(b.target)
                    if p is None or not p.modulatable:
                        continue         # (no lane may drive it: dormant, on any deck)
                    depth = b.value
                    if b.scale is not None:
                        sp = self.reg.get(b.scale)
                        if sp is None:
                            continue
                        depth *= float(sp.value)
                    # the macros' depth subscribers on this route: × from + m·(to − from),
                    # m the macro's effective value — this frame's: its node ran first
                    dormant = False
                    for mid, s in subs:
                        mp = self.reg.get(mid)
                        if mp is None:
                            dormant = True
                            break
                        depth *= s.at(float(mp.value))
                    if dormant:
                        continue
                    if b.op == TURN_OP:
                        self._turn(b, p, u, depth)
                        continue
                    m = self.feel_of(b)
                    if m.on:
                        u = self._move(b, m, u, p, depth, dt, movers, rests)
                        moved.add((b.source, b.target))
                    if b.op == "push":
                        # centred where the source rests — the row's own number, or
                        # the source's as published this frame: idle adds nothing
                        rest = b.rest if b.rest is not None else self.rest_of(b.source, rests)
                        x = depth * (u - rest)
                    else:
                        # position: the source is the fader — the offset that lands
                        # it (p.norm is the base while modulated, the object before)
                        if p.kind is Kind.TEXT:
                            continue
                        x = min(1.0, max(0.0, depth * u)) - p.norm
                    position, played = b.op != "push", b.is_played
                # (a position row's share: the base chase's ledger leaves it out;
                # a played row's: the only share the chase commits)
                p.modulate(x, position=position, played=played)
            if step[3]:              # something later in the pass reads it: land it now
                q = reg.get(step[1])
                if q is not None and q._base is not None:
                    q.apply(mark)
        for key in [k for k in movers if k not in moved]:
            del movers[key]
        self._end_turns(dt)

    # ---- the turn rows: a performer that writes the base ----

    def _turn(self, b: Binding, p: Param, u: float, depth: float) -> None:
        """A `turn` row acting this frame: the reading's shortest change since
        the last frame onto the target's base. Its first frame only reads, and
        `_end_turns` forgets a row that did not act, so a closing clutch or a
        returning hand never jumps. Dormant with no clutch, on a source that
        is no circle, or on a target it cannot turn. A row in `_turn_cut` only
        reads."""
        if (b.when is None or not whole_circle(b.source) or p.kind is not Kind.CONTINUOUS
                or p.integer):
            return
        d = self.__dict__
        turns = d.setdefault("_turns", {})
        key = (b.source, b.target)
        last = turns.get(key)
        turns[key] = u
        d.setdefault("_turned", set()).add(key)
        if key in d.get("_turn_cut", ()):
            return
        if not d.get("_turn_held"):
            self._turn_opens()
        if last is None:
            return
        x = depth * ((u - last + 0.5) % 1.0 - 0.5)
        if x:
            n = p.norm + x
            p.set(p._value_of_norm(n % 1.0 if p.wrap else min(1.0, max(0.0, n))))

    def _turn_opens(self) -> None:
        """A closure begins: one undo step from here until no row acts, however
        still the hand goes (`Undo.keep_open`, the base chase's), on the `Undo`
        that watches this deck's registry, chosen here each closure. Whatever
        else closes the step (an undo, a load, a chase's press) cuts
        the rows acting then, each until it has not acted for TURN_GRACE_S (a
        dropout is not letting go), so a fist still closed cannot run on from
        what was just put back, and it has no step left to close. A step someone else is keeping (a held chase) is left to them:
        this turn's edits land in it and no verb is ended by a fist."""
        d = self.__dict__
        steps = undo_steps.watching(self.reg)
        if steps is not None and steps._kept is not None:
            steps = None
        d["_turn_held"], d["_turn_undo"], d["_turn_idle"] = True, steps, 0.0

        def closed() -> None:
            d.setdefault("_turn_cut", {}).update(dict.fromkeys(d.get("_turns", ()), 0.0))
            d["_turn_held"], d["_turn_undo"] = False, None

        if steps is not None:
            undo_steps.keep_open("turn", steps, on_end=closed)

    def _end_turns(self, dt: float) -> None:
        """The pass's end: a row that did not act forgets its reading. A cut
        row and a held closure each last until TURN_GRACE_S with nothing
        acting: the row is then no longer cut, and the closure over, its undo
        step closed."""
        d = self.__dict__
        turns = d.get("_turns")
        cut = d.get("_turn_cut")
        if not turns and not cut and not d.get("_turn_held"):
            return
        turned = d.setdefault("_turned", set())
        for key in [k for k in (turns or ()) if k not in turned]:
            del turns[key]
        for key in list(cut or ()):
            cut[key] = 0.0 if key in turned else cut[key] + dt
            if cut[key] >= TURN_GRACE_S:
                del cut[key]
        acting = any(key not in cut for key in turned) if cut else bool(turned)
        turned.clear()
        if not d.get("_turn_held"):
            return
        if acting:
            d["_turn_idle"] = 0.0
            return
        d["_turn_idle"] = d.get("_turn_idle", 0.0) + dt
        if d["_turn_idle"] >= TURN_GRACE_S:
            steps = d.get("_turn_undo")
            d["_turn_held"], d["_turn_undo"] = False, None
            if steps is not None:
                undo_steps.let_close(steps)


# what a hot-reloaded router kept in its own __dict__ and the
# sources hold now: a hot reload moves it across (`_adopt_sources`)
_ADOPTED = ("feeds", "labels", "gates", "rests", "_names", "_lane_kinds", "_codes",
            "_inverse", "devices", "clock")


def _adopt_sources(router) -> Sources:
    """Sources for a router that has none — one re-classed by a hot
    reload: what it had been fed, its names, its
    device registry and its clock, moved into new sources it reads from
    now on (the old attributes left where they were, unread)."""
    src = Sources()
    old = router.__dict__
    for k in _ADOPTED:
        if k in old:
            src.__dict__[k] = old[k]
    return src


def _modifiers_of(table) -> list:
    """The table's modifiers (`Bindings.modifiers`: a list, or
    a dict by id) — none on a table without them."""
    mods = getattr(table, "modifiers", None) or ()
    return list(mods.values() if isinstance(mods, dict) else mods)


def _modifier_node(m) -> str:
    """A modifier's node: its output lane's address, ``mod.3`` → ``mod:3``
    — what a route's source names."""
    mid = str(getattr(m, "id", ""))
    head, dot, n = mid.partition(".")
    return f"{head}:{n}" if dot else f"mod:{mid}"


# --------------------------------------------------------------- factory file

def write_factory(path: Path = FACTORY_FILE) -> Path:
    """Export the factory meta table — the file a fresh `meta.desk`
    would be (`python -m hyperspace.routing`); tests/routing/test_factory_table.py guards it
    against drift. Outside the library tree: it is no group's loadable patch."""
    path.write_text(Bindings.factory().dumps())
    return path


if __name__ == "__main__":
    print(write_factory())


