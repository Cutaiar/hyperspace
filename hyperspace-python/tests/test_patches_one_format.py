"""Plan 50: one saved format — a patch, a group and a loadable patch are one
document shape (`patches.shape_of`); every fragment comes in through one
ladder (`patches.forward`: a ``patch/1`` and a ``hyperspace.preset/1``
module preset read as their ``patch/2``); a module preset is a **patch of
one param group** under ``<library>/patches/<group>/``, loaded from its
strip as a spawn that replaces that group's values; and the migration
tool's step moves a library's module presets and ``/1`` patches into the
shape, a backup first.

Old files are opened end to end (REVIEW.md: not only the converter): an
old module preset in a group's folder loads from the strip, an old
``patch/1`` spawns from GRAPH's library door."""

from __future__ import annotations

import copy
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest

from hyperspace import headless, patches
from hyperspace.library import PATCHES, LibraryError

ROOT = Path(__file__).resolve().parents[1]
ACID_WASH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash.json"
OLD_MODULE = {"schema": "hyperspace.preset/1", "group": "dream", "name": "OLD",
              "note": "a module patch from before plan 50",
              "values": {"dream.mix": 0.25, "dream.echoes": 12}}


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------- the ladder and the shape

def test_the_one_ladder_reads_every_fragment_as_its_newest():
    old = copy.deepcopy(OLD_MODULE)
    new = patches.forward(old)
    assert old == OLD_MODULE                                   # the input is never changed
    assert new == {"schema": "hyperspace.patch/3", "name": "OLD",
                   "note": "a module patch from before plan 50", "group": "dream",
                   "values": {"dream.mix": 0.25, "dream.echoes": 12}}
    one = json.loads(ACID_WASH.read_text())
    assert one["schema"] == "hyperspace.patch/1"
    two = patches.forward(one)
    assert two == {**one, "schema": "hyperspace.patch/3"}     # (plan 89: no copy to move)
    assert patches.forward(two) == two                        # /3 is a fixed point
    assert patches.check(one) == [] and patches.check(two) == []
    for bad, words in (({"schema": "hyperspace.patch/4"}, "newer than this build"),
                       ({"schema": "hyperspace.preset/10"}, "is not a hyperspace.patch"),
                       ({"schema": "hyperspace.preset/2", "group": "dream"}, "newer"),
                       ({"name": "no schema"}, "is not a hyperspace.patch")):
        with pytest.raises(ValueError, match=words):
            patches.forward(bad)


def test_a_group_patch_spawns_as_its_values_replacing_its_group():
    doc = patches.forward(OLD_MODULE)
    assert patches.check(doc) == []
    landing = patches.spawn(doc, patches.Host())
    assert landing.replaces == "dream" and landing.values == OLD_MODULE["values"]
    assert landing.conflicts == () and landing.nodes == () and landing.group == {}
    # a group patch holds values only: the canvas, rows and voices are refused in words
    said = patches.check({**doc, "routes": [], "nodes": []})
    assert said == [patches.GROUP_ONLY_WORDS.format(key="nodes", group="dream"),
                    patches.GROUP_ONLY_WORDS.format(key="routes", group="dream")]
    assert patches.read(doc).group == "dream" and patches.read(doc).layout == {}


# ---------------------------------------------------------------- end to end

# a retired look-back knob's line in a saved file (plan 90 H2), and every old
# dream knob's (H3: a dream off and undriven is left out, its ids with it)


# (plan 90 H3: the dream group's presets are retired — tests/test_dream_migration.py —
# so a module preset here is the camera's)
WIDE = {"schema": "hyperspace.patch/3", "name": "wide", "group": "camera",
        "values": {"camera.zoom": 0.7}}
OLD_CAMERA = {"schema": "hyperspace.preset/1", "group": "camera", "name": "OLD",
              "note": "a module patch from before plan 50", "values": {"camera.zoom": 0.4}}


def test_a_module_preset_lives_and_loads_as_a_patch_of_its_group(tmp_path):
    folder = tmp_path / PATCHES / "camera"
    folder.mkdir(parents=True)
    (folder / "wide.json").write_text(json.dumps(WIDE))
    app = headless.make_app(tmp_path)
    lib, reg = app.lib, app.reg
    assert lib.list("camera") == ["wide"]
    # never among the spawnable patches, and refused by name at GRAPH's door
    assert lib.list(PATCHES) == []
    assert lib.load("camera", "wide") == [] and not lib.warning
    assert reg["camera.zoom"].value == pytest.approx(0.7)
    assert lib.current("camera") == "wide" and not lib.is_dirty("camera")
    # a save writes the one shape into the group's folder
    reg["camera.zoom"].set_value(0.9)
    path = lib.save_as("camera", "WIDER")
    assert path == tmp_path / PATCHES / "camera" / "wider.json"
    doc = json.loads(path.read_text())
    assert doc["schema"] == "hyperspace.patch/3" and doc["group"] == "camera"
    assert doc["values"]["camera.zoom"] == pytest.approx(0.9)
    assert set(doc) == {"schema", "name", "group", "values", "units"}   # (the camera's units)
    assert lib.list(PATCHES) == []
    with pytest.raises(LibraryError, match="a patch of the camera group"):
        shutil.copy(path, tmp_path / PATCHES / "loud.json")
        lib._sync()
        lib.read_patch("loud")


def test_an_old_module_preset_in_its_folder_opens_end_to_end(tmp_path):
    folder = tmp_path / PATCHES / "camera"
    folder.mkdir(parents=True)
    (folder / "old.json").write_text(json.dumps(OLD_CAMERA))
    app = headless.make_app(tmp_path)
    assert app.lib.list("camera") == ["OLD"]
    assert app.lib.load("camera", "OLD") == [] and not app.lib.warning
    assert app.reg["camera.zoom"].value == pytest.approx(0.4)
    # a re-save writes it in today's words, where it was
    path = app.lib.overwrite("camera")
    assert path == folder / "old.json"
    saved = json.loads(path.read_text())
    assert saved["schema"] == "hyperspace.patch/3" and saved["group"] == "camera"


def test_an_old_patch_1_reads_as_its_2_through_the_library(tmp_path):
    (tmp_path / PATCHES).mkdir(parents=True)
    shutil.copy(ACID_WASH, tmp_path / PATCHES / "acid-wash.json")
    app = headless.make_app(tmp_path)
    doc = app.lib.read_patch("acid-wash")
    assert doc["schema"] == "hyperspace.patch/3"
    host = patches.Host.of(app.loaded_patch.graph.spec, app.router.table, app.loaded_patch.banks())
    landing = patches.spawn(doc, host)
    assert {e.get("file") for e in landing.nodes if e.get("kind") == "effect"} == {
        "acid", "wobble"}
    assert landing.replaces == ""


# ---------------------------------------------------------------- the migration's step

def _old_library(root: Path) -> Path:
    (root / "loadable").mkdir(parents=True)
    (root / "dream").mkdir()
    (root / "dream" / "old.json").write_text(json.dumps(OLD_MODULE))
    (root / "dream" / ".tmp.json").write_text("{}")
    (root / "camera").mkdir()
    (root / "camera" / "wide.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/1", "name": "Wide",
         "values": {"camera.zoom": 0.7}, "units": {"camera.pan": "world"}}))
    (root / "fx").mkdir()
    (root / "fx" / "wobbly.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/1", "group": "fx", "name": "wobbly", "values": {}}))
    (root / PATCHES).mkdir()
    shutil.copy(ACID_WASH, root / PATCHES / "acid-wash.json")
    return root


def test_the_tool_moves_module_presets_and_patch_1_into_the_shape(tmp_path):
    tool = _tool()
    root = _old_library(tmp_path / "lib")
    moves, left = tool.group_plan(root)
    assert sorted((s.relative_to(root).as_posix(), d.relative_to(root).as_posix())
                  for s, d, _ in moves) == [
        ("camera/wide.json", "patches/camera/wide.json"),
        ("patches/acid-wash.json", "patches/acid-wash.json")]
    # (plan 90 H3: the dream group is retired, as the fx group was)
    retired = ["dream/old.json: a retired group's — deleted",
               "fx/wobbly.json: a retired group's — deleted"]
    assert left == retired
    assert (root / "dream" / "old.json").is_file()            # planning writes nothing
    assert tool.group_write(moves) == []
    assert not (root / "camera").exists()                     # an emptied folder goes
    assert sorted(p.name for p in (root / "dream").iterdir()) == [".tmp.json", "old.json"]
    assert (root / "fx" / "wobbly.json").is_file()
    wide = json.loads((root / PATCHES / "camera" / "wide.json").read_text())
    assert wide == {"schema": "hyperspace.patch/3", "name": "Wide", "group": "camera",
                    "values": {"camera.zoom": 0.7}, "units": {"camera.pan": "world"}}
    acid = json.loads((root / PATCHES / "acid-wash.json").read_text())
    assert acid["schema"] == "hyperspace.patch/3"
    assert tool.group_plan(root) == ([], retired)
    # and the app opens what the step wrote
    app = headless.make_app(root)
    assert app.lib.list("camera") == ["Wide"] and app.lib.load("camera", "Wide") == []
    assert app.reg["camera.zoom"].value == pytest.approx(0.7)
    assert app.lib.list(PATCHES) == ["acid wash"]


def test_the_tool_dry_run_writes_nothing_and_apply_backs_up_first(tmp_path, monkeypatch, capsys):
    tool = _tool()
    root = _old_library(tmp_path / "lib")
    machine = tmp_path / "machine"
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    before = sorted(p.relative_to(root).as_posix() for p in root.rglob("*"))
    assert tool.main(["--library", str(root)]) == 0
    out = capsys.readouterr().out
    assert "patches to write as hyperspace.patch/3: 2" in out
    assert "dream/old.json: a retired group's — deleted" in out        # (plan 90 H3)
    assert sorted(p.relative_to(root).as_posix() for p in root.rglob("*")) == before
    assert tool.main(["--library", str(root), "--apply"]) == 0
    out = capsys.readouterr().out
    (backup,) = [p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX)]
    assert (backup / "dream" / "old.json").read_text() == json.dumps(OLD_MODULE)
    assert "wrote 2 patch(es) as hyperspace.patch/3" in out
    assert (root / PATCHES / "camera" / "wide.json").is_file()
    assert not (root / PATCHES / "dream").exists()


# ---------------------------------------------------------------- review fixes (PR #352)

def test_a_group_never_holds_the_meta_kinds_one_list_with_graphview():
    """Review fix 1: a media channel, a window, All outputs and a cloud are
    the rig's (`patches.FIXTURE_KINDS`, `graphview.FIXTURE_KINDS` the same list):
    Group refuses them, so a group never carries what no patch can."""
    from hyperspace import graph as G
    from hyperspace import graphview
    assert graphview.FIXTURE_KINDS is patches.FIXTURE_KINDS
    spec = G.read_graph({"frame": "wired", "wires": [
        {"from": "channel.a", "to": "warp.image"}, {"from": "warp", "to": "output.all.image"}]})
    held, said = patches.groupable(spec, None, ["render:channel.a", "render:warp",
                                                "render:output.all"])
    assert held.render == ("warp",)
    assert said == [patches.CHANNEL_WORDS.format(name="channel.a"),
                    patches.WINDOW_WORDS.format(name="output.all")]


def test_an_empty_group_key_is_one_refusal_and_one_reading():
    """Review fix 6: `check` and `shape_of` read the key the same way — a
    `group` present but empty or not text is a group patch's key that names
    nothing, refused in one line whatever else the file holds."""
    canvas = patches.forward(json.loads(ACID_WASH.read_text()))
    for bad in ("", None, 3):
        doc = {**canvas, "group": bad}
        assert patches.shape_of(doc) == patches.GROUP_SHAPE
        assert patches.check(doc) == [patches.GROUP_EMPTY_WORDS.format(value=bad)]
        assert not patches.names_group(doc)


def test_the_tool_says_an_unreadable_patch(tmp_path):
    """Review fix 5: a `patches/*.json` that does not read is left, said."""
    tool = _tool()
    root = _old_library(tmp_path / "lib")
    (root / PATCHES / "torn.json").write_text("{not json")
    _moves, left = tool.group_plan(root)
    assert "patches/torn.json: does not read — left as it is" in left


def test_to_moves_no_patch_with_or_without_apply(tmp_path, monkeypatch, capsys):
    """Review round 2: `--to` moves none — alone it writes only loadable patches into
    the folder; with `--apply` the tool refuses the pair before anything is
    read (and the apply path guards its plan the same way), so the module
    loadable patches and the `/1` patch are left as they were."""
    tool = _tool()
    root = _old_library(tmp_path / "lib")
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    before = {p.relative_to(root).as_posix(): p.read_bytes()
              for p in root.rglob("*") if p.is_file()}
    with pytest.raises(SystemExit):
        tool.main(["--library", str(root), "--to", str(tmp_path / "out"), "--apply"])
    assert tool.main(["--library", str(root), "--to", str(tmp_path / "out")]) == 0
    assert "patches to write" not in capsys.readouterr().out
    after = {p.relative_to(root).as_posix(): p.read_bytes()
             for p in root.rglob("*") if p.is_file()}
    assert after == before
    assert not (tmp_path / "machine").exists() or not any(
        p.name.startswith(tool.BACKUP_PREFIX) for p in (tmp_path / "machine").iterdir())
