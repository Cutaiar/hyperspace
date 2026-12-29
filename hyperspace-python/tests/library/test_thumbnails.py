"""A loadable patch's thumbnail is a picture beside its file: asked for on every save, never
listed, watched or loaded, and it goes where its patch goes."""

import pytest

from hyperspace import library
from hyperspace.library import LOADABLE, LibraryError, thumb_path

from ._2 import make, trash

PNG = b"\x89PNG\r\n\x1a\n not really a picture"


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def _saved(rig, name: str):
    """Patch `name` saved, its thumbnail written as the host writes it: (its file, its picture)."""
    path = rig.loaded_patch.save_as(name)
    assert rig.lib.write_thumb(path, PNG)
    return path, thumb_path(path)


def test_every_save_of_a_loadable_patch_asks_for_a_picture_of_its_deck(rig, tmp_path):
    lib = rig.lib
    assert lib.take_thumb_wants() == []
    path = rig.loaded_patch.save_as("party/LOOK")
    assert path == tmp_path / "loadable" / "party" / "look.json"
    assert lib.take_thumb_wants() == [(path, rig.loaded_patch)]
    assert lib.take_thumb_wants() == []                     # taken once
    rig.reg["shape.1.bright"].set_value(1.5)
    lib.overwrite(LOADABLE)                                 # a save over the file asks again
    rig.loaded_patch.save_as("party/LOOK")                  # …and one that changes nothing
    assert lib.take_thumb_wants() == [(path, rig.loaded_patch)]
    lib.save_as("view", "Wide")                             # a module preset has no picture
    assert lib.take_thumb_wants() == []
    # nobody takes them (a run with no renderer): the newest few are kept, no more
    for k in range(library.THUMB_WANTS + 3):
        rig.loaded_patch.save_as(f"N{k}")
    names = [p.name for p, _ in lib.take_thumb_wants()]
    assert names == [f"n{k}.json" for k in range(3, library.THUMB_WANTS + 3)]


def test_the_picture_is_written_beside_the_patch_and_is_no_patch(rig, tmp_path):
    lib = rig.lib
    path, png = _saved(rig, "party/LOOK")
    assert png == tmp_path / "loadable" / "party" / "look.png" and png.read_bytes() == PNG
    assert lib.thumb_of("party/LOOK") == png and lib.thumb_of("nothing") is None
    assert lib.list(LOADABLE) == ["party/LOOK"]
    assert sorted(p.name for p in png.parent.iterdir()) == ["look.json", "look.png"]  # no temp left
    # written again over itself, atomically
    assert lib.write_thumb(path, PNG + b"2") and png.read_bytes() == PNG + b"2"


def test_writing_the_picture_is_no_edit_to_the_watch_and_trashes_nothing(rig, tmp_path):
    lib = rig.lib
    path = rig.loaded_patch.save_as("LOOK")
    body = path.read_bytes()
    lib.poll(now=1.0)
    loads = []
    rig.loaded_patch.listeners.append(loads.append)
    assert lib.write_thumb(path, PNG)
    assert not lib.poll(now=2.0)                            # no file the watch reads moved
    assert loads == [] and lib.error == ""
    assert path.read_bytes() == body
    assert not (tmp_path / library.TRASH).exists()
    assert lib.list(LOADABLE) == ["LOOK"] and lib.current(LOADABLE) == "LOOK"


def test_a_picture_for_a_patch_that_has_gone_is_not_written(rig, tmp_path, capsys):
    lib = rig.lib
    path = rig.loaded_patch.save_as("LOOK")
    lib.delete(LOADABLE, "LOOK")
    assert not lib.write_thumb(path, PNG) and not thumb_path(path).exists()
    assert list((tmp_path / "loadable").iterdir()) == []
    # a disk that refuses is said, never raised
    path = rig.loaded_patch.save_as("LOOK")
    thumb_path(path).mkdir()                                # the picture's place is taken
    assert not lib.write_thumb(path, PNG)
    assert "look.png not written" in capsys.readouterr().err
    assert sorted(p.name for p in path.parent.iterdir()) == ["look.json", "look.png"]


def test_the_picture_follows_a_rename_and_a_move(rig, tmp_path):
    lib = rig.lib
    _path, png = _saved(rig, "LOOK")
    new = lib.rename(LOADABLE, "LOOK", "SEEN")
    assert new.name == "seen.json" and not png.exists()
    assert thumb_path(new).read_bytes() == PNG
    assert [p.suffix for p in trash(tmp_path, LOADABLE)] == [".json"]    # the old text alone
    # a rename that keeps the file's stem keeps the picture where it is
    same = lib.rename(LOADABLE, "SEEN", "Seen")
    assert same == new and thumb_path(new).read_bytes() == PNG
    lib.make_folder("", "party")
    moved = lib.move("Seen", "party")
    assert moved == tmp_path / "loadable" / "party" / "seen.json"
    assert thumb_path(moved).read_bytes() == PNG and not thumb_path(new).exists()
    lib.rename_folder("party", "night")
    assert (tmp_path / "loadable" / "night" / "seen.png").read_bytes() == PNG
    assert lib.list(LOADABLE) == ["night/Seen"]
    back = lib.move("night/Seen", "")
    assert thumb_path(back).read_bytes() == PNG
    assert not (tmp_path / "loadable" / "night" / "seen.png").exists()


def test_a_picture_already_at_the_new_place_is_never_written_over(rig, tmp_path):
    lib = rig.lib
    _path, png = _saved(rig, "LOOK")
    stray = tmp_path / "loadable" / "seen.png"
    stray.write_bytes(b"someone's own picture")
    lib.rename(LOADABLE, "LOOK", "SEEN")
    assert stray.read_bytes() == b"someone's own picture" and png.read_bytes() == PNG


def test_a_delete_takes_the_picture_to_the_trash_and_a_restore_brings_it_back(rig, tmp_path):
    lib = rig.lib
    lib.make_folder("", "party")
    path, png = _saved(rig, "party/LOOK")
    assert lib.delete(LOADABLE, "party/LOOK")
    assert not path.exists() and not png.exists()
    kept = sorted(p.name for p in (tmp_path / library.TRASH / LOADABLE / "party").iterdir())
    assert [n.rsplit(".", 1)[1] for n in kept] == ["json", "png"]
    assert kept[0].rsplit(".", 1)[0] == kept[1].rsplit(".", 1)[0]       # side by side
    (item,) = lib.trash()                                   # one row: the patch
    assert item.name == "party/LOOK" and item.path.suffix == ".json"
    assert lib.restore_trash(item) == "party/LOOK"
    assert path.is_file() and png.read_bytes() == PNG
    assert lib.trash() == []
    assert not any((tmp_path / library.TRASH).rglob("*.png"))

    # restored under another name, the picture takes that name's stem
    lib.delete(LOADABLE, "party/LOOK")
    _saved(rig, "party/LOOK")
    (item,) = lib.trash()
    back = lib.restore_trash(item)
    assert back != "party/LOOK"
    assert thumb_path(lib.path_of(LOADABLE, back)).read_bytes() == PNG

    # emptied, the picture goes with its patch
    lib.delete(LOADABLE, back)
    assert any((tmp_path / library.TRASH).rglob("*.png"))
    assert lib.empty_trash() == 1
    assert not (tmp_path / library.TRASH).exists() or not any(
        p.is_file() for p in (tmp_path / library.TRASH).rglob("*"))


def test_a_patch_moved_by_hand_has_the_picture_left_behind_brought_after_it(rig, tmp_path):
    lib = rig.lib
    path, png = _saved(rig, "LOOK")
    lib.poll(now=1.0)
    (tmp_path / "loadable" / "hand").mkdir()
    there = tmp_path / "loadable" / "hand" / "look.json"
    path.rename(there)                                      # the patch alone, as a hand might
    lib.poll(now=2.0)
    assert lib.list(LOADABLE) == ["hand/LOOK"] and lib.current(LOADABLE) == "hand/LOOK"
    assert thumb_path(there).read_bytes() == PNG and not png.exists()
    assert not (tmp_path / library.TRASH).exists()
    # both moved by hand: nothing left to bring, nothing lost
    back = tmp_path / "loadable" / "look.json"
    there.rename(back)
    thumb_path(there).rename(thumb_path(back))
    lib.poll(now=3.0)
    assert lib.list(LOADABLE) == ["LOOK"] and thumb_path(back).read_bytes() == PNG


def test_a_missing_a_stray_or_a_broken_picture_is_harmless(rig, tmp_path):
    lib = rig.lib
    path = rig.loaded_patch.save_as("LOOK")                 # no picture yet
    stray = tmp_path / "loadable" / "holiday.png"           # a picture with no patch
    stray.write_bytes(b"not a patch")
    lib.make_folder("", "party")
    (tmp_path / "loadable" / "party" / "poster.png").write_bytes(b"\x00")
    thumb_path(path).write_bytes(b"\x00 broken")            # …and one that will not decode
    lib._sync()
    assert lib.list(LOADABLE) == ["LOOK"]                   # neither is a patch
    assert lib.name_at(stray) is None
    assert not lib.poll(now=1.0)
    rig.reg["shape.1.bright"].set_value(1.5)
    rig.loaded_patch.load("LOOK")                           # loads as ever
    assert lib.current(LOADABLE) == "LOOK" and lib.error == ""
    lib.rename(LOADABLE, "LOOK", "SEEN")
    assert lib.delete(LOADABLE, "SEEN")
    assert stray.read_bytes() == b"not a patch"             # left where it was
    assert (tmp_path / "loadable" / "party" / "poster.png").is_file()
    assert [t.name for t in lib.trash() if t.path.suffix != ".json"] == []
    # a folder holding only a stray picture still says what it holds
    with pytest.raises(LibraryError, match="poster.png"):
        lib.remove_folder("party")


def test_retake_asks_again_without_saving_and_needs_a_file(rig, tmp_path):
    lib = rig.lib
    with pytest.raises(LibraryError, match="no file yet"):
        lib.retake()
    assert lib.take_thumb_wants() == []
    path = rig.loaded_patch.save_as("LOOK")
    lib.take_thumb_wants()
    rig.reg["shape.1.bright"].set_value(1.5)                # the deck has moved off its file
    body, stamp = path.read_bytes(), path.stat().st_mtime_ns
    assert lib.retake() == path
    assert lib.take_thumb_wants() == [(path, rig.loaded_patch)]
    assert path.read_bytes() == body and path.stat().st_mtime_ns == stamp
    assert not (tmp_path / library.TRASH).exists()
    assert lib.is_dirty(LOADABLE)                           # still unsaved, as it was
