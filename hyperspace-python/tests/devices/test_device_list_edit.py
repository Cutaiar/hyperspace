"""Editing the shared device list: `update` and `remove` reach the library's file, each Mac
holds its own edit against an older copy landing over it, and the other Mac follows."""

import json

import pytest
from support.devicelist import XBOX, on_disk, roles

from devices._13 import EDGE, LIST, Clock, lands, macs  # noqa: F401
from hyperspace import devicelist
from hyperspace.devicelist import FILE, DeviceList

SCAR = {"role": "scar-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]], "name": ""}
BOARD = {"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20", "channels": 0}
FULL = [*LIST, SCAR]


def two(root, home_a, home_b, raw=FULL):
    """Two Macs on one library holding `raw`, and the clock they share."""
    lands(root, raw)
    clock = Clock()
    a = DeviceList(root, home_a, seed=[], clock=clock)
    b = DeviceList(root, home_b, seed=[], clock=clock)
    b._tmp += ".b"      # two Macs in one process would write one temp name at once
    settle(a, b)
    return a, b, clock


def settle(*stores):
    for _ in range(2):
        for s in stores:
            s.sync()


def entry(raw, role):
    return next(e for e in raw if e["role"] == role)


def raw_file(root) -> dict:
    return json.loads((root / FILE).read_text())


# ---- the calls ----

def test_update_sets_fields_of_an_entry_it_holds_and_says_so(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    assert a.update("scar-1", taps=[[2, 0.5]], name="kick") is True
    assert entry(a.raw, "scar-1")["taps"] == [[2, 0.5]]
    assert entry(a.raw, "scar-1")["name"] == "kick"


def test_update_takes_every_editable_field(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb, [BOARD, SCAR])
    assert a.update("scarlett", device="BlackHole", channels=8)
    assert a.update("scar-1", source="mic", taps=[[3, 1.0]], name="vox")
    settle(a)
    got = on_disk(root)
    assert entry(got, "scarlett")["device"] == "BlackHole" and entry(got, "scarlett")["channels"] == 8
    assert entry(got, "scar-1")["source"] == "mic"


def test_update_of_a_role_not_held_is_false_and_changes_nothing(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    before = list(a.raw)
    assert a.update("nobody", name="x") is False
    assert a.raw == before


@pytest.mark.parametrize("field", ["kind", "enabled", "light", "nonsense"])
def test_update_refuses_a_field_it_does_not_edit(macs, field):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    before = [dict(e) for e in a.raw]
    with pytest.raises(ValueError):
        a.update("scar-1", **{field: "x"})
    assert a.raw == before


def test_update_refuses_to_change_the_role(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    with pytest.raises(ValueError):
        a.update("scar-1", role="other")
    assert "scar-1" in roles(a.raw) and "other" not in roles(a.raw)


def test_remove_drops_the_entry_at_once_and_it_leaves_the_file_after_a_cycle(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    assert a.remove("apc40") is True
    assert "apc40" not in roles(a.raw)
    settle(a)
    assert "apc40" not in roles(on_disk(root))


def test_remove_of_an_absent_role_is_false(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    assert a.remove("nobody") is False
    assert a.remove("apc40") and a.remove("apc40") is False
    assert roles(a.raw) == ["pad", "p2", "scar-1"]


def test_a_removal_leaves_the_order_of_the_other_entries(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    a.remove("apc40")
    settle(a, b)
    assert roles(a.raw) == roles(b.raw) == roles(on_disk(root)) == ["pad", "p2", "scar-1"]


# ---- what the file holds ----

def test_an_update_changes_only_that_entry_and_nothing_else_in_the_file(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    before = raw_file(root)
    a.update("scar-1", taps=[[2, 0.5]])
    settle(a)
    after = raw_file(root)
    expected = json.loads(json.dumps(before))
    entry(expected["devices"], "scar-1")["taps"] = [[2, 0.5]]
    assert after == expected


def test_a_removal_changes_only_that_entry_and_nothing_else_in_the_file(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    before = raw_file(root)
    a.remove("apc40")
    settle(a)
    expected = json.loads(json.dumps(before))
    expected["devices"] = [e for e in expected["devices"] if e["role"] != "apc40"]
    assert raw_file(root) == expected


# ---- the other Mac follows ----

def test_the_other_mac_follows_a_removal_and_an_update(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    a.remove("apc40")
    a.update("scar-1", name="kick")
    settle(a, b)
    assert "apc40" not in roles(b.raw)
    assert entry(b.raw, "scar-1")["name"] == "kick"


# ---- an older copy landing over an edit ----

def test_an_older_copy_with_the_entry_does_not_bring_a_removed_one_back(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    old = (root / FILE).read_text()
    a.remove("apc40")
    settle(a, b)
    (root / FILE).write_text(old)
    settle(a, b)
    a.sync()
    assert "apc40" not in roles(a.raw)
    assert "apc40" not in roles(on_disk(root))
    assert "apc40" not in roles(b.raw)


def test_an_older_copy_with_the_old_values_has_the_update_written_back_in(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    old = (root / FILE).read_text()
    a.update("scar-1", taps=[[4, 0.25]], name="kick")
    settle(a, b)
    (root / FILE).write_text(old)
    settle(a, b)
    a.sync()
    for got in (a.raw, on_disk(root), b.raw):
        assert entry(got, "scar-1")["taps"] == [[4, 0.25]]
        assert entry(got, "scar-1")["name"] == "kick"


def test_an_edit_on_one_mac_keeps_the_other_macs_unwritten_adopt(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    role = b.adopt(XBOX)
    a.remove("apc40")
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        assert "apc40" not in roles(got)
        assert role in roles(got)


def test_a_newer_edit_from_the_other_mac_is_not_fought_after_the_hold_lapses(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, clock = two(root, ha, hb)
    a.remove("apc40")
    a.update("scar-1", name="mine")
    settle(a, b)
    clock.t += devicelist.HOLD_S + 1.0
    a.look()
    b.look()
    theirs = [dict(e) for e in on_disk(root)]
    entry(theirs, "scar-1")["name"] = "theirs"
    lands(root, [*theirs, {"role": "apc40", "kind": "midi", "port": "APC40"}])
    settle(a, b)
    assert "apc40" in roles(a.raw) and "apc40" in roles(on_disk(root))
    assert entry(a.raw, "scar-1")["name"] == "theirs"
    assert entry(on_disk(root), "scar-1")["name"] == "theirs"


def test_a_removed_role_adopted_again_comes_back_and_stays(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    role = a.adopt(EDGE)
    settle(a, b)
    assert role in roles(b.raw)
    a.remove(role)
    settle(a, b)
    gone = (root / FILE).read_text()
    assert role not in roles(on_disk(root))
    assert a.adopt(EDGE) == role
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        assert role in roles(got)
    (root / FILE).write_text(gone)
    settle(a, b)
    a.sync()
    for got in (a.raw, b.raw, on_disk(root)):
        assert role in roles(got)


def test_an_update_of_a_role_the_other_mac_removed_does_not_bring_it_back(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    b.remove("scar-1")
    b.sync()
    assert "scar-1" not in roles(on_disk(root))
    a.update("scar-1", name="late")
    settle(a, b)
    assert "scar-1" not in roles(on_disk(root))
    assert "scar-1" not in roles(a.raw)
    assert "scar-1" not in roles(b.raw)


# ---- a quit ----

def test_a_quit_writes_an_edit_not_yet_written(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    a.update("scar-1", name="kick")
    a.remove("apc40")
    a.close()
    got = on_disk(root)
    assert entry(got, "scar-1")["name"] == "kick"
    assert "apc40" not in roles(got)
