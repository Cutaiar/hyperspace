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
    settle(a, b)
    return a, b, clock


def settle(*stores, rounds=8):
    """Sync rounds until the file and every store's list stop changing."""
    last = None
    for _ in range(rounds):
        for st in stores:
            st.sync()
        now = ((root_of(stores[0]) / FILE).read_text(), [json.dumps(st.raw) for st in stores])
        if now == last:
            return
        last = now


def root_of(store):
    return store.root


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


def test_remove_many_is_one_edit_the_other_mac_reads_whole(macs):  # noqa: F811
    root, ha, hb = macs
    raw = [*LIST, BOARD, SCAR, {**SCAR, "role": "scar-2"}]
    a, b, _ = two(root, ha, hb, raw)
    assert a.remove_many(["scar-1", "nobody", "scarlett", "scar-2", "scar-1"]) == [
        "scar-1", "scarlett", "scar-2"]
    assert roles(a.raw) == roles(LIST)
    settle(a, b)
    assert roles(on_disk(root)) == roles(b.raw) == roles(LIST)
    assert a.remove_many(["scar-1"]) == []


def test_a_file_that_still_lists_what_remove_many_dropped_has_it_dropped_again(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb, [*LIST, BOARD, SCAR])
    a.remove_many(["scarlett", "scar-1"])
    b.sync()
    settle(a, b)
    assert "scarlett" not in roles(a.raw) and "scar-1" not in roles(a.raw)
    assert "scarlett" not in roles(on_disk(root))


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


# ---- two Macs that disagree ----

def count_writes(root):
    """A counter of the file's rewrites: its content changes, seen between syncs."""
    seen = []

    def watch():
        text = (root / FILE).read_text()
        if not seen or seen[-1] != text:
            seen.append(text)
        return len(seen)
    return watch


def test_conflicting_updates_of_one_field_stop_taking_turns(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    watch = count_writes(root)
    watch()
    a.update("scar-1", name="mine")
    b.update("scar-1", name="theirs")
    for _ in range(12):
        for st in (a, b):
            st.sync()
            st.look()
        watch()
    before = watch()
    for _ in range(4):
        for st in (a, b):
            st.sync()
            st.look()
    assert watch() == before
    assert entry(a.raw, "scar-1")["name"] == entry(b.raw, "scar-1")["name"] == \
        entry(on_disk(root), "scar-1")["name"]
    assert before <= 2 * (devicelist.EDIT_FIGHTS + 2)


def test_a_removal_against_an_adopt_stops_taking_turns(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    role = b.adopt(EDGE)
    settle(a, b)
    assert a.remove(role)
    watch = count_writes(root)
    watch()
    for _ in range(12):
        for st in (a, b):
            st.sync()
            st.look()
        watch()
    before = watch()
    for _ in range(4):
        for st in (a, b):
            st.sync()
            st.look()
    assert watch() == before
    assert roles(a.raw) == roles(b.raw) == roles(on_disk(root))
    assert before <= 2 * (devicelist.EDIT_FIGHTS + 2)


# ---- remove, adopt, update ----

def test_an_update_after_remove_and_adopt_keeps_the_removal(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    role = a.adopt(EDGE)
    settle(a, b)
    old = (root / FILE).read_text()
    a.remove(role)
    settle(a, b)
    assert a.adopt(EDGE) == role
    assert a.update(role, name="fresh")
    stale = json.loads(old)                 # a stale file still listing the old entry
    entry(stale["devices"], role)["light"] = "#00ff00"
    (root / FILE).write_text(json.dumps(stale))
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        assert role in roles(got)
        assert entry(got, role).get("name") == "fresh"
        assert "light" not in entry(got, role)


def test_a_removed_controller_does_not_leave_its_off_for_the_next(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb)
    role = a.adopt(EDGE)
    a.set_here(role, False)
    a.remove(role)
    assert a.adopt(EDGE) == role
    assert a.is_on(role)


def test_an_update_made_while_an_adopt_is_being_written_is_written_after(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb)
    role = a.adopt(EDGE)
    settle(a, b)
    a.remove(role)
    settle(a, b)
    a._asked = True                         # (no cycle of its own: the test runs one by hand)
    assert a.adopt(EDGE) == role
    stale = devicelist._cycle(a.path, a.root, a._job(), "stale.tmp")
    assert a.update(role, name="fresh")
    a._landed(stale)
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        assert entry(got, role).get("name") == "fresh"


# ---- an entry adopted ----

def pad(role, name="", controller="any"):
    """A gamepad entry under `role` for `controller`, its name `name`."""
    return {"role": role, "kind": "gamepad", "controller": controller, "name": name}


def desk(role, name, port):
    """A generic MIDI desk entry under `role` on `port` (one no list holds), its name `name`."""
    return {"role": role, "kind": "midi", "profile": "generic", "port": port, "name": name}


def test_an_adopted_entry_reaches_the_file_and_the_other_mac_and_can_be_edited(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb, list(LIST))
    made = pad("stick", "kick")
    assert a.adopt(made) == "stick"
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        assert entry(got, "stick") == made
    assert b.update("stick", name="snare")
    settle(a, b)
    assert entry(a.raw, "stick")["name"] == "snare"
    assert entry(on_disk(root), "stick")["name"] == "snare"


def test_two_macs_adopting_one_role_at_once_each_keep_theirs_under_distinct_roles(macs):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb, list(LIST))
    first = a.adopt(desk("stick", "a", "Desk A"))
    second = b.adopt(desk("stick", "b", "Desk B"))
    assert first == second == "stick"
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        mine = [e for e in got if e.get("name") in ("a", "b")]
        assert sorted(e["name"] for e in mine) == ["a", "b"]
        assert len({e["role"] for e in mine}) == 2


def test_an_adopted_entry_of_a_role_held_takes_the_next_free_one(macs):  # noqa: F811
    root, ha, hb = macs
    a, _, _ = two(root, ha, hb, [*LIST, SCAR])
    assert a.adopt(pad("scar-1")) == "scar-1-2"


def test_a_write_of_the_other_mac_over_ours_of_one_length_is_read_again(macs, monkeypatch):  # noqa: F811
    root, ha, hb = macs
    a, b, _ = two(root, ha, hb, list(LIST))
    before = on_disk(root)
    a._asked = b._asked = True              # (no cycle of their own: the test runs them by hand)
    a.adopt(desk("stick", "a", "Desk A"))
    b.adopt(desk("stick", "b", "Desk B"))
    job_a, job_b = a._job(), b._job()
    real_put, real_read = devicelist._put, devicelist._read
    ran = {}

    def put_then_theirs(path, text, tmp=None, **more):
        real_put(path, text, tmp, **more)
        if path.name == FILE and not ran:   # the other Mac read the file before ours, wrote after
            ran["b"] = True
            monkeypatch.setattr(devicelist, "_read", lambda p, r: ([dict(e) for e in before],
                                                                    devicelist._OK, ""))
            ran["seen"] = devicelist._cycle(b.path, b.root, job_b, "b.tmp")
            monkeypatch.setattr(devicelist, "_read", real_read)

    monkeypatch.setattr(devicelist, "_put", put_then_theirs)
    seen_a = devicelist._cycle(a.path, a.root, job_a, "a.tmp")
    monkeypatch.setattr(devicelist, "_put", real_put)
    a._landed(seen_a)
    b._landed(ran["seen"])
    settle(a, b)
    for got in (a.raw, b.raw, on_disk(root)):
        mine = [e for e in got if e.get("name") in ("a", "b")]
        assert sorted(e["name"] for e in mine) == ["a", "b"]
        assert len({e["role"] for e in mine}) == 2
