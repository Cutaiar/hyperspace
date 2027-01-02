"""A param as a kit control (`ui_kit`, hyperspace/dkit): one function per kind of
param, each drawn into a rectangle a kit layout gave it, each keeping
everything a param widget is on the panel.

The rule every one of them keeps, and the reason the port is cheap: the
kit control's real imgui item — the slider_float, the invisible_button —
is the LAST item when the kit returns, and every panel behaviour on a param
widget acts on the last item. So the right-click menu (`Panel._ctx`, and
`_ctx_label` on a label), Learn's red frame (`_learn_frame`), the tooltip
(`_tip`, `_fine_tip`), ⇧-drag fine mode (`_fine`, `_fine_throw`), the
modulation dot (`_mod_dot`) and a picked desk control (`_ctx_pick`, through
`_ctx`) are the panel's own calls, made here exactly as `Panel._slider`,
`_check`, `_combo` and `_button` make them. Each control carries
``##<param id>``, so the panel driver (`tests/ui_driver.py`) finds it.

- `slider`: a CONTINUOUS param (log, tapered, integer, bipolar) — a header
  (label, readout) over the kit's slider; `slider_h` is its height;
- `vfader`: a 0 … 1 CONTINUOUS param as a vertical fader, the effect strip's mix;
- `switch`: a TOGGLE — its label, the kit's Switch at the row's end;
- `select`: an ENUM — the kit's Select, its rows the param's names;
- `toggles`: TOGGLEs side by side as one joined group, lit while on;
- `button`: a TRIGGER — the kit's Button;
- `pad`: two or three CONTINUOUS params as one XY pad (an XYZ volume with a
  third), a knob for each;
- `knob_field`: a CONTINUOUS param as a knob with its label and readout
  beside it; `knob_field_h` is its height. `dial` is the knob itself, the
  one a pad's axis turns too: it keeps everything `slider` keeps (menu,
  label menu, learn frame, FINE tooltip, ⇧ fine, detent snap, Ctrl+click
  typing, undo, the effective value, the desk pick's disabled look).

Which of a slider and a knob a CONTINUOUS param gets is the param's own
(`Param.widget`, a slider unless it says knob), honoured by the places
that size themselves from the control: `any_param`, `labelled`, `height`,
`labelled_h`, `form` and `inline_fader`. `slider` always draws a slider.
The panel's one-frame-tall calls — `inline_slider`, behind `Panel._slider`,
`_row` and `half` — draw a slider whatever the param asks: their rows are
laid out against one frame's height.

Every CONTINUOUS fader is drawn by its `FaderMarks`: unipolar, filled
from the left; bipolar, filled from its zero with a detent there; unity, a
multiplier filled from its 1 with a detent there; and a stepped (integer)
one with a tick per step, thinned where they would crowd.

A rectangle is (x, y, w, h) in screen pixels, as `ui_kit.block` gives one.

`group` frames whatever is drawn inside it with a thin rounded border and the
group's title set into the top edge; the border and its padding stay inside
the pane's width, and every control inside keeps its own behaviour. A param
label that starts with the title of the group it is drawn in is shown
without it (`group_label`): "Camera 1 yaw" reads "Yaw" in the frame
titled "Camera 1". The param's own label, which its menus and tooltips use,
is unchanged.
"""

from __future__ import annotations

import math
from contextlib import contextmanager
from dataclasses import dataclass
from typing import NamedTuple

from imgui_bundle import imgui

from . import ui, ui_client, ui_dial, ui_kit, ui_radio, ui_ribbon
from .paramspec import Kind, Widget
from .surface import Command
from .surface.schema import BIPOLAR, UNIPOLAR
from .ui_client import ParamView

TYPED = "_typed_texts"   # the panel's attribute: what is in the text field being typed in, by param
SELECT_SIZE = "sm"       # 28 tall, as `ui.FIELD_ROW_H`
BUTTON_SIZE = "sm"


def _m(name: str):
    return ui_kit._MODS.get(name) or ui_kit.mod(name)


def _dim(panel) -> bool:
    """A desk control is picked: every body is disabled
    (`ui_pane._body`), and the kit draws its own disabled look."""
    return bool(getattr(panel, "_picking", False))


def head_h() -> float:
    """A field header's height: the taller of the label's line and the readout's."""
    out = 0.0
    for font, size in (("micro", ui.FONT_MICRO), ("num", ui.FONT_NUM)):
        imgui.push_font(ui._FONTS[font], size)
        out = max(out, imgui.get_text_line_height())
        imgui.pop_font()
    return out


def slider_h() -> float:
    """A slider field's height: its header, a step, its slider."""
    return head_h() + _m("tokens").SPACE[1] + ui.FIELD_SLIDER_H


def text(dl, x: float, y: float, h: float, s: str, font: str, size: float, col) -> float:
    """`s` in one of the panel's faces, centred on a row `h` tall; its width."""
    imgui.push_font(ui._FONTS[font], size)
    try:
        ext = imgui.calc_text_size(s)
        dl.add_text(imgui.ImVec2(round(x), round(y + (h - ext.y) / 2)), ui.u32(col), s)
        return ext.x
    finally:
        imgui.pop_font()


def _label_hit(panel, a, x: float, y: float, w: float, h: float) -> None:
    """The label as an item, so a right-click on it opens the param's menu
    (`Panel._ctx_label`, as `_label_cell`'s does)."""
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.dummy(imgui.ImVec2(max(w, 1.0), max(h, 1.0)))
    panel._ctx_label(a)


# ---------------------------------------------------------------- group

_TITLES: list[str] = []   # the titles of the groups being drawn, innermost last


def group_label(title: str, label: str) -> str:
    """`label` without its leading `title` and the space after it, its first
    letter capitalised; `label` as it was when it does not start so or
    would be left empty."""
    head = title + " "
    if not title or not label.startswith(head) or not label[len(head):].strip():
        return label
    rest = label[len(head):]
    return rest[0].upper() + rest[1:]


def words_of(a, label: str | None = None) -> str:
    """The label a control for param `a` shows: `label` where given, else
    the param's own, without the title of the group it is drawn in."""
    if label is not None:
        return label
    return group_label(_TITLES[-1], a.label) if _TITLES else a.label


@contextmanager
def group(title: str):
    """Everything drawn in the block frames itself: a thin rounded border
    (`ui.LINE`, `ui.ROUND`) round it, `title` in the label face set into the
    top edge, padded by `tokens.SPACE[2]` each side. The content is as wide as
    the window's content less that padding both sides, so a form or a line
    of wrapped text in it stays inside the border. Without the kit, the
    block alone."""
    if not ui_kit.ready():
        yield
        return
    T = _m("tokens")
    pad = T.SPACE[2]
    hh = head_h()
    imgui.spacing()
    p0 = imgui.get_cursor_screen_pos()
    x, y, w = p0.x, p0.y, imgui.get_content_region_avail().x
    win = imgui.internal.get_current_window()
    right, region = win.work_rect.max.x, win.content_region_rect.max.x
    win.work_rect.max.x = right - pad
    win.content_region_rect.max.x = region - pad
    imgui.indent(pad)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x + pad, y + hh + T.SPACE[2]))
    _TITLES.append(title)
    try:
        yield
    finally:
        _TITLES.pop()
        imgui.unindent(pad)
        win.work_rect.max.x = right
        win.content_region_rect.max.x = region
    bottom = imgui.get_cursor_screen_pos().y + pad - imgui.get_style().item_spacing.y
    top = y + hh / 2
    dl = imgui.get_window_draw_list()
    tw = ui._micro_width(title)
    _frame(dl, x + 0.5, top + 0.5, w - 1.0, bottom - top - 1.0, ui.ROUND,
           x + pad - T.SPACE[1], x + pad + tw + T.SPACE[1])
    text(dl, x + pad, y, hh, title, "micro", ui.FONT_MICRO, ui.DIM)
    ui_kit.end_block((x, y, w, bottom - y))


def _frame(dl, x: float, y: float, w: float, h: float, r: float, gap0: float, gap1: float) -> None:
    """A rounded border round (x, y, w, h) as one stroke, its top edge open
    from `gap0` to `gap1` (x) for the title."""
    col = ui.u32(ui.LINE)
    half = math.pi / 2
    dl.path_line_to(imgui.ImVec2(gap1, y))
    for cx, cy, a in ((x + w - r, y + r, -half), (x + w - r, y + h - r, 0.0),
                      (x + r, y + h - r, half), (x + r, y + r, 2 * half)):
        dl.path_arc_to(imgui.ImVec2(cx, cy), r, a, a + half, 8)
    dl.path_line_to(imgui.ImVec2(gap0, y))
    dl.path_stroke(col, thickness=1.0)


# ---------------------------------------------------------------- slider

def slider(panel, k, pid: str, rect, label: str | None = None, *,
           head: bool = True) -> bool:
    """A CONTINUOUS param in `rect`: with `head` a header — its label (DIM,
    the label face, cut to fit) and readout (the readout face, `base →
    effective` in red while a lane rides it) — over the kit's slider; without,
    the slider alone, centred. A taper slides over its detents, with a tick
    at unity (`Panel._fader`'s notch); an integer over whole steps; a log
    range logarithmically, so Ctrl+click types a value. True when written."""
    T = _m("tokens")
    x, y, w, h = rect
    a = p = panel._view(pid)
    if head:
        hh = head_h()
        _head(panel, k, a, p, x, y, w, hh, label)
        sy = y + hh + T.SPACE[1]
    else:
        sy = y + (h - ui.FIELD_SLIDER_H) / 2
    return _slider(panel, k, a, p, x, sy, w, ui.FIELD_SLIDER_H)


def readout(label: str, value: str) -> str:
    """`value` without the words that repeat `label`: a param whose readout
    names itself for the stock slider's inside ("points 1.00", "12
    instance(s)") reads "1.00", "12" under a header that already says
    POINTS, INSTANCES. A word repeats the label when it shares its first
    four letters with one of the label's words; nothing left, `value` as
    it was."""
    words = {w.lower()[:4] for w in label.split() if len(w) >= 4}
    keep = [t for t in value.split(" ")
            if not (len(t) >= 4 and "".join(c for c in t.lower() if c.isalpha())[:4] in words)]
    out = " ".join(keep).strip()
    return out or value


def _head(panel, k, a, p, x, y, w, h, label) -> None:
    B, T = _m("box"), _m("tokens")
    value = panel._mod_text(p) if p.modulated else p.text()
    words = words_of(a, label)
    value = readout(words, value)
    tw = ui._readout_width(value)
    lab, val = B.flex(B.Rect(x, y, w, h), [B.Item(grow=1), B.Item(w=tw, shrink=0)],
                      direction="row", gap=T.SPACE[2])
    text(k.dl, lab.x, y, h, ui.fit_micro(words, lab.w), "micro", ui.FONT_MICRO, ui.DIM)
    text(k.dl, val.x, y, h, value, "num", ui.FONT_NUM, ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT)
    _label_hit(panel, a, lab.x, y, lab.w, h)


GRAB_PAD = 2.0            # px imgui's slider keeps between its frame and its grab, each end


def _box_words(k, x, y, w, h, words, font, size, col) -> None:
    """A value box's words (`interact.slider(box=True)` draws the box), in
    one of the panel's faces, centred, cut to fit."""
    imgui.push_font(ui._FONTS[font], size)
    shown = ui.fit_text(words, w - 2 * _m("tokens").SPACE[1])
    tw = imgui.calc_text_size(shown).x
    imgui.pop_font()
    text(k.dl, x + (w - tw) / 2, y - 1, h, shown, font, size, col)


def _slider(panel, k, a: ParamView, p: ParamView, x, y, w, h, box=None) -> bool:
    """The kit slider for param `a` (reading and writing `p`) in (x, y, w, h);
    `box`: (words, colour) to draw it as a value box (the kit's `slider(box=True)`) rather
    than a track."""
    I, tbl = _m("interact"), k.slider_tbl
    thumb = tbl["thumb"]
    span = w - thumb
    t0 = p.norm
    shown = (panel._mod_text(p) if p.modulated else p.text()).replace("%", "%%")
    if p.taper is not None:                 # the detents: the stock slider over positions
        steps = p.steps
        value, lo, hi, flags = float(p.position()), 0.0, float(steps), 0
    elif p.integer:
        steps = int(p.hi) - int(p.lo)
        value, lo, hi, flags = float(p.base), float(p.lo), float(p.hi), 0
    else:
        steps = 0
        value, lo, hi = float(p.base), float(p.lo), float(p.hi)
        flags = imgui.SliderFlags_.logarithmic if p.log else 0
    # the stock slider as tall as the row, its grab the kit thumb: a press
    # lands where the thumb is drawn (to imgui's 2 px grab padding)
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(0, (h - ui.FONT_NUM) / 2))
    imgui.push_style_var(imgui.StyleVar_.grab_min_size, thumb)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    fm = marks_of(panel, p)
    # Ctrl+click: a typed value is not snapped. Last frame's answer, read
    # before the slider writes this frame's: Enter ends the text entry on
    # the frame the value lands
    typed = bool(k.texting.get(a.id, False))
    try:
        changed, nv = I.slider(k, a.id, x, y, w, h, value, lo, hi, fine=False,
                               disabled=_dim(panel), fmt=shown, flags=flags, frac=t0,
                               origin=fm.origin, box=box is not None)
    finally:
        imgui.pop_font()
        imgui.pop_style_var(2)
    if box is not None:
        _box_words(k, x, y, w, h, box[0], "num", ui.FONT_NUM, box[1])
    # a ⇧-drag measured over imgui's own throw — its grab padding inside the
    # frame at each end — so a fine drag is a tenth of a plain one exactly,
    # whatever the track's width (on a short one the 4 px were 20 %)
    own, t = panel._fine(p, t0, x + thumb / 2 + GRAB_PAD, span - 2 * GRAB_PAD)
    if own:
        changed = t is not None             # a frame the mouse did not move writes nothing
        if changed:
            nv = round(t * steps) if p.taper is not None else p._value_of_norm(t)
    panel._fine_tip(a, p)
    panel._ctx(a)
    panel._learn_frame(a)
    cy = y + h / 2
    if box is None:                         # (a value box: no marks, no ghost on a track)
        marks(k.dl, fm, x + thumb / 2, span, cy, tbl["track_h"] / 2)
    if changed and not own and not typed:
        nv = _snap(p, fm, nv, span)      # a drag near a detent lands on it
    if p.modulated:                         # the effective value: a white tick on the track
        gx = x + thumb / 2 + span * min(max(p.eff_norm, 0.0), 1.0)
        k.dl.add_rect_filled(imgui.ImVec2(gx - 1.5, cy - 5), imgui.ImVec2(gx + 1.5, cy + 5),
                             ui.u32(ui_ribbon.ghost(panel, p)), 1.5)
        panel.ghosts += 1
    if not changed:
        return False
    if p.taper is not None:
        pos = min(max(round(nv), 0), steps)
        if pos == p.position():
            return False
        panel._set(p, {"norm": pos / steps}, drag=a.id)
    else:
        panel._set(p, {"value": float(round(nv) if p.integer else nv)}, drag=a.id)
    return True


LOG_ZERO = 1e-3           # the floor imgui's logarithmic slider uses where its range starts at 0


@dataclass(frozen=True)
class Reading:
    """What a `field` did this frame: `changed` when the value moved (`value`
    is the new one), `active` while the pointer holds the thumb, `let_go` on
    the frame it is released after an edit."""

    changed: bool
    value: float
    active: bool
    let_go: bool


def field_h() -> float:
    """The height `field` wants: a slider field's."""
    return slider_h()


def field(panel, k, key: str, rect, label: str, value: float, lo: float, hi: float,
          fmt: str, tip: str = "", *, whole: bool = False, log: bool = False,
          disabled: bool = False, origin: float | None = None) -> Reading:
    """A slider field with no `Param` behind it, in `rect` (`field_h` tall):
    `label` (DIM, cut to fit) and the readout (`fmt % value`) in a header over
    the kit's slider — the look `slider` gives a param. The caller owns the
    value: it reads `Reading.value` when `changed`. `whole` steps through whole
    numbers, `log` is logarithmic (`lo` > 0), `origin` the throw fraction the
    fill starts from (0, or the zero of a range that holds one). ⇧-drag is the
    panel's fine mode. The control's imgui id is ``##<key>`` and its item is
    the last one when this returns; `tip` shows over it."""
    B, T = _m("box"), _m("tokens")
    x, y, w, _ = rect
    value = float(value)
    log = log and lo >= 0 and hi > 0
    z = lo if lo > 0 else LOG_ZERO         # imgui's log scale starts from a floor where lo is 0
    t0 = ((math.log(value / z) / math.log(hi / z) if value > z else 0.0) if log
          else (value - lo) / ((hi - lo) or 1.0))
    if origin is None:
        origin = -lo / (hi - lo) if lo < 0 < hi else 0.0
    shown = fmt % (round(value) if whole else value) if "%" in fmt else fmt
    hh = head_h()
    tw = ui._readout_width(shown)
    lab, val = B.flex(B.Rect(x, y, w, hh), [B.Item(grow=1), B.Item(w=tw, shrink=0)],
                      direction="row", gap=T.SPACE[2])
    text(k.dl, lab.x, y, hh, ui.fit_micro(label, lab.w), "micro", ui.FONT_MICRO, ui.DIM)
    text(k.dl, val.x, y, hh, shown, "num", ui.FONT_NUM, ui.DIM if disabled else ui.TEXT)
    sy, sh = y + hh + T.SPACE[1], ui.FIELD_SLIDER_H
    thumb = k.slider_tbl["thumb"]
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(0, (sh - ui.FONT_NUM) / 2))
    imgui.push_style_var(imgui.StyleVar_.grab_min_size, thumb)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    try:
        changed, v = _m("interact").slider(
            k, key, x, sy, w, sh, value, lo, hi, fine=False, disabled=disabled,
            fmt=shown.replace("%", "%%"),
            flags=imgui.SliderFlags_.logarithmic if log else 0,
            frac=min(max(t0, 0.0), 1.0), origin=origin)
    finally:
        imgui.pop_font()
        imgui.pop_style_var(2)
    active = imgui.is_item_active()
    let_go = imgui.is_item_deactivated_after_edit()
    own, t = panel._fine_throw(t0, w - thumb - 2 * GRAB_PAD)
    if own:
        changed = t is not None
        if t is None:
            v = value
        elif log:
            v = lo if t <= 0.0 else z * (hi / z) ** t
        else:
            v = lo + t * (hi - lo)
    if tip and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(tip)
    if changed:
        if not math.isfinite(v):            # a typed "nan" or "inf" writes nothing
            return Reading(False, value, bool(active), False)
        v = min(max(round(v) if whole else v, lo), hi)
    return Reading(bool(changed), float(v), bool(active), bool(let_go))


def choice(panel, k, key: str, rect, names, cur: int, tip: str = "", *,
           disabled: bool = False) -> int | None:
    """A Select with no `Param` behind it, in `rect`: a row per name, `cur`
    checked. The chosen index when another is picked, else None. The
    control's imgui id is ``##<key>``; `tip` shows over it."""
    M = _m("menu")
    x, y, w, h = rect
    items = [M.Item(id=str(i), label=n, checked=i == cur) for i, n in enumerate(names)]
    cap = 2 * M.PAD + SELECT_ROWS_MAX * M.ITEM_H
    chosen, _open = _m("interact").select(
        k, key, x, y + (h - ui.FIELD_ROW_H) / 2, w,
        names[cur] if 0 <= cur < len(names) else "", items,
        size=SELECT_SIZE, disabled=disabled, max_h=cap)
    if tip and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(tip)
    if chosen is not None and int(chosen) != cur:
        return int(chosen)
    return None


def switch_row(panel, key: str, label: str, on: bool, tip: str = "") -> bool:
    """A switch with no `Param` behind it, at the cursor: the kit's small
    Switch and its words in the room `inline_check` takes, one hit over the
    whole row, its imgui id ``key``. True when clicked."""
    k = ui_kit.begin(panel)
    fh = imgui.get_frame_height()
    words = _check_words(label, fh)
    w = ui.check_w(words)
    x, y, _, _ = ui_kit.block(fh)
    sw, sh, _ = _m("tokens").SWITCH_SIZES["sm"]
    dim = _dim(panel)
    with _m("uictx").chrome(k):
        clicked, _out = _m("interact").switch(k, key, x + (fh - sw) / 2, y + (fh - sh) / 2, on,
                                               size="sm", disabled=dim, row=(x, y, w, fh))
        if tip and imgui.is_item_hovered():
            ui.tooltip(tip)
        if words:
            gap = imgui.get_style().item_inner_spacing.x
            imgui.set_cursor_screen_pos(imgui.ImVec2(x + fh + gap, y))
            imgui.align_text_to_frame_padding()
            imgui.text_colored(ui.TEXT if on else ui.DIM, words)
    ui_kit.end_block((x, y, w, fh))
    return bool(clicked) and not dim


def labelled_choice_h() -> float:
    """The row `labelled_choice` wants: a header and the select, as an enum's
    in `labelled_h`."""
    return head_h() + _m("tokens").SPACE[1] + ui.FIELD_ROW_H


def labelled_choice(panel, k, key: str, rect, label: str, names, cur: int,
                    tip: str = "") -> int | None:
    """`choice` under its label, laid out as `labelled` lays an enum: a row a
    pane stacks with its params. The chosen index, or None."""
    x, y, w, _ = rect
    hh = head_h()
    text(k.dl, x, y, hh, ui.fit_micro(label, w), "micro", ui.FONT_MICRO, ui.DIM)
    sy = y + hh + _m("tokens").SPACE[1]
    return choice(panel, k, key, (x, sy, w, ui.FIELD_ROW_H), names, cur, tip)


# ---------------------------------------------------------------- marks
#
# One abstraction draws every continuous fader: what kind of quantity it is
# says where its fill starts, where its detent is, and whether it has steps.

TICK_STRIDES = (1, 2, 4, 5, 10, 20, 25, 50, 100, 200, 250, 500, 1000)


@dataclass(frozen=True)
class FaderMarks:
    """How a CONTINUOUS param's fader is drawn, as the engine describes it
    (`surface.schema.fader_marks`).

    - `polarity`: UNIPOLAR (0..1-like, rests at 0 or the top: filled from
      the left), BIPOLAR (symmetric, neutral at 0: filled from the centre,
      a detent there) or UNITY (a multiplier neutral at 1: filled from 1, a
      detent there);
    - `origin`: the throw fraction the fill starts from;
    - `detent`: the throw fraction a drag snaps to (None: no detent), and
      `neutral` the value there — or, on a taper, the position;
    - `notches`: throw fractions marked above and below the track: the
      detent, and a taper's unity (an effect's speed at 1×);
    - `lo`, `hi`: a stepped (integer) param's whole range, ticked; 0, 0 for
      one without steps;
    - `home`: the throw fraction a double-click returns a knob to (None: none);
    - `log_range`: a logarithmic throw's (lo, hi) above 0, for a knob's
      scale ticks; None for any other."""

    polarity: str = UNIPOLAR
    origin: float = 0.0
    detent: float | None = None
    neutral: float | None = None
    notches: tuple[float, ...] = ()
    lo: int = 0
    hi: int = 0
    home: float | None = None
    log_range: tuple[float, float] | None = None


def marks_of(panel, p) -> FaderMarks:
    """`p`'s `FaderMarks` (a `ParamView`, or an id), as its
    description says them: from its range, its taper, and for an effect's
    own param its file's `@param` line."""
    v = panel._view_of(p)
    m = None if v is None else v.marks
    if not m:
        return FaderMarks()
    lr = m.get("log_range")
    return FaderMarks(polarity=m["polarity"], origin=m["origin"], detent=m["detent"],
                      neutral=m["neutral"], notches=tuple(m["notches"]), lo=m["lo"], hi=m["hi"],
                      home=m.get("home"), log_range=None if lr is None else (lr[0], lr[1]))


def ticks(lo: int, hi: int, span: float, gap: float | None = None) -> list[float]:
    """The throw fractions of a stepped range's ticks, `lo`…`hi` over
    `span` px: one per step while they are `gap` (`ui.TICK_GAP`) apart or
    more; past that every 2nd, 4th, 5th, 10th … whole value — the first
    stride that leaves the gap — and both ends always, an inner tick too
    close to an end left out."""
    gap = ui.TICK_GAP if gap is None else gap
    n = hi - lo
    if n <= 0 or span <= 0:
        return []
    step = span / n
    stride = next((s for s in TICK_STRIDES if step * s >= gap), None)
    if stride is None:
        return [0.0, 1.0]
    first = -(-lo // stride) * stride       # the first multiple of the stride at or above lo
    inner = [(v - lo) / n for v in range(first, hi + 1, stride)
             if (v - lo) * step >= gap and (hi - v) * step >= gap]
    return [0.0, *inner, 1.0]


def marks(dl, fm: FaderMarks, x0: float, span: float, cy: float, half: float) -> None:
    """A fader's marks over its throw (`x0`, `span` px; the track `half`
    tall each side of `cy`): a notch above and below at each of the
    marks' notches, and a stepped param's ticks under the track."""
    col = ui.u32(ui.FAINT)
    for t in fm.notches:
        nx = x0 + span * t
        dl.add_line(imgui.ImVec2(nx, cy - half - ui.FIELD_NOTCH - 3),
                    imgui.ImVec2(nx, cy - half - ui.FIELD_NOTCH), col, 1.5)
        dl.add_line(imgui.ImVec2(nx, cy + half + ui.FIELD_NOTCH),
                    imgui.ImVec2(nx, cy + half + ui.FIELD_NOTCH + 3), col, 1.5)
    if fm.hi > fm.lo:
        tc = ui.u32(ui.TICK)
        y0 = cy + half + ui.FIELD_NOTCH
        for t in ticks(fm.lo, fm.hi, span):
            tx = round(x0 + span * t) + 0.5
            dl.add_line(imgui.ImVec2(tx, y0), imgui.ImVec2(tx, y0 + ui.TICK_H), tc, 1.0)


def _snap(p: ParamView, fm: FaderMarks, nv: float, span: float) -> float:
    """A dragged fader's new value `nv` (a taper's position) moved onto
    its marks' detent when it lands within `ui.DETENT_PX` of it."""
    if fm.detent is None or fm.neutral is None or span <= 0:
        return nv
    try:
        t = nv / p.taper.steps if p.taper is not None else float(p._norm_of(nv))
    except Exception:  # noqa: BLE001 — a value the param cannot place
        return nv
    return fm.neutral if abs(t - fm.detent) * span <= ui.DETENT_PX else nv


# ---------------------------------------------------------------- pads
#
# An XY pad replaces a pair of sliders (`@pair` in an effect file), an XYZ
# volume a triple (`@volume`): a square a click or a drag sets X and Y on,
# the depth drawn as a halo about the dot, and a knob per axis. Each param
# keeps its own id, routes and learn: the knob is the param's control (its
# `##<id>`, menu, learn frame and tooltip); the square writes the bases, as
# a slider does. Modelled on the X/Y pads of Harmor and FL Studio.

PAD_LABEL_GAP = 4.0       # px between a knob and its words under it


def _norm_write(p: ParamView, t: float) -> Command | None:
    """The command that writes throw fraction `t` (0..1) to `p`'s base as its
    slider would: a taper's detent, an integer's whole value, else the
    range's own (log) mapping. None when the base would not move."""
    t = min(max(float(t), 0.0), 1.0)
    if p.taper is not None:
        pos = round(t * p.taper.steps)
        if pos == p.position():
            return None
        return Command("set", p.id, {"norm": pos / p.taper.steps})
    v = p._value_of_norm(t)
    if p.integer:
        v = round(v)
    if v == p.base:
        return None
    return Command("set", p.id, {"value": float(v)})


def _drag(panel, key: str, writes, label: str) -> bool:
    """`writes` (commands, a None among them writing nothing) as this
    frame's write of the held control `key`: one undo step however long it
    is held. True when anything was written."""
    cmds = [c for c in writes if c is not None]
    c = ui_client.of(panel)
    if not cmds or c is None:
        return False
    c.drag(key, *cmds, label=label)
    return True


def _held(panel, key: str, active: bool, start):
    """The unrounded state of the drag on item `key` (a pad's or a knob's):
    started from `start()` (the throw fractions it moves) on the frame it
    is pressed, kept while it is held, gone once it is let go — so a slow
    drag over a taper's detents adds up, rather than rounding back to the
    detent it began on every frame. None while `key` is not held."""
    store = panel.__dict__.setdefault("_kit_held", {})
    if not active:
        store.pop(key, None)
        return None
    got = store.get(key)
    if got is None:
        got = store[key] = {"t": list(start()), "fine": False}
    return got


def _knob_layout(w: float, n: int) -> tuple[float, bool]:
    """The square's side in a pad `w` wide with `n` knobs, and whether the
    knobs stand in a column beside it (else in a row under it)."""
    T = _m("tokens")
    if w - ui.KNOB_COL - T.SPACE[3] >= ui.PAD_MIN:
        return min(w - ui.KNOB_COL - T.SPACE[3], ui.PAD_MAX), True
    return min(w, ui.PAD_MAX), False


def knob_h() -> float:
    """A knob with its readout under it: two lines, its letter and value,
    and under them where a lane rides it the effective value (`knob`)."""
    return 2 * ui.KNOB_R + PAD_LABEL_GAP + 2 * head_h()


def pad_h(w: float, n: int) -> float:
    """A pad's height `w` wide with `n` (2 or 3) params: its header, the
    square, and the knobs under it where they do not fit beside."""
    T = _m("tokens")
    side, beside = _knob_layout(w, n)
    body = max(side, n * knob_h() + (n - 1) * T.SPACE[2]) if beside else side + T.SPACE[3] + knob_h()
    return head_h() + T.SPACE[1] + body


def pad(panel, k, pids, label: str, rect, flip: str = "", regions: dict | None = None) -> dict:
    """Two params (an XY pad) or three (an XYZ volume) in `rect`: a header
    (the pad's label), the square, and a knob per axis, its value under it.
    `flip` names the square's axes ("x", "y") whose param runs the other
    way (a y-down param): the square shows it reversed, so up on the pad is
    up on screen; its knob keeps the param's own direction. `regions`: a knob's
    `Region`, by param id. Returns {param id: (its knob's min, max)} for a caller that frames them
    again (`ui_fx._relearn_frame`)."""
    T = _m("tokens")
    x, y, w, _h = rect
    acts = ps = [panel._view(pid) for pid in pids]
    hh = head_h()
    # the head is the label alone: each knob says its value under it
    text(k.dl, x, y, hh, ui.fit_micro(label, w), "micro", ui.FONT_MICRO, ui.DIM)
    top = y + hh + T.SPACE[1]
    side, beside = _knob_layout(w, len(pids))
    _square(panel, k, acts, ps, x, top, side, label, flip)
    out = {}
    kw = 2 * ui.KNOB_R
    for i, (a, p) in enumerate(zip(acts, ps)):
        if beside:
            kx = x + side + T.SPACE[3] + (w - side - T.SPACE[3] - kw) / 2
            ky = top + i * (knob_h() + T.SPACE[2])
        else:
            cell = w / len(pids)
            kx, ky = x + i * cell + (cell - kw) / 2, top + side + T.SPACE[3]
        room = ui.KNOB_COL if beside else w / len(pids)
        out[a.id] = knob(panel, k, a, p, kx, ky, "xyz"[i], room, (regions or {}).get(a.id))   # its tooltip names it in full
    return out


def _square(panel, k, acts, ps, x, y, side, label, flip: str = "") -> None:
    """The pad's square: X right, Y up, a click or a drag sets both bases
    at the pointer, each axis onto its detent within `ui.DETENT_PX` of it
    (⇧ held: a tenth of the drag, from where they were); the
    dot at the bases, the effective values a white dot while a lane rides
    either, and a volume's depth a halo about each. An axis in `flip` is
    drawn and dragged reversed (`pad`)."""
    dl = k.dl
    px, py = ps[0], ps[1]
    fx, fy = "x" in flip, "y" in flip

    def view(t, flipped):                   # a throw fraction to the square's, and back
        return 1.0 - t if flipped else t
    fms = [marks_of(panel, p) for p in ps]
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    imgui.invisible_button(f"##pad.{acts[0].id}", imgui.ImVec2(side, side))
    active, hovered = imgui.is_item_active(), imgui.is_item_hovered()
    if hovered:
        ui.tooltip(f"{label}: x {acts[0].label}, y {acts[1].label}"
                   + (f", z (the halo) {acts[2].label}" if len(acts) > 2 else "")
                   + f"\ndrag to set x and y together\n{ui.FINE_TIP}")
    st = _held(panel, f"pad.{acts[0].id}", active and not _dim(panel),
               lambda: (view(px.norm, fx), view(py.norm, fy)))
    if st is not None:
        io = imgui.get_io()
        st["fine"] = st["fine"] or io.key_shift
        if st["fine"]:
            # relative from the moment ⇧ joins until the button comes up, a
            # tenth while it is held and whole once it is let go — never a
            # jump to the pointer (as `Panel._fine` keeps a slider's drag)
            rate = ui.FINE if io.key_shift else 1.0
            st["t"][0] = min(max(st["t"][0] + io.mouse_delta.x / side * rate, 0.0), 1.0)
            st["t"][1] = min(max(st["t"][1] - io.mouse_delta.y / side * rate, 0.0), 1.0)
        else:
            m = imgui.get_mouse_pos()
            st["t"] = [(m.x - x) / side, 1.0 - (m.y - y) / side]
        tx, ty = view(st["t"][0], fx), view(st["t"][1], fy)
        if not st["fine"]:                  # a plain drag near an axis's detent lands on it
            tx, ty = (s.detent if s.detent is not None and abs(t - s.detent) * side <= ui.DETENT_PX
                      else t for s, t in zip(fms, (tx, ty)))
            st["t"] = [view(tx, fx), view(ty, fy)]     # ⇧ joining later starts from the snap
        _drag(panel, f"pad.{acts[0].id}", (_norm_write(px, tx), _norm_write(py, ty)), label)
    # the ground, a frame, the neutral cross and the quarters
    r0, r1 = imgui.ImVec2(x, y), imgui.ImVec2(x + side, y + side)
    dl.add_rect_filled(r0, r1, ui.u32(ui.PAD_BG), ui.ROUND)
    dl.add_rect(r0, r1, ui.u32(ui.RED if active else ui.LINE), ui.ROUND, 1.5 if active else 1.0)
    for q in (0.25, 0.75):
        c = ui.u32(ui.LINE)
        dl.add_line(imgui.ImVec2(x + side * q, y + 2), imgui.ImVec2(x + side * q, y + side - 2), c, 1.0)
        dl.add_line(imgui.ImVec2(x + 2, y + side * q), imgui.ImVec2(x + side - 2, y + side * q), c, 1.0)
    nx = view(fms[0].detent if fms[0].detent is not None else 0.5, fx)
    ny = view(fms[1].detent if fms[1].detent is not None else 0.5, fy)
    c = ui.u32(ui.FAINT)
    dl.add_line(imgui.ImVec2(x + side * nx, y + 2), imgui.ImVec2(x + side * nx, y + side - 2), c, 1.0)
    dl.add_line(imgui.ImVec2(x + 2, y + side * (1 - ny)), imgui.ImVec2(x + side - 2, y + side * (1 - ny)),
                c, 1.0)

    def at(tx, ty):
        return imgui.ImVec2(x + side * min(max(tx, 0.0), 1.0), y + side * (1 - min(max(ty, 0.0), 1.0)))

    def halo(t):                            # a volume's depth: a ring about the dot
        return ui.PAD_DOT_R + 4 + t * side * 0.15

    dot = at(view(px.norm, fx), view(py.norm, fy))
    # the crosshair through the dot, the value fill's red
    fill = ui.u32(ui.FILL)
    dl.add_line(imgui.ImVec2(dot.x, y + 1), imgui.ImVec2(dot.x, y + side - 1), fill, 2.0)
    dl.add_line(imgui.ImVec2(x + 1, dot.y), imgui.ImVec2(x + side - 1, dot.y), fill, 2.0)
    dl.push_clip_rect(r0, r1, True)
    if len(ps) > 2:
        dl.add_circle_filled(dot, halo(ps[2].norm), ui.u32(ui.FILL), 48)
        dl.add_circle(dot, halo(ps[2].norm), ui.u32(ui.RED), 48, 1.5)
    if any(p.modulated for p in ps):        # where the lanes have it now
        ghost = ui.u32(ui_ribbon.ghost(panel, next(p for p in ps if p.modulated)))
        g = at(view(px.eff_norm, fx), view(py.eff_norm, fy))
        dl.add_line(dot, g, ghost, 1.5)
        if len(ps) > 2:
            dl.add_circle(g, halo(ps[2].eff_norm), ghost, 48, 1.5)
        dl.add_circle_filled(g, ui.PAD_DOT_R * 0.6, ghost, 24)
        panel.ghosts += 1
    dl.pop_clip_rect()
    dl.add_circle_filled(dot, ui.PAD_DOT_R, ui.u32(ui.RED), 32)
    dl.add_circle(dot, ui.PAD_DOT_R + (3 if active or hovered else 1.5),
                  ui.u32(ui.TEXT), 32, 2.0 if active or hovered else 1.5)


# ---------------------------------------------------------------- knobs
#
# A knob is a param's control as a slider is: its `##<id>` item last, so the
# panel's menu, label menu, learn frame, tooltip and desk pick act on it, and
# every write lands on the base. It turns by a vertical drag (up raises it)
# over `ui.KNOB_THROW` px; ⇧ held, a tenth as far (none for an integer, as a
# slider has none). A drag is relative: it adds up unrounded (`_held`), so a
# slow one crosses a taper's detents, and it lands on its marks' detent
# when it comes within `ui.DETENT_PX` of it — once it has been outside that
# zone, so a drag that starts on the detent moves off it by a pixel. A
# double-click returns it to its detent (or, for an effect's param with no
# detent, the file's default). Ctrl+click types a value: imgui's own text
# entry over the knob (`temp_input_text`, as `imgui.slider_float` does it),
# in the slider's units — a taper's detent, an integer's whole value, else
# the value — and, like a slider's, not snapped. While a desk control is
# picked it is disabled and drawn faded.
#
# Its look comes from the param, as a fader's does from `marks_of`:
# unipolar, an arc filled from the start; bipolar or unity, filled from the
# detent with a notch there, lit while the base sits on it; a log range,
# 1-2-5 scale ticks round it (`ui_dial.ticks`); integer or tapered steps, a
# dot per step (thinned as `ticks` thins a fader's); `wrap`, endless — a
# whole ring with no stops, the value wrapping round it; and while a lane
# rides it the effective value a white dot on the ring with the span from
# the base to it.


class Region(NamedTuple):
    """A part of a knob's throw marked on its ring, `lo` … `hi` in throw fractions: solid inside, dashed
    outside, a tick at an end that is a wall (`wall_lo`, `wall_hi`). `words` say it in the knob's hover."""

    lo: float
    hi: float
    wall_lo: bool = False
    wall_hi: bool = False
    words: str = ""


REGION_MIN = 0.03       # of the throw: a region narrower than this cannot be seen, or turned to by hand
DASHES = 12             # the dashes a whole ring takes
WALL_TICK = 3.0         # px a wall's tick stands out each side of the ring


def _dashes(dl, cx: float, cy: float, r: float, t0: float, t1: float, col: int, w: float) -> None:
    """The ring from `t0` to `t1` in dashes that stay where they are as the ends move."""
    step = 1.0 / DASHES
    for i in range(int(t0 / step), DASHES):
        a, b = max(i * step, t0), min((i + 0.55) * step, t1)
        if a >= t1:
            break
        if b > a:
            dl.add_line(at(cx, cy, r, ui_dial.angle(a)), at(cx, cy, r, ui_dial.angle(b)), col, w)


def _region(dl, part: Region, cx: float, cy: float, r: float, w: float, fade: float) -> None:
    """`part` as a knob's ring. One under `REGION_MIN` is not drawn as a sliver: the ring is dashed all
    round, a caution triangle in its gap."""
    fine = part.hi - part.lo < REGION_MIN
    dash, c = _ink(ui.FAINT, fade), ui.CAUTION
    if fine:
        _dashes(dl, cx, cy, r, 0.0, 1.0, dash, w / 2)
        size = ui.FONT_MICRO
        _m("draw").icon(dl, "triangle_alert", cx - size / 2, cy + r - size / 2, size, (c.x, c.y, c.z, c.w * fade))
        return
    _dashes(dl, cx, cy, r, 0.0, part.lo, dash, w / 2)
    _dashes(dl, cx, cy, r, part.hi, 1.0, dash, w / 2)
    arc(dl, cx, cy, r, part.lo, part.hi, _ink(ui.SOFT, fade), w)


def _walls(dl, part: Region, cx: float, cy: float, r: float, w: float, fade: float) -> None:
    """`part`'s ticks, over the pointer's dot: a wall right beside it is the one that matters."""
    if part.hi - part.lo < REGION_MIN:
        return
    for wall, t in ((part.wall_lo, part.lo), (part.wall_hi, part.hi)):
        if wall:
            u = ui_dial.angle(t)
            dl.add_line(at(cx, cy, r - WALL_TICK, u), at(cx, cy, r + w / 2 + WALL_TICK, u),
                        _ink(ui.CAUTION, fade), 2.0)


def _ink(col, fade: float = 1.0) -> int:
    """`col` as the draw list takes it, its alpha × `fade` (a disabled knob's)."""
    return ui.u32(imgui.ImVec4(col.x, col.y, col.z, col.w * fade))


def at(cx: float, cy: float, r: float, a: float) -> imgui.ImVec2:
    """The point `r` from (`cx`, `cy`) at screen angle `a`."""
    return imgui.ImVec2(cx + math.cos(a) * r, cy + math.sin(a) * r)


def arc(dl, cx: float, cy: float, r: float, t0: float, t1: float, col: int, w: float,
        endless: bool = False) -> None:
    """A stroke of colour `col` (packed) along a knob's throw from `t0` to
    `t1`, either order — `ui_dial.angle`'s, or with `endless` a whole turn
    per unit from straight up (`ui_dial.turn_angle`)."""
    if endless:
        a0 = -math.pi / 2 + 2 * math.pi * min(t0, t1)
        a1 = -math.pi / 2 + 2 * math.pi * max(t0, t1)
    else:
        a0, a1 = sorted((ui_dial.angle(t0), ui_dial.angle(t1)))
    if a1 - a0 < 1e-3:
        return
    dl.path_arc_to(imgui.ImVec2(cx, cy), r, a0, a1, max(6, int((a1 - a0) * r / 3)))
    dl.path_stroke(col, thickness=w)


def _typed_text(p: ParamView) -> str:
    """The value Ctrl+click puts in the field, in the slider's units."""
    if p.taper is not None:
        return str(p.position())
    if p.integer:
        return str(int(p.base))
    return f"{float(p.base):.6g}"


def _typed(p: ParamView, v: float) -> Command | None:
    """The command that writes a typed value `v` (the slider's units) to
    `p`'s base, unsnapped; None for a non-finite value, which writes nothing."""
    if not math.isfinite(v):
        return None
    if p.taper is not None:
        pos = min(max(round(v), 0), p.taper.steps)
        return Command("set", p.id, {"norm": pos / p.taper.steps})
    return Command("set", p.id, {"value": float(round(v) if p.integer else v)})


def _turn(p: ParamView | _Raw, fm: FaderMarks, st: dict, dy: float) -> float:
    """A held knob moved `dy` px (down positive): its unrounded throw `st`
    turned, wrapped or clamped, and where that lands the knob — on the detent
    when a plain drag comes back within `ui.DETENT_PX` of it."""
    io = imgui.get_io()
    fine = io.key_shift and not p.integer
    t = st["t"][0] - dy / ui.KNOB_THROW * (ui.FINE if fine else 1.0)
    lo, hi = st.get("ends", (0.0, 1.0))
    t = ui_dial.wrap(t) if p.wrap else min(max(t, lo), hi)
    st["t"][0] = t
    land = t
    if fm.detent is not None and not p.wrap:
        near = abs(t - fm.detent) * ui.KNOB_THROW <= ui.DETENT_PX
        if near and st.get("out") and not fine:
            land = fm.detent
        elif not near:
            st["out"] = True
    return land


def _entry(panel, a: ParamView, p: ParamView, x0: float, y0: float, side: float, iid: int) -> bool:
    """Ctrl+click's text entry over a param's knob (`_typed_over`). True when
    a typed value was written."""
    v = _typed_over(a.id, _typed_text(p), x0, y0, side, iid)
    cmd = None if v is None else _typed(p, v)
    c = ui_client.of(panel)
    if cmd is None or c is None:
        return False
    c.send(cmd, label=a.label)
    return True


def _typed_over(key: str, now: str, x0: float, y0: float, side: float, iid: int) -> float | None:
    """The text entry over a knob whose square is at (`x0`, `y0`), `side`
    across, opened on `now`: imgui's own (`temp_input_text`) in the readout
    face, as wide as `ui.KNOB_ENTRY_W` and as tall as the square, so the
    click that opened it lands inside it. The number typed this frame, else
    None."""
    w = max(side, ui.KNOB_ENTRY_W)
    bb = imgui.internal.ImRect(x0, y0, x0 + w, y0 + side)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    imgui.push_style_var(imgui.StyleVar_.frame_padding,
                         imgui.ImVec2(imgui.get_style().frame_padding.x, (side - ui.FONT_NUM) / 2))
    try:
        edited, s = imgui.internal.temp_input_text(
            bb, iid, f"##{key}", now,
            imgui.InputTextFlags_.auto_select_all | imgui.InputTextFlags_.chars_scientific)
    finally:
        imgui.pop_style_var()
        imgui.pop_font()
    if not edited:
        return None
    try:
        return float(s)
    except ValueError:
        return None


def dial(panel, k, a: ParamView, p: ParamView, cx: float, cy: float, r: float,
         region: Region | None = None) -> tuple[bool, tuple]:
    """The knob for param `a` (reading and writing `p`), radius `r` about
    (`cx`, `cy`): its item, its turn, its marks (the section's rules above). With a
    `region` its ring is that region, the base a red dot on it.
    Returns (written, its item's (min, max))."""
    fm = marks_of(panel, p)
    dim = _dim(panel)
    io = imgui.get_io()
    label = f"##{a.id}"
    x0, y0, side = cx - r, cy - r, 2 * r
    iid = imgui.get_id(label)
    typing = imgui.internal.temp_input_is_active(iid)
    if dim:
        imgui.begin_disabled()
    if typing:                              # the field is the item; no button under it
        imgui.internal.item_add(imgui.internal.ImRect(x0, y0, x0 + side, y0 + side), iid)
    else:
        imgui.set_cursor_screen_pos(imgui.ImVec2(x0, y0))
        imgui.invisible_button(label, imgui.ImVec2(side, side))
        typing = bool(imgui.is_item_activated() and io.key_ctrl and not dim)
    if dim:
        imgui.end_disabled()
    active = imgui.is_item_active() and not typing
    hovered = imgui.is_item_hovered()
    rect = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    moved = False
    if not dim and not typing:
        write = None
        st = _held(panel, f"knob.{a.id}", active, lambda: (p.norm,))
        if st is not None:
            if "out" not in st:             # the press frame: motion before it is not a drag
                st["out"] = fm.detent is None or \
                    abs(p.norm - fm.detent) * ui.KNOB_THROW > ui.DETENT_PX
            elif io.mouse_delta.y:
                write = _norm_write(p, _turn(p, fm, st, io.mouse_delta.y))
        if hovered and imgui.is_mouse_double_clicked(0):
            home = fm.home
            if home is not None:
                write = _norm_write(p, home) or write
                if st is not None:          # the second press held on into a drag: from home
                    st["t"][0], st["out"] = home, False
        moved = _drag(panel, f"knob.{a.id}", (write,), a.label)
    if not typing:                          # (no tooltip over the field being typed in)
        panel._fine_tip(a, p)
        if region is not None and region.words and hovered:
            ui.tooltip(region.words)        # a line more in the same hover
    if active and not hovered and io.key_shift and not p.integer:
        ui.tooltip(ui.FINE_TIP)             # a fine drag gone off the knob: no hover to show it
    panel._ctx(a)
    panel._learn_frame(a)
    _draw_dial(panel, k.dl, p, fm, cx, cy, r, hot=active or hovered,
               fade=imgui.get_style().disabled_alpha if dim else 1.0, region=region)
    if typing:                              # over the knob, drawn last
        moved = _entry(panel, a, p, x0, y0, side, iid) or moved
    return moved, rect


def _draw_dial(panel, dl, p: ParamView | _Raw, fm: FaderMarks, cx: float, cy: float, r: float, *,
               hot: bool, fade: float, region: Region | None = None) -> None:
    """A knob's picture (the section's rules above): its track, fill,
    marks, cap and pointer, and the effective value while a lane rides it."""
    ring = r - 3
    w = ui.KNOB_TRACK
    t = p.norm
    endless = bool(p.wrap)
    track, fill = _ink(ui.LINE, fade), _ink(ui.RED, fade)
    if endless:
        dl.add_circle(imgui.ImVec2(cx, cy), ring, track, 48, w)
        u = ui_dial.turn_angle(t)
        dl.add_circle_filled(at(cx, cy, ring, u), w * 0.9, fill, 12)
    else:
        u = ui_dial.angle(t)
        if region is None:
            arc(dl, cx, cy, ring, 0.0, 1.0, track, w)
            arc(dl, cx, cy, ring, fm.origin, t, fill, w)
        else:
            _region(dl, region, cx, cy, ring, w, fade)
            dl.add_circle_filled(at(cx, cy, ring, u), w * 0.9, fill, 12)
            _walls(dl, region, cx, cy, ring, w, fade)
        _marks(dl, p, fm, cx, cy, r, fade)
    dl.add_circle_filled(imgui.ImVec2(cx, cy), ring - w - 1,
                         _ink(ui.FAINT if hot else ui.LINE, fade), 24)
    dl.add_line(at(cx, cy, 3, u), at(cx, cy, ring - 1, u), _ink(ui.TEXT, fade), 2.5)
    if p.modulated:                         # where the lanes have it now
        g = p.eff_norm
        ghost = ui_ribbon.ghost(panel, p)
        span = _ink(imgui.ImVec4(ghost.x, ghost.y, ghost.z, ghost.w * 0.35), fade)
        if endless:
            arc(dl, cx, cy, ring + 3, t, g, span, 2.0, endless=True)
            ga = ui_dial.turn_angle(g)
        else:
            arc(dl, cx, cy, ring + 3, t, g, span, 2.0)
            ga = ui_dial.angle(g)
        if region is not None:              # a white dot on a bright ring: a dark edge parts them
            dl.add_circle_filled(at(cx, cy, ring, ga), w * 0.9 + 1.5, _ink(ui.PALETTE_INK, fade), 12)
        dl.add_circle_filled(at(cx, cy, ring, ga), w * 0.9, _ink(ghost, fade), 12)
        panel.ghosts += 1


def _marks(dl, p: ParamView | _Raw, fm: FaderMarks, cx: float, cy: float, r: float, fade: float) -> None:
    """A stopped knob's marks outside its ring: a log range's 1-2-5 ticks
    (the decades longer), a stepped range's dots, and its notches — the
    detent lit while the base is on it."""
    logged = fm.log_range
    if logged is not None:
        lo, hi = logged
        for v, named in ui_dial.ticks(lo, hi):
            a = ui_dial.angle(p._norm_of(v))
            dl.add_line(at(cx, cy, r + 1, a), at(cx, cy, r + (5 if named else 3), a),
                        _ink(ui.DIM if named else ui.FAINT, fade), 1.5 if named else 1.0)
    lo, hi = (fm.lo, fm.hi) if fm.hi > fm.lo else \
        ((0, p.taper.steps) if p.taper is not None and logged is None else (0, 0))
    if hi > lo:
        dot = _ink(ui.TICK, fade)
        for s in ticks(lo, hi, (r + 3) * ui_dial.SWEEP):
            dl.add_circle_filled(at(cx, cy, r + 3, ui_dial.angle(s)), 1.2, dot, 8)
    for n in fm.notches:
        lit = n == fm.detent and abs(p.norm - n) < 1e-6
        a = ui_dial.angle(n)
        dl.add_line(at(cx, cy, r + 1, a), at(cx, cy, r + 6, a),
                    _ink(ui.RED if lit else ui.FAINT, fade), 3.0 if lit else 1.5)


def knob(panel, k, a: ParamView, p: ParamView, x, y, words: str, room: float | None = None,
         region: Region | None = None):
    """A pad's knob for param `a` (reading and writing `p`), `ui.KNOB_R`
    about its centre, its square's corner at (x, y) — `dial`'s knob — with
    its words under it: `words`, its value, and where a lane rides it the
    effective value on a line of its own. Returns its item's rect."""
    r = ui.KNOB_R
    cx, cy = x + r, y + r
    _moved, rect = dial(panel, k, a, p, cx, cy, r, region)
    dl = k.dl
    hh = head_h()
    # the readout, each line inside the knob's column `room`: its letter and
    # the base, then — a lane riding it — "→ effective" on a line of its own
    # (`base → effective` on one line runs past the column)
    room = ui.KNOB_COL if room is None else room
    col = ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT
    value = p.text()
    ty = y + 2 * r + PAD_LABEL_GAP
    lw = ui._micro_width(words)
    vw = ui._readout_width(value)
    if lw + vw + 4 <= room:                 # side by side, centred under the knob
        x0 = cx - (lw + 4 + vw) / 2
        text(dl, x0, ty, hh, words, "micro", ui.FONT_MICRO, ui.DIM)
        text(dl, x0 + lw + 4, ty, hh, value, "num", ui.FONT_NUM, col)
    else:
        _centred(dl, cx, ty, hh, value, room, col)
    if p.modulated:
        _centred(dl, cx, ty + hh, hh, f"→ {panel._eff_text(p)}", room, col)
    return rect


def knob_field_h() -> float:
    """A knob field's height: its knob with the room its marks take round
    it, or its three lines of words (label, value, effective), the taller."""
    return max(2 * (ui.KNOB_R + ui.KNOB_MARGIN), 3 * head_h())


def knob_field(panel, k, pid: str, rect, label: str | None = None,
               region: Region | None = None) -> bool:
    """A CONTINUOUS param as a knob in `rect` (`knob_field_h` tall): the
    knob at the left, and beside it its label (DIM, the label face, cut to
    fit; a right-click on it opens the param's menu), its value in the
    readout face, and while a lane rides it "→ effective" under that, both
    in red. What `any_param` draws for a param whose `widget` is
    `Widget.KNOB`. True when written."""
    T = _m("tokens")
    x, y, w, h = rect
    a = p = panel._view(pid)
    r, m = ui.KNOB_R, ui.KNOB_MARGIN
    cx, cy = x + m + r, y + h / 2
    tx = x + 2 * (r + m) + T.SPACE[2]
    tw = max(x + w - tx, 1.0)
    hh = head_h()
    words = words_of(a, label)
    ty = cy - (3 if p.modulated else 2) * hh / 2
    _label_hit(panel, a, tx, ty, tw, hh)
    changed, _rect = dial(panel, k, a, p, cx, cy, r, region)
    col = ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT
    text(k.dl, tx, ty, hh, ui.fit_micro(words, tw), "micro", ui.FONT_MICRO, ui.DIM)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    value = ui.fit_text(readout(words, p.text()), tw)
    eff = ui.fit_text(f"→ {readout(words, panel._eff_text(p))}", tw) if p.modulated else ""
    imgui.pop_font()
    text(k.dl, tx, ty + hh, hh, value, "num", ui.FONT_NUM, col)
    if eff:
        text(k.dl, tx, ty + 2 * hh, hh, eff, "num", ui.FONT_NUM, col)
    return changed


class _Raw(NamedTuple):
    """What a knob's drawing and turning read of a param, for a value that has none."""

    base: float
    lo: float
    hi: float
    log: bool
    integer: bool = False
    wrap: bool = False
    modulated: bool = False
    eff_norm: float = 0.0
    taper: None = None

    def _norm_of(self, v: float) -> float:
        if self.log:
            return math.log(v / self.lo) / math.log(self.hi / self.lo)
        return (v - self.lo) / (self.hi - self.lo)

    def _value_of_norm(self, t: float) -> float:
        return self.lo * (self.hi / self.lo) ** t if self.log else self.lo + t * (self.hi - self.lo)

    @property
    def norm(self) -> float:
        return self._norm_of(self.base)


def raw_knob(panel, key: str, label: str, value: float, lo: float, hi: float, fmt: str,
             tip: str = "", width: float = -1, *, log: bool = False, dim: bool = False,
             r: float | None = None) -> tuple[bool, float]:
    """A knob with no param behind it (a route's amount, its spring's time),
    at the cursor: `inline_raw`'s contract, `(changed, value)`, drawn and
    turned as `knob_field` does a param's, its label and readout (`fmt %
    value`) beside it, or over and under it in a `width` too narrow for that,
    as `knob_upright`. A range through 0 fills from 0 and stops there, where
    a double-click takes it. A typed number is given back as typed, past the
    range too: the caller bounds what must be; `log` is a logarithmic throw (`lo` > 0), `dim` a
    value that is not the knob's own, `r` its radius (`ui.KNOB_R`). A value a
    file left outside the range is not pulled in: it can come in, and go no
    further out. Its imgui id is ``##<key>``, and its item the last when this returns."""
    k, T = ui_kit.begin(panel), _m("tokens")
    r = ui.KNOB_R if r is None else r
    reach, hh = r + ui.KNOB_MARGIN, head_h()
    avail = imgui.get_content_region_avail().x
    w = avail if width < 0 else width
    # the widest the readout gets, at either end: the layout holds still through a turn
    words = max(ui._micro_width(label), *(ui._readout_width(fmt % v) for v in (lo, hi)))
    upright = w < 2 * reach + T.SPACE[2] + words
    x, y, _, h = ui_kit.block(2 * reach + (2 * hh if upright else 0.0))
    value = max(float(value), lo) if log else float(value)
    cx, cy = x + (w / 2 if upright else reach), y + h / 2
    zero = -lo / (hi - lo) if lo < 0 < hi else None
    fm = FaderMarks(polarity=UNIPOLAR if zero is None else BIPOLAR, origin=zero or 0.0, detent=zero,
                    notches=() if zero is None else (zero,), home=zero,
                    log_range=(lo, hi) if log else None)
    p = _Raw(value, lo, hi, log)
    shown, ink = fmt % value, ui.DIM if dim else ui.TEXT
    if upright:
        text(k.dl, cx - ui._micro_width(label) / 2, y, hh, label, "micro", ui.FONT_MICRO, ui.DIM)
        _centred(k.dl, cx, y + h - hh, hh, shown, w, ink)
    else:
        tx = x + 2 * reach + T.SPACE[2]
        text(k.dl, tx, cy - hh, hh, label, "micro", ui.FONT_MICRO, ui.DIM)
        text(k.dl, tx, cy, hh, shown, "num", ui.FONT_NUM, ink)
    io, iid = imgui.get_io(), imgui.get_id(f"##{key}")
    typing = imgui.internal.temp_input_is_active(iid)
    if typing:
        imgui.internal.item_add(imgui.internal.ImRect(cx - r, cy - r, cx + r, cy + r), iid)
    else:
        imgui.set_cursor_screen_pos(imgui.ImVec2(cx - r, cy - r))
        imgui.invisible_button(f"##{key}", imgui.ImVec2(2 * r, 2 * r))
        typing = bool(imgui.is_item_activated() and io.key_ctrl)
    active, hovered = imgui.is_item_active() and not typing, imgui.is_item_hovered()
    out: float | None = None
    st = _held(panel, f"knob.{iid}", active, lambda: (p.norm,))
    if st is not None:
        if "out" not in st:                 # the press frame: motion before it is not a drag
            st["ends"] = (min(p.norm, 0.0), max(p.norm, 1.0))
            st["out"] = zero is None or abs(p.norm - zero) * ui.KNOB_THROW > ui.DETENT_PX
        elif io.mouse_delta.y:
            out = p._value_of_norm(_turn(p, fm, st, io.mouse_delta.y))
    if hovered and zero is not None and imgui.is_mouse_double_clicked(0):
        out = 0.0
        if st is not None:                  # the second press held on into a drag: from 0
            st["t"][0], st["out"] = zero, False
    if active and io.key_shift and not hovered:
        ui.tooltip(ui.FINE_TIP)
    elif hovered and not typing:
        ui.tooltip(f"{ui.FINE_TIP}\n{tip}" if io.key_shift else tip)
    _draw_dial(panel, k.dl, p._replace(base=min(max(value, lo), hi)), fm, cx, cy, r,
               hot=active or hovered, fade=1.0)
    if typing:
        v = _typed_over(key, f"{value:.6g}", cx - r, cy - r, 2 * r, iid)
        if v is not None and math.isfinite(v):
            out = v
    ui_kit.end_block((x, y, w, h))
    if out is None or out == value:
        return False, value
    return True, out


def knob_upright_h() -> float:
    """An upright knob's height: its label, the knob with its marks' room, its value."""
    return 2 * head_h() + 2 * (ui.KNOB_R + ui.KNOB_MARGIN)


def knob_upright(panel, k, pid: str, rect, label: str | None = None) -> bool:
    """`knob_field` for a cell too narrow for words beside the knob, in `rect`
    (`knob_upright_h` tall): its label over the knob and its value under it, centred; while a
    lane rides it the value is the effective one, in red. True when written."""
    x, y, w, _h = rect
    a = p = panel._view(pid)
    cx, hh, reach = x + w / 2, head_h(), ui.KNOB_R + ui.KNOB_MARGIN
    words = ui.fit_micro(words_of(a, label), w)
    _label_hit(panel, a, x, y, w, hh)
    changed, _rect = dial(panel, k, a, p, cx, y + hh + reach, ui.KNOB_R)
    text(k.dl, cx - ui._micro_width(words) / 2, y, hh, words, "micro", ui.FONT_MICRO, ui.DIM)
    value = f"→ {panel._eff_text(p)}" if p.modulated else p.text()
    _centred(k.dl, cx, y + hh + 2 * reach, hh, readout(words, value), w,
             ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT)
    return changed


def _centred(dl, cx: float, y: float, h: float, s: str, room: float, col) -> None:
    """`s` in the readout face centred on `cx`, cut to `room` px."""
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    s = ui.fit_text(s, room)
    w = imgui.calc_text_size(s).x
    imgui.pop_font()
    text(dl, cx - w / 2, y, h, s, "num", ui.FONT_NUM, col)


def inline_pad(panel, pids, label: str, flip: str = "") -> dict:
    """`pad` the full width at the cursor, in imgui's flow (the fx strip's
    row for a `@pair` or `@volume`, a node pane's declared pair). Its knobs'
    rects, by param id."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = pad_h(w, len(pids))
    with _m("uictx").chrome(k):
        rects = pad(panel, k, list(pids), label, (x, y, w, h), flip)
    ui_kit.end_block((x, y, w, h))
    return rects


# ---------------------------------------------------------------- toggles

def switch_w() -> float:
    return _m("tokens").SWITCH_SIZES["default"][0]


def switch(panel, k, pid: str, rect, label: str | None = None, *, inert: bool = False) -> bool:
    """A TOGGLE, or an ENUM of two choices, off and on, in `rect`: its label (the
    panel's word face) and the kit's Switch at the row's end. A click on either flips it.
    `inert`: another setting leaves it nothing to do, so it is drawn disabled and
    takes no click. True when flipped."""
    T = _m("tokens")
    x, y, w, h = rect
    a = p = panel._view(pid)
    off = inert or _dim(panel)
    sw, sh, _ = T.SWITCH_SIZES["default"]
    words = words_of(a, label)
    imgui.push_font(ui._FONTS["ui"], ui.FONT_BASE)
    words = ui.fit_text(words, w - sw - T.SPACE[2])
    imgui.pop_font()
    text(k.dl, x, y, h, words, "ui", ui.FONT_BASE,
         ui.LINE if inert else ui.TEXT if p.base else ui.DIM)
    # the words take the click too, as a checkbox's label does (no id: the
    # switch is the param's one control the driver finds)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, y))
    word_hit = imgui.invisible_button(f"##words.{pid}", imgui.ImVec2(max(w - sw - T.SPACE[2], 1), h))
    panel._ctx_label(a)
    # the switch's target is the rest of the row, not the kit's own: that one reaches
    # 11 px past the switch, so past the row's end, and a window scrolls as far as its
    # widest item
    clicked, _on = _m("interact").switch(k, pid, x + w - sw, y + (h - sh) / 2, bool(p.base),
                                          disabled=off,
                                          row=(x + w - sw - T.SPACE[2], y, sw + T.SPACE[2], h))
    panel._tip(a)
    panel._ctx(a)
    panel._learn_frame(a)
    panel._mod_dot(p)
    if (clicked or word_hit) and not off:
        if p.kind is Kind.ENUM:
            panel._choose(p, 1 - int(p.base))
        else:
            panel._set(p, {"on": not bool(p.base)})
        return True
    return False


def toggles(panel, k, pids, labels, rect, inert=()) -> str | None:
    """TOGGLEs side by side as one joined group (`comp_button.button_group`),
    each lit — the one red — while on, the group sharing `rect`'s width
    evenly. `inert`: ids drawn at a third of their strength (still
    switchable). The id flipped, or None."""
    C = _m("comp_button")
    x, y, w, h = rect
    n = len(pids)
    each = w / n
    rects = [(x + i * each, y, each, h) for i in range(n)]
    joins = C.button_group(rects, "horizontal")
    hit = None
    for pid, words, (rx, ry, rw, rh), j in zip(pids, labels, rects, joins):
        a = p = panel._view(pid)
        on = bool(p.base)
        dull = pid in inert
        if dull:
            imgui.push_style_var(imgui.StyleVar_.alpha, 0.35)
        st = C.ui_button(k, pid, rx, ry, rw, rh, words, variant="default" if on else "outline",
                         size=BUTTON_SIZE, join=j, in_group=True, disabled=_dim(panel))
        if dull:
            imgui.pop_style_var()
        panel._tip(a)
        panel._ctx(a)
        panel._learn_frame(a)
        panel._mod_dot(p)
        if st.clicked:
            panel._press(p)
            hit = pid
    return hit


# ---------------------------------------------------------------- enums, triggers

def select(panel, k, pid: str, rect, tip: str | None = None) -> bool:
    """An ENUM in `rect`: the kit's Select, a row per name, the current one
    checked. True when another is chosen."""
    M = _m("menu")
    x, y, w, h = rect
    a = p = panel._view(pid)
    names = p.names
    cur = int(p.base or 0)
    items = [M.Item(id=str(i), label=n, checked=i == cur) for i, n in enumerate(names)]
    menu = _m("menu")
    cap = 2 * menu.PAD + SELECT_ROWS_MAX * menu.ITEM_H
    chosen, _open = _m("interact").select(
        k, pid, x, y + (h - ui.FIELD_ROW_H) / 2, w, names[cur] if 0 <= cur < len(names) else "",
        items, size=SELECT_SIZE, disabled=_dim(panel), max_h=cap)
    # the trigger's item is the select's hit, submitted first: ask for it again
    panel._tip(a, tip)
    panel._ctx(a)
    panel._learn_frame(a)
    panel._mod_dot(p)
    if chosen is not None and int(chosen) != cur:
        panel._choose(p, int(chosen))
        return True
    return False


def button_w(k, words: str) -> float:
    """A kit Button's width for `words`: measured once per string and kept
    (`anim.store`; a strip asks for its four every frame)."""
    cache = k.anim.store.setdefault("button_w", {})
    got = cache.get(words)
    if got is None:
        got = cache[words] = _m("comp_button").button_size(BUTTON_SIZE, words, k.faces)[0]
    return got


def button(panel, k, pid: str, rect, label: str | None = None, *,
           variant: str = "secondary") -> bool:
    """A TRIGGER (or a toggle flipped by a press) as the kit's Button in
    `rect`, as wide as its words unless `rect` is narrower. True when pressed."""
    C = _m("comp_button")
    x, y, w, h = rect
    a = panel._view(pid)
    words = words_of(a, label)
    bw = min(button_w(k, words), w)
    bh = C.BUTTON_SIZES[BUTTON_SIZE]["h"]
    st = C.ui_button(k, pid, x, y + (h - bh) / 2, bw, bh, words, variant=variant,
                     size=BUTTON_SIZE, disabled=_dim(panel))
    panel._tip(a)
    panel._ctx(a)
    panel._learn_frame(a)
    if st.clicked:
        panel._press(a)
        return True
    return False


def is_knob(panel, pid: str) -> bool:
    """Does `pid` ask to be drawn as a knob (`Param.widget`) where the place
    it is drawn can take one: a CONTINUOUS param whose widget is `Widget.KNOB`."""
    a = panel._view(pid)
    return a.widget is Widget.KNOB and a.kind is Kind.CONTINUOUS


def any_param(panel, k, pid: str, rect) -> bool:
    """`pid` drawn as its kind asks: a slider field — or, for a param whose
    `widget` is a knob, a knob field — a switch, a select or a button."""
    kind = panel._view(pid).kind
    if kind is Kind.CONTINUOUS:
        if is_knob(panel, pid):
            return knob_field(panel, k, pid, rect)
        return slider(panel, k, pid, rect)
    if kind is Kind.TOGGLE:
        return switch(panel, k, pid, rect)
    if kind is Kind.ENUM:
        return select(panel, k, pid, rect)
    return button(panel, k, pid, rect)


def height(panel, pid: str) -> float:
    """The row `any_param` wants for `pid`."""
    if panel._view(pid).kind is not Kind.CONTINUOUS:
        return ui.FIELD_ROW_H
    return knob_field_h() if is_knob(panel, pid) else slider_h()


def labelled_h(panel, pid: str, w: float | None = None) -> float:
    """The row `labelled` wants for `pid`: a slider field's, or — an enum
    under its label — a header and the select, or a radio group's rows in a
    row `w` wide (None: the room left at the cursor)."""
    a = panel._view(pid)
    if a.kind is Kind.ENUM and a.widget is Widget.RADIO:
        w = imgui.get_content_region_avail().x if w is None else w
        return head_h() + _m("tokens").SPACE[1] + ui_radio.height(a.names, w)
    if a.kind is Kind.ENUM:
        return head_h() + _m("tokens").SPACE[1] + ui.FIELD_ROW_H
    return height(panel, pid)


def labelled(panel, k, pid: str, rect, label: str | None = None) -> bool:
    """`any_param`, with an enum's label over its select as a slider field's
    is over its track (a switch and a button carry theirs): every kind of
    param as a row a pane can stack. True when written."""
    a = panel._view(pid)
    if a.kind is not Kind.ENUM:
        return any_param(panel, k, pid, rect)
    if a.widget is Widget.RADIO:
        return radio(panel, k, pid, rect, label)
    T = _m("tokens")
    x, y, w, _ = rect
    hh = head_h()
    text(k.dl, x, y, hh, ui.fit_micro(words_of(a, label), w), "micro", ui.FONT_MICRO, ui.DIM)
    _label_hit(panel, a, x, y, w, hh)
    sy = y + hh + T.SPACE[1]
    return select(panel, k, pid, (x, sy, w, ui.FIELD_ROW_H))


def radio(panel, k, pid: str, rect, label: str | None = None) -> bool:
    """An ENUM whose `widget` is a radio group, in `rect`: its label (with the
    chosen name at the row's end where the cells are pictures) over
    `ui_radio`'s cells. True when another was clicked."""
    T = _m("tokens")
    x, y, w, _ = rect
    a = panel._view(pid)
    names, cur, hh = a.names, int(a.base or 0), head_h()
    text(k.dl, x, y, hh, ui.fit_micro(words_of(a, label), w), "micro", ui.FONT_MICRO, ui.DIM)
    _label_hit(panel, a, x, y, w, hh)
    if ui_radio.pictured(names) and 0 <= cur < len(names):
        imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
        tw = imgui.calc_text_size(names[cur]).x
        imgui.pop_font()
        text(k.dl, x + w - tw, y, hh, names[cur], "micro", ui.FONT_MICRO, ui.TEXT)
    sy = y + hh + T.SPACE[1]
    return ui_radio.draw(panel, k, pid, (x, sy, w, ui_radio.height(names, w)), _dim(panel))


def inline_radio(panel, pid: str, label: str | None = None) -> bool:
    """`radio` the full width at the cursor."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = labelled_h(panel, pid)
    with _m("uictx").chrome(k):
        picked = radio(panel, k, pid, (x, y, w, h), label)
    ui_kit.end_block((x, y, w, h))
    return picked


# ---------------------------------------------------------------- numbers, counts

NUMBER_SPEED = 0.125    # a number box's steps a pixel dragged: 8 px to one
NUMBER_TIP = "drag sideways, or double-click to type"


def number_box(panel, key: str, value: int, lo: int, hi: int, fmt: str = "%d", tip: str = "",
               width: float = -1) -> tuple[bool, int]:
    """A whole number that names a thing or counts a few (a MIDI channel, a
    grid's columns), as a box dragged sideways or typed into: no track, since
    its place along the range says nothing. `(changed, value)`."""
    imgui.set_next_item_width(width)
    # ⇧ is the panel's fine mode, a tenth as fast; imgui's own ⇧ is ten times
    speed = NUMBER_SPEED / (100 if getattr(panel, "_shift", False) else 1)
    imgui.push_style_color(imgui.Col_.frame_bg, ui.CARD)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    changed, out = imgui.drag_int(f"##{key}", int(value), speed, int(lo), int(hi), fmt,
                                  imgui.SliderFlags_.always_clamp)
    imgui.pop_font()
    imgui.pop_style_color()
    if imgui.is_item_hovered():
        imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ew)
        if tip:
            ui.tooltip(f"{tip}\n{NUMBER_TIP}")
    return changed, out


def inline_number(panel, pid: str, width: float = -1, fmt: str = "%d") -> bool:
    """A whole-number param as a `number_box` at the cursor, keeping its menu,
    Learn and undo. `fmt` may name it (``ch %d``). True when written."""
    a = p = panel._view(pid)
    shown = panel._mod_text(p).replace("%", "%%") if p.modulated else fmt
    changed, value = number_box(panel, pid, int(p.base or 0), int(p.lo), int(p.hi), shown,
                                width=width)
    panel._tip(a, f"{NUMBER_TIP}")
    panel._ctx(a)
    panel._learn_frame(a)
    panel._mod_dot(p)
    if changed:
        panel._set(p, {"value": float(value)}, drag=pid)
    return changed


def inline_count(panel, pid: str, label: str) -> bool:
    """A whole-number param of a few values as a radio group, `label` over it,
    the full width at the cursor. True when another is clicked."""
    k = ui_kit.begin(panel)
    T = _m("tokens")
    a = p = panel._view(pid)
    lo = int(p.lo)
    names = [str(n) for n in range(lo, int(p.hi) + 1)]
    x, y, w, _ = ui_kit.block(0.0)
    hh = head_h()
    h = hh + T.SPACE[1] + ui_radio.height(names, w)
    with _m("uictx").chrome(k):
        text(k.dl, x, y, hh, ui.fit_micro(label, w), "micro", ui.FONT_MICRO, ui.DIM)
        _label_hit(panel, a, x, y, w, hh)
        got = ui_radio.cells(panel, k, pid, (x, y + hh + T.SPACE[1], w, h - hh - T.SPACE[1]), names,
                             round(p.base or 0) - lo, _dim(panel))
    ui_kit.end_block((x, y, w, h))
    if got is None:
        return False
    panel._set(p, {"value": float(lo + got)})
    return True


# ---------------------------------------------------------------- forms

class PadCell(NamedTuple):
    """A form cell that is one XY pad or XYZ volume (`pad`) over `pids`,
    labelled `label`, its axes in `flip` reversed. It is the cell's key; its
    height is `pad_cell`'s."""
    pids: tuple[str, ...]
    label: str
    flip: str = ""


def pad_cell(pids, label: str, flip: str = "", grow: float = 1.0) -> tuple:
    """A spec cell for `rows` / `form`: one pad over `pids` (2 or 3), as tall
    as `pad_h` says for the width the row gives it. `form` draws it."""
    pids = tuple(pids)
    return (PadCell(pids, label, flip), lambda w: pad_h(w, len(pids)), grow)


def rows(w: float, spec, *, gap_x: float | None = None, gap_y: float | None = None
         ) -> tuple[dict, float]:
    """Lay a form out `w` wide from (0, 0): `spec` is its rows down, each a
    list of cells across — (key, height) or (key, height, grow) — sharing
    the row's width by their grow (1 each by default), `gap_x` apart; the
    rows `gap_y` apart, each as tall as its tallest cell. A height may be a
    function of the cell's width (`pad_cell`). A row of one
    ``None`` is a further step of space (the gap between groups). Returns
    ({key: (x, y, w, h)}, the form's height). `box.flex` both ways, on
    `tokens.SPACE`'s steps."""
    B, T = _m("box"), _m("tokens")
    gx = T.SPACE[3] if gap_x is None else gap_x
    gy = T.SPACE[3] if gap_y is None else gap_y
    spec = [row if row == [None] else _heighted(w, row, gx) for row in spec]
    heights = [T.SPACE[1] if row == [None] else max(c[1] for c in row) for row in spec]
    total = sum(heights) + gy * max(len(spec) - 1, 0)
    bands = B.flex(B.Rect(0.0, 0.0, w, total), [B.Item(h=h, shrink=0) for h in heights],
                   direction="column", gap=gy)
    out = {}
    for row, band in zip(spec, bands):
        if row == [None]:
            continue
        cells = B.flex(band, [B.Item(grow=c[2] if len(c) > 2 else 1.0, h=c[1]) for c in row],
                       direction="row", gap=gx, align="start")
        for c, r in zip(row, cells):
            out[c[0]] = (r.x, r.y, r.w, c[1])
    return out, total


def _heighted(w: float, row, gap: float) -> list:
    """`row` with each cell's height a number: a function of the cell's
    width is called with the width the row gives it."""
    if all(not callable(c[1]) for c in row):
        return row
    B = _m("box")
    widths = B.flex(B.Rect(0.0, 0.0, w, 0.0),
                    [B.Item(grow=c[2] if len(c) > 2 else 1.0, h=0.0) for c in row],
                    direction="row", gap=gap, align="start")
    return [(c[0], c[1](r.w) if callable(c[1]) else c[1], *c[2:])
            for c, r in zip(row, widths)]


def form(panel, k, spec, draw_cell, **gaps) -> None:
    """A form at the window's cursor: `rows(spec)` laid out the content's
    width, `draw_cell(key, rect)` for each cell, then imgui's flow told the
    block's size (`ui_kit.end_block`). A cell for a param drawn as a knob
    (`is_knob`) is grown to a knob field's height, whatever its spec says;
    a `pad_cell` is drawn here, not handed to `draw_cell`."""
    def knobbed(key) -> bool:
        return isinstance(key, str) and panel._view_of(key) is not None and is_knob(panel, key)
    spec = [row if row == [None] else
            [(c[0], max(c[1], knob_field_h()), *c[2:]) if knobbed(c[0]) else c
             for c in row]
            for row in spec]
    x, y, w, _ = ui_kit.block(0.0)
    cells, h = rows(w, spec, **gaps)
    for key, (cx, cy, cw, ch) in cells.items():
        if isinstance(key, PadCell):
            pad(panel, k, key.pids, key.label, (x + cx, y + cy, cw, ch), key.flip)
        else:
            draw_cell(key, (x + cx, y + cy, cw, ch))
    ui_kit.end_block((x, y, w, h))


# ---------------------------------------------------------------- in imgui's flow
#
# The panel's own widget calls (`Panel._check`, `Panel._button`) drawn on the
# kit where they stand: at the cursor, exactly as wide and tall as the stock
# widget they replace, so a section's same_line / `ui.beside` arithmetic —
# written against `ui.check_w`, `ui.button_w`, `ui.chip_w` — holds unchanged,
# and every section that calls them is on the kit without its layout being
# touched.

def _check_words(words: str, fh: float) -> str:
    """A check's `words`, cut with an ellipsis (`ui.fit_text`) to the room
    left on its line after its box, `fh` wide: a check never passes the
    region's right edge."""
    if not words:
        return words
    room = imgui.get_content_region_avail().x - fh - imgui.get_style().item_inner_spacing.x
    return ui.fit_text(words, room)


def inline_check(panel, pid: str, label: str | None = None) -> bool:
    """`Panel._check` on the kit: the kit's small Switch centred in the box
    a stock checkbox has, its words after it, the whole of it `ui.check_w`
    wide and one frame tall — the stock checkbox's footprint, so a row of
    them keeps its arithmetic.

    One hit over the whole row, as a checkbox has, and NOT the kit Switch's
    own: shadcn stretches a switch's target 11 px past each end
    (`interact.switch`, `rect.stretched_hit`), which in a row of checks
    reaches into the next one's words and takes its clicks. The words are a
    real text item (the panel's word face; TEXT while on, DIM off), drawn
    after the hit, so whatever reads a section's text reads them. True
    when flipped."""
    k = ui_kit.begin(panel)
    a = p = panel._view(pid)
    on = bool(p.base)
    fh = imgui.get_frame_height()
    words = _check_words((a.label if label is None else label).split("##")[0], fh)
    w = ui.check_w(words)
    x, y, _, _ = ui_kit.block(fh)
    sw, sh, _ = _m("tokens").SWITCH_SIZES["sm"]
    dim = _dim(panel)
    with _m("uictx").chrome(k):
        # the kit's Switch, its target the whole row (`interact.switch`'s `row`)
        clicked, _out = _m("interact").switch(k, pid, x + (fh - sw) / 2, y + (fh - sh) / 2, on,
                                               size="sm", disabled=dim, row=(x, y, w, fh))
        panel._tip(a)
        panel._ctx(a)
        panel._learn_frame(a)
        panel._mod_dot(p)
        if words:
            gap = imgui.get_style().item_inner_spacing.x
            imgui.set_cursor_screen_pos(imgui.ImVec2(x + fh + gap, y))
            imgui.align_text_to_frame_padding()
            imgui.text_colored(ui.TEXT if on else ui.DIM, words)
    ui_kit.end_block((x, y, w, fh))
    if clicked and not dim:
        panel._set(p, {"on": not on})
        return True
    return False


def inline_button(panel, pid: str, label: str | None = None, small: bool = False) -> bool:
    """`Panel._button` on the kit: the kit's Button where the stock button (or,
    `small`, the chip) would be, as wide as it — the stock words' width and
    padding, so a row laid out with `ui.button_w` / `ui.chip_w` holds — and
    as tall. A press fires a trigger, flips a toggle. True when pressed."""
    k = ui_kit.begin(panel)
    a = panel._view(pid)
    words = (a.label if label is None else label).split("##")[0]
    if small:
        w = ui.chip_w(words)
        h = imgui.get_text_line_height() + 2 * ui.CHIP_PAD.y
        size, variant = "xs", "secondary"
    else:
        w = imgui.calc_text_size(words).x + 2 * imgui.get_style().frame_padding.x
        h = imgui.get_frame_height()
        size, variant = BUTTON_SIZE, "secondary"
    x, y, _, _ = ui_kit.block(h)
    with _m("uictx").chrome(k):
        st = _m("comp_button").ui_button(k, pid, x, y, w, h, words, variant=variant, size=size,
                                         disabled=_dim(panel))
    panel._tip(a)
    panel._ctx(a)
    panel._learn_frame(a)
    ui_kit.end_block((x, y, w, h))
    if st.clicked:
        panel._press(a)
        return True
    return False


def inline_fader(panel, pid: str) -> bool:
    """`Panel._fader` on the kit: the slider field (`slider`) the full width
    at the cursor — its label and readout over the kit's track, a tick at
    a taper's unity detent — or, for a param whose `widget` is a knob, its
    knob field: the block takes the field's own height, so either fits.
    True when written."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    knobbed = is_knob(panel, pid)
    h = knob_field_h() if knobbed else slider_h()
    with _m("uictx").chrome(k):
        changed = (knob_field if knobbed else slider)(panel, k, pid, (x, y, w, h))
    ui_kit.end_block((x, y, w, h))
    return changed


SLIDER_TRACK_MIN = 60.0   # px: under this a track beside its readout is a value box (ui.SLIDER_MIN)


def _widest(panel, a, p, now: str) -> float:
    """The room an inline slider keeps for its readout: the widest it shows
    anywhere in its range (its ends, and the engine's `widest`: an amount's
    ends "0" and "0.5" are narrower than any value between) — the layout
    must not change shape while a drag moves the value under the pointer
    ("200 ms" to "1584 ms" turned a track into a value box mid-drag) — or
    now, while a lane makes it wider."""
    if getattr(a, "placeholder", False):    # its description on its way: nothing kept yet
        return ui._readout_width(now)
    cache = panel.__dict__.setdefault("_kit_widest", {})
    w = cache.get(a.id)
    if w is None:
        said = [t for t in p.ends if t is not None]
        ends = [readout(a.label, t) for t in said] if len(said) == 2 else [now]
        if (widest := getattr(p, "widest", None)) is not None:
            ends.append(readout(a.label, widest))
        w = cache[a.id] = max(ui._readout_width(t) for t in ends)
    return max(w, ui._readout_width(now)) if p.modulated else w


def _track_w(panel, a, p, value: str, w: float) -> float:
    """How much of a cell `w` wide `inline_slider` gives the track: the readout
    at the row's end takes the rest, unless that would leave no readable track
    (`SLIDER_TRACK_MIN`), where the value box takes the whole of it — so a track
    of `w` means there is no readout beside it."""
    gap = _m("tokens").SPACE[2]
    rw = _widest(panel, a, p, value)
    return w - rw - gap if w - rw - gap >= SLIDER_TRACK_MIN else w


def inline_slider(panel, pid: str, width: float = -1) -> bool:
    """`Panel._slider` on the kit, in the room the stock one had (`width`:
    -1 the rest of the line, under 0 that much short of it): the kit's track,
    its readout at the row's end in the readout face — the value alone, the
    label beside it already says what (`readout`); red while a lane rides
    it. One frame tall, so a row of them keeps its height — and so a
    slider even for a param whose `widget` is a knob. True when written."""
    k = ui_kit.begin(panel)
    a = p = panel._view(pid)
    avail = imgui.get_content_region_avail().x
    w = avail if width == -1 else (avail + width if width < 0 else width)
    fh = imgui.get_frame_height()
    x, y, _, _ = ui_kit.block(fh)
    value = readout(a.label, panel._mod_text(p) if p.modulated else p.text())
    col = ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT
    gap = _m("tokens").SPACE[2]
    track = _track_w(panel, a, p, value, w)
    beside = track != w
    with _m("uictx").chrome(k):
        # the hit is the whole row, as the stock slider's frame was: the
        # track is centred in it, and a row of controls keeps one top. Too
        # narrow for a readable track beside its readout (a cell of the 240 px
        # pane, the head's seconds): a value box, the whole room
        changed = _slider(panel, k, a, p, x, y, track, fh,
                          box=None if beside else (value, col))
        if beside:
            text(k.dl, x + track + gap, y, fh, value, "num", ui.FONT_NUM, col)
    ui_kit.end_block((x, y, w, fh))
    return changed


SELECT_ROWS_MAX = 12      # a Select shows this many rows, and scrolls past them (menu.popup's max_h)


def inline_select(panel, pid: str, width: float = -1, tip: str | None = None) -> bool | None:
    """`Panel._combo` on the kit, in the room the stock combo had (`width`
    as `inline_slider`'s): the kit's Select, one frame tall, its list
    `SELECT_ROWS_MAX` rows tall and scrolling past them. True when another
    name is chosen (None is never returned now; `Panel._combo` keeps the
    branch for the stock combo without the kit)."""
    k = ui_kit.begin(panel)
    avail = imgui.get_content_region_avail().x
    w = avail if width == -1 else (avail + width if width < 0 else width)
    fh = imgui.get_frame_height()
    x, y, _, _ = ui_kit.block(fh)
    with _m("uictx").chrome(k):
        changed = select(panel, k, pid, (x, y, w, fh), tip=tip)
    ui_kit.end_block((x, y, w, fh))
    return changed


# ---------------------------------------------------------------- vertical fader

VFADER_TRACK_W = 10.0     # px: the groove
VFADER_GRAB_H = 8.0       # px: the thumb, and imgui's grab, so a press lands on it
_GRAB_PAD = 2.0           # imgui's inset of the grab inside its frame


def vfader(panel, pid: str, label: str, x: float, y: float, w: float, h: float) -> None:
    """A 0 … 1 param as a vertical fader in (x, y, w, h): `label` over it, the
    level in percent under it, the groove filled from the bottom. A lane
    riding it draws the effective level as a white bar and reads red. It keeps
    what `slider` keeps: menu, learn frame, tooltip, ⇧ fine, one undo step a
    drag."""
    a = p = panel._view(pid)
    head = ui.FONT_MICRO + 8.0
    foot = ui.FONT_NUM + 2.0
    top, height = y + head, max(h - head - foot, 24.0)
    imgui.set_cursor_screen_pos(imgui.ImVec2(x, top))
    clear = imgui.ImVec4(0, 0, 0, 0)
    hidden = (imgui.Col_.frame_bg, imgui.Col_.frame_bg_hovered, imgui.Col_.frame_bg_active,
              imgui.Col_.slider_grab, imgui.Col_.slider_grab_active, imgui.Col_.text,
              imgui.Col_.border)
    for col in hidden:
        imgui.push_style_color(col, clear)
    imgui.push_style_var(imgui.StyleVar_.grab_min_size, VFADER_GRAB_H)
    t0 = p.norm
    changed, nv = imgui.v_slider_float(f"##{pid}", imgui.ImVec2(w, height), float(p.base),
                                       float(p.lo), float(p.hi), "")
    imgui.pop_style_var()
    imgui.pop_style_color(len(hidden))
    travel = height - 2 * _GRAB_PAD - VFADER_GRAB_H
    own, t = panel._fine_throw(t0, travel, vertical=True)
    if own:
        changed = t is not None
        if changed:
            nv = p._value_of_norm(t)
    panel._fine_tip(a, p)
    panel._ctx(a)
    panel._learn_frame(a)

    def at_y(norm: float) -> float:
        return top + height - _GRAB_PAD - VFADER_GRAB_H / 2 - norm * travel

    dl = imgui.get_window_draw_list()
    cx = x + w / 2
    half = VFADER_TRACK_W / 2
    r = half
    dl.add_rect_filled(imgui.ImVec2(cx - half, top), imgui.ImVec2(cx + half, top + height),
                       ui.u32(ui.LINE), r)
    dl.add_rect_filled(imgui.ImVec2(cx - half, at_y(p.norm)),
                       imgui.ImVec2(cx + half, top + height), ui.u32(ui.RED), r)
    gy = at_y(p.norm)
    dl.add_rect_filled(imgui.ImVec2(x + 4, gy - VFADER_GRAB_H / 2),
                       imgui.ImVec2(x + w - 4, gy + VFADER_GRAB_H / 2), ui.u32(ui.TEXT), 3.0)
    shown = p.base
    if p.modulated:
        ey = at_y(p.eff_norm)
        dl.add_rect_filled(imgui.ImVec2(x + 2, ey - 1.5), imgui.ImVec2(x + w - 2, ey + 1.5),
                           ui.u32(ui_ribbon.ghost(panel, p)), 1.5)
        panel.ghosts += 1
        shown = p.lo + p.eff_norm * (p.hi - p.lo)
    for words, font, size, col, ty, th in (
            (label, "micro", ui.FONT_MICRO, ui.DIM, y, head),
            (f"{round(float(shown) * 100)}%", "num", ui.FONT_NUM,
             ui_ribbon.ink(panel, p) if p.modulated else ui.TEXT, top + height, foot)):
        imgui.push_font(ui._FONTS[font], size)
        tw = imgui.calc_text_size(words).x
        imgui.pop_font()
        text(dl, x + (w - tw) / 2, ty, th, words, font, size, col)
    if changed:
        panel._set(p, {"value": float(nv)}, drag=pid)


# ---------------------------------------------------------------- chips

CHIP_VARIANT = "outline"  # an unlit chip: the kit's outline Button, a border and a faint fill
CHIP_RADIUS = "sm"        # its corners (tokens.RADII): a button's, not a pill's


ICON_GAP = 5.0           # px between a chip's icon and the short word after it


def chip(label: str, size=None, lit: bool = False, color=None, *, pad=None,
         pill: bool = False, icon: str | None = None, variant: str | None = None,
         reveal: float = 1.0, join=None, short: str = "") -> bool:
    """`ui.chip` / `ui.lit_chip` on the kit — and, with `pill` off and its
    own `pad`, `ui.button` / `ui.small_button` / `ui.arrow_button`: the kit's
    Button chrome at the stock widget's size (its words and `pad`, by
    default `ui.CHIP_PAD`; or `size`), lit solid in the one red; the words
    in the panel's own face through imgui's RenderText — TEXT, or `color`
    (an unlit `lit_chip`'s DIM) — or a Lucide `icon` in their place, with
    `short` (a word or two standing for the label) after it where given.

    The hit is an `invisible_button` with the widget's own label, so its
    imgui id is the stock one's exactly (the label's hash), and the panel
    driver finds it by the same words and id. Disabled — inside
    `begin_disabled`, or drawn at a reduced style alpha as an inert key is —
    it dims as the kit's disabled Button does. `variant` overrides the kit
    Button variant (a row's actions are ``ghost``); `reveal` (0..1) fades the
    whole chip — a row action shown on the row's hover (`list_row`) — while
    its hit stays where it is, whole, so a pointer can reach it and the
    driver can click it. True when clicked."""
    k = ui_kit.begin(None)
    D = _m("draw")
    pad = ui.CHIP_PAD if pad is None else pad
    words = (short if icon else label.split("##")[0])
    sx = size.x if size is not None else 0.0
    sy = size.y if size is not None else 0.0
    line = imgui.get_text_line_height()
    h = sy if sy > 0 else line + 2 * pad.y
    g = min(16.0, h - 6.0)                      # an icon's box
    if sx > 0:
        w = sx
    elif icon and words:
        w = g + ICON_GAP + imgui.calc_text_size(words).x + 2 * pad.x
    elif icon:
        w = line + 2 * pad.y
    else:
        w = imgui.calc_text_size(words).x + 2 * pad.x
    p = imgui.get_cursor_screen_pos()
    x, y = p.x, p.y
    dl = imgui.get_window_draw_list()
    hit = imgui.invisible_button(label, imgui.ImVec2(max(w, 1.0), max(h, 1.0)))
    key = imgui.get_item_id()
    dim = imgui.get_style().alpha < 0.99
    anim = k.anim
    hot = anim.to(f"chip:{key}:hot", 1.0 if imgui.is_item_hovered() and not dim else 0.0)
    down = anim.to(f"chip:{key}:down", 1.0 if imgui.is_item_active() else 0.0)
    focus = k.focus_f(f"chip:{key}", imgui.is_item_focused(), disabled=dim)
    reveal = max(reveal, hot, focus)            # its own hover or focus shows it whole
    if reveal > 0.01:
        _m("comp_button").chip_chrome(
            k, dl, x, y, w, h, variant or ("default" if lit else CHIP_VARIANT), hot=hot,
            down=down, focus_f=focus, disabled=dim, join=join,
            radius=h / 2 if pill else min(_m("tokens").RADII[CHIP_RADIUS], h / 2))
    # lit: white on the red; an unlit lit_chip: its colour; anything else: TEXT
    ink = imgui.ImVec4(1, 1, 1, 1) if lit else (color if color is not None else ui.TEXT)
    ink = imgui.ImVec4(ink.x, ink.y, ink.z, ink.w * reveal)
    tx = None                                   # where the words start; None: centred
    if icon:
        tw = imgui.calc_text_size(words).x if words else 0.0
        ix = x + (w - g - (ICON_GAP + tw if words else 0.0)) / 2
        tx = ix + g + ICON_GAP
        if reveal > 0.01:
            D.icon(dl, icon, ix, y + (h - g) / 2, g,
                   (ink.x, ink.y, ink.z, ink.w * (0.5 if dim else 1.0)))
    if words and reveal > 0.01:
        tw = imgui.calc_text_size(words).x
        # through imgui's own RenderText, as a stock button draws its words:
        # no item, and nothing a reader of the draw list's add_text calls
        # (the desk's glyph tests) would take for a drawing of its own
        imgui.push_style_color(imgui.Col_.text, ink)
        imgui.internal.render_text(
            imgui.ImVec2(round(x + (w - tw) / 2 if tx is None else tx), round(y + (h - line) / 2)),
            words)
        imgui.pop_style_color()
    return bool(hit)


def check(label: str, value: bool) -> tuple[bool, bool]:
    """`imgui.checkbox` on the kit, for a check with no param behind it (a
    route's on, a display's flips): the same contract — `(clicked, value)`
    — the same footprint (`ui.check_w`, one frame tall) and the same id
    (an `invisible_button` with the check's own label), the kit's small
    Switch in the box and the words after it through imgui's RenderText.
    Disabled (`begin_disabled`) it dims and takes no click, as imgui's."""
    k = ui_kit.begin(None)
    D = _m("draw")
    fh = imgui.get_frame_height()
    words = _check_words(label.split("##")[0], fh)
    w = ui.check_w(words)
    p = imgui.get_cursor_screen_pos()
    x, y = p.x, p.y
    k.dl = imgui.get_window_draw_list()
    sw, sh, _ = _m("tokens").SWITCH_SIZES["sm"]
    with _m("uictx").chrome(k):
        hit = imgui.invisible_button(label, imgui.ImVec2(w, fh))
        key = f"check:{imgui.get_item_id()}"
        dim = imgui.get_style().alpha < 0.99
        out = (not value) if hit else bool(value)
        on_f = k.anim.to(f"{key}:on", 1.0 if out else 0.0)
        D.switch(k.dl, x + (fh - sw) / 2, y + (fh - sh) / 2, on_f, k.theme, k.switch_tbl,
                 size="sm", focus_f=k.focus_f(key, imgui.is_item_focused(), disabled=dim),
                 disabled=dim)
    if words:
        gap = imgui.get_style().item_inner_spacing.x
        imgui.push_style_color(imgui.Col_.text, ui.TEXT if out else ui.DIM)
        imgui.internal.render_text(
            imgui.ImVec2(round(x + fh + gap), round(y + (fh - imgui.get_text_line_height()) / 2)),
            words)
        imgui.pop_style_color()
    return bool(hit), out


# ---------------------------------------------------------------- text fields

def text_field(label: str, hint: str, text: str, flags: int = 0,
               callback=None) -> tuple[bool, str]:
    """`imgui.input_text_with_hint` on the kit: the kit's Input (its frame,
    focus ring, placeholder) over imgui's own `input_text`, which keeps the
    caret, the selection and the clipboard — same contract `(changed,
    text)`, same `flags` (Enter-returns-true, select-all…) and `callback`, same id (the
    label's ``##`` part), in the width the caller set (`calc_item_width`,
    which honours `set_next_item_width`) and one frame tall."""
    k = ui_kit.begin(None)
    key = label.split("##", 1)[1]
    w = imgui.calc_item_width()
    fh = imgui.get_frame_height()
    p = imgui.get_cursor_screen_pos()
    k.dl = imgui.get_window_draw_list()
    with _m("uictx").chrome(k):
        changed, out = _m("interact").text_input(k, key, p.x, p.y, w, text, h=fh,
                                                 placeholder=hint, flags=flags,
                                                 callback=callback)
    ui_kit.end_block((p.x, p.y, w, fh))
    return changed, out


def text_row_h() -> float:
    """The height of `text_row`: its label and its field."""
    return head_h() + _m("tokens").SPACE[1] + imgui.get_frame_height()


def text_row(panel, k, pid: str, rect, label: str | None = None, hint: str = "") -> None:
    """A TEXT param in `rect` as its label over a field. What is typed is the param's once
    the field is left or Enter is pressed: a word half written is never sent."""
    x, y, w, _ = rect
    a = panel._view(pid)
    hh = head_h()
    text(k.dl, x, y, hh, ui.fit_micro(words_of(a, label), w), "micro", ui.FONT_MICRO, ui.DIM)
    _label_hit(panel, a, x, y, w, hh)
    typed: dict[str, str] = panel.__dict__.setdefault(TYPED, {})
    now = str(a.base or "")
    fh = imgui.get_frame_height()
    _changed, out = _m("interact").text_input(k, pid, x, y + hh + _m("tokens").SPACE[1], w, typed.get(pid, now),
                                              h=fh, placeholder=hint)
    if imgui.is_item_active():
        typed[pid] = out
    elif pid in typed:
        del typed[pid]
        if out != now:
            panel._set(a, {"text": out})
    elif now and imgui.is_item_hovered():
        ui.tooltip(now)


def inline_raw(panel, key: str, value: float, lo: float, hi: float, fmt: str, tip: str,
               width: float = -1, log: bool = False, dim: bool = False,
               num: bool = True) -> tuple[bool, float]:
    """`Panel._raw_slider` on the kit — a slider with no param behind it (a
    route's depth, GRAPH's backdrop) — in the room the stock one had: the
    kit's track, the readout (`fmt % value`, words and all) at the row's
    end, the panel's ⇧-drag fine mode, its tooltip and its undo report,
    exactly as `_raw_slider` makes them. `(changed, value)`."""
    import math
    k = ui_kit.begin(panel)
    I = _m("interact")
    value = float(value)
    log = log and lo > 0
    t0 = (math.log(max(value, lo) / lo) / math.log(hi / lo) if log
          else (value - lo) / ((hi - lo) or 1.0))
    origin = -lo / (hi - lo) if lo < 0 < hi else 0.0
    shown = fmt % value
    avail = imgui.get_content_region_avail().x
    w = avail if width == -1 else (avail + width if width < 0 else width)
    fh = imgui.get_frame_height()
    x, y, _, _ = ui_kit.block(fh)
    font, size = ("num", ui.FONT_NUM) if num else ("ui", ui.FONT_BASE)
    imgui.push_font(ui._FONTS[font], size)
    # the widest the readout gets, at either end: the layout holds still
    # through a drag (see `_widest`)
    rw = max(imgui.calc_text_size(fmt % v).x for v in (lo, hi))
    imgui.pop_font()
    gap = _m("tokens").SPACE[2]
    beside = w - rw - gap >= SLIDER_TRACK_MIN
    track = w - rw - gap if beside else w
    thumb = k.slider_tbl["thumb"]
    col = ui.DIM if dim else ui.TEXT
    imgui.push_style_var(imgui.StyleVar_.frame_padding, imgui.ImVec2(0, (fh - ui.FONT_NUM) / 2))
    imgui.push_style_var(imgui.StyleVar_.grab_min_size, thumb)
    imgui.push_font(ui._FONTS["num"], ui.FONT_NUM)
    try:
        with _m("uictx").chrome(k):
            changed, v = I.slider(k, key, x, y, track, fh, value, lo, hi, fine=False,
                                  fmt=shown.replace("%", "%%"),
                                  flags=imgui.SliderFlags_.logarithmic if log else 0,
                                  frac=min(max(t0, 0.0), 1.0), origin=origin, box=not beside)
    finally:
        imgui.pop_font()
        imgui.pop_style_var(2)
    if not beside:
        _box_words(k, x, y, w, fh, shown, font, size, col)
    own, t = panel._fine_throw(t0, track - thumb - 2 * GRAB_PAD)   # imgui's own throw
    if own:
        changed = t is not None             # a frame the mouse did not move writes nothing
        v = value if t is None else lo * (hi / lo) ** t if log else lo + t * (hi - lo)
    shift = getattr(panel, "_shift", False)
    st = getattr(panel, "_fine_drag", None)
    hovered = imgui.is_item_hovered()
    if shift and not hovered and st is not None and st["id"] == imgui.get_item_id():
        ui.tooltip(ui.FINE_TIP)
    elif hovered:
        ui.tooltip(f"{ui.FINE_TIP}\n{tip}" if shift else tip)
    if beside:
        text(k.dl, x + track + gap, y, fh, shown, font, size, col)
    ui_kit.end_block((x, y, w, fh))
    return changed, v
