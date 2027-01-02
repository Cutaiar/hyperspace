"""A camera node's panel: everything the camera is, in the side pane while a
`camera.<n>` is selected on the canvas (`ui_graph._node_side`, under the
name line).

Its sections, top to bottom (`SECTIONS`), what is played live first:

- **view**: the orbit's yaw and pitch about the target, its distance from
  it and the field of view, as knobs two to a row; the camera group's preset
  strip in the header; under them, where the orbit puts the camera
  (`pose_line`) and the scenes it is wired into;
- **flight**: the fly switch, then the **controls** it reads — the stick's
  roll, pitch and yaw, the throttle and brake, and the two assists as
  switches — folded until the camera flies;
- **aim**: the target, the point the orbit looks at, as one XYZ volume;
  folded;
- any other param the node has under a header of its own, so the panel
  shows every one of the node's params.

Every value is read through the panel's client (`ui_client`) by its id,
never off the deck's render state; where the orbit puts the camera is worked
out here from those values (`orbit_position`). On the kit (`ui_fields`) where
it is there; else the stock widgets, one row per param.
"""

from __future__ import annotations

import math

from imgui_bundle import imgui

from . import ui, ui_fields, ui_kit, ui_sections
from .paramspec import Kind

OTHER = "other"          # the header over a param of the node no section names
GROUP = "camera"
FOLDS = "_camera_folds"  # the panel's attribute: (node, header) → folded

# the params of each section, by key (`<node>.<key>`)
SECTIONS: dict[str, tuple[str, ...]] = {
    "view": ("yaw", "pitch", "distance", "fov"),
    "flight": ("fly", "fly.roll", "fly.pitch", "fly.yaw", "fly.throttle", "fly.brake",
               "fly.level", "fly.recall"),
    "aim": ("target.x", "target.y", "target.z"),
}
# words for a param the panel names shorter than its label does: its header
# says the rest, and three knobs to a row have no room for it
WORDS = {"fly.roll": "Roll", "fly.pitch": "Pitch", "fly.yaw": "Yaw", "fly.throttle": "Throttle",
         "fly.brake": "Brake", "fly.level": "Level", "fly.recall": "Recall"}


def ids(node: str) -> dict[str, tuple[str, ...]]:
    """Camera `node`'s sections' param ids, by section title."""
    return {title: tuple(f"{node}.{key}" for key in keys) for title, keys in SECTIONS.items()}


def has(panel, pid: str) -> bool:
    """Does the deck hold param `pid`."""
    return panel._view_of(pid) is not None


def value(panel, pid: str) -> float | None:
    """`pid`'s effective value: what the camera is now (None: no such param)."""
    got = panel._view_of(pid)
    return None if got is None or got.value is None else float(got.value)


def orbit_position(distance: float, yaw: float, pitch: float,
                   target: tuple[float, float, float]) -> tuple[float, float, float]:
    """Where an orbit stands its camera, in world units (y up): `distance`
    from `target`, `yaw` radians round the world's y, then `pitch` radians
    up; at 0, 0 on +z of the target. The position of `view.orbit_pose`."""
    flat = distance * math.cos(pitch)
    return (target[0] + flat * math.sin(yaw), target[1] + distance * math.sin(pitch),
            target[2] + flat * math.cos(yaw))


def pose_line(panel, node: str) -> str:
    """Where the orbit puts camera `node` now, in world units (y up)."""
    def v(key: str) -> float:
        got = value(panel, f"{node}.{key}")
        return 0.0 if got is None else got
    at = orbit_position(v("distance"), v("yaw"), v("pitch"),
                        (v("target.x"), v("target.y"), v("target.z")))
    return f"stands at x {at[0]:+.2f}  y {at[1]:+.2f}  z {at[2]:+.2f}, looking at its target"


def draw(panel, node: str, pids, into: tuple[str, ...] = (), title: str = "") -> None:
    """Camera `node`'s sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`, all inside a
    group titled `title` (the node's name; its params' labels drop it).
    `into`: the scenes it is wired into, said under the view's knobs."""
    with ui_fields.group(title):
        _draw(panel, node, pids, into)


def _draw(panel, node: str, pids, into: tuple[str, ...]) -> None:
    named = {pid for t in ids(node).values() for pid in t}
    rest = [pid for pid in pids if pid not in named and has(panel, pid)]
    if not ui_kit.ready():
        for pid in [*(pid for t in ids(node).values() for pid in t if has(panel, pid)), *rest]:
            _stock(panel, pid)
        return
    flying = bool(value(panel, f"{node}.fly"))

    imgui.spacing()
    panel._section("view", GROUP)
    _form(panel, node, [["yaw", "pitch"], ["distance", "fov"]])
    imgui.push_text_wrap_pos(0.0)                  # (the pane's width: long lines wrap)
    imgui.text_disabled("flying: the orbit waits" if flying else pose_line(panel, node))
    imgui.text_disabled("seen through by " + ", ".join(into) if into
                        else "wired into no scene: wire it into a scene's camera")
    imgui.pop_text_wrap_pos()

    if has(panel, f"{node}.fly"):
        imgui.spacing()
        panel._section("flight")
        _form(panel, node, [["fly"]])
        if _open(panel, node, "controls", flying):
            _form(panel, node, [["fly.roll", "fly.pitch", "fly.yaw"],
                                ["fly.throttle", "fly.brake"],
                                ["fly.level", "fly.recall"]])

    if has(panel, f"{node}.target.x") and _open(panel, node, "aim", False):
        k = ui_kit.begin(panel)
        with ui_kit.mod("uictx").chrome(k):
            ui_fields.form(panel, k, [[ui_fields.pad_cell(ids(node)["aim"], "Target")]],
                           lambda key, r: None)

    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _stock(panel, pid)


def _open(panel, node: str, title: str, shown: bool) -> bool:
    """A folding header `title`; True while what is under it is to be drawn:
    `shown` until a click on the header folds or unfolds it."""
    folds = panel.__dict__.setdefault(FOLDS, {})
    shut = folds.get((node, title), not shown)
    if ui_sections.head(node, {"title": title, "note": "", "risk": ""}, shut):
        folds[(node, title)] = shut = not shut
    return not shut


def _form(panel, node: str, rows: list[list[str]]) -> None:
    """`rows` of keys as one form: a continuous param a knob, its words over
    it and its value under, so a label is whole two or three to a row; a
    toggle a switch."""
    spec = []
    for row in rows:
        row = [key for key in row if has(panel, f"{node}.{key}")]
        if row:
            tall = (ui_fields.knob_upright_h() if panel._view(f"{node}.{row[0]}").kind is Kind.CONTINUOUS
                    else ui.FIELD_ROW_H)
            spec.append([(key, tall) for key in row])
    k = ui_kit.begin(panel)

    def cell(key: str, rect) -> None:
        pid = f"{node}.{key}"
        if panel._view(pid).kind is Kind.TOGGLE:
            ui_fields.switch(panel, k, pid, rect, WORDS.get(key))
        else:
            ui_fields.knob_upright(panel, k, pid, rect, WORDS.get(key))

    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, spec, cell)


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


