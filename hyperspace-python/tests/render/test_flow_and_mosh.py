"""Flow and Mosh: the motion between frames as a field, and a picture dragged
along it.

Flow is held to pictures moved by a known number of pixels (its answer in frame
heights a frame, x with the aspect), its first frame, a still picture, Hold, a
second pass in one frame and Out speed. Mosh is held to its stack (nothing on
it: the source; a canvas on it: the canvas moved by the field), Refresh, the
Gate, Block and Refresh taking a field. The loop through a Delay is drawn by
the renderer from a wired frame.
"""

from __future__ import annotations

import itertools

import numpy as np
import pytest
from support.graph_faces import _faces, _fbo, _px

from hyperspace import flowhook
from hyperspace import graph as G
from hyperspace.fx import FxChain, FxState
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.render import Renderer

moderngl = pytest.importorskip("moderngl")

W, H = 320, 180


def textured(dx: float = 0.0, dy: float = 0.0, w: int = W, h: int = H) -> np.ndarray:
    """A smooth grey texture, RGBA8 rows bottom up as a texture holds them, its
    content moved `dx` px right and `dy` px up."""
    y, x = np.mgrid[0:h, 0:w].astype(np.float32)
    x, y = x - dx, y - dy
    v = (0.5 + 0.25 * np.sin(x * 0.11 + np.sin(y * 0.07) * 2) + 0.25 * np.cos(y * 0.13 + x * 0.03)
         + 0.15 * np.sin((x + y) * 0.21))
    img = np.zeros((h, w, 4), np.uint8)
    img[..., :3] = (np.clip(v, 0, 1)[..., None] * 255).astype(np.uint8)
    img[..., 3] = 255
    return img


class FlowRig:
    """One Flow instance on its own chain, fed a picture a frame."""

    def __init__(self, ctx, **values):
        self.ctx = ctx
        st = FxState()
        st.values["flow.1"].update(on=True, **values)
        self.chain = FxChain(ctx, st)
        self.out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4, dtype="f4")])

    def frame(self, picture: np.ndarray, tick: bool = True) -> np.ndarray:
        if tick:
            self.chain.tick()
        src = self.ctx.texture((W, H), 4, picture.tobytes())
        self.chain.run_one("flow.1", src, self.out, 0.0, opaque=1, res=(W, H))
        src.release()
        assert self.chain.errors == {} and self.ctx.error == "GL_NO_ERROR"
        return np.frombuffer(self.out.read(components=4, dtype="f4"), np.float32).reshape(H, W, 4).copy()

    def state(self) -> flowhook.State:
        return self.chain.flow.states["flow.1"]


def middle(f: np.ndarray) -> np.ndarray:
    """The field away from the edges, where a moved picture has no new content."""
    return f[40:140, 60:260]


def test_flow_finds_a_picture_moved_by_known_pixels(ctx):
    """3 px right and 2 px up a frame is (3, 2) / 180 frame heights, a vector field."""
    rig = FlowRig(ctx)
    for k in range(3):
        f = rig.frame(textured(3 * k, 2 * k))
    c = middle(f)
    assert np.all(c[..., 3] == 1.0)
    assert np.median(c[..., 0]) == pytest.approx(3 / H, rel=0.03)
    assert np.median(c[..., 1]) == pytest.approx(2 / H, rel=0.03)


def test_flow_catches_a_fast_motion_coarse_to_fine(ctx):
    """12 px a frame is past one level's reach and inside four levels'."""
    rig = FlowRig(ctx, levels=4)
    rig.frame(textured(0, 0))
    f = rig.frame(textured(12, 0))
    assert np.median(middle(f)[..., 0]) == pytest.approx(12 / H, rel=0.05)
    one = FlowRig(ctx, levels=1)
    one.frame(textured(0, 0))
    g = one.frame(textured(12, 0))
    assert abs(np.median(middle(g)[..., 0]) - 12 / H) > 0.2 * 12 / H


def test_flow_makes_no_motion_on_its_first_frame_or_after_a_missed_one(ctx):
    rig = FlowRig(ctx)
    assert np.all(rig.frame(textured(0, 0))[..., :2] == 0.0)
    assert rig.chain.said["flow.1"].endswith("no motion yet")
    rig.frame(textured(3, 0))
    rig.chain.tick()                       # a frame it did not run in
    f = rig.frame(textured(30, 0))
    assert np.all(f[..., :2] == 0.0)


def test_flow_of_a_still_picture_is_still(ctx):
    rig = FlowRig(ctx)
    for _ in range(3):
        f = rig.frame(textured(5, 5))
    assert np.abs(middle(f)[..., :2]).max() < 0.05 / H


def test_hold_keeps_the_motion_it_had_when_the_picture_stops(ctx):
    rig = FlowRig(ctx, hold=1.0)
    rig.frame(textured(0, 0))
    assert np.all(rig.frame(textured(4, 0))[..., 0] == 0.0)     # held at the first frame's 0
    rig.chain.state.values["flow.1"].update(hold=0.0)
    rig.frame(textured(8, 0))
    rig.chain.state.values["flow.1"].update(hold=1.0)
    for _ in range(3):
        f = rig.frame(textured(8, 0))                            # still now
    assert np.median(middle(f)[..., 0]) == pytest.approx(4 / H, rel=0.05)


def test_a_second_pass_in_one_frame_draws_the_answer_and_estimates_nothing(ctx):
    rig = FlowRig(ctx)
    rig.frame(textured(0, 0))
    first = rig.frame(textured(3, 0))
    n = rig.state().estimates
    again = rig.frame(textured(50, 0), tick=False)
    assert rig.state().estimates == n
    assert np.array_equal(first, again)
    f = rig.frame(textured(6, 0))
    assert np.median(middle(f)[..., 0]) == pytest.approx(3 / H, rel=0.03)


def test_out_speed_is_a_scalar_of_the_motion_and_gain_scales_it(ctx):
    rig = FlowRig(ctx, out=1, gain=-2.0)
    rig.frame(textured(0, 0))
    f = rig.frame(textured(3, 4))
    c = middle(f)
    assert np.all(c[..., 3] == 0.0)
    assert np.median(c[..., 0]) == pytest.approx(2 * 5 / H, rel=0.03)


def test_the_levels_halve_to_the_smallest_side_and_the_size_keeps_the_aspect():
    assert flowhook.working_size(192, (1920, 1080)) == (192, 108)
    assert flowhook.working_size(640, (320, 180)) == (320, 180)
    assert flowhook.level_sizes((192, 108), 6) == [(192, 108), (96, 54), (48, 27), (24, 13)]
    assert flowhook.level_sizes((192, 108), 0) == [(192, 108)]


# ---------------------------------------------------------------- Mosh

def stack_of(ctx, picture: np.ndarray) -> dict:
    """A stack holding one frame, as a delay's reader binds it."""
    arr = ctx.texture_array((W, H, 1), 4, picture.tobytes())
    return {"tex": arr, "layers": [0.0], "ages": [0.0], "size": (W, H)}


def motion_field(ctx, mx: np.ndarray | float, my: np.ndarray | float) -> moderngl.Texture:
    """A vector field of (mx, my) frame heights a frame."""
    f = np.zeros((H, W, 4), np.float32)
    f[..., 0], f[..., 1], f[..., 3] = mx, my, 1.0
    return ctx.texture((W, H), 4, f.tobytes(), dtype="f4")


def mosh(ctx, source: np.ndarray, *, canvas: np.ndarray | None = None, field=None,
         knobs=None, **values) -> np.ndarray:
    st = FxState()
    st.values["mosh.1"].update(on=True, mix=1.0, **values)
    chain = FxChain(ctx, st)
    src = ctx.texture((W, H), 4, source.tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    stack = stack_of(ctx, canvas) if canvas is not None else None
    chain.run_one("mosh.1", src, out, 0.0, opaque=1, field=field, stack=stack, knobs=knobs)
    assert chain.errors == {} and ctx.error == "GL_NO_ERROR"
    got = np.frombuffer(out.read(components=4), np.uint8).reshape(H, W, 4).copy()
    chain.release()
    return got


def flat(value: int) -> np.ndarray:
    img = np.full((H, W, 4), value, np.uint8)
    img[..., 3] = 255
    return img


def test_with_nothing_on_its_stack_mosh_is_its_source(ctx):
    src = textured(0, 0)
    assert np.array_equal(mosh(ctx, src, refresh=0.0, field=motion_field(ctx, 0.05, 0.0)), src)


def test_mosh_drags_its_canvas_by_the_motion_and_refresh_brings_the_source_back(ctx):
    """Block 4 moves by whole pixels: 6 px right is the canvas read 6 px left."""
    canvas, src = textured(0, 0), flat(0)
    f = motion_field(ctx, 6 / H, 0.0)
    got = mosh(ctx, src, canvas=canvas, field=f, refresh=0.0, block=4)
    assert np.array_equal(got[:, 6:, :3], canvas[:, :-6, :3])
    assert np.array_equal(mosh(ctx, src, canvas=canvas, field=f, refresh=1.0), src)
    half = mosh(ctx, src, canvas=canvas, field=motion_field(ctx, 0.0, 0.0), refresh=0.5, heal=1)
    assert np.abs(half[..., 0].astype(int) - canvas[..., 0] // 2).max() <= 1


def test_heal_cells_replaces_whole_squares_at_random_and_fade_blends_every_pixel(ctx):
    """Refresh 0.3 by cells: each 16 px square is all source or all canvas, about
    three in ten of them source, and another draw the next frame."""
    canvas, src = flat(200), flat(0)
    still = motion_field(ctx, 0.0, 0.0)
    got = mosh(ctx, src, canvas=canvas, field=still, refresh=0.3, block=16)
    cells = got[: H // 16 * 16, :, 0].reshape(H // 16, 16, W // 16, 16)
    assert np.all(cells.min(axis=(1, 3)) == cells.max(axis=(1, 3)))
    assert 0.15 < (cells[:, 0, :, 0] == 0).mean() < 0.45
    st = FxState()
    st.values["mosh.1"].update(on=True, mix=1.0, refresh=0.3, block=16)
    chain = FxChain(ctx, st)
    tex = ctx.texture((W, H), 4, src.tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
    frames = []
    for t in (0.0, 1 / 60):
        chain.run_one("mosh.1", tex, out, t, opaque=1, field=still, stack=stack_of(ctx, canvas))
        frames.append(np.frombuffer(out.read(components=4), np.uint8).copy())
    assert not np.array_equal(*frames)


def test_motion_and_turn_scale_and_turn_the_drag(ctx):
    canvas, src = textured(0, 0), flat(0)
    back = mosh(ctx, src, canvas=canvas, field=motion_field(ctx, 3 / H, 0.0), refresh=0.0,
                block=2, motion=-2.0)
    assert np.array_equal(back[:, :-6, :3], canvas[:, 6:, :3])
    up = mosh(ctx, src, canvas=canvas, field=motion_field(ctx, 5 / H, 0.0), refresh=0.0,
              block=2, turn=np.pi / 2)
    assert np.array_equal(up[5:, :, :3], canvas[:-5, :, :3])


def test_the_gate_moshes_where_it_moves_or_where_it_is_still(ctx):
    canvas, src = flat(200), flat(0)
    mx = np.zeros((H, W), np.float32)
    mx[:, W // 2:] = 0.02                  # the right half moves
    f = motion_field(ctx, mx, 0.0)
    moving = mosh(ctx, src, canvas=canvas, field=f, refresh=0.0, gate=1, threshold=0.004, soft=0.0)
    assert np.all(moving[:, : W // 2 - 4, 0] == 0) and np.all(moving[:, W // 2 + 4:, 0] == 200)
    still = mosh(ctx, src, canvas=canvas, field=f, refresh=0.0, gate=2, threshold=0.004, soft=0.0)
    assert np.all(still[:, : W // 2 - 4, 0] == 200) and np.all(still[:, W // 2 + 4:, 0] == 0)


def test_refresh_takes_a_field_so_a_mask_says_where_the_source_comes_back(ctx):
    canvas, src = flat(200), flat(0)
    m = np.zeros((H, W, 4), np.float32)
    m[: H // 2, :, 0] = 1.0                # the bottom half (rows bottom up) refreshes
    mask = ctx.texture((W, H), 4, m.tobytes(), dtype="f4")
    got = mosh(ctx, src, canvas=canvas, field=motion_field(ctx, 0.0, 0.0), refresh=0.0,
               knobs={"refresh": (mask, 1.0)})
    assert np.all(got[: H // 2, :, 0] == 0) and np.all(got[H // 2:, :, 0] == 200)


# ---------------------------------------------------------------- the loop

LOOP = {"frame": "wired",
        "nodes": [{"kind": "effect", "file": f} for f in ("wave", "flow", "mosh")] + [{"kind": "delay"}],
        "wires": [{"from": "shape.1", "to": "scene.geometry"},
                  {"from": "scene", "to": "wave.1.slot.1.image"},
                  {"from": "wave.1.slot.1", "to": "flow.1.slot.1.image"},
                  {"from": "wave.1.slot.1", "to": "mosh.1.slot.1.image"},
                  {"from": "flow.1.slot.1", "to": "mosh.1.slot.1.field"},
                  {"from": "delay.1", "to": "mosh.1.slot.1.stack"},
                  {"from": "mosh.1.slot.1", "to": "delay.1.image"},
                  {"from": "mosh.1.slot.1", "to": "output.1.image"},
                  {"from": "wave.1.slot.1", "to": "output.2.image"}]}


@pytest.mark.slow
def test_the_loop_through_a_delay_starts_clean_and_moshes_a_moving_picture(ctx):
    spec = G.read_graph(LOOP, effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.wiring = spec.wiring()
    r.fx.state.values["wave.1"].update(on=True, mix=1.0, amount=0.2)
    r.fx.state.values["flow.1"].update(on=True)
    r.fx.state.values["mosh.1"].update(on=True, refresh=0.0)
    vs = [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120)) for _ in range(2)]
    diffs = []
    for k in range(8):
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0 + k / 30)
        assert ctx.error == "GL_NO_ERROR" and not r.fx.errors
        a, b = (_px(v.target).astype(int) for v in vs)
        diffs.append(np.abs(a - b).mean())
    assert diffs[0] == 0.0
    assert all(later > earlier for earlier, later in itertools.pairwise(diffs[1:]))
