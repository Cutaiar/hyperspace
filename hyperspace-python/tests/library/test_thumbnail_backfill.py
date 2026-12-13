"""The backfill tool takes a thumbnail for each loadable patch that has none, loading each
and asking as a save asks, and writes no patch file."""

from types import SimpleNamespace

import pytest

from hyperspace.library import LOADABLE, thumb_path
from tools import backfill_thumbnails as tool

from ._2 import make

PNG = b"\x89PNG\r\n\x1a\n not really a picture"


@pytest.fixture()
def rig(tmp_path):
    return make(tmp_path)


def _run(rig, *, blind=(), **kw):
    """The tool's script stepped as the app steps it, a stand-in host writing each picture
    asked for a frame later (none for a patch in `blind`). Returns the report and the
    patches loaded, in order."""
    lib, loads = rig.lib, []
    rig.loaded_patch.listeners.append(lambda *_: loads.append(lib.current(LOADABLE)))
    report = {"library": "", "pending": 0, "made": [], "failed": [], "changed": []}
    kw = {"folder": None, "redo": False, "warm": 2, **kw}
    for _ in tool.script(SimpleNamespace(library=lib), report, **kw):
        for path, owner in lib.take_thumb_wants():
            assert owner is rig.loaded_patch
            if path.stem not in blind:
                lib.write_thumb(path, PNG + path.stem.encode())
    return report, loads


def test_each_patch_without_a_picture_gets_one_and_no_patch_file_is_written(rig, tmp_path):
    lib = rig.lib
    for name in ("A", "party/B", "party/C"):
        rig.loaded_patch.save_as(name)
    lib.take_thumb_wants()
    has = lib.path_of(LOADABLE, "party/B")
    lib.write_thumb(has, PNG)
    before = tool.digests(tmp_path / "loadable")
    assert sorted(before) == ["a.json", "party/b.json", "party/c.json"]
    report, loads = _run(rig)
    assert report["made"] == ["A", "party/C"] and report["pending"] == 2 and report["failed"] == []
    assert loads == ["A", "party/C"]
    assert report["changed"] == [] and tool.digests(tmp_path / "loadable") == before
    assert thumb_path(has).read_bytes() == PNG                       # the one there is left
    assert thumb_path(lib.path_of(LOADABLE, "A")).read_bytes() == PNG + b"a"
    assert not (tmp_path / "trash").exists()
    # a second run finds nothing to do
    report, loads = _run(rig)
    assert report["pending"] == 0 and loads == []


def test_redo_retakes_the_ones_there_and_a_folder_keeps_to_its_own(rig):
    lib = rig.lib
    for name in ("A", "party/B", "partying/C"):
        lib.write_thumb(rig.loaded_patch.save_as(name), PNG)
    lib.take_thumb_wants()
    report, loads = _run(rig, folder="party", redo=True)
    assert report["made"] == ["party/B"] and loads == ["party/B"]
    assert thumb_path(lib.path_of(LOADABLE, "party/B")).read_bytes() == PNG + b"b"
    assert thumb_path(lib.path_of(LOADABLE, "A")).read_bytes() == PNG


def test_a_patch_that_will_not_load_or_makes_no_picture_is_listed_and_the_rest_go_on(
        rig, monkeypatch):
    lib = rig.lib
    for name in ("A", "B", "C"):
        rig.loaded_patch.save_as(name)
    lib.take_thumb_wants()
    lib.path_of(LOADABLE, "A").write_text("{ not json")       # listed by its file's name now
    monkeypatch.setattr(tool, "PATIENCE", 3)
    report, _ = _run(rig, blind=("b",))
    assert report["made"] == ["C"]
    assert [name for name, _ in report["failed"]] == ["a", "B"]
    assert "did not load" in report["failed"][0][1] and "no picture" in report["failed"][1][1]
    assert not thumb_path(lib.path_of(LOADABLE, "B")).exists()


def test_a_patch_file_that_differs_afterwards_is_reported(rig):
    lib = rig.lib
    path = rig.loaded_patch.save_as("A")
    lib.take_thumb_wants()
    report = {"library": "", "pending": 0, "made": [], "failed": [], "changed": []}
    for _ in tool.script(SimpleNamespace(library=lib), report, None, False, 1):
        lib.take_thumb_wants()
        path.write_text(path.read_text() + "\n")
        lib.write_thumb(path, PNG)
    assert report["changed"] == ["a.json"]
