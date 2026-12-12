"""The two decks as a client reads them, and the crossfader's verbs: the panel moves
its own pointer, starts a fade and copies the look on air to the deck off air, each
through the meta controller's own calls, refused in its words while it may not."""

# ruff: noqa: F811 — `rig` is the fixture of support.undo_stacks, taken as each test's argument

from support.undo_stacks import go, rig  # noqa: F401
from undo._3 import change

from hyperspace import undo
from hyperspace.pointer import Pointer
from hyperspace.surface import PANEL, PERFORMER, Batch, Command, Surface
from hyperspace.surface.refusal import BAD_VALUE, NO_PLAYERS, REFUSED, ROLE


def _api(rig):
    api = Surface(meta=rig.meta)
    return api, api.hello("panel", role=PANEL, pointer=rig.meta.panel_pointer)


def _land(api, me, *commands, dry=False):
    try:
        return api.land(Batch(me.id, tuple(commands), "decks", dry=dry), me)
    finally:
        undo.by_hand(False)


def test_the_decks_read_says_which_is_on_air_which_is_the_clients_and_why_no_copy(rig):
    api, me = _api(rig)
    got = api.decks(me)
    assert got == {"decks": [{"name": "deck 1", "on_air": True, "yours": True},
                             {"name": "deck 2", "on_air": False, "yours": False}],
                   "fading": False, "copy": None}
    rig.meta.point_panel(rig.two)
    rig.meta.mix.xfade = 0.5                     # both decks in the picture
    got = api.decks(me)
    assert [d["yours"] for d in got["decks"]] == [False, True]
    assert got["copy"] == rig.meta.bars_copy() and got["copy"].startswith("not copied")
    rig.meta.crossfade()
    assert api.decks(me)["fading"]
    assert api.decks(api.hello("telephone", role=PERFORMER)).code == ROLE
    one = Surface(deck=rig.one)
    assert one.decks(one.hello("panel", role=PANEL)) is None


def test_point_moves_the_clients_own_pointer_and_is_no_step(rig):
    api, me = _api(rig)
    stacks = [list(s.stack) for s in rig.meta.stacks]
    got = _land(api, me, Command("point", "2"))
    assert got.ok and got.results == [{"deck": 2}]
    assert rig.meta.panel is rig.two and undo.installed() is rig.two.undo
    assert [list(s.stack) for s in rig.meta.stacks] == stacks
    # another client's pointer is its own: the panel stays where it is
    other = api.hello("tool", role=PANEL, pointer=Pointer(rig.two))
    assert _land(api, other, Command("point", "1")).ok
    assert other.pointer.deck is rig.one and rig.meta.panel is rig.two
    for bad in ("3", "deck 2"):
        got = _land(api, me, Command("point", bad))
        assert not got.ok and got.refusal.code == BAD_VALUE
    assert rig.meta.panel is rig.two
    them = api.hello("telephone", role=PERFORMER)
    got = _land(api, them, Command("point", "1"))
    assert not got.ok and got.refusal.code == ROLE


def test_crossfade_runs_the_fader_to_the_deck_off_air_and_is_no_step(rig):
    api, me = _api(rig)
    got = _land(api, me, Command("crossfade"))
    assert got.ok and got.results == [{"fading": True}]
    assert rig.meta.timed is not None and rig.meta.timed.to == 1.0
    assert all(not s.stack for s in rig.meta.stacks)
    one = Surface(deck=rig.one)
    lone = one.hello("panel", role=PANEL)
    got = one.land(Batch(lone.id, (Command("crossfade"),)), lone)
    assert not got.ok and got.refusal.code == NO_PLAYERS


def test_copy_on_air_is_one_step_on_the_deck_off_air_labelled_with_its_client(rig):
    api, me = _api(rig)
    change(rig.two.reg)                 # deck 2 holds a look: the copy is a step there
    go(rig)
    before = len(rig.two.undo.stack)
    name = rig.one.loaded_patch.current
    got = _land(api, me, Command("copy_on_air"))
    assert got.ok, got.refusal
    (said,) = got.results
    assert said == {"copied": True, "missing": [],
                    "said": f"copied {name} from deck 1 · on air to deck 2 · off air"}
    assert len(rig.two.undo.stack) == before + 1
    assert rig.two.undo.stack[-1].label == f"panel: copy {name} from on air"
    assert rig.two.loaded_patch.current == name
    assert not rig.one.undo.stack


def test_copy_on_air_is_refused_in_the_meta_controllers_words_while_both_decks_show(rig):
    api, me = _api(rig)
    change(rig.two.reg)
    go(rig)
    before = list(rig.two.undo.stack)
    rig.meta.mix.xfade = 0.5
    got = _land(api, me, Command("copy_on_air"))
    assert not got.ok and got.refusal.code == REFUSED
    assert got.refusal.words == rig.meta.bars_copy()
    assert rig.two.undo.stack == before
    assert not _land(api, me, Command("copy_on_air"), dry=True).ok


def test_a_copy_checked_before_the_fade_reached_the_middle_lands_nothing(rig):
    from hyperspace.surface import onair

    api, me = _api(rig)
    change(rig.two.reg)
    go(rig)
    before = list(rig.two.undo.stack)
    landing = onair.check(api, me, Command("copy_on_air"))
    assert callable(landing)                    # checked while the fader was at an end
    rig.meta.mix.xfade = 0.5                    # …and in the picture by the time it lands
    assert landing() == {"copied": False, "said": rig.meta.bars_copy(), "missing": []}
    assert rig.two.undo.stack == before
