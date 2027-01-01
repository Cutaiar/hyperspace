"""The Flow effect's Python half (`shaders/fx/flow.glsl`, `// @hook flow`):
the motion between the last frame and this one, estimated on the GPU.

What it does, in its pass (`run`, from `fx.FxChain.run_one`), once a chain
frame per instance:

- **copy** the input's brightness into the finest level of a pyramid at the
  instance's working size (`Size` px across, the input's aspect), and halve
  it `Levels − 1` times (`climb`);
- **match** coarse to fine, by Lucas–Kanade (`match`): at each level, for
  each pixel, the offset `d` that makes the last frame at `x + d` look like
  this frame at `x` over a window of `Window` px, refined `Steps` times from
  the coarser level's answer. The window's structure tensor is this frame's
  gradients, so it is made once a level (`GRAD_FS`); a pixel whose smaller
  eigenvalue is under `Detail` keeps the coarser answer (an edge or a flat
  patch says nothing about motion along it);
- **spread** the finest answer over `Spread` px, weighted by that eigenvalue,
  so flat areas move with the textured ones around them;
- **hold** it against last frame's held answer (`Hold`: 0 follows, 1 frozen);
- **draw** the file, the held answer bound on unit 2 (`u_flow`).

**Shared.** The pyramids belong to the picture, not the instance (`Pyramid`,
`key_of`): every Flow whose input is the same picture at the same working
size and Levels reads one, made once a chain frame by the first of them to
run. A picture is named by the node the graph says fed the pass
(`FxChain.fed_by`), never by its texture, which the chain's pool hands to
another picture later in the frame. The match is shared too: the first
instance with a given Window, Steps and Detail matches into its own levels,
and every later one with the same knobs on that pyramid reads its answer.
Spread, Hold, Out and Gain are each instance's own. A pass the graph names no
picture for has a pyramid of its own.

Offsets are in the frame's 0 … 1 units while matching, so a coarser level's
answer is read at a finer one as it is. The held answer is the offset per
1/60 s: this frame's divided by its interval in sixtieths (`FxChain.dt`, the
time between the two frames compared, which are always consecutive chain
frames), and Hold is the share kept per 1/60 s, so a patch looks alike at
any frame rate. The file turns it into motion in frame heights. The pyramids
swap at each advance: last frame's is the one matched against. A pyramid
not advanced on the chain's last frame has no last frame: its first answer
is no motion (and an instance's held answer decays from what it held by
`Hold`).

A second pass in the same chain frame (a preview, a second reader) draws
the answer it has and estimates nothing, so the last frame stays the
frame before. Everything lives on the chain (`FxChain.flow`), never at
module level, so a hot reload of this module drops it and it is made again.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, cast

import moderngl

from .glsl import QUAD_VS

FLOW_UNIT = 2               # the answer's texture unit (fx: 2 is a hook's)
MIN_SIDE = 8                # a level's smaller side never goes under this
MAX_WINDOW = 5              # the shader's loop bound for `Window`
STEP_LIMIT = 2.0            # px of its level one refinement may move at most
FRAME_S = 1.0 / 60.0        # the held answer's unit of time, and `dt` with none

# this frame's picture, brightness only, at the working size: the mean of
# the input over the working pixel's footprint (four taps about its middle)
LUMA_FS = """
#version 330
uniform sampler2D u_src;
uniform vec2 u_size;
in vec2 v_uv;
out vec4 f_color;
const vec3 LUMA = vec3(0.2126, 0.7152, 0.0722);
void main() {
    vec2 q = 0.25 / u_size;
    float y = 0.0;
    y += dot(texture(u_src, v_uv + vec2(-q.x, -q.y)).rgb, LUMA);
    y += dot(texture(u_src, v_uv + vec2( q.x, -q.y)).rgb, LUMA);
    y += dot(texture(u_src, v_uv + vec2(-q.x,  q.y)).rgb, LUMA);
    y += dot(texture(u_src, v_uv + vec2( q.x,  q.y)).rgb, LUMA);
    f_color = vec4(y * 0.25);
}
"""

# a level from the one finer: its 2 × 2 mean, one bilinear tap at their corner
DOWN_FS = """
#version 330
uniform sampler2D u_src;
in vec2 v_uv;
out vec4 f_color;
void main() { f_color = vec4(texture(u_src, v_uv).r); }
"""

# this frame's gradient at one level, central differences, per pixel of it
GRAD_FS = """
#version 330
uniform sampler2D u_cur;
uniform vec2 u_size;
in vec2 v_uv;
out vec4 f_color;
void main() {
    vec2 px = 1.0 / u_size;
    float gx = texture(u_cur, v_uv + vec2(px.x, 0.0)).r - texture(u_cur, v_uv - vec2(px.x, 0.0)).r;
    float gy = texture(u_cur, v_uv + vec2(0.0, px.y)).r - texture(u_cur, v_uv - vec2(0.0, px.y)).r;
    f_color = vec4(0.5 * gx, 0.5 * gy, 0.0, 0.0);
}
"""

# one level of the match. Out: the offset back (x, y, 0 … 1 across), the
# window's smaller eigenvalue per tap (z), 1 (w)
LK_FS = f"""
#version 330
uniform sampler2D u_prev;      // last frame, this level
uniform sampler2D u_cur;       // this frame, this level
uniform sampler2D u_grad;      // this frame's gradient, this level
uniform sampler2D u_init;      // the coarser level's answer
uniform int u_has_init;
uniform vec2 u_size;           // this level, px
uniform int u_window;
uniform int u_steps;
uniform float u_detail;
in vec2 v_uv;
out vec4 f_color;
void main() {{
    vec2 px = 1.0 / u_size;
    vec2 d = u_has_init != 0 ? texture(u_init, v_uv).xy : vec2(0.0);
    int r = clamp(u_window, 1, {MAX_WINDOW});
    float gxx = 0.0, gxy = 0.0, gyy = 0.0, n = 0.0;
    for (int j = -{MAX_WINDOW}; j <= {MAX_WINDOW}; j++) {{
        if (j < -r || j > r) continue;
        for (int i = -{MAX_WINDOW}; i <= {MAX_WINDOW}; i++) {{
            if (i < -r || i > r) continue;
            vec2 g = texture(u_grad, v_uv + vec2(i, j) * px).xy;
            gxx += g.x * g.x; gxy += g.x * g.y; gyy += g.y * g.y; n += 1.0;
        }}
    }}
    gxx /= n; gxy /= n; gyy /= n;
    float tr = gxx + gyy, det = gxx * gyy - gxy * gxy;
    float lmin = 0.5 * (tr - sqrt(max(tr * tr - 4.0 * det, 0.0)));
    if (lmin >= u_detail) {{
        for (int k = 0; k < u_steps; k++) {{
            float bx = 0.0, by = 0.0;
            for (int j = -{MAX_WINDOW}; j <= {MAX_WINDOW}; j++) {{
                if (j < -r || j > r) continue;
                for (int i = -{MAX_WINDOW}; i <= {MAX_WINDOW}; i++) {{
                    if (i < -r || i > r) continue;
                    vec2 p = v_uv + vec2(i, j) * px;
                    vec2 g = texture(u_grad, p).xy;
                    float e = texture(u_prev, p + d).r - texture(u_cur, p).r;
                    bx += g.x * e; by += g.y * e;
                }}
            }}
            bx /= n; by /= n;
            // G δ = −b, δ in px of this level
            vec2 delta = -vec2(gyy * bx - gxy * by, gxx * by - gxy * bx) / det;
            float len = length(delta);
            if (len > {STEP_LIMIT}) delta *= {STEP_LIMIT} / len;
            d += delta * px;
        }}
    }}
    f_color = vec4(d, lmin, 1.0);
}}
"""

# the finest answer smoothed over a radius, weighted by each tap's eigenvalue
SPREAD_FS = """
#version 330
uniform sampler2D u_flow;
uniform vec2 u_size;
uniform int u_spread;
uniform float u_detail;
in vec2 v_uv;
out vec4 f_color;
void main() {
    vec4 here = texture(u_flow, v_uv);
    if (u_spread <= 0) { f_color = here; return; }
    vec2 px = 1.0 / u_size;
    vec2 sum = vec2(0.0);
    float wsum = 0.0;
    for (int j = -8; j <= 8; j++) {
        if (abs(j) > u_spread) continue;
        for (int i = -8; i <= 8; i++) {
            if (abs(i) > u_spread) continue;
            vec4 f = texture(u_flow, v_uv + vec2(i, j) * px);
            float w = f.z / (f.z + u_detail) + 1e-3;
            sum += f.xy * w;
            wsum += w;
        }
    }
    f_color = vec4(sum / wsum, here.z, 1.0);
}
"""

# the answer held: mix(this frame's per 1/60 s, the held one, hold)
HOLD_FS = """
#version 330
uniform sampler2D u_new;
uniform sampler2D u_held;
uniform float u_hold;
uniform float u_per;           // this frame's offset × u_per: the offset per 1/60 s
in vec2 v_uv;
out vec4 f_color;
void main() {
    vec4 a = texture(u_new, v_uv), b = texture(u_held, v_uv);
    f_color = vec4(mix(a.xy * u_per, b.xy, clamp(u_hold, 0.0, 1.0)), a.z, 1.0);
}
"""

PROGRAMS = {"luma": LUMA_FS, "down": DOWN_FS, "grad": GRAD_FS, "lk": LK_FS,
            "spread": SPREAD_FS, "hold": HOLD_FS}

WARMING = "{w}×{h}, {n} levels · its first frame: no motion yet"
FLOWING = "{w}×{h}, {n} levels"


def working_size(width: int, size: tuple[int, int]) -> tuple[int, int]:
    """The finest level's size for `Size` `width` over an input of `size`:
    `width` px across (never more than the input), the input's aspect."""
    iw, ih = max(int(size[0]), 1), max(int(size[1]), 1)
    w = max(MIN_SIDE, min(int(width), iw))
    h = max(MIN_SIDE, round(w * ih / iw))
    return w, h


def level_sizes(size: tuple[int, int], levels: int) -> list[tuple[int, int]]:
    """Each level's size, finest first: halved while the smaller side stays at
    `MIN_SIDE` or more, `levels` of them at most (one at least)."""
    out = [size]
    while len(out) < max(1, int(levels)):
        w, h = out[-1]
        if min(w, h) // 2 < MIN_SIDE:
            break
        out.append((w // 2, h // 2))
    return out


class Target:
    """A float texture and its framebuffer, released together."""

    def __init__(self, ctx: moderngl.Context, size: tuple[int, int], components: int):
        self.tex = ctx.texture(size, components, dtype="f4")
        self.tex.repeat_x = self.tex.repeat_y = False
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        self.size = size

    def release(self) -> None:
        self.fbo.release()
        self.tex.release()


@dataclass
class Pyramid:
    """A picture's brightness pyramids, this frame's and the last, and this
    frame's gradients, at one working size: every Flow whose key matches reads
    it (`Gl.pyramid`). `answers`: this frame's Lucas–Kanade answer per
    (Window, Steps, Detail), the finest level's target of the instance that
    made it."""

    sizes: list[tuple[int, int]] = field(default_factory=list)
    cur: list[Target] = field(default_factory=list)       # this frame, brightness
    prev: list[Target] = field(default_factory=list)      # last frame, brightness
    grad: list[Target] = field(default_factory=list)
    has_prev = False
    last = -10                  # the chain frame it last advanced in
    answers: dict[tuple, Target] = field(default_factory=dict)

    def fit(self, ctx: moderngl.Context, sizes: list[tuple[int, int]]) -> None:
        if sizes == self.sizes and self.cur:
            return
        self.release()
        self.sizes = list(sizes)
        self.cur = [Target(ctx, s, 1) for s in sizes]
        self.prev = [Target(ctx, s, 1) for s in sizes]
        self.grad = [Target(ctx, s, 2) for s in sizes]

    def release(self) -> None:
        for t in (*self.cur, *self.prev, *self.grad):
            t.release()
        self.cur, self.prev, self.grad = [], [], []
        self.sizes = []
        self.has_prev = False
        self.answers = {}


@dataclass
class State:
    """One instance's own targets at its working size: each level's answer
    (when it matches for itself), the spread one and the held two."""

    sizes: list[tuple[int, int]] = field(default_factory=list)
    flow: list[Target] = field(default_factory=list)      # each level's answer
    spread: Target | None = None
    held: list[Target] = field(default_factory=list)      # two, swapped each estimate
    shown = 0                   # which of `held` is the answer
    last = -10                  # the chain frame it last took an answer in
    estimates = 0               # the frames it has taken an answer in

    def fit(self, ctx: moderngl.Context, sizes: list[tuple[int, int]]) -> None:
        """Made again, everything, when the levels change; the held answer is
        then no motion."""
        if sizes == self.sizes and self.flow:
            return
        self.release()
        self.sizes = list(sizes)
        self.flow = [Target(ctx, s, 4) for s in sizes]
        self.spread = Target(ctx, sizes[0], 4)
        self.held = [Target(ctx, sizes[0], 4) for _ in range(2)]
        for t in self.held:
            t.fbo.clear(0.0, 0.0, 0.0, 0.0)
        self.shown = 0

    def answer(self) -> moderngl.Texture | None:
        return self.held[self.shown].tex if self.held else None

    def release(self) -> None:
        for t in (*self.flow, *self.held):
            t.release()
        if self.spread is not None:
            self.spread.release()
        self.flow, self.held = [], []
        self.spread = None
        self.sizes = []


class Gl:
    """Everything this module made on one chain's context: its programs, each
    instance's `State` and the pyramids they read. Lives on the chain
    (`FxChain.flow`). `advances` and `matches` count the pyramids made and the
    Lucas–Kanade answers matched, every frame's, for what shares one."""

    def __init__(self) -> None:
        self.states: dict[str, State] = {}
        self.pyramids: dict[tuple, Pyramid] = {}
        self.progs: dict[str, tuple[moderngl.Program, moderngl.VertexArray]] = {}
        self.advances = 0
        self.matches = 0

    def state(self, name: str) -> State:
        got = self.states.get(name)
        if got is None:
            got = self.states[name] = State()
        return got

    def pyramid(self, key: tuple) -> Pyramid:
        got = self.pyramids.get(key)
        if got is None:
            got = self.pyramids[key] = Pyramid()
        return got

    def prog(self, ctx: moderngl.Context, key: str) -> tuple[moderngl.Program, moderngl.VertexArray]:
        got = self.progs.get(key)
        if got is None:
            p = ctx.program(vertex_shader=QUAD_VS, fragment_shader=PROGRAMS[key])
            got = self.progs[key] = (p, ctx.vertex_array(p, []))
        return got

    def prune(self, names, frame: int) -> None:
        """Release every instance's objects that is not among `names`, and
        every pyramid not advanced in the chain frame before `frame` (it has
        no last frame to match against)."""
        for name in [n for n in self.states if n not in names]:
            self.states.pop(name).release()
        for key in [k for k, p in self.pyramids.items() if p.last < frame - 1]:
            self.pyramids.pop(key).release()

    def release(self) -> None:
        for s in self.states.values():
            s.release()
        self.states.clear()
        for p in self.pyramids.values():
            p.release()
        self.pyramids.clear()
        for p, vao in self.progs.values():
            vao.release()
            p.release()
        self.progs.clear()


def gl_of(chain) -> Gl:
    got = getattr(chain, "flow", None)
    if not isinstance(got, Gl):
        if got is not None:
            got.release()
        got = chain.flow = Gl()
    return got


def tick(chain) -> None:
    """Once a frame (`FxChain.tick`): free the objects of instances that no
    longer exist, and drop them all after a hot reload of this module."""
    gl = getattr(chain, "flow", None)
    if gl is None:
        return
    if not isinstance(gl, Gl):
        gl.release()
        chain.flow = None
        return
    if gl.states or gl.pyramids:
        gl.prune(chain.state.specs, int(getattr(chain, "_frame", 0)))


def release(chain) -> None:
    gl = getattr(chain, "flow", None)
    if gl is not None:
        gl.release()
        chain.flow = None


def advance(spec, values: dict, dt: float) -> None:
    """No drives: the motion is the picture's."""


def _say(chain, name: str, words: str) -> None:
    said = getattr(chain, "said", None)
    if isinstance(said, dict):
        said[name] = words


def _set(prog: moderngl.Program, name: str, value: Any) -> None:
    if name in prog:
        cast(moderngl.Uniform, prog[name]).value = value


def _pass(ctx: moderngl.Context, gl: Gl, key: str, dst: Target,
          textures: dict[str, moderngl.Texture], **uniforms: Any) -> None:
    """One fullscreen pass of program `key` into `dst`, each named sampler
    bound on its own unit from 0."""
    prog, vao = gl.prog(ctx, key)
    dst.fbo.use()
    ctx.viewport = (0, 0, *dst.size)
    for unit, (uname, tex) in enumerate(textures.items()):
        tex.use(location=unit)
        _set(prog, uname, unit)
    for k, v in uniforms.items():
        _set(prog, k, v)
    vao.render(moderngl.TRIANGLES, vertices=3)


def key_of(name: str, source, src: moderngl.Texture, sizes: list[tuple[int, int]]) -> tuple:
    """The pyramid an instance reads: one per picture and working size. A
    picture is named by the node that fed it (`FxChain.fed_by`), with its
    size; a pass with no such name reads a pyramid of its own."""
    if source is None:
        return ("own", name, tuple(sizes))
    return ("from", source, tuple(src.size), tuple(sizes))


def climb(chain, pyr: Pyramid, src: moderngl.Texture, now: int) -> None:
    """This chain frame's brightness pyramid and gradients from `src`; last
    frame's becomes the one matched against, if it advanced then."""
    ctx = chain.ctx
    gl = gl_of(chain)
    pyr.has_prev = pyr.last == now - 1
    pyr.prev, pyr.cur = pyr.cur, pyr.prev
    pyr.answers = {}
    pyr.last = now
    sizes = pyr.sizes
    _pass(ctx, gl, "luma", pyr.cur[0], {"u_src": src}, u_size=tuple(float(x) for x in sizes[0]))
    for i in range(1, len(sizes)):
        _pass(ctx, gl, "down", pyr.cur[i], {"u_src": pyr.cur[i - 1].tex})
    if pyr.has_prev:
        for i, size in enumerate(sizes):
            _pass(ctx, gl, "grad", pyr.grad[i], {"u_cur": pyr.cur[i].tex},
                  u_size=tuple(float(x) for x in size))
    gl.advances += 1


def match(chain, pyr: Pyramid, st: State, values) -> Target:
    """This frame's answer for the instance's Window, Steps and Detail: the one
    already matched on `pyr` this frame with those knobs, else matched coarse
    to fine into the instance's own levels (no motion without a last frame)."""
    knobs = (int(values["window"]), int(values["steps"]), float(values["detail"]))
    got = pyr.answers.get(knobs)
    if got is not None:
        return got
    ctx = chain.ctx
    gl = gl_of(chain)
    sizes = pyr.sizes
    if pyr.has_prev:
        for i in reversed(range(len(sizes))):
            coarser = st.flow[i + 1].tex if i + 1 < len(sizes) else st.flow[i].tex
            _pass(ctx, gl, "lk", st.flow[i],
                  {"u_prev": pyr.prev[i].tex, "u_cur": pyr.cur[i].tex, "u_grad": pyr.grad[i].tex,
                   "u_init": coarser},
                  u_has_init=int(i + 1 < len(sizes)), u_size=tuple(float(x) for x in sizes[i]),
                  u_window=knobs[0], u_steps=knobs[1], u_detail=knobs[2])
        gl.matches += 1
    else:
        st.flow[0].fbo.clear(0.0, 0.0, 0.0, 0.0)
    pyr.answers[knobs] = st.flow[0]
    return st.flow[0]


def estimate(chain, st: State, values, answer: Target) -> None:
    """The instance's held answer from this frame's `answer`: spread over its
    Spread, turned from this frame's interval to per 1/60 s, and held against
    the last by its Hold (a share per 1/60 s)."""
    ctx = chain.ctx
    gl = gl_of(chain)
    frames = float(getattr(chain, "dt", FRAME_S)) / FRAME_S
    assert st.spread is not None
    _pass(ctx, gl, "spread", st.spread, {"u_flow": answer.tex},
          u_size=tuple(float(x) for x in st.sizes[0]), u_spread=int(values["spread"]),
          u_detail=float(values["detail"]))
    nxt = 1 - st.shown
    hold = min(max(float(values["hold"]), 0.0), 1.0)
    _pass(ctx, gl, "hold", st.held[nxt], {"u_new": st.spread.tex, "u_held": st.held[st.shown].tex},
          u_hold=hold ** frames, u_per=1.0 / frames)
    st.shown = nxt
    st.estimates += 1


def run(chain, name: str, prog: moderngl.Program, vao: moderngl.VertexArray,
        src: moderngl.Texture, dst: moderngl.Framebuffer, aux: moderngl.Texture | None = None) -> None:
    """The Flow's pass (module docstring): take an answer once a chain frame,
    then draw the file with the held answer on unit 2."""
    ctx = chain.ctx
    gl = gl_of(chain)
    st = gl.state(name)
    values = chain.state.nodes[name]
    now = int(getattr(chain, "_frame", 0))
    vp = tuple(dst.viewport)
    if st.last != now:
        sizes = level_sizes(working_size(int(values["size"]), tuple(src.size)), int(values["levels"]))
        pyr = gl.pyramid(key_of(name, getattr(chain, "fed_by", None), src, sizes))
        pyr.fit(ctx, sizes)
        st.fit(ctx, sizes)
        if pyr.last != now:
            climb(chain, pyr, src, now)
        estimate(chain, st, values, match(chain, pyr, st, values))
        st.last = now
        w, h = sizes[0]
        _say(chain, name, (FLOWING if pyr.has_prev else WARMING).format(w=w, h=h, n=len(sizes)))
        dst.use()
        ctx.viewport = vp
        src.use(location=0)
    answer = st.answer()
    on = int(answer is not None)
    if answer is not None:
        answer.use(location=FLOW_UNIT)
    _set(prog, "u_flow", FLOW_UNIT)
    _set(prog, "u_flow_on", on)
    vao.render(moderngl.TRIANGLES, vertices=3)
