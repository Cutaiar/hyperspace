"""A loadable patch's thumbnail, from a deck's picture to the file beside the patch.

The library owns the file (`library.thumb_path`, `Library.write_thumb`) and
says when one is wanted (`Library.want_thumb`: every save of a loadable
patch, and `retake`), naming the patch's file and the deck's `LoadedPatch`.
It makes no picture. `PatchThumbs` is the host's go-between, once a frame on
the frame thread with the render context current, before the decks draw
(`begin_frame`):

1. every snapshot begun on an earlier frame is collected (`outputs.Snapshot`:
   a pixel buffer filled since, never a wait on the GPU) and handed to the
   media pool, which encodes the PNG (`encode`) and writes it through the
   library (`make`), off the frame thread;
2. every thumbnail the library asked for since is handed to the renderer of
   the deck it names (`Renderer.want_shot`), which begins the snapshot at the
   end of the next frame it draws.

`begin_frame` answers whether the deck off air waits for a snapshot, so the
host draws that deck this frame when no fade and no panel does
(`deck.Fade.snapshot`). Nothing here raises into the frame, and nothing waits:
a save has returned long before its picture is taken.

Imports the media pool, and Pillow inside `encode`; the library, the decks
and the snapshot are handed in."""

from __future__ import annotations

import io
import sys
from collections.abc import Callable, Iterable
from concurrent.futures import Future
from pathlib import Path
from typing import Any

from .media import pool


def encode(size: tuple[int, int], data: bytes) -> bytes:
    """RGBA8 pixels `data` of `size`, GL's rows (bottom first), as a PNG's
    bytes: opaque RGB, rows top first."""
    from PIL import Image

    im = Image.frombuffer("RGBA", size, data, "raw", "RGBA", 0, -1).convert("RGB")
    out = io.BytesIO()
    im.save(out, format="PNG")
    return out.getvalue()


def make(lib: Any, path: Path, size: tuple[int, int], data: bytes) -> bool:
    """A snapshot encoded and written as the thumbnail of the patch file
    `path` (`Library.write_thumb`), on a worker. False when it was not
    written, said on stderr; never raises."""
    try:
        return bool(lib.write_thumb(path, encode(size, data)))
    except Exception as e:  # noqa: BLE001 — a thumbnail not made is a placeholder
        print(f"thumbnail: {Path(path).name} not made ({type(e).__name__}: {e})", file=sys.stderr)
        return False


class PatchThumbs:
    """The go-between of the module docstring. `lib`: the library (any view
    of it); `decks`: the decks now, each with its `loaded_patch` and
    `renderer`; `shot`: the `outputs.Snapshot` the decks' renderers share;
    `submit`: where the encode and the write run."""

    def __init__(self, lib: Any, decks: Callable[[], Iterable[Any]], shot: Any,
                 submit: Callable[..., Future] = pool.submit):
        self.lib, self.decks, self.shot = lib, decks, shot
        self.submit = submit
        self.jobs: list[Future] = []
        self.error = ""

    def begin_frame(self, off_air: Any = None) -> bool:
        """A frame's start (the module docstring's two steps). True when
        `off_air`, the deck off air, waits for a snapshot."""
        try:
            self.jobs = [f for f in self.jobs if not f.done()]
            for path, size, data in self.shot.collect():
                self.jobs.append(self.submit(make, self.lib, path, size, data))
            wants = self.lib.take_thumb_wants()
            decks = list(self.decks()) if wants else []
            for path, owner in wants:
                deck = next((d for d in decks if getattr(d, "loaded_patch", None) is owner), None)
                r = getattr(deck, "renderer", None)
                if r is not None and hasattr(r, "want_shot"):
                    r.shot = self.shot
                    r.want_shot(path)
        except Exception as e:  # noqa: BLE001 — a thumbnail must not take the frame down
            self.error = f"{type(e).__name__}: {e}"[:160]
        return bool(getattr(getattr(off_air, "renderer", None), "shot_wants", None))

    def wait(self, timeout: float = 5.0) -> None:
        """Every encode and write under way finished (tests and tools)."""
        for f in list(self.jobs):
            try:
                f.result(timeout=timeout)
            except Exception:  # noqa: BLE001, S110 — `make` said why
                pass
        self.jobs = []

    def close(self) -> None:
        """The snapshot's GL objects let go (the render context current)."""
        self.shot.close()
