"""Module patches of one param group, and the repository's band presets."""

import json
import shutil
from pathlib import Path

import pytest
from support import band_presets

from hyperspace import headless, loadable, patches
from hyperspace.analyzer import CURVES
from hyperspace.bands import BANDS
from hyperspace.library import PATCHES, LibraryError
from hyperspace.view import shape_of

from ._3 import band, make

ROOT = Path(__file__).resolve().parents[2]
ACID_WASH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash.json"
WIDE = {"schema": patches.SCHEMA, "name": "wide", "group": "transform",
        "values": {"shape.1.scale": 0.7}}


def test_a_module_patch_loads_by_replacing_its_groups_values_layout_first(tmp_path):
    rig = make(tmp_path)
    lib = rig.lib
    band(tmp_path, "Balanced", "Kick & Sizzle")
    (tmp_path / "patches" / "band" / "sparse.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "group": "band", "name": "Sparse",
        "values": {"band.3.atk": 0.9, "band.9.atk": 1.0},
    }))
    lib.load("band", "Kick & Sizzle")
    assert rig.chain.params[0].fn == 12
    missing = lib.load("band", "Sparse")
    assert missing == ["band.9.atk"] and "band.9.atk" in lib.warning
    assert rig.chain.params[3].atk == 0.9
    assert rig.chain.params[0].fn == 1               # Balanced, not Kick & Sizzle
    assert lib.current("band") == "Sparse" and not lib.is_dirty("band")

    # the layout hook runs before the values
    seen = []
    lib.on_layout("band", lambda layout: seen.append((len(layout["bands"]),
                                                      rig.chain.params[0].fn)))
    lib.load("band", "Kick & Sizzle")
    assert seen == [(6, 1)]                           # six bands; values not yet applied

    # a band preset saved from the strip carries its layout: an eight-band preset
    # restores eight bands, names included, onto a six-band analyzer
    other = make(tmp_path / "eight")
    lib, reg, control, chain = other.lib, other.reg, other.control, other.chain
    lib.on_layout("band", control.apply_layout, control.layout_values)
    lib.extra("band", lambda: {"layout": chain.layout()})
    control.add_band()
    control.add_band()
    chain.set_band(6, name="HIGH")
    reg["band.7.atk"].set_value(0.333)
    assert chain.n == 8
    path = lib.save_as("band", "Eight")
    doc = json.loads(path.read_text())
    assert len(doc["layout"]["bands"]) == 8 and doc["layout"]["bands"][6]["name"] == "HIGH"
    assert "band.7.atk" in doc["values"]
    assert lib.overwrite("band") == path             # the save chip takes the same road
    assert len(json.loads(path.read_text())["layout"]["bands"]) == 8

    fresh = make(tmp_path / "eight")                  # a fresh six-band rig, same home
    fresh.lib.on_layout("band", fresh.control.apply_layout, fresh.control.layout_values)
    assert fresh.chain.n == 6
    assert fresh.lib.load("band", "Eight") == []      # nothing missing
    assert fresh.chain.n == 8 and fresh.chain.band_names[6] == "HIGH"
    assert fresh.chain.params[7].atk == chain.params[7].atk
    assert fresh.lib.current("band") == "Eight" and not fresh.lib.is_dirty("band")


def test_a_band_presets_own_layout_wins_over_the_default_presets_values(tmp_path):
    """Balanced is the band group's default; a Balanced saved from the strip
    names each band's centre, Q and curve in its values. Loading another band
    preset lands that preset's layout, not Balanced's centre, Q and curve."""
    rig = make(tmp_path)
    rig.lib.on_layout("band", rig.control.apply_layout, rig.control.layout_values)
    folder = band_presets.seed(tmp_path, "Balanced", "Kick & Sizzle")
    custom = band_presets.doc("Balanced")
    custom["values"].update({"band.1.f": 440.0, "band.1.q": 5.0, "band.1.curve": 1})
    (folder / "balanced.json").write_text(json.dumps(custom))
    rig.lib.load("band", "Balanced")
    assert (rig.chain.spec[1].f, rig.chain.spec[1].curve) == (440.0, 1)

    rig.lib.load("band", "Kick & Sizzle")
    own = band_presets.doc("Kick & Sizzle")["layout"]["bands"]
    assert [(s.f, s.q, CURVES[s.curve].tag) for s in rig.chain.spec] == [
        (pytest.approx(b["f"]), pytest.approx(b["q"]), b["curve"]) for b in own]
    assert not rig.lib.is_dirty("band")


def test_a_band_preset_without_a_layout_takes_the_default_presets_layout_tuning(tmp_path):
    """A preset naming neither a layout nor a band's tuning takes the centre, Q
    and curve the default preset's layout gives that band — what a reset to it
    lands — not the factory tuning."""
    rig = make(tmp_path)
    rig.lib.on_layout("band", rig.control.apply_layout, rig.control.layout_values)
    folder = band_presets.seed(tmp_path, "Balanced")
    custom = band_presets.doc("Balanced")
    custom["layout"]["bands"][1].update({"f": 440.0, "q": 5.0, "curve": CURVES[1].tag})
    (folder / "balanced.json").write_text(json.dumps(custom))
    (folder / "sparse.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "group": "band", "name": "Sparse",
        "values": {"band.0.atk": 0.9}}))
    assert rig.lib.reset("band") == "Balanced"
    assert (rig.chain.spec[1].f, rig.chain.spec[1].q, rig.chain.spec[1].curve) == (440.0, 5.0, 1)

    rig.lib.load("band", "Sparse")
    assert (rig.chain.spec[1].f, rig.chain.spec[1].q, rig.chain.spec[1].curve) == (440.0, 5.0, 1)
    assert rig.chain.params[0].atk == 0.9 and not rig.lib.is_dirty("band")


def test_a_malformed_default_layout_never_stops_a_valid_band_preset_loading(tmp_path):
    """A Balanced whose layout won't read is refused in words; its own values
    still fill in, and another band preset loads whole."""
    rig = make(tmp_path)
    rig.lib.on_layout("band", rig.control.apply_layout, rig.control.layout_values)
    folder = band_presets.seed(tmp_path, "Balanced", "Kick & Sizzle")
    custom = band_presets.doc("Balanced")
    del custom["layout"]["bands"][2]["q"]
    custom["values"]["band.0.atk"] = 0.321
    (folder / "balanced.json").write_text(json.dumps(custom))

    rig.lib.load("band", "Kick & Sizzle")
    own = band_presets.doc("Kick & Sizzle")
    assert [(s.f, s.q) for s in rig.chain.spec] == [
        (pytest.approx(b["f"]), pytest.approx(b["q"])) for b in own["layout"]["bands"]]
    assert rig.chain.params[1].atk == pytest.approx(own["values"]["band.1.atk"])
    assert rig.lib.current("band") == "Kick & Sizzle"
    assert "Balanced" in rig.lib.error and "layout" in rig.lib.error
    assert rig.lib.defaults("band")["band.0.atk"] == 0.321


def test_a_band_preset_whose_layout_wont_read_is_refused_before_anything_lands(tmp_path):
    rig = make(tmp_path)
    rig.lib.on_layout("band", rig.control.apply_layout, rig.control.layout_values)
    folder = band_presets.seed(tmp_path, "Balanced")
    rig.lib.load("band", "Balanced")
    before = rig.chain.layout()
    bad = band_presets.doc("Balanced")
    bad["name"] = "Bad"
    del bad["layout"]["bands"][0]["f"]
    (folder / "bad.json").write_text(json.dumps(bad))
    with pytest.raises(LibraryError, match="layout"):
        rig.lib.load("band", "Bad")
    assert rig.chain.layout() == before and rig.lib.current("band") == "Balanced"


def test_a_module_patch_saves_as_patch_3_with_its_group(tmp_path):
    rig = make(tmp_path)
    lib, reg = rig.lib, rig.reg
    assert lib.current("view") is None and not lib.is_dirty("view")
    reg["shape.1.bright"].set_value(2.0)
    assert lib.is_dirty("view")
    path = lib.save_as("view", "Loud One")
    assert path == tmp_path / "patches" / "view" / "loud-one.json"
    assert lib.current("view") == "Loud One" and not lib.is_dirty("view")
    assert lib.list("view") == ["Loud One"]
    doc = json.loads(path.read_text())
    assert doc["schema"] == patches.SCHEMA
    assert doc["group"] == "view" and doc["values"]["shape.1.bright"] == 2.0
    assert set(doc["values"]) == {p.id for p in reg.group("view") if p.persist}

    reg["shape.1.form"].set(9)
    assert lib.is_dirty("view")
    assert lib.overwrite("view") == path
    assert not lib.is_dirty("view")
    assert json.loads(path.read_text())["values"]["shape.1.form"] == 9

    assert lib.reset("view") is None                 # view has no default preset: fresh
    assert shape_of(rig.view).bright == 1.0 and shape_of(rig.view).form == 3
    assert lib.current("view") is None
    # band resets to Balanced by name (DEFAULT_NAMES) when the library holds one
    reg["band.0.atk"].set(0.7)
    assert lib.reset("band") is None and rig.chain.params[0].atk == 0.25
    band(tmp_path, "Balanced")
    reg["band.0.atk"].set(0.7)
    assert lib.reset("band") == "Balanced"
    assert rig.chain.params[0].atk == 0.25 and lib.current("band") == "Balanced"
    reg["band.0.atk"].set(0.7)
    assert lib.overwrite("band") == tmp_path / "patches" / "band" / "balanced.json"
    assert json.loads((tmp_path / "patches" / "band" / "balanced.json").read_text()
                      )["values"]["band.0.atk"] == 0.7

    # a camera preset lives in its group's folder and loads as a patch of its group
    home = tmp_path / "transform"
    folder = home / PATCHES / "transform"
    folder.mkdir(parents=True)
    (folder / "wide.json").write_text(json.dumps(WIDE))
    app = headless.make_app(home)
    lib, reg = app.lib, app.reg
    assert lib.list("transform") == ["wide"]
    # never among the spawnable patches, and refused by name at GRAPH's door
    assert lib.list(PATCHES) == []
    assert lib.load("transform", "wide") == [] and not lib.warning
    assert reg["shape.1.scale"].value == pytest.approx(0.7)
    assert lib.current("transform") == "wide" and not lib.is_dirty("transform")
    # a save writes the one shape into the group's folder
    reg["shape.1.scale"].set_value(0.9)
    path = lib.save_as("transform", "WIDER")
    assert path == home / PATCHES / "transform" / "wider.json"
    doc = json.loads(path.read_text())
    assert doc["schema"] == patches.SCHEMA and doc["group"] == "transform"
    assert doc["values"]["shape.1.scale"] == pytest.approx(0.9)
    assert set(doc) == {"schema", "name", "group", "values"}
    assert lib.list(PATCHES) == []
    with pytest.raises(LibraryError, match="a patch of the transform group"):
        shutil.copy(path, home / PATCHES / "loud.json")
        lib._sync()
        lib.read_patch("loud")


def test_a_groups_folder_refuses_another_groups_patch_or_a_whole_patch(tmp_path):
    # in a group's folder another group's patch, a canvas patch, a whole loadable patch and an
    # empty or non-text group key are each refused in one line naming the mismatch
    folder = tmp_path / PATCHES / "camera"
    folder.mkdir(parents=True)
    (folder / "other.json").write_text(json.dumps(
        {"schema": patches.SCHEMA, "name": "other", "group": "view",
         "values": {"shape.1.bright": 1.0}}))
    shutil.copy(ACID_WASH, folder / "whole.json")
    (folder / "empty.json").write_text(json.dumps(
        {**WIDE, "name": "empty", "group": ""}))
    (folder / "number.json").write_text(json.dumps(
        {**WIDE, "name": "number", "group": 3}))
    (folder / "show.json").write_text(json.dumps(
        {"schema": loadable.SAVE_SCHEMA, "name": "show", "values": {}}))
    lib = headless.make_app(tmp_path).lib
    for name, words in (("other", "is a patch of the view group, not a patch of the camera group"),
                        ("whole", "is a canvas patch, not a patch of the camera group"),
                        ("show", "is a whole loadable patch, not a patch of the camera group"),
                        ("empty", "group is '': the key names no param group"),
                        ("number", "group is 3: the key names no param group")):
        with pytest.raises(LibraryError, match=words):
            lib.load("camera", name)
    # `check` and `shape_of` read the key the same way: a `group` present but empty or not
    # text names nothing, refused in one line whatever else the file holds
    canvas = patches.forward(json.loads(ACID_WASH.read_text()))
    for bad in ("", None, 3):
        doc = {**canvas, "group": bad}
        assert patches.shape_of(doc) == patches.GROUP_SHAPE
        assert patches.check(doc) == [patches.GROUP_EMPTY_WORDS.format(value=bad)]
        assert not patches.names_group(doc)


def test_a_group_patch_spawns_as_its_values():
    doc = {**WIDE, "values": {"shape.1.scale": 0.7, "shape.1.position.x": 0.1}}
    assert patches.check(doc) == []
    landing = patches.spawn(doc, patches.Host())
    assert landing.replaces == "transform" and landing.values == doc["values"]
    assert landing.conflicts == () and landing.nodes == () and landing.group == {}
    # a group patch holds values only: the canvas, rows and voices are refused in words
    said = patches.check({**doc, "routes": [], "nodes": []})
    assert said == [patches.GROUP_ONLY_WORDS.format(key="nodes", group="transform"),
                    patches.GROUP_ONLY_WORDS.format(key="routes", group="transform")]
    assert patches.read(doc).group == "transform" and patches.read(doc).layout == {}


def test_the_repository_band_presets_are_band_patches_the_library_lists_and_loads(tmp_path):
    """The analyzer's eleven presets are the repository's ``patches/band/``, each a
    patch of the band group in the one patch schema, listed and loaded by the
    library as any band module preset once copied in."""
    names = [json.loads(p.read_text())["name"] for p in band_presets.DIR.glob("*.json")]
    assert len(names) == len(set(names)) == 11
    for p in band_presets.DIR.glob("*.json"):
        doc = json.loads(p.read_text())
        assert doc["schema"] == patches.SCHEMA and doc["group"] == "band", p.name
        assert patches.forward(doc) == doc, p.name
    rig = make(tmp_path)
    band(tmp_path)
    assert rig.lib.list("band") == list(band_presets.NAMES)
    rig.lib.load("band", "Balanced")
    assert rig.lib.current("band") == "Balanced" and not rig.lib.is_dirty("band")
    doc = band_presets.doc("Balanced")
    # the analyzer contract: a layout next to the flat band.{i}.* values
    assert [b["curve"] for b in doc["layout"]["bands"]] == ["rect"] * 6
    assert doc["layout"]["bands"][0]["f"] == pytest.approx((20 * 60) ** 0.5)
    assert doc["layout"]["bands"][0]["q"] == pytest.approx((20 * 60) ** 0.5 / 40)
    assert doc["values"]["band.1.atk"] == 0.015
    # the layout carries the band names, so a load keeps them
    assert [b["name"] for b in doc["layout"]["bands"]] == [b.id for b in BANDS]
