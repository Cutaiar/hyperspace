"""Module patches of one param group, and the repository's band presets."""

import json
import shutil
from pathlib import Path

import pytest
from support import band_presets

from hyperspace import headless, loadable, patches
from hyperspace.analyzer import CURVES, stock_values
from hyperspace.bands import BANDS
from hyperspace.library import PATCHES, LibraryError
from hyperspace.view import shape_of

from ._3 import band, make

ROOT = Path(__file__).resolve().parents[2]
ACID_WASH = ROOT / "tests" / "fixtures" / "patches" / "acid-wash.json"
WIDE = {"schema": patches.SCHEMA, "name": "wide", "group": "transform",
        "values": {"shape.1.scale": 0.7}}


def test_a_band_preset_lands_its_layout_then_its_values_on_the_analyzer(tmp_path):
    rig = make(tmp_path, analyzer=True)
    control, chain = rig.control, rig.chain
    band(tmp_path, "Balanced", "Kick & Sizzle")
    (tmp_path / "patches" / "band" / "sparse.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "group": "band", "name": "Sparse",
        "values": {"band.3.atk": 0.9, "band.9.atk": 1.0},
    }))
    assert control.preset_names() == ["Balanced", "Kick & Sizzle", "Sparse"]
    assert control.load_preset("Kick & Sizzle")
    assert chain.params[0].fn == 12
    assert rig.reg["band.analyzer.0.fn"].value == 12
    # a preset lands whole: what it does not name takes the band's fresh value,
    # and a band the analyzer lacks is no param
    assert control.load_preset("Sparse")
    assert chain.params[3].atk == 0.9
    assert chain.params[0].fn == stock_values(chain.band_names)["band.0.fn"] != 12
    assert "band.analyzer.9.atk" not in rig.reg
    assert control.on_preset() == "Sparse"
    # a value changed off the preset as it landed is a move off it
    assert control.load_preset("Kick & Sizzle") and not control.moved("analyzer", rig.lst.owner)
    rig.reg["band.analyzer.3.atk"].set(0.5)
    assert control.moved("analyzer", rig.lst.owner)

    # a band preset saved from an analyzer carries its layout: an eight-band preset
    # restores eight bands, names included, onto a six-band analyzer, the layout
    # first, so the values of the bands it adds land too
    other = make(tmp_path / "eight", analyzer=True)
    reg, control, chain = other.reg, other.control, other.chain
    control.add_band()
    control.add_band()
    chain.set_band(6, name="HIGH")
    reg["band.analyzer.7.atk"].set_value(0.333)
    assert chain.n == 8
    path = control.save_preset("Eight")
    doc = json.loads(path.read_text())
    assert doc["group"] == "band"
    assert len(doc["layout"]["bands"]) == 8 and doc["layout"]["bands"][6]["name"] == "HIGH"
    assert "band.7.atk" in doc["values"] and not any("analyzer" in k for k in doc["values"])
    assert control.on_preset() == "Eight" and not control.moved("analyzer", other.lst.owner)
    assert control.save_preset("Eight") == path      # saving again writes the same file

    fresh = make(tmp_path / "eight", analyzer=True)                  # a fresh six-band rig, same home
    assert fresh.chain.n == 6
    assert fresh.control.load_preset("Eight")
    assert fresh.chain.n == 8 and fresh.chain.band_names[6] == "HIGH"
    assert fresh.chain.params[7].atk == chain.params[7].atk
    assert fresh.control.on_preset() == "Eight"
    assert not fresh.control.moved("analyzer", fresh.lst.owner)


def test_a_band_presets_own_layout_replaces_the_one_before(tmp_path):
    """A band preset whose values name each band's centre, Q and curve lands
    them; loading another band preset lands that preset's layout, not the
    earlier preset's centre, Q and curve."""
    rig = make(tmp_path, analyzer=True)
    folder = band_presets.seed(tmp_path, "Balanced", "Kick & Sizzle")
    custom = band_presets.doc("Balanced")
    custom["values"].update({"band.1.f": 440.0, "band.1.q": 5.0, "band.1.curve": 1})
    (folder / "balanced.json").write_text(json.dumps(custom))
    assert rig.control.load_preset("Balanced")
    assert (rig.chain.spec[1].f, rig.chain.spec[1].curve) == (440.0, 1)

    assert rig.control.load_preset("Kick & Sizzle")
    own = band_presets.doc("Kick & Sizzle")["layout"]["bands"]
    assert [(s.f, s.q, CURVES[s.curve].tag) for s in rig.chain.spec] == [
        (pytest.approx(b["f"]), pytest.approx(b["q"]), b["curve"]) for b in own]


def test_a_band_preset_without_a_layout_keeps_the_analyzers_layout(tmp_path):
    """A preset naming neither a layout nor a band's tuning leaves each band's
    centre, Q and curve as the analyzer has them and lands its values."""
    rig = make(tmp_path, analyzer=True)
    folder = band_presets.seed(tmp_path, "Balanced")
    custom = band_presets.doc("Balanced")
    custom["layout"]["bands"][1].update({"f": 440.0, "q": 5.0, "curve": CURVES[1].tag})
    (folder / "balanced.json").write_text(json.dumps(custom))
    (folder / "sparse.json").write_text(json.dumps({
        "schema": patches.SCHEMA, "group": "band", "name": "Sparse",
        "values": {"band.0.atk": 0.9}}))
    assert rig.control.load_preset("Balanced")
    assert (rig.chain.spec[1].f, rig.chain.spec[1].q, rig.chain.spec[1].curve) == (440.0, 5.0, 1)

    assert rig.control.load_preset("Sparse")
    assert (rig.chain.spec[1].f, rig.chain.spec[1].q, rig.chain.spec[1].curve) == (440.0, 5.0, 1)
    assert rig.chain.params[0].atk == 0.9


def test_a_malformed_band_preset_never_stops_another_loading(tmp_path):
    """A Balanced whose layout won't read leaves the other band presets loadable whole."""
    rig = make(tmp_path, analyzer=True)
    folder = band_presets.seed(tmp_path, "Balanced", "Kick & Sizzle")
    custom = band_presets.doc("Balanced")
    del custom["layout"]["bands"][2]["q"]
    (folder / "balanced.json").write_text(json.dumps(custom))

    assert rig.control.load_preset("Kick & Sizzle")
    own = band_presets.doc("Kick & Sizzle")
    assert [(s.f, s.q) for s in rig.chain.spec] == [
        (pytest.approx(b["f"]), pytest.approx(b["q"])) for b in own["layout"]["bands"]]
    assert rig.chain.params[1].atk == pytest.approx(own["values"]["band.1.atk"])
    assert rig.control.on_preset() == "Kick & Sizzle"


def test_a_band_preset_whose_layout_wont_read_is_refused_before_anything_lands(tmp_path):
    rig = make(tmp_path, analyzer=True)
    folder = band_presets.seed(tmp_path, "Balanced")
    assert rig.control.load_preset("Balanced")
    before = rig.chain.layout()
    values = rig.reg.snapshot()
    bad = band_presets.doc("Balanced")
    bad["name"] = "Bad"
    del bad["layout"]["bands"][0]["f"]
    bad["values"]["band.0.atk"] = 0.123
    (folder / "bad.json").write_text(json.dumps(bad))
    assert not rig.control.load_preset("Bad")
    assert "layout" in rig.lib.warning
    assert rig.chain.layout() == before and rig.reg.snapshot() == values
    assert rig.control.on_preset() == "Balanced"


def test_a_module_patch_saves_as_patch_3_with_its_group(tmp_path):
    rig = make(tmp_path, analyzer=True)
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
    # an analyzer's band resets to its own strip with no preset landed, to what the
    # preset landed once one has, and a save over the preset writes its values
    control = rig.control
    reg["band.analyzer.0.atk"].set(0.7)
    control.reset_band(0)
    assert rig.chain.params[0].atk == 0.25
    band(tmp_path, "Balanced")
    assert control.load_preset("Balanced")
    reg["band.analyzer.0.atk"].set(0.7)
    control.reset_band(0)
    assert rig.chain.params[0].atk == 0.25 and control.on_preset() == "Balanced"
    reg["band.analyzer.0.atk"].set(0.7)
    assert control.save_preset("Balanced") == tmp_path / "patches" / "band" / "balanced.json"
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
    # `check` and `reading_of` read the key the same way: a `group` present but empty or not
    # text names nothing, refused in one line whatever else the file holds
    canvas = patches.forward(json.loads(ACID_WASH.read_text()))
    for bad in ("", None, 3):
        doc = {**canvas, "group": bad}
        assert patches.reading_of(doc) == patches.GROUP_READING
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
    patch of the band group in the one patch schema, listed by the library and
    loaded onto an analyzer once copied in."""
    names = [json.loads(p.read_text())["name"] for p in band_presets.DIR.glob("*.json")]
    assert len(names) == len(set(names)) == 11
    for p in band_presets.DIR.glob("*.json"):
        doc = json.loads(p.read_text())
        assert doc["schema"] == patches.SCHEMA and doc["group"] == "band", p.name
        assert patches.forward(doc) == doc, p.name
    rig = make(tmp_path, analyzer=True)
    band(tmp_path)
    assert rig.lib.list("band") == list(band_presets.NAMES)
    assert rig.control.preset_names() == list(band_presets.NAMES)
    assert rig.control.load_preset("Balanced")
    assert rig.control.on_preset() == "Balanced"
    assert not rig.control.moved("analyzer", rig.lst.owner)
    doc = band_presets.doc("Balanced")
    assert rig.chain.params[1].atk == doc["values"]["band.1.atk"]
    # the analyzer contract: a layout next to the flat band.{i}.* values
    assert [b["curve"] for b in doc["layout"]["bands"]] == ["rect"] * 6
    assert doc["layout"]["bands"][0]["f"] == pytest.approx((20 * 60) ** 0.5)
    assert doc["layout"]["bands"][0]["q"] == pytest.approx((20 * 60) ** 0.5 / 40)
    assert doc["values"]["band.1.atk"] == 0.015
    # the layout carries the band names, so a load keeps them
    assert [b["name"] for b in doc["layout"]["bands"]] == [b.id for b in BANDS]
