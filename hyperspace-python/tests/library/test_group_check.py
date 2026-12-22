"""tools/group_check.py: a group that names only catalog roles, channels within
the model's inputs, well-formed ids and tuning that reads passes; anything
else is refused in words."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from hyperspace import devicecatalog as cat
from hyperspace import patches

ROOT = Path(__file__).resolve().parents[2]
EIGHTEEN = cat.Model("test-18", "an 18-input interface", "audio-in", cat.AUDIO,
                     cat.port_has("Test 18"), "test-18", inputs=18)
TWO = {"bands": [{"f": 60.0, "q": 1.0, "curve": "rect", "name": "kick"},
                 {"f": 5000.0, "q": 1.0, "curve": "rect", "name": "hat"}]}


def _tool():
    spec = importlib.util.spec_from_file_location("group_check", ROOT / "tools" / "group_check.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def tool(monkeypatch):
    monkeypatch.setattr(cat, "MODELS", (*cat.MODELS, EIGHTEEN))
    return _tool()


def _group(**analyzers) -> dict:
    return {"schema": patches.SCHEMA, "name": "full band", "nodes": [], "wires": [],
            "analyzers": analyzers}


def test_a_well_formed_group_passes(tool, tmp_path):
    doc = _group(kick={"source": "test-18", "taps": [[1, 1.0]], "name": "kick",
                       "tuning": {"gain": 0.9, "layout": TWO, "0.atk": 0.2}},
                 vox={"source": "test-18", "taps": [[17, 0.5], [18, 0.5]]})
    assert tool.refusals(doc) == []
    path = tmp_path / "band.json"
    path.write_text(json.dumps(doc))
    assert tool.main([str(path)]) == 0


@pytest.mark.parametrize(("entry", "words"), [
    ({"source": "Scarlett 18i20 USB", "taps": [[1, 1.0]]}, "no device role"),
    ({"source": "apc40", "taps": [[1, 1.0]]}, "no audio inputs"),
    ({"source": "test-18", "taps": [[19, 1.0]]}, "past the test-18's inputs (1 to 18)"),
    ({"source": "test-18", "taps": [[0, 1.0]]}, "past the test-18's inputs"),
    ({"source": "test-18", "taps": [[1, 2.0]]}, "gain is 0 to 1"),
    ({"source": "test-18", "taps": [["1", 1.0]]}, "is not [channel, gain]"),
    ({"source": "test-18", "tuning": {"colour": 1.0}}, "no setting of an analyzer"),
    ({"source": "test-18", "tuning": {"layout": {"bands": []}}}, "tuning layout"),
    ({"source": "test-18", "device": "Scarlett 18i20 USB"}, "no key 'device'"),
])
def test_a_group_naming_what_cannot_spawn_is_refused_in_words(tool, entry, words):
    got = tool.refusals(_group(kick=entry))
    assert len(got) == 1 and words in got[0], got


def test_an_interface_by_its_detected_role_or_an_engine_source_passes(tool):
    doc = _group(kick={"source": "scarlett-18i20-usb", "taps": [[24, 1.0]]},
                 room={"source": "mic"}, mix={"source": "audio", "taps": [[1, 1.0]]})
    assert tool.refusals(doc) == []


def test_an_id_that_is_no_role_is_refused(tool):
    for aid in ("Kick", "2", "kick drum"):
        (why,) = tool.refusals(_group(**{aid: {"source": "test-18"}}))
        assert "lower case words joined by dashes" in why


def test_the_rest_of_the_patch_is_checked_as_the_app_reads_it(tool, tmp_path):
    doc = {**_group(), "schema": "hyperspace.patch/1"}
    assert any("schema" in w for w in tool.refusals(doc))
    path = tmp_path / "old.json"
    path.write_text(json.dumps(doc))
    assert tool.main([str(path)]) == 1
    (tmp_path / "bad.json").write_text("{")
    assert tool.main([str(tmp_path / "bad.json")]) == 2
