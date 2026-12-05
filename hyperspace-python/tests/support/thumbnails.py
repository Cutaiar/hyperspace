"""A renderer wired through stateful nodes, two views to draw into, and a read-back."""

import numpy as np

from hyperspace import graph as G
from hyperspace import render
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ShapeState, SwitchState
from support.faces_view import faces_view
from tools.migration.graphmigrate import wired_wiring

SIZE = (96, 64)


def _wire(*pairs, nodes=()):
    return wired_wiring(G.read_graph({"frame": "wired", "nodes": list(nodes),
                                      "wires": [{"from": a, "to": b} for a, b in pairs]}
                                     ).wiring())


def _renderer(ctx):
    r = render.Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.fx.state.values["kaleido.1"].update(on=True, mix=1.0)
    r.fx.state.values["trail.1"].update(on=True, mix=1.0)
    assert not r.fx.compile_all()
    # the scene through an effect to output 1; into output 2 a composite of
    # that effect a frame late (a delay) under a trail of the scene (a second
    # delay's stack) picked by a
    # switch: painted and made nodes, and the stateful kinds
    r.wiring = _wire(("shape.1", "scene.geometry"), ("scene", "kaleido.1.image"),
                     ("kaleido.1", "output.1.image"), ("kaleido.1", "delay.1.image"),
                     ("delay.1", "composite.1.under"), ("scene", "delay.2.image"),
                     ("delay.2", "trail.1.stack"),
                     ("trail.1", "switch.1.in1"), ("switch.1", "composite.1.over"),
                     ("composite.1", "output.2.image"),
                     nodes=({"kind": "effect", "file": "kaleido"}, {"kind": "composite"},
                            {"kind": "delay"}, {"kind": "delay", "instance": 2},
                            {"kind": "effect", "file": "trail"}, {"kind": "switch"}))
    return r


def _views(ctx):
    one = ctx.framebuffer(color_attachments=[ctx.renderbuffer(SIZE, 4)])
    two = ctx.framebuffer(color_attachments=[ctx.texture(SIZE, 4)])   # publish-only
    return [View(Switches(), SIZE, target=one), View(Switches(), SIZE, target=two)]


def _px(fbo) -> np.ndarray:
    return np.frombuffer(fbo.read(components=4), np.uint8).copy()


S = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                     yaw=0.4, pitch=0.25, faces=True)})
S.nodes["switch.1"] = SwitchState(1)
