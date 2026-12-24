"""Pictures another process publishes, read into this process's GL context:
a panel process's side of `media.shared` and of ``panel:graph``.

**The seam** (`Pictures`). A panel in a process of its own cannot sample the
render context's textures, so its host hands its `ui_client.PanelClient`
one of these (``pictures=``); the client sends it every picture a page asks
for whose answer is a texture (`owns`: every kind but ``hue``, whose answer
is numbers). A client on the render context (a test, a screenshot tool) has
none, and draws its textures as they are. The seam answers in the in-process answers'
words (``glo``, ``uv0``, ``uv1``, ``size``, a node's ``made_from`` and
``shade``), so no page knows which it reads:

- ``canvas`` (``backdrop``, ``output``, ``on_air``), ``wire`` and
  ``channel``: a whole picture, asked of the engine by its id
  (`surface.pictures.share`), which answers where it is published and the
  corners of the picture in it. A canvas picture is output 1's wherever it
  is the room's, so the inset, the backdrop and output 1's node read one
  server then. A whole picture is asked again every `WHOLE_S`, as which
  picture it is (the decks) and its corners (a channel's rows) follow the
  engine, and as soon as its id changes (a wire's size).
- ``node``, ``effect``, ``thumb``, ``swatch`` and ``patch``: a cell of the
  engine's atlas of that kind, the names the pages asked for in a frame
  (`ask`) asked a page at a time, each page at most `media.shared.CELLS`
  (`_paged`): a name keeps its page while it is asked, and the pages past
  the first are atlases of their own, at most `media.shared.PAGES`; the
  played effect tile (``play``) its loop.
- ``glyph``: drawn here, not asked of the engine. A glyph is the
  catalog's shape at a fixed angle, so this process makes the glyphs'
  atlas itself (`glyphs.ShapeGlyphs`, off its frame thread, on the first
  ask) and answers a glyph's cell in it.
- ``pick``: likewise read here (`pickpics.PickPictures`): the image is shipped with the app.

**Holds.** The engine publishes a picture only while a client asks for it
(`media.shared.HOLD_S`). The seam asks again (`share`) while a page keeps
asking, `ASK_PART` of the answer's ``hold`` after the last ask, and an atlas
`CHANGED_S` after its names change and every `CELLS_S` while any lacks its
cell (a refusal, `REFUSED_S` after);
a picture no page asked for in `LET_GO_S` is let go here (its reader closed,
its texture freed) and the engine's hold runs out on its own, so a hidden
picture costs the engine nothing.

**Reading** (`Feed`, one per server, `frame`). Once a panel frame, the
render context current, each server's newest frame is read into a texture
of this context through `media_tex.MediaTextures` (a Syphon frame's
rectangle texture blitted into a 2D one), once per change of the server's
surface: a panel frame that finds it unchanged copies nothing. The surface is
looked at itself, not its signal, which may come a frame late. A picture that
stops changing is held while its server is there. `Seen` counts the share of the server's
frames this reader saw, from the signals between two reads.

**Pace.** Two 60 Hz loops that meet miss frames:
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
`Pictures.read`); ``shown`` is ``paced`` while output 1's picture is shown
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
but Syphon runs. DEBT `panel-pictures-off-macos`.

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

from .. import gpu
from . import live
from .frame import TEX_2D, MediaFrame
from .shared import CELLS, PAGES

FRAME_S = 1.0 / 60.0      # the period `Pace` assumes before it has heard two signals
KEEP = 32                 # the signals `Pace` reads the phase from (about half a second)
ASK_PART = 0.4            # a hold is asked again once this part of it has run
CHANGED_S = 0.05          # an atlas whose names changed is asked again after this at least
CELLS_S = 0.1             # an atlas with a name still lacking its cell is asked again this often
ATLAS_S = 0.5             # …and one whose every name has its cell, this often (its shades)
LET_GO_S = 0.5            # a picture no page asked for this long is let go
REFUSED_S = 1.0           # a picture the engine refused is asked again after this
WHOLE_S = 0.25            # a whole picture is asked again this often: which it is and its corners follow the engine
PATTERN = (32, 18)        # the stand-in's test pattern, texels (scaled to the answer's size)

PACED, VSYNC, LATE, SHOWN = "paced", "vsync", "late", "shown"
PACINGS = (PACED, VSYNC, LATE, SHOWN)
FLOOR_S = 1 / 240         # a frame's least time, whatever the swap waits for
STRETCHED_S = FRAME_S     # the most of a frame that a pressed engine's slowdown multiplies

NODE, EFFECT, THUMB, CANVAS, HUE = "node", "effect", "thumb", "canvas", "hue"
SWATCH, PATCH, WIRE, CHANNEL, GLYPH = "swatch", "patch", "wire", "channel", "glyph"
PICK = "pick"
ATLAS_KINDS = (NODE, EFFECT, THUMB, SWATCH, PATCH)
WHOLE_KINDS = (CANVAS, WIRE, CHANNEL)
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


class _Ask:
    """One picture asked of the engine (a whole picture, or one page of an
    atlas): what was asked and what the engine last answered."""

    def __init__(self) -> None:
        self.asked: dict[str, str] | None = None    # an atlas page's names at the last ask
        self.asked_play: str | None = None
        self.asked_pid = ""                    # a whole picture's id at the last ask
        self.at = -math.inf                    # when it was last asked
        self.answer: dict[str, Any] | None = None
        self.error = ""


class _Wish:
    """One picture as the pages ask for it: a whole picture (a ``canvas``,
    ``wire`` or ``channel`` one) asked as one `_Ask`, or every
    name of an atlas kind, asked a page each (`pages`)."""

    def __init__(self, kind: str, pid: str = "") -> None:
        self.kind = kind
        self.pid = pid                         # a whole picture's id as the engine is asked it
        self.names: dict[str, str] = {}       # an atlas's names this frame (→ how, for a node)
        self.play: str | None = None
        self.used = -math.inf                  # when a page last asked for it
        self.pages: list[_Ask] = [_Ask()]

    @property
    def answer(self) -> dict[str, Any] | None:
        return self.pages[0].answer


class Pictures:
    """The panel process's pictures (see the module). `open_feed(server,
    pace)` makes a server's source; `textures` is this context's
    `media_tex.MediaTextures` (made on the first frame when None); `graph`
    a `GraphOut` or None; `glyphs(ctx)` makes the shape glyphs' atlas
    (`glyphs.ShapeGlyphs`); `done()` is called as the seam closes, its
    readers closed. `attach(share)` is the client's: `share(kind,
    pid, ids, page)` asks the engine (`Surface.share_picture`), None while
    its answer is on its way, which is asked again at the next `frame`."""

    def __init__(self, open_feed: Callable[[str, Pace | None], Any], *, ctx: Any = None,
                 textures: Any = None, graph: GraphOut | None = None, pattern: bool = False,
                 clock: Callable[[], float] = time.monotonic, glyphs: Callable[[Any], Any] | None = None,
                 done: Callable[[], None] | None = None):
        self.done = done
        self.open_feed, self.ctx, self.textures = open_feed, ctx, textures
        self.graph, self.pattern, self.clock = graph, pattern, clock
        self.share: Callable[..., Any] | None = None
        self.wishes: dict[str, _Wish] = {}
        self.feeds: dict[str, Feed] = {}       # server → its reader
        self.asks = 0                          # asks sent to the engine
        self.late = False                      # the frame's read is `read(late=True)`, before rendering
        self.make_glyphs = glyphs if glyphs is not None else _shape_glyphs
        self.glyphs: Any = None                # the shape glyphs, made on the first ask
        self.picks: Any = None                 # the choices' images, likewise
        self._graph_at = -math.inf
        self._patterns: dict[str, Any] = {}

    def attach(self, share: Callable[..., Any]) -> None:
        """`share` asks from now on: a new session's, so every picture is
        asked of its engine at the next `frame`, none waiting out a hold
        another engine gave."""
        if self.share is not None and share is not self.share:
            for w in self.wishes.values():
                for a in w.pages:
                    a.at = -math.inf
            self._graph_at = -math.inf
        self.share = share

    @staticmethod
    def owns(kind: str) -> bool:
        """Is a `kind` picture's answer a texture (so this seam's)?"""
        return kind != HUE

    # ---- the pages' side

    def _wish(self, key: str, kind: str, pid: str = "") -> _Wish:
        w = self.wishes.get(key)
        if w is None:
            w = self.wishes[key] = _Wish(kind, pid)
        elif pid:
            w.pid = pid
        w.used = self.clock()
        return w

    def ask(self, kind: str, ids: Any, play: str | None = None) -> None:
        """A page shows these pictures of `kind` this frame (`PanelClient.ask_pictures`)."""
        if kind in WHOLE_KINDS:
            for pid in ids:
                self._wish(*_whole_of(kind, pid))
        elif kind == GLYPH:
            self._glyphs().want()
        elif kind == PICK:
            if self.picks is None and self.ctx is not None:
                self.picks = _pick_pictures(self.ctx)
            if self.picks is not None:
                self.picks.want(ids)
        elif kind in ATLAS_KINDS:
            w = self._wish(kind, kind)
            w.names.update(dict(ids) if isinstance(ids, Mapping) else dict.fromkeys(ids, ""))
            if kind == EFFECT and play is not None:
                w.play = play

    def picture(self, kind: str, pid: str, at: float | None = None) -> dict[str, Any] | None:
        """Picture `pid` of `kind` as a texture of this context, in the
        in-process answer's words (see the module); None while there is none.
        Only an ask holds a picture: drawing one no page asks for asks the
        engine nothing."""
        if kind == GLYPH:
            return self._glyph(pid)
        if kind == PICK:
            return None if self.picks is None else _cell_of(self.picks.picture(pid))
        if kind not in WHOLE_KINDS and kind not in ATLAS_KINDS:
            return None
        w = self.wishes.get(_whole_of(kind, pid)[0] if kind in WHOLE_KINDS else kind)
        if w is None:
            return None
        if kind in WHOLE_KINDS:
            return self._whole(w)
        if kind == EFFECT and at is not None:
            w.play = pid
        return self._cell(w, pid)

    def _glyphs(self) -> Any:
        if self.glyphs is None and self.ctx is not None:
            self.glyphs = self.make_glyphs(self.ctx)
        return self.glyphs if self.glyphs is not None else _NoGlyphs()

    def _glyph(self, pid: str) -> dict[str, Any] | None:
        return _cell_of(self.glyphs.picture(int(pid)) if self.glyphs is not None and pid.isdecimal()
                        else None)

    def _feed_of(self, a: _Ask) -> Feed | None:
        server = (a.answer or {}).get("server")
        return self.feeds.get(server) if isinstance(server, str) else None

    def _texture(self, kind: str, a: _Ask) -> Any:
        """`a`'s picture as a texture: its reader's, else the stand-in's pattern."""
        feed = self._feed_of(a)
        tex = feed.tex if feed is not None else None
        if (tex is None and self.pattern and a.answer is not None and a.answer.get("frame")
                and isinstance(a.answer.get("server"), str)):
            tex = self._pattern(kind)
        return tex

    def _whole(self, w: _Wish) -> dict[str, Any] | None:
        a = w.pages[0]
        tex = self._texture(w.kind, a)
        if tex is None:
            return None
        ans = a.answer or {}
        size = ans.get("size") or list(tex.size)
        uv0, uv1 = ans.get("uv0") or GL_UP[0], ans.get("uv1") or GL_UP[1]
        return {"glo": int(tex.glo), "uv0": list(uv0), "uv1": list(uv1),
                "size": [int(size[0]), int(size[1])]}

    def _cell(self, w: _Wish, name: str) -> dict[str, Any] | None:
        for a in w.pages:
            cell = ((a.answer or {}).get("cells") or {}).get(name)
            if cell is not None:
                break
        else:
            return None
        tex = self._texture(w.kind, a)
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
            hue = {CANVAS: (220, 40, 60), NODE: (40, 160, 220), EFFECT: (200, 160, 40)}.get(kind, (120, 200, 90))
            on = ((np.add.outer(np.arange(h), np.arange(w)) % 2) == 0)[..., None]
            px = np.where(on, np.array([*hue, 255], np.uint8), np.array([24, 24, 28, 255], np.uint8))
            tex = self._patterns[kind] = self.ctx.texture((w, h), 4, px.astype(np.uint8).tobytes())
            tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        return tex

    # ---- once a panel frame, first, the render context current

    def wait(self) -> float:
        """Seconds the panel's loop sleeps before its frame so it reads
        output 1's picture at the best moment (`Pace`); 0 while it reads none."""
        server = next((s for w in self.wishes.values() if w.kind == CANVAS
                       for a in w.pages if isinstance(s := (a.answer or {}).get("server"), str)), None)
        feed = self.feeds.get(server) if server is not None else None
        return feed.pace.wait(self.clock()) if feed is not None and feed.pace is not None else 0.0

    @property
    def shown(self) -> bool:
        """Does a page draw output 1's picture (the inset, the backdrop, its node)?"""
        return any(w.kind == CANVAS for w in self.wishes.values())

    def frame(self) -> None:
        """What the pages asked for last frame asked of the engine when due
        (see the module's holds), what none asked for let go, the canvas's
        want asked, the glyphs made once drawn, and every server's newest
        frame read; with `late`, only a new server's and one a late read
        left (`Feed.resized`), the rest read by `read(late=True)` before the
        frame renders. Never raises."""
        now = self.clock()
        for key in [k for k, w in self.wishes.items() if now - w.used >= LET_GO_S]:
            del self.wishes[key]
        for w in self.wishes.values():
            if w.kind in ATLAS_KINDS and not w.names:
                w.play = None
                continue            # no page asked this frame: its pages kept as they are, none asked
            pages = self._paged(w) if w.kind in ATLAS_KINDS else [{}]
            del w.pages[max(len(pages), 1):]
            while len(w.pages) < len(pages):
                w.pages.append(_Ask())
            for p, names in enumerate(pages):
                a = w.pages[p]
                if self._due(w, a, names, now):
                    try:
                        self._ask(w, a, p, names, now)
                    except Exception as e:  # noqa: BLE001 — an ask that fails is asked again later
                        a.answer, a.error = None, f"{type(e).__name__}: {e}"
            if w.kind in ATLAS_KINDS:
                w.names, w.play = {}, None
        if self.graph is not None:
            self._ask_graph(self.graph, now)
        if self.glyphs is not None:
            try:
                self.glyphs.make()
            except Exception:  # noqa: BLE001, S110 — a map without glyphs still names its shapes
                pass
        if self.picks is not None:
            self.picks.make()
        servers = {s for w in self.wishes.values() for a in w.pages
                   if isinstance(s := (a.answer or {}).get("server"), str)}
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

    def _due(self, w: _Wish, a: _Ask, names: dict[str, str], now: float) -> bool:
        """Is `a` (of `w`, `names` on it) to be asked of the engine now (see
        the module's holds)?"""
        if w.kind in ATLAS_KINDS and not names:
            return False
        if w.kind in (WIRE, CHANNEL, CANVAS) and not w.pid:
            return False
        if a.answer is None:
            return now - a.at >= (REFUSED_S if a.error else CELLS_S)
        hold = float(a.answer.get("hold") or 1.0)
        if w.kind in WHOLE_KINDS:
            if w.pid != a.asked_pid:
                return now - a.at >= CHANGED_S
            return now - a.at >= min(WHOLE_S, ASK_PART * hold)
        if w.kind not in ATLAS_KINDS:
            return now - a.at >= ASK_PART * hold
        if names != a.asked or w.play != a.asked_play:
            return now - a.at >= CHANGED_S
        cells = a.answer.get("cells") or {}
        every = CELLS_S if any(n not in cells for n in names) else ATLAS_S
        return now - a.at >= min(every, ASK_PART * hold)

    def _ask(self, w: _Wish, a: _Ask, page: int, names: dict[str, str], now: float) -> None:
        if self.share is None:
            return
        a.at = now
        if w.kind in ATLAS_KINDS:
            hows = {n: h for n, h in names.items() if h}
            ids: Any = hows if w.kind == NODE and hows else list(names)
            got = self.share(w.kind, w.play or "", ids, page) if page else self.share(w.kind, w.play or "", ids)
            a.asked, a.asked_play = names, w.play
        else:
            got = self.share(w.kind, w.pid, None)
            a.asked_pid = w.pid
        self.asks += 1
        if got is None:
            a.at = -math.inf                    # its answer on its way: asked again next frame
        elif isinstance(got, dict):
            a.answer, a.error = got, str(got.get("error", ""))
        else:
            a.answer, a.error = None, str(getattr(got, "words", got) or "refused")

    @staticmethod
    def _paged(w: _Wish) -> list[dict[str, str]]:
        """`w`'s names split into pages of at most an atlas's cells: a name
        keeps the page whose answer gives it a cell, else the page it was
        last asked on, and the rest fill the pages in the order the pages
        asked, at most `PAGES` of them."""
        pages: list[dict[str, str]] = [{} for _ in w.pages]
        placed: set[str] = set()
        for held in ([(a.answer or {}).get("cells") or {} for a in w.pages], [a.asked or {} for a in w.pages]):
            for p, had in enumerate(held):
                for n in had:
                    if n in w.names and n not in placed and len(pages[p]) < CELLS:
                        pages[p][n] = w.names[n]
                        placed.add(n)
        p = 0
        for n, how in w.names.items():
            if n in placed:
                continue
            while p < len(pages) and len(pages[p]) >= CELLS:
                p += 1
            if p == len(pages):
                if len(pages) >= PAGES:
                    break
                pages.append({})
            pages[p][n] = how
        while len(pages) > 1 and not pages[-1]:
            pages.pop()
        return pages or [{}]

    def _ask_graph(self, g: GraphOut, now: float) -> None:
        hold = float((g.answer or {}).get("hold") or 1.0)
        try:
            if self.share is not None and now - self._graph_at >= ASK_PART * hold:
                self._graph_at = now
                self.asks += 1
                got = self.share("graph", "", None)
                if got is None:
                    self._graph_at = -math.inf      # its answer on its way: asked again next frame
                else:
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
        if self.glyphs is not None:
            live._quiet(self.glyphs.release)
            self.glyphs = None
        if self.picks is not None:
            live._quiet(self.picks.release)
            self.picks = None
        if self.graph is not None:
            self.graph.close()
        if self.done is not None:
            live._quiet(self.done)


def _whole_of(kind: str, pid: str) -> tuple[str, str, str]:
    """A whole picture as this seam keeps it: (its wish's key, its kind, the
    id the engine is asked it by). Every ``canvas`` id is asked of the
    engine, which says which picture it is; a ``wire``'s ask id is
    ``<node>:<px>`` and its picture's the node alone."""
    if kind == WIRE:
        node = pid.rpartition(":")[0] if pid.rpartition(":")[2].isdecimal() else pid
        return f"{WIRE} {node}", WIRE, pid
    return f"{kind} {pid}", kind, pid


def _shape_glyphs(ctx: Any) -> Any:
    from ..glyphs import ShapeGlyphs

    return ShapeGlyphs(ctx)


def _pick_pictures(ctx: Any) -> Any:
    from ..pickpics import PickPictures

    return PickPictures(ctx)


def _cell_of(got: Any) -> dict[str, Any] | None:
    """A cache's (texture, uv0, uv1) in the in-process answer's words."""
    if got is None:
        return None
    tex, uv0, uv1 = got
    return {"glo": int(tex.glo), "uv0": tuple(uv0), "uv1": tuple(uv1)}


class _NoGlyphs:
    """No context to draw glyphs in: every ask does nothing."""

    def want(self) -> None:
        pass


class Pacing:
    """How the panel's loop keeps pace (see the module's pacing): `mode`
    one of `PACINGS`; `interval(n)` sets the window's swap interval
    (``glfw.swap_interval``), called only when it changes. `before(pics)`
    starts a frame (the interval set, `pics.late` set, the sleep slept),
    `after()` ends it: a frame takes `floor` at least, so a driver that
    does not honour the interval never runs the loop away, and longer while
    the engine is pressed (`pressure`, `ui_client.PanelClient.pressure`, set
    by the panel's loop each frame). The two processes share the GPU and the
    panel cannot yield it, so it draws less often: a frame that took t takes
    t × `gpu.slowdown`, which leaves the engine that much more of the time.
    That is for the steady run of frames, so the time added is reckoned on
    `STRETCHED_S` of a frame at most: one long frame (a page's first draw, a
    load) is followed by no longer a sleep than any other, and the panel
    never sleeps longer than three frames for the engine."""

    def __init__(self, mode: str, interval: Callable[[int], None], *, floor: float = FLOOR_S,
                 sleep: Callable[[float], None] = time.sleep,
                 clock: Callable[[], float] = time.perf_counter):
        if mode not in PACINGS:
            raise ValueError(f"no pacing {mode!r}: {', '.join(PACINGS)}")
        self.mode, self.interval, self.floor = mode, interval, floor
        self.sleep, self.clock = sleep, clock
        self.vsync: bool | None = None       # whether the interval last set was 1
        self.began = clock()
        self.pressure = 0.0                  # the engine's, as its feed last said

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
        took = self.clock() - self.began
        more = min(took, STRETCHED_S) * (gpu.slowdown(self.pressure) - 1.0)
        spare = max(self.floor - took, more)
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
    """Syphon servers read by name in this process (`open`): one
    `media.syphon.Directory`, made as the panel starts, and a
    `media.syphon.SyphonSource` per server, heard by its `Pace`, which finds
    its server in the directory every frame: a look that waits for nothing."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        from .syphon import Directory

        self.clock = clock
        self.dir = Directory()

    def open(self, server: str, pace: Pace | None = None) -> Any:
        from .syphon import SyphonSource

        src = SyphonSource(f"syphon:{server}", lambda: self.dir.named(server), clock=self.clock, still=True,
                           heard=pace.signal if pace is not None else None, refuse=self.dir.refuse)
        src._opened()
        return src

    def close(self) -> None:
        self.dir.close()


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
        return Pictures(feeds.open, ctx=ctx, graph=graph, clock=clock, done=feeds.close)
    loop = loop if loop is not None else Loopback(clock)    # DEBT: panel-pictures-off-macos
    graph = GraphOut(tap, loop.out) if tap is not None else None
    return Pictures(loop.source, ctx=ctx, graph=graph, pattern=True, clock=clock)
