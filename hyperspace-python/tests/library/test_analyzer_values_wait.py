"""The meta controller's values land before the devices open: an analyzer's
values wait for it to be listed, land when it is, and are saved back while it
is not."""

from __future__ import annotations

import json

from support.analyzer import DEFAULT

from hyperspace import machinestore
from hyperspace.audio import AudioEngine
from hyperspace.control import Control
from hyperspace.library import Library
from hyperspace.params import build_meta, build_registry, is_analyzer_id
from hyperspace.view import ViewState

TWO = {"bands": [{"f": 60.0, "q": 1.0, "curve": "rect", "name": "kick"},
                 {"f": 5000.0, "q": 1.0, "curve": "rect", "name": "hat"}]}


def test_an_analyzer_id_is_its_own_and_never_a_desk_control():
    assert is_analyzer_id("band.kick.2.atk") and is_analyzer_id("band.analyzer.gain")
    for pid in ("band.ctl.2.post", "band.sel.atk", "band.select", "band.2.atk", "tempo.bpm",
                "band.kick"):
        assert not is_analyzer_id(pid), pid


def test_values_of_an_analyzer_not_listed_wait_and_land_when_it_is():
    eng = AudioEngine()
    reg = build_meta(Control(eng), eng)
    rest = reg.hold({f"band.{DEFAULT}.gain": 2.0, f"band.{DEFAULT}.1.atk": 0.3,
                     f"band.{DEFAULT}.layout": json.dumps(TWO, sort_keys=True),
                     "tempo.bpm": 120})
    assert rest == ["tempo.bpm"]
    assert f"band.{DEFAULT}.gain" not in reg
    lst = eng.add_analyzer(DEFAULT, "audio")
    assert lst.chain.band_names == ["kick", "hat"], "the layout lands first"
    assert reg[f"band.{DEFAULT}.gain"].value == 2.0
    assert reg[f"band.{DEFAULT}.1.atk"].value == 0.3
    assert reg.held == {}


def test_a_meta_controllers_analyzer_waits_unreported_and_is_saved_back(tmp_path):
    eng = AudioEngine()
    control = Control(eng)
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(ViewState(), control, eng, lib.meta_state)
    lib.attach(reg)
    values = {f"band.{DEFAULT}.gain": 3.0, f"band.{DEFAULT}.0.dec": 0.5}
    assert lib.restore(values) == []
    lib.close_meta()
    saved = machinestore.read(tmp_path, machinestore.META)["values"]
    assert {k: saved[k] for k in values} == values
    eng.add_analyzer(DEFAULT, "audio")
    assert reg[f"band.{DEFAULT}.gain"].value == 3.0 and reg[f"band.{DEFAULT}.0.dec"].value == 0.5
