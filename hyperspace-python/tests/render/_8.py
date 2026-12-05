"""Helpers the face-pattern render tests share: a card for the faces, the
frozen pre-face-target face program, a renderer with effects and hands, frames
on a stand-in window."""

from __future__ import annotations

import numpy as np
from support.faces_view import COPIES, COPIES_FIELDS, copied, copies_of, faces_view
from support.ghost import tracker
from support.outputs import ECHOES, with_echoes

from hyperspace.view import SHAPE, ShapeState, ViewState, shape_of
from tools.migration.graphmigrate import wired_wiring

VIEW = {"ang": [0.3, 0.7, 1.1, 0.5, 0.9, 1.3], "yaw": 0.4, "pitch": 0.25}
FW, FH = 480, 320
DW, DH = 480, 320


def _echo_view(s: ViewState) -> ViewState:
    """`s` with a delay keeping `ECHOES` frames, one every frame: harmless
    where none is wired."""
    from hyperspace.view import DelayState

    s.nodes["delay.1"] = DelayState(depth=ECHOES)
    return s


class CardMedia:
    """The renderer's media channels for a test: `pixels` (H×W×4 uint8, top
    row first) on channel a, nothing on the others."""

    def __init__(self, pixels):
        from hyperspace.media.frame import MediaFrame

        self.f = MediaFrame(np.ascontiguousarray(pixels), 0.0, 0)

    def frame(self, c: str):
        return self.f if c == "a" else None


def _carded(r, card):
    """Renderer `r` with `card` (a `CardMedia`) as its channels."""
    r.media = card
    return r


def _hands():
    """Two synthetic hands."""
    return tracker()


def _rgba(ctx, fbo, w, h, samples=0):
    """Pixels of `fbo`; a multisampled one is resolved by blit first, the
    way the window's is at swap."""
    import numpy as np

    if samples:
        flat = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
        ctx.copy_framebuffer(flat, fbo)
        data = flat.read(components=4)
        flat.release()
    else:
        data = fbo.read(components=4)
    return np.frombuffer(data, dtype=np.uint8).reshape(h, w, 4).copy()


def _dim_renderer(ctx, *, effect=True, hands=True, bg_alpha=1.0, echoes=False):
    """A renderer with an effect on and the ghost hands over it."""
    from hyperspace.fx import FxState
    from hyperspace.render import Renderer
    from tools.migration.graphmigrate import wiring_of
    fx = FxState()
    fx.values["warp.1"]["on"] = effect
    r = Renderer(ctx, fx=fx)
    r.wiring = wired_wiring(wiring_of(fx))  # its run, as a load lands it
    r.bg_alpha = bg_alpha
    r.ghost_of("hands.1").state.on, r.ghost_of("hands.1").state.alpha = hands, 1.0
    r.hands_source = _hands() if hands else None
    if echoes:
        # a tracer from public parts
        from tools.migration.graphmigrate import specs_of, state_values, wiring_for
        with_echoes(r, wiring_for(state_values(fx), specs_of(fx), wired=False))
    return r


def _card(kind="quarters"):
    """A picture to recognise, on channel a (`CardMedia`): four pure
    quarters (red, green over blue, yellow) or four horizontal bands (red,
    green, blue, yellow from the top)."""
    n = 64
    img = np.zeros((n, n, 4), dtype=np.uint8)
    img[..., 3] = 255
    red, green, blue, yellow = (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 0)
    if kind == "quarters":
        img[: n // 2, : n // 2, :3], img[: n // 2, n // 2 :, :3] = red, green
        img[n // 2 :, : n // 2, :3], img[n // 2 :, n // 2 :, :3] = blue, yellow
    else:
        for k, c in enumerate((red, green, blue, yellow)):
            img[k * n // 4 : (k + 1) * n // 4, :, :3] = c
    return CardMedia(img)


def _hue(px):
    """Each pixel of an (…, 3+) int array as 'r', 'g', 'b', 'y', or '' for
    too dark or mixed to call."""
    r, g, b = px[..., 0], px[..., 1], px[..., 2]
    out = np.full(px.shape[:-1], "", dtype="<U1")
    lit = np.maximum(np.maximum(r, g), b) >= 16
    out[lit & (r > 3 * g) & (r > 3 * b)] = "r"
    out[lit & (g > 3 * r) & (g > 3 * b)] = "g"
    out[lit & (b > 3 * r) & (b > 3 * g)] = "b"
    out[lit & (r > 3 * b) & (g > 3 * b) & (np.abs(r - g) * 4 <= r)] = "y"
    return out


def _face_view(bitmap="", **kw) -> ViewState:
    """A tesseract's faces alone, big in the window: no lines, no points.
    `bitmap` (a card) puts channel a on the faces — the wire `media.a →
    pattern.1.media` `_wire` makes of this view's `media` (an old loadable patch's
    `view.media`): the renderer drawing it holds the card as its channels
    (`_carded`)."""
    s = faces_view(media_scale=1.0, nodes={SHAPE: ShapeState.at(form=3, ang=list(VIEW["ang"]),
                                                               yaw=VIEW["yaw"], pitch=VIEW["pitch"],
                                                               faces=True, lines=False,
                                                               points=False, bright=2.0, zoom=1.6)})
    s.media = 1 if bitmap else 0
    shape = shape_of(s)
    for k, v in kw.items():
        if k in COPIES_FIELDS:
            setattr(copies_of(s), k, v)
        else:
            setattr(shape if hasattr(shape, k) else s, k, v)
    return s

def _aimed(*names, **values):
    """An FxState with `names` on, for the faces: `_wire` wires them there,
    as a load of an old loadable patch aiming them at the faces (`target` 1) does —
    `aimed`, this file's own note of them (there is no target param)."""
    from hyperspace.fx import FxState

    fx = FxState()
    for n in names:
        fx.values[n if "." in n else f"{n}.1"].update(on=True, **values)
    fx.aimed = tuple(n if "." in n else f"{n}.1" for n in names)
    return fx


def _shown():
    """The picture as seeded, on the faces: a pass that changes nothing
    (Hue cycle at a mix of one in a million, its clock stopped)."""
    return _aimed("hueturn", mix=1e-6, speed=0.0)


def _wire(r, s):
    """`r`'s wiring as a load lands it for these values (`graphmigrate.wiring_for`): the effects `_aimed` for the faces that are
    on, by order, wired `pattern → … → shape.faces`; the view's channel
    (`_face_view`) wired into `pattern.1.media`; the others on in the run;
    an instancing node between the shape and the scene while the view has
    copies (`copied`)."""
    from tools.migration.graphmigrate import specs_of, state_values, wiring_for

    st = r.fx.state
    values = state_values(st)
    values.update({f"{n}.target": 1 for n in getattr(st, "aimed", ())})
    values["view.media"] = int(getattr(s, "media", 0) or 0)
    # a tracer where `r.echoes` asks (`support.outputs.with_echoes`)
    words = wiring_for(values, specs_of(st), wired=False)
    if getattr(r, "echoes", False):
        with_echoes(r, words)
    else:
        r.wiring = wired_wiring(words)
    if COPIES in s.nodes:
        r.wiring = copied(r.wiring)
    return r


def _fdraw(ctx, r, s, w=FW, h=FH, t=2.0, frames=1, spin=0.0, samples=0):
    """`frames` frames on a stand-in window; the last as (h, w, 4) ints,
    top row first. Every frame has to end on the window. The renderer is
    wired for its values first (`_wire`)."""
    _wire(r, s)
    win = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h), 4, samples=samples)])
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        win.use()
        ctx.viewport = (0, 0, w, h)
        r.draw(s, w, h, t_now=t + k / 30)
        assert ctx.fbo is win and ctx.viewport == (0, 0, w, h)
    out = _rgba(ctx, win, w, h, samples)[::-1].astype(int)
    win.release()
    assert ctx.error == "GL_NO_ERROR"
    return out


def _cover(ctx, r, w=FW, h=FH):
    """Where the scene's last pass drew a face: (h, w) bools, top row first.
    (`_draw_cover` binds again what was bound before — a live
    framebuffer here, `_fdraw`'s window being released.)"""
    bound = ctx.framebuffer(color_attachments=[ctx.renderbuffer((1, 1), 4)])
    bound.use()
    with r.scene_pass("scene"):
        tex = r._draw_cover(w, h)
    got = np.frombuffer(tex.read(), dtype=np.uint8).reshape(h, w)[::-1] > 0
    return got


def _count_pictures(r, calls: list) -> None:
    """Every faces' picture `r` makes from now on, appended to `calls`."""
    real = r._face_picture

    def spy(*a, **k):
        got = real(*a, **k)
        if got is not None:
            calls.append(got)
        return got

    r._face_picture = spy


def _unused(r) -> bool:
    """Nothing of the face target is allocated (no picture, no
    texture at FACE_PIC², no faces chain)."""
    return (r.face_pic.tex is None and r.face_pic.fbo is None and not hasattr(r, "face_fx")
            and not getattr(r, "_pools", {}) and r._pic is None)


OLD_FACE_FS_HEAD = """
#version 330
in vec2 v_uv;
in float v_alpha;
in float v_fid;
out vec4 f_color;
uniform float u_time;
uniform float u_ptime;
uniform float u_levels[8];
uniform int u_nlevels;
uniform float u_mod[%d];  // pattern.1.mod.* — the routed pattern inputs
uniform int u_mode;
uniform float u_mix;
uniform sampler2D u_bitmap;
uniform int u_bmp_on;
uniform float u_bmp_alpha;
uniform vec2 u_bmp_pos;      // path offset about the face centre, UV units
uniform vec2 u_bmp_scale;    // (w, h) in face-UV units, aspect preserved
"""

OLD_FACE_FS_TAIL = """
void main() {
    vec3 rgb = vec3(1.0);
    float shade = 1.0;
    if (u_mode != 0) {
        vec4 v = pattern(u_mode, v_uv, v_fid);
        v = clamp(v, 0.0, 1.0);
        shade = mix(1.0, 2.8 * v.a, u_mix);
        rgb = mix(vec3(1.0), v.rgb, u_mix);
    }
    if (u_bmp_on != 0) {
        vec2 q = (v_uv - 0.5 - u_bmp_pos) / u_bmp_scale + 0.5;
        if (q.x >= 0.0 && q.x <= 1.0 && q.y >= 0.0 && q.y <= 1.0) {
            vec4 b = texture(u_bitmap, vec2(q.x, 1.0 - q.y));
            float ba = b.a * u_bmp_alpha;
            rgb = mix(rgb, b.rgb, ba);
            shade = mix(shade, 2.8, ba);
        }
    }
    float a = v_alpha * shade;
    if (a <= 0.0) discard;
    f_color = vec4(rgb, a);
}
"""


class _FrozenProgram:
    """The frozen pre-face-target face program behind the renderer's `_face_prog`: a
    uniform it never had (u_pic_on …) is swallowed."""

    def __init__(self, prog):
        self.prog = prog

    def __getitem__(self, name):
        from types import SimpleNamespace

        return self.prog[name] if name in self.prog else SimpleNamespace(value=None)


def _freeze_faces(ctx, r):
    """Swap `r`'s face program for one built from the frozen source."""
    from hyperspace import glsl
    from hyperspace.render import FACE_ATTRS, FACE_FORMAT, FACE_VS, PATTERNS_GLSL
    from hyperspace.view import N_MOD

    prog = ctx.program(
        vertex_shader=FACE_VS,
        fragment_shader=(OLD_FACE_FS_HEAD % N_MOD + "#line 1 1\n" + glsl.common()
                         + "\n#line 1 2\n" + PATTERNS_GLSL.read_text() + OLD_FACE_FS_TAIL))
    r._face_prog = _FrozenProgram(prog)
    r._fvao = ctx.vertex_array(
        prog, [(r._fbuf, FACE_FORMAT, *FACE_ATTRS),
               (r._ibuf, "4f/i", "in_inst")])
    r._seed_prog = r._seed_vao = None
    return r


def _direct(ctx, r, s, fbo, w, h, t):
    """The scene pass alone into `fbo`."""
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    r.draw_shape(s, w, h, t_now=t)


def _on_faces(c: str):
    """The wiring with channel `c` on the faces (`media.<c> → pattern.1.media`)."""
    from hyperspace import graph as G

    return wired_wiring(G.Wiring(wires=(G.Wire(f"media.{c}", "pattern.1.media"),)))


def _dim_frames(ctx, r, dim, frames=4, t0=2.0, spin=0.0):
    """RGBA (as ints) after `frames` frames at 30 fps with the master at
    `dim` (None: left as the renderer has it)."""
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((DW, DH), 4)])
    if dim is not None:
        r.dim = dim
    s = _echo_view(faces_view(mode=2, nodes={SHAPE: ShapeState.at(form=10, ang=list(VIEW["ang"]),
                                                                    yaw=VIEW["yaw"],
                                                                    pitch=VIEW["pitch"],
                                                                    faces=True)}))
    for k in range(frames):
        shape_of(s).ang = [a + spin for a in shape_of(s).ang]
        fbo.use()
        ctx.viewport = (0, 0, DW, DH)
        r.draw(s, DW, DH, t_now=t0 + k / 30)
        assert ctx.fbo is fbo and ctx.viewport == (0, 0, DW, DH)   # ends on its target
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(DH, DW, 4)[::-1]
    fbo.release()
    assert ctx.error == "GL_NO_ERROR"
    return out.astype(int)
