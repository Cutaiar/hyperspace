"""The field-wire views over framebuffers."""

from hyperspace.outputs import OutputDraw, Switches
from support.graph_faces import _fbo


def _views(ctx, n=2):
    return [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120)) for _ in range(n)]
