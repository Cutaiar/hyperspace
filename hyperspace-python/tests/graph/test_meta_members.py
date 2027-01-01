"""A group's meta members: a spawn lands its analyzers in the meta controller by
their ids, a respawn replaces them with the group's definition and tuning,
deleting the group takes them out (and an undo puts them back), Update patch
writes them as they run, and the registry lists them and the interface they
listen to."""

from __future__ import annotations

import json

import pytest
from support.audio import FakeStream, fake_sd  # noqa: F401
from support.graph_edit import panel_edit
from support.graph_groups import spawned
from support.ui_shell import answered, landed
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture
from support.undo import SETTLE, boot, frames

from hyperspace import devicecatalog as cat
from hyperspace import devices, groupmeta, patches, ui_graph
from hyperspace.audio import AudioEngine
from hyperspace.detected import Detector, DeviceSet
from hyperspace.library import PATCHES

EIGHTEEN = cat.Model("test-18", "an 18-input interface", "audio-in", cat.AUDIO,
                     cat.port_has("Test 18in"), "test-18", inputs=18)
TWO = {"bands": [{"f": 60.0, "q": 1.0, "curve": "rect", "name": "kick"},
                 {"f": 5000.0, "q": 1.0, "curve": "rect", "name": "hat"}]}
BAND = {"kick": {"source": "test-18", "taps": [[1, 1.0]], "name": "kick",
                 "tuning": {"gain": 0.9, "layout": TWO}},
        "vox": {"source": "test-18", "taps": [[9, 0.5], [10, 0.5]], "name": "vocals"}}
ROUTE = {"source": "lane@kick:1", "target": "shape.1.bright", "op": "push", "value": 0.2}


def _doc(analyzers=BAND, routes=()):
    return {"schema": patches.SCHEMA, "name": "full band", "note": "", "nodes": [], "wires": [],
            "values": {}, "modifiers": [], "routes": list(routes), "desk": [], "macros": {},
            "lfos": [], "envs": [], "ports": [], "layout": {}, patches.ANALYZERS: analyzers}


@pytest.fixture()
def catalog(monkeypatch):
    monkeypatch.setattr(cat, "MODELS", (*cat.MODELS, EIGHTEEN))
    monkeypatch.setattr(cat, "ROLES", cat.ROLES | {EIGHTEEN.role})


@pytest.fixture()
def rig(shell_rig, catalog):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    (shell_rig.lib.home / PATCHES / "full-band.json").write_text(json.dumps(_doc()))
    return shell_rig


def _held(rig) -> dict:
    return rig.lib.meta_state.waiting()


def test_a_group_with_analyzers_is_a_patch_and_its_spawn_wants_nothing_they_feed():
    assert patches.check(_doc()) == []
    landing = patches.spawn(_doc(routes=[ROUTE]), patches.Host())
    assert landing.analyzers == BAND and landing.group["devices"] == ["kick", "vox"]
    assert landing.wants == {}, "the group's own analyzer feeds its route"


def test_a_spawn_lands_the_analyzers_in_the_meta_controller_by_their_ids(rig):
    assert spawned(rig, "full-band") is None
    meta = rig.lib.meta_state
    assert meta.analyzers == {"kick": {"source": "test-18", "taps": [[1, 1.0]], "name": "kick"},
                              "vox": {"source": "test-18", "taps": [[9, 0.5], [10, 0.5]],
                                      "name": "vocals"}}
    assert meta.meta_groups == {"full-band": {"patch": "full-band", "members": ["kick", "vox"],
                                              "name": "full band"}}
    assert _held(rig)["band.kick.gain"] == 0.9, "its tuning waits for its device"
    assert json.loads(_held(rig)["band.kick.layout"]) == TWO
    assert "kick, vox in the meta controller" in ui_graph._state(rig.panel)["said"]
    assert meta.to_meta()["analyzers"] == meta.analyzers, "and it saves itself"


def test_spawning_over_what_is_there_replaces_it_with_the_groups_definition_and_tuning(rig):
    assert spawned(rig, "full-band") is None
    meta = rig.lib.meta_state
    meta.analyzers["kick"]["taps"] = [[3, 1.0]]
    _held(rig)["band.kick.gain"] = 0.2                  # tuned during the night
    assert spawned(rig, "full-band") is None
    assert meta.analyzers["kick"]["taps"] == [[1, 1.0]] and _held(rig)["band.kick.gain"] == 0.9
    assert "(kick, vox replaced)" in ui_graph._state(rig.panel)["said"]


def test_the_group_spawned_last_owns_an_id(catalog, tmp_path):
    r = boot(tmp_path / "home")
    groupmeta.land(r.lib, "a", {"kick": BAND["kick"], "vox": BAND["vox"]})
    groupmeta.land(r.lib, "b", {"kick": {"source": "test-18", "taps": [[2, 1.0]]}})
    assert r.lib.meta_state.meta_groups == {"a": {"patch": "a", "members": ["vox"]},
                                         "b": {"patch": "b", "members": ["kick"]}}
    assert groupmeta.remove(r.lib, "a") == ["vox"] and set(r.lib.meta_state.analyzers) == {"kick"}


def test_deleting_the_group_takes_its_analyzers_out(rig):
    assert spawned(rig, "full-band") is None
    g = rig.panel.library.loaded_patch.groups[-1]
    e = panel_edit(rig.panel, step=False)
    assert e.delete_group(g["id"]) is None
    assert rig.lib.meta_state.analyzers == {} and rig.lib.meta_state.meta_groups == {}
    assert "kick, vox left the meta controller" in e.said


def test_an_undo_of_a_delete_gives_the_analyzers_back(catalog, tmp_path):
    from hyperspace import undo
    r = boot(tmp_path / "home")
    frames(r, SETTLE)
    groupmeta.land(r.lib, "full-band", BAND)
    r.meta_undo.clear()
    undo.push_meta("delete full band's analyzers", load=True)
    groupmeta.remove(r.lib, "full-band")
    frames(r, SETTLE)
    assert r.lib.meta_state.analyzers == {}
    assert r.meta_undo.undo()
    assert set(r.lib.meta_state.analyzers) == {"kick", "vox"}
    assert r.lib.meta_state.meta_groups["full-band"]["members"] == ["kick", "vox"]


def test_update_patch_writes_the_members_as_they_run_tuning_included(rig):
    assert spawned(rig, "full-band") is None
    _held(rig)["band.kick.gain"] = 0.4
    _held(rig)["band.kick.notes"] = True
    rig.lib.meta_state.analyzers["vox"]["taps"] = [[11, 1.0]]
    g = rig.panel.library.loaded_patch.groups[-1]
    e = panel_edit(rig.panel, step=False)
    assert e.save_patch(g["id"], "full band") is None
    back = rig.lib.read_patch("full-band")
    assert back[patches.ANALYZERS]["kick"]["tuning"]["gain"] == 0.4
    assert back[patches.ANALYZERS]["kick"]["tuning"]["notes"] is True
    assert back[patches.ANALYZERS]["kick"]["tuning"]["layout"] == TWO
    assert back[patches.ANALYZERS]["vox"]["taps"] == [[11, 1.0]]
    assert patches.DEVICES not in back, "a group's meta members are its analyzers, not devices"


def test_a_group_naming_a_macs_own_name_for_a_device_is_refused_and_nothing_lands(rig):
    doc = _doc({"kick": {"source": "Scarlett 18i20 USB", "taps": [[1, 1.0]]}})
    (rig.lib.home / PATCHES / "bad.json").write_text(json.dumps(doc))
    why = answered(rig.panel, ui_graph.spawn(rig.panel, "bad", (0.0, 0.0)))
    assert why is not None and "no device role" in why
    assert rig.lib.meta_state.analyzers == {}


def test_the_engine_sources_a_group_may_name_are_the_ones_the_engine_runs():
    from hyperspace.audio import INTERNAL_SOURCES
    assert groupmeta.ENGINE_SOURCES == INTERNAL_SOURCES


def test_a_group_naming_an_interface_with_no_catalog_record_spawns_by_its_detected_role(rig):
    role = cat.role_of(cat.GENERIC[cat.AUDIO], cat.Found(cat.AUDIO, "Scarlett 18i20 USB"))
    assert role == "scarlett-18i20-usb"
    doc = _doc({"kick": {"source": role, "taps": [[1, 1.0]], "name": "kick"},
                "room": {"source": "mic", "name": "room"}})
    (rig.lib.home / PATCHES / "scarlett.json").write_text(json.dumps(doc))
    assert answered(rig.panel, ui_graph.spawn(rig.panel, "scarlett", (0.0, 0.0))) is None
    assert set(rig.lib.meta_state.analyzers) == {"kick", "room"}
    assert rig.lib.meta_state.analyzers["kick"]["source"] == role


def test_an_engine_source_needs_no_interface_entry():
    held = {"room": groupmeta.definition({"source": "mic", "name": "room"}),
            "kick": groupmeta.definition({"source": "scarlett-18i20-usb", "taps": [[1, 1.0]]})}
    got = [(e["role"], e["kind"]) for e in groupmeta.entries(held, set())]
    assert got == [("scarlett-18i20-usb", "audio-in"), ("room", "analyzer"), ("kick", "analyzer")]


def test_an_interface_with_no_catalog_record_waits_then_opens_by_its_detected_role(fake_sd):  # noqa: F811
    eng = AudioEngine()
    d = devices.make({"role": "scarlett-18i20-usb", "kind": "audio-in",
                      "device": "scarlett-18i20-usb", "catalog": True},
                     devices.Context(audio=eng))
    d.open()
    assert d.status == "lost" and d.last == "waiting for scarlett-18i20-usb"
    fake_sd.devices.append({"name": "Scarlett 18i20 USB", "max_input_channels": 18})
    d.poll(1 / 60, 0.0)
    assert d.status == "connected" and FakeStream.opened[-1].channels == 18
    assert "scarlett-18i20-usb" in eng.buses


# ---------------------------------------------------------------- listed, waiting, listening

def test_the_registry_lists_the_analyzers_and_the_interface_they_listen_to(catalog):
    held = {"kick": groupmeta.definition(BAND["kick"])}
    store = DeviceSet(Detector(None, usb=None, start=False), analyzers=lambda: held)
    entries = store.checked()[0]
    assert [(e["role"], e["kind"]) for e in entries] == [("test-18", "audio-in"), ("kick", "analyzer")]
    assert entries[0]["catalog"] is True and entries[1]["source"] == "test-18"
    assert store.look() is False
    held["vox"] = groupmeta.definition(BAND["vox"])
    assert store.look() is True, "a spawn is seen at the next look"


def test_with_no_interface_the_analyzers_wait_and_run_when_it_is_plugged_in(catalog, fake_sd):  # noqa: F811
    eng = AudioEngine()
    d = devices.make({"role": "test-18", "kind": "audio-in", "device": "test-18", "catalog": True},
                     devices.Context(audio=eng))
    d.open()
    assert d.status == "lost" and d.last == "waiting for test-18"
    fake_sd.devices.append({"name": "Test 18in USB", "max_input_channels": 18})
    d.poll(1 / 60, 0.0)
    assert d.status == "connected" and FakeStream.opened[-1].channels == 18
    assert "test-18" in eng.buses
    assert devices.find_role("test-18")["name"] == "Test 18in USB"


def test_two_macs_on_one_library_land_the_same_analyzers(catalog, tmp_path):
    one, two = boot(tmp_path / "one"), boot(tmp_path / "two")
    for r in (one, two):
        groupmeta.land(r.lib, "full-band", BAND)
    assert one.lib.meta_state.analyzers == two.lib.meta_state.analyzers
    assert set(one.lib.meta_state.analyzers) == {"kick", "vox"}


def test_a_group_picked_in_the_patch_picker_lands_its_analyzers_in_the_meta_controller(
        rig, monkeypatch):
    from hyperspace import ui_patch_picker, ui_routing
    st = ui_graph._state(rig.panel)
    ui_patch_picker.open_picker(st, (100.0, 50.0))
    monkeypatch.setattr(ui_patch_picker, "draw",
                        lambda st, panel, rows, on_pick, *a, **k: (on_pick("full-band"), "full-band")[1])
    assert ui_graph.patch_picker(rig.panel, st) == "full-band"
    landed(rig.panel)
    if ui_routing.sheet(rig.panel) is not None:
        answered(rig.panel, ui_routing.settle_sheet(rig.panel, True))
    meta = rig.lib.meta_state
    assert set(meta.analyzers) == {"kick", "vox"}
    assert meta.meta_groups["full-band"]["members"] == ["kick", "vox"]
