"""The source of NDI: a program of its own that receives the pictures other machines send over the
network, and speaks only the channel (`feedsource`).

    python -m hyperspace.ndisource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). It keeps one cyndilib `Finder` open while
it is asked to look, whose own thread follows the
network, and reads its source names: ``HOST (stream)`` is the source
``ndi:<stream>``, or ``ndi:HOST (stream)`` for each of two hosts sending
one stream name. A feed's thread polls the receiver's frame sync
(`capture_video`, which never blocks) — never `Receiver.receive` with a
timeout, which holds the GIL for the whole wait — and keeps the frame whenever its
timestamp moves. The receiver asks for RGBX/RGBA, so a frame
needs no swizzle; one without alpha is made opaque.

``extra_ips`` in the settings (a list of addresses, for a sender on another subnet, with the ``folder``
to say them in): cyndilib's finder cannot be given them, so they are written to an NDI
config file of the app's own, and ``NDI_CONFIG_DIR`` points at that folder before cyndilib is first
imported. The NDI SDK documents the file; this road is not
proven against a real second subnet. The runtime reads it once, as it loads."""

from __future__ import annotations

import json
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from . import feedsource
from .camerasource import need
from .feedsource import Reader

CONFIG_NAME = "ndi-config.v1.json"


def stream_of(name: str) -> str:
    """``HOST (stream)`` → ``stream``; a name without the brackets is its own."""
    if name.endswith(")") and " (" in name:
        return name[name.index(" (") + 2:-1]
    return name


def ids_for(names) -> dict[str, str]:
    """The stream's name → the full NDI name, for each name; a stream name
    two hosts share gets the full name in its id instead, for each."""
    by_stream: dict[str, list[str]] = {}
    for n in sorted(names):
        by_stream.setdefault(stream_of(n), []).append(n)
    out: dict[str, str] = {}
    for stream, full in by_stream.items():
        if len(full) == 1:
            out[stream] = full[0]
        else:
            out.update({n: n for n in full})
    return out


def write_config(folder: Path, ips: list[str]) -> Path:
    """The NDI config file listing `ips` (the SDK's ``networks.ips``,
    comma-separated), in `folder`."""
    folder.mkdir(parents=True, exist_ok=True)
    p = folder / CONFIG_NAME
    p.write_text(json.dumps({"ndi": {"networks": {"ips": ",".join(ips)}}}, indent=2) + "\n")
    return p


class NdiReader:
    """One receiver, used only on its source's thread. `lookup()` is the
    sender's full NDI name from the last look (None while it is not on the
    network), `finder()` the finder; the receiver follows the name
    when it changes."""

    def __init__(self, lookup, finder):
        self.lookup, self.finder = lookup, finder
        self._rx: Any = None
        self._vfs: Any = None
        self._name: str | None = None
        self._ts = None

    def open(self) -> None:
        cl = need("cyndilib")
        self._rx = cl.Receiver(color_format=cl.RecvColorFormat.RGBX_RGBA,
                               bandwidth=cl.RecvBandwidth.highest)
        self._vfs = cl.VideoFrameSync()
        self._rx.frame_sync.set_video_frame(self._vfs)
        self._name, self._ts = None, None

    def read(self) -> np.ndarray | None:
        rx, vfs = self._rx, self._vfs
        name = self.lookup()
        if name is not None and name != self._name:
            f = self.finder()
            src = f.get_source(name) if f is not None else None
            if src is not None:
                rx.set_source(src)
                self._name = name
        if self._name is None:
            return None
        rx.frame_sync.capture_video()      # never blocks: the latest frame, or none yet
        if vfs.xres <= 0:
            return None
        ts = vfs.get_timestamp_posix()
        if ts == self._ts:
            return None
        self._ts = ts
        w, h = int(vfs.xres), int(vfs.yres)
        stride = int(vfs.get_line_stride()) or w * 4
        flat = np.asarray(vfs.get_array(), np.uint8)
        px = flat[:h * stride].reshape(h, stride)[:, :w * 4].reshape(h, w, 4).copy()
        if str(vfs.get_fourcc()).rsplit(".", 1)[-1] in ("RGBX", "BGRX"):
            px[..., 3] = 255
        return px

    def close(self) -> None:
        rx, self._rx, self._vfs = self._rx, None, None
        if rx is not None:
            rx.set_source(None)


class Senders:
    """The NDI senders on the network, by stream."""

    def __init__(self) -> None:
        self.finder: Any = None
        self.names: dict[str, str] = {}         # a feed's name → its sender's, as the last look had it
        self._changed: Callable[..., None] | None = None

    def on_change(self, soon: Callable[..., None]) -> None:
        self._changed = soon

    def find(self, settings: dict[str, Any]) -> dict[str, Callable[[], Reader]]:
        if self.finder is None:
            ips, folder = settings.get("extra_ips"), settings.get("folder")
            if ips and folder:
                write_config(Path(folder), ips)
                os.environ["NDI_CONFIG_DIR"] = str(folder)
            f = need("cyndilib").Finder()
            if self._changed is not None:
                f.set_change_callback(self._changed)
            f.open()                            # its own thread follows the network from here
            self.finder = f
        self.names = ids_for(self.finder.get_source_names())
        return {n: lambda n=n: NdiReader(lambda: self.names.get(n), lambda: self.finder) for n in self.names}

    def close(self) -> None:
        f, self.finder = self.finder, None
        if f is not None:
            f.close()


def main(argv: list[str] | None = None) -> int:
    return feedsource.main("ndi", "the NDI senders on the network, as sources", Senders, argv)


if __name__ == "__main__":
    sys.exit(main())
