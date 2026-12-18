"""This Mac's config.toml and hands.json, and the shared surfaces, lifted by the tool
to the one form the app reads."""

from __future__ import annotations

import importlib.util
import json
import sys
import tomllib
from pathlib import Path

import pytest

from hyperspace import config, machinestore, surfacelist
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.hands import core as hc
from hyperspace.surfaces import WHOLE, Slice
from tools.migration import machine

ROOT = Path(__file__).resolve().parents[2]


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


def _closed():
    return False, "Hyperspace is not open on this Mac"

OLD_CONFIG = """\
# the show Mac
[overlay]   # the window
on_start = true
bg = 0.3    # a little ground

[midi]  # the desk
port = "Launchpad"  # mine
enabled = false

[hands]
enabled = true
tape = "t.json"

[dream]
enabled = false

[library]
path = "lib"
git = true
"""


def test_an_old_config_becomes_the_current_form_keeping_its_comments():
    new, notes = machine.config_text(OLD_CONFIG)
    assert new == """\
# the show Mac
[output]  # the window
on_start = true
bg = 0.3    # a little ground

[[devices]]
role = "pad"
kind = "gamepad"

[[devices]]  # the desk
role = "apc40"
kind = "midi"
port = "Launchpad"  # mine
enabled = false

[[devices]]
role = "leap"
kind = "hands"
enabled = true
tape = "t.json"

[[devices]]
role = "bridge"
kind = "bridge"
enabled = false

[dream]
enabled = false

[library]
path = "lib"
"""
    assert notes == ["[overlay] is [output]",
                     "[library] git dropped: the library is shared through [library] path",
                     "[midi], [hands] → [[devices]] entries (pad, apc40, leap, bridge)"]
    assert machine.config_text(new) == (new, [])          # a fixed point


def test_the_lifted_config_reads_as_the_old_one_did(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text(OLD_CONFIG)
    assert "older form" in config.read_toml(p)["error"]
    p.write_text(machine.config_text(OLD_CONFIG)[0])
    cfg = config.read_toml(p)
    assert "error" not in cfg and "notes" not in cfg
    assert (cfg["output"]["on_start"], cfg["output"]["bg"]) == (True, 0.3)
    got = {e["role"]: e for e in config.devices(cfg)}
    assert list(got) == ["pad", "apc40", "leap", "hands-daw", "bridge"]
    assert got["apc40"]["port"] == "Launchpad" and not got["apc40"]["enabled"]
    assert got["leap"]["enabled"] and got["leap"]["tape"] == str(tmp_path / "t.json")
    assert not got["bridge"]["enabled"] and got["pad"]["enabled"]
    assert cfg["no_midi_look"]                    # the old [midi] enabled = false: no look
    assert cfg["dream"]["enabled"] is False
    assert cfg["library"]["path"] == str((tmp_path / "lib").resolve())


@pytest.mark.parametrize("text, want, said", [
    ("[output]\nmonitor = 1\nbg = 0.9\n\n[overlay]\n# hm\non_start = true\nbg = 0.3\n",
     "[output]\nmonitor = 1\nbg = 0.9\n# hm\non_start = true\n\n",
     ["[overlay] is [output] ([output]'s bg stood, and stands)"]),
    ("[[output.screens]]\nmonitor = 1\n[overlay]\nbg = 0.3\n",
     "[output]\nbg = 0.3\n\n[[output.screens]]\nmonitor = 1\n",
     ["[overlay] is [output]"]),
    ('[midi]\nenabled = false\n[[devices]]\nrole = "a"\nkind = "midi"\n',
     '[[devices]]\nrole = "a"\nkind = "midi"\n',
     ["[midi] dropped: [[devices]] says, as it did",
      ("[midi] enabled = false dropped: this Mac looks for MIDI ports unless every MIDI entry "
       "it lists is off")]),
    ('[gamepad]\nusb = false\n', None, None),
])
def test_each_old_section_is_lifted_where_it_stands(text, want, said):
    new, notes = machine.config_text(text)
    if want is not None:
        assert (new, notes) == (want, said)
    assert not config.older_form(tomllib.loads(new))


def test_a_config_the_rewrite_cannot_keep_is_not_written(tmp_path):
    for text in ("overlay.bg = 0.3\n", "midi = true\n", "[midi.extra]\nx = 1\n"):
        with pytest.raises(ValueError, match="by hand"):
            machine.config_text(text)
    assert machine.config_text("[output]\nmonitor = 1\n") == ("[output]\nmonitor = 1\n", [])
    home = tmp_path / "home"
    home.mkdir()
    (home / "config.toml").write_text("overlay.bg = 0.3\n")
    lifts, problems = machine.plan(home, None)
    assert lifts == [] and len(problems) == 1 and "by hand" in problems[0]


def test_an_old_hands_json_reads_as_it_did(tmp_path):
    path = tmp_path / "hands.json"
    for old in ({"schema": "hyperspace.hands/1", "axes": {"right.y": {"lo": 150.0, "hi": 250.0}}},
                {"schema": "hyperspace.hands/2", "axes": {"right.y": {"lo": 150.0, "hi": 250.0}},
                 "box": {"x": [-100.0, 100.0], "y": None, "z": None}},
                {"axes": {"right.y": {"lo": 150.0, "hi": 250.0}}}):
        new = machine.hands_doc(old)
        assert machine.hands_doc(new) is None
        path.write_text(json.dumps(new))
        io = HandsIO(HandSettings.from_config(), source=object(), out=object(), cal_path=path)
        assert io.cal_refused == ""
        st = io.state[io.axis("right.y")]
        assert (st.lo, st.hi) == (150.0, 250.0)
        assert io.box == ({"x": (-100.0, 100.0), "y": None, "z": None} if old.get("box") else None)
        assert io.units == hc.Units()
    for other in ({"schema": "hyperspace.hands/9"}, {"axes": {}, "name": "x"}, {"a": 1},
                  {"schema": "hyperspace.hands/2", "axes": [1]}):
        with pytest.raises(ValueError, match="not an old hands calibration"):
            machine.hands_doc(other)


def test_an_old_surfaces_file_reads_as_it_did(tmp_path):
    row = {"on": True, "at": 1.0, "masks": [],
           "slices": [{"src": [list(p) for p in WHOLE], "dst": [[0.1, 0.1], [0.9, 0.1],
                                                               [0.9, 0.9], [0.1, 0.9]]}]}
    for schema in ("surfaces/1", "surfaces/2"):
        new = machine.surfaces_doc({"schema": schema, "displays": {"EPSON": row}})
        assert machine.surfaces_doc(new) is None and new["schema"] == surfacelist.SCHEMA
        (tmp_path / surfacelist.FILE).write_text(json.dumps(new))
        (sl,) = surfacelist.SurfaceList(tmp_path, None).get("EPSON").slices
        assert sl == Slice(dst=((0.1, 0.1), (0.9, 0.1), (0.9, 0.9), (0.1, 0.9)))


def test_the_tool_lifts_this_macs_files_and_backs_them_up(tmp_path, monkeypatch, capsys):
    tool = _tool()
    home, lib = tmp_path / "machine", tmp_path / "machine" / "lib"
    (lib / "loadable").mkdir(parents=True)
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text(OLD_CONFIG)
    (home / "hands.json").write_text(json.dumps({"schema": "hyperspace.hands/1", "axes": {}}))
    one = {"on": True, "at": 1.0, "masks": [], "slices": [{"src": [list(p) for p in WHOLE],
                                                           "dst": [list(p) for p in WHOLE]}]}
    (home / surfacelist.COPY).write_text(json.dumps({"schema": "surfaces/1",
                                                     "displays": {"EPSON": one}}))
    (lib / surfacelist.FILE).write_text(json.dumps({"schema": "surfaces/2",
                                                    "displays": {"EPSON": one}}))
    before = _tree(home)
    # the library is the old config's [library] path, read as the tool lifts it
    assert tool.main([], picture=same_picture, running=_closed) == 0
    assert _tree(home) == before
    out = capsys.readouterr().out
    assert "would migrate: config.toml (home)" in out and "hyperspace.hands/1 → " in out
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    (backup,) = [p for p in home.iterdir() if p.name.startswith(machine.BACKUP_PREFIX)]
    assert (backup / "home" / "config.toml").read_text() == OLD_CONFIG
    assert (backup / "library" / surfacelist.FILE).read_bytes() == before[
        f"lib/{surfacelist.FILE}"][0]
    cfg = config.load(home)
    assert "error" not in cfg and cfg["library"]["path"] == str(lib.resolve())
    assert not (home / "config.toml").exists(), "this Mac's config is its store's"
    assert not (home / "hands.json").exists(), "this Mac's calibration is its device setting"
    leap = machinestore.read(home, machinestore.DEVICES)["leap"]
    assert leap["calibration"]["schema"] == hc.CAL_SCHEMA
    for path in (home / surfacelist.COPY, lib / surfacelist.FILE):
        assert json.loads(path.read_text())["schema"] == surfacelist.SCHEMA
    # a second run finds nothing to do, and makes no second backup
    after = _tree(home)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    assert {k: v[0] for k, v in _tree(home).items()} == {k: v[0] for k, v in after.items()}


def test_every_hands_calibration_is_lifted_and_kept_apart(tmp_path, monkeypatch):
    """The home's hands.json, one the config names elsewhere in the home, and one only the
    shared device list names: each lifted, each backed up under its own path; the home's
    then this Mac's device setting."""
    tool = _tool()
    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "loadable").mkdir(parents=True)
    (home / "rig").mkdir(parents=True)
    (home / "shared").mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text(
        f'[library]\npath = "{lib}"\n'
        '[[devices]]\nrole = "leap"\nkind = "hands"\ncalibration = "rig/hands.json"\n')
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": [
        {"role": "leap2", "kind": "hands", "calibration": "shared/hands.json"}]}))
    old = {p: json.dumps({"schema": "hyperspace.hands/2", "axes": {}, "n": i})
           for i, p in enumerate((home / "hands.json", home / "rig" / "hands.json",
                                  home / "shared" / "hands.json"))}
    for p, text in old.items():
        p.write_text(text)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    (backup,) = [p for p in home.iterdir() if p.name.startswith(machine.BACKUP_PREFIX)]
    stored = machinestore.read(home, machinestore.DEVICES)["leap"]["calibration"]
    for p, text in old.items():
        doc = json.loads(p.read_text()) if p.exists() else stored
        assert doc["schema"] == hc.CAL_SCHEMA
        assert (backup / "home" / p.relative_to(home)).read_text() == text
    assert not (home / "hands.json").exists()


def test_this_macs_files_are_lifted_with_the_library_away(tmp_path, monkeypatch):
    tool = _tool()
    home = tmp_path / "machine"
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    gone = tmp_path / "gone"
    (home / "config.toml").write_text(f'[library]\npath = "{gone}"\n[overlay]\nbg = 0.3\n')
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 2
    assert "error" not in config.read_toml(home / "config.toml")
    assert [p for p in home.iterdir() if p.name.startswith(machine.BACKUP_PREFIX)]


def test_a_config_in_another_encoding_is_the_defaults_with_the_error_said(tmp_path):
    p = tmp_path / "config.toml"
    p.write_bytes("[output]\nmonitor = 1\n".encode("utf-16"))
    cfg = config.read_toml(p)
    assert cfg["error"].startswith("config:") and cfg["output"] == config.DEFAULTS["output"]
    assert machine.read_config(p)["error"].startswith("config:")


def test_the_tool_seeds_the_shared_list_with_only_what_the_old_tables_changed(
        tmp_path, monkeypatch, capsys):
    """A Mac that has not seeded, on old tables: the tool adds to the shared list only what
    the tables changed (as the old seed did), marks this Mac seeded, and the app's launch on
    the lifted config adds nothing more."""
    from hyperspace import devicelist
    from hyperspace.devicelist import DeviceList

    tool = _tool()
    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    edge = {"role": "edge", "kind": "gamepad", "controller": "edge"}
    (lib / devicelist.FILE).write_text(devicelist._text([edge]))
    (home / "config.toml").write_text(f'[library]\npath = "{lib}"\n[gamepad]\nusb = false\n'
                                      '[midi]\nenabled = false\n')
    assert tool.main([], picture=same_picture, running=_closed) == 0
    assert "this Mac's seed adds pad" in capsys.readouterr().out
    assert not (home / devicelist.HERE).exists()
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    listed = json.loads((lib / devicelist.FILE).read_text())["devices"]
    assert listed == [edge, {"role": "pad", "kind": "gamepad", "usb": False},
                      {"role": "analyzer", "kind": "analyzer", "source": "audio"}]
    here = json.loads((home / devicelist.HERE).read_text())
    assert here == {"schema": devicelist.HERE_SCHEMA, "on": {"apc40": False}}
    cfg = config.read_toml(home / "config.toml")
    assert "error" not in cfg
    store = DeviceList.open(cfg, home)
    store.sync()
    assert [e["role"] for e in json.loads((lib / devicelist.FILE).read_text())["devices"]] == [
        "edge", "pad", "analyzer"]
    store.close()

    # a Mac with no shared list yet makes it from its old tables, whole
    home2, lib2 = tmp_path / "machine2", tmp_path / "Drive2"
    (lib2 / "loadable").mkdir(parents=True)
    home2.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home2))
    (home2 / "config.toml").write_text(f'[library]\npath = "{lib2}"\n[hands]\nenabled = true\n')
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    made = json.loads((lib2 / devicelist.FILE).read_text())["devices"]
    assert [(e["role"], e.get("enabled")) for e in made] == [
        ("pad", None), ("apc40", None), ("leap", True), ("bridge", False),
        ("analyzer", None)]
    assert json.loads((home2 / devicelist.HERE).read_text())["on"] == {"leap": True}


def test_the_seed_waits_for_the_library_and_the_config_with_it(tmp_path, monkeypatch, capsys):
    from hyperspace import devicelist

    tool = _tool()
    home = tmp_path / "machine"
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    text = f'[library]\npath = "{tmp_path / "gone"}"\n[gamepad]\nusb = false\n'
    (home / "config.toml").write_text(text)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 2
    out = capsys.readouterr().out
    assert "this Mac's device seed needs the library: run the tool again" in out
    assert (home / "config.toml").read_text() == text
    assert not (home / devicelist.HERE).exists()


def test_a_calibration_only_this_macs_copy_of_the_list_names_is_lifted_offline(
        tmp_path, monkeypatch):
    from hyperspace import devicelist

    tool = _tool()
    home = tmp_path / "machine"
    (home / "rig").mkdir(parents=True)
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text(f'[library]\npath = "{tmp_path / "gone"}"\n')
    (home / devicelist.COPY).write_text(devicelist._text(
        [{"role": "leap", "kind": "hands", "calibration": "rig/hands.json"}]))
    old = json.dumps({"schema": "hyperspace.hands/1", "axes": {}})
    (home / "rig" / "hands.json").write_text(old)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 2
    assert json.loads((home / "rig" / "hands.json").read_text())["schema"] == hc.CAL_SCHEMA
    (backup,) = [p for p in home.iterdir() if p.name.startswith(machine.BACKUP_PREFIX)]
    assert (backup / "home" / "rig" / "hands.json").read_text() == old


def test_a_path_the_shared_list_names_is_lifted_only_if_it_is_an_old_calibration_here(
        tmp_path, monkeypatch, capsys):
    """The shared list can name any path: a JSON object that is no old calibration, or a
    file outside this Mac's home and the library (a symlink's target counts), is said and
    left as it is."""
    from hyperspace import devicelist

    tool = _tool()
    home, lib, elsewhere = tmp_path / "machine", tmp_path / "Drive", tmp_path / "elsewhere"
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    elsewhere.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    (home / "config.toml").write_text(f'[library]\npath = "{lib}"\n')
    other = json.dumps({"name": "not a calibration", "axes": {}})
    (home / "notes.json").write_text(other)
    away = json.dumps({"schema": "hyperspace.hands/1", "axes": {}})
    (elsewhere / "hands.json").write_text(away)
    (home / "link.json").symlink_to(elsewhere / "hands.json")
    (lib / devicelist.FILE).write_text(devicelist._text([
        {"role": "a", "kind": "hands", "calibration": "notes.json"},
        {"role": "b", "kind": "hands", "calibration": str(elsewhere / "hands.json")},
        {"role": "c", "kind": "hands", "calibration": "link.json"}]))
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 1
    out = capsys.readouterr().out
    assert "notes.json: not migrated (not an old hands calibration" in out
    assert out.count("outside this Mac's home and the library") == 2
    assert (home / "notes.json").read_text() == other
    assert (elsewhere / "hands.json").read_text() == away


def _unseeded(tmp_path, monkeypatch, name="machine", lib_name="Drive"):
    """A Mac that has not seeded, on old tables naming a custom MIDI port, its config
    pointing at a library with a loadable folder."""
    home, lib = tmp_path / name, tmp_path / lib_name
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    text = f'[library]\npath = "{lib}"\n[midi]\nport = "Box"\n'
    (home / "config.toml").write_text(text)
    return home, lib, text


def test_a_seed_whose_shared_write_fails_is_done_whole_by_the_next_run(tmp_path, monkeypatch):
    from hyperspace import devicelist

    tool = _tool()
    home, lib, text = _unseeded(tmp_path, monkeypatch)
    (lib / devicelist.FILE).write_text(devicelist._text([{"role": "pad", "kind": "gamepad"}]))
    put = machine._put

    def denied(path, data):
        if path.name == devicelist.FILE:
            raise PermissionError("read-only")
        put(path, data)

    monkeypatch.setattr(machine, "_put", denied)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 1
    assert (home / "config.toml").read_text() == text            # nothing of the chain landed
    assert not (home / devicelist.HERE).exists()
    monkeypatch.setattr(machine, "_put", put)
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    roles = {e["role"]: e for e in json.loads((lib / devicelist.FILE).read_text())["devices"]}
    assert roles["apc40"]["port"] == "Box" and (home / devicelist.HERE).exists()
    assert "error" not in config.load(home) and not (home / "config.toml").exists()


def test_the_seed_goes_only_to_the_library_the_config_names(tmp_path, monkeypatch, capsys):
    from hyperspace import devicelist

    tool = _tool()
    home, live, text = _unseeded(tmp_path, monkeypatch, lib_name="Live")
    archive = tmp_path / "Archive"
    (archive / "loadable").mkdir(parents=True)
    assert tool.main(["--library", str(archive), "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 1
    assert f"this Mac's device seed goes to {live}" in capsys.readouterr().out
    assert (home / "config.toml").read_text() == text and not (home / devicelist.HERE).exists()
    assert not (archive / devicelist.FILE).exists() and not (live / devicelist.FILE).exists()
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    assert "Box" in (live / devicelist.FILE).read_text()


def test_a_missing_shared_list_is_made_from_this_macs_copy_and_the_seed(tmp_path, monkeypatch):
    from hyperspace import devicelist

    tool = _tool()
    home, lib, _ = _unseeded(tmp_path, monkeypatch)
    edge = {"role": "edge", "kind": "gamepad", "controller": "edge"}
    (home / devicelist.COPY).write_text(devicelist._text([edge], library=str(lib)))
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    made = json.loads((lib / devicelist.FILE).read_text())["devices"]
    assert made[0] == edge and [e["role"] for e in made] == ["edge", "apc40", "analyzer"]
    # a copy marked held is a launch's defaults, not a list: the whole old seed instead
    home2, lib2, _ = _unseeded(tmp_path, monkeypatch, name="machine2", lib_name="Drive2")
    (home2 / devicelist.COPY).write_text(devicelist._text([edge], held=True))
    assert tool.main(["--apply", "--closed"], picture=same_picture, running=_closed) == 0
    assert [e["role"] for e in json.loads((lib2 / devicelist.FILE).read_text())["devices"]] == [
        "pad", "apc40", "leap", "bridge", "analyzer"]


def test_a_dry_run_draws_the_clouds_of_the_list_its_seed_would_write(tmp_path, monkeypatch,
                                                                    capsys):
    from hyperspace import devicelist

    tool = _tool()
    home, lib, _ = _unseeded(tmp_path, monkeypatch)
    room = {"role": "room", "kind": "kinect"}
    (home / devicelist.COPY).write_text(devicelist._text([room], library=str(lib)))
    lifts, _ = machine.plan(home, lib)
    (planned,) = [lf.new for lf in lifts if lf.path == lib / devicelist.FILE]
    assert tool.cloud_roles_of(lib, home) == ()                 # nothing on disk yet
    assert tool.cloud_roles_of(lib, home, planned) == ("room",)
    capsys.readouterr()
    assert tool.main([], picture=same_picture, running=_closed) == 0
    assert "point clouds: room" in capsys.readouterr().out
    assert not (lib / devicelist.FILE).exists()


def test_an_old_bridge_beside_a_device_list_is_dropped_whatever_its_send(tmp_path):
    """A list supersedes the old ``[bridge]`` table: its send, in a spelling the scan
    does not rewrite, does not stop the lift, and the list's cloud is still read."""
    tool = _tool()
    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    text = (f'[library]\npath = "{lib}"\n'
            '[[devices]]\nkind = "cloud"\nrole = "depth"\n'
            '[bridge]\nenabled = true\nsend = """param:delay.hz"""\n')
    (home / "config.toml").write_text(text)
    new, _ = machine.config_text(text)
    assert "bridge" not in tomllib.loads(new)
    assert "error" not in machine.read_config(home / "config.toml")
    assert tool.cloud_roles_of(lib, home) == ("depth",)
    lifts, problems = machine.plan(home, lib)
    assert problems == [] and home / "config.toml" in [x.path for x in lifts]


def test_the_tool_without_library_says_which_send_to_edit_by_hand(tmp_path, monkeypatch,
                                                                    capsys):
    tool = _tool()
    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "loadable").mkdir(parents=True)
    home.mkdir()
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    text = (f'bridge.enabled = true\nbridge.send = ["param:delay.hz"]\n'
            f'[library]\npath = "{lib}"\n')
    (home / "config.toml").write_text(text)
    assert tool.main([], picture=same_picture, running=_closed) == 2
    err = capsys.readouterr().err
    assert "edit it by hand" in err and "param:delay.hz as param:delay.1.hz" in err
    assert (home / "config.toml").read_text() == text
