"""An LFO's picture (lfo.py), drawn in its node's selection view.

An LFO is a node of the patch: added from the canvas picker, deleted on
the canvas, its knobs the node's param rows (`ui_graph._param_rows`). Above
those rows `view` draws what the knobs cannot say:

  1/4 · 120 bpm · out 0.62      what it is locked to — the rate in Hz, or
                                the division and the clock's tempo — and
                                its output now
  ┌────────────┐
  │ ∿∿  |•     │                two cycles of the shape at the current
  └────────────┘                depth, a hairline where the wave is now
                                and a dot at the live output

The scope draws the shape function sampled over a cycle rather than a
history: the wave is a closed form in the phase, so two cycles cost nothing
and the picture is exact at its samples. Random draws its held value as a flat line, which is
what the output is. The tempo it reads is ``tempo.bpm``, the meta
controller's one clock (`ui_tempo`, on GRAPH's head), through the panel's
client (`ui_client`), as is the LFO itself (`PanelClient.lfo`: its
settings, phase, output and its shape sampled over a cycle). A function over
the Panel, with no state of its own.
"""

from __future__ import annotations

from dataclasses import dataclass

from imgui_bundle import imgui

from . import ui, ui_client
from .modspec import LFO_REST as REST
from .modspec import LFO_SYNCS as SYNCS

SCOPE_W = 104.0       # the scope's least width, px; it takes the pane's width up to SCOPE_MAX_W
SCOPE_MAX_W = 260.0
SCOPE_H = 72.0
ROW_LABEL_W = 54.0    # the label column in a half-width cell: short labels
CYCLES = 2            # the scope shows this many
SAMPLES = 64          # per cycle
WAVE = imgui.ImVec4(0.92, 0.92, 0.92, 1.0)
BPM = "tempo.bpm"     # the tempo a division is locked to


@dataclass(frozen=True)
class Reading:
    """An LFO as the engine reads it (`PanelClient.lfo`), under the names an
    `lfo.LFO` gives them: `wave` its shape at `SAMPLES` points of a cycle
    and once more at its end, which `wave_at` reads back."""

    synced: bool
    sync: int
    rate: float
    depth: float
    x: float
    out: float
    wave: tuple[float, ...]

    def wave_at(self, x: float) -> float:
        last = len(self.wave) - 1
        return self.wave[min(max(round(x * last), 0), last)] if last >= 0 else 0.0


def reading(panel, nid: str) -> Reading | None:
    """LFO node `nid` as the panel's client reads it, or None: no LFO there."""
    client = ui_client.of(panel)
    got = client.lfo(nid, SAMPLES) if client is not None else None
    if got is None:
        return None
    return Reading(got["synced"], got["sync"], got["rate"], got["depth"], got["x"], got["out"],
                   tuple(got["wave"]))


def view(panel, nid: str) -> bool:
    """LFO node `nid`'s where line and scope, at the cursor, as wide as the
    room allows; False, drawing nothing, for no LFO there. The tempo a
    division is locked to is `BPM`'s base, as the panel's client reads it; a
    panel without the param leaves the bpm out."""
    lf = reading(panel, nid)
    if lf is None:
        return False
    client = ui_client.of(panel)
    bpm = client.base(BPM) if client is not None else None
    ui._micro(ui.fit_micro(where(lf, bpm), imgui.get_content_region_avail().x), ui.FAINT)
    scope(lf, max(SCOPE_W, min(SCOPE_MAX_W, imgui.get_content_region_avail().x)))
    return True


def where(lf, bpm: float | None) -> str:
    """What the LFO is locked to (at `bpm`, None: no tempo said), and its output now."""
    if lf.synced:
        lock = SYNCS[lf.sync] + (f" · {bpm:.0f} bpm" if bpm is not None else "")
    else:
        lock = f"{lf.rate:.2f} Hz"
    return f"{lock} · out {lf.out:.2f}"


def scope(lf, w: float = SCOPE_W, h: float = SCOPE_H) -> None:
    """Two cycles of the shape at the current depth, the phase as a
    hairline, the live output as a dot on it."""
    pos = imgui.get_cursor_screen_pos()
    dl = imgui.get_window_draw_list()
    x0, y0, x1, y1 = pos.x, pos.y, pos.x + w, pos.y + h
    dl.add_rect(imgui.ImVec2(x0, y0), imgui.ImVec2(x1, y1), ui.u32(ui.LINE))
    # the rest line, and one per cycle boundary
    ym = y0 + h * (1 - REST)
    dl.add_line(imgui.ImVec2(x0, ym), imgui.ImVec2(x1, ym), ui.u32(ui.LINE))
    for c in range(1, CYCLES):
        xc = x0 + w * c / CYCLES
        dl.add_line(imgui.ImVec2(xc, y0), imgui.ImVec2(xc, y1), ui.u32(ui.LINE))
    n = SAMPLES * CYCLES
    pts = []
    for j in range(n + 1):
        x = j / SAMPLES                      # in cycles
        u = REST + 0.5 * lf.depth * lf.wave_at(x % 1.0 if j < n else 1.0 - 1e-9)
        pts.append(imgui.ImVec2(x0 + w * j / n, y0 + 2 + (h - 4) * (1 - u)))
    dl.add_polyline(pts, ui.u32(WAVE), 1.2, 0)   # one call for the whole wave
    # the wave is at `x` in every cycle; the hairline sits in the last one
    hx = x0 + w * (CYCLES - 1 + lf.x) / CYCLES
    dl.add_line(imgui.ImVec2(hx, y0), imgui.ImVec2(hx, y1), ui.u32(ui.RED))
    dl.add_circle_filled(imgui.ImVec2(hx, y0 + 2 + (h - 4) * (1 - lf.out)), 3.0,
                         ui.u32(ui.RED))
    imgui.dummy(imgui.ImVec2(w, h))
    if imgui.is_item_hovered():
        ui.tooltip(f"two cycles of the shape at depth {lf.depth:.2f}; the red "
                   f"line is the phase now ({lf.x:.2f}), the dot the output "
                   f"({lf.out:.2f}). Rest is 0.5.")
