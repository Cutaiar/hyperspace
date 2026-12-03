"""Scenes and strips landing on the analyzer's bands."""

import json
from pathlib import Path
from types import SimpleNamespace

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.bands import default_band_params
from hyperspace.control import SCENES, SCENES_DIR, Control
from hyperspace.library import Library, scene_doc, slug
from hyperspace.params import build_registry
from hyperspace.view import ViewState


def scene(name: str) -> dict:
    return scene_doc(SCENES_DIR / f"{slug(name)}.json")


def put_band(home: Path, name: str, doc: dict) -> Path:
    (home / "patches" / "band").mkdir(parents=True, exist_ok=True)
    path = home / "patches" / "band" / f"{slug(name)}.json"
    path.write_text(json.dumps(doc))
    return path


def wired(tmp_path):
    """An analyzer, control and registry with a library on tmp_path, wired the way app.py wires it."""
    chain = Analyzer(Analyser())
    control = Control(chain)
    audio = SimpleNamespace(chain=chain)
    reg = build_registry(ViewState(), control, audio)
    lib = Library(tmp_path)
    lib.on_layout("band", control.apply_layout)
    lib.on_load("band", control.scene_loaded)
    lib.extra("band", lambda: {"layout": audio.chain.layout()})
    control.library = lib
    lib.attach(reg)
    return reg, control, audio, lib


def test_a_scene_lands_a_complete_strip_on_every_loaded_band(tmp_path):
    _, control, audio, lib = wired(tmp_path)
    a = audio.chain
    a.add_band()
    layout = a.layout()
    a.apply_scene(scene("Bass Engine")["values"])   # six rows onto seven bands
    assert a.n == 7, "a scene re-tunes the bands loaded; only a strip load applies a layout"
    assert a.layout() == layout
    assert a.params[3].trim == -10
    assert a.params[6] == default_band_params()

    # a preset missing a key lands that key's default
    doc = scene("Percussive")
    doc["name"] = "Perc Lite"
    del doc["values"]["band.2.exp"]
    put_band(tmp_path, "Perc Lite", doc)
    control.select_scene(SCENES.index("Percussive"))
    assert a.params[2].exp == scene("Percussive")["values"]["band.2.exp"]
    lib.load("band", "Perc Lite")
    assert a.params[2].exp == lib.defaults("band")["band.2.exp"] == 0.95


def test_scene_rows_are_strip_keys_and_applying_one_resets_the_shaper():
    values = {"band.2.atk": 0.5, "band.2.f": 440.0, "band.x.atk": 1, "view.bright": 2,
              "band.0.fn": 7}
    assert A.scene_rows(values) == {2: {"atk": 0.5}, 0: {"fn": 7}}
    a = Analyzer(Analyser())
    a.st[2]["e"] = 0.9
    a.apply_scene_band(2, {"atk": 0.5, "fn": 3.0})
    assert a.params[2].atk == 0.5 and a.params[2].fn == 3 and isinstance(a.params[2].fn, int)
    assert a.params[2].dec == default_band_params().dec and a.st[2] == {}


def test_every_shipped_scene_applies_with_valid_strips():
    from hyperspace.bands import SHAPERS

    chain = Analyzer(Analyser())
    for name in SCENES:
        layout = chain.layout()
        chain.apply_scene(scene(name)["values"])
        assert chain.layout() == layout
        for p in chain.params:
            assert isinstance(p.fn, int) and 0 <= p.fn < len(SHAPERS)
            assert isinstance(p.norm, int)
            assert p.atk > 0 and p.dec > 0
