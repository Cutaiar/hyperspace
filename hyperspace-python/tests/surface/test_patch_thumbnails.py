"""A loadable patch's thumbnail through the control API: the picture kind ``patch`` by the
patch's listed name, the folders a browser shows, and ``retake``, which asks for a new
thumbnail of the client's deck and writes no patch. Each is the panel's alone."""

from __future__ import annotations

import os
from types import SimpleNamespace as NS

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import machinestore, surface, undo
from hyperspace.library import LOADABLE, thumb_path
from hyperspace.surface import Batch, ClientsDevice, Command, patchpics
from hyperspace.surface.refusal import BAD_COMMAND, NOTHING, REFUSED, ROLE


@pytest.fixture()
def rig(tmp_path, monkeypatch):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    r.performer = r.api.hello("telephone", role=surface.PERFORMER)
    r.uploads = {}
    r.deck.renderer = NS(ui_texture=r.uploads.get,
                         ui_upload=lambda key, size, data: r.uploads.setdefault(
                             key, NS(glo=len(r.uploads) + 3, size=size)))
    r.clock_s = [100.0]
    monkeypatch.setattr(patchpics, "_now", lambda: r.clock_s[0])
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


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _saved(r, name: str, size=None):
    """Patch `name` saved; with `size`, a thumbnail of that size beside it. Its file."""
    from PIL import Image

    path = r.lib.loaded_patch.save_as(name)
    if size is not None:
        Image.new("RGB", size, (200, 30, 30)).save(thumb_path(path))
    _frame(r, SETTLE)
    return path


def _asked(r, names, times: int = 3) -> None:
    for _ in range(times):
        assert r.api.ask_pictures(r.panel, "patch", names) is None
        patchpics.wait(r.api)


def test_a_patchs_thumbnail_is_a_picture_by_the_name_the_library_lists_it_by(rig):
    path = _saved(rig, "party/LOOK", (320, 180))
    _saved(rig, "PLAIN")
    assert rig.api.picture(rig.panel, "patch", "party/LOOK") is None        # not asked for yet
    _asked(rig, ["party/LOOK", "PLAIN", "nothing"])
    key = ("patch", str(thumb_path(path)), thumb_path(path).stat().st_mtime_ns)
    assert list(rig.uploads) == [key]                       # decoded once, handed over once
    assert rig.api.picture(rig.panel, "patch", "party/LOOK") == {
        "glo": 3, "size": [320, 180], "uv0": (0, 0), "uv1": (1, 1)}
    assert rig.api.picture(rig.panel, "patch", "PLAIN") is None             # no thumbnail
    assert rig.api.picture(rig.panel, "patch", "nothing") is None           # no such patch
    assert rig.api.picture(rig.panel, "nope", "x").code == BAD_COMMAND


def test_the_thumbnails_are_the_panels_alone(rig):
    _saved(rig, "LOOK", (32, 18))
    rig.lib.take_thumb_wants()                              # (the save's own ask)
    assert rig.api.ask_pictures(rig.performer, "patch", ["LOOK"]).code == ROLE
    assert rig.api.picture(rig.performer, "patch", "LOOK").code == ROLE
    assert rig.api.folders(rig.performer).code == ROLE
    assert rig.api.recent(rig.performer).code == ROLE
    assert not _send(rig, Command("retake", LOADABLE), c=rig.performer).ok
    assert rig.uploads == {} and rig.lib.take_thumb_wants() == []


def test_a_thumbnail_that_will_not_decode_stays_a_placeholder(rig):
    path = _saved(rig, "LOOK")
    thumb_path(path).write_bytes(b"\x89PNG not a picture")
    _asked(rig, ["LOOK"])
    assert rig.uploads == {} and rig.api.picture(rig.panel, "patch", "LOOK") is None
    (kept,) = patchpics._state(rig.api)["kept"].values()
    assert kept is False                                    # remembered: not decoded again


def test_a_thumbnail_taken_again_is_read_again_and_the_disk_is_left_alone_between(
        rig, monkeypatch):
    from PIL import Image

    path = _saved(rig, "LOOK", (32, 18))
    png = thumb_path(path)
    _asked(rig, ["LOOK"])
    assert rig.api.picture(rig.panel, "patch", "LOOK")["size"] == [32, 18]
    looks = []
    real = rig.lib.thumbs
    monkeypatch.setattr(type(rig.deck.loaded_patch.lib), "thumbs",
                        lambda self: looks.append(1) or real())
    for _ in range(50):                                     # a page drawn every frame
        rig.api.ask_pictures(rig.panel, "patch", ["LOOK"])
        rig.api.picture(rig.panel, "patch", "LOOK")
    assert looks == []
    Image.new("RGB", (64, 36)).save(png)                    # retaken
    stamp = png.stat().st_mtime_ns + 2_000_000_000
    os.utime(png, ns=(stamp, stamp))
    rig.clock_s[0] += patchpics.STAT_S
    _asked(rig, ["LOOK", "NOT THERE", "NOR THIS"])
    assert looks == [1]                                     # the library read once, for them all
    assert rig.api.picture(rig.panel, "patch", "LOOK")["size"] == [64, 36]


def test_the_pictures_are_held_by_the_deck_on_air(rig):
    _saved(rig, "LOOK", (32, 18))
    other: dict = {}
    on_air = NS(renderer=NS(ui_texture=other.get,
                            ui_upload=lambda key, size, data: other.setdefault(
                                key, NS(glo=9, size=size))))
    rig.api.meta = NS(on_air=on_air)
    rig.api.deck_of = lambda by: rig.deck
    _asked(rig, ["LOOK"])
    assert rig.uploads == {} and len(other) == 1
    assert rig.api.picture(rig.panel, "patch", "LOOK")["glo"] == 9


def test_the_folders_are_listed_empty_ones_too(rig):
    _saved(rig, "party/deep/LOOK")
    rig.lib.make_folder("", "empty")
    assert rig.api.folders(rig.panel) == ["empty", "party", "party/deep"]


def test_the_recent_patches_are_read_newest_first(rig):
    assert rig.api.recent(rig.panel) == []
    _saved(rig, "ALPHA")
    _saved(rig, "party/BETA")
    assert _send(rig, Command("load", LOADABLE, {"name": "ALPHA", "air": True})).ok
    assert rig.api.recent(rig.panel) == ["ALPHA", "party/BETA"]


def test_what_a_launch_opens_is_set_by_the_panel_alone_and_read_on_the_lines(rig):
    assert rig.api.lines(rig.panel)["launch"] == "startup"
    steps = (len(rig.undo.stack), len(rig.meta_undo.stack))
    got = _send(rig, Command("launch_opens", LOADABLE, {"opens": "screen"}))
    assert got.ok and rig.api.lines(rig.panel)["launch"] == "screen"
    assert machinestore.read(rig.lib.machine, machinestore.LIBRARY)["launch_opens"] == "screen"
    assert (len(rig.undo.stack), len(rig.meta_undo.stack)) == steps      # no undo step
    bad = _send(rig, Command("launch_opens", LOADABLE, {"opens": "newest"}))
    assert not bad.ok and "one of startup, latest, screen" in bad.refusal.words
    assert not _send(rig, Command("launch_opens", "view", {"opens": "latest"})).ok
    assert not _send(rig, Command("launch_opens", LOADABLE, {"opens": "latest"}),
                     c=rig.performer).ok
    assert rig.lib.launch == "screen"


def test_retake_asks_for_a_new_thumbnail_and_writes_no_patch(rig):
    refused = _send(rig, Command("retake", LOADABLE))
    assert not refused.ok and refused.refusal.code == NOTHING       # nothing has a file yet
    assert "save it first" in refused.refusal.words
    path = _saved(rig, "LOOK")
    rig.lib.take_thumb_wants()
    body, stamp = path.read_bytes(), path.stat().st_mtime_ns
    steps = (len(rig.undo.stack), len(rig.meta_undo.stack))
    got = _send(rig, Command("retake", LOADABLE))
    assert got.ok and got.results[0]["name"] == "LOOK" and got.results[0]["path"] == str(path)
    assert rig.lib.take_thumb_wants() == [(path, rig.deck.loaded_patch)]
    assert path.read_bytes() == body and path.stat().st_mtime_ns == stamp
    assert (len(rig.undo.stack), len(rig.meta_undo.stack)) == steps        # no undo step
    assert "retaken" in rig.lib.status
    wrong = _send(rig, Command("retake", "view"))
    assert not wrong.ok and wrong.refusal.code == REFUSED
