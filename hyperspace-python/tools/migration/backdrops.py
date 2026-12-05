"""Each backdrop node as the composite it always was.

A backdrop laid the picture wired into its `scene` port over the one wired
into its `image`, at its alpha (`backdrop.alpha` for `backdrop`,
`backdrop.<n>.alpha` for `backdrop.<n>`). A composite does the same with
its `over` and `under` and its own `under_alpha`, so each backdrop of a
wired section or a patch becomes a new composite, numbered past every
composite the document already names:

- its entry (or, for `backdrop` declared by a wire alone, a new one) →
  `{"kind": "composite", "instance": n}`, blend over;
- a wire into `<backdrop>.scene` → into `<composite>.over`, into
  `<backdrop>.image` → into `<composite>.under` (a channel wired straight
  in stays wired straight in), a wire out of it → out of the composite;
- its name in the section's `keys`, a patch's `ports`, the layout and
  every other mention (`render:<backdrop>` on the canvas, in groups and
  node mode) → the composite's;
- its alpha id → `<composite>.under_alpha`, and its black-is-clear knobs
  `key.<backdrop>.*` → `key.<composite>.*`, in values, rows, macros and
  modifiers.

`backdrop.alpha` was the view's and existed with no backdrop in the
graph: where a loadable patch has no first backdrop its value goes, and
every row on it, said. A patch's row onto a backdrop it does not hold
drives the host's, so it is kept as it is and said (`fragment`).
"""

from __future__ import annotations

import re
from typing import Any

from hyperspace import graph as G
from hyperspace.params import key_ids

KIND = "backdrop"
_NAME = re.compile(r"backdrop(?:\.([1-9][0-9]*))?")
_COMPOSITE = re.compile(r"composite(?:\.([1-9][0-9]*))?")
# what a document keeps beside its graph that may name a param or a canvas id
_ROW_KEYS = ("routes", "desk", "bindings")
NO_BACKDROP_NOTE = ("{pid}: there is no backdrop in this patch, so its alpha laid nothing — "
                    "the {n} row{s} on it dropped")
BACKDROP_NOTE = "{old} is {new} now: {new}.over takes the scene, {new}.under the picture"
HOST_ROW_NOTE = ("{key} row {source} → {pid}: it drives the host's backdrop, which is a "
                 "composite now, under a name this patch cannot know — kept as it is; "
                 "learn it again onto that composite's under alpha")


def _number(m: re.Match | None) -> int | None:
    if m is None:
        return None
    return int(m.group(1)) if m.group(1) else 1


def _node(end: Any) -> str | None:
    """The node a wire's `from` names, else None."""
    return end if isinstance(end, str) else None


def _dst_node(end: Any) -> str | None:
    """The node a wire's `to` names (`backdrop.2.scene` → `backdrop.2`)."""
    return end.rpartition(".")[0] if isinstance(end, str) and "." in end else None


def _entry_name(e: Any, kind: str) -> str | None:
    if not isinstance(e, dict) or e.get("kind") != kind:
        return None
    n = e.get("instance", 1)
    if not isinstance(n, int) or isinstance(n, bool) or n < 1:
        return None
    return kind if n == 1 else f"{kind}.{n}"


def renames(nodes: list, wires: list, ports: list | None = None) -> dict[str, str]:
    """Backdrop name → its composite's name, for every backdrop `nodes`
    declares or `wires` (or a patch's `ports`) name, in instance order; the
    composites numbered past the highest the document names."""
    backdrops: set[str] = set()
    held: set[int] = set()
    for e in nodes:
        name = _entry_name(e, KIND)
        if name is not None:
            backdrops.add(name)
        name = _entry_name(e, "composite")
        if name is not None:
            held.add(_number(_COMPOSITE.fullmatch(name)) or 1)
    ends: list[Any] = []
    for w in [*wires, *(ports or ())]:
        if isinstance(w, dict):
            ends += [_node(w.get("from")), _dst_node(w.get("to"))]
    for end in ends:
        if not isinstance(end, str):
            continue
        if _NAME.fullmatch(end):
            backdrops.add(end)
        m = _COMPOSITE.fullmatch(end)
        if m is not None:
            held.add(_number(m) or 1)
    out: dict[str, str] = {}
    k = max(held, default=0)
    for name in sorted(backdrops, key=lambda x: _number(_NAME.fullmatch(x)) or 1):
        k += 1
        out[name] = G.CompositeAt(k).name
    return out


_PORTS = {"scene": "over", "image": "under"}


def _end(end: Any, names: dict[str, str], *, into: bool) -> Any:
    if not isinstance(end, str):
        return end
    if not into:
        return names.get(end, end)
    node, _, port = end.rpartition(".")
    if node in names:
        return f"{names[node]}.{_PORTS.get(port, port)}"
    return end


def _entry(comp: str) -> dict:
    """Composite `comp`'s entry (`composite.3` → instance 3), blend over."""
    return G.CompositeAt(_number(_COMPOSITE.fullmatch(comp)) or 1).to_json()


def rewired(nodes: list, wires: list, keys: list | None, names: dict[str, str]
            ) -> tuple[list, list, list | None]:
    """(nodes, wires, keys) with each backdrop of `names` its composite:
    its entry in place (a backdrop declared by a wire alone gets its entry
    after the others), its wires on the composite's ports."""
    out_nodes: list = []
    done: set[str] = set()
    for e in nodes:
        name = _entry_name(e, KIND)
        if name is not None and name in names:
            if name not in done:
                out_nodes.append(_entry(names[name]))
                done.add(name)
            continue
        out_nodes.append(e)
    for name, comp in names.items():
        if name not in done:
            out_nodes.append(_entry(comp))
    out_wires = [{**w, "from": _end(w.get("from"), names, into=False),
                  "to": _end(w.get("to"), names, into=True)} if isinstance(w, dict) else w
                 for w in wires]
    out_keys = [names.get(k, k) if isinstance(k, str) else k for k in keys] \
        if isinstance(keys, list) else keys
    return out_nodes, out_wires, out_keys


def section(sec: dict) -> tuple[dict, dict[str, str]]:
    """A wired section (its `nodes`, `wires` and `keys`) with every backdrop
    it names a composite, and the renames (backdrop → composite) that made
    them; the section itself, and none, when it names no backdrop."""
    nodes = list(sec.get("nodes") or [])
    wires = list(sec.get("wires") or [])
    names = renames(nodes, wires)
    if not names:
        return sec, {}
    nodes, wires, keys = rewired(nodes, wires, sec.get(G.KEYS_KEY), names)
    out = {**sec, "nodes": nodes, "wires": wires}
    if keys is not None:
        out[G.KEYS_KEY] = keys
    return out, names


def rest(doc: dict, names: dict[str, str]) -> dict:
    """A document's keys beside its graph with each backdrop of `names`
    mentioned as its composite (its alpha id, its canvas node)."""
    table = ids(names)
    return {k: (v if k in ("graph", "schema", "name", "note") else retarget(v, table))
            for k, v in doc.items()}


def alpha_of(name: str) -> str:
    """A backdrop's alpha id: `backdrop.alpha`, `backdrop.2.alpha` …"""
    return f"{name}.alpha"


def ids(names: dict[str, str]) -> dict[str, str]:
    """Every id a backdrop of `names` was mentioned by outside its graph →
    its composite's: the alpha param, its black-is-clear knobs
    (`key.backdrop.level` …), the canvas node."""
    out: dict[str, str] = {}
    for name, comp in names.items():
        out[alpha_of(name)] = f"{comp}.under_alpha"
        out.update(zip(key_ids(name), key_ids(comp), strict=True))
        out[f"render:{name}"] = f"render:{comp}"
    return out


def retarget(obj: Any, table: dict[str, str]) -> Any:
    """`obj` with every string (and every key of a map) `table` names
    replaced by what it names; `obj` itself when nothing changed."""
    if not table:
        return obj

    def walk(v: Any) -> Any:
        if isinstance(v, str):
            return table.get(v, v)
        if isinstance(v, dict):
            return {(table.get(k, k) if isinstance(k, str) else k): walk(x) for k, x in v.items()}
        if isinstance(v, list):
            return [walk(x) for x in v]
        return v
    got = walk(obj)
    return obj if got == obj else got


def _gone_alphas(doc: dict, names: dict[str, str]) -> set[str]:
    """The backdrop alpha ids `doc` names (values, rows) of no backdrop it holds."""
    found: set[str] = set()
    values = doc.get("values")
    if isinstance(values, dict):
        found |= {k for k in values if isinstance(k, str)}
    for key in _ROW_KEYS:
        for r in doc.get(key) or ():
            if isinstance(r, dict) and isinstance(r.get("target"), str):
                found.add(r["target"])
    return {pid for pid in found if pid.endswith(".alpha")
            and _NAME.fullmatch(pid[:-len(".alpha")]) and pid[:-len(".alpha")] not in names}


def _drop_gone(doc: dict, gone: set[str]) -> tuple[dict, list[str]]:
    """`doc` without the values and rows on the alpha ids `gone`, and a note each."""
    if not gone:
        return doc, []
    out = dict(doc)
    if isinstance(out.get("values"), dict):
        out["values"] = {k: v for k, v in out["values"].items() if k not in gone}
    dropped: dict[str, int] = {}
    for key in _ROW_KEYS:
        rows = out.get(key)
        if isinstance(rows, list):
            keep = []
            for r in rows:
                if isinstance(r, dict) and isinstance(r.get("target"), str) \
                        and r["target"] in gone:
                    dropped[r["target"]] = dropped.get(r["target"], 0) + 1
                    continue
                keep.append(r)
            out[key] = keep
    notes = [NO_BACKDROP_NOTE.format(pid=pid, n=n, s="s" if n != 1 else "")
             for pid, n in sorted(dropped.items())]
    return out, notes


def loadable(doc: dict) -> tuple[dict, list[str], dict[str, str]]:
    """A loadable patch with every backdrop of its wired section a composite
    (the module's rules). Returns (the document, the notes, the renames:
    backdrop → the composite it became); the document itself when it names
    no backdrop, or holds no wired section."""
    if not isinstance(doc, dict):
        return doc, [], {}
    sec = doc.get("graph")
    if not isinstance(sec, dict) or sec.get(G.FRAME_KEY) != G.WIRED_FRAME:
        # (an old section is wired first: `graphmigrate.migrate` makes its
        # backdrop a composite as it does)
        return doc, [], {}
    names = renames(list(sec.get("nodes") or []), list(sec.get("wires") or []))
    out, notes = _drop_gone(doc, _gone_alphas(doc, names))
    if not names:
        return out, notes, {}
    graph, _ = section(sec)
    out = {**rest(out, names), "graph": graph}
    notes += [BACKDROP_NOTE.format(old=old, new=new) for old, new in names.items()]
    return out, notes, names


def _host_rows(doc: dict, gone: set[str]) -> list[str]:
    """The notes for a patch's rows onto a backdrop alpha it does not hold:
    the host's backdrop, which became a composite of a name the patch
    cannot know. Each row is kept as it is."""
    return [HOST_ROW_NOTE.format(key=key, source=r.get("source"), pid=r["target"])
            for key in _ROW_KEYS for r in doc.get(key) or ()
            if isinstance(r, dict) and isinstance(r.get("target"), str)
            and r["target"] in gone]


def fragment(doc: dict, notes: list[str] | None = None) -> dict:
    """A patch with every backdrop it holds a composite (the module's
    rules, its boundary `ports` too); the patch itself when it names none.
    A row onto a backdrop alpha the patch does not hold drives the host's
    backdrop, whose composite's name no patch can know: it is kept as it
    is, and said in `notes` (`HOST_ROW_NOTE`). A value on one is no
    member's (`patches.check` refuses it) and goes."""
    if not isinstance(doc, dict):
        return doc
    nodes = doc.get("nodes") if isinstance(doc.get("nodes"), list) else []
    wires = doc.get("wires") if isinstance(doc.get("wires"), list) else []
    ports = doc.get("ports") if isinstance(doc.get("ports"), list) else None
    names = renames(nodes, wires, ports)
    gone = _gone_alphas(doc, names)
    if notes is not None:
        notes += _host_rows(doc, gone)
    out = doc
    if gone and isinstance(doc.get("values"), dict):
        out = {**doc, "values": {k: v for k, v in doc["values"].items() if k not in gone}}
    if not names:
        return out
    nodes, wires, keys = rewired(nodes, wires, doc.get(G.KEYS_KEY), names)
    table = ids(names)
    out = {k: (v if k in ("nodes", "wires", "ports", G.KEYS_KEY, "schema", "name", "note")
               else retarget(v, table)) for k, v in out.items()}
    if "nodes" in doc:
        out["nodes"] = nodes
    if "wires" in doc:
        out["wires"] = wires
    if keys is not None:
        out[G.KEYS_KEY] = keys
    if ports is not None:
        out["ports"] = [{**p, **({"from": names.get(p["from"], p["from"])}
                                 if isinstance(p.get("from"), str) else {}),
                         **({"to": _end(p["to"], names, into=True)}
                            if isinstance(p.get("to"), str) else {})}
                        if isinstance(p, dict) else p for p in ports]
    return out
