"""The faces pattern node as `pattern.1`, its params `pattern.1.<key>`.

Up to `hyperspace.loadable/18`, `hyperspace.patch/9` and
`hyperspace.bindings/8` the faces pattern node of a wired frame was
`pattern` (its media layer's input `pattern.media`, its canvas id
`render:pattern`) and its params were spread over two heads: the pattern,
its mix and its media layer under `view.` (`view.pattern`,
`view.pattern_mix`, `view.media_alpha`, `view.media_scale`,
`view.media_mode`, `view.media_amp`, `view.media_rate`) and its eight
inputs under a bare `pattern.` (`pattern.mod.0` … `pattern.mod.7`).

Today the node is `pattern.1` and every param of it `pattern.1.<key>`
(`RENAMES`, `rename`): `view.pattern` is `pattern.1.mode`,
`view.pattern_mix` `pattern.1.mix`, `view.media_mode` `pattern.1.media_path`,
the other `view.media_<key>` `pattern.1.media_<key>` and `pattern.mod.<k>`
`pattern.1.mod.<k>`; a keyed pattern's black is clear, `pattern.key.<knob>`,
is `pattern.1.key.<knob>`. Its params exist only while the graph holds the
node, so a loadable patch's values for them with no pattern node in its graph
are dropped and said. A group patch's values that another group holds today
move out of it into a patch of that group, of the same name (`GROUP_MOVES`,
`fragment`'s `moved`, `fragments.split`): a view group patch's pattern
values (the pattern group's), and an fx group patch's `shape.1.face_map`
(`fx.face_map` before the shape's ids: the view group's). This step rewrites a document's every mention — a wire's
ends, a section's `keys`, a patch's `ports` (and their `was` and `before`), a
param id wherever the document holds one (values, rows and a `param:<id>`
source, macros, modifiers, node mode, the layout, groups) and a canvas id
(`render:pattern` → `render:pattern.1`). The step is idempotent: a name or
id already in today's form is left alone. It runs last, after every older
step, which read and write the old names.
"""

from __future__ import annotations

from typing import Any

PATTERN = "pattern.1"
OLD_PATTERN = "pattern"
N_INPUTS = 8
# every old id of the pattern's → its id today
RENAMES: dict[str, str] = {
    "view.pattern": f"{PATTERN}.mode",
    "view.pattern_mix": f"{PATTERN}.mix",
    "view.media_mode": f"{PATTERN}.media_path",
    **{f"view.media_{k}": f"{PATTERN}.media_{k}" for k in ("alpha", "scale", "amp", "rate")},
    **{f"pattern.mod.{k}": f"{PATTERN}.mod.{k}" for k in range(N_INPUTS)},
}
# a keyed pattern's black is clear: its store id and its knobs' head
OLD_KEY = f"{OLD_PATTERN}.key"
NO_PATTERN_DROPPED = ("{ids} dropped: the graph has no faces pattern ({node}), and its "
                      "params are the pattern node's")
# what a moved-into patch's note and the tool say of recalling it: a group
# patch replaces its whole group, so what it does not hold goes to defaults
RECALL = ("Recalling it sets {ids} and puts the {dst} group's other settings back to "
          "their defaults.")
GROUP_MOVED = ("{ids} moved out of a {src} group patch into the {dst} group's patch "
               "{name!r}: they are the {dst} group's. " + RECALL)
FACE_MAP = "shape.1.face_map"
# a group patch's values another group holds today: (the patch's group,
# whether an id is one of them, the group they move to)
GROUP_MOVES = (("view", lambda pid: _mine(pid), "pattern"),
               ("fx", lambda pid: pid == FACE_MAP, "view"))
GROUP_KEY = "group"
_CANVAS = ("render:", "rin:", "rout:", "nin:", "nout:")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def rename(x: Any) -> Any:
    """A param or canvas id in today's form (`RENAMES`; a keyed pattern's
    `pattern.key.<knob>`; a `param:<id>` source; a canvas id naming
    `pattern` names `pattern.1`); anything else as it is."""
    if not isinstance(x, str):
        return x
    if x in RENAMES:
        return RENAMES[x]
    if x == OLD_KEY or x.startswith(f"{OLD_KEY}."):
        return PATTERN + x[len(OLD_PATTERN):]
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    for pre in _CANVAS:
        if x.startswith(pre):
            head, slash, port = x[len(pre):].partition("/")
            return pre + node(head) + slash + port
    return x


def node(name: Any) -> Any:
    """A wire's `from` (a node's name) in today's form: `pattern` → `pattern.1`."""
    return PATTERN if name == OLD_PATTERN else name


def end(dst: Any) -> Any:
    """A wire's `to` (`<node>.<port>`) in today's form: `pattern.media` →
    `pattern.1.media`."""
    if not isinstance(dst, str):
        return dst
    head, dot, port = dst.rpartition(".")
    return f"{PATTERN}.{port}" if dot and head == OLD_PATTERN else dst


def _walk(v: Any) -> Any:
    if isinstance(v, str):
        return rename(v)
    if isinstance(v, dict):
        return {rename(k) if isinstance(k, str) else k: _walk(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x) for x in v]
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


def _port(p: Any) -> Any:
    if not isinstance(p, dict):
        return p
    out = _wire(p)
    if "was" in out:
        # an inlet's `was` is the node that fed it; an outlet's, the port it fed
        out["was"] = (end if "from" in out else node)(out["was"])
    if "before" in out:
        # an inlet's `before`: the source whose wire came next into the port
        out["before"] = node(out["before"])
    return out


def section(sec: dict) -> dict:
    """A wired frame's section (its `wires` and `keys`) with the pattern
    node `pattern.1`; the rest as it is."""
    out = dict(sec)
    if isinstance(out.get("wires"), list):
        out["wires"] = [_wire(w) for w in out["wires"]]
    if isinstance(out.get("keys"), list):
        out["keys"] = [node(k) for k in out["keys"]]
    return out


def _node_mode(rows: Any) -> Any:
    if not isinstance(rows, list):
        return rows
    return [{**e, "node": rename(node(e["node"]))} if isinstance(e, dict) and "node" in e
            else e for e in rows]


def has_pattern(sec: Any) -> bool:
    """Whether a section (in today's names) holds the pattern node: an
    entry of its kind, or a wire from it or into its port."""
    if not isinstance(sec, dict):
        return False
    if any(isinstance(e, dict) and e.get("kind") == OLD_PATTERN
           for e in sec.get("nodes") or ()):
        return True
    return any(isinstance(w, dict) and (w.get("from") == PATTERN
                                        or str(w.get("to", "")).rpartition(".")[0] == PATTERN)
               for w in sec.get("wires") or ())


def _mine(pid: Any) -> bool:
    return isinstance(pid, str) and pid.startswith(f"{PATTERN}.")


def _drop_values(out: dict, words: str, notes: list[str], which=None, **say) -> dict:
    """The values `which` picks (the pattern's) out of `out`'s `values`,
    said in `words`; returns them."""
    which = _mine if which is None else which
    values = out.get("values")
    if not isinstance(values, dict):
        return {}
    gone = {k: v for k, v in values.items() if which(k)}
    if gone:
        out["values"] = {k: v for k, v in values.items() if not which(k)}
        notes.append(words.format(ids=", ".join(gone), node=PATTERN, **say))
    return gone


def loadable(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch with the pattern node `pattern.1` and its params
    `pattern.1.<key>`, and no value of them while its graph has no pattern
    node (`notes` takes what is said). The document itself when nothing
    changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "graph" and isinstance(v, dict):
            out[k] = section(v)
        elif k == "node_mode":
            out[k] = _node_mode(v)
        else:
            out[k] = _walk(v)
    if not has_pattern(out.get("graph")):
        _drop_values(out, NO_PATTERN_DROPPED, said)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def fragment(doc: Any, notes: list[str] | None = None,
             moved: dict | None = None) -> Any:
    """A patch (its `wires`, `keys` and `ports`, and every id beside them)
    or a patch of one group in today's form, less the values another group
    holds today (`GROUP_MOVES`) — said, and put in `moved` by the group they
    move to (its patch of the same name holds them: `fragments.split`); the
    patch itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out: dict[str, Any] = {}
    for k, v in doc.items():
        if k in _WORDS:
            out[k] = v
        elif k == "wires" and isinstance(v, list):
            out[k] = [_wire(w) for w in v]
        elif k == "keys" and isinstance(v, list):
            out[k] = [node(x) for x in v]
        elif k == "ports" and isinstance(v, list):
            out[k] = [_port(p) for p in v]
        else:
            out[k] = _walk(v)
    for src, which, dst in GROUP_MOVES:
        if out.get(GROUP_KEY) == src:
            gone = _drop_values(out, GROUP_MOVED, said, which, src=src, dst=dst,
                                name=str(out.get("name") or ""))
            if gone and moved is not None:
                moved.setdefault(dst, {}).update(gone)
    if out == doc:
        return doc
    if notes is not None:
        notes += said
    return out


def rows(table: Any) -> Any:
    """A bindings table's rows (or any list of rows): each target and
    `param:<id>` source in today's form."""
    return _walk(table)
