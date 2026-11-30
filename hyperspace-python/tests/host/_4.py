"""Helpers the tests of this batch share: launches of `app._windows` over stand-in window systems."""

from __future__ import annotations

from support.app_boundary import _PlaceGlfw, _TwinGlfw

from hyperspace import app, config, placement
from hyperspace.displays import wanted
from hyperspace.placement import Screen

LAPTOP_MON = ("Built-in", (0, 38, 1728, 1041))
MSTAR_LEFT = ("MStar|a", (1728, 0, 1920, 1080))
MSTAR_RIGHT = ("MStar|b", (3648, 0, 1920, 1080))

DISPLAY_LAPTOP = Screen("Built-in", 0, 38, 1728, 1041, (0, 0))
DISPLAY_TV_LEFT = Screen("TV", 1728, 0, 1920, 1080, (1728, 0))


def _open(monkeypatch, cfg, home, mons=None):
    """A launch's `_windows` on a fresh fake window system."""
    g = _PlaceGlfw(mons)
    monkeypatch.setattr(app, "glfw", g)
    slots, ctrl = app._windows(False, cfg, home)
    render = slots[0].win
    return g, render, ctrl


def _open_twins(monkeypatch, cfg, tmp_path, *mons):
    g = _TwinGlfw(dict(mons))
    monkeypatch.setattr(app, "glfw", g)
    return g, app._windows(False, cfg, tmp_path)


class _OutGlfw(_PlaceGlfw):
    """_PlaceGlfw that also records each window's title and share."""

    def __init__(self, mons=None):
        super().__init__(mons)
        self.titles: dict = {}
        self.shares: dict = {}

    def create_window(self, w, h, title, mon, share):
        win = super().create_window(w, h, title, mon, share)
        self.titles[win], self.shares[win] = title, share
        return win


def _screens_cfg(*entries, **output):
    return {"output": {**output, "screens": [dict(e) for e in entries]}}


class _Fake(_PlaceGlfw):
    def __init__(self, mons=None):
        super().__init__(mons)
        self.titles: dict = {}

    def create_window(self, w, h, title, mon, share):
        win = super().create_window(w, h, title, mon, share)
        self.titles[win] = title
        return win


def _cfg(**output):
    return {"output": {**config.DEFAULTS["output"], **output}}


def _launch(monkeypatch, rows, cfg=None, home=None, fake=None):
    g = fake if fake is not None else _Fake()
    monkeypatch.setattr(app, "glfw", g)
    cfg = cfg if cfg is not None else _cfg()
    want = wanted(rows, placement.screens(g))
    slots, ctrl = app._windows(False, cfg, home, "root", want)
    return g, slots, ctrl, cfg, want
