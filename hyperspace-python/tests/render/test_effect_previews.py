"""The effect previews: every effect file fits in the memory budget."""

from __future__ import annotations

from hyperspace import previews as pv
from hyperspace.fx import FxState


def _cache(ctx, directory=None, budget=pv.PASSES_PER_FRAME):
    st = FxState(directory) if directory is not None else FxState()
    return pv.EffectPreviews(st, ctx, budget=budget), st


def _until_done(cache, names, loop=None, frames=400) -> int:
    """`make` once a frame, the page wanting `names`, until a frame makes
    nothing; the frames it took."""
    for k in range(frames):
        cache.want(names, loop=loop)
        if cache.make() == 0:
            return k
    raise AssertionError("never settled")


def test_every_file_fits_in_the_memory_budget(ctx):
    cache, st = _cache(ctx, budget=10_000)
    _until_done(cache, sorted(st.files))
    assert len(cache.atlas) == len(st.files) >= 27
    assert pv.ATLAS_BYTES == 960 * 540 * 4
    # the budget is per file — one 2.07 MB atlas each — plus a fixed part (the
    # card, the aux disc, the work picture mipmapped); a total cap broke with
    # every file added (31 files came to 71 MB)
    fixed = cache.bytes_kept - len(cache.atlas) * pv.ATLAS_BYTES
    assert 0 < fixed < 8 * 2 ** 20
    assert pv.ATLAS_COLS * pv.ATLAS_ROWS == 1 + pv.LOOP_FRAMES
