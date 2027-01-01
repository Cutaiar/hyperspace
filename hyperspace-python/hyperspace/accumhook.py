"""The Accumulate effect's Python half (`shaders/fx/accumulate.glsl`,
`// @hook accumulate`): a field that remembers what it held and adds its input
to it, so a push becomes a speed.

Once a chain frame per instance (`run`, from `fx.FxChain.run_one`) the field on
its input is stepped into what it held, in float32, at the input's size:

    s   = this frame's interval in sixtieths of a second (`FxChain.dt`)
    h   = what it held, read where it came from when Carry moves it along itself
    v   = h · Keep^s + in · gain(s)           gain = (1 − Keep^s) / −ln Keep, or s at Keep 1
    v   = v scaled down to Limit when longer (none at Limit 0)

Carry reads back along the held vector at each pixel (semi-Lagrangian), so
what rides on a flow is carried by it; a pixel holding no speed reads itself,
so a lone patch moving into still field erodes from behind and does not
advance.

`gain` is the exact answer to dv/dt = in − λv over the frame for an input held
steady through it (Keep = e^−λ per 1/60 s), so a steady push builds up alike at
30, 60 and 120 frames a second and settles at in / λ when Keep is under 1. A
vector field is held as a pair, a scalar as its value; the input's kind is the
output's. Mode freeze keeps what it holds and adds nothing; empty holds nothing.

Then the file's own pass draws what it holds, bound on unit 2 (`u_held`). A
second pass in the same chain frame draws it again and steps nothing. What it
holds is made again, empty, when the input's size changes. Everything lives on
the chain (`FxChain.accum`), never at module level, so a hot reload of this
module drops it and it is made again.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, cast

import moderngl

from .glsl import QUAD_VS

HELD_UNIT = 2               # what it holds, for the file's pass (fx: 2 is a hook's)
FRAME_S = 1.0 / 60.0        # the unit of time Keep and the input are per
MODES = ("build", "freeze", "empty")

STEP_FS = """
#version 330
uniform sampler2D u_in;      // the field on its input, at the held size
uniform sampler2D u_held;    // what it held, LINEAR for Carry's read between texels
uniform float u_keep_s;      // Keep^s
uniform float u_gain;        // what this frame's input adds, per its value
uniform float u_limit;       // the most it may hold; 0 none
uniform float u_carry;       // Carry × s: how far along itself it moves
uniform float u_aspect;      // width over height
in vec2 v_uv;
out vec4 f_color;
void main() {
    ivec2 p = ivec2(gl_FragCoord.xy);
    vec4 f = texelFetch(u_in, p, 0);
    vec4 h = texelFetch(u_held, p, 0);
    bool vec = f.a > 0.5;
    if (vec && u_carry > 0.0) {
        // frame heights → 0 … 1 across, x with the aspect, as Mosh drags
        h = texture(u_held, v_uv - h.xy * u_carry * vec2(1.0 / u_aspect, 1.0));
    }
    vec2 v = h.xy * u_keep_s + f.xy * u_gain;
    if (!vec) v.y = 0.0;
    float n = vec ? length(v) : abs(v.x);
    if (u_limit > 0.0 && n > u_limit) v *= u_limit / n;
    f_color = vec4(v, 0.0, vec ? 1.0 : 0.0);
}
"""

HOLDING = "holds {w}×{h} float · {mode}"


def steps(dt: float) -> float:
    """A frame's interval in sixtieths of a second."""
    return float(dt) / FRAME_S


def gain(keep: float, s: float) -> float:
    """What an input held steady through `s` sixtieths adds, per its value,
    with `keep` kept each sixtieth: s at 1, 0 at 0, the exact decay's
    integral between."""
    keep = min(max(float(keep), 0.0), 1.0)
    if keep >= 1.0:
        return s
    if keep <= 0.0:
        return 0.0
    return (1.0 - keep ** s) / -math.log(keep)


class Target:
    """A float32 RGBA texture and its framebuffer, released together."""

    def __init__(self, ctx: moderngl.Context, size: tuple[int, int]):
        self.tex = ctx.texture(size, 4, dtype="f4")
        self.tex.repeat_x = self.tex.repeat_y = False
        self.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.fbo = ctx.framebuffer(color_attachments=[self.tex])
        self.fbo.clear(0.0, 0.0, 0.0, 0.0)
        self.size = size

    def release(self) -> None:
        self.fbo.release()
        self.tex.release()


@dataclass
class State:
    """One instance's two held targets, swapped each step."""

    size: tuple[int, int] = (0, 0)
    held: list[Target] = field(default_factory=list)
    shown = 0                   # which of `held` it holds
    last = -10                  # the chain frame it last stepped in

    def fit(self, ctx: moderngl.Context, size: tuple[int, int]) -> None:
        """Made again, empty, when the size changes."""
        if size == self.size and self.held:
            return
        self.release()
        self.size = size
        self.held = [Target(ctx, size) for _ in range(2)]
        self.shown = 0

    def empty(self) -> None:
        for t in self.held:
            t.fbo.clear(0.0, 0.0, 0.0, 0.0)

    def holds(self) -> moderngl.Texture | None:
        return self.held[self.shown].tex if self.held else None

    def release(self) -> None:
        for t in self.held:
            t.release()
        self.held = []
        self.size = (0, 0)


class Gl:
    """Everything this module made on one chain's context: the step program
    and each instance's `State`. Lives on the chain (`FxChain.accum`)."""

    def __init__(self) -> None:
        self.states: dict[str, State] = {}
        self.prog: tuple[moderngl.Program, moderngl.VertexArray] | None = None
        self.steps = 0          # every instance's steps, counted

    def state(self, name: str) -> State:
        got = self.states.get(name)
        if got is None:
            got = self.states[name] = State()
        return got

    def step_prog(self, ctx: moderngl.Context) -> tuple[moderngl.Program, moderngl.VertexArray]:
        if self.prog is None:
            p = ctx.program(vertex_shader=QUAD_VS, fragment_shader=STEP_FS)
            self.prog = (p, ctx.vertex_array(p, []))
        return self.prog

    def prune(self, names) -> None:
        for name in [n for n in self.states if n not in names]:
            self.states.pop(name).release()

    def release(self) -> None:
        for s in self.states.values():
            s.release()
        self.states.clear()
        if self.prog is not None:
            self.prog[1].release()
            self.prog[0].release()
            self.prog = None


def gl_of(chain) -> Gl:
    got = getattr(chain, "accum", None)
    if not isinstance(got, Gl):
        if got is not None:
            got.release()
        got = chain.accum = Gl()
    return got


def tick(chain) -> None:
    """Once a frame (`FxChain.tick`): free the objects of instances that no
    longer exist, and drop them all after a hot reload of this module."""
    gl = getattr(chain, "accum", None)
    if gl is None:
        return
    if not isinstance(gl, Gl):
        gl.release()
        chain.accum = None
        return
    if gl.states:
        gl.prune(chain.state.specs)


def release(chain) -> None:
    gl = getattr(chain, "accum", None)
    if gl is not None:
        gl.release()
        chain.accum = None


def advance(spec, values: dict, dt: float) -> None:
    """No drives: what it holds is stepped in its pass."""


def _set(prog: moderngl.Program, name: str, value: Any) -> None:
    if name in prog:
        cast(moderngl.Uniform, prog[name]).value = value


def step(chain, st: State, values, src: moderngl.Texture) -> None:
    """What `st` holds stepped by this frame's input `src` (module docstring)."""
    ctx = chain.ctx
    mode = int(values["mode"])
    if mode == MODES.index("empty"):
        st.empty()
        return
    if mode == MODES.index("freeze"):
        return
    s = steps(float(getattr(chain, "dt", FRAME_S)))
    keep = min(max(float(values["keep"]), 0.0), 1.0)
    prog, vao = gl_of(chain).step_prog(ctx)
    nxt = 1 - st.shown
    dst = st.held[nxt]
    dst.fbo.use()
    ctx.viewport = (0, 0, *dst.size)
    src.use(location=0)
    st.held[st.shown].tex.use(location=1)
    _set(prog, "u_in", 0)
    _set(prog, "u_held", 1)
    _set(prog, "u_keep_s", keep ** s)
    _set(prog, "u_gain", gain(keep, s))
    _set(prog, "u_limit", max(float(values["limit"]), 0.0))
    _set(prog, "u_carry", max(float(values["carry"]), 0.0) * s)
    _set(prog, "u_aspect", dst.size[0] / max(dst.size[1], 1))
    vao.render(moderngl.TRIANGLES, vertices=3)
    st.shown = nxt
    gl_of(chain).steps += 1


def run(chain, name: str, prog: moderngl.Program, vao: moderngl.VertexArray,
        src: moderngl.Texture, dst: moderngl.Framebuffer, aux: moderngl.Texture | None = None) -> None:
    """The Accumulate's pass: step once a chain frame, then draw the file with
    what it holds on unit 2."""
    ctx = chain.ctx
    st = gl_of(chain).state(name)
    values = chain.state.nodes[name]
    now = int(getattr(chain, "_frame", 0))
    vp = tuple(dst.viewport)
    if st.last != now:
        st.fit(ctx, tuple(src.size))
        step(chain, st, values, src)
        st.last = now
        w, h = st.size
        said = getattr(chain, "said", None)
        if isinstance(said, dict):
            mode = MODES[int(values["mode"])] if 0 <= int(values["mode"]) < len(MODES) else ""
            said[name] = HOLDING.format(w=w, h=h, mode=mode)
        dst.use()
        ctx.viewport = vp
        src.use(location=0)
    held = st.holds()
    if held is not None:
        held.use(location=HELD_UNIT)
    _set(prog, "u_held", HELD_UNIT)
    _set(prog, "u_held_on", int(held is not None))
    vao.render(moderngl.TRIANGLES, vertices=3)
