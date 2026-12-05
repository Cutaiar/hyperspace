"""This Mac's trash: what goes in before a change, listing, restore and empty."""

import pytest

from hyperspace import library
from hyperspace.library import LOADABLE, LibraryError

from ._2 import make, trash


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def test_a_save_that_changes_a_file_first_copies_it_to_the_trash(rig, tmp_path):
    """Save on an unchanged loadable patch leaves the trash alone."""
    lib, reg = rig.lib, rig.reg
    lib.save_as("view", "Same")
    for _ in range(3):
        lib.overwrite("view")
        lib.save_as("view", "Same")
    assert trash(tmp_path, "view") == [] and not (tmp_path / library.TRASH).exists()
    rig.loaded_patch.save_as("LOOK")
    rig.loaded_patch.save_as("LOOK")
    assert not (tmp_path / library.TRASH).exists()
    reg["shape.1.bright"].set_value(1.5)
    lib.overwrite("view")
    assert len(trash(tmp_path, "view")) == 1


@pytest.mark.parametrize("op", ["delete", "rename"])
def test_a_delete_or_rename_whose_trash_copy_fails_is_refused(rig, tmp_path, monkeypatch,
                                                               capsys, op):
    """A delete or rename copies the file to the trash first; when the copy cannot
    be made it is refused (`LibraryError`, which the strip shows) and the file stays."""
    lib = rig.lib
    if op == "delete":
        path = lib.save_as("camera", "Wide")
        body = path.read_bytes()
        assert lib.delete("camera", "Wide") and not path.exists()
        (kept,) = trash(tmp_path, "camera")
        assert kept.read_bytes() == body and lib.list("camera") == []
        assert not lib.delete("band", "Percussive") and trash(tmp_path, "band") == []  # no such
        # the copy fails (the trash is a file, say): nothing is deleted
        path = lib.save_as("camera", "Tall")
        blocked = tmp_path / "blocked"
        blocked.mkdir()
        (blocked / library.TRASH).write_text("not a folder")
        assert library.to_trash(path, blocked) is None
        assert "not copied to the trash" in capsys.readouterr().err
        monkeypatch.setattr(library, "to_trash", lambda path, root, origin=None: None)
        with pytest.raises(LibraryError, match="not deleted"):
            lib.delete("camera", "Tall")
        assert path.exists() and lib.list("camera") == ["Tall"]
        assert lib.current("camera") == "Tall"
        return

    # a loadable patch's rename: the old file goes to the trash before it is removed
    path = rig.loaded_patch.save_as("LOOK")
    body = path.read_bytes()
    moved = lib.rename(LOADABLE, "LOOK", "SEEN")
    assert not path.exists() and moved.is_file()
    (kept,) = trash(tmp_path, LOADABLE)
    assert kept.read_bytes() == body
    # the copy fails: the rename is refused, the old file kept and no new one left
    body = moved.read_bytes()
    monkeypatch.setattr(library, "to_trash", lambda path, root, origin=None: None)
    with pytest.raises(LibraryError, match="not renamed"):
        lib.rename(LOADABLE, "SEEN", "GONE")
    assert moved.read_bytes() == body
    assert not (moved.parent / "gone.json").exists()
    assert "SEEN" in lib.list(LOADABLE) and "GONE" not in lib.list(LOADABLE)


def test_trash_copies_never_overwrite_each_other(tmp_path, monkeypatch):
    """A name taken in the same second gets -2, -3, ...; the copy is made
    exclusively, so nothing in the trash is ever overwritten."""
    monkeypatch.setattr(library.time, "strftime", lambda fmt, *a: "20261004-120000")
    src = tmp_path / "view" / "x.json"
    src.parent.mkdir(parents=True)
    made = []
    for k in range(4):
        src.write_text(f"version {k}")
        made.append(library.to_trash(src, tmp_path))
    assert [p.name for p in made] == ["x.20261004-120000.json", "x.20261004-120000-2.json",
                                      "x.20261004-120000-3.json", "x.20261004-120000-4.json"]
    assert [p.read_text() for p in made] == [f"version {k}" for k in range(4)]
    assert all(p.parent == tmp_path / library.TRASH / "view" for p in made)
    assert library.to_trash(tmp_path / "view" / "gone.json", tmp_path) is None   # no source
