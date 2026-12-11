"""The desk's and the pads' presses said to clients (``pressed``), and a
client's own light on a desk note (``light``): what a panel's own rows on
the desk hear and draw."""

from __future__ import annotations

from types import SimpleNamespace

from support.midi import leds, note, push, rig  # noqa: F401 — the MIDI adapter's rig

from hyperspace import apc40, undo
from hyperspace.surface import PANEL, PERFORMER, Batch, Command, Surface

DEVICE_ON = f"note:0:{apc40.N_DEVICE_ON}"


def _api(rig):  # noqa: F811
    return Surface(deck=SimpleNamespace(reg=rig.reg, table=rig.midi.table, router=None))


def _pressed(api, since):
    return [(e["source"], e["layer"]) for e in api.events(since)["events"]
            if e["kind"] == "pressed"]


def test_a_desk_press_is_said_whatever_rows_took_it_and_once(rig):  # noqa: F811
    api = _api(rig)
    since = api.events(-1)["seq"]
    # DEVICE ON/OFF: no row of the engine's is on it
    assert not [b for b in rig.midi.table.bindings if b.source == DEVICE_ON]
    push(rig, note(apc40.N_DEVICE_ON), note(apc40.N_DEVICE_ON, 0))
    push(rig, note(apc40.N_PLAY), note(apc40.N_PLAY, 0))       # a row's: said too
    api.observe()
    assert _pressed(api, since) == [(DEVICE_ON, "preset"), (f"note:0:{apc40.N_PLAY}", "preset")]
    since = api.events(-1)["seq"]
    api.observe()
    assert _pressed(api, since) == []                           # taken once


def test_a_light_draws_a_note_no_row_draws_and_is_no_step(rig):  # noqa: F811
    api = _api(rig)
    me = api.hello("panel", role=PANEL)
    since = api.events(-1)["seq"]
    stack = undo.watching(rig.reg)
    before = len(stack.stack) if stack is not None else 0
    dry = api.land(Batch(me.id, (Command("light", DEVICE_ON, {"velocity": 1}),), dry=True), me)
    assert dry.ok and rig.midi.table.meta_table.lights == {}
    got = api.land(Batch(me.id, (Command("light", DEVICE_ON, {"velocity": 1}),)), me)
    assert got.ok and rig.midi.table.meta_table.lights == {DEVICE_ON: 1}
    n = len(rig.out.sent)
    push(rig)
    assert leds(rig, apc40.N_DEVICE_ON, since=n) == [1]
    n = len(rig.out.sent)
    push(rig)
    assert leds(rig, apc40.N_DEVICE_ON, since=n) == []          # sent when it changes
    api.land(Batch(me.id, (Command("light", DEVICE_ON, {"velocity": 0}),)), me)
    push(rig)
    assert leds(rig, apc40.N_DEVICE_ON, since=n) == [0]
    assert not [e for e in api.events(since)["events"] if e["kind"] == "written"]
    assert (len(stack.stack) if stack is not None else 0) == before


def test_a_light_under_a_row_that_draws_the_note_is_the_rows(rig):  # noqa: F811
    api = _api(rig)
    me = api.hello("panel", role=PANEL)
    play = f"note:0:{apc40.N_PLAY}"
    assert [b for b in rig.midi.table.bindings if b.source == play and b.feedback == "led"]
    push(rig)
    n = len(rig.out.sent)
    api.land(Batch(me.id, (Command("light", play, {"velocity": 5}),)), me)
    push(rig)
    assert 5 not in leds(rig, apc40.N_PLAY, since=n)


def test_a_light_is_refused_in_words(rig):  # noqa: F811
    api = _api(rig)
    me = api.hello("panel", role=PANEL)
    them = api.hello("telephone", role=PERFORMER)
    for cmd, words in ((Command("light", "key:H", {"velocity": 1}), "is no desk note"),
                       (Command("light", DEVICE_ON, {"velocity": 128}), "from 0 to 127"),
                       (Command("light", DEVICE_ON, {"velocity": True}), "from 0 to 127")):
        got = api.land(Batch(me.id, (cmd,)), me)
        assert not got.ok and words in got.refusal.words, words
    got = api.land(Batch(them.id, (Command("light", DEVICE_ON, {"velocity": 1}),)), them)
    assert not got.ok and got.refusal.code == "role"
    assert rig.midi.table.meta_table.lights == {}
