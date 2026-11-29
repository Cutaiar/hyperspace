"""tools/migrate_library.py — a library's old files lifted to the schemas
the app reads, once: each loadable patch migrated by `tools/migration/`,
then loaded and saved by the app, a fixed-point and a picture check on the
golden rig deciding what is written; each show to its install file.

Every test runs on a scratch library under tmp_path, the machine home
(`HYPERSPACE_HOME`, the backup's place) the conftest's tmp one."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "fixtures" / "presets"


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


def test_the_clouds_are_the_checked_list_and_an_empty_list_is_the_list(tmp_path):
    """As the app reads it (`config.listed_devices`): a role trimmed, a duplicate dropped;
    a list that reads, even empty, is the list — the config's seed is not read then."""
    tool = _tool()
    lib, home = tmp_path / "lib", tmp_path / "home"
    lib.mkdir()
    home.mkdir()
    (home / "config.toml").write_text('[[devices]]\nrole = "seed"\nkind = "cloud"\nfile = "x.npz"\n')
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": []}))
    assert tool.cloud_roles_of(lib, home) == ()
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": [
        {"role": " scan ", "kind": "cloud", "file": "x.npz"},
        {"role": "scan", "kind": "cloud", "file": "y.npz"}]}))
    assert tool.cloud_roles_of(lib, home) == ("scan",)
    (lib / "devices.json").write_text("{ not json")
    assert tool.cloud_roles_of(lib, home) == ("seed",)


# ---------------------------------------------------------------- a whole old library, lifted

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


def test_the_tool_lifts_an_old_library_that_the_app_then_opens(tmp_path, monkeypatch, capsys):
    """A dry run writes nothing. `--apply` backs the library up first, then
    lifts the loadable patch to `/13` — the show's eye handed to it, the pan
    in world units, the route kept — and the show to its install file, both
    of which the app then opens with nothing to say."""
    from hyperspace import headless, loadable
    from hyperspace.library import LOADABLE

    tool = _tool()
    lib = _old_library(tmp_path / "lib")
    machine = tmp_path / "machine"
    monkeypatch.setenv("HYPERSPACE_HOME", str(machine))
    before = _tree(lib)
    assert tool.main(["--library", str(lib)], picture=same_picture, running=_closed) == 0
    assert _tree(lib) == before
    out = capsys.readouterr().out
    assert "old.json" in out and "hyperspace.preset/2" in out
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    (backup,) = [p for p in machine.iterdir() if p.name.startswith(tool.BACKUP_PREFIX)]
    assert (backup / "loadable" / "old.json").read_bytes() == before["loadable/old.json"][0]
    doc = json.loads((lib / "loadable" / "old.json").read_text())
    assert doc["schema"] == loadable.SAVE_SCHEMA
    assert doc["values"]["eye.fov"] == 30.0 and doc["values"]["camera.pan.x"] == 0.5
    assert doc["routes"] == [{"source": "lfo:0", "target": "view.speed", "op": "push",
                              "value": 0.25}]
    install = json.loads((lib / "installs" / "rig.json").read_text())
    assert install["schema"] == "hyperspace.install/1" and "eye.fov" not in install["tuning"]
    app = headless.make_app(lib, machine=tmp_path / "other")
    assert app.lib.load(LOADABLE, "OLD") == [] and app.loaded_patch.notes == []
    assert app.lib.install.load("rig", startup=False) == []
    # a second run finds nothing to do
    after = _tree(lib)
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert {k: v[0] for k, v in _tree(lib).items()} == {k: v[0] for k, v in after.items()}


def test_a_current_file_is_left_byte_for_byte(tmp_path, monkeypatch):
    """A `/13` the app has loaded and saved is already what the tool would
    write: checked, and left as it is."""
    from hyperspace import headless

    tool = _tool()
    home = tmp_path / "home"
    app = headless.make_app(home)
    path = app.loaded_patch.save_as("NOW")
    path.write_bytes(headless.resave(path, tmp_path / "once")[0])   # (its ints read as floats)
    text = path.read_bytes()
    r = tool.check(path, home, tmp_path / "scratch", picture=same_picture)
    assert r.ok and r.unchanged and r.notes == [] and r.old == r.new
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
    doc = json.loads((lib / "installs" / "room.json").read_text())
    assert doc["schema"] == "hyperspace.install/1" and doc["tuning"]["tempo.bpm"] == 128.0
    # and the run after (its emptied `projects/` gone) has nothing to do
    backups = sorted((tmp_path / "machine").iterdir())
    assert tool.main(["--library", str(lib), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert sorted((tmp_path / "machine").iterdir()) == backups


def test_apply_lifts_a_current_file_that_still_names_a_retired_word(tmp_path, monkeypatch,
                                                                     capsys):
    """A `/13` whose frame still holds the old look-back is work for
    `--apply` (backed up first), and the run after finds nothing to do."""
    from hyperspace import loadable

    tool = _tool()
    lib = tmp_path / "lib"
    (lib / "loadable").mkdir(parents=True)
    path = lib / "loadable" / "wake.json"
    path.write_text(json.dumps({
        "schema": loadable.SAVE_SCHEMA, "name": "WAKE", "values": {},
        "graph": {"frame": "wired", "nodes": [], "wires": [
            {"from": "shape", "to": "scene.geometry"},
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
