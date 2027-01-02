"""The Transfer effect's footage, read from its file in the worker's process, and where
its prepared frames are kept.

A clip is prepared at `PER_S` frames a second, whatever its own rate: frame `k` is the
picture at ``k / PER_S`` seconds. Prepared frames are this Mac's own and can be made
again: they are kept in the app's cache (``<library home>/media-cache/transfer/``), a
folder for each clip and each set of settings that change them."""

from __future__ import annotations

import contextlib
import hashlib
import math
import os
import shutil
from pathlib import Path
from typing import Any

import numpy as np
from PIL import Image

from .media.spec import STILL_EXT

PER_S = 8               # prepared frames for a second of footage
SEQUENTIAL_S = 1.0      # moving forward this far or less: decode on, no seek
COVER, CONTAIN, STRETCH = range(3)      # `media_tex.FITS`, in its order


def frame_at(seconds: float, duration: float) -> int:
    """The prepared frame nearest `seconds` into a clip of `duration` (0 for a still)."""
    return min(max(round(seconds * PER_S), 0), frames_of(duration) - 1)


def frames_of(duration: float) -> int:
    return max(math.ceil(duration * PER_S), 1)


def fitted(a: np.ndarray, size: tuple[int, int], fit: int) -> np.ndarray:
    """`a` (h, w, 3) filling a frame of `size` (w, h) as the channel's Fit does."""
    w, h = size
    ah, aw = a.shape[:2]
    if fit == STRETCH or aw * h == ah * w:
        return np.asarray(Image.fromarray(a).resize(size, Image.Resampling.LANCZOS))
    k = (min if fit == CONTAIN else max)(w / aw, h / ah)
    bw, bh = min(w / k, aw), min(h / k, ah)     # the part of the picture the frame sees, under Cover
    box = ((aw - bw) / 2, (ah - bh) / 2, (aw + bw) / 2, (ah + bh) / 2)
    if fit != CONTAIN:
        return np.asarray(Image.fromarray(a).resize(size, Image.Resampling.LANCZOS, box=box))
    got = np.zeros((h, w, 3), np.uint8)
    iw, ih = min(round(aw * k), w), min(round(ah * k), h)
    y, x = (h - ih) // 2, (w - iw) // 2
    got[y:y + ih, x:x + iw] = np.asarray(Image.fromarray(a).resize((iw, ih), Image.Resampling.LANCZOS))
    return got


class Reader:
    """One file's pictures, by time. Not for two threads."""

    def __init__(self, path: str):
        self.path = path
        self._still: np.ndarray | None = None
        self._container: Any = None
        self._stream: Any = None
        self._frames: Any = None
        self._now: Any = None
        self._next: Any = None
        if Path(path).suffix.lower() in STILL_EXT:
            from .media.still import CAP_FILE, _load
            self._still = _load(Path(path), CAP_FILE)[..., :3]
            return
        import av
        self._container = av.open(path)
        self._stream = self._container.streams.video[0]
        self._stream.thread_type = "AUTO"
        self._tick = float(self._stream.time_base)
        self._start = float((self._stream.start_time or 0) * self._stream.time_base)

    def _when(self, frame: Any) -> float:
        return 0.0 if frame.pts is None else frame.pts * self._tick - self._start

    def at(self, seconds: float) -> np.ndarray:
        """The picture on show `seconds` in, (h, w, 3) uint8: the last one not after it."""
        if self._still is not None:
            return self._still
        t = max(seconds, 0.0) + 1e-6
        if self._now is None or t < self._when(self._now) or t - self._when(self._now) > SEQUENTIAL_S:
            self._container.seek(int((t + self._start) / self._tick), stream=self._stream, backward=True)
            self._frames = self._container.decode(self._stream)
            self._now = self._next = None
        while True:
            if self._next is None:
                self._next = next(self._frames, None)
            if self._next is None or (self._now is not None and self._when(self._next) > t):
                break
            self._now, self._next = self._next, None
        if self._now is None:
            raise ValueError(f"{Path(self.path).name} has no picture at {seconds:.2f} s")
        return self._now.to_ndarray(format="rgb24")

    def close(self) -> None:
        if self._container is not None:
            self._container.close()
            self._container = None


def folder_of(cache: Path, clip: dict[str, Any], recipe: str) -> Path:
    """Where the frames of `clip` prepared by `recipe` are: a file that was replaced, and
    another recipe, have another folder."""
    path = Path(clip["path"])
    st = path.stat()
    said = f"{path}|{st.st_size}|{st.st_mtime_ns}|{clip['fit']}|{PER_S}|{recipe}"
    return Path(cache) / f"{path.stem[:40]}-{hashlib.sha256(said.encode()).hexdigest()[:16]}"


def used_now(folder: Path) -> None:
    """Say that `folder` is in use, for `make_room`'s order."""
    with contextlib.suppress(OSError):
        os.utime(folder)


def size_of(folder: Path) -> int:
    """Bytes in the files of `folder`, and of its folders."""
    return sum(p.stat().st_size for p in Path(folder).rglob("*") if p.is_file())


def make_room(cache: Path, keep: Path, want: int, most: int) -> int:
    """How many of the `want` bytes more may go into `keep`, a folder of `cache`, for all of it
    to stay under `most`: other clips' folders go first, the one least lately used first."""
    Path(cache).mkdir(parents=True, exist_ok=True)
    others = sorted((p for p in Path(cache).iterdir() if p.is_dir() and p != keep),
                    key=lambda p: p.stat().st_mtime)
    sizes = {p: size_of(p) for p in others}
    used = sum(sizes.values()) + (size_of(keep) if keep.is_dir() else 0)
    for p in others:
        if used + want <= most:
            break
        shutil.rmtree(p, ignore_errors=True)
        used -= sizes[p]
    disk = shutil.disk_usage(cache).free
    return max(min(want, most - used, disk - most // 4), 0)
