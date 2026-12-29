"""Crop quads as values: flat rectangles placed in a depth sensor's own space,
what a patch's table of one says, and how one looks from the sensor.

**The frame** is the sensor's, not the cloud's: metres, x to the right as the
sensor looks out (the unmirrored depth picture's right), y up, z the depth it
reads, forward from the sensor. A cloud's `centre` and `mirror` do not move a
quad, so changing where the cloud is drawn leaves the crop where it was in the
room.

**A quad** is a rectangle: its `centre`, its `width` along its own x and
`height` along its own y, turned by `yaw` (about the vertical: positive takes
its right edge away from the sensor), `pitch` (about its own horizontal:
positive leans its top away) and `roll` (in its plane, counter-clockwise as
the sensor sees it). Unturned, it faces the sensor square on. Its corners run
top-left, top-right, bottom-right, bottom-left as the sensor sees them, the
order of `surfaces.Quad`. Seen from the sensor, a quad is a quad on the
picture in that shape (`image`).

**A patch's crop** is a cloud node's `crop` (`graph.CloudAt`): a list of
tables, each ``{"centre": [x, y, z], "size": [width, height], "turn": [yaw,
pitch, roll], "on": true}`` (`turn` degrees, and `on`, optional), read by
`read` and written by `row_of`. What a quad hides is `crops`'.

A leaf of the standard library: the engine cuts by these quads (`crops`) and
the Kinect's pane draws and edits them (`ui_kinect`)."""

from __future__ import annotations

import math
from dataclasses import dataclass

Point = tuple[float, float]
Quad = tuple[Point, Point, Point, Point]     # `surfaces.Quad`'s shape: four corners, in its order
Vec = tuple[float, float, float]

MAX_QUADS = 8
REACH = 10.0                 # metres: how far from the sensor a centre may sit, on any axis
SIZE = (0.02, 10.0)          # metres: a side's least and most
TURN = 180.0                 # degrees: a turn's most either way


def _turned(m: tuple[Vec, Vec, Vec], v: Vec) -> Vec:
    """`v` turned by the rotation whose rows are `m`."""
    return (m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
            m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
            m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2])


@dataclass(frozen=True)
class CropQuad:
    """One rectangle in the sensor's frame (see the module docstring)."""

    centre: tuple[float, float, float] = (0.0, 0.0, 2.0)
    width: float = 1.0
    height: float = 1.0
    yaw: float = 0.0
    pitch: float = 0.0
    roll: float = 0.0
    on: bool = True

    def axes(self) -> tuple[Vec, Vec, Vec]:
        """Its own x (along the width), y (along the height) and normal, unit
        vectors in the sensor's frame; the normal points away from the sensor
        when unturned. Rolled in its plane, then pitched, then yawed."""
        ys, ps, rs = (math.radians(v) for v in (self.yaw, self.pitch, self.roll))
        cr, sr = math.cos(rs), math.sin(rs)
        cp, sp = math.cos(ps), math.sin(ps)
        cy, sy = math.cos(ys), math.sin(ys)
        # yaw · pitch, multiplied out
        m = ((cy, -sy * sp, -sy * cp),
             (0.0, cp, -sp),
             (sy, cy * sp, cy * cp))
        a, b = _turned(m, (cr, sr, 0.0)), _turned(m, (-sr, cr, 0.0))
        n = (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
        return a, b, n

    def corners(self) -> tuple[Vec, Vec, Vec, Vec]:
        """Top-left, top-right, bottom-right, bottom-left as the sensor sees
        it, in the sensor's frame."""
        a, b, _ = self.axes()
        c = tuple(float(v) for v in self.centre)
        hw, hh = self.width / 2, self.height / 2

        def at(u: float, v: float) -> Vec:
            return (c[0] + u * a[0] + v * b[0], c[1] + u * a[1] + v * b[1],
                    c[2] + u * a[2] + v * b[2])
        return at(-hw, hh), at(hw, hh), at(hw, -hh), at(-hw, -hh)


def image(q: CropQuad, focal: float, full: tuple[int, int] = (640, 480)) -> Quad | None:
    """The quad as the sensor sees it: its corners on the unmirrored picture
    as fractions, top-left origin and y down, in `surfaces`' order; None
    when a corner is not in front of the sensor."""
    fw, fh = full
    pts = []
    for x, y, z in q.corners():
        if z <= 1e-3:
            return None
        pts.append((float((x * focal / z + fw / 2) / fw), float((fh / 2 - y * focal / z) / fh)))
    return pts[0], pts[1], pts[2], pts[3]


# ---------------------------------------------------------------- the entry's rows

def _num(v) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


def _triple(v) -> bool:
    return isinstance(v, list | tuple) and len(v) == 3 and all(_num(x) for x in v)


def refusal(row) -> str:
    """Why `row` is not a crop quad's table ("" when it is)."""
    if not isinstance(row, dict):
        return "a crop quad is a table"
    extra = set(row) - {"centre", "size", "turn", "on"}
    if extra:
        return f"a crop quad has no {', '.join(sorted(extra))}"
    c = row.get("centre") or ()
    if not _triple(c) or not all(abs(float(x)) <= REACH for x in c):
        return f"centre is not [x, y, z] metres within {REACH:g} of the sensor"
    s = row.get("size")
    if (not isinstance(s, list | tuple) or len(s) != 2 or not all(_num(x) for x in s)
            or not all(SIZE[0] <= float(x) <= SIZE[1] for x in s)):
        return f"size is not [width, height] metres from {SIZE[0]:g} to {SIZE[1]:g}"
    t = row.get("turn", (0.0, 0.0, 0.0))
    if not _triple(t) or not all(abs(float(x)) <= TURN for x in t):
        return f"turn is not [yaw, pitch, roll] degrees within ±{TURN:g}"
    if not isinstance(row.get("on", True), bool):
        return "on is not true or false"
    return ""


def read(rows) -> tuple[CropQuad, ...]:
    """An entry's `crop` as quads; a ValueError saying which row and why when
    it is not one."""
    if rows is None:
        return ()
    if not isinstance(rows, list | tuple):
        raise ValueError("crop is not a list of quads")    # noqa: TRY004 — said on the entry's line
    if len(rows) > MAX_QUADS:
        raise ValueError(f"crop has {len(rows)} quads: at most {MAX_QUADS}")
    out = []
    for i, row in enumerate(rows):
        why = refusal(row)
        if why:
            raise ValueError(f"crop quad {i + 1}: {why}")
        x, y, z = (float(v) for v in row["centre"])
        yaw, pitch, roll = (float(v) for v in row.get("turn", (0.0, 0.0, 0.0)))
        out.append(CropQuad((x, y, z), float(row["size"][0]), float(row["size"][1]),
                            yaw, pitch, roll, bool(row.get("on", True))))
    return tuple(out)


def row_of(q: CropQuad) -> dict:
    """A quad as the entry's table, millimetres and tenths of a degree."""
    row: dict = {"centre": [round(v, 3) for v in q.centre],
                 "size": [round(q.width, 3), round(q.height, 3)]}
    if q.yaw or q.pitch or q.roll:
        row["turn"] = [round(q.yaw, 1), round(q.pitch, 1), round(q.roll, 1)]
    if not q.on:
        row["on"] = False
    return row
