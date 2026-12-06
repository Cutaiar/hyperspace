"""Band presets' strips landing on the analyzer's bands."""

import json
from pathlib import Path
from types import SimpleNamespace

from support import band_presets

from hyperspace import analyzer as A
from hyperspace.analysis import Analyser
from hyperspace.analyzer import Analyzer
from hyperspace.bands import default_band_params
from hyperspace.control import Control
from hyperspace.library import Library, slug
from hyperspace.params import build_registry
from hyperspace.view import ViewState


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
    lib.on_layout("band", control.apply_layout, control.layout_values)
    lib.extra("band", lambda: {"layout": audio.chain.layout()})
    control.library = lib
    lib.attach(reg)
    return reg, control, audio, lib


def test_a_strip_lands_complete_on_every_loaded_band_and_a_missing_key_takes_its_default(
        tmp_path):
    _, _control, audio, lib = wired(tmp_path)
    a = audio.chain
    a.add_band()
    layout = a.layout()
    a.apply_strip(band_presets.doc("Bass Engine")["values"])   # six rows onto seven bands
    assert a.n == 7, "a strip re-tunes the bands loaded; only a preset load applies a layout"
    assert a.layout() == layout
    assert a.params[3].trim == -10
    assert a.params[6] == default_band_params()

    # a preset missing a key lands that key's default
    doc = band_presets.doc("Percussive")
    doc["name"] = "Perc Lite"
    del doc["values"]["band.2.exp"]
    put_band(tmp_path, "Perc Lite", doc)
    lib.load("band", "Perc Lite")
    assert a.params[2].exp == lib.defaults("band")["band.2.exp"] == 0.95


def test_strip_rows_are_strip_keys_and_applying_one_resets_the_shaper():
    values = {"band.2.atk": 0.5, "band.2.f": 440.0, "band.x.atk": 1, "shape.1.bright": 2,
              "band.0.fn": 7}
    assert A.strip_rows(values) == {2: {"atk": 0.5}, 0: {"fn": 7}}
    a = Analyzer(Analyser())
    a.st[2]["e"] = 0.9
    a.apply_band_strip(2, {"atk": 0.5, "fn": 3.0})
    assert a.params[2].atk == 0.5 and a.params[2].fn == 3 and isinstance(a.params[2].fn, int)
    assert a.params[2].dec == default_band_params().dec and a.st[2] == {}


def test_every_repository_band_preset_applies_with_valid_strips():
    from hyperspace.bands import SHAPERS

    chain = Analyzer(Analyser())
    for name in band_presets.NAMES:
        layout = chain.layout()
        chain.apply_strip(band_presets.doc(name)["values"])
        assert chain.layout() == layout
        for p in chain.params:
            assert isinstance(p.fn, int) and 0 <= p.fn < len(SHAPERS)
            assert isinstance(p.norm, int)
            assert p.atk > 0 and p.dec > 0


def test_a_reference_band_is_known_by_its_name_whatever_its_capitals():
    from hyperspace.bands import default_params

    values = A.stock_values(["sub", "BASS", "Midb", "440 Hz"])
    assert values["band.1.atk"] == default_params()[1].atk
    assert values["band.2.fn"] == default_params()[2].fn
    assert not any(k.startswith("band.3.") for k in values)
