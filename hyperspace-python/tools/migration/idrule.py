"""Every node of an id-rule kind and every effect node named `<kind>.<n>` from 1, and its params after it.

Up to `hyperspace.loadable/14` and `hyperspace.patch/5` the first node of
a composite, switch, delay, resize, matte, cut, segment, hand mask, body
mask or point cloud had no number (`switch`, its pick `switch.select`) and
the rest did (`switch.2`, `switch.2.select`); a keyed node's black is clear
was `key.<node>.<knob>`. Up to `/15` and `patch/6` an effect node was its
file's name for its first instance (`acid`, `acid.2` the second), its
params under `fx.` (`fx.acid.mix`, `fx.acid.2.mix`), its first slot's
second `acid.slot.2`. Today every such node is `<kind>.<n>` from 1
(`view.node_name`; an effect's kind is its file) and every param of it
`<node id>.<key>`; a keyed node's knobs are `<node id>.key.<knob>`
(`view.key_state_id`); an effect's slot is `<node id>.slot.<k>`. This step
rewrites a document's every mention:

- a wire's ends, a section's `keys`, an old section's placements (`after`,
  `into`), an old copy's effect (`of`) and a patch's `ports` name the numbered node (`switch` →
  `switch.1`, `segment.fg` → `segment.1.fg`, `delay.image` →
  `delay.1.image`, `acid` → `acid.1`, `acid.slot.2.image` →
  `acid.1.slot.2.image`);
- a param id (`switch.select` → `switch.1.select`, `key.switch.level` →
  `switch.1.key.level`, `fx.acid.mix` → `acid.1.mix`, `fx.acid.2.mix` →
  `acid.2.mix`, `acid.key.level` → `acid.1.key.level`; a sink's source
  `param:<id>` too) and a canvas id (`render:switch` → `render:switch.1`,
  `render:acid` → `render:acid.1`) wherever the document holds one beside
  its graph — values, rows, macros, modifiers, the layout, groups.

A bare word is an effect node when an effect file could be named so (any
lower_snake word but the graph's `RESERVED` ones) and no entry of the
document is of that kind (an old `{"kind": "dream"}` node is no effect).
A node entry names no node (its kind and instance stay as they are). The
step is idempotent: a name or id already in today's form is left alone, so
it runs first (the steps after it read and write today's names) and again
last (over what an older step wrote in the old form).
"""

from __future__ import annotations

import re
from typing import Any

from hyperspace.graph import RESERVED
from hyperspace.view import ID_RULE_KINDS, KEY_KNOBS

_KINDS = frozenset(ID_RULE_KINDS)
_NUMBERED = re.compile(rf"(?:{'|'.join(ID_RULE_KINDS)})\.[1-9][0-9]*")
_OLD_PIN = re.compile(r"segment\.(fg|bg|mask)")
_OLD_KEY = re.compile(rf"key\.(.+)\.({'|'.join(KEY_KNOBS)})")
_WORD = re.compile(r"[a-z][a-z0-9_]*")
_OLD_SLOT = re.compile(r"([a-z][a-z0-9_]*)\.slot\.([1-9][0-9]*)")
_EFFECT_KEY = re.compile(rf"(.+)\.key\.({'|'.join(KEY_KNOBS)})")
_NOT_EFFECTS = frozenset(RESERVED) | {"cover", "readout", "backdrop", "layer", "guide"}
_CANVAS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
# an entry's keys that name a node
_NAMING = ("after", "into", "of")


def _effect(word: str, others: frozenset[str]) -> bool:
    """Whether bare `word` names an effect's first node (not reserved, no
    other entry's kind)."""
    return bool(_WORD.fullmatch(word)) and word not in _NOT_EFFECTS and word not in others \
        and word not in _KINDS


def node(name: Any, others: frozenset[str] = frozenset()) -> Any:
    """A node's name (a wire's `from`) in today's form: a bare id-rule kind
    numbered 1, a first segment's pin under `segment.1`, an effect's first
    node `<file>.1` and its slots under it; anything else as it is.
    `others`: the kinds the document's entries name that are no effect."""
    if not isinstance(name, str):
        return name
    if name in _KINDS:
        return f"{name}.1"
    m = _OLD_PIN.fullmatch(name)
    if m is not None:
        return f"segment.1.{m.group(1)}"
    if _effect(name, others):
        return f"{name}.1"
    m = _OLD_SLOT.fullmatch(name)
    if m is not None and _effect(m.group(1), others):
        return f"{m.group(1)}.1.slot.{m.group(2)}"
    return name


def end(dst: Any, others: frozenset[str] = frozenset()) -> Any:
    """A wire's `to` (`<node>.<port>`) with its node in today's form."""
    if not isinstance(dst, str) or "." not in dst:
        return dst
    head, _, port = dst.rpartition(".")
    if _NUMBERED.fullmatch(head):
        return dst
    got = node(head, others)
    return dst if got == head else f"{got}.{port}"


def ref(x: Any, others: frozenset[str] = frozenset()) -> Any:
    """A name that is a node or a port (a patch port's `was`) in today's form."""
    if not isinstance(x, str) or _NUMBERED.fullmatch(x):
        return x
    got = node(x, others)
    return got if got != x else end(x, others)


def _fx(x: str) -> str:
    """An effect's param under `fx.` in today's form: `fx.acid.mix` →
    `acid.1.mix`, `fx.acid.2.mix` → `acid.2.mix`; `fx.face_map` (no
    effect's) and a retired `fx.on` as they are."""
    parts = x.split(".")
    if len(parts) < 3 or not _WORD.fullmatch(parts[1]):
        return x
    if len(parts) >= 4 and parts[2].isdecimal() and parts[2][0] != "0":
        return ".".join(parts[1:])
    return ".".join([parts[1], "1", *parts[2:]])


def pid(x: Any, *, clouds: bool = True, others: frozenset[str] = frozenset()) -> Any:
    """A param or canvas id in today's form (the module's rules); `clouds`
    False leaves a cloud's bare param ids (`cloud.size`) as they are;
    `others`, the document's entries' kinds that are no effect."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):                   # (a sink row's source, a device's send)
        return "param:" + pid(x[len("param:"):], clouds=clouds, others=others)
    for pre in _CANVAS:
        if x.startswith(pre):
            rest = x[len(pre):]
            head, slash, port = rest.partition("/")
            return pre + node(head, others) + slash + port
    m = _OLD_KEY.fullmatch(x)
    if m is not None:
        return f"{node(m.group(1), others)}.key.{m.group(2)}"
    if x.startswith("fx."):
        return _fx(x)
    m = _EFFECT_KEY.fullmatch(x)
    if m is not None and "." not in m.group(1).replace(".slot.", "", 1) \
            and m.group(1).split(".", 1)[0] not in _KINDS:
        got = node(m.group(1), others)
        return x if got == m.group(1) else f"{got}.key.{m.group(2)}"
    head, dot, rest = x.partition(".")
    if head in _KINDS and dot and rest and not rest.split(".", 1)[0].isdecimal() \
            and (clouds or head != "cloud"):
        return f"{head}.1.{rest}"
    return x


def source(x: Any) -> Any:
    """A row's source with a ``param:<id>`` (a sink's: a device send) in
    today's form; any other source as it is."""
    return pid(x) if isinstance(x, str) and x.startswith("param:") else x


def _walk(v: Any, clouds: bool, others: frozenset[str]) -> Any:
    if isinstance(v, str):
        return pid(v, clouds=clouds, others=others)
    if isinstance(v, dict):
        return {pid(k, clouds=clouds, others=others) if isinstance(k, str) else k:
                _walk(x, clouds, others) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x, clouds, others) for x in v]
    return v


def _wire(w: Any, others: frozenset[str]) -> Any:
    if not isinstance(w, dict):
        return w
    out = dict(w)
    if "from" in out:
        out["from"] = node(out["from"], others)
    if "to" in out:
        out["to"] = end(out["to"], others)
    return out


def _entry(e: Any, others: frozenset[str]) -> Any:
    # (an old section's placements, and an old copy's effect, `of`)
    if not isinstance(e, dict) or not any(k in e for k in _NAMING):
        return e
    return {k: (node(v, others) if k in _NAMING else v) for k, v in e.items()}


def _others(entries: Any) -> frozenset[str]:
    """The kinds a document's entries name that are no effect (an old
    `dream` node's among them)."""
    return frozenset(e["kind"] for e in entries or () if isinstance(e, dict)
                     and isinstance(e.get("kind"), str) and e["kind"] != "effect")


def _graph(sec: dict, others: frozenset[str]) -> dict:
    out = dict(sec)
    if isinstance(out.get("nodes"), list):
        out["nodes"] = [_entry(e, others) for e in out["nodes"]]
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w, others) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [node(k, others) for k in out["keys"]]
    return out


def _port(p: Any, others: frozenset[str]) -> Any:
    if not isinstance(p, dict):
        return p
    out = dict(p)
    if "from" in out:
        out["from"] = node(out["from"], others)
    if "to" in out:
        out["to"] = end(out["to"], others)
    if "was" in out:
        out["was"] = ref(out["was"], others)
    return out


def loadable(doc: Any, *, clouds: bool = True) -> Any:
    """A loadable patch with every id-rule node, every effect node and
    their params in today's form (the module's rules); `clouds` False
    leaves a bare `cloud.<key>` value or row as it is (before `/13` it was
    the meta controller's one cloud look, not a node's). The document
    itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    sec = doc.get("graph")
    others = _others(sec.get("nodes") if isinstance(sec, dict) else None)
    out = {k: (v if k in _WORDS else _graph(v, others) if k == "graph" and isinstance(v, dict)
               else _walk(v, clouds, others)) for k, v in doc.items()}
    return doc if out == doc else out


def fragment(doc: Any) -> Any:
    """A patch (its `nodes`, `wires`, `keys` and `ports`, and every id
    beside them) in today's form; the patch itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    others = _others(doc.get("nodes"))
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "nodes" and isinstance(v, list):
            out[k] = [_entry(e, others) for e in v]
        elif k == "wires" and isinstance(v, list):
            out[k] = [_wire(w, others) for w in v]
        elif k == "keys" and isinstance(v, list):
            out[k] = [node(x, others) for x in v]
        elif k == "ports" and isinstance(v, list):
            out[k] = [_port(p, others) for p in v]
        else:
            out[k] = _walk(v, True, others)
    return doc if out == doc else out
