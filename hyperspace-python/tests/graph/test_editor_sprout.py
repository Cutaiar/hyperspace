"""A cable let go in empty canvas: the add menu opens there, and what it adds
is wired back to the pin the cable came from — one port taken outright,
several asked (the stub's own port picker)."""

from __future__ import annotations

import frame_runs
import pytest
from support.ui_shell import answered, frame, landed
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graphview, ui_graph, ui_kit, ui_menu, ui_routing
from hyperspace import ui_effect_picker as fxpick
from hyperspace.dkit import menu as M
from hyperspace.params import Kind


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


def _arm(panel, pin: str) -> dict:
    """The state a let-go in empty canvas leaves once its menu closes: the
    pin the cable came from, and the nodes there before the pick."""
    st = ui_graph._state(panel)
    st["sprout_wire"] = {"pin": pin, "left": ui_graph.SPROUT_WAIT,
                         "before": frozenset(n.id for n in st["view"].nodes)}
    return st


def _free_param(rig):
    """A modulatable continuous param nothing performs."""
    table = rig.router.table
    for p in rig.reg:
        if (ui_routing.route_target(p) and not p.alias and p.kind is Kind.CONTINUOUS
                and table.owner(p.id) is None and not table.routes_to(p.id)):
            return p
    raise AssertionError("no free param")


def test_a_node_the_sprout_menu_added_takes_the_one_port_that_fits(rig):
    # a drag from a param's `mod` stub: a modifier has one output, so there
    # is nothing to ask and the cable is made
    panel, table = rig.panel, rig.router.table
    frame(panel, "graph")
    p = _free_param(rig)
    st = _arm(panel, f"{graphview.MOD}:{p.id}")
    m = table.modifier(answered(panel, ui_graph.add_modifier(panel, "smooth", at=(300.0, 40.0))))
    frame(panel, "graph")                       # `_sprout_settle` runs here
    landed(panel)
    assert [b.source for b in table.routes_to(p.id)] == [m.address]
    assert st["sprout_wire"] is None and st["land"] is None


def test_a_node_with_several_ports_asks_which_one(rig):
    panel, table = rig.panel, rig.router.table
    frame(panel, "graph")
    st = _arm(panel, "out:lane@analyzer:0")
    m = table.modifier(answered(panel, ui_graph.add_modifier(panel, "combine", at=(300.0, 40.0))))     # two inputs
    frame(panel, "graph")
    assert table.modifier(m.id).inputs == ("", "")      # nothing taken yet
    held = st["land"]
    assert held is not None and held["node"] == m.id and held["fixed"] == "out:lane@analyzer:0"
    # it is the picker a drag onto a collapsed node's stub opens, so the
    # ports are its rows — and picking one wires the cable
    menu = ui_menu.Menu("t.land")
    ui_graph._land_menu(panel, st, st["view"], menu)
    assert menu.labels()[:2] == ["in 1", "in 2"]
    assert menu.pick(f"in:{m.id}.1")
    landed(panel)
    assert table.modifier(m.id).inputs == ("", "lane@analyzer:0")


def test_a_picture_node_wired_from_a_pin_it_cannot_take_says_so(rig):
    # the hands make geometry, so a resize asked for from their pin takes no
    # cable: it is added where it was asked for, and the head says why
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "rout:hands.1")
    answered(panel, ui_graph.add_render(panel, "resize"))
    frame(panel, "graph")
    assert st["view"].node("render:resize.1") is not None
    assert st["land"] is None and st["sprout_wire"] is None
    assert st["note"].startswith(graphview.NOTHING_TAKES.format(label="Resize 1"))


def test_a_node_that_fits_is_wired_from_a_render_pin(rig):
    # the same drag, with a node that CAN take the geometry
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "rout:hands.1")
    answered(panel, ui_graph.add_render(panel, "scene"))
    frame(panel, "graph")       # the settle wires it …
    frame(panel, "graph")       # … and the next view holds the cable
    # (the rig's patch has the scene and the hands' own scene, so the new
    # one is numbered after the hands' own)
    new = f"scene.{frame_runs.HANDS + 1}"
    assert any(c.id == f"wire:hands.1>{new}/geometry" for c in st["view"].cables)


def test_a_pick_that_adds_nothing_drops_the_wait(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "out:lane@analyzer:0")
    for _ in range(ui_graph.SPROUT_WAIT):
        assert st["sprout_wire"] is not None
        frame(panel, "graph")
    assert st["sprout_wire"] is None


def test_the_pin_a_drag_comes_from_reads_through_a_one_output_stub(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    m = rig.router.table.modifier(answered(panel, ui_graph.add_modifier(panel, "smooth", at=(300.0, 40.0))))
    frame(panel, "graph")
    view = st["view"]
    # a collapsed modifier's out stub stands for its one lane, so the drag
    # has a real pin and the add menu can wire what it makes
    st["names"][-1] = f"{graphview.STUB_OUT}:{m.id}"
    assert ui_graph.sprout_pin(view, st, -1) == f"out:{m.address}"
    # a node's INPUT stub is not resolved: which port the cable leaves is
    # the person's to say (`_sprout_drag` refuses it in words)
    st["names"][-2] = f"{graphview.STUB_IN}:{m.id}"
    assert graphview.is_stub(ui_graph.sprout_pin(view, st, -2))
    assert st["names"].get(-3) is None and ui_graph.sprout_pin(view, st, -3) == ""


def test_the_sprout_menu_is_the_picker_headed_by_the_pin(rig):
    panel = rig.panel
    frame(panel, "graph")
    st = ui_graph._state(panel)
    st["sprout"] = {"pin": "out:lane@analyzer:0", "at": (10.0, 20.0)}
    m = ui_menu.Menu("t.sprout")
    ui_graph._sprout_menu(panel, st, st["view"], m)
    assert m.rows[0].label == ui_graph.SPROUT_FROM.format(
        name=ui_graph._name(st["view"], "out:lane@analyzer:0"))
    assert m.hint == ui_graph.ADD_SEARCH            # it searches, as the picker does
    assert m.row("modifier", "smooth") is not None


def test_the_wait_stands_still_while_the_pick_has_a_dialog_of_its_own(rig):
    # **effects…** adds nothing itself: it opens the tile dialog, and the
    # node arrives when a tile is picked, which is as long as the person
    # takes. The wire waits for it rather than running out meanwhile.
    panel = rig.panel
    frame(panel, "graph")
    st = _arm(panel, "rout:hands.1")
    fxpick.open_picker(st, "add")
    for _ in range(ui_graph.SPROUT_WAIT * 3):
        frame(panel, "graph")
    assert st["sprout_wire"] is not None
    # the dialog closed with nothing picked: the wait runs out as it does
    # after any other row that added nothing
    st.pop(fxpick.KEY, None)
    for _ in range(ui_graph.SPROUT_WAIT):
        frame(panel, "graph")
    assert st["sprout_wire"] is None


def test_a_port_search_does_not_carry_over_to_the_next_drop(rig, monkeypatch):
    # every drop reuses the one popup key, and `land` drops the picker the
    # moment a port is picked. A closed frame is what clears the field
    # (the kit's `_closed`), so the canvas submits one whether or not a
    # picker is still held — otherwise the query typed into it would
    # filter the NEXT drop's ports.
    monkeypatch.delenv(ui_kit.ENV, raising=False)
    panel = rig.panel
    frame(panel, "graph")
    assert ui_kit.ready()
    kit = panel.__dict__[ui_kit.STATE]["ui"]
    st = ui_graph._state(panel)
    assert st["land"] is None                   # no picker held: the state a pick leaves
    M.set_query(kit, ui_graph.LAND, "in 2")
    frame(panel, "graph")
    assert M.query(kit, ui_graph.LAND) == ""


def test_the_effect_picker_tiles_the_engines_list_and_a_click_adds_the_effect(rig, monkeypatch):
    # the tiles are the files the engine lists for the panel's deck, by family,
    # and a click on one adds that effect as the menu's row did
    from ui_driver import Driver

    panel = rig.panel
    frame(panel, "graph")
    listed = panel.client.effects()
    names = [t["name"] for _, group in listed["families"] for t in group]
    assert names
    st = ui_graph._state(panel)
    fxpick.open_picker(st, "add", (400.0, 300.0))
    d = Driver(step=lambda: frame(panel, "graph"))
    d.record(monkeypatch.setattr)
    d.run(d.wait(2))
    assert st[fxpick.KEY]["up"]
    drawn = [k.removeprefix("effects.pick.") for k in d.rects if k.startswith("effects.pick.")]
    assert drawn == names
    before = {n["file"] for n in rig.loaded_patch.graph.doc["nodes"] if n["kind"] == "effect"}
    pick = next(n for n in names if n not in before)
    d.run(d.click(f"effects.pick.{pick}"), d.wait(2))
    after = [n["file"] for n in rig.loaded_patch.graph.doc["nodes"] if n["kind"] == "effect"]
    assert pick in after and fxpick.KEY not in st
