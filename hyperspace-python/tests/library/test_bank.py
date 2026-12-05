"""The bank of twenty-four: loading a slot, saving new patches into it, a write that fails."""

import json

import pytest
from support.loadable import boot, put
from support.ui_shell import build_rig

from hyperspace import library
from hyperspace.library import LOADABLE, SLOTS, LibraryError, slug

FOLDER = "4-install-nov/distort"


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def test_save_new_never_writes_over_a_file(tmp_path, monkeypatch):
    # `next_name(base, taken)`: the first "<stem> <n>" whose slug is free. A base ending in
    # a number after a stem counts on from it; any other base is its own stem and starts at
    # 2; no base is PATCH, from 1.
    nn = library.next_name
    assert nn("TRIP", set()) == "TRIP 2"
    assert nn("TRIP 2", set()) == "TRIP 3"
    assert nn("TRIP 2", {"trip-3"}) == "TRIP 4"                # a gap is skipped...
    assert nn("TRIP", {"trip-2", "trip-3", "trip-5"}) == "TRIP 4"
    assert nn("TRIP 2", {"trip-2"}) == "TRIP 3"                # ...and the base's own number never reused
    assert nn("2001", set()) == "2001 2"                       # a number alone is a name
    assert nn("2001 2", set()) == "2001 3"
    assert nn("BIG BLUE SEA", set()) == "BIG BLUE SEA 2"
    assert nn("BIG BLUE SEA 9", set()) == "BIG BLUE SEA 10"
    assert nn("TRIP2", set()) == "TRIP2 2"                     # no space: not a count
    assert nn("TRIP  7", set()) == "TRIP 8"                    # any whitespace before it is
    assert nn("ACID (2)", set()) == "ACID (2) 2"
    for none in (None, "", "   "):
        assert nn(none, set()) == "PATCH 1"
    assert nn(None, {"patch-1", "patch-2"}) == "PATCH 3"
    # `taken` is slugs: a name that differs only in case or punctuation is taken
    assert nn("Trip", {slug("TRIP 2")}) == "Trip 3"
    assert nn("TRIP", {"trip-2"}) != nn("TRIP", set())

    # a Mac's disk folds case: `moo-2.JSON` is the file `moo-2.json` would be, and the list
    # (`*.json`) misses it. Simulated: the list sees nothing, the file is there.
    with build_rig(tmp_path) as r:
        lib, bank = r.panel.library, r.panel.library.install
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        there = lib.home / "loadable" / FOLDER / "unseen.json"
        there.write_text("not a patch the list knows")
        monkeypatch.setattr(lib, "_taken", lambda group: set())
        assert not bank.save_named(f"{FOLDER}/Unseen")
        assert there.read_text() == "not a patch the list knows"
        assert bank.save_named(f"{FOLDER}/seen")                     # a free name still saves


def test_save_new_takes_the_next_empty_slot_and_becomes_the_loaded_patch(rig):
    lib, bank, home = rig.lib, rig.lib.install, rig.home
    source = put(home, "TRIP")
    body = source.read_bytes()
    lib.poll()
    rig.loaded_patch.load("TRIP")
    # slots up to the last but one are taken, so the next empty one is far along
    bank.bank[:SLOTS - 2] = ["x"] * (SLOTS - 2)
    save = rig.reg["preset.save_new"]

    save.fire()
    assert lib.current(LOADABLE) == "TRIP 2" and not lib.is_dirty(LOADABLE)
    assert bank.bank[SLOTS - 2] == "TRIP 2" and bank.bank[SLOTS - 1] is None
    assert (home / "loadable" / "trip-2.json").is_file()
    assert json.loads(bank.path.read_text())["bank"][SLOTS - 2] == "TRIP 2"   # the install
    assert source.read_bytes() == body                       # never written over

    save.fire()                                              # a second save counts on
    assert lib.current(LOADABLE) == "TRIP 3" and not lib.is_dirty(LOADABLE)
    assert bank.bank[SLOTS - 1] == "TRIP 3"
    assert (home / "loadable" / "trip-3.json").is_file()
    assert (home / "loadable" / "trip-2.json").is_file()
    assert json.loads(bank.path.read_text())["bank"][SLOTS - 1] == "TRIP 3"
    assert source.read_bytes() == body

    # a short bank: the first slot is the first empty one
    first = rig.lib.install
    first.bank[:] = [None] * SLOTS
    save.fire()
    assert first.bank[0] == "TRIP 4" and lib.current(LOADABLE) == "TRIP 4"


def test_an_install_that_cannot_be_written_leaves_the_patch_saved_and_the_bank_as_it_was(
        rig, monkeypatch):
    def full(*a, **k):
        raise LibraryError("disk full")
    monkeypatch.setattr(rig.lib, "save_as", full)
    rig.lib.install.save_slot(0)
    assert "disk full" in rig.lib.install.bank_error
    monkeypatch.undo()

    # the patch is written but the install is not: the patch stays saved and listed, the slot
    # keeps what the file has, the reason is said, and nothing raises
    bank = rig.lib.install
    was = list(bank.bank)

    def no_install(*a, **k):
        raise LibraryError("no room for the install")
    monkeypatch.setattr(bank, "write", no_install)
    bank.save_slot(0)
    assert bank.bank == was
    assert "PATCH 1" in rig.lib.list(LOADABLE)
    assert (rig.home / "loadable" / "patch-1.json").is_file()
    assert "no room for the install" in bank.bank_error + rig.lib.warning
    assert bank.save_new() is True
    assert bank.bank == was and "no room for the install" in bank.bank_error


def test_a_bank_save_on_an_unsaved_show_never_takes_an_existing_installs_file(rig):
    """An unsaved show's bank save writes under the next free name, never over
    the file its name already has."""
    pr = rig.lib.install
    pr.new()
    assert pr.name == library.UNTITLED and pr.path is None
    taken = pr.path_for(library.UNTITLED)
    taken.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps({"schema": library.INSTALL_SCHEMA, "name": library.UNTITLED,
                       "bank": ["KEEP"]})
    taken.write_text(text)

    pr.save_slot(0)
    assert taken.read_text() == text
    assert pr.name == f"{library.UNTITLED} 2" and pr.path == pr.path_for(pr.name)
    assert json.loads(pr.path.read_text())["name"] == pr.name and pr.bank[0] == "PATCH 1"


def test_an_unsaved_shows_free_name_skips_a_file_the_listing_misses(rig, monkeypatch):
    """On a case-insensitive volume ``untitled-2.JSON`` is not in the
    ``.json`` listing but is the file ``untitled-2.json`` opens: the free
    name is checked by the volume's own lookup too."""
    pr = rig.lib.install
    pr.new()
    first, second = pr.path_for(library.UNTITLED), pr.path_for(f"{library.UNTITLED} 2")
    first.parent.mkdir(parents=True, exist_ok=True)
    first.write_text("{}")
    second.write_text("{}")
    monkeypatch.setattr(type(pr), "list", lambda self: [library.UNTITLED])
    pr.write()
    assert first.read_text() == second.read_text() == "{}"
    assert pr.name == f"{library.UNTITLED} 3" and pr.path == pr.path_for(pr.name)
