"""The body tracker: one person's skeleton (`skeleton.Skeleton`) fitted on
its own thread, beside the cloud's device.

A device that publishes a cloud (a Kinect, a recording) owns one
`BodyTracker` and hands it each cloud it makes (`offer`). The tracker

- runs only while something has asked for the body lately (`want`, within
  `WANT_S`): a body mask on screen, the Kinect pane open. Unasked, an offer
  is dropped at once and the thread sleeps, so a cloud nobody fits costs
  nothing;
- never blocks the device: `offer` keeps a reference to the newest cloud
  (latest wins; one that arrives while another waits replaces it and is
  counted in `drops`), and the thread fits the newest when it is free;
- publishes each fit as a frozen `skeleton.Body` by one reference swap
  (`body`), read lock-free by any thread;
- catches a fit's error into `error` (the pane says it) and goes on;
- forgets the person after `FORGET_S` unasked, so the next ask seeds
  afresh rather than starting from a stale pose.

`fit` is the skeleton's settings (`skeleton.Fit`): the pane changes its
weights in place; the thread reads them each frame.
"""

from __future__ import annotations

import collections
import threading
import time

import numpy as np

from . import skeleton

WANT_S = 2.0          # a body asked for this lately is fitted
FORGET_S = 5.0        # unasked this long, the person is forgotten
CLOSE_S = 1.0         # close() waits this long for the thread
RATE_SPAN = 2.0       # seconds of fits the said rate covers


class BodyTracker:
    """One person's skeleton on its own thread (see the module). `clock` is
    the monotonic clock `want` and `offer` are timed by; `start` False
    leaves the thread unstarted (a test runs `step_once`)."""

    def __init__(self, name: str = "body", *, clock=time.monotonic, start: bool = True):
        self.name = name
        self.fit = skeleton.Fit()
        self.skeleton = skeleton.Skeleton(self.fit)
        self.body: skeleton.Body | None = None
        self.error = ""
        self.drops = 0
        self.fits = 0
        self._clock = clock
        self._asked = float("-inf")
        self._pending: tuple | None = None
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._times: collections.deque = collections.deque(maxlen=240)
        self._thread = threading.Thread(target=self._run, name=f"body-{name}", daemon=True)
        self._started = False
        self._start = start

    # ---- any thread ----

    def want(self) -> None:
        """Something needs the body now: fit the clouds offered for the next
        `WANT_S`."""
        self._asked = self._clock()
        if self._start and not self._started and not self._stop.is_set():
            self._started = True
            self._thread.start()

    @property
    def wanted(self) -> bool:
        """Whether the body was asked for within `WANT_S`."""
        return self._clock() - self._asked < WANT_S

    def offer(self, points: np.ndarray, t: float, frame: int, *, depth=None,
              view: skeleton.View | None = None, up=None) -> None:
        """A cloud (N×3, the cloud's frame) made at `t` as frame id `frame`,
        with its depth picture and how it was made (`view`), when there is
        one, and up (None: +y). Never waits; ignored when not `wanted`.
        The arrays are kept, not copied: they must not change after."""
        if not self.wanted or self._stop.is_set():
            return
        job = (points, float(t), int(frame), depth, view, up)
        with self._cv:
            if self._pending is not None:
                self.drops += 1
            self._pending = job
            self._cv.notify()

    @property
    def rate(self) -> float:
        """Fits a second over the last `RATE_SPAN`."""
        now = self._clock()
        ts = [t for t in self._times if now - t <= RATE_SPAN]
        return (len(ts) - 1) / (ts[-1] - ts[0]) if len(ts) > 1 and ts[-1] > ts[0] else 0.0

    def reset(self) -> None:
        """Forget the person: the next cloud seeds afresh (any thread: done
        on the fitting thread before its next fit)."""
        with self._cv:
            self._forget = True

    def close(self) -> None:
        """The thread stopped and waited for (within `CLOSE_S`)."""
        self._stop.set()
        with self._cv:
            self._cv.notify()
        if self._started:
            self._thread.join(CLOSE_S)
        self.body = None

    # ---- the fitting thread ----

    _forget = False

    def step_once(self, job: tuple) -> skeleton.Body | None:
        """Fit one offered cloud and publish the result (the thread's body)."""
        if self._forget:
            self._forget = False
            self.skeleton.reset()
        points, t, frame, depth, view, up = job
        body = self.skeleton.step(points, t, frame, depth=depth, view=view, up=up)
        self.body = body
        self.fits += 1
        self._times.append(self._clock())
        return body

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._cv:
                while self._pending is None and not self._stop.is_set():
                    idle = not self._cv.wait(timeout=WANT_S) and not self.wanted
                    if idle and self._clock() - self._asked > FORGET_S:
                        self.body = None
                        self.skeleton.reset()
                if self._stop.is_set():
                    return
                job, self._pending = self._pending, None
            try:
                self.step_once(job)
                self.error = ""
            except Exception as e:  # noqa: BLE001 — the tracker outlives a bad frame
                self.error = f"{type(e).__name__}: {e}"[:160]
                self.skeleton.reset()
