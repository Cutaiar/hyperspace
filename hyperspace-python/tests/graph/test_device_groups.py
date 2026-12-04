"""Devices as members of node groups: a group carries device entries, a spawn
lands them in the environment's device list once by role, and the interface
groups are an interface and one analyzer per input."""

from __future__ import annotations

import json

import pytest
from support.graph_groups import spawned
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import interfaces, loadable, patches, ui_graph
from hyperspace.devices import DeviceRegistry
from hyperspace.library import PATCHES

SCARLETT = interfaces.INTERFACES[0]
FL = interfaces.INTERFACES[1]


def _doc(devices, routes=()):
    return {"schema": patches.SCHEMA, "name": "kick room", "note": "", "nodes": [],
            "wires": [], "values": {}, "modifiers": [], "routes": list(routes), "desk": [],
            "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
            patches.DEVICES: devices}


KIT = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]}]
ROUTE = {"source": "lane@scar-1:0", "target": "view.bright", "op": "push", "value": 0.2}


def test_a_patch_may_carry_devices_and_says_what_is_wrong_with_one():
    assert patches.check(_doc(KIT)) == []
    bad = patches.check(_doc([{"kind": "analyzer"}, {"role": "a:b", "kind": "x"},
                              {"role": "x"}, {"role": "y", "kind": "z"}, {"role": "y", "kind": "z"}]))
    assert len(bad) == 4 and any("twice" in w for w in bad) and any("no kind" in w for w in bad)
    assert patches.read(_doc(KIT)).devices == tuple(KIT)


def test_a_spawn_hands_its_devices_to_the_environment_and_wants_nothing_they_feed():
    landing = patches.spawn(_doc(KIT, [ROUTE]), patches.Host())
    assert landing.devices == tuple(KIT)
    assert landing.group["devices"] == ["scarlett", "scar-1"] and landing.group["nodes"] == []
    assert landing.wants == {}, "the group's own analyzer feeds its route"
    assert landing.routes[0]["source"] == "lane@scar-1:0"
    assert landing.refusal is None


def test_another_unit_suffixes_every_device_and_the_rows_on_them():
    landing = patches.spawn(_doc(KIT, [ROUTE]), patches.Host(), another="b")
    assert [e["role"] for e in landing.devices] == ["scarlett-b", "scar-b-1"]
    assert landing.devices[1]["source"] == "scarlett-b"
    assert landing.routes[0]["source"] == "lane@scar-b-1:0" and landing.wants == {}
    assert KIT[1]["role"] == "scar-1", "the patch's own entries are untouched"


def test_each_device_lands_once_by_role_and_one_set_up_differently_keeps_the_environments():
    listed = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", "enabled": True},
              {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]}]
    plan = patches.device_plan(KIT, listed)
    assert plan.add == () and plan.same == ("scarlett",)
    assert list(plan.differ) == ["scar-1"] and plan.differ["scar-1"][0]["taps"] == [[2, 1.0]]
    assert "kept as this environment has them" in plan.words
    plan = patches.device_plan(KIT, [])
    assert [e["role"] for e in plan.add] == ["scarlett", "scar-1"]
    assert plan.words == "added scarlett, scar-1"
    renamed = [{**KIT[1], "name": "kick"}]
    assert patches.device_plan(renamed, [KIT[1]]).same == ("scar-1",), "a name is no set-up"


def test_a_group_of_devices_alone_stands_in_the_file():
    raw = [{"id": "group.1", "name": "Scarlett 18i20", "nodes": [],
            "devices": ["scarlett", "scar-1", "scar-1"], "open": False},
           {"id": "group.2", "name": "empty", "nodes": [], "open": False}]
    groups, notes = loadable.read_groups(raw, held=set())
    assert [g["id"] for g in groups] == ["group.1"]
    assert groups[0]["devices"] == ["scarlett", "scar-1"]
    assert notes == [loadable.GROUP_EMPTY.format(name="empty")]
    assert list(loadable.group_entry(groups[0])) == ["id", "name", "nodes", "devices", "open"]
    plain = loadable.group_entry({"id": "group.3", "name": "g", "nodes": ["lfo.1"]})
    assert "devices" not in plain, "a group with no device writes no key"


@pytest.mark.parametrize("face, n, first", [(SCARLETT, 18, "mic / line 1"), (FL, 16, "insert 1")])
def test_an_interface_group_is_the_interface_and_an_analyzer_per_input(face, n, first):
    doc = interfaces.group_doc(face)
    assert patches.check(doc) == []
    devs = doc[patches.DEVICES]
    assert devs[0] == {"role": face.role, "kind": "audio-in", "device": face.device,
                       "channels": 0, "rate": 0}
    analyzers = devs[1:]
    assert len(analyzers) == n and analyzers[0]["channel"] == first
    assert [a["role"] for a in analyzers[:2]] == [f"{face.prefix}-1", f"{face.prefix}-2"]
    assert all(a["source"] == face.role and a["taps"] == [[k, 1.0]]
               for k, a in enumerate(analyzers, start=1))
    assert interfaces.by_slug(face.slug) is face


class _Store:
    """The device list's surface a landing uses: its entries, and adopt."""

    def __init__(self, raw=()):
        self.raw = [dict(e) for e in raw]

    def adopt(self, entry):
        self.raw.append(dict(entry))
        return entry["role"]


def _registry(store, relist):
    """A device registry holding no device, over `store`, its relist counted."""
    reg = DeviceRegistry([], devices=[])
    reg.store, reg.relist = store, relist
    return reg


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    (shell_rig.lib.home / PATCHES).mkdir(exist_ok=True)
    doc = interfaces.group_doc(SCARLETT)
    (shell_rig.lib.home / PATCHES / f"{SCARLETT.slug}.json").write_text(json.dumps(doc))
    relists = []
    shell_rig.panel.devices = _registry(_Store(), lambda: relists.append(1))
    shell_rig.relists = relists
    return shell_rig


def _groups(rig):
    return rig.panel.library.loaded_patch.groups


def test_spawning_an_interface_group_lands_its_devices_once_and_the_group_on_the_canvas(rig):
    store = rig.panel.devices.store
    assert spawned(rig, SCARLETT.slug) is None
    assert [e["role"] for e in store.raw][:3] == ["scarlett", "scar-1", "scar-2"]
    assert len(store.raw) == 19 and rig.relists == [1]
    g = _groups(rig)[-1]
    assert g["name"] == "Scarlett 18i20" and g["devices"][:2] == ["scarlett", "scar-1"]
    assert "added scarlett" in ui_graph._state(rig.panel)["said"]
    # again (the other deck, tomorrow): nothing copied, the running devices left alone
    assert spawned(rig, SCARLETT.slug) is None
    assert len(store.raw) == 19 and rig.relists == [1]
    assert "already here" in ui_graph._state(rig.panel)["said"]


def test_without_a_device_list_the_devices_are_said_not_added(rig):
    rig.panel.devices = None
    assert spawned(rig, SCARLETT.slug) is None
    assert "not added" in ui_graph._state(rig.panel)["said"]
