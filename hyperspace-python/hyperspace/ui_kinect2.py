"""A Kinect v2's side pane: what GRAPH shows when its device node
(``device:<role>``, an entry of kind ``kinect2``) is selected. Manual state
control and telemetry, and nothing else: nothing here drives the sensor by
itself.

It is the 360's pane (`ui_kinect`) where the two sensors are alike — the
status, the radar, the body fit, the people, the streams, the placement for this run,
the patch's crop quads and the telemetry — with this sensor's own controls
in place of the motor, the LED colours and the infrared brightness:

- *LED*: off, on or blinking (the sensor cannot say which it shows).
- *video*: off, colour or infrared. Colour opens the sensor again (its
  stream starts only on an open); infrared costs no stream of its own.
- *colour exposure*, with colour on: automatic with a compensation (±2 EV),
  or, automatic off, a manual integration time (ms) and analog gain. Each
  slider is sent when it is let go.

Each is a ``request`` command through the panel's client (`surface.kinects`),
served on the device's own thread. Ids are `kinect.*`, as the 360's pane's:
one pane is drawn at a time."""

from __future__ import annotations

from imgui_bundle import imgui

from . import ui
from . import ui_kinect as K
from .kinect2spec import (
    COMPENSATION,
    EXPOSURE_MAX,
    EXPOSURE_MIN,
    GAIN_MAX,
    GAIN_MIN,
    LEDS,
    SPEC_RANGE,
)

RADAR_TIP = ("The Kinect v2 from above, the sensor at the bottom. The grey fan is what its depth "
             "camera sees (its own calibration; the lines across it are its working range). The white "
             "dots are what it reads now, the nearest thing in each direction, in millimetres. "
             "The red wireframe is your near / far / centre and the crop quads from above (faint when "
             "off): what the cloud keeps. A dot a crop quad hides is blue. Mirror flips it as it "
             "flips the cloud.")
VIDEO_TIPS = ("no video picture",
              ("the colour camera, registered onto the depth (it joins the cloud's colours; "
               "opens the sensor again)"),
              "the infrared picture")


def is_kinect2_node(n) -> bool:
    """Is `n` a Kinect v2's device node?"""
    ref = getattr(n, "ref", None)
    # a disabled entry is an `OffDevice` that keeps the kind and has no panel to draw: it stays on the generic pane
    return (getattr(n, "kind", "") == "device" and getattr(ref, "kind", "") == "kinect2"
            and hasattr(ref, "telemetry") and callable(getattr(ref, "request", None)))


def body(panel, dev) -> None:
    """The selected Kinect v2's pane. `dev` is its `Kinect2Device` (or anything
    with `role`, `telemetry`, `options` and `status`); the commands the pane
    sends reach it by its role, through the device list."""
    role = str(getattr(dev, "role", "kinect2"))
    st = K._state(panel, role)
    for key in ("compensation", "gain"):
        st.setdefault(key, None)
    # DEBT: kinect-pane-device-object
    watch = getattr(dev, "watch", None)
    if watch is not None:
        watch()
    t = dev.telemetry
    live = bool(t.live)

    def why(key: str) -> str:
        return t.can.get(key, "") if live else K.NO_SENSOR

    K._status(dev, t)
    cloud, quads = K._crop_target(panel, role)
    shown = st["crop_drag"] if st["crop_drag"] is not None and cloud else quads
    K._radar(dev, t, shown, spec=SPEC_RANGE, tip=RADAR_TIP)
    tracker = getattr(dev, "tracker", None)
    if tracker is not None:
        K._body(panel, dev, tracker, st)
    people = getattr(dev, "people_tracker", None)
    if people is not None:
        K._people(panel, dev, people, st)
    _led(panel, dev, t, why("led"))
    _video(panel, dev, t, st, why)
    K._streams(panel, dev, why("restart"), why("reconnect"))
    K._placement(panel, dev, st)
    K._crop(panel, dev, t, st, cloud, quads)
    K._telemetry(t, motor=False, lib="libfreenect2")


def _led(panel, dev, t, why: str) -> None:
    K._head("LED")
    names = [n for n, _ in LEDS]
    now = names.index(t.led) if t.led in names else -1
    i = K._choice(panel, "led", names, now,
                  why or ("the light on the front; the sensor cannot say which it shows"
                          if now < 0 else "the light on the front"), disabled=bool(why))
    if i is not None:
        K._ask(panel, dev, "led", LEDS[i][1])
    if why:
        K._why(why)


def _video(panel, dev, t, st: dict, why) -> None:
    K._head("video")
    imgui.begin_disabled(bool(why("video")))
    hit = ui.chip_group([f"{words}##kinect.video.{key}" for key, words in K.VIDEO_LABELS],
                        lit=[t.video == key for key, _ in K.VIDEO_LABELS], tips=list(VIDEO_TIPS))
    imgui.end_disabled()
    if hit is not None and K.VIDEO_LABELS[hit][0] != t.video:
        K._ask(panel, dev, "video", K.VIDEO_LABELS[hit][0])
    if why("video"):
        K._why(why("video"))
    w = why("auto_exposure")
    imgui.begin_disabled(bool(w))
    changed, on = ui.checkbox("auto exposure##kinect.auto_exposure",
                              bool(t.flags.get("auto_exposure", True)))
    imgui.end_disabled()
    K._tip(w or "the colour camera picks its own exposure")
    if changed:
        K._ask(panel, dev, "auto_exposure", on)
    if w:
        K._why(f"colour exposure: {w}")
        return
    v, let_go = K._slider_row(panel, "compensation", "automatic exposure's bias, EV: " + K.HOLD_TIP,
                              "compensation", st, None, -COMPENSATION, COMPENSATION, "%+.1f EV",
                              whole=False, ident="kinect.compensation", why=why("compensation"))
    if let_go:
        K._ask(panel, dev, "compensation", float(v))
    ms = None if t.exposure is None else t.exposure / 1000.0
    v, let_go = K._slider_row(panel, "exposure", "integration time, ms: " + K.HOLD_TIP, "exposure", st, ms,
                              EXPOSURE_MIN, EXPOSURE_MAX, "%.1f ms", whole=False,
                              ident="kinect.exposure", why=why("exposure"))
    if let_go:
        K._ask(panel, dev, "exposure", float(v))
    v, let_go = K._slider_row(panel, "gain", "analog gain: " + K.HOLD_TIP, "gain", st, t.gain,
                              GAIN_MIN, GAIN_MAX, "%.2f×", whole=False,
                              ident="kinect.gain", why=why("gain"))
    if let_go:
        K._ask(panel, dev, "gain", float(v))
