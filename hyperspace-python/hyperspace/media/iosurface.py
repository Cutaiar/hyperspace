"""The Mac's calls on an IOSurface: a picture in the GPU's memory that one program draws into and
another reads where it lies, given its number. Nothing here copies but `pixels`.

A surface is named by its pointer, held until `let_go`, and lives while anyone holds it, whatever
became of the program that made it. macOS alone: `calls` loads the frameworks, and raises OSError
elsewhere."""

from __future__ import annotations

import ctypes as C
from functools import cache

import numpy as np

from .frame import TEX_RECT

BGRA = 0x42475241               # the one pixel format Syphon's servers make, 'BGRA'
GL_BGRA, GL_RGBA8, GL_8888_REV = 0x80E1, 0x8058, 0x8367
GL_BOUND_RECT = 0x84F6          # GL_TEXTURE_BINDING_RECTANGLE
GL_FILTERS, GL_WRAPS = (0x2800, 0x2801), (0x2802, 0x2803)
GL_LINEAR, GL_CLAMP = 0x2601, 0x812F
READ_ONLY = 1                   # kIOSurfaceLockReadOnly

_VP, _U32, _INT = C.c_void_p, C.c_uint32, C.c_int


class Calls:
    """`gl` and `io` are the OpenGL and IOSurface frameworks, `cf` CoreFoundation."""

    def __init__(self, gl: C.CDLL, io: C.CDLL, cf: C.CDLL):
        self.gl, self.io, self.cf = gl, io, cf
        for lib, name, res, *args in (
                (io, "IOSurfaceLookup", _VP, _U32), (io, "IOSurfaceGetID", _U32, _VP),
                (io, "IOSurfaceGetSeed", _U32, _VP), (io, "IOSurfaceGetPixelFormat", _U32, _VP),
                (io, "IOSurfaceGetWidth", C.c_size_t, _VP), (io, "IOSurfaceGetHeight", C.c_size_t, _VP),
                (io, "IOSurfaceGetBytesPerRow", C.c_size_t, _VP), (io, "IOSurfaceGetBaseAddress", _VP, _VP),
                (io, "IOSurfaceLock", _INT, _VP, _U32, _VP), (io, "IOSurfaceUnlock", _INT, _VP, _U32, _VP),
                (cf, "CFRelease", None, _VP),
                (gl, "CGLGetCurrentContext", _VP),
                (gl, "CGLTexImageIOSurface2D", _INT, _VP, _U32, _U32, _INT, _INT, _U32, _U32, _VP, _U32),
                (gl, "glGetIntegerv", None, _U32, _VP), (gl, "glGenTextures", None, _INT, _VP),
                (gl, "glDeleteTextures", None, _INT, _VP), (gl, "glBindTexture", None, _U32, _U32),
                (gl, "glTexParameteri", None, _U32, _U32, _INT)):
            f = getattr(lib, name)
            f.restype, f.argtypes = res, args

    def look_up(self, number: int) -> int | None:
        """The surface numbered `number`, made in any program; None where there is none."""
        return self.io.IOSurfaceLookup(number) or None

    def let_go(self, surface: int) -> None:
        self.cf.CFRelease(surface)

    def number(self, surface: int) -> int:
        return self.io.IOSurfaceGetID(surface)

    def size(self, surface: int) -> tuple[int, int]:
        return self.io.IOSurfaceGetWidth(surface), self.io.IOSurfaceGetHeight(surface)

    def form(self, surface: int) -> int:
        return self.io.IOSurfaceGetPixelFormat(surface)

    def seed(self, surface: int) -> int:
        """Another number each time it was drawn into."""
        return self.io.IOSurfaceGetSeed(surface)

    def texture(self, surface: int) -> int:
        """A rectangle texture of the current context that is the surface's own memory; raises
        RuntimeError where the system refuses it."""
        ctx = self.gl.CGLGetCurrentContext()
        if not ctx:
            raise RuntimeError("no GL context is current")
        w, h = self.size(surface)
        was, name = C.c_int(0), C.c_uint32(0)
        self.gl.glGetIntegerv(GL_BOUND_RECT, C.byref(was))
        self.gl.glGenTextures(1, C.byref(name))
        self.gl.glBindTexture(TEX_RECT, name)
        try:
            bad = self.gl.CGLTexImageIOSurface2D(ctx, TEX_RECT, GL_RGBA8, w, h, GL_BGRA, GL_8888_REV, surface, 0)
            for p in GL_FILTERS:
                self.gl.glTexParameteri(TEX_RECT, p, GL_LINEAR)
            for p in GL_WRAPS:
                self.gl.glTexParameteri(TEX_RECT, p, GL_CLAMP)
        finally:
            self.gl.glBindTexture(TEX_RECT, was.value)
        if bad:
            self.delete(name.value)
            raise RuntimeError(f"CGLTexImageIOSurface2D: error {bad}")
        return name.value

    def delete(self, texture: int) -> None:
        """With no context current there is none of its textures left to delete."""
        if self.gl.CGLGetCurrentContext():
            self.gl.glDeleteTextures(1, C.byref(C.c_uint32(texture)))

    def pixels(self, surface: int) -> np.ndarray:
        """A copy of it, H×W×4, BGRA, its rows as they lie."""
        w, h = self.size(surface)
        if self.io.IOSurfaceLock(surface, READ_ONLY, None):
            raise RuntimeError("the surface cannot be read")
        try:
            row = self.io.IOSurfaceGetBytesPerRow(surface)
            at = (C.c_uint8 * (row * h)).from_address(self.io.IOSurfaceGetBaseAddress(surface))
            return np.frombuffer(at, np.uint8).reshape(h, row)[:, :w * 4].reshape(h, w, 4).copy()
        finally:
            self.io.IOSurfaceUnlock(surface, READ_ONLY, None)


@cache
def calls() -> Calls:
    at = "/System/Library/Frameworks/{0}.framework/{0}"
    return Calls(*(C.CDLL(at.format(name)) for name in ("OpenGL", "IOSurface", "CoreFoundation")))
