"""The media channels' textures: one GL texture per channel,
and the fit pass's shader that lays one into a frame.

`MediaTextures.texture(c, f)` is the one place a channel's picture
becomes a texture, on the frame thread, only when something in the frame
reads the channel (`Renderer.media_texture`, the `media.<c>` graph node):
a channel nothing reads this frame plays on — its clock runs in
`MediaState.poll` — but is never read here, so never uploaded. A frame
of pixels (a still, a decoded video frame, a camera's) is written into
the channel's texture only when its `(frame, t)` moved, into a texture
made again only when its size changed, with mipmaps for the faces'
sampling. A GPU frame (a texture name in the renderer's share group)
never comes through the CPU: a `GL_TEXTURE_2D` one is wrapped as it is
(`ctx.external_texture`; releasing the wrapper never deletes the source's
texture) — one wrapper per distinct (name, size, generation), kept
across channels and frames (`wraps` counts them), so a source that
publishes from a pool of textures (the GRAPH canvas's tap) costs no
wrapper a frame; the generation (`MediaFrame.tex_gen`) tells a texture
made anew under a reused name from the old one, whose wrapper's sampler
state (filter, no repeat) was set on the deleted object — and a `GL_TEXTURE_RECTANGLE` one — what a Syphon client's
IOSurface-backed texture is on macOS GL, which neither moderngl nor a
`sampler2D` can read — is blitted on the GPU into the channel's own 2D
texture when its frame moved (`blits`), mipmapped like an upload. The
blit is the one place this module calls GL itself (PyOpenGL, imported
only when a rectangle frame arrives: it comes with syphon-python).

The way up: an uploaded frame's rows are top first (`MediaFrame.pixels`)
and GL puts the first row at v = 0, so the texture holds the picture
upside down in GL's terms and whoever samples it flips v (`flipped`); a
GPU frame is in GL's own row order (row 0 at the bottom) and is drawn as
it is. Uploading the rows reversed would be a copy of every frame on the
frame thread.

The MEDIA page's previews: a channel the page shows
that nothing in the frame reads gets a small texture of its own
(`preview`), at most `PREVIEW_W` wide, written from every k-th row and
column of the frame — a copy of at most 320 × 180 pixels, against the
8 MB and the mipmaps of a full upload. The renderer decides how often
(`Renderer._for_the_panel`); a GPU frame is not copied at all, it goes
through `texture` as a consumer's would.

A rectangle texture cannot be read as 2D: binding the client's texture as
2D is GL_INVALID_OPERATION and reads whatever 2D texture was bound before
(`test_a_real_syphon_frame_samples_through_the_fit_pass` samples the real
thing).

Render stack (ARCHITECTURE §3): moderngl and numpy only; the frame is
duck-typed (`pixels`, `texture`, `tex_size`, `frame`, `t`, `size`)."""

from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any

import moderngl
import numpy as np

from .glsl import KEY_RAMP

TEX_2D, TEX_RECT = 0x0DE1, 0x84F5      # = media.frame's (a GPU frame's `tex_target`)
PREVIEW_W = 320                        # the widest a MEDIA page preview is uploaded
UPLOAD_RING = 3                        # textures an uploading channel takes in turn (frames the GPU holds in flight)
WRAPPERS = 32                          # GPU frames' wrappers kept, every channel's together

# how a channel's picture fills a frame of another shape: `channels.FITS`,
# by index (`channel.<c>.fit`); a test holds the two equal
FITS = ("cover", "contain", "stretch")
COVER, CONTAIN, STRETCH = range(len(FITS))


def fit_scale(fit: int, src: tuple[int, int], dst: tuple[int, int]) -> tuple[float, float]:
    """The fit pass's scale from the frame's uv to the picture's, about the
    centre: `uv_src = 0.5 + (uv - 0.5) · scale`. Cover crops (each ≤ 1),
    contain letterboxes (each ≥ 1; outside [0, 1] is transparent), stretch
    is 1, 1. An unknown fit is cover."""
    if fit == STRETCH:
        return (1.0, 1.0)
    sw, sh = max(src[0], 1), max(src[1], 1)
    dw, dh = max(dst[0], 1), max(dst[1], 1)
    k = (min if fit == CONTAIN else max)(dw / sw, dh / sh)
    return (dw / (sw * k), dh / (sh * k))


# the fit pass's key modes (`u_key`): off (no keying), keyed here, keyed by a feathered
# ramp (`u_keymask`, read 1:1), and the ramp alone out (into a one-channel
# target, for the feather)
KEY_OFF, KEY_HERE, KEY_MASK, KEY_RAMP_OUT = range(4)

# the fit pass (`Renderer._media_fit`): the channel's texture into a frame-
# sized target, fitted, premultiplied — by its own alpha (a PNG's) and by
# `u_alpha` (a composite's under alpha) — with the letterbox transparent black.
# A keyed channel (black is clear): the shared ramp `k`
# (`glsl.KEY_RAMP`, on the source's straight colour) multiplies the alpha;
# keep colour leaves the premultiplied colour as it was (not inverted: a
# bright pixel kept at alpha 0 would be added), else colour goes with
# alpha. `KEY_RAMP_OUT` writes `k` alone, sampled clamped into the picture (so
# a feather does not eat its edge at the letterbox)
FIT_FS = """
#version 330
in vec2 v_uv;
uniform sampler2D u_src;
uniform vec2 u_scale;      // frame uv → picture uv, about the centre (fit_scale)
uniform int u_flip;        // the texture's first row is the picture's top (an upload)
uniform float u_alpha;
uniform int u_key;         // KEY_OFF, KEY_HERE, KEY_MASK, KEY_RAMP_OUT
uniform sampler2D u_keymask;   // KEY_MASK: the feathered ramp, at the target's size
out vec4 f_color;
""" + KEY_RAMP + """
void main() {
    vec2 uv = 0.5 + (v_uv - 0.5) * u_scale;
    if (u_key == 3) {
        uv = clamp(uv, vec2(0.0), vec2(1.0));
        if (u_flip != 0) uv.y = 1.0 - uv.y;
        f_color = vec4(key_ramp(texture(u_src, uv).rgb), 0.0, 0.0, 1.0);
        return;
    }
    if (any(lessThan(uv, vec2(0.0))) || any(greaterThan(uv, vec2(1.0)))) {
        f_color = vec4(0.0);
        return;
    }
    if (u_flip != 0) uv.y = 1.0 - uv.y;
    vec4 c = texture(u_src, uv);
    if (u_key == 0) {
        f_color = vec4(c.rgb * c.a, c.a) * u_alpha;
        return;
    }
    float k = u_key == 2 ? texelFetch(u_keymask, ivec2(gl_FragCoord.xy), 0).r
                         : key_ramp(c.rgb);
    float cover = c.a * k;
    vec3 rgb = c.rgb * ((u_keep != 0 && u_invert == 0) ? c.a : cover);
    f_color = vec4(rgb, cover) * u_alpha;
}
"""


@dataclass(frozen=True)
class Key:
    """A keyed node's black is clear (`<node>.key.*`,
    `view.KeyState`) as a key pass reads it, held to its ranges: `measure`
    an index into `view.KEY_MEASURES`, `level` and `soft` the ramp, `keep`
    keep colour, `feather` px, `invert`, `ramp` (smooth or linear). Hashable: part of a frame cache key."""

    measure: int = 0
    level: float = 0.02
    soft: float = 0.1
    keep: bool = True
    feather: float = 0.0
    invert: bool = False
    ramp: int = 0                   # an index into `view.KEY_RAMPS`


def key_of(state: Any) -> Key:
    """`state` (a `view.KeyState`, or None for the defaults) as a `Key`, read
    by `getattr` so a state from before a hot reload still reads."""
    return Key(measure=int(getattr(state, "measure", 0) or 0),
               level=min(max(float(getattr(state, "level", 0.02)), 0.0), 1.0),
               soft=min(max(float(getattr(state, "soft", 0.1)), 0.0), 1.0),
               keep=bool(getattr(state, "keep", True)),
               feather=max(float(getattr(state, "feather", 0.0)), 0.0),
               invert=bool(getattr(state, "invert", False)),
               ramp=int(getattr(state, "ramp", 0) or 0))


@dataclass
class _Slot:
    """One channel's texture: the one it owns (uploads), or the wrapper of
    a GPU frame's, and what it holds."""

    tex: moderngl.Texture | None = None      # owned: made here, written here
    key: tuple | None = None                 # the (frame, t) written into it
    flipped: bool = True                     # what `texture` last returned is an upload
    fbo: moderngl.Framebuffer | None = None  # on `tex`: a rectangle frame's blit lands here
    ring: list = field(default_factory=list)  # the uploads' textures, taken in turn (`tex` is the newest)
    turn: int = 0                            # the ring's index of the newest


class MediaTextures:
    """The channels' textures on one context (see the module). `uploads`
    counts the frames written from the CPU and `blits` the rectangle
    frames copied on the GPU, for the tests and the SYSTEM page; `error`
    says why the last rectangle frame could not be copied ("" when it
    could). `previews` counts the MEDIA page's small uploads and
    `preview_bytes_max` the largest of them; `wraps` the GPU frames'
    wrappers made (`_wrappers`, at most `WRAPPERS`, the least recently
    read let go first)."""

    def __init__(self, ctx: moderngl.Context):
        self.ctx = ctx
        self.uploads = 0
        self.blits = 0
        self.wraps = 0
        self.error = ""
        self._slots: dict[str, _Slot] = {}
        self._wrappers: OrderedDict[tuple, moderngl.Texture] = OrderedDict()   # (name, size, gen) → wrapper
        self._read_fbo: int | None = None     # GL's name: the blit's read framebuffer
        self.previews = 0
        self.preview_bytes_max = 0
        self._previews: dict[str, _Slot] = {}  # the page's small textures, by channel
        self._shown: dict[str, tuple] = {}     # channel -> (texture, flipped) the page shows

    def texture(self, c: str, f: Any) -> moderngl.Texture | None:
        """Channel `c`'s texture holding frame `f` (a `MediaFrame`), or None
        for no frame (black). Written only when `f` moved; made again only
        when its size changed; a GPU frame wrapped, never written."""
        if f is None:
            return None
        slot = self._slots.setdefault(c, _Slot())
        if getattr(f, "texture", None) is not None:
            if getattr(f, "tex_target", TEX_2D) == TEX_RECT:
                return self._blitted(slot, f)
            slot.flipped = False
            return self._wrapped(int(f.texture), (int(f.tex_size[0]), int(f.tex_size[1])),
                                 int(getattr(f, "tex_gen", 0)))
        size = tuple(f.size)
        key = (f.frame, f.t)
        tex = slot.tex
        if slot.key != key or tex is None or tuple(tex.size) != size:
            tex = self._next_upload(slot, size)
            tex.write(f.pixels)
            tex.build_mipmaps()
            slot.key = key
            self.uploads += 1
        slot.flipped = True
        return tex

    def _wrapped(self, name: int, size: tuple[int, int], gen: int = 0) -> moderngl.Texture:
        """The wrapper round GL texture `name` of `size`, generation `gen`:
        the one made before for that triple (any channel's), else made now
        with its sampler state set (filter, no repeat — set on the GL
        object, so a texture made anew under a reused name needs its own,
        which the source's bumped generation asks for). A stale wrapper
        is never sampled unless a frame names its triple again, and goes
        when the cache turns over."""
        key = (name, size, gen)
        wrappers = self.__dict__.setdefault("_wrappers", OrderedDict())
        tex = wrappers.get(key)
        if tex is not None:
            wrappers.move_to_end(key)
            return tex
        tex = self.ctx.external_texture(name, size, 4, 0, "f1")
        # GL's default minifier wants mipmaps a wrapped texture lacks:
        # without this it is incomplete and samples black
        tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        tex.repeat_x = tex.repeat_y = False
        wrappers[key] = tex
        self.wraps = getattr(self, "wraps", 0) + 1
        while len(wrappers) > WRAPPERS:
            wrappers.popitem(last=False)[1].release()     # the wrapper only: not the source's texture
        return tex

    def _next_upload(self, slot: _Slot, size: tuple[int, int]) -> moderngl.Texture:
        """The texture the channel's next uploaded frame goes into: the next
        of `UPLOAD_RING` at `size`, so the write never lands in the texture
        the GPU is still reading for the frame before (a write into a
        texture in use waits for the GPU to finish with it). The ring is made
        again when the size changes."""
        if slot.ring and tuple(slot.ring[0].size) != size:
            self._free(slot)
        if not slot.ring and slot.tex is not None:
            self._free(slot)                       # a rectangle frame's own texture
        if len(slot.ring) < UPLOAD_RING:
            tex = self.ctx.texture(size, 4)
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
            slot.ring.append(tex)
            slot.turn = len(slot.ring) - 1
        else:
            slot.turn = (slot.turn + 1) % UPLOAD_RING
            tex = slot.ring[slot.turn]
        slot.tex = tex
        return tex

    @staticmethod
    def _release(slot: _Slot) -> None:
        """Every texture and framebuffer the slot made, released once."""
        seen = set()
        for res in (slot.fbo, slot.tex, *slot.ring):
            if res is not None and id(res) not in seen:
                seen.add(id(res))
                res.release()

    def _free(self, slot: _Slot) -> None:
        """The slot's textures released and forgotten."""
        self._release(slot)
        slot.fbo, slot.tex, slot.key = None, None, None
        slot.ring, slot.turn = [], 0

    def _owned(self, slot: _Slot, size: tuple[int, int]) -> moderngl.Texture:
        """The channel's own texture at `size`: made again (empty) when the
        size changed."""
        if slot.ring:
            self._free(slot)                       # the uploads' ring gives way to the blit's texture
        tex = slot.tex
        if tex is None or tuple(tex.size) != size:
            for res in (slot.fbo, tex):
                if res is not None:
                    res.release()
            slot.fbo = None
            tex = slot.tex = self.ctx.texture(size, 4)
            tex.filter = (moderngl.LINEAR_MIPMAP_LINEAR, moderngl.LINEAR)
            tex.repeat_x = tex.repeat_y = False
            slot.key = None
        return tex

    def _blitted(self, slot: _Slot, f: Any) -> moderngl.Texture | None:
        """A rectangle frame's texture copied on the GPU into the channel's
        own (see the module) when its frame moved; None when GL refused
        (`error` says why) — black, never a raise on the frame thread."""
        size = (int(f.tex_size[0]), int(f.tex_size[1]))
        tex = self._owned(slot, size)
        slot.flipped = False                 # GL's row order: drawn as it is
        key = ("rect", int(f.texture), f.frame, f.t)
        if slot.key == key:
            return tex
        ctx = self.ctx
        if slot.fbo is None:
            slot.fbo = ctx.framebuffer(color_attachments=[tex])
        prev = ctx.fbo
        _ = ctx.error                        # a stale error is not the blit's
        try:
            from OpenGL import GL  # syphon-python's: only a rectangle frame gets here

            if self._read_fbo is None:
                self._read_fbo = int(GL.glGenFramebuffers(1))
            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self._read_fbo)
            GL.glFramebufferTexture2D(GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                                      TEX_RECT, int(f.texture), 0)
            GL.glBindFramebuffer(GL.GL_DRAW_FRAMEBUFFER, slot.fbo.glo)
            w, h = size
            GL.glBlitFramebuffer(0, 0, w, h, 0, 0, w, h, GL.GL_COLOR_BUFFER_BIT, GL.GL_NEAREST)
            GL.glBindFramebuffer(GL.GL_READ_FRAMEBUFFER, self._read_fbo)
            GL.glFramebufferTexture2D(GL.GL_READ_FRAMEBUFFER, GL.GL_COLOR_ATTACHMENT0,
                                      TEX_RECT, 0, 0)
            GL.glBindFramebuffer(GL.GL_FRAMEBUFFER, 0)
        except Exception as e:  # noqa: BLE001 — a feed must not take the frame down
            self.error = f"{type(e).__name__}: {e}"[:120]
            return None
        finally:
            if prev is not None:
                prev.use()                   # moderngl binds what it thinks is bound
        tex.build_mipmaps()
        slot.key = key
        self.blits += 1
        self.error = ""
        return tex

    def preview(self, c: str, f: Any, width: int = PREVIEW_W) -> bool:
        """The MEDIA page's picture of channel `c` from frame `f`: a pixel
        frame written, shrunk to at most `width` wide, into the channel's
        small texture when it moved; a GPU frame through `texture` (no
        copy). True when it wrote pixels. `shown(c)` has the result."""
        if f is None:
            self._shown.pop(c, None)
            return False
        if getattr(f, "texture", None) is not None:
            tex = self.texture(c, f)
            if tex is None:
                self._shown.pop(c, None)
            else:
                self._shown[c] = (tex, self.flipped(c))
            return False
        slot = self._previews.setdefault(c, _Slot())
        key = (f.frame, f.t)
        if slot.key == key and slot.tex is not None:
            self._shown[c] = (slot.tex, True)
            return False
        px = f.pixels
        k = max(1, -(-px.shape[1] // max(int(width), 1)))
        small = np.ascontiguousarray(px[::k, ::k])
        size = (small.shape[1], small.shape[0])
        if slot.tex is None or tuple(slot.tex.size) != size:
            if slot.tex is not None:
                slot.tex.release()
            slot.tex = self.ctx.texture(size, 4)
            slot.tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
            slot.tex.repeat_x = slot.tex.repeat_y = False
        slot.tex.write(small)
        slot.key = key
        self.previews += 1
        self.preview_bytes_max = max(self.preview_bytes_max, small.nbytes)
        self._shown[c] = (slot.tex, True)
        return True

    def shown(self, c: str) -> tuple | None:
        """(texture, flipped) of channel `c`'s last preview, or None."""
        return getattr(self, "_shown", {}).get(c)

    def flipped(self, c: str) -> bool:
        """Whether channel `c`'s texture, as `texture` last returned it, holds
        the picture top row first (an upload: flip v to sample it upright)."""
        slot = self._slots.get(c)
        return True if slot is None else slot.flipped

    def keep(self, letters) -> None:
        """Only channels `letters`' textures kept: each other channel's own
        texture, framebuffer and preview released (a wrapper is the source's
        and stays until its turn in `_wrappers`)."""
        keep = set(letters)
        for slots in (self._slots, getattr(self, "_previews", {})):
            for c in [c for c in slots if c not in keep]:
                self._release(slots.pop(c))
        for c in [c for c in self._shown if c not in keep]:
            del self._shown[c]

    def release(self) -> None:
        """Every texture made here, and every wrapper, released; the next
        `texture` uploads afresh."""
        for slot in [*self._slots.values(), *getattr(self, "_previews", {}).values()]:
            self._release(slot)
        for tex in getattr(self, "_wrappers", {}).values():
            tex.release()
        self._slots, self._previews, self._shown = {}, {}, {}
        self._wrappers = OrderedDict()
        if self._read_fbo is not None:
            try:
                from OpenGL import GL

                GL.glDeleteFramebuffers(1, [self._read_fbo])
            except Exception:  # noqa: BLE001, S110 — a lost context: nothing to free
                pass
            self._read_fbo = None


UI_TEXTURES = 256       # the most thumbnails kept; the least recently drawn goes first
UI_UPLOADS = 4          # thumbnails uploaded a frame at most; the rest wait their turn


class UiTextures:
    """Small pictures the control panel draws — the MEDIA page's library
    thumbnails — as textures of the render context. The page
    decodes a thumbnail's PNG on the media pool and hands the pixels here
    (`put`); the renderer makes the texture in its own frame (`upload`),
    with its context current, so the panel never makes a GL object on the
    control window's context (the share group shares textures, not the
    state moderngl keeps for its context). `get` is the texture once made,
    None until then. At most `limit` are kept: the one drawn least
    recently is released first, one at a time; at most `UI_UPLOADS` are
    uploaded a frame, so a page of new thumbnails costs the frame thread a
    few small uploads, never all of them at once."""

    def __init__(self, ctx: moderngl.Context, limit: int = UI_TEXTURES):
        self.ctx = ctx
        self.limit = limit
        self._tex: dict[Any, moderngl.Texture] = {}   # oldest first (insertion order)
        self._todo: dict[Any, tuple[tuple[int, int], bytes]] = {}

    def get(self, key) -> moderngl.Texture | None:
        tex = self._tex.pop(key, None)
        if tex is not None:
            self._tex[key] = tex          # drawn now: the newest
        return tex

    def put(self, key, size: tuple[int, int], data: bytes) -> None:
        """Queue RGBA8 pixels `data` of `size`, rows top first, for `upload`."""
        if key not in self._tex:
            self._todo[key] = (tuple(size), data)

    def upload(self, most: int = UI_UPLOADS) -> None:
        """On the frame thread, the render context current: up to `most` of
        what was put, oldest first."""
        for key in list(self._todo)[:most]:
            size, data = self._todo.pop(key)
            tex = self.ctx.texture(size, 4, data)
            tex.repeat_x = tex.repeat_y = False
            self._tex[key] = tex
        while len(self._tex) > self.limit:
            old = next(iter(self._tex))
            self._tex.pop(old).release()

    def release(self) -> None:
        for tex in self._tex.values():
            tex.release()
        self._tex, self._todo = {}, {}
