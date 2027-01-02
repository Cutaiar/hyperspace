"""Syphon in the panel's process: its GRAPH canvas published (`SyphonOut`), and the engine's pictures read, each a texture of the panel's own GL
context that is the server's surface, never copied here.

The client is made in `SyphonSource.gl_poll` (the thread of the panel's frames, with its render context
current: the seam's `MediaTextures` calls it), and `new_frame_image` / `textureName()` are read there,
as Syphon requires. A frame is read when the client's `has_new_frame` is up: it compares the seed of
the server's surface with the one last read, so a frame shows the moment its pixels are there, whether
or not its signal has come, and a surface that did not change is never copied again. The client's
new-frame callback runs on a Syphon thread and only counts (`signalled`) and tells the time (`heard`).
The image object is kept while its texture may be sampled. Letting the client go (`release`, `inline`)
runs on the same thread, so the context is never used from two.

A server that comes back has a new uuid (`media.syphonlist`): the next `gl_poll` sees it and makes a new
client; the old server's last image is kept until the new one's first.

The engine imports none of this: it is the panel's. Syphon's code runs in no process of the engine's own
but its programs (`syphonsource`, `syphonsink`)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any

from . import live, publish
from .frame import TEX_RECT, MediaFrame
from .syphonlist import Directory


class SyphonSource(live.LiveSource):
    """One Syphon server, read by `gl_poll` on the frame thread. `lookup()`
    is the server's description now (None while gone); it is asked every
    poll, so it must not wait. `refuse(uuid)`, when given, is told of a
    server no client can reach, so `lookup` passes it over. `still`: a
    server that sends nothing new keeps its frame for as long as it is
    there, instead of `HOLD_S`.
    `heard(t)`, when given, is told each signal's time on `clock`, on
    Syphon's thread (`media.remote.Pace`)."""

    inline = True

    def __init__(self, sid: str, lookup: Callable[[], Any], *, clock=time.monotonic,
                 still: bool = False, heard=None, refuse: Callable[[str], None] | None = None):
        super().__init__(sid, None, kind="syphon", clock=clock)
        self.lookup = lookup
        self.still = still
        self.heard = heard
        self.refuse = refuse
        self.signalled = 0          # new frames the server signalled, counted on Syphon's thread
        self._new_at = 0.0          # when the surface was last seen changed
        self._client: Any = None
        self._uuid = ""
        self._img: Any = None
        self._retry_at = 0.0

    def _start(self) -> None:
        self._thread = self       # no thread: the client is made by the next gl_poll

    def _detach(self):
        self._thread, self._opened_at = None, None
        return self._drop

    def _drop(self, timeout: float = 0.0) -> None:
        cl, self._client, self._uuid = self._client, None, ""
        self._latest.put(None)      # its texture goes with the image
        self._img = None
        if cl is not None:
            live._quiet(cl.stop)

    def _flag(self, _client) -> None:
        """Syphon's thread: a new frame is there. A count and its time, nothing else."""
        self.signalled += 1
        if self.heard is not None:
            self.heard(self.clock())

    def _connect(self, desc: Any) -> None:
        """A client of `desc`'s server in place of the one there is, whose
        image stays (its frame may still be drawn) until the new client's
        first. One that cannot be made, or whose server is gone, changes
        nothing."""
        now = self.clock()
        if now < self._retry_at:
            return
        try:
            cl = live.need("syphon").SyphonOpenGLClient(desc, new_frame_handler=self._flag)
        except Exception as e:  # noqa: BLE001 — said, and tried again
            self._fault = live._said(e)
            self._retry_at = now + live.RETRY_S
            return
        if not cl.is_valid:
            live._quiet(cl.stop)
            if self.refuse is not None:
                self.refuse(desc.uuid)
            else:
                self._retry_at = now + live.RETRY_S
            return
        old, self._client, self._uuid = self._client, cl, desc.uuid
        if old is not None:
            live._quiet(old.stop)

    def latest(self) -> MediaFrame | None:
        """The newest frame while it is held: under `HOLD_S` old or, for a
        `still` source, while its server is there."""
        if not self.still:
            return super().latest()
        cl = self._client
        return self._latest.get() if cl is not None and cl.is_valid else None

    def gl_poll(self) -> MediaFrame | None:
        """The frame thread, the render context current: the newest frame
        as a texture, the same `MediaFrame` until the server's surface
        changes, held as `latest` says."""
        if self._thread is None:
            return None
        desc = self.lookup()
        cl = self._client
        if desc is not None and (cl is None or desc.uuid != self._uuid or not cl.is_valid):
            self._connect(desc)
        cl = self._client
        if cl is not None:
            new = cl.has_new_frame         # before the read, which lowers it
            if new:
                self._new_at = self.clock()
            img = cl.new_frame_image if new else None
            if img is not None:
                sz = img.textureSize()
                self._img = img
                self._n += 1
                self._latest.put(MediaFrame(None, self._new_at, self._n,
                                            texture=int(img.textureName()),
                                            tex_size=(int(sz.width), int(sz.height)),
                                            tex_target=TEX_RECT))   # an IOSurface's
                self._fault = ""
        return self.latest()


class SyphonOut(publish._Out):
    """A Syphon server of `name` on the render context `ctx`, made here —
    so made with that context current (the panel's, as it is made). `publish` hands the texture over; frame thread only."""

    kind = "syphon"

    def __init__(self, name: str, ctx, clock=time.monotonic):
        super().__init__(name, ctx, clock)
        self._srv = None
        try:
            syphon = live.need("syphon")
            self._pool = live.need("objc").autorelease_pool
            self._srv = syphon.SyphonOpenGLServer(name)
        except Exception as e:  # noqa: BLE001 — a publisher must not stop the launch
            self._failed(e)

    def publish(self, tex, t: float) -> None:
        srv = self._srv
        if srv is None or tex is None:
            return
        try:
            from OpenGL import GL  # syphon-python's

            GL.glFlush()
            with self._pool():      # Syphon's messages to its clients: the frame thread's own pool is never drained
                srv.publish_frame_texture(int(tex.glo), size=tuple(int(v) for v in tex.size))
        except Exception as e:  # noqa: BLE001 — said, and tried again next frame
            self._failed(e)
            return
        self.status = "sending"
        self._rate.tick()

    def close(self) -> None:
        srv, self._srv = self._srv, None
        if srv is not None:
            live._quiet(srv.stop)


class SyphonFeeds:
    """Syphon servers read by name in this process (`open`): one
    `media.syphonlist.Directory`, made as the panel starts, and a
    `SyphonSource` per server, heard by its `Pace`, which finds
    its server in the directory every frame: a look that waits for nothing."""

    def __init__(self, clock: Callable[[], float] = time.monotonic):
        self.clock = clock
        self.dir = Directory()

    def open(self, server: str, pace: Any = None) -> Any:
        src = SyphonSource(f"syphon:{server}", lambda: self.dir.named(server), clock=self.clock, still=True,
                           heard=pace.signal if pace is not None else None, refuse=self.dir.refuse)
        src._opened()
        return src

    def out(self, name: str, ctx: Any) -> SyphonOut:
        return SyphonOut(name, ctx, self.clock)

    def close(self) -> None:
        self.dir.close()
