"""A machine's older ``bindings.json`` to ``hyperspace.bindings/18``, and
the rows on the panel's navigation into the panel's own ``navigation.json``
where they differ from the panel's factory rows.

The app reads ``hyperspace.bindings/18`` only (`routing.Bindings.load`) and
refuses anything else in words naming `tools/migrate_library.py`, leaving the
file as it is (`routing.refusal`). What lifts an older table lives here:

- `migrate`: a ``/16`` or ``/17`` table as it is but its rows on a hands
  guide's param, renamed, and on a hands node's opacity, dropped (`hands_ids`); a ``/4`` … ``/15`` table the app read as it was with
  only its ids moved (`id_rule`, `shape_ids`, `pattern_ids`, `camera_ids`,
  `instance_ids`, `picture_ids`, `analyzer_ids`, `slot_ids`, `pose_ids`), a row on a hand
  mask's old camera choice dropped (`handmask_ids`) and, unmarked, its depths retapered
  (`retaper_rows`); any other table of schema ``/1`` … ``/3`` or none, or a
  ``/7`` one the app refuses (an earlier build's holds ``pad_layout``), to the ``/18`` document
  the app reads. In order: a ``midi_map.json`` row read as a row
  (`from_midi_v1`); schema 1's performer ops renamed (`migrate_v1`); the
  file's own depths onto retapered effect params measured along their
  tapers, unless it is marked (`retaper_rows`); the MIDI rows of a file before schema 3 sorted into the desk's layers
  (`sort_layers`); the sources and the ``overlay.*`` targets of a file before
  ``/4`` in today's words (`old_words`); the band scenes' params by the
  analyzer presets' ids (`renamed_params`); every node's param named by
  the id rule, a sink's ``param:<id>`` source too (`id_rule`); a route's ``scale`` settled
  (`migrate_scales`); a row latching a held-only param dropped
  (`drop_latches`); the factory rows that moved brought up to date
  (`remap_old_rows`); the shape's params as `shape.1.<key>` (`shape_ids`,
  after the remaps, which match the old ids) and the faces pattern's as
  `pattern.1.<key>` (`pattern_ids`), a scene's eye's as its camera's,
  `camera.<n>.<key>` (`camera_ids`), the copies' as their instancing
  node's, `instances.<n>.<key>` (`instance_ids`), a row on a hand mask's
  old camera choice dropped (`handmask_ids`), an output's picture mute as
  ``output.<n>.picture`` (`picture_ids`), the old analyzer's bare ids as the
  analyzer a desk controls (`analyzer_ids`), a keyed effect's black is clear by
  its slot 1's id (`slot_ids`); and a loadable patch's part (performer rows,
  patch-layer rows, ``macros``, ``values``) dropped: the file keeps the meta
  controller's rows only.
- `lift` and `navigation`: every row of an older table on the panel's
  navigation (``ui.panel`` … ``ui.tab.next``, `navtable.TARGETS`) out of it and
  into the panel's table, with the panel's factory keys no older table held
  as rows where their chord is free, and the factory key row it dropped at
  each load (`RETIRED_KEY`) dropped. The panel's ``navigation.json`` holds
  that table's differences from the factory's (`navtable.differences`), and is
  not written where there are none.
- `from_midi_map`: a machine with no ``bindings.json`` but midi.py's
  ``midi_map.json``: the factory table with the old map's rows in place of
  its MIDI part, then `migrate`.
- `plan` and `write`: one machine's file and its panel's, each read back
  through the app's own reader and checked to be a fixed point, then
  written after a copy of the file as it was (`backup`).

`migrate_scales` also settles a loadable patch's routes (`loadables`).
"""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from hyperspace import apc40, navtable, routing
from hyperspace.library import listed, slug
from hyperspace.params import (
    CHASE_PARAM,
    DEPTH_TAPER,
    DEPTH_UNIT,
    F_KEYS,
    PLANES,
    UNITS_KEY,
    is_shared_meta_id,
)
from hyperspace.routing import (
    SCHEMA,
    SHIFT_PARAM,
    Binding,
    Macro,
    Sub,
    is_continuous,
    is_macro,
    is_meta_row,
    latch_refusal,
    macros_of,
    referee,
)
from hyperspace.routing_sources import nsew

from . import (
    analyzerids,
    cameraids,
    handmaskids,
    handsnodes,
    idrule,
    instanceids,
    outputports,
    patternids,
    pictureids,
    poseids,
    shapeids,
    slotids,
)
from .retaper import fx_files, retaper_depths

KIND = "hyperspace.bindings"
SCHEMA_V1 = f"{KIND}/1"
SCHEMA_V2 = f"{KIND}/2"
SCHEMA_V3 = f"{KIND}/3"
SCHEMA_V4 = f"{KIND}/4"
SCHEMA_V5 = f"{KIND}/5"
SCHEMA_V6 = f"{KIND}/6"
SCHEMA_V7 = f"{KIND}/7"
SCHEMA_V8 = f"{KIND}/8"
SCHEMA_V9 = f"{KIND}/9"
SCHEMA_V10 = f"{KIND}/10"
SCHEMA_V11 = f"{KIND}/11"
SCHEMA_V12 = f"{KIND}/12"
SCHEMA_V13 = f"{KIND}/13"
SCHEMA_V14 = f"{KIND}/14"
SCHEMA_V15 = f"{KIND}/15"
SCHEMA_V16 = f"{KIND}/16"
SCHEMA_V17 = f"{KIND}/17"
OLD_SCHEMAS = (None, SCHEMA_V1, SCHEMA_V2, SCHEMA_V3, SCHEMA_V4, SCHEMA_V5, SCHEMA_V6,
               SCHEMA_V7, SCHEMA_V8, SCHEMA_V9, SCHEMA_V10, SCHEMA_V11, SCHEMA_V12,
               SCHEMA_V13, SCHEMA_V14, SCHEMA_V15, SCHEMA_V16, SCHEMA_V17)
# a row on a hands node's opacity, which is the laying composite's now
HANDS_ALPHA_GONE = ("dropped the row {source} → {target}: {pid}, a hands node's opacity, is the "
                    "over alpha of the composite that lays the hands now, a loadable patch's "
                    "param: learn the row again on that composite")
# the tables the app read as they were: only their ids move
READ_AS_THEY_WERE = (SCHEMA_V4, SCHEMA_V5, SCHEMA_V6, SCHEMA_V7, SCHEMA_V8, SCHEMA_V9,
                     SCHEMA_V10, SCHEMA_V11, SCHEMA_V12, SCHEMA_V13, SCHEMA_V14, SCHEMA_V15)
# the factory key row up to /16 that the app dropped at each load, and why
RETIRED_KEY = (("key:SLASH", "ui.cheatsheet", "toggle", 1.0), "the key is unassigned")
# midi.py's version-1 file: the config's `[midi] map` (or its first MIDI
# `[[devices]]` entry's), relative to the config's folder, else this name there
MIDI_MAP = routing.MIDI_MAP

# midi_map.json's `mode` → op
MODE_TO_OP = {"abs": "abs", "rel": "rel", "rel64": "rel64", "trigger": "toggle",
              "momentary": "momentary", "set": "set", "step": "step"}
# schema 1's performer ops → schema 2's. The value-replacing op has no twin
# but a push on a base of 0, which a file can't ask for, so it is dropped
V1_TO_OP = {"mod": "push", "span": "position", "abs": "position"}
V1_REPLACE = "replace"

# the pre-split ids the factory rows named before `bindings/4`
OVERLAY_ALIASES = {"overlay.on": "output.overlay", "overlay.passthrough": "output.passthrough",
                   "overlay.bg": "output.bg", "overlay.alpha": "output.alpha",
                   "overlay.monitor": "output.monitor"}

# the analyzer's band scenes are its presets: a row on the old params, or a
# sink row sending one (``param:<id>``), names the new
RENAMED_PARAMS = {"scene.select": "band.preset", "scene.reset_all": "band.reload"}
# the old scenes' fixed order, which a `scene.select` value indexed; `band.preset`
# picks by place in the library's band presets
SCENES = ("Balanced", "Kick & Sizzle", "Glacial Drift", "Strobe Cage", "Bass Engine",
          "Air & Lace", "Inverse World", "Percussive", "Tremolo Web", "Harmonic Bloom",
          "Slow Bass / Fast Air")

# the dial's readings were `desk.pad.dial.*`; a row learned onto one is the
# loadable patch's `pad.dial.*` now
OLD_DIAL = "desk.pad.dial."

# the APC40's older factory rows, (source, target, op, value) → (target, op, value).
# Clip rows 4 and 5 set the shape once (pad k of row 4 shape k, of row 5 shape
# 8 + k); they load the bank's slots 9–24 now
BANK_REMAP: dict[tuple[str, str, str, float], tuple[str, str, float]] = {
    (source, "view.shape", "set", float(k - F_KEYS)): ("preset.select", "set", float(k))
    for k, source in routing.FAR_PADS}
# TAP TEMPO and NUDGE ± are the clock's; the crossfader is the decks' and
# MASTER the dim. One pass applies one key, so every older crossfader row goes
# straight to the newest
APC_REMAP: dict[tuple[str, str, str, float], tuple[str, str, float]] = {
    (f"note:0:{apc40.N_TAP}", "theme.next", "toggle", 1.0): ("tempo.tap", "toggle", 1.0),
    (f"note:0:{apc40.N_NUDGE_P}", "view.shape", "step", 1.0): ("tempo.nudge", "step", 1.0),
    (f"note:0:{apc40.N_NUDGE_M}", "view.shape", "step", -1.0): ("tempo.nudge", "step", -1.0),
    (f"cc:0:{apc40.CC_XFADE}", "output.bg", "abs", 1.0): ("output.xfade", "abs", 1.0),
    (f"cc:0:{apc40.CC_XFADE}", "output.dim", "abs", 1.0): ("output.xfade", "abs", 1.0),
    (f"cc:0:{apc40.CC_MASTER}", "master.gain", "abs", 1.0): ("output.dim", "abs", 1.0),
    **BANK_REMAP,
}
# the track faders' audio strip, once invariant, is the SHIFT layer's: an
# exact row with no layer is given the global one. By the ids the strip had
# then (`analyzer_ids` renames them after)
OLD_SHIFT_FADERS = (*(f"band.{i}.post" for i in range(6)), "master.dyn", "master.trim")
FADER_SHIFT_ROWS: frozenset[tuple[str, str, str, float]] = frozenset(
    (f"cc:{ch}:{apc40.CC_FADER}", pid, "abs", 1.0)
    for ch, pid in zip(apc40.TRACK_FADERS, OLD_SHIFT_FADERS))
# the label a remap's note gives each source; any other source is "base"
APC_REMAP_PLAN = {f"cc:0:{apc40.CC_XFADE}": "crossfade",
                  f"cc:0:{apc40.CC_MASTER}": "crossfade",
                  **{source: "far pads" for _k, source in routing.FAR_PADS},
                  **{source: "desk" for source, *_ in FADER_SHIFT_ROWS},
                  f"note:0:{apc40.N_QUANT}": "base"}
# QUANT walks the bank: added only where TAP TEMPO's theme row moved away
QUANT_ROW = (f"note:0:{apc40.N_QUANT}", "preset.next", "toggle", 1.0)
# HOLD, TAKE and DROP are gone
GONE_TARGETS = frozenset(("output.hold", "output.take", "output.drop"))
# the clip-stop SAVE AS bar: a held empty bank pad saves into its slot
RETIRED_ROWS: frozenset[tuple[str, str, str, float]] = frozenset(
    (f"note:{k}:{apc40.N_CLIPSTOP}", "preset.save_new", "hold", 1.0) for k in range(8))
# T tidies GRAPH and 0 shows a section: the old factory rows on them go, each with its words
RETIRED_KEY_ROWS: dict[tuple[str, str, str, float], str] = {
    ("key:T", "output.overlay", "toggle", 1.0):
        "T tidies the graph now: the overlay keeps the panel's toggle and the "
        "APC40's MASTER select",
    ("key:0", "audio.restart", "fire", 1.0):
        "0 shows a section of the side pane now: the track restarts from the panel's AUDIO section",
}
# the number row's factory rows before the sections took it: 1–6 toggled the six
# rotation planes. Dropped from a table of any schema, which frees each key for its
# section row (the app's `seed_factory` gives it); a plane row the owner put on
# any other control stays
PLANE_KEY_ROWS: dict[tuple[str, str, str, float], str] = {
    (f"key:{p + 1}", f"shape.1.plane.{n}", "toggle", 1.0): "the number row shows the side "
    "pane's sections" for p, n in enumerate(PLANES)}
RETIRED_KEY_ROWS.update(PLANE_KEY_ROWS)
# [ and ] stepped the shape's brightness before the panel's two side surfaces took them
BRACKET_KEY_ROWS: dict[tuple[str, str, str, float], str] = {
    ("key:LEFT_BRACKET", "shape.1.bright", "step", -3.0): "[ shuts and opens the controls rail",
    ("key:RIGHT_BRACKET", "shape.1.bright", "step", 3.0): "] shuts and opens the side pane"}
RETIRED_KEY_ROWS.update(BRACKET_KEY_ROWS)
# the old factory key rows dropped from a table of any older schema, a table
# the app read as it was among them (`freed_keys`)
FREED_KEY_ROWS = {**PLANE_KEY_ROWS, **BRACKET_KEY_ROWS}
# the theme bank is the loadable patch bank: any row on a theme param moves
# to the patch param of the same slot
THEME_TO_BANK = {
    "theme.select": "preset.select", "theme.next": "preset.next",
    "theme.prev": "preset.prev",
    **{f"theme.{w}.{k}": f"preset.{w}.{k}" for w in ("load", "save") for k in range(F_KEYS)},
}
# the pad's older factory rows → the current layout (`routing.padmap`), by the
# layout that moved each; None drops the row. Every older form of a row maps
# straight to the newest. A file's `pad_layout` names the newest it has seen:
# a layout moves only a file that has not seen it, so a row written by hand
# later that is a twin of an old one stays
PAD_LAYOUTS: dict[str, dict[tuple[str, str, str, float], tuple[str, str, float] | None]] = {
    "2026-10-14": {
        ("pad:RSTICK", "camera.reset", "fire", 1.0): ("rot.reset_w", "fire", 1.0),
        ("pad:S", "view.rotate", "toggle", 1.0): ("view.faces", "toggle", 1.0),
        ("pad:N", "view.faces", "toggle", 1.0): ("view.lines", "toggle", 1.0),
        ("pad:MENU", "ui.cheatsheet", "toggle", 1.0): None,
    },
    "2026-10-29": {
        ("pad:W", "view.points", "toggle", 1.0): ("view.screen_strokes", "toggle", 1.0),
        ("pad:W", "preset.prev", "fire", 1.0): ("view.screen_strokes", "toggle", 1.0),
        ("pad:E", "preset.next", "fire", 1.0): ("view.points", "toggle", 1.0),
        ("pad:E", "theme.next", "fire", 1.0): ("view.points", "toggle", 1.0),
        ("pad:E", "preset.list.next", "fire", 1.0): ("view.points", "toggle", 1.0),
        ("pad:W", "preset.list.prev", "fire", 1.0): ("view.screen_strokes", "toggle", 1.0),
    },
    "2026-11-04": {
        ("pad:VIEW", "tempo.tap", "fire", 1.0): (CHASE_PARAM, "momentary", 1.0),
        ("pad:VIEW", "ui.panel", "toggle", 1.0): (CHASE_PARAM, "momentary", 1.0),
        ("pad:MENU", "preset.save_new", "hold", 1.0): None,
        ("hat:W", "preset.list.prev", "hold", 1.0): None,
        ("hat:E", "preset.list.next", "hold", 1.0): None,
        ("hat:W", "view.speed", "step", -4.0): None,
        ("hat:E", "view.speed", "step", 4.0): None,
    },
}
PAD_LAYOUT_KEY = "pad_layout"
PAD_LAYOUT_NEWEST = max(PAD_LAYOUTS)
# row → (the layout that moved it, what it became)
PAD_REMAP = {key: (when, hit) for when, rows in PAD_LAYOUTS.items() for key, hit in rows.items()}
# the band presets' library group (`Library.list`'s, ``patches/band/``)
BAND_GROUP = "band"
# what an older file held that a loadable patch holds now
PATCH_KEYS = ("macros", "values")


def _key(b: Binding) -> tuple[str, str, str, float]:
    return (b.source, b.target, b.op, float(b.value))


def from_midi_v1(d: dict) -> Binding:
    """A midi.py version-1 row: {param, kind, number, channel, mode, …}."""
    src = Binding.midi_source(d["kind"], d.get("channel"), d.get("number", 0))
    b = Binding(src, d["param"], MODE_TO_OP.get(d.get("mode", "abs"), "abs"))
    for f in ("value", "pickup", "feedback", "on", "off", "ring"):
        if f in d:
            setattr(b, f, d[f])
    return b


def read_row(d: dict) -> Binding:
    """A stored row of any older form as a `Binding`."""
    if "source" not in d and "kind" in d:
        return from_midi_v1(d)
    return Binding.from_json(d)


def migrate_v1(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Schema 1 → 2: the performer ops renamed (`mod` → push, `span` →
    position, a lane-scheme `abs` → position at depth 1), `replace` dropped.
    Returns (rows, a note per row dropped)."""
    out: list[Binding] = []
    notes: list[str] = []
    for b in rows:
        if not is_continuous(b.scheme):
            out.append(b)
            continue
        op = V1_TO_OP.get(b.op)
        if op is None:
            why = f"no such op in {SCHEMA}"
            if b.op == V1_REPLACE:
                why += " — a push on a base of 0 is the additive twin"
            notes.append(f"dropped {b.source} → {b.target} ({b.op}): {why}")
            continue
        if b.op == "abs":            # a learned hand: the whole throw
            b.value = 1.0
        b.op = op
        out.append(b)
    return out, notes


def factory_desk(profile: str = "apc40") -> list[Binding]:
    """The desk's factory rows as an older table knew them: today's
    (`routing.factory_desk`) and the panel's buttons, DEVICE ON/OFF and
    DETAIL VIEW, which were the table's then (`navtable.factory`)."""
    panel = [Binding(r.source, r.target, r.op, r.value, feedback=r.feedback)
             for r in navtable.factory(profile) if r.scheme == "note"]
    return [*routing.factory_desk(profile), *panel]


def sort_layers(rows: list[Binding], profile: str = "apc40") -> tuple[list[Binding], list[str]]:
    """An older file's MIDI rows given their layers: a row identical to a
    factory row in (source, target, op, value) takes that row's layer; any
    other row on an invariant factory control stays invariant; any other
    row goes to the patch layer. A row on SHIFT's note is dropped (SHIFT is
    the layer latch). Then the factory's global rows and SHIFT are added
    where the file has no row on that control for that layer. A profile
    with no factory map keeps every row invariant. Returns (rows, notes)."""
    rows = list(rows)
    factory = factory_desk(profile)
    if not factory:
        return rows, []
    layer_of = {_key(f): f.layer for f in factory}
    invariant = [f for f in factory if f.layer is None]
    shift_row = Binding(routing.SHIFT_SOURCE, SHIFT_PARAM, "toggle")
    notes: list[str] = []
    shift = [b for b in rows if b.is_midi and b.overlaps(shift_row) and b.target != SHIFT_PARAM]
    for b in shift:
        notes.append(f"dropped {b.source} → {b.target}: SHIFT is the desk's layer latch")
    rows = [b for b in rows if not any(b is x for x in shift)]
    n = 0
    for b in rows:
        if not b.is_midi:
            continue
        key = _key(b)
        if key in layer_of:
            b.layer = layer_of[key]
        elif any(b.overlaps(f) for f in invariant):
            b.layer = None
        else:
            b.layer = "preset"
        n += 1
    if n:
        notes.insert(0, f"sorted {n} MIDI rows into the desk's layers")
    for f in factory:
        if f.layer != "global" and f.source != routing.SHIFT_SOURCE:
            continue
        if any(b.is_midi and b.layer == f.layer and b.overlaps(f) for b in rows):
            continue
        rows.append(f)
        where = "the global layer" if f.layer else "invariant"
        notes.append(f"added {f.source} → {f.target} ({where})")
    return rows, notes


def old_words(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """A file before `bindings/4` in today's words: the sources (`nsew`) and the
    `overlay.*` targets. Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        source, target = nsew(b.source), OVERLAY_ALIASES.get(b.target, b.target)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} (old words)")
            b = replace(b, source=source, target=target)
        out.append(b)
    return out, notes


def renamed_params(rows: list[Binding], bands: list[str] | None = None
                   ) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, by its
    current id (RENAMED_PARAMS), on any schema. A ``set`` row on
    ``scene.select`` picks by meaning: its value names a scene of the old
    fixed order (SCENES), and lands on that preset's place in `bands`, the
    library's band presets in list order; one whose preset the library
    lacks, or with no library (`bands` None), is dropped. Returns (rows, a
    note per row that moved or went)."""
    out, notes = [], []
    places = {slug(n): k for k, n in enumerate(bands or ())}
    for b in rows:
        target = RENAMED_PARAMS.get(b.target, b.target)
        source = b.source
        head, sep, pid = b.source.partition(":")
        if sep and head.partition(routing.QUALIFIER)[0] == "param" and pid in RENAMED_PARAMS:
            source = f"{head}:{RENAMED_PARAMS[pid]}"
        value = b.value
        if b.target == "scene.select" and b.op == "set":
            k = int(b.value)
            name = SCENES[k] if 0 <= k < len(SCENES) else None
            place = places.get(slug(name)) if name is not None else None
            if place is None:
                why = ("no library to find it in" if bands is None
                       else f"the library has no band preset {name!r}" if name
                       else f"no scene {k}")
                notes.append(f"dropped {b.source} → scene.select ({b.value:g}): {why}")
                continue
            value = float(place)
        if (source, target, value) != (b.source, b.target, b.value):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target}"
                         + (f" {value:g}" if value != b.value else "")
                         + " (the band scenes are the analyzer's presets)")
            b = replace(b, source=source, target=target, value=value)
        out.append(b)
    return out, notes


def id_rule(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, by the id
    rule (`idrule.pid`: ``delay.hz`` → ``delay.1.hz``, ``fx.acid.mix`` →
    ``acid.1.mix``, ``key.acid.level`` → ``acid.1.key.level``, ``ghost.alpha`` →
    ``hands.1.alpha``, ``media.a.rate`` → ``channel.a.rate``), on any schema. Returns (rows, a note per row that
    moved)."""
    out, notes = [], []
    for b in rows:
        target, source = idrule.pid(b.target), idrule.source(b.source)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(each node numbered from 1)")
            b = replace(b, source=source, target=target)
        out.append(b)
    return out, notes


def shape_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, on the
    shape node's params by their ids today (`shapeids.rename`:
    ``view.bright`` → ``shape.1.bright``, ``camera.zoom`` → ``shape.1.scale``,
    ``rot.rate.XY`` → ``shape.1.rate.XY``). A row onto ``view.cut_through`` is
    left as it is — no param has the id: it is dormant — and said. Returns
    (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = shapeids.rename(b.target), shapeids.rename(b.source)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(the shape node's params)")
            b = replace(b, source=source, target=target)
        elif b.target == shapeids.CUT_THROUGH:
            notes.append(shapeids.CUT_THROUGH_DORMANT.format(where=f"{b.source}'s row"))
        out.append(b)
    return out, notes


def camera_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, on a
    scene's camera by its camera node's ids today (`cameraids.rename`:
    ``eye.fov`` → ``camera.1.fov``, ``eye.2.yaw`` → ``camera.2.yaw``).
    Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = cameraids.rename(b.target), cameraids.rename(b.source)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(a scene's camera's params)")
            b = replace(b, source=source, target=target)
        out.append(b)
    return out, notes


def instance_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, on the
    copies by their instancing node's ids today (`instanceids.rename`:
    ``view.instances`` → ``instances.1.count``, ``cloud.2.inst_amp`` →
    ``instances.3.amplitude``). Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = instanceids.rename(b.target), instanceids.rename(b.source)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(the copies' params, an instancing node's)")
            b = replace(b, source=source, target=target)
        out.append(b)
    return out, notes


def handmask_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """The rows less each one whose target, or sink `param:<id>` source, is
    a hand mask's old camera choice (`handmaskids.old`: ``handmask.1.eye``),
    which is a wire today and no param a row can drive or read. Returns
    (rows, a note per row dropped)."""
    out, notes = [], []
    for b in rows:
        pid = next((x for x in (b.target, b.source) if handmaskids.old(x)), None)
        if pid is not None:
            notes.append(handmaskids.GONE.format(
                what=f"the row {b.source} → {b.target}", pid=pid.removeprefix("param:")))
            continue
        out.append(b)
    return out, notes


def output_ports(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """The rows less each one whose target, sink `param:<id>` source or
    `scale` is a window's hands mute (`outputports.old`: ``output.2.hands``),
    which is gone: the hands are a patch's own nodes. Returns (rows, a note
    per row dropped)."""
    out, notes = [], []
    for b in rows:
        pid = next((x for x in (b.target, b.source, b.scale) if outputports.old(x)), None)
        if pid is not None:
            notes.append(outputports.GONE.format(
                what=f"the row {b.source} → {b.target}", pid=pid.removeprefix("param:")))
            continue
        out.append(b)
    return out, notes


def hands_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's ends (a sink row's ``param:<id>`` source) and its `scale`
    on a hands guide's param by the guide's own id today (`handsnodes.rename`:
    ``hands.1.guide`` → ``hands.1.guide.show``, ``hands.1.tethers`` →
    ``hands.1.guide.tethers``); a row on a hands node's opacity
    (``hands.1.alpha``) dropped, said: the opacity is the composite's that
    lays the hands, which a machine's file cannot name. Returns (rows, a
    note per row that moved or went)."""
    out, notes = [], []
    for b in rows:
        alpha = next((x for x in (b.target, b.source, b.scale)
                      if handsnodes.old(x) and x == handsnodes.rename(x)), None)
        if alpha is not None:
            notes.append(HANDS_ALPHA_GONE.format(source=b.source, target=b.target,
                                                 pid=alpha.removeprefix("param:")))
            continue
        target, source = handsnodes.rename(b.target), handsnodes.rename(b.source)
        scale = handsnodes.rename(b.scale)
        if (source, target, scale) != (b.source, b.target, b.scale):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(the hands guide's own param)")
            b = replace(b, source=source, target=target, scale=scale)
        out.append(b)
    return out, notes


def picture_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's ends (a sink row's ``param:<id>`` source) and its `scale`
    on an output's picture mute by its id today (`pictureids.rename`:
    ``output.1.scene`` → ``output.1.picture``). Returns (rows, a note per
    row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = pictureids.rename(b.target), pictureids.rename(b.source)
        scale = pictureids.rename(b.scale)
        if (source, target, scale) != (b.source, b.target, b.scale):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(an output's picture mute)")
            b = replace(b, source=source, target=target, scale=scale)
        out.append(b)
    return out, notes


def slot_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's ends (a sink row's ``param:<id>`` source) and its `scale`
    on a keyed effect's black is clear by its slot 1's id today
    (`slotids.rename`: ``acid.1.key.level`` → ``acid.1.slot.1.key.level``).
    Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = slotids.rename(b.target), slotids.rename(b.source)
        scale = slotids.rename(b.scale)
        if (source, target, scale) != (b.source, b.target, b.scale):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(an effect's first picture is its slot 1)")
            b = replace(b, source=source, target=target, scale=scale)
        out.append(b)
    return out, notes


def pose_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's ends (a sink row's ``param:<id>`` source) and its `scale`
    on a placed node's turn or a cloud's place by its pose params today
    (`poseids.rename`: ``shape.1.yaw`` → ``shape.1.orientation.y``,
    ``cloud.1.pan.x`` → ``cloud.1.position.x``). Returns (rows, a note per row
    that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = poseids.rename(b.target), poseids.rename(b.source)
        scale = poseids.rename(b.scale)
        if (source, target, scale) != (b.source, b.target, b.scale):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(a pose's turn and place are its pose params)")
            b = replace(b, source=source, target=target, scale=scale)
        out.append(b)
    return out, notes


def freed_keys(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """The rows less the old factory rows on keys the panel has since taken
    (`FREED_KEY_ROWS`: the number row's plane rows, the brackets' brightness
    rows), each with a note. Returns (rows, the notes)."""
    out, notes = [], []
    for b in rows:
        if _key(b) in FREED_KEY_ROWS:
            notes.append(f"removed {b.source} → {b.target} ({FREED_KEY_ROWS[_key(b)]})")
        else:
            out.append(b)
    return out, notes


def analyzer_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's ends and its `scale` on the old analyzer's bare ids as a desk
    names them today (`analyzerids.desk`: ``band.2.post`` → ``band.ctl.2.post``,
    ``master.dyn`` → ``band.ctl.dyn``, the analyzer the desk controls; a sink's
    ``lane:*`` → ``lane@analyzer:*``). Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source, scale = (analyzerids.desk(b.target), analyzerids.desk(b.source),
                                 analyzerids.desk(b.scale))
        if (source, target, scale) != (b.source, b.target, b.scale):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(the analyzer a device of its own)")
            b = replace(b, source=source, target=target, scale=scale)
        out.append(b)
    return out, notes


def pattern_ids(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """Each row's target, and a sink row's ``param:<id>`` source, on the
    faces pattern's params by their ids today (`patternids.rename`:
    ``view.pattern`` → ``pattern.1.mode``, ``pattern.mod.0`` →
    ``pattern.1.mod.0``). Returns (rows, a note per row that moved)."""
    out, notes = [], []
    for b in rows:
        target, source = patternids.rename(b.target), patternids.rename(b.source)
        if (source, target) != (b.source, b.target):
            notes.append(f"renamed {b.source} → {b.target} to {source} → {target} "
                         "(the faces pattern's params)")
            b = replace(b, source=source, target=target)
        out.append(b)
    return out, notes


def migrate_scales(rows: list[Binding], macros: dict[str, Macro]) -> list[str]:
    """A route's `scale` settled: it is the meta controller's attenuator, so it
    names a shared meta param (an analyzer's drive, `band.<id>.gain`, the drive fader) and is kept
    only then. `scale: "macro.N"` becomes a depth subscriber of macro.N
    `from 0, to 1` (unless an identical one is there) and the row loses the
    field; a `scale` naming any other param is dropped, the depth left as it
    is. Edits `rows` and `macros` in place; returns a note per row."""
    notes: list[str] = []
    for b in rows:
        if b.scale is None or is_shared_meta_id(b.scale):
            continue
        if not is_macro(b.scale):
            notes.append(f"dropped the scale {b.scale} of {b.source} → {b.target}: a route's "
                         "scale is a meta controller param; a macro "
                         "attenuates a route as its depth subscriber")
            b.scale = None
            continue
        m = macros.setdefault(b.scale, Macro())
        sub = Sub(depth=(b.source, b.target), lo=0.0, hi=1.0)
        if sub not in m.subs:
            m.subs.append(sub)
        notes.append(f"moved {b.source} → {b.target} × {b.scale} to a depth subscriber "
                     f"of {b.scale}.")
        b.scale = None
    return notes


def drop_latches(rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """`rows` less any row `routing.latch_refusal` refuses, with a note for each."""
    kept, notes = [], []
    for b in rows:
        why = latch_refusal(b)
        if why is None:
            kept.append(b)
        else:
            notes.append(f"dropped {b.source} → {b.target} ({b.op}): {why}")
    return kept, notes


def remap_old_rows(rows: list[Binding], profile: str = "apc40", seen: str = ""
                   ) -> tuple[list[Binding], list[str]]:
    """The factory rows that moved, brought up to date: a row on the dial's
    old ids moved to `pad.dial.*` (OLD_DIAL); the clip-stop SAVE AS bar, the
    old T and 0 key rows and any row on HOLD, TAKE or DROP dropped
    (RETIRED_ROWS, RETIRED_KEY_ROWS, GONE_TARGETS); the APC40's old factory
    rows swapped for the new (APC_REMAP: the clock's three buttons, the
    crossfader, MASTER, the sixteen far pads, which also leave the patch
    layer and take the factory row's light); the track faders' eight audio
    rows given the SHIFT layer (FADER_SHIFT_ROWS); the pad's old factory rows
    moved to the current layout (PAD_LAYOUTS newer than `seen`); any row on
    a ``theme.*`` param moved to the ``preset.*`` param of the same slot
    (THEME_TO_BANK); and QUANT given the bank walk where TAP TEMPO's theme
    row moved away and the note is free. Exact rows only: a row the owner
    changed matches no key and stays. Idempotent. Returns (rows, a note
    per change)."""
    out: list[Binding] = []
    notes: list[str] = []
    moved_theme = False
    for b in rows:
        if b.target.startswith(OLD_DIAL):
            target = "pad.dial." + b.target[len(OLD_DIAL):]
            notes.append(f"moved {b.source} → {b.target} to {target} (the dial's readings "
                         "are the loadable patch's: the row acts on the deck the pad is on)")
            b = replace(b, target=target)
        key = _key(b)
        if key in RETIRED_ROWS:
            notes.append(f"removed {b.source} → {b.target} (the clip-stop SAVE AS bar is "
                         "retired: hold an empty bank pad to save into it; the row is free)")
            continue
        if key in RETIRED_KEY_ROWS:
            notes.append(f"removed {b.source} → {b.target} ({RETIRED_KEY_ROWS[key]})")
            continue
        if b.target in GONE_TARGETS:
            notes.append(f"removed {b.source} → {b.target} (HOLD, TAKE and DROP are gone: "
                         "the crossfade and \"copy on air to off air\" replace them; the "
                         "row is free)")
            continue
        hit = APC_REMAP.get(key) if profile == "apc40" else None
        if hit is not None:
            target, op, value = hit
            plan = APC_REMAP_PLAN.get(b.source, "base")
            notes.append(f"remapped {b.source}: {b.target} → {target} (the APC40 map: "
                         f"{plan})")
            moved_theme = moved_theme or b.target == "theme.next"
            b = replace(b, target=target, op=op, value=value)
            if plan == "far pads":
                b = replace(b, layer=None, feedback="led", on=apc40.GREEN, off=0)
        elif key in FADER_SHIFT_ROWS and b.layer is None:
            notes.append(f"moved {b.source} → {b.target} to the SHIFT layer (the APC40 "
                         "map: the track faders are the patches')")
            b = replace(b, layer="global")
        elif key in PAD_REMAP and PAD_REMAP[key][0] > seen:
            when, pad_hit = PAD_REMAP[key]
            if pad_hit is None:
                notes.append(f"removed {b.source} → {b.target} (the pad layout of "
                             f"{when}: the button is free)")
                continue
            target, op, value = pad_hit
            notes.append(f"remapped {b.source}: {b.target} → {target} (the pad layout "
                         f"of {when})")
            b = replace(b, target=target, op=op, value=value)
        elif b.target in THEME_TO_BANK:
            target = THEME_TO_BANK[b.target]
            notes.append(f"remapped {b.source}: {b.target} → {target} (the patch bank)")
            b = replace(b, target=target)
        out.append(b)
    if moved_theme:
        source, target, op, value = QUANT_ROW
        new = Binding(source, target, op, value, feedback="led")
        if not any(b.source == source or (b.is_midi and b.overlaps(new)) for b in out):
            out.append(new)
            notes.append(f"added {source} → {target} (the APC40 map: base)")
    return out, notes


def _pad_layout(data: dict) -> str:
    return str(data.get(PAD_LAYOUT_KEY) or "")


def owed(data: Any) -> bool:
    """Whether a ``bindings.json`` document is one this tool lifts: one the
    app refuses (`routing.refusal`)."""
    return routing.refusal(data) is not None


def migrate(data: dict, bands: list[str] | None = None) -> tuple[dict, list[str]]:
    """An older ``bindings.json`` document as a ``/18`` one, and a note per
    change; `bands`, the library's band presets in list order
    (`renamed_params`). Its rows on the panel's navigation leave it
    (`lift` says where they go). Raises ValueError or TypeError for a
    document that is no binding table this tool knows (a newer schema,
    another kind)."""
    doc, _nav, notes, _seeded = _lift(data, bands)
    return doc, notes


def lift(data: dict, bands: list[str] | None = None, *, fresh: bool = False
         ) -> tuple[dict, list[navtable.Row], list[str]]:
    """`migrate`, and the panel's own rows the older table held
    (`navigation`): (the ``/18`` document, the panel's whole table,
    a note per change). `fresh`: the table is the factory's under an old
    MIDI map's rows, and the panel's factory keys are its keys. A current
    table holds no navigation row and gives none."""
    doc, nav, notes, seeded = _lift(data, bands, fresh=fresh)
    return doc, nav, [*notes, *seeded]


def _lift(data: dict, bands: list[str] | None = None, *, fresh: bool = False
          ) -> tuple[dict, list[navtable.Row], list[str], list[str]]:
    """`lift`, its notes on the table apart from those on keys the panel is given."""
    old = data.get("schema") if isinstance(data, dict) else None
    out, notes = _lifted(data, bands)
    if old in (SCHEMA, SCHEMA_V17):         # (a /17 holds no navigation row)
        return out, [], notes, []
    rows = [Binding.from_json(d) for d in out["bindings"]]
    kept, nav, more, seeded = navigation(rows, fresh=fresh)
    return {**out, "bindings": [b.to_json() for b in kept]}, nav, [*notes, *more], seeded


# the panel's factory keys an older table held as rows of its own: a table
# without one had it taken out, and the panel's table is left without it
OLD_PANEL_KEYS = frozenset({"key:H"})


def navigation(rows: list[Binding], *, fresh: bool = False
               ) -> tuple[list[Binding], list[navtable.Row], list[str], list[str]]:
    """An older table's rows split: the engine's, and the panel's own — every
    row on a navigation target (`navtable.TARGETS`, by the ids the targets
    had as params, so a ``set`` on ``ui.page`` keeps its index) with an op
    the panel acts on (`navtable.OPS`; any other is dropped and said). The
    factory key row the app dropped at each load (`RETIRED_KEY`) is dropped
    too. The panel's table has, beside the rows moved, each factory key of
    the panel's that no older table held as a row (any but `OLD_PANEL_KEYS`;
    `fresh`: every one) where no row of either table holds its chord.
    Returns (the engine's rows, the panel's whole table, a note per row
    moved or dropped, a note per factory key the panel has)."""
    (retired, why) = RETIRED_KEY
    kept: list[Binding] = []
    nav: list[navtable.Row] = []
    notes: list[str] = []
    for b in rows:
        if b.enabled and (b.source, b.target, b.op, b.value) == retired:
            notes.append(f"dropped {b.source} → {b.target} ({why})")
        elif b.target not in navtable.TARGETS:
            kept.append(b)
        elif b.op not in navtable.OPS:
            notes.append(f"dropped {b.source} → {b.target} ({b.op}): the panel's navigation "
                         f"takes {', '.join(navtable.OPS)}")
        else:
            nav.append(navtable.Row(b.source, b.target, b.op, b.value,
                                  "led" if b.feedback == "led" else None, b.layer, b.enabled,
                                  b.on, b.off))
            notes.append(f"moved {b.source} → {b.target} to the panel's table")
    chords = {(b.key_name.upper(), b.modifiers) for b in kept if b.scheme == "key"}
    chords |= {k for r in nav if (k := r.key) is not None}
    used = {b.source for b in kept} | {r.source for r in nav}
    seeded: list[str] = []
    for r in navtable.factory():
        k = r.key
        if k is None or (r.source in OLD_PANEL_KEYS and not fresh):
            continue
        if r.source in used or k in chords:
            continue
        nav.append(r)
        chords.add(k)
        seeded.append(f"the panel has {r.source} → {r.target} (its factory keys)")
    return kept, nav, notes, seeded


def _lifted(data: dict, bands: list[str] | None = None) -> tuple[dict, list[str]]:
    """`migrate`'s lift of the rows, the panel's still among them. A ``/16``
    or ``/17`` table is today's but for those rows and its rows on the hands
    ids (`hands_ids`): read as it is, those renamed or dropped."""
    if isinstance(data, dict) and data.get("schema") == SCHEMA:
        return data, []                     # (today's: nothing to lift)
    if isinstance(data, dict) and data.get("schema") in (SCHEMA_V16, SCHEMA_V17):
        rows, notes = hands_ids([read_row(d) for d in data.get("bindings") or []])
        return {**data, "schema": SCHEMA, "bindings": [b.to_json() for b in rows]}, notes
    if not isinstance(data, dict):
        raise TypeError("not a bindings table")
    schema = data.get("schema")
    if schema not in (*OLD_SCHEMAS, SCHEMA):
        raise ValueError(f"unknown schema {schema!r}")
    if schema in READ_AS_THEY_WERE:
        # a /4, /5 or /6 the app read as it was: only its ids move, every row as
        # the user left it (a relearned factory control is no old factory row)
        rows, notes = id_rule([read_row(d) for d in data.get("bindings") or []])
        rows, more = shape_ids(rows)
        notes += more
        rows, more = pattern_ids(rows)
        notes += more
        rows, more = camera_ids(rows)
        notes += more
        rows, more = instance_ids(rows)
        notes += more
        rows, more = handmask_ids(rows)
        notes += more
        rows, more = picture_ids(rows)
        notes += more
        rows, more = analyzer_ids(rows)
        notes += more
        rows, more = freed_keys(rows)
        notes += more
        rows, more = slot_ids(rows)
        notes += more
        rows, more = pose_ids(rows)
        notes += more
        rows, more = output_ports(rows)
        notes += more
        rows, more = hands_ids(rows)
        notes += more
        rows, retapered = retaper_rows(data, rows)
        units = data.get(UNITS_KEY)
        out = {**data, "schema": SCHEMA, "bindings": [b.to_json() for b in rows],
               UNITS_KEY: {**(units if isinstance(units, dict) else {}),
                           DEPTH_UNIT: DEPTH_TAPER}}
        if routing.refusal(out) is None:
            return out, [*retapered, *notes]
    profile = str(data.get("profile") or "apc40")
    rows = [read_row(d) for d in data.get("bindings") or []]
    notes: list[str] = []
    if schema in (SCHEMA_V1, None):
        rows, more = migrate_v1(rows)
        notes += more
    rows, more = retaper_rows(data, rows)
    notes += more
    if schema in (SCHEMA_V1, SCHEMA_V2, None) and any(b.is_midi for b in rows):
        rows, more = sort_layers(rows, profile)
        notes += more
    if schema not in (*READ_AS_THEY_WERE, SCHEMA):
        rows, more = old_words(rows)
        notes += more
    rows, more = renamed_params(rows, bands)
    notes += more
    rows, more = id_rule(rows)
    notes += more
    # a scale on the old analyzer's drive is the desk's analyzer's before
    # scales are settled, which keeps only a shared meta one
    rows = [replace(b, scale=analyzerids.desk(b.scale)) for b in rows]
    notes += migrate_scales(rows, macros_of(data.get("macros")))
    rows, more = drop_latches(rows)
    notes += more
    rows, more = remap_old_rows(rows, profile, _pad_layout(data))
    notes += more
    rows, more = shape_ids(rows)
    notes += more
    rows, more = pattern_ids(rows)
    notes += more
    rows, more = camera_ids(rows)
    notes += more
    rows, more = instance_ids(rows)
    notes += more
    rows, more = handmask_ids(rows)
    notes += more
    rows, more = picture_ids(rows)
    notes += more
    rows, more = analyzer_ids(rows)
    notes += more
    rows, more = slot_ids(rows)
    notes += more
    rows, more = pose_ids(rows)
    notes += more
    rows, more = output_ports(rows)
    notes += more
    rows, more = hands_ids(rows)
    notes += more
    kept = []
    for b in rows:
        if is_meta_row(b):
            kept.append(b)
        else:
            notes.append(f"dropped {b.source} → {b.target} ({b.op}): a loadable patch's "
                         "row; the file keeps the meta controller's rows only")
    for k in PATCH_KEYS:
        if data.get(k):
            notes.append(f"dropped the file's {k}: a loadable patch's")
    kept, dropped = referee(kept)
    notes += [f"dropped {b.source} → {b.target}: {why}" for b, why in dropped]
    out: dict[str, Any] = {"schema": SCHEMA, "profile": profile,
                           "bindings": [b.to_json() for b in kept]}
    if "sinks_seeded" in data:
        out["sinks_seeded"] = data["sinks_seeded"]
    units = data.get(UNITS_KEY)
    out[UNITS_KEY] = {**(units if isinstance(units, dict) else {}), DEPTH_UNIT: DEPTH_TAPER}
    return out, notes


def retaper_rows(data: dict, rows: list[Binding]) -> tuple[list[Binding], list[str]]:
    """The file's own `rows`, read into today's ops (`read_row`, `migrate_v1`),
    with each depth onto a retapered effect param measured along its taper
    (`retaper_depths`, against the file's ``values`` and ``units``): the rows
    as they are when the file is marked. Called before any factory row is
    seeded, since those are in today's units. Returns (rows, a note per row
    that moved)."""
    doc: dict[str, Any] = {"bindings": [b.to_json() for b in rows]}
    for k in ("values", UNITS_KEY):
        if k in data:
            doc[k] = data[k]
    out, moved = retaper_depths(doc, fx_files())
    if not moved:
        return rows, []
    return [read_row(d) for d in out["bindings"]], moved


def from_midi_map(data: dict, profile: str = "apc40", bands: list[str] | None = None
                  ) -> tuple[dict, list[navtable.Row], list[str]]:
    """midi.py's version-1 ``midi_map.json`` as a ``/17`` document and the
    panel's rows: the factory table's keys and pad with the old map's rows in
    place of its MIDI part, sorted into the desk's layers, then `lift`ed, the
    panel given its factory keys. A knob the old map had off the factory's is
    a patch-layer row, which the file does not keep."""
    profile = str(data.get("profile") or profile)
    rows = [read_row(d) for d in data.get("bindings") or []]
    for b in rows:
        b.layer = None
    rows, retapered = retaper_rows(data, rows)
    factory = routing.Bindings.factory(profile)
    doc = {"schema": SCHEMA_V2, "profile": profile, PAD_LAYOUT_KEY: PAD_LAYOUT_NEWEST,
           UNITS_KEY: {DEPTH_UNIT: DEPTH_TAPER},
           "bindings": [*(b.to_json() for b in factory.bindings if not b.is_midi),
                        *(b.to_json() for b in rows)]}
    out, nav, notes = lift(doc, bands, fresh=True)
    return out, nav, [f"read {len(rows)} rows from {MIDI_MAP}", *retapered, *notes]


@dataclass
class Move:
    """One machine's ``bindings.json`` on its way to ``/17``, and the panel's
    ``navigation.json`` beside it."""

    path: Path                 # the file written
    source: Path               # the file read: `path`, or the old midi_map.json
    old: str                   # the schema read, for the backup's name
    text: str                  # what is written
    notes: list[str]
    # the panel's file, written first; None: left as it is, or not made
    nav_text: str | None = None


def _version(schema: Any) -> str:
    return str(schema).rpartition("/")[2] if isinstance(schema, str) else "1"


def _text(doc: dict) -> str:
    """`doc` as the app writes it, read back through the app's reader: a
    fixed point, or ValueError."""
    text = routing.Bindings.from_json(doc).dumps()
    again = routing.Bindings.from_json(json.loads(text)).dumps()
    if again != text:
        raise ValueError("the migrated table is not a fixed point of the app's reader")
    return text


def plan(home: Path, library: Path | None = None,
         moves: Iterable[tuple[Path, Path, bytes]] = ()) -> Move | None:
    """What this machine's ``bindings.json`` needs: None when it is current
    or there is none (and no old MIDI map). `library`: where the band presets
    are listed (`band_presets`), with the tool's planned `moves` over them.
    Raises ValueError for a file this tool can't read."""
    path = home / routing.FILE
    if path.is_file():
        data = json.loads(path.read_text())
        if not owed(data):
            return None
        doc, nav, notes = lift(data, band_presets(library, moves))
        nav_text, more = _nav_text(home, nav, _profile(doc))
        return Move(path, path, _version(data.get("schema")), _text(doc), [*notes, *more],
                    nav_text)
    old, profile = midi_map_of(home)
    if old.is_file():
        doc, nav, notes = from_midi_map(json.loads(old.read_text()), profile,
                                        band_presets(library, moves))
        nav_text, more = _nav_text(home, nav, _profile(doc))
        return Move(path, old, "midi", _text(doc), [*notes, *more], nav_text)
    return None


def _profile(doc: dict) -> str:
    return str(doc.get("profile") or "apc40")


def _nav_text(home: Path, rows: list[navtable.Row], profile: str = "apc40"
              ) -> tuple[str | None, list[str]]:
    """The panel's ``navigation.json`` for its table to be `rows`: that
    table's differences from the factory's for `profile`
    (`navtable.differences`), a factory row the table is without switched
    off, written as the app reads it and checked to be a fixed point of its
    reader. None where there are no differences and the machine has no
    file: none is made. Where the machine has one already, its own rows
    stand first and a row of `rows` only on a source they leave free.
    Raises ValueError for a file there the app would not read."""
    have: list[navtable.Row] = []
    notes: list[str] = []
    there = home / navtable.FILE
    if there.is_file():
        data = json.loads(there.read_text())
        why = navtable.refusal(data)
        if why is not None:
            raise ValueError(f"{there}: {why}")
        have = [navtable.Row.from_json(d) for d in data["bindings"]]
        for r in rows:
            mine = [h for h in have if navtable.on_source(h, r)]
            if mine and r not in mine:
                notes.append(f"kept {there.name}'s own row on {r.source} over {r.target}")
        rows = [r for r in rows if not any(navtable.on_source(h, r) for h in have)]
    table = [*have, *rows]
    out = navtable.differences(table, profile)
    notes += [f"switched off the panel's factory {r.source} → {r.target} in {navtable.FILE}: "
              "the older table had no such row, or holds the key"
              for r in out if r not in table]
    if not out and not have:
        return None, notes
    text = navtable.dumps(out)
    data = json.loads(text)
    if navtable.refusal(data) is not None or navtable.dumps(
            navtable.Row.from_json(d) for d in data["bindings"]) != text:
        raise ValueError(f"the panel's {navtable.FILE} is not a fixed point of the app's reader")
    if navtable.differences(navtable.merged(out, profile), profile) != out:
        raise ValueError(f"the panel's {navtable.FILE} does not read back as the table it was "
                         "written for")
    return text, notes


def band_presets(library: Path | None, moves: Iterable[tuple[Path, Path, bytes]] = ()
                 ) -> list[str] | None:
    """The library's band presets in its list order, what ``band.preset``
    picks by place; None with no library there. Read only, nothing of the
    library made: the files in ``patches/band/``, with `moves` (the tool's
    planned (from, to, bytes) writes) laid over them, each listed by its own
    ``name`` (else its stem) and sorted with case folded, as `Library.list`
    lists a group (`library.listed`). Two files of one name: the one whose
    stem is the name's slug keeps it, the other is listed by its stem."""
    if library is None or not library.is_dir():
        return None
    folder = library / "patches" / BAND_GROUP
    docs: dict[str, Any] = {}
    for p in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            docs[p.name] = json.loads(p.read_text())
        except (OSError, ValueError):
            docs[p.name] = None
    for _src, dest, data in moves:
        if dest.parent == folder:
            docs[dest.name] = json.loads(data)
    names: dict[str, str] = {}               # listed name → the file it is
    for file, doc in sorted(docs.items()):
        stem = file[:-5]
        name = str((doc.get("name") if isinstance(doc, dict) else None) or stem)
        prev = names.get(name)
        if prev is None:
            names[name] = file
            continue
        keep, other = ((prev, file) if prev[:-5] == slug(name)
                       else (file, prev) if stem == slug(name)
                       else tuple(sorted((prev, file))))
        names[name] = keep
        names.setdefault(other[:-5], other)
    return listed({name: folder / file for name, file in names.items()})


def midi_map_of(home: Path) -> tuple[Path, str]:
    """Where this machine's old MIDI map is, and the profile its rows were
    written for when the map names none: the config's `[midi] map` and
    `profile`, else its first MIDI `[[devices]]` entry's, a relative map
    against the config's folder; else ``midi_map.json`` beside it, APC40."""
    import tomllib

    cfg = home / "config.toml"
    try:
        data = tomllib.loads(cfg.read_text()) if cfg.is_file() else {}
    except (OSError, tomllib.TOMLDecodeError):
        data = {}
    devices = data.get("devices")
    tables = [data.get("midi")] + [e for e in (devices if isinstance(devices, list) else ())
                                   if isinstance(e, dict) and e.get("kind") == "midi"]
    midi = next((t for t in tables if isinstance(t, dict)), {})
    name = midi.get("map") if isinstance(midi.get("map"), str) and midi.get("map") else MIDI_MAP
    profile = midi.get("profile") if isinstance(midi.get("profile"), str) else "apc40"
    old = Path(name).expanduser()
    return (old if old.is_absolute() else home / old), profile or "apc40"


def survey(home: Path, library: Path | None = None,
           moves: Iterable[tuple[Path, Path, bytes]] = ()
           ) -> tuple[Move | None, list[str], list[str]]:
    """`plan` for a run of the tool: the move, the lines that say what it
    does, and the problems (a file this tool can't read is one, and no
    move)."""
    try:
        move = plan(home, library, list(moves))
    except (OSError, ValueError, TypeError, KeyError) as e:
        return None, [], [f"{home / routing.FILE}: not migrated — {e}"]
    if move is None:
        return None, [], []
    head = (f"{move.path.name}: {move.source.name} ({move.old}) → {SCHEMA}"
            f"{f' and {navtable.FILE}' if move.nav_text is not None else ''}, ")
    said = [f"{head}{len(move.notes)} change(s)", *(f"  {note}" for note in move.notes)]
    return move, said, []


def backup(path: Path, schema: str) -> Path | None:
    """The file as it is, kept beside itself before a rewrite:
    ``<file>.bak-v<schema>`` the first time, ``<file>.bak-v<schema>-<stamp>``
    when that name is taken, so nothing already there is ever overwritten.
    Returns the path written, None when no copy could be made."""
    bak = path.with_name(f"{path.name}.bak-v{schema}")
    if bak.exists():
        stamp = time.strftime("%Y%m%d-%H%M%S")
        bak = path.with_name(f"{path.name}.bak-v{schema}-{stamp}")
        n = 1
        while bak.exists():
            n += 1
            bak = path.with_name(f"{path.name}.bak-v{schema}-{stamp}-{n}")
    try:
        with open(bak, "xb") as f:
            f.write(path.read_bytes())
    except OSError as e:
        print(f"backup: no backup of {path}: {e}", file=sys.stderr)
        return None
    return bak


def write(move: Move) -> list[str]:
    """Write `move`: the panel's ``navigation.json`` first, then the table,
    each file there kept first (`backup`), and nothing written without that
    copy. A table left old after its panel file was written lifts again to
    the same (`_nav_text` keeps the panel's rows). Returns the problems, in
    words."""
    if move.nav_text is not None:
        nav = move.path.with_name(navtable.FILE)
        old = navtable.SCHEMA.rpartition("/")[2]
        if nav.exists() and nav.read_text() != move.nav_text and backup(nav, old) is None:
            return [f"{nav}: not migrated — no backup could be made"]
        said = _replace(nav, move.nav_text)
        if said:
            return said
    if move.path.exists() and backup(move.path, move.old) is None:
        return [f"{move.path}: not migrated — no backup could be made"]
    return _replace(move.path, move.text)


def _replace(path: Path, text: str) -> list[str]:
    """`text` over `path` by a temp file renamed: a crash leaves no half file."""
    tmp = path.with_name(f".{path.name}.migrate-{time.time_ns()}.tmp")
    try:
        tmp.write_text(text)
        tmp.replace(path)
    except OSError as e:
        return [f"{path}: not migrated — {e}"]
    finally:
        tmp.unlink(missing_ok=True)
    return []
