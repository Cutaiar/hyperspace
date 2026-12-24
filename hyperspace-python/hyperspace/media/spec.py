"""Media's words: a source's statuses, the file kinds a still and a video
open, a channel's bin and its empty entry, how long a live feed that stops
is held, and what the panel's picture says while there is no GRAPH canvas.

A leaf of the standard library: what the sources and channels (`source`,
`still`, `video`, `adapters`, `channels`, `live`, `panel`) run by and what
the panel draws by."""

from __future__ import annotations

READY, FETCHING, MISSING, LOST = "ready", "fetching", "missing", "lost"

STILL_EXT = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic", ".heif"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".webm", ".mkv", ".gif", ".avi"}

BIN = 16                 # a channel's bin: its slots
EMPTY = "empty"          # a bin entry with nothing in it: black

POS_LATCH = 1e-6         # a channel's `pos` moved by more than this seeks its playhead

LIVE_HOLD_S = 1.0        # a feed that stops shows its last frame this long, then black

OFF_PAGE = "off page"    # the panel is hidden, so no GRAPH canvas: nothing to draw
