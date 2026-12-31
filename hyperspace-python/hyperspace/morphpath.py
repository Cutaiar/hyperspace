"""A morph that runs along a path between two shapes: at each point of the
way, a whole shape of its own (vertices, edges, a weight for each), so the
lines stay joined from the first frame to the last. Three ways to make one,
each for the pairs of shapes it can join:

- `wythoff` (`morphwythoff`): two shapes of one symmetry family, made by
  one seed between the family's mirrors; the seed slides from one to the
  other, every step a shape of the family.
- `compatible` (`morphmesh`): two convex shapes, overlaid on a sphere into
  one mesh that is both; each vertex slides in a straight line.
- `progressive` (`morphprogressive`): any two shapes, each collapsed edge by
  edge to four vertices; the first collapses, the four swap over, the second
  grows back out by splits.

`build` gives None for a pair its way cannot join, and the node's morph
carries that change as vertices instead. A path joins two
shapes of one dimension only, neither a compound nor a curve (`view.ShapeState.step_morph`)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np

from . import morphmesh, morphprogressive, morphwythoff
from .geometry import geom, is_3d
from .paramspec import COMPATIBLE_MORPH, PROGRESSIVE_MORPH, WYTHOFF_MORPH

# (V n×4, E m×2, edge weights m, vertex weights n) at a fraction of the way
Shape = tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]


@dataclass(frozen=True, eq=False)
class Path:
    """The way from shape `start` to shape `end`. `at(u)`, u from 0 to 1:
    the shape at that fraction of the way, in model coordinates (w 0 for a
    3D path), drawn as `start` is at 0 and as `end` at 1. `flat`: a 3D
    path, which turns and cues as a 3D shape. `span`: how many morph times
    the way takes, more than one for a path of many steps."""
    start: int
    end: int
    at: Callable[[float], Shape]
    flat: bool
    span: float = 1.0


_MAKERS = {WYTHOFF_MORPH: morphwythoff.path, COMPATIBLE_MORPH: morphmesh.path,
           PROGRESSIVE_MORPH: morphprogressive.path}


def _plain(i: int) -> bool:
    """Whether shape i is one wireframe a path can carry: not a compound,
    not a curve or a surface of points, with edges."""
    g = geom(i)
    return not g.get("layers") and not g.get("curve") and len(g["E"]) > 0 and (
        g.get("corners", g["n"]) == g["n"])


@lru_cache(maxsize=256)  # DEBT: morph-paths-prototype
def build(mode: int, a: int, b: int) -> Path | None:
    """The path of morph mode `mode` (`paramspec.PATH_MORPHS`) from shape
    `a` to shape `b`, or None where that way cannot join them."""
    make = _MAKERS.get(mode)
    if make is None or a == b or is_3d(a) != is_3d(b) or not (_plain(a) and _plain(b)):
        return None
    got = make(a, b)
    if got is None:
        return None
    at, flat, span = got
    return Path(a, b, at, flat, span)
