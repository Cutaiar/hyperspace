"""Every effect's pictures as its slots by the id rule, from 1.

Up to `hyperspace.loadable/23`, `hyperspace.patch/14` and
`hyperspace.bindings/13` an effect node's first picture was the node
itself: a wire went into `acid.1.image` (its `aux`, `field`, `stack`) and
out of `acid.1`, its black is clear was `acid.1.key.<knob>`, and only a
slot past the first had a name of its own (`acid.1.slot.2`). Today every
picture is a slot, `acid.1.slot.1` the first, and the effect node `acid.1`
holds its knobs alone (a field into a knob still goes into `acid.1.<knob>`).

This step rewrites every mention of an effect's first picture:

- a wire's `from` (`acid.1` → `acid.1.slot.1`) and its `to` on a picture
  port (`acid.1.image` → `acid.1.slot.1.image`; a knob's port as it is),
  a section's `keys`, a patch's `ports` (`from`, `to`, and `was`: an
  inlet's names a node, an outlet's a port);
- a canvas id naming its picture ports (`rout:acid.1` →
  `rout:acid.1.slot.1`, `rin:acid.1/image` → `rin:acid.1.slot.1/image`;
  the node, `render:acid.1`, as it is) in the layout;
- a keyed effect's black is clear (`acid.1.key.level` →
  `acid.1.slot.1.key.level`): a value's id, and a reference field's
  (`REFS`: a row's or route's ends and `scale`, a macro or modifier
  subscriber's param, a sink's `param:<id>` source) wherever the document
  holds one, a bindings row's ends and `scale`, a device's send.

Names, notes and labels are never touched, and the step says nothing (it
changes no look). It is idempotent: a name already in today's form is left
alone.
"""

from __future__ import annotations

from typing import Any

from hyperspace import graph as G
from hyperspace.view import KEY_KNOBS

# an effect's picture ports: its first slot's today
PICTURE_PORTS = frozenset(G.PORT_NAMES)
# the fields of an entry that name a param: a row's or route's ends and its
# `scale`, a macro or modifier subscriber's param — never a name, a label or a note
REFS = ("source", "target", "base", "param", "scale")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
_CANVAS_PICTURES = ("rin:", "rout:")
MOVED = "{old} is {new} (an effect's first picture is its slot 1)"


def _is_effect(name: Any) -> bool:
    return isinstance(name, str) and G.wire_node_kind(name) == "effect"


def node(name: Any) -> Any:
    """A wire's `from` (or an inlet's `was`) in today's form: an effect
    node's picture is its slot 1 (`acid.1` → `acid.1.slot.1`)."""
    return G.slot_name(name, 1) if _is_effect(name) else name


def end(dst: Any) -> Any:
    """A wire's `to` (or an outlet's `was`) in today's form: an effect
    node's picture port is its slot 1's (`acid.1.image` →
    `acid.1.slot.1.image`); a knob's port as it is."""
    if not isinstance(dst, str) or "." not in dst:
        return dst
    head, _, port = dst.rpartition(".")
    if port in PICTURE_PORTS and _is_effect(head):
        return f"{G.slot_name(head, 1)}.{port}"
    return dst


def rename(x: Any) -> Any:
    """A param id (or a `param:<id>` source) in today's form: a keyed
    effect's black is clear is its slot 1's (`acid.1.key.level` →
    `acid.1.slot.1.key.level`); anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    head, _, knob = x.rpartition(".")
    if knob in KEY_KNOBS and head.endswith(".key") and _is_effect(head[:-4]):
        return f"{G.slot_name(head[:-4], 1)}.key.{knob}"
    return x


def canvas(x: Any) -> Any:
    """A canvas id in today's form: an effect's picture pin is its slot
    1's (`rout:acid.1` → `rout:acid.1.slot.1`, `rin:acid.1/image` →
    `rin:acid.1.slot.1/image`); a knob's pin and the node as they are."""
    if not isinstance(x, str):
        return x
    for pre in _CANVAS_PICTURES:
        if x.startswith(pre):
            head, slash, port = x[len(pre):].partition("/")
            if not _is_effect(head) or (slash and port not in PICTURE_PORTS):
                return x
            return f"{pre}{G.slot_name(head, 1)}{slash}{port}"
    return x


def _said(old: Any, new: Any, said: list[str]) -> Any:
    if new != old:
        said.append(MOVED.format(old=old, new=new))
    return new


def _wire(w: Any, said: list[str]) -> Any:
    if not isinstance(w, dict):
        return w
    out = dict(w)
    if "from" in out:
        out["from"] = _said(out["from"], node(out["from"]), said)
    if "to" in out:
        out["to"] = _said(out["to"], end(out["to"]), said)
    return out


def _port(p: Any, said: list[str]) -> Any:
    if not isinstance(p, dict):
        return p
    out = dict(p)
    if "from" in out:
        out["from"] = _said(out["from"], node(out["from"]), said)
    if "to" in out:
        out["to"] = _said(out["to"], end(out["to"]), said)
    if "was" in out:
        # an inlet's `was` is the node that fed it; an outlet's, the port it fed
        out["was"] = _said(out["was"], (end if "from" in out else node)(out["was"]), said)
    return out


def _graph(sec: dict, said: list[str]) -> dict:
    out = dict(sec)
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w, said) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [_said(k, node(k), said) for k in out["keys"]]
    return out


def _values(v: Any, said: list[str]) -> Any:
    if isinstance(v, dict):
        return {_said(k, rename(k), said): x for k, x in v.items()}
    if isinstance(v, list):
        return [[_said(e[0], rename(e[0]), said), *e[1:]]
                if isinstance(e, list) and e and isinstance(e[0], str) else e for e in v]
    return v


def _refs(v: Any, said: list[str]) -> Any:
    if isinstance(v, list):
        return [_refs(x, said) for x in v]
    if not isinstance(v, dict):
        return v
    return {k: (_said(x, rename(x), said) if k in REFS and isinstance(x, str)
                else _refs(x, said)) for k, x in v.items()}


def _layout(v: Any, said: list[str]) -> Any:
    if isinstance(v, dict):
        return {_said(k, canvas(k), said): x for k, x in v.items()}
    return v


def _key(k: str, v: Any, said: list[str]) -> Any:
    if k in _WORDS:
        return v
    if k == "graph" and isinstance(v, dict):
        return _graph(v, said)
    if k == "wires" and isinstance(v, list):
        return [_wire(w, said) for w in v]
    if k == "keys" and isinstance(v, list):
        return [_said(x, node(x), said) for x in v]
    if k == "ports" and isinstance(v, list):
        return [_port(p, said) for p in v]
    if k == "values":
        return _values(v, said)
    if k == "layout":
        return _layout(v, said)
    if k in ("nodes", "groups", "media", "units", "bus"):
        return v
    return _refs(v, said)


def document(doc: Any) -> Any:
    """A loadable patch or a patch with every mention of an effect's first
    picture as its slot 1 (the module's rules), said nowhere: the rename
    changes no look. The document itself when nothing moved."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = {k: _key(k, v, said) for k, v in doc.items()}
    return out if said else doc
