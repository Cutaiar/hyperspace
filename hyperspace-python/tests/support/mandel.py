from hyperspace.view import SHAPE, ShapeState

"""Helpers the Mandelbrot tests share with other test files."""


def _wired(ctx, pairs, values, flip=False):
    from hyperspace import graph as G
    from hyperspace.outputs import Switches, View
    from hyperspace.render import Renderer
    from hyperspace.view import ViewState
    from support.graph_faces import _fbo
    from tools.migration.graphmigrate import wired_wiring

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    for name, v in values.items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update(v)
    # a wired frame, as every saved patch is now: no migration adds a wire
    # (without the marker the old frame's migration
    # fed `scene` in, and the test never met the unwired case)
    spec = G.read_graph({"frame": "wired", "nodes": [],
                         "wires": [{"from": a, "to": b} for a, b in pairs]},
                        effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = wired_wiring(spec.wiring())
    views = [View(Switches(flip_x=flip), (96, 64), target=_fbo(ctx, 96, 64))]
    return r, ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False)}), views


def _drawn(ctx, r, s, views):
    from support.graph_faces import _px

    r.draw_outputs(s, 96, 64, 1.0, views, t_now=1.0)
    assert ctx.error == "GL_NO_ERROR"
    return _px(views[0].target)[..., :3].astype(float)
