"""A wired frame with nothing in it, however it is written."""

from __future__ import annotations

import pytest
from support.graph_json import Stub
from support.loadable import boot, put

from hyperspace import graph as G
from hyperspace import loadable
from hyperspace.library import LOADABLE


@pytest.mark.parametrize("section", [{"frame": "wired"},
                                     {"frame": "wired", "nodes": [], "wires": []}])
def test_an_empty_wired_frame_is_said_however_it_is_written(tmp_path, section):
    """A wired frame with nothing in it is black and says so, whether its
    `nodes` and `wires` are left out or written as empty lists (the
    migration ladder writes the lists out)."""
    rig = boot(tmp_path)
    stub = Stub()
    rig.loaded_patch.graph.attach(stub)
    put(rig.home, "Bare", values={"shape.1.bright": 2.0}, graph=section)
    rig.lib.load(LOADABLE, "Bare")
    assert stub.wiring == G.EMPTY
    assert rig.loaded_patch.notes == [loadable.NO_GRAPH_SAID]
