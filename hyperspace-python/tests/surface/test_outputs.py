"""The OUTPUT page's read and the picture a port shows, picked by name:
each output's block in words, the outputs the status line names black, what a
picture combo offers, and ``picture`` landing through the edit layer as one
undo step on the graph."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import graphview, surface, undo
from hyperspace.outputs import Switches
from hyperspace.surface import Batch, ClientsDevice, Command


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.api.output = r.output
    r.slots = [NS(n=n, name=name, opened=True, missing="", error="", size=(1280, 720),
                  switches=Switches())
               for n, name in ((1, "glass"), (2, "projector"))]
    r.api.outputs = r.slots
    r.cd = ClientsDevice(r.api)
    _frame(r, SETTLE)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *cmds, **kw):
    got = []
    r.cd.send(c, Batch(c.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _doc(r):
    return r.loaded_patch.graph.doc


def _pick(port: str, show: str) -> Command:
    return Command("picture", port, {"show": show})


def test_the_page_reads_each_output_in_words(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    got = rig.api.outputs_page(panel)
    assert got["window"] == {"allowed": rig.output.allowed, "gated": rig.output.GATED,
                             "error": ""}
    assert got["master"] == 1.0 and got["pace"] == 1 and got["frame"] == [1280, 720]
    assert got["all"]["port"] == "output.all.image" and got["all"]["shows"].startswith("shows: ")
    assert [o["n"] for o in got["outputs"]] == [1, 2]
    one = got["outputs"][0]
    assert one["port"] == "output.1.image" and one["title"] == "glass"
    assert one["shows"].startswith("shows: ") and one["black"] == ""
    # a window muted is black for "nothing"; one that did not open says why, no words
    rig.slots[1].switches = Switches(picture=False)
    rig.slots[0].opened, rig.slots[0].missing = False, "screen 1 is not connected"
    got = rig.api.outputs_page(panel)
    one, two = got["outputs"]
    assert not one["drawn"] and one["missing"] == "screen 1 is not connected" and "shows" not in one
    assert two["black"] == "nothing" and two["words"] == "black — its picture is muted"
    assert rig.api.black_outputs(panel) == [2]
    # with no output drawn or missing the config still lists them, and All outputs' block stays
    rig.slots[0].missing = ""
    rig.slots[1].opened = False
    got = rig.api.outputs_page(panel)
    assert got["outputs"] == [] and got["listed"] == 2 and got["all"]["shows"]


def test_the_page_reads_whether_this_mac_has_displays_rows(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    rig.api.display_rows = None
    rig.deck.__dict__["displays"] = None
    assert rig.api.outputs_page(panel)["displays"] is False
    rig.api.display_rows = object()            # the app's rows: fullscreen is a display's
    assert rig.api.outputs_page(panel)["displays"] is True


def test_the_reads_are_the_panels_alone(rig):
    t = rig.api.hello("telephone")
    for got in (rig.api.outputs_page(t), rig.api.black_outputs(t),
                rig.api.picture_choices(t, "output.1.image")):
        assert isinstance(got, surface.Refusal) and got.code == "role"


def test_a_combo_offers_its_ports_picks_by_name_and_words(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    got = rig.api.picture_choices(panel, "output.2.image")
    names = [n for n, _ in got["choices"]]
    assert names[:2] == [graphview.AS_ALL, graphview.NOTHING] and "scene" in names
    assert got["now"] in names
    assert dict(got["choices"])["scene"] == graphview.label_of("scene")
    bad = rig.api.picture_choices(panel, "acid.1.image")
    assert isinstance(bad, surface.Refusal) and bad.code == "bad-value"


def test_a_pick_lands_the_port_as_one_step_that_undoes_whole(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    before = _doc(rig)
    got = _send(rig, panel, _pick("output.1.image", "scene"), label="show the scene")
    assert got.ok, got.refusal
    assert {"from": "scene", "to": "output.1.image"} in _doc(rig)["wires"]
    assert got.results[0]["said"]
    assert rig.api.picture_choices(panel, "output.1.image")["now"] == "scene"
    _frame(rig, SETTLE)
    assert labels(rig)[-1] == "panel: show the scene"
    rig.undo.undo()
    assert _doc(rig) == before
    # "nothing" on a window is its ground
    assert _send(rig, panel, _pick("output.2.image", graphview.NOTHING)).ok
    assert {"from": "ground", "to": "output.2.image"} in _doc(rig)["wires"]
    assert rig.api.outputs_page(panel)["outputs"][1]["shows"] == "shows: nothing — its ground"


def test_a_pick_no_port_offers_or_no_picture_port_is_refused_and_lands_nothing(rig):
    panel = rig.api.hello("panel", role=surface.PANEL)
    before = _doc(rig)
    for cmd in (_pick("output.1.image", "nope.3"), _pick("acid.1.image", "scene"),
                _pick("output.1.hands", "scene")):
        got = _send(rig, panel, cmd)
        assert not got.ok and got.refusal.code == "bad-value", cmd
    assert _doc(rig) == before
    now = rig.api.picture_choices(panel, "output.1.image")["now"]
    got = _send(rig, panel, _pick("output.1.image", now))
    assert not got.ok and got.refusal.code == "refused"
    assert got.refusal.words == f"output.1.image shows {now!r} already"
    assert _doc(rig) == before


def test_a_performer_never_picks_an_outputs_picture(rig):
    t = rig.api.hello("telephone")
    before = _doc(rig)
    for port in ("output.1.image", "output.all.image"):
        got = _send(rig, t, _pick(port, "scene"))
        assert not got.ok and got.refusal.code == "meta"
    assert _doc(rig) == before


def test_a_pick_names_its_picture_in_words():
    assert Command.from_json({"verb": "picture", "id": "output.1.image", "show": 3}).words == (
        "picture output.1.image takes show as words, not 3")
    assert Command.from_json({"verb": "picture", "id": "output.1.image"}).words == (
        "picture output.1.image needs show")
