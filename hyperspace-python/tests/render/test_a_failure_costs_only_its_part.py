"""A raising pass costs only its own part, and the window is bound again on every exit."""

from __future__ import annotations

from types import SimpleNamespace as NS

import frame_runs
import numpy as np
import pytest
from support.analyzer import engine
from support.faces_view import faces_view
from support.ghost import tracker
from support.outputs import (
    H,
    W,
    fbo,
    rig,
    run,
    scene_view,
    views,
    with_echoes,
)
from support.params import make
from support.thumbnails import SIZE, S, _px, _views, _wire

from hyperspace import ghost as G
from hyperspace import outputs as O
from hyperspace import render
from hyperspace.control import Control
from hyperspace.fx import FxState
from hyperspace.ghost import OneTracker
from hyperspace.hands import HandSettings, HandsIO
from hyperspace.overlay import Output
from hyperspace.params import build_registry
from hyperspace.render import Renderer
from hyperspace.view import SHAPE, DelayState, ShapeState, shape_of

from ._1 import (
    VIEW,
    Raises,
    aimed,
    card,
    carded,
    dim_frames,
    dim_renderer,
    face_view,
    fdraw,
    hands,
    pixels,
    ragged,
    window,
)

moderngl = pytest.importorskip("moderngl")


# ---- the hands' frame helpers ----

def frame(ctx, *, src=None, on=True, fx: FxState | None = None, frames=4,
          renderer: Renderer | None = None, t0: float = 2.0, guide: G.GuideState | None = None):
    """(RGBA frame, renderer) after `frames` frames at 30 fps; `guide` the
    guide node's state (none: off)."""
    f = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)])
    r = renderer or Renderer(ctx, fx=fx)
    if renderer is None and fx is not None:      # its run, as a load lands it
        r.wiring = frame_runs.of_fx(fx)
    r.ghost_of("hands.1").state.on = on
    r.hands_devices = OneTracker(src)
    s = faces_view(nodes={SHAPE: ShapeState.at(ang=list(VIEW["ang"]), yaw=VIEW["yaw"],
                                              pitch=VIEW["pitch"]),
                          "hands.1.guide": guide if guide is not None else G.GuideState()})
    for k in range(frames):
        f.use()
        ctx.viewport = (0, 0, W, H)
        r.draw(s, W, H, t_now=t0 + k / 30)
        assert ctx.fbo is f                       # the frame ends on its target
    out = np.frombuffer(f.read(components=4), dtype=np.uint8).reshape(H, W, 4)[::-1].copy()
    f.release()
    return out, r


def _routed_rig(tmp_path, rows):
    """A real registry, routing table and HandsIO with `rows` (source
    addresses) as performer rows, the hand lanes published."""
    from hyperspace.routing import Binding, Bindings, Router

    reg = make(tmp_path)[0]
    router = Router(reg, Bindings([Binding(src, "shape.1.bright", "position") for src in rows]))
    io = HandsIO(HandSettings.from_config({}), {}, source=NS(latest=lambda: (0, 0.0, {})),
                 out=NS(send=print))
    io.poll(1 / 60, router=router)                  # publishes hand:<name> → lane
    return router, io


def _tethered(ctx, tmp_path):
    """A renderer, its guide's params (beside each hand, tethers on) in a
    registry of their own, the source it reads and the guide's state."""
    from hyperspace.params import Registry

    router, io = _routed_rig(tmp_path, ["hand:left.x", "hand:left.roll", "hand:right.y"])
    for st in io.state:
        st.follow.y = 0.6
    from support.ghost import both
    src = NS(skeleton=both(), cfg={"mode": "desktop"}, axes=io.axes, state=io.state,
             gates=io.gates, layout=io.layout, frame=io.frame)
    r = Renderer(ctx)
    reg = Registry()
    st = G.GuideState()
    G.register_guide(reg, "hands.1.guide", st)
    r.hands_router = router
    reg["hands.1.guide.show"].set(1)
    reg["hands.1.guide.tethers"].set(True)
    return r, reg, src, st


# ---- a driver that refuses a program ----

@pytest.mark.slow
def test_a_dim_program_the_driver_refuses_leaves_the_frame_and_says_why(ctx, monkeypatch):
    import hyperspace.render as R

    ref = dim_renderer(ctx)                         # the same frames, never dimmed
    want = [dim_frames(ctx, ref, 1.0, t0=t0) for t0 in (2.0, 3.0)]
    ref.on_reload()
    want.append(dim_frames(ctx, ref, 1.0, t0=4.0))
    monkeypatch.setattr(R, "DIM_FS", "#version 330\nvoid main() { nope; }")
    r = dim_renderer(ctx)
    got = dim_frames(ctx, r, 0.5)                   # never raises
    assert np.array_equal(got, want[0])             # undimmed, and nothing half-drawn
    assert r.dim_error.startswith("dim:") and r._dim_prog is None
    monkeypatch.undo()
    built = []
    monkeypatch.setattr(R.Renderer, "_build_dim",
                        lambda self, real=R.Renderer._build_dim: built.append(1) or real(self))
    assert np.array_equal(dim_frames(ctx, r, 0.5, t0=3.0), want[1])
    assert len(built) == 4 and r._dim_prog is None  # asked, answered from the error: no compile
    r.on_reload()                                   # a fixed edit builds again
    assert r.dim_error == ""
    half = dim_frames(ctx, r, 0.5, t0=4.0)
    assert np.abs(half[..., :3] - want[2][..., :3] * 0.5).max() <= 1
    prog = r._dim_prog
    r.on_reload()                                   # and a reload rebuilds the program
    assert r._dim_prog is None
    dim_frames(ctx, r, 0.5, frames=1, t0=5.0)
    assert r._dim_prog is not None and r._dim_prog is not prog


@pytest.mark.slow
def test_a_shader_the_driver_refuses_leaves_the_frame_and_says_why(ctx, monkeypatch):
    base, _ = frame(ctx)
    monkeypatch.setattr(G, "SHADE_FS", "#version 330\nvoid main() { nope; }")
    out, r = frame(ctx, src=tracker())
    assert np.array_equal(out, base)                   # no hands, no half-built pass
    assert r.ghost_of("hands.1").error.startswith("ghost:") and r.ghost_of("hands.1").geometry is None
    monkeypatch.undo()
    r.ghost_of("hands.1").on_reload()                                # a fixed edit builds again
    out, _ = frame(ctx, src=tracker(), renderer=r, t0=5.0)
    assert not np.array_equal(out, base) and r.ghost_of("hands.1").error == ""


# ---- the faces ----

@pytest.mark.slow
def test_a_face_pass_that_raises_leaves_the_frame_and_the_window_bound(ctx):
    """A seed or a chain that raises is caught in the face pass: the frame
    is the frame with no face effect, `face_error` says why, the window is
    bound. A raise from the scene pass itself still ends on the window (the
    draw's own finally) and the picture is not left handed over."""
    c = card()
    want = fdraw(ctx, carded(Renderer(ctx), c), face_view(c, mode=2), frames=2)

    r = carded(Renderer(ctx, fx=aimed("plasma")), c)
    vao = r._seed_vao
    r._seed_vao = Raises("the seed broke")
    got = fdraw(ctx, r, face_view(c, mode=2), frames=2)   # never raises; ends on the window
    assert np.array_equal(got, want)
    assert r.face_error.startswith("faces: RuntimeError: the seed broke") and r._pic is None
    r._seed_vao = vao                                # mended: the picture is back, the error gone
    assert not np.array_equal(fdraw(ctx, r, face_view(c, mode=2), frames=2), want)
    assert r.face_error == ""
    r._seed_vao = Raises("again")                    # and an error does not outlive its pass:
    fdraw(ctx, r, face_view(c, mode=2))
    assert r.face_error
    r.fx.state.values["plasma.1"]["on"] = False        # nothing aimed at the faces any more
    fdraw(ctx, r, face_view(c, mode=2))
    assert r.face_error == ""
    r.fx.state.values["plasma.1"]["on"] = True
    r._seed_vao = vao

    r = carded(Renderer(ctx, fx=aimed("plasma")), c)

    def broken(*a, **k):
        r.face_pics["shape.1"].fbo.use()                         # mid-chain: its own framebuffer bound,
        ctx.disable(moderngl.BLEND)                  # blending off
        raise RuntimeError("the chain broke")

    r.fx.run_one = broken                            # (the faces' run's pass)
    got = fdraw(ctx, r, face_view(c, mode=2), frames=2)
    assert np.array_equal(got, want) and r.face_error.startswith("faces: RuntimeError: the chain")
    del r.fx.run_one

    # a raise let through the frame (the scene pass, a face effect running)
    win = window(ctx)
    s = face_view(c, mode=2)
    r.draw(s, 160, 100, t_now=0.0)
    before = pixels(win)
    real = r.draw_posed              # (the graph's shape draws a pose)

    def once(*a, **k):
        r.draw_posed = real
        assert r._pic is r.face_pics["shape.1"].tex              # the picture was handed over…
        raise RuntimeError("one bad frame")

    r.draw_posed = once
    with pytest.raises(RuntimeError, match="one bad frame"):
        r.draw(s, 160, 100, t_now=1.0)
    assert ctx.fbo is win and ctx.viewport == (0, 0, 160, 100) and r._pic is None   # …and taken back
    shape_of(s).ang = [a + 0.4 for a in shape_of(s).ang]
    r.draw(s, 160, 100, t_now=2.0)
    assert ctx.fbo is win and np.abs(pixels(win) - before).mean() > 0.2
    win.release()


# ---- the hands ----

@pytest.mark.slow
@pytest.mark.parametrize("where", ["build", "label", "depth"])
def test_a_failed_hands_build_leaves_the_no_hands_frame_and_retries(ctx, tmp_path, monkeypatch,
                                                                    where):
    """The tethers' labels failing — their program will not build, or a label
    will not rasterise (a font) — or a piece of the guide's picture the driver
    refuses (its depth buffer): nothing half-built, what was made released,
    the frame the one without the failed part, `Ghost.error` saying why once,
    no param written, no frame raising, and a later frame recovering."""
    if where == "depth":
        base, _ = frame(ctx, src=tracker())                # the hands, no guide
        r = Renderer(ctx)
        on = G.GuideState(show=1)
        frame(ctx, renderer=r, on=False, frames=1, guide=on)   # the renderer's own targets first
        made, refused = [], []
        real_tex = moderngl.Context.texture

        def tex(self, *a, **k):
            t = real_tex(self, *a, **k)
            made.append(t)
            return t

        def no_depth(self, *a, **k):
            refused.append(1)
            raise moderngl.Error("out of memory")

        with monkeypatch.context() as m:
            m.setattr(moderngl.Context, "texture", tex)
            m.setattr(moderngl.Context, "depth_renderbuffer", no_depth)
            out, _ = frame(ctx, src=tracker(), renderer=r, guide=on)   # four frames, none raises
        gh = r.ghost_of("hands.1")
        assert np.array_equal(out, base)
        assert len(refused) == 4                               # each frame tried from nothing
        assert gh._ro_tex is None and gh._ro_fbo is None and gh._ro_msaa is None
        assert gh._ro_res == [] and gh._ro_size == (0, 0) and gh.guide_tex is None
        ours = [t for t in made if t.size == (W, H) and t.components == 4]
        assert len(ours) == 4 and all(type(t.mglo).__name__ == "InvalidObject" for t in ours)
        assert gh.error == "ghost guide 480×320: Error: out of memory"
        guided, _ = frame(ctx, src=tracker(), renderer=r, t0=5.0, guide=on)   # the driver relents
        base_later, _ = frame(ctx, src=tracker(), t0=5.0)
        assert not np.array_equal(guided, base_later) and gh._ro_fbo is not None
        return

    gimbals_r, _, src, gimbals_st = _tethered(ctx, tmp_path)
    gimbals_st.tethers = False
    gimbals, _ = frame(ctx, src=src, renderer=gimbals_r, guide=gimbals_st)
    r, reg, src, st = _tethered(ctx, tmp_path)
    tries = []
    with monkeypatch.context() as m:
        if where == "build":
            def refuse(self, ctx):
                tries.append(1)
                raise RuntimeError("no program")
            m.setattr(G.TetherLabels, "__init__", refuse)
        else:
            def no_font(self, text, px):
                tries.append(1)
                raise OSError("no font")
            m.setattr(G.TetherLabels, "_label", no_font)
        out, _ = frame(ctx, src=src, renderer=r, guide=st)    # four frames, none raises
    assert reg["hands.1.guide.tethers"].value is True and st.tethers is True
    assert len(tries) == 1                                # once, not every frame
    assert r.ghost_of("hands.1").error.startswith("ghost tethers: ")
    assert np.array_equal(out, gimbals)                   # the hands and the guide, no tethers
    assert out[..., 3].min() == 255
    # switched off and on: tried again, and now the labels draw
    r.ghost_of("hands.1").state.on = False
    frame(ctx, src=src, renderer=r, on=False, frames=1, guide=st)
    assert r.ghost_of("hands.1").error == ""
    again, _ = frame(ctx, src=src, renderer=r, t0=4.0, guide=st)
    gimbals_later, _ = frame(ctx, src=src, renderer=gimbals_r, t0=4.0, guide=gimbals_st)
    assert r.ghost_of("hands.1").error == ""
    assert (np.abs(again[..., :3].astype(int) - gimbals_later[..., :3]).sum(axis=2) > 30).sum() > 50


def test_a_frame_whose_picks_cannot_be_read_marks_nothing_made():
    def boom(_frame):
        raise RuntimeError("no frame")
    got = render.gpu_made(NS(pulled=boom, order=[], timed=[]), None, [])
    assert got == {"gpu_ran": frozenset(), "gpu_free": frozenset(), "gpu_built": frozenset(),
                   "gpu_owner": {}}


@pytest.mark.slow
@pytest.mark.parametrize("where", ["skeleton", "geometry", "scene"])
def test_a_raising_hands_pass_costs_no_output_its_frame_or_its_dim(ctx, where, monkeypatch):
    """A hands pass that raises — before any GL (a malformed skeleton) or in
    the middle of it (the geometry's draw, inside the hands' scene) — leaves
    every output the frame without hands through its effects, still dimmed,
    the target bound; `Ghost.error` says why, and no frame raises. Were the
    frame to raise, the dim would never run: an environment at black would
    show the scene full."""
    S_ = O.Switches
    if where in ("skeleton", "geometry"):
        want = dim_frames(ctx, dim_renderer(ctx, with_hands=False), 0.5)
        full = dim_frames(ctx, dim_renderer(ctx, with_hands=False), 1.0)
        r = dim_renderer(ctx)
        calls = []
        with monkeypatch.context() as m:
            if where == "skeleton":
                r.hands_devices = OneTracker(ragged())
            else:
                def boom(self, *a, **k):
                    calls.append(1)
                    raise RuntimeError(f"geometry {len(calls)}")
                m.setattr(G.Geometry, "draw", boom)
            got = dim_frames(ctx, r, 0.5)                 # four frames, none raises
        assert np.array_equal(got, want)                  # no hands, dimmed: not full
        assert not np.array_equal(got, full)
        if where == "skeleton":
            assert r.ghost_of("hands.1").error.startswith("ghost hands: ValueError")
        else:
            assert len(calls) == 4 and r.ghost_of("hands.1").error == (
                "ghost hands in the scene: RuntimeError: geometry 1")
        assert ctx.error == "GL_NO_ERROR"
        # the data mended (or the geometry back): the next frames draw the hands
        r.hands_devices = OneTracker(hands())
        drawn = dim_frames(ctx, r, 0.5, t0=3.0)
        assert np.abs(drawn - dim_frames(ctx, dim_renderer(ctx, with_hands=False), 0.5,
                                         t0=3.0)).sum() > 1000
    else:
        want = run(ctx, rig(ctx, hands=False, dim=0.5), views(ctx, S_(), S_(dim=0.5)))
        r = rig(ctx, dim=0.5)
        with monkeypatch.context() as m:
            m.setattr(G.Geometry, "draw", lambda *a, **k: 1 / 0)
            got = run(ctx, r, views(ctx, S_(), S_(dim=0.5)))
        assert r.ghost_of("hands.1").error == (
            "ghost hands in the scene: ZeroDivisionError: division by zero")
        for g, w_ in zip(got, want):
            assert np.array_equal(g, w_)


# ---- the views ----

def _raiser():
    """A stand-in target whose binding raises: a view that fails."""
    def boom():
        raise RuntimeError("window gone")

    return NS(use=boom, viewport=(0, 0, W, H))


@pytest.mark.slow
@pytest.mark.parametrize("where", ["target", "pipeline"])
def test_a_raising_view_falls_back_to_its_ground_and_the_rest_are_drawn(ctx, monkeypatch, where):
    """A view whose target raises, or whose effect chain raises, records the
    error; the outputs it fed show their ground; the views after it are drawn, the first target is bound with its
    rect, the dim runs; `Renderer.draw` raises the chain's error, as a frame
    always did, after the dim."""
    S_ = O.Switches
    if where == "target":
        want = run(ctx, rig(ctx, dim=0.5), views(ctx, S_()))[0]
        r = rig(ctx, dim=0.5)
        vs = views(ctx, S_(), S_(), S_())
        vs[1] = O.OutputDraw(S_(), (W, H), target=_raiser())
        a, _, c = run(ctx, r, vs)
        assert vs[1].error == "output: RuntimeError: window gone"
        assert vs[0].error == vs[2].error == ""
        assert np.array_equal(a, want) and np.array_equal(c, want)
        return

    from hyperspace.fx import FxChain

    want_ground = run(ctx, rig(ctx, dim=0.5), views(ctx, S_(picture=False)))[0]
    r = rig(ctx, dim=0.5)
    with monkeypatch.context() as m:
        # the frame's effects run one pass each (`FxChain.run_one`)
        m.setattr(FxChain, "run_one",
                  lambda self, *a: (_ for _ in ()).throw(RuntimeError("chain")))
        broken, muted = run(ctx, r, (vs := views(ctx, S_(), S_(picture=False))))
        assert vs[0].error == f"shown({frame_runs.GUIDE_OVER}): RuntimeError: chain"
        assert vs[1].error == ""
        assert np.array_equal(broken, want_ground) and np.array_equal(muted, want_ground)
        win = fbo(ctx)
        win.use()
        ctx.viewport = (0, 0, W, H)
        with pytest.raises(RuntimeError, match="chain"):
            r.draw(scene_view(), W, H, t_now=3.0)
        assert ctx.fbo is win and ctx.viewport == (0, 0, W, H)


# ---- the window's backend ----

class FakeBackend:
    """Records every window-system call; two monitors, window on the first."""

    def __init__(self):
        self.calls = []
        self.rect = (100, 100, 1280, 820)
        self.mons = [("Built-in", (0, 0, 1728, 1117)), ("Studio", (1728, 0, 2560, 1440))]

    def monitors(self):
        return [m[0] for m in self.mons]

    def monitor_name(self, m):
        return m

    def monitor_rect(self, m):
        return dict(self.mons)[m]

    def window_rect(self, win):
        return self.rect

    def set_rect(self, win, x, y, w, h):
        self.rect = (x, y, w, h)
        self.calls.append(("rect", (x, y, w, h)))

    def set_attrib(self, win, name, on):
        self.calls.append((name, on))

    def set_opacity(self, win, a):
        self.calls.append(("opacity", a))

    def raise_over_spaces(self, win, on):
        self.calls.append(("spaces", on))


def _registry():
    audio, _ = engine()
    return build_registry(faces_view(), Control(audio), audio)


def test_backend_error_is_reported_not_raised():
    reg = _registry()
    b = FakeBackend()
    out = Output("win", b, allowed=True)
    out.register(reg)

    def boom(*a):
        raise RuntimeError("no cocoa")

    b.set_attrib = boom
    reg["output.overlay"].set(True)
    out.apply()
    assert out.error.startswith("output: no cocoa")


# ---- the GPU timer ----

def _frames(ctx, r, f, n):
    s = scene_view()
    for k in range(n):
        shape_of(s).ang = [a + 0.05 for a in shape_of(s).ang]
        f.use()
        ctx.viewport = (0, 0, W, H)
        r.draw(s, W, H, t_now=2.0 + k / 60)
    return np.frombuffer(f.read(components=4), dtype=np.uint8)


def _timed_rig(ctx, timer_ctx=None):
    """A renderer with an effect on, the echoes on (a delay and a Trail) and
    the hands on, and a framebuffer."""
    from hyperspace.render import PassTimer

    r = rig(ctx, effects=("warp.1",), echoes=True)
    if timer_ctx is not None:
        r.timer = PassTimer(timer_ctx)
    return r, fbo(ctx)


def _gpu_renderer(ctx):
    """The scene through kaleido to output 1, acid wired in after it but
    switched off, wave fed by the scene and reaching nothing."""
    r = render.Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    for n in ("kaleido.1", "wave.1", "acid.1"):
        r.fx.state.values[n if "." in n else f"{n}.1"].update(on=True, mix=1.0)
    r.fx.state.values["acid.1"]["on"] = False
    assert not r.fx.compile_all()
    r.wiring = _wire(("shape.1", "scene.geometry"), ("scene", "kaleido.1.slot.1.image"),
                     ("kaleido.1.slot.1", "acid.1.slot.1.image"), ("acid.1.slot.1", "output.1.image"),
                     ("scene", "wave.1.slot.1.image"),
                     nodes=({"kind": "effect", "file": "kaleido"},
                            {"kind": "effect", "file": "wave"},
                            {"kind": "effect", "file": "acid"}))
    return r


def test_the_shown_gpu_medians_are_made_now_and_then_and_at_once_for_other_nodes(monkeypatch):
    """`PassTimer.shown` makes the medians again after `SHOWN_EVERY` frames
    read back or when the nodes change; `medians` is always today's."""
    from hyperspace.render import PassTimer

    class Query:
        elapsed = 1_000_000

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return None

    class Context:
        def query(self, **kw):
            return Query()

    made = []
    real = PassTimer.medians
    monkeypatch.setattr(PassTimer, "medians", lambda self: made.append(1) or real(self))
    timer = PassTimer(Context())
    assert timer.shown() == {}

    def frames(n: int, *names: str) -> dict:
        for _ in range(n):
            for name in names:
                with timer.time(name):
                    pass
            timer.end_frame(names)
            said = timer.shown()
        return said

    first = frames(PassTimer.LAG + 1, "scene", "warp")
    assert first == {"scene": 1.0, "warp": 1.0}
    made.clear()
    Query.elapsed = 5_000_000
    assert frames(PassTimer.SHOWN_EVERY - 1, "scene", "warp") is first and not made
    assert frames(1, "scene", "warp") == real(timer) != first and len(made) == 1
    assert first == {"scene": 1.0, "warp": 1.0}
    got = frames(PassTimer.LAG + 1, "warp", "scene", "acid")      # other nodes, another order
    assert list(got) == ["warp", "scene", "acid"] and len(made) == 2


@pytest.mark.slow
@pytest.mark.parametrize("how", ["no_queries", "fails_mid_run", "asked"])
def test_the_gpu_timer_failing_or_asked_never_changes_the_frame(ctx, how):
    """A context with no timer queries, queries failing mid-run, or the cost
    chip asking (`gpu_watch`): timing is off with a note where it must be,
    and the frames are byte for byte the untimed ones."""
    if how == "no_queries":
        from hyperspace.surface import status

        class NoTimers:
            def query(self, **kw):
                raise moderngl.Error("GL_TIME_ELAPSED is not supported")

        timed, f1 = _timed_rig(ctx)
        plain, f2 = _timed_rig(ctx, timer_ctx=NoTimers())
        assert not plain.timer.on and "no GPU timer queries" in plain.timer.note
        a = _frames(ctx, timed, f1, 8)
        b = _frames(ctx, plain, f2, 8)
        assert (a == b).all()
        assert plain.stats["gpu_ms"] == {} and plain.stats["gpu_note"] == plain.timer.note
        assert status.gpu_lines(None, plain) == [f"gpu: {plain.timer.note}"]
    elif how == "fails_mid_run":
        r, f = _timed_rig(ctx)
        if not r.timer.on:
            pytest.skip(f"this context has no timer queries: {r.timer.note}")
        want = _frames(ctx, *_timed_rig(ctx), 3)

        class Broken:
            elapsed = 0

            def __enter__(self):
                raise moderngl.Error("begin failed")

            def __exit__(self, *a):
                pass

        r.timer._free = [Broken() for _ in range(64)]
        got = _frames(ctx, r, f, 3)
        assert not r.timer.on and "begin failed" in r.timer.note
        assert (got == want).all()
    else:
        plain, asked = _gpu_renderer(ctx), _gpu_renderer(ctx)
        pv, av = _views(ctx), _views(ctx)
        for k in range(3):
            t = 2.0 + k / 60
            plain.draw_outputs(S, *SIZE, 1.0, pv, t_now=t)
            asked.gpu_watch = True
            asked.draw_outputs(S, *SIZE, 1.0, av, t_now=t)
            assert ctx.error == "GL_NO_ERROR"
            for a, b in zip(pv, av, strict=True):
                assert np.array_equal(_px(a.target), _px(b.target)), k
            assert plain.stats["effects"] == asked.stats["effects"]
        assert "wave.1" not in asked._graph.nodes       # still never built


# ---- the window is bound again on every exit ----

def _history_view():
    s = faces_view(nodes={SHAPE: ShapeState(form=3, planes=[True] * 6)})
    s.nodes["delay.1"] = DelayState(every=0, frames=2, depth=16)
    return s


@pytest.mark.slow
@pytest.mark.parametrize("case", ["raise", "cadence", "viewport"])
def test_every_exit_of_draw_outputs_leaves_the_window_bound(ctx, case):
    """Every frame ends with the caller's framebuffer bound and its rect:
    after a raise out of the scene pass, on and off a history's cadence (a
    delay taking a picture every 2 frames, a trail of them added on the
    scene), and as the viewport changes size; the next frame reaches the
    window."""

    if case == "raise":
        win = window(ctx)
        r = Renderer(ctx)
        s = faces_view(nodes={SHAPE: ShapeState(form=3, planes=[True] * 6)})
        r.draw(s, 160, 100, t_now=0.0)
        before = pixels(win)
        real = r.draw_posed              # (the graph's shape draws a pose)

        def once(*a, **k):
            r.draw_posed = real
            raise RuntimeError("one bad frame")

        r.draw_posed = once
        shape_of(s).ang = [a + 0.3 for a in shape_of(s).ang]
        with pytest.raises(RuntimeError):
            r.draw(s, 160, 100, t_now=1.0)
        assert ctx.fbo is win
        shape_of(s).ang = [a + 0.3 for a in shape_of(s).ang]
        r.draw(s, 160, 100, t_now=2.0)
        assert ctx.fbo is win
        assert np.abs(pixels(win) - before).mean() > 0.5, "the next frame must reach the window"
        win.release()
    elif case == "cadence":
        win = window(ctx)
        r = Renderer(ctx)
        with_echoes(r, frame_runs.section())
        s = _history_view()
        prev = None
        for k in range(3):
            shape_of(s).ang = [a + 0.3 for a in shape_of(s).ang]
            r.draw(s, 160, 100, t_now=float(k))
            assert ctx.fbo is win, f"frame {k} left framebuffer {ctx.fbo.glo} bound"
            assert ctx.viewport == (0, 0, 160, 100)
            px = pixels(win)
            if prev is not None:
                assert np.abs(px - prev).mean() > 0.5, f"frame {k}: the window did not change"
            prev = px
        win.release()
    else:
        r = Renderer(ctx)
        s = faces_view(nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]))})
        for w, h in ((320, 200), (640, 400), (320, 200)):
            f = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
            f.use()
            ctx.viewport = (0, 0, w, h)
            r.draw(s, w, h)
            assert r.scene_pass_of("scene").target.size == (w, h) and r.scene_pass_of("scene").target.tex.size == (w, h)
            assert ctx.fbo is f, "draw must leave the target bound"
            f.release()
        assert ctx.error == "GL_NO_ERROR"
