"""The surface rows: one per display in the shared surfaces.json, the later choice winning
on both Macs, this Mac's copy while the library is away, a file that can't be read never
written over, a surfaces/1 file read and backed up before its first rewrite, and a build
that reads only an older schema leaving a newer file alone."""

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


def test_the_other_macs_row_landing_drops_the_editors_selection(macs):
    root, one, two = macs
    tri = Mask(((0.1, 0.1), (0.3, 0.1), (0.2, 0.3)))
    a, b = SurfaceList(root, one, wall=Wall(1000.0)), SurfaceList(root, two, wall=Wall(2000.0))
    a.set("EPSON", Surface(masks=(tri, tri, tri)))
    a.sync()
    b.sync()
    a.editing = Editing("EPSON", mode="masks", picked=("point", 1, 0), adding=((0.5, 0.5),))
    b.set("EPSON", Surface(masks=(tri, tri)))           # the other Mac removes one
    b.sync()
    a.sync()
    assert len(a.get("EPSON").masks) == 2
    assert a.editing.picked == () and a.editing.adding is None
    a.editing.picked = ("point", 0, 0)
    a.sync()                                           # nothing new: the selection stands
    assert a.editing.picked == ("point", 0, 0)


def _one_row() -> dict:
    """A display's row as a build that writes `surfaces/1` wrote it: no slice name, on or
    feather."""
    return {"on": True, "at": 1.0, "masks": [],
            "slices": [{"src": [[0, 0], [1, 0], [1, 1], [0, 1]], "dst": [list(p) for p in PIN]}]}


def test_a_surfaces_1_file_reads_and_its_first_rewrite_keeps_it_as_a_backup(macs):
    root, one, _ = macs
    old = json.dumps({"schema": "surfaces/1", "displays": {"EPSON": _one_row(),
                                                           "TV": {**_one_row(), "at": 2.0}}})
    (root / FILE).write_text(old)
    s = SurfaceList(root, one, wall=Wall(5000.0))
    (sl,) = s.get("EPSON").slices
    assert sl == Slice(dst=PIN) and (sl.name, sl.on, sl.feather) == ("", True, 0.0)
    s.sync()
    assert _file(root)["schema"] == "surfaces/1"          # read, nothing chosen: left as it is
    s.set("EPSON", Surface(slices=(Slice(dst=PIN, name="top", feather=3.0),)))
    s.sync()
    doc = _file(root)
    assert doc["schema"] == SCHEMA == "surfaces/3"
    assert doc["displays"]["EPSON"]["slices"][0]["name"] == "top"
    assert SurfaceList(root, one).get("TV") == PINNED     # the other row came through
    assert (root / f"{FILE}.bak-v1").read_text() == old
    s.set("EPSON", PINNED)
    s.sync()
    assert sorted(p.name for p in root.glob(f"{FILE}.bak*")) == [f"{FILE}.bak-v1"]


def test_this_macs_surfaces_1_copy_reads(macs):
    root, one, _ = macs
    (one / COPY).write_text(json.dumps({"schema": "surfaces/1", "displays": {"EPSON": _one_row()}}))
    s = SurfaceList(root, one)
    assert s.get("EPSON") == PINNED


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


def test_a_surfaces_1_file_whose_backup_cant_be_made_is_not_written_over(macs, monkeypatch):
    root, one, _ = macs
    old = json.dumps({"schema": "surfaces/1", "displays": {"EPSON": _one_row()}})
    (root / FILE).write_text(old)
    monkeypatch.setattr(L.sharedfile, "backup", lambda path, version: None)
    s = SurfaceList(root, one)
    s.set("EPSON", MASKED)
    s.sync()
    assert (root / FILE).read_text() == old
    assert "not written" in s.said and "backup" in s.said
    assert s.get("EPSON") == MASKED


def test_this_macs_surfaces_1_copy_is_backed_up_before_its_first_rewrite_with_the_library_away(
        tmp_path):
    root, home = tmp_path / "Drive", tmp_path / "home"
    home.mkdir()                                       # no library: the copy is all there is
    old = json.dumps({"schema": "surfaces/1", "displays": {"EPSON": _one_row()}})
    (home / COPY).write_text(old)
    s = SurfaceList(root, home)
    assert s.get("EPSON") == PINNED
    s.sync()
    s.close()                                          # no edit: launched and quit
    assert (home / f"{COPY}.bak-v1").read_text() == old
    assert json.loads((home / COPY).read_text())["schema"] == SCHEMA
    s2 = SurfaceList(root, home)
    s2.close()
    assert sorted(p.name for p in home.glob(f"{COPY}.bak*")) == [f"{COPY}.bak-v1"]


WARPED = Surface(slices=(warped(Slice(dst=PIN, name="column"), 5, 3),))


def test_a_surfaces_2_file_reads_and_its_first_rewrite_keeps_it_as_a_backup(macs):
    root, one, two = macs
    row = {**_one_row(), "slices": [{**_one_row()["slices"][0], "name": "top", "on": False,
                                     "feather": 4.0}]}
    old = json.dumps({"schema": "surfaces/2", "displays": {"EPSON": row}})
    (root / FILE).write_text(old)
    s = SurfaceList(root, one, wall=Wall(5000.0))
    (sl,) = s.get("EPSON").slices
    assert sl == Slice(dst=PIN, name="top", on=False, feather=4.0) and sl.grid is None
    s.sync()
    assert (root / FILE).read_text() == old               # read, nothing chosen: left as it is
    s.set("TV", WARPED)
    s.sync()
    doc = _file(root)
    assert doc["schema"] == SCHEMA
    assert doc["displays"]["TV"]["slices"][0]["grid"]["cols"] == 5
    assert doc["displays"]["EPSON"] == row                # the older row came through as it was
    assert (root / f"{FILE}.bak-v2").read_text() == old
    other = SurfaceList(root, two)
    assert other.get("TV") == WARPED and other.get("EPSON") == s.get("EPSON")


def test_a_newer_file_cant_be_read_and_is_never_written_over(macs):
    root, one, _ = macs
    (root / FILE).write_text('{"schema": "surfaces/4", "displays": {}}')
    s = SurfaceList(root, one)
    s.set("TV", WARPED)
    s.sync()
    assert "could not be read" in s.said and "surfaces/4" in s.said
    assert json.loads((root / FILE).read_text())["schema"] == "surfaces/4"
