"""The scene pass: solid then see-through, depth, the cut-through blend and each
scene its own camera."""

from __future__ import annotations

import numpy as np
import pytest
from support.camera import _draw, _view
from support.faces_view import faces_view

from hyperspace import graph as G
from hyperspace.geometry import geom, shape_index
from hyperspace.overlay import Output
from hyperspace.view import (
    SHAPE,
    CameraState,
    CompositeState,
    InstancesState,
    Orbit,
    ShapeState,
    orbit_pose,
    shape_of,
)

moderngl = pytest.importorskip("moderngl")

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}


class Rig:
    """A renderer on an RGBA texture target of size (w, h), read back as arrays."""

    def __init__(self, ctx, w, h, bg_alpha=1.0):
        from hyperspace.render import Renderer

        self.ctx, self.w, self.h = ctx, w, h
        self.tex = ctx.texture((w, h), 4)
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        self.r = Renderer(ctx)
        self.r.bg_alpha = bg_alpha
        self.s = faces_view(nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]),
                                                       yaw=VIEW["yaw"], pitch=VIEW["pitch"])})

    def frame(self, t=0.0):
        self.fbo.use()
        self.ctx.viewport = (0, 0, self.w, self.h)
        self.r.draw(self.s, self.w, self.h, t_now=t)
        shape_of(self.s).ang[3] += 0.03

    def read(self):
        return np.frombuffer(self.fbo.read(components=4), dtype=np.uint8).reshape(
            self.h, self.w, 4).copy()

    def release(self):
        self.fbo.release()
        self.tex.release()


def _ink(img) -> int:
    return int(img[..., :3].sum())


@pytest.mark.slow
def test_an_opacity_at_zero_takes_its_layer_away_and_one_changes_nothing(ctx):
    from hyperspace.render import render_offscreen

    def frame(**kw):
        s = faces_view(nodes={SHAPE: ShapeState.at(**kw, form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                        yaw=0.4, pitch=0.25)})
        return render_offscreen(s, 320, 240, ctx=ctx, t_now=0.0)

    both = frame()
    assert (frame(lines_alpha=1.0, points_alpha=1.0) == both).all()
    lines_only = frame(points=False)
    points_only = frame(lines=False)
    assert (frame(points_alpha=0.0) == lines_only).all()
    assert (frame(lines_alpha=0.0) == points_only).all()
    half = frame(points=False, lines_alpha=0.5)
    assert 0 < int(half.sum()) < int(lines_only.sum())


@pytest.mark.slow
def test_opaque_faces_hide_the_edges_behind_them_and_translucent_ones_hide_none(ctx):
    from hyperspace.render import render_offscreen

    def frame(**kw):
        s = faces_view(nodes={SHAPE: ShapeState.at(**kw, form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                        yaw=0.4, pitch=0.25, points=False)})
        return render_offscreen(s, 320, 240, ctx=ctx, t_now=0.0).astype(int)

    ink = int((frame(faces=False).max(axis=2) > 8).sum())

    def edges_seen(k):
        fill = frame(faces=True, lines=False, faces_opacity=k)
        both = frame(faces=True, faces_opacity=k)
        return int((np.abs(both - fill).max(axis=2) > 8).sum())

    assert edges_seen(0.0) > 0.9 * ink
    assert 0 < edges_seen(1.0) < 0.75 * ink


@pytest.mark.slow
def test_opaque_faces_of_a_partial_weight_hide_no_edges(ctx):
    """Mysterium Cosmographicum's solids draw their faces at a weight of
    0.6: at opacity 1 they still let the edges behind them show."""
    from hyperspace import geometry
    from hyperspace.render import render_offscreen

    shape = next(i for i, s in enumerate(geometry.SHAPES)
                 if s.name.startswith("Mysterium"))

    def frame(**kw):
        s = faces_view(nodes={SHAPE: ShapeState.at(**kw, form=shape, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4, pitch=0.25, points=False, faces=True)})
        return render_offscreen(s, 320, 240, ctx=ctx, t_now=0.0).astype(int)

    def edges_seen(k):
        both, fill = frame(faces_opacity=k), frame(lines=False, faces_opacity=k)
        return int((np.abs(both - fill).max(axis=2) > 8).sum())

    assert edges_seen(1.0) > 0.9 * edges_seen(0.0)


@pytest.mark.slow
def test_faces_grow_brighter_as_their_opacity_rises(ctx):
    from hyperspace.render import render_offscreen

    def fill(k):
        s = faces_view(nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3],
                                                  yaw=0.4, pitch=0.25, points=False, lines=False,
                                                  faces=True, faces_opacity=k)})
        return render_offscreen(s, 320, 240, ctx=ctx, t_now=0.0).astype(int)

    faint, solid = fill(0.0), fill(1.0)
    covered = solid.max(axis=2) > 8
    assert solid[covered].mean() > 2 * faint[covered].mean()


@pytest.mark.slow
def test_opaque_faces_are_lit_by_how_squarely_they_face_the_eye(ctx):
    from hyperspace.render import FACING_FLOOR, render_offscreen

    s = faces_view(nodes={SHAPE: ShapeState.at(form=3, ang=[0.3, 0.7, 1.1, 0.5, 0.9, 1.3], yaw=0.4,
                                              pitch=0.25, points=False, lines=False, faces=True,
                                              faces_opacity=1.0)})
    grey = render_offscreen(s, 320, 240, ctx=ctx, t_now=0.0).astype(int)[..., 0]
    tones = grey[grey > 8]
    flat = 255 / 2.8                     # a plain face's shade, unlit
    assert tones.max() <= flat + 1
    assert tones.min() >= FACING_FLOOR * flat - 1
    assert tones.max() - tones.min() > 20


def test_the_eye_point_is_where_the_camera_stands():
    from hyperspace.geometry import eye_matrix
    from hyperspace.render import _eye_point

    assert _eye_point(eye_matrix(400, 300, orbit_pose(3.0))) == pytest.approx((0, 0, 3.0))
    yawed = orbit_pose(3.0, yaw=0.5, target=(1.0, 0.0, 0.0))
    assert _eye_point(eye_matrix(400, 300, yawed)) == pytest.approx(tuple(yawed.position[:3]))
    assert np.linalg.norm(yawed.position[:3] - (1.0, 0.0, 0.0)) == pytest.approx(3.0)


@pytest.mark.slow
@pytest.mark.parametrize("zoom", [0.5, 2.0])
def test_on_the_fitted_field_the_strokes_scale_with_the_copies(ctx, zoom):
    """Fit frames the copy (its scale is never under the framed size, as a
    zoom under 1 does not shrink a fitted field): the fitted copies are
    larger than the framed size, so in world space they draw heavier ink than the
    same frame in screen space, whatever the zoom."""
    world, _ = _draw(ctx, _view(lines=True, zoom=zoom, bright=1.6, fit=True))
    screen, _ = _draw(ctx, _view(lines=True, zoom=zoom, bright=1.6, fit=True,
                                 screen_strokes=True))
    assert _ink(world) > _ink(screen)


@pytest.mark.slow
def test_only_a_shapes_corners_are_dotted(ctx):
    # the snub icosidodecadodecahedron's V holds its 60 corners and then the
    # 60 points where its pentagrams' edges cross, which only its faces use
    # (geometry.geom's "corners"): a dot — one quad, six vertices — on each
    # corner and none on a crossing; a shape without them dots every row
    from hyperspace.render import Renderer

    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((300, 200))])
    fbo.use()
    ctx.viewport = (0, 0, 300, 200)
    r = Renderer(ctx)
    snub, cube = shape_index("Snub icosidodecadodecahedron"), shape_index("Cube")
    r.draw(faces_view(nodes={SHAPE: ShapeState.at(form=snub, **VIEW)}), 300, 200)
    assert geom(snub)["n"] == 120 and r._point_verts == 60 * 6
    r.draw(faces_view(nodes={SHAPE: ShapeState.at(form=cube, **VIEW)}), 300, 200)
    assert r._point_verts == geom(cube)["n"] * 6
    fbo.release()


@pytest.mark.slow
def test_the_shapes_depth_is_its_nearest_visible_surface(ctx):
    """With a depth attachment the colour is exactly the frame without one
    (the see-through shape is painter-sorted, never depth-tested against
    itself), and the depth holds the shape where its strokes are over the
    threshold; a faint shape writes none."""
    from hyperspace.render import DEPTH_ALPHA

    s = _view(form=3, lines=True, faces=True, bright=1.6)
    plain, _ = _draw(ctx, s)
    col, z = _draw(ctx, s, depth=True)
    assert np.array_equal(plain, col)
    lit = z < 1.0
    assert lit.any() and (col[lit][:, :3].max(axis=1) > 0).all()
    assert 0.5 < z[lit].min() < 1.0
    faint = _view(form=3, lines=True, faces=True, bright=0.05)
    _, z = _draw(ctx, faint, depth=True)
    assert (z == 1.0).all() and DEPTH_ALPHA > 0.05


@pytest.mark.slow
@pytest.mark.parametrize("lines,points", [(True, False), (False, True), (True, True)])
@pytest.mark.parametrize("zoom", [0.5, 2.0])
def test_world_strokes_scale_with_the_zoom_and_screen_strokes_do_not(ctx, lines, points, zoom):
    """At zoom 1 both stroke spaces draw the same bytes; off it the world-space
    strokes thicken (zoom 2) or thin (zoom 0.5) with the shape while the screen-space
    ones keep their pixel weight; on the fitted field (the zoom in the copy's
    scale) the screen-space frame is the zoom-1 frame."""
    for shape in (0, 3):
        for bright in ({}, {"bright": 1.6}):
            one = {"form": shape, "lines": lines, "points": points, "zoom": 1.0, **bright}
            w1, _ = _draw(ctx, _view(**one))
            s1, _ = _draw(ctx, _view(screen_strokes=True, **one))
            assert np.array_equal(w1, s1)
        kw = {"form": shape, "lines": lines, "points": points, "bright": 1.6}
        world, _ = _draw(ctx, _view(zoom=zoom, **kw))
        screen, _ = _draw(ctx, _view(zoom=zoom, screen_strokes=True, **kw))
        assert not np.array_equal(world, screen)
        if zoom > 1:
            assert _ink(world) > _ink(screen)
        else:
            assert _ink(world) < _ink(screen)
        fit1, _ = _draw(ctx, _view(zoom=1.0, screen_strokes=True, fit=True, **kw))
        fitz, _ = _draw(ctx, _view(zoom=zoom, screen_strokes=True, fit=True, **kw))
        assert np.array_equal(fit1, fitz)


def _section(c: str) -> dict:
    n = int(c.split(".")[1]) if "." in c else 1
    return {"frame": "wired", "nodes": [{"kind": "composite", "instance": n}], "wires": [
        {"from": "pattern.1", "to": "shape.1.faces"}, {"from": "shape.1", "to": "scene.geometry"},
        {"from": "scene", "to": f"{c}.over"}, {"from": "pattern.1", "to": f"{c}.under"},
        {"from": c, "to": "output.all.image"}]}


@pytest.mark.slow
@pytest.mark.parametrize("alpha", [1.0, 0.4, 0.0])
def test_a_second_composite_lays_its_under_as_the_first_at_its_own_alpha(alpha):
    from hyperspace.render import render_offscreen
    one = render_offscreen(faces_view(mode=1, nodes={SHAPE: ShapeState(faces=True),
                                                       "composite.1": CompositeState(alpha)}),
                           160, 100, wiring=G.read_graph(_section("composite.1")).wiring())
    two = render_offscreen(faces_view(mode=1, nodes={SHAPE: ShapeState(faces=True),
                                                       "composite.1": CompositeState(0.9),
                                                 "composite.2": CompositeState(alpha)}),
                           160, 100, wiring=G.read_graph(_section("composite.2")).wiring())
    assert np.array_equal(one, two)


@pytest.mark.slow
def test_cut_through_is_taken_only_on_a_see_through_window(ctx):
    """On an opaque ground — window and fullscreen — faces leave every pixel
    at alpha 255 whether cut-through is on (the default) or off, and the fills
    still draw. In overlay mode's see-through ground cut-through on lets the
    fills lower the window's alpha below the ground's; off, alpha composites
    over the ground and never drops below it."""
    rig = Rig(ctx, 256, 256, bg_alpha=Output(None, None).bg_alpha)   # window mode: 1
    shape_of(rig.s).faces, shape_of(rig.s).lines, shape_of(rig.s).points = True, True, False
    assert rig.r.cut_through
    for cut in (True, False):
        rig.r.cut_through = cut
        rig.frame()
        out = rig.read()
        assert (out[..., 3] == 255).all(), f"cut_through={cut} let the desktop through"
        assert out[..., :3].max() > 0, "the fills must still draw"
    rig.release()

    out_ = Output(None, None, allowed=True)   # [output] overlay = true
    out_.overlay, out_.bg = True, 0.6
    rig = Rig(ctx, 256, 256, bg_alpha=out_.bg_alpha)
    ground = round(0.6 * 255)
    shape_of(rig.s).faces, shape_of(rig.s).lines, shape_of(rig.s).points = True, False, False
    rig.r.cut_through = True
    rig.frame()
    assert rig.read()[..., 3].min() < ground - 2, "in overlay the fills must cut the alpha"
    rig.r.cut_through = False
    rig.frame()
    out = rig.read()
    assert out[..., 3].min() >= ground - 1
    assert out[..., :3].max() > 0
    rig.release()


def _two_scenes() -> dict:
    """One shape seen by two scenes, each into its own output."""
    return {"frame": "wired", "nodes": [{"kind": "scene", "instance": 2},
                                        {"kind": "camera", "instance": 2}], "wires": [
        {"from": "shape.1", "to": "scene.geometry"}, {"from": "shape.1", "to": "scene.2.geometry"},
        {"from": "camera.2", "to": "scene.2.camera"},
        {"from": "scene", "to": "output.1.image"}, {"from": "scene.2", "to": "output.2.image"}]}


def _camera(**orbit) -> CameraState:
    cam = CameraState(orbit=Orbit(**orbit))
    cam.aim()
    return cam


@pytest.mark.slow
def test_two_scenes_pose_a_shared_shape_once_a_camera_and_draw_it_through_each(ctx):
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import Renderer

    w, h = 240, 160
    r = Renderer(ctx)
    r.wiring = G.read_graph(_two_scenes()).wiring()
    poses = []
    real = r.pose_shape

    def counted(*a, **k):
        poses.append(1)
        return real(*a, **k)

    r.pose_shape = counted
    fbos = [ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4)]) for _ in range(2)]
    views = [OutputDraw(Switches(), (w, h), target=f) for f in fbos]

    def frame(cam2, k=0):
        s = faces_view(nodes={"camera.2": cam2, SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]), yaw=VIEW["yaw"], pitch=VIEW["pitch"], lines=True, points=True)})
        before = len(poses)
        r.draw_outputs(s, w, h, 1.0, views, t_now=2.0 + k / 60)
        # once a camera: the first scene's (the default) and camera.2, each its own sort
        assert len(poses) == before + 2 and r.stats["posed"] == 2
        assert ctx.error == "GL_NO_ERROR"
        return [np.frombuffer(f.read(components=4), dtype=np.uint8).copy() for f in fbos]

    try:
        first, second = frame(_camera(yaw=0.6, distance=6.0))
        a, b = r.scene_pass_of("scene"), r.scene_pass_of("scene.2")
        assert a is not b and a.target is not b.target and a.cover is not b.cover
        assert a.target.tex is not None and a.target.tex is not b.target.tex
        assert isinstance(b.camera, CameraState) and b.camera.orbit.yaw == 0.6
        assert first.max() > 0 and second.max() > 0
        assert not np.array_equal(first, second)    # each through its own camera
        again, _ = frame(_camera(yaw=0.6, distance=6.0), 1)
        assert np.array_equal(first, again)
        kept, moved = frame(_camera(yaw=-0.9, pitch=0.3, distance=4.0), 2)
        assert not np.array_equal(moved, second)
        assert np.array_equal(kept, first)          # the other scene's bytes are alone
    finally:
        for f in fbos:
            f.release()


def _two_faces(ctx, near_first: bool):
    """A tilted fading face (weight 0.5) in front of a face-on solid one,
    both over the middle of a 64² target, drawn opaque (`_solid_faces`) in
    the order given: the middle pixel's grey."""
    from hyperspace.geometry import eye_matrix
    from hyperspace.render import Renderer, _eye_point

    W = 64
    tex, dep = ctx.texture((W, W), 4), ctx.depth_texture((W, W))
    fbo = ctx.framebuffer(color_attachments=[tex], depth_attachment=dep)
    r = Renderer(ctx)
    p = r._face_prog
    vp = eye_matrix(W, W)
    s = faces_view(nodes={SHAPE: ShapeState(faces=True, faces_opacity=1.0)})
    r._camera_uniforms(p, (np.asarray(vp, "f4").T.tobytes(), np.eye(4, dtype="f4").tobytes()),
                       -1.0)
    r._face_uniforms(p, s, 0.0)
    p["u_mode"].value = 0
    p["u_bmp_on"].value = 0
    p["u_pic_on"].value = 0
    p["u_solid"].value = (1.0, 1.0)
    p["u_eye"].value = _eye_point(vp)

    def quad(z0, tilt, weight):
        c = [(-3, -3), (3, -3), (3, 3), (-3, -3), (3, 3), (-3, 3)]
        return [(x, y, z0 + tilt * y, 1.0, 0.5, 0.5, 0.05, 0.0, weight) for x, y in c]

    near, far = quad(0.5, 0.8, 0.5), quad(-0.5, 0.0, 1.0)
    verts = np.array(near + far if near_first else far + near, dtype="f4")
    r._fbuf.orphan(verts.nbytes)
    r._fbuf.write(verts.tobytes())
    r._rows_into_ibuf(np.array([[0.0, 0.0, 1.0, 1.0]], dtype="f4"))
    fbo.use()
    ctx.viewport = (0, 0, W, W)
    ctx.clear(0.0, 0.0, 0.0, 1.0)
    fbo.depth_mask = False
    ctx.enable(moderngl.DEPTH_TEST | moderngl.BLEND)
    blend = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
    try:
        r._solid_faces(fbo, True, p, blend,
                       lambda: r._fvao.render(moderngl.TRIANGLES, vertices=12, instances=1))
        img = np.frombuffer(fbo.read(components=4), np.uint8).reshape(W, W, 4)
        return int(img[W // 2, W // 2, 0])
    finally:
        ctx.disable(moderngl.DEPTH_TEST)
        for res in (fbo, tex, dep):
            res.release()


def test_an_opaque_fading_face_shows_over_a_solid_one_behind_it_in_either_order(ctx):
    solid = 255 / 2.8                    # the solid face: flat, face-on, unfaded
    near_first, far_first = _two_faces(ctx, True), _two_faces(ctx, False)
    assert near_first == pytest.approx(far_first, abs=1)
    assert near_first < solid - 3


def _strokes_and_dots(ctx, r, form: int, scale: float, count: int):
    """`count` copies of a wire shape at `scale`: its picture, its depth and
    how many draws it took."""
    sh = ShapeState.at(form=form, ang=list(VIEW["ang"]), yaw=VIEW["yaw"], pitch=VIEW["pitch"])
    sh.zoom, sh.lines, sh.points, sh.faces, sh.bright = scale, True, True, False, 4.0
    copies = InstancesState()
    copies.count, copies.fit = count, False
    tex, depth = ctx.texture((W, H), 4), ctx.depth_texture((W, H))
    fbo = ctx.framebuffer([tex], depth)
    fbo.use()
    fbo.clear()
    ctx.viewport = (0, 0, W, H)
    draws, real = [], moderngl.VertexArray.render

    def counted(vao, *a, **k):
        draws.append(k.get("vertices"))
        return real(vao, *a, **k)

    with pytest.MonkeyPatch.context() as m:
        m.setattr(moderngl.VertexArray, "render", counted)
        r.draw_shape(faces_view(nodes={SHAPE: sh}), W, H, 1.0, 0.0, copies=copies)
    got = np.frombuffer(tex.read(), "u1").copy(), np.frombuffer(depth.read(), "f4").copy()
    for res in (fbo, tex, depth):
        res.release()
    return *got, len(draws)


W, H = 240, 150
TESSERACT, BORROMEAN = 3, shape_index("Borromean rings")


@pytest.mark.parametrize("scale", [0.017, 0.05, 0.08, 0.11, 0.14, 0.2, 0.3, 0.5, 1.3])
def test_a_pass_that_cannot_show_is_left_out_and_the_frame_is_the_same(ctx, monkeypatch, scale):
    from hyperspace import render

    r = render.Renderer(ctx)
    picture, depth, draws = _strokes_and_dots(ctx, r, TESSERACT, scale, 40)
    assert _ink(picture.reshape(H, W, 4)) > 0
    # every pass drawn, whatever it can show
    monkeypatch.setattr(render, "_line_top", lambda *_a: 1.0)
    monkeypatch.setattr(render, "_point_top", lambda *_a: 1.0)
    whole_picture, whole_depth, whole_draws = _strokes_and_dots(ctx, r, TESSERACT, scale, 40)
    assert whole_draws == 4                     # strokes and dots, then their depth
    np.testing.assert_array_equal(picture, whole_picture)
    np.testing.assert_array_equal(depth, whole_depth)
    if scale == 0.017:                          # hair-thin strokes, dots under half a pixel
        assert draws == 1
    if scale == 1.3:
        assert draws == 4


def test_a_shape_of_more_quads_than_the_index_buffer_held_draws_them_all(ctx):
    from hyperspace import render

    r, grown = render.Renderer(ctx), render.Renderer(ctx)
    quads = 5000
    assert geom(BORROMEAN)["m"] * render._QUAD.nbytes > r._qbuf.size
    grown._qbuf.orphan(quads * render._QUAD.nbytes)
    grown._qbuf.write(render._quad_indices(quads).tobytes())
    first = _strokes_and_dots(ctx, r, BORROMEAN, 1.0, 1)
    held = _strokes_and_dots(ctx, grown, BORROMEAN, 1.0, 1)
    assert _ink(first[0].reshape(H, W, 4)) > 0
    np.testing.assert_array_equal(first[0], held[0])
    np.testing.assert_array_equal(first[1], held[1])
