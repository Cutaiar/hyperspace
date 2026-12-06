"""An analyzer device on the panel: its body in GRAPH's side pane, its lanes in
the route picker by its name, and its line on SYSTEM under its interface."""

from __future__ import annotations

import json

import numpy as np
import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig

from hyperspace import devices as D
from hyperspace import ui, ui_analyzers, ui_routing
from hyperspace.audio import AudioEngine, Bus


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
    imgui.new_frame()
    imgui.set_next_window_size(imgui.ImVec2(320, 800))
    imgui.begin("pane")
    ui_analyzers.body(r.panel, r.dev)
    imgui.end()
    imgui.end_frame()


def test_the_pane_draws_an_analyzer_device_waiting_and_listening(rig):
    assert "band.scar-1.0.atk" in rig.panel.reg and "band.scar-1.gain" in rig.panel.reg
    _draw(rig)                                    # its source silent this frame: resting
    rig.bus.push(np.ones((800, 4)) * 0.2)
    rig.eng.step(1 / 60)
    assert ui_analyzers.listener_of(rig.panel, rig.dev).live
    _draw(rig)
    assert ui_analyzers.taps_words(rig.dev.io) == "scarlett:1"


def test_adding_a_band_appends_it_through_the_layout_and_keeps_every_number(rig):
    lst = rig.dev.io
    lst.chain.params[2].atk = 0.37
    assert ui_analyzers.add_band(rig.panel, lst)
    assert lst.chain.n == 7 and lst.chain.params[2].atk == 0.37
    assert "band.scar-1.6.atk" in rig.panel.reg
    assert ui_analyzers.selected(rig.panel, "scar-1", lst.chain.n) == 6
    assert json.loads(rig.panel.reg["band.scar-1.layout"].value)["bands"][-1]["q"] == 1.0
    assert ui_analyzers.remove_band(rig.panel, lst, 6)
    assert lst.chain.n == 6 and "band.scar-1.6.atk" not in rig.panel.reg
    while lst.chain.n > 1:
        lst.chain.remove_band(0)
    assert not ui_analyzers.remove_band(rig.panel, lst, 0), "the last band stays"


def test_the_route_picker_lists_an_analyzers_lanes_by_its_name(rig):
    router = rig.panel.router
    rig.eng.step(1 / 60)
    rig.eng.publish(router.sources)
    router.sources.schemes = lambda: ["lfo", "lane@scar-1"]
    router.schemes = lambda: ["lfo", "lane@scar-1"]
    got = ui_routing._sources(rig.panel, router)
    mine = [(a, w) for a, w in got if a.startswith("lane@scar-1:")]
    assert mine[0] == ("lane@scar-1:0", "kick sub") and len(mine) == 6
    assert [a for a, _ in got][:6] == [a for a, _ in mine], "an analyzer's lanes lead the list"
    assert ui_routing.analyzer_words(rig.panel, "lane@gone") == "gone"


def test_system_lists_each_analyzer_under_the_interface_it_hears():
    eng = AudioEngine()
    devs = [D.make({"role": "pad", "kind": "gamepad", "enabled": False}),
            D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett"}, D.Context(audio=eng)),
            D.make({"role": "scarlett", "kind": "audio-in", "device": "x"}, D.Context(audio=eng)),
            D.make({"role": "room", "kind": "analyzer", "source": "mic"}, D.Context(audio=eng))]
    reg = D.DeviceRegistry([], devices=devs)
    lines = ui.device_lines(reg)
    roles = [ln.split("  ·  ")[0] for ln in lines]
    assert roles == ["pad", "scarlett", f"{ui.ANALYZER_INDENT}scar-2", f"{ui.ANALYZER_INDENT}room"]


def test_two_analyzers_of_one_name_are_told_apart_and_an_unlisted_one_keeps_its_named_lanes(rig):
    from hyperspace.routing import Binding
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]],
                    "name": "kick"}, D.Context(audio=rig.eng))
    other.open()
    router = rig.panel.router
    rig.eng.step(1 / 60)
    rig.eng.publish(router.sources)
    router.schemes = lambda: ["lane", "lane@scar-1", "lane@scar-2", "lane@gone", "lfo"]
    router.table.add(Binding("lane@gone:2", "shape.1.bright", "push", 0.2))
    got = dict(ui_routing._sources(rig.panel, router))
    assert got["lane@scar-1:0"] == "kick (scar-1) sub" and got["lane@scar-2:0"] == "kick (scar-2) sub"
    labels = [w for a, w in ui_routing._sources(rig.panel, router) if a.startswith("lane@")]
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
    router = rig.panel.router
    router.table.add(Binding("lane@scar-1:2", "shape.1.speed", "push", 0.2))
    router.table.add(Binding("lane@scar-2:2", "shape.1.scale", "push", 0.2))
    rig.dev.close()                               # a device that publishes no ports: its rows still
    view = graphview.build(router.table, rig.panel.reg, router,       # leave its own node
                           D.DeviceRegistry([], devices=[rig.dev, other]))
    node_of = {p.id: n.id for n in view.nodes for p in n.ports}
    cables = {c.id: node_of[c.src_port] for c in view.cables}
    assert cables["route:lane@scar-1:2>shape.1.speed"] == "device:scar-1"
    assert cables["route:lane@scar-2:2>shape.1.scale"] == "device:scar-2"


def test_the_pane_picks_among_the_analyzers_and_selects_the_one_chosen(rig, monkeypatch):
    other = D.make({"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]],
                    "name": "snare"}, D.Context(audio=rig.eng))
    other.open()
    assert [x.id for x in ui_analyzers.listed(rig.panel)] == ["scar-1", "scar-2"]
    chosen = []
    monkeypatch.setattr(rig.panel, "select_graph_node", chosen.append)
    monkeypatch.setattr(ui, "button", lambda label, *a, **k: label == "›")
    _draw(rig)
    assert chosen == ["device:scar-2"]
    chosen.clear()
    monkeypatch.setattr(ui, "button", lambda label, *a, **k: label == "‹")
    _draw(rig)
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
    reg = rig.panel.reg
    for key in MASTER_KNOBS:
        assert reg[f"band.scar-1.{key}"].widget is Widget.KNOB, key
    for key in STRIP_KNOBS:
        assert reg[f"band.scar-1.0.{key}"].widget is Widget.KNOB, key
    for key in STRIP_SLIDERS + STRIP_SELECTS:
        assert reg[f"band.scar-1.0.{key}"].widget is Widget.SLIDER, key


def test_the_desk_analyzers_aliases_are_knobs_too_and_stay_the_params_they_were(rig):
    from hyperspace.params import Widget
    reg = rig.panel.reg
    for alias, real in (("band.ctl.gain", "band.scar-1.gain"),
                        ("band.ctl.0.atk", "band.scar-1.0.atk"),
                        ("band.sel.thr", "band.scar-1.0.thr")):
        assert reg[alias].widget is Widget.KNOB, alias
        assert rig.panel._real(reg[alias]).id == real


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


def test_a_knob_drag_on_the_pane_writes_the_analyzers_own_value(rig, monkeypatch):
    pid = "band.scar-1.0.atk"
    p = rig.panel.reg[pid]
    before = p.base
    d = _driver(rig, monkeypatch)
    d.run(d.turn(pid, 40, frames=8), d.park())
    assert p.base != before
    assert rig.dev.io.chain.params[0].atk == pytest.approx(p.get())
