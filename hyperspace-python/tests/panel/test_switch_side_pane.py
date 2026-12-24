"""A switch node's side pane: a click on an input's chip is a ``set`` of the
switch's select by choice, one undo step, and the chip of the pick is lit."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.graph_edit import panel_edit
from support.ui_shell import answered, build_rig, frame
from support.wire import heard

from hyperspace import graphmodel, ui, ui_client, ui_graph


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        imgui.get_io().set_ini_filename("")
        r.panel.desk = False
        frame(r.panel, "graph")
        yield r


def _switch(rig) -> graphmodel.VNode:
    e = panel_edit(rig.panel)
    assert e.add_node("channel") is None
    frame(rig.panel, "graph")                   # the page asks the graph it sends under
    frame(rig.panel, "graph")                   # …and reads it (a frame later in a panel process)
    assert answered(rig.panel, ui_graph.switch_channels(rig.panel, "pattern.1.media")) is None
    frame(rig.panel, "graph")
    view = ui_graph._state(rig.panel)["view"]
    return next(n for n in view.nodes if graphmodel.is_a(n.ref, "SwitchNode"))


def test_a_chip_sets_the_switchs_select_by_choice(rig, monkeypatch):
    n = _switch(rig)
    pid = n.words.switch
    client = ui_client.of(rig.panel)
    assert heard(client, lambda: client.base(pid)) == 1
    assert not heard(client, lambda: client.view(pid)).placeholder     # its chips' choices read
    chip = ui.lit_chip
    lit = {}

    def pressed(label, on, *a, **k):
        k_ = int(label.rpartition(".")[2])
        lit[k_] = on
        return chip(label, on, *a, **k) or k_ == 2
    with monkeypatch.context() as m:
        m.setattr(ui, "lit_chip", pressed)
        imgui.new_frame()
        imgui.begin("side")
        ui_graph._switch_block(rig.panel, ui_graph._state(rig.panel)["view"], n)
        imgui.end()
        imgui.end_frame()
    assert lit[1] and not lit[2]
    client.frame()
    frame(rig.panel, "graph")
    assert rig.reg[pid].value == 2
    assert client.said == ""
