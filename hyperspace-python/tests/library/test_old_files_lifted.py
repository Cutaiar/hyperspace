"""Old loadable patches and libraries lifted to the schemas the app reads."""

from __future__ import annotations

import copy
import importlib.util
import json
import os
import sys
from pathlib import Path

import pytest
from support.loadable import boot

from hyperspace import framewords, loadable, machinestore
from hyperspace import graph as G
from hyperspace.library import LibraryError
from tools.migration import graphmigrate, loadables, patternids
from tools.migration import shows as shows_tool

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def _tree(root: Path) -> dict[str, tuple[bytes, int]]:
    return {str(p.relative_to(root)): (p.read_bytes(), p.stat().st_mtime_ns)
            for p in sorted(root.rglob("*")) if p.is_file()}


def same_picture(path, *, library=None):
    """A stand-in for the golden rig: every file draws one picture."""
    return ["x"] * 8, []



def _old_library(root: Path) -> Path:
    """A library from before: a `/2` loadable patch (a pan in px, a route,
    no section) and a `/2` show holding the eye the patch drew through."""
    (root / "loadable").mkdir(parents=True)
    (root / "loadable" / "old.json").write_text(json.dumps({
        "schema": "hyperspace.preset/2", "name": "OLD",
        "values": {"view.bright": 1.5, "camera.pan.x": 162.0},
        "routes": [{"source": "lfo:0", "target": "view.speed", "op": "push", "value": 0.25}],
        "desk": [], "macros": {}}))
    (root / "projects").mkdir()
    (root / "projects" / "rig.hyp.json").write_text(json.dumps({
        "schema": "hyperspace.project/2", "name": "rig", "startup": "OLD", "bank": ["OLD"],
        "session": {"tempo.bpm": 128.0, "eye.fov": 30.0, "eye.distance": 5.0}}))
    return root


def _closed():
    return False, "Hyperspace is not open on this Mac"





def test_an_old_loadable_with_per_frame_echo_ids_is_lifted_in_seconds(rig):
    """An old loadable patch file that still names the per-frame
    `dream.decay` / `dream.every` is lifted as 60 Hz frames in seconds — its
    values, a hand push on the decay (the same throw of decays), a desk
    knob on it — and the migration says so, once. Its look-back is
    public parts, so the seconds land on them — the fade on the trail's
    (the same log range), the gap as the delay's rate — said by the
    look-back's own notes; the app then loads it with nothing to say."""
    from tools.migration.lookback import decay_per_frame, fade_of_decay

    graph = {"frame": "wired", "nodes": [{"kind": "hands", "laid": "over"},
                                         {"kind": "composite", "blend": "add"}],
             "wires": [{"from": "shape", "to": "scene.geometry"},
                       {"from": "pattern", "to": "shape.faces"},
                       {"from": "scene", "to": "lookback.image"},
                       {"from": "scene", "to": "composite.1.under"},
                       {"from": "lookback", "to": "composite.1.over"},
                       {"from": "composite.1", "to": "output.all.image"}]}
    old = {"schema": "hyperspace.loadable/12", "name": "OLDWAKE",
           "values": {"dream.on": True, "dream.decay": 0.93, "dream.every": 2},
           "routes": [{"source": "hand:right.z", "target": "dream.decay", "op": "push",
                       "value": -0.12}],
           "desk": [{"source": "cc:*:17", "target": "dream.decay", "op": "abs",
                     "feedback": "ring"}],
           "macros": {}, "graph": graph}
    got = loadables.migrate(old)
    said = [n for n in got.notes if not graphmigrate.is_parts_note(n)]
    assert len(said) == 1 and "look-back read in seconds" in said[0]
    assert any(n.startswith("lookback is public parts now") for n in got.notes)
    (rig.home / "loadable").mkdir(parents=True, exist_ok=True)
    (rig.home / "loadable" / "oldwake.json").write_text(json.dumps(got.doc))
    assert rig.loaded_patch.load("OLDWAKE") == [] and rig.loaded_patch.notes == []
    reg, table = rig.reg, rig.router.table
    assert reg["trail.1.fade"].value == pytest.approx(fade_of_decay(0.93))
    assert reg["delay.1.hz"].value == pytest.approx(30.0)           # every 2 frames at 60 Hz
    (row,) = table.routes()
    assert row.target == "trail.1.fade" and row.value < 0      # reach in: longer, as before
    # the throw spans as far as the old one (0.87 … 0.99 a frame), in
    # fade's own (log) norm about the base: reach in lasts, pull back snaps
    p = reg["trail.1.fade"]
    ends = [decay_per_frame(p._raw_value(p.norm + row.value * (u - 0.5))) for u in (0.0, 1.0)]
    assert ends[0] > 0.975 and ends[1] < 0.9, ends
    span = abs(p._raw_norm(fade_of_decay(0.99)) - p._raw_norm(fade_of_decay(0.87)))
    assert abs(row.value) == pytest.approx(span, abs=1e-3)
    assert any(b.target == "trail.1.fade" and b.source == "cc:*:17" for b in table.desk())


def test_a_wired_loadable_saves_as_the_one_schema_it_reads(rig):
    """Every save is the one schema a load reads — the frame edited or not —
    and a schema no build wrote is refused in its words."""
    assert loadable.VERSIONS == (28,) and loadable.SAVE_SCHEMA == "hyperspace.loadable/28"
    rig.loaded_patch.load_doc({"schema": loadable.SAVE_SCHEMA, "name": "edited", "values": {},
                               "graph": copy.deepcopy(framewords.FACTORY_SECTION)})
    section = rig.loaded_patch.graph.free_doc()
    assert section["frame"] == "wired"
    edited = {**section, "wires": [w for w in section["wires"]
                                   if w["to"] != "lookback.capture"]}
    assert rig.loaded_patch.document("edited")["schema"] == "hyperspace.loadable/28"
    rig.loaded_patch.graph.land(G.read_graph(edited), edited)
    doc = rig.loaded_patch.document("edited")
    assert doc["schema"] == "hyperspace.loadable/28" and doc["graph"] == edited
    (rig.home / "loadable").mkdir(parents=True, exist_ok=True)
    (rig.home / "loadable" / "eleven.json").write_text(json.dumps(
        {"schema": "hyperspace.preset/11", "name": "ELEVEN"}))
    rig.lib.poll()
    with pytest.raises(LibraryError, match="is not a hyperspace.loadable"):
        rig.lib.read("loadable", "ELEVEN")


def test_the_tool_lifts_an_old_library_that_the_app_then_opens(tmp_path, monkeypatch, capsys):
    """A dry run writes nothing. `--apply` backs the library up first, then
    lifts the loadable patch to `/14` — the show's eye handed to it, the pan
    in world units, the route kept — and the show to its install file, both
    of which the app then opens with nothing to say."""
    from hyperspace import headless, loadable
    from hyperspace.library import LOADABLE

    tool = _tool()
    lib = _old_library(tmp_path / "lib")
    machine = tmp_path / "machine"
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    before = _tree(lib)
    assert tool.main(["--library", str(lib), "--verbose"], picture=same_picture,
                     running=_closed) == 0
    assert _tree(lib) == before
    out = capsys.readouterr().out
    assert "old.json" in out and "hyperspace.preset/2" in out
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    (backup,) = [p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX)]
    assert (backup / "loadable" / "old.json").read_bytes() == before["loadable/old.json"][0]
    doc = json.loads((lib / "loadable" / "old.json").read_text())
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert doc["values"]["camera.1.fov"] == 30.0 and doc["values"]["shape.1.position.x"] == 0.5
    assert doc["routes"] == [{"source": "lfo:0", "target": "shape.1.speed", "op": "push",
                              "value": 0.25}]
    install = json.loads((lib / ".migrated" / "installs" / "rig.json").read_text())
    assert install["schema"] == "hyperspace.install/2" and "eye.fov" not in install["tuning"]
    assert machinestore.read(machine, machinestore.META)["values"] == install["tuning"]
    app = headless.make_app(lib, machine=machine)
    assert app.lib.load(LOADABLE, "OLD") == [] and app.loaded_patch.notes == []
    assert app.lib.error == ""
    # a second run finds nothing to do
    after = _tree(lib)
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert {k: v[0] for k, v in _tree(lib).items()} == {k: v[0] for k, v in after.items()}


def test_a_current_file_is_left_byte_for_byte(tmp_path, monkeypatch):
    """A `/14` the app has loaded and saved is already what the tool would
    write: checked, and left as it is."""
    from hyperspace import headless

    tool = _tool()
    home = tmp_path / "home"
    app = headless.make_app(home)
    path = app.loaded_patch.save_as("NOW")
    path.write_bytes(headless.resave(path, tmp_path / "once")[0])   # (its ints read as floats)
    text = path.read_bytes()
    r = tool.check(path, home, tmp_path / "scratch", picture=same_picture)
    assert r.ok and r.unchanged and r.notes == [loadable.NO_GRAPH_SAID] and r.old == r.new
    assert path.read_bytes() == text


def test_a_file_the_ladder_does_not_know_is_an_error_and_not_written(tmp_path):
    tool = _tool()
    path = tmp_path / "odd.json"
    path.write_text(json.dumps({"schema": "hyperspace.preset/11", "name": "ODD"}))
    r = tool.check(path, tmp_path, tmp_path / "scratch", picture=same_picture)
    assert not r.ok and "does not migrate" in r.error and r.data == b""


def test_a_library_of_shows_alone_is_lifted(tmp_path, monkeypatch):
    """A library holding a show and no loadable patch folder: the tool the
    app's refusal names lifts it, dry run and `--apply` alike."""
    tool = _tool()
    lib = tmp_path / "lib"
    (lib / "projects").mkdir(parents=True)
    (lib / "projects" / "room.hyp.json").write_text(json.dumps({
        "schema": "hyperspace.project/3", "name": "room", "bank": [],
        "session": {"tempo.bpm": 128.0}}))
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    assert tool.main(["--library", str(lib)], picture=same_picture, running=_closed) == 0
    assert not (lib / "installs").exists()
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    doc = json.loads((lib / ".migrated" / "installs" / "room.json").read_text())
    assert doc["schema"] == "hyperspace.install/2" and doc["tuning"]["tempo.bpm"] == 128.0
    # and the run after (its emptied `projects/` gone) has nothing to do
    backups = sorted((tmp_path / "machine").iterdir())
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert sorted((tmp_path / "machine").iterdir()) == backups


def test_apply_lifts_a_current_file_that_still_names_a_retired_word(tmp_path, monkeypatch,
                                                                     capsys):
    """A `/14` whose frame still holds the old look-back is work for
    `--apply` (backed up first), and the run after finds nothing to do."""
    from hyperspace import loadable

    tool = _tool()
    lib = tmp_path / "lib"
    (lib / "loadable").mkdir(parents=True)
    path = lib / "loadable" / "wake.json"
    path.write_text(json.dumps({
        "schema": loadable.SAVE_SCHEMA, "name": "WAKE", "values": {},
        "graph": {"frame": "wired", "nodes": [], "wires": [
            {"from": "shape.1", "to": "scene.geometry"},
            {"from": "scene", "to": "lookback.image"},
            {"from": "lookback", "to": "output.all.image"}]}}))
    old = path.read_bytes()
    machine = tmp_path / "machine"
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert "already moved" not in capsys.readouterr().out
    (backup,) = [p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX)]
    assert (backup / "loadable" / "wake.json").read_bytes() == old
    wires = json.loads(path.read_text())["graph"]["wires"]
    assert not any("lookback" in (w["from"], w["to"].partition(".")[0]) for w in wires)
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert "nothing to do" in capsys.readouterr().out


_EYE = {"eye.fov": 30.0, "eye.distance": 5.0}
_CAMERA_AT = [40, 50]


def _old_show(**extra) -> dict:
    """A show of the old schema: the eye in its meta controller, the camera
    node's GRAPH position in its layout."""
    return {"schema": shows_tool.PROJECT_V2, "name": "rig", "bank": [None] * 8,
            "session": {"tempo.bpm": 128.0, **_EYE},
            "layout": {"render:camera": _CAMERA_AT, "device:apc40": [1, 2]}, **extra}


def test_an_old_show_hands_its_eye_to_the_old_loadables_it_lifts():
    """What the tool hands an old loadable patch from the environment's show: the eye
    in its meta controller and the camera node's GRAPH position."""
    got = shows_tool.show_of(_old_show())
    assert got.eye == _EYE and got.camera_at == _CAMERA_AT


def test_an_install_in_old_ids_is_tidied_and_a_current_one_is_left():
    """An install file still holding an old show's leftovers is written in
    today's ids: the per-hands mirror and the hands' instance ids and the
    nudge and the analyzer's old scene ids dropped, the stick spring renamed,
    the camera out of its layout, the retired module groups (the scene's
    among them) out of `modules`, and a band module the library has no
    layout for gone with them. Then a fixed point."""
    old = {"schema": "hyperspace.install/1", "name": "rig", "bank": [], "startup": None,
           "tuning": {"tempo.bpm": 120.0, "tempo.nudge": 0.1, "ghost.mirror": True,
                      "ghost.2.mirror": False, "ghost.2.alpha": 0.5, "desk.pad.hz": 4.0,
                      "scene.select": 2, "scene.reset_all": False},
           "modules": {"band": "Balanced", "hands": "soft", "dream": "x", "scene": "club"},
           "layout": {"render:camera": [1, 2], "device:apc40": [3, 4]}}
    new = shows_tool.install_tidy(old)
    assert new["schema"] == "hyperspace.install/2"
    assert new["tuning"] == {"tempo.bpm": 120.0, "hands.mirror": True,
                             "desk.pad.duration": pytest.approx(0.25)}
    assert new["modules"] == {}
    assert new["layout"] == {"device:apc40": [3, 4]}
    assert shows_tool.install_tidy(new) is None
    assert old["tuning"]["ghost.2.mirror"] is False                # the input is untouched


def test_an_older_install_lifts_to_today_even_with_nothing_else_to_change(tmp_path):
    from tools.migration import leftovers
    doc = {"schema": "hyperspace.install/1", "name": "rig", "bank": [], "startup": None,
           "tuning": {"tempo.bpm": 120.0}, "modules": {}}
    assert shows_tool.install_tidy(doc) == {**doc, "schema": "hyperspace.install/2"}
    assert shows_tool.install_tidy({**doc, "schema": "hyperspace.install/3"}) is None
    trashed = tmp_path / "machine" / "trash" / "installs" / "rig.20261101-010101.json"
    trashed.parent.mkdir(parents=True)
    trashed.write_text(json.dumps(doc))
    steps = leftovers.install_steps(tmp_path / "lib", tmp_path / "machine")
    assert leftovers.apply(steps) == []
    assert json.loads(trashed.read_text())["schema"] == "hyperspace.install/2"
    kept = tmp_path / "machine" / leftovers.TRASH_BACKUP / "installs" / trashed.name
    assert json.loads(kept.read_text()) == doc                     # its old bytes kept
    assert leftovers.install_steps(tmp_path / "lib", tmp_path / "machine") == []


def test_the_bitmap_ids_become_the_medias_on_any_schema():
    """The one bitmap file's ids: its alpha is the faces pattern's media alpha (the file's own
    media alpha wins), every row and macro onto it moves, the file it named
    is said, the rest of its values dropped; a current file too."""
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "B",
           "values": {"view.bmp_alpha": 0.4, "view.bmp_file": "a.png", "view.bmp_amp": 0.2},
           "routes": [{"source": "lfo:0", "target": "view.bmp_alpha", "op": "push"}],
           "desk": [{"source": "cc:0:54", "target": "view.bmp_alpha", "op": "abs"}],
           "macros": {"macro.1": {"subs": [{"base": "view.bmp_alpha", "from": 0, "to": 1}]}}}
    out, notes = loadables.bitmap_ids(doc)
    assert out["values"] == {"pattern.1.media_alpha": 0.4}
    assert notes == ["bitmap file a.png is no longer read: put it on a media channel"]
    assert {r["target"] for r in out["routes"] + out["desk"]} == {"pattern.1.media_alpha"}
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "pattern.1.media_alpha"
    assert loadables.bitmap_ids(out) == (out, [])
    both = {**doc, "values": {"view.bmp_alpha": 0.4, "view.media_alpha": 0.9}}
    assert loadables.bitmap_ids(both)[0]["values"] == {"view.media_alpha": 0.9}
    # (the tool names it as today, the faces pattern's; with no pattern node in
    # the file's graph its value is dropped, said)
    got = loadables.migrate(doc)
    assert got.doc["desk"][0]["target"] == "pattern.1.media_alpha"
    assert got.notes == [*notes, patternids.NO_PATTERN_DROPPED.format(
        ids="pattern.1.media_alpha", node="pattern.1")]


def test_apply_moves_what_an_older_build_left_in_the_library_and_the_home(tmp_path,
                                                                           monkeypatch):
    """`--apply` writes an install in today's ids, deletes the retired module
    groups' folders, moves this Mac's trash out of its old folder names (Finder's
    metadata there failing nothing) and its `last_show` into this Mac's store; the run
    after finds nothing to do and makes no second backup."""
    tool = _tool()
    lib, machine = tmp_path / "lib", tmp_path / "machine"
    (lib / "installs").mkdir(parents=True)
    (lib / "installs" / "rig.json").write_text(json.dumps({
        "schema": "hyperspace.install/1", "name": "rig", "bank": [], "startup": None,
        "tuning": {"tempo.bpm": 120.0, "ghost.2.mirror": True}, "modules": {}}))
    (lib / "patches" / "dream").mkdir(parents=True)
    (lib / "patches" / "dream" / "wake.json").write_text("{}")
    (machine / "trash" / "presets" / "party").mkdir(parents=True)
    (machine / "trash" / "presets" / "party" / "trip.20261101-010101.json").write_text(
        loadable.dumps({"schema": loadable.SAVE_SCHEMA, "name": "TRIP", "values": {},
                        "desk": [{"source": "cc:0:54", "target": "view.bmp_alpha",
                                  "op": "abs"}]}))
    (machine / "trash" / "projects").mkdir(parents=True)
    (machine / "trash" / "projects" / "rig.hyp.20261101-010101.json").write_text(json.dumps({
        "schema": "hyperspace.project/3", "name": "rig", "bank": ["TRIP"],
        "session": {"tempo.bpm": 99.0}}))
    (machine / "last_show").write_text("rig\n")
    # Finder's metadata holds no one's data: no file to lift, no folder to keep
    for d in ("presets", "projects"):
        (machine / "trash" / d / ".DS_Store").write_bytes(b"\0")
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    assert tool.main(["--library", str(lib)], picture=same_picture, running=_closed) == 0
    assert (machine / "last_show").exists() and (lib / "patches" / "dream").exists()
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    rig = json.loads((lib / ".migrated" / "installs" / "rig.json").read_text())
    assert rig["schema"] == "hyperspace.install/2" and rig["tuning"] == {"tempo.bpm": 120.0}
    assert not (lib / "patches" / "dream").exists()
    trip = machine / "trash" / "loadable" / "party" / "trip.20261101-010101.json"
    assert json.loads(trip.read_text())["desk"][0]["target"] == "pattern.1.media_alpha"
    assert not (machine / "trash" / "presets").exists()
    assert not (machine / "trash" / "projects").exists()
    # the trashed show is a restorable install now
    rig = json.loads((machine / "trash" / "installs" / "rig.20261101-010101.json").read_text())
    assert rig["schema"] == "hyperspace.install/2" and rig["tuning"] == {"tempo.bpm": 99.0}
    assert not (machine / "last_show").exists()
    assert machinestore.read(machine, machinestore.LIBRARY) == {}
    assert machinestore.read(machine, machinestore.META)["values"] == {"tempo.bpm": 120.0}
    backups = sorted(p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX))
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert sorted(p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX)) == backups


def test_a_startup_patch_still_in_the_old_folder_is_kept(tmp_path, monkeypatch):
    """A library on the old layout alone (`presets/`, `projects/`): the show's startup
    and bank name a patch that is `loadable/`'s by the end of the run, so `--apply`
    keeps them, and the meta controller this Mac takes from it opens on it."""
    from hyperspace import headless

    tool = _tool()
    lib = tmp_path / "lib"
    (lib / "presets").mkdir(parents=True)
    (lib / "presets" / "intro.json").write_text(json.dumps({
        "schema": "hyperspace.preset/2", "name": "Intro", "values": {}, "routes": [],
        "desk": [], "macros": {}}))
    (lib / "projects").mkdir()
    (lib / "projects" / "room.hyp.json").write_text(json.dumps({
        "schema": "hyperspace.project/3", "name": "room", "startup": "Intro",
        "bank": ["Intro"], "session": {}}))
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    doc = json.loads((lib / ".migrated" / "installs" / "room.json").read_text())
    assert doc["startup"] == "Intro" and doc["bank"][0] == "Intro"
    assert (lib / "loadable" / "intro.json").is_file() and not (lib / "presets").exists()
    app = headless.make_app(lib, machine=tmp_path / "machine")
    assert (app.lib.meta_state.startup, app.lib.meta_state.bank[0]) == ("Intro", "Intro")
    assert app.lib.path_of("loadable", "Intro", loose=True) is not None


def test_move_library_refuses_a_home_with_patches_deep_in_the_old_folder(tmp_path):
    """A home whose old `presets/` holds patches only in a subfolder is still an
    older build's layout: refused before anything is copied."""
    spec = importlib.util.spec_from_file_location("move_library",
                                                  ROOT / "tools" / "move_library.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    home, dest = tmp_path / "home", tmp_path / "drive"
    (home / "presets" / "party").mkdir(parents=True)
    (home / "presets" / "party" / "intro.json").write_text("{}")
    (home / "installs").mkdir()
    (home / "installs" / "room.json").write_text("{}")
    with pytest.raises(SystemExit, match="presets"):
        mod.move(dest, home, out=lambda *_: None)
    assert not dest.exists()


def test_a_bare_name_of_a_patch_in_an_old_folder_takes_its_folder_or_is_left(tmp_path,
                                                                             monkeypatch):
    """The old layout named a patch in a folder of `presets/` by its leaf alone. A
    bare name that is one such patch becomes its `folder/NAME`; one that is two is
    reported and left as it is, never guessed."""
    tool = _tool()
    lib = tmp_path / "lib"
    for folder, name in (("party", "Intro"), ("a", "Twin"), ("b", "Twin")):
        (lib / "presets" / folder).mkdir(parents=True, exist_ok=True)
        (lib / "presets" / folder / f"{name.lower()}.json").write_text(json.dumps({
            "schema": "hyperspace.preset/2", "name": name, "values": {}, "routes": [],
            "desk": [], "macros": {}}))
    (lib / "projects").mkdir()
    (lib / "projects" / "room.hyp.json").write_text(json.dumps({
        "schema": "hyperspace.project/3", "name": "room", "startup": "Intro",
        "bank": ["Intro", "Twin"], "session": {}}))
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    moves, _ = tool.install_plan(lib)
    (move,) = moves
    doc = json.loads(move.data)
    assert doc["startup"] == "party/Intro" and doc["bank"][:2] == ["party/Intro", "Twin"]
    assert any("'Twin' could be any of a/Twin, b/Twin" in w for w in move.said)
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    doc = json.loads((lib / ".migrated" / "installs" / "room.json").read_text())
    assert doc["startup"] == "party/Intro" and doc["bank"][:2] == ["party/Intro", "Twin"]
    from hyperspace import headless
    app = headless.make_app(lib, machine=tmp_path / "other")
    assert app.lib.path_of("loadable", "party/Intro") is not None


def test_an_old_band_scene_row_finds_its_preset_moved_in_the_same_run(tmp_path, monkeypatch,
                                                                      capsys):
    """One run lifts an old module preset into ``patches/band/`` and an old
    bindings table whose button picked that scene: the dry run reads the
    preset's place from the planned move and writes nothing, and `--apply`
    lands the row on it."""
    from hyperspace.routing import FILE, bindings_path, refusal

    tool = _tool()
    lib, machine = tmp_path / "lib", tmp_path / "machine"
    (lib / "installs").mkdir(parents=True)
    (lib / "band").mkdir()
    for name in ("Kick & Sizzle", "Air & Lace"):
        stem = name.lower().replace(" & ", "-")
        (lib / "band" / f"{stem}.json").write_text(json.dumps(
            {"schema": "hyperspace.preset/1", "group": "band", "name": name, "values": {}}))
    machine.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    (machine / FILE).write_text(json.dumps({"schema": "hyperspace.bindings/3", "bindings": [
        {"source": "note:2:53", "target": "scene.select", "op": "set", "value": 1}]}))
    before, home_before = _tree(lib), _tree(machine)
    tool.main(["--library", str(lib)], picture=same_picture, running=_closed)
    assert _tree(lib) == before and _tree(machine) == home_before      # a preview writes nothing
    out = capsys.readouterr().out
    assert "note:2:53 → scene.select to note:2:53 → band.preset" in out and "dropped" not in out
    tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
              running=_closed)
    doc = json.loads(bindings_path(machine).read_text())     # the meta controller's rows now
    assert refusal(doc) is None
    # Air & Lace, Kick & Sizzle: its place is 1 (a row's default value)
    assert {"source": "note:2:53", "target": "band.preset", "op": "set"} in doc["bindings"]


def test_a_current_files_placements_and_echo_entries_are_left_out_wires_as_they_were():
    """A wired frame's effect entry that still says `after` / `into`, and an
    `echo` entry, were passed over by the reader that wrote the file: the
    tool leaves them out, said, and the frame reads with its wires as they
    stood."""
    wires = [{"from": "shape.1", "to": "scene.geometry"},
             {"from": "scene", "to": "output.all.image"}]
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "stale",
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "hands"},
                               {"kind": "effect", "file": "palette", "after": "scene"},
                               {"kind": "echo", "index": 2}],
                     "wires": wires}}
    with pytest.raises(G.GraphError):
        G.read_graph(doc["graph"])
    got = loadables.migrate(copy.deepcopy(doc), specs={"palette": (1, 1.0)})
    assert got.doc["graph"]["nodes"] == [{"kind": "hands"},
                                         {"kind": "effect", "file": "palette"}]
    assert got.doc["graph"]["wires"] == wires
    assert len(got.notes) == 2
    spec = G.read_graph(got.doc["graph"])
    assert spec.notes == () and [w.to_json() for w in spec.wires] == wires


def test_a_show_whose_patch_cannot_move_waits_for_the_next_run(tmp_path, monkeypatch):
    """Two different patches at one relative file name, `presets/party/intro.json`
    and `loadable/party/intro.json`: the old one cannot move, so the show naming it
    is not converted (its name would open the other patch) and the run says so. Once
    the other is moved aside, running again converts the show onto the right patch."""
    tool = _tool()
    lib = tmp_path / "lib"
    for folder, name in (("presets", "Intro"), ("loadable", "Other Look")):
        (lib / folder / "party").mkdir(parents=True)
        (lib / folder / "party" / "intro.json").write_text(json.dumps({
            "schema": "hyperspace.preset/2", "name": name, "values": {}, "routes": [],
            "desk": [], "macros": {}}))
    (lib / "projects").mkdir()
    show = lib / "projects" / "room.hyp.json"
    show.write_text(json.dumps({"schema": "hyperspace.project/3", "name": "room",
                                "startup": "Intro", "bank": ["Intro"], "session": {}}))
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    moves, left = tool.install_plan(lib)
    assert moves == [] and any("presets/party/intro.json cannot move" in w for w in left)
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 1
    assert show.is_file() and not (lib / "installs" / "room.json").exists()
    assert (lib / "presets" / "party" / "intro.json").is_file()
    # the other patch moved aside: running again converts the show
    (lib / "loadable" / "party" / "intro.json").rename(lib / "loadable" / "party" / "other.json")
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    doc = json.loads((lib / ".migrated" / "installs" / "room.json").read_text())
    assert doc["startup"] == "party/Intro" and doc["bank"][0] == "party/Intro"
    from hyperspace import headless
    app = headless.make_app(lib, machine=tmp_path / "other")
    got = app.lib.path_of("loadable", "party/Intro")
    assert got is not None and json.loads(got.read_text())["name"] == "Intro"


def _patch(path: Path, name: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"schema": "hyperspace.preset/2", "name": name, "values": {},
                                "routes": [], "desk": [], "macros": {}}))


def _room(lib: Path, startup: str) -> Path:
    (lib / "projects").mkdir(parents=True, exist_ok=True)
    show = lib / "projects" / "room.hyp.json"
    show.write_text(json.dumps({"schema": "hyperspace.project/3", "name": "room",
                                "startup": startup, "bank": [startup], "session": {}}))
    return show


def test_a_folder_where_an_old_patch_would_land_is_a_clash_said_not_a_crash(tmp_path,
                                                                            monkeypatch):
    """A folder at `loadable/party/intro.json`: the plan says the old patch cannot
    move there and leaves the show, rather than failing to read it."""
    tool = _tool()
    lib = tmp_path / "lib"
    _patch(lib / "presets" / "party" / "intro.json", "Intro")
    (lib / "loadable" / "party" / "intro.json").mkdir(parents=True)
    _room(lib, "Intro")
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    moves, left = tool.install_plan(lib)
    assert moves == []
    assert any("presets/party/intro.json cannot move: loadable/party/intro.json is a folder"
               in w for w in left)


def test_a_name_that_is_a_current_patch_is_not_held_back_by_another_folders_clash(
        tmp_path, monkeypatch):
    """`club/Intro` is `loadable/club/intro.json` exactly: an old `party/Intro` that
    cannot move (another patch in its place) is not what the show names, so the show
    is converted on its own patch."""
    tool = _tool()
    lib = tmp_path / "lib"
    _patch(lib / "loadable" / "club" / "intro.json", "Intro")
    _patch(lib / "presets" / "party" / "intro.json", "Intro")
    _patch(lib / "loadable" / "party" / "intro.json", "Other Look")
    _room(lib, "club/Intro")
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))
    moves, left = tool.install_plan(lib)
    (move,) = moves
    doc = json.loads(move.data)
    assert doc["startup"] == "club/Intro" and doc["bank"][0] == "club/Intro"
    assert not any("cannot move" in w for w in left)


def _three_old(root: Path) -> Path:
    """Three `/2` loadable patches, two in a folder of their own."""
    lib = _old_library(root)
    for k, folder in enumerate(("party", "party")):
        (lib / "loadable" / folder).mkdir(exist_ok=True)
        (lib / "loadable" / folder / f"old{k}.json").write_text(json.dumps({
            "schema": "hyperspace.preset/2", "name": f"OLD{k}",
            "values": {"view.bright": 1.0 + k / 4}, "routes": [], "desk": [], "macros": {}}))
    return lib


@pytest.mark.slow
def test_checks_in_worker_processes_find_what_checks_one_by_one_find(tmp_path):
    """Two workers on the golden rig give the same results, in the files'
    order, as the checks run one by one here; each result is said once."""
    tool = _tool()
    lib = _three_old(tmp_path / "lib")
    files = tool.loadable_files(lib)
    one = tool.check_all(files, lib, lib, tmp_path / "one", jobs=1)
    heard: list[str] = []
    two = tool.check_all(files, lib, lib, tmp_path / "two", jobs=2,
                         said=lambda r: heard.append(r.file))
    assert [r.file for r in two] == [tool.under_folder(lib, p) for p in files]
    assert sorted(heard) == sorted(r.file for r in two)
    assert [vars(r) for r in two] == [vars(r) for r in one]
    assert all(r.ok for r in two)


def test_a_picture_of_the_callers_own_is_checked_here_whatever_the_jobs(tmp_path):
    """A stand-in picture cannot reach a worker: the checks run in this process."""
    tool = _tool()
    lib = _three_old(tmp_path / "lib")
    drawn: list[str] = []

    def picture(path, *, library=None):
        drawn.append(path.name)
        return same_picture(path, library=library)

    rs = tool.check_all(tool.loadable_files(lib), lib, lib, tmp_path / "s", jobs=4,
                        picture=picture)
    assert len(rs) == 3 and all(r.ok for r in rs) and len(drawn) == 6


class _Out(list):
    """A stream that says whether it is a terminal and keeps what is written."""

    def __init__(self, tty: bool):
        super().__init__()
        self.tty = tty

    def isatty(self):
        return self.tty

    def write(self, text):
        self.append(text)

    def flush(self):
        pass


def test_progress_rewrites_one_line_on_a_terminal_and_ends_with_the_count():
    tool = _tool()
    out = _Out(tty=True)
    progress = tool.Progress(3, out)
    for r in (tool.Result("a.json"), tool.Result("b.json", fixed=True, picture="same")):
        progress(r)
    progress.end()
    assert all("\n" not in w and w.startswith("\r\x1b[K") for w in out[:-1])
    assert out[1] == "\r\x1b[Kchecked 2 of 3 loadable patches, 1 failed so far"
    assert out[-1] == "\r\x1b[Kchecked 2 of 3 loadable patches, 1 failed\n"


def test_progress_off_a_terminal_says_only_the_count_at_the_end():
    tool = _tool()
    out = _Out(tty=False)
    progress = tool.Progress(2, out)
    progress(tool.Result("a.json", fixed=True, picture="same"))
    progress.end()
    assert out == ["checked 1 of 2 loadable patches\n"]


def test_a_quiet_run_says_one_count_and_verbose_a_line_per_patch(tmp_path, monkeypatch, capfd):
    """What a check prints (the app's warnings, the GL driver) is gone from a
    quiet run; --verbose says each file and lets it through."""
    tool = _tool()
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "machine"))

    def chatty(path, *, library=None):
        print("CHATTER", file=sys.stderr, flush=True)
        os.write(2, b"DRIVER\n")
        return same_picture(path, library=library)

    for verbose in (False, True):
        lib = _three_old(tmp_path / f"lib{verbose}")
        argv = ["--library", str(lib), *(["--verbose"] if verbose else [])]
        assert tool.main(argv, picture=chatty, running=_closed) == 0
        got = capfd.readouterr()
        said = got.out + got.err
        lines = [ln for ln in said.splitlines() if " → 28 " in ln]
        if verbose:
            assert len(lines) == 3 and "CHATTER" in said and "DRIVER" in said
        else:
            assert not lines and "CHATTER" not in said and "DRIVER" not in said
            assert "checked 3 of 3 loadable patches\n" in got.out
