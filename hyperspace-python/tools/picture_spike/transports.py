"""The ways a picture crosses from one process to another on one Mac, each as
a sending end (`Out`) and a receiving end (`In`). Both processes use both: the
engine sends ``onair`` and ``thumbs`` and receives ``graph``; the panel
receives the first two and sends the third.

- ``none``: nothing crosses. The baseline every other option is measured
  against.
- ``s1``, Syphon: the sending end is the app's own `media.publish.SyphonOut`
  (the texture handed to a Syphon server, copied on the GPU into the server's
  IOSurface); the receiving end is the app's own `media.syphon.SyphonSource`
  (a Syphon client's rectangle texture), reading the server's frame at
  every reader frame or only on Syphon's new-frame signal (`run`'s
  ``--read``); ``paced``, every frame with the signals' times heard by a
  `media.remote.Pace`, which the reader's loop sleeps by. The server is found by name in Syphon's directory while the
  processes set up.
- ``s2``, raw IOSurface: the sending end makes a global IOSurface and sends
  its id; each frame its picture is blitted into the surface, or drawn into
  it directly when the sender draws there (`Out.fbo`, the thumbnail atlas),
  then `glFlush`. The receiving end looks the id up and binds the surface to
  a rectangle texture of its own context, read as a Syphon frame is.
- ``s3``, shared memory: the sending end is the app's own
  `media.publish.NdiOut`, its double pixel-pack-buffer readback, sending
  through a `common.ShmSender` instead of NDI; the receiving end copies the
  newest slot out and uploads it, and hears when each frame landed (the
  ring's signals) as a Syphon reader hears Syphon's.

A receiving end hands back a `media.frame.MediaFrame` the app's
`media_tex.MediaTextures` turns into a texture, so the cost of that last
step (a blit of a rectangle texture, or an upload) is the app's own."""

from __future__ import annotations

import time

import moderngl

from . import common as C

OPTIONS = ("none", "s1", "s2", "s3")
READS = ("every", "signal", "paced")     # how a Syphon reader reads (`SyphonIn`)
NEEDS_MACOS = frozenset({"s1", "s2"})


class Out:
    """A picture sent under `name`: `desc` tells the receiving end where to
    find it; `publish(tex, fbo)` sends the picture `tex` holds (`fbo` is a
    framebuffer on it). `fbo`, when not None, is a framebuffer the sender
    should draw into instead: what it draws there is sent with no copy."""

    desc: dict
    fbo = None
    tex = None

    def publish(self, tex: moderngl.Texture, fbo: moderngl.Framebuffer) -> None: ...

    def close(self) -> None: ...


class In:
    """A picture received from `desc`: `frame()` is the newest
    `MediaFrame`, or None while there is none."""

    def frame(self): ...

    def close(self) -> None: ...


# ---------------------------------------------------------------- none


class NoneOut(Out):
    def __init__(self, name, ctx, size, **_):
        self.desc = {"none": name}


class NoneIn(In):
    def __init__(self, desc, ctx, **_):
        pass

    def frame(self):
        return None


# ---------------------------------------------------------------- s1: Syphon


class SyphonOut(Out):
    def __init__(self, name, ctx, size, **_):
        from hyperspace.media.publish import SyphonOut as App

        self.out = App(name, ctx)
        if str(self.out.status).startswith("error"):
            raise RuntimeError(self.out.status)
        self.desc = {"syphon": name}

    def publish(self, tex, fbo):
        self.out.publish(tex, 0.0)
        if str(self.out.status).startswith("error"):
            raise RuntimeError(self.out.status)

    def close(self):
        self.out.close()


def find_syphon(name: str, poll, timeout: float = 10.0):
    """The description of the Syphon server called `name`, found in Syphon's
    directory on this (the main) thread, `poll` spinning its run loop."""
    import syphon

    d = syphon.SyphonServerDirectory()
    until = time.monotonic() + timeout
    try:
        while time.monotonic() < until:
            poll()
            for desc in d.servers:
                if desc.name == name:
                    return desc
            time.sleep(0.02)
    finally:
        d.close()
    raise RuntimeError(f"no Syphon server {name!r} after {timeout:.0f} s")


class SyphonIn(In):
    """`every_frame`: the frame read at every `frame()`, not only on Syphon's
    signal; `pace` (a `media.remote.Pace`) hears each signal's time."""

    def __init__(self, desc, ctx, poll=lambda: None, every_frame=False, pace=None, **_):
        from hyperspace.media.syphon import SyphonSource

        found = find_syphon(desc["syphon"], poll)
        self.src = SyphonSource(f"syphon:spike/{desc['syphon']}", lambda: found,
                                every_frame=every_frame,
                                heard=pace.signal if pace is not None else None)
        self.src._opened()

    def frame(self):
        return self.src.gl_poll()

    def close(self):
        self.src._drop()


# ---------------------------------------------------------------- s2: raw IOSurface


class SurfaceOut(Out):
    """`direct`: the sender draws into the surface (`fbo`) and `publish` only
    flushes."""

    def __init__(self, name, ctx, size, direct=False, **_):
        self.ctx, self.size = ctx, size
        self.io = C.IOSurfaces()
        _, ptr, sid = self.io.make(size)
        self.rect = self.io.texture(ptr, size)
        self.glo, wrapped = C.rect_framebuffer(ctx, self.rect)
        self.fbo = wrapped if direct else None
        self.desc = {"iosurface": sid, "size": list(size)}

    def publish(self, tex, fbo):
        from OpenGL import GL

        if fbo is not self.fbo:
            C.blit(self.ctx, fbo.glo, self.glo, self.size)
        GL.glFlush()


class SurfaceIn(In):
    def __init__(self, desc, ctx, **_):
        from hyperspace.media.frame import TEX_RECT

        self.io = C.IOSurfaces()
        self.size = tuple(desc["size"])
        self.rect = self.io.texture(self.io.lookup(desc["iosurface"]), self.size)
        self.target, self.n = TEX_RECT, 0

    def frame(self):
        from hyperspace.media.frame import MediaFrame

        # no new-frame signal: every read is taken as a new frame
        self.n += 1
        return MediaFrame(None, time.monotonic(), self.n, texture=self.rect,
                          tex_size=self.size, tex_target=self.target)


# ---------------------------------------------------------------- s3: shared memory


class ShmOut(Out):
    def __init__(self, name, ctx, size, **_):
        from hyperspace.media.publish import NdiOut

        self.ring = C.ShmRing(name, size, create=True)
        self.out = NdiOut(name, ctx, make_sender=lambda _n, _s: C.ShmSender(self.ring))
        self.desc = {"shm": name}

    def publish(self, tex, fbo):
        self.out.publish(tex, 0.0)
        if str(self.out.status).startswith("error"):
            raise RuntimeError(self.out.status)

    @property
    def readback_ms(self) -> float:
        return self.out.readback_ms

    def close(self):
        self.out.close()
        self.ring.close()


class ShmIn(In):
    """`pace` (a `media.remote.Pace`) hears when each frame landed, from the
    ring's signals, as a Syphon reader's hears Syphon's; `signalled` counts
    them."""

    def __init__(self, desc, ctx, pace=None, **_):
        self.ring = C.ShmRing(desc["shm"])
        self.seq, self.last = 0, None
        self.pace, self.signalled = pace, 0
        self.landed: dict[int, int] = {}     # each frame heard, by its stamp: when it landed, ns
        self.src = self             # where the reader looks for `signalled`, as on a Syphon reader

    def frame(self):
        from hyperspace.media.frame import MediaFrame

        for q, stamp, t in self.ring.signals(self.signalled):
            self.signalled = q
            self.landed[stamp] = t
            if self.pace is not None:
                self.pace.signal(t / 1e9)
        seq, px = self.ring.read(self.seq)
        if px is not None:
            self.seq = seq
            self.last = MediaFrame(px, time.monotonic(), seq)
        return self.last

    def close(self):
        self.last = None
        self.ring.close()


OUTS = {"none": NoneOut, "s1": SyphonOut, "s2": SurfaceOut, "s3": ShmOut}
INS = {"none": NoneIn, "s1": SyphonIn, "s2": SurfaceIn, "s3": ShmIn}


def out(option: str, name: str, ctx, size, **kw) -> Out:
    return OUTS[option](name, ctx, size, **kw)


def inp(option: str, desc: dict, ctx, **kw) -> In:
    return INS[option](desc, ctx, **kw)
