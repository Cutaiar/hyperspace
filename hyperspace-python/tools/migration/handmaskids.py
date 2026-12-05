"""A hand mask's camera choice by its name today, `handmask.<n>.camera`.

Up to `hyperspace.loadable/21`, `hyperspace.patch/12` and
`hyperspace.bindings/11` a hand mask chose whose eye its fingertips are seen
through as `handmask.<n>.eye`: 0 the hands layer's, 1 "the scene's", which
was the first scene's camera, `camera.1`.

Today the choice names a camera: `handmask.<n>.camera`, 0 the hands layer's,
k from 1 camera node `camera.<k>` (`view.HANDMASK_CHOICES`). Its values keep
their meaning (1 is `camera.1`), so the step is a rename alone (`rename`):
a value, a row's target or `param:<id>` source, a macro's or modifier's
target, a node mode row, a layout or group entry, a wire into the knob's
port and a patch's inlet or outlet `was` naming it — every string of the
document that is exactly such an id. A document's words (`schema`, `name`,
`note`) are left as they are. On a document in today's form it changes
nothing. It runs last, after every older step.
"""

from __future__ import annotations

import re
from typing import Any

_OLD = re.compile(r"handmask\.([1-9][0-9]*)\.eye")
# a document's keys that hold words, never an id
_WORDS = ("schema", "name", "note")


def rename(x: Any) -> Any:
    """An id in today's form (`handmask.2.eye` → `handmask.2.camera`; a
    `param:<id>` source too); anything else as it is."""
    if not isinstance(x, str):
        return x
    m = _OLD.fullmatch(x)
    if m:
        return f"handmask.{m.group(1)}.camera"
    if x.startswith("param:"):
        return "param:" + rename(x[len("param:"):])
    return x


def _walk(v: Any) -> Any:
    if isinstance(v, str):
        return rename(v)
    if isinstance(v, dict):
        return {rename(k) if isinstance(k, str) else k: _walk(x) for k, x in v.items()}
    if isinstance(v, list):
        return [_walk(x) for x in v]
    return v


def document(doc: Any, notes: list[str] | None = None) -> Any:
    """A loadable patch or a patch with every hand mask's camera choice by
    its name today (`notes`: the steps' common signature; nothing is said —
    the choice keeps its value). The document itself when nothing changed."""
    if not isinstance(doc, dict):
        return doc
    out = {k: v if k in _WORDS else _walk(v) for k, v in doc.items()}
    return doc if out == doc else out


loadable = document
fragment = document


def rows(table: Any) -> Any:
    """A bindings table's rows (or any list of rows): each target and
    `param:<id>` source in today's form."""
    return _walk(table)
