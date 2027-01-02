"""The Xbox 360 Kinect through libfreenect: the library, the sensor's streams, its motor, LED and
camera settings (`Sensor`). Used only by the program that holds the Kinects (`kinectsource`),
on the one thread each sensor has; every libfreenect call is made there.

The sensor does the hard part: it projects an infrared dot pattern and matches it on board, and
sends one 11-bit disparity a pixel. libfreenect turns that into millimetres by a lookup table
made from the sensor's own factory calibration.

The camera and the motor are opened (the tilt, the LED and the accelerometer are the motor part);
a motor that will not open is said and costs the camera nothing. The audio is never claimed.
Nothing moves by itself: the motor is read on open and a few times a second, never driven.

A stream that starts may say nothing at all, with no error: with both on, the colour (or the
depth, if it starts second) came up in about 4 of 10 tries on a 1414 under macOS 26, in
libfreenect's own example too. Stopping and starting the silent stream brings it up, so `Sensor`
does that every `QUIET_S` until it speaks.

libfreenect is not a Python package (``brew install libfreenect``); it is loaded as a sensor
opens."""

from __future__ import annotations

import ctypes as C
import ctypes.util
import math
import os
import sys
import time
from dataclasses import replace

import numpy as np

from .kinectspec import (
    EXPOSURE_MAX,
    EXPOSURE_MIN,
    FLAGS,
    IR_H,
    IR_MAX,
    IR_MIN,
    LEDS,
    QUIET_S,
    TILT_MAX,
    USB_CAMERA,
    USB_VENDOR,
    Fault,
    H,
    Options,
    W,
)

PUMP_US = 50_000     # one wait for USB events: how soon a close is seen
LIBS = ("/opt/homebrew/lib/libfreenect.dylib", "/usr/local/lib/libfreenect.dylib")
_RES_MEDIUM, _VIDEO_RGB, _VIDEO_IR_8BIT, _DEPTH_REGISTERED, _DEPTH_MM = 1, 0, 2, 4, 5
_MOTOR, _CAMERA, _LOG_ERROR = 0x01, 0x02, 1
TILT_POLL_S = 0.3    # the motor's state is read this often at most (a blocking control transfer)
BCD_1414 = 267                               # its bcdDevice on a model 1414
TILT_STATUS = {0: "stopped", 1: "limit", 4: "moving"}


def model_name(bcd: int | None) -> str:
    """The sensor's model from its USB camera's bcdDevice (267 is the 1414)."""
    if bcd is None:
        return "unknown"
    return "1414" if bcd == BCD_1414 else f"not a 1414 (bcdDevice {bcd})"


# ---------------------------------------------------------------- libfreenect

class _Mode(C.Structure):
    _fields_ = [("reserved", C.c_uint32), ("resolution", C.c_int), ("format", C.c_int32),
                ("bytes", C.c_int32), ("width", C.c_int16), ("height", C.c_int16),
                ("data_bits", C.c_int8), ("padding_bits", C.c_int8),
                ("framerate", C.c_int8), ("is_valid", C.c_int8)]


class _Timeval(C.Structure):
    _fields_ = [("tv_sec", C.c_long),
                ("tv_usec", C.c_int32 if sys.platform == "darwin" else C.c_long)]


class _UsbDescriptor(C.Structure):      # libusb_device_descriptor
    _fields_ = [("bLength", C.c_uint8), ("bDescriptorType", C.c_uint8), ("bcdUSB", C.c_uint16),
                ("bDeviceClass", C.c_uint8), ("bDeviceSubClass", C.c_uint8),
                ("bDeviceProtocol", C.c_uint8), ("bMaxPacketSize0", C.c_uint8),
                ("idVendor", C.c_uint16), ("idProduct", C.c_uint16), ("bcdDevice", C.c_uint16),
                ("iManufacturer", C.c_uint8), ("iProduct", C.c_uint8),
                ("iSerialNumber", C.c_uint8), ("bNumConfigurations", C.c_uint8)]


_FRAME_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_void_p, C.c_uint32)
_LOG_CB = C.CFUNCTYPE(None, C.c_void_p, C.c_int, C.c_char_p)


def usb_cameras() -> list[int]:
    """The bcdDevice of every Xbox NUI Camera on the bus, in libusb's order
    (the one libfreenect counts its devices in); [] where libusb cannot be
    had. Reads descriptors only: nothing is opened."""
    names = [p for p in ("/opt/homebrew/lib/libusb-1.0.dylib", "/usr/local/lib/libusb-1.0.dylib")
             if os.path.exists(p)]
    if found := ctypes.util.find_library("usb-1.0"):
        names.append(found)
    for n in names:
        try:
            u = C.CDLL(n)
        except OSError:
            continue
        break
    else:
        return []
    p = C.c_void_p
    u.libusb_init.argtypes, u.libusb_init.restype = [C.POINTER(p)], C.c_int
    u.libusb_exit.argtypes, u.libusb_exit.restype = [p], None
    u.libusb_get_device_list.argtypes = [p, C.POINTER(C.POINTER(p))]
    u.libusb_get_device_list.restype = C.c_ssize_t
    u.libusb_free_device_list.argtypes, u.libusb_free_device_list.restype = [C.POINTER(p), C.c_int], None
    u.libusb_get_device_descriptor.argtypes = [p, C.POINTER(_UsbDescriptor)]
    u.libusb_get_device_descriptor.restype = C.c_int
    ctx, out = p(), []
    if u.libusb_init(C.byref(ctx)) < 0:
        return []
    try:
        lst = C.POINTER(p)()
        n = u.libusb_get_device_list(ctx, C.byref(lst))
        for i in range(max(n, 0)):
            d = _UsbDescriptor()
            if (u.libusb_get_device_descriptor(lst[i], C.byref(d)) == 0
                    and d.idVendor == USB_VENDOR and d.idProduct == USB_CAMERA):
                out.append(int(d.bcdDevice))
        if n >= 0:
            u.libusb_free_device_list(lst, 1)
    finally:
        u.libusb_exit(ctx)
    return out


def _load() -> C.CDLL:
    names = [p for p in LIBS if os.path.exists(p)]
    found = ctypes.util.find_library("freenect")
    if found:
        names.append(found)
    for n in names:
        try:
            lib = C.CDLL(n)
        except OSError:
            continue
        break
    else:
        raise Fault("libfreenect not installed (brew install libfreenect)")
    p, i, dbl = C.c_void_p, C.c_int, C.POINTER(C.c_double)
    for name, res, args in (
            ("init", i, [C.POINTER(p), p]), ("shutdown", i, [p]),
            ("num_devices", i, [p]), ("select_subdevices", None, [p, i]),
            ("set_log_level", None, [p, i]), ("set_log_callback", None, [p, _LOG_CB]),
            ("open_device", i, [p, C.POINTER(p), i]), ("close_device", i, [p]),
            ("find_depth_mode", _Mode, [i, i]), ("find_video_mode", _Mode, [i, i]),
            ("set_depth_mode", i, [p, _Mode]), ("set_video_mode", i, [p, _Mode]),
            ("set_depth_callback", None, [p, _FRAME_CB]),
            ("set_video_callback", None, [p, _FRAME_CB]),
            ("start_depth", i, [p]), ("start_video", i, [p]),
            ("stop_depth", i, [p]), ("stop_video", i, [p]),
            ("process_events_timeout", i, [p, C.POINTER(_Timeval)]),
            ("camera_to_world", None, [p, i, i, i, dbl, dbl])):
        fn = getattr(lib, f"freenect_{name}")
        fn.restype, fn.argtypes = res, args
    # what the controls use: one a build lacks disables its control, it does not stop the camera
    for name, res, args in (
            ("enabled_subdevices", i, [p]), ("set_tilt_degs", i, [p, C.c_double]),
            ("update_tilt_state", i, [p]), ("get_tilt_state", p, [p]),
            ("get_tilt_degs", C.c_double, [p]), ("get_tilt_status", i, [p]),
            ("get_mks_accel", None, [p, dbl, dbl, dbl]), ("set_led", i, [p, i]),
            ("set_flag", i, [p, i, i]), ("get_exposure", i, [p, C.POINTER(C.c_int)]),
            ("set_exposure", i, [p, i]), ("get_ir_brightness", i, [p]),
            ("set_ir_brightness", i, [p, C.c_uint16])):
        fn = getattr(lib, f"freenect_{name}", None)
        if fn is not None:
            fn.restype, fn.argtypes = res, args
    return lib


_MOTOR_CALLS = ("update_tilt_state", "get_tilt_state", "get_tilt_degs", "get_tilt_status",
                "get_mks_accel", "set_tilt_degs", "set_led")


class Sensor:
    """One Kinect through libfreenect, used only on its device's thread: the
    streams, the motor, the LED and the camera's settings. `apply` serves a
    request; `poll` reads the motor; `info` is what the telemetry is made of."""

    def __init__(self, o: Options):
        self.o = o
        self.focal = 0.0
        self.model = ""
        self.bcd: int | None = None    # the USB camera's bcdDevice, None where libusb gave none
        self.motor_why = ""            # "": the motor is open and answering
        self.frames = {"depth": 0, "video": 0}
        self.restarts = 0
        self.led = ""                  # the last colour sent (it cannot be read)
        self.target: float | None = None
        self.ir: int | None = None
        self.exposure: int | None = None
        self.flags: dict[str, bool] = {}      # what was last sent: libfreenect reads none back
        self.tilt: tuple[float, str, tuple[float, float, float]] | None = None
        self._lib: C.CDLL | None = None
        self._ctx = C.c_void_p()
        self._dev = C.c_void_p()
        self._depth: np.ndarray | None = None
        self._rgb: np.ndarray | None = None
        self._said = ""
        self._heard: dict[str, float] = {}     # stream → its last frame's time
        self._next_tilt = 0.0
        self._tilt_fails = 0

    def open(self) -> None:
        self._lib = lib = _load()
        cams = usb_cameras()
        self.bcd = cams[self.o.index] if self.o.index < len(cams) else None
        self.model = model_name(self.bcd)
        if lib.freenect_init(C.byref(self._ctx), None) < 0:
            raise Fault("libfreenect would not start")
        # held by self: libfreenect keeps the pointers
        self._on_log = _LOG_CB(self._log)
        self._on_depth = _FRAME_CB(self._got_depth)
        self._on_video = _FRAME_CB(self._got_video)
        lib.freenect_set_log_level(self._ctx, _LOG_ERROR)
        lib.freenect_set_log_callback(self._ctx, self._on_log)
        self._open_device()
        self._configure()
        self._start()
        x, y = C.c_double(), C.c_double()
        lib.freenect_camera_to_world(self._dev, W // 2 + 1, H // 2, 1_000_000,
                                     C.byref(x), C.byref(y))
        if not (math.isfinite(x.value) and x.value > 0):
            raise Fault("the Kinect gave no calibration")
        self.focal = 1_000_000 / x.value
        self._read_settings()
        self.poll(time.monotonic())

    def _open_device(self) -> None:
        """The camera, with the motor beside it where it will open: a motor
        that will not is said and the camera opens without it. The audio is
        never claimed."""
        lib = self.lib
        # libfreenect 0.7.5 (usb_libusb10.c): on a camera whose bcdDevice is not 267 it drops the motor
        # part and CLAIMS THE AUDIO interface to move the motor through it. The audio is never opened,
        # so the motor is asked for only of a sensor known to be a 1414.
        motor = self.o.motor and self.bcd == BCD_1414
        tries = (_CAMERA | _MOTOR, _CAMERA) if motor else (_CAMERA,)
        if not self.o.motor:
            self.motor_why = "the entry has motor = false"
        elif self.bcd is None:
            self.motor_why = "the sensor's model could not be read (libusb), so its motor is left closed"
        elif self.bcd != BCD_1414:
            self.motor_why = ("this model moves its motor through its audio interface, "
                              "which is never opened")
        for sub in tries:
            lib.freenect_select_subdevices(self._ctx, sub)
            if lib.freenect_num_devices(self._ctx) <= self.o.index:
                raise Fault("no Kinect found (its 12 V adapter and USB)")
            self._said = ""
            if lib.freenect_open_device(self._ctx, C.byref(self._dev), self.o.index) >= 0:
                break
            self._dev = C.c_void_p()
            if sub == _CAMERA:
                if "ERROR_ACCESS" in self._said or "ERROR_BUSY" in self._said:
                    raise Fault("another app holds the Kinect (Logitech G Hub does)")
                raise Fault(self._said or "the Kinect would not open")
            self.motor_why = (f"the motor would not open ({self._said or 'no reason given'}); "
                              "the camera runs without it")
        if sub & _MOTOR:
            opened = self._fn("enabled_subdevices")
            if opened is not None and not opened(self._ctx) & _MOTOR:
                self.motor_why = "libfreenect leaves this model's motor closed"
            elif any(self._fn(n) is None for n in _MOTOR_CALLS):
                self.motor_why = "this libfreenect has no motor calls"

    @property
    def lib(self) -> C.CDLL:
        """The loaded libfreenect; a Fault where there is none (closed)."""
        if self._lib is None:
            raise Fault("the Kinect is closed")
        return self._lib

    def _fn(self, name: str):
        return getattr(self._lib, f"freenect_{name}", None)

    def _configure(self) -> None:
        """The depth and video modes of `o`, set while the streams are stopped."""
        lib, v = self.lib, self.o.video
        fmt = _DEPTH_REGISTERED if self.o.colors else _DEPTH_MM
        mode = lib.freenect_find_depth_mode(_RES_MEDIUM, fmt)
        self._ok(lib.freenect_set_depth_mode(self._dev, mode), "depth mode")
        lib.freenect_set_depth_callback(self._dev, self._on_depth)
        if v != "off":
            vmode = lib.freenect_find_video_mode(
                _RES_MEDIUM, _VIDEO_RGB if v == "color" else _VIDEO_IR_8BIT)
            self._ok(lib.freenect_set_video_mode(self._dev, vmode), f"{v} mode")
            lib.freenect_set_video_callback(self._dev, self._on_video)

    def _start(self) -> None:
        lib = self.lib
        self._ok(lib.freenect_start_depth(self._dev), "depth start")
        if self.o.video != "off":
            self._ok(lib.freenect_start_video(self._dev), "video start")
        self._heard = dict.fromkeys(("depth", "video") if self.o.video != "off" else ("depth",),
                                    time.monotonic())

    def _stop(self) -> None:
        lib = self.lib
        if self.o.video != "off":
            lib.freenect_stop_video(self._dev)
        lib.freenect_stop_depth(self._dev)

    def _read_settings(self) -> None:
        """What the camera can say of itself, once: nothing is sent."""
        get = self._fn("get_ir_brightness")
        if get is not None:
            v = get(self._dev)
            self.ir = v if v > 0 else None
        self._read_exposure()

    def _read_exposure(self) -> None:
        get = self._fn("get_exposure")
        if get is not None:
            us = C.c_int()
            self.exposure = us.value if get(self._dev, C.byref(us)) >= 0 else None

    def _ok(self, r: int, what: str) -> None:
        if r < 0:
            raise Fault(f"{what}: {self._said or r}")

    def _log(self, _ctx, _level, msg) -> None:
        self._said = (msg or b"").decode("utf-8", "replace").strip()

    # libfreenect reuses its buffer once a callback returns: copied here
    def _got_depth(self, _dev, data, _t) -> None:
        self._depth = np.ctypeslib.as_array(
            C.cast(data, C.POINTER(C.c_uint16)), (H, W)).copy()
        self._heard["depth"] = time.monotonic()
        self.frames["depth"] += 1

    def _got_video(self, _dev, data, _t) -> None:
        shape = (IR_H, W) if self.o.video == "ir" else (H, W, 3)
        self._rgb = np.ctypeslib.as_array(C.cast(data, C.POINTER(C.c_uint8)), shape).copy()
        self._heard["video"] = time.monotonic()
        self.frames["video"] += 1

    def read(self) -> tuple[np.ndarray, np.ndarray | None] | None:
        """The next depth picture and the newest video one (None until
        there is one; H×W×3 colour or H×W infrared), or None with no new
        depth within `PUMP_US`."""
        tv, lib = _Timeval(0, PUMP_US), self._lib
        if lib is None:
            raise Fault("the Kinect is closed")
        if lib.freenect_process_events_timeout(self._ctx, C.byref(tv)) < 0:
            raise Fault("the Kinect went away")
        self._wake()
        d, self._depth = self._depth, None
        return None if d is None else (d, self._rgb)

    def _wake(self) -> None:
        """Start again any stream with no frame for `QUIET_S`; a silent colour
        stream's last picture is let go."""
        now = time.monotonic()
        for name, t in self._heard.items():
            if now - t > QUIET_S:
                if name == "video":
                    self._rgb = None          # no moving point wears a stopped picture
                getattr(self.lib, f"freenect_stop_{name}")(self._dev)
                self._ok(getattr(self.lib, f"freenect_start_{name}")(self._dev),
                         f"{name} start")
                self._heard[name] = now
                self.restarts += 1

    # -- motor ---------------------------------------------------------------

    def poll(self, now: float) -> None:
        """The motor's angle, status and the accelerometer, at most every
        `TILT_POLL_S`: a blocking control transfer, and a read only."""
        if self.motor_why or now < self._next_tilt:
            return
        self._next_tilt = now + TILT_POLL_S
        lib = self.lib
        if lib.freenect_update_tilt_state(self._dev) < 0:
            self._tilt_fails += 1
            if self._tilt_fails >= 3:
                self.motor_why, self.tilt = "the motor stopped answering", None
            return
        self._tilt_fails = 0
        st = lib.freenect_get_tilt_state(self._dev)
        if not st:
            return
        x, y, z = C.c_double(), C.c_double(), C.c_double()
        lib.freenect_get_mks_accel(st, C.byref(x), C.byref(y), C.byref(z))
        self.tilt = (float(lib.freenect_get_tilt_degs(st)),
                     TILT_STATUS.get(int(lib.freenect_get_tilt_status(st)), "?"),
                     (x.value, y.value, z.value))

    def can(self) -> dict[str, str]:
        """Each control's reason it cannot be used now, "" where it can."""
        def lacks(name: str) -> str:
            return "" if self._fn(name) is not None else f"this libfreenect has no freenect_{name}"

        motor = self.motor_why
        colour = "" if self.o.video == "color" else "needs the colour stream"
        auto = self.flags.get("auto_exposure", True)
        return {
            "tilt": motor or lacks("set_tilt_degs"), "led": motor or lacks("set_led"),
            "ir": lacks("set_ir_brightness"), "video": "", "restart": "", "reconnect": "",
            "auto_exposure": colour or lacks("set_flag"),
            "white_balance": colour or lacks("set_flag"),
            "flicker": colour or lacks("set_flag"),
            "exposure": colour or lacks("set_exposure") or ("auto exposure is on" if auto else ""),
        }

    def info(self) -> dict:
        """What the telemetry reads of the sensor."""
        t = self.tilt
        return {"model": self.model, "motor_why": self.motor_why,
                "tilt": None if t is None else t[0], "tilt_status": "" if t is None else t[1],
                "accel": None if t is None else t[2], "led": self.led, "target": self.target,
                "ir": self.ir, "exposure": self.exposure, "flags": dict(self.flags),
                "video": self.o.video, "log": self._said, "frames": dict(self.frames),
                "restarts": self.restarts, "can": self.can()}

    # -- requests ------------------------------------------------------------

    def apply(self, kind: str, value) -> str:
        """One request, on the device's thread: "" when it was sent, else
        why not. A fault (the streams left stopped, a reconnect asked) is
        raised, as a stream's own would be."""
        why = self.can().get(kind)
        if why:
            return f"{kind}: {why}"
        fn = getattr(self, f"_do_{kind if kind not in FLAGS else 'flag'}", None)
        if fn is None:
            return f"{kind}: not a Kinect request"
        return fn(kind, value) or ""

    def _sent(self, r: int, what: str) -> str:
        return "" if r >= 0 else f"{what}: libfreenect said {r}{f' ({self._said})' if self._said else ''}"

    def _do_tilt(self, _kind, deg: float) -> str:
        deg = max(-TILT_MAX, min(TILT_MAX, float(deg)))
        said = self._sent(self.lib.freenect_set_tilt_degs(self._dev, deg), "tilt")
        if not said:
            self.target = deg
            self._next_tilt = 0.0           # the next poll shows it going
        return said

    def _do_led(self, _kind, code: int) -> str:
        said = self._sent(self.lib.freenect_set_led(self._dev, int(code)), "led")
        if not said:
            self.led = next(n for n, c in LEDS if c == code)
        return said

    def _do_ir(self, _kind, level: int) -> str:
        level = int(max(IR_MIN, min(IR_MAX, level)))
        said = self._sent(self.lib.freenect_set_ir_brightness(self._dev, level), "ir")
        if not said:
            got = self._fn("get_ir_brightness")
            v = got(self._dev) if got is not None else -1
            self.ir = v if v > 0 else level
        return said

    def _do_flag(self, kind: str, on: bool) -> str:
        said = self._sent(self.lib.freenect_set_flag(self._dev, FLAGS[kind], 1 if on else 0), kind)
        if not said:
            self.flags[kind] = bool(on)
            self._read_exposure()
        return said

    def _do_exposure(self, _kind, us: int) -> str:
        us = int(max(EXPOSURE_MIN, min(EXPOSURE_MAX, us)))
        said = self._sent(self.lib.freenect_set_exposure(self._dev, us), "exposure")
        if not said:
            self._read_exposure()
            if self.exposure is None:
                self.exposure = us
        return said

    def _do_video(self, _kind, mode: str) -> str:
        """Colour, infrared or none: the streams stopped, their modes set and
        started again (depth is the registered one with colour)."""
        if mode == self.o.video:
            return ""
        self._stop()
        self.o = replace(self.o, colors=mode == "color", infrared=mode == "ir")
        self._rgb = self._depth = None
        self.flags = {}                          # (a stream that began again has its defaults)
        self._configure()
        self._start()
        self.restarts += 1
        return ""

    def _do_restart(self, _kind, _value) -> str:
        """Every stream stopped and started again, as `_wake` does one."""
        lib = self.lib
        for name in self._heard:
            getattr(lib, f"freenect_stop_{name}")(self._dev)
        for name in self._heard:
            self._ok(getattr(lib, f"freenect_start_{name}")(self._dev), f"{name} start")
        now = time.monotonic()
        self._heard = dict.fromkeys(self._heard, now)
        self._rgb = None
        self.restarts += 1
        return ""

    def _do_reconnect(self, _kind, _value) -> str:
        raise Fault("reconnecting, as asked")

    def close(self) -> None:
        lib = self._lib
        if lib is None:
            return
        dev, ctx = self._dev, self._ctx
        self._dev, self._ctx = C.c_void_p(), C.c_void_p()
        if dev:
            if self.o.video != "off":
                lib.freenect_stop_video(dev)
            lib.freenect_stop_depth(dev)
            lib.freenect_close_device(dev)
        if ctx:
            lib.freenect_shutdown(ctx)
