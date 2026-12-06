"""The app's one unprefixed analyzer as an ordinary analyzer device, `analyzer`.

Up to `hyperspace.loadable/23`, `hyperspace.patch/14` and
`hyperspace.bindings/13` the engine ran one analyzer of its own on the source
AUDIO picked, named by bare ids: its lanes `lane:<i>` (and `lane:*`, every
lane, a sink's), its band settings `band.<i>.<key>` (and a band's reset
`band.<i>.reset`), its drive, dynamics and trim `master.gain`, `master.dyn`
and `master.trim`; on GRAPH its node was `analyzer`.

Today every analyzer is a device, `kind = "analyzer"`, named by its id. The
one that stands in for the old one is `analyzer` (`DEFAULT`), on the source
`audio` (`ENTRY`): its lanes are `lane@analyzer:<i>`, its settings
`band.analyzer.<i>.<key>` and `band.analyzer.gain|dyn|trim`, its node
`device:analyzer`. A desk's rows (`bindings.json`) name the analyzer the desk
controls instead (`desk`): `band.ctl.<i>.<key>`, `band.ctl.gain|dyn|trim`,
the lowest id's.

What moves: every string of a document that is a bare id, wherever it
stands — a row's ends, its `scale`, a modifier's input, a macro's or a
depth's subscriber, a value's key — and the GRAPH positions of an install.
A band preset (a patch of the group `band`) names no analyzer: its
`band.<i>.<key>` values are a band's, landed on whichever analyzer opens it,
so it is left as it is. A shared device list with no `analyzer` gets one,
and an install's band preset (`modules`) becomes that analyzer's layout in
its tuning. On a document already in today's form this step changes nothing.

A rig whose device list already holds a device of its own as `analyzer`
while a file still names the old analyzer is refused whole, before any file
is written (`collision`): both would be `analyzer`, and their settings and
lanes would merge.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

DEFAULT = "analyzer"
# the device entry the old analyzer becomes
ENTRY = {"role": DEFAULT, "kind": "analyzer", "source": "audio"}
# the alias family of the analyzer a desk controls (`params.CTL`, restated: a leaf)
CTL = "ctl"
# the group of a band preset, whose values name no analyzer
BAND_GROUP = "band"
# the old analyzer's node on GRAPH, and its device's today
OLD_NODE, NODE = "analyzer", f"device:{DEFAULT}"
_LANE = re.compile(r"lane:([0-9]+|\*)")
_BAND = re.compile(r"band\.([0-9]+)\.([a-z_]+)")
_MASTER = re.compile(r"master\.(gain|dyn|trim)")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
MOVED = "renamed {old} to {new} (the analyzer is the device {who})"
LAYOUT_LANDED = "the band preset {name} is analyzer {who}'s layout"
ADDED = "added the analyzer {who} on the audio source"
TAKEN = ("{where} lists a device of its own as {who} ({kind} on {source}), the id the old "
         "analyzer becomes, and {named} still names the old analyzer: lifting would merge the "
         "two. Nothing was written. Give that device another role by hand, and its ids with "
         "it (lane@{who}:<i>, band.{who}.*) in every file that names them, then run this again")
# folders whose files no lift reads: the trash and the backups
_UNREAD = ("trash", "library-backup-", "presets-backup-", "machine-backup-")


def rename(x: Any, who: str = DEFAULT) -> Any:
    """A bare id (or `param:<id>` source) as analyzer `who`'s: `lane:3` →
    `lane@<who>:3`, `band.2.atk` → `band.<who>.2.atk`, `master.gain` →
    `band.<who>.gain`; anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):], who)
    m = _LANE.fullmatch(x)
    if m:
        return f"lane@{who}:{m.group(1)}" if who != CTL else f"lane@{DEFAULT}:{m.group(1)}"
    m = _BAND.fullmatch(x)
    if m:
        return f"band.{who}.{m.group(1)}.{m.group(2)}"
    m = _MASTER.fullmatch(x)
    if m:
        return f"band.{who}.{m.group(1)}"
    return x


def desk(x: Any) -> Any:
    """A bare id as a desk names it today: the analyzer the desk controls
    (`band.ctl.2.post`, `band.ctl.dyn`), a lane the `analyzer` device's."""
    return rename(x, CTL)


def old(x: Any) -> bool:
    """Is `x` a bare id of the old analyzer?"""
    return rename(x) != x


def _walk(v: Any, said: list[str], to) -> Any:
    if isinstance(v, list):
        return [_walk(x, said, to) for x in v]
    if isinstance(v, str):
        new = to(v)
        if new != v:
            said.append(MOVED.format(old=v, new=new, who=DEFAULT))
        return new
    if not isinstance(v, dict):
        return v
    out = {}
    for k, x in v.items():
        key = to(k) if isinstance(k, str) else k
        if key != k:
            said.append(MOVED.format(old=k, new=key, who=DEFAULT))
        out[key] = _walk(x, said, to)
    return out


def document(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch or a patch with every bare id as the `analyzer`
    device's (`rename`); its words as they are, and a band preset whole.
    `notes` takes a note per id that moved. The document itself when nothing
    moved."""
    if not isinstance(doc, dict) or doc.get("group") == BAND_GROUP:
        return doc
    said: list[str] = []
    out = {k: (v if k in _WORDS else _walk(v, said, rename)) for k, v in doc.items()}
    if not said:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None, devices_key: str = "devices") -> Any:
    """A patch in today's ids (`document`); one whose rows read the `analyzer`
    device's lanes and that carries devices but not it gets it, so its spawn
    brings what its rows read."""
    out = document(doc, notes)
    if out is doc or not isinstance(out, dict):
        return out
    members = out.get(devices_key)
    reads = f"lane@{DEFAULT}:" in json.dumps(out.get("routes") or [])
    if reads and isinstance(members, list) and not any(
            isinstance(e, dict) and e.get("role") == DEFAULT for e in members):
        out = {**out, devices_key: [*members, dict(ENTRY)]}
        if notes is not None:
            notes.append(ADDED.format(who=DEFAULT))
    return out


def rows(table: list, notes: list[str] | None = None) -> list:
    """A `bindings.json` table's rows (JSON objects), each bare id as the desk
    names it today (`desk`)."""
    said: list[str] = []
    out = _walk(table, said, desk)
    if notes is not None:
        notes += said
    return out


def device_list(entries: list, notes: list[str] | None = None) -> list:
    """A device list's entries with each send in today's ids and, when none is
    `analyzer`, the default analyzer added at the end."""
    out = []
    for e in entries:
        if isinstance(e, dict) and "send" in e:
            send = e["send"]
            e = {**e, "send": [rename(x) for x in send] if isinstance(send, list)
                 else rename(send)}
        out.append(e)
    if not any(isinstance(e, dict) and e.get("role") == DEFAULT for e in out):
        out.append(dict(ENTRY))
        if notes is not None:
            notes.append(ADDED.format(who=DEFAULT))
    return out


def tuning(session: dict) -> dict:
    """An install's tuning with each bare id as the `analyzer` device's."""
    return {rename(k): v for k, v in session.items()}


def install(doc: dict, band_layout=None, notes: list[str] | None = None) -> dict:
    """An install file's tuning, modules and GRAPH positions in today's ids:
    its tuning's bare ids the `analyzer` device's, its band module that
    analyzer's layout — `band_layout(name)` reads a preset's layout by name
    (an inline module carries its own) — and the old analyzer's node the
    device's. The document itself when nothing moves."""
    out = dict(doc)
    t = doc.get("tuning")
    if isinstance(t, dict):
        out["tuning"] = tuning(t)
    modules = doc.get("modules")
    if isinstance(modules, dict) and BAND_GROUP in modules:
        rest = dict(modules)
        ref = rest.pop(BAND_GROUP, None)
        layout = (ref.get("layout") if isinstance(ref, dict)
                  else band_layout(ref) if band_layout is not None and isinstance(ref, str)
                  else None)
        if isinstance(layout, dict):
            out["tuning"] = {**out.get("tuning", {}),
                             f"band.{DEFAULT}.layout": json.dumps(layout, sort_keys=True)}
            if notes is not None:
                notes.append(LAYOUT_LANDED.format(
                    name=ref.get("name") if isinstance(ref, dict) else ref, who=DEFAULT))
        out["modules"] = rest
    layout = doc.get("layout")
    if isinstance(layout, dict) and OLD_NODE in layout:
        out["layout"] = {(NODE if k == OLD_NODE else k): v for k, v in layout.items()
                         if not (k == NODE and OLD_NODE in layout)}
    return doc if out == doc else out


def band_layouts(library: Path):
    """A reader of the library's band presets' layouts by name (a preset's
    `name`, or its file's stem, either case): what `install` asks of a band
    module named in an install. None for a name no file answers."""
    found: dict[str, dict] = {}
    folder = Path(library) / "patches" / BAND_GROUP
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        try:
            doc = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        layout = doc.get("layout") if isinstance(doc, dict) else None
        if isinstance(layout, dict):
            found.setdefault(path.stem.casefold(), layout)
            if isinstance(doc.get("name"), str):
                found.setdefault(doc["name"].casefold(), layout)
    return lambda name: found.get(str(name).casefold())


def taken(entries: Any) -> dict | None:
    """The entry of a device list that holds `analyzer` as a device of its own —
    any entry of that role but the one this tool adds (`ENTRY`'s kind and
    source) — or None."""
    for e in entries if isinstance(entries, list) else ():
        if isinstance(e, dict) and e.get("role") == DEFAULT and (
                e.get("kind"), e.get("source")) != (ENTRY["kind"], ENTRY["source"]):
            return e
    return None


def names_old(doc: Any) -> bool:
    """Does `doc` name the old analyzer by a bare id anywhere, a value or a key
    (`old`)? A band preset's values are a band's, never the old analyzer's."""
    if isinstance(doc, dict) and doc.get("group") == BAND_GROUP:
        return False
    if isinstance(doc, list):
        return any(names_old(x) for x in doc)
    if isinstance(doc, dict):
        return any((k not in _WORDS and (old(k) or names_old(v))) for k, v in doc.items())
    return old(doc)


def _json_files(root: Path):
    for path in sorted(root.rglob("*.json")) if root.is_dir() else ():
        rel = path.relative_to(root).parts[:-1]
        if any(p.startswith(".") or p.startswith(_UNREAD) for p in rel):
            continue
        yield path


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


# DEBT: migration-analyzer-id-taken
def collision(home: Path, library: Path | None, devices_file: str, copy_file: str,
              config_file: str) -> str | None:
    """Why this rig cannot be lifted without merging two analyzers, in words
    (`TAKEN`), or None: a device list — this Mac's config's ``[[devices]]``,
    the library's `devices_file`, this Mac's `copy_file` — holds `analyzer`
    as a device of its own (`taken`) while a file of the library or this
    Mac's home still names the old analyzer (`names_old`). Read before
    any file is written, so a refusal leaves every file as it is."""
    import tomllib
    lists: list[tuple[Path, Any]] = []
    cfg = Path(home) / config_file
    try:
        data = tomllib.loads(cfg.read_text("utf-8")) if cfg.is_file() else {}
    except (OSError, UnicodeDecodeError, ValueError):
        data = {}
    lists.append((cfg, data.get("devices")))
    for path in (*([Path(library) / devices_file] if library is not None else []),
                 Path(home) / copy_file):
        doc = _read(path) if path.is_file() else None
        if isinstance(doc, dict):
            lists.append((path, [*(doc.get("devices") or []),
                                 *(w.get("entry") for w in doc.get("unwritten") or ()
                                   if isinstance(w, dict))]))
    hit = next(((where, e) for where, entries in lists if (e := taken(entries)) is not None),
               None)
    if hit is None:
        return None
    named = cfg if names_old(data.get("devices")) else None
    seen: set[Path] = set()
    for root in (*([Path(library)] if library is not None else []), Path(home)):
        for path in _json_files(root):
            if named is not None:
                break
            if path.resolve() not in seen:
                seen.add(path.resolve())
                named = path if names_old(_read(path)) else None
    if named is None:
        return None
    where, e = hit
    return TAKEN.format(where=where, who=DEFAULT, kind=e.get("kind"), source=e.get("source"),
                        named=named)
