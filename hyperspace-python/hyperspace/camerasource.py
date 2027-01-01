"""The source of this computer's cameras: a program of its own that reads its webcams and capture
cards, and speaks only the channel (`feedsource`).

    python -m hyperspace.camerasource --dir <the engine's control folder>

The engine starts one and keeps it running (`sourcewatch`). A camera is the source ``camera:<name>``,
by the name AVFoundation gives (pyobjc's `AVCaptureDevice`). Its thread
opens its device with PyAV's ``avfoundation`` input in the first of
`MODES` it takes — FFmpeg refuses a size or rate the device does not list
(EINVAL), and a capture card often offers only its input's 1080p — and
decodes each frame as it comes (between frames the input says it has
none). A camera the user has refused is ``camera permission (System
Settings ▸ Privacy & Security ▸ Camera)``; one never asked about is asked by macOS the first time
one opens."""

from __future__ import annotations

import importlib
import sys
from collections.abc import Callable
from typing import Any

import numpy as np

from . import feedsource
from .feedsource import Fault, Reader

FPS = 30
SIZE = "1280x720"
# what an open tries, in order: 720p, 1080p, 480p at FPS, then the
# device's own default (no options). The one that opened is tried first
# next time
MODES: tuple[dict[str, str], ...] = (
    {"framerate": str(FPS), "video_size": SIZE},
    {"framerate": str(FPS), "video_size": "1920x1080"},
    {"framerate": str(FPS), "video_size": "640x480"},
    {},
)
PERMISSION = "camera permission (System Settings ▸ Privacy & Security ▸ Camera)"
_DENIED = (1, 2)     # AVAuthorizationStatusRestricted, AVAuthorizationStatusDenied


def _mode_name(opts: dict[str, str]) -> str:
    return f"{opts['video_size']}@{opts['framerate']}" if opts else "default"


def _check_permission(avf) -> None:
    st = avf.AVCaptureDevice.authorizationStatusForMediaType_(avf.AVMediaTypeVideo)
    if int(st) in _DENIED:
        raise Fault(PERMISSION)


class CameraReader:
    """One camera through PyAV, used only on its source's thread."""

    def __init__(self, name: str):
        self.name = name
        self._c: Any = None
        self._packets: Any = None
        self.mode: dict[str, str] | None = None    # the one that opened

    def open(self) -> None:
        """Open the device in the first mode it takes (`MODES`, the last
        one that worked first); `Fault("no supported mode (tried …)")`
        when it takes none."""
        _check_permission(need("AVFoundation"))
        av = need("av")
        mode = getattr(self, "mode", None)
        order = ([mode] if mode is not None else []) + [m for m in MODES if m != mode]
        for opts in order:
            try:
                self._c = av.open(self.name, format="avfoundation", options=dict(opts))
            except Exception:  # noqa: BLE001, S112 — a mode it lacks: the next
                continue
            self.mode = opts
            self._packets = self._c.demux(video=0)
            return
        raise Fault("no supported mode (tried "
                         + ", ".join(_mode_name(m) for m in MODES) + ")")

    def read(self) -> np.ndarray | None:
        """The next frame, or None when the camera has none ready: the
        ``avfoundation`` input says EAGAIN (`BlockingIOError`) between
        frames, which ends PyAV's demux generator, so a fresh one is made."""
        try:
            packet = next(self._packets)
        except BlockingIOError:
            self._packets = self._c.demux(video=0)
            return None
        except StopIteration:
            raise EOFError("the camera stopped sending") from None
        frames = packet.decode()
        return frames[-1].to_ndarray(format="rgba") if frames else None

    def close(self) -> None:
        c, self._c, self._packets = self._c, None, None
        if c is not None:
            c.close()


def need(lib: str) -> Any:
    try:
        return importlib.import_module(lib)
    except ImportError as e:
        raise Fault(f"{lib} not installed") from e


class Cameras:
    """The video capture devices there are, by name."""

    def find(self, settings: dict[str, Any]) -> dict[str, Callable[[], Reader]]:
        avf = need("AVFoundation")
        need("av")                  # what one opens with: said here, not on open
        _check_permission(avf)
        out: dict[str, Callable[[], Reader]] = {}
        with need("objc").autorelease_pool():
            _hear_of_changes()
            for d in avf.AVCaptureDevice.devicesWithMediaType_(avf.AVMediaTypeVideo) or ():
                name = str(d.localizedName())
                out.setdefault(name, lambda name=name: CameraReader(name))
        return out

    def close(self) -> None:
        pass


def _hear_of_changes() -> None:
    """AVFoundation hears of a camera plugged in on the main thread's run loop, which nothing else
    here runs."""
    try:
        foundation = importlib.import_module("Foundation")
    except ImportError:
        return
    foundation.NSRunLoop.currentRunLoop().runUntilDate_(foundation.NSDate.dateWithTimeIntervalSinceNow_(0.001))


def main(argv: list[str] | None = None) -> int:
    return feedsource.main("camera", "this computer's cameras, as sources", Cameras, argv)


if __name__ == "__main__":
    sys.exit(main())
