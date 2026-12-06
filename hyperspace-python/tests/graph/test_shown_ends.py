"""Each distinct picture an output shows has one `Shown` end: painted straight
into a single plain window, else once into a frame texture every user shows."""

from __future__ import annotations

from support.graph_frame import views as frame_views
from support.outputs import rig, run, views

from hyperspace import graph as G
from hyperspace.outputs import Switches
from tools.migration import graphmigrate as M
from tools.migration import oldsection as O

S = Switches


def landed(section: dict | None = None, look: str = "off", **kw) -> dict:
    """`section` (an old one) as a load lands it: renamed, written as a wired
    frame, its look-back split as `look` says."""
    section = section or {}
    return M.split_lookback(M.wired_section(M.renamed(section), O.read(section), **kw),
                            look)


def _count(r):
    """A counting stub over the frame chain's `run_one`: (name, dst) per pass."""
    calls = []
    real = r.fx.run_one

    def run_one(name, src, dst, t):
        calls.append((name, dst))
        real(name, src, dst, t)

    r.fx.run_one = run_one
    return calls


def _end(g: G.Graph) -> str:
    """Output 1's end, by name."""
    return g.nodes["output.1"].inputs["image"].name


def test_two_windows_of_one_picture_share_one_end():
    g = G.build_graph(frame_views(2), G.read_graph(landed({})).wiring())
    ends = [n for n in g.order if isinstance(n, G.Shown)]
    assert len(ends) == 1
    assert all(out.inputs["image"] is ends[0] for out in g.outputs)


def test_the_end_paints_straight_into_one_plain_window_and_via_a_texture_when_flipped(ctx):
    """One output at the frame's size, unflipped: the last effect's pass
    writes the output's own framebuffer (no frame texture); a flipped one
    takes its end's frame texture."""
    r = rig(ctx, effects=("warp.1", "kaleido.1"))
    vs = views(ctx, S())
    run(ctx, r, vs, frames=1)
    calls = _count(r)
    run(ctx, r, vs, frames=1)
    end = _end(r._graph)
    assert r.stats["direct"] is True and r.stats["ends"] == [end]
    assert len(calls) == 2 and calls[-1][1] is vs[0].target
    assert any(calls[0][1] is f for _, f in r.fx.pool(r.fx.size, 2))   # the first: the pool's
    assert end not in (getattr(r, "_frames", None) or {})              # no frame texture
    r = rig(ctx, effects=("warp.1",))
    calls = _count(r)
    vs = views(ctx, S(flip_x=True))
    run(ctx, r, vs, frames=1)
    assert r.stats["direct"] is False
    assert calls[-1][1] is r._frame_target(_end(r._graph),
                                           (vs[0].rect[2], vs[0].rect[3]))[1]
