"""Names, folders, rename and move, and following hand moves."""

import json
import shutil

import pytest
from support.patches import ACID_WASH, example
from support.ui_shell import build_rig

from hyperspace import ui_client, ui_loadable
from hyperspace.library import LOADABLE, PATCHES, Library, LibraryError

from ._2 import make_shared

FOLDER = "4-install-nov/distort"


@pytest.fixture()
def lib(tmp_path):
    """A scratch library holding one patch (the example), so list, rename
    and the trash are seen."""
    home = tmp_path / "home"
    (home / PATCHES).mkdir(parents=True)
    shutil.copy(ACID_WASH, home / PATCHES / ACID_WASH.name)
    return Library(home, period=0.0)


def test_the_list_is_every_folder_down_by_qualified_name(tmp_path):
    rig = make_shared(tmp_path)
    lib = rig.lib
    path = rig.loaded_patch.save_as("HI FREK")
    doc = json.loads(path.read_text())
    copy = path.parent / "hi-frek (Dan's conflicted copy).json"
    copy.write_text(json.dumps({**doc, "note": "Dan's"}))
    names = lib.list(LOADABLE)
    assert "HI FREK" in names and copy.stem in names
    assert lib.path_of(LOADABLE, "HI FREK") == path
    assert lib.path_of(LOADABLE, copy.stem) == copy
    # it loads, renames and deletes as its own entry
    rig.loaded_patch.load(copy.stem)
    lib.rename(LOADABLE, copy.stem, "HI FREK DAN")
    assert "HI FREK DAN" in lib.list(LOADABLE) and not copy.exists()
    assert lib.delete(LOADABLE, "HI FREK DAN")
    assert lib.list(LOADABLE).count("HI FREK") == 1


def test_a_slash_in_a_name_is_never_a_folder(tmp_path):
    with build_rig(tmp_path) as r:
        lib = r.panel.library
        lib.loaded_patch.save_as(f"{FOLDER}/moo")
        assert ui_loadable._name_in_folder(r.panel, "AC/DC")
        ui_client.frame(r.panel)                    # the save lands in the next frame
        assert lib.current(LOADABLE) == f"{FOLDER}/AC - DC"
        assert lib.path_of(LOADABLE, f"{FOLDER}/AC - DC").parent == lib.home / "loadable" / FOLDER


def test_module_patches_list_rename_and_delete_through_the_trash(lib):
    """Listed by name, case folded; a patch renames, the old file to the
    trash; x deletes it, the file to the trash (every patch is the user's)."""
    assert lib.list(PATCHES) == ["acid wash"]
    mine = {**example(), "name": "Blue Wash"}
    lib.save_patch(mine)
    assert lib.list(PATCHES) == ["acid wash", "Blue Wash"]
    # read back by a fresh library over the same home
    again = Library(lib.home, period=0.0)
    assert again.list(PATCHES) == ["acid wash", "Blue Wash"]
    dst = lib.rename(PATCHES, "Blue Wash", "Deep Wash")
    assert dst.name == "deep-wash.json" and lib.read_patch("Deep Wash")["name"] == "Deep Wash"
    assert lib.list(PATCHES) == ["acid wash", "Deep Wash"]
    assert lib.status == "renamed Blue Wash → Deep Wash"
    assert {t.name for t in lib.trash()} == {"Blue Wash"}
    with pytest.raises(LibraryError, match="taken"):
        lib.rename(PATCHES, "acid wash", "Deep Wash")
    assert lib.delete(PATCHES, "Deep Wash") and lib.list(PATCHES) == ["acid wash"]
    assert {t.name for t in lib.trash()} == {"Blue Wash", "Deep Wash"}
    assert not lib.delete(PATCHES, "Deep Wash")                 # gone: nothing to delete
    assert lib.delete(PATCHES, "acid wash") and lib.list(PATCHES) == []


def test_the_default_loadable_patch_is_kept_with_the_walk_and_goes_when_it_does(tmp_path, monkeypatch):
    rig = make_shared(tmp_path)
    lib = rig.lib
    rig.loaded_patch.save_as("party/one")
    assert lib.default_name(LOADABLE) is None
    indexed = []
    index = Library._index
    monkeypatch.setattr(Library, "_index", lambda self, *a, **k: indexed.append(1) or index(self, *a, **k))
    for _ in range(20):
        assert lib.default_name(LOADABLE) is None
    assert not indexed                                   # a frame's ask indexes no patch
    rig.loaded_patch.save_as("default")                  # the library's own write
    assert lib.default_name(LOADABLE) == "default"
    path = lib.path_of(LOADABLE, "default")
    path.unlink()                                        # by hand: the folder's mtime moves
    assert lib.default_name(LOADABLE) is None
