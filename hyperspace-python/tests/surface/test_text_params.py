"""A text param through the control API: a panel sets it by ``text`` as one
undo step, every other role is refused in words, a text param takes no
other form and no other param takes text, and the fast feed and the panel's
mirror carry its words; the movers' read names the nodes a mover may target, and the
shape menu groups the catalog as a form's menu does, and a scheme's feel is read
as its router runs it."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import graphview, surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface.refusal import BAD_COMMAND, KIND, OUTSIDE

PID = "grip.target"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def test_a_panel_sets_a_text_param_by_its_words(rig):
    got = _send(rig, Command("set", PID, {"text": "shape.1"}))
    assert got.ok and rig.reg[PID].base == "shape.1"
    assert got.results[0]["text"] == "shape.1"
    assert _send(rig, Command("set", PID, {"text": ""})).ok and rig.reg[PID].base == ""


def test_a_text_param_set_from_a_panel_is_one_undo_step(rig):
    was = rig.reg[PID].base
    steps = len(rig.undo.stack)
    assert _send(rig, Command("set", PID, {"text": "cloud.9"}), label="target").ok
    _frame(rig, SETTLE)
    assert len(rig.undo.stack) == steps + 1 and rig.undo.stack[-1].label == "panel: target"
    assert rig.undo.undo() and rig.reg[PID].base == was


def test_another_role_is_refused_a_text_param_in_words(rig):
    t = rig.api.hello("telephone")
    was = rig.reg[PID].base
    got = _send(rig, Command("set", PID, {"text": "cloud.9"}), c=t)
    assert not got.ok and got.refusal.code == OUTSIDE and "only a panel" in got.refusal.words
    assert rig.reg[PID].base == was


@pytest.mark.parametrize(("cmd", "code"), [
    (Command("set", PID, {"norm": 0.5}), KIND),
    (Command("set", PID, {"text": "x", "if": 0.0}), KIND),
    (Command("set", "shape.1.bright", {"text": "x"}), KIND),
])
def test_a_text_param_takes_text_alone_and_nothing_else_takes_text(rig, cmd, code):
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == code


def test_text_that_is_not_words_is_refused_as_the_command_is_read():
    got = Command.from_json({"verb": "set", "id": PID, "text": 3})
    assert isinstance(got, surface.Refusal) and got.code == BAD_COMMAND


def test_the_values_read_carries_a_text_params_words(rig):
    rig.reg[PID].set("shape.1")
    got = rig.api.values(rig.panel, [PID])
    assert got[PID]["value"] == "shape.1" and got[PID]["text"] == "shape.1"


def test_the_movers_read_names_the_nodes_a_mover_may_target(rig):
    gs = rig.deck.loaded_patch.graph
    want = graphview.mover_targets(gs.spec, graphview.POSE_KINDS)
    got = rig.api.movers(rig.panel, list(graphview.POSE_KINDS))
    assert [n["id"] for n in got] == want
    assert all(n["label"] == graphview.label_of(n["id"]) for n in got)
    assert rig.api.movers(rig.panel, "shape").code == BAD_COMMAND


def test_the_shape_menu_groups_the_catalog_as_a_forms_menu_does(rig):
    from hyperspace import catalog, geometry
    got = rig.api.shape_menu(rig.panel)
    assert [(f["section"], f["family"], [s["index"] for s in f["shapes"]]) for f in got] \
        == catalog.menu()
    assert all(s["name"] == geometry.SHAPES[s["index"]].name for f in got for s in f["shapes"])
    assert rig.api.shape_graph(rig.panel) == catalog.graph()


def test_the_movers_read_puts_a_held_node_the_graph_lacks_first_with_its_label(rig):
    got = rig.api.movers(rig.panel, list(graphview.POSE_KINDS), "shape.44")
    assert got[0] == {"id": "shape.44", "label": graphview.label_of("shape.44")}


def test_the_feel_read_is_the_routers_feel_of_a_scheme(rig):
    m = rig.deck.router.source_feel("axis")
    got = rig.api.feel(rig.panel, "axis")
    assert got == {"mode": m.mode, "atk": m.atk, "rel": m.rel, "dur": m.dur, "bounce": m.bounce}
    assert rig.api.feel(rig.panel, "").code == BAD_COMMAND
