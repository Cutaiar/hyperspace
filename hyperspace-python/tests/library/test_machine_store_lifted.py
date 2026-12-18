"""The one-purpose files an older build kept in the machine home, lifted into this Mac's
store by `tools/migrate_library.py`: what each said is what the app reads after."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from hyperspace import machinestore, placement
from hyperspace.library import Library
from hyperspace.machinestore import FILE, LIBRARY, SCHEMA
from tools.migration import machinestore as lift

ROOT = Path(__file__).resolve().parents[2]


def _doc(home) -> dict:
    return json.loads((home / FILE).read_text())


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


WINDOWS_OLD = {"schema": "hyperspace.windows/1",
               "control": {"x": 300, "y": 90, "w": 960, "h": 900, "screen": "Built-in"},
               "render": [None], "displays": {"TV": {"x": 1, "y": 2, "w": 800, "h": 600}}}


def _old_home(home: Path) -> None:
    home.mkdir(parents=True, exist_ok=True)
    (home / "last_install").write_text("rig\n")
    (home / "recent_patches").write_text("party/BETA\nALPHA\n\nparty/BETA\n")
    (home / "launch_opens").write_text("screen\n")
    (home / "ui.json").write_text(json.dumps(
        {"pane": {"open": {"faces": True}}, "graph": {"side_w": 300, "side_open": False}}))
    (home / "windows.json").write_text(json.dumps(WINDOWS_OLD))
    (home / "publish.here.json").write_text(json.dumps({"ndi": {"1": "", "2": "B out 2"}}))


def test_the_old_files_become_the_store_and_the_app_reads_what_they_said(tmp_path):
    home = tmp_path / "home"
    _old_home(home)
    # the app reads no old file
    lib = Library(home, period=0.0)
    assert (lib.recent_held(), lib.launch) == ([], "startup")
    assert placement.load(home) == {}
    from hyperspace.media import publish
    assert publish.load_here(home) == {}
    got, problems = lift.plan(home)
    assert got is not None and problems == []
    assert (home / "last_install").exists() and not (home / FILE).exists()   # a plan writes nothing
    kept, problems = lift.write(got)
    assert problems == []
    assert sorted(p.name for p in home.iterdir() if p.is_file()) == [FILE]
    assert sorted(p.name for p in (kept / "home").iterdir()) == [
        "last_install", "launch_opens", "publish.here.json", "recent_patches", "ui.json",
        "windows.json"]
    assert json.loads((kept / "home" / "windows.json").read_text()) == WINDOWS_OLD
    assert _doc(home) == {
        "schema": SCHEMA,
        "library": {"last_install": "rig", "recent_patches": ["party/BETA", "ALPHA"],
                    "launch_opens": "screen"},
        "panel": {"graph": {"side_w": 300, "side_open": False}},
        "windows": {k: v for k, v in WINDOWS_OLD.items() if k != "schema"},
        "publish": {"ndi": {"1": "", "2": "B out 2"}}}
    from hyperspace import ui_graph

    lib = Library(home, period=0.0)
    assert (lift.last_install(home), lib.recent_held(), lib.launch) == (
        "rig", ["party/BETA", "ALPHA"], "screen")
    assert (ui_graph.read_side(home), ui_graph.read_open(home)) == (300.0, False)
    assert placement.load(home)["control"]["x"] == 300
    assert publish.load_here(home) == {1: "", 2: "B out 2"}
    assert lift.plan(home) == (None, [])                             # a second run: nothing


def test_a_key_the_store_holds_wins_and_files_that_do_not_read_carry_nothing(tmp_path):
    home = tmp_path
    machinestore.write(home, LIBRARY, {"last_install": "mine"})
    (home / "last_show").write_text("theirs\n")
    (home / "launch_opens").write_text("newest\n")
    (home / "ui.json").write_text("[1, 2]")
    (home / "windows.json").write_text(json.dumps({"schema": "hyperspace.windows/9"}))
    got, problems = lift.plan(home)
    assert got is not None and problems == []
    assert "'newest' is no choice a launch knows" in "; ".join(got.notes)
    _kept, problems = lift.write(got)
    assert problems == []
    assert _doc(home) == {"schema": SCHEMA, "library": {"last_install": "mine"}}
    assert not any((home / n).exists() for n in lift.OLD_FILES)


def test_last_show_alone_is_the_install_opened_last(tmp_path):
    (tmp_path / "last_show").write_text("rig\n")
    assert lift.last_install(tmp_path) == "rig"
    got, _ = lift.plan(tmp_path)
    assert got is not None
    lift.write(got)
    assert machinestore.read(tmp_path, LIBRARY) == {"last_install": "rig"}
    assert lift.last_install(tmp_path) == "rig"


def test_a_store_of_another_schema_stops_the_lift_and_the_old_files_stay(tmp_path):
    _old_home(tmp_path)
    newer = json.dumps({"schema": "hyperspace.machine/2"})
    (tmp_path / FILE).write_text(newer)
    got, problems = lift.plan(tmp_path)
    assert got is None and len(problems) == 1 and "not lifted into it" in problems[0]
    assert (tmp_path / FILE).read_text() == newer and (tmp_path / "last_install").exists()


def test_the_tool_lifts_this_macs_files_with_no_library_there(tmp_path, monkeypatch, capsys):
    """A dry run says what it would lift and writes nothing; `--apply` lifts this Mac's own
    files though the library is away, and a second run finds nothing."""
    tool = _tool()
    home = tmp_path / "home"
    _old_home(home)
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    away = ["--library", str(tmp_path / "drive")]
    assert tool.main(away, running=lambda: (False, "")) == 2
    assert "would migrate: machine.json (home): last_install" in capsys.readouterr().out
    assert (home / "last_install").exists() and not (home / FILE).exists()
    assert tool.main([*away, "--apply", "--closed"], running=lambda: (False, "")) == 2
    assert "machine files backed up in" in capsys.readouterr().out
    assert machinestore.read(home, LIBRARY)["last_install"] == "rig"
    assert not any((home / n).exists() for n in lift.OLD_FILES)
    backups = sorted(p.name for p in home.iterdir())
    assert tool.main([*away, "--apply", "--closed"], running=lambda: (False, "")) == 2
    assert sorted(p.name for p in home.iterdir()) == backups
