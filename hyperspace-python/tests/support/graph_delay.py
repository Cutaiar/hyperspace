"""Helpers the graph delay tests share with other test modules."""
from support.graph_faces import _px


def _frame(ctx, r, s, vs, size, k):
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]
