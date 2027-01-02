# ruff: noqa: F811 -- `rig` is the headless panel fixture, taken as each test's argument
"""The tray over the page's corner: it lists the controllers, opens one's picture, and a control
dragged from a picture onto a param is what the param is on."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from imgui_bundle import imgui
from support.ui_shell import SHAPE_BODY, _learn_over, frame, rig  # noqa: F401
from ui_driver import Driver

from hyperspace import devices, ui_client, ui_ribbon, ui_tray
from hyperspace.surface import players

BRIGHT = "shape.1.bright"
DESK, PAD, HANDS = "desk", "p1", "hands"
DEVICES = {
    DESK: {"kind": "midi", "entry": {"profile": "apc40"}, "model": None, "qualifier": None},
    PAD: {"kind": "gamepad", "entry": {}, "model": None, "qualifier": "p2"},
    HANDS: {"kind": "hands", "entry": {}, "model": None, "qualifier": None}}
K1 = f"ribbon.tray.{DESK}.cc:0:48"


@pytest.fixture()
def d(rig, monkeypatch):
    imgui.get_io().display_size = imgui.ImVec2(1600, 1400)
    table = rig.router.table
    table.set_routes([])
    _learn_over(rig)
    table.midi_roles = (DESK,)
    rig.factory = {id(b) for b in table.bindings}
    held = [ui_ribbon.Held(f"controller.{r}", n, ui_ribbon.RED, role=r, kind=DEVICES[r]["kind"])
            for r, n in ((DESK, "APC40"), (PAD, "Xbox pad"), (HANDS, "Hands"))]
    monkeypatch.setattr(ui_ribbon, "controllers", lambda *_: list(held))
    monkeypatch.setattr(ui_tray, "_device", lambda _c, role: DEVICES[role])
    it = Driver(step=lambda: frame(rig.panel, SHAPE_BODY))
    it.record(monkeypatch.setattr)
    it.held = held
    it.run(it.wait(4))
    return it


def _open(d, role):
    d.run(d.click(f"ribbon.controller.{role}"), d.wait(40))


def _drag(d, a, b):
    d.run(d.reveal(b))
    at = d.centre(b)
    d.run(d.move(a), d.press(True), d.move(at, 4), d.wait(1), d.press(False), d.wait(2))


def _on(rig, pid):
    """The controls put on `pid` since the rig was built."""
    return [b.source for b in rig.router.table.bindings if b.target == pid and id(b) not in rig.factory]


def test_the_arrow_opens_the_cards_and_a_card_opens_its_controller(rig, d):
    d.run(d.click("ribbon.tray"), d.wait(40))
    assert ui_tray.is_open(rig.panel) and {f"ribbon.tray.{r}" for r in DEVICES} <= set(d.rects)
    d.run(d.click(f"ribbon.tray.{DESK}"), d.wait(40))
    assert ui_tray.is_open(rig.panel, DESK) and K1 in d.rects
    d.run(d.click("tray.back"), d.wait(4))
    assert ui_tray.is_open(rig.panel) and not ui_tray.is_open(rig.panel, DESK)
    d.run(d.click("ribbon.tray"), d.wait(4))
    assert not ui_tray.is_open(rig.panel)


def test_a_chip_clicked_opens_its_controller_and_clicked_again_shuts_the_tray(rig, d):
    _open(d, DESK)
    assert ui_tray.is_open(rig.panel, DESK) and not ui_ribbon.holding(rig.panel)
    _open(d, DESK)
    assert not ui_tray.is_open(rig.panel)


def test_the_tray_keeps_to_the_page_above_the_ribbon_in_a_small_window(rig, d):
    imgui.get_io().display_size = imgui.ImVec2(500, 320)
    _open(d, DESK)
    x0, y0, x1, _ = d.rect(K1)
    top = d.rect("ribbon.tempo.beat")[1]
    assert x0 >= 0 and y0 >= 0 and x1 <= 500
    assert max(r[3] for k, r in d.rects.items() if k.startswith(f"ribbon.tray.{DESK}.")) < top


def test_a_knob_dragged_from_the_picture_onto_a_param_is_on_it(rig, d):
    _open(d, DESK)
    _drag(d, K1, BRIGHT)
    assert _on(rig, BRIGHT) == ["cc:0:48"]
    assert ui_client.of(rig.panel).noted.startswith(f"learned {BRIGHT}")
    assert ui_tray.is_open(rig.panel, DESK) and not ui_ribbon.holding(rig.panel)


def test_while_a_control_is_held_a_param_under_the_tray_takes_the_drop(rig, d):
    _open(d, DESK)
    d.run(d.click(K1), d.wait(2))
    assert ui_ribbon.holding(rig.panel)
    d.run(d.reveal(BRIGHT))
    x, y = d.centre(BRIGHT)
    win = imgui.internal.find_window_by_name("##tray")
    imgui.get_io().display_size = imgui.ImVec2(1600, y + 200)       # the tray's corner comes up to it
    d.run(d.wait(4))
    x, y = d.centre(BRIGHT)
    assert win.pos.x < x < win.pos.x + win.size.x and win.pos.y < y < win.pos.y + win.size.y
    d.run(d.move((x, y)), d.press(True), d.press(False), d.wait(2))
    assert _on(rig, BRIGHT) == ["cc:0:48"]


def test_a_control_that_can_go_on_nothing_now_says_why_and_is_not_held(rig, d):
    _open(d, DESK)
    rig.router.table.set_layer("global")
    d.run(d.click(K1), d.wait(2))
    assert not ui_ribbon.holding(rig.panel) and ui_client.of(rig.panel).warning


def test_a_pads_button_and_its_axis_go_on_under_the_pads_own_name(rig, d):
    _open(d, PAD)
    _drag(d, f"ribbon.tray.{PAD}.pad@p2:LB", BRIGHT)
    assert _on(rig, BRIGHT) == ["pad@p2:LB"]
    _drag(d, f"ribbon.tray.{PAD}.axis@p2:LX", BRIGHT)
    assert [b.source for b in rig.router.table.routes()] == ["axis@p2:LX"]


def test_a_hands_axis_dragged_onto_a_param_drives_it(rig, d, monkeypatch):
    monkeypatch.setattr(ui_client.of(rig.panel), "hands", lambda *_: {"axes": [
        {"name": "right.y", "side": "right", "feature": "y"}]})
    _open(d, HANDS)
    _drag(d, f"ribbon.tray.{HANDS}.hand:right.y", BRIGHT)
    assert [(b.source, b.target) for b in rig.router.table.routes()] == [("hand:right.y", BRIGHT)]


def test_a_desk_with_no_picture_still_opens_with_its_name_to_drag(rig, d, monkeypatch):
    monkeypatch.setitem(DEVICES, DESK, {**DEVICES[DESK], "entry": {"profile": "generic"}})
    _open(d, DESK)
    assert K1 not in d.rects and f"ribbon.tray.whole.{DESK}" in d.rects


def test_a_learn_shows_its_controller_takes_a_click_there_and_then_shuts(rig, d):
    panel = rig.panel
    panel._arm(BRIGHT, "desk")
    ui_tray.learning(panel, DESK, BRIGHT)
    d.run(d.wait(40))
    assert ui_tray.is_open(panel, DESK)
    d.run(d.click(K1), d.wait(4))
    assert _on(rig, BRIGHT) == ["cc:0:48"]
    assert not ui_tray.is_open(panel) and not ui_ribbon.holding(panel)


def test_a_learn_let_go_shuts_the_tray_it_opened(rig, d):
    rig.panel._arm(BRIGHT, "desk")
    ui_tray.learning(rig.panel, DESK, BRIGHT)
    d.run(d.wait(3))
    rig.panel._learn("disarm")
    d.run(d.wait(3))
    assert not ui_tray.is_open(rig.panel)


def test_an_unplugged_controllers_picture_gives_way_to_the_cards(rig, d):
    _open(d, DESK)
    del d.held[0]
    d.run(d.wait(2))
    assert ui_tray.is_open(rig.panel) and not ui_tray.is_open(rig.panel, DESK)


def test_a_card_opens_on_a_still_press_away_from_its_middle(rig, d):
    d.run(d.click("ribbon.tray"), d.wait(40))
    x0, _, _, y1 = d.rect(f"ribbon.tray.{DESK}")
    d.run(d.move((x0 + 4.0, y1 - 4.0)), d.press(True), d.wait(2), d.press(False), d.wait(40))
    assert ui_tray.is_open(rig.panel, DESK)


def test_the_hands_picture_draws_with_a_hand_out_of_sight(rig, d, monkeypatch):
    client = ui_client.of(rig.panel)
    monkeypatch.setattr(client, "hands", lambda *_: {"axes": [
        {"name": f"{s}.y", "side": s, "feature": "y"} for s in ("left", "right")]})
    entry = client.entry
    monkeypatch.setattr(client, "entry", lambda sid, *a: (
        {"values": [0.4, None], "names": ["left.y", "right.y"]} if sid == "hand:*" else entry(sid, *a)))
    _open(d, HANDS)
    assert f"ribbon.tray.{HANDS}.hand:right.y" in d.rects
    assert ui_ribbon._levels(client, "hand") == [0.4, 0.0]


def test_a_control_dragged_from_the_flx4_picture_binds_its_own_address_as_14_bit(rig, d, monkeypatch):
    role = "ddj-flx4"
    rig.router.table.midi_roles = (DESK, role)
    d.held.append(ui_ribbon.Held(f"controller.{role}", "DDJ-FLX4", ui_ribbon.RED, role=role, kind="midi"))
    ctx = devices.Context(reg=rig.reg, table=rig.router.table)
    desk = devices.MidiDevice(role, {"profile": "ddj-flx4"}, ctx, io=SimpleNamespace(on=True, error=""))
    rig.api.devices = devices.DeviceRegistry(devices=[desk], ctx=ctx)
    # the entry as the engine's read gives it: the qualifier is its to say
    monkeypatch.setattr(ui_tray, "_device", lambda _c, r: players.device(desk, r) if r == role else DEVICES[r])
    d.run(d.wait(4))
    _open(d, role)
    _drag(d, f"ribbon.tray.{role}.cc@{role}:6:23", BRIGHT)
    assert _on(rig, BRIGHT) == [f"cc@{role}:6:23"]
    assert next(b.op for b in rig.router.table.bindings if b.source == f"cc@{role}:6:23") == "abs14"
