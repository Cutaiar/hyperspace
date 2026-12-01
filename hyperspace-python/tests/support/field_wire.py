"""The field-wire views over framebuffers."""

from hyperspace.outputs import Switches, View
from support.graph_faces import _fbo


def _views(ctx, n=2):
    return [View(Switches(), (160, 120), target=_fbo(ctx, 160, 120)) for _ in range(n)]
