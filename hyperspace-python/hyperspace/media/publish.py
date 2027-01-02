"""Out: a render output published to Resolume or
TouchDesigner — over Syphon on this Mac, over NDI to another machine.

An output's ``syphon = "<name>"`` / ``ndi = "<name>"`` (config.py) give it
a publisher each. The renderer hands every publisher its output's picture
once the frame is drawn — a texture of the renderer's context, rows GL's
way up (`Renderer._publish`) — and the SYSTEM page shows one line per
publisher: ``<kind> out <name> — <fps> fps, readback <ms> ms``.

- **Syphon** (`SyphonOut`): the server is a program's (`syphonsink`), and
  none of Syphon's code runs here. Its server makes the surface its clients
  read and says its number (`syphonservers`); the texture is copied into that
  on the GPU, once and with no readback, on the frame thread, which owns the
  context, and the program tells the clients. What other programs see is
  only what was flushed, so the copy is (`glFlush`).
- **NDI** (`NdiOut`): NDI takes host memory, so the picture is read back
  — asynchronously, through two pixel-pack buffers taken in turn: this
  frame's texture is read into one (a GPU command, no wait) and the
  other, filled a frame ago and long finished, is copied out for the
  sender. The send runs on the publisher's own thread,
  ``media-ndi-out-<name>``: cyndilib's `write_video` releases the GIL,
  so the frame thread never waits on the network. While the
  sender is still busy with the last frame, this one is dropped, never
  queued.

Neither library is imported until a publisher of its kind is made (the
app's boundary, tests/host/test_boundary.py). A publisher never raises
into the frame: what goes wrong — on the frame thread, on the sender's,
or in the renderer's copy for it (`fail`) — is its `status` (``error:
…``, `media.source.error`), said once on stderr and in its `notes` (the
config's, which the SYSTEM page lists). Its fps falls to 0 once nothing
was sent for `RATE_S`, so a stalled publisher never reads as live."""

from __future__ import annotations

import importlib.util
import socket
import sys
import threading
import time
from collections import deque
from collections.abc import Callable
from fractions import Fraction
from typing import Protocol

import numpy as np

from .. import machinestore
from ..sources import Hub
from . import iosurface, live, pool
from .frame import TEX_RECT
from .source import error
from .syphon import Picture, free
from .syphonservers import Servers

NDI_RATE = Fraction(60, 1)    # the frame rate an NDI sender announces (the loop's)
RATE_S = 1.0                  # fps is counted over this long


class Publisher(Protocol):
    """One output published under one name."""

    kind: str          # "syphon" or "ndi"
    name: str
    status: str        # "waiting" (no frame yet), "sending", or "error: …"
    fps: float         # pictures published per second, of the last second or so
    readback_ms: float  # the frame thread's cost of the readback (0 with none)

    def publish(self, tex, t: float) -> None: ...

    def fail(self, why: str) -> None: ...

    def close(self) -> None: ...


class _Rate:
    """Events per second, counted over `RATE_S` windows of `clock`; 0
    once the last event is more than `RATE_S` old."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self._fps = 0.0
        self._n = 0
        self._t0: float | None = None
        self._last: float | None = None

    def tick(self) -> None:
        t = self._last = self.clock()
        if self._t0 is None:           # the window opens on this event: intervals from here
            self._t0 = t
            return
        self._n += 1
        dt = t - self._t0
        if dt >= RATE_S:
            self._fps, self._n, self._t0 = self._n / dt, 0, t

    @property
    def fps(self) -> float:
        last = self._last
        if last is None or self.clock() - last > RATE_S:
            return 0.0
        return self._fps


class _Out:
    """What both publishers share: the status, the fps, the failure said once."""

    kind = ""

    def __init__(self, name: str, ctx, clock=time.monotonic):
        self.name, self.ctx = name, ctx
        self.status, self.readback_ms = "waiting", 0.0
        self.notes: list | None = None    # the config's notes (app.py): where a failure is said
        self._rate = _Rate(clock)
        self._said: set[str] = set()

    @property
    def fps(self) -> float:
        return self._rate.fps

    def fail(self, why: str) -> None:
        """Something failed for this publisher: its status says so, and
        each distinct reason is said once (stderr, `notes`)."""
        self.status = error(why)
        if why not in self._said:
            self._said.add(why)
            note = f"publish: {self.kind} out {self.name}: {why}"
            print(note, file=sys.stderr)
            if self.notes is not None:
                self.notes.append(note)

    def _failed(self, e: Exception) -> None:
        self.fail(live._said(e))


class SyphonOut(_Out):
    """The Syphon server `name` among `servers` (`syphonservers.Servers`), whose surface `publish` draws
    the texture into on the render context `ctx`; frame thread only, that context current."""

    kind = "syphon"

    def __init__(self, name: str, ctx, servers: Servers | None = None, clock=time.monotonic, *,
                 calls=lambda: iosurface.calls()):
        super().__init__(name, ctx, clock)
        self.servers, self.calls, self.clock = servers if servers is not None else Servers(Hub()), calls, clock
        self._place = self.servers.place()
        if self._place is None:
            self.fail("too many Syphon servers")
        self._picture: Picture | None = None
        self._gone: deque[tuple[int, int]] = deque()
        self._fbos: tuple[int, int] | None = None       # what is read from, and drawn into
        self._shown = 0                                 # the surface `_picture` is, by number
        self._missed = False                            # the last picture is in no surface
        self._retry_at = 0.0

    def _surface(self) -> tuple[int, int, int] | None:
        return None if self._place is None else self.servers.made.get(self._place)

    @property
    def missed(self) -> bool:
        """The last picture handed over is not in the surface there is now, so it is to be handed over
        again: a picture that stands still is published once."""
        self.servers.hear()
        got = self._surface()
        return self._missed or (self._shown != 0 and got is not None and got[0] != self._shown)

    def publish(self, tex, t: float) -> None:
        if self._place is None or tex is None:
            return
        self._missed = True
        size = int(tex.size[0]), int(tex.size[1])
        self.servers.want(self._place, self.name, size)
        self.servers.hear()
        got = self._surface()
        if got is None or got[1:] != size:              # (the program has yet to make it)
            if self.servers.error:
                self.fail(self.servers.error)
            elif not self.status.startswith("error"):
                self.status = "waiting"
            return
        if self.clock() < self._retry_at:
            return
        try:
            if got[0] != self._shown:
                self._take(got[0])
            self._draw(int(tex.glo), size)
        except Exception as e:  # noqa: BLE001 — said, and tried again
            self._shown, self._retry_at = 0, self.clock() + live.RETRY_S
            self._failed(e)
            return
        self.servers.drew(self._place)
        self._missed, self.status = False, "sending"
        self._rate.tick()

    def _take(self, number: int) -> None:
        self._picture = Picture(self.calls(), number, self._gone)
        self._shown = number
        free(self.calls(), self._gone)

    def _draw(self, texture: int, size: tuple[int, int]) -> None:
        """`texture` copied into the surface on the GPU, and the GPU given it: another program's reads
        see only what was."""
        from OpenGL import GL  # syphon-python's

        assert self._picture is not None
        _ = self.ctx.error                              # (one that stood is not this one's)
        if self._fbos is None:
            self._fbos = int(GL.glGenFramebuffers(1)), int(GL.glGenFramebuffers(1))
        was, cut = self.ctx.fbo, GL.glIsEnabled(GL.GL_SCISSOR_TEST)
        w, h = size
        try:
            if cut:
                GL.glDisable(GL.GL_SCISSOR_TEST)        # (a blit is cut by it)
            for which, fbo, target, name in ((GL.GL_READ_FRAMEBUFFER, self._fbos[0], GL.GL_TEXTURE_2D, texture),
                                             (GL.GL_DRAW_FRAMEBUFFER, self._fbos[1], TEX_RECT, self._picture.texture)):
                GL.glBindFramebuffer(which, fbo)
                GL.glFramebufferTexture2D(which, GL.GL_COLOR_ATTACHMENT0, target, name, 0)
            GL.glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
            for which in (GL.GL_READ_FRAMEBUFFER, GL.GL_DRAW_FRAMEBUFFER):
                GL.glFramebufferTexture2D(which, GL.GL_COLOR_ATTACHMENT0, GL.GL_TEXTURE_2D, 0, 0)
            GL.glFlush()
        finally:
            if cut:
                GL.glEnable(GL.GL_SCISSOR_TEST)
            if was is not None:
                was.use()                               # moderngl binds what it thinks is bound

    def close(self) -> None:
        """With the render context current."""
        place, self._place = self._place, None
        if place is not None:
            self.servers.drop(place)
        self._picture, self._shown = None, 0
        if self._gone:
            live._quiet(lambda: free(self.calls(), self._gone))
        fbos, self._fbos = self._fbos, None
        if fbos is not None:
            from OpenGL import GL
            live._quiet(lambda: GL.glDeleteFramebuffers(2, list(fbos)))


def syphon_maker(hub: Hub) -> Callable[..., SyphonOut]:
    """What makes a Syphon publisher, by name and context, of those that the program at `hub` runs."""
    servers = Servers(hub)
    return lambda name, ctx: SyphonOut(name, ctx, servers)


def _ndi_sender(name: str, size: tuple[int, int]):
    """A cyndilib sender of `name` for RGBA frames of `size`, open. Not
    clocked: the render loop is the clock, and a frame the sender is too
    busy for is dropped before it gets here."""
    cl = live.need("cyndilib")
    snd = cl.Sender(name, clock_video=False)
    vf = cl.VideoSendFrame()
    vf.set_resolution(int(size[0]), int(size[1]))
    vf.set_frame_rate(NDI_RATE)
    vf.set_fourcc(cl.FourCC.RGBA)
    snd.set_video_frame(vf)
    snd.open()
    return snd


class NdiOut(_Out):
    """An NDI sender of `name`, fed from textures of `ctx` (see the module
    docstring). `make_sender(name, (w, h))` makes the sender, on the
    publisher's thread — anything with `write_video(flat_uint8)` and
    `close()` (the tests' fake; cyndilib's by default). A size change
    makes the buffers and the sender again. `dropped` counts the frames
    the sender was too busy for."""

    kind = "ndi"

    def __init__(self, name: str, ctx, make_sender=None, clock=time.monotonic):
        super().__init__(name, ctx, clock)
        self.dropped = 0
        self._make = make_sender or _ndi_sender
        self._size: tuple[int, int] | None = None
        self._pbo: list = []
        self._filled = [False, False]
        self._k = 0
        self._stage: np.ndarray | None = None   # the bytes on their way to the sender
        self._shape = (0, 0, 4)                 # …as (h, w, 4)
        self._job = threading.Event()           # set: `_stage` holds a frame to send
        self._busy = False                      # the sender has a frame (set here, cleared there)
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fault = ""
        if make_sender is None and not live.installed("cyndilib"):
            # imported by the sender's thread (`_ndi_sender`), never here on the frame thread
            e = live.Fault("cyndilib not installed")
            self._fault = live._said(e)
            self._failed(e)

    # ---- the frame thread

    def _fit(self, size: tuple[int, int]) -> None:
        if size == self._size:
            return
        self._drop_buffers()
        n = size[0] * size[1] * 4
        self._pbo = [self.ctx.buffer(reserve=n), self.ctx.buffer(reserve=n)]
        self._filled = [False, False]
        self._size = size

    def publish(self, tex, t: float) -> None:
        if self._fault or tex is None:
            return
        try:
            self._read(tex)
        except Exception as e:  # noqa: BLE001 — a lost buffer, a GL error: said, tried again
            self._failed(e)
            self._drop_buffers()          # made again at the next frame

    def _read(self, tex) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name=f"media-ndi-out-{self.name}",
                                            daemon=True)
            self._thread.start()
        t0 = time.perf_counter()
        size = (int(tex.size[0]), int(tex.size[1]))
        self._fit(size)
        k, self._k = self._k, self._k ^ 1
        tex.read_into(self._pbo[k], alignment=1)        # into the buffer: the GPU's to finish
        other, ready = self._pbo[k ^ 1], self._filled[k ^ 1]
        self._filled[k] = True
        if ready:
            if self._busy:
                self.dropped += 1                       # dropped, never queued
            else:
                stage = self._stage
                if stage is None or stage.size != size[0] * size[1] * 4:
                    stage = self._stage = np.empty(size[0] * size[1] * 4, np.uint8)
                other.read_into(stage)                  # filled a frame ago: no wait
                self._shape = (size[1], size[0], 4)
                self._busy = True
                self._job.set()
        ms = (time.perf_counter() - t0) * 1000.0
        self.readback_ms = ms if self.readback_ms == 0.0 else self.readback_ms * 0.9 + ms * 0.1

    # ---- the publisher's thread

    def _run(self) -> None:
        snd, made_for = None, None
        try:
            while not self._stop.is_set():
                if not self._job.wait(0.1):
                    continue
                self._job.clear()
                if self._stop.is_set():
                    break
                h, w, _ = self._shape
                try:
                    if snd is None or made_for != (w, h):
                        if snd is not None:
                            live._quiet(snd.close)
                        snd, made_for = self._make(self.name, (w, h)), (w, h)
                    # GL's rows run bottom first, NDI's top first
                    flat = np.ascontiguousarray(self._stage.reshape(h, w, 4)[::-1]).ravel()
                    snd.write_video(flat)
                    self.status = "sending"
                    self._rate.tick()
                except live.Fault as e:   # the library will not import: said, and no frame sent again
                    self._fault = live._said(e)
                    self._failed(e)
                except Exception as e:  # noqa: BLE001 — said; the next frame tries again
                    self._failed(e)
                    if snd is not None:
                        live._quiet(snd.close)
                    snd = made_for = None
                finally:
                    self._busy = False
        finally:
            if snd is not None:
                live._quiet(snd.close)

    def _drop_buffers(self) -> None:
        for b in self._pbo:
            live._quiet(b.release)
        self._pbo, self._size = [], None

    def close(self) -> None:
        """Stop and join the thread (it closes the sender), free the
        buffers. Call with the render context current."""
        self._stop.set()
        self._job.set()
        th, self._thread = self._thread, None
        if th is not None:
            th.join(pool.left(1.5))       # within the app's exit (A-m1)
        self._drop_buffers()


def line(p) -> str:
    """One publisher's SYSTEM line."""
    head = f"{p.kind} out {p.name} — "
    if str(p.status).startswith("error"):
        return head + p.status
    return head + f"{p.fps:.0f} fps, readback {p.readback_ms:.1f} ms"


def lines(slots) -> list[str]:
    """The SYSTEM page's publisher lines, every output's in order."""
    return [line(p) for sl in slots or () for p in getattr(sl, "publishers", None) or ()]


def rows(slots) -> list[dict]:
    """`lines` as data, every output's publishers in order: ``kind``,
    ``name``, ``fps``, ``readback_ms`` and ``error`` (its status while it
    is one, else "")."""
    out = []
    for sl in slots or ():
        for p in getattr(sl, "publishers", None) or ():
            bad = str(p.status).startswith("error")
            out.append({"kind": str(p.kind), "name": str(p.name),
                        "fps": 0.0 if bad else float(p.fps),
                        "readback_ms": 0.0 if bad else float(p.readback_ms),
                        "error": str(p.status) if bad else ""})
    return out


def open_for(slot, ctx, makers=None, notes: list | None = None) -> list:
    """`slot`'s publishers, one per name its config gives (`syphon` then
    `ndi`), made with `ctx` current, saying their failures in `notes`.
    `makers` (the tests') maps a kind to a maker taking (name, ctx)."""
    made = {"syphon": SyphonOut, "ndi": NdiOut, **(makers or {})}
    out = []
    for kind in ("syphon", "ndi"):
        if getattr(slot, kind, ""):
            p = made[kind](getattr(slot, kind), ctx)
            if notes is not None and hasattr(p, "notes"):
                p.notes = notes
                for why in sorted(getattr(p, "_said", ())):   # what its making said already
                    notes.append(f"publish: {p.kind} out {p.name}: {why}")
            out.append(p)
    return out


def close_all(slots) -> None:
    """Every output's publishers closed — the app's two exits."""
    for sl in slots or ():
        for p in getattr(sl, "publishers", None) or ():
            live._quiet(p.close)


# ---- NDI and Syphon out while the app runs
#
# An output's NDI sender can be turned on and off while the app runs (MEDIA
# ▸ Live, "Send over NDI"): the panel asks (`ask_ndi`), the frame takes the
# ask with the render context current (`take_ask`, from `app._draw_render`).
# Its Syphon server likewise (`ask_syphon`, the control API's `send_syphon`),
# this Mac's choice kept as `SYPHON_CHOSEN` in the store's ``output``
# namespace (`machinestore`), standing over its `syphon` at the next launch
# (`apply_syphon`).
# What this Mac chose is kept in its store, ``<home>/machine.json``'s
# ``publish`` namespace (``{"ndi": {"<output>": "<sender name>"}}``) — this
# Mac's alone, never the library's, so each Mac's choice is its own — and
# stands over the output namespace's `ndi` at the next launch (`apply_here`).
# A publish-only output keeps that namespace's word: it is drawn only for
# what that gives it.

NDI_KEY = "ndi"            # the `publish` namespace's key: output number → sender name
SYPHON_CHOSEN = "syphon_chosen"   # the store's output.syphon_chosen: output number → name ("" off)


def machine_name() -> str:
    """This Mac's short network name ("Dans-MacBook-Pro"), "hyperspace" with none."""
    return socket.gethostname().split(".")[0].strip() or "hyperspace"


def default_syphon_name(n: int) -> str:
    """The Syphon server name an output gets when it is turned on while the app runs."""
    return f"Hyperspace out {n}"


def default_ndi_name(n: int) -> str:
    """The sender name an output gets when it is turned on from the panel:
    the Mac's name in it, so the other Mac's list says whose picture it is
    (`ndi:<Mac> out 1`) and two Macs never send one name."""
    return f"{machine_name()} out {n}"


def load_here(home) -> dict[int, str]:
    """Output number → NDI sender name ("" = off), as this Mac last chose;
    {} with none, or with one that will not read."""
    if home is None:
        return {}
    ndi = machinestore.read(home, machinestore.PUBLISH).get(NDI_KEY)
    if not isinstance(ndi, dict):
        return {}
    return {int(k): v for k, v in ndi.items() if str(k).isdigit() and isinstance(v, str)}


def save_here(home, chosen: dict[int, str]) -> None:
    """`chosen` into this Mac's store, whole; a write that fails is said on
    stderr and costs only the memory (`machinestore.keep`)."""
    machinestore.keep(home, machinestore.PUBLISH,
                      {NDI_KEY: {str(k): v for k, v in sorted(chosen.items())}})


def apply_here(slots, here: dict[int, str]) -> None:
    """At launch, before the publishers open: this Mac's choice over the
    config's, for each output the panel may ask for (`can_ask`)."""
    for sl in slots or ():
        if sl.n in here and can_ask(sl):
            sl.ndi = here[sl.n]


def can_ask(slot) -> bool:
    """An output the panel may turn NDI on and off for: one with a window."""
    return not slot.publish_only


def ndi_of(slot) -> str:
    """The name `slot` sends (or is about to send) over NDI, "" for none."""
    asked = getattr(slot, "ndi_asked", None)
    return asked if asked is not None else slot.ndi


def ask_ndi(slot, on: bool, home=None, slots=None) -> str:
    """Ask for `slot`'s NDI sender on or off; the next frame makes it so.
    With `home`, this Mac's store is written on the pool (never the asking
    thread), with every output of `slots` as it now stands. The name it
    will send under ("" = off)."""
    if not can_ask(slot):
        return slot.ndi
    name = (ndi_of(slot) or default_ndi_name(slot.n)) if on else ""
    slot.ndi_asked = name
    if home is not None:
        chosen = {sl.n: ndi_of(sl) for sl in (slots or (slot,)) if can_ask(sl)}
        pool.submit(save_here, home, chosen)
    return name


SYPHON_LIB = "syphon"
NO_SYPHON = "Syphon is missing here: it runs on macOS, with the syphon-python package"


def syphon_missing() -> str:
    """Why no Syphon server can be made on this machine, "" when one can: its
    library looked for, not imported."""
    try:
        found = importlib.util.find_spec(SYPHON_LIB) is not None
    except (ImportError, ValueError):
        found = False
    return "" if found else NO_SYPHON


def syphon_of(slot) -> str:
    """The name `slot` publishes (or is about to) over Syphon, "" for none."""
    asked = getattr(slot, "syphon_asked", None)
    return asked if asked is not None else slot.syphon


def ask_syphon(slot, on: bool, home=None, slots=None) -> str:
    """Ask for `slot`'s Syphon server on or off; the next frame makes it so.
    With `home`, this Mac's choice is written to its store on the pool (never
    the asking thread), every output of `slots` as it now stands. The name it
    will publish under ("" = off)."""
    if not can_ask(slot):
        return slot.syphon
    name = (syphon_of(slot) or default_syphon_name(slot.n)) if on else ""
    slot.syphon_asked = name
    if home is not None:
        chosen = {str(sl.n): syphon_of(sl) for sl in (slots or (slot,)) if can_ask(sl)}
        pool.submit(machinestore.keep, home, machinestore.OUTPUT, {SYPHON_CHOSEN: chosen})
    return name


def load_syphon(home) -> dict[int, str]:
    """Output number → Syphon name ("" = off), as this Mac last chose; {} with none."""
    if home is None:
        return {}
    raw = machinestore.read(home, machinestore.OUTPUT).get(SYPHON_CHOSEN)
    if not isinstance(raw, dict):
        return {}
    return {int(k): v for k, v in raw.items() if str(k).isdigit() and isinstance(v, str)}


def apply_syphon(slots, chosen: dict[int, str]) -> None:
    """At launch, before the publishers open: this Mac's Syphon choice over the
    output namespace's, for each output a client may ask for (`can_ask`)."""
    for sl in slots or ():
        if sl.n in chosen and can_ask(sl):
            sl.syphon = chosen[sl.n]


def asked(slot) -> bool:
    """An ask for `slot` waits for the frame."""
    return getattr(slot, "ndi_asked", None) is not None or getattr(slot, "syphon_asked", None) is not None


def take_ask(slot, ctx, make_tap, notes: list | None = None, make_ndi=None,
             make_syphon=None) -> bool:
    """The asks for `slot`, carried out — on the frame, with `ctx` (the render
    context) current: its NDI sender and its Syphon server each closed or made
    (by `make_ndi(name, ctx)`, `NdiOut` by default; `make_syphon`, likewise,
    `SyphonOut`).
    A window with publishers gets a tap (`make_tap(ctx)`); one left with none
    frees its tap. True when there was an ask."""
    made = {"ndi": make_ndi or NdiOut, "syphon": make_syphon or SyphonOut}
    wants = {kind: getattr(slot, f"{kind}_asked", None) for kind in made}
    if all(w is None for w in wants.values()):
        return False
    keep = list(slot.publishers)
    for kind, want in wants.items():
        if want is None:
            continue
        setattr(slot, f"{kind}_asked", None)
        kept = []
        for p in keep:
            if p.kind == kind and p.name != want:
                live._quiet(p.close)
            else:
                kept.append(p)
        if want and not any(p.kind == kind for p in kept):
            p = made[kind](want, ctx)
            if notes is not None and hasattr(p, "notes"):
                p.notes = notes
            kept.append(p)
        keep = kept
        setattr(slot, kind, want)
    slot.publishers = keep
    if not slot.publish_only:
        if keep and slot.tap is None:
            slot.tap = make_tap(ctx)
        elif not keep and slot.tap is not None:
            live._quiet(slot.tap.release)
            slot.tap = None
    return True
