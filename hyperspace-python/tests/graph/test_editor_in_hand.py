"""What the add menu makes is in hand: its centre under the pointer until a
click puts it down — on a cable, spliced as a drag let go there is."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import answered, frame
from support.ui_shell import rig as shell_rig  # noqa: F401

from hyperspace import graph as G
from hyperspace import ui_client, ui_graph, ui_menu
from hyperspace.library import layout_map

from ._5 import PLACES, RUN, cable_mid, drag_rig, node_box, to_screen


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig




def _run(gs) -> tuple[str, ...]:
    return tuple(G.effect_of(x) for x in G.run_back(gs.spec, "output.all.image"))


def _point(rig, probe, canvas, frames: int = 3) -> None:
    imgui.get_io().add_mouse_pos_event(*to_screen(probe, canvas))
    for _ in range(frames):
        frame(rig.panel)


def _centre(rig, nid):
    (x, y), (w, h) = node_box(rig, nid)
    return (x + w / 2, y + h / 2)


def _placed(rig) -> dict:
    """The loaded patch's layout as the panel has it."""
    return ui_graph.own_layout(rig.panel).placed(layout_map(rig.lib.loaded_patch))


def _click(rig) -> None:
    io = imgui.get_io()
    io.add_mouse_button_event(0, True)
    frame(rig.panel)
    io.add_mouse_button_event(0, False)
    frame(rig.panel)
    frame(rig.panel)


def test_a_node_from_the_add_menu_follows_the_pointer_by_its_centre(rig, monkeypatch):
    gs, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    _point(rig, probe, (200.0, 400.0))
    answered(rig.panel, ui_graph.add_render(rig.panel, "effect", "wobble",
                        ui_graph.InHand((-600.0, 700.0))))
    _point(rig, probe, (200.0, 400.0))
    nid = "render:wobble.1"
    assert st["carry"]["ids"] == [nid]
    assert _centre(rig, nid) == pytest.approx((200.0, 400.0), abs=2.0)
    _point(rig, probe, (350.0, 300.0))
    assert _centre(rig, nid) == pytest.approx((350.0, 300.0), abs=2.0)
    # in hand it is nowhere yet: the layout still holds only where it was made
    assert _placed(rig)[nid] == [-600, 700]
    # a click on bare canvas puts it down there, unwired, on this panel: the
    # engine's map keeps where it was made, the place another panel starts it at
    _click(rig)
    assert st["carry"] is None
    (x, y), _ = node_box(rig, nid)
    assert _placed(rig)[nid] == [round(x), round(y)]
    assert rig.lib.loaded_patch.layout[nid] == [-600, 700]
    assert _run(gs) == ()
    _point(rig, probe, (900.0, 600.0))          # put down, it stays
    assert _centre(rig, nid) == pytest.approx((350.0, 300.0), abs=2.0)


def test_a_click_over_a_cable_splices_the_node_in_hand(rig, monkeypatch):
    gs, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    c, mid = cable_mid(rig, "rin:output.all/image")
    _point(rig, probe, mid)
    answered(rig.panel, ui_graph.add_render(rig.panel, "effect", "wobble",
                        ui_graph.InHand((-600.0, 700.0))))
    _point(rig, probe, mid)
    lit = st["onto_lit"]
    assert lit is not None and lit["best"] == c.id      # the cable a click lands on, lit
    assert _run(gs) == ()                            # … and nothing done until the click
    _click(rig)
    assert st["carry"] is None
    assert _run(gs) == ("wobble.1",)


def test_escape_puts_the_node_down_and_splices_nothing(rig, monkeypatch):
    gs, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    _, mid = cable_mid(rig, "rin:output.all/image")
    answered(rig.panel, ui_graph.add_render(rig.panel, "effect", "wobble",
                        ui_graph.InHand((-600.0, 700.0))))
    _point(rig, probe, mid)
    io = imgui.get_io()
    io.add_key_event(imgui.Key.escape, True)
    frame(rig.panel)
    io.add_key_event(imgui.Key.escape, False)
    frame(rig.panel)
    assert st["carry"] is None and _run(gs) == ()
    assert _centre(rig, "render:wobble.1") == pytest.approx(mid, abs=2.0)


def test_only_the_add_menu_puts_a_node_in_hand(rig, monkeypatch):
    drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    # a place that is not the add menu's (a cable let go in empty canvas): it stays
    answered(rig.panel, ui_graph.add_modifier(rig.panel, "smooth", at=(300.0, 40.0)))
    frame(rig.panel)
    assert st["carry"] is None
    # the add menu's own rows hand over its point as one that picks up
    m = ui_menu.Menu("t.add")
    st["menu"], st["menu_at"] = ("picker", ""), (300.0, 40.0)
    seen = []
    monkeypatch.setattr(ui_graph, "picker", lambda panel, view, at, m: seen.append(at))
    ui_graph.menu(rig.panel, st, st["view"], m)
    assert isinstance(seen[0], ui_graph.InHand) and tuple(seen[0]) == (300.0, 40.0)


def test_a_starter_is_in_hand_by_its_folded_group(rig, monkeypatch):
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    _point(rig, probe, (300.0, 400.0))
    assert answered(rig.panel, ui_graph.add_starter(rig.panel, "tracers", None,
                                ui_graph.InHand((0.0, 600.0)))) is None
    _point(rig, probe, (300.0, 400.0))
    ids = st["carry"]["ids"]
    assert len(ids) > 1
    (g,) = [g for g in st["view"].groups if set(ids) <= set(g.ids)]
    assert not g.open
    assert _centre(rig, g.id) == pytest.approx((300.0, 400.0), abs=2.0)
    # its members keep the shape they were laid in
    layout = rig.lib.loaded_patch.layout
    shape = [(layout[b][0] - layout[ids[0]][0], layout[b][1] - layout[ids[0]][1]) for b in ids]
    _point(rig, probe, (520.0, 250.0))
    _click(rig)
    assert st["carry"] is None
    assert _centre(rig, g.id) == pytest.approx((520.0, 250.0), abs=2.0)
    assert shape == [(layout[b][0] - layout[ids[0]][0], layout[b][1] - layout[ids[0]][1])
                     for b in ids]


def test_a_spawned_patch_with_no_saved_places_is_in_hand_whole(rig, monkeypatch):
    import json

    from support.patches import ACID_WASH

    from hyperspace import ui_routing
    from hyperspace.library import PATCHES

    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    bare = {**json.loads(ACID_WASH.read_text()), "name": "bare", "layout": {}}
    (rig.lib.home / PATCHES).mkdir(exist_ok=True)
    (rig.lib.home / PATCHES / "bare.json").write_text(json.dumps(bare))
    _point(rig, probe, (300.0, 400.0))
    assert answered(rig.panel, ui_graph.spawn(rig.panel, "bare", ui_graph.InHand((0.0, 600.0)), hand=True)) is None
    if ui_routing.sheet(rig.panel) is not None:
        ui_routing.keep_all(rig.panel)
        assert answered(rig.panel, ui_routing.settle_sheet(rig.panel, True)) is None
    _point(rig, probe, (300.0, 400.0))
    (g,) = st["view"].groups
    members = {m.id for m in g.members}
    assert len(members) > 1 and set(st["carry"]["ids"]) == members
    assert _centre(rig, g.id) == pytest.approx((300.0, 400.0), abs=2.0)
    _point(rig, probe, (520.0, 250.0))
    assert _centre(rig, g.id) == pytest.approx((520.0, 250.0), abs=2.0)
    _click(rig)
    assert st["carry"] is None
    assert members <= set(_placed(rig))


def test_a_channel_made_from_the_add_menu_is_in_hand_until_it_is_put_down(rig, monkeypatch):
    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    _point(rig, probe, (400.0, 300.0))
    assert answered(rig.panel, ui_graph.add_render(rig.panel, "channel", None,
                               ui_graph.InHand((400.0, 300.0)))) is None
    _point(rig, probe, (400.0, 300.0))
    nid = st["carry"]["ids"][0]
    assert nid.startswith("render:channel.") and st["carry"]["ids"] == [nid]
    assert _centre(rig, nid) == pytest.approx((400.0, 300.0), abs=2.0)
    _click(rig)
    (x, y), _ = node_box(rig, nid)
    assert st["carry"] is None and _placed(rig)[nid] == [round(x), round(y)]


def test_a_hand_is_put_down_on_its_own_deck_and_never_on_another_patch(rig, monkeypatch):
    from types import SimpleNamespace as NS

    _, probe = drag_rig(rig, monkeypatch, *RUN, layout=PLACES)
    st = ui_graph._state(rig.panel)
    nid = "render:scene"
    # leaving for another deck puts it down first, on the deck it was picked up on
    went = []
    ui_graph.pick_up(rig.panel, [nid])
    _point(rig, probe, (350.0, 300.0))
    here = rig.lib.loaded_patch
    st["panel_to"] = 2
    with monkeypatch.context() as m:
        m.setattr(rig.panel, "meta", NS(decks=("deck a", "deck b"), point_panel=went.append),
                  raising=False)
        ui_graph._arrive(rig.panel, st)
        assert went == [] and st["carry"] is None       # put down now; the move lands next frame
        ui_client.of(rig.panel).frame()
    assert went == ["deck b"]
    (x, y), _ = node_box(rig, nid)
    assert ui_graph.own_layout(rig.panel).placed(layout_map(here))[nid] == [round(x), round(y)] != PLACES[nid]
    # a patch loaded under a hand has a node of that name: it is not carried or written
    ui_graph.pick_up(rig.panel, [nid])
    _point(rig, probe, (500.0, 100.0))
    serial = rig.lib.loaded_patch.layout_serial
    rig.lib.load("loadable", "Drag")
    assert rig.lib.loaded_patch.layout_serial != serial
    _point(rig, probe, (600.0, 500.0))
    _click(rig)
    assert st["carry"] is None
    assert _placed(rig)[nid] == PLACES[nid]
