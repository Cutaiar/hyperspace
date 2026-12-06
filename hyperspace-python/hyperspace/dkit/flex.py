"""A measured single-line row (`Flow`), CSS flexbox on one line (`flex`) and
on as many lines as a row needs (`flex_wrap`).

The middle layer of the box model: built on `rect.Rect`, and built on by
`tree.py`. Re-exported by `box.py`.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .rect import Rect

# --------------------------------------------------------------------------
# a measured single-line row
# --------------------------------------------------------------------------

@dataclass
class _Cell:
    w: float
    h: float
    kind: str
    payload: tuple = ()


@dataclass
class Flow:
    """Collect items, measure, then place — in that order.

    The two-pass shape is the point: `width()` is answerable before anything
    is drawn, so a row can size a pill to its contents or centre itself in a
    box it did not choose.
    """
    gap: float = 0.0
    items: list = field(default_factory=list)

    def icon(self, name: str, size: float) -> Flow:
        self.items.append(_Cell(size, size, "icon", (name,)))
        return self

    def text(self, s: str, w: float, h: float, variant: str = "regular",
             size: float = 14.0, tabular: bool = False) -> Flow:
        self.items.append(_Cell(w, h, "text", (s, variant, size, tabular)))
        return self

    def space(self, w: float) -> Flow:
        self.items.append(_Cell(w, 0.0, "space"))
        return self

    def width(self) -> float:
        if not self.items:
            return 0.0
        return sum(i.w for i in self.items) + self.gap * (len(self.items) - 1)

    def height(self) -> float:
        return max((i.h for i in self.items), default=0.0)

    def place(self, into: Rect, ax: str = "start",
              ay: str = "center") -> list[tuple[_Cell, Rect]]:
        """Lay the row out inside `into`. Returns (cell, rect) pairs."""
        row = into.align(self.width(), self.height(), ax, ay)
        out, cx = [], row.x
        for it in self.items:
            r = Rect(cx, row.y + (row.h - it.h) / 2.0, it.w, it.h)
            out.append((it, r))
            cx += it.w + self.gap
        return out


# --------------------------------------------------------------------------
# flex
# --------------------------------------------------------------------------

@dataclass
class Item:
    """One flex child. `w`/`h` are the content size; None means 'auto',
    which on the cross axis stretches and on the main axis starts at 0.
    `least` is the main size it is never shrunk under (CSS min-width on a
    row, min-height on a column)."""
    w: float | None = None
    h: float | None = None
    grow: float = 0.0
    shrink: float = 1.0
    align: str | None = None        # align-self
    key: object = None
    least: float = 0.0


def _dist(free, items, base, grow: bool):
    """Hand out `free` main-axis space. CSS scales the SHRINK factor by the
    item's base size (so a bigger item gives up more) but does NOT scale
    grow. Getting that backwards is the classic flex bug — the oracle case
    `shrink.weighted` pins it: 120px holding two 80px items at shrink 1 and
    3 resolves to 70 and 50, not 65 and 55."""
    if not items:
        return [0.0] * len(base)
    fac = [(i.grow if grow else i.shrink * b) for i, b in zip(items, base)]
    total = sum(fac)
    if total <= 0:
        return [0.0] * len(base)
    return [free * f / total for f in fac]


def _shrunk(room: float, items, base) -> list[float]:
    """`base` shrunk to sum to `room`, no item under its `least`. CSS's
    loop: an item whose share would take it under its least is frozen
    there, and the ones still free share what is left by their scaled
    shrink factors. Stops with the sum over `room` only when every item
    that may shrink is at its least."""
    size = list(base)
    live = [i for i, it in enumerate(items) if it.shrink > 0 and base[i] > 0]
    while live:
        over = sum(size) - room
        total = sum(items[i].shrink * base[i] for i in live)
        if over <= 0 or total <= 0:
            break
        want = {i: size[i] - over * items[i].shrink * base[i] / total for i in live}
        held = [i for i in live if want[i] < items[i].least]
        if not held:
            for i in live:
                size[i] = want[i]
            break
        for i in held:
            size[i] = items[i].least
        live = [i for i in live if i not in held]
    return size


def flex(container: Rect, items, *, direction: str = "row", gap: float = 0.0,
         justify: str = "start", align: str = "stretch",
         pad=(0, 0, 0, 0)) -> list[Rect]:
    """CSS flexbox for one line. Returns a Rect per item, in order.

    A pure function of (container, items, options) — so it is cacheable on
    the container's size and never needs to run per frame. That matters:
    Taffy's Python bindings cost 1.4-2.3ms a frame for 180 boxes, which is
    ~10% of a 16.7ms budget. This is arithmetic.

    Conformance is measured, not assumed: `flex_oracle.js` lays the same
    cases out in Chromium and `test_flex.py` asserts agreement.

    Supported: direction, gap, justify (start/center/end/between/around/
    evenly), align (start/center/end/stretch) plus per-item align-self,
    grow, shrink, a least main size per item (`Item.least`), padding. Wrap
    is `flex_wrap`'s, on a row. Not supported: order, baseline alignment.
    """
    inner = container.pad(*pad) if any(pad) else container
    row = direction == "row"
    main_size = inner.w if row else inner.h
    cross_size = inner.h if row else inner.w
    n = len(items)
    if n == 0:
        return []

    base = [max((it.w if row else it.h) or 0.0, it.least) for it in items]
    free = main_size - sum(base) - gap * (n - 1)
    if free > 0:
        base = [b + d for b, d in zip(base, _dist(free, items, base, True))]
    elif free < 0:
        base = _shrunk(main_size - gap * (n - 1), items, base)
    used = sum(base) + gap * (n - 1)
    slack = max(main_size - used, 0.0)

    # justify: where the line starts, and how much goes between items
    lead, between = 0.0, gap
    if justify in ("center",):
        lead = slack / 2.0
    elif justify in ("end", "flex-end"):
        lead = slack
    elif justify == "space-between":
        between = gap + (slack / (n - 1) if n > 1 else 0.0)
    elif justify == "space-around":
        each = slack / n if n else 0.0
        lead, between = each / 2.0, gap + each
    elif justify == "space-evenly":
        each = slack / (n + 1) if n else 0.0
        lead, between = each, gap + each

    out, at = [], lead
    for it, b in zip(items, base):
        a = it.align or align
        other = (it.h if row else it.w)
        if a == "stretch" and other is None:
            c_size, c_at = cross_size, 0.0
        else:
            c_size = other if other is not None else cross_size
            if a in ("center",):
                c_at = (cross_size - c_size) / 2.0
            elif a in ("end", "flex-end"):
                c_at = cross_size - c_size
            else:                                   # start / stretch-with-size
                c_at = 0.0
        if row:
            out.append(Rect(inner.x + at, inner.y + c_at, b, c_size))
        else:
            out.append(Rect(inner.x + c_at, inner.y + at, c_size, b))
        at += b + between
    return out


@dataclass
class Wrapped:
    """What `flex_wrap` laid out: a Rect per item in order, the lines as
    (first, past-the-last) item indices, and `h`, the height the lines
    take with the gaps between them and the container's padding."""
    rects: list[Rect]
    lines: list[tuple[int, int]]
    h: float


def flex_wrap(container: Rect, items, *, gap: float = 0.0, line_gap: float | None = None,
              justify: str = "start", align: str = "stretch", pad=(0, 0, 0, 0),
              squeeze: bool = False) -> Wrapped:
    """A CSS flex row with `flex-wrap: wrap` and `align-content: flex-start`.

    Items fill a line in order; one that does not fit the container's
    width beside those before it starts the next line. Each line is then
    laid out as `flex` lays out one line (grow, shrink, least, `gap`,
    `justify`, `align`), as tall as its tallest item (an item with no `h`
    stretches to its line), and the lines go down from the container's top
    `line_gap` apart (`gap`, when not given). The container's own height is
    not read: `Wrapped.h` says what the lines took.

    What "fits" measures is the base size (`w`, at least `least`), as CSS
    does: then only an item alone on its line and wider than it is ever
    shrunk. With `squeeze` it is `least`: a line takes every item that
    still fits once the line is shrunk, so items give up width down to
    their least before one of them moves to the next line. That has no CSS
    spelling.

    Pure, as `flex` is. Chromium agrees on the cases without `squeeze`
    (`flex_oracle.js`, `test_flex.py`).
    """
    inner = container.pad(*pad) if any(pad) else container
    line_gap = gap if line_gap is None else line_gap
    lines, start, used = [], 0, 0.0
    for i, it in enumerate(items):
        fit = it.least if squeeze else max(it.w or 0.0, it.least)
        if i > start and used + gap + fit > inner.w:
            lines.append((start, i))
            start, used = i, fit
        else:
            used += (gap if i > start else 0.0) + fit
    if items:
        lines.append((start, len(items)))
    rects, y = [], inner.y
    for k, (a, b) in enumerate(lines):
        line = items[a:b]
        h = max((it.h or 0.0) for it in line)
        y += line_gap if k else 0.0
        rects += flex(Rect(inner.x, y, inner.w, h), line, gap=gap, justify=justify, align=align)
        y += h
    top, bottom = pad[0], pad[0] if len(pad) < 3 else pad[2]     # CSS shorthand order
    return Wrapped(rects, lines, top + (y - inner.y) + bottom)


def stack(box, n, item_h, *, gap=8.0):
    """`n` rows of `item_h` down `box`, `gap` apart. The vertical Flow.

    A thin wrapper over flex, and it exists because the demo kept writing
    `y + i * pitch` instead - which is how a 24px control ended up on a 27px
    pitch with a 3px gutter, and why the card read cramped.
    """
    # shrink=0: a stack that overflows its box must overflow, not quietly
    # compress every row (Flex's default shrink is 1).
    return flex(box, [Item(h=item_h, shrink=0.0) for _ in range(n)],
                direction="column", gap=gap)
