"""A node's clock controls: the one group a timed effect, a shape's spin and a
faces pattern share.

`draw` writes rows at the cursor: what drives the clock (`<node>.clock`), then
the one control that driver reads — the node's speed while free (where the
caller has a speed param for it), the tempo division, or the LFO, with a line
saying what it is locked to. A function over the Panel, with no state."""

from __future__ import annotations

from collections.abc import Callable

from imgui_bundle import imgui

from . import ui, ui_fields, ui_kit, ui_lfo
from .modspec import CLOCK_FREE, CLOCK_TEMPO

NO_LFOS = "no LFOs yet"
NO_LFOS_TIP = "Add one from the canvas picker; it then appears in this list."


def synced(panel, pre: str) -> bool:
    """Whether node `pre`'s clock runs on the tempo or an LFO."""
    v = panel._view_of(f"{pre}.clock")
    return v is not None and int(v.base or 0) != CLOCK_FREE


def lfo_ids(panel, top: int) -> list[int]:
    """The deck's LFOs among ids 1 … `top`, by the params each declares."""
    return [n for n in range(1, top + 1) if panel._view_of(f"lfo.{n}.depth") is not None]


def draw(panel, pre: str, speed: str | None = None,
         drawn: Callable[[str], None] = lambda pid: None) -> None:
    """Node `pre`'s clock rows. `speed`: the id of the param that runs it free;
    `drawn` hears each control's id as it is drawn."""
    mode = panel._view_of(f"{pre}.clock")
    if mode is None:
        return
    named(panel, mode.id, "clock")
    panel._combo(mode.id)
    drawn(mode.id)
    mode = int(mode.base or 0)
    if mode == CLOCK_FREE:
        if speed is not None:
            _knob(panel, speed, "speed")
            drawn(speed)
        return
    bpm = panel._view_of(ui_lfo.BPM)
    bpm = None if bpm is None else bpm.base
    if mode == CLOCK_TEMPO:
        _knob(panel, f"{pre}.division", "every")
        drawn(f"{pre}.division")
        if bpm is not None:
            _reading(f"{bpm:.0f} bpm")
        return
    p = panel._view(f"{pre}.lfo")
    named(panel, p.id, "follow")
    n, ids = int(p.base), lfo_ids(panel, int(p.hi))
    _picker(panel, p, n, ids)
    panel._tip(p, p.tip if ids else NO_LFOS_TIP)
    panel._ctx(p)
    panel._learn_frame(p)
    drawn(p.id)
    lf = ui_lfo.reading(panel, f"lfo.{n}")
    if lf is None:
        _reading(f"no LFO {n}: held still" if ids else NO_LFOS, ui.CAUTION)
    else:
        _reading(ui_lfo.where(lf, bpm))


def _knob(panel, pid: str, words: str) -> None:
    """`pid` as a knob named `words`, or imgui's slider without the kit."""
    if not ui_kit.ready():
        panel._row(pid, label=words, label_w=ui.HALF_LABEL_W)
        return
    k = ui_kit.begin(panel)
    h = ui_fields.knob_field_h()
    x, y, w, _ = ui_kit.block(h)
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.knob_field(panel, k, pid, (x, y, w, h), label=words)
    ui_kit.end_block((x, y, w, h))


def named(panel, pid: str, words: str) -> None:
    """The label cell of a control: its hover and menu are the param's."""
    panel._label_cell(words, width=ui.HALF_LABEL_W)
    p = panel._view(pid)
    panel._tip(p)
    panel._ctx_label(p)


def _picker(panel, p, n: int, ids: list[int]) -> None:
    """The drop-down of the deck's LFOs `ids`, `n` shown: the kit's Select, as
    the pickers above it are, or imgui's combo without the kit."""
    names = [f"LFO {i}" for i in ids]
    shown = f"LFO {n}"
    if ui_kit.ready():
        k = ui_kit.begin(panel)
        h = imgui.get_frame_height()
        x, y, w, _ = ui_kit.block(h)
        cur = ids.index(n) if n in ids else -1
        with ui_kit.mod("uictx").chrome(k):
            got = ui_fields.choice(panel, k, p.id, (x, y, w, h),
                                   names if cur >= 0 else [*names, shown],
                                   cur if cur >= 0 else len(names))
        ui_kit.end_block((x, y, w, h))
    else:
        got = None
        imgui.set_next_item_width(-1)
        if imgui.begin_combo(f"##{p.id}", shown):
            for i, name in enumerate(names):
                if imgui.selectable(f"{name}##{p.id}.{i}", ids[i] == n)[0]:
                    got = i
            imgui.end_combo()
    if got is not None and got < len(ids):
        panel._set(p, {"value": float(ids[got])})


def _reading(words: str, color: imgui.ImVec4 | None = None) -> None:
    """A line under the control, in the column of the controls."""
    imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + ui.HALF_LABEL_W)
    ui._micro(ui.fit_micro(words, imgui.get_content_region_avail().x),
              ui.FAINT if color is None else color)
