"""Which hardware an interface opens is each Mac's own, kept in its `devices.here.json`;
the interface's role and its analyzers stay one shared list."""

import json

from support.devicelist import on_disk

from devices._13 import macs  # noqa: F401
from hyperspace import devicelist
from hyperspace.devicelist import HERE, DeviceList

KIT = [{"role": "bh", "kind": "audio-in", "device": "BlackHole 16ch", "channels": 0, "rate": 0},
       {"role": "vox", "kind": "analyzer", "source": "bh", "taps": [[1, 0.5], [2, 0.5]], "name": "vocals"},
       {"role": "pad", "kind": "gamepad"}]


def _device(store, role):
    entries, problems, _ = store.checked()
    assert not problems
    return next(e for e in entries if e["role"] == role).get("device")


def test_one_mac_s_hardware_leaves_the_shared_entry_and_the_other_mac_alone(macs):  # noqa: F811
    root, one, two = macs
    a = DeviceList(root, one, seed=KIT)
    b = DeviceList(root, two, seed=KIT)
    b.set_device_here("bh", "Volt 276")
    a.sync()
    b.sync()
    assert _device(b, "bh") == "Volt 276"
    assert _device(a, "bh") == "BlackHole 16ch"
    assert next(e for e in on_disk(root) if e["role"] == "bh")["device"] == "BlackHole 16ch"
    assert [e["role"] for e in b.checked()[0]] == [e["role"] for e in a.checked()[0]], "same roles on both"
    b.close()
    again = DeviceList(root, two, seed=KIT)
    assert again.device_here("bh") == "Volt 276", "kept across a relaunch"
    assert _device(again, "bh") == "Volt 276"


def test_going_back_to_the_list_forgets_this_mac_s_word(macs):  # noqa: F811
    root, one, _ = macs
    store = DeviceList(root, one, seed=KIT)
    store.set_device_here("bh", "Volt 276")
    store.set_device_here("bh", None)
    assert store.device_here("bh") is None
    assert _device(store, "bh") == "BlackHole 16ch"
    store.close()
    assert "device" not in json.loads((one / HERE).read_text())


def test_removing_the_interface_drops_this_mac_s_word_for_it(macs):  # noqa: F811
    root, one, _ = macs
    store = DeviceList(root, one, seed=KIT)
    store.set_device_here("bh", "Volt 276")
    store.remove_many(["bh", "vox"])
    assert store.device_here("bh") is None


def test_a_word_for_a_role_that_is_no_interface_changes_nothing(macs):  # noqa: F811
    root, one, _ = macs
    (one / HERE).write_text(json.dumps({"schema": devicelist.HERE_SCHEMA, "on": {},
                                        "device": {"pad": "Volt 276", "bh": 7}}))
    store = DeviceList(root, one, seed=KIT)
    assert "device" not in next(e for e in store.checked()[0] if e["role"] == "pad")
    assert _device(store, "bh") == "BlackHole 16ch", "a name that isn't text is ignored"


def test_a_here_file_with_no_device_table_reads_as_before(macs):  # noqa: F811
    root, one, _ = macs
    (one / HERE).write_text(json.dumps({"schema": devicelist.HERE_SCHEMA, "on": {"pad": False}}))
    store = DeviceList(root, one, seed=KIT)
    assert store.is_on("pad") is False
    assert store.here_device == {}
