"""A node's clock controls: the one group a timed effect, a shape's spin and a
faces pattern share.

`draw` writes one row at the cursor: what drives the clock (`<node>.clock`), and
beside it the one control that driver reads — a knob for the node's speed while
free, a knob for the tempo division, or the LFO — with a line under the row
saying what it is locked to. A function over the Panel, with no state."""

from __future__ import annotations

from collections.abc import Callable

from imgui_bundle import imgui

from . import ui, ui_fields, ui_kit, ui_lfo
from .modspec import CLOCK_FREE, CLOCK_TEMPO

NO_LFOS = "no LFOs yet"
NO_LFOS_TIP = "Add one from the canvas picker; it then appears in this list."


def lfo_ids(panel, top: int) -> list[int]:
    """The deck's LFOs among ids 1 … `top`, by the params each declares."""
    return [n for n in range(1, top + 1) if panel._view_of(f"lfo.{n}.depth") is not None]


def draw(panel, pre: str, speed: str | None,
         drawn: Callable[[str], None] = lambda pid: None) -> None:
    """Node `pre`'s clock row. `speed`: the id of the param that runs it free,
    None for nothing beside the mode while free;
    `drawn` hears each control's id as it is drawn."""
    v = panel._view_of(f"{pre}.clock")
    if v is None:
        return
    mode = int(v.base or 0)
    own = speed if mode == CLOCK_FREE else \
        f"{pre}.division" if mode == CLOCK_TEMPO else f"{pre}.lfo"
    words = "speed" if mode == CLOCK_FREE else "every" if mode == CLOCK_TEMPO else "follow"
    bpm = panel._view_of(ui_lfo.BPM)
    bpm = None if bpm is None else bpm.base
    if ui_kit.ready():
        _row(panel, v.id, own, words, knob=mode in (CLOCK_FREE, CLOCK_TEMPO))
    else:
        named(panel, v.id, "clock")
        panel._combo(v.id)
        if own is None:
            pass
        elif mode in (CLOCK_FREE, CLOCK_TEMPO):
            panel._row(own, label=words, label_w=ui.HALF_LABEL_W)
        else:
            named(panel, own, words)
            _stock_picker(panel, own)
    drawn(v.id)
    if own is not None:
        drawn(own)
    if mode == CLOCK_TEMPO and bpm is not None:
        _reading(f"{bpm:.0f} bpm")
    elif mode not in (CLOCK_FREE, CLOCK_TEMPO):
        p = panel._view(own)
        n = int(p.base)
        lf = ui_lfo.reading(panel, f"lfo.{n}")
        if lf is not None:
            _reading(ui_lfo.where(lf, bpm))
        else:
            _reading(f"no LFO {n}: held still" if lfo_ids(panel, int(p.hi)) else NO_LFOS,
                     ui.CAUTION)


def _row(panel, mode: str, own: str | None, words: str, knob: bool) -> None:
    """The dropdown `mode` in the left half, `own` in the right: a knob field
    or, not `knob`, the LFO picker under `words`."""
    T = ui_kit.mod("tokens")
    k = ui_kit.begin(panel)
    select_h = ui_fields.head_h() + T.SPACE[1] + ui.FIELD_ROW_H
    h = max(ui_fields.knob_field_h(), select_h)
    x, y, w, _ = ui_kit.block(h)
    half = (w - T.SPACE[2]) / 2
    right = x + half + T.SPACE[2]
    top = y + (h - select_h) / 2
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.labelled(panel, k, mode, (x, top, half, select_h), label="clock")
        if own is None:
            pass
        elif knob:
            ui_fields.knob_field(panel, k, own, (right, y, half, h), label=words)
        else:
            _picker(panel, k, own, (right, top, half, select_h), words)
    ui_kit.end_block((x, y, w, h))


def _picker(panel, k, pid: str, rect, words: str) -> None:
    """The drop-down of the deck's LFOs under `words`; hover, menu and Learn
    are param `pid`'s."""
    p = panel._view(pid)
    n, ids = int(p.base), lfo_ids(panel, int(p.hi))
    names = [f"LFO {i}" for i in ids]
    cur = ids.index(n) if n in ids else len(names)
    if n not in ids:
        names.append(f"LFO {n}")
    got = ui_fields.labelled_choice(panel, k, pid, rect, words, names, cur)
    panel._tip(p, p.tip if ids else NO_LFOS_TIP)
    panel._ctx(p)
    panel._learn_frame(p)
    if got is not None and got < len(ids):
        panel._set(p, {"value": float(ids[got])})


def _stock_picker(panel, pid: str) -> None:
    """The LFO picker as imgui's combo, without the kit."""
    p = panel._view(pid)
    n = int(p.base)
    imgui.set_next_item_width(-1)
    if imgui.begin_combo(f"##{p.id}", f"LFO {n}"):
        for i in lfo_ids(panel, int(p.hi)):
            if imgui.selectable(f"LFO {i}##{p.id}.{i}", i == n)[0]:
                panel._set(p, {"value": float(i)})
        imgui.end_combo()


def named(panel, pid: str, words: str) -> None:
    """The label cell of a control: its hover and menu are the param's."""
    panel._label_cell(words, width=ui.HALF_LABEL_W)
    p = panel._view(pid)
    panel._tip(p)
    panel._ctx_label(p)


def _reading(words: str, color: imgui.ImVec4 | None = None) -> None:
    """A line under the clock row."""
    ui._micro(ui.fit_micro(words, imgui.get_content_region_avail().x),
              ui.FAINT if color is None else color)
