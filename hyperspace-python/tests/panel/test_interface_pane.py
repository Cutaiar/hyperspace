"""An interface's pane on GRAPH: its channels, its analyzers as rows (name, channels, band
patch, delete) and adding one. Every edit is a command the panel's client sends, landed
through the shared device list's own call, so it outlasts a relaunch and reaches the other
Mac."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from devices._13 import Clock, homes, lands
from support import band_presets
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import devices as D
from hyperspace import interface_map, ui_interface, ui_routing
from hyperspace.audio import AudioEngine, Bus
from hyperspace.devicelist import DeviceList
from hyperspace.surface import analyzers

NODE = "device:scarlett"
BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}
KIT = [BOARD,
       {"role": "scarlett-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]],
        "name": "kick"},
       {"role": "scarlett-2", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0], [2, 1.0]],
        "name": ""},
       {"role": "vox", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}]


def test_a_toggle_picks_a_channel_or_drops_it():
    assert ui_interface.toggled([1], 3) == [1, 3]
    assert ui_interface.toggled([1, 3], 1) == [3]
    assert ui_interface.toggled([2], 2) == []


# ---- over a real list, registry and panel ----

@pytest.fixture()
def rig(tmp_path, monkeypatch):
    root, home, _ = homes(tmp_path)
    lands(root, KIT)
    store = DeviceList(root, home, seed=[], clock=Clock())
    store.sync()
    eng = AudioEngine()
    bus = Bus(4, 48_000.0)
    eng.attach_bus("scarlett", bus)
    with build_rig(tmp_path / "lib", audio=eng) as r:
        band_presets.seed(r.lib.home, "Balanced", "Bass Engine")
        r.panel.control.library = r.lib
        reg = D.DeviceRegistry(store.checked()[0], D.Context(audio=eng), store=store)
        reg.open_all()
        face = next(d for d in reg.devices if d.role == "scarlett")
        face.bus, face.io = bus, SimpleNamespace(active=True)
        r.panel.devices = r.api.devices = reg
        r.eng, r.bus, r.store, r.reg_devices = eng, bus, store, reg
        r.panel.desk = False
        d = Driver(step=lambda: frame(r.panel, "graph"))
        d.record(monkeypatch.setattr)
        r.d = d
        r.panel.select_graph_node(NODE)
        d.run(d.wait(4))
        assert r.panel.graph_selected == NODE
        yield r


def _entry(rig, role):
    return next(e for e in rig.store.raw if e["role"] == role)


def _roles(rig):
    return [e["role"] for e in rig.store.raw]


def test_the_pane_lists_the_channels_and_a_row_per_analyzer(rig):
    d = rig.d
    for pid in ("interface.scarlett-1.name", "interface.scarlett-2.name",
                "interface.scarlett-1.ch.4", "interface.scarlett-1.remove",
                "interface.scarlett.add"):
        d.rect(pid)
    assert "interface.vox.name" not in d.rects, "an analyzer of another source is not its row"


def test_clicking_a_channel_chip_remaps_the_analyzer_and_it_stays_listed(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-1.ch.3"), d.park(), d.wait(2))
    assert _entry(rig, "scarlett-1")["taps"] == [[1, 0.5], [3, 0.5]]
    lst = rig.eng.analyzer("scarlett-1")
    assert lst is not None and [c for c, _ in lst.taps] == [1, 3]
    d.run(d.click("interface.scarlett-1.ch.1"), d.park(), d.wait(2))
    assert _entry(rig, "scarlett-1")["taps"] == [[3, 1.0]]


def test_the_last_channel_cannot_be_dropped_and_the_pane_says_why(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-1.ch.1"), d.park(), d.wait(2))
    assert _entry(rig, "scarlett-1")["taps"] == [[1, 1.0]]
    assert "at least one" in ui_interface.state(rig.panel)["said"]


def test_typing_a_name_and_pressing_enter_keeps_it_in_the_list(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-2.name"), d.wait(1), d.type("hats"), d.wait(1),
          d.key(ui_interface.imgui.Key.enter), d.wait(2))
    assert _entry(rig, "scarlett-2")["name"] == "hats"
    assert rig.eng.analyzer("scarlett-2").name == "hats"
    row = interface_map.rows(rig.store.raw, "scarlett")[1]
    assert row.name == "hats"


def test_a_name_typed_past_the_limit_is_kept_cut_and_the_pane_says_so(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-2.name"), d.wait(1), d.type("x" * 60), d.wait(1),
          d.key(ui_interface.imgui.Key.enter), d.wait(2))
    assert _entry(rig, "scarlett-2")["name"] == "x" * interface_map.NAME_MAX
    assert ui_interface.state(rig.panel)["said"] == analyzers.CUT.format(n=interface_map.NAME_MAX)


def test_two_analyzers_on_one_channel_are_said_and_not_refused(rig):
    d = rig.d
    seen = []
    real = ui_interface.imgui.text_colored
    ui_interface.imgui.text_colored = lambda c, s, *a: (seen.append(s), real(c, s, *a))[1]
    try:
        d.run(d.wait(1))
    finally:
        ui_interface.imgui.text_colored = real
    assert "shares channels with scarlett-2" in seen
    assert "shares channels with kick" in seen


def test_add_lists_a_new_analyzer_on_the_next_free_role_with_its_patch(rig):
    d = rig.d
    d.run(d.pick("interface.scarlett.newpreset", 1), d.wait(2))
    chosen = ui_interface.state(rig.panel)["preset"]["scarlett"]
    d.run(d.click("interface.scarlett.add"), d.park(), d.wait(3))
    assert _roles(rig) == ["scarlett", "scarlett-1", "scarlett-2", "vox", "scarlett-3"]
    made = _entry(rig, "scarlett-3")
    assert made["source"] == "scarlett" and made["taps"] == [[3, 1.0]]
    assert rig.eng.analyzer("scarlett-3") is not None
    assert rig.panel.control.current["scarlett-3"] == chosen
    d.rect("interface.scarlett-3.name")


def test_a_row_changes_its_patch_from_its_combo(rig):
    d = rig.d
    d.run(d.pick("interface.scarlett-1.preset", 0), d.wait(2))
    names = rig.panel.control.preset_names()
    assert rig.panel.control.current["scarlett-1"] == names[0]
    d.run(d.pick("interface.scarlett-1.preset", 1), d.wait(2))
    assert rig.panel.control.current["scarlett-1"] == names[1]


def test_the_x_asks_the_removal_question_for_that_analyzer_alone(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-2.remove"), d.park(), d.wait(2))
    sheet = ui_routing.removal_sheet(rig.panel)
    assert sheet is not None and sheet[0].roles == ("scarlett-2",)
    assert _roles(rig) == ["scarlett", "scarlett-1", "scarlett-2", "vox"]
    ui_routing.settle_removal(rig.panel, True)
    d.run(d.wait(3))
    assert _roles(rig) == ["scarlett", "scarlett-1", "vox"]
    assert "interface.scarlett-2.name" not in d.rects


def test_an_edit_reaches_the_shared_file_for_the_other_mac(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-1.ch.2"), d.park(), d.wait(2))
    rig.store.sync()
    other = DeviceList(rig.store.root, rig.store.root.parent / "two", seed=[], clock=Clock())
    other.sync()
    assert next(e for e in other.raw if e["role"] == "scarlett-1")["taps"] == [[1, 0.5], [2, 0.5]]


def test_a_lost_interface_lists_its_rows_with_no_channels_to_pick_from(rig):
    rig.reg_devices.devices[0].bus = None
    rig.d.run(rig.d.wait(2))
    assert "interface.scarlett-1.ch.1" not in rig.d.rects
    rig.d.rect("interface.scarlett-1.name")


# ---- the pane's edges ----

def _taps(rig, role, taps):
    rig.store.update(role, taps=taps)
    rig.panel.devices.relist()
    rig.d.run(rig.d.wait(3))


def test_a_channel_the_interface_lacks_is_drawn_marked_and_a_valid_pick_drops_it(rig):
    d = rig.d
    _taps(rig, "scarlett-1", [[1, 1.0], [7, 1.0]])
    d.rect("interface.scarlett-1.ch.7")
    d.run(d.click("interface.scarlett-1.ch.2"), d.park(), d.wait(2))
    assert [c for c, _ in _entry(rig, "scarlett-1")["taps"]] == [1, 2]


def test_clicking_a_missing_channel_chip_drops_it(rig):
    d = rig.d
    _taps(rig, "scarlett-1", [[1, 1.0], [7, 1.0]])
    d.run(d.click("interface.scarlett-1.ch.7"), d.park(), d.wait(2))
    assert _entry(rig, "scarlett-1")["taps"] == [[1, 1.0]]


def test_a_repeated_channel_in_a_hand_edited_entry_can_be_retapped(rig):
    d = rig.d
    _taps(rig, "scarlett-1", [[1, 1.0], [1, 1.0]])
    d.run(d.click("interface.scarlett-1.ch.2"), d.park(), d.wait(2))
    assert [c for c, _ in _entry(rig, "scarlett-1")["taps"]] == [1, 2]


def test_a_remap_keeps_the_gains_set_by_hand(rig):
    d = rig.d
    d.run(d.click("interface.scarlett-2.ch.3"), d.park(), d.wait(2))
    assert _entry(rig, "scarlett-2")["taps"] == [[1, 1.0], [2, 1.0], [3, 1.0]]


def test_an_analyzer_added_after_one_was_removed_starts_on_no_patch(rig):
    d = rig.d
    d.run(d.pick("interface.scarlett-2.preset", 0), d.wait(2))
    assert "scarlett-2" in rig.panel.control.current
    d.run(d.click("interface.scarlett-2.remove"), d.park(), d.wait(2))
    ui_routing.settle_removal(rig.panel, True)
    d.run(d.wait(3))
    assert "scarlett-2" not in rig.panel.control.current
    d.run(d.click("interface.scarlett.add"), d.park(), d.wait(3))
    assert "scarlett-2" in _roles(rig) and "scarlett-2" not in rig.panel.control.current
    assert "scarlett-2" not in rig.panel.control._landed


def test_an_analyzer_of_no_interface_is_named_on_its_own_pane(rig):
    d = rig.d
    rig.panel.select_graph_node("device:vox")
    d.run(d.wait(4))
    d.run(d.click("interface.vox.name"), d.wait(1), d.type("room"), d.wait(1),
          d.key(ui_interface.imgui.Key.enter), d.wait(2))
    assert _entry(rig, "vox")["name"] == "room"
    assert rig.eng.analyzer("vox").name == "room"


def test_with_no_device_list_the_rows_and_the_add_are_disabled(rig, monkeypatch):
    d = rig.d
    rig.panel.devices.store = None
    made = []
    for fn in ("rename", "retap", "add_analyzer"):
        monkeypatch.setattr(ui_interface, fn, lambda *a, _f=fn, **k: made.append(_f))
    monkeypatch.setattr(rig.panel.control, "load_preset", lambda *a, **k: made.append("preset"))
    d.run(d.wait(2))
    before = [dict(e) for e in rig.store.raw]
    d.run(d.click("interface.scarlett-1.ch.3"), d.park(), d.wait(2))
    d.run(d.click("interface.scarlett-1.remove"), d.park(), d.wait(2))
    d.run(d.click("interface.scarlett-1.name"), d.wait(1), d.type("zz"), d.wait(1),
          d.key(ui_interface.imgui.Key.enter), d.wait(2))
    d.run(d.pick("interface.scarlett-1.preset", 0), d.wait(2))
    assert made == [] and rig.store.raw == before
    assert "interface.scarlett.add" not in d.rects
    assert ui_routing.removal_sheet(rig.panel) is None


def test_a_name_typed_for_an_analyzer_no_longer_listed_is_forgotten(rig):
    ui_interface.state(rig.panel)["draft"]["ghost"] = "x"
    rig.d.run(rig.d.wait(2))
    assert "ghost" not in ui_interface.state(rig.panel)["draft"]


def test_rows_scrolled_out_of_the_pane_do_not_ask_whether_they_moved(rig, monkeypatch):
    for k in range(4, 22):
        rig.store.adopt(interface_map.analyzer_entry("scarlett", f"scarlett-{k}", "", (1,)))
    rig.panel.devices.relist()
    for e in rig.store.raw:
        rig.panel.control.current[e["role"]] = "Balanced"
    asked = []
    real = rig.panel.control.moved
    monkeypatch.setattr(rig.panel.control, "moved", lambda ident: (asked.append(ident), real(ident))[1])
    rig.d.run(rig.d.wait(4))          # (heights are learnt as rows are drawn)
    asked.clear()
    rig.d.run(rig.d.wait(1))
    assert len(interface_map.rows(rig.store.raw, "scarlett")) == 20
    assert len(asked) < 12, asked
