"""Every analyzer a node of the patch that reads it; each audio interface an input of this Mac.

Up to `hyperspace.loadable/26` and `hyperspace.patch/16` an analyzer was a
device of the environment, listed in the library's shared ``devices.json``
(``{"role": "bass", "kind": "analyzer", "source": "bh", "taps": [[5, 0.5],
[6, 0.5]]}``), its tuning (``band.<id>.*``) saved with an install, and an
audio interface was a device of that list too (``{"role": "bh", "kind":
"audio-in", "device": "BlackHole 16ch"}``). A loadable patch's rows read an
analyzer by its id (``lane@bass:3``, a scale ``band.bass.gain``) wherever it
was listed; a patch carried analyzers and interfaces as ``devices`` members.

Today an analyzer is a node of the patch (`graph.AnalyzerAt`, the section's
``{"kind": "analyzer", "id": "bass", "source": "bh", "taps": [[5, 0.5], [6,
0.5]], "name": "bass"}``), its tuning the patch's values, and an audio
interface is an input of this Mac (``<home>/inputs.json``, `inputs.py`) whose
name a node's `source` names. Nothing of either is shared between Macs.

This step makes:

- each **loadable patch** whose rows read ``lane@<id>`` or hold
  ``band.<id>.*`` an `analyzer` node per id it reads and holds no node of
  (`loadable`): its source, taps and name the device list's entry of that id
  (`Rig.entries`; the default ``analyzer`` on ``audio``), its ``band.<id>.*``
  values the install's tuning (`Rig.tuning`; the loadable's own values win),
  its GRAPH position left of every node the patch places. No row is
  rewritten: the spellings stay;
- each **patch** with ``devices`` members a patch of analyzer nodes
  (`fragment`): an analyzer member a node, an ``audio-in`` member gone (its
  role is the input its nodes' `source` names);
- the **device list** without its ``analyzer`` and ``audio-in`` entries
  (`device_list`), controllers kept;
- an **install** without its analyzers' tuning (`install`);
- this Mac's **inputs** (`inputs`): an input per ``audio-in`` role the list
  held, named by the role, opening the entry's ``device``.

`rig_of` reads what the loadable step takes from a library and this Mac's
home, before any of it is rewritten.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from hyperspace import graph as G

DEFAULT = "analyzer"
# the old device kinds this step retires
ANALYZER_KIND, AUDIO_IN_KIND = "analyzer", "audio-in"
RETIRED_KINDS = (ANALYZER_KIND, AUDIO_IN_KIND)
# a fragment's device members (`patches.DEVICES` before ``/17``)
DEVICES_KEY = "devices"
# the default analyzer's setup when no device list entry names it: the source
# AUDIO picks, its one channel
DEFAULT_ENTRY = {"source": G.ANALYZER_DEFAULT_SOURCE, "taps": [[1, 1.0]], "name": ""}
# a node's GRAPH canvas id (`patches.analyzer_canvas`, restated)
CANVAS = "analyzer:"
# where the nodes stand on the canvas: two flow columns (`graphview.COL_W`)
# left of the leftmost node the patch places, one under another
STEP_X, STEP_Y = 650, 300
# the keys of a document that hold words, never an id
_WORDS = ("schema", "name", "note")
_LANE = re.compile(r"lane@([^.@:\s\"\\]+)")
_BAND = re.compile(r"\bband\.([^.@:\s\"\\]+)\.")
ADDED = "analyzer node {who} added, on {source} taps {taps}"
TUNED = "analyzer node {who}: {n} value(s) from the install's tuning"
UNLISTED = ("analyzer {who}: no device list entry names it — the node is on {source} "
            "taps {taps}: check its source")
MEMBER = "the analyzer {who} is a node of the patch now (on {source})"
INTERFACE = ("the interface {who} ({device}) is an input of each Mac now (AUDIO ▸ inputs), "
             "not a member")
# the tuning keys of an install a step leaves (a desk control's alias, never an analyzer's)
_CTL = G.ANALYZER_RESERVED_IDS


@dataclass(frozen=True)
class Rig:
    """What a loadable patch's analyzer nodes are made from: each analyzer
    id's setup (``{"source", "taps", "name"}``) as the device list held it,
    the install's tuning (``band.<id>.*`` values), and the ids no list held
    (their setup a guess, said)."""

    entries: Mapping[str, Mapping[str, Any]] = field(default_factory=dict)
    tuning: Mapping[str, Any] = field(default_factory=dict)
    guessed: frozenset[str] = frozenset()

    def entry(self, ident: str) -> tuple[dict, bool]:
        """(`ident`'s setup, whether a list named it): the default analyzer
        on ``audio``, any other id unlisted on ``audio`` as well."""
        got = self.entries.get(ident)
        if got is not None:
            return dict(got), ident not in self.guessed
        return dict(DEFAULT_ENTRY), ident == DEFAULT


def analyzer_id(ident: Any) -> bool:
    """Is `ident` an analyzer's id (the node id rule: not a desk word)?"""
    return G.analyzer_id_refusal(ident) is None


def reads(doc: Any) -> list[str]:
    """The analyzer ids a document reads — a lane ``lane@<id>`` or a param
    ``band.<id>.*`` anywhere but its words — the default one first, then by
    name."""
    if not isinstance(doc, dict):
        return []
    text = json.dumps({k: v for k, v in doc.items() if k not in _WORDS})
    found = {m for m in _LANE.findall(text) if analyzer_id(m)}
    found |= {m for m in _BAND.findall(text) if analyzer_id(m)}
    return sorted(found, key=lambda x: (x != DEFAULT, x))


def _taps(raw: Any) -> list[list]:
    try:
        return [[c, g] for c, g in G.analyzer_taps(raw)]
    except ValueError:
        return [[1, 1.0]]


def node_entry(ident: str, setup: Mapping[str, Any]) -> dict:
    """The graph section's entry of analyzer node `ident` on `setup`'s source and taps."""
    out: dict[str, Any] = {"kind": G.ANALYZER_KIND, "id": ident,
                           "source": str(setup.get("source") or G.ANALYZER_DEFAULT_SOURCE),
                           "taps": _taps(setup.get("taps"))}
    if setup.get("name"):
        out["name"] = str(setup["name"])
    return out


def _held(section: Any) -> set[str]:
    nodes = section.get("nodes") if isinstance(section, dict) else None
    return {e.get("id") for e in nodes or () if isinstance(e, dict)
            and e.get("kind") == G.ANALYZER_KIND}


def _corner(layout: Any) -> tuple[float, float]:
    """Where the first new node stands: two columns left of the leftmost
    position `layout` holds (or of the flow's origin), at the top one's height."""
    xs, ys = [0.0], [0.0]
    for v in (layout.values() if isinstance(layout, dict) else ()):
        if (isinstance(v, list | tuple) and len(v) == 2
                and all(isinstance(c, int | float) and not isinstance(c, bool) for c in v)):
            xs.append(float(v[0]))
            ys.append(float(v[1]))
    return min(xs) - STEP_X, min(ys)


def _groups(doc: dict) -> dict:
    """`doc` with each GRAPH group's device members (``"devices": [role, …]``)
    as its members' canvas ids where the patch now holds an analyzer node of
    that role (``analyzer:<role>``), the key gone; `doc` itself with none."""
    groups = doc.get("groups")
    if not isinstance(groups, list) or not any(
            isinstance(g, dict) and DEVICES_KEY in g for g in groups):
        return doc
    out = []
    for g in groups:
        if isinstance(g, dict) and DEVICES_KEY in g:
            held = _held(doc.get("graph"))
            roles = [r for r in g.get(DEVICES_KEY) or () if r in held]
            nodes = list(g.get("nodes") or [])
            nodes += [f"{CANVAS}{r}" for r in roles if f"{CANVAS}{r}" not in nodes]
            g = {k: v for k, v in g.items() if k != DEVICES_KEY}
            g["nodes"] = nodes
        out.append(g)
    return {**doc, "groups": out}


def loadable(doc: Any, rig: Rig, notes: list[str] | None = None) -> Any:
    """Loadable patch `doc` with an analyzer node per id it reads and holds
    none of (`reads`): each made from `rig`, its tuning added under the
    values the file holds, and placed (`_corner`). The document itself when
    it reads none it lacks."""
    if not isinstance(doc, dict):
        return doc
    section = doc.get("graph")
    held = _held(section)
    want = [i for i in reads(doc) if i not in held]
    if not want:
        return _groups(doc)
    out = dict(doc)
    section = dict(section) if isinstance(section, dict) else {"nodes": [], "wires": []}
    nodes = list(section.get("nodes") or [])
    values = dict(out.get("values") or {})
    layout = dict(out.get("layout") or {}) if isinstance(out.get("layout"), dict) else {}
    x, y = _corner(layout)
    for k, ident in enumerate(want):
        setup, listed = rig.entry(ident)
        e = node_entry(ident, setup)
        nodes.append(e)
        layout[f"{CANVAS}{ident}"] = [round(x), round(y + k * STEP_Y)]
        said = [ADDED.format(who=ident, source=e["source"], taps=e["taps"])]
        if not listed:
            said.append(UNLISTED.format(who=ident, source=e["source"], taps=e["taps"]))
        tuned = {pid: v for pid, v in rig.tuning.items()
                 if pid.startswith(f"band.{ident}.") and pid not in values}
        values.update(tuned)
        if tuned:
            said.append(TUNED.format(who=ident, n=len(tuned)))
        if notes is not None:
            notes += said
    section["nodes"] = nodes
    out["graph"] = section
    out["values"] = values
    out["layout"] = layout
    return _groups(out)


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch with its ``devices`` members as analyzer nodes: each analyzer
    member a node of its role (`node_entry`), placed in a column at the
    patch's origin, an ``audio-in`` member gone (said), the key dropped. The
    document itself when it holds no members."""
    if not isinstance(doc, dict) or DEVICES_KEY not in doc:
        return doc
    out = {k: v for k, v in doc.items() if k != DEVICES_KEY}
    members = [e for e in doc.get(DEVICES_KEY) or () if isinstance(e, dict)]
    nodes = list(out.get("nodes") or [])
    have = {e.get("id") for e in nodes if isinstance(e, dict)
            and e.get("kind") == G.ANALYZER_KIND}
    layout = dict(out.get("layout") or {}) if isinstance(out.get("layout"), dict) else {}
    k = 0
    for e in members:
        role = e.get("role")
        if e.get("kind") == AUDIO_IN_KIND:
            if notes is not None:
                notes.append(INTERFACE.format(who=role, device=e.get("device") or "?"))
            continue
        if e.get("kind") != ANALYZER_KIND or not analyzer_id(role) or role in have:
            continue
        entry = node_entry(role, e)
        nodes.append(entry)
        have.add(role)
        layout.setdefault(f"{CANVAS}{role}", [0, k * STEP_Y])
        k += 1
        if notes is not None:
            notes.append(MEMBER.format(who=role, source=entry["source"]))
    out["nodes"] = nodes
    if layout or "layout" in out:
        out["layout"] = layout
    return out


def retired(e: Any) -> bool:
    """Is device list entry `e` an analyzer's or an interface's?"""
    return isinstance(e, dict) and e.get("kind") in RETIRED_KINDS


def device_list(doc: Any) -> Any:
    """A device list document (the library's ``devices.json``, or this Mac's
    copy with its unwritten adopts) without its analyzer and interface
    entries; the document itself when it holds none."""
    if not isinstance(doc, dict):
        return doc
    out = dict(doc)
    if isinstance(doc.get("devices"), list):
        out["devices"] = [e for e in doc["devices"] if not retired(e)]
    if isinstance(doc.get("unwritten"), list):
        out["unwritten"] = [w for w in doc["unwritten"]
                            if not (isinstance(w, dict) and retired(w.get("entry")))]
    return doc if out == doc else out


def analyzer_param(pid: Any) -> bool:
    """Is `pid` an analyzer's own param, ``band.<id>.…`` (never a desk control's)?"""
    if not isinstance(pid, str) or not pid.startswith("band."):
        return False
    head, dot, _ = pid[len("band."):].partition(".")
    return bool(dot) and head not in _CTL and analyzer_id(head)


def install(doc: Any, roles: Iterable[str] = ()) -> Any:
    """An install file without its analyzers' tuning (``band.<id>.*``) and
    the GRAPH positions (``device:<role>``) of `roles`, the analyzer and
    interface devices the list held; the document itself when it holds none."""
    if not isinstance(doc, dict):
        return doc
    out = dict(doc)
    tuning = doc.get("tuning")
    if isinstance(tuning, dict):
        out["tuning"] = {k: v for k, v in tuning.items() if not analyzer_param(k)}
    layout = doc.get("layout")
    gone = {f"device:{r}" for r in roles}
    if isinstance(layout, dict) and gone & set(layout):
        out["layout"] = {k: v for k, v in layout.items() if k not in gone}
    return doc if out == doc else out


def install_tuning(docs: Iterable[tuple[str, Any]], pick: str | None = None
                   ) -> tuple[dict[str, Any], list[str]]:
    """The analyzers' tuning the loadable patches take, from install files
    `docs` ((its name, its document)): `pick`'s alone when given, else each
    analyzer's values where every install that tunes it agrees. Returns (the
    values, words for an analyzer left untuned because installs disagree)."""
    tunings: list[tuple[str, dict]] = []
    for name, doc in docs:
        t = doc.get("tuning") if isinstance(doc, dict) else None
        if isinstance(t, dict) and (pick is None or name == pick):
            tunings.append((name, {k: v for k, v in t.items() if analyzer_param(k)}))
    by_id: dict[str, list[tuple[str, dict]]] = {}
    for name, t in tunings:
        for ident in sorted({k.split(".")[1] for k in t}):
            by_id.setdefault(ident, []).append(
                (name, {k: v for k, v in t.items() if k.split(".")[1] == ident}))
    out: dict[str, Any] = {}
    said: list[str] = []
    for ident, found in by_id.items():
        if all(t == found[0][1] for _, t in found):
            out.update(found[0][1])
        else:
            said.append(f"analyzer {ident}: the installs {', '.join(n for n, _ in found)} tune "
                        "it differently — no tuning folded; name one with --install")
    return out, said


def _read(path: Path) -> Any:
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return None


def _entries(doc: Any) -> list[dict]:
    if not isinstance(doc, dict):
        return []
    out = [e for e in doc.get("devices") or () if isinstance(e, dict)]
    out += [w["entry"] for w in doc.get("unwritten") or ()
            if isinstance(w, dict) and isinstance(w.get("entry"), dict)]
    return out


def _setup(e: Mapping) -> dict:
    return {"source": e.get("source") or G.ANALYZER_DEFAULT_SOURCE,
            "taps": _taps(e.get("taps")), "name": str(e.get("name") or "")}


def patch_files(library: Path) -> list[Path]:
    """The library's patches that may carry device members: ``patches/*.json``
    and one folder down, a dot-file and a backup left out."""
    folder = Path(library) / "patches"
    if not folder.is_dir():
        return []
    return sorted(p for p in [*folder.glob("*.json"), *folder.glob("*/*.json")]
                  if p.is_file() and not p.name.startswith(".") and ".bak-" not in p.name)


def rig_of(library: Path, home: Path, *, devices_file: str, copy_file: str,
           installs: Iterable[tuple[str, Any]] = (), install: str | None = None
           ) -> tuple[Rig, dict[str, str], set[str], list[str]]:
    """What this step reads from library `library` and this Mac's `home`
    before anything is rewritten: the `Rig` (each analyzer's setup from the
    library's device list `devices_file`, else this Mac's copy `copy_file`,
    else the one a patch's members give it — where patches set one up
    differently, the setup on an interface the list holds, else the first by
    file, said; the tuning `install_tuning` folds from `installs`, `install`
    the one named), the interfaces this Mac had (role → its ``device``), the
    roles of every analyzer and interface the lists held, and the words for
    what was guessed or left."""
    said: list[str] = []
    shared = _entries(_read(Path(library) / devices_file))
    mine = _entries(_read(Path(home) / copy_file))
    entries: dict[str, dict] = {}
    interfaces: dict[str, str] = {}
    roles = {str(e.get("role")) for e in [*shared, *mine] if retired(e)}
    for e in [*shared, *mine]:
        role = e.get("role")
        if e.get("kind") == ANALYZER_KIND and analyzer_id(role):
            entries.setdefault(role, _setup(e))
        elif e.get("kind") == AUDIO_IN_KIND and isinstance(role, str) and role:
            interfaces.setdefault(role, str(e.get("device") or ""))
    found: dict[str, list[tuple[str, dict]]] = {}
    for path in patch_files(library):
        doc = _read(path)
        for e in (doc.get(DEVICES_KEY) or ()) if isinstance(doc, dict) else ():
            if (isinstance(e, dict) and e.get("kind") == ANALYZER_KIND
                    and analyzer_id(e.get("role")) and e["role"] not in entries):
                found.setdefault(e["role"], []).append((path.name, _setup(e)))
    guessed = set()
    for ident, setups in sorted(found.items()):
        ranked = sorted(setups, key=lambda s: s[1]["source"] not in interfaces)
        entries[ident] = ranked[0][1]
        guessed.add(ident)
        differ = sorted({n for n, s in setups if s != ranked[0][1]})
        said.append(f"analyzer {ident}: no device list entry; set up as the patch "
                    f"{ranked[0][0]} has it (on {ranked[0][1]['source']})"
                    + (f" — {', '.join(differ)} set it up differently" if differ else ""))
    tuning, more = install_tuning(installs, install)
    said += more
    return Rig(entries, tuning, frozenset(guessed)), interfaces, roles, said


INPUTS_SCHEMA = "inputs/1"     # `inputs.SCHEMA`, restated
UNREAD_INPUTS = ("inputs.json does not read as inputs/1: left as it is; add the inputs on "
                 "the AUDIO page")


def inputs(doc: Any, wanted: Mapping[str, str], seed: tuple[str, str] | None = None
           ) -> tuple[dict | None, list[str]]:
    """This Mac's inputs file `doc` (None: there is none) with an input per
    `wanted` name (role → device) it lacks, gain 1; with no file, `seed` (the
    input a first launch makes, (name, device)) first. Returns (the document
    to write, or None when nothing changes; words per input added). A file
    that doesn't read is never written over: (None, why)."""
    if doc is not None and (not isinstance(doc, dict) or doc.get("schema") != INPUTS_SCHEMA
                            or not isinstance(doc.get("inputs"), dict)):
        return None, [UNREAD_INPUTS]
    have = dict(doc["inputs"]) if doc is not None else {}
    said: list[str] = []
    if doc is None and seed is not None and seed[0] not in wanted:
        have[seed[0]] = {"device": seed[1], "gain": 1.0}
        said.append(f"input {seed[0]} on {seed[1] or 'no device'} (a first launch's)")
    for name, device in wanted.items():
        if name in have:
            continue
        have[name] = {"device": device, "gain": 1.0}
        said.append(f"input {name} on {device or 'no device'}")
    if not said:
        return None, []
    return {"schema": INPUTS_SCHEMA, "inputs": have}, said
