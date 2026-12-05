"""The FRACTAL section: what a self-similar shape shows, and where
the view is inside it.

- what the shape is and where the view is: how many cells in, whether the
  fist holds the shape (outside) or the space (inside), the
  zoom;
- **Dive** (`shape.1.frac_dive`): a dive rate in levels a second,
  signed — it dives for good, or climbs out to the whole shape;
- **Detail** (`shape.1.frac_detail`), **Reach** (`shape.1.frac_far`) and **Near**
  (`shape.1.frac_near`): how small a cell splits on screen, how far into the
  shape cells are drawn and how near the eye before they dissolve — the
  look's own, saved and routable;
- **Additive** (`shape.1.frac_additive`, not saved) and **To the top**
  (`shape.1.frac_top`).

On any other shape it says how to pick one. On the kit (`ui_fields`) where
it is there, else the stock widgets.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import fractal, ui, ui_fields, ui_kit
from .geometry import SHAPES
from .view import shape_of

SLIDERS = ("shape.1.frac_dive", "shape.1.frac_detail", "shape.1.frac_far", "shape.1.frac_near")


def lines(view) -> list[str]:
    """What the section says of the view's shape: which, the depth, inside or out."""
    shape = shape_of(view)
    if fractal.spec_of(shape.form) is None:
        return [f"{SHAPES[int(shape.form)].name} is not a fractal.",
                "Pick one in VIEW's shape menu: 3D → Fractals, or 4D → 4D fractals."]
    d = shape.dive
    depth = len(d.path) if d is not None else 0
    inside = bool(getattr(d, "inside", False))
    where = ("inside: a grab holds the space" if inside
             else "outside: a grab holds the shape")
    return [SHAPES[int(shape.form)].name,
            f"{depth} level{'s' if depth != 1 else ''} in · zoom {float(shape.zoom):.2f}",
            where]


def spec() -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    return [[("shape.1.frac_dive", fh)],
            [("shape.1.frac_detail", fh)], [("shape.1.frac_far", fh), ("shape.1.frac_near", fh)],
            [None], [("shape.1.frac_additive", rh), ("shape.1.frac_top", rh)]]


def page(panel, dt: float) -> None:
    view = panel.view
    panel._section("fractal")
    said = lines(view)
    for i, s in enumerate(said):
        if i == 0:
            imgui.text(s)
        else:
            imgui.text_disabled(s)
    if fractal.spec_of(shape_of(view).form) is None:
        return
    if not ui_kit.ready():
        for pid in SLIDERS:
            ui_fields.inline_slider(panel, pid)
        ui_fields.inline_check(panel, "shape.1.frac_additive")
        ui_fields.inline_button(panel, "shape.1.frac_top")
        return
    k = ui_kit.begin(panel)
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, spec(), lambda key, r: ui_fields.any_param(panel, k, key, r))
