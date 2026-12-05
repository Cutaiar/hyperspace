"""A `ViewState` with the faces pattern node's values in its state
(`view.PatternState` under `pattern.1`), for the tests that draw faces."""

from __future__ import annotations

from dataclasses import fields

from hyperspace.view import PATTERN, PatternState, ViewState

PATTERN_FIELDS = frozenset(f.name for f in fields(PatternState))


def pattern_state(s: ViewState) -> PatternState:
    """View `s`'s pattern node's state, made there if it has none."""
    got = s.nodes.get(PATTERN)
    if got is None:
        got = s.nodes[PATTERN] = PatternState()
    return got


def put(s: ViewState, **kw) -> ViewState:
    """`s` with each of `kw` set: a `PatternState` field (`mode`, `mix`,
    `mod`, `media_*`) on its pattern's state, anything else on `s`."""
    for k, v in kw.items():
        setattr(pattern_state(s) if k in PATTERN_FIELDS else s, k, v)
    return s


def faces_view(**kw) -> ViewState:
    """A `ViewState` of `kw`, its `PatternState` fields on the pattern node's
    state (always there: the faces read it)."""
    mine = {k: kw.pop(k) for k in list(kw) if k in PATTERN_FIELDS}
    s = ViewState(**kw)
    pattern_state(s)
    return put(s, **mine)
