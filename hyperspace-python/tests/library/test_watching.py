"""Edits on disk re-applied at the next poll, our own writes not."""

import json

from support.loadable import boot, put

from hyperspace import library, patches
from hyperspace.view import shape_of

from ._3 import edit, make, touch, trash


def test_an_edit_on_disk_to_the_loaded_patch_is_re_applied(tmp_path):
    # a loadable patch edited on disk lands at the next poll
    rig = boot(tmp_path / "loadable")
    path = put(rig.home, "LIVE", values={"shape.1.form": 2})
    rig.loaded_patch.load("LIVE")
    rig.lib.poll(now=1.0)
    edit(path, lambda d: d["values"].__setitem__("shape.1.form", 9))
    assert rig.lib.poll(now=2.0)
    assert shape_of(rig.view).form == 9 and rig.lib.current("loadable") == "LIVE"

    # a module patch: quiet tree, our own write not an edit, an edit re-applied and said
    home = tmp_path / "module"
    rig = make(home)
    lib = rig.lib
    assert not lib.poll(now=1.0)                      # quiet tree
    path = lib.save_as("view", "Live")
    assert not lib.poll(now=2.0)                      # our own write is not an edit
    edit(path, lambda d: d["values"].__setitem__("shape.1.bright", 3.0))
    assert lib.poll(now=3.0)
    assert shape_of(rig.view).bright == 3.0 and "view/Live" in lib.status
    # a file for a loadable patch that is not loaded changes nothing but the listing
    other = home / "patches" / "view" / "other.json"
    other.write_text(json.dumps({"schema": patches.SCHEMA, "group": "view",
                                 "name": "Other", "values": {"shape.1.bright": 0.1}}))
    touch(other)
    assert lib.poll(now=4.0)
    assert shape_of(rig.view).bright == 3.0 and lib.list("view") == ["Live", "Other"]
    # a half-written save is reported and the last good state stays
    path.write_text("{")
    touch(path)
    assert not lib.poll(now=5.0)
    assert "live.json" in lib.error and shape_of(rig.view).bright == 3.0
    edit(other, lambda d: d.__setitem__("name", "Renamed"))
    assert lib.poll(now=6.0)
    assert lib.list("view") == ["live", "Renamed"] and lib.error == ""   # still broken: by file


def test_an_edit_to_the_open_install_re_applies_it_and_keeps_the_loaded_patch(tmp_path):
    rig = make(tmp_path)
    lib = rig.lib
    p = lib.install.save("Set")
    lib.poll(now=1.0)
    shape_of(rig.view).form = 3                                 # the performance, the loadable patch's
    edit(p, lambda d: (d["tuning"].__setitem__("hands.mirror", True),
                       d["bank"].__setitem__(0, "RENAMED")))
    assert lib.poll(now=2.0)
    assert rig.reg["hands.mirror"].value is True and lib.install.bank[0] == "RENAMED"
    assert shape_of(rig.view).form == 3                         # an edit re-reads; no startup load


def test_our_own_file_operations_are_never_taken_for_edits(tmp_path):
    rig = make(tmp_path)
    lib, reg = rig.lib, rig.reg
    path = lib.save_as("view", "Keeper")
    reg["shape.1.bright"].set_value(2.0)
    lib.overwrite("view")
    (kept,) = trash(tmp_path, "view")
    assert library.TRASH not in lib.groups() and "view" in lib.groups()
    assert lib.list("view") == ["Keeper"] and lib.list(library.TRASH) == []
    assert lib.path_of("view", kept.stem) is None
    lib.poll(now=1.0)
    assert not any(library.TRASH in p.parts for p in lib._mtimes)
    edit(kept, lambda d: d["values"].update({"shape.1.bright": 9.0}))
    (kept.parent / "keeper.json").write_text(kept.read_text())     # a look-alike in the trash
    assert lib.poll(now=2.0) is False
    assert reg["shape.1.bright"].value == 2.0 and lib.current("view") == "Keeper"
    assert json.loads(path.read_text())["values"]["shape.1.bright"] == 2.0

    # a rename, a delete, a restore and an empty are ours: the next poll re-applies and
    # recreates nothing
    put(tmp_path, "Mine", values={"shape.1.form": 2})
    lib.poll(now=3.0)
    lib.rename("loadable", "Mine", "Renamed")
    assert lib.poll(now=4.0) is False
    assert lib.list("loadable") == ["Renamed"]
    assert lib.delete("loadable", "Renamed")
    assert lib.poll(now=5.0) is False
    assert lib.list("loadable") == []
    listed = [t for t in lib.trash() if t.name == "Renamed"]
    assert listed
    lib.restore_trash(listed[0])
    assert lib.poll(now=6.0) is False
    assert lib.list("loadable") == ["Renamed"]
    assert lib.empty_trash() > 0
    assert lib.poll(now=7.0) is False
    assert lib.trash() == [] and not any(library.TRASH in p.parts for p in lib._mtimes)
    assert reg["shape.1.bright"].value == 2.0 and lib.list("loadable") == ["Renamed"]
