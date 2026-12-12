"""The Xbox 360 Kinect's numbers and the requests it takes: the depth
picture's size and focal length, the radar's range and columns, the bounds of
the tilt, the infrared brightness and the exposure, the LED's colours, the
camera's flags, the video streams, the placement's settings, and `check`, a
request's value made right or why it is refused.

A leaf of the standard library: what the device (`kinect`) runs by and what
its pane (`ui_kinect`) draws by."""

from __future__ import annotations

import math

W, H = 640, 480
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
