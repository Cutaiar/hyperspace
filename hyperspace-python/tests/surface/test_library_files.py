"""What a file dialog reads of the library and the load it sends: a group's
folders, patches and the name a file is listed by, on the client's deck or
the deck off air; a load onto the deck off air by the meta controller's road,
refused while the crossfader is between its ends, with nothing loaded; and
whether the live table takes a key press."""

from __future__ import annotations

from pathlib import Path

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import lfo, routing, surface, undo
from hyperspace.deck import Deck, MetaController
from hyperspace.library import LOADABLE
from hyperspace.surface import Batch, Command
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, NOTHING, REFUSED


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    r.meta = MetaController(r.deck, r.two, mix=r.mix)
    r.api = surface.Surface(meta=r.meta)
    r.cd = surface.ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        for deck in r.meta.decks:
            deck.undo.tick(r.t)
        r.meta.undo.tick(r.t)
        for deck in r.meta.decks:
            deck.reg.apply()


def _send(r, *cmds, **kw):
    got = []
    r.cd.send(r.panel, Batch(r.panel.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _lib(deck):
    return deck.loaded_patch.lib


def test_the_files_read_names_the_folders_the_patches_and_the_next_save(rig):
    _lib(rig.deck).loaded_patch.save_as("party/moo")
    home = _lib(rig.deck).home / LOADABLE
    got = rig.api.files(rig.panel, LOADABLE)
    assert got == {"group": LOADABLE, "deck": "deck 1 · on air", "home": str(home),
                   "folder": str(home / "party"), "current": "party/moo",
                   "items": ["party/moo"], "save_name": "party/moo 2"}
    off = rig.api.files(rig.panel, LOADABLE, off_air=True)
    assert off["deck"] == "deck 2 · off air" and off["current"] is None
    assert off["folder"] == str(home)                  # nothing loaded there: the patches' folder
    assert off["save_name"] == "party/moo 2"           # a save is the client's own deck's


def test_the_files_read_names_the_patch_a_file_is_listed_by(rig):
    _lib(rig.deck).loaded_patch.save_as("party/moo")
    path = _lib(rig.deck).path_of(LOADABLE, "party/moo")
    assert rig.api.files(rig.panel, LOADABLE, at=str(path))["at"] == "party/moo"
    assert rig.api.files(rig.panel, LOADABLE, at=str(Path("/nowhere/x.json")))["at"] is None


@pytest.mark.parametrize(("kw", "code"), [
    ({"off_air": "yes"}, BAD_VALUE),
    ({"at": ""}, BAD_VALUE),
    ({"at": 3}, BAD_VALUE),
])
def test_a_files_read_it_cannot_answer_is_refused_in_its_words(rig, kw, code):
    got = rig.api.files(rig.panel, LOADABLE, **kw)
    assert got.code == code and got.words
    assert rig.api.files(rig.panel, "../x").code == BAD_COMMAND


def test_a_load_off_air_lands_on_the_deck_off_air_whichever_deck_the_client_is_on(rig):
    _lib(rig.deck).loaded_patch.save_as("trip")
    on_air = _lib(rig.deck).current(LOADABLE)
    assert _send(rig, Command("load", LOADABLE, {"name": "trip", "off_air": True}), dry=True).ok
    assert _lib(rig.two).current(LOADABLE) is None              # a dry run loads nothing
    got = _send(rig, Command("load", LOADABLE, {"name": "trip", "off_air": True}))
    assert got.ok and got.results[0] == {"verb": "load", "id": LOADABLE, "current": "trip",
                                         "name": "trip", "deck": "deck 2 · off air"}
    assert _lib(rig.two).current(LOADABLE) == "trip"
    assert _lib(rig.deck).current(LOADABLE) == on_air          # the room's deck is untouched
    assert "trip" in _lib(rig.two).status                       # the library says what loaded


def test_a_load_off_air_is_refused_while_the_crossfader_is_between_its_ends(rig):
    _lib(rig.deck).loaded_patch.save_as("trip")
    rig.mix.xfade = 0.5
    got = _send(rig, Command("load", LOADABLE, {"name": "trip", "off_air": True}))
    assert not got.ok and got.refusal.code == REFUSED
    assert got.refusal.words.startswith("trip: ") and "between its ends" in got.refusal.words
    assert _lib(rig.two).current(LOADABLE) is None


@pytest.mark.parametrize(("cmd", "code"), [
    (Command("load", LOADABLE, {"name": "trip", "off_air": "yes"}), BAD_VALUE),
    (Command("load", "view", {"name": "trip", "off_air": True}), REFUSED),
    (Command("step", LOADABLE, {"by": 1, "off_air": True}), REFUSED),
    (Command("load", LOADABLE, {"name": "nothing such", "off_air": True}), NOTHING),
])
def test_a_load_off_air_the_engine_cannot_take_is_refused_in_its_words(rig, cmd, code):
    _lib(rig.deck).loaded_patch.save_as("trip")
    got = _send(rig, cmd)
    assert not got.ok and got.refusal.code == code and got.refusal.words
    assert _lib(rig.two).current(LOADABLE) is None


def test_with_no_meta_controller_a_load_off_air_lands_on_the_one_deck(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    try:
        api = surface.Surface(deck=r.deck)
        cd = surface.ClientsDevice(api)
        me = api.hello("panel", role=surface.PANEL)
        r.lib.loaded_patch.save_as("trip")
        r.lib.loaded_patch.save_as("wake")
        got = []
        cd.send(me, Batch(me.id, (Command("load", LOADABLE, {"name": "trip", "off_air": True}),)),
                got.append)
        cd.poll(DT, r.t + DT)
        assert got[0].ok and r.lib.current(LOADABLE) == "trip"
    finally:
        undo.install(None)


def test_the_key_reads_say_whether_a_learned_row_takes_the_press_and_list_the_key_rows(rig):
    assert rig.api.key_fires(rig.panel, "O", ["SUPER"]) is False
    rig.table.add(routing.Binding("key:SUPER+O", "shape.1.points", "toggle"))
    assert rig.api.key_fires(rig.panel, "O", ["SUPER"]) is True
    assert rig.api.key_fires(rig.panel, "O", ["CONTROL"]) is False
    assert ("O", frozenset({"SUPER"})) in rig.api.key_chords(rig.panel)
    # a row of the client's own on ⌘⇧O settles the chord: ⌘ alone with ⇧ held is no row's
    rig.table.add(routing.Binding("key:O", "shape.1.points", "toggle"))
    assert rig.api.key_fires(rig.panel, "O", ["SUPER", "SHIFT"]) is True
    assert rig.api.key_fires(rig.panel, "O", ["SUPER", "SHIFT"], ["SUPER", "SHIFT"]) is False
    assert rig.api.key_fires(rig.panel, "", []).code == BAD_COMMAND
    assert rig.api.key_fires(rig.panel, "O", "SUPER").code == BAD_COMMAND
    assert rig.api.key_fires(rig.panel, "O", [], "SHIFT").code == BAD_COMMAND
