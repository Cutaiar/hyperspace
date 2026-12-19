"""Pictures another process publishes, read into this process's GL context:
a panel process's side of `media.shared` and of ``panel:graph``.

**The seam** (`Pictures`). A panel in a process of its own cannot sample the
render context's textures, so its host hands its `ui_client.PanelClient`
one of these (``pictures=``); the client sends it every picture a page asks
for whose answer is a texture (`owns`: every kind but ``hue``, whose answer
is numbers). A panel in the engine's process has none, and draws the render
context's textures as they are. The seam answers in the in-process answers'
words (``glo``, ``uv0``, ``uv1``, ``size``, a node's ``made_from`` and
``shade``), so no page knows which it reads:

- ``canvas`` (``backdrop``, ``output``, ``on_air``): output 1's picture, the
  control API's ``output`` ``1`` (`surface.pictures.share`): the inset, the
  backdrop and output 1's node are one picture.
- ``node``, ``effect`` and ``thumb``: a cell of the engine's atlas of that
  kind, the names the pages asked for in a frame (`ask`) asked of one atlas,
  at most its `media.shared.CELLS`, those holding a cell first; the played
  effect tile (``play``) its loop.
- Any other kind (a swatch, a wireframe, a glyph, a patch's picture, a
  channel's): None, a picture the pages draw as empty.

**Holds.** The engine publishes a picture only while a client asks for it
(`media.shared.HOLD_S`). The seam asks again (`share`) while a page keeps
asking, `ASK_PART` of the answer's ``hold`` after the last ask, and an atlas
`CHANGED_S` after its names change and every `CELLS_S` while any lacks its
cell (a refusal, `REFUSED_S` after);
a picture no page asked for in `LET_GO_S` is let go here (its reader closed,
its texture freed) and the engine's hold runs out on its own, so a hidden
inset costs the engine nothing.

**Reading** (`Feed`, one per server, `frame`). Once a panel frame, the
render context current, each server's newest frame is read into a texture
of this context through `media_tex.MediaTextures` (a Syphon frame's
rectangle texture blitted into a 2D one). Every frame is read whether or not
the server signalled a new one. `Seen` counts the share of the server's
frames this reader saw, from the signals between two reads.

**Pace.** Two 60 Hz loops meeting through a new-frame signal miss frames:
a reader that reads at the phase the engine publishes at sees whichever of
two frames landed before it, and misses the other. `Pace` keeps the times
of the newest signals and says when to read (`wait`): half a period after
the frame they say is due, the moment furthest from any publish. The panel's loop
sleeps `Pictures.wait()` before its frame (`frame`), so it runs at the
engine's rate, locked half a frame behind it. `tools/picture_spike` measures
the share seen with the real reader (``--read paced``); a stand-in of two
jittered 60 Hz loops checks it on Linux (`tests/media/test_remote_pictures.py`).

**Pacing** (`Pacing`, the panel's ``--pace``, else ``machine.json``'s
``panel.pace``; `PACINGS`). How the panel's loop meets the display and the
engine: ``paced`` (the default) sleeps `Pictures.wait()` with the swap not
waiting on the display; ``vsync`` swaps on the display's refresh and reads
at the frame's start; ``late`` swaps on the refresh and reads the pictures
after the panel is drawn, just before it is rendered (`Pictures.late`,
`Pictures.read`); ``shown`` is ``paced`` while the inset is shown
(`Pictures.shown`) and ``vsync`` while not. `tools/picture_spike.pacing`
measures them against each other.

**The canvas out** (`GraphOut`). While the engine reads ``panel:graph`` from
this panel (the ``graph`` share's ``wanted``, asked as a hold is), the
canvas tap (`outputs.CanvasTap`) is armed each frame, so `replay.grab`
draws the canvas at the frame's end, and the newest grab is published under
the name the answer gave; once not wanted the publisher is closed.

**Platforms** (`for_this_mac`). On macOS the servers are Syphon's, read with
`media.syphon.SyphonSource` and published with `media.publish.SyphonOut`.
Elsewhere a stand-in (`Loopback`): a server published in this process is
read as it is (the tests run engine and panel in one process); one from
another process reads as a test pattern at the answer's size, so every part
but Syphon runs.

Render stack: moderngl and numpy; the share call, the publishers and the
readers are duck-typed."""

from __future__ import annotations

import math
import sys
import time
from collections import deque
from collections.abc import Callable, Mapping
from itertools import pairwise
from typing import Any

import moderngl
import numpy as np

from . import live
from .frame import TEX_2D, MediaFrame
from .shared import CELLS

FRAME_S = 1.0 / 60.0      # the period `Pace` assumes before it has heard two signals
KEEP = 32                 # the signals `Pace` reads the phase from (about half a second)
ASK_PART = 0.4            # a hold is asked again once this part of it has run
CHANGED_S = 0.05          # an atlas whose names changed is asked again after this at least
CELLS_S = 0.1             # an atlas with a name still lacking its cell is asked again this often
ATLAS_S = 0.5             # …and one whose every name has its cell, this often (its shades)
LET_GO_S = 0.5            # a picture no page asked for this long is let go
REFUSED_S = 1.0           # a picture the engine refused is asked again after this
PATTERN = (32, 18)        # the stand-in's test pattern, texels (scaled to the answer's size)

PACED, VSYNC, LATE, SHOWN = "paced", "vsync", "late", "shown"
PACINGS = (PACED, VSYNC, LATE, SHOWN)
FLOOR_S = 1 / 240         # a frame's least time while the swap does not wait on the display

ONAIR, NODE, EFFECT, THUMB, CANVAS, HUE = "onair", "node", "effect", "thumb", "canvas", "hue"
ATLAS_KINDS = (NODE, EFFECT, THUMB)
GL_UP = ([0.0, 1.0], [1.0, 0.0])        # a whole texture, GL's rows bottom first


class Seen:
    """The share of a server's frames a reader saw: at each read (`read`),
    the signals since the last read; one or more is a frame seen, and each
    past the first a frame replaced before it could be read."""

    def __init__(self) -> None:
        self.seen = 0
        self.missed = 0
        self._at: int | None = None

    def read(self, signalled: int) -> None:
        """A read, the server's signal count `signalled` at it."""
        if self._at is not None and signalled > self._at:
            self.seen += 1
            self.missed += signalled - self._at - 1
        self._at = signalled

    @property
    def share(self) -> float | None:
        """Frames seen over frames signalled since the first read; None before any."""
        n = self.seen + self.missed
        return self.seen / n if n else None


class Pace:
    """When to read a server whose frames come at a steady rate: half a
    period after the next frame its newest `KEEP` signals (`signal`, any
    thread: one append) say is due. The signals are numbered by their
    spacing (a gap of two periods is a frame the server skipped) and a line
    fitted through them, so one late or early signal moves the moment by a
    `KEEP`th of its lateness; its slope is the period, `period` before two
    signals."""

    def __init__(self, period: float = FRAME_S, keep: int = KEEP):
        self.period = period
        self.times: deque[float] = deque(maxlen=keep)

    def signal(self, t: float) -> None:
        self.times.append(t)

    def fit(self) -> tuple[float, float] | None:
        """(when the newest signal's frame was due, the period) as the line
        through the signals says; None before two."""
        ts = list(self.times)
        if len(ts) < 2:
            return None
        gaps = sorted(b - a for a, b in pairwise(ts) if 0.5 * self.period < b - a < 2.5 * self.period)
        step = gaps[len(gaps) // 2] if gaps else self.period
        ns = [0]
        for a, b in pairwise(ts):
            ns.append(ns[-1] + max(1, round((b - a) / step)))
        at0, p = _line(ns, ts, step)
        for _ in range(2):          # numbered again by the line: a wide gap of two jitters is one frame
            if not 0.5 * self.period < p < 2.5 * self.period:
                return ts[-1], step
            again = [round((t - at0) / p) for t in ts]
            if len(set(again)) < len(again):
                break
            ns = again
            at0, p = _line(ns, ts, p)
        if not 0.5 * self.period < p < 2.5 * self.period:
            return ts[-1], step
        return at0 + ns[-1] * p, p

    def spacing(self) -> float:
        """The period the signals say, else `period`."""
        got = self.fit()
        return self.period if got is None else got[1]

    def wait(self, now: float) -> float:
        """Seconds from `now` to the next moment to read (0 to one period);
        0 before two signals were heard."""
        got = self.fit()
        if got is None:
            return 0.0
        due, p = got
        return (due + p / 2 - now) % p


def _line(ns: list[int], ts: list[float], step: float) -> tuple[float, float]:
    """The least-squares line through (`ns`, `ts`): (its time at 0, its slope);
    `step` its slope when every n is one."""
    mn, mt = sum(ns) / len(ns), sum(ts) / len(ts)
    var = sum((n - mn) ** 2 for n in ns)
    p = sum((n - mn) * (t - mt) for n, t in zip(ns, ts, strict=True)) / var if var else step
    return mt - mn * p, p


class Feed:
    """One server read: `source` (`gl_poll()` → a `MediaFrame` or None, and
    `signalled`, its new-frame count) made a texture of `textures`'s context
    under `name` once a frame (`read`), the render context current; `seen`
    and `pace` hear it."""

    def __init__(self, server: str, source: Any, textures: Any, pace: Pace | None = None):
        self.server, self.source, self.textures = server, source, textures
        self.pace = pace
        self.seen = Seen()
        self.tex: Any = None
        self.resized = False     # a late read left a frame of another size to the next early one
        self.used = 0.0          # when a page last asked for it

    def read(self, late: bool = False) -> Any:
        """The newest frame made this feed's texture. `late`: the frame's
        draw already names the texture, so a frame of another size (whose
        texture is made anew, the old one freed) is left to the next early
        read (`resized`)."""
        f = self.source.gl_poll()
        if late and f is not None and self.tex is not None and _size(f) != tuple(self.tex.size):
            self.resized = True
            return self.tex
        self.resized = False
        self.seen.read(int(getattr(self.source, "signalled", 0)))
        self.tex = self.textures.texture(self.server, f) if f is not None else None
        return self.tex

    def close(self) -> None:
        drop = getattr(self.source, "_drop", None) or getattr(self.source, "close", None)
        if drop is not None:
            live._quiet(drop)


def _size(f: MediaFrame) -> tuple[int, int]:
    if f.tex_size is not None:
        return int(f.tex_size[0]), int(f.tex_size[1])
    px = f.pixels
    return (0, 0) if px is None else (int(px.shape[1]), int(px.shape[0]))


class _Wish:
    """One picture as the pages ask for it and the engine last answered it."""

    def __init__(self, kind: str) -> None:
        self.kind = kind
        self.names: dict[str, str] = {}       # an atlas's names this frame (→ how, for a node)
        self.play: str | None = None
        self.asked: dict[str, str] | None = None    # the names of the last ask
        self.asked_play: str | None = None
        self.at = -math.inf                    # when it was last asked
        self.used = -math.inf                  # when a page last asked for it
        self.answer: dict[str, Any] | None = None
        self.error = ""


class Pictures:
    """The panel process's pictures (see the module). `open_feed(server,
    pace)` makes a server's source; `textures` is this context's
    `media_tex.MediaTextures` (made on the first frame when None); `graph`
    a `GraphOut` or None. `attach(share)` is the client's: `share(kind, pid,
    ids)` asks the engine (`Surface.share_picture`)."""

    def __init__(self, open_feed: Callable[[str, Pace | None], Any], *, ctx: Any = None,
                 textures: Any = None, graph: GraphOut | None = None, pattern: bool = False,
                 clock: Callable[[], float] = time.monotonic):
        self.open_feed, self.ctx, self.textures = open_feed, ctx, textures
        self.graph, self.pattern, self.clock = graph, pattern, clock
        self.share: Callable[..., Any] | None = None
        self.wishes: dict[str, _Wish] = {}
        self.feeds: dict[str, Feed] = {}       # server → its reader
        self.asks = 0                          # asks sent to the engine
        self.late = False                      # the frame's read is `read(late=True)`, before rendering
        self._graph_at = -math.inf
        self._patterns: dict[str, Any] = {}

    def attach(self, share: Callable[..., Any]) -> None:
        self.share = share

    @staticmethod
    def owns(kind: str) -> bool:
        """Is a `kind` picture's answer a texture (so this seam's)?"""
        return kind != HUE

    # ---- the pages' side

    def _wish(self, key: str, kind: str) -> _Wish:
        w = self.wishes.get(key)
        if w is None:
            w = self.wishes[key] = _Wish(kind)
        w.used = self.clock()
        return w

    def ask(self, kind: str, ids: Any, play: str | None = None) -> None:
        """A page shows these pictures of `kind` this frame (`PanelClient.ask_pictures`)."""
        if kind == CANVAS:
            if any(True for _ in ids):
                self._wish(ONAIR, ONAIR)
        elif kind in ATLAS_KINDS:
            w = self._wish(kind, kind)
            w.names.update(dict(ids) if isinstance(ids, Mapping) else dict.fromkeys(ids, ""))
            if kind == EFFECT and play is not None:
                w.play = play

    def picture(self, kind: str, pid: str, at: float | None = None) -> dict[str, Any] | None:
        """Picture `pid` of `kind` as a texture of this context, in the
        in-process answer's words (see the module); None while there is none."""
        if kind == CANVAS:
            w = self._wish(ONAIR, ONAIR)
            return self._whole(w)
        if kind not in ATLAS_KINDS:
            return None         # DEBT: panel-process-pictures
        w = self._wish(kind, kind)
        if kind == EFFECT and at is not None:
            w.play = pid
        return self._cell(w, pid)

    def _feed_of(self, w: _Wish) -> Feed | None:
        server = (w.answer or {}).get("server")
        return self.feeds.get(server) if isinstance(server, str) else None

    def _texture(self, w: _Wish) -> Any:
        """`w`'s picture as a texture: its reader's, else the stand-in's pattern."""
        feed = self._feed_of(w)
        tex = feed.tex if feed is not None else None
        if tex is None and self.pattern and w.answer is not None and w.answer.get("frame"):
            tex = self._pattern(w.kind)
        return tex

    def _whole(self, w: _Wish) -> dict[str, Any] | None:
        tex = self._texture(w)
        if tex is None:
            return None
        size = (w.answer or {}).get("size") or list(tex.size)
        return {"glo": int(tex.glo), "uv0": list(GL_UP[0]), "uv1": list(GL_UP[1]),
                "size": [int(size[0]), int(size[1])]}

    def _cell(self, w: _Wish, name: str) -> dict[str, Any] | None:
        cell = ((w.answer or {}).get("cells") or {}).get(name)
        if cell is None:
            return None
        tex = self._texture(w)
        if tex is None:
            return None
        _x, _y, cw, ch = cell["rect"]
        out = {"glo": int(tex.glo), "uv0": list(cell["uv0"]), "uv1": list(cell["uv1"]),
               "size": [int(cw), int(ch)]}
        if w.kind == NODE:
            out["made_from"] = [int(cw), int(ch)]
            out["shade"] = float(cell.get("shade", 1.0))
        return out

    def _pattern(self, kind: str) -> Any:
        """The stand-in's test pattern for `kind`: a checker, a colour a kind."""
        tex = self._patterns.get(kind)
        if tex is None and self.ctx is not None:
            w, h = PATTERN
            hue = {ONAIR: (220, 40, 60), NODE: (40, 160, 220), EFFECT: (200, 160, 40)}.get(kind, (120, 200, 90))
            on = ((np.add.outer(np.arange(h), np.arange(w)) % 2) == 0)[..., None]
            px = np.where(on, np.array([*hue, 255], np.uint8), np.array([24, 24, 28, 255], np.uint8))
            tex = self._patterns[kind] = self.ctx.texture((w, h), 4, px.astype(np.uint8).tobytes())
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        return tex

    # ---- once a panel frame, first, the render context current

    def wait(self) -> float:
        """Seconds the panel's loop sleeps before its frame so it reads
        output 1's picture at the best moment (`Pace`); 0 while it reads none."""
        w = self.wishes.get(ONAIR)
        feed = self._feed_of(w) if w is not None else None
        return feed.pace.wait(self.clock()) if feed is not None and feed.pace is not None else 0.0

    @property
    def shown(self) -> bool:
        """Does a page draw the inset (output 1's picture)?"""
        return ONAIR in self.wishes

    def frame(self) -> None:
        """What the pages asked for last frame asked of the engine when due
        (see the module's holds), what none asked for let go, the canvas's
        want asked, and every server's newest frame read; with `late`, only
        a new server's and one a late read left (`Feed.resized`), the rest
        read by `read(late=True)` before the frame renders. Never raises."""
        now = self.clock()
        for key in [k for k, w in self.wishes.items() if now - w.used >= LET_GO_S]:
            del self.wishes[key]
        for key, w in self.wishes.items():
            if self._due(w, now):
                try:
                    self._ask(key, w, now)
                except Exception as e:  # noqa: BLE001 — an ask that fails is asked again later
                    w.answer, w.error = None, f"{type(e).__name__}: {e}"
            if w.kind in ATLAS_KINDS:
                w.names, w.play = {}, None
        if self.graph is not None:
            self._ask_graph(self.graph, now)
        servers = {s for w in self.wishes.values()
                   if isinstance(s := (w.answer or {}).get("server"), str)}
        for server in [s for s in self.feeds if s not in servers]:
            self.feeds.pop(server).close()
        if self.textures is None and self.ctx is not None and servers:
            from ..media_tex import MediaTextures
            self.textures = MediaTextures(self.ctx)
        if self.textures is not None:
            self.textures.keep(servers)
        for server in sorted(servers - set(self.feeds)):
            pace = Pace()
            self.feeds[server] = Feed(server, self.open_feed(server, pace), self.textures, pace)
        for feed in self.feeds.values():
            if not self.late or feed.tex is None or feed.resized:
                self._read(feed, False)

    def read(self, late: bool = True) -> None:
        """Every server's newest frame read into its texture; `late`: after
        the frame's draw named the textures (see `Feed.read`). Never raises."""
        for feed in self.feeds.values():
            self._read(feed, late)

    @staticmethod
    def _read(feed: Feed, late: bool) -> None:
        try:
            feed.read(late)
        except Exception:  # noqa: BLE001 — a picture that will not read draws nothing
            feed.tex = None

    def _due(self, w: _Wish, now: float) -> bool:
        """Is `w` to be asked of the engine now (see the module's holds)?"""
        if w.kind in ATLAS_KINDS and not w.names:
            return False
        if w.answer is None:
            return now - w.at >= (REFUSED_S if w.error else CELLS_S)
        hold = float(w.answer.get("hold") or 1.0)
        if w.kind not in ATLAS_KINDS:
            return now - w.at >= ASK_PART * hold
        if self._capped(w) != w.asked or w.play != w.asked_play:
            return now - w.at >= CHANGED_S
        cells = w.answer.get("cells") or {}
        every = CELLS_S if any(n not in cells for n in w.names) else ATLAS_S
        return now - w.at >= min(every, ASK_PART * hold)

    def _ask(self, key: str, w: _Wish, now: float) -> None:
        if self.share is None:
            return
        w.at = now
        if w.kind == ONAIR:
            got = self.share("output", "1", None)
        else:
            names = self._capped(w)
            hows = {n: h for n, h in names.items() if h}
            ids: Any = hows if w.kind == NODE and hows else list(names)
            got = self.share(w.kind, w.play or "", ids)
            w.asked, w.asked_play = names, w.play
        self.asks += 1
        if isinstance(got, dict):
            w.answer, w.error = got, str(got.get("error", ""))
        else:
            w.answer, w.error = None, str(getattr(got, "words", got) or "refused")

    @staticmethod
    def _capped(w: _Wish) -> dict[str, str]:
        """`w`'s names, at most an atlas's cells: those holding a cell first,
        then the rest in the order the pages asked."""
        cells = (w.answer or {}).get("cells") or {}
        order = [n for n in w.names if n in cells] + [n for n in w.names if n not in cells]
        return {n: w.names[n] for n in order[:CELLS]}

    def _ask_graph(self, g: GraphOut, now: float) -> None:
        hold = float((g.answer or {}).get("hold") or 1.0)
        try:
            if self.share is not None and now - self._graph_at >= ASK_PART * hold:
                self._graph_at = now
                self.asks += 1
                got = self.share("graph", "", None)
                g.answer = got if isinstance(got, dict) else None
            g.frame(self.ctx)
        except Exception as e:  # noqa: BLE001 — the canvas out must not take the panel down
            g.error = f"{type(e).__name__}: {e}"

    def seen(self) -> dict[str, float | None]:
        """Each server's share of frames seen (`Seen`), by server."""
        return {s: f.seen.share for s, f in self.feeds.items()}

    def close(self) -> None:
        """Every reader closed and every texture freed; this context current."""
        for feed in self.feeds.values():
            feed.close()
        self.feeds.clear()
        self.wishes.clear()
        for tex in self._patterns.values():
            live._quiet(tex.release)
        self._patterns.clear()
        if self.textures is not None:
            live._quiet(self.textures.release)
        if self.graph is not None:
            self.graph.close()


class Pacing:
    """How the panel's loop keeps pace (see the module's pacing): `mode`
    one of `PACINGS`; `interval(n)` sets the window's swap interval
    (``glfw.swap_interval``), called only when it changes. `before(pics)`
    starts a frame (the interval set, `pics.late` set, the sleep slept),
    `after()` ends it (a frame whose swap did not wait takes `floor` at
    least)."""

    def __init__(self, mode: str, interval: Callable[[int], None], *, floor: float = FLOOR_S,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.perf_counter):
        if mode not in PACINGS:
            raise ValueError(f"no pacing {mode!r}: {', '.join(PACINGS)}")
        self.mode, self.interval, self.floor = mode, interval, floor
        self.sleep, self.clock = sleep, clock
        self.vsync: bool | None = None       # the interval last set: True, 1
        self.began = clock()

    def wants_vsync(self, shown: bool) -> bool:
        return self.mode in (VSYNC, LATE) or (self.mode == SHOWN and not shown)

    def before(self, pics: Any) -> None:
        v = self.wants_vsync(bool(pics.shown))
        if v != self.vsync:
            self.interval(1 if v else 0)
            self.vsync = v
        pics.late = self.mode == LATE
        if not v:
            wait = pics.wait()
            if wait > 0:
                self.sleep(wait)
        self.began = self.clock()

    def after(self) -> None:
        if not self.vsync:
            spare = self.floor - (self.clock() - self.began)
            if spare > 0:
                self.sleep(spare)


def pacing_of(chosen: Any) -> str:
    """The pacing a word names (a flag's, ``machine.json``'s), else `PACED`."""
    return chosen if chosen in PACINGS else PACED


class GraphOut:
    """The panel's GRAPH canvas, published while the engine reads
    ``panel:graph`` from this panel (see the module). `tap` is the canvas's
    `outputs.CanvasTap` (`want`, `tex`, `frame_no`, `at`), `make(name, ctx)`
    a publisher (`media.publish.SyphonOut`)."""

    def __init__(self, tap: Any, make: Callable[[str, Any], Any]):
        self.tap, self.make = tap, make
        self.answer: dict[str, Any] | None = None
        self.out: Any = None
        self.name = ""
        self.sent = 0          # the grab last published (its `frame_no`)
        self.published = 0     # canvases published
        self.error = ""

    @property
    def wanted(self) -> bool:
        return bool((self.answer or {}).get("wanted"))

    def frame(self, ctx: Any) -> None:
        """This frame: while wanted, the tap armed (so this frame's end grabs
        the canvas) and the newest grab published; else the publisher closed."""
        name = (self.answer or {}).get("server")
        if not self.wanted or not isinstance(name, str):
            self._close()
            return
        if self.out is not None and name != self.name:
            self._close()
        if self.out is None:
            self.out, self.name = self.make(name, ctx), name
        self.tap.want()
        n = int(getattr(self.tap, "frame_no", 0))
        tex = getattr(self.tap, "tex", None)
        if n and n != self.sent and tex is not None:
            self.out.publish(tex, float(getattr(self.tap, "at", 0.0)))
            self.sent, self.published = n, self.published + 1

    def _close(self) -> None:
        out, self.out, self.name = self.out, None, ""
        if out is not None:
            live._quiet(out.close)

    def close(self) -> None:
        self._close()


# ---- the stand-in: a server published in this process, read as it is


class LoopOut:
    """A stand-in publisher (`media.publish.Publisher`'s duck type) of
    `loop`: the texture handed over kept, its count moved, each reader told."""

    kind = "loopback"

    def __init__(self, loop: Loopback, name: str, ctx: Any = None):
        self.loop, self.name, self.ctx = loop, name, ctx
        self.status, self.fps, self.readback_ms = "waiting", 0.0, 0.0
        self.tex: Any = None
        self.t = 0.0
        self.frames = 0
        loop.servers[name] = self

    def publish(self, tex: Any, t: float) -> None:
        self.tex, self.t = tex, float(t)
        self.frames += 1
        self.status = "sending"
        for heard in list(self.loop.heard.get(self.name, ())):
            heard(self.loop.clock())

    def fail(self, why: str) -> None:
        self.status = f"error: {why}"

    def close(self) -> None:
        if self.loop.servers.get(self.name) is self:
            del self.loop.servers[self.name]


class LoopIn:
    """A stand-in reader of `loop`'s server `name`: its newest texture as a
    GPU frame (the same context, or one sharing it), and its count as
    `signalled`; None while no server of that name publishes here."""

    def __init__(self, loop: Loopback, name: str, pace: Pace | None = None):
        self.loop, self.name, self.pace = loop, name, pace
        self.signalled = 0
        if pace is not None:
            loop.heard.setdefault(name, []).append(pace.signal)

    def gl_poll(self) -> MediaFrame | None:
        out = self.loop.servers.get(self.name)
        if out is None or out.tex is None:
            return None
        self.signalled = out.frames
        size = (int(out.tex.size[0]), int(out.tex.size[1]))
        return MediaFrame(None, out.t, out.frames, texture=int(out.tex.glo), tex_size=size,
                          tex_target=TEX_2D)

    def close(self) -> None:
        if self.pace is not None:
            heard = self.loop.heard.get(self.name, [])
            if self.pace.signal in heard:
                heard.remove(self.pace.signal)


class Loopback:
    """Servers published and read in one process: `out(name, ctx)` a
    publisher, `source(name, pace)` a reader (see the module)."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.servers: dict[str, LoopOut] = {}
        self.heard: dict[str, list[Callable[[float], None]]] = {}

    def out(self, name: str, ctx: Any = None) -> LoopOut:
        return LoopOut(self, name, ctx)

    def source(self, name: str, pace: Pace | None = None) -> LoopIn:
        return LoopIn(self, name, pace)


# ---- macOS: Syphon


class SyphonFeeds:
    """Syphon servers read by name in this process (`open`): one server
    directory, made on this (the main) thread, whose run loop the window
    system's event poll spins, and a `media.syphon.SyphonSource` per server,
    read every frame and heard by its `Pace`."""

    LOOKUP_S = 0.5      # a server's description looked up again this often while found

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        syphon = live.need("syphon")
        self.clock = clock
        self.dir = syphon.SyphonServerDirectory()
        self._found: dict[str, tuple[Any, float]] = {}

    def by_name(self, server: str) -> Any:
        got = self._found.get(server)
        now = self.clock()
        if got is not None and now - got[1] < self.LOOKUP_S:
            return got[0]
        desc = next((d for d in self.dir.servers if d.name == server), None)
        self._found[server] = (desc, now)
        return desc

    def open(self, server: str, pace: Pace | None = None) -> Any:
        from .syphon import SyphonSource

        src = SyphonSource(f"syphon:{server}", lambda: self.by_name(server), clock=self.clock,
                           every_frame=True, heard=pace.signal if pace is not None else None)
        src._opened()
        return src

    def close(self) -> None:
        live._quiet(self.dir.close)


def engine_shared(clock: Callable[[], float] = time.monotonic) -> Any:
    """The engine's shared pictures for a panel in another process
    (`media.shared.Shared`): published over Syphon on macOS, else to a
    stand-in that keeps each picture and does nothing with it, so a panel
    process elsewhere is told the frames move and draws its test pattern."""
    from .shared import Shared

    if sys.platform == "darwin":
        from .publish import SyphonOut

        return Shared(SyphonOut, clock=clock)
    return Shared(Loopback(clock).out, kind=LoopOut.kind, clock=clock)


def for_this_mac(ctx: Any, *, tap: Any = None, clock: Callable[[], float] = time.monotonic,
                 loop: Loopback | None = None) -> Pictures:
    """The seam a panel process hands its client (see the module's
    platforms): Syphon on macOS, else the stand-in; with `tap` (the canvas's
    `outputs.CanvasTap`) its GRAPH canvas published as ``panel:graph``."""
    if sys.platform == "darwin" and loop is None:
        from .publish import SyphonOut

        feeds = SyphonFeeds(clock)
        graph = GraphOut(tap, SyphonOut) if tap is not None else None
        return Pictures(feeds.open, ctx=ctx, graph=graph, clock=clock)
    loop = loop if loop is not None else Loopback(clock)    # DEBT: panel-process-pictures
    graph = GraphOut(tap, loop.out) if tap is not None else None
    return Pictures(loop.source, ctx=ctx, graph=graph, pattern=True, clock=clock)
