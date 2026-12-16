"""A shape node's face table on its panel (`ui_shape.draw`, the **faces**
section): which of the shape's picture inputs each face shows
(`nodespec.face_input`).

Two rows of chips:

- **fills**: the whole table at once — every face input 1 (no table),
  alternate faces on the first two wired inputs, the wired inputs in turn,
  every face its pattern;
- **faces**: one chip a face, its number and the input it shows (· for the
  pattern), up to `SHOWN` faces, as many a row as the pane's width holds; a click moves that face to the next input
  (`next_input`: the pattern, input 1, then each wired input), every other
  face kept (`nodespec.with_face_input`).

Each edit is the graph verb ``face_inputs`` sent through the panel's client
(`ui_client`): one undo step, the patch dirty. What the section shows is
read through the client too (`PanelClient.face_inputs`), never off the
deck."""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import ui, ui_client
from .nodespec import FACE_PORTS, FACE_TABLE_MAX, face_input, with_face_input
from .surface import Command

# the faces drawn a chip each; the faces past them follow the table's wrap
SHOWN = 48
# the faces counted when neither the shape nor its table says how many
ROW = 8
# the fills, in their row's order
FILLS = ("all 1", "alternate", "cycle", "pattern")
FILL_TIPS = ("every face shows input 1 (no table)",
             "faces alternate between the first two wired inputs",
             "faces take the wired inputs in turn",
             "every face shows its pattern")
NO_SHAPE = "this shape is not in the patch"
UNWIRED = "wire a picture into faces2 … faces4 to give faces more inputs"
PAST = "faces past {n} repeat the table"


def choices(wired) -> list[int]:
    """The inputs a face may show, in click order: the pattern, input 1, then
    each other wired input."""
    return [0, 1, *sorted(k for k in set(wired) if k != 1)]


def next_input(k: int, wired) -> int:
    """The input after `k` among `choices(wired)` (an input not among them:
    the first)."""
    got = choices(wired)
    return got[(got.index(k) + 1) % len(got)] if k in got else got[0]


def fill(kind: str, wired) -> list[int]:
    """The table fill `kind` (one of `FILLS`) makes from the `wired` inputs."""
    ins = [1, *sorted(k for k in set(wired) if k != 1)]
    if kind == "alternate":
        return ins[:2] if len(ins) > 1 else [1, 0]
    if kind == "cycle":
        return ins if len(ins) > 1 else []
    if kind == "pattern":
        return [0]
    return []


def label(k: int) -> str:
    """How a face chip says input `k`: its number, · for the pattern."""
    return "·" if k == 0 else str(k)


def faces_of(sh: dict[str, Any] | None, table) -> int:
    """How many faces the section counts: the shape's (`read.shape`), else
    the table's length, else one row."""
    n = int(sh.get("faces", 0) or 0) if sh else 0
    return min(n or len(table) or ROW, FACE_TABLE_MAX)


def _send(panel, name: str, table) -> None:
    c = ui_client.of(panel)
    if c is not None:
        c.send(Command("face_inputs", name, {"table": [int(x) for x in table]}),
               label=f"faces {name}")


def _chip(words: str, ident: str, right: float, first: bool) -> bool:
    """A chip on this row while it fits left of `right`, else on the next."""
    if not first:
        spacing = imgui.get_style().item_spacing.x
        if imgui.get_item_rect_max().x + spacing + ui.chip_w(words) <= right:
            imgui.same_line()
    return ui.chip(f"{words}##{ident}")


def _faint(words: str) -> None:
    imgui.begin_disabled()
    imgui.text_wrapped(words)
    imgui.end_disabled()


def draw(panel, name: str, sh: dict[str, Any] | None) -> None:
    """Shape node `name`'s faces section; `sh` its catalog record
    (`ui_shape.shape`)."""
    c = ui_client.of(panel)
    got = c.face_inputs(name) if c is not None else None
    if got is None:
        _faint(NO_SHAPE)
        return
    table, wired = tuple(got["table"]), list(got["wired"])
    ui._micro("wired: " + (" ".join(str(k) for k in wired) or "none"), ui.FAINT)
    if not [k for k in wired if k != 1]:
        _faint(UNWIRED)
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    for i, (f, tip) in enumerate(zip(FILLS, FILL_TIPS)):
        if _chip(f, f"{name}.faces.fill.{i}", right, i == 0):
            _send(panel, name, fill(f, wired))
        if imgui.is_item_hovered():
            imgui.set_tooltip(tip)
    n = faces_of(sh, table)
    for f in range(min(n, SHOWN)):
        k = face_input(table, f)
        if _chip(f"{f + 1}:{label(k)}", f"{name}.faces.{f}", right, f == 0):
            _send(panel, name, with_face_input(table, f, next_input(k, wired), n))
        if imgui.is_item_hovered():
            imgui.set_tooltip(f"face {f + 1} shows "
                              + ("its pattern" if k == 0 else f"input {k} ({FACE_PORTS[k - 1]})")
                              + ": click for the next")
    if n > SHOWN:
        _faint(PAST.format(n=SHOWN))
