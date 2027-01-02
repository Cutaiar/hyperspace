"""The Ultraleap tracking service through the ``leap`` bindings: what the program that reads the hands
(`leapsource`) imports, and the one place that does.

`features` and `skeleton` copy one ``leap`` hand into plain floats, in the units and names
`hands.core` says; `LeapSource` keeps the newest frame of both.

``leap`` is imported as a source is made: it is there only with the ``hands`` group installed."""

from __future__ import annotations

import math
import threading
import time

from .spec import BONES, DIGITS, PALM_W, PINCHES, TRACKING_MODES
from .tape import STALE_S

_NO_ROT = (0.0, 0.0, 0.0, 1.0)


def _side(hand) -> str:
    t = getattr(hand.type, "name", None) or str(hand.type)
    return "left" if t.rsplit(".", 1)[-1].lower() == "left" else "right"


def _tip(digit):
    """The fingertip: the far end of the distal bone."""
    return digit.distal.next_joint


def pinches(hand) -> dict[str, float]:
    """Thumb tip to each finger tip, divided by palm width.

    A ratio, not a distance, so one threshold fits every hand: a big hand
    and a small hand touching read alike. Empty when the bindings gave no
    digits (the palm-only namespaces the tests build).
    """
    thumb = getattr(hand, "thumb", None)
    if thumb is None:
        return {}
    t = _tip(thumb)
    scale = float(getattr(hand.palm, "width", 0.0) or 0.0) or PALM_W
    out = {}
    for f in PINCHES:
        d = _tip(getattr(hand, f))
        out[f"pinch_{f}"] = math.dist((t.x, t.y, t.z), (d.x, d.y, d.z)) / scale
    return out


def features(hand) -> dict[str, float]:
    """Every feature of one ``leap`` Hand in its native unit (see the table).

    Duck-typed on the bindings' attribute names, so tests pass plain
    namespaces. Rotations are already mirrored for the left hand.
    """
    palm = hand.palm
    p, n, d = palm.position, palm.normal, palm.direction
    roll = math.degrees(math.atan2(n.x, -n.y))
    pitch = math.degrees(math.atan2(d.y, -d.z))
    yaw = math.degrees(math.atan2(d.x, -d.z))
    if _side(hand) == "right":
        roll = -roll         # thumb-up is −roll on the right hand
    else:
        yaw = -yaw           # fingers-outward is −x on the left hand
    return {
        "x": float(p.x), "y": float(p.y), "z": float(p.z),
        "roll": roll, "pitch": pitch, "yaw": yaw,
        "grab": float(hand.grab_strength), "pinch": float(hand.pinch_strength),
        "grab_angle": math.degrees(float(hand.grab_angle)),
        "pinch_mm": float(hand.pinch_distance),
        **pinches(hand),
    }


def _v3(v) -> tuple[float, float, float]:
    return (float(v.x), float(v.y), float(v.z))


def _quat(q) -> tuple[float, float, float, float]:
    if q is None:
        return _NO_ROT
    return (float(q.x), float(q.y), float(q.z), float(q.w))


def _bone(b) -> dict:
    return {"prev": _v3(b.prev_joint), "next": _v3(b.next_joint),
            "width": float(getattr(b, "width", 0.0) or 0.0),
            "rot": _quat(getattr(b, "rotation", None))}


def _digit_bones(digit) -> list:
    """A digit's four bones, base to tip: by name, else the `bones` list."""
    named = [getattr(digit, n, None) for n in BONES]
    if all(b is not None for b in named):
        return named
    return list(getattr(digit, "bones", ()))[:len(BONES)]


def skeleton(hand) -> dict:
    """One ``leap`` Hand's skeleton as plain floats (mm, the SDK's frame):

      palm, normal, direction   3-tuples; width (mm, PALM_W when unreported)
      digits                    five lists (DIGITS order) of four bones
                                (BONES order), each {prev, next, width, rot}:
                                joints as 3-tuples, rot a quaternion (x, y, z, w)
      arm                       one bone (elbow → wrist), or None

    Copied, so nothing the SDK owns outlives its callback. `digits` is
    empty when the bindings gave none (the palm-only namespaces tests build).
    """
    palm = hand.palm
    digits = []
    if getattr(hand, "thumb", None) is not None:
        for name in DIGITS:
            bones = _digit_bones(getattr(hand, name))
            if len(bones) != len(BONES):
                digits = []
                break
            digits.append([_bone(b) for b in bones])
    arm = getattr(hand, "arm", None)
    return {
        "palm": _v3(palm.position), "normal": _v3(palm.normal),
        "direction": _v3(palm.direction),
        "width": float(getattr(palm, "width", 0.0) or 0.0) or PALM_W,
        "digits": digits,
        "arm": _bone(arm) if arm is not None and hasattr(arm, "prev_joint") else None,
    }


class LeapSource:
    """The Ultraleap tracking service through the ``leap`` bindings.

    Connects on a thread (the service may be slow or absent), sets the
    tracking mode, and keeps the newest frame: `snapshot()`. `there`: a
    camera is plugged in. `wanted` False: frames are let go unread.
    """

    def __init__(self, mode: str = "desktop", clock=time.monotonic):
        import leap

        self.clock = clock
        self.status = "connecting"
        self.there, self.wanted = False, True
        self._lock = threading.Lock()
        self._hands: dict[str, tuple[dict, float]] = {}
        self._skel: dict[str, dict] = {}
        self._seq = 0
        self._t = -1.0
        src = self

        class _Listener(leap.Listener):
            def on_connection_event(self, event):
                src.status = "connected"

            def on_connection_lost_event(self, event):
                src.status, src.there = "service lost", False

            def on_device_event(self, event):
                src.status, src.there = "tracking", True

            def on_device_lost_event(self, event):
                src.status, src.there = "no camera", False

            def on_tracking_event(self, event):
                src.there = True
                if src.wanted:
                    src._frame(event.hands)

            def on_error(self, error):
                # the SDK's poll thread reports anything that raised in a
                # callback here — _frame included — and otherwise drops it,
                # so a hand that never shows would have no reason given
                src.status = f"error: {type(error).__name__}: {error}"[:120]

        self.conn = leap.Connection()
        self.conn.add_listener(_Listener())
        self._modes = leap.TrackingMode

        def connect():
            try:
                self.conn.connect(auto_poll=True)
                self.conn.set_tracking_mode(self._mode(mode))
            except Exception as e:  # noqa: BLE001 — service missing / refused
                self.status = f"{type(e).__name__}: {e}"[:120]

        # kept so a test (or a probe) can wait for the attempt to finish
        self.connecting = threading.Thread(target=connect, name="leap-connect", daemon=True)
        self.connecting.start()

    def _mode(self, mode: str):
        return getattr(self._modes, TRACKING_MODES.get(mode.lower(), "Desktop"))

    def set_mode(self, mode: str) -> None:
        self.connecting.join(5.0)
        try:
            self.conn.set_tracking_mode(self._mode(mode))
        except Exception as e:  # noqa: BLE001 — refused: said, and the frames go on
            self.status = f"{type(e).__name__}: {e}"[:120]

    def _frame(self, hands) -> None:
        """SDK thread: one tracking frame. Two hands of one side (rare,
        briefly, on a crossover) keep the more confident — for the
        features and the skeleton alike, so both are the same hand."""
        out: dict[str, tuple[dict, float]] = {}
        skel: dict[str, dict] = {}
        for h in hands:
            side, conf = _side(h), float(h.confidence)
            if side not in out or conf > out[side][1]:
                out[side] = (features(h), conf)
                try:
                    skel[side] = skeleton(h)
                except Exception:  # noqa: BLE001 — display only: never cost the axes a frame
                    skel.pop(side, None)
        with self._lock:
            self._hands, self._skel = out, skel
            self._seq, self._t = self._seq + 1, self.clock()
        # a tracking frame is proof the tracker is live: an error, a lost
        # service or a lost camera the SDK reported before it (a USB or
        # HDMI re-sync, one callback that raised) is over. Without this the
        # status stayed bad while frames kept coming, `on` stayed false and
        # HandsIO fed the router nothing: the ghost hands drew, but no
        # route moved, in any loadable patch, until the next launch
        self.status = "tracking"

    def latest(self) -> tuple[int, float, dict[str, tuple[dict, float]]]:
        """(frame seq, receipt time, side → (features, confidence))."""
        with self._lock:
            seq, t, hands = self._seq, self._t, self._hands
        if self.clock() - t > STALE_S:
            hands = {}
        return seq, t, hands

    def skeletons(self) -> tuple[int, float, dict[str, dict]]:
        """(frame seq, receipt time, side → `skeleton`), under the same
        lock and the same staleness rule as `latest()`."""
        seq, t, _, skel = self.snapshot()
        return seq, t, skel

    def snapshot(self) -> tuple[int, float, dict, dict]:
        """`latest()` and `skeletons()` of one frame, read under one lock:
        (seq, receipt time, side → (features, confidence), side → skeleton)."""
        with self._lock:
            seq, t, hands, skel = self._seq, self._t, self._hands, self._skel
        if self.clock() - t > STALE_S:
            hands, skel = {}, {}
        return seq, t, hands, skel

    @property
    def on(self) -> bool:
        return self.status in ("connected", "tracking")

    def close(self) -> None:
        try:
            self.conn.disconnect()
        except Exception:  # noqa: BLE001, S110
            pass
