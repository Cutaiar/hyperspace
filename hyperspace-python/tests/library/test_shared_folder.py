"""The shared Drive folder: whole writes, a missing library, no library path, a stray home."""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path

import pytest
import readme_copy

from hyperspace import config, devicelist, headless, library, machinestore, sharedfile
from hyperspace.library import LOADABLE, RECENT, LibraryError

from ._2 import files, make_shared

DISTORT = Path(__file__).resolve().parents[2] / "loadable" / "distort"
KINETIC = readme_copy.ROOT / "loadable" / "kinetic"


def _tool():
    spec = importlib.util.spec_from_file_location(
        "copy_patches", readme_copy.ROOT / "tools" / "copy_patches.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.parametrize("via", ["library", "tool-links", "tool-cloud-no-links"])
def test_a_write_is_atomic_and_a_failed_write_leaves_the_old_file_and_no_temp(
        tmp_path, monkeypatch, via):
    if via == "library":
        path = tmp_path / "loadable" / "a.json"
        library._write_text(path, "one\n")
        library._write_text(path, "two\n")
        assert path.read_text() == "two\n"
        assert [p.name for p in path.parent.iterdir()] == ["a.json"]

        def boom(src, dst):
            raise OSError("disk full")

        monkeypatch.setattr(library.os, "replace", boom)
        with pytest.raises(LibraryError, match="a.json: disk full"):
            library._write_text(path, "three\n")
        assert path.read_text() == "two\n"                       # never half-written
        assert [p.name for p in path.parent.iterdir()] == ["a.json"]
        monkeypatch.undo()

        # mid-write, the temp file is dot-named and not `*.json`: the library's globs and a
        # cloud client's filters pass it by
        seen = []
        real = library.os.replace
        fresh = tmp_path / "other" / "b.json"

        def spy(src, dst):
            seen.append(src)
            assert list(fresh.parent.glob("*.json")) == []
            real(src, dst)

        monkeypatch.setattr(library.os, "replace", spy)
        library._write_text(fresh, "{}\n")
        assert seen[0].name.startswith(".b.json.") and seen[0].suffix == ".tmp"
        return

    # a disk error halfway through one patch of the README copy: no truncated patch is left
    # for the retry to keep, and no temp file; the retry copies it
    drive, machine = tmp_path / "drive", tmp_path / "machine"
    (drive / library.LOADABLE).mkdir(parents=True)
    machine.mkdir()
    machinestore.write(machine, machinestore.LIBRARY, {"path": str(drive)})
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    tool = _tool()
    if via == "tool-cloud-no-links":
        def no_link(src, dst):
            raise PermissionError(1, "Operation not permitted")
        monkeypatch.setattr(tool.os, "link", no_link)
    kinetic = sorted(KINETIC.glob("*.json"))
    victim = kinetic[0].name
    real_write = tool._write_all

    def half(fh, data):
        if Path(fh.name).name.lstrip(".").startswith(victim):
            fh.write(data[: len(data) // 2])
            raise OSError(28, "No space left on device")
        real_write(fh, data)
    monkeypatch.setattr(tool, "_write_all", half)
    with pytest.raises(SystemExit, match="nothing half-written"):
        tool.copy("kinetic", out=lambda _s: None)
    landed = drive / library.LOADABLE / "kinetic"
    assert not (landed / victim).exists()
    assert not [q for q in landed.iterdir() if q.name.startswith(".")]
    monkeypatch.setattr(tool, "_write_all", real_write)
    done = {n: w for w, n in tool.copy("kinetic", out=lambda _s: None)}
    assert done[victim] == "copied"
    assert "KEPT THEIRS" not in done.values()
    for f in kinetic:
        assert (landed / f.name).read_bytes() == f.read_bytes()


def test_a_missing_shared_library_refuses_every_write_and_is_never_created(tmp_path):
    """A save lands in the library, and only this Mac's store, holding the recent patches and the meta controller, in the machine home; with the
    folder gone, a relaunch warns, refuses saves and the bank's slot save says so, and
    nothing is created."""
    a, lib_root = tmp_path / "A", tmp_path / "L"
    a.mkdir()
    lib_root.mkdir()
    before = files(a)
    rig = make_shared(lib_root, machine=a)
    assert rig.lib.home == lib_root and rig.lib.machine == a and rig.lib.missing is None
    path = rig.loaded_patch.save_as("HI FREK")
    assert path == lib_root / LOADABLE / "hi-frek.json" and path.is_file()
    rig.lib.meta_state.put_slot(0, "HI FREK")
    rig.lib.close_meta()
    assert not (lib_root / "installs").exists()
    assert sorted(set(files(a)) - set(before)) == [machinestore.FILE]
    assert machinestore.read(a, machinestore.LIBRARY) == {RECENT: ["HI FREK"]}
    assert machinestore.read(a, machinestore.META)["bank"][0] == "HI FREK"
    # (the rig's desk params come after attach: their values would be news at the relaunch)
    machinestore.write(a, machinestore.META, {"values": {}})
    assert not (lib_root / machinestore.FILE).exists()

    # the folder goes away (a cloud drive unmounted): relaunch
    for p in sorted(lib_root.rglob("*"), reverse=True):
        p.unlink() if p.is_file() else p.rmdir()
    lib_root.rmdir()
    try:
        rig = make_shared(lib_root, machine=a)
        assert rig.lib.missing == lib_root
        assert "shared library not found at" in rig.lib.warning
        # the meta controller is this Mac's: its bank is as it was, and nothing lists
        assert rig.lib.meta_state.bank[0] == "HI FREK"
        assert rig.lib.list(LOADABLE) == []
        with pytest.raises(LibraryError, match="not saved; fix library.path"):
            rig.loaded_patch.save_as("HI FREK 2")
        assert not lib_root.exists()
        # the bank's slot save reports on the footer, as a full disk does
        rig.lib.meta_state.save_slot(0)
        assert "shared library not found" in (rig.lib.error + rig.lib.warning)
        assert not lib_root.exists()
    finally:
        library._missing.discard(lib_root)


def test_no_library_path_is_no_library_and_every_save_says_how_to_set_it(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    rig = make_shared(home / library.NO_LIBRARY, machine=home)
    assert rig.lib.missing == home / library.NO_LIBRARY
    assert "no library set" in rig.lib.warning and str(home / "machine.json") in rig.lib.warning
    assert rig.lib.list(LOADABLE) == []
    with pytest.raises(LibraryError, match="no library set — not saved"):
        rig.loaded_patch.save_as("HI FREK")
    assert sorted(p.name for p in home.iterdir() if p.is_dir()) == []
    assert not (home / library.NO_LIBRARY).exists()

    # the home is made with no library folder in it
    fresh = tmp_path / "fresh"
    assert library.ensure_home(fresh) == fresh
    assert fresh.is_dir() and list(fresh.iterdir()) == []


def test_the_readme_copy_lands_in_the_library_config_names(tmp_path):
    files_ = sorted(DISTORT.glob("*.json"))
    drive, machine = tmp_path / "drive", tmp_path / "machine"
    (drive / library.LOADABLE).mkdir(parents=True)
    done = readme_copy.run(DISTORT / "README.md", machine, drive)
    assert done.returncode == 0, done.stderr
    assert f"{len(files_)} copied" in done.stdout
    landed = drive / library.LOADABLE / "distort"
    assert sorted(q.name for q in landed.glob("*.json")) == [q.name for q in files_]
    assert not (machine / library.LOADABLE).exists()     # never ~/Hyperspace
    # opened as desktop startup opens it: the library at its `library.path`
    app = headless.make_app(drive, machine=machine)
    assert app.loaded_patch.load(f"distort/{files_[0].stem}") == []
    assert not app.lib.warning


def test_a_config_that_will_not_parse_keeps_the_library_where_it_last_was(tmp_path):
    home, drive = tmp_path / "home", tmp_path / "Drive"
    home.mkdir()
    cfg_path = home / "config.toml"
    copy_path = home / devicelist.COPY
    cfg_path.write_text("[library\npath = 'x'\n")
    cfg = config.read_toml(cfg_path)
    hold = bool(cfg.get("error"))
    assert hold and cfg["library"]["path"] == ""
    lp = cfg["library"]["path"]

    # this Mac's copy says where the library last was: there, never the home
    copy_path.write_text(json.dumps({"library": str(drive)}))
    assert sharedfile.library_root(lp, hold, copy_path, home, devicelist.FILE) == (drive, False)
    # a copy that will not read says nothing, as does one with no library in it
    for junk in ("{not json", json.dumps({"other": 1}), json.dumps({"library": ""}),
                 json.dumps([1])):
        copy_path.write_text(junk)
        _root, unknown = sharedfile.library_root(lp, hold, copy_path, home, devicelist.FILE)
        assert unknown, junk
    # no copy at all: the launch has no library, the home no stand-in
    copy_path.unlink()
    assert sharedfile.library_root(lp, hold, copy_path, home, devicelist.FILE)[1] is True
    # the shared file in the home shows that the library is the home
    (home / devicelist.FILE).write_text("{}")
    assert sharedfile.library_root(lp, hold, copy_path, home, devicelist.FILE) == (home, False)

    # a config that reads says what it says, whatever the copy holds
    copy_path.write_text(json.dumps({"library": str(drive)}))
    assert sharedfile.library_root(str(tmp_path / "Other"), False, copy_path, home,
                                   devicelist.FILE) == (tmp_path / "Other", False)


def test_a_stat_of_a_file_changed_within_the_racy_window_never_reads_as_unchanged(tmp_path):
    path = tmp_path / "devices.json"
    path.write_text("a")
    sharedfile.put(path, "b")
    first, second = sharedfile.stat(path, tmp_path), sharedfile.stat(path, tmp_path)
    assert first[:2] == second[:2]
    assert first != second


def test_a_stat_of_a_file_older_than_the_racy_window_is_its_mtime_and_size(tmp_path):
    path = tmp_path / "devices.json"
    path.write_text("abc")
    old = 1_000_000_000_000_000_000
    os.utime(path, ns=(old, old))
    assert sharedfile.stat(path, tmp_path) == sharedfile.stat(path, tmp_path) == (old, 3)
