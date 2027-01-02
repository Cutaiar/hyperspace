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
- **look**: brightness and 4D depth, which layers are drawn (points, lines,
  faces, one joined group) with each one's opacity under it (the faces' only
  while there are faces), the 3D switch and screen strokes;
- **morph**, folded: the morph switch, its time and its mode;
- **face pictures**, folded: what the faces show, how several pictures
  wired into them spread over them, and how they turn (hand-off: its
  settle);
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

from . import ui, ui_client, ui_clock, ui_fields, ui_kit, ui_sections
from .paramspec import HANDOFF_TURN, PAN_FLIP, PLANE_NAMES, Kind

# each section's params by their keys, under the node's id
FORM = "form"
PLANE_KEYS = tuple(f"plane.{name}" for name in PLANE_NAMES)
RATE_KEYS = tuple(f"rate.{name}" for name in PLANE_NAMES)
PHASE_KEYS = tuple(f"phase.{name}" for name in PLANE_NAMES)
TRANSFORM = ("position.x", "position.y", "position.z", "scale", "orientation.x",
             "orientation.y", "orientation.z", "reset")
CLOCK = ("clock", "division", "lfo")    # `ui_clock`'s, over the spin's controls
SPIN = (*CLOCK, "speed", *PLANE_KEYS, "rotate", "reset_w", *RATE_KEYS, *PHASE_KEYS)
LAYERS = ("points", "lines", "faces")
OPACITIES = ("points_alpha", "lines_alpha", "faces_opacity")     # the layers', in order
LOOK = ("bright", "depth4", *LAYERS, *OPACITIES, "three_d", "screen_strokes")
MORPH = ("morph", "morph_time", "morph_mode")
FACES = ("face_map", "face_inputs", "face_turn", "face_settle")
FRACTAL = tuple(f"frac_{k}" for k in ("dive", "detail", "far", "near", "additive", "top"))
# (title, the registry group whose preset strip heads it, its params' keys)
SECTIONS: tuple[tuple[str, str | None, tuple[str, ...]], ...] = (
    ("shape", "view", (FORM,)),
    ("transform", "transform", TRANSFORM),
    ("spin", "rot", SPIN),
    ("look", None, LOOK),
    ("morph", None, MORPH),
    ("face pictures", None, FACES),
    ("fractal", None, FRACTAL),
)
FOLDED = ("morph", "face pictures")      # set-up: shut until their header is clicked
FOLDS = "_shape_folds"   # the panel's attribute: a folded section's title → shut
NAMED = frozenset(k for _, _, keys in SECTIONS for k in keys)   # every key a section names
OTHER = "other"          # the header over a param of the node no section names
PLANES_CELL = "planes"   # the spin's joined plane toggles, one cell
LAYERS_CELL = "layers"   # the look's joined layer toggles, one cell
GAP_CELL = "gap"         # a cell left empty, so the cells beside it keep their column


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


def shown(panel, name: str, sh: Any = _ASK) -> tuple[str, ...]:
    """The sections drawn now, in order: the fractal's only for a fractal."""
    frac = is_fractal(panel, name, sh)
    return tuple(t for t, _, _ in SECTIONS if t != "fractal" or frac)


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
    kh, rh = ui_fields.knob_field_h(), ui.FIELD_ROW_H
    s = name
    return [[ui_fields.pad_cell(ids(s, ("position.x", "position.y")), "Position", flip=PAN_FLIP)],
            [(f"{s}.position.z", kh), (f"{s}.scale", kh)],
            [(f"{s}.orientation.x", kh), (f"{s}.orientation.y", kh)],
            [(f"{s}.orientation.z", kh), (f"{s}.reset", rh)]]


def spin_spec(name: str) -> list:
    rh = ui.FIELD_ROW_H
    kh = ui_fields.knob_field_h()
    s = name
    out = [[(PLANES_CELL, rh)], [(f"{s}.rotate", rh), (f"{s}.reset_w", rh)], [None]]
    for got in (ids(s, RATE_KEYS), ids(s, PHASE_KEYS)):
        out += [[(got[i], kh), (got[i + 1], kh)] for i in range(0, len(got), 2)]
    return out


def look_spec(panel, name: str) -> list:
    """The look's form: each layer's opacity in its layer's column, the
    faces' only while there are faces."""
    kh, uh, rh = ui_fields.knob_field_h(), ui_fields.knob_upright_h(), ui.FIELD_ROW_H
    s = name
    faces = f"{s}.faces_opacity" if value(panel, f"{s}.faces") else GAP_CELL
    return [[(f"{s}.bright", kh), (f"{s}.depth4", kh)],
            [(LAYERS_CELL, rh)],
            [(f"{s}.points_alpha", uh), (f"{s}.lines_alpha", uh), (faces, uh)],
            [(f"{s}.three_d", rh)],
            [(f"{s}.screen_strokes", rh)]]


def morph_spec(panel, name: str) -> list:
    s = name
    return [[(f"{s}.morph", ui.FIELD_ROW_H), (f"{s}.morph_time", ui_fields.knob_field_h())],
            [(f"{s}.morph_mode", ui_fields.labelled_h(panel, f"{s}.morph_mode"))]]


def faces_spec(panel, name: str) -> list:
    """The face pictures' form: the settle only under hand-off."""
    s = name
    out = [[(f"{s}.{key}", ui_fields.labelled_h(panel, f"{s}.{key}"))]
           for key in ("face_map", "face_inputs", "face_turn")]
    if value(panel, f"{s}.face_turn") == HANDOFF_TURN:
        out.append([(f"{s}.face_settle", ui_fields.knob_field_h())])
    return out


def fractal_spec(name: str) -> list:
    kh, rh = ui_fields.knob_field_h(), ui.FIELD_ROW_H
    s = name
    return [[(f"{s}.frac_dive", kh)], [(f"{s}.frac_detail", kh)],
            [(f"{s}.frac_far", kh), (f"{s}.frac_near", kh)],
            [(f"{s}.frac_additive", rh), (f"{s}.frac_top", rh)]]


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
    folds = panel.__dict__.setdefault(FOLDS, {})
    for title, group, _keys in SECTIONS:
        if title not in drawn:
            continue
        if kit and title in FOLDED:
            shut = folds.get(title, True)
            if ui_sections.head(name, {"title": title, "note": "", "risk": ""}, shut):
                folds[title] = shut = not shut
            if shut:
                continue
        else:
            imgui.spacing()
            panel._section(title, group)
        if title == "shape":
            hero(panel, name, sh)
            panel._shape_combo(f"{name}.{FORM}")
            continue
        if title == "spin":
            ui_clock.draw(panel, name, speed=f"{name}.speed")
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
            "look": lambda n: look_spec(panel, n), "morph": lambda n: morph_spec(panel, n),
            "face pictures": lambda n: faces_spec(panel, n)}[title](name)


def cells(name: str, form_spec) -> list[str]:
    """The param ids a form draws, in its order: the plane cell its six, the
    layer cell its three, an empty cell none."""
    out: list[str] = []
    for row in form_spec:
        for c in row:
            if c is None:
                continue
            if isinstance(c[0], ui_fields.PadCell):
                out += list(c[0].pids)
            elif c[0] != GAP_CELL:
                out += list(ids(name, {PLANES_CELL: PLANE_KEYS, LAYERS_CELL: LAYERS}.get(c[0], ())))\
                    or [c[0]]
    return out


def _cell(panel, name: str, k, key: str, rect, sh: Any = _ASK) -> None:
    if key == PLANES_CELL:
        held = held_w(panel, name, sh)
        planes = ids(name, PLANE_KEYS)
        inert = {pid for pid, plane in zip(planes, PLANE_NAMES) if held and plane.endswith("W")}
        ui_fields.toggles(panel, k, list(planes), list(PLANE_NAMES), rect, inert=inert)
    elif key == LAYERS_CELL:
        ui_fields.toggles(panel, k, list(ids(name, LAYERS)), [n.capitalize() for n in LAYERS], rect)
    elif key in ids(name, OPACITIES):
        # each under its layer's name, which its readout then leaves out
        draw = ui_fields.knob_upright if ui_fields.is_knob(panel, key) else ui_fields.slider
        draw(panel, k, key, rect, label=LAYERS[ids(name, OPACITIES).index(key)])
    elif key == f"{name}.morph_time":
        draw = ui_fields.knob_field if ui_fields.is_knob(panel, key) else ui_fields.slider
        draw(panel, k, key, rect, label="time")
    elif key == GAP_CELL:
        pass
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
