"""A hand mask's camera as a wire into its `camera` port.

Up to `hyperspace.loadable/21`, `hyperspace.patch/12` and
`hyperspace.bindings/11` a hand mask chose whose eye its fingertips are seen
through by a param, `handmask.<n>.eye`: 0 the hands layer's, 1 "the scene's",
which was the first scene's camera, `camera.1`.

Today a hand mask sees through the camera node wired into its `camera`
(`camera.<k>` → `handmask.<n>.camera`), and through the hands layer's camera
with none wired; it has no such param. So:

- a value of 0 (or none) is no wire; a value k from 1 is a wire from
  `camera.<k>` into the mask's `camera` when the section (or patch) holds
  that camera and that mask, else no wire, said;
- anything else naming the param — a row's target or `param:<id>` source, a
  macro's or modifier's target, a wire into its knob port, a patch's inlet,
  a group patch's value, a device's send (`machine.sends_text`,
  `devices_doc`) — has nothing left to drive or read, and is dropped, said.

A document's words (`schema`, `name`, `note`) are left as they are. On a
document in today's form it changes nothing. It runs last, after every
older step.
"""

from __future__ import annotations

import re
from typing import Any

_OLD = re.compile(r"handmask\.([1-9][0-9]*)\.eye")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
CAMERA = "camera"
GONE = ("dropped {what}: {pid}, a hand mask's camera choice, is a wire into "
        "its camera now")
NO_CAMERA = ("{mask} saw through {camera}, which {where} does not hold: the mask "
             "sees through the hands layer's camera")


def old(x: Any) -> bool:
    """Whether `x` names the old choice (`handmask.2.eye`, `param:handmask.2.eye`)."""
    if not isinstance(x, str):
        return False
    return bool(_OLD.fullmatch(x.removeprefix("param:")))


# the fields of an entry that hold a param's id or a port: a row's and a
# route's ends, a macro or modifier subscriber's param, a wire's ends, a
# patch port's end and what it was — never a name, a label or a note
REFS = ("source", "target", "base", "param", "from", "to", "was")
# an entry's field holding a route by its ends: a macro subscriber's depth
NESTED = ("depth",)


def _named(e: Any) -> str | None:
    """The old id a row, wire, port or subscriber names in its reference
    fields (`REFS`, and those of a route it holds, `NESTED`), or None; a
    bare string, itself."""
    if isinstance(e, dict):
        got = next((e[k] for k in REFS if old(e.get(k))), None)
        if got is not None:
            return got
        return next((x for k in NESTED if (x := _named(e.get(k))) is not None), None)
    return e if old(e) else None


def _strip(v: Any, notes: list[str], what: str = "an entry") -> Any:
    """`v` less every list entry, and every dict key, naming the old choice."""
    if isinstance(v, list):
        out = []
        for e in v:
            pid = _named(e)
            if pid is not None:
                notes.append(GONE.format(what=_what(e, what), pid=pid.removeprefix("param:")))
                continue
            out.append(_strip(e, notes, what))
        return out
    if isinstance(v, dict):
        out = {}
        for k, x in v.items():
            if old(k):
                notes.append(GONE.format(what=f"{what}'s {k}", pid=k))
                continue
            out[k] = _strip(x, notes, k if isinstance(k, str) else what)
        return out
    return v


def _what(e: Any, where: str) -> str:
    if isinstance(e, dict) and isinstance(e.get("depth"), dict):
        return f"the depth subscriber on {_what(e['depth'], where)}"
    if isinstance(e, dict) and "from" in e and "to" in e:
        return f"the wire {e['from']} → {e['to']}"
    if isinstance(e, dict) and "source" in e and "target" in e:
        return f"the row {e['source']} → {e['target']}"
    return f"an entry of {where}"


def _held(nodes: list, wires: list, kind: str, n: int) -> bool:
    """Whether the nodes or the wires hold node `<kind>.<n>`."""
    name = f"{kind}.{n}"
    return (any(isinstance(e, dict) and e.get("kind") == kind and e.get("instance", 1) == n
                for e in nodes)
            or any(isinstance(w, dict) and (w.get("from") == name
                                            or str(w.get("to", "")).startswith(f"{name}."))
                   for w in wires))


def _choice(k: Any) -> int:
    if isinstance(k, bool) or not isinstance(k, (int, float)):
        return 0
    return int(k)


def _wired(values: dict, nodes: list, wires: list, where: str, notes: list[str]) -> list:
    """`wires` with a wire from each chosen camera into its mask's `camera`."""
    out = list(wires)
    for pid, k in values.items():
        m = _OLD.fullmatch(pid) if isinstance(pid, str) else None
        if m is None:
            continue
        n, k = int(m.group(1)), _choice(k)
        mask = f"handmask.{n}"
        if k < 1:
            continue
        if not _held(nodes, wires, "handmask", n):
            notes.append(GONE.format(what="a value", pid=pid))
            continue
        cam = f"{CAMERA}.{k}"
        if not _held(nodes, wires, CAMERA, k):
            notes.append(NO_CAMERA.format(mask=mask, camera=cam, where=where))
            continue
        wire = {"from": cam, "to": f"{mask}.{CAMERA}"}
        if not any(isinstance(w, dict) and w.get("to") == wire["to"] for w in out):
            out.append(wire)
    return out


def _lift(doc: dict, nodes_at: tuple[str, ...], where: str, notes: list[str]) -> dict:
    """The document with the choice's values made wires (the section at
    `nodes_at`: the loadable's ``graph``, or the patch itself) and every
    other mention dropped."""
    values = doc.get("values") if isinstance(doc.get("values"), dict) else {}
    holder = doc
    for k in nodes_at:
        holder = holder.get(k) if isinstance(holder, dict) else None
    out = {k: v if k in _WORDS else _strip(v, notes, k) for k, v in doc.items()}
    if isinstance(holder, dict):
        nodes = holder.get("nodes") if isinstance(holder.get("nodes"), list) else []
        wires = holder.get("wires") if isinstance(holder.get("wires"), list) else []
        kept = [w for w in wires if _named(w) is None]
        got = _wired(values, nodes, kept, where, notes)
        target = out
        for k in nodes_at:
            target[k] = dict(target[k])
            target = target[k]
        if got != kept or "wires" in holder:
            target["wires"] = got
    # (the values' choices were said as wires or as no camera, not as dropped)
    return out


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with each hand mask's chosen camera wired into its
    `camera` and every other mention of the old choice dropped, said into
    `notes`. The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = _lift(doc, ("graph",), "the look", said)
    if out == doc:
        return doc
    if notes is not None:
        notes += _said(said)
    return out


def fragment(doc: Any, notes: list[str] | None = None) -> Any:
    """A patch with each hand mask's chosen camera wired into its `camera`
    (when the patch holds that camera) and every other mention of the old
    choice dropped, said into `notes`. The patch itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = _lift(doc, (), "the patch", said)
    if out == doc:
        return doc
    if notes is not None:
        notes += _said(said)
    return out


def _said(notes: list[str]) -> list[str]:
    """The notes less a value's own drop: a value is said as its wire's."""
    return [n for n in notes if not n.startswith("dropped values's ")]


def rows(table: Any, notes: list[str] | None = None) -> Any:
    """A bindings table's rows (or any list of rows) less each one naming the
    old choice, said into `notes`."""
    said: list[str] = []
    out = _strip(table, said, "the bindings")
    if notes is not None:
        notes += said
    return out
