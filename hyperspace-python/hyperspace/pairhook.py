"""The Python half shared by an effect that hands a pair of pictures, the one on
``image`` and the one on ``aux``, to a worker in a process of its own and shows its
answer (`stylehook`, `transferhook`: each makes one `Pair`).

Its pass (`Pair.run`, from `fx.FxChain.run_one`), with no GL call that waits:

- **pull** the worker's newest answer into the result texture (`gpu.upload`);
- **hand over** the pictures read last, once the GPU has them (`gpu.LateRead`);
- **read** the next when the worker is free: the picture kept at its own size
  (`Gl.bases`), and one small target that holds it at the worker's size with the
  other above it, packed in one read;
- **draw** the file with the newest answer on unit 2 and *the picture that answer was
  drawn from* in the input's place, so what is shown, its mix and its blend all
  match; or over its input, until the first lands.

The worker hangs on the chain as `<file>_source` (app.py; a deck fade lends it,
`deck.Fade`), its GL objects as `<file>`. Without a worker, or with nothing on ``aux``,
the picture passes through, said. **One live instance of a file**: the first slot to
run with an aux wired holds the worker, and any other, of its node or of another,
passes its picture through until the holder stops running for a frame or loses its aux.
A patch load starts it afresh (`forget`)."""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol, cast, runtime_checkable

import moderngl

from . import gpu
from .glsl import QUAD_VS

WORK_SIDE = 720             # the most the worker is handed of a picture, px on its short side
BASES = 4                   # pictures kept: the one shown, and those on their way
RESULT_UNIT = 2

NO_WORKER = ("no {file} worker: it is with the other deck, or off ({file}.enabled in machine.json) — "
             "the picture passes through")
NO_AUX = "wire a patch into aux: the picture passes through"
ONE_LIVE = "one live {file} at a time: {holder} holds the worker — this passes through"
WAITING = "waiting for the first picture"
DRAWING = "{w}×{h} · {words}"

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
    """What the pictures are handed to (`stylework.StyleWorker`, or a fake)."""

    def ready(self) -> bool: ...

    def submit(self, pixels: bytes, index: int, job: dict[str, Any]) -> None: ...

    def latest(self) -> tuple[Any, int] | None: ...

    def words(self) -> str: ...


def work_size(size: tuple[int, int]) -> tuple[int, int]:
    """The size a picture of `size` is handed over at: its short side `WORK_SIDE` at most."""
    k = min(WORK_SIDE / max(min(size), 1), 1.0)
    return max(round(size[0] * k), 1), max(round(size[1] * k), 1)


class Gl:
    """A chain's objects for one effect file, and who holds its worker (`Pair.gl_of`)."""

    def __init__(self, other: Callable[[tuple[int, int]], tuple[int, int]]) -> None:
        self.other = other                  # the worker's size of the picture → the aux's, at most its width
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
        self.aux = (0, 0)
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
        self.aux = self.other(self.work)

        def target(at: tuple[int, int]) -> tuple[moderngl.Texture, moderngl.Framebuffer]:
            tex = ctx.texture(at, 4)
            tex.repeat_x = tex.repeat_y = False
            return tex, ctx.framebuffer(color_attachments=[tex])

        self.bases = [target(size) for _ in range(BASES)]
        self.atlas = target((w, h + self.aux[1]))
        self.result = ctx.texture((w, h), 4)
        self.result.repeat_x = self.result.repeat_y = False
        self.read = gpu.LateRead(ctx, w * (h + self.aux[1]) * 4)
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


class Pair:
    """Effect file `file`'s half. `job(chain, name)`: the knobs that go to the worker with
    a picture of node `name`; `other(work)`: the aux's size there; `square`: its middle
    square alone is handed over, else the whole of it; `answer`: the file reads the
    answer as ``u_<answer>``, and ``u_<answer>_on`` while there is one; `uniforms`: its
    others, set each pass; `through(chain, name)`: the node shows its input as it is now."""

    def __init__(self, file: str, job: Callable[[Any, str], dict[str, Any]],
                 other: Callable[[tuple[int, int]], tuple[int, int]], *, square: bool,
                 answer: str, uniforms: dict[str, Any] | None = None,
                 through: Callable[[Any, str], bool] | None = None):
        self.file, self.job, self.other, self.square = file, job, other, square
        self.answer, self.uniforms, self.through = answer, dict(uniforms or {}), through

    def gl_of(self, chain) -> Gl:
        got = getattr(chain, self.file, None)
        if not isinstance(got, Gl):
            if got is not None:
                got.release()
            got = Gl(self.other)
            setattr(chain, self.file, got)
        return got

    def tick(self, chain) -> None:
        """Once a frame (`FxChain.tick`): a holder that did not run last frame lets
        the worker go, and what it kept on the GPU with it."""
        gl = getattr(chain, self.file, None)
        if gl is None:
            return
        if not isinstance(gl, Gl):                # a hot reload: made again on next use
            gl.release()
            setattr(chain, self.file, None)
            return
        if gl.holder is not None and gl.ran < getattr(chain, "_frame", 0) - 1:
            gl.let_go(chain)

    def forget(self, chain) -> None:
        """A patch landed: nothing of the last one's pictures is kept."""
        gl = getattr(chain, self.file, None)
        if isinstance(gl, Gl):
            gl.restart()

    def release(self, chain) -> None:
        gl = getattr(chain, self.file, None)
        if gl is not None:
            gl.release()
            setattr(chain, self.file, None)

    def run(self, chain, name: str, prog: moderngl.Program, vao: moderngl.VertexArray,
            src: moderngl.Texture, dst: moderngl.Framebuffer, aux: moderngl.Texture | None = None) -> None:
        """The pass (module docstring): pull, hand over, read, draw."""
        gl, now = self.gl_of(chain), getattr(chain, "_frame", 0)
        slot = getattr(chain, "slot", "") or name
        source = getattr(chain, f"{self.file}_source", None)
        if aux is None and gl.holder == slot:
            gl.let_go(chain)
        elif aux is not None and gl.holder is None:
            gl.holder, gl.node = slot, name
            gl.restart()
        if gl.holder == slot:
            gl.ran = now
        on = False
        if aux is None:
            said = NO_AUX
        elif gl.holder != slot:
            said = ONE_LIVE.format(file=self.file, holder=gl.node)
        elif source is None:
            said = NO_WORKER.format(file=self.file) if gl.shown == 0 else ""
            on = gl.shown > 0 and gl.size == tuple(src.size)        # lent to the other deck: the last one stands
        else:
            gl.ensure(chain.ctx, tuple(src.size))
            if gl.stepped != now:
                gl.stepped = now
                vp = tuple(dst.viewport)
                self._step(chain, gl, source, src, aux, name)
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
        on = on and not (self.through is not None and self.through(chain, name))
        if on and gl.result is not None:
            gl.result.use(location=RESULT_UNIT)
            gl.bases[gl.shown % BASES][0].use(location=0)
        for k, x in {f"u_{self.answer}": RESULT_UNIT, f"u_{self.answer}_on": int(on), **self.uniforms}.items():
            if k in prog:
                cast(moderngl.Uniform, prog[k]).value = x
        if not on and "u_mix" in prog:          # passed through: not blended with itself (`run_one` sets it each pass)
            cast(moderngl.Uniform, prog["u_mix"]).value = 0.0
        vao.render(moderngl.TRIANGLES, vertices=3)

    def _step(self, chain, gl: Gl, source: Source, src: moderngl.Texture, aux: moderngl.Texture, name: str) -> None:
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
            self._read(chain, gl, src, aux)
            gl.job = {"size": gl.work, "side": gl.aux[0], "aux": gl.aux, "since": gl.since, **self.job(chain, name)}

    def _read(self, chain, gl: Gl, src: moderngl.Texture, aux: moderngl.Texture) -> None:
        """The picture kept, and it and the aux packed small."""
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
        whole, (aw, ah) = (0.0, 0.0, 1.0, 1.0), aux.size
        side = min(aw, ah)
        part = ((aw - side) / 2 / aw, (ah - side) / 2 / ah, side / aw, side / ah) if self.square else whole
        w, h = gl.work
        gl.atlas[1].use()
        for tex, view, of in ((src, (0, 0, w, h), whole), (aux, (0, h, *gl.aux), part)):
            ctx.viewport = view
            tex.use(location=0)
            cast(moderngl.Uniform, prog["u_src"]).value = 0
            cast(moderngl.Uniform, prog["u_from"]).value = of
            cast(moderngl.Uniform, prog["u_px"]).value = (1 / view[2], 1 / view[3])
            vao.render(moderngl.TRIANGLES, vertices=3)
        gl.read.pack_framebuffer(gl.atlas[1], components=4)
