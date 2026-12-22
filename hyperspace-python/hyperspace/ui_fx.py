"""An effect's strip: the selection view of an effect node on GRAPH.

`strip` draws one effect instance's controls — the shared ones (a vertical
mix fader beside on, blend and, where the file moves with time, the clock
with its speed, tempo division or LFO) and a row per annotated uniform, with
the file's parse or compile error under its title and its description behind
the title's mark. `ui_graph`'s side pane draws it for a
selected effect node; there is no page listing every effect, and no
bypass or mix over all of them: each effect runs at its own settings.

Where an effect's paths end names its title's note, in the words of
`surface.effects.groups`: **Run** (in wire order), **→ faces**, **→ pattern
media**, **→ output N**, **→ <effect> aux**, then **fed by nothing** and
**reaches nothing**.

An effect that is not running for a cause its strip does not show says why
(`why_idle`, `IDLE`): an amber notice over its rows — on the faces with
Faces off — with a chip that mends it ("faces on"). The other causes have
no notice, being on the strip already: its own switch and mix are its
first controls, and its title says where it ends ("reaches nothing", "fed by
nothing"). The rows stay live, and are dimmed while a switch holds the
effect dark (it is off, or Faces is off). An effect that is only unwired
or mixed to 0 keeps its rows at full strength: that is how it is set up
before it is wired or faded in.

An effect whose Python half sets its strip out in sections (`fx.sections`) has them drawn
under the common rows by `ui_sections`; any other has its rows in the file's order.

A function over the Panel, like ui_lfo: no state of its own, and a
save of this file lands live (hotreload.MODULES). The effects are whatever
the loaded graph holds of the files in shaders/fx/. The strip reads them
through the panel's client alone: the node as its file declares it and
where the effects end (`PanelClient.effect`, `effect_ends`), the values it
runs at (`ParamView.value`), and it writes by the client's commands.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields, ui_kit, ui_lfo, ui_palette, ui_sections
from .modspec import CLOCK_MODES
from .paramspec import Kind
from .surface.effects import FACES, UNFED, UNREACHED

# the words on the rows a Python half adds, by key
EXTRA_WORDS = {"dive_at": "dive point", "dive_snap": "snap", "dive_next": "next"}
IDLE_ALPHA = 0.45   # how much of an idle strip's rows shows through the veil
# the idle notice's plate: its padding, and how much of the amber its ground and edge take
NOTICE_PAD = imgui.ImVec2(10.0, 7.0)
NOTICE_FILL = 0.10
NOTICE_EDGE = 0.38
FADER_W = 40.0        # px: the mix fader's column beside the shared controls
FADER_H = 128.0       # px: the least height that column has
FREE, TEMPO = CLOCK_MODES.index("free"), CLOCK_MODES.index("tempo")
NO_LFOS = "no LFOs yet"
NO_LFOS_TIP = "Add one from the canvas picker; it then appears in this list."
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


def _where(panel, name: str) -> list[str]:
    """The groups effect `name` is listed in on the loaded graph
    (`surface.effects.groups`)."""
    c = ui_client.of(panel)
    return [] if c is None else [title for title, names in c.effect_ends() if name in names]


def strip(panel, sel: str) -> None:
    """One effect's strip — its title (its file and where its paths end in
    the note, its description behind the mark), why it is idle, the controls
    every effect shares beside its mix fader (`_shared`), then its own
    params: GRAPH's side pane for a selected effect node."""
    c = ui_client.of(panel)
    spec = c.effect(sel) if c is not None else "no client"
    if c is None or isinstance(spec, str):
        imgui.text_disabled(spec if isinstance(spec, str) else "no client")
        return
    pre = sel
    where = _where(panel, sel)
    _strip_header(panel, spec, " · ".join(where) if where else None)
    err = spec["error"]
    if err:
        imgui.text_colored(ui.WARN, err)
    # an effect idle for a cause that is not on its strip says why (`IDLE`).
    # Its controls are dimmed but live while a switch holds it dark — set it
    # up dark, then switch it on — and not while it is only unwired or mixed
    # to 0 (`UNVEILED`).
    # "faces off" and "reaches nothing" read its paths
    faces_on = spec["faces"] or not where or where != [FACES]
    idle = why_idle({"on": True, "mix": 1.0, **_values(c, sel, ("on", "mix"))}, faces_on,
                    reached=where != [UNREACHED] if where else True,
                    fed=where != [UNFED] if where else True)
    if idle in IDLE:
        _idle_line(panel, sel, idle)
    veiled = idle is not None and idle not in UNVEILED
    rects: dict = {}

    def drawn(pid: str) -> None:        # the control just drawn, for _relearn_frame
        rects[pid] = (imgui.get_item_rect_min(), imgui.get_item_rect_max())
    top, right = _shared(panel, spec, pre, drawn, veiled)
    sp = imgui.get_style().item_spacing.x
    params = spec["params"]
    mode = _values(c, sel, ("mode",)).get("mode", 0)
    labels = {p["key"]: p["label"].lower() for p in params}
    choices = {p["key"] for p in params if p["choices"]}
    pads = ui_kit.ready()                   # no kit, no pads — its sliders, packed
    if pads and spec["sections"]:
        rects.update(ui_sections.draw(panel, pre, spec, {**labels, **EXTRA_WORDS}, _dim))
        if veiled:
            _dim(top, imgui.ImVec2(right, imgui.get_cursor_screen_pos().y))
            _relearn_frame(panel, rects)
        return
    shown = pad_rows(spec["pads"], sel,
                     [p["key"] for p in params if c.describe(f"{pre}.{p['key']}") is not None],
                     mode, pads)
    if pads:
        shown = knob_runs(shown, lambda k: ui_fields.is_knob(panel, f"{pre}.{k}"))
    shown = with_extras(shown, spec["extras"], spec["extras_above"])
    for label, keys in shown:
        if label == EXTRAS:
            for pid in _extras(panel, pre, keys):
                drawn(pid)
            continue
        if label == KNOBS:                  # knob params, side by side
            rects.update(knob_rows(panel, pre, keys, labels))
            continue
        pad = _pad_of(spec["pads"], keys[0]) if pads else None
        if pad is not None and keys == pad["keys"]:     # the square and its knobs
            for pid, rr in ui_fields.inline_pad(panel, [f"{pre}.{k}" for k in keys],
                                                pad["label"]).items():
                rects[pid] = rr
            continue
        if len(keys) == 1 and keys[0] in choices:
            # a discrete choice (`@param choice`): a picker
            panel._label_cell(labels[keys[0]])
            panel._ctx_label(panel._view(f"{pre}.{keys[0]}"))   # its label opens the menu, as a row's
            panel._combo(f"{pre}.{keys[0]}")
            drawn(f"{pre}.{keys[0]}")
            line = (compress_line(_values(c, sel, labels)) if _is_palette(sel) and keys[0] == "mode" and not mode
                    else None)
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
            _hue_bar(_values(c, sel, labels))
    if veiled:
        _dim(top, imgui.ImVec2(right, imgui.get_cursor_screen_pos().y))
        _relearn_frame(panel, rects)


def _shared(panel, spec: dict, pre: str, drawn: Callable[[str], None],
            veiled: bool) -> tuple[imgui.ImVec2, float]:
    """The controls every effect node has, in the column beside its mix
    fader: on, blend and, for a timed one, its clock. Returns where the
    effect's own params begin and the pane's right edge there, for the veil."""
    start = imgui.get_cursor_screen_pos()
    right = start.x + imgui.get_content_region_avail().x
    gap = imgui.get_style().item_spacing.x * 2
    imgui.indent(FADER_W + gap)
    panel._check(f"{pre}.on")
    under_on = imgui.get_cursor_screen_pos()
    _named(panel, f"{pre}.blend", "blend")
    # no order slider — an effect's place is its wires (GRAPH)
    panel._combo(f"{pre}.blend")
    drawn(f"{pre}.blend")
    if spec["timed"]:
        _clock(panel, spec, pre, drawn)
    end = imgui.get_cursor_screen_pos()
    imgui.unindent(FADER_W + gap)
    height = max(end.y - start.y - imgui.get_style().item_spacing.y, FADER_H)
    ui_fields.vfader(panel, f"{pre}.mix", "mix", start.x, start.y, FADER_W, height)
    mix = (imgui.ImVec2(start.x, start.y), imgui.ImVec2(start.x + FADER_W, start.y + height))
    imgui.set_cursor_screen_pos(imgui.ImVec2(start.x, start.y + height))
    imgui.dummy(imgui.ImVec2(1.0, 0.0))
    top = imgui.get_cursor_screen_pos()
    if veiled:
        _dim(*mix)
        _dim(under_on, imgui.ImVec2(right, top.y))
    return top, right


def _named(panel, pid: str, words: str) -> None:
    """The label cell of a shared control: its hover and menu are the param's."""
    panel._label_cell(words, width=ui.HALF_LABEL_W)
    p = panel._view(pid)
    panel._tip(p)
    panel._ctx_label(p)


def _clock(panel, spec: dict, pre: str, drawn: Callable[[str], None]) -> None:
    """A timed effect's clock: what drives it, then that driver's one control
    — the speed fader, the tempo division or the LFO."""
    mode = panel._view(f"{pre}.clock")
    _named(panel, mode.id, "clock")
    panel._combo(mode.id)
    drawn(mode.id)
    mode = int(mode.base or 0)
    if mode == FREE:
        panel._row(f"{pre}.speed", label="speed", label_w=ui.HALF_LABEL_W)
        drawn(f"{pre}.speed")
        return
    c = ui_client.of(panel)
    if mode == TEMPO:
        _named(panel, f"{pre}.division", "every")
        panel._combo(f"{pre}.division")
        drawn(f"{pre}.division")
        bpm = c.base(ui_lfo.BPM) if c is not None else None
        if bpm is not None:
            _reading(f"{bpm:.0f} bpm")
        return
    p = panel._view(f"{pre}.lfo")
    _named(panel, p.id, "follow")
    n, ids = int(p.base), spec["lfos"]
    _lfo_picker(panel, p, n, ids)
    panel._tip(p, p.tip if ids else NO_LFOS_TIP)
    panel._ctx(p)
    panel._learn_frame(p)
    drawn(p.id)
    lf = ui_lfo.reading(panel, f"lfo.{n}")
    if lf is None:
        _reading(f"no LFO {n}: held still" if ids else NO_LFOS, ui.CAUTION)
    else:
        _reading(ui_lfo.where(lf, c.base(ui_lfo.BPM) if c is not None else None))


def _lfo_picker(panel, p, n: int, ids: list[int]) -> None:
    """The drop-down of the deck's LFOs `ids`, `n` shown: the kit's Select, as
    the pickers above it are, or imgui's combo without the kit."""
    names = [f"LFO {i}" for i in ids]
    shown = f"LFO {n}"
    if ui_kit.ready():
        k = ui_kit.begin(panel)
        x, y, w, _ = ui_kit.block(imgui.get_frame_height())
        cur = ids.index(n) if n in ids else -1
        with ui_kit.mod("uictx").chrome(k):
            got = ui_fields.choice(panel, k, p.id, (x, y, w, imgui.get_frame_height()),
                                   names if cur >= 0 else [*names, shown],
                                   cur if cur >= 0 else len(names))
        ui_kit.end_block((x, y, w, imgui.get_frame_height()))
    else:
        got = None
        imgui.set_next_item_width(-1)
        if imgui.begin_combo(f"##{p.id}", shown):
            for i, name in enumerate(names):
                if imgui.selectable(f"{name}##{p.id}.{i}", ids[i] == n)[0]:
                    got = i
            imgui.end_combo()
    if got is not None and got < len(ids):
        panel._set(p, {"value": float(ids[got])})


def _reading(words: str, color: imgui.ImVec4 | None = None) -> None:
    """A line under a clock's control, in the column of the controls."""
    imgui.set_cursor_pos_x(imgui.get_cursor_pos_x() + ui.HALF_LABEL_W)
    ui._micro(ui.fit_micro(words, imgui.get_content_region_avail().x),
              ui.FAINT if color is None else color)


def with_extras(rows: list[tuple[str, list[str]]], extras: list[str], above: str
                ) -> list[tuple[str, list[str]]]:
    """`rows` with the row of `extras`, labelled `EXTRAS`, right above the row
    that holds `above`; first when none does, and `rows` as it is without extras."""
    if not extras:
        return rows
    at = next((i for i, (_, keys) in enumerate(rows) if above in keys), 0)
    return [*rows[:at], (EXTRAS, extras), *rows[at:]]


def _extras(panel, pre: str, keys: list[str]) -> Iterator[str]:
    """The params `keys` an effect's Python half adds, on one row named for the
    first: a picker for an enum, a button for a trigger, the pickers sharing
    the room the buttons leave. Yields each one's id once it is drawn."""
    pids = [f"{pre}.{k}" for k in keys]
    if not pids:
        return
    words = [EXTRA_WORDS.get(k, k) for k in keys]
    picks = [panel._view(pid).kind is Kind.ENUM for pid in pids]
    panel._label_cell(words[0])
    panel._ctx_label(panel._view(pids[0]))
    gap = imgui.get_style().item_spacing.x
    buttons = [ui.button_w(w) for w, pick in zip(words, picks, strict=True) if not pick]
    room = imgui.get_content_region_avail().x - sum(buttons) - gap * (len(pids) - 1)
    for i, (pid, word, pick) in enumerate(zip(pids, words, picks, strict=True)):
        if i:
            imgui.same_line()
        if pick:
            panel._combo(pid, room / sum(picks))
        else:
            panel._button(pid, word)
        yield pid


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
EXTRAS = "\0extras"    # the label of the Python half's own row (`with_extras`)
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


def _pad_of(pads: list[dict], key: str) -> dict | None:
    """The pad of `pads` (an effect's, as `surface.effects.effect` gives
    them) that draws `key`, or None."""
    return next((p for p in pads if key in p["keys"]), None)


def _values(c, name: str, keys) -> dict:
    """Effect `name`'s params `keys` by key, each the value it runs at
    (`ParamView.value`); a key it has no param for is left out."""
    out = {}
    for k in keys:
        v = c.view(f"{name}.{k}")
        if v is not None and v.value is not None:
            out[k] = v.value
    return out


def pad_rows(spec_pads: list[dict], name: str, keys: list[str], mode: int = 0,
             pads: bool = True) -> list[tuple[str, list[str]]]:
    """`strip_rows` with the pads resolved first: a `@pair` or
    `@volume` of `spec_pads` (the effect's, `surface.effects.effect`) whose
    keys are all shown is one row of its keys, at its first key's place,
    and only the keys between pads are packed — so a pad over two keys
    `strip_rows` would pack together (`sat_lo`, `sat_hi`) is still a pad.
    Without `pads` (no kit) it is `strip_rows` exactly."""
    if not pads:
        return strip_rows(name, keys, mode)
    hide = HIDDEN_BY_MODE.get(name.partition(".")[0], {}).get(1 if mode else 0, ())
    keys = [k for k in keys if not k.startswith(hide)]
    shown = set(keys)
    rows: list[tuple[str, list[str]]] = []
    run: list[str] = []
    done: set[str] = set()
    for k in keys:
        pad = _pad_of(spec_pads, k)
        if pad is None or not shown.issuperset(pad["keys"]):
            run.append(k)
            continue
        if k in done:
            continue
        rows += strip_rows(name, run, mode)
        run = []
        done.update(pad["keys"])
        rows.append((pad["label"].lower(), list(pad["keys"])))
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


def _strip_header(panel, spec: dict, place: str | None = None) -> None:
    """The open strip's title, effect `spec`'s (`surface.effects.effect`);
    its note the file name and where the effect's paths end (`place`,
    `surface.effects.groups`). Where an effect runs is its wires, edited
    on GRAPH."""
    note = f"{spec['file']}.glsl" + (f" · {place}" if place else "")
    panel._section(spec["label"].lower(), note=note, about=spec["tip"])


def _chip_baseline() -> None:
    """Put the next text on the baseline of a chip beside it: a chip is a
    frame with CHIP_PAD."""
    imgui.push_style_var(imgui.StyleVar_.frame_padding, ui.CHIP_PAD)
    imgui.align_text_to_frame_padding()
    imgui.pop_style_var()


def why_idle(v: dict, faces_on: bool = True, reached: bool = True,
             fed: bool = True) -> str | None:
    """Why the effect whose running ``on`` and ``mix`` are `v`'s is not
    running, first reason only; None while it runs.
    "off" | "fed by nothing" | "reaches nothing" | "faces off" | "mix 0" (`fed` False: nothing is wired into its input).

    With the flags left True it is None exactly when `FxState.live`
    says the effect draws. Where it is wired is the caller's to
    say — `reached` False for an effect whose paths reach nothing (it never
    runs), `faces_on` False for one that ends only on the faces while
    `shape.1.faces` is off (the faces draw nothing)."""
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
    click mends, the chip that mends it at the right end. The chip writes a base, a
    click's `set` as the checks send it."""
    text, chip, pid, tip = IDLE[reason]
    # (no chip on a deck without the param it sets)
    p = panel._view_of(pid.format(name=name)) if chip else None
    chip = chip if p is not None else None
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
    if p is not None:
        imgui.same_line()
        imgui.set_cursor_screen_pos(imgui.ImVec2(start.x + width - NOTICE_PAD.x - chip_w,
                                                 start.y + NOTICE_PAD.y))
        if ui.chip(f"{chip}##idle.{p.id}"):
            panel._set(p, {"on": True})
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
    c = ui_client.of(panel)
    pid = c.armed() if c is not None else None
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


def _error(chain, fx, name: str) -> str:
    if chain is not None:
        return chain.error(name)
    return fx.errors.get(name, "")
