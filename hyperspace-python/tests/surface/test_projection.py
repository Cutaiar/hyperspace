"""A display's surface through the control API: the panel reads its row, its
window and whether the editor is open there; ``surface`` chooses a surface, one
step on the meta controller's undo stack, or with ``held`` shows a drag's draft
on the projector; ``surface_editor`` opens and closes the editor and says what
its window shows. A drag at the frame rate is one write a frame and one step.
Every edit is refused in words with nothing written, and is the panel's alone."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from hyperspace import surface, ui_client, undo
from hyperspace.deck import NoRows
from hyperspace.outputs import MARK_CORNER, MARK_SELECTED, MAX_MARKS
from hyperspace.params import Registry
from hyperspace.surface import Batch, Command
from hyperspace.surfacelist import Kept, SurfaceList
from hyperspace.surfaces import NONE, Slice, Surface, row_of, with_slice

DT = 1 / 60
PIN = ((0.05, 0.1), (0.9, 0.02), (0.97, 0.95), (0.02, 0.88))
PINNED = Surface(slices=(Slice(dst=PIN),))


def _window(size=(1920, 1080), flip_x=False, flip_y=True):
    return SimpleNamespace(size=size, switches=SimpleNamespace(flip_x=flip_x, flip_y=flip_y))


@pytest.fixture()
def rig(tmp_path):
    """The rows of a Mac with a window open on "TV", the meta controller's stack
    holding them, and the panel as a client."""
    store = SurfaceList(tmp_path / "Drive", tmp_path / "home")
    windows = {"TV": (_window(), None)}
    run = SimpleNamespace(surfaces=store, window_on=windows.get)
    meta = undo.Undo(Registry(), NoRows())
    meta.holds(Kept(store))
    undo.install_meta(meta)
    api = surface.Surface(deck=SimpleNamespace(reg=Registry(), displays=run, learn=None, table=None))
    r = SimpleNamespace(store=store, run=run, windows=windows, meta=meta, api=api, t=0.0,
                        down=False, panel=api.hello("cli", role=surface.PANEL))
    r.cd = surface.ClientsDevice(api)
    r.pc = ui_client.PanelClient(api, r.cd, held=lambda: r.down, seconds=lambda: r.t)
    yield r
    undo.install_meta(None)
    undo.by_hand(False)
    store.close()


def _land(r, *commands, by=None, dry=False, label="surface"):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), label, dry=dry), by)


def _frame(r, n: int = 1) -> None:
    """`n` frames in the app's order: the clients' slot, the meta stack, the panel's frame."""
    for _ in range(n):
        r.t += DT
        r.cd.poll(DT, r.t)
        r.meta.tick(r.t)
        r.pc.frame()


def _chosen(tag: str, s: Surface) -> Command:
    return Command("surface", tag, {"surface": row_of(s, 0.0)})


def _open(r, tag: str = "TV", **show) -> None:
    assert _land(r, Command("surface_editor", tag, {"open": True, **show})).ok


def test_the_read_is_the_displays_row_its_window_and_whether_the_editor_is_open_there(rig):
    got = rig.api.projection(rig.panel, "TV")
    assert got == {"tag": "TV", "row": None, "size": [1920, 1080], "flips": [False, True],
                   "refusal": "", "open": False}
    rig.store.set("TV", PINNED)
    _open(rig)
    got = rig.api.projection(rig.panel, "TV")
    assert got["open"] and got["row"] is rig.store.row("TV")
    off = rig.api.projection(rig.panel, "Projector")
    assert off["size"] is None and off["flips"] == [False, False] and not off["open"]


def test_a_surface_is_chosen_one_step_on_the_meta_stack_undone_and_redone(rig):
    _frame(rig)
    got = _land(rig, _chosen("TV", PINNED), label="move a corner")
    assert got.ok and got.results == [{"verb": "surface", "id": "TV", "held": False}]
    assert rig.store.get("TV") == PINNED
    _frame(rig, 30)
    assert [s.label for s in rig.meta.stack] == ["cli: move a corner"]
    assert rig.meta.undo() and rig.store.get("TV") == NONE
    assert rig.meta.redo() and rig.store.get("TV") == PINNED


def test_a_drag_at_the_frame_rate_is_one_write_a_frame_one_choice_and_one_step(rig, monkeypatch):
    """Sixty frames of a held corner: each frame lands one batch (its draft, on the
    projector), the rows are written once, at the let-go, and the meta stack holds
    one step, which puts the surface back as it was before the drag."""
    _open(rig)
    _frame(rig, 2)
    landed, sets = [], []
    real_land, real_set = rig.api.land, rig.store.set
    monkeypatch.setattr(rig.api, "land", lambda b, by: (landed.append(rig.t), real_land(b, by))[1])
    monkeypatch.setattr(rig.store, "set", lambda tag, s: (sets.append(tag), real_set(tag, s))[1])
    rig.down = True
    s = NONE
    for i in range(60):
        s = with_slice(NONE, 0, Slice(dst=((0.001 * i, 0.0), (1.0, 0.0), (1.0, 1.0), (0.0, 1.0))))
        rig.pc.drag("TV.dst", Command("surface", "TV", {"surface": row_of(s, 0.0), "held": True}),
                    Command("surface_editor", "TV", {"marks": [[0.001 * i, 0.0, MARK_SELECTED]]}),
                    label="move a corner on the wall")
        _frame(rig)
        assert rig.store.editing.draft == s, "the projector shows the drag as it goes"
    assert len(landed) == 60 and len(set(landed)) == 60, "one batch a frame"
    assert sets == [] and rig.store.get("TV") == NONE, "a draft writes no row"
    rig.down = False
    rig.pc.send(_chosen("TV", s), label="move a corner on the wall")
    _frame(rig, 30)
    assert sets == ["TV"] and rig.store.get("TV") == s and rig.store.editing.draft is None
    assert [st.label for st in rig.meta.stack] == ["panel: move a corner on the wall"]
    assert rig.meta.undo() and rig.store.get("TV") == NONE


def test_a_held_surface_is_the_projectors_draft_until_one_is_chosen(rig):
    _open(rig)
    held = Command("surface", "TV", {"surface": row_of(PINNED, 0.0), "held": True})
    assert _land(rig, held).ok
    assert rig.store.editing.draft == PINNED and rig.store.get("TV") == NONE
    assert rig.store.shown("TV")[0] == PINNED
    assert _land(rig, _chosen("TV", PINNED)).ok
    assert rig.store.editing.draft is None and rig.store.get("TV") == PINNED


def test_the_editor_opens_on_one_display_says_what_its_window_shows_and_closes(rig):
    rig.store.set("TV", PINNED)
    _open(rig, testcard=True, marks=[[0.5, 0.5, MARK_CORNER]])
    s, card, marks = rig.store.shown("TV")
    assert s == PINNED and card and marks == ((0.5, 0.5, MARK_CORNER),)
    assert _land(rig, Command("surface_editor", "TV", {"solo": True, "slice": 0})).ok
    assert rig.store.editing.solo and rig.store.shown("TV")[1]
    _open(rig, "Projector")
    assert rig.store.editing.tag == "Projector" and rig.store.shown("TV")[1:] == (False, ())
    assert _land(rig, Command("surface_editor", "Projector", {"open": False})).ok
    assert rig.store.editing is None
    assert _land(rig, Command("surface_editor", "Projector", {"open": False})).ok


def test_an_editor_nobody_reads_closes_at_the_rows_next_look(rig):
    _open(rig)
    rig.store.look()
    rig.api.projection(rig.panel, "TV")
    rig.store.look()
    assert rig.store.editing is not None, "read since the last look: open"
    rig.store.look()
    assert rig.store.editing is None


def test_a_dry_edit_says_it_would_land_and_writes_nothing(rig):
    got = _land(rig, _chosen("TV", PINNED), Command("surface_editor", "TV", {"open": True}),
                dry=True)
    assert got.ok and got.dry
    assert rig.store.get("TV") == NONE and rig.store.editing is None


def _refused_rows(r):
    r.store._copy_refused = "surfaces.last.json: surfaces/2 is an older schema"
    r.store._shared_ok = False
    return r.store.refusal()


REFUSED = {
    "no surfaces on this Mac": (lambda r: setattr(r.run, "surfaces", None),
                                lambda r: _chosen("TV", PINNED)),
    "nothing could keep it": (_refused_rows, lambda r: _chosen("TV", PINNED)),
    "a surface that is no table": (lambda r: None,
                                   lambda r: Command("surface", "TV", {"surface": [1, 2]})),
    "a row with a quad refused": (lambda r: None, lambda r: Command("surface", "TV", {
        "surface": {"slices": [{"dst": [[0, 0], [0, 0], [0, 0], [0, 0]]}]}})),
    "held as words": (lambda r: None, lambda r: Command(
        "surface", "TV", {"surface": row_of(PINNED, 0.0), "held": "yes"})),
    "held with no editor open there": (lambda r: None, lambda r: Command(
        "surface", "TV", {"surface": row_of(PINNED, 0.0), "held": True})),
    "a show with no editor open there": (lambda r: None, lambda r: Command(
        "surface_editor", "TV", {"testcard": True})),
    "a slice below 0": (lambda r: None, lambda r: Command(
        "surface_editor", "TV", {"open": True, "slice": -1})),
    "a mark of no kind": (lambda r: None, lambda r: Command(
        "surface_editor", "TV", {"open": True, "marks": [[0.5, 0.5, 9]]})),
    "too many marks": (lambda r: None, lambda r: Command(
        "surface_editor", "TV", {"open": True, "marks": [[0.5, 0.5, 0]] * (MAX_MARKS + 1)})),
}


@pytest.mark.parametrize("case", REFUSED)
def test_every_edit_is_refused_in_words_with_nothing_written(rig, case):
    setup, command = REFUSED[case]
    why = setup(rig)
    before = rig.store.rows.copy()
    got = _land(rig, command(rig))
    assert not got.ok and got.refusal.at == 0 and got.refusal.words
    if why:
        assert got.refusal.words == why, "in the rows' own words"
    assert rig.store.rows == before and rig.store.editing is None
    assert rig.meta.stack == []


@pytest.mark.parametrize("command", [_chosen("TV", PINNED), Command("surface_editor", "TV", {"open": True})])
def test_a_performer_may_neither_edit_a_surface_nor_read_one(rig, command):
    other = rig.api.hello("telephone", role=surface.PERFORMER)
    got = _land(rig, command, by=other)
    assert not got.ok and got.refusal.code == "role"
    assert rig.api.projection(other, "TV").code == "role"
    assert rig.store.get("TV") == NONE and rig.store.editing is None
