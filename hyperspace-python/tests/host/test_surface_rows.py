"""The surface rows: one per display in the shared surfaces.json, the later choice winning
on both Macs, this Mac's copy while the library is away, a file that can't be read never
written over, an older file refused in words and left as it is, and a build that reads only
an older schema leaving a newer file alone."""

from __future__ import annotations

import json

import pytest

from hyperspace import surfacelist as L
from hyperspace.surfacelist import COPY, FILE, SCHEMA, Editing, SurfaceList
from hyperspace.surfaces import NONE, Mask, Slice, Surface, warped

PIN = ((0.05, 0.1), (0.9, 0.02), (0.97, 0.95), (0.02, 0.88))
PINNED = Surface(slices=(Slice(dst=PIN),))
MASKED = Surface(masks=(Mask(((0.1, 0.1), (0.9, 0.1), (0.5, 0.9)), 4.0),))


class Wall:
    """A wall clock the test moves."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def macs(tmp_path):
    root, one, two = tmp_path / "Drive", tmp_path / "one", tmp_path / "two"
    for d in (root, one, two):
        d.mkdir()
    return root, one, two


def _file(root) -> dict:
    return json.loads((root / FILE).read_text())


def test_a_display_with_no_row_has_no_surface(macs):
    root, one, _ = macs
    s = SurfaceList(root, one)
    assert s.get("TV") is NONE and s.get("") is NONE
    assert not (root / FILE).exists()


def test_a_choice_reaches_the_file_and_the_other_mac(macs):
    root, one, two = macs
    a = SurfaceList(root, one, wall=Wall())
    a.set("EPSON", PINNED)
    a.sync()
    doc = _file(root)
    assert doc["schema"] == SCHEMA and "EPSON" in doc["displays"]
    b = SurfaceList(root, two)
    assert b.get("EPSON") == PINNED


def test_the_later_choice_wins_on_both_macs(macs):
    root, one, two = macs
    wa, wb = Wall(1000.0), Wall(2000.0)
    a, b = SurfaceList(root, one, wall=wa), SurfaceList(root, two, wall=wb)
    a.set("EPSON", PINNED)
    b.set("EPSON", MASKED)                     # later, by its clock
    a.sync()
    b.sync()
    a.sync()
    assert a.get("EPSON") == MASKED and b.get("EPSON") == MASKED
    assert _file(root)["displays"]["EPSON"]["at"] == pytest.approx(2000.0)


def test_a_choice_is_later_than_the_row_it_replaces_whatever_the_clock_says(macs):
    root, one, _ = macs
    w = Wall(5000.0)
    s = SurfaceList(root, one, wall=w)
    s.set("EPSON", PINNED)
    w.t = 10.0                                  # the clock went back
    s.set("EPSON", MASKED)
    assert s.rows["EPSON"]["at"] > 5000.0


def test_the_first_of_a_pair_is_the_lone_displays_row(macs):
    root, one, _ = macs
    s = SurfaceList(root, one)
    s.set("TV", PINNED)
    assert s.get("TV #1") == PINNED and s.get("TV #2") is NONE


def test_a_file_that_cant_be_read_is_never_written_over(macs):
    root, one, _ = macs
    (root / FILE).write_text('{"schema": "surfaces/9", "displays": {}}')
    s = SurfaceList(root, one)
    s.set("EPSON", PINNED)
    s.sync()
    assert "could not be read" in s.said
    assert json.loads((root / FILE).read_text())["schema"] == "surfaces/9"
    assert s.get("EPSON") == PINNED              # the choice stands, in memory and the copy
    assert "EPSON" in json.loads((one / COPY).read_text())["displays"]


def test_the_library_away_runs_on_this_macs_copy_and_carries_it_over(tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    root.mkdir()
    home.mkdir()
    s = SurfaceList(root, home)
    s.set("EPSON", PINNED)
    s.close()
    root.rmdir()                                # the Drive unmounted
    away = SurfaceList(root, home)
    assert away.get("EPSON") == PINNED
    away.set("EPSON", MASKED)
    away.sync()
    assert "isn't there" in away.said
    root.mkdir()                                # back
    away.sync()
    assert away.said == "" and _file(root)["displays"]["EPSON"]["masks"]


def test_a_row_with_a_bad_part_is_said_once_and_the_rest_shows(macs):
    root, one, _ = macs
    bad = {"on": True, "at": 1.0, "slices": [{"dst": [[0, 0], [1, 0], [0, 1], [1, 1]]}],
           "masks": []}
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {"EPSON": bad}}))
    notes: list[str] = []
    s = SurfaceList(root, one, notes=notes)
    assert s.get("EPSON").identity
    s.get("EPSON")
    assert sum("slice 1 left out" in n for n in notes) == 1


def test_open_takes_the_library_config_toml_names(macs):
    root, one, _ = macs
    s = L.SurfaceList.open({"library": {"path": str(root)}}, one)
    assert s.path == root / FILE and not s.local_only


def test_the_other_macs_row_landing_drops_the_editors_draft_and_keeps_its_slice_inside(macs):
    root, one, two = macs
    a, b = SurfaceList(root, one, wall=Wall(1000.0)), SurfaceList(root, two, wall=Wall(2000.0))
    a.set("EPSON", Surface(slices=(Slice(), Slice(), Slice())))
    a.sync()
    b.sync()
    a.editing = Editing("EPSON", slice=2, draft=PINNED)
    b.set("EPSON", Surface(slices=(Slice(), Slice())))      # the other Mac removes one
    b.sync()
    a.sync()
    assert len(a.get("EPSON").slices) == 2
    assert a.editing.draft is None and a.editing.slice == 1
    a.editing.draft = PINNED
    a.sync()                                           # nothing new: the draft stands
    assert a.editing.draft == PINNED


def test_the_rows_as_the_meta_stack_holds_them_are_put_back_chosen_later(macs):
    root, one, _ = macs
    s = SurfaceList(root, one, wall=Wall(1000.0))
    s.set("EPSON", PINNED)
    kept = L.Kept(s)
    held = kept.doc()
    assert held == {"EPSON": PINNED}
    s.set("EPSON", NONE)
    s.set("TV", PINNED)
    at = s.row("EPSON")["at"]
    kept.put(held)
    assert s.get("EPSON") == PINNED and s.get("TV") == NONE
    assert s.row("EPSON")["at"] > at, "a restore is a choice of its own, later than the row"
    assert kept.doc() == {"EPSON": PINNED, "TV": NONE}


def _one_row() -> dict:
    """A display's row as a `surfaces/1` file holds it: no slice name, on or feather."""
    return {"on": True, "at": 1.0, "masks": [],
            "slices": [{"src": [[0, 0], [1, 0], [1, 1], [0, 1]], "dst": [list(p) for p in PIN]}]}


@pytest.mark.parametrize("schema", ["surfaces/1", "surfaces/2"])
def test_an_older_file_is_refused_in_words_and_never_written_over(macs, schema):
    root, one, _ = macs
    old = json.dumps({"schema": schema, "displays": {"EPSON": _one_row()}})
    (root / FILE).write_text(old)
    s = SurfaceList(root, one)
    assert s.get("EPSON") is NONE
    s.set("TV", PINNED)
    s.sync()
    assert "could not be read" in s.said and f"{schema} is an older schema" in s.said
    assert "tools/migrate_library.py" in s.said
    assert (root / FILE).read_text() == old
    assert [p.name for p in root.iterdir()] == [FILE]
    assert s.get("TV") == PINNED                          # the choice stands, on this Mac


@pytest.mark.parametrize("schema", ["surfaces/1", "surfaces/2"])
def test_this_macs_older_copy_is_neither_used_nor_written_over(tmp_path, schema):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()                                       # no library: the copy is all there is
    old = json.dumps({"schema": schema, "displays": {"EPSON": _one_row()}})
    (home / COPY).write_text(old)
    s = SurfaceList(root, home)
    assert s.get("EPSON") is NONE
    assert any(f"{COPY}: {schema} is an older schema" in n for n in s.notes)
    s.set("EPSON", PINNED)
    s.sync()
    s.close()
    assert (home / COPY).read_text() == old
    assert [p.name for p in home.iterdir()] == [COPY]


@pytest.mark.parametrize(("schema", "older"), [("surfaces/1", ()), ("surfaces/2", ("surfaces/1",))])
def test_an_older_build_never_writes_over_a_surfaces_3_file(macs, monkeypatch, schema, older):
    root, one, two = macs
    new = SurfaceList(root, one)
    new.set("EPSON", WARPED)
    new.sync()
    written = (root / FILE).read_text()
    monkeypatch.setattr(L, "SCHEMA", schema)              # the older build's reader and writer
    monkeypatch.setattr(L.surfaces, "OLDER", older)
    older_build = SurfaceList(root, two)
    older_build.set("TV", PINNED)
    older_build.sync()
    assert "could not be read" in older_build.said and "surfaces/3" in older_build.said
    assert (root / FILE).read_text() == written


WARPED = Surface(slices=(warped(Slice(dst=PIN, name="column"), 5, 3),))


def test_a_newer_file_cant_be_read_and_is_never_written_over(macs):
    root, one, _ = macs
    (root / FILE).write_text('{"schema": "surfaces/4", "displays": {}}')
    s = SurfaceList(root, one)
    s.set("TV", WARPED)
    s.sync()
    assert "could not be read" in s.said and "surfaces/4" in s.said
    assert json.loads((root / FILE).read_text())["schema"] == "surfaces/4"


def test_an_edit_is_refused_while_neither_file_could_keep_it(macs):
    root, one, _ = macs
    old = json.dumps({"schema": "surfaces/2", "displays": {"EPSON": _one_row()}})
    (root / FILE).write_text(old)
    (one / COPY).write_text(old)
    s = SurfaceList(root, one)
    why = s.refusal()
    assert why.startswith("Surfaces can't be edited: surfaces.last.json: surfaces/2 is an older")
    assert "tools/migrate_library.py" in why
    assert s.set("TV", PINNED) is False and s.get("TV") is NONE
    s.sync()
    s.close()
    assert (root / FILE).read_text() == old == (one / COPY).read_text()
    # the shared file current: it keeps the edit, so the edit stands
    (root / FILE).write_text(json.dumps({"schema": SCHEMA, "displays": {}}))
    s = SurfaceList(root, one)
    assert s.refusal() == "" and s.set("TV", PINNED) is True
    s.sync()
    assert "TV" in _file(root)["displays"] and (one / COPY).read_text() == old
