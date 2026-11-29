"""Builders for the keyed-node tests: the graph section, the built graph,
the renderer over one channel and the mask passes."""

from __future__ import annotations

from hyperspace import graph as G
from support.media_render import Still, _media
from support.media_render import _renderer as make

__all__ = ["Still", "_built", "_media", "_passes", "_renderer", "_section"]


def _section(keys=None, wires=(("scene", "output.all.image"),), nodes=()):
    d = {"frame": "wired", "nodes": list(nodes),
         "wires": [{"from": a, "to": b} for a, b in wires]}
    if keys is not None:
        d["keys"] = keys
    return d


def _built(keys, wires, nodes=(), effects=()):
    from hyperspace.outputs import Switches, View
    spec = G.read_graph(_section(keys, wires, nodes))
    return G.build_graph([View(Switches(), (64, 48))], spec.wiring(), effects=effects)


def _renderer(ctx, media):
    return make(ctx, media, wires=[G.Wire("media.a", "output.1.image")])


def _passes(ctx):
    from hyperspace.render import Renderer
    r = Renderer(ctx)
    return r, r.mask_passes()
