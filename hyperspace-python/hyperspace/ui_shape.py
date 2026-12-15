"""A shape node's panel: everything the shape is, in the side pane while
the shape is selected on the canvas (`ui_graph._node_side`, under the
wireframe preview and the name line). Every shape node has its own: each
function takes the node's id (`shape.2`) and reads its params, `<id>.<key>`
(the sections hold the keys).

Its sections, top to bottom (`SECTIONS`):

- **shape**: the big cell count and the shape's names (`hero`), then the
  shape menu (`Panel._shape_combo`, grouped 4D / 3D / Compound shapes by family, with
  the chip that opens the shape atlas, `ui_shape_map`),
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
- any other param the shape node has (a keyed node's black is clear) under
  a header of its own, so the panel shows every one of the node's params.

Every value is read through the panel's client (`ui_client`) by its id,
never off the deck's render state, and what the shape is (its names, cells,
dimension, whether it is a fractal) is the catalog's, read through the
client too (`PanelClient.shape`). On the kit (`ui_fields`) where it is
there; else the stock widgets, one row per param. Its copies are an instancing node's
(`ui_instances`).
"""

from __future__ import annotations

from typing import Any

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit
from .paramspec import PAN_FLIP, PLANE_NAMES, Kind

# each section's params by their keys, under the node's id
FORM = "form"
PLANE_KEYS = tuple(f"plane.{name}" for name in PLANE_NAMES)
RATE_KEYS = tuple(f"rate.{name}" for name in PLANE_NAMES)
PHASE_KEYS = tuple(f"phase.{name}" for name in PLANE_NAMES)
TRANSFORM = ("position.x", "position.y", "position.z", "scale", "orientation.x",
             "orientation.y", "orientation.z", "reset")
SPIN = (*PLANE_KEYS, "rotate", "reset_w", "speed", *RATE_KEYS, *PHASE_KEYS)
LOOK = ("bright", "depth4", "points", "lines", "faces", "three_d", "points_alpha",
        "lines_alpha", "faces_opacity", "screen_strokes", "face_map")
FRACTAL = tuple(f"frac_{k}" for k in ("dive", "detail", "far", "near", "additive", "top"))
NEST = ("nest", *(f"nest_{k}" for k in ("with", "dive", "twist", "axis", "fit", "slack",
                                         "spins", "spin")))
# (title, the registry group whose preset strip heads it, its params' keys)
SECTIONS: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (
    ("shape", "view", (FORM,)),
    ("transform", "transform", TRANSFORM),
    ("spin", "rot", SPIN),
    ("look", None, LOOK),
    ("fractal", None, FRACTAL),
    ("nest", None, NEST),
)
NAMED = frozenset(k for _, _, keys in SECTIONS for k in keys)   # every key a section names
OTHER = "other"          # the header over a param of the node no section names
PLANES_CELL = "planes"   # the spin's joined plane toggles, one cell


def ids(name: str, keys) -> tuple[str, ...]:
    """Shape node `name`'s params of `keys`: `ids("shape.2", TRANSFORM)`."""
    return tuple(f"{name}.{k}" for k in keys)


def value(panel, pid: str) -> float:
    """`pid`'s effective value: what the shape draws with now (0 where the
    deck has no such param)."""
    v = panel._view_of(pid)
    got = v.value if v is not None else None
    return float(got) if got is not None else 0.0


def form(panel, name: str) -> int | None:
    """Shape node `name`'s form, an index into the shape catalog (None:
    the deck has no such node)."""
    v = panel._view_of(f"{name}.{FORM}")
    got = v.value if v is not None else None
    return int(got) if got is not None else None


# `shape`'s word for "not read yet": the functions below read it themselves
_ASK: Any = object()


def shape(panel, name: str) -> dict[str, Any] | None:
    """What the catalog says of shape node `name`'s form now
    (`PanelClient.shape`); None where it names no shape."""
    c, i = ui_client.of(panel), form(panel, name)
    return c.shape(i) if c is not None and i is not None else None


def is_fractal(panel, name: str, sh: Any = _ASK) -> bool:
    """Is shape node `name` a fractal now: the fractal section shows only
    then. `sh` its `shape`, where the caller has read it this frame."""
    sh = shape(panel, name) if sh is _ASK else sh
    return sh is not None and bool(sh["fractal"])


def can_nest(panel, name: str, sh: Any = _ASK) -> bool:
    """Can shape node `name` be nested now (`nest.nests`: a 3D shape that is
    no fractal and no compound shape): the nest section shows only then."""
    sh = shape(panel, name) if sh is _ASK else sh
    return (sh is not None and sh["dims"] == 3 and not sh["fractal"]
            and sh["family"] != "Compound shapes")


def shown(panel, name: str, sh: Any = _ASK) -> tuple[str, ...]:
    """The sections drawn now, in order: the fractal's only for a fractal,
    the nest's only for a shape that can be nested."""
    sh = shape(panel, name) if sh is _ASK else sh
    gone = {"fractal": not is_fractal(panel, name, sh), "nest": not can_nest(panel, name, sh)}
    return tuple(t for t, _, _ in SECTIONS if not gone.get(t, False))


def fractal_lines(panel, name: str, dive, sh: Any = _ASK) -> list[str]:
    """What the fractal section says above its controls: the shape, how
    many levels in and the scale, and whether a grab holds the shape or the
    space. `dive` the shape's dive (`fractal.Dive`), None for none."""
    depth = len(dive.path) if dive is not None else 0
    inside = bool(getattr(dive, "inside", False))
    where = ("inside: a grab holds the space" if inside
             else "outside: a grab holds the shape")
    scale = value(panel, f"{name}.scale")
    sh = shape(panel, name) if sh is _ASK else sh
    return [sh["name"] if sh is not None else "",
            f"{depth} level{'s' if depth != 1 else ''} in · scale {scale:.2f}",
            where]


def held_w(panel, name: str, sh: Any = _ASK) -> str:
    """Why the W planes do nothing now ("" while they act): a 3D shape has
    no w, and the 3D switch holds it."""
    sh = shape(panel, name) if sh is _ASK else sh
    if sh is not None and sh["dims"] == 3:
        return "a 3D shape has no w"
    return "the 3D switch holds w" if value(panel, f"{name}.three_d") else ""


# ---------------------------------------------------------------- the forms

def transform_spec(name: str) -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = name
    return [[ui_fields.pad_cell(ids(s, ("position.x", "position.y")), "Position", flip=PAN_FLIP)],
            [(f"{s}.position.z", fh), (f"{s}.scale", fh)],
            [(f"{s}.orientation.x", fh), (f"{s}.orientation.y", fh)],
            [(f"{s}.orientation.z", fh)],
            [(f"{s}.reset", rh)]]


def spin_spec(name: str) -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    kh = ui_fields.knob_field_h()
    s = name
    out = [[(PLANES_CELL, rh)], [(f"{s}.rotate", rh), (f"{s}.reset_w", rh)],
           [(f"{s}.speed", fh)], [None]]
    for got in (ids(s, RATE_KEYS), ids(s, PHASE_KEYS)):
        out += [[(got[i], kh), (got[i + 1], kh)] for i in range(0, len(got), 2)]
    return out


def look_spec(panel, name: str) -> list:
    """The look's form: the faces' opacity only while there are faces."""
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = name
    out = [[(f"{s}.bright", fh)], [(f"{s}.depth4", fh)],
           [(f"{s}.points", rh), (f"{s}.lines", rh)],
           [(f"{s}.faces", rh), (f"{s}.three_d", rh)],
           [(f"{s}.points_alpha", fh), (f"{s}.lines_alpha", fh)]]
    out.append([(f"{s}.faces_opacity", fh), (f"{s}.screen_strokes", rh)]
               if value(panel, f"{s}.faces") else [(f"{s}.screen_strokes", rh)])
    out.append([(f"{s}.face_map", ui_fields.labelled_h(panel, f"{s}.face_map"))])
    return out


def fractal_spec(name: str) -> list:
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = name
    return [[(f"{s}.frac_dive", fh)], [(f"{s}.frac_detail", fh)],
            [(f"{s}.frac_far", fh), (f"{s}.frac_near", fh)],
            [(f"{s}.frac_additive", rh), (f"{s}.frac_top", rh)]]


def nest_spec(panel, name: str) -> list:
    """The nest's form: its switch alone while it is off."""
    fh, rh = ui_fields.slider_h(), ui.FIELD_ROW_H
    s = name
    if not value(panel, f"{s}.nest"):
        return [[(f"{s}.nest", rh)]]

    def choice(key: str) -> tuple[str, float]:
        return f"{s}.{key}", ui_fields.labelled_h(panel, f"{s}.{key}")
    return [[(f"{s}.nest", rh)], [choice("nest_with")], [(f"{s}.nest_dive", fh)],
            [(f"{s}.nest_twist", fh)], [choice("nest_axis"), choice("nest_fit")],
            [(f"{s}.nest_slack", fh)], [choice("nest_spins")], [(f"{s}.nest_spin", fh)]]


# ---------------------------------------------------------------- drawing

def hero(panel, name: str, sh: Any = _ASK) -> None:
    """The shape section's head: the big cell count, the shape's names,
    its dimension, vertices and edges, and its symmetry beside it."""
    sh = shape(panel, name) if sh is _ASK else sh
    if sh is None:
        return
    imgui.push_font(ui._FONTS["micro"], ui.FONT_BIG)
    imgui.text(f"{sh['cells'] or '—'}")
    imgui.pop_font()
    imgui.same_line(0, 16)
    imgui.begin_group()
    ui._micro("cells", ui.FAINT)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_BASE + 4)
    imgui.text(sh["name"])
    imgui.pop_font()
    ui._micro(sh["alias"], ui.RED)
    ui._micro(f"{sh['dims']}D  ·  {sh['corners']}V {sh['edges']}E  ·  {sh['sym']}")
    imgui.end_group()
    imgui.spacing()


def draw(panel, name: str, pids, dive=None) -> None:
    """Shape node `name`'s sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`. `dive` the
    shape's dive, for the fractal section's words. The shape is read once,
    before the first section: a pick on its menu shows from the next frame."""
    kit = ui_kit.ready()
    sh = shape(panel, name)
    drawn = shown(panel, name, sh)
    for title, group, _keys in SECTIONS:
        if title not in drawn:
            continue
        imgui.spacing()
        panel._section(title, group)
        if title == "shape":
            hero(panel, name, sh)
            panel._shape_combo(f"{name}.{FORM}")
            continue
        if title == "fractal":
            for i, s in enumerate(fractal_lines(panel, name, dive, sh)):
                (imgui.text if i == 0 else imgui.text_disabled)(s)
        if kit:
            k = ui_kit.begin(panel)
            with ui_kit.mod("uictx").chrome(k):
                ui_fields.form(panel, k, spec(panel, name, title),
                               lambda key, r, k=k: _cell(panel, name, k, key, r, sh))
        else:
            for pid in cells(name, spec(panel, name, title)):
                _stock(panel, pid)
    head = f"{name}."
    rest = [pid for pid in pids
            if not (pid.startswith(head) and pid[len(head):] in NAMED)
            and panel._view_of(pid) is not None]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _row(panel, pid) if kit else _stock(panel, pid)


def spec(panel, name: str, title: str) -> list:
    """Shape node `name`'s section `title`'s form, as `ui_fields.rows` takes it."""
    return {"transform": transform_spec, "spin": spin_spec, "fractal": fractal_spec,
            "look": lambda n: look_spec(panel, n),
            "nest": lambda n: nest_spec(panel, n)}[title](name)


def cells(name: str, form_spec) -> list[str]:
    """The param ids a form draws, in its order: the plane cell its six."""
    out: list[str] = []
    for row in form_spec:
        for c in row:
            if c is None:
                continue
            if isinstance(c[0], ui_fields.PadCell):
                out += list(c[0].pids)
            else:
                out += list(ids(name, PLANE_KEYS)) if c[0] == PLANES_CELL else [c[0]]
    return out


def _cell(panel, name: str, k, key: str, rect, sh: Any = _ASK) -> None:
    if key == PLANES_CELL:
        held = held_w(panel, name, sh)
        planes = ids(name, PLANE_KEYS)
        inert = {pid for pid, plane in zip(planes, PLANE_NAMES) if held and plane.endswith("W")}
        ui_fields.toggles(panel, k, list(planes), list(PLANE_NAMES), rect, inert=inert)
    elif key in ids(name, RATE_KEYS) or key in ids(name, PHASE_KEYS):
        label = f"{key[-2:]} {'rate' if key in ids(name, RATE_KEYS) else 'phase'}"
        draw = ui_fields.knob_field if ui_fields.is_knob(panel, key) else ui_fields.slider
        draw(panel, k, key, rect, label=label)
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
    kind = panel._view(pid).kind
    if kind is Kind.CONTINUOUS:
        panel._slider(pid)
    elif kind is Kind.TOGGLE:
        panel._check(pid)
    elif kind is Kind.ENUM:
        panel._combo(pid, -1)
    else:
        panel._button(pid)
