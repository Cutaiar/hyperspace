"""An output's picture mute as `output.<n>.picture`: the tool lifts every
stored surface that can name it (`tools/migration/pictureids.py`), and the app
reads only today's form."""

from __future__ import annotations

import copy
import json
import tomllib

import numpy as np
import pytest
from support.analyzer import feed
from support.loadable import boot

from hyperspace import config, patches, routing, schema, view
from hyperspace.bands import CEIL
from hyperspace.outputs import Slot, Switches
from hyperspace.overlay import register_switches
from tools.migration import bindings, fragments, loadables, machine, pictureids


def test_the_rename_moves_only_an_outputs_scene():
    assert pictureids.rename("output.2.scene") == "output.2.picture"
    assert pictureids.rename("param:output.1.scene") == "param:output.1.picture"
    for same in ("output.1.hands", "scene.geometry", "output.all.image", "output.1.scenes",
                 "shape.1.scene", 3):
        assert pictureids.rename(same) == same


def test_a_bindings_twelve_gets_the_rename_and_nothing_else():
    doc = {"schema": "hyperspace.bindings/12", "profile": "apc40",
           "bindings": [{"source": "note:0:53", "target": "output.1.scene", "op": "toggle"},
                        {"source": "param:output.2.scene", "target": "b:0", "op": "abs"},
                        {"source": "key:Z", "target": "shape.1.reset", "op": "fire"}],
           "units": {"depth": "taper"}}
    out, notes = bindings.migrate(copy.deepcopy(doc))
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/18"
    assert [(r["source"], r["target"]) for r in out["bindings"]] == [
        ("note:0:53", "output.1.picture"), ("param:output.2.picture", "b:0"),
        ("key:Z", "shape.1.reset")]
    assert {k: v for k, v in out.items() if k != "bindings"} == {
        **{k: v for k, v in doc.items() if k != "bindings"}, "schema": routing.SCHEMA,
        "units": out["units"]}
    assert len(notes) == 2 and all("picture mute" in n for n in notes)
    assert routing.refusal(out) is None
    assert bindings.migrate(out)[0] == out


def test_an_older_bindings_table_lands_with_the_picture_id():
    doc = {"schema": "hyperspace.bindings/9", "profile": "apc40",
           "bindings": [{"source": "note:0:53", "target": "output.1.scene", "op": "toggle"}],
           "units": {"depth": "taper"}}
    out, _ = bindings.migrate(doc)
    assert [r["target"] for r in out["bindings"]] == ["output.1.picture"]


CONFIG = ('# the rig\r\n[output]\r\nmonitor = 1\r\n\r\n'
          '[[output.screens]]\r\nname = "glass"\r\n  scene = false   # the glass shows hands only\r\n'
          '\r\n[[ "output".screens ]]\r\n"scene" = true\r\nhands = false\r\n'
          '[[devices]]\r\nkind = "midi"\r\nrole = "apc40"\r\n'
          'send = ["param:output.2.scene", "param:delay.1.hz"]   # lights\r\n')


def test_config_renames_each_screens_key_and_send_and_keeps_every_other_byte():
    assert config.older_form(tomllib.loads(CONFIG)) == (
        "[[output.screens]] scene, [[output.screens]] hands")
    new, notes = machine.config_text(CONFIG)
    # (the hands mute's line goes whole: the hands are a patch's own nodes)
    assert new == CONFIG.replace("  scene = false", "  picture = false").replace(
        '"scene" = true', "picture = true").replace("output.2.scene", "output.2.picture").replace(
        "hands = false\r\n", "")
    assert config.older_form(tomllib.loads(new)) == ""
    assert [s["picture"] for s in tomllib.loads(new)["output"]["screens"]] == [False, True]
    assert not [s for s in tomllib.loads(new)["output"]["screens"] if "hands" in s]
    # a note per rename, one for the mute's line, and one for the window whose
    # picture is off with the hands left on: it shows its ground
    assert len(notes) == 5
    assert [n for n in notes if "output 1: picture = false" in n and "ground" in n]
    assert [n for n in notes if "output 2's hands is gone" in n]
    # the lifted text is a fixed point; a window with its picture off is said each run
    again, standing = machine.config_text(new)
    assert again == new
    assert standing == [n for n in notes if "output 1: picture = false" in n]


def test_config_never_writes_a_screens_key_it_cannot_rename():
    with pytest.raises(ValueError, match="both scene and picture"):
        machine.config_text("[[output.screens]]\nscene = true\npicture = false\n")
    with pytest.raises(ValueError, match="by hand"):
        machine.config_text("[output]\nscreens = [{scene = true}]\n")


def test_the_shared_device_list_sends_the_picture_id():
    doc = {"schema": "devices/1",
           "devices": [{"kind": "midi", "role": "a", "send": ["param:output.1.scene"]},
                       {"kind": "bridge", "role": "c", "send": "param:output.3.scene"}]}
    got = machine.devices_doc(doc)
    assert got is not None
    assert got["devices"][0]["send"] == ["param:output.1.picture"]
    assert got["devices"][1]["send"] == "param:output.3.picture"
    assert machine.devices_doc(got) is None


def test_the_app_reads_no_scene_key_and_no_scene_id(tmp_path):
    p = tmp_path / "config.toml"
    p.write_text("[[output.screens]]\nscene = false\n")
    cfg = config.read_toml(p)
    assert "tools/migrate_library.py" in cfg["error"]
    assert config.screens(cfg)[0]["picture"] is True
    assert "hyperspace.bindings/18" in routing.refusal({"schema": "hyperspace.bindings/12",
                                                       "bindings": []})
    assert view.before_id_rule("output.1.scene")
    assert not view.before_id_rule("output.1.picture")
    assert "old id" in routing.sink_refusal(routing.Binding("param:output.1.scene", "b:0", "abs"))


def _scaled_twenty_two() -> dict:
    """A `/22` loadable patch: a performer route scaled by output 1's picture
    mute, a macro's subscriber on output 2's, and a name, a note and a label
    that say the old id (words, never moved)."""
    return {"schema": "hyperspace.loadable/22", "name": "output.1.scene",
            "note": "scaled by output.1.scene",
            "values": {"shape.1.bright": 0.25},
            "routes": [{"source": "lane:0", "target": "shape.1.bright", "op": "push",
                        "value": 0.5, "rest": 0.0, "scale": "output.1.scene"}],
            "desk": [], "macros": {"macro.1": {"label": "output.2.scene", "subs": [
                {"base": "output.2.scene", "from": 0, "to": 1}]}},
            "graph": {"frame": "wired", "nodes": [],
                      "wires": [{"from": "shape.1", "to": "scene.geometry"},
                                {"from": "scene", "to": "output.all.image"}]}}


def test_a_loadable_twenty_two_names_the_picture_in_every_reference_and_nowhere_else():
    doc = _scaled_twenty_two()
    got = loadables.migrate(copy.deepcopy(doc))
    out = got.doc
    assert out["schema"] == schema.SAVE_SCHEMA == "hyperspace.loadable/28"
    assert out["routes"][0]["scale"] == "output.1.picture"
    assert out["macros"]["macro.1"]["subs"][0]["base"] == "output.2.picture"
    assert (out["name"], out["note"], out["macros"]["macro.1"]["label"]) == (
        "output.1.scene", "scaled by output.1.scene", "output.2.scene")
    assert any("picture mute" in n for n in got.notes)
    assert loadables.migrate(copy.deepcopy(out)).doc == out
    assert "tools/migrate_library.py" in schema.refusal(doc, where="t")


def test_a_patch_thirteen_names_the_picture_in_its_route_scale():
    doc = {"schema": "hyperspace.patch/13", "name": "p", "note": "",
           "nodes": [], "wires": [], "values": {}, "modifiers": [],
           "routes": [{"source": "lane:0", "target": "shape.1.bright", "op": "push",
                       "value": 0.5, "scale": "output.1.scene"}],
           "desk": [], "macros": {}, "lfos": [], "envs": [], "ports": [], "layout": {}}
    notes: list[str] = []
    out = fragments.forward(copy.deepcopy(doc), notes=notes)
    assert out["schema"] == patches.SCHEMA == "hyperspace.patch/18"
    assert out["routes"][0]["scale"] == "output.1.picture"
    assert any("picture mute" in n for n in notes)
    assert fragments.forward(copy.deepcopy(out)) == out
    with pytest.raises(ValueError, match="run tools/migrate_library.py"):
        patches.forward(doc)


def test_a_bindings_row_scaled_by_the_old_mute_is_scaled_by_the_picture():
    doc = {"schema": "hyperspace.bindings/12", "profile": "apc40",
           "bindings": [{"source": "cc:0:48", "target": "master.gain", "op": "abs",
                         "scale": "output.1.scene"}],
           "units": {"depth": "taper"}}
    out, _ = bindings.migrate(doc)
    assert [r.get("scale") for r in out["bindings"]] == ["output.1.picture"]


def _lanes(router, n=64):
    """The `analyzer` device's lanes fed to `router`, every lane at its ceiling."""
    feed(router, np.full(n, CEIL))


def test_a_migrated_route_is_still_gated_by_the_picture_mute(tmp_path):
    r = boot(tmp_path)
    register_switches(r.reg, [Slot(1, name="", switches=Switches(), win="w1")])
    path = tmp_path / "loadable" / "scaled.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**loadables.migrate(_scaled_twenty_two()).doc,
                                "name": "SCALED", "macros": {}}))
    r.loaded_patch.load("SCALED")
    assert [b.scale for b in r.router.table.routes()] == ["output.1.picture"]
    picture, bright = r.reg["output.1.picture"], r.reg["shape.1.bright"]
    moved = {}
    for on in (False, True):
        picture.set(on)
        bright.set_norm(0.25)
        _lanes(r.router)
        r.router.modulate()
        r.reg.apply()
        moved[on] = bright._norm_of(bright.value)
    assert moved[False] == pytest.approx(0.25) and moved[True] == pytest.approx(0.75)
