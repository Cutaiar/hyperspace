"""The source of Syphon's pictures: a program of its own that finds the servers on this Mac and
connects to them, and speaks only the channel (`feedsource`).

    python -m hyperspace.syphonsource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). A server is the source
``syphon:<app>/<server>``. For the engine on this Mac its ``state`` says ``surface``, the number of
the surface the server draws into (`media.iosurface`), and again when that is another: nothing of the
picture passes through here (`Shown`). For an engine on another computer it sends the pixels, as a
camera does.

Syphon's list of servers changes on the main thread's run loop, which `turn` runs."""

from __future__ import annotations

import sys
import threading
import time
import warnings
from collections.abc import Callable
from typing import Any, ClassVar

import numpy as np

from . import feedsource
from .feedsource import Feed, Reader, need
from .media import iosurface
from .media.syphonlist import ALIVE_S, Directory

WAIT_S = 0.05           # the longest a read waits for the server's word


def _quieten(objc: Any) -> None:
    """PyObjC warns of each pointer whose type it does not know, as a surface's is (`pointer`)."""
    warns = getattr(objc, "ObjCPointerWarning", None)
    if warns is not None:
        warnings.simplefilter("ignore", warns)


def pointer(surface: Any) -> int:
    """A surface as PyObjC hands it over: an opaque pointer, or an object where a framework that knows
    the type was loaded."""
    at = getattr(surface, "pointerAsInteger", None)
    return int(at if at is not None else need("objc").pyobjc_id(surface))


class ServerReader:
    """The newest server that `find` finds, used on its source's thread: `read` is its surface's number
    or, with `pixels`, each new frame's."""

    def __init__(self, find: Callable[[], Any], refuse: Callable[[str], None], pixels: bool):
        self.find, self.refuse, self.pixels = find, refuse, pixels
        self._client: Any = None
        self._uuid = ""
        self._image: Any = None         # what holds the surface
        self._new = threading.Event()

    def open(self) -> None:
        pass

    def _connect(self) -> Any:
        desc, cl = self.find(), self._client
        if desc is None or (cl is not None and desc.uuid == self._uuid and cl.is_valid):
            return cl
        new = need("syphon").SyphonMetalClient(desc, new_frame_handler=lambda _client: self._new.set())
        if not new.is_valid:
            new.stop()
            self.refuse(desc.uuid)
            return cl
        self._client, self._uuid = new, desc.uuid
        if cl is not None:
            cl.stop()
        return new

    def read(self) -> Any:
        with need("objc").autorelease_pool():
            cl = self._connect()
            if cl is None or not cl.has_new_frame:
                self._new.wait(WAIT_S)
                self._new.clear()
                if cl is None or not cl.has_new_frame:
                    return None
            image = cl.new_frame_image
            if image is None:
                return None
            self._image = image
            calls, at = iosurface.calls(), pointer(image.iosurface())
            if not self.pixels:
                return calls.number(at)
            return np.ascontiguousarray(calls.pixels(at)[::-1, :, [2, 1, 0, 3]])      # (GL's rows, from the bottom)

    def close(self) -> None:
        cl, self._client, self._uuid, self._image = self._client, None, "", None
        if cl is not None:
            cl.stop()


class Shown(Feed):
    """A server whose surface's number is said, in place of its pixels."""

    NOW: ClassVar[dict[str, Any]] = {"surface": 0, "error": ""}

    def _show(self, number: int) -> None:
        self._tell(surface=number, error="")

    def _let_go(self) -> None:
        super()._let_go()
        self._now["surface"] = 0        # (another by the time it is asked for again, maybe)


class Servers:
    """The servers there are, by app and name."""

    def __init__(self, pixels: bool = False, directory: Callable[[], Any] = Directory):
        self.pixels, self.directory = pixels, directory
        self.dir: Any = None
        self.soon: Callable[[], None] = lambda: None
        self._next = 0.0

    def on_change(self, soon: Callable[[], None]) -> None:
        self.soon = soon

    def find(self, settings: dict[str, Any]) -> dict[str, Callable[[], Reader]]:
        if self.dir is None:
            need("syphon")
            _quieten(need("objc"))
            self.dir = self.directory()
            self.dir.heard = self.soon
        return {name: lambda name=name: self._reader(name) for name in map(named, self.dir.servers())}

    def _reader(self, name: str) -> ServerReader:
        d = self.dir
        return ServerReader(lambda: d.find(lambda desc: named(desc) == name), d.refuse, self.pixels)

    def turn(self) -> None:
        if self.dir is None:
            return
        # (a port looked up is kept, and said to be there, until the pool it was put in is emptied)
        with need("objc").autorelease_pool():
            feedsource.run_loop()
            if time.monotonic() >= self._next:
                self._next = time.monotonic() + ALIVE_S
                if self.dir.sweep():
                    self.soon()

    def close(self) -> None:
        d, self.dir = self.dir, None
        if d is not None:
            d.close()


def named(desc: Any) -> str:
    """A server as its source is called."""
    return f"{desc.app_name}/{desc.name}"


def main(argv: list[str] | None = None) -> int:
    from .sourceprogram import Engine, run

    def work(engine: Engine, over: threading.Event) -> None:
        here = engine.own is None
        feedsource.serve("syphon", Servers(pixels=not here), engine, over, Shown if here else Feed)
    return run("syphonsource", "Syphon's servers on this Mac, as sources", work, argv)


if __name__ == "__main__":
    sys.exit(main())
