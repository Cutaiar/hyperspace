"""A new patch: build values, no routes, the default desk, the visible scene chain."""

import json
from types import SimpleNamespace

import frame_runs
import pytest
from support.loadable import boot, put
from support.undo import boot as boot_deck

from hyperspace import graphview, lfo, loadable, routing

from ._2 import make

RESIZE_2 = {"kind": "resize", "instance": 2}


def _resize_section():
    """The factory frame, as saved, with channel a into `resize.2`, which
    nothing reads."""
    return frame_runs.as_saved(frame_runs.over(frame_runs.section(),
                                               ("channel.a", "resize.2.image"), nodes=[RESIZE_2]))


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


@pytest.fixture()
def deck(tmp_path):
    """A deck as `app.main` builds it, its banks stepped by its router."""
    return boot_deck(tmp_path)


def test_a_new_patch_is_build_values_no_routes_and_the_visible_scene_chain(tmp_path):
    """A group registered after attach has a default too: its fresh values are adopted
    the first time anyone asks about it."""
    rig = make(tmp_path)
    lib, reg = rig.lib, rig.reg
    late = SimpleNamespace(alpha=1.0)
    reg.continuous("late.alpha", "Alpha", lambda: late.alpha,
                   lambda v: setattr(late, "alpha", v), lo=0.0, hi=1.0, group="late")
    assert not lib.is_dirty("late")
    reg["late.alpha"].set_value(0.25)
    assert lib.is_dirty("late")
    assert lib.reset("late") is None and late.alpha == 1.0 and not lib.is_dirty("late")
    reg["late.alpha"].set_value(0.5)
    lib.install.new()                                  # a fresh project: fresh values everywhere
    assert late.alpha == 1.0


def test_the_default_patch_is_a_new_patch_named_hypercube_with_no_undo_step(rig):
    """What a launch with no startup patch comes up on: the fresh look, the
    scene chain wired, under a name of its own — and no step to undo."""
    lib, lp = rig.lib, rig.loaded_patch
    said = lp.default()
    assert said == [loadable.DEFAULT_SAID] and lib.status == loadable.DEFAULT_SAID
    assert lp.current == loadable.DEFAULT_PATCH == "hypercube"
    assert lp.unsaved and not lib.is_dirty(loadable.GROUP)   # clean until a knob moves
    assert [(w.src, w.dst) for w in lp.graph.wiring.wires] == list(graphview.SCENE_CHAIN)
    assert lp.layout == {}                                   # GRAPH opens as a tidy leaves it
    doc = lp.document(loadable.DEFAULT_PATCH)
    fresh = dict(doc, name=loadable.UNTITLED_PATCH)
    lp.new()                                                 # the same look, its chain placed
    laid = lp.document(loadable.UNTITLED_PATCH)
    assert lp.layout and dict(laid, **{loadable.LAYOUT_KEY: {}}) == dict(fresh, **{
        loadable.LAYOUT_KEY: {}})
    lp.default()
    rig.reg["shape.1.bright"].set_value(0.4)
    assert lib.is_dirty(loadable.GROUP)                      # …and the dot lights then


def test_a_new_patch_inherits_nothing_from_the_last_look(rig):
    put(rig.home, "CROP", graph=_resize_section(), values={"resize.2.crop_x": 0.3})
    rig.lib.poll()
    rig.loaded_patch.load("CROP")
    assert "resize.2.crop_x" in rig.reg
    rig.loaded_patch.new()
    held = {p.id.partition(".")[0] for p in rig.reg if loadable.is_node_param(p.id)}
    assert held == {"camera"}                          # the camera the new patch's scene is seen through
    doc = rig.loaded_patch.document(loadable.UNTITLED_PATCH)
    assert not [k for k in doc["values"] if k.startswith("resize")]


def test_a_new_patch_holds_its_camera_as_a_node_wired_into_its_scene(rig):
    lp = rig.loaded_patch
    lp.new()
    doc = lp.document(loadable.UNTITLED_PATCH)
    assert {"kind": "camera"} in doc[loadable.GRAPH_KEY]["nodes"]
    assert ("camera.1", "scene.camera") in [(w.src, w.dst) for w in lp.graph.wiring.wires]
    assert "camera.1.fov" in rig.reg


def test_no_desk_key_is_the_default_layer_and_an_empty_desk_is_dark(rig):
    table = rig.router.table
    put(rig.home, "EMPTY", desk=[])
    rig.loaded_patch.load("EMPTY")
    assert table.desk() == []
    path = put(rig.home, "BARE")
    doc = json.loads(path.read_text())
    del doc["desk"], doc["macros"]
    path.write_text(json.dumps(doc))
    rig.loaded_patch.load("BARE")
    fresh = [b for b in routing.factory_desk() if b.layer == "preset"]
    assert [b.to_json() for b in table.desk()] == [b.to_json() for b in fresh]
    assert loadable.desk_json(table.desk()) == loadable.desk_json(loadable.fresh_desk())
    assert rig.loaded_patch.document("BARE")["desk"] == loadable.desk_json(fresh)


def test_a_new_patch_has_no_lfos_and_saves_it(deck):
    """An LFO is added to a patch as a node; a new patch, and the default
    one a launch comes up on, start with none and write `"lfos": []`."""
    lp = deck.loaded_patch
    for land in (lp.new, lp.default):
        deck.lfos.set([1, 2, 3, 4])
        land()
        assert deck.lfos.ids() == [] and not [p for p in deck.reg if p.id.startswith("lfo.1.")]
        assert "lfo." not in deck.lib.warning              # no knob of a voice left behind
    doc = lp.document(loadable.DEFAULT_PATCH)
    assert doc["lfos"] == [] and not [k for k in doc["values"] if k.startswith("lfo.")]
    assert "lfo.trigger" in deck.reg                      # the clock's downbeat stays
    deck.lfos.set([1, 2])
    lp.load_doc(doc)
    assert deck.lfos.ids() == []


def test_an_lfo_edited_before_a_load_comes_back_fresh_where_the_file_says_nothing(tmp_path):
    """A deck that starts with no LFO, as the app's does: LFO 1 added and edited, then a
    file that keeps that LFO but sets none of its knobs lands it at a fresh LFO's values,
    not at the edits."""
    deck = boot_deck(tmp_path, lfos=lfo.LFOs(n=0, seed=1))
    deck.lfos.add(1)
    reg = deck.reg
    fresh = {k: reg[k].value for k in ("lfo.1.shape", "lfo.1.depth")}
    reg["lfo.1.shape"].set(fresh["lfo.1.shape"] + 1)
    reg["lfo.1.depth"].set(fresh["lfo.1.depth"] * 0.5)
    reg.apply()
    put(deck.home, "OLD", values={"lfo.2.depth": 0.25})
    deck.lib.poll()
    deck.loaded_patch.load("OLD")
    assert deck.lfos.ids() == [1, 2, 3, 4]
    assert {k: reg[k].value for k in fresh} == pytest.approx(fresh)


def test_an_old_file_without_lfos_keeps_its_four_lfos(deck):
    """A patch saved when every patch was born with LFO 1–4 holds no "lfos"
    key: opened after a new patch, its four come back with its knobs and
    its routes on them live."""
    deck.loaded_patch.new()
    assert deck.lfos.ids() == []
    put(deck.home, "OLD", values={"lfo.2.depth": 0.25, "lfo.2.sync": 3},
        routes=[{"source": "lfo:1", "target": "shape.1.bright", "op": "push", "value": 0.3}])
    deck.lib.poll()
    deck.loaded_patch.load("OLD")
    assert deck.lfos.ids() == [1, 2, 3, 4]
    assert deck.reg["lfo.2.depth"].value == pytest.approx(0.25) and deck.reg["lfo.2.sync"].value == 3
    assert [b.source for b in deck.router.table.routes_to("shape.1.bright")] == ["lfo:1"]
    assert "lfos" not in deck.loaded_patch.document("OLD")     # and saved again, still none


def test_a_new_patchs_scene_names_what_it_draws_its_camera_and_where_it_goes(rig):
    lp = rig.loaded_patch
    lp.new()
    assert graphview.scene_links(lp.graph.spec, "scene") == (
        ["shape.1"], ["camera.1"], ["output.all"])
    assert graphview.scene_links(None, "scene") == ([], [], [])
