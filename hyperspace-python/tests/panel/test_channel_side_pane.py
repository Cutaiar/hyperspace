"""A channel node's side pane is its whole editor: the picture, the bin, the
library as a picker for one cell, the transport and its sound."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.loadable import have_channels
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import graph as G
from hyperspace import graphview, ui_client, ui_graph, ui_media
from hyperspace.media.folder import Entry

CLIP = "shared:loops/tunnel.mp4"


class Folder:
    """The media folder's face the library reads: one shared clip, Add file."""

    def __init__(self):
        self.entries = (Entry(CLIP, None, "video", 1, 1.0, "", "ready"),)
        self.changed = 1
        self.shared = "/shared"
        self.added: list[str] = []

    def thumb(self, sid):
        return None

    def add_file(self, path):
        self.added.append(f"file:{path}")
        return f"file:{path}"


@pytest.fixture()
def side(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        have_channels(r, "ab")
        r.panel.media = type("M", (), {"folder": Folder(), "state": r.reg.media})()
        d = Driver(step=lambda: frame(r.panel))
        d.record(monkeypatch.setattr)
        imgui.get_io().display_size = imgui.ImVec2(1600, 2400)    # the whole pane in view
        frame(r.panel, "graph")                       # the pane's view: the selection
        ui_graph.select_node(r.panel, "channel.b")
        d.run(d.wait(4))
        yield r, d


def test_a_selected_channel_draws_its_bin_and_watches_only_itself(side):
    r, _ = side
    st = ui_media._state(r.panel)
    assert {k for k in st["rects"] if k[0] == "cell"} == {("cell", "b", i) for i in range(16)}
    assert r.deck.renderer is None or r.deck.renderer.media_watch == {"b"}
    n = graphview.VNode("render:channel.b", "channel", "Channel B")
    assert ui_graph.home_page(n) is None                 # no "open on media": this is it


def test_an_empty_cell_opens_the_picker_and_a_pick_lands_there_cued(side):
    r, d = side
    media = r.reg.media
    d.run(d.click("cell.b.5"), d.wait(4))     # the picker comes up into view
    st = ui_media._state(r.panel)
    assert st["target"] == ("b", 5)
    d.run(d.click(f"item.{CLIP}"), d.wait(2))
    assert media.channels["b"].bin[5] == CLIP
    assert r.reg["channel.b.slot"].value == 5
    assert st["target"] is None and st["pick"] is None
    assert media.channels["a"].bin == [None] * 16


def test_a_full_cell_cues_and_its_menu_empties_it(side):
    r, d = side
    media = r.reg.media
    media.assign("b", 2, CLIP)
    d.run(d.click("cell.b.2"), d.wait(2))
    assert r.reg["channel.b.slot"].value == 2
    d.run(d.click("cell.b.2", button=1), d.wait(2))
    d.run(d.click("media.cell.b.empty"), d.wait(2))
    assert media.channels["b"].bin[2] is None


def test_a_drop_with_no_channel_makes_one(tmp_path):
    from PIL import Image

    png = tmp_path / "x.png"
    Image.new("RGB", (4, 4)).save(png)
    with build_rig(tmp_path / "rig") as r:
        bare = G.read_graph({"frame": "wired"})
        r.loaded_patch.graph.land(bare, bare.to_json())
        assert list(r.reg.media.channels) == []
        r.panel.media = type("M", (), {"folder": Folder(), "state": r.reg.media})()
        assert ui_media.intake(r.panel, [str(png)]) == ui_media.MAKING_CHANNEL
        ui_client.frame(r.panel)                     # the channel lands in the next slot
        assert list(r.reg.media.channels) == ["a"]
        ui_client.frame(r.panel)                     # …and the drop in the one after
        assert r.reg.media.channels["a"].bin[0] == f"file:{png}"


def test_a_row_pressed_and_dragged_off_puts_nothing_in_the_cell(side):
    r, d = side
    media = r.reg.media
    d.run(d.click("cell.b.5"), d.wait(4))     # the picker comes up into view
    d.run(d.move(f"item.{CLIP}"), d.press(True), d.move((5.0, 5.0)), d.press(False),
          d.wait(2))
    assert media.channels["b"].bin[5] is None
    assert ui_media._state(r.panel)["pick"] is None


def test_cancel_and_the_cell_itself_close_the_picker_and_the_cell_stays_empty(side):
    r, d = side
    st = ui_media._state(r.panel)
    d.run(d.click("cell.b.5"), d.wait(4))
    assert ui_media.picking(st, "b") == 5
    d.run(d.click(ui_media.PICK_CANCEL), d.wait(2))
    assert st["target"] is None
    d.run(d.click("cell.b.5"), d.wait(4), d.click("cell.b.5"), d.wait(2))
    assert st["target"] is None
    assert r.reg.media.channels["b"].bin[5] is None


def test_the_controls_fold_to_a_line_while_a_cell_is_picked_for(side):
    _, d = side
    assert "channel.b.rate" in d.rects and "channel.b.loop" in d.rects
    d.run(d.click("cell.b.5"), d.wait(4))
    assert "channel.b.rate" not in d.rects and "channel.b.loop" not in d.rects
    assert ui_media.HOLD.format(c="b") in d.rects and "channel.b.pos" in d.rects
    d.run(d.click(ui_media.PICK_CANCEL), d.wait(2))
    assert "channel.b.rate" in d.rects


def test_a_picker_row_says_the_cell_that_already_holds_it(side, monkeypatch):
    r, d = side
    r.reg.media.assign("b", 2, CLIP)
    said: list[dict] = []
    row = ui_media._row
    monkeypatch.setattr(ui_media, "_row", lambda panel, st, it, wants: (
        said.append(dict(st["placed"])), row(panel, st, it, wants)))
    d.run(d.click("cell.b.5"), d.wait(4))
    assert said[-1] == {CLIP: "in B3"}


def test_hold_stops_the_channel_and_again_plays_on_at_the_rate_it_had(side):
    r, d = side
    rate = r.reg["channel.b.rate"]
    rate.set(2.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 0.0 and ui_media.held(r.panel, "b")
    d.run(d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 2.0


def test_a_channel_held_by_its_rate_plays_on_at_one(side):
    r, d = side
    rate = r.reg["channel.b.rate"]
    rate.set(0.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 1.0


def test_a_press_on_the_position_track_scrubs_to_where_it_is(side):
    r, d = side
    st = ui_media._state(r.panel)
    x0, y0, x1, y1 = st["rects"][("pos", "b")]
    at = (x0 + (x1 - x0) * 0.75, (y0 + y1) / 2)
    d.run(d.move(at), d.press(True), d.wait(2), d.press(False), d.wait(2))
    assert r.reg["channel.b.pos"].value == pytest.approx(0.75, abs=0.02)


def test_where_a_source_lives_is_said_in_the_panes_words():
    assert ui_media.where("shared:loops/tunnel.mp4") == "shared / loops"
    assert ui_media.where("shared:logo.png") == "shared"
    assert ui_media.where("local:take.mp4") == ui_media.where("file:/tmp/x.png") == "this Mac"
    assert ui_media.where("ndi:Booth Mac") == "ndi"


def test_escape_closes_the_picker_and_the_channel_stays_selected(side):
    r, d = side
    st = ui_media._state(r.panel)
    d.run(d.click("cell.b.5"), d.wait(4), d.key(imgui.Key.escape), d.wait(2))
    assert st["target"] is None
    assert "cell.b.5" in d.rects                    # the pane still stands
    assert r.reg.media.channels["b"].bin[5] is None


def test_a_picker_whose_pane_went_away_is_closed_when_the_channel_is_next_shown(side):
    r, d = side
    st = ui_media._state(r.panel)
    d.run(d.click("cell.b.5"), d.wait(4))
    ui_graph.select_node(r.panel, "channel.a")
    d.run(d.wait(3))
    ui_graph.select_node(r.panel, "channel.b")
    d.run(d.wait(3))
    assert st["target"] is None and "channel.b.rate" in d.rects


def test_a_rate_moved_by_another_hand_while_held_is_not_gone_back_to(side):
    r, d = side
    rate = r.reg["channel.b.rate"]
    rate.set(2.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    rate.set(0.5)
    d.run(d.wait(2))
    rate.set(0.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 1.0
