"""The patch browser in the pane's patches section: the library's patches as tiles, a folder at a time,
each with its thumbnail or a dark box, a click loading one off air by the dialog's own verb,
and retake asking for a new thumbnail of the deck's patch."""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace as NS

import numpy as np
import pytest
from imgui_bundle import imgui
from PIL import Image
from support.ui_pane import _focus_rig, _only, _spills, _st
from support.ui_shell import build_rig

from hyperspace import (
    machinestore,
    ui,
    ui_browse,
    ui_loadable,
    ui_media,
    ui_patch_browser,
    ui_system,
)
from hyperspace.library import LOADABLE, thumb_path
from hyperspace.media import shared
from hyperspace.surface import patchpics

SIZE = (320, 180)
COLOUR = {"ALPHA": (200, 40, 40), "party/GAMMA": (40, 60, 200)}     # each thumbnail's own


def _library(r) -> dict:
    """Patches at the top and in folders, two with a thumbnail; a picture that is no patch's
    beside them. Each patch's file by its listed name."""
    lib = r.lib
    files = {n: lib.loaded_patch.save_as(n)
             for n in ("ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA")}
    for n in ("ALPHA", "party/GAMMA"):
        Image.new("RGB", SIZE, COLOUR[n]).save(thumb_path(files[n]))
    (lib.home / LOADABLE / "poster.png").write_bytes(b"no patch")
    lib.make_folder("", "empty")
    lib.take_thumb_wants()
    return files


def _renderer(r) -> dict:
    """A renderer that keeps what it is handed, as `UiTextures` does at a frame's end.
    A panel that holds the engine's textures is handed a stand-in that remembers the
    colour it was made of; one in a process of its own reads what the engine publishes,
    so there each is a texture on the context the engine publishes from."""
    made: dict = {}
    pics = r.panel.client.__dict__.get("pictures")
    gl = pics.ctx if pics is not None else None

    def upload(key, size, data):
        if key not in made:
            made[key] = (gl.texture(tuple(size), 4, bytes(data)) if gl is not None
                         else NS(glo=100 + len(made), size=size, rgb=tuple(data[:3])))
        return made[key]
    r.deck.renderer = NS(media_watch=set(), media_shown=lambda c: None, ui_texture=made.get,
                          ui_upload=upload)
    return made


def _shows(r, made: dict, tex: dict) -> tuple[int, int, int]:
    """The colour picture `tex` (as the page draws it) shows: the engine's texture's own
    in-process, else the middle texel between its corners in the panel's texture."""
    pics = r.panel.client.__dict__.get("pictures")
    if pics is None:
        (got,) = [t for t in made.values() if t.glo == tex["glo"]]
        return got.rgb
    (got,) = [f.tex for f in pics.feeds.values() if f.tex is not None and f.tex.glo == tex["glo"]]
    w, h = got.size
    px = np.frombuffer(got.read(), np.uint8).reshape(h, w, 4)
    x = round((tex["uv0"][0] + tex["uv1"][0]) / 2 * w)
    y = round((tex["uv0"][1] + tex["uv1"][1]) / 2 * h)
    return tuple(int(v) for v in px[y, x, :3])


def _open(r, monkeypatch, layout="default"):
    d = _focus_rig(r, monkeypatch, layout)
    _only(r, "loadable")
    d.run(d.wait(2))
    return d


def _tiles(d) -> list[str]:
    skip = ("browse.in.", "browse.up.", "browse.retake", "browse.reveal", "browse.grid", "browse.search")
    return sorted(k[len("browse."):] for k in d.rects
                  if k.startswith("browse.") and not k.startswith(skip))


def _chips(d) -> list[str]:
    return sorted(k[len("browse.in."):] for k in d.rects if k.startswith("browse.in."))


def _settled(r, d, frames: int = 8) -> None:
    """The thumbnails asked for, decoded and handed over, and a frame drawn with them.
    A panel in a process of its own reads them from the engine's atlas, published
    at most `shared.NODES_HZ` times a second after its first ask is answered."""
    for _ in range(frames):
        d.run(d.wait(1))
        patchpics.wait(r.api)


def test_the_browser_lists_the_patches_by_folder_and_no_stray_picture(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        assert _tiles(d) == ["ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA"]
        # the top: every patch, and a tile for each folder directly in it
        assert _chips(d) == ["empty", "party"]
        d.run(d.click("browse.in.party"), d.park())
        assert _tiles(d) == ["party/GAMMA", "party/deep/DELTA"]     # its own and its folders'
        assert _chips(d) == ["party/deep"]
        d.run(d.click("browse.in.party/deep"), d.park())
        assert _tiles(d) == ["party/deep/DELTA"] and _chips(d) == []
        d.run(d.click("browse.up.party"), d.park())                 # a step back up
        assert _tiles(d) == ["party/GAMMA", "party/deep/DELTA"]
        d.run(d.click("browse.up."), d.park())                      # and to the top
        assert len(_tiles(d)) == 4
        d.run(d.click("browse.in.empty"), d.park())
        assert _tiles(d) == []
        # the folder shown goes: the top again
        r.lib.remove_folder("empty")
        # listed again, twice a frame apart: a panel process's read answers what
        # the refresh after its last ask heard, so its second listing is the first
        # from after the change
        for _ in range(2):
            ui_patch_browser._state(r.panel)["folders"] = None
            d.run(d.wait(1))
        assert ui_patch_browser._state(r.panel)["folder"] == ui_patch_browser.TOP
        assert len(_tiles(d)) == 4

def test_a_tile_shows_its_patchs_thumbnail_and_a_dark_box_without_one(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        files = _library(r)
        made = _renderer(r)
        drawn: list = []
        monkeypatch.setattr(ui_media, "_image_cover",
                            lambda dl, tex, p0, p1, rounding, alpha, corners=0: drawn.append(
                                (tex, (p0.x, p0.y, p1.x, p1.y))))
        asked: list = []
        ask = r.panel.client.ask_pictures
        monkeypatch.setattr(r.panel.client, "ask_pictures",
                            lambda kind, ids, play=None: (asked.append((kind, list(ids))),
                                                          ask(kind, ids, play))[1])
        d = _open(r, monkeypatch)
        _settled(r, d)
        assert sorted(k[1] for k in made) == sorted(
            str(thumb_path(files[n])) for n in ("ALPHA", "party/GAMMA"))
        drawn.clear(), asked.clear()
        d.run(d.wait(1))
        assert len(drawn) % 2 == 0                      # the two thumbnails each frame
        assert sorted(_shows(r, made, tex) for tex, _box in drawn[-2:]) == sorted(COLOUR.values())
        # a panel process draws a thumbnail as the engine's atlas holds it: fitted to a cell
        size = list(shared.fitted(SIZE)) if r.panel.client.remote else list(SIZE)
        assert all(tex["size"] == size for tex, _box in drawn)
        # each patch's picture inside its own tile
        for name in ("ALPHA", "party/GAMMA"):
            x0, y0, x1, y1 = d.rect(f"browse.{name}")
            assert any(x0 <= bx0 and by0 >= y0 and bx1 <= x1 and by1 <= y1
                       and _shows(r, made, tex) == COLOUR[name]
                       for tex, (bx0, by0, bx1, by1) in drawn)
        # every tile shown is asked for each frame, those with no thumbnail again,
        # and those stay boxes: nothing drawn in them
        patches = [ids for kind, ids in asked if kind == "patch"]
        assert patches and set(patches[-1]) == {"ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA"}
        x0, y0, x1, y1 = d.rect("browse.BETA")
        assert not any(x0 <= bx0 <= x1 and y0 <= by0 <= y1 for _tex, (bx0, by0, _x, _y) in drawn)


def test_a_click_on_a_tile_loads_the_patch_off_air_as_the_dialogs_pick_does(tmp_path,
                                                                           monkeypatch):
    with build_rig(tmp_path) as r:
        files = _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        sent: list = []
        send = r.panel.client.send
        monkeypatch.setattr(r.panel.client, "send",
                            lambda cmd, **kw: (sent.append(cmd), send(cmd, **kw))[1])
        assert r.lib.current(LOADABLE) == "party/deep/DELTA"        # the last one saved
        d.run(d.click("browse.party/GAMMA", frames=2), d.park())
        (cmd,) = sent
        assert (cmd.verb, cmd.id, cmd.args) == ("load", LOADABLE,
                                                 {"name": "party/GAMMA", "off_air": True})
        d.run(d.wait(2))
        assert r.lib.current(LOADABLE) == "party/GAMMA"
        # the dialog's pick of the same file sends the same command
        sent.clear()
        assert ui_browse.take(r.panel, files["party/GAMMA"]) == "party/GAMMA"
        assert [(c.verb, c.id, c.args) for c in sent] == [(cmd.verb, cmd.id, cmd.args)]
        assert r.lib.take_thumb_wants() == []                       # a load takes no picture


def test_retake_asks_for_the_decks_thumbnail_and_saves_nothing(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _renderer(r)
        d = _open(r, monkeypatch)
        d.run(d.click("browse.retake", frames=2), d.park())         # no file yet: disabled
        assert r.lib.take_thumb_wants() == []
        path = r.lib.loaded_patch.save_as("ALPHA")
        r.lib.take_thumb_wants()
        r.reg["shape.1.bright"].set(0.37)                           # moved off its file
        body, stamp = path.read_bytes(), path.stat().st_mtime_ns
        d.run(d.wait(2), d.click("browse.retake", frames=2), d.park())
        assert r.lib.take_thumb_wants() == [(path, r.loaded_patch)]
        assert path.read_bytes() == body and path.stat().st_mtime_ns == stamp


def test_the_grid_asks_for_the_rows_just_out_of_view_nearest_first():
    names = [f"P{k}" for k in range(40)]                # 4 a row: ten rows
    all_ = [("", [n]) for n in names]
    got = ui_patch_browser.near(all_, 4, 2, 4)          # rows 2 and 3 drawn
    reach = 3                                           # AHEAD screens of two rows
    assert ui_patch_browser.AHEAD == 1.5
    assert got[:4 * reach] == names[16:28]              # below first, the nearest row first
    assert got[4 * reach:] == names[4:8] + names[0:4]   # then above, as far as there are rows
    # a folder's tile out of view: the four patches its two by two shows
    folder = ("party", [f"party/Q{k}" for k in range(9)])
    assert ui_patch_browser.near([folder, *all_[:3]], 4, 1, 2) == folder[1][:4] + names[:3]


def test_a_folders_tile_is_first_in_the_grid_and_shows_four_of_its_patches(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        drawn: list = []
        monkeypatch.setattr(ui_media, "_image_cover",
                            lambda dl, tex, p0, p1, rounding, alpha, corners=0: drawn.append(
                                (p0.x, p0.y, p1.x, p1.y)))
        d = _open(r, monkeypatch)
        _settled(r, d)
        drawn.clear()
        d.run(d.wait(1))
        party, alpha = d.rect("browse.in.party"), d.rect("browse.ALPHA")
        assert (party[1], party[0]) < (alpha[1], alpha[0])              # folders before patches
        assert party[2] - party[0] == pytest.approx(alpha[2] - alpha[0])    # a patch tile's size
        inside = sorted({b for b in drawn if party[0] <= b[0] and party[1] <= b[1]
                         and b[2] <= party[2] + 0.5 and b[3] <= party[3]})
        assert len(inside) == 1                         # party/GAMMA: the one with a thumbnail
        assert inside[0][2] - inside[0][0] < (party[2] - party[0]) / 2  # one of two halves
        tiles = ui_patch_browser.tiles(r.panel, ["empty", "party"], ui_patch_browser.shown(r.panel))
        assert tiles[:2] == [("empty", []), ("party", ["party/deep/DELTA", "party/GAMMA"])]


def test_a_thumbnail_that_arrives_on_screen_fades_in_and_one_made_before_is_whole(monkeypatch):
    now = [10.0]
    monkeypatch.setattr(ui_patch_browser.imgui, "get_time", lambda: now[0])
    st = {"waited": set(), "fading": {}}
    arrived = ui_patch_browser._arrived
    assert arrived(st, "EARLY", True) == 1.0            # made before its tile was drawn
    assert arrived(st, "LATE", False) == 0.0            # drawn as a dark box
    assert arrived(st, "LATE", True) == 0.0             # made: the fade starts
    now[0] += ui_patch_browser.FADE_S / 2
    assert 0.0 < arrived(st, "LATE", True) < 1.0
    now[0] += ui_patch_browser.FADE_S
    assert arrived(st, "LATE", True) == 1.0 and not st["fading"] and not st["waited"]


@pytest.mark.parametrize("n", [1, 2, 3, 4])
def test_a_folders_pictures_fill_its_box_whole_however_few(n):
    got = ui_patch_browser.cells(n)
    assert len(got) == n
    area = sum((x1 - x0) * (y1 - y0) for x0, y0, x1, y1, _c in got)
    assert area == pytest.approx(1.0)                   # no cell left dark
    corners = [c for *_box, c in got]
    assert sum(corners) == int(imgui.ImDrawFlags_.round_corners_all)   # each of the box's, once
    assert ui_patch_browser.cells(0) == []


def test_a_name_typed_on_the_strip_saves_in_the_folder_the_browser_is_in():
    said = {"current": "party/GAMMA", "unsaved": False}
    new = {"current": "untitled", "unsaved": True}
    panel = NS()
    place = ui_loadable.save_place
    assert place(panel, LOADABLE, said) == "party"      # the top: beside the loaded patch
    assert place(panel, LOADABLE, new) == ""            # one with no file: the top
    ui_patch_browser._state(panel)["folder"] = "party/deep"
    assert place(panel, LOADABLE, said) == place(panel, LOADABLE, new) == "party/deep"
    assert place(panel, "shape", said) is None          # a module's patches have no folders
    assert ui_loadable.placed("moo", "party/deep") == "party/deep/moo"
    assert ui_loadable.placed("other/moo", "party/deep") == "other/moo"     # its own folder
    assert ui_loadable.placed("moo", "") == ui_loadable.placed("moo", None) == "moo"


def test_new_then_save_in_a_folder_writes_the_patch_there(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        d.run(d.click("browse.in.party"), d.park())
        ui_loadable._new(r.panel)
        d.run(d.wait(3))
        said = ui_loadable._read(r.panel, LOADABLE)
        assert said["unsaved"]
        ui_loadable._begin_save_as(r.panel, LOADABLE, said)
        st = ui_loadable._state(r.panel)
        assert st["naming"] == LOADABLE and st["buf"] == ""
        st["buf"] = "fresh"
        real = ui.chip
        monkeypatch.setattr(ui, "chip", lambda label, *a, **k: (
            label == f"ok##{LOADABLE}" or real(label, *a, **k)))
        d.run(d.wait(1))
        monkeypatch.setattr(ui, "chip", real)
        d.run(d.wait(3))
        assert st["naming"] is None
        assert r.lib.current(LOADABLE) == "party/fresh"
        assert (r.lib.home / LOADABLE / "party" / "fresh.json").is_file()
        d.rect("browse.party/fresh")                    # and it is a tile where the grid is


def test_a_write_of_our_own_lists_again_as_its_reply_lands(tmp_path, monkeypatch):
    """A panel in a process of its own reads afresh only inside a landing's reply,
    so the listings a write moved are read there, not at the next poll."""
    with build_rig(tmp_path) as r:
        _library(r)
        d = _open(r, monkeypatch)
        read: list = []
        listing, trash = r.panel.client.listing, r.panel.client.trash
        monkeypatch.setattr(r.panel.client, "listing", lambda group: (read.append(group), listing(group))[1])
        monkeypatch.setattr(r.panel.client, "trash", lambda: (read.append("trash"), trash())[1])
        assert "ALPHA" in ui_loadable.names(r.panel, LOADABLE) and read == []     # the poll's
        ui_loadable.invalidate(r.panel, LOADABLE)
        assert read == [LOADABLE, "trash"]              # the listing and the trash, at once
        d.run(d.wait(1))
        assert read == [LOADABLE, "trash"]              # then the poll's cadence again


def test_a_search_ranks_patches_and_folders_by_a_few_letters_in_order():
    panel = NS()
    names = ["ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA", "dragonfly", "deep dream"]
    under = ["party", "party/deep", "empty"]
    got = ui_patch_browser.found(panel, "dee", names, under)
    assert [f or h[0] for f, h in got][:2] == ["party/deep", "deep dream"]   # a name's own start
    assert ("", ["party/deep/DELTA"]) in got            # and, lower, what is in a folder so named
    assert got[0] == ("party/deep", ["party/deep/DELTA"])                   # a folder's tile
    assert [h[0] for _f, h in ui_patch_browser.found(panel, "drf", names, under)] == ["dragonfly"]
    assert ui_patch_browser.found(panel, "zzz", names, under) == []
    assert ui_patch_browser.match("party/GAMMA", "gam") > ui_patch_browser.match(
        "gamma/OTHER", "gam") > 0                       # its own name over its folder's


def test_the_arrows_step_the_selection_through_the_grid():
    step = ui_patch_browser.stepped
    assert step(None, 7, 3, 1, 0) == 0 and step(None, 0, 3, 0, 1) is None   # the first; none
    assert step(2, 7, 3, 1, 0) == 3 and step(3, 7, 3, -1, 0) == 2       # on to the next row
    assert step(1, 7, 3, 0, 1) == 4 and step(4, 7, 3, 0, -1) == 1       # a row down, up
    assert step(5, 7, 3, 0, 1) == 6                     # the short last row: its last tile
    assert step(6, 7, 3, 0, 1) == 6 and step(6, 7, 3, 1, 0) == 6        # the ends hold
    assert step(0, 7, 3, -1, 0) == 0 and step(1, 7, 3, 0, -1) == 1


def test_typing_filters_and_the_keys_open_what_is_selected(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        loads: list = []
        monkeypatch.setattr(ui_browse, "load_named", lambda panel, name: loads.append(name))
        st = ui_patch_browser._state(r.panel)
        d.run(d.click("browse.search"), d.park(), d.type("de"), d.wait(2))
        assert st["query"] == "de" and st["sel"] == 0
        assert _chips(d) == ["party/deep"] and _tiles(d) == ["party/deep/DELTA"]
        d.run(d.key(imgui.Key.right_arrow), d.wait(1))
        assert st["sel"] == 1
        d.run(d.key(imgui.Key.down_arrow), d.wait(2), d.key(imgui.Key.up_arrow), d.wait(2))
        assert st["sel"] == 1 and imgui.get_io().want_text_input    # the field keeps the keys
        d.run(d.key(imgui.Key.enter), d.wait(2))
        assert loads == ["party/deep/DELTA"] and st["query"] == "de"    # Enter keeps the search
        d.run(d.key(imgui.Key.left_arrow), d.key(imgui.Key.enter), d.wait(2))
        assert st["folder"] == "party/deep" and st["query"] == ""       # into the folder, anew
        assert st["sel"] == 0                           # the keys go on: its first tile
        d.run(d.key(imgui.Key.backspace), d.wait(2))
        assert st["folder"] == "party"                  # Backspace on no words: up a folder,
        tiles = ui_patch_browser.tiles(r.panel, ["party/deep"], ui_patch_browser.shown(r.panel))
        assert tiles[st["sel"]][0] == "party/deep"      # the selection on the folder left
        d.run(d.key(imgui.Key.up_arrow), d.wait(2))
        assert st["folder"] == "" and _chips(d)[st["sel"]] == "party"   # ↑ from the first row
        d.run(d.key(imgui.Key.up_arrow), d.wait(2))
        assert st["folder"] == ""                       # the top holds
        d.run(d.key(imgui.Key.enter), d.wait(2))
        assert st["folder"] == "party"
        d.run(d.type("zz"), d.wait(2))
        assert _tiles(d) == [] and _chips(d) == []
        d.run(d.key(imgui.Key.escape), d.wait(2))
        assert st["query"] == "" and _tiles(d) == ["party/GAMMA", "party/deep/DELTA"]


def test_show_in_finder_opens_the_folder_the_grid_is_in(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        ran: list = []
        monkeypatch.setattr(ui_browse.subprocess, "Popen", lambda args, **kw: ran.append(args))
        home = r.lib.home / LOADABLE
        d.run(d.click("browse.reveal", frames=2), d.park())
        d.run(d.click("browse.in.party"), d.park(), d.click("browse.reveal", frames=2), d.park())
        assert [Path(a[1]) for a in ran] == [home, home / "party"]
        assert {a[0] for a in ran} == {ui_browse.OPENERS.get(sys.platform, "xdg-open")}
        ran.clear()                                     # a folder that is gone: the top
        ui_browse.reveal(r.panel, "no such folder")
        assert [Path(a[1]) for a in ran] == [home]


@pytest.mark.parametrize("layout", ["band", "min", "default"])
def test_the_grid_stays_inside_the_pane(tmp_path, monkeypatch, layout):
    with build_rig(tmp_path) as r:
        lib = r.lib
        for k in range(14):                             # more rows than the pane shows
            lib.loaded_patch.save_as(f"a long folder name/PATCH WITH A LONG NAME {k}")
        _renderer(r)
        d = _open(r, monkeypatch, layout)
        d.run(d.wait(2))
        st = _st(r)
        assert len(_tiles(d)) >= 2
        spills = _spills(d, st)
        assert not spills, sorted(spills)
        d.rect("browse.retake")                         # over the grid, drawn
        cols, w = ui_patch_browser.columns(240.0, 8.0)
        assert cols == 2 and w <= ui_patch_browser.TILE_MAX     # the narrowest pane holds two


def _start_tiles(d) -> list[str]:
    return [k[len("start."):] for k in d.rects if k.startswith("start.") and k != "start.close"]


def test_the_start_screen_shows_the_recent_patches_and_a_click_opens_one_on_the_deck(
        tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        r.lib.loaded_patch.load("ALPHA")
        r.panel.start_screen = True
        asked: list = []
        ask = r.panel.client.ask_pictures
        monkeypatch.setattr(r.panel.client, "ask_pictures",
                            lambda kind, names, **kw: (asked.append((kind, list(names))),
                                                       ask(kind, names, **kw))[1])
        d = _focus_rig(r, monkeypatch, "default")
        d.run(d.wait(2))
        # the newest first: the load, then the saves from the last back
        assert _start_tiles(d) == ["ALPHA", "party/deep/DELTA", "party/GAMMA", "BETA"]
        # every card shown is asked for each frame, made or not
        assert ("patch", ["ALPHA", "party/deep/DELTA", "party/GAMMA", "BETA"]) in asked
        sent: list = []
        send = r.panel.client.send
        monkeypatch.setattr(r.panel.client, "send",
                            lambda cmd, **kw: (sent.append(cmd), send(cmd, **kw))[1])
        d.run(d.click("start.party/GAMMA", frames=2), d.park(), d.wait(2))
        assert [(c.verb, c.id, c.args) for c in sent] == [
            ("load", LOADABLE, {"name": "party/GAMMA", "air": True})]
        assert r.lib.current(LOADABLE) == "party/GAMMA"
        assert r.panel.start_screen is False and _start_tiles(d) == []


def test_esc_closes_the_start_screen_and_leaves_the_launchs_patch(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        r.panel.start_screen = True
        d = _focus_rig(r, monkeypatch, "default")
        d.run(d.wait(2))
        assert len(_start_tiles(d)) == 4
        d.run(d.key(imgui.Key.escape), d.wait(2))
        assert r.panel.start_screen is False and _start_tiles(d) == []
        assert r.lib.current(LOADABLE) == "party/deep/DELTA"


def test_the_start_screens_close_button_closes_it(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        r.panel.start_screen = True
        d = _focus_rig(r, monkeypatch, "default")
        d.run(d.wait(2))
        assert len(_start_tiles(d)) == 4 and "start.close" in d.rects
        d.run(d.click("start.close", frames=2), d.park(), d.wait(2))
        assert r.panel.start_screen is False and _start_tiles(d) == []
        assert r.lib.current(LOADABLE) == "party/deep/DELTA"


def test_the_arrows_move_the_start_screens_selection_and_enter_opens_it(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        r.panel.start_screen = True
        d = _focus_rig(r, monkeypatch, "default")
        d.run(d.wait(2))
        st = ui_patch_browser._state(r.panel)
        assert _start_tiles(d) == ["party/deep/DELTA", "party/GAMMA", "BETA", "ALPHA"]
        assert st["start_sel"] == 0                             # the newest, to start
        d.run(d.key(imgui.Key.right_arrow), d.wait(1))
        assert st["start_sel"] == 1
        d.run(d.key(imgui.Key.down_arrow), d.wait(1))           # the short last row: its last
        assert st["start_sel"] == 3
        d.run(d.key(imgui.Key.up_arrow), d.key(imgui.Key.right_arrow), d.wait(1))
        assert st["start_sel"] == 1
        d.run(d.key(imgui.Key.enter), d.wait(3))
        assert r.lib.current(LOADABLE) == "party/GAMMA"
        assert r.panel.start_screen is False and _start_tiles(d) == []


def test_the_start_screen_never_opens_with_no_recent_patch(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        r.panel.start_screen = True
        d = _focus_rig(r, monkeypatch, "default")
        d.run(d.wait(2))
        assert r.panel.start_screen is False and _start_tiles(d) == []


def test_system_says_what_a_launch_opens_and_a_pick_keeps_it_for_this_mac(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        said: list = []
        monkeypatch.setattr(ui_system, "said", lambda text, col: said.append(text))
        monkeypatch.setattr(imgui, "collapsing_header", lambda *a, **k: True)
        d = _focus_rig(r, monkeypatch, "default")
        _only(r, "system")
        d.run(d.wait(2))
        assert ui_system.LAUNCH_LABEL in said and "the startup patch" in said
        d.run(d.pick("library.launch", 2), d.park(), d.wait(3))
        assert r.lib.launch == "screen"
        assert machinestore.read(r.lib.machine, machinestore.LIBRARY)["launch_opens"] == "screen"
        said.clear()
        d.run(d.wait(2))
        assert "the start screen" in said
