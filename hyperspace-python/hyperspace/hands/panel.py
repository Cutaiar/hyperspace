"""The HANDS page — the Ultraleap hands, live, and the setup that shapes them.

Top to bottom:

  hands                    the section's header; no library strip (the
                           group is in `library.NO_PRESETS`)
  status                   tracker, each hand (● in the box, ◌ tracked
                           but outside it, ○ not seen), DAW port, the
                           last MIDI sent
  mirror                   the room's `hands.mirror`, every hands node's;
                           Level drawn hands (`hands.level_drawn`)
  pinch                    the eight thumb-to-finger switches, each with
                           the live gap that closes it — the number to
                           watch when setting the threshold
  the box, from above      each palm as a dot (left white, right red),
                           its size the hand's height; the camera at the
                           centre. The interaction box (the Leap's calibration, set
                           by the sweep) is the inner rectangle; a hand
                           tracked but outside it is a hollow, dim ring —
                           it reads absent. Beside it a height gauge: a
                           tick per hand, a bracket for the box's y
  the axes               one row each: the output y as a white bar,
                           where the hand is (the shaped target) as a
                           hairline, the rest value as a dim tick, the
                           MIDI out on the right. Click a row to edit it.
  the dance sources        a line per hand: five curls and the grab
                           switch (● closed, a fist), then
                           spread, energy, flick; a line for both: gap,
                           twist — small bars, hollow while they read
                           nothing; hover one for its address
  the selected axis        its transfer (dead zone and curve over the
                           calibrated range) with the live point on it,
                           then invert · centred · dead zone · curve ·
                           attack · decay · on exit · rest · return ·
                           bounce · MIDI out. "mirror" copies the feel to
                           the same axis on the other hand; "solo" sends
                           only this axis to the DAW (for a DAW's learn).
  feel                     steadiness, response, catch, MIDI rate,
                           hysteresis, and the pinch thresholds — the
                           whole instrument
  calibrate                a timed sweep that writes the axes' ranges
                           and the interaction box; "reset ranges" puts
                           the ranges back and opens the box

The settings are registry params (hands.register) drawn with the panel's
own widgets, so right-click → Learn works on them too. The page reaches
the engine through the panel's client: the setup and the tracker through
its hands read (`surface.hands`), the params through the mirror and
commands, a row's gate through the table's verbs.
"""

from __future__ import annotations

import itertools
import math
import re
from typing import Any

from imgui_bundle import imgui

from .. import ui, ui_client, ui_fields
from ..nodespec import GRIP_KINDS
from ..paramspec import Kind
from ..surface import Command
from .spec import (
    BOX_MARGIN,
    DIGITS,
    FEATURES,
    GRAB_CLOSE,
    GRAB_OPEN,
    GROUP,
    LEVEL_DRAWN,
    MIRROR,
    MODES,
    ROOM,
    SHAPE_PARAMS,
    SIDES,
)

ROW_LABEL_W = 62.0
OUT_W = 100.0
BOX_H = 92.0
BOX_W = 190.0       # the switches sit beside it
GAUGE_W = 10.0      # the height gauge, inside the same BOX_W …
GAUGE_GAP = 6.0     # … this far right of the view from above
VIEW_X_MM = 260.0   # the view from above: x over ±this …
VIEW_Z_MM = 160.0   # … and z over ±this, at a fixed scale
GAUGE_MM = (80.0, 400.0)    # the gauge, bottom to top: the range a dot's size uses
OUTSIDE_ALPHA = 0.4
FACE_PAD = 12.0     # a box face is never drawn nearer the frame than this
PLOT_W = 96.0
GHOST_NOTE_W = 360.0        # the ghost's "more" popup wraps its notes at this width
CAL_SECONDS = 20.0
CLUTCH_LINGER = 1.0   # s: typing into a clutch is one undo step until it pauses this long
LEFT = imgui.ImVec4(0.92, 0.92, 0.92, 1.0)
SELECT = f"{GROUP}.select"  # the selected axis the page and the desk's `hands.sel.*` knob share


def _sel(panel, client, n: int | None = None) -> int:
    """The selected axis (`hands.select`; with none on the deck, the
    panel's own), clamped to `n` axes when given."""
    v = client.base(SELECT) if client is not None else None
    k = int(v) if v is not None else getattr(panel, "_hands_sel", 0)
    return k if n is None else min(max(k, 0), n - 1)


def _select(panel, client, k: int, n: int) -> None:
    if client is not None and client.describe(SELECT) is not None:
        client.send(Command("set", SELECT, {"norm": k / (n - 1) if n > 1 else 0.0}),
                    label="select axis")
    panel._hands_sel = k


def _read(panel, client) -> dict[str, Any] | None:
    """The hands read with the selected axis's transfer; None with no setup."""
    if client is None:
        return None
    h = client.hands(_sel(panel, client))
    if h is not None and "transfer" not in h and h["axes"]:
        h = client.hands(_sel(panel, client, len(h["axes"])))
    return h


# ---- right-click menu: a param's hand bindings ----

def ctx_rows(panel, p, *, lines: bool = True, gate: bool = True) -> None:
    """The context menu's hand part: what hand axis drives this param
    (`lines`: a line per hand row, in the adapter's words) and the pinch
    that gates it (`gate`: the "Gate: … ▸" submenu). The menu draws the
    lines above its items and the gate among them, so it calls this twice.
    Removing the rows is the menu's one Unbind (`Learn.unbind`); a gate is not an unbind."""
    client = ui_client.of(panel)
    if client is None:
        return
    rows = [r for r in client.rows(p.id)["routes"] if r["scheme"] == "hand"]
    if lines:
        for r in rows:                  # in the adapter's words: "R height positions …"
            imgui.text(r["words"] + ("" if r["enabled"] else " (off)"))
    # routes are the loaded patch's: an edit here changes
    # the table and the loadable patch's dirty dot, and writes no file
    if gate and rows:
        _gate_menu(client, p.id, rows)


def _gate_menu(client, pid: str, rows) -> bool:
    """Pick the pinch that has to be held for these rows to act; the pick
    is written by name (``hand:right.pinch.index``), and a gate an older
    loadable patch names by number shows as its switch."""
    gates = client.gates("hand")
    if not gates:
        return False
    cur = next((r["when"] for r in rows if r["when"]), None)
    lane = next((r["gate"] for r in rows if r["when"]), None)
    shown = next((g["name"] for g in gates if g["source"] == lane), None)
    if not imgui.begin_menu(f"Gate: {shown or 'none'}"):
        return False
    hit = False
    if imgui.menu_item_simple("none", selected=cur is None) and cur is not None:
        _gate(client, pid, rows, None)
        hit = True
    for g in gates:
        if imgui.menu_item_simple(g["name"], selected=g["source"] == lane) and cur != g["source"]:
            _gate(client, pid, rows, g["source"])
            hit = True
    imgui.end_menu()
    return hit


def _gate(client, pid: str, rows, when: str | None) -> None:
    """Rows `rows` into `pid` gated by `when` (None: ungated), one undo step."""
    picked = dict.fromkeys((r["source"], r["op"]) for r in rows)
    client.send(*(Command("gate", pid, {"source": src, "op": op,
                                        **({"when": when} if when is not None else {})})
                  for src, op in picked),
                label=f"gate {pid}")


# ---- the page ----

def page(panel, dt: float) -> None:
    client = ui_client.of(panel)
    h = _read(panel, client)
    panel._section("hands", GROUP if h is not None else None)
    _body(panel, client, h)


def body(panel, dt: float, *, strip: bool = True) -> None:
    """Everything the HANDS page — the tracker's, which its device node on
    GRAPH shows — draws under its header: status, the room's mirror
    (`hands.mirror`), the box from above, the pinches, the axes and their
    editor, feel & calibration, and the grip (`strip=False`: no library
    strip on it). A hands node's own controls are its block
    (`ghost_node`), on its selection."""
    client = ui_client.of(panel)
    _body(panel, client, _read(panel, client), strip=strip)


def _body(panel, client, h, *, strip: bool = True) -> None:
    if h is None:
        imgui.text_disabled("no hands setup — the SYSTEM page says why")
        return
    t = h["tracker"]
    _status(t, getattr(panel, "config_notes", None) or ())
    if client.describe(MIRROR) is not None:    # the room's, the tracker's: every hands node follows it
        panel._check(MIRROR, "Mirror")
    if client.describe(LEVEL_DRAWN) is not None:   # the levelling on the drawn hands too
        panel._check(LEVEL_DRAWN, "Level drawn hands")
    _box(t)
    if _has_pinches(t):         # the switches beside the box, where there is room
        ui.beside(PINCHES_W)    # (under it in a narrow pane)
        _pinches(t)
    k = None
    if h["axes"]:                       # a setup with no axes has no rows and no editor
        k = _axes(panel, client, h)
        if "transfer" not in h or k != _sel(panel, client, len(h["axes"])):
            h = client.hands(k) or h    # a row clicked this frame: its transfer
        imgui.spacing()
        _editor(panel, client, h, k)
        imgui.spacing()
    if imgui.collapsing_header("feel & calibration"):
        for pid in ("smooth", "response", "catch", "learn_depth", "rate", "steady",
                    "pinch_close", "pinch_open", "pinch_hold"):
            if client.describe(f"{GROUP}.{pid}") is not None:   # a setting newer than a hot-reloaded registry
                panel._row(f"{GROUP}.{pid}")
        _calibrate(client, h, k)
    if client.describe("grip.on") is not None:
        imgui.spacing()
        grip(panel, strip=strip)


GRIP_ROWS = ("grip.coupling", "grip.drag")
GRIP_SHAPE_ROWS = ("grip.shape",)
# (param, label, which hand's grab is its default: the holding one, or the other)
GRIP_GATES = (("grip.clutch", "Clutch", False),
             ("grip.shape_clutch", "Shape clutch", True))


def grip(panel, *, strip: bool = True) -> None:
    """The hand rig (grip.py): its section and preset strip, the
    switch and Reset world (`world.reset`), then — while on — the hand, the coupling and drag, the inertia
    and the two clutches as lane addresses (empty: the grabs)."""
    client = ui_client.of(panel)
    if client is None:
        return
    panel._section("grip", "grip" if strip else None)
    panel._check("grip.on")
    if client.describe("world.reset") is not None:  # where a grip left the shape and the hands
        ui.beside(ui.button_w("Reset world"))
        panel._button("world.reset", "Reset world")
    # what the render window's mouse and a pad's sticks move
    for pid, label in (("world.mouse_target", "mouse moves"), ("world.sticks_target", "sticks move")):
        if client.describe(pid) is not None:
            panel._target_combo(pid, label)
    if not _on(client, "grip.on"):
        return
    panel._row("grip.hand")
    if client.describe("grip.target") is not None:
        panel._target_combo("grip.target", "holds", kinds=GRIP_KINDS)
    for pid in GRIP_ROWS:
        panel._row(pid)
    panel._check("grip.inertia")
    if _on(client, "grip.inertia"):
        ui.beside(ui.chip_w("Skater") + 24)
        panel._check("grip.skater")
        for pid in GRIP_SHAPE_ROWS:
            panel._row(pid)
    hand = int(client.base("grip.hand") or 0)
    for pid, label, other in GRIP_GATES:
        side = SIDES[(1 if hand else 0) ^ int(other)]    # DEBT: panel-copies-of-pure-helpers
        _clutch(panel, client, pid, label, f"hand:{side}.grab")


def _clutch(panel, client, pid: str, label: str, default: str) -> None:
    """A clutch's lane address as text, its hint the grab it stands for when
    empty; typed, a ``set`` by ``text`` held as one drag while the field is live."""
    panel._label_cell(label)
    p = client.view(pid)
    if p is None:
        return
    imgui.set_next_item_width(-1)
    changed, text = imgui.input_text_with_hint(f"##{pid}", default, str(p.base or ""))
    panel._tip(p)
    if changed:
        client.drag(f"clutch.{pid}", Command("set", pid, {"text": text}), label=p.label,
                    linger=CLUTCH_LINGER)


GHOST_MORE_WARN = "! more ▸"   # the chip that opens a hands node's notes
GHOST_POPUP = "##{node}.more"
_HANDS_ON = re.compile(r"(hands\.[1-9][0-9]*)\.on")
HANDS_NODE = re.compile(r"hands\.[1-9][0-9]*")     # a hands node's id, by the id rule
GUIDE_NODE = re.compile(r"hands\.[1-9][0-9]*\.guide")     # a hands guide node's id


def hands_nodes(client) -> list[str]:
    """The hands nodes the loaded patch's graph holds, by their params
    (`hands.1`, `hands.2` …), in instance order."""
    got = [m.group(1) for pid in client.matching(_HANDS_ON.pattern)
           if (m := _HANDS_ON.fullmatch(pid))]
    return sorted(got, key=lambda n: int(n.rpartition(".")[2]))


def ghost_node(panel, node: str, *, mode: str | None = None) -> None:
    """Hands node `node`'s block, its selection and a folded group's pane:
    while it is on, ``[x] Hands 1 on  ! more ▸`` then ``STYLE [combo]
    MATERIAL [combo]  DRAW [combo]``, each beside the last where it fits
    (tests/panel/test_pane_fit.py). How opaque the hands are laid over a
    picture is the composite's that lays them (`composite.<n>.over_alpha`),
    never the node's; the room's mirror is the tracker's page's. "! more ▸",
    in the warning colour and only while the node has a note, opens a popup
    with its notes; its hover says them. Each group goes on the line only when it fits
    beside what is there, so a narrower panel wraps it rather than drawing
    it over its neighbour. With the node off: the switch, and its error
    under it if it has one. `mode`: the tracking mode, when the caller has
    read it."""
    client = ui_client.of(panel)
    if client is None:
        return
    on = _on(client, f"{node}.on")
    notes = ghost_notes(panel, node, mode=mode)
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    panel._check(f"{node}.on")
    if not on:
        err = [t for t, warn in notes if warn]
        if err:             # a refused build says so with the ghost off too
            _note_line(err[0])
        return
    if notes:
        if _beside(right, ui.chip_w(GHOST_MORE_WARN)):
            imgui.same_line()
        _more_chip(panel, node, GHOST_MORE_WARN, notes)
    for k, (pid, label) in enumerate(((f"{node}.style", "Style"),
                                     (f"{node}.material", "Material"),
                                     (f"{node}.draw", "Draw"))):
        v = client.view(pid)
        if v is None:
            continue
        lw = ui._micro_width(label) + ui.LABEL_GAP
        cw = _combo_w(v.names)
        if k and _beside(right, lw + cw):
            imgui.same_line()
        panel._label_cell(label, width=lw)
        panel._combo(pid, cw)
    _more_popup(panel, node, notes)


def guide_node(panel, node: str) -> None:
    """Hands guide node `node`'s controls (`hands.1.guide`): ``GUIDE [combo]
    [x] Tethers`` on one line, Tethers on the next where the line has no
    room, greyed while the guide is off. Its params are settings (never
    modulated), so they have no port on the canvas: this block is their
    row on the node's side pane and on a folded group's."""
    client = ui_client.of(panel)
    show = client.view(f"{node}.show") if client is not None else None
    if show is None:                 # (declared with its tethers, or neither)
        return
    right = imgui.get_cursor_screen_pos().x + imgui.get_content_region_avail().x
    panel._label_cell("Guide", width=ui._micro_width("Guide") + ui.LABEL_GAP)
    panel._combo(f"{node}.show", _combo_w(show.names))
    if _beside(right, ui.check_w("Tethers")):
        imgui.same_line()
    imgui.begin_disabled(not show.value)
    panel._check(f"{node}.tethers", "Tethers")
    imgui.end_disabled()


def _on(client, pid: str) -> bool:
    """Is `pid` on (its value: a source riding it counts), as the mirror holds it?"""
    v = client.view(pid)
    return v is not None and bool(v.value)


def _beside(right: float, w: float) -> bool:
    """Does an item `w` px wide still fit on the line, after the last item
    and the spacing, before `right` (screen x)? Then `same_line()` it."""
    return imgui.get_item_rect_max().x + imgui.get_style().item_spacing.x + w <= right + 0.5


def _combo_w(names) -> float:
    """A combo just wide enough for its longest entry, whole: the text, the
    frame's padding either side and the arrow (one frame square)."""
    s = imgui.get_style()
    return (max(imgui.calc_text_size(n).x for n in names) + 2 * s.frame_padding.x
            + imgui.get_frame_height())


def _note_line(text: str) -> None:
    """One line in the warning colour, cut to the page's width with the
    whole text on hover: a line that ran on would be cut by the page."""
    shown = ui.fit_text(text, imgui.get_content_region_avail().x)
    imgui.text_colored(ui.WARN, shown)
    if shown != text and imgui.is_item_hovered():
        ui.tooltip(text)


def ghost_notes(panel, node: str, *, mode: str | None = None) -> list[tuple[str, bool]]:
    """What the page has to say about hands node `node`, as (text, warn):
    why it could not build or draw (its `ghost.Ghost.error` — a refused
    build stays until a reload, anything else until the node goes off),
    then, with it on in screentop or HMD, that those modes' axes are
    reasoned, not seen (`room.MODES`: only desktop's is measured). An
    unknown mode draws as desktop. `mode`: the tracking mode,
    when the caller has read it."""
    client = ui_client.of(panel)
    if client is None:
        return []
    out = []
    err = client.render_error(f"ghost:{node}")
    if err:
        out.append((err, True))
    if mode is None:
        h = client.hands()
        mode = ghost_mode(h["tracker"] if h is not None else None)
    if _on(client, f"{node}.on") and mode in MODES and mode != "desktop":
        note = (f"ghost axes for {mode} are unmeasured: left/right and up may be wrong"
                " — Mirror flips left for right")
        out.append((note, False))
    return out


def _more_chip(panel, node: str, label: str, notes) -> None:
    if ui.lit_chip(f"{label}{GHOST_POPUP.format(node=node)}", False,
                   ui.WARN if notes else None):
        imgui.open_popup(GHOST_POPUP.format(node=node))
    if imgui.is_item_hovered():
        ui.tooltip("\n".join(t for t, _ in notes))


def _more_popup(panel, node: str, notes) -> None:
    """The node's notes, off "! more ▸"."""
    if not imgui.begin_popup(GHOST_POPUP.format(node=node)):
        return
    if notes:
        imgui.push_text_wrap_pos(imgui.get_cursor_pos_x() + GHOST_NOTE_W)
        for text, warn in notes:
            if warn:
                imgui.text_colored(ui.WARN, text)
            else:
                imgui.text_disabled(text)
        imgui.pop_text_wrap_pos()
    imgui.end_popup()


def ghost_mode(t) -> str:
    """The tracking mode the ghost draws in (what `Ghost.poses` reads:
    the tracker's ``mode``, desktop without a tracker), lower case."""
    return t["mode"] if t is not None else "desktop"


def _status(t, notes=()) -> None:
    if t is None:
        # a tracker that would not open says why in a "hands: " note
        why = next((n for n in notes if n.startswith("hands: ")), "")
        if why:
            imgui.text_colored(ui.WARN, why)
        else:
            imgui.text_disabled("tracker off — no hands device is plugged in; "
                                "the setup still edits and saves")
        return
    port = t["port"] or "no DAW port"
    imgui.text_disabled(f"{t['status'] or '—'}  ·  {_ins(t)}  ·  {port}")
    if imgui.is_item_hovered():
        ui.tooltip("● in the box  ·  ◌ tracked, but outside the box: it reads "
                          "absent  ·  ○ not seen")
    # the DAW port is the hands-daw sink's: why it has none
    # comes through `HandsIO.carry`, beside the instrument's own error
    if t["error"]:
        imgui.text_colored(ui.WARN, t["error"])
    elif t["last"]:
        imgui.text_disabled(f"last out  {t['last']}")


def _ins(t) -> str:
    """Each hand's glyph for the status line: ● in the box, ◌ tracked
    but outside it (so absent to everything), ○ not seen."""
    return " ".join(f"{s[0].upper()}{'●' if here else '◌' if t['outside'][s] else '○'}"
                    for s, here in t["present"].items())


def _pinches(t) -> None:
    """The eight thumb-to-finger switches: lit as they close, each with
    the live gap that closed it. The number is the tuning instrument —
    watch how near a finger actually gets, then set Pinch close under
    it. Ring and pinky never come as close as index and middle."""
    if not _has_pinches(t):
        return
    close = t["pinch_close"]
    imgui.begin_group()
    for side, switches in t["pinches"].items():
        fingers = list(switches)
        for r in range(0, len(fingers), 2):        # two switches a line, beside the box
            imgui.text_colored(ui.DIM, f"{side[0].upper()}" if r == 0 else " ")
            for finger in fingers[r:r + 2]:
                on = switches[finger]
                d = (t["frame"][side] or {}).get(f"pinch_{finger}")
                near = d is not None and d < close * 1.35   # closing in on the threshold
                col = ui.RED if on else (ui.TEXT if near else ui.FAINT)
                imgui.same_line()
                imgui.text_colored(col, f"{finger[:3]} {'●' if on else '○'}")
                imgui.same_line(0.0, 2.0)
                # the gap moves every frame: the readout face, so it can't jitter
                ui._readout("  —  " if d is None else f"{d:.2f}", col)
    imgui.end_group()


def _has_pinches(t) -> bool:
    return t is not None and t["pinch_gates"]


def _mm(v: float) -> str:
    return f"{v:.0f}".replace("-", "−")


def _box_text(box) -> str:
    """The interaction box in words, for the tooltip and the calibrate
    block: "x −262…262 · y 72…402 · z open mm", or "" for no box."""
    if not box:
        return ""
    parts = [f"{c} open" if b is None else f"{c} {_mm(b[0])}…{_mm(b[1])}"
             for c, b in box.items()]
    return " · ".join(parts) + " mm"


def _box(t) -> None:
    """The box from above — x across, z down toward the performer — and
    a height gauge at its right, both inside the one BOX_W × BOX_H frame.

    The interaction box (the tracker's ``box``) is the inner rectangle and
    the gauge's bracket; an open coordinate draws no line. A hand in the box
    is its filled dot; one tracked but outside (``outside``) a hollow ring,
    dim, at its clamped position. No box: no rectangle and no bracket."""
    w = BOX_W - GAUGE_GAP - GAUGE_W                 # the view from above
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    x0, y0, x1, y1 = pos.x, pos.y, pos.x + w, pos.y + BOX_H
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), ui.u32(ui.LINE))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    dl.add_circle_filled(imgui.ImVec2(cx, cy), 2.5, ui.u32(ui.DIM))      # the camera
    g0, g1 = pos.x + BOX_W - GAUGE_W, pos.x + BOX_W                       # the gauge
    gx = (g0 + g1) / 2
    dl.add_rect(imgui.ImVec2(g0, y0), imgui.ImVec2(g1, y1), ui.u32(ui.LINE))

    def sx(mm: float, pad: float = 6.0) -> float:
        return min(max(cx + mm / VIEW_X_MM * (w / 2 - 6), x0 + pad), x1 - pad)

    def sz(mm: float, pad: float = 6.0) -> float:
        return min(max(cy + mm / VIEW_Z_MM * (BOX_H / 2 - 6), y0 + pad), y1 - pad)

    def high(mm: float) -> float:                   # a height over the gauge's range, 0–1
        return min(max((mm - GAUGE_MM[0]) / (GAUGE_MM[1] - GAUGE_MM[0]), 0.0), 1.0)

    def sy(mm: float) -> float:
        return y1 - 2 - high(mm) * (BOX_H - 4)

    box = (t["box"] if t is not None else None) or {}
    bx, by, bz = box.values() if box else (None, None, None)
    dim = ui.u32(ui.DIM)
    # the box's faces: a pair of lines per bounded coordinate, each as
    # long as the other coordinate's bound (the whole view when it is open)
    # A box wider than the view's fixed scale has its faces clamped FACE_PAD
    # inside the frame, so there is still room to show a hand beyond them.
    zs = (sz(bz[0], FACE_PAD), sz(bz[1], FACE_PAD)) if bz else (y0 + 1, y1 - 1)
    xs = (sx(bx[0], FACE_PAD), sx(bx[1], FACE_PAD)) if bx else (x0 + 1, x1 - 1)

    def place(v: float, at: float, b, faces, out: bool) -> float:
        """A hand's clamped pixel, kept on its own side of a drawn face:
        inside one never past it, outside one clear of it."""
        if b is None:
            return at
        if not out:
            return min(max(at, faces[0]), faces[1])
        if v > b[1]:
            return max(at, faces[1] + 6.0)
        return min(at, faces[0] - 6.0) if v < b[0] else at
    if bx:
        for x in xs:
            dl.add_line(imgui.ImVec2(x, zs[0]), imgui.ImVec2(x, zs[1]), dim)
    if bz:
        for z in zs:
            dl.add_line(imgui.ImVec2(xs[0], z), imgui.ImVec2(xs[1], z), dim)
    if by:                                          # the box's height: a bracket
        lo, hi = sy(by[0]), sy(by[1])
        dl.add_line(imgui.ImVec2(gx, lo), imgui.ImVec2(gx, hi), dim)
        for y in (lo, hi):
            dl.add_line(imgui.ImVec2(g0 + 2, y), imgui.ImVec2(g1 - 2, y), dim)
    if t is not None:
        for side, col in (("left", LEFT), ("right", ui.RED)):
            f, out = t["frame"][side], False
            if f is None:
                f, out = t["outside"][side], True
            if f is None:
                continue
            px = place(f["x"], sx(f["x"]), bx, xs, out)
            py = place(f["z"], sz(f["z"]), bz, zs, out)
            r = 3.0 + 7.0 * high(f["y"])
            if out:                                 # tracked, outside the box: absent
                col = imgui.ImVec4(col.x, col.y, col.z, OUTSIDE_ALPHA)
                dl.add_circle(imgui.ImVec2(px, py), r, ui.u32(col), 0, 1.5)
            else:
                dl.add_circle_filled(imgui.ImVec2(px, py), r, ui.u32(col))
            ty = sy(f["y"])                         # its height on the gauge
            dl.add_line(imgui.ImVec2(g0 + 1, ty), imgui.ImVec2(g1 - 1, ty), ui.u32(col), 2.0)
    imgui.dummy(imgui.ImVec2(BOX_W, BOX_H))
    if imgui.is_item_hovered():
        said = _box_text(box)
        ui.tooltip("The box from above: the camera at the centre, the "
                          "performer at the bottom edge. A dot's size is the hand's "
                          "height, and the gauge at the right shows it "
                          f"({GAUGE_MM[0]:.0f}–{GAUGE_MM[1]:.0f} mm).\n"
                          + (f"box {said} — a hand outside it reads absent "
                             "(a hollow ring here)" if said
                             else "no box — calibrate to set one"))


def _feel(client, name: str) -> dict[str, Any]:
    """Axis `name`'s settings a row and the editor show, as the mirror holds
    them: its rest and MIDI out by name, the rest value, channel and CC
    number."""
    p = f"{GROUP}.{name}"
    out: dict[str, Any] = {}
    for key in ("rest", "out"):
        out[key] = _choice(client, f"{p}.{key}")
    for key in ("rest_value", "channel", "number"):
        out[key] = client.base(f"{p}.{key}")
    return out


def _choice(client, pid: str) -> str:
    """Enum `pid`'s choice by name, as the mirror holds it; "" for none."""
    v = client.view(pid)
    return v.names[int(v.base)] if v is not None and v.base is not None else ""


def _label(client, pid: str) -> str:
    v = client.view(pid)
    return v.label if v is not None else ""


def _axes(panel, client, h) -> int:
    """One row per axis; returns the selected index."""
    axes, t = h["axes"], h["tracker"]
    n = len(axes)
    k = _sel(panel, client, n)
    rh = imgui.get_text_line_height() + 2
    # the dance sources take a column on the right of the
    # rows, so the default twelve rows' page grows no taller: it has to fit
    # the control window. A short `dofs` list can be shorter than the column
    dance = t is not None and t["dance"] is not None
    top, avail = imgui.get_cursor_screen_pos(), imgui.get_content_region_avail().x
    # in a pane too narrow for the column, it goes under the rows
    column = dance and avail >= DANCE_MIN
    right = DANCE_W if column else 0.0
    # twelve rows have to share the page with the editor: tight spacing
    imgui.push_style_var(imgui.StyleVar_.item_spacing,
                         imgui.ImVec2(imgui.get_style().item_spacing.x, 2.0))
    for i, a in enumerate(axes):
        if _axis_row(client, t, i, a, i == k, rh, right):
            _select(panel, client, i, n)
            k = i
    if dance and not column:
        imgui.spacing()
        _dance(t, rh)
    elif dance:
        end = imgui.get_cursor_screen_pos()
        imgui.set_cursor_screen_pos(imgui.ImVec2(top.x + avail - DANCE_W + DANCE_GAP, top.y))
        _dance(t, rh)
        # back under both: the column (seven lines) is taller than a short
        # `dofs` list, and what follows must not run into it. Then an
        # empty item, so the window's content size takes the cursor; it
        # adds one item spacing, which the cursor is set that much short of
        gap = imgui.get_style().item_spacing.y
        y = max(end.y, imgui.get_item_rect_max().y + gap)
        imgui.set_cursor_screen_pos(imgui.ImVec2(end.x, y - gap))
        imgui.dummy(imgui.ImVec2(0.0, 0.0))
    imgui.pop_style_var()
    return k


def _axis_row(client, t, i: int, a, selected: bool, h: float, right: float = 0.0) -> bool:
    """One axis: its name, the output bar with the hand's live point and the
    rest tick, and what goes to the DAW, `right` px short of the edge. True
    when it was clicked."""
    st = t["axes"][i] if t is not None else None
    here = t is not None and t["present"][a["side"]]
    feel = _feel(client, a["name"])
    imgui.push_style_color(imgui.Col_.text, ui.RED if a["conflict"] else
                           (imgui.ImVec4(0.92, 0.92, 0.92, 1) if here else ui.DIM))
    hit = imgui.selectable(f"{a['label']}##hax{i}", selected, 0, imgui.ImVec2(ROW_LABEL_W, h))[0]
    imgui.pop_style_color()
    imgui.same_line()
    bar_w = imgui.get_content_region_avail().x - OUT_W - right
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    bx0, by0, bx1, by1 = pos.x, pos.y + 3, pos.x + bar_w, pos.y + h - 3
    span = bx1 - bx0 - 2
    dl.add_rect(imgui.ImVec2(bx0, by0), imgui.ImVec2(bx1, by1), ui.u32(ui.LINE))
    if feel["rest"] == "return":
        rx = bx0 + 1 + span * feel["rest_value"]
        dl.add_line(imgui.ImVec2(rx, by1), imgui.ImVec2(rx, by1 + 2), ui.u32(ui.DIM))
    if st is not None and st["y"] is not None:
        # dim while the hand is away: the bar is then the DAW output
        # (spring or hold) and the routing lane reads NaN
        dl.add_rect_filled(imgui.ImVec2(bx0 + 1, by0 + 1),
                           imgui.ImVec2(bx0 + 1 + span * st["y"], by1 - 1),
                           ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 0.85 if st["live"] else 0.35)))
    if st is not None and st["target"] is not None:
        tx = bx0 + 1 + span * st["target"]
        dl.add_line(imgui.ImVec2(tx, by0 - 1), imgui.ImVec2(tx, by1 + 1), ui.u32(ui.RED))
    imgui.dummy(imgui.ImVec2(bar_w, h))
    if imgui.is_item_hovered():
        y = "—" if st is None or st["y"] is None else f"{st['y']:.3f}"
        if st is not None and st["y"] is not None and not st["live"]:
            y += " (DAW only; lane —)"
        raw = "—" if st is None or st["raw"] is None else \
            f"{st['raw']:.1f} {FEATURES[a['feature']][0]}"
        ui.tooltip(f"{a['name']}: out {y}  ·  hand {raw}")
    imgui.same_line()
    q = "" if st is None or st["q"] is None else f" {st['q']}"
    imgui.text_disabled(_out_text(feel) + q if feel["out"] != "off" else "off")
    return hit


DANCE_BAR_W = 16.0     # one dance source's bar
DANCE_W = 220.0        # the dance column, right of the axis rows …
DANCE_GAP = 14.0       # … this much of it a gap
DANCE_MIN = 460.0      # narrower than this the column goes under the rows
SMALL_SLIDER_W = 58.0  # a slider on a row that may wrap: at least this much beside
PINCHES_W = 210.0      # the pinch switches beside the box, or under it
EDITOR_BESIDE = 340.0  # the feel knobs beside the plot; narrower, under it


def _dance(t, h: float) -> None:
    """The dance sources, live, in a column beside the axes:
    per hand a row of the five curls (thumb … pinky) and the grab switch
    (● while the hand is a closed fist), a row of spread, energy and
    flick, and a row of the room lanes (roll, pitch, yaw); then a
    row for the two hands together — gap, twist.
    Each a small bar like an axis's output, hollow while it reads nothing
    (the hand away, no skeleton). Hover a bar for its address and value:
    what a route row names."""
    d = t["dance"]
    lanes = d["lanes"]
    imgui.begin_group()
    for side, here in t["present"].items():
        col = LEFT if here else ui.DIM
        letter = side[0].upper()
        rows = [(f"{letter} curl", [(None, f"curl.{dg}") for dg in DIGITS]),
                (f"{letter} spr", [(None, "spread"), ("en", "energy"), ("flk", "flick")])]
        for label, bars in rows:
            imgui.text_colored(col, label)
            for tag, kind in bars:
                if tag:
                    imgui.same_line(0.0, 6.0)
                    imgui.text_disabled(tag)
                imgui.same_line(0.0, 3.0)
                address = f"hand:{side}.{kind}"
                _dance_bar(address, lanes.get(address), h)
            if label.endswith("curl"):
                imgui.same_line(0.0, 6.0)
                grab = f"hand:{side}.grab"
                _grab(grab, here, lanes.get(grab), d["fist"][side])
        imgui.text_colored(col, f"{letter} room")     # the whole circle, level centred
        for kind in ROOM:
            imgui.same_line(0.0, 3.0)
            address = f"hand:{side}.room.{kind}"
            _dance_bar(address, lanes.get(address), h, centred=True)
    for k, pair in enumerate(d["pair"]):
        if k:
            imgui.same_line(0.0, 6.0)
        imgui.text_colored(ui.DIM, pair["name"])
        imgui.same_line(0.0, 3.0)
        _dance_bar(pair["address"], pair["value"], h, centred=pair["name"] == "twist")
    imgui.end_group()


def _grab(address: str, here: bool, v: float | None, level: float | None) -> None:
    """One hand's grab switch: ● lit while closed, ○ open. Hover: the
    address, and how closed the hand is (`fist`, what the switch reads)
    against where it closes and lets go — the number to watch."""
    on = v is not None and v >= 0.5
    imgui.text_colored(ui.RED if on else (ui.TEXT if here else ui.FAINT),
                       f"grab {'●' if on else '○'}")
    if imgui.is_item_hovered():
        said = "—" if level is None else f"{level:.2f}"
        ui.tooltip(f"{address}: {'closed' if on else 'open'}  ·  "
                          f"fist {said} (closes ≥ {GRAB_CLOSE:.2f}, "
                          f"lets go < {GRAB_OPEN:.2f})")


def _dance_bar(address: str, v: float | None, h: float, *, centred: bool = False) -> None:
    """One source's value as a small bar, hollow while it reads nothing
    (None); a centred one (the twist) with a tick at the middle. Hover: the
    address and the value."""
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    x0, y0, x1, y1 = pos.x, pos.y + 3, pos.x + DANCE_BAR_W, pos.y + h - 3
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), ui.u32(ui.LINE))
    if v is not None:
        dl.add_rect_filled(imgui.ImVec2(x0 + 1, y0 + 1),
                           imgui.ImVec2(x0 + 1 + (DANCE_BAR_W - 2) * v, y1 - 1),
                           ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 0.85)))
    if centred:
        mx = x0 + DANCE_BAR_W / 2
        dl.add_line(imgui.ImVec2(mx, y1), imgui.ImVec2(mx, y1 + 2), ui.u32(ui.DIM))
    imgui.dummy(imgui.ImVec2(DANCE_BAR_W, h))
    if imgui.is_item_hovered():
        ui.tooltip(f"{address}: {v:.3f}" if v is not None else f"{address}: —")


def _out_text(feel) -> str:
    """An axis's out as its row says it; "" while its channel or number is not heard yet."""
    if feel["channel"] is None or feel["number"] is None:
        return ""
    out, ch, n = feel["out"], int(feel["channel"]), int(feel["number"])
    if out == "cc":
        return f"{ch}·cc{n}"
    if out == "cc14":
        return f"{ch}·cc{n}/{n + 32}"
    if out == "pitch":
        return f"{ch}·bend"
    return f"{ch}·press"


def _editor(panel, client, h, k: int) -> None:
    a, t = h["axes"][k], h["tracker"]
    p = f"{GROUP}.{a['name']}"
    feel = _feel(client, a["name"])
    ui._micro(f"{a['side']} · {a['feature']} · {FEATURES[a['feature']][0]}")
    imgui.separator()
    st = t["axes"][k] if t is not None else None
    roomy = imgui.get_content_region_avail().x >= EDITOR_BESIDE
    _transfer(h.get("transfer") or (), st)
    if roomy:
        imgui.same_line()
    imgui.begin_group()                 # the feel knobs and the flags beside the plot
    if imgui.begin_table(f"##feel.{a['name']}", 2 if roomy else 1,
                         imgui.TableFlags_.sizing_stretch_same):
        for key, label in (("deadzone", "zone"), ("curve", "curve"),
                           ("attack", "attack"), ("decay", "decay")):
            imgui.table_next_column()
            panel.half(f"{p}.{key}", label, label_w=ROW_LABEL_W)
        imgui.end_table()
    panel._check(f"{p}.invert")
    ui.beside(ui.check_w(_label(client, f"{p}.bipolar")))
    panel._check(f"{p}.bipolar")
    ui.beside(ui.chip_w("mirror"))
    if ui.small_button("mirror"):
        _mirror(client, a)
    if imgui.is_item_hovered():
        panel._param_under = client.view(f"{p}.deadzone")    # ⌘Z goes by the hands' (meta) stack
        ui.tooltip("Copy this axis's feel (not its MIDI out) to the same axis "
                          "on the other hand.")
    if t is not None:
        ui.beside(ui.chip_w("solo"))
        solo = t["solo"] == k
        imgui.push_style_color(imgui.Col_.text, ui.RED if solo else ui.DIM)
        if ui.small_button("solo"):
            _tell(client, h, "solo", **({} if solo else {"axis": k}))
        imgui.pop_style_color()
        if imgui.is_item_hovered():
            ui.tooltip("Send only this axis to the DAW port — for a DAW's MIDI learn.")
    imgui.end_group()
    ui._micro("On exit")
    imgui.same_line(ui.LABEL_W)
    panel._combo(f"{p}.rest", 70)
    if feel["rest"] == "return":
        ui.beside(SMALL_SLIDER_W)
        panel._slider(f"{p}.rest_value")
        if imgui.begin_table(f"##spring.{a['name']}", 2, imgui.TableFlags_.sizing_stretch_same):
            imgui.table_next_column()
            panel.half(f"{p}.return", label_w=ROW_LABEL_W)
            imgui.table_next_column()
            panel.half(f"{p}.bounce", label_w=ROW_LABEL_W)
            imgui.end_table()
    ui._micro("MIDI out")
    imgui.same_line(ui.LABEL_W)
    panel._combo(f"{p}.out", 70)
    if feel["out"] != "off":
        ui.beside(58)
        ui_fields.inline_number(panel, f"{p}.channel", 58, "ch %d")
        if feel["out"] in ("cc", "cc14"):
            ui.beside(SMALL_SLIDER_W)
            ui_fields.inline_number(panel, f"{p}.number", SMALL_SLIDER_W, "cc %d")
    if a["conflict"]:
        imgui.text_colored(ui.WARN, a["conflict"])


def _mirror(client, a) -> None:
    """Axis `a`'s feel (`SHAPE_PARAMS`: shape, dynamics, rest — not its MIDI
    out) onto its twin on the other hand, one undo step."""
    if a["twin"] is None:
        return
    src, dst = f"{GROUP}.{a['name']}", f"{GROUP}.{a['twin']}"
    client.ready([f"{src}.{key}" for key in SHAPE_PARAMS])     # one wait for every setting copied
    sets = [c for key in SHAPE_PARAMS if (c := _copy(client, f"{src}.{key}", f"{dst}.{key}"))]
    if sets:
        client.send(*sets, label=f"mirror {a['name']}")


def _copy(client, src: str, dst: str) -> Command | None:
    """A `set` of `dst` to `src`'s base, by the word its kind takes."""
    v = client.view(src, act=True)
    if v is None or v.base is None or client.describe(dst) is None:
        return None
    if v.kind is Kind.TOGGLE:
        return Command("set", dst, {"on": bool(v.base)})
    if v.kind is Kind.ENUM:
        return Command("set", dst, {"choice": v.names[int(v.base)]})
    return Command("set", dst, {"value": v.base})


def _tell(client, h, do: str, **args) -> None:
    """The tracker told to `do` (the verb ``hands``): no undo step."""
    if h["role"] is not None:
        client.send(Command("hands", h["role"], {"do": do, **args}), label=do.replace("_", " "))


def _transfer(points, st) -> None:
    """The static transfer u → shaped (`points`, even along u), with the
    hand's point on it."""
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    s = PLOT_W
    x0, y0 = pos.x, pos.y
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x0 + s, y0 + s), ui.u32(ui.LINE))
    dl.add_line(imgui.ImVec2(x0, y0 + s), imgui.ImVec2(x0 + s, y0), ui.u32(ui.LINE))
    n = max(len(points) - 1, 1)
    pts = [imgui.ImVec2(x0 + s * j / n, y0 + s * (1 - y)) for j, y in enumerate(points)]
    for p0, p1 in itertools.pairwise(pts):
        dl.add_line(p0, p1, ui.u32(imgui.ImVec4(0.92, 0.92, 0.92, 1)), 1.2)
    if st is not None and st["u"] is not None and st["target"] is not None:
        dl.add_circle_filled(imgui.ImVec2(x0 + s * st["u"], y0 + s * (1 - st["target"])), 3.0,
                             ui.u32(ui.RED))
    imgui.dummy(imgui.ImVec2(s, s))
    if imgui.is_item_hovered():
        ui.tooltip("Hand position across the calibrated range (→) against what "
                          "the axis outputs before attack/decay (↑). Dead zone and curve "
                          "shape it; the red dot is the hand now.")


def _calibrate(client, h, k: int | None) -> None:
    imgui.separator()
    ui._micro("calibrate")
    t = h["tracker"]
    if t is None:
        imgui.text_disabled("needs the tracker on")
        return
    left = t["calibrating"]
    if left > 0:
        imgui.text_colored(ui.RED, f"sweeping… {math.ceil(left)} s — every axis, end to end")
        if ui.small_button("cancel"):
            _tell(client, h, "cancel")
    else:
        if ui.small_button(f"calibrate {CAL_SECONDS:.0f} s"):
            _tell(client, h, "calibrate", seconds=CAL_SECONDS)
        if imgui.is_item_hovered():
            ui.tooltip("For the next 20 s, move each hand through everything it "
                              "should reach. Each axis's range becomes what you covered "
                              "(2nd–98th percentile), saved as this Mac's Leap calibration for this box, "
                              "and the box becomes what your palms covered plus "
                              f"{BOX_MARGIN:.0f} mm; a hand outside it reads absent.")
        imgui.same_line()
        if ui.small_button("reset ranges"):
            _tell(client, h, "reset_ranges")
        if imgui.is_item_hovered():
            ui.tooltip("Every axis's range back to its default, and the box "
                              "opened: a hand counts wherever the tracker sees it. "
                              "Another sweep sets both again.")
    if k is not None:
        st, a = t["axes"][k], h["axes"][k]
        imgui.text_disabled(f"{a['name']}: {st['lo']:.1f} … {st['hi']:.1f} "
                            f"{FEATURES[a['feature']][0]}")
    said = _box_text(t["box"])
    imgui.text_disabled(f"box {said}" if said else "box open")
    _level(client, h)
    if t["note"]:
        imgui.text_disabled(t["note"])


def _level(client, h) -> None:
    """The room's frame: level it from a flat hand, or clear it."""
    t = h["tracker"]
    if t["calibrating"] > 0:            # a sweep's palms are moving
        return
    if t["on_tape"]:
        imgui.text_disabled("room: the tape's own frame")
        return
    if t["levelling"] > 0:
        imgui.text_colored(ui.RED, "levelling… hold one hand flat, fingers forward")
        return
    if ui.small_button("level room"):
        _tell(client, h, "level")
    if imgui.is_item_hovered():
        ui.tooltip("Only one hand in view: hold it flat with the fingers pointing where forward is, "
                   "press, and keep still for a second. That palm becomes the room's "
                   "axes for the room lanes (hand:<side>.room.*), saved with this Mac's Leap calibration "
                   "for this box: the answer to a sensor mounted at an angle.")
    imgui.same_line()
    if t["levelled"]:
        if ui.small_button("clear##level"):
            _tell(client, h, "clear_level")
        imgui.same_line()
        imgui.text_disabled("room levelled")
    else:
        imgui.text_disabled("room: the tracking mode's frame")
