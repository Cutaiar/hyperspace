"""The Style effect's Python half (`shaders/fx/style.glsl`, `// @hook
style`): the picture on ``image`` redrawn in the look of the one on ``aux``.

Its pass (`run`, from `fx.FxChain.run_one`), with no GL call that waits:

- **pull** the worker's newest answer into the result texture (`gpu.upload`);
- **hand over** the pictures read last, once the GPU has them (`gpu.LateRead`);
- **read** the next when the worker is free: the picture kept at its own size
  (`Gl.bases`), and one small target that holds it at the worker's size with
  the patch's middle square above it, packed in one read;
- **draw** the file with the newest answer on unit 2 and *the picture that
  answer was drawn from* in the input's place, so what is shown, its mix and its
  blend all match; or over its input, until the first lands.

The worker (`stylework.StyleWorker`, a process of its own with torch) hangs on
the chain as `chain.style_source` (app.py; a deck fade lends it, `deck.Fade`).
It is a `Source`; without one, or with nothing on ``aux``, the picture passes
through, said. **One live style**: the first slot to run with a patch wired
holds the worker, and any other, of its node or of another, passes its picture
through until the holder stops running for a frame or loses its patch. A patch
load starts it afresh (`forget`)."""

from __future__ import annotations

import time
from typing import Any, Protocol, cast, runtime_checkable

import moderngl

from . import gpu
from .glsl import QUAD_VS

QUALITY = ("low", "normal", "high")     # `u_quality`'s choices, in their stored order
WORK_SIDE = 720             # the most the worker is handed of a picture, px on its short side
PATCH_SIDE = 384            # the patch's square, px (`stylenet.READ_MOST`)
BASES = 4                   # pictures kept: the one shown, and those on their way
RESULT_UNIT = 2
DETAIL_FULL = 0.25          # the detail the answer's alpha 1 stands for (`stylenet.DETAIL_FULL`)

NO_WORKER = ("no style worker: it is with the other deck, or off (style.enabled in machine.json) — "
             "the picture passes through")
NO_PATCH = "wire a patch into aux: the picture passes through"
ONE_STYLE = "one live style at a time: {holder} holds the worker — this passes through"
WAITING = "waiting for the first picture"
DRAWING = "{w}×{h} · {words}"

# the strip (`fx.sections`): what is played, then how it follows, then what is set before a show
SECTIONS = (
    {"title": "Look", "risk": "safe", "note": "Nothing here can lose the picture.",
     "rows": (("marks", "reach"), ("medium", "fine"), ("colour", "light"))},
    {"title": "Time", "risk": "safe", "note": "How it follows the patch and the picture.",
     "rows": (("steady", "freeze"),)},
    {"title": "Setup", "risk": "cut", "folded": True,
     "note": "Changes its rate and the marks themselves: choose it before a show.",
     "rows": (("quality",),)},
)

# a picture shrunk by the mean of 16 places in each pixel, `u_from` (x, y, w, h) of it
SHRINK_FS = """#version 330
in vec2 v_uv;
out vec4 f;
uniform sampler2D u_src;
uniform vec4 u_from;
uniform vec2 u_px;
void main() {
    vec4 sum = vec4(0.0);
    for (int y = 0; y < 4; y++)
        for (int x = 0; x < 4; x++) {
            vec2 at = v_uv + (vec2(x, y) - 1.5) * 0.25 * u_px;
            sum += texture(u_src, u_from.xy + clamp(at, 0.0, 1.0) * u_from.zw);
        }
    f = sum / 16.0;
}
"""


@runtime_checkable
class Source(Protocol):
    """What the style hands its pictures to (`stylework.StyleWorker`, or a fake)."""

    def ready(self) -> bool: ...

    def submit(self, pixels: bytes, index: int, job: dict[str, Any]) -> None: ...

    def latest(self) -> tuple[Any, int] | None: ...

    def words(self) -> str: ...


def params_of(values: dict[str, Any]) -> dict[str, Any]:
    """The worker's knobs from an instance's values (`style.<n>.*`)."""
    q = int(values.get("quality", 1))
    return {"marks": float(values.get("marks", 1.0)), "medium": float(values.get("medium", 1.0)),
            "fine": float(values.get("fine", 1.0)), "steady": float(values.get("steady", 0.5)),
            "freeze": bool(int(values.get("freeze", 0))),
            "quality": QUALITY[min(max(q, 0), len(QUALITY) - 1)]}


def work_size(size: tuple[int, int]) -> tuple[int, int]:
    """The size a picture of `size` is handed over at: its short side `WORK_SIDE` at most."""
    k = min(WORK_SIDE / max(min(size), 1), 1.0)
    return max(round(size[0] * k), 1), max(round(size[1] * k), 1)


class Gl:
    """A chain's style objects and who holds the worker (`gl_of`)."""

    def __init__(self) -> None:
        self.holder: str | None = None      # the slot that holds the worker
        self.node = ""                      # …and its node
        self.ran = -1                       # the chain frame it last ran in
        self.stepped = -1                   # the chain frame of the last pull and read
        # the last picture read. From the clock, so a worker's answer to one read before a hot
        # reload made this object again is older than every one of its own
        self.index = time.monotonic_ns() // 1000
        self.shown = 0                      # the picture the result answers; 0 none yet
        self.since = self.index             # pictures up to this one are another holder's, size's or patch's
        self.job: dict[str, Any] | None = None      # what goes with the read in flight
        self.size = (0, 0)
        self.work = (0, 0)
        self.side = 0
        self.bases: list[tuple[moderngl.Texture, moderngl.Framebuffer]] = []
        self.atlas: tuple[moderngl.Texture, moderngl.Framebuffer] | None = None
        self.result: moderngl.Texture | None = None
        self.read: gpu.LateRead | None = None
        self.staging: moderngl.Buffer | None = None
        self.shrink: tuple[moderngl.Program, moderngl.VertexArray] | None = None

    def ensure(self, ctx: moderngl.Context, size: tuple[int, int]) -> None:
        if size == self.size:
            return
        self.release()
        self.size, self.work = size, work_size(size)
        w, h = self.work
        self.side = min(PATCH_SIDE, w)

        def target(at: tuple[int, int]) -> tuple[moderngl.Texture, moderngl.Framebuffer]:
            tex = ctx.texture(at, 4)
            tex.repeat_x = tex.repeat_y = False
            return tex, ctx.framebuffer(color_attachments=[tex])

        self.bases = [target(size) for _ in range(BASES)]
        self.atlas = target((w, h + self.side))
        self.result = ctx.texture((w, h), 4)
        self.result.repeat_x = self.result.repeat_y = False
        self.read = gpu.LateRead(ctx, w * (h + self.side) * 4)
        prog = ctx.program(vertex_shader=QUAD_VS, fragment_shader=SHRINK_FS)
        self.shrink = (prog, ctx.vertex_array(prog, []))

    def restart(self) -> None:
        """Nothing on show and nothing in flight counts any more."""
        self.shown, self.since, self.job = 0, self.index, None

    def let_go(self, chain) -> None:
        """The holder gives the worker up, and what was kept for it on the GPU."""
        said = getattr(chain, "said", None)
        if isinstance(said, dict):
            said.pop(self.node, None)
        self.holder, self.node = None, ""
        self.release()

    def release(self) -> None:
        parts = [x for pair in (*self.bases, self.atlas or (), (self.shrink or ())[::-1]) for x in reversed(pair)]
        for res in (*parts, self.result, self.read, self.staging):
            if res is not None:
                res.release()
        self.bases, self.atlas, self.shrink = [], None, None
        self.result = self.read = self.staging = None
        self.size = self.work = (0, 0)
        self.restart()


def gl_of(chain) -> Gl:
    got = getattr(chain, "style", None)
    if not isinstance(got, Gl):
        if got is not None:
            got.release()
        got = chain.style = Gl()
    return got


def tick(chain) -> None:
    """Once a frame (`FxChain.tick`): a holder that did not run last frame lets
    the worker go, and what it kept on the GPU with it."""
    gl = getattr(chain, "style", None)
    if gl is None:
        return
    if not isinstance(gl, Gl):                # a hot reload: made again on next use
        gl.release()
        chain.style = None
        return
    if gl.holder is not None and gl.ran < getattr(chain, "_frame", 0) - 1:
        gl.let_go(chain)


def forget(chain) -> None:
    """A patch landed: nothing of the last one's pictures, or of its look, is kept,
    a frozen one included."""
    gl = getattr(chain, "style", None)
    if isinstance(gl, Gl):
        gl.restart()


def release(chain) -> None:
    gl = getattr(chain, "style", None)
    if gl is not None:
        gl.release()
        chain.style = None


def advance(spec, values: dict, dt: float) -> None:
    """No drives: the style's own time is the worker's."""


def run(chain, name: str, prog: moderngl.Program, vao: moderngl.VertexArray,
        src: moderngl.Texture, dst: moderngl.Framebuffer, aux: moderngl.Texture | None = None) -> None:
    """The style's pass (module docstring): pull, hand over, read, draw."""
    gl, now = gl_of(chain), getattr(chain, "_frame", 0)
    slot = getattr(chain, "slot", "") or name
    source = getattr(chain, "style_source", None)
    if aux is None and gl.holder == slot:
        gl.let_go(chain)
    elif aux is not None and gl.holder is None:
        gl.holder, gl.node = slot, name
        gl.restart()
    if gl.holder == slot:
        gl.ran = now
    on = False
    if aux is None:
        said = NO_PATCH
    elif gl.holder != slot:
        said = ONE_STYLE.format(holder=gl.node)
    elif source is None:
        said = NO_WORKER if gl.shown == 0 else ""
        on = gl.shown > 0 and gl.size == tuple(src.size)        # lent to the other deck: the last one stands
    else:
        gl.ensure(chain.ctx, tuple(src.size))
        if gl.stepped != now:
            gl.stepped = now
            vp = tuple(dst.viewport)
            _step(chain, gl, source, src, aux, name)
            dst.use()
            chain.ctx.viewport = vp
            src.use(location=0)
            aux.use(location=1)
        on = gl.shown > 0
        w, h = gl.work
        said = DRAWING.format(w=w, h=h, words=source.words()) if on else source.words() or WAITING
    said_by = getattr(chain, "said", None)
    if isinstance(said_by, dict) and (gl.holder == slot or gl.node != name):     # not over its other slot's
        said_by[name] = said
    if on and gl.result is not None:
        gl.result.use(location=RESULT_UNIT)
        gl.bases[gl.shown % BASES][0].use(location=0)
    for k, x in (("u_styled", RESULT_UNIT), ("u_styled_on", int(on)),
                 ("u_detail_full", DETAIL_FULL)):
        if k in prog:
            cast(moderngl.Uniform, prog[k]).value = x
    if not on and "u_mix" in prog:          # passed through: not blended with itself (`run_one` sets it each pass)
        cast(moderngl.Uniform, prog["u_mix"]).value = 0.0
    vao.render(moderngl.TRIANGLES, vertices=3)


def _step(chain, gl: Gl, source: Source, src: moderngl.Texture, aux: moderngl.Texture, name: str) -> None:
    got = source.latest()
    w, h = gl.work
    if got is not None and got[1] > max(gl.shown, gl.since) and got[0].shape == (h, w, 4):
        gl.staging = gpu.upload(chain.ctx, gl.result, got[0], gl.staging)
        gl.shown = got[1]
    read = gl.read
    if read is None:
        return
    if read.pending:
        pixels = read.take()
        if pixels is None:
            return
        if gl.job is not None:
            source.submit(pixels, gl.index, gl.job)
            gl.job = None
        return
    if source.ready():
        _read(chain, gl, src, aux)
        gl.job = {"size": gl.work, "side": gl.side, "since": gl.since,
                  **params_of(chain.state.values.get(name, {}))}


def _read(chain, gl: Gl, src: moderngl.Texture, aux: moderngl.Texture) -> None:
    """The picture kept, and it and the patch's middle square packed small."""
    if gl.atlas is None or gl.shrink is None or gl.read is None:
        return
    ctx, copy = chain.ctx, chain._copy
    gl.index += 1
    ctx.disable(moderngl.BLEND)
    gl.bases[gl.index % BASES][1].use()
    ctx.viewport = (0, 0, *gl.size)
    src.use(location=0)
    for k, v in (("u_scaled", 0), ("u_origin", (0, 0))):
        if k in copy:
            cast(moderngl.Uniform, copy[k]).value = v
    chain._copy_vao.render(moderngl.TRIANGLES, vertices=3)
    prog, vao = gl.shrink
    aw, ah = aux.size
    side = min(aw, ah)
    square = ((aw - side) / 2 / aw, (ah - side) / 2 / ah, side / aw, side / ah)
    (w, h), s = gl.work, gl.side
    gl.atlas[1].use()
    for tex, view, part in ((src, (0, 0, w, h), (0.0, 0.0, 1.0, 1.0)), (aux, (0, h, s, s), square)):
        ctx.viewport = view
        tex.use(location=0)
        cast(moderngl.Uniform, prog["u_src"]).value = 0
        cast(moderngl.Uniform, prog["u_from"]).value = part
        cast(moderngl.Uniform, prog["u_px"]).value = (1 / view[2], 1 / view[3])
        vao.render(moderngl.TRIANGLES, vertices=3)
    gl.read.pack_framebuffer(gl.atlas[1], components=4)
