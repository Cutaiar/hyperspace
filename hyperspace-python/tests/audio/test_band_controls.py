# ruff: noqa: F811 — `shell_rig` is taken from support.ui_shell as the fixture argument
"""The analyzer's band params on the panel: the scene combo, strip loads, reset
and undo, and band edits through the registry."""

import json
import warnings
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.ui_shell import rig as shell_rig  # noqa: F401
from support.undo import boot

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import CURVES, Analyzer
from hyperspace.bands import BANDS, default_band_params
from hyperspace.control import SCENES, SCENES_DIR, Control
from hyperspace.deck import Deck
from hyperspace.library import Library, scene_doc, slug
from hyperspace.params import build_registry
from hyperspace.routing import Binding, Bindings, act
from hyperspace.view import ViewState


def scene(name: str) -> dict:
    """A band scene's document, read as control.py does."""
    return scene_doc(SCENES_DIR / f"{slug(name)}.json")


def put_band(home: Path, name: str, doc: dict) -> Path:
    """A band preset of the user's in `home`, as the strip would save it."""
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    path = home / "patches" / "band" / f"{slug(name)}.json"
    path.write_text(json.dumps(doc))
    return path


def rig():
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    reg = build_registry(ViewState(), control, audio)
    return reg, control, audio


def wired(tmp_path):
    """A rig with a library on tmp_path, wired the way app.py wires it."""
    reg, control, audio = rig()
    lib = Library(tmp_path)
    lib.on_layout("band", control.apply_layout)
    lib.on_load("band", control.scene_loaded)
    lib.extra("band", lambda: {"layout": audio.chain.layout()})
    control.library = lib
    lib.attach(reg)
    return reg, control, audio, lib


def strip_of(chain):
    return [(p.fn, p.pre, p.post, p.atk, p.dec, p.thr, p.exp, p.trn, p.trim)
            for p in chain.params]


class Two:
    """Two real decks over one meta controller, deck a from the rig."""

    def __init__(self, home):
        self.rig = boot(home)
        self.decks = {"a": self.rig.deck, "b": Deck.beside(self.rig.deck)}
        self.a, self.b = self.decks["a"], self.decks["b"]
        self.meta = self.a.meta_reg


@pytest.fixture()
def two(tmp_path):
    return Two(tmp_path / "home")


def _shared_drops(caught) -> list[str]:
    """`Registry.remove`'s warnings among `caught`. Recorded, not raised as errors:
    a landing's own `except` could swallow an error and pass the test."""
    return [str(w.message) for w in caught if "is shared: a deck's registry" in str(w.message)]


def test_a_scene_or_strip_load_lands_on_the_base_and_the_combo_follows(tmp_path):
    reg, control, audio, lib = wired(tmp_path)
    # a scene select is a base write when a registry is attached, so the strip
    # reads clean at once, not after the fold
    p = reg["band.1.atk"]
    control.select_scene(SCENES.index("Kick & Sizzle"))
    want = scene("Kick & Sizzle")["values"]["band.1.atk"]
    assert p.base == want, "the scene landed on the base"
    assert not lib.is_dirty("band"), "clean straight after the select"
    control.reset_band(1)
    assert p.base == want and not lib.is_dirty("band")
    # no library: the combo writes the analyzer's Params directly
    _, bare, bare_audio = rig()
    bare.select_scene(SCENES.index("Kick & Sizzle"))
    assert bare_audio.chain.params[1].atk == want

    # the combo's scenes are code data, the strip's loadable patches the user's:
    # a band preset saved under a scene's name with the scene's document lands the
    # same strip, the combo follows a strip load of it, and a strip load keeps
    # the band names because the layout carries them
    home = tmp_path / "strip"
    reg, control, audio, lib = wired(home)
    assert reg["scene.select"].names == list(SCENES)
    assert lib.list("band") == [], "nothing ships: the strip lists the user's patches"
    put_band(home, "Kick & Sizzle", scene("Kick & Sizzle"))
    put_band(home, "Balanced", scene("Balanced"))
    control.select_scene(SCENES.index("Kick & Sizzle"))
    by_combo = strip_of(audio.chain)
    assert lib.current("band") == "Kick & Sizzle" and not lib.is_dirty("band")
    lib.load("band", "Balanced")
    assert audio.chain.band_names == [b.id for b in BANDS], "a strip load keeps the names"
    assert control.scene == 0, "the strip moved the combo"
    lib.load("band", "Kick & Sizzle")
    assert strip_of(audio.chain) == by_combo
    assert control.scene == SCENES.index("Kick & Sizzle")


def test_reset_all_and_its_undo_are_one_whole_step(tmp_path):
    reg, control, audio = rig()
    control.add_band()
    audio.chain.params[2].post = 3.3
    control.scene = SCENES.index("Glacial Drift")
    control.reset_all_clicked()
    assert audio.chain.n == 7 and "band.6.f" in reg, "reset never changes the layout"
    assert audio.chain.params[2].post == 0.7 and control.undo_armed
    assert audio.chain.params[6] == default_band_params()
    control.reset_all_clicked()                       # undo: seven bands, old values
    assert audio.chain.n == 7 and audio.chain.params[2].post == 3.3 and not control.undo_armed

    # the combo applies no layout, so its reference for "clean" is the state it
    # landed, not the file's layout ids; a reset undo puts the strip's current
    # loadable patch back too
    home = tmp_path / "combo"
    reg, control, audio, lib = wired(home)
    put_band(home, "Balanced", scene("Balanced"))       # the strip's Balanced: the user's
    control.add_band()                                # seven bands, not the file's six
    control.select_scene(SCENES.index("Bass Engine"))
    assert audio.chain.n == 7 and lib.current("band") == "Bass Engine"
    assert not lib.is_dirty("band")
    reg["band.1.atk"].set_value(0.4)
    assert lib.is_dirty("band")
    lib.load("band", "Balanced")                      # six bands, clean
    lib.save_as("band", "Mine")
    assert lib.current("band") == "Mine" and not lib.is_dirty("band")
    control.reset_all_clicked()                       # to Balanced, the combo's scene
    assert lib.current("band") == "Balanced"
    control.reset_all_clicked()                       # undo
    assert lib.current("band") == "Mine" and not lib.is_dirty("band")

    # a strip load is a scene change for the undo
    home = tmp_path / "undo"
    _, control, audio, lib = wired(home)
    put_band(home, "Balanced", scene("Balanced"))
    control.add_band()
    audio.chain.params[2].pre = 3.3
    control.reset_all_clicked()
    assert control.undo_armed and audio.chain.n == 7
    lib.load("band", "Balanced")                      # six bands now
    assert audio.chain.n == 6 and not control.undo_armed


@pytest.mark.parametrize("deck", ["a", "b"])
def test_adding_removing_or_moving_a_band_rebuilds_its_params_on_both_decks(two, deck):
    reg, control, audio = rig()
    ids = lambda: [p.id for p in reg if p.id.startswith("band.")]
    assert "band.5.f" in reg and "band.6.f" not in reg
    assert reg["band.select"].names == [b.id for b in BANDS]
    assert reg["band.0.f"].value == pytest.approx(np.sqrt(20 * 60))
    assert reg["band.0.f"].log and reg["band.0.q"].log
    assert reg["band.0.curve"].names == [c.tag for c in CURVES]
    assert not reg["band.add"].modulatable and not reg["band.remove"].modulatable

    reg["band.add"].fire()
    assert audio.chain.n == 7 and control.selb == 5   # the new band, in frequency order
    assert "band.6.f" in reg and "band.6.reset" in reg
    assert len(reg["band.select"].names) == 7
    assert reg["band.6.fn"].label.startswith("air ")   # air moved up one
    assert reg["band.sel.f"].value == audio.chain.spec[5].f

    reg["band.sel.curve"].set(2)
    reg["band.sel.q"].set_value(2.0)
    assert audio.chain.spec[5].curve == 2 and audio.chain.spec[5].q == 2.0
    reg["band.sel.f"].set_norm(0.0)                   # the bottom of the log range
    assert audio.chain.spec[5].f == pytest.approx(A.F_LO)

    reg["band.remove"].fire()
    assert audio.chain.n == 6 and "band.6.f" not in reg and control.selb == 5
    assert sorted(ids()) == sorted(pid for pid in ids())
    for _ in range(6):
        reg["band.remove"].fire()
    assert audio.chain.n == 1 and control.selb == 0   # the last band stays
    assert "band.0.atk" in reg and "band.1.atk" not in reg

    # moving a band keeps the open strip on it
    reg, control, audio = rig()
    control.selb = 0
    control.move_band(0, 5)
    assert control.selb == 5 and audio.chain.band_names[5] == "sub"
    assert reg["band.5.fn"].label.startswith("sub ")

    # a band removed by the app's verb leaves both decks' registries, with no
    # shared warning: the verb drops through the meta registry
    reg, chain = two.decks[deck].reg, two.rig.chain
    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        reg["band.add"].fire()
        last = chain.n - 1
        gone = [p.id for p in two.meta if p.id.startswith(f"band.{last}.")]
        assert gone and all(pid in two.a.reg and pid in two.b.reg for pid in gone)
        two.rig.control.selb = last
        reg["band.remove"].fire()
    assert _shared_drops(caught) == []
    assert chain.n == last
    for pid in gone:
        assert pid not in two.meta and pid not in two.a.reg and pid not in two.b.reg
    for pid in (p.id for p in two.meta if p.id.startswith("band.")):
        assert two.a.reg[pid] is two.meta[pid] is two.b.reg[pid]


def test_applying_a_layout_rebuilds_the_params_and_restore_lands_the_values():
    reg, control, audio = rig()
    lay = {"bands": [{"f": 80, "q": 1}, {"f": 800, "q": 1, "curve": "BUTTER"}]}
    control.apply_layout(lay)
    assert audio.chain.n == 2 and "band.2.f" not in reg
    missing = reg.restore({"band.1.atk": 0.02, "band.1.q": 3.0, "band.9.atk": 0.5})
    assert missing == ["band.9.atk"]
    assert audio.chain.params[1].atk == 0.02 and audio.chain.spec[1].q == 3.0
    assert audio.chain.layout()["bands"][1]["curve"] == "butter"
    snap = reg.snapshot("band")
    assert "band.1.q" in snap and "band.sel.q" not in snap and "band.select" not in snap


def test_an_edited_band_preset_is_reapplied_with_its_layout(tmp_path):
    _, control, audio, lib = wired(tmp_path)
    doc = scene("Balanced")
    doc["name"] = "Warm"
    doc["values"]["band.1.atk"] = 0.777
    path = put_band(tmp_path, "Warm", doc)
    control.add_band()
    control.add_band()
    assert audio.chain.n == 8
    lib.load("band", "Warm")                          # the strip's road: layout included
    assert audio.chain.n == 6 and audio.chain.params[1].atk == 0.777
    doc["values"]["band.1.atk"] = 0.555
    path.write_text(json.dumps(doc))
    control.add_band()
    assert lib.poll(now=20.0)
    assert audio.chain.n == 6 and audio.chain.params[1].atk == 0.555
    assert lib.current("band") == "Warm"


@pytest.mark.parametrize("row", [
    Binding("pad:S", "output.passthrough", "toggle"),
    Binding("pad:S", "band.0.curve", "step", 1.0),
    Binding("key:b", "band.0.fn", "step", 1.0),
    Binding("pad:S", "scene.select", "step", 1.0),
    Binding("pad:S", "tempo.bpm", "step", 1.0),
])
def test_a_key_or_pad_button_moves_a_band_meta_param(shell_rig, row):
    p = shell_rig.reg[row.target]
    was = p.value
    assert Bindings().add(row) is row
    act(shell_rig.reg, row)
    assert p.value != was, row.target
