"""An interface's pane on GRAPH: its channels, its analyzers as rows (name, channels, band
patch, delete) and adding one. Every edit is the shared device list's own call, so it
outlasts a relaunch and reaches the other Mac."""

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

NODE = "device:scarlett"
BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"}
KIT = [BOARD,
       {"role": "scarlett-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]],
        "name": "kick"},
       {"role": "scarlett-2", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0], [2, 1.0]],
        "name": ""},
       {"role": "vox", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}]


# ---- what an edit calls: a stand-in list and registry ----

class Store:
    def __init__(self, raw):
        self.raw = [dict(e) for e in raw]
        self.calls = []

    def update(self, role, /, **fields):
        self.calls.append(("update", role, fields))
        return any(e["role"] == role for e in self.raw)

    def adopt(self, entry):
        self.calls.append(("adopt", entry))
        self.raw.append(entry)
        return entry["role"]


class Registry:
    def __init__(self, store):
        self.store, self.relists = store, 0

    @property
    def entries(self):
        return self.store.raw

    def relist(self):
        self.relists += 1


class Control:
    def __init__(self, ok=True):
        self.loaded, self.forgotten, self.ok = [], [], ok

    def load_preset(self, name, ident=None):
        self.loaded.append((name, ident))
        return self.ok

    def forget(self, ident):
        self.forgotten.append(ident)


def fake(raw=KIT, ok=True):
    store = Store(raw)
    audio = SimpleNamespace(analyzer=lambda role: object())
    return SimpleNamespace(devices=Registry(store), control=Control(ok), audio=audio), store


def test_a_rename_is_an_update_of_the_name_then_a_relist():
    panel, store = fake()
    assert ui_interface.rename(panel, "scarlett-1", "  snare ") is None
    assert store.calls == [("update", "scarlett-1", {"name": "snare"})]
    assert panel.devices.relists == 1


def test_a_bad_name_is_refused_in_words_and_nothing_is_written():
    panel, store = fake()
    said = ui_interface.rename(panel, "scarlett-1", "a\tb")
    assert "print" in (said or "") and store.calls == [] and panel.devices.relists == 0
    assert ui_interface.state(panel)["said"] == said


def test_a_name_is_cut_to_the_limit():
    panel, store = fake()
    ui_interface.rename(panel, "scarlett-1", "x" * 90)
    assert store.calls[0][2]["name"] == "x" * interface_map.NAME_MAX


def test_a_remap_is_an_update_of_the_taps_keeping_the_gains_that_stay():
    panel, store = fake()
    assert ui_interface.retap(panel, "scarlett-2", [2, 3], 4) is None
    assert store.calls == [("update", "scarlett-2", {"taps": [[2, 1.0], [3, 1.0]]})]


def test_a_remap_of_an_even_share_stays_even():
    panel, store = fake()
    assert ui_interface.retap(panel, "scarlett-1", [3, 1], 4) is None
    assert store.calls == [("update", "scarlett-1", {"taps": [[1, 0.5], [3, 0.5]]})]
    assert panel.devices.relists == 1


@pytest.mark.parametrize("channels, n, words", [([], 4, "at least one"), ([5], 4, "at least one"),
                                                ([1], 0, "no channels")])
def test_a_remap_the_map_refuses_is_said_and_writes_nothing(channels, n, words):
    panel, store = fake()
    assert words in ui_interface.retap(panel, "scarlett-1", channels, n)
    assert store.calls == [] and panel.devices.relists == 0


def test_a_toggle_picks_a_channel_or_drops_it():
    assert ui_interface.toggled([1], 3) == [1, 3]
    assert ui_interface.toggled([1, 3], 1) == [3]
    assert ui_interface.toggled([2], 2) == []


def test_an_add_adopts_the_next_free_role_on_the_first_untapped_channel_then_lands_the_patch():
    panel, store = fake()
    device = SimpleNamespace(role="scarlett", channels=4)
    assert ui_interface.add_analyzer(panel, device, "Balanced") == "scarlett-3"
    (kind, entry), = store.calls
    assert kind == "adopt"
    assert entry == interface_map.analyzer_entry("scarlett", "scarlett-3", "", (3,))
    assert panel.devices.relists == 1
    assert panel.control.loaded == [("Balanced", "scarlett-3")]
    assert panel.control.forgotten == ["scarlett-3"], "a new analyzer starts on no patch"


def test_an_add_takes_channel_one_when_every_channel_is_tapped_and_lands_no_patch_unasked():
    panel, store = fake()
    device = SimpleNamespace(role="scarlett", channels=2)
    ui_interface.add_analyzer(panel, device)
    assert store.calls[0][1]["taps"] == [[1, 1.0]] and panel.control.loaded == []


def test_a_name_that_is_cut_says_so_and_is_still_kept():
    panel, _ = fake()
    assert ui_interface.rename(panel, "scarlett-1", "x" * 90) is None
    assert ui_interface.state(panel)["said"] == ui_interface.CUT.format(n=interface_map.NAME_MAX)
    ui_interface.rename(panel, "scarlett-1", "short")
    assert ui_interface.state(panel)["said"] == ""


def test_a_preset_that_does_not_open_is_said():
    panel, _ = fake(ok=False)
    device = SimpleNamespace(role="scarlett", channels=4)
    ui_interface.add_analyzer(panel, device, "Balanced")
    assert "Balanced was not opened on scarlett-3" in ui_interface.state(panel)["said"]


def test_a_preset_on_an_analyzer_that_is_not_running_is_said_and_not_opened():
    panel, _ = fake()
    panel.audio = SimpleNamespace(analyzer=lambda role: None)
    assert ui_interface.land_preset(panel, "scarlett-1", "Balanced") is False
    assert "scarlett-1 is not running" in ui_interface.state(panel)["said"]
    assert panel.control.loaded == []


def test_with_no_device_list_nothing_is_edited_and_it_is_said():
    panel = SimpleNamespace(devices=SimpleNamespace(entries=KIT), control=Control())
    device = SimpleNamespace(role="scarlett", channels=4)
    assert ui_interface.add_analyzer(panel, device) is None
    assert ui_interface.rename(panel, "scarlett-1", "x") == ui_interface.NO_LIST
    assert ui_interface.retap(panel, "scarlett-1", [1], 4) == ui_interface.NO_LIST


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
        r.panel.devices = reg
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


def test_choosing_this_mac_s_hardware_is_this_mac_s_word_and_never_the_shared_entry(tmp_path):
    root, home = tmp_path / "lib", tmp_path / "home"
    root.mkdir()
    home.mkdir()
    store = DeviceList(root, home, seed=KIT)
    reg = Registry(store)
    panel = SimpleNamespace(devices=reg)
    ui_interface.set_here_device(panel, "scarlett", "Volt 276")
    assert store.device_here("scarlett") == "Volt 276"
    assert ui_interface.shared_device(panel, "scarlett") == "Scarlett 18i20"
    assert reg.relists == 1
    ui_interface.set_here_device(panel, "scarlett", "Scarlett 18i20")
    assert store.device_here("scarlett") is None, "the list's own name is no word of this Mac's"
    store.close()
