"""Helpers the outputs tests share with other test modules."""

from __future__ import annotations

import weakref

import frame_runs
import pytest
from wiredframe import wire_switches

from hyperspace import graph as G
from hyperspace import outputs as O
from hyperspace.ghost import GuideState, OneTracker
from hyperspace.view import SHAPE, CompositeState, ShapeState, shape_of
from support.faces_view import faces_view

moderngl = pytest.importorskip("moderngl")

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
ECHOES = 8                      # the echoes' delay keeps this many, every frame
CHANNELS = "abcdefgh"          # a view's `media` k is channel CHANNELS[k - 1]


def _src(guide: bool = False, tmp=None):
    """Two synthetic hands (support.ghost's), with the axes for a guide."""
    from support.ghost import both, tracker

    if not guide:
        return tracker()
    from types import SimpleNamespace as NS

    from hyperspace.hands import HandSettings, HandsIO

    io = HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                 out=NS(send=print))
    for st in io.state:
        st.follow.y = 0.7
    return NS(skeleton=both(), cfg={"mode": "desktop"}, axes=io.axes, state=io.state,
              gates=io.gates)


W, H = 480, 320                 # the ghost's size: its hand masks line up


# each rig's guide (`rig`'s `guide`): the state `run` puts in its view's node store
GUIDES: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()
# each rig's hands opacity (`rig`'s `alpha`): the over alpha `run` gives the
# composites that lay the hands' scene and their guide
LAID: weakref.WeakKeyDictionary = weakref.WeakKeyDictionary()


def rig(ctx, *, effects=("warp.1",), hands=True, bg=1.0, echoes=False, dim=1.0, guide=0,
        alpha=1.0, faces=False, frame=None):
    """A renderer with `effects` on, the ghost hands on (synthetic), the
    master dim and the ground as asked. Its frame runs the effects on, in
    order, between the scene and All outputs (`frame_runs.of_fx`); `frame`:
    `frame_runs.section`'s other words for it (the hands in the scene, how
    their scene is laid). `faces`: hueturn on as well, on no wire; faces
    draw only where a wire puts them (tests/graph/test_scenes_and_composites.py),
    so it changes no byte."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer

    fx = FxState()
    for n in effects:
        fx.values[n]["on"] = True
    r = Renderer(ctx, fx=fx)
    # the effects' run, kept for `frame_of` and the stack's passes
    r.run_names, faces_run = frame_runs.on(fx)
    r.frame = frame_runs.section(*r.run_names, faces=faces_run, **(frame or {}))
    r.wiring = frame_runs.wiring_of(G.read_graph(r.frame))
    if faces:
        fx.values["hueturn.1"]["on"] = True
    r.bg_alpha, r.dim = bg, dim
    if echoes:
        with_echoes(r, r.frame)
    g = r.ghost_of("hands.1")
    g.state.on = hands
    GUIDES[r] = GuideState(show=guide)
    LAID[r] = alpha
    r.hands_devices = OneTracker(_src(guide=bool(guide)) if hands else None)
    return r


def wire_view(r, s):
    """`r` wired for its effects and view `s`: the effects on, by order, in
    the run — those `aimed` (an `FxState` attribute) for the faces wired
    `pattern.1 → … → shape.1.faces` —, the view's channel (`media`, 1 the
    first) into `pattern.1.media`, and the echoes' tracer where `r.echoes`
    asks (`with_echoes`)."""
    st = r.fx.state
    media = int(getattr(s, "media", 0) or 0)
    sec = frame_runs.section_of_fx(st, getattr(st, "aimed", ()),
                                   media=CHANNELS[media - 1] if media else "")
    if getattr(r, "echoes", False):
        with_echoes(r, sec)
    else:
        r.wiring = frame_runs.wiring_of(G.read_graph(sec))
    return r


def frame_of(r, **kw) -> dict:
    """`r`'s run of effects (`rig`) in `frame_runs.section`'s frame with
    `kw` (the hands in the scene, how their scene is laid)."""
    return frame_runs.section(*r.run_names, **kw)


def with_echoes(r, sec: dict, *, hands_too: bool = False) -> None:
    """`r` wired with the wired section `sec` and a tracer of its scene from
    public parts — as the tracers starter spawns one: the scene's picture
    into a delay (keeping `ECHOES`, every frame: `scene_view`'s), its stack
    into a trail laid add, the trail added onto the run's picture by a
    composite (blend add). `hands_too`: the delay keeps the scene with hands
    1's scene (`frame_runs.HANDS_SCENE`) laid on by a composite (the blend
    the frame lays it by). The section is
    kept whole as the base `wire_switches` wires the windows' states over
    (a `Wiring` keeps no delay entry, only the wires to it)."""
    wires = [dict(w) for w in sec["wires"]]
    nodes = list(sec.get("nodes") or [])
    held = "scene"
    if hands_too:
        laid = next((e.get("blend") for e in nodes if e.get("kind") == "composite"
                     and e.get("instance", 1) == frame_runs.HANDS), None)
        nodes.append({"kind": "composite", **({"blend": laid} if laid not in (None, "over")
                                              else {})})
        wires += [{"from": "scene", "to": "composite.1.under"},
                  {"from": frame_runs.HANDS_SCENE, "to": "composite.1.over"}]
        held = "composite.1"
    taken = {n.get("instance", 1) for n in nodes if n.get("kind") == "composite"}
    k = next(k for k in range(1, 9) if k not in taken)
    add = f"composite.{k}"
    # the run's head: the scene's picture into the first effect, or All outputs
    head = next(w for w in wires if w["from"] == "scene"
                and not (hands_too and w["to"] == "composite.1.under"))
    wires.remove(head)
    wires += [{"from": held, "to": "delay.1.image"}, {"from": "delay.1", "to": "trail.1.slot.1.stack"},
              {"from": "scene", "to": f"{add}.under"}, {"from": "trail.1.slot.1", "to": f"{add}.over"},
              {"from": add, "to": head["to"]}]
    nodes += [{"kind": "delay"}, {"kind": "effect", "file": "trail"},
              {"kind": "composite", "blend": "add", **({"instance": k} if k > 1 else {})}]
    sec = {**sec, "nodes": nodes, "wires": wires}
    r.fx.state.values["trail.1"].update(on=True, lay=1)       # (lay: add)
    r._wiredframe_base = sec
    spec = G.read_graph(sec)
    assert not spec.notes, spec.notes
    r.wiring = frame_runs.wiring_of(spec)


def scene_view() -> object:
    """The frame's view state; a delay named `delay` (the echoes', `rig`)
    keeps `ECHOES` frames, taking one every frame."""
    from hyperspace.view import DelayState

    return faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                            yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                            faces=True),
                                       "delay.1": DelayState(depth=ECHOES)})


def history(r):
    """The echoes' history (`rig(echoes=True)`): the delay's stack — the
    frames it keeps, newest first, and its layers' bytes."""
    import numpy as np

    stack = r._delays["delay.1"].stack
    return list(stack.entries), np.frombuffer(stack.tex.read(), dtype=np.uint8)


def fbo(ctx, w=W, h=H, samples=0):
    return ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4, samples=samples)])


def px(ctx, f, samples=0):
    """(h, w, 4) ints, top row first; a multisampled target resolved first."""
    import numpy as np

    w, h = f.size
    samples = samples or int(getattr(f.color_attachments[0], "samples", 0) or 0)
    if samples:
        flat = fbo(ctx, w, h)
        ctx.copy_framebuffer(flat, f)
        data = flat.read(components=4)
        f.use()                  # never release a bound framebuffer (see `today`)
        flat.release()
    else:
        data = f.read(components=4)
    return np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4)[::-1].astype(int)


def same_bytes(ctx, a, b) -> bool:
    """Two pictures (`px`) alike: byte for byte on Apple's GL, within a
    step in a channel elsewhere. Every 1:1 read is a texelFetch, so the
    copies are exact on every driver; what Mesa's llvmpipe (the CI
    runner's) still moves by a step is the effect's own pass, two ways:
    it filters in 32-bit float, so an effect's picture held in a
    half-float pool texture then shown into RGBA8 rounds twice where one
    painted straight into RGBA8 rounds once; and it interpolates `v_uv` a
    rounding apart on a multisampled target, which moves warp's displaced
    reads. (Apple filters a half-float texture in half precision, so its
    pictures agree.)"""
    import numpy as np

    if "Apple" in ctx.info["GL_RENDERER"]:
        return np.array_equal(a, b)
    return a.shape == b.shape and int(np.abs(a - b).max()) <= 1


def views(ctx, *switches, sizes=None, bg=1.0):
    """One offscreen view per `Switches` (default size W×H)."""
    out = []
    for k, sw in enumerate(switches):
        size = (sizes or {}).get(k, (W, H))
        out.append(O.OutputDraw(sw, size, target=fbo(ctx, *size), bg_alpha=bg))
    return out


def wviews(ctx, r, *states, sizes=None, bg=1.0):
    """One offscreen view per state (`views`), `r` wired for them first
    (`wiredframe.wire_switches`: a `Thru` is its output's
    wiring, a `Switches` the window's mutes)."""
    return views(ctx, *wire_switches(r, *states), sizes=sizes, bg=bg)


def run(ctx, r, vs, frames=4, t0=2.0, spin=0.05):
    """`frames` frames of draw_outputs; each view's last picture. Every
    frame ends on the first view's target with its rect."""
    s = scene_view()
    if r in GUIDES:
        s.nodes["hands.1.guide"] = GUIDES[r]
    if LAID.get(r, 1.0) != 1.0:
        held = {f"composite.{e.get('instance', 1)}" for e in (r.frame.get("nodes") or ())
                if e.get("kind") == "composite"}
        for comp in {frame_runs.HANDS_OVER, frame_runs.GUIDE_OVER} & held:
            s.nodes[comp] = CompositeState(over_alpha=LAID[r])
    shape = shape_of(s)
    for k in range(frames):
        shape.ang = [a + spin for a in shape.ang]
        r.draw_outputs(s, W, H, 1.0, vs, t_now=t0 + k / 30)
        assert ctx.fbo is vs[0].target and ctx.viewport == vs[0].rect
    assert ctx.error == "GL_NO_ERROR"
    return [px(ctx, v.target) if isinstance(v.target, moderngl.Framebuffer) else None
            for v in vs]


def _stack_names(r) -> list[str]:
    """The effects the retired stack ran:
    the run's, in its order, those live."""
    st = r.fx.state
    return [n for n in getattr(r, "run_names", ()) if st.live(n)]


def _stack_begin(r, size):
    """`FxChain.begin` as it was: the first of the pool's textures' framebuffer."""
    fx = r.fx
    return fx.pool(size, max(2, len(fx._tex)))[0][1]


def _stack_run(r, target, t) -> list[str]:
    """`FxChain.run` as it was, verbatim in effect: every live effect that
    built, one after another between the pool's first two textures, the
    last into `target`; none built, a copy — each pass `run_one`'s."""
    fx = r.fx
    fx.state.advance_to(t)
    passes = [n for n in _stack_names(r) if fx.ready(n)]
    pool = fx.pool(fx.size, max(2, len(fx._tex)))
    src = 0
    if not passes:
        target.use()
        pool[0][0].use(location=0)
        fx._copy_vao.render(moderngl.TRIANGLES, vertices=3)
    for k, name in enumerate(passes):
        last = k == len(passes) - 1
        fx.run_one(name, pool[src][0], target if last else pool[1 - src][1], t)
        src = 1 - src
    return passes


def _presented(ctx, r, pairs, frames=4):
    """Each (switches, size) twice in one frame: a target view and a
    presenter view. The presenter (outputs.Presenter, on this context:
    a stand-in for another window's, which shares textures by GL name)
    shows its handoff into a framebuffer of that size. Returns
    [(target picture, presented picture)]."""
    pres = O.Presenter(ctx)
    # (each state's two windows wired for it, `wire_switches`)
    sws = wire_switches(r, O.Switches(), *(sw for sw, _ in pairs for _ in (0, 1)))
    vs = [O.OutputDraw(sws[0], (W, H), target=fbo(ctx))]
    for i, (_, size) in enumerate(pairs):
        vs.append(O.OutputDraw(sws[1 + 2 * i], size, target=fbo(ctx, *size)))
        vs.append(O.OutputDraw(sws[2 + 2 * i], size, presenter=pres))
    run(ctx, r, vs, frames=frames)
    out = []
    for i in range(len(pairs)):
        tv, pv = vs[1 + 2 * i], vs[2 + 2 * i]
        dst = fbo(ctx, *pv.size)
        pres.present(pv.handoff, pv.size, target=dst)
        assert ctx.fbo is dst and ctx.viewport == (0, 0, *pv.size)    # left bound
        out.append((px(ctx, tv.target), px(ctx, dst)))
    vs[0].target.use()
    pres.release()
    return out
