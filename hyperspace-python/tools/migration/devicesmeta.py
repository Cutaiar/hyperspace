"""Devices by catalog role, analyzers in groups and the meta controller, and this
Mac's device settings: the steps `tools/migrate_library.py` takes once, for
`tools/migrate_library.py --apply`.

**On the library** (`library_plan`, `library_write`), each file listed with
what changed:

1. **Device roles in every loadable patch and group rewritten**
   (`ROLE_RENAMES`): a Kinect's ``room`` is ``kinect-360`` and ``room2``
   ``kinect-one``, wherever a patch names it — a node's ``device``, a source
   ``cloud:room`` or ``kinect:room/depth``, a row's ``@room`` — and the file
   keeps its name.
2. **A group's ``devices`` becomes ``analyzers``** (`group_analyzers`): its
   interface entries (``audio-in``) are dropped, and each analyzer's
   ``source`` is the catalog role of the interface the entry named
   (`catalog_role`: the model that matches its ``device``, else the slug of
   that name). A group's record in a loadable patch keeps naming the ids.
3. **The device list's analyzers as one group** (`device_list_group`),
   ``patches/from-device-list.json``, so they can be spawned on either Mac.
4. **``installs/`` and ``displays.json`` moved out of the app's sight**, into
   ``<library>/.migrated/`` (`MOVED`), a hidden folder the app never reads,
   so the other Mac's run still finds its last install and its display rows
   there; the run's library backup holds them too. Every patch an install's
   bank named is still in the library.

**On this Mac's home** (`home_plan`, `home_write`):

5. The device list's analyzers in the meta controller, as the group of step 3
   landed them (a meta controller that has an analyzer of the id keeps its).
6. ``devices``: the Leap's ``hands.json`` (``hyperspace.hands/3``) as
   ``devices.leap.calibration``, and the display rows of ``displays.json`` as
   ``devices.displays``, where the store holds none yet; each old file backed
   up into ``<home>/machine-backup-<stamp>/`` and removed.

A second run finds nothing to do. Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import json
import re
import shutil
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hyperspace import devicecatalog as cat
from hyperspace import machinestore, patches

ROLE_RENAMES = {"room": "kinect-360", "room2": "kinect-one"}
DEVICE_LIST = "devices.json"
DISPLAYS = "displays.json"
HANDS = "hands.json"
HANDS_SCHEMA = "hyperspace.hands/3"
INSTALLS = "installs"
FROM_LIST = "from-device-list"
MOVED = ".migrated"         # where step 4 puts what the app no longer reads
BACKUP_PREFIX = "machine-backup-"
_SOURCE = re.compile(r"^(kinect|cloud):(room2?)(?=/|$)")
_ROW = re.compile(r"@(room2?)(?=:|$)")


# ---------------------------------------------------------------- one document

def _renamed(text: str) -> str:
    text = _SOURCE.sub(lambda m: f"{m[1]}:{ROLE_RENAMES[m[2]]}", text)
    return _ROW.sub(lambda m: f"@{ROLE_RENAMES[m[1]]}", text)


def rewrite_roles(doc: Any) -> tuple[Any, list[str]]:
    """`doc` with every device role `ROLE_RENAMES` names rewritten, and a line
    per change (the module's words)."""
    said: list[str] = []

    def walk(v: Any, key: str = "") -> Any:
        if isinstance(v, dict):
            return {k: walk(x, k) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x, key) for x in v]
        if isinstance(v, str):
            new = ROLE_RENAMES.get(v, v) if key == "device" else _renamed(v)
            if new != v:
                said.append(f"{v} → {new}")
            return new
        return v
    return walk(doc), said


def catalog_role(device_name: str) -> str:
    """The catalog role of the audio interface an entry names by (part of) its
    CoreAudio name: the model that matches it, else the slug of the name."""
    found = cat.Found(cat.AUDIO, device_name)
    model = next(iter(cat.candidates(found)), None)
    return model.role if model is not None else cat.slug(device_name)


def _analyzers(entries: list) -> tuple[dict[str, dict], list[str]]:
    """(the analyzers of device-list `entries` by id, each source a catalog role; the
    entries that are neither an analyzer nor an interface, which stay)."""
    roles = {str(e.get("role")): catalog_role(str(e.get("device") or e.get("role")))
             for e in entries if isinstance(e, dict) and e.get("kind") == "audio-in"}
    out: dict[str, dict] = {}
    left: list[str] = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        if e.get("kind") == "analyzer":
            source = str(e.get("source") or "")
            a: dict[str, Any] = {"source": roles.get(source, source),
                                 "taps": [list(t) for t in e.get("taps") or [[1, 1.0]]]}
            if e.get("name"):
                a["name"] = str(e["name"])
            out[str(e["role"])] = a
        elif e.get("kind") != "audio-in":
            left.append(str(e.get("role")))
    return out, left


def group_analyzers(doc: dict) -> tuple[dict, list[str]]:
    """A group whose ``devices`` hold an interface and its analyzers, as one
    whose ``analyzers`` name the interface by catalog role (the module's
    words); the doc unchanged and [] when it holds none."""
    entries = doc.get(patches.DEVICES)
    if not isinstance(entries, list) or not entries:
        return doc, []
    found, left = _analyzers(entries)
    if not found:
        return doc, []
    out = {k: v for k, v in doc.items() if k != patches.DEVICES}
    kept = [e for e in entries if isinstance(e, dict) and str(e.get("role")) in left]
    if kept:
        out[patches.DEVICES] = kept
    out[patches.ANALYZERS] = {**(doc.get(patches.ANALYZERS) or {}), **found}
    return out, [f"devices → analyzers: {', '.join(found)}"]


def device_list_group(device_list: Any) -> dict | None:
    """The device list's analyzers as one group (step 3), or None with none."""
    raw = device_list.get("devices") if isinstance(device_list, dict) else None
    found, _left = _analyzers(raw if isinstance(raw, list) else [])
    if not found:
        return None
    return {"schema": patches.SCHEMA, "name": "from device list", "note": "",
            "nodes": [], "wires": [], patches.ANALYZERS: found,
            patches.UNITS_KEY: dict(patches.UNITS)}


# ---------------------------------------------------------------- the library

@dataclass
class LibraryPlan:
    """What the library's half writes and removes."""

    writes: list[tuple[Path, bytes, list[str]]] = field(default_factory=list)
    moves: list[Path] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.writes or self.moves)


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _text(doc: Any) -> bytes:
    return (json.dumps(doc, indent=1, ensure_ascii=False) + "\n").encode()


def library_plan(library: Path) -> LibraryPlan:
    """Steps 1–4 on `library`, planned: nothing is written."""
    out = LibraryPlan()
    for folder in ("loadable", "patches"):
        for path in sorted((library / folder).rglob("*.json")) if (library / folder).is_dir() else ():
            if any(part.startswith(".") for part in path.relative_to(library).parts):
                continue
            doc = _read(path)
            if not isinstance(doc, dict):
                continue
            new, said = rewrite_roles(doc)
            if folder == "patches":
                new, more = group_analyzers(new)
                said += more
            if said:
                out.writes.append((path, _text(new), said))
    group = device_list_group(_read(library / DEVICE_LIST))
    dest = library / "patches" / f"{FROM_LIST}.json"
    if group is not None and not dest.exists():
        ids = ", ".join(group[patches.ANALYZERS])
        out.writes.append((dest, _text(group), [f"the device list's analyzers: {ids}"]))
    if (library / INSTALLS).is_dir():
        out.moves.append(library / INSTALLS)
    if (library / DISPLAYS).is_file():
        out.moves.append(library / DISPLAYS)
    return out


def shared(library: Path, name: str) -> Path:
    """Where the library holds `name` for this run: in place, else where step 4 moved it."""
    here = library / name
    return here if here.exists() else library / MOVED / name


def library_said(plan: LibraryPlan) -> list[str]:
    out = []
    for path, _data, said in plan.writes:
        out.append(f"{path.parent.name}/{path.name}: {'; '.join(said)}")
    out += [f"move into {MOVED}/: {p.name}{'/' if p.is_dir() else ''}" for p in plan.moves]
    return out


def library_write(plan: LibraryPlan, write) -> list[str]:
    """`plan` carried out (`write(path, data)`: the tool's atomic write; the run's
    library backup was made first); a line per failure."""
    problems = []
    for path, data, _said in plan.writes:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            write(path, data)
        except OSError as e:
            problems.append(f"{path}: not written ({e})")
    for path in plan.moves:
        dest = path.parent / MOVED / path.name
        try:
            if dest.exists():               # an earlier run's: this one is newer
                shutil.rmtree(dest) if dest.is_dir() else dest.unlink()
            dest.parent.mkdir(parents=True, exist_ok=True)
            path.replace(dest)
        except OSError as e:
            problems.append(f"{path}: not moved ({e})")
    return problems


# ---------------------------------------------------------------- this Mac's home

@dataclass
class HomePlan:
    """What this Mac's half writes into its store, and the old files it removes."""

    meta: dict = field(default_factory=dict)        # the `meta` keys to set
    devices: dict = field(default_factory=dict)     # the `devices` keys to set
    files: list[Path] = field(default_factory=list)
    said: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.meta or self.devices or self.files)


def home_plan(home: Path, library: Path | None) -> HomePlan:
    """Steps 5 and 6 on this Mac's `home`, planned: nothing is written."""
    out = HomePlan()
    meta = machinestore.read(home, machinestore.META)
    group = device_list_group(_read(library / DEVICE_LIST)) if library is not None else None
    if group is not None:
        have = meta.get("analyzers") if isinstance(meta.get("analyzers"), dict) else {}
        add = {k: v for k, v in group[patches.ANALYZERS].items() if k not in have}
        if add:
            groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
            out.meta = {"analyzers": {**have, **add},
                        "groups": {**groups, FROM_LIST: {"patch": FROM_LIST, "members": list(add)}}}
            out.said.append(f"the meta controller's analyzers: {', '.join(add)}")
    devices = machinestore.read(home, machinestore.DEVICES)
    cal = home / HANDS
    if cal.is_file():
        doc = _read(cal)
        leap = devices.get("leap") if isinstance(devices.get("leap"), dict) else {}
        if isinstance(doc, dict) and doc.get("schema") == HANDS_SCHEMA and "calibration" not in leap:
            out.devices["leap"] = {**leap, "calibration": doc}
            out.files.append(cal)
            out.said.append("the Leap's calibration: hands.json → devices.leap")
        elif isinstance(doc, dict) and doc.get("schema") != HANDS_SCHEMA:
            out.said.append(f"{cal}: not {HANDS_SCHEMA} (the earlier step lifts it): left")
    if library is not None and "displays" not in devices:
        rows = _read(shared(library, DISPLAYS))
        rows = rows.get("displays") if isinstance(rows, dict) else None
        if isinstance(rows, dict):
            out.devices["displays"] = rows
            out.said.append(f"the display rows: {', '.join(rows) or 'none'} → devices.displays")
    return out


def home_write(plan: HomePlan, home: Path, kept: Path | None = None) -> list[str]:
    """`plan` written into the store, each old file first copied into
    ``<kept>/home/`` (a backup folder this run already made, else a new
    ``<home>/machine-backup-<stamp>/``) and removed only once the store holds it;
    a line per failure."""
    if kept is None:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        kept, k = home / f"{BACKUP_PREFIX}{stamp}", 2
        while kept.exists():
            kept, k = home / f"{BACKUP_PREFIX}{stamp}-{k}", k + 1
    try:
        if plan.files:
            (kept / "home").mkdir(parents=True, exist_ok=True)
            for path in plan.files:
                if not (kept / "home" / path.name).exists():   # an earlier step's copy is older
                    shutil.copy2(path, kept / "home" / path.name)
        if plan.meta:
            machinestore.write(home, machinestore.META, plan.meta)
        if plan.devices:
            machinestore.write(home, machinestore.DEVICES, plan.devices)
    except OSError as e:
        return [f"{home / machinestore.FILE}: not written ({e}); the old files left as they are"]
    problems = []
    for path in plan.files:
        try:
            path.unlink()
        except OSError as e:
            problems.append(f"{path}: kept in {machinestore.FILE} but not removed ({e})")
    return problems
