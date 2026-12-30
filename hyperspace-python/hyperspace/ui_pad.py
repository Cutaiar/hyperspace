"""The gamepad drawn on screen — the desk's picture (ui_desk.py) for the pad.

A picture of the pad in the control window, top-left: every control of
`pads.layout.LAYOUT` at its place on the device, with its glyph, so what the
pad does can be read at a glance instead of pieced together from the
ROUTING rows.

**It takes the room it has** (`room`): the top of the column left of the
panel — the whole window's width while the panel is hidden — and the
desk, which grows up from the bottom of that same column, keeps clear of
it (`ui_desk.room`'s `pad`). It is never more than `MAX_H` of the window
tall, so the desk always has the greater half.

What is lit is what a control **does**:

* a control with an enabled row in the table (`mapped`) is lit and, once a
  layout unit is `LABEL_UNIT` wide, carries its param's label in
  the bright ink — the same words the desk prints (`ui_desk.text`);
* the six axes have a **built-in** meaning when no route claims them
  (`BUILT_IN`, app.frame: the left stick turns the target, the right stick's Y
  zooms and its X rides the W planes' rates, the triggers ride the 4D
  depth). Such a lane is lit with its label in grey — nothing in the
  table, nothing to unbind, the app's own hand on it, as a grey label on
  the desk is a row that is the meta controller's;
* a stick a route reads as a dial (``axis:L.NE`` …) shows its eight
  sectors in its well, each filled to how far it reads, and its X and Y say
  "Left dial · petal" in grey: off the steering job, the reading the panel's
  deck's (`pad.dial.*`);
* every other control is dark: its glyph only.

Pad rows are the meta controller's, not a layer's (`learn.learn_pad_button`), so
there is nothing here like the desk's two layers, and no picture of a
"preset" pad.

**The live pad shows through it**: a held button fills red, a stick well
carries the stick where it is now, and each axis lane fills from its rest
(`pads.lanes.AXIS_RESTS`) to where the axis sits — the pad's own feel is not
applied, this is the hardware. With no pad (none connected, or
``[gamepad] enabled = false``) the picture is the same, drawn from the
table alone, and the header says so.

**The pad in hand**: the picture is the model read
(`pads.layout.layout_for`, `models.shown_model` — while lost, the one the
entry's ``controller =`` names): a DualSense or an Edge draws its own
glyphs (✕ where an Xbox pad's A is), its touchpad with each finger on it
(every ``touch:`` row lights it), a tilt bubble that rings red on a shake
(every ``motion:`` row), the Edge's back and Fn buttons, and the light
bar's colour beside the header's word.

**Node mode:** a control node mode fills is outlined in its cable's colour
(`ui_desk._edge`), faint with the pad on the other `Deck`, and says the param it
holds; the header counts them.

Read-only: the hover names the control, its param and its source, and a
click does nothing. Learn pad is still the way onto a control — the
binding menu on any param (right-click → Learn pad), which the hover
points at.

Everything it shows comes through the panel's client (`ui_client.pad`,
`Surface.pad`): the pad read now, its rows on the deck, node mode's fill,
the dials and the totem's and the poi's state; the controls' places and
glyphs are the pure leaf's (`pads.layout`). A click on the totem's or the
poi's word sends a ``set``.

A function over the Panel, like ui_desk: its state lives on the panel, a
save of this file lands live (hotreload.MODULES). `ui.pad_diagram` (the
SYSTEM page, beside the desk's switch) hides it.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

from imgui_bundle import imgui

from . import ui, ui_client, ui_desk, ui_pad_nvg, ui_pad_views
from .pads import gesture, models
from .pads.lanes import AXES, AXIS_RESTS, COMPASS, DIAL_SIDES, LANES, PAIR_SCHEME
from .pads.layout import LAYOUT_H, LAYOUT_W, Control, layout_for, paired_with
from .pads.layout import glyph as control_glyph
from .surface import Command
from .ui_diagram import EDGE, GLYPH_PX, HEAD_H, PAD  # as the desk sits (ui_diagram.py)

MIN_W = 240.0                       # the window is never narrower…
MAX_UNIT = 58.0                     # …and a layout unit never wider than this
MAX_H = 0.42                        # …nor the window taller than this much of the display
# a layout unit this wide (and this tall) carries labels; under that, the
# glyphs alone. Lower than the desk's: a pad control is a whole unit or
# more where a desk pad is one small cell of a grid, and its words are short
LABEL_UNIT = 40.0
LABEL_UNIT_H = 28.0
DIAL = len(COMPASS)                 # a stick's dial sectors

# What an axis does with no route on it (app.frame, the free axes): the
# left stick orbits, the right stick's Y zooms about centre and its X
# rides the three W planes' rates, the triggers ride the 4D depth.
BUILT_IN = {
    "axis:LX": "Turn yaw", "axis:LY": "Turn pitch",
    "axis:RX": "4D spin (W planes)", "axis:RY": "Zoom",
    "axis:LT": "4D depth out", "axis:RT": "4D depth in",
}

_DARK = imgui.ImVec4(0.09, 0.09, 0.10, 1.0)    # a dark control's face
_OFF = imgui.ImVec4(0.34, 0.34, 0.37, 1.0)     # a mapped control's face, not held
_WELL = imgui.ImVec4(0.14, 0.14, 0.15, 1.0)    # a stick well's ground
_BLACK = imgui.ImVec4(0, 0, 0, 1)              # ink on a held control

# the read with no client to ask: no pad, no table
_NONE: dict[str, Any] = {
    "pad": None, "model": None, "role": "", "here": True, "table": False, "made": 0, "rows": {},
    "lanes": {}, "dialed": [], "filled": 0, "away": False, "dials": None,
    "quiet": [], "no_job": [], "empty": [], "dial_ids": {}, "totem": None, "poi": None,
}


class Row:
    """A row as the pad window reads it (`Surface.pad`): the names a
    `Binding` gives the same things, so `ui_desk.text` and the views read
    either. ``node`` is None when node mode did not fill it, else whether
    its pad is on the other `Deck`; ``own``, the model's own layout's."""

    __slots__ = ("bare", "node", "op", "own", "poles", "said", "scheme", "source", "target",
                 "value", "words")

    def __init__(self, rec: dict[str, Any], away: bool):
        self.source, self.bare, self.scheme = rec["source"], rec["bare"], rec["scheme"]
        self.target, self.op, self.value = rec["target"], rec["op"], rec["value"]
        self.words, self.said, self.own = rec["words"], rec["describe"], rec["own"]
        self.node = away if rec["node"] else None
        self.poles = tuple(rec["poles"]) if rec["poles"] else None

    def describe(self) -> str:
        return self.said


class _Params:
    """The deck's params by id as the client describes them (`ParamView`),
    asked as `ui_desk.text` asks a registry for one."""

    def __init__(self, client: Any):
        self.client = client

    def get(self, pid: str | None) -> Any:
        return self.client.view(pid) if self.client is not None and pid else None


def _state(panel) -> dict:
    return panel.__dict__.setdefault("_pad_state", {})


def _read(panel) -> dict[str, Any]:
    """The pad window's read this frame (`ui_client.PanelClient.pad`)."""
    c = ui_client.of(panel)
    got = c.pad() if c is not None else None
    return got if got is not None else _NONE


def _params(panel) -> _Params:
    return _Params(ui_client.of(panel))


def _wrapped(panel) -> dict[str, Any]:
    """The read's rows as `Row`s, made again only when the read's rows were
    made again (its ``made``) or the pad moved between decks: {"rows", "lanes"} by source,
    and "filled", node mode's rows by `id` with whether each is away
    (`ui_desk._edge`)."""
    got = _read(panel)
    st = _state(panel)
    w = st.get("wrapped")
    if w is None or w["from"] != (got["made"], got["away"]):
        made: dict[int, Row] = {}

        def one(rec: dict[str, Any]) -> Row:
            r = made.get(rec["row"])
            if r is None:
                r = made[rec["row"]] = Row(rec, got["away"])
            return r
        rows_ = {s: one(r) for s, r in got["rows"].items()}
        lanes = {s: one(r) for s, r in got["lanes"].items()}
        w = st["wrapped"] = {"from": (got["made"], got["away"]), "rows": rows_,
                             "lanes": lanes,
                             "filled": {id(r): r.node for r in made.values() if r.node is not None}}
    return w


def mapped(panel) -> dict[str, Row]:
    """{source: the row that acts} for every control of the pad drawn
    (`gamepads.rows`): the first row a control has wins, as the adapters
    read them; its model's own layout's rows, and node mode's fill."""
    return _wrapped(panel)["rows"]


def _model(panel):
    """The model the window draws (`models.shown_model`): a pad asleep is
    still labelled with what it will do when it wakes."""
    mid = _read(panel)["model"]
    return models.MODELS.get(mid) if mid else None


def _stick_quiet(panel, source: str) -> bool:
    """Is a route on this stick address not heard now? Lane by lane: node mode may hold one
    axis of the stick (`PadDevice.quiet_stick`)."""
    lane = source.removeprefix("axis:")
    if lane == source or lane not in LANES:
        return False
    return LANES.index(lane) in _read(panel)["quiet"]


def built_in(panel, source: str) -> str:
    """What an axis does with no route on it, for the pad read now: `BUILT_IN`,
    less what a pad with a layout of its own keeps free (`PadDevice._no_steering_job`)."""
    return "" if source in _read(panel)["no_job"] else BUILT_IN.get(source, "")


def view_of(panel) -> str:
    """The pad window's readout (`ui.pad_view`): one of ui_pad_views.VIEWS."""
    k = int(panel.__dict__.get("pad_view", 0) or 0)
    return ui_pad_views.VIEWS[k] if 0 <= k < len(ui_pad_views.VIEWS) else "map"


def step_view(panel) -> None:
    """The next readout, round: what a click on the header's name does."""
    panel.pad_view = (ui_pad_views.VIEWS.index(view_of(panel)) + 1) % len(ui_pad_views.VIEWS)


def _stick_of(source: str) -> str | None:
    """The dial stick ("L", "R") a source belongs to: its well, or its X / Y lane."""
    if source in ("pad:LSTICK", "pad:RSTICK"):
        return source[4]
    return source[5] if source in ("axis:LX", "axis:LY", "axis:RX", "axis:RY") else None


def _dial_of(panel, source: str) -> str | None:
    """The stick `source` is part of, when a route on the panel's deck reads it as a dial."""
    stick = _stick_of(source)
    return stick if stick is not None and stick in _read(panel)["dialed"] else None


def _dial_reading(panel, stick: str) -> Any:
    """Stick `stick`'s dial reading, as the client describes it; None for none."""
    return _params(panel).get(_read(panel)["dial_ids"].get(stick))


def _empty(panel, b) -> bool:
    """Does row `b` set an enum on a choice that holds nothing (the read's
    ``empty``: a bank pad whose slot is empty), so its control is dark?"""
    return getattr(b, "source", None) in _read(panel)["empty"]


def _free_words(panel, source: str) -> str:
    """What a control with no row says, in every view: an X or Y of a stick a route reads
    as a dial and this pad hears, "Left dial · petal"; else its built-in meaning, if any."""
    stick = _dial_of(panel, source)
    p = _dial_reading(panel, stick) if stick is not None and source.startswith("axis:") else None
    if p is not None and not _stick_quiet(panel, source):
        return f"{p.label} · {p.text()}"
    return built_in(panel, source)


def _sectors(panel, c: Control) -> list[float] | None:
    """The eight sectors to draw in stick `c`'s well, how far each reads; None: this
    stick is no dial. At rest while the pad is off or on the other deck: it reads that deck's."""
    stick = _dial_of(panel, c.source)
    if stick is None or _stick_quiet(panel, c.source):
        return None
    dials = _read(panel)["dials"]
    if dials is None:
        return [0.0] * DIAL
    j = DIAL_SIDES.index(stick)
    return list(dials[j * DIAL:(j + 1) * DIAL])


# ---------------------------------------------------------------- the room

def room(display: tuple[float, float], panel_x: float | None
         ) -> tuple[float, float, float, float]:
    """(x, y, w, h) of the pad window: top-left, `EDGE` from the window's
    edges, as wide as the column left of the panel allows — `panel_x` is
    the panel's left edge, None while it is hidden — but never wider than
    `MAX_UNIT` a unit, and never taller than `MAX_H` of the display (the
    desk, which grows up from the foot of the same column, keeps the
    rest)."""
    dw, dh = display
    right = (dw if panel_x is None else panel_x) - EDGE
    w = max(MIN_W, min(right - EDGE, MAX_UNIT * LAYOUT_W + 2 * PAD))
    unit = (w - 2 * PAD) / LAYOUT_W
    tall = unit * LAYOUT_H + 2 * PAD + HEAD_H
    if tall > MAX_H * dh:       # too tall for its half: the picture shrinks, both ways
        unit = max(1.0, (MAX_H * dh - 2 * PAD - HEAD_H) / LAYOUT_H)
        w = max(MIN_W, unit * LAYOUT_W + 2 * PAD)
        tall = unit * LAYOUT_H + 2 * PAD + HEAD_H
    return EDGE, EDGE, float(int(w)), float(int(tall))


def _room(panel) -> tuple[float, float, float, float]:
    """`room` for this frame: the panel is pinned (`ui.panel_rect`), so its
    edge is this frame's though the panel draws after."""
    io = imgui.get_io()
    display = (io.display_size.x, io.display_size.y)
    panel_x = panel.panel_left()
    return room(display, panel_x)


# ---------------------------------------------------------------- the live pad

def _live(panel) -> dict[str, Any] | None:
    """The pad as it reads now (`gamepads.reading`), while it is on; None else."""
    pad = _read(panel)["pad"]
    return pad if pad is not None and pad["on"] else None


def held(pad: dict[str, Any] | None, c: Control) -> bool:
    """Is this control pressed right now? False for an axis, and with no pad."""
    if pad is None:
        return False
    scheme, _, addr = c.source.partition(":")
    if scheme == "pad":
        return addr in pad["down"]
    if scheme == "hat":
        return addr in pad["hats"]
    return False


def lane(pad: dict[str, Any] | None, name: str) -> float:
    """Where an axis sits, in [0, 1] (`Pad.lanes`), or its rest with no pad."""
    i = AXES.index(name)
    return pad["lanes"][i] if pad is not None else AXIS_RESTS[i]


def _stick(pad: dict[str, Any] | None, c: Control) -> tuple[float, float]:
    """Where a stick is, each in [-1, 1], x right and y **down** (what a
    draw list wants); (0, 0) with no pad."""
    # by the control, not its glyph: a Sony face calls the left stick L3
    xa, ya = ("LX", "LY") if c.source == "pad:LSTICK" else ("RX", "RY")
    return 2 * lane(pad, xa) - 1, 1 - 2 * lane(pad, ya)


# ---------------------------------------------------------------- what a control says

NODE_MODE_TIP = ("node mode: a push about the base, saved in this patch. Leave from the node's "
                 "chip in GRAPH's side pane")
NODE_AWAY_TIP = "this pad is on the other Deck: it moves that Deck's rows, not these"


def says(panel, c: Control, b) -> str:
    """What a lit control does: its row's param in the panel's words
    (`ui_desk.text`), else, an X or Y of a stick a route reads as a dial,
    "Left dial · petal", else the built-in meaning of a free axis
    (`BUILT_IN`), else "" — a dark control."""
    if b is not None and not _stick_quiet(panel, c.source):
        params = _params(panel)
        if b.scheme != PAIR_SCHEME:
            return "" if _empty(panel, b) else ui_desk.text(params, b)
        poles = getattr(b, "poles", None) or ()
        up = bool(poles) and poles[0] == c.source
        if b.op == "step":             # this pole's own amount, as a row on it alone reads
            pole: Any = SimpleNamespace(source=c.source, target=b.target, op="step",
                                        value=b.value if up else -b.value, words="")
            return ui_desk.text(params, pole)
        return f"{ui_desk.text(params, b)} {'+' if up else '−'}"
    return _free_words(panel, c.source)


def label(panel, c: Control, b) -> str:
    """The hover: "LB · shape.1.form · Shape · pad LB", then how to change
    it; a free axis names the app's own hand on it, a dark control says
    it is free."""
    said = says(panel, c, b)
    away = getattr(b, "node", None)
    if b is not None and away is not None:
        return (f"{c.glyph} · {b.target} · {said}\n{c.name}\n{NODE_MODE_TIP}"
                + (f"\n{NODE_AWAY_TIP}" if away else ""))
    if b is not None and getattr(b, "own", False):
        return f"{c.glyph} · {b.target} · {said}\n{c.name}\nthis pad's own control: Learn leaves it alone"
    learn = "right-click a param → Learn → Learn Player n → this pad, then press it here"
    model = _model(panel)
    other = paired_with(c.source, model)
    if other is not None:             # one degree of freedom with its partner
        word = models.glyph(model, models.glyph_name(other), control_glyph(other) or other)
        learn += f"\none axis with {word}: right-click a param → Learn → Learn pair"
    if b is not None and _stick_quiet(panel, c.source):
        return (f"{c.glyph} · {said}\n{c.name}\nits row on {b.target} is heard only while "
                "the totem reads this pad")
    if b is not None:
        return (f"{c.glyph} · {b.target} · {said} · {b.describe()}\n{c.name}"
                f"\n{learn} to move it")
    stick = None if _stick_quiet(panel, c.source) else _dial_of(panel, c.source)
    dial = ""
    if stick is not None:
        reading = _dial_reading(panel, stick)
        dial = (f"\nread as a dial ({reading.text() if reading is not None else ''}): its "
                f"routes are axis:{stick}.N … axis:{stick}.NW, off the steering job; GRAPH's "
                "pad node has each sector's param, and the reading")
    if said:
        whose = "" if dial else " — the app's own, no row in the table"
        return f"{c.glyph} · {said}{whose}\n{c.name}{dial}\n{learn} to take it over"
    return f"{c.glyph} · free — nothing is mapped\n{c.name}{dial}\n{learn}"


# ---------------------------------------------------------------- drawing

def _v(x: float, y: float) -> imgui.ImVec2:
    return imgui.ImVec2(x, y)


def _lane_bar(dl, c: Control, pad, x0: float, y0: float, x1: float, y1: float,
              edge: int, on: bool) -> None:
    """An axis lane: its track, the rest marked, and the fill from rest to
    where the axis sits — red under a live pad, grey when the picture is
    the table's alone (nothing is moving)."""
    cy = (y0 + y1) / 2
    dl.add_line(_v(x0, cy), _v(x1, cy), edge, 2.0)
    rest = AXIS_RESTS[AXES.index(c.address)]
    rx = x0 + rest * (x1 - x0)
    dl.add_line(_v(rx, y0), _v(rx, y1), edge, 1.0)
    if not on:
        return
    col = ui.u32(ui.RED) if pad is not None else ui.u32(ui.DIM)
    vx = x0 + lane(pad, c.address) * (x1 - x0)
    if abs(vx - rx) >= 1.0:
        dl.add_rect_filled(_v(min(rx, vx), cy - 3), _v(max(rx, vx), cy + 3), col, 1.5)
    dl.add_rect_filled(_v(vx - 2, y0), _v(vx + 2, y1), col, 1.0)


def _well(dl, pad, c: Control, cx: float, cy: float, r: float,
          edge: int, on: bool, sectors: list[float] | None = None) -> None:
    """A stick well: the ring, its centre, and the stick in it. A stick read as a
    dial shows its eight `sectors`, each filled out to how far it reads."""
    dl.add_circle_filled(_v(cx, cy), r, ui.u32(_WELL))
    if sectors is not None:
        step = 2 * math.pi / DIAL
        for k, v in enumerate(sectors):
            a0, a1 = (k - 0.5) * step - math.pi / 2, (k + 0.5) * step - math.pi / 2
            if v > 0.002:
                dl.path_clear()
                dl.path_line_to(_v(cx, cy))
                dl.path_arc_to(_v(cx, cy), r * min(v, 1.0), a0, a1, 8)
                dl.path_fill_convex(ui.u32(imgui.ImVec4(ui.FILL.x, ui.FILL.y, ui.FILL.z,
                                                        0.25 + 0.6 * v)))
            dl.add_line(_v(cx, cy), _v(cx + r * math.cos(a0), cy + r * math.sin(a0)),
                        ui.u32(ui.LINE), 1.0)
    dl.add_circle(_v(cx, cy), r, edge)
    dx, dy = _stick(pad, c)
    knob = max(3.0, r * 0.34)
    col = ui.u32(ui.RED) if on and pad is not None else edge
    dl.add_circle_filled(_v(cx + dx * (r - knob), cy + dy * (r - knob)), knob, col)


def _lanes(pad: dict[str, Any] | None, which: str) -> dict[str, float]:
    """A pad's touch or motion lanes by name ({} with none)."""
    got = pad.get(which) if pad is not None else None
    got = [math.nan if v is None else v for v in got] if got is not None else None
    names = gesture.TOUCH_LANES if which == "touch" else gesture.MOTION_LANES
    return dict(zip(names, got, strict=True)) if got is not None else {}


def _touchpad(dl, pad, c: Control, x0: float, y0: float, x1: float, y1: float,
              edge: int, on: bool) -> None:
    """The touchpad: its face (red while clicked) and each finger on it,
    where it is."""
    down = held(pad, c)
    face = ui.u32(ui.RED) if down else ui.u32(_OFF if on else _DARK)
    dl.add_rect_filled(_v(x0, y0), _v(x1, y1), face, 4.0)
    dl.add_rect(_v(x0, y0), _v(x1, y1), edge, 4.0)
    t = _lanes(pad, "touch")
    r = max(2.5, 0.18 * (y1 - y0))
    for xs, ys in (("x", "y"), ("x2", "y2")):
        x, y = t.get(xs), t.get(ys)
        if x is None or y is None or not (math.isfinite(x) and math.isfinite(y)):
            continue
        dl.add_circle_filled(_v(x0 + x * (x1 - x0), y0 + (1 - y) * (y1 - y0)), r,
                             ui.u32(_BLACK if down else ui.RED))


def _tilt(dl, pad, cx: float, cy: float, r: float, edge: int, on: bool) -> None:
    """The tilt bubble: a well with a dot where the pad leans — right
    side down to the right, the far edge up upward — its ring red on a
    shake."""
    m = _lanes(pad, "motion")
    dl.add_circle_filled(_v(cx, cy), r, ui.u32(_WELL))
    ring = ui.u32(ui.RED) if m.get("shake") else edge
    dl.add_circle(_v(cx, cy), r, ring, 0, 2.0 if m.get("shake") else 1.0)
    dl.add_line(_v(cx - r, cy), _v(cx + r, cy), edge, 1.0)
    dl.add_line(_v(cx, cy - r), _v(cx, cy + r), edge, 1.0)
    if not m:
        return
    dx = 2 * m["roll"] - 1
    dy = 1 - 2 * m["pitch"]
    knob = max(3.0, r * 0.22)
    col = ui.u32(ui.RED) if on else ui.u32(ui.DIM)
    dl.add_circle_filled(_v(cx + dx * (r - knob), cy + dy * (r - knob)), knob, col)


def _draw(panel, dl, pad, c: Control, b, said: str,
          x0: float, y0: float, x1: float, y1: float, dial: bool = True) -> None:
    """One control at the small size: its glyph on its face; a stick's dial
    where it is one, unless `dial` is False, for a pad the read is not of."""
    on = bool(said)
    down = held(pad, c)
    edge = ui_desk._edge(_wrapped(panel)["filled"], b, on)
    ink = ui.u32(ui.TEXT if on else ui.FAINT)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    if c.kind == "touchpad":
        _touchpad(dl, pad, c, x0, y0, x1, y1, edge, on)
        ui_desk._text(dl, c.glyph, cx, cy, ink, x1 - x0 - 2)
        return
    if c.kind == "tilt":
        r = min((x1 - x0) / 2, (y1 - y0) / 2) - 1
        _tilt(dl, pad, cx, y0 + r + 1, r, edge, on)
        ui_desk._text(dl, c.glyph, cx, y1 - 5, ink, x1 - x0)
        return
    if c.kind == "button":
        face = ui.u32(ui.RED) if down else ui.u32(_OFF if on else _DARK)
        dl.add_rect_filled(_v(x0, y0), _v(x1, y1), face, 3.0)
        dl.add_rect(_v(x0, y0), _v(x1, y1), edge, 3.0)
        ui_desk._text(dl, c.glyph, cx, cy, ui.u32(_BLACK) if down else ink, x1 - x0 - 2)
    elif c.kind == "stick":
        r = min((x1 - x0) / 2, (y1 - y0) / 2) - 1
        _well(dl, pad, c, cx, y0 + r + 1, r, ui.u32(ui.RED) if down else edge, on,
              _sectors(panel, c) if dial else None)
        ui_desk._text(dl, c.glyph, cx, y1 - 5, ink, x1 - x0)
    else:
        gw = imgui.calc_text_size(f"{c.glyph} ").x
        _lane_bar(dl, c, pad, x0 + gw, y0 + 1, x1 - 2, y1 - 1, edge, on)
        ui_desk._text(dl, c.glyph, x0 + gw / 2, cy, ink, gw)


def _draw_big(panel, dl, pad, c: Control, b, said: str,
              x0: float, y0: float, x1: float, y1: float, lh: float) -> ui_desk._Job | None:
    """One control at the labelled size: its face, its glyph small in the
    corner, and — returned, for ui_desk's label pass — the room its label
    has. A free axis's label is grey (the app's own hand, no row); a dark
    control gets none."""
    on = bool(said)
    down = held(pad, c)
    edge = ui_desk._edge(_wrapped(panel)["filled"], b, on)
    small = ui.u32(ui.DIM if on else ui.FAINT)         # the glyph: small and dim
    # whose words they are: a row's in the bright ink, a built-in grey
    ink = ui.u32(ui.TEXT if b is not None else ui.DIM)
    cx = (x0 + x1) / 2
    gsz = imgui.calc_text_size(c.glyph)
    if c.kind == "touchpad":
        _touchpad(dl, pad, c, x0, y0, x1, y1, edge, on)
        dl.add_text(_v(x0 + 3, y0 + 1), small, c.glyph)
        return ui_desk._Job(said, x0 + gsz.x + 7, y0, x1 - 3, y1, 1, ink, "mid") if on else None
    if c.kind == "tilt":
        lines = ui_desk.LABEL_LINES
        r = max(4.0, min((y1 - y0 - lines * lh - 4) / 2, 0.42 * (x1 - x0)))
        dl.add_text(_v(x0 + 1, y0), small, c.glyph)
        _tilt(dl, pad, cx, y0 + r + 1, r, edge, on)
        return ui_desk._Job(said, x0 + 1, y0 + 2 * r + 4, x1 - 1, y1, lines, ink,
                            "top") if on else None
    if c.kind == "button":
        face = ui.u32(ui.RED) if down else ui.u32(_OFF if on else _DARK)
        dl.add_rect_filled(_v(x0, y0), _v(x1, y1), face, 3.0)
        dl.add_rect(_v(x0, y0), _v(x1, y1), edge, 3.0)
        if down:
            small = ink = ui.u32(_BLACK)
        below = int((y1 - y0 - gsz.y - 1) / lh)        # lines that fit under the glyph
        if below >= 1:
            dl.add_text(_v(x0 + 3, y0 + 1), small, c.glyph)
            return ui_desk._Job(said, x0 + 3, y0 + gsz.y, x1 - 3, y1 - 1,
                                min(ui_desk.LABEL_LINES, below), ink, "mid",
                                face) if on else None
        # a low button: the label beside the glyph, on its line
        dl.add_text(_v(x0 + 3, (y0 + y1 - gsz.y) / 2), small, c.glyph)
        return ui_desk._Job(said, x0 + gsz.x + 7, y0, x1 - 3, y1, 1, ink,
                            "mid", face) if on else None
    if c.kind == "stick":
        lines = ui_desk.LABEL_LINES
        r = max(4.0, min((y1 - y0 - lines * lh - 4) / 2, 0.42 * (x1 - x0)))
        dl.add_text(_v(x0 + 1, y0), small, c.glyph)
        _well(dl, pad, c, cx, y0 + r + 1, r, ui.u32(ui.RED) if down else edge, on,
              _sectors(panel, c))
        return ui_desk._Job(said, x0 + 1, y0 + 2 * r + 4, x1 - 1, y1, lines, ink,
                            "top") if on else None
    # an axis lane: the glyph, the bar on its line, the label under both
    dl.add_text(_v(x0 + 1, y0), small, c.glyph)
    _lane_bar(dl, c, pad, x0 + gsz.x + 5, y0 + 1, x1 - 2, y0 + gsz.y - 1, edge, on)
    return ui_desk._Job(said, x0 + 1, y0 + gsz.y + 1, x1 - 1, y1, 1, ink,
                        "left") if on else None


# ---------------------------------------------------------------- the window

def diagram(panel) -> None:
    """The pad window: a header (the pad's state, how many controls are
    mapped), then every control at its place — in the room `room` gives
    it. `panel._pad_h` is left behind for `ui_desk.room`, which keeps the
    desk clear of it; it is 0 while this is off."""
    ui_pad_nvg.sweep(panel, imgui.get_frame_count())   # each frame: quiet rooms let go
    if not getattr(panel, "pad_diagram", False):
        panel._pad_h = 0.0
        return
    x, y, w, h = _room(panel)
    panel._pad_h, panel._pad_w = h, w
    imgui.set_next_window_pos(_v(x, y), imgui.Cond_.always)
    imgui.set_next_window_size(_v(w, h), imgui.Cond_.always)
    imgui.set_next_window_bg_alpha(0.6)
    flags = (imgui.WindowFlags_.no_decoration | imgui.WindowFlags_.no_move
             | imgui.WindowFlags_.no_focus_on_appearing | imgui.WindowFlags_.no_nav
             | imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse
             | imgui.WindowFlags_.no_saved_settings)
    imgui.push_style_var(imgui.StyleVar_.window_padding, _v(PAD, PAD))
    imgui.begin("##pad", None, flags)
    try:
        _body(panel)
    finally:
        imgui.end()
        imgui.pop_style_var()


def inline(panel) -> None:
    """The same picture inside the current window, as wide as it has room
    for and as tall as the pad's shape needs: the GRAPH page's details for
    the pad node (ui_graph._node_side), whether or not the floating one is up."""
    w = imgui.get_content_region_avail().x
    h = (w - 2 * PAD) / LAYOUT_W * LAYOUT_H + 2 * PAD + HEAD_H
    got = _read(panel)
    if view_of(panel) == "lanes" and got["table"]:   # every lane, readable: as tall as that takes
        h = max(h, ui_pad_views.lanes_height(w - 2 * PAD, got["pad"], _says_of(panel))
                + 2 * PAD + HEAD_H)
    imgui.push_style_var(imgui.StyleVar_.window_padding, _v(PAD, PAD))
    if imgui.begin_child("##pad.inline", _v(w, h), imgui.ChildFlags_.borders
                         | imgui.ChildFlags_.always_use_window_padding,
                         imgui.WindowFlags_.no_scrollbar | imgui.WindowFlags_.no_scroll_with_mouse):
        _body(panel)
    imgui.end_child()
    imgui.pop_style_var()


def state(panel) -> tuple[str, str]:
    """The header's state (the word, the whole of it for the hover): how
    the pad is read, or why there is none."""
    pad = _read(panel)["pad"]
    if pad is None:
        return "off", "No pad is connected: plug one in, and the PLAYERS section lists it."
    source = pad["source"]
    read = "The pad is read raw, over Bluetooth or USB (gamepad.py)."
    if source == "usb":
        return "over USB", f"{read} This one is a wired 360-protocol pad, over libusb."
    if source == "glfw":
        return "on", read
    if source in ("hid", "tape"):
        model = pad["name"] or "pad"
        link = pad["link"] or source
        bat = pad["battery"]
        battery = f", battery {min(100, bat * 10)} %" if bat >= 0 else ""
        word = "tape" if source == "tape" else link
        return word, (f"{model} over {link}{battery} — read over hidapi (pads/hid.py): the "
                      "touchpad, the motion sensors and, on an Edge, the back and Fn buttons"
                      + (", played from a recording" if source == "tape" else "") + ".")
    note = pad["usb_note"]
    return "no pad", f"{read} None is connected" + (f" — {note}." if note else ".")


CLOSE_TIP = "Close the pad diagram (the system section's Pad diagram brings it back)"


def close(panel) -> None:
    """Close the pad diagram (`ui.pad_diagram` off). With the panel hidden
    and no desk to fill the window, the panel comes back, so the window
    is never left empty (as the desk's `_close`)."""
    if not panel.open and not getattr(panel, "desk", False):
        ui_desk._show_panel(panel, True)
    panel.pad_diagram = False


def _header(panel, closable: bool = False) -> None:
    """One line `HEAD_H` tall: gamepad · how it is read · what is mapped;
    with `closable` (the floating window, not GRAPH's inline picture) the ×
    flush right that turns `ui.pad_diagram` off, as the desk has its own."""
    start = imgui.get_cursor_pos()
    full = imgui.get_content_region_avail().x
    x_w = ui.chip_w(ui_desk.CLOSE) + imgui.get_style().item_spacing.x if closable else 0.0
    ui._micro("gamepad")
    imgui.same_line()
    word, why = state(panel)
    live = _live(panel)
    ui._micro(word, ui.RED if live is not None else ui.DIM)
    if imgui.is_item_hovered():
        ui.tooltip(f"{why} The picture is the table's, with or without a pad.")
    sent = live["effects"] if live is not None else None
    light = sent["light"] if sent is not None else None
    model = models.MODELS.get(live["model"]) if live is not None and live["model"] else None
    if light is not None and model is not None and model.has("light"):
        imgui.same_line()
        p = imgui.get_cursor_screen_pos()
        side = HEAD_H * 0.55
        imgui.get_window_draw_list().add_rect_filled(
            _v(p.x, p.y + (HEAD_H - side) / 2 - 2), _v(p.x + side, p.y + (HEAD_H + side) / 2 - 2),
            ui.u32(imgui.ImVec4(*(c / 255 for c in light), 1.0)), 2.0)
        imgui.dummy(_v(side, 1))
        if imgui.is_item_hovered():
            ui.tooltip("The light bar now: its identity colour, or what a sink row sends "
                       "(right-click a param → Learn sink ▸ light bar hue).")
    imgui.same_line()
    view = view_of(panel)
    ui._micro(f"{view} ▸", ui.TEXT)
    if imgui.is_item_hovered():
        ui.tooltip(ui_pad_views.VIEW_TIP)
        if imgui.is_mouse_clicked(imgui.MouseButton_.left):
            step_view(panel)
    _totem(panel)
    _poi(panel)
    if _read(panel)["table"]:
        _node_word(panel)
        imgui.same_line()
        n = len(mapped(panel))
        room = imgui.get_content_region_avail().x - x_w   # narrow in GRAPH's side panel
        said = next((w for w in (f"{n} mapped", str(n)) if imgui.calc_text_size(w).x <= room), "")
        if said:
            imgui.text_colored(ui.DIM, said)
            if imgui.is_item_hovered():
                ui.tooltip(f"{n} controls with a row: the meta controller's, or this pad's own. A grey "
                           "label is the app's own hand on a free axis, not a row.")
    if closable:
        imgui.set_cursor_pos(_v(start.x + full - ui.chip_w(ui_desk.CLOSE), start.y))
        if ui.chip(f"{ui_desk.CLOSE}##pad.close"):
            close(panel)
        if imgui.is_item_hovered():
            ui.tooltip(CLOSE_TIP)
    imgui.set_cursor_pos(start)          # the line is HEAD_H tall whatever is on it
    imgui.dummy(_v(1, HEAD_H - imgui.get_style().item_spacing.y))


def _node_word(panel) -> None:
    """After the view's: "node · n", as the desk's head says it, with this pad's map on it
    (the read's ``filled`` and ``away``)."""
    got = _read(panel)
    if not got["filled"]:
        return
    away = got["away"]
    imgui.same_line()
    ui._micro(f"node · {got['filled']}" + (" · other deck" if away else ""),
              ui_desk._node_ink(away))
    if imgui.is_item_hovered():
        ui.tooltip(f"{NODE_MODE_TIP}.\n{NODE_AWAY_TIP if away else ''}".rstrip())


def totem_word(state: dict[str, Any] | None) -> tuple[str, str] | None:
    """The totem's word for the header, from its state (`gamepads.totem_state`):
    "totem off", or the three live planes (``totem YZ · XZ · ZW``); None with
    no totem. The hover is the button map."""
    if state is None:
        return None
    tip = ("The Joy-Con as a 4D totem (an experiment) — click to switch it "
           f"{'off' if state['on'] else 'on'}. Its gyro turns three planes, one per axis "
           "(x → YZ, y → XZ, z → XY); the west / north / east buttons throw x / y / z into W (XW, YW, ZW); "
           "the south button (or ↓; a Joy-Con's − or +) resets the shape to the world's axes from where the pad is; a "
           "DualSense's tilt moves the shape, a Joy-Con's moves nothing.")
    if not state["on"]:
        return "totem off", tip
    word = f"totem {state['readout']}"
    if not state["reading"]:               # none taken, or its device gone (LOST_S)
        word += " (no pad)"
    return word, tip + (f" Last: {state['note']}." if state["note"] else "")


def _switch(panel, pid: str, on: bool, label: str) -> None:
    """`pid` switched to `on`, a click's step."""
    client = ui_client.of(panel)
    if client is not None:
        client.send(Command("set", pid, {"on": on}), label=label)


def _is_on(panel, pid: str) -> bool:
    """Is switch `pid` on, its effective value as the client reads it?"""
    client = ui_client.of(panel)
    view = client.view(pid) if client is not None else None
    return view is not None and bool(view.value)


def _totem(panel) -> None:
    """The totem's word in the header, after the view's; a click switches it."""
    state = _read(panel)["totem"]
    said = totem_word(state)
    if said is None:
        return
    word, tip = said
    imgui.same_line()
    on = _is_on(panel, "totem.on")
    ui._micro(word, ui.RED if on else ui.DIM)
    if imgui.is_item_hovered():
        ui.tooltip(tip)
        if imgui.is_mouse_clicked(imgui.MouseButton_.left):
            _switch(panel, "totem.on", not on, "totem on" if not on else "totem off")
    if on and state["target"] and hasattr(panel, "_target_combo"):
        # what it turns: the deck's geometry nodes
        imgui.same_line()
        panel._target_combo("totem.target", width=ui.chip_w("shape.1") + 40)


def poi_word(state: dict[str, Any] | None) -> tuple[str, str] | None:
    """The poi's word for the header, from its state (`gamepads.poi_state`):
    "poi off", or its dials (``poi 1.00 · 0.30 · 0.20``: length, weight,
    springiness); None with no poi. A Joy-Con is told it can't drive it."""
    if state is None:
        return None
    tip = ("A DualSense as the handle of a poi (an experiment; a Joy-Con's sensors "
           "move no position) — click to "
           f"switch it {'off' if state['on'] else 'on'}. The shape is the weight on the "
           "string: swing the pad and it flies round. Length · weight · springiness; "
           "its dials are in the Poi window (\"dials\" beside this) while it is on. "
           "✕ (or ↓) resets.")
    if not state["on"]:
        return "poi off", tip
    word = f"poi {state['readout']}"
    if not state["driving"]:
        word += " (not on a Joy-Con)" if state["no_position"] else " (no pad)"
    return word, tip + (f" Last: {state['note']}." if state["note"] else "")


def _poi(panel) -> None:
    """The poi's word in the header, after the totem's; a click switches it."""
    said = poi_word(_read(panel)["poi"])
    if said is None:
        return
    word, tip = said
    imgui.same_line()
    on = _is_on(panel, "poi.on")
    ui._micro(word, ui.RED if on else ui.DIM)
    if imgui.is_item_hovered():
        ui.tooltip(tip)
        if imgui.is_mouse_clicked(imgui.MouseButton_.left):
            _switch(panel, "poi.on", not on, "poi on" if not on else "poi off")
    if on:
        _poi_dials_word(panel)

POI_DIALS = ("length", "weight", "spring", "gravity", "drag", "hand")
POI_W = 300.0                       # the Poi window's width on first use


def _poi_dials_word(panel) -> None:
    """After the poi's word while it is on: "dials", a click shows or hides
    the Poi window (`poi_window`)."""
    imgui.same_line()
    shown = bool(getattr(panel, "poi_dials", True))
    ui._micro("dials", ui.TEXT if shown else ui.DIM)
    if imgui.is_item_hovered():
        ui.tooltip(f"The poi's dials in their own window — click to {'hide' if shown else 'show'} "
                   "it. Length, weight, springiness, gravity, drag, the hand's push; the "
                   "depth and string switches; reset.")
        if imgui.is_mouse_clicked(imgui.MouseButton_.left):
            panel.poi_dials = not shown


def poi_window(panel) -> None:
    """The Poi window, while the poi is on and its "dials" word has not hidden
    it: the six dials (`POI_DIALS`), the depth and string switches and reset.
    A top-level window of its own, movable, so the pad window's room stays the
    pad's — drawn each frame beside the pad window (Panel._draw), whether the
    header that shows it is the floating pad's or GRAPH's side pane's. It
    keeps in front of the panel, as the alert banner does, but never of an
    open popup (a slider's Learn menu). Shown again each time the poi comes
    on (`panel._poi_was_on`)."""
    client = ui_client.of(panel)
    on = client is not None and client.describe("poi.on") is not None and _is_on(panel, "poi.on")
    if on and not getattr(panel, "_poi_was_on", False):
        panel.poi_dials = True
    panel._poi_was_on = on
    if (client is None or not on or not getattr(panel, "poi_dials", True)
            or client.describe("poi.length") is None):
        return
    io = imgui.get_io()
    imgui.set_next_window_pos(_v(io.display_size.x / 2, EDGE), imgui.Cond_.first_use_ever,
                              _v(0.5, 0.0))
    imgui.set_next_window_size(_v(POI_W, 0), imgui.Cond_.first_use_ever)
    opened, shown = imgui.begin("Poi", True, imgui.WindowFlags_.no_focus_on_appearing
                                | imgui.WindowFlags_.no_collapse)
    try:
        if not imgui.is_popup_open("", imgui.PopupFlags_.any_popup_id):
            try:
                imgui.internal.bring_window_to_display_front(imgui.internal.get_current_window())
            except Exception:  # noqa: BLE001, S110 — an imgui without the internal call
                pass
        if opened:
            if client.describe("poi.target") is not None:
                panel._target_combo("poi.target", "weight")
            for key in POI_DIALS:
                panel.half(f"poi.{key}", label=key)
            panel._check("poi.depth", "depth zooms")
            if client.describe("poi.guide") is not None:
                imgui.same_line()
                panel._check("poi.guide", "show string")
            if client.describe("poi.reset") is not None:
                panel._button("poi.reset", "reset")
    finally:
        imgui.end()
    if not shown:
        panel.poi_dials = False

def _says_of(panel):
    """`says(source)` for a view: (the words, the row) — a row's param in
    the panel's words, else an axis's built-in meaning, else nothing."""
    rows_ = _wrapped(panel)["lanes"]
    params = _params(panel)

    def says_(source: str) -> tuple[str, Row | None]:
        b = rows_.get(source)
        if b is not None and not _stick_quiet(panel, source):
            words = "" if _empty(panel, b) else ui_desk.text(params, b)
            if b.scheme == PAIR_SCHEME and b.op == "step":      # the lane: both ways
                words = f"{words.rpartition(' ')[0]} ±{abs(b.value):g}"
            return words, b
        return _free_words(panel, source), None
    says_.pairs = tuple(s for s in rows_ if s.startswith(f"{PAIR_SCHEME}:"))   # the lanes view's
    return says_


def _body(panel) -> None:
    # the × only on the floating window, not GRAPH's inline picture (`inline`)
    _header(panel, imgui.internal.get_current_window().name == "##pad")
    if not _read(panel)["table"]:
        imgui.text_disabled("no table")
        return
    view = view_of(panel)
    if view != "map":          # the room is the map's, so the desk keeps
        origin = imgui.get_cursor_screen_pos()
        avail = imgui.get_content_region_avail()
        ui_pad_views.draw(
            view, panel, imgui.get_window_draw_list(), origin.x, origin.y, avail.x, avail.y,
            _read(panel)["pad"], _says_of(panel))
        imgui.dummy(avail)
        return
    rows_ = mapped(panel)
    pad = _live(panel)
    origin = imgui.get_cursor_screen_pos()
    avail = imgui.get_content_region_avail()
    sx = avail.x / LAYOUT_W
    sy = avail.y / LAYOUT_H
    big = sx >= LABEL_UNIT and sy >= LABEL_UNIT_H
    px = ui_desk.label_px(sx)
    lh = round(px * 1.12)
    dl = imgui.get_window_draw_list()
    mouse = imgui.get_mouse_pos()
    hovered = imgui.is_window_hovered()
    tip = None
    jobs: list[ui_desk._Job] = []
    imgui.push_font(ui._FONTS["ui"], GLYPH_PX if not big else max(GLYPH_PX, 0.16 * sx))
    try:
        st = _state(panel)
        st["origin"], st["unit"] = (origin.x, origin.y), (sx, sy)
        controls = layout_for(_model(panel))
        st["layout"] = controls
        for c in controls:
            x0, y0, x1, y1 = rect(panel, c)
            b = rows_.get(c.source)
            said = says(panel, c, b)
            if big:
                job = _draw_big(panel, dl, pad, c, b, said, x0, y0, x1, y1, lh)
                if job is not None:
                    jobs.append(job)
            else:
                _draw(panel, dl, pad, c, b, said, x0, y0, x1, y1)
            if hovered and x0 <= mouse.x < x1 and y0 <= mouse.y < y1:
                tip = label(panel, c, b)
    finally:
        imgui.pop_font()
    st["labels"] = [j.says for j in jobs]   # each label's text, for the tests and the tools
    for size, last in ((px, False), (ui_desk.LABEL_PX[0], True)):
        if not jobs:
            break
        imgui.push_font(ui._FONTS["ui"], size)
        try:    # a label cut at the labels' size is drawn at the smallest, with more lines
            jobs = ui_desk._labels(dl, jobs, size, round(size * 1.12),
                                   last or size <= ui_desk.LABEL_PX[0])
        finally:
            imgui.pop_font()
    imgui.dummy(avail)
    if tip is not None:
        ui.tooltip(tip)

def rect(panel, c: Control) -> tuple[float, float, float, float] | None:
    """Where the pad last drew a control, in screen px (x0, y0, x1, y1);
    None before it has drawn."""
    st = _state(panel)
    if "origin" not in st:
        return None
    (ox, oy), (sx, sy) = st["origin"], st["unit"]
    return (ox + c.x * sx + 1, oy + c.y * sy + 1,
            ox + (c.x + c.w) * sx - 1, oy + (c.y + c.h) * sy - 1)
