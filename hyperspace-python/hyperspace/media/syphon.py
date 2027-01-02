"""Syphon in: another app's picture on this Mac (Resolume, VDMX, a TouchDesigner window) as
`syphon:<app>/<server>` sources, never copied on its way here.

Syphon's own code runs in a program of its own (`syphonsource`). A server draws into a surface in
the GPU's memory (`iosurface`); the program finds the server, connects to it and says the surface's
number, and `SurfaceSource` looks that up and has the renderer sample it where it lies. So a frame
shows the moment its pixels are there, whatever the program is doing, and should the program end, the
picture goes on while it is started again.

On another computer there is no such surface to sample, so a server on a paired Mac sends its pixels
over the channel as a camera there does (`feeds.LinkReader`)."""

from __future__ import annotations

import json
import time
from collections import deque
from collections.abc import Callable
from typing import Any

from ..channelnative import SAID
from ..sources import Link
from . import iosurface, live
from .feeds import HubKind
from .frame import TEX_RECT, MediaFrame


class Picture:
    """One surface held and its texture, for as long as anyone holds this: a frame does (`MediaFrame.lease`).
    Dropped, on any thread, it is put on `gone`, which the frame thread empties (`free`)."""

    def __init__(self, calls: Any, number: int, gone: deque[tuple[int, int]]):
        self.surface = calls.look_up(number)
        if self.surface is None:
            raise live.Fault("its picture is gone")
        self._gone, self.texture = gone, 0
        if calls.form(self.surface) != iosurface.BGRA:
            raise live.Fault("its pixels are in a form that is not read")
        self.size = calls.size(self.surface)
        self.texture = calls.texture(self.surface)

    def __del__(self) -> None:
        if self.surface is not None:
            self._gone.append((self.surface, self.texture))


def free(calls: Any, gone: deque[tuple[int, int]]) -> None:
    """The frame thread, the render context current."""
    while gone:
        surface, texture = gone.popleft()
        if texture:
            calls.delete(texture)
        calls.let_go(surface)


class SurfaceSource(live.LiveSource):
    """One server on this Mac, at `link`, read by `gl_poll` on the frame thread. `calls` gives the
    Mac's (`iosurface.calls`)."""

    inline = True

    def __init__(self, sid: str, link: Link, *, clock: Callable[[], float] = time.monotonic,
                 calls: Callable[[], Any] = lambda: iosurface.calls()):
        super().__init__(sid, None, kind="syphon", clock=clock)
        self.link, self.calls = link, calls
        self._met = 0
        self._number = 0                            # the surface the program says
        self._retry_at = 0.0
        self._shown = 0                             # …and the one `_picture` is
        self._picture: Picture | None = None
        self._seed: int | None = None
        self._gone: deque[tuple[int, int]] = deque()

    def _start(self) -> None:
        self._thread = self                         # no thread: the next gl_poll asks for the picture

    def _detach(self) -> Callable[..., None]:
        self._thread, self._opened_at = None, None
        return self._drop

    def _drop(self, _timeout: float = 0.0) -> None:
        self.link.say("settings", b'{"open": false}')
        self._met = self._number = self._shown = 0
        self._latest.put(None)
        self._picture = None
        if self._gone:
            free(self.calls(), self._gone)

    def _hear(self) -> None:
        link = self.link
        if link.open and link.met != self._met and link.say("settings", b'{"open": true}'):
            self._met = link.met
        for said in link.take():
            if said.port == "state" and said.what == SAID:
                m = json.loads(said.value)
                self._fault = m["error"]
                if m["surface"]:                    # (none: what there is stays until the next)
                    self._number, self._retry_at = m["surface"], 0.0

    def gl_poll(self) -> MediaFrame | None:
        """The frame thread, the render context current: the newest frame as a texture, the same
        `MediaFrame` until the surface is drawn into again, and none once it was not for `live.HOLD_S`."""
        if self._thread is None:
            return None
        self._hear()
        now = self.clock()
        if self._number != self._shown and now >= self._retry_at:
            try:
                self._picture = Picture(self.calls(), self._number, self._gone)
                self._shown, self._seed = self._number, None
            except Exception as e:  # noqa: BLE001 — said, and tried again: a feed must not take the frame down
                self._fault, self._retry_at = live._said(e), now + live.RETRY_S
        pic = self._picture
        if pic is not None:
            seed = self.calls().seed(pic.surface)
            if seed != self._seed:
                self._seed = seed
                self._n += 1
                self._latest.put(MediaFrame(None, now, self._n, texture=pic.texture, tex_size=pic.size,
                                            tex_target=TEX_RECT, lease=pic))
                if self._shown == self._number:
                    self._fault = ""
        if self._gone:
            free(self.calls(), self._gone)
        return self.latest()


class Named:
    """The server called `name`, whichever app publishes it and whenever it comes (`find` is its
    source now), for one that holds it as a `media.source.Source` is held and reads `gl_poll`."""

    def __init__(self, find: Callable[[], Any]):
        self.find = find
        self._held = 0
        self._on: Any = None

    def open(self) -> None:
        self._held += 1

    def close(self) -> None:
        self._held = max(self._held - 1, 0)
        if not self._held:
            self._turn(None)

    def _turn(self, to: Any) -> None:
        was, self._on = self._on, to
        if to is not None:
            to.open()
        if was is not None:
            was.close()

    def gl_poll(self) -> MediaFrame | None:
        if not self._held:
            return None
        now = self.find()
        if now is not None and now is not self._on:
            self._turn(now)
        return None if self._on is None else self._on.gl_poll()


class SyphonKind(HubKind):
    """Syphon's servers on this Mac, and on the Macs paired with it."""

    kind = "syphon"
    kind_words = "Syphon in"

    def __init__(self, *a: Any, **kw: Any):
        super().__init__(*a, **kw)
        self._named: dict[str, Named] = {}

    def discover(self) -> dict[str, object]:
        """Those whose program says they are there, and each still being drawn: the program may have
        ended and not its server."""
        try:
            found, why = super().discover(), None
        except live.Fault as e:
            found, why = {}, e
        for sid, src in list(self._sources.items()):
            if sid not in found and isinstance(src, SurfaceSource) and src.latest() is not None:
                found[sid] = src.link
        if why is not None and not found:
            raise why
        return found

    def source(self, sid: str) -> live.LiveSource:
        link = self.hub.link(sid)
        return super().source(sid) if link.machine else SurfaceSource(sid, link, clock=self.clock)

    def named(self, server: str) -> Named:
        """The server on this Mac called `server`: a picture published under a name that the control
        API handed out (`media.shared`), the GRAPH canvas of a panel in another process among them
        (`media.panel`)."""
        got = self._named.get(server)
        if got is None:
            got = self._named[server] = Named(lambda: self._called(server))
        return got

    def _called(self, server: str) -> SurfaceSource | None:
        there = [s for sid, s in self._feeds.items() if isinstance(s, SurfaceSource) and sid.endswith(f"/{server}")]
        return next((s for s in there if s.link.open), there[0] if there else None)
