# ruff: noqa: F811 -- `rig` is the headless panel fixture, taken as each test's argument
"""Picking a desk control on screen and mapping it onto a param: click a control on the desk, then
a param's widget or its label, and the control is mapped onto that param through the knob learn's
road; while picked every page but ROUTING is dimmed, a param no desk control can go on is no
target, and the pick lets go after PICK_S or a click on its status line."""

from __future__ import annotations

import math

import pytest
from imgui_bundle import imgui
from support.routing import legacy6_routes
from support.ui_desk import _control
from support.ui_shell import SHAPE_BODY, _click, _learn_over, deck_of, frame, rig  # noqa: F401
from support.wire import heard

from hyperspace import apc40, routing, ui, ui_client, ui_desk, ui_pane, ui_routing
from hyperspace.app import CONTROL_SIZE
from hyperspace.learn import Learn
from hyperspace.surface import desks
from hyperspace.ui import PAGE_KEYS, Panel

# the sections `ui.page` focuses with a `_page_<key>` body of their own (GRAPH is always drawn;
# a retired slot shows the selection)
DRAWN = [k for k in PAGE_KEYS if k in ui_pane.KEYS]


def _desk_click(panel, c: apc40.Control) -> None:
    """A click on desk control `c`, the mouse over it first: the hover reads
    what a click would do (`ui_desk._hover`), so the click finds it read."""
    heard(ui_client.of(panel), lambda: ui_desk._control(panel, c.source))
    ui_desk.click(panel, c)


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


def _pushes(monkeypatch) -> list[str]:
    """The undo steps pushed (the rig has no Undo installed: count the calls)."""
    from hyperspace import undo

    out: list[str] = []
    real = undo.push
    monkeypatch.setattr(undo, "push", lambda label, *a, **k: (out.append(label),
                                                              real(label, *a, **k))[1])
    return out


def _widgets(monkeypatch) -> dict[str, tuple]:
    """Where each param's widget was last drawn: {id: its item rect}, read
    as `Panel._ctx` is called on it."""
    rects: dict[str, tuple] = {}
    real = Panel._ctx

    def ctx(self, a, key="", extra=None):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        rects[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real(self, a, key, extra)
    monkeypatch.setattr(Panel, "_ctx", ctx)
    return rects


def _a_click_on_a_param(rig, monkeypatch):
    """With real mouse events over the real Panel: click D3 on the desk, then click a param's
    widget on the dimmed page: the control is on that param (the row the knob learn makes, one
    undo step, the old knob named), the widget did not move, the page is bright again. A file
    path is no target. The click that picks a control on the big desk, which brings the panel
    back under the mouse, maps nothing."""
    from hyperspace import ui_desk, undo

    panel, table, reg = rig.panel, rig.router.table, rig.reg
    # (tall: every control of a focused section in view, none to scroll to)
    imgui.get_io().display_size = imgui.ImVec2(CONTROL_SIZE[0], 2400)
    lrn = _learn_over(rig)
    pushes: list[str] = []
    push = undo.push
    monkeypatch.setattr(undo, "push", lambda label, *a, **k: (pushes.append(label),
                                                              push(label, *a, **k))[1])
    rects = _widgets(monkeypatch)
    labels: dict[str, tuple] = {}
    ctx_label = Panel._ctx_label

    def label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return ctx_label(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", label)
    d3 = _control("D3")
    for _ in range(3):
        frame(panel, SHAPE_BODY)
    assert [b.source for b in table.desk() if b.target == "shape.1.speed" and b.kind == "cc"] \
        == ["cc:0:49"]
    _click(panel, ui_desk.rect(panel, d3))
    assert lrn.control == d3.source and ui_desk.picking(panel) is d3
    speed, bright = reg["shape.1.speed"].base, reg["shape.1.bright"].base
    # a click on the dimmed page that is on no param's widget or label
    # (Speed's readout, the line under its label): nothing
    x, _, _, y = labels["shape.1.speed"]
    _click(panel, (x, y + 4, x + 8, y + 8))
    assert lrn.control == d3.source and pushes == []
    _click(panel, rects["shape.1.speed"])
    assert lrn.control is None and ui_desk.picking(panel) is None
    assert [b.source for b in table.desk() if b.target == "shape.1.speed" and b.kind == "cc"] \
        == [d3.source]
    assert lrn.last == "learned shape.1.speed ← D3 (device knob 3) (into the patch); K2 let go"
    assert pushes == ["learn shape.1.speed"]
    assert (reg["shape.1.speed"].base, reg["shape.1.bright"].base) == (speed, bright)   # nothing moved
    # bright again: a click on a fader now moves it
    was = reg["shape.1.depth4"].base
    _click(panel, rects["shape.1.depth4"])
    assert reg["shape.1.depth4"].base != was and pushes == ["learn shape.1.speed"]
    # a row's label is the param's too: a click on the word maps
    lrn.pick(_control("D8").source)
    frame(panel)
    depth = reg["shape.1.depth4"].base
    _click(panel, labels["shape.1.depth4"])
    assert lrn.control is None and reg["shape.1.depth4"].base == depth
    assert any(b.source == "cc:*:23" and b.target == "shape.1.depth4" for b in table.desk())
    # a combo and a check are targets too; a file path is not
    for page, pid in ((SHAPE_BODY, "shape.1.form"), (SHAPE_BODY, "shape.1.rotate")):
        frame(panel, page)
        frame(panel)
        assert pid in rects, pid
        lrn.pick(_control("D4").source)
        frame(panel)
        before = reg[pid].base
        _click(panel, rects[pid])
        assert lrn.control is None and reg[pid].base == before, pid
        assert any(b.source == "cc:*:19" and b.target == pid for b in table.desk()), pid
    path = _a_file_path(rig, monkeypatch)
    frame(panel, "seq")
    frame(panel)
    lrn.pick(_control("D5").source)
    frame(panel)
    n = len(pushes)
    _click(panel, rects[path])
    assert lrn.control == "cc:*:20" and len(pushes) == n
    ui_desk.let_go(panel)
    # the big desk: the click that picks brings the panel back under the
    # mouse — that click is the desk's, and maps nothing
    panel.open = False
    for _ in range(3):
        frame(panel, SHAPE_BODY)
    assert ui_desk._state(panel)["unit"][0] >= ui_desk.LABEL_UNIT
    target = next(c for c in apc40.LAYOUT if c.kind == "knob" and c.glyph.startswith("K")
                  and ui_desk.rect(panel, c)[0] > rects["shape.1.depth4"][0])
    desk = [b.to_json() for b in table.desk()]
    values = reg.snapshot()
    spot = ui_desk.rect(panel, target)
    _click(panel, spot)
    assert panel.open and lrn.control == target.source
    assert [b.to_json() for b in table.desk()] == desk and len(pushes) == n
    # …and nor does a second click at the same spot (a double click, or
    # "click it again to let go" on a desk that is no longer there): the
    # page is dimmed, so it moves nothing either
    assert ui_desk.picking(panel) is target and not ui_desk.armed(panel)
    _click(panel, spot)
    _click(panel, spot)
    assert lrn.control == target.source and reg.snapshot() == values
    assert [b.to_json() for b in table.desk()] == desk and len(pushes) == n
    # the pane's tabs stay live under a pick, and that spot is over them: the
    # clicks moved the view, so the section is brought back for the param
    frame(panel, SHAPE_BODY)
    frame(panel)
    # once the mouse has left that spot a click on a param maps as ever
    _click(panel, rects["shape.1.bright"])
    assert lrn.control is None and len(pushes) == n + 1
    assert any(b.source == target.source and b.target == "shape.1.bright" for b in table.desk())


def _a_click_completes_an_armed_desk_learn(rig, monkeypatch):
    """"Learn desk" armed, a click on D5: the row `learn_control` makes, one undo step, nothing
    picked, with no MIDI adapter anywhere. Armed for a hand: the click does nothing and the
    learn still waits. A click on an invariant control, or with the global layer up, is refused
    in the knob learn's words and the learn stays armed."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    assert panel.midi is None
    pushes = _pushes(monkeypatch)
    d5, s3 = _control("D5"), _control("SM")       # MASTER: S1-S8 are layered
    for _ in range(3):
        frame(panel, SHAPE_BODY)
    lrn.arm("shape.1.depth4", "desk")
    _click(panel, ui_desk.rect(panel, d5))
    (row,) = [b for b in table.desk() if b.target == "shape.1.depth4" and b.kind == "cc"]
    assert (row.source, row.op, row.layer, row.feedback) == (d5.source, "abs", "preset", "ring")
    assert lrn.learning is None and lrn.control is None
    assert lrn.last.startswith("learned shape.1.depth4 ← D5 (device knob 5) (into the patch)")
    assert pushes == ["learn shape.1.depth4"]
    shown = ui_desk.lit_cached(panel)["D5"]                  # the desk shows it on that frame
    assert (shown.source, shown.target) == (row.source, row.target)
    # a hand learn: the desk's click is not what it waits for
    rows = [b.to_json() for b in table.bindings]
    lrn.arm("shape.1.speed", "hand:left")
    _click(panel, ui_desk.rect(panel, d5))
    assert (lrn.learning, lrn.want, lrn.control) == ("shape.1.speed", "hand:left", None)
    assert [b.to_json() for b in table.bindings] == rows and len(pushes) == 1
    # the refusals are the knob learn's, and leave it armed
    lrn.arm("shape.1.speed", "desk")
    _click(panel, ui_desk.rect(panel, s3))
    assert lrn.refused and lrn.last == "SM (MASTER fader) is invariant (the meta controller's) — not learned"
    assert lrn.learning == "shape.1.speed" and lrn.control is None
    table.set_layer("global")
    frame(panel)
    _click(panel, ui_desk.rect(panel, d5))
    assert lrn.refused and "is on the global layer (the meta controller's)" in lrn.last
    assert lrn.learning == "shape.1.speed"
    assert [b.to_json() for b in table.bindings] == rows and len(pushes) == 1
    table.set_layer("preset")
    frame(panel)
    _click(panel, ui_desk.rect(panel, _control("D6")))
    assert lrn.learning is None and len(pushes) == 2
    assert any(b.source == "cc:*:21" and b.target == "shape.1.speed" for b in table.desk())


MAPS = {"click_on_a_param": _a_click_on_a_param, "armed_desk_learn": _a_click_completes_an_armed_desk_learn}


@pytest.mark.slow
@pytest.mark.parametrize("case", MAPS)
def test_a_picked_desk_control_maps_onto_the_param_clicked_next(case, rig, monkeypatch):
    MAPS[case](rig, monkeypatch)


# ---- a pick lets go ----


def _a_pick_lets_go_by_itself(rig, monkeypatch):
    """`ui_desk.PICK_S` seconds with no click anywhere in the window and a picked control lets go
    by itself. A click starts the count again; the status line counts the seconds down; it runs with
    the desk hidden too."""
    panel = rig.panel
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    assert ui_desk.PICK_S == 20.0
    clock = [5000.0]
    monkeypatch.setattr(ui_desk.time, "monotonic", lambda: clock[0])
    d3 = _control("D3")
    for _ in range(3):
        frame(panel, SHAPE_BODY)
    _click(panel, ui_desk.rect(panel, d3))
    assert lrn.control == d3.source
    line, can_map = ui_desk.status_line(panel)
    assert can_map and d3.glyph in line and f"({ui_desk.PICK_S:.0f} s)" in line
    clock[0] += 12.4
    frame(panel)
    assert lrn.control == d3.source and ui_desk.picking(panel) is d3
    line, _ = ui_desk.status_line(panel)
    assert f"({math.ceil(ui_desk.PICK_S - 12.4)} s)" in line
    _click(panel, (2, 2, 4, 4))                              # a click anywhere: the count restarts
    assert f"({ui_desk.PICK_S:.0f} s)" in ui_desk.status_line(panel)[0]
    clock[0] += ui_desk.PICK_S - 0.5
    frame(panel)
    assert lrn.control == d3.source
    clock[0] += 0.6                                          # 20 s with no click
    frame(panel)
    frame(panel)                                             # (the let-go lands a frame later)
    assert lrn.control is None and ui_desk.picking(panel) is None
    assert d3.glyph in lrn.last and not lrn.refused
    assert ui_desk.status_line(panel) is None
    # the desk hidden: a pick made before still lets go
    lrn.pick(d3.source)
    panel.desk = False
    frame(panel)                                             # the tick meets it: the count starts
    assert ui_desk.picking(panel) is d3
    clock[0] += ui_desk.PICK_S + 0.1
    frame(panel)
    frame(panel)
    assert lrn.control is None
    # an invariant pick (framed, dimming nothing) lets go the same way
    panel.desk = True
    sm = _control("SM")
    lrn.pick(sm.source)
    frame(panel)
    assert ui_desk.picking(panel) is None and ui_desk.picked(panel) is not None
    does = ui_desk.text(rig.reg, ui_desk.lit_cached(panel)["SM"])
    line, can_map = ui_desk.status_line(panel)
    assert not can_map and sm.glyph in line and does in line
    assert f"({ui_desk.PICK_S:.0f} s)" in line
    clock[0] += ui_desk.PICK_S + 0.1
    frame(panel)
    frame(panel)
    assert lrn.control is None


def _the_status_line_shows_the_pick_on_every_page(rig, monkeypatch):
    """The status line's slot reads what is picked and the seconds left on every page; the desk's
    header says it too; a real click on the status line lets go. An invariant pick reads
    why."""
    panel = rig.panel
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    clock = [3000.0]
    monkeypatch.setattr(ui.time, "monotonic", lambda: clock[0])
    shown: list[tuple[int, tuple[str, tuple, tuple]]] = []
    colored = imgui.text_colored

    def text_colored(col, s):
        out = colored(col, s)
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        shown.append((imgui.get_frame_count(), (s, (round(col.x, 3), round(col.y, 3), round(col.z, 3)),
                                                (lo.x, lo.y, hi.x, hi.y))))
        return out
    monkeypatch.setattr(imgui, "text_colored", text_colored)

    def lines(page=None) -> list[tuple[str, tuple, tuple]]:
        """What the frame drawn last shows, once its reads are in."""
        frame(panel, page)      # (the top bar is drawn before the section shown)
        shown.clear()
        frame(panel)
        last = max((n for n, _ in shown), default=0)
        return [x for n, x in shown if n == last]

    def status(page=None):
        return [x for x in lines(page) if x[0].startswith("·  ")]
    d3, sm = _control("D3"), _control("SM")
    assert status("seq") == []
    lrn.pick(d3.source)
    said_on = {}
    for page in ("seq", "system", "hands"):
        (said,) = status(page)
        said_on[page] = said[0]
        assert d3.glyph in said[0] and f"({ui_desk.PICK_S:.0f} s)" in said[0], page
    # ROUTING is not dimmed, a click there is the widget's own, and its line says otherwise
    (said,) = status("routing")
    assert d3.glyph in said[0] and said[0] != said_on["seq"]
    assert [x for x in lines() if x[0].startswith(f"{d3.glyph} picked")]
    frame(panel, SHAPE_BODY)
    clock[0] += 7.2
    assert f"({math.ceil(ui_desk.PICK_S - 7.2)} s)" in status("seq")[0][0]
    # the desk's header says it too
    head = [x for x in lines() if x[0].startswith(f"{d3.glyph} picked")]
    assert head
    # a line said before the pick gives way to it; one said after shows first
    lrn.said("a line said before")
    clock[0] += 0.1
    assert status()[0][0] == "·  a line said before"
    clock[0] += ui.MESSAGE_S + 0.1
    # a click on a line that is not the pick's own lets nothing go
    lrn.said("a line said after")
    clock[0] += 0.1
    (said,) = status()
    assert said[0] == "·  a line said after"
    _click(panel, said[2])
    assert lrn.control is not None
    clock[0] += ui.MESSAGE_S + 0.1
    (said,) = status()
    assert d3.glyph in said[0] and lrn.control is not None
    _click(panel, said[2])                                   # a real click on the line
    assert lrn.control is None and status() == []
    lrn.said("learned something")
    clock[0] += 0.1
    assert status()[0][0] == "·  learned something"
    clock[0] += 1.0
    lrn.pick(d3.source)
    clock[0] += 0.1
    assert d3.glyph in status()[0][0]                        # the pick is newer: it shows at once
    # an invariant control: why it cannot be mapped
    lrn.pick(sm.source)
    clock[0] += 0.1
    (said,) = status("seq")
    assert sm.glyph in said[0]
    # with the panel hidden the header alone carries it, the whole line
    panel.open = False
    lrn.pick(d3.source)
    frame(panel)
    full = [x[0] for x in lines() if x[0].startswith(f"{d3.glyph} picked")]
    assert full
    # a line said while the panel was hidden (no status line saw it) does not take the slot from the
    # pick the moment the panel comes back
    ui_desk.let_go(panel)
    frame(panel)
    lrn.said("said while the panel was hidden")
    clock[0] += 30.0
    frame(panel)
    _desk_click(panel, d3)
    assert panel.open
    frame(panel)                                    # the pick lands; the status line reads it a frame later in a panel process
    (said,) = status()
    assert d3.glyph in said[0] and f"({ui_desk.PICK_S:.0f} s)" in said[0]


LETS_GO = {"by_itself": _a_pick_lets_go_by_itself,
           "status line": _the_status_line_shows_the_pick_on_every_page}


@pytest.mark.parametrize("case", LETS_GO)
def test_a_pick_lets_go_on_a_second_click_its_status_line_or_after_pick_s(case, rig, monkeypatch):
    LETS_GO[case](rig, monkeypatch)


# ---- the dimmed pages ----


def _depths(monkeypatch) -> dict[str, tuple[int, bool]]:
    """Each page as it is entered: {key: (how many `begin_disabled` are
    open around it, `Panel._picking`)}."""
    depth = [0]
    seen: dict[str, tuple[int, bool]] = {}
    begin, end = imgui.begin_disabled, imgui.end_disabled

    def begin_disabled(*a, **k):
        depth[0] += 1
        return begin(*a, **k)

    def end_disabled():
        depth[0] -= 1
        return end()
    monkeypatch.setattr(imgui, "begin_disabled", begin_disabled)
    monkeypatch.setattr(imgui, "end_disabled", end_disabled)
    for key in DRAWN:
        draw = getattr(Panel, f"_page_{key}")

        def page(self, dt, _draw=draw, _key=key):
            seen[_key] = (depth[0], self._picking)
            return _draw(self, dt)
        monkeypatch.setattr(Panel, f"_page_{key}", page)
    return seen


@pytest.mark.slow
def test_while_picked_every_page_but_routing_is_dimmed(rig, monkeypatch):
    """While a mappable control is picked `Panel._draw` draws the open page inside
    `begin_disabled`, dimmed, no widget taking a click, for every page but ROUTING; and never
    otherwise: nothing picked, an invariant control picked, the global layer up, a learn
    armed."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    seen = _depths(monkeypatch)

    def pages() -> dict[str, tuple[int, bool]]:
        seen.clear()
        for key in DRAWN:
            frame(panel, key)
        assert set(seen) == set(DRAWN)
        return dict(seen)
    idle = {k: (0, False) for k in DRAWN}
    assert pages() == idle
    lrn.pick(_control("D3").source)
    dimmed = pages()
    assert dimmed.pop("routing") == (0, False)
    assert dimmed == {k: (1, True) for k in DRAWN if k != "routing"}
    assert panel._picking is False                           # only while the page draws
    lrn.pick(_control("SM").source)                          # invariant: picked for the look only
    assert ui_desk.picked(panel) is not None and pages() == idle
    lrn.pick(_control("D3").source)
    table.set_layer("global")                                # the meta controller's layer: nothing maps
    assert pages() == idle
    table.set_layer("preset")
    assert pages()["seq"] == (1, True)
    lrn.arm("shape.1.speed", "desk")                            # arming lets the pick go
    assert lrn.control is None and pages() == idle
    lrn.arm(None)
    lrn.pick(_control("D3").source)
    assert pages()["seq"] == (1, True)
    ui_desk.let_go(panel)
    assert pages() == idle


# ---- no target ----


def _no_offer(rig, monkeypatch, tmp_path):
    """An invariant control, or any with the global layer up, is picked for the look only: nothing
    is offered."""
    panel, table = rig.panel, rig.router.table
    imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)
    lrn = _learn_over(rig)
    for _ in range(3):
        frame(panel, SHAPE_BODY)
    lrn.pick(_control("SM").source)
    frame(panel)
    frame(panel)
    assert "offer_rects" not in ui_desk._state(panel)
    lrn.pick(_control("D5").source)
    table.set_layer("global")
    frame(panel)
    frame(panel)
    assert "offer_rects" not in ui_desk._state(panel)
    table.set_layer("preset")
    frame(panel)
    frame(panel)
    assert "offer_rects" in ui_desk._state(panel)


def _fine_control() -> apc40.Control:
    number, ch = apc40.FINE
    return apc40.controls(f"note:{ch}:{number}")[0]


def _fine_is_no_target(rig, monkeypatch, tmp_path):
    panel, table = rig.panel, rig.router.table
    deck_of(panel).learn = Learn(deck_of(panel).reg, table)
    c = _fine_control()
    before = len(table.bindings)
    assert "tenth" in desks.mappable(table, c.source)
    _desk_click(panel, c)
    frame(panel)
    assert deck_of(panel).learn.control is None and desks.FINE_OWNS in deck_of(panel).learn.last
    deck_of(panel).learn.arm("shape.1.speed", "desk")
    _desk_click(panel, c)
    frame(panel)
    assert len(table.bindings) == before and deck_of(panel).learn.learning == "shape.1.speed"
    deck_of(panel).learn.arm(None)


def _shift_and_save_are_no_desk_target(rig, monkeypatch, tmp_path):
    """`desk_target`: the one rule for the desk rows' target combo, "Learn desk" and "Learn pad".
    SHIFT's param is not one, and neither is the desk's SAVE: a learned toggle or key on
    `desk.save` would latch it, and every bank pad's tap would then make a new loadable patch."""
    table = routing.Bindings.factory(path=routing.bindings_path(tmp_path))
    table.set_routes(legacy6_routes())
    rig.router = rig.deck.router = routing.Router(rig.reg, table)
    routing.register_desk(rig.reg, table)
    reg = rig.reg
    assert not ui_routing.desk_target(reg[routing.SHIFT_PARAM])
    assert not ui_routing.desk_target(reg[routing.SAVE_PARAM])
    assert ui_routing.desk_target(reg["shape.1.points"])
    targets = {p["id"] for p in ui_routing._desk_targets(rig.panel)}
    assert routing.SAVE_PARAM not in targets and routing.SHIFT_PARAM not in targets
    assert not rig.panel._desk_target(reg[routing.SAVE_PARAM])


NO_TARGET = {"invariant_or_global": _no_offer, "fine_cell": _fine_is_no_target,
             "shift_and_save": _shift_and_save_are_no_desk_target}


@pytest.mark.parametrize("case", NO_TARGET)
def test_a_control_or_param_no_desk_control_can_go_on_is_no_target(
        case, rig, monkeypatch, tmp_path):
    NO_TARGET[case](rig, monkeypatch, tmp_path)
