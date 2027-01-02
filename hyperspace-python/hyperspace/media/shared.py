"""Pictures shared with clients in other processes on this machine: output 1's
picture, the atlases of small pictures and the whole pictures a page draws,
each published under a name a client is handed by the control API
(`surface.pictures.share`), read from the GPU by the client with no copy
through the CPU.

- **``onair``**: output 1's picture, what the room sees, at the frame's
  rate. It rides output 1's view as one more publisher (`onair`), so it is
  handed the same picture output 1's other publishers are
  (`Renderer._publish`), through output 1's tap.
- **An atlas** of small named pictures, one per source a client names on a
  deck: ``nodes <deck>``, the thumbnails of the nodes clients named
  (`outputs.PreviewTextures`, which copies each at its own rate,
  `NodeCells`); ``effects <deck>``, the effect picker's tiles
  (`previews.EffectPreviews`, a still each and the one tile played, its
  loop's frame at the clock's time); ``thumbs <deck>``, the media folder's
  thumbnails; ``swatches <deck>``, a pattern node's swatches
  (`Renderer.want_swatches`); ``patches <deck>``, the loadable patches'
  thumbnails (`surface.patchpics`). Each is drawn into one atlas of `GRID`
  cells of `CELL` texels and published at most `NODES_HZ` times a second.
  More pictures than an atlas's `CELLS` go on its further pages, each an
  atlas of its own (``nodes 1 page 2``, `atlas_key`), at most `PAGES`,
  each publishing `PAGE_PHASE` of a period after the page before, so two
  pages' draws fall in different frames at 60 Hz. At
  most `CELLS` names are asked of a page's source, those holding a cell
  first. A name takes the first
  free cell once its source has a picture for it, so a name with no picture
  never holds one, and keeps it while any client names it. Only the cells
  whose picture changed since the atlas's last publish are drawn again, a
  draw each, and an atlas with none is not published again: its server
  keeps the picture, and a client holds it while the server is there.

  A source (`Cells`) is duck-typed: `want(how)` (the names asked this frame,
  each with how it is found), `get(name)` (its texture and the corners of
  its picture in it, ``uv0`` top left and ``uv1`` bottom right, as the
  in-process answers give them; None while it has none), `mark(name)` (equal
  while the picture is unchanged) and `shade(name)`.
- **A whole picture**, published as its source hands it, at most once a
  frame and only when it changed: ``wire <deck>``, a shape node's
  wireframe (`Renderer.want_wire`, one at a time, the last asked); ``channel <deck> <channel>``, a media
  channel's picture as the deck's renderer read it; ``backdrop <deck>``,
  what lies behind the GRAPH canvas when it is not output 1's picture (the
  Canvas node's own, or off air the deck's), copied by the panel window's
  `outputs.Preview` while asked. The answer gives the corners of the
  picture in the texture (``uv0``, ``uv1``) as the in-process answer does.
  A source (`Whole`) is duck-typed: `want()` (each frame it is held, before
  the next frame draws it), `get()` (its texture and corners, None while it
  has none) and `mark()` (equal while unchanged; None, changed every frame).

One publisher per picture serves every client: a second client asking for
the same picture adds no second server. A picture is published only while a
client has asked for it in the last `HOLD_S`, and a client that has gone
(`forget`) holds nothing; once no client holds a picture its publisher is
closed and its textures freed, so an engine nobody watches pays nothing.

The publishers are made by `make(name, ctx)` (a `media.publish.Publisher`:
`SyphonOut` on macOS, which the app hands over), on the frame thread with the
render context current (`onair`, `frame`); an ask (`ask_onair`,
`ask_nodes`, `ask_atlas`, `ask_whole`) only records the wish, so the first
answer may name a server that is made at the next frame. A source is asked
for its pictures (`want`) only while a client holds them: a kind nobody
holds costs no draw, no copy and no publish.

**Rows.** Every picture has GL's rows, bottom first, as the renderer's
textures do. A cell's ``rect`` is in the picture as a person sees it (x, y
from its top left, w, h, in texels); ``uv0`` and ``uv1`` are its top-left
and bottom-right corners in texture coordinates, as the in-process picture
answers give them (`surface.pictures`)."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any

import moderngl

from ..glsl import QUAD_VS
from . import live

ONAIR = "onair"
NODES = "nodes"
EFFECTS = "effects"
GRAPH = "panel graph"     # the name a panel in another process publishes its GRAPH canvas under
THUMBS = "thumbs"
SWATCHES = "swatches"
PATCHES = "patches"
ATLASES = (NODES, EFFECTS, THUMBS, SWATCHES, PATCHES)
WIRE = "wire"
CHANNEL = "channel"
BACKDROP = "backdrop"
WHOLES = (WIRE, CHANNEL, BACKDROP)
PREFIX = "hyperspace"     # a server's name starts with this: ``hyperspace onair``  # DEBT: shared-picture-names-per-mac
HOLD_S = 3.0              # an ask keeps its picture published this long
NODES_HZ = 15.0           # the node atlas is published this many times a second at most
CELL = (192, 108)         # one thumbnail's cell in the atlas, texels
GRID = (8, 5)             # the atlas's cells across and down
CELLS = GRID[0] * GRID[1]
PAGES = 16                # an atlas's pages at most: `PAGES` × `CELLS` pictures
PAGE_PHASE = 0.25         # of `NODES_HZ`'s period: how far each page's publishes lag the page before's
ATLAS = (CELL[0] * GRID[0], CELL[1] * GRID[1])

COPY_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform vec2 u_lo;      // the picture's bottom-left corner in the source, GL's rows
uniform vec2 u_hi;      // …and its top-right
out vec4 f_color;
void main() {
    f_color = vec4(texture(u_src, mix(u_lo, u_hi, v_uv)).rgb, 1.0);
}
"""
WHOLE = ((0.0, 1.0), (1.0, 0.0))     # a whole texture in GL's rows, as uv0 (top left), uv1


def nodes_key(deck: int) -> str:
    """The node atlas of deck number `deck` (from 1)."""
    return atlas_key(NODES, deck)


def atlas_key(atlas: str, deck: int, page: int = 0) -> str:
    """Atlas `atlas` (`ATLASES`) of deck number `deck` (from 1), its page
    `page` (from 0): ``nodes 1``, then ``nodes 1 page 2``."""
    head = f"{atlas} {int(deck)}"
    return head if not page else f"{head} page {int(page) + 1}"


def _page_of(key: str) -> int:
    """The page (from 0) atlas `key` is (`atlas_key`)."""
    _head, sep, n = key.rpartition(" page ")
    return int(n) - 1 if sep and n.isdecimal() else 0


def whole_key(kind: str, deck: int, pid: str = "") -> str:
    """Whole picture `kind` (`WHOLES`) of deck number `deck`, of `pid`:
    ``channel 1 a``, ``wire 1``, ``backdrop 1``."""
    return f"{kind} {int(deck)} {pid}" if pid else f"{kind} {int(deck)}"


def gl_corners(uv0: Any, uv1: Any) -> tuple[tuple[float, float], tuple[float, float]]:
    """A picture's corners as an answer gives them (``uv0`` top left, ``uv1``
    bottom right, in texture coordinates) as its bottom-left and top-right
    corners in GL's rows: what the atlas's copy samples between."""
    return (float(uv0[0]), float(uv1[1])), (float(uv1[0]), float(uv0[1]))


def fitted(size: tuple[int, int] | None, cell: tuple[int, int] = CELL) -> tuple[int, int]:
    """A thumbnail of `size` drawn in a cell: scaled down (never up) to fit,
    its aspect kept; the whole cell for no size."""
    if size is None:
        return cell
    w, h = max(int(size[0]), 1), max(int(size[1]), 1)
    k = min(cell[0] / w, cell[1] / h, 1.0)
    return max(1, round(w * k)), max(1, round(h * k))


def cell_rect(i: int, size: tuple[int, int] | None = None) -> tuple[int, int, int, int]:
    """Cell `i`'s picture in the atlas, (x, y, w, h) from the atlas's top
    left: the cells row by row from the top, a thumbnail of `size` centred
    in its cell (`fitted`)."""
    col, row = i % GRID[0], i // GRID[0]
    w, h = fitted(size)
    return (col * CELL[0] + (CELL[0] - w) // 2, row * CELL[1] + (CELL[1] - h) // 2, w, h)


def cell_answer(i: int, size: tuple[int, int] | None, shade: float) -> dict[str, Any]:
    """Cell `i` as a client is told it (see the module's rows)."""
    x, y, w, h = cell_rect(i, size)
    aw, ah = ATLAS
    return {"rect": (x, y, w, h), "uv0": (x / aw, 1.0 - y / ah),
            "uv1": ((x + w) / aw, 1.0 - (y + h) / ah), "shade": float(shade)}


def _gl_rect(i: int, size: tuple[int, int] | None) -> tuple[int, int, int, int]:
    """`cell_rect` in GL's viewport terms: y from the bottom."""
    x, y, w, h = cell_rect(i, size)
    return x, ATLAS[1] - y - h, w, h


def thumbs_of(deck: Any) -> Any:
    """`deck`'s renderer's thumbnails (`outputs.PreviewTextures`), or None."""
    return getattr(getattr(deck, "renderer", None), "thumbs", None)


class NodeCells:
    """A deck's node thumbnails as an atlas's source (`Cells`): each a whole
    texture, the same copy while its texture and its copy's time are."""

    def __init__(self, deck: Any):
        self.th = thumbs_of(deck)

    def want(self, how: dict[str, str]) -> None:
        if self.th is not None and how:
            self.th.want(how)

    def get(self, name: str) -> tuple[Any, Any, Any] | None:
        tex = self.th.get(name) if self.th is not None else None
        return None if tex is None else (tex, *WHOLE)

    def mark(self, name: str) -> Any:
        tex = self.th.get(name) if self.th is not None else None
        made = getattr(self.th, "made", None)
        # with no times to go by, every publish draws it again
        return (getattr(tex, "glo", 0), made.get(name)) if made is not None else object()

    def shade(self, name: str) -> float:
        th = self.th
        return float(th.shade(name)) if th is not None and hasattr(th, "shade") else 0.0


@dataclass
class Picture:
    """One shared picture and its publisher. For ``onair`` it is itself the
    publisher on output 1's view (`publish`, `fail`, `tap`); for an atlas
    it holds the atlas and which name is in which cell."""

    key: str
    name: str
    out: Any
    kind: str = ""
    frames: int = 0                         # pictures handed to the publisher
    size: tuple[int, int] | None = None     # the last one's
    tap: Any = None                         # output 1's copy (``onair``)
    cells: dict[str, int] = field(default_factory=dict)       # name → cell
    drawn: dict[int, Any] = field(default_factory=dict)       # cell → the copy drawn there
    sizes: dict[str, tuple[int, int]] = field(default_factory=dict)  # name → its picture's size
    tex: Any = None
    fbo: Any = None
    at: float | None = None                 # the atlas's last publish
    corners: tuple[Any, Any] = WHOLE        # a whole picture's, as last published: uv0, uv1
    mark: Any = None                        # …and its source's mark then

    @property
    def status(self) -> str:
        return str(getattr(self.out, "status", ""))

    @property
    def missed(self) -> bool:
        """The publisher has yet to send its last picture (`publish.SyphonOut.missed`)."""
        return bool(getattr(self.out, "missed", False))

    def publish(self, tex: Any, t: float) -> None:
        """Output 1's picture, handed over by the renderer (`Renderer._publish`)."""
        self.out.publish(tex, t)
        self.frames += 1
        self.size = (int(tex.size[0]), int(tex.size[1]))

    def fail(self, why: str) -> None:
        fail = getattr(self.out, "fail", None)
        if callable(fail):
            fail(why)

    def release(self) -> None:
        live._quiet(self.out.close)
        for res in (self.fbo, self.tex):
            if res is not None:
                live._quiet(res.release)
        if self.tap is not None:
            live._quiet(self.tap.release)
        self.fbo = self.tex = self.tap = None


class Shared:
    """Every shared picture of one engine (see the module). `make(name,
    ctx)` makes a publisher; `kind` is the transport a client is told
    (``syphon``)."""

    def __init__(self, make: Any, kind: str = "syphon", prefix: str = PREFIX,
                 clock: Any = time.monotonic):
        self.make, self.kind, self.prefix, self.clock = make, kind, prefix, clock
        self.asked: dict[str, dict[str, float]] = {}            # picture → client → when it last asked
        # atlas → client → {a name as the client says it: (the name its source keeps it under, how)}
        self.named: dict[str, dict[str, dict[str, tuple[str, str]]]] = {}
        self.sources: dict[str, Any] = {}                       # atlas → its source (`Cells`), whole → `Whole`
        self.wholes: set[str] = set()                           # the keys asked as whole pictures
        self.graph: dict[str, float] = {}                       # panel → when it last asked of the canvas
        self.pics: dict[str, Picture] = {}                      # the pictures published
        self.cost_ms = 0.0                                      # `frame`'s last, ms
        self._prog: Any = None                                  # the copy's program, made once
        self._vao: Any = None
        self._sampler: Any = None

    def server(self, key: str) -> str:
        """The name picture `key` is published under."""
        return f"{self.prefix} {key}"

    # ---- the asks (the frame thread, in the scene-setter slot)

    def _answer(self, key: str) -> dict[str, Any]:
        pic = self.pics.get(key)
        out: dict[str, Any] = {"transport": self.kind, "server": self.server(key),
                               "size": pic.size if pic is not None else None,
                               "frame": pic.frames if pic is not None else 0, "hold": HOLD_S}
        if pic is not None and pic.status.startswith("error"):
            out["error"] = pic.status
        return out

    def _hold(self, key: str, client: str) -> None:
        self.asked.setdefault(key, {})[client] = self.clock()

    def ask_onair(self, client: str) -> dict[str, Any]:
        """`client` reads output 1's picture: published from the next frame
        while asked (see the module); where to read it."""
        self._hold(ONAIR, client)
        return self._answer(ONAIR)

    def ask_nodes(self, client: str, key: str, deck: Any,
                  wants: dict[str, tuple[str, str]]) -> dict[str, Any]:
        """`client` reads the thumbnails of the nodes `wants` names on `deck`,
        atlas `key` (`nodes_key`): each node as the client names it, mapped to
        the name its thumbnail is kept under and how its picture is found
        (`graphview.THUMBS`). As `ask_atlas`."""
        return self.ask_atlas(client, key, NodeCells(deck), wants)

    def ask_atlas(self, client: str, key: str, source: Any,
                  wants: dict[str, tuple[str, str]]) -> dict[str, Any]:
        """`client` reads the pictures `wants` names of `source` (`Cells`),
        atlas `key` (`atlas_key`): each as the client names it, mapped to the
        name the source keeps it under and how it is found. Where to read the
        atlas, and ``cells``, by the client's names, each one's cell that has
        one (`cell_answer`)."""
        self._hold(key, client)
        self.named.setdefault(key, {})[client] = dict(wants)
        self.sources[key] = source
        out = self._answer(key)
        out["rate"] = NODES_HZ
        pic = self.pics.get(key)
        cells = {}
        for name, (kept, _) in wants.items():
            i = pic.cells.get(kept) if pic is not None else None
            if pic is None or i is None:
                continue
            cells[name] = cell_answer(i, pic.sizes.get(kept), source.shade(kept))
        out["cells"] = cells
        return out

    def ask_whole(self, client: str, key: str, source: Any) -> dict[str, Any]:
        """`client` reads whole picture `key` (`whole_key`) of `source`
        (`Whole`): published from the next frame while asked, each frame its
        picture changed. Where to read it, and its corners (``uv0``,
        ``uv1``) as last published."""
        self._hold(key, client)
        self.sources[key] = source
        self.wholes.add(key)
        out = self._answer(key)
        pic = self.pics.get(key)
        got = source.get() if pic is None or not pic.frames else None
        uv0, uv1 = pic.corners if got is None and pic is not None else got[1:] if got is not None else WHOLE
        out["uv0"], out["uv1"] = [float(v) for v in uv0], [float(v) for v in uv1]
        return out

    def nothing(self) -> dict[str, Any]:
        """The answer for a picture there is none of now: no server."""
        return {"transport": self.kind, "server": None, "size": None, "frame": 0, "hold": HOLD_S}

    def ask_graph(self, client: str, read: bool) -> dict[str, Any]:
        """Panel `client` asks whether its GRAPH canvas is wanted: `read`, the
        engine reads ``panel:graph`` from another process now. Of the panels
        that asked in the last `HOLD_S` the first is the canvas, so two
        panels never publish under one name. Where to publish it
        (``server``) and whether to (``wanted``)."""
        now = self.clock()
        self.graph = {c: at for c, at in self.graph.items() if now - at < HOLD_S}
        self.graph[client] = now
        first = next(iter(self.graph))
        return {"transport": self.kind, "server": self.server(GRAPH),
                "wanted": bool(read) and first == client, "hold": HOLD_S}

    def forget(self, client: str) -> None:
        """`client` has gone: it holds no picture any more."""
        self.graph.pop(client, None)
        for key in list(self.asked):
            self.asked[key].pop(client, None)
            self.named.get(key, {}).pop(client, None)

    def _expire(self, now: float) -> None:
        for key in list(self.asked):
            held = self.asked[key]
            for client in [c for c, at in held.items() if now - at >= HOLD_S]:
                del held[client]
                self.named.get(key, {}).pop(client, None)
            if not held:
                del self.asked[key]
                self.named.pop(key, None)
                self.sources.pop(key, None)
                self.wholes.discard(key)

    # ---- the frame thread, the render context current

    def _pic(self, key: str, ctx: Any) -> Picture:
        pic = self.pics.get(key)
        if pic is None:
            name = self.server(key)
            pic = self.pics[key] = Picture(key, name, self.make(name, ctx), kind=self.kind)
        return pic

    def onair(self, ctx: Any, make_tap: Any) -> Picture | None:
        """Before the frame's draw: output 1's shared picture, to ride its
        view as one more publisher with its tap (`make_tap(ctx)`, made
        once), while a client holds it; else None."""
        if ONAIR not in self.asked:
            return None
        pic = self._pic(ONAIR, ctx)
        if pic.tap is None:
            pic.tap = make_tap(ctx)
        return pic

    def frame(self, ctx: Any) -> None:
        """After the frame's draw: the asks older than `HOLD_S` let go and
        every picture no client holds closed; then each node atlas held:
        its pictures asked of its source for the next frame, and, once
        `NODES_HZ` allows, the pictures changed since drawn into their cells
        and, with any, the atlas published; and each whole picture held: asked of its
        source for the next frame, and published when it changed. Leaves
        the framebuffer, the viewport and blending as it found them. Never
        raises."""
        t0 = time.perf_counter()
        now = self.clock()
        self._expire(now)
        for key in [k for k in self.pics if k not in self.asked]:
            self.pics.pop(key).release()
        for key in [k for k in self.asked if k != ONAIR]:
            try:
                if key in self.wholes:
                    self._whole(ctx, key, now)
                else:
                    self._atlas(ctx, key, now)
            except Exception as e:  # noqa: BLE001 — a client's picture must not take the frame down
                pic = self.pics.get(key)
                if pic is not None:
                    pic.fail(f"{type(e).__name__}: {e}")
        self.cost_ms = (time.perf_counter() - t0) * 1000.0

    def _atlas(self, ctx: Any, key: str, now: float) -> None:
        asked: dict[str, str] = {}
        for wants in self.named.get(key, {}).values():
            for thumb, h in wants.values():
                asked.setdefault(thumb, h)
        pic = self._pic(key, ctx)
        for name in [n for n in pic.cells if n not in asked]:
            del pic.cells[name]                 # its cell is cleared at the next draw
            pic.sizes.pop(name, None)
        order = [n for n in asked if n in pic.cells] + [n for n in asked if n not in pic.cells]
        how = {n: asked[n] for n in order[:CELLS]}
        src = self.sources.get(key) or NodeCells(None)
        src.want(how)
        free = sorted(set(range(CELLS)) - set(pic.cells.values()))
        for name in how:
            if name not in pic.cells and free and src.get(name) is not None:
                pic.cells[name] = i = free.pop(0)
                pic.drawn.pop(i, None)          # a new name's cell is drawn whatever was there
        phase = _page_of(key) * PAGE_PHASE      # a page's publishes fall a frame after the page before's
        if pic.at is not None and math.floor(now * NODES_HZ + phase) <= math.floor(pic.at * NODES_HZ + phase):
            return
        pic.at = now
        if pic.tex is None:
            pic.tex = ctx.texture(ATLAS, 4)
            pic.fbo = ctx.framebuffer(color_attachments=[pic.tex])
            pic.fbo.clear(0.0, 0.0, 0.0, 1.0)
            pic.drawn.clear()
        drawn = self._draw(ctx, pic, src)
        if pic.frames and not drawn and not pic.status.startswith("error") and not pic.missed:
            return
        pic.out.publish(pic.tex, now)
        pic.frames += 1
        pic.size = ATLAS

    def _whole(self, ctx: Any, key: str, now: float) -> None:
        src = self.sources.get(key)
        if src is None:
            return
        src.want()
        got = src.get()
        if got is None:
            return
        tex, uv0, uv1 = got
        mark = src.mark()
        pic = self._pic(key, ctx)
        if mark is not None and pic.frames and mark == pic.mark and not pic.missed:
            return
        pic.out.publish(tex, now)
        pic.frames += 1
        pic.size = (int(tex.size[0]), int(tex.size[1]))
        pic.corners, pic.mark = (tuple(uv0), tuple(uv1)), mark

    def _draw(self, ctx: Any, pic: Picture, src: Any) -> bool:  # DEBT: shared-atlas-copies
        """Each cell whose picture changed drawn again, an emptied one
        cleared; was there any?"""
        todo: list[tuple[int, str | None, Any]] = []
        held = set(pic.cells.values())
        for i in [i for i in pic.drawn if i not in held]:
            todo.append((i, None, None))
            del pic.drawn[i]
        for name, i in pic.cells.items():
            got = src.get(name)
            if got is None:
                if i in pic.drawn:
                    todo.append((i, name, None))
                    del pic.drawn[i]
                continue
            mark = src.mark(name)
            if pic.drawn.get(i) == mark:
                continue
            todo.append((i, name, got))
            pic.drawn[i] = mark
        if not todo:
            return False
        prev, vp = ctx.fbo, ctx.viewport
        ctx.disable(moderngl.BLEND)
        try:
            for i, name, got in todo:
                pic.fbo.clear(0.0, 0.0, 0.0, 1.0, viewport=_gl_rect(i, None))
                if got is None or name is None:
                    if name is not None:
                        pic.sizes.pop(name, None)
                    continue
                tex, uv0, uv1 = got
                lo, hi = gl_corners(uv0, uv1)
                size = (max(1, round(int(tex.size[0]) * abs(hi[0] - lo[0]))),
                        max(1, round(int(tex.size[1]) * abs(hi[1] - lo[1]))))
                pic.sizes[name] = size
                self._copy(ctx, pic.fbo, tex, _gl_rect(i, size), (lo, hi))
        finally:
            ctx.enable(moderngl.BLEND)
            if prev is not None:
                prev.use()
            ctx.viewport = vp
        return True

    def _copy(self, ctx: Any, fbo: Any, tex: Any, rect: tuple[int, int, int, int],
              corners: Any = ((0.0, 0.0), (1.0, 1.0))) -> None:
        if self._prog is None:
            self._prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=COPY_FS)
            self._vao = ctx.vertex_array(self._prog, [])
            self._sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR),
                                        repeat_x=False, repeat_y=False)
        fbo.use()
        ctx.viewport = rect
        tex.use(location=0)
        self._sampler.use(location=0)
        self._prog["u_src"].value = 0
        self._prog["u_lo"].value, self._prog["u_hi"].value = corners
        self._vao.render(moderngl.TRIANGLES, vertices=3)
        self._sampler.clear(location=0)

    def close(self) -> None:
        """Every publisher closed and every texture freed; the render context current."""
        for pic in self.pics.values():
            pic.release()
        self.pics.clear()
        self.asked.clear()
        self.named.clear()
        self.sources.clear()
        self.wholes.clear()
        self.graph.clear()
        for res in (self._vao, self._prog, self._sampler):
            if res is not None:
                live._quiet(res.release)
        self._prog = self._vao = self._sampler = None
