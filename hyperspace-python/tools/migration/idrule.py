"""Every node of an id-rule kind named `<kind>.<n>` from 1, and its params after it.

Up to `hyperspace.loadable/14` and `hyperspace.patch/5` the first node of
a composite, switch, delay, resize, matte, cut, segment, hand mask, body
mask or point cloud had no number (`switch`, its pick `switch.select`) and
the rest did (`switch.2`, `switch.2.select`); a keyed node's black is clear
was `key.<node>.<knob>`. Today every such node is `<kind>.<n>` from 1
(`view.node_name`) and every param of it `<node id>.<key>`; a keyed node's
knobs are `<node id>.key.<knob>` (`view.key_state_id`). This step rewrites a
document's every mention:

- a wire's ends, a section's `keys`, an old section's placements (`after`,
  `into`) and a patch's `ports` name the numbered node (`switch` →
  `switch.1`, `segment.fg` → `segment.1.fg`, `delay.image` →
  `delay.1.image`);
- a param id (`switch.select` → `switch.1.select`, `key.switch.level` →
  `switch.1.key.level`, `key.acid.level` → `acid.key.level`; a sink's
  source `param:<id>` too) and a canvas
  id (`render:switch` → `render:switch.1`) wherever the document holds one
  beside its graph — values, rows, macros, modifiers, the layout, groups.

A node entry names no node (its kind and instance stay as they are). The
step is idempotent: a name or id already in today's form is left alone, so
it runs first (the steps after it read and write today's names) and again
last (over what an older step wrote in the old form).
"""

from __future__ import annotations

import re
from typing import Any

from hyperspace.view import ID_RULE_KINDS, KEY_KNOBS

_KINDS = frozenset(ID_RULE_KINDS)
_NUMBERED = re.compile(rf"(?:{'|'.join(ID_RULE_KINDS)})\.[1-9][0-9]*")
_OLD_PIN = re.compile(r"segment\.(fg|bg|mask)")
_OLD_KEY = re.compile(rf"key\.(.+)\.({'|'.join(KEY_KNOBS)})")
_CANVAS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def node(name: Any) -> Any:
    """A node's name (a wire's `from`) in today's form: a bare id-rule kind
    numbered 1, a first segment's pin under `segment.1`; anything else as
    it is."""
    if not isinstance(name, str):
        return name
    if name in _KINDS:
        return f"{name}.1"
    m = _OLD_PIN.fullmatch(name)
    if m is not None:
        return f"segment.1.{m.group(1)}"
    return name


def end(dst: Any) -> Any:
    """A wire's `to` (`<node>.<port>`) with its node in today's form."""
    if not isinstance(dst, str) or "." not in dst:
        return dst
    head, _, port = dst.rpartition(".")
    if _NUMBERED.fullmatch(head) or head not in _KINDS:
        return dst
    return f"{head}.1.{port}"


def ref(x: Any) -> Any:
    """A name that is a node or a port (a patch port's `was`) in today's form."""
    if not isinstance(x, str) or _NUMBERED.fullmatch(x):
        return x
    got = node(x)
    return got if got != x else end(x)


def pid(x: Any, *, clouds: bool = True) -> Any:
    """A param or canvas id in today's form (the module's rules); `clouds`
    False leaves a cloud's bare param ids (`cloud.size`) as they are."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):                   # (a sink row's source, a device's send)
        return "param:" + pid(x[len("param:"):], clouds=clouds)
    for pre in _CANVAS:
        if x.startswith(pre):
            rest = x[len(pre):]
            head, slash, port = rest.partition("/")
            return pre + node(head) + slash + port
    m = _OLD_KEY.fullmatch(x)
    if m is not None:
        return f"{node(m.group(1))}.key.{m.group(2)}"
    head, dot, rest = x.partition(".")
    if head in _KINDS and dot and rest and not rest.split(".", 1)[0].isdecimal() \
            and (clouds or head != "cloud"):
        return f"{head}.1.{rest}"
    return x


def source(x: Any) -> Any:
    """A row's source with a ``param:<id>`` (a sink's: a device send) in
    today's form; any other source as it is."""
    return pid(x) if isinstance(x, str) and x.startswith("param:") else x


def _walk(v: Any, clouds: bool) -> Any:
    if isinstance(v, str):
        return pid(v, clouds=clouds)
    if isinstance(v, dict):
        return {pid(k, clouds=clouds) if isinstance(k, str) else k: _walk(x, clouds)
                for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x, clouds) for x in v]
    return v


def _wire(w: Any) -> Any:
    if not isinstance(w, dict):
        return w
    out = dict(w)
    if "from" in out:
        out["from"] = node(out["from"])
    if "to" in out:
        out["to"] = end(out["to"])
    return out


def _entry(e: Any) -> Any:
    if not isinstance(e, dict) or not any(k in e for k in ("after", "into")):
        return e
    return {k: (node(v) if k in ("after", "into") else v) for k, v in e.items()}


def _graph(sec: dict) -> dict:
    out = dict(sec)
    if isinstance(out.get("nodes"), list):
        out["nodes"] = [_entry(e) for e in out["nodes"]]
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [node(k) for k in out["keys"]]
    return out


def _port(p: Any) -> Any:
    if not isinstance(p, dict):
        return p
    out = dict(p)
    if "from" in out:
        out["from"] = node(out["from"])
    if "to" in out:
        out["to"] = end(out["to"])
    if "was" in out:
        out["was"] = ref(out["was"])
    return out


def loadable(doc: Any, *, clouds: bool = True) -> Any:
    """A loadable patch with every id-rule node and its params in today's
    form (the module's rules); `clouds` False leaves a bare `cloud.<key>`
    value or row as it is (before `/13` it was the meta controller's one
    cloud look, not a node's). The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    out = {k: (v if k in _WORDS else _graph(v) if k == "graph" and isinstance(v, dict)
               else _walk(v, clouds)) for k, v in doc.items()}
    return doc if out == doc else out


def fragment(doc: Any) -> Any:
    """A patch (its `nodes`, `wires`, `keys` and `ports`, and every id
    beside them) in today's form; the patch itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "nodes" and isinstance(v, list):
            out[k] = [_entry(e) for e in v]
        elif k == "wires" and isinstance(v, list):
            out[k] = [_wire(w) for w in v]
        elif k == "keys" and isinstance(v, list):
            out[k] = [node(x) for x in v]
        elif k == "ports" and isinstance(v, list):
            out[k] = [_port(p) for p in v]
        else:
            out[k] = _walk(v, True)
    return doc if out == doc else out
