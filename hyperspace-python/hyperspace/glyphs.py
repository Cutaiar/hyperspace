"""Shape glyphs: every shape of the catalog as a small wireframe, in one
atlas, for the shape map's nodes (`ui_shape_map`).

A glyph is a shape's edges at one fixed angle, nearer edges brighter,
drawn white on clear: the panel tints it. A 4D shape is seen from outside
along w first (a tesseract is a cube in a cube), then turned as a 3D one.

- **`raster(i, px)`** draws one glyph on the CPU (Pillow, supersampled):
  an `px` × `px` array of alpha, 0–255. No GL.
- **`ShapeGlyphs`** is the renderer's cache. Nothing is made until the
  map asks (`want`). The first ask starts one thread that builds every
  shape's geometry (`geometry.geom`, which is safe to call from a second
  thread) and draws the whole atlas; the renderer uploads it at the end of
  the first frame after it is done (`make`), as one RGBA8 texture with
  mipmaps, and keeps it: `ATLAS_BYTES` of texture for this catalog.
  `picture(i)` is shape `i`'s cell in it, None until then.

Imports `geometry`; `moderngl` only for the texture's filter constants.
"""

from __future__ import annotations

import math
import threading

import moderngl
import numpy as np
from PIL import Image, ImageDraw

from . import geometry

CELL = 144                  # a glyph's cell, px
INSET = 6                   # kept clear inside a cell, so one glyph's mipmaps never reach the next
COLS = 12                   # cells across the atlas
SUPER = 4                   # drawn this many times larger, then shrunk
EYE_W = 2.4                 # the eye's distance along w, in circumradii
YAW, PITCH = math.radians(28.0), math.radians(18.0)
FAR, NEAR = 0.30, 1.0       # the farthest edge's brightness, and the nearest's
# an edge's width in supersampled px, by how many edges the shape has at most
WIDTHS = ((60, 7), (240, 5), (700, 4), (1500, 3))
WIDTH_DENSE = 2


def rows(count: int) -> int:
    """The atlas's rows for `count` glyphs."""
    return -(-count // COLS)


def atlas_size(count: int) -> tuple[int, int]:
    return COLS * CELL, rows(count) * CELL


ATLAS_BYTES = atlas_size(len(geometry.SHAPES))[0] * atlas_size(len(geometry.SHAPES))[1] * 4


def project(V: np.ndarray) -> np.ndarray:
    """Vertices (n, 4) as the glyph sees them: (n, 3) of x right, y up and
    depth (larger is nearer)."""
    w = V[:, 3]
    p = V[:, :3] * (EYE_W / (EYE_W - w))[:, None]
    cy, sy, cp, sp = math.cos(YAW), math.sin(YAW), math.cos(PITCH), math.sin(PITCH)
    x = p[:, 0] * cy + p[:, 2] * sy
    z = -p[:, 0] * sy + p[:, 2] * cy
    y = p[:, 1] * cp - z * sp
    z = p[:, 1] * sp + z * cp
    return np.stack([x, y, z], axis=1)


def raster(i: int, px: int = CELL) -> np.ndarray:
    """Shape `i`'s glyph: (px, px) uint8 alpha, row 0 the top."""
    g = geometry.geom(i)
    P, E = project(np.asarray(g["V"], dtype=np.float64)), np.asarray(g["E"])
    big = px * SUPER
    img = Image.new("L", (big, big), 0)
    if len(E) == 0:
        return np.zeros((px, px), dtype=np.uint8)
    reach = float(np.abs(P[:, :2]).max()) or 1.0
    k = (px / 2 - INSET) * SUPER / reach
    xy = np.stack([big / 2 + P[:, 0] * k, big / 2 - P[:, 1] * k], axis=1)
    depth = (P[E[:, 0], 2] + P[E[:, 1], 2]) / 2
    lo, hi = float(depth.min()), float(depth.max())
    shade = FAR + (NEAR - FAR) * ((depth - lo) / (hi - lo) if hi > lo else np.ones_like(depth))
    width = next((w for top, w in WIDTHS if len(E) <= top), WIDTH_DENSE)
    draw = ImageDraw.Draw(img)
    for e in np.argsort(depth):                     # far to near: a nearer edge lies over
        a, b = xy[E[e, 0]], xy[E[e, 1]]
        draw.line((a[0], a[1], b[0], b[1]), fill=int(255 * shade[e]), width=width)
    return np.asarray(img.resize((px, px), Image.Resampling.LANCZOS))


def cell_uv(i: int, count: int) -> tuple[tuple[float, float], tuple[float, float]]:
    """Glyph `i`'s cell in an atlas of `count`: (uv0, uv1), its top left
    and bottom right, the texture's first row the atlas's top."""
    w, h = atlas_size(count)
    x, y = (i % COLS) * CELL, (i // COLS) * CELL
    return (x / w, y / h), ((x + CELL) / w, (y + CELL) / h)


def atlas() -> np.ndarray:
    """Every shape's glyph in one picture: (h, w, 4) uint8, white with the
    glyph as its alpha, row 0 the top."""
    count = len(geometry.SHAPES)
    w, h = atlas_size(count)
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = 255
    for i in range(count):
        x, y = (i % COLS) * CELL, (i // COLS) * CELL
        out[y:y + CELL, x:x + CELL, 3] = raster(i)
    return out


class Atlas:
    """One picture of many cells as a texture: asked for by a page, its pixels made by
    `pixels()` ((h, w, 4) uint8, row 0 the top) off the render thread on
    a thread called `name`, uploaded once."""

    def __init__(self, ctx, pixels, name: str) -> None:
        self.ctx, self.pixels, self.name = ctx, pixels, name
        self.tex = None
        self.error = ""
        self._asked = False
        self._thread: threading.Thread | None = None
        self._pixels: np.ndarray | None = None

    def want(self) -> None:
        """A page shows it this frame."""
        self._asked = True

    def _draw(self) -> None:
        try:
            self._pixels = self.pixels()
        except Exception as e:  # noqa: BLE001 — a page without its pictures still has their names
            self.error = f"{type(e).__name__}: {e}"

    def make(self) -> bool:
        """At a frame's end, the render context current: start the drawing
        on the first ask, upload it once drawn. True when the texture was
        made this call. Never raises (a failure is `error`)."""
        if self.tex is not None or not self._asked or self.error:
            return False
        if self._thread is None:
            self._thread = threading.Thread(target=self._draw, name=self.name, daemon=True)
            self._thread.start()
            return False
        if self._pixels is None:
            return False
        try:
            h, w = self._pixels.shape[:2]
            tex = self.ctx.texture((w, h), 4, self._pixels.tobytes())
            tex.build_mipmaps()
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            self.tex, self._pixels = tex, None
        except Exception as e:  # noqa: BLE001
            self.error = f"{type(e).__name__}: {e}"
            return False
        return True

    def release(self) -> None:
        if self.tex is not None:
            self.tex.release()
            self.tex = None


class ShapeGlyphs(Atlas):
    """The renderer's glyph atlas, asked for by the map."""

    def __init__(self, ctx) -> None:
        super().__init__(ctx, lambda: atlas(), "shape-glyphs")

    def picture(self, i: int):
        """(texture, uv0, uv1) of shape `i`'s glyph; None until the atlas is made."""
        if self.tex is None or not 0 <= i < len(geometry.SHAPES):
            return None
        return (self.tex, *cell_uv(i, len(geometry.SHAPES)))
