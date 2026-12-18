"""How busy the Mac's Neural Engine and GPU are, read without root through
IOReport (`/usr/lib/libIOReport.dylib`, the counters `powermetrics` reads),
for the SYSTEM page's Vision card.

What an unprivileged process can read, and so what `Load` holds:

- the Neural Engine's power (its "Energy Model" channels named ``ANE…``),
  in watts over the last second. IOReport keeps no busy share for the
  Neural Engine (it has no performance-state channel, only energy), so its
  power stands in for how busy it is: about 0 W idle, watts at work;
- the GPU's power (``GPU Energy``) and its busy share: the time it spent
  out of its ``OFF`` state over the last second, from the "GPU Stats" /
  "GPU Performance States" residencies (``GPUPH``).

A sample costs about 3 ms, so it is taken on a thread of its own
(`Sampler`), once a second while something has asked lately (`want`); it
stops after `IDLE_S` unasked. Off a Mac, or where IOReport answers nothing,
`said` says why and the figures are None. Nothing is imported or loaded
until the first `want`."""

from __future__ import annotations

import sys
import threading
import time
from dataclasses import dataclass

PERIOD_S = 1.0       # one sample a second, the figures over that second
IDLE_S = 5.0         # unasked this long, the thread stops
NOT_A_MAC = "the Neural Engine and GPU load are read on macOS only"
NO_IOREPORT = "IOReport answered nothing: the Neural Engine and GPU load are unknown here"
UNITS = {"nJ": 1e-9, "uJ": 1e-6, "µJ": 1e-6, "mJ": 1e-3, "J": 1.0}


@dataclass(frozen=True)
class Load:
    """One second's figures; None where unknown."""

    ane_w: float | None = None       # the Neural Engine's power, watts
    gpu_w: float | None = None       # the GPU's power, watts
    gpu_busy: float | None = None    # the GPU's share of the second out of OFF, 0–1
    said: str = ""                   # why there are no figures, "" when there are


def figures(channels: list[tuple[str, str, str, object]], seconds: float) -> Load:
    """A `Load` from one delta's channels, each (group, name, unit, value):
    an energy channel's value its count in `unit`, a residency channel's a
    list of (state, time). Pure: `Sampler` reads the channels."""
    ane = gpu = 0.0
    seen_ane = seen_gpu = False
    busy = None
    for group, name, unit, value in channels:
        if group == "Energy Model" and isinstance(value, int | float) and unit in UNITS:
            if name.startswith("ANE"):
                ane += value * UNITS[unit]
                seen_ane = True
            elif name.startswith("GPU Energy"):
                gpu += value * UNITS[unit]
                seen_gpu = True
        elif group == "GPU Stats" and name == "GPUPH" and isinstance(value, list):
            total = sum(t for _, t in value)
            if total > 0:
                off = sum(t for s, t in value if s in ("OFF", "IDLE", "DOWN"))
                busy = 1.0 - off / total
    s = max(seconds, 1e-6)
    if not (seen_ane or seen_gpu or busy is not None):
        return Load(said=NO_IOREPORT)
    return Load(ane / s if seen_ane else None, gpu / s if seen_gpu else None, busy)


class _IOReport:  # DEBT: hwload-private-ioreport
    """A subscription to the Energy Model and the GPU's performance states,
    over ctypes, its dictionaries read through pyobjc. macOS only; made on
    the sampler's thread."""

    def __init__(self) -> None:
        import ctypes as C

        import objc

        vp = C.c_void_p
        cf = C.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        io = C.CDLL("/usr/lib/libIOReport.dylib")
        cf.CFStringCreateWithCString.restype = vp
        cf.CFStringCreateWithCString.argtypes = [vp, C.c_char_p, C.c_uint32]
        cf.CFRelease.argtypes = [vp]
        io.IOReportCopyChannelsInGroup.restype = vp
        io.IOReportCopyChannelsInGroup.argtypes = [vp, vp, C.c_uint64, C.c_uint64, C.c_uint64]
        io.IOReportMergeChannels.argtypes = [vp, vp, vp]
        io.IOReportCreateSubscription.restype = vp
        io.IOReportCreateSubscription.argtypes = [vp, vp, C.POINTER(vp), C.c_uint64, vp]
        io.IOReportCreateSamples.restype = vp
        io.IOReportCreateSamples.argtypes = [vp, vp, vp]
        io.IOReportCreateSamplesDelta.restype = vp
        io.IOReportCreateSamplesDelta.argtypes = [vp, vp, vp]
        io.IOReportSimpleGetIntegerValue.restype = C.c_int64
        io.IOReportSimpleGetIntegerValue.argtypes = [vp, C.c_int32]
        for n in ("IOReportChannelGetGroup", "IOReportChannelGetChannelName",
                  "IOReportChannelGetUnitLabel", "IOReportStateGetNameForIndex"):
            getattr(io, n).restype = vp
        for n in ("IOReportChannelGetGroup", "IOReportChannelGetChannelName",
                  "IOReportChannelGetUnitLabel"):
            getattr(io, n).argtypes = [vp]
        io.IOReportStateGetNameForIndex.argtypes = [vp, C.c_int32]
        io.IOReportStateGetCount.restype = C.c_int32
        io.IOReportStateGetCount.argtypes = [vp]
        io.IOReportStateGetResidency.restype = C.c_int64
        io.IOReportStateGetResidency.argtypes = [vp, C.c_int32]
        self.C, self.cf, self.io, self.objc = C, cf, io, objc

        def cfstr(text: str):
            return cf.CFStringCreateWithCString(None, text.encode(), 0x08000100)   # UTF-8

        names = [cfstr(t) for t in ("Energy Model", "GPU Stats", "GPU Performance States")]
        energy = io.IOReportCopyChannelsInGroup(names[0], None, 0, 0, 0)
        gpu = io.IOReportCopyChannelsInGroup(names[1], names[2], 0, 0, 0)
        if not energy:
            raise OSError(NO_IOREPORT)
        if gpu:
            io.IOReportMergeChannels(energy, gpu, None)
            cf.CFRelease(gpu)
        self._subbed = vp()
        self._sub = io.IOReportCreateSubscription(None, energy, C.byref(self._subbed), 0, None)
        cf.CFRelease(energy)
        for n in names:
            cf.CFRelease(n)
        if not self._sub:
            raise OSError(NO_IOREPORT)
        self._last = io.IOReportCreateSamples(self._sub, self._subbed, None)
        self._at = time.monotonic()

    def _str(self, p) -> str:
        return "" if not p else str(self.objc.objc_object(c_void_p=p))

    def sample(self) -> Load:
        """The figures since the last sample, inside a pool of its own (a
        thread with none keeps what pyobjc autoreleases)."""
        with self.objc.autorelease_pool():
            return self._sample()

    def _sample(self) -> Load:
        io, cf, objc = self.io, self.cf, self.objc
        now_s = io.IOReportCreateSamples(self._sub, self._subbed, None)
        now = time.monotonic()
        seconds, self._at = now - self._at, now
        if not now_s or not self._last:
            if self._last:
                cf.CFRelease(self._last)
            self._last = now_s
            return Load(said=NO_IOREPORT)
        delta = io.IOReportCreateSamplesDelta(self._last, now_s, None)
        cf.CFRelease(self._last)
        self._last = now_s
        if not delta:
            return Load(said=NO_IOREPORT)
        try:
            d = objc.objc_object(c_void_p=delta)
            channels: list[tuple[str, str, str, object]] = []
            for item in d.get("IOReportChannels") or ():
                p = objc.pyobjc_id(item)
                group = self._str(io.IOReportChannelGetGroup(p))
                name = self._str(io.IOReportChannelGetChannelName(p))
                if group == "Energy Model":
                    channels.append((group, name, self._str(io.IOReportChannelGetUnitLabel(p)),
                                     int(io.IOReportSimpleGetIntegerValue(p, 0))))
                else:
                    states = [(self._str(io.IOReportStateGetNameForIndex(p, i)),
                               int(io.IOReportStateGetResidency(p, i)))
                              for i in range(io.IOReportStateGetCount(p))]
                    channels.append((group, name, "", states))
        finally:
            cf.CFRelease(delta)
        return figures(channels, seconds)

    def close(self) -> None:
        if self._last:
            self.cf.CFRelease(self._last)
            self._last = None
        if self._sub:
            self.cf.CFRelease(self._sub)
            self._sub = None


class Sampler:
    """The figures, sampled on a thread of its own while asked (see the
    module). `want` asks and starts the thread; `load` is the newest `Load`,
    read by any thread. `source` makes the reader (a test passes its own)."""

    def __init__(self, source=None, *, period: float = PERIOD_S, idle: float = IDLE_S):
        self._source = source
        self.period, self.idle = period, idle
        self.load = Load()
        self._asked = float("-inf")
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None

    def want(self) -> Load:
        """Ask for the figures for the next `idle` seconds; the newest so far."""
        with self._lock:
            self._asked = time.monotonic()
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._run, name="hwload", daemon=True)
                self._thread.start()
        return self.load

    def _open(self):
        if self._source is not None:
            return self._source()
        if sys.platform != "darwin":
            raise OSError(NOT_A_MAC)
        return _IOReport()

    def _run(self) -> None:
        try:
            src = self._open()
        except Exception as e:  # noqa: BLE001 — no IOReport here: said, and no thread kept
            self.load = Load(said=str(e) or NO_IOREPORT)
            return
        try:
            while time.monotonic() - self._asked < self.idle:
                time.sleep(self.period)
                try:
                    self.load = src.sample()
                except Exception as e:  # noqa: BLE001 — a sample refused: said, tried again next period
                    self.load = Load(said=str(e) or NO_IOREPORT)
        finally:
            src.close()


SAMPLER = Sampler()
