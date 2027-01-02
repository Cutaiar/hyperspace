"""The Xbox 360 Kinect's numbers and the requests it takes: the depth
picture's size and focal length, the radar's range and columns, the bounds of
the tilt, the infrared brightness and the exposure, the LED's colours, the
camera's flags, the video streams, the placement's settings; an entry's
settings checked (`Options`) and a placement changed (`placed`); and `check`,
a request's value made right or why it is refused.

A leaf of the standard library: what the device (`kinect`) runs by and what
its pane (`ui_kinect`) draws by."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

USB_VENDOR, USB_CAMERA = 0x045E, 0x02AE      # the Xbox NUI Camera
# the Xbox One Kinect (Kinect v2, `kinect2`): the retail sensor ("Xbox NUI Sensor") and the
# Kinect for Windows v2, the two libfreenect2 opens; and the adaptor they sit behind, a hub
USB_ONE, USB_ONE_WINDOWS, USB_ONE_ADAPTOR = 0x02C4, 0x02D8, 0x02D9
W, H = 640, 480
IR_H = 488           # the infrared picture's rows, 8 more than the depth's
QUIET_S = 1.0        # no frame of a stream for this long: that stream is started again
FOCAL = 575.0        # the depth camera's focal length, pixels, until the sensor says (Telemetry.focal)
RADAR_RANGE = 5.0        # metres, the radar's far edge
RADAR_COLS = 80          # columns the radar reads: every 8th of the picture's 640
TILT_MAX = 31.0      # libfreenect clamps the target to ±31°
IR_MIN, IR_MAX = 1, 50
EXPOSURE_MIN, EXPOSURE_MAX = 100, 33_333     # µs: this panel's bounds (libfreenect's own sample is 33 333)
# freenect_led_options: 5 is not one
LEDS = (("off", 0), ("green", 1), ("red", 2), ("yellow", 3), ("blink green", 4),
        ("blink red / yellow", 6))
# freenect_flag
FLAGS = {"auto_exposure": 1 << 14, "flicker": 1 << 7, "white_balance": 1 << 1}
VIDEO = ("off", "color", "ir")
PLACEMENT = ("near", "far", "centre", "step", "mirror")     # what `place` changes


class Fault(Exception):
    """A Kinect that will not open or has stopped, in the words of the status line."""


@dataclass(frozen=True)
class Options:
    """An entry's settings, checked."""

    index: int = 0
    near: float = 0.5
    far: float = 4.5
    centre: float = 2.0
    step: int = 2
    mirror: bool = True
    colors: bool = False
    motor: bool = True
    infrared: bool = False      # not the entry's: this run's video choice (`colors` and this exclude each other)
    at: str = ""                # the other computer it is on, by name

    @property
    def video(self) -> str:
        """The one video stream that runs: colour and infrared exclude each other."""
        return "color" if self.colors else "ir" if self.infrared else "off"

    @classmethod
    def of(cls, entry: dict) -> Options:
        def number(key: str, default: float) -> float:
            v = entry.get(key, default)
            if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v):
                raise ValueError(f"{key} = {v!r} is not a number")
            return float(v)

        def whole(key: str, default: int, lo: int, hi: int) -> int:
            v = entry.get(key, default)
            if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
                raise ValueError(f"{key} = {v!r} is not a whole number from {lo} to {hi}")
            return v

        def flag(key: str, default: bool) -> bool:
            v = entry.get(key, default)
            if not isinstance(v, bool):
                raise ValueError(f"{key} = {v!r} is not true or false")  # noqa: TRY004
            return v

        at = entry.get("at", "")
        if not isinstance(at, str):
            raise ValueError(f"at = {at!r} is not a string")  # noqa: TRY004
        o = cls(whole("index", 0, 0, 15), number("near", 0.5), number("far", 4.5),
                number("centre", 2.0), whole("step", 2, 1, 16),
                flag("mirror", True), flag("colors", False), flag("motor", True),
                at=at)
        if not 0.0 <= o.near < o.far:
            raise ValueError(f"near = {o.near:g} and far = {o.far:g}: 0 <= near < far")
        return o


def placed(o: Options, changes: dict) -> tuple[Options | None, str]:
    """`o` with `changes` to its `near`, `far`, `centre`, `step` or `mirror`,
    checked as an entry's are: ``(options, "")``, or ``(None, why)``."""
    bad = set(changes) - set(PLACEMENT)
    if bad:
        return None, f"{', '.join(sorted(bad))}: not a placement setting"
    try:
        now = {k: v for k, v in asdict(o).items() if k in PLACEMENT}
        got = Options.of({**now, **changes})
    except ValueError as e:
        return None, str(e)
    return replace(o, near=got.near, far=got.far, centre=got.centre, step=got.step,
                   mirror=got.mirror), ""


def check(kind: str, value) -> tuple[object, str]:
    """A request's value made right, or why it is refused: ``(value, "")`` or
    ``(None, why)``. A tilt, an infrared brightness and an exposure are
    clamped (a drag lands on the edge); anything else not understood is
    refused by name."""
    def num(v) -> float | None:
        ok = isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)
        return float(v) if ok else None

    if kind == "tilt":
        v = num(value)
        return (None, f"tilt {value!r} is not a number") if v is None else (
            max(-TILT_MAX, min(TILT_MAX, v)), "")
    if kind == "led":
        if value in dict(LEDS).values():
            return value, ""
        return None, f"led {value!r} is not one of {', '.join(f'{n} = {c}' for n, c in LEDS)}"
    if kind in ("ir", "exposure"):
        v = num(value)
        lo, hi = (IR_MIN, IR_MAX) if kind == "ir" else (EXPOSURE_MIN, EXPOSURE_MAX)
        return (None, f"{kind} {value!r} is not a number") if v is None else (
            int(max(lo, min(hi, round(v)))), "")
    if kind == "video":
        return (value, "") if value in VIDEO else (None, f"video {value!r} is not {', '.join(VIDEO)}")
    if kind in FLAGS:
        return (value, "") if isinstance(value, bool) else (None, f"{kind} {value!r} is not on or off")
    if kind in ("restart", "reconnect"):
        return None, ""
    return None, f"{kind!r} is not a Kinect request"
