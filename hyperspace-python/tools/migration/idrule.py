"""Every node of an id-rule kind and every effect node named `<kind>.<n>` from 1, and its params after it.

Up to `hyperspace.loadable/14` and `hyperspace.patch/5` the first node of
a composite, switch, delay, resize, matte, cut, segment, hand mask, body
mask or point cloud had no number (`switch`, its pick `switch.select`) and
the rest did (`switch.2`, `switch.2.select`); a keyed node's black is clear
was `key.<node>.<knob>`. Up to `/15` and `patch/6` an effect node was its
file's name for its first instance (`acid`, `acid.2` the second), its
params under `fx.` (`fx.acid.mix`, `fx.acid.2.mix`), its first slot's
second `acid.slot.2`. Up to `/16` and `patch/7` the first hands node of
a wired frame was `hands` (its layer `hands.layer`, its guide
`hands.guide`), always there with no entry, the rest `hands.2` …, their
params under `ghost` (`ghost.alpha`, `ghost.2.alpha`) beside the room's
`ghost.mirror`; a media channel's params were `media.<c>.<key>`. Today
every such node is `<kind>.<n>` from 1
(`view.node_name`; an effect's kind is its file) and every param of it
`<node id>.<key>`; a keyed node's knobs are `<node id>.key.<knob>`
(`view.key_state_id`); an effect's slot is `<node id>.slot.<k>`; a hands
node is `hands.<n>` (`hands.1.layer`), its params `hands.<n>.<key>`, the
mirror the tracker's `hands.mirror`; a channel's params `channel.<c>.<key>`.
This step rewrites a document's every mention:

- a wire's ends, a section's `keys`, an old section's placements (`after`,
  `into`), an old copy's effect (`of`) and a patch's `ports` name the numbered node (`switch` →
  `switch.1`, `segment.fg` → `segment.1.fg`, `delay.image` →
  `delay.1.image`, `acid` → `acid.1`, `acid.slot.2.image` →
  `acid.1.slot.2.image`, a wired frame's `hands.layer.hands` →
  `hands.1.layer.hands`);
- a param id (`switch.select` → `switch.1.select`, `key.switch.level` →
  `switch.1.key.level`, `fx.acid.mix` → `acid.1.mix`, `fx.acid.2.mix` →
  `acid.2.mix`, `acid.key.level` → `acid.1.key.level`, a wired frame's
  `hands.layer.key.level` → `hands.1.layer.key.level`, `ghost.alpha` →
  `hands.1.alpha`, `ghost.2.alpha` → `hands.2.alpha`, `ghost.mirror` →
  `hands.mirror`, `media.a.rate` → `channel.a.rate`; a sink's source
  `param:<id>` too) and a canvas id (`render:switch` → `render:switch.1`,
  `render:acid` → `render:acid.1`, a wired frame's `render:hands` →
  `render:hands.1`) wherever the document holds one beside its graph —
  values, rows, macros, modifiers, the layout, groups.

The bare hands names are a wired frame's alone: in an older section
`hands` was the hands' layer, which `oldsection` reads, so a document whose
graph is no wired frame keeps them until the steps after wire it.
A wired frame's hands 1 had no entry; `hands_entry` gives it one.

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
from hyperspace.view import KEY_KNOBS

# the kinds this step numbers (the shape's and the faces pattern's own steps are
# `shapeids` and `patternids`, after every older one, which reads them bare)
ID_RULE_KINDS = ("composite", "switch", "delay", "resize", "matte", "cut", "segment",
                 "handmask", "bodymask", "cloud")
_KINDS = frozenset(ID_RULE_KINDS)
_NUMBERED = re.compile(rf"(?:{'|'.join(ID_RULE_KINDS)})\.[1-9][0-9]*")
_OLD_PIN = re.compile(r"segment\.(fg|bg|mask)")
_OLD_KEY = re.compile(rf"key\.(.+)\.({'|'.join(KEY_KNOBS)})")
_WORD = re.compile(r"[a-z][a-z0-9_]*")
_OLD_SLOT = re.compile(r"([a-z][a-z0-9_]*)\.slot\.([1-9][0-9]*)")
_EFFECT_KEY = re.compile(rf"(.+)\.key\.({'|'.join(KEY_KNOBS)})")
_NOT_EFFECTS = frozenset(RESERVED) | {"cover", "readout", "backdrop", "layer", "guide"}
_CANVAS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a wired frame's first hands node and its pictures, before the rule
_HANDS = {"hands": "hands.1", "hands.layer": "hands.1.layer",
          "hands.guide": "hands.1.guide"}
# the hands node's own keys (`ghost.KEYS`) and a channel's (`channels.PARAM_FIELDS`)
_GHOST_KEYS = ("on", "alpha", "guide", "tethers", "style", "material")
_GHOST = re.compile(rf"ghost(?:\.([1-9][0-9]*))?\.({'|'.join(_GHOST_KEYS)}|mirror)")
_CHANNEL = re.compile(r"media\.([a-z])\.(slot|fit|rate|pos|jog|loop|audio|gain)")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")
# an entry's keys that name a node
_NAMING = ("after", "into", "of")


def _effect(word: str, others: frozenset[str]) -> bool:
    """Whether bare `word` names an effect's first node (not reserved, no
    other entry's kind)."""
    return bool(_WORD.fullmatch(word)) and word not in _NOT_EFFECTS and word not in others \
        and word not in _KINDS


def node(name: Any, others: frozenset[str] = frozenset(), wired: bool = True) -> Any:
    """A node's name (a wire's `from`) in today's form: a bare id-rule kind
    numbered 1, a first segment's pin under `segment.1`, an effect's first
    node `<file>.1` and its slots under it, a wired frame's first hands node
    and its pictures `hands.1` (`wired`: the names are a wired frame's);
    anything else as it is. `others`: the kinds the document's entries name
    that are no effect."""
    if not isinstance(name, str):
        return name
    if name in _HANDS:
        return _HANDS[name] if wired else name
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


def end(dst: Any, others: frozenset[str] = frozenset(), wired: bool = True) -> Any:
    """A wire's `to` (`<node>.<port>`) with its node in today's form."""
    if not isinstance(dst, str) or "." not in dst:
        return dst
    head, _, port = dst.rpartition(".")
    if _NUMBERED.fullmatch(head):
        return dst
    got = node(head, others, wired)
    return dst if got == head else f"{got}.{port}"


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


def pid(x: Any, *, clouds: bool = True, others: frozenset[str] = frozenset(),
        wired: bool = True) -> Any:
    """A param or canvas id in today's form (the module's rules); `clouds`
    False leaves a cloud's bare param ids (`cloud.size`) as they are;
    `others`, the document's entries' kinds that are no effect; `wired`
    False leaves a canvas id's bare hands names (an older section's)."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):                   # (a sink row's source, a device's send)
        return "param:" + pid(x[len("param:"):], clouds=clouds, others=others, wired=wired)
    for pre in _CANVAS:
        if x.startswith(pre):
            rest = x[len(pre):]
            head, slash, port = rest.partition("/")
            return pre + node(head, others, wired) + slash + port
    m = _GHOST.fullmatch(x)
    if m is not None:
        if m.group(2) == "mirror":
            # (a later hands node's own mirror, `ghost.2.mirror`, was never a
            # param: left for the steps that drop it)
            return "hands.mirror" if m.group(1) is None else x
        return f"hands.{m.group(1) or 1}.{m.group(2)}"
    m = _CHANNEL.fullmatch(x)
    if m is not None:
        return f"channel.{m.group(1)}.{m.group(2)}"
    m = _OLD_KEY.fullmatch(x)
    if m is not None:
        return f"{node(m.group(1), others, wired)}.key.{m.group(2)}"
    if x.startswith("fx."):
        return _fx(x)
    m = _EFFECT_KEY.fullmatch(x)
    if m is not None and m.group(1) in _HANDS:
        return f"{node(m.group(1), others, wired)}.key.{m.group(2)}"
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


def _walk(v: Any, clouds: bool, others: frozenset[str], wired: bool = True) -> Any:
    if isinstance(v, str):
        return pid(v, clouds=clouds, others=others, wired=wired)
    if isinstance(v, dict):
        return {pid(k, clouds=clouds, others=others, wired=wired) if isinstance(k, str) else k:
                _walk(x, clouds, others, wired) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x, clouds, others, wired) for x in v]
    return v


def _wire(w: Any, others: frozenset[str], wired: bool = True) -> Any:
    if not isinstance(w, dict):
        return w
    out = dict(w)
    if "from" in out:
        out["from"] = node(out["from"], others, wired)
    if "to" in out:
        out["to"] = end(out["to"], others, wired)
    return out


def _entry(e: Any, others: frozenset[str], wired: bool = True) -> Any:
    # (an old section's placements, and an old copy's effect, `of`)
    if not isinstance(e, dict) or not any(k in e for k in _NAMING):
        return e
    return {k: (node(v, others, wired) if k in _NAMING else v) for k, v in e.items()}


def _others(entries: Any) -> frozenset[str]:
    """The kinds a document's entries name that are no effect (an old
    `dream` node's among them)."""
    return frozenset(e["kind"] for e in entries or () if isinstance(e, dict)
                     and isinstance(e.get("kind"), str) and e["kind"] != "effect")


def _graph(sec: dict, others: frozenset[str], wired: bool) -> dict:
    out = dict(sec)
    if isinstance(out.get("nodes"), list):
        out["nodes"] = [_entry(e, others, wired) for e in out["nodes"]]
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w, others, wired) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [node(k, others, wired) for k in out["keys"]]
    return out


def is_wired(doc: Any) -> bool:
    """Whether loadable `doc`'s graph is a wired frame — or it has none —
    so its bare hands names are the wired frame's (`_HANDS`)."""
    sec = doc.get("graph") if isinstance(doc, dict) else None
    return not isinstance(sec, dict) or sec.get("frame") == "wired"


def hands_entry(sec: Any) -> Any:
    """A wired frame's section with an entry for hands node 1, first among
    the hands entries, when it had none: up to `/16` hands 1
    was always there with no entry. The section itself when it has one, or
    is no wired frame's."""
    if not isinstance(sec, dict) or sec.get("frame") != "wired":
        return sec
    nodes = sec.get("nodes") if isinstance(sec.get("nodes"), list) else []
    hands = [i for i, e in enumerate(nodes) if isinstance(e, dict) and e.get("kind") == "hands"]
    if any(nodes[i].get("instance", 1) == 1 for i in hands):
        return sec
    at = hands[0] if hands else 0
    return {**sec, "nodes": [*nodes[:at], {"kind": "hands"}, *nodes[at:]]}


def _port(p: Any, others: frozenset[str], wired: bool = True) -> Any:
    if not isinstance(p, dict):
        return p
    out = dict(p)
    if "from" in out:
        out["from"] = node(out["from"], others)
    if "to" in out:
        out["to"] = end(out["to"], others)
    if "was" in out:
        # an inlet's `was` is the node that fed it; an outlet's, the port it fed
        out["was"] = (end if "from" in out else node)(out["was"], others)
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
    wired = is_wired(doc)
    out = {k: (v if k in _WORDS
               else _graph(v, others, wired) if k == "graph" and isinstance(v, dict)
               else _walk(v, clouds, others, wired)) for k, v in doc.items()}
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
