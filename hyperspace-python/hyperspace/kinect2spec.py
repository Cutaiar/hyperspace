"""The Xbox One Kinect's (Kinect v2's) numbers and the requests it takes:
the depth picture's size and a focal length to start from, the working
range, the colour camera's exposure and gain, the LED, the video streams,
the packet pipelines, the placement's settings; an entry's settings checked
(`Options`) and a placement changed (`placed`); and `check`, a request's
value made right or why it is refused.

A leaf of the standard library: what the device (`kinect2`) runs by and
what its pane (`ui_kinect2`) draws by."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace

W, H = 512, 424      # the depth and infrared pictures, pixels (the colour one is registered onto them)
FOCAL = 366.8        # the depth camera's focal length, pixels, until the sensor says (its factory intrinsics)
SPEC_RANGE = (0.5, 4.5)      # metres: Microsoft's working range for the Kinect v2
FLIPPED = True       # libfreenect2's pictures are mirror images: the device turns them round
IR_WHITE = 8600.0    # the infrared reading drawn white (0..65535): a lit room's 99th percentile
EXPOSURE_MIN, EXPOSURE_MAX = 0.1, 66.0       # ms: the colour camera's integration time, manual
GAIN_MIN, GAIN_MAX = 1.0, 4.0                # its analog gain, manual
PEOPLE_MAX = 12                              # the most people the tracker may be set to keep
CUT_FAR_MAX = 8.0                            # metres: the farthest the people's picture is cut at
COMPENSATION = 2.0                           # ± EV: its automatic exposure's compensation
LED_MAX = 1000
LEDS = (("off", 0), ("on", 1), ("blink", 2))
VIDEO = ("off", "color", "ir")
PIPELINES = ("auto", "cpu", "opencl", "opencl-kde")
PLACEMENT = ("near", "far", "centre", "step", "mirror")     # what `place` changes


@dataclass(frozen=True)
class Options:
    """An entry's settings, checked. `serial` picks the sensor by its serial
    number ("": the one at `index`); `pipeline` is libfreenect2's depth
    decoder ("auto": the first that opens of OpenCL and the CPU; the build
    has no OpenGL pipeline, which on macOS opens only on the main thread);
    `filters` turns on its bilateral and edge-aware filters, which drop most
    of the flying pixels at a body's edge."""

    index: int = 0
    serial: str = ""
    near: float = 0.5
    far: float = 4.5
    centre: float = 2.0
    step: int = 2
    mirror: bool = True
    colors: bool = False
    pipeline: str = "auto"
    filters: bool = True
    lanes: bool = False         # publish the first person's joints as route lanes (`jointfeed`); asks for the people
    lanes_x: float = 0.0        # metres, the cloud's x that reads 0.5 on a lane
    lanes_y: float = 0.0        # metres, the cloud's y that reads 0.5 on a lane
    lanes_reach: float = 1.0    # metres from the middle to either end of a lane
    infrared: bool = False      # not the entry's: this run's video choice (`colors` and this exclude each other)
    at: str = ""                # the other computer it is on, by name

    @property
    def video(self) -> str:
        """The one video picture published: colour and infrared exclude each other."""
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

        def word(key: str, default: str, allowed: tuple[str, ...] | None = None) -> str:
            v = entry.get(key, default)
            if not isinstance(v, str) or (allowed is not None and v not in allowed):
                want = f"one of {', '.join(allowed)}" if allowed else "a string"
                raise ValueError(f"{key} = {v!r} is not {want}")
            return v

        o = cls(whole("index", 0, 0, 15), word("serial", ""), number("near", 0.5),
                number("far", 4.5), number("centre", 2.0), whole("step", 2, 1, 16),
                flag("mirror", True), flag("colors", False),
                word("pipeline", "auto", PIPELINES), flag("filters", True),
                lanes=flag("lanes", False), lanes_x=number("lanes_x", 0.0),
                lanes_y=number("lanes_y", 0.0), lanes_reach=number("lanes_reach", 1.0),
                at=word("at", ""))
        if o.lanes_reach <= 0.0:
            raise ValueError(f"lanes_reach = {o.lanes_reach:g} is not a positive number of metres")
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
    ``(None, why)``. An exposure, a gain, a compensation and an LED level are
    clamped (a drag lands on the edge); anything else not understood is
    refused by name."""
    def num(v) -> float | None:
        ok = isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)
        return float(v) if ok else None

    bounds = {"exposure": (EXPOSURE_MIN, EXPOSURE_MAX), "gain": (GAIN_MIN, GAIN_MAX),
              "compensation": (-COMPENSATION, COMPENSATION)}
    if kind in bounds:
        v = num(value)
        lo, hi = bounds[kind]
        return (None, f"{kind} {value!r} is not a number") if v is None else (max(lo, min(hi, v)), "")
    if kind == "led":
        if value in dict(LEDS).values():
            return value, ""
        return None, f"led {value!r} is not one of {', '.join(f'{n} = {c}' for n, c in LEDS)}"
    if kind == "video":
        return (value, "") if value in VIDEO else (None, f"video {value!r} is not {', '.join(VIDEO)}")
    if kind == "auto_exposure":
        return (value, "") if isinstance(value, bool) else (None, f"{kind} {value!r} is not on or off")
    if kind in ("restart", "reconnect"):
        return None, ""
    return None, f"{kind!r} is not a Kinect v2 request"
