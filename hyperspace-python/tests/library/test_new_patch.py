"""A new patch: build values, no routes, the default desk, the visible scene chain."""

import json
from types import SimpleNamespace

import pytest
from support.loadable import boot, put

from hyperspace import graphview, loadable, routing
from tools.migration import graphmigrate
from tools.migration import oldsection as O

from ._2 import make

RESIZE_OLD = {"nodes": [{"kind": "resize", "instance": 2}],
              "wires": [{"from": "frame", "to": "fx.image"},
                        {"from": "media.a", "to": "resize.2.image"}]}


def _resize_section(section=RESIZE_OLD):
    return graphmigrate.wired_section(graphmigrate.renamed(section), O.read(section))


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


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
    rig.reg["view.bright"].set_value(0.4)
    assert lib.is_dirty(loadable.GROUP)                      # …and the dot lights then


def test_a_new_patch_inherits_nothing_from_the_last_look(rig):
    put(rig.home, "CROP", graph=_resize_section(), values={"resize.2.crop_x": 0.3})
    rig.lib.poll()
    rig.loaded_patch.load("CROP")
    assert "resize.2.crop_x" in rig.reg
    rig.loaded_patch.new()
    assert not [p for p in rig.reg if loadable.is_resize_id(p.id)]
    doc = rig.loaded_patch.document(loadable.UNTITLED_PATCH)
    assert not [k for k in doc["values"] if k.startswith("resize")]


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
