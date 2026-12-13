"""The render outputs, as the renderer sees them.

One frame is drawn per loop; each output — a window on its own screen,
or an offscreen target standing in for one — shows what the loadable patch's
graph wires into it (its own wires, else All
outputs' by the meta controller's bus cable into that port, `graph.window_ports`) through
its window's picture mute, with its mirror and its own dim. The mute is
the window's, never the loadable patch's structure: off, the window
ignores the picture wired into it and shows its ground — it builds
nothing, so it never rebuilds the graph. An output takes one picture: the
hands over a picture are the patch's own nodes. This module is the pure half of
that: what a window's mute is (`Switches`), where the frame sits in an
output of another shape (`fit`), and the one-frame record the renderer
fills in for an output (`OutputDraw`, with `Handoff` for an output in another
window's context). `Renderer.draw_outputs` (render.py) does the
drawing. It also holds the meta controller's side: `Slot`, one listed output for the run
(app.py fills it from `[[output.screens]]`), and `Presenter`, which shows
a `Handoff` in another window's context. `Offscreen` is a
texture-backed target on the renderer's context: a publish-only output
(`window = false`) is drawn into one, and a published output with a
window has one as its `tap`, the copy its publishers are handed.

Render stack (ARCHITECTURE §3): it only reads. This module imports
moderngl and glsl at most — never app, ui or params — and the
`output.N.*` params write `Switches`, which the renderer reads.
"""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Any

import moderngl

from . import surfaces
from .glsl import QUAD_VS

MAX_OUTPUTS = 4
# the scene's MSAA sample count: the multisampling is the renderer's own
# framebuffers' (`render.SceneTarget`), and an `Offscreen` says 0 if asked
FRAME_SAMPLES = 4


@dataclass
class Switches:
    """One window's mute and its own look — what the output.N.* params
    write. `picture` is the picture mute (off: the window ignores the
    picture wired into it and shows its ground); read by its `Output` each
    frame, never a rebuild."""

    picture: bool = True
    dim: float = 1.0           # this output's own dim, times the master's
    # this output's picture mirrored as its last step, inside
    # the fit rect, so a Pepper's Ghost glass's own mirror is undone (the dim covers the
    # whole rect and needs none). Off, the output is bit-identical
    flip_x: bool = False       # left-right
    flip_y: bool = False       # top-bottom
    # overlay only: the translucent faces (and faint lines) lower the
    # window's alpha, so the screen behind it shows through them
    # (`Renderer.cut_through`, output 1's: the window overlay mode floats)
    cut_through: bool = True


def capped(size: tuple[int, int], cap: tuple[int, int] | None) -> tuple[int, int]:
    """The frame's size: output 1's framebuffer `size`, shrunk with its
    aspect kept until it fits inside `cap` (w, h), whichever side binds;
    never grown; None is no cap. A 2× HiDPI screen that looks 1920×1080
    is a 3840×2160 framebuffer — under a 1080p cap the scene, the
    look-back, the dream and every effect run at 1920×1080 and each output
    shows the frame scaled (`fit`, linear)."""
    w, h = max(int(size[0]), 1), max(int(size[1]), 1)
    if cap is None:
        return w, h
    k = min(cap[0] / w, cap[1] / h, 1.0)
    return max(1, round(w * k)), max(1, round(h * k))


def fit(src: tuple[int, int], dst: tuple[int, int]) -> tuple[int, int, int, int]:
    """The rect (x, y, w, h) in `dst` that shows `src` whole, centred, its
    aspect kept (letterbox). Equal sizes give (0, 0, w, h); a
    zero-sized side gives the whole of `dst`."""
    sw, sh = int(src[0]), int(src[1])
    dw, dh = int(dst[0]), int(dst[1])
    if (sw, sh) == (dw, dh) or sw <= 0 or sh <= 0 or dw <= 0 or dh <= 0:
        return 0, 0, max(dw, 0), max(dh, 0)
    scale = min(dw / sw, dh / sh)
    w = min(dw, max(1, round(sw * scale)))
    h = min(dh, max(1, round(sh * scale)))
    return (dw - w) // 2, (dh - h) // 2, w, h


@dataclass
class Handoff:
    """What `Renderer.draw_outputs` leaves for an output it cannot draw
    itself — one in another window's context (`OutputDraw.presenter`). Every
    texture belongs to the renderer's context (a share group shares
    textures, not framebuffers or vertex arrays); the presenter wraps
    each GL name with `ctx.external_texture` and, in its own context, in
    this order:

    1. clears its framebuffer to (0, 0, 0, `bg_alpha`);
    2. draws `frame` (RGBA8 or half float, below; `frame_size`, premultiplied, LINEAR) into
       `rect` (in its framebuffer, the view's `viewport` included) — 1:1 when `rect`'s size is `frame_size`, else scaled; with
       `bg_alpha` 1 it writes alpha 1. `frame` None: the ground only;
    3. mixes `mix`, the other deck's finished picture for this
       output (premultiplied, the whole framebuffer), in at `mix_k`
       (`Renderer.mix_pass`'s blend). None: no fade on;
    4. multiplies the whole framebuffer by `factor` when it is under 1
       (`Renderer.dim_pass`'s blend: colour only on an opaque ground,
       colour and alpha otherwise);
    5. with a `surface` that changes something (or the `testcard`, or `marks`): steps 1–4
       (or the test card) go into a texture of the window's size instead, and the window
       is cleared to the ground and shows that texture through the surface's slices — a
       slice's `src` is a fraction of what steps 1–4 made, top-left origin — in list
       order, each over the last, its `dst` edge feathered; a slice off or refused is
       skipped (`surfaces.drawn`) — then its masks, then the `marks`. Outside every
       slice, and where a mask lets no light through, is the ground.

    The textures are valid until the next `draw_outputs`; the renderer's
    context must be flushed (`glFlush`) before the presenter's samples
    them (otherwise it sees last frame's).

    `frame` may be a half-float texture of the effects' pool rather than
    RGBA8 — an output's frame through an effect placed into it.
    The presenter wraps every name as "f1" (`Presenter._ext`); that
    declares the wrapper's dtype only, and a shader samples the texture
    by its name whatever its real format, so the picture is right."""

    frame: moderngl.Texture | None
    frame_size: tuple[int, int]
    rect: tuple[int, int, int, int]
    factor: float = 1.0
    bg_alpha: float = 1.0
    flip: tuple[bool, bool] = (False, False)   # step 2 mirrored in `rect`
    mix: moderngl.Texture | None = None        # step 3
    mix_k: float = 0.0
    # `mix` is mirrored as it was drawn; a further display of this output with
    # other flips (`Also`) says how far off that is
    mix_flip: tuple[bool, bool] = (False, False)
    # `mix` is that display's shape, and this window may have another: the viewport
    # that lays the picture in it over this one's `rect`. None: the whole framebuffer
    mix_viewport: tuple[int, int, int, int] | None = None
    # step 5, the display's surface (`surfaces.Surface`): what steps 1–4 made, drawn
    # through its slices and masks. None, or one that changes nothing: steps 1–4 as ever
    surface: surfaces.Surface | None = None
    # the test card (`TESTCARD_FS`) in place of steps 1–4, through the surface
    testcard: bool = False
    # a warp's grid on the test card in place of its tenths, inside that slice's part of the
    # picture: `surfaces.card_grid`'s (cols, rows, then the picture → the slice's unit
    # square as a GLSL mat3); () for the tenths alone
    card_grid: tuple[float, ...] = ()
    # handles drawn over everything: (x, y, kind), x and y window fractions from the
    # top-left, kind one of `MARK_CORNER`, `MARK_POINT`, `MARK_SELECTED`
    marks: tuple[tuple[float, float, int], ...] = ()

    @staticmethod
    def name(tex: moderngl.Texture | None) -> int | None:
        """A texture's GL name for `ctx.external_texture`, or None."""
        return None if tex is None else int(tex.glo)


@dataclass
class OutputDraw:
    """One output, for one frame. `target` is a framebuffer on the
    renderer's context (the first output's `Offscreen`); `presenter`
    an output in another window's context,
    which `draw_outputs` leaves a `handoff` for. `viewport` is the rect of
    `target` (or of the presenter's framebuffer) to draw (None: (0, 0) and
    `size`).

    `bg_alpha` is this output's own ground: its bars, its clear when it
    shows no pipeline, and whether its composites and dim keep alpha. The
    frame itself — the scene's clear, the effect chain — is drawn on
    `Renderer.bg_alpha`, once for every output: overlay is the first
    output's only, so an output's ground can make the frame
    opaque on it (alpha forced to 1) but never see-through."""

    switches: Switches
    size: tuple[int, int]                       # its framebuffer, px
    target: moderngl.Framebuffer | None = None  # on the renderer's context
    presenter: Any = None                       # another window's context
    bg_alpha: float = 1.0                       # this output's ground
    error: str = ""                             # set by draw_outputs, never raised
    viewport: tuple[int, int, int, int] | None = None
    handoff: Handoff | None = None              # set by draw_outputs for a presenter
    exc: BaseException | None = field(default=None, repr=False)   # what set `error`
    # this output's publishers (media/publish.py), each handed
    # its picture once the frame is drawn — `target`'s own texture when it
    # is an `Offscreen`'s, else a copy in `tap` (an `Offscreen`): a
    # window's framebuffer resolved into it, a presenter's hand-off
    # presented into it on the renderer's context
    publish: list = field(default_factory=list)
    tap: Any = None
    # the other deck's picture for this output, a texture of the
    # renderer's context at this view's size, mixed in at `mix_k` before the
    # dim (`Renderer.mix_pass`); None, no fade: the frame as ever
    mix: Any = None
    mix_k: float = 0.0
    # the scene's sample count when `views[0]`'s target does not
    # say it — a deck drawn offscreen for a window, so its picture is the
    # one that window would have drawn. None: the target's own
    samples: int | None = None

    @property
    def rect(self) -> tuple[int, int, int, int]:
        if self.viewport is not None:
            return tuple(int(v) for v in self.viewport)
        return 0, 0, int(self.size[0]), int(self.size[1])


# ---------------------------------------------------------------- the list

@dataclass
class Also:
    """A further display of one output: a window of its own with a
    `Presenter` of its own, and flips of its own. The frame is offscreen, so a further
    window is one more present of the output's picture, and its flips are a `Handoff`'s:
    nothing is drawn again. `display` is the label of its row (`displays.py`), `monitor` and
    `fullscreen` where its window goes, `output` its `overlay.Output`, for fullscreen, `size`
    its framebuffer at the last frame, `error` its last present that raised."""

    display: str
    monitor: int = -1
    fullscreen: bool = False
    win: Any = None
    presenter: Any = None
    output: Any = None
    size: tuple[int, int] = (0, 0)
    flip_x: bool = False
    flip_y: bool = False
    error: str = ""


@dataclass
class Slot:
    """One output the config lists (`[[output.screens]]`, or the one
    `[output]` window when there is no list), for the whole run: its place
    `n` (1-based — `output.2.*` is always the second entry, opened or
    not), its name, its switches (the config's launch values; the
    output.N.* params write them), and its window — or, for a later
    output whose screen is not connected, `missing`, the reason it was not
    opened. `output` is its `overlay.Output`, `presenter` its
    `Presenter` (every opened output), `error` the last present that
    raised ("" once one succeeds), `size` its framebuffer at the last frame.
    The app fills it; the renderer never sees it, only the `OutputDraw` built
    from it each frame.

    `syphon` / `ndi` are the names it is published under ("" =
    not), `publishers` the publishers made for them, `window` false for a
    publish-only output — no window ever, drawn into `offscreen`; a
    published output with a window copies its picture into `tap`.

    `display` is the label of the row its window is on, and `also` the further
    displays that show this output. `win` and `switches` are its first display's: the
    flips the frame is drawn with, the size it's drawn at, and what the desk's
    `output.N.flip_x` writes."""

    n: int
    name: str = ""
    switches: Switches = field(default_factory=Switches)
    monitor: int = -1
    fullscreen: bool = False
    win: Any = None
    missing: str = ""
    output: Any = None
    presenter: Any = None
    error: str = ""
    size: tuple[int, int] = (0, 0)
    window: bool = True
    syphon: str = ""
    ndi: str = ""
    ndi_asked: str | None = None    # the panel's ask, taken by the next frame (publish.take_ask)
    publishers: list = field(default_factory=list)
    offscreen: Any = None
    tap: Any = None
    display: str = ""
    also: list[Also] = field(default_factory=list)

    @property
    def label(self) -> str:
        """"output 2 (projector)", or "output 2" with no name."""
        return f"output {self.n} ({self.name})" if self.name else f"output {self.n}"

    @property
    def opened(self) -> bool:
        """It has a window (a publish-only output never has)."""
        return self.win is not None

    @property
    def publish_only(self) -> bool:
        return not self.window

    @property
    def drawn(self) -> bool:
        """It gets a picture each frame: a window, or publish-only with
        something to publish (`missing` says why one is not)."""
        return self.opened or (self.publish_only and not self.missing)


class Offscreen:
    """An RGBA8 texture and its framebuffer on the renderer's context,
    made at the size `fit` asks for and made again when that changes:
    a publish-only output's target, a published window's
    tap. `tex` is what a publisher is handed."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.tex: moderngl.Texture | None = None
        self.fbo: moderngl.Framebuffer | None = None

    @property
    def size(self) -> tuple[int, int] | None:
        return None if self.tex is None else tuple(self.tex.size)

    def fit(self, size: tuple[int, int]) -> moderngl.Framebuffer:
        """The framebuffer at `size`: the one there is, or a new texture and
        framebuffer made first and the old pair let go after, so a make
        that fails leaves the old ones in place."""
        size = (max(int(size[0]), 1), max(int(size[1]), 1))
        if self.fbo is None or self.size != size:
            tex = self.ctx.texture(size, 4)
            try:
                fbo = self.ctx.framebuffer(color_attachments=[tex])
            except Exception:
                tex.release()
                raise
            self.release()
            self.tex, self.fbo = tex, fbo
        return self.fbo

    def release(self) -> None:
        """Free both; a bound framebuffer is never released (moderngl
        rebinds it after the next one is made: GL_INVALID_OPERATION), so
        the default framebuffer is bound first when it is this one."""
        fbo, tex, self.fbo, self.tex = self.fbo, self.tex, None, None
        if fbo is not None:
            try:
                if self.ctx.fbo is fbo:
                    self.ctx.screen.use()
                fbo.release()
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass
        if tex is not None:
            try:
                tex.release()
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass



@dataclass
class Root:
    """What the picture rests on, which no display can take away:
    `win`, the hidden window holding the renderer's context; `frame`, the
    `Offscreen` the first view draws into, whichever displays are live;
    `pacer`, a `pacing.Pacer`. `logical` and `size` are the frame's window
    points and framebuffer pixels: output 1's, or the last known while it has
    no window or says nothing usable. `hold_size`: output 1's display dropped
    a moment ago, and may well be back, so another display's size doesn't take over yet.
    The app fills it; the renderer never sees it."""

    win: Any
    frame: Offscreen
    pacer: Any
    logical: tuple[int, int] = (1, 1)
    size: tuple[int, int] = (1, 1)
    hold_size: bool = False

    def measure(self, logical: tuple[int, int], size: tuple[int, int]) -> None:
        """A window's sizes this frame; an empty one keeps the last known."""
        if min(*logical, *size) > 0:
            self.logical = (int(logical[0]), int(logical[1]))
            self.size = (int(size[0]), int(size[1]))


# the off-air picture's long side at most: the GRAPH page's backdrop, not a show
PREVIEW_MAX = 1280


def preview_size(full: tuple[int, int], cap: tuple[int, int] | None = None) -> tuple[int, int]:
    """The backdrop's size: output 1's framebuffer `full` under the render cap
    `cap`, shrunk (aspect kept) to `PREVIEW_MAX` on its long side."""
    w, h = max(int(full[0]), 1), max(int(full[1]), 1)
    if cap is not None:
        k = min(1.0, cap[0] / w, cap[1] / h)
        w, h = max(round(w * k), 1), max(round(h * k), 1)
    k = min(1.0, PREVIEW_MAX / max(w, h))
    return max(round(w * k), 1), max(round(h * k), 1)


CANVAS_ALPHA = 0.75      # how strongly the canvas's picture shows by default
CANVAS_ON, CANVAS_ALPHA_ID = "output.canvas.on", "output.canvas.alpha"
CANVAS_TIP = ("The picture behind the GRAPH page's nodes, fixed to the page: output 1's, "
              "or what is wired into the Canvas node. Never saved.")
CANVAS_ALPHA_TIP = "How strongly the picture behind the GRAPH page's nodes shows. Never saved."
CANVAS_FIT_ID = "output.canvas.fit"
# how the picture meets a canvas of another shape, by index (`CanvasState.fit`)
CANVAS_FITS = ("fill", "fit", "stretch")
CANVAS_FIT_TIP = ("How the picture behind the GRAPH page's nodes meets a canvas of another "
                  "shape. fill: it covers the canvas, its overhang cut. fit: the whole "
                  "picture, with bars beside it. stretch: the whole picture, its shape "
                  "bent to the canvas's. Never saved.")


@dataclass
class CanvasState:
    """The canvas node's values (`output.canvas.on`, `.alpha`, `.fit`): whether
    the GRAPH page draws a picture behind its nodes, how strongly, and how it
    meets a canvas of another shape (an index into `CANVAS_FITS`)."""

    on: bool = True
    alpha: float = CANVAS_ALPHA
    fit: int = 0


def register_canvas(reg, state: CanvasState) -> list[str]:
    """`output.canvas.on`, `output.canvas.alpha` and `output.canvas.fit` over `state`: the meta
    controller's, group `output`, never persisted and not modulatable — how
    the editor is looked at, part of no look — so a desk can learn them and no
    file holds them."""
    settings = {"group": "output", "persist": False}
    reg.toggle(CANVAS_ON, "Canvas on", lambda: state.on,
               lambda v: setattr(state, "on", bool(v)), tip=CANVAS_TIP,
               modulatable=False, **settings)
    reg.continuous(CANVAS_ALPHA_ID, "Canvas alpha", lambda: state.alpha,
                   lambda v: setattr(state, "alpha", min(1.0, max(0.0, float(v)))),
                   lo=0.0, hi=1.0, fmt=lambda v: f"canvas {v:.2f}", tip=CANVAS_ALPHA_TIP,
                   modulatable=False, **settings)
    reg.enum(CANVAS_FIT_ID, "Canvas fit", lambda: state.fit,
             lambda i: setattr(state, "fit", min(len(CANVAS_FITS) - 1, max(0, int(i)))),
             list(CANVAS_FITS), tip=CANVAS_FIT_TIP, modulatable=False, **settings)
    return [CANVAS_ON, CANVAS_ALPHA_ID, CANVAS_FIT_ID]


class Preview:
    """The picture behind the GRAPH page's nodes, for the control window:
    output 1's, or the canvas node's own when one is wired into it
    (`Renderer.canvas_tex`). A publisher in shape — `_draw_render` adds it to
    output 1's view, with this tap when the window has none of its own, on
    a frame after the page `want`ed it — that keeps the texture it is
    handed. Wanted only while the page draws it, so a closed page costs no
    copy. `tex` is a texture of the render context, which the control
    window's shares; None before the first picture."""

    kind = "preview"
    name = ""
    status = "waiting"
    fps = 0.0
    readback_ms = 0.0

    def __init__(self, ctx: moderngl.Context | None = None):
        self.tap = Offscreen(ctx) if ctx is not None else None
        self.tex: Any = None
        self.wanted = False
        # its picture is what the deck wires into `canvas.image`, not output
        # 1's: the page then reads output 1 from its other `Preview`
        self.own = False

    def want(self) -> None:
        """The page draws the picture this frame: copy it next frame."""
        self.wanted = True

    def take(self) -> bool:
        """Was it wanted since the last frame? (and forget the wish)"""
        wanted, self.wanted = self.wanted, False
        return wanted

    def publish(self, tex, t: float) -> None:
        self.tex, self.status = tex, "sending"

    def fail(self, why: str) -> None:
        self.tex, self.status = None, f"error: {why}"

    def close(self) -> None:
        self.tex = None
        if self.tap is not None:
            self.tap.release()

class Lease:
    """A frame's hold on one of the tap's textures: while any
    lease on a texture lives, no grab writes it and no resize frees it. A
    `MediaFrame` carries it (`lease`), so the hold lasts exactly as long as
    the frame — a channel's `held` at rate 0, the source's newest — and
    ends when the frame is dropped: CPython frees a frame the moment its
    last reference goes (no cycle holds one), so `__del__` is prompt. A
    lease is taken on the frame thread (`CanvasTap.lease`, from
    `gl_poll`), but a frame may be dropped on any thread — the channels'
    closer, a GC run — so `__del__` touches no count: it hands the slot
    back on a deque (an atomic append) that the tap drains on the frame
    thread (`_reap`, in `begin` and `end`). `generation` tells a texture
    made anew under a name GL gave out before (a resize) from the old one:
    `media_tex` keys its wrappers on it."""

    __slots__ = ("_slot",)

    def __init__(self, slot: _TapSlot):
        self._slot = slot
        slot.leases += 1

    @property
    def texture(self) -> int:
        """The GL name."""
        return int(self._slot.off.tex.glo)

    @property
    def size(self) -> tuple[int, int]:
        return tuple(self._slot.off.tex.size)

    @property
    def generation(self) -> int:
        return self._slot.gen

    def __del__(self):
        try:
            self._slot.returns.append(self._slot)
        except Exception:  # noqa: BLE001, S110 — interpreter shutdown
            pass


class _TapSlot:
    """One of the tap's textures: how many frames hold it (`leases`, the
    frame thread's count), the deque a dropped lease hands it back on
    (`returns`, the tap's), and the generation of its texture (`gen`,
    bumped by the tap each time the texture is made)."""

    __slots__ = ("gen", "leases", "off", "returns")

    def __init__(self, off: Offscreen, returns: deque):
        self.off = off
        self.returns = returns
        self.leases = 0
        self.gen = 0


class CanvasTap:
    """The GRAPH canvas as a picture (`media.panel`): a small
    pool of RGBA8 textures on the control window's context, written by
    `replay.grab` at the end of a frame the canvas was wanted on. Each
    grab goes into a texture no frame holds (`Lease`): a frame a channel
    keeps (`channel.<c>.rate` 0) names a texture no later grab writes and no
    resize frees, however many readers go on grabbing beside it — the
    pool is two textures with every reader live (written in turn) and
    grows by one per frame held. Wanted only while a channel polls the
    source (`PanelSource.gl_poll`), so an unlisted source costs nothing.
    `tex` is the texture written last (None before the first), `size` its
    size, `lease()` a hold on it, `frame_no` counts the grabs and `at` is
    `time.monotonic()` at the last one; `allocations` counts the textures
    made (a lease's `generation` is the count at its texture's making).
    The size is the canvas's framebuffer size under `CAP` on its long
    side (`fit_size`): the projection is scaled, nothing is blitted. A
    grab that fails is `abort`ed: nothing published, the last frame
    stands."""

    CAP = 1280
    SPARE = 1      # free textures kept past the current one, so a steady grab reallocates nothing

    def __init__(self, ctx: moderngl.Context | None = None):
        self.ctx = ctx
        self._returns: deque = deque()       # slots whose leases were dropped, any thread
        self._slots: list[_TapSlot] = (
            [_TapSlot(Offscreen(ctx), self._returns), _TapSlot(Offscreen(ctx), self._returns)]
            if ctx is not None else [])
        self._cur: _TapSlot | None = None    # written last: what `tex` and `lease` name
        self._next: _TapSlot | None = None   # between `begin` and `end`: being written
        self._prev: Any = None               # what was bound before `begin`, bound again by `end`
        self.wanted = False
        self.allocations = 0
        self.frame_no = 0
        self.at = 0.0
        self.error = ""

    @property
    def tex(self) -> Any:
        return None if self._cur is None else self._cur.off.tex

    @property
    def size(self) -> tuple[int, int] | None:
        return None if self._cur is None else tuple(self._cur.off.tex.size)

    @property
    def textures(self) -> int:
        """How many textures the pool holds now."""
        return len(self._slots)

    def lease(self) -> Lease | None:
        """A hold on the texture written last, for the frame that names it."""
        return None if self._cur is None else Lease(self._cur)

    def want(self) -> None:
        """A channel reads the source this frame: draw the canvas at its end."""
        self.wanted = True

    def take(self) -> bool:
        """Was it wanted this frame? (and forget the wish)"""
        wanted, self.wanted = self.wanted, False
        return wanted

    def _reap(self) -> None:
        """The leases dropped since last time, counted off on this (the
        frame) thread."""
        returns = self._returns
        while returns:
            returns.popleft().leases -= 1

    def _free(self) -> list[_TapSlot]:
        self._reap()
        return [s for s in self._slots if s is not self._cur and not s.leases]

    def begin(self, size: tuple[int, int]) -> moderngl.Framebuffer:
        """The framebuffer to draw this grab into, bound and cleared opaque
        black: a texture no frame holds and not the one written last, at
        `size` — made when none is free, so a held texture is never
        written or freed. What was bound before (the control window's
        screen) is bound again by `end` or `abort`."""
        if self.ctx is None:
            raise RuntimeError("CanvasTap has no GL context")
        free = self._free()
        if free:
            slot = free[0]
        else:
            slot = _TapSlot(Offscreen(self.ctx), self._returns)
            self._slots.append(slot)
        self._next = slot
        self._prev = slot.off.ctx.fbo
        was = slot.off.tex
        fbo = slot.off.fit(size)
        if slot.off.tex is not was:          # made anew (the first time, or a resize)
            self.allocations += 1
            slot.gen = self.allocations
        fbo.use()
        fbo.clear(0.0, 0.0, 0.0, 1.0)
        return fbo

    def _rebind(self) -> None:
        prev, self._prev = self._prev, None
        if prev is None:
            prev = self.ctx.screen
        if prev is not None:
            prev.use()

    def end(self, now: float) -> None:
        """The grab drawn: its alpha set to 1 everywhere (the editor's ground
        is translucent over the backdrop, a picture is not), the framebuffer
        from before `begin` bound again, the texture published, and free
        textures past `SPARE` let go."""
        slot, self._next = self._next, None
        fbo = slot.off.fbo
        fbo.color_mask = (False, False, False, True)
        fbo.clear(0.0, 0.0, 0.0, 1.0)
        fbo.color_mask = (True, True, True, True)
        self._rebind()
        self._cur = slot
        self.frame_no += 1
        self.at = now
        free = self._free()
        for extra in free[self.SPARE:]:
            self._slots.remove(extra)
            extra.off.release()

    def abort(self) -> None:
        """The grab failed part way: nothing published (the last frame
        stands, `frame_no` and `at` as they were), the framebuffer from
        before `begin` bound again."""
        self._next = None
        self._rebind()

    def close(self) -> None:
        self._cur = self._next = None
        for slot in self._slots:
            slot.off.release()
        self._slots = []


def fit_size(size: tuple[float, float], scale: tuple[float, float],
             cap: int = CanvasTap.CAP) -> tuple[int, int]:
    """The tap's size for a canvas of `size` points at framebuffer `scale`:
    its framebuffer size, scaled down (never up) to at most `cap` on the
    long side, each side at least 1."""
    w, h = max(size[0] * scale[0], 1.0), max(size[1] * scale[1], 1.0)
    k = min(1.0, cap / max(w, h))
    return (max(round(w * k), 1), max(round(h * k), 1))

# ---------------------------------------------------------------- the thumbnails

# the long side of a node's thumbnail on GRAPH, in texels
THUMB_PX = 192
# a thumbnail not wanted for this long is dropped (its texture freed)
THUMB_DROP_S = 1.0
# a node that made nothing this long shows black (dimmed before that)
THUMB_BLACK_S = 1.0
# a node's thumbnail is copied this many times a second at most,
# each on a beat of its own so a frame copies a share of them
# (`PreviewTextures.due`); never copied yet, it is copied at once
THUMB_HZ = 25.0
# a node that makes nothing is said to have stopped once its last copy is
# this old: a mask (a field) only another node's repaint makes is made on
# that node's beat, not its own, so one try that finds nothing says nothing
THUMB_LATE_S = 3.0 / THUMB_HZ
THUMB_PHASE = (math.sqrt(5.0) - 1.0) / 2.0     # the step between two names' beats
# the downsample pass: 4×4 bilinear taps over the footprint
# of one thumbnail texel — each tap averages 2×2 source texels, so a
# 1920-wide picture's ten texels a thumbnail texel are read eight across,
# in one draw, with no mipmap built on (and no filter changed on) a
# texture the frame owns. Written opaque: the picture over black, so a
# see-through layer reads on the node as it would on a black window. A mask
# (`u_mask`) is one channel, so its red is drawn as grey; one whose rows
# are top first (`u_flip`: a segment's worker) is read upside down
THUMB_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform vec2 u_step;          // one thumbnail texel, in the source's uv
uniform int u_mask;
uniform int u_flip;
out vec4 f_color;
void main() {
    vec2 uv = u_flip != 0 ? vec2(v_uv.x, 1.0 - v_uv.y) : v_uv;
    vec4 c = vec4(0.0);
    for (int j = 0; j < 4; ++j)
        for (int i = 0; i < 4; ++i)
            c += texture(u_src, uv + (vec2(i, j) - 1.5) * 0.25 * u_step);
    c /= 16.0;
    f_color = vec4(u_mask != 0 ? c.rrr : c.rgb, 1.0);
}
"""


# a thumbnail's dominant hue, for the GRAPH head's
# **pictures · tint cables** switch — read from the thumbnail (never the
# full picture) at most once a second a node, at most one node a frame,
# only while the page asks (`want_hues`): the thumbnail downsampled to
# `HUE_GRID` × `HUE_GRID` by `THUMB_FS`, copied into a pixel buffer, read
# from it the next frame (never a stall on the GPU) and weighed
HUE_EVERY_S = 1.0
HUE_GRID = 16


def dominant_hue(data: bytes, size: tuple[int, int], grid: int = HUE_GRID
                 ) -> tuple[float, float]:
    """The dominant hue of an RGBA8 picture (`data`, rows of `size` (w, h)
    texels): (hue in turns, 0 red · ⅓ green · ⅔ blue; how strongly, 0–1).
    Each texel of a strided `grid` × `grid` sample is a vector in the hue
    plane (x = r − (g + b)/2, y = √3/2 (g − b): its length is its chroma),
    and the hue is their sum's angle — a mean weighted by chroma, so grey,
    black and white texels weigh nothing. How strongly is the sum's length
    over the texels weighed: 0 for a grey picture (no hue: the cable stays
    plain red), up to 1 for one pure colour."""
    w, h = max(int(size[0]), 1), max(int(size[1]), 1)
    sx, sy = max(1, w // grid), max(1, h // grid)
    x = y = 0.0
    n = 0
    k = math.sqrt(3.0) / 2.0
    for row in range(sy // 2, h, sy):
        base = row * w * 4
        for col in range(sx // 2, w, sx):
            i = base + col * 4
            if i + 2 >= len(data):
                break
            r, g, b = data[i] / 255.0, data[i + 1] / 255.0, data[i + 2] / 255.0
            x += r - (g + b) / 2.0
            y += k * (g - b)
            n += 1
    if n == 0:
        return 0.0, 0.0
    strength = math.hypot(x, y) / n
    if strength < 1e-6:
        return 0.0, 0.0
    return (math.atan2(y, x) / (2.0 * math.pi)) % 1.0, min(1.0, strength)


def thumb_size(src: tuple[int, int], px: int = THUMB_PX) -> tuple[int, int]:
    """A thumbnail's size for a picture of size `src`: its long side `px`,
    the picture's aspect (never under one texel, never above the source)."""
    w, h = max(int(src[0]), 1), max(int(src[1]), 1)
    k = min(px / max(w, h), 1.0)
    return max(1, round(w * k)), max(1, round(h * k))


class PreviewTextures:
    """The GRAPH page's thumbnails: a small texture per
    node name, its long side `THUMB_PX`, the picture's aspect — `Preview`'s
    pattern, one per node. The page `want`s, each frame it draws, the
    names it has on screen (each with how its picture is found:
    `graphview.THUMBS`); the renderer, at the end of its next frame
    (`Renderer._for_the_panel`), `take`s the wish and `put`s each wanted
    node's picture, which one downsample pass (`THUMB_FS`) copies into
    that node's texture, and calls `end_frame`. A name not wanted for
    `THUMB_DROP_S` is dropped and its texture freed, so a node off screen,
    hidden or collapsed off the canvas costs nothing after a second.

    `take` gives only the names `due`: each is copied `THUMB_HZ` times a
    second at most, on a beat of its own (`phase`), so the copies are
    spread over the frames; a wish not yet due waits in `wanted`. The
    renderer marks each name it tries (`tried`).

    A node wanted that made nothing when tried keeps its last thumbnail
    and is tried every frame: `shade(name)` is 1 while its last try copied
    it (or that copy is under `THUMB_LATE_S` old), `DIM` while the copy is
    less than `THUMB_BLACK_S` old, 0 (black) after — a number
    the page multiplies the picture by, never a copy. `count` is the
    copies the last frame made (the SYSTEM line), `repainted` how many of
    them were of a picture the frame had not made (a node that paints into
    its consumer, painted again at the frame's size for its thumbnail),
    `kept` the thumbnail textures held. The textures are the render context's, which the control
    window's shares, as `Preview`'s is; with no context (a test, a
    stand-in) `put` keeps only the name and the time."""

    DIM = 0.45

    def __init__(self, ctx: moderngl.Context | None = None, clock=None):
        self.ctx = ctx
        self.clock = clock if clock is not None else time.monotonic
        self.wanted: dict[str, str] = {}
        self.asked: dict[str, float] = {}       # name → when it was last wanted
        self.made: dict[str, float] = {}        # name → when it was last copied
        self.tex: dict[str, Any] = {}           # name → (texture, framebuffer)
        self.sizes: dict[str, tuple[int, int]] = {}   # name → the picture's own size
        self.frame = 0                          # the renderer's frames ended
        self.made_in: dict[str, int] = {}       # name → the frame it was last copied in
        self.missed: set[str] = set()           # names whose last try copied nothing
        self.how: dict[str, str] = {}           # name → how it was last tried
        self.phase: dict[str, float] = {}       # name → where its beat falls (of a period)
        self._phases = 0                        # beats given out
        self.picked: dict[str, float] = {}      # name → when its last try was taken (`take`)
        self._took = 0.0                        # when the frame's names were taken
        self.count = 0
        self.repainted = 0
        self.error = ""
        self._prog = self._vao = self._sampler = None
        # each name's dominant hue (`dominant_hue`) and when it
        # was read; when the page last asked for hues (`want_hues`)
        self.hues: dict[str, tuple[float, float]] = {}
        self.hue_at: dict[str, float] = {}
        self.hue_asked: float | None = None
        self.hue_reads = 0
        self.masks: set[str] = set()            # names whose thumbnail is a mask: no hue
        self._hue_pending = None                # (name, pixel buffer) started last frame
        self._hue_target = self._hue_buf = None

    # ---- the page's side

    def want(self, ids) -> None:
        """The page draws these nodes this frame: copy each next frame.
        `ids` names → how (a mapping), or names (each "picture")."""
        now = self.clock()
        items = ids.items() if hasattr(ids, "items") else ((i, "picture") for i in ids)
        for name, how in items:
            self.wanted[name] = how
            self.asked[name] = now

    def get(self, name: str):
        """`name`'s thumbnail texture, or None (never copied, or dropped)."""
        got = self.tex.get(name)
        return got[0] if got is not None else None

    def size_of(self, name: str) -> tuple[int, int] | None:
        """The size of the picture `name`'s thumbnail was last copied from."""
        return self.sizes.get(name)

    def shade(self, name: str) -> float:
        """1 when its last try copied it (a frame between its beats changes
        nothing); else 1 while that copy is under `THUMB_LATE_S` old, `DIM`
        under `THUMB_BLACK_S`; 0 after that, or never copied."""
        if name in self.made_in and name not in self.missed:
            return 1.0
        at = self.made.get(name)
        if at is None:
            return 0.0
        age = self.clock() - at
        return 1.0 if age < THUMB_LATE_S else self.DIM if age < THUMB_BLACK_S else 0.0

    @property
    def kept(self) -> int:
        """The thumbnails held: a texture each (with no context, a picture
        size each — a node copied at least once and not dropped)."""
        return len(self.tex) if self.ctx is not None else len(self.sizes)

    def want_hues(self) -> None:
        """The page tints its picture cables: keep reading the
        thumbnails' hues — one a frame, each at most once a second — until
        it has not asked for `THUMB_DROP_S`."""
        self.hue_asked = self.clock()

    def stop_hues(self) -> None:
        """The switch went off: no hue started from the next frame on."""
        self.hue_asked = None

    def hue(self, name: str) -> tuple[float, float] | None:
        """`name`'s dominant hue as last read ((hue, strength): `dominant_hue`),
        or None: never read, or dropped."""
        return self.hues.get(name)

    # ---- the renderer's side

    def take(self) -> dict[str, str]:
        """What was wanted and is `due` (and forget that wish); the rest
        wait their beat in `wanted`."""
        now = self._took = self.clock()
        due = {n: how for n, how in self.wanted.items() if self.due(n, how, now)}
        for name in due:
            del self.wanted[name]
        return due

    def due(self, name: str, how: str, now: float) -> bool:
        """Whether wanted `name` is copied this frame: never copied, made
        nothing the last time, found another way now (its chip clicked, a
        wire plugged), or a beat of its own since its last copy. The beats
        are `THUMB_HZ` a second on a fixed grid, offset by `phase` — golden
        ratio steps in the order first asked, so however many there are they
        lie evenly over the period. At `THUMB_HZ` frames a second or fewer
        there is a beat in every frame: nothing is skipped."""
        at = self.made.get(name)
        if at is None or name in self.missed or self.how.get(name) != how:
            return True
        ph = self.phase.get(name)
        if ph is None:
            ph = self.phase[name] = (self._phases * THUMB_PHASE) % 1.0
            self._phases += 1
        # (by when it was taken, not done: a copy that ends past the next beat
        # has not used that one up)
        at = self.picked.get(name, at)
        return math.floor(now * THUMB_HZ - ph) > math.floor(at * THUMB_HZ - ph)

    def defer(self, name: str, how: str) -> None:
        """Taken but not tried (the frame's budget): still wanted, unless
        the page has said so anew."""
        self.wanted.setdefault(name, how)

    def tried(self, name: str, how: str) -> None:
        """`name` is tried this frame: made nothing until `put` says so."""
        self.how[name] = how
        self.picked[name] = self._took
        self.missed.add(name)

    def begin_frame(self) -> None:
        """A frame's copies start: none counted yet."""
        self.frame += 1
        self.count = self.repainted = 0
        self._read_hue()

    def _read_hue(self) -> None:
        """The thumbnails' hues, read without waiting on the
        GPU. First the hue started last frame is collected: its 16×16
        downsample, copied into a pixel buffer (`read_into`, asynchronous)
        a frame ago, is read from that buffer — long since filled — and
        weighed (`dominant_hue`). Then, while the page asks (`want_hues`),
        the one thumbnail whose hue is oldest, and at least `HUE_EVERY_S`
        old, is started: one `THUMB_FS` pass into a `HUE_GRID`² target and
        its `read_into` the buffer. Never a texture's `read()` (that would
        stall the frame on the GPU's work). Never raises."""
        try:
            self._hue_collect()
        except Exception as e:  # noqa: BLE001 — a hue is a nicety
            self.error = f"hue: {type(e).__name__}: {e}"[:120]
        if self.hue_asked is None or self.clock() - self.hue_asked >= THUMB_DROP_S:
            return
        now = self.clock()
        # (a mask is grey, so it has no hue to read: no readback is added)
        due = [(self.hue_at.get(n, -math.inf), n) for n in self.tex
               if n not in self.masks and now - self.hue_at.get(n, -math.inf) >= HUE_EVERY_S]
        if not due:
            return
        _, name = min(due)
        self.hue_at[name] = now
        try:
            self._hue_start(name)
        except Exception as e:  # noqa: BLE001 — a hue is a nicety
            self.error = f"hue {name}: {type(e).__name__}: {e}"[:120]

    def _hue_collect(self) -> None:
        """The hue started last frame, read from its pixel buffer."""
        got, self._hue_pending = self._hue_pending, None
        if got is None:
            return
        name, buf = got
        data = buf.read()
        if name in self.tex:                    # (not dropped since)
            self.hues[name] = dominant_hue(data, (HUE_GRID, HUE_GRID))
        self.hue_reads += 1

    def _hue_start(self, name: str) -> None:
        """`name`'s thumbnail downsampled to `HUE_GRID`² and copied into the
        pixel buffer, asynchronously: collected next frame."""
        if self.ctx is None:
            return
        if self._hue_target is None:
            tex = self.ctx.texture((HUE_GRID, HUE_GRID), 4)
            self._hue_target = (tex, self.ctx.framebuffer(color_attachments=[tex]))
            self._hue_buf = self.ctx.buffer(reserve=HUE_GRID * HUE_GRID * 4)
        tex, fbo = self._hue_target
        self._pass(self.tex[name][0], tex, fbo)
        fbo.read_into(self._hue_buf, components=4)
        self._hue_pending = (name, self._hue_buf)

    def put(self, name: str, src, repainted: bool = False, mask: bool = False,
            flip: bool = False) -> bool:
        """`src` (a texture of the render context) copied into `name`'s
        thumbnail by one downsample pass; True when it was. `repainted`: the
        frame had not made `src`, it was painted for this (`repainted`).
        `mask`: `src` is a mask, drawn in grey (`THUMB_FS`), `flip` when its
        rows are top first (`graph.mask_of`). A pass that raises leaves the
        last thumbnail (`error` says why)."""
        try:
            size = tuple(int(v) for v in src.size)
            if self.ctx is not None:
                self._copy(name, src, size, mask, flip)
        except Exception as e:  # noqa: BLE001 — a thumbnail must not take the frame down
            self.error = f"{type(e).__name__}: {e}"[:120]
            return False
        self.sizes[name] = size
        (self.masks.add if mask else self.masks.discard)(name)
        self.made[name] = self.clock()
        self.made_in[name] = self.frame
        self.missed.discard(name)
        self.count += 1
        self.repainted += bool(repainted)
        return True

    def end_frame(self) -> None:
        """Drop every name not wanted for `THUMB_DROP_S` (its texture freed)."""
        now = self.clock()
        for name in [n for n, at in self.asked.items() if now - at >= THUMB_DROP_S]:
            self.drop(name)

    def drop(self, name: str) -> None:
        for d in (self.asked, self.made, self.sizes, self.made_in, self.wanted,
                  self.hues, self.hue_at, self.how, self.phase, self.picked):
            d.pop(name, None)
        self.masks.discard(name)
        self.missed.discard(name)
        got = self.tex.pop(name, None)
        if got is not None:
            for res in (got[1], got[0]):
                try:
                    res.release()
                except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                    pass

    def close(self) -> None:
        for name in list(self.tex) + list(self.asked):
            self.drop(name)
        held = (*reversed(self._hue_target or ()), self._hue_buf)
        self._hue_target = self._hue_buf = self._hue_pending = None
        for res in (self._vao, self._prog, self._sampler, *held):
            if res is not None:
                try:
                    res.release()
                except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                    pass
        self._prog = self._vao = self._sampler = None

    def _target(self, name: str, size: tuple[int, int]):
        want = thumb_size(size)
        got = self.tex.get(name)
        if got is not None and tuple(got[0].size) == want:
            return got
        if got is not None:
            self.tex.pop(name)
            for res in (got[1], got[0]):
                res.release()
        tex = self.ctx.texture(want, 4)
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        try:
            fbo = self.ctx.framebuffer(color_attachments=[tex])
        except Exception:
            tex.release()
            raise
        got = self.tex[name] = (tex, fbo)
        return got

    def _copy(self, name: str, src, size: tuple[int, int], mask: bool = False,
              flip: bool = False) -> None:
        tex, fbo = self._target(name, size)
        self._pass(src, tex, fbo, mask, flip)

    def _pass(self, src, tex, fbo, mask: bool = False, flip: bool = False) -> None:
        """One `THUMB_FS` pass: `src` downsampled into `tex` (`fbo`'s)."""
        ctx = self.ctx
        if self._prog is None:
            self._prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=THUMB_FS)
            self._vao = ctx.vertex_array(self._prog, [])
            # a sampler of our own: the source's filter (NEAREST on a
            # texelFetch target) is never changed, and taps blend
            self._sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR),
                                        repeat_x=False, repeat_y=False)
        fbo.use()
        ctx.viewport = (0, 0, *tex.size)
        blend = moderngl.BLEND
        ctx.disable(blend)
        try:
            src.use(location=0)
            self._sampler.use(location=0)
            self._prog["u_src"].value = 0
            self._prog["u_step"].value = (1.0 / tex.size[0], 1.0 / tex.size[1])
            self._prog["u_mask"].value = int(mask)
            self._prog["u_flip"].value = int(flip)
            self._vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            self._sampler.clear(location=0)
            ctx.enable(blend)


# the long side of a snapshot (`Snapshot`), in texels: a patch's thumbnail,
# 320 × 180 of a 16:9 picture. A browser tile is at most 160 points wide,
# so this is its picture texel for texel on a 2× display; the file is tens
# of kilobytes, small beside the patch it sits by in a synced folder
SHOT_PX = 320
SHOTS = 2                  # snapshots in flight at once, at most


class Snapshot:
    """A small copy of a picture read back to the CPU without waiting on
    the GPU: `PreviewTextures`' hue readback, at a thumbnail's size. `start`
    downsamples a texture of the render context to `SHOT_PX` on its long
    side (one `THUMB_FS` pass, opaque: the picture over black) and copies
    that into a pixel buffer (`read_into`, asynchronous) at a frame's end;
    `collect`, at the start of a later frame, reads the buffer, long since
    filled. Never a texture's or a framebuffer's `read()`, which would
    stall the frame on the GPU's work. At most `SHOTS` are in flight;
    `start` says False when it took none. The bytes are RGBA8, GL's rows
    (bottom first)."""

    def __init__(self, ctx: moderngl.Context, px: int = SHOT_PX):
        self.ctx = ctx
        self.px = px
        self.error = ""
        self._prog: Any = None
        self._vao: Any = None
        self._sampler: Any = None
        self._free: list[tuple] = []        # (size, texture, framebuffer, pixel buffer)
        self._flying: list[tuple] = []      # (key, a `_free` entry)

    @property
    def flying(self) -> int:
        return len(self._flying)

    def start(self, key: Any, src) -> bool:
        """`src` downsampled and its copy into a pixel buffer begun, under
        `key`; False, nothing begun, when `SHOTS` are in flight or the pass
        raised (`error` says why)."""
        if len(self._flying) >= SHOTS:
            return False
        try:
            size = thumb_size((int(src.size[0]), int(src.size[1])), self.px)
            slot = self._slot(size)
            _size, tex, fbo, buf = slot
            self._pass(src, tex, fbo)
            fbo.read_into(buf, components=4)
        except Exception as e:  # noqa: BLE001 — a snapshot must not take the frame down
            self.error = f"{type(e).__name__}: {e}"[:120]
            return False
        self._flying.append((key, slot))
        return True

    def collect(self) -> list[tuple[Any, tuple[int, int], bytes]]:
        """Every snapshot started so far: (its key, its size, its pixels).
        Called at a frame's start, so each was started a frame ago at least."""
        flying, self._flying = self._flying, []
        out = []
        for key, slot in flying:
            try:
                out.append((key, slot[0], slot[3].read()))
            except Exception as e:  # noqa: BLE001 — as `start`
                self.error = f"{type(e).__name__}: {e}"[:120]
            self._free.append(slot)
        return out

    def _slot(self, size: tuple[int, int]) -> tuple:
        for k, slot in enumerate(self._free):
            if slot[0] == size:
                return self._free.pop(k)
        for slot in self._free:             # another size: its objects go
            self._drop(slot)
        self._free = []
        tex = self.ctx.texture(size, 4)
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        return (size, tex, fbo, self.ctx.buffer(reserve=size[0] * size[1] * 4))

    def _pass(self, src, tex, fbo) -> None:
        ctx = self.ctx
        if self._prog is None:
            self._prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=THUMB_FS)
            self._vao = ctx.vertex_array(self._prog, [])
            self._sampler = ctx.sampler(filter=(moderngl.LINEAR, moderngl.LINEAR),
                                        repeat_x=False, repeat_y=False)
        was, vp = ctx.fbo, ctx.viewport
        fbo.use()
        ctx.viewport = (0, 0, *tex.size)
        ctx.disable(moderngl.BLEND)
        try:
            src.use(location=0)
            self._sampler.use(location=0)
            self._prog["u_src"].value = 0
            self._prog["u_step"].value = (1.0 / tex.size[0], 1.0 / tex.size[1])
            self._prog["u_mask"].value = 0
            self._prog["u_flip"].value = 0
            self._vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            self._sampler.clear(location=0)
            ctx.enable(moderngl.BLEND)
            if was is not None:
                was.use()
                ctx.viewport = vp

    @staticmethod
    def _drop(slot: tuple) -> None:
        for res in (slot[3], slot[2], slot[1]):
            try:
                res.release()
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass

    def close(self) -> None:
        for slot in [*self._free, *(s for _k, s in self._flying)]:
            self._drop(slot)
        self._free, self._flying = [], []
        for res in (self._vao, self._prog, self._sampler):
            if res is not None:
                try:
                    res.release()
                except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                    pass
        self._prog = self._vao = self._sampler = None


# a frame texture or a layer into a rect of a presenter's framebuffer:
# 1:1 by texelFetch (the renderer's SHOW_FS) or scaled by the sampler,
# times `u_k` (the fade's level; 1 for the frame as it is); on an opaque
# ground the frame writes alpha 1
PRESENT_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform int u_scaled;
uniform ivec2 u_origin;      // the rect's origin (gl_FragCoord is window-relative)
uniform float u_k;
uniform int u_opaque;
uniform ivec2 u_flip;        // mirror x / y inside the rect (0 0: as drawn)
out vec4 f_color;
void main() {
    vec4 c;
    if (u_scaled != 0) {
        vec2 uv = v_uv;
        if (u_flip.x != 0) uv.x = 1.0 - uv.x;
        if (u_flip.y != 0) uv.y = 1.0 - uv.y;
        c = texture(u_src, uv);
    } else {
        ivec2 q = ivec2(gl_FragCoord.xy) - u_origin;
        ivec2 n = textureSize(u_src, 0);
        if (u_flip.x != 0) q.x = n.x - 1 - q.x;
        if (u_flip.y != 0) q.y = n.y - 1 - q.y;
        c = texelFetch(u_src, q, 0);
    }
    c *= u_k;
    if (u_opaque != 0) c.a = 1.0;
    f_color = c;
}
"""

# the dim: blending only (render.DIM_FS, `Renderer.dim_pass`'s blend)
PRESENT_DIM_FS = """
#version 330
uniform float u_factor;
out vec4 f_color;
void main() { f_color = vec4(0.0, 0.0, 0.0, u_factor); }
"""

# ---------------------------------------------------------------- step 5, the surface

MARK_CORNER, MARK_POINT, MARK_SELECTED = 0, 1, 2
MAX_MARKS = 128
MARK_R = 9.0                    # a handle's ring, px of the window
MARK_W = 2.0                    # its line

# one mask into the mask texture, by the signed distance to its edges (even-odd inside,
# so any winding fills), its edge `u_feather` px wide; drawn with MAX blending for a plain
# mask (light passes inside any) and multiplied for an inverted one (cut away inside)
SURFACE_MASK_FS = f"""
#version 330
uniform vec2 u_pts[{surfaces.MAX_POINTS}];
uniform int u_n;
uniform float u_feather;
uniform int u_invert;
out vec4 f_color;
void main() {{
    vec2 p = gl_FragCoord.xy;
    float d = dot(p - u_pts[0], p - u_pts[0]);
    float s = 1.0;
    for (int i = 0; i < {surfaces.MAX_POINTS}; i++) {{
        if (i >= u_n) break;
        int j = i == 0 ? u_n - 1 : i - 1;
        vec2 e = u_pts[j] - u_pts[i];
        vec2 w = p - u_pts[i];
        vec2 b = w - e * clamp(dot(w, e) / max(dot(e, e), 1e-6), 0.0, 1.0);
        d = min(d, dot(b, b));
        bvec3 c = bvec3(p.y >= u_pts[i].y, p.y < u_pts[j].y, e.x * w.y > e.y * w.x);
        if (all(c) || all(not(c))) s = -s;
    }}
    float v = clamp(0.5 - s * sqrt(d) / max(u_feather, 1.0), 0.0, 1.0);
    if (u_invert != 0) v = 1.0 - v;
    f_color = vec4(v, v, v, 1.0);
}}
"""

# the window through the slices: each a window → unit square map (`u_back`) and a unit
# square → source map (`u_fwd`), on fractions from the top-left, drawn over the ground in
# list order, a later slice on top; each one's cover ramps from 0 at its `dst` edge
# (`u_dst`, window px, GL rows) to 1 `u_feather` px inside. Every slice is sampled whatever
# the fragment, so the derivatives the mipmaps read stay defined; the mask texture is read
# 1:1
SURFACE_FS = f"""
#version 330
uniform sampler2D u_src;
uniform sampler2D u_mask;
uniform int u_masked;
uniform int u_n;
uniform mat3 u_back[{surfaces.MAX_SLICES}];
uniform mat3 u_fwd[{surfaces.MAX_SLICES}];
uniform vec2 u_dst[{4 * surfaces.MAX_SLICES}];
uniform float u_feather[{surfaces.MAX_SLICES}];
uniform vec2 u_size;
uniform float u_ground;
out vec4 f_color;
void main() {{
    vec2 w = vec2(gl_FragCoord.x / u_size.x, 1.0 - gl_FragCoord.y / u_size.y);
    vec4 ground = vec4(0.0, 0.0, 0.0, u_ground);
    vec4 c = ground;
    for (int i = 0; i < {surfaces.MAX_SLICES}; i++) {{
        if (i >= u_n) break;
        vec3 st = u_back[i] * vec3(w, 1.0);
        vec2 s = st.xy / st.z;
        vec3 uv = u_fwd[i] * vec3(s, 1.0);
        vec4 got = texture(u_src, vec2(uv.x / uv.z, 1.0 - uv.y / uv.z));
        if (st.z > 0.0 && all(greaterThanEqual(s, vec2(0.0))) && all(lessThanEqual(s, vec2(1.0)))) {{
            float a = 1.0;
            if (u_feather[i] > 0.0) {{
                float d = 1e9;
                for (int k = 0; k < 4; k++) {{
                    vec2 p0 = u_dst[4 * i + k];
                    vec2 e = u_dst[4 * i + (k + 1) % 4] - p0;
                    vec2 q = gl_FragCoord.xy - p0;
                    d = min(d, length(q - e * clamp(dot(q, e) / max(dot(e, e), 1e-6), 0.0, 1.0)));
                }}
                a = clamp(d / u_feather[i], 0.0, 1.0);
            }}
            c = mix(c, got, a);
        }}
    }}
    float m = u_masked != 0 ? texelFetch(u_mask, ivec2(gl_FragCoord.xy), 0).r : 1.0;
    f_color = mix(ground, c, m);
}}
"""

# A surface with a warped slice is drawn slice by slice, in list order, onto the ground:
# each fragment's colour (index 0) is mixed over what is there by its coverage (index 1's
# alpha, dual-source blending: `SRC1_ALPHA`), as `SURFACE_FS` mixes, then the masks mix the
# ground back in where they let no light through.
SRC1_ALPHA, ONE_MINUS_SRC1_ALPHA = 0x8589, 0x88FB          # GL_SRC1_ALPHA, GL_ONE_MINUS_SRC1_ALPHA

# a warped slice's triangles (`surfaces.tessellate`): window px from the top-left, (u, v)
# on the slice, and the pin's weight as w, so (u, v) is interpolated in its perspective
MESH_VS = """
#version 330
in vec2 a_pos;
in vec2 a_uv;
in float a_w;
uniform vec2 u_size;
out vec2 v_uv;
void main() {
    v_uv = a_uv;
    vec2 ndc = vec2(a_pos.x / u_size.x * 2.0 - 1.0, 1.0 - a_pos.y / u_size.y * 2.0);
    gl_Position = vec4(ndc * a_w, 0.0, a_w);
}
"""

# the picture at (u, v) through the slice's unit square → source map (`u_fwd`, as
# `SURFACE_FS`'s), its edge `u_feather` window px wide: the distance to the slice's border
# in (u, v) over how fast (u, v) changes per px here
MESH_FS = """
#version 330
uniform sampler2D u_src;
uniform mat3 u_fwd;
uniform float u_feather;
in vec2 v_uv;
layout(location = 0, index = 0) out vec4 f_color;
layout(location = 0, index = 1) out vec4 f_cover;
void main() {
    vec3 uv = u_fwd * vec3(v_uv, 1.0);
    f_color = texture(u_src, vec2(uv.x / uv.z, 1.0 - uv.y / uv.z));
    float k = 1.0;
    if (u_feather > 0.0) {
        vec2 rate = max(vec2(length(vec2(dFdx(v_uv.x), dFdy(v_uv.x))),
                             length(vec2(dFdx(v_uv.y), dFdy(v_uv.y)))), vec2(1e-6));
        vec2 px = min(v_uv, 1.0 - v_uv) / rate;
        k = clamp(min(px.x, px.y) / u_feather, 0.0, 1.0);
    }
    f_cover = vec4(k);
}
"""

# one flat slice of a surface drawn slice by slice: `SURFACE_FS`'s maps and feather for
# one slice, and no cover off it
SLICE_FS = """
#version 330
uniform sampler2D u_src;
uniform mat3 u_back;
uniform mat3 u_fwd;
uniform vec2 u_dst[4];
uniform float u_feather;
uniform vec2 u_size;
layout(location = 0, index = 0) out vec4 f_color;
layout(location = 0, index = 1) out vec4 f_cover;
void main() {
    vec2 w = vec2(gl_FragCoord.x / u_size.x, 1.0 - gl_FragCoord.y / u_size.y);
    vec3 st = u_back * vec3(w, 1.0);
    vec2 s = st.xy / st.z;
    vec3 uv = u_fwd * vec3(s, 1.0);
    f_color = texture(u_src, vec2(uv.x / uv.z, 1.0 - uv.y / uv.z));
    float a = 0.0;
    if (st.z > 0.0 && all(greaterThanEqual(s, vec2(0.0))) && all(lessThanEqual(s, vec2(1.0)))) {
        a = 1.0;
        if (u_feather > 0.0) {
            float d = 1e9;
            for (int k = 0; k < 4; k++) {
                vec2 e = u_dst[(k + 1) % 4] - u_dst[k];
                vec2 q = gl_FragCoord.xy - u_dst[k];
                d = min(d, length(q - e * clamp(dot(q, e) / max(dot(e, e), 1e-6), 0.0, 1.0)));
            }
            a = clamp(d / u_feather, 0.0, 1.0);
        }
    }
    f_cover = vec4(a);
}
"""

# the masks over a surface drawn slice by slice: the ground mixed back in where they let
# no light through (the mask texture read 1:1)
GROUND_FS = """
#version 330
uniform sampler2D u_mask;
uniform float u_ground;
layout(location = 0, index = 0) out vec4 f_color;
layout(location = 0, index = 1) out vec4 f_cover;
void main() {
    f_color = vec4(0.0, 0.0, 0.0, u_ground);
    f_cover = vec4(1.0 - texelFetch(u_mask, ivec2(gl_FragCoord.xy), 0).r);
}
"""

# the test card, on fractions from the top-left: a dark ground, a line every tenth, the
# middle's cross and a circle, and a colour in each corner (top-left red, top-right green,
# bottom-right blue, bottom-left yellow), so a slice's corners can be told apart on a wall.
# With `u_cells` (a warp's cols and rows, 0 for none), inside the slice's part of the
# picture (`u_unit` maps the picture onto the slice's unit square) the lines are the warp
# grid's instead of the tenths, about 2 px wide whatever the cell
TESTCARD_FS = """
#version 330
uniform vec2 u_size;
uniform vec2 u_cells;
uniform mat3 u_unit;
out vec4 f_color;
void main() {
    vec2 px = vec2(gl_FragCoord.x, u_size.y - gl_FragCoord.y);
    vec2 f = px / u_size;
    vec3 c = vec3(0.12);
    vec2 cell = u_size / 10.0;
    vec2 g = abs(px - cell * floor(px / cell + 0.5));
    bool line = min(g.x, g.y) < 1.0;
    if (u_cells.x > 0.0) {
        vec3 st = u_unit * vec3(f, 1.0);
        vec2 s = st.xy / st.z * u_cells;
        vec2 q = abs(fract(s + 0.5) - 0.5) / max(fwidth(s), vec2(1e-6));
        if (st.z > 0.0 && all(greaterThanEqual(s, vec2(-0.01))) && all(lessThanEqual(s, u_cells + 0.01)))
            line = min(q.x, q.y) < 1.0;
    }
    if (line) c = vec3(0.75);
    vec2 mid = abs(px - u_size * 0.5);
    if (min(mid.x, mid.y) < 2.0) c = vec3(1.0);
    float r = length(px - u_size * 0.5) - 0.4 * min(u_size.x, u_size.y);
    if (abs(r) < 1.5) c = vec3(1.0);
    float k = 0.08;
    if (f.x < k && f.y < k) c = vec3(1.0, 0.15, 0.15);
    if (f.x > 1.0 - k && f.y < k) c = vec3(0.15, 1.0, 0.15);
    if (f.x > 1.0 - k && f.y > 1.0 - k) c = vec3(0.2, 0.35, 1.0);
    if (f.x < k && f.y > 1.0 - k) c = vec3(1.0, 0.9, 0.1);
    f_color = vec4(c, 1.0);
}
"""

# the handles: a ring per mark (window px, GL rows), filled when selected, white with a
# dark edge so it reads on any picture
MARKS_FS = f"""
#version 330
uniform vec3 u_marks[{MAX_MARKS}];
uniform int u_n;
out vec4 f_color;
void main() {{
    vec2 p = gl_FragCoord.xy;
    float core = 0.0;
    float line = 0.0;
    for (int i = 0; i < {MAX_MARKS}; i++) {{
        if (i >= u_n) break;
        float d = length(p - u_marks[i].xy);
        float r = u_marks[i].z == {MARK_POINT}.0 ? {MARK_R * 0.6} : {MARK_R};
        float far = u_marks[i].z == {MARK_SELECTED}.0 ? d - r : abs(d - r) - {MARK_W * 0.5};
        core = max(core, clamp(0.5 - far, 0.0, 1.0));
        line = max(line, clamp(2.0 - far, 0.0, 1.0));
    }}
    f_color = vec4(vec3(core), line);
}}
"""


def stage_wanted(ho) -> bool:
    """Whether `ho` asks for step 5: a surface that changes something, the test card, or
    handles."""
    s = getattr(ho, "surface", None)
    return bool(getattr(ho, "testcard", False) or getattr(ho, "marks", ())
                or (s is not None and not s.identity))


def slice_uniforms(s: surfaces.Surface, size: tuple[int, int]) -> dict:
    """`SURFACE_FS`'s uniforms for the slices of `s` that are drawn (`surfaces.drawn`) on a
    window of `size` px: `u_n`, `u_back`, `u_fwd`, `u_dst` and `u_feather`, padded."""
    use = surfaces.drawn(s)[:surfaces.MAX_SLICES]
    back, fwd, dst, feather = [], [], [], []
    w, h = float(size[0]), float(size[1])
    for sl in use:
        b, f = surfaces.slice_maps(sl)
        back.append(surfaces.gl_matrix(b))
        fwd.append(surfaces.gl_matrix(f))
        dst.extend((x * w, (1.0 - y) * h) for x, y in sl.dst)
        feather.append(float(sl.feather))
    pad = surfaces.MAX_SLICES - len(use)
    return {"u_n": len(use), "u_back": back + [(0.0,) * 9] * pad,
            "u_fwd": fwd + [(0.0,) * 9] * pad, "u_dst": dst + [(0.0, 0.0)] * 4 * pad,
            "u_feather": feather + [0.0] * pad}


def _uniforms(prog, **values) -> None:
    """Each of `values` into the uniform of its name."""
    for name, v in values.items():
        prog[name].value = v


def _gl(obj, **state) -> None:
    """Each of `state` onto a context's or a texture's attribute of its name (a viewport,
    a blend, a filter)."""
    for name, v in state.items():
        setattr(obj, name, v)


def _pairs(flat: list[float]) -> list[tuple[float, float]]:
    return list(zip(flat[0::2], flat[1::2], strict=True))


def mask_px(points, size: tuple[int, int]) -> list[float]:
    """A mask's points as `SURFACE_MASK_FS` takes them: window px, GL rows, flattened and
    padded to `surfaces.MAX_POINTS`."""
    w, h = size
    out = []
    for x, y in points[:surfaces.MAX_POINTS]:
        out.extend((float(x) * w, (1.0 - float(y)) * h))
    return out + [0.0] * (2 * surfaces.MAX_POINTS - len(out))


class Presenter:
    """One output's window, output 1's too: a moderngl handle on
    that window's context and its own programs and vertex arrays — a share
    group shares textures and programs, never framebuffers or vertex
    arrays, so the renderer's cannot draw here.

    `present(handoff, size)` follows `Handoff`'s steps in this
    context: the ground, the frame into its rect, the deck fade, the dim. The handoff's textures belong to the renderer's context and
    are wrapped by GL name (`ctx.external_texture`); the caller has flushed
    that context first. Builds nothing until the first `present`, which
    runs with this context current; `on_reload` only marks the programs
    stale (a reload runs in whatever context is current), so the next
    `present` rebuilds them here. Leaves this context's window
    framebuffer bound, a raise included."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self._prog = self._vao = self._dim = self._dim_vao = None
        self._ext: dict[tuple[int, tuple[int, int]], moderngl.Texture] = {}
        self._stale = False
        self.presented = 0
        self._staged: dict[str, Any] = {}       # step 5's programs and arrays, made on its first use
        self._stage: tuple | None = None        # (size, texture, framebuffer)
        self._mask: tuple | None = None         # ((surface, size), texture, framebuffer)
        self._meshes: dict[int, tuple] = {}     # slice index: ((slice, size), vbo, ibo, vao)

    def _build(self) -> None:
        if getattr(self, "_stale", False):
            self._drop()
            self._stale = False
        if self._prog is not None:
            return
        ctx, made = self.ctx, []
        try:
            prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=PRESENT_FS)
            made.append(prog)
            vao = ctx.vertex_array(prog, [])
            made.append(vao)
            dim = ctx.program(vertex_shader=QUAD_VS, fragment_shader=PRESENT_DIM_FS)
            made.append(dim)
            dim_vao = ctx.vertex_array(dim, [])
        except Exception:
            for res in made:
                res.release()
            raise
        self._prog, self._vao, self._dim, self._dim_vao = prog, vao, dim, dim_vao

    def _wrap(self, tex) -> moderngl.Texture:
        """The renderer's texture as this context sees it, by GL name."""
        key = (int(Handoff.name(tex)), tuple(int(v) for v in tex.size))
        have = self._ext.get(key)
        if have is None:
            if len(self._ext) > 16:      # names of textures long gone
                self._ext.clear()
            have = self._ext[key] = self.ctx.external_texture(key[0], key[1], 4, 0, "f1")
        return have

    def present(self, ho: Handoff, size: tuple[int, int], target=None) -> None:
        """Draw `ho` into this window's framebuffer (`target`: another
        framebuffer on this context, for the tests) of `size` px: steps 1–4 straight
        into it, or through step 5 when `ho` asks for it (`stage_wanted`)."""
        fb = target if target is not None else self.ctx.screen
        if not stage_wanted(ho):
            self._compose(ho, size, fb)
            return
        ctx = self.ctx
        full = (0, 0, int(size[0]), int(size[1]))
        try:
            self._build()
            self._build_stage()
            tex, stage = self._stage_target(size)
            if ho.testcard:
                stage.use()
                _gl(ctx, viewport=full)
                ctx.disable(moderngl.BLEND)
                grid = tuple(getattr(ho, "card_grid", ()))
                _uniforms(self._card, u_size=(float(size[0]), float(size[1])),
                          u_cells=grid[:2] if len(grid) == 11 else (0.0, 0.0),
                          u_unit=grid[2:] if len(grid) == 11 else (1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0))
                self._card_vao.render(moderngl.TRIANGLES, vertices=3)
                self.presented += 1
            else:
                self._compose(ho, size, stage)
            self._surface(ho, size, fb, tex)
        finally:
            ctx.enable(moderngl.BLEND)
            _gl(ctx, blend_equation=moderngl.FUNC_ADD,
                blend_func=(moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA))
            fb.use()
            _gl(ctx, viewport=full)

    def _compose(self, ho: Handoff, size: tuple[int, int], fb) -> None:
        """Steps 1–5 into `fb`, a framebuffer of this context of `size` px."""
        ctx = self.ctx
        full = (0, 0, int(size[0]), int(size[1]))
        try:
            self._build()
            fb.use()
            ctx.viewport = full
            ctx.clear(0.0, 0.0, 0.0, float(ho.bg_alpha))                         # 1
            opaque = ho.bg_alpha >= 1.0
            prog, vao = self._prog, self._vao
            prog["u_src"].value = 0
            fl = tuple(int(bool(v)) for v in getattr(ho, "flip", (False, False)))
            prog["u_flip"].value = fl                    # step 2; 4 covers it all
            rect = tuple(int(v) for v in ho.rect)
            if ho.frame is not None and rect[2] > 0 and rect[3] > 0:            # 2
                ctx.viewport = rect
                ctx.disable(moderngl.BLEND)
                self._wrap(ho.frame).use(location=0)
                prog["u_scaled"].value = int(tuple(rect[2:]) != tuple(ho.frame_size))
                prog["u_origin"].value = rect[:2]
                prog["u_k"].value = 1.0
                prog["u_opaque"].value = int(opaque)
                vao.render(moderngl.TRIANGLES, vertices=3)
            self._mix(ho, full, opaque)                                         # 3
            factor = min(max(float(ho.factor), 0.0), 1.0)
            if factor < 1.0:                                                    # 4
                ctx.viewport = full
                ctx.enable(moderngl.BLEND)
                ctx.blend_func = (moderngl.ZERO, moderngl.SRC_ALPHA, moderngl.ZERO,
                                  moderngl.ONE if opaque else moderngl.SRC_ALPHA)
                self._dim["u_factor"].value = factor
                self._dim_vao.render(moderngl.TRIANGLES, vertices=3)
            self.presented += 1
        finally:
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            fb.use()
            ctx.viewport = full

    def _mix(self, ho: Handoff, full: tuple[int, int, int, int], opaque: bool) -> None:
        """Step 3: `Renderer.mix_pass` in this context — what is here
        multiplied by 1 − k, then the other deck's picture × k added."""
        k = min(max(float(getattr(ho, "mix_k", 0.0)), 0.0), 1.0)
        mix = getattr(ho, "mix", None)
        if mix is None or k <= 0.0:
            return
        ctx, prog = self.ctx, self._prog
        self._wrap(mix).use(location=0)              # settled before anything is multiplied
        # it was mirrored when it was drawn, for this output's first display
        prog["u_flip"].value = tuple(int(bool(v)) for v in getattr(ho, "mix_flip", (False, False)))
        lay = getattr(ho, "mix_viewport", None) or full
        prog["u_scaled"].value = int(tuple(mix.size) != tuple(lay[2:]))
        prog["u_origin"].value = (0, 0)
        prog["u_k"].value = k
        prog["u_opaque"].value = 0
        ctx.viewport = full
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = (moderngl.ZERO, moderngl.SRC_ALPHA, moderngl.ZERO,
                          moderngl.ONE if opaque else moderngl.SRC_ALPHA)
        self._dim["u_factor"].value = 1.0 - k
        self._dim_vao.render(moderngl.TRIANGLES, vertices=3)
        ctx.blend_func = (moderngl.ONE, moderngl.ONE,
                          moderngl.ZERO if opaque else moderngl.ONE, moderngl.ONE)
        ctx.viewport = lay
        self._vao.render(moderngl.TRIANGLES, vertices=3)
        ctx.viewport = full

    def on_reload(self) -> None:
        """Hot reload: rebuild at the next `present`, in this context."""
        self._stale = True

    def _drop(self) -> None:
        staged = getattr(self, "_staged", {})
        meshes = getattr(self, "_meshes", {})
        held = [*(r for _, *made in meshes.values() for r in reversed(made)),
                *(staged[k] for k in sorted(staged, key=lambda k: not k.endswith("_vao"))),
                *(getattr(self, "_stage", None) or (None, None, None))[1:],
                *(getattr(self, "_mask", None) or (None, None, None))[1:]]
        for res in (self._dim_vao, self._dim, self._vao, self._prog, *held):
            if res is not None:
                try:
                    res.release()
                except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                    pass
        self._prog = self._vao = self._dim = self._dim_vao = None
        self._ext = {}
        self._staged, self._stage, self._mask, self._meshes = {}, None, None, {}

    # ---- step 5 ----

    def _build_stage(self) -> None:
        """Step 5's programs, in this context, once (again after a reload's `_drop`)."""
        if not hasattr(self, "_meshes"):
            self._meshes = {}
        if getattr(self, "_staged", None):
            return
        ctx, made = self.ctx, {}
        try:
            for name, fs in (("card", TESTCARD_FS), ("surf", SURFACE_FS),
                             ("poly", SURFACE_MASK_FS), ("marks", MARKS_FS),
                             ("slice", SLICE_FS), ("ground", GROUND_FS)):
                made[name] = ctx.program(vertex_shader=QUAD_VS, fragment_shader=fs)
                made[name + "_vao"] = ctx.vertex_array(made[name], [])
            made["mesh"] = ctx.program(vertex_shader=MESH_VS, fragment_shader=MESH_FS)
        except Exception:
            for res in made.values():
                res.release()
            raise
        self._staged = made
        self._card, self._card_vao = made["card"], made["card_vao"]

    def _stage_target(self, size: tuple[int, int]):
        """(texture, framebuffer) of `size`, steps 1–4's when step 5 runs; made again on a
        resize."""
        have = getattr(self, "_stage", None)
        size = (int(size[0]), int(size[1]))
        if have is not None and have[0] == size:
            return have[1], have[2]
        if have is not None:
            have[2].release()
            have[1].release()
        tex = self.ctx.texture(size, 4)
        fbo = self.ctx.framebuffer(color_attachments=[tex])
        self._stage = (size, tex, fbo)
        return tex, fbo

    def _mask_texture(self, s: surfaces.Surface, size: tuple[int, int]):
        """The display's masks as one channel at `size`, made again only when they or the
        size change: light passes inside any plain mask (everywhere, with none), and each
        inverted mask cuts its shape away."""
        key = (s.masks, (int(size[0]), int(size[1])))
        have = getattr(self, "_mask", None)
        if have is not None and have[0] == key:
            return have[1]
        if have is not None:
            have[2].release()
            have[1].release()
        ctx = self.ctx
        tex = ctx.texture(key[1], 1)
        fbo = ctx.framebuffer(color_attachments=[tex])
        fbo.use()
        plain = [m for m in s.masks if not m.invert]
        fbo.clear(0.0 if plain else 1.0, 0.0, 0.0, 1.0)
        ctx.enable(moderngl.BLEND)
        for m in plain + [m for m in s.masks if m.invert]:
            _gl(ctx, viewport=(0, 0, *key[1]),
                **({"blend_equation": moderngl.FUNC_ADD,
                    "blend_func": (moderngl.ZERO, moderngl.SRC_COLOR)} if m.invert else
                   {"blend_equation": moderngl.MAX}))
            _uniforms(self._staged["poly"], u_pts=_pairs(mask_px(m.points, key[1])),
                      u_n=len(m.points), u_feather=float(m.feather), u_invert=int(m.invert))
            self._staged["poly_vao"].render(moderngl.TRIANGLES, vertices=3)
        _gl(ctx, blend_equation=moderngl.FUNC_ADD)
        self._mask = (key, tex, fbo)
        return tex

    def _surface(self, ho: Handoff, size: tuple[int, int], fb, tex) -> None:
        """Step 5: `tex` (steps 1–4, or the test card) onto `fb` through the surface, then the
        handles."""
        ctx = self.ctx
        full = (0, 0, int(size[0]), int(size[1]))
        s = ho.surface if ho.surface is not None else surfaces.NONE
        masked = bool(s.on and s.masks)
        mask = self._mask_texture(s, size) if masked else None
        if s.on and s.pinned:
            tex.build_mipmaps()
            _gl(tex, filter=(moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR), anisotropy=16.0)
        else:
            _gl(tex, filter=(moderngl.LINEAR, moderngl.LINEAR))
        fb.use()
        _gl(ctx, viewport=full)
        ctx.disable(moderngl.BLEND)
        tex.use(location=0)
        if mask is not None:
            mask.use(location=1)
        use = surfaces.drawn(s)[:surfaces.MAX_SLICES]
        if s.on and any(sl.grid is not None for sl in use):
            self._slice_by_slice(use, size, mask, float(ho.bg_alpha))
        else:
            if self._meshes:
                self._forget_meshes()
            _uniforms(self._staged["surf"], u_src=0, u_mask=1, u_masked=int(masked),
                      **slice_uniforms(s, size),
                      u_size=(float(size[0]), float(size[1])), u_ground=float(ho.bg_alpha))
            self._staged["surf_vao"].render(moderngl.TRIANGLES, vertices=3)
        marks = ho.marks[:MAX_MARKS]
        if marks:
            w, h = full[2], full[3]
            flat = [(float(x) * w, (1.0 - float(y)) * h, float(k)) for x, y, k in marks]
            _uniforms(self._staged["marks"], u_marks=flat + [(0.0, 0.0, 0.0)] * (MAX_MARKS - len(flat)),
                      u_n=len(flat))
            ctx.enable(moderngl.BLEND)
            _gl(ctx, blend_equation=moderngl.FUNC_ADD,
                blend_func=(moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA,
                            moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA))
            self._staged["marks_vao"].render(moderngl.TRIANGLES, vertices=3)

    def _mesh(self, i: int, sl: surfaces.Slice, size: tuple[int, int]):
        """Slice `i`'s triangles as a vertex array on this context, tessellated again only
        when the slice or the window's size changes."""
        key = (sl, (int(size[0]), int(size[1])))
        have = self._meshes.get(i)
        if have is not None and have[0][1] == key[1] and (have[0][0] is sl or have[0] == key):
            return have[3]
        if have is not None:
            for res in reversed(have[1:]):
                res.release()
            del self._meshes[i]
        verts, idx = surfaces.tessellate(sl, key[1])
        ctx = self.ctx
        vbo = ctx.buffer(verts.tobytes())
        ibo = ctx.buffer(idx.tobytes())
        try:
            vao = ctx.vertex_array(self._staged["mesh"], [(vbo, "2f 2f 1f", "a_pos", "a_uv", "a_w")],
                                   index_buffer=ibo, index_element_size=4)
        except Exception:
            ibo.release()
            vbo.release()
            raise
        self._meshes[i] = (key, vbo, ibo, vao)
        return vao

    def _forget_meshes(self, keep=()) -> None:
        """Every slice's triangles but `keep`'s let go."""
        for i in [i for i in self._meshes if i not in keep]:
            for res in reversed(self._meshes.pop(i)[1:]):
                res.release()

    def _slice_by_slice(self, use, size: tuple[int, int], mask, ground: float) -> None:
        """Step 5 for slices `use` (`surfaces.drawn`'s) of which one is warped, onto the bound
        framebuffer: the ground, each slice over it in order (a warped one as its mesh, a
        flat one through its homography), then the masks."""
        ctx, staged = self.ctx, self._staged
        w, h = float(size[0]), float(size[1])
        ctx.clear(0.0, 0.0, 0.0, ground)
        ctx.enable(moderngl.BLEND)
        _gl(ctx, blend_equation=moderngl.FUNC_ADD, blend_func=(SRC1_ALPHA, ONE_MINUS_SRC1_ALPHA))
        used = set()
        for i, sl in enumerate(use):
            fwd = surfaces.gl_matrix(surfaces.homography(surfaces.WHOLE, sl.src))
            if sl.grid is not None:
                used.add(i)
                vao = self._mesh(i, sl, size)
                _uniforms(staged["mesh"], u_src=0, u_size=(w, h), u_fwd=fwd,
                          u_feather=float(sl.feather))
                vao.render(moderngl.TRIANGLES)
            else:
                back = surfaces.gl_matrix(surfaces.slice_maps(sl)[0])
                _uniforms(staged["slice"], u_src=0, u_back=back, u_fwd=fwd, u_size=(w, h),
                          u_dst=[(x * w, (1.0 - y) * h) for x, y in sl.dst],
                          u_feather=float(sl.feather))
                staged["slice_vao"].render(moderngl.TRIANGLES, vertices=3)
        self._forget_meshes(used)
        if mask is not None:
            _uniforms(staged["ground"], u_mask=1, u_ground=ground)
            staged["ground_vao"].render(moderngl.TRIANGLES, vertices=3)
        ctx.disable(moderngl.BLEND)

    def release(self) -> None:
        """Free the programs and arrays; call with this context current, every
        output's alike, before its window is destroyed: GL's vertex array numbers are
        per context. (On Apple's driver they aren't, so a wrong order is harmless there.)"""
        self._drop()
