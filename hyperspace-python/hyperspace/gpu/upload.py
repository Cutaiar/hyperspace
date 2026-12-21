"""A texture filled from memory without the frame waiting: the one way the
engine uploads pixels.

`upload` copies the data into fresh storage of a staging buffer (`orphan`,
so the write never waits on a copy the GPU may still be reading from it), then
has the GPU fill the texture from the buffer. A texture written straight from
memory waits for the GPU's queue in Apple's GL over Metal: about 11 ms for a
1280 × 720 frame on the show Mac, against 0.13 ms this way."""

from __future__ import annotations

from typing import Any

import numpy as np


def upload(ctx: Any, tex: Any, data: Any, buf: Any = None) -> Any:
    """`data` (an array or bytes, the texture's whole size) into `tex` by way of
    staging buffer `buf`, made or made again when it is None or of another
    size; returns the buffer to pass next time."""
    raw = np.ascontiguousarray(data) if not isinstance(data, (bytes, bytearray, memoryview)) else data
    nbytes = raw.nbytes if hasattr(raw, "nbytes") else len(raw)
    if buf is None or buf.size != nbytes:
        if buf is not None:
            buf.release()
        buf = ctx.buffer(reserve=nbytes, dynamic=True)
    buf.orphan(nbytes)
    buf.write(raw)
    tex.write(buf)
    return buf
