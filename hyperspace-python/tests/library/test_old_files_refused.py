"""The app reads the current schema of each file and nothing else: a
loadable patch of an older schema, an older patch or module preset, and a
show from before install files and an older install file are each refused whole, in words naming
tools/migrate_library.py — nothing lands, nothing is rewritten, the file is
byte for byte as it was, and the app goes on. A newer build's file says to
update this one; a schema no build wrote is no file of the kind."""

from __future__ import annotations

import copy
import json
import os
import shutil
from pathlib import Path

import pytest
from conftest import opened_last
from support.analyzer import engine

from hyperspace import headless, loadable, patches, schema
from hyperspace.control import Control
from hyperspace.library import INSTALL_SCHEMA, INSTALLS, LOADABLE, PATCHES, Library, LibraryError
from hyperspace.params import build_registry
from hyperspace.view import ViewState
from tools.migration import fragments

TOOL = "run tools/migrate_library.py"
ROOT = Path(__file__).resolve().parents[2]
ACID_WASH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash.json"
# the same patch as a `patch/1` (its depths already marked: nothing to retaper)
OLD_PATCH = {**json.loads(ACID_WASH.read_text()), "schema": "hyperspace.patch/1"}
OLD_MODULE = {"schema": "hyperspace.preset/1", "group": "dream", "name": "OLD",
              "note": "a module patch in the old format",
              "values": {"dream.mix": 0.25, "dream.echoes": 12}}
OLD_CAMERA = {"schema": "hyperspace.preset/1", "group": "camera", "name": "OLD",
              "note": "a module patch in the old format", "values": {"camera.zoom": 0.4}}
OLD_LOADABLES = ("hyperspace.preset/2", "hyperspace.preset/7", "hyperspace.preset/10",
                 "hyperspace.loadable/11", "hyperspace.loadable/12")


def _write(path, doc) -> tuple[bytes, int]:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc))
    os.utime(path, ns=(1_000_000_000, 1_000_000_000))
    return path.read_bytes(), path.stat().st_mtime_ns


def _as_it_was(path, was: tuple[bytes, int]) -> bool:
    return (path.read_bytes(), path.stat().st_mtime_ns) == was


@pytest.mark.parametrize("old", OLD_LOADABLES)
def test_an_old_loadable_is_refused_whole_and_left_untouched(tmp_path, old):
    app = headless.make_app(tmp_path)
    app.reg["shape.1.bright"].set(0.7)
    path = tmp_path / LOADABLE / "old.json"
    was = _write(path, {"schema": old, "name": "OLD", "values": {"view.bright": 1.9}})
    before = app.reg.snapshot(part="patch")
    with pytest.raises(LibraryError) as e:
        app.lib.load(LOADABLE, "OLD")
    assert str(e.value) == (f"old.json is a {old} file: this build reads "
                            f"{loadable.SAVE_SCHEMA} only — {TOOL}. The file is untouched")
    assert app.reg.snapshot(part="patch") == before            # nothing landed
    assert _as_it_was(path, was)                                # nothing rewritten
    # and the app goes on: a current file loads
    _write(tmp_path / LOADABLE / "now.json", {"schema": loadable.SAVE_SCHEMA, "name": "NOW",
                                              "graph": {"frame": "wired"},
                                              "values": {"shape.1.bright": 1.2}})
    app.lib._sync()
    assert app.lib.load(LOADABLE, "NOW") == [] and app.reg["shape.1.bright"].value == 1.2


def test_load_doc_refuses_an_old_document_in_the_same_words(tmp_path):
    """The one door every road comes through (an undo, a hot file, a tool's
    resave): an old document handed straight to the loader is refused."""
    app = headless.make_app(tmp_path)
    with pytest.raises(LibraryError, match=f"a hyperspace.preset/6 file: .* {TOOL}"):
        app.loaded_patch.load_doc({"schema": "hyperspace.preset/6", "name": "x", "values": {}})


@pytest.mark.parametrize("doc, words", [
    ({"schema": f"{schema.LOADABLE_KIND}/{schema.SAVE_VERSION + 1}"}, "saved by a newer build"),
    ({"schema": "hyperspace.preset/11"}, "is not a hyperspace.loadable"),
    ({"schema": "hyperspace.patch/4"}, "is not a hyperspace.loadable"),
    ({}, "is not a hyperspace.loadable"),
])
def test_a_newer_or_unknown_loadable_is_refused_in_its_words(tmp_path, doc, words):
    app = headless.make_app(tmp_path)
    path = tmp_path / LOADABLE / "odd.json"
    was = _write(path, {"name": "ODD", "values": {}, **doc})
    with pytest.raises(LibraryError, match=words):
        app.lib.load(LOADABLE, "ODD")
    assert _as_it_was(path, was)


@pytest.mark.parametrize("old", ["hyperspace.patch/1", "hyperspace.patch/2",
                                 "hyperspace.patch/3", "hyperspace.patch/4"])
def test_an_old_patch_is_refused_at_the_spawn_door_and_left_untouched(tmp_path, old):
    app = headless.make_app(tmp_path)
    path = tmp_path / PATCHES / "old.json"
    was = _write(path, {"schema": old, "name": "old", "nodes": [], "wires": []})
    with pytest.raises(LibraryError, match=TOOL):
        app.lib.read_patch("old")
    assert _as_it_was(path, was)
    assert old != patches.SCHEMA


def test_an_old_module_preset_is_refused_at_its_groups_strip_and_left_untouched(tmp_path):
    app = headless.make_app(tmp_path)
    zoom = app.reg["shape.1.scale"].value
    path = tmp_path / PATCHES / "camera" / "wide.json"
    was = _write(path, {"schema": "hyperspace.preset/1", "group": "camera", "name": "Wide",
                        "values": {"camera.zoom": 0.3}})
    with pytest.raises(LibraryError, match=TOOL):
        app.lib.load("camera", "Wide")
    assert app.reg["shape.1.scale"].value == zoom and _as_it_was(path, was)


OLD_INSTALL = {"schema": "hyperspace.install/1", "name": "old", "bank": ["X"], "startup": None,
               "tuning": {"master.gain": 2.0, "band.0.atk": 0.3, "tempo.bpm": 99.0},
               "modules": {"band": "Balanced"}}


@pytest.mark.parametrize("old", ["hyperspace.project/2", "hyperspace.project/3",
                                 "hyperspace.install/1"])
def test_an_old_show_or_install_is_refused_whole_and_left_untouched(tmp_path, old):
    app = headless.make_app(tmp_path)
    tuning = app.lib.install.session
    path = tmp_path / INSTALLS / "old.json"
    was = _write(path, {**OLD_INSTALL, "schema": old, "session": {"tempo.bpm": 99.0}})
    with pytest.raises(LibraryError) as e:
        app.lib.install.load("old")
    assert INSTALL_SCHEMA == "hyperspace.install/2"
    assert str(e.value) == (f"old.json is a {old} file: this build reads "
                            f"{INSTALL_SCHEMA} only — {TOOL}. The file is untouched")
    assert app.lib.install.session == tuning and app.lib.install.bank[0] is None
    assert _as_it_was(path, was)


def test_a_launch_on_a_remembered_old_install_opens_untitled_in_words(tmp_path):
    path = tmp_path / INSTALLS / "old.json"
    was = _write(path, OLD_INSTALL)
    audio, _lst = engine()
    control = Control(audio)
    launch = Library(opened_last(tmp_path, "old"), period=0.0)
    reg = build_registry(ViewState(), control, audio, launch.install)
    control.library = launch
    launch.attach(reg)
    assert launch.install.path is None and launch.install.bank[0] is None
    assert "old.json is a hyperspace.install/1 file" in launch.error and TOOL in launch.error
    with pytest.raises(LibraryError, match=TOOL):
        launch.install.save("old")
    assert launch.install.path is None and _as_it_was(path, was)


@pytest.mark.parametrize("old", ["hyperspace.project/2", "hyperspace.install/1"])
def test_a_save_never_writes_over_an_old_show_or_install(tmp_path, old):
    """Saving an install over a file that holds an old show or install is
    refused in the same words: the old file stays, byte for byte, for the
    tool, and the open install keeps its own name and file."""
    app = headless.make_app(tmp_path)
    path = tmp_path / "installs" / "room.json"
    was = _write(path, {**OLD_INSTALL, "schema": old, "name": "Room",
                        "session": {"tempo.bpm": 99.0}})
    pr = app.lib.install
    held = (pr.name, pr.path)
    assert pr.path_for("Room") == path
    with pytest.raises(LibraryError, match=f"not written: room.json is a "
                                           f"{old} file: .* {TOOL}"):
        pr.save("Room")
    assert _as_it_was(path, was) and (pr.name, pr.path) == held


def test_the_tools_ladder_lifts_every_fragment_to_the_current_patch():
    old = copy.deepcopy(OLD_MODULE)
    new = fragments.forward(old)
    assert old == OLD_MODULE                                   # the input is never changed
    assert new == {"schema": patches.SCHEMA, "name": "OLD",
                   "note": "a module patch in the old format", "group": "dream",
                   "values": {"dream.mix": 0.25, "dream.echoes": 12}}
    four = fragments.forward(OLD_PATCH)
    assert four == {**OLD_PATCH, "schema": patches.SCHEMA}    # no copy to move
    assert fragments.forward(four) == four                    # the current one is a fixed point
    assert patches.check(four) == []
    for bad, words in (({"schema": f"{patches.KIND}/{patches.VERSION + 1}"}, "newer than this build"),
                       ({"schema": "hyperspace.preset/10"}, "is not a hyperspace.patch"),
                       ({"name": "no schema"}, "is not a hyperspace.patch")):
        with pytest.raises(ValueError, match=words):
            fragments.forward(bad)


def test_the_app_reads_the_current_patch_and_refuses_an_older_one_in_words():
    four = fragments.forward(OLD_PATCH)
    assert patches.forward(four) == four
    for old in (OLD_PATCH, OLD_MODULE, {**four, "schema": "hyperspace.patch/5"}):
        with pytest.raises(ValueError, match=r"older than .* run tools/migrate_library\.py"):
            patches.forward(old)
    assert patches.check(OLD_PATCH) == [
        f"schema 'hyperspace.patch/1' is not {patches.SCHEMA}"]
    for bad, words in (({"schema": f"{patches.KIND}/{patches.VERSION + 1}"}, "newer than this build"),
                       ({"schema": "hyperspace.preset/10"}, "is not a hyperspace.patch"),
                       ({"schema": "hyperspace.preset/2", "group": "dream"}, "newer"),
                       ({"name": "no schema"}, "is not a hyperspace.patch")):
        with pytest.raises(ValueError, match=words):
            patches.forward(bad)


def test_an_old_module_preset_in_its_folder_is_refused_whole_and_left_untouched(tmp_path):
    folder = tmp_path / PATCHES / "camera"
    folder.mkdir(parents=True)
    text = json.dumps(OLD_CAMERA)
    (folder / "old.json").write_text(text)
    app = headless.make_app(tmp_path)
    zoom = app.reg["shape.1.scale"].value
    with pytest.raises(LibraryError, match=r"old\.json: .* run tools/migrate_library\.py"):
        app.lib.load("camera", "OLD")
    assert app.reg["shape.1.scale"].value == zoom           # nothing landed
    assert (folder / "old.json").read_text() == text      # and the file is as it was


def test_an_old_patch_is_refused_at_the_library_door_and_the_current_one_spawns(tmp_path):
    (tmp_path / PATCHES).mkdir(parents=True)
    text = json.dumps(OLD_PATCH)
    (tmp_path / PATCHES / "acid-wash.json").write_text(text)
    app = headless.make_app(tmp_path)
    with pytest.raises(LibraryError, match="run tools/migrate_library.py"):
        app.lib.read_patch("acid wash")
    assert (tmp_path / PATCHES / "acid-wash.json").read_text() == text
    shutil.copy(ACID_WASH, tmp_path / PATCHES / "acid-wash.json")
    app.lib._sync()
    doc = app.lib.read_patch("acid wash")
    assert doc["schema"] == patches.SCHEMA
    host = patches.Host.of(app.loaded_patch.graph.spec, app.router.table, app.loaded_patch.banks())
    landing = patches.spawn(doc, host)
    assert {e.get("file") for e in landing.nodes if e.get("kind") == "effect"} == {
        "acid", "wobble"}
    assert landing.replaces == ""
