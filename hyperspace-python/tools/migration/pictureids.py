"""An output's picture mute as `output.<n>.picture`.

Up to `hyperspace.loadable/22`, `hyperspace.patch/13` and
`hyperspace.bindings/12` an output's picture mute was the param
`output.<n>.scene`, and a `[[output.screens]]` entry of config.toml gave its
launch value as `scene`. Today the param is `output.<n>.picture` and the
entry's key is `picture`.

The param is the meta controller's (group `output`), so it lives in
`bindings.json` (a row's ends, a sink row's `param:<id>` source, a row's
`scale`) and in a device's send (config.toml's `[[devices]]`, the shared
device list). A loadable patch or a patch holds no row on it (its load
drops a row on a meta param), but a performer route may name it as its
`scale`, which may be a meta param (`document`).
"""

from __future__ import annotations

import re
from typing import Any

_OLD = re.compile(r"output\.([1-9][0-9]*)\.scene")
# the `[[output.screens]]` entry's launch key: before, today
OLD_KEY, KEY = "scene", "picture"
# the fields of an entry that name a param: a row's or route's ends and its
# `scale` (a param whose value multiplies its depth), a macro or modifier
# subscriber's param — never a name, a label or a note
REFS = ("source", "target", "base", "param", "scale")
# a document's keys that hold words, the graph or the layout, never a param reference
_SKIP = ("schema", "name", "note", "graph", "nodes", "wires", "ports", "layout", "groups")
MOVED = "renamed {old} to {new} (an output's picture mute)"


def rename(x: Any) -> Any:
    """A param id (or `param:<id>` source) in today's form:
    `output.2.scene` → `output.2.picture`; anything else as it is."""
    if not isinstance(x, str):
        return x
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    m = _OLD.fullmatch(x)
    return f"output.{m.group(1)}.{KEY}" if m else x


def _walk(v: Any, said: list[str]) -> Any:
    if isinstance(v, list):
        return [_walk(x, said) for x in v]
    if not isinstance(v, dict):
        return v
    out = {}
    for k, x in v.items():
        if k in REFS and isinstance(x, str):
            new = rename(x)
            if new != x:
                said.append(MOVED.format(old=x, new=new))
            out[k] = new
        else:
            out[k] = _walk(x, said)
    return out


def document(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch or a patch with every reference to an output's old
    picture mute renamed (`REFS`: a route's `scale` above all; a row's ends,
    a macro's or modifier's subscriber, a depth subscriber's route); its
    words, graph and layout as they are. `notes` takes a note per reference
    that moved. The document itself when nothing moved."""
    if not isinstance(doc, dict):
        return doc
    said: list[str] = []
    out = {k: (v if k in _SKIP else _walk(v, said)) for k, v in doc.items()}
    if not said:
        return doc
    if notes is not None:
        notes += said
    return out
