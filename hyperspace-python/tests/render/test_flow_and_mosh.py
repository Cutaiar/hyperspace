"""Flow and Mosh: the motion between frames as a field, and a picture dragged
along it.

Flow is held to pictures moved by a known number of pixels (its answer in frame
heights per 1/60 s, x with the aspect, at any frame rate), its first frame, a
still picture, Hold, a second pass in one frame, Out speed, and one estimate
for every Flow on one picture. Mosh is held to its stack (nothing on it: the
source; a canvas on it: the canvas moved by the field), Refresh, the Gate,
Block, Heal's draw once a chain frame, Refresh taking a field, and the same
drag and refresh a second at 30 and 60 frames a second. The loop through a
Delay is drawn by the renderer from a wired frame.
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

    def frame(self, picture: np.ndarray, tick: bool = True, t: float = 0.0) -> np.ndarray:
        if tick:
            self.chain.tick()
        src = self.ctx.texture((W, H), 4, picture.tobytes())
        self.chain.run_one("flow.1", src, self.out, t, opaque=1, res=(W, H))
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


def test_detail_sets_how_faint_a_texture_still_gets_its_own_estimate(ctx):
    """A faint moving texture is followed with Detail at its lowest and left
    still with Detail at its highest."""
    def faint(k: int) -> np.ndarray:
        img = textured(3 * k, 0)
        img[..., :3] = (128 + (img[..., :3].astype(np.float32) - 128) * 0.15).astype(np.uint8)
        return img

    got = {}
    for detail in (1e-6, 1e-2):
        rig = FlowRig(ctx, detail=detail)
        rig.frame(faint(0))
        got[detail] = np.median(middle(rig.frame(faint(1)))[..., 0])
    assert got[1e-6] == pytest.approx(3 / H, rel=0.1)
    assert got[1e-2] == pytest.approx(0.0, abs=0.1 / H)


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


def test_flow_is_per_sixtieth_of_a_second_at_any_frame_rate(ctx):
    """2 px a sixtieth: 2 px a frame at 60 frames a second and 4 px a frame at
    30 are the same motion, 2 / 180 frame heights per 1/60 s."""
    for fps, step in ((60, 2), (30, 4)):
        rig = FlowRig(ctx)
        for k in range(3):
            f = rig.frame(textured(step * k, 0), t=k / fps)
        assert np.median(middle(f)[..., 0]) == pytest.approx(2 / H, rel=0.03), fps


def test_hold_keeps_a_share_per_sixtieth_of_a_second(ctx):
    """Hold 0.5 halves a stopped motion each 1/60 s: a quarter of it after two
    frames at 60 frames a second, and after one at 30."""
    for fps, still_frames in ((60, 2), (30, 1)):
        rig = FlowRig(ctx)
        step = 120 // fps
        for k in range(3):
            moving = rig.frame(textured(step * k, 0), t=k / fps)
        rig.chain.state.values["flow.1"].update(hold=0.5)
        for j in range(still_frames):
            f = rig.frame(textured(step * 2, 0), t=(3 + j) / fps)
        ratio = np.median(middle(f)[..., 0]) / np.median(middle(moving)[..., 0])
        assert ratio == pytest.approx(0.25, abs=0.02), fps


def test_the_frame_interval_is_the_time_since_the_last_chain_frame():
    from hyperspace.fx import FRAME_S, MAX_DT, frame_interval
    assert frame_interval(1.0, None) == FRAME_S
    assert frame_interval(1.0, 1.0) == FRAME_S
    assert frame_interval(1.0, 1.5) == FRAME_S
    assert frame_interval(1.0, 1.0 - 1 / 30) == pytest.approx(1 / 30)
    assert frame_interval(9.0, 1.0) == MAX_DT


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


def test_heal_cells_draws_once_a_chain_frame_whatever_the_time(ctx):
    """Two passes in one chain frame replace the same squares, even at times a
    sixtieth apart; the next chain frame draws new ones."""
    canvas, src = flat(200), flat(0)
    still = motion_field(ctx, 0.0, 0.0)
    st = FxState()
    st.values["mosh.1"].update(on=True, mix=1.0, refresh=0.3, block=16)
    chain = FxChain(ctx, st)
    tex = ctx.texture((W, H), 4, src.tobytes())
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])

    def drawn(t: float) -> np.ndarray:
        chain.run_one("mosh.1", tex, out, t, opaque=1, field=still, stack=stack_of(ctx, canvas))
        return np.frombuffer(out.read(components=4), np.uint8).copy()

    chain.tick()
    first, again = drawn(0.0), drawn(1 / 60)
    assert np.array_equal(first, again)
    chain.tick()
    assert not np.array_equal(first, drawn(1 / 60))


class MoshRig:
    """One Mosh on its own chain fed its own output back as its stack, a still
    source of 0 over a canvas, and a frame at each time given."""

    def __init__(self, ctx, canvas: np.ndarray, field, **values):
        self.ctx, self.field = ctx, field
        st = FxState()
        st.values["mosh.1"].update(on=True, mix=1.0, **values)
        self.chain = FxChain(ctx, st)
        self.src = ctx.texture((W, H), 4, flat(0).tobytes())
        self.out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4)])
        self.canvas = canvas

    def frame(self, t: float) -> np.ndarray:
        self.chain.tick()
        self.chain.run_one("mosh.1", self.src, self.out, t, opaque=1, field=self.field,
                           stack=stack_of(self.ctx, self.canvas))
        assert self.chain.errors == {} and self.ctx.error == "GL_NO_ERROR"
        self.canvas = np.frombuffer(self.out.read(components=4), np.uint8).reshape(H, W, 4).copy()
        return self.canvas


@pytest.mark.parametrize("values", [{"refresh": 0.0, "block": 4},
                                    {"refresh": 0.5, "heal": 1}], ids=["drag", "refresh"])
def test_mosh_drags_and_refreshes_alike_a_second_at_30_and_60_frames(ctx, values):
    """3 px per 1/60 s drags 6 px in two frames at 60 and in one at 30;
    Refresh 0.5 per 1/60 s leaves a quarter of the canvas either way."""
    field = motion_field(ctx, 3 / H if "block" in values else 0.0, 0.0)
    got = []
    for fps, n in ((60, 2), (30, 1)):
        rig = MoshRig(ctx, textured(0, 0), field, **values)
        rig.frame(0.0)
        rig.canvas = textured(0, 0)                 # the frame that sets the clock, undone
        for k in range(n):
            out = rig.frame((k + 1) / fps)
        got.append(out)
    if "block" in values:                           # (the left edge reads a mirror)
        assert np.array_equal(got[0][:, 6:, :3], textured(0, 0)[:, :-6, :3])
        assert np.array_equal(got[0][:, 6:], got[1][:, 6:])
    else:
        assert np.abs(got[0][..., 0].astype(int) - textured(0, 0)[..., 0] // 4).max() <= 2
        assert np.abs(got[0].astype(int) - got[1].astype(int)).max() <= 2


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


# ---------------------------------------------------------------- one estimate shared

def two_flows(second_reads: str) -> dict:
    """Two Waves over the scene, flow.1 reading the first and flow.2 `second_reads`,
    each Flow shown on an output."""
    return {"frame": "wired",
            "nodes": [{"kind": "effect", "file": f, "instance": n}
                      for f in ("wave", "flow") for n in (1, 2)],
            "wires": [{"from": "shape.1", "to": "scene.geometry"},
                      {"from": "scene", "to": "wave.1.slot.1.image"},
                      {"from": "scene", "to": "wave.2.slot.1.image"},
                      {"from": "wave.1.slot.1", "to": "flow.1.slot.1.image"},
                      {"from": second_reads, "to": "flow.2.slot.1.image"},
                      {"from": "flow.1.slot.1", "to": "output.1.image"},
                      {"from": "flow.2.slot.1", "to": "output.2.image"}]}


def estimates_a_frame(ctx, second_reads: str, **second) -> tuple[int, int]:
    """(pyramids made, answers matched) in each of the last frames of a few
    drawn with both Flows on, flow.2's knobs set to `second`."""
    spec = G.read_graph(two_flows(second_reads), effects=set(FxState().specs))
    assert not spec.notes, spec.notes
    st = FxState()
    st.set_node_counts({"wave": 2, "flow": 2})
    r = Renderer(ctx, fx=st)
    r.ghost_of("hands.1").state.on = False
    r.wiring = spec.wiring()
    vs = [OutputDraw(Switches(), (160, 120), target=_fbo(ctx, 160, 120)) for _ in range(2)]
    for name, amount in (("wave.1", 0.2), ("wave.2", 0.3)):
        r.fx.state.values[name].update(on=True, mix=1.0, amount=amount)
    r.fx.state.values["flow.1"].update(on=True)
    r.fx.state.values["flow.2"].update(on=True, **second)
    counts = []
    for k in range(1, 5):
        r.draw_outputs(_faces(), 160, 120, 1.0, vs, t_now=2.0 + k / 60)
        assert ctx.error == "GL_NO_ERROR" and not r.fx.errors
        counts.append((r.fx.flow.advances, r.fx.flow.matches))
    (a0, m0), (a1, m1) = counts[-2], counts[-1]
    return a1 - a0, m1 - m0


@pytest.mark.slow
def test_two_flows_on_one_picture_estimate_once_a_frame(ctx):
    assert estimates_a_frame(ctx, "wave.1.slot.1") == (1, 1)


@pytest.mark.slow
def test_two_flows_on_different_pictures_do_not_share(ctx):
    assert estimates_a_frame(ctx, "wave.2.slot.1") == (2, 2)


@pytest.mark.slow
def test_a_flow_with_another_size_has_its_own_estimate(ctx):
    assert estimates_a_frame(ctx, "wave.1.slot.1", size=96) == (2, 2)


@pytest.mark.slow
def test_a_flow_with_another_window_shares_the_pyramid_and_matches_its_own(ctx):
    assert estimates_a_frame(ctx, "wave.1.slot.1", window=3) == (1, 2)


@pytest.mark.slow
def test_spread_and_hold_stay_each_flows_own_on_a_shared_estimate(ctx):
    assert estimates_a_frame(ctx, "wave.1.slot.1", spread=0, hold=0.5, gain=-1.0) == (1, 1)


def test_passes_with_no_picture_named_estimate_each_their_own(ctx):
    """The chain's pool hands one texture to several pictures in a frame, so a
    pass the graph names no picture for shares with none, even on one texture."""
    st = FxState()
    st.set_node_counts({"flow": 2})
    for name in ("flow.1", "flow.2"):
        st.values[name].update(on=True)
    chain = FxChain(ctx, st)
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4, dtype="f4")])
    src = ctx.texture((W, H), 4, textured(0, 0).tobytes())
    for _ in range(2):
        chain.tick()
        before = chain.flow.advances if chain.flow else 0
        for name in ("flow.1", "flow.2"):
            chain.run_one(name, src, out, 0.0, opaque=1)
    assert chain.flow.advances - before == 2
    chain.tick()
    for name in ("flow.1", "flow.2"):
        chain.run_one(name, src, out, 0.0, opaque=1, source="wave.1.slot.1")
    assert len([k for k in chain.flow.pyramids if k[0] == "from"]) == 1


# ---------------------------------------------------------------- Swirl

def swirl(ctx, field: moderngl.Texture, frames=(0.0,), **values) -> np.ndarray:
    """Swirl's field out of `field`, after a pass at each time in `frames`."""
    st = FxState()
    st.values["swirl.1"].update(on=True, **values)
    chain = FxChain(ctx, st)
    out = ctx.framebuffer(color_attachments=[ctx.texture((W, H), 4, dtype="f4")])
    for t in frames:
        chain.tick()
        chain.run_one("swirl.1", field, out, t, opaque=0)
    assert chain.errors == {} and ctx.error == "GL_NO_ERROR"
    got = np.frombuffer(out.read(components=4, dtype="f4"), np.float32).reshape(H, W, 4).copy()
    chain.release()
    return got


def test_swirl_passes_the_field_through_untouched_with_every_knob_off(ctx):
    rng = np.random.default_rng(3)
    f = rng.normal(0.0, 0.01, (H, W, 4)).astype(np.float32)
    f[..., 3] = 1.0
    f[: H // 2, :, 3] = 0.0                # a scalar half: passed as it is too
    got = swirl(ctx, ctx.texture((W, H), 4, f.tobytes(), dtype="f4"))
    assert np.array_equal(got, f)


def test_swirl_curl_turns_every_vector(ctx):
    got = swirl(ctx, motion_field(ctx, 0.01, 0.0), curl=np.pi / 2)
    assert np.allclose(got[..., 0], 0.0, atol=1e-6) and np.allclose(got[..., 1], 0.01, atol=1e-6)
    assert np.all(got[..., 3] == 1.0)


def test_swirl_pushes_round_its_centre_and_fades_past_its_radius(ctx):
    """Anticlockwise about the middle: up on its right, down on its left, none
    far out."""
    got = swirl(ctx, motion_field(ctx, 0.0, 0.0), swirl=0.02, radius=0.1)
    mid_y = H // 2
    right, left = got[mid_y, W // 2 + 9], got[mid_y, W // 2 - 9]       # 0.05 frame heights out
    assert right[1] > 0.015 and left[1] < -0.015
    assert abs(right[0]) < 1e-3
    assert np.abs(got[mid_y, 5, :2]).max() < 1e-6                     # 0.86 out: nothing
    cw = swirl(ctx, motion_field(ctx, 0.0, 0.0), swirl=-0.02, radius=0.1, cx=0.5)
    assert cw[mid_y, W // 2 + W // 4 + 9, 1] < -0.015                 # about the moved centre


def test_swirl_noise_adds_a_wander_that_drifts_with_its_clock(ctx):
    still = motion_field(ctx, 0.0, 0.0)
    a = swirl(ctx, still, noise=0.02, drift=2.0)
    b = swirl(ctx, still, frames=(0.0, 0.5), noise=0.02, drift=2.0)
    assert 0.002 < np.abs(a[..., :2]).mean() < 0.02
    assert np.abs(a[..., :2]).max() <= 0.02 * 1.5
    assert not np.allclose(a, b)
    held = swirl(ctx, still, frames=(0.0, 0.5), noise=0.02, drift=0.0)
    assert np.array_equal(a, held)
