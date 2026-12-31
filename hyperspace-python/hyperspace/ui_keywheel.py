"""The key wheel: a `keys` modifier's twelve values, drawn round the octave.

C is at the top and the keys climb clockwise, a slice each in its own hue. How
far a slice is filled from the hub is its key's value: a drag in a slice sets
it, up to the rim for 1, and stays that slice's until it is let go. A
right-click in a slice is its param's own menu.

The pitch coming in is the needle. Its angle is the pitch itself, so it leans
toward the next slice as the note goes sharp or flat, and its length is how
loud the note is (the whole way out where the input has no loudness to read).
The slice it is in lights up, two of them where the output blends across the
edge. The hub names the note, how many cents it is off, and the value out.

The geometry (`angle`, `at`, `reach`, `named`) is pure; `draw` draws.
"""

from __future__ import annotations

import colorsys
import math

from imgui_bundle import imgui

from . import ui, ui_client, ui_fields
from .routespec import KEYS, NOTE_TOP, keys_at
from .surface import Command

SLICE = math.tau / len(KEYS)
GAP = 0.018            # radians left dark to each side of a slice
HUB = 0.36             # the hub's radius and the fill's, as shares of the ring's
RIM_W = 20.0           # px outside the ring, for the keys' names
SIZE_MAX = 340.0       # px across, at most
STATE = "_keywheel"    # the panel's: the slice a drag holds, and the one last under the mouse


# ---- geometry ----

def angle(key: float) -> float:
    """Screen radians of `key` semitones above C: C up, climbing clockwise."""
    return key * SLICE - math.pi / 2


def at(dx: float, dy: float, ring: float) -> int | None:
    """The slice under a point `dx`, `dy` from the centre; None in the hub or
    past the names."""
    if not HUB * ring <= math.hypot(dx, dy) <= ring + RIM_W:
        return None
    return round((math.atan2(dy, dx) + math.pi / 2) / SLICE) % len(KEYS)


def reach(dx: float, dy: float, ring: float) -> float:
    """The value a point `dx`, `dy` from the centre sets: 0 at the hub, 1 at the rim."""
    return min(max((math.hypot(dx, dy) / ring - HUB) / (1.0 - HUB), 0.0), 1.0)


def named(x: float) -> tuple[str, int] | None:
    """The note a pitch lane's reading is nearest to ("Eb4", C4 the middle C) and
    the cents it is off by; None while none sounds."""
    pitch = x * NOTE_TOP
    if pitch < 0.5:
        return None
    note = round(pitch)
    return f"{KEYS[note % 12][1]}{note // 12 - 1}", round(100 * (pitch - note))


# ---- drawing ----

def _hue(k: int, sat: float, val: float, alpha: float = 1.0) -> int:
    return ui.u32(imgui.ImVec4(*colorsys.hsv_to_rgb(k / len(KEYS), sat, val), alpha))


def _slice(dl, c, k: int, r0: float, r1: float, col: int) -> None:
    a0, a1 = angle(k - 0.5) + GAP, angle(k + 0.5) - GAP
    dl.path_arc_to(c, r1, a0, a1, 14)
    dl.path_arc_to(c, r0, a1, a0, 14)
    dl.path_fill_concave(col)


def _centred(dl, x: float, y: float, s: str, font: str, size: float, col) -> None:
    imgui.push_font(ui._FONTS[font], size)
    w = imgui.calc_text_size(s).x
    imgui.pop_font()
    ui_fields.text(dl, x - w / 2, y - size / 2, size, s, font, size, col)


def draw(panel, m: dict, blend: float) -> None:
    """Modifier `m`'s wheel (the routing read's `keys` row), centred in the room
    there is. `blend` is its param of that name."""
    st = panel.__dict__.setdefault(STATE, {"held": None, "under": 0})
    mid, room = m["id"], imgui.get_content_region_avail().x
    size = min(room, SIZE_MAX)
    o = imgui.get_cursor_screen_pos()
    c = imgui.ImVec2(o.x + room / 2, o.y + size / 2)
    ring = size / 2 - RIM_W
    hub, span = ring * HUB, ring * (1.0 - HUB)
    views = [panel._view(f"{mid}.{key}") for key, _ in KEYS]
    x = m["input"] if m["input"] is not None and math.isfinite(m["input"]) else 0.0
    lit = dict.fromkeys(range(len(KEYS)), 0.0)
    for k, share in keys_at(x, blend):
        lit[k] += share

    imgui.set_cursor_screen_pos(imgui.ImVec2(c.x - size / 2, o.y))
    imgui.invisible_button("##keywheel", imgui.ImVec2(size, size))
    mouse = imgui.get_io().mouse_pos
    dx, dy = mouse.x - c.x, mouse.y - c.y
    hovered = imgui.is_item_hovered()
    over = at(dx, dy, ring) if hovered else None
    if over is not None:
        st["under"] = over
    if imgui.is_item_activated():
        st["held"] = None if over is None else (mid, over)
    elif not imgui.is_item_active():
        st["held"] = None
    held = st["held"][1] if st["held"] is not None and st["held"][0] == mid else None
    under = views[st["under"]]
    if over is not None or not hovered:             # (the hub and the corners are no param's)
        panel._ctx(under)
    if over is not None:
        panel._learn_frame(under)
    client = ui_client.of(panel)
    if held is not None and client is not None:
        v = views[held]
        client.drag(v.id, Command("set", v.id, {"value": reach(dx, dy, ring)}), label=v.label)

    dl = imgui.get_window_draw_list()
    for k, ((_, name), v) in enumerate(zip(KEYS, views, strict=True)):
        base, on = float(v.base or 0.0), lit[k]
        hot = k == (held if held is not None else over)
        _slice(dl, c, k, hub, ring, _hue(k, 0.55, 0.17 + 0.05 * hot + 0.20 * on))
        if base > 0.004:
            _slice(dl, c, k, hub, hub + span * base, _hue(k, 0.72, 0.50 + 0.08 * hot + 0.42 * on))
        if v.modulated:                             # where what rides it has it now
            r = hub + span * v.eff_norm
            dl.path_arc_to(c, r, angle(k - 0.5) + GAP, angle(k + 0.5) - GAP, 14)
            dl.path_stroke(ui.u32(ui.TEXT), 2.0)
        if on > 0.0:
            dl.path_arc_to(c, ring + 2.0, angle(k - 0.5) + GAP, angle(k + 0.5) - GAP, 14)
            dl.path_stroke(_hue(k, 0.45, 1.0, on), 3.0)
        a = angle(k)
        r = ring + RIM_W * 0.6
        _centred(dl, c.x + r * math.cos(a), c.y + r * math.sin(a), name, "micro", ui.FONT_MICRO,
                 ui.TEXT if on > 0.0 or hot else ui.DIM)

    note = named(x)
    if note is not None:
        a = angle(x * NOTE_TOP % len(KEYS))
        loud = 1.0 if m.get("loud") is None else min(max(m["loud"], 0.0), 1.0)
        tip = hub + span * max(loud, 0.06)
        ux, uy = math.cos(a), math.sin(a)
        p0 = imgui.ImVec2(c.x + ux * hub, c.y + uy * hub)
        p1 = imgui.ImVec2(c.x + ux * tip, c.y + uy * tip)
        dl.add_line(p0, p1, ui.u32(imgui.ImVec4(0, 0, 0, 0.8)), 6.0)
        dl.add_line(p0, p1, ui.u32(ui.TEXT), 2.5)
        dl.add_circle_filled(p1, 7.0, ui.u32(imgui.ImVec4(0, 0, 0, 0.8)))
        dl.add_circle_filled(p1, 5.0, ui.u32(ui.TEXT))
    k = held if held is not None else over if note is None else None
    if k is not None:                               # the value under the hand
        lines = (KEYS[k][1], "", f"{float(views[k].base or 0.0):.2f}")
    elif note is not None:
        out = m["output"]
        cents = "in tune" if abs(note[1]) < 5 else f"{note[1]:+d} cents"
        lines = (note[0], cents, "–" if out is None or not math.isfinite(out) else f"{out:.2f}")
    else:
        lines = ("–", "", "")
    _centred(dl, c.x, c.y - 14, lines[0], "ui", 26.0, ui.TEXT if lines[0] != "–" else ui.FAINT)
    _centred(dl, c.x, c.y + 7, lines[1], "micro", ui.FONT_MICRO, ui.DIM)
    _centred(dl, c.x, c.y + 24, lines[2], "num", 13.0, ui.TEXT)
    imgui.set_cursor_screen_pos(o)
    imgui.dummy(imgui.ImVec2(room, size))
