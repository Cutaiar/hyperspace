"""The control window's GRAPH canvas as a media source:
`panel:graph`.

The picture is the canvas the GRAPH page draws — output 1 behind it, the
editor's faded ground, the grid, the nodes and the cables — replayed from
the canvas's own draw lists into a texture of the control window's
context (`outputs.CanvasTap`, drawn by `replay.grab` at the end of the
frame). The control context shares the render context's share group, so
the texture is a GPU frame here (`MediaFrame` with `texture`, `TEX_2D`),
as a Syphon feed's is, and never touches the CPU.

The source is a built-in: the app's resolver answers `panel:graph` with
the one `PanelSource` it made (so `channels._stale` keeps it), and the
source picker lists it among the live feeds without a device entry.
It is untimed, so a channel at rate 0 holds the frame it showed
(`channels._freeze`). Each frame carries a lease on its texture
(`outputs.Lease`, `MediaFrame.lease`): while the channel holds the frame
no grab writes that texture and no resize frees it, so the hold is exact
however many further readers go on grabbing beside it, and the texture is
free again the moment the channel lets the frame go.

`gl_poll` runs only on the frame thread (the renderer's `MediaTextures`
reads a channel): it asks the tap to draw the canvas at the end of this
frame (`want`) and hands back the texture the tap wrote last — one frame
of latency, which round a loop (the channel on the backdrop behind the
canvas it pictures) is an echo. With the panel hidden (the only time GRAPH is not drawn) nothing
is drawn: the last frame holds `live.HOLD_S`, then the source reads None
(black) and says `off page` (the page says it is not drawing: not
`lost`, which is for a page that draws and a tap that gets nothing — a
minimised window) and is `ready` again on the
first frame the page is back.

**From a panel in another process** the source has no tap but a
``remote``: a source of the panel process's canvas as it publishes it
(`media.syphon.SyphonSource` on its server, `SyphonKind.named`; any source
with `gl_poll`). `gl_poll` notes that the canvas is read (`asked_at`) and
hands on the remote's newest frame (the remote opened by the source's
first holder and closed by its last); `wanted` is what the control API tells
that panel (`surface.pictures.share`, ``graph``), so it publishes its canvas
only while a channel reads it, and has stopped `HOLD_S` after the last
read."""

from __future__ import annotations

import time

from .frame import TEX_2D, MediaFrame
from .live import HOLD_S, SharedSource
from .spec import OFF_PAGE

GRAPH = "panel:graph"


class PanelSource(SharedSource):
    """`panel:graph` as a `media.source.Source`, untimed, shared as a live
    feed is (`SharedSource`: holders, the newest frame, the status). `tap`
    is the `outputs.CanvasTap` (duck-typed: `want()`, `lease()` with
    `texture`, `size` and `generation`, `frame_no`, `at` on `clock`'s
    scale); `on_page` answers whether GRAPH is drawing its canvas now
    (while the panel is not hidden) — the panel's own fact
    (`Panel.canvas_px is not None`), read from it, so the status has one owner.
    With no tap, `remote` is the canvas a panel in another process publishes
    (see the module)."""

    def __init__(self, tap, *, on_page=None, clock=time.monotonic, remote=None):
        super().__init__(GRAPH, kind="panel", clock=clock)
        self.tap = tap
        self.remote = remote
        self.asked_at: float | None = None      # when a channel last read the remote canvas
        self.on_page = on_page if on_page is not None else (lambda: True)

    def _opened(self) -> None:
        """The first holder: the remote canvas is held as well."""
        if self.tap is None and self.remote is not None and hasattr(self.remote, "open"):
            self.remote.open()

    def _closed(self) -> None:
        if self.tap is None and self.remote is not None and hasattr(self.remote, "close"):
            self.remote.close()

    def wanted(self) -> bool:
        """Has a channel read the remote canvas in the last `HOLD_S`?"""
        return self.asked_at is not None and self.clock() - self.asked_at < HOLD_S

    def _idle(self) -> str:
        """`off page` while the panel is hidden (no frame can come, so
        not `fetching`), else a live feed's words."""
        if self.tap is not None and not self.on_page():
            return OFF_PAGE
        return super()._idle()

    def gl_poll(self) -> MediaFrame | None:
        """The frame thread: ask for the canvas at this frame's end, and
        read what the tap wrote last (a frame per grab, by `frame_no`),
        holding its texture through the frame's lease."""
        tap = self.tap
        if tap is None:
            return self._remote()
        tap.want()
        n = int(getattr(tap, "frame_no", 0))
        f = self._latest.get()
        if n and (f is None or f.frame != n):
            lease = tap.lease()
            if lease is not None:
                size = tuple(int(v) for v in lease.size)
                self._publish(MediaFrame(None, float(tap.at), n, texture=int(lease.texture),
                                         tex_size=(size[0], size[1]), tex_target=TEX_2D,
                                         tex_gen=int(getattr(lease, "generation", 0)),
                                         lease=lease))
        return self.latest()

    def _remote(self) -> MediaFrame | None:
        """The frame thread: the remote canvas read, its newest frame handed on."""
        remote = self.remote
        if remote is None:
            return None
        self.asked_at = self.clock()
        f = remote.gl_poll()
        cur = self._latest.get()
        if f is not None and (cur is None or (f.frame, f.texture) != (cur.frame, cur.texture)):
            self._publish(f)
        return self.latest()
