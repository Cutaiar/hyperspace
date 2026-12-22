"""A Kinect v2's side pane: what GRAPH shows when its device node
(``device:<role>``, an entry of kind ``kinect2``) is selected. Manual state
control and telemetry, and nothing else: nothing here drives the sensor by
itself.

It is the 360's pane (`ui_kinect`) where the two sensors are alike — the
status, the radar, the streams, the placement for this run, the patch's crop
quads, the telemetry and the body fit — with this sensor's own controls in
place of the motor, the LED colours and the infrared brightness:

- *LED*: off, on or blinking (the sensor cannot say which it shows).
- *video*: off, colour or infrared. Colour opens the sensor again (its
  stream starts only on an open); infrared costs no stream of its own.
- *colour exposure*, with colour on: automatic with a compensation (±2 EV),
  or, automatic off, a manual integration time (ms) and analog gain. Each
  slider is sent when it is let go.

**People** (the device's `people_tracker`, `peopletrack.PeopleTracker`), a
fold after the body fit's at the very end of the pane, closed until opened:
*find people* asks for everyone in the infrared while the pane is open, the
fold open or closed (a body mask following the first person asks too,
`bodymask.<n>.body`); how many were seen and kept, what the pose model runs
on and costs; each person's number, state, confidence, joints and place;
everyone seen from the front; the most kept; *cut by depth* (Vision is shown
only the infrared nearer than the cut's far, the cloud's `far` until moved;
**cloud's far** gives it back); **forget** (everyone gets new numbers). The
most kept and the cut are this run's and not saved.

Each control above is a ``request`` command through the panel's client (`surface.kinects`),
served on the device's own thread. Ids are `kinect.*`, as the 360's pane's:
one pane is drawn at a time."""

from __future__ import annotations

import numpy as np
from imgui_bundle import imgui

from . import ui
from . import ui_kinect as K
from .bodyspec import TUBES, J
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
PEOPLE_ID = "kinect.people"
PEOPLE_MAX = 12                     # the most-kept slider's top
CROWD_SPAN = 5.0                    # metres the crowd view spans across
CROWD_FLOOR = 1.2                   # metres below the sensor's axis the crowd view's bottom is
PEOPLE_TIP = ("Finds everyone in the sensor's infrared picture with Apple Vision's body pose, each "
              "joint placed by the depth under it, and keeps each person's number while they stay "
              "in view.")
CROWD_TIP = ("Everyone found, seen from the sensor and mirrored as the cloud: bright while in view, "
             "faint while they coast; each with their number and their left hand ringed.")
PEOPLE_NOT_SAVED = ("the most kept and the cut are this run's: not saved. Which body a body "
                    "mask follows is the mask's own (its body)")
CUT_FAR_MAX = 8.0                   # metres, the cut far's top (the placement's far's)
CUT_TIP = ("Vision is shown only the infrared whose depth, and every depth round it, lies between "
           "the near and the cut's far: a busy background past it is never found as a person. "
           "MEDIA's kinect2:<role>/people shows what Vision sees.")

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
    sends reach it by its role, through the device registry."""
    role = str(getattr(dev, "role", "kinect2"))
    st = K._state(panel, role)
    for key in ("compensation", "gain"):
        st.setdefault(key, None)
    st.setdefault("people", False)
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
    _led(panel, dev, t, why("led"))
    _video(panel, dev, t, st, why)
    K._streams(panel, dev, why("restart"), why("reconnect"))
    K._placement(panel, dev, st)
    K._crop(panel, dev, t, st, cloud, quads)
    K._telemetry(t, motor=False, lib="libfreenect2")
    tracker = getattr(dev, "tracker", None)
    if tracker is not None:
        K._body(panel, dev, tracker, st)
    people = getattr(dev, "people_tracker", None)
    if people is not None:
        _people(panel, dev, people, st)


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


def _people(panel, dev, pt, st: dict) -> None:
    """Everyone the pose model finds in the infrared, folded: on or off for
    the pane (asked while on, the fold open or not), how many and what it
    costs, each person, all of them from the front, and the most kept."""
    if st["people"]:
        pt.want()
    title = "people" + (f" · {len(pt.people)} kept" if st["people"] else "")
    if not K._fold(title, "people"):
        return
    changed, on = ui.checkbox("find people##kinect.people.on", bool(st["people"]))
    if changed:
        st["people"] = on
        if on:
            pt.want()
    K._tip(PEOPLE_TIP)
    ps = tuple(pt.people)
    if not pt.wanted:
        K._why("not finding: nothing asks for the people")
    elif pt.said:
        K._why(pt.said)
    else:
        K._kv("found", f"{len(ps)} kept · {pt.found} seen · {pt.device or '—'}")
        cut = f" · cut {pt.cut_ms:.2f} ms" if pt.settings.cut else ""
        K._kv("cost", f"{pt.ms:.1f} ms{cut} · {pt.rate:.0f} /s · {pt.drops} dropped")
    if pt.error:
        K._why(pt.error)
    for p in ps:
        n = int(np.isfinite(p.joints).all(axis=1).sum())
        K._kv(f"#{p.id}", f"{p.state} · {p.confidence:.0%} · {n} joints · {_where(p)}")
    _crowd(ps)
    got = K._field(panel, "people.max", "most kept", pt.settings.max_people, 1, PEOPLE_MAX,
                 "%d people", "The most people kept at once: the surest first", whole=True)
    if got.changed:
        pt.settings.max_people = int(got.value)
    _cut(panel, dev, pt.settings)
    if ui.chip("forget##kinect.people.reset"):
        pt.reset()
    K._tip("Forget everyone: the next frame's people get new numbers")
    K._why(PEOPLE_NOT_SAVED)


def _cut(panel, dev, s) -> None:
    """The cut by the depth: on or off, and its far, the cloud's until moved
    (then **cloud's far** gives it back)."""
    changed, on = ui.checkbox("cut by depth##kinect.people.cut", bool(s.cut))
    if changed:
        s.cut = on
    K._tip(CUT_TIP)
    if not s.cut:
        return
    o = dev.options
    far = float(o.far if s.cut_far is None else s.cut_far)
    label = "cut far" + (" · the cloud's" if s.cut_far is None else "")
    got = K._field(panel, "people.cut_far", label, far, o.near + 0.05, CUT_FAR_MAX, "%.2f m",
                   "Vision sees only what is nearer than this")
    if got.changed:
        s.cut_far = float(got.value)
    if s.cut_far is not None and ui.chip("cloud's far##kinect.people.cut_far_reset"):
        s.cut_far = None
    K._tip("The cut's far back to the cloud's")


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
    imgui.invisible_button(f"##{PEOPLE_ID}", imgui.ImVec2(w, K.BODY_H))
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
