"""Old shows: a ``hyperspace.project/2`` or ``/3`` as its install file,
and what an old show held that a loadable patch from before it moved into
the patch takes (`loadables.Show`).

The app reads ``hyperspace.install/1`` only. A show's first write by an
older build kept what it dropped beside it (``<file>.bak-v2-eye``,
``<file>.bak-v2-look``); `kept_eye` and `kept_look` read those copies.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from hyperspace.graph import BusCuts
from hyperspace.library import (
    INSTALL_SCHEMA,
    LAYOUT,
    TUNING,
    LibraryError,
    read_layout,
    without_unsaved,
)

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


def show_without_eye(doc: dict) -> dict | None:
    """A show file's document without what the loadable patches hold —
    the eye in its `session` (`EYE_IDS`) and the camera node's position in
    its `layout` (``render:camera``, or the old canvas id ``render:eye``) —
    as `Install.write` would write it; None when it holds neither (nothing
    to rewrite). Pure: tools/migrate_library.py's step over the shows."""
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
    reader: `Install._take`, `kept_look`, `headless.show_seed` and the
    migration tool all ask it."""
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


def install_doc(show: dict) -> dict:
    """A show's document (any rung this build reads) as its install file: the
    tuning (`without_unsaved`), `modules`, the bank, `startup` and `layout`. What a `/2` held
    of the look and the eye are the loadable patches' by now, so they stay behind. An install
    file is itself. Pure: tools/migrate_library.py's step."""
    if show.get("schema") == INSTALL_SCHEMA:
        return dict(show)
    from hyperspace.routing import renamed_session
    doc = show_without_look(show) or show
    doc = show_without_eye(doc) or doc
    out: dict[str, Any] = {"schema": INSTALL_SCHEMA, "name": doc.get("name") or ""}
    if doc.get("note"):
        out["note"] = doc["note"]
    session: Any = doc.get("session")
    out.update({"startup": doc.get("startup"), "bank": list(doc.get("bank") or []),
                TUNING: without_unsaved(renamed_session(dict(session or {}))),
                "modules": dict(doc.get("modules") or {})})
    if doc.get(LAYOUT):
        out[LAYOUT] = doc[LAYOUT]
    return out


def show_eye(doc: Any) -> tuple[dict[str, Any], list[float] | None]:
    """What a show document kept of the camera: the eye in its
    `session` (`EYE_IDS`) and the camera node's GRAPH position in its
    `layout` (either id, `CAMERA_NODES`) — ({}, None) for neither. The one
    reader of a show's camera: `Install._take`, `kept_eye`,
    `headless.show_seed` and the migration tool all ask it."""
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
    this build dropped it (`Install.write`). Remembered per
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
