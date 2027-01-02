"""moderngl renderer — port of the draw() pipeline of hyperspace.html.

One camera: the CPU takes the shape to 3D
(geometry.shape_model: per layer, model_points' rotate4, the 4D divide
and the turn of the shape's pose) and the vertex shaders take it to the clip
through one shared 4×4, the eye (`u_vp`, geometry.eye_matrix, the scene's
camera), after each copy's place in the shape's own frame (`in_inst`,
below) and the rest of the shape's world pose (`u_model`). The default eye
is project_h's old 3D divide, so at the identity pose every vertex lands
within a ten-thousandth of a pixel of where project_h — the renderer's
path before the camera, and geometry.project's, the parity oracle — puts it
(tests/render/test_camera_and_pose.py). The dataclass it draws, ViewState, lives in
view.py so nothing has to import moderngl to hold a view.

The shape is taken to 3D once and drawn once per copy by instanced draws:
each copy is one vec4 (`in_inst`: its centre in the shape's own frame, its
scale, its alpha) and the vertex shaders place it — a copy's point is the
shape's point × its scale + its centre, then the shape's world pose (`u_model`:
its scale and position, `geometry.posed_model`, with the world's offset
on it) and the eye. The copies are an instancing node's (`graph.Instances`,
its `InstancesState`; one copy without one), laid out by field.py and
handed over in the shape's frame (`Renderer._copies_of`), one way for
every layout: the pose places the whole field, so the grip moves a field
as it moves one shape. A stroke's width is scaled by the shape's scale on
the CPU and by its copy's scale in the shaders (world-space strokes),
folding into alpha below a pixel there. A field of thousands costs one 3D
pass and a few kilobytes of upload a frame, and a copy wholly off screen
is not drawn.

Blending: alpha-over in painter order, not additive. The CPU already
computes every edge depth per frame, so the argsort is free and alpha-over +
sort reproduces the reference compositing exactly.

Edges are screen-space quads, not GL lines: core-profile macOS caps line
width at 1 px, and the first comparison shots showed the near-edge weight
hierarchy (width 0.5–2 px scaled by depth and brightness) is a visible part
of the look. Widths below 1 px fold into alpha, the standard thin-line
trick, so far edges render correctly without MSAA. The quads —
and the points', once point sprites — are expanded in the vertex shader
from the edge's two 3D ends, so they carry a real depth; their widths
are pixels × the zoom in world space (the default) or
pixels whatever the zoom in screen space (`shape.1.screen_strokes`). The scene's depth buffer
holds the shape's nearest visible surface (`DEPTH_ALPHA`), written after
its colour; the see-through shape itself is still painter-sorted.

The scene is drawn into a texture (SceneTarget — an FBO at the frame's
size and output 1's sample count), and what the wires make of it reaches
the window through its end (`graph.Shown`): a scene wired straight to an
output is shown 1:1, and a chain of effects (fx.py) paints from one
texture into the next, the last into the window.
`draw_shape` is the scene pass alone, for anything that wants the raw
frame.

A picture wired into the faces (`shape.faces`: the faces'
run `pattern → … → shape.faces`, or any branch) is made before the scene
pass at a fixed size (FACE_PIC², `Renderer._face_picture`: the seed pass,
then the effects on its wires, mipmaps); the face shader then draws that
picture on every face, per face or in screen space, in place of
computing the pattern and the bitmap per fragment. So the faces'
effects are *in* the scene texture: whatever reads the scene (a delay,
the dream, the frame's effects) carries them. With nothing wired into the faces
none of it runs, nothing is allocated and the frame is bit-identical.
The ghost hands (ghost.py) are a geometry in the same
camera: wired into a scene, solid, before the shape; the hands over a
finished picture are a scene of their own laid over it by a composite;
off, the frame is untouched. Last of all the master
dim (`Renderer.dim`, the MASTER fader's `output.dim`)
multiplies what is there — it draws nothing of its own, and at 1 it does
not run.

`Renderer.draw_outputs` shows that one frame on several outputs
(`outputs.OutputDraw`), each through its own picture mute and its own
dim. The scenes and the hands' guide run once a frame; each distinct
picture an output shows once (its end, `Shown`); the picture and the dim
once per output. `draw` is
`draw_outputs` with one default view on the bound framebuffer, and is
the frame it always was, byte for byte.

Those passes are the nodes of a render graph (graph.py).
`_draw_frame` builds the graph — or reuses the last one while the views'
count and the wiring do not change — and evaluates it: the nodes run
once each, in an order settled when the graph was built, and each node
is timed on the GPU (`PassTimer`, one line per node on the SYSTEM page).
Every graph is a wired frame's (`graph.build_graph`;
nothing else — `graph.EMPTY` until a loadable patch lands); the pipelines are gone, and
every golden frame is drawn byte for byte. The passes themselves (`draw_shape`,
`_face_picture`, `_draw_cover`, `_compose`, `_show`, `dim_pass`) stay
here; the nodes call them.

Each delay's two half-float pictures are the renderer's
(`DelayPair`, `delay_pair`), kept by name across graph rebuilds and
swapped once a frame before the graph runs (`_turn_delays`); a picture
of its own size is laid into a consumer of another shape by the refit
pass (`REFIT_FS`, `_refit`). GL allows one time query active at once, so
a node's query opened inside another's is a no-op (`PassTimer.time`):
`delay(write)` times its paint, effects inside it included.
"""

from __future__ import annotations

import contextlib
import math
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from pathlib import Path
from typing import Any, Self, cast

import moderngl
import numpy as np

from . import copystamps, filewatch, fractal_gl, gpu, poi, shapeframe, stylehook, transferhook
from . import fractal as _fractal
from .field import (  # noqa: F401 — re-exported: the layouts were render.py's
    LAYOUT_GRID,
    LAYOUT_HEX,
    LAYOUT_RING,
    MAX_INSTANCES,
    SHAPE_EXTENT,
    field,
    inst_positions,
)
from .fractal_gl import FACE_UNITS, bind_face_units
from .framewords import factory_wiring
from .fx import SCREEN, FxChain, FxState
from .geometry import (
    EYE_DISTANCE,
    EYE_FAR,
    EYE_FOV,
    EYE_NEAR,
    SCALE,
    eye_matrix,
    origin_depth,
    posed_model,
)
from .ghost import Ghost, GhostState
from .glsl import COMMON_GLSL, QUAD_VS, common, common_mtime, gl_error
from .glyphs import ShapeGlyphs
from .graph import (
    CANVAS,
    EMPTY,
    FACE_PIC,
    FACE_PORTS,
    FIELD,
    IMAGE,
    MEDIA_CHANNELS,
    Delay,
    DelayWrite,
    Effect,
    Frame,
    Graph,
    Hands,
    Instances,
    Output,
    PatternNode,
    Scene,
    SegmentNode,
    Shape,
    Wiring,
    build_graph,
    bus_cuts_of,
    channel_into,
    effect_of,
    face_pic_key,
    generators_of,
    graph_key,
    mask_flip,
    mask_made,
    picture,
    shown_camera,
    wire_depths,
)
from .lfo import synced_cycles
from .masks import MaskPasses
from .media_tex import (
    COVER,
    FIT_FS,
    KEY_HERE,
    KEY_MASK,
    KEY_OFF,
    KEY_RAMP_OUT,
    Key,
    MediaTextures,
    UiTextures,
    fit_scale,
    key_of,
)
from .modspec import CLOCK_FREE
from .nodespec import FACE_TABLE_MAX
from .outputs import (
    THUMB_PX,
    Handoff,
    OutputDraw,
    Presenter,
    PreviewTextures,
    Switches,
    capped,
    fit,
    thumb_size,
)
from .paramspec import FIXED_TURN, HANDOFF_TURN
from .patterns import MODES, SPEED
from .pickpics import PickPictures
from .previews import CARD_EFFECT, EffectPreviews
from .tapers import clamp
from .view import (  # re-exported for callers that had them from here
    DEFAULT_CAMERA,
    N_MOD,
    ONE_COPY,
    PATTERN,
    RED,
    SHAPE,
    CameraState,
    InstancesState,
    PatternState,
    ShapeState,
    ViewState,
    node_name,
    pattern_of,
    shape_of,
)

# The MEDIA page's previews of channels nothing
# in the frame reads — each at most this often, at most this many a frame
PREVIEW_HZ = 10.0
PREVIEWS_PER_FRAME = 2
# frames a snapshot asked for waits for a frame that made the deck's picture
SHOT_TRIES = 30

# the GRAPH page's shape wireframe (`Renderer.want_wire`): the shape's edges
# alone, white on black, in a square at most this many px a side, dropped
# this long after the page last asked for it
WIRE_PX_MAX = 1024
WIRE_DROP_S = 1.0

# How many frames a texture made at another size (`pool_at`, a
# `(name, size)` frame target) is kept after its last use before
# `_prune_sized` releases it — so a switch the sequencer flicks between two
# branches of other sizes reallocates nothing per flick (half a second at
# 60 fps: a few idle textures held, at most)
SIZED_KEEP_FRAMES = 30

PATTERNS_GLSL = Path(__file__).parent / "shaders" / "patterns.glsl"

BG = (0.0, 0.0, 0.0)

# the least depth the cue spreads over (draw_shape), in the shapes' unit
# (circumradius 1): a shape flat toward the eye is cued over this much
# from its nearest point instead of over its own nothing. Set under every
# real solid's thinnest (the Rose at rest, 0.16), so only a plane figure
# reaches it: through each plane from rest, in 5° steps, the Flow mark and
# the Orbit face-on, and no other shape
DEPTH_FLOOR = 0.05

# FACE_PIC (graph.py's, imported above): the side, in texels, of the
# picture the faces show while something other than the pattern is wired
# into them (what `shape.faces` asks)
_UNSET = object()        # `_face_uniforms`: no media layer handed in

# The camera path: the scene's vertices arrive in 3D — the
# shape after the 4D tumble, the 4D divide and the turn of its pose
# (geometry.shape_model) — and the vertex shaders place each copy (in_inst:
# the point × the copy's scale + its centre, in the shape's own frame;
# field.py) and take it to the clip through the rest of its world pose (u_model: its
# scale and position, the world's offset on it) and the
# eye (u_vp: the one shared 4×4, geometry.eye_matrix; the same matrix the
# ghost hands' Geometry takes). Edges and points are quads expanded here,
# in screen space, so they keep their pixel widths and carry a real depth.
# An edge end behind the eye is slid along the edge to just in front of it
# (EYE_W); a point behind it is dropped.
EYE_W = f"{EYE_NEAR * 1.2:.6f}"     # the nearest clip w a stroke end is kept at

# the shape's depth (the scene's depth buffer, for what is drawn after it
# or composited by depth) is its nearest *visible* surface: a fragment
# writes depth only above this alpha (`Renderer._depth_pass`). Faint
# fills and far edges stay see-through to depth as they are to the eye
DEPTH_ALPHA = 0.25
# an opaque face's fragment writes depth before its colour only over this
# coverage (`Renderer._solid_faces`): a fading face hides nothing
SOLID_ALPHA = 0.99

# The depth-aware composite (`LAYER_FS`, `Renderer.lay`): a
# layer's texel is hidden where the scene's visible surface is nearer the
# eye by more than this, in world units (shape radii; the default
# calibration puts about 170 mm of the Leap's box in one) — about 8 mm, so
# a fingertip touching a face is not cut by the depth buffers' rounding
LAYER_DEPTH_BIAS = 0.05

LINE_VS = """
#version 330
in vec3 in_a;        // the edge's two ends, the shape's 3D points
in vec3 in_b;
in vec2 in_corner;   // x: which end (0 a, 1 b); y: which side of the edge (±1)
in float in_width;   // logical px at scale 1 (below 1 it folds into alpha)
in float in_alpha;
in vec3 in_rgb;      // white, but for a scene's tinted layer
in vec4 in_inst;     // this copy: centre (xy, the shape's frame), scale (z), alpha (w)
uniform mat4 u_vp;   // the eye
uniform mat4 u_model; // the world transform
uniform vec2 u_size; // logical viewport size
uniform float u_wscale; // 1: strokes scale with the copy (world space); 0: screen space
out float v_alpha;
out vec3 v_rgb;
void main() {
    vec3 o = vec3(in_inst.xy, 0.0);
    vec4 ca = u_vp * (u_model * vec4(in_a * in_inst.z + o, 1.0));
    vec4 cb = u_vp * (u_model * vec4(in_b * in_inst.z + o, 1.0));
    const float W = """ + EYE_W + """;
    float wk = in_width * mix(1.0, in_inst.z, u_wscale);
    v_alpha = in_alpha * min(wk, 1.0) * in_inst.w;
    v_rgb = in_rgb;
    if (ca.w < W && cb.w < W) {          // wholly behind the eye: nothing
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
    }
    if (ca.w < W) ca = mix(ca, cb, (W - ca.w) / (cb.w - ca.w));
    if (cb.w < W) cb = mix(cb, ca, (W - cb.w) / (ca.w - cb.w));
    vec2 half_size = 0.5 * u_size;
    vec2 sa = ca.xy / ca.w * half_size;  // logical px about the centre
    vec2 sb = cb.xy / cb.w * half_size;
    vec2 d = sb - sa;
    float ln = max(length(d), 1e-6);
    vec2 n = vec2(-d.y, d.x) / ln * (0.5 * max(wk, 1.0) * in_corner.y);
    vec4 c = in_corner.x < 0.5 ? ca : cb;
    gl_Position = vec4(c.xy + n / half_size * c.w, c.z, c.w);
}
"""

LINE_FS = """
#version 330
in float v_alpha;
in vec3 v_rgb;
uniform float u_depth_alpha;   // < 0 the colour pass; else the depth pass's threshold
out vec4 f_color;
void main() {
    if (u_depth_alpha >= 0.0 && v_alpha <= u_depth_alpha) discard;
    f_color = vec4(v_rgb, v_alpha);
}
"""

# the master dim: one full-screen triangle whose only output is its alpha,
# the factor; the blend function does the multiply (Renderer.dim_pass), so
# no texture is read
DIM_VS = """
#version 330
void main() {
    vec2 p = vec2(float((gl_VertexID << 1) & 2), float(gl_VertexID & 2));
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""

DIM_FS = """
#version 330
uniform float u_factor;
out vec4 f_color;
void main() { f_color = vec4(0.0, 0.0, 0.0, u_factor); }
"""

# the other deck's finished picture, × `u_k` (`Renderer.mix_pass`):
# 1:1 by texelFetch, the same bytes, or scaled by the sampler for a smaller tap
MIX_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform int u_scaled;
uniform ivec2 u_origin;      // the viewport's origin (gl_FragCoord is window-relative)
uniform float u_k;
out vec4 f_color;
void main() {
    vec4 c = u_scaled != 0 ? texture(u_src, v_uv)
                           : texelFetch(u_src, ivec2(gl_FragCoord.xy) - u_origin, 0);
    f_color = c * u_k;
}
"""

# a frame texture onto an output: 1:1 by texelFetch — the
# same bytes — or scaled
# through the fit rect (the viewport) by the sampler. On an opaque ground
# the output keeps alpha 1 whatever the frame holds
SHOW_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform int u_scaled;
uniform ivec2 u_origin;      // the rect's origin (gl_FragCoord is window-relative)
uniform int u_opaque;
uniform ivec2 u_flip;        // mirror x / y inside the rect (0 0: as drawn)
out vec4 f_color;
void main() {
    vec4 c;
    if (u_scaled != 0) {
        vec2 uv = v_uv;
        if (u_flip.x != 0) uv.x = 1.0 - uv.x;
        if (u_flip.y != 0) uv.y = 1.0 - uv.y;
        c = texture(u_src, uv);
    } else {
        ivec2 q = ivec2(gl_FragCoord.xy) - u_origin;
        ivec2 n = textureSize(u_src, 0);
        if (u_flip.x != 0) q.x = n.x - 1 - q.x;
        if (u_flip.y != 0) q.y = n.y - 1 - q.y;
        c = texelFetch(u_src, q, 0);
    }
    if (u_opaque != 0) c.a = 1.0;
    f_color = c;
}
"""

# A picture of its own size laid into a target of
# another shape (`Renderer._refit`: the delay, the resize) — the crop `u_crop` of the source (x0, y0, w, h in its GL uv)
# fitted about the centre by `u_scale` (`media_tex.fit_scale` of the crop's
# pixels into the target's), sampled inside `u_clamp` (min uv, max uv) so
# no neighbour bleeds in. Outside the fit, transparent black; inside, the
# texel as it is (premultiplied in, premultiplied out). A crop
# past the source's edge (a resize's) is transparent black there too — a
# crop inside the source, every caller's before the resize, never is
REFIT_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform vec4 u_crop;
uniform vec2 u_scale;
uniform vec4 u_clamp;
out vec4 f_color;
void main() {
    vec2 q = 0.5 + (v_uv - 0.5) * u_scale;
    if (any(lessThan(q, vec2(0.0))) || any(greaterThan(q, vec2(1.0)))) {
        f_color = vec4(0.0);
        return;
    }
    vec2 uv = u_crop.xy + q * u_crop.zw;
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) {
        f_color = vec4(0.0);
        return;
    }
    f_color = texture(u_src, clamp(uv, u_clamp.xy, u_clamp.zw));
}
"""

# a layer laid onto a picture (`Renderer.lay`: the graph's
# Composite node): premultiplied × its opacity — `ghost.COMPOSITE_FS`'s arithmetic,
# so plain over is the same bytes — mirrored by `u_flip` like the frame;
# depth-aware (`u_depth_on`), a texel is dropped where the scene's visible
# surface is nearer the eye than the layer's by more than `u_bias` (world
# units, both depths linearised through the eye's clip planes). Where the
# scene wrote no depth (the far plane) the layer always shows, and so does
# a texel whose resolved depth is the far plane: at a multisampled
# silhouette the colour is the samples' mean and the depth one sample
LAYER_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_layer;
uniform float u_alpha;
uniform ivec2 u_flip;
uniform int u_depth_on;
uniform sampler2D u_layer_depth;
uniform sampler2D u_scene_depth;
uniform vec2 u_clip;         // the eye's near and far planes
uniform float u_bias;
out vec4 f_color;
float lin(float d) {
    float z = d * 2.0 - 1.0;
    return 2.0 * u_clip.x * u_clip.y / (u_clip.y + u_clip.x - z * (u_clip.y - u_clip.x));
}
void main() {
    vec2 uv = v_uv;
    if (u_flip.x != 0) uv.x = 1.0 - uv.x;
    if (u_flip.y != 0) uv.y = 1.0 - uv.y;
    vec4 c = texture(u_layer, uv) * u_alpha;
    if (u_depth_on != 0) {
        float ds = texture(u_scene_depth, uv).r;
        float dl = texture(u_layer_depth, uv).r;
        if (ds < 1.0 && dl < 1.0 && lin(dl) > lin(ds) + u_bias) c = vec4(0.0);
    }
    f_color = c;
}
"""

FACE_VS = """
#version 330
in vec3 in_pos;      // the shape's 3D point (see LINE_VS)
in float in_w4;      // the 4D divisor: × the clip w, so the uv is perspective-correct
                     // across both divides, as the old combined divisor made it
in vec2 in_uv;       // face-local coordinates
in float in_alpha;
in float in_fid;     // face index within the shape
in float in_weight;  // the alpha without its depth cue (FACE_FORMAT)
in vec4 in_inst;     // this copy: centre (xy, the shape's frame), scale (z), alpha (w)
uniform mat4 u_vp;
uniform mat4 u_model;
out vec2 v_uv;
out float v_alpha;
out float v_fid;
out float v_weight;
out vec3 v_world;    // the world point, for the face's facing (FACE_FS_TAIL)
void main() {
    vec4 q = vec4(in_pos * in_inst.z + vec3(in_inst.xy, 0.0), 1.0);
    vec4 wp = u_model * q;
    gl_Position = (u_vp * wp) * in_w4;
    v_uv = in_uv;
    v_alpha = in_alpha * in_inst.w;
    v_fid = in_fid;
    v_weight = in_weight * in_inst.w;
    v_world = wp.xyz;
}
"""

# the bands a pattern may read as u_levels: the first N_BANDS lanes of the
# analyzer the desk controls (a layout has six; its pane can make more or fewer)
N_BANDS = 8

# what the face program and the seed program both declare: everything the
# pattern and the bitmap read
FACE_UNIFORMS = f"""
uniform float u_time;
uniform float u_ptime;       // the patterns' clock: seconds × SPEED (Renderer._pattern_clock)
uniform float u_mod[{N_MOD}];  // pattern.1.mod.* — the routed pattern inputs
uniform float u_levels[{N_BANDS}];  // the analyzer's lanes, out / CEIL (Renderer.bands)
uniform int u_nlevels;        // how many of them there are (0: no audio)
uniform int u_mode;
uniform float u_mix;
uniform sampler2D u_bitmap;
uniform int u_bmp_on;
uniform float u_bmp_alpha;
uniform vec2 u_bmp_pos;      // path offset about the face centre, UV units
uniform vec2 u_bmp_scale;    // (w, h) in face-UV units, aspect preserved
uniform int u_bmp_flip;      // 1: the texture is in GL's row order (a feed's own), drawn as it is
"""

# an opaque face seen edge-on is lit this much of one seen face-on
FACING_FLOOR = 0.35


FACE_FS_HEAD = """
#version 330
in vec2 v_uv;
in float v_alpha;
in float v_fid;
in float v_weight;           // what the face covers when opaque
in vec3 v_world;
out vec4 f_color;
""" + FACE_UNIFORMS + """
uniform sampler2D u_pic;     // face input 1's picture (Renderer._face_picture)
uniform sampler2D u_pic2;    // face inputs 2 … 4's (graph.Shape: faces2 … faces4)
uniform sampler2D u_pic3;
uniform sampler2D u_pic4;
uniform int u_pic_on;        // 0 none: pattern and bitmap; 1 the pictures per face; 2 in screen space
uniform ivec4 u_pic_has;     // which of inputs 1 … 4 has a picture this frame
uniform int u_face_n;        // the face table's length (0: every face input 1)
uniform ivec4 u_face_tab[""" + str(FACE_TABLE_MAX // 4) + """];  // the table, four entries a vector
uniform vec2 u_pic_fb;       // the scene pass's framebuffer size, px
uniform float u_depth_alpha; // < 0 the colour pass; else the depth pass's threshold
uniform int u_fading;        // 1: only the fragments that cover less than SOLID_ALPHA
uniform vec2 u_solid;        // the faces' opacity (shape.1.faces_opacity), the brightness
uniform vec3 u_eye;          // the eye's point in the world (_eye_point)
"""

# the seed pass: a fullscreen triangle (glsl.QUAD_VS) over the picture
SEED_FS_HEAD = """
#version 330
in vec2 v_uv;
out vec4 f_color;
// the face fragment's other inputs, as face 0 at full alpha: a patterns.glsl
// that reads them by name compiles here as it does there
const float v_alpha = 1.0;
const float v_fid = 0.0;
""" + FACE_UNIFORMS

# what a face shows at its own `uv`: the pattern, then the bitmap over it.
# One function, called by the face fragment (per fragment, with its face's
# id) and by the seed (once per texel of the picture, as face 0)
FACE_PX = """
void face_px(vec2 uv, float fid, out vec3 rgb, out float shade) {
    rgb = vec3(1.0);
    shade = 1.0;
    if (u_mode != 0) {
        vec4 v = pattern(u_mode, uv, fid);
        v = clamp(v, 0.0, 1.0);
        shade = mix(1.0, 2.8 * v.a, u_mix);
        rgb = mix(vec3(1.0), v.rgb, u_mix);
    }
    if (u_bmp_on != 0) {
        vec2 q = (uv - 0.5 - u_bmp_pos) / u_bmp_scale + 0.5;
        if (q.x >= 0.0 && q.x <= 1.0 && q.y >= 0.0 && q.y <= 1.0) {
            vec4 b = texture(u_bitmap, vec2(q.x, u_bmp_flip != 0 ? q.y : 1.0 - q.y));
            float ba = b.a * u_bmp_alpha;
            rgb = mix(rgb, b.rgb, ba);
            shade = mix(shade, 2.8, ba);
        }
    }
}
"""

FACE_FS_TAIL = FACE_PX + """
// the input this fragment's face shows (nodespec.face_input): the table's
// entry at the face's id modulo its length, 1 with no table; 0 the pattern
int face_input() {
    if (u_face_n <= 0)
        return 1;
    int f = int(v_fid + 0.5);
    int i = f - (f / u_face_n) * u_face_n;
    return u_face_tab[i / 4][i - (i / 4) * 4];
}

void main() {
    vec3 rgb;
    float shade;
    // a picture wired into the faces, premultiplied by its intensity: per
    // face at the face's own uv (it turns with the shape); in screen space
    // at the fragment's place in the window, the square picture centred and
    // scaled to cover the longer side (the faces are windows onto it)
    vec2 q = v_uv;
    if (u_pic_on == 2)
        q = (gl_FragCoord.xy - 0.5 * u_pic_fb) / max(u_pic_fb.x, u_pic_fb.y) + 0.5;
    // the gradients taken outside the branch on the face's input: a quad
    // straddling two faces still mips each picture as its own face would
    vec2 gx = dFdx(q), gy = dFdy(q);
    int pk = u_pic_on != 0 ? face_input() : 0;
    if (pk >= 1 && pk <= 4 && u_pic_has[pk - 1] != 0) {
        vec4 t;
        if (pk == 1) t = textureGrad(u_pic, q, gx, gy);
        else if (pk == 2) t = textureGrad(u_pic2, q, gx, gy);
        else if (pk == 3) t = textureGrad(u_pic3, q, gx, gy);
        else t = textureGrad(u_pic4, q, gx, gy);
        shade = 2.8 * t.a;
        rgb = t.a > 1e-4 ? t.rgb / t.a : vec3(0.0);
    } else {
        face_px(v_uv, v_fid, rgb, shade);
    }
    // the opacity moves the shade from the coverage into the colour: at 0
    // the face covers its alpha × its shade; at 1 its weight, lit by its
    // shade (÷ 2.8, its full intensity) × the brightness × its facing —
    // full face-on to the eye, FACING_FLOOR edge-on, either side (a
    // projected 4D face has no outside)
    float k = u_solid.x;
    float a = mix(v_alpha * shade, v_weight, k);
    float lit = clamp(shade / 2.8, 0.0, 1.0) * u_solid.y;
    if (k > 0.0) {
        vec3 n = cross(dFdx(v_world), dFdy(v_world));
        vec3 e = u_eye - v_world;
        float c = abs(dot(n, e)) * inversesqrt(max(dot(n, n) * dot(e, e), 1e-30));
        lit *= mix(""" + f"{FACING_FLOOR:.4f}" + """, 1.0, c);
    }
    rgb *= mix(1.0, lit, k);
    if (a <= 0.0 || (u_depth_alpha >= 0.0 && a <= u_depth_alpha)
        || (u_fading != 0 && a > """ + f"{SOLID_ALPHA:.4f}" + """)) discard;
    f_color = vec4(rgb, a);
}
"""

# the seed: what face 0 shows, written premultiplied with alpha as its
# intensity — 2.8 is the face shader's full intensity, so a plain FLAT
# face (shade 1) is a mid-grey field a generator can light and a multiply
# can darken
SEED_FS_TAIL = FACE_PX + """
void main() {
    vec3 rgb;
    float shade;
    face_px(v_uv, v_fid, rgb, shade);
    float s = clamp(shade / 2.8, 0.0, 1.0);
    f_color = vec4(rgb * s, s);
}
"""


def face_turns(uv: np.ndarray, fid: np.ndarray,
               px: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """How each face lies on screen: `uv` (T, 3, 2) the triangles' corner
    uvs, `fid` (T,) each triangle's face, `px` (T, 3, 2) its corners on
    screen (y up, any uniform unit; NaN for a corner behind the eye).
    Returns, per face, (theta, mirror, seen): the turn that takes its uvs
    upright on screen (radians, for `turn_uv`), whether it is seen mirrored,
    and whether any triangle of it is in front of the eye. Each face's
    uv → screen map is the uv-area weighted sum of its triangles' affine
    maps; theta is the turn of that map (after a flip in v, if mirrored).
    An edge-on face's map is near singular, so its mirror is a toss-up; it
    is all but unseen."""
    uv = np.asarray(uv, dtype=np.float64)
    fid = np.asarray(fid, dtype=np.int64)
    e1, e2 = uv[:, 1] - uv[:, 0], uv[:, 2] - uv[:, 0]
    s1, s2 = px[:, 1] - px[:, 0], px[:, 2] - px[:, 0]
    area = e1[:, 0] * e2[:, 1] - e2[:, 0] * e1[:, 1]
    ok = (np.abs(area) > 1e-12) & np.isfinite(s1).all(axis=1) & np.isfinite(s2).all(axis=1)
    # J · |area| = S · adj(U) · sign(area), U the uv edges and S the screen
    # edges as columns, written out per entry
    sign = np.where(ok, np.sign(area), 0.0)
    s1 = np.where(ok[:, None], s1, 0.0)
    s2 = np.where(ok[:, None], s2, 0.0)
    nf = int(fid.max()) + 1 if len(fid) else 0

    def per_face(x: np.ndarray) -> np.ndarray:
        return np.bincount(fid, weights=x * sign, minlength=nf)

    j00 = per_face(s1[:, 0] * e2[:, 1] - s2[:, 0] * e1[:, 1])
    j01 = per_face(s2[:, 0] * e1[:, 0] - s1[:, 0] * e2[:, 0])
    j10 = per_face(s1[:, 1] * e2[:, 1] - s2[:, 1] * e1[:, 1])
    j11 = per_face(s2[:, 1] * e1[:, 0] - s1[:, 1] * e2[:, 0])
    mirror = j00 * j11 - j01 * j10 < 0
    m = np.where(mirror, -1.0, 1.0)                        # J · diag(1, m)
    theta = np.arctan2(j10 - j01 * m, j00 + j11 * m)
    seen = (np.abs(j00) + np.abs(j01) + np.abs(j10) + np.abs(j11)) > 0
    return theta, mirror, seen


def turn_uv(uv: np.ndarray, fid: np.ndarray, theta: np.ndarray, mirror: np.ndarray,
            seen: np.ndarray) -> np.ndarray:
    """`uv` (T, 3, 2) with each seen face's uvs turned by its `theta` about
    the face centre (0.5, 0.5), flipped in v first where `mirror`:
    uv' = 0.5 + R(θ) · F · (uv − 0.5). A turn about the centre keeps a face
    inside the unit circle `face_uvs` fits it to. An unseen face keeps its
    uvs exactly."""
    uv = np.asarray(uv, dtype=np.float64)
    fid = np.asarray(fid, dtype=np.int64)
    c, s = np.cos(theta)[fid][:, None], np.sin(theta)[fid][:, None]
    x = uv[..., 0] - 0.5
    y = (uv[..., 1] - 0.5) * np.where(mirror, -1.0, 1.0)[fid][:, None]
    turned = np.stack([0.5 + c * x - s * y, 0.5 + s * x + c * y], axis=-1)
    return np.where(seen[fid][:, None, None], turned, uv)


def upright_uv(uv: np.ndarray, fid: np.ndarray, px: np.ndarray) -> np.ndarray:
    """Face uvs turned so each face reads upright on screen (`face_turns`,
    then `turn_uv`): its u-axis along screen +x and its v-axis along +y,
    a face seen mirrored flipped so every face reads the same way round."""
    return turn_uv(uv, fid, *face_turns(uv, fid, px))


def _wrap(a: np.ndarray) -> np.ndarray:
    """Angles into [−π, π)."""
    return (a + np.pi) % (2.0 * np.pi) - np.pi


class FaceIds:
    """How much of the screen each face covers, for the hand-off: the faces
    of one pose drawn solid into a small target (FACE_ID_PX²), each
    fragment its face's id, the nearest one kept by the depth test. `draw`
    starts the read into the next of a ring of buffers (FACE_ID_RING)
    without waiting; `counts` takes up the one filled FACE_ID_LAG draws
    before, so the GPU has finished it. The buffers it reads are the
    renderer's face and copy buffers (`Renderer._fbuf`, `_ibuf`)."""

    def __init__(self, ctx: moderngl.Context, fbuf: moderngl.Buffer, ibuf: moderngl.Buffer):
        self.ctx = ctx
        self.prog = ctx.program(vertex_shader=FACE_ID_VS, fragment_shader=FACE_ID_FS)
        self.vao = ctx.vertex_array(self.prog, [(fbuf, "3f 1f 12x 1f 4x", "in_pos", "in_w4",
                                                 "in_fid"), (ibuf, INST_FORMAT, "in_inst")])
        size = (FACE_ID_PX, FACE_ID_PX)
        self.tex = ctx.texture(size, 1, dtype="f4")
        self.depth = ctx.depth_renderbuffer(size)
        self.fbo = ctx.framebuffer([self.tex], self.depth)
        self.ring = [ctx.buffer(reserve=FACE_ID_PX * FACE_ID_PX * 4)
                     for _ in range(FACE_ID_RING)]
        self.next = 0
        # the filled buffers not yet read, oldest first: (whose, faces, slot)
        self.pending: list[tuple[object, int, int]] = []

    def draw(self, whose: object, faces: int, mats: tuple, verts: int, copies: int) -> None:
        """The faces in the face buffer (`verts` vertices, `copies` copies
        from the copy buffer) through `mats` (the camera's u_vp, u_model),
        read into the ring for `whose` (`counts`). With the ring full the
        oldest unread fill is dropped. The framebuffer, the viewport, the
        depth test and the blend are as they were after."""
        ctx = self.ctx
        was, vp = ctx.fbo, tuple(ctx.viewport)
        slot = self.next
        self.pending = [q for q in self.pending if q[2] != slot]
        try:
            self.fbo.use()
            ctx.viewport = (0, 0, FACE_ID_PX, FACE_ID_PX)
            self.fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
            ctx.disable(moderngl.BLEND)
            ctx.enable(moderngl.DEPTH_TEST)
            cast(moderngl.Uniform, self.prog["u_vp"]).write(mats[0])
            cast(moderngl.Uniform, self.prog["u_model"]).write(mats[1])
            self.vao.render(moderngl.TRIANGLES, vertices=verts, instances=copies)
            self.fbo.read_into(self.ring[slot], components=1, dtype="f4")
            self.pending.append((whose, faces, slot))
            self.next = (slot + 1) % FACE_ID_RING
        finally:
            ctx.disable(moderngl.DEPTH_TEST)
            ctx.enable(moderngl.BLEND)
            if was is not None:          # a bare context has none bound
                was.use()
                ctx.viewport = vp

    def counts(self, whose: object, faces: int) -> np.ndarray | None:
        """The pixels each of `faces` faces covered in the oldest unread
        fill, once FACE_ID_LAG fills are waiting: (faces,) ints, the fill
        then read. None while fewer are waiting, or if the oldest was
        another's (`whose`) or of another count of faces (it is dropped)."""
        if len(self.pending) < FACE_ID_LAG:
            return None
        got, n, slot = self.pending.pop(0)
        if (got, n) != (whose, faces):
            return None
        ids = np.rint(np.frombuffer(self.ring[slot].read(), dtype="f4")).astype(np.int64)
        ids = ids[(ids > 0) & (ids <= faces)] - 1
        return np.bincount(ids, minlength=faces)

    def release(self) -> None:
        for res in (self.vao, self.prog, self.fbo, self.tex, self.depth, *self.ring):
            res.release()


# an opaque face covering this share of the most-covering face's pixels is
# held as fully seen: every face on screen keeps its picture, and only the
# faces with nothing on screen turn
HANDOFF_COVER_SEEN = 0.05


def handoff_seen(cue: np.ndarray, cover: np.ndarray | None, opacity: float) -> np.ndarray:
    """How much each face is seen, for the hand-off, as a share of the
    front's: by its depth cue `cue` (a see-through face), and by the pixels
    it covered `cover` (`FaceIds`; an opaque face: full from
    HANDOFF_COVER_SEEN of the most-covering face's), mixed by the faces'
    `opacity`. With no coverage yet, the cue alone."""
    cue = np.asarray(cue, dtype=np.float64)
    cue = cue / max(float(cue.max()), 1e-9) if len(cue) else cue
    if cover is None or opacity <= 0.0 or not np.any(cover):
        return cue
    cover = np.asarray(cover, dtype=np.float64)
    shown = np.clip(cover / (HANDOFF_COVER_SEEN * float(cover.max())), 0.0, 1.0)
    k = min(float(opacity), 1.0)
    return (1.0 - k) * cue + k * shown


# a face seen less than this share of the front face's may change which
# way round it reads
HANDOFF_FLIP_SEEN = 0.8
# how sharply the hand-off's target follows the front faces: each seen
# face's offset from upright weighs (its share of the front's) ** this
HANDOFF_FOCUS = 8.0


class FaceTurns:
    """One shape's faces' held turns, for the hand-off
    (`shape.<n>.face_turn` HANDOFF_TURN). How much a face is seen is
    taken against the front face's (`share`, 1 at the front). The front
    face keeps its turn, so its picture stays fixed to it; every other face
    turns toward what the front faces show — the upright turn plus their
    offset from upright, weighted toward the very front (`HANDOFF_FOCUS`) —
    faster the further it is from the front, `settle` seconds to go most of
    the way. A face well behind the front (`HANDOFF_FLIP_SEEN`) also takes
    up the way round the screen shows it. A face that comes to the front
    has turned, mostly unseen, to match the face it takes over from. The
    turns start upright, and start again when the shape's faces change
    (`key`). Steps once per clock tick: a second pose at the same time
    (another camera) gets the same turns."""

    def __init__(self) -> None:
        self.key: object = None
        self.t = 0.0
        self.theta = np.zeros(0)
        self.mirror = np.zeros(0, dtype=bool)

    def step(self, key: object, t: float, theta: np.ndarray, mirror: np.ndarray,
             seen: np.ndarray, vis: np.ndarray, settle: float) -> tuple[np.ndarray, np.ndarray]:
        """The held (theta, mirror) per face at time `t`, from this pose's
        upright (`theta`, `mirror`, `seen`: `face_turns`) and how much each
        face is seen, `vis` ≥ 0 (more is nearer the front)."""
        if key != self.key or len(self.theta) != len(theta):
            self.key, self.t = key, t
            self.theta, self.mirror = theta.copy(), mirror.copy()
            return self.theta, self.mirror
        dt = min(max(t - self.t, 0.0), 0.25)
        self.t = t
        if dt <= 0.0 or not seen.any():
            return self.theta, self.mirror
        share = np.where(seen, vis, 0.0) / max(float(np.max(np.where(seen, vis, 0.0))), 1e-9)
        same = (self.mirror == mirror) & seen
        off = _wrap(self.theta - theta)                   # each face's offset from upright
        w = np.where(same, share ** HANDOFF_FOCUS, 0.0)
        drift = (math.atan2(float(np.sum(w * np.sin(off))), float(np.sum(w * np.cos(off))))
                 if w.sum() > 1e-9 else 0.0)
        target = theta + drift
        flip = (self.mirror != mirror) & seen & (share < HANDOFF_FLIP_SEEN)
        self.mirror = np.where(flip, mirror, self.mirror)
        k = 1.0 - np.exp(-dt / max(settle, 1e-3) * (1.0 - share ** HANDOFF_FOCUS))
        turned = self.theta + k * _wrap(target - self.theta)
        self.theta = np.where(flip, target, np.where(same, turned, self.theta))
        return self.theta, self.mirror


def _screen_px(P: np.ndarray, vp: np.ndarray, model: np.ndarray, w: int, h: int) -> np.ndarray:
    """Points `P` (N, 3) through `model` and the eye `vp` (4×4, column
    vectors) to the screen, (N, 2) px from its centre, y up; NaN behind the
    eye."""
    q = np.c_[P, np.ones(len(P))] @ (np.asarray(vp) @ np.asarray(model)).T
    wc = q[:, 3:4]
    with np.errstate(divide="ignore", invalid="ignore"):
        out = q[:, :2] / wc * (0.5 * np.array([w, h], dtype=np.float64))
    out[(wc[:, 0] <= 1e-9)] = np.nan
    return out


def _eye_point(vp: np.ndarray) -> tuple[float, float, float]:
    """The eye's point in the world: where view-projection `vp` (4×4,
    column vectors) sends the clip x, y and w all to 0."""
    a = np.asarray(vp, dtype=float)[[0, 1, 3]]
    return tuple(float(x) for x in np.linalg.solve(a[:, :3], -a[:, 3]))


def _faces_opacity(s: ShapeState) -> float:
    """`shape.1.faces_opacity`, held to [0, 1]: what the face fill's alpha is
    mixed toward 1 by (`FACE_FS_TAIL`)."""
    return clamp(float(s.faces_opacity), 0.0, 1.0)


def _face_fragment(head: str, patterns: str, tail: str) -> str:
    """A face-side fragment shader: the shared helpers first (source
    string 1), then patterns.glsl (string 2) — a compile error names the
    file and its own line."""
    return head + "#line 1 1\n" + common() + "\n#line 1 2\n" + patterns + tail


# the faces' coverage mask (`scene.cover`): the same
# geometry as the face pass, written solid — a face covers what is behind
# it however faint its fill (fills are drawn at a few percent alpha)
COVER_VS = """
#version 330
in vec3 in_pos;
in float in_w4;
in vec4 in_inst;
uniform mat4 u_vp;
uniform mat4 u_model;
void main() {
    vec4 q = vec4(in_pos * in_inst.z + vec3(in_inst.xy, 0.0), 1.0);
    gl_Position = (u_vp * (u_model * q)) * in_w4;
}
"""

COVER_FS = """
#version 330
out vec4 f_color;
void main() { f_color = vec4(1.0); }
"""

# the faces' relief (`ReliefTarget`, `scene.relief`): the face pass's
# geometry, written solid and depth-tested, each fragment its height toward
# the eye — 1 at the copy's nearest reach (its centre's distance less its
# radius), 0 at its centre's plane and behind — in a copy's own range, so
# the map holds still as the shape turns. Distance is the clip w, the eye
# depth along the view axis
RELIEF_VS = """
#version 330
in vec3 in_pos;
in float in_w4;
in vec4 in_inst;
uniform mat4 u_vp;
uniform mat4 u_model;
uniform float u_radius;      // the posed shape's reach about its origin, its own units
out float v_h;
void main() {
    vec4 q = vec4(in_pos * in_inst.z + vec3(in_inst.xy, 0.0), 1.0);
    vec4 c = u_vp * (u_model * q);
    gl_Position = c * in_w4;
    float centre = (u_vp * (u_model * vec4(in_inst.xy, 0.0, 1.0))).w;
    float reach = u_radius * in_inst.z * length(u_model[0].xyz);
    v_h = (centre - c.w) / max(reach, 1e-6);
}
"""

RELIEF_FS = """
#version 330
in float v_h;
out vec4 f_color;
void main() {
    float h = clamp(v_h, 0.0, 1.0);
    f_color = vec4(h, h, h, 1.0);
}
"""

# the faces' id pass (`FaceIds`): the face pass's geometry, written solid
# and depth-tested, each fragment its face's id + 1 (0 is the ground)
FACE_ID_VS = """
#version 330
in vec3 in_pos;
in float in_w4;
in float in_fid;
in vec4 in_inst;
uniform mat4 u_vp;
uniform mat4 u_model;
flat out float v_fid;
void main() {
    vec4 q = vec4(in_pos * in_inst.z + vec3(in_inst.xy, 0.0), 1.0);
    gl_Position = (u_vp * (u_model * q)) * in_w4;
    v_fid = in_fid;
}
"""

FACE_ID_FS = """
#version 330
flat in float v_fid;
out float f_id;
void main() { f_id = v_fid + 1.0; }
"""

# the id pass's square target, px a side: enough to rank the faces by how
# much of the screen each covers, small enough to read back every frame
FACE_ID_PX = 96
# the id pass's reads: a ring of this many buffers, each read this many
# draws after it was filled, so the GPU has finished it and the read does
# not wait (a GPU running up to FACE_ID_LAG frames behind never stalls it)
FACE_ID_RING = 3
FACE_ID_LAG = 2

POINT_VS = """
#version 330
in vec3 in_pos;      // the shape's 3D point (see LINE_VS)
in vec2 in_corner;   // the quad's corner, (±1, ±1)
in float in_size;    // radius in framebuffer pixels at scale 1
in float in_alpha;
in vec3 in_rgb;      // RED, but for a scene's tinted layer
in vec4 in_inst;     // this copy: centre (xy, the shape's frame), scale (z), alpha (w)
uniform mat4 u_vp;
uniform mat4 u_model;
uniform vec2 u_px;   // the framebuffer viewport, px
uniform float u_wscale; // 1: dots scale with the copy (world space); 0: screen space
out float v_alpha;
out vec2 v_corner;
out vec3 v_rgb;
void main() {
    vec4 c = u_vp * (u_model * vec4(in_pos * in_inst.z + vec3(in_inst.xy, 0.0), 1.0));
    // the diameter a whole number of pixels, as the point sprites the quads
    // replace were rasterised (the driver rounded gl_PointSize); under one
    // pixel the dot stays a pixel and folds into alpha
    float d = floor(2.0 * in_size * mix(1.0, in_inst.z, u_wscale) + 0.5);
    v_alpha = in_alpha * min(d, 1.0) * in_inst.w;
    v_corner = in_corner;
    v_rgb = in_rgb;
    if (c.w < """ + EYE_W + """) {        // behind the eye: nothing
        gl_Position = vec4(2.0, 2.0, 2.0, 1.0);
        return;
    }
    gl_Position = vec4(c.xy + in_corner * (0.5 * max(d, 1.0)) / (0.5 * u_px) * c.w, c.z, c.w);
}
"""

# the quad's corner stands in for gl_PointCoord: the same round dot
POINT_FS = """
#version 330
in float v_alpha;
in vec2 v_corner;
in vec3 v_rgb;
out vec4 f_color;
uniform float u_depth_alpha;   // < 0 the colour pass; else the depth pass's threshold
void main() {
    float a = v_alpha * (1.0 - smoothstep(0.8, 1.0, length(v_corner)));
    if (a <= 0.0 || (u_depth_alpha >= 0.0 && a <= u_depth_alpha)) discard;
    f_color = vec4(v_rgb, a);
}
"""

# the three vertex buffers' layouts, one row per vertex, and the copies':
#   face  — position (3), 4D divisor, uv (2), alpha, face id, weight (the
#           alpha without its depth cue: what an opaque face covers)
#   edge  — end a (3), end b (3), corner (end, side), width (logical px), alpha, rgb (3)
#   point — position (3), corner (2), radius (framebuffer px), alpha, rgb (3)
#   inst  — per copy: centre (2, world), scale, alpha
FACE_FORMAT = "3f 1f 2f 1f 1f 1f"
FACE_ATTRS = ("in_pos", "in_w4", "in_uv", "in_alpha", "in_fid", "in_weight")
LINE_FORMAT = "3f 3f 2f 1f 1f 3f"
POINT_FORMAT = "3f 2f 1f 1f 3f"
INST_FORMAT = "4f/i"

# a point's quad, by its four corners
_POINT_CORNERS = np.array([(-1, -1), (1, -1), (-1, 1), (1, 1)], dtype=np.float32)
# an edge's quad, by its ends' two sides: (end, side)
_EDGE_CORNERS = np.array([(0, 1), (0, -1), (1, 1), (1, -1)], dtype=np.float32)
# a quad's two triangles over its four corners. The strokes and dots are drawn
# through these indices, so a corner two triangles share is transformed once
_QUAD = np.array([0, 1, 2, 1, 3, 2], dtype=np.uint32)


def _quad_indices(n: int) -> np.ndarray:
    """The indices of `n` quads of four vertices each, in order."""
    return (np.arange(n, dtype=np.uint32)[:, None] * 4 + _QUAD).ravel()


def _line_top(lverts: np.ndarray, inst: np.ndarray, wsc: float) -> float:
    """At least the most alpha a fragment of the strokes `lverts` has over the
    copies `inst`: LINE_VS's `v_alpha`, whose sub-pixel width folds into it, at
    the largest and the most opaque copy's (they may be two copies)."""
    scale = 1.0 + wsc * (float(inst[:, 2].max()) - 1.0)
    width, alpha = lverts[::4, 8], lverts[::4, 9]
    return _over(float((alpha * np.minimum(width * scale, 1.0)).max()) * float(inst[:, 3].max()))


def _point_top(pverts: np.ndarray, inst: np.ndarray, wsc: float) -> float:
    """`_line_top` of the dots `pverts`: POINT_VS's `v_alpha`, 0 where every dot
    is under half a pixel across, which POINT_FS discards."""
    scale = 1.0 + wsc * (float(inst[:, 2].max()) - 1.0)
    size, alpha = pverts[::4, 5], pverts[::4, 6]
    # (the shader rounds in float32: a diameter just under a half counts as one)
    across = np.floor(2.0 * size * scale + 0.5 + 1e-3)
    return _over(float((alpha * np.minimum(across, 1.0)).max()) * float(inst[:, 3].max()))


def _over(top: float) -> float:
    """A bound worked out here, kept over what the GPU's float32 makes of it."""
    return top * (1.0 + 1e-4)




# a field's pixels in the shape's frame: through the default eye a unit at
# the origin is SCALE·min(w, h) px, so the field (field.py, laid out in px)
# has one spacing in the world — a cell is field.CELL / SCALE shape radii
# at scale 1 — whatever the eye (`Renderer._copies_of`)
CELL = 0.72 / SCALE


def _samples_of(ctx: moderngl.Context, fbo: moderngl.Framebuffer) -> int:
    """The bound framebuffer's MSAA sample count. moderngl leaves `samples`
    unset on the detected default framebuffer, so the window is asked
    directly (GL_SAMPLES); a framebuffer we made knows its own."""
    if fbo is ctx.screen:
        try:
            from OpenGL import GL

            return int(GL.glGetIntegerv(GL.GL_SAMPLES)) if GL.glGetIntegerv(
                GL.GL_SAMPLE_BUFFERS) else 0
        except Exception:  # noqa: BLE001 — no PyOpenGL: draw without MSAA
            return 0
    return int(fbo.samples or 0)


def _readable_depth(ctx: moderngl.Context, size: tuple[int, int]) -> moderngl.Texture:
    """A depth texture a shader can read as a value: no comparison,
    nearest-sampled (attached, it is an ordinary depth buffer)."""
    t = ctx.depth_texture(size)
    t.compare_func = ""
    t.filter = (moderngl.NEAREST, moderngl.NEAREST)
    t.repeat_x = t.repeat_y = False
    return t


class SceneTarget:
    """The texture the scene is drawn into: RGBA8 at the output's pixel
    size, through an MSAA renderbuffer that resolves into it when the
    output is multisampled. Recreated on resize, DPI change, or a target
    with a different sample count.

    It also has a depth attachment on the framebuffer the scene is
    drawn into — the shape's nearest visible surface (`Renderer._depth_pass`),
    for whatever is drawn after it in the shared camera (the hands).
    Single-sampled it is a depth texture (`depth`), which a depth-aware
    composite can read; multisampled it is a renderbuffer beside the
    colour one (`depth` None: it is resolved when a node needs it)."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.size = (0, 0)
        self.samples = -1
        self.tex: moderngl.Texture | None = None
        self.fbo: moderngl.Framebuffer | None = None      # on the texture
        self._msaa: moderngl.Framebuffer | None = None    # on the renderbuffer, if any
        self.depth: moderngl.Texture | None = None        # single-sampled: the depth
        self._depth_rb = None                             # multisampled: its renderbuffer
        self._color_rb = None                             # …and the colour's, the size of the frame
        # Multisampled, the depth resolved for a node that reads
        # it (`depth_texture`), made on first ask: a depth texture and the
        # framebuffer the blit lands in (a colour renderbuffer beside it,
        # as a blit wants one)
        self._rdepth: moderngl.Texture | None = None
        self._rfbo: moderngl.Framebuffer | None = None
        self._rcol = None

    def ensure(self, size: tuple[int, int], samples: int) -> None:
        if size == self.size and samples == self.samples and self.tex is not None:
            return
        self.release()
        self.size, self.samples = size, samples
        self.tex = self.ctx.texture(size, 4)
        self.tex.repeat_x = self.tex.repeat_y = False
        if samples > 0:
            self.fbo = self.ctx.framebuffer(color_attachments=[self.tex])
            self._color_rb = self.ctx.renderbuffer(size, 4, samples=samples)
            self._depth_rb = self.ctx.depth_renderbuffer(size, samples=samples)
            self._msaa = self.ctx.framebuffer(color_attachments=[self._color_rb],
                                              depth_attachment=self._depth_rb)
        else:
            self.depth = _readable_depth(self.ctx, size)
            self.fbo = self.ctx.framebuffer(color_attachments=[self.tex],
                                            depth_attachment=self.depth)

    @property
    def draw_fbo(self) -> moderngl.Framebuffer:
        return self._msaa if self._msaa is not None else self.fbo

    def resolve(self) -> None:
        """After the scene pass: the multisampled draw into the texture."""
        if self._msaa is not None:
            self.ctx.copy_framebuffer(self.fbo, self._msaa)

    def depth_texture(self) -> moderngl.Texture | None:
        """The scene's depth as a texture a shader reads (for a
        depth-aware composite): the depth attachment itself when single-
        sampled; multisampled, resolved now (one sample per pixel) into a
        texture made on first ask. Call it after the scene pass."""
        if self.tex is None:
            return None
        if self._msaa is None:
            return self.depth
        if getattr(self, "_rdepth", None) is None:
            self._rcol = self.ctx.renderbuffer(self.size, 4)
            self._rdepth = _readable_depth(self.ctx, self.size)
            self._rfbo = self.ctx.framebuffer(color_attachments=[self._rcol],
                                              depth_attachment=self._rdepth)
        self.ctx.copy_framebuffer(self._rfbo, self._msaa)
        return self._rdepth

    def release(self) -> None:
        # getattr: a target from before the depth attachment has none
        for res in (self._msaa, self.fbo, self.tex, getattr(self, "depth", None),
                    getattr(self, "_depth_rb", None), getattr(self, "_color_rb", None),
                    getattr(self, "_rfbo", None), getattr(self, "_rdepth", None),
                    getattr(self, "_rcol", None)):
            if res is not None:
                res.release()
        self._msaa = self.fbo = self.tex = self.depth = self._depth_rb = self._color_rb = None
        self._rfbo = self._rdepth = self._rcol = None
        self.size, self.samples = (0, 0), -1


class CoverTarget:
    """The faces' coverage mask: one channel at the scene's pixel size, 1
    where a face was drawn this frame: the scene's `cover` pin, a mask
    (a cut's, typically); single-sampled — its edge is soft."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.size = (0, 0)
        self.tex: moderngl.Texture | None = None
        self.fbo: moderngl.Framebuffer | None = None

    def ensure(self, size: tuple[int, int]) -> None:
        if size == self.size and self.tex is not None:
            return
        self.release()
        self.size = size
        self.tex = self.ctx.texture(size, 1)
        self.tex.repeat_x = self.tex.repeat_y = False
        self.fbo = self.ctx.framebuffer(color_attachments=[self.tex])

    def release(self) -> None:
        for res in (self.fbo, self.tex):
            if res is not None:
                res.release()
        self.fbo = self.tex = None
        self.size = (0, 0)


class ReliefTarget:
    """The faces' relief, `scene.relief`: at the scene's pixel size, each
    pixel the height of the nearest face toward the eye (`RELIEF_VS`) as
    grey, alpha 1 where a face is and 0 elsewhere; half floats, so a slope
    read off it does not band. Its own depth buffer keeps the nearest face
    of every shape and copy."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.size = (0, 0)
        self.tex: moderngl.Texture | None = None
        self.depth: Any = None
        self.fbo: moderngl.Framebuffer | None = None

    def ensure(self, size: tuple[int, int]) -> None:
        if size == self.size and self.tex is not None:
            return
        self.release()
        self.size = size
        self.tex = self.ctx.texture(size, 4, dtype="f2")
        self.tex.repeat_x = self.tex.repeat_y = False
        self.depth = self.ctx.depth_renderbuffer(size)
        self.fbo = self.ctx.framebuffer(color_attachments=[self.tex], depth_attachment=self.depth)

    def release(self) -> None:
        for res in (self.fbo, self.depth, self.tex):
            if res is not None:
                res.release()
        self.fbo = self.depth = self.tex = None
        self.size = (0, 0)


class PosedShape:
    """The shape posed for a frame (`Renderer.pose_shape`):
    what the CPU makes of it once — the shape node (`name`), the view state
    and size it was made at,
    its `shapeframe` frame (the 4D turn and the projection to 3D), its pose
    as the world transform (`model`, the world's offset `off` on it), its
    depth cue's ends and its stroke weights, and the faces', edges' and
    points' vertices, painter-sorted (None: not drawn), a face's with the
    most alpha a fragment of it can have — none of it any eye's or any copy's. Each
    scene that sees it draws it through its own camera, with the copies it
    is handed (`Renderer.draw_posed`)."""

    def __init__(self, *, s, w: int, h: int, dpr: float, sf, model: np.ndarray,
                 off, t_m: float, name: str = SHAPE):
        self.s, self.w, self.h, self.dpr, self.sf = s, w, h, dpr, sf
        self.name = name                 # the shape node it is (its state's id)
        self.model, self.off, self.t_m = model, off, t_m
        self.near = self.span = self.dens = self.wscale = 0.0
        self.wsc = 0.0
        self.heavy = False
        self.fverts: np.ndarray | None = None
        # the hand-off this pose stepped, when its faces' coverage is wanted
        # (`FaceIds`): (its key on the renderer, how many faces)
        self.face_ids: tuple[object, int] | None = None
        self.lverts: np.ndarray | None = None
        self.pverts: np.ndarray | None = None
        self.f_top = 0.0


class ScenePass:
    """One scene's renderer state (each scene is a camera onto the one
    world, so each has its own): its `SceneTarget` and its
    faces' `CoverTarget`; what each shape's draw leaves for the cover
    (`covers`: one draw of its faces each, its own vertices, copies and
    camera; `face_verts` and `copies`, their totals; `mats`, the camera the
    last drew in); what the shape being drawn hands the pass (`pic`, its
    face input 1's picture, `pics_more` inputs 2 to 4's, `face_table`,
    `face_layer`, `face_plain`, `face_pattern`: `graph.Shape.prepare`, each
    shape its own); its `ground` (the
    `scene_ground`, 0 laid over another picture) and its `camera` (the
    `view.CameraState` its scene is seen through, `graph.Frame.camera_of`;
    None before its scene first ran, and on the renderer's own pass:
    `Renderer.camera_now`). `Renderer.scene_pass` makes one current; the
    renderer's `scene`, `cover`, `_face_verts` … are the current one's
    fields. Every scene's pass is its own, by its name; the renderer's own
    pass, current outside any scene's run, is none of them (a standalone
    draw's, a thumbnail's)."""

    def __init__(self, ctx: moderngl.Context, target: SceneTarget | None = None,
                 cover: CoverTarget | None = None):
        self.target = target if target is not None else SceneTarget(ctx)
        self.cover = cover if cover is not None else CoverTarget(ctx)
        self.relief = ReliefTarget(ctx)
        self.face_verts = 0            # face vertices its shapes' faces drew (one copy each)
        self.copies = 0                # copies its shapes drew
        self.mats = (b"", b"")         # the camera the last shape was drawn in (u_vp, u_model)
        # each shape's faces drawn again into the cover, in draw order: each
        # is handed the renderer (none holds it, so a pass and its renderer
        # make no cycle and go when the last reference does), and drawn into
        # the relief with `relief=True`
        self.covers: tuple[Callable[[Any], None], ...] = ()
        self.pic: moderngl.Texture | None = None
        # face inputs 2 … 4's pictures (each None: none this frame), and the
        # shape's face table (`nodespec.face_input`; empty: every face input 1)
        self.pics_more: tuple = ()
        self.face_table: tuple[int, ...] = ()
        self.face_layer: Any = False
        self.face_plain = False
        self.face_pattern: Any = False
        self.ground: float | None = None
        self.camera: Any = None

    def release(self) -> None:
        self.target.release()
        self.cover.release()
        self.relief.release()


def _on_pass(name: str, doc: str) -> property:
    """A renderer field that is the current scene pass's (`ScenePass`)."""
    def get(self):
        return getattr(self.scene_pass_now(), name)

    def put(self, value) -> None:
        setattr(self.scene_pass_now(), name, value)

    def forget(self) -> None:
        # (a field let go is its fresh pass's: a renderer from before it)
        setattr(self.scene_pass_now(), name, _PASS_FRESH.get(name))
    return property(get, put, forget, doc=doc)


# a fresh pass's face state, what a field deleted reads as (`_on_pass`)
_PASS_FRESH = {"face_verts": 0, "copies": 0, "mats": (b"", b""), "covers": (),
               "pic": None, "pics_more": (), "face_table": (), "face_layer": False, "face_plain": False,
               "face_pattern": False, "ground": None, "camera": None}


class DelayPair:
    """One delay's two pictures: `read`, last frame's
    (what `graph.Delay` shows), and `write`, this frame's (what
    `graph.DelayWrite` paints into) — each (texture, framebuffer), RGBA
    half-float (an 8-bit feedback with a decay below 1 sticks and never
    fades), LINEAR, clamped, cleared to transparent black when made. Two
    distinct textures always: no pass reads what it writes.

    `turn()`, once a frame before the graph runs (`Renderer._turn_delays`):
    a pair written last frame swaps its sides and holds a frame; one not
    written holds nothing (strict z⁻¹). `idle` counts the frames no graph
    has held its delay: released at `SIZED_KEEP_FRAMES`."""

    def __init__(self) -> None:
        self.read: tuple[moderngl.Texture, moderngl.Framebuffer] | None = None
        self.write: tuple[moderngl.Texture, moderngl.Framebuffer] | None = None
        self.holds = False
        self.wrote = False
        self.idle = 0
        # the delay's rate (`graph.delay_due`): `kept` — the write skipped
        # this frame, so the read side stays as it is; `holds_any` — a picture
        # has been taken; `since` — frames since one; `cell` — the clock grid
        # cell of the last
        self.kept = False
        self.holds_any = False
        self.since = 0
        self.cell: Any = None
        self.phase = 0.0                # Hz: cycles run, advanced by dt × the rate now
        self.last_t: float | None = None
        # The pictures it took, kept for a reader of its stack
        # (`stack.DelayStack`), made on a reader's first ask
        # (`Renderer.delay_stack`), else None
        self.stack = None

    def target(self, ctx: moderngl.Context, size: tuple[int, int]) -> moderngl.Framebuffer:
        """The write side at `size`: made again only when missing or of
        another size (the read side is left alone, so the next
        frame still reads the frame before, at its old size)."""
        size = (int(size[0]), int(size[1]))
        if self.write is not None and tuple(self.write[0].size) == size:
            return self.write[1]
        self._free(self.write)
        self.write = None
        tex = ctx.texture(size, 4, dtype="f2")
        try:
            tex.repeat_x = tex.repeat_y = False
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            fbo = ctx.framebuffer(color_attachments=[tex])
        except Exception:
            tex.release()
            raise
        fbo.clear(0.0, 0.0, 0.0, 0.0)
        self.write = (tex, fbo)
        return fbo

    def turn(self) -> None:
        if self.wrote:
            self.read, self.write = self.write, self.read
            self.holds = True
        elif self.kept and self.holds:
            pass                        # a frame between two pictures: still holds the last
        else:
            self.holds = False
            self.holds_any = False      # (an input that read nothing: the next frame takes afresh)
        self.wrote = self.kept = False

    @staticmethod
    def _free(side) -> None:
        if side is not None:
            for res in (side[1], side[0]):
                res.release()

    def release(self) -> None:
        self._free(self.read)
        self._free(self.write)
        self.read = self.write = None
        self.holds = self.wrote = self.kept = self.holds_any = False
        self.cell = self.last_t = None
        self.phase = 0.0
        stack = getattr(self, "stack", None)
        if stack is not None:
            stack.release()
            self.stack = None


class FaceTarget:
    """The picture the faces show while something other than the pattern
    is wired into them (`shape.faces`), or the
    pattern's own picture for a consumer that binds one
    (`Renderer._pattern_picture`): one RGBA8 texture, FACE_PIC square,
    premultiplied with alpha as the face's intensity, mipmapped — per face
    it lands on a face a hundred or so pixels across. Made on first use,
    never resized."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.tex: moderngl.Texture | None = None
        self.fbo: moderngl.Framebuffer | None = None

    def ensure(self) -> None:
        if self.tex is not None:
            return
        tex = self.ctx.texture((FACE_PIC, FACE_PIC), 4)
        try:
            tex.repeat_x = tex.repeat_y = False
            tex.build_mipmaps()
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            fbo = self.ctx.framebuffer(color_attachments=[tex])
        except Exception:
            tex.release()
            raise
        self.tex, self.fbo = tex, fbo

    def release(self) -> None:
        for res in (self.fbo, self.tex):
            if res is not None:
                res.release()
        self.fbo = self.tex = None


class FaceTargets:
    """A `FaceTarget` per node, by its id (`shape.2`'s faces' picture,
    `pattern.1`'s picture): made on a node's first ask, let go with its node
    (`keep`)."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.of: dict[str, FaceTarget] = {}

    def __getitem__(self, name: str) -> FaceTarget:
        got = self.of.get(name)
        if got is None:
            got = self.of[name] = FaceTarget(self.ctx)
        return got

    def keep(self, names: Iterable[str]) -> None:
        """Every target but `names`' let go."""
        names = set(names)
        for name in [n for n in self.of if n not in names]:
            self.of.pop(name).release()

    def release(self) -> None:
        self.keep(())


class PassTimer:
    """GPU time per node of the render graph: a ``ctx.query(time=True)``
    around each node's work, read
    back `LAG` frames later so the CPU does not wait on the GPU for a
    result, and kept as a rolling median over the last `WINDOW` frames in
    ms (`medians`), in the graph's order.

    `end_frame(names)` takes the frame's node names (`Graph.timed`): a
    node that ran more than once (a composite painted for two ends)
    is summed into its frame's total; one that did not run counts 0 that
    frame; a name no longer in the graph (an output closed, a node
    unwired) drops out of the medians. Time queries never
    nest (GL allows one active per target), so the nodes are timed side
    by side, never one inside another.

    A context with no timer queries (`ctx.query(time=True)` raises) leaves
    `on` false and `note` saying why; `time` is then a no-op and the frame
    is drawn as without it. A query that fails mid-run turns the timer off
    the same way: timing never costs a frame."""

    LAG = 3          # frames between a query's end and its read
    WINDOW = 60      # frames in the rolling median
    SHOWN_EVERY = 15    # frames read back between two makings of what `shown` says

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.on = False
        self.note = ""
        self._free: list = []
        self._frame: list[tuple[str, object]] = []          # this frame's (node, query)
        # frames ended, not yet read: (the frame's node names, its queries)
        self._pending: list[tuple[list[str], list[tuple[str, object]]]] = []
        self._ms: dict[str, list[float]] = {}
        self._read = 0                                      # frames read back
        self._shown: tuple[int, dict[str, float]] = (0, {})     # `_read` when made, the medians
        # Every name that asks this frame, while GRAPH's **gpu cost**
        # chip is lit (`Renderer._draw_frame` sets it); None, nothing noted
        self.watch: set[str] | None = None
        try:
            q = ctx.query(time=True)
            with q:
                pass
            # reading it back syncs with the GPU once, per Renderer: the
            # price of knowing the context really has timer queries
            _ = q.elapsed
            self._free.append(q)
            self.on = True
        except Exception as e:  # noqa: BLE001 — no timer queries on this context
            self.note = f"no GPU timer queries on this context ({type(e).__name__})"

    def _off(self, e: Exception) -> None:
        """Timing off for good: the note, and every query freed. A query
        still active (begun, its pass running) is ended by its `_Timed`
        first, so only the rest are released here."""
        self.on = False
        self.note = f"GPU timing off: {type(e).__name__}: {e}"[:120]
        held = [q for _, q in self._frame] + [q for _, f in self._pending for _, q in f]
        self._frame, self._pending = [], []
        for q in held + self._free:
            try:
                q.release()
            except Exception:  # noqa: BLE001, S110 — a stand-in or a lost context: nothing to free
                pass
        self._free = []

    def time(self, name: str) -> _Timed:
        """``with timer.time("scene"):`` — the node's GPU time, this frame.
        Inside another node's query (a delay's write painting an
        effect, which times its own pass) it is a no-op — GL allows one
        active per target, so the outer line holds the inner's time.

        While `watch` holds a set (GRAPH's **gpu cost** chip lit),
        every name that asks is noted in it, timed or not — a pass inside
        another's query ran too — so the chip knows what ran this frame,
        not only what the timer lists (a segment switched off asks nothing)."""
        watch = getattr(self, "watch", None)
        if watch is not None:
            watch.add(name)
        if not self.on or getattr(self, "_active", False):
            return _Timed(None)
        try:
            q = self._free.pop() if self._free else self.ctx.query(time=True)
        except Exception as e:  # noqa: BLE001 — a driver that runs out: timing off
            self._off(e)
            return _Timed(None)
        self._frame.append((name, q))
        return _Timed(q, self)

    def end_frame(self, names: tuple[str, ...] | list[str] = ()) -> None:
        """Once a frame, after the last node: this frame's queries wait;
        the frame `LAG` frames back is read into the medians. `names` are
        this frame's nodes in order: the lines the medians keep."""
        if not self.on:
            return
        self._pending.append((list(names), self._frame))
        self._frame = []
        while len(self._pending) > self.LAG:
            names, done = self._pending.pop(0)
            totals = dict.fromkeys(names, 0.0)
            try:
                for name, q in done:
                    # blocks if the result is still not there LAG frames on
                    # (moderngl has no availability query to ask first)
                    totals[name] = totals.get(name, 0.0) + q.elapsed / 1e6
                    self._free.append(q)
            except Exception as e:  # noqa: BLE001 — a read that fails: timing off
                self._off(e)
                return
            ms_by: dict[str, list[float]] = {}
            for name, ms in totals.items():
                window = ms_by[name] = self._ms.get(name, [])
                window.append(ms)
                del window[:-self.WINDOW]
            self._ms = ms_by             # that frame's nodes, in its order
            self._read += 1

    def medians(self) -> dict[str, float]:
        """Node → median ms over the window, in the graph's order; empty
        until the first frame has been read back, and with no timer."""
        return {name: float(np.median(w)) for name, w in self._ms.items() if w}

    def shown(self) -> dict[str, float]:
        """`medians` for a page to show every frame: made again once
        `SHOWN_EVERY` more frames are read back, and at once when the nodes
        or their order change. A dict given out is never changed after."""
        at, said = self._shown
        if self._read - at >= self.SHOWN_EVERY or list(said) != list(self._ms):
            said = self.medians()
            self._shown = (self._read, said)
        return said


def gpu_made(graph: Graph, frame: Frame, asked) -> dict:
    """The read side of the timer for GRAPH's **gpu cost** chip:
    which of the frame's nodes made something, from what the frame did.
    `asked` is every name that asked the timer for a query this frame
    (`PassTimer.watch`): a node that ran a pass. Nothing is timed, drawn or
    read back here.

    - ``gpu_ran``: the nodes that ran a pass this frame: their medians are
      their cost;
    - ``gpu_free``: the nodes the frame ran with no pass of their own (a
      switch, a delay's read, the pattern, a see-through geometry —
      `Graph.timed` does not list them): their time is their consumer's, so
      they are neither a cost nor "made nothing";
    - ``gpu_built``: every node of the frame's graph. A canvas node in none
      of these was not built (unreached); one built but in neither
      of the first two made nothing this frame — an effect switched off, a
      segment switched off, a branch behind a switch's unpicked input;
    - ``gpu_owner``: a pass timed under a name of its own that no canvas
      node carries → the node it belongs to: a delay's write → its delay. The page adds its time to its
      owner's.

    Empty sets when the frame's picks cannot be read (a frame that failed
    before its graph ran): the chip then marks nothing as made."""
    owner: dict[str, str] = {}
    for node in graph.order:
        own = getattr(node, "delay", None) if isinstance(node, DelayWrite) else None
        if isinstance(own, str) and own != node.name:
            owner[node.name] = own
    try:
        pulled = graph.pulled(frame)
        listed = set(graph.timed)
    except Exception:  # noqa: BLE001 — a frame that failed: nothing said
        return {"gpu_ran": frozenset(), "gpu_free": frozenset(), "gpu_built": frozenset(),
                "gpu_owner": owner}
    asked = set(asked)
    ran: set[str] = set()
    free: set[str] = set()
    for node in graph.order:
        if node.name not in pulled and (node.MAKES or isinstance(node, Effect)):
            continue                                # (`evaluate` skips it)
        if node.name in asked:
            ran.add(node.name)
        elif node.name not in listed and not isinstance(node, Effect):
            free.add(node.name)                     # (no pass of its own)
    # an owner whose pass ran made something, though it times nothing itself
    ran |= {owner[n] for n in ran if n in owner}
    return {"gpu_ran": frozenset(ran), "gpu_free": frozenset(free - ran),
            "gpu_built": frozenset(n.name for n in graph.order), "gpu_owner": owner}


class _Timed:
    """One node's query as a context manager; nothing with no query. A
    query whose begin or end raises turns the timer off, never the frame."""

    __slots__ = ("began", "q", "timer")

    def __init__(self, q, timer: PassTimer | None = None):
        self.q, self.timer, self.began = q, timer, False

    def __enter__(self) -> Self:
        if self.q is not None:
            try:
                self.q.__enter__()
                self.began = True
                self.timer._active = True        # (no query inside it)
            except Exception as e:  # noqa: BLE001 — timing never costs a frame
                self.timer._off(e)
        return self

    def __exit__(self, *exc) -> bool:
        if self.began:
            self.timer._active = False
            try:
                self.q.__exit__(None, None, None)
            except Exception as e:  # noqa: BLE001 — timing never costs a frame
                self.timer._off(e)
        return False


def _flush() -> None:
    """glFlush in the current context (the render context, at the end of a
    frame); best-effort — a thumbnail late by a frame costs nothing."""
    try:
        from OpenGL import GL

        GL.glFlush()
    except Exception:  # noqa: BLE001, S110 — no PyOpenGL, or no current context
        pass


def thumb_source(frame: Frame, name: str, how: str,
                 pulled: frozenset[str] | None = None) -> moderngl.Texture | None:
    """The picture node `name`'s thumbnail is copied from, this frame
    (`how` is `graphview.THUMBS`' word for its kind) — or None:
    it made nothing this frame (no such node built, not pulled behind a
    switch, reading nothing, a hands guide with no hand drawn).

    - ``picture``: a node whose output is a picture, asked for it
      (`graph.picture`: the texture it made, else painted once into a
      frame texture of its own);
    - ``scene``: a geometry (the shape, a cloud, a hands node, an instancing
      node): the picture of the first scene that draws it, itself or
      through an instancing node (the page draws it faint);
    - ``window``: an output after the first: its presenter's picture (the
      `Handoff`'s frame, a texture of this context: no readback), or a
      publish-only output's own target; output 1 is the page's `Preview`,
      never asked here;
    - ``mask``: a matte or a segment (SM3): the mask this frame already
      made, at its own size (`graph.mask_made`), else None: a thumbnail
      never makes one. The caller reads it as a mask (`PreviewTextures.put`);
    - ``card``: an effect whose thumbnail is switched to the test card
      (`card_through`): never the frame's picture, and nothing of the
      frame is pulled for it;
    - ``unwired``: an effect whose picture reaches no
      output, so the frame never built it (`graph.reaches`): its real input
      put through it at a thumbnail's size when the frame made that input,
      else the test card (`unwired_through`). An unbuilt effect asked for
      ``card`` gets the card the same way."""
    g = frame.graph
    node = g.nodes.get(name) if g is not None else None
    if how in ("card", UNWIRED_PIC) and node is None:
        return unwired_through(frame, name, pulled, card=how == "card")
    if node is None:
        return None
    if how == "window":
        if not isinstance(node, Output) or not 0 < node.index < len(frame.views):
            return None
        v = frame.views[node.index]
        if v.handoff is not None:
            return v.handoff.frame
        own = getattr(v.target, "color_attachments", None) if v.target is not None else None
        return own[0] if own and isinstance(own[0], moderngl.Texture) else None
    if how == "mask":
        return mask_made(node, frame)
    if how == "card":
        return card_through(frame, node)
    if how == "scene":
        scene = next((n for n in g.order if isinstance(n, Scene)
                      and any(x is node or (isinstance(x, Instances)
                                            and x.inputs.get("geometry") is node)
                              for x in n.inputs.values())), None)
        if scene is None:
            return None
        node = scene
    if getattr(node, "OUTPUT", None) == FIELD:
        return _field_thumb(frame, node)
    if getattr(node, "OUTPUT", None) != IMAGE:
        return None
    # (every kind — a composite, a delay, a resize, a copy behind a
    # switch's unpicked input made nothing this frame, and painting it would
    # pull its inputs: the gated effects, the unpicked channels read and
    # uploaded). First, before `reads`, which reads a channel)
    if pulled is not None and node.name not in pulled:
        return None
    if not node.reads(frame):
        return None
    return picture(frame, node)


def _field_thumb(frame: Frame, node) -> moderngl.Texture | None:
    """A field node's thumbnail — the field this frame already
    made, shown grey (`FxChain.show_field`) into a frame texture of its own;
    None when the frame made none (a thumbnail never makes a field, as it
    never makes a mask)."""
    made = frame.data.get(node.name + getattr(node, "MADE", "#field"))
    if made is None:
        return None
    tex, fbo = frame.r._frame_target(frame.key(node.name + "#thumb"), frame.size)
    fbo.viewport = (0, 0, *frame.size)
    frame.r.fx.show_field(made, fbo, gain=_thumb_gain(frame, node.name, made))
    return tex


FIELD_RANGE_EVERY = 30      # frames between a field thumbnail's measures of its range
FIELD_RANGE_LAG = 8         # frames a measure's copy is left before it is read


def _thumb_gain(frame: Frame, name: str, made: moderngl.Texture) -> float:
    """A field thumbnail's gain: 1 over the field's largest magnitude
    (`FxChain.field_range_begin`), so its shape fills the grey whatever its
    scale — measured every `FIELD_RANGE_EVERY` frames; between, the last
    measure. The GPU packs the reduction into a late read (`gpu.LateRead`),
    asked for `FIELD_RANGE_LAG` frames on and on each frame after until its
    fence says the GPU has finished: a read straight after waits for the
    GPU's whole queue, 100 ms and more on a loaded frame. 1 until the first
    measure is read, and for an empty field; within 1/64 … 4096.

    The count is of frames (`Renderer._thumbnails` adds one a frame), not of
    thumbnails: counted per thumbnail, seven field nodes measured each other
    every four frames between them. Counted per frame, the fields first seen
    together are measured together."""
    keep = frame.r.__dict__.setdefault("_field_gains", {})
    n = frame.r.__dict__.get("_thumb_frames", 0)
    fx = frame.r.fx
    st = keep.get(name)
    if st is None:
        if len(keep) >= FIELD_GAINS_KEPT:
            old = keep.pop(next(iter(keep)))
            old["late"].release()
        st = keep[name] = {"gain": 1.0, "at": None, "issued": None, "late": fx.field_range_reader()}
    if st["issued"] is not None and n - st["issued"] >= FIELD_RANGE_LAG:
        m = fx.field_range_end(st["late"])
        if m is not None:
            st["gain"] = 1.0 if m <= 0.0 else min(max(1.0 / m, 1.0 / 64.0), 4096.0)
            st["issued"] = None
    if st["issued"] is None and (st["at"] is None or n - st["at"] >= FIELD_RANGE_EVERY):
        fx.field_range_begin(made, st["late"])
        st["issued"] = st["at"] = n
    return st["gain"]


FIELD_GAINS_KEPT = 64       # field thumbnails' measures kept (a late read each)


# the card is put through an effect at twice a thumbnail's size, so the
# thumbnail's own downsample smooths what the pass made
CARD_PX = 2 * THUMB_PX


def card_through(frame: Frame, node) -> moderngl.Texture | None:
    """The test card put through effect node `node`, as a small texture: what
    its thumbnail shows while switched to the card (`graphview.CARD_PIC`).

    The card is the `testcard` effect file's picture at the frame's size
    (`Renderer.card`: its knobs are the graph's Test card's when it holds
    one, else the file's defaults), so the pass is told the frame's size and a knob
    in px — a cell, a split — is as big against the card as against the
    picture. The pass runs once more for this, into a thumbnail-sized
    texture, with the effect's values and clocks as the frame left them;
    nothing of the frame is read, pulled or changed, and the outputs never
    see the card. An effect that is off shows the card as it is, as it
    passes its picture through. Its `aux` reads nothing here: what an aux
    adds is the graph's, not the effect's own. None for a node that is no
    effect, or with no `testcard` file to draw."""
    r = frame.r
    name = getattr(node, "effect", None)
    chain = r.fx
    if name is None or name not in chain.state.specs:
        return None
    card = r.card(frame.size, frame.t)
    if card is None:
        return None
    if not chain.state.live(name) or not chain.ready(name):
        return card
    tex, fbo = r.card_out(thumb_size(frame.size, CARD_PX))
    chain.run_one(name, card, fbo, frame.t, opaque=1)
    return tex


UNWIRED_PIC = "unwired"     # `graphview.UNWIRED_PIC`, the page's word (render imports no graphview)
# The unwired effects' thumbnails made at a frame's end at most (one
# small pass each, round robin: the rest keep their last, `PreviewTextures.shade`)
UNWIRED_PER_FRAME = 4


def unwired_through(frame: Frame, name: str, pulled: frozenset[str] | None = None,
                    card: bool = False) -> moderngl.Texture | None:
    """The thumbnail of effect (or its slot) `name`, which the frame did
    not build because its picture reaches no output (`graph.reaches`): its input put through it, at a thumbnail's size (`CARD_PX`), with
    its values and clocks as the frame left them.

    The input is the picture wired into its `image` when the frame made
    that node this frame (`Node.image`: nothing is painted or pulled for
    it), else — no wire, an input that is itself unreached, or `card` — the
    test card (`Renderer.card`, told the frame's size as `card_through`
    is). An effect that is off shows its input as it is. The pass runs once
    more, into the renderer's own small texture, at the frame's end: nothing
    of the frame is changed, nothing reaches an output, and the node stays
    unbuilt. None for a name that is no effect the state holds."""
    r = frame.r
    wiring = getattr(r, "wiring", None)
    effect = effect_of(name)              # (a slot runs its effect)
    chain = r.fx
    if effect not in chain.state.specs:
        return None
    src, res = None, None
    if not card:
        feed = next((w.src for w in (getattr(wiring, "wires", None) or ())
                     if w.node == name and w.port == "image"), None)
        g = frame.graph
        node = g.nodes.get(feed) if g is not None and feed else None
        if node is not None and (pulled is None or feed in pulled):
            src = node.image(frame)
    if src is None:
        src, res = r.card(frame.size, frame.t), frame.size
        if src is None:
            return None
    if not chain.state.live(effect) or not chain.ready(effect):
        return src
    tex, fbo = r.card_out(thumb_size(res or tuple(src.size), CARD_PX))
    chain.run_one(effect, src, fbo, frame.t, opaque=1, res=res)
    return tex


class Renderer:
    # The one tempo clock (`tempo.Clock`), set by the app; None headless
    tempo: Any = None

    # the current scene pass's (`ScenePass`, `scene_pass`) —
    # the renderer's own outside any scene's run
    scene = _on_pass("target", "The current scene's target (`SceneTarget`).")
    cover = _on_pass("cover", "The current scene's faces' coverage mask (`CoverTarget`).")
    relief = _on_pass("relief", "The current scene's faces' relief (`ReliefTarget`).")
    _face_verts = _on_pass("face_verts", "Face vertices the current scene's pass drew.")
    _copies = _on_pass("copies", "Copies the current scene's pass drew.")
    _scene_mats = _on_pass("mats", "The camera the current scene's faces were drawn in.")
    _covers = _on_pass("covers", "Each shape's faces' cover draw, the current scene's.")
    _pic = _on_pass("pic", "The faces' picture handed to the current scene's pass.")
    _pics_more = _on_pass("pics_more", "Face inputs 2 … 4's pictures handed to that pass.")
    _face_table = _on_pass("face_table", "The face table of the shape drawn now.")
    _face_layer = _on_pass("face_layer", "The pattern's layer the current scene's pass reads.")
    _face_plain = _on_pass("face_plain", "The faces plain in the current scene's pass.")
    _face_pattern = _on_pass("face_pattern", "The pattern node the faces drawn now read.")
    scene_ground = _on_pass("ground", "The current scene's ground alpha (None: bg_alpha).")

    def __init__(self, ctx: moderngl.Context, fx: FxState | None = None):
        self.ctx = ctx
        # the renderer's own pass, current outside any scene's run, and one
        # pass a scene, by its name
        self._own = self._pass = ScenePass(ctx)
        self._passes: dict[str, ScenePass] = {}
        # clear alpha: 1 is the opaque black ground; overlay mode lowers it
        # so whatever is behind the window shows through (overlay.py)
        self.bg_alpha = 1.0
        # overlay mode's cut-through (output 1's `output.1.cut_through`,
        # handed over each frame by app._draw_render): the faces lower the
        # see-through ground's alpha
        self.cut_through = True
        # the master dim (overlay.Output.dim, handed over each frame by
        # app.frame): 1 is the frame as drawn, 0 is black. Its program is
        # built on first use (dim_pass); dim_error says why it could not be
        self.dim = 1.0
        self.dim_error = ""
        # the render cap (overlay.Output.max_frame, output.render, handed
        # over each frame by app.frame): the frame fits inside it; None, no
        # cap — the frame is output 1's framebuffer, as before
        self.max_frame: tuple[int, int] | None = None
        self._dim_prog: moderngl.Program | None = None
        self._dim_vao: moderngl.VertexArray | None = None
        # the deck fade's pass (`mix_pass`), likewise
        self._mix_prog: moderngl.Program | None = None
        self._mix_vao: moderngl.VertexArray | None = None
        self.mix_error = ""
        # the blank texture takes the sampler units before the scene pass,
        # so a scene texture is never bound while it is the render target
        # (each scene's its pass's: `scene_pass_of(name).target`). Past
        # frames are a delay's (`delay_stack`); the dream is an effect file
        # (its worker hangs on `fx.dream_source`, app.py)
        self.fx = FxChain(ctx, fx)      # every effect node's programs and textures
        # each shape's faces' picture while something other than the
        # pattern is wired into them (`shape.<n>.faces`, painted by the
        # graph at FACE_PIC², `graph.Shape.prepare`), and each pattern
        # node's picture, by node id. Nothing is allocated until then.
        # face_error says why one could not be made (those faces are then
        # drawn as unwired); _pic is the picture the shape being drawn
        # hands its scene's pass, _face_layer what its pattern's media layer
        # reads (False: no frame running — the wiring's channel,
        # `_face_media`), _face_pattern the pattern node its faces read
        # (None none; False outside a frame: `PATTERN`)
        self.face_pics = FaceTargets(ctx)
        self.pattern_pics = FaceTargets(ctx)
        self.face_error = ""
        self._pic = None
        self._face_layer = False
        self._face_pattern = False
        # The faces plain — `shape.<n>.faces` unwired, no pattern drawn
        # (`graph.Shape.prepare`; False outside a frame)
        self._face_plain = False
        # The routing table the guides light rows from (the deck's), and
        # where each hands node's tracker is found (`hands_tracker`): the
        # device registry (`DeviceRegistry.hands_tracker`), or one tracker
        # standing for the room's only one (`ghost.OneTracker`); None, none
        self.hands_devices: Any = None
        self.hands_router = None
        # The outputs. A picture with more than one consumer (or
        # one not drawn here) ends in a frame texture, one per end (keyed by the end's
        # name), made on first use; the program that
        # shows one on an output, too. `stats` is what the last frame ran
        self._frames: dict[str, tuple[moderngl.Texture, moderngl.Framebuffer]] = {}
        self._show_prog: moderngl.Program | None = None
        self._show_vao: moderngl.VertexArray | None = None
        # The program a Composite node lays a layer with, on
        # first use; and the wiring the frame is built from: the empty frame (black) until a loadable patch's graph lands one
        self._lay_prog: moderngl.Program | None = None
        self._lay_vao: moderngl.VertexArray | None = None
        self.wiring = EMPTY
        # the loaded patch's hands overlay composites, asked each frame
        # (`GraphSection.attach` sets it; None: the wiring's own)
        self.overlays_of: Callable[[], frozenset[str]] | None = None
        # What the point-cloud nodes read — the device
        # registry (app hands it over; duck-typed: `clouds` and its
        # devices' kinds). None: no cloud is drawn
        self.cloud_source = None
        # The poi: its state (`poi.PoiState`, handed over by app),
        # whose handle, string and weight the guide draws over each output
        # that shows the hands (`poi_guide.PoiGuide`, made on first use).
        # None: nothing is drawn
        self.poi_source = None
        self.poi_guide = None
        # the registry of the deck this renderer draws (`Deck.build`); None: no deck
        self.deck_reg = None
        # Whoever holds the meta controller's own wires (the loaded patch,
        # `loadable.LoadedPatch`, by `Deck`); None: every bus cable standing
        self.bus_source = None
        # Every hands node's state, by its id (`hands.1`, `hands.2`
        # …): the node store's, handed over by whoever declared their params
        # (the loadable patch's graph section, `loadable.GraphSection`); their
        # Ghosts, made on first use (`ghost_of`)
        self.ghost_states: dict[str, GhostState] = {}
        self._ghosts: dict[str, Ghost] = {}
        # The cloud nodes' GL (`graph._CloudGL`), made on first
        # draw; the getattr guards stay for a hot-reloaded renderer
        self._cloud_gl = None
        self.stats: dict = {"ends": [], "chain_runs": 0, "direct": True}
        # GPU time per node, `stats["gpu_ms"]` (the SYSTEM page)
        self.timer = PassTimer(ctx)
        # The render graph for the last frame's views, reused
        # while their count and the wiring do not change (graph.graph_key)
        self._graph: Graph | None = None
        # (the cover, `_face_verts`, `_copies`, `_scene_mats`: the current
        # scene pass's, `ScenePass`)
        # the shape posed this frame whose vertices the scene buffers hold
        # (`draw_posed` uploads each pose once, however many scenes draw it)
        self._in_bufs = None
        self._blank = ctx.texture((1, 1), 4)
        self._lbuf = ctx.buffer(reserve=1200 * 4 * 13 * 4, dynamic=True)
        self._pbuf = ctx.buffer(reserve=600 * 4 * 10 * 4, dynamic=True)
        # the strokes' and the dots' quads (`_quad_indices`), as many as either
        # has needed: one index buffer for both
        self._qbuf = ctx.buffer(_quad_indices(1200).tobytes(), dynamic=True)
        self._fbuf = ctx.buffer(reserve=2160 * 3 * 9 * 4, dynamic=True)
        self._ibuf = ctx.buffer(reserve=MAX_INSTANCES * 4 * 4, dynamic=True)   # the copies
        self._build_wire_programs()
        # the media channels (media/channels.MediaState): app.main
        # hands the app's own; None draws no media anywhere. Their textures
        # (`media_tex.MediaTextures`) and the fit pass's program are made on
        # first use; `_media_now` is what this frame read and fitted, so a
        # channel is read (a Syphon feed's `gl_poll`) and fitted once a frame
        # however many nodes read it. `scene_ground`: the alpha the scene
        # clears to while a scene node says so (0 laid over a picture), None
        # the window's ground
        self.media = None
        self.media_tex: MediaTextures | None = None
        self._media_now: dict = {}
        self._fit_prog: moderngl.Program | None = None
        self._fit_vao: moderngl.VertexArray | None = None
        self.scene_ground = None
        # What the MEDIA page shows — the channels whose live
        # picture it draws (`media_watch`, read once at the end of the next
        # frame, `_for_the_panel`) and its thumbnails (`ui_upload`)
        self.media_watch: set[str] = set()
        self.ui_tex: UiTextures | None = None
        # A snapshot of this deck's picture, for a patch's thumbnail: the
        # readback its host shares between the decks (`shot`), and the keys
        # asked for and not yet started (`want_shot`, `_snapshot`)
        self.shot: Any = None
        self.shot_wants: list = []
        self.shot_error = ""
        # The GRAPH page's thumbnails — the nodes it has on
        # screen (`PreviewTextures.want`), copied at the end of the next
        # frame (`_thumbnails`) from that frame (`_thumb_frame`, held only
        # until then)
        self.thumbs = PreviewTextures(ctx)
        self._thumb_frame: Frame | None = None
        # the test card at the frame's size (`card`), what it was drawn
        # from, and the small textures the card is put through an effect
        # into (`card_out`), by size
        self._card: tuple | None = None
        self._card_key: tuple | None = None
        self._card_fx: FxChain | None = None     # the card's own chain, over the file
        self._card_outs: dict[tuple[int, int], tuple] = {}
        self._view_now: ViewState | None = None    # the frame's (`_draw_frame`)
        # face program is assembled around the user-editable patterns.glsl
        self.pattern_error = ""
        self._face_prog: moderngl.Program | None = None
        self._fvao: moderngl.VertexArray | None = None
        self._seed_prog: moderngl.Program | None = None    # the face picture's first pass
        self._seed_vao: moderngl.VertexArray | None = None
        self._patterns_mtime = (0.0, 0.0)   # (patterns.glsl, _common.glsl)
        self._reload_check = 0
        self._t0 = time.perf_counter()   # the one wall clock: patterns, copies, effects
        # the lanes of the analyzer the desk controls, normalized, set by the app
        # each frame (app._bands):
        # render input for the patterns that draw the bands (u_levels)
        self.bands: tuple[float, ...] = ()
        # the world objects (world.World), set by the app: each geometry is
        # drawn where it places it (`World.placed`). Read only; None (a
        # renderer of a test, a host with no world): no offset
        self.world: Any = None
        # each pattern node's clock (_pattern_clock): its value and the wall
        # time it was last moved to
        self._ptime: dict[str | None, tuple[float, float]] = {}
        self._ptile: tuple | None = None   # the tiles' program, vao, and the mtimes it read
        self._tile_fbos: dict[int, moderngl.Framebuffer] = {}   # pattern_tile's, by size
        # the pattern panel's swatches (want_swatches): mode → (texture, framebuffer)
        self._swatches: dict[int, tuple] = {}
        self._swatch_frame = self._swatch_until = self._swatch_next = 0
        self.swatch_error = ""
        self._build_face_program()
        # The segment nodes' workers (`segmenter`), made from
        # `segment_cfg` (the config's ``segment`` namespace, app.py hands it over) on a
        # node's first need — None until `app.main` gives it,
        # makes none: its segments pass their pictures through — and motion
        # mode's background models (`motion_pair`), each by its node's name
        self.segment_cfg: dict | None = None
        self._segmenters: dict = {}
        self._motions: dict[str, DelayPair] = {}
        ctx.enable(moderngl.BLEND | moderngl.PROGRAM_POINT_SIZE)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def sibling(self, fx: FxState | None = None) -> Renderer:
        """A second renderer on this one's context and its one wall clock, on
        the effects' state given (a fresh one of its own when None): a
        preview, deck 2's. This context must be current."""
        r = Renderer(self.ctx, fx=fx)
        r._t0 = self._t0
        r.world = getattr(self, "world", None)     # one world: its shape is either deck's
        return r

    def take_running(self, src: Renderer) -> None:
        """The clocks `src` integrates, as this renderer's, for "copy on air to
        off air": the patterns' and every effect's. A clock of a node this look
        does not hold stays out. Trails are not copied: a load's delays start
        empty, as any load's do."""
        self._ptime = dict(src._ptime)
        mine, theirs = self.fx.state, src.fx.state
        mine.phase = {n: v for n, v in theirs.phase.items() if n in mine.values}
        mine.clocks = {n: dict(v) for n, v in theirs._clocks().items() if n in mine.values}
        mine._t_last = getattr(theirs, "_t_last", None)

    def release_sized(self) -> None:
        """The frame-sized targets let go, made again at the next
        draw; a deck off air's after a fade. Its delays (and their stacks)
        stay: they are the look's memory. This context must be current."""
        self._thumb_frame = None
        for sp in self._all_passes():
            sp.release()
        self._release_frames()
        self._release_pools()

    # ---- a pass per scene

    def scene_pass_now(self) -> ScenePass:
        """The current scene pass (`ScenePass`): the one `scene_pass` made
        current, else the renderer's own. A renderer without its own pass
        (one hot-reloaded from a build whose first scene's pass stood in for
        it) gets one made on the call, current unless a scene's is."""
        d = self.__dict__
        got = d.get("_pass")
        if got is None or "_own" not in d:
            passes = d.setdefault("_passes", {})
            own = self._own = ScenePass(self.ctx)
            if got is None or any(got is p for p in passes.values()):
                got = self._pass = own
        return got

    def _scene_passes(self) -> dict[str, ScenePass]:
        """Every scene's pass, by its scene's name (the renderer's own is none
        of them)."""
        self.scene_pass_now()
        return self._passes

    def _all_passes(self) -> list[ScenePass]:
        """The renderer's own pass and every scene's."""
        passes = self._scene_passes()
        return [self._own, *passes.values()]

    def scene_pass_of(self, name: str) -> ScenePass:
        """Scene `name`'s pass, made on first ask (its targets allocated at
        its first draw, `SceneTarget.ensure`)."""
        passes = self._scene_passes()
        got = passes.get(name)
        if got is None:
            got = passes[name] = ScenePass(self.ctx)
        return got

    @contextlib.contextmanager
    def scene_pass(self, name: str):
        """Scene `name`'s pass current for the block — its target, its cover,
        its face state and its eye are the renderer's `scene`, `cover`,
        `_face_verts` … — and the one before it current again after, a
        raise included."""
        was = self.scene_pass_now()
        self._pass = self.scene_pass_of(name)
        try:
            yield self._pass
        finally:
            self._pass = was

    def drop_scene_passes(self, keep) -> None:
        """Every scene pass but those `keep` names let go (a scene deleted, a
        load: `_graph_for`). This context must be current."""
        passes = self._scene_passes()
        for name in [n for n in passes if n not in keep]:
            passes.pop(name).release()

    def camera_now(self, s) -> CameraState:
        """The camera the current scene sees through: its pass's, else —
        outside any scene's pass — the camera of the scene the main output
        shows (`shown_camera`)."""
        cam = getattr(self.scene_pass_now(), "camera", None)
        return cam if cam is not None else self.shown_camera(s)

    def shown_camera(self, s, n: int = 1) -> CameraState:
        """The camera of the scene output `n`'s picture shows
        (`graph.shown_camera`, in the graph last built) in view state `s`'s
        store, else the default camera: what a consumer outside any scene's
        pass sees through on that output (the mouse's px per unit, the poi's
        box and guide, the hand rig's box, the fractal's re-root)."""
        return shown_camera(self.__dict__.get("_graph"), s, n)

    def _build_wire_programs(self) -> None:
        """Compile the line, point and coverage programs and their VAOs; the
        live ones are replaced only once every new one exists, so a shader
        edit that fails to compile leaves the last good set drawing."""
        ctx = self.ctx
        made: list = []          # released again if a later step raises
        try:
            lines = ctx.program(vertex_shader=LINE_VS, fragment_shader=LINE_FS)
            made.append(lines)
            points = ctx.program(vertex_shader=POINT_VS, fragment_shader=POINT_FS)
            made.append(points)
            inst = (self._ibuf, INST_FORMAT, "in_inst")
            lvao = ctx.vertex_array(lines, [(self._lbuf, LINE_FORMAT, "in_a", "in_b",
                                             "in_corner", "in_width", "in_alpha", "in_rgb"),
                                            inst], index_buffer=self._qbuf, index_element_size=4)
            made.append(lvao)
            # the coverage pass reads the face buffer's position and divisor only
            cover_prog = ctx.program(vertex_shader=COVER_VS, fragment_shader=COVER_FS)
            made.append(cover_prog)
            cvao = ctx.vertex_array(cover_prog,
                                    [(self._fbuf, "3f 1f 20x", "in_pos", "in_w4"), inst])
            made.append(cvao)
            # the relief pass reads the same, and draws it with its height
            relief_prog = ctx.program(vertex_shader=RELIEF_VS, fragment_shader=RELIEF_FS)
            made.append(relief_prog)
            rvao = ctx.vertex_array(relief_prog,
                                    [(self._fbuf, "3f 1f 20x", "in_pos", "in_w4"), inst])
            made.append(rvao)
            pvao = ctx.vertex_array(points, [(self._pbuf, POINT_FORMAT, "in_pos", "in_corner",
                                              "in_size", "in_alpha", "in_rgb"), inst],
                                    index_buffer=self._qbuf, index_element_size=4)
        except Exception:
            for res in made:
                res.release()
            raise
        self._lines, self._points, self._lvao, self._cover_prog, self._cvao, self._pvao = (
            lines, points, lvao, cover_prog, cvao, pvao)
        self._relief_prog, self._rvao = relief_prog, rvao

    def on_reload(self) -> None:
        """Hot-swap hook (hotreload.py): recompile every GL program so edits
        to the shader strings in this module land; the buffers persist. The
        old programs are released only after the new ones compiled, so a
        bad edit keeps the last good set (the face program already does
        this). An attribute a newer __init__ would have added is missing
        until a restart, and the reloader reports the AttributeError rather
        than this hook guessing at a value."""
        olds = (self._lvao, self._pvao, self._cvao, self._lines, self._points, self._cover_prog,
                self._rvao, self._relief_prog)
        if getattr(self, "_ibuf", None) is None:     # a renderer from before the instanced draws
            self._ibuf = self.ctx.buffer(reserve=MAX_INSTANCES * 4 * 4, dynamic=True)
        if getattr(self, "_qbuf", None) is None:     # … and from before the indexed quads
            self._qbuf = self.ctx.buffer(_quad_indices(1200).tobytes(), dynamic=True)
        self._build_wire_programs()
        for res in olds:
            res.release()
        # a fractal's GPU draw: made again from fractal_gl as it is now
        cells = getattr(self, "_cells", None)
        if cells is not None:
            cells.release()
        self._cells = None
        stamps = getattr(self, "_stamps", None)      # the small copies', likewise
        if stamps is not None:
            stamps.release()
        self._stamps = None
        self._build_face_program()
        # the faces' pictures are made again from the module as it is now
        # (app.py's reloader does not re-class them), rebuilt on next use. A
        # renderer from before the face target existed gets them here; one
        # without `face_fx` lets its faces chain go
        # The effect previews are made again on the picker's next ask
        # (from the module as it is now: none survives a reload half-made)
        pv = self.__dict__.pop("previews", None)
        if pv is not None:
            pv.release()
        old_fx, old_pic = getattr(self, "face_fx", None), getattr(self, "face_pics", None)
        old_pat = getattr(self, "pattern_pics", None)
        self.__dict__.pop("face_fx", None)
        self.face_pics = FaceTargets(self.ctx)
        self.pattern_pics = FaceTargets(self.ctx)
        self.face_error = ""
        self._pic = None
        self._face_layer = False
        self._face_plain = False
        self._face_pattern = False
        if not isinstance(self.__dict__.get("_ptime"), dict):   # (one clock before)
            self._ptime = {}
        for res in (old_fx, old_pic, old_pat):
            if res is not None and hasattr(res, "release"):
                res.release()
        # The effects' textures at other sizes (`pool_at`)
        self._release_pools()
        # not the ghost hands': their programs live in ghost.py, and the
        # reloader calls `Ghost.on_reload` itself whenever ghost.py (or a
        # module before it) changed — calling it here too rebuilt them twice
        # in one round, and again on a save that never touched them
        # the dim's program: dropped, and built again from this module's
        # current source the next frame that dims (an edit may also have
        # fixed what would not build). getattr: a renderer made before the
        # dim existed has none of these
        for res in (getattr(self, "_dim_vao", None), getattr(self, "_dim_prog", None)):
            if res is not None:
                res.release()
        self._dim_prog = self._dim_vao = None
        self.dim_error = ""
        # the deck fade's, likewise
        for res in (getattr(self, "_mix_vao", None), getattr(self, "_mix_prog", None)):
            if res is not None:
                res.release()
        self._mix_prog = self._mix_vao = None
        self.mix_error = ""
        # The mask passes, likewise — compiled again from
        # masks.py as it is now on the next ask (`mask_passes`)
        mp = self.__dict__.pop("_mask_passes", None)
        if mp is not None:
            mp.release()
        # The output frame textures and the program that shows them: dropped,
        # made again from this module's source on next use. getattr: a
        # renderer from before the outputs existed has none of them
        self._release_frames()
        # The graph is built again from graph.py as it is now
        # (its nodes are not re-classed; they hold no GL resources), and so
        # is the timer — the one from before the reload is this module's
        # old `PassTimer`, with an `end_frame` of another shape
        self._graph = None
        self._drop_timer()
        # The point clouds' program and buffers, made again
        # from graph.py's source on the next frame that draws a cloud
        if getattr(self, "_cloud_gl", None) is not None:
            self._cloud_gl.release()
        self._cloud_gl = None
        # A hands node's Ghost is not a reload target: released, and made
        # again from ghost.py as it is now on next use, over the same state
        self.drop_ghosts()
        # The thumbnails' textures and pass, made again from
        # outputs.py as it is now (the page wants them again next frame)
        if getattr(self, "thumbs", None) is not None:
            self.thumbs.close()
        self.thumbs = None
        self._drop_wire()               # (the page asks again next frame)
        for res in (getattr(self, "_show_vao", None), getattr(self, "_show_prog", None),
                    getattr(self, "_lay_vao", None), getattr(self, "_lay_prog", None)):
            if res is not None:
                res.release()
        self._show_prog = self._show_vao = self._lay_prog = self._lay_vao = None
        # the tiles' and swatches' program: its head and tail are this
        # module's strings, so it is made again from them on next use
        # (patterns.glsl's own saves rebuild it by mtime)
        for res in (getattr(self, "_ptile", None) or ())[:2]:
            if res is not None:
                res.release()
        self._ptile = None
        # The channels' textures and the fit pass's program, made
        # again from media_tex.py as it is now on the next frame that reads
        # a channel (a still uploads again; a feed's next frame would anyway)
        if getattr(self, "media_tex", None) is not None:
            self.media_tex.release()
        self.media_tex = None
        self._media_now = {}
        for res in (getattr(self, "_fit_vao", None), getattr(self, "_fit_prog", None)):
            if res is not None:
                res.release()
        self._fit_prog = self._fit_vao = None

    def _face_media(self, s: ViewState, name: str | None = PATTERN
                    ) -> tuple[moderngl.Texture, bool] | None:
        """The texture the faces draw over their pattern (where the one bitmap file was) and whether it is in GL's row
        order. What the loadable patch's graph wires into pattern `name`'s
        `media` (None: no pattern, no layer).
        In a frame, what the graph's pattern node read
        for this scene pass (`graph.PatternNode.layer`, handed over as
        `_face_layer`: a channel's raw texture, or a branch's picture at its
        head's size). Outside one (the pattern panel's swatches, a tool) the
        channel the wiring puts in (`_channel_layer`) — straight, or through
        a switch at its pick (`graph.channel_into`, `ViewState.selects`). None — the layer
        off — with nothing wired, no media state, or nothing on the
        channel."""
        got = getattr(self, "_face_layer", False)
        if got is not False:
            return got
        if name is None:
            return None
        wiring = getattr(self, "wiring", None)
        c = channel_into(getattr(wiring, "wires", ()), f"{name}.media",
                         s.selects() if hasattr(s, "selects") else None)
        return self._channel_layer(c) if c else None

    def _channel_layer(self, c: str) -> tuple[moderngl.Texture, bool] | None:
        """Channel `c`'s raw texture (`media_texture`: at its own size and
        aspect) and whether it is in GL's row order — the layer a channel
        wired straight into `pattern.1.media` draws — or None (nothing on it)."""
        if not c or c not in MEDIA_CHANNELS:
            return None
        tex = self.media_texture(c)
        if tex is None:
            return None
        return tex, not self._media_textures().flipped(c)

    def _build_face_program(self) -> None:
        """The face program and the seed program (the face picture's first
        pass), from one read of patterns.glsl: replaced together or not at
        all, so the picture is always what the faces would have drawn."""
        ctx = self.ctx
        made: list = []          # released again if a later step raises
        try:
            src = PATTERNS_GLSL.read_text()
            self._patterns_mtime = self._shader_mtime()
            face_fs = _face_fragment(FACE_FS_HEAD, src, FACE_FS_TAIL)
            prog = ctx.program(vertex_shader=FACE_VS, fragment_shader=face_fs)
            made.append(prog)
            seed = ctx.program(vertex_shader=QUAD_VS,
                               fragment_shader=_face_fragment(SEED_FS_HEAD, src, SEED_FS_TAIL))
            made.append(seed)
            fvao = ctx.vertex_array(
                prog,
                [(self._fbuf, FACE_FORMAT, *FACE_ATTRS),
                 (self._ibuf, INST_FORMAT, "in_inst")],
            )
            made.append(fvao)
            svao = ctx.vertex_array(seed, [])
        except Exception as e:  # noqa: BLE001 — a bad edit must not kill the app
            for res in made:
                res.release()
            self.pattern_error = gl_error(e, {1: "_common.glsl:", 2: "patterns.glsl:"})
            return
        # getattr: a renderer from before the seed existed has neither
        for res in (self._fvao, getattr(self, "_seed_vao", None), self._face_prog,
                    getattr(self, "_seed_prog", None)):
            if res is not None:
                res.release()
        self._face_prog, self._fvao, self._seed_prog, self._seed_vao = prog, fvao, seed, svao
        self._face_fs = face_fs          # (a fractal's cells draw their faces with it too)
        bind_face_units(prog)            # its own units: the bitmap has 0
        self.pattern_error = ""

    def now(self, t_now: float | None = None) -> float:
        """Seconds on the renderer's clock, or `t_now` when a caller pins it."""
        return t_now if t_now is not None else time.perf_counter() - self._t0

    @staticmethod
    def _shader_mtime() -> tuple[float, float]:
        """patterns.glsl's and _common.glsl's mtimes — both, so a save of
        either is a change even when it does not move the newer one."""
        return PATTERNS_GLSL.stat().st_mtime, common_mtime()

    def _maybe_reload_patterns(self) -> None:
        """Every 30 frames: rebuild the face program when patterns.glsl or
        _common.glsl was saved — also after a build that failed, so a fix
        lands."""
        self._reload_check += 1
        if self._reload_check % 30:
            return
        at = filewatch.serial("shaders", lambda: filewatch.files((PATTERNS_GLSL, COMMON_GLSL)))
        if at is not None and at == getattr(self, "_shaders_looked", None):
            return
        self._shaders_looked = at
        try:
            mtime = self._shader_mtime()
        except OSError:
            return
        if mtime != self._patterns_mtime:
            self._patterns_mtime = mtime
            self._build_face_program()
            # (the effects watch _common.glsl themselves: `FxState.poll`)

    def draw(
        self, s: ViewState, w: int, h: int, dpr: float = 1.0,
        t_now: float | None = None,
    ) -> None:
        """One frame at logical size (w, h) into the bound framebuffer's
        viewport; dpr scales point sizes only — positions are logical and
        the viewport handles resolution: `draw_outputs` with one view on
        the bound framebuffer. `t_now`
        pins the clock (offscreen renders and tests); otherwise the frame
        reads the renderer's own, and the patterns, the instance motion
        and the effect chain all see the same second.

        The target is captured once and bound again, with its viewport and
        blending, on every exit — a raise included. The frame binds half a
        dozen offscreen framebuffers; one left bound made every later
        frame draw into it while the window swapped a stale picture (a
        freeze with no error anywhere)."""
        ctx = self.ctx
        target = ctx.fbo
        if target is None:
            raise RuntimeError("Renderer.draw: no framebuffer bound (call fbo.use())")
        vp = tuple(target.viewport)
        # one output: the default switches on the bound framebuffer
        view = OutputDraw(Switches(), (vp[2], vp[3]), target=target,
                    bg_alpha=getattr(self, "bg_alpha", 1.0), viewport=vp)
        self.draw_outputs(s, w, h, dpr, [view], t_now)
        if view.exc is not None:
            # what the view caught is raised here, as it was before there
            # were views — the frame finished, the dim ran, the target bound
            raise view.exc

    def draw_outputs(self, s: ViewState, w: int, h: int, dpr: float, views: list[OutputDraw],
                     t_now: float | None = None) -> None:
        """One frame, a picture per output: `views[0]` is the
        first output — a framebuffer on this context; its rect sets the
        frame's size and its framebuffer the scene's sample count (fork
        F12) — and every view shows that frame through its own switches.

        Once a frame: the face pictures, each scene pass, the cover, the
        hands' guide, each delay's write. Once per distinct picture an
        output shows (its end, `Shown`): the composites and effects wired
        to it, ending straight on the view when it is the end's only
        consumer at the frame size, else in a frame texture. Once per
        view: the picture (nothing, a 1:1 copy, or scaled into
        `outputs.fit`'s rect with the rest cleared to the view's ground),
        the dim (master × the view's). A view with a
        `presenter` instead of a `target` is left a `Handoff`.

        A view that raises records `view.error` (and `view.exc`) and the
        loop goes on to the next; a pipeline that raises records it on its
        views, which show their ground; the hands failing never costs the
        frame or the dim (`Ghost.error`). Every exit — a raise in the
        once-a-frame passes included — binds `views[0].target` again with
        its rect and blending. `stats` says what ran.

        Then each view's publishers (`OutputDraw.publish`) are handed
        its picture (`_publish`)."""
        if not views or views[0].target is None:
            raise RuntimeError("Renderer.draw_outputs: the first view needs a target "
                               "on this context")
        ctx = self.ctx
        t = self.now(t_now)
        for v in views:
            v.error, v.exc, v.handoff = "", None, None
        self._media_now = {}          # nothing read or fitted yet this frame
        first = views[0]
        target, vp = first.target, first.rect
        try:
            if self._swatch_step(s, t):          # it bound its own: the target again
                target.use()
                ctx.viewport = vp
            self._draw_frame(s, w, h, dpr, t, views)
            self._publish(views, t)
            self._for_the_panel()
        finally:
            target.use()
            ctx.viewport = vp
            ctx.enable(moderngl.BLEND)

    # ---- the outputs published out ----

    def _publish(self, views: list[OutputDraw], t: float) -> None:
        """Each view's publishers (media/publish.py) handed its picture, a
        texture of this context with GL's rows: a publish-only view's own
        target texture (an `outputs.Offscreen`'s), else a copy in its `tap`
        — a window's framebuffer resolved into it (multisampled or not),
        a presenter's hand-off presented into it here, as that window's
        context shows it. A publisher (or a copy) that raises costs no
        view and no other publisher: the publisher is told (`fail`: its
        status and SYSTEM line say so, and it is said once) and
        `stats["publish_errors"]` names it, ``"<kind> out <name>"`` → the
        error."""
        errors: dict[str, str] = {}
        for v in views:
            pubs = getattr(v, "publish", None)
            if not pubs:
                continue
            try:
                tex = self._published(v)
            except Exception as e:  # noqa: BLE001 — a copy must not take the frame down
                tex = None
                for p in pubs:
                    _pub_failed(p, f"{type(e).__name__}: {e}", errors)
            if tex is None:
                continue
            for p in pubs:
                try:
                    p.publish(tex, t)
                except Exception as e:  # noqa: BLE001 — one publisher must not stop the rest
                    _pub_failed(p, f"{type(e).__name__}: {e}", errors)
        stats = getattr(self, "stats", None)
        if isinstance(stats, dict):
            stats["publish_errors"] = errors

    def _published(self, v: OutputDraw) -> moderngl.Texture | None:
        """`v`'s picture as a texture (`_publish`), or None with none to give.
        A window's (output 1's or a presenter's) is its hand-off presented
        into its tap at the window's size under the render cap
        (`capped`, as the frame is): a 2× retina window publishes the
        frame, not a 4K upscale of it."""
        tgt = v.target
        own = getattr(tgt, "color_attachments", None) if tgt is not None else None
        if own and isinstance(own[0], moderngl.Texture) and getattr(v, "tap", None) is None:
            return own[0]
        tap, ho = getattr(v, "tap", None), v.handoff
        if tap is None or ho is None or v.size[0] <= 0 or v.size[1] <= 0:
            return None
        size = capped(v.size, getattr(self, "max_frame", None))
        ho = replace(ho, rect=fit(ho.frame_size, size))
        pres = getattr(self, "_tap_presenter", None)
        if pres is None:
            pres = self._tap_presenter = Presenter(self.ctx)
        pres.present(ho, size, target=tap.fit(size))
        return tap.tex

    def _pass_timer(self) -> PassTimer:
        """The GPU node timer (getattr: a renderer from before a hot reload
        has none, and gets one). A timer of another class — this module's
        `PassTimer` as it was before a reload, whose `end_frame` and
        pending frames have the old shape — is dropped for a fresh one:
        the timer is not a reload target, only the renderer is."""
        timer = getattr(self, "timer", None)
        if timer is None or type(timer) is not PassTimer:
            self._drop_timer()
            timer = self.timer = PassTimer(self.ctx)
        return timer

    def _drop_timer(self) -> None:
        """Free the timer's queries, whatever shape it has (its own `_off`
        knows), and forget it; best-effort — a timer never costs a frame."""
        timer = getattr(self, "timer", None)
        self.timer = None
        off = getattr(timer, "_off", None)
        if off is not None:
            try:
                off(RuntimeError("replaced"))
            except Exception:  # noqa: BLE001, S110 — a stand-in or a lost context: nothing to free
                pass

    def _timed(self, name: str) -> _Timed:
        """``with self._timed("fx"):`` — the pass's GPU time."""
        return self._pass_timer().time(name)

    def _draw_frame(self, s: ViewState, w: int, h: int, dpr: float, t: float,
                    views: list[OutputDraw]) -> None:
        """draw_outputs()'s body: the frame's size under the
        render cap, the chain's clocks, then the render graph for these
        views — built from their switches, or the last frame's while they
        have not changed — evaluated once, every node timed on the GPU
        (`PassTimer`): `stats["gpu_ms"]` is each node's rolling median in
        ms and `stats["gpu_note"]` why there is none, whatever the frame
        did.

        What the nodes run is the frame as it was: the face picture (only
        while something is wired into `shape.faces`), each scene, the cover,
        the hands' guide, each pipeline once (the composites, the effects),
        each delay's write, then each view's picture and its dim."""
        ctx = self.ctx
        first = views[0]
        target = first.target
        vp = first.rect
        # the frame's size: output 1's framebuffer under the render cap
        # (`max_frame`, output.render; getattr: a renderer from before the
        # cap has none). Capped, output 1 is no longer drawn direct — it is
        # shown scaled like any output of another size — and the scene's
        # strokes keep their on-screen width through a dpr scaled alike
        full = (max(vp[2], 1), max(vp[3], 1))
        size = capped(full, getattr(self, "max_frame", None))
        dpr *= size[0] / full[0]
        target.viewport = vp
        # the chain's folder watch and ground, once a frame, before the
        # graph: whether an effect is on steers the hands' guide and the
        # routes. An opaque ground keeps the whole chain at alpha 1
        fx = self.fx
        fx.tick()
        fx.opaque = getattr(self, "bg_alpha", 1.0) >= 1.0
        stats = {"ends": [], "chain_runs": 0, "direct": True,
                 "effects": [], "hands": False,
                 "routes": [None] * len(views)}
        self.stats = stats
        # (the frame's view state, for what a node reads of it while the
        # graph runs: a delay's rate)
        self._view_now = s
        # The frame's size (what `_media_fit` keys its targets
        # by), and the textures made last frame at another size kept only
        # while something still asks for them
        self._frame_size = size
        self._prune_sized()
        graph = self._graph_for(views)
        # every pattern node's clock moves this frame at its speed now,
        # whether or not anything draws it (a switch's input not picked), so
        # one picked again goes on from where its speeds took it
        for node in graph.nodes.values():
            if isinstance(node, PatternNode):
                self._pattern_clock(s, t, node.name)
        world = getattr(self, "world", None)
        if world is not None and hasattr(world, "box"):
            # the box the hand rig holds the shape to: what the camera of the
            # scene output 1 shows sees at the origin's depth, as the poi's
            world.box = tuple(poi.box_for(*size, self.shown_camera(s)))
        self._poi_layer(s, size, target, vp)
        # Each delay's pair turns — last frame's write is now
        # what its delay reads
        self._turn_delays(graph, t)
        # A segment no node of this graph holds lets its worker
        # and its background model go, after `SIZED_KEEP_FRAMES`
        self._tend_segments(graph)
        # "an effect is on" means one of All outputs' run (`Graph.run`)
        # is live: the end that shows it then moves the clocks and counts a
        # chain run (`Shown.paint`). Every other effect moves its clock in
        # `run_one`
        fx_on = any(fx.state.live(n) for n in getattr(graph, "run", ()))
        stats["fx_on"] = fx_on
        # Each switch's `select`, read once for the frame
        # (`ViewState.selects`, the `switch.<n>.select` params'): what the
        # switches pass and what the graph pulls, never a rebuild
        selects = s.selects() if hasattr(s, "selects") else {}
        samples = getattr(first, "samples", None)   # (a deck drawn for a window)
        frame = Frame(self, ctx, s, w, h, dpr, t, views, size,
                      samples if samples is not None else _samples_of(ctx, target),
                      target, vp, bg_alpha=getattr(self, "bg_alpha", 1.0), fx_on=fx_on,
                      stats=stats, selects=selects,
                      canvas_wanted=bool(getattr(self, "canvas_wanted", False)))
        self.canvas_tex = None
        timer = self._pass_timer()
        # What each node runs this frame, only while GRAPH's **gpu
        # cost** chip asks (`gpu_watch`, set by the page each frame it is lit
        # and cleared here, so a chip turned off — or a page no longer drawn —
        # stops costing after one frame)
        watch = bool(getattr(self, "gpu_watch", False))
        self.gpu_watch = False
        timer.watch = set() if watch else None
        self._thumb_frame = None
        try:
            graph.evaluate(frame)
            self._thumb_frame = frame       # the panel's thumbnails read it
            self.canvas_tex = frame.canvas
        finally:
            timer.end_frame(graph.timed_in(frame))
            stats["gpu_ms"] = timer.shown()
            stats["gpu_note"] = timer.note
            asked, timer.watch = timer.watch, None
            if asked is not None:
                stats.update(gpu_made(graph, frame, asked))

    def _poi_layer(self, s: ViewState, size: tuple[int, int], target, vp) -> None:
        """The poi's guide for this frame, drawn once into its
        own layer before the graph runs, laid over each output by
        `_compose`. Nothing — no GL touched — with no poi, or the poi or
        its guide off. A failure is the guide's alone: it is dropped for
        the frame and the frame goes on."""
        state = getattr(self, "poi_source", None)
        guide = getattr(self, "poi_guide", None)
        # (one state on both decks: its guide belongs to the picture of the deck
        # its pad is on, so a fade draws it once, on that picture's side)
        mine = getattr(self, "deck_reg", None)
        if state is None or not getattr(state, "on", False) or not poi.guides(state, mine):
            if guide is not None:
                guide.shown = False
            return
        try:
            cam = self.shown_camera(s)
            if hasattr(state, "box"):    # the limit the poi holds the hand and the shape to
                state.box = poi.box_for(*size, cam)
            if guide is None:
                from .poi_guide import PoiGuide
                guide = self.poi_guide = PoiGuide(self.ctx)
            if guide.layer(size, s, state, cam):
                target.use()
                self.ctx.viewport = vp
        except Exception as e:  # noqa: BLE001 — the guide must not take the frame down
            if guide is not None:
                guide.shown = False
                guide.error = f"poi guide: {type(e).__name__}: {e}"[:160]
            target.use()
            self.ctx.viewport = vp

    def _graph_for(self, views: list[OutputDraw], s: ViewState | None = None) -> Graph:
        """The render graph for these views: the last one while their count
        and the wiring have not changed (`graph.graph_key`,
        `Renderer.wiring`), else one built from them (`graph.build_graph`;
        a wired frame only, `graph.EMPTY` for none). getattr: a renderer
        from before the graph (or the wiring) has none. (A point cloud is the
        section's node, in the wiring — the devices listed are no part of the
        key; a cloud node reads its device each frame.) So are the
        effect files present (`FxState.specs`, as a set): an effect is
        where its wires put it, so a file that goes or comes builds again
        and a toggle does not (an off node reads through). A new graph
        fits the effects' texture pool to what it needs (`Graph.pool`).
        The loadable patch's wires are part of the key — they ride in
        the wiring (`Wiring.wires`, `Wiring.composites`),
        so an edit on the GRAPH page that lands a new `GraphSpec` builds
        the graph again, with the same refusals (a dormant wire, a loop).
        Every frame is a wired frame, keyed by the views'
        count alone — a window's switches are mutes, read by each output
        every frame, never a rebuild. The meta controller's own wires
        (`bus_source`, the loaded patch: `graph.bus_cuts_of`) are part of the key —
        a bus cable cut on GRAPH builds again."""
        # (`s`: the view state, unread — what is laid under the scene is
        # the section's wires, never laid on per frame)
        wiring = getattr(self, "wiring", None) or EMPTY
        # the hands overlay groups are the loaded patch's, not the
        # section's: read each frame, so a group made, renamed or gone
        # builds again (`Wiring.overlays`)
        of = getattr(self, "overlays_of", None)
        if of is not None and (ov := of()) != wiring.overlays:
            wiring = self.wiring = replace(wiring, overlays=ov)
        key = graph_key(views)
        bus_cuts = bus_cuts_of(getattr(self, "bus_source", None))
        fx = getattr(self, "fx", None)
        st = fx.state if fx is not None else None
        effects = frozenset(st.specs) if st is not None else frozenset()
        # The effects that draw with nothing wired in (`Effect.generates`)
        gens = generators_of(st)
        # A wire's depth is not part of what the wire is, so a
        # depth changed alone is no other wiring: the depths are keyed too
        depths = wire_depths(wiring)
        graph = getattr(self, "_graph", None)
        if (graph is None or graph.key != key or getattr(graph, "wiring", None) != wiring
                or getattr(graph, "depths", ()) != depths
                or getattr(graph, "bus_cuts", None) != bus_cuts
                or frozenset(getattr(graph, "effects", ())) != effects
                or frozenset(getattr(graph, "generators", ())) != gens):
            graph = self._graph = build_graph(views, wiring, tuple(sorted(effects)),
                                              bus_cuts, tuple(sorted(gens)))
            graph.depths = depths
            if fx is not None and hasattr(fx, "fit_pool"):
                fx.fit_pool(graph.pool)
            # A hands node's Ghost the new graph does not hold goes
            # with the old graph
            self.drop_ghosts({n.name for n in graph.nodes.values() if isinstance(n, Hands)})
            # a scene the new graph does not hold lets its
            # targets go with the old graph
            self.drop_scene_passes({n.name for n in graph.nodes.values()
                                    if isinstance(n, Scene)})
            # a shape or a pattern node the new graph does not hold lets its
            # picture (and the pattern its clock) go
            self.face_pics.keep(face_pic_key(n.name, port) for n in graph.nodes.values()
                                if isinstance(n, Shape) for port in FACE_PORTS)
            pats = {n.name for n in graph.nodes.values() if isinstance(n, PatternNode)}
            self.pattern_pics.keep(pats)
            self._ptime = {k: v for k, v in self._ptime.items() if k in pats or k is None}
            # a channel the patch no longer has lets its textures go
            held = getattr(getattr(self, "media", None), "channels", None)
            mt = getattr(self, "media_tex", None)
            if held is not None and mt is not None:
                mt.keep(held)
        return graph

    # ---- the picture behind the GRAPH page's nodes ----

    def canvas_wired(self) -> bool:
        """Whether the wiring holds a wire into `canvas.image`: the GRAPH
        page's backdrop is then that picture (`canvas_tex`, made on a frame
        `canvas_wanted` is set), not output 1's."""
        wiring = getattr(self, "wiring", None) or EMPTY
        return any(w.node == CANVAS for w in getattr(wiring, "wires", ()))

    # ---- what the control panel draws of the media ----

    def _for_the_panel(self) -> None:
        """The end of a frame, this context current: the channels the MEDIA
        page asked for (`media_watch`, emptied here, so a page no longer
        drawn stops costing after one frame) and the thumbnails it handed
        over uploaded. A channel the frame read already has its texture,
        shown as it is; one nothing read gets a small preview
        (`MediaTextures.preview`), each at most `PREVIEW_HZ` a second and
        `PREVIEWS_PER_FRAME` a frame, round robin — eight clips playing
        under an open page cost two small copies a frame, not eight full
        uploads (final review B-I2). Never raises: the panel's pictures
        must not take the frame down."""
        watch = getattr(self, "media_watch", None) or ()
        self.media_watch = set()
        media = getattr(self, "media", None)
        now = self._media_frame_now()
        idle = sorted(c for c in watch if ("raw", c) not in now)
        if media is not None and idle:
            at = self.__dict__.setdefault("_preview_at", {})
            last = getattr(self, "_preview_last", "")
            idle.sort(key=lambda c: (c <= last, c))      # round robin: after the last one
            t = time.monotonic()
            mt = self._media_textures()
            made = 0
            for c in idle:
                if made >= PREVIEWS_PER_FRAME:
                    break
                if t - at.get(c, -1e9) < 1.0 / PREVIEW_HZ:
                    continue
                at[c] = t
                try:
                    if mt.preview(c, media.frame(c)):
                        made += 1
                        self._preview_last = c
                except Exception:  # noqa: BLE001, S110 — a preview not made stays dark
                    pass
        ui = getattr(self, "ui_tex", None)
        if ui is not None:
            try:
                ui.upload()
            except Exception:  # noqa: BLE001, S110 — a thumbnail not made stays a dark box
                pass
        self._wire()
        self._snapshot()
        self._thumbnails()
        self._make_previews()
        self._make_glyphs()
        self._make_picks()

    # ---- a snapshot of the deck's picture, for a patch's thumbnail ----

    def want_shot(self, key: Any) -> None:
        """Ask for a snapshot of this deck's picture under `key`: started at
        the end of the next frame this renderer draws (`_snapshot`) into the
        `outputs.Snapshot` its host gave it (`shot`), which its host collects."""
        wants = self.__dict__.setdefault("shot_wants", [])
        if key not in wants:
            wants.append(key)
        self._shot_tries = 0

    def _snapshot(self) -> None:
        """The end of a frame (`_for_the_panel`), when a snapshot was asked
        for (`want_shot`): the picture this deck wires into output 1, before
        the window's mute, mirror and dim and before a fade's mix, so it is
        the same picture on air and off (`_shot_source`), handed to the
        `Snapshot` for each key asked. A frame that made no such picture (a
        failed frame, nothing wired into the output) leaves the asks for the
        next, `SHOT_TRIES` frames at most. Never raises, and reads nothing
        back: the copy to the CPU is the `Snapshot`'s, begun here and
        collected by the host a frame later."""
        wants = self.__dict__.get("shot_wants")
        if not wants:
            return
        shot = getattr(self, "shot", None)
        frame = getattr(self, "_thumb_frame", None)
        src = None
        try:
            if shot is not None and frame is not None:
                src = self._shot_source(frame)
            while src is not None and wants and shot.start(wants[0], src):
                wants.pop(0)
        except Exception as e:  # noqa: BLE001 — a thumbnail must not take the frame down
            self.shot_error = f"{type(e).__name__}: {e}"[:120]
        if wants:
            self._shot_tries = self.__dict__.get("_shot_tries", 0) + 1
            if shot is None or self._shot_tries >= SHOT_TRIES:
                wants.clear()

    def _shot_source(self, frame: Frame) -> moderngl.Texture | None:
        """The picture on output 1's `image` port this frame, as a texture:
        the one its node made, else painted once more into a frame texture
        of its own (`thumb_source`, as a GRAPH thumbnail is, off the
        frame's books: `_aside`). None with nothing wired there, or a node
        that made nothing this frame."""
        g = frame.graph
        if g is None:
            return None
        out = next((n for n in g.order if isinstance(n, Output) and n.index == 0), None)
        node = out.inputs.get("image") if out is not None else None
        if node is None:
            return None
        with self._aside(frame):
            return thumb_source(frame, node.name, "picture", g.pulled(frame))

    @contextlib.contextmanager
    def _aside(self, frame: Frame):
        """A picture made after the frame, for the panel: while it is made
        the GPU timer is muted (`PassTimer.time` is then a no-op), so the
        SYSTEM page's per-node times stay the frame's, and the frame's
        counts are put back in place after, so `self.stats` — the same
        dict — says what the frame ran."""
        timer = getattr(self, "timer", None)
        was = getattr(timer, "_active", False) if timer is not None else False
        if timer is not None:
            timer._active = True
        saved = {k: list(v) if isinstance(v, list) else v for k, v in frame.stats.items()}
        try:
            yield
        finally:
            frame.stats.clear()
            frame.stats.update(saved)
            if timer is not None:
                timer._active = was

    # ---- the GRAPH page's thumbnails ----

    def _thumbs(self) -> PreviewTextures:
        """The thumbnails, made on first use (getattr: a renderer after
        a reload has none)."""
        th = getattr(self, "thumbs", None)
        if th is None:
            th = self.thumbs = PreviewTextures(self.ctx)
        return th

    def card(self, size: tuple[int, int], t: float) -> moderngl.Texture | None:
        """The test card at `size` (`card_through`): the `testcard` effect
        file's picture, drawn again only when the size, a knob or the file
        changed. Its knobs are the graph's Test card's when the graph holds
        one, else the file's defaults: the state holds only the effects the
        graph names (`FxState.hold`), so the card is drawn by a chain of the
        renderer's own over the file, and nothing of the graph's is touched.
        Its lines are widened by the frame's size over the thumbnail's, so
        Line is their width in the thumbnail's pixels and a 1-px line of a
        1080p card is not lost in a 192-px picture; mipmapped, so the smaller
        pass over it reads it smoothly. None when it cannot be drawn."""
        st = self.fx.state
        spec = (getattr(st, "files", None) or st.specs).get(CARD_EFFECT)
        if spec is None:
            return None
        own = self._card_fx
        card = node_name(CARD_EFFECT, 1)        # (the chain's own: every file's node 1)
        if own is None or own.state.specs[card].source != spec.source:
            own = self._card_fx = FxChain(self.ctx, FxState())
            self._card_key = None
        if card not in own.state.specs or not own.ready(card):
            return None
        # the first Test card node the graph holds, else none
        knobs = next((v for n, v in sorted(st.values.items())
                      if st.file_of(n) == CARD_EFFECT), {})
        vals = {q.key: knobs.get(q.key, q.default) for q in own.state.specs[card].params}
        size = (max(int(size[0]), 1), max(int(size[1]), 1))
        key = (size, tuple(vals.items()))
        if self._card is not None and self._card_key == key:
            return self._card[0]
        if self._card is None or tuple(self._card[0].size) != size:
            if self._card is not None:
                for o in self._card[::-1]:
                    o.release()
            tex = self.ctx.texture(size, 4)
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            self._card = (tex, self.ctx.framebuffer(color_attachments=[tex]))
        tex, fbo = self._card
        if "line" in vals:
            vals["line"] = float(vals["line"]) * max(size) / max(thumb_size(size, THUMB_PX))
        own.state.values[card].update(on=True, mix=1.0, blend=0, **vals)
        own.run_one(card, self._blank, fbo, t, opaque=1, res=size)
        tex.build_mipmaps()
        self._card_key = key
        return tex

    def card_out(self, size: tuple[int, int]) -> tuple:
        """(texture, framebuffer) of `size` for the card put through an
        effect: one per size, each wanted thumbnail copied out of it
        (`PreviewTextures.put`) before the next is painted into it."""
        got = self._card_outs.get(size)
        if got is None:
            tex = self.ctx.texture(size, 4)
            got = self._card_outs[size] = (tex, self.ctx.framebuffer(color_attachments=[tex]))
        return got

    def _thumbnails(self) -> None:
        """The end of a frame (`_for_the_panel`): each node the GRAPH page
        wanted and whose beat has come (`PreviewTextures.take`: `THUMB_HZ` a
        second each, spread over the frames) copied into its
        thumbnail from this frame's picture of it (`thumb_source`), then the
        names not wanted for a second dropped. Nothing wanted, nothing done:
        a closed page costs nothing. A painted node is painted again here
        (`graph.picture`, into a frame texture of its own: counted as
        `PreviewTextures.repainted`) with the GPU timer muted, so the
        SYSTEM page's per-node times stay the frame's, and on a copy of the
        frame's `stats`, so its counts stay the frame's. When anything was
        copied, the render context is flushed (`glFlush`, as app.py's
        `_gl_flush` does for a presenter — not `ctx.finish`, a full sync):
        the control window's context samples the thumbnails, and output 1's
        swap is not always the next thing to flush. Never raises: the
        panel's pictures must not take the frame down."""
        frame, self._thumb_frame = getattr(self, "_thumb_frame", None), None
        th = getattr(self, "thumbs", None)
        if th is None:
            if frame is None:
                return
            th = self._thumbs()
        wanted = th.take()
        th.begin_frame()
        if frame is None:               # (a frame that failed made nothing)
            for name, how in wanted.items():
                th.tried(name, how)
        # the frames `_thumb_gain` counts between its measures: one a frame
        self._thumb_frames = self.__dict__.get("_thumb_frames", 0) + 1
        if wanted and frame is not None:
            with self._aside(frame):
                pulled = frame.graph.pulled(frame) if frame.graph is not None else None
                within = self._unwired_budget(wanted)
                for name in wanted.keys() - within.keys():
                    th.defer(name, wanted[name])
                wanted = within
                # (masks last: one a picture's repaint just made is free to show)
                for name, how in sorted(wanted.items(), key=lambda kv: kv[1] == "mask"):
                    held = len(frame.data)
                    th.tried(name, how)
                    try:
                        src = thumb_source(frame, name, how, pulled)
                        flip = (how == "mask" and src is not None
                                and mask_flip(frame.graph.nodes[name], frame))
                    except Exception as e:  # noqa: BLE001 — one node's picture: not the rest
                        th.error = f"{name}: {type(e).__name__}: {e}"[:120]
                        continue
                    # (a picture the frame had not made — painted, or made
                    # into a texture — leaves a new entry in the frame's data)
                    if src is not None:
                        th.put(name, src, repainted=len(frame.data) > held,
                               mask=how == "mask", flip=flip)
            if th.count:
                _flush()
        th.end_frame()

    def _unwired_budget(self, wanted: dict[str, str]) -> dict[str, str]:
        """`wanted` with at most `UNWIRED_PER_FRAME` of its unwired
        effects (`UNWIRED_PIC`), round robin from after the last one made;
        the others keep their last thumbnail until their turn."""
        un = sorted(n for n, how in wanted.items() if how == UNWIRED_PIC)
        if len(un) <= UNWIRED_PER_FRAME:
            return wanted
        last = getattr(self, "_unwired_last", "")
        un.sort(key=lambda n: (n <= last, n))
        keep = set(un[:UNWIRED_PER_FRAME])
        self._unwired_last = un[UNWIRED_PER_FRAME - 1]
        return {n: how for n, how in wanted.items() if how != UNWIRED_PIC or n in keep}

    # ---- the effect picker's previews ----

    def effect_previews(self) -> EffectPreviews:
        """The effect picker's previews (`previews.EffectPreviews`), made on
        first use and empty until the picker asks: the page `want`s, this
        renderer `make`s at its frame's end (`_for_the_panel`). Making it
        makes no GL object, so the page may call this from its context."""
        pv = getattr(self, "previews", None)
        if pv is None:
            pv = self.previews = EffectPreviews(self.fx.state, self.ctx)
        return pv

    def shape_glyphs(self) -> ShapeGlyphs:
        """The shape map's glyphs (`glyphs.ShapeGlyphs`), made on first use
        and empty until the map asks: the page `want`s, this renderer
        `make`s at its frame's end (`_for_the_panel`). Making it makes no
        GL object, so the page may call this from its context."""
        gl = getattr(self, "glyphs", None)
        if gl is None:
            gl = self.glyphs = ShapeGlyphs(self.ctx)
        return gl

    def _make_glyphs(self) -> None:
        """The glyph atlas, once the map has asked and it is drawn
        (`ShapeGlyphs.make`: it never raises)."""
        gl = getattr(self, "glyphs", None)
        if gl is not None and gl.make():
            _flush()

    def pick_pictures(self) -> PickPictures:
        """The pictures of effect params' choices (`pickpics.PickPictures`), made on
        first use as the glyphs are."""
        got = getattr(self, "picks", None)
        if got is None:
            got = self.picks = PickPictures(self.ctx)
        return got

    def _make_picks(self) -> None:
        """The choices' pictures a page asked for, once decoded (it never raises)."""
        got = getattr(self, "picks", None)
        if got is not None and got.make():
            _flush()

    def _make_previews(self) -> None:
        """The previews the picker asked for since the last frame, inside
        their budget (`EffectPreviews.make`: it never raises)."""
        pv = getattr(self, "previews", None)
        if pv is not None and pv.make():
            _flush()

    # ---- the shape node's wireframe (GRAPH's side panel) ----

    def want_wire(self, px: int, name: str = SHAPE) -> None:
        """The GRAPH page shows shape node `name`'s details: draw its
        wireframe into a `px` square at the end of the next frame (`_wire`),
        and every frame after until the page has not asked for
        `WIRE_DROP_S` — then its texture is freed, so a page not showing it
        costs nothing."""
        self.wire_asked = (max(16, min(int(px), WIRE_PX_MAX)), time.monotonic(), name)

    def wire_texture(self) -> moderngl.Texture | None:
        """The wireframe as last drawn (GL's rows), or None: never asked, or dropped."""
        got = self.__dict__.get("_wire_gl")
        return got[0] if got is not None else None

    def _drop_wire(self) -> None:
        got, self._wire_gl = self.__dict__.get("_wire_gl"), None
        for res in (got or ())[::-1]:
            try:
                res.release()
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass

    def _wire(self) -> None:
        """The end of a frame (`_for_the_panel`), when the page asked: the
        shape as this frame drew it (`_thumb_frame`'s view state: its shape,
        spin and orientation) through `draw_shape` with the edges
        alone — no faces, no points, one copy, the shape's scale and position
        and the eye left at rest, brightness 1 — over black, into the wire's
        own square. The scene pass's buffers it writes are rewritten by the
        next frame's before anything reads them; what the cover pass reads
        of the last pass (`_face_verts`, `_copies`, `_scene_mats`, `_covers`) is put
        back; flushed, as the thumbnails are. Never raises: the panel's pictures must not take the frame down."""
        asked = getattr(self, "wire_asked", None)
        if asked is None:
            return
        px, at, name = asked
        if time.monotonic() - at >= WIRE_DROP_S:
            self.wire_asked = None
            self._drop_wire()
            return
        frame = getattr(self, "_thumb_frame", None)
        if frame is None:
            return
        ctx = self.ctx
        saved = (self._face_verts, self._copies, self._scene_mats, self._covers)
        try:
            got = self.__dict__.get("_wire_gl")
            if got is None or tuple(got[0].size) != (px, px):
                self._drop_wire()
                tex = ctx.texture((px, px), 4)
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
                got = self._wire_gl = (tex, ctx.framebuffer(color_attachments=[tex]))
            wire = replace(shape_of(frame.s, name).placed(1.0, [0.0, 0.0]), faces=False,
                           points=False, lines=True, lines_alpha=1.0, bright=1.0,
                           screen_strokes=False)
            ws = replace(frame.s, nodes={**frame.s.nodes, name: wire})
            got[1].use()
            ctx.viewport = (0, 0, px, px)
            ctx.clear(0.0, 0.0, 0.0, 1.0)
            self.draw_shape(ws, px, px, clear=False, camera=DEFAULT_CAMERA, name=name)
            _flush()                    # (the control window samples it: as `_thumbnails`)
            self.wire_error = ""
        except Exception as e:  # noqa: BLE001 — a wireframe not drawn stays black
            self.wire_error = f"{type(e).__name__}: {e}"[:120]
        finally:
            self._face_verts, self._copies, self._scene_mats, self._covers = saved
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def media_shown(self, c: str) -> tuple[moderngl.Texture, bool] | None:
        """Channel `c`'s raw texture as this frame read it, and whether its
        rows are top first (`MediaTextures.flipped`) — or None: nothing read
        it this frame, or it had no picture. Reads nothing itself: the MEDIA
        page draws it after the frame (`media_watch` asks for it)."""
        now = self._media_frame_now()
        if ("raw", c) in now:            # the frame read it: its own texture
            tex = now[("raw", c)]
            return None if tex is None else (tex, self._media_textures().flipped(c))
        return self._media_textures().shown(c)        # else the page's preview

    def _ui_textures(self) -> UiTextures:
        ui = getattr(self, "ui_tex", None)
        if ui is None:
            ui = self.ui_tex = UiTextures(self.ctx)
        return ui

    def ui_texture(self, key):
        """A picture the panel handed over (`ui_upload`), once uploaded; else None."""
        return self._ui_textures().get(key)

    def ui_upload(self, key, size: tuple[int, int], data: bytes) -> None:
        """RGBA8 pixels for the panel, uploaded at the end of the next frame."""
        self._ui_textures().put(key, size, data)

    # ---- the media channels' pictures ----

    def _media_textures(self) -> MediaTextures:
        """The channels' textures, made on first use (getattr: a renderer
        from before the media, or after a reload, has none)."""
        mt = getattr(self, "media_tex", None)
        if mt is None:
            mt = self.media_tex = MediaTextures(self.ctx)
        return mt

    def _media_frame_now(self) -> dict:
        now = getattr(self, "_media_now", None)
        if now is None:
            now = self._media_now = {}
        return now

    def media_now(self, c: str) -> tuple[object | None, int]:
        """Channel `c`'s newest frame this frame — the `MediaFrame` its
        texture was uploaded from (None: black) — and its fit (`channel.<c>.
        fit`: 0 cover): the segment's shortcut to a camera's or a feed's CPU
        pixels, read once a frame with the texture."""
        self.media_texture(c)
        ch = getattr(getattr(self, "media", None), "channels", {}).get(c)
        return self._media_frame_now().get(("frame", c)), int(getattr(ch, "fit", 0) or 0)

    def media_texture(self, c: str) -> moderngl.Texture | None:
        """Channel `c`'s raw texture this frame — the picture at its own
        size and aspect, for the faces — or None (black). The channel is
        read once a frame however often this is asked (`MediaState.frame`:
        a Syphon feed through its `gl_poll`, here on the frame thread) and
        uploaded only when its frame moved. Never waits: a frame not
        decoded yet is None. Rows are top first unless the texture is a
        feed's own (`MediaTextures.flipped`)."""
        media = getattr(self, "media", None)
        if media is None:
            return None
        now = self._media_frame_now()
        key = ("raw", c)
        if key not in now:
            try:
                f = media.frame(c)
            except Exception:  # noqa: BLE001 — a channel must not take the frame down
                f = None
            now[("frame", c)] = f         # (`media_now`)
            now[key] = self._media_textures().texture(c, f)
        return now[key]

    # A keyed node's state as the fit pass's cache key reads it
    # (`media_tex.key_of`: hashable, held to its ranges) — `graph.MediaNode`
    key_of = staticmethod(key_of)

    def _media_fit(self, c: str, size: tuple[int, int], alpha: float = 1.0,
                   key: Key | None = None, scope: str = "") -> moderngl.Texture | None:
        """Channel `c` fitted to a frame of `size` (`channel.<c>.fit`: cover,
        contain, stretch), premultiplied by `alpha`: one pass into a
        texture of the renderer's (`_frame_target`, one per channel and
        alpha 1 or not), once a frame per (channel, size, alpha, fit, key).
        With no picture it is transparent black — a texture all the same,
        so an `IMAGE` port always has one. `key` (a keyed channel
        node's black is clear, `graph.MediaNode`) keys it in the same pass,
        into a target of its own; with a feather, the ramp alone first into
        a one-channel target, blurred by `MaskPasses.feather`, and the pass
        reads that. `scope`, the alpha's owner (the composite whose `under`
        the channel is, `composite.2`), gives a partial fit a target of its own —
        two composites on one channel at different alphas never share one (the
        owner, not the raw alpha, so a modulated alpha makes no new target).
        Leaves its target bound."""
        ch = getattr(getattr(self, "media", None), "channels", {}).get(c)
        fit = int(getattr(ch, "fit", 0) or 0)
        size = (int(size[0]), int(size[1]))
        alpha = min(max(float(alpha), 0.0), 1.0)
        now = self._media_frame_now()
        cache = ("fit", c, size, alpha, fit, key, scope if alpha < 1.0 else "")
        if cache in now:
            return now[cache]
        src = self.media_texture(c)
        # (fitted at another size than the frame's — a branch on
        # the faces — it is a target of its own, `(name, size)`)
        name = (f"media.{c}" if alpha >= 1.0 else f"media.{c}@alpha"
                + (f"@{scope}" if scope else ""))
        if key is not None:
            name += "@key"
        at = getattr(self, "_frame_size", None)
        tkey = name if at is None or size == tuple(at) else (name, size)
        mask = None
        if src is not None and alpha > 0.0 and key is not None and key.feather > 0.0:
            mask = self._key_ramp(c, src, tkey, size, fit, key)
        out, fbo = self._frame_target(tkey, size)
        ctx = self.ctx
        fbo.use()
        ctx.viewport = (0, 0, *size)
        if src is None or alpha <= 0.0:
            ctx.clear(0.0, 0.0, 0.0, 0.0)
        else:
            mode = KEY_OFF if key is None else (KEY_HERE if mask is None else KEY_MASK)
            self._fit_pass(c, src, size, fit, alpha, key, mode, mask)
        now[cache] = out
        return out

    def _fit_pass(self, c: str, src: moderngl.Texture, size: tuple[int, int], fit: int,
                  alpha: float, key, mode: int, mask: moderngl.Texture | None = None) -> None:
        """One fit pass (`FIT_FS`) of channel `c`'s texture `src` into the
        bound target's `size`, blending off: key `mode` (`media_tex.KEY_*`)
        with `key`'s values (none read while it is `KEY_OFF`), `mask` the
        feathered ramp `KEY_MASK` reads."""
        prog, vao = self._fit_program()
        ctx = self.ctx
        uniforms: dict[str, Any] = {
            "u_src": 0, "u_scale": fit_scale(fit, tuple(src.size), size),
            "u_flip": int(self._media_textures().flipped(c)), "u_alpha": alpha,
            "u_key": int(mode), "u_keymask": 1 if mask is not None else 0}
        if mode != KEY_OFF:
            uniforms.update(u_measure=int(key.measure), u_level=float(key.level),
                            u_soft=float(key.soft), u_keep=int(key.keep),
                            u_invert=int(key.invert), u_ramp=int(getattr(key, "ramp", 0)))
        ctx.disable(moderngl.BLEND)
        try:
            src.use(location=0)
            if mask is not None:
                mask.use(location=1)
            for name, value in uniforms.items():
                prog[name].value = value
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.enable(moderngl.BLEND)

    def _key_ramp(self, c: str, src: moderngl.Texture, tkey, size: tuple[int, int], fit: int,
                  key) -> moderngl.Texture:
        """The feather: channel `c`'s ramp alone (`KEY_RAMP_OUT`) into a
        one-channel target of `size` under `(tkey, "key")`, blurred by
        `key.feather` px (`MaskPasses.feather`, under `(tkey, "key/feather")`).
        Returns the blurred ramp, which the fit pass reads 1:1."""
        ramp, rfbo = self._frame_target((tkey, "key"), size, components=1)
        rfbo.use()
        self.ctx.viewport = (0, 0, *size)
        self._fit_pass(c, src, size, fit, 1.0, key, KEY_RAMP_OUT)
        return self.mask_passes().feather(ramp, (tkey, "key/feather"), key.feather)

    def _fit_program(self) -> tuple[moderngl.Program, moderngl.VertexArray]:
        """The fit pass's program (`media_tex.FIT_FS`), built on first use."""
        prog, vao = getattr(self, "_fit_prog", None), getattr(self, "_fit_vao", None)
        if prog is not None and vao is not None:
            return prog, vao
        prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=FIT_FS)
        try:
            vao = self.ctx.vertex_array(prog, [])
        except Exception:
            prog.release()
            raise
        self._fit_prog, self._fit_vao = prog, vao
        return prog, vao

    def _refit(self, tex: moderngl.Texture, dst: moderngl.Framebuffer,
               crop: tuple[float, float, float, float] = (0.0, 0.0, 1.0, 1.0),
               fit: int = COVER, filter: str = "linear",
               clamp: tuple[float, float, float, float] | None = None,
               mip: bool = False) -> None:
        """`tex`'s `crop` (x0, y0, w, h in its GL uv) fitted by `fit`
        (`media_tex.FITS`) into `dst`'s viewport, blending off, the texels
        as they are (premultiplied in and out), transparent black outside
        the fit (`REFIT_FS`). `clamp` (min u, min v,
        max u, max v) bounds the samples (the crop itself when None). The
        filter is a sampler object's (`_sampler`: linear, or nearest; `mip`
        trilinear from mipmaps built here), so the texture's own filter —
        a shared one's, the scene's — is never changed. Blending is on
        again on every exit."""
        prog, vao = self._refit_program()
        ctx = self.ctx
        rect = tuple(dst.viewport)
        x0, y0, cw, ch = (float(v) for v in crop)
        lo_hi = clamp if clamp is not None else (x0, y0, x0 + cw, y0 + ch)
        sampler = self._sampler(filter, mip)
        dst.use()
        ctx.viewport = rect
        ctx.disable(moderngl.BLEND)
        try:
            if mip:
                was = tex.filter
                tex.build_mipmaps()
                tex.filter = was
            tex.use(location=0)
            sampler.use(location=0)
            prog["u_src"].value = 0
            prog["u_crop"].value = (x0, y0, cw, ch)
            prog["u_scale"].value = fit_scale(
                fit, (max(cw * tex.size[0], 1.0), max(ch * tex.size[1], 1.0)),
                (int(rect[2]), int(rect[3])))
            prog["u_clamp"].value = tuple(float(v) for v in lo_hi)
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            sampler.clear(location=0)
            ctx.enable(moderngl.BLEND)

    def _refit_program(self) -> tuple[moderngl.Program, moderngl.VertexArray]:
        """`_refit`'s program (`REFIT_FS`), built on first use (getattr: a
        renderer from before the refit has none)."""
        prog, vao = getattr(self, "_refit_prog", None), getattr(self, "_refit_vao", None)
        if prog is not None and vao is not None:
            return prog, vao
        prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=REFIT_FS)
        try:
            vao = self.ctx.vertex_array(prog, [])
        except Exception:
            prog.release()
            raise
        self._refit_prog, self._refit_vao = prog, vao
        return prog, vao

    def _sampler(self, filter: str = "linear", mip: bool = False
                 ) -> moderngl.Sampler:
        """A sampler object for `_refit`, made once per (filter, mip) and
        kept: clamped, linear (trilinear with `mip`) or nearest."""
        cache = self.__dict__.setdefault("_samplers", {})
        key = (filter, bool(mip))
        got = cache.get(key)
        if got is None:
            if filter == "nearest":
                f = (moderngl.NEAREST_MIPMAP_NEAREST if mip else moderngl.NEAREST,
                     moderngl.NEAREST)
            else:
                f = (moderngl.LINEAR_MIPMAP_LINEAR if mip else moderngl.LINEAR,
                     moderngl.LINEAR)
            got = cache[key] = self.ctx.sampler(repeat_x=False, repeat_y=False, filter=f)
        return got

    def _compose(self, v: OutputDraw, key: str | None,
                 frames: dict[str, moderngl.Texture | None], failed: set[str],
                 size: tuple[int, int]) -> None:
        """One view's picture: its end's frame (`key`, the end's name,
        `Shown`: `shown(scene)` …; already there when it was drawn
        direct; None, its ground), the poi's guide, the deck fade, its dim.
        Nothing else is laid over: the hands over a picture are in the
        frame (a composite's)."""
        ctx = self.ctx
        factor = clamp(getattr(self, "dim", 1.0) * float(v.switches.dim), 0.0, 1.0)
        # This output's mirror, its last step: the frame, whole
        flip = (bool(getattr(v.switches, "flip_x", False)),
                bool(getattr(v.switches, "flip_y", False)))
        frame = None if key is None or key in failed else frames.get(key)
        if v.target is None or getattr(v, "tap", None) is not None:
            if v.target is None and v.presenter is None:
                raise RuntimeError("a view needs a target or a presenter")
            # a presenter's hand-off — and a published
            # window's, which `_published` presents into its tap at the
            # capped size (the window itself is drawn below as ever)
            rx, ry, rw, rh = v.rect
            ix, iy, iw, ih = fit(size, (rw, rh))
            v.handoff = Handoff(frame, size, (rx + ix, ry + iy, iw, ih),
                                factor=factor,
                                bg_alpha=float(v.bg_alpha), flip=flip,
                                mix=getattr(v, "mix", None),
                                mix_k=float(getattr(v, "mix_k", 0.0)))
            if v.target is None:
                return
        tgt, rect = v.target, v.rect
        opaque = v.bg_alpha >= 1.0
        fx_, fy, fw, fh = fit(size, rect[2:])
        inner = (rect[0] + fx_, rect[1] + fy, fw, fh)
        if key is None or key in failed:
            tgt.use()
            ctx.viewport = rect
            ctx.clear(0.0, 0.0, 0.0, float(v.bg_alpha), viewport=rect)
        elif frame is not None:
            self._show(tgt, rect, inner, frame, size, opaque, float(v.bg_alpha), flip)
        # The poi's guide over the frame, never through the effects
        pg = getattr(self, "poi_guide", None)
        if pg is not None and pg.shown:
            try:
                pg.lay(tgt, inner, opaque=opaque, flip=flip)
            except Exception as e:  # noqa: BLE001
                pg.shown = False
                pg.error = f"poi guide: {type(e).__name__}: {e}"[:160]
                tgt.use()
                ctx.viewport = rect
        # the deck fade: the other deck's finished picture for
        # this output, before the dim, so a fade under a half-dim fades under
        # a half-dim. No fade on: the pass does not run
        mix = getattr(v, "mix", None)
        if mix is not None and float(getattr(v, "mix_k", 0.0)) > 0.0:
            self.mix_pass(tgt, rect, mix, float(v.mix_k), opaque=opaque)
        # the dim, after everything: whatever the output shows dims alike,
        # and no delay and no dream worker ever holds it. At 1 the pass does not run and the frame is
        # bit-identical
        dim = getattr(self, "dim", 1.0) * float(v.switches.dim)
        if dim < 1.0:
            self.dim_pass(tgt, rect, dim, opaque=opaque)

    def _show(self, tgt: moderngl.Framebuffer, rect: tuple, inner: tuple,
              tex: moderngl.Texture, size: tuple[int, int], opaque: bool,
              bg_alpha: float, flip: tuple[bool, bool] = (False, False)) -> None:
        """A frame texture onto `tgt`: 1:1 when `inner` is the frame's size,
        else scaled into `inner` with the rest of `rect` the ground;
        mirrored inside `inner` by `flip` (x, y)."""
        prog, vao = self._show_program()
        ctx = self.ctx
        tgt.use()
        if tuple(inner) != tuple(rect):
            ctx.clear(0.0, 0.0, 0.0, bg_alpha, viewport=rect)
        ctx.viewport = inner
        ctx.disable(moderngl.BLEND)
        try:
            tex.use(location=0)
            prog["u_src"].value = 0
            prog["u_scaled"].value = int(tuple(inner[2:]) != tuple(size))
            prog["u_origin"].value = (int(inner[0]), int(inner[1]))
            prog["u_opaque"].value = int(opaque)
            prog["u_flip"].value = (int(bool(flip[0])), int(bool(flip[1])))
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.enable(moderngl.BLEND)

    def _show_program(self) -> tuple[moderngl.Program, moderngl.VertexArray]:
        """The program that shows a frame texture, built on first use;
        getattr: a renderer from before the outputs has none."""
        prog, vao = getattr(self, "_show_prog", None), getattr(self, "_show_vao", None)
        if prog is not None and vao is not None:
            return prog, vao
        prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=SHOW_FS)
        try:
            vao = self.ctx.vertex_array(prog, [])
        except Exception:
            prog.release()
            raise
        self._show_prog, self._show_vao = prog, vao
        return prog, vao

    def lay(self, tex: moderngl.Texture | None, target: moderngl.Framebuffer, rect: tuple,
            blend: str = "over", alpha: float = 1.0, opaque: bool = True,
            flip: tuple[bool, bool] = (False, False), depth: moderngl.Texture | None = None,
            scene_depth: moderngl.Texture | None = None) -> bool:
        """A layer (`tex`, premultiplied, frame-sized) into `target`'s
        `rect` at `alpha` (the Composite node's blend): "over"
        — `Ghost.composite`'s blend and arithmetic, the same bytes — "add",
        "screen" (`src + dst·(1 − src)` in colour, alpha as over),
        or "depth": over, hidden where `scene_depth` is nearer than the
        layer's own `depth` (`LAYER_FS`, `LAYER_DEPTH_BIAS`; plain over when
        either depth is missing). On an opaque ground the target's alpha is
        left as it is; on a see-through one the layer adds its coverage
        (add: its colour only). Leaves `target` bound with `rect` and the
        frame's blend on, a raise included. False when there is no layer."""
        if tex is None:
            return False
        prog, vao = self._lay_program()
        ctx = self.ctx
        aware = blend == "depth" and depth is not None and scene_depth is not None
        try:
            target.use()
            ctx.viewport = tuple(rect)
            ctx.enable(moderngl.BLEND)
            one, inv = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
            if blend == "add":
                ctx.blend_func = ((one, one, moderngl.ZERO, one) if opaque else
                                  (one, one, one, inv))
            elif blend == "screen":
                inv_c = moderngl.ONE_MINUS_SRC_COLOR
                ctx.blend_func = ((one, inv_c, moderngl.ZERO, one) if opaque else
                                  (one, inv_c, one, inv))
            else:
                ctx.blend_func = ((one, inv, moderngl.ZERO, one) if opaque else
                                  (one, inv, one, inv))
            tex.use(location=0)
            prog["u_layer"].value = 0
            prog["u_alpha"].value = float(alpha)
            prog["u_flip"].value = (int(bool(flip[0])), int(bool(flip[1])))
            prog["u_depth_on"].value = int(aware)
            if aware:
                depth.use(location=1)
                scene_depth.use(location=2)
                prog["u_layer_depth"].value = 1
                prog["u_scene_depth"].value = 2
                prog["u_clip"].value = (float(EYE_NEAR), float(EYE_FAR))
                prog["u_bias"].value = float(LAYER_DEPTH_BIAS)
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            target.use()
            ctx.viewport = tuple(rect)
        return True

    def _lay_program(self) -> tuple[moderngl.Program, moderngl.VertexArray]:
        """`lay`'s program, built on first use (getattr: a renderer from
        before the layer pass has none)."""
        prog, vao = getattr(self, "_lay_prog", None), getattr(self, "_lay_vao", None)
        if prog is not None and vao is not None:
            return prog, vao
        prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=LAYER_FS)
        try:
            vao = self.ctx.vertex_array(prog, [])
        except Exception:
            prog.release()
            raise
        self._lay_prog, self._lay_vao = prog, vao
        return prog, vao

    def _frame_target(self, key, size: tuple[int, int], dtype: str = "f1",
                      components: int = 4
                      ) -> tuple[moderngl.Texture, moderngl.Framebuffer]:
        """The frame texture for an end (by its name): RGBA8 at the frame's size,
        LINEAR (a 1:1 show reads it by texelFetch), made on first use and
        again when the frame's size changes. A key that is
        `(name, size)` (a picture made at another size, `graph.Frame.key`)
        lives while some frame asks for it (`_prune_sized`) — as does
        any other key, after `SIZED_KEEP_FRAMES` idle.
        `dtype` "f2" a half-float one (a delay's picture refitted, which
        must not quantise); a stored texture of another dtype is made
        again. `components` 1 a one-channel one (a mask,
        `masks.MaskPasses`), likewise made again when it differs."""
        frames = getattr(self, "_frames", None)
        if frames is None:
            frames = self._frames = {}
        # Every key asked for is marked — a string
        # key (an end's `shown(...)`, a `#fit`) is pruned when idle as a
        # `(name, size)` one is, so a load leaves nothing of the last loadable patch
        self.__dict__.setdefault("_sized_used", set()).add(key)
        have = frames.get(key)
        if (have is not None and have[0].size == size
                and getattr(have[0], "dtype", "f1") == dtype
                and getattr(have[0], "components", 4) == components):
            return have
        if have is not None:
            for res in (have[1], have[0]):
                res.release()
            del frames[key]
        tex = (self.ctx.texture(size, components) if dtype == "f1"
               else self.ctx.texture(size, components, dtype=dtype))
        try:
            tex.repeat_x = tex.repeat_y = False
            tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            fbo = self.ctx.framebuffer(color_attachments=[tex])
        except Exception:
            tex.release()
            raise
        frames[key] = (tex, fbo)
        return tex, fbo

    def mask_passes(self) -> MaskPasses:
        """The mask passes (`masks.MaskPasses`): compiled on
        first ask and kept, handed `_frame_target` for their one-channel
        targets (late-bound, so a spy on it sees their asks too). What the
        graph's mask nodes paint through (`graph.MatteNode`, `MaskPicture`)."""
        got = self.__dict__.get("_mask_passes")
        if got is None:
            got = self._mask_passes = MaskPasses(
                self.ctx, lambda *a, **k: self._frame_target(*a, **k))
        return got

    def _release_frames(self) -> None:
        for tex, fbo in (getattr(self, "_frames", None) or {}).values():
            fbo.release()
            tex.release()
        self._frames = {}

    def pool_at(self, size: tuple[int, int], n: int
                ) -> list[tuple[moderngl.Texture, moderngl.Framebuffer]]:
        """The effects' half-float textures at `size`, at least `n` (`graph.Frame.pool`): a branch made at a size not the frame's —
        the faces' FACE_PIC², the pattern's layer at its channel's — paints
        through these, as one at the frame's size does through the chain's
        pool (`FxChain.pool`), so neither is made again for the other. Grown
        by appending; a size no frame asked for is released
        (`_prune_sized`)."""
        size = (int(size[0]), int(size[1]))
        pools = self.__dict__.setdefault("_pools", {})
        self.__dict__.setdefault("_pools_used", set()).add(size)
        pool = pools.setdefault(size, [])
        while len(pool) < n:
            tex = self.ctx.texture(size, 4, dtype="f2")
            try:
                tex.repeat_x = tex.repeat_y = False
                fbo = self.ctx.framebuffer(color_attachments=[tex])
            except Exception:
                tex.release()
                raise
            pool.append((tex, fbo))
        return list(pool)

    def _release_pools(self) -> None:
        for pool in (getattr(self, "_pools", None) or {}).values():
            for tex, fbo in pool:
                fbo.release()
                tex.release()
        self._pools = {}
        self._pools_used = set()

    def delay_pair(self, name: str) -> DelayPair:
        """Delay `name`'s pair, made on first ask and
        kept by name across graph rebuilds — an edit elsewhere on GRAPH
        does not cut the feedback; a loadable patch load does (`reset_delays`)
        (__dict__: a renderer from before the delays has none)."""
        pairs = self.__dict__.setdefault("_delays", {})
        got = pairs.get(name)
        if got is None:
            got = pairs[name] = DelayPair()
        elif not hasattr(got, "phase"):
            # a pair kept across a hot reload from before the delay's rate: the
            # fields it lacks, at their first-frame values (it takes afresh)
            got.kept = got.holds_any = False
            got.since, got.cell, got.phase, got.last_t = 0, None, 0.0, None
        return got

    def segmenter(self, name: str):
        """Segment node `name`'s worker (`segment.SegmentWorker`),
        made on its first need from `segment_cfg` and kept by name across
        graph rebuilds — or None on a renderer with no `segment_cfg`. Closed when
        no graph has held its node for `SIZED_KEEP_FRAMES` (`_tend_segments`)
        and in `close`. `segment_factory(cfg, name)`, when set, makes it
        instead (tests). segment.py is imported here, on the first need,
        never by graph.py nor on `import hyperspace.app`."""
        cfg = getattr(self, "segment_cfg", None)
        if cfg is None:
            return None
        workers = self.__dict__.setdefault("_segmenters", {})
        got = workers.get(name)
        if got is None:
            make = getattr(self, "segment_factory", None)
            if make is None:
                from . import segment

                make = segment.make_worker
            got = workers[name] = make(cfg, name)
        return got

    def motion_pair(self, name: str) -> DelayPair:
        """Segment node `name`'s background model in motion mode: a half-float pair on the delay's pattern (`DelayPair`), made on
        first ask and kept by name across graph rebuilds; the node writes
        one side and turns it once a frame. Released with its worker."""
        pairs = self.__dict__.setdefault("_motions", {})
        got = pairs.get(name)
        if got is None:
            got = pairs[name] = DelayPair()
        return got

    def _tend_segments(self, graph: Graph) -> None:
        """Once a frame: each worker and background model whose segment no
        node of `graph` is counts a frame idle, and goes at
        `SIZED_KEEP_FRAMES` (half a second at 60 fps) — the worker stopped
        (never joined here: its thread ends after any run in hand, `close`
        joins it at the exit), the pair released. Never raises."""
        workers = self.__dict__.get("_segmenters") or {}
        pairs = self.__dict__.get("_motions") or {}
        stopped = self.__dict__.get("_stopped")
        if stopped:                      # (those stopped earlier, once their threads end)
            self._stopped = [w for w in stopped if getattr(w, "alive", False)]
        if not workers and not pairs:
            return
        held = {n.name for n in getattr(graph, "nodes", {}).values()
                if isinstance(n, SegmentNode)}
        idle = self.__dict__.setdefault("_segment_idle", {})
        for name in {*workers, *pairs}:
            if name in held:
                idle.pop(name, None)
                continue
            idle[name] = idle.get(name, 0) + 1
            if idle[name] < SIZED_KEEP_FRAMES:
                continue
            del idle[name]
            try:
                w = workers.pop(name, None)
                if w is not None:
                    # (stopped, never joined here: the frame thread does not
                    # wait on a model's last run — `close` joins at the exit)
                    w.stop()
                    self.__dict__.setdefault("_stopped", []).append(w)
                pair = pairs.pop(name, None)
                if pair is not None:
                    pair.release()
            except Exception:  # noqa: BLE001, S110 — a lost context: nothing to free
                pass

    def close(self, timeout: float = 1.0) -> None:
        """This renderer's own segment workers closed (app.py's
        close list, at quit and restart) — all stopped first, then joined
        against one shared deadline of `timeout` seconds, the ones
        `_tend_segments` stopped earlier too — never anything another
        renderer shares. Threads
        only: the GL it holds goes with its context, which may not be
        current at this point of the exit."""
        workers = [*(self.__dict__.get("_segmenters") or {}).values(),
                   *(self.__dict__.get("_stopped") or [])]
        for w in workers:
            try:
                w.stop()
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass
        end = time.perf_counter() + timeout
        for w in workers:
            try:
                w.close(max(0.0, end - time.perf_counter()))
            except Exception:  # noqa: BLE001, S110 — teardown is best-effort
                pass
        self._segmenters = {}
        self._stopped = []

    def delay_stack(self, name: str):
        """Delay `name`'s stack (`stack.DelayStack`), made on a
        reader's first ask — it fills from the next turn — and kept while a
        reader asks each frame; None when the delay has no pair yet."""
        from .stack import DelayStack

        pair = self.delay_pair(name)
        if getattr(pair, "stack", None) is None:
            pair.stack = DelayStack()
        pair.stack.owner = id(self)            # this deck's budget (`stack.held`)
        pair.stack.idle = 0
        return pair.stack

    def _turn_stack(self, name: str, pair: DelayPair, committed: bool, reset: bool,
                    t: float | None) -> None:
        """A delay's stack at the turn — its clock moves; the
        picture its pair just took (at the delay's own rate, `graph.delay_due`)
        is kept (`DelayStack.commit`) at its depth (its `view.DelayState`); a load forgets it.
        One no reader asked for in `SIZED_KEEP_FRAMES` is released.
        Never raises: a stack that cannot be kept says why on `error`."""
        from . import stack as _stack
        from .stack import KEEPS_WHAT_FITS, OVER_BUDGET, frame_bytes

        stack = getattr(pair, "stack", None)
        if stack is None:
            return
        stack.idle += 1
        if stack.idle > SIZED_KEEP_FRAMES:
            stack.release()
            pair.stack = None
            return
        stack.tick(t)
        if reset:
            stack.reset()
        if not committed or pair.read is None:
            return
        st = (getattr(getattr(self, "_view_now", None), "nodes", None) or {}).get(name)
        depth = int(getattr(st, "depth", 1))
        size = tuple(pair.read[0].size)
        # (this deck's stacks on this context: each deck a budget of its own, so
        # neither starves the other in a crossfade)
        others = _stack.held(self.ctx, but=stack, owner=id(self))
        # past the budget it keeps the frames that fit, never none (the owner on
        # the Mac, hand check 960: past depth 36 the whole picture went black)
        room = max(0, (_stack.BUDGET - others) // frame_bytes(size))
        keep = min(depth, room)
        if stack.size == size and stack.depth > room:
            stack.release()                     # its old room is more than fits now
        if keep < 1:
            stack.release()
            stack.error = OVER_BUDGET.format(name=name, depth=depth, w=size[0], h=size[1],
                                             mb=frame_bytes(size) * depth / 2**20,
                                             budget=_stack.BUDGET / 2**20)
            return
        stack.error = "" if keep == depth else KEEPS_WHAT_FITS.format(
            name=name, keep=keep, depth=depth, w=size[0], h=size[1],
            budget=_stack.BUDGET / 2**20)
        try:
            stack.commit(self.ctx, pair.read[1], size, keep)
        except Exception as e:  # noqa: BLE001 — a stack must not take the frame down
            stack.error = f"{name}: {type(e).__name__}: {e}"[:160]

    def reset_delays(self) -> None:
        """A loadable patch load landed a new section —
        at the next turn every pair holds nothing (as on its first frame),
        so no trail of the last loadable patch shows in the new one. A GRAPH edit
        or rebuild does not ask: the feedback runs on across those. The
        textures are kept; only what they hold is forgotten."""
        self.__dict__["_delays_reset"] = True
        stylehook.forget(self.fx)           # nor a Style's last look
        transferhook.forget(self.fx)        # nor a Transfer's

    def _turn_delays(self, graph: Graph, t: float | None = None) -> None:
        """Once a frame, before the graph runs: every pair turns (a pair
        written last frame now reads it; one not written holds nothing). A
        pair whose delay is in no node of `graph` counts a frame idle and
        is released at `SIZED_KEEP_FRAMES`, with its refitted picture
        (`<name>#fit`); one in the graph is idle 0. After `reset_delays`
        (a load) every pair holds nothing this frame. Never raises."""
        pairs = getattr(self, "_delays", None)
        reset = getattr(self, "_delays_reset", False)
        if reset:
            self._delays_reset = False
        if not pairs:
            return
        if reset:
            for pair in pairs.values():
                pair.wrote = pair.kept = pair.holds_any = False   # (so `turn` holds nothing this frame)
        held = {n.name for n in getattr(graph, "nodes", {}).values() if isinstance(n, Delay)}
        for name in list(pairs):
            pair = pairs[name]
            committed = pair.wrote
            pair.turn()
            self._turn_stack(name, pair, committed and not reset, reset, t)
            if name in held:
                pair.idle = 0
                continue
            pair.idle += 1
            if pair.idle < SIZED_KEEP_FRAMES:
                continue
            del pairs[name]
            try:
                pair.release()
                fit = (getattr(self, "_frames", None) or {}).pop(name + "#fit", None)
                if fit is not None:
                    fit[1].release()
                    fit[0].release()
            except Exception:  # noqa: BLE001, S110 — a lost context: nothing to free
                pass

    def _prune_sized(self) -> None:
        """Once a frame, first: release the pools (`pool_at`) and the frame
        textures (every key — `(name, size)`, an end's `shown(...)`, a
        `#fit`, a channel's fit) that no frame has asked for in the last
        `SIZED_KEEP_FRAMES` — a channel whose clip changed size, a branch
        unwired, the loadable patch before a load — so pictures never pile up,
        and a switch flicked every frame between branches of other
        sizes reallocates nothing: the branch not picked keeps its
        textures for the next flick."""
        # (__dict__: a renderer from before a hot reload has no idle counts;
        # a key's count is the frames since it was last asked for)
        idle = self.__dict__.setdefault("_sized_idle", {})

        def stale(key, used: set) -> bool:
            if key[1] in used:
                idle.pop(key, None)
                return False
            idle[key] = idle.get(key, 0) + 1
            if idle[key] < SIZED_KEEP_FRAMES:
                return False
            del idle[key]
            return True

        pools = getattr(self, "_pools", None) or {}
        used = getattr(self, "_pools_used", None) or set()
        for size in [k for k in pools if stale(("pool", k), used)]:
            for tex, fbo in pools.pop(size):
                fbo.release()
                tex.release()
        self._pools_used = set()
        frames = getattr(self, "_frames", None) or {}
        used = getattr(self, "_sized_used", None)
        if used is None:
            used = self._sized_used = set()
        for key in [k for k in frames if stale(("frame", k), used)]:
            tex, fbo = frames.pop(key)
            try:
                fbo.release()
                tex.release()
            except Exception:  # noqa: BLE001, S110 — a lost context: nothing to free
                pass
        used.clear()

    def _hands_failed(self, e: Exception, target: moderngl.Framebuffer, vp: tuple,
                      ghost: Ghost | None = None) -> None:
        """The hands raised: say why (the first reason, kept, on the hands
        node's own `ghost`; none given, only the state is put back) and put
        back the state the frame's other passes expect."""
        if ghost is not None and not ghost.error:
            ghost.error = f"ghost hands: {type(e).__name__}: {e}"[:160]
        self._rebind(target, vp)

    def ghost_of(self, name: str) -> Ghost:
        """The `Ghost` that draws hands node `name` (`hands.1`, `hands.2`
        …), made on first ask over its state in `ghost_states` — the one
        the registry's `hands.<n>.*` params write (`loadable.GraphSection`);
        a fresh one, kept there, when none was handed over — reading the
        renderer's tracker and routing table. A state handed over again
        later replaces the Ghost."""
        ghosts = self.__dict__.setdefault("_ghosts", {})
        states = self.__dict__.setdefault("ghost_states", {})
        state = states.get(name)
        if state is None:
            state = states[name] = GhostState()
        gh = ghosts.get(name)
        if gh is None or gh.state is not state:
            if gh is not None:
                gh.release()
            gh = ghosts[name] = Ghost(self.ctx, state)
        gh.source = self.hands_tracker(name)
        gh.router = getattr(self, "hands_router", None)
        return gh

    def hands_tracker(self, name: str | None = None):
        """The tracker hands node `name` follows: the device its entry names
        (`Wiring.device_of`), or, naming none, the first hands device the registry has;
        `name` None, that one. None with no tracker — none listed, or the
        role named lists no open hands device — and nothing draws."""
        devices = getattr(self, "hands_devices", None)
        if devices is None:
            return None
        wiring = getattr(self, "wiring", None)
        role = wiring.device_of(name) if name is not None and wiring is not None else None
        return devices.hands_tracker(role)

    def made_ghosts(self) -> dict[str, Ghost]:
        """The hands nodes' `Ghost`s made so far, by node id (what a page
        reads an error off without making one)."""
        return dict(getattr(self, "_ghosts", None) or {})

    def drop_ghosts(self, keep: set[str] = frozenset()) -> None:
        """Release every hands node's `Ghost` not named in `keep`
        (a graph that no longer holds it, a hot reload)."""
        ghosts = getattr(self, "_ghosts", None) or {}
        for name in [n for n in ghosts if n not in keep]:
            ghosts.pop(name).release()

    @staticmethod
    def _view_failed(v: OutputDraw, what: str, e: Exception) -> None:
        if not v.error:
            v.error, v.exc = f"{what}: {type(e).__name__}: {e}"[:160], e

    def _rebind(self, target: moderngl.Framebuffer, vp: tuple) -> None:
        ctx = self.ctx
        ctx.disable(moderngl.DEPTH_TEST)
        target.use()
        ctx.viewport = tuple(vp)
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA

    def _face_picture(self, s: ViewState, t: float, paint=None,
                      name: str = SHAPE, key: str | None = None) -> moderngl.Texture | None:
        """The picture shape `name`'s faces show this frame, in a target of
        its own (`face_pics`, by `key`: none, the shape's id, its face input
        1's; another input's `graph.face_pic_key`), or None for "as ever"
        (the pattern per face). `paint` paints what the graph
        wires into `<name>.faces` (or the input `key` names) at FACE_PIC² into a framebuffer
        (`graph.Shape.prepare`) — from the pattern through effects, the
        faces' chain as it always ran: the seed (what face 0 shows: pattern
        and bitmap, premultiplied by its intensity) into the first texture,
        the effects one after another, the last into the picture — then
        the picture's mipmaps.

        None, with nothing run and nothing allocated, unless something is
        to be painted, the faces are on, there is a copy to draw and the
        face program built. A pass that raises is caught here: `face_error`
        says why, the frame is drawn as with the faces unwired, and the
        caller binds the scene's framebuffer next whatever this left bound."""
        # getattr: a renderer from before a hot reload has no face pictures
        pics = getattr(self, "face_pics", None)
        seed, vao = getattr(self, "_seed_prog", None), getattr(self, "_seed_vao", None)
        if (paint is None or pics is None or seed is None or vao is None
                or self._face_prog is None or not shape_of(s, name).faces):
            if key is None:
                self.face_error = ""     # no pass asked for: nothing is wrong with it
            return None
        pic = pics[name if key is None else key]
        ctx = self.ctx
        try:
            pic.ensure()
            paint(pic.fbo)
            pic.tex.build_mipmaps()
        except Exception as e:  # noqa: BLE001 — the faces' effects must not take the frame down
            self.face_error = f"faces: {type(e).__name__}: {e}"[:160]
            return None
        finally:
            ctx.enable(moderngl.BLEND)
        if key is None:
            self.face_error = ""
        return pic.tex

    def _face_pictures_into(self, prog, sh) -> None:
        """Hand face program `prog` the pictures the shape being drawn
        (state `sh`) prepared for this pass (`_pic`, `_pics_more`), each on
        its own unit (`FACE_UNITS`), its face table (`_face_table`) and how
        they sit (`face_map`); with none, `u_pic_on` 0 — the pattern."""
        put = fractal_gl.put
        sp = self.scene_pass_now()
        pics = (sp.pic, *sp.pics_more, None, None, None)[:len(FACE_UNITS)]
        if all(p is None for p in pics):
            put(prog, "u_pic_on", 0)
            return
        for tex, unit in zip(pics, FACE_UNITS):
            if tex is not None:
                tex.use(location=unit)
        put(prog, "u_pic_has", tuple(int(p is not None) for p in pics))
        table = tuple(sp.face_table)[:FACE_TABLE_MAX]
        put(prog, "u_face_n", len(table))
        if table:
            padded = [*table, *([0] * (-len(table) % 4))]
            rows = [tuple(padded[i:i + 4]) for i in range(0, len(padded), 4)]
            try:
                prog["u_face_tab"].write(np.asarray(
                    rows + [(0, 0, 0, 0)] * (FACE_TABLE_MAX // 4 - len(rows)), dtype="i4").tobytes())
            except KeyError:
                pass
        put(prog, "u_pic_on", 2 if int(sh.face_map) == SCREEN else 1)
        put(prog, "u_pic_fb", tuple(float(x) for x in self.scene.size))

    def _pattern_into(self, dst: moderngl.Framebuffer, s: ViewState, t: float,
                      media, name: str = PATTERN) -> None:
        """Pattern node `name` as a picture (`graph.PatternNode`): the
        seed — what face 0 shows, the pattern and `media` (the layer's
        (texture, GL row order) or None) over it, premultiplied by its
        intensity — into `dst` at its own viewport, blending off, as the
        faces' chain always seeded its first texture. Transparent black
        while the seed did not build. Leaves `dst` bound."""
        ctx = self.ctx
        seed, vao = getattr(self, "_seed_prog", None), getattr(self, "_seed_vao", None)
        dst.use()
        if seed is None or vao is None:
            ctx.clear(0.0, 0.0, 0.0, 0.0, viewport=tuple(dst.viewport))
            return
        ctx.disable(moderngl.BLEND)
        try:
            self._face_uniforms(seed, s, t, media=media, name=name)
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.enable(moderngl.BLEND)

    def _pattern_picture(self, s: ViewState, t: float, media,
                         name: str = PATTERN) -> moderngl.Texture:
        """Pattern node `name`'s picture as a texture: `_pattern_into` a
        FACE_PIC² `FaceTarget` of its own (`pattern_pics`), mipmapped — what
        a consumer that binds the pattern's picture reads (a composite)."""
        pic = self.pattern_pics[name]
        pic.ensure()
        self._pattern_into(pic.fbo, s, t, media, name)
        pic.tex.build_mipmaps()
        return pic.tex

    def _pattern_clock(self, s: ViewState, t: float, name: str | None = PATTERN) -> float:
        """Pattern node `name`'s clock, u_ptime (each pattern its own; None,
        faces that read no pattern): wall seconds times its SPEED input,
        integrated — so a SPEED that a lane moves changes how fast the
        pattern goes and never where it is (t · SPEED would jump the phase
        by t · ΔSPEED, minutes into a set). Moved once per new `t`: the
        seed and the face pass of one frame read the same value. The first
        call and a clock run backwards set it to t · SPEED, as if SPEED had
        always been what it is now. Synced (`PatternState.clock`), it is the
        source's cycle count instead, and SPEED plays no part; a removed LFO
        holds it."""
        speed = _speed(s, name)
        got = self._ptime.get(name)
        pat = pattern_of(s, name)
        if pat.clock != CLOCK_FREE and s.sources is not None:
            # synced: the source's cycle count, a second of the pattern a cycle
            at = synced_cycles(pat.clock, pat.division, pat.lfo, *s.sources)
            now = at[0] if at is not None else got[0] if got is not None else 0.0
            self._ptime[name] = (now, t)
            return now
        now = t * speed if got is None or t < got[1] else got[0] + (t - got[1]) * speed
        self._ptime[name] = (now, t)
        return now

    def _face_uniforms(self, p: moderngl.Program, s: ViewState, t: float,
                       ptime: float | None = None, media=_UNSET,
                       pat: PatternState | None = None, name: str | None = PATTERN) -> None:
        """What the pattern and the bitmap read, on `p` — the face program
        or the seed — with the bitmap's texture on unit 0: pattern node
        `name`'s state (`view.pattern_of`; None, the un-driven pattern), or
        `pat`. Its clock is the live one unless a still pins it (`ptime`); the clocks
        are set only if the patterns read them (an edit may not). `media`:
        the media layer's (texture, GL row order) or None, as the pattern
        node read it; left out, `_face_media`'s."""
        ps = pattern_of(s, name) if pat is None else pat
        if ptime is None:
            ptime = self._pattern_clock(s, t, name)
        bands = tuple(float(v) for v in (getattr(self, "bands", ()) or ())[:N_BANDS])
        for uni, v in (("u_time", t), ("u_ptime", ptime), ("u_nlevels", len(bands))):
            try:
                p[uni].value = v
            except KeyError:
                pass
        try:                        # trimmed by the driver, like u_mod below
            ub = p["u_levels"]
            n = getattr(ub, "array_length", N_BANDS) or N_BANDS
            ub.value = (bands + (0.0,) * N_BANDS)[:n]
        except KeyError:
            pass
        p["u_mode"].value = int(ps.mode)
        p["u_mix"].value = float(ps.mix)
        # the driver trims the array to the highest index a pattern
        # reads; upload exactly that many
        u_mod = p["u_mod"]
        u_mod.value = tuple(float(v) for v in ps.mod[: u_mod.array_length])
        # the media layer (a channel where the bitmap file
        # was), with the bitmap's alpha, size and path. Each uniform guarded:
        # a program that never reads the layer (an edit, a frozen test
        # program) has had them trimmed
        def put(name, value):
            try:
                p[name].value = value
            except KeyError:
                pass

        # (the layer is what the pattern's `media` reads — `media`,
        # handed in by the pattern node, else `_face_media`)
        if media is _UNSET:
            media = self._face_media(s, name) if ps.media_alpha > 0.0 else None
        got = media if ps.media_alpha > 0.0 else None
        put("u_bmp_on", int(got is not None))
        if got is not None:
            tex, upright = got
            tex.use(location=0)
            put("u_bitmap", 0)
            put("u_bmp_flip", int(upright))
            tw, th = tex.size
            put("u_bmp_scale", (ps.media_scale, ps.media_scale * th / tw))
            put("u_bmp_alpha", float(ps.media_alpha))
            # the layer's own path about the face centre — independent
            # of the instance-grid motion
            ph = float(ps.media_phase)    # media_rate integrated by the host
            if ps.media_path == 1:      # circle
                ox, oy = math.cos(ph), math.sin(ph)
            elif ps.media_path == 2:    # figure-8
                ox, oy = math.sin(ph), math.sin(2.0 * ph) * 0.5
            elif ps.media_path == 3:    # sway
                ox, oy = math.sin(ph), 0.0
            else:                      # still
                ox = oy = 0.0
            put("u_bmp_pos", (ps.media_amp * ox, ps.media_amp * oy))

    def _tile_program(self) -> tuple:
        """The program and vao a pattern tile or swatch is drawn with: the
        seed's fragment with the face index a uniform, from the patterns
        file as it is now — rebuilt after a save. A save that does not
        compile raises once and keeps the last good program, as the face
        program does (its own build says why on the panel); it is tried
        again after the next save, not once a frame. Raises while there
        has never been a good one."""
        old = self._ptile
        if old is None or old[2] != self._patterns_mtime:
            mtime = self._patterns_mtime
            # this save is tried whatever happens; the last good one stays
            self._ptile = (None, None, mtime) if old is None else (*old[:2], mtime)
            prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=_face_fragment(
                TILE_FS_HEAD, PATTERNS_GLSL.read_text(), SEED_FS_TAIL))
            self._ptile = (prog, self.ctx.vertex_array(prog, []), mtime)
            if old is not None and old[0] is not None:
                for res in old[:2]:
                    res.release()
        if self._ptile[0] is None:
            raise RuntimeError("patterns.glsl does not compile (the panel says why)")
        return self._ptile[:2]

    def _tile_draw(self, fbo: moderngl.Framebuffer, size: int, s: ViewState, t: float,
                   ptime: float, fid: float, opaque: bool = False,
                   pat: PatternState | None = None, name: str = PATTERN) -> None:
        """Face `fid`'s pattern for `s` (pattern node `name`'s; `pat` in
        place of its state), alone, into `fbo` (`size`²): the
        viewport and blending are put back, `fbo` is left bound. `opaque`
        keeps the alpha at 1 (a swatch the panel draws as it is: the
        premultiplied colour over black)."""
        ctx = self.ctx
        prog, vao = self._tile_program()
        self._face_uniforms(prog, s, t, ptime=ptime, pat=pat, name=name)
        try:
            prog["v_fid"].value = float(fid)
        except KeyError:                       # a pattern that ignores the face index
            pass
        fbo.color_mask = (True, True, True, True)
        fbo.use()
        vp = ctx.viewport
        ctx.viewport = (0, 0, size, size)
        ctx.clear(0.0, 0.0, 0.0, 1.0 if opaque else 0.0)
        ctx.disable(moderngl.BLEND)
        if opaque:
            # the alpha stays the clear's 1: moderngl sets the mask on use()
            fbo.color_mask = (True, True, True, False)
            fbo.use()
        try:
            vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            if opaque:
                fbo.color_mask = (True, True, True, True)
                fbo.use()               # the mask back on, for whatever binds next
            ctx.enable(moderngl.BLEND)
            ctx.viewport = vp

    def pattern_tile(self, s: ViewState, size: int = 128, t_now: float = 0.0,
                     fid: float = 0.0, name: str = PATTERN) -> np.ndarray:
        """What face `fid` shows of pattern node `name` in `s`, alone: `size`² RGB, the
        pattern premultiplied by its intensity over black — the seed pass's
        picture (FLAT is mid-grey) at a pinned time, its clock at
        `t_now` · SPEED (how far the pattern has gone by then; the live
        clock is not touched). For tools and tests (tools/pattern_sheet.py);
        raises when patterns.glsl does not compile. Leaves the viewport and
        blending as it found them; its own framebuffer stays bound."""
        fbo = self._tile_fbos.get(size)
        if fbo is None:
            fbo = self._tile_fbos[size] = self.ctx.framebuffer(
                color_attachments=[self.ctx.texture((size, size), 4)])
        self._tile_draw(fbo, size, s, t_now, t_now * _speed(s, name), fid, name=name)
        img = np.frombuffer(gpu.read_waiting(fbo, components=3), dtype=np.uint8).reshape(size, size, 3)
        return img[::-1].copy()

    # ---- the pattern panel's swatches: every mode, small, on the live inputs ----

    def want_swatches(self, name: str = PATTERN) -> None:
        """Pattern node `name`'s panel is on show: keep its swatches drawing
        for the next SWATCH_HOLD frames. Nothing is drawn while no page asks."""
        self._swatch_until = self._swatch_frame + SWATCH_HOLD
        self._swatch_of = name

    def swatch(self, mode: int, name: str | None = None) -> moderngl.Texture | None:
        """Mode `mode`'s swatch — SWATCH² RGBA, premultiplied, GL's way up —
        or None until one is drawn, or, given pattern node `name`, while the
        swatches drawn are another node's."""
        if name is not None and getattr(self, "_swatch_of", PATTERN) != name:
            return None
        got = self._swatches.get(mode)
        return None if got is None else got[0]

    def swatch_drawn(self, mode: int) -> int:
        """The swatch frame mode `mode`'s swatch was last drawn at (0: never):
        equal while its picture is unchanged."""
        return int(self.__dict__.get("_swatch_at", {}).get(mode, 0))

    def _swatch_step(self, s: ViewState, t: float) -> bool:
        """While a page wants them, one mode's swatch a frame, round robin:
        what face 0 shows of that mode on this view's inputs (its mix and
        bitmap aside), on the patterns' live clock — so a strip of them
        moves with the faces at 1/N_PATTERNS of the frame rate, for one small
        quad a frame. A failure says so in `swatch_error` and never costs
        the frame. True when it drew (another framebuffer is bound)."""
        self._swatch_frame += 1
        if self._swatch_frame > self._swatch_until:
            return False
        mode = self._swatch_next % N_PATTERNS
        self._swatch_next = mode + 1
        try:
            got = self._swatches.get(mode)
            if got is None:
                tex = self.ctx.texture((SWATCH, SWATCH), 4)
                tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
                got = self._swatches[mode] = (tex, self.ctx.framebuffer(color_attachments=[tex]))
            name = getattr(self, "_swatch_of", PATTERN)
            one = replace(pattern_of(s, name), mode=mode, mix=1.0, media_alpha=0.0)
            ptime = self._ptime.get(name, (0.0, 0.0))[0]
            self._tile_draw(got[1], SWATCH, s, t, ptime, 0.0, opaque=True, pat=one, name=name)
            self.__dict__.setdefault("_swatch_at", {})[mode] = self._swatch_frame
            self.swatch_error = ""
        except Exception as e:  # noqa: BLE001 — a swatch must not take the frame down
            self.swatch_error = f"swatch: {type(e).__name__}: {e}"[:160]
        return True

    def dim_pass(self, target: moderngl.Framebuffer, vp: tuple[int, int, int, int],
                 factor: float, opaque: bool = True) -> bool:
        """Multiply what is on `target`'s viewport `vp` by `factor` (0 black
        … 1 untouched): one full-screen triangle, blending only — nothing
        is read and nothing is drawn. On an opaque ground the colour scales
        and the alpha is left exactly as it was, so the Pepper's Ghost
        window stays opaque black; on overlay's see-through
        ground the frame is premultiplied, so colour and alpha both scale
        and the render fades off the desktop. The multiply is linear in the
        framebuffer's values; a curve for the bottom of the throw would go
        here, on `factor`.

        Leaves `target` bound with that viewport and the blend function as
        the scene pass sets it. A driver that refuses the program leaves
        the frame undimmed, says why once on `dim_error`, and is not asked
        again until a reload. True when it dimmed. Called once per frame
        with the master; each output calls it once with master ×
        that output's own dim."""
        ctx = self.ctx
        if getattr(self, "_dim_prog", None) is None and not self._build_dim():
            return False
        try:
            target.use()
            ctx.viewport = vp
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = (moderngl.ZERO, moderngl.SRC_ALPHA, moderngl.ZERO,
                              moderngl.ONE if opaque else moderngl.SRC_ALPHA)
            self._dim_prog["u_factor"].value = clamp(float(factor), 0.0, 1.0)
            self._dim_vao.render(moderngl.TRIANGLES, vertices=3)
        finally:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            target.use()
            ctx.viewport = vp
        return True

    def _build_dim(self) -> bool:
        """The dim's program and its (attribute-less) vertex array, both or
        neither; a failure is recorded, never raised, and not retried."""
        if getattr(self, "dim_error", ""):
            return False
        prog = None
        try:
            prog = self.ctx.program(vertex_shader=DIM_VS, fragment_shader=DIM_FS)
            vao = self.ctx.vertex_array(prog, [])
        except Exception as e:  # noqa: BLE001 — the dim must not take the frame down
            if prog is not None:
                prog.release()
            self.dim_error = f"dim: {type(e).__name__}: {e}"[:160]
            return False
        self._dim_prog, self._dim_vao = prog, vao
        return True

    def mix_pass(self, target: moderngl.Framebuffer, vp: tuple[int, int, int, int],
                 tex: moderngl.Texture, k: float, opaque: bool = True) -> bool:
        """The one fade: `tex`, another deck's finished picture
        for this output (premultiplied), mixed into what is on `target`'s
        viewport `vp` at `k`, linear — 0 what is there, 1 `tex`'s bytes. Two
        full-screen triangles beside `dim_pass`: what is there multiplied by
        1 − k, then `tex` × k added, so a transparent part of `tex` shows
        nothing of the leaving deck at 1. On an opaque ground alpha is left
        exactly as it was, as the dim leaves it.

        Before the dim (`_compose`), so the dim stays the last pass (decision
        28). Leaves `target` bound with that viewport and the scene pass's
        blend function. The program and its inputs are settled before anything
        is multiplied, so a refusal there leaves the on-air picture as it was.
        Whatever goes wrong is said on `mix_error` (the SYSTEM page shows it)
        and never raised; a program that will not build is not asked for again
        until a reload. True when it mixed."""
        ctx = self.ctx
        k = clamp(float(k), 0.0, 1.0)
        if getattr(self, "_mix_prog", None) is None and not self._build_mix():
            return False
        prog = self._mix_prog
        try:
            tex.use(location=0)
            prog["u_src"].value = 0
            prog["u_scaled"].value = int(tuple(tex.size) != tuple(vp[2:]))
            prog["u_origin"].value = (int(vp[0]), int(vp[1]))
            prog["u_k"].value = k
            if not self.dim_pass(target, vp, 1.0 - k, opaque=opaque):
                self.mix_error = f"mix: no dim to mix with: {self.dim_error}"[:160]
                return False
            target.use()
            ctx.viewport = vp
            ctx.enable(moderngl.BLEND)
            ctx.blend_func = (moderngl.ONE, moderngl.ONE,
                              moderngl.ZERO if opaque else moderngl.ONE, moderngl.ONE)
            self._mix_vao.render(moderngl.TRIANGLES, vertices=3)
        except Exception as e:  # noqa: BLE001 — the fade must not take the frame down
            self.mix_error = f"mix: {type(e).__name__}: {e}"[:160]
            return False
        finally:
            ctx.blend_func = moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA
            target.use()
            ctx.viewport = vp
        self.mix_error = ""
        return True

    def _build_mix(self) -> bool:
        """The mix's program and its (attribute-less) vertex array, both or
        neither; a failure is recorded, never raised, and not retried."""
        if getattr(self, "mix_error", ""):
            return False
        prog = None
        try:
            prog = self.ctx.program(vertex_shader=QUAD_VS, fragment_shader=MIX_FS)
            vao = self.ctx.vertex_array(prog, [])
        except Exception as e:  # noqa: BLE001 — the fade must not take the frame down
            if prog is not None:
                prog.release()
            self.mix_error = f"mix: {type(e).__name__}: {e}"[:160]
            return False
        self._mix_prog, self._mix_vao = prog, vao
        return True

    def _draw_cover(self, w: int, h: int) -> moderngl.Texture:
        """The faces again, solid, into the coverage mask — from the vertices
        the scene pass left in the face buffer. The framebuffer
        and viewport bound before are bound again after — a cut takes the
        cover now, pulled in the middle of another node's pass (an effect
        painting into its consumer), which binds its own target after."""
        ctx = self.ctx
        was, vp = ctx.fbo, tuple(ctx.viewport)
        try:
            return self._draw_cover_pass()
        finally:
            was.use()
            ctx.viewport = vp

    def _draw_cover_pass(self) -> moderngl.Texture:
        ctx = self.ctx
        self.cover.ensure(self.scene.size)
        self.cover.fbo.use()
        ctx.viewport = (0, 0, *self.scene.size)
        ctx.clear(0.0, 0.0, 0.0, 0.0)
        covers = getattr(self, "_covers", ())
        if covers:
            # each shape's faces as it drew them, in its scene's order
            ctx.disable(moderngl.BLEND)
            try:
                for draw in covers:
                    draw(self)
            finally:
                ctx.enable(moderngl.BLEND)
        return self.cover.tex

    def _draw_relief(self, w: int, h: int) -> moderngl.Texture:
        """The faces again, solid and depth-tested, into the relief
        (`ReliefTarget`) — from the vertices the scene pass left in the face
        buffer, as the cover is. The framebuffer, the viewport, the blend
        and the depth test are as they were after."""
        ctx = self.ctx
        was, vp = ctx.fbo, tuple(ctx.viewport)
        try:
            self.relief.ensure(self.scene.size)
            self.relief.fbo.use()
            ctx.viewport = (0, 0, *self.scene.size)
            self.relief.fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
            covers = getattr(self, "_covers", ())
            if covers:
                ctx.disable(moderngl.BLEND)
                ctx.enable(moderngl.DEPTH_TEST)
                try:
                    for draw in covers:
                        draw(self, relief=True)
                finally:
                    ctx.disable(moderngl.DEPTH_TEST)
                    ctx.enable(moderngl.BLEND)
            return self.relief.tex
        finally:
            if was is not None:
                was.use()
                ctx.viewport = vp

    def _faces_pattern(self) -> str | None:
        """The pattern node the faces drawn now read: the one the shape's
        `prepare` handed over (`_face_pattern`: a node id, or None for faces
        that read none), else, outside a frame, `PATTERN`."""
        got = getattr(self, "_face_pattern", False)
        if got is None or isinstance(got, str):
            return got
        return PATTERN

    @staticmethod
    def _mesh_cover(ps: PosedShape, inst: np.ndarray, mats: tuple,
                    verts: int) -> Callable[..., None]:
        """One shape's faces into the bound cover, or with `relief` into
        the bound relief (`RELIEF_VS`, its reach the posed points' farthest
        from its origin): the vertices of the pose it drew (`ps`), its
        copies' rows (`inst`) and the camera it drew them through (`mats`)
        — each its own, whatever was drawn after."""
        copies = len(inst)

        def draw(r: Renderer, relief: bool = False) -> None:
            r._upload_posed(ps)
            r._rows_into_ibuf(inst)
            prog, vao = (r._relief_prog, r._rvao) if relief else (r._cover_prog, r._cvao)
            cast(moderngl.Uniform, prog["u_vp"]).write(mats[0])
            cast(moderngl.Uniform, prog["u_model"]).write(mats[1])
            if relief:
                radius = float(np.linalg.norm(ps.sf.P, axis=1).max())
                cast(moderngl.Uniform, prog["u_radius"]).value = radius
            vao.render(moderngl.TRIANGLES, vertices=verts, instances=copies)
        return draw

    def clear_scene(self) -> None:
        """The scene's clear, into whatever is bound: the premultiplied
        ground (black at `bg_alpha`) and the depth to the far plane. The
        scene node clears once, before any of its geometry; `draw_shape`
        called on its own clears inside (`clear`).
        At `scene_ground` instead while a scene node sets it
        (0 laid over a picture)."""
        self.ctx.clear(*BG, self._scene_ground())

    def _scene_ground(self) -> float:
        """The scene's ground alpha: `scene_ground` while a scene node sets
        it (0, see-through laid over a picture), else `bg_alpha`."""
        g = getattr(self, "scene_ground", None)
        return float(g) if g is not None else float(getattr(self, "bg_alpha", 1.0))

    def draw_shape(
        self, s: ViewState, w: int, h: int, dpr: float = 1.0,
        t_now: float | None = None, clear: bool = True, camera: CameraState | None = None,
        copies: InstancesState | None = None, name: str = SHAPE,
    ) -> None:
        """Shape node `name`'s scene pass alone, into whatever is bound: clear, faces, edges,
        points. The pattern uniforms come from the pattern's state (`view.pattern_of`); `t_now` pins
        pattern time for deterministic renders. `copies` the shape's copies
        (an instancing node's state; None one copy). With their count at 0 it
        clears to the ground and draws nothing; the passes after it (cover,
        effects, ghost hands, dim) run as on any frame. Called on
        its own it shows no face picture, as it shows no frame effect: the
        faces' effects are `draw`'s (`_draw_frame` hands the picture over
        for the one scene pass it wraps).

        The camera path: the CPU takes the shape to 3D
        (`geometry.shape_model`), the GPU on to the clip through each
        copy's place in the shape's frame (its scale and centre: `_copies_of`,
        field.py), the shape's pose and the scene's camera (`camera`; None
        the current scene's, `camera_now`: `geometry.eye_matrix`). The
        see-through shape is painter-sorted
        as before and drawn with the depth test on but no depth written
        (whatever solid geometry is already in the depth buffer hides it;
        the hands), then `_depth_pass` writes its nearest visible
        surface for what comes after.

        `clear` False draws over what is bound — the scene node
        cleared it and drew the solid geometry (the hands) first, whose
        depth hides the shape behind them.

        `pose_shape` (the CPU half, once a frame) then
        `draw_posed` (through the scene's camera, once a scene)."""
        self.draw_posed(self.pose_shape(s, w, h, dpr, t_now, camera, name), s, camera,
                        clear=clear, copies=copies)

    def pose_shape(self, s: ViewState, w: int, h: int, dpr: float = 1.0,
                   t_now: float | None = None, camera: CameraState | None = None,
                   name: str = SHAPE) -> PosedShape:
        """Shape node `name`'s CPU half of the scene pass (one world, any number of
        cameras): its 4D turn and projection to 3D
        (`shapeframe.frame`), its painter sort and its depth cue, and the
        faces', edges' and points' vertices — none of it the eye's — made once
        a frame however many scenes see it (`graph.Shape.posed`), each drawing
        it through that camera (`draw_posed`). The painter sort, the depth
        cue and a fractal's cull are `camera`'s (None: the current scene's,
        `camera_now`; a standalone draw passes the camera it draws through),
        so a scene through another camera poses the shape again."""
        # the shape's world pose as the vertex shaders take it (column-major):
        # its node's pose ∘ the world's offset on its object (`World.placed`),
        # the turn the CPU gives the points taken out (`geometry.posed_model`:
        # its scale and position, then the offset in the world's axes,
        # `world.aligned`, None while it is the identity — the pose's scale
        # and position alone). The copies are placed in the shape's frame,
        # before it (`_copies_of`), so the offset moves the whole field
        sh = shape_of(s, name)
        zoom = max(sh.zoom, 1e-3)
        off = shapeframe.drawn_offset(sh, getattr(self, "world", None), name)
        model = posed_model(sh.pose, off)
        # what the shape is this frame (shapeframe.py): a fixed shape
        # its cached geometry, turned by its spin — a 3D shape with no W turn,
        # cueing on its depth toward the 3D camera —, a compound shape each
        # layer at its own fraction of the turn (the catalog), a fractal made
        # for the frame (fractal.py). The offset turns a 3D shape's cue; a fractal culls by it
        sf = shapeframe.frame(sh, w, h, off, self.camera_now(s) if camera is None else camera)
        g, P, w4, pd = sf.g, sf.P, sf.w4, sf.pd
        # a compound shape's per-layer weights (geometry._compound_style), else None
        st = sf.style
        ps = PosedShape(s=s, w=w, h=h, dpr=dpr, sf=sf, model=model, off=off,
                        t_m=self.now(t_now), name=name)

        if sf.cue is not None:
            # fixed ends (a fractal's: the octaves about the eye's distance),
            # so a cell's weight does not move with what else is drawn
            near, far = sf.cue
        else:
            near, far = pd.min(), pd.max()
        span = max(far - near, 1e-6)
        if span < DEPTH_FLOOR:
            # pd grows toward the eye, so `far` (pd.max) is the nearest
            # point and the brightest. A shape flat toward the eye (the Flow
            # mark, the Orbit face-on) has no depth to spread the cue over,
            # and its own sliver would leave it at its dimmest: the cue
            # spans DEPTH_FLOOR back from that nearest point instead, so it
            # draws at full weight. At span == DEPTH_FLOOR the two agree
            near, span = far - DEPTH_FLOOR, DEPTH_FLOOR
        E = g["E"]
        edepth = (pd[E[:, 0]] + pd[E[:, 1]]) * 0.5
        order = np.argsort(edepth, kind="stable")  # painter: far first

        t = (edepth[order] - near) / span
        dens_m = sf.dens_m        # (a fractal's: a constant, fractal.DENS_M)
        dens = clamp(340 / max(dens_m, 1), 0.42, 1)
        heavy = dens_m > 500
        B = sh.bright * dens
        alpha = np.clip((0.10 + 0.90 * t * t) * B, 0.015, 1)

        # the reference's depth- and brightness-scaled line width (CSS px)
        # at scale 1. With `shape.1.screen_strokes` off, in world space (the
        # default) it is scaled here by the shape's scale and in LINE_VS by
        # its copy's, so a stroke grows and shrinks with the shape and a
        # zoomed-out field thins out naturally; in screen
        # space it keeps its weight whatever the shape's size in the world.
        # The shape's strokes only: the hands are not drawn here —
        # their tubes are world-sized geometry (ghost.py WIRE_R / BONE_R) that
        # never follows shape.1.scale, and the hand lines are 1 px edges drawn
        # by ghost.Geometry, not by this width, in both modes
        screen_strokes = sh.screen_strokes
        # the shaders scale a stroke by its copy's scale (world space)
        wsc = 0.0 if screen_strokes else 1.0
        # and here by the shape's (a fractal's zoom is re-rooted as it grows
        # — fractal.step — so its strokes take their weight from the depth
        # cue alone: zoom_strokes)
        sz = 1.0 if screen_strokes or not sf.zoom_strokes else zoom
        wscale = clamp(0.75 + 0.35 * sh.bright, 0.6, 1.35)
        width = ((0.35 + 0.85 * t) if heavy else (0.5 + 1.5 * t)) * wscale
        if st is not None:
            # a scene: each edge's density, weight and width are its own
            # layer's, not the whole compound's
            em = st["e_m"][order]
            edens = np.clip(340 / np.maximum(em, 1), 0.42, 1)
            alpha = np.clip((0.10 + 0.90 * t * t) * sh.bright * edens, 0.015, 1)
            alpha = alpha * st["e_alpha"][order]
            width = np.where(em > 500, 0.35 + 0.85 * t, 0.5 + 1.5 * t) * wscale
            width = width * st["e_width"][order]
        # the edges' alpha: depth × brightness × density (floored above),
        # × the lines opacity — before the vertex fill, so the depth pass's
        # skip test (`_line_top`) sees the faded alpha. The shape's scale
        # (`sz`) is in the width; LINE_VS folds a sub-pixel width into alpha
        # per copy, as that test does
        width = width * sz
        alpha = alpha * sh.lines_alpha
        ps.near, ps.span, ps.dens, ps.heavy, ps.wscale, ps.wsc = near, span, dens, heavy, wscale, wsc

        if sh.faces:
            self._maybe_reload_patterns()
        if sf.walk is not None:
            # a fractal's cells are on the GPU (`_draw_cells`), nothing to make
            return ps

        # ---- face fills, under the wireframe (agent-validated prototype) ----
        if sh.faces and self._face_prog is not None:
            tris, tri_uv, tri_alpha = sf.faces()
            if len(tris):
                td = (pd[tris[:, 0]] + pd[tris[:, 1]] + pd[tris[:, 2]]) / 3.0
                torder = np.argsort(td, kind="stable")
                tt = (td[torder] - near) / span
                nfaces = int(tris[:, 3].max()) + 1
                fdens = min(1.0, 24.0 / max(nfaces, 1))
                fa = (0.010 + 0.055 * tt * tt) * sh.bright * (0.35 + 0.65 * fdens)
                to = tris[torder]
                weight = np.ones(len(tris))
                fw = None if st is None else st.get("f_alpha")
                if fw is not None:
                    fa = fa * fw[to[:, 3]]
                    weight = weight * fw[to[:, 3]]
                if tri_alpha is not None:
                    # each triangle's own weight (a fractal's solid: out as
                    # it splits, in the fog)
                    fa = fa * tri_alpha[torder]
                    weight = weight * tri_alpha[torder]
                uv = tri_uv[torder]
                turn = int(sh.face_turn)
                if turn != FIXED_TURN:
                    cam = self.camera_now(s) if camera is None else camera
                    spx = _screen_px(P, eye_matrix(w, h, cam.pose, cam.fov), model, w, h)
                    fid = to[:, 3]
                    theta, mirror, seen = face_turns(
                        uv, fid, np.stack([spx[to[:, k]] for k in range(3)], 1))
                    if turn == HANDOFF_TURN:
                        # how much each face is seen: its triangles' mean depth
                        # cue, squared as the face's alpha is
                        nf = len(theta)
                        vis = (np.bincount(fid, weights=tt, minlength=nf)
                               / np.maximum(np.bincount(fid, minlength=nf), 1))
                        vis = np.clip(vis, 0.0, 1.0) ** 2
                        held = self.__dict__.setdefault("_face_turns", {}).setdefault(
                            name, FaceTurns())
                        opacity = _faces_opacity(sh)
                        ids = self.__dict__.get("_face_ids")
                        cover = ids.counts(name, nf) if ids is not None else None
                        vis = handoff_seen(vis, cover, opacity)
                        if opacity > 0.0:
                            ps.face_ids = (name, nf)
                        theta, mirror = held.step((sh.form, nf), ps.t_m, theta, mirror, seen,
                                                  vis, float(sh.face_settle))
                    uv = turn_uv(uv, fid, theta, mirror, seen)
                fverts = np.empty((len(tris) * 3, 9), dtype=np.float32)
                for corner in range(3):
                    fverts[corner::3, 0:3] = P[to[:, corner]]
                    fverts[corner::3, 3] = w4[to[:, corner]]
                    fverts[corner::3, 4] = uv[:, corner, 0]
                    fverts[corner::3, 5] = uv[:, corner, 1]
                    fverts[corner::3, 6] = fa
                    fverts[corner::3, 7] = to[:, 3]
                    fverts[corner::3, 8] = weight
                # a fill is at most 2.8× its vertex alpha: the face shader's
                # shade is mix(1, 2.8·v.a, mix) with v clamped to [0, 1] in
                # FACE_PX, mix(shade, 2.8, ba) under a bitmap, and 2.8·t.a
                # from an RGBA8 picture, and its alpha is mixed from that
                # toward its weight by the opacity — the depth pass's skip
                # bound rests on that clamp (patterns.glsl cannot exceed it)
                k = _faces_opacity(sh)
                ps.fverts = fverts
                ps.f_top = float(fa.max()) * 2.8 * (1.0 - k) + float(weight.max()) * k

        if sh.lines:
            eo = E[order]
            m = g["m"]
            rgb = st["e_rgb"][order] if st is not None else (1.0, 1.0, 1.0)
            verts = np.empty((m * 4, 13), dtype=np.float32)
            for k in range(4):
                verts[k::4, 0:3] = P[eo[:, 0]]
                verts[k::4, 3:6] = P[eo[:, 1]]
                verts[k::4, 6:8] = _EDGE_CORNERS[k]
                verts[k::4, 8] = width
                verts[k::4, 9] = alpha
                verts[k::4, 10:13] = rgb
            ps.lverts = verts

        if sh.points and not g.get("curve"):   # a curve has no corners to dot
            # V's corners only: the rows after them (a pentagram's
            # crossings) are points a face needs, not corners to dot
            n = g.get("corners", g["n"])
            tp = (pd[:n] - near) / span
            order_p = np.argsort(pd[:n], kind="stable")
            # radius in framebuffer px (× dpr) at scale 1, × the shape's
            # scale in world space; POINT_VS scales it by the copy in world
            # space and rounds the diameter to whole pixels, as the point
            # sprites the quads replace were rasterised (the driver rounded
            # gl_PointSize — measured: with it the quads draw the sprites'
            # frame byte for byte, without it every dot grows)
            r = ((1.0 if heavy else 1.7) + 2.3 * tp * tp) * dpr * sz
            # the points' alpha: depth × brightness, floored, × the points
            # opacity after the floor — the one place it is derived
            PB = sh.bright * clamp(dens * 1.5, 0.55, 1)
            pa = np.clip((0.32 + 0.68 * tp) * PB, 0.05, 1) * sh.points_alpha
            prgb = RED
            if st is not None:
                # a layer's weight scales its points' alpha and size; a
                # tinted layer's points take its tint, the rest stay red
                pa = pa * st["p_alpha"]
                r = r * np.sqrt(st["p_alpha"])
                prgb = np.where(st["p_tinted"][:, None], st["p_rgb"], RED)[order_p]
            pverts = np.empty((n * 4, 10), dtype=np.float32)
            for k in range(4):
                pverts[k::4, 0:3] = P[order_p]
                pverts[k::4, 3:5] = _POINT_CORNERS[k]
                pverts[k::4, 5] = r[order_p]
                pverts[k::4, 6] = pa[order_p]
                pverts[k::4, 7:10] = prgb
            ps.pverts = pverts
        return ps

    def _upload_posed(self, ps: PosedShape) -> None:
        """A pose's vertices into the scene buffers, once: a second scene
        drawing the same pose this frame finds them there (`_in_bufs`)."""
        if self.__dict__.get("_in_bufs") is ps:
            return
        # (the quads' indices never change, so only a shape of more than the
        # buffer holds writes them)
        quads = max((len(v) // 4 for v in (ps.lverts, ps.pverts) if v is not None), default=0)
        indices = _quad_indices(quads) if quads * _QUAD.nbytes > self._qbuf.size else None
        for buf, rows in ((self._fbuf, ps.fverts), (self._lbuf, ps.lverts),
                          (self._pbuf, ps.pverts), (self._qbuf, indices)):
            if rows is not None:
                buf.orphan(rows.nbytes)
                buf.write(rows.tobytes())
        self._in_bufs = ps

    def _rows_into_ibuf(self, inst: np.ndarray) -> None:
        """The copies' rows `inst` into the instance buffer, unless they are
        what it holds (a scene's cover after another scene drew)."""
        if self.__dict__.get("_ibuf_holds") is inst:
            return
        self._ibuf.orphan(inst.nbytes)
        self._ibuf.write(inst.tobytes())
        self._ibuf_holds = inst

    def draw_posed(self, ps: PosedShape, s: ViewState, camera: CameraState | None = None,
                   clear: bool = True, copies: InstancesState | None = None) -> None:
        """A posed shape (`pose_shape`) into whatever is bound, through
        `camera` (a `view.CameraState`; None the current scene's,
        `camera_now`): the scene pass's GPU half — the camera's matrix, the
        copies it sees (`copies`, an instancing node's state, None one copy:
        `_copies_of`), the clear, the faces, the edges, the points and the
        depth pass. `s` is the view state the pose was made from. `clear`
        starts the pass's cover afresh; drawn over (False), the shape adds
        its faces to what the scene's other shapes left (`_covers`)."""
        cam = self.camera_now(s) if camera is None else camera
        sh = shape_of(s, ps.name)
        w, h, dpr, sf = ps.w, ps.h, ps.dpr, ps.sf
        g, P = sf.g, sf.P
        vp = eye_matrix(w, h, cam.pose, cam.fov)
        mats = (np.asarray(vp, dtype="f4").T.tobytes(),
                np.asarray(ps.model, dtype="f4").T.tobytes())
        self._scene_mats = mats
        eye_at = _eye_point(vp)
        copies = ONE_COPY if copies is None else copies
        n_inst, t_m = max(0, int(copies.count)), ps.t_m
        near, span, wsc = ps.near, ps.span, ps.wsc

        # premultiplied ground: black at bg_alpha, so SRC_ALPHA/ONE_MINUS
        # blending leaves the framebuffer correctly composited for a
        # transparent window (colour = Σ c·a, alpha = 1 − Π(1 − a)). The
        # clear clears the depth too (to the far plane)
        bg_alpha = self._scene_ground()       # (0 laid over a picture)
        if clear:
            self.ctx.clear(*BG, bg_alpha)
        # cut-through: the plain blend also blends alpha (a² + (1 − a)·dst),
        # so a faint fill lowers the ground's alpha and a transparent window
        # shows the desktop through it. Off: alpha composites over the ground
        # (a + (1 − a)·dst), never below it — the lowest layer shows instead.
        # Only on a see-through ground (overlay mode): on an opaque one the
        # frame stays alpha 1 everywhere, so the desktop never shows through
        # the window (the Pepper's Ghost rig)
        # Alpha is honest: the see-through *window*'s ground
        # (`bg_alpha`), never a laid-over scene's zero one (`scene_ground`):
        # a scene in a composite's `over`. There the plain blend squared the alpha
        # against a colour of c·a, so what lay under showed too much
        if getattr(self, "cut_through", True) and float(getattr(self, "bg_alpha", 1.0)) < 1.0:
            blend = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA)
        else:
            blend = (moderngl.SRC_ALPHA, moderngl.ONE_MINUS_SRC_ALPHA,
                     moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA)
        self.ctx.blend_func = blend

        self._point_verts = 0
        if clear:
            self._face_verts, self._copies, self._covers = 0, 0, ()
        if n_inst == 0:
            # no copies: the cleared ground is the scene. No vertex buffer is
            # written and nothing is bound here, so the caller's target and
            # the passes after this one are as on any other frame
            return
        # the copies: where each goes, how big, how bright — far to near,
        # those wholly off screen through this eye dropped (`_copies_of`)
        inst = self._copies_of(copies, w, h, P, vp, dpr, ps.model, place=sh, camera=cam)
        if not len(inst):
            return                     # every copy is off screen: the ground alone
        self._rows_into_ibuf(inst)
        drawn = len(inst)
        self._copies += drawn
        self._upload_posed(ps)
        pat = self._faces_pattern()
        # the see-through shape: tested against what depth is there, never
        # writing any (the painter order is its own order); `_depth_pass`
        # writes its visible surface afterwards
        fbo = self.ctx.fbo
        has_depth = getattr(fbo, "depth_attachment", None) is not None
        if has_depth:
            fbo.depth_mask = False
            fbo.use()
            self.ctx.enable(moderngl.DEPTH_TEST)
        draws: list[tuple] = []        # (vao, vertices, program, the most alpha a fragment has)
        solid = False                  # opaque faces, whose depth hides strokes behind them
        try:
            if sf.walk is not None:
                # a fractal on the GPU (fractal_gl.py): its cells, one
                # instance each, unsorted and additive
                self._draw_cells(sf, s, sh, pat, w, h, dpr, inst, mats, blend, near, span,
                                 ps.dens, ps.heavy, ps.wscale, wsc, t_m, draws)
            elif ps.fverts is not None and sh.faces and self._face_prog is not None:
                fverts = ps.fverts
                p = self._face_prog
                self._camera_uniforms(p, mats, -1.0)
                self._face_uniforms(p, s, t_m, name=pat)
                cast(moderngl.Uniform, p["u_solid"]).value = (_faces_opacity(sh), float(sh.bright))
                try:                    # a face program built without the facing has none
                    cast(moderngl.Uniform, p["u_eye"]).value = eye_at
                except KeyError:
                    pass
                if getattr(self, "_face_plain", False):
                    # `shape.faces` unwired — plain faces, no
                    # pattern and no media layer (mode 0: FACE_PX's flat face)
                    p["u_mode"].value = 0
                    try:
                        p["u_bmp_on"].value = 0
                    except KeyError:
                        pass
                # the faces' pictures, when the shape's prepare made any for
                # this pass: each on its own unit, per face or in screen
                # space. Set every frame — a program keeps its uniforms
                self._face_pictures_into(p, sh)
                vao, n = self._fvao, len(fverts)

                def faces() -> None:
                    vao.render(moderngl.TRIANGLES, vertices=n, instances=drawn)
                solid = self._solid_faces(fbo, has_depth and _faces_opacity(sh) >= 1.0, p,
                                          blend, faces)
                self._face_verts += len(fverts)
                self._covers = (*self._covers, self._mesh_cover(ps, inst, mats, len(fverts)))
                if not solid:          # opaque: their depth is written already
                    draws.append((self._fvao, len(fverts), p, ps.f_top))

            if sh.lines and sf.walk is None and ps.lverts is not None:
                verts = ps.lverts
                self._camera_uniforms(self._lines, mats, -1.0)
                self._lines["u_size"].value = (float(w), float(h))
                self._lines["u_wscale"].value = wsc
                n = len(verts) // 4 * len(_QUAD)
                stamped = None if solid else self._small_copies(ps, inst, vp, blend)
                if stamped is None:
                    self._lvao.render(moderngl.TRIANGLES, vertices=n, instances=drawn)
                    draws.append((self._lvao, n, self._lines, _line_top(verts, inst, wsc)))
                else:
                    # the small ones first: they are the far ones, but for a
                    # layout that gives its copies sizes of their own
                    self._copy_stamps().draw(stamped, n, mats, (float(w), float(h)), blend)
                    large = inst[~stamped.small]
                    if len(large):
                        def strokes(n: int = n) -> None:     # (the dots set their own `n`)
                            self._rows_into_ibuf(large)
                            self._lvao.render(moderngl.TRIANGLES, vertices=n, instances=len(large))
                            self._rows_into_ibuf(inst)
                        strokes()
                        draws.append((None, 0, self._lines, _line_top(verts, large, wsc), strokes))

            if sh.points and not g.get("curve") and sf.walk is None and ps.pverts is not None:
                pverts = ps.pverts
                self._camera_uniforms(self._points, mats, -1.0)
                vpx = self.ctx.viewport
                self._points["u_px"].value = (float(max(vpx[2], 1)), float(max(vpx[3], 1)))
                self._points["u_wscale"].value = wsc
                n, top = len(pverts) // 4 * len(_QUAD), _point_top(pverts, inst, wsc)
                if top > 0.0:              # (else every fragment of them is discarded)
                    self._pvao.render(moderngl.TRIANGLES, vertices=n, instances=drawn)
                    self._point_verts = n
                    draws.append((self._pvao, n, self._points, top))

            if has_depth:
                self._depth_pass(fbo, draws, mats, blend, drawn)
        finally:
            if has_depth:
                self.ctx.disable(moderngl.DEPTH_TEST)
                fbo.depth_mask = True
                fbo.use()
        if ps.face_ids is not None and ps.fverts is not None and sh.faces:
            # the hand-off's coverage, for the next pose (`FaceIds`): once,
            # through the first camera that draws this pose
            ids = self.__dict__.get("_face_ids")
            if ids is None:
                ids = self._face_ids = FaceIds(self.ctx, self._fbuf, self._ibuf)
            ids.draw(*ps.face_ids, mats, len(ps.fverts), drawn)
            ps.face_ids = None

    def _small_copies(self, ps: PosedShape, inst: np.ndarray, vp: np.ndarray, blend: tuple
                      ) -> copystamps.Plan | None:
        """The stamps that stand in for the strokes of `inst`'s small copies,
        or None to draw every stroke: they save too little, the strokes keep
        their weight on screen whatever the copy's size, the blend squares
        alpha (`cut_through`, which a premultiplied stamp cannot), or a small
        copy has strokes opaque enough for the depth pass."""
        if ps.wsc != 1.0 or len(blend) != 4 or ps.lverts is None:
            return None
        got = copystamps.plan(ps.sf.P, inst, vp, ps.model, ps.h, len(ps.lverts) // 4)
        if got is None or _line_top(ps.lverts, inst[got.small], ps.wsc) > DEPTH_ALPHA:
            return None
        return got

    def _copy_stamps(self) -> copystamps.CopyStamps:
        got = self.__dict__.get("_stamps")
        if got is None:
            got = self._stamps = copystamps.CopyStamps(self.ctx, self._lbuf, self._qbuf, LINE_FORMAT, LINE_FS)
        return got

    def _draw_cells(self, sf, s: ViewState, sh: ShapeState, pat: str | None, w: int, h: int,
                    dpr: float, inst: np.ndarray, mats: tuple, blend: tuple, near: float,
                    span: float, dens: float, heavy: bool, wscale: float, wsc: float,
                    t_m: float, draws: list) -> None:
        """A fractal's cells on the GPU (fractal_gl.py): the walk's
        rows uploaded, each mesh drawn once per cell and per copy — the
        faces, the lines, the dots, by the scene pass's own rules, which the
        vertex shaders apply — blended additively and not sorted. Adds the
        draws to `draws`, for the depth pass, and its faces' cover to
        `_covers`. `sh` is its shape's state, `pat` the pattern node its
        faces read. The CPU path (`fractal.geometry_of`, sorted) is the
        oracle the shaders are tested against."""
        cd = getattr(self, "_cells", None)
        if cd is None:
            cd = self._cells = fractal_gl.CellDraw(self.ctx, LINE_FS, POINT_FS, COVER_FS)
        wk = sf.walk
        spec = wk.spec
        name = _fractal.name_of(spec)
        cd.meshes(spec, name)
        cells = _fractal.cell_rows(wk)
        cd.upload(cells)
        # colour adds up, unsorted; alpha composites as the pass's own blend
        add = ((moderngl.SRC_ALPHA, moderngl.ONE) + tuple(blend[2:]) if len(blend) == 4
               else (moderngl.SRC_ALPHA, moderngl.ONE, moderngl.SRC_ALPHA,
                     moderngl.ONE_MINUS_SRC_ALPHA))
        fractal_gl.blend(self.ctx, add)

        put = fractal_gl.put

        def setup(prog) -> None:
            self._camera_uniforms(prog, mats, -1.0)
            fractal_gl.view_uniforms(prog, wk, near, span)

        try:
            if sh.faces and self._face_prog is not None:
                fp = cd.face_program(getattr(self, "_face_fs", ""))
                if fp is not None:
                    setup(fp)
                    self._face_uniforms(fp, s, t_m, name=pat)
                    if getattr(self, "_face_plain", False):
                        put(fp, "u_mode", 0)
                        put(fp, "u_bmp_on", 0)
                    self._face_pictures_into(fp, sh)
                    nfaces = int(spec.tri_face.max()) + 1
                    fdens = min(1.0, 24.0 / max(nfaces, 1))
                    k = _faces_opacity(sh)
                    put(fp, "u_face", (float(sh.bright), 0.35 + 0.65 * fdens))
                    put(fp, "u_solid", (k, float(sh.bright)))
                    put(fp, "u_eye", _eye_point(np.frombuffer(mats[0], "f4").reshape(4, 4).T))
                    # opaque faces blend over, not add, and their depth goes
                    # first, so they hide what is behind them unsorted
                    fbo = self.ctx.fbo
                    on = k >= 1.0 and getattr(fbo, "depth_attachment", None) is not None
                    go = None

                    def faces() -> None:
                        nonlocal go
                        if go is None:
                            go = cd.draw(name, "faces", "faces", fp, inst)
                        else:
                            go()
                    solid = self._solid_faces(fbo, on, fp, blend, faces, fade_blend=add)
                    fractal_gl.blend(self.ctx, add)
                    if go is not None:
                        if not solid:
                            # the most a fill's alpha can be (draw_shape's
                            # bound: 2.8 × its alpha, mixed toward its weight)
                            wmax = float(wk.face_a.max())
                            top = wmax * 0.065 * sh.bright * 2.8 * (1.0 - k) + wmax * k
                            draws.append((None, 0, fp, top, go))

                        def cover(_r, relief=False, cp=cd.cover, rows=inst, mats=mats,
                                  cells=cells):
                            # (its own cells: another fractal drawn after it
                            # left the instance buffers its own)
                            if relief:
                                return          # DEBT: relief-mesh-shapes-only
                            cd.upload(cells)
                            put(cp, "u_vp", mats[0])
                            put(cp, "u_model", mats[1])
                            fractal_gl.view_uniforms(cp, wk, near, span)
                            cd.draw(name, "faces", "faces", cp, rows)
                        self._covers = (*self._covers, cover)
            if sh.lines:
                lp = cd.lines
                setup(lp)
                put(lp, "u_size", (float(w), float(h)))
                put(lp, "u_wscale", wsc)
                put(lp, "u_stroke", (float(sh.bright * dens), float(wscale),
                                     float(sh.lines_alpha), 1.0 if heavy else 0.0))
                for mesh, kind in (("lines", "lines"), ("outline", "outline")):
                    go = cd.draw(name, mesh, kind, lp, inst)
                    if go is not None:
                        draws.append((None, 0, lp, float(sh.bright * dens) * sh.lines_alpha, go))
            if sh.points:
                pp = cd.points
                setup(pp)
                vpx = self.ctx.viewport
                put(pp, "u_px", (float(max(vpx[2], 1)), float(max(vpx[3], 1))))
                put(pp, "u_wscale", wsc)
                pb = sh.bright * clamp(dens * 1.5, 0.55, 1)
                put(pp, "u_dot", (float(pb), float(sh.points_alpha), float(dpr),
                                  1.0 if heavy else 0.0))
                put(pp, "u_rgb", tuple(float(x) for x in RED))
                for mesh, kind in (("dots", "lines"), ("corners", "corners")):
                    go = cd.draw(name, mesh, kind, pp, inst)
                    if go is not None:
                        draws.append((None, 0, pp, float(pb) * sh.points_alpha, go))
        finally:
            fractal_gl.blend(self.ctx, blend)

    def _solid_faces(self, fbo: moderngl.Framebuffer, on: bool, prog: moderngl.Program,
                     blend: tuple, draw: Callable[[], None],
                     fade_blend: tuple | None = None) -> bool:
        """The faces' draw, `draw()`; when `on` (`shape.1.faces_opacity` at 1,
        a depth buffer bound), opaque, in three passes: their depth alone,
        written only where a fragment covers fully (over `SOLID_ALPHA`);
        those fragments' colour over the pass's `blend`, depth-tested (≤)
        against it; then the fading fragments' colour (`fade_blend`, else
        `blend`), depth-tested, over the solid ones. Neither colour pass
        writes depth. A fully covering face hides what is behind it, the
        lines and points drawn after included, whatever order the faces
        come in; a fading one (a layer's weight, a fractal's fog) hides
        nothing and shows over a solid one behind it. Their depth is pushed
        back a little (polygon offset) so their own edges, at the same
        depth, stay in front. Returns `on`."""
        if not on:
            draw()
            return False
        ctx = cast(Any, self.ctx)
        depth_alpha = cast(moderngl.Uniform, prog["u_depth_alpha"])
        fading = cast(moderngl.Uniform, prog["u_fading"])
        ctx.polygon_offset = (1.0, 1.0)
        try:
            fbo.depth_mask = True
            fbo.use()
            ctx.blend_func = moderngl.ZERO, moderngl.ONE
            depth_alpha.value = SOLID_ALPHA
            draw()
            fbo.depth_mask = False
            fbo.use()
            ctx.blend_func = blend
            ctx.depth_func = "<="
            draw()                          # the solid fragments: still over SOLID_ALPHA
            depth_alpha.value = -1.0
            fading.value = 1
            ctx.blend_func = fade_blend or blend
            draw()
        finally:
            ctx.polygon_offset = (0.0, 0.0)
            ctx.depth_func = "<"
            depth_alpha.value = -1.0
            fading.value = 0
            ctx.blend_func = blend
            fbo.depth_mask = False
            fbo.use()
        return True

    def _depth_pass(self, fbo: moderngl.Framebuffer, draws: list[tuple], mats: tuple,
                    blend: tuple, copies: int = 1) -> None:
        """The shape's depth, after its colour: the same draws
        again with the colour left as it is (the blend keeps the
        destination) and depth written, only by fragments whose alpha is
        over `DEPTH_ALPHA` — the nearest visible surface. A draw none of
        whose fragments can reach the threshold is skipped (a plain fill
        never does at brightness 1)."""
        live = [d for d in draws if d[3] > DEPTH_ALPHA]
        if not live:
            return
        ctx = self.ctx
        fbo.depth_mask = True
        fbo.use()
        ctx.blend_func = moderngl.ZERO, moderngl.ONE
        try:
            for d in live:
                vao, n, prog = d[:3]
                prog["u_depth_alpha"].value = DEPTH_ALPHA
                if len(d) > 4:          # a draw of its own (the fractal's cells)
                    d[4]()
                else:
                    vao.render(moderngl.TRIANGLES, vertices=n, instances=copies)
        finally:
            for d in live:
                d[2]["u_depth_alpha"].value = -1.0
            ctx.blend_func = blend

    @staticmethod
    def _camera_uniforms(prog: moderngl.Program, mats: tuple, depth_alpha: float) -> None:
        """The scene's camera on a scene program: the eye and the world
        transform, and which pass (the colour pass: no depth threshold)."""
        prog["u_vp"].write(mats[0])
        prog["u_model"].write(mats[1])
        prog["u_depth_alpha"].value = depth_alpha

    def _field(self, copies, w: int, h: int, place, extent: float = SHAPE_EXTENT,
               ppu: float | None = None) -> np.ndarray:
        """The copies this scene pass lays out: `field.field`'s rows
        (centre px, scale, alpha), far to near, none culled — `copies` about
        `place` (the geometry they are copies of: its scale, position and
        turn), its position handed over in px, `ppu` px a world unit (None
        the default camera's, `SCALE`·min(w, h)). Its own method so a test
        can see what the pass was handed."""
        ppu = SCALE * min(w, h) if ppu is None else ppu
        return field(copies, w, h, _PanPx(place, ppu), extent=extent)

    def _copies_of(self, copies, w: int, h: int, P: np.ndarray, vp: np.ndarray, dpr: float,
                   model: np.ndarray, place, extent: float = SHAPE_EXTENT,
                   camera: CameraState | None = None) -> np.ndarray:
        """The instance rows for the scene pass, (m, 4) float32: each copy's
        centre in the geometry's own frame (x, y on its plane through its
        origin, y up), its scale and its alpha — what the geometry's pose,
        `model` (its world transform: `geometry.posed_model`, the world's
        offset on it), then places, so every layout is placed one way, the
        whole field moving with the pose. A copy wholly off screen is dropped
        (its bounding box's corners through `model` and the eye, `vp`).

        `copies` (an instancing node's `view.InstancesState`) are laid out
        by `field.field` in px through the default eye (SCALE·min(w, h) px a
        unit), so the field has one spacing in the world whatever the eye:
        about the geometry at its home (scale 1, at the origin, turned as
        it is), which is its own frame; a fitted field about the geometry
        as it stands — Fit chooses its rows and cells for the screen, so it
        is laid out through `camera`, the camera the copies are drawn
        through (`field_px_per_unit`; None the default camera) — then
        taken back into the geometry's frame through its scale and position.
        `place` is the geometry (`zoom`, `pan`, `turn()`, and whether
        its strokes are in screen space: the shape's `ShapeState`, a point
        cloud's `CloudState`); `extent` the cells its widest pose takes at
        scale 1 (`field.field`)."""
        zoom = max(float(place.zoom), 1e-3)
        pan = (float(place.pan[0]), float(place.pan[1]))
        fit = bool(copies.fit)
        ppu0 = field_px_per_unit(w, h, camera if fit else None)
        rows = self._field(copies, w, h, place if fit else _Home(place), extent, ppu0)
        if not len(rows):
            return np.zeros((0, 4), dtype=np.float32)
        inst = np.empty((len(rows), 4), dtype=np.float64)
        inst[:, 0] = (rows[:, 0] - w / 2) / ppu0
        inst[:, 1] = -(rows[:, 1] - h / 2) / ppu0
        inst[:, 2:] = rows[:, 2:]
        if fit:
            # laid out with the scale and position in it: into the geometry's frame
            inst[:, 0] = (inst[:, 0] - pan[0]) / zoom
            inst[:, 1] = (inst[:, 1] + pan[1]) / zoom
            inst[:, 2] = inst[:, 2] / zoom
            # its sizes too were made for the default camera's px a unit: a
            # camera that shows the origin larger draws each copy smaller in
            # the world, so it fills the same cell on screen
            k = ppu0 / (SCALE * min(w, h))
            if k != 1.0:
                inst[:, 2] = inst[:, 2] / k
        if len(P):
            # each copy's box (the geometry's bounding box × its scale + its
            # centre) through the pose and the eye: a box in front of the eye
            # projects inside its corners' projections, so this reach is exact
            # for the box; a corner at or behind the eye keeps the copy. The
            # pad is a stroke's reach past its vertices (a dot's radius, half
            # a line), × the copy's scale in the world in world-space strokes
            lo, hi = P.min(axis=0), P.max(axis=0)
            box = np.array([[x, y, z] for x in (lo[0], hi[0]) for y in (lo[1], hi[1])
                            for z in (lo[2], hi[2])])
            m = np.asarray(model, dtype=np.float64)
            local = (inst[:, 2, None, None] * box[None]
                     + np.c_[inst[:, :2], np.zeros(len(inst))][:, None])
            q = local @ m[:3, :3].T + m[:3, 3]
            c = q @ np.asarray(vp)[:3, :3].T + np.asarray(vp)[:, 3][:3]
            cw = q @ np.asarray(vp)[3, :3] + np.asarray(vp)[3, 3]
            front = (cw > EYE_NEAR).all(axis=1)
            cw = np.where(cw > EYE_NEAR, cw, 1.0)
            x = (c[..., 0] / cw + 1.0) * (w / 2)
            y = (1.0 - c[..., 1] / cw) * (h / 2)
            scale = (1.0 if getattr(place, "screen_strokes", False)
                     else np.maximum(inst[:, 2] * zoom, 1.0))
            pad = 6.0 * dpr * scale
            keep = ~front | ((x.max(axis=1) + pad >= 0) & (x.min(axis=1) - pad <= w)
                             & (y.max(axis=1) + pad >= 0) & (y.min(axis=1) - pad <= h))
            inst = inst[keep]
        return inst.astype(np.float32)


def _pub_name(p) -> str:
    return f"{getattr(p, 'kind', '?')} out {getattr(p, 'name', '?')}"


def _pub_failed(p, why: str, errors: dict) -> None:
    """`Renderer._publish`: publisher `p` failed for `why` — told
    (`fail`, when it has one: its status, said once) and recorded."""
    errors[_pub_name(p)] = why
    fail = getattr(p, "fail", None)
    if callable(fail):
        try:
            fail(why)
        except Exception:  # noqa: BLE001, S110 — telling it must not take the frame down
            pass


class _Home:
    """A placement at its home — scale 1, at the origin — turned as
    `place` is (its `turn`: a 3D lattice's): the geometry's own frame, which
    the copies are laid out in (`Renderer._copies_of`)."""

    def __init__(self, place):
        self.zoom, self.pan = 1.0, (0.0, 0.0)
        turn = getattr(place, "turn", None)
        self._turn = np.asarray(turn() if callable(turn) else np.eye(3), dtype=np.float64)

    def turn(self) -> np.ndarray:
        return self._turn


def field_px_per_unit(w: int, h: int, camera: CameraState | None = None) -> float:
    """Px a world unit spans at the world origin for laying copies out
    (`field.field`'s unit): the default camera's `SCALE`·min(w, h), scaled
    by how much larger `camera` (its field of view and the origin's depth
    before it, `geometry.origin_depth`) shows the origin than the default
    camera does. The default camera's is `SCALE`·min(w, h) exactly."""
    base = SCALE * min(w, h)
    if camera is None:
        return base
    k = ((math.tan(math.radians(EYE_FOV) / 2.0) * EYE_DISTANCE)
         / (math.tan(math.radians(float(camera.fov)) / 2.0) * origin_depth(camera.pose)))
    return base if k == 1.0 else base * k


class _PanPx:
    """A placement (`zoom`, `pan`, `turn`) whose position is in px
    (field.py's unit) — the world pan × `ppu`, the camera's
    (`field_px_per_unit`) — and is otherwise the placement itself."""

    def __init__(self, s, ppu: float):
        self._s = s
        pan = s.pan
        self.pan = (float(pan[0]) * ppu, float(pan[1]) * ppu)

    def __getattr__(self, name):
        return getattr(self._s, name)


N_PATTERNS = len(MODES)
SWATCH = 64         # px: a mode's swatch (want_swatches), drawn smaller on the pattern's panel
SWATCH_HOLD = 30    # frames the swatches keep drawing after the page last asked


def _speed(s: ViewState, name: str | None = PATTERN) -> float:
    """Pattern node `name`'s SPEED input (patterns.SPEED), never below a standstill."""
    mod = pattern_of(s, name).mod
    return max(float(mod[SPEED]), 0.0) if len(mod) > SPEED else 1.0


# a face's pattern on its own (Renderer.pattern_tile): the seed's fragment
# with the face index a uniform, so a tile can be any face
TILE_FS_HEAD = """
#version 330
in vec2 v_uv;
out vec4 f_color;
const float v_alpha = 1.0;
uniform float v_fid;
""" + FACE_UNIFORMS


def render_offscreen(
    s: ViewState, w: int = 1200, h: int = 800, ctx: moderngl.Context | None = None,
    t_now: float = 0.0, media=None, wiring: Wiring | None = None,
) -> np.ndarray:
    """Render one frame to an FBO; returns (h, w, 3) uint8. For tests/tools.
    Pattern time defaults to 0.0 so offscreen renders are deterministic.
    `media`: the channels the frame reads (`Renderer.media`), None for none;
    `wiring`: the graph's (`Renderer.wiring`; a channel on the faces is the
    wire `channel.<c> → pattern.1.media`). None means the factory frame
    (`framewords.factory_wiring`), never the renderer's, whose own is the
    empty frame."""
    own = ctx is None
    if own:
        ctx = moderngl.create_context(standalone=True)
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((w, h))])
    fbo.use()
    ctx.viewport = (0, 0, w, h)
    r = Renderer(ctx)
    r.media = media
    if wiring is None:
        wiring = factory_wiring()
    r.wiring = wiring
    r.draw(s, w, h, t_now=t_now)
    data = np.frombuffer(gpu.read_waiting(fbo, components=3), dtype=np.uint8).reshape(h, w, 3)[::-1]
    fbo.release()
    if own:
        ctx.release()
    return data.copy()
