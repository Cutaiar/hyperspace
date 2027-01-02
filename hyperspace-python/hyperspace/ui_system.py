"""The SYSTEM section of GRAPH's side pane: what is going on, and what needs
attention, read at a glance from across a room.

Top to bottom (`page`):

- **the loud lines**: a failed hot reload, a restart needed, a shared library
  missing, the config unread, the dream worker off — one amber card, large,
  never folded away (`loud`);
- **performance**: the frame-time card (the mean and its jitter as large
  numbers, the last seconds as a trace against a dashed 60 fps line, its
  spikes marked, the worst), the engine's; in a panel process a second one
  like it for the panel's own loop, read in this process (`panel_card`), so
  it moves when the wire does not, and the engine's says when its numbers
  are old; three small cards (the rate, the GPU's share of
  a frame, the stalls), the deck card (the deck on air's GPU cost per node as
  one stacked bar, what the deck off air costs, what its draws raised), and
  the panel's own cost under a closed fold;
- **Apple Vision**, while a listed Kinect v2 finds people: three small cards
  (`vision_card`): Vision's cost per picture and what it runs on, the Neural
  Engine's power (`hwload`: no busy share is readable without root), the
  GPU's busy share and power;
- **devices**: a tile per listed device (`tiles`) — its role, its state as a
  word in a chip, its kind and its last words; a state differs in border and
  brightness as well as colour; analyzers inside their source's tile; a
  device the loaded patch wants that is not set up a dashed tile; two columns
  from `TWO_COLUMNS_W` up;
- **outputs**: a card per output published out (Syphon, NDI), and the media
  mixer's sound;
- **MIDI desk**: knob smoothing, the learn as a banner, the last presses, the
  whole log under a fold;
- **gamepad**: the sticks' feel and its plot;
- **setup & files**: a closed fold titled with the hot reload's state — the
  switches, Restart, what a launch opens (`launch`), where the library is,
  a meta controller save that failed, config's notes.

Everything is read through the panel's client (`PanelClient.status`,
`surface.status.read`) and drawn on the window's draw list as cards, in the
palette `ui.py` names; the controls are the panel's own (`Panel._row`,
`ui_nav`). Every word a card draws goes through `said` first, so a test can
read the section as it was drawn."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import Any

from imgui_bundle import imgui

from .dkit.tokens import RADII, SPACE
from .frametimes import BUDGET_MS, FROZE_MS, SPAN_S
from .motion import Motion

# type sizes, px: nothing a status card says is under TEXT_PX
HEAD_PX = 15.0      # a section's heading: bold capitals, tracked
TEXT_PX = 16.0      # a card's words
LEAD_PX = 18.0      # a card's first line: a deck, an output, the learn, a loud line
ROLE_PX = 20.0      # a device's role on its tile
CHIP_PX = 15.0      # a state word in its chip, bold
NUM_PX = 30.0       # a small card's number
BIG_PX = 40.0       # the frame-time card's two numbers
NUM_MIN_PX = 20.0   # a number shrinks to fit its card, never under this
ROW_NUM_PX = 24.0   # a number on a row of the small cards' one card (`SMALL_MIN_W`)

# space: the kit's scale
PAD = SPACE[3]          # inside a card
GAP = SPACE[2.5]        # between cards
TIGHT = SPACE[1]        # between a card's lines
CHIP_PAD_X = SPACE[2]
CHIP_PAD_Y = SPACE[0.5]
CARD_R = RADII["lg"]
EDGE_W = 2.0            # a card's border
DASH = (6.0, 4.0)       # a dashed border's dash and gap, px
FADE = 0.6              # an off device's tile, how bright
TRACE_H = 64.0          # the frame-time trace
TRACE_TOP_MS = 40.0     # the trace's top at least (`trace_top`); a longer frame stands at the top
SPIKE_DOT_R = 4.5
BAR_H = 20.0            # the GPU stacked bar
SWATCH = 10.0           # a legend's colour square
TWO_COLUMNS_W = 400.0   # the device tiles go two abreast from this width
SMALL_MIN_W = 84.0      # a small card is never narrower: under it the three are rows of one

JITTER_WARN_MS = 2.0    # a jitter over this turns the frame-time card amber
SPIKE_MS = 1.5 * BUDGET_MS   # a frame this long is a spike: marked on the trace…
SPIKE_OVER_MEAN = 1.5        # …when it is this many times the mean frame too
OLD_S = 2.0             # the engine's frame times, unchanged this long, are said to be old
GPU_WARN = 0.9          # the GPU's share of a frame over this is amber
# what a launch opens (`launch`): the panel's words for each of `libraryspec.LAUNCH_OPENS`
LAUNCH_WORDS = ("the startup patch", "the latest patch", "the start screen")
LAUNCH_LABEL = "a launch opens"
LAUNCH_W = 200.0        # px: its drop-down, at most
LAUNCH_TIP = ("What this Mac opens when the app starts: the meta controller's startup patch; the patch "
              "loaded or saved last on this Mac; or the startup patch with a start screen of the "
              "recent patches over the panel. It takes hold at the next launch.")
RECENT_PRESSES = 3      # the desk's presses shown as rows; the rest under the fold

LEARN_TIP = "right-click any control to learn or unbind"
STALL_TIP = ("a frame took over 2 s, or kill -USR1 asked for a dump: every thread's stack, "
             "newest at the end")
LIBRARY_TIP = ("patches as JSON, in the library.path folder (machine.json) alone; edit a file "
               "and the app follows")
MACHINE_TIP = ("this machine's own files: machine.json (what this Mac remembers, and its "
               "meta controller, its rows among it), logs")
NO_REGISTRY = "no device registry"
NO_DEVICES = "no devices — plug one in"


def said(text: str, colour: imgui.ImVec4) -> None:
    """Every word the section draws on its cards, with its colour, as it is
    drawn: a no-op the tests replace."""


# ---- type ----

def _face(role: str) -> Any:
    """The atlas face for `role`: ``ui`` (Inter Medium), ``bold`` (Inter
    Bold, tracked: the panel's label face) or ``num`` (JetBrains Mono)."""
    from . import ui
    return ui._FONTS.get({"bold": "micro"}.get(role, role))


@contextmanager
def font(role: str, px: float) -> Iterator[None]:
    imgui.push_font(_face(role), px)
    try:
        yield
    finally:
        imgui.pop_font()


def measure(text: str, role: str, px: float, wrap: float = 0.0) -> imgui.ImVec2:
    """`text`'s size in `role` at `px`, wrapped at `wrap` px when given."""
    with font(role, px):
        return imgui.calc_text_size(text, None, False, wrap if wrap > 0 else -1.0)


def fit(text: str, role: str, px: float, width: float) -> str:
    """`text` cut with an ellipsis to `width` in `role` at `px`."""
    from . import ui
    with font(role, px):
        return ui.fit_text(text, max(width, 0.0))


def fit_px(text: str, role: str, top: float, width: float, least: float = NUM_MIN_PX) -> float:
    """The largest size up to `top` at which `text` fits `width`, never under `least`."""
    w = measure(text, role, top).x
    if w <= width or w <= 0:
        return top
    return max(least, float(int(top * width / w)))


def put(dl: Any, x: float, y: float, text: str, role: str, px: float,
        colour: imgui.ImVec4, wrap: float = 0.0) -> float:
    """`text` drawn at (x, y), wrapped at `wrap` px when given; its height."""
    from . import ui
    said(text, colour)
    with font(role, px):
        if wrap > 0:
            dl.add_text(imgui.get_font(), imgui.get_font_size(), imgui.ImVec2(x, y),
                        ui.u32(colour), text, None, wrap)
            return imgui.calc_text_size(text, None, False, wrap).y
        dl.add_text(imgui.ImVec2(x, y), ui.u32(colour), text)
        return imgui.calc_text_size(text).y


def faded(c: imgui.ImVec4, k: float) -> imgui.ImVec4:
    return imgui.ImVec4(c.x, c.y, c.z, c.w * k)


# ---- cards ----

def _dashes(dl: Any, a: imgui.ImVec2, b: imgui.ImVec2, col: int) -> None:
    """A dashed straight line from `a` to `b`."""
    dx, dy = b.x - a.x, b.y - a.y
    n = (dx * dx + dy * dy) ** 0.5
    if n <= 0:
        return
    on, off = DASH
    t = 0.0
    while t < n:
        t1 = min(t + on, n)
        dl.add_line(imgui.ImVec2(a.x + dx * t / n, a.y + dy * t / n),
                    imgui.ImVec2(a.x + dx * t1 / n, a.y + dy * t1 / n), col, EDGE_W)
        t += on + off


def card(dl: Any, x0: float, y0: float, x1: float, y1: float,
         border: imgui.ImVec4 | None = None, *, dashed: bool = False,
         fill: imgui.ImVec4 | None = None, alpha: float = 1.0) -> None:
    """A card: a filled rounded rect a step above the pane, its border when given,
    dashed with `dashed` (straight dashes, solid corners)."""
    from . import ui
    r = CARD_R
    dl.add_rect_filled(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1),
                       ui.u32(faded(fill or ui.CARD, alpha)), r)
    if border is None:
        return
    col = ui.u32(faded(border, alpha))
    h = EDGE_W / 2
    if not dashed:
        dl.add_rect(imgui.ImVec2(x0 + h, y0 + h), imgui.ImVec2(x1 - h, y1 - h), col, r, EDGE_W)
        return
    x0, y0, x1, y1 = x0 + h, y0 + h, x1 - h, y1 - h
    _dashes(dl, imgui.ImVec2(x0 + r, y0), imgui.ImVec2(x1 - r, y0), col)
    _dashes(dl, imgui.ImVec2(x0 + r, y1), imgui.ImVec2(x1 - r, y1), col)
    _dashes(dl, imgui.ImVec2(x0, y0 + r), imgui.ImVec2(x0, y1 - r), col)
    _dashes(dl, imgui.ImVec2(x1, y0 + r), imgui.ImVec2(x1, y1 - r), col)
    pi = 3.141592653589793
    for cx, cy, a0 in ((x0 + r, y0 + r, pi), (x1 - r, y0 + r, 1.5 * pi),
                       (x1 - r, y1 - r, 0.0), (x0 + r, y1 - r, 0.5 * pi)):
        dl.path_clear()
        dl.path_arc_to(imgui.ImVec2(cx, cy), r, a0, a0 + pi / 2, 6)
        dl.path_stroke(col, EDGE_W)


def chip(dl: Any, x: float, y: float, word: str, text: imgui.ImVec4, ground: imgui.ImVec4,
         alpha: float = 1.0) -> float:
    """A state word in a round chip whose top-left is (x, y); its width."""
    from . import ui
    s = measure(word, "bold", CHIP_PX)
    w, h = s.x + 2 * CHIP_PAD_X, s.y + 2 * CHIP_PAD_Y
    dl.add_rect_filled(imgui.ImVec2(x, y), imgui.ImVec2(x + w, y + h),
                       ui.u32(faded(ground, alpha)), h / 2)
    put(dl, x + CHIP_PAD_X, y + CHIP_PAD_Y, word, "bold", CHIP_PX, faded(text, alpha))
    return w


def chip_size(word: str) -> imgui.ImVec2:
    s = measure(word, "bold", CHIP_PX)
    return imgui.ImVec2(s.x + 2 * CHIP_PAD_X, s.y + 2 * CHIP_PAD_Y)


def _block() -> tuple[Any, float, float, float]:
    """The draw list, the cursor's screen position and the width left on the line."""
    p = imgui.get_cursor_screen_pos()
    return imgui.get_window_draw_list(), p.x, p.y, imgui.get_content_region_avail().x


def _advance(w: float, h: float) -> None:
    """Take a drawn block `h` tall as one item, the gap under it the section's own."""
    imgui.dummy(imgui.ImVec2(w, h))
    rest = GAP - imgui.get_style().item_spacing.y
    if rest > 0:
        imgui.dummy(imgui.ImVec2(0, rest))


def heading(title: str, right: str = "", tip: str = "") -> None:
    """A section's heading: bold capitals in the light grey, `right` at the far end."""
    from . import ui
    dl, x, y, w = _block()
    put(dl, x, y, title.upper(), "bold", HEAD_PX, ui.SOFT)
    h = measure(title.upper(), "bold", HEAD_PX).y
    if right:
        rw = measure(right, "ui", TEXT_PX).x
        put(dl, x + w - rw, y + h - measure(right, "ui", TEXT_PX).y, right, "ui", TEXT_PX,
            ui.SOFT)
    imgui.dummy(imgui.ImVec2(w, h))
    if tip and imgui.is_item_hovered():
        ui.tooltip(tip)
    imgui.dummy(imgui.ImVec2(0, TIGHT))


# ---- the read ----

def _status(panel) -> dict:
    from . import ui_client
    c = ui_client.of(panel)
    return (c.status() if c is not None else None) or {}


# ---- the loud lines ----

def _programs(st: dict) -> list[tuple[str, dict]]:
    """The programs the engine supervises, each in words and as its watch reads."""
    pan = st.get("panel")
    return [*([("panel", pan)] if pan is not None else []), *((w["of"], w) for w in st.get("sources") or ())]


def loud_lines(panel, st: dict) -> list[str]:
    """What must not hide in a fold, in this order: the hot reload's error and
    its restart, the panel's or a source's process crashed, a shared library missing, the
    config's error, why the dream worker is off."""
    out: list[str] = []
    rel = st.get("reload")
    if rel is not None:
        out += [s for s in (rel.get("error"), rel.get("restart")) if s]
    out += [f"{what}: {w.get('line', '')}" for what, w in _programs(st) if w.get("bad")]
    out += [text for text, bad in panel.library_lines() if bad]
    if panel.config_error:
        out.append(panel.config_error)
    if panel.dream_error:
        out.append(panel.dream_error)
    return out


def loud(panel, st: dict) -> None:
    """The loud lines (`loud_lines`) as one amber card at the section's top."""
    from . import ui
    lines = loud_lines(panel, st)
    if not lines:
        return
    dl, x, y, w = _block()
    inner = w - 2 * PAD
    h = PAD + sum(measure(s, "bold", LEAD_PX, inner).y for s in lines) \
        + TIGHT * (len(lines) - 1) + PAD
    card(dl, x, y, x + w, y + h, ui.CAUTION, fill=ui.CAUTION_BG)
    yy = y + PAD
    for s in lines:
        yy += put(dl, x + PAD, yy, s, "bold", LEAD_PX, ui.CAUTION_TEXT, inner) + TIGHT
    _advance(w, h)


# ---- performance ----

def trace_top(mean_ms: float) -> float:
    """The trace's top, ms: `TRACE_TOP_MS`, or twice the mean frame when that
    is higher, so a slow machine's frames are a line, not a ceiling."""
    return max(TRACE_TOP_MS, 2.0 * mean_ms)


def trace_points(ms: list[float], width: float, height: float,
                 top_ms: float = TRACE_TOP_MS) -> tuple[list[tuple[float, float]], list[int]]:
    """The frame times `ms` (oldest first) as a trace `width` × `height`
    px from (0, 0): a point per bucket of frames, at most one per two px,
    each the bucket's longest so no spike is averaged away; and the
    points that are spikes (a frame over `SPIKE_MS` and half again the
    mean, so a machine slow all along is not one long row of spikes). A
    frame past `top_ms` stands at the top."""
    if not ms or width <= 0:
        return [], []
    spike = max(SPIKE_MS, SPIKE_OVER_MEAN * sum(ms) / len(ms))
    n = max(1, min(len(ms), int(width / 2)))
    per = len(ms) / n
    pts, spikes = [], []
    for i in range(n):
        worst = max(ms[int(i * per):max(int((i + 1) * per), int(i * per) + 1)])
        x = width * (i / (n - 1) if n > 1 else 0.5)
        y = height - min(worst, top_ms) / top_ms * height
        pts.append((x, y))
        if worst > spike:
            spikes.append(i)
    return pts, spikes


def _number(dl: Any, x: float, y: float, w: float, title: str, value: str, unit: str,
            colour: imgui.ImVec4, top: float) -> float:
    """A label over a large number with its unit beside it, in `w`; its height."""
    from . import ui
    h = put(dl, x, y, fit(title, "ui", TEXT_PX, w), "ui", TEXT_PX, ui.SOFT)
    uw = measure(unit, "ui", TEXT_PX).x if unit else 0.0
    px = fit_px(value, "num", top, w - uw - (TIGHT if unit else 0.0))
    ny = y + h + TIGHT
    nh = put(dl, x, ny, value, "num", px, colour)
    if unit:
        vw = measure(value, "num", px).x
        uh = measure(unit, "ui", TEXT_PX).y
        put(dl, x + vw + TIGHT, ny + nh - uh - px * 0.08, unit, "ui", TEXT_PX, ui.SOFT)
    return h + TIGHT + nh


def own_frames(panel) -> Any:
    """The panel process's own frame record (`frametimes.PanelFrames`), which
    its host handed the panel; None where the engine draws the panel."""
    return getattr(panel, "__dict__", {}).get("own_frames")


def old_words(own: Any, fr: dict | None) -> str:
    """Why the engine's frame times `fr` are not to be trusted now, in a panel
    process whose record is `own`: a running engine's change every frame, so
    ones that have stood still for `OLD_S` are old. Empty when they are live,
    or the panel is the engine's own."""
    if own is None:
        return ""
    fr = fr or {}
    s = own.engine.age((fr.get("mean_ms"), tuple((fr.get("ms") or ())[-3:])))
    if s < OLD_S:
        return ""
    return f"old: nothing new from the engine for {s:.0f} s"


def engine_card(panel, st: dict) -> None:
    """The engine's frame times; in a panel process named as the engine's,
    with a line when they are old (`old_words`)."""
    own = own_frames(panel)
    fr = st.get("frames")
    if own is None:
        frame_card(fr)
    else:
        old = old_words(own, fr)
        frame_card(fr, "Engine frame", "the engine's control loop", old, bool(old))


def panel_card(panel) -> None:
    """A panel process's own frame times, read in this process, and its worst
    frame of the last seconds with the part that took it."""
    own = own_frames(panel)
    if own is None:
        return
    worst = own.worst(1, SPAN_S)
    note, froze = "", False
    if worst:
        part = worst[0]["part"]
        note = f"in the worst, {part} took {worst[0]['parts'].get(part, 0.0):.0f} ms"
        froze = worst[0]["ms"] > FROZE_MS
    frame_card(own.times.read(), "Panel frame", "this panel's own loop", note, froze)


def frame_card(fr: dict | None, title: str = "Frame time", loop: str = "the control loop",
               note: str = "", bad: bool = False) -> None:
    """The mean frame time of `fr` (`FrameTimes.read`) and its jitter, the
    trace, the worst, and `note` under them, the card amber when it is `bad`;
    `loop` whose frames they are, for the hover."""
    from . import ui
    dl, x, y, w = _block()
    inner = w - 2 * PAD
    if not fr or not fr.get("ms"):
        words = f"{title.lower().removesuffix(' time')} times: {note or 'none measured yet'}"
        h = PAD + measure(words, "ui", TEXT_PX, inner).y + PAD
        card(dl, x, y, x + w, y + h, ui.CARD_EDGE)
        put(dl, x + PAD, y + PAD, words, "ui", TEXT_PX, ui.SOFT, inner)
        _advance(w, h)
        return
    jit = fr["sd_ms"] > JITTER_WARN_MS
    worst_bad = fr["worst_ms"] > SPIKE_MS
    num_h = measure("0", "ui", TEXT_PX).y + TIGHT + measure("0", "num", BIG_PX).y
    foot_l = f"last {fr['span_s']:.0f} s · dashed line {BUDGET_MS:.1f} ms"
    foot_r = f"worst {fr['worst_ms']:.0f} ms"
    lw, rw = measure(foot_l, "ui", TEXT_PX).x, measure(foot_r, "num", TEXT_PX).x
    one_line = lw + GAP + rw <= inner
    left_h = measure(foot_l, "ui", TEXT_PX, inner).y
    foot_h = left_h if one_line else left_h + TIGHT + measure(foot_r, "num", TEXT_PX).y
    note_h = TIGHT + measure(note, "ui", TEXT_PX, inner).y if note else 0.0
    h = PAD + num_h + GAP + TRACE_H + GAP + foot_h + note_h + PAD
    card(dl, x, y, x + w, y + h, ui.CAUTION if jit or bad else ui.CARD_EDGE)
    col_w = (inner - GAP) / 2
    yy = y + PAD
    _number(dl, x + PAD, yy, col_w, title, f"{fr['mean_ms']:.1f}", "ms", ui.TEXT, BIG_PX)
    _number(dl, x + PAD + col_w + GAP, yy, col_w, "Jitter ±1σ", f"{fr['sd_ms']:.1f}", "ms",
            ui.CAUTION_TEXT if jit else ui.TEXT, BIG_PX)
    yy += num_h + GAP
    tx0, tx1 = x + PAD, x + w - PAD
    dl.add_rect_filled(imgui.ImVec2(tx0, yy), imgui.ImVec2(tx1, yy + TRACE_H),
                       imgui.get_color_u32(imgui.Col_.window_bg), RADII["sm"])
    m = 4.0      # the trace's inset in its ground
    ih = TRACE_H - 2 * m
    top = trace_top(fr["mean_ms"])
    by = yy + m + ih - min(BUDGET_MS, top) / top * ih
    _dashes(dl, imgui.ImVec2(tx0 + m, by), imgui.ImVec2(tx1 - m, by), ui.u32(ui.FAINT))
    pts, spikes = trace_points(fr["ms"], tx1 - tx0 - 2 * m, ih, top)
    vs = [imgui.ImVec2(tx0 + m + px, yy + m + py) for px, py in pts]
    if len(vs) > 1:
        dl.add_polyline(vs, ui.u32(ui.TRACE), 2.0, 0)
    for i in spikes:
        dl.add_circle_filled(vs[i], SPIKE_DOT_R, ui.u32(ui.CAUTION))
    yy += TRACE_H + GAP
    put(dl, x + PAD, yy, foot_l, "ui", TEXT_PX, ui.SOFT, inner)
    ry = yy if one_line else yy + left_h + TIGHT
    put(dl, tx1 - rw, ry, foot_r, "num", TEXT_PX, ui.CAUTION_TEXT if worst_bad else ui.SOFT)
    if note:
        put(dl, x + PAD, yy + foot_h + TIGHT, note, "ui", TEXT_PX,
            ui.CAUTION_TEXT if bad else ui.SOFT, inner)
    _advance(w, h)
    if imgui.is_item_hovered():
        ui.tooltip(f"{loop}'s whole frames over the last {fr['span_s']:.1f} s "
                   f"({len(fr['ms'])} frames); a dot is a frame over {SPIKE_MS:.0f} ms and "
                   f"{SPIKE_OVER_MEAN:g}× the mean")


def _on_air(st: dict) -> dict | None:
    decks = st.get("gpu_decks") or []
    return next((d for d in decks if d.get("on_air")), None)


def gpu_ms(st: dict) -> float:
    """The deck on air's GPU cost this frame, ms: its nodes' medians summed."""
    d = _on_air(st)
    return float(sum((d or {}).get("ms", {}).values()))


def _small(dl: Any, x: float, y: float, w: float, h: float, title: str, value: str,
           subs: tuple[str, ...], colour: imgui.ImVec4, border: imgui.ImVec4 | None) -> None:
    from . import ui
    card(dl, x, y, x + w, y + h, border)
    inner = w - 2 * PAD
    yy = y + PAD + put(dl, x + PAD, y + PAD, fit(title, "ui", TEXT_PX, inner), "ui", TEXT_PX,
                       ui.SOFT)
    px = fit_px(value, "num", NUM_PX, inner)
    yy += put(dl, x + PAD, yy, value, "num", px, colour)
    sub = next((s for s in subs if measure(s, "ui", TEXT_PX).x <= inner), None)
    put(dl, x + PAD, yy, sub if sub is not None else fit(subs[-1], "ui", TEXT_PX, inner),
        "ui", TEXT_PX, ui.SOFT)


def small_cards(st: dict) -> None:
    """The rate, the GPU's share of a frame and the stalls: three cards
    abreast, or, where a card would be under `SMALL_MIN_W`, one card of three
    rows."""
    from . import ui
    fr = st.get("frames") or {}
    fps = fr.get("fps", 0.0)
    on = _on_air(st)
    share = gpu_ms(st) / BUDGET_MS
    timed = bool(on and on.get("ms"))
    hot = timed and share > GPU_WARN
    stall = st.get("stall")
    n = int((stall or {}).get("stalls", 0))
    bad = n > 0 or bool((stall or {}).get("error"))
    # (title, value, its words under it from longest to shortest, colour, border)
    cards = [
        ("Rate", f"{fps:.0f}" if fps else "—", ("fps",), ui.TEXT, None),
        ("GPU", f"{share * 100:.0f}%" if timed else "—",
         ("of a frame", "of frame", "frame") if timed else ("no timers", "none"),
         ui.CAUTION_TEXT if hot else ui.TEXT if timed else ui.SOFT, ui.CAUTION if hot else None),
        ("Stalls", str(n) if stall is not None else "—", ("over 2 s", "> 2 s"),
         ui.CAUTION_TEXT if bad else ui.TEXT, ui.CAUTION if bad else None),
    ]
    dl, x, y, w = _block()
    cw = (w - 2 * GAP) / 3
    line = measure("0", "ui", TEXT_PX).y
    if cw >= SMALL_MIN_W:
        h = PAD + line + measure("0", "num", NUM_PX).y + line + PAD
        for i, c in enumerate(cards):
            _small(dl, x + i * (cw + GAP), y, cw, h, *c)
        stall_rect = (x + 2 * (cw + GAP), y, x + w, y + h)
    else:
        row = max(line, measure("0", "num", ROW_NUM_PX).y)
        h = PAD + 3 * row + 2 * TIGHT + PAD
        border = next((c[4] for c in cards if c[4] is not None), None)
        card(dl, x, y, x + w, y + h, border)
        inner = w - 2 * PAD
        for i, (title, value, subs, colour, _b) in enumerate(cards):
            ry = y + PAD + i * (row + TIGHT)
            put(dl, x + PAD, ry + (row - line) / 2, title, "ui", TEXT_PX, ui.SOFT)
            unit = subs[0] if title == "Rate" and value != "—" else ""
            uw = measure(unit, "ui", TEXT_PX).x + TIGHT if unit else 0.0
            vw = measure(value, "num", ROW_NUM_PX).x
            put(dl, x + PAD + inner - uw - vw, ry, value, "num", ROW_NUM_PX, colour)
            if unit:
                put(dl, x + PAD + inner - uw + TIGHT, ry + (row - line) / 2, unit, "ui",
                    TEXT_PX, ui.SOFT)
        stall_rect = (x, y + PAD + 2 * (row + TIGHT), x + w, y + h)
    _advance(w, h)
    if imgui.is_mouse_hovering_rect(imgui.ImVec2(*stall_rect[:2]),
                                    imgui.ImVec2(*stall_rect[2:])) and imgui.is_window_hovered():
        ui.tooltip((stall or {}).get("line") or STALL_TIP)
    if stall is not None and stall.get("error"):
        _wide_line(stall["error"], ui.CAUTION_TEXT, ui.CAUTION)
    elif stall is not None and stall.get("line"):
        _wide_line(stall["line"], ui.CAUTION_TEXT, None)


VISION_TIP = ("Apple Vision finds the people on a Kinect v2's infrared. Its cost is a picture's, "
              "on the hardware it was put on. The Neural Engine's figure is its power over the last "
              "second: macOS keeps no busy share for it that a program can read without root, and its "
              "power is about 0 W idle. The GPU's is the share of the last second it was awake, "
              "and its power.")
ANE_NO_SHARE = "power: no busy share without root"


def vision_cards(v: dict) -> list[tuple[str, str, tuple[str, ...]]]:
    """The Vision card's three figures from the status read's ``vision``
    (`surface.status.vision`): (title, value, its words under it from
    longest to shortest). The tracker shown is the first one asked for, else
    the first listed."""
    ts = v.get("trackers") or []
    t = next((t for t in ts if t["wanted"]), ts[0] if ts else None)
    if t is None or not t["wanted"]:
        vis = ("Vision", "—", ("not asked: find people on a Kinect v2", "not asked"))
    elif t["said"] or not t["device"]:
        vis = ("Vision", "—", (t["said"] or "starting", "waiting"))
    else:
        vis = ("Vision", f"{t['ms']:.1f} ms",
               (f"{t['device']} · {t['rate']:.0f} /s · {t['role']}", f"{t['device']} · {t['rate']:.0f} /s",
                t["device"]))
    ane, gpu_w, busy = v.get("ane_w"), v.get("gpu_w"), v.get("gpu_busy")
    ne = ("Neural Engine", "—" if ane is None else f"{ane:.1f} W", (ANE_NO_SHARE, "power"))
    gw = "" if gpu_w is None else f" · {gpu_w:.1f} W"
    gpu = ("GPU", "—" if busy is None else f"{busy * 100:.0f}%", (f"busy{gw}", "busy"))
    return [vis, ne, gpu]


def vision_card(st: dict) -> None:
    """Apple Vision and the hardware it runs on (`vision_cards`): three small
    cards abreast, or stacked where one would be under `SMALL_MIN_W`; why
    the load is unknown under them. Nothing while no Kinect finds people."""
    from . import ui
    v = st.get("vision")
    if not v:
        return
    heading("Apple Vision", tip=VISION_TIP)
    cards = vision_cards(v)
    dl, x, y, w = _block()
    line = measure("0", "ui", TEXT_PX).y
    h = PAD + line + measure("0", "num", NUM_PX).y + line + PAD
    cw = (w - 2 * GAP) / 3
    if cw >= SMALL_MIN_W:
        for i, (title, value, subs) in enumerate(cards):
            _small(dl, x + i * (cw + GAP), y, cw, h, title, value, subs, ui.TEXT, None)
        _advance(w, h)
    else:
        for title, value, subs in cards:
            dl, x, y, w = _block()
            _small(dl, x, y, w, h, title, value, subs, ui.TEXT, None)
            _advance(w, h)
    if v.get("load_said"):
        _wide_line(v["load_said"], ui.SOFT, None)


def _wide_line(text: str, colour: imgui.ImVec4, border: imgui.ImVec4 | None) -> None:
    """One wrapped line on a card of its own, the pane's width."""
    dl, x, y, w = _block()
    inner = w - 2 * PAD
    h = PAD + measure(text, "ui", TEXT_PX, inner).y + PAD
    card(dl, x, y, x + w, y + h, border)
    put(dl, x + PAD, y + PAD, text, "ui", TEXT_PX, colour, inner)
    _advance(w, h)


def _legend(items: list[tuple[str, str, imgui.ImVec4]], x: float, y: float, inner: float,
            dl: Any | None) -> float:
    """The bar's legend: a swatch, a name and its ms per item, flowed onto
    lines across `inner`; its height (drawn when `dl` is given)."""
    from . import ui
    line = measure("0", "ui", TEXT_PX).y
    cx, cy = 0.0, 0.0
    for name, ms, colour in items:
        nw = measure(name, "ui", TEXT_PX).x
        mw = measure(ms, "num", TEXT_PX).x
        iw = SWATCH + TIGHT * 1.5 + nw + TIGHT * 1.5 + mw
        if cx > 0 and cx + iw > inner:
            cx, cy = 0.0, cy + line + TIGHT
        if dl is not None:
            sy = y + cy + (line - SWATCH) / 2
            dl.add_rect_filled(imgui.ImVec2(x + cx, sy), imgui.ImVec2(x + cx + SWATCH, sy + SWATCH),
                               ui.u32(colour), 2.0)
            tx = x + cx + SWATCH + TIGHT * 1.5
            put(dl, tx, y + cy, fit(name, "ui", TEXT_PX, inner - SWATCH - TIGHT * 3 - mw),
                "ui", TEXT_PX, ui.SOFT)
            put(dl, min(tx + nw + TIGHT * 1.5, x + inner - mw), y + cy, ms, "num", TEXT_PX,
                ui.TEXT)
        cx += iw + SPACE[3.5]
    return cy + line


def _deck_head(dl: Any | None, x: float, y: float, inner: float, word: str,
               ground: imgui.ImVec4, ink: imgui.ImVec4, titles: tuple[str, ...], right: str,
               right_role: str, right_colour: imgui.ImVec4) -> float:
    """A deck's line: its on-air or off-air chip, its name (the first of
    `titles` that fits), its cost at the far end — on a line of its own under
    them where no name fits beside it; its height (drawn when `dl` is given)."""
    from . import ui
    cs = chip_size(word)
    rw = measure(right, right_role, TEXT_PX).x if right else 0.0
    th = measure(titles[0], "bold", LEAD_PX).y
    h = max(cs.y, th)
    room = inner - cs.x - GAP
    beside = room - (rw + GAP if right else 0.0)
    title = next((t for t in titles if measure(t, "bold", LEAD_PX).x <= beside), None)
    under = title is None and bool(right)
    if under:
        title = next((t for t in titles if measure(t, "bold", LEAD_PX).x <= room), titles[-1])
    rh = measure(right, right_role, TEXT_PX).y if right else 0.0
    total = h + (TIGHT + rh if under else 0.0)
    if dl is None:
        return total
    chip(dl, x, y + (h - cs.y) / 2, word, ink, ground)
    put(dl, x + cs.x + GAP, y + (h - th) / 2,
        fit(title or titles[-1], "bold", LEAD_PX, room if under else beside), "bold", LEAD_PX,
        ui.TEXT)
    if right:
        ry = y + h + TIGHT if under else y + (h - rh) / 2
        put(dl, x + inner - rw, ry, right, right_role, TEXT_PX, right_colour)
    return total


def deck_card(st: dict) -> None:
    """The deck on air's GPU cost per node as a stacked bar with its legend;
    the deck off air's line; what the deck off air's draws raised, in red."""
    from . import ui
    decks = st.get("gpu_decks") or []
    on = next((d for d in decks if d.get("on_air")), None)
    off = next((d for d in decks if not d.get("on_air")), None)
    if on is None:
        return
    dl, x, y, w = _block()
    inner = w - 2 * PAD
    nodes = [(k, v) for k, v in on.get("ms", {}).items() if v >= 0.005]
    items = [(k, f"{v:.1f}", ui.SERIES[i % len(ui.SERIES)]) for i, (k, v) in enumerate(nodes)]
    errors = [] if off is None else [f"{off['deck']}: {e}" for e in off.get("errors", ())]
    off_line = ""
    if off is not None:
        off_ms = sum(off.get("ms", {}).values())
        off_line = (f"{off_ms:.1f} ms" if off.get("draws") and off.get("ms")
                    else "draws nothing" if not off.get("draws") else off.get("note") or "")
    note = "" if nodes else (on.get("note") or "not timed yet")
    deck = on["deck"].capitalize() if on.get("deck") else ""
    on_titles = (f"{deck} GPU", deck, deck.replace("Deck ", "D")) if deck else ("GPU",)
    on_right = f"{gpu_ms(st):.1f} ms" if nodes else ""
    off_role = "num" if off_line.endswith(" ms") else "ui"
    off_titles = ((off["deck"].capitalize(), off["deck"].capitalize().replace("Deck ", "D"))
                  if off is not None else ("",))
    on_h = _deck_head(None, 0, 0, inner, "ON AIR", ui.RED, ui.TEXT, on_titles, on_right, "num",
                      ui.TEXT)
    off_h = _deck_head(None, 0, 0, inner, "OFF AIR", ui.CARD_TRACK, ui.TEXT, off_titles,
                       off_line, off_role, ui.SOFT)
    h = PAD + on_h + GAP
    h += (BAR_H + GAP + _legend(items, 0, 0, inner, None)) if nodes else \
        measure(note, "ui", TEXT_PX, inner).y
    if off is not None:
        h += GAP + 1 + GAP + off_h
    for e in errors:
        h += TIGHT + measure(e, "ui", TEXT_PX, inner).y
    h += PAD
    card(dl, x, y, x + w, y + h, ui.BAD if errors else None)
    yy = y + PAD
    _deck_head(dl, x + PAD, yy, inner, "ON AIR", ui.RED, ui.TEXT, on_titles, on_right, "num",
               ui.TEXT)
    yy += on_h + GAP
    if nodes:
        bx0, bx1 = x + PAD, x + PAD + inner
        dl.add_rect_filled(imgui.ImVec2(bx0, yy), imgui.ImVec2(bx1, yy + BAR_H),
                           ui.u32(ui.CARD_TRACK), RADII["sm"])
        cx = bx0
        for (_k, v), (_n, _s, colour) in zip(nodes, items):
            pw = min(v / BUDGET_MS * inner, bx1 - cx)
            if pw <= 0:
                break
            dl.add_rect_filled(imgui.ImVec2(cx, yy), imgui.ImVec2(cx + pw, yy + BAR_H),
                               ui.u32(colour))
            cx += pw
            if cx < bx1 - 1:
                dl.add_line(imgui.ImVec2(cx, yy), imgui.ImVec2(cx, yy + BAR_H),
                            ui.u32(ui.CARD), 2.0)
        yy += BAR_H + GAP
        yy += _legend(items, x + PAD, yy, inner, dl)
    else:
        yy += put(dl, x + PAD, yy, note, "ui", TEXT_PX, ui.SOFT, inner)
    if off is not None:
        yy += GAP
        dl.add_line(imgui.ImVec2(x + PAD, yy), imgui.ImVec2(x + w - PAD, yy),
                    ui.u32(ui.CARD_TRACK), 1.0)
        yy += 1 + GAP
        _deck_head(dl, x + PAD, yy, inner, "OFF AIR", ui.CARD_TRACK, ui.TEXT, off_titles,
                   off_line, off_role, ui.TEXT if off_role == "num" else ui.SOFT)
        yy += off_h
    for e in errors:
        yy += TIGHT
        yy += put(dl, x + PAD, yy, e, "ui", TEXT_PX, ui.BAD_TEXT, inner)
    _advance(w, h)


def panel_cost(panel) -> None:
    """The panel's own cost — GRAPH's draw, the side pane's sections, the
    thumbnails — under a fold, closed until opened."""
    from . import ui, ui_graph, ui_pane
    graph_ms = ui_graph.timing_line(panel)
    thumbs = ui_graph.thumbnail_line(panel)
    if not (graph_ms or thumbs):
        return
    if imgui.tree_node("Panel cost##system.cost"):
        lines = [graph_ms] if graph_ms else []
        pane_ms = ui_pane.timing_line(panel) if graph_ms else ""
        if pane_ms:
            lines.append(ui.fit_text(pane_ms, imgui.get_content_region_avail().x))
        if thumbs:
            lines.append(thumbs)
        imgui.push_text_wrap_pos(0.0)
        for s in lines:
            said(s, ui.SOFT)
            imgui.text_colored(ui.SOFT, s)
        imgui.pop_text_wrap_pos()
        imgui.tree_pop()
    imgui.dummy(imgui.ImVec2(0, TIGHT))


# ---- devices ----

@dataclass
class Tile:
    """A device as its tile draws it: `state` is ``live``, ``lost``,
    ``error``, ``off`` or ``missing`` (wanted by the patch, not set up
    here), or ``other`` for a status the registry says in its own word;
    `word` the chip's; `why` an error's reason; `waits` what the loaded
    patch waits for on it; `analyzers` the analyzers listening to it."""

    role: str
    kind: str
    state: str
    word: str
    last: str = ""
    why: str = ""
    waits: str = ""
    analyzers: list[Tile] = field(default_factory=list)


STATE_RANK = {"error": 0, "lost": 0, "other": 1, "live": 1, "missing": 2, "off": 3}


def state_of(status: str) -> tuple[str, str, str]:
    """A registry status as (state, chip word, why)."""
    if status == "connected":
        return "live", "live", ""
    if status in ("lost", "off"):
        return status, status, ""
    if status.startswith("error"):
        return "error", "error", status.partition(":")[2].strip()
    return "other", status, ""


def _kind_words(words: str, sources: int) -> str:
    return f"{words} · {sources} source{'' if sources == 1 else 's'}" if sources else words


def tiles(st: dict) -> list[Tile]:
    """The devices as tiles (`status.read`'s ``device_rows`` and ``wanted_rows``):
    analyzers inside the tile of the source they listen to; a device the
    patch wants and no entry names, a ``missing`` tile; broken ones first,
    off ones last, the list's order otherwise."""
    rows = st.get("device_rows") or []
    wanted = {w["role"]: w for w in st.get("wanted_rows") or []}
    out: list[Tile] = []
    by_role: dict[str, Tile] = {}
    for r in rows:
        state, word, why = state_of(r["status"])
        t = Tile(r["role"], _kind_words(r["words"], r["sources"]), state, word,
                 r["last"].replace("  ·  ", " · "), why)
        w = wanted.get(r["role"])
        if w is not None:
            t.waits = f"the patch waits: {w['count']}"
        if r.get("under") and r["under"] in by_role:
            by_role[r["under"]].analyzers.append(t)
            continue
        by_role[r["role"]] = t
        out.append(t)
    for role, w in wanted.items():
        if role not in by_role and w["state"] == "missing":
            out.append(Tile(role, "wanted by the patch", "missing", "missing",
                            f"{w['words']} · {w['count']} wait"))
    return sorted(out, key=lambda t: STATE_RANK.get(t.state, 1))


def _style(state: str) -> tuple[imgui.ImVec4, imgui.ImVec4, imgui.ImVec4 | None, float]:
    """A state's chip words, chip ground, border and brightness."""
    from . import ui
    return {
        "live": (ui.GOOD, ui.GOOD_BG, ui.CARD_EDGE, 1.0),
        "lost": (ui.CAUTION_TEXT, ui.CAUTION_BG, ui.CAUTION, 1.0),
        "error": (ui.BAD_TEXT, ui.BAD_BG, ui.BAD, 1.0),
        "missing": (ui.CAUTION_TEXT, ui.CAUTION_BG, ui.CAUTION, 1.0),
        "off": (ui.SOFT, ui.CARD_TRACK, None, FADE),
    }.get(state, (ui.TEXT, ui.CARD_TRACK, ui.CARD_EDGE, 1.0))


def _tile_lines(t: Tile) -> list[tuple[str, str, float, str]]:
    """A tile's lines under its role: (text, role, px, tone) each, tone
    ``soft``, ``text``, ``bad`` or ``caution``."""
    out = [(t.kind, "ui", TEXT_PX, "soft")]
    if t.why:
        out.append((t.why, "ui", TEXT_PX, "bad"))
    if t.last:
        out.append((t.last, "ui", TEXT_PX, "text"))
    if t.waits:
        out.append((t.waits, "ui", TEXT_PX, "caution"))
    return out


def _sub_h(a: Tile, inner: float) -> float:
    h = max(measure(a.role, "bold", TEXT_PX).y, chip_size(a.word).y)
    for s in (a.why, a.last):
        if s:
            h += TIGHT + measure(s, "ui", TEXT_PX, inner).y
    return h


def tile_height(t: Tile, w: float) -> float:
    inner = w - 2 * PAD
    h = PAD + max(measure(t.role, "bold", ROLE_PX).y, chip_size(t.word).y)
    for text, role, px, _ in _tile_lines(t):
        h += TIGHT + measure(text, role, px, inner).y
    for a in t.analyzers:
        h += GAP + 1 + GAP + _sub_h(a, inner)
    return h + PAD


def _tone(tone: str) -> imgui.ImVec4:
    from . import ui
    return {"soft": ui.SOFT, "bad": ui.BAD_TEXT, "caution": ui.CAUTION_TEXT}.get(tone, ui.TEXT)


def draw_tile(dl: Any, t: Tile, x: float, y: float, w: float, h: float) -> None:
    from . import ui
    ink, ground, border, k = _style(t.state)
    card(dl, x, y, x + w, y + h, border, dashed=t.state == "missing", alpha=1.0)
    inner = w - 2 * PAD
    cs = chip_size(t.word)
    rh = max(measure(t.role, "bold", ROLE_PX).y, cs.y)
    room = inner - cs.x - TIGHT * 2
    put(dl, x + PAD, y + PAD + (rh - measure(t.role, "bold", ROLE_PX).y) / 2,
        fit(t.role, "bold", ROLE_PX, room), "bold", ROLE_PX, faded(ui.TEXT, k))
    chip(dl, x + w - PAD - cs.x, y + PAD + (rh - cs.y) / 2, t.word, ink, ground, k)
    yy = y + PAD + rh
    for text, role, px, tone in _tile_lines(t):
        yy += TIGHT
        yy += put(dl, x + PAD, yy, text, role, px, faded(_tone(tone), k), inner)
    for a in t.analyzers:
        yy += GAP
        dl.add_line(imgui.ImVec2(x + PAD, yy), imgui.ImVec2(x + w - PAD, yy),
                    ui.u32(ui.CARD_TRACK), 1.0)
        yy += 1 + GAP
        a_ink, a_ground, _b, ak = _style(a.state)
        acs = chip_size(a.word)
        ah = max(measure(a.role, "bold", TEXT_PX).y, acs.y)
        name = f"↳ {a.role}"
        put(dl, x + PAD, yy + (ah - measure(name, "bold", TEXT_PX).y) / 2,
            fit(name, "bold", TEXT_PX, inner - acs.x - TIGHT * 2), "bold", TEXT_PX,
            faded(ui.TEXT, k * ak))
        chip(dl, x + w - PAD - acs.x, yy + (ah - acs.y) / 2, a.word, a_ink, a_ground, k * ak)
        yy += ah
        for s, tone in ((a.why, "bad"), (a.last, "text")):
            if s:
                yy += TIGHT
                yy += put(dl, x + PAD, yy, s, "ui", TEXT_PX, faded(_tone(tone), k * ak), inner)


def devices(st: dict) -> None:
    """The DEVICES heading and a tile per device (`tiles`), or why there are none."""
    from . import ui
    rows = st.get("device_rows")
    ts = tiles(st) if rows is not None else []
    live = sum(1 for t in ts if t.state == "live")
    heading("Devices", f"{live} of {len(ts)} live" if ts else "")
    if rows is None:
        _plain(NO_REGISTRY)
        return
    if not st.get("listed"):
        _plain(NO_DEVICES)
    if not ts:
        return
    dl, x, y, w = _block()
    cols = 2 if w >= TWO_COLUMNS_W else 1
    tw = (w - GAP * (cols - 1)) / cols
    yy = y
    for i in range(0, len(ts), cols):
        row = ts[i:i + cols]
        rh = max(tile_height(t, tw) for t in row)
        for j, t in enumerate(row):
            draw_tile(dl, t, x + j * (tw + GAP), yy, tw, rh)
        yy += rh + GAP
    _advance(w, yy - GAP - y)
    del ui


def _plain(text: str, colour: imgui.ImVec4 | None = None) -> None:
    """A line of the section's own words, wrapped, at the card size."""
    from . import ui
    col = ui.SOFT if colour is None else colour
    dl, x, y, w = _block()
    h = put(dl, x, y, text, "ui", TEXT_PX, col, w)
    _advance(w, h)


# ---- outputs ----

PUBLISH_KINDS = {"syphon": "Syphon out", "ndi": "NDI out"}


def outputs(panel, st: dict) -> None:
    """A card per output published out — its name, kind and rate, or its
    error on a red border — and the media mixer's sound."""
    from . import ui, ui_media
    rows = st.get("publish_rows") or []
    sound, warn = ui_media.mixer_line(panel)
    heading("Outputs")
    if not rows and not sound:
        _plain("nothing is published (Syphon, NDI)")
        return
    for r in rows:
        dl, x, y, w = _block()
        inner = w - 2 * PAD
        bad = bool(r["error"])
        right = "error" if bad else f"{r['fps']:.0f} fps"
        rw = measure(right, "num", LEAD_PX).x
        kind = PUBLISH_KINDS.get(r["kind"]) or str(r["kind"])
        sub = kind if bad else f"{kind} · readback {r['readback_ms']:.1f} ms"
        name_h = measure(r["name"], "bold", LEAD_PX).y
        h = PAD + name_h + TIGHT + measure(sub, "ui", TEXT_PX, inner).y
        if bad:
            h += TIGHT + measure(r["error"], "ui", TEXT_PX, inner).y
        h += PAD
        card(dl, x, y, x + w, y + h, ui.BAD if bad else None)
        put(dl, x + PAD, y + PAD, fit(r["name"], "bold", LEAD_PX, inner - rw - GAP), "bold",
            LEAD_PX, ui.TEXT)
        put(dl, x + w - PAD - rw, y + PAD, right, "num", LEAD_PX,
            ui.BAD_TEXT if bad else ui.GOOD)
        yy = y + PAD + name_h + TIGHT
        yy += put(dl, x + PAD, yy, sub, "ui", TEXT_PX, ui.SOFT, inner)
        if bad:
            put(dl, x + PAD, yy + TIGHT, r["error"], "ui", TEXT_PX, ui.BAD_TEXT, inner)
        _advance(w, h)
    if sound:
        _wide_line(sound, ui.CAUTION_TEXT if warn else ui.TEXT, ui.CAUTION if warn else None)


# ---- the MIDI desk ----

def learn_banner(panel) -> None:
    """The learn as a banner: amber while one is armed, with what it waits
    for; a refusal in amber; what the last one did, plain."""
    from . import ui
    s = panel._learn_said()
    if s is None:
        return
    refused, learning, last = s["refused"], s["learning"], s["last"]
    if learning and not (refused and last):
        title, body, hot = f"Learning: {learning}", panel._learn_hint(), True
    elif last and refused:
        title = "Learn refused"
        body = f"{last}" + (f" — still learning {learning}" if learning else "")
        hot = True
    elif last:
        title, body, hot = "Learn", last, False
    else:
        return
    dl, x, y, w = _block()
    inner = w - 2 * PAD
    h = PAD + measure(title, "bold", LEAD_PX, inner).y + TIGHT \
        + measure(body, "ui", TEXT_PX, inner).y + PAD
    if hot:
        card(dl, x, y, x + w, y + h, ui.CAUTION, fill=ui.CAUTION_BG)
    else:
        card(dl, x, y, x + w, y + h)
    yy = y + PAD + put(dl, x + PAD, y + PAD, title, "bold", LEAD_PX,
                       ui.CAUTION_TEXT if hot else ui.TEXT, inner)
    put(dl, x + PAD, yy + TIGHT, body, "ui", TEXT_PX, ui.TEXT, inner)
    _advance(w, h)
    if imgui.is_item_hovered():
        ui.tooltip(LEARN_TIP)


def presses(st: dict) -> None:
    """The desk's last presses as rows, newest first: the control, what it did."""
    from . import ui
    rows = (st.get("desk_rows") or [])[:RECENT_PRESSES]
    for r in rows:
        dl, x, y, w = _block()
        inner = w - 2 * PAD
        lh = measure(r["control"], "bold", TEXT_PX).y
        h = SPACE[2] * 2 + lh
        card(dl, x, y, x + w, y + h, fill=ui.CARD)
        cw = min(measure(r["control"], "bold", TEXT_PX).x, inner * 0.45)
        put(dl, x + PAD, y + SPACE[2], fit(r["control"], "bold", TEXT_PX, cw), "bold", TEXT_PX,
            ui.TEXT)
        what = fit(r["what"], "ui", TEXT_PX, inner - cw - GAP)
        put(dl, x + w - PAD - measure(what, "ui", TEXT_PX).x, y + SPACE[2], what, "ui",
            TEXT_PX, ui.SOFT)
        imgui.dummy(imgui.ImVec2(w, h))
        if imgui.is_item_hovered():
            ui.tooltip(f"{r['when']}  {r['control']}: {r['what']}  [{r['layer']} layer]")
    if rows:
        imgui.dummy(imgui.ImVec2(0, TIGHT))


def desk_log(st: dict) -> None:
    """The whole desk log, newest first, under a fold closed until opened."""
    from . import ui
    lines = st.get("desk_log") or []
    if not lines:
        return
    opened = imgui.tree_node(f"desk log — the last {len(lines)} presses##desklog")
    if imgui.is_item_hovered():
        ui.tooltip("each press on the desk: the control, what it did, and the layer it was "
                   "read on (both: the same on either layer)")
    if opened:
        imgui.push_text_wrap_pos(0.0)
        for s in lines:
            said(s, ui.SOFT)
            imgui.text_colored(ui.SOFT, s)
        imgui.pop_text_wrap_pos()
        imgui.tree_pop()


def midi(panel, st: dict) -> None:
    from . import ui_client
    c = ui_client.of(panel)
    heading("MIDI desk", tip=LEARN_TIP)
    if c is None:
        return
    if c.describe("desk.slew") is not None:   # knob smoothing (a registry with no table lacks it)
        panel._row("desk.slew")
        imgui.dummy(imgui.ImVec2(0, TIGHT))
    learn_banner(panel)
    presses(st)
    desk_log(st)


# ---- the gamepad ----

PAD_FEEL_W = 220.0   # the sticks' feel plot (ui_feel), px at most, beside its knobs


def gamepad(panel) -> None:
    """The sticks' feel (a spring's loadable patch beside it) and its two
    knobs, the feel's shape over the feel working live beside them, as tall
    as they are (`ui_feel`)."""
    from . import ui, ui_client, ui_feel
    c = ui_client.of(panel)
    if c is None or c.describe("desk.pad.feel") is None:  # routing._register_pad_feel
        return
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    heading("Gamepad")
    said_feel = c.feel("axis")
    feel = Motion(**said_feel) if said_feel is not None else None
    plotted = feel is not None and feel.on
    sp = imgui.get_style().item_spacing.x
    avail = imgui.get_content_region_avail().x
    plot_w = min(PAD_FEEL_W, avail * 0.4)
    ctl = (avail - plot_w - sp - ui.LABEL_W
           if plotted else -1)          # a control's width, after its label
    mode = panel._view("desk.pad.feel").text()
    spring = c.view("desk.pad.spring")
    imgui.begin_group()
    if mode == "spring" and feel is not None and spring is not None:
        feel_w = max(ctl * 0.45, 60.0)
        panel._row("desk.pad.feel", feel_w)
        imgui.same_line()
        # its loadable patches drawn as their curves
        picked = ui_feel.spring_picker("##desk.pad.spring", feel, ctl - feel_w - sp)
        panel._tip(spring)
        panel._ctx(spring)
        if picked is not None:
            panel._choose(spring, spring.names.index(picked))
    else:
        panel._row("desk.pad.feel", ctl)
    for k in {"follow": ("attack", "release"),
              "spring": ("duration", "bounce")}.get(mode, ()):
        panel._row(f"desk.pad.{k}", ctl)
    imgui.end_group()
    if plotted:
        imgui.same_line()
        panel._pad_feel_plot(feel, plot_w, imgui.get_item_rect_size().y)


# ---- setup and files ----

def launch(panel, lines: dict | None) -> None:
    """What a launch opens on this Mac, as a drop-down under its words
    (``##library.launch``): the library's `launch` as the `lines` read has
    it, a pick the ``launch_opens`` verb, which takes hold at the next
    launch."""
    from . import ui, ui_fields, ui_kit, ui_loadable
    from .libraryspec import LAUNCH_OPENS as LAUNCH_VALUES
    from .libraryspec import LOADABLE
    from .surface import Command
    if lines is None or lines.get("launch") not in LAUNCH_VALUES:
        return
    cur = LAUNCH_VALUES.index(lines["launch"])
    said(LAUNCH_LABEL, ui.SOFT)
    imgui.text_colored(ui.SOFT, LAUNCH_LABEL)
    if imgui.is_item_hovered():
        ui.tooltip(LAUNCH_TIP)
    got = None
    if ui_kit.ready():
        k = ui_kit.begin(panel)
        w = min(LAUNCH_W, imgui.get_content_region_avail().x)
        fh = imgui.get_frame_height()
        x, y, _, _ = ui_kit.block(fh)
        with ui_kit.mod("uictx").chrome(k):
            got = ui_fields.choice(panel, k, "library.launch", (x, y, w, fh),
                                   list(LAUNCH_WORDS), cur, LAUNCH_TIP)
        ui_kit.end_block((x, y, w, fh))
    else:
        imgui.set_next_item_width(min(LAUNCH_W, imgui.get_content_region_avail().x))
        changed, i = imgui.combo("##library.launch", cur, list(LAUNCH_WORDS))
        if imgui.is_item_hovered():
            ui.tooltip(LAUNCH_TIP)
        got = i if changed else None
    said(LAUNCH_WORDS[cur], ui.TEXT)
    if got is not None and got != cur:
        ui_loadable._send(panel, Command("launch_opens", LOADABLE, {"opens": LAUNCH_VALUES[got]}),
                          f"a launch opens {LAUNCH_WORDS[got]}")


def setup(panel, st: dict) -> None:
    """A fold closed until opened, titled with the hot reload's state: the
    switches, Restart, where the library is (a missing one is a loud line
    instead), what a launch opens, a meta controller save that failed, the
    panel process's line (a crashed one is a loud line instead) and config's
    notes."""
    from . import navtable, ui, ui_client, ui_knob_lab, ui_nav
    rel = st.get("reload")
    title = "Setup & files" + (f" · hot reload {rel['status'] or 'watching'}"
                               if rel is not None else "")
    if not imgui.collapsing_header(f"{ui.fit_text(title, imgui.get_content_region_avail().x - 40)}"
                                   "###system.setup"):
        return
    ui_nav.check(panel, "ui.cheatsheet")
    ui.beside(ui.check_w(navtable.TARGETS["ui.desk"].label))
    ui_nav.check(panel, "ui.desk")
    ui_nav.check(panel, "ui.pad_diagram")
    ui.beside(110)
    ui_nav.combo(panel, "ui.pad_view", width=110)
    ui_knob_lab.switch(panel)
    ui.beside(ui.chip_w("Restart process"))
    panel._button("app.restart", "Restart process", small=True)
    c = ui_client.of(panel)
    lines = c.lines() if c is not None else None
    launch(panel, lines)
    imgui.push_text_wrap_pos(0.0)
    for text, bad in panel.library_lines():
        if bad:
            continue        # a loud line at the section's top
        said(text, ui.SOFT)
        imgui.text_colored(ui.SOFT, text)
        if imgui.is_item_hovered():
            ui.tooltip(MACHINE_TIP if text.startswith("machine:") else LIBRARY_TIP)
    if lines is not None and lines.get("meta"):
        said(lines["meta"], ui.RED)              # the meta controller's save failed
        imgui.text_colored(ui.RED, lines["meta"])
    for what, w in _programs(st):
        if w.get("mode") == "process" and not w.get("bad"):
            text = f"{what}: {w.get('line', '')}"   # a warning is a loud line instead
            said(text, ui.SOFT)
            imgui.text_colored(ui.SOFT, text)
    for note in panel.config_notes:
        said(note, ui.SOFT)
        imgui.text_colored(ui.SOFT, note)
    imgui.pop_text_wrap_pos()


# ---- the section ----

def page(panel, dt: float) -> None:
    """The SYSTEM section, top to bottom (see the module)."""
    st = _status(panel)
    loud(panel, st)
    from . import ui_actions, ui_computers
    ui_actions.section(panel)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    heading("Performance")
    engine_card(panel, st)
    panel_card(panel)
    small_cards(st)
    deck_card(st)
    panel_cost(panel)
    vision_card(st)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    devices(st)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    ui_computers.section(panel, st)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    outputs(panel, st)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    midi(panel, st)
    gamepad(panel)
    imgui.dummy(imgui.ImVec2(0, TIGHT))
    setup(panel, st)
