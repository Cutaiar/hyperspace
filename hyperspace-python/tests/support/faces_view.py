"""A `ViewState` with the faces pattern node's values in its state
(`view.PatternState` under `pattern.1`), for the tests that draw faces, and
the copies of an instancing node (`view.InstancesState` under `COPIES`)."""

from __future__ import annotations

from dataclasses import fields, replace

from hyperspace.view import PATTERN, SHAPE, InstancesState, PatternState, ViewState

PATTERN_FIELDS = frozenset(f.name for f in fields(PatternState))
# the instancing node a test's copies are, and its state's fields
COPIES = "instances.1"
COPIES_FIELDS = frozenset(f.name for f in fields(InstancesState))


def pattern_state(s: ViewState) -> PatternState:
    """View `s`'s pattern node's state, made there if it has none."""
    got = s.nodes.get(PATTERN)
    if got is None:
        got = s.nodes[PATTERN] = PatternState()
    return got


def copies_of(s: ViewState) -> InstancesState:
    """View `s`'s instancing node's state (`COPIES`), made there if it has none."""
    got = s.nodes.get(COPIES)
    if got is None:
        got = s.nodes[COPIES] = InstancesState()
    return got


def put(s: ViewState, **kw) -> ViewState:
    """`s` with each of `kw` set: a `PatternState` field (`mode`, `mix`,
    `mod`, `media_*`) on its pattern's state, an `InstancesState` field
    (`count`, `layout`, `fit` …) on its instancing node's, anything else on `s`."""
    for k, v in kw.items():
        if k in PATTERN_FIELDS:
            setattr(pattern_state(s), k, v)
        elif k in COPIES_FIELDS:
            setattr(copies_of(s), k, v)
        else:
            setattr(s, k, v)
    return s


def copied(wiring, node: str = COPIES, of: str = SHAPE):
    """`wiring` (a renderer's wired `Wiring`) with instancing node `node`
    between geometry `of` and each scene it was wired into, as the tool and
    the canvas put one: `of` into `node.geometry`, `node` in its place."""
    from hyperspace.graph import Wire

    wires: list = []
    for w in wiring.wires:
        if w.src == of and w.port == "geometry":
            if Wire(of, f"{node}.geometry") not in wires:
                wires.append(Wire(of, f"{node}.geometry"))
            wires.append(Wire(node, w.dst))
        else:
            wires.append(w)
    return replace(wiring, wires=tuple(wires))


def faces_view(**kw) -> ViewState:
    """A `ViewState` of `kw`, its `PatternState` fields on the pattern node's
    state (always there: the faces read it), its `InstancesState` fields on
    the instancing node's."""
    mine = {k: kw.pop(k) for k in list(kw) if k in PATTERN_FIELDS | COPIES_FIELDS}
    s = ViewState(**kw)
    pattern_state(s)
    return put(s, **mine)
