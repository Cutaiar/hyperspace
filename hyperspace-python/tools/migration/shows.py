"""Old shows: a ``hyperspace.project/2`` or ``/3`` as its install file,
what an old show held that a loadable patch from before it moved into
the patch takes (`loadables.Show`), and an install file's tuning in
today's ids (`install_tidy`).

The app reads ``hyperspace.install/2`` only, and only today's ids in it; a
``hyperspace.install/1`` is the same file in older ids (`install_tidy`). A
show's first write by an older build kept what it dropped beside it
(``<file>.bak-v2-eye``, ``<file>.bak-v2-look``); `kept_eye` and `kept_look`
read those copies.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from hyperspace import motion
from hyperspace.graph import BusCuts
from hyperspace.library import (
    INSTALL_KIND,
    INSTALL_SCHEMA,
    LAYOUT,
    TUNING,
    LibraryError,
    read_layout,
)

from . import analyzerids, cameraids, patternids, shapeids
from .graphmigrate import CAMERA_NODES, EYE_IDS, is_look_id
from .loadables import Show

PROJECT_KIND = "hyperspace.project"
PROJECT_SCHEMA = f"{PROJECT_KIND}/3"
PROJECT_V2 = f"{PROJECT_KIND}/2"
# a `/2` show's own wires (`graph.BusCuts`), each loadable patch's bus cuts now
RIG = "rig"
# the copies an older build kept beside a show before the first write that
# dropped its eye, and before the first write of a `/2` as `/3`
EYE_BACKUP = "2-eye"
LOOK_BACKUP = "2-look"
# a `/2` show less what each loadable patch holds now; a `/1` is refused
MIGRATIONS: dict[tuple[str, int], Any] = {
    (PROJECT_KIND, 2): lambda doc: show_without_look(doc) or dict(doc),
}
CURRENT = {PROJECT_KIND: 3}
# an install file before the old analyzer was a device: its tuning, modules and
# layout may name it by bare ids, and `install_tidy` lifts it to `INSTALL_SCHEMA`
INSTALL_V1 = f"{INSTALL_KIND}/1"
# the stick spring's shared meta params in an older build — a natural frequency
# and a damping ratio — and today's perceptual knobs they become (`renamed_tuning`)
PAD_FEEL_OLD = ("desk.pad.hz", "desk.pad.damp")
PAD_FEEL_NEW = ("desk.pad.duration", "desk.pad.bounce")
# the room's mirror the hands follow, under its old id and today's (the tracker's)
MIRROR_OLD, MIRROR = "ghost.mirror", "hands.mirror"
# what an old show held of the hands' look under their old group, which a
# loadable patch carries (and a later hands node's `ghost.<n>.mirror`, no param)
GHOST_PREFIX = "ghost."
# what an install's tuning never holds: the nudge (not saved: a nudge does not
# come back at launch)
UNSAVED = ("tempo.nudge",)
# the analyzer's old scene group (`scene.select`, `scene.reset_all`): gone, its
# preset opened by `band.preset`, which no install stores
SCENE_PREFIX = "scene."
# the module groups whose presets are gone: never in an install's `modules`
# (`master`: the old analyzer's drive, dynamics and trim, an analyzer device's now)
RETIRED_GROUPS = ("fx", "hands", "dream", "master")
# …and the groups an install's `modules` never names: those, and the old scene's
NO_INSTALL_MODULES = (*RETIRED_GROUPS, "scene")


def renamed_tuning(session: dict) -> dict:
    """A show's session with the stick spring's old values (`PAD_FEEL_OLD`) as
    today's `desk.pad.duration` and `desk.pad.bounce`, each on its own and
    exactly (`motion.spring_feel`), and the room's mirror under its old id
    (`ghost.mirror`) as the tracker's `hands.mirror`; a value the session
    already holds under today's id wins, one that is no number is dropped.
    The session given is left as it is."""
    if MIRROR_OLD in session:
        session = {**{k: v for k, v in session.items() if k != MIRROR_OLD},
                   MIRROR: session.get(MIRROR, session[MIRROR_OLD])}
    if not any(k in session for k in PAD_FEEL_OLD):
        return session
    out = {k: v for k, v in session.items() if k not in PAD_FEEL_OLD}
    for part, (old, new) in enumerate(zip(PAD_FEEL_OLD, PAD_FEEL_NEW)):
        if old not in session or new in out:
            continue
        try:
            v = float(session[old])
        except (TypeError, ValueError):
            continue
        out[new] = motion.spring_feel(v, 1.0)[0] if part == 0 else motion.spring_feel(1.0, v)[1]
    return out


def saved_tuning(session: dict) -> dict:
    """A tuning less what a save does not write: `UNSAVED`, every ``scene.*``
    id (`SCENE_PREFIX`), and every ``ghost.*`` id an old show held (the
    hands' look, a loadable patch's; ``ghost.<n>.mirror``, no param)."""
    return {pid: v for pid, v in session.items()
            if pid not in UNSAVED and not pid.startswith((SCENE_PREFIX, GHOST_PREFIX))}


def install_tidy(doc: dict, band_layout=None) -> dict | None:
    """An install file (`INSTALL_V1` or `INSTALL_SCHEMA`) as an
    `INSTALL_SCHEMA` file in today's ids: its tuning
    renamed (`renamed_tuning`) and less what no save writes (`saved_tuning`),
    the old analyzer's settings, band module and node the `analyzer`
    device's (`analyzerids.install`; `band_layout(name)` a band preset's
    layout by name, from the library),
    the retired module groups and the old scene out of `modules` (`NO_INSTALL_MODULES`),
    the camera node out of
    its `layout` (either id, `CAMERA_NODES`: the camera is the look's) and
    the shape's and the faces pattern's canvas ids `shape.1` and `pattern.1`
    there (`shapeids.rename`, `patternids.rename`, `cameraids.rename`). None
    when there is nothing to change (or `doc` is no install file)."""
    if not isinstance(doc, dict) or doc.get("schema") not in (INSTALL_V1, INSTALL_SCHEMA):
        return None
    out = {**doc, "schema": INSTALL_SCHEMA}
    tuning = doc.get(TUNING)
    if isinstance(tuning, dict):
        out[TUNING] = saved_tuning(renamed_tuning(dict(tuning)))
    modules = doc.get("modules")
    if isinstance(modules, dict):
        out["modules"] = {g: m for g, m in modules.items() if g not in NO_INSTALL_MODULES}
    layout = doc.get(LAYOUT)
    if isinstance(layout, dict) and any(k in layout for k in CAMERA_NODES):
        rest = {k: v for k, v in layout.items() if k not in CAMERA_NODES}
        if rest:
            out[LAYOUT] = rest
        else:
            out.pop(LAYOUT)
    if isinstance(out.get(LAYOUT), dict):
        out[LAYOUT] = {cameraids.rename(patternids.rename(shapeids.rename(k))): v
                       for k, v in out[LAYOUT].items()}
    out = analyzerids.install(out, band_layout)
    return None if out == doc else out


def show_without_eye(doc: dict) -> dict | None:
    """A show file's document without what the loadable patches hold —
    the eye in its `session` (`EYE_IDS`) and the camera node's position in
    its `layout` (``render:camera``, or the old canvas id ``render:eye``); None
    when it holds neither (nothing to rewrite). Pure: tools/migrate_library.py's step over the shows."""
    session = doc.get("session")
    layout = doc.get(LAYOUT)
    eye = isinstance(session, dict) and any(k in session for k in EYE_IDS)
    cam = isinstance(layout, dict) and any(k in layout for k in CAMERA_NODES)
    if not (eye or cam):
        return None
    out = dict(doc)
    if eye:
        out["session"] = {k: v for k, v in session.items() if k not in EYE_IDS}
    if cam:
        rest = {k: v for k, v in layout.items() if k not in CAMERA_NODES}
        if rest:
            out[LAYOUT] = rest
        else:
            out.pop(LAYOUT)
    return out


def _look_ids(session: dict) -> list[str]:
    """The ids of a `/2` show's session that are a loadable patch's:
    the hands' and the clouds' looks (`graphmigrate.is_look_id`, the
    one set `ten` hands on — `ghost.mirror` stays the room's). Any other id
    a show held stays the show's (the eye has its own road)."""
    return [k for k in session if is_look_id(k)]


def show_look(doc: Any) -> tuple[dict[str, Any], BusCuts]:
    """What a `/2` show held of the look: the hands' and the
    clouds' values in its `session` (`_look_ids`) and its bus cuts (`rig`,
    `graph.BusCuts`) — ({}, no cut) for neither, and for any `/3`. The one
    reader: `kept_look`, `show_of` and the migration tool ask it."""
    if not isinstance(doc, dict) or doc.get("schema") not in (PROJECT_V2, None):
        return {}, BusCuts()
    session = doc.get("session")
    session = session if isinstance(session, dict) else {}
    return ({k: session[k] for k in _look_ids(session)}, BusCuts.read(doc.get(RIG)))


def show_without_look(doc: dict) -> dict | None:
    """A `/2` show's document as its `/3`: the schema, without
    its bus cuts (`rig`) and without the look's ids in its `session`
    (`_look_ids`); None for a document that is not `/2` (nothing to
    rewrite). The eye is `show_without_eye`'s. Pure: the version step a
    load reads an old show through, and tools/migrate_library.py's."""
    if not isinstance(doc, dict) or doc.get("schema") != PROJECT_V2:
        return None
    out = dict(doc)
    out["schema"] = PROJECT_SCHEMA
    out.pop(RIG, None)
    session = doc.get("session")
    if isinstance(session, dict):
        drop = set(_look_ids(session))
        out["session"] = {k: v for k, v in session.items() if k not in drop}
    return out


def migrate_doc(doc: dict, kind: str = PROJECT_KIND) -> dict:
    """Lift a file to the current version of its kind, or refuse it — a
    show (``hyperspace.project``), the one kind it serves."""
    schema = doc.get("schema")
    if kind not in CURRENT:
        raise LibraryError(f"no ladder for {kind} here")
    if not isinstance(schema, str) or "/" not in schema:
        raise LibraryError(f"no schema (expected {kind}/{CURRENT[kind]})")
    k, _, v = schema.rpartition("/")
    if k != kind or not v.isdigit():
        raise LibraryError(f"schema {schema!r} is not a {kind}")
    version = int(v)
    while version < CURRENT[kind]:
        step = MIGRATIONS.get((kind, version))
        if step is None:
            raise LibraryError(f"no migration from {schema}")
        doc = step(doc)
        version += 1
        doc["schema"] = f"{kind}/{version}"
    if version > CURRENT[kind]:
        raise LibraryError(f"{schema} is newer than this build ({kind}/{CURRENT[kind]})")
    return doc


def install_doc(show: dict, band_layout=None) -> dict:
    """A show's document (any rung this build reads) as its install file: the
    tuning, `modules`, the bank, `startup` and `layout`, in today's ids
    (`install_tidy`). What a `/2` held of the look and the eye are the loadable
    patches' by now, so they stay behind. An install file is itself, tidied.
    Pure: tools/migrate_library.py's step."""
    if show.get("schema") in (INSTALL_V1, INSTALL_SCHEMA):
        return install_tidy(show, band_layout) or dict(show)
    doc = show_without_look(show) or show
    doc = show_without_eye(doc) or doc
    out: dict[str, Any] = {"schema": INSTALL_SCHEMA, "name": doc.get("name") or ""}
    if doc.get("note"):
        out["note"] = doc["note"]
    session: Any = doc.get("session")
    out.update({"startup": doc.get("startup"), "bank": list(doc.get("bank") or []),
                TUNING: dict(session or {}),
                "modules": dict(doc.get("modules") or {})})
    if doc.get(LAYOUT):
        out[LAYOUT] = doc[LAYOUT]
    return install_tidy(out, band_layout) or out


def show_eye(doc: Any) -> tuple[dict[str, Any], list[float] | None]:
    """What a show document kept of the camera: the eye in its
    `session` (`EYE_IDS`) and the camera node's GRAPH position in its
    `layout` (either id, `CAMERA_NODES`) — ({}, None) for neither. The one
    reader of a show's camera: `kept_eye`, `show_of` and the migration tool
    ask it."""
    if not isinstance(doc, dict):
        return {}, None
    session = doc.get("session")
    session = session if isinstance(session, dict) else {}
    layout, _ = read_layout(doc.get(LAYOUT))
    at = next((layout[k] for k in CAMERA_NODES if k in layout), None)
    return ({pid: session[pid] for pid in EYE_IDS if pid in session},
            list(at) if at is not None else None)


# (path, the folder's state) → what `kept_eye` found there: a show opened
# again finds it with one stat, not a glob and a parse (review 3.5)
_KEPT_EYES: dict[tuple[str, int], tuple[dict[str, Any], list[float] | None]] = {}


def kept_eye(path: Path) -> tuple[dict[str, Any], list[float] | None]:
    """The eye (and the camera's GRAPH position) a show's ``.bak-v2-eye``
    copy kept — the oldest copy that holds an eye (`show_eye`) — or ({},
    None): what an old show's `session` held before its first write on
    this build dropped it (`MetaState.write`). Remembered per
    show file and its folder's state (a new backup changes the folder), so
    a show from this build — which has no such copy — costs a stat."""
    try:
        key = (str(path), path.parent.stat().st_mtime_ns)
    except OSError:
        return {}, None
    hit = _KEPT_EYES.get(key)
    if hit is not None:
        return dict(hit[0]), hit[1]
    found: tuple[dict[str, Any], list[float] | None] = ({}, None)
    # (a /2 show the tool rewrote as /3 kept itself as `.bak-v2-look`)
    baks = [*sorted(path.parent.glob(f"{path.name}.bak-v{EYE_BACKUP}*")),
            *sorted(path.parent.glob(f"{path.name}.bak-v{LOOK_BACKUP}*"))]
    for bak in baks:
        try:
            eye, at = show_eye(json.loads(bak.read_text()))
        except (OSError, ValueError):
            continue
        if eye:
            found = (eye, at)
            break
    _KEPT_EYES[key] = found
    return dict(found[0]), found[1]


_KEPT_LOOKS: dict[tuple[str, int], tuple[dict[str, Any], BusCuts]] = {}


def kept_look(path: Path) -> tuple[dict[str, Any], BusCuts]:
    """What a show's ``.bak-v2-look`` copy kept of the look (`show_look`)
    — the oldest copy — or ({}, no cut): a `/2` show whose first write on
    this build made it `/3` still hands its old look to the loadable patches before
    `/10`, until the tool writes it into them. Remembered per
    show file and its folder's state, as `kept_eye`."""
    try:
        key = (str(path), path.parent.stat().st_mtime_ns)
    except OSError:
        return {}, BusCuts()
    hit = _KEPT_LOOKS.get(key)
    if hit is not None:
        return dict(hit[0]), hit[1]
    found: tuple[dict[str, Any], BusCuts] = ({}, BusCuts())
    for bak in sorted(path.parent.glob(f"{path.name}.bak-v{LOOK_BACKUP}*")):
        try:
            found = show_look(json.loads(bak.read_text()))
        except (OSError, ValueError):
            continue
        break
    _KEPT_LOOKS[key] = found
    return dict(found[0]), found[1]


def show_of(doc: Any, path: Path | None = None) -> Show:
    """What show document `doc` (the file at `path`, whose backups are
    read too) hands an old loadable patch: its eye and camera position, its
    look and bus cuts."""
    eye, at = show_eye(doc)
    look, cuts = show_look(doc)
    if path is not None and not eye:
        eye, kept_at = kept_eye(path)
        at = at if at is not None else kept_at
    if path is not None and not look and not cuts.cut:
        look, cuts = kept_look(path)
    return Show(eye=eye, camera_at=at, look=look, cuts=cuts)
