"""A Kinect's side pane: what GRAPH shows when the
Kinect's device node (``device:<role>``, an entry of kind ``kinect``) is
selected. Manual state control and telemetry, and nothing else: nothing here
drives the sensor by itself, and nothing moves it when the pane opens.

**Controls** (each a ``request`` command through the panel's client
(`surface.kinects`), served on the device's own thread; the pane never
touches libfreenect and never waits):

- *tilt*: a target (±31°, libfreenect's clamp), sent when the slider is let
  go, by **go**, or as 0 by **level**: never while it is being dragged. There
  is a tilt motor and no yaw motor.
- *LED*: off, green, red, yellow, blink green, blink red / yellow.
- *infrared*: the IR camera's brightness, 1–50, sent on release.
- *video*: off, colour or infrared (one stream: they exclude each other);
  auto exposure, auto white balance and auto flicker; and, with auto
  exposure off, the exposure time.
- *streams*: **restart** (every stream stopped and started) and **reconnect**
  (the sensor closed and opened again).
- *placement*: the entry's `near`, `far`, `centre`, `step` and `mirror`, for
  this run (the ``place`` command). They are the sensor's place, the entry's
  and no param's or patch's, and they are **not saved**: `devicelist` never
  rewrites a role's entry, and the entry is a file two Macs share. The pane
  says so; to keep a placement, edit the entry.
- *crop*: the loaded patch's crop quads for this Kinect (`cropquads`): the
  `crop` of the patch's first cloud node naming this device
  (`PanelClient.cloud_crop`), set by the graph verb ``crop``, an edit of the
  patch like any GRAPH edit: one undo step, saved with the patch. **add**,
  pick one, turn it **on** or off, **remove** it, and place it by its centre
  (the sensor's own frame: x to the sensor's right, y up, z its depth), its
  width and height and its yaw, pitch and roll; a slider lands when it is let go, and the radar and the
  crop view follow it while it is dragged. With no such cloud node the pane
  says how to add one. The device cuts by the on-air patch's crop
  (`DeviceRegistry.crop`), so an edit on a deck off air shows on the sensor
  when that deck goes on air.

**Body** (a device with a `tracker`, `bodytrack.BodyTracker`): *fit a body*
asks the tracker for the body while the pane is open (a body mask asks too);
the fit's state, confidence, residual, height and cost; the skeleton seen
from the front, mirrored as the cloud; each term's weight (0 is off) beside
its share of the cost after the last settle; the settle's budget; the
person's height (0: measured); **re-seed** (forget the person). The weights
are the tracker's for this run and are not saved.

**People** (a device with a `people_tracker`, `peopletrack.PeopleTracker`):
*find people* asks for everyone in the sensor's picture while the pane is
open (a body mask asks too, when the body is the first person); whether this
Kinect's body (`body_from`, what a body mask reads) is the fitted skeleton or
the first person found; how many were seen and kept, what the pose model runs
on and costs; each person's number, state, confidence, joints and place;
everyone seen from the front; the most kept; **forget** (everyone gets new
numbers). The body's choice and the most kept are this run's and not saved.

A control the device cannot use now is drawn disabled, with the word why
beside it (`Telemetry.can`). **Telemetry**: the model, the status, the
rates, the counts, how much of the picture read, the nearest and median
depth, the tilt, its motor, the accelerometer and libfreenect's last line.
The pictures themselves stay on the MEDIA page (`kinect:<role>/depth`).

What a ``place`` or ``crop`` command is refused with, or the device says of
it, stays under its section until the next one is heard.

The rest the pane reads and drives on the device object GRAPH hands it, not
through the client: the telemetry, options and status it draws; `watch`,
called each frame it draws, which has the device's thread measure; and the
body tracker, asked for the body (`want`), re-seeded (`reset`) and given the
fit's weights, budget and height in place.

View state only (`_state`): a slider's value while it is being edited. Ids
are `kinect.*`, after the ``##``."""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from functools import lru_cache

import numpy as np
from imgui_bundle import imgui

from . import cropquads, ui, ui_client, ui_fields, ui_kit
from .bodyspec import HEIGHT_MAX, HEIGHT_MIN, NJ, TERMS, TUBES, WEIGHT_MAX, J
from .dkit.tokens import SPACE
from .kinectspec import (
    EXPOSURE_MAX,
    EXPOSURE_MIN,
    FOCAL,
    IR_MAX,
    IR_MIN,
    LEDS,
    RADAR_COLS,
    RADAR_RANGE,
    TILT_MAX,
    H,
    W,
)
from .surface import Command, Reply

KEY = "kinect.pane"
TILT_STEP = 0.5                     # the tilt slider's detent, degrees
NOT_SAVED = ("for this run: they are the entry's, and an entry in the device list is "
             "never rewritten. Edit the entry to keep them.")
NO_SENSOR = "no Kinect is connected"
DRIVEN = "driven by a sink row (ROUTING, sinks): it is the route's now"
HOLD_TIP = "sent when you let go"

RADAR_ID = "kinect.radar"
RADAR_ASPECT = 0.7                  # the radar's height over its width
RADAR_MAX_H = 260.0                 # ... capped
RADAR_PAD = 4.0                     # px inside the frame
SENSOR_W = 640                      # the depth picture's width, pixels
SPEC_RANGE = (0.8, 4.0)             # metres: Microsoft's working range for the Xbox 360 Kinect
RADAR_TIP = ("The Kinect from above, the sensor at the bottom. The grey fan is what its depth camera "
             "sees (its own calibration; the lines across it are its working range). The white dots are what it "
             "reads now, the nearest thing in each direction, as libfreenect gives it in millimetres. "
             "The red wireframe is your near / far / centre and the crop quads from above (faint when "
             "off): what the cloud keeps. A dot a crop quad hides is blue. Mirror flips it as it "
             "flips the cloud.")

BODY_ID = "kinect.body"
BODY_H = 150.0                      # the skeleton's front view, px high
BODY_SPAN = 2.4                     # metres the front view's height spans
BODY_TIP = ("The fitted skeleton seen from the sensor, mirrored as the cloud: bright where the "
            "fit is sure of a joint, dim where it is not; the person's left hand ringed.")
BODY_NOT_SAVED = "the weights are this run's: they are not saved"

PEOPLE_ID = "kinect.people"
PEOPLE_MAX = 12                     # the most-kept slider's top
CROWD_SPAN = 5.0                    # metres the crowd view spans across
CROWD_FLOOR = 1.2                   # metres below the sensor's axis the crowd view's bottom is
PEOPLE_TIP = ("Finds everyone in the sensor's picture with Apple Vision's body pose (the Kinect v2's "
              "infrared; the 360's colour or infrared, whichever is shown), each joint placed by "
              "the depth under it, and keeps each person's number while they stay in view.")
# (the device's `body_from` value, its label): what a body mask and anything else reading the body sees
BODY_FROM = (("fit", "body: the fitted skeleton"), ("people", "body: the first person found"))
BODY_FROM_TIP = ("What this Kinect's body is, for a body mask and anything else that reads it: the "
                 "skeleton fitted to the cloud, or the person found here first (the lowest number "
                 "in view)")
CROWD_TIP = ("Everyone found, seen from the sensor and mirrored as the cloud: bright while in view, "
             "faint while they coast; each with their number and their left hand ringed.")
PEOPLE_NOT_SAVED = "the body's choice and the most kept are this run's: they are not saved"

VIDEO_LABELS = (("off", "off"), ("color", "colour"), ("ir", "infrared"))

CROP_VIEW_ID = "kinect.crop.view"
CROP_NEW = cropquads.CropQuad((0.0, 0.0, 2.5), 1.0, 1.0)     # an added quad: square on, a metre, 2.5 m out
CROP_NO_CLOUD = ("no cloud node in this patch names {role}: add a cloud on GRAPH and pick {role} "
                 "as its device to crop it")
CROP_WHICH = "{cloud}'s crop: the patch's, saved with it"
CROPPED_DOT = imgui.ImVec4(0.38, 0.62, 1.0, 1.0)    # a reading a crop quad hides, on the radar
CROP_TIP = ("A crop quad is a screen held up in the room: what the sensor sees behind it is "
            "dropped, what is in front of it is kept. Hold one in front of a couch to keep the "
            "couch out of the cloud and the body fit.")
CROP_VIEW_TIP = ("The crop quads as the sensor sees them, mirrored as the cloud: the frame is "
                 "the depth picture. The quad being edited is bright.")
# (field, label, lo, hi, format, tip) for the selected quad's sliders
CROP_ROWS = (("x", "x", -5.0, 5.0, "%.2f m", "its centre: metres to the sensor's own right"),
             ("y", "y", -3.0, 3.0, "%.2f m", "its centre: metres up from the sensor"),
             ("z", "z", 0.3, 8.0, "%.2f m", "its centre: metres out from the sensor (its depth)"),
             ("width", "width", cropquads.SIZE[0], 6.0, "%.2f m", "its width"),
             ("height", "height", cropquads.SIZE[0], 6.0, "%.2f m", "its height"),
             ("yaw", "yaw", -90.0, 90.0, "%.0f°", "turned about the vertical: + takes its right edge away"),
             ("pitch", "pitch", -90.0, 90.0, "%.0f°", "turned about its horizontal: + leans its top away"),
             ("roll", "roll", -90.0, 90.0, "%.0f°", "turned in its plane: + counter-clockwise as the sensor sees it"))


def is_kinect_node(n) -> bool:
    """Is `n` a Kinect's device node?"""
    ref = getattr(n, "ref", None)
    # a disabled entry is an `OffDevice` that keeps the kind and has no panel to draw: it stays on the generic pane
    return (getattr(n, "kind", "") == "device" and getattr(ref, "kind", "") == "kinect"
            and hasattr(ref, "telemetry") and callable(getattr(ref, "request", None)))


def _state(panel, role: str) -> dict:
    all_ = panel.__dict__.setdefault(KEY, {})
    return all_.setdefault(role, {"tilt": None, "ir": None, "exposure": None, "held": set(),
                                  "body": False, "people": False, "crop": 0, "crop_drag": None})


def _heard(st: dict, key: str):
    """What a command's reply leaves under the section whose words are `st[key]`:
    its refusal, else what the device said of it ("" for nothing)."""
    def heard(r: Reply) -> None:
        if not r.ok and r.refusal is not None:
            st[key] = r.refusal.words
        else:
            st[key] = str(r.results[0].get("said") or "") if r.results else ""
    return heard


def _gap(n: float = 2) -> None:
    imgui.dummy(imgui.ImVec2(0, SPACE[n]))


def _head(text: str) -> None:
    _gap(2)
    ui._micro(text)


def _why(text: str) -> None:
    """The word a disabled control gives, under it, quiet and wrapped."""
    imgui.push_style_color(imgui.Col_.text, ui.FAINT)
    imgui.text_wrapped(text)
    imgui.pop_style_color()


def _kv(label: str, value: str) -> None:
    """A telemetry row: the label in the label column, the value fitted to what is left."""
    imgui.text_colored(ui.DIM, label)
    imgui.same_line(ui.LABEL_W)
    room = imgui.get_content_region_avail().x
    imgui.text_colored(ui.TEXT, ui.fit_text(value, room))


def _num(v, fmt: str = "{:.2f}", unit: str = "") -> str:
    return "—" if v is None else fmt.format(v) + unit


def _tip(text: str) -> None:
    if text and imgui.is_item_hovered(imgui.HoveredFlags_.allow_when_disabled):
        ui.tooltip(text)


def _field(panel, key: str, label: str, value, lo, hi, fmt: str, tip: str = "", **kw):
    """The kit's slider field for a value the pane owns (`ui_fields.field`),
    full width at the cursor, ``##kinect.<key>``: its `Reading`."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = ui_fields.field_h()
    with ui_kit.mod("uictx").chrome(k):
        got = ui_fields.field(panel, k, f"kinect.{key}", (x, y, w, h), label, value,
                              float(lo), float(hi), fmt, tip, **kw)
    ui_kit.end_block((x, y, w, h))
    return got


def _choice(panel, key: str, names, cur: int, tip: str = "", *, disabled: bool = False):
    """The kit's Select over `names` (`ui_fields.choice`), full width at the
    cursor, ``##kinect.<key>``: the index chosen, or None."""
    k = ui_kit.begin(panel)
    x, y, w, _ = ui_kit.block(0.0)
    h = imgui.get_frame_height()
    with ui_kit.mod("uictx").chrome(k):
        got = ui_fields.choice(panel, k, f"kinect.{key}", (x, y, w, h), names, cur, tip,
                               disabled=disabled)
    ui_kit.end_block((x, y, w, h))
    return got


def body(panel, dev) -> None:
    """The selected Kinect's pane. `dev` is its `KinectDevice` (or anything with
    `role`, `telemetry`, `options` and `status`); the commands the pane sends
    reach it by its role, through the device list."""
    st = _state(panel, str(getattr(dev, "role", "kinect")))
    # DEBT: kinect-pane-device-object
    watch = getattr(dev, "watch", None)
    if watch is not None:
        watch()                     # the thread measures for the radar and telemetry only while this is called
    t = dev.telemetry
    live = bool(t.live)

    driven = getattr(dev, "driven", frozenset())

    def why(key: str) -> str:
        base = t.can.get(key, "") if live else NO_SENSOR
        return base or (DRIVEN if key in ("ir", "exposure") and key in driven else "")

    _status(dev, t)
    cloud, quads = _crop_target(panel, str(getattr(dev, "role", "")))
    shown = st["crop_drag"] if st["crop_drag"] is not None and cloud else quads
    _radar(dev, t, shown)
    tracker = getattr(dev, "tracker", None)
    if tracker is not None:
        _body(panel, dev, tracker, st)
    people = getattr(dev, "people_tracker", None)
    if people is not None:
        _people(panel, dev, people, st)
    _tilt(panel, dev, t, st, why("tilt"))
    _led(panel, dev, t, why("led"))
    _infrared(panel, dev, t, st, why("ir"))
    _video(panel, dev, t, st, why)
    _streams(panel, dev, why("restart"), why("reconnect"))
    _placement(panel, dev, st)
    _crop(panel, dev, t, st, cloud, quads)
    _telemetry(t)


@dataclass(frozen=True)
class RadarView:
    """The radar's lines in screen points. The cloud keeps a reading by its depth along the
    sensor's axis, not its distance from the sensor (`deproject`), and the radar plots a
    reading at that depth, so every limit is a straight line across the fan at one depth:
    the fan's two edge rays and its far end (`rim`), your `near` and `far` and the two edge
    rays between them, the `centre` tick (None beyond the range), and the sensor's working
    range as `spec` lines."""

    apex: tuple[float, float]
    fan: tuple[tuple[float, float], tuple[float, float]]
    rim: tuple[tuple[float, float], tuple[float, float]]
    near_line: tuple[tuple[float, float], tuple[float, float]]
    far_line: tuple[tuple[float, float], tuple[float, float]]
    edges: tuple[tuple[tuple[float, float], tuple[float, float]], ...]
    centre: tuple[tuple[float, float], tuple[float, float]] | None
    spec: tuple[tuple[tuple[float, float], tuple[float, float]], ...] = ()


def half_angle(focal: float, width: float = SENSOR_W) -> float:
    """The view's half-angle, radians: atan((W/2)/focal)."""
    return math.atan((width / 2) / (focal if focal > 0 else FOCAL))


def radar_scale(focal: float, w: float, h: float, rng: float = RADAR_RANGE,
                width: float = SENSOR_W) -> float:
    """Pixels per metre that fit the whole fan to `w` x `h` with `RADAR_PAD` around;
    `width` is the depth picture's, pixels."""
    side = max(rng * math.tan(half_angle(focal, width)), 1e-6)
    return max(min((h - 2 * RADAR_PAD) / rng, (w / 2 - RADAR_PAD) / side), 1.0)


def radar_geometry(focal: float, near: float, far: float, centre: float, scale: float,
                   ox: float, oy: float, rng: float = RADAR_RANGE,
                   spec: tuple[float, ...] = SPEC_RANGE, width: float = SENSOR_W) -> RadarView:
    """The radar's lines, pure: the sensor at (ox, oy), straight ahead up the screen,
    `scale` pixels per metre of depth, a line at depth z reaching z · tan(half-angle) to
    each side. `near` and `far` are kept inside 0..rng and in order; `spec` is the
    sensor's working range and `width` its depth picture's, pixels."""
    reach = math.tan(half_angle(focal, width))
    far = min(max(far, 0.0), rng)
    near = min(max(near, 0.0), far)

    def line(z: float) -> tuple[tuple[float, float], tuple[float, float]]:
        y, dx = oy - z * scale, z * reach * scale
        return (ox - dx, y), (ox + dx, y)

    n, f = line(near), line(far)
    tick = None
    if 0.0 <= centre <= rng:
        y = oy - centre * scale
        tick = ((ox - 4.0, y), (ox + 4.0, y))
    top = line(rng)
    return RadarView((ox, oy), top, top, n, f, ((n[0], f[0]), (n[1], f[1])), tick,
                     tuple(line(z) for z in spec if z <= rng))


@lru_cache(maxsize=8)
def _lateral(focal: float, mirror: bool, width: int = SENSOR_W) -> tuple[float, ...]:
    """Per radar column, (x − W/2) / focal, x the column's pixel: a reading z metres
    out lies z times this to the side. Flipped when mirrored."""
    step = width // RADAR_COLS
    sign = -1.0 if mirror else 1.0
    return tuple(sign * (i * step + step // 2 - width / 2) / focal for i in range(RADAR_COLS))


def radar_points(profile, focal: float, mirror: bool, scale: float, ox: float, oy: float,
                 rng: float = RADAR_RANGE, width: int = SENSOR_W) -> list[list[tuple[float, float]]]:
    """The readings as screen points, pure: `profile` is `kinect.radar_profile`'s mm a
    column. Runs of neighbouring columns that read something within `rng`; a gap
    (nothing read, or too far) ends a run, so a line is never drawn across one."""
    k = _lateral(focal if focal > 0 else FOCAL, bool(mirror), int(width))
    runs: list[list[tuple[float, float]]] = []
    run: list[tuple[float, float]] = []
    for i, mm in enumerate(profile[:RADAR_COLS]):
        z = mm * 0.001
        if 0.0 < z <= rng:
            run.append((ox + k[i] * z * scale, oy - z * scale))
        elif run:
            runs.append(run)
            run = []
    if run:
        runs.append(run)
    return runs


def crop_footprints(quads, mirror: bool, scale: float, ox: float, oy: float
                    ) -> list[list[tuple[float, float]]]:
    """Each crop quad from above, pure: its four corners' (x, z) as radar points, the
    sensor at (ox, oy), `scale` pixels a metre, x flipped when mirrored as the radar's
    readings are. A quad square to the floor is a line seen from above."""
    sign = -1.0 if mirror else 1.0
    return [[(ox + sign * float(x) * scale, oy - float(z) * scale) for x, _, z in q.corners()]
            for q in quads]


def crop_images(quads, mirror: bool, focal: float, x0: float, y0: float, w: float, h: float,
                size: tuple[int, int] = (W, H)) -> list[list[tuple[float, float]] | None]:
    """Each crop quad as the sensor sees it (`cropquads.image`), pure: its corners in a box
    at (x0, y0) of `w` × `h` points standing for the depth picture, flipped across when
    mirrored as the cloud is; None for a quad not wholly in front of the sensor."""
    out: list[list[tuple[float, float]] | None] = []
    for q in quads:
        im = cropquads.image(q, focal, size)
        if im is None:
            out.append(None)
            continue
        out.append([(x0 + (1.0 - u if mirror else u) * w, y0 + v * h) for u, v in im])
    return out


def radar_dots(profile, kept, focal: float, mirror: bool, scale: float, ox: float, oy: float,
               rng: float = RADAR_RANGE, width: int = SENSOR_W
               ) -> tuple[list[list[tuple[float, float]]], list[tuple[float, float]]]:
    """The readings as screen points, pure, split by the crop: (runs of the readings the
    crop keeps, as `radar_points` draws them; the readings a crop quad hides, one point
    each). `profile` is the picture's `radar_profile` as the sensor gave it, `kept` the
    cropped picture's (None: no crop, every reading kept). A column whose nearest reading
    the crop hid is a hidden dot there, and its nearest kept reading behind (if any) a
    kept one."""
    if kept is None:
        return radar_points(profile, focal, mirror, scale, ox, oy, rng, width), []
    k = _lateral(focal if focal > 0 else FOCAL, bool(mirror), int(width))
    hidden = []
    for i, (mm, left) in enumerate(zip(profile[:RADAR_COLS], kept[:RADAR_COLS], strict=False)):
        z = mm * 0.001
        if mm != left and 0.0 < z <= rng:
            hidden.append((ox + k[i] * z * scale, oy - z * scale))
    return radar_points(kept, focal, mirror, scale, ox, oy, rng, width), hidden


def _pts(points) -> list[imgui.ImVec2Like]:
    return [imgui.ImVec2(x, y) for x, y in points]


def _size(t) -> tuple[int, int]:
    """The depth picture's width and height, pixels, as the telemetry says."""
    w, h = getattr(t, "size", (W, H))
    return int(w), int(h)


def _radar(dev, t, quads=(), spec: tuple[float, ...] = SPEC_RANGE, tip: str = RADAR_TIP) -> None:
    """The top-down radar: read-only, asks for nothing. Not live: the sensor's fan, your
frustum and the crop quads `quads`, no readings. `spec` is the sensor's working range."""
    w = max(imgui.get_content_region_avail().x, 40.0)
    h = min(w * RADAR_ASPECT, RADAR_MAX_H)
    imgui.invisible_button(f"##{RADAR_ID}", imgui.ImVec2(w, h))
    hovered = imgui.is_item_hovered()
    r0, r1 = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    dl.add_rect(r0, r1, ui.u32(ui.LINE))
    live = bool(t.live)
    o = dev.options
    focal = t.focal if t.focal > 0 else FOCAL
    width = _size(t)[0]
    scale = radar_scale(focal, w, h, width=width)
    ox, oy = (r0.x + r1.x) / 2, r1.y - RADAR_PAD
    g = radar_geometry(focal, o.near, o.far, o.centre, scale, ox, oy, spec=spec, width=width)
    line = ui.u32(ui.LINE)          # the theoretical fan: the one grey line, live or not
    apex = imgui.ImVec2(ox, oy)
    if live and t.radar is not None:
        dots, hid = ui.u32(ui.TEXT), ui.u32(CROPPED_DOT)
        runs, hidden = radar_dots(t.radar, getattr(t, "radar_kept", None), focal, o.mirror,
                                  scale, ox, oy, width=width)
        for run in runs:
            if len(run) > 1:
                dl.add_polyline(_pts(run), dots, 1.0, 0)
            for x, y in run:
                dl.add_circle_filled(imgui.ImVec2(x, y), 1.6, dots, 6)
        for x, y in hidden:
            dl.add_circle_filled(imgui.ImVec2(x, y), 1.6, hid, 6)
    for a, b in (*g.spec, g.rim):
        dl.add_line(imgui.ImVec2(*a), imgui.ImVec2(*b), line, 1.0)
    dl.add_line(apex, imgui.ImVec2(*g.fan[0]), line, 1.0)
    dl.add_line(apex, imgui.ImVec2(*g.fan[1]), line, 1.0)
    strong = ui.u32(ui.RED)          # your frustum: the one accent, over the grey sensor's
    for a, b in (g.near_line, g.far_line):
        dl.add_line(imgui.ImVec2(*a), imgui.ImVec2(*b), strong, 1.5)
    for a, b in g.edges:
        dl.add_line(imgui.ImVec2(*a), imgui.ImVec2(*b), strong, 1.5)
    if g.centre:
        dl.add_line(imgui.ImVec2(*g.centre[0]), imgui.ImVec2(*g.centre[1]), strong, 2.0)
    for q, pts in zip(quads, crop_footprints(quads, o.mirror, scale, ox, oy), strict=True):
        col = strong if q.on else ui.u32(ui.FAINT)        # drawn as near and far are
        for a, b in zip(pts, (*pts[1:], pts[0]), strict=True):
            dl.add_line(imgui.ImVec2(*a), imgui.ImVec2(*b), col, 1.5)
    imgui.push_font(ui._FONTS["micro"], ui.FONT_MICRO)
    room = w / 2 - RADAR_PAD - 2
    for r in (min(o.near, RADAR_RANGE), min(o.far, RADAR_RANGE)):
        text = ui.fit_text(f"{r:g} m", room)
        y = max(oy - r * scale - imgui.get_text_line_height(), r0.y + 1)
        dl.add_text(imgui.ImVec2(ox + 3, y), ui.u32(ui.DIM), text)
    imgui.pop_font()
    if hovered:
        ui.tooltip(tip)


def _body(panel, dev, tracker, st: dict) -> None:
    """The body fit: on or off for the pane, what it found, the front view,
    the terms' weights and shares, the budget, the height and a re-seed."""
    _head("body")
    changed, on = ui.checkbox("fit a body##kinect.body.on", bool(st["body"]))
    if changed:
        st["body"] = on
    _tip("Fits one person's skeleton to the cloud while this is on (a body mask fits one too).")
    if st["body"]:
        tracker.want()
    b = tracker.body
    if not tracker.wanted:
        _why("not fitting: nothing asks for the body")
    elif b is None:
        _why("no person found yet")
    else:
        _kv("state", f"{b.state} · {b.confidence:.0%} sure")
        rms = f"{b.residual * 100:.1f} cm" if b.residual < 1e3 else "—"
        _kv("fit", f"{rms} off · {b.height:.2f} m tall")
        _kv("cost", f"{b.settle_ms:.1f} ms · {tracker.rate:.0f} fits/s · {tracker.drops} dropped")
    if tracker.error:
        _why(tracker.error)
    _front(b)
    fit = tracker.fit
    shares = b.shares if b is not None else {}
    for name, label in TERMS:
        share = shares.get(name)
        tail = "off" if not fit.weights.get(name, 0.0) else (
            "—" if share is None else f"{share:.0%}")
        got = _field(panel, f"body.{name}", f"{label} · {tail}",
                     fit.weights.get(name, 0.0), 0.0, WEIGHT_MAX, "%.3g",
                     f"{label}: its weight (0 is off), and its share of the cost after the last settle",
                     log=True)
        if got.changed:
            fit.weights[name] = max(got.value, 0.0)
    got = _field(panel, "body.iterations", "budget", fit.iterations, 1, 30, "%d steps a frame",
                 whole=True)
    if got.changed:
        fit.iterations = int(got.value)
    got = _field(panel, "body.height", "height", fit.height or 0.0, 0.0, HEIGHT_MAX,
                 "%.2f m" if fit.height else "measured",
                 "The person's height: 0 measures it when the fit is seeded")
    if got.changed:
        fit.height = got.value if got.value >= HEIGHT_MIN else None
    if ui.chip("re-seed##kinect.body.reseed"):
        tracker.reset()
    _tip("Forget the person: the next frame places the skeleton afresh")
    _why(BODY_NOT_SAVED)


def _people(panel, dev, pt, st: dict) -> None:
    """Everyone the pose model finds in the sensor's picture: on or off for
    the pane, what the body is (the fit or the first person), how many and
    what it costs, each person, all of them from the front, and the most
    kept."""
    _head("people")
    changed, on = ui.checkbox("find people##kinect.people.on", bool(st["people"]))
    if changed:
        st["people"] = on
    _tip(PEOPLE_TIP)
    if st["people"]:
        pt.want()
    names = [label for _, label in BODY_FROM]
    keys = [k for k, _ in BODY_FROM]
    now = str(getattr(dev, "body_from", keys[0]))
    i = _choice(panel, "people.body", names, keys.index(now) if now in keys else 0, BODY_FROM_TIP)
    if i is not None and keys[i] != now:
        dev.body_from = keys[i]
    ps = tuple(pt.people)
    if not pt.wanted:
        _why("not finding: nothing asks for the people")
    elif pt.said:
        _why(pt.said)
    else:
        _kv("found", f"{len(ps)} kept · {pt.found} seen · {pt.device or '—'}")
        _kv("cost", f"{pt.ms:.1f} ms · {pt.rate:.0f} /s · {pt.drops} dropped")
    if pt.error:
        _why(pt.error)
    for p in ps:
        n = int(np.isfinite(p.joints).all(axis=1).sum())
        _kv(f"#{p.id}", f"{p.state} · {p.confidence:.0%} · {n} joints · {_where(p)}")
    _crowd(ps)
    got = _field(panel, "people.max", "most kept", pt.settings.max_people, 1, PEOPLE_MAX,
                 "%d people", "The most people kept at once: the surest first", whole=True)
    if got.changed:
        pt.settings.max_people = int(got.value)
    if ui.chip("forget##kinect.people.reset"):
        pt.reset()
    _tip("Forget everyone: the next frame's people get new numbers")
    _why(PEOPLE_NOT_SAVED)


def _where(p) -> str:
    """A person's pelvis (or the mean of their joints) as metres across and away."""
    j = p.joints
    at = j[J["pelvis"]]
    if not np.isfinite(at).all():
        seen = j[np.isfinite(j).all(axis=1)]
        if not len(seen):
            return "—"
        at = seen.mean(axis=0)
    return f"{float(at[0]):+.1f} m across, {float(at[2]):+.1f} m deep"


def _crowd(ps) -> None:
    """Everyone from the front: x across (mirrored as the cloud is drawn), y
    up, `CROWD_SPAN` metres wide, each person's skeleton and number."""
    w = max(imgui.get_content_region_avail().x, 40.0)
    imgui.invisible_button(f"##{PEOPLE_ID}", imgui.ImVec2(w, BODY_H))
    hovered = imgui.is_item_hovered()
    r0, r1 = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    dl.add_rect(r0, r1, ui.u32(ui.LINE))
    k = (r1.x - r0.x) / CROWD_SPAN
    cx, base = (r0.x + r1.x) / 2, r1.y - 6.0

    def at(q) -> imgui.ImVec2 | None:
        if not np.isfinite(q).all():
            return None
        x, y = cx + float(q[0]) * k, base - (float(q[1]) + CROWD_FLOOR) * k
        return imgui.ImVec2(min(max(x, r0.x), r1.x), min(max(y, r0.y), r1.y))

    for p in ps:
        col = ui.u32(ui.TEXT if p.state == "tracking" else ui.FAINT)
        for _, a, c, _ in TUBES:
            pa, pc = at(p.joints[J[a]]), at(p.joints[J[c]])
            if pa is not None and pc is not None:
                dl.add_line(pa, pc, col, 1.5)
        head = at(p.joints[J["head"]])
        if head is not None:
            dl.add_text(imgui.ImVec2(head.x + 4, head.y - 14), col, f"#{p.id}")
        hand = at(p.joints[J["l_wrist"]])
        if hand is not None:
            dl.add_circle(hand, 5.0, ui.u32(ui.RED), 12, 1.5)
    if hovered:
        ui.tooltip(CROWD_TIP)


def _front(b) -> None:
    """The skeleton from the front: x across (mirrored as the cloud is drawn),
    y up, `BODY_SPAN` metres high, centred on the pelvis."""
    w = max(imgui.get_content_region_avail().x, 40.0)
    imgui.invisible_button(f"##{BODY_ID}", imgui.ImVec2(w, BODY_H))
    hovered = imgui.is_item_hovered()
    r0, r1 = imgui.get_item_rect_min(), imgui.get_item_rect_max()
    dl = imgui.get_window_draw_list()
    dl.add_rect(r0, r1, ui.u32(ui.LINE))
    if b is not None:
        p = b.joints
        k = BODY_H / BODY_SPAN
        cx, cy = (r0.x + r1.x) / 2, (r0.y + r1.y) / 2
        mid = p[J["pelvis"]]

        def at(j: int) -> imgui.ImVec2:
            x = cx + (float(p[j][0]) - float(mid[0])) * k
            y = cy - (float(p[j][1]) - float(mid[1])) * k
            return imgui.ImVec2(min(max(x, r0.x), r1.x), min(max(y, r0.y), r1.y))

        sure = ui.TEXT if b.state == "tracking" else ui.DIM if b.state == "seeking" else ui.RED
        for _, a, c, _ in TUBES:
            dl.add_line(at(J[a]), at(J[c]), ui.u32(sure), 1.5)
        for j in range(NJ):
            col = ui.TEXT if float(b.joint_confidence[j]) >= 0.5 else ui.FAINT
            dl.add_circle_filled(at(j), 2.5, ui.u32(col), 8)
        dl.add_circle(at(J["l_wrist"]), 5.0, ui.u32(ui.RED), 12, 1.5)
    if hovered:
        ui.tooltip(BODY_TIP)


def _ask(panel, dev, kind: str, value=None) -> None:
    """Ask the Kinect for `kind` (with `value` where it takes one): a
    ``request`` through the panel's client."""
    client = ui_client.of(panel)
    if client is None:
        return
    args = {"kind": kind} if value is None else {"kind": kind, "value": value}
    client.send(Command("request", str(getattr(dev, "role", "")), args), label=f"kinect {kind}")


def _status(dev, t) -> None:
    imgui.text_wrapped(f"{dev.status}")
    if t.said:
        imgui.push_style_color(imgui.Col_.text, ui.DIM)
        imgui.text_wrapped(t.said)
        imgui.pop_style_color()


def _slider_row(panel, label: str, tip: str, key: str, st: dict, shown, lo, hi, fmt: str, *, whole: bool,
                ident: str, why: str):
    """A slider field that sends nothing while it is dragged: (its value, let go?).
    It follows what the sensor reports while it is not being edited."""
    held = st["held"]
    if key not in held and shown is not None:
        st[key] = shown
    if st[key] is None:
        st[key] = lo if lo > 0 else 0 if whole else 0.0
    got = _field(panel, ident.removeprefix("kinect."), label, st[key], lo, hi, fmt,
                 why or tip, whole=whole, disabled=bool(why))
    if got.changed:
        st[key] = got.value
    if got.active:
        held.add(key)
    else:
        held.discard(key)
    return st[key], got.let_go


def _tilt(panel, dev, t, st: dict, why: str) -> None:
    _head("tilt")
    seed = t.target if t.target is not None else t.tilt
    if st["tilt"] is None and seed is not None:
        st["tilt"] = round(seed / TILT_STEP) * TILT_STEP
    v, let_go = _slider_row(panel, "target", "tilt target, degrees: " + HOLD_TIP, "tilt", st, None,
                            -TILT_MAX, TILT_MAX, "%.1f°", whole=False, ident="kinect.tilt", why=why)
    if let_go:
        _ask(panel, dev, "tilt", v)
    imgui.begin_disabled(bool(why))
    if ui.chip("go##kinect.tilt.go"):
        _ask(panel, dev, "tilt", v)
    _tip(why or "send the target now")
    imgui.same_line()
    if ui.chip("level##kinect.tilt.level"):
        st["tilt"] = 0.0
        _ask(panel, dev, "tilt", 0.0)
    _tip(why or "tilt to 0°")
    imgui.end_disabled()
    if why:
        _why(why)


def _led(panel, dev, t, why: str) -> None:
    _head("LED")
    names = [n for n, _ in LEDS]
    now = names.index(t.led) if t.led in names else -1
    i = _choice(panel, "led", names, now,
                why or ("the light on the front; the sensor cannot say which it shows"
                        if now < 0 else "the light on the front"), disabled=bool(why))
    if i is not None:
        _ask(panel, dev, "led", LEDS[i][1])
    if why:
        _why(why)


def _infrared(panel, dev, t, st: dict, why: str) -> None:
    _head("infrared brightness")
    v, let_go = _slider_row(panel, "brightness", "the IR camera's brightness, 1–50: " + HOLD_TIP, "ir", st, t.ir,
                            IR_MIN, IR_MAX, "%d", whole=True, ident="kinect.ir", why=why)
    if let_go:
        _ask(panel, dev, "ir", int(v))
    if why:
        _why(why)


def _video(panel, dev, t, st: dict, why) -> None:
    _head("video")
    imgui.begin_disabled(bool(why("video")))
    hit = ui.chip_group([f"{words}##kinect.video.{key}" for key, words in VIDEO_LABELS],
                        lit=[t.video == key for key, _ in VIDEO_LABELS],
                        tips=["no video stream", "the colour stream (it joins the cloud's colours)",
                              "the infrared picture"])
    imgui.end_disabled()
    if hit is not None and VIDEO_LABELS[hit][0] != t.video:
        _ask(panel, dev, "video", VIDEO_LABELS[hit][0])
    if why("video"):
        _why(why("video"))
    for key, label in (("auto_exposure", "auto exposure"), ("white_balance", "auto white balance"),
                       ("flicker", "auto flicker")):
        w = why(key)
        imgui.begin_disabled(bool(w))
        changed, on = ui.checkbox(f"{label}##kinect.{key}", bool(t.flags.get(key, key == "auto_exposure")))
        imgui.end_disabled()
        _tip(w or ("what was last sent: libfreenect cannot read it back"
                   if key not in t.flags else ""))
        if changed:
            _ask(panel, dev, key, on)
    if why("auto_exposure"):
        _why(f"auto settings: {why('auto_exposure')}")
    w = why("exposure")
    v, let_go = _slider_row(panel, "exposure", "exposure time, µs: " + HOLD_TIP, "exposure", st, t.exposure,
                            EXPOSURE_MIN, EXPOSURE_MAX, "%d µs", whole=True,
                            ident="kinect.exposure", why=w)
    if let_go:
        _ask(panel, dev, "exposure", int(v))
    if w and w != why("auto_exposure"):
        _why(f"exposure time: {w}")


def _streams(panel, dev, why_restart: str, why_reconnect: str) -> None:
    _head("streams")
    imgui.begin_disabled(bool(why_restart))
    if ui.chip("restart##kinect.restart"):
        _ask(panel, dev, "restart")
    _tip(why_restart or "stop every stream and start it again")
    imgui.end_disabled()
    imgui.same_line()
    imgui.begin_disabled(bool(why_reconnect))
    if ui.chip("reconnect##kinect.reconnect"):
        _ask(panel, dev, "reconnect")
    _tip(why_reconnect or "close the sensor and open it again")
    imgui.end_disabled()


def _placement(panel, dev, st: dict) -> None:
    _head("placement")
    o = dev.options
    settings = (("near", o.near, 0.0, max(o.far - 0.05, 0.0), "%.2f m"),
                ("far", o.far, o.near + 0.05, 8.0, "%.2f m"),
                ("centre", o.centre, 0.0, 8.0, "%.2f m"))
    client = ui_client.of(panel)
    role = str(getattr(dev, "role", ""))

    def place(name: str, v) -> None:
        if client is not None and not client.send(Command("place", role, {name: v}),
                                                  label=f"kinect {name}",
                                                  heard=_heard(st, "place_said")):
            st["place_said"] = client.said              # not queued: no reply comes

    for name, v, lo, hi, fmt in settings:
        got = _field(panel, name, name, v, lo, hi, fmt)
        if got.changed:
            place(name, got.value)
    got = _field(panel, "step", "step", o.step, 1, 16, "%d", whole=True)
    if got.changed:
        place("step", int(got.value))
    changed, mirror = ui.checkbox("mirror##kinect.mirror", bool(o.mirror))
    if changed:
        place("mirror", mirror)
    if st.get("place_said"):
        _why(st["place_said"])
    _why(NOT_SAVED)


def _crop_target(panel, role: str) -> tuple[str, tuple[cropquads.CropQuad, ...]]:
    """(the name of the loaded patch's first cloud node naming `role` — "" when
    none — and that node's crop quads), read through the panel's client."""
    client = ui_client.of(panel)
    got = client.cloud_crop(role) if client is not None and role else None
    if got is None:
        return "", ()
    return got["cloud"], cropquads.read(got["quads"])


def _crop_value(q: cropquads.CropQuad, name: str) -> float:
    if name in ("x", "y", "z"):
        return float(q.centre["xyz".index(name)])
    return float(getattr(q, name))


def _crop_with(q: cropquads.CropQuad, name: str, v: float) -> cropquads.CropQuad:
    if name in ("x", "y", "z"):
        c = list(q.centre)
        c["xyz".index(name)] = v
        return replace(q, centre=(c[0], c[1], c[2]))
    return replace(q, **{name: v})


def _crop(panel, dev, t, st: dict, cloud: str, quads: tuple) -> None:
    """The loaded patch's crop quads for this Kinect: picked, added, removed, turned on
    or off and placed, each an edit of the patch (the graph verb ``crop``); a slider
    lands when let go. The crop view."""
    _head("crop")
    o = dev.options
    if not cloud:
        _why(CROP_NO_CLOUD.format(role=getattr(dev, "role", "this Kinect")))
        return
    client = ui_client.of(panel)

    def land(new) -> None:
        if client is None:
            return
        said = _heard(st, "crop_said")

        def heard(r: Reply) -> None:
            st["crop_waiting"] = False          # the quads dragged are shown until it is heard
            said(r)
        st["crop_waiting"] = client.send(
            Command("crop", cloud, {"quads": [cropquads.row_of(q) for q in new]}),
            label=f"crop {cloud}", heard=heard)
        if not st["crop_waiting"]:              # not queued: no reply comes
            st["crop_said"] = client.said

    if quads:
        st["crop"] = min(max(int(st["crop"]), 0), len(quads) - 1)
        hit = ui.chip_group([f"{i + 1}##kinect.crop.pick.{i}" for i in range(len(quads))],
                            lit=[i == st["crop"] for i in range(len(quads))],
                            tips=[f"edit crop quad {i + 1}" for i in range(len(quads))])
        if hit is not None:
            st["crop"] = hit
        imgui.same_line()
    imgui.begin_disabled(len(quads) >= cropquads.MAX_QUADS)
    if ui.chip("add##kinect.crop.add"):
        land((*quads, CROP_NEW))
        st["crop"] = len(quads)
    imgui.end_disabled()
    _tip(CROP_TIP if len(quads) < cropquads.MAX_QUADS else f"at most {cropquads.MAX_QUADS} quads")
    shown = st["crop_drag"] if st["crop_drag"] is not None else quads
    _crop_view(o, t, shown, int(st["crop"]))
    if quads:
        i = min(int(st["crop"]), len(quads) - 1)
        q = shown[i] if i < len(shown) else quads[i]
        changed, on = ui.checkbox("on##kinect.crop.on", bool(q.on))
        _tip("off: it hides nothing, and is kept")
        if changed:
            land((*quads[:i], replace(q, on=on), *quads[i + 1:]))
        imgui.same_line()
        if ui.chip("remove##kinect.crop.remove"):
            land((*quads[:i], *quads[i + 1:]))
            st["crop"] = max(i - 1, 0)
        dragging = False
        for name, label, lo, hi, fmt, tip in CROP_ROWS:
            got = _field(panel, f"crop.{name}", label, _crop_value(q, name), lo, hi, fmt,
                         f"{tip}: {HOLD_TIP}")
            dragging = dragging or got.active
            if got.changed:
                q = _crop_with(q, name, got.value)
                st["crop_drag"] = (*quads[:i], q, *quads[i + 1:])
            if got.let_go:
                land((*quads[:i], q, *quads[i + 1:]))
        if not dragging and not st.get("crop_waiting"):
            st["crop_drag"] = None
        _why(CROP_WHICH.format(cloud=cloud))
    if st.get("crop_said"):
        _why(st["crop_said"])


def _crop_view(o, t, quads, sel: int) -> None:
    """The crop quads as the sensor sees them, in a box shaped as the depth picture."""
    w = max(imgui.get_content_region_avail().x, 40.0)
    sw, sh = _size(t)
    h = w * sh / sw
    imgui.invisible_button(f"##{CROP_VIEW_ID}", imgui.ImVec2(w, h))
    hovered = imgui.is_item_hovered()
    r0 = imgui.get_item_rect_min()
    dl = imgui.get_window_draw_list()
    dl.add_rect(r0, imgui.ImVec2(r0.x + w, r0.y + h), ui.u32(ui.LINE))
    focal = t.focal if t.focal > 0 else FOCAL
    dl.push_clip_rect(r0, imgui.ImVec2(r0.x + w, r0.y + h), True)
    for k, (q, pts) in enumerate(zip(quads, crop_images(quads, o.mirror, focal, r0.x, r0.y, w, h,
                                                     (sw, sh)), strict=True)):
        if pts is None:
            continue
        col = ui.TEXT if k == sel else ui.DIM if q.on else ui.FAINT
        dl.add_polyline(_pts(pts), ui.u32(col), 2.0 if k == sel else 1.0, int(imgui.ImDrawFlags_.closed))
    dl.pop_clip_rect()
    if hovered:
        ui.tooltip(CROP_VIEW_TIP)


def _telemetry(t, *, motor: bool = True, lib: str = "libfreenect") -> None:
    """The telemetry's lines; `motor` false for a sensor that has none, `lib`
    the driver its last line is from."""
    _head("telemetry")
    _kv("model", t.model or "—")
    _kv("depth", f"{t.depth_fps:.0f} fps · {t.frames} frames")
    _kv("video", f"{t.video_fps:.0f} fps · {t.video_frames} frames" if t.video != "off" else "off")
    _kv("restarts", f"{t.restarts} streams · {t.reconnects} reconnects")
    _kv("read", _num(None if t.share is None else t.share * 100, "{:.0f}", " % of pixels"))
    _kv("nearest", _num(t.nearest, "{:.2f}", " m"))
    _kv("median", _num(t.median, "{:.2f}", " m"))
    _kv("points", f"{t.points}")
    if motor and t.motor_why:
        _kv("motor", "not open")
        _why(t.motor_why)
    elif motor:
        _kv("tilt", f"{_num(t.tilt, '{:.1f}', '°')} · {t.tilt_status or '—'}")
        a = t.accel
        _kv("accel", "—" if a is None else f"{a[0]:.2f} {a[1]:.2f} {a[2]:.2f} m/s²")
    if t.log:
        _why(f"{lib}: {t.log}")
