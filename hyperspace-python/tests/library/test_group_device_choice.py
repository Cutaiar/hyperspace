"""A group's device member the environment lists set up differently: the
spawn's sheet asks per device whether the environment's or the group's
setup stands; the environment's is the answer unless the group's is chosen."""

from __future__ import annotations

import json

import pytest
from devices._13 import Clock, homes, lands
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import devicelist, patches, ui_graph, ui_routing
from hyperspace.devicelist import FILE, DeviceList
from hyperspace.devices import DeviceRegistry
from hyperspace.library import PATCHES

KIT = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]},
       {"role": "scar-2", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]}]
OTHER_TAPS = [[3, 1.0]]


def _doc(devices):
    return {"schema": patches.SCHEMA, "name": "kick room", "note": "", "nodes": [],
            "wires": [], "values": {}, "modifiers": [], "routes": [], "desk": [],
            "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
            patches.DEVICES: devices}


class _Store:
    """The device list's surface a landing uses: its entries, adopt, update."""

    def __init__(self, raw=()):
        self.raw = [dict(e) for e in raw]
        self.updates = []

    def adopt(self, entry):
        self.raw.append(dict(entry))
        return entry["role"]

    def update(self, role, /, **fields):
        have = next((e for e in self.raw if e["role"] == role), None)
        if have is None:
            return False
        self.updates.append((role, fields))
        have.update(fields)
        return True


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    (shell_rig.lib.home / PATCHES / "kick-room.json").write_text(json.dumps(_doc(KIT)))
    reg = DeviceRegistry([], devices=[])
    reg.store = _Store()
    shell_rig.relists = []
    reg.relist = lambda: shell_rig.relists.append(1)
    shell_rig.panel.devices = shell_rig.api.devices = reg
    return shell_rig


def _listed(rig, **changes):
    """The environment already lists the kit, scar-1 with `changes`."""
    rig.panel.devices.store.raw = [dict(e) for e in KIT]
    rig.panel.devices.store.raw[1].update(changes)
    return rig.panel.devices.store


def _roles(store):
    return {e["role"]: e for e in store.raw}


def test_the_plan_names_what_differs_and_the_group_s_own_fields_but_the_name():
    listed = [{**KIT[1], "taps": OTHER_TAPS, "name": "kick", "enabled": False}]
    plan = patches.device_plan([{**KIT[1], "name": "snare"}], listed)
    assert plan.differing("scar-1") == ({"taps": OTHER_TAPS}, {"taps": [[1, 1.0]]})
    assert plan.fields("scar-1") == {"taps": [[1, 1.0]]}
    assert list(plan.offered) == ["scar-1"]
    assert plan.words_for(["scar-1"]) == "scar-1 set up differently here: now as the group has them"
    assert "kept as this environment has them" in plan.words_for()


def test_a_group_silent_on_a_field_makes_no_difference_and_one_off_the_list_is_no_choice():
    listed = [{**KIT[1], "device": "Scarlett"}]
    silent = {k: v for k, v in KIT[1].items() if k != "taps"}
    assert patches.device_plan([silent], [{**KIT[1], "taps": OTHER_TAPS}]).same == ("scar-1",)
    plan = patches.device_plan([{**KIT[1], "kind": "other"}], listed)
    assert list(plan.differ) == ["scar-1"] and plan.offered == {}
    assert "kept as this environment has them" in plan.words_for()


def test_the_fields_a_group_may_set_are_the_device_list_s_editable_ones():
    assert patches.DEVICE_FIELDS == devicelist.EDITABLE


def test_a_respawn_over_other_taps_asks_and_the_environment_s_stands_by_default(rig):
    store = _listed(rig, taps=OTHER_TAPS)
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    sheet = ui_routing.sheet(rig.panel)
    assert sheet is not None, "a device set up differently is asked, not decided"
    assert list(ui_routing.device_differs(rig.panel, sheet[0])) == ["scar-1"]
    assert sheet[1]["scar-1"] == "preset"
    assert ui_routing.settle_sheet(rig.panel, True) is None
    assert store.updates == [] and _roles(store)["scar-1"]["taps"] == OTHER_TAPS
    assert "kept as this environment has them" in ui_graph._state(rig.panel)["said"]


def test_choosing_the_group_s_takes_its_fields_and_leaves_the_other_entries(rig):
    store = _listed(rig, taps=OTHER_TAPS)
    before = {r: dict(e) for r, e in _roles(store).items() if r != "scar-1"}
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    ui_routing.choose_device(rig.panel, "scar-1", "patch")
    assert ui_routing.settle_sheet(rig.panel, True) is None
    assert store.updates == [("scar-1", {"taps": [[1, 1.0]]})]
    assert _roles(store)["scar-1"]["taps"] == [[1, 1.0]]
    assert {r: e for r, e in _roles(store).items() if r != "scar-1"} == before
    assert rig.relists == [1]
    assert "now as the group has them" in ui_graph._state(rig.panel)["said"]


def test_each_device_is_answered_on_its_own(rig):
    store = _listed(rig, taps=OTHER_TAPS)
    store.raw[2]["taps"] = OTHER_TAPS
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    ui_routing.choose_device(rig.panel, "scar-2", "patch")
    assert ui_routing.settle_sheet(rig.panel, True) is None
    assert _roles(store)["scar-1"]["taps"] == OTHER_TAPS
    assert _roles(store)["scar-2"]["taps"] == [[2, 1.0]]


def test_take_all_leaves_the_devices_at_the_environment_s(rig):
    _listed(rig, taps=OTHER_TAPS)
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    sheet = ui_routing.sheet(rig.panel)
    assert sheet is not None
    ui_routing.keep_all(rig.panel, "patch")
    assert sheet[1]["scar-1"] == "preset", "the shared list changes only by its own row"
    ui_routing.choose_device(rig.panel, "scar-1", "patch")
    ui_routing.keep_all(rig.panel, "preset")
    assert sheet[1]["scar-1"] == "patch", "a device's own answer stands"


def test_a_difference_the_group_cannot_apply_keeps_the_environment_s_with_no_sheet(rig):
    store = _listed(rig, kind="other")
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    assert ui_routing.sheet(rig.panel) is None
    assert store.updates == []
    assert "kept as this environment has them" in ui_graph._state(rig.panel)["said"]


def test_cancelling_the_sheet_changes_no_device(rig):
    store = _listed(rig, taps=OTHER_TAPS)
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    ui_routing.choose_device(rig.panel, "scar-1", "patch")
    ui_routing.settle_sheet(rig.panel, False)
    assert store.updates == [] and _roles(store)["scar-1"]["taps"] == OTHER_TAPS


def test_a_role_the_environment_lacks_is_added_with_no_question(rig):
    store = rig.panel.devices.store
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    assert ui_routing.sheet(rig.panel) is None
    assert [e["role"] for e in store.raw] == ["scarlett", "scar-1", "scar-2"]
    assert rig.relists == [1]


def test_the_same_setup_shows_no_question_and_changes_nothing(rig):
    store = _listed(rig)
    store.raw[1]["name"] = "kick"            # a name is no set-up
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    assert ui_routing.sheet(rig.panel) is None
    assert store.updates == [] and rig.relists == []
    assert "already here" in ui_graph._state(rig.panel)["said"]


# ---- over a real device list ----

def _real(rig, tmp_path, listed):
    root, home, _ = homes(tmp_path)
    lands(root, listed)
    store = DeviceList(root, home, seed=[], clock=Clock())
    store.sync()
    rig.panel.devices.store = store
    return root, store


def _disk(root):
    return {e["role"]: e for e in json.loads((root / FILE).read_text())["devices"]}


def _settle(store):
    for _ in range(6):
        store.sync()


def test_the_group_s_taps_reach_the_file_and_the_entry_keeps_its_name(rig, tmp_path):
    listed = [{**e, "name": "mine"} for e in KIT]
    listed[1]["taps"] = OTHER_TAPS
    root, store = _real(rig, tmp_path, listed)
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    ui_routing.choose_device(rig.panel, "scar-1", "patch")
    assert ui_routing.settle_sheet(rig.panel, True) is None
    _settle(store)
    assert _disk(root)["scar-1"]["taps"] == [[1, 1.0]] and _disk(root)["scar-1"]["name"] == "mine"
    assert _disk(root)["scar-2"] == listed[2]
    assert "now as the group has them" in ui_graph._state(rig.panel)["said"]


def test_the_default_leaves_a_real_list_and_its_file_alone(rig, tmp_path):
    listed = [dict(e) for e in KIT]
    listed[1]["taps"] = OTHER_TAPS
    root, store = _real(rig, tmp_path, listed)
    before = (root / FILE).read_text()
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    assert ui_routing.settle_sheet(rig.panel, True) is None
    _settle(store)
    assert (root / FILE).read_text() == before
    assert rig.relists == []


def test_a_take_that_changes_nothing_is_not_claimed(rig):
    store = _listed(rig, taps=OTHER_TAPS)
    store.update = lambda role, /, **fields: True
    assert ui_graph.spawn(rig.panel, "kick-room") is None
    ui_routing.choose_device(rig.panel, "scar-1", "patch")
    assert ui_routing.settle_sheet(rig.panel, True) is None
    said = ui_graph._state(rig.panel)["said"]
    assert "now as the group has them" not in said and rig.relists == []
