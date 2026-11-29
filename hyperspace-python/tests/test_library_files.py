"""The library's file operations on a library built in code (tests/built.py):
folders made, moved into, renamed and removed; a patch renamed; the trash
listed, restored from and emptied; a move made by hand outside the app; the
show's bank pointed, stepped and saved. Every one keeps each show that names
a patch pointing at it, and never loses a file the trash could not give back.
"""

from __future__ import annotations

import json

import built
import pytest
from conftest import boot_home, opened_last

from hyperspace import library
from hyperspace.library import LOADABLE, LibraryError


def app(home, *names: str, bank=None, startup=None):
    """A booted app over `home`: plain patches `names` in its library and a
    show, ``set``, whose bank is `bank` (default: `names` in order)."""
    built.put(home, *(built.plain(n) for n in names))
    built.put_show(home, built.show("set", list(bank if bank is not None else names),
                                    startup))
    opened_last(home, "set")
    return boot_home(home)


def bank_of(home) -> list:
    return json.loads((home / library.INSTALLS / "set.json").read_text())["bank"]


# ---------------------------------------------------------------- folders

def test_a_folder_is_made_moved_into_renamed_and_removed_and_the_show_follows(tmp_path):
    r = app(tmp_path, "A", "B")
    lib = r.lib
    assert lib.make_folder("", "live") == "live"
    assert lib.make_folder("live", "deep") == "live/deep"
    assert lib.folders() == ["live", "live/deep"]
    with pytest.raises(LibraryError):
        lib.make_folder("", "Live")                  # a folder of that name, case folded
    with pytest.raises(LibraryError):
        lib.make_folder("", "a/b")
    with pytest.raises(LibraryError):
        lib.make_folder("", ".hidden")
    with pytest.raises(LibraryError):
        lib.make_folder("nowhere", "x")

    lib.move("A", "live/deep")
    assert "live/deep/A" in lib.list(LOADABLE)
    assert (tmp_path / "loadable" / "live" / "deep" / "A.json").is_file()
    assert bank_of(tmp_path)[0] == "live/deep/A"

    assert lib.rename_folder("live/deep", "deeper") == "live/deeper"
    assert "live/deeper/A" in lib.list(LOADABLE)
    assert bank_of(tmp_path)[0] == "live/deeper/A"

    assert lib.held("live") == ["deeper/"]
    with pytest.raises(LibraryError):
        lib.remove_folder("live")                     # it holds a folder and a patch
    lib.move("live/deeper/A", "")
    assert bank_of(tmp_path)[0] == "A"
    lib.remove_folder("live/deeper")
    lib.remove_folder("live")
    assert lib.folders() == []
    assert sorted(lib.list(LOADABLE)) == ["A", "B"]


def test_a_rename_carries_every_slot_and_the_startup_and_keeps_the_old_file(tmp_path):
    r = app(tmp_path, "A", "B", bank=["A", "B", "A"], startup="A")
    r.lib.rename(LOADABLE, "A", "C")
    assert bank_of(tmp_path)[:3] == ["C", "B", "C"]
    doc = json.loads((tmp_path / library.INSTALLS / "set.json").read_text())
    assert doc["startup"] == "C"
    assert json.loads(r.lib.path_of(LOADABLE, "C").read_text())["name"] == "C"
    assert r.lib.path_of(LOADABLE, "A") is None
    with pytest.raises(LibraryError):
        r.lib.rename(LOADABLE, "nothing", "D")
    with pytest.raises(LibraryError):
        r.lib.rename(LOADABLE, "C", "B")              # B is taken


def test_name_at_names_a_patch_file_and_nothing_else(tmp_path):
    r = app(tmp_path, "A")
    assert r.lib.name_at(tmp_path / "loadable" / "A.json") == "A"
    stray = tmp_path / "elsewhere.json"
    stray.write_text("{}")
    assert r.lib.name_at(stray) is None


# ---------------------------------------------------------------- the trash

def test_a_deleted_patch_is_in_the_trash_and_comes_back_and_emptying_keeps_nothing(tmp_path):
    r = app(tmp_path, "A", "B")
    lib = r.lib
    assert lib.trash() == []
    assert lib.delete(LOADABLE, "A")
    (item,) = lib.trash()
    assert lib.restore_trash(item) == "A"
    assert "A" in lib.list(LOADABLE) and lib.trash() == []
    assert lib.delete(LOADABLE, "A") and lib.delete(LOADABLE, "B")
    assert len(lib.trash()) == 2
    # a restore never writes over a file: with a new A there, the old one
    # comes back under the next free name, that name written inside
    built.put(tmp_path, built.plain("A"))
    lib.poll(1e9)
    a = next(t for t in lib.trash() if t.path.name.lower().startswith("a"))
    back = lib.restore_trash(a)
    assert back != "A" and back in lib.list(LOADABLE)
    assert json.loads(lib.path_of(LOADABLE, back).read_text())["name"] == back
    assert json.loads(lib.path_of(LOADABLE, "A").read_text())["name"] == "A"
    assert lib.empty_trash() == 1
    assert lib.trash() == []


# ---------------------------------------------------------------- by hand

def test_a_patch_moved_into_a_folder_by_hand_is_followed_by_the_show(tmp_path):
    r = app(tmp_path, "A", "B")
    lib = r.lib
    lib.poll(1e9)
    (tmp_path / "loadable" / "hand").mkdir()
    (tmp_path / "loadable" / "A.json").rename(tmp_path / "loadable" / "hand" / "A.json")
    lib.poll(2e9)
    assert "hand/A" in lib.list(LOADABLE)
    assert bank_of(tmp_path)[0] == "hand/A"


# ---------------------------------------------------------------- the bank

def test_the_bank_is_pointed_stepped_walked_and_brought_home(tmp_path):
    r = app(tmp_path, "A", "B", "C", bank=["A", None, "C"], startup="C")
    inst = r.lib.install
    assert r.lib.current(LOADABLE) == "C"                  # the startup, at launch
    inst.put_slot(1, "B")
    assert bank_of(tmp_path)[:3] == ["A", "B", "C"]
    inst.put_slot(3, "nothing")                        # no such patch: nothing changes
    assert bank_of(tmp_path)[:4] == ["A", "B", "C", None]
    assert inst.load_slot(0)
    assert r.lib.current(LOADABLE) == "A"
    inst.cycle(1)
    assert r.lib.current(LOADABLE) == "B"
    inst.cycle(-1)
    assert r.lib.current(LOADABLE) == "A"
    assert inst.walk(1) == "B"
    assert inst.walk(-1) == "A"
    assert inst.home()
    assert r.lib.current(LOADABLE) == "C"


def test_a_save_into_an_empty_slot_makes_a_patch_and_points_the_slot_at_it(tmp_path):
    r = app(tmp_path, "A", bank=["A"])
    inst = r.lib.install
    inst.load_slot(0)
    inst.save_slot(4)
    name = bank_of(tmp_path)[4]
    assert name and name in r.lib.list(LOADABLE)
    assert inst.save_new()
    assert len([n for n in bank_of(tmp_path) if n]) == 3
