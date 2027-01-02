"""A channel node's side pane is its whole editor: the picture, the bin, the
library as a picker for one cell, the transport and its sound."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.loadable import have_channels
from support.ui_shell import build_rig, frame
from support.wire import heard
from ui_driver import Driver

from hyperspace import graph as G
from hyperspace import graphview, ui, ui_client, ui_graph, ui_media, undo
from hyperspace.media.folder import Entry
from hyperspace.media.spec import POS_LATCH
from hyperspace.routing import Bindings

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
        heard(ui_client.of(r.panel), lambda: ui_media._heard(r.panel))    # what a drop reads, in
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


def test_a_pane_state_from_before_a_reload_draws_a_playing_channel(side):
    r, d = side
    st = ui_media._state(r.panel)
    for k in ("held", "target", "placed"):
        del st[k]
    r.reg["channel.b.rate"].set(1.0)
    d.run(d.wait(3))
    assert st["held"] == {} and st["target"] is None and "channel.b.rate" in d.rects
    d.run(d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert r.reg["channel.b.rate"].value == 0.0


def test_play_undone_holds_again_and_the_next_play_goes_back_to_the_rate_held_at(side):
    r, d = side
    rate = r.reg["channel.b.rate"]
    u = undo.Undo(r.reg, Bindings([]), banks=dict)
    undo.install(u)
    t = [0.0]

    def settle():
        d.run(d.wait(2))
        for _ in range(3):
            t[0] += 1.0
            u.tick(t[0])
    try:
        rate.set(-2.0)
        settle()
        d.run(d.click(ui_media.HOLD.format(c="b")))
        settle()
        d.run(d.click(ui_media.HOLD.format(c="b")))
        settle()
        assert rate.value == -2.0
        assert u.undo()
        settle()
        assert rate.value == 0.0
        d.run(d.click(ui_media.HOLD.format(c="b")))
        settle()
        assert rate.value == -2.0
    finally:
        undo.install(None)


def test_a_rate_held_on_one_deck_is_not_played_on_another(side, monkeypatch):
    r, d = side
    rate = r.reg["channel.b.rate"]
    rate.set(-2.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    client = ui_client.of(r.panel)
    monkeypatch.setattr(type(client), "deck_number", lambda self: 2)
    d.run(d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 1.0
    monkeypatch.undo()
    rate.set(0.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == -2.0


def test_a_hold_a_route_keeps_moving_is_not_shown_as_held(side, monkeypatch):
    r, d = side
    r.reg["channel.b.rate"].set(0.0)
    d.run(d.wait(2))
    real = type(r.panel)._view

    def view(panel, pid):
        v = real(panel, pid)
        if pid == "channel.b.rate":
            return ui_client.ParamView(v.rec, {**v.e, "modulated": True, "eff": 0.9})
        return v
    monkeypatch.setattr(type(r.panel), "_view", view)
    chips, tips = [], []
    real_chip = ui.icon_chip
    monkeypatch.setattr(ui, "icon_chip", lambda label, icon, lit=False: (
        chips.append((label, lit)), real_chip(label, icon, lit))[1])
    monkeypatch.setattr(ui, "tooltip", tips.append)
    assert ui_media.held(r.panel, "b") and ui_media.ridden(r.panel, "b") > 0
    d.run(d.move(ui_media.HOLD.format(c="b")), d.wait(2))
    hold = [lit for label, lit in chips if label.endswith(ui_media.HOLD.format(c="b"))]
    assert hold and not any(hold)
    assert any("a route on its rate moves it" in t for t in tips)


def test_a_press_where_the_position_last_was_seeks_there_again(side):
    r, d = side
    pos = r.reg["channel.b.pos"]
    st = ui_media._state(r.panel)
    x0, y0, x1, y1 = st["rects"][("pos", "b")]
    at = (x0 + (x1 - x0) * 0.5, (y0 + y1) / 2)
    d.run(d.move(at), d.press(True), d.wait(2), d.press(False), d.wait(2))
    first = pos.value
    seen = []
    real = ui_media.ui_client.PanelClient.drag

    def drag(self, key, cmd, **k):
        seen.append(cmd.args["value"])
        return real(self, key, cmd, **k)
    with pytest.MonkeyPatch.context() as m:
        m.setattr(ui_media.ui_client.PanelClient, "drag", drag)
        d.run(d.move(at), d.press(True), d.wait(3), d.press(False), d.wait(2))
    assert seen and abs(seen[0] - first) > POS_LATCH
    assert pos.value == pytest.approx(first, abs=1e-5)


def test_a_bin_thumbnail_shown_is_asked_for_each_frame_it_is_shown(side, monkeypatch):
    r, d = side
    r.reg.media.assign("b", 2, CLIP)
    client = ui_client.of(r.panel)
    asked = []
    monkeypatch.setattr(type(client), "picture", lambda self, kind, pid, at=None: (
        {"glo": 0, "uv0": [0, 0], "uv1": [1, 1], "size": [8, 8]} if kind == "thumb" else None))
    monkeypatch.setattr(type(client), "ask_pictures",
                        lambda self, kind, ids, play=None: asked.append((kind, list(ids))))
    d.run(d.wait(3))
    assert sum(1 for kind, ids in asked if kind == "thumb" and CLIP in ids) >= 3


def test_the_pickers_empty_line_wraps_inside_a_narrow_pane(side, monkeypatch):
    r, d = side
    ends = []
    real = imgui.text_disabled

    def text(words, *a):
        real(words, *a)
        if words == ui_media._empty_words(r.panel, ui_media._state(r.panel)["tab"]):
            ends.append((imgui.get_item_rect_max().x, imgui.get_window_pos().x + imgui.get_window_size().x))
    monkeypatch.setattr(imgui, "text_disabled", text)
    monkeypatch.setattr(ui_media, "items", lambda panel, tab: [])
    st = ui_graph._state(r.panel)
    st["side_w"] = 380.0
    d.run(d.click("cell.b.5"), d.wait(4))
    assert ends and all(right <= edge + 0.5 for right, edge in ends)


def test_a_patch_loaded_paused_plays_on_at_one_not_the_last_patchs_rate(side):
    r, d = side
    rate = r.reg["channel.b.rate"]
    rate.set(0.0)
    doc = r.lib.loaded_patch.document("paused")
    rate.set(-2.0)
    d.run(d.wait(2), d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    d.run(d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == -2.0
    assert r.lib.loaded_patch.load_doc(doc) == []
    d.run(d.wait(3))
    assert rate.value == 0.0
    d.run(d.click(ui_media.HOLD.format(c="b")), d.wait(2))
    assert rate.value == 1.0


def test_a_radio_cell_picks_the_channels_choice_keyed_or_not(side):
    """Loop and fit are picked by their cells, and on a keyed channel so are
    how black is measured and how it ramps."""
    r, d = side
    d.run(d.click("channel.b.loop.1"), d.wait(3), d.click("channel.b.fit.2"), d.wait(3))
    assert (r.reg["channel.b.loop"].base, r.reg["channel.b.fit"].base) == (1, 2)
    ui_media.set_keyed(r.panel, "b", True)
    d.run(d.wait(4))
    key = ui_media.channels(r.panel)["b"]["key"]
    d.run(d.click(f"{key}measure.1"), d.wait(3), d.click(f"{key}ramp.1"), d.wait(3))
    assert (r.reg[f"{key}measure"].base, r.reg[f"{key}ramp"].base) == (1, 1)
