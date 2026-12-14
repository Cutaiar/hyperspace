"""A failure costs only its own part: caught, recorded on its node, view or
renderer, and every other output still draws."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import Still, _media, _rgba
from support.graph_wired import wired
from support.outputs import rig, run, views

from hyperspace import graph as G
from hyperspace.outputs import Switches

S = Switches

SCENE = (("shape.1", "scene.geometry"), ("scene", "output.1.image"))
OTHER = (("channel.a", "output.2.image"),)
FACES = (*SCENE, *OTHER, ("pattern.1", "kaleido.1.slot.1.image"), ("kaleido.1.slot.1", "shape.1.faces"))
HANDS = (*SCENE, *OTHER, ("hands.1", "scene.geometry"))
OVER = (("shape.1", "scene.geometry"), ("scene", "composite.1.under"),
        ("hands.1", "scene.2.geometry"), ("scene.2", "composite.1.over"),
        ("composite.1", "output.1.image"), *OTHER)
DELAY = (*SCENE, ("scene", "delay.1.image"), ("delay.1", "output.2.image"),
         ("channel.a", "output.3.image"))
END = (*SCENE, *OTHER)
KALEIDO = [{"kind": "effect", "file": "kaleido"}]


def _raising(*_a, **_k):
    raise RuntimeError("boom")


def _paint_of_scene_raises(real):
    def paint(self, frame, dst):
        if self.inputs["image"].name == "scene":
            _raising()
        return real(self, frame, dst)

    return paint


def _compose_of_first_raises(r):
    real = r._compose

    def compose(v, *a, **k):
        if v is r._first_view:
            _raising()
        return real(v, *a, **k)

    return compose


def _build(ctx, pairs, nodes):
    r = rig(ctx, effects=(), hands=True)
    r.media = _media(a=Still(_rgba(16, 9, (255, 0, 0), right=(0, 0, 255))))
    r.media.channels["a"].fit = 2
    r.fx.state.values["kaleido.1"].update(on=True, mix=1.0)
    spec = G.read_graph(wired(*pairs, nodes=nodes), effects=set(r.fx.state.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


# (case: wired pairs, nodes, the outputs that stay as drawn, how the failure is
# made, and where it is recorded)
CASES = {
    "face pass": (FACES, KALEIDO, (1,), lambda r, mp: mp.setattr(r.fx, "run_one", _raising),
                  lambda r, vs: r.face_error),
    "hands": (HANDS, [], (1,), lambda r, mp: mp.setattr(r.ghost_of("hands.1"), "settle", _raising),
              lambda r, vs: r.ghost_of("hands.1").error),
    "hands over": (OVER, [{"kind": "scene", "instance": 2}], (1,),
                   lambda r, mp: mp.setattr(r.ghost_of("hands.1"), "draw_solid", _raising),
                   lambda r, vs: r.ghost_of("hands.1").error),
    "delay write": (DELAY, [{"kind": "delay"}], (0, 2),
                    lambda r, mp: mp.setattr(G, "delay_due", _raising),
                    lambda r, vs: r._graph.nodes["delay.1(write)"].said),
    "end": (END, [], (1,),
            lambda r, mp: mp.setattr(G.Shown, "paint", _paint_of_scene_raises(G.Shown.paint)),
            lambda r, vs: vs[0].error),
    "output": (END, [], (1,),
               lambda r, mp: mp.setattr(r, "_compose", _compose_of_first_raises(r)),
               lambda r, vs: vs[0].error),
}


@pytest.mark.parametrize("case", CASES)
def test_a_raising_part_is_recorded_and_every_other_output_draws(ctx, monkeypatch, case):
    pairs, nodes, kept, fail, said = CASES[case]
    n = 3 if case == "delay write" else 2
    want = run(ctx, _build(ctx, pairs, nodes), views(ctx, *[S() for _ in range(n)]), frames=3)
    r = _build(ctx, pairs, nodes)
    vs = views(ctx, *[S() for _ in range(n)])
    r._first_view = vs[0]
    fail(r, monkeypatch)
    rebound = []
    real_rebind = r._rebind
    monkeypatch.setattr(r, "_rebind", lambda t, vp: rebound.append(t) or real_rebind(t, vp))
    got = run(ctx, r, vs, frames=3)             # (the frame completes)
    assert "boom" in said(r, vs) or "RuntimeError" in said(r, vs), said(r, vs)
    # the target the frame's other passes draw into is bound again after each
    # failure (the faces' caller binds the scene's next whatever the pass left)
    if case != "face pass":
        assert len(rebound) >= 3 and all(t is not None for t in rebound), rebound
    for k in kept:
        assert got[k] is not None and got[k].any() and np.array_equal(got[k], want[k]), k
