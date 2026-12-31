"""Listening tags in files: a load replaces every tag and matches it against
this Mac's inputs, a save writes the tags and never what they matched, a group
carries its members' own, and the named inputs are the meta controller's."""

from __future__ import annotations

import json

import pytest
from support.black_is_clear import _section
from support.loadable import put
from support.undo import boot, settle

from hyperspace import graph as G
from hyperspace import metastore, patches, undo
from hyperspace.deck import Deck
from hyperspace.library import LOADABLE
from hyperspace.listening import Tag
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.patches import Host, read, spawn

BRIGHT, SPREAD = "shape.1.bright", "shape.1.position.x"
BASS = "lane@analyzer:1"


def _tag(param, to, **kw):
    return Tag(param, to, **kw).to_json()


@pytest.fixture()
def rig(tmp_path):
    home = tmp_path / "home"
    put(home, "Loud", listens=[_tag(BRIGHT, "audio:bass", depth=0.2, motion=DEFAULT_ROUTE_FEEL),
                               _tag(SPREAD, "audio", depth=0.1)])
    put(home, "Quiet")
    r = boot(home)
    undo.install(r.undo)
    settle(r)
    yield r
    undo.install(None)


def _heard(table):
    return [(b.source, b.target, b.value) for b in table.heard()]


def test_a_load_replaces_the_tags_and_matches_them_here(rig):
    assert rig.lib.load(LOADABLE, "Loud") == []
    assert _heard(rig.table) == [(BASS, BRIGHT, 0.2), (BASS, SPREAD, 0.1)]
    rig.lib.load(LOADABLE, "Quiet")
    assert rig.table.tags == () and _heard(rig.table) == []


def test_a_load_matches_the_analyzer_there_now(rig):
    from types import SimpleNamespace as NS
    rig.lib.load(LOADABLE, "Loud")
    mic = NS(id="mic", chain=NS(spec=[NS(f=100.0), NS(f=1000.0)]))
    rig.table.meta_table.inputs.controls = lambda: mic
    assert _heard(rig.table)[0][0] == BASS
    rig.lib.load(LOADABLE, "Loud")
    assert _heard(rig.table)[0][0] == "lane@mic:0"


def test_a_pointed_input_holds_across_loads(rig):
    rig.table.meta_table.inputs.point("bass", "hand:right.y")
    for name in ("Loud", "Quiet", "Loud"):
        rig.lib.load(LOADABLE, name)
    assert _heard(rig.table)[0][0] == "hand:right.y"


def test_undoing_a_load_brings_the_tags_back(rig):
    rig.lib.load(LOADABLE, "Loud")
    settle(rig)
    held = rig.table.tags
    rig.lib.load(LOADABLE, "Quiet")
    settle(rig)
    assert rig.undo.undo() and rig.table.tags == held
    assert rig.undo.redo() and rig.table.tags == ()


def _retune(rig):
    """Bass is now nearest another band than the one the tags on it matched."""
    chain = rig.audio.controls().chain
    chain.set_band(1, f=5000.0)
    chain.set_band(0, f=90.0)


@pytest.mark.parametrize("then", ["Quiet", "Loud"])
def test_undoing_a_load_brings_back_what_the_tags_had_matched(rig, then):
    rig.lib.load(LOADABLE, "Loud")
    settle(rig)
    _retune(rig)
    settle(rig)
    assert _heard(rig.table)[0][0] == BASS
    rig.lib.load(LOADABLE, then)
    after = _heard(rig.table)
    settle(rig)
    assert rig.undo.undo() and _heard(rig.table)[0][0] == BASS
    assert rig.undo.redo() and _heard(rig.table) == after
    assert then == "Quiet" or after[0][0] == "lane@analyzer:0"


def test_a_rematch_before_a_load_is_what_its_undo_brings_back(rig):
    rig.lib.load(LOADABLE, "Loud")
    settle(rig)
    _retune(rig)
    rig.table.rematch()
    settle(rig)
    rig.lib.load(LOADABLE, "Quiet")
    settle(rig)
    assert rig.undo.undo() and _heard(rig.table)[0][0] == "lane@analyzer:0"


def test_undoing_a_node_mode_edit_leaves_a_rematch_since_it(rig):
    rig.lib.load(LOADABLE, "Loud")
    settle(rig)
    undo.push_on(rig.reg, "an edit of what the patch says", load=True)
    rig.table.set_tags(rig.table.tags[:1])
    settle(rig)
    _retune(rig)
    rig.table.rematch()
    settle(rig)
    assert rig.undo.undo() and len(rig.table.tags) == 2
    assert _heard(rig.table)[0][0] == "lane@analyzer:0"


def test_a_save_writes_the_tags_not_the_matches_and_no_key_without_any(rig):
    rig.lib.load(LOADABLE, "Loud")
    doc = rig.lib.loaded_patch.document("Loud")
    assert [t["param"] for t in doc["listens"]] == [BRIGHT, SPREAD]
    assert doc["routes"] == [] and BASS not in json.dumps(doc["listens"])
    rig.lib.load(LOADABLE, "Quiet")
    assert "listens" not in rig.lib.loaded_patch.document("Loud")


def test_a_tag_moves_the_dirty_dot_and_a_rematch_does_not(rig):
    rig.lib.load(LOADABLE, "Loud")
    clean = rig.lib.loaded_patch.signature()
    rig.table.meta_table.inputs.point("bass", "hand:right.y")
    rig.table.rematch()
    assert rig.lib.loaded_patch.signature() == clean
    rig.table.set_tags(rig.table.tags[:1])
    assert rig.lib.loaded_patch.signature() != clean


def test_a_load_says_what_it_leaves_out_and_keeps_a_tag_on_a_param_this_build_lacks(rig):
    put(rig.home, "Odd", listens=[_tag("output.dim", "audio"), {"param": BRIGHT, "to": "smell"},
                                  _tag("gone.1.y", "tempo")])
    rig.lib.load(LOADABLE, "Odd")
    notes = rig.loaded_patch.notes
    assert sum("listening tag" in n for n in notes) == 2
    assert [t.param for t in rig.table.tags] == ["gone.1.y"]


def test_a_second_deck_reads_the_same_list_and_its_load_moves_nothing_on_the_first(rig):
    from types import SimpleNamespace as NS
    rig.lib.load(LOADABLE, "Loud")
    two = Deck.beside(rig.deck)
    assert two.table.meta_table.inputs is rig.lib.meta_state.inputs
    was = _heard(rig.table)
    mic = NS(id="mic", chain=NS(spec=[NS(f=100.0)]))
    rig.table.meta_table.inputs.controls = lambda: mic
    two.table.set_tags(rig.table.tags)
    two.table.rematch()
    assert _heard(two.table)[0][0] == "lane@mic:0" and _heard(rig.table) == was


def test_the_pointed_inputs_come_back_at_the_next_launch(rig):
    rig.lib.meta_state.inputs.point("air", "hand:left.y")
    rig.lib.close_meta()
    assert metastore.read(rig.home)["inputs"] == {"air": "hand:left.y"}
    assert boot(rig.home).table.meta_table.inputs.pointed == {"air": "hand:left.y"}


# ---- groups ----

def _lifted(table):
    spec = G.read_graph(_section(nodes=[{"kind": "effect", "file": "acid"}]))
    got, refused = patches.lift(spec, table, {}, {}, ["render:acid.1"])
    assert refused == []
    return spec, {**got, "name": "x"}


def test_a_group_carries_its_members_tags_renamed_and_no_others():
    from hyperspace.routing import Bindings
    table = Bindings()
    table.set_tags([Tag(BRIGHT, "audio"), Tag("acid.1.bend", "audio:air", depth=0.4)])
    spec, doc = _lifted(table)
    assert doc["listens"] == [Tag("acid.1.bend", "audio:air", depth=0.4).to_json()]
    assert patches.check(doc) == []
    landing = spawn(doc, Host.of(spec, table))
    (t,) = landing.listens
    assert t == Tag("acid.2.bend", "audio:air", depth=0.4)
    table.set_tags([])
    assert "listens" not in _lifted(table)[1]


@pytest.mark.parametrize("bad", [[Tag(BRIGHT, "audio").to_json()], [{"param": "acid.1.bend"}], {}])
def test_a_group_file_with_a_bad_tag_is_refused(bad):
    from hyperspace.routing import Bindings
    _spec, doc = _lifted(Bindings())
    assert patches.check({**doc, "listens": bad})
    assert read({**doc, "listens": []}).listens == ()
