"""graph.py stays a render-stack module that writes no param; its channel list
is media's."""

from __future__ import annotations

import ast
from pathlib import Path

from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace.media import channels


def test_graph_imports_only_the_render_stack_and_names_no_write():
    """graph.py imports moderngl and its sibling render modules only,
    never params, routing, library, loadable patch, undo, control, app or ui,
    and no node method is named apply, modulate, snapshot or set_value."""
    tree = ast.parse(Path(G.__file__).read_text())
    banned = {"params", "routing", "library", "loadable", "undo", "control", "app", "ui",
              "overlay", "config", "midi", "bridge", "dream", "osc", "torch", "leap",
              "segment", "Vision"}
    for node in ast.walk(tree):
        names = []
        if isinstance(node, ast.ImportFrom):
            names = [(node.module or "").split(".")[-1]] + [a.name for a in node.names]
        elif isinstance(node, ast.Import):
            names = [a.name.split(".")[-1] for a in node.names]
        assert not banned & set(names), names
    called = {n.func.attr for n in ast.walk(tree)
              if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)}
    assert not called & {"set_value", "modulate", "apply", "snapshot"}
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
    assert not defined & {"set_value", "modulate", "apply", "snapshot"}
    # the dependency runs one way: outputs.py imports nothing of the graph
    from hyperspace import outputs

    for node in ast.walk(ast.parse(Path(outputs.__file__).read_text())):
        if isinstance(node, ast.ImportFrom):
            assert (node.module or "").split(".")[-1] != "graph", node.module
            assert "graph" not in {a.name for a in node.names}
        elif isinstance(node, ast.Import):
            assert "graph" not in {a.name.split(".")[-1] for a in node.names}


def test_the_media_channels_are_medias_list():
    assert G.MEDIA_CHANNELS == channels.CHANNELS == "abcdefghijklmnopqrstuvwxyz"
    last = G.read_graph(wired(("channel.z", "output.all.image")))
    assert last.notes == () and G.Wire("channel.z", "output.all.image") in last.wiring().wires
    past = G.read_graph(wired(("channel.aa", "output.all.image")))
    assert past.notes and "channel.aa" in past.notes[0]
    assert G.Wire("channel.aa", "output.all.image") not in past.wiring().wires
