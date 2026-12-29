"""An instancing node's panel: everything its copies are, in the side pane
while an `instances.<n>` is selected on the canvas (`ui_graph._node_side`,
under the name line).

Its one section, `copies` (`SECTIONS`), the instances group's preset strip
in its header: what the copies are of (the geometry wired into it), the
count and Fit, and with more than one the layout and the motion, the
motion's amplitude and phase while it moves, the spacing and a lattice's
perspective while it is a lattice; the nest; then, while anything can move,
the clock (`ui_clock`) with the rate as its speed;
then any other param the node has under a header of its own, so the panel
shows every one of the node's params.

Every value is read through the panel's client (`ui_client`) by its id,
never off the deck's registry or render state. On the kit (`ui_fields`)
where it is there; else the stock widgets, one row per param.
"""

from __future__ import annotations

from imgui_bundle import imgui

from . import field, ui, ui_client, ui_clock, ui_fields, ui_kit
from .nodespec import INSTANCES_KEYS, INSTANCES_KIND
from .paramspec import Kind

COPIES = "copies"
OTHER = "other"          # the header over a param of the node no section names
# (title, the registry group whose preset strip heads it)
SECTIONS: tuple[tuple[str, str | None], ...] = ((COPIES, INSTANCES_KIND),)


def ids(node: str) -> dict[str, tuple[str, ...]]:
    """Instancing node `node`'s sections' param ids, by section title."""
    return {COPIES: tuple(f"{node}.{k}" for k in INSTANCES_KEYS)}


def value(panel, pid: str) -> float:
    """`pid`'s effective value: what the copies are now; 0 for an id the deck
    lacks or the mirror holds nothing of (no copies past one, no motion, a
    flat layout)."""
    c = ui_client.of(panel)
    v = c.view(pid) if c is not None else None
    got = v.value if v is not None else None
    return 0.0 if got is None else float(got)


def has(panel, pid: str) -> bool:
    """Does the deck have `pid`, as its description says?"""
    c = ui_client.of(panel)
    return c is not None and c.describe(pid) is not None


def of_line(into: str | None) -> str:
    """What the copies are of, in words: the geometry wired into the node."""
    return (f"copies of {into}" if into
            else "copies of nothing: wire a shape or a point cloud into its geometry")


def moving(panel, node: str) -> bool:
    """Do the copies have a motion?"""
    return value(panel, f"{node}.count") > 1 and bool(int(value(panel, f"{node}.motion")))


def clocked(panel, node: str) -> bool:
    """Is there anything for the clock to move: a motion, or a nest to dive?"""
    return moving(panel, node) or (value(panel, f"{node}.count") >= 1
                                   and value(panel, f"{node}.levels") > 1)


def spec(panel, node: str) -> list:
    """The copies' form, as `ui_fields.rows` takes it: their rows past the
    count only with more than one, the motion's amplitude and phase only
    while they move, a lattice's perspective only for a lattice, the nest's
    ratio and dive only with more than one level."""
    fh = ui_fields.slider_h()
    pid = lambda k: f"{node}.{k}"
    out: list[list] = [[(pid("count"), fh, 2.0), (pid("fit"), fh, 1.0)]]
    if value(panel, pid("count")) > 1:
        # a select under its label: as tall as `ui_fields.labelled` draws it
        out.append([(p, ui_fields.labelled_h(panel, p))
                    for p in (pid("layout"), pid("motion")) if has(panel, p)])
        if int(value(panel, pid("motion"))):
            out.append([(pid("amplitude"), fh), (pid("phase"), fh)])
        if int(value(panel, pid("layout"))) in field.LAYOUTS_3D:
            out.append([(pid("spacing"), fh), (pid("perspective"), fh)])
        else:
            out.append([(pid("spacing"), fh)])
    if value(panel, pid("count")) >= 1 and has(panel, pid("levels")):
        if value(panel, pid("levels")) > 1:
            out.append([(pid("levels"), fh), (pid("ratio"), fh)])
            out.append([(pid("dive"), fh), (pid("depth"), fh)])
        else:
            out.append([(pid("levels"), fh)])
    return out


def cells(form_spec) -> list[str]:
    """The param ids a form draws, in its order."""
    return [c[0] for row in form_spec for c in row if c is not None]


def draw(panel, node: str, pids, into: str | None = None, title: str = "") -> None:
    """Instancing node `node`'s section (`SECTIONS`), then any of `pids` —
    the node's param ids — that no section names, under `OTHER`, all inside
    a group titled `title` (the node's name; its params' labels drop it).
    `into`: the geometry wired into it, said under the section's head."""
    with ui_fields.group(title):
        _draw(panel, node, pids, into)


def _draw(panel, node: str, pids, into: str | None) -> None:
    kit = ui_kit.ready()
    for title, group in SECTIONS:
        if not any(has(panel, pid) for pid in ids(node)[title]):
            continue
        imgui.spacing()
        panel._section(title, group)
        imgui.push_text_wrap_pos(0.0)          # (the pane's width: long lines wrap)
        imgui.text_disabled(of_line(into))
        imgui.pop_text_wrap_pos()
        form = [[c for c in row if has(panel, c[0])] for row in spec(panel, node)]
        form = [row for row in form if row]
        if kit:
            k = ui_kit.begin(panel)
            with ui_kit.mod("uictx").chrome(k):
                ui_fields.form(panel, k, form, lambda key, r, k=k: _cell(panel, k, node, key, r))
        else:
            for pid in cells(form):
                _stock(panel, pid)
        if clocked(panel, node):
            free_speed = f"{node}.rate" if moving(panel, node) else None
            ui_clock.draw(panel, node, speed=free_speed)
    named = {pid for t in ids(node).values() for pid in t}
    rest = [pid for pid in pids if pid not in named and has(panel, pid)]
    if rest:
        imgui.spacing()
        panel._section(OTHER)
        for pid in rest:
            _stock(panel, pid)


def _cell(panel, k, node: str, key: str, rect) -> None:
    if key == f"{node}.fit":                # beside the count: on the count's slider row
        x, y, w, h = rect
        sh = ui.FIELD_ROW_H
        ui_fields.switch(panel, k, key, (x, y + h - sh - (ui.FIELD_SLIDER_H - sh) / 2, w, sh))
    elif key in (f"{node}.amplitude", f"{node}.phase", f"{node}.dive", f"{node}.depth"):
        ui_fields.knob_field(panel, k, key, rect)
    else:
        ui_fields.labelled(panel, k, key, rect)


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
