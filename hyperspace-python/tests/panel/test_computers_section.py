"""SYSTEM's "Other computers": the code, who is paired, and what its buttons send."""

from __future__ import annotations

from hyperspace import ui_computers

KEY = "k" * 40


def _read(**more):
    return {"name": "stage", "host": "stage.local", "code": "", "left": 0, "error": "", "paired": [], **more}


def test_the_words():
    assert ui_computers.spaced("048213") == "048 213"
    assert (ui_computers.clock(300), ui_computers.clock(9)) == ("5:00", "0:09")
    assert ui_computers.brings(["Akai APC40", "0"]) == "Akai APC40 · 0"
