"""An Xbox 360 Kinect as a device: a live point cloud and its
depth picture, from the program that holds the sensor (`kinectsource`).

A ``kind = "kinect"`` entry publishes ``cloud:<role>`` (`devices.PointCloud`,
drawn by the render graph's point-cloud node) and the pictures
``kinect:<role>/depth`` (near white, far dark, no reading black) and, with
`colors`, ``kinect:<role>/color``. It feeds the Router nothing.

**Where the work is.** The program gives each depth picture in millimetres
(`kinectwire`), over the channel (`kinectlink.RemoteSensor`). What is left is
`deproject`: a pinhole camera run backwards, one multiply a pixel for x and
for y, then a crop and a move into the cloud's frame. No stereo matching,
no meshing, no filtering in time.

**The frame.** Metres. The sensor looks along −z, x to the right and y up,
and `centre` metres in front of it is the origin: a nearer point has a
larger z, towards the eye. `mirror` (on by default) flips x, so a person
facing the sensor sees themselves as in a mirror. This is the sensor's
placement, so it is the entry's and no patch's; how big the cloud is drawn
is `cloud.<n>.scale`.

**The entry** (all optional): `index` (which Kinect, default 0), `near` and
`far` (metres; outside is dropped; 0.5, 4.5), `centre` (2.0), `step` (every
n-th pixel and row; 2 is at most 76 800 points), `mirror` (true), `colors`
(false: colour streams take USB bandwidth, and a dark room has none) and
`motor` (true: false leaves the motor part unopened). Index, colours and motor
are the program's to open it by; the rest is done here.

**The crop** is the on-air patch's (crop quads on the cloud node naming this
device, `crops.py`), handed over by `set_crop` (`DeviceRegistry.crop`). The
thread cuts the depth picture first, as the sensor's own "no reading"
(`crops.cut`): the cloud, the published depth picture and the body
tracker's offer are made from the cut picture, so nothing downstream sees
what a quad hides. The telemetry reads the picture as the sensor gave it,
and the radar both (`Telemetry.radar`, `radar_kept`), so the pane shows what
each quad hides.

**Threads.** One thread per device (``kinect-<role>``) opens the sensor,
waits for its pictures, makes the frames and publishes each by one
reference swap; `poll` takes the newest. The pane's wishes are `request`s, a
FIFO the thread hands to the sensor between two reads, and what it shows is
`telemetry`, a frozen snapshot the thread swaps in about four times a second.
What came of a request is known once the sensor has done it (`answers`). A
sensor that is missing, busy or stops, or whose program does, is said in
`status` and tried again every `RETRY_S`.

**Nothing moves by itself.** The motor is read on open and a few times a
second, never driven: a tilt, an LED colour or an infrared brightness is
sent only for a `request`, and a request that was waiting when the sensor
went away or the device closed is dropped, not sent to the next connection.
The entry's `near`, `far`, `centre`, `step` and `mirror` can be changed for
this run (`place`); they are never written back.

**People.** The 360 finds none: the frame loop's `_find_people` does
nothing here, and the Kinect v2 (`kinect2`) gives it its own."""

from __future__ import annotations

import contextlib
import math
import queue
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import Any

import numpy as np

from . import bodytrack, crops, devices, skeleton
from .kinectlink import RemoteSensor
from .kinectspec import (
    EXPOSURE_MAX,
    EXPOSURE_MIN,
    FOCAL,
    IR_MAX,
    IR_MIN,
    RADAR_COLS,
    Fault,
    H,
    Options,
    W,
    check,
    placed,
)
from .media.frame import MediaFrame
from .media.live import SharedSource

RETRY_S = 2.0        # a sensor that would not open, or stopped, is tried again after this long
STALL_S = 5.0        # no depth frame for this long: closed and opened again
JOIN_S = 2.0         # closing waits this long for the thread

STATS_S = 0.25       # the telemetry is made this often at most
RADAR_BAND = 60          # …in the rows this far above and below the optical axis: a slice, not the floor or the ceiling
WATCH_S = 2.0            # the pane's measures are made only while it has looked this lately
REQUESTS_PER_READ = 8    # requests served between two reads: the events keep being pumped
# the sink channels, `<role>:<k>`: a saved row names the number, so this list is append-only
SINK_CHANNELS = (("ir", "infrared brightness"), ("exposure", "exposure time"))
SINK_S = 0.2         # a sink's value is sent at most this often, and only when it changed
_FAR_GREY, _NEAR_GREY = 40, 255     # the depth picture's shades at `far` and at `near`




def deproject(depth: np.ndarray, focal: float, o: Options,
              rgb: np.ndarray | None = None) -> tuple[np.ndarray, np.ndarray | None]:
    """A depth picture (H×W uint16 millimetres, 0 no reading) as N×3 float32
    points in the cloud's frame, and their N×3 colours from `rgb` (H×W×3
    uint8, aligned to the depth) or None. `focal` is the camera's focal
    length in pixels of the full picture, square pixels, centred on (W/2,
    H/2), which is libfreenect's own model (`freenect_camera_to_world`)."""
    h, w = depth.shape
    s = o.step
    d = depth[::s, ::s].astype(np.float32) * np.float32(0.001)
    keep = (d > 0.0) & (d >= o.near) & (d <= o.far)
    rows, cols = np.nonzero(keep)
    z = d[rows, cols]
    k = z / np.float32(focal)
    x = (cols.astype(np.float32) * s - w / 2) * k
    pts = np.empty((len(z), 3), np.float32)
    pts[:, 0] = -x if o.mirror else x
    pts[:, 1] = (h / 2 - rows.astype(np.float32) * s) * k     # picture rows run down
    pts[:, 2] = o.centre - z
    if rgb is None:
        return pts, None
    return pts, rgb[::s, ::s][rows, cols].astype(np.float32) / np.float32(255.0)


def radar_profile(depth: np.ndarray) -> tuple[int, ...]:
    """The radar's data, straight from the sensor's millimetres: the nearest
    reading in each of `RADAR_COLS` columns (every `w // RADAR_COLS`-th), over
    the `RADAR_BAND` rows either side of the optical axis; 0 where a column
    read nothing. About 10 000 pixels and no trigonometry: the pane turns a
    column and its depth into a point (lateral = (x − W/2) · z / focal,
    forward = z). Left to right in the picture's own order; the pane mirrors
    as `deproject` does."""
    h, w = depth.shape
    step = w // RADAR_COLS
    band = depth[h // 2 - RADAR_BAND:h // 2 + RADAR_BAND, step // 2::step][:, :RADAR_COLS]
    near = np.where(band == 0, np.uint16(65535), band).min(axis=0)
    return tuple(int(v) if v != 65535 else 0 for v in near)


def depth_picture(depth: np.ndarray, o: Options) -> np.ndarray:
    """The depth as H×W×4 uint8: `near` white, `far` dark grey, nothing read
    (or outside them) black; mirrored as the cloud is."""
    d = depth.astype(np.float32) * np.float32(0.001)
    keep = (d > 0.0) & (d >= o.near) & (d <= o.far)
    t = (o.far - d) / (o.far - o.near)
    g = np.where(keep, _FAR_GREY + (_NEAR_GREY - _FAR_GREY) * t + 0.5, 0.0).astype(np.uint8)
    return _rgba(g[:, :, None], o)


def _rgba(rgb: np.ndarray, o: Options) -> np.ndarray:
    """A video picture as RGBA, mirrored as the cloud is: H×W×3 colour, or
    H×W infrared (8-bit grey)."""
    if rgb.ndim == 2:
        rgb = rgb[:, :, None]
    out = np.full((*rgb.shape[:2], 4), 255, np.uint8)
    out[..., :3] = rgb[:, ::-1] if o.mirror else rgb
    return out


def sink_value(kind: str, u: float) -> int:
    """A sink reading u (0–1) as the setting it drives: the infrared brightness
    1–50 or the exposure in µs, the ends of `IR_MIN`…`IR_MAX` and
    `EXPOSURE_MIN`…`EXPOSURE_MAX`."""
    u = min(max(float(u), 0.0), 1.0) if math.isfinite(u) else 0.0
    lo, hi = (IR_MIN, IR_MAX) if kind == "ir" else (EXPOSURE_MIN, EXPOSURE_MAX)
    return round(lo + u * (hi - lo))


# ---------------------------------------------------------------- the device

@dataclass(frozen=True)
class Telemetry:
    """What the pane reads of a Kinect: one frozen snapshot, made on the
    device's thread and swapped in whole, so a reader needs no lock. The
    counts are since the device opened and go on across reconnects."""

    seq: int = 0
    live: bool = False
    model: str = ""
    depth_fps: float = 0.0
    video_fps: float = 0.0
    frames: int = 0                  # depth frames made
    video_frames: int = 0
    restarts: int = 0                # streams started again, by `_wake`, by hand, or by a change of video
    reconnects: int = 0
    share: float | None = None       # of the depth pixels, the share that read something
    nearest: float | None = None     # metres, of the pixels read
    median: float | None = None
    points: int = 0
    tilt: float | None = None        # degrees, as the motor says
    tilt_status: str = ""            # stopped / moving / limit
    accel: tuple[float, float, float] | None = None      # m/s²
    motor_why: str = ""              # "": the motor answers; else why it does not
    led: str = ""                    # the last colour sent, "" none yet
    target: float | None = None      # the last tilt sent
    ir: int | None = None
    exposure: int | None = None      # µs
    flags: dict = field(default_factory=dict)    # what was last sent (libfreenect reads none back)
    video: str = "off"
    log: str = ""                    # libfreenect's last line
    said: str = ""                   # the last request's outcome
    can: dict = field(default_factory=dict)      # control → why not ("" it can)
    focal: float = FOCAL             # the depth camera's, pixels (the radar's fan)
    size: tuple = (W, H)             # the depth picture's width and height, pixels
    gain: float | None = None        # the colour camera's analog gain, where it says
    radar: tuple | None = None       # `radar_profile` of the last measure, mm a column (None until measured)
    radar_kept: tuple | None = None  # …of the cropped picture (None: no crop, every reading kept)


class Picture(SharedSource):
    """One of the sensor's pictures as a media source: the device's thread
    fills it while a channel holds it."""

    def __init__(self, sid: str, clock=time.monotonic, kind: str = "kinect"):
        super().__init__(sid, kind=kind, clock=clock)
        self._n = 0

    def put(self, px: np.ndarray) -> None:
        self._n += 1
        self._publish(MediaFrame(px, self.clock(), self._n))


class KinectDevice(devices.Base):
    """A Kinect (see the module docstring). `sensor` makes the thing with
    `open`, `read`, `close` and `focal` (and, to be steered, `apply`, `answers`,
    `poll` and `info`): the program's end (`_remote`), or a test's own.

    What is the model's and not the thread's is on the class: the kind and
    the media kind of its pictures, the depth picture's size, a focal length
    to start from, its sink channels, its entry's `Options`, and how a
    request and a placement are checked. `kinect2.Kinect2Device` is another
    model by these alone."""

    kind = "kinect"
    kind_words = "Kinect"
    join_s = JOIN_S                     # how long a close waits for the device's thread
    media = "kinect"                    # its pictures' media kind: ``<media>:<role>/depth``
    more_pictures: tuple[str, ...] = ()  # pictures of its own beside the depth and the video
    size = (W, H)                       # the full depth picture, pixels
    focal_guess = FOCAL                 # until the sensor says
    sink_channels = SINK_CHANNELS
    options_type = Options

    @staticmethod
    def check_request(kind: str, value) -> tuple[object, str]:
        """A request's value made right, or why it is refused (`kinectspec.check`)."""
        return check(kind, value)

    @staticmethod
    def check_place(o, changes: dict):
        """`o` placed by `changes`, or why not (`kinectspec.placed`)."""
        return placed(o, changes)

    def __init__(self, role: str, entry: dict | None = None,
                 ctx: devices.Context | None = None, *, io=None, sensor: Callable[..., Any] | None = None):
        super().__init__(role, entry, ctx, io=io)
        self._make = sensor or self._remote
        self.cloud: devices.PointCloud | None = None
        self._fresh: tuple | None = None       # the thread's newest frame, not yet polled
        self._pictures: dict[str, Picture] = {}
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self._requests: queue.SimpleQueue = queue.SimpleQueue()
        self._fault = ""
        self._live = False
        self._fps = 0.0
        self._shown: np.ndarray | None = None     # the video picture published last
        self._o = self.options_type()              # this run's: the entry's, and what `place` changed
        self._crop: tuple[crops.CropQuad, ...] = ()   # the on-air patch's (`set_crop`)
        self._tele = Telemetry()
        self.tracker: bodytrack.BodyTracker | None = None
        self._reset_counts()

    def _remote(self, o: Any) -> RemoteSensor:
        """The sensor the options name, as its program has it."""
        return RemoteSensor(lambda: self._link(o), o)

    def _link(self, o: Any) -> Any:
        """Its source (`sources.Link`): by its serial number, else its place among its kind at its computer."""
        hub = self.ctx.sources
        if hub is None:
            return None
        serial = getattr(o, "serial", "")
        links = [x for x in hub.units(self.kind) if x.machine == o.at and (not serial or x.unit == serial)]
        place = 0 if serial else o.index
        return links[place] if place < len(links) else None

    def _reset_counts(self) -> None:
        self._driven: frozenset[str] = frozenset()
        self._confirmed: dict[str, int] = {}    # a setting's value the sensor took (the thread's)
        self._tried: dict[str, float] = {}      # when a sink last asked for it
        self._made_n = 0
        self._carry = {"video": 0, "restarts": 0, "reconnects": 0}
        self._pub = 0.0
        self._win: tuple[float, int, int] | None = None
        self._rates = (0.0, 0.0)
        self._measured = 0.0
        self._points = 0
        self._radar: tuple | None = None
        self._radar_kept: tuple | None = None
        self._watched = float("-inf")
        self._focal = self.focal_guess
        self._look: tuple[float | None, float | None, float | None] = (None, None, None)
        self._said = ""

    def open(self) -> None:
        """The entry checked and the thread started; nothing here waits."""
        o = self._o = self.options_type.of(self.entry)
        names = (("depth", o.video) if o.video != "off" else ("depth",)) + self.more_pictures
        self._pictures = {sid: Picture(sid, kind=self.media)
                          for sid in (f"{self.media}:{self.role}/{n}" for n in names)}
        self._fault, self._live, self.cloud, self._fresh, self._fps = "", False, None, None, 0.0
        self._reset_counts()
        self._tele = Telemetry(focal=self.focal_guess, size=self.size)
        self._new_trackers()
        prev, self._stop = self._thread, threading.Event()
        q = self._requests = queue.SimpleQueue()
        self._thread = threading.Thread(target=self._run, args=(o, self._stop, prev, q),
                                        name=f"{self.kind}-{self.role}", daemon=True)
        self._thread.start()

    @property
    def status(self) -> str:
        if self.error:
            return f"error: {self.error}"
        if self._fault:
            return f"error: {self._fault}"
        return "connected" if self._live else "lost"

    @property
    def last(self) -> str:
        c = self.cloud
        return f"{c.n} points  ·  {self._fps:.0f} fps" if c is not None else ""

    @property
    def sources(self) -> tuple[devices.Port, ...]:
        return (devices.Port(self.role, "point cloud", kind="cloud",
                             scheme=devices.CLOUD_SCHEME),)

    def media_sources(self) -> dict[str, Picture]:
        return self._pictures

    @property
    def sinks(self) -> tuple[devices.Port, ...]:
        """What a route can drive: the infrared brightness and the exposure
        time, as sink ports ``<role>:<k>``. The tilt, the LED and the streams are the
        pane's alone: a motor is not for a modulator to move."""
        return tuple(devices.Port(str(k), label, group="camera", scheme=self.role)
                     for k, (_, label) in enumerate(self.sink_channels))

    @property
    def driven(self) -> frozenset[str]:
        """The settings a sink row drives now (`SINK_CHANNELS` keys): the pane shows
        them as the route's, not its own."""
        return self._driven

    def send(self, reg, analyzer) -> None:
        """After `reg.apply`: each sink row's reading as a request, when it moved and
        no more often than `SINK_S`. With no row on a channel nothing is sent, so the
        pane's slider stays the only hand on it. A request refused (no sensor, auto
        exposure on) is tried again, and said in the telemetry."""
        chans = self.sink_channels
        if not chans:
            return
        rows = getattr(self.table, "sinks", None)
        vals: dict[int, float] = {}
        if rows is not None:
            from .routing import sink_values
            vals = sink_values(rows(self.role), reg, analyzer)
        self._driven = frozenset(chans[k][0] for k in vals if 0 <= k < len(chans))
        now = time.monotonic()
        for kind in (c for c, _ in chans if c not in self._driven):
            self._confirmed.pop(kind, None)     # a row that stopped driving it: back on the route, it is sent again
            self._tried.pop(kind, None)
        for k, u in vals.items():
            if not 0 <= k < len(chans):
                continue
            kind = chans[k][0]
            v = sink_value(kind, u)
            # asked again until the sensor has TAKEN it (a refusal is not that: auto exposure on, no sensor),
            # and not before `SINK_S` after the last ask
            if self._confirmed.get(kind) == v or now - self._tried.get(kind, -1e9) < SINK_S:
                continue
            self._tried[kind] = now
            self.request(kind, v)

    @property
    def body(self) -> skeleton.Body | None:
        """The newest body fitted to this Kinect's cloud (`bodytrack`), or None."""
        return None if self.tracker is None else self.tracker.body

    def _new_trackers(self) -> None:
        """The trackers that read this sensor's frames, made again before its
        thread starts (each keeps its settings): the body fit's."""
        self.tracker = devices._new_tracker(self.tracker, f"{self.kind}-{self.role}")

    def _close_trackers(self) -> None:
        if self.tracker is not None:
            self.tracker.close()

    def _find_people(self, s, rgb: np.ndarray | None, depth: np.ndarray, t: float, n: int,
                     view: skeleton.View, o: Options) -> None:
        """Offer a frame to the people tracker, on the device's thread. The
        360 finds no people: nothing."""

    @property
    def telemetry(self) -> Telemetry:
        """The newest snapshot (any thread)."""
        return self._tele

    @property
    def options(self) -> Options:
        """This run's settings: the entry's, with what `place` changed."""
        return self._o

    def place(self, **changes) -> str:
        """Change the entry's `near`, `far`, `centre`, `step` or `mirror` for
        this run (`placed`): "" when it took, else why not. Nothing is
        written: the entry is detection's, over this Mac's device settings
        (`devicesettings.settings`), which `place` leaves alone, so opening
        the device again starts from the entry."""
        o, why = self.check_place(self._o, changes)
        if o is not None:
            self._o = o
        return why

    @property
    def crop(self) -> tuple[crops.CropQuad, ...]:
        """The crop quads the thread cuts the depth with: the on-air patch's."""
        return self._crop

    def set_crop(self, quads) -> None:
        """The on-air patch's crop quads for this device (none: no crop), taken
        by the thread on its next frame by one reference swap."""
        self._crop = tuple(quads)

    def request(self, kind: str, value=None) -> str:
        """Ask the thread for something (`check` says what): "" when it is
        queued, else why not. The thread serves requests in the order asked,
        between two reads; the outcome is `telemetry.said`. Asked of no
        connected sensor, it is refused, and what was waiting when a sensor
        went away is dropped, never sent to the next one."""
        v, why = self.check_request(kind, value)
        if why:
            return why
        if self._thread is None or self._stop.is_set() or not self._live:
            return "no Kinect is connected"
        self._requests.put((kind, v))
        return ""

    def poll(self, dt: float, now: float) -> None:
        fresh = self._fresh
        if fresh is None:
            self.cloud = None        # a lost sensor leaves no frozen person behind
        elif self.cloud is None or self.cloud.frame != fresh[0]:
            n, pts, cols = fresh
            self.cloud = devices.PointCloud(pts, now, n, cols)

    def close(self) -> None:
        """The thread stopped and waited for within `join_s`: a sensor left
        streaming may need its power pulled. Requests still waiting are
        dropped."""
        self._stop.set()
        t = self._thread
        if t is not None:
            t.join(self.join_s)
            if not t.is_alive():
                self._thread = None
        self._drop(self._requests)
        self._live, self.cloud, self._fresh, self._pictures = False, None, None, {}
        self._tele = replace(self._tele, live=False, depth_fps=0.0, video_fps=0.0, can={})
        self._close_trackers()
        super().close()

    # -- the thread ----------------------------------------------------------

    def _run(self, o: Options, stop: threading.Event, prev: threading.Thread | None,
             q: queue.SimpleQueue) -> None:
        if prev is not None:
            prev.join()              # the last connection lets go before this one opens
        n = 0                        # counts on across reconnects
        first = True
        while not stop.is_set():
            self._drop(q)            # nothing asked of a sensor now gone is sent to this one
            s = self._make(self._o)
            if not first:
                self._carry["reconnects"] += 1
            first = False
            try:
                s.open()
                for depth, rgb in self._frames(s, stop, q):
                    self._made(n, s, self._o, depth, rgb)
                    n += 1
                    self._made_n = n
            except Exception as e:  # noqa: BLE001 — said on the SYSTEM page, tried again
                if not stop.is_set():
                    self._fault = str(e) if isinstance(e, Fault) else f"{type(e).__name__}: {e}"
                    self._live, self._fresh = False, None
            finally:
                self._lost(s)
                with contextlib.suppress(Exception):
                    s.close()
            self._drop(q)
            stop.wait(RETRY_S)

    def _drop(self, q: queue.SimpleQueue) -> None:
        while True:
            try:
                q.get_nowait()
            except queue.Empty:
                return

    def _lost(self, s) -> None:
        """A sensor is done: its counts are carried on, and the pane sees
        nothing live of it."""
        info = s.info() if hasattr(s, "info") else {}
        self._carry["video"] += info.get("frames", {}).get("video", 0)
        self._carry["restarts"] += info.get("restarts", 0)
        self._win = None
        self._confirmed.clear()                 # a sensor that comes back has its defaults
        self._tele = replace(self._tele, live=False, depth_fps=0.0, video_fps=0.0, tilt=None,
                             tilt_status="", accel=None, can={}, seq=self._tele.seq + 1)

    def _frames(self, s, stop: threading.Event, q: queue.SimpleQueue):
        heard = since = time.monotonic()
        count = 0
        while not stop.is_set():
            self._serve(s, stop, q)
            got = s.read()
            t = time.monotonic()
            self._publish(s, t)
            if got is None:
                if getattr(s, "opening", False):
                    heard = t                   # (a Kinect v2 takes seconds to open)
                if t - heard > STALL_S:
                    raise Fault("the Kinect stopped sending")
                continue
            heard = t
            count += 1
            if t - since >= 1.0:
                self._fps, count, since = count / (t - since), 0, t
            if not stop.is_set():
                yield got

    def _serve(self, s, stop: threading.Event, q: queue.SimpleQueue) -> None:
        """The requests waiting, in order, a few at a time. One that fails is
        said and the rest go on; a fault is the sensor's, and ends this
        connection. A close drops what is left. What an `apply` gives None for is
        heard of later, in the sensor's `answers`."""
        for _ in range(REQUESTS_PER_READ):
            if stop.is_set():
                return
            try:
                kind, value = q.get_nowait()
            except queue.Empty:
                break
            apply = getattr(s, "apply", None)
            try:
                said = f"{kind}: this sensor takes no requests" if apply is None else apply(kind, value)
            except Fault:
                raise
            except Exception as e:  # noqa: BLE001 — a request that failed is said, not fatal
                said = f"{kind}: {type(e).__name__}: {e}"
            if said is not None:
                self._came(s, kind, value, said)
        for kind, value, said in s.answers() if hasattr(s, "answers") else ():
            self._came(s, kind, value, said)

    def _came(self, s, kind: str, value, said: str) -> None:
        """What came of a request: `said` is why it was not done, "" where it was."""
        self._said = said or f"sent {kind}{'' if value is None else f' {value}'}"
        if not said and kind in dict(self.sink_channels) and value is not None:
            self._confirmed[kind] = int(value)      # the sensor took it (a manual one too)
        if kind == "video" and not said:
            self._video_began(s)
        self._publish(s, time.monotonic(), force=True)

    def _video_began(self, s) -> None:
        """A video stream was chosen: this run's options follow the sensor's,
        and a picture to hold exists for it."""
        o = getattr(s, "o", None)
        if o is None:
            return
        self._o = replace(self._o, colors=o.colors, infrared=o.infrared)
        self._shown = None
        pics = self._pictures
        want = {"color": "color", "ir": "ir"}.get(o.video)
        sid = f"{self.media}:{self.role}/{want}"
        if want and sid not in pics:
            self._pictures = {**pics, sid: Picture(sid, kind=self.media)}

    def _publish(self, s, t: float, force: bool = False) -> None:
        """The telemetry, at most every `STATS_S` (and at once after a request)."""
        if not force and t - self._pub < STATS_S:
            return
        self._pub = t
        poll = getattr(s, "poll", None)
        if poll is not None:
            poll(t)
        info = s.info() if hasattr(s, "info") else {}
        video = info.get("frames", {}).get("video", 0)
        win = self._win
        if win is None:
            self._win = (t, self._made_n, video)
        elif t - win[0] >= 1.0:
            dt = t - win[0]
            self._rates = ((self._made_n - win[1]) / dt, (video - win[2]) / dt)
            self._win = (t, self._made_n, video)
        near, med, share = self._look
        self._tele = Telemetry(
            seq=self._tele.seq + 1, live=self._live, model=info.get("model", ""),
            depth_fps=self._rates[0], video_fps=self._rates[1], frames=self._made_n,
            video_frames=self._carry["video"] + video,
            restarts=self._carry["restarts"] + info.get("restarts", 0),
            reconnects=self._carry["reconnects"], share=share, nearest=near, median=med,
            points=self._points, tilt=info.get("tilt"), tilt_status=info.get("tilt_status", ""),
            accel=info.get("accel"), motor_why=info.get("motor_why", ""), led=info.get("led", ""),
            target=info.get("target"), ir=info.get("ir"), exposure=info.get("exposure"),
            flags=info.get("flags", {}), video=info.get("video", self._o.video),
            log=info.get("log", ""), said=self._said, can=info.get("can", {}),
            focal=self._focal, size=self.size, gain=info.get("gain"), radar=self._radar,
            radar_kept=self._radar_kept)

    def watch(self) -> None:
        """The pane looked just now. The share, the nearest and median depth and
        the radar's profile are measured on the thread only while one has
        (`WATCH_S`): a Kinect nobody is looking at pays for none of it."""
        self._watched = time.monotonic()

    def _measure(self, depth: np.ndarray, focal: float | None = None,
                 cut: np.ndarray | None = None) -> None:
        """What the depth picture reads, a few times a second: the share of
        pixels with a reading, and the nearest and median of those, metres
        (a view filled by something very close reads as a share that falls),
        and the radar's profile; `cut`, the picture the crop left, its
        profile too (`Telemetry.radar_kept`)."""
        self._focal = focal if focal and focal > 0 else self.focal_guess
        self._radar = radar_profile(depth)
        self._radar_kept = None if cut is None or cut is depth else radar_profile(cut)
        read = depth[depth > 0]
        self._look = ((float(read.min()) * 0.001, float(np.median(read)) * 0.001,
                       read.size / depth.size) if read.size else (None, None, 0.0))

    def _made(self, n: int, s, o: Options, depth: np.ndarray, rgb: np.ndarray | None) -> None:
        raw, quads = depth, self._crop
        focal = float(s.focal or self.focal_guess)
        w, h = self.size
        if quads:
            lim = crops.limits(quads, focal, (depth.shape[0], depth.shape[1]), (w, h))
            depth = crops.cut(depth, lim)
        video = rgb is not None and rgb.ndim == 3
        pts, cols = deproject(depth, s.focal, o, rgb if o.colors and video else None)
        for a in (pts, cols):
            if a is not None:
                a.flags.writeable = False    # `PointCloud` takes a frozen array as it is
        self._fresh = (n, pts, cols)
        self._points = len(pts)
        t = time.monotonic()
        tr = self.tracker
        view = skeleton.View(focal, w, h, o.centre, o.mirror, o.step)
        if tr is not None and tr.wanted:
            depth.flags.writeable = False
            tr.offer(pts, t, n, depth=depth, view=view,
                     up=skeleton.up_from_accel(self._tele.accel, o.mirror))
        self._find_people(s, rgb, depth, t, n, view, o)
        if t - self._measured >= STATS_S and t - self._watched < WATCH_S:
            self._measured = t
            self._measure(raw, s.focal, depth)     # as the sensor gave it, and cropped
        for sid, pic in self._pictures.items():
            if not pic.held:
                continue
            if sid.endswith("/depth"):
                pic.put(depth_picture(depth, o))
            elif rgb is not None and rgb is not self._shown and (
                    (sid.endswith("/color") and rgb.ndim == 3)
                    or (sid.endswith("/ir") and rgb.ndim == 2)):
                # each once: `Picture.put` stamps it now, so one put again never goes stale
                self._shown = rgb
                pic.put(_rgba(rgb, o))
        self._live, self._fault = True, ""
