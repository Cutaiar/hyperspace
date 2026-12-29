"""The body tracker: one person's skeleton (`skeleton.Skeleton`) fitted off
the frame thread, beside the cloud's device.

A device that publishes a cloud (a Kinect, a recording) owns one
`BodyTracker` and hands it each cloud it makes (`offer`). The tracker

- runs only while something has asked for the body lately (`want`, within
  `WANT_S`): a body mask on screen, the Kinect pane's *fit a body*.
  Unasked, an offer is dropped at once and nothing runs, so a cloud nobody
  fits costs nothing;
- never blocks the device: `offer` keeps a reference to the newest cloud
  (latest wins; one that arrives while another waits replaces it and is
  counted in `drops`), and its thread hands the newest on when the last
  fit is done;
- fits in a **worker process** of its own (`process`, the default): where
  the compiled half (`bodynative`) is not built the fit is numpy, thousands
  of small array operations a frame, and on a thread it would hold Python's
  interpreter lock against the frame thread — the app's frames would
  stutter and the fit would starve. The process is spawned on the first fit
  (importing only numpy, `skeleton` and what it asks), keeps the person
  between frames, is sent each cloud with the fit's settings and
  answers with the `skeleton.Body`; one that dies is said in `error` and
  spawned again on the next fit. `process=False` fits on the thread itself
  (tests, and a machine where a process cannot be spawned);
- publishes each fit as a frozen `skeleton.Body` by one reference swap
  (`body`), read lock-free by any thread;
- catches a fit's error into `error` (the pane says it) and goes on;
- forgets the person after `FORGET_S` unasked, so the next ask seeds
  afresh rather than starting from a stale pose.

`fit` is the skeleton's settings (`skeleton.Fit`): the pane changes them in
place; each fit is sent the current ones.
"""

from __future__ import annotations

import collections
import multiprocessing
import threading
import time
from dataclasses import asdict, replace

import numpy as np

from . import skeleton

WANT_S = 2.0          # a body asked for this lately is fitted
FORGET_S = 5.0        # unasked this long, the person is forgotten
CLOSE_S = 1.0         # close() waits this long for the thread and the process
RATE_SPAN = 2.0       # seconds of fits the said rate covers


def _frozen(body: skeleton.Body | None) -> skeleton.Body | None:
    """A body as published: its arrays read-only (an array sent between
    processes arrives writeable)."""
    if body is None:
        return None
    for a in (body.joints, body.joint_confidence):
        if a.flags.writeable:
            a.flags.writeable = False
    return body


def serve(conn) -> None:
    """The worker process: one `skeleton.Skeleton`, fitted to each job it is
    sent — ``(job, fit settings, forget)`` → ``(body, "")`` or ``(None,
    why)``; None ends it."""
    sk = skeleton.Skeleton()
    while True:
        try:
            msg = conn.recv()
        except (EOFError, OSError):
            return
        if msg is None:
            return
        job, settings, forget = msg
        try:
            sk.fit = skeleton.Fit(**settings)
            if forget:
                sk.reset()
            points, t, frame, depth, view, up = job
            conn.send((sk.step(points, t, frame, depth=depth, view=view, up=up), ""))
        except Exception as e:  # noqa: BLE001 — said by the tracker, the process goes on
            sk.reset()
            conn.send((None, f"{type(e).__name__}: {e}"[:160]))


class BodyTracker:
    """One person's skeleton fitted off the frame thread (see the module).
    `clock` is the monotonic clock `want` and `offer` are timed by; `start`
    False leaves the thread unstarted (a test runs `step_once`); `process`
    False fits on the thread rather than in a worker process."""

    def __init__(self, name: str = "body", *, clock=time.monotonic, start: bool = True,
                 process: bool = True):
        self.name = name
        self.fit = skeleton.Fit()
        self.skeleton = skeleton.Skeleton(self.fit)
        self.process = process
        self.body: skeleton.Body | None = None
        self.error = ""
        self.drops = 0
        self.fits = 0
        self._clock = clock
        self._asked = float("-inf")
        self._pending: tuple | None = None
        self._forget = False
        self._cv = threading.Condition()
        self._stop = threading.Event()
        self._times: collections.deque = collections.deque(maxlen=240)
        self._thread = threading.Thread(target=self._run, name=f"body-{name}", daemon=True)
        self._started = False
        self._start = start
        self._worker = None
        self._conn = None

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
        """Forget the person: the next cloud seeds afresh."""
        self._forget = True

    def close(self) -> None:
        """The thread and the worker process stopped and waited for (each
        within `CLOSE_S`)."""
        self._stop.set()
        with self._cv:
            self._cv.notify()
        if self._started:
            self._thread.join(CLOSE_S)
        self._end_worker()
        self.body = None

    # ---- the tracker's thread ----

    def step_once(self, job: tuple) -> skeleton.Body | None:
        """Fit one offered cloud and publish the result."""
        forget, self._forget = self._forget, False
        if self.process:
            body = self._remote(job, forget)
        else:
            self.skeleton.fit = self.fit
            if forget:
                self.skeleton.reset()
            points, t, frame, depth, view, up = job
            body = self.skeleton.step(points, t, frame, depth=depth, view=view, up=up)
        self.body = _frozen(body)
        self.fits += 1
        self._times.append(self._clock())
        return self.body

    def _remote(self, job: tuple, forget: bool) -> skeleton.Body | None:
        """`job` fitted by the worker process (spawned when there is none)."""
        if self._worker is None or not self._worker.is_alive():
            ctx = multiprocessing.get_context("spawn")
            self._conn, child = ctx.Pipe()
            self._worker = ctx.Process(target=serve, args=(child,), name=f"body-{self.name}",
                                       daemon=True)
            self._worker.start()
            child.close()
            forget = True
        settings = asdict(replace(self.fit, weights=dict(self.fit.weights)))
        conn = self._conn
        if conn is None:
            raise RuntimeError("the fitting process has no pipe")
        try:
            conn.send((job, settings, forget))
            body, why = conn.recv()
        except (EOFError, OSError, BrokenPipeError) as e:
            self._end_worker()
            raise RuntimeError(f"the fitting process stopped ({type(e).__name__})") from e
        if why:
            raise RuntimeError(why)
        return body

    def _end_worker(self) -> None:
        w, conn = self._worker, self._conn
        self._worker = self._conn = None
        if conn is not None:
            try:
                conn.send(None)
            except (OSError, BrokenPipeError, ValueError):
                pass
            conn.close()
        if w is not None:
            w.join(CLOSE_S)
            if w.is_alive():
                w.terminate()

    def _run(self) -> None:
        while not self._stop.is_set():
            with self._cv:
                while self._pending is None and not self._stop.is_set():
                    idle = not self._cv.wait(timeout=WANT_S) and not self.wanted
                    if idle and self._clock() - self._asked > FORGET_S:
                        self.body = None
                        self._forget = True
                        self._end_worker()
                if self._stop.is_set():
                    return
                job, self._pending = self._pending, None
            if job is None:
                continue
            try:
                self.step_once(job)
                self.error = ""
            except Exception as e:  # noqa: BLE001 — the tracker outlives a bad frame
                self.error = f"{type(e).__name__}: {e}"[:160]
                self._forget = True
