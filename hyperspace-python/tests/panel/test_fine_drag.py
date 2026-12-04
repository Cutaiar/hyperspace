"""Holding Shift while dragging a continuous slider or fader moves it a tenth as far, taken over
from where it was with no jump at the press or when Shift is let go; one drag is one undo step;
integers, enums and toggles are untouched; the tooltip says FINE."""

from __future__ import annotations

import math
from contextlib import contextmanager

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame, page_frame
from ui_driver import Driver

from hyperspace import ui, ui_graph, ui_kit, undo
from hyperspace.app import CONTROL_SIZE
from hyperspace.motion import Motion
from panel._1 import (
    DX,
    drag,
    fine_and_plain,
    plain_and_fine,
    route_page,
    shift,
    strip,
    view_page,
    view_pane,
)


@contextmanager
def _open(kind, tmp_path, monkeypatch):
    """The rig a case runs on: the VIEW page, a route's rows, the VIEW section in the pane, an
    effect's strip, or the bare `tmp_path`."""
    if kind == "view":
        with view_page(tmp_path, monkeypatch) as rig:
            yield rig
    elif kind == "route":
        with route_page(tmp_path, monkeypatch) as rig:
            yield rig
    elif kind == "pane":
        with view_pane(tmp_path, monkeypatch) as rig:
            yield rig
    elif kind.startswith("strip:"):
        with strip(tmp_path, monkeypatch, kind.split(":")[1]) as rig:
            yield rig
    else:
        yield tmp_path


def _run(cases, case, tmp_path, monkeypatch):
    kind, body = cases[case]
    with _open(kind, tmp_path, monkeypatch) as rig:
        body(rig, monkeypatch)


# ---- a Shift drag is a tenth as far ----


def _float_slider(rig, monkeypatch):
    r, d = rig
    p = r.reg["view.inst_persp"]
    plain, fine = plain_and_fine(d, "view.inst_persp", lambda: p.base, lambda: p.set_value(0.3))
    assert plain > 0.2                                   # the plain drag went somewhere
    assert fine == pytest.approx(plain * ui.FINE, rel=0.05)


def _tapered_fader(rig, monkeypatch):
    r, d = rig
    p = r.reg["view.bright"]
    plain, fine = plain_and_fine(d, "view.bright", lambda: p.position(),
                                 lambda: p.set_position(p.steps // 4))
    assert plain >= 10                                   # detents (100 across the throw)
    assert fine == pytest.approx(plain * ui.FINE, abs=1)  # whole detents
    assert 0 < fine < plain


def _kit_slider(rig, monkeypatch):
    """The panel's own fine mode, measured over the kit thumb's throw: the same 60 px moves the
    value a tenth as far."""
    r, d = rig
    p = r.reg["view.points_alpha"]

    def drag_by(held: bool) -> float:
        p.set_value(0.5)                # the thumb at the middle, where the press lands
        d.run(d.wait(2))
        x, y = d.centre("view.points_alpha")
        io = imgui.get_io()
        d.run(d.move((x, y)), d.press(True))
        start = p.base
        if held:
            io.add_key_event(imgui.Key.mod_shift, True)
        d.run(d.move((x + 60, y), 8), d.press(False))
        if held:
            io.add_key_event(imgui.Key.mod_shift, False)
        d.run(d.park())
        return p.base - start

    plain, fine = drag_by(False), drag_by(True)
    assert plain > 0 and fine == pytest.approx(plain * ui.FINE, rel=0.1)


def _macro_subscriber(rig, monkeypatch):
    with build_rig(rig) as r:
        imgui.get_io().display_size = imgui.ImVec2(1600, 1200)
        table = r.router.table
        table.set_macros({"macro.1": {"subs": [{"base": "view.depth4", "from": 0.2, "to": 0.8}]}},
                         r.reg)
        d = Driver(step=lambda: page_frame(r.panel, "routing"))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        s = table.macros["macro.1"].subs[0]
        fine, plain = fine_and_plain(d, "from", lambda: s.lo, lambda: setattr(s, "lo", 0.2), 6)
        assert plain > 0.05 and fine == pytest.approx(plain * ui.FINE, rel=0.1)
        fine, plain = fine_and_plain(d, "to", lambda: s.hi, lambda: setattr(s, "hi", 0.5), 6)
        assert plain > 0.05 and fine == pytest.approx(plain * ui.FINE, rel=0.1)


def _route_depth_and_rest(rig, monkeypatch):
    _, d, b = rig
    fine, plain = fine_and_plain(d, "depth", lambda: b.value, lambda: setattr(b, "value", 0.2),
                                 20)
    assert plain > 0.1 and fine == pytest.approx(plain * ui.FINE, rel=0.05)
    fine, plain = fine_and_plain(d, "rest", lambda: b.rest, lambda: setattr(b, "rest", 0.4), 6)
    assert plain > 0.1 and fine == pytest.approx(plain * ui.FINE, rel=0.05)


def _log_feel(rig, monkeypatch):
    """`dur` is logarithmic: a fine drag is a tenth of the plain drag along the throw, where its
    log moves evenly, not its value."""
    _, d, b = rig
    start = Motion("spring", dur=0.2, bounce=0.0)

    def reset():
        b.motion = start
    reset()
    d.run(d.wait(1))
    fine, plain = fine_and_plain(d, "dur", lambda: math.log(b.motion.dur), reset, 30)
    assert plain > 0.1 and fine == pytest.approx(plain * ui.FINE, rel=0.1)
    fine, plain = fine_and_plain(d, "bounce", lambda: b.motion.bounce, reset, 30)
    assert plain > 0.05 and fine == pytest.approx(plain * ui.FINE, rel=0.1)


def _graph_backdrop(rig, monkeypatch):
    with build_rig(rig) as r:
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(1600, 900)
        d = Driver(step=lambda: frame(r.panel))
        frame(r.panel, "graph")
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        st = ui_graph._state(r.panel)
        st["backdrop"] = True
        d.run(d.wait(2), d.click("graph.canvas", frames=2), d.wait(2))      # its menu
        fine, plain = fine_and_plain(d, "graph.backdrop", lambda: st["backdrop_alpha"],
                                     lambda: st.__setitem__("backdrop_alpha", 0.3), 20)
        assert plain > 0.1 and fine == pytest.approx(plain * ui.FINE, rel=0.1)


TENTH = {
    "float_slider": ("view", _float_slider),
    "tapered_fader": ("view", _tapered_fader),
    "kit_slider": ("pane", _kit_slider),
    "macro_subscriber": ("bare", _macro_subscriber),
    "route_depth_and_rest": ("route", _route_depth_and_rest),
    "log_feel": ("route", _log_feel),
    "graph_backdrop": ("bare", _graph_backdrop),
}


@pytest.mark.parametrize("case", TENTH)
def test_a_shift_drag_moves_any_continuous_slider_a_tenth_as_far(case, tmp_path, monkeypatch):
    _run(TENTH, case, tmp_path, monkeypatch)


# ---- no jump ----


def _press_far_from_the_grab(rig, monkeypatch):
    r, d = rig
    p = r.reg["view.inst_persp"]
    p.set_value(0.1)
    d.run(d.wait(1))
    x0, y0, x1, y1 = d.rect("view.inst_persp")
    d.run(shift(True), d.move((x0 + (x1 - x0) * 0.8, (y0 + y1) / 2)), d.press(True), d.wait(2))
    assert p.base == pytest.approx(0.1)                  # a plain press would land near 0.8
    d.run(d.press(False), shift(False), d.park())
    assert p.base == pytest.approx(0.1)


def _press_on_an_auto_rest(rig, monkeypatch):
    """A press with no move writes nothing: a rest following its source stays so."""
    _, d, b = rig
    b.rest = None
    d.run(d.wait(1))
    x, y = d.centre("rest")
    d.run(shift(True), d.move((x, y)), d.press(True), d.wait(2), d.press(False), shift(False),
          d.park())
    assert b.rest is None


def _press_on_a_log_slider(rig, monkeypatch):
    """`view.inst_spacing` is a log range: a press that has not moved leaves its base bit-for-bit,
    so no undo step opens."""
    r, d = rig
    p = r.reg["view.inst_spacing"]
    u = undo.Undo(r.reg, r.router.table)
    clock = [0.0]

    def step():
        page_frame(r.panel, "view")
        clock[0] += 1 / 60
        u.tick(clock[0])

    p.set_value(1.34)                            # a value log2 / 2** does not round-trip
    d.step = step
    d.run(d.wait(40))
    u.clear()
    was = p.base
    x0, y0, x1, y1 = d.rect("view.inst_spacing")
    d.run(shift(True), d.move((x0 + (x1 - x0) * 0.85, (y0 + y1) / 2)), d.press(True),
          d.wait(3), d.press(False), shift(False), d.park(), d.wait(40))
    assert p.base == was
    assert not u.undo()


def _press_between_detents(rig, monkeypatch):
    """`Panel._slider` on a tapered param (as MEDIA draws a channel's gain) with a base between
    detents, where a lane or a drive left it: a Shift press does not snap it to a detent; a Shift
    drag then walks a tenth as far as a plain one."""
    with build_rig(rig) as r:
        imgui.get_io().display_size = imgui.ImVec2(*CONTROL_SIZE)

        def step():
            imgui.new_frame()
            r.panel._fine_frame()
            imgui.set_next_window_pos(imgui.ImVec2(0, 0))
            imgui.set_next_window_size(imgui.ImVec2(700, 200))
            imgui.begin("fine test")
            r.panel._slider("view.bright", 600)
            imgui.end()
            imgui.end_frame()

        d = Driver(step=step)
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        p = r.reg["view.bright"]
        x0, y0, x1, y1 = d.rect("view.bright")
        x, y = x0 + (x1 - x0) * 0.8, (y0 + y1) / 2
        d.run(d.move((x, y)), d.press(True))
        at_press = p.position()
        d.run(d.move((x - 2 * DX, y), 8), d.press(False), d.park())
        plain = at_press - p.position()                # detents, plain
        assert plain >= 20
        p.set(p.taper.map(30.5))                       # half-way between detents 30 and 31
        was = p.base
        d.run(d.wait(1))
        d.run(shift(True), d.move((x, y)), d.press(True), d.wait(3))
        assert p.base == was                           # no snap, no jump to the mouse
        d.run(d.move((x - 2 * DX, y), 8), d.press(False), shift(False), d.park())
        fine = 30.5 - p.position()
        assert fine == pytest.approx(plain * ui.FINE, abs=1)


def _letting_go_mid_drag(rig, monkeypatch):
    r, d = rig
    p = r.reg["view.inst_persp"]
    p.set_value(0.2)
    d.run(d.wait(1))
    x0, y0, x1, y1 = d.rect("view.inst_persp")
    x, y = (x0 + x1) / 2, (y0 + y1) / 2          # the mouse sits far from the grab's 0.2
    d.run(shift(True), d.move((x, y)), d.press(True), d.move((x + 60, y), 4))
    fine = p.base - 0.2
    assert 0 < fine < 0.05
    d.run(shift(False), d.wait(2))               # Shift up, the mouse still
    assert p.base == pytest.approx(0.2 + fine)   # no jump to the mouse's place on the track
    d.run(d.move((x + 120, y), 4))               # coarse again: the full rate
    coarse = p.base - (0.2 + fine)
    assert coarse == pytest.approx(fine * 10, rel=0.1)
    d.run(d.press(False), d.park())
    assert p.base == pytest.approx(0.2 + fine + coarse)


def _joining_mid_drag(rig, monkeypatch):
    """Shift pressed in the same frame the mouse moves: that frame's movement counts at the fine
    rate from where the grab was, not lost, and the grab never steps back to last frame's
    value."""
    r, d = rig
    p = r.reg["view.inst_persp"]
    x0, y0, x1, y1 = d.rect("view.inst_persp")
    x, y = (x0 + x1) / 2, (y0 + y1) / 2
    d.run(d.move((x, y)), d.press(True), d.move((x + 40, y), 4))   # a plain drag
    coarse = p.base
    io = imgui.get_io()

    def join():
        io.add_key_event(imgui.Key.mod_shift, True)
        d.mouse = (x + 70, y)
        io.add_mouse_pos_event(*d.mouse)                           # the same frame
        yield
    d.run(join())
    joined = p.base
    assert joined > coarse                                         # no step back
    d.run(d.move((x + 130, y), 4))
    fine_60 = p.base - joined
    d.run(d.press(False), shift(False), d.park())
    assert joined - coarse == pytest.approx(fine_60 / 2, rel=0.15)  # the join frame's 30 px, fine


def _letting_go_on_the_pad(rig, monkeypatch):
    r, d, _st = rig
    cx = r.reg["fx.prism.cx"]
    x0, y0, x1, y1 = d.rect("pad.fx.prism.cx")
    mx, my = (x0 + x1) / 2, (y0 + y1) / 2
    io = imgui.get_io()
    d.run(d.move((mx, my)), d.press(True))
    assert cx.value == pytest.approx(0.0, abs=0.02)
    io.add_key_event(imgui.Key.mod_shift, True)
    d.run(d.move((mx + (x1 - x0) / 4, my), 4))   # a quarter across, fine: a tenth of it
    fine = cx.value
    assert fine == pytest.approx(0.05, abs=0.01)
    io.add_key_event(imgui.Key.mod_shift, False)
    d.run(d.wait(3))                             # Shift up, the pointer still
    assert cx.value == pytest.approx(fine)
    d.run(d.press(False), d.park())
    assert cx.value == pytest.approx(fine)


def _depth_out_of_range(rig, monkeypatch):
    """A fine drag does not jump: it holds for 1.5 on a +-1 slider: it creeps in, no further
    out."""
    _, d, b = rig
    b.value = 1.5
    d.run(d.wait(1))
    x, y = d.centre("depth")
    d.run(shift(True), d.move((x, y)), d.press(True), d.move((x - 10, y), 2))
    moved = b.value
    assert 1.4 < moved < 1.5
    d.run(d.move((x + 200, y), 4))
    assert moved < b.value <= 1.5
    d.run(d.press(False), shift(False), d.park())


NO_JUMP = {
    "press_far_from_the_grab": ("view", _press_far_from_the_grab),
    "press_on_an_auto_rest": ("route", _press_on_an_auto_rest),
    "press_on_a_log_slider": ("view", _press_on_a_log_slider),
    "press_between_detents": ("bare", _press_between_detents),
    "letting_go_mid_drag": ("view", _letting_go_mid_drag),
    "joining_mid_drag": ("view", _joining_mid_drag),
    "letting_go_on_the_pad": ("strip:prism", _letting_go_on_the_pad),
    "depth_out_of_range": ("route", _depth_out_of_range),
}


@pytest.mark.parametrize("case", NO_JUMP)
def test_pressing_or_letting_go_of_shift_never_jumps_the_value(case, tmp_path, monkeypatch):
    _run(NO_JUMP, case, tmp_path, monkeypatch)


# ---- a slow fine drag, a slider's shape ----


def _slow_drag_on_a_tapered_knob(rig, monkeypatch):
    """A Shift drag a few px a frame on Zoom burst's Amount (a 200-detent taper): each frame's
    move is under half a detent, and together they cross several."""
    r, d, _st = rig
    amt = r.reg["fx.zoomblur.amount"]
    pos = amt.position()
    x, y = d.centre("fx.zoomblur.amount")
    io = imgui.get_io()
    d.run(d.move((x, y)), d.press(True))
    io.add_key_event(imgui.Key.mod_shift, True)
    for i in range(1, 21):                       # 2 px a frame: 0.1 of a detent each
        d.run(d.move((x, y - 2 * i)))
    io.add_key_event(imgui.Key.mod_shift, False)
    d.run(d.press(False), d.park())
    assert amt.position() - pos == pytest.approx(4, abs=1)


def _slider_keeps_its_shape(rig, monkeypatch):
    """A raw slider's readout grows as its value does ("200 ms" to "1584 ms"); on the kit the
    slider's room for it is the widest it ever says, so the control under the pointer keeps one
    width all through a drag."""
    _, d, b = rig
    b.motion = Motion("spring", dur=0.2, bounce=0.0)
    d.run(d.wait(1))
    widths: list[float] = []
    real = imgui.slider_float

    def noted(label, *a, **k):
        out = real(label, *a, **k)
        if label == "##dur":
            lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
            widths.append(round(hi.x - lo.x, 3))
        return out
    monkeypatch.setattr(imgui, "slider_float", noted)
    d.run(d.reveal("dur"))
    x0, y0, x1, y1 = d.rect("dur")
    y = (y0 + y1) / 2
    d.run(d.move((x0 + 4, y)), d.press(True), d.move((x1 + 200, y), 12), d.press(False), d.park())
    assert b.motion.dur > 1.0                           # it went the whole way...
    assert len(set(widths)) == 1, sorted(set(widths))   # ...in one shape


SLOW = {
    "tapered_knob_adds_up": ("strip:zoomblur", _slow_drag_on_a_tapered_knob),
    "raw_slider_keeps_its_shape": ("route", _slider_keeps_its_shape),
}


@pytest.mark.parametrize("case", SLOW)
def test_a_slow_fine_drag_adds_up_and_carries_to_the_end(case, tmp_path, monkeypatch):
    _run(SLOW, case, tmp_path, monkeypatch)


# ---- one undo step, integers and toggles ----


def test_a_fine_drag_is_one_undo_step(tmp_path, monkeypatch):
    with view_page(tmp_path, monkeypatch) as (r, d):
        p = r.reg["view.inst_persp"]
        u = undo.Undo(r.reg, r.router.table)
        clock = [0.0]

        def step():
            page_frame(r.panel, "view")
            clock[0] += 1 / 60
            u.tick(clock[0])

        p.set_value(0.4)
        d.step = step
        d.run(d.wait(40))                            # settled: the set is behind us
        u.clear()
        d.run(drag(d, "view.inst_persp", DX, held=True, frames=30))
        moved = p.base
        assert moved > 0.4
        d.run(d.wait(40))
        assert u.undo() and p.base == pytest.approx(0.4)
        assert not u.undo()                          # one step, not one a frame
        assert u.redo() and p.base == pytest.approx(moved)


def test_integers_enums_and_toggles_ignore_shift(tmp_path, monkeypatch):
    with view_page(tmp_path, monkeypatch) as (r, d):
        v = r.view
        fit = v.inst_fit
        d.run(shift(True), d.click("view.inst_fit"), shift(False), d.park())
        assert v.inst_fit is not fit                 # a shift-click toggles as a click does
        p = r.reg["view.instances"]
        x0, y0, x1, y1 = d.rect("view.instances")
        at = (x0 + (x1 - x0) * 0.7, (y0 + y1) / 2)
        d.run(d.click(at), d.park())
        plain = p.base
        p.set_value(1)
        d.run(d.wait(1))
        d.run(shift(True), d.click(at), shift(False), d.park())
        assert p.base == plain                       # absolute, as without Shift


# ---- the tooltip ----


def _tooltip_over_a_float_and_an_integer(rig, monkeypatch):
    _, d = rig
    said: list[str] = []
    monkeypatch.setattr(ui, "tooltip", said.append)
    d.run(d.move("view.inst_persp"), d.wait(1))
    assert said and not any("FINE" in s for s in said)
    said.clear()
    d.run(shift(True), d.wait(1))
    assert said and said[-1].startswith(ui.FINE_TIP)
    d.run(d.move("view.instances"))
    said.clear()
    d.run(d.wait(1))                             # an integer: no fine mode, no word
    assert not any("FINE" in s for s in said)
    d.run(shift(False), d.park())


def _tooltip_over_a_raw_slider(rig, monkeypatch):
    _, d, _b = rig
    said: list[str] = []
    monkeypatch.setattr(ui, "tooltip", said.append)
    d.run(d.move("depth"), d.wait(1))
    assert said and not any("FINE" in s for s in said)
    said.clear()
    d.run(shift(True), d.wait(1))
    assert said and said[-1].startswith(ui.FINE_TIP) and "Depth" in said[-1]
    x, y = d.centre("depth")
    d.run(d.press(True), d.move((x, y + 200), 4))        # off the track, still held
    said.clear()
    d.run(d.wait(1))
    assert said and set(said) == {ui.FINE_TIP}
    d.run(d.press(False), shift(False), d.park())


TIPS = {
    "float_and_integer": ("view", _tooltip_over_a_float_and_an_integer),
    "raw_slider": ("route", _tooltip_over_a_raw_slider),
}


@pytest.mark.parametrize("case", TIPS)
def test_the_tooltip_says_fine_only_while_shift_is_held_over_a_continuous_slider(
        case, tmp_path, monkeypatch):
    _run(TIPS, case, tmp_path, monkeypatch)


# ---- the readout and the fill ----


@pytest.mark.parametrize("kit", [True, False], ids=["kit", "stock"])
def test_the_readout_and_fill_follow_the_value_through_a_fine_drag(kit, tmp_path, monkeypatch):
    """imgui's slider follows the mouse; what it is told to print and fill must not. A real
    slider, the mouse far right of a depth at +0.20."""
    if not kit:
        monkeypatch.setenv(ui_kit.ENV, "0")
    with route_page(tmp_path, monkeypatch) as (_r, d, b):
        assert ui_kit.ready() is kit
        shown: list[str] = []
        fills: list[float] = []
        real = imgui.slider_float

        def noted(label, v, lo, hi, fmt="%.3f", *a):
            if label == "##depth":
                shown.append(fmt)
            return real(label, v, lo, hi, fmt, *a)

        real_dl = imgui.get_window_draw_list

        class Fills:
            """The window's draw list, noting where along the grab's throw each filled rect of
            the depth's slider ends. The grab's centre travels half the grab plus imgui's 2 px
            grab padding in from either end of the frame."""

            def __init__(self, dl):
                self.dl = dl

            def add_rect_filled(self, p_min, p_max, col, *a, **k):
                lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
                if col == ui.u32(ui.FILL) and (lo.x, lo.y) == d.rects["depth"][:2]:
                    w = hi.x - lo.x
                    half = min(imgui.get_style().grab_min_size, w - 4.0) / 2 + 2.0
                    fills.append((p_max.x - (lo.x + half)) / (w - 2 * half))
                return self.dl.add_rect_filled(p_min, p_max, col, *a, **k)

            def __getattr__(self, name):
                return getattr(self.dl, name)

        if kit:         # on the kit the fill is the fraction the kit slider is handed
            interact = ui_kit.mod("interact")
            real_kit = interact.slider

            def kit_slider(k, key, *a, **kw):
                if key == "depth":
                    fills.append(kw["frac"])
                return real_kit(k, key, *a, **kw)
            monkeypatch.setattr(interact, "slider", kit_slider)
        else:
            monkeypatch.setattr(imgui, "get_window_draw_list", lambda: Fills(real_dl()))
        d2 = Driver(step=d.step)                 # (over a wrap of its own, so the driver sees it)
        monkeypatch.setattr(imgui, "slider_float", noted)
        d2.record(monkeypatch.setattr)
        b.value = 0.2
        d2.run(d2.wait(1))
        _x0, y0, x1, y1 = d2.rect("depth")
        y = (y0 + y1) / 2
        d2.run(shift(True), d2.move((x1 - 2, y)), d2.press(True), d2.wait(2))
        assert b.value == pytest.approx(0.2)
        assert shown[-1] == "+0.20"
        d2.run(d2.move((x1 + 8, y), 2))
        assert 0.2 < b.value < 0.3
        d2.run(d2.wait(1))
        assert float(shown[-1]) == pytest.approx(b.value, abs=0.006)   # not imgui's +1.00
        assert fills, "the slider drew no fill"
        assert fills[-1] == pytest.approx((b.value + 1) / 2, abs=1e-6)
        d2.run(d2.press(False), shift(False), d2.park())
