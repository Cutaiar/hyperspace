"""A group's older `devices` key: it carries device entries, and a spawn lands
them on the device store once by role. The interface groups the build writes
carry `analyzers`, one per input, on the interface's detected role.

DEBT: spawn-device-fields-beyond-an-analyzers"""

from __future__ import annotations

import json

import pytest
from support.graph_edit import panel_edit
from support.graph_groups import spawned
from support.ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import groupmeta, interfaces, loadable, patches, ui_graph
from hyperspace.devices import DeviceRegistry
from hyperspace.library import PATCHES

SCARLETT = interfaces.INTERFACES[0]
FL = interfaces.INTERFACES[1]


def _doc(devices, routes=()):
    return {"schema": patches.SCHEMA, "name": "kick room", "note": "", "nodes": [],
            "wires": [], "values": {}, "modifiers": [], "routes": list(routes), "desk": [],
            "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
            patches.DEVICES: devices}


# a group in the older form: an interface's entry and an analyzer per input
OLD_SCARLETT = {**{k: v for k, v in interfaces.group_doc(SCARLETT).items() if k != groupmeta.ANALYZERS},
                patches.DEVICES: [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20",
                                   "channels": 0, "rate": 0},
                                  *({"role": f"scar-{k}", "kind": "analyzer", "source": "scarlett",
                                     "taps": [[k, 1.0]], "name": ""} for k in range(1, 19))]}

KIT = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]]}]
ROUTE = {"source": "lane@scar-1:0", "target": "shape.1.bright", "op": "push", "value": 0.2}


def test_a_patch_may_carry_devices_and_says_what_is_wrong_with_one():
    assert patches.check(_doc(KIT)) == []
    bad = patches.check(_doc([{"kind": "analyzer"}, {"role": "a:b", "kind": "analyzer"},
                              {"role": "x"}, {"role": "y", "kind": "analyzer"},
                              {"role": "y", "kind": "analyzer"}]))
    assert len(bad) == 4 and any("twice" in w for w in bad) and any("no kind" in w for w in bad)
    pads = patches.check(_doc([{"role": "guest-pad", "kind": "gamepad", "joystick": 0}]))
    words = "devices: guest-pad is a gamepad: a group carries audio-in and analyzer devices only"
    assert pads == [words], "a controller's entry is each Mac's, never a group's"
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


def test_each_device_lands_once_by_role_and_one_set_up_differently_keeps_this_macs():
    listed = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", "enabled": True},
              {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[2, 1.0]]}]
    plan = patches.device_plan(KIT, listed)
    assert plan.add == () and plan.same == ("scarlett",)
    assert list(plan.differ) == ["scar-1"] and plan.differ["scar-1"][0]["taps"] == [[2, 1.0]]
    assert "kept as this Mac has them" in plan.words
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


@pytest.mark.parametrize("face, n, first, source", [(SCARLETT, 18, "mic / line 1", "scarlett-18i20"),
                                                     (FL, 16, "insert 1", "blackhole-16ch")])
def test_an_interface_group_is_an_analyzer_per_input_on_its_detected_role(face, n, first, source):
    doc = interfaces.group_doc(face)
    assert patches.check(doc) == [] and patches.DEVICES not in doc
    held = doc[groupmeta.ANALYZERS]
    assert groupmeta.refusals(held) == []
    assert face.source == source
    assert len(held) == n and list(held)[:2] == [f"{face.prefix}-1", f"{face.prefix}-2"]
    assert held[f"{face.prefix}-1"]["name"] == first
    assert all(a == {"source": source, "taps": [[k, 1.0]], "name": face.channels[k - 1]}
               for k, a in enumerate(held.values(), start=1))
    assert interfaces.by_slug(face.slug) is face


class _Store:
    """The device store's surface a landing uses (as `detected.DeviceSet`'s): its
    entries, and adopt."""

    def __init__(self, raw=()):
        self.raw = [dict(e) for e in raw]

    def hold(self, entry):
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
    (shell_rig.lib.home / PATCHES / f"{SCARLETT.slug}.json").write_text(json.dumps(OLD_SCARLETT))
    relists = []
    shell_rig.panel.devices = shell_rig.api.devices = _registry(_Store(), lambda: relists.append(1))
    shell_rig.relists = relists
    return shell_rig


def _groups(rig):
    return rig.panel.library.loaded_patch.groups


def test_spawning_an_older_interface_group_lands_its_devices_once_and_the_group_on_the_canvas(rig):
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
    rig.panel.devices = rig.api.devices = None
    assert spawned(rig, SCARLETT.slug) is None
    assert "not added" in ui_graph._state(rig.panel)["said"]


def test_a_group_of_devices_alone_survives_a_save_and_its_members_going(rig):
    assert spawned(rig, SCARLETT.slug) is None
    gid = _groups(rig)[-1]["id"]
    saved = rig.loaded_patch.live_groups()
    assert any(g["id"] == gid and g["devices"][0] == "scarlett" for g in saved)
    rig.loaded_patch.settle_groups()
    assert any(g["id"] == gid for g in _groups(rig))


def test_updating_a_mixed_groups_patch_keeps_its_devices(rig):
    doc = {**_doc(KIT, [{**ROUTE, "target": "acid.1.speed"}]), "name": "kick wash",
           "nodes": [{"kind": "effect", "file": "acid"}], "values": {"acid.1.on": True},
           "layout": {"render:acid.1": [0, 0]}}
    (rig.lib.home / PATCHES / "kick-wash.json").write_text(json.dumps(doc))
    assert spawned(rig, "kick-wash") is None
    g = _groups(rig)[-1]
    assert g["devices"] == ["scarlett", "scar-1"]
    e = panel_edit(rig.panel, step=False)
    store = rig.panel.devices.store
    store.raw = [{**KIT[0], "enabled": True}, {**KIT[1], "taps": [[2, 1.0]], "enabled": False}]
    assert e.save_patch(g["id"], "kick wash") is None
    back = rig.lib.read_patch("kick-wash")[patches.DEVICES]
    assert back == [KIT[0], {**KIT[1], "taps": [[2, 1.0]], "enabled": False}], \
        "the store's; an entry that is off stays off where it lands new"
    store.raw = []                                # nothing held: the patch's own stand
    assert e.save_patch(g["id"], "kick wash") is None
    assert [d["role"] for d in rig.lib.read_patch("kick-wash")[patches.DEVICES]] == \
        ["scarlett", "scar-1"]
    g["devices"] = ["scarlett", "nowhere"]
    why = e.save_patch(g["id"], "kick wash")
    assert why is not None and "nowhere" in why
