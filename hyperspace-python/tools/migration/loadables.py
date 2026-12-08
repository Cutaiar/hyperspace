"""A whole loadable patch, of any schema the ladder knows, as its
``hyperspace.loadable/27``.

`migrate` runs, in order, what the app's load ran on an old file before it
read only the current schema:

1. the look-back's per-frame ids read as 60 Hz frames, written in seconds
   (`echo_seconds`, said);
2. `camera.pan` in world units, for a file with no `units` marker
   (`pan_world`, silent);
3. the palette's old ids as its slice (`palettecompat.palette_slice`);
4. the depths onto the effects' retapered params measured along their
   tapers, for a file with no depth marker (`retaper.retaper_depths`, said);
5. an old GRAPH layout in the wired frame's canvas ids
   (`graphmigrate.renamed_layout`), before the ladder reads a bare
   `render:hands` as a wired frame's hands node;
6. the one ladder, `graphmigrate.forward`: the free graph, the wired frame,
   the eye, the look, the kind, the slots, the clouds, the backdrops as
   composites, then the retired Hue cycle, look-back and dream as their parts,
   the shape's names and state (`shapeids.loadable`), the faces pattern's
   names (`patternids.loadable`), each scene's camera node
   (`cameraids.loadable`), each geometry's copies as an instancing node
   (`instanceids.loadable`), a hand mask's chosen camera as a wire
   into its `camera` (`handmaskids.loadable`), then an output's picture mute
   as `output.<n>.picture` wherever a reference names it (`pictureids.document`),
   then the old analyzer's bare ids as the `analyzer` device's (`analyzerids.document`),
   each effect's first picture as its slot 1 (`slotids.document`),
   each placed node's pose by its pose params and each spin by its
   quaternions (`poseids.document`), a saved dive's place along z and
   its turn in its shape's pose params (`diveids.document`), and every
   analyzer it reads a node of its own (`analyzernodes.loadable`);
7. a route's `scale` settled (`route_scales`, said);
8. the one bitmap file's ids (`bitmap_ids`, said), its alpha then named as
   the faces pattern's (`patternids.loadable`).

A file already at ``/27`` comes back as it is, but for the steps keyed on
its content: the retired Hue cycle, look-back and dream (`retired_words`),
the route scales and the bitmap ids. The result is the document
the app then loads (`hyperspace.headless.resave`); the app's own save of it
is what the tool writes.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass, field
from typing import Any

from hyperspace import schema
from hyperspace.geometry import pan_px_to_world
from hyperspace.graph import BusCuts
from hyperspace.params import (
    DEPTH_TAPER,
    DEPTH_UNIT,
    UNITS_KEY,
    is_scale_id,
)
from hyperspace.routing import Binding, macros_of

from . import analyzernodes, graphmigrate, patternids, poseids, retired, slotids
from .bindings import migrate_scales
from .lookback import FRAME_IDS, fade_depth, migrate_row, migrate_values
from .palettecompat import palette_slice
from .retaper import fx_files, retaper_depths

GRAPH_KEY = "graph"
# a file's pan before the shape's ids (`pan_world` reads it before `shapeids`
# renames it), and the marker that it is in world units
PAN_IDS = ("camera.pan.x", "camera.pan.y")
PAN_UNIT = "camera.pan"
LAYOUT_KEY = "layout"

# what the migration says when a file has no depth-units marker and its
# depths onto the effects' speed and amount params are rescaled as an old file's
# the one bitmap file's ids (`view.bmp_*`): gone, the faces read a media
# channel. Its alpha (the factory desk's knob 7) is the faces pattern's media
# alpha, by its id today (the file's own media alpha, by either id, wins)
BMP_PREFIX = "view.bmp_"
BMP_RENAMES = {"view.bmp_alpha": patternids.RENAMES["view.media_alpha"]}
_MEDIA_ALPHA = ("view.media_alpha", patternids.RENAMES["view.media_alpha"])
BMP_FILE = "view.bmp_file"
BMP_FILE_NOTE = "bitmap file {file} is no longer read: put it on a media channel"
RETAPER_NOTE = (f'no "{UNITS_KEY}" marker, so read as a file from before the effect '
                "tapers: {count} rescaled ({rows}). A file written by hand wants "
                f'"{UNITS_KEY}": {{{{"{DEPTH_UNIT}": "{DEPTH_TAPER}"}}}}')


@dataclass(frozen=True)
class Show:
    """What an old show held that a loadable patch from before it moved
    into the patch takes: the eye and the camera's GRAPH position (before
    `/9`), the hands' and clouds' looks and the bus cuts (before `/10`)."""

    eye: dict[str, Any] = field(default_factory=dict)
    camera_at: list[float] | None = None
    look: dict[str, Any] = field(default_factory=dict)
    cuts: BusCuts = field(default_factory=BusCuts)


@dataclass
class Migrated:
    """A migrated loadable patch: the document at ``/27``, the notes the
    migration said, the line saying it was migrated ("" for a file already
    current), and the look ids the show handed on (a leftover the graph does
    not declare is the show's, not the patch's)."""

    doc: dict
    notes: list[str] = field(default_factory=list)
    migrated: str = ""
    from_show: frozenset[str] = frozenset()


def retaper_note(moved: list[str]) -> str:
    """The note for the depths `retaper.retaper_depths` moved: every row, with its
    old and new depth, since a hand-written file's author meant the old number."""
    count = f"{len(moved)} depth" + ("s" if len(moved) != 1 else "")
    return RETAPER_NOTE.format(count=count, rows="; ".join(moved))


def pan_world(doc: dict) -> tuple[dict, bool]:
    """A document (a whole loadable patch, or a camera group patch) with its
    camera.pan in world units: a file without the `units` key stored
    logical px, which become world units through the default eye on the
    1080p screen (`geometry.pan_px_to_world`), so the shape sits where it
    did there. Only its values are converted: a route's or a desk row's
    depth and a macro base subscriber's from / to are fractions of the
    param's range. Returns (a copy, whether anything changed); the document
    itself when it is already in world units or names no pan value."""
    units = doc.get(UNITS_KEY)
    # a hand-edited non-object `units` is no marker: the pan is read in px
    if isinstance(units, dict) and units.get(PAN_UNIT) == "world":
        return doc, False
    values = doc.get("values")
    if not isinstance(values, dict) or not any(k in values for k in PAN_IDS):
        return doc, False
    out = copy.deepcopy(doc)
    changed = False
    for pid in PAN_IDS:
        v = out["values"].get(pid)
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            new = pan_px_to_world(v)
            changed |= new != v
            out["values"][pid] = new
    return out, changed


def echo_seconds(doc: dict) -> tuple[dict, list[str]]:
    """A loadable patch document with the look-back's per-frame ids read as 60 Hz
    frames and written in seconds (`lookback.FRAME_IDS`): its
    values, every route and desk row on one, a macro's base subscriber on
    one (its from / to converted too) and a depth subscriber naming such a
    route. Returns (a copy, a note per change); the document itself when
    it names none."""
    text = json.dumps(doc)
    if not any(k in text for k in FRAME_IDS):
        return doc, []
    out = copy.deepcopy(doc)
    values, notes = migrate_values(dict(out.get("values") or {}))
    if "values" in out:
        out["values"] = values
    for key in ("routes", "desk"):
        rows = []
        for row in out.get(key) or []:
            new, note = migrate_row(row, doc.get("values") or {}) \
                if isinstance(row, dict) else (row, None)
            if note:
                notes.append(f"{key}: {note}")
            rows.append(new)
        if key in out:
            out[key] = rows
    for mid, m in (out.get("macros") or {}).items():
        for s in (m.get("subs") or []) if isinstance(m, dict) else []:
            if not isinstance(s, dict):
                continue
            # a subscriber's from / to default to 0 and 1 (routing.Sub):
            # written out, so the converted ends are the file's own
            base = s.get("base")
            if base in FRAME_IDS:
                new, conv = FRAME_IDS[base]
                s["base"] = new
                for end, default in (("from", 0.0), ("to", 1.0)):
                    try:
                        s[end] = conv(s.get(end, default))
                    except (TypeError, ValueError):
                        notes.append(f"{mid}: base {base} {end} {s.get(end)!r} not a number")
                notes.append(f"{mid}: base {base} → {new}")
            dep = s.get("depth")
            if isinstance(dep, dict) and dep.get("target") in FRAME_IDS:
                old = dep["target"]
                dep["target"] = FRAME_IDS[old][0]
                notes.append(f"{mid}: depth on {old} → {dep['target']}")
                # the subscriber sets the route's depth: its ends move to
                # fade's units the way the route's own depth did
                if old == "dream.decay":
                    for end, default in (("from", 0.0), ("to", 1.0)):
                        d = fade_depth(s.get(end, default), dep.get("source"),
                                       doc.get("values") or {})
                        if d is None:
                            notes.append(f"{mid}: depth {end} {s.get(end)!r} not a number")
                        else:
                            s[end] = d
    return out, notes


def bitmap_ids(doc: dict) -> tuple[dict, list[str]]:
    """A document (a loadable patch or a patch) without the one bitmap file's
    ids (`BMP_PREFIX`): its values dropped — the alpha's kept as the media's
    (`BMP_RENAMES`) where the file does not name that already, and the file it
    named said (`BMP_FILE_NOTE`) — and every row, macro base and depth
    subscriber onto the alpha moved to the media's. Returns (a copy, the
    notes); the document itself when it names none."""
    if BMP_PREFIX not in json.dumps(doc):
        return doc, []
    out = copy.deepcopy(doc)
    notes: list[str] = []
    values = out.get("values")
    if isinstance(values, dict):
        kept: dict[str, Any] = {}
        for pid in [k for k in values if k.startswith(BMP_PREFIX)]:
            v = values.pop(pid)
            if pid in BMP_RENAMES:
                kept[BMP_RENAMES[pid]] = v
            elif pid == BMP_FILE and v:
                notes.append(BMP_FILE_NOTE.format(file=v))
        for pid, v in kept.items():
            if not any(k in values for k in _MEDIA_ALPHA):
                values[pid] = v
    for key in ("routes", "desk", "bindings"):
        for row in out.get(key) or []:
            if isinstance(row, dict) and row.get("target") in BMP_RENAMES:
                row["target"] = BMP_RENAMES[row["target"]]
    macros = out.get("macros")
    for m in (macros.values() if isinstance(macros, dict) else ()):
        for sub in (m.get("subs") or []) if isinstance(m, dict) else []:
            if not isinstance(sub, dict):
                continue
            if sub.get("base") in BMP_RENAMES:
                sub["base"] = BMP_RENAMES[sub["base"]]
            dep = sub.get("depth")
            if isinstance(dep, dict) and dep.get("target") in BMP_RENAMES:
                dep["target"] = BMP_RENAMES[dep["target"]]
    return (doc, []) if out == doc else (out, notes)


def retired_words(doc: dict, specs: graphmigrate.Specs) -> tuple[dict, list[str]]:
    """The ladder's last steps, which run on any version: Hue cycle as Hue
    turn and its bands, the look-back and the dream as their parts, and a
    wired frame's placements and echo entries left out
    (`graphmigrate.hue_turns`, `lookbacks`, `dreams`, `stale_entries`). Returns (the
    document, the notes); the document itself when it names none of them."""
    specs = {**graphmigrate.RETIRED_SPECS, **specs}
    out, notes = graphmigrate.hue_turns(doc)
    out, more = graphmigrate.lookbacks(out, specs)
    notes += more
    out, more = graphmigrate.dreams(out, specs)
    notes += more
    out, more = graphmigrate.stale_entries(out)
    return out, notes + more


def route_scales(doc: dict) -> tuple[dict, list[str]]:
    """The routes' `scale` settled (`bindings.migrate_scales`): on a macro, a
    depth subscriber of it; on any other param but a shared meta one,
    dropped. Returns (the document, the notes); the document itself when no
    route needs it."""
    rows = doc.get("routes") or []
    if not any(isinstance(r, dict) and r.get("scale") is not None
               and not is_scale_id(r["scale"]) for r in rows):
        return doc, []
    routes = [Binding.from_json(r) for r in rows]
    macros = macros_of(doc.get("macros"))
    notes = migrate_scales(routes, macros)
    out = dict(doc)
    out["routes"] = [b.to_json() for b in routes]
    out["macros"] = {mid: m.to_json() for mid, m in macros.items()}
    return out, notes


def is_current(doc: Any) -> bool:
    """Whether `doc` is already a ``hyperspace.loadable/27``."""
    return isinstance(doc, dict) and doc.get("schema") == schema.SAVE_SCHEMA


def migrate(doc: dict, *, specs: graphmigrate.Specs | None = None, files: dict | None = None,
            show: Show | None = None, clouds: tuple[str, ...] = (),
            analyzers: analyzernodes.Rig | None = None) -> Migrated:
    """`doc` (a loadable patch of any schema the ladder knows) as its
    ``/27``, a copy. `specs`: each effect file's `(@order, @mix)`
    (`graphmigrate.specs_of`; the shader folder's when None); `files`: the
    effect specs the depths are measured against (`retaper.fx_files`; the retired
    files' are added, `retired.with_retired`); `show`:
    what the old show held (`Show`); `clouds`: the environment's cloud devices'
    roles, what a file from before `/13` draws a point cloud for; `analyzers`:
    what the device list and the install held of each analyzer, what a file
    from before `/27` makes its analyzer nodes of (`analyzernodes.rig_of`). A file
    already current is returned untouched, with no note — unless it still
    names the retired Hue cycle, look-back or dream, whose parts are made
    as for an older file (`retired_words`), a route still has a scale to
    settle (`route_scales`), or it names the bitmap's ids (`bitmap_ids`). Any
    other schema is a ValueError, in words."""
    if specs is None:
        from hyperspace.fx import FxState
        specs = graphmigrate.specs_of(FxState())
    if is_current(doc):
        out, notes = retired_words(doc, specs)
        out, more = route_scales(out)
        notes += more
        out, more = bitmap_ids(out)
        notes += more
        if out is not doc:
            # (the bitmap's alpha is the faces pattern's media alpha: named as
            # today; the retired words' parts each effect's picture by its slot 1)
            out = poseids.document(slotids.document(patternids.loadable(out, notes)))
        if out == doc:
            return Migrated(doc)
        return Migrated(out, notes, f"{doc.get('schema')}: rewritten in today's words")
    if not schema.is_old(doc.get("schema")):
        raise ValueError(f"schema {doc.get('schema')!r} is no loadable patch this ladder knows")
    notes: list[str] = []
    out, converted = echo_seconds(doc)
    if converted:
        notes.append(f"look-back read in seconds ({converted[0]}"
                     + (f", +{len(converted) - 1}" if len(converted) > 1 else "") + ")")
    out, _ = pan_world(out)
    out, palette_notes = palette_slice(out)
    notes += palette_notes
    out, retapered = retaper_depths(
        out, retired.with_retired(files if files is not None else fx_files()))
    if retapered:
        notes.append(retaper_note(retapered))
    # an old canvas's ids first (`render:hands` its hands layer there),
    # before the ladder names a wired frame's bare hands by today's rule
    layout = out.get(LAYOUT_KEY)
    if isinstance(layout, dict):
        out[LAYOUT_KEY] = graphmigrate.renamed_layout(layout)
    show = show or Show()
    fwd = graphmigrate.forward(out, specs, eye=show.eye or None, camera_at=show.camera_at,
                               look=show.look or None, cuts=show.cuts, clouds=tuple(clouds),
                               analyzers=analyzers)
    out = dict(fwd.doc)
    notes += [*fwd.notes, *fwd.migrate_notes]
    out, more = route_scales(out)
    notes += more
    out, more = bitmap_ids(out)
    notes += more
    # (the bitmap's alpha is the faces pattern's media alpha: named as today)
    out = patternids.loadable(out, notes)
    out["schema"] = schema.SAVE_SCHEMA
    return Migrated(out, notes, fwd.migrated or f"{doc.get('schema')} migrated to "
                    f"{schema.SAVE_SCHEMA}", fwd.from_show)
