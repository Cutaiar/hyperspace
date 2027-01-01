"""The right-click menu of a param: its id, what modulates it, the Learn items offered only where
they can act, Unbind of what is bound, and Route a lane here."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.faces_view import copies_of
from support.midi import rig as midi_rig  # noqa: F401
from support.routing import legacy6_routes
from support.ui_shell import (
    INSTANCES_BODY,
    SHAPE_BODY,
    _click,
    _learn_over,
    _selected_frame,
    answered,
    build_rig,
    deck_of,
    frame,
    landed,
    menu,
    page_frame,
    with_instances,
)
from support.wire import SETTLE_FRAMES, heard, reads_in

from hyperspace import learn, routing, ui, ui_client, ui_routing
from hyperspace.app import CONTROL_SIZE
from hyperspace.learn import LANE_DEPTH
from hyperspace.params import PLANES, Kind
from hyperspace.players import Players
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.surface import ClientsDevice, Surface
from hyperspace.surface.wire import remote
from hyperspace.ui import Panel
from hyperspace.ui_client import PanelClient
from panel._1 import TALL, shape_pane
from panel._3 import ANALYZER_NODE, list_analyzer

# ---- the menu of a param opens from its widget or its label ----


def _popups(monkeypatch) -> tuple[list[str], list[str]]:
    """(the ids of the context popups that are open, the items they draw),
    appended to as frames draw: the real `begin_popup_context_item`, so a
    popup is open only because a real right-click opened it."""
    opened: list[str] = []
    items: list[str] = []
    begin, item = imgui.begin_popup_context_item, imgui.menu_item_simple

    def begin_ctx(str_id=None, *a, **k):
        hit = begin(str_id, *a, **k)
        if hit:
            opened.append(str_id)
        return hit

    def menu_item(label, *a, **k):
        items.append(label)
        return item(label, *a, **k)
    monkeypatch.setattr(imgui, "begin_popup_context_item", begin_ctx)
    monkeypatch.setattr(imgui, "menu_item_simple", menu_item)
    return opened, items


# the copies' field row on the instancing node's panel
FIELD_ROW = ("instances.1.layout", "instances.1.motion", "instances.1.amplitude", "instances.1.rate")
ROT_RATES = tuple(f"shape.1.rate.{name}" for name in PLANES)


def _kit_slider_and_label(rig_, monkeypatch):
    """On a kit slider field and on its label."""
    r, d = rig_
    shown: list[str] = []
    real = r.panel._ctx_learn_block
    r.panel._ctx_learn_block = lambda a, p, m: (shown.append(a.id), real(a, p, m))[1]
    d.run(d.click("shape.1.points_alpha", button=1), d.wait(2))
    assert "shape.1.points_alpha" in shown
    d.run(d.key(imgui.Key.escape), d.park(), d.wait(2))
    shown.clear()
    x0, y0, _x1, _ = d.rect("shape.1.lines_alpha")
    d.run(d.click((x0 + 8, y0 - 10), button=1), d.wait(2))   # its header, above the slider
    assert "shape.1.lines_alpha" in shown


def _a_rows_label(rig, monkeypatch):
    """A right-click on a row's label — the dummy `_row` and
    `half` draw, the label line of a `_fader` — opens the menu the widget
    beside it draws: `open_popup_on_item_click` with the id `_ctx` uses,
    in the same id scope. Real mouse events over the real Panel: the popup
    that opens is the param's own, with its items, and nothing moved."""
    panel, reg = rig.panel, rig.reg
    # the desk clear of the panel, the shape's panel whole on screen
    imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], TALL)
    _learn_over(rig)
    labels: dict[str, tuple] = {}
    real = Panel._ctx_label

    def ctx_label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", ctx_label)
    opened, items = _popups(monkeypatch)
    list_analyzer(panel)
    shape = lambda: page_frame(panel, SHAPE_BODY)
    pane = lambda: _selected_frame(panel, ANALYZER_NODE)
    for draw, pid in ((shape, "shape.1.bright"),            # a `_fader`
                      (pane, "band.analyzer.gain"),         # no desk row: the meta controller's
                      (shape, "shape.1.rate.XY")):          # a `half`, in a table cell
        labels.clear()
        draw()
        draw()
        assert pid in labels, f"{pid}: no label"
        rect = labels[pid]
        assert rect[2] - rect[0] > 8 and rect[3] - rect[1] > 8
        before = reg[pid].base
        opened.clear()
        items.clear()
        _click(panel, rect, button=1)
        assert opened and set(opened) == {f"##ctx.{pid}"}, (pid, opened)
        if not ui_routing.desk_target(reg[pid]):     # (the meta controller's)
            assert "Learn desk" not in items and "Route a lane here…" not in items
        else:
            assert "Learn desk" in items and "Route a lane here…" in items
        assert reg[pid].base == before
        # a left click elsewhere closes it; a left click on the label opens nothing
        _click(panel, (2, 2, 4, 4))
        opened.clear()
        _click(panel, rect, button=0)
        assert opened == [] and reg[pid].base == before


def _the_field_row_and_the_rate_cells(rig, monkeypatch):
    """The controls the field row holds on the instancing node's panel (the layout, motion,
    amp and rate) and the six plane rates on the shape's each open their own binding menu on a
    right-click, and the right-click sets nothing. The window is taller than the control size:
    on the kit the shape's panel is longer than one screen, and a control scrolled out of view
    takes no click."""
    with_instances(rig.loaded_patch)
    imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], TALL)
    rects: dict[str, tuple[float, float, float, float]] = {}
    opened: list[str] = []

    def item(fn):
        real = getattr(imgui, fn)

        def rec(label, *a, **k):
            out = real(label, *a, **k)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rects[label.split("##", 1)[-1]] = (lo.x, lo.y, hi.x, hi.y)
            return out
        monkeypatch.setattr(imgui, fn, rec)
    for fn in ("combo", "slider_float", "slider_int", "invisible_button"):
        item(fn)
    real_popup = imgui.begin_popup_context_item

    def popup(str_id, *a, **k):
        out = real_popup(str_id, *a, **k)
        if out:
            opened.append(str_id)
        return out
    monkeypatch.setattr(imgui, "begin_popup_context_item", popup)

    rig.reg["instances.1.count"].set(7)
    rig.reg["instances.1.layout"].set(1)
    rig.reg["instances.1.motion"].set(1)
    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard      # Escape closes a menu
    for body, pid in [*((INSTANCES_BODY, p) for p in FIELD_ROW),
                      *((SHAPE_BODY, p) for p in ROT_RATES)]:
        for _ in range(3):
            page_frame(rig.panel, body)
        x0, y0, x1, y1 = rects[pid]
        opened.clear()
        io.add_mouse_pos_event((x0 + x1) / 2, (y0 + y1) / 2)
        page_frame(rig.panel)
        io.add_mouse_button_event(1, True)
        page_frame(rig.panel)
        io.add_mouse_button_event(1, False)
        page_frame(rig.panel)
        page_frame(rig.panel)
        assert f"##ctx.{pid}" in opened, (pid, opened)
        assert set(opened) == {f"##ctx.{pid}"}, (pid, opened)
        io.add_mouse_pos_event(-1.0, -1.0)
        io.add_key_event(imgui.Key.escape, True)
        page_frame(rig.panel)
        io.add_key_event(imgui.Key.escape, False)
        page_frame(rig.panel)
        page_frame(rig.panel)
    # a right-click sets nothing
    assert copies_of(rig.view).count == 7 and copies_of(rig.view).layout == 1 and copies_of(rig.view).motion == 1


def _every_meter(rig, monkeypatch):
    """One `_ctx` per meter in the pane of the analyzer the desk controls, each
    under its own key, so no two popups in the pane share an id. A real right-click on the fourth meter opens
    that meter's menu and selects nothing."""
    panel, reg = rig.panel, rig.reg
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    _learn_over(rig)
    n = rig.chain.n
    keys: list[str] = []
    rects: dict[str, tuple] = {}
    real = Panel._ctx

    def ctx(self, a, key="", extra=None):
        if a.id == "band.select":
            keys.append(key)
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            rects[key] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a, key, extra)
    monkeypatch.setattr(Panel, "_ctx", ctx)
    list_analyzer(panel)
    _selected_frame(panel, ANALYZER_NODE)       # the analyzer the desk controls: its pane
    keys.clear()
    frame(panel)
    meters = [f".{i}" for i in range(n)]
    assert [k for k in keys if k] == meters
    assert len(keys) == len(set(keys)), f"two menus share an id: {keys}"
    opened, items = _popups(monkeypatch)
    sel = reg["band.select"].base
    assert sel != 3
    _click(panel, rects[".3"], button=1)
    assert opened and set(opened) == {"##ctx.band.select.3"}
    assert "Learn desk" not in items                  # the meta controller's
    assert reg["band.select"].base == sel             # a right-click selects nothing
    # armed from a meter, the learn's red frame is on the meters too
    framed: list[str] = []
    frame_ = Panel._learn_frame
    monkeypatch.setattr(Panel, "_learn_frame",
                        lambda self, p: (framed.append(p.id), frame_(self, p))[1])
    frame(panel)
    assert framed.count("band.select") >= n
    _click(panel, (2, 2, 4, 4))
    _click(panel, rects[".3"])                        # the left click still selects
    assert reg["band.select"].base == 3


CLICKS = {
    "kit_slider_and_label": _kit_slider_and_label,
    "row_label": _a_rows_label,
    "field_row_and_rate_cells": _the_field_row_and_the_rate_cells,
    "meters": _every_meter,
}


@pytest.mark.parametrize("case", CLICKS)
def test_right_clicking_a_widget_or_its_label_opens_that_params_own_menu(
        case, tmp_path, monkeypatch):
    if case == "kit_slider_and_label":
        with shape_pane(tmp_path, monkeypatch) as rig_:
            CLICKS[case](rig_, monkeypatch)
    else:
        with build_rig(tmp_path) as r:
            CLICKS[case](r, monkeypatch)


# ---- Learn ----


def _a_file_path(rig, monkeypatch) -> str:
    """A file-path param (Kind.TEXT) drawn in the SEQ section by the
    panel's own widget (`Panel._path`); no page draws a TEXT param of its
    own, and the widget's contract holds. Returns its id."""
    view, pid = rig.view, "view.test_file"
    view.test_file = ""
    rig.reg.text(pid, "Test file", lambda: view.test_file,
                 lambda v: setattr(view, "test_file", v), group="view")
    monkeypatch.setattr(type(rig.panel), "_page_seq", lambda self, dt: self._path(pid))
    return pid


def _menu(panel, monkeypatch, pid: str, page: str, click: str | None = None
          ) -> tuple[list[str], list[str]]:
    """`menu`, drawn once the reads the open menu asks have come in, as the
    menu a person opened shows them a frame after it opens."""
    for _ in range(SETTLE_FRAMES):
        menu(panel, monkeypatch, pid, page)
        if reads_in(panel):
            break
    return menu(panel, monkeypatch, pid, page, click)


def _learn_items(items: list[str]) -> list[str]:
    return [i for i in items if i.startswith(("Learn", "Cancel"))]


def _learn_desk_and_hand(rig, monkeypatch):
    """The one "Learn" is **Learn desk** and **Learn hand ▸ left / right**. With a tracker:
    both; without: Learn desk only; a param a hand cannot drive (not modulatable): no hand item;
    a file path: neither. Each arms the learn with what it waits for; armed, the menu reads the
    hint and offers Cancel."""
    panel = rig.panel
    lrn = _learn_over(rig)
    assert panel.hands is not None and panel.midi is None
    _, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert _learn_items(items) == ["Learn desk", "Learn hand ▸", "Learn hand/left",
                                   "Learn hand/right"]
    assert "Learn" not in items
    # unmapped, an environment with hands: Learn desk, Learn hand, Route a lane here
    # (and Route from ▸ and Listen to ▸ after the Learn items)
    rig.router.table.unbind("shape.1.speed")
    _, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert [i for i in items if "/" not in i] == ["Learn desk", "Learn hand ▸",
                                                  "Route from ▸", "Listen to ▸", "Route a lane here…"]
    # each arms with its want
    _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY, click="Learn desk")
    assert (lrn.learning, lrn.want) == ("shape.1.speed", "desk")
    lines, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert _learn_items(items) == ["Cancel learn"]
    assert "click a control on the desk diagram…" in lines   # no adapter: the on-screen desk
    panel.midi = SimpleNamespace(table=rig.router.table)
    lines, _ = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert "turn a knob or press a button on the desk, or click one on the diagram…" in lines
    panel.midi = None
    _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY, click="Cancel learn")
    assert lrn.learning is None and lrn.want is None
    for side in ("left", "right"):
        _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY, click=f"Learn hand/{side}")
        assert (lrn.learning, lrn.want) == ("shape.1.speed", f"hand:{side}")
        lines, _ = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
        assert f"move the {side} hand…" in lines
        lrn.arm(None)
        landed(panel)               # a panel process reads the learn the frame after it moved
    # a bare learn (no want) keeps the old words
    lrn.arm("shape.1.speed")
    landed(panel)                   # a panel process reads the learn the frame after it moved
    assert panel._learn_hint() == "move a hand…"
    lrn.arm(None)
    # not modulatable: a knob may still set it, a hand may not
    # (no page draws such a knob, so a drawn knob stands in, made one)
    monkeypatch.setattr(rig.reg["shape.1.bright"], "modulatable", False)
    rig.reg.serial += 1             # the registry's params moved: a panel describes them again
    _, items = _menu(panel, monkeypatch, "shape.1.bright", SHAPE_BODY)
    assert _learn_items(items) == ["Learn desk"]
    # a file path: nothing to learn (a knob cannot set a path)
    path = _a_file_path(rig, monkeypatch)
    assert rig.reg[path].kind is Kind.TEXT
    lines, items = _menu(panel, monkeypatch, path, "seq")
    assert items == [] and "not modulatable" in lines
    # no tracker: Learn desk only, and Route a lane here
    panel.hands = None
    _, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert [i for i in items if "/" not in i] == ["Learn desk", "Route from ▸",
                                                  "Listen to ▸", "Route a lane here…"]
    # an environment whose axes are one hand's: that side only
    panel.hands = SimpleNamespace(axes=[SimpleNamespace(side="right")])
    landed(panel)
    assert panel._hand_sides() == ["right"]


# ---- each player's controllers ----


class Dev(SimpleNamespace):
    pass


class Regs:
    def __init__(self, *devs):
        self.devs = list(devs)

    def get(self, role):
        return next((d for d in self.devs if d.role == role), None)

    def wants(self):
        return ()

    def __iter__(self):
        return iter(self.devs)


APC = Dev(role="apc40", kind="midi", entry={"profile": "apc40"}, status="connected",
          schemes=("cc", "note", "pitch"), feeds=())
FLX = Dev(role="ddj-flx4", kind="midi", entry={"profile": "generic", "port": "DDJ-FLX4"},
          status="connected", schemes=("cc@ddj-flx4", "note@ddj-flx4", "pitch@ddj-flx4"),
          feeds=())
PAD = Dev(role="xbox", kind="gamepad", entry={"controller": "xbox"}, status="lost",
          schemes=("pad", "hat", "axis"), feeds=("axis",), model=None)


def _answered(client, ask):
    """`ask()` once the reads it makes have come in. The stand-in engine has
    no frame of its own to run, so a panel in its own process has only its
    reads answered: its first asks sent and the engine's answers read."""
    got = ask()
    api = client.api
    for _ in range(SETTLE_FRAMES):
        if not isinstance(api, remote.RemoteSurface) or not any(
                r.first and not r.ahead for r in api.kept.values()):
            break
        api.flush()
        for _ in range(200):
            if not api.asking():
                break
            api.conn.pump(0.005)
        got = ask()
    return got


def _panel(players):
    """A panel whose client reads the players off a stand-in meta controller of one deck."""
    deck = SimpleNamespace(name="one")
    meta = SimpleNamespace(players=players, decks=(deck,), pointers={},
                           deck_for=lambda duty: deck, deck_of_player=lambda n: deck)
    regs = Regs(APC, FLX, PAD)
    api = Surface(deck=SimpleNamespace(meta=meta, devices=regs))
    return SimpleNamespace(devices=regs, meta=meta, _desk_target=lambda a: True, _hand_sides=list,
                           client=PanelClient(api, ClientsDevice(api), lands=True))


def _players_controllers(rig, monkeypatch):
    """Learn > Learn Player n > what that player holds: the FLX4 by its port's name under the
    player it was given to, a pad not connected drawn and not armable, a player who holds nothing
    with no items."""
    ps = Players()
    ps.tell(("apc40", "ddj-flx4", "xbox"), primaries=("apc40", "xbox"))
    ps.hold("ddj-flx4", 2)
    panel = _panel(ps)
    p = rig.reg["instances.1.amplitude"]
    items = {n: _answered(panel.client, lambda n=n: ui.Panel.player_learns(panel, p, p, n))
             for n in (1, 2, 3, 4)}
    assert len(items[1]) == 2 and items[1][0] == ("APC40", "@apc40")
    assert items[1][1][1] is None and items[1][1][0].endswith("not connected")
    assert items[2] == [("DDJ-FLX4", "@ddj-flx4")]      # its role is its name: said once
    assert items[3] == [] and items[4] == []


LEARNS = {"desk_and_hand": _learn_desk_and_hand, "players_controllers": _players_controllers}


@pytest.mark.parametrize("case", LEARNS)
def test_learn_items_are_offered_only_where_they_can_act(
        case, midi_rig, tmp_path, monkeypatch):  # noqa: F811
    if case == "players_controllers":
        LEARNS[case](midi_rig, monkeypatch)
    else:
        with build_rig(tmp_path) as r:
            LEARNS[case](r, monkeypatch)


# ---- Unbind ----


def _lists_and_unbinds_with_no_midi_adapter(rig, monkeypatch):
    """The menu reads the table, never the adapter. With `panel.midi` None each desk row and each
    route on the param has its line under the param's id, and one Unbind removes what the lines
    list: a plain item with one kind bound, a submenu (desk / route / both) with both."""
    panel, table = rig.panel, rig.router.table
    lrn = _learn_over(rig)
    assert panel.midi is None

    def desk(pid):
        return [b for b in table.desk() if b.target == pid]

    # Brightness: a knob and two step buttons, no route -> a plain Unbind
    assert len(desk("shape.1.bright")) == 3 and not table.routes_to("shape.1.bright")
    lines, items = _menu(panel, monkeypatch, "shape.1.bright", SHAPE_BODY)
    assert lines[0] == "shape.1.bright"
    assert len(lines[1:]) == 3 and all(lines[1:])                # one line per desk row
    assert "Unbind" in items and not any("▸" in i and "Unbind" in i for i in items)
    assert not any(i.startswith("Unbind hand") for i in items)
    # Speed: its knob, a hand route and (disabled) an LFO route -> a submenu
    table.add(Binding("hand:8", "shape.1.speed", "position"))
    table.add(Binding("lfo:0", "shape.1.speed", "push", 0.5, enabled=False))
    rig.router.labels["hand"] = ["L x", "L depth", "L height", "L pitch", "L roll", "L yaw",
                                 "R x", "R depth", "R height"]
    assert len(desk("shape.1.speed")) == 1 and len(table.routes_to("shape.1.speed")) == 2
    lines, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert lines[0] == "shape.1.speed" and len(lines[1:]) == 3      # the desk row, two routes
    assert "R height" in lines[2] and lines[3].endswith("(off)")
    assert not any(s.startswith("performed by") for s in lines)
    unbind = [i for i in items if i.startswith("Unbind")]
    assert len(unbind) == 4 and unbind[0] == "Unbind ▸" and unbind[3] == "Unbind/both"
    assert unbind[1].startswith("Unbind/desk") and unbind[2].startswith("Unbind/route")
    # by kind, from the submenu
    _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY, click=unbind[1])
    assert not desk("shape.1.speed")
    assert len(table.routes_to("shape.1.speed")) == 2 and "shape.1.speed" in lrn.last
    lines, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert len(lines[1:]) == 2                                   # the two routes
    assert "Unbind" in items and "Unbind ▸" not in items       # routes only now: plain
    _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY, click="Unbind")
    assert not table.routes_to("shape.1.speed")
    lines, items = _menu(panel, monkeypatch, "shape.1.speed", SHAPE_BODY)
    assert lines == ["shape.1.speed"] and not any(i.startswith("Unbind") for i in items)
    # both at once
    table.add(Binding("lfo:1", "shape.1.bright", "push", 0.2))
    others = [b.to_json() for b in table.bindings
              if b.target == "shape.1.bright" and not (b.is_midi or b.op == "push")]
    # the menu's rows, last read when it was last open: a panel process reads them afresh
    # the frame after the menu opens again
    _menu(panel, monkeypatch, "shape.1.bright", SHAPE_BODY)
    _menu(panel, monkeypatch, "shape.1.bright", SHAPE_BODY, click="Unbind/both")
    assert not [b for b in table.bindings if b.target == "shape.1.bright" and (b.is_midi or b.op == "push")]
    assert [b.to_json() for b in table.bindings if b.target == "shape.1.bright"] == others
    assert "shape.1.bright" in lrn.last
    # a panel with no learn object: the lines, and no Unbind
    table.bindings.append(Binding("cc:0:48", "shape.1.bright", "abs", layer="preset"))
    deck_of(panel).learn = None
    lines, items = _menu(panel, monkeypatch, "shape.1.bright", SHAPE_BODY)
    assert lines[0] == "shape.1.bright" and len(lines[1:]) >= len(desk("shape.1.bright"))
    assert not any(i.startswith("Unbind") for i in items)


def _no_unbind_on_a_meta_only_param(rig, monkeypatch):
    """A fader's param is the meta controller's: its row's line reads "invariant", dim, and there
    is no Unbind item, none that could only refuse. A route on it brings a plain Unbind for the
    route alone."""
    panel, table = rig.panel, rig.router.table
    _learn_over(rig)
    lines, items = _menu(panel, monkeypatch, "output.dim", "output")
    assert "SM (MASTER fader) · invariant" in lines
    assert not any(i.startswith("Unbind") for i in items)
    meta_rows = [b.to_json() for b in table.midi() if b.layer != "preset"]
    # (no door lets this row in: one a hot reload left in the table)
    table.bindings.append(Binding("lfo:0", "output.dim", "push", 0.1))
    lines, items = _menu(panel, monkeypatch, "output.dim", "output", click="Unbind")
    assert "Unbind" in items and "Unbind ▸" not in items
    assert not table.routes_to("output.dim")
    assert [b.to_json() for b in table.midi() if b.layer != "preset"] == meta_rows


UNBINDS = {"no_midi_adapter": _lists_and_unbinds_with_no_midi_adapter,
           "meta_only": _no_unbind_on_a_meta_only_param}


@pytest.mark.parametrize("case", UNBINDS)
def test_unbind_removes_exactly_what_is_bound(case, tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        UNBINDS[case](r, monkeypatch)


# ---- Route a lane here ----


def _with_router(rig, tmp_path):
    table = Bindings.factory(path=routing.bindings_path(tmp_path))
    table.set_routes(legacy6_routes())     # a house preset's performer rows
    rig.router = rig.deck.router = Router(rig.reg, table)
    return rig.router


def _lands_at_lane_depth(rig, monkeypatch, tmp_path):
    """"Route a lane here..." (`add_route` with no depth) is a push at `learn.LANE_DEPTH`, the
    depth a lane lands at from a GRAPH cable too (`learn.row_for`), not a hand-written 0.5."""
    panel, reg = rig.panel, rig.reg
    router = _with_router(rig, tmp_path)
    frame(panel, "routing")
    reg["band.select"].set(2)
    assert answered(panel, ui_routing.add_route(panel, "shape.1.bright"))["source"] == "lane@analyzer:2"
    b = router.table.owner("shape.1.bright")
    assert (b.source, b.op, b.value, b.rest) == ("lane@analyzer:2", "push", LANE_DEPTH, None)
    cable = learn.row_for("lane@analyzer:2", reg["shape.1.bright"])
    assert (cable.op, cable.value) == (b.op, b.value)


def _says_why_on_a_meta_param(rig, monkeypatch, tmp_path):
    panel, reg = rig.panel, rig.reg
    seen, items = [], []
    monkeypatch.setattr(ui_routing.imgui, "text_disabled", seen.append)
    monkeypatch.setattr(ui_routing.imgui, "menu_item_simple",
                        lambda label, *a, **k: items.append(label) or False)
    client = ui_client.of(panel)
    for pid in ("band.analyzer.gain", "shape.1.bright"):    # the menu's read, its answer in
        heard(client, lambda pid=pid: client.params("any", ids=[pid]))
    ui_routing.ctx_item(panel, reg["band.analyzer.gain"])
    assert seen == [ui_routing.META_LINE] and items == []
    seen.clear()
    ui_routing.ctx_item(panel, reg["shape.1.bright"])
    assert seen == [] and items == ["Route a lane here…"]


LANES = {"lane_depth": _lands_at_lane_depth, "meta_param": _says_why_on_a_meta_param}


@pytest.mark.parametrize("case", LANES)
def test_route_a_lane_here_lands_a_lane_push_and_is_withheld_on_a_meta_param(
        case, tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        LANES[case](r, monkeypatch, tmp_path)
