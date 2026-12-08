"""Every analyzer a node of the loadable patch that reads it, a patch's
analyzer and interface members its analyzer nodes, the device list and the
installs without them, and this Mac's interfaces its inputs
(`tools/migration/analyzernodes.py`, run by tools/migrate_library.py). The
app reads only today's form."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import patches, schema
from hyperspace.library import LOADABLE
from tools.migration import analyzernodes as N
from tools.migration import fragments, loadables

ROOT = Path(__file__).resolve().parents[2]
BH = {"role": "bh", "kind": "audio-in", "device": "BlackHole 16ch", "channels": 0, "rate": 0}
BASS = {"role": "bass", "kind": "analyzer", "source": "bh", "taps": [[5, 0.5], [6, 0.5]],
        "name": "bass"}
APC = {"role": "apc40", "kind": "midi", "profile": "apc40"}
TUNING = {"band.analyzer.gain": 1.5, "band.analyzer.0.atk": 0.02, "band.bass.trim": -6.0,
          "tempo.bpm": 120.0, "band.ctl.gain": 1.0}


def _tool():
    if "migrate_library" in sys.modules:
        return sys.modules["migrate_library"]
    spec = importlib.util.spec_from_file_location("migrate_library",
                                                  ROOT / "tools" / "migrate_library.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["migrate_library"] = mod
    spec.loader.exec_module(mod)
    return mod


def _loadable(routes, values=None, layout=None, schema_=f"{schema.LOADABLE_KIND}/26"):
    doc = {"schema": schema_, "name": "look", "note": "lane@nothing:0 is words",
           "graph": {"frame": "wired", "nodes": [{"kind": "camera"}],
                     "wires": [{"from": "camera.1", "to": "scene.camera"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "scene", "to": "output.all.image"}]},
           "values": dict(values or {}), "routes": list(routes), "desk": [], "macros": {}}
    if layout is not None:
        doc["layout"] = layout
    return doc


ROUTES = [{"source": "lane@analyzer:0", "target": "shape.1.bright", "op": "push", "value": 0.2,
           "scale": "band.analyzer.gain"},
          {"source": "lane@bass:1", "target": "shape.1.speed", "op": "push", "value": 0.1},
          {"source": "hand:right.y", "target": "shape.1.scale", "op": "push", "value": 0.1}]


def test_each_id_a_loadable_reads_is_a_node_of_it_set_up_as_the_list_had_it():
    rig = N.Rig({"bass": N._setup(BASS)}, {"band.analyzer.gain": 2.0, "band.analyzer.0.atk": 0.02,
                                          "band.bass.trim": -6.0})
    doc = _loadable(ROUTES, values={"band.analyzer.gain": 1.25},
                    layout={"render:shape.1": [-100, 40], "mod.1": [300, -20]})
    notes: list[str] = []
    out = loadables.migrate(copy.deepcopy(doc), analyzers=rig).doc
    got = N.loadable(copy.deepcopy(doc), rig, notes)
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    nodes = [e for e in out["graph"]["nodes"] if e["kind"] == "analyzer"]
    assert nodes == [{"kind": "analyzer", "id": "analyzer", "source": "audio", "taps": [[1, 1.0]]},
                     {"kind": "analyzer", "id": "bass", "source": "bh",
                      "taps": [[5, 0.5], [6, 0.5]], "name": "bass"}]
    assert out["routes"] == ROUTES, "no row is rewritten"
    # the loadable's own value wins; the install's tuning fills the rest
    assert out["values"]["band.analyzer.gain"] == 1.25
    assert out["values"]["band.analyzer.0.atk"] == 0.02 and out["values"]["band.bass.trim"] == -6.0
    # placed left of everything the patch places, one under the other
    assert out["layout"]["analyzer:analyzer"] == [-100 - N.STEP_X, -20]
    assert out["layout"]["analyzer:bass"] == [-100 - N.STEP_X, -20 + N.STEP_Y]
    assert N.ADDED.format(who="bass", source="bh", taps=[[5, 0.5], [6, 0.5]]) in notes
    assert N.TUNED.format(who="analyzer", n=1) in notes
    assert got["graph"] == out["graph"]
    # a second run adds nothing
    assert loadables.migrate(copy.deepcopy(out), analyzers=rig).doc == out
    assert N.loadable(out, rig) is out


def test_a_loadable_reading_no_analyzer_or_already_holding_its_node_is_left_as_it_is():
    plain = _loadable([ROUTES[2]])
    assert N.loadable(plain, N.Rig()) is plain
    held = _loadable(ROUTES[:1])
    held["graph"]["nodes"].append({"kind": "analyzer", "id": "analyzer", "source": "mic",
                                   "taps": [[2, 1.0]]})
    assert N.loadable(held, N.Rig()) is held
    assert N.reads({"note": "lane@bass:0", "values": {"band.ctl.0.atk": 1, "band.sel.f": 2}}) == []


def test_an_id_no_list_names_is_a_node_on_audio_and_said():
    notes: list[str] = []
    out = N.loadable(_loadable([{"source": "lane@kick:0", "target": "shape.1.bright",
                                 "op": "push", "value": 0.2}]), N.Rig(), notes)
    (node,) = [e for e in out["graph"]["nodes"] if e["kind"] == "analyzer"]
    assert node == {"kind": "analyzer", "id": "kick", "source": "audio", "taps": [[1, 1.0]]}
    assert N.UNLISTED.format(who="kick", source="audio", taps=[[1, 1.0]]) in notes


def test_a_group_of_devices_holds_its_analyzer_nodes():
    doc = _loadable(ROUTES[1:2])
    doc["groups"] = [{"id": "group.1", "name": "band", "nodes": [], "devices": ["bh", "bass"],
                      "open": False}]
    out = N.loadable(doc, N.Rig({"bass": N._setup(BASS)}))
    assert out["groups"] == [{"id": "group.1", "name": "band", "nodes": ["analyzer:bass"],
                              "open": False}]


def test_a_patch_of_analyzer_and_interface_members_is_a_patch_of_analyzer_nodes():
    doc = {"schema": "hyperspace.patch/16", "name": "Stems", "note": "", "nodes": [],
           "wires": [], "values": {}, "modifiers": [], "routes": [], "desk": [], "macros": {},
           "lfos": [], "envs": [], "ports": [], "layout": {},
           "devices": [BH, BASS, {**BASS, "role": "vox", "taps": [[9, 1.0]], "name": "vocals"}]}
    notes: list[str] = []
    out = fragments.forward(copy.deepcopy(doc), notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert "devices" not in out
    assert out["nodes"] == [
        {"kind": "analyzer", "id": "bass", "source": "bh", "taps": [[5, 0.5], [6, 0.5]],
         "name": "bass"},
        {"kind": "analyzer", "id": "vox", "source": "bh", "taps": [[9, 1.0]], "name": "vocals"}]
    assert out["layout"] == {"analyzer:bass": [0, 0], "analyzer:vox": [0, N.STEP_Y]}
    assert N.INTERFACE.format(who="bh", device="BlackHole 16ch") in notes
    assert patches.check(out) == []
    assert fragments.forward(out) == out
    # an older patch is refused at the door, in words naming the tool
    with pytest.raises(ValueError, match="older"):
        patches.forward(doc)


def test_the_list_loses_its_analyzers_and_interfaces_and_the_install_its_tuning():
    lst = {"schema": "devices/1", "devices": [APC, BH, BASS],
           "unwritten": [{"entry": dict(BASS, role="kick")}, {"entry": dict(APC, role="x")}]}
    out = N.device_list(lst)
    assert out["devices"] == [APC] and out["unwritten"] == [{"entry": dict(APC, role="x")}]
    assert N.device_list(out) is out
    inst = {"schema": "hyperspace.install/2", "tuning": dict(TUNING),
            "layout": {"device:bass": [1, 2], "device:apc40": [3, 4]}}
    got = N.install(inst, {"bass", "bh"})
    assert got["tuning"] == {"tempo.bpm": 120.0, "band.ctl.gain": 1.0}
    assert got["layout"] == {"device:apc40": [3, 4]}
    assert N.install(got, {"bass"}) is got


def test_the_installs_tuning_is_folded_where_they_agree_or_from_the_one_named():
    a = {"tuning": {"band.analyzer.gain": 1.5, "band.bass.trim": -6.0}}
    b = {"tuning": {"band.analyzer.gain": 1.5, "band.bass.trim": -3.0}}
    got, said = N.install_tuning([("a", a), ("b", b)])
    assert got == {"band.analyzer.gain": 1.5}
    assert len(said) == 1 and "bass" in said[0] and "--install" in said[0]
    assert N.install_tuning([("a", a), ("b", b)], "b")[0] == b["tuning"]


def test_this_macs_inputs_are_made_from_the_interfaces_it_had():
    new, said = N.inputs(None, {"bh": "BlackHole 16ch"}, ("in", "MacBook Pro Microphone"))
    assert new == {"schema": "inputs/1", "inputs": {
        "in": {"device": "MacBook Pro Microphone", "gain": 1.0},
        "bh": {"device": "BlackHole 16ch", "gain": 1.0}}}
    assert len(said) == 2
    have = {"schema": "inputs/1", "inputs": {"bh": {"device": "Volt", "gain": 0.5}}}
    assert N.inputs(have, {"bh": "BlackHole 16ch"}) == (None, [])
    assert N.inputs({"schema": "nope"}, {"bh": "x"}) == (None, [N.UNREAD_INPUTS])


def _library(root: Path) -> tuple[Path, Path]:
    lib, home = root / "lib", root / "home"
    (lib / LOADABLE).mkdir(parents=True)
    (lib / "installs").mkdir()
    (lib / "patches").mkdir()
    home.mkdir()
    (lib / "devices.json").write_text(json.dumps(
        {"schema": "devices/1", "devices": [APC, dict(BH, device="Volt 276"), BASS]}))
    (home / "devices.last.json").write_text(json.dumps(
        {"schema": "devices/1", "devices": [APC, BH, BASS], "unwritten": []}))
    (lib / "installs" / "rig.json").write_text(json.dumps(
        {"schema": "hyperspace.install/2", "name": "rig", "startup": None, "bank": [],
         "tuning": TUNING, "modules": {}}))
    (lib / LOADABLE / "look.json").write_text(json.dumps(_loadable(ROUTES)))
    (lib / "patches" / "stems.json").write_text(json.dumps(
        {"schema": "hyperspace.patch/16", "name": "Stems", "note": "", "nodes": [], "wires": [],
         "values": {}, "modifiers": [], "routes": [], "desk": [], "macros": {}, "lfos": [],
         "envs": [], "ports": [], "layout": {}, "devices": [BH, BASS]}))
    return lib, home


def _files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


def same_picture(path, *, library=None):
    return ["x"] * 8, []


def _closed():
    return False, "closed"


def test_the_tool_folds_the_rig_into_the_patches_and_this_macs_inputs(tmp_path, monkeypatch,
                                                                       capsys):
    """A dry run writes nothing and says what it would. `--apply` writes the
    loadable patch with its nodes (the install's tuning in its values), the
    patch of nodes, the device list and this Mac's copy without the analyzers
    and the interface, the install without its tuning, and this Mac's inputs
    with `bh` on the device `--input` names; the app then opens the patch and
    runs its nodes. A second run does nothing."""
    from hyperspace import audio, headless
    monkeypatch.setattr(audio, "default_input", lambda: "MacBook Pro Microphone")
    tool = _tool()
    lib, home = _library(tmp_path)
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    before = _files(tmp_path)
    args = ["--library", str(lib), "--input", "bh=BlackHole 16ch"]
    assert tool.main(args, picture=same_picture, running=_closed) == 0
    assert _files(tmp_path) == before
    out = capsys.readouterr().out
    assert "would write devices.json (library)" in out and "would write inputs.json" in out
    assert tool.main([*args, "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    doc = json.loads((lib / LOADABLE / "look.json").read_text())
    assert doc["schema"] == schema.SAVE_SCHEMA
    ids = [e["id"] for e in doc["graph"]["nodes"] if e["kind"] == "analyzer"]
    assert ids == ["analyzer", "bass"]
    assert doc["values"]["band.analyzer.gain"] == 1.5 and doc["values"]["band.bass.trim"] == -6.0
    stems = json.loads((lib / "patches" / "stems.json").read_text())
    assert "devices" not in stems and [e["id"] for e in stems["nodes"]] == ["bass"]
    assert json.loads((lib / "devices.json").read_text())["devices"] == [APC]
    assert json.loads((home / "devices.last.json").read_text())["devices"] == [APC]
    tuning = json.loads((lib / "installs" / "rig.json").read_text())["tuning"]
    assert tuning == {"tempo.bpm": 120.0, "band.ctl.gain": 1.0}
    assert json.loads((home / "inputs.json").read_text())["inputs"] == {
        "in": {"device": "MacBook Pro Microphone", "gain": 1.0},
        "bh": {"device": "BlackHole 16ch", "gain": 1.0}}
    (kept,) = [p for p in home.iterdir() if p.name.startswith("machine-backup-")]
    assert (kept / "library" / "devices.json").is_file()
    app = headless.make_app(lib, machine=tmp_path / "other")
    assert app.lib.load(LOADABLE, "look") == []
    assert set(app.loaded_patch.graph.analyzers.held) == {"analyzer", "bass"}
    assert app.reg["band.bass.trim"].base == -6.0
    after = _files(tmp_path)
    assert tool.main([*args, "--apply", "--closed"], picture=same_picture,
                     running=_closed) == 0
    assert {k: v for k, v in _files(tmp_path).items() if "backup" not in k} == {
        k: v for k, v in after.items() if "backup" not in k}
