"""An analyzer's spectrogram: its live spectrum over the last `HIST_S` seconds
as a heat map, with every band laid over it.

Time runs across, log frequency up, magnitude in dB as a black → white → red
ramp. Each band is a translucent strip between its edges with its weighting
curve profiled along the right edge, so a band's extent reads against the
signal it listens to. The selected band is red with three drag lines: the
centre moves f, either edge lands where it is dragged and the other stays (f
and q both change, `drag_edge`). A left-drag box on the map sets the selected
band's f and q from its frequency extent (`fit_box`; the time extent is
ignored). A plain click selects the narrowest band under it.

Every write is the band's own param (`band.<id>.<i>.f` / `.q`), set as the side
pane's sliders set them, so a drag is a step on the analyzer's undo stack and
is saved with the show; a band a lane modulates is drawn and dragged at its
setting, not its modulated value. The open band is the panel's `Control.sel`.

The history is kept only while a pane draws it (`wanted`, `release`:
`Analyzer.show_history`). The heat map is a quad per cell, so the 240 × 256
history is max-pooled `POOL` × `POOL` before it is plotted: peaks survive and a
cell is about a pixel. The colormap is registered with implot once, by name.

The geometry (`fit_box`, `drag_edge`, `clamp_fq`, `band_under`, `pooled`) has
no drawing in it.
"""

from __future__ import annotations

import math

import numpy as np
from imgui_bundle import imgui, implot

from . import ui, undo
from .analyzer import F_HI, F_LO, HIST_S, Q_HI, Q_LO, centre_q, edges

PLOT_H = 136           # px
POOL = 2               # the heat map is max-pooled this much in both axes
PROFILE_W = 0.16       # the weighting curves' width along the right edge, of the plot
DB_LO, DB_HI = -90.0, -20.0   # the colour ramp's ends
CLICK_PX = 3.0         # a drag shorter than this is a click
MIN_OCT = 0.02         # a box (or an edge drag) narrower than this many octaves is a line
CMAP = "hyperspace"
# black ground through grey to white, red only for the top eighth (the peak
# zone, as the meters read it), so the map stays monochrome under the selected
# band's red; implot spaces the stops evenly
RAMP = np.array([
    (0.0, 0.0, 0.0, 1.0), (0.10, 0.10, 0.10, 1.0), (0.24, 0.24, 0.24, 1.0),
    (0.42, 0.42, 0.42, 1.0), (0.62, 0.62, 0.62, 1.0), (0.82, 0.82, 0.82, 1.0),
    (0.96, 0.96, 0.96, 1.0), (1.0, 43 / 255, 43 / 255, 1.0),
], dtype=np.float32)
TICKS = [20, 50, 100, 200, 500, 1000, 2000, 5000, 10000, 20000]
HINT = "box fits  ·  lines move  ·  click selects"
HINT_SHORT = "box  ·  lines  ·  click"       # a narrow plot's; hovered, it says `HINT`
STATE = "_spectrogram_state"


# ------------------------------------------------------------- geometry

def clamp_fq(f: float, q: float) -> tuple[float, float]:
    """Into the band params' ranges."""
    return (min(max(f, F_LO), F_HI), min(max(q, Q_LO), Q_HI))


def fit_box(f0: float, f1: float) -> tuple[float, float]:
    """The (f, q) whose edges are the box's frequency extent, either order. A box
    narrower than `MIN_OCT` octaves is a line: q pins at `Q_HI`. The result is
    clamped, so a box wider than `Q_LO` allows lands a band narrower than the box."""
    lo, hi = sorted((max(f0, 1e-3), max(f1, 1e-3)))
    if math.log2(hi / lo) < MIN_OCT:
        return clamp_fq(math.sqrt(lo * hi), Q_HI)
    return clamp_fq(*centre_q(lo, hi))


def drag_edge(fixed: float, which: str, f_new: float) -> tuple[float, float]:
    """One edge (`which`: "lo" or "hi") dragged to `f_new` while the other, at
    `fixed`, stays: the new (f, q). The moving edge is held to the band the
    centre and Q ranges allow with `fixed` as one edge, and to `MIN_OCT` from it,
    so dragging through `fixed` narrows the band and a drag past a limit leaves
    `fixed` where it was; dragging back restores the band."""
    sign = 1.0 if which == "hi" else -1.0
    e = math.log2(max(fixed, 1e-3))
    w_min = max(MIN_OCT, _width_oct(Q_HI))
    w_max = _width_oct(Q_LO)
    # the centre e + sign * w / 2 stays within F_LO..F_HI
    c0, c1 = (math.log2(F_LO) - e) * 2 * sign, (math.log2(F_HI) - e) * 2 * sign
    w_lo, w_hi = max(w_min, min(c0, c1)), min(w_max, max(c0, c1))
    w = sign * (math.log2(max(f_new, 1e-3)) - e)
    w = min(max(w, w_lo), max(w_hi, w_lo))
    moving = 2.0 ** (e + sign * w)
    lo, hi = sorted((fixed, moving))
    return clamp_fq(*centre_q(max(lo, 1e-3), max(hi, 1e-3)))


def _width_oct(q: float) -> float:
    """Octaves between the edges of a band of Q `q`."""
    return 2.0 * math.asinh(1.0 / (2.0 * q)) / math.log(2.0)


def band_under(specs: list[tuple[float, float]], f: float) -> int | None:
    """Index of the narrowest (lo, hi) containing `f`, or None."""
    hits = [(math.log2(hi / lo), i) for i, (lo, hi) in enumerate(specs) if lo <= f <= hi]
    return min(hits)[1] if hits else None


def pooled(spec: np.ndarray, k: int = POOL) -> np.ndarray:
    """Max-pool a [T, F] history k × k and turn it the way the heat map reads: rows
    are frequency, the top row the highest; columns are time."""
    T, F = spec.shape
    t, f = T // k, F // k
    m = spec[: t * k, : f * k].reshape(t, k, f, k).max(axis=(1, 3))
    return np.ascontiguousarray(m.T[::-1], dtype=np.float32)


def hint_for(room: float, measure) -> str:
    """The longest hint `measure` (text → px) fits in `room`, or none."""
    return next((h for h in (HINT, HINT_SHORT) if measure(h) <= room), "")


# ----------------------------------------------------- history lifetime

def _seen(panel) -> set:
    return panel.__dict__.setdefault("_history_seen", set())


def wanted(panel, lst) -> None:
    """Analyzer `lst`'s pane draws its spectrogram this frame: keep its history."""
    lst.chain.show_history = True
    _seen(panel).add(lst.id)


def release(panel, listed) -> None:
    """A frame's draw begins: every analyzer in `listed` whose pane did not draw its
    spectrogram in the last frame stops keeping its history."""
    seen = _seen(panel)
    for lst in listed:
        if lst.id not in seen:
            lst.chain.show_history = False
    seen.clear()


# ------------------------------------------------------------- drawing

def _state(panel) -> dict:
    return panel.__dict__.setdefault(STATE, {"box": None, "cmap": -1, "anchor": None})


def _context() -> None:
    """implot's context, made on first use."""
    if implot.get_current_context() is None:
        implot.create_context()


def _colormap(st: dict) -> int:
    if st["cmap"] < 0:
        st["cmap"] = implot.get_colormap_index(CMAP)
        if st["cmap"] < 0:
            st["cmap"] = implot.add_colormap(CMAP, RAMP, False)
    return st["cmap"]


def _fq(panel, lst, i: int) -> tuple[float, float]:
    """Band `i`'s setting (its base while modulated): where its handles sit."""
    reg = panel.reg
    return (float(reg[f"band.{lst.id}.{i}.f"].base), float(reg[f"band.{lst.id}.{i}.q"].base))


def apply_fq(panel, lst, i: int, f: float | None = None, q: float | None = None) -> None:
    """Write band `i`'s centre and/or Q through its params, as a slider's drag does."""
    undo.by_hand(True)
    if f is not None:
        panel.reg[f"band.{lst.id}.{i}.f"].set_value(f)
    if q is not None:
        panel.reg[f"band.{lst.id}.{i}.q"].set_value(q)


def draw(panel, lst, sel: int, select) -> None:
    """The spectrogram of analyzer `lst` with its bands and band `sel`'s handles.
    `select(i)` opens band `i`, called on a click."""
    _context()
    wanted(panel, lst)
    st, chain = _state(panel), lst.chain
    spec, freqs = chain.history()
    ly = np.log2(freqs)
    h = float(ly[1] - ly[0])                       # the log bin's height
    ylo, yhi = float(ly[0]) - h / 2, float(ly[-1]) + h / 2
    m = pooled(spec)
    grey = ui.LINE
    implot.push_style_color(implot.Col_.plot_bg, ui.u32(imgui.ImVec4(0, 0, 0, 1)))
    implot.push_style_color(implot.Col_.frame_bg, ui.u32(imgui.ImVec4(0, 0, 0, 0)))
    implot.push_style_color(implot.Col_.plot_border, ui.u32(grey))
    implot.push_style_color(implot.Col_.axis_text, ui.u32(ui.DIM))
    implot.push_style_color(implot.Col_.axis_tick, ui.u32(grey))
    implot.push_style_var(implot.StyleVar_.plot_padding, imgui.ImVec2(0, 0))
    implot.push_style_var(implot.StyleVar_.plot_border_size, 1)
    # implot's own least plot (200 px wide) is wider than the side pane's body can be
    implot.push_style_var(implot.StyleVar_.plot_min_size, imgui.ImVec2(1, 1))
    flags = (implot.Flags_.no_title | implot.Flags_.no_legend | implot.Flags_.no_menus
             | implot.Flags_.no_box_select | implot.Flags_.no_mouse_text)
    axis = (implot.AxisFlags_.lock | implot.AxisFlags_.no_grid_lines
            | implot.AxisFlags_.no_tick_marks | implot.AxisFlags_.no_highlight)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    if implot.begin_plot(f"##spectrogram.{lst.id}", imgui.ImVec2(-1, PLOT_H), flags):
        implot.setup_axes("", "", axis | implot.AxisFlags_.no_tick_labels, axis)
        implot.setup_axes_limits(-HIST_S, 0.0, ylo, yhi, imgui.Cond_.always)
        ticks = [t for t in TICKS if ylo <= math.log2(t) <= yhi]
        implot.setup_axis_ticks(
            implot.ImAxis_.y1, [math.log2(t) for t in ticks],
            [f"{t}" if t < 1000 else f"{t // 1000}k" for t in ticks],
        )
        implot.push_colormap(_colormap(st))
        implot.plot_heatmap("##spec", m, DB_LO, DB_HI, "",
                            implot.Point(-HIST_S, ylo), implot.Point(0.0, yhi))
        implot.pop_colormap()
        _overlays(panel, lst, sel, freqs, ly)
        busy = _handles(panel, lst, sel)
        _box(panel, lst, sel, busy, select)
        implot.end_plot()
    imgui.pop_font()
    implot.pop_style_var(3)
    implot.pop_style_color(5)


def _overlays(panel, lst, sel: int, freqs: np.ndarray, ly: np.ndarray) -> None:
    """Every band: a translucent strip between its edges and its weighting curve
    profiled along the right edge; the selected one red and on top."""
    chain = lst.chain
    dl = implot.get_plot_draw_list()
    pos, size = implot.get_plot_pos(), implot.get_plot_size()
    x0, x1 = pos.x, pos.x + size.x
    pw = size.x * PROFILE_W
    # the y axis is linear in log2 f: one pixel map for everything below, not a
    # plot_to_pixels call per point
    yb = implot.plot_to_pixels(implot.Point(0.0, float(ly[0]))).y
    ys = (implot.plot_to_pixels(implot.Point(0.0, float(ly[-1]))).y - yb) / float(ly[-1] - ly[0])
    lb = float(ly[0])

    def py(y):                                       # log2 f → pixel row
        return yb + (y - lb) * ys

    ypx = yb + (ly - lb) * ys
    implot.push_plot_clip_rect()
    hint = hint_for(size.x - 8, lambda s: imgui.calc_text_size(s).x)
    if hint:
        a = imgui.ImVec2(x0 + 1, pos.y + 1)
        b = imgui.ImVec2(x0 + imgui.calc_text_size(hint).x + 7, pos.y + ui.FONT_MICRO + 5)
        dl.add_rect_filled(a, b, ui.u32(imgui.ImVec4(0, 0, 0, 0.7)))
        dl.add_text(imgui.ImVec2(x0 + 4, pos.y + 2), ui.u32(ui.DIM), hint)
        if (hint != HINT and implot.is_plot_hovered() and not imgui.is_mouse_down(0)
                and imgui.is_mouse_hovering_rect(a, b, False)):
            ui.tooltip(HINT)
    for i in sorted(range(chain.n), key=lambda i: i == sel):
        on_sel = i == sel
        f, q = _fq(panel, lst, i)
        lo, hi = edges(f, q)
        y_hi, y_lo = py(math.log2(hi)), py(math.log2(lo))
        tone = ui.RED if on_sel else imgui.ImVec4(1, 1, 1, 1)
        fill = ui.u32(imgui.ImVec4(tone.x, tone.y, tone.z, 0.16 if on_sel else 0.07))
        line = ui.u32(imgui.ImVec4(tone.x, tone.y, tone.z, 0.9 if on_sel else 0.3))
        dl.add_rect_filled(imgui.ImVec2(x0, y_hi), imgui.ImVec2(x1, y_lo), fill)
        if not on_sel:                               # the selected band's edges are its handles
            dl.add_line(imgui.ImVec2(x0, y_hi), imgui.ImVec2(x1, y_hi), line)
            dl.add_line(imgui.ImVec2(x0, y_lo), imgui.ImVec2(x1, y_lo), line)
        # the curve: weight 1 reaches PROFILE_W into the plot from the right
        # (every other bin: 128 points is a pixel apart on this plot)
        w = chain.band_curve(i, freqs, f, q)
        on = np.nonzero(w > 1e-3)[0]
        if len(on):
            a, b = int(on[0]), int(on[-1]) + 1
            ks = list(range(a, b, 2)) + ([b - 1] if (b - 1 - a) % 2 else [])
            xs, yy = x1 - pw * w[ks], ypx[ks]
            pts: list[imgui.ImVec2Like] = [imgui.ImVec2(x1, float(ypx[a]))]
            pts += [imgui.ImVec2(float(x), float(y)) for x, y in zip(xs, yy)]
            pts.append(imgui.ImVec2(x1, float(ypx[b - 1])))
            dl.add_concave_poly_filled(
                pts, ui.u32(imgui.ImVec4(tone.x, tone.y, tone.z, 0.45 if on_sel else 0.22)))
            dl.add_polyline(pts, line, 1.0, 0)
        # the name at the centre, inside the left edge
        yc = min(max(py(math.log2(f)), pos.y + ui.FONT_MICRO * 1.5 + 6),
                 pos.y + size.y - ui.FONT_MICRO / 2 - 3)
        dl.add_text(imgui.ImVec2(x0 + 4, yc - ui.FONT_MICRO / 2 - 1),
                    ui.u32(ui.RED if on_sel else ui.DIM), chain.band_names[i])
    implot.pop_plot_clip_rect()


def _handles(panel, lst, sel: int) -> bool:
    """The selected band's three drag lines; True while any is hovered or held, so
    the box gesture stays out of their way."""
    f, q = _fq(panel, lst, sel)
    lo, hi = edges(f, q)
    busy = False
    thin = imgui.ImVec4(1.0, 43 / 255, 43 / 255, 0.9)
    changed, y, _, hov, held = implot.drag_line_y(
        0, math.log2(f), ui.RED, 2.0, implot.DragToolFlags_.no_fit, True, True, True)
    busy |= bool(hov or held)
    if changed:
        apply_fq(panel, lst, sel, f=clamp_fq(2.0 ** y, q)[0])
    st = _state(panel)
    holding = False
    for k, (which, fe) in enumerate((("lo", lo), ("hi", hi)), start=1):
        changed, y, _, hov, held = implot.drag_line_y(
            k, math.log2(fe), thin, 1.0, implot.DragToolFlags_.no_fit, True, True, True)
        busy |= bool(hov or held)
        if held or changed:
            holding = True
            anchor = st.get("anchor")
            if anchor is None or anchor[:3] != (lst.id, sel, which):
                anchor = st["anchor"] = (lst.id, sel, which, hi if which == "lo" else lo)
        if changed:
            apply_fq(panel, lst, sel, *drag_edge(anchor[3], which, 2.0 ** y))
    if not holding:
        st["anchor"] = None
    if busy:
        imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ns)
    return busy


def _box(panel, lst, sel: int, busy: bool, select) -> None:
    """Left-drag a rectangle: the selected band's f and q from its height; a click
    (no drag) opens the band under the cursor."""
    st = _state(panel)
    io = imgui.get_io()
    lim = implot.get_plot_limits()
    mouse = implot.get_plot_mouse_pos()
    if st["box"] is None:
        if implot.is_plot_hovered() and not busy and imgui.is_mouse_clicked(0):
            st["box"] = (mouse.x, mouse.y, io.mouse_pos.x, io.mouse_pos.y, lst.id, sel)
        return
    bx, by, px, py, ident, band = st["box"]
    if (ident, band) != (lst.id, sel):               # the pane moved to another analyzer or band
        st["box"] = None
        return
    x = min(max(mouse.x, lim.x.min), lim.x.max)
    y = min(max(mouse.y, lim.y.min), lim.y.max)
    if imgui.is_mouse_down(0):
        dl = implot.get_plot_draw_list()
        p0 = implot.plot_to_pixels(implot.Point(bx, by))
        p1 = implot.plot_to_pixels(implot.Point(x, y))
        implot.push_plot_clip_rect()
        dl.add_rect_filled(p0, p1, ui.u32(imgui.ImVec4(1, 1, 1, 0.08)))
        dl.add_rect(p0, p1, ui.u32(imgui.ImVec4(1.0, 43 / 255, 43 / 255, 0.8)))
        implot.pop_plot_clip_rect()
        return
    st["box"] = None
    moved = math.hypot(io.mouse_pos.x - px, io.mouse_pos.y - py)
    if moved < CLICK_PX or abs(y - by) < MIN_OCT:    # a click, or a drag along time only
        hit = band_under([edges(*_fq(panel, lst, i)) for i in range(lst.chain.n)], 2.0 ** by)
        if hit is not None:
            select(hit)
    else:                                             # the box's height is the band
        apply_fq(panel, lst, sel, *fit_box(2.0 ** by, 2.0 ** y))
