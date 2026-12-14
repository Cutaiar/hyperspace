"""The patch browser in the pane's patches section: the library's patches as tiles by folder,
each with its thumbnail or a dark box, a click loading one off air by the dialog's own verb,
and retake asking for a new thumbnail of the deck's patch."""

from __future__ import annotations

from types import SimpleNamespace as NS

import pytest
from PIL import Image
from support.ui_pane import _focus_rig, _only, _spills, _st
from support.ui_shell import build_rig

from hyperspace import ui_browse, ui_media, ui_patch_browser
from hyperspace.library import LOADABLE, thumb_path
from hyperspace.surface import patchpics

SIZE = (320, 180)


def _library(r) -> dict:
    """Patches at the top and in folders, two with a thumbnail; a picture that is no patch's
    beside them. Each patch's file by its listed name."""
    lib = r.lib
    files = {n: lib.loaded_patch.save_as(n)
             for n in ("ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA")}
    for n in ("ALPHA", "party/GAMMA"):
        Image.new("RGB", SIZE, (200, 40, 40)).save(thumb_path(files[n]))
    (lib.home / LOADABLE / "poster.png").write_bytes(b"no patch")
    lib.make_folder("", "empty")
    lib.take_thumb_wants()
    return files


def _renderer(r) -> dict:
    """A renderer that keeps what it is handed, as `UiTextures` does at a frame's end."""
    made: dict = {}
    r.deck.renderer = NS(media_watch=set(), media_shown=lambda c: None, ui_texture=made.get,
                          ui_upload=lambda key, size, data: made.setdefault(
                              key, NS(glo=100 + len(made), size=size)))
    return made


def _open(r, monkeypatch, layout="default"):
    d = _focus_rig(r, monkeypatch, layout)
    _only(r, "loadable")
    d.run(d.wait(2))
    return d


def _tiles(d) -> list[str]:
    skip = ("browse.in.", "browse.retake", "browse.grid")
    return sorted(k[len("browse."):] for k in d.rects
                  if k.startswith("browse.") and not k.startswith(skip))


def _settled(r, d, frames: int = 4) -> None:
    """The thumbnails asked for, decoded and handed over, and a frame drawn with them."""
    for _ in range(frames):
        d.run(d.wait(1))
        patchpics.wait(r.api)


def test_the_browser_lists_the_patches_by_folder_and_no_stray_picture(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        _library(r)
        _renderer(r)
        d = _open(r, monkeypatch)
        assert _tiles(d) == ["ALPHA", "BETA", "party/GAMMA", "party/deep/DELTA"]
        for chip in ("browse.in.*", "browse.in.", "browse.in.empty", "browse.in.party",
                     "browse.in.party/deep"):
            d.rect(chip)                                # drawn (raises if not)
        d.run(d.click("browse.in.party"), d.park())
        assert _tiles(d) == ["party/GAMMA"]             # the folder's own, not its folders'
        d.run(d.click("browse.in.party/deep"), d.park())
        assert _tiles(d) == ["party/deep/DELTA"]
        d.run(d.click("browse.in."), d.park())
        assert _tiles(d) == ["ALPHA", "BETA"]
        d.run(d.click("browse.in.empty"), d.park())
        assert _tiles(d) == []
        # the folder shown goes: every patch again
        r.lib.remove_folder("empty")
        ui_patch_browser._state(r.panel)["folders"] = None
        d.run(d.wait(2))
        assert ui_patch_browser._state(r.panel)["folder"] == ui_patch_browser.ALL
        assert len(_tiles(d)) == 4


def test_a_tile_shows_its_patchs_thumbnail_and_a_dark_box_without_one(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        files = _library(r)
        made = _renderer(r)
        drawn: list = []
        monkeypatch.setattr(ui_media, "_image",
                            lambda dl, tex, p0, p1: drawn.append((tex["glo"], tex["size"],
                                                                  (p0.x, p0.y, p1.x, p1.y))))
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
        assert sorted(g for g, _s, _box in drawn[-2:]) == [100, 101] and len(drawn) % 2 == 0
        assert all(size == list(SIZE) for _g, size, _box in drawn)
        # each picture inside its own tile
        for name in ("ALPHA", "party/GAMMA"):
            x0, y0, x1, y1 = d.rect(f"browse.{name}")
            assert any(x0 <= bx0 and by0 >= y0 and bx1 <= x1 and by1 <= y1
                       for _g, _s, (bx0, by0, bx1, by1) in drawn)
        # those with no thumbnail are asked for again and stay boxes: nothing drawn in them
        patches = [ids for kind, ids in asked if kind == "patch"]
        assert patches and set(patches[-1]) == {"BETA", "party/deep/DELTA"}
        x0, y0, x1, y1 = d.rect("browse.BETA")
        assert not any(x0 <= bx0 <= x1 and y0 <= by0 <= y1 for _g, _s, (bx0, by0, _x, _y) in drawn)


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


@pytest.mark.parametrize("layout", ["band", "min", "default"])
def test_the_grid_stays_inside_the_pane(tmp_path, monkeypatch, layout):
    with build_rig(tmp_path) as r:
        lib = r.lib
        for k in range(14):                             # more rows than the grid shows: it scrolls
            lib.loaded_patch.save_as(f"a long folder name/PATCH WITH A LONG NAME {k}")
        _renderer(r)
        d = _open(r, monkeypatch, layout)
        d.run(d.wait(2))
        st = _st(r)
        assert len(_tiles(d)) >= 2
        spills = _spills(d, st)
        assert not spills, sorted(spills)
        d.rect("browse.retake")                         # under the grid, drawn
        cols, w = ui_patch_browser.columns(240.0, 8.0)
        assert cols == 2 and w <= ui_patch_browser.TILE_MAX     # the narrowest pane holds two
