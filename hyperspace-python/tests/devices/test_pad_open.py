"""How the hid road opens a pad: shared or exclusively, by its codec."""

from __future__ import annotations

import sys
from types import SimpleNamespace

from support.pads_hid import EDGE
from support.pads_nintendo import JOYCON_L

from hyperspace.pads import hid


class _Device:
    def __init__(self, log):
        self.log = log

    def open_path(self, path):
        self.log.append(("open", path))


def _opens(monkeypatch) -> list:
    """Stand a fake hidapi in for the wheel; the log of switches and opens."""
    log: list = []
    monkeypatch.setitem(sys.modules, "hid", SimpleNamespace(device=lambda: _Device(log)))
    monkeypatch.setattr(hid, "_exclusive", lambda module, on: log.append(("exclusive", on)))
    return log


def test_a_sony_pad_is_opened_shared_so_macos_sees_it_in_use(monkeypatch):
    log = _opens(monkeypatch)
    hid.HidPad(EDGE, start=False)._open()
    assert log == [("exclusive", False), ("open", EDGE["path"])]


def test_a_nintendo_pad_is_opened_exclusively(monkeypatch):
    log = _opens(monkeypatch)
    hid.HidPad(JOYCON_L, start=False)._open()
    assert log == [("exclusive", True), ("open", JOYCON_L["path"])]


def test_the_caller_can_ask_for_either_open(monkeypatch):
    log = _opens(monkeypatch)
    hid.HidPad(JOYCON_L, start=False, shared=True)._open()
    hid.HidPad(EDGE, start=False, shared=False)._open()
    assert [on for what, on in log if what == "exclusive"] == [False, True]


def test_a_platform_without_the_switch_still_opens(monkeypatch):
    log: list = []
    monkeypatch.setitem(sys.modules, "hid", SimpleNamespace(
        device=lambda: _Device(log), __file__="/nonexistent/hid.so"))
    hid.open_path(b"p", shared=True)
    assert log == [("open", b"p")]
