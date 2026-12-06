"""The panel's bridge to dkit (`hyperspace/dkit`), the measured shadcn kit
(its docs beside it, its tests, gallery and oracles in `hyperspace/dkit/dev`). ``HYPERSPACE_KIT=0``
switches it off: `ready` says so and every section that uses it draws
with the stock widgets instead (the effect strip's pads fall back to
packed sliders, `ui_fx.strip`).

What a section gets from here:

- `begin(panel)`: the frame's `uictx.Ui` — kept on the panel, so the kit's
  eased states (`ease.Anim`) and its focus model outlive the frame, its
  measured tables built once, not per frame; the draw list the current
  window's. The kit's clock steps once per imgui frame, however many
  sections ask (`_tick`).
- `block(h)`: a rectangle `h` tall in the window's flow at the cursor, for
  the kit to place into (the kit draws at screen positions: imgui's flow is
  told the block's size after, `end_block`).
- `row(cells)`: a page's row. Each `Cell` says how wide it is, how narrow
  it may get and whether it grows, and draws itself in the rectangle it is
  given; the row wraps to the content's width (`dkit.flex.flex_wrap`) and
  nothing in it passes the content's right edge. It is geometry, not the
  kit's look, so it works with ``HYPERSPACE_KIT=0`` too.
- `theme()`: the kit's token names in Hyperspace's palette — the black
  ground, the three greys, the one red (`ui.py`'s, read from the style
  `ui.apply_style` sets), never shadcn's neutrals: the kit's measurements
  transfer, its palette does not (its ROADMAP's standing caution).
"""

from __future__ import annotations

import importlib
import os
from collections.abc import Callable
from dataclasses import dataclass

from imgui_bundle import imgui

# what the panel uses of the kit, leaves first (hotreload.MODULES has them in this order)
KIT_MODULES = ("tokens", "ease", "icons", "rect", "flex", "tree", "box", "draw", "uictx",
               "wheel", "comp_button", "interact", "menu", "comp_context_menu")
STATE = "_kit"           # the panel's attribute: survives a reload of this module
ENV = "HYPERSPACE_KIT"   # "0": no kit, every section as it was drawn before

# the kit's faces, loaded into the atlas once (`load_faces`): kept across a
# reload of this module, as the atlas keeps them
_FACES: dict = globals().get("_FACES", {})
_MODS: dict = {}         # (filled on first use: a reload of this module re-reads the kit's)


def _import() -> dict:
    """The kit's modules by name (`hyperspace.dkit`)."""
    if not _MODS:
        _MODS.update({n: importlib.import_module(f"hyperspace.dkit.{n}") for n in KIT_MODULES})
    return _MODS


def enabled() -> bool:
    """Is the kit wanted: not switched off by ``HYPERSPACE_KIT=0``."""
    return os.environ.get(ENV, "1") != "0"


def ready() -> bool:
    """Can a section draw on the kit this frame: its faces are in the atlas
    — which `load_faces` puts there only when the kit is wanted and
    imported (with `ui.load_fonts`, so ``HYPERSPACE_KIT`` is read when a
    context's fonts load, not on each of the few hundred calls a frame)."""
    return bool(_FACES)


def mod(name: str):
    """One of the kit's modules (`KIT_MODULES`), imported."""
    return _import()[name]


def load_faces(io) -> None:
    """Put the kit's faces (Geist, the symbol fallback behind each) in the
    atlas, beside the panel's own: every time `ui.load_fonts` builds one
    (a new imgui context is a new atlas — the test rigs make one each —
    and the old faces went with the old one). In place, so a `Ui` holding
    the dict sees the new ones. Nothing without the kit, or with it
    switched off."""
    _FACES.clear()
    if not enabled():
        return
    _FACES.update(mod("draw").load_faces(io))


# ---------------------------------------------------------------- the theme

def _hex(c) -> str:
    """An imgui colour (ImVec4 or a 4-tuple) as the kit's "#rrggbbaa"."""
    r, g, b, a = (c.x, c.y, c.z, c.w) if hasattr(c, "x") else c
    return "#" + "".join(f"{round(min(max(v, 0.0), 1.0) * 255):02x}" for v in (r, g, b, a))


def theme() -> dict:
    """The kit's token names in the panel's palette: each from a name in
    `ui.py` or a colour `ui.apply_style` set, so a palette change there
    lands here. Built per call: `begin` keeps the panel's."""
    from . import ui  # (late: ui imports this module)
    s, put = imgui.get_style(), imgui.Col_

    def style(c) -> str:
        return _hex(s.color_(c))

    return {
        "background": style(put.window_bg),
        "foreground": _hex(ui.TEXT),
        "card": style(put.popup_bg),
        "popover": style(put.popup_bg),
        "popover-foreground": _hex(ui.TEXT),
        "primary": _hex(ui.RED),                  # the one red: a fill, a range
        "primary-foreground": _hex(ui.TEXT),
        "secondary": style(put.button),           # the panel's grey button
        "secondary-foreground": _hex(ui.TEXT),
        "muted": style(put.frame_bg),             # a track, a key cap
        "muted-foreground": _hex(ui.DIM),
        "accent": style(put.header),
        "border": _hex(ui.LINE),
        "input": style(put.border),
        "ring": _hex(ui.RED),                     # the panel's nav colour
        "destructive": _hex(ui.WARN),
        "sidebar": style(put.title_bg),
        "transparent": "#00000000",
    }


def tables() -> dict:
    """The panel's own reading of the kit's measured tables (`uictx.Ui.tables`):
    what a token name cannot say.

    - ``slider.track``: the panel's line grey. The kit's `muted` — the
      panel's frame grey — all but vanished on the black ground, so a slider
      at its low end read as a lone dot (the crossfader, at 0).
    - ``button.secondary.hover_fill``: the panel's own hovered button
      (`ui.apply_style`), for the literal the kit's dark table holds — an
      oklch mix rasterised on shadcn's neutral (#2f2f2f)."""
    hover = _hex(imgui.get_style().color_(imgui.Col_.button_hovered))
    return {"slider": {"track": ("border", 1.0)},
            "button": {"secondary": {"hover_fill": (hover, 1.0)}}}


# ---------------------------------------------------------------- per frame

_SHARED: dict = globals().get("_SHARED", {})   # `begin(None)`'s state: kept across a reload


def typing_in_menu(panel=None) -> bool:
    """Is a menu's search field live (`dkit.menu.searching`)?

    The loop's polled keys ask before they fire: the field reads characters
    with no ImGui text item active, so `io.want_capture_keyboard` is False
    while it is being typed into and a letter would otherwise reach the
    window's own keys (Q quits). False with no kit, which draws no field,
    and before the first section has drawn.
    """
    if not ready():
        return False
    holder = _SHARED if panel is None else panel.__dict__
    st = holder.get(STATE)
    return st is not None and mod("menu").searching(st["ui"])


def begin(panel=None):
    """The kit's `Ui` for what the current window draws next: kept on the
    panel (`STATE`) with its clock and theme, its draw list this window's.
    With no panel (a module-level helper — `ui.chip` — has none), one Ui
    for the process. Call `ready` first."""
    if panel is None:
        holder = _SHARED
    else:
        holder = panel.__dict__
    st = holder.get(STATE)
    if st is None:
        U, ease = mod("uictx"), mod("ease")
        # imgui's id stack, not the kit's raw key, tells two items apart: the
        # panel draws one param in two scopes on purpose (a chip and a check
        # for one FX, under different ``push_id``s), and imgui's own conflict
        # check runs in the panel's tests (`tests/panel/test_widget_ids_and_kit.py`)
        ui = U.Ui(None, _FACES, theme(), ease.Anim(), theme_name="dark", tables=tables(),
                  unique_keys=False)
        st = holder[STATE] = {"ui": ui, "frame": None}
    ui = st["ui"]
    _tick(st, ui)
    ui.dl = imgui.get_window_draw_list()
    return ui


def _tick(st: dict, ui) -> None:
    """Step the kit's clock once per imgui frame, at the first section that
    asks: its eases advance by the frame's dt, its duplicate-id check starts
    afresh, and the last input decides whether a focus ring shows
    (`Ui.frame_done`). A frame no section asks in is not counted: a folded
    section's eases hold, and pick up where they were."""
    fc = imgui.get_frame_count()
    if st["frame"] == fc:
        return
    if st["frame"] is not None:
        ui.frame_done(imgui.get_io().delta_time)
    st["frame"] = fc


def block(h: float) -> tuple[float, float, float, float]:
    """(x, y, w, h): a rectangle the full width of the window's content,
    `h` tall, at the cursor — the room a kit layout places into."""
    p = imgui.get_cursor_screen_pos()
    return p.x, p.y, imgui.get_content_region_avail().x, h


def end_block(rect: tuple[float, float, float, float]) -> None:
    """Tell imgui's flow the block `rect` was drawn: the cursor back to its
    corner, then the layout advanced by its size (`ItemSize`), so what
    follows is laid out after it and the window's scroll knows its extent
    (the kit placed its own items by screen position). No item is added:
    the kit control drawn last stays imgui's last item, which is what the
    panel's tooltip, menu and Learn calls after a widget act on — and a
    dummy over the block would be a second item on the same rect for
    anything that walks a section's items."""
    x, y, w, h = rect
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.internal.item_size(imgui.ImVec2(w, h))


# ---------------------------------------------------------------- a page's row

@dataclass
class Cell:
    """One item of a page's row (`row`).

    `w` is its natural width, from the function that measures the widget it
    draws (`ui.check_w`, `ui.chip_w`, `ui.button_w`, a text's
    `calc_text_size`). `least` is the narrowest it accepts: None, it is
    never drawn narrower than `w` (unless the whole content is); a width,
    it gives up room down to that before a later cell leaves the line.
    `grow` shares the room left on its line, as a flex item's does. `h` is
    its height, one frame when None.

    `draw(rect)` draws it, with `rect` its (x, y, w, h) on the screen. The
    cursor is at the rect's corner and the content region ends at the
    rect's right edge, so a stock call draws in place: a widget that takes
    the rest of its line (a width of -1) or cuts its words to it
    (`Panel._check`) fits the rect without being told its width.
    """
    w: float
    draw: Callable[[tuple[float, float, float, float]], object]
    least: float | None = None
    grow: float = 0.0
    h: float | None = None


def _flex():
    """dkit's flex layer alone: pure geometry, wanted with the kit off too."""
    return importlib.import_module("hyperspace.dkit.flex")


def row(cells, *, gap: float | None = None, line_gap: float | None = None,
        justify: str = "start") -> tuple[float, float, float, float]:
    """Lay `cells` out as one wrapping row at the cursor and draw them.

    The row is as wide as the content left on the line
    (`get_content_region_avail`). Cells go left to right `gap` apart (the
    style's item spacing); one that does not fit beside those before it,
    each at its least width, starts a new line `line_gap` under (the
    style's, too). On each line the cells that may shrink share what is
    missing, the ones that grow share what is left, and `justify` places
    the line (`dkit.flex.flex`'s). No cell is given a rect wider than the
    content, so none passes its right edge: a cell too wide for the content
    is alone on its line at the content's width, whatever its `least`.

    Each cell's `draw` runs with the cursor at its rect and the window's
    content region ending at the rect's right edge. Then imgui's flow is
    advanced by the whole block, as `end_block` does. Returns the block's
    (x, y, w, h); an empty row draws nothing and takes no room.
    """
    cells = list(cells)
    x, y, w, _ = block(0.0)
    if not cells:
        return x, y, w, 0.0
    F = _flex()
    st = imgui.get_style()
    fh = imgui.get_frame_height()
    items = [F.Item(w=min(c.w, w), h=fh if c.h is None else c.h, grow=c.grow,
                    least=min(c.w if c.least is None else c.least, c.w, w))
             for c in cells]
    got = F.flex_wrap(F.Rect(x, y, w, 0.0), items,
                      gap=st.item_spacing.x if gap is None else gap,
                      line_gap=st.item_spacing.y if line_gap is None else line_gap,
                      justify=justify, align="start", squeeze=True)
    win = imgui.internal.get_current_window()
    # where the window's content ends is what `get_content_region_avail`
    # and a negative item width measure from, and what a selectable or a
    # separator spans to: both are the cell's for the length of its draw
    content, work = win.content_region_rect, win.work_rect
    keep = content.max.x, work.max.x
    try:
        for c, r in zip(cells, got.rects):
            # on whole pixels, as imgui places its own items
            x0, x1 = float(int(r.x)), float(int(r.x + r.w))
            content.max.x = work.max.x = x1
            imgui.set_cursor_screen_pos(imgui.ImVec2(x0, r.y))
            c.draw((x0, r.y, x1 - x0, r.h))
    finally:
        content.max.x, work.max.x = keep
    rect = (x, y, w, got.h)
    end_block(rect)
    return rect
