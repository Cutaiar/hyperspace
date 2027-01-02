"""A param whose `widget` is a knob is drawn as a knob wherever the place sizes itself from the
control, and the knob keeps every behaviour a slider field has: a drag writes the base as one undo
step, ⇧ makes it a tenth as far, a double-click goes home, Ctrl+click types an exact value, a
right-click on it or its label opens the param's menu, Learn frames it, a picked desk control dims
it, a lane shows as the effective value, a stepped range lands on its steps, a detent pulls a drag
onto it and a wrapping range turns round. Every other param is still a slider."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from support.wire import heard
from ui_driver import Driver

from hyperspace import lfo, ui, ui_client, ui_fields, ui_graph, undo
from hyperspace.learn import Learn
from hyperspace.params import PLANES, Kind, Param, Registry, Widget
from hyperspace.ui import Panel

from ._3 import pane  # noqa: F401

DEPTH, RATE, PHASE = "lfo.1.depth", "lfo.1.rate", "lfo.1.phase"
BIPOLAR = "shape.1.rate.XY"          # −hi…hi, its detent at 0
STEPPED = "channel.a.slot"           # whole numbers 0…15
SLIDING = "shape.1.position.x"      # says nothing: a slider
TAPERED = "shape.1.speed"            # 160 detents, a unity notch
ANALYZER_KNOBS = ("gain", "dyn", "trim", "floor", "pre", "post", "atk", "dec", "thr", "exp", "trn")
ROWS = (DEPTH, RATE, PHASE, BIPOLAR, STEPPED, TAPERED)


def knob_rows(r, pids, clock=None) -> None:
    """One frame of `pids` as GRAPH's side pane draws a node's params (`ui_graph._param_row`),
    the ghost count started afresh as `Panel.draw` does; `clock` ticks an undo stack."""
    panel = r.panel
    panel.ghosts = 0
    imgui.new_frame()
    ui_client.frame(panel)
    panel._fine_frame()
    imgui.set_next_window_pos(imgui.ImVec2(10, 10))
    imgui.set_next_window_size(imgui.ImVec2(420, 900))
    imgui.begin("knobs")
    for pid in pids:
        ui_graph._param_row(panel, pid)
    imgui.end()
    imgui.end_frame()
    if clock is not None:
        clock[1] += 1 / 60
        clock[0].tick(clock[1])


@contextmanager
def knobs(tmp_path, monkeypatch, undoable=False):
    """`ROWS` drawn as knobs, a recording driver over them: (rig, driver, [undo, clock])."""
    with build_rig(tmp_path) as r:
        for pid in ROWS:
            r.reg[pid].widget = Widget.KNOB
        clock = [undo.Undo(r.reg, r.router.table), 0.0] if undoable else None
        d = Driver(step=lambda: knob_rows(r, ROWS, clock))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        yield r, d, clock


def _settled(d, clock) -> None:
    d.run(d.wait(40))
    clock[0].clear()


# ---- the slider's behaviours, on a knob ----


def _drag_writes_the_base_as_one_undo_step(r, d, clock):
    p = r.reg[DEPTH]
    p.set_value(0.5)
    _settled(d, clock)
    d.run(d.turn(DEPTH, 50, frames=10), d.park())
    assert p.base == pytest.approx(0.75, abs=0.01)          # a quarter of the 200 px throw
    d.run(d.wait(40))
    assert clock[0].undo() and p.base == pytest.approx(0.5)
    assert not clock[0].undo()                                # one step, not one a frame


def _shift_turns_a_tenth_as_far(r, d, clock):
    p = r.reg[DEPTH]
    p.set_value(0.5)
    d.run(d.turn(DEPTH, 50, frames=10, fine=True), d.park())
    assert p.base == pytest.approx(0.525, abs=0.003)


def _double_click_goes_to_the_detent(r, d, clock):
    p = r.reg[BIPOLAR]
    p.set_value(p.hi * 0.6)
    d.run(d.wait(1), d.double_click(BIPOLAR), d.park())
    assert p.base == 0.0


def _ctrl_click_types_an_exact_value_unsnapped(r, d, clock):
    rate, xy = r.reg[RATE], r.reg[BIPOLAR]
    d.run(d.enter(RATE, 3.3), d.park())
    assert rate.base == pytest.approx(3.3)
    d.run(d.enter(BIPOLAR, 0.01), d.park())               # inside the detent's pull: not snapped
    assert xy.base == pytest.approx(0.01)
    assert not imgui.get_io().want_text_input              # Enter closed the field


def _right_click_opens_the_params_menu(r, d, clock, monkeypatch):
    opened: list[str] = []
    real = imgui.begin_popup_context_item

    def ctx(str_id=None, *a, **k):
        got = real(str_id, *a, **k)
        if got:
            opened.append(str_id)
        return got
    monkeypatch.setattr(imgui, "begin_popup_context_item", ctx)
    d.run(d.click(DEPTH, button=1), d.wait(1))
    assert f"##ctx.{DEPTH}" in opened
    d.run(d.key(imgui.Key.escape), d.park(), d.wait(1))
    opened.clear()
    labels: dict[str, tuple] = {}
    real_label = Panel._ctx_label

    def label(self, a):
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        labels[a.id] = (lo.x, lo.y, hi.x, hi.y)
        return real_label(self, a)
    monkeypatch.setattr(Panel, "_ctx_label", label)
    d.run(d.wait(1))
    x0, y0, x1, y1 = labels[RATE]
    d.run(d.click(((x0 + x1) / 2, (y0 + y1) / 2), button=1), d.wait(1))
    assert f"##ctx.{RATE}" in opened                        # its label opens it too


def _learn_frames_the_knob(r, d, clock, monkeypatch):
    framed: list[tuple] = []
    real = Panel._frame_item

    def note():
        lo, hi = imgui.get_item_rect_min(), imgui.get_item_rect_max()
        framed.append((lo.x, lo.y, hi.x, hi.y))
        return real()
    monkeypatch.setattr(Panel, "_frame_item", staticmethod(note))
    r.deck.learn = Learn(r.reg, r.router.table, lane=r.router.lane)
    r.deck.learn.arm(PHASE)
    d.run(d.wait(1))
    assert framed and framed[-1] == pytest.approx(d.rect(PHASE))


def _a_picked_desk_control_dims_it(r, d, clock, monkeypatch):
    fades: dict[str, float] = {}
    real = ui_fields._draw_dial

    def drawn(panel, dl, p, *a, **k):
        fades[p.id] = k["fade"]
        return real(panel, dl, p, *a, **k)
    monkeypatch.setattr(ui_fields, "_draw_dial", drawn)
    p = r.reg[DEPTH]
    p.set_value(0.5)
    d.run(d.wait(1))
    assert fades[DEPTH] == 1.0
    r.panel._picking = True
    d.run(d.turn(DEPTH, 60, frames=6), d.park())
    assert p.base == 0.5                                     # the knob takes no drag
    assert fades[DEPTH] == pytest.approx(imgui.get_style().disabled_alpha)


def _a_lane_shows_the_effective_value(r, d, clock, monkeypatch):
    said: list[str] = []
    real = ui_fields.text
    monkeypatch.setattr(ui_fields, "text", lambda dl, x, y, h, s, *a: (said.append(s),
                                                                       real(dl, x, y, h, s, *a))[1])
    p = r.reg[DEPTH]
    p.set_value(0.5)
    p.modulate(0.2)                                          # a lane's offset this frame
    r.reg.apply()
    d.run(d.wait(1))
    assert p.modulated and p.base == 0.5
    assert r.panel.ghosts == 1
    assert "→ 0.70" in said                                  # the label's word left out
    r.reg.apply()
    d.run(d.wait(1))
    assert not p.modulated and r.panel.ghosts == 0


def _a_stepped_range_lands_on_its_steps(r, d, clock):
    slot, speed = r.reg[STEPPED], r.reg[TAPERED]
    slot.set_value(3)
    d.run(d.wait(1), d.turn(STEPPED, 30, frames=10), d.park())   # 2.25 steps of 15
    assert slot.base == 5 and float(slot.base).is_integer()
    pos = speed.position()
    d.run(d.turn(TAPERED, 10, frames=10), d.park())            # 8 of 160 detents
    assert speed.position() == pos + 8


def _a_drag_comes_onto_the_detent_and_off_it(r, d, clock):
    p = r.reg[BIPOLAR]
    p.set_norm(0.6)                                          # 20 px above the detent
    d.run(d.wait(1), d.turn(BIPOLAR, -17, frames=6), d.park())
    assert p.base == 0.0                                     # 3 px off it: pulled on
    d.run(d.turn(BIPOLAR, 2, frames=2), d.park())            # from the detent, a 2 px move
    assert p.norm == pytest.approx(0.51, abs=0.002)


def _a_wrapping_range_turns_round(r, d, clock):
    p = r.reg[PHASE]
    p.set_value(0.9)
    d.run(d.wait(1), d.turn(PHASE, 40, frames=8), d.park())    # a fifth of a turn
    assert p.base == pytest.approx(0.1, abs=0.01)
    d.run(d.turn(PHASE, -40, frames=8), d.park())
    assert p.base == pytest.approx(0.9, abs=0.01)


def _a_press_landing_with_the_move_does_not_turn_it(r, d, clock):
    p = r.reg[DEPTH]
    p.set_value(0.5)
    x, y = d.centre(DEPTH)
    d.run(d.move((x, y - 20)), d.wait(2))
    io = imgui.get_io()

    def press_in_the_move_frame():
        io.add_mouse_pos_event(x, y)
        io.add_mouse_button_event(0, True)
        yield
    d.run(press_in_the_move_frame(), d.wait(2))
    assert p.base == 0.5
    d.run(d.move((x, y + 50), frames=5), d.press(False), d.park())
    assert p.base == pytest.approx(0.25, abs=0.01)           # from the press, a quarter of the throw down


PARITY = {
    "drag_and_undo": _drag_writes_the_base_as_one_undo_step,
    "fine": _shift_turns_a_tenth_as_far,
    "double_click": _double_click_goes_to_the_detent,
    "typed": _ctrl_click_types_an_exact_value_unsnapped,
    "menu": _right_click_opens_the_params_menu,
    "learn_frame": _learn_frames_the_knob,
    "desk_pick": _a_picked_desk_control_dims_it,
    "modulated": _a_lane_shows_the_effective_value,
    "stepped": _a_stepped_range_lands_on_its_steps,
    "detent": _a_drag_comes_onto_the_detent_and_off_it,
    "wrap": _a_wrapping_range_turns_round,
    "press_with_move": _a_press_landing_with_the_move_does_not_turn_it,
}


@pytest.mark.parametrize("case", PARITY)
def test_a_knob_keeps_everything_a_slider_field_does(case, tmp_path, monkeypatch):
    body = PARITY[case]
    with knobs(tmp_path, monkeypatch, undoable=case == "drag_and_undo") as (r, d, clock):
        if "monkeypatch" in body.__code__.co_varnames[:body.__code__.co_argcount]:
            body(r, d, clock, monkeypatch)
        else:
            body(r, d, clock)


# ---- where it is honoured ----

SHAPE_AMOUNTS = ("position.z", "scale", "bright", "depth4", "points_alpha", "lines_alpha",
                 "faces_opacity", "morph_time", "face_settle", "frac_dive", "frac_detail",
                 "frac_far", "frac_near")


def test_every_param_is_a_slider_unless_it_says_knob(tmp_path):
    """A param, and one the registry declares, is a slider by default; the shipped knobs are the
    LFOs' rate, depth and phase, the shape's plane rates and phases, its orientation and its
    amounts (`SHAPE_AMOUNTS`), the media channels' rate and jog, and the clocks' speed and
    division; and a param's widget is no part of what a save holds."""
    assert Param("x", "x", Kind.CONTINUOUS).widget is Widget.SLIDER
    reg = Registry()
    box = {"v": 0.5}
    p = reg.continuous("t.a", "a", lambda: box["v"], lambda v: box.update(v=v))
    q = reg.continuous("t.b", "b", lambda: box["v"], lambda v: box.update(v=v), widget="knob")
    assert p.widget is Widget.SLIDER and q.widget is Widget.KNOB
    with build_rig(tmp_path) as r:
        knobbed = {p.id for p in r.reg if p.widget is Widget.KNOB}
        voices = {p.id.rsplit(".", 1)[0] for p in r.reg if p.id.startswith(f"{lfo.GROUP}.")
                  and p.id.endswith(".rate")}
        lfos = {f"{v}.{k}" for v in voices for k in ("rate", "depth", "phase")}
        spin = {f"shape.1.{k}.{pl}" for k in ("rate", "phase") for pl in PLANES}
        analyzer = {p.id for p in r.reg if p.group == "analyzer" or p.id.startswith("band.")
                    if p.id.rpartition(".")[2] in ANALYZER_KNOBS}
        clocked = {p.id.rsplit(".", 1)[0] for p in r.reg if p.id.endswith(".clock")}
        clocks = {f"{n}.division" for n in clocked} | {f"{n}.speed" for n in clocked
                                                       if f"{n}.speed" in r.reg}
        rides = {p.id for p in r.reg
                 if p.group == "channel" and p.id.rpartition(".")[2] in ("rate", "jog")}
        assert voices and analyzer and clocks and rides
        assert knobbed == lfos | spin | analyzer | clocks | rides | {
            f"shape.1.orientation.{a}" for a in "xyz"} | {f"shape.1.{k}" for k in SHAPE_AMOUNTS}
        assert r.reg["shape.1.position.x"].widget is Widget.SLIDER
        before = r.reg.snapshot()
        for p in r.reg:
            if p.kind is Kind.CONTINUOUS:
                p.widget = Widget.KNOB
        assert r.reg.snapshot() == before


def test_the_dispatchers_choose_and_the_one_frame_rows_stay_sliders(tmp_path, monkeypatch):
    """`any_param`, `labelled`, `height`, `labelled_h` and `inline_fader` draw a knob param as a
    knob, at a knob field's height; `slider` and the panel's one-frame-tall `_slider` and
    `half` draw it as a slider."""
    drew: list[str] = []
    real_knob, real_slider = ui_fields.knob_field, ui_fields.slider
    monkeypatch.setattr(ui_fields, "knob_field",
                        lambda panel, k, pid, *a, **kw: (drew.append(f"knob {pid}"),
                                                         real_knob(panel, k, pid, *a, **kw))[1])
    monkeypatch.setattr(ui_fields, "slider",
                        lambda panel, k, pid, *a, **kw: (drew.append(f"slider {pid}"),
                                                         real_slider(panel, k, pid, *a, **kw))[1])
    with build_rig(tmp_path) as r:
        panel = r.panel
        client = ui_client.of(panel)
        heard(client, lambda: (client.view(DEPTH), client.view(SLIDING)))   # as a frame drawn before
        assert ui_fields.height(panel, DEPTH) == ui_fields.labelled_h(panel, DEPTH) \
            == ui_fields.knob_field_h()
        assert ui_fields.height(panel, SLIDING) == ui_fields.slider_h()
        frame(panel)
        imgui.new_frame()
        imgui.begin("rows")
        ui_graph._param_row(panel, DEPTH)
        ui_graph._param_row(panel, SLIDING)
        ui_fields.inline_fader(panel, DEPTH)
        before = len(drew)
        panel._slider(DEPTH)
        panel.half(RATE)
        imgui.end()
        imgui.end_frame()
        assert drew[:before] == [f"knob {DEPTH}", f"slider {SLIDING}", f"knob {DEPTH}"]
        assert drew[before:] == []                       # `inline_slider`: a track, no field


def test_a_selected_lfo_draws_its_knobs_on_graph_and_a_desk_pick_lands_on_one(
        pane, monkeypatch):  # noqa: F811
    """GRAPH's side pane draws LFO 1's rate, depth and phase as knobs with no change to the pane;
    a desk control picked and a click on the depth knob puts the control there and moves
    nothing."""
    from support.ui_shell import _control, _learn_over

    from hyperspace import ui_desk

    r, d = pane
    seen: list[str] = []
    real = ui_fields.dial
    d.run(d.wait(1))
    node = next(n for n in ui_graph.view_of(r.panel).nodes if n.id == "lfo.1")
    ui_graph.bring_on(r.panel, node)

    def dial(panel, k, a, *rest):
        seen.append(a.id)
        return real(panel, k, a, *rest)
    monkeypatch.setattr(ui_fields, "dial", dial)
    d.run(d.wait(3))
    assert {DEPTH, RATE, PHASE} <= set(seen)
    for pid in (DEPTH, RATE, PHASE):
        x0, y0, x1, y1 = d.rect(pid)
        assert x1 - x0 == pytest.approx(2 * ui.KNOB_R) and y1 - y0 == pytest.approx(2 * ui.KNOB_R)
    lrn = _learn_over(r)
    depth = r.reg[DEPTH].base
    lrn.pick(_control("D8").source)
    d.run(d.wait(2))
    assert ui_desk.picking(r.panel) is not None
    d.run(d.click(DEPTH), d.park(), d.wait(1))
    assert lrn.control is None and r.reg[DEPTH].base == depth
    assert any(b.target == DEPTH for b in r.router.table.desk())


# ---- turns drawn as knobs in their own panes ----


def _an_endless_knob_in_the_pane(r, d, pid):
    """`pid` drawn as a knob inside the window, which wraps when a drag takes it past its end."""
    p = r.reg[pid]
    assert p.widget is Widget.KNOB and p.wrap
    x0, y0, x1, y1 = d.rect(pid)
    assert x1 - x0 == pytest.approx(2 * ui.KNOB_R) and y1 - y0 == pytest.approx(2 * ui.KNOB_R)
    assert x1 <= imgui.get_io().display_size.x
    p.set_norm(0.9)
    d.run(d.wait(1), d.turn(pid, 40, frames=8), d.park())      # a fifth of the 200 px throw
    assert p.norm == pytest.approx(0.1, abs=0.01)


def test_the_instances_phase_is_an_endless_knob_in_the_pane(tmp_path, monkeypatch):
    from support.ui_shell import instances_frame, with_instances

    from panel._1 import TALL, WIDE
    with build_rig(tmp_path) as r:
        with_instances(r.loaded_patch)
        r.panel.desk = False
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], TALL)
        d = Driver(step=lambda: instances_frame(r.panel))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_graph._state(r.panel)["side_w"] = ui_graph.SIDE_W
        r.reg["instances.1.count"].set(12)
        r.reg["instances.1.motion"].set(1)
        d.run(d.wait(4))
        _an_endless_knob_in_the_pane(r, d, "instances.1.phase")


def test_the_shapes_yaw_and_pitch_are_endless_knobs_in_the_pane(tmp_path, monkeypatch):
    from panel._1 import shape_pane
    with shape_pane(tmp_path, monkeypatch) as (r, d):
        for pid in ("shape.1.orientation.y", "shape.1.orientation.x"):
            _an_endless_knob_in_the_pane(r, d, pid)
        _, y0, _, y1 = d.rect("shape.1.scale")
        assert y1 - y0 == pytest.approx(2 * ui.KNOB_R)           # the scale is a knob too
