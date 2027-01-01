"""An analyzer device on the panel: its body in GRAPH's side pane, its lanes in
the route picker by its name, and its line on SYSTEM under its interface."""

from __future__ import annotations

import json
import math
from types import SimpleNamespace

import numpy as np
import pytest
from imgui_bundle import imgui, implot
from support.ui_shell import build_rig
from support.wire import heard, settled

from hyperspace import devices as D
from hyperspace import ui, ui_analyzers, ui_client, ui_routing, ui_spectrogram, undo
from hyperspace.audio import AudioEngine, Bus
from hyperspace.bandshape import F_HI, F_LO, Q_HI, Q_LO, edges
from hyperspace.routing import Binding
from hyperspace.surface import status


@pytest.fixture()
def rig(tmp_path):
    eng = AudioEngine()
    bus = Bus(4, 48_000.0)
    eng.attach_bus("scarlett", bus)
    dev = D.make({"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]],
                  "name": "kick"}, D.Context(audio=eng))
    dev.open()
    with build_rig(tmp_path, audio=eng) as r:
        r.eng, r.bus, r.dev = eng, bus, dev
        yield r


def _draw(r) -> None:
    """One frame of the pane once its reads are in, its lanes' names published
    first, as the app's frame does."""
    settled(r.panel, lambda: _frame(r))


def _frame(r) -> None:
    r.eng.publish(r.router.sources)
    imgui.new_frame()
    ui_client.frame(r.panel)
    imgui.set_next_window_size(imgui.ImVec2(320, 800))
    imgui.begin("pane")
    ui_analyzers.body(r.panel, r.dev)
    imgui.end()
    imgui.end_frame()


def _land(r) -> None:
    """What the panel's client sent, landed, as its next frame does."""
    ui_client.of(r.panel).frame()


def test_the_pane_draws_an_analyzer_device_waiting_and_listening(rig):
    assert "band.scar-1.0.atk" in rig.reg and "band.scar-1.gain" in rig.reg
    _draw(rig)                                    # its source silent this frame: resting
    rig.bus.push(np.ones((800, 4)) * 0.2)
    rig.eng.step(1 / 60)
    _land(rig)                                    # the panel reads the engine at its next frame
    assert ui_analyzers.read(rig.panel, "scar-1")["live"]
    _draw(rig)
    assert ui_analyzers.taps_words(ui_analyzers.read(rig.panel, "scar-1")) == "scarlett:1"


def test_adding_a_band_appends_it_through_the_layout_and_keeps_every_number(rig):
    lst = rig.dev.io
    lst.chain.params[2].atk = 0.37
    ui_analyzers.add_band(rig.panel, "scar-1")
    _land(rig)
    assert lst.chain.n == 7 and lst.chain.params[2].atk == 0.37
    assert "band.scar-1.6.atk" in rig.reg
    assert heard(ui_client.of(rig.panel), lambda: ui_analyzers.selected(rig.panel, "scar-1")) == 6
    assert json.loads(rig.reg["band.scar-1.layout"].value)["bands"][-1]["q"] == 1.0
    ui_analyzers.remove_band(rig.panel, "scar-1", 6)
    _land(rig)
    assert lst.chain.n == 6 and "band.scar-1.6.atk" not in rig.reg
    while lst.chain.n > 1:
        lst.chain.remove_band(0)
    ui_analyzers.remove_band(rig.panel, "scar-1", 0)
    _land(rig)
    assert lst.chain.n == 1, "the last band stays"
    assert ui_client.of(rig.panel).said == "the last band stays"


def test_a_band_patch_the_library_refuses_is_kept_as_the_clients_words(rig):
    rig.panel.control.library = None
    ui_analyzers._open(ui_client.of(rig.panel), "scar-1", "Nowhere")
    _land(rig)
    assert ui_client.of(rig.panel).said == "Nowhere was not opened on scar-1"


def test_the_route_picker_lists_an_analyzers_lanes_by_its_name(rig):
    router = rig.router
    rig.eng.step(1 / 60)
    rig.eng.publish(router.sources)
    router.sources.schemes = lambda: ["lfo", "lane@scar-1"]
    router.schemes = lambda: ["lfo", "lane@scar-1"]
    got = heard(ui_client.of(rig.panel), lambda: ui_routing._sources(rig.panel))
    mine = [(a, w) for a, w in got if a.startswith("lane@scar-1:")]
    assert mine[0] == ("lane@scar-1:0", "kick sub") and len(mine) == 6
    assert [a for a, _ in got][:6] == [a for a, _ in mine], "an analyzer's lanes lead the list"
    router.schemes = lambda: ["lfo", "lane@scar-1", "lane@gone"]
    router.table.add(Binding("lane@gone:0", "shape.1.speed", "push", 0.1))   # a row names it
    ui_client.of(rig.panel).frame()                 # the next frame's read
    gone = [w for a, w in ui_routing._sources(rig.panel) if a.startswith("lane@gone:")]
    assert gone == ["gone 0"], "an analyzer the engine does not list is named by its id"


def test_system_lists_each_analyzer_under_the_interface_it_hears():
    eng = AudioEngine()
    devs = [D.make({"role": "pad", "kind": "gamepad", "enabled": False}),
            D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett"}, D.Context(audio=eng)),
            D.make({"role": "scarlett", "kind": "audio-in", "device": "x"}, D.Context(audio=eng)),
            D.make({"role": "room", "kind": "analyzer", "source": "mic"}, D.Context(audio=eng))]
    reg = D.DeviceRegistry([], devices=devs)
    lines = status.device_lines(reg)
    roles = [ln.split("  ·  ")[0] for ln in lines]
    assert roles == ["pad", "scarlett", f"{status.ANALYZER_INDENT}scar-2", f"{status.ANALYZER_INDENT}room"]


def test_two_analyzers_of_one_name_are_told_apart_and_an_unlisted_one_keeps_its_named_lanes(rig):
    from hyperspace.routing import Binding
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]],
                    "name": "kick"}, D.Context(audio=rig.eng))
    other.open()
    router = rig.router
    rig.eng.step(1 / 60)
    rig.eng.publish(router.sources)
    router.schemes = lambda: ["lane", "lane@scar-1", "lane@scar-2", "lane@gone", "lfo"]
    router.table.add(Binding("lane@gone:2", "shape.1.bright", "push", 0.2))
    got = dict(heard(ui_client.of(rig.panel), lambda: ui_routing._sources(rig.panel)))
    assert got["lane@scar-1:0"] == "kick (scar-1) sub" and got["lane@scar-2:0"] == "kick (scar-2) sub"
    labels = [w for a, w in ui_routing._sources(rig.panel) if a.startswith("lane@")]
    assert len(labels) == len(set(labels)), "every lane its own words (and widget id)"
    assert [a for a in got if a.startswith("lane@gone:")] == ["lane@gone:0", "lane@gone:1",
                                                              "lane@gone:2"]
    assert got["lane@gone:2"] == "gone 2"


def test_a_route_from_an_analyzer_device_leaves_that_devices_own_node(rig):
    from hyperspace import graphview
    from hyperspace.routing import Binding
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]},
                   D.Context(audio=rig.eng))
    other.open()
    router = rig.router
    router.table.add(Binding("lane@scar-1:2", "shape.1.speed", "push", 0.2))
    router.table.add(Binding("lane@scar-2:2", "shape.1.scale", "push", 0.2))
    rig.dev.close()                               # a device that publishes no ports: its rows still
    view = graphview.build(router.table, rig.reg, router,       # leave its own node
                           D.DeviceRegistry([], devices=[rig.dev, other]))
    node_of = {p.id: n.id for n in view.nodes for p in n.ports}
    cables = {c.id: node_of[c.src_port] for c in view.cables}
    assert cables["route:lane@scar-1:2>shape.1.speed"] == "device:scar-1"
    assert cables["route:lane@scar-2:2>shape.1.scale"] == "device:scar-2"


def test_the_pane_picks_among_the_analyzers_and_selects_the_one_chosen(rig, monkeypatch):
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]],
                    "name": "snare"}, D.Context(audio=rig.eng))
    other.open()
    assert [x["id"] for x in heard(ui_client.of(rig.panel), lambda: ui_analyzers.listed(rig.panel))] == [
        "scar-1", "scar-2"]
    _draw(rig)                                    # the pane's reads in before a button is pressed
    chosen = []
    monkeypatch.setattr(rig.panel, "select_graph_node", chosen.append)
    monkeypatch.setattr(ui, "button", lambda label, *a, **k: label == "›")
    _frame(rig)
    assert chosen == ["device:scar-2"]
    chosen.clear()
    monkeypatch.setattr(ui, "button", lambda label, *a, **k: label == "‹")
    _frame(rig)
    assert chosen == ["device:scar-2"], "‹ wraps round to the last"


# ---- knobs ----

MASTER_KNOBS = ("gain", "dyn", "trim")
STRIP_KNOBS = ("trim", "pre", "post", "atk", "dec", "thr", "exp", "trn")
STRIP_SLIDERS = ("f", "q")
STRIP_SELECTS = ("curve", "fn", "norm")


def _driver(r, monkeypatch):
    """A driver over the pane `ui_analyzers.body` draws, finding controls by param id."""
    from ui_driver import Driver
    d = Driver(step=lambda: _draw(r))
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    return d


def test_the_drive_dynamics_trim_and_the_strips_gains_and_times_are_knobs(rig):
    from hyperspace.params import Widget
    reg = rig.reg
    for key in MASTER_KNOBS:
        assert reg[f"band.scar-1.{key}"].widget is Widget.KNOB, key
    for key in STRIP_KNOBS:
        assert reg[f"band.scar-1.0.{key}"].widget is Widget.KNOB, key
    for key in STRIP_SLIDERS + STRIP_SELECTS:
        assert reg[f"band.scar-1.0.{key}"].widget is Widget.SLIDER, key


def test_the_desk_analyzers_aliases_are_knobs_too_and_stay_the_params_they_were(rig):
    from hyperspace.params import Widget
    reg = rig.reg
    for alias, real in (("band.ctl.gain", "band.scar-1.gain"),
                        ("band.ctl.0.atk", "band.scar-1.0.atk"),
                        ("band.sel.thr", "band.scar-1.0.thr")):
        assert reg[alias].widget is Widget.KNOB, alias
        assert reg.real(reg[alias]).id == real


def test_the_pane_draws_knobs_for_them_and_sliders_for_the_rest_inside_its_width(rig, monkeypatch):
    drawn = _driver(rig, monkeypatch).rects
    knobs = [f"band.scar-1.{k}" for k in MASTER_KNOBS] + [f"band.scar-1.0.{k}" for k in STRIP_KNOBS]
    for pid in knobs:
        x0, _, x1, _ = drawn[pid]
        assert x1 - x0 == pytest.approx(2 * ui.KNOB_R), pid        # a knob, not a slider
        assert 0 <= x0 and x1 <= 320, pid
    for key in STRIP_SLIDERS:
        x0, _, x1, _ = drawn[f"band.scar-1.0.{key}"]
        assert x1 - x0 > 4 * ui.KNOB_R, key                        # a slider field's track
    rows = {}
    for pid in knobs[len(MASTER_KNOBS):]:
        rows.setdefault(round(drawn[pid][1]), []).append(pid)
    assert len(rows) < len(STRIP_KNOBS), "knobs share rows"


def test_the_note_floor_is_a_knob_there_only_while_notes_are_heard(rig, monkeypatch):
    d = _driver(rig, monkeypatch)
    assert "band.scar-1.notes" in d.rects and "band.scar-1.floor" not in d.rects
    rig.reg["band.scar-1.notes"].set(True)
    d.run(d.wait(3))
    x0, _, x1, _ = d.rects["band.scar-1.floor"]
    assert x1 - x0 == pytest.approx(2 * ui.KNOB_R)


def test_a_knob_drag_on_the_pane_writes_the_analyzers_own_value(rig, monkeypatch):
    pid = "band.scar-1.0.atk"
    p = rig.reg[pid]
    before = p.base
    d = _driver(rig, monkeypatch)
    d.run(d.turn(pid, 40, frames=8), d.park())
    assert p.base != before
    assert rig.dev.io.chain.params[0].atk == pytest.approx(p.get())


def test_a_click_on_a_pane_knob_leaves_its_value(rig, monkeypatch):
    pid = "band.scar-1.0.atk"
    p = rig.reg[pid]
    before = p.base
    d = _driver(rig, monkeypatch)
    d.run(d.reveal(pid), d.wait(2))
    x, y = d.centre(pid)
    d.run(d.move((x, y - 40)), d.wait(2))
    io = imgui.get_io()

    def press_in_the_move_frame():
        io.add_mouse_pos_event(x, y)
        io.add_mouse_button_event(0, True)
        yield
    d.run(press_in_the_move_frame(), d.wait(2))
    assert p.base == before
    d.run(d.move((x, y - 30), frames=3), d.press(False), d.park())
    assert p.base != before


# ------------------------------------------------------------- the spectrogram

def _pump(r, frames: int = 6) -> None:
    """Frames of the engine over a tone and the pane."""
    for _ in range(frames):
        r.bus.push(np.ones((800, 4)) * 0.2)
        r.eng.step(1 / 60)
        _draw(r)


def _undrawn(r) -> None:
    """A frame of the engine over a tone and of the panel's client, the pane not drawn."""
    r.bus.push(np.ones((800, 4)) * 0.2)
    r.eng.step(1 / 60)
    ui_client.frame(r.panel)


def _written(lst) -> int:
    return lst.chain._hw


def test_the_history_is_kept_only_while_the_pane_draws_the_spectrogram(rig):
    lst = rig.dev.io
    assert not lst.chain.show_history
    rig.eng.step(1 / 60)
    assert _written(lst) == 0, "nothing kept for a pane nobody has open"
    _pump(rig)
    assert lst.chain.show_history and _written(lst) > 0
    kept = _written(lst)
    for _ in range(4):                                   # the pane is not drawn
        _undrawn(rig)
    assert not lst.chain.show_history
    assert _written(lst) <= kept + 2, "a frame or two of lag at most, then no more columns"
    rest = _written(lst)
    rig.eng.step(1 / 60)
    assert _written(lst) == rest


def test_only_the_analyzer_whose_pane_is_drawn_keeps_its_history(rig):
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]},
                   D.Context(audio=rig.eng))
    other.open()
    _pump(rig)
    assert rig.dev.io.chain.show_history and not other.io.chain.show_history
    assert _written(other.io) == 0 and _written(rig.dev.io) > 0


def test_the_pane_draws_its_spectrogram_without_an_engine(tmp_path):
    with build_rig(tmp_path) as r:
        r.panel.audio = None
        imgui.new_frame()
        imgui.begin("pane")
        ui_analyzers.body(r.panel, SimpleNamespace(role="x", status="gone"))
        imgui.end()
        imgui.end_frame()


def test_the_pane_draws_the_spectrogram_of_every_analyzer_in_turn(rig):
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]},
                   D.Context(audio=rig.eng))
    other.open()
    for dev in (rig.dev, other, rig.dev, rig.dev, rig.dev):
        rig.eng.step(1 / 60)
        rig.eng.publish(rig.router.sources)
        imgui.new_frame()
        ui_client.frame(rig.panel)
        imgui.begin("pane")
        ui_analyzers.body(rig.panel, dev)
        imgui.end()
        imgui.end_frame()
    assert rig.dev.io.chain.show_history and not other.io.chain.show_history


class _Plot:
    """Where the spectrogram's plot sits in pixels, noted as its handles draw."""

    def __init__(self, monkeypatch):
        self.size = None
        real = ui_spectrogram._handles

        def spy(panel, bands, sel):
            self.pos, self.size = implot.get_plot_pos(), implot.get_plot_size()
            y1 = implot.plot_to_pixels(implot.Point(-1.0, math.log2(100.0))).y
            y2 = implot.plot_to_pixels(implot.Point(-1.0, math.log2(1600.0))).y
            self.y1, self.slope = y1, (y2 - y1) / 4.0
            return real(panel, bands, sel)
        monkeypatch.setattr(ui_spectrogram, "_handles", spy)

    def y(self, f: float) -> float:
        return self.y1 + (math.log2(f) - math.log2(100.0)) * self.slope

    def x(self, frac: float = 0.4) -> float:
        return self.pos.x + frac * self.size.x


def _plotted(r, monkeypatch):
    from ui_driver import Driver
    plot = _Plot(monkeypatch)
    d = Driver(step=lambda: _draw(r))
    d.run(d.wait(3))
    assert plot.size is not None, "the pane drew a plot"
    return d, plot


def test_dragging_a_band_edge_writes_that_bands_f_and_q_and_is_one_undo_step(rig, monkeypatch):
    from hyperspace.deck import DeviceStacks
    stacks = DeviceStacks(rig.reg, rig.eng, rig.panel.control)
    clock = [100.0]

    def settle():
        for _ in range(3):
            clock[0] += undo.SETTLE_S
            stacks.tick(clock[0])
    stacks.tick(clock[0])
    try:
        reg = rig.reg
        lst = rig.dev.io
        sel = ui_analyzers.selected(rig.panel, "scar-1")
        f, q = reg[f"band.scar-1.{sel}.f"], reg[f"band.scar-1.{sel}.q"]
        was = (f.base, q.base)
        lo, hi = edges(*was)
        d, plot = _plotted(rig, monkeypatch)
        d.run(d.move((plot.x(), plot.y(hi)), frames=2), d.wait(2), d.press(True),
              d.move((plot.x(), plot.y(hi * 1.6)), frames=6), d.press(False), d.park())
        assert (f.base, q.base) != was
        lo2, hi2 = edges(f.base, q.base)
        assert lo2 == pytest.approx(lo, rel=0.02), "the other edge stays"
        assert hi2 == pytest.approx(hi * 1.6, rel=0.08)
        assert lst.chain.spec[sel].f == pytest.approx(f.get())
        settle()
        stack = stacks.stacks["scar-1"]
        assert len(stack.stack) == 1, "the whole drag is one step"
        assert stack.undo()
        assert (f.base, q.base) == pytest.approx(was)
    finally:
        for role in list(stacks.stacks):
            undo.install_device(role, None)


def test_dragging_the_centre_line_moves_f_and_keeps_q(rig, monkeypatch):
    reg = rig.reg
    sel = ui_analyzers.selected(rig.panel, "scar-1")
    f, q = reg[f"band.scar-1.{sel}.f"], reg[f"band.scar-1.{sel}.q"]
    f0, q0 = f.base, q.base
    d, plot = _plotted(rig, monkeypatch)
    d.run(d.move((plot.x(), plot.y(f0)), frames=2), d.wait(2), d.press(True),
          d.move((plot.x(), plot.y(f0 * 1.5)), frames=6), d.press(False), d.park())
    assert f.base == pytest.approx(f0 * 1.5, rel=0.08) and q.base == pytest.approx(q0)


def test_clicking_the_map_selects_the_band_under_it_and_a_drag_does_not(rig, monkeypatch):
    lst = rig.dev.io
    reg = rig.reg
    rig.panel.control.sel["scar-1"] = 0
    specs = [edges(*(reg[f"band.scar-1.{i}.{k}"].base for k in "fq")) for i in range(lst.chain.n)]
    f = 9000.0
    target = ui_spectrogram.band_under(specs, f)
    assert target not in (None, 0)
    d, plot = _plotted(rig, monkeypatch)
    before = {k: reg[k].base for k in reg.ids() if k.startswith("band.scar-1.")}
    d.run(d.move((plot.x(0.2), plot.y(f)), frames=2), d.wait(2), d.press(True), d.press(False),
          d.park())
    assert ui_analyzers.selected(rig.panel, "scar-1") == target
    assert {k: reg[k].base for k in reg.ids() if k.startswith("band.scar-1.")} == before, \
        "a click writes no param"


def test_a_box_dragged_on_the_map_fits_the_selected_band_to_its_height(rig, monkeypatch):
    reg = rig.reg
    sel = ui_analyzers.selected(rig.panel, "scar-1")
    d, plot = _plotted(rig, monkeypatch)
    d.run(d.move((plot.x(0.3), plot.y(3000.0)), frames=2), d.wait(2), d.press(True),
          d.move((plot.x(0.6), plot.y(6000.0)), frames=6), d.press(False), d.park())
    f, q = reg[f"band.scar-1.{sel}.f"].base, reg[f"band.scar-1.{sel}.q"].base
    lo, hi = edges(f, q)
    assert (lo, hi) == pytest.approx((3000.0, 6000.0), rel=0.1)


def test_a_box_drag_does_not_retune_a_band_the_pane_moved_to_mid_drag(rig, monkeypatch):
    reg = rig.reg
    lst = rig.dev.io
    sel = ui_analyzers.selected(rig.panel, "scar-1")
    other = (sel + 1) % lst.chain.n
    d, plot = _plotted(rig, monkeypatch)
    before = {k: reg[k].base for k in reg.ids() if k.startswith("band.scar-1.")}
    d.run(d.move((plot.x(0.3), plot.y(3000.0)), frames=2), d.wait(2), d.press(True),
          d.move((plot.x(0.5), plot.y(5000.0)), frames=3))
    rig.panel.control.sel["scar-1"] = other
    d.run(d.move((plot.x(0.6), plot.y(6000.0)), frames=3), d.press(False), d.park())
    assert {k: reg[k].base for k in reg.ids() if k.startswith("band.scar-1.")} == before


def test_the_geometry_of_edges_and_boxes():
    f, q = ui_spectrogram.fit_box(1000.0, 4000.0)
    assert f == pytest.approx(2000.0) and edges(f, q) == pytest.approx((1000.0, 4000.0))
    assert ui_spectrogram.fit_box(4000.0, 1000.0) == (f, q), "either order"
    assert ui_spectrogram.fit_box(1000.0, 1000.5)[1] == Q_HI, "a sliver is a line"
    f, q = ui_spectrogram.drag_edge(500.0, "hi", 8000.0)
    assert edges(f, q) == pytest.approx((500.0, 8000.0))
    f2, q2 = ui_spectrogram.drag_edge(500.0, "hi", 100.0)
    lo, hi = edges(f2, q2)
    assert lo == pytest.approx(500.0) and hi > 500.0, "an edge does not cross the other"
    assert ui_spectrogram.clamp_fq(1.0, 1e6) == (F_LO, Q_HI)
    assert ui_spectrogram.band_under([(100, 800), (200, 400), (1000, 2000)], 300.0) == 1
    assert ui_spectrogram.band_under([(100, 800)], 5000.0) is None


@pytest.mark.parametrize("which", ["lo", "hi"])
def test_an_edge_dragged_past_a_limit_leaves_the_other_where_it_was(which):
    lo0, hi0 = 4000.0, 14000.0
    fixed, start = (hi0, lo0) if which == "lo" else (lo0, hi0)
    for target in (1.0, 20.0, 100.0, 20000.0, 1e6, start):
        f, q = ui_spectrogram.drag_edge(fixed, which, target)
        lo, hi = edges(f, q)
        assert (hi if which == "lo" else lo) == pytest.approx(fixed, rel=1e-9)
        assert F_LO <= f <= F_HI and Q_LO <= q <= Q_HI
        assert hi > lo
    f, q = ui_spectrogram.drag_edge(fixed, which, start)
    assert edges(f, q) == pytest.approx((lo0, hi0), rel=1e-9)


def test_the_widest_and_narrowest_bands_an_edge_drag_allows():
    f, q = ui_spectrogram.drag_edge(4000.0, "lo", 1.0)
    assert q == pytest.approx(Q_LO, rel=1e-6) and edges(f, q)[1] == pytest.approx(4000.0)
    f, q = ui_spectrogram.drag_edge(4000.0, "hi", 4000.0)
    assert q == pytest.approx(Q_HI, rel=1e-6) and edges(f, q)[0] == pytest.approx(4000.0)
    f, q = ui_spectrogram.drag_edge(19000.0, "hi", 1e6)
    assert f <= F_HI and edges(f, q)[0] == pytest.approx(19000.0)


def test_dragging_an_edge_past_the_limit_and_back_restores_the_band(rig, monkeypatch):
    reg = rig.reg
    sel = ui_analyzers.selected(rig.panel, "scar-1")
    f, q = reg[f"band.scar-1.{sel}.f"], reg[f"band.scar-1.{sel}.q"]
    f0, q0 = ui_spectrogram.centre_q(4000.0, 14000.0)
    f.set_value(f0)
    q.set_value(q0)
    d, plot = _plotted(rig, monkeypatch)
    d.run(d.move((plot.x(), plot.y(4000.0)), frames=2), d.wait(2), d.press(True),
          d.move((plot.x(), plot.y(100.0)), frames=8))
    lo, hi = edges(f.base, q.base)
    assert q.base == pytest.approx(Q_LO) and hi == pytest.approx(14000.0, rel=1e-6)
    d.run(d.move((plot.x(), plot.y(4000.0)), frames=8), d.press(False), d.park())
    lo, hi = edges(f.base, q.base)
    assert hi == pytest.approx(14000.0, rel=1e-6) and lo == pytest.approx(4000.0, rel=0.08)


def test_the_history_is_max_pooled_and_turned_the_way_the_heat_map_reads():
    spec = np.zeros((4, 4), dtype=np.float32)
    spec[0, 3] = 5.0                              # oldest column, highest frequency
    m = ui_spectrogram.pooled(spec, 2)
    assert m.shape == (2, 2) and m[0, 0] == 5.0 and m.sum() == 5.0
    assert m.dtype == np.float32
