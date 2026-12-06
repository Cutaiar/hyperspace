"""A show's tuning lands before the devices open: an analyzer's values wait for
it to be listed, land when it is, and are saved back while it is not."""

from __future__ import annotations

import json

from support.analyzer import DEFAULT
from support.undo import SETTLE, boot, frames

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


def test_a_shows_analyzer_waits_unreported_and_is_saved_back(tmp_path):
    eng = AudioEngine()
    control = Control(eng)
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(ViewState(), control, eng, lib.install)
    lib.attach(reg)
    values = {f"band.{DEFAULT}.gain": 3.0, f"band.{DEFAULT}.0.dec": 0.5}
    assert lib.restore(values) == []
    lib.install.save("rig")
    saved = json.loads((tmp_path / "installs" / "rig.json").read_text())["tuning"]
    assert {k: saved[k] for k in values} == values
    eng.add_analyzer(DEFAULT, "audio")
    assert reg[f"band.{DEFAULT}.gain"].value == 3.0 and reg[f"band.{DEFAULT}.0.dec"].value == 0.5


def _tuning(home, name):
    return json.loads((home / "installs" / f"{name}.json").read_text())["tuning"]


def test_waiting_values_are_the_open_installs_alone(tmp_path):
    eng = AudioEngine()
    lib = Library(tmp_path, period=0.0)
    reg = build_registry(ViewState(), Control(eng), eng, lib.install)
    lib.attach(reg)
    lib.restore({"band.kick.gain": 3.0})
    lib.install.save("a")
    lib.install.new()
    assert reg.meta_reg.held == {}
    lib.install.save("b")
    assert "band.kick.gain" not in _tuning(tmp_path, "b")
    lib.install.load("a")
    assert reg.meta_reg.held == {"band.kick.gain": 3.0}
    lib.install.load("b")
    assert reg.meta_reg.held == {}
    lib.install.save()
    assert "band.kick.gain" not in _tuning(tmp_path, "b")
    assert _tuning(tmp_path, "a")["band.kick.gain"] == 3.0


def test_undoing_an_install_load_gives_back_its_waiting_values(tmp_path):
    r = boot(tmp_path / "home")
    frames(r, SETTLE)
    r.lib.restore({"band.kick.gain": 3.0})
    r.lib.install.save("a")
    r.meta_undo.clear()
    r.lib.install.new()
    frames(r, SETTLE)
    assert r.deck.meta_reg.held == {}
    assert r.meta_undo.undo()
    assert r.deck.meta_reg.held == {"band.kick.gain": 3.0}
    r.lib.install.save()
    assert _tuning(r.home, "a")["band.kick.gain"] == 3.0


def test_undoing_an_install_load_lands_its_waiting_values_on_an_analyzer_listed_since(tmp_path):
    r = boot(tmp_path / "home")
    frames(r, SETTLE)
    r.lib.restore({"band.kick.gain": 3.0})
    r.lib.install.save("a")
    r.meta_undo.clear()
    r.lib.install.new()
    frames(r, SETTLE)
    r.audio.add_analyzer("kick", "audio")
    assert r.reg["band.kick.gain"].value != 3.0
    assert r.meta_undo.undo()
    assert r.reg["band.kick.gain"].value == 3.0 and r.deck.meta_reg.held == {}
    r.lib.install.save()
    assert _tuning(r.home, "a")["band.kick.gain"] == 3.0
