#!/usr/bin/env python3
"""What an Xbox One Kinect (Kinect v2) does on this machine: each step a
subcommand that writes its findings to ``<out>/<step>.json`` and says them.

    P="uv run python tools/kinect2_probe.py --out kinect2-spike"
    $P usb          the sensor on the bus: its ids, the port's speed
    $P info         the build's pipelines, the sensors seen, serial, firmware, intrinsics
    $P pipelines    each pipeline × the main thread or another × colour off or on,
                    each in a process of its own: opens?, fps, gaps, CPU, our resample's cost
    $P reopen       open and close three times in one process (a video change does)
    $P snap         one frame as pictures: libfreenect2's own and the app's (--label NAME)
    $P noise        a still scene, filters on and off: temporal noise, flying pixels
    $P colour       the colour stream's rate, its exposure read back, a manual exposure taken
    $P led          the LED off, on, blinking, a few seconds each (watch it)
    $P unplug       streams until the sensor is pulled: what a read says, whether close returns
    $P with360      this sensor and a 360 Kinect at once, each on its own thread
    $P device       the app's own Kinect2Device for a while: its status and telemetry
    $P record       a take as a cloud recording (devices.write_clouds), for the body fit
    $P all          usb, info, pipelines, reopen, noise, colour, device, then summary
    $P summary      every step's findings in one file, findings.json

Needs ``tools/build_freenect2.sh`` run first (it builds hs_freenect2, which
`hyperspace/kinect2.py` loads), and Hyperspace closed. Each step opens the
sensor itself and closes it again.
"""

from __future__ import annotations

import argparse
import ctypes as C
import json
import os
import platform
import re
import resource
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from hyperspace import kinect2, kinect2spec, kinect2wire, kinectwire

W, H = kinect2spec.W, kinect2spec.H
USB_VENDOR = 0x045E
USB_PRODUCTS = {0x02D8: "Kinect v2 camera", 0x02C4: "Kinect v2 (preview)", 0x02D9: "Kinect v2 hub",
                0x02D3: "Kinect v2 hub"}
CENTRE = 20                  # the centre patch's half-side, pixels: what a wall check reads
FLYING_MM = 100.0            # a reading this far from all four neighbours is a flying pixel
CASE_GRACE_S = 40.0          # a pipeline case's process is killed this long after its seconds
STEPS = ("usb", "info", "pipelines", "reopen", "snap", "noise", "colour", "led", "unplug",
         "with360", "device", "record")


# ---------------------------------------------------------------- pure

def gaps_ms(stamps: list[float]) -> dict:
    """Frame arrival gaps: median, 95th percentile and the largest, ms."""
    if len(stamps) < 2:
        return {"p50": None, "p95": None, "max": None}
    g = np.diff(np.asarray(stamps)) * 1000.0
    return {"p50": round(float(np.median(g)), 2), "p95": round(float(np.percentile(g, 95)), 2),
            "max": round(float(g.max()), 2)}


def rate(stamps: list[float]) -> float | None:
    """Frames a second over the stamps' span."""
    if len(stamps) < 2 or stamps[-1] <= stamps[0]:
        return None
    return round((len(stamps) - 1) / (stamps[-1] - stamps[0]), 2)


def centre_patch(depth: np.ndarray, half: int = CENTRE) -> np.ndarray:
    """The square of pixels `half` either side of the picture's centre."""
    h, w = depth.shape[:2]
    return depth[h // 2 - half:h // 2 + half, w // 2 - half:w // 2 + half]


def flying_share(depth: np.ndarray, mm: float = FLYING_MM) -> float | None:
    """Of the pixels that read something, the share that differ by more than
    `mm` from each of their four neighbours (that read something): readings
    hanging in the air between a near edge and what is behind it."""
    d = depth.astype(np.float32)
    c = d[1:-1, 1:-1]
    read = c > 0
    if not read.any():
        return None
    far = np.ones_like(read)
    for n in (d[:-2, 1:-1], d[2:, 1:-1], d[1:-1, :-2], d[1:-1, 2:]):
        far &= (n <= 0) | (np.abs(n - c) > mm)
    # a pixel with no neighbour that read is alone, not flying
    lonely = (d[:-2, 1:-1] <= 0) & (d[2:, 1:-1] <= 0) & (d[1:-1, :-2] <= 0) & (d[1:-1, 2:] <= 0)
    return round(float((far & read & ~lonely).sum() / read.sum()), 5)


def temporal_noise(frames: list[np.ndarray]) -> dict:
    """Over a still scene's depth pictures: per pixel that read in every frame,
    the standard deviation through time (mm); its median and 95th percentile,
    and the share of pixels that dropped out in some frames but not all."""
    if len(frames) < 2:
        return {"std_p50_mm": None, "std_p95_mm": None, "flicker_share": None}
    stack = np.stack([f.astype(np.float32) for f in frames])
    read = stack > 0
    always = read.all(axis=0)
    some = read.any(axis=0)
    std = stack[:, always].std(axis=0) if always.any() else np.array([np.nan])
    return {"std_p50_mm": round(float(np.nanmedian(std)), 2),
            "std_p95_mm": round(float(np.nanpercentile(std, 95)), 2),
            "flicker_share": round(float((some & ~always).sum() / max(int(some.sum()), 1)), 4)}


def usb_entries(tree, path: str = "") -> list[dict]:
    """The Kinect v2's USB devices in macOS's `system_profiler SPUSBDataType
    -json` tree, or `SPUSBHostDataType`'s (macOS 26, `USBDeviceKey*` and
    `USBKey*` names): name, ids, speed and where it hangs."""
    out = []
    items = tree if isinstance(tree, list) else tree.get("_items", []) if isinstance(tree, dict) else []
    for it in items:
        if not isinstance(it, dict):
            continue
        name = it.get("_name", "")
        vid = _hex(it.get("vendor_id", it.get("USBDeviceKeyVendorID", "")))
        pid = _hex(it.get("product_id", it.get("USBDeviceKeyProductID", "")))
        here = f"{path} / {name}" if path else name
        if vid == USB_VENDOR and pid in USB_PRODUCTS:
            out.append({"name": name, "vendor": f"{vid:04x}", "product": f"{pid:04x}",
                        "what": USB_PRODUCTS[pid],
                        "speed": it.get("device_speed", it.get("USBDeviceKeyLinkSpeed", "")),
                        "location": it.get("location_id", it.get("USBKeyLocationID", "")), "path": here})
        out += usb_entries(it.get("_items", []), here)
    return out


def _hex(s) -> int | None:
    m = re.search(r"0x([0-9a-fA-F]+)", str(s))
    return int(m.group(1), 16) if m else None


def to_png(path: Path, px: np.ndarray) -> None:
    from PIL import Image
    Image.fromarray(px).save(path)


def depth_grey(depth: np.ndarray, near: float = 0.5, far: float = 4.5) -> np.ndarray:
    """Depth (mm) as grey: near white, far dark, nothing black (as the app draws it)."""
    d = depth.astype(np.float32) * 0.001
    keep = (d > 0) & (d >= near) & (d <= far)
    t = (far - d) / (far - near)
    return np.where(keep, 40 + 215 * t, 0).astype(np.uint8)


# ---------------------------------------------------------------- the sensor, raw

class Stream:
    """One sensor through hs_freenect2, its pictures as libfreenect2 gives them
    (undistorted, a mirror image) and as the app makes them (`kinect2wire.resample`)."""

    def __init__(self, pipeline: str = "auto", colour: bool = False, filters: bool = True,
                 serial: str = "", index: int = 0):
        self.lib = kinect2wire._load()
        t = time.monotonic()
        dev = self.lib.hs_f2_open(serial.encode(), index, pipeline.encode(), 1 if colour else 0,
                                  0.5, 4.5, 1 if filters else 0, 1 if filters else 0)
        self.open_s = round(time.monotonic() - t, 3)
        if not dev:
            raise RuntimeError(kinect2wire._text(self.lib.hs_f2_said) or "would not open")
        self.dev = C.c_void_p(dev)
        self.colour = colour
        sn, fw, pl = (C.create_string_buffer(64) for _ in range(3))
        self.lib.hs_f2_info(self.dev, sn, 64, fw, 64, pl, 64)
        self.serial, self.firmware, self.pipeline = (b.value.decode() for b in (sn, fw, pl))
        ir = (C.c_float * 9)()
        self.lib.hs_f2_ir_params(self.dev, ir)
        self.ir_params = [round(float(x), 5) for x in ir]
        col = (C.c_float * 4)()
        self.lib.hs_f2_color_params(self.dev, col)
        self.color_params = [round(float(x), 5) for x in col]
        fx, fy, cx, cy = self.ir_params[:4]
        self.idx = kinect2wire.pinhole_map(fx, fy, cx, cy) if fx > 0 else None
        self.depth = np.zeros((H, W), np.float32)
        self.ir = np.zeros((H, W), np.float32)
        self.bgrx = np.zeros((H, W, 4), np.uint8)
        self.colour_fresh = False
        self.seq = 0
        self.stamp = 0

    def wait(self, ms: int = 1000, ir: bool = False) -> int:
        """1: a frame (in `depth`, and `ir`, `bgrx`); 0: none in time; <0: gone."""
        f32, u8 = C.POINTER(C.c_float), C.POINTER(C.c_uint8)
        fresh, seq, stamp = C.c_int(), C.c_uint32(), C.c_uint32()
        r = self.lib.hs_f2_wait(self.dev, ms, self.depth.ctypes.data_as(f32),
                                self.ir.ctypes.data_as(f32) if ir else None,
                                self.bgrx.ctypes.data_as(u8) if self.colour else None, None,
                                C.byref(fresh), C.byref(seq), C.byref(stamp))
        self.colour_fresh = bool(fresh.value)
        self.seq, self.stamp = seq.value, stamp.value
        return r

    def app_depth(self) -> np.ndarray:
        assert self.idx is not None
        return kinect2wire.depth_mm(kinect2wire.resample(self.depth, self.idx))

    def close(self) -> float:
        t = time.monotonic()
        self.lib.hs_f2_close(self.dev)
        return round(time.monotonic() - t, 3)


def cpu_s() -> float:
    r = resource.getrusage(resource.RUSAGE_SELF)
    return r.ru_utime + r.ru_stime


# ---------------------------------------------------------------- the steps

def step_usb(a) -> dict:
    if platform.system() == "Darwin":
        found = []
        for kind in ("SPUSBHostDataType", "SPUSBDataType"):
            raw = subprocess.run(["system_profiler", kind, "-json"], capture_output=True, check=False,
                                 text=True, timeout=60).stdout
            try:
                tree = json.loads(raw).get(kind, [])
            except json.JSONDecodeError:
                tree = []
            found = usb_entries(tree)
            if found:
                break
        return {"system": "macOS " + platform.mac_ver()[0], "machine": platform.machine(),
                "kinect2": found, "seen": bool(found),
                "superspeed": any("5 Gb" in e["speed"] or "Super" in e["speed"] for e in found)}
    raw = subprocess.run(["lsusb"], capture_output=True, text=True, check=False).stdout if _has("lsusb") else ""
    found = [ln for ln in raw.splitlines() if "045e:02d8" in ln.lower() or "045e:02c4" in ln.lower()]
    return {"system": platform.platform(), "kinect2": found, "seen": bool(found)}


def _has(cmd: str) -> bool:
    return any((Path(p) / cmd).exists() for p in os.environ.get("PATH", "").split(os.pathsep))


def step_info(a) -> dict:
    out: dict = {"shim": kinect2wire.shim_paths()}
    lib = kinect2wire._load()
    out["pipelines"] = kinect2wire._text(lib.hs_f2_pipelines).split(",")
    n = lib.hs_f2_count()
    out["count"] = n
    out["serials"] = [kinect2wire._text(lib.hs_f2_serial, i) for i in range(max(n, 0))]
    if n <= 0:
        out["said"] = kinect2wire._text(lib.hs_f2_said)
        return out
    s = Stream("cpu")
    try:
        got = 0
        t0 = time.monotonic()
        while time.monotonic() - t0 < 5 and got < 10:
            got += max(s.wait(500), 0)
        out.update(serial=s.serial, firmware=s.firmware, opened_with=s.pipeline,
                   ir_params=dict(zip(("fx", "fy", "cx", "cy", "k1", "k2", "k3", "p1", "p2"), s.ir_params,
                                      strict=True)),
                   color_params=dict(zip(("fx", "fy", "cx", "cy"), s.color_params, strict=True)),
                   frames_in_5s=got)
    finally:
        out["close_s"] = s.close()
    return out


def step_case(a) -> dict:
    """One pipeline case, in this process: printed as one JSON line."""
    res: dict = {"pipeline": a.pipeline, "thread": a.thread, "colour": bool(a.colour)}

    def run() -> None:
        try:
            s = Stream(a.pipeline, bool(a.colour))
        except Exception as e:  # noqa: BLE001 — what failed is the finding
            res["opened"], res["why"] = False, str(e)
            return
        res.update(opened=True, open_s=s.open_s, used=s.pipeline)
        stamps, colour_stamps, resample_s, shares = [], [], 0.0, []
        c0, t0 = cpu_s(), time.monotonic()
        try:
            while time.monotonic() - t0 < a.seconds:
                r = s.wait(1000)
                now = time.monotonic()
                if r < 0:
                    res["gone"] = True
                    break
                if r == 0:
                    continue
                stamps.append(now)
                if s.colour_fresh:
                    colour_stamps.append(now)
                t = time.perf_counter()
                d = s.app_depth()
                resample_s += time.perf_counter() - t
                if len(stamps) % 10 == 0:
                    shares.append(float((d > 0).mean()))
        finally:
            wall = time.monotonic() - t0
            res.update(frames=len(stamps), fps=rate(stamps), gaps_ms=gaps_ms(stamps),
                       cpu_cores=round((cpu_s() - c0) / max(wall, 1e-6), 2),
                       resample_ms=round(1000 * resample_s / max(len(stamps), 1), 3),
                       read_share=round(float(np.median(shares)), 3) if shares else None)
            if a.colour:
                res.update(colour_frames=len(colour_stamps), colour_fps=rate(colour_stamps))
            res["close_s"] = s.close()

    if a.thread == "main":
        run()
    else:
        t = threading.Thread(target=run, name="kinect2-probe")
        t.start()
        t.join()
    print(json.dumps(res), flush=True)
    return res


def step_pipelines(a) -> dict:
    lib = kinect2wire._load()
    have = kinect2wire._text(lib.hs_f2_pipelines).split(",")
    cases = []
    for pipeline in have:
        for thread in ("main", "background"):
            for colour in (0, 1):
                cmd = [sys.executable, __file__, "--out", str(a.out), "case", "--pipeline", pipeline,
                       "--thread", thread, "--colour", str(colour), "--seconds", str(a.seconds)]
                print(f"  {pipeline:10} {thread:10} colour {'on ' if colour else 'off'} …", end="",
                      flush=True)
                try:
                    p = subprocess.run(cmd, capture_output=True, text=True, check=False,
                                       timeout=a.seconds + CASE_GRACE_S)
                    last = [ln for ln in p.stdout.splitlines() if ln.startswith("{")]
                    got = json.loads(last[-1]) if last else {"pipeline": pipeline, "thread": thread,
                                                             "colour": bool(colour), "opened": False}
                    if p.returncode != 0:
                        got["exit"] = p.returncode
                        got["signal"] = (signal.Signals(-p.returncode).name
                                         if p.returncode < 0 else None)
                        got["stderr"] = p.stderr[-1500:]
                except subprocess.TimeoutExpired as e:
                    got = {"pipeline": pipeline, "thread": thread, "colour": bool(colour),
                           "hung": True, "stderr": (e.stderr or b"")[-1500:].decode("utf-8", "replace")
                           if isinstance(e.stderr, bytes) else str(e.stderr or "")[-1500:]}
                cases.append(got)
                print(" " + _case_line(got))
                time.sleep(2.0)          # the sensor lets go before the next case opens it
    return {"built": have, "seconds": a.seconds, "cases": cases}


def _case_line(c: dict) -> str:
    if c.get("hung"):
        return "HUNG"
    if c.get("signal"):
        return f"CRASHED ({c['signal']})"
    if not c.get("opened"):
        return f"did not open: {c.get('why', '')}"
    col = f", colour {c.get('colour_fps')} fps" if c.get("colour") else ""
    return (f"{c.get('fps')} fps (p95 gap {c['gaps_ms']['p95']} ms){col}, "
            f"{c.get('cpu_cores')} cores, resample {c.get('resample_ms')} ms")


def step_reopen(a) -> dict:
    rounds = []
    for _ in range(3):
        s = Stream(a.pipeline)
        got = sum(max(s.wait(1000), 0) for _ in range(30))
        rounds.append({"open_s": s.open_s, "frames_of_30": got, "close_s": s.close()})
        time.sleep(0.5)
    return {"pipeline": a.pipeline, "rounds": rounds,
            "ok": all(r["frames_of_30"] >= 20 for r in rounds)}


def step_snap(a) -> dict:
    s = Stream(a.pipeline, colour=True)
    label = a.label or "snap"
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < 3:          # the colour camera's exposure settles
            s.wait(1000, ir=True)
        end = time.monotonic() + 5
        while (s.wait(1000, ir=True) != 1 or not s.colour_fresh) and time.monotonic() < end:
            pass
        raw, ir, bgrx = s.depth.copy(), s.ir.copy(), s.bgrx.copy()
    finally:
        s.close()
    assert s.idx is not None
    app = kinect2wire.depth_mm(kinect2wire.resample(raw, s.idx))
    out = a.out
    to_png(out / f"{label}-libfreenect2-depth.png", depth_grey(raw))
    to_png(out / f"{label}-app-depth.png", depth_grey(app))
    to_png(out / f"{label}-app-ir.png", kinect2wire.ir_grey(kinect2wire.resample(ir, s.idx)))
    to_png(out / f"{label}-app-colour.png",
           np.ascontiguousarray(kinect2wire.resample(bgrx, s.idx)[..., 2::-1]))
    patch = centre_patch(app)
    read = patch[patch > 0]
    irv = ir[ir > 0]
    return {"label": label, "pictures": [f"{label}-{n}.png" for n in
                                         ("libfreenect2-depth", "app-depth", "app-ir", "app-colour")],
            "centre_median_m": round(float(np.median(read)) / 1000, 4) if read.size else None,
            "centre_read_share": round(float(read.size / patch.size), 3),
            "ir_p50": round(float(np.median(irv)), 1) if irv.size else None,
            "ir_p99": round(float(np.percentile(irv, 99)), 1) if irv.size else None,
            "read_share": round(float((app > 0).mean()), 3)}


def step_noise(a) -> dict:
    out = {}
    for filters in (True, False):
        s = Stream(a.pipeline, filters=filters)
        frames = []
        try:
            t0 = time.monotonic()
            while time.monotonic() - t0 < a.seconds:
                if s.wait(1000) == 1:
                    frames.append(s.app_depth())
        finally:
            s.close()
        flying = [f for f in (flying_share(x) for x in frames[::5]) if f is not None]
        out["filters_on" if filters else "filters_off"] = {
            "frames": len(frames), **temporal_noise(frames),
            "flying_share": round(float(np.median(flying)), 5) if flying else None,
            "read_share": round(float(np.mean([(f > 0).mean() for f in frames])), 3) if frames else None}
        time.sleep(1.0)
    return out


def step_colour(a) -> dict:
    s = Stream(a.pipeline, colour=True)
    lib, dev = s.lib, s.dev
    out: dict = {}
    try:
        def run(seconds: float) -> dict:
            stamps, cst = [], []
            t0 = time.monotonic()
            while time.monotonic() - t0 < seconds:
                if s.wait(1000) == 1:
                    stamps.append(time.monotonic())
                    if s.colour_fresh:
                        cst.append(time.monotonic())
            return {"depth_fps": rate(stamps), "colour_fps": rate(cst),
                    "exposure_ms": round(float(lib.hs_f2_color_exposure_ms(dev)), 3),
                    "gain": round(float(lib.hs_f2_color_gain(dev)), 3)}
        out["auto"] = run(a.seconds)
        lib.hs_f2_color_manual(dev, C.c_float(10.0), C.c_float(2.0))
        out["manual_10ms_gain2"] = run(a.seconds)
        lib.hs_f2_color_manual(dev, C.c_float(40.0), C.c_float(1.0))
        out["manual_40ms_gain1"] = run(a.seconds)
        lib.hs_f2_color_auto(dev, C.c_float(0.0))
        out["auto_again"] = run(a.seconds)
    finally:
        out["close_s"] = s.close()
    m = out["manual_10ms_gain2"]
    out["manual_taken"] = (abs(m["exposure_ms"] - 10.0) < 1.0 and abs(m["gain"] - 2.0) < 0.2)
    return out


def step_led(a) -> dict:
    s = Stream(a.pipeline)
    said = []
    try:
        for name, mode, start in (("off", 0, 0), ("on", 0, 1000), ("blink", 1, 1000), ("on", 0, 1000)):
            r = s.lib.hs_f2_led(s.dev, 0, mode, start, 0, 500)
            said.append({"led": name, "returned": r})
            print(f"  LED {name} — look at the sensor", flush=True)
            t0 = time.monotonic()
            while time.monotonic() - t0 < a.seconds:
                s.wait(500)
    finally:
        s.close()
    return {"sent": said, "seen": "ask the owner what the light did, in order: off, on, blink, on"}


def step_unplug(a) -> dict:
    s = Stream(a.pipeline)
    log = []
    t0 = time.monotonic()
    print("  streaming: pull the Kinect's USB cable now (or its power)", flush=True)
    timeouts = 0
    try:
        while time.monotonic() - t0 < a.seconds:
            r = s.wait(1000)
            if r == 1:
                timeouts = 0
                continue
            log.append({"t": round(time.monotonic() - t0, 2), "wait": r,
                        "said": kinect2wire._text(s.lib.hs_f2_said)})
            if r < 0:
                break
            timeouts += 1
            if timeouts >= 5:
                break
    finally:
        closer: dict = {}
        th = threading.Thread(target=lambda: closer.update(s=s.close()), daemon=True)
        th.start()
        th.join(10)
        closed = None if th.is_alive() else closer.get("s")
    return {"events": log, "noticed_as": "error" if any(e["wait"] < 0 for e in log)
            else "timeouts" if log else "nothing", "close_s": closed, "close_hung": closed is None}


def step_with360(a) -> dict:
    from hyperspace import kinect
    res: dict = {"v2": {}, "360": {}}

    def v2() -> None:
        try:
            s = Stream(a.pipeline)
        except Exception as e:  # noqa: BLE001
            res["v2"] = {"opened": False, "why": str(e)}
            return
        st = []
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.seconds:
            if s.wait(1000) == 1:
                st.append(time.monotonic())
        res["v2"] = {"opened": True, "fps": rate(st), "gaps_ms": gaps_ms(st), "close_s": s.close()}

    def k360() -> None:
        s = kinectwire.Sensor(kinect.Options(motor=False))
        try:
            s.open()
        except Exception as e:  # noqa: BLE001
            res["360"] = {"opened": False, "why": str(e)}
            return
        st = []
        t0 = time.monotonic()
        try:
            while time.monotonic() - t0 < a.seconds:
                if s.read() is not None:
                    st.append(time.monotonic())
        finally:
            s.close()
        res["360"] = {"opened": True, "fps": rate(st), "gaps_ms": gaps_ms(st)}

    ts = [threading.Thread(target=f) for f in (v2, k360)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    return res


def step_device(a) -> dict:
    """The app's own device, as the app runs a detected Xbox One Kinect."""
    d = kinect2.Kinect2Device("probe", {"pipeline": a.pipeline})
    d.open()
    seen = []
    try:
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.seconds:
            d.watch()
            d.poll(0.0, time.monotonic())
            time.sleep(0.25)
            t = d.telemetry
            seen.append({"t": round(time.monotonic() - t0, 2), "status": d.status, "fps": round(t.depth_fps, 1),
                         "points": t.points, "focal": round(t.focal, 2)})
        cloud = d.cloud
    finally:
        d.close()
    last = seen[-1] if seen else {}
    return {"status": last.get("status"), "fps": last.get("fps"), "points": last.get("points"),
            "focal": last.get("focal"), "cloud_points": None if cloud is None else cloud.n,
            "trace": seen[::4]}


def step_record(a) -> dict:
    from hyperspace import devices, kinect
    o = kinect2spec.Options.of({"near": 0.5, "far": 3.5})
    s = Stream(a.pipeline)
    clouds, pics, stamps = [], [], []
    try:
        end = time.monotonic() + 5
        while (left := end - time.monotonic()) > 0:
            s.wait(500)
            print(f"\r  recording in {left:4.1f} s", end="", flush=True)
        print(f"\r  recording {a.seconds:g} s …       ", flush=True)
        t0 = time.monotonic()
        while time.monotonic() - t0 < a.seconds:
            if s.wait(1000) != 1:
                continue
            d = s.app_depth()
            pts, _ = kinect.deproject(d, s.ir_params[0], o)
            clouds.append(pts)
            pics.append(d[::2, ::2].copy())
            stamps.append(time.monotonic() - t0)
    finally:
        s.close()
    if not clouds:
        return {"frames": 0}
    fps = rate(stamps) or 30.0
    view = {"focal": s.ir_params[0], "width": W, "height": H, "centre": o.centre,
            "mirror": 1 if o.mirror else 0, "step": o.step}
    path = a.out / f"{a.label or 'take'}.npz"
    devices.write_clouds(path, clouds, fps, depth=pics, view=view, accel=[None] * len(clouds))
    return {"file": path.name, "frames": len(clouds), "fps": fps, "mb": round(path.stat().st_size / 1e6, 1),
            "points_mean": round(float(np.mean([len(c) for c in clouds])), 0)}


def step_summary(a) -> dict:
    found = {}
    for name in STEPS:
        p = a.out / f"{name}.json"
        if p.exists():
            found[name] = json.loads(p.read_text())
    for p in sorted(a.out.glob("snap-*.json")):
        found[p.stem] = json.loads(p.read_text())
    return found


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--out", type=Path, default=Path("kinect2-spike"))
    sub = ap.add_subparsers(dest="step", required=True)
    for name in (*STEPS, "all", "summary", "case"):
        p = sub.add_parser(name)
        p.add_argument("--pipeline", default="auto")
        p.add_argument("--seconds", type=float, default={"pipelines": 10.0, "case": 10.0, "led": 4.0,
                                                         "unplug": 60.0, "record": 30.0}.get(name, 8.0))
        p.add_argument("--label", default="")
        if name == "case":
            p.add_argument("--thread", choices=("main", "background"), default="main")
            p.add_argument("--colour", type=int, default=0)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    if a.step == "case":
        step_case(a)
        return
    order = ("usb", "info", "pipelines", "reopen", "noise", "colour", "device", "summary") \
        if a.step == "all" else (a.step,)
    for name in order:
        print(f"== {name}", flush=True)
        fn = globals()[f"step_{name}"]
        try:
            got = fn(a)
        except Exception as e:  # noqa: BLE001 — a step that fails is a finding, and the following step still runs
            got = {"failed": f"{type(e).__name__}: {e}"}
        file = (f"snap-{a.label}.json" if name == "snap" and a.label
                else "findings.json" if name == "summary" else f"{name}.json")
        (a.out / file).write_text(json.dumps(got, indent=2, default=str) + "\n")
        if name != "pipelines":
            print(json.dumps(got, indent=2, default=str)[:4000], flush=True)
        print(f"   → {a.out / file}", flush=True)
        time.sleep(1.0)              # the sensor lets go before the next step opens it


if __name__ == "__main__":
    main()
