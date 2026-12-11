"""Helpers the effect and wire-order tests of this part share."""

from __future__ import annotations

from support.modulator_wiring import make_app

from hyperspace import graph as G
from hyperspace.outputs import OutputDraw, Switches


def _names(g: G.Graph) -> list[str]:
    return [n.name for n in g.order]


def _view(**kw) -> OutputDraw:
    return OutputDraw(Switches(**kw), (480, 320))


def _effects(g: G.Graph, end: str) -> list[G.Effect]:
    """The effects (slots too) end `end` reads, first first, under the
    hands a composite lays over them."""
    return G._run_of(g.nodes[end].inputs["image"], g.wiring.overlays)


def _run_of(g: G.Graph, end: str) -> list[str]:
    return [e.effect for e in _effects(g, end)]


def _end(g: G.Graph) -> str:
    """Output 1's end, by name."""
    return g.nodes["output.1"].inputs["image"].name


def _count(r):
    """A counting stub over the frame chain's `run_one`: (name, dst) per pass."""
    calls = []
    real = r.fx.run_one

    def run_one(name, src, dst, t):
        calls.append((name, dst))
        real(name, src, dst, t)

    r.fx.run_one = run_one
    return calls


def section(*pairs, nodes=()):
    return {"nodes": list(nodes), "wires": [{"from": a, "to": b} for a, b in pairs]}


def _loaded(ctx, tmp_path, slug: str | None = None, doc: dict | None = None):
    """The app's loadable patches over a scratch library, a renderer attached as
    app.py attaches it, and `slug` (or `doc`) loaded."""
    from hyperspace.render import Renderer

    app = make_app(tmp_path)
    r = Renderer(ctx, fx=app.reg.fx_state)
    app.loaded_patch.graph.attach(r)
    if slug is not None:
        app.lib.load("loadable", slug)
    if doc is not None:
        assert app.loaded_patch.load_doc(doc) == []
    return app, r
