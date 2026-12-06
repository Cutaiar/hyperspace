"""Look-back and dream words of an old frame are refused by a live frame."""

from __future__ import annotations

import pytest

from hyperspace import graph as G


@pytest.mark.parametrize("entry", [
    {"kind": "lookback", "instance": 2}, {"kind": "echo", "index": 2}, {"kind": "dream"},
    {"kind": "history", "holds": "scene"}])
def test_a_live_frame_refuses_an_old_entry_kind_in_words(entry):
    """A look-back, a ring's echo, the dream node and the history are no
    entry kinds of a wired frame: the section is refused, the kind named,
    nothing converted."""
    with pytest.raises(G.GraphError, match=f"unknown node kind '{entry['kind']}'"):
        G.read_graph({"frame": "wired", "nodes": [entry]})


def test_a_live_frame_refuses_a_wire_on_a_look_back_as_no_node():
    """A wire naming the look-back, its capture or an echo names no node
    of a wired frame: each is dropped with a note, the rest standing."""
    spec = G.read_graph({"frame": "wired",
                         "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                   {"from": "scene", "to": "lookback.capture"},
                                   {"from": "lookback", "to": "output.all.image"},
                                   {"from": "echo.2", "to": "output.2.image"},
                                   {"from": "lookback.echo.1", "to": "output.3.image"}]})
    assert [n.partition(" — ")[2].partition(":")[0] for n in spec.notes] == [
        "no input 'lookback.capture'", "no node 'lookback'", "no node 'echo.2'",
        "no node 'lookback.echo.1'"]
    assert spec.wires == (G.Wire("shape.1", "scene.geometry"),)
