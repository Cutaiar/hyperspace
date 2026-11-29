"""The one migration's library road (plan 57 §7, §7a; rows 830–834): the new kinds, the old
folders still read, and the tool's steps over a library shaped like the Drive."""

from __future__ import annotations

import importlib.util
import json
import re
import sys
from pathlib import Path

import pytest

from hyperspace import graphmigrate, loadable, patches, playlist
from hyperspace.library import (
    INSTALL_SCHEMA,
    LAST_INSTALL,
    LAST_SHOW,
    LOADABLE,
    NEWER_WORDS,
    Library,
    LibraryError,
    install_doc,
    install_files,
    loadable_dir,
    without_unsaved,
)

ROOT = Path(__file__).resolve().parents[1]
SHOW = {"schema": "hyperspace.project/3", "name": "party", "note": "n", "startup": "TRIP",
        "bank": ["TRIP", "gone", None],
        "session": {"tempo.bpm": 128.0, "tempo.nudge": 0.2, "ghost.mirror": True,
                    "ghost.2.mirror": True, "output.bg": 0.5, "output.alpha": 0.9,
                    "scene.select": 3, "master.gain": 1.0},
        "modules": {"band": "Balanced"}, "layout": {"group:output": [1, 2]}}


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library", ROOT / "tools/migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def _put(path: Path, doc) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(doc if isinstance(doc, str) else json.dumps(doc))
    return path


def _pictureless(path, *, library=None, show=None):
    return ["x"], []


@pytest.fixture
def tool(tmp_path, monkeypatch):
    monkeypatch.setenv("HYPERSPACE_HOME", str(tmp_path / "home"))
    return _tool()


def _run(tool, lib, *args):
    return tool.main(["--library", str(lib), *args], picture=_pictureless,
                     running=lambda: (False, "not open"))


def _tree(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


# ---------------------------------------------------------------- the kinds


def test_the_kinds_say_one_thing():
    assert graphmigrate.ELEVEN_SCHEMA == "hyperspace.loadable/11"
    assert loadable.SAVE_SCHEMA == graphmigrate.THIRTEEN_SCHEMA == "hyperspace.loadable/13"
    assert patches.LOADABLE_KIND == graphmigrate.LOADABLE_KIND == loadable.KIND
    assert loadable.VERSIONS[-1] == graphmigrate.THIRTEEN
    assert patches.shape_of({"schema": "hyperspace.loadable/13"}) == patches.LOADABLE_SHAPE
    assert patches.shape_of({"schema": "hyperspace.preset/10"}) == patches.LOADABLE_SHAPE
    with pytest.raises(ValueError):
        patches.forward({"schema": "hyperspace.loadable/11", "group": "view"})


def test_no_scene_says_preset():
    """§7a: the last `hyperspace.preset/1` files; analyzer tunings, so a patch of the band group."""
    from hyperspace.library import scene_doc
    files = sorted((ROOT / "hyperspace/scenes/band").glob("*.json"))
    assert len(files) == 11
    for f in files:
        assert json.loads(f.read_text())["schema"] == patches.SCHEMA, f.name
        assert scene_doc(f)["group"] == "band"


# ---------------------------------------------------------------- the install file


def test_a_show_as_its_install_keeps_every_live_value():
    """§7a: `modules`, `layout`, `startup` and `scene.select` each reach the file; the bank too.
    `output.bg` and `.alpha` stay in the tuning (rec: one overlay window, not one display)."""
    out = install_doc(SHOW)
    assert out["schema"] == INSTALL_SCHEMA and out["name"] == "party" and out["note"] == "n"
    assert out["modules"] == {"band": "Balanced"} and out["layout"] == {"group:output": [1, 2]}
    assert out["startup"] == "TRIP" and out["bank"] == ["TRIP", "gone", None]
    assert out["tuning"]["scene.select"] == 3 and out["tuning"]["output.bg"] == 0.5
    assert out["tuning"]["output.alpha"] == 0.9
    assert "session" not in out
    assert install_doc(out) == out


def test_what_a_save_stopped_writing_goes():
    assert without_unsaved(SHOW["session"]).keys() == SHOW["session"].keys() - {
        "tempo.nudge", "ghost.2.mirror"}
    assert "ghost.mirror" in install_doc(SHOW)["tuning"]


def test_an_install_round_trips_through_the_project(tmp_path):
    lib = Library(tmp_path, period=0.0)
    path = _put(tmp_path / "installs/room.json", {**install_doc(SHOW), "plays": "cart"})
    pr = lib.install
    pr._take(json.loads(path.read_text()), path, path.name)
    assert (pr.stem, pr.startup, pr.plays) == ("room", "TRIP", "cart")
    assert pr.session["output.bg"] == 0.5 and pr.modules == {"band": "Balanced"}
    assert "tempo.nudge" not in pr.session and "ghost.2.mirror" not in pr.session
    doc = pr.to_doc()
    assert doc["schema"] == INSTALL_SCHEMA and doc["plays"] == "cart" and doc["tuning"] == pr.session
    assert "session" not in doc


def test_a_newer_install_says_what_to_do(tmp_path):
    lib = Library(tmp_path, period=0.0)
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        lib.install._take({"schema": "hyperspace.install/2"}, None, "room.json")
    assert "uv sync" in NEWER_WORDS


def test_a_newer_loadable_says_what_to_do(tmp_path):
    from conftest import boot_home  # the app's own road
    rig = boot_home(tmp_path / "h")
    _put(tmp_path / "h/loadable/next.json", {"schema": "hyperspace.loadable/14", "name": "next"})
    with pytest.raises(LibraryError, match="git pull and uv sync"):
        rig.lib.read(LOADABLE, "next")


# ---------------------------------------------------------------- old folders


def test_a_fresh_library_is_the_new_folders(tmp_path):
    lib = Library(tmp_path, period=0.0)
    assert (tmp_path / "installs").is_dir() and not (tmp_path / "projects").exists()
    assert loadable_dir(tmp_path) == tmp_path / "loadable" and lib.not_moved == ""


def test_last_show_is_read_until_last_install_is_written(tmp_path):
    lib = Library(tmp_path, period=0.0)
    (tmp_path / LAST_SHOW).write_text("party\n")
    assert lib.last_show() == "party"
    lib.remember("room")
    assert (tmp_path / LAST_INSTALL).read_text() == "room\n"
    assert lib.last_show() == "room"


def test_what_was_trashed_under_the_old_names_comes_back_under_the_new(tmp_path):
    machine = tmp_path / "machine"
    _put(machine / "trash/presets/trip.20261030-180459.json",
         {"schema": "hyperspace.preset/10", "name": "TRIP"})
    _put(machine / "trash/projects/room.hyp.20261030-180459.json", SHOW)
    root = tmp_path / "lib"
    root.mkdir()
    lib = Library(root, machine=machine, period=0.0)
    items = {t.group: t for t in lib.trash()}
    assert set(items) == {LOADABLE, "installs"}
    lib.restore_trash(items[LOADABLE])
    assert (root / "loadable/trip.json").is_file()
    lib.restore_trash(items["installs"])
    assert (root / "installs/room.json").is_file()
    assert [p.name for p in install_files(root)] == ["room.json"]


# ---------------------------------------------------------------- the tool


def test_it_says_if_it_cant_tell(tool, monkeypatch):
    import subprocess

    def fails(*_a, **_k):
        raise OSError("no ps")
    monkeypatch.setattr(subprocess, "run", fails)
    is_open, words = tool.app_running()
    assert is_open is None and "can't tell" in words


def test_the_app_is_seen_by_its_command_line(tool, monkeypatch):
    import subprocess

    class Out:
        stdout = "  1 /usr/bin/uv run pytest\n  2 /x/.venv/bin/hyperspace --laptop\n"
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Out)
    assert tool.app_running()[0] is True

    class Quiet:
        stdout = "  1 /usr/bin/uv run pytest\n"
    monkeypatch.setattr(subprocess, "run", lambda *_a, **_k: Quiet)
    assert tool.app_running()[0] is False


def test_the_suite_never_sees_an_app_another_test_opened(tool):
    """`test_quit_signal.py` launches the real app, and under xdist it runs beside the
    migrations here: `--apply` saw it once and refused (PR #458's CI). conftest's
    `_no_real_process_list` answers `ps -axo` with no rows, so a process that reads as the
    app, open for as long as this test asks, is not seen; any other command still runs."""
    import subprocess
    import sys

    p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)  # hyperspace.app"])
    try:
        assert tool.app_running()[0] is False
        assert subprocess.run(["echo", "1"], capture_output=True, text=True,
                              check=True).stdout == "1\n"
    finally:
        p.kill()
        p.wait()


# ---------------------------------------------------------------- SM6


class _Playing:
    def __init__(self, ok=True):
        self.ok, self.on, self.chose = ok, False, None

    def select(self, name):
        self.chose = name
        return self.ok

    def play(self):
        self.on = True


class _Install:
    def __init__(self, plays):
        self.plays = plays


def test_a_cart_starts_by_itself_when_its_install_says():
    p = _Playing()
    assert playlist.at_launch(p, _Install("cart")) is True and p.on and p.chose == "cart"
    q = _Playing()
    assert playlist.at_launch(q, _Install(None)) is False and not q.on and q.chose is None
    gone = _Playing(ok=False)
    assert playlist.at_launch(gone, _Install("gone")) is False and not gone.on


def test_the_install_keeps_which_list_at_once(tmp_path):
    lib = Library(tmp_path, period=0.0)
    lib.install.path = tmp_path / "installs/room.json"
    lib.install.play_at_launch("cart")
    assert json.loads(lib.install.path.read_text())["plays"] == "cart"
    lib.install.play_at_launch(None)
    assert "plays" not in json.loads(lib.install.path.read_text())


# ---------------------------------------------------------------- NSEW and `bindings/4` (rows 836–839)

def test_nsew_is_one_idempotent_word_map():
    from hyperspace.routing_sources import nsew
    cases = {"pad:A": "pad:S", "pad:B": "pad:E", "pad:X": "pad:W", "pad:Y": "pad:N",
             "hat:UP": "hat:N", "hat@p2:LEFT": "hat@p2:W", "pad@p2:Y": "pad@p2:N",
             "pair:UP/DOWN": "pair:hat.N/hat.S", "pair:RIGHT/LEFT": "pair:hat.E/hat.W",
             "pair:Y/A": "pair:N/S", "pair@p2:B/X": "pair@p2:E/W", "pair:RB/LB": "pair:RB/LB",
             "pad:LB": "pad:LB", "axis:LX": "axis:LX", "axis:L.N": "axis:L.N", "key:A": "key:A"}
    for old, new in cases.items():
        assert nsew(old) == new and nsew(new) == new, old


def test_the_d_pad_and_the_cluster_are_two_namespaces():
    """FQ7's `pair:N/S` is the cluster; the D-pad's pair says so (row 836, rec)."""
    from hyperspace.routing_sources import pair_poles
    hat, face = pair_poles("hat.N/hat.S"), pair_poles("N/S")
    assert [p.source for p in hat] == ["hat:N", "hat:S"] and all(p.hat for p in hat)
    assert [p.source for p in face] == ["pad:N", "pad:S"] and not any(p.hat for p in face)


def test_eleven_moves_a_pair_routes_poles():
    doc = {"schema": "hyperspace.preset/10", "routes": [
        {"source": "pair:UP/DOWN", "target": "view.bright", "op": "push"},
        {"source": "lane:0", "target": "view.zoom", "op": "push"}, "junk"]}
    out = graphmigrate.eleven(doc)
    assert out["schema"] == graphmigrate.ELEVEN_SCHEMA
    assert [r["source"] if isinstance(r, dict) else r for r in out["routes"]] == [
        "pair:hat.N/hat.S", "lane:0", "junk"]
    assert doc["routes"][0]["source"] == "pair:UP/DOWN"       # a copy


def test_the_owners_bindings_move_at_the_first_launch_with_a_backup(tmp_path):
    """Plan 58 §2a: each Mac's own file, by its own road: renamed once, kept first."""
    from hyperspace import routing
    src = ROOT / "tests/fixtures/desk-findings/owner-bindings.json"
    path = tmp_path / "bindings.json"
    path.write_bytes(src.read_bytes())
    old = path.read_bytes()
    t = routing.Bindings.load(path, legacy_midi=None)
    doc = json.loads(path.read_text())
    assert doc["schema"] == routing.SCHEMA == "hyperspace.bindings/4"
    assert doc[routing.PAD_LAYOUT_KEY] == routing.PAD_LAYOUT_NEWEST
    text = path.read_text()
    assert not re.search(r'"(pad|hat)(@\w+)?:(A|B|X|Y|UP|DOWN|LEFT|RIGHT)"', text)
    assert '"overlay.' not in text and '"output.overlay"' in text
    assert path.with_name("bindings.json.bak-v3").read_bytes() == old
    assert any(n.startswith("renamed ") for n in t.notes)
    again = routing.Bindings.load(path, legacy_midi=None)
    assert again.notes == [] and path.read_text() == text


def test_the_factory_names_no_alias_and_no_old_pad_word():
    from hyperspace import routing
    text = routing.FACTORY_FILE.read_text()
    assert '"overlay.' not in text
    assert not re.search(r'"(pad|hat)(@\w+)?:(A|B|X|Y|UP|DOWN|LEFT|RIGHT)"', text)
    assert all(b.target not in routing.OVERLAY_ALIASES for b in routing.Bindings.factory().bindings)


# ---------------------------------------------------------------- review of #434


def test_start_at_launch_on_an_unsaved_show_writes_nothing(tmp_path):
    lib = Library(tmp_path, period=0.0)
    lib.install.path = None
    lib.install.play_at_launch("cart")
    assert not (tmp_path / "installs").exists() or not any((tmp_path / "installs").iterdir())


