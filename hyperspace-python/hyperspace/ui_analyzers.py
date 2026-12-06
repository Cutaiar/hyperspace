"""An analyzer device's body in GRAPH's side pane: what it listens to, a meter
per band, its master knobs, adding and removing a band, and the selected band's
strip.

The analysis is the engine's (`audio.Listener`, `AudioEngine.analyzer`); every
control here is its shared meta param (`band.<id>.*`, `params.build_meta`), drawn
as the side pane draws any param (`ui_graph._param_row`), so a knob's edit is
undoable and saved with the show as the main analyzer's are. Adding a band appends
it to the layout through `band.<id>.layout`, so no band's number moves; removing one
is the analyzer's own (`Analyzer.remove_band`), and the bands above it are
renumbered. Every edit here is on the analyzer's own undo stack (`undo.install_device`,
`deck.DeviceStacks`), ⌘Z over the pane reaching it; adding or removing a band is a
step there that holds the layout.

Pure draw over the panel: no state but which band's strip is open, per analyzer.
"""

from __future__ import annotations

import json

from imgui_bundle import imgui

from . import ui, undo
from .analyzer import N_MAX
from .bands import CEIL

GROUP = "analyzer"      # the analyzer devices' param group (`params.build_meta`)
STRIP_KEYS = ("f", "q", "curve", "fn", "norm", "trim", "pre", "post", "atk", "dec", "thr",
              "exp", "trn")
MASTER_KEYS = ("gain", "dyn", "trim")
WAITING = "waiting for {source}: its lanes rest"
NO_ENGINE = "no audio engine"


def listener_of(panel, device):
    """The engine's analysis behind analyzer device `device`, or None."""
    audio = getattr(panel, "audio", None)
    find = getattr(audio, "analyzer", None)
    return find(device.role) if find is not None else None


def is_analyzer_node(n) -> bool:
    """Is GRAPH node `n` an analyzer device's?"""
    return n.kind == "device" and getattr(n.ref, "kind", "") == "analyzer"


def _state(panel) -> dict:
    st = getattr(panel, "_analyzers_state", None)
    if st is None:
        st = panel._analyzers_state = {"sel": {}}
    return st


def selected(panel, ident: str, n: int) -> int:
    """The band whose strip is open on analyzer `ident` (kept inside its `n` bands)."""
    sel = _state(panel)["sel"]
    k = min(max(int(sel.get(ident, 0)), 0), max(n - 1, 0))
    sel[ident] = k
    return k


def taps_words(lst) -> str:
    """``scarlett:1, scarlett:3 ×0.5`` — its taps on its source."""
    return ", ".join(f"{lst.source}:{ch}" + ("" if g == 1.0 else f" ×{g:g}") for ch, g in lst.taps)


def add_band(panel, lst) -> bool:
    """Append a band in the widest gap through the layout param (no band's
    number moves), one step on the analyzer's stack. False at `N_MAX`."""
    if lst.chain.n >= N_MAX:
        return False
    undo.push_device(lst.id, "add a band", load=True)
    layout = lst.chain.layout()
    layout["bands"].append({"f": lst.chain._widest_gap(), "q": 1.0, "curve": "rect"})
    panel.reg[f"band.{lst.id}.layout"].set(json.dumps(layout, sort_keys=True))
    _state(panel)["sel"][lst.id] = lst.chain.n - 1
    return True


def remove_band(panel, lst, i: int) -> bool:
    """Drop band `i`, one step on the analyzer's stack; the last band stays.
    Its params are rebuilt."""
    if lst.chain.n <= 1:
        return False
    undo.push_device(lst.id, f"remove {lst.chain.band_names[i]}", load=True)
    lst.chain.remove_band(i)
    panel.audio.analyzers_changed()
    return True


def listed(panel) -> list:
    """Every analyzer device's analysis this environment lists, in listed order."""
    find = getattr(getattr(panel, "audio", None), "listed", None)
    return list(find()) if find is not None else []


def _picker(panel, lst) -> None:
    """Which analyzer this is, among all of them: a combo of their names with ‹ › beside it,
    each selecting that analyzer's node. Nothing to pick among when it is the only one."""
    every = listed(panel)
    if len(every) < 2:
        return
    here = next((i for i, x in enumerate(every) if x.id == lst.id), 0)
    imgui.set_next_item_width(-ui.button_w("‹") - ui.button_w("›") - 16)
    changed, pick = imgui.combo("##analyzer", here, [x.label for x in every])
    imgui.same_line()
    if ui.button("‹"):
        pick, changed = (here - 1) % len(every), True
    imgui.same_line()
    if ui.button("›"):
        pick, changed = (here + 1) % len(every), True
    if changed and pick != here:
        panel.select_graph_node(f"device:{every[pick].id}")


def body(panel, device) -> None:
    """The side pane's view of analyzer device `device`."""
    lst = listener_of(panel, device)
    if lst is not None and imgui.is_window_hovered(imgui.HoveredFlags_.child_windows):
        panel._device_under = lst.id       # ⌘Z here: its own stack (`Panel.in_meta_section`)
    if lst is None:
        imgui.text_disabled(NO_ENGINE if getattr(panel, "audio", None) is None
                            else device.status)
        return
    from . import ui_graph
    _picker(panel, lst)
    imgui.text_disabled(ui.fit_text(f"listens to {taps_words(lst)}",
                                    imgui.get_content_region_avail().x))
    if not lst.live:
        imgui.text_colored(ui.FAINT, WAITING.format(source=lst.source))
    _meters(panel, lst)
    imgui.separator()
    for key in MASTER_KEYS:
        pid = f"band.{lst.id}.{key}"
        if pid in panel.reg:
            ui_graph._param_row(panel, pid)
    imgui.separator()
    n = lst.chain.n
    k = selected(panel, lst.id, n)
    names = lst.chain.band_names
    imgui.set_next_item_width(-ui.button_w("+") - ui.button_w("−") - 16)
    changed, pick = imgui.combo("##band", k, names)
    if changed:
        _state(panel)["sel"][lst.id] = pick
        k = pick
    imgui.same_line()
    if ui.button("+") and add_band(panel, lst):
        return                      # (its params are new: drawn next frame)
    imgui.same_line()
    if ui.button("−") and remove_band(panel, lst, k):
        return
    for key in STRIP_KEYS:
        pid = f"band.{lst.id}.{k}.{key}"
        if pid in panel.reg:
            ui_graph._param_row(panel, pid)


def _meters(panel, lst) -> None:
    """One bar per band: the lane as a route reads it (out / CEIL)."""
    lanes = lst.chain.lanes
    w = imgui.get_content_region_avail().x
    for name, v in zip(lst.chain.band_names, lanes):
        u = float(v) / CEIL if lst.live else 0.0
        imgui.progress_bar(min(max(u, 0.0), 1.0), imgui.ImVec2(w, 0), name)
