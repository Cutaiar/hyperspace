"""The surface rows: one per display in the shared surfaces.json, the later choice winning
on both Macs, this Mac's copy while the library is away, and a file that can't be read
never written over."""

from __future__ import annotations

import json

import pytest

from hyperspace import surfacelist as L
from hyperspace.surfacelist import COPY, FILE, SCHEMA, Editing, SurfaceList
from hyperspace.surfaces import NONE, Mask, Slice, Surface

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
