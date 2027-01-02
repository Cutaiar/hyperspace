"""A macro's panel: everything it does, in the side pane while a `macro.<n>`
is selected on the canvas (`ui_graph._node_side`, under the name line).

The macro's knob and its label, then its subscribers: what it *sets* (a
param's base) and what it *scales* (a route's depth). Each has a range,
shown as two knobs: its **ends** (at 0, at full) or its **window** (center,
width), flipped by the chip on its line. The knobs are params
(``macro.<n>.s<k>.<key>``), so each takes a Learn, a route or a lane from its
right-click menu; a lane drives the pair shown.

Every edit is a table verb (``label_macro``, ``add_sub``, ``edit_sub``,
``remove_sub``) the panel's client queues, and every value is read through
the client by id."""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui, ui_fields, ui_kit, ui_routing
from .surface import Command

ENDS, WINDOW = ("lo", "hi"), ("center", "width")
WORDS = {"lo": "at 0", "hi": "at full", "center": "center", "width": "width"}
SET_SAID = "values this knob moves"
SCALE_SAID = "how strongly a route acts"
ADD_VALUE = "+ value to set"
ADD_ROUTE = "+ route to scale"


def _knobs(panel, cells: list[tuple[str, str]]) -> None:
    """`cells` ((param id, word)) as upright knobs sharing a row; a slider
    each where the kit is not there. A param the deck does not have yet is a
    gap."""
    if not ui_kit.ready():
        for pid, word in cells:
            if panel._view_of(pid) is not None:
                ui._micro(word)
                panel._slider(pid, -1)
        return
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = ui_fields.knob_upright_h()
    each = w / len(cells)
    with ui_kit.mod("uictx").chrome(k):
        for i, (pid, word) in enumerate(cells):
            if panel._view_of(pid) is not None:
                ui_fields.knob_upright(panel, k, pid, (x + i * each, y, each, h), word)
    ui_kit.end_block((x, y, w, h))


def _head(word: str, said: str) -> None:
    imgui.dummy(imgui.ImVec2(0, 6))
    ui._micro(word)
    imgui.same_line()
    imgui.text_colored(ui.FAINT, said)
    imgui.separator()


def _sub(panel, mid: str, j: int, s: dict, title: str, shared: list[str]) -> bool:
    """Subscriber `j`: its line, then its range's two knobs. True when it
    asked to be removed."""
    window = s["window"]
    word = "window" if window else "ends"
    chips = ui.chip_w(word, "×")
    room = imgui.get_content_region_avail().x - chips - imgui.get_style().item_spacing.x
    imgui.align_text_to_frame_padding()
    imgui.text(ui.fit_text(title, room))
    ui.flush_right(chips)
    if ui.chip(f"{word}##mode"):
        ui_routing.edit(panel, Command("edit_sub", mid, {"at": j, "window": not window}),
                        label=f"range of {mid}")
    if imgui.is_item_hovered():
        ui.tooltip("Held by its center and width: click for its two ends" if window else
                   "Held by its two ends: click for its center and width")
    imgui.same_line()
    gone = ui.chip("×##gone")
    if imgui.is_item_hovered():
        ui.tooltip("Take this out of the macro")
    if shared:
        imgui.text_colored(ui.WARN, f"also set by {', '.join(shared)}: the last write wins")
    _knobs(panel, [(s["range"][key], WORDS[key])
                   for key in (WINDOW if window else ENDS)])
    return gone


def draw(panel, mid: str) -> None:
    """Macro `mid`'s panel."""
    read = ui_routing.table_read(panel)
    m = read["macros"].get(mid)
    if m is None:
        return
    imgui.set_next_item_width(-1)
    changed, text = ui.input_text_with_hint("##macro_label", "label", m["label"])
    if changed:                                    # a burst of typing: one step
        ui_routing.drag(panel, f"label.{mid}", Command("label_macro", mid, {"label": text}),
                        f"label {mid}", linger=ui_routing.LABEL_LINGER)
    _knobs(panel, [(mid, "knob")])
    subs = list(enumerate(m["subs"]))
    dead = None
    sets = [(j, s) for j, s in subs if s["route"] is None]
    if sets:
        _head("sets", SET_SAID)
        for j, s in sets:
            imgui.push_id(s["range"]["lo"])
            target = panel._view_of(s["base"])
            title = ui_routing._label(panel, s["base"]) or s["base"]
            if target is not None:
                title = f"{title}   {target.text()}"
            others = [x for x in read["shared"].get(s["base"], []) if x != mid]
            if _sub(panel, mid, j, s, title, others):
                dead = j
            imgui.pop_id()
    scales = [(j, s) for j, s in subs if s["route"] is not None]
    if scales:
        _head("scales", SCALE_SAID)
        sources = dict(read["sources"])
        for j, s in scales:
            imgui.push_id(s["range"]["lo"])
            src, tgt = s["route"]
            said = f"{sources.get(src, src)} → {ui_routing._label(panel, tgt) or tgt}"
            if _sub(panel, mid, j, s, said, []):
                dead = j
            imgui.pop_id()
    if dead is not None:
        ui_routing.edit(panel, Command("remove_sub", mid, {"at": dead}),
                        label=f"delete subscriber of {m['label'] or mid}")
    imgui.dummy(imgui.ImVec2(0, 8))
    picked = ui_routing._param_combo(panel, "##add_value", None, -1,
                                     lambda: ui_routing.base_targets(panel), none=ADD_VALUE)
    if picked:
        ui_routing.edit(panel, Command("add_sub", mid, {"base": picked}),
                        label=f"base subscriber of {mid}")
    scaled = {tuple(s["route"]) for _, s in scales}
    free = [r for r in read["routes"] if (r["source"], r["target"]) not in scaled]
    sources = dict(read["sources"])
    imgui.set_next_item_width(-1)
    imgui.begin_disabled(not free)
    if imgui.begin_combo("##add_route", ADD_ROUTE):
        for i, r in enumerate(free):
            name = (f"{sources.get(r['source'], r['source'])} → "
                    f"{ui_routing._label(panel, r['target']) or r['target']}")
            if imgui.selectable(f"{name}##r{i}", False)[0]:
                ui_routing.edit(panel, Command("add_sub", mid,
                                               {"route": [r["source"], r["target"]],
                                                "lo": 0.0, "hi": 1.0}),
                                label=f"depth subscriber of {mid}")
        imgui.end_combo()
    imgui.end_disabled()
