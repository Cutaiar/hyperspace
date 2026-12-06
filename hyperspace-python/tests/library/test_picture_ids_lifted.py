"""An output's picture mute as `output.<n>.picture`: the tool lifts every
stored surface that can name it (`tools/migration/pictureids.py`), and the app
reads only today's form."""

from __future__ import annotations

import copy
import tomllib

import pytest

from hyperspace import config, routing, view
from tools.migration import bindings, machine, pictureids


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
    assert out["schema"] == routing.SCHEMA == "hyperspace.bindings/13"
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
    assert config.older_form(tomllib.loads(CONFIG)) == "[[output.screens]] scene"
    new, notes = machine.config_text(CONFIG)
    assert new == CONFIG.replace("  scene = false", "  picture = false").replace(
        '"scene" = true', "picture = true").replace("output.2.scene", "output.2.picture")
    assert config.older_form(tomllib.loads(new)) == ""
    assert [s["picture"] for s in tomllib.loads(new)["output"]["screens"]] == [False, True]
    assert len(notes) == 3
    assert machine.config_text(new) == (new, [])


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
    cfg = config.load(p)
    assert "tools/migrate_library.py" in cfg["error"]
    assert config.screens(cfg)[0]["picture"] is True
    assert "hyperspace.bindings/13" in routing.refusal({"schema": "hyperspace.bindings/12",
                                                       "bindings": []})
    assert view.before_id_rule("output.1.scene")
    assert not view.before_id_rule("output.1.picture")
    assert "old id" in routing.sink_refusal(routing.Binding("param:output.1.scene", "b:0", "abs"))
