"""The people tracker: everyone a 2D body-pose model finds in a depth
sensor's picture, lifted to 3D and kept by identity (`people`), off the
frame thread, beside the device.

A Kinect owns one `PeopleTracker` beside its body tracker and hands it,
while asked, each depth picture with the picture aligned with it that the
people are found on (`offer`): the Kinect v2's infrared, the 360's colour or
infrared, whichever it shows. The tracker

- runs only while something has asked for the people lately (`want`,
  within `WANT_S`): unasked, an offer is dropped at once and the model is
  never run;
- never blocks the device: `offer` keeps a reference to the newest picture
  (latest wins, a replaced one counted in `drops`), and its thread hands the
  newest to the pose model when the last is done;
- runs the model on its own **thread**, not a process: the model's call is
  native and leaves Python's interpreter lock free while it runs, and the
  rest (the lift, the identity, the filter) is about a fifth of a
  millisecond of numpy a frame;
- publishes everyone kept as a tuple of `people.Person` by one reference
  swap (`people`), read lock-free by any thread;
- cuts the picture by its depth first (`people.cut_picture`, while
  `settings.cut`): the model sees only what lies within the sensor's near
  and the cut's far (`settings.cut_far`, else the sensor's far); the lift
  reads the whole depth. The picture the model last saw is `given`;
- catches an error into `error` and goes on; a model that cannot open (not
  macOS, no pyobjc) is said there and tried again on the next ask;
- forgets everyone after `FORGET_S` unasked.

**The pose model** is a backend with `open()`, `run(picture) → [Pose]` and
`close()`, all called on the tracker's thread; `open` imports its library,
so importing the app needs none of it. `VisionPose` is Apple Vision's
`VNDetectHumanBodyPoseRequest` (2D, nineteen joints, any number of people):

- the picture goes in as a `CVPixelBuffer` from a pool, filled through its
  locked base address: one byte a pixel for grey (infrared), BGRA for
  colour;
- one `VNSequenceRequestHandler` and one request for the backend's life;
- the request is put on the **Neural Engine** by name. Vision keeps a
  request kind on the CPU for the rest of the process once any request of
  that kind was put there, so the device is chosen explicitly rather than
  left to the default (`device` says which it got);
- every run is under its own `objc.autorelease_pool`: the thread is
  Python's, with no pool of its own, and without one each run's
  autoreleased objects live for the process's life.

`pick_backend()` is `VisionPose` on macOS with Vision importable, else the
reason there is none (a string, said as the tracker's error)."""

from __future__ import annotations

import collections
import importlib.util
import sys
import threading
import time
from typing import Any, Protocol

import numpy as np

from . import people

WANT_S = 2.0          # people asked for this lately are found
FORGET_S = 5.0        # unasked this long, everyone is forgotten
CLOSE_S = 1.0         # close() waits this long for the thread
RATE_SPAN = 2.0       # seconds of runs the said rate covers

# Vision's joint names (`VNHumanBodyPoseObservationJointName…`), in `people.POSE_JOINTS` order
VISION_JOINTS = ("Nose", "LeftEye", "RightEye", "LeftEar", "RightEar", "Neck",
                 "LeftShoulder", "RightShoulder", "LeftElbow", "RightElbow",
                 "LeftWrist", "RightWrist", "Root", "LeftHip", "RightHip",
                 "LeftKnee", "RightKnee", "LeftAnkle", "RightAnkle")
# (a compute device's class name, its words), in the order the request is put on one
COMPUTE = (("NeuralEngine", "Neural Engine"), ("GPUCompute", "GPU"), ("CPUCompute", "CPU"))
NO_VISION = "finding people needs Apple Vision (macOS, pyobjc's Vision)"


class Backend(Protocol):
    name: str
    device: str

    def open(self) -> None: ...
    def run(self, picture: np.ndarray) -> list[people.Pose]: ...
    def close(self) -> None: ...


class VisionPose:
    """Apple Vision's 2D body pose (see the module)."""

    name = "Vision"

    def __init__(self) -> None:
        self.device = ""
        self._vision: Any = None
        self._quartz: Any = None
        self._pool_ctx: Any = None
        self._req: Any = None
        self._handler: Any = None
        self._keys: tuple = ()
        self._pools: dict[tuple[int, int, int], Any] = {}

    def open(self) -> None:
        import objc
        import Quartz
        import Vision

        self._vision, self._quartz, self._pool_ctx = Vision, Quartz, objc.autorelease_pool
        v = self._vision
        with self._pool_ctx():
            req = v.VNDetectHumanBodyPoseRequest.alloc().initWithCompletionHandler_(None)
            req.setRevision_(v.VNDetectHumanBodyPoseRequestRevision1)
            self.device = self._neural_engine(req)
            self._req = req
            self._handler = v.VNSequenceRequestHandler.alloc().init()
            self._keys = tuple(getattr(v, f"VNHumanBodyPoseObservationJointName{n}")
                               for n in VISION_JOINTS)

    def _neural_engine(self, req) -> str:
        """The request put by name on the Neural Engine, else the GPU, else
        the CPU (`COMPUTE`): the words for what it runs on."""
        v = self._vision
        stage = v.VNComputeStageMain
        try:
            devices, _err = req.supportedComputeStageDevicesAndReturnError_(None)
            offered = list((devices or {}).get(stage, ()))
            for mark, words in COMPUTE:
                for dev in offered:
                    if mark in str(dev):
                        req.setComputeDevice_forComputeStage_(dev, stage)
                        return words
        except Exception as e:  # noqa: BLE001 — an older Vision: its default device, said
            return f"default ({type(e).__name__})"
        return "default"

    def _buffer(self, picture: np.ndarray):
        """A pooled pixel buffer holding `picture` (H×W grey, or H×W×3 RGB)."""
        q = self._quartz
        h, w = picture.shape[:2]
        grey = picture.ndim == 2
        fmt = q.kCVPixelFormatType_OneComponent8 if grey else q.kCVPixelFormatType_32BGRA
        pool = self._pools.get((w, h, fmt))
        if pool is None:
            attrs = {q.kCVPixelBufferWidthKey: w, q.kCVPixelBufferHeightKey: h,
                     q.kCVPixelBufferPixelFormatTypeKey: fmt,
                     q.kCVPixelBufferIOSurfacePropertiesKey: {}}
            err, pool = q.CVPixelBufferPoolCreate(None, None, attrs, None)
            if err:
                raise RuntimeError(f"CVPixelBufferPoolCreate said {err}")
            self._pools[(w, h, fmt)] = pool
        err, pb = q.CVPixelBufferPoolCreatePixelBuffer(None, pool, None)
        if err:
            raise RuntimeError(f"CVPixelBufferPoolCreatePixelBuffer said {err}")
        q.CVPixelBufferLockBaseAddress(pb, 0)
        try:
            bpr = q.CVPixelBufferGetBytesPerRow(pb)
            dst = np.frombuffer(q.CVPixelBufferGetBaseAddress(pb).as_buffer(bpr * h),
                                np.uint8).reshape(h, bpr)
            if grey:
                dst[:, :w] = picture
            else:
                px = dst[:, :w * 4].reshape(h, w, 4)
                px[..., 0], px[..., 1], px[..., 2] = picture[..., 2], picture[..., 1], picture[..., 0]
                px[..., 3] = 255
        finally:
            q.CVPixelBufferUnlockBaseAddress(pb, 0)
        return pb

    def run(self, picture: np.ndarray) -> list[people.Pose]:
        with self._pool_ctx():
            return self._run_pooled(picture)

    def _run_pooled(self, picture: np.ndarray) -> list[people.Pose]:
        v = self._vision
        ok, err = self._handler.performRequests_onCVPixelBuffer_error_(
            [self._req], self._buffer(picture), None)
        if not ok:
            raise RuntimeError(f"Vision: {err}")
        out: list[people.Pose] = []
        for obs in self._req.results() or ():
            pts, _err = obs.recognizedPointsForJointsGroupName_error_(
                v.VNHumanBodyPoseObservationJointsGroupNameAll, None)
            xy = np.full((people.NP, 2), np.nan)
            conf = np.zeros(people.NP)
            for i, key in enumerate(self._keys):
                p = pts.get(key) if pts is not None else None
                if p is None:
                    continue
                c = float(p.confidence())
                if c > 0:
                    xy[i] = (float(p.x()), float(p.y()))
                    conf[i] = c
            out.append(people.Pose(xy, conf))
        return out

    def close(self) -> None:
        self._req = self._handler = None
        self._pools = {}


def pick_backend() -> Backend | str:
    """Apple Vision where it can run, else why not."""
    if sys.platform != "darwin" or importlib.util.find_spec("Vision") is None:
        return NO_VISION
    return VisionPose()


class PeopleTracker:
    """Everyone in a depth sensor's picture, found off the frame thread (see
    the module). `backend` makes the pose model (or says why there is none);
    `clock` is the monotonic clock `want` and `offer` are timed by; `start`
    False leaves the thread unstarted (a test runs `step_once`)."""

    def __init__(self, name: str = "people", *, backend=pick_backend,
                 clock=time.monotonic, start: bool = True):
        self.name = name
        self.settings = people.Settings()
        self.people: tuple[people.Person, ...] = ()
        self.error = ""
        self.said = ""                  # why nothing is offered (the device's word), "" when it is
        self.drops = 0
        self.runs = 0
        self.found = 0                  # people the model found in the last picture, before the filter
        self.ms = 0.0                   # the model's last run, milliseconds
        self.cut_ms = 0.0               # the last cut by the depth, milliseconds (0: not cut)
        self.given: tuple[np.ndarray, int] | None = None   # the last picture the model saw, its frame
        self.device = ""                # what the model runs on
        self._make = backend
        self._model: Backend | None = None
        self._tracks = people.Tracks(self.settings)
        self._clock = clock
        self._asked = float("-inf")
        self._pending: tuple | None = None
        self._forget = False
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._times: collections.deque = collections.deque(maxlen=240)
        self._thread = threading.Thread(target=self._run, name=f"people-{name}", daemon=True)
        self._started = False
        self._start = start

    # ---- any thread ----

    def want(self) -> None:
        """Something needs the people now: find them in the pictures offered
        for the next `WANT_S`."""
        self._asked = self._clock()
        if self._start and not self._started and not self._stop.is_set():
            with self._cv:              # the pane's thread and the device's both ask
                if self._started:
                    return
                self._started = True
            self._thread.start()

    @property
    def wanted(self) -> bool:
        """Whether the people were asked for within `WANT_S`."""
        return self._clock() - self._asked < WANT_S

    def offer(self, picture: np.ndarray, depth: np.ndarray, t: float, frame: int, *,
              look: people.Look, near: float, far: float) -> None:
        """A picture to find people on (H×W grey or H×W×3 RGB, rows top first)
        and the depth picture aligned with it (H×W uint16 mm), made at `t` as
        frame id `frame`, with how the depth makes the cloud (`look`) and the
        sensor's `near` and `far`. Never waits; ignored when not `wanted`.
        The arrays are kept, not copied: they must not change after."""
        if not self.wanted or self._stop.is_set():
            return
        self.said = ""
        job = (picture, depth, float(t), int(frame), look, float(near), float(far))
        with self._cv:
            if self._pending is not None:
                self.drops += 1
            self._pending = job
            self._cv.notify()

    def unoffered(self, why: str) -> None:
        """The device has no picture to offer, and says why."""
        self.said = why

    @property
    def rate(self) -> float:
        """Pictures a second over the last `RATE_SPAN`."""
        now = self._clock()
        ts = [t for t in self._times if now - t <= RATE_SPAN]
        return (len(ts) - 1) / (ts[-1] - ts[0]) if len(ts) > 1 and ts[-1] > ts[0] else 0.0

    def reset(self) -> None:
        """Forget everyone: the next picture's people get new ids."""
        self._forget = True

    def close(self) -> None:
        """The thread stopped and waited for (within `CLOSE_S`); the model is
        closed on it."""
        self._stop.set()
        with self._cv:
            self._cv.notify()
        if self._started:
            self._thread.join(CLOSE_S)
        else:
            self._close_model()
        self.people = ()

    # ---- the tracker's thread ----

    def _open_model(self) -> Backend | None:
        if self._model is not None:
            return self._model
        made = self._make()
        if isinstance(made, str):
            self.error = made
            return None
        made.open()
        self._model = made
        self.device = getattr(made, "device", "")
        return made

    def _close_model(self) -> None:
        m, self._model = self._model, None
        if m is not None:
            m.close()

    def step_once(self, job: tuple) -> tuple[people.Person, ...]:
        """Find, lift and track the people of one offered picture, and
        publish them."""
        if self._forget:
            self._forget = False
            self._tracks.reset()
        model = self._open_model()
        if model is None:
            self.people = ()
            return self.people
        picture, depth, t, frame, look, near, far = job
        s = self.settings
        t0 = time.perf_counter()
        if s.cut:
            cut_far = far if s.cut_far is None else float(s.cut_far)
            picture = people.cut_picture(picture, depth, near, cut_far, s.kernel,
                                         people.cut_fill(picture, s.fill))
            self.cut_ms = (time.perf_counter() - t0) * 1000.0
        else:
            self.cut_ms = 0.0
        self.given = (picture, int(frame))
        t0 = time.perf_counter()
        poses = model.run(picture)
        self.ms = (time.perf_counter() - t0) * 1000.0
        self.found = len(poses)
        self._tracks.s = self.settings
        lifted = people.lift(poses, depth, look, near, far, self.settings)
        self.people = self._tracks.step(lifted, t, frame, bool(look.mirror))
        self.runs += 1
        self._times.append(self._clock())
        return self.people

    def _run(self) -> None:
        try:
            while not self._stop.is_set():
                with self._cv:
                    while self._pending is None and not self._stop.is_set():
                        idle = not self._cv.wait(timeout=WANT_S) and not self.wanted
                        if idle and self._clock() - self._asked > FORGET_S:
                            self.people = ()
                            self._forget = True
                    if self._stop.is_set():
                        return
                    job, self._pending = self._pending, None
                if job is None:
                    continue
                try:
                    self.step_once(job)
                    if self._model is not None:
                        self.error = ""
                except Exception as e:  # noqa: BLE001 — the tracker outlives a bad picture
                    self.error = f"{type(e).__name__}: {e}"[:160]
                    self._forget = True
        finally:
            self._close_model()


def new_tracker(old: PeopleTracker | None, name: str) -> PeopleTracker:
    """A fresh tracker for a device opening (its thread starts on the first
    ask), keeping the settings and the pose model's maker of the one it had."""
    if old is None:
        return PeopleTracker(name)
    old.close()
    t = PeopleTracker(name, backend=old._make)
    t.settings = old.settings
    return t
