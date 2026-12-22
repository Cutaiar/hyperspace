"""The migration's devices step end to end, on a library and two Macs' homes
holding every kind it lifts: device roles rewritten in patches, a group's
devices as its analyzers, the device list's analyzers as a group and in each
Mac's meta controller, installs and the display rows out of the app's sight,
the Leap's calibration and the display rows as each Mac's device settings; a
second run does nothing, and the app launches on what was written."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

from hyperspace import config, headless, machinestore, patches, routing
from tools.migration import devicesmeta as dm

ROOT = Path(__file__).resolve().parents[2]
CLOUD_TEST = ROOT / "loadable" / "clouds" / "cloud-test.json"
CAL = {"schema": "hyperspace.hands/3", "axes": {"right.y": {"lo": 150.0, "hi": 250.0}},
       "box": None, "units": {"mm": None, "origin": None, "tilt": 32.0}}
ROWS = {"EPSON PJ": {"target": "output.1", "fullscreen": True, "flip_x": True, "flip_y": False,
                     "at": 5.0}}


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def same_picture(path, *, library=None):
    return ["x"] * 8, []


def _closed():
    return False, "Hyperspace is not open on this Mac"


def _tree(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()}


def _library(lib: Path) -> None:
    (lib / "loadable").mkdir(parents=True)
    text = CLOUD_TEST.read_text().replace('"device": "kinect-360"', '"device": "room"')
    (lib / "loadable" / "cloud-test.json").write_text(text)
    (lib / "patches").mkdir()
    (lib / "patches" / "full-band-blackhole.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "name": "full band blackhole", "note": "", "nodes": [],
        "wires": [], patches.UNITS_KEY: dict(patches.UNITS), patches.DEVICES: [
            {"role": "bh", "kind": "audio-in", "device": "BlackHole 16ch"},
            {"role": "kick", "kind": "analyzer", "source": "bh", "taps": [[1, 1.0]], "name": "kick"},
            {"role": "vox", "kind": "analyzer", "source": "bh", "taps": [[9, 0.5], [10, 0.5]]}]}))
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": [
        {"role": "bh", "kind": "audio-in", "device": "Volt 276"},
        {"role": "ac-drums", "kind": "analyzer", "source": "bh", "taps": [[1, 1.0]]},
        {"role": "bridge", "kind": "bridge", "enabled": False}]}))
    (lib / "installs").mkdir()
    (lib / "installs" / "rig.json").write_text(json.dumps({
        "schema": "hyperspace.install/2", "name": "rig", "startup": None,
        "bank": ["cloud-test"], "tuning": {"band.ac-drums.gain": 0.7}, "modules": {}}))
    (lib / "displays.json").write_text(json.dumps({"schema": "displays/1", "displays": ROWS}))
    (lib / dm.SURFACES).write_text(json.dumps({"schema": dm.SURFACES_SCHEMA, "displays": {
        "EPSON": _row(1.0), "TV": _row(5.0)}}))


def _row(at: float, on: bool = True) -> dict:
    return {"on": on, "at": at, "slices": [], "masks": []}


CONFIG = """[library]
path = "{lib}"

[output]
render = "720p"
keep_awake = false

[[output.screens]]
picture = false
ndi = "Hyperspace A"

[[output.screens]]
dim = 0.5

[record]
folder = "~/Movies"

[[devices]]
role = "leap"
kind = "hands"
enabled = true
mode = "screentop"
"""


def _home(home: Path, lib: Path) -> None:
    home.mkdir(parents=True)
    (home / "config.toml").write_text(CONFIG.format(lib=lib))
    (home / "hands.json").write_text(json.dumps(CAL))
    (home / "record.here.json").write_text(json.dumps({"preset": "hd", "audio": ""}))
    (home / "bindings.json").write_text(json.dumps(
        {"schema": routing.SCHEMA, "profile": "apc40",
         "bindings": [{"source": "cc:0:99", "target": "view.zoom", "op": "abs"}]}))
    (home / dm.SURFACES_COPY).write_text(json.dumps({"schema": dm.SURFACES_SCHEMA, "displays": {
        "EPSON": _row(3.0, on=False), "TV": _row(2.0, on=False)}}))
    (home / "players.json").write_text(json.dumps({"schema": "players/1",
                                                   "duties": {"2": "off_air"},
                                                   "controllers": {"edge": 2}}))


def _run(tool, home, lib, monkeypatch, *flags):
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    return tool.main(["--library", str(lib), *flags], picture=same_picture, running=_closed)


def test_both_halves_on_a_library_and_two_macs(tmp_path, monkeypatch):
    tool = _tool()
    lib, one, two = tmp_path / "lib", tmp_path / "one", tmp_path / "two"
    _library(lib)
    _home(one, lib)
    _home(two, lib)
    before = _tree(lib)
    assert _run(tool, one, lib, monkeypatch) == 0
    assert _tree(lib) == before, "a dry run writes nothing"

    # the first Mac: the library's half and its own
    assert _run(tool, one, lib, monkeypatch, "--apply", "--closed") == 0
    cloud = (lib / "loadable" / "cloud-test.json").read_text()
    assert '"device": "kinect-360"' in cloud and '"device": "room"' not in cloud
    group = json.loads((lib / "patches" / "full-band-blackhole.json").read_text())
    assert patches.DEVICES not in group
    assert group[patches.ANALYZERS] == {
        "kick": {"source": "blackhole-16ch", "taps": [[1, 1.0]], "name": "kick"},
        "vox": {"source": "blackhole-16ch", "taps": [[9, 0.5], [10, 0.5]]}}
    listed = json.loads((lib / "patches" / f"{dm.FROM_LIST}.json").read_text())
    # (an earlier step gave the list the ordinary analyzer on the engine's own source)
    assert listed[patches.ANALYZERS] == {"ac-drums": {"source": "volt-276", "taps": [[1, 1.0]]},
                                         "analyzer": {"source": "audio", "taps": [[1, 1.0]]}}
    assert patches.check(group) == [] and patches.check(listed) == []
    assert not (lib / "installs").exists() and not (lib / "displays.json").exists()
    assert (lib / dm.MOVED / "installs" / "rig.json").is_file()
    assert (lib / dm.MOVED / "displays.json").is_file()
    assert not (lib / dm.SURFACES).exists() and (lib / dm.MOVED / dm.SURFACES).is_file()
    assert not (lib / dm.DEVICE_LIST).exists() and (lib / dm.MOVED / dm.DEVICE_LIST).is_file()
    meta = machinestore.read(one, machinestore.META)
    assert meta["bank"] == ["cloud-test"] and meta["values"]["band.ac-drums.gain"] == 0.7
    assert meta["analyzers"] == listed[patches.ANALYZERS]
    assert meta["groups"] == {dm.FROM_LIST: {"patch": dm.FROM_LIST,
                                             "members": ["ac-drums", "analyzer"]}}
    assert meta["bridge"] == {"enabled": False} and meta["osc"] == {} == meta["midi_out"]
    devices = machinestore.read(one, machinestore.DEVICES)
    assert devices["leap"]["calibration"] == CAL and devices["displays"] == ROWS
    assert devices["leap"]["mode"] == "screentop"
    assert not (one / "hands.json").exists()
    # each display's surface: the later of the shared row and this Mac's copy
    assert devices["surfaces"] == {"EPSON": _row(3.0, on=False), "TV": _row(5.0)}
    assert not (one / dm.SURFACES_COPY).exists()
    # config.toml's sections are the store's namespaces, its outputs keyed by number
    assert machinestore.read(one, "library")["path"] == str(lib)
    assert machinestore.read(one, "output") == {
        "render": "720p", "keep_awake": False,
        "screens": {"1": {"picture": False, "ndi": "Hyperspace A"}, "2": {"dim": 0.5}}}
    assert machinestore.read(one, "record") == {"folder": "~/Movies", "preset": "hd", "audio": ""}
    assert not (one / "record.here.json").exists()
    assert machinestore.read(one, machinestore.META)["players"] == {
        "duties": {"2": "off_air"}, "controllers": {"edge": 2}}
    assert not (one / "players.json").exists()
    desk = routing.Bindings.load(routing.bindings_path(one))
    assert not desk.refused and desk.for_param("view.zoom").source == "cc:0:99"
    assert not (one / "bindings.json").exists()
    assert not (one / "config.toml").exists()
    (kept,) = one.glob(f"{dm.BACKUP_PREFIX}*")
    assert (kept / "home" / "config.toml").read_text() == CONFIG.format(lib=lib)
    cfg = config.load(one)
    assert cfg["library"]["path"] == str(lib.resolve()) and cfg["output"]["render"] == "720p"
    assert [(o["picture"], o["ndi"], o["dim"]) for o in config.screens(cfg)] == [
        (False, "Hyperspace A", 1.0), (True, "", 0.5)]

    # the second Mac: its own half, from what the first moved aside
    assert _run(tool, two, lib, monkeypatch, "--apply", "--closed") == 0
    meta2 = machinestore.read(two, machinestore.META)
    assert meta2["bank"] == ["cloud-test"] and meta2["analyzers"] == meta["analyzers"]
    assert machinestore.read(two, machinestore.DEVICES)["displays"] == ROWS
    assert machinestore.read(two, machinestore.DEVICES)["surfaces"] == devices["surfaces"]

    # a run after does nothing
    after_lib, after_home = _tree(lib), _tree(one)
    assert _run(tool, one, lib, monkeypatch, "--apply", "--closed") == 0
    assert _tree(lib) == after_lib and _tree(one) == after_home

    # the app launches on it
    app = headless.make_app(lib, machine=one)
    assert set(app.lib.meta_state.analyzers) == {"ac-drums", "analyzer"} and app.lib.meta_state.bank[0] == "cloud-test"


def test_a_role_is_rewritten_wherever_a_patch_names_it():
    doc = {"nodes": [{"kind": "cloud", "device": "room"}, {"kind": "cloud", "device": "room2"},
                     {"kind": "cloud", "device": "scan"}],
           "wires": [{"from": "kinect:room/depth", "to": "channel.a"},
                     {"from": "kinect2:room2/ir", "to": "channel.b"}],
           "routes": [{"source": "cloud:room2", "target": "x"}, {"source": "cc@room:1", "target": "y"}],
           "note": "the room is dark"}
    new, said = dm.rewrite_roles(doc)
    assert [n["device"] for n in new["nodes"]] == ["kinect-360", "kinect-one", "scan"]
    assert new["wires"][0]["from"] == "kinect:kinect-360/depth"
    assert new["wires"][1]["from"] == "kinect2:kinect-one/ir"
    assert new["routes"][0]["source"] == "cloud:kinect-one"
    assert new["routes"][1]["source"] == "cc@kinect-360:1"
    assert new["note"] == "the room is dark" and len(said) == 6
    assert dm.rewrite_roles(new)[1] == []


def test_the_lists_outputs_and_clouds_are_each_macs_own_on_or_off_as_it_had_them():
    listed = {"schema": "devices/1", "devices": [
        {"role": "bridge", "kind": "bridge", "enabled": False, "out": "IAC"},
        {"role": "phone", "kind": "osc", "port": 9000},
        {"role": "daw", "kind": "midi-out", "port": "IAC Out"},
        {"role": "take", "kind": "cloud", "file": "clouds/take.npz"},
        {"role": "leap", "kind": "hands"}]}
    here = {"schema": "devices.here/1", "on": {"bridge": True, "take": False}}
    assert dm.meta_outputs(listed, here) == {
        "bridge": {"enabled": True, "out": "IAC"}, "osc": {"phone": {"port": 9000}},
        "midi_out": {"daw": {"port": "IAC Out"}},
        "clouds": {"take": {"file": "clouds/take.npz", "enabled": False}}}
    assert dm.meta_outputs(None, None) == {} == dm.meta_outputs({"devices": "x"}, [])


def test_the_lists_kinects_options_are_each_macs_settings_by_their_detected_roles():
    listed = {"schema": "devices/1", "devices": [
        {"role": "room", "kind": "kinect", "index": 0, "near": 0.8, "far": 3.0},
        {"role": "room2", "kind": "kinect2", "serial": "155853135147", "enabled": True,
         "pipeline": "cpu", "colors": True},
        {"role": "back", "kind": "kinect", "index": 1},
        {"role": "leap", "kind": "hands"}]}
    assert dm.kinect_settings(listed) == {
        "kinect-360": {"near": 0.8, "far": 3.0}, "kinect-one": {"pipeline": "cpu", "colors": True}}
    assert dm.kinect_settings(None) == {} == dm.kinect_settings({"devices": "x"})


def test_a_surface_row_of_an_older_schema_is_the_earlier_steps_to_lift():
    current = {"schema": dm.SURFACES_SCHEMA, "displays": {"TV": _row(1.0)}}
    older = {"schema": "surfaces/2", "displays": {"TV": _row(9.0), "EPSON": _row(9.0)}}
    assert dm.surface_rows(current, older) == {"TV": _row(1.0)}
    assert dm.surface_rows(None, current) == {"TV": _row(1.0)}
    assert dm.surface_rows(current, {**current, "displays": {"TV": _row(1.0, on=False)}}) \
        == {"TV": _row(1.0)}, "a tie is the shared file's"
