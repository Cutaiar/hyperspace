"""The key wheel: which slice a point is in and what it sets, what the hub says of a pitch,
and a drag in the drawn wheel writing its own key alone, as one undo step."""

import math

import pytest
from imgui_bundle import imgui
from support.analyzer import engine
from support.local_client import local_client
from ui_driver import Driver

from hyperspace import ui_client, ui_keywheel
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_registry
from hyperspace.routespec import KEYS, NOTE_TOP
from hyperspace.routing import Bindings, Router
from hyperspace.ui import Panel, apply_style, load_fonts
from hyperspace.view import ViewState

RING = 100.0


def test_c_is_up_and_the_keys_climb_clockwise():
    r = 0.7 * RING
    for k in range(len(KEYS)):
        for lean in (-0.45, 0.0, 0.45):
            a = ui_keywheel.angle(k + lean)
            assert ui_keywheel.at(r * math.cos(a), r * math.sin(a), RING) == k
    assert ui_keywheel.at(0.0, -r, RING) == 0 and ui_keywheel.at(r, 0.0, RING) == 3
    assert ui_keywheel.at(5.0, 5.0, RING) is None, "the hub is no key's"


def test_a_slice_runs_from_nothing_at_the_hub_to_full_at_the_rim():
    hub = ui_keywheel.HUB * RING
    assert ui_keywheel.reach(0.0, hub, RING) == pytest.approx(0.0)
    assert ui_keywheel.reach((hub + RING) / 2, 0.0, RING) == pytest.approx(0.5)
    assert ui_keywheel.reach(0.0, 3 * RING, RING) == 1.0


def test_the_hub_names_the_nearest_note_and_how_far_off_it_is():
    assert ui_keywheel.named(60 / NOTE_TOP) == ("C4", 0)
    assert ui_keywheel.named(62.8 / NOTE_TOP) == ("Eb4", -20)
    assert ui_keywheel.named(0.0) is None


@pytest.fixture()
def wheel(tmp_path):
    ctx = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(400, 560)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures
    apply_style()
    load_fonts()
    audio, _ = engine()
    control, view = Control(audio), ViewState()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(view, control, audio, lib.meta_state)
    lib.attach(reg)
    Router(reg, Bindings()).table.add_modifier("keys", ("tone@horn:pitch",), reg)
    panel = Panel(control, audio, bank=lib.meta_state, registry=reg, library=lib)
    local_client(panel)
    panel.view = view
    row = {"id": "mod.1", "input": 62.8 / NOTE_TOP, "output": 0.5, "loud": 0.6}

    def frame():
        ui_client.frame(panel)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0, 0))
        imgui.set_next_window_size(imgui.ImVec2(400, 560))
        imgui.begin("wheel")
        panel._fine_frame()
        ui_keywheel.draw(panel, row)
        ui_keywheel.settings(panel, row)
        imgui.end()
        imgui.render()

    try:
        yield panel, reg, row, frame
    finally:
        imgui.destroy_context(ctx)


def test_a_drag_sets_the_slice_it_began_in_and_no_other_in_one_gesture(wheel, monkeypatch):
    panel, reg, _row, frame = wheel
    d = Driver(step=frame)
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    client = ui_client.of(panel)
    batches, send = [], client.send_batch
    monkeypatch.setattr(client, "send_batch", lambda b, *a: (batches.append(b), send(b, *a))[1])
    was = {key: reg[f"mod.1.{key}"].base for key, _ in KEYS}
    x0, y0, x1, y1 = d.rect("keywheel")
    x, y, r = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) / 2
    d.run(d.move((x + 0.5 * r, y), 2), d.press(True), d.move((x + 0.5 * r, y - 0.9 * r), 8),
          d.press(False), d.wait(4))
    now = {key: reg[f"mod.1.{key}"].base for key, _ in KEYS}
    assert now.pop("eb") == pytest.approx(1.0) and was.pop("eb") < 0.5
    assert now == was
    writes = [b for b in batches if b.commands]
    assert len({b.gesture for b in writes}) == 1
    d.run(d.move((x, y), 2), d.press(True), d.move((x, y - 0.8 * r), 4), d.press(False), d.wait(3))
    assert reg["mod.1.c"].base == was["c"], "a drag from the hub holds no slice"


@pytest.mark.parametrize("reading", [None, math.nan, 0.0, 1.0])
def test_the_wheel_draws_whatever_its_input_reads(wheel, reading):
    _panel, _reg, row, frame = wheel
    row.update(input=reading, output=reading, loud=None)
    for _ in range(3):
        frame()


def test_the_fills_edge_is_what_comes_out_at_each_pitch():
    values = tuple(k / 11 for k in range(12))
    steps, slopes = ui_keywheel.profile(values, 0.0), ui_keywheel.profile(values, 1.0)
    mid = ui_keywheel.ARC // 2
    for k in range(12):
        assert set(steps[k]) == {values[k]}, "no blend: flat to the slice's edge"
        assert slopes[k][mid] == pytest.approx(values[k])
    assert slopes[3][-1] == pytest.approx(slopes[4][0], abs=0.02), "blended, two slices meet"


def test_a_shift_drag_moves_a_slice_a_tenth_as_far_and_does_not_jump_to_the_mouse(wheel, monkeypatch):
    _panel, reg, _row, frame = wheel
    d = Driver(step=frame)
    d.record(monkeypatch.setattr)
    d.run(d.wait(3))
    was = reg["mod.1.eb"].base
    x0, y0, x1, y1 = d.rect("keywheel")
    x, y, r = (x0 + x1) / 2, (y0 + y1) / 2, (y1 - y0) / 2
    io = imgui.get_io()
    io.add_key_event(imgui.Key.mod_shift, True)
    d.run(d.move((x + 0.5 * r, y), 2), d.press(True), d.move((x + 0.7 * r, y), 8), d.press(False),
          d.wait(3))
    io.add_key_event(imgui.Key.mod_shift, False)
    ring = r - ui_keywheel.RIM_W
    want = was + 0.1 * 0.2 * r / (ring * (1 - ui_keywheel.HUB))
    assert reg["mod.1.eb"].base == pytest.approx(want, abs=0.005)


def test_a_switch_with_nothing_to_do_takes_no_click(wheel, monkeypatch):
    _panel, reg, row, frame = wheel
    d = Driver(step=frame)
    d.record(monkeypatch.setattr)
    d.run(d.wait(3), d.click("mod.1.loudness"), d.wait(3))
    assert reg["mod.1.loudness"].base
    d.run(d.click("mod.1.hold"), d.wait(3))
    assert reg["mod.1.hold"].base, "loudness already takes silence to 0"
    row["loud"] = None
    d.run(d.wait(2), d.click("mod.1.loudness"), d.click("mod.1.hold"), d.wait(3))
    assert reg["mod.1.loudness"].base, "an input that says no loudness"
    assert not reg["mod.1.hold"].base
