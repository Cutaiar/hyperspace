"""Loadable patches' thumbnails as pictures by name (`pictures`' kind ``patch``).

A patch's thumbnail is the PNG beside its file (`library.thumb_path`). A
client asks for the patches it shows (`ask`) by the names the library lists
them by; each whose picture the renderer lacks is decoded on the media pool,
`DECODES` at once at most, and handed to the renderer, `UPLOADS` an ask at
most, which makes the texture at its frame's end (`Renderer.ui_upload`).
`picture` is that texture once made, None until then, and for a patch with no
thumbnail or one that will not decode: the client draws its placeholder.

The renderer is the one on air's, whichever deck the client is on: it draws
every frame, and the pictures are the library's, the same on every deck.

A picture is kept by its file and that file's modified time, so a thumbnail
taken again is read again. The file is looked at once every `STAT_S` a
patch at most, and only for the patches asked for: an ask every frame costs
no disk. Which file is a patch's comes from one read of the library's whole
listing (`Library.thumbs`), taken again once every `STAT_S` at most, however
many patches are asked for: a grid of tiles never resolves a name a tile.

Imports the package's `library` and `media`, and the media pool; the surface
is duck-typed."""

from __future__ import annotations

import time
from collections.abc import Iterable
from concurrent.futures import Future
from typing import Any

from ..library import LibraryError
from ..media import pool
from . import media
from .library import library_of

KEPT = 256          # decoded thumbnails held for the renderer
DECODES = 4         # decodes on the media pool at once, at most
UPLOADS = 4         # thumbnails handed to the renderer an ask, at most
STAT_S = 1.0        # how long a patch's thumbnail file is trusted without a look

_now = time.monotonic       # (a test moves the clock)

Key = tuple[str, str, int]


def _state(surface: Any) -> dict[str, Any]:
    """The thumbnails' state on the surface: each asked patch's key and when
    its file was looked at, every patch's thumbnail file and when the library
    was read for them, what is decoded or decoding (least recently asked
    first), and the decodes running now."""
    return surface.__dict__.setdefault(
        "patch_pics", {"keys": {}, "kept": {}, "decoding": {}, "paths": (float("-inf"), {})})


def _paths(surface: Any, by: Any, now: float) -> dict[str, Any]:
    """Every listed patch's thumbnail file by its name, read from the library
    once every `STAT_S` at most; a read that fails keeps the last."""
    st = _state(surface)
    at, paths = st["paths"]
    if now - at >= STAT_S:
        lib = library_of(surface.deck_of(by))
        try:
            paths = lib.thumbs() if lib is not None else {}
        except (LibraryError, OSError):
            pass
        st["paths"] = (now, paths)
    return paths


def _renderer(surface: Any, by: Any) -> Any:
    """The renderer that holds the pictures: the deck on air's, else the client's deck's."""
    meta = surface.meta
    deck = getattr(meta, "on_air", None) if meta is not None else None
    r = getattr(deck if deck is not None else surface.deck_of(by), "renderer", None)
    return r if r is not None and hasattr(r, "ui_texture") else None


def _key(surface: Any, by: Any, name: str) -> Key | None:
    """What patch `name`'s thumbnail is kept by: its file and that file's
    modified time; None for no such patch or no thumbnail. Read from the disk
    once every `STAT_S` a name."""
    keys = _state(surface)["keys"]
    hit = keys.get(name)
    now = _now()
    if hit is not None and now - hit[0] < STAT_S:
        return hit[1]
    key: Key | None = None
    path = _paths(surface, by, now).get(name)
    try:
        if path is not None:
            key = ("patch", str(path), path.stat().st_mtime_ns)
    except OSError:
        key = None
    keys[name] = (now, key)
    if len(keys) > 4 * KEPT:                # names no longer asked for
        for old in [n for n, (at, _k) in keys.items() if now - at >= STAT_S]:
            del keys[old]
    return key


def picture(surface: Any, by: Any, name: str) -> dict[str, Any] | None:
    """Loadable patch `name`'s thumbnail once the renderer has it: its
    texture's handle, its size and its corners."""
    r = _renderer(surface, by)
    if r is None:
        return None
    key = _key(surface, by, name)
    tex = r.ui_texture(key) if key is not None else None
    return None if tex is None else media._texture(tex, True)


def texture(surface: Any, by: Any, name: str) -> tuple[Any, Any, Any] | None:
    """Loadable patch `name`'s thumbnail as `picture` finds it: (its texture,
    the corners of its picture, ``uv0`` and ``uv1``); None until the
    renderer has it."""
    r = _renderer(surface, by)
    if r is None:
        return None
    key = _key(surface, by, name)
    tex = r.ui_texture(key) if key is not None else None
    return None if tex is None else (tex, *media._uv(True))


def ask(surface: Any, by: Any, names: Iterable[str]) -> None:
    """The thumbnails of the patches `names`, which the client shows: each
    the renderer lacks decoded on the pool, then handed to the renderer."""
    r = _renderer(surface, by)
    if r is None:
        return
    st = _state(surface)
    handed = 0
    for name in names:
        key = _key(surface, by, name)
        if key is not None and r.ui_texture(key) is None:
            handed += _want(st, r, key, handed < UPLOADS)


def _want(st: dict, r: Any, key: Key, may_hand: bool) -> int:
    """One thumbnail: decoded on the pool once, then handed to the renderer,
    again whenever the renderer has let it go. One that would not decode is
    remembered (False) and not tried again while it is kept. How many it
    handed over (0 or 1)."""
    kept = st["kept"]
    got = kept.pop(key, None)
    if got is not None:
        kept[key] = got                       # asked now: the newest
    else:
        busy = st["decoding"]
        for k in [k for k, f in busy.items() if f.done()]:
            del busy[k]
        if len(busy) >= DECODES:
            return 0
        try:
            kept[key] = busy[key] = pool.submit(media.decode, key[1])
        except RuntimeError:            # the pool is shutting down (app exit)
            return 0
        while len(kept) > KEPT:
            gone = kept.pop(next(iter(kept)))
            if isinstance(gone, Future):
                gone.cancel()            # not started yet: never decoded
        return 0
    if isinstance(got, Future):
        if not got.done():
            return 0
        try:
            got = kept[key] = got.result()
        except Exception:  # noqa: BLE001 — a thumbnail that will not decode stays a placeholder
            kept[key] = False
            return 0
    if got and may_hand:
        size, data = got
        r.ui_upload(key, size, data)
        return 1
    return 0


def wait(surface: Any, timeout: float = 5.0) -> None:
    """Every decode under way finished (tests and tools)."""
    for f in list(_state(surface)["kept"].values()):
        if isinstance(f, Future):
            try:
                f.result(timeout=timeout)
            except Exception:  # noqa: BLE001, S110 — `_want` remembers what failed
                pass
