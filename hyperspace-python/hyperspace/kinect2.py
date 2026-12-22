"""An Xbox One Kinect (Kinect v2) as a device: a live point cloud and its
pictures, through libfreenect2.

A ``kind = "kinect2"`` entry publishes ``cloud:<role>`` (`devices.PointCloud`,
drawn by the render graph's point-cloud node) and the pictures
``kinect2:<role>/depth`` (near white, far dark, no reading black), while
chosen ``kinect2:<role>/color`` or ``kinect2:<role>/ir``, and
``kinect2:<role>/people`` (the infrared as the people's pose model is given
it: cut by the depth). It has no sink channels.
With the setting `lanes` on it also feeds the first person's joints as route
lanes under the scheme ``people`` (`jointfeed`: ``people:first/r_wrist.x``), and
asks for the people for as long as it is on.

**Where the work is.** Unlike the 360's, this sensor sends raw time-of-flight
phase pictures, and libfreenect2 turns them into depth on this machine: its
*packet pipeline* (the entry's `pipeline`: OpenCL, OpenGL or the CPU). It
also undistorts the depth with the sensor's factory intrinsics, and with
colour on, registers the 1920 × 1080 colour picture onto it. libfreenect2 is
C++: it is reached through ``hs_freenect2``, a C library of our own in
``vendor/freenect2-shim`` (built by ``tools/build_freenect2.sh``), loaded
inside the device's thread, so importing the app needs none of it.

**The picture.** libfreenect2's undistorted depth is a pinhole with the IR
camera's own fx, fy, cx and cy, and a mirror image. `pinhole_map` resamples
it, nearest pixel, into the model the rest of the app uses for a depth
sensor: square pixels of focal length fx, centred on (W/2, H/2), as the
camera sees the room. So `kinect.deproject`, the crop (`crops`), the body
fit's view (`skeleton.View`) and a recording's `view` hold for it unchanged.

**The frame, the entry, the crop, the threads** are as `kinect.py` says for
the 360 (`KinectDevice`, which this device is with another sensor, spec and
media kind). The entry (all optional): `serial` (which sensor, "" the one at
`index`), `index` (0), `near` and `far` (metres; 0.5, 4.5), `centre` (2.0),
`step` (2: at most 54 272 points), `mirror` (true), `lanes` (false; with `lanes_x`, `lanes_y` and `lanes_reach`, the
lanes' middle and reach in metres), `colors` (false: the
video it shows from the start is the colour picture), `pipeline` ("auto":
OpenCL, then the CPU) and `filters` (true).

**Colour.** The colour stream starts with the sensor, always: libfreenect2
starts it only on an open, and on macOS a close takes about 4 s (it reboots
the sensor). Hidden, the colour picture is decoded (a JPEG every colour frame)
but not registered onto the depth; shown, it is registered every frame. So a
change of video is instant; a restart and a reconnect still close and open.

**People.** Beside the body fit, a `peopletrack.PeopleTracker` finds
everyone in the sensor's infrared picture while asked (`people`,
`DeviceRegistry.people`). While they are asked for, the sensor reads the
infrared with every depth picture, shown or not (`Sensor.ir_wanted`): it
comes out of the same undistortion and resample as the depth, so it is the
depth's own frame pixel for pixel (`people_picture`). The tracker cuts it
by that depth before the model sees it (`people.cut_picture`). Holding
``/people`` asks for the people, and is filled with each picture the model
was given, mirrored as the cloud. Which a body mask
follows, the fit or the first person, is the mask's (`bodymask.<n>.body`,
`DeviceRegistry.body`).

**What it has and has not.** No motor, no tilt and no accelerometer: the body
fit finds up from the floor alone. The colour camera's exposure (automatic
with a compensation, or a manual integration time and gain) and the LED are
the pane's, sent only for a `request`; nothing moves by itself."""

from __future__ import annotations

import ctypes as C
import ctypes.util
import os
import threading
import time
from dataclasses import dataclass, replace
from functools import lru_cache
from pathlib import Path
from typing import Any, cast

import numpy as np

from . import devices, peopletrack, skeleton
from .jointfeed import JointLanes
from .kinect import Fault, KinectDevice, _rgba
from .kinect2spec import (
    COMPENSATION,
    EXPOSURE_MAX,
    FLIPPED,
    FOCAL,
    GAIN_MAX,
    GAIN_MIN,
    IR_WHITE,
    LED_MAX,
    LEDS,
    H,
    Options,
    W,
    check,
    placed,
)
from .people import Person
from .people import first as first_person

PUMP_MS = 50         # one wait for a depth frame: how soon a close is seen
JOIN_S = 6.0         # closing waits this long for the thread: libfreenect2's close takes 4.1–4.3 s on macOS
ABI = 1              # the hs_freenect2 this module is written against (HS_F2_ABI)
SHIM_ENV = "HYPERSPACE_FREENECT2"     # a path to libhs_freenect2, to use instead of the built one
# libfreenect2 has one context for every sensor in the process (hs_freenect2's own),
# and it is not safe from two threads at once: a close while another sensor's thread
# enumerates and opens frees what that one is reading. Every open and close holds
# this, so two sensors' threads take turns (kept across a hot reload: one lock)
CONTEXT: Any = globals().get("CONTEXT") or threading.Lock()
SHIM_DIR = Path(__file__).resolve().parents[1] / "vendor" / "freenect2-shim" / "out" / "lib"
SHIM_NAMES = ("libhs_freenect2.dylib", "libhs_freenect2.so")
BUILD_HINT = "hs_freenect2 is not built (tools/build_freenect2.sh)"
BLINK_MS = 500       # the LED's blink, on and off
PEOPLE_IR_STARTING = "the infrared starts with the next frame"


# ---------------------------------------------------------------- the picture

@dataclass(frozen=True)
class PinholeMap:
    """Where each pixel of the centred picture is read from in libfreenect2's:
    `index` (H×W) the flat index of its pixel there, or -1 where none looks
    along the same ray; `take` the same indices with -1 read as 0, and `none`
    where it was -1, both flat, made once for `resample`. Read-only."""

    index: np.ndarray
    take: np.ndarray
    none: np.ndarray


@lru_cache(maxsize=4)
def pinhole_map(fx: float, fy: float, cx: float, cy: float, flipped: bool = FLIPPED,
                size: tuple[int, int] = (W, H)) -> PinholeMap:
    """The centred, square-pixel picture of focal length `fx` (H×W, as the
    camera sees the room), pixel by pixel from libfreenect2's undistorted one.
    libfreenect2's ray through column c and row r runs ((c + 0.5 − cx) / fx,
    (r + 0.5 − cy) / fy) per metre of depth, x flipped when its picture is a
    mirror image (`flipped`); the centred picture's through (u, v) runs
    ((u − W/2) / fx, (v − H/2) / fx)."""
    w, h = size
    sign = -1.0 if flipped else 1.0
    u = np.arange(w, dtype=np.float64)
    v = np.arange(h, dtype=np.float64)
    c = np.rint(sign * (u - w / 2) + cx - 0.5).astype(np.int64)
    r = np.rint((v - h / 2) * (fy / fx) + cy - 0.5).astype(np.int64)
    ok = ((r >= 0) & (r < h))[:, None] & ((c >= 0) & (c < w))[None, :]
    index = np.where(ok, r[:, None] * w + c[None, :], -1)
    m = PinholeMap(index, np.maximum(index, 0).ravel(), (index < 0).ravel())
    for a in (m.index, m.take, m.none):
        a.flags.writeable = False
    return m


def resample(src: np.ndarray, m: PinholeMap) -> np.ndarray:
    """`src` (libfreenect2's H×W, or H×W×4 bytes a pixel) as the centred
    picture `m` describes: each pixel the one it names, 0 where none. A
    4-byte pixel is moved as one 32-bit word."""
    h, w = m.index.shape
    packed = src.ndim == 3 and src.shape[2] == 4 and src.dtype == np.uint8
    flat = np.ascontiguousarray(src).view(np.uint32).reshape(-1) if packed else src.reshape(-1)
    out = np.take(flat, m.take)
    out[m.none] = 0
    return out.view(np.uint8).reshape(h, w, 4) if packed else out.reshape(h, w)


def depth_mm(depth: np.ndarray) -> np.ndarray:
    """libfreenect2's float millimetres (0 no reading) as uint16 millimetres."""
    return np.rint(np.clip(depth, 0.0, 65535.0)).astype(np.uint16)


def ir_grey(ir: np.ndarray) -> np.ndarray:
    """The infrared reading (0..65535) as 8-bit grey: its square root, `IR_WHITE`
    and above white, so a dim room is not black."""
    return np.rint(np.sqrt(np.clip(ir, 0.0, IR_WHITE) / IR_WHITE) * 255.0).astype(np.uint8)


# ---------------------------------------------------------------- hs_freenect2

def shim_paths() -> list[str]:
    """Where libhs_freenect2 is looked for, in order: `SHIM_ENV`, the build's
    `out/lib`, then the system's library path."""
    names = [os.environ[SHIM_ENV]] if os.environ.get(SHIM_ENV) else []
    names += [str(SHIM_DIR / n) for n in SHIM_NAMES if (SHIM_DIR / n).exists()]
    if found := ctypes.util.find_library("hs_freenect2"):
        names.append(found)
    return names


def _load() -> C.CDLL:
    for n in shim_paths():
        try:
            lib = C.CDLL(n)
        except OSError:
            continue
        break
    else:
        raise Fault(BUILD_HINT)
    p, i, f, s = C.c_void_p, C.c_int, C.c_float, C.c_char_p
    fp, u8, ip, u32 = C.POINTER(C.c_float), C.POINTER(C.c_uint8), C.POINTER(C.c_int), C.POINTER(C.c_uint32)
    for name, res, args in (
            ("abi", i, []), ("pipelines", i, [s, i]), ("said", i, [s, i]),
            ("count", i, []), ("serial", i, [i, s, i]),
            ("open", p, [s, i, s, i, f, f, i, i]),
            ("info", i, [p, s, i, s, i, s, i]),
            ("ir_params", i, [p, fp]), ("color_params", i, [p, fp]),
            ("wait", i, [p, i, fp, fp, u8, u8, ip, u32, u32]),
            ("color_auto", i, [p, f]), ("color_manual", i, [p, f, f]),
            ("color_exposure_ms", f, [p]), ("color_gain", f, [p]),
            ("led", i, [p, i, i, i, i, i]), ("close", None, [p])):
        fn = getattr(lib, f"hs_f2_{name}")
        fn.restype, fn.argtypes = res, args
    if lib.hs_f2_abi() != ABI:
        raise Fault(f"hs_freenect2 is ABI {lib.hs_f2_abi()}, this build needs {ABI}: "
                    "run tools/build_freenect2.sh again")
    return lib


def _text(fn, *args, n: int = 256) -> str:
    buf = C.create_string_buffer(n)
    fn(*args, buf, n)
    return buf.value.decode("utf-8", "replace")


class Sensor:
    """One Kinect v2 through hs_freenect2, used only on its device's thread:
    the streams, the colour camera's exposure and the LED. `apply` serves a
    request; `info` is what the telemetry is made of. Opening it starts its
    streams, colour always (see the module docstring); a restart opens it
    again, a change of video does not."""

    def __init__(self, o: Options):
        self.o = o
        self.focal = 0.0
        self.model = ""
        self.serial = ""
        self.firmware = ""
        self.pipeline = ""
        self.intrinsics: tuple[float, ...] = ()     # fx fy cx cy k1 k2 k3 p1 p2, the sensor's own
        self.frames = {"depth": 0, "video": 0}
        self.restarts = 0
        self.led = ""                  # the last setting sent (it cannot be read)
        self.auto = True               # the colour camera's exposure is automatic (its default)
        self.compensation = 0.0
        self.exposure: float | None = None      # ms, as last sent (the camera's read-back of it is not)
        self.gain: float | None = None
        self._lib: C.CDLL | None = None
        self._dev = C.c_void_p()
        self._idx: PinholeMap | None = None
        self._depth = np.zeros(W * H, np.float32)
        self._ir = np.zeros(W * H, np.float32)
        self._color = np.zeros(W * H * 4, np.uint8)
        self._rgb: np.ndarray | None = None
        self.ir_wanted = False         # read the infrared with every depth, shown or not (the people's)
        self.ir: np.ndarray | None = None       # …the last read's, H×W grey, the depth's own frame

    @property
    def lib(self) -> C.CDLL:
        if self._lib is None:
            raise Fault("the Kinect v2 is closed")
        return self._lib

    def _said(self) -> str:
        return _text(self.lib.hs_f2_said)

    def open(self) -> None:
        self._lib = _load()
        self._open()

    def _open(self) -> None:
        lib, o = self.lib, self.o
        with CONTEXT:
            dev = lib.hs_f2_open(o.serial.encode(), o.index, o.pipeline.encode(),
                                 1, o.near, o.far,
                                 1 if o.filters else 0, 1 if o.filters else 0)
        if not dev:
            said = self._said()
            if "LIBUSB_ERROR_ACCESS" in said or "LIBUSB_ERROR_BUSY" in said:
                raise Fault("another app holds the Kinect v2")
            raise Fault(said or "no Kinect v2 found (its adapter's power and a USB 3 port)")
        self._dev = C.c_void_p(dev)
        sn, fw, pl = (C.create_string_buffer(64) for _ in range(3))
        lib.hs_f2_info(self._dev, sn, 64, fw, 64, pl, 64)
        self.serial, self.firmware, self.pipeline = (b.value.decode("utf-8", "replace") for b in (sn, fw, pl))
        self.model = f"Kinect v2 {self.serial} · firmware {self.firmware} · {self.pipeline}"
        par = (C.c_float * 9)()
        if lib.hs_f2_ir_params(self._dev, par) < 0 or not par[0] > 0:
            raise Fault("the Kinect v2 gave no calibration")
        self.intrinsics = tuple(float(x) for x in par)
        fx, fy, cx, cy = self.intrinsics[:4]
        self.focal = fx
        self._idx = pinhole_map(fx, fy, cx, cy)
        self._rgb = None
        self._read_gain()

    def _close_device(self) -> None:
        dev, self._dev = self._dev, C.c_void_p()
        if dev and self._lib is not None:
            with CONTEXT:
                self._lib.hs_f2_close(dev)

    def _read_gain(self) -> None:
        """The colour camera's analog gain as it reads it back. Its integration
        time is not read back: libfreenect2's reading is not the time sent
        (10 ms reads 23, automatic reads more than a frame), so the time shown
        is the one sent."""
        g = self.lib.hs_f2_color_gain(self._dev)
        self.gain = float(g) if g >= 0 else None

    def read(self) -> tuple[np.ndarray, np.ndarray | None] | None:
        """The next depth picture (H×W uint16 mm, centred) and the newest video
        one (H×W×3 colour or H×W infrared; None until there is one), or None
        with no new depth within `PUMP_MS`."""
        lib = self.lib
        if not self._dev:
            raise Fault("the Kinect v2 is closed")
        video = self.o.video
        take_ir = video == "ir" or self.ir_wanted
        fresh, seq, stamp = C.c_int(), C.c_uint32(), C.c_uint32()
        f32, u8 = C.POINTER(C.c_float), C.POINTER(C.c_uint8)
        r = lib.hs_f2_wait(self._dev, PUMP_MS, self._depth.ctypes.data_as(f32),
                           self._ir.ctypes.data_as(f32) if take_ir else None,
                           self._color.ctypes.data_as(u8) if video == "color" else None,
                           None, C.byref(fresh), C.byref(seq), C.byref(stamp))
        if r < 0:
            raise Fault("the Kinect v2 went away")
        if r == 0:
            return None
        idx = self._idx
        assert idx is not None
        depth = depth_mm(resample(self._depth.reshape(H, W), idx))
        self.frames["depth"] += 1
        ir = ir_grey(resample(self._ir.reshape(H, W), idx)) if take_ir else None
        self.ir = ir if self.ir_wanted else None
        if video == "ir":
            self._rgb = ir
            self.frames["video"] += 1
        elif video == "color" and fresh.value:
            bgrx = resample(self._color.reshape(H, W, 4), idx)
            self._rgb = np.ascontiguousarray(bgrx[..., 2::-1])
            self.frames["video"] += 1
        return depth, self._rgb

    def can(self) -> dict[str, str]:
        """Each control's reason it cannot be used now, "" where it can."""
        colour = "" if self.o.video == "color" else "needs the colour stream"
        manual = "auto exposure is on" if self.auto else ""
        return {"video": "", "restart": "", "reconnect": "", "led": "",
                "auto_exposure": colour, "compensation": colour or ("" if self.auto else "auto exposure is off"),
                "exposure": colour or manual, "gain": colour or manual}

    def info(self) -> dict:
        """What the telemetry reads of the sensor."""
        us = None if self.auto or self.exposure is None else round(self.exposure * 1000)
        return {"model": self.model, "motor_why": "", "led": self.led,
                "exposure": us, "gain": self.gain,
                "flags": {"auto_exposure": self.auto}, "video": self.o.video,
                "log": _text(self._lib.hs_f2_said) if self._lib is not None else "",
                "frames": dict(self.frames), "restarts": self.restarts, "can": self.can()}

    def poll(self, _now: float) -> None:
        """Nothing to read between frames: the Kinect v2 has no motor."""

    # -- requests ------------------------------------------------------------

    def apply(self, kind: str, value) -> str:
        """One request, on the device's thread: "" when it was sent, else
        why not. A fault (the sensor would not open again, a reconnect asked)
        is raised, as a stream's own would be."""
        why = self.can().get(kind)
        if why:
            return f"{kind}: {why}"
        fn = getattr(self, f"_do_{kind}", None)
        if fn is None:
            return f"{kind}: not a Kinect v2 request"
        return fn(value) or ""

    def _sent(self, r: int, what: str) -> str:
        said = self._said()
        return "" if r >= 0 else f"{what}: hs_freenect2 said {r}{f' ({said})' if said else ''}"

    def _exposure_now(self) -> str:
        lib = self.lib
        if self.auto:
            said = self._sent(lib.hs_f2_color_auto(self._dev, self.compensation), "auto exposure")
        else:
            ms = self.exposure if self.exposure is not None else EXPOSURE_MAX / 2
            # automatic exposure's gain reads back above manual's range in a dim room
            g = min(GAIN_MAX, max(GAIN_MIN, self.gain if self.gain is not None else GAIN_MIN))
            said = self._sent(lib.hs_f2_color_manual(self._dev, ms, g), "exposure")
        if not said:
            self._read_gain()
        return said

    def _do_auto_exposure(self, on: bool) -> str:
        was, self.auto = self.auto, bool(on)
        said = self._exposure_now()
        if said:
            self.auto = was
        return said

    def _do_compensation(self, ev: float) -> str:
        self.compensation = max(-COMPENSATION, min(COMPENSATION, float(ev)))
        return self._exposure_now()

    def _do_exposure(self, ms: float) -> str:
        self.exposure = float(ms)
        return self._exposure_now()

    def _do_gain(self, g: float) -> str:
        self.gain = float(g)
        return self._exposure_now()

    def _do_led(self, code: int) -> str:
        name = next(n for n, c in LEDS if c == code)
        start = 0 if name == "off" else LED_MAX
        said = self._sent(self.lib.hs_f2_led(self._dev, 0, 1 if name == "blink" else 0, start, 0,
                                             BLINK_MS), "led")
        if not said:
            self.led = name
        return said

    def _do_video(self, mode: str) -> str:
        """Colour, infrared or none: which picture is shown. Both streams are
        already running, so nothing is opened or closed."""
        if mode == self.o.video:
            return ""
        self.o = replace(self.o, colors=mode == "color", infrared=mode == "ir")
        self._rgb = None
        return ""

    def _do_restart(self, _value) -> str:
        """The sensor's streams stopped and started again: closed and opened."""
        self._reopen()
        self.restarts += 1
        return ""

    def _do_reconnect(self, _value) -> str:
        raise Fault("reconnecting, as asked")

    def _reopen(self) -> None:
        self._close_device()
        time.sleep(0.1)
        self._open()

    def close(self) -> None:
        self._close_device()


# ---------------------------------------------------------------- the device

class Kinect2Device(KinectDevice):
    """A Kinect v2 (see the module docstring): the thread, the pictures, the
    crop, the body tracker and the telemetry are `KinectDevice`'s, with this
    model's sensor, spec and media kind. `sensor` makes the thing with
    `open`, `read`, `close` and `focal`; a test passes its own."""

    # DEBT: kinect2-body-fit-tuned-on-the-360
    kind = "kinect2"
    kind_words = "Kinect v2"
    join_s = JOIN_S
    media = "kinect2"
    size = (W, H)
    focal_guess = FOCAL
    sink_channels = ()
    options_type = Options
    more_pictures = ("people",)
    schemes = feeds = ("people",)
    repeatable = True

    def __init__(self, role: str, entry: dict | None = None, ctx=None, *, io=None, sensor=Sensor):
        self.people_tracker: peopletrack.PeopleTracker | None = None
        self._given_shown: tuple | None = None
        self._lanes: JointLanes | None = None
        self._heard = False
        super().__init__(role, entry, ctx, io=io, sensor=sensor)

    def _made(self, n: int, s, o, depth: np.ndarray, rgb: np.ndarray | None) -> None:
        super()._made(n, s, o, depth, rgb)
        self._show_given(o)

    def _show_given(self, o) -> None:
        """While ``/people`` is held: the people asked for, and each picture
        the pose model was given put once, mirrored as the cloud."""
        pic = self._pictures.get(f"{self.media}:{self.role}/people")
        pt = self.people_tracker
        if pic is None or pt is None or not pic.held:
            return
        pt.want()
        given = pt.given
        if given is not None and given is not self._given_shown:
            self._given_shown = given
            pic.put(_rgba(given[0], o))

    def _new_trackers(self) -> None:
        """The body fit's tracker and the people tracker, made again before
        the thread starts (each keeps its settings)."""
        super()._new_trackers()
        self.people_tracker = peopletrack.new_tracker(self.people_tracker, f"{self.kind}-{self.role}")

    def _close_trackers(self) -> None:
        super()._close_trackers()
        if self.people_tracker is not None:
            self.people_tracker.close()

    def _lane_set(self) -> JointLanes | None:
        """The joint lanes this run's options say (`Options.lanes`), None while
        they are off; made again when the middle or the reach moves."""
        o = cast(Options, self._o)
        if not o.lanes:
            self._lanes = None
            return None
        mid = (o.lanes_x, o.lanes_y)
        if self._lanes is None or (self._lanes.centre, self._lanes.reach) != (mid, o.lanes_reach):
            self._lanes = JointLanes(mid, o.lanes_reach)
        return self._lanes

    @property
    def sources(self) -> tuple[devices.Port, ...]:
        lanes = self._lane_set()
        return super().sources + (lanes.ports(self.feeds[0]) if lanes is not None else ())

    def poll(self, dt: float, now: float) -> None:
        """The cloud (`KinectDevice.poll`), and, with lanes on, the first
        person's joints read into them; asking for the people keeps the pose
        model running."""
        super().poll(dt, now)
        lanes, pt = self._lane_set(), self.people_tracker
        if lanes is None or pt is None:
            return
        pt.want()
        self._heard = lanes.read(first_person(pt.people)) or self._heard

    def feed(self, sources) -> None:
        """The lanes' names, labels and rests published once per open, then
        the vector (None until a joint has been seen)."""
        lanes, scheme = self._lane_set(), self.feeds[0]
        self._sources = sources                 # told on close that the lanes are gone
        if lanes is None:
            self._withdraw(scheme)
            return
        names = self.__dict__.setdefault("_lane_names", {})
        if names.get("names") != lanes.index:
            names.clear()
            names["names"] = dict(lanes.index)
        if sources.names.get(scheme) is not names["names"]:
            sources.labels[scheme] = list(lanes.names)
            sources.rests[scheme] = [0.5] * len(lanes.names)
            sources.names[scheme] = names["names"]
        sources.feed(scheme, None if np.all(np.isnan(lanes.values)) else lanes.values.copy())

    def _withdraw(self, scheme: str) -> None:
        sources = self.__dict__.pop("_sources", None)
        if sources is not None:
            for d in (sources.feeds, sources.labels, sources.rests, sources.names):
                d.pop(scheme, None)

    def close(self) -> None:
        if self.feeds:
            self._withdraw(self.feeds[0])
        super().close()

    @property
    def people(self) -> tuple[Person, ...]:
        """Everyone found in this Kinect's infrared picture (`peopletrack`), by id."""
        return () if self.people_tracker is None else self.people_tracker.people

    def _find_people(self, s, rgb: np.ndarray | None, depth: np.ndarray, t: float, n: int,
                     view: skeleton.View, o) -> None:
        """Offer the people tracker this frame's infrared with its depth while
        it is asked for, or say why there is no picture yet."""
        pt = self.people_tracker
        want = pt is not None and pt.wanted
        pic, why = self.people_picture(s, rgb, want)
        if pt is None or not want:
            return
        if pic is None:
            pt.unoffered(why)
            return
        depth.flags.writeable = False
        pt.offer(pic, depth, t, n, look=view, near=o.near, far=o.far)

    def people_picture(self, s, rgb: np.ndarray | None, want: bool) -> tuple[np.ndarray | None, str]:
        """The infrared picture the people are found on, whatever video is
        shown: the sensor reads it with the depth, in the depth's own frame,
        only while the people are asked for (`Sensor.ir_wanted`)."""
        if hasattr(s, "ir_wanted"):
            s.ir_wanted = want
        if not want:
            return None, ""
        ir = getattr(s, "ir", None)
        return (ir, "") if ir is not None else (None, PEOPLE_IR_STARTING)

    @staticmethod
    def check_request(kind: str, value) -> tuple[object, str]:
        """A request's value made right, or why it is refused (`kinect2spec.check`)."""
        return check(kind, value)

    @staticmethod
    def check_place(o, changes: dict):
        """`o` placed by `changes`, or why not (`kinect2spec.placed`)."""
        return placed(o, changes)
