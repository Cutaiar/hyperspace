"""A delay keeps its past frames as a stack, and Read and Trail read it: the
stack's depth, rate, budget and load, what a reader sees of it, and how the
outputs, the dim and the scene switches leave it. Drawn through the real
renderer: a Colour generator whose hue moves each frame, into a delay, read
back."""

from __future__ import annotations

import colorsys

import frame_runs
import numpy as np
import pytest
from support.faces_view import faces_view
from support.ghost import tracker
from support.graph_faces import _faces, _fbo, _px
from support.outputs import (
    ECHOES,
    VIEW,
    _src,
    history,
    rig,
    run,
    views,
    with_echoes,
    wviews,
)
from wiredframe import Shows, Thru

from hyperspace import graph as G
from hyperspace import outputs as O
from hyperspace.fx import FxState
from hyperspace.ghost import OneTracker
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, ShapeState, shape_of
from render._17 import hand_mask

moderngl = pytest.importorskip("moderngl")

# a hue a frame, at full saturation and value: red, yellow, green, cyan, blue …
HUES = [0.0, 1 / 6, 2 / 6, 3 / 6, 4 / 6, 5 / 6]


def wired(*pairs, nodes=("colour", "read")):
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": n} for n in nodes] + [{"kind": "delay"}],
            "wires": [{"from": a, "to": b} for a, b in pairs]}


READ = wired(("colour.1.slot.1", "delay.1.image"), ("delay.1", "read.1.slot.1.stack"), ("read.1.slot.1", "output.1.image"),
             ("delay.1", "output.2.image"))


def _spec(section):
    return G.read_graph(section, effects=set(FxState().specs))


def _rig(ctx, section, depth=4, frames=1, values=None):
    from hyperspace.render import Renderer
    from hyperspace.view import DelayState

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    spec = _spec(section)
    assert not spec.notes, spec.notes
    r.wiring = spec.wiring()
    r.fx.state.values["colour.1"].update({"on": True, "saturation": 1.0, "value": 1.0})
    for name, v in (values or {}).items():
        r.fx.state.values[name if "." in name else f"{name}.1"].update({"on": True, **v})
    s = _faces()
    s.nodes["delay.1"] = DelayState(depth=depth, frames=frames)
    return r, s


def _draw(ctx, r, s, hue, t):
    r.fx.state.values["colour.1"]["hue"] = hue
    vs = [OutputDraw(Switches(), (32, 24), target=_fbo(ctx, 32, 24)) for _ in range(2)]
    r.draw_outputs(s, 32, 24, 1.0, vs, t_now=t)
    assert ctx.error == "GL_NO_ERROR"
    return [_px(v.target)[12, 16, :3] for v in vs]


def _hue_rgb(h):
    return np.array([round(c * 255) for c in colorsys.hsv_to_rgb(h, 1.0, 1.0)])


@pytest.mark.slow
def test_read_shows_the_frame_at_frames_back_and_nothing_with_no_delay(ctx):
    for at in (0, 1, 2):
        r, s = _rig(ctx, READ, depth=4, values={"read": {"at": float(at), "mix": 1.0}})
        got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
        # frame k shows the frame drawn `at + 1` frames before it
        k = len(HUES) - 1
        np.testing.assert_allclose(got[k][0], _hue_rgb(HUES[k - 1 - at]), atol=2)

    # past what it keeps, it is the oldest
    r, s = _rig(ctx, READ, depth=2, values={"read": {"at": 9.0}})
    got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    np.testing.assert_allclose(got[-1][0], _hue_rgb(HUES[-3]), atol=2)

    # a reader with no delay wired shows nothing
    section = {"frame": "wired", "nodes": [{"kind": "effect", "file": "read"}],
               "wires": [{"from": "read.1.slot.1", "to": "output.1.image"}]}
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.wiring = _spec(section).wiring()
    r.fx.state.values["read.1"]["on"] = True
    v = OutputDraw(Switches(), (32, 24), target=_fbo(ctx, 32, 24))
    r.draw_outputs(_faces(), 32, 24, 1.0, [v], t_now=1.0)
    assert ctx.error == "GL_NO_ERROR"
    assert _px(v.target)[12, 16, :3].max() == 0


@pytest.mark.slow
def test_the_echoes_carry_on_with_the_scene_off_everywhere(ctx):
    """No output shows the scene: the scene pass, the history's write and
    the effects' clocks still run, so the history is the one a frame showing
    the scene would have, and switching the scene back on shows no gap."""
    S = O.Switches
    on = rig(ctx, echoes=True)
    off = rig(ctx, echoes=True)
    run(ctx, on, views(ctx, S()), frames=6)
    run(ctx, off, views(ctx, S(picture=False)), frames=6)
    assert off.stats["chain_runs"] == 0 and off.stats["ends"] == []
    (kept_on, held_on), (kept_off, held_off) = history(on), history(off)
    assert kept_off and kept_on == kept_off
    assert np.array_equal(held_on, held_off)
    assert on.fx.state.phase == off.fx.state.phase and off.fx.state.phase["warp.1"] > 0
    # the scene back on: the same frame as the renderer that never switched it off
    a = run(ctx, on, views(ctx, S()), frames=1, t0=3.0)[0]
    b = run(ctx, off, views(ctx, S()), frames=1, t0=3.0)[0]
    assert np.array_equal(a, b)


@pytest.mark.slow
def test_a_delay_is_turned_once_a_frame_whatever_the_switches(ctx):
    """However many outputs show what and whichever of them reads the
    echoes' delay, its stack gains one entry a frame."""
    S = O.Switches
    frames = 3
    for combo in ((S(),), (S(), Shows(hands=False), S(picture=False)),
                  (S(picture=False), Shows(picture=False, hands=False)), (S(), S()),
                  (S(), Thru(), Thru(picture=False)),
                  (Thru(picture=False),)):
        for effects in ((), ("warp.1",)):
            r = rig(ctx, effects=effects, echoes=True)
            vs = wviews(ctx, r, *combo)
            run(ctx, r, vs, frames=frames)
            # (the entries are the frames before the last one's write)
            assert len(history(r)[0]) == frames - 1, (combo, effects)
            run(ctx, r, vs, frames=1, t0=3.0)
            assert len(history(r)[0]) == frames, (combo, effects)


@pytest.mark.slow
def test_a_load_gives_back_a_stacks_room(ctx):
    """A load forgets what a stack holds and the room it took, so an old deep
    stack never counts against the next look's budget."""
    r, s = _rig(ctx, READ, depth=16, values={"read": {"at": 0.0}})
    for i, h in enumerate(HUES):
        _draw(ctx, r, s, h, t=1.0 + i / 60)
    st = r.delay_stack("delay.1")
    assert st.depth == 16
    r.reset_delays()
    s.nodes["delay.1"].depth = 2
    for i, h in enumerate(HUES):
        _draw(ctx, r, s, h, t=2.0 + i / 60)
    assert st.depth == 2


@pytest.mark.slow
def test_the_delays_own_picture_is_still_last_frames(ctx):
    r, s = _rig(ctx, READ, depth=4, values={"read": {"at": 2.0}})
    got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    np.testing.assert_allclose(got[-1][1], _hue_rgb(HUES[-2]), atol=2)


@pytest.mark.slow
def test_a_depth_driven_down_keeps_what_the_stack_holds(ctx):
    """Depth is modulatable: lowered, the stack is kept and a reader reads the
    newest Depth of it; raised past its room, it is made again, clean."""
    r, s = _rig(ctx, READ, depth=4, values={"read": {"at": 3.0}})
    for i, h in enumerate(HUES[:5]):
        _draw(ctx, r, s, h, t=1.0 + i / 60)
    st = r.delay_stack("delay.1")
    tex = st.tex
    s.nodes["delay.1"].depth = 2
    got = _draw(ctx, r, s, HUES[5], t=1.0 + 5 / 60)
    assert st.tex is tex and len(st.entries) == 4
    np.testing.assert_allclose(got[0], _hue_rgb(HUES[3]), atol=2)     # at 3 → its 2nd newest
    s.nodes["delay.1"].depth = 8
    _draw(ctx, r, s, HUES[0], t=1.0 + 6 / 60)
    assert st.tex is not tex and len(st.entries) == 1


@pytest.mark.slow
def test_a_depth_past_the_budget_keeps_what_fits_and_never_blanks(ctx, monkeypatch):
    """Past the budget the stack is not dropped whole: it keeps as many
    frames as fit, and says so on the delay."""
    from hyperspace import stack

    monkeypatch.setattr(stack, "BUDGET", stack.frame_bytes((32, 24)) * 3)   # room for 3
    r, s = _rig(ctx, READ, depth=8, values={"read": {"at": 0.0}})
    got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    st = r.delay_stack("delay.1")
    assert st.tex is not None and st.depth == 3
    np.testing.assert_allclose(got[-1][0], _hue_rgb(HUES[-2]), atol=2)   # still showing
    assert "keeps 3 of 8" in st.error


@pytest.mark.slow
def test_a_fraction_blends_the_two_frames_either_side_unless_nearest(ctx):
    for between, want in ((0, (_hue_rgb(HUES[-2]) + _hue_rgb(HUES[-3])) / 2),
                          (1, _hue_rgb(HUES[-3]))):
        r, s = _rig(ctx, READ, depth=4, values={"read": {"at": 0.5 + between * 0.25,
                                                         "between": between}})
        got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
        np.testing.assert_allclose(got[-1][0], want, atol=3)


def _hands():
    return tracker()


def _dim_renderer(ctx, *, hands=True):
    """A renderer with no effect on and the ghost hands over it; and its
    frame, for the echoes' tracer to be wired over."""
    from hyperspace.render import Renderer

    fx = FxState()
    fx.values["warp.1"]["on"] = False
    r = Renderer(ctx, fx=fx)
    r.wiring = frame_runs.of_fx(fx)
    r.bg_alpha = 1.0
    r.ghost_of("hands.1").state.on = hands
    r.hands_devices = OneTracker(_hands() if hands else None)
    main, faces = frame_runs.on(fx)
    return r, frame_runs.section(*main, faces=faces)


def _dim_frames(ctx, r, dim, frames=8, t0=2.0, spin=0.05):
    """RGBA (as ints) after `frames` frames at 30 fps with the master at `dim`."""
    from hyperspace.view import DelayState

    w, h = 480, 320
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)])
    r.dim = dim
    s = faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                         yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                         faces=True),
                                    "delay.1": DelayState(depth=ECHOES)})
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        fbo.use()
        ctx.viewport = (0, 0, w, h)
        r.draw(s, w, h, t_now=t0 + k / 30)
        assert ctx.fbo is fbo and ctx.viewport == (0, 0, w, h)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(h, w, 4)[::-1]
    fbo.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int)


@pytest.mark.slow
def test_the_history_never_holds_the_dim(ctx):
    """The history is captured before the dim: with echoes trailing a turning
    shape, the history is the same bytes dimmed or not, and the dimmed frame is
    the undimmed one times the factor. Wired to the scene with the hands'
    layer, it still never holds the dim."""
    def go(dim, hands_layer=False):
        r, sec = _dim_renderer(ctx, hands=hands_layer)
        with_echoes(r, sec, hands_too=hands_layer)
        out = _dim_frames(ctx, r, dim)
        kept, atlas = history(r)
        assert kept
        scene = np.frombuffer(r.scene_pass_of("scene").target.tex.read(), dtype=np.uint8).copy()
        return out, atlas.copy(), scene

    _, held, _ = go(1.0, True)
    _, held_d, _ = go(0.5, True)
    assert np.array_equal(held, held_d)
    full, atlas, scene = go(1.0)
    dimmed, atlas_d, scene_d = go(0.5)
    assert atlas.max() > 100
    assert np.array_equal(atlas_d, atlas) and np.array_equal(scene_d, scene)
    assert np.abs(dimmed[..., :3] - full[..., :3] * 0.5).max() <= 1
    # the echoes are in the picture: it differs from the same frames without
    r, _ = _dim_renderer(ctx, hands=False)
    still = _dim_frames(ctx, r, 1.0)
    assert np.abs(full - still).sum() > 1000


@pytest.mark.slow
def test_the_slit_scan_example_shows_two_moments_across_the_frame(ctx):
    """A Line field on Read's At (a time displace, no node of its own):
    the left and the right of the frame show different frames."""
    section = wired(("colour.1.slot.1", "delay.1.image"), ("delay.1", "read.1.slot.1.stack"),
                    ("read.1.slot.1", "output.1.image"), nodes=("colour", "read", "line"))
    section["wires"].append({"from": "line.1.slot.1", "to": "read.1.at", "depth": 3.0})
    r, s = _rig(ctx, section, depth=8, values={"read": {"at": 2.0}, "line": {}})
    for i, h in enumerate(HUES):
        r.fx.state.values["colour.1"]["hue"] = h
        v = OutputDraw(Switches(), (64, 24), target=_fbo(ctx, 64, 24))
        r.draw_outputs(s, 64, 24, 1.0, [v], t_now=1.0 + i / 60)
    px = _px(v.target)
    left, right = px[12, 2, :3], px[12, 61, :3]
    assert np.abs(left - right).max() > 60, (left, right)


@pytest.mark.slow
def test_the_stack_keeps_the_pictures_the_delay_takes_at_its_rate(ctx):
    # the delay's own rate: every second frame — the stack keeps
    # those, so one step back is two frames back
    r, s = _rig(ctx, READ, depth=4, frames=2, values={"read": {"at": 1.0}})
    got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    kept = [HUES[i] for i in range(0, len(HUES) - 1, 2)]       # 0, 2, 4 of 0 … 4
    np.testing.assert_allclose(got[-1][0], _hue_rgb(kept[-2]), atol=2)


@pytest.mark.slow
def test_trail_lays_the_kept_frames_by_age_and_over_shows_the_newest(ctx):
    section = wired(("colour.1.slot.1", "delay.1.image"), ("delay.1", "trail.1.slot.1.stack"),
                    ("trail.1.slot.1", "output.1.image"), nodes=("colour", "trail"))
    # added: one colour throughout, three frames of it, summed
    r, s = _rig(ctx, section, depth=3, values={"trail": {"level": 1.0, "fade": 10.0, "lay": 1}})
    for i in range(5):
        got = _draw(ctx, r, s, 0.0, t=1.0 + i / 60)
    # red three times at nearly full strength, added: clamped red
    assert got[0][0] == 255 and got[0][1] < 3 and got[0][2] < 3
    # over: every frame opaque, the newest (last frame's) covers the rest
    r, s = _rig(ctx, section, depth=3, values={"trail": {"level": 1.0, "fade": 10.0, "lay": 0}})
    got = [_draw(ctx, r, s, h, t=1.0 + i / 60) for i, h in enumerate(HUES)]
    np.testing.assert_allclose(got[-1][0], _hue_rgb(HUES[-2]), atol=3)


@pytest.mark.slow
def test_trail_over_takes_a_keyed_scenes_clear_black_as_clear(ctx):
    """Keyed black recorded into a stack stays see-through even in an opaque
    window, so Trail's over does not cover older copies with it."""
    section = wired(("colour.1.slot.1", "delay.1.image"), ("delay.1", "trail.1.slot.1.stack"),
                    ("trail.1.slot.1", "output.1.image"), nodes=("colour", "trail"))
    section["keys"] = ["colour.1.slot.1"]
    r, s = _rig(ctx, section, depth=3, values={"trail": {"level": 1.0, "fade": 10.0, "lay": 0}})
    from hyperspace.view import KeyState

    s.nodes["colour.1.slot.1.key"] = KeyState(level=0.5, soft=0.0)
    r.bg_alpha = 1.0
    seq = [0.0, 0.0, 0.0]                         # red, then black (value 0) on top
    for i, hue in enumerate(seq):
        r.fx.state.values["colour.1"]["value"] = 1.0 if i == 0 else 0.0
        got = _draw(ctx, r, s, hue, t=1.0 + i / 60)
    got = _draw(ctx, r, s, 0.0, t=1.0 + 3 / 60)
    assert got[0][0] > 200, got[0]                # the red copy shows through clear black


@pytest.mark.slow
def test_two_pipelines_show_the_same_echoes(ctx):
    """Echoes on, one output with the hands over and one with them through:
    both composite the history as it was before this frame's capture (the
    delay's write), so away from the hands the two scenes are the same
    picture."""
    S = O.Switches
    r = rig(ctx, effects=("warp.1",), echoes=True)
    over, through, alone = run(ctx, r, wviews(ctx, r, S(), Thru(), Thru(picture=False)),
                               frames=8)
    assert len(history(r)[0]) == 7          # (8 frames: the 7 before this one's write)
    far = ~hand_mask(ctx, _src()) & ~(alone[..., :3].max(axis=2) > 0)
    assert np.abs(through[far] - over[far]).mean() < 0.5
    bare = run(ctx, rig(ctx, effects=("warp.1",), echoes=True, hands=False), views(ctx, S()),
               frames=8)[0]
    assert np.array_equal(over[far], bare[far])
