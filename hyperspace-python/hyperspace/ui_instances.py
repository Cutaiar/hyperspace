"""An instancing node's panel: everything its copies are, in the side pane
while an `instances.<n>` is selected on the canvas (`ui_graph._node_side`,
under the name line).

Its one section, `copies` (`SECTIONS`), the instances group's preset strip
in its header: what the copies are of (the geometry wired into it), then the
controls in groups ruled apart — the field (the count and Fit, and with more
than one the layout, the spacing and, while it is a lattice, its
perspective); with more than one, the motion (and while they move its
amplitude and phase); the nest, under its name; then, while anything can
move, the clock (`ui_clock`) with the rate as its speed;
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
NEST = "Nest"            # the words over the nest's group
# knobs with their words over and under them: too long to fit beside a knob
# two to a row
UPRIGHT = ("spacing", "perspective", "amplitude", "phase")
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
    """The copies' form, as `ui_fields.rows` takes it, a ``[None]`` row
    between its groups: the field's rows past the count only with more than
    one, a lattice's perspective only for a lattice; the motion only with
    more than one, its amplitude and phase only while they move; the nest's
    ratio, dive and depth only with more than one level."""
    side, over = ui_fields.knob_field_h(), ui_fields.knob_upright_h()
    pid = lambda k: f"{node}.{k}"

    def radio(k: str) -> list:      # a radio group, the row's whole width
        p = pid(k)
        return [[(p, lambda w, p=p: ui_fields.labelled_h(panel, p, w))]] if has(panel, p) else []

    field_rows: list[list] = [[(pid("count"), side, 2.0), (pid("fit"), side, 1.0)]]
    motion_rows: list[list] = []
    nest_rows: list[list] = []
    if value(panel, pid("count")) > 1:
        field_rows += radio("layout")
        lattice = int(value(panel, pid("layout"))) in field.LAYOUTS_3D
        field_rows.append([(pid(k), over) for k in
                           (("spacing", "perspective") if lattice else ("spacing",))])
        motion_rows += radio("motion")
        if int(value(panel, pid("motion"))):
            motion_rows.append([(pid("amplitude"), over), (pid("phase"), over)])
    if value(panel, pid("count")) >= 1 and has(panel, pid("levels")):
        if value(panel, pid("levels")) > 1:
            nest_rows.append([(pid("levels"), side), (pid("ratio"), side)])
            nest_rows.append([(pid("dive"), side), (pid("depth"), side)])
        else:
            nest_rows.append([(pid("levels"), side)])
    out: list[list] = []
    for part in (field_rows, motion_rows, nest_rows):
        if part:
            out += ([[None]] if out else []) + part
    return out


def groups(form_spec) -> list[list]:
    """A form's rows, split at its ``[None]`` rows."""
    out: list[list] = [[]]
    for row in form_spec:
        if row == [None]:
            out.append([])
        else:
            out[-1].append(row)
    return [part for part in out if part]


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
        for i, part in enumerate(groups(spec(panel, node))):
            form = [[c for c in row if has(panel, c[0])] for row in part]
            form = [row for row in form if row]
            if not form:
                continue
            if i:
                imgui.separator()
            if f"{node}.levels" in cells(form):
                ui._micro(NEST, ui.DIM)
            if kit:
                k = ui_kit.begin(panel)
                with ui_kit.mod("uictx").chrome(k):
                    ui_fields.form(panel, k, form,
                                   lambda key, r, k=k: _cell(panel, k, node, key, r))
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
    if key == f"{node}.fit":                # beside the count: level with its knob
        x, y, w, h = rect
        sh = ui.FIELD_ROW_H
        ui_fields.switch(panel, k, key, (x, y + (h - sh) / 2, w, sh))
    elif key in {f"{node}.{name}" for name in UPRIGHT}:
        ui_fields.knob_upright(panel, k, key, rect)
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
