"""Every contact on the trackpad, which the gesture recognizer will not give:
a pan, a zoom and a turn out of one gesture.

macOS arbitrates a touch into exactly one gesture. A slide is a scroll or a
pinch and never both, the lane is locked until the fingers lift, and a magnify
event carries no touches to take a centroid from — so the public API cannot
pan and zoom at the same time, whatever order the events are read in
(`pinch.py` takes what it does leave). MultitouchSupport reports every
contact's position under that arbitration, at about 125 Hz, and two contacts
carry a centroid, a distance and an angle at once.

It is a private framework whose per-contact record is undocumented, so it
stays off until ``"multitouch": true`` in the ``trackpad`` namespace asks for it, and every frame is
checked against the layout before a byte of it is believed: the frame number
and the timestamp the callback is handed must also be in the record, and a
position must be in [0, 1]. The first frame that fails is the last one read:
`live` goes False for the rest of the run and `ui_graph._scroll` reads the
wheel and the pinch exactly as it does with this off.

Cold, as `pinch` is (`hotreload.MODULES` leaves it out): the callback adds to
this module's globals, so a reloaded copy would sum nothing.
"""

from __future__ import annotations

import atexit
import math
import struct
import sys
import threading
import time
from dataclasses import dataclass

# DEBT: private-multitouch
FRAMEWORK = "/System/Library/PrivateFrameworks/MultitouchSupport.framework/MultitouchSupport"

STRIDE = 96              # bytes per contact record
AT_FRAME = 0             # int32: the frame number, the callback's own
AT_STAMP = 8             # double: its timestamp
AT_IDENT = 16            # int32: this contact's identity, held while it stays down
AT_POS = 32              # two floats: where it is, 0..1 across the pad and up it
STAMP_TOL = 1e-6         # a record's timestamp is the callback's, to the bit
CONTACTS = 16            # more than this is not a contact count
STALE_S = 0.1            # a sum nothing took for this long is thrown away
MIN_SPAN = 1e-4          # contacts closer than this have no distance to divide by
SQUARE = 1.0             # the pad's height over its width, where it will not say

_lock = threading.Lock()
_pan = (0.0, 0.0)
_zoom = 0.0
_turn = 0.0
_at = 0.0
# every pad keeps its own: its contacts last frame, its shape, how many fingers
# are on it. One pad's frames are never measured against another's — the
# identities are each pad's own and may be the same number on both
_was: dict[int, dict[int, tuple[float, float]]] = {}
_aspects: dict[int, float] = {}
_down: dict[int, int] = {}
_frame_at = 0.0          # when a frame last arrived, which is not when it last moved
_live = False
_callback = None         # the framework holds this by address: it must outlive the call
_bytes_at = None         # ctypes.string_at, looked up once: the callback runs at 125 Hz
_lib = None              # the framework, held so `stop` can reach the devices it started
_started: list[int] = [] # every device `install` registered the callback on
DRAIN_S = 0.05           # a frame already dispatched when the devices stop: several at 125 Hz


@dataclass(frozen=True)
class Gesture:
    """What the hand did between two frames of contacts.

    `dx` / `dy`: the centroid's move in pad widths, x across the pad and y up
    it away from the hand — the same unit both ways, so equal travel under the
    fingers is equal travel on the canvas. `zoom`: the log of how much the
    contacts spread apart, so a sum of them is the log of the whole gesture's.
    `turn`: degrees they turned, anticlockwise.
    """

    dx: float
    dy: float
    zoom: float
    turn: float


def contacts(blob: bytes, n: int, frame: int, stamp: float,
             ) -> dict[int, tuple[float, float]] | None:
    """One frame's contacts as identity → position, or None where the bytes are
    not the layout this module knows.

    The check is the callback's own arguments: a record whose frame number and
    timestamp are not the ones handed in is not a record, and a position
    outside [0, 1] is not a position, and contacts that do not each have an
    identity of their own are not contacts. A macOS that moves a field answers
    None here rather than a plausible number.
    """
    if not 0 < n <= CONTACTS or len(blob) < n * STRIDE:
        return None
    out: dict[int, tuple[float, float]] = {}
    for k in range(n):
        o = k * STRIDE
        if struct.unpack_from("<i", blob, o + AT_FRAME)[0] != frame:
            return None
        if abs(struct.unpack_from("<d", blob, o + AT_STAMP)[0] - stamp) > STAMP_TOL:
            return None
        x, y = struct.unpack_from("<ff", blob, o + AT_POS)
        if not (0.0 <= x <= 1.0 and 0.0 <= y <= 1.0):
            return None
        out[struct.unpack_from("<i", blob, o + AT_IDENT)[0]] = (x, y)
    # one identity per contact: a field that is the same in every record (a
    # state, a flag) would collapse them all onto one key and leave `between`
    # with nothing to measure, quietly, instead of falling back
    return out if len(out) == n else None


def _turned(a: float) -> float:
    """An angle difference folded into (-180, 180], so passing straight up is
    half a degree and not most of a circle."""
    return (a + 180.0) % 360.0 - 180.0


def _spread(pts: list[tuple[float, float]]) -> tuple[float, float]:
    """The mean distance between a frame's contacts and their mean angle, the
    pair at a time: what spreading them changes, and what turning them does."""
    ds, angs = [], []
    for i in range(len(pts)):
        for j in range(i + 1, len(pts)):
            dx, dy = pts[j][0] - pts[i][0], pts[j][1] - pts[i][1]
            ds.append(math.hypot(dx, dy))
            angs.append(math.degrees(math.atan2(dy, dx)))
    return sum(ds) / len(ds), sum(angs) / len(angs)


def between(was: dict[int, tuple[float, float]],
            now: dict[int, tuple[float, float]], aspect: float = SQUARE) -> Gesture | None:
    """What the hand did between two frames, read from the contacts in both.

    Fewer than two contacts in both is no gesture: a finger put down or lifted
    starts the measurement again rather than moving the picture by the whole
    difference between one hand and another.

    `aspect` is the pad's height over its width. A contact's y is normalized by
    the pad's height and its x by the pad's width, so on a pad that is not
    square the two are different lengths: left as they come, a hand turned
    through a right angle at a constant spread would read as a zoom of the
    pad's whole aspect (1.6x on a 124.8 x 76.8 mm pad), and a slide up would
    pan further than the same slide sideways. Scaling y by `aspect` puts both
    in pad widths, where a distance is a distance and an angle is an angle.
    """
    ids = sorted(set(was) & set(now))
    if len(ids) < 2:
        return None
    old = [(p[0], p[1] * aspect) for p in (was[i] for i in ids)]
    new = [(p[0], p[1] * aspect) for p in (now[i] for i in ids)]
    ox = sum(p[0] for p in old) / len(old)
    oy = sum(p[1] for p in old) / len(old)
    nx = sum(p[0] for p in new) / len(new)
    ny = sum(p[1] for p in new) / len(new)
    od, oa = _spread(old)
    nd, na = _spread(new)
    zoom = math.log(nd / od) if od > MIN_SPAN and nd > MIN_SPAN else 0.0
    return Gesture(nx - ox, ny - oy, zoom, _turned(na - oa))


def _add(g: Gesture) -> None:
    global _pan, _zoom, _turn, _at
    now = time.monotonic()
    if now - _at > STALE_S:
        _pan, _zoom, _turn = (0.0, 0.0), 0.0, 0.0
    _pan = (_pan[0] + g.dx, _pan[1] + g.dy)
    _zoom += g.zoom
    _turn += g.turn
    _at = now


def take() -> Gesture | None:
    """The pan, zoom and turn since the last take, then None until the fingers
    move again. None too while this is off, or once a frame has failed the
    layout check."""
    global _pan, _zoom, _turn
    with _lock:
        if not _live or time.monotonic() - _at > STALE_S:
            _pan, _zoom, _turn = (0.0, 0.0), 0.0, 0.0
            return None
        if _pan == (0.0, 0.0) and not _zoom and not _turn:
            return None
        g = Gesture(_pan[0], _pan[1], _zoom, _turn)
        _pan, _zoom, _turn = (0.0, 0.0), 0.0, 0.0
        return g


def live() -> bool:
    """Is raw multitouch this run's trackpad path? While it is and fingers are
    down, `ui_graph._scroll` ignores the wheel, because the recognizer is still
    turning the same fingers into scroll and magnify events of its own."""
    return _live


def touching() -> bool:
    """Are two or more contacts on a pad now, on any of them? The mouse's wheel
    still has to reach the canvas while the hand is off the trackpad, and a
    hand resting still is on the pad even though it is moving nothing."""
    return (_live and max(_down.values(), default=0) >= 2
            and time.monotonic() - _frame_at <= STALE_S)


def _fail(why: str) -> None:
    """Give up for the rest of the run: a record that is not the known layout
    is never read a second way.

    The device is left running rather than stopped, because this is called from
    inside the framework's own callback and stopping a device from there is its
    business, not ours. Every later frame returns at the `_live` check.
    """
    global _live
    _live = False
    print(f"multitouch: {why} — the trackpad falls back to scroll and pinch", file=sys.stderr)


def _seen(device, data, n, stamp, frame) -> None:
    global _frame_at
    with _lock:
        if not _live or _bytes_at is None:
            return
        pad = int(device or 0)
        _down[pad] = max(int(n), 0)
        _frame_at = time.monotonic()
        if not data or not 0 < n <= CONTACTS:
            _was.pop(pad, None)                         # the hand is off this pad
            return
        now = contacts(_bytes_at(data, n * STRIDE), n, frame, stamp)
        if now is None:
            _fail("a contact frame is not the layout this build knows")
            return
        was = _was.get(pad)
        if was is not None:
            moved = between(was, now, _aspects.get(pad, SQUARE))
            if moved is not None:
                _add(moved)
        _was[pad] = now


def _surface(lib, dev, ctypes) -> float:
    """The pad's height over its width, from `MTDeviceGetSensorSurfaceDimensions`
    (hundredths of a millimetre), or 0.0 where the device will not say."""
    try:
        f = lib.MTDeviceGetSensorSurfaceDimensions
        f.restype = ctypes.c_int
        f.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)]
        w, h = ctypes.c_int(0), ctypes.c_int(0)
        f(ctypes.c_void_p(dev), ctypes.byref(w), ctypes.byref(h))
        return h.value / w.value if w.value > 0 and h.value > 0 else 0.0
    except Exception:  # noqa: BLE001 — an older framework: nothing is scaled
        return 0.0


def stop() -> None:
    """Stop every device `install` started and take the callback off it.

    The framework calls the callback on a thread of its own, so a device left
    running at exit calls into a closure the interpreter has already freed, and
    the process dies of it (SIGSEGV in ``MTAlg_IssueContactFrameCallbacks``).
    `install` registers this with `atexit`, which runs while the closure still
    lives. The sleep releases the GIL so a frame dispatched before the stop
    finishes first. Safe to call twice.
    """
    global _live
    _live = False
    if _lib is None or not _started:
        return
    import ctypes

    for dev in _started:
        try:
            _lib.MTUnregisterContactFrameCallback(ctypes.c_void_p(dev), _callback)
            _lib.MTDeviceStop(ctypes.c_void_p(dev))
        except Exception:  # noqa: BLE001, S110 — at exit: nothing left to tell
            pass
    _started.clear()
    time.sleep(DRAIN_S)


def install(enabled: bool) -> bool:
    """Start listening, once. False where the ``trackpad`` namespace's ``multitouch`` is off, off
    macOS, or where the framework or its devices will not answer — the caller
    needs no branch of its own, since `take` then returns None and `live` is
    False."""
    global _live, _callback, _bytes_at, _lib
    if _live or not enabled or sys.platform != "darwin":
        return _live
    try:
        import ctypes

        lib = ctypes.CDLL(FRAMEWORK)
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        lib.MTDeviceCreateList.restype = ctypes.c_void_p
        lib.MTDeviceCreateDefault.restype = ctypes.c_void_p
        lib.MTRegisterContactFrameCallback.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.MTDeviceStart.restype = ctypes.c_int
        lib.MTDeviceStart.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.MTUnregisterContactFrameCallback.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        lib.MTDeviceStop.argtypes = [ctypes.c_void_p]
        cf.CFArrayGetCount.restype = ctypes.c_long
        cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
        cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
        cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]

        found = []
        arr = lib.MTDeviceCreateList()
        if arr:
            for i in range(cf.CFArrayGetCount(ctypes.c_void_p(arr))):
                found.append(cf.CFArrayGetValueAtIndex(ctypes.c_void_p(arr), i))
        if not found:
            one = lib.MTDeviceCreateDefault()
            if one:
                found.append(one)
        if not found:
            print("multitouch: no trackpad answers — scroll and pinch as usual",
                  file=sys.stderr)
            return False

        proto = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p,
                                 ctypes.c_int, ctypes.c_double, ctypes.c_int)

        def frame(device, data, n, stamp, number):
            try:
                _seen(device, data, n, stamp, number)
            except Exception:  # noqa: BLE001, S110 — never raise back into C
                pass
            return 0

        _callback = proto(frame)
        _bytes_at = ctypes.string_at
        _lib = lib
        atexit.register(stop)
        _live = True                                    # `_seen` reads this
        reading = 0
        for dev in found:
            # each pad's own shape, so a distance and an angle are the hand's
            # and not the pad's. Where one will not say, its own is unscaled
            _aspects[int(dev)] = _surface(lib, dev, ctypes) or SQUARE
            lib.MTRegisterContactFrameCallback(ctypes.c_void_p(dev), _callback)
            _started.append(int(dev))
            reading += lib.MTDeviceStart(ctypes.c_void_p(dev), 0) == 0
        _live = reading > 0
        shapes = ", ".join(f"{a:.3f}" for a in _aspects.values())
        print(f"multitouch: {reading} trackpad{'' if reading == 1 else 's'} read under the "
              f"gesture recognizer, aspect {shapes} — GRAPH pans and zooms together"
              if _live else
              "multitouch: no trackpad would start — scroll and pinch as usual",
              file=sys.stderr)
    except Exception as exc:                            # noqa: BLE001
        _live = False
        print(f"multitouch: {exc} — the trackpad falls back to scroll and pinch",
              file=sys.stderr)
    return _live
