"""Sized frame textures are made once, reused while used and released after, so
a flick or a load allocates nothing per frame."""

from __future__ import annotations

import frame_runs
import pytest
from support.faces_view import faces_view
from support.graph_faces import Still, _faces, _fbo, _media, _px, _rgba
from support.graph_resize import FACTORY_FRAME
from support.graph_switch import BLUE, section
from support.graph_wired import wired

from hyperspace import graph as G
from hyperspace import view
from hyperspace.outputs import Switches, View
from hyperspace.view import SHAPE, ResizeState, ShapeState, SwitchState

RED = (255, 0, 0)
SWITCH = {"kind": "switch"}
RESIZE = {"kind": "resize"}
CHANNEL_OUT = [("channel.a", "resize.1.image"), ("resize.1", "output.2.image")]
WIDE = (160, 90)
moderngl = pytest.importorskip("moderngl")


def _switch_renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(frame_runs.over(frame_runs.section(), *pairs, nodes=nodes),
                        effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    import _eq  # TEMP-EQ

    from tools.migration import oldsection as O  # TEMP-EQ
    from tools.migration.graphmigrate import wired_wiring  # TEMP-EQ
    _old = [(a.replace("channel.", "media."), b.replace("pattern.1.media", "pattern.media")) for a, b in pairs]  # TEMP-EQ
    _eq.same(wired_wiring(O.read(section(("frame", "fx.image"), *_old, nodes=nodes), effects=set(st.specs)).wiring()), r.wiring)  # TEMP-EQ
    return r


def _switch_views(ctx, size=(96, 64)):
    return [View(Switches(), size, target=_fbo(ctx, *size))]


def _switch_frame(ctx, r, s, vs, k=0):
    size = vs[0].size
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return _px(vs[0].target)


def _faces_view():

    return faces_view(media_scale=1.0, nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4, pitch=0.25, faces=True, lines=False, points=False, bright=2.0, zoom=1.6)})


def _spec(*pairs, nodes=(), effects=None):
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=nodes),
                        **({"effects": effects} if effects is not None else {}))
    assert not spec.notes, spec.notes
    return spec


def _wired_renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    """A renderer over a wired frame: `pairs`, then the factory frame's six wires."""
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=nodes), effects=set(st.specs))
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    return r


def _views(ctx, size, n=2):
    return [View(Switches(), size, target=_fbo(ctx, *size)) for _ in range(n)]


def _frame(ctx, r, s, vs, size, k=0):
    r.draw_outputs(s, *size, 1.0, vs, t_now=2.0 + k / 60)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target) for v in vs]


def _s(**kw) -> view.ViewState:
    return _faces(nodes={"resize.1": ResizeState(**kw)})


def _own(r, size=None):
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "resize.1#own"]
    if size is None:
        return keys
    return r._frames[("resize.1#own", size)][0]


def test_flicking_a_switch_or_stepping_a_size_reuses_the_textures(ctx):
    from hyperspace.render import SIZED_KEEP_FRAMES

    # a switch flicked every frame between two branches made at different
    # sizes allocates nothing: a sized texture is kept SIZED_KEEP_FRAMES
    # frames after its last use, so their count is stable and they are the
    # same objects throughout
    assert SIZED_KEEP_FRAMES == 30
    m = _media(a=Still(_rgba(16, 9, RED)), b=Still(_rgba(40, 30, BLUE)))
    r = _switch_renderer(ctx, m, [("channel.a", "acid.2.image"), ("acid.2", "switch.1.in1"),
                                  ("channel.b", "acid.3.image"), ("acid.3", "switch.1.in2"),
                                  ("switch.1", "pattern.1.media")],
                         [SWITCH, {"kind": "effect", "file": "acid", "instance": 2},
                          {"kind": "effect", "file": "acid", "instance": 3}], {"acid": 3},
                         {n: {"on": True, "mix": 1.0} for n in ("acid.2", "acid.3")})
    vs = _switch_views(ctx, (160, 120))
    s = _faces_view()

    def sized() -> set[int]:
        frames = [t for k, (t, _) in r._frames.items() if isinstance(k, tuple)]
        pools = [t for pool in getattr(r, "_pools", {}).values() for t, _ in pool]
        return {id(t) for t in (*frames, *pools)}

    counts, seen = [], set()
    for k in range(100):
        s.nodes["switch.1"] = SwitchState(1 + k % 2)
        _switch_frame(ctx, r, s, vs, k)
        now = sized()
        counts.append(len(now))
        if k >= 2:
            seen |= now
    assert counts[2] > 0 and len(set(counts[2:])) == 1, counts
    assert len(seen) == counts[2], (len(seen), counts[2])

    # 64 -> 128 -> 64 -> 128 makes two own targets, each once, and keeps both
    r = _wired_renderer(ctx, _media(a=Still(_rgba(16, 9))), CHANNEL_OUT, [RESIZE])
    s, vs = _s(size=2), _views(ctx, WIDE)
    glo = []
    for k, idx in enumerate((2, 3, 2, 3)):
        s.nodes["resize.1"].size = idx
        _frame(ctx, r, s, vs, WIDE, k)
        own = (64, 36) if idx == 2 else (128, 72)
        glo.append(_own(r, own).glo)
    assert sorted(_own(r)) == [("resize.1#own", (64, 36)), ("resize.1#own", (128, 72))]
    assert glo[0] == glo[2] and glo[1] == glo[3] and glo[0] != glo[1]


def test_a_load_frees_the_last_patches_frame_targets(ctx):
    media = _media(a=Still(_rgba(16, 9)), b=Still(_rgba(16, 9, BLUE)))
    s, vs = _s(size=2), _views(ctx, WIDE, 3)
    r = _wired_renderer(ctx, media, [*CHANNEL_OUT, ("resize.1", "output.3.image")], [RESIZE])
    for k in range(3):
        _frame(ctx, r, s, vs, WIDE, k)
    a_keys = set(r._frames)
    assert {"shown(resize.1)", "media.a", ("resize.1#own", (64, 36))} <= a_keys, a_keys
    b = [("channel.b", "output.2.image")]
    r.wiring = _spec(*b).wiring()
    _frame(ctx, r, s, vs, WIDE, 0)
    b_keys = set(r._frames) - a_keys
    for k in range(60):
        _frame(ctx, r, s, vs, WIDE, k)
    left = set(r._frames)
    assert not [k for k in left if "resize.1" in str(k) or "media.a" in str(k)], left
    fresh = _wired_renderer(ctx, media, b)
    for k in range(60):
        _frame(ctx, fresh, s, vs, WIDE, k)
    assert left == set(fresh._frames) and b_keys <= left, (left, set(fresh._frames))
