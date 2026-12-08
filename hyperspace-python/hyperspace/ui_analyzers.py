"""The pieces an analyzer node's side pane (`ui_analyzer_node`) draws its bands
with: its band preset row, a meter per band, its master knobs and a band's
strip as rows of params, which band's strip is open, and whether it is the
analyzer a desk controls.

Every control is the node's patch param (``band.<id>.*``, `params.declare_analyzer_node`),
drawn as the side pane draws any param (`ui_graph._param_row`), so a knob's edit is
undoable on its deck's stack and saved with the loadable. A band preset is the
library's (`patches/band/`) and lands on whichever analyzer opens it
(`control.Control.load_preset`). Which band's strip is open, per analyzer, is the
panel's `Control`'s (`Control.sel`, keyed by `control.key`), so a desk's band
buttons and the pane agree.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import tapers, ui, ui_fields, ui_fx
from .bands import CEIL
from .control import key as analyzer_key

STRIP_KEYS = ("f", "q", "curve", "fn", "norm", "trim", "pre", "post", "atk", "dec", "thr",
              "exp", "trn")
MASTER_KEYS = ("gain", "dyn", "trim")
# the words under a knob's label: short, since a knob field's room is narrow
MASTER_WORDS = {"gain": "drive", "dyn": "dynamics", "trim": "trim"}
STRIP_WORDS = {k.key: k.label.lower() for k in tapers.KNOBS}
# said on the on-air deck's analyzer with the lowest id: the one the desk's analyzer
# controls (``band.ctl.*``, ``band.sel.*``) and the renderer's levels (`u_levels`) reach
CONTROLS = "controls: this one"
CONTROLS_TIP = ("The desk's analyzer controls (the APC40's shift faders, the band buttons, the "
                "analyzer patches) and the patterns that draw the bands follow the on-air "
                "deck's analyzer with the lowest id: this one.")
NO_PRESET = "no patch"


def _sel(panel) -> dict:
    """Each analyzer's open band: the panel's `Control`'s, else the pane's own."""
    control = getattr(panel, "control", None)
    if control is not None and isinstance(getattr(control, "sel", None), dict):
        return control.sel
    st = panel.__dict__.setdefault("_analyzers_state", {"sel": {}})
    return st["sel"]


def selected(panel, lst) -> int:
    """The band whose strip is open on analyzer `lst` (kept inside its bands)."""
    sel = _sel(panel)
    k = min(max(int(sel.get(analyzer_key(lst), 0)), 0), max(lst.chain.n - 1, 0))
    sel[analyzer_key(lst)] = k
    return k


def select(panel, lst, k: int) -> None:
    """Open analyzer `lst`'s band `k`."""
    _sel(panel)[analyzer_key(lst)] = int(k)


def controls_this(panel, lst) -> bool:
    """Is `lst` the analyzer a desk controls (`AudioEngine.controls`)?"""
    find = getattr(getattr(panel, "audio", None), "controls", None)
    return find is not None and find() is lst


def _rows(panel, pre: str, keys, words: dict) -> None:
    """Params `<pre>.<key>` for `keys`, each a side-pane row, except that a
    run of knob params (`Param.widget`) is one form of knob fields, as many to
    a row as the pane's width holds (`ui_fx.knob_rows`)."""
    from . import ui_graph
    shown = [(k, [k]) for k in keys if f"{pre}.{k}" in panel.reg]
    shown = ui_fx.knob_runs(shown, lambda k: ui_fields.is_knob(panel, f"{pre}.{k}"))
    for label, ks in shown:
        if label == ui_fx.KNOBS:
            ui_fx.knob_rows(panel, pre, ks, words)
        else:
            ui_graph._param_row(panel, f"{pre}.{ks[0]}")


def _presets(panel, lst) -> None:
    """The analyzer's band preset: a combo of the library's presets (a pick
    opens it on this analyzer), reload, and save over it or as a new one. `lst`
    is a deck's node's analysis (`control.Control`, by its owner)."""
    control, lib = getattr(panel, "control", None), getattr(panel, "library", None)
    if control is None or lib is None or not hasattr(control, "load_preset"):
        return
    from . import ui_loadable
    key = f"band.{lst.id}"
    if ui_loadable._name_field(panel, key, lambda n: _save(panel, control, lst, n),
                               hint="patch name"):
        return
    owner = lst.owner
    cur = control.on_preset(lst.id, owner)
    words = ["reload", "save", "as"]
    shown = (cur + (" ●" if control.moved(lst.id, owner) else "")) if cur else NO_PRESET
    width = -(sum(ui.chip_w(w) for w in words) + 3 * imgui.get_style().item_spacing.x)
    pick = preset_picker(panel, f"preset.{lst.id}", width, shown, cur)
    if pick is not None:
        control.load_preset(pick, lst.id, owner)
    imgui.same_line()
    if ui.chip(f"reload##{lst.id}") and cur:
        control.reload_preset(lst.id, owner)
    imgui.same_line()
    if ui.chip(f"save##{lst.id}"):
        if cur:
            _save(panel, control, lst, cur)
        else:
            ui_loadable._begin_naming(panel, key, "")
    imgui.same_line()
    if ui.chip(f"as##{lst.id}"):
        ui_loadable._begin_naming(panel, key, cur or "")


def preset_picker(panel, key: str, width: float, shown: str, chosen: str | None = None) -> str | None:
    """A combo of the library's band presets under the control id `key`, `shown` on its face
    and `chosen` marked in its list, `width` wide (imgui's rule: negative leaves that much
    room on the right). The name picked this frame, or None; landing it is the caller's."""
    control = getattr(panel, "control", None)
    if control is None or not hasattr(control, "preset_names"):
        return None
    pick = None
    imgui.set_next_item_width(width)
    if imgui.begin_combo(f"##{key}", shown):
        for name in control.preset_names():
            if imgui.selectable(f"{name}##{key}", name == chosen)[0]:
                pick = name
        imgui.end_combo()
    return pick


def _save(panel, control, lst, name: str) -> bool:
    """Write band preset `name` from analyzer `lst`; a refusal is the library's to say."""
    from .library import LibraryError
    try:
        control.save_preset(name, lst.id, lst.owner)
    except LibraryError as e:
        panel.library.say(warning=str(e))
        return False
    return True


def _meters(panel, lst) -> None:
    """The panel's meters for the analyzer (`Panel.meters`), else one bar per
    band: the lane as a route reads it (out / CEIL)."""
    draw = getattr(panel, "meters", None)
    if draw is not None:
        draw(imgui.get_io().delta_time, lst)
        return
    lanes = lst.chain.lanes
    w = imgui.get_content_region_avail().x
    for name, v in zip(lst.chain.band_names, lanes):
        u = float(v) / CEIL if lst.live else 0.0
        imgui.progress_bar(min(max(u, 0.0), 1.0), imgui.ImVec2(w, 0), name)
