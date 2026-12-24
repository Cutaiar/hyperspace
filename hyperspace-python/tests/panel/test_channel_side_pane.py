"""A channel node's side pane is its whole editor: the picture, the bin, the
library as a picker for one cell, the transport and its sound."""

from __future__ import annotations

import pytest
from support.loadable import have_channels
from support.ui_shell import build_rig, frame
from support.wire import heard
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
    d.run(d.click("cell.b.5"), d.wait(2))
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
        heard(ui_client.of(r.panel), lambda: ui_media._heard(r.panel))    # what a drop reads, in
        assert ui_media.intake(r.panel, [str(png)]) == ui_media.MAKING_CHANNEL
        ui_client.frame(r.panel)                     # the channel lands in the next slot
        assert list(r.reg.media.channels) == ["a"]
        ui_client.frame(r.panel)                     # …and the drop in the one after
        assert r.reg.media.channels["a"].bin[0] == f"file:{png}"


def test_a_row_pressed_and_dragged_off_puts_nothing_in_the_cell(side):
    r, d = side
    media = r.reg.media
    d.run(d.click("cell.b.5"), d.wait(2))
    d.run(d.move(f"item.{CLIP}"), d.press(True), d.move((5.0, 5.0)), d.press(False),
          d.wait(2))
    assert media.channels["b"].bin[5] is None
    assert ui_media._state(r.panel)["pick"] is None
