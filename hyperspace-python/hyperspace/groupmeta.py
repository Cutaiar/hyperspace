"""A group's meta members: the analyzers a spawnable patch carries, landed in
the meta controller (`library.MetaState.analyzers`), never in a deck's patch.

**The group's form** (``analyzers`` in a patch file, beside its look members)::

    "analyzers": {
      "kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]], "name": "kick",
               "tuning": {"gain": 0.9, "layout": {"bands": [...]}, "0.atk": 0.2}},
      "vox":  {"source": "blackhole-16ch", "taps": [[9, 0.5], [10, 0.5]]}
    }

An id is a role (lower case words joined by dashes); ``source`` the role of an
audio input as detection names it on every Mac: a catalog model's
(``blackhole-16ch``), or for any other interface the slug of its name
(``scarlett-18i20-usb``, `devicecatalog.role_of`), or one of the engine's own
sources (`ENGINE_SOURCES`), and never a Mac's own name for a device; ``taps``
``[channel, gain]`` pairs, the channel 1-based, and within the model's inputs
where the catalog knows them;
``tuning`` the analyzer's own settings, what ``band.<id>.<key>`` holds
(``layout`` a band layout object). `refusals` says why a group's analyzers
would not land.

**Spawning** (`land`) puts each analyzer in the meta controller under its id,
its tuning landed as its values (held until its device opens:
`MetaRegistry.hold`), and records the group by its patch name
(`MetaState.meta_groups`: ``{"patch", "members", "name"}``). **Ids are the contract
with patches**: a group always lands the same ids, so every patch whose rows
name them (``lane@kick:2``) is live again. **An id the meta controller has is
replaced** by the group's definition and tuning, and said; the group spawned
last owns it, and it leaves any other group's members.

**Deleting the group** (`remove`) takes its members out of the meta
controller; the rows on their lanes rest. **Update patch** writes the
members as they run now, tuning included (`members_doc`).

The caller makes the undo step (`undo.push_meta`): the meta controller's
mark carries the analyzers and the groups (`MetaState.mark`).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from typing import Any

from . import devicecatalog as cat

ANALYZERS = "analyzers"
# the sources the audio engine runs itself (`audio.INTERNAL_SOURCES`, which this
# leaf may not import: tests/graph/test_meta_members.py holds the two equal)
ENGINE_SOURCES = ("mic", "file", "mix", "audio")
ENTRY_KEYS = ("source", "taps", "name", "tuning")
WHOLE = ("gain", "dyn", "trim", "notes", "floor", "layout")       # an analyzer's own settings past its bands'


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def loose_setting(key: Any) -> bool:
    """Could `key` be an analyzer's setting: one of `WHOLE`, or ``<band>.<name>``?"""
    if not isinstance(key, str):
        return False
    n, dot, rest = key.partition(".")
    return key in WHOLE or (bool(dot) and n.isdecimal() and bool(rest) and "." not in rest)


def _tuning(aid: str, tuning: Any, setting: Callable[[Any], bool]) -> list[str]:
    from .analyzer import layout_refusal
    if not isinstance(tuning, Mapping):
        return [f"{aid}: tuning is a table of settings, not {type(tuning).__name__}"]
    out = []
    for key, value in tuning.items():
        if not setting(key):
            out.append(f"{aid}: tuning {key!r} is no setting of an analyzer")
        elif key == "layout":
            why = layout_refusal(value)
            if why is not None:
                out.append(f"{aid}: tuning layout: {why}")
        elif not isinstance(value, (int, float)):
            out.append(f"{aid}: tuning {key} is a number, not {value!r}")
    return out


def refusals(analyzers: Any, setting: Callable[[Any], bool] = loose_setting) -> list[str]:
    """Why a group's ``analyzers`` would not land, in words; [] when they would.
    `setting`: which tuning keys are an analyzer's (`tools/group_check.py` asks an
    analyzer the engine makes)."""
    if not isinstance(analyzers, Mapping):
        return [f"{ANALYZERS} is a table of analyzers by id, not {type(analyzers).__name__}"]
    out: list[str] = []
    for aid, entry in analyzers.items():
        if not isinstance(aid, str) or not cat.ROLE_RE.match(aid) or aid.isdecimal():
            out.append(f"{aid!r}: an analyzer id is lower case words joined by dashes")
            continue
        if not isinstance(entry, Mapping):
            out.append(f"{aid}: an analyzer is a table, not {type(entry).__name__}")
            continue
        extra = sorted(set(entry) - set(ENTRY_KEYS))
        if extra:
            out.append(f"{aid}: no key {', '.join(map(repr, extra))} in an analyzer")
        source = entry.get("source")
        model = next((m for m in cat.MODELS if m.role == source), None)
        if model is not None and model.bus != cat.AUDIO:
            out.append(f"{aid}: source {source} is a {model.name}, which has no audio inputs")
        elif model is None and source not in ENGINE_SOURCES and not (
                isinstance(source, str) and cat.ROLE_RE.match(source)):
            out.append(f"{aid}: source {source!r} is no device role: a catalog model's, an "
                       "audio input's name as detection gives it (lower case words joined "
                       f"by dashes), or one of {', '.join(ENGINE_SOURCES)}")
        taps = entry.get("taps", [[1, 1.0]])
        if not isinstance(taps, list) or not taps:
            out.append(f"{aid}: taps is a list of [channel, gain]")
            taps = []
        for tap in taps:
            if not (isinstance(tap, list) and len(tap) == 2 and isinstance(tap[0], int)
                    and not isinstance(tap[0], bool) and _number(tap[1])):
                out.append(f"{aid}: tap {tap!r} is not [channel, gain]")
                continue
            ch, gain = tap
            if ch < 1 or (model is not None and model.inputs and ch > model.inputs):
                limit = f"1 to {model.inputs}" if model is not None and model.inputs else "from 1"
                out.append(f"{aid}: channel {ch} is past the {source}'s inputs ({limit})")
            if not 0.0 <= gain <= 1.0:
                out.append(f"{aid}: a tap's gain is 0 to 1, not {gain}")
        if "name" in entry and not isinstance(entry["name"], str):
            out.append(f"{aid}: name is text")
        if "tuning" in entry:
            out += _tuning(aid, entry["tuning"], setting)
    return out


def definition(entry: Mapping) -> dict[str, Any]:
    """An analyzer as the meta controller holds it: its source, taps and name."""
    out: dict[str, Any] = {"source": str(entry["source"]),
                           "taps": [list(t) for t in entry.get("taps", [[1, 1.0]])]}
    if entry.get("name"):
        out["name"] = str(entry["name"])
    return out


def tuning_values(aid: str, tuning: Mapping) -> dict[str, Any]:
    """An analyzer's tuning as the meta controller's values, ``band.<id>.<key>``
    (a layout as its text)."""
    return {f"band.{aid}.{k}": (json.dumps(v, sort_keys=True) if k == "layout" else v)
            for k, v in tuning.items()}


def land(lib: Any, patch: str, analyzers: Mapping, name: Any = None) -> list[str]:
    """Group `patch`'s analyzers into the meta controller (the module's words),
    the group called `name` (the patch's, else its slug). Returns the ids it
    replaced, in the group's order."""
    meta = lib.meta_state
    replaced = [aid for aid in analyzers if aid in meta.analyzers]
    for other in meta.meta_groups.values():
        other["members"] = [m for m in other.get("members", ()) if m not in analyzers]
    meta.meta_groups = {k: g for k, g in meta.meta_groups.items() if g.get("members")}
    values: dict[str, Any] = {}
    for aid, entry in analyzers.items():
        meta.analyzers[aid] = definition(entry)
        values.update(tuning_values(aid, entry.get("tuning") or {}))
    meta.meta_groups[patch] = {"patch": patch, "members": list(analyzers),
                               **({"name": str(name)} if name else {})}
    if values and getattr(lib, "reg", None) is not None:
        lib.restore(values)
    return replaced


def remove(lib: Any, patch: str) -> list[str]:
    """Group `patch`'s members out of the meta controller; the ids that left."""
    meta = lib.meta_state
    g = meta.meta_groups.pop(patch, None)
    if g is None:
        return []
    gone = [m for m in g.get("members", ()) if m in meta.analyzers]
    for m in gone:
        del meta.analyzers[m]
    return gone


def members_doc(lib: Any, patch: str) -> dict[str, dict]:
    """Group `patch`'s members as a group file holds them, as they run now:
    each definition and its tuning, the values the meta controller holds for it."""
    meta = lib.meta_state
    g = meta.meta_groups.get(patch)
    if g is None:
        return {}
    reg = getattr(lib, "reg", None)
    snap = {**meta.waiting(), **(reg.snapshot(part="shared_meta") if reg is not None else {})}
    out: dict[str, dict] = {}
    for aid in g.get("members", ()):
        if aid not in meta.analyzers:
            continue
        pre = f"band.{aid}."
        tuning: dict[str, Any] = {}
        for pid, v in snap.items():
            if not pid.startswith(pre):
                continue
            key = pid[len(pre):]
            if key == "layout":
                try:
                    v = json.loads(v)
                except (TypeError, ValueError):
                    continue
            elif not loose_setting(key) or not isinstance(v, (int, float)):
                continue
            tuning[key] = v
        out[aid] = {**meta.analyzers[aid], **({"tuning": tuning} if tuning else {})}
    return out


def entries(analyzers: Mapping[str, Mapping], listed: set[str]) -> list[dict]:
    """The registry's entries for the meta controller's analyzers, and for each
    source no entry in `listed` (roles) is and the engine doesn't run itself: an
    ``audio-in`` by its catalog role."""
    out: list[dict] = []
    sources: list[str] = []
    for aid, d in analyzers.items():
        out.append({"role": aid, "kind": "analyzer", "source": d["source"],
                    "taps": [list(t) for t in d.get("taps", [[1, 1.0]])],
                    **({"name": d["name"]} if d.get("name") else {})})
        if (d["source"] not in listed and d["source"] not in sources
                and d["source"] not in ENGINE_SOURCES):
            sources.append(d["source"])
    return [*({"role": s, "kind": "audio-in", "device": s, "catalog": True} for s in sources), *out]
