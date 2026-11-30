"""The right-click menu of a param: its id, what modulates it, the Learn items offered only where
they can act, Unbind of what is bound, and Route a lane here."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.midi import rig as midi_rig  # noqa: F401
from support.ui_shell import _click, _learn_over, build_rig, frame, page_frame

from hyperspace import learn, routing, ui, ui_routing
from hyperspace.app import CONTROL_SIZE
from hyperspace.learn import LANE_DEPTH
from hyperspace.params import PLANES, Kind
from hyperspace.players import Players
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.ui import Panel
from panel._1 import camera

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


# the VIEW page's field row
FIELD_ROW = ("view.inst_layout", "view.inst_motion", "view.inst_amp", "view.inst_rate")
ROT_RATES = tuple(f"rot.rate.{name}" for name in PLANES)


def _camera_slider_and_label(rig_, monkeypatch):
    """On the slider and on its label."""
    r, d = rig_
    shown: list[str] = []
    real = r.panel._ctx_learn_block
    r.panel._ctx_learn_block = lambda a, p, m: (shown.append(a.id), real(a, p, m))[1]
    d.run(d.click("camera.yaw", button=1), d.wait(2))
    assert "camera.yaw" in shown
    d.run(d.key(imgui.Key.escape), d.park(), d.wait(2))
    shown.clear()
    x0, y0, _x1, _ = d.rect("camera.pitch")
    d.run(d.click((x0 + 8, y0 - 10), button=1), d.wait(2))   # its header, above the slider
    assert "camera.pitch" in shown


def _a_rows_label(rig, monkeypatch):
    """A right-click on a row's label — the dummy `_row` and
    `half` draw, the label line of a `_fader` — opens the menu the widget
    beside it draws: `open_popup_on_item_click` with the id `_ctx` uses,
    in the same id scope. Real mouse events over the real Panel: the popup
    that opens is the param's own, with its items, and nothing moved."""
    panel, reg = rig.panel, rig.reg
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)   # the desk clear of the panel
    _learn_over(rig)
    labels: dict[str, tuple] = {}
    real = Panel._ctx_label

    def ctx_label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", ctx_label)
    opened, items = _popups(monkeypatch)
    for page, pid in (("camera", "camera.zoom"),      # a `_row`
                      ("view", "view.bright"),        # a `_fader`
                      ("audio", "master.gain"),       # a fader with no desk row, the panel's
                      ("lfo", "tempo.bpm")):          # a `half`, in a table cell
        labels.clear()
        page_frame(panel, page)
        page_frame(panel)
        assert pid in labels, f"{pid}: no label on {page}"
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
    """The controls the field row holds (the layout, motion, amp and rate) and the six plane
    rates each open their own binding menu on a right-click, and the right-click sets nothing.
    The window is taller than the control size: on the kit VIEW is longer than one screen, and
    a control scrolled out of view takes no click."""
    imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], 1600)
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

    rig.reg["view.instances"].set(7)
    rig.reg["view.inst_layout"].set(1)
    rig.reg["view.inst_motion"].set(1)
    for _ in range(3):
        page_frame(rig.panel, "view")

    io = imgui.get_io()
    io.config_flags |= imgui.ConfigFlags_.nav_enable_keyboard      # Escape closes a menu
    for pid in FIELD_ROW + ROT_RATES:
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
    assert rig.view.instances == 7 and rig.view.inst_layout == 1 and rig.view.inst_motion == 1


def _every_meter(rig, monkeypatch):
    """One `_ctx` per meter, each
    under its own key, so no two popups on the page share an id (the band
    combo's is the bare one). A real right-click on the fourth meter opens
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
    frame(panel, "analyzer")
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
    "camera_slider_and_label": _camera_slider_and_label,
    "row_label": _a_rows_label,
    "field_row_and_rate_cells": _the_field_row_and_the_rate_cells,
    "meters": _every_meter,
}


@pytest.mark.parametrize("case", CLICKS)
def test_right_clicking_a_widget_or_its_label_opens_that_params_own_menu(
        case, tmp_path, monkeypatch):
    if case == "camera_slider_and_label":
        with camera(tmp_path, monkeypatch) as rig_:
            CLICKS[case](rig_, monkeypatch)
    else:
        with build_rig(tmp_path) as r:
            CLICKS[case](r, monkeypatch)


# ---- Learn ----


def _a_file_path(rig, monkeypatch) -> str:
    """A file-path param (Kind.TEXT) drawn on the media page by the
    panel's own widget (`Panel._path`); no page draws a TEXT param of its
    own, and the widget's contract holds. Returns its id."""
    view, pid = rig.view, "view.test_file"
    view.test_file = ""
    rig.reg.text(pid, "Test file", lambda: view.test_file,
                 lambda v: setattr(view, "test_file", v), group="view")
    monkeypatch.setattr(type(rig.panel), "_page_media", lambda self, dt: self._path(pid))
    return pid


def menu(panel, monkeypatch, pid: str, page: str, click: str | None = None
         ) -> tuple[list[str], list[str]]:
    """One frame of `page` with the context menu of `pid` open: (the lines
    of text it draws, its clickable items). A submenu is listed as
    "Unbind ▸" and its items as "Unbind/both"; every submenu is opened.
    `click` names the one item that reports a click. Nothing here has a
    mouse: the popup's `begin` is answered for it, so its contents draw
    into the page's own window."""
    lines: list[str] = []
    items: list[str] = []
    st = {"open": False, "path": []}
    real = {n: getattr(imgui, n) for n in (
        "begin_popup_context_item", "end_popup", "menu_item_simple", "begin_menu", "end_menu",
        "text", "text_disabled", "text_colored")}

    def begin_ctx(str_id=None, *a, **k):
        if str_id == f"##ctx.{pid}" and not st["open"]:
            st["open"] = True
            return True
        return False

    def end_popup():
        if st["open"]:
            st["open"] = False
        else:
            real["end_popup"]()

    def item(label, *a, **k):
        if not st["open"]:
            return real["menu_item_simple"](label, *a, **k)
        name = "/".join([*st["path"], label])
        items.append(name)
        return name == click

    def begin_menu(label, *a, **k):
        if not st["open"]:
            return real["begin_menu"](label, *a, **k)
        items.append("/".join([*st["path"], label]) + " ▸")
        st["path"].append(label)
        return True

    def end_menu():
        if st["open"]:
            st["path"].pop()
        else:
            real["end_menu"]()

    def text(name):
        def draw(*a):
            if st["open"]:
                lines.append(a[-1])
            return real[name](*a)
        return draw

    with monkeypatch.context() as m:
        m.setattr(imgui, "begin_popup_context_item", begin_ctx)
        m.setattr(imgui, "end_popup", end_popup)
        m.setattr(imgui, "menu_item_simple", item)
        m.setattr(imgui, "begin_menu", begin_menu)
        m.setattr(imgui, "end_menu", end_menu)
        for name in ("text", "text_disabled", "text_colored"):
            m.setattr(imgui, name, text(name))
        frame(panel, page)
    return lines, items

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
    _, items = menu(panel, monkeypatch, "view.speed", "view")
    assert _learn_items(items) == ["Learn desk", "Learn hand ▸", "Learn hand/left",
                                   "Learn hand/right"]
    assert "Learn" not in items
    # unmapped, a rig with hands: Learn desk, Learn hand, Route a lane here
    # (and Route from ▸ after the Learn items)
    rig.router.table.unbind("view.speed")
    _, items = menu(panel, monkeypatch, "view.speed", "view")
    assert [i for i in items if "/" not in i] == ["Learn desk", "Learn hand ▸",
                                                  "Route from ▸", "Route a lane here…"]
    # each arms with its want
    menu(panel, monkeypatch, "view.speed", "view", click="Learn desk")
    assert (lrn.learning, lrn.want) == ("view.speed", "desk")
    lines, items = menu(panel, monkeypatch, "view.speed", "view")
    assert _learn_items(items) == ["Cancel learn"]
    assert "click a control on the desk diagram…" in lines   # no adapter: the on-screen desk
    panel.midi = SimpleNamespace(table=rig.router.table)
    lines, _ = menu(panel, monkeypatch, "view.speed", "view")
    assert "turn a knob or press a button on the desk, or click one on the diagram…" in lines
    panel.midi = None
    menu(panel, monkeypatch, "view.speed", "view", click="Cancel learn")
    assert lrn.learning is None and lrn.want is None
    for side in ("left", "right"):
        menu(panel, monkeypatch, "view.speed", "view", click=f"Learn hand/{side}")
        assert (lrn.learning, lrn.want) == ("view.speed", f"hand:{side}")
        lines, _ = menu(panel, monkeypatch, "view.speed", "view")
        assert f"move the {side} hand…" in lines
        lrn.arm(None)
    # a bare learn (no want) keeps the old words
    lrn.arm("view.speed")
    assert panel._learn_hint() == "move a hand…"
    lrn.arm(None)
    # not modulatable: a knob may still set it, a hand may not
    # (no page draws such a knob, so a drawn knob stands in, made one)
    monkeypatch.setattr(rig.reg["view.bright"], "modulatable", False)
    _, items = menu(panel, monkeypatch, "view.bright", "view")
    assert _learn_items(items) == ["Learn desk"]
    # a file path: nothing to learn (a knob cannot set a path)
    path = _a_file_path(rig, monkeypatch)
    assert rig.reg[path].kind is Kind.TEXT
    lines, items = menu(panel, monkeypatch, path, "media")
    assert items == [] and "not modulatable" in lines
    # no tracker: Learn desk only, and Route a lane here
    panel.hands = None
    _, items = menu(panel, monkeypatch, "view.speed", "view")
    assert [i for i in items if "/" not in i] == ["Learn desk", "Route from ▸",
                                                  "Route a lane here…"]
    # a rig whose axes are one hand's: that side only
    panel.hands = SimpleNamespace(axes=[SimpleNamespace(side="right")])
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


def _panel(players):
    return SimpleNamespace(devices=Regs(APC, FLX, PAD), meta=SimpleNamespace(players=players),
                           _desk_target=lambda a: True, _hand_sides=list)


def _players_controllers(rig, monkeypatch):
    """Learn > Learn Player n > what that player holds: the FLX4 by its port's name under the
    player it was given to, a pad not connected drawn and not armable, a player who holds nothing
    with no items."""
    ps = Players()
    ps.tell(("apc40", "ddj-flx4", "xbox"), primaries=("apc40", "xbox"))
    ps.hold("ddj-flx4", 2)
    panel = _panel(ps)
    p = rig.reg["view.inst_amp"]
    items = {n: ui.Panel.player_learns(panel, p, p, n) for n in (1, 2, 3, 4)}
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
    assert len(desk("view.bright")) == 3 and not table.routes_to("view.bright")
    lines, items = menu(panel, monkeypatch, "view.bright", "view")
    assert lines[0] == "view.bright"
    assert len(lines[1:]) == 3 and all(lines[1:])                # one line per desk row
    assert "Unbind" in items and not any("▸" in i and "Unbind" in i for i in items)
    assert not any(i.startswith("Unbind hand") for i in items)
    # Speed: its knob, a hand route and (disabled) an LFO route -> a submenu
    table.add(Binding("hand:8", "view.speed", "position"))
    table.add(Binding("lfo:0", "view.speed", "push", 0.5, enabled=False))
    rig.router.labels["hand"] = ["L x", "L depth", "L height", "L pitch", "L roll", "L yaw",
                                 "R x", "R depth", "R height"]
    assert len(desk("view.speed")) == 1 and len(table.routes_to("view.speed")) == 2
    lines, items = menu(panel, monkeypatch, "view.speed", "view")
    assert lines[0] == "view.speed" and len(lines[1:]) == 3      # the desk row, two routes
    assert "R height" in lines[2] and lines[3].endswith("(off)")
    assert not any(s.startswith("performed by") for s in lines)
    unbind = [i for i in items if i.startswith("Unbind")]
    assert len(unbind) == 4 and unbind[0] == "Unbind ▸" and unbind[3] == "Unbind/both"
    assert unbind[1].startswith("Unbind/desk") and unbind[2].startswith("Unbind/route")
    # by kind, from the submenu
    menu(panel, monkeypatch, "view.speed", "view", click=unbind[1])
    assert not desk("view.speed")
    assert len(table.routes_to("view.speed")) == 2 and "view.speed" in lrn.last
    lines, items = menu(panel, monkeypatch, "view.speed", "view")
    assert len(lines[1:]) == 2                                   # the two routes
    assert "Unbind" in items and "Unbind ▸" not in items       # routes only now: plain
    menu(panel, monkeypatch, "view.speed", "view", click="Unbind")
    assert not table.routes_to("view.speed")
    lines, items = menu(panel, monkeypatch, "view.speed", "view")
    assert lines == ["view.speed"] and not any(i.startswith("Unbind") for i in items)
    # both at once
    table.add(Binding("lfo:1", "view.bright", "push", 0.2))
    others = [b.to_json() for b in table.bindings
              if b.target == "view.bright" and not (b.is_midi or b.op == "push")]
    menu(panel, monkeypatch, "view.bright", "view", click="Unbind/both")
    assert not [b for b in table.bindings if b.target == "view.bright" and (b.is_midi or b.op == "push")]
    assert [b.to_json() for b in table.bindings if b.target == "view.bright"] == others
    assert "view.bright" in lrn.last
    # a panel with no learn object: the lines, and no Unbind
    table.bindings.append(Binding("cc:0:48", "view.bright", "abs", layer="preset"))
    panel.learn = None
    lines, items = menu(panel, monkeypatch, "view.bright", "view")
    assert lines[0] == "view.bright" and len(lines[1:]) >= len(desk("view.bright"))
    assert not any(i.startswith("Unbind") for i in items)


def _no_unbind_on_a_meta_only_param(rig, monkeypatch):
    """A fader's param is the meta controller's: its row's line reads "invariant", dim, and there
    is no Unbind item, none that could only refuse. A route on it brings a plain Unbind for the
    route alone."""
    panel, table = rig.panel, rig.router.table
    _learn_over(rig)
    lines, items = menu(panel, monkeypatch, "output.dim", "output")
    assert "SM (MASTER fader) · invariant" in lines
    assert not any(i.startswith("Unbind") for i in items)
    meta_rows = [b.to_json() for b in table.midi() if b.layer != "preset"]
    # (no door lets this row in: one a hot reload left in the table)
    table.bindings.append(Binding("lfo:0", "output.dim", "push", 0.1))
    lines, items = menu(panel, monkeypatch, "output.dim", "output", click="Unbind")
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
    table.set_routes(routing.legacy6_routes())     # a house preset's performer rows
    rig.panel.router = Router(rig.reg, table)
    return rig.panel.router


def _lands_at_lane_depth(rig, monkeypatch, tmp_path):
    """"Route a lane here..." (`add_route` with no depth) is a push at `learn.LANE_DEPTH`, the
    depth a lane lands at from a GRAPH cable too (`learn.row_for`), not a hand-written 0.5."""
    panel, reg = rig.panel, rig.reg
    router = _with_router(rig, tmp_path)
    frame(panel, "routing")
    reg["band.select"].set(2)
    b = ui_routing.add_route(panel, "view.bright")
    assert (b.source, b.op, b.value, b.rest) == ("lane:2", "push", LANE_DEPTH, None)
    assert router.table.owner("view.bright") is b
    cable = learn.row_for("lane:2", reg["view.bright"])
    assert (cable.op, cable.value) == (b.op, b.value)


def _says_why_on_a_meta_param(rig, monkeypatch, tmp_path):
    panel, reg = rig.panel, rig.reg
    seen, items = [], []
    monkeypatch.setattr(ui_routing.imgui, "text_disabled", seen.append)
    monkeypatch.setattr(ui_routing.imgui, "menu_item_simple",
                        lambda label, *a, **k: items.append(label) or False)
    ui_routing.ctx_item(panel, reg["master.gain"])
    assert seen == [ui_routing.META_LINE] and items == []
    seen.clear()
    ui_routing.ctx_item(panel, reg["view.bright"])
    assert seen == [] and items == ["Route a lane here…"]


LANES = {"lane_depth": _lands_at_lane_depth, "meta_param": _says_why_on_a_meta_param}


@pytest.mark.parametrize("case", LANES)
def test_route_a_lane_here_lands_a_lane_push_and_is_withheld_on_a_meta_param(
        case, tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        LANES[case](r, monkeypatch, tmp_path)
