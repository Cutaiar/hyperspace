"""An analyzer's spectrogram: its live spectrum over the last seconds as a
heat map, with every band laid over it.

Time runs across, log frequency up, magnitude in dB as a black → white → red
ramp. Each band is a translucent strip between its edges with its weighting
curve profiled along the right edge, so a band's extent reads against the
signal it listens to. The selected band is red with three drag lines: the
centre moves f, either edge lands where it is dragged and the other stays (f
and q both change, `drag_edge`). A left-drag box on the map sets the selected
band's f and q from its frequency extent (`fit_box`; the time extent is
ignored). A plain click selects the narrowest band under it.

The page reads the engine through the panel's client (`ui_client`): the
history is the feed's ``spectrum@<id>``, the bands are the analyzer's lanes
(``lane@<id>:*``, by name), and each band's f, q and curve are the mirror's
bases of ``band.<id>.<i>.f`` / ``.q`` / ``.curve``, so a band a lane
modulates is drawn and dragged at its setting, not its modulated value
(`Bands`). Every write is a `set` of those params: a handle's drag one
`drag` gesture, a box one `send`, so each is one undo step on the
analyzer's stack, and the meta controller saves it. The open band is the panel's
`Control.sel`. The analyzer keeps its history only while a feed watches its
spectrum (`surface.streams`), so only while a pane draws it.

The heat map is a quad per cell, so the 240 × 256 history is max-pooled
`POOL` × `POOL` before it is plotted: peaks survive and a cell is about a
pixel. The colormap is registered with implot once, by name.

The geometry (`fit_box`, `drag_edge`, `clamp_fq`, `band_under`, `pooled`) has
no drawing in it; a band's own rules (its edges, ranges and curves) are
`bandshape`'s.
"""

from __future__ import annotations

import math

import numpy as np
from imgui_bundle import imgui, implot

from . import ui, ui_client
from .bandshape import F_HI, F_LO, Q_HI, Q_LO, centre_q, edges, weighting, width_oct
from .surface import Command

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
SPECTRUM = "spectrum@{}"     # the feed's id of an analyzer's history (`surface.streams`)
LANES = "lane@{}:*"          # …and of all its lanes, a band each, with their names
PARAM = "band.{}.{}.{}"      # a band's param, by analyzer, band and key
FIT = "fit {} to the box"    # a box's undo step, by the band's name
DRAG = "drag {}"             # …and a handle's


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
    w_min = max(MIN_OCT, width_oct(Q_HI))
    w_max = width_oct(Q_LO)
    # the centre e + sign * w / 2 stays within F_LO..F_HI
    c0, c1 = (math.log2(F_LO) - e) * 2 * sign, (math.log2(F_HI) - e) * 2 * sign
    w_lo, w_hi = max(w_min, min(c0, c1)), min(w_max, max(c0, c1))
    w = sign * (math.log2(max(f_new, 1e-3)) - e)
    w = min(max(w, w_lo), max(w_hi, w_lo))
    moving = 2.0 ** (e + sign * w)
    lo, hi = sorted((fixed, moving))
    return clamp_fq(*centre_q(max(lo, 1e-3), max(hi, 1e-3)))


def band_under(specs: list[tuple[float, float] | None], f: float) -> int | None:
    """Index of the narrowest (lo, hi) containing `f` (None: no band there), or None."""
    hits = [(math.log2(s[1] / s[0]), i) for i, s in enumerate(specs)
            if s is not None and s[0] <= f <= s[1]]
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


# ------------------------------------------------------------- reading

class Bands:
    """Analyzer `ident`'s bands as the client reads them this frame: their
    names (its lanes'), each band's setting and curve from the mirror, and
    the commands that write a band's f and q."""

    def __init__(self, client, ident: str):
        self.client, self.ident = client, ident
        got = client.entry(LANES.format(ident))
        self.names: list[str] = list(got["names"]) if got else []

    @property
    def n(self) -> int:
        return len(self.names)

    def pid(self, i: int, key: str) -> str:
        return PARAM.format(self.ident, i, key)

    def fq(self, i: int) -> tuple[float, float] | None:
        """Band `i`'s setting (its base while modulated): where its handles sit;
        None while the deck has no such band."""
        f, q = self.client.base(self.pid(i, "f")), self.client.base(self.pid(i, "q"))
        return None if f is None or q is None else (float(f), float(q))

    def edges(self, i: int) -> tuple[float, float] | None:
        got = self.fq(i)
        return None if got is None else edges(*got)

    def curve(self, i: int) -> int:
        """Band `i`'s weighting curve, an index into `bandshape.CURVES`."""
        c = self.client.base(self.pid(i, "curve"))
        return int(c) if c is not None else 0

    def name(self, i: int) -> str:
        return self.names[i] if 0 <= i < self.n else f"band {i + 1}"

    def sets(self, i: int, f: float | None = None, q: float | None = None) -> list[Command]:
        """The commands that write band `i`'s centre and/or Q, as its sliders do."""
        out = []
        if f is not None:
            out.append(Command("set", self.pid(i, "f"), {"value": float(f)}))
        if q is not None:
            out.append(Command("set", self.pid(i, "q"), {"value": float(q)}))
        return out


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


def draw(panel, ident: str, sel: int, select) -> None:
    """The spectrogram of analyzer `ident` with its bands and band `sel`'s
    handles. `select(i)` opens band `i`, called on a click."""
    client = ui_client.of(panel)
    got = client.entry(SPECTRUM.format(ident)) if client is not None else None
    if got is None:
        return
    _context()
    st, bands = _state(panel), Bands(client, ident)
    spec = np.asarray(got["db"], dtype=np.float32)
    freqs, span = np.asarray(got["freqs"], dtype=float), float(got["seconds"])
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
    if implot.begin_plot(f"##spectrogram.{ident}", imgui.ImVec2(-1, PLOT_H), flags):
        implot.setup_axes("", "", axis | implot.AxisFlags_.no_tick_labels, axis)
        implot.setup_axes_limits(-span, 0.0, ylo, yhi, imgui.Cond_.always)
        ticks = [t for t in TICKS if ylo <= math.log2(t) <= yhi]
        implot.setup_axis_ticks(
            implot.ImAxis_.y1, [math.log2(t) for t in ticks],
            [f"{t}" if t < 1000 else f"{t // 1000}k" for t in ticks],
        )
        implot.push_colormap(_colormap(st))
        implot.plot_heatmap("##spec", m, DB_LO, DB_HI, "",
                            implot.Point(-span, ylo), implot.Point(0.0, yhi))
        implot.pop_colormap()
        _overlays(bands, sel, freqs, ly)
        busy = _handles(panel, bands, sel)
        _box(panel, bands, sel, busy, select)
        implot.end_plot()
    imgui.pop_font()
    implot.pop_style_var(3)
    implot.pop_style_color(5)


def _overlays(bands: Bands, sel: int, freqs: np.ndarray, ly: np.ndarray) -> None:
    """Every band: a translucent strip between its edges and its weighting curve
    profiled along the right edge; the selected one red and on top."""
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
    for i in sorted(range(bands.n), key=lambda i: i == sel):
        got = bands.fq(i)
        if got is None:
            continue
        on_sel = i == sel
        f, q = got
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
        w = weighting(bands.curve(i), freqs, f, q)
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
                    ui.u32(ui.RED if on_sel else ui.DIM), bands.names[i])
    implot.pop_plot_clip_rect()


def _handles(panel, bands: Bands, sel: int) -> bool:
    """The selected band's three drag lines, each a `drag` gesture of its own;
    True while any is hovered or held, so the box gesture stays out of their way."""
    got = bands.fq(sel)
    if got is None:
        return False
    client, (f, q) = bands.client, got
    lo, hi = edges(f, q)
    busy = False
    thin = imgui.ImVec4(1.0, 43 / 255, 43 / 255, 0.9)
    key = f"spectrogram.{bands.ident}.{sel}"
    label = DRAG.format(bands.name(sel))
    changed, y, _, hov, held = implot.drag_line_y(
        0, math.log2(f), ui.RED, 2.0, implot.DragToolFlags_.no_fit, True, True, True)
    busy |= bool(hov or held)
    if changed:
        client.drag(f"{key}.centre", *bands.sets(sel, f=clamp_fq(2.0 ** y, q)[0]), label=label)
    st = _state(panel)
    holding = False
    for k, (which, fe) in enumerate((("lo", lo), ("hi", hi)), start=1):
        changed, y, _, hov, held = implot.drag_line_y(
            k, math.log2(fe), thin, 1.0, implot.DragToolFlags_.no_fit, True, True, True)
        busy |= bool(hov or held)
        if held or changed:
            holding = True
            anchor = st.get("anchor")
            if anchor is None or anchor[:3] != (bands.ident, sel, which):
                anchor = st["anchor"] = (bands.ident, sel, which, hi if which == "lo" else lo)
        if changed:
            client.drag(f"{key}.{which}", *bands.sets(sel, *drag_edge(anchor[3], which, 2.0 ** y)),
                        label=label)
    if not holding:
        st["anchor"] = None
    if busy:
        imgui.set_mouse_cursor(imgui.MouseCursor_.resize_ns)
    return busy


def _box(panel, bands: Bands, sel: int, busy: bool, select) -> None:
    """Left-drag a rectangle: the selected band's f and q from its height, one
    `send`; a click (no drag) opens the band under the cursor."""
    st = _state(panel)
    io = imgui.get_io()
    lim = implot.get_plot_limits()
    mouse = implot.get_plot_mouse_pos()
    if st["box"] is None:
        if implot.is_plot_hovered() and not busy and imgui.is_mouse_clicked(0):
            st["box"] = (mouse.x, mouse.y, io.mouse_pos.x, io.mouse_pos.y, bands.ident, sel)
        return
    bx, by, px, py, ident, band = st["box"]
    if (ident, band) != (bands.ident, sel):          # the pane moved to another analyzer or band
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
        hit = band_under([bands.edges(i) for i in range(bands.n)], 2.0 ** by)
        if hit is not None:
            select(hit)
    elif bands.fq(sel) is not None:                   # the box's height is the band
        bands.client.send(*bands.sets(sel, *fit_box(2.0 ** by, 2.0 ** y)),
                          label=FIT.format(bands.name(sel)))
