"""A camera node's panel: everything the camera is, in the side pane while a
`camera.<n>` is selected on the canvas (`ui_graph._node_side`, under the
name line).

Its sections, top to bottom (`SECTIONS`):

- **projection**: its field of view; the camera group's preset strip in
  the header;
- **orbit**: the strategy that places it — how far from its target it
  stands, its yaw and pitch about the target, and the target; above them,
  where the orbit puts it (`pose_line`: its position in the world and the
  scenes it is wired into);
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

from . import ui_fields, ui_kit
from .paramspec import Kind

OTHER = "other"          # the header over a param of the node no section names
GROUP = "camera"


def ids(node: str) -> dict[str, tuple[str, ...]]:
    """Camera `node`'s sections' param ids, by section title."""
    return {"projection": (f"{node}.fov",),
            "orbit": (f"{node}.distance", f"{node}.yaw", f"{node}.pitch",
                      f"{node}.target.x", f"{node}.target.y", f"{node}.target.z")}


# (title, the registry group whose preset strip heads it)
SECTIONS: tuple[tuple[str, str | None], ...] = (("projection", GROUP), ("orbit", None))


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


def spec(node: str, title: str) -> list:
    """Section `title`'s form, as `ui_fields.rows` takes it."""
    fh = ui_fields.slider_h()
    if title == "projection":
        return [[(f"{node}.fov", fh)]]
    return [[(f"{node}.distance", fh)], [(f"{node}.yaw", fh), (f"{node}.pitch", fh)],
            [ui_fields.pad_cell([f"{node}.target.{a}" for a in "xyz"], "Target")]]


def _cell(panel, k, pid: str, rect) -> None:
    """One param's field; a knob where the param asks."""
    if ui_fields.is_knob(panel, pid):
        ui_fields.knob_field(panel, k, pid, rect)
    else:
        ui_fields.slider(panel, k, pid, rect)


def draw(panel, node: str, pids, into: tuple[str, ...] = (), title: str = "") -> None:
    """Camera `node`'s sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`, all inside a
    group titled `title` (the node's name; its params' labels drop it).
    `into`: the scenes it is wired into, said under the orbit's head."""
    with ui_fields.group(title):
        _draw(panel, node, pids, into)


def _draw(panel, node: str, pids, into: tuple[str, ...]) -> None:
    kit = ui_kit.ready()
    for title, group in SECTIONS:
        want = [pid for pid in ids(node)[title] if has(panel, pid)]
        if not want:
            continue
        imgui.spacing()
        panel._section(title, group)
        if title == "orbit":
            imgui.push_text_wrap_pos(0.0)          # (the pane's width: long lines wrap)
            imgui.text_disabled(pose_line(panel, node))
            imgui.text_disabled("seen through by " + ", ".join(into) if into
                                else "wired into no scene: wire it into a scene's camera")
            imgui.pop_text_wrap_pos()
        if kit:
            k = ui_kit.begin(panel)
            with ui_kit.mod("uictx").chrome(k):
                ui_fields.form(panel, k, spec(node, title),
                               lambda key, r, k=k: _cell(panel, k, key, r))
        else:
            for pid in want:
                _stock(panel, pid)
    named = {pid for t in ids(node).values() for pid in t}
    rest = [pid for pid in pids if pid not in named and has(panel, pid)]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _stock(panel, pid)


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


