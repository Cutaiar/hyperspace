"""The surface rows: one per display in this Mac's store (``devices.surfaces``), each choice
later than the row it replaces, written once it has stood and read back on the next launch,
a row with a bad part said once, and the meta stack's rows put back as choices of their own."""

from __future__ import annotations

import pytest

from hyperspace import machinestore
from hyperspace import surfacelist as L
from hyperspace.surfacelist import KEY, Editing, SurfaceList
from hyperspace.surfaces import NONE, SCHEMA, Mask, Slice, Surface, warped

PIN = ((0.05, 0.1), (0.9, 0.02), (0.97, 0.95), (0.02, 0.88))
PINNED = Surface(slices=(Slice(dst=PIN),))
MASKED = Surface(masks=(Mask(((0.1, 0.1), (0.9, 0.1), (0.5, 0.9)), 4.0),))
WARPED = Surface(slices=(warped(Slice(dst=PIN, name="column"), 5, 3),))


class Wall:
    """A wall clock the test moves."""

    def __init__(self, t: float = 1000.0):
        self.t = t

    def __call__(self) -> float:
        return self.t


@pytest.fixture
def home(tmp_path):
    d = tmp_path / "home"
    d.mkdir()
    return d


def _stored(home) -> dict:
    return machinestore.read(home, machinestore.DEVICES).get(KEY, {})


def test_a_display_with_no_row_has_no_surface(home):
    s = SurfaceList(home)
    assert s.get("TV") is NONE and s.get("") is NONE
    s.close()
    assert _stored(home) == {}


def test_a_choice_reaches_this_macs_store_and_the_next_launch(home):
    a = SurfaceList(home, wall=Wall())
    a.set("EPSON", WARPED)
    a.sync()
    assert "EPSON" in _stored(home)
    assert SurfaceList(home).get("EPSON") == WARPED


def test_the_store_keeps_the_other_namespaces_and_device_keys(home):
    machinestore.write(home, machinestore.DEVICES, {"kinect": {"serial": "1"}})
    s = SurfaceList(home)
    s.set("EPSON", PINNED)
    s.close()
    assert machinestore.read(home, machinestore.DEVICES)["kinect"] == {"serial": "1"}


def test_a_choice_is_later_than_the_row_it_replaces_whatever_the_clock_says(home):
    w = Wall(5000.0)
    s = SurfaceList(home, wall=w)
    s.set("EPSON", PINNED)
    w.t = 10.0                                  # the clock went back
    s.set("EPSON", MASKED)
    assert s.rows["EPSON"]["at"] > 5000.0


def test_the_first_of_a_pair_is_the_lone_displays_row(home):
    s = SurfaceList(home)
    s.set("TV", PINNED)
    assert s.get("TV #1") == PINNED and s.get("TV #2") is NONE


def test_nothing_is_written_until_the_choice_has_stood(home):
    t = [0.0]
    s = SurfaceList(home, clock=lambda: t[0])
    s.set("EPSON", PINNED)
    s.look()
    assert _stored(home) == {}
    t[0] = 60.0
    s.look()
    s.close()
    assert "EPSON" in _stored(home)


def test_a_row_with_a_bad_part_is_said_once_and_the_rest_shows(home):
    bad = {"on": True, "at": 1.0, "slices": [{"dst": [[0, 0], [1, 0], [0, 1], [1, 1]]}],
           "masks": []}
    machinestore.write(home, machinestore.DEVICES, {KEY: {"EPSON": bad}})
    notes: list[str] = []
    s = SurfaceList(home, notes=notes)
    assert s.get("EPSON").identity
    s.get("EPSON")
    assert sum("slice 1 left out" in n for n in notes) == 1


def test_open_reads_this_macs_store(home):
    machinestore.write(home, machinestore.DEVICES, {KEY: {"EPSON": L.surfaces.row_of(PINNED, 1.0)}})
    cfg: dict = {}
    s = L.SurfaceList.open(cfg, home)
    assert s.get("EPSON") == PINNED and s.notes is cfg["notes"] and s.said == ""


def test_an_edit_is_never_refused(home):
    s = SurfaceList(home)
    assert s.refusal() == "" and s.set("TV", PINNED) is True


def test_the_rows_are_this_macs_alone_so_nothing_lands(home):
    s = SurfaceList(home)
    s.set("EPSON", PINNED)
    assert s.landed() == {}


def test_the_editors_draft_shows_on_its_display_alone(home):
    s = SurfaceList(home)
    s.set("EPSON", Surface(slices=(Slice(), Slice())))
    s.editing = Editing("EPSON", testcard=True, slice=1, draft=PINNED)
    assert s.shown("EPSON")[:2] == (PINNED, True)
    assert s.shown("TV") == (NONE, False, ())


def test_an_editor_not_drawn_since_the_last_look_is_closed(home):
    s = SurfaceList(home)
    s.editing = Editing("EPSON")
    s.look()
    assert s.editing is not None
    s.look()
    assert s.editing is None


def test_the_rows_as_the_meta_stack_holds_them_are_put_back_chosen_later(home):
    s = SurfaceList(home, wall=Wall(1000.0))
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
    assert kept.refuses() is None


def test_a_write_that_fails_is_said_and_the_choice_stands(home):
    s = SurfaceList(home)
    (home / machinestore.FILE).mkdir()           # the store can't be written
    s.set("EPSON", PINNED)
    s.close()
    assert "not saved" in s.said and s.get("EPSON") == PINNED
    assert any("a surface just chosen is lost" in n for n in s.notes)


def test_the_rows_are_the_current_schemas(home):
    s = SurfaceList(home)
    s.set("EPSON", WARPED)
    s.close()
    row = _stored(home)["EPSON"]
    assert L.surfaces.read(row)[0] == WARPED and SCHEMA == "surfaces/3"
