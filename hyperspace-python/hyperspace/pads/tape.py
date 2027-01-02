"""A recorded pad, and what reading one shares with the pad itself.

**A tape** (`TapePad`) is a recorded session — the raw reports with their
times, one JSON object a line — read back as if it were the pad: the
tests, the cloud and a demo without the controller. `Recorder` writes
one; ``tools/hid_probe.py --record`` and the browser lab both do.

`Turn` integrates the gyro report by report, and `codec_for` is the module that
speaks a model's reports: a tape's as a live pad's (`hid.HidPad`).

Reads no hardware."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path

from . import gesture, models, nintendo, sony

TAPE_SCHEMA = "hyperspace.padtape/1"


def codec_for(model):
    """The module that speaks a model's reports: `nintendo` for a Joy-Con
    or Pro Controller, `sony` for everything else the road opens."""
    return nintendo if getattr(model, "family", "") == "nintendo" else sony


class Recorder:
    """A tape being written: a header line, then {"t", "r"} per report."""

    def __init__(self, path: str | Path, model: str, transport: str = ""):
        self.path = Path(path)
        self.f = self.path.open("w", encoding="utf-8")
        self.t0 = time.monotonic()
        self.f.write(json.dumps({"tape": TAPE_SCHEMA, "model": model,
                                 "transport": transport}) + "\n")
        self.lock = threading.Lock()

    def write(self, report: bytes, t: float | None = None) -> None:
        t = time.monotonic() - self.t0 if t is None else t
        with self.lock:
            if not self.f.closed:
                self.f.write(json.dumps({"t": round(t, 4), "r": bytes(report).hex()}) + "\n")

    def note(self, text: str) -> None:
        """A line a reader skips: what the probe asked for at this point."""
        with self.lock:
            if not self.f.closed:
                self.f.write(json.dumps({"t": round(time.monotonic() - self.t0, 4),
                                         "note": text}) + "\n")

    def close(self) -> None:
        with self.lock:
            if not self.f.closed:
                self.f.close()


class TapePad:
    """A recorded session read back as a pad: each `latest()` the report
    the tape holds for the time since it started, looping. Its model and
    transport are the header's."""

    road = "tape"

    def __init__(self, path: str | Path, loop: bool = True, clock=time.monotonic):
        self.path = Path(path)
        self.loop, self.clock = loop, clock
        self.reports: list[tuple[float, bytes]] = []
        head: dict = {}
        with self.path.open(encoding="utf-8") as f:
            for n, line in enumerate(f):
                line = line.strip()
                if not line:
                    continue
                try:
                    d = json.loads(line)
                except ValueError:
                    continue           # a line cut short (a recording stopped mid-write)
                if not isinstance(d, dict):
                    continue
                if n == 0 and "tape" in d:
                    head = d
                    continue
                if "r" in d:
                    try:
                        self.reports.append((float(d["t"]), bytes.fromhex(d["r"])))
                    except (KeyError, TypeError, ValueError):
                        continue
        if head.get("tape", TAPE_SCHEMA) != TAPE_SCHEMA:
            raise ValueError(f"{self.path.name}: not a pad tape ({head.get('tape')!r})")
        self.model = models.MODELS.get(str(head.get("model", "")), models.MODELS["dualsense"])
        self.name = f"tape: {self.path.name}"
        self.transport = str(head.get("transport") or "usb")
        self.codec = codec_for(self.model)
        self.nintendo = self.codec is nintendo
        self.kind = models.nintendo_kind(self.model.id) if self.nintendo else ""
        self.bt_hint = self.transport == "bluetooth"
        self.calibration = self.codec.Calibration()
        self.axis_map = nintendo.axis_map_for(self.kind) if self.nintendo else None
        self.note = "" if self.reports else "the tape holds no reports"
        self.alive = True
        self.t0 = clock()
        self.sent: list[sony.Effects] = []
        self._frame: sony.Frame | None = None    # the last decoded frame (a reply leaves it)
        self._i = 0
        self._loop_n = 0               # how many times round the loop `latest` is
        self._taken: int | None = None # the position (loop × reports + i) `take_turn` reached
        self._turn = Turn(learn=self.nintendo)

    @property
    def length(self) -> float:
        return self.reports[-1][0] if self.reports else 0.0

    def latest(self) -> sony.Frame | None:
        if not self.reports:
            return None
        t = self.clock() - self.t0
        if self.loop and self.length > 0:
            # the last report holds as long as the one before it did, then round again
            self._loop_n = int(t // self.period)
            t %= self.period
        if t < self.reports[min(self._i, len(self.reports) - 1)][0]:
            self._i = 0
        while self._i + 1 < len(self.reports) and self.reports[self._i + 1][0] <= t:
            self._i += 1
        raw = self.reports[self._i][1]
        f = self.codec.decode_frame(raw, self)
        if f is not None:              # a reply on the tape: the last frame stands, as live
            self._frame = f
        return self._frame

    @property
    def period(self) -> float:
        """One time round a looping tape: the last report holds as long as
        the one before it did."""
        gap = self.length - self.reports[-2][0] if len(self.reports) > 1 else 0.0
        return self.length + max(1e-3, gap)

    def take_turn(self) -> tuple[tuple[float, float, float], int]:
        """As `HidPad.take_turn`: every report `latest` passed since the
        last call — across the loop's seam, and a whole loop of a one-report
        tape too — integrated at its tape time (at most one loop's worth)."""
        n = len(self.reports)
        if not n:
            return (0.0, 0.0, 0.0), 0
        pos = self._loop_n * n + self._i
        start = max(0 if self._taken is None else self._taken + 1, pos - n + 1)
        self._taken = pos
        period = self.period if self.loop and self.length > 0 else 0.0
        for q in range(start, pos + 1):
            loop_k, k = divmod(q, n)
            t, raw = self.reports[k]
            samples = self.codec.gyro_of(raw, self) if hasattr(self.codec, "gyro_of") else None
            if samples is not None:
                # the reports' clock runs on within a loop; round the seam it
                # jumps back, so the first report of a loop goes by tape time
                self._turn.add(samples, t + loop_k * period, self.calibration,
                               report_clock(self.codec, raw) if k else None)
        return self._turn.take()

    def send(self, effects: sony.Effects) -> None:
        """A tape has no light to set: what was asked is kept, for a test."""
        self.sent = [*self.sent[-15:], effects]

    def close(self) -> None:
        self.alive = False


def report_clock(codec, raw: bytes):
    f = getattr(codec, "report_clock", None)
    return f(raw) if f is not None else None


OFFSET_S = 2.0               # sensor seconds of rest before its mean is the gyro's offset
OFFSET_SPREAD_DPS = 3.0      # …every axis within this, top to bottom (a still Joy-Con's ~2)
OFFSET_MAX_DPS = 6.0         # …and no axis past this (`Turn`: why so low)


class Turn:
    """The gyro integrated report by report: each report's samples, through
    the calibration and the soft dead band (`gesture.turn_of`), times the
    time since the report before, split evenly between its samples. That
    time is the reports' own clock (`report_clock`: a Bluetooth burst that
    arrives all at once after a pause still covers the time it was sent
    over), arrival time for a codec with none or across a gap the clock may
    have wrapped through; at most `gesture.REPORT_DT_MAX` a report (the
    first after a real gap). `take` hands the sum over and starts again.

    **A Joy-Con's gyro offset is learned here** (`learn`; other pads are not corrected), so a pad whose
    rest reads past the dead band never turns the shape
    on its own: a sensor axis that holds
    within `OFFSET_SPREAD_DPS`, under `OFFSET_MAX_DPS` on all three, for
    `OFFSET_S` of sensor time is at rest, and its mean becomes the offset
    taken off every reading after.

    The rate alone can't tell an offset from a slow even turn, so the ceiling is the
    trade-off. Under `OFFSET_MAX_DPS` an even turn held for `OFFSET_S` is taken for rest:
    the shape stops, then drifts back at no more than that less the dead band until the
    next rest is learned. Above it, a turn is never touched, and a pad whose real offset
    is past it isn't corrected and turns on its own. This pad's own is about 0.2 deg/s."""

    def __init__(self, learn: bool = False):
        self.learn = learn
        self.sum = [0.0, 0.0, 0.0]
        self.n = 0
        self.last_t: float | None = None
        self.last_clock: tuple[int, int, float] | None = None
        self.offset = [0.0, 0.0, 0.0]        # deg/s, the sensor's axes
        self._rest_s = 0.0                   # the rest being measured: how long
        self._rest_sum = [0.0, 0.0, 0.0]     # …the rates × their time
        self._rest_lo: list[float] | None = None
        self._rest_hi: list[float] | None = None

    def _learn(self, rate, each: float) -> None:
        """One sample toward the rest (`OFFSET_*`)."""
        lo = self._rest_lo or list(rate)
        hi = self._rest_hi or list(rate)
        lo = [min(a, b) for a, b in zip(lo, rate, strict=True)]
        hi = [max(a, b) for a, b in zip(hi, rate, strict=True)]
        if (max(b - a for a, b in zip(lo, hi, strict=True)) > OFFSET_SPREAD_DPS
                or max(abs(v) for v in rate) > OFFSET_MAX_DPS):
            self._rest_s, self._rest_sum = 0.0, [0.0, 0.0, 0.0]
            self._rest_lo, self._rest_hi = None, None
            return
        self._rest_lo, self._rest_hi = lo, hi
        self._rest_s += each
        self._rest_sum = [a + v * each for a, v in zip(self._rest_sum, rate, strict=True)]
        if self._rest_s >= OFFSET_S:
            self.offset = [a / self._rest_s for a in self._rest_sum]
            self._rest_s, self._rest_sum = 0.0, [0.0, 0.0, 0.0]
            self._rest_lo, self._rest_hi = None, None

    def add(self, samples, t: float, cal, clock=None) -> None:
        last, self.last_t = self.last_t, t
        last_clock, self.last_clock = self.last_clock, clock
        dt = 0.0
        if last is not None:
            dt = max(0.0, t - last)
            if clock is not None and last_clock is not None and clock[1:] == last_clock[1:] \
                    and dt < clock[1] * clock[2] / 2:       # no wrap the clock cannot see
                dt = ((clock[0] - last_clock[0]) % clock[1]) * clock[2]
            dt = min(gesture.REPORT_DT_MAX, dt)
        self.n += 1
        if not dt or not samples:
            return
        each = dt / len(samples)
        for s in samples:
            rate = cal.gyro_dps(s)
            if self.learn:
                self._learn(rate, each)
            less = [v - o for v, o in zip(rate, self.offset, strict=True)]
            for a, v in enumerate(gesture.turn_of(less, each)):
                self.sum[a] += v

    def take(self) -> tuple[tuple[float, float, float], int]:
        got, n = (self.sum[0], self.sum[1], self.sum[2]), self.n
        self.sum, self.n = [0.0, 0.0, 0.0], 0
        return got, n
