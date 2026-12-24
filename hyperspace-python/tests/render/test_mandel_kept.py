"""A Mandelbrot asked for the picture it drew last copies it (`mandel.picture_key`), and draws
again whenever anything the picture depends on has moved."""

from __future__ import annotations

import dataclasses
import re

import numpy as np
import pytest

from hyperspace import mandel as M

from ._13 import SEA, Rig

DEEP = {"centre_x": SEA.real, "centre_y": SEA.imag, "zoom": 1e6, "iters": 300.0}
FLAT = {"iters": 64.0, "output": 1, "cycle": 64.0}


@pytest.fixture
def rigs(ctx):
    """Two chains over one size: one that keeps, one that always draws."""
    made = []

    def make(w=64, h=48):
        a, b = Rig(ctx, w, h), Rig(ctx, w, h)
        M.gl_of(b.chain).keep = False
        made.extend((a, b))
        return a, b
    yield make
    for r in made:
        r.release()


def kept(r) -> int:
    return r.stats.get("kept", 0)


@pytest.mark.parametrize("view", [FLAT, DEEP], ids=["direct", "perturbed"])
@pytest.mark.parametrize("size", [(64, 48), (720, 600)], ids=["own-size", "upscaled"])
def test_a_still_picture_is_copied_to_the_bit(rigs, view, size):
    a, b = rigs(*size)
    want = b.shot(size=0, **view)
    for _ in range(4):
        assert np.array_equal(a.shot(size=0, **view), want)
    assert kept(a) >= 2 and not kept(b)


@pytest.mark.parametrize("change", [
    {"centre_x": -0.6}, {"zoom": 1.5}, {"z0_x": 0.2}, {"slice": 0.3}, {"slice": 1.0, "c_x": -0.7}, {"power": 3},
    {"iters": 20.0}, {"interior": 1}, {"output": 0}, {"cycle": 20.0}, {"tier": 2}, {"mix": 0.5}, {"blend": 1},
], ids=lambda c: "-".join(c))
def test_a_changed_setting_is_drawn_at_once(rigs, change):
    a, b = rigs()
    for r in (a, b):
        r.src.write(b"\x40" * (64 * 48 * 4))
    for _ in range(3):
        still = a.shot(**FLAT)
    b.shot(**FLAT)
    n = kept(a)
    got = a.shot(**change)
    assert np.array_equal(got, b.shot(**change)) and kept(a) == n
    if change != {"tier": 2}:           # a tier is how it is computed, not what it shows
        assert not np.array_equal(got, still)


def test_a_mixed_picture_follows_the_one_under_it(rigs):
    a, _ = rigs()
    first = a.shot(mix=0.5, **FLAT)
    a.shot()
    a.src.write(b"\xff" * (64 * 48 * 4))
    assert not np.array_equal(a.shot(), first) and not kept(a)


def test_a_file_edited_to_read_a_clock_is_drawn_every_pass(rigs):
    a, _ = rigs()
    for _ in range(3):
        still = a.shot(**FLAT)
    n, spec = kept(a), a.st.specs["mandel.1"]
    source = spec.source.replace("float b = rise(n);", "float b = rise(n + u_time);")
    assert source != spec.source
    a.st.specs["mandel.1"] = dataclasses.replace(spec, source=source)
    shots = []
    for t in (3.0, 3.0, 9.0):
        a.chain.run_one("mandel.1", a.src, a.out, t, opaque=1)
        shots.append(a.out.read(components=4, dtype="f4"))
    assert not a.chain.errors and kept(a) == n
    assert shots[0] != still.tobytes() and shots[2] != shots[1]


def test_each_size_keeps_its_own_and_no_more_than_the_limit(rigs, ctx):
    a, _ = rigs()
    a.v.update(FLAT)
    outs = [ctx.framebuffer(color_attachments=[ctx.texture((32 + 8 * i, 32), 4, dtype="f2")])
            for i in range(M.KEPT + 2)]
    try:
        def go(out):
            a.chain.run_one("mandel.1", a.src, out, 0.0, opaque=1)
        for _ in range(3):              # the frame and the faces, in turn
            go(outs[0])
            go(outs[1])
        assert kept(a) == 2
        for out in outs:
            go(out)
            go(out)
        assert len(a.chain.mandel.states["mandel.1"].kept) == M.KEPT
    finally:
        for out in outs:
            out.color_attachments[0].release()
            out.release()


def test_a_file_edited_to_read_its_input_follows_it(rigs):
    a, _ = rigs()
    spec = a.st.specs["mandel.1"]
    a.st.specs["mandel.1"] = dataclasses.replace(
        spec, source=spec.source.replace("float b = rise(n);", "float b = src(uv).r;"))
    for _ in range(3):
        still = a.shot(**FLAT)
    a.src.write(b"\xf0" * (64 * 48 * 4))
    assert not np.array_equal(a.shot(), still) and not a.chain.errors


def test_every_helper_that_reads_the_input_is_known(rigs):
    a, _ = rigs()
    bodies = re.findall(r"^\w+ (\w+)\([^)]*\) \{(.*?)(?:^\}|\}$)", a.st.lib, re.MULTILINE | re.DOTALL)
    reads = {"u_src"}
    for _ in bodies:                # through a helper that calls a helper
        reads |= {name for name, body in bodies if any(re.search(rf"\b{k}\b", body) for k in reads)}
    assert "src" in reads and all(M.READS_INPUT.search(f"{k}(uv)") for k in reads)
    assert not M.READS_INPUT.search(a.st.specs["mandel.1"].source)
