"""An Xbox One Kinect (Kinect v2) as a device: a live point cloud and its
pictures, from the program that holds the sensor (`kinectsource`).

A ``kind = "kinect2"`` entry publishes ``cloud:<role>`` (`devices.PointCloud`,
drawn by the render graph's point-cloud node) and the pictures
``kinect2:<role>/depth`` (near white, far dark, no reading black), while
chosen ``kinect2:<role>/color`` or ``kinect2:<role>/ir``, and
``kinect2:<role>/people`` (the infrared as the people's pose model is given
it: cut by the depth). It has no sink channels.
With the setting `lanes` on it also feeds the first person's joints as route
lanes under the scheme ``people`` (`jointfeed`: ``people:first/r_wrist.x``), and
asks for the people for as long as it is on.

**Where the work is.** libfreenect2 turns the sensor's phase pictures into
depth in the program, which resamples every picture into the model the rest of
the app uses for a depth sensor (`kinect2wire`): square pixels of focal length fx,
centred on (W/2, H/2), as the camera sees the room. So `kinect.deproject`, the
crop (`crops`), the body fit's view (`skeleton.View`) and a recording's `view` hold
for it unchanged.

**The frame, the entry, the crop, the threads** are as `kinect.py` says for
the 360 (`KinectDevice`, which this device is with another sensor, spec and
media kind). The entry (all optional): `serial` (which sensor, "" the one at
`index`), `index` (0), `near` and `far` (metres; 0.5, 4.5), `centre` (2.0),
`step` (2: at most 54 272 points), `mirror` (true), `lanes` (false; with `lanes_x`, `lanes_y` and `lanes_reach`, the
lanes' middle and reach in metres), `colors` (false: the
video it shows from the start is the colour picture), `pipeline` ("auto":
OpenCL, then the CPU) and `filters` (true).

**People.** Beside the body fit, a `peopletrack.PeopleTracker` finds
everyone in the sensor's infrared picture while asked (`people`,
`DeviceRegistry.people`). While they are asked for, the sensor reads the
infrared with every depth picture, shown or not (`RemoteSensor.ir_wanted`): it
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

from typing import cast

import numpy as np

from . import devices, peopletrack, skeleton
from .jointfeed import JointLanes
from .kinect import KinectDevice, _rgba
from .kinect2spec import (
    FOCAL,
    H,
    Options,
    W,
    check,
    placed,
)
from .people import Person
from .people import first as first_person

PEOPLE_IR_STARTING = "the infrared starts with the next frame"


# ---------------------------------------------------------------- the device

class Kinect2Device(KinectDevice):
    """A Kinect v2 (see the module docstring): the thread, the pictures, the
    crop, the body tracker and the telemetry are `KinectDevice`'s, with this
    model's sensor, spec and media kind. `sensor` makes the thing with
    `open`, `read`, `close` and `focal`; a test passes its own."""

    # DEBT: kinect2-body-fit-tuned-on-the-360
    kind = "kinect2"
    kind_words = "Kinect v2"
    media = "kinect2"
    size = (W, H)
    focal_guess = FOCAL
    sink_channels = ()
    options_type = Options
    more_pictures = ("people",)
    schemes = feeds = ("people",)
    repeatable = True

    def __init__(self, role: str, entry: dict | None = None, ctx=None, *, io=None, sensor=None):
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
        only while the people are asked for (`RemoteSensor.ir_wanted`)."""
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
