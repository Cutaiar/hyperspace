"""What the graph page draws, for the graph-area tests."""

from __future__ import annotations

from hyperspace import ui_graph
from support.ui_shell import frame


def drawn_ids(rig, monkeypatch):
    """The nodes the page draws next frame (its `_node_shown` calls)."""
    seen: list[str] = []
    real = ui_graph._node_shown
    monkeypatch.setattr(ui_graph, "_node_shown", lambda st, n, drawn: (seen.append(n.id),
                                                                        real(st, n, drawn)))
    frame(rig.panel, "graph")
    monkeypatch.setattr(ui_graph, "_node_shown", real)
    return seen
