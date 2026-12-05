"""Old loadable patches and libraries lifted to the schemas the app reads."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest
from support.loadable import boot

from hyperspace import framewords, loadable
from hyperspace import graph as G
from hyperspace.library import LibraryError
from tools.migration import graphmigrate, loadables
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
                       {"from": "scene", "to": "composite.under"},
                       {"from": "lookback", "to": "composite.over"},
                       {"from": "composite", "to": "output.all.image"}]}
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
    assert reg["fx.trail.fade"].value == pytest.approx(fade_of_decay(0.93))
    assert reg["delay.hz"].value == pytest.approx(30.0)           # every 2 frames at 60 Hz
    (row,) = table.routes()
    assert row.target == "fx.trail.fade" and row.value < 0      # reach in: longer, as before
    # the throw spans as far as the old one (0.87 … 0.99 a frame), in
    # fade's own (log) norm about the base: reach in lasts, pull back snaps
    p = reg["fx.trail.fade"]
    ends = [decay_per_frame(p._raw_value(p.norm + row.value * (u - 0.5))) for u in (0.0, 1.0)]
    assert ends[0] > 0.975 and ends[1] < 0.9, ends
    span = abs(p._raw_norm(fade_of_decay(0.99)) - p._raw_norm(fade_of_decay(0.87)))
    assert abs(row.value) == pytest.approx(span, abs=1e-3)
    assert any(b.target == "fx.trail.fade" and b.source == "cc:*:17" for b in table.desk())


def test_a_wired_loadable_saves_as_the_one_schema_it_reads(rig):
    """Every save is the one schema a load reads — the frame edited or not —
    and a schema no build wrote is refused in its words."""
    assert loadable.VERSIONS == (14,) and loadable.SAVE_SCHEMA == "hyperspace.loadable/14"
    rig.loaded_patch.load_doc({"schema": loadable.SAVE_SCHEMA, "name": "edited", "values": {},
                               "graph": copy.deepcopy(framewords.FACTORY_SECTION)})
    section = rig.loaded_patch.graph.free_doc()
    assert section["frame"] == "wired"
    edited = {**section, "wires": [w for w in section["wires"]
                                   if w["to"] != "lookback.capture"]}
    assert rig.loaded_patch.document("edited")["schema"] == "hyperspace.loadable/14"
    rig.loaded_patch.graph.land(G.read_graph(edited), edited)
    doc = rig.loaded_patch.document("edited")
    assert doc["schema"] == "hyperspace.loadable/14" and doc["graph"] == edited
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


def test_an_old_band_scene_row_finds_its_preset_moved_in_the_same_run(tmp_path, monkeypatch,
                                                                      capsys):
    """One run lifts an old module preset into ``patches/band/`` and an old
    bindings table whose button picked that scene: the dry run reads the
    preset's place from the planned move and writes nothing, and `--apply`
    lands the row on it."""
    from hyperspace.routing import FILE, refusal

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
    doc = json.loads((machine / FILE).read_text())
    assert refusal(doc) is None
    # Air & Lace, Kick & Sizzle: its place is 1 (a row's default value)
    assert {"source": "note:2:53", "target": "band.preset", "op": "set"} in doc["bindings"]


def test_a_current_files_placements_and_echo_entries_are_left_out_wires_as_they_were():
    """A wired frame's effect entry that still says `after` / `into`, and an
    `echo` entry, were passed over by the reader that wrote the file: the
    tool leaves them out, said, and the frame reads with its wires as they
    stood."""
    wires = [{"from": "shape", "to": "scene.geometry"},
             {"from": "scene", "to": "output.all.image"}]
    doc = {"schema": loadable.SAVE_SCHEMA, "name": "stale",
           "graph": {"frame": "wired",
                     "nodes": [{"kind": "hands", "laid": "over"},
                               {"kind": "effect", "file": "palette", "after": "scene"},
                               {"kind": "echo", "index": 2}],
                     "wires": wires}}
    with pytest.raises(G.GraphError):
        G.read_graph(doc["graph"])
    got = loadables.migrate(copy.deepcopy(doc), specs={"palette": (1, 1.0)})
    assert got.doc["graph"]["nodes"] == [{"kind": "hands", "laid": "over"},
                                         {"kind": "effect", "file": "palette"}]
    assert got.doc["graph"]["wires"] == wires
    assert len(got.notes) == 2
    spec = G.read_graph(got.doc["graph"])
    assert spec.notes == () and [w.to_json() for w in spec.wires] == wires
