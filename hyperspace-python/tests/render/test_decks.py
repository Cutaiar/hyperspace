"""A second renderer shares the first's context and clock."""

from __future__ import annotations

import numpy as np
import pytest
from support.graph_faces import _fbo, _px

from ._21 import HUES, READ, _draw, _faces, _hue_rgb, _rig

moderngl = pytest.importorskip("moderngl")


@pytest.mark.slow
def test_each_deck_has_its_own_budget_so_one_never_starves_the_other(ctx, monkeypatch):
    """Sibling renderers (the two decks) share a GL context. Each holds at most
    `stack.BUDGET` of stacks, so a deck that filled its budget never leaves the
    deck faded in with nothing to read (the total is bounded, and one deck cannot
    take it all)."""
    from hyperspace import stack
    from hyperspace.outputs import OutputDraw, Switches

    a, sa = _rig(ctx, READ, depth=8, values={"read": {"at": 0.0}})
    b = a.sibling()
    b.ghost_of("hands.1").state.on = False
    b.wiring = a.wiring
    b.fx.state.values["colour.1"].update({"on": True, "saturation": 1.0, "value": 1.0})
    b.fx.state.values["read.1"]["on"] = True
    sb = _faces()
    sb.nodes["delay.1"] = type(sa.nodes["delay.1"])(depth=8)
    monkeypatch.setattr(stack, "BUDGET", stack.frame_bytes((32, 24)) * 4)   # 4 a deck
    for i in range(4):                     # deck a alone first: it takes its whole budget
        v = OutputDraw(Switches(), (32, 24), target=_fbo(ctx, 32, 24))
        a.draw_outputs(sa, 32, 24, 1.0, [v], t_now=1.0 + i / 60)
    for i, h in enumerate(HUES):           # then deck b comes on: it still keeps frames
        b.fx.state.values["colour.1"]["hue"] = h
        for r, s in ((a, sa), (b, sb)):
            v = OutputDraw(Switches(), (32, 24), target=_fbo(ctx, 32, 24))
            r.draw_outputs(s, 32, 24, 1.0, [v], t_now=2.0 + i / 60)

    np.testing.assert_allclose(_px(v.target)[12, 16, :3], _hue_rgb(HUES[-2]), atol=2)
    held = [r.delay_stack("delay.1") for r in (a, b)]
    assert [st.depth for st in held] == [4, 4]
    assert stack.held(ctx) <= 2 * stack.BUDGET      # two decks, a budget each
    assert all("keeps 4 of 8" in st.error for st in held)


@pytest.mark.slow
def test_a_second_deck_shares_the_context_and_the_clock_and_takes_the_running_clocks(ctx):
    a, sa = _rig(ctx, READ, depth=4, values={"read": {"at": 0.0}})
    for i, h in enumerate(HUES):
        _draw(ctx, a, sa, h, t=1.0 + i / 60)
    b = a.sibling()

    # one context, one wall clock
    assert b.ctx is a.ctx
    assert b._t0 == a._t0
    assert abs(b.now() - a.now()) < 0.5
    assert b.now(3.25) == a.now(3.25) == 3.25

    # copy on air takes the patterns' and effects' running clocks
    a._ptime = {"pattern.1": (7.5, 2.0), "pattern.2": (1.0, 2.0)}
    a.fx.state.phase["colour.1"] = 2.5
    a.fx.state._clocks()["colour.1"] = {"u_x": 3.0}
    a.fx.state.phase["not_in_b"] = 9.0
    b.take_running(a)
    assert b._ptime == a._ptime and b._ptime is not a._ptime
    assert b.fx.state.phase["colour.1"] == 2.5
    assert b.fx.state._clocks()["colour.1"] == {"u_x": 3.0}
    assert b.fx.state._clocks()["colour.1"] is not a.fx.state._clocks()["colour.1"]
    assert "not_in_b" not in b.fx.state.phase

    # off air: frame-sized targets go, delays and their stacks stay
    st = a.delay_stack("delay.1")
    pair = a.delay_pair("delay.1")
    assert st.depth == 4
    a._frame_target("probe", (32, 24))
    assert "probe" in a._frames
    a.release_sized()
    assert ctx.error == "GL_NO_ERROR"
    assert a._frames == {} and not a.__dict__.get("_pools")
    assert all(sp.target.tex is None for sp in a._scene_passes().values())
    assert a.delay_pair("delay.1") is pair
    assert a.delay_stack("delay.1") is st and st.depth == 4
