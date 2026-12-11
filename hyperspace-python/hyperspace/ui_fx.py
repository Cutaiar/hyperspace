"""An effect's strip: the selection view of an effect node on GRAPH.

`strip` draws one effect instance's controls — its own four (on, mix,
speed, blend) and a row per annotated uniform, with the file's parse or
compile error under its title. `ui_graph`'s side pane draws it for a
selected effect node; there is no page listing every effect, and no
bypass or mix over all of them: each effect runs at its own settings.

Where an effect's paths end (`groups`) names its title's note: **Run**
(in wire order), **→ faces**, **→ pattern media**, **→
output N**, **→ <effect> aux**, then **fed by nothing** (nothing wired
into its input, so the builder never builds it — `graph.hungry`; a
generator, `graph.runs_unfed`, is never there) and **reaches nothing**.
An effect behind a switch ends where the switch's destination does; one
that ends in two places is in each group.

An effect that is not running for a cause its strip does not show says why
(`why_idle`, `IDLE`): an amber notice over its rows — on the faces with
Faces off — with a chip that mends it ("faces on"). The other causes have
no notice, being on the strip already: its own switch and mix are its
first row, and its title says where it ends ("reaches nothing", "fed by
nothing"). The rows stay live, and are dimmed while a switch holds the
effect dark (it is off, or Faces is off). An effect that is only unwired
or mixed to 0 keeps its rows at full strength: that is how it is set up
before it is wired or faded in.

A function over the Panel, like ui_lfo: no state of its own, and a
save of this file lands live (hotreload.MODULES). The effects are whatever
the loaded graph holds of the files in shaders/fx/, so the strip draws from
the graph and the live FxState rather than a fixed id list.
"""

from __future__ import annotations

from collections.abc import Callable

from imgui_bundle import imgui

from . import ui, ui_fields, ui_kit, ui_palette
from .fx import pad_of
from .graph import (
    _PICTURE_PORTS,
    FED_BY_NOTHING,
    FIELD_PORT,
    effect_of,
    hungry,
    is_knob_port,
    run_back,
    slot_name,
    wire_node_kind,
)
from .view import PATTERN_KIND, SHAPE_KIND, ShapeState

# the groups `groups` makes, as their headers say them
RUN = "Run"
FACES = "→ faces"
PATTERN = "→ pattern media"
UNREACHED = "reaches nothing"
UNFED = FED_BY_NOTHING      # nothing wired into its input, so never built (`graph.hungry`)
# a picture port's sink → the group it ends in (an output, an aux: by name;
# any shape's faces and any pattern's media by their port, `_end_of`)
_ENDS = {"fx.image": RUN, "output.all.image": RUN}     # (a wired frame's run's end)
_PORT_ENDS = {(SHAPE_KIND, "faces"): FACES, (PATTERN_KIND, "media"): PATTERN}
IDLE_ALPHA = 0.45   # how much of an idle strip's rows shows through the veil
# the idle notice's plate: its padding, and how much of the amber its ground and edge take
NOTICE_PAD = imgui.ImVec2(10.0, 7.0)
NOTICE_FILL = 0.10
NOTICE_EDGE = 0.38
CAUTION_ICON = "triangle_alert"     # Lucide's name (hyperspace/dkit/icons.py)
# idle by its wires or a mix at 0 alone: no veil
UNVEILED = frozenset({UNREACHED, UNFED, "mix 0"})
# why_idle's reasons whose cause is not on the strip → the notice's line,
# then the chip beside it, the param the chip sets and the chip's hover
# (None: a fader mends it, not a click)
IDLE = {
    "faces off": ("it ends on the faces, and Faces is off", "faces on", "shape.1.faces",
                  "Switch the faces on (the Faces check on the shape's node)."),
}


def groups(spec, overlays: frozenset[str] = frozenset()) -> list[tuple[str, list[str]]]:
    """The effect instances of graph `spec` (a `graph.GraphSpec`; None for
    none) grouped by where their path ends, in this order: `Run` (the
    effects wired one after another into All outputs' picture, seen
    through the hands overlay groups' composites `overlays`:
    `graph.run_back`), `→ faces`, `→ pattern media`, `→ output <n>` by n,
    `→ <effect> aux` by effect, any other end, `fed by nothing`
    (`graph.hungry`: wired onward with nothing into its input, so never
    built, wherever its path leads — said so rather than as if it ran) and
    `reaches nothing` last. A path is followed through effects' `image`
    inputs and through switches (to their destination, whatever their
    pick: what is wired counts); an effect ending in two places is in each
    group; within a group the effects are in path order, the head first.
    Empty groups are left out. Pure: it reads the spec alone; a slot groups
    with its wires."""
    if spec is None:
        return []

    def kind_of(name: str) -> str | None:
        return wire_node_kind(name)
    # (the picture ports `graph.reaches` follows, and the field ports: a field
    # into Displace's `field`, or into a knob, reaches what that effect reaches.
    # A value port carries none)
    wires = [w for w in spec.all_wires()
             if w.port in _PICTURE_PORTS or w.port == FIELD_PORT
             or is_knob_port(w.node, kind_of(w.node), w.port)]
    names = {e.name for e in spec.effects}
    for w in wires:
        names.update(effect_of(n) for n in (w.src, w.node) if kind_of(n) == "slot")
    # (an effect's pictures are its slots: its paths start at each of them)
    slots_of: dict[str, set[str]] = {n: {slot_name(n, 1)} for n in names}
    for e in spec.effects:
        slots_of.setdefault(e.name, set()).update(x.name for x in e.slot_list())
    for w in wires:
        for n in (w.src, w.node):
            if kind_of(n) == "slot":
                slots_of.setdefault(effect_of(n), set()).add(n)
    out_of: dict[str, list] = {}
    for w in wires:
        out_of.setdefault(w.src, []).append(w)
    run = [effect_of(x) for x in run_back(spec, "output.all.image", overlays)]
    ends: dict[str, dict[str, int]] = {}      # effect → its ends → its distance from each

    def follow(node: str, seen: frozenset[str]) -> dict[str, int]:
        got: dict[str, int] = {}
        for w in out_of.get(node, ()):
            kind, port = kind_of(w.node), w.port
            if w.node in seen:
                continue
            if kind == "effect":
                # (a field into a knob reaches where every slot of that effect goes)
                for slot in sorted(slots_of.get(w.node, ())):
                    if slot in seen:
                        continue
                    for end, d in follow(slot, seen | {slot}).items():
                        got[end] = min(got.get(end, d + 1), d + 1)
                continue
            if kind in ("switch", "composite", "slot") and port != "aux":
                for end, d in follow(w.node, seen | {w.node}).items():
                    got[end] = min(got.get(end, d + 1), d + 1)
                continue
            end = _end_of(w.dst, kind, w.node, port)
            got[end] = min(got.get(end, 1), 1)
        return got

    for name in names:
        got: dict[str, int] = {}
        for slot in sorted(slots_of[name]):
            for end, d in follow(slot, frozenset({slot})).items():
                got[end] = min(got.get(end, d), d)
        ends[name] = got
    by: dict[str, list[str]] = {}
    unfed = {effect_of(x) for x in hungry(spec)}    # never built, wherever its path leads
    for name in sorted(names):
        for end in ({UNFED: 0} if name in unfed else ends[name] or {UNREACHED: 0}):
            by.setdefault(end, []).append(name)
    for end, members in by.items():
        if end == RUN:
            members.sort(key=lambda n: (run.index(n) if n in run else len(run), n))
        else:                                  # the head first: the farthest from the sink
            members.sort(key=lambda n: (-ends[n].get(end, 0), n))
    return [(end, by[end]) for end in sorted(by, key=_group_key)]


def _end_of(dst: str, kind: str | None, node: str, port: str) -> str:
    """The group a wire into `dst` ends a path in."""
    if dst in _ENDS:
        return _ENDS[dst]
    got = _PORT_ENDS.get((kind, port)) if kind is not None else None
    if got is not None:
        return got
    if kind == "output":
        return f"→ output {node.partition('.')[2]}"
    if port == "aux":
        return f"→ {effect_of(node)} aux"
    return f"→ {node}"


def _group_key(end: str) -> tuple:
    fixed = {RUN: 0, FACES: 1, PATTERN: 2}
    if end in fixed:
        return (fixed[end], 0, "")
    if end == UNREACHED:
        return (9, 0, "")
    if end == UNFED:
        return (8, 0, "")
    if end.startswith("→ output "):
        n = end[len("→ output "):]
        return (4, int(n) if n.isdecimal() else 0, n)
    if end.endswith(" aux"):
        return (5, 0, end)
    return (6, 0, end)


def _spec(panel):
    """The loaded patch's graph spec (`Panel.graph_now`), or None: a
    stand-in Panel, no loadable patches, no graph."""
    now = getattr(panel, "graph_now", None)
    try:
        return now()[1] if now is not None else None
    except (AttributeError, TypeError):     # a stand-in renderer or library: no graph
        return None


def _where(panel, name: str) -> list[str]:
    """The groups effect `name` is listed in on the loaded graph."""
    spec = _spec(panel)
    seen = getattr(panel, "overlays_now", None)
    return [title for title, names in groups(spec, seen() if seen is not None else frozenset())
            if name in names]


def strip(panel, sel: str) -> None:
    """One effect's strip — its title (its file and where its paths end in
    the hover), its tip, why it is idle, on and mix, speed and blend, then
    its own params: GRAPH's side pane for a selected effect node."""
    r = panel.reg
    chain = getattr(panel.renderer, "fx", None)
    fx = _state(panel)
    if fx is None or sel not in fx.specs:
        imgui.text_disabled(f"no effect {sel}" if fx is not None else "no renderer")
        return
    spec = fx.specs[sel]
    pre = sel
    where = _where(panel, sel)
    _strip_header(panel, fx, sel, " · ".join(where) if where else None)
    if spec.tip:
        imgui.push_style_color(imgui.Col_.text, ui.FAINT)
        imgui.text_wrapped(spec.tip)
        imgui.pop_style_color()
    err = _error(chain, fx, sel)
    if err:
        imgui.text_colored(ui.WARN, err)
    # an effect idle for a cause that is not on its strip says why (`IDLE`).
    # Its rows are dimmed but live while a switch holds it dark — set it up
    # dark, then switch it on — and not while it is only unwired or mixed
    # to 0 (`UNVEILED`).
    # "faces off" and "reaches nothing" read its paths
    shapes = [st for st in getattr(panel.view, "nodes", {}).values()
              if isinstance(st, ShapeState)]
    faces_on = (not shapes or any(st.faces for st in shapes) or not where
                or where != [FACES])
    idle = why_idle(fx, sel, faces_on, reached=where != [UNREACHED] if where else True,
                    fed=where != [UNFED] if where else True)
    if idle in IDLE:
        _idle_line(panel, sel, idle)
    panel._check(f"{pre}.on")
    imgui.same_line()
    panel._slider(f"{pre}.mix")
    veiled = idle is not None and idle not in UNVEILED
    if veiled:
        _dim(imgui.get_item_rect_min(), imgui.get_item_rect_max())
    top = imgui.get_cursor_screen_pos()
    right = top.x + imgui.get_content_region_avail().x
    rects = {f"{pre}.mix": (imgui.get_item_rect_min(), imgui.get_item_rect_max())}

    def drawn(pid: str) -> None:        # the control just drawn, for _relearn_frame
        rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    panel._row(f"{pre}.speed", label="speed")
    drawn(f"{pre}.speed")
    panel._label_cell("blend")
    panel._tip(r[f"{pre}.blend"])
    sp = imgui.get_style().item_spacing.x
    # no order slider — an effect's place is its wires (GRAPH)
    panel._combo(f"{pre}.blend")
    drawn(f"{pre}.blend")
    mode = fx.values[sel].get("mode", 0)
    labels = {p.key: p.label.lower() for p in spec.params}
    choices = {p.key for p in spec.params if p.choices}
    pads = ui_kit.ready()                   # no kit, no pads — its sliders, packed
    shown = pad_rows(spec, sel, [p.key for p in spec.params if f"{pre}.{p.key}" in r], mode, pads)
    if pads:
        shown = knob_runs(shown, lambda k: ui_fields.is_knob(panel, f"{pre}.{k}"))
    for label, keys in shown:
        if label == KNOBS:                  # knob params, side by side
            rects.update(knob_rows(panel, pre, keys, labels))
            continue
        pad = pad_of(spec, keys[0]) if pads else None
        if pad is not None and tuple(keys) == pad.keys:   # the square and its knobs
            for pid, rr in ui_fields.inline_pad(panel, [f"{pre}.{k}" for k in keys],
                                                pad.label).items():
                rects[pid] = rr
            continue
        if len(keys) == 1 and keys[0] in choices:
            # a discrete choice (`@param choice`): a picker
            panel._label_cell(labels[keys[0]])
            panel._ctx_label(r[f"{pre}.{keys[0]}"])   # its label opens the menu, as a row's
            panel._combo(f"{pre}.{keys[0]}")
            drawn(f"{pre}.{keys[0]}")
            line = compress_line(fx.values[sel]) if _is_palette(sel) and not mode else None
            if line is not None:
                imgui.push_style_color(imgui.Col_.text, ui.FAINT)
                imgui.text(line)
                imgui.pop_style_color()
            if _is_palette(sel) and keys[0] == "mode" and pads:
                got = ui_palette.body(panel, sel, mode)
                if got is not None:         # a colour view drew the mode's rows
                    rects.update(got)
                    break
            continue
        if len(keys) == 1:
            panel._row(f"{pre}.{keys[0]}", label=labels[keys[0]])
            drawn(f"{pre}.{keys[0]}")
            continue
        panel._label_cell(label)
        pair = keys[0].endswith("_from")
        turn = pair and keys[-1].endswith("_turn")      # the slice's turn, small, at the end
        ends = 2 if pair else len(keys)
        gap = imgui.calc_text_size(ARROW).x + 2 * sp if pair else sp
        room = imgui.get_content_region_avail().x - (TURN_W + sp if turn else 0.0)
        w = (room - gap * (ends - 1)) / ends
        for i, k in enumerate(keys):
            if i and pair and i < 2:
                # a slice's two ends: from → to
                imgui.same_line()
                imgui.text_disabled(ARROW)
                imgui.same_line()
            elif i:
                imgui.same_line()
            panel._slider(f"{pre}.{k}", TURN_W if turn and i == 2 else w)
            drawn(f"{pre}.{k}")
        if pair and _is_palette(sel) and keys[0] == "hue_from":
            _hue_bar(fx.values[sel])
    if veiled:
        _dim(top, imgui.ImVec2(right, imgui.get_cursor_screen_pos().y))
        _relearn_frame(panel, rects)


# an effect with many params would scroll the page, so the rows
# are packed by a convention in the uniform names: consecutive params that
# share a stem and end _lo/_hi, or _hue/_sat/_val, share one row (sat_lo +
# sat_hi -> "sat"; a1_hue + a1_sat + a1_val -> "a1"). Every param is still
# declared and routable; this only decides what the strip draws
# and _from/_to — a slice's two ends, drawn `from → to`
# (and a slice's `_turn` after them on the same row)
ROW_SUFFIXES = (("_lo", "_hi"), ("_from", "_to", "_turn"), ("_from", "_to"),
                ("_hue", "_sat", "_val"))
ARROW = "→"
KNOBS = "\0knobs"      # the label of a merged run of knob params (`knob_runs`)
KNOB_WORDS_MIN = 36.0   # px: the least room a knob field leaves its words ("360°", a short label)
TURN_W = 64         # px: the hue row's turn slider, after from → to
# and the palette shows one mode's rows at a time: effect -> mode -> key prefixes hidden
HIDDEN_BY_MODE = {
    "palette": {0: ("anchors", "a1_", "a2_", "a3_", "a4_"),
                1: ("hue_", "sat_", "val_")},
}
HUE_BAR_H = 4.0     # px: the hue row's bar of the slice's colours, under its sliders
HUE_BAR_STEPS = 32  # the bar's segments


def _is_palette(name: str) -> bool:
    return name.partition(".")[0] == "palette"


def compress_line(v: dict) -> str:
    """The palette's compress mode as a line of text:
    `compress into: hue 170° → 230° · sat 0.00 → 1.00 · val 0.00 → 1.00`."""
    turn = float(v.get("hue_turn", 0.0))
    return (f"compress into: hue {v.get('hue_from', 0.0):.0f}° → {v.get('hue_to', 360.0):.0f}°"
            + (f" turned {turn:.0f}°" if turn else "")
            + f" · sat {v.get('sat_from', 0.0):.2f} → {v.get('sat_to', 1.0):.2f}"
            f" · val {v.get('val_from', 0.0):.2f} → {v.get('val_to', 1.0):.2f}")


def slice_arc(hue_from: float, hue_to: float) -> float:
    """The hue slice's arc, degrees, as palette.glsl reads it: from up the
    wheel to to, through 360 when to < from."""
    return hue_to - hue_from if hue_to >= hue_from else hue_to + 360.0 - hue_from


def _hue_bar(v: dict) -> None:
    """A thin bar under the hue row: the colours of the slice, from → to."""
    import colorsys
    lo = float(v.get("hue_from", 0.0))
    arc = slice_arc(lo, float(v.get("hue_to", 360.0)))
    lo += float(v.get("hue_turn", 0.0))       # the slice as turned
    pos = imgui.get_cursor_screen_pos()
    x0 = pos.x + ui.LABEL_W
    width = max(imgui.get_content_region_avail().x - ui.LABEL_W, 1.0)
    dl = imgui.get_window_draw_list()
    seg = width / HUE_BAR_STEPS
    for i in range(HUE_BAR_STEPS):
        h = ((lo + arc * (i + 0.5) / HUE_BAR_STEPS) % 360.0) / 360.0
        r, g, b = colorsys.hsv_to_rgb(h, 1.0, 1.0)
        dl.add_rect_filled(imgui.ImVec2(x0 + i * seg, pos.y),
                           imgui.ImVec2(x0 + (i + 1) * seg, pos.y + HUE_BAR_H),
                           imgui.get_color_u32(imgui.ImVec4(r, g, b, 1.0)))
    imgui.dummy(imgui.ImVec2(1.0, HUE_BAR_H))


def pad_rows(spec, name: str, keys: list[str], mode: int = 0, pads: bool = True
             ) -> list[tuple[str, list[str]]]:
    """`strip_rows` with the pads resolved first: a `@pair` or
    `@volume` whose keys are all shown is one row of its keys, at its first
    key's place, and only the keys between pads are packed — so a pad over
    two keys `strip_rows` would pack together (`sat_lo`, `sat_hi`) is still
    a pad. Without `pads` (no kit) it is `strip_rows` exactly."""
    if not pads:
        return strip_rows(name, keys, mode)
    hide = HIDDEN_BY_MODE.get(name.partition(".")[0], {}).get(1 if mode else 0, ())
    keys = [k for k in keys if not k.startswith(hide)]
    shown = set(keys)
    rows: list[tuple[str, list[str]]] = []
    run: list[str] = []
    done: set[str] = set()
    for k in keys:
        pad = pad_of(spec, k)
        if pad is None or not shown.issuperset(pad.keys):
            run.append(k)
            continue
        if k in done:
            continue
        rows += strip_rows(name, run, mode)
        run = []
        done.update(pad.keys)
        rows.append((pad.label.lower(), list(pad.keys)))
    return rows + strip_rows(name, run, mode)


def knob_runs(rows: list[tuple[str, list[str]]], is_knob: Callable[[str], bool]
              ) -> list[tuple[str, list[str]]]:
    """`rows` with each run of consecutive one-param rows whose param
    `is_knob` merged into one row labelled `KNOBS`, its keys in order. A
    row of several params (a pad, a packed group) and a one-param row that
    is not a knob end the run and pass through unchanged."""
    out: list[tuple[str, list[str]]] = []
    for label, keys in rows:
        if len(keys) == 1 and is_knob(keys[0]):
            if out and out[-1][0] == KNOBS:
                out[-1][1].append(keys[0])
            else:
                out.append((KNOBS, [keys[0]]))
        else:
            out.append((label, keys))
    return out


def knobs_per_row(width: float, gap: float, count: int) -> int:
    """How many knob fields share a row `width` wide: as many as fit, each a
    knob and `KNOB_WORDS_MIN` of words, and the run split into rows of as equal a count as
    that allows (five knobs where three fit are 3 + 2, never 3 + 1 + 1)."""
    cell = 2 * (ui.KNOB_R + ui.KNOB_MARGIN) + ui_kit.mod("tokens").SPACE[2] + KNOB_WORDS_MIN
    fit = max(1, int((width + gap) // (cell + gap)))
    rows = -(-count // fit)
    return -(-count // rows)


def knob_rows(panel, pre: str, keys: list[str], labels: dict) -> dict:
    """The knob params `keys` under prefix `pre` (``<pre>.<key>``) as knob fields, `knobs_per_row`
    to a row and every row's cells the width of the first's (a short last
    row leaves its right side empty). Their item rects, by param id."""
    k = ui_kit.begin(panel)
    h = ui_fields.knob_field_h()
    gap = ui_kit.mod("tokens").SPACE[3]
    per = knobs_per_row(imgui.get_content_region_avail().x, gap, len(keys))
    form = []
    for i in range(0, len(keys), per):
        row = [(f"{pre}.{key}", h) for key in keys[i:i + per]]
        row += [(f"#{i}.{j}", h) for j in range(per - len(row))]
        form.append(row)
    rects: dict = {}

    def cell(pid: str, rect) -> None:
        if pid.startswith("#"):
            return
        ui_fields.knob_field(panel, k, pid, rect, label=labels[pid[len(pre) + 1:]])
        rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())

    with ui_kit.mod("uictx").chrome(k):
        ui_fields.form(panel, k, form, cell, gap_x=gap, gap_y=gap)
    return rects


def strip_rows(name: str, keys: list[str], mode: int = 0) -> list[tuple[str, list[str]]]:
    """The open strip's param rows: (label, [param keys on the row])."""
    # an instance (`palette.2`) hides as its file does
    hide = HIDDEN_BY_MODE.get(name.partition(".")[0], {}).get(1 if mode else 0, ())
    keys = [k for k in keys if not k.startswith(hide)]
    rows: list[tuple[str, list[str]]] = []
    i = 0
    while i < len(keys):
        for group in ROW_SUFFIXES:
            stem = keys[i][: -len(group[0])] if keys[i].endswith(group[0]) else None
            if stem is not None and keys[i:i + len(group)] == [stem + g for g in group]:
                rows.append((stem.replace("_", " "), keys[i:i + len(group)]))
                i += len(group)
                break
        else:
            rows.append((keys[i].replace("_", " "), [keys[i]]))
            i += 1
    return rows


def _strip_header(panel, fx, name: str, place: str | None = None) -> None:
    """The open strip's title; its note the file name and where the
    effect's paths end (`place`, `groups`). Where an effect runs is
    its wires, edited on GRAPH."""
    spec = fx.specs[name]
    note = f"{spec.name}.glsl" + (f" · {place}" if place else "")
    panel._section(spec.label.lower(), note=note)


def _chip_baseline() -> None:
    """Put the next text on the baseline of a chip beside it: a chip is a
    frame with CHIP_PAD."""
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ui.CHIP_PAD)
    imgui.align_text_to_frame_padding()
    imgui.pop_style_var()


def why_idle(fx, name: str, faces_on: bool = True, reached: bool = True,
             fed: bool = True) -> str | None:
    """Why `name` is not running, first reason only; None while it runs.
    "off" | "fed by nothing" | "reaches nothing" | "faces off" | "mix 0" (`fed` False: nothing is wired into its input).

    With the two flags left True it is None exactly when `FxState.live`
    says the effect draws. Where it is wired is the caller's to
    say — `reached` False for an effect whose paths reach nothing (it never
    runs), `faces_on` False for one that ends only on the faces while
    `shape.1.faces` is off (the faces draw nothing)."""
    v = fx.values[name]
    if not v["on"]:
        return "off"
    if not fed:
        return UNFED
    if not reached:
        return UNREACHED
    if not faces_on:
        return "faces off"
    if v["mix"] <= 0.0:
        return "mix 0"
    return None


def _idle_line(panel, name: str, reason: str) -> None:
    """The open strip's notice saying why its effect is not running, for a
    reason in `IDLE`: an amber plate the pane's width, Lucide's caution
    triangle, the reason (wrapped where the pane is narrow) and, for one a
    click mends, the chip that mends it at the right end. The chip writes a base through
    Param.set, as the checks do."""
    text, chip, pid, tip = IDLE[reason]
    start = imgui.get_cursor_screen_pos()
    width = imgui.get_content_region_avail().x
    line = imgui.get_text_line_height()
    chip_w = ui.chip_w(chip) if chip else 0.0
    gap = imgui.get_style().item_spacing.x
    dl = imgui.get_window_draw_list()
    dl.channels_split(2)                # the plate is sized by what it holds: drawn after, under
    dl.channels_set_current(1)
    imgui.set_cursor_screen_pos(imgui.ImVec2(start.x + NOTICE_PAD.x + line + gap,
                                             start.y + NOTICE_PAD.y))
    imgui.begin_group()
    text_y = imgui.get_cursor_screen_pos().y
    if chip:
        _chip_baseline()
        text_y += ui.CHIP_PAD.y
    room = start.x + width - NOTICE_PAD.x - (chip_w + gap if chip else 0.0)
    imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + room - imgui.get_cursor_screen_pos().x)
    imgui.text_colored(ui.CAUTION, text)
    imgui.pop_text_wrap_pos()
    if chip:
        p = panel.reg[pid.format(name=name)]
        imgui.same_line()
        imgui.set_cursor_screen_pos(imgui.ImVec2(start.x + width - NOTICE_PAD.x - chip_w,
                                                 start.y + NOTICE_PAD.y))
        if ui.chip(f"{chip}##idle.{p.id}"):
            p.set(True)
        # the line reads what runs (the effective value), the chip writes the
        # base: while a source holds the switch off the hover names it
        panel._tip(p, lambda: f"{tip}\n{panel._mod_line(p)}" if p.modulated else tip)
    imgui.end_group()
    end = imgui.ImVec2(start.x + width, imgui.get_item_rect_max().y + NOTICE_PAD.y)
    dl.channels_set_current(0)
    c = ui.CAUTION
    dl.add_rect_filled(start, end, ui.u32(imgui.ImVec4(c.x, c.y, c.z, NOTICE_FILL)), ui.ROUND)
    dl.add_rect(start, end, ui.u32(imgui.ImVec4(c.x, c.y, c.z, NOTICE_EDGE)), ui.ROUND)
    _caution_mark(dl, imgui.ImVec2(start.x + NOTICE_PAD.x, text_y), line)
    dl.channels_merge()
    imgui.set_cursor_screen_pos(imgui.ImVec2(start.x, end.y))
    imgui.dummy(imgui.ImVec2(width, 0.0))


def _caution_mark(dl, at: imgui.ImVec2, size: float) -> None:
    """Lucide's `triangle_alert`, stroked in the caution amber, `size` square
    at `at`. Off the kit there is no icon to draw: its room is left empty."""
    if ui_kit.ready():
        c = ui.CAUTION
        ui_kit.mod("draw").icon(dl, CAUTION_ICON, at.x, at.y, size, (c.x, c.y, c.z, c.w))


def _relearn_frame(panel, rects: dict) -> None:
    """The learn frame of an armed row, drawn again over the veil: the cue
    that a row is waiting for a control must not be dimmed with it."""
    pid = panel.learn.learning if panel.learn is not None else None
    if pid in rects:
        r0, r1 = rects[pid]
        imgui.get_window_draw_list().add_rect(
            imgui.ImVec2(r0.x - 2, r0.y - 2), imgui.ImVec2(r1.x + 2, r1.y + 2),
            ui.u32(ui.RED), ui.ROUND + 2, 2.0)


def _dim(lo: imgui.ImVec2, hi: imgui.ImVec2) -> None:
    """Dim what is already drawn in the rect: a veil of the window's ground
    over it. The controls under it stay live (they are not disabled), and
    their menus, tooltips and combo lists — windows of their own — stay at full strength, which a pushed style alpha would not leave them."""
    c = imgui.get_style_color_vec4(imgui.Col_.window_bg)
    imgui.get_window_draw_list().add_rect_filled(
        lo, hi, ui.u32(imgui.ImVec4(c.x, c.y, c.z, 1.0 - IDLE_ALPHA)))


def _state(panel):
    """The live FxState — the renderer's; None headless."""
    chain = getattr(panel.renderer, "fx", None)
    return None if chain is None else chain.state


def _error(chain, fx, name: str) -> str:
    if chain is not None:
        return chain.error(name)
    return fx.errors.get(name, "")
