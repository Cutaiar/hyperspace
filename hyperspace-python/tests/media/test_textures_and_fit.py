"""Channel frames turned into textures only when read, and fitted into the
frame: the upload, the wrapped GPU frames, the fit modes, a still under
the scene, the channel on an output and the MEDIA page's previews.

The channels are the real `MediaState` over fake sources, opened by a fake
opener: no file is read and no decode runs. The GL half draws on a standalone
context and skips without one."""

from __future__ import annotations

import time

import frame_runs
import numpy as np
import pytest
from support.media_channels import EIGHT
from support.media_render import (
    RED,
    Still,
    _draw,
    _fbo,
    _media,
    _px,
    _renderer,
    _rgba,
    _shape,
    frame,
)

from hyperspace import graph as G
from hyperspace.media import channels
from hyperspace.media.frame import MediaFrame
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import SHAPE, CompositeState, ShapeState

BLUE = (0, 0, 255)

moderngl = pytest.importorskip("moderngl")


def _back(r, c: str = "a"):
    """`r` with channel `c` laid under the scene by a composite at the run's
    head (`frame_runs.section`'s `backdrop`); "" takes it away."""
    return frame(r, backdrop=c)


def _empty(**kw):
    """A view with nothing of the shape drawn."""
    from hyperspace.view import ViewState

    nodes = kw.pop("nodes", {})
    return ViewState(**kw, nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                                  **nodes})


class Playing(Still):
    """A clip playing: a new 1280x720 frame on every read."""

    def __init__(self):
        super().__init__(_rgba(1280, 720))
        self.n = 0

    def latest(self):
        self.reads += 1
        self.n += 1
        return MediaFrame(self.f.pixels, 1.0 + self.n / 60, self.n)

@pytest.mark.slow
def test_a_channel_nothing_reads_is_never_uploaded(ctx):
    """Channel b is playing but nothing reads it: never read, never
    uploaded — while channel a under the scene is, once a frame."""
    a, b = Still(_rgba(16, 9)), Still(_rgba(16, 9, BLUE))
    r = _renderer(ctx, _media(a=a, b=b))
    _draw(ctx, r, _empty(), frames=3)
    assert r._media_textures().uploads == 0 and a.reads == b.reads == 0
    _draw(ctx, _back(r), _empty(), frames=3)
    assert b.reads == 0 and a.reads == 3                 # read once a frame
    assert r._media_textures().uploads == 1               # the frame never moved

@pytest.mark.slow
def test_pixels_upload_only_when_the_frame_moves(ctx):
    from hyperspace.media_tex import MediaTextures

    mt = MediaTextures(ctx)
    f = MediaFrame(_rgba(8, 4), 1.0, 0)
    a = mt.texture("a", f)
    assert mt.texture("a", f) is a and mt.uploads == 1
    assert a.size == (8, 4) and mt.flipped("a")
    assert mt.texture("a", MediaFrame(_rgba(8, 4, BLUE), 1.5, 1)) is a and mt.uploads == 2
    bigger = mt.texture("a", MediaFrame(_rgba(16, 8), 2.0, 2))     # a new size: a new texture
    assert bigger.size == (16, 8) and mt.uploads == 3
    assert mt.texture("a", None) is None and mt.uploads == 3
    mt.release()
    assert mt.texture("a", MediaFrame(_rgba(16, 8), 2.0, 2)) is not None and mt.uploads == 4
    mt.release()

@pytest.mark.slow
def test_pixels_reach_the_texture_through_the_staging_buffer(ctx):
    """An uploaded frame is written into the texture from the slot's buffer
    (not from memory), the buffer kept while the size holds, made again when
    it changes, and every frame's pixels land whole."""
    from hyperspace.media_tex import MediaTextures

    mt = MediaTextures(ctx)
    tex = mt.texture("a", MediaFrame(_rgba(8, 4, (10, 20, 30)), 1.0, 0))
    buf = mt._slots["a"].buf
    assert buf is not None and buf.size == 8 * 4 * 4
    assert np.frombuffer(tex.read(), np.uint8)[:4].tolist() == [10, 20, 30, 255]
    tex = mt.texture("a", MediaFrame(_rgba(8, 4, (40, 50, 60)), 1.5, 1))
    assert mt._slots["a"].buf is buf
    assert np.frombuffer(tex.read(), np.uint8)[:4].tolist() == [40, 50, 60, 255]
    tex = mt.texture("a", MediaFrame(_rgba(16, 8, (70, 80, 90)), 2.0, 2))
    assert mt._slots["a"].buf is not buf and mt._slots["a"].buf.size == 16 * 8 * 4
    assert np.frombuffer(tex.read(), np.uint8)[:4].tolist() == [70, 80, 90, 255]
    mt.release()

@pytest.mark.slow
def test_a_gpu_frame_is_wrapped_never_uploaded(ctx):
    """A GPU frame (Syphon's) is the source's own texture, wrapped
    (`ctx.external_texture`), never copied; wrapping it again is free and
    releasing the wrapper leaves the source's texture alone."""
    from hyperspace.media_tex import MediaTextures

    mt = MediaTextures(ctx)
    own = ctx.texture((4, 2), 4, data=bytes([0, 255, 0, 255]) * 8)
    f = MediaFrame(None, 1.0, 1, texture=own.glo, tex_size=(4, 2))
    got = mt.texture("b", f)
    assert got.glo == own.glo and mt.uploads == 0 and not mt.flipped("b")
    assert mt.texture("b", MediaFrame(None, 1.1, 2, texture=own.glo, tex_size=(4, 2))) is got
    mt.release()
    assert np.frombuffer(own.read(), np.uint8)[:4].tolist() == [0, 255, 0, 255]

@pytest.mark.slow
def test_one_wrapper_per_distinct_texture_bounded(ctx):
    """A source that publishes from a pool of textures (the GRAPH canvas's
    tap) names a different texture every frame: the wrapper is made once
    per distinct (name, size), kept across frames and channels, so N
    frames cost no GL object after the first of each; the cache is bounded
    (`WRAPPERS`), the least recently read let go first."""
    from hyperspace import media_tex
    from hyperspace.media_tex import MediaTextures

    mt = MediaTextures(ctx)
    pool = [ctx.texture((4, 2), 4) for _ in range(3)]
    seen = {}
    for n in range(30):                                   # 30 grabs round three textures
        own = pool[n % 3]
        for c in "ab":                                    # two channels on the same source
            got = mt.texture(c, MediaFrame(None, float(n), n + 1, texture=own.glo, tex_size=(4, 2)))
            assert got.glo == own.glo
            assert seen.setdefault(own.glo, got) is got   # the one wrapper, both channels
    assert mt.wraps == 3 and len(seen) == 3
    # a texture of the same name at another size is another wrapper
    mt.texture("a", MediaFrame(None, 31.0, 31, texture=pool[0].glo, tex_size=(2, 1)))
    assert mt.wraps == 4
    # bounded: past WRAPPERS the oldest goes, and is made again when named
    more = [ctx.texture((4, 2), 4) for _ in range(media_tex.WRAPPERS)]
    for i, own in enumerate(more):
        mt.texture("a", MediaFrame(None, 40.0 + i, 40 + i, texture=own.glo, tex_size=(4, 2)))
    assert len(mt._wrappers) == media_tex.WRAPPERS
    assert (pool[0].glo, (4, 2)) not in mt._wrappers
    mt.release()
    assert mt._wrappers == {} and mt.wraps == 4 + media_tex.WRAPPERS
    for own in pool + more:
        own.read()                                        # the sources' textures still live
        own.release()

@pytest.mark.slow
def test_a_texture_remade_under_a_reused_name_gets_its_own_wrapper(ctx):
    """Sampler state (filter, no repeat) lives on the GL object, not the
    name: the tap frees and remakes textures (a resize), GL hands the
    name out again, and the new object has GL's defaults — REPEAT at the
    edges. The frame's `tex_gen` says it is a new object: with it unchanged
    the old wrapper serves (and the new object would wrap); bumped, a new
    wrapper is made and the params are set on the new object."""
    from OpenGL import GL

    from hyperspace.media_tex import MediaTextures

    def wrap_s(name: int) -> int:
        GL.glBindTexture(GL.GL_TEXTURE_2D, name)
        return int(GL.glGetTexParameteriv(GL.GL_TEXTURE_2D, GL.GL_TEXTURE_WRAP_S))

    mt = MediaTextures(ctx)
    first = ctx.texture((4, 2), 4)
    name = first.glo
    old = mt.texture("a", MediaFrame(None, 1.0, 1, texture=name, tex_size=(4, 2), tex_gen=1))
    assert mt.wraps == 1 and wrap_s(name) == GL.GL_CLAMP_TO_EDGE
    first.release()
    again = ctx.texture((4, 2), 4)            # GL gives the freed name out again (or skip)
    if again.glo != name:
        pytest.skip(f"GL did not reuse texture name {name} (got {again.glo})")
    assert wrap_s(name) == GL.GL_REPEAT       # a new object: GL's default, not the wrapper's
    # the same generation: the stale wrapper (what a frame of the
    # old texture would still name)
    assert mt.texture("a", MediaFrame(None, 2.0, 2, texture=name, tex_size=(4, 2), tex_gen=1)) is old
    assert mt.wraps == 1 and wrap_s(name) == GL.GL_REPEAT
    # the source bumped it: a wrapper of its own, the params set on this object
    new = mt.texture("b", MediaFrame(None, 3.0, 3, texture=name, tex_size=(4, 2), tex_gen=2))
    assert new is not old and mt.wraps == 2 and wrap_s(name) == GL.GL_CLAMP_TO_EDGE
    assert mt.texture("a", MediaFrame(None, 4.0, 4, texture=name, tex_size=(4, 2), tex_gen=2)) is new
    mt.release()
    again.release()

@pytest.mark.slow
def test_a_gpu_frame_through_the_fit_pass_is_asked_once_and_right_way_up(ctx):
    """A source with `gl_poll` (Syphon) is asked through it — once a frame,
    on the frame thread — and never through `latest`; its texture is in
    GL's row order (row 0 at the bottom), drawn as it is."""
    own = ctx.texture((8, 4), 4)
    rows = np.zeros((4, 8, 4), np.uint8)
    rows[..., 3] = 255
    rows[:2, :, 2] = 255                 # GL rows 0–1 (the bottom): blue
    rows[2:, :, 0] = 255                 # rows 2–3 (the top): red
    own.write(rows.tobytes())

    class OnGL(Still):
        def __init__(self):
            super().__init__(_rgba(2, 2))
            self.polls = 0

        def gl_poll(self):
            self.polls += 1
            return MediaFrame(None, 1.0, 1, texture=own.glo, tex_size=(8, 4))

    src = OnGL()
    m = _media(d=src)
    m.channels["d"].fit = 2
    r = _renderer(ctx, m, pairs=[("channel.d", "output.1.image")])
    (pic,) = _draw(ctx, r, _empty(), size=(32, 32), frames=3)
    assert src.polls == 3 and src.reads == 0 and r._media_textures().uploads == 0
    assert tuple(pic[0, 16, :3]) == RED and tuple(pic[31, 16, :3]) == BLUE

@pytest.mark.slow
def test_a_frozen_rectangle_frame_is_never_blitted_again(ctx):
    """A rectangle-frame channel frozen at rate 0 holds one frame
    (`MediaState.frame` returns `held`): the channel's own 2D copy is made
    only when the frame moves, so reading the held frame blits no more,
    however long the server keeps publishing."""
    from OpenGL import GL

    from hyperspace.media.frame import TEX_RECT
    from hyperspace.media_tex import MediaTextures

    name = int(GL.glGenTextures(1))
    GL.glBindTexture(TEX_RECT, name)
    GL.glTexImage2D(TEX_RECT, 0, GL.GL_RGBA8, 4, 2, 0, GL.GL_RGBA, GL.GL_UNSIGNED_BYTE,
                    bytes([0, 255, 0, 255]) * 8)

    class Rect(Still):
        kind = "syphon"

        def __init__(self):
            super().__init__(_rgba(2, 2))
            self.n = 0

        def latest(self):
            return None

        def gl_poll(self):
            self.n += 1
            return MediaFrame(None, 1.0 + self.n / 60, self.n, texture=name, tex_size=(4, 2),
                              tex_target=TEX_RECT)

    feed = Rect()
    m = _media(e=feed)
    mt = MediaTextures(ctx)
    try:
        live = mt.texture("e", m.frame("e"))
        assert live is not None and mt.blits == 1 and mt.error == ""
        m.channels["e"].rate = 0.0
        m.poll(1 / 60, 0.1)                           # the channel holds the frame it showed
        held = m.frame("e")
        copy = mt.texture("e", held)
        blits = mt.blits
        for k in range(5):
            m.poll(1 / 60, 0.2 + k / 60)              # the server keeps publishing
            assert m.frame("e") is held
            assert mt.texture("e", m.frame("e")) is copy
        assert mt.blits == blits and mt.uploads == 0 and feed.n == 2
    finally:
        mt.release()
        GL.glDeleteTextures([name])


@pytest.mark.live
@pytest.mark.skipif(not __import__("importlib").util.find_spec("syphon"),
                    reason="syphon-python is not installed")
def test_a_real_syphon_frame_samples_through_the_fit_pass(ctx, tmp_path):
    """Syphon's texture as the server publishes it, sampled by the fit
    pass: its colours land, the way up GL's (row 0 at the bottom). It is a rectangle (an IOSurface's), so it is
    blitted into the channel's own 2D texture on the GPU, never uploaded."""
    import gc

    import syphon
    from support.media_live import _gl_context
    from support.programs import syphon_kind

    from hyperspace.media.frame import TEX_RECT
    from hyperspace.media.source import READY

    made = _gl_context()
    if made is None:
        pytest.skip("no GL context")
    glfw, win, gctx = made
    w, h = 64, 32
    tex = gctx.texture((w, h), 4)
    fbo = gctx.framebuffer([tex])
    fbo.use()
    gctx.clear(1.0, 0.0, 0.0, 1.0, viewport=(0, h // 2, w, h // 2))   # the top: red
    gctx.clear(0.0, 0.0, 1.0, 1.0, viewport=(0, 0, w, h // 2))        # the bottom: blue
    gctx.finish()
    srv = syphon.SyphonOpenGLServer("hs-t6-fit")
    src = f = r = m = None
    kinds = syphon_kind(tmp_path)
    k = kinds.__enter__()
    try:
        src = None
        t0 = time.monotonic()
        while src is None and time.monotonic() - t0 < 15.0:
            srv.publish_frame_texture(tex.glo, size=(w, h))
            glfw.poll_events()
            k.poll(0.016, time.monotonic())
            src = next((s for sid, s in k.media_sources().items()
                        if sid.endswith("/hs-t6-fit")), None)
            time.sleep(0.016)
        assert src is not None, k.media_sources()
        src.open()
        f = None
        t0 = time.monotonic()
        while f is None and time.monotonic() - t0 < 3.0:
            srv.publish_frame_texture(tex.glo, size=(w, h))
            f = src.gl_poll()
            time.sleep(0.016)
        assert f is not None and src.status == READY
        assert f.tex_target == TEX_RECT                 # an IOSurface's: not 2D

        class Feed:
            kind, timed, duration, status = "syphon", False, 0.0, READY

            def open(self):
                pass

            def close(self):
                pass

            def want(self, t):
                pass

            def latest(self):
                return None

            def gl_poll(self):
                return src.gl_poll()

        m = _media(e=Feed())
        m.channels["e"].fit = 2
        r = _renderer(gctx, m, pairs=[("channel.e", "output.1.image")])
        out = gctx.framebuffer(color_attachments=[gctx.renderbuffer((32, 32), 4)])
        vs = [OutputDraw(Switches(), (32, 32), target=out)]
        errors = []
        for k_ in range(3):
            srv.publish_frame_texture(tex.glo, size=(w, h))
            _ = gctx.error             # (what Syphon's own calls left: not the frame's)
            r.draw_outputs(_empty(), 32, 32, 1.0, vs, t_now=2.0 + k_ / 60)
            errors.append(gctx.error)
        assert errors == ["GL_NO_ERROR"] * 3
        pic = _px(out)
        assert tuple(pic[2, 16, :3]) == RED and tuple(pic[29, 16, :3]) == BLUE
        mt = r._media_textures()
        assert mt.uploads == 0 and mt.blits >= 1 and mt.error == ""
        src.close()
        src.shut()
    finally:
        kinds.__exit__(None, None, None)
        srv.stop()
        # everything holding the window's GL — Syphon's client, server and
        # image, the renderer — freed while its context is still current:
        # freed later, their deletes would land in whatever context is
        # current then (the module's: GL_INVALID_VALUE in the next test)
        if r is not None:
            r._media_textures().release()
        src = f = r = m = srv = k = None
        gc.collect()
        gctx.release()
        glfw.destroy_window(win)
        # the window's context was current: the module's is again, for the
        # tests after this one, in any order
        ctx.__enter__()

def test_fit_scale_for_each_fit():
    """The fit pass's uv scale (frame uv → picture uv about the centre):
    cover crops (≤ 1), contain letterboxes (≥ 1), stretch is 1."""
    from hyperspace.media_tex import fit_scale

    assert fit_scale(0, (200, 100), (100, 100)) == pytest.approx((0.5, 1.0))   # cover
    assert fit_scale(1, (200, 100), (100, 100)) == pytest.approx((1.0, 2.0))   # contain
    assert fit_scale(2, (200, 100), (100, 100)) == (1.0, 1.0)                  # stretch
    assert fit_scale(1, (100, 100), (100, 100)) == pytest.approx((1.0, 1.0))
    assert fit_scale(7, (200, 100), (100, 100)) == pytest.approx((0.5, 1.0))   # unknown: cover

@pytest.mark.slow
def test_each_fit_draws_right_way_up(ctx):
    """A 2:1 still (red over blue) in a 1:1 frame: contain leaves the top
    rows black, cover does not (and crops the sides), stretch fills; the
    still is the right way up in each."""
    m = _media(c=Still(_rgba(64, 32, RED, BLUE)))
    r = _renderer(ctx, m, pairs=[("channel.c", "output.1.image")])
    got = {}
    for k, name in enumerate(channels.FITS):
        m.channels["c"].fit = k
        (got[name],) = _draw(ctx, r, _empty(), size=(64, 64))
    contain, cover, stretch = got["contain"], got["cover"], got["stretch"]
    assert (contain[:8, :, :3] == 0).all() and (contain[-8:, :, :3] == 0).all()
    assert tuple(contain[20, 32, :3]) == RED and tuple(contain[44, 32, :3]) == BLUE
    assert tuple(cover[0, 32, :3]) == RED and tuple(cover[63, 32, :3]) == BLUE
    assert tuple(stretch[0, 0, :3]) == RED and tuple(stretch[63, 63, :3]) == BLUE
    assert ((stretch[:, :, :3] == RED).all(-1) | (stretch[:, :, :3] == BLUE).all(-1)).mean() > 0.95

@pytest.mark.slow
def test_a_still_under_the_scene_shows_through_at_its_alpha(ctx):
    """A red still on channel a under the scene: with nothing of the shape
    drawn the frame is the still; with the shape, its faces are laid over
    it; at its composite's under alpha 0.5, half red over the black ground."""
    r = _back(_renderer(ctx, _media(a=Still(_rgba(16, 9)))))
    (pic,) = _draw(ctx, r, _empty())
    h, w = pic.shape[:2]
    assert tuple(pic[h // 2, w // 2, :3]) == RED and (pic[..., :3] == RED).all()
    assert r._graph.nodes["composite.1"] and "channel.a(composite.1)" in r._graph.timed
    (shaped,) = _draw(ctx, r, _shape())
    assert (shaped[..., :3] != RED).any(axis=-1).any()      # the faces over the red
    assert (shaped[..., :3] == RED).all(axis=-1).any()      # and the still between them
    (half,) = _draw(ctx, r, _empty(nodes={"composite.1": CompositeState(0.5)}))
    assert abs(half[h // 2, w // 2, 0] - 128) <= 1 and half[h // 2, w // 2, 1] == 0
    # off again (unwired): the graph without it, the frame black
    (none,) = _draw(ctx, _back(r, ""), _empty())
    assert "composite" not in r._graph.nodes and (none[..., :3] == 0).all()

@pytest.mark.slow
def test_a_still_under_the_scene_shows_through_an_effect_after_the_scene(ctx):
    """A red still under the scene with a second acid after the scene: the
    effect runs, and its picture still carries the red — bent, not
    covered by an opaque fold of the scene."""
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9))))
    st = r.fx.state
    st.set_node_counts({"acid": 2})
    st.values["acid.2"].update(on=True, mix=1.0, twist=1.5, bend=0.05)
    assert not r.fx.compile_all()
    # channel a under the scene, the second acid on the composite's picture
    r.wiring = G.read_graph(frame_runs.over(frame_runs.section("acid.2", backdrop="a"),
                                            nodes=[{"kind": "effect", "file": "acid",
                                                    "instance": 2}])).wiring()

    def red(pic):
        return ((pic[..., 0] > 200) & (pic[..., 1] < 60) & (pic[..., 2] < 60)).mean()

    (pic,) = _draw(ctx, r, _empty(), frames=2)
    assert "acid.2.slot.1" in r.stats["effects"]
    assert r._graph.nodes["acid.2.slot.1"].inputs["image"] is r._graph.nodes["composite.1"]
    assert red(pic) > 0.5, red(pic)
    (shaped,) = _draw(ctx, r, _shape(), frames=2)
    assert "acid.2.slot.1" in r.stats["effects"] and red(shaped) > 0.2, red(shaped)

@pytest.mark.slow
def test_a_composite_lays_the_scene_and_its_effect_over_the_media(ctx):
    """A red still into a composite's `under`, the scene into its `over`:
    with nothing of the shape drawn the frame is the still (the scene laid
    over is see-through, not an opaque black that covers it); with the
    shape, its faces cover the still only where they draw. The same through
    an effect at full mix (a trigger pulled): its pass keeps the scene's
    see-through ground, so the still is never blacked out."""
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9))))
    st = r.fx.state
    st.values["kaleido.1"].update(on=True, mix=1.0)
    assert not r.fx.compile_all()

    def red(pic):
        return ((pic[..., 0] > 200) & (pic[..., 1] < 60) & (pic[..., 2] < 60)).mean()

    def wire(*pairs, nodes=({"kind": "composite"},)):
        return G.read_graph({"frame": "wired", "nodes": list(nodes),
                             "wires": [{"from": a, "to": b} for a, b in pairs]}).wiring()

    r.wiring = wire(("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
                    ("scene", "composite.1.over"), ("composite.1", "output.all.image"))
    (pic,) = _draw(ctx, r, _empty())
    assert red(pic) == 1.0, red(pic)
    (shaped,) = _draw(ctx, r, _shape())
    assert 0.2 < red(shaped) < 1.0, red(shaped)              # the faces over the still
    r.wiring = wire(("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
                    ("scene", "kaleido.1.slot.1.image"), ("kaleido.1.slot.1", "composite.1.over"),
                    ("composite.1", "output.all.image"),
                    nodes=({"kind": "composite"}, {"kind": "effect", "file": "kaleido"}))
    (pic,) = _draw(ctx, r, _empty(), frames=2)
    assert "kaleido.1.slot.1" in r.stats["effects"] and red(pic) == 1.0, red(pic)
    (shaped,) = _draw(ctx, r, _shape(), frames=2)
    assert "kaleido.1.slot.1" in r.stats["effects"] and 0.2 < red(shaped) < 1.0, red(shaped)

@pytest.mark.slow
def test_a_half_transparent_scene_over_white_is_premultiplied_over(ctx):
    """Alpha is honest: the scene's
    translucent faces laid into a composite's `over` (so the scene clears
    to a zero ground) over a white still, on an opaque window.
    Cut-through is the see-through window's blend, not a ground's:
    on and off draw the same picture, and that picture is the premultiplied
    over of the scene drawn alone — `face + white × (1 − face.a)` — never
    brighter (a squared alpha would let too much white through)."""
    white = (255, 255, 255)
    r = _renderer(ctx, _media(a=Still(_rgba(16, 9, white))))
    assert r.bg_alpha == 1.0                                  # an opaque window
    r.wiring = G.read_graph({
        "frame": "wired", "nodes": [{"kind": "composite"}],
        "wires": [{"from": a, "to": b} for a, b in (
            ("shape.1", "scene.geometry"), ("channel.a", "composite.1.under"),
            ("scene", "composite.1.over"), ("composite.1", "output.all.image"))]}).wiring()
    pics, faces = {}, {}
    for cut in (False, True):
        r.cut_through = cut
        (pic,) = _draw(ctx, r, _shape(lines=False, points=False))
        pics[cut] = pic
        w, h = r.scene_pass_of("scene").target.tex.size
        faces[cut] = np.frombuffer(r.scene_pass_of("scene").target.tex.read(), np.uint8).reshape(h, w, 4)[::-1] \
            .astype(int)
    face = faces[False]                                       # the honest blend's scene
    a = face[..., 3]
    seen = (a > 8) & (a < 247)                                # where a face is part there
    assert seen.mean() > 0.05, seen.mean()
    # (a) the switch changes nothing on an opaque window, the scene included
    assert np.abs(faces[True] - face).max() <= 1
    assert np.abs(pics[True] - pics[False]).max() <= 1
    # (b) the composite is the premultiplied over of that scene on white:
    # everywhere a face is, and at the faces' centre (the frame's middle)
    want = np.clip(face[..., :3] + (255 - a)[..., None], 0, 255)
    cy, cx = face.shape[0] // 2, face.shape[1] // 2
    assert seen[cy, cx], a[cy, cx]
    for cut in (False, True):
        err = np.abs(pics[cut][..., :3] - want).max(axis=-1)
        assert err[seen].max() <= 3, (cut, err[seen].max())
        assert err[cy, cx] <= 3, (cut, err[cy, cx])
    assert ctx.error == "GL_NO_ERROR"

@pytest.mark.slow
def test_a_channel_wired_to_an_output_fills_it(ctx):
    """`media.c → output.1.image`: output 1 shows the channel, whatever the
    scene draws; output 2 keeps its switches."""
    m = _media(c=Still(_rgba(16, 9)))
    m.channels["c"].fit = 2                                  # stretch: fills
    r = _renderer(ctx, m, pairs=[("channel.c", "output.1.image")])
    size = (96, 64)
    vs = [OutputDraw(Switches(), size, target=_fbo(ctx, *size)),
          OutputDraw(Switches(), size, target=_fbo(ctx, *size))]
    one, two = _draw(ctx, r, _shape(), views=vs, frames=2)
    assert (one[..., :3] == RED).all()
    assert not (two[..., :3] == RED).all(axis=-1).any()     # the shape on black

@pytest.mark.slow
def test_the_media_page_previews_cost_two_small_uploads_a_frame(ctx):
    """With the MEDIA page open and eight clips playing
    that nothing on the outputs reads, at most `PREVIEWS_PER_FRAME` (2)
    previews are uploaded a frame, each at most `PREVIEW_W` wide — never
    the full frame — each channel at most `PREVIEW_HZ` a second, round
    robin so every one shows. A channel the frame reads (the one under the scene)
    keeps its own upload, and the page shows that texture."""
    from hyperspace.media_tex import PREVIEW_W
    from hyperspace.render import PREVIEW_HZ, PREVIEWS_PER_FRAME

    fakes = {c: Playing() for c in EIGHT}
    r = _renderer(ctx, _media(**fakes))
    mt = r._media_textures()
    seen: set[str] = set()
    per_frame = []
    t0 = time.monotonic()
    for _ in range(12):
        was = mt.uploads + mt.previews
        r.media_watch = set(EIGHT)
        _draw(ctx, r, _empty())
        per_frame.append(mt.uploads + mt.previews - was)
        seen |= {c for c in EIGHT if r.media_shown(c) is not None}
        time.sleep(0.02)
    took = time.monotonic() - t0
    assert max(per_frame) <= PREVIEWS_PER_FRAME and mt.uploads == 0, per_frame
    assert mt.preview_bytes_max <= PREVIEW_W * (PREVIEW_W * 720 // 1280 + 1) * 4
    assert seen == set(EIGHT)
    assert mt.previews <= len(EIGHT) * (took * PREVIEW_HZ + 1)
    tex, flipped = r.media_shown("a")
    assert tex.size[0] <= PREVIEW_W and flipped
    # channel a under the scene: read and uploaded in full as the frame
    # needs it, and that is what the page shows
    r.media_watch = set(EIGHT)
    _draw(ctx, _back(r), _empty())
    tex, _ = r.media_shown("a")
    assert tex.size == (1280, 720) and mt.uploads == 1
    mt.release()

def test_the_tables_other_parts_mirror_stay_equal():
    """graph.py may not import the media package (the render stack's rule),
    so it keeps the channel letters itself: the same alphabet, and the fit
    modes `media_tex` draws are the channels' in order."""
    from hyperspace import media_tex
    from hyperspace.media import frame

    assert G.MEDIA_CHANNELS == channels.CHANNELS
    assert media_tex.FITS == channels.FITS
    assert (media_tex.TEX_2D, media_tex.TEX_RECT) == (frame.TEX_2D, frame.TEX_RECT)
    assert MediaFrame(None, 0.0, 1, texture=3, tex_size=(2, 2)).tex_target == frame.TEX_2D
