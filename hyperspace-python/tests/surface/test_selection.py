"""The selection is the engine's, one a client: a `select` command holds it,
writes nothing and is no undo step; the snapshot and the events say each
client's; the panel publishes its GRAPH selection through its own client."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import surface, ui_client, ui_graph, undo, writes
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.reg.apply()


def _select(r, c, nid: str = ""):
    got = []
    r.cd.send(c, Batch(c.id, (Command("select", nid),)), got.append)
    _frame(r)
    return got[0]


def test_a_select_holds_the_clients_selection_and_writes_nothing(rig):
    _frame(rig, SETTLE)
    t = rig.api.hello("telephone")
    serial, steps = writes.serial(), len(rig.undo.stack)
    assert _select(rig, t, "kaleido.1").ok
    assert rig.api.selection("telephone") == "kaleido.1" and t.selected == "kaleido.1"
    _frame(rig, SETTLE)
    assert writes.serial() == serial and len(rig.undo.stack) == steps
    assert _select(rig, t).ok and rig.api.selection("telephone") is None


def test_each_client_holds_its_own_and_the_others_see_it(rig):
    a, b = rig.api.hello("panel", role=surface.PANEL), rig.api.hello("panel")
    _select(rig, a, "kaleido.1")
    _select(rig, b, "acid.1")
    snap = rig.api.snapshot(a)
    assert snap["selected"] == "kaleido.1"
    assert {c["id"]: c["selected"] for c in snap["clients"]} == {"panel": "kaleido.1", "panel.2": "acid.1"}


def test_a_new_selection_is_said_once_and_the_same_one_not_again(rig):
    t = rig.api.hello("telephone")
    seq = rig.api.watched.seq
    _select(rig, t, "kaleido.1")
    _select(rig, t, "kaleido.1")
    said = [e for e in rig.api.events(seq)["events"] if e["kind"] == "selection"]
    assert [(e["by"], e["node"]) for e in said] == [("telephone", "kaleido.1")]


def test_select_may_share_a_batch_and_needs_no_id(rig):
    t = rig.api.hello("telephone")
    got = []
    rig.cd.send(t, Batch(t.id, (Command("select", "camera.1"), Command("set", "shape.1.bright",
                                                                      {"norm": 0.3}))), got.append)
    _frame(rig)
    assert got[0].ok and rig.api.selection("telephone") == "render:camera.1"
    assert isinstance(Batch.from_json({"client": "t", "commands": [{"verb": "select"}]}), Batch)


def test_the_panel_publishes_its_graph_selection_through_its_client(rig):
    panel = SimpleNamespace(reg=rig.reg)
    panel.client = ui_client.PanelClient(rig.api, rig.cd)
    ui_graph._published(panel, "kaleido.1")
    _frame(rig)
    assert rig.api.selection("panel") == "kaleido.1"
    ui_graph._published(panel, None)
    _frame(rig)
    assert rig.api.selection("panel") is None


def test_a_selection_names_a_node_the_patch_holds_and_never_a_param(rig):
    t = rig.api.hello("telephone")
    param = _select(rig, t, "shape.1.bright")
    assert not param.ok and param.refusal.code == "no-node"
    gone = _select(rig, t, "render:acid.7")
    assert not gone.ok and gone.refusal.words == "render:acid.7 is not in the patch's graph"


def test_a_selection_whose_node_goes_is_let_go_and_said(rig):
    t = rig.api.hello("telephone")
    _frame(rig)
    assert _select(rig, t, "camera.1").ok
    seq = rig.api.watched.seq
    got = []
    panel = rig.api.hello("panel", role=surface.PANEL)
    rig.cd.send(panel, Batch(panel.id, (Command("drop", "camera.1"),)), got.append)
    _frame(rig, 2)
    assert got[0].ok and rig.api.selection("telephone") is None
    said = [e for e in rig.api.events(seq)["events"] if e["kind"] == "selection"]
    assert said and said[-1]["node"] is None and said[-1]["by"] == "telephone"


def test_a_select_writes_no_written_event(rig):
    t = rig.api.hello("telephone")
    seq = rig.api.watched.seq
    _select(rig, t, "camera.1")
    assert "written" not in [e["kind"] for e in rig.api.events(seq)["events"]]


def test_the_panel_sends_its_selection_again_until_the_engine_holds_it(rig):
    panel = SimpleNamespace(reg=rig.reg)
    panel.client = ui_client.PanelClient(rig.api, rig.cd)
    ui_graph._published(panel, "render:camera.1")
    ui_graph._published(panel, "render:camera.1")
    assert len(rig.cd.waiting) == 2                 # not landed yet: sent again
    _frame(rig)
    ui_graph._published(panel, "render:camera.1")
    assert len(rig.cd.waiting) == 0 and rig.api.selection("panel") == "render:camera.1"


@pytest.mark.parametrize("nid", ["render:canvas", "render:output.all", "render:ground", "render:output.1"])
def test_a_node_the_canvas_always_draws_is_selectable_and_seen_by_another_client(rig, nid):
    t, other = rig.api.hello("telephone"), rig.api.hello("tablet")
    assert _select(rig, t, nid).ok
    rig.api.now = 10.0
    seen = rig.api.snapshot(other)["clients"]
    assert any(c["id"] == "telephone" and c["selected"] == nid for c in seen)


def test_a_declared_macro_is_selectable_and_an_output_that_is_no_window_is_not(rig):
    t = rig.api.hello("telephone")
    assert "macro.1" in rig.reg
    assert _select(rig, t, "macro.1").ok
    for bad in ("render:output.0", "render:output.x"):
        assert not _select(rig, t, bad).ok, bad
