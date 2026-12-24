"""Small copies of a shape's strokes, drawn from one drawing of them.

A field of a thousand copies a few pixels across asks for every stroke of the
shape in every copy, far more strokes than pixels. All the copies share one
pose, so here the strokes are drawn a few times into an atlas (a *stamp*: at
each of `LEVELS` sizes, as seen from each of `VIEWS` directions across the
picture) and each small copy is one quad showing the stamp nearest its
direction, between the two sizes nearest its own.

A stamp is the strokes as the scene pass draws a copy of that size: a stroke
under a pixel wide is a pixel wide with its width folded into its alpha
(`render.LINE_VS`). So a copy looks the same either way, but for the sampling.

Lengths are logical px throughout, as LINE_VS's; the atlas has `TEXELS` a px.
"""

from __future__ import annotations

from typing import Any, NamedTuple, cast

import moderngl
import numpy as np

from . import gpu

LEVELS = (2.0, 4.0, 8.0, 16.0)      # the stamps' radii
LARGEST = LEVELS[-1]                # a copy of a larger radius is drawn in full
VIEWS = (8, 6)                      # directions across and up the picture
TEXELS = 2                          # below 2 the sampling softens a stroke
PAD = 4.0                           # round a stamp: the quad's margin at half a level's size
MARGIN = 1.5                        # round a copy's radius: half a stroke and its smoothing
SAMPLES = 4
# strokes (copies × the shape's) under which drawing them all is cheap, and
# how many times fewer the stamps must take to be worth their passes
STROKES_MIN = 200_000
GAIN_MIN = 3

_CELL = [int(2 * (r + PAD)) * TEXELS for r in LEVELS]
_ROW = [VIEWS[1] * sum(_CELL[:i]) for i in range(len(LEVELS))]    # each level's first row
SIZE = (VIEWS[0] * max(_CELL), VIEWS[1] * sum(_CELL))

STAMP_VS = """
#version 330
in vec3 in_a;          // render.LINE_FORMAT
in vec3 in_b;
in vec2 in_corner;
in float in_width;
in float in_alpha;
in vec3 in_rgb;
in vec2 in_at;         // the cell's centre, texels
in vec2 in_toward;     // its direction: the tangents across and up from the camera's axis
in float in_scale;     // texels a world unit
in float in_wide;      // the copy scale its strokes are drawn for
uniform mat3 u_turn;   // the shape's frame to the camera's: right, up, toward the eye
uniform vec2 u_atlas;
uniform float u_texels;
out float v_alpha;
out vec3 v_rgb;
vec2 seen(vec3 p) {
    vec3 q = u_turn * p;
    return (q.xy + in_toward * q.z) * in_scale;
}
void main() {
    vec2 a = seen(in_a), b = seen(in_b);
    float wk = in_width * in_wide;
    v_alpha = in_alpha * min(wk, 1.0);
    v_rgb = in_rgb;
    vec2 d = b - a;
    vec2 n = vec2(-d.y, d.x) / max(length(d), 1e-6) * (0.5 * max(wk, 1.0) * u_texels * in_corner.y);
    gl_Position = vec4((in_at + mix(a, b, in_corner.x) + n) / (0.5 * u_atlas) - 1.0, 0.0, 1.0);
}
"""

COPY_VS = """
#version 330
in vec2 in_centre;     // the copy's, in the shape's frame
in float in_radius;
in vec2 in_mix;        // how far to the larger stamp; alpha
in vec4 in_cells;      // the centres of its smaller and larger stamps, texels
in vec2 in_radii;      // … and their radii, texels
uniform mat4 u_vp;
uniform mat4 u_model;
uniform vec2 u_size;
uniform vec2 u_atlas;
uniform vec2 u_margin; // MARGIN, and the smallest stamp's radius
out vec2 v_small;
out vec2 v_large;
flat out vec2 v_mix;
void main() {
    vec2 q = vec2(gl_VertexID & 1, gl_VertexID >> 1) * 2.0 - 1.0;
    // a copy smaller than the smallest stamp shows it shrunk, its margin too
    float reach = in_radius + u_margin.x * min(in_radius / u_margin.y, 1.0);
    vec4 c = u_vp * (u_model * vec4(in_centre, 0.0, 1.0));
    // DEBT: stamp-depth-at-copy-centre
    gl_Position = vec4(c.xy + q * reach / (0.5 * u_size) * c.w, c.zw);
    q *= reach / in_radius;
    v_small = (in_cells.xy + q * in_radii.x) / u_atlas;
    v_large = (in_cells.zw + q * in_radii.y) / u_atlas;
    v_mix = in_mix;
}
"""

COPY_FS = """
#version 330
uniform sampler2D u_stamps;
in vec2 v_small;
in vec2 v_large;
flat in vec2 v_mix;
out vec4 f_color;      // premultiplied
void main() { f_color = mix(texture(u_stamps, v_small), texture(u_stamps, v_large), v_mix.x) * v_mix.y; }
"""

LINE_ATTRS = ("in_a", "in_b", "in_corner", "in_width", "in_alpha", "in_rgb")


class Plan(NamedTuple):
    """What a frame's stamps are (`plan`)."""

    small: np.ndarray       # (n,) bool: the copies shown by a stamp
    turn: np.ndarray        # (3, 3): `u_turn`
    cells: np.ndarray       # (cells, 6) float32: at, toward, scale, wide
    copies: np.ndarray      # (small, 11) float32: COPY_VS's attributes


def plan(points: np.ndarray, inst: np.ndarray, vp: np.ndarray, model: np.ndarray, h: float,
         strokes: int) -> Plan | None:
    """The stamps for the copies `inst` (render's rows: centre xy, scale,
    alpha) of a shape of `strokes` strokes about `points`, placed by `model`
    and seen by `vp` in a picture `h` tall; None when they would save too
    little. World-space strokes only: a stroke's width is taken to grow with
    its copy's scale."""
    if len(inst) * strokes < STROKES_MIN:
        return None
    vp, model = np.asarray(vp, dtype=np.float64), np.asarray(model, dtype=np.float64)
    fx, fy = float(np.linalg.norm(vp[0, :3])), float(np.linalg.norm(vp[1, :3]))
    turn = np.stack([vp[0, :3] / fx, vp[1, :3] / fy, -vp[3, :3]]) @ model[:3, :3]
    reach = float(np.linalg.norm(np.asarray(points)[:, :3] @ turn.T, axis=1).max())
    seen = np.c_[inst[:, :2], np.zeros(len(inst)), np.ones(len(inst))] @ (vp @ model).T
    away, scale = seen[:, 3], inst[:, 2].astype(np.float64)
    ahead = (away > 0) & (scale > 0)
    away = np.where(ahead, away, 1.0)
    # the stamp each copy would show, by where it stands in the picture, and how
    # much farther than `reach` the strokes land seen from that direction: they
    # shift by it times their depth, so at most by its slant
    view = [np.clip(((seen[:, k] / away + 1) / 2 * VIEWS[k]).astype(int), 0, VIEWS[k] - 1) for k in (0, 1)]

    def toward(gx, gy) -> np.ndarray:
        return np.c_[((gx + 0.5) / VIEWS[0] * 2 - 1) / fx, ((gy + 0.5) / VIEWS[1] * 2 - 1) / fy]

    def slant(gx, gy) -> np.ndarray:
        return np.sqrt(1.0 + (toward(gx, gy) ** 2).sum(axis=1))

    radius = np.where(ahead, reach * slant(*view) * scale * fy * h / 2 / away, np.inf)
    small = (radius <= LARGEST) & (radius > 0)
    if int(small.sum()) * strokes < STROKES_MIN:
        return None
    r, scale, view = radius[small], scale[small], [k[small] for k in view]

    step = np.clip(np.log2(r / LEVELS[0]), 0.0, len(LEVELS) - 1)
    low = np.minimum(step.astype(int), len(LEVELS) - 2)
    grid = np.zeros((len(LEVELS), VIEWS[1], VIEWS[0]), dtype=bool)
    grid[low, view[1], view[0]] = grid[low + 1, view[1], view[0]] = True
    level, up, across = np.nonzero(grid)
    if len(level) * GAIN_MIN * strokes > len(r) * strokes:
        return None

    size, first, radii = np.array(_CELL, float), np.array(_ROW, float), np.array(LEVELS)

    def centre(lv, gx, gy) -> np.ndarray:
        return np.c_[(gx + 0.5) * size[lv], first[lv] + (gy + 0.5) * size[lv]]

    # a stroke's width goes by its copy's scale and its length by its radius
    # on screen, which part as copies stand nearer and farther: each stamp is
    # drawn for the widest, and a copy takes its own share of that
    wide = scale / r
    widest = float(wide.max())
    cells = np.c_[centre(level, across, up),
                  toward(across, up), radii[level] * TEXELS / (reach * slant(across, up)), radii[level] * widest]
    copies = np.c_[inst[small, :2], r, step - low, inst[small, 3] * wide / widest,
                   centre(low, *view), centre(low + 1, *view),
                   radii[low] * TEXELS, radii[low + 1] * TEXELS]
    return Plan(small, turn, cells.astype(np.float32), copies.astype(np.float32))


class CopyStamps:
    """The atlas, its programs and its row buffers (`Renderer._stamps`, made
    on first use). `lines` and `quads` are the renderer's stroke vertices and
    their indices, `line_fs` its stroke shader."""

    def __init__(self, ctx: moderngl.Context, lines: moderngl.Buffer, quads: moderngl.Buffer,
                 line_format: str, line_fs: str):
        self.ctx = ctx
        self.stamp = ctx.program(vertex_shader=STAMP_VS, fragment_shader=line_fs)
        self.copy = ctx.program(vertex_shader=COPY_VS, fragment_shader=COPY_FS)
        self.cells = ctx.buffer(reserve=24 * len(LEVELS) * VIEWS[0] * VIEWS[1], dynamic=True)
        self.rows = ctx.buffer(reserve=44 * 2048, dynamic=True)
        self.stamp_vao = ctx.vertex_array(
            self.stamp, [(lines, line_format, *LINE_ATTRS),
                         (self.cells, "2f 2f 1f 1f/i", "in_at", "in_toward", "in_scale", "in_wide")],
            index_buffer=quads, index_element_size=4)
        self.copy_vao = ctx.vertex_array(
            self.copy, [(self.rows, "2f 1f 2f 4f 2f/i", "in_centre", "in_radius", "in_mix", "in_cells", "in_radii")])
        self.colour = ctx.renderbuffer(SIZE, 4, samples=min(SAMPLES, ctx.max_samples), dtype="f2")
        self.draw_fbo = ctx.framebuffer(color_attachments=[self.colour])
        self.tex = ctx.texture(SIZE, 4, dtype="f2")
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        for prog, name, value in ((self.stamp, "u_atlas", SIZE), (self.stamp, "u_texels", float(TEXELS)),
                                  (self.stamp, "u_depth_alpha", -1.0), (self.copy, "u_atlas", SIZE),
                                  (self.copy, "u_margin", (MARGIN, LEVELS[0])), (self.copy, "u_stamps", 0)):
            cast(moderngl.Uniform, prog[name]).value = value

    def release(self) -> None:
        for res in (self.stamp_vao, self.copy_vao, self.stamp, self.copy, self.cells, self.rows,
                    self.draw_fbo, self.colour, self.fbo, self.tex):
            res.release()

    def draw(self, p: Plan, indices: int, mats: tuple, size: tuple[float, float], blend: tuple) -> None:
        """Plan `p`'s stamps, then its copies into the framebuffer that was
        bound, `size` logical px, through `mats` (the eye and the model, as
        the scene pass's programs take them). `indices` of the shape's strokes
        are drawn. The blend is left at `blend`."""
        ctx = cast(Any, self.ctx)
        into = ctx.fbo
        for buf, rows in ((self.cells, p.cells), (self.rows, p.copies)):
            gpu.refill(buf, rows)
        cast(moderngl.Uniform, self.stamp["u_turn"]).write(p.turn.T.astype("f4").tobytes())
        for name, mat in zip(("u_vp", "u_model"), mats, strict=True):
            cast(moderngl.Uniform, self.copy[name]).write(mat)
        cast(moderngl.Uniform, self.copy["u_size"]).value = size
        try:
            self.draw_fbo.use()
            self.draw_fbo.clear()
            ctx.blend_func = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA,
                              moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
            self.stamp_vao.render(moderngl.TRIANGLES, vertices=indices, instances=len(p.cells))
            ctx.copy_framebuffer(self.fbo, self.draw_fbo)
            into.use()
            self.tex.use(location=0)
            ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
            self.copy_vao.render(moderngl.TRIANGLE_STRIP, vertices=4, instances=len(p.copies))
        finally:
            into.use()
            ctx.blend_func = blend
