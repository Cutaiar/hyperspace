"""The analyzer the engine ran itself named `analyzer`, by its id: the tool
lifts every stored surface that named it by bare ids
(`tools/migration/analyzerids.py`), and the app reads only today's form."""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path

import pytest

from hyperspace import patches, routing, schema
from tools.migration import analyzerids, bindings, fragments, loadables, machine, shows


@pytest.mark.parametrize("old, new", [
    ("lane:3", "lane@analyzer:3"),
    ("lane:*", "lane@analyzer:*"),
    ("band.2.atk", "band.analyzer.2.atk"),
    ("band.0.reset", "band.analyzer.0.reset"),
    ("master.gain", "band.analyzer.gain"),
    ("master.trim", "band.analyzer.trim"),
    ("param:master.dyn", "param:band.analyzer.dyn"),
])
def test_a_bare_id_is_the_analyzer_devices(old, new):
    assert analyzerids.rename(old) == new
    assert analyzerids.old(old) and not analyzerids.old(new)
    assert analyzerids.rename(new) == new


def test_a_desk_names_the_analyzer_it_controls():
    assert analyzerids.desk("band.3.post") == "band.ctl.3.post"
    assert analyzerids.desk("master.dyn") == "band.ctl.dyn"
    assert analyzerids.desk("lane:*") == "lane@analyzer:*"


@pytest.mark.parametrize("same", [
    "lane@kick:3", "band.kick.2.atk", "band.sel.post", "band.select", "band.preset",
    "band.analyzer.gain", "master.level", "lfo:0", "shape.1.speed", 3, None])
def test_everything_else_stays(same):
    assert analyzerids.rename(same) == same
    assert analyzerids.desk(same) == same


ROUTES = [{"source": "lane:0", "target": "shape.1.rate.ZW", "op": "push", "value": 0.0625,
           "scale": "master.gain"},
          {"source": "hand:right.y", "target": "shape.1.speed", "op": "position", "value": 0.5}]


def test_a_loadable_patch_lifts_to_today_with_its_routes_on_the_analyzer_device():
    doc = {"schema": "hyperspace.loadable/23", "name": "t", "note": "lane:0 moves it",
           "values": {"shape.1.speed": 0.2}, "routes": copy.deepcopy(ROUTES), "macros": {},
           "modifiers": [{"id": "mod.1", "kind": "combine", "in": ["lane:2", "lfo:0"],
                          "how": "mul"}],
           "graph": {"frame": "wired", "nodes": [{"kind": "camera"}],
                     "wires": [{"from": "camera.1", "to": "scene.camera"},
                               {"from": "shape.1", "to": "scene.geometry"},
                               {"from": "scene", "to": "output.all.image"}]}}
    out = loadables.migrate(doc).doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/27"
    assert [(r["source"], r.get("scale")) for r in out["routes"]] == [
        ("lane@analyzer:0", "band.analyzer.gain"), ("hand:right.y", None)]
    assert out["modifiers"][0]["in"] == ["lane@analyzer:2", "lfo:0"]
    assert out["note"] == "lane:0 moves it", "words are not ids"
    assert loadables.migrate(out).doc == out


def test_a_patch_that_reads_the_old_lanes_carries_the_analyzer_it_reads_as_a_node():
    doc = {"schema": "hyperspace.patch/14", "name": "p", "note": "", "nodes": [], "wires": [],
           "values": {}, "modifiers": [], "routes": copy.deepcopy(ROUTES[:1]), "desk": [],
           "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {},
           "devices": [{"role": "scarlett", "kind": "audio-in", "device": "x",
                        "channels": 0, "rate": 0}]}
    out = fragments.forward(doc)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/17"
    assert out["routes"][0]["source"] == "lane@analyzer:0"
    assert out["nodes"] == [{"kind": "analyzer", "id": "analyzer", "source": "audio",
                             "taps": [[1, 1.0]]}]
    assert "analyzer:analyzer" in out["layout"]
    assert "devices" not in out, "an interface member is dropped"
    assert fragments.forward(out) == out


def test_a_band_preset_names_no_analyzer_and_keeps_its_values():
    doc = {"schema": "hyperspace.patch/14", "group": "band", "name": "Balanced",
           "layout": {"bands": [{"f": 100.0, "q": 1.0, "curve": "rect", "name": "bass"}]},
           "values": {"band.0.atk": 0.25, "band.0.fn": 1}}
    out = fragments.forward(doc)
    assert out == {**doc, "schema": patches.SCHEMA}


def test_a_bindings_table_points_its_desk_at_the_analyzer_it_controls():
    doc = {"schema": "hyperspace.bindings/13", "profile": "apc40",
           "bindings": [{"source": "cc:0:7", "target": "band.0.post", "op": "abs"},
                        {"source": "cc:6:7", "target": "master.dyn", "op": "abs"},
                        {"source": "note:0:48", "target": "band.0.reset", "op": "toggle"},
                        {"source": "note:0:51", "target": "band.select", "op": "set",
                         "value": 0},
                        {"source": "lane:*", "target": "bridge:0", "op": "sink"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/15"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("cc:0:7", "band.ctl.0.post"), ("cc:6:7", "band.ctl.dyn"),
        ("note:0:48", "band.ctl.0.reset"), ("note:0:51", "band.select"),
        ("lane@analyzer:*", "bridge:0")]
    assert len(notes) == 4
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_a_device_lists_sends_name_the_analyzer_and_no_analyzer_is_added():
    doc = {"schema": "devices/1", "devices": [
        {"role": "bridge", "kind": "bridge", "send": ["lane:*", "param:master.gain"]}]}
    out = machine.devices_doc(doc)
    assert out["devices"] == [{"role": "bridge", "kind": "bridge",
                               "send": ["lane@analyzer:*", "param:band.analyzer.gain"]}]
    assert machine.devices_doc(out) is None
    mine = {"schema": "devices/1", "devices": [{"role": "analyzer", "kind": "analyzer",
                                                "source": "scarlett"}]}
    assert machine.devices_doc(mine) is None, "an analyzer already there is kept as it is"


def test_an_install_holds_the_analyzers_settings_its_layout_and_its_node(tmp_path):
    layout = {"bands": [{"f": 60.0, "q": 1.0, "curve": "rect", "name": "kick"},
                        {"f": 5000.0, "q": 1.0, "curve": "rect", "name": "hat"}]}
    band = tmp_path / "patches" / "band"
    band.mkdir(parents=True)
    (band / "two.json").write_text(json.dumps({"schema": "hyperspace.patch/17",
                                               "group": "band", "name": "Two",
                                               "layout": layout, "values": {}}))
    doc = {"schema": "hyperspace.install/1", "name": "rig", "startup": None, "bank": [],
           "tuning": {"band.1.atk": 0.3, "master.gain": 2.0, "tempo.bpm": 120},
           "modules": {"band": "Two", "master": "Hot", "tempo": "Fast"},
           "layout": {"analyzer": [10, 20], "lfo.1": [0, 0]}}
    out = shows.install_tidy(doc, analyzerids.band_layouts(tmp_path))
    assert out["schema"] == "hyperspace.install/2"
    assert out["tuning"] == {"band.analyzer.1.atk": 0.3, "band.analyzer.gain": 2.0,
                             "tempo.bpm": 120,
                             "band.analyzer.layout": json.dumps(layout, sort_keys=True)}
    assert out["modules"] == {"tempo": "Fast"}
    assert out["layout"] == {"device:analyzer": [10, 20], "lfo.1": [0, 0]}
    assert shows.install_tidy(out, analyzerids.band_layouts(tmp_path)) is None


def _tool():
    name = "migrate_library_analyzers"
    if name not in sys.modules:
        spec = importlib.util.spec_from_file_location(
            name, Path(__file__).resolve().parents[2] / "tools" / "migrate_library.py")
        sys.modules[name] = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(sys.modules[name])
    return sys.modules[name]


def _rig(tmp_path, devices, tuning):
    home, lib = tmp_path / "machine", tmp_path / "Drive"
    (lib / "installs").mkdir(parents=True)
    home.mkdir()
    (home / "config.toml").write_text(f'[library]\npath = "{lib}"\n')
    (lib / "devices.json").write_text(json.dumps({"schema": "devices/1", "devices": devices}))
    (lib / "installs" / "rig.json").write_text(json.dumps(
        {"schema": "hyperspace.install/1", "name": "rig", "startup": None, "bank": [],
         "tuning": tuning, "modules": {}}))
    return home, lib


def _files(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*"))
            if p.is_file()}


MINE = {"role": "analyzer", "kind": "analyzer", "source": "scarlett"}


def test_a_device_already_named_analyzer_beside_the_old_analyzer_is_refused_whole(
        tmp_path, monkeypatch, capsys):
    home, _lib = _rig(tmp_path, [MINE], {"master.gain": 2.0, "band.analyzer.gain": 0.5})
    monkeypatch.setenv("HYPERSPACE_HOME", str(home))
    before = _files(tmp_path)
    assert _tool().main(["--apply", "--closed"], picture=lambda *a, **k: (["x"], []),
                        running=lambda: (False, "closed")) == 2
    assert _files(tmp_path) == before
    err = capsys.readouterr().err
    assert "not run:" in err and "scarlett" in err and "rig.json" in err
    assert "Nothing was written" in err


def test_a_device_named_analyzer_with_nothing_old_left_is_no_collision(tmp_path):
    home, lib = _rig(tmp_path, [MINE], {"band.analyzer.gain": 0.5})
    assert analyzerids.collision(home, lib, "devices.json", "devices.last.json",
                                 "config.toml") is None
    home, lib = _rig(tmp_path / "b", [analyzerids.ENTRY], {"master.gain": 2.0})
    assert analyzerids.collision(home, lib, "devices.json", "devices.last.json",
                                 "config.toml") is None, "the analyzer this tool adds"


def test_a_device_named_analyzer_in_this_macs_config_is_found_too(tmp_path):
    home, lib = _rig(tmp_path, [], {"band.2.atk": 0.3})
    (home / "config.toml").write_text(
        f'[library]\npath = "{lib}"\n[[devices]]\nrole = "analyzer"\nkind = "midi"\n')
    said = analyzerids.collision(home, lib, "devices.json", "devices.last.json", "config.toml")
    assert said is not None and "config.toml" in said and "midi" in said
