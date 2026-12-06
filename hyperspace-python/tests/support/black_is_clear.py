"""Key-pass test helpers: a graph section, the graph built from it, and the
renderer and mask passes the GL half draws through."""

from hyperspace import graph as G
from support.media_render import Still, _media  # noqa: F401


def _section(keys=None, wires=(("scene", "output.all.image"),), nodes=()):
    d = {"frame": "wired", "nodes": list(nodes),
         "wires": [{"from": a, "to": b} for a, b in wires]}
    if keys is not None:
        d["keys"] = keys
    return d


def _built(keys, wires, nodes=(), effects=()):
    from hyperspace.outputs import OutputDraw, Switches
    spec = G.read_graph(_section(keys, wires, nodes))
    return G.build_graph([OutputDraw(Switches(), (64, 48))], spec.wiring(), effects=effects)


def _renderer(ctx, media):
    from support.media_render import _renderer as make
    return make(ctx, media, pairs=[("channel.a", "output.1.image")])


def _passes(ctx):
    from hyperspace.render import Renderer
    r = Renderer(ctx)
    return r, r.mask_passes()
