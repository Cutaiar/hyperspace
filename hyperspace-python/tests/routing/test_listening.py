"""Listening tags: what each gets is a fixed rule over this Mac's named inputs;
a match runs as a route would, under any route a person made, and moves only
on a load or when asked."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import pytest
from support.undo import boot, frames, settle

from hyperspace import devices, listening, modspec, routing_sources, tempo, undo, writes
from hyperspace.bands import BANDS
from hyperspace.listening import Inputs, Tag, deal, fill, match, read, with_tag, without
from hyperspace.motion import DEFAULT_ROUTE_FEEL
from hyperspace.routing import Binding
from hyperspace.surface.listens import pointable

BRIGHT, KALEIDO = "shape.1.bright", "shape.1.size"
SPREAD = "shape.1.position.x"


def _analyzer(ident="analyzer", centres=(40.0, 90.0, 300.0, 1000.0, 4000.0, 12000.0)):
    return NS(id=ident, chain=NS(spec=[NS(f=f) for f in centres]))


# ---- the rule ----

def test_a_named_tag_gets_its_input_and_the_any_tags_are_dealt_in_a_fixed_order():
    tags = [Tag("a", "audio"), Tag("b", "audio:air"), Tag("c", "audio"), Tag("d", "tempo"),
            Tag("e", "tempo"), Tag("f", "tempo")]
    assert deal(tags) == {"a": "bass", "b": "air", "c": "mid", "d": "beat", "e": "bar", "f": "beat"}


def test_the_same_tags_and_inputs_make_the_same_matches():
    tags = [Tag(f"p{i}", "audio") for i in range(9)]
    sources = fill(_analyzer())
    assert match(tags, sources) == match(list(tags), dict(sources))


def test_retagging_a_param_keeps_its_place_in_the_deal():
    tags = with_tag((Tag("a", "audio"), Tag("b", "audio")), Tag("a", "audio", depth=0.5))
    assert [t.param for t in tags] == ["a", "b"] and tags[0].depth == 0.5
    assert without(tags, "a") == (Tag("b", "audio"),)


def test_an_input_fills_itself_with_the_band_nearest_its_centre():
    got = fill(_analyzer("mic", (100.0, 1000.0, 9000.0)))
    assert got["bass"] == "lane@mic:0" and got["mid"] == "lane@mic:1" and got["air"] == "lane@mic:2"


def test_the_stock_bands_fill_the_six_inputs_one_each():
    got = fill(_analyzer("x", [(b.lo * b.hi) ** 0.5 for b in BANDS]))
    audio = [got[i.id] for i in listening.INPUTS if i.kind == listening.AUDIO]
    assert len(set(audio)) == len(audio)


def test_with_no_analyzer_only_the_tempo_inputs_have_a_source():
    assert fill(None) == {"beat": "tempo.clock:beat", "bar": "tempo.clock:bar"}
    (m,) = match([Tag("a", "audio:bass")], fill(None))
    assert m.source is None


def test_the_file_reads_back_what_it_wrote_and_says_what_it_left_out():
    tags = (Tag("a", "audio:bass", depth=0.2, motion=DEFAULT_ROUTE_FEEL), Tag("b", "tempo", "position"))
    assert read([t.to_json() for t in tags]) == (tags, [])
    got, notes = read([{"param": "a", "to": "audio"}, {"param": "a", "to": "tempo"},
                       {"param": "b", "to": "smell"}, "x", {"param": "c", "to": "tempo", "motion": 3}])
    assert [t.param for t in got][:1] == ["a"] and len(got) + len(notes) == 5
    assert read("x")[0] == () and read(None) == ((), [])


def test_the_list_keeps_only_inputs_it_knows_and_an_unpointed_one_fills_itself_again():
    it = Inputs(lambda: _analyzer())
    it.put({"bass": "lane@mic:3", "smell": "lane:1", "mid": 4, "air": "nothing"})
    assert it.pointed == {"bass": "lane@mic:3"}
    held = it.pointed
    it.point("bass", None)
    assert it.pointed == {} and held == {"bass": "lane@mic:3"}


# ---- an input at an analyzer by name ----

def _named(ident, label, **kw):
    a = _analyzer(ident, **kw)
    a.label = label
    return a


def test_a_tag_that_names_an_analyzer_gets_its_band_and_else_the_inputs_own():
    kick = _named("k", "Kick")
    it = Inputs(lambda: _analyzer(), lambda: [_named("analyzer", "Mix"), kick])
    tags = (Tag("a", "audio:bass@kick"), Tag("b", "audio:bass@Snare"), Tag("c", "audio:bass"))
    got = match(tags, {**it.fill(), **it.fill_named(tags)})
    assert [m.source for m in got] == ["lane@k:1", "lane@analyzer:1", "lane@analyzer:1"]
    assert listening.words("audio:bass@Kick") == "audio: bass · Kick"


@pytest.mark.parametrize("to", ["audio@Kick", "audio:bass@", "audio:smell@Kick", "tempo:beat@Kick", 3])
def test_only_a_named_audio_input_can_name_an_analyzer(to):
    assert not listening.known(to)


def test_a_named_analyzer_is_settled_as_the_tag_is_made_and_a_late_one_waits_for_a_rematch(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    r.table.input_sources()
    kick = r.audio.add_analyzer("zkick", "audio")
    kick.name = "Kick"
    r.table.set_tags([Tag(BRIGHT, "audio:bass@Kick"), Tag(KALEIDO, "audio:bass@Hats")])
    main = r.audio.controls().id
    assert [m.source for m in r.table.matches()] == ["lane@zkick:1", f"lane@{main}:1"]
    r.audio.add_analyzer("zz", "audio").name = "Hats"
    assert [m.source for m in r.table.matches()] == ["lane@zkick:1", f"lane@{main}:1"]
    r.table.rematch()
    assert [m.source for m in r.table.matches()] == ["lane@zkick:1", "lane@zz:1"]


# ---- the clock's lanes ----

def test_the_clock_scheme_has_one_spelling_and_no_device_role_may_take_it():
    assert devices.CLOCK_SCHEME == routing_sources.CLOCK_SCHEME == modspec.CLOCK_SCHEME
    assert modspec.CLOCK_SCHEME in devices.NO_DEVICE_SCHEMES


def test_a_pulse_is_whole_on_the_beat_and_gone_before_the_next():
    assert tempo.pulse(0.0) == 1.0
    falling = [tempo.pulse(i / 10) for i in range(10)]
    assert falling == sorted(falling, reverse=True) and falling[-1] < 0.02


# ---- on a deck ----

@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    settle(r)
    yield r
    undo.install(None)


def _heard(r):
    return [(b.source, b.target) for b in r.table.heard()]


def test_a_tag_drives_its_param_as_the_same_route_would(rig):
    p = rig.reg[BRIGHT]
    rig.table.set_tags([Tag(BRIGHT, "tempo:beat", depth=0.3)])
    rig.clock.publish(rig.router.sources)
    frames(rig, 1)
    tagged = p.value
    assert tagged != pytest.approx(p.base)
    source = rig.table.heard()[0].source
    rig.table.set_tags([])
    rig.table.add(Binding(source, BRIGHT, "push", 0.3))
    before = rig.t
    rig.t -= 1 / 60                        # the same moment of the clock
    frames(rig, 1)
    assert rig.t == before and p.value == pytest.approx(tagged)


def test_a_tag_and_a_pointed_input_say_they_were_written(rig):
    was = writes.serial()
    rig.table.set_tags([Tag(BRIGHT, "audio")])
    tagged = writes.serial()
    rig.table.meta_table.inputs.point("bass", "hand:right.y")
    assert was < tagged < writes.serial()


@pytest.mark.parametrize("source, may", [("lane@horn:1", True), ("tone@horn:pitch", True),
                                         ("tempo.clock:beat", True), ("mod:1", False), ("lfo:1", False)])
def test_a_named_input_reads_any_source_but_a_patchs_own(source, may):
    assert pointable(source) is may


def test_a_tag_saves_no_route_and_no_row(rig):
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    assert _heard(rig) == [("lane@analyzer:1", BRIGHT)]
    assert rig.table.routes() == [] and rig.table.owner(BRIGHT) is None
    assert rig.router.performer_of(BRIGHT) is rig.table.heard()[0]


@pytest.mark.parametrize("enabled", [True, False])
def test_a_route_a_person_made_holds_the_param_awake_or_asleep(rig, enabled):
    rig.table.set_tags([Tag(BRIGHT, "audio"), Tag(KALEIDO, "audio")])
    first = _heard(rig)
    b = Binding("lfo:1", BRIGHT, "push", 0.1, enabled=enabled)
    rig.table.add(b)
    assert _heard(rig) == first[1:]          # …and the other tag's match has not moved
    rig.table.remove(b)
    assert _heard(rig) == first


def test_a_tag_never_lands_on_a_meta_param(rig):
    notes = rig.table.set_tags([Tag("output.dim", "audio"), Tag(BRIGHT, "audio")])
    assert [t.param for t in rig.table.tags] == [BRIGHT]
    assert len(notes) == 1 and "output.dim" in notes[0]


def test_a_depth_dragged_keeps_the_row_and_so_its_follower(rig):
    rig.table.set_tags([Tag(BRIGHT, "audio:bass", depth=0.1)])
    (b,) = rig.table.heard()
    rig.table.set_tags([Tag(BRIGHT, "audio:bass", depth=0.4)])
    assert rig.table.heard()[0] is b and b.value == 0.4
    rig.table.set_tags([Tag(BRIGHT, "audio:air", depth=0.4)])
    assert rig.table.heard()[0] is not b


def test_the_rows_hold_still_between_frames(rig):
    rig.table.set_tags([Tag(BRIGHT, "audio"), Tag(KALEIDO, "tempo")])
    frames(rig, 1)
    key, rows = rig.router._modgraph_key(), rig.table.heard()
    frames(rig, 3)
    assert rig.router._modgraph_key() == key
    assert all(a is b for a, b in zip(rows, rig.table.heard(), strict=True))


def test_an_analyzer_that_drops_out_moves_no_match_until_asked(rig):
    inputs = rig.table.meta_table.inputs
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    was = _heard(rig)
    for now in (None, _analyzer("other")):
        inputs.controls = lambda now=now: now
        frames(rig, 2)
        assert _heard(rig) == was
    rig.table.rematch()
    assert _heard(rig) == [("lane@other:1", BRIGHT)]


def _bass_f(rig):
    """The centre of the band Brightness follows, read as the router reads it."""
    lane = rig.table.heard()[0].source
    return rig.audio.controls().chain.spec[int(lane.rpartition(":")[2])].f


def test_a_match_follows_its_band_as_the_bands_around_it_come_and_go(rig):
    chain = rig.audio.controls().chain
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    was, whole = _bass_f(rig), chain.layout()
    chain.remove_band(0)
    assert _bass_f(rig) == was
    chain.move_band(0, 2)
    assert _bass_f(rig) == was
    chain.apply_layout(whole)                     # as an undo puts the bands back
    assert _bass_f(rig) == was


def test_a_match_whose_band_is_deleted_takes_the_nearest_and_goes_back_with_it(rig):
    chain = rig.audio.controls().chain
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    was, whole = _bass_f(rig), chain.layout()
    chain.remove_band(1)
    near = min((s.f for s in chain.spec), key=lambda f: abs(math.log2(f / was)))
    assert _bass_f(rig) == near
    chain.apply_layout(whole)
    assert _bass_f(rig) == was


def test_a_match_stays_with_a_band_retuned_and_with_its_place_when_that_is_undone(rig):
    chain = rig.audio.controls().chain
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    was, whole = _heard(rig), chain.layout()
    chain.set_band(1, f=5000.0)
    assert _heard(rig) == was
    chain.apply_layout(whole)
    assert _heard(rig) == was


def test_a_layout_of_as_many_bands_as_there_once_were_is_matched_by_ear(rig):
    chain = rig.audio.controls().chain
    whole = chain.layout()
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    chain.set_band(1, f=650.0)
    rig.table.heard()
    chain.remove_band(len(chain.spec) - 1)
    rig.table.heard()
    chain.apply_layout(whole)
    near = min((s.f for s in chain.spec), key=lambda f: abs(math.log2(f / 650.0)))
    assert _bass_f(rig) == near


def test_a_stand_in_holds_while_another_band_is_retuned(rig):
    chain = rig.audio.controls().chain
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    was = _bass_f(rig)
    chain.remove_band(1)
    held = _heard(rig)
    other = next(k for k in range(len(chain.spec)) if held[0][0] != f"lane@analyzer:{k}")
    chain.set_band(other, f=was)
    assert _heard(rig) == held


def test_the_first_analyzer_to_come_fills_inputs_that_had_none(rig):
    inputs = rig.table.meta_table.inputs
    inputs.controls = lambda: None
    rig.table.set_tags([Tag(BRIGHT, "audio:bass")])
    rig.table.rematch()
    assert _heard(rig) == []
    inputs.controls = lambda: _analyzer("late")
    assert _heard(rig) == [("lane@late:1", BRIGHT)]


def test_an_analyzer_with_no_bands_makes_no_new_match_a_frame(rig):
    rig.table.meta_table.inputs.controls = lambda: _analyzer("bare", ())
    rig.table.set_tags([Tag(BRIGHT, "audio:bass"), Tag(KALEIDO, "tempo")])
    rig.table.rematch()
    was = rig.table.matches()
    frames(rig, 2)
    assert rig.table.matches() is was


def test_a_pointed_input_moves_every_table_that_reads_the_list_and_a_rematch_keeps_it(rig):
    from hyperspace.routing import Bindings
    other = Bindings()
    other.meta_table.inputs = rig.table.meta_table.inputs
    for t in (rig.table, other):
        t.set_tags([Tag(BRIGHT, "audio:bass")])
    rig.table.meta_table.inputs.point("bass", "hand:right.y")
    rig.table.rematch()
    assert [t.heard()[0].source for t in (rig.table, other)] == ["hand:right.y"] * 2


def test_a_rematch_on_one_deck_moves_nothing_on_the_other(rig):
    from hyperspace.routing import Bindings
    other = Bindings()
    other.meta_table.inputs = rig.table.meta_table.inputs
    for t in (rig.table, other):
        t.set_tags([Tag(BRIGHT, "audio:bass")])
        t.heard()
    rig.table.meta_table.inputs.controls = lambda: _analyzer("new")
    rig.table.rematch()
    assert rig.table.heard()[0].source == "lane@new:1"
    assert other.heard()[0].source == "lane@analyzer:1"
