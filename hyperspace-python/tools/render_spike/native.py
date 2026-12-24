"""The Rust half through ctypes (`native/src/lib.rs`).

The publishing calls go through `PyDLL`, which keeps the GIL: they last about a
microsecond, and a call that let the GIL go would have to queue for it again."""

from __future__ import annotations

import ctypes as C
import sys
import time
from pathlib import Path
from typing import Any

import numpy as np

from .scene import FX, Scene

_LIB = {"darwin": "librender_spike.dylib"}.get(sys.platform, "librender_spike.so")
PATH = Path(__file__).parent / "native" / "target" / "release" / _LIB

_D, _F, _I = C.c_double, C.c_float, C.c_int


class State(C.Structure):
    _fields_ = [("at", _D), ("ql", _D * 4), ("qr", _D * 4), ("rates", _D * 6), ("turn", _D * 9),
                ("depth4", _D), ("zoom", _D), ("bright", _D), ("lines_alpha", _D),
                ("points_alpha", _D), ("phase", _D), ("phase_rate", _D), ("time", _D),
                ("vp", _F * 16), ("model", _F * 16), ("mix", _F), ("fx_zoom", _F),
                ("swirl", _F), ("segments", C.c_int32)]


class Config(C.Structure):
    _fields_ = [("window", C.c_void_p), ("make_current", C.c_void_p), ("swap", C.c_void_p),
                ("swap_interval", C.c_void_p), ("get_proc", C.c_void_p),
                *((k, C.c_char_p) for k in ("line_vs", "line_fs", "point_vs", "point_fs",
                                            "quad_vs", "fx_fs")),
                ("verts", C.c_void_p), ("n_verts", C.c_size_t), ("edges", C.c_void_p),
                ("n_edges", C.c_size_t), ("n_points", C.c_size_t), ("flat", _I), ("width", _I),
                ("height", _I), ("hz", _D), ("rate", _D), ("carry", _I), ("realtime", _I)]


SHOWN = np.dtype([("presented", "f8"), ("motion_at", "f8"), ("state_at", "f8"), ("cpu", "f8")])


def state(sc: Scene, size: tuple[int, int], t: float, out: State, at: float) -> State:
    """`sc` as it stands, made at `at`, its clock at `t`."""
    from hyperspace.geometry import eye_matrix, is_3d, posed_model
    from hyperspace.params import PLANES

    sh, fx = sc.shape, sc.knobs
    flat = is_3d(sh.form)         # a 3D shape's W planes turn nothing
    ql, qr = sh.spin_of(flat=flat)
    out.at, out.time = at, t
    out.ql[:], out.qr[:] = ql, qr
    out.rates[:] = [0.0 if flat and "W" in plane else rate
                    for plane, rate in zip(PLANES, sc.rates(), strict=True)]
    out.turn[:] = sh.turn().ravel()
    out.depth4, out.zoom, out.bright = sh.depth4, sh.zoom, sh.bright
    out.lines_alpha, out.points_alpha = sh.lines_alpha, sh.points_alpha
    out.phase, out.phase_rate = sc.fx.phase.get(FX, 0.0), fx["speed"]
    out.vp[:] = eye_matrix(*size).astype("f4").T.ravel()
    out.model[:] = posed_model(sh.pose).astype("f4").T.ravel()
    out.mix, out.fx_zoom, out.swirl, out.segments = fx["mix"], fx["zoom"], fx["swirl"], round(fx["segments"])
    return out


class Native:
    """The library over `sc` in `win`."""

    def __init__(self, sc: Scene, win: Any, size: tuple[int, int], *, hz: float = 60.0,
                 rate: float = 60.0, carry: bool = True, realtime: bool = False):
        import glfw

        from hyperspace import fx, geometry, glsl, render

        if not PATH.exists():
            raise SystemExit("run tools/render_spike/build.sh first")
        self.lib, self.fast = C.CDLL(str(PATH)), C.PyDLL(str(PATH))
        self.lib.rs_start.restype = C.c_void_p
        self.lib.rs_stop.restype, self.lib.rs_stop.argtypes = C.c_size_t, [C.c_void_p]
        self.lib.rs_take.restype = C.c_uint64
        self.lib.rs_take.argtypes = [C.c_void_p, C.c_void_p, C.c_char_p]
        self.fast.rs_publish.argtypes = [C.c_void_p, C.c_void_p]
        self.fast.rs_publish_reads.argtypes = [C.c_void_p, C.c_char_p, C.c_size_t]
        spec = sc.fx.specs[FX]
        shader = Path(fx.FX_DIR) / f"{FX.split('.')[0]}.glsl"
        lib = (Path(fx.FX_DIR) / "_lib.glsl").read_text()
        g = geometry.geom(sc.shape.form)
        self._v = np.ascontiguousarray(g["V"], dtype="f8")
        self._e = np.ascontiguousarray(g["E"], dtype="u4")
        dll = glfw._glfw

        def text(s: str) -> bytes:
            return s.strip().encode()

        def fn(name: str) -> int | None:
            return C.cast(getattr(dll, name), C.c_void_p).value

        self.config = Config(
            C.cast(win, C.c_void_p), fn("glfwMakeContextCurrent"), fn("glfwSwapBuffers"),
            fn("glfwSwapInterval"), fn("glfwGetProcAddress"), text(render.LINE_VS),
            text(render.LINE_FS), text(render.POINT_VS), text(render.POINT_FS), text(glsl.QUAD_VS),
            text(fx.fragment_source(lib, shader.read_text(), clocks=spec.clocks)),
            self._v.ctypes.data, len(self._v), self._e.ctypes.data, len(self._e),
            0 if g.get("curve") else g.get("corners", g["n"]),
            geometry.is_3d(sc.shape.form), *size, hz, rate, carry, realtime)
        self.handle: Any = None

    def picture(self, s: State) -> np.ndarray:
        """`s` drawn here and now: (h, w, 3), bottom row first."""
        out = np.zeros((self.config.height, self.config.width, 3), dtype="u1")
        err = self.lib.rs_picture(C.byref(self.config), C.byref(s), out.ctypes.data_as(C.c_void_p))
        if err:
            raise SystemExit(f"the Rust frame failed: {err:#x}")
        return out

    def start(self, first: State, addr: str = "") -> None:
        import glfw

        glfw.make_context_current(None)
        self.handle = C.c_void_p(self.lib.rs_start(C.byref(self.config), C.byref(first),
                                                   addr.encode() if addr else None))

    def publish(self, s: State) -> None:
        self.fast.rs_publish(self.handle, C.byref(s))

    def publish_reads(self, blob: bytes) -> None:
        self.fast.rs_publish_reads(self.handle, blob, len(blob))

    def stop(self) -> tuple[np.ndarray, str, int]:
        """Every frame shown (`SHOWN`), what the thread said, and the requests served."""
        out = np.zeros(self.lib.rs_stop(self.handle), dtype=SHOWN)
        said = C.create_string_buffer(256)
        served = self.lib.rs_take(self.handle, out.ctypes.data, said)
        return out, said.value.decode(), served


def now() -> float:
    return time.monotonic()
