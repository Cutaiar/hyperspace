#!/usr/bin/env python3
"""Record a Kinect's colour or infrared pictures and its depth pictures,
each frame with its arrival time and the camera's own timestamp.

    uv run python tools/kinect_video_record.py OUT_DIR --video color|ir
        [--seconds S] [--exposure US] [--ir LEVEL] [--res medium|high]
    uv run python tools/kinect_video_record.py OUT_DIR --stills [--seconds 10]
        [--sweep color:auto,color:2000,ir:50,...]

Opens the sensor directly (quit Hyperspace first) and keeps every video
and depth frame until `--seconds` pass or the process gets SIGINT. The
settings go through `kinect.Sensor.apply`, as the pane's do: `--exposure`
turns auto exposure off and sets it (colour only), `--ir` sets the
infrared brightness (1–50). `--res high` asks libfreenect for 1280 × 1024
video, which the app never does; the depth stays 640 × 480.

`--stills` runs a sweep of settings in one recording, `--seconds` each:
`color:auto`, `color:<µs>` or `ir:<level>`. Each frame carries its
segment's label and the time since that segment's settings were sent, so a
reader can skip the frames the camera took to settle.

**The folder.** ``index.jsonl``: a header line (the absolute
`time.monotonic()` the recording started at, the host, the focal length,
the Kinect's accelerometer) and then one line a frame: the stream
(``video`` or ``depth``), its number, ``t`` (absolute `time.monotonic()` on
arrival, the clock `wmr_probe.py`'s tape header names), ``ts`` (the
camera's timestamp), the segment, and the chunk that holds it; notes from
libfreenect between them. ``chunk-NNNN.npz``: about a second of frames,
each an array named ``<stream>/<n>`` (`Recording` reads them back).
"""

from __future__ import annotations

import ctypes as C
import json
import platform
import queue
import signal
import sys
import threading
import time
import zipfile
from dataclasses import dataclass, replace
from io import BytesIO
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import kinect

RES = {"medium": 1, "high": 2}           # freenect_resolution
HIGH_W, HIGH_H = 1280, 1024
CHUNK_FRAMES = 30                        # depth frames a chunk file holds (about a second)
SWEEP = "color:auto,color:33000,color:8000,color:2000,color:500,ir:50,ir:1"
LOG_NOTICE = 3


@dataclass(frozen=True)
class Setting:
    """One segment of a sweep: the video stream and its exposure (µs, None
    for auto) or infrared brightness."""
    video: str
    exposure: int | None = None
    ir: int | None = None

    @property
    def label(self) -> str:
        if self.video == "ir":
            return f"ir:{self.ir}" if self.ir is not None else "ir"
        return f"color:{self.exposure if self.exposure is not None else 'auto'}"

    @classmethod
    def parse(cls, text: str) -> Setting:
        video, _, value = text.strip().partition(":")
        if video == "color":
            return cls("color", None if value in ("", "auto") else int(value))
        if video == "ir":
            return cls("ir", ir=int(value) if value else None)
        raise ValueError(f"{text!r}: a setting is color:auto, color:<µs> or ir:<level>")


def video_shape(video: str, res: str) -> tuple[int, ...]:
    if res == "high":
        return (HIGH_H, HIGH_W, 3) if video == "color" else (HIGH_H, HIGH_W)
    return (kinect.H, kinect.W, 3) if video == "color" else (kinect.IR_H, kinect.W)


class Writer:
    """Frames to chunk files and lines to the index, on its own thread so
    the USB pump never waits for the compression."""

    def __init__(self, out: Path, header: dict):
        out.mkdir(parents=True, exist_ok=True)
        self.out = out
        self.index = (out / "index.jsonl").open("w")
        self.index.write(json.dumps(header) + "\n")
        self.q: queue.SimpleQueue = queue.SimpleQueue()
        self.chunk_no = -1
        self.zip: zipfile.ZipFile | None = None
        self.depth_in_chunk = CHUNK_FRAMES
        self.most_waiting = 0
        self._thread = threading.Thread(target=self._run, name="video-writer", daemon=True)
        self._thread.start()

    def frame(self, stream: str, n: int, t: float, ts: int, px: np.ndarray, seg: str,
              since: float) -> None:
        self.q.put(("frame", stream, n, t, ts, px, seg, since))
        self.most_waiting = max(self.most_waiting, self.q.qsize())

    def note(self, t: float, text: str) -> None:
        self.q.put(("note", t, text))

    def close(self) -> None:
        self.q.put(None)
        self._thread.join()
        if self.zip:
            self.zip.close()
        self.index.close()

    def _run(self) -> None:
        while (item := self.q.get()) is not None:
            if item[0] == "note":
                self.index.write(json.dumps({"t": item[1], "note": item[2]}) + "\n")
                continue
            _, stream, n, t, ts, px, seg, since = item
            if stream == "depth" and self.depth_in_chunk >= CHUNK_FRAMES or self.zip is None:
                self._next_chunk()
            if stream == "depth":
                self.depth_in_chunk += 1
            buf = BytesIO()
            np.save(buf, px)
            self.zip.writestr(f"{stream}/{n}.npy", buf.getvalue())
            self.index.write(json.dumps({"s": stream, "n": n, "t": round(t, 6), "ts": ts,
                                         "seg": seg, "since": round(since, 3),
                                         "chunk": self.chunk_no}) + "\n")

    def _next_chunk(self) -> None:
        if self.zip:
            self.zip.close()
            self.index.flush()
        self.chunk_no += 1
        self.depth_in_chunk = 0
        self.zip = zipfile.ZipFile(self.out / f"chunk-{self.chunk_no:04d}.npz", "w",
                                   zipfile.ZIP_DEFLATED, compresslevel=1)


class Recording:
    """A folder `Writer` made, read back: the header, the frame lines in
    order, the notes, and each frame's pixels on demand."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)
        lines = [json.loads(x) for x in (self.folder / "index.jsonl").read_text().splitlines() if x]
        self.header = lines[0]
        self.frames = [x for x in lines[1:] if "s" in x]
        self.notes = [x for x in lines[1:] if "note" in x]
        self._open: dict[int, zipfile.ZipFile] = {}

    def stream(self, name: str) -> list[dict]:
        return [f for f in self.frames if f["s"] == name]

    def pixels(self, f: dict) -> np.ndarray:
        z = self._open.get(f["chunk"])
        if z is None:
            if len(self._open) > 4:
                self._open.pop(next(iter(self._open))).close()
            z = self._open[f["chunk"]] = zipfile.ZipFile(self.folder / f"chunk-{f['chunk']:04d}.npz")
        return np.load(BytesIO(z.read(f"{f['s']}/{f['n']}.npy")))

    def depth_near(self, t: float) -> tuple[dict, np.ndarray] | None:
        """The depth frame that arrived nearest `t`, and its pixels."""
        ds = self.stream("depth")
        if not ds:
            return None
        ts = np.array([d["t"] for d in ds])
        d = ds[int(np.abs(ts - t).argmin())]
        return d, self.pixels(d)


def clock_summary(frames: list[dict]) -> dict:
    """A stream's rate on arrival and on the camera's clock: ticks a frame,
    frames the camera made that never came, the camera clock's rate against
    the Mac's (ticks a second), and the arrival's jitter about that line."""
    if len(frames) < 3:
        return {"frames": len(frames)}
    t = np.array([f["t"] for f in frames])
    ts = np.unwrap(np.array([f["ts"] for f in frames], np.float64), period=2.0 ** 32)
    d = np.diff(ts)
    tick = float(np.median(d))
    missed = int(np.clip(np.round(d / tick) - 1, 0, None).sum()) if tick > 0 else 0
    slope, icept = np.polyfit(ts, t, 1)
    resid = t - (slope * ts + icept)
    late = resid - resid.min()           # arrival can only be late: measured from the earliest
    return {"frames": len(frames), "fps": round((len(t) - 1) / (t[-1] - t[0]), 2),
            "ticks_a_frame": round(tick, 1), "camera_missed": missed,
            "camera_hz": round(1 / slope, 1) if slope else None,
            "arrival_jitter_ms_p50": round(float(np.percentile(late, 50)) * 1e3, 2),
            "arrival_jitter_ms_p95": round(float(np.percentile(late, 95)) * 1e3, 2),
            "arrival_gap_ms_max": round(float(np.diff(t).max()) * 1e3, 1)}


class Recorder:
    """The sensor, hooked: each frame handed to the writer as it arrives."""

    def __init__(self, s: kinect.Sensor, w: Writer, res: str):
        self.s, self.w, self.res = s, w, res
        self.n = {"depth": 0, "video": 0}
        self.seg, self.seg_t = "", time.monotonic()
        got_depth, log = s._got_depth, s._log

        def on_depth(dev, data, ts):
            got_depth(dev, data, ts)
            self._keep("depth", s._depth, int(ts))

        def on_video(_dev, data, ts):
            shape = video_shape(s.o.video, self.res)
            px = np.ctypeslib.as_array(C.cast(data, C.POINTER(C.c_uint8)), shape).copy()
            s._rgb = px
            s._heard["video"] = time.monotonic()
            s.frames["video"] += 1
            self._keep("video", px, int(ts))

        def said(ctx, level, msg):
            text = (msg or b"").decode("utf-8", "replace").strip()
            if text:
                w.note(time.monotonic(), text)
            log(ctx, level, msg)

        s._got_depth, s._got_video, s._log = on_depth, on_video, said
        if res == "high":
            s._configure = self._configure_high

    def _keep(self, stream: str, px, ts: int) -> None:
        if px is None:
            return
        t = time.monotonic()
        self.w.frame(stream, self.n[stream], t, ts, px, self.seg, t - self.seg_t)
        self.n[stream] += 1

    def _configure_high(self) -> None:
        s, lib = self.s, self.s.lib
        mode = lib.freenect_find_depth_mode(RES["medium"], kinect._DEPTH_MM)
        s._ok(lib.freenect_set_depth_mode(s._dev, mode), "depth mode")
        lib.freenect_set_depth_callback(s._dev, s._on_depth)
        if s.o.video != "off":
            fmt = kinect._VIDEO_RGB if s.o.video == "color" else kinect._VIDEO_IR_8BIT
            vmode = lib.freenect_find_video_mode(RES["high"], fmt)
            s._ok(lib.freenect_set_video_mode(s._dev, vmode), f"{s.o.video} high mode")
            lib.freenect_set_video_callback(s._dev, s._on_video)

    def set(self, st: Setting) -> list[str]:
        """The setting sent through the sensor's own requests; what refused."""
        s, said = self.s, []
        said.append(s.apply("video", st.video))
        if st.video == "color":
            said.append(s.apply("auto_exposure", st.exposure is None))
            if st.exposure is not None:
                said.append(s.apply("exposure", st.exposure))
        elif st.ir is not None:
            said.append(s.apply("ir", st.ir))
        self.seg, self.seg_t = st.label, time.monotonic()
        self.w.note(self.seg_t, f"segment {st.label} exposure={s.exposure} ir={s.ir}"
                    + "".join(f"; {x}" for x in said if x))
        return [x for x in said if x]


def main(argv=None) -> int:
    ap = argparse_parser()
    a = ap.parse_args(argv)
    if a.stills:
        a.seconds = a.seconds or 10.0
        plan = [Setting.parse(x) for x in a.sweep.split(",")]
    else:
        plan = [Setting(a.video, a.exposure if a.video == "color" else None,
                        a.ir if a.video == "ir" else None)]
    stop = threading.Event()
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    o = kinect.Options.of({"colors": plan[0].video == "color"})
    if plan[0].video == "ir":
        o = replace(o, infrared=True)
    s = kinect.Sensor(o)
    t0 = time.monotonic()
    w = Writer(a.out, {"t0_monotonic": t0, "host": platform.node(), "res": a.res,
                       "sweep": [p.label for p in plan], "seconds": a.seconds})
    rec = Recorder(s, w, a.res)
    refused: list[str] = []
    try:
        s.open()
        s._lib.freenect_set_log_level(s._ctx, LOG_NOTICE)
        w.note(time.monotonic(), json.dumps({"focal": s.focal, "model": s.model,
                                             "tilt": s.tilt, "ir": s.ir}))
        for i, st in enumerate(plan):
            refused += rec.set(st)
            print(f"[{i + 1}/{len(plan)}] {st.label}  exposure={s.exposure} ir={s.ir}"
                  + (f"  refused: {refused}" if refused else ""), flush=True)
            end = time.monotonic() + a.seconds if a.seconds > 0 else float("inf")
            while not stop.is_set() and time.monotonic() < end:
                s.read()
                s.poll(time.monotonic())
            if stop.is_set():
                break
    finally:
        s.close()
        w.close()
    r = Recording(a.out)
    out = {"folder": str(a.out), "refused": refused, "writer_most_waiting": w.most_waiting,
           "depth": clock_summary(r.stream("depth")), "video": clock_summary(r.stream("video")),
           "notes": len(r.notes)}
    print(json.dumps(out, indent=1))
    (a.out / "summary.json").write_text(json.dumps(out, indent=1))
    return 0


def argparse_parser():
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("out", type=Path)
    ap.add_argument("--video", choices=("color", "ir"), default="color")
    ap.add_argument("--seconds", type=float, default=0.0, help="each segment's length; 0 = until SIGINT")
    ap.add_argument("--exposure", type=int, help="µs, colour; auto exposure off")
    ap.add_argument("--ir", type=int, help="infrared brightness 1–50")
    ap.add_argument("--res", choices=tuple(RES), default="medium")
    ap.add_argument("--stills", action="store_true", help="run --sweep, --seconds a segment")
    ap.add_argument("--sweep", default=SWEEP)
    return ap


if __name__ == "__main__":
    sys.exit(main())
