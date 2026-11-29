"""Plan 36 T6 (W6, D4): the **preset only** head chip, on by default.

On, the canvas draws the loadable patch section's nodes, what is wired to them
(less the controllers and the modulation), whatever feeds those, the
windows and (2026-10-31) the eight media channels; off, today's canvas. A
drawing choice only: the state outlives a loadable patch load, and hiding a node
lays nothing else out. A node the picker added this session stays drawn
(`ui_graph.reveal_node`): never saved, forgotten when it is deleted."""

from __future__ import annotations

import pytest
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import graphview, ui_graph


@pytest.fixture(autouse=True)
def _lit(monkeypatch):
    monkeypatch.setattr(ui_graph, "PATCH_ONLY", True)     # (the app's default)


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def drawn(st):
    return {n.id for n in st["view"].nodes if ui_graph.drawn_node(st, n)}


def upstream(view, seeds):
    """`seeds` and whatever feeds them, to full depth (what `patch_only`
    walks since 2026-10-31)."""
    feeds = {}
    for c in view.cables:
        a, b = (graphview.node_of(view, c.src_port), graphview.node_of(view, c.dst_port))
        feeds.setdefault(b, set()).add(a)
    out, todo = set(seeds), list(seeds)
    while todo:
        for x in feeds.get(todo.pop(), ()):
            if view.node(x) is not None and x not in out:
                out.add(x)
                todo.append(x)
    return out


def test_default_is_on():
    assert ui_graph.PATCH_ONLY is True


