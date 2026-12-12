# ruff: noqa: F811 — `rig`, `stacks` and `pointed` are the fixtures of undo._2, taken as each test's argument
"""One stack per deck and one for the meta controller: what each watches, Cmd+Z on the panel's
deck, loads on the other deck, the meta controller's rows and players."""

import json

import pytest
from support.undo_stacks import bases, go, here_is_meta

from hyperspace import routing, undo
from hyperspace.params import part_of
from hyperspace.players import UNPLUGGED
from hyperspace.routing import Binding
from hyperspace.surfacelist import Kept, SurfaceList
from hyperspace.surfaces import NONE, Slice, Surface
from hyperspace.ui import Panel
from undo._2 import pointed, stacks  # noqa: F401

PANEL_HANDLES = ("reg", "view", "renderer", "router", "learn", "undo", "lfos", "envs", "seq")


def test_each_deck_the_meta_controller_and_each_analyzer_have_a_stack_and_watch_apart(stacks):
    """A deck's stack holds the loadable patch's params, the meta controller's the meta
    params, an analyzer device's its own settings: every watched param is on exactly one
    layer's."""
    rig = stacks
    one, two, meta = rig.meta.stacks
    assert (one, two, meta) == (rig.one.undo, rig.two.undo, rig.meta.undo)
    assert len({id(one), id(two), id(meta)}) == 3
    rig.meta.device_undo.audio = rig.r.audio
    rig.meta.device_undo.tick(rig.r.t)
    assert set(rig.meta.device_undo.stacks) == {"analyzer"}
    d = {p.id for p in rig.meta.device_undo.stacks["analyzer"]._params()}
    assert d and all(i.startswith("band.analyzer.") for i in d)
    m = {p.id for p in meta._params()}
    assert not d & m
    for u, deck in ((one, rig.one), (two, rig.two)):
        ids = {p.id for p in u._params()}
        assert ids and all(part_of(deck.reg[i]) == "patch" for i in ids)
        assert not ids & m and not ids & d
        # (between them, every watched param of the deck: nothing fell through)
        assert ids | m | d == {p.id for p in deck.reg if undo.watched(p)}
    assert all(part_of(rig.reg[i]) != "patch" for i in m)
    assert meta.reg is rig.one.meta_reg and meta.table.table is rig.one.meta_table


def _each_undo_takes_back_its_own_deck(rig):
    """An edit on deck 2 is a step on deck 2's stack and only there; each undo takes back
    its own deck's edit, whichever was newer."""
    a, b = rig.one.reg["shape.1.bright"], rig.two.reg["shape.1.bright"]
    assert a is not b
    was = (a.base, b.base)
    a.set(was[0] + 0.1)
    go(rig)
    b.set(was[1] + 0.2)
    go(rig)
    assert len(rig.one.undo.stack) == len(rig.two.undo.stack) == 1
    assert rig.one.undo.undo()                         # the older, on its own deck
    assert a.base == was[0] and b.base == was[1] + 0.2
    assert rig.two.undo.undo()
    assert b.base == was[1]


def _cmd_z_follows_the_panels_deck(rig):
    """⌘Z is the panel's deck's: moving the panel moves which stack it reaches, and moves
    no step: each stack stays with its `Deck`."""
    a, b = rig.one.reg["shape.1.bright"], rig.two.reg["shape.1.bright"]
    was = (a.base, b.base)
    a.set(was[0] + 0.1)
    b.set(was[1] + 0.2)
    go(rig)
    held = (rig.one.undo, rig.two.undo)
    rig.meta.point_panel(rig.two)
    assert (rig.one.undo, rig.two.undo) == held and undo.here() is rig.two.undo
    b.step(1)                                          # (the latch opens on the push)
    go(rig)
    rig.reg["edit.undo"].fire()
    rig.reg["edit.undo"].fire()
    assert b.base == was[1] and a.base == was[0] + 0.1
    rig.meta.point_panel(rig.one)
    a.step(1)
    go(rig)
    rig.reg["edit.undo"].fire()
    rig.reg["edit.undo"].fire()
    assert a.base == was[0]


@pytest.mark.parametrize("scenario", [_each_undo_takes_back_its_own_deck,
                                      _cmd_z_follows_the_panels_deck],
                         ids=lambda f: f.__name__.strip("_"))
def test_cmd_z_takes_back_only_the_panels_decks_edit(stacks, scenario):
    scenario(stacks)


def _many_writes_are_one_step_named_from_the_difference(rig):
    """Many writes of a meta param inside the settle time are one step, named from the
    difference. Both decks hold the param by reference, so both see it go back."""
    p, m = rig.reg["desk.slew"], rig.meta.undo
    assert rig.two.reg["desk.slew"] is p
    was = p.base
    for k in range(20):
        p.set(was + 0.01 * (k + 1))
        go(rig, 1)
    go(rig)
    assert [s.label for s in m.stack] == [f"{p.label} {p.fmt(was)} → {p.fmt(p.base)}"]
    assert rig.one.undo.stack == [] and rig.two.undo.stack == []
    rig.reg["edit.undo"].fire()
    assert p.base == was and m.status.startswith("undid ")
    rig.reg["edit.redo"].fire()
    assert p.base != was


def _the_hands_feel_and_the_desk_slew_are_a_step_each(rig):
    m = rig.meta.undo
    smooth, slew = rig.reg["hands.smooth"], rig.reg["desk.slew"]
    was = (smooth.base, slew.base)
    smooth.step(3)
    go(rig)
    slew.step(2)
    go(rig)
    assert len(m.stack) == 2 and (smooth.base, slew.base) != was
    assert rig.one.undo.stack == [] and rig.two.undo.stack == []
    m.undo()
    m.undo()
    assert (smooth.base, slew.base) == was


@pytest.mark.parametrize("scenario", [_many_writes_are_one_step_named_from_the_difference,
                                      _the_hands_feel_and_the_desk_slew_are_a_step_each],
                         ids=lambda f: f.__name__.strip("_"))
def test_a_meta_param_gesture_is_one_step_on_the_meta_stack_only(stacks, scenario):
    here_is_meta(stacks)
    undo.by_hand(True)                                 # (the person's own: the latch opens)
    scenario(stacks)


@pytest.mark.parametrize("which", ["one", "two"])
def test_undo_in_a_meta_section_never_moves_a_deck(stacks, which):
    """Inside a meta section ⌘Z takes back the meta edit, whichever deck the panel
    is on and however much newer that deck's edit is, and no deck moves."""
    rig = stacks
    deck = getattr(rig, which)
    rig.meta.point_panel(deck)
    p = rig.reg["hands.smooth"]
    was = p.base
    here_is_meta(rig)
    undo.by_hand(True)
    p.step(3)
    go(rig)
    here_is_meta(rig, False)                           # (and past: a pass of the mouse)
    undo.by_hand(True)                                 # each change the person's own
    deck.reg["shape.1.bright"].step(3)                    # newer, and not what is meant
    go(rig)
    looks = (bases(rig.one), bases(rig.two))
    steps = (len(rig.one.undo.stack), len(rig.two.undo.stack))
    here_is_meta(rig)
    rig.reg["edit.undo"].fire()                        # the deck had the focus: latched
    assert p.base != was
    undo.by_hand(True)
    rig.reg["desk.slew"].step(1)                       # one change here opens it
    go(rig)
    rig.reg["edit.undo"].fire()
    rig.reg["edit.undo"].fire()
    assert p.base == was
    assert (bases(rig.one), bases(rig.two)) == looks
    assert (len(rig.one.undo.stack), len(rig.two.undo.stack)) == steps
    rig.reg["edit.undo"].fire()                        # nothing left: says so, and crosses not
    assert rig.meta.undo.status == "nothing to undo"
    assert (bases(rig.one), bases(rig.two)) == looks


def test_pointing_the_panel_at_deck_2_installs_deck_2s_stack(pointed):
    rig = pointed
    meta, one, two = rig.meta, rig.one, rig.two
    panel, lib = _panel(rig), rig.r.lib
    for h in PANEL_HANDLES:
        assert getattr(panel, h) is getattr(one, h), h
    assert panel.deck is one and lib.loaded_patch is one.loaded_patch and lib.reg is one.reg
    meta.point_panel(two)
    for h in PANEL_HANDLES:
        assert getattr(panel, h) is getattr(two, h), h
    assert panel.deck is two and lib.loaded_patch is two.loaded_patch and lib.reg is two.reg
    assert undo.installed() is two.undo
    # the controllers and the outputs stayed: the desk's rows; only its learn follows
    assert rig.r.midi.reg is one.reg and rig.r.midi.table is one.table
    assert rig.r.midi.learner is two.learn
    assert meta.on_air is one


def _panel(rig) -> Panel:
    """A `Panel` with no imgui: its handles as `main` assigns them, then its pointer."""
    one = rig.one
    panel = Panel.__new__(Panel)
    panel.reg, panel.view, panel.renderer = one.reg, one.view, one.renderer
    panel.router, panel.learn, panel.undo = one.router, one.learn, one.undo
    panel.lfos, panel.envs, panel.seq = one.lfos, one.envs, one.seq
    panel.deck, panel.library = one, rig.r.lib
    panel.pointer = rig.meta.panel_pointer
    return panel


def test_in_a_playlist_section_cmd_z_says_nothing_is_on_a_stack(stacks):
    """No stack answers there (`NOTHING_HERE`), so a press there is no focus event."""
    rig = stacks
    p = rig.one.reg["shape.1.bright"]
    was = p.base
    rig.one.reg["shape.1.bright"].step(3)
    go(rig)
    rig.inside["meta"] = None
    rig.reg["edit.undo"].fire()
    assert rig.meta.undo.status == undo.NOTHING_HERE and p.base != was
    rig.inside["meta"] = False
    rig.reg["edit.undo"].fire()
    assert p.base == was


def test_with_nothing_installed_undo_does_nothing(stacks):
    rig = stacks
    rig.meta.point_panel(rig.two)
    undo.install_meta(None)
    undo.install(None)
    assert undo.here() is None
    undo.undo()  # nothing installed: says nothing
    undo.install(rig.one.undo)
    assert rig.one.undo.latched


def test_the_meta_controllers_rows_are_a_step_and_their_undo_writes_their_file(stacks):
    """A row of `bindings.json` is the meta controller's: learning or removing one
    is a step on its stack, undone in every deck's table and in the file, which is
    where the row lives. No deck's stack sees it."""
    rig = stacks
    t1, t2 = rig.one.table, rig.two.table
    meta_table = t1.meta_table
    path = meta_table.path
    row = Binding("key:F13", "shape.1.points", "toggle")
    assert routing.is_meta_row(row)
    t1.add(row)
    t1.write()
    go(rig)
    m = rig.meta.undo
    assert [s.label for s in m.stack] == ["rows"]
    assert rig.one.undo.stack == [] and rig.two.undo.stack == []
    assert any(b is row for b in t2.bindings)
    assert "F13" in path.read_text()
    desk = (t1.desk_serial, [b.to_json() for b in t1.desk()], [b.to_json() for b in t2.desk()])
    assert m.undo()
    assert not any(b.source == "key:F13" for t in (t1, t2) for b in t.bindings)
    assert "F13" not in path.read_text()
    assert desk == (t1.desk_serial, [b.to_json() for b in t1.desk()],
                    [b.to_json() for b in t2.desk()])
    go(rig, 5)
    assert m.stack == [] and len(m.redos) == 1         # the restore's frames are no gesture
    assert m.redo()
    assert all(any(b.source == "key:F13" for b in t.bindings) for t in (t1, t2))
    assert "F13" in path.read_text() and "bindings" in json.loads(path.read_text())


def test_the_displays_surfaces_are_a_step_on_the_meta_stack_and_their_undo_writes_their_file(
        stacks, tmp_path):
    """Each display's surface is the meta controller's: taking the rows on is no step, a
    change to one is a step on its stack alone, and its undo chooses the surface again,
    which reaches `surfaces.json`."""
    rig = stacks
    (tmp_path / "Drive").mkdir()
    rows = SurfaceList(tmp_path / "Drive", tmp_path / "mac")
    pinned = Surface(slices=(Slice(dst=((0.1, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))),))
    rows.set("TV", pinned)
    m = rig.meta.undo
    m.holds(Kept(rows))
    go(rig)
    assert m.stack == []
    rows.set("TV", NONE)
    go(rig)
    assert [s.label for s in m.stack] == ["surfaces"]
    assert rig.one.undo.stack == [] and rig.two.undo.stack == []
    assert m.undo() and rows.get("TV") == pinned
    rows.sync()
    assert SurfaceList(rows.root).get("TV") == pinned
    go(rig)
    assert m.redo() and rows.get("TV") == NONE
    rows.close()


def test_the_other_macs_surface_is_no_step_and_no_undo_takes_it_back(stacks, tmp_path):
    rig = stacks
    root = tmp_path / "Drive"
    root.mkdir()
    here, there = SurfaceList(root, tmp_path / "a"), SurfaceList(root, tmp_path / "b")
    pin = Surface(slices=(Slice(dst=((0.1, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))),))
    m = rig.meta.undo
    m.holds(Kept(here))
    here.set("TV", pin)                    # this Mac's edit, a step
    go(rig)
    assert [s.label for s in m.stack] == ["surfaces"]
    there.set("EPSON", pin)                # the other Mac's
    there.sync()
    here.sync()
    go(rig)
    assert here.get("EPSON") == pin and [s.label for s in m.stack] == ["surfaces"]
    assert m.undo()
    assert here.get("TV") == NONE and here.get("EPSON") == pin, "only this Mac's edit goes back"
    here.close()
    there.close()


def test_a_surfaces_step_is_refused_in_words_while_no_file_could_keep_it(stacks, tmp_path):
    rig = stacks
    rows = SurfaceList(tmp_path / "Drive", tmp_path / "mac")
    m = rig.meta.undo
    m.holds(Kept(rows))
    rows.set("TV", Surface(on=False))
    go(rig)
    rows._copy_refused, rows._shared_ok = "surfaces.last.json: an older schema", False
    assert not m.undo()
    assert m.status.startswith("not undone: Surfaces can't be edited")
    assert len(m.stack) == 1 and rows.get("TV") == Surface(on=False)
    rows.close()


def test_a_players_step_the_controller_refuses_is_said_and_stays(stacks):
    """Who holds what is a step on the meta stack, restored through `put_players`. A step
    whose controller has been unplugged since is refused in words and stays; over the
    player screen only a player's move is taken back, and elsewhere everything but."""
    rig = stacks
    meta, m = rig.meta, rig.meta.undo
    here_is_meta(rig)
    undo.by_hand(True)                                 # (the person's own: the latch opens)
    meta.register("pad", 2)
    go(rig)
    assert [s.label for s in m.stack] == ["pad to player 2"]
    assert meta.players.held == {"pad": 2}
    meta.presence = lambda role: UNPLUGGED
    rig.inside["meta"] = undo.BOARD
    rig.reg["edit.undo"].fire()
    assert m.status == ("not undone: pad unplugged since that move. "
                        "Plug it back in and try again")
    assert [s.label for s in m.stack] == ["pad to player 2"] and m.redos == []
    assert meta.players.held == {"pad": 2}
    meta.presence = None
    rig.inside["meta"] = True

    rig.reg["desk.slew"].step(2)                       # a setting, newer than the move
    go(rig)
    assert next(s.label for s in m.stack) == "pad to player 2" and len(m.stack) == 2
    steps = list(m.stack)
    rig.inside["meta"] = undo.BOARD
    rig.reg["edit.undo"].fire()
    assert m.status.startswith("nothing to undo on the player screen")
    assert m.stack == steps and m.redos == []
    rig.inside["meta"] = True
    rig.reg["edit.undo"].fire()
    assert m.status.startswith("undid ") and len(m.stack) == 1
    rig.reg["edit.undo"].fire()
    assert m.status.startswith("not here: the meta controller's last change is a player's move")
    assert len(m.stack) == 1 and meta.players.held == {"pad": 2}
    rig.inside["meta"] = undo.BOARD
    rig.reg["edit.undo"].fire()
    assert m.status == "undid pad to player 2" and meta.players.held == {}
    assert m.stack == []
