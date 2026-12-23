"""Gestures more than one of the suite's scripts make."""

from __future__ import annotations

import os
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from imgui_bundle import imgui

from hyperspace import ui_dialog, ui_graph, ui_pane

LIBRARY = Path(os.environ.get("HYPERSPACE_SUITE_LIBRARY", "."))
MEDIA = Path(os.environ.get("HYPERSPACE_SUITE_MEDIA", "."))


class Picked:
    """A file dialog already answered."""

    def __init__(self, result: Any):
        self._result = result

    def ready(self) -> bool:
        return True

    def result(self) -> Any:
        return self._result


class Dialogs:
    """`ui_dialog.use`'s stand-in: every dialog answers `path`, the titles kept
    in `asked`."""

    def __init__(self, path: str):
        self.path, self.asked = path, []

    def open_file(self, title: str, folder: str, filters: list[str]) -> Picked:
        self.asked.append(title)
        return Picked([self.path])

    def save_file(self, title: str, path: str, filters: list[str]) -> Picked:
        self.asked.append(title)
        return Picked(self.path)


def answer_dialogs(path: str) -> Dialogs:
    got = Dialogs(path)
    ui_dialog.use(got)
    return got


def pane_point(ui: Any) -> tuple[float, float]:
    """A point inside the side pane's body, which ⌘Z goes by."""
    (x, y), (w, h) = ui_graph._state(ui.panel)["details_rect"]
    return x + w / 2, y + h * 0.9


def rail_open(ui: Any, key: str) -> Iterator[None]:
    """The rail's cards up, so that control `key` of theirs is drawn."""
    if key not in ui.d.rects:
        yield from ui.d.click("graph.rail.toggle")
        yield from ui.d.wait(30)


def node_selected(ui: Any, node: str) -> Iterator[None]:
    """Node `node` (``channel.a``) selected, the pane on its selection."""
    yield from ui.h.select(f"render:{node}")
    ui_pane.show(ui.panel, "selection")
    yield from ui.d.wait(10)


def add_menu(ui: Any, at: tuple[float, float]) -> Iterator[None]:
    """GRAPH's add menu opened by A with the pointer at `at`."""
    yield from ui.d.move(at)
    ui.release_keyboard()                   # else imgui keeps the A as typing
    yield from ui.d.wait(3)
    yield from ui.d.key(imgui.Key.a)
    yield from ui.d.wait(10)
