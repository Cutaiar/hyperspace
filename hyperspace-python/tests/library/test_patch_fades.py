"""The patch list faded in from a pad: the Edge's D-pad ← / →.

A press loads the patch one step from the one **on air** onto the deck off air and
runs the crossfader across on its own, over `output.xfade_s`. The step is from what
the room sees, so press after press goes on through the list; the fade waits for the
deck off air's warm draw; and a press between the fader's ends is refused and loads
nothing. The rows are the Edge model's own, so no other pad walks patches.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.pad_learn import ScriptedPad
from support.undo import DT, boot

from hyperspace import gamepad, lfo, routing, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.library import LOADABLE
from hyperspace.view import shape_of

T = 7.0
FADES = ["preset.fade.next", "preset.fade.prev"]
LOOKS = ("ONE", "TWO", "THREE", "FOUR")


@pytest.fixture()
def rig(tmp_path):
    """`boot` plus deck 2, the desk and the library pointed as `app.main` points them,
    a list of four patches and each deck on one of its own."""
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    r.meta_undo = meta.undo
    r.lib.pointer = meta.panel_pointer
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    _looks(r.deck, two)
    yield NS(r=r, meta=meta, one=r.deck, two=two, lib=r.lib, mix=r.mix)
    undo.install(None)


def _looks(first, second) -> None:
    """A list long enough to walk — four patches, each a step of `shape.1.bright` apart —
    and each deck on one of its own, each undo stack quiet after it."""
    for n, name in enumerate(LOOKS):
        first.reg["shape.1.bright"].set(0.2 + 0.1 * n)
        first.loaded_patch.save_as(name)
    first.loaded_patch.load(LOOKS[0].lower())
    second.loaded_patch.load(LOOKS[1].lower())
    assert (first.loaded_patch.current, second.loaded_patch.current) == (LOOKS[0], LOOKS[1])
    for d in (first, second):
        d.undo.tick(1.0)
        d.undo.tick(2.0)


def _state(d) -> dict:
    """What a patch is, on one deck: nothing here may move when the other acts."""
    t = d.table
    return {"bases": d.reg.snapshot(part="patch"),
            "routes": [b.to_json() for b in t.routes()],
            "desk": [b.to_json() for b in t.desk()],
            "modifiers": t.modifiers_doc(d.reg),
            "macros": t.macros_doc(),
            "modgraph": d.router._modgraph_key(),
            "spec": d.loaded_patch.graph.spec,
            "name": d.loaded_patch.current,
            "turn": list(shape_of(d.view).phases),
            "steps": [s.label for s in d.undo.stack]}


def _warm(rig, warm_deck=None):
    """A stand-in `Fade` as far as `MetaController.tick` reads one: whose warm draw
    is still to come, if any."""
    rig.meta.fade = NS(warm_deck=warm_deck)


def test_a_fade_verb_loads_off_air_and_steps_from_the_patch_on_air(rig):
    """The step is from what the room sees, not from what the deck off air holds, so a
    press after a fade goes on through the list."""
    listing = rig.lib.list(LOADABLE)
    on_air = rig.one.loaded_patch.lib.current(LOADABLE)
    want = listing[(listing.index(on_air) + 1) % len(listing)]
    assert rig.two.loaded_patch.lib.current(LOADABLE) != on_air, "the decks hold two looks"
    theirs = _state(rig.one)
    rig.one.reg["preset.fade.next"].fire()
    assert rig.two.loaded_patch.lib.current(LOADABLE) == want
    assert _state(rig.one) == theirs, "the room has not moved yet"
    assert "fading in over 2 s" in rig.lib.status and "on deck 2" in rig.lib.status


def test_a_fade_verb_from_either_deck_lands_off_air(rig):
    for pressed in (rig.one, rig.two):
        on_air = rig.meta.on_air.loaded_patch.lib.current(LOADABLE)
        pressed.reg["preset.fade.prev"].fire()
        listing = rig.lib.list(LOADABLE)
        want = listing[(listing.index(on_air) - 1) % len(listing)]
        assert rig.meta.off_air.loaded_patch.lib.current(LOADABLE) == want


def test_the_fade_waits_for_the_warm_draw_then_runs_the_fader_across(rig):
    """The patch landed this frame, so the fade starts at the first tick after
    `Fade.warm` has drawn that deck — never in the same frame as the load."""
    _warm(rig, warm_deck=rig.two)
    rig.one.reg["output.xfade_s"].set(0.0)
    rig.one.reg["preset.fade.next"].fire()
    assert rig.meta.waiting and rig.meta.timed is None
    rig.meta.tick(T, DT)
    assert rig.meta.waiting and rig.meta.timed is None and rig.meta.on_air is rig.one
    _warm(rig)                                   # the frame drew it
    rig.meta.tick(T + DT, DT)
    assert not rig.meta.waiting and rig.mix.xfade == 1.0 and rig.meta.on_air is rig.two


def test_press_after_press_goes_on_through_the_list(rig):
    """The point of stepping from what is on air: a second press, once the first fade
    has landed, goes to the patch after it — never back to where it came from, as
    stepping from the deck off air would."""
    rig.one.reg["output.xfade_s"].set(0.0)
    listing = rig.lib.list(LOADABLE)
    at = listing.index(rig.one.loaded_patch.lib.current(LOADABLE))
    seen = []
    for k in range(1, 4):
        rig.meta.off_air.reg["preset.fade.next"].fire()
        rig.meta.tick(T + k, DT)                      # no `Fade`: it runs at once
        assert rig.meta.timed is None, "a cut: it has landed"
        seen.append(rig.meta.on_air.loaded_patch.lib.current(LOADABLE))
    assert seen == [listing[(at + k) % len(listing)] for k in (1, 2, 3)]


def test_with_no_fade_object_the_fade_starts_at_the_next_tick(rig):
    """A headless rig has no `Fade` to warm: nothing to wait for."""
    assert rig.meta.fade is None
    rig.one.reg["output.xfade_s"].set(0.0)
    rig.one.reg["preset.fade.next"].fire()
    rig.meta.tick(T, DT)
    assert rig.meta.on_air is rig.two and not rig.meta.waiting


@pytest.mark.parametrize("verb", FADES)
def test_a_fade_verb_is_refused_between_the_ends_and_loads_nothing(rig, verb):
    rig.mix.xfade = 0.3
    states = _state(rig.one), _state(rig.two)
    rig.lib.warning = ""
    rig.one.reg[verb].fire()
    assert (_state(rig.one), _state(rig.two)) == states
    assert "between its ends" in rig.lib.warning and "not loaded" in rig.lib.warning
    assert not rig.meta.waiting


def test_the_edges_d_pad_fades_the_list_and_no_other_pads_does(rig):
    """The rows are the Edge model's own (`models._EDGE_LAYOUT`), so the same D-pad on a
    DualSense walks nothing: what that pad's layout holds is the recording every Sony
    pad starts, and no D-pad row at all."""
    edge = routing.layout_of(gamepad.models.MODELS["edge"])
    rows = {b.source: (b.target, b.op) for b in edge.rows}
    assert rows["hat:W"] == ("preset.fade.prev", "fire")
    assert rows["hat:E"] == ("preset.fade.next", "fire")
    assert edge.sources >= {"hat:W", "hat:E"}, "the table's own D-pad rows are not heard"
    plain = routing.layout_of(gamepad.models.MODELS["dualsense"])
    assert not any(b.source.startswith("hat:") for b in plain.rows), "no D-pad but the Edge's"
    assert not any(b.target.startswith("preset.") for b in plain.rows), "and no patch row"
    from hyperspace.pads import models

    on_air = rig.one.loaded_patch.lib.current(LOADABLE)
    listing = rig.lib.list(LOADABLE)
    pad = ScriptedPad()
    pad.model = models.MODELS["edge"]
    pad.frame(hat=gamepad.HAT_RIGHT)             # the real road: the D-pad's →
    rig.one.router.pad(pad, now=1.0)
    want = listing[(listing.index(on_air) + 1) % len(listing)]
    assert rig.two.loaded_patch.lib.current(LOADABLE) == want and rig.meta.waiting
