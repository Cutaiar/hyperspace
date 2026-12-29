"""Devices by catalog role, analyzers in groups and the meta controller, and this
Mac's device settings: the steps `tools/migrate_library.py` takes once, for
`tools/migrate_library.py --apply`.

**On the library** (`library_plan`, `library_write`), each file listed with
what changed:

1. **Device roles in every loadable patch and group rewritten**
   (`ROLE_RENAMES`): a Kinect's ``room`` is ``kinect-360`` and ``room2``
   ``kinect-one``, wherever a patch names it — a node's ``device``, a source
   ``cloud:room``, ``kinect:room/depth`` or ``kinect2:room2/ir``, a row's
   ``@room`` — and the file
   keeps its name.
2. **A group's ``devices`` becomes ``analyzers``** (`group_analyzers`): its
   interface entries (``audio-in``) are dropped, and each analyzer's
   ``source`` is the catalog role of the interface the entry named
   (`catalog_role`: the model that matches its ``device``, else the slug of
   that name). A group's record in a loadable patch keeps naming the ids.
3. **The device list's analyzers as one group** (`device_list_group`),
   ``patches/from-device-list.json``, so they can be spawned on either Mac.
4. **``installs/``, ``displays.json``, ``surfaces.json`` and ``devices.json``
   moved out of the app's sight**, into
   ``<library>/.migrated/`` (`MOVED`), a hidden folder the app never reads,
   so the other Mac's run still finds its last install and its display rows
   there; the run's library backup holds them too. Every patch an install's
   bank named is still in the library.

**On this Mac's home** (`home_plan`, `home_write`):

5. The device list's analyzers in the meta controller, as the group of step 3
   landed them (a meta controller that has an analyzer of the id keeps its).
   Its bridge, OSC and MIDI-out entries are the meta controller's own outputs
   (``bridge``, ``osc``, ``midi_out``), each on or off as this Mac had it
   (``devices.here.json``), where the meta controller holds none of them.
   Its Kinects' options (``near``, ``far``, ``step``, ``pipeline`` …) are this
   Mac's settings for the role detection gives each (`kinect_settings`: the
   first of a kind ``kinect-360`` or ``kinect-one``, the next ``…-2``), where
   this Mac has none for that role: detection lists the Kinects now, and the
   list's entries of their kinds are no longer read.
6. ``devices``: the displays' surfaces (``surfaces.json`` and this Mac's
   ``surfaces.last.json``, the later of each row) as ``devices.surfaces``; the
   device list's copies here (``devices.last.json``, ``devices.here.json``) backed
   up and removed; the Leap's ``hands.json`` (``hyperspace.hands/3``) as
   ``devices.leap.calibration``, and the display rows of ``displays.json`` as
   ``devices.displays``, where the store holds none yet; each old file backed
   up into ``<home>/machine-backup-<stamp>/`` and removed.
7. ``config.toml`` (as an earlier step leaves it, the current form) into the
   store (`config_sections`): each of its sections `config.SECTIONS` the
   namespace of that name (the library's ``path`` alone), the list of
   ``[[output.screens]]`` keyed by output number, and a hands entry's options
   in ``[[devices]]`` this Mac's settings for its role (``devices.leap``; a
   calibration file is step 6's); a
   key the store holds already is kept. Its ``[[devices]]`` list is the
   library's device list now, which it seeded. Backed up and removed, as is
   ``record.here.json``, whose preset and sound are keys of ``record``.
8. ``players.json`` (``players/1``), who holds what and who is off air, as
   the meta controller's ``players``, where it holds none. Backed up and removed.
9. ``bindings.json`` (as the earlier step leaves it, the current
   ``hyperspace.bindings`` schema), the meta controller's rows, as its ``desk``
   (`routing.DeskPlace`), where it holds none. Backed up and removed.

A second run finds nothing to do. Nothing here is imported under `hyperspace/`.
"""

from __future__ import annotations

import json
import re
import shutil
import time
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hyperspace import config, devicesettings, machinestore, patches, routing
from hyperspace import devicecatalog as cat

from . import machine as machine_files

ROLE_RENAMES = {"room": "kinect-360", "room2": "kinect-one"}
DEVICE_LIST = "devices.json"
DISPLAYS = "displays.json"
SURFACES = "surfaces.json"            # the displays' surfaces, both Macs' (`surfaces/3`)
SURFACES_COPY = "surfaces.last.json"  # this Mac's copy of them
DEVICES_COPY = "devices.last.json"    # this Mac's copy of the device list
SURFACES_SCHEMA = "surfaces/3"
HANDS = "hands.json"
HERE = "devices.here.json"        # this Mac's on and off for the device list's entries
OUTPUT_KINDS = {"bridge": "bridge", "osc": "osc", "midi-out": "midi_out", "cloud": "clouds"}
RECORD_HERE = "record.here.json"
PLAYERS = "players.json"
PLAYERS_SCHEMA = "players/1"
HANDS_SCHEMA = "hyperspace.hands/3"
INSTALLS = "installs"
FROM_LIST = "from-device-list"
MOVED = ".migrated"         # where step 4 puts what the app no longer reads
BACKUP_PREFIX = "machine-backup-"
_SOURCE = re.compile(r"^(kinect2?|cloud):(room2?)(?=/|$)")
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


def meta_outputs(device_list: Any, here: Any) -> dict[str, dict]:
    """The device list's bridge, OSC, MIDI-out and recorded cloud entries as the
    meta controller holds them (``bridge``: the bridge's fields; ``osc``,
    ``midi_out``, ``clouds``: each entry's fields by role), each ``enabled`` as `here` (``devices.here.json``)
    says for this Mac, else as the entry says; {} with none."""
    entries = device_list.get("devices") if isinstance(device_list, dict) else None
    on = here.get("on") if isinstance(here, dict) and isinstance(here.get("on"), dict) else {}
    out: dict[str, dict] = {}
    for e in entries if isinstance(entries, list) else []:
        key = OUTPUT_KINDS.get(e.get("kind")) if isinstance(e, dict) else None
        role = e.get("role") if key is not None else None
        if not isinstance(role, str):
            continue
        fields = {k: v for k, v in e.items() if k not in ("role", "kind")}
        if isinstance(on.get(role), bool):
            fields["enabled"] = on[role]
        if key == "bridge":
            out["bridge"] = fields
        else:
            out.setdefault(key, {})[role] = fields
    return out


KINECT_ROLES = {"kinect": "kinect-360", "kinect2": "kinect-one"}
# what tells a Kinect apart is detection's now (`detected.identity`), never a setting
KINECT_NOT_SETTINGS = ("role", "kind", "enabled", "index", "serial")


def kinect_settings(device_list: Any) -> dict[str, dict]:
    """The device list's Kinect entries as this Mac's settings, by the role
    detection gives each (`KINECT_ROLES`, seated in the list's order); {} with none."""
    entries = device_list.get("devices") if isinstance(device_list, dict) else None
    out: dict[str, dict] = {}
    seen: dict[str, int] = {}
    for e in entries if isinstance(entries, list) else []:
        base = KINECT_ROLES.get(e.get("kind")) if isinstance(e, dict) else None
        if base is None:
            continue
        seen[base] = n = seen.get(base, 0) + 1
        options = {k: v for k, v in e.items() if k not in KINECT_NOT_SETTINGS}
        if options:
            out[cat.seat(base, n)] = options
    return out


def surface_rows(shared_doc: Any, copy_doc: Any) -> dict[str, dict]:
    """The displays' surfaces as this Mac's ``devices.surfaces``: the shared file's rows
    and this Mac's copy's, the later of each (its ``at``), the shared file's on a tie. Only
    the current schema's: an older one is the earlier step's to lift."""
    def rows(doc: Any) -> dict[str, dict]:
        if not isinstance(doc, dict) or doc.get("schema") != SURFACES_SCHEMA:
            return {}
        got = doc.get("displays")
        return {str(t): dict(e) for t, e in got.items() if isinstance(e, dict)} \
            if isinstance(got, dict) else {}

    def at(e: dict) -> float:
        v = e.get("at")
        return float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else 0.0
    out = rows(shared_doc)
    for tag, e in rows(copy_doc).items():
        if tag not in out or at(e) > at(out[tag]):
            out[tag] = e
    return out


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
    group = device_list_group(_read(shared(library, DEVICE_LIST)))
    dest = library / "patches" / f"{FROM_LIST}.json"
    if group is not None and not dest.exists():
        ids = ", ".join(group[patches.ANALYZERS])
        out.writes.append((dest, _text(group), [f"the device list's analyzers: {ids}"]))
    if (library / INSTALLS).is_dir():
        out.moves.append(library / INSTALLS)
    for name in (DISPLAYS, SURFACES, DEVICE_LIST):
        if (library / name).is_file():
            out.moves.append(library / name)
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
    sections: dict = field(default_factory=dict)    # config namespace → the keys to set
    files: list[Path] = field(default_factory=list)
    said: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.meta or self.devices or self.sections or self.files)


def config_sections(path: Path) -> tuple[dict[str, dict], dict[str, dict], str]:
    """The config.toml at `path`, in the current form, as the store's
    namespaces: (config namespace → its keys, device role → this Mac's options
    for it, why it was not read: "" when it was). One in an older form is the
    earlier step's to lift first (its device seed with it), so it is not read."""
    try:
        text = path.read_text()
        if machine_files.config_text(text)[0] != text:
            return {}, {}, "the earlier step has not lifted it yet: run the tool again"
        data = tomllib.loads(text)
    except (OSError, UnicodeError, ValueError) as e:
        return {}, {}, str(e)
    sections: dict[str, dict] = {}
    for section in config.SECTIONS:
        values = data.get(section)
        if not isinstance(values, dict):
            continue
        values = dict(values)
        if section == "library":
            values = {k: v for k, v in values.items() if k in config.LIBRARY_KEYS}
        if section == "output" and isinstance(values.get("screens"), list):
            values["screens"] = {str(n): e for n, e in enumerate(values["screens"], 1)}
        if values:
            sections[section] = values
    options: dict[str, dict] = {}
    listed = data.get("devices")
    for e in listed if isinstance(listed, list) else []:
        if isinstance(e, dict) and e.get("kind") == "hands" and isinstance(e.get("role"), str):
            got = {k: v for k, v in e.items()
                   if k not in ("role", "kind", "enabled", *devicesettings.DOCUMENTS)}
            if got:
                options[e["role"]] = got
    return sections, options, ""


def home_plan(home: Path, library: Path | None) -> HomePlan:
    """Steps 5 to 7 on this Mac's `home`, planned: nothing is written."""
    out = HomePlan()
    meta = machinestore.read(home, machinestore.META)
    group = device_list_group(_read(shared(library, DEVICE_LIST))) if library is not None else None
    if group is not None:
        have = meta.get("analyzers") if isinstance(meta.get("analyzers"), dict) else {}
        add = {k: v for k, v in group[patches.ANALYZERS].items() if k not in have}
        if add:
            groups = meta.get("groups") if isinstance(meta.get("groups"), dict) else {}
            out.meta = {"analyzers": {**have, **add},
                        "groups": {**groups, FROM_LIST: {"patch": FROM_LIST, "members": list(add)}}}
            out.said.append(f"the meta controller's analyzers: {', '.join(add)}")
    outputs = meta_outputs(_read(shared(library, DEVICE_LIST)) if library is not None else None,
                           _read(home / HERE))
    if outputs and not any(meta.get(k) for k in OUTPUT_KINDS.values()):
        out.meta = {**out.meta, **{k: outputs.get(k, {}) for k in OUTPUT_KINDS.values()}}
        out.said.append("the meta controller's own outputs: "
                        + ", ".join(k for k, v in outputs.items() if v))
    devices = machinestore.read(home, machinestore.DEVICES)
    for role, options in kinect_settings(
            _read(shared(library, DEVICE_LIST)) if library is not None else None).items():
        if role not in devices:
            out.devices[role] = options
            out.said.append(f"the device list's {role} settings → devices.{role}")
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
    if "surfaces" not in devices:
        rows = surface_rows(_read(shared(library, SURFACES)) if library is not None else None,
                            _read(home / SURFACES_COPY))
        if rows:
            out.devices["surfaces"] = rows
            out.said.append(f"the displays' surfaces: {', '.join(rows)} → devices.surfaces")
    for name in (SURFACES_COPY, DEVICES_COPY, HERE):
        if (home / name).is_file():
            out.files.append(home / name)
            out.said.append(f"{name}: the device list's and surfaces' copy here, kept in the backup")
    cfg = home / config.FILE
    if cfg.is_file():
        sections, options, why = config_sections(cfg)
        if why:
            out.said.append(f"{cfg}: not lifted ({why}); left as it is")
            return out
        for name, values in sections.items():
            have = machinestore.read(home, name)
            add = {k: v for k, v in values.items() if k not in have}
            if add:
                out.sections[name] = add
        for role, values in options.items():
            have = {**(devices.get(role) if isinstance(devices.get(role), dict) else {}),
                    **out.devices.get(role, {})}
            add = {k: v for k, v in values.items() if k not in have}
            if add:
                out.devices[role] = {**have, **add}
        out.files.append(cfg)
        moved = [*out.sections, *(f"devices.{r}" for r in options)]
        out.said.append(f"config.toml → {', '.join(moved) or 'nothing it held'} in "
                        f"{machinestore.FILE}")
    chosen = home / RECORD_HERE
    if chosen.is_file():
        doc = _read(chosen)
        doc = {k: v for k, v in doc.items() if k in ("preset", "audio") and isinstance(v, str)
               } if isinstance(doc, dict) else {}
        have = {**machinestore.read(home, machinestore.RECORD), **out.sections.get("record", {})}
        add = {k: v for k, v in doc.items() if k not in have}
        if add:
            out.sections["record"] = {**out.sections.get("record", {}), **add}
        out.files.append(chosen)
        out.said.append(f"{RECORD_HERE} → record in {machinestore.FILE}")
    held = home / PLAYERS
    if held.is_file():
        doc = _read(held)
        if isinstance(doc, dict) and doc.get("schema") == PLAYERS_SCHEMA:
            if "players" not in meta:
                out.meta = {**out.meta, "players": {"duties": dict(doc.get("duties") or {}),
                                                    "controllers": dict(doc.get("controllers") or {})}}
            out.files.append(held)
            out.said.append(f"{PLAYERS} → the meta controller's players")
        else:
            out.said.append(f"{held}: not {PLAYERS_SCHEMA}: left")
    rows = home / routing.FILE
    if rows.is_file():
        doc = _read(rows)
        if isinstance(doc, dict) and doc.get("schema") == routing.SCHEMA:
            if routing.DESK not in meta:
                out.meta = {**out.meta, routing.DESK: doc}
            out.files.append(rows)
            out.said.append(f"{routing.FILE} → the meta controller's {routing.DESK}")
        else:
            out.said.append(f"{rows}: not {routing.SCHEMA} (the earlier step lifts it): left")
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
        for name, values in plan.sections.items():
            machinestore.write(home, name, values)
    except OSError as e:
        return [f"{home / machinestore.FILE}: not written ({e}); the old files left as they are"]
    problems = []
    for path in plan.files:
        try:
            path.unlink()
        except OSError as e:
            problems.append(f"{path}: kept in {machinestore.FILE} but not removed ({e})")
    return problems
