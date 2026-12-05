"""The shape node's panel: everything the shape is, in the side pane while
the shape is selected on the canvas (`ui_graph._node_side`, under the
wireframe preview and the name line).

Its sections, top to bottom (`SECTIONS`):

- **shape**: the big cell count and the shape's names (`hero`), then the
  shape menu (`Panel._shape_combo`, grouped 4D / 3D / Scenes by family),
  the view group's preset strip in the header;
- **transform**: where the shape is and how it is turned in the world:
  position x and y, scale, yaw and pitch, and its reset;
- **spin**: which of the six planes turn (one joined toggle group, the W
  planes at a third while they can do nothing: a 3D shape, or the 3D
  switch holding w), the play switch and the 4D reset, the speed, each
  plane's rate and phase two to a row; the rot group's preset strip in the
  header;
- **look**: brightness, 4D depth, points, lines, faces and the 3D switch,
  the layers' opacities (the faces' only while there are faces), screen
  strokes, and what the faces show;
- **fractal**, only while the shape is a fractal: how deep the view is and
  whether a grab holds the shape or the space, then the dive, the detail,
  the reach and the near, Additive and To the top;
- **copies**: the instance count and Fit, and with more than one the
  layout, the motion and its depth and rate, the spacing and a lattice's
  perspective;
- any other param the shape node has (a keyed node's black is clear) under
  a header of its own, so the panel shows every one of the node's params.

Every value is read through the registry by its id, never off the deck's
render state. On the kit (`ui_fields`) where it is there; else the stock
widgets, one row per param.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import field, fractal, ui, ui_fields, ui_kit
from .geometry import SHAPES, geom
from .params import PLANES, Kind

SHAPE = "shape.1"
FORM = f"{SHAPE}.form"
PLANE_IDS = tuple(f"{SHAPE}.plane.{name}" for name in PLANES)
RATE_IDS = tuple(f"{SHAPE}.rate.{name}" for name in PLANES)
PHASE_IDS = tuple(f"{SHAPE}.phase.{name}" for name in PLANES)
TRANSFORM = (f"{SHAPE}.position.x", f"{SHAPE}.position.y", f"{SHAPE}.scale",
             f"{SHAPE}.yaw", f"{SHAPE}.pitch", f"{SHAPE}.reset")
SPIN = (*PLANE_IDS, f"{SHAPE}.rotate", f"{SHAPE}.reset_w", f"{SHAPE}.speed",
        *RATE_IDS, *PHASE_IDS)
LOOK = tuple(f"{SHAPE}.{k}" for k in (
    "bright", "depth4", "points", "lines", "faces", "three_d", "points_alpha",
    "lines_alpha", "faces_opacity", "screen_strokes", "face_map"))
FRACTAL = tuple(f"{SHAPE}.frac_{k}" for k in ("dive", "detail", "far", "near", "additive", "top"))
COPIES = ("view.instances", "view.inst_fit", "view.inst_layout", "view.inst_motion",
          "view.inst_amp", "view.inst_rate", "view.inst_spacing", "view.inst_persp")
# (title, the registry group whose preset strip heads it, its params)
SECTIONS: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (
    ("shape", "view", (FORM,)),
    ("transform", "transform", TRANSFORM),
    ("spin", "rot", SPIN),
    ("look", None, LOOK),
    ("fractal", None, FRACTAL),
    ("copies", None, COPIES),
)
OTHER = "other"          # the header over a param of the node no section names
PLANES_CELL = "planes"   # the spin's joined plane toggles, one cell


def value(panel, pid: str) -> float:
    """`pid`'s effective value: what the shape draws with now."""
    return float(panel.reg[pid].value)


def form(panel) -> int:
    """The shape's form, an index into `geometry.SHAPES`."""
    return int(value(panel, FORM))


def is_fractal(panel) -> bool:
    """Is the shape a fractal now: the fractal section shows only then."""
    return fractal.spec_of(form(panel)) is not None


def shown(panel) -> tuple[str, ...]:
    """The sections drawn now, in order: the fractal's only for a fractal."""
    return tuple(t for t, _, _ in SECTIONS if t != "fractal" or is_fractal(panel))


def fractal_lines(panel, dive) -> list[str]:
    """What the fractal section says above its controls: the shape, how
    many levels in and the scale, and whether a grab holds the shape or the
    space. `dive` the shape's dive (`fractal.Dive`), None for none."""
    depth = len(dive.path) if dive is not None else 0
    inside = bool(getattr(dive, "inside", False))
    where = ("inside: a grab holds the space" if inside
             else "outside: a grab holds the shape")
    return [SHAPES[form(panel)].name,
            f"{depth} level{'s' if depth != 1 else ''} in · scale {value(panel, f'{SHAPE}.scale'):.2f}",
            where]


def held_w(panel) -> str:
    """Why the W planes do nothing now ("" while they act): a 3D shape has
    no w, and the 3D switch holds it."""
    if SHAPES[form(panel)].dims == 3:
        return "a 3D shape has no w"
    return "the 3D switch holds w" if value(panel, f"{SHAPE}.three_d") else ""


# ---------------------------------------------------------------- the forms

def transform_spec() -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    return [[(f"{SHAPE}.position.x", fh), (f"{SHAPE}.position.y", fh)],
            [(f"{SHAPE}.scale", fh)],
            [(f"{SHAPE}.yaw", fh), (f"{SHAPE}.pitch", fh)],
            [(f"{SHAPE}.reset", rh)]]


def spin_spec() -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    out = [[(PLANES_CELL, rh)], [(f"{SHAPE}.rotate", rh), (f"{SHAPE}.reset_w", rh)],
           [(f"{SHAPE}.speed", fh)], [None]]
    for ids in (RATE_IDS, PHASE_IDS):
        out += [[(ids[i], fh), (ids[i + 1], fh)] for i in range(0, len(ids), 2)]
    return out


def look_spec(panel) -> list:
    """The look's form: the faces' opacity only while there are faces."""
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = SHAPE
    out = [[(f"{s}.bright", fh)], [(f"{s}.depth4", fh)],
           [(f"{s}.points", rh), (f"{s}.lines", rh)],
           [(f"{s}.faces", rh), (f"{s}.three_d", rh)],
           [(f"{s}.points_alpha", fh), (f"{s}.lines_alpha", fh)]]
    out.append([(f"{s}.faces_opacity", fh), (f"{s}.screen_strokes", rh)]
               if value(panel, f"{s}.faces") else [(f"{s}.screen_strokes", rh)])
    out.append([(f"{s}.face_map", ui_fields.labelled_h(panel, f"{s}.face_map"))])
    return out


def fractal_spec() -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = SHAPE
    return [[(f"{s}.frac_dive", fh)], [(f"{s}.frac_detail", fh)],
            [(f"{s}.frac_far", fh), (f"{s}.frac_near", fh)],
            [(f"{s}.frac_additive", rh), (f"{s}.frac_top", rh)]]


def copies_spec(panel) -> list:
    """The copies' form: their rows past the count only with more than one,
    the motion's depth and rate only while they move, a lattice's
    perspective only for a lattice."""
    fh = ui_fields.slider_h()
    out: list[list] = [[("view.instances", fh, 2.0), ("view.inst_fit", fh, 1.0)]]
    if value(panel, "view.instances") > 1:
        # a select under its label: as tall as `ui_fields.labelled` draws it
        out.append([(pid, ui_fields.labelled_h(panel, pid))
                    for pid in ("view.inst_layout", "view.inst_motion")])
        if int(value(panel, "view.inst_motion")):
            out.append([("view.inst_amp", fh), ("view.inst_rate", fh)])
        if field.is_3d(int(value(panel, "view.inst_layout"))):
            out.append([("view.inst_spacing", fh), ("view.inst_persp", fh)])
        else:
            out.append([("view.inst_spacing", fh)])
    return out


# ---------------------------------------------------------------- drawing

def hero(panel) -> None:
    """The shape section's head: the big cell count, the shape's names,
    its dimension, vertices and edges, and its symmetry beside it."""
    i = form(panel)
    sh = SHAPES[i]
    g = geom(i)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_BIG)
    imgui.text(f"{sh.cells or '—'}")
    imgui.pop_font()
    imgui.same_line(0, 16)
    imgui.begin_group()
    ui._micro("cells", ui.FAINT)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_BASE + 4)
    imgui.text(sh.name)
    imgui.pop_font()
    ui._micro(sh.alias, ui.RED)
    ui._micro(f"{sh.dims}D  ·  {g.get('corners', g['n'])}V {g['m']}E  ·  {sh.sym}")
    imgui.end_group()
    imgui.spacing()


def draw(panel, pids, dive=None) -> None:
    """The shape node's sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`. `dive` the
    shape's dive, for the fractal section's words."""
    reg = panel.reg
    kit = ui_kit.ready()
    for title, group, ids in SECTIONS:
        if title not in shown(panel):
            continue
        imgui.spacing()
        panel._section(title, group)
        if title == "shape":
            hero(panel)
            panel._shape_combo()
            continue
        if title == "fractal":
            for i, s in enumerate(fractal_lines(panel, dive)):
                (imgui.text if i == 0 else imgui.text_disabled)(s)
        if kit:
            k = ui_kit.begin(panel)
            with ui_kit.mod("uictx").chrome(k):
                ui_fields.form(panel, k, spec(panel, title), lambda key, r, k=k: _cell(panel, k, key, r))
        else:
            for pid in cells(spec(panel, title)):
                _stock(panel, pid)
    named = {pid for _, _, ids in SECTIONS for pid in ids}
    rest = [pid for pid in pids if pid not in named and pid in reg]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _row(panel, pid) if kit else _stock(panel, pid)


def spec(panel, title: str) -> list:
    """Section `title`'s form, as `ui_fields.rows` takes it."""
    return {"transform": transform_spec, "spin": spin_spec, "fractal": fractal_spec,
            "look": lambda: look_spec(panel), "copies": lambda: copies_spec(panel)}[title]()


def cells(form_spec) -> list[str]:
    """The param ids a form draws, in its order: the plane cell its six."""
    out: list[str] = []
    for row in form_spec:
        for c in row:
            if c is not None:
                out += list(PLANE_IDS) if c[0] == PLANES_CELL else [c[0]]
    return out


def _cell(panel, k, key: str, rect) -> None:
    if key == PLANES_CELL:
        held = held_w(panel)
        inert = {pid for pid, name in zip(PLANE_IDS, PLANES) if held and name.endswith("W")}
        ui_fields.toggles(panel, k, list(PLANE_IDS), list(PLANES), rect, inert=inert)
    elif key in RATE_IDS:
        ui_fields.slider(panel, k, key, rect, label=f"{key[-2:]} rate")
    elif key in PHASE_IDS:
        ui_fields.slider(panel, k, key, rect, label=f"{key[-2:]} phase")
    elif key == "view.inst_fit":            # beside the count: on the count's slider row
        x, y, w, h = rect
        sh = ui.FIELD_ROW_H
        ui_fields.switch(panel, k, key, (x, y + h - sh - (ui.FIELD_SLIDER_H - sh) / 2, w, sh))
    else:
        ui_fields.labelled(panel, k, key, rect)


def _row(panel, pid: str) -> None:
    """One param as a row of its own on the kit: `ui_fields.labelled`."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = ui_fields.labelled_h(panel, pid)
    with ui_kit.mod("uictx").chrome(k):
        ui_fields.labelled(panel, k, pid, (x, y, w, h))
    ui_kit.end_block((x, y, w, h + ui_kit.mod("tokens").SPACE[3]))


def _stock(panel, pid: str) -> None:
    """One param as the stock widget for its kind, without the kit."""
    kind = panel._real(panel.reg[pid]).kind
    if kind is Kind.CONTINUOUS:
        panel._slider(pid)
    elif kind is Kind.TOGGLE:
        panel._check(pid)
    elif kind is Kind.ENUM:
        panel._combo(pid, -1)
    else:
        panel._button(pid)
