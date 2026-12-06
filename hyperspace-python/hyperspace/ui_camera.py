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

Every value is read through the registry by its id, never off the deck's
render state. On the kit (`ui_fields`) where it is there; else the stock
widgets, one row per param.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui_fields, ui_kit
from .params import Kind
from .view import orbit_pose

OTHER = "other"          # the header over a param of the node no section names
GROUP = "camera"


def ids(node: str) -> dict[str, tuple[str, ...]]:
    """Camera `node`'s sections' param ids, by section title."""
    return {"projection": (f"{node}.fov",),
            "orbit": (f"{node}.distance", f"{node}.yaw", f"{node}.pitch",
                      f"{node}.target.x", f"{node}.target.y", f"{node}.target.z")}


# (title, the registry group whose preset strip heads it)
SECTIONS: tuple[tuple[str, str | None], ...] = (("projection", GROUP), ("orbit", None))


def value(panel, pid: str) -> float:
    """`pid`'s effective value: what the camera is now."""
    return float(panel.reg[pid].value)


def pose_line(panel, node: str) -> str:
    """Where the orbit puts camera `node` now, in world units (y up)."""
    def v(key: str) -> float:
        pid = f"{node}.{key}"
        return value(panel, pid) if pid in panel.reg else 0.0
    at = orbit_pose(v("distance"), v("yaw"), v("pitch"),
                    (v("target.x"), v("target.y"), v("target.z"))).position
    return f"stands at x {at[0]:+.2f}  y {at[1]:+.2f}  z {at[2]:+.2f}, looking at its target"


def spec(node: str, title: str) -> list:
    """Section `title`'s form, as `ui_fields.rows` takes it."""
    fh = ui_fields.slider_h()
    if title == "projection":
        return [[(f"{node}.fov", fh)]]
    return [[(f"{node}.distance", fh)], [(f"{node}.yaw", fh), (f"{node}.pitch", fh)],
            [(f"{node}.target.x", fh), (f"{node}.target.y", fh)], [(f"{node}.target.z", fh)]]


def short_label(panel, pid: str) -> str:
    """`pid`'s label without the camera's name ("Camera 1 yaw" → "Yaw"): the
    pane's header already says which camera, and a cell is too narrow for it."""
    words = panel.reg[pid].label.split(" ", 2)
    return words[2].capitalize() if len(words) == 3 else panel.reg[pid].label


def _cell(panel, k, pid: str, rect) -> None:
    """One param's field under its short label; a knob where the param asks."""
    label = short_label(panel, pid)
    if ui_fields.is_knob(panel, pid):
        ui_fields.knob_field(panel, k, pid, rect, label)
    else:
        ui_fields.slider(panel, k, pid, rect, label)


def draw(panel, node: str, pids, into: tuple[str, ...] = ()) -> None:
    """Camera `node`'s sections (`SECTIONS`), then any of `pids` — the
    node's param ids — that no section names, under `OTHER`. `into`: the
    scenes it is wired into, said under the orbit's head."""
    reg = panel.reg
    kit = ui_kit.ready()
    for title, group in SECTIONS:
        want = [pid for pid in ids(node)[title] if pid in reg]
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
    rest = [pid for pid in pids if pid not in named and pid in reg]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _stock(panel, pid)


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


