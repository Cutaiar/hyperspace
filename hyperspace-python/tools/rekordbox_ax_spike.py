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
``master.db`` (and its WAL) made in a temporary folder. It imports nothing
from the app except, with ``phase --link``, the Ableton Link listener
``hyperspace.linkfollow``, which never announces itself.

Run from ``hyperspace-python/`` with throwaway extras::

    uv run --with pyobjc-framework-ApplicationServices --with pyrekordbox \\
        python tools/rekordbox_ax_spike.py <command> [--out DIR] ...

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
import logging
import math
import re
import shutil
import statistics
import struct
import subprocess
import sys
import tempfile
import time
from collections import deque
from dataclasses import asdict, dataclass, field
from itertools import pairwise
from pathlib import Path

RB_ROOT = Path.home() / "Library" / "Pioneer" / "rekordbox"
RB_SHARE = RB_ROOT / "share"
USBANLZ = RB_SHARE / "PIONEER" / "USBANLZ"
PROCESS = "rekordbox"
WALK_ATTRS = ["AXRole", "AXTitle", "AXValue", "AXHelp", "AXSize", "AXChildren"]
K_AX_ERROR_INVALID_ELEMENT = -25202
K_AX_ERROR_CANNOT_COMPLETE = -25204
K_AX_ERROR_NO_VALUE = -25212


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


def linfit(xs, ys):
    """Least-squares y = a + b·x; (a, b, residuals). Needs two distinct xs."""
    n = len(xs)
    mx, my = sum(xs) / n, sum(ys) / n
    sxx = sum((x - mx) ** 2 for x in xs)
    if sxx <= 0:
        return my, 0.0, [y - my for y in ys]
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx
    a = my - b * mx
    return a, b, [y - (a + b * x) for x, y in zip(xs, ys)]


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

def ax():
    """The ApplicationServices module, or exit with the command that provides it."""
    try:
        import ApplicationServices as AS
    except ImportError:
        sys.exit("needs pyobjc-framework-ApplicationServices: "
                 "uv run --with pyobjc-framework-ApplicationServices ...")
    return AS


def rekordbox_pid() -> int:
    out = subprocess.run(["pgrep", "-x", PROCESS], capture_output=True, text=True, check=False).stdout.split()
    if not out:
        sys.exit("Rekordbox is not running (no process named 'rekordbox')")
    return int(out[0])


@dataclass
class Node:
    """One element of the window, flattened in pre-order."""
    index: int                    # position in the flat pre-order list
    path: tuple                   # child indices from the window
    role: str | None
    title: str | None
    value: str | None
    help: str | None              # first line of AXHelp (Rekordbox's tooltip)
    size: tuple | None            # (w, h) points
    ref: object = field(repr=False, default=None)

    def sig(self) -> dict:
        return {"index": self.index, "path": list(self.path), "role": self.role,
                "title": self.title, "value": self.value, "help": self.help,
                "size": list(self.size) if self.size else None}


class AX:
    """Read-only access to one process's accessibility tree."""

    def __init__(self, pid: int):
        self.AS = ax()
        self.pid = pid
        if not self.AS.AXIsProcessTrusted():
            print("warning: this process is not trusted for Accessibility; reads will fail",
                  file=sys.stderr)
        self.app = self.AS.AXUIElementCreateApplication(pid)
        from CoreFoundation import CFEqual, CFGetTypeID
        self._typeid, self.equal = CFGetTypeID, CFEqual
        self._axvalue_typeid = self.AS.AXValueGetTypeID()

    def get(self, el, attr):
        """(error, value) of one attribute; value None on error."""
        err, v = self.AS.AXUIElementCopyAttributeValue(el, attr, None)
        return err, (v if err == 0 else None)

    def value(self, el):
        """(error, AXValue as text). A button with no value reads ('', no-value error)."""
        err, v = self.AS.AXUIElementCopyAttributeValue(el, "AXValue", None)
        if err == 0:
            return 0, _text(v)
        return err, None

    def many(self, el, attrs):
        """Several attributes in one call; an attribute it lacks comes back None."""
        err, vals = self.AS.AXUIElementCopyMultipleAttributeValues(el, attrs, 0, None)
        if err != 0 or vals is None:
            return err, [None] * len(attrs)
        return 0, [self._clean(v) for v in vals]

    def _clean(self, v):
        if v is not None and self._typeid(v) == self._axvalue_typeid:
            t = self.AS.AXValueGetType(v)
            if t == self.AS.kAXValueAXErrorType:
                return None
            if t == self.AS.kAXValueCGSizeType:
                ok, s = self.AS.AXValueGetValue(v, t, None)
                return (round(s.width), round(s.height)) if ok else None
            if t == self.AS.kAXValueCGPointType:
                ok, p = self.AS.AXValueGetValue(v, t, None)
                return (round(p.x), round(p.y)) if ok else None
        return v

    def window(self):
        """Rekordbox's main window: the largest AXWindow titled 'rekordbox'.

        Raises `WindowGone` when the application lists no AXWindow at all.
        Rekordbox has been seen in that state with its window on screen: the
        application then reports itself as its own window and child, so a
        walk from it never ends.
        """
        err, wins = self.get(self.app, "AXWindows")
        if err or not wins:
            raise WindowGone(f"no windows (AX error {err}); is Accessibility allowed?")
        best, area = None, -1
        roles = []
        for w in wins:
            _, (role, title, size) = self.many(w, ["AXRole", "AXTitle", "AXSize"])
            roles.append(_text(role))
            if role != "AXWindow":
                continue
            a = size[0] * size[1] if size else 0
            if (title or "").lower().startswith("rekordbox") and a > area:
                best, area = w, a
        if best is None:
            raise WindowGone(
                f"Rekordbox lists no AXWindow (its windows report roles {roles}). Its "
                "accessibility tree has lost the main window; a dialog or menu left open, "
                "or Rekordbox's own state, can do this. Close any dialog in Rekordbox and run again.")
        return best

    def walk(self, max_depth=48) -> list[Node]:
        """Every element under the main window, pre-order, one IPC per element.
        An element that is the application, or deeper than `max_depth`, is not entered."""
        nodes: list[Node] = []

        def visit(el, path):
            _, (role, title, val, hlp, size, kids) = self.many(el, WALK_ATTRS)
            nodes.append(Node(len(nodes), path, _text(role), _text(title), _text(val),
                              (_text(hlp) or "").split("\n")[0] or None, size, el))
            if role == "AXApplication" or len(path) >= max_depth:
                return
            for i, k in enumerate(kids or ()):
                visit(k, path + (i,))

        visit(self.window(), ())
        return nodes


class WindowGone(RuntimeError):
    """Rekordbox's accessibility tree shows no main window."""


def _text(v):
    if v is None:
        return None
    if isinstance(v, bool):
        return "1" if v else "0"
    return str(v)


# ---------------------------------------------------------------- layout

DECK_TEXT = ("title", "info_0", "info_1", "key", "remaining", "remaining_tenths",
             "elapsed", "elapsed_tenths", "bpm", "tempo", "tempo_range")
DECK_BUTTONS = ("beat_sync", "key_sync", "master", "play", "master_tempo", "tempo_mode", "quantize")
HELP = {  # first line of Rekordbox's tooltip → field
    "Key:": "key", "Beat Sync:": "beat_sync", "Key Sync:": "key_sync",
    "Sync Master:": "master", "PLAY/PAUSE:": "play", "Master Tempo:": "master_tempo",
    "Switch ABSOLUTE / RELATIVE / INTERNAL mode.": "tempo_mode", "Quantize:": "quantize",
}
GLOBAL_HELP = {
    "CROSSFADER:": "crossfader", "Channel Fader:": "channel_fader",
    "CROSSFADER Assign button:": "xfader_assign", "Trim knob:": "trim",
    "Enable/disable Ableton Link.": "link", "Sampler BPM:": "sampler_bpm",
    "Change layout:": "layout",
}
LOCATORS = {
    "title": "AXStaticText, height 16–20, width ≥ 300, the nearest such before a 'Key:' text",
    "header block": "from the title to the deck's 'Sync Master:' button (else the next '%')",
    "info_*": "AXStaticTexts with no tooltip between the title and the 'Key:' text, in order",
    "key": "AXStaticText whose AXHelp starts 'Key:'",
    "remaining": "after 'Key Sync:', the AXStaticText whose value looks like '-MM:SS'",
    "remaining_tenths": "the AXStaticText '.N' right after remaining",
    "elapsed": "after remaining, the AXStaticText whose value looks like 'MM:SS'",
    "elapsed_tenths": "the AXStaticText '.N' right after elapsed",
    "bpm": "before the k-th '%' text, the one whose AXHelp is 'Deck BPM display:' (a loaded "
           "deck's AXTextArea), else the AXStaticText of height ≥ 18 nearest before it",
    "tempo": "the AXStaticTexts between bpm and '%', joined (sign and number)",
    "tempo_range": "the AXStaticText right after '%' ('± N')",
    "buttons": "AXButton by the first line of AXHelp: " + ", ".join(HELP),
    "deck order": "k-th header block pairs with k-th BPM block, in tree order; "
                  "screen positions are not used (deck 2 reports deck 1's)",
}
REMAINING = re.compile(r"^-\d+:\d\d$")
ELAPSED = re.compile(r"^\d+:\d\d$")
TENTHS = re.compile(r"^\.\d$")


@dataclass
class Layout:
    """Where each deck's fields sit in a flat walk, and what was not found."""
    decks: list[dict]                       # field → Node, one dict per deck
    globals: dict                           # field → Node or [Node]
    missing: list[str]
    nodes: list[Node]

    def poll_set(self, decks=None, extras=False):
        """[(deck, field, Node)] read on every poll."""
        out = []
        for d, fields in enumerate(self.decks):
            if decks is not None and d not in decks:
                continue
            for name, n in fields.items():
                if isinstance(n, list):
                    out += [(d, f"{name}_{i}", x) for i, x in enumerate(n)]
                else:
                    out.append((d, name, n))
        if extras:
            for name, n in self.globals.items():
                if isinstance(n, list):
                    out += [(-1, f"{name}_{i}", x) for i, x in enumerate(n)]
                else:
                    out.append((-1, name, n))
        return out


def build_layout(nodes: list[Node]) -> Layout:
    texts = [n for n in nodes if n.role == "AXStaticText"]
    missing: list[str] = []

    # header blocks: anchored on each 'Key:' text
    keys = [n for n in nodes if n.role == "AXStaticText" and n.help == "Key:"]
    headers = []
    for k, key in enumerate(keys):
        nxt = keys[k + 1].index if k + 1 < len(keys) else len(nodes)
        end = next((n.index + 1 for n in nodes[key.index:nxt]
                    if n.role == "AXButton" and n.help == "Sync Master:"), None)
        if end is None:
            end = next((t.index for t in texts if t.index > key.index and (t.value or "").strip() == "%"), nxt)
        nxt = min(nxt, end)
        title = next((t for t in reversed(texts) if t.index < key.index and t.size
                      and 16 <= t.size[1] <= 20 and t.size[0] >= 300), None)
        start = title.index if title else key.index
        block = nodes[start:nxt]
        f: dict = {}
        if title:
            f["title"] = title
        else:
            missing.append(f"deck {k + 1}: title")
        infos = [t for t in block if t.role == "AXStaticText" and not t.help
                 and t.index < key.index and t is not title]
        for i, t in enumerate(infos[:2]):
            f[f"info_{i}"] = t
        f["key"] = key
        after = []
        for n in block:
            fld = HELP.get(n.help or "")
            if fld and n.role == "AXButton" and fld not in f:
                f[fld] = n
            if n.role == "AXStaticText" and n.index > key.index and not n.help:
                after.append(n)
        for i, n in enumerate(after):
            v = n.value or ""
            nxt_t = after[i + 1] if i + 1 < len(after) else None
            if REMAINING.match(v) and "remaining" not in f:
                f["remaining"] = n
                if nxt_t is not None and TENTHS.match(nxt_t.value or ""):
                    f["remaining_tenths"] = nxt_t
            elif ELAPSED.match(v) and "elapsed" not in f:
                f["elapsed"] = n
                if nxt_t is not None and TENTHS.match(nxt_t.value or ""):
                    f["elapsed_tenths"] = nxt_t
        headers.append(f)

    # BPM blocks: anchored on each '%' text
    # (a loaded deck's BPM readout is an AXTextArea whose tooltip is
    # 'Deck BPM display:'; an empty deck's is an AXStaticText)
    readable = [n for n in nodes if n.role in ("AXStaticText", "AXTextArea")]
    pcts = [t for t in texts if (t.value or "").strip() == "%"]
    bpms = []
    for k, p in enumerate(pcts):
        f = {}
        before = [t for t in readable if p.index - 8 <= t.index < p.index]
        big = next((t for t in reversed(before) if t.help == "Deck BPM display:"), None) \
            or next((t for t in reversed(before) if t.size and t.size[1] >= 18), None)
        if big is None:
            missing.append(f"deck {k + 1}: bpm")
        else:
            f["bpm"] = big
            f["tempo"] = [t for t in before if t.index > big.index]
        rng = next((t for t in texts if t.index > p.index), None)
        if rng is not None and "±" in (rng.value or ""):
            f["tempo_range"] = rng
        nxt = pcts[k + 1].index if k + 1 < len(pcts) else len(nodes)
        for n in nodes[p.index:nxt]:
            fld = HELP.get(n.help or "")
            if fld and n.role == "AXButton" and fld not in f:
                f[fld] = n
        bpms.append(f)

    if len(headers) != len(bpms):
        missing.append(f"header blocks ({len(headers)}) and BPM blocks ({len(bpms)}) differ in number")
    decks = []
    for k in range(max(len(headers), len(bpms))):
        d = {}
        d.update(headers[k] if k < len(headers) else {})
        for name, n in (bpms[k] if k < len(bpms) else {}).items():
            d.setdefault(name, n)
        for name in DECK_TEXT + DECK_BUTTONS:
            if name.startswith("info_"):
                continue
            if name not in d:
                missing.append(f"deck {k + 1}: {name}")
        decks.append(d)
    if not decks:
        missing.append("no decks: no 'Key:' text and no '%' text in the tree")

    g: dict = {}
    for n in nodes:
        fld = GLOBAL_HELP.get(n.help or "")
        if fld in ("channel_fader", "xfader_assign", "trim"):
            g.setdefault(fld, []).append(n)
        elif fld and fld not in g:
            g[fld] = n
    clock = next((t for t in texts if re.match(r"^\d\d:\d\d$", t.value or "")
                  and (not decks or t.index < min(x.index for x in _flat(decks[0])))), None)
    if clock is not None:
        g["clock"] = clock
    for name in ("crossfader", "channel_fader", "link"):
        if name not in g:
            missing.append(f"global: {name}")
    return Layout(decks, g, missing, nodes)


def _flat(fields: dict):
    for n in fields.values():
        yield from (n if isinstance(n, list) else [n])


def discover_layout(axr: AX):
    t = time.perf_counter()
    nodes = axr.walk()
    walk_ms = (time.perf_counter() - t) * 1e3
    return build_layout(nodes), walk_ms


# ---------------------------------------------------------------- reading a deck

class Reader:
    """Reads a layout's poll set, re-discovering when a cached element dies."""

    def __init__(self, axr: AX, decks=None, extras=False, fields=None):
        self.ax, self.decks, self.extras = axr, decks, extras
        self.fields = fields
        self.rediscoveries: list[dict] = []
        self.errors: dict = {}
        self.tears = 0
        self.layout, self.walk_ms = discover_layout(axr)
        self.items = self._select(self.layout.poll_set(decks, extras))
        self.child_count = self._child_count()

    def _select(self, items):
        """Only the fields named in `fields`; 'tempo' also takes its parts tempo_0, tempo_1 …"""
        if not self.fields:
            return items
        return [it for it in items
                if any(it[1] == f or re.fullmatch(re.escape(f) + r"_\d+", it[1]) for f in self.fields)]

    def _child_count(self):
        """Number of elements, cheaply: the size of the largest container's children."""
        parents = {}
        for n in self.layout.nodes:
            if n.path:
                parents[n.path[:-1]] = parents.get(n.path[:-1], 0) + 1
        self._container = max(parents, key=parents.get) if parents else ()
        node = next((n for n in self.layout.nodes if n.path == self._container), None)
        self._container_ref = node.ref if node else None
        return parents.get(self._container, 0)

    def structure_changed(self) -> bool:
        """True when the main container's child count moved (a layout change)."""
        if self._container_ref is None:
            return False
        err, n = self.ax.AS.AXUIElementGetAttributeValueCount(self._container_ref, "AXChildren", None)
        return err != 0 or n != self.child_count

    def rediscover(self, why: str) -> bool:
        """Walk again; False, keeping the old layout, while the window is gone."""
        t = time.perf_counter()
        try:
            self.layout, self.walk_ms = discover_layout(self.ax)
        except WindowGone as e:
            self.rediscoveries.append({"at": t, "why": why, "failed": str(e)[:80]})
            return False
        self.items = self._select(self.layout.poll_set(self.decks, self.extras))
        self.child_count = self._child_count()
        self.rediscoveries.append({"at": t, "why": why,
                                   "ms": round((time.perf_counter() - t) * 1e3, 2)})
        return True

    def read(self, retry=True) -> dict:
        """{(deck, field): text} for one poll. An invalid element triggers one re-walk;
        while the window is gone every field reads None."""
        out = {}
        for d, name, n in self.items:
            err, v = self.ax.value(n.ref)
            if err == K_AX_ERROR_INVALID_ELEMENT:
                if retry and self.rediscover(f"invalid element at deck {d + 1} {name}"):
                    return self.read(retry=False)
                return {(dd, nm): None for dd, nm, _ in self.items}
            if err not in (0, K_AX_ERROR_NO_VALUE):
                self.errors[err] = self.errors.get(err, 0) + 1
            out[(d, name)] = v
        self._untear(out)
        return out

    def _untear(self, out: dict):
        """Re-read a deck's elapsed MM:SS after its tenths, so a rollover between
        the two reads (12:34 then .0 of 12:35) is not taken for a jump back."""
        for d, name, n in self.items:
            if name != "elapsed":
                continue
            err, again = self.ax.value(n.ref)
            if err == 0 and again != out.get((d, name)):
                self.tears += 1
                out[(d, name)] = again
                tn = next((x for dd, nm, x in self.items if dd == d and nm == "elapsed_tenths"), None)
                if tn is not None:
                    out[(d, "elapsed_tenths")] = self.ax.value(tn.ref)[1]


def deck_state(vals: dict, d: int) -> dict:
    """One deck's parsed numbers from a poll."""
    g = lambda k: vals.get((d, k))
    s = {"title": g("title"), "bpm": _num(g("bpm"))}
    parts = [vals[k] or "" for k in sorted(vals) if k[0] == d and k[1].startswith("tempo_")
             and k[1] != "tempo_range" and k[1] != "tempo_mode"]
    s["tempo_pct"] = _num("".join(parts).replace("−", "-").replace(" ", ""))
    s["elapsed_s"] = _clock(g("elapsed"), g("elapsed_tenths"))
    s["remaining_s"] = _clock((g("remaining") or "").lstrip("-"), g("remaining_tenths"))
    return s


def _num(text):
    try:
        return float(text)
    except (TypeError, ValueError):
        return None


def _clock(mmss, tenths):
    if not mmss or not ELAPSED.match(mmss):
        return None
    m, s = mmss.split(":")
    t = _num(tenths) if tenths and TENTHS.match(tenths) else 0.0
    return int(m) * 60 + int(s) + (t or 0.0)


# ---------------------------------------------------------------- library and beatgrid

@dataclass
class Track:
    title: str
    artist: str | None
    bpm: float | None              # the library's BPM
    length_s: float | None
    anlz: str | None               # absolute path of ANLZ0000.DAT
    file: str | None
    source: str                    # "master.db" or "USBANLZ scan"


@dataclass
class Grid:
    times_s: list[float]           # each beat's time in the track
    beat_in_bar: list[int]         # 1–4
    bpms: list[float]              # the tempo the grid carries at each beat

    def summary(self) -> dict:
        iv = [b - a for a, b in pairwise(self.times_s)]
        return {"beats": len(self.times_s),
                "first_beat_s": round(self.times_s[0], 4) if self.times_s else None,
                "last_beat_s": round(self.times_s[-1], 4) if self.times_s else None,
                "bpm_min": min(self.bpms) if self.bpms else None,
                "bpm_max": max(self.bpms) if self.bpms else None,
                "variable_tempo": len(set(self.bpms)) > 1,
                "interval_ms": summary(iv, 1e3, 2)}

    def bpm_at(self, pos: float) -> float | None:
        i = self.index_after(pos) - 1
        return self.bpms[max(0, min(i, len(self.bpms) - 1))] if self.bpms else None

    def period_at(self, j: int) -> float:
        """Seconds from beat j to the next (to the previous one at the end)."""
        ts = self.times_s
        if len(ts) < 2:
            return 0.5
        return ts[j + 1] - ts[j] if j + 1 < len(ts) else ts[j] - ts[j - 1]

    def index_after(self, pos: float) -> int:
        lo, hi = 0, len(self.times_s)
        while lo < hi:
            mid = (lo + hi) // 2
            if self.times_s[mid] <= pos:
                lo = mid + 1
            else:
                hi = mid
        return lo


def parse_anlz(path: str | Path) -> tuple[Grid | None, str | None]:
    """The PQTZ beatgrid and PPTH path of an ANLZ ``.DAT`` file.

    The file is ``PMAI``, a 4-byte header length and a 4-byte file length,
    then tagged sections, each a 4-byte type, header length and section
    length, all big-endian. PQTZ: after its 12-byte tag header, two unknown
    words and a beat count, then 8 bytes a beat — beat in bar (u16), tempo
    in BPM × 100 (u16), time in ms (u32). PPTH: a 4-byte length, then the
    track's path in UTF-16BE.
    """
    data = Path(path).read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"{path}: not an ANLZ file")
    off = struct.unpack(">I", data[4:8])[0]
    grid, ppth = None, None
    while off + 12 <= len(data):
        tag = data[off:off + 4]
        _, ltag = struct.unpack(">II", data[off + 4:off + 12])
        if ltag <= 0:
            break
        if tag == b"PQTZ":
            n = struct.unpack(">I", data[off + 20:off + 24])[0]
            beats = [struct.unpack(">HHI", data[off + 24 + 8 * i:off + 32 + 8 * i]) for i in range(n)]
            grid = Grid([b[2] / 1000.0 for b in beats], [b[0] for b in beats], [b[1] / 100.0 for b in beats])
        elif tag == b"PPTH":
            ln = struct.unpack(">I", data[off + 12:off + 16])[0]
            ppth = data[off + 16:off + 16 + ln].decode("utf-16-be", "replace").rstrip("\0")
        off += ltag
    return grid, ppth


class Library:
    """Rekordbox's collection, read from a private copy of master.db."""

    def __init__(self):
        self.error = None
        self.db = None
        self._tmp = Path(tempfile.mkdtemp(prefix="rb-spike-"))
        self._scan: list[tuple[str, str]] | None = None
        try:
            for name in ("master.db", "master.db-wal"):
                if (RB_ROOT / name).exists():
                    shutil.copy2(RB_ROOT / name, self._tmp / name)
            logging.getLogger("pyrekordbox").setLevel(logging.ERROR)
            try:
                from pyrekordbox import MasterDatabase
            except ImportError:
                from pyrekordbox import Rekordbox6Database as MasterDatabase
            for name in list(logging.root.manager.loggerDict):
                if name.startswith("pyrekordbox"):
                    logging.getLogger(name).setLevel(logging.ERROR)
            self.db = MasterDatabase(str(self._tmp / "master.db"))
        except Exception as e:  # noqa: BLE001 — any failure falls back to the USBANLZ scan
            self.error = f"{type(e).__name__}: {e}"

    def close(self):
        try:
            if self.db is not None:
                self.db.close()
        finally:
            shutil.rmtree(self._tmp, ignore_errors=True)

    def find(self, title: str, length_s: float | None = None,
             bpm_hint: float | None = None) -> list[Track]:
        """Tracks titled `title`, best first by length and BPM agreement."""
        if not title or title == "Not Loaded.":
            return []
        found = self._find_db(title) if self.db is not None else []
        if not found:
            found = self._find_scan(title)

        def score(t: Track):
            s = 0.0
            if length_s and t.length_s:
                s += abs(t.length_s - length_s)
            if bpm_hint and t.bpm:
                s += min(abs(t.bpm - bpm_hint * k) for k in (0.5, 1, 2)) / 10.0
            return s
        return sorted(found, key=score)

    def _find_db(self, title):
        out = []
        for c in self.db.get_content(Title=title).all():
            anlz = str(RB_SHARE) + c.AnalysisDataPath if c.AnalysisDataPath else None
            out.append(Track(c.Title, getattr(c, "ArtistName", None),
                             c.BPM / 100.0 if c.BPM else None,
                             float(c.Length) if c.Length else None, anlz, c.FolderPath, "master.db"))
        return out

    def _find_scan(self, title):
        if self._scan is None:
            self._scan = []
            for dat in USBANLZ.glob("*/*/ANLZ0000.DAT"):
                try:
                    _, p = parse_anlz(dat)
                except (OSError, ValueError, struct.error):
                    continue
                if p:
                    self._scan.append((str(dat), p))
        key = title.casefold()
        return [Track(title, None, None, None, dat, p, "USBANLZ scan")
                for dat, p in self._scan if key in Path(p).stem.casefold()]

    def some_track(self) -> Track | None:
        """An analysed track: the first in the library with an ANLZ file on disk."""
        if self.db is not None:
            for c in self.db.get_content().limit(200):
                if c.AnalysisDataPath and (Path(str(RB_SHARE) + c.AnalysisDataPath)).exists():
                    return Track(c.Title, getattr(c, "ArtistName", None),
                                 c.BPM / 100.0 if c.BPM else None,
                                 float(c.Length) if c.Length else None,
                                 str(RB_SHARE) + c.AnalysisDataPath, c.FolderPath, "master.db")
        dat = next(iter(USBANLZ.glob("*/*/ANLZ0000.DAT")), None)
        if dat is None:
            return None
        _, p = parse_anlz(dat)
        return Track(Path(p or "?").stem, None, None, None, str(dat), p, "USBANLZ scan")


# ---------------------------------------------------------------- playhead fit

class PlayheadFit:
    """Track position against perf_counter time, fitted from the elapsed text.

    Each change of the displayed elapsed time is one event: the display
    moved to `pos` somewhere between the previous poll and this one, so the
    event is stamped at their midpoint. Events older than `window_s` drop
    out; a jump (seek, loop, cue) or a pause clears them.

    With a known playback rate (from the BPM or tempo text), the fit keeps
    the integral R(t) of that rate over time, so every event projects to a
    position now even across a tempo move: position(t) = c + R(t), c the
    mean of pos − R(τ) over the events, and ahead of now R grows at the
    current rate. Without one, a straight line through the events gives
    the rate as well.
    """

    def __init__(self, window_s=8.0, min_events=8, jump_s=0.3):
        self.window_s, self.min_events, self.jump_s = window_s, min_events, jump_s
        self.events: deque = deque()          # (τ, pos, R(τ))
        self.resets = 0
        self.last_change_t = None
        self.R, self.t_last, self.r_last = 0.0, None, None

    def observe(self, t_prev: float, t_now: float, pos: float | None, prev: float | None,
                rate_hint: float | None):
        r = rate_hint or self.r_last or 1.0
        if self.t_last is not None:
            self.R += r * (t_now - self.t_last)
        self.t_last, self.r_last = t_now, r
        if pos is None:
            return
        if prev is not None and pos == prev:
            step = 0.1 / max(r, 0.1)
            if self.last_change_t is not None and t_now - self.last_change_t > 3 * step + 0.1:
                self._reset()
            return
        tau = 0.5 * (t_prev + t_now)
        fit = self.fit(rate_hint)
        if fit is not None and abs(pos - (fit[0] + fit[1] * tau)) > self.jump_s:
            self._reset()
        self.events.append((tau, pos, self.R - r * (t_now - tau)))
        self.last_change_t = t_now
        while self.events and tau - self.events[0][0] > self.window_s:
            self.events.popleft()

    def _reset(self):
        if self.events:
            self.resets += 1
        self.events.clear()

    def fit(self, rate=None):
        """(a, r, residual rms s): position = a + r·t from the latest poll on;
        None while too few events."""
        if len(self.events) < self.min_events or self.events[-1][0] - self.events[0][0] < 1.0:
            return None
        if rate:
            offs = [p - R for _, p, R in self.events]
            c = statistics.fmean(offs)
            rms = math.sqrt(statistics.fmean((o - c) ** 2 for o in offs))
            return c + self.R - rate * self.t_last, rate, rms
        ts = [e[0] for e in self.events]
        ps = [e[1] for e in self.events]
        a, r, res = linfit(ts, ps)
        return a, r, math.sqrt(statistics.fmean(x * x for x in res))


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
    axr = AX(rekordbox_pid())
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
    pid = rekordbox_pid()
    axr = AX(pid)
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
    pid = rekordbox_pid()
    axr = AX(pid)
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
    pid = rekordbox_pid()
    axr = AX(pid)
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
                      f"grid {grids[title].summary()['beats'] if grids[title] else 'none'} beats")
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
           "grids": {k: (g.summary() if g else None) for k, g in grids.items()},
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
           "grid": grid.summary(), "vs_truth": _err_stats(errs, len(preds)), "fit_resets": fit.resets}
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
               "grid": grid.summary() if grid else None}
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
