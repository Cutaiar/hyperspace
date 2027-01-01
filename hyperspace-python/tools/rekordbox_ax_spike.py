"""Measure whether Rekordbox's tempo and beat phase can be read off its screen.

Rekordbox is a JUCE app with JUCE's accessibility layer, so the text it
draws (each deck's title, BPM, tempo percent, elapsed and remaining time)
is readable through the macOS Accessibility API. This tool measures how
well: what the tree holds, what a read costs, how often each field really
changes, and whether a beat phase predicted from the elapsed-time text and
the track's own beatgrid (its ANLZ analysis file) lands on the beat.

Strictly a reader. It never performs an AX action, never sets an AX value,
never sends a key or a click, and never opens Rekordbox's database or
analysis files for writing: the library is read from a copy of
``master.db`` (and its WAL) made in a temporary folder. The reading, the
beatgrid and the playhead fit are the app's own (`hyperspace.rbscreen`,
`hyperspace.rbgrid`); this measures them.

Run from ``hyperspace-python/``::

    uv run python tools/rekordbox_ax_spike.py <command> [--out DIR] ...

Commands:

    discover   walk the window, print every element, emit each deck's locators
    cost       time single reads, a full poll, polling at set rates; CPU of both sides
    watch      poll for N seconds, log every change, AX notifications beside polling
    phase      predict the playing deck's beats from text + beatgrid, score them
               against kick onsets on an audio input and/or a Link session
    grid       resolve a track (title -> library -> ANLZ) and parse its beatgrid offline
    simulate   the phase pipeline on a modelled display, scored against the true beats
    inputs     listen briefly to each audio input and report its level

Every command writes JSON (and CSV where there is a time series) into
``--out`` (default ``~/Hyperspace/rekordbox-spike/<command>-<time>``) and
prints a short summary.

The host terminal needs Accessibility permission (System Settings ▸ Privacy
& Security ▸ Accessibility).
"""

from __future__ import annotations

import argparse
import csv
import ctypes
import ctypes.util
import json
import math
import statistics
import struct
import sys
import time
from dataclasses import asdict
from itertools import pairwise
from pathlib import Path

from hyperspace.rbgrid import (
    Grid,
    Library,
    PlayheadFit,
    linfit,
    parse_anlz,
)
from hyperspace.rbscreen import (
    AX,
    DECK_BUTTONS,
    K_AX_ERROR_INVALID_ELEMENT,
    LOCATORS,
    Layout,
    Reader,
    WindowGone,
    _clock,
    _text,
    deck_state,
    discover_layout,
    rekordbox_pid,
)

# ---------------------------------------------------------------- statistics

def pct(xs, q):
    """The q-th percentile (0–100) of xs by linear interpolation; None if empty."""
    xs = sorted(xs)
    if not xs:
        return None
    k = (len(xs) - 1) * q / 100.0
    lo, hi = math.floor(k), math.ceil(k)
    return xs[lo] + (xs[hi] - xs[lo]) * (k - lo)


def summary(xs, scale=1.0, digits=3):
    """Count, median, p5, p95, max and mean of xs, each times `scale`."""
    xs = [x * scale for x in xs]
    if not xs:
        return {"n": 0}
    r = lambda v: None if v is None else round(v, digits)
    return {"n": len(xs), "median": r(statistics.median(xs)), "p5": r(pct(xs, 5)),
            "p95": r(pct(xs, 95)), "max": r(max(xs)), "mean": r(statistics.fmean(xs))}


def grid_summary(g: Grid) -> dict:
    iv = [b - a for a, b in pairwise(g.times_s)]
    return {"beats": len(g.times_s),
            "first_beat_s": round(g.times_s[0], 4) if g.times_s else None,
            "last_beat_s": round(g.times_s[-1], 4) if g.times_s else None,
            "bpm_min": min(g.bpms) if g.bpms else None,
            "bpm_max": max(g.bpms) if g.bpms else None,
            "variable_tempo": len(set(g.bpms)) > 1,
            "interval_ms": summary(iv, 1e3, 2)}


def running_pid() -> int:
    pid = rekordbox_pid()
    if pid is None:
        sys.exit("Rekordbox is not running (no process named 'rekordbox')")
    return pid


def open_ax(pid: int) -> AX:
    try:
        axr = AX(pid)
    except ImportError:
        sys.exit("needs pyobjc-framework-ApplicationServices (a macOS dependency of the app)")
    if not axr.trusted:
        print("warning: this process is not trusted for Accessibility; reads will fail",
              file=sys.stderr)
    return axr


# ---------------------------------------------------------------- CPU

class _Timebase(ctypes.Structure):
    _fields_ = [("numer", ctypes.c_uint32), ("denom", ctypes.c_uint32)]


_libc = ctypes.CDLL(ctypes.util.find_library("System") or "/usr/lib/libSystem.B.dylib")
_tb = _Timebase()
_libc.mach_timebase_info(ctypes.byref(_tb))
_MACH_TO_S = _tb.numer / _tb.denom / 1e9
RUSAGE_INFO_V2 = 2


def proc_cpu_s(pid: int) -> float | None:
    """User + system CPU seconds a process has used (`proc_pid_rusage`).

    ``ri_user_time`` and ``ri_system_time`` sit at byte 16 and 24 of
    ``rusage_info_v2`` and count Mach absolute time units, which are not
    nanoseconds on Apple Silicon: they go through the timebase.
    """
    buf = ctypes.create_string_buffer(512)
    if _libc.proc_pid_rusage(pid, RUSAGE_INFO_V2, buf) != 0:
        return None
    user, system = struct.unpack_from("<QQ", buf.raw, 16)
    return (user + system) * _MACH_TO_S


def self_cpu_s() -> float:
    return time.process_time()


class CpuMeter:
    """CPU percent of Rekordbox and of this process between `start` and `stop`."""

    def __init__(self, pid: int):
        self.pid = pid

    def start(self):
        self.t0, self.rb0, self.me0 = time.perf_counter(), proc_cpu_s(self.pid), self_cpu_s()

    def stop(self) -> dict:
        dt = time.perf_counter() - self.t0
        rb1, me1 = proc_cpu_s(self.pid), self_cpu_s()
        rb = None if rb1 is None or self.rb0 is None else 100.0 * (rb1 - self.rb0) / dt
        return {"seconds": round(dt, 2), "rekordbox_cpu_pct": None if rb is None else round(rb, 2),
                "spike_cpu_pct": round(100.0 * (me1 - self.me0) / dt, 2)}


# ---------------------------------------------------------------- Accessibility

# ---------------------------------------------------------------- library and beatgrid

# ---------------------------------------------------------------- playhead fit

# ---------------------------------------------------------------- references

class AudioRef:
    """Kick onsets heard on an audio input, stamped in perf_counter time."""

    def __init__(self, device, channels=None, rate=48000):
        import numpy as np
        import sounddevice as sd
        self.np, self.sd = np, sd
        info = sd.query_devices(device, "input")
        self.name = info["name"]
        self.ch = channels or min(2, int(info["max_input_channels"]))
        self.rate = rate
        self.blocks: list = []
        self.stream = sd.InputStream(device=device, channels=self.ch, samplerate=rate,
                                     blocksize=256, dtype="float32", latency="low",
                                     callback=self._cb)

    def _cb(self, data, frames, t, status):
        self.blocks.append((t.inputBufferAdcTime, data.mean(axis=1).copy()))

    def start(self):
        self.stream.start()
        self.offset = self._clock_offset()

    def _clock_offset(self):
        """perf_counter − the stream's clock, the median of a few paired reads."""
        xs = []
        for _ in range(9):
            a = time.perf_counter()
            st = self.stream.time
            b = time.perf_counter()
            xs.append(0.5 * (a + b) - st)
        return statistics.median(xs)

    def stop(self):
        self.offset_end = self._clock_offset()
        self.stream.stop()
        self.stream.close()

    def onsets(self) -> tuple[list[float], dict]:
        """Kick onsets (perf_counter s) and facts about the capture.

        The signal is band-passed to 35–160 Hz with smooth skirts (a hard
        FFT mask rings ahead of each kick), rectified into 1 ms frames, and
        each envelope peak above −60 dBFS and 30 dB of the loudest that
        stands out of its second keeps the moment
        its rise first crossed half the peak: a point on the kick's attack
        that does not move with its level.
        """
        np = self.np
        if not self.blocks:
            return [], {"device": self.name, "samples": 0}
        t0 = self.blocks[0][0]
        x = np.concatenate([b for _, b in self.blocks]).astype("float64")
        n = len(x)
        spec = np.fft.rfft(x)
        f = np.fft.rfftfreq(n, 1.0 / self.rate)
        spec *= (1.0 / (1.0 + (f / 160.0) ** 8)) * (1.0 - 1.0 / (1.0 + (f / 35.0) ** 4))
        low = np.fft.irfft(spec, n)
        hop = max(1, int(self.rate / 1000))                          # 1 ms
        frames = n // hop
        env = np.abs(low[:frames * hop]).reshape(frames, hop).max(axis=1)
        env = np.convolve(env, np.ones(4) / 4, mode="full")[:frames]  # causal 4 ms smoothing
        peak = float(env.max()) if frames else 0.0
        floor = peak * 10 ** (-30 / 20)
        win = 1000                                                    # frames in a second
        out, last = [], -1e9
        for i in range(1, frames - 1):
            if env[i] < max(floor, 1e-3) or env[i] < env[i - 1] or env[i] < env[i + 1]:
                continue
            lo, hi = max(0, i - 80), min(frames, i + 80)
            if env[i] < env[lo:hi].max():
                continue
            ctx = env[max(0, i - win):min(frames, i + win)]
            if env[i] < 2.0 * float(np.median(ctx)):
                continue
            j = i
            while j > 0 and env[j] > 0.5 * env[i] and i - j < 80:
                j -= 1
            ts = t0 + j * hop / self.rate
            if ts - last < 0.15:
                continue
            out.append(ts + self.offset)
            last = ts
        peak_db = 20 * math.log10(peak + 1e-12)
        facts = {"device": self.name, "channels": self.ch, "seconds": round(n / self.rate, 1),
                 "low_band_peak_dbfs": round(peak_db, 1), "onsets": len(out),
                 "clock_offset_drift_ms": round((self.offset_end - self.offset) * 1e3, 3),
                 "input_latency_s": self.stream.latency}
        return out, facts


class LinkRef:
    """An Ableton Link session's beat, heard by `hyperspace.linkfollow.Follower`."""

    def __init__(self):
        from hyperspace.linkfollow import Follower
        self.f = Follower(time.perf_counter)
        self.snaps: list = []

    def sample(self):
        tl, off = self.f.timeline(), self.f.offset_us
        if tl is not None and off is not None:
            self.snaps.append((time.perf_counter(), tl, off))

    def beat_at(self, t: float):
        """(bpm, beat) at perf_counter time t from the snapshot nearest before it."""
        best = None
        for s in self.snaps:
            if s[0] <= t + 0.05:
                best = s
        if best is None:
            return None
        _, tl, off = best
        return tl.bpm, tl.beat_at(t * 1e6 + off)

    def close(self):
        self.f.close()


# ---------------------------------------------------------------- output

def out_dir(args, cmd) -> Path:
    d = Path(args.out) if args.out else (
        Path.home() / "Hyperspace" / "rekordbox-spike" / f"{cmd}-{time.strftime('%Y%m%d-%H%M%S')}")
    d.mkdir(parents=True, exist_ok=True)
    return d


def write_json(d: Path, name: str, obj):
    p = d / name
    p.write_text(json.dumps(obj, indent=2, default=str))
    return p


def describe(layout: Layout) -> dict:
    return {
        "decks": [{k: ([x.sig() for x in v] if isinstance(v, list) else v.sig())
                   for k, v in fields.items()} for fields in layout.decks],
        "globals": {k: ([x.sig() for x in v] if isinstance(v, list) else v.sig())
                    for k, v in layout.globals.items()},
        "missing": layout.missing,
        "locators": LOCATORS,
    }


# ---------------------------------------------------------------- discover

def cmd_discover(args):
    axr = open_ax(running_pid())
    layout, walk_ms = discover_layout(axr)
    d = out_dir(args, "discover")
    roles: dict = {}
    for n in layout.nodes:
        roles[n.role] = roles.get(n.role, 0) + 1
    write_json(d, "tree.json", [n.sig() for n in layout.nodes])
    deep = {}
    for fields in layout.decks:
        for name in ("master", "beat_sync", "play", "master_tempo"):
            n = fields.get(name)
            if n is None:
                continue
            _err, names = axr.AS.AXUIElementCopyAttributeNames(n.ref, None)
            attrs = {}
            for a in names or ():
                if a in ("AXParent", "AXWindow", "AXTopLevelUIElement", "AXChildren",
                         "AXChildrenInNavigationOrder"):
                    continue
                e, v = axr.get(n.ref, a)
                attrs[a] = _text(axr._clean(v)) if e == 0 else f"<error {e}>"
            deep.setdefault(name, []).append(attrs)
    report = {"walk_ms": round(walk_ms, 1), "elements": len(layout.nodes), "roles": roles,
              "layout": describe(layout), "all_attributes": deep}
    write_json(d, "discover.json", report)
    if args.print_tree:
        for n in layout.nodes:
            print(f"{n.index:4d} {'.'.join(map(str, n.path)):>10} {n.role:<14} "
                  f"{(n.title or '')!r:<16.16} {(n.value or '')!r:<20.20} "
                  f"{n.size or ''!s:<10} {(n.help or '')[:50]}")
    print(f"walked {len(layout.nodes)} elements in {walk_ms:.1f} ms; roles {roles}")
    for k, fields in enumerate(layout.decks):
        print(f"deck {k + 1}:")
        for name, n in fields.items():
            if isinstance(n, list):
                print(f"  {name:<18} {[x.value for x in n]}  (index {[x.index for x in n]})")
            else:
                print(f"  {name:<18} {n.value!r:<24} index {n.index:<4} {n.role} {n.size}")
    for name, n in layout.globals.items():
        vals = [x.value for x in n] if isinstance(n, list) else n.value
        print(f"global {name:<14} {vals}")
    print("not found:", layout.missing or "nothing")
    print(f"-> {d}")


# ---------------------------------------------------------------- cost

FAST_FIELDS = ["elapsed", "elapsed_tenths"]
PHASE_FIELDS = ["title", "elapsed", "elapsed_tenths", "remaining", "remaining_tenths", "bpm", "tempo"]
MINIMAL_FIELDS = ["elapsed", "elapsed_tenths", "bpm", "tempo"]


def _fields(args):
    f = getattr(args, "fields", None)
    if not f:
        return None
    if f == "minimal":
        return MINIMAL_FIELDS
    if f == "phase":
        return PHASE_FIELDS
    return [x.strip() for x in f.split(",") if x.strip()]


def _decks(args):
    d = getattr(args, "decks", None)
    return None if not d else {int(x) - 1 for x in d.split(",")}


def time_calls(fn, n):
    xs = []
    for _ in range(n):
        t = time.perf_counter()
        fn()
        xs.append(time.perf_counter() - t)
    return xs


def cmd_cost(args):
    pid = running_pid()
    axr = open_ax(pid)
    d = out_dir(args, "cost")
    walks = [discover_layout(axr)[1] for _ in range(5)]
    reader = Reader(axr, decks=_decks(args), extras=False, fields=_fields(args))
    items = reader.items
    res: dict = {"elements": len(reader.layout.nodes), "fields_per_poll": len(items),
                 "fields": sorted({name for _, name, _ in items}),
                 "walk_ms": summary(walks, 1.0, 2), "missing": reader.layout.missing}

    single = {}
    for dk, name, n in items:
        xs = time_calls(lambda n=n: axr.value(n.ref), args.reps)
        single[f"deck{dk + 1}.{name}"] = summary(xs, 1e6, 1)
    res["single_read_us"] = single
    all_single = [v["median"] for v in single.values() if v.get("n")]
    res["single_read_us_overall_median"] = round(statistics.median(all_single), 1) if all_single else None
    multi = time_calls(lambda: axr.many(items[0][2].ref, ["AXValue"]), args.reps) if items else []
    res["multiple_attribute_call_us"] = summary(multi, 1e6, 1)
    res["poll_ms"] = summary(time_calls(reader.read, args.reps), 1e3, 3)
    res["structure_check_us"] = summary(time_calls(reader.structure_changed, args.reps), 1e6, 1)

    cpu = CpuMeter(pid)
    cpu.start()
    time.sleep(args.seconds)
    res["idle"] = cpu.stop()
    print(f"Rekordbox idle CPU {res['idle']['rekordbox_cpu_pct']} %")

    rates = {}
    for hz in [float(x) for x in args.rates.split(",")]:
        period = 1.0 / hz
        polls, late = [], 0
        cpu.start()
        t_end = time.perf_counter() + args.seconds
        nxt = time.perf_counter()
        while nxt < t_end:
            t = time.perf_counter()
            reader.read()
            polls.append(time.perf_counter() - t)
            nxt += period
            wait = nxt - time.perf_counter()
            if wait > 0:
                time.sleep(wait)
            else:
                late += 1
        c = cpu.stop()
        c.update({"target_hz": hz, "achieved_hz": round(len(polls) / c["seconds"], 2),
                  "late_polls": late, "poll_ms": summary(polls, 1e3, 3)})
        if res["idle"]["rekordbox_cpu_pct"] is not None and c["rekordbox_cpu_pct"] is not None:
            c["rekordbox_cpu_delta_pct"] = round(c["rekordbox_cpu_pct"] - res["idle"]["rekordbox_cpu_pct"], 2)
        rates[str(hz)] = c
        print(f"{hz:>6.0f} Hz: achieved {c['achieved_hz']} Hz, poll median "
              f"{c['poll_ms'].get('median')} ms p95 {c['poll_ms'].get('p95')} ms, "
              f"Rekordbox {c['rekordbox_cpu_pct']} % (Δ {c.get('rekordbox_cpu_delta_pct')}), "
              f"spike {c['spike_cpu_pct']} %")
    res["rates"] = rates

    stale = {"invalid": 0, "checked": 0}
    for _, _, n in items:
        err, _ = axr.get(n.ref, "AXRole")
        stale["checked"] += 1
        stale["invalid"] += err == K_AX_ERROR_INVALID_ELEMENT
    fresh, _ = discover_layout(axr)
    fresh_items = reader._select(fresh.poll_set())
    same = sum(1 for (a, b) in zip(items, fresh_items) if a[1] == b[1] and axr.equal(a[2].ref, b[2].ref))
    stale.update({"fresh_walk_same_elements": same, "of": len(items),
                  "structure_changed": reader.structure_changed(),
                  "rediscoveries": reader.rediscoveries, "read_errors": reader.errors})
    res["stale"] = stale
    write_json(d, "cost.json", res)
    print(f"walk {res['walk_ms']['median']} ms; single read median "
          f"{res['single_read_us_overall_median']} µs; full poll ({len(items)} fields) median "
          f"{res['poll_ms']['median']} ms p95 {res['poll_ms']['p95']} ms")
    print(f"cached refs still valid: {stale['checked'] - stale['invalid']}/{stale['checked']}, "
          f"same as a fresh walk: {same}/{len(items)}")
    print(f"-> {d}")


# ---------------------------------------------------------------- watch

class Observer:
    """AX notifications for a set of elements, stamped as the run loop delivers them."""

    NOTES = ("AXValueChanged", "AXTitleChanged", "AXUIElementDestroyed", "AXLayoutChanged",
             "AXCreated")

    def __init__(self, axr: AX, items):
        import objc
        from CoreFoundation import CFRunLoopAddSource, CFRunLoopGetCurrent, kCFRunLoopDefaultMode
        AS = axr.AS
        self.events: list = []
        self.keys = {}

        @objc.callbackFor(AS.AXObserverCreate)
        def cb(observer, element, notification, refcon):
            t = time.perf_counter()
            key = next((k for k, el in self.keys.items() if axr.equal(el, element)), None)
            _err, v = axr.value(element)
            self.events.append((t, key, str(notification), v))

        self._cb = cb
        err, self.obs = AS.AXObserverCreate(axr.pid, cb, None)
        self.registered = {}
        if err:
            self.error = err
            return
        self.error = None
        for note in self.NOTES:
            self.registered[f"app:{note}"] = AS.AXObserverAddNotification(self.obs, axr.app, note, None)
        for d, name, n in items:
            self.keys[(d, name)] = n.ref
            e = AS.AXObserverAddNotification(self.obs, n.ref, "AXValueChanged", None)
            self.registered[f"{d}:{name}"] = e
        CFRunLoopAddSource(CFRunLoopGetCurrent(), AS.AXObserverGetRunLoopSource(self.obs),
                           kCFRunLoopDefaultMode)


class MidiLog:
    """Every message from a MIDI input, stamped on arrival (mido's callback thread)."""

    def __init__(self, match: str):
        import mido
        names = [n for n in mido.get_input_names() if match.lower() in n.lower()]
        self.name = names[0] if names else None
        self.msgs: list = []
        self.port = mido.open_input(self.name, callback=self._cb) if self.name else None

    def _cb(self, msg):
        self.msgs.append((time.perf_counter(), msg.dict()))

    def close(self):
        if self.port is not None:
            self.port.close()


def run_loop_for(seconds: float):
    from CoreFoundation import CFRunLoopRunInMode, kCFRunLoopDefaultMode
    if seconds > 0:
        CFRunLoopRunInMode(kCFRunLoopDefaultMode, seconds, False)


def cmd_watch(args):
    pid = running_pid()
    axr = open_ax(pid)
    d = out_dir(args, "watch")
    reader = Reader(axr, decks=_decks(args), extras=args.extras, fields=_fields(args))
    obs = Observer(axr, reader.items) if not args.no_notify else None
    midi = MidiLog(args.midi) if args.midi else None
    lib = Library() if not args.no_library else None
    period = 1.0 / args.rate
    rows, polls = [], []
    last: dict = {}
    tracks: dict = {}
    bpm_checks = []
    cpu = CpuMeter(pid)
    cpu.start()
    t0 = time.perf_counter()
    nxt, t_end = t0, t0 + args.seconds
    last_struct = t0
    print(f"watching {len(reader.items)} fields at {args.rate:g} Hz for {args.seconds:g} s "
          f"(notifications {'off' if obs is None else 'on'}, MIDI {midi.name if midi else 'off'})")
    while nxt < t_end:
        t = time.perf_counter()
        vals = reader.read()
        t1 = time.perf_counter()
        polls.append(t1 - t)
        stamp = 0.5 * (t + t1)
        for k, v in vals.items():
            if last.get(k, "\0") != v:
                rows.append((stamp, "poll", k[0] + 1, k[1], v))
                last[k] = v
        if args.deep and len(polls) % 6 == 1:
            for k, v in deep_attrs(axr, reader.layout).items():
                if last.get(k, "\0") != v:
                    rows.append((stamp, "poll", k[0] + 1, k[1], v))
                    last[k] = v
        if t - last_struct > 1.0:
            last_struct = t
            if reader.structure_changed():
                reader.rediscover("container child count changed")
                rows.append((t, "rediscover", 0, "layout", str(len(reader.layout.nodes))))
        for dk in range(len(reader.layout.decks)):
            s = deck_state(vals, dk)
            if lib is not None and s["title"] and s["title"] not in tracks:
                length = None
                if s["elapsed_s"] is not None and s["remaining_s"] is not None:
                    length = s["elapsed_s"] + s["remaining_s"]
                found = lib.find(s["title"], length)
                tracks[s["title"]] = found[0] if found else None
            tr = tracks.get(s["title"])
            if tr is not None and tr.bpm and s["bpm"] and s["tempo_pct"] is not None:
                bpm_checks.append((stamp, dk + 1, s["bpm"], tr.bpm * (1 + s["tempo_pct"] / 100.0)))
        nxt += period
        run_loop_for(nxt - time.perf_counter())
    cpu_res = cpu.stop()
    if midi:
        midi.close()
    if lib:
        lib.close()

    with open(d / "changes.csv", "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(["t", "source", "deck", "field", "value"])
        for r in rows:
            w.writerow([f"{r[0] - t0:.4f}", *r[1:]])
        for e in (obs.events if obs else []):
            k = e[1] or (0, "?")
            w.writerow([f"{e[0] - t0:.4f}", f"notify:{e[2]}", k[0] + 1 if e[1] else 0, k[1], e[3]])
    if midi:
        write_json(d, "midi.json", [(round(t - t0, 4), m) for t, m in midi.msgs])

    fields = {}
    by_field: dict = {}
    for t, src, dk, name, v in rows:
        if src == "poll":
            by_field.setdefault((dk, name), []).append((t, v))
    for (dk, name), ch in sorted(by_field.items()):
        ts = [t for t, _ in ch[1:]]                    # the first row is the initial read
        iv = [b - a for a, b in pairwise(ts)]
        fields[f"{_label(dk)}.{name}"] = {"changes": len(ts),
                                      "changes_per_s": round(len(ts) / args.seconds, 3),
                                      "interval_ms": summary(iv, 1e3, 1),
                                      "last": ch[-1][1]}
    elapsed_fit = {}
    for (dk, name), ch in by_field.items():
        if name != "elapsed_tenths":
            continue
        pos_rows = [(t, _clock(_last_before(by_field.get((dk, "elapsed"), []), t), v)) for t, v in ch[1:]]
        pos_rows = [(t, p) for t, p in pos_rows if p is not None]
        segs = _segments(pos_rows)
        for i, seg in enumerate(segs):
            if len(seg) < 10:
                continue
            _a, r, res = linfit([t for t, _ in seg], [p for _, p in seg])
            elapsed_fit[f"{_label(dk)}.segment{i}"] = {
                "events": len(seg), "seconds": round(seg[-1][0] - seg[0][0], 2),
                "rate": round(r, 5), "residual_ms": summary([abs(x) for x in res], 1e3, 2)}
    notify = None
    if obs is not None:
        counts: dict = {}
        for _, k, note, _ in obs.events:
            counts[note] = counts.get(note, 0) + 1
        lags = []
        for t, k, note, v in obs.events:
            if k is None or note != "AXValueChanged":
                continue
            ch = by_field.get((k[0] + 1, k[1]), [])
            nxt_poll = next((pt for pt, pv in ch if pt >= t and pv == v), None)
            if nxt_poll is not None:
                lags.append(nxt_poll - t)
        notify = {"registration_errors": {k: v for k, v in obs.registered.items() if v},
                  "registered_ok": sum(1 for v in obs.registered.values() if v == 0),
                  "events": counts, "poll_minus_notify_ms": summary(lags, 1e3, 2)}
    bpm_diff = [abs(a - b) for _, _, a, b in bpm_checks]
    midi_lag = _midi_lag(midi, by_field, args) if midi else None
    res = {"rate_hz": args.rate, "seconds": args.seconds, "polls": len(polls),
           "poll_ms": summary(polls, 1e3, 3), "cpu": cpu_res, "fields": fields,
           "elapsed_fit": elapsed_fit, "notifications": notify,
           "bpm_text_vs_library": {"checks": len(bpm_checks), "abs_diff": summary(bpm_diff, 1, 3)},
           "tracks": {k: (asdict(v) if v else None) for k, v in tracks.items()},
           "library_error": lib.error if lib else None,
           "midi": midi_lag, "rediscoveries": reader.rediscoveries,
           "read_errors": reader.errors, "missing": reader.layout.missing}
    write_json(d, "watch.json", res)
    print(f"{len(polls)} polls, median {res['poll_ms'].get('median')} ms; "
          f"Rekordbox CPU {cpu_res['rekordbox_cpu_pct']} %, spike {cpu_res['spike_cpu_pct']} %")
    for k, v in fields.items():
        if v["changes"]:
            print(f"  {k:<28} {v['changes']:>5} changes  {v['changes_per_s']:>7} /s  "
                  f"interval median {v['interval_ms'].get('median')} ms p95 {v['interval_ms'].get('p95')}")
    for k, v in elapsed_fit.items():
        print(f"  elapsed fit {k}: rate {v['rate']}, |residual| median "
              f"{v['residual_ms'].get('median')} ms p95 {v['residual_ms'].get('p95')} ms")
    if notify is not None:
        print(f"  notifications: registered {notify['registered_ok']}, events {notify['events'] or 'none'}")
    if bpm_checks:
        print(f"  BPM text vs library BPM × (1 + tempo%): |diff| median "
              f"{res['bpm_text_vs_library']['abs_diff']['median']} p95 {res['bpm_text_vs_library']['abs_diff']['p95']}")
    if midi_lag:
        print(f"  MIDI → text lag: {midi_lag}")
    if reader.rediscoveries:
        print(f"  re-discoveries: {len(reader.rediscoveries)}")
    print(f"-> {d}")


DEEP_SKIP = ("AXParent", "AXWindow", "AXTopLevelUIElement", "AXChildren",
             "AXChildrenInNavigationOrder", "AXFrame", "AXPosition", "AXSize", "AXHelp")


def deep_attrs(axr: AX, layout: Layout) -> dict:
    """{(deck, 'button.AXAttr'): text} for every attribute of each deck's buttons,
    to see which, if any, says a deck is master or playing."""
    out = {}
    for dk, fields in enumerate(layout.decks):
        for name in DECK_BUTTONS:
            n = fields.get(name)
            if n is None:
                continue
            _err, names = axr.AS.AXUIElementCopyAttributeNames(n.ref, None)
            names = [a for a in (names or ()) if a not in DEEP_SKIP]
            _, vals = axr.many(n.ref, names)
            for a, v in zip(names, vals):
                out[(dk, f"{name}.{a}")] = _text(v)
    return out


def _label(deck: int) -> str:
    """'deck1', 'deck2' … for a 1-based deck; 'global' for 0."""
    return f"deck{deck}" if deck > 0 else "global"


def _last_before(rows, t):
    v = None
    for rt, rv in rows:
        if rt <= t + 1e-9:
            v = rv
        else:
            break
    return v


def _segments(pos_rows, jump=0.35):
    """Split (t, pos) rows where the position jumps or stalls."""
    segs, cur = [], []
    for t, p in pos_rows:
        if cur and (p - cur[-1][1] > jump or p < cur[-1][1] or t - cur[-1][0] > 0.5):
            segs.append(cur)
            cur = []
        cur.append((t, p))
    if cur:
        segs.append(cur)
    return segs


def _midi_lag(midi, by_field, args):
    """Lag from a MIDI control change to the next change of a tempo or BPM text."""
    ccs = {int(x) for x in args.tempo_cc.split(",")}
    moves = [(t, m) for t, m in midi.msgs if m.get("type") == "control_change" and m.get("control") in ccs]
    plays = [(t, m) for t, m in midi.msgs if m.get("type") == "note_on" and m.get("note") == args.play_note
             and m.get("velocity", 0) > 0]
    out = {"port": midi.name, "messages": len(midi.msgs), "tempo_moves": len(moves), "play_presses": len(plays)}
    lags = []
    tempo_changes = sorted(t for (dk, name), ch in by_field.items()
                           if name in ("bpm",) or name.startswith("tempo_")
                           for t, _ in ch[1:])
    abs_t = [t for t, _ in moves]          # perf_counter s, as the text changes are
    for tc in tempo_changes:
        prev = [t for t in abs_t if t <= tc and tc - t < 0.3]
        if prev:
            lags.append(tc - prev[-1])
    out["tempo_text_lag_ms"] = summary(lags, 1e3, 1)
    start_lags = []
    el = sorted(t for (dk, name), ch in by_field.items() if name == "elapsed_tenths" for t, _ in ch[1:])
    for tp, _ in plays:
        nxt = next((t for t in el if t > tp), None)
        if nxt is not None and nxt - tp < 1.0:
            start_lags.append(nxt - tp)
    out["play_to_elapsed_change_ms"] = summary(start_lags, 1e3, 1)
    return out


# ---------------------------------------------------------------- phase

LIVE_S = 0.1          # the live line's redraw interval
FLASH = 1 / 6         # the live line's beat block is lit for this fraction of a beat


def _live_line(vals: dict, n_decks: int, only, live: dict) -> None:
    """One terminal line, redrawn in place: per loaded deck its BPM and tempo
    texts, the elapsed text, the fitted playhead and bar.beat off the grid,
    and a block lit at the start of each beat."""
    parts = []
    for dk in range(n_decks):
        if only is not None and dk != only:
            continue
        s = deck_state(vals, dk)
        if not s["title"] or s["title"] == "Not Loaded.":
            continue
        tempo = f"{s['tempo_pct']:+.1f}%" if s["tempo_pct"] is not None else "?"
        el = f"{s['elapsed_s']:6.1f}" if s["elapsed_s"] is not None else "   ?  "
        text = f"D{dk + 1} {s['bpm'] or 0:6.2f} {tempo:>6} el {el}"
        if dk in live:
            here, grid = live[dk]
            i = grid.index_after(here) - 1
            if 0 <= i < len(grid.times_s):
                frac = (here - grid.times_s[i]) / (grid.period_at(i) or 0.5)
                bar = sum(1 for b in grid.beat_in_bar[:i + 1] if b == 1)
                lit = "█" if frac < FLASH else "·"
                text += f" fit {here:7.2f} {bar:3d}.{grid.beat_in_bar[i]} {lit}"
            else:
                text += f" fit {here:7.2f}  (off grid)"
        else:
            text += " (no fit: not playing, or no grid)"
        parts.append(text)
    line = "   |   ".join(parts) or "no deck loaded"
    sys.stdout.write("\r\x1b[2K" + line)
    sys.stdout.flush()


def cmd_phase(args):
    pid = running_pid()
    axr = open_ax(pid)
    d = out_dir(args, "phase")
    deck_choice = None if args.deck == "auto" else int(args.deck) - 1
    only = None if deck_choice is None else {deck_choice}
    fast = Reader(axr, decks=only, fields=FAST_FIELDS)
    slow = Reader(axr, decks=only, fields=[f for f in PHASE_FIELDS if f not in FAST_FIELDS])
    reader = fast
    lib = Library()
    audio = AudioRef(args.input) if args.input else None
    link = LinkRef() if args.link else None
    fits = {}
    prev_pos: dict = {}
    prev_t = time.perf_counter()
    grids: dict = {}
    tracks: dict = {}
    predictions: dict = {}           # (deck, title, beat index) → dict
    fit_log = []
    period = 1.0 / args.rate
    vals: dict = {}
    tick = 0
    poll_s = []
    cpu = CpuMeter(pid)
    if audio:
        audio.start()
    t0 = time.perf_counter()
    nxt, t_end = t0, t0 + args.seconds
    print(f"phase: {args.seconds:g} s at {args.rate:g} Hz; reference "
          f"{'audio ' + audio.name if audio else ''}{' + ' if audio and link else ''}{'Link' if link else ''}"
          f"{'none' if not audio and not link else ''}")
    cpu.start()
    live: dict = {}                  # deck → (fitted playhead s, grid)
    live_at = 0.0
    while nxt < t_end:
        if tick % args.slow_every == 0:
            vals.update(slow.read())
        tick += 1
        t = time.perf_counter()
        vals.update(fast.read())
        t1 = time.perf_counter()
        poll_s.append(t1 - t)
        if link:
            link.sample()
        for dk in range(len(reader.layout.decks)):
            if deck_choice is not None and dk != deck_choice:
                continue
            s = deck_state(vals, dk)
            title = s["title"]
            if not title or title == "Not Loaded.":
                continue
            if title not in tracks:
                length = (s["elapsed_s"] + s["remaining_s"]
                          if s["elapsed_s"] is not None and s["remaining_s"] is not None else None)
                found = lib.find(title, length)
                tracks[title] = found[0] if found else None
                grids[title] = parse_anlz(found[0].anlz)[0] if found and found[0].anlz else None
                print(f"deck {dk + 1}: {title!r} → "
                      f"{asdict(tracks[title]) if tracks[title] else 'not in library'}; "
                      f"grid {len(grids[title].times_s) if grids[title] else 'none'} beats")
            fit = fits.setdefault(dk, PlayheadFit(window_s=args.window))
            grid = grids.get(title)
            pos = s["elapsed_s"]
            rate_hint = None
            if args.rate_from == "tempo" and s["tempo_pct"] is not None:
                rate_hint = 1 + s["tempo_pct"] / 100.0
            elif args.rate_from == "bpm" and grid and s["bpm"] and pos is not None:
                gb = grid.bpm_at(pos)
                rate_hint = s["bpm"] / gb if gb else None
            fit.observe(prev_t, 0.5 * (t + t1), pos, prev_pos.get(dk), rate_hint)
            prev_pos[dk] = pos
            f = fit.fit(rate_hint)
            if f is None or grid is None:
                continue
            a, r, rms = f
            free = fit.fit(None)
            now = 0.5 * (t + t1)
            here = a + r * now
            fit_log.append((now - t0, dk + 1, round(here, 4), round(r, 6),
                            round(free[1], 6) if free else None, round(rms * 1e3, 2),
                            s["tempo_pct"], s["bpm"]))
            predict(predictions, (dk, title), dk + 1, grid, a, r, rms, now, args.lead)
            live[dk] = (here, grid)
        if args.live and t1 - live_at >= LIVE_S:
            live_at = t1
            _live_line(vals, len(reader.layout.decks), deck_choice, live)
        prev_t = 0.5 * (t + t1)
        nxt += period
        w = nxt - time.perf_counter()
        if w > 0:
            time.sleep(w)
    cpu_res = cpu.stop()
    if args.live:
        print()
    if audio:
        audio.stop()
    preds = sorted(predictions.values(), key=lambda p: p["t"])
    res = {"seconds": args.seconds, "rate_hz": args.rate, "rate_from": args.rate_from,
           "window_s": args.window, "library_error": lib.error,
           "tracks": {k: (asdict(v) if v else None) for k, v in tracks.items()},
           "grids": {k: (grid_summary(g) if g else None) for k, g in grids.items()},
           "fit_resets": {str(k + 1): f.resets for k, f in fits.items()},
           "fast_poll_ms": summary(poll_s, 1e3, 3), "cpu": cpu_res,
           "slow_every": args.slow_every, "untorn_reads": fast.tears,
           "rediscoveries": fast.rediscoveries + slow.rediscoveries,
           "predicted_beats": len(preds),
           "lead_ms": summary([p["lead_ms"] for p in preds], 1, 1),
           "fit_rms_ms": summary([p["fit_rms_ms"] for p in preds], 1, 2)}
    if fit_log:
        res["rate_free_vs_used"] = summary([abs(x[4] - x[3]) for x in fit_log if x[4] is not None], 1, 6)
    decks_seen = sorted({p["deck"] for p in preds})
    if audio:
        onsets, facts = audio.onsets()
        res["audio"] = facts
        for dk in decks_seen:
            res["audio"][f"deck{dk}"] = score([p for p in preds if p["deck"] == dk], onsets, "audio")
        _write_times(d / "onsets.csv", [(o - t0,) for o in onsets], ["t"])
    if link:
        res["link"] = {"snapshots": len(link.snaps)}
        for dk in decks_seen:
            errs = []
            mine = [p for p in preds if p["deck"] == dk]
            for p in mine:
                b = link.beat_at(p["t"])
                if b is None:
                    continue
                bpm, beat = b
                ph = beat - round(beat)
                errs.append((p["t"], ph * 60.0 / bpm))
                p["link_err_ms"] = round(ph * 60e3 / bpm, 2)
            res["link"][f"deck{dk}"] = _err_stats(errs, len(mine))
        link.close()
    lib.close()
    _write_times(d / "predicted.csv",
                 [(p["t"] - t0, p["deck"], p["beat"], p["beat_in_bar"], round(p["lead_ms"], 2),
                   round(p["rate"], 6), round(p["fit_rms_ms"], 2), p.get("audio_err_ms", ""),
                   p.get("link_err_ms", "")) for p in preds],
                 ["t", "deck", "beat", "beat_in_bar", "lead_ms", "rate", "fit_rms_ms",
                  "audio_err_ms", "link_err_ms"])
    _write_times(d / "fit.csv", fit_log,
                 ["t", "deck", "pos_s", "rate_used", "rate_free", "fit_rms_ms", "tempo_pct", "bpm"])
    write_json(d, "phase.json", res)
    print(f"predicted {len(preds)} beats; lead {res['lead_ms'].get('median')} ms; "
          f"fit rms {res['fit_rms_ms'].get('median')} ms")
    for ref, dk in ((ref, dk) for ref in ("audio", "link") if ref in res for dk in decks_seen):
        r = res[ref].get(f"deck{dk}")
        if r:
            print(f"  deck {dk} vs {ref}: matched {r.get('matched')}/{r.get('predicted')}, "
                  f"bias {r.get('bias_ms')} ms, |err − bias| p50 {r.get('jitter_ms', {}).get('median')} "
                  f"p95 {r.get('jitter_ms', {}).get('p95')} ms, drift {r.get('drift_ms_per_min')} ms/min")
    print(f"-> {d}")


def predict(predictions: dict, key, deck, grid: Grid, a, r, rms, now, lead):
    """Record when each beat due within `lead` s will land, by the fit
    position = a + r·t. A beat's entry is replaced while `now` is still
    before it, so each keeps the last prediction made ahead of it."""
    here = a + r * now
    i = grid.index_after(here)
    for j in range(max(0, i - 1), min(i + 4, len(grid.times_s))):
        tb = (grid.times_s[j] - a) / r
        if tb - now > lead:
            break
        if now > tb:
            continue
        predictions[(*key, j)] = {"deck": deck, "title": key[-1], "beat": j,
                                  "beat_in_bar": grid.beat_in_bar[j], "t": tb,
                                  "beat_s": grid.period_at(j) / r, "made_at": now,
                                  "lead_ms": (tb - now) * 1e3, "rate": r, "fit_rms_ms": rms * 1e3}


def score(preds, onsets, name):
    """Match each predicted beat to the nearest onset within a quarter beat."""
    errs = []
    j = 0
    for p in preds:
        win = max(0.06, 0.25 * p["beat_s"])
        while j < len(onsets) and onsets[j] < p["t"] - win:
            j += 1
        cands = [o for o in onsets[j:j + 4] if abs(o - p["t"]) <= win]
        if cands:
            o = min(cands, key=lambda o: abs(o - p["t"]))
            errs.append((p["t"], o - p["t"]))
            p[f"{name}_err_ms"] = round((o - p["t"]) * 1e3, 2)
    return _err_stats(errs, len(preds))


def _err_stats(errs, n_pred):
    """Bias (median), jitter about it, and drift of (t, err s) pairs."""
    out = {"predicted": n_pred, "matched": len(errs)}
    if len(errs) < 3:
        return out
    e = [x for _, x in errs]
    bias = statistics.median(e)
    jit = [abs(x - bias) for x in e]
    _a, b, _ = linfit([t for t, _ in errs], e)
    out.update({"bias_ms": round(bias * 1e3, 2), "jitter_ms": summary(jit, 1e3, 2),
                "err_ms": summary(e, 1e3, 2), "drift_ms_per_min": round(b * 60e3, 3)})
    half = len(errs) // 2
    if half >= 3:
        out["bias_first_half_ms"] = round(statistics.median(e[:half]) * 1e3, 2)
        out["bias_second_half_ms"] = round(statistics.median(e[half:]) * 1e3, 2)
    return out


def _write_times(path, rows, head):
    with open(path, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(head)
        w.writerows(rows)


# ---------------------------------------------------------------- simulate

def cmd_simulate(args):
    """The phase pipeline on a modelled display, scored against the true beats.

    Truth: the tempo is `tempo` percent plus `ride` percent swung by a sine
    of period `ride_period` s, and the position is its integral from
    `start`. The display shows the position truncated to 0.1 s, redrawn at
    `ui_hz` with a random phase; a poll at `rate` Hz reads it after a read
    time of 0.2–1.5 ms. The rate the fit is given is the BPM (two decimals)
    or tempo text (one decimal) as Rekordbox would show it `hint_lag` s
    earlier. The error left is the method's own floor: what the elapsed
    text's resolution and the two sample clocks cost before any lag of
    Rekordbox's is added.
    """
    import random
    rng = random.Random(args.seed)
    d = out_dir(args, "simulate")
    lib = Library()
    try:
        found = lib.find(args.title) if args.title else [lib.some_track()]
    finally:
        lib.close()
    if not found or found[0] is None:
        sys.exit(f"no track found ({args.title!r})")
    grid = parse_anlz(found[0].anlz)[0]

    def tempo(t):
        return args.tempo + args.ride * math.sin(2 * math.pi * t / args.ride_period)

    dt = 0.0005
    truth_t, truth_p = [0.0], [args.start]
    while truth_t[-1] < args.seconds + 1.0:
        tm = truth_t[-1] + dt / 2
        truth_p.append(truth_p[-1] + (1 + tempo(tm) / 100.0) * dt)
        truth_t.append(truth_t[-1] + dt)

    def pos_at(t):
        i = min(int(t / dt), len(truth_t) - 2)
        return truth_p[i] + (truth_p[i + 1] - truth_p[i]) * (t - truth_t[i]) / dt

    def shown_rate(t):
        tp = tempo(max(0.0, t - args.hint_lag))
        if args.rate_from == "free":
            return None
        if args.rate_from == "tempo":
            return 1 + round(tp, 1) / 100.0
        gb = grid.bpm_at(pos_at(t))
        return round(gb * (1 + tp / 100.0), 2) / gb

    ui_phase = rng.random() / args.ui_hz
    fit = PlayheadFit(window_s=args.window)
    predictions: dict = {}
    t, prev_t, prev_pos = 0.0, 0.0, None
    while t < args.seconds:
        frame = math.floor((t - ui_phase) * args.ui_hz) / args.ui_hz + ui_phase
        pos = math.floor(pos_at(max(0.0, frame)) * 10 + 1e-9) / 10.0
        t_read = t + rng.uniform(0.0002, 0.0015)
        hint = shown_rate(t_read)
        fit.observe(prev_t, t_read, pos, prev_pos, hint)
        prev_t, prev_pos = t_read, pos
        f = fit.fit(hint)
        if f is not None:
            predict(predictions, ("sim",), 1, grid, f[0], f[1], f[2], t_read, args.lead)
        t += 1.0 / args.rate
    preds = sorted(predictions.values(), key=lambda p: p["t"])
    errs = []
    for p in preds:
        g = grid.times_s[p["beat"]]
        k = next((i for i in range(int(max(0.0, p["t"] - 1.0) / dt), len(truth_p)) if truth_p[i] >= g), None)
        if k is not None:
            errs.append((p["t"], truth_t[k] - p["t"]))
    res = {"track": found[0].title, "rate_hz": args.rate, "ui_hz": args.ui_hz,
           "tempo_pct": args.tempo, "ride_pct": args.ride, "ride_period_s": args.ride_period,
           "hint_lag_s": args.hint_lag, "rate_from": args.rate_from, "window_s": args.window,
           "grid": grid_summary(grid), "vs_truth": _err_stats(errs, len(preds)), "fit_resets": fit.resets}
    write_json(d, "simulate.json", res)
    r = res["vs_truth"]
    print(f"simulated {args.seconds:g} s of {found[0].title!r}, poll {args.rate:g} Hz, UI {args.ui_hz:g} Hz, "
          f"tempo {args.tempo:+g} % ± {args.ride:g}, rate from {args.rate_from}: {r['matched']} beats, "
          f"bias {r.get('bias_ms')} ms, |err − bias| p50 {r.get('jitter_ms', {}).get('median')} "
          f"p95 {r.get('jitter_ms', {}).get('p95')} ms, drift {r.get('drift_ms_per_min')} ms/min")
    print(f"-> {d}")


# ---------------------------------------------------------------- grid, inputs

def cmd_grid(args):
    d = out_dir(args, "grid")
    lib = Library()
    try:
        if args.title:
            found = lib.find(args.title)
        else:
            t = lib.some_track()
            found = [t] if t else []
        if not found:
            print(f"no track found (library: {lib.error or 'master.db copy opened'})")
            return
        tr = found[0]
        grid, ppth = parse_anlz(tr.anlz)
        res = {"track": asdict(tr), "matches": len(found), "ppth": ppth, "library_error": lib.error,
               "grid": grid_summary(grid) if grid else None}
        if grid:
            res["first_beats"] = [{"t_s": t, "beat_in_bar": b, "bpm": bp}
                                  for t, b, bp in list(zip(grid.times_s, grid.beat_in_bar, grid.bpms))[:8]]
            res["grid_bpm_vs_library"] = (round(statistics.median(grid.bpms) - tr.bpm, 3)
                                          if tr.bpm else None)
        cross = _cross_check(tr.anlz, grid)
        if cross:
            res["pyrekordbox_cross_check"] = cross
        write_json(d, "grid.json", res)
        print(f"{tr.title!r} by {tr.artist!r} ({tr.source}), library BPM {tr.bpm}, length {tr.length_s} s")
        print(f"ANLZ {tr.anlz}")
        print(f"PPTH {ppth!r}")
        print(f"grid: {json.dumps(res['grid'])}")
        if cross:
            print(f"pyrekordbox cross-check: {cross}")
        print(f"-> {d}")
    finally:
        lib.close()


def _cross_check(path, grid):
    """Compare the grid with pyrekordbox's own ANLZ reader, when it is installed."""
    try:
        from pyrekordbox.anlz import AnlzFile
    except ImportError:
        return None
    try:
        a = AnlzFile.parse_file(path)
        tag = a.get_tag("PQTZ")
        times = list(tag.times)
        same = len(times) == len(grid.times_s) and all(
            abs(x - y) < 1e-6 for x, y in zip(times, grid.times_s))
        return {"beats": len(times), "identical_times": same}
    except Exception as e:  # noqa: BLE001 — the cross-check only reports
        return {"error": f"{type(e).__name__}: {e}"}


def cmd_inputs(args):
    import numpy as np
    import sounddevice as sd
    d = out_dir(args, "inputs")
    res = []
    for i, dev in enumerate(sd.query_devices()):
        if dev["max_input_channels"] <= 0:
            continue
        ch = min(int(dev["max_input_channels"]), 16)
        try:
            x = sd.rec(int(args.seconds * 48000), samplerate=48000, channels=ch, device=i, dtype="float32")
            sd.wait()
            rms = np.sqrt((x ** 2).mean(axis=0) + 1e-20)
            db = [round(float(20 * np.log10(r)), 1) for r in rms]
            res.append({"index": i, "name": dev["name"], "channels": ch, "rms_dbfs": db})
            print(f"{i:>3} {dev['name']:<32} loudest channel {max(db):6.1f} dBFS  {db}")
        except Exception as e:  # noqa: BLE001 — a busy device is reported, not fatal
            res.append({"index": i, "name": dev["name"], "error": str(e)})
            print(f"{i:>3} {dev['name']:<32} error {e}")
    write_json(d, "inputs.json", res)
    print(f"-> {d}")


# ---------------------------------------------------------------- main

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, **kw):
        sp = sub.add_parser(name, **kw)
        sp.add_argument("--out", help="results folder")
        sp.set_defaults(fn=fn)
        return sp

    sp = add("discover", cmd_discover, help="walk the tree and locate each deck's fields")
    sp.add_argument("--print-tree", action="store_true", help="print every element")
    sp = add("cost", cmd_cost, help="time reads and polling; CPU of both sides")
    sp.add_argument("--reps", type=int, default=300)
    sp.add_argument("--seconds", type=float, default=10.0, help="per rate, and for the idle baseline")
    sp.add_argument("--rates", default="30,60,120")
    sp.add_argument("--fields", help="poll only these: 'minimal', 'phase', or names (default all)")
    sp.add_argument("--decks", help="poll only these decks, e.g. 1 or 1,2 (default all)")
    sp = add("watch", cmd_watch, help="poll and log every change")
    sp.add_argument("--rate", type=float, default=60.0)
    sp.add_argument("--seconds", type=float, default=60.0)
    sp.add_argument("--extras", action="store_true", help="also poll faders, crossfader, LINK, clock")
    sp.add_argument("--fields", help="poll only these: 'minimal', 'phase', or names (default all)")
    sp.add_argument("--decks", help="poll only these decks, e.g. 1 or 1,2 (default all)")
    sp.add_argument("--no-notify", action="store_true", help="skip the AX notification observer")
    sp.add_argument("--deep", action="store_true",
                    help="also read every attribute of each deck's buttons, 10 times a second at 60 Hz")
    sp.add_argument("--no-library", action="store_true", help="skip the library lookup")
    sp.add_argument("--midi", help="also log this MIDI input (substring, e.g. FLX4)")
    sp.add_argument("--tempo-cc", default="0,32", help="CC numbers of the tempo faders")
    sp.add_argument("--play-note", type=int, default=11, help="note number of PLAY")
    sp = add("phase", cmd_phase, help="predict beats and score them against a reference")
    sp.add_argument("--deck", default="auto", help="1, 2 … or auto (every loaded deck)")
    sp.add_argument("--rate", type=float, default=60.0)
    sp.add_argument("--seconds", type=float, default=120.0)
    sp.add_argument("--window", type=float, default=8.0, help="seconds of elapsed changes fitted")
    sp.add_argument("--rate-from", choices=("free", "tempo", "bpm"), default="bpm",
                    help="playback rate: fitted, 1 + tempo%%, or BPM text ÷ grid BPM")
    sp.add_argument("--slow-every", type=int, default=6,
                    help="read title, BPM, tempo and remaining once every N polls")
    sp.add_argument("--lead", type=float, default=0.5, help="predict beats up to this far ahead (s)")
    sp.add_argument("--input", help="audio input to hear kicks on (name substring or index)")
    sp.add_argument("--link", action="store_true", help="score against the Link session too")
    sp.add_argument("--live", action="store_true",
                    help="redraw one status line in place: BPM, tempo, playhead, bar.beat, a beat block")
    sp = add("simulate", cmd_simulate, help="the phase pipeline on a modelled display")
    sp.add_argument("--title", help="track whose grid to use (default: the first analysed track)")
    sp.add_argument("--rate", type=float, default=60.0)
    sp.add_argument("--ui-hz", type=float, default=60.0, help="how often the display redraws")
    sp.add_argument("--tempo", type=float, default=3.37, help="tempo percent")
    sp.add_argument("--ride", type=float, default=0.0, help="tempo swing amplitude, percent")
    sp.add_argument("--ride-period", type=float, default=30.0, help="tempo swing period (s)")
    sp.add_argument("--hint-lag", type=float, default=0.05,
                    help="how late the BPM/tempo text shows a tempo change (s)")
    sp.add_argument("--start", type=float, default=30.0, help="track position at the start (s)")
    sp.add_argument("--seconds", type=float, default=120.0)
    sp.add_argument("--window", type=float, default=8.0)
    sp.add_argument("--rate-from", choices=("free", "tempo", "bpm"), default="bpm")
    sp.add_argument("--lead", type=float, default=0.5)
    sp.add_argument("--seed", type=int, default=1)
    sp = add("grid", cmd_grid, help="resolve one track and parse its beatgrid offline")
    sp.add_argument("--title", help="track title (default: the first analysed track)")
    sp = add("inputs", cmd_inputs, help="report each audio input's level")
    sp.add_argument("--seconds", type=float, default=2.0)
    args = p.parse_args(argv)
    if getattr(args, "input", None) and args.input.isdigit():
        args.input = int(args.input)
    try:
        args.fn(args)
    except WindowGone as e:
        sys.exit(f"stopped: {e}")


if __name__ == "__main__":
    main()
