"""A body's joints as route sources: a devices-list entry of kind `joints`
reads the body of a depth sensor and feeds each chosen joint's place under its
own role, so a route can drive any knob from a wrist or a head.

    { "role": "people",         // the scheme: people:room2/first/r_wrist.x
      "kind": "joints",
      "device": "room2",        // the depth sensor whose body it reads
      "source": "people",       // "people": the first person a pose model finds
                                // (a Kinect v2); "fit": the body fitted to the cloud
      "joints": ["l_wrist", "r_wrist", "head"],   // names from `bodyspec.JOINTS`
      "centre": [0.0, 0.0],     // metres, the cloud's x and y that read 0.5
      "reach": 1.0,             // metres either side of it that reach 0 and 1
      "hold": true }            // a joint not seen keeps its last place

**The lanes** are `<device>/<who>/<joint>.x` and `.y` (`people:room2/first/r_wrist.y`;
`<who>` is `first` for the pose model's first person and `fit` for the fitted
body), each 0–1: x to the right and y
up in the cloud's frame (a mirrored cloud is already turned), `centre` at
0.5 and `centre ± reach` at 1 and 0, clamped. A route lands a lane on a
knob as any other (`op position` over the knob's range), so a Point's X and
Y follow a hand with a route each. A lane no joint has reached reads NaN,
its routes dormant. A body under `min_person` (default 0.15; the pose model's false people read
0.02–0.07, a person 0.3–0.7) is not read, and a joint under `min_confidence`
(default 0.2) is not seen;
with `hold` (the default) it keeps where it was last seen, and without it the
lane reads NaN until it is found again. While no body is found at all the same
rule applies.

The device asks the registry for the body every frame it is open
(`DeviceRegistry.body`), so the pose model or the fit runs for as long as the
entry is enabled. It is `connected` while a body was read within `timeout`
seconds (default `TIMEOUT_S`), else `lost`, and names no device it cannot
find as `error: …` on open.

A leaf below the registry: numpy, `bodyspec` and `devices`."""

from __future__ import annotations

import math

import numpy as np

from .bodyspec import J, JOINTS
from .devices import BUILTIN_SCHEMES, CLOUD_SCHEME, Base, Context, Port

TIMEOUT_S = 2.0                 # a body unread this long is `lost`
MIN_CONFIDENCE = 0.2            # a joint under this is not seen
MIN_PERSON = 0.15               # a body under this is not read: the model finds false people
SOURCES = ("people", "fit")
DEFAULT_JOINTS = ("l_wrist", "r_wrist")
AXES = ("x", "y")


def _number(entry: dict, key: str, default: float, *, positive: bool = False) -> float:
    v = entry.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v) \
            or (positive and v <= 0):
        raise ValueError(f"{key} = {v!r} is not {'a positive ' if positive else 'a '}number")
    return float(v)


class Layout:
    """An entry's joints, checked: the lane names, the centre and the reach.
    A bad entry is a ValueError naming the key."""

    def __init__(self, entry: dict):
        device = entry.get("device", "")
        raw = entry.get("joints", list(DEFAULT_JOINTS))
        if not isinstance(raw, list) or not raw:
            raise ValueError(f"joints = {raw!r} is not a list of joint names")
        for j in raw:
            if j not in J:
                raise ValueError(f"joints: {j!r} is not one of {', '.join(JOINTS)}")
        if len(set(raw)) != len(raw):
            raise ValueError("joints: a joint is listed twice")
        self.joints: tuple[str, ...] = tuple(raw)
        c = entry.get("centre", [0.0, 0.0])
        if not isinstance(c, list | tuple) or len(c) != 2 \
                or any(isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(v)
                       for v in c):
            raise ValueError(f"centre = {c!r} is not [x, y] in metres")
        self.centre = (float(c[0]), float(c[1]))
        self.reach = _number(entry, "reach", 1.0, positive=True)
        src = entry.get("source", "people")
        if src not in SOURCES:
            raise ValueError(f"source = {src!r} is not one of {', '.join(SOURCES)}")
        self.source = src
        who = "first" if src == "people" else "fit"
        self.names = [f"{device}/{who}/{j}.{a}" for j in self.joints for a in AXES]
        self.min_confidence = _number(entry, "min_confidence", MIN_CONFIDENCE)
        self.min_person = _number(entry, "min_person", MIN_PERSON)

    def lane(self, v: float, centre: float) -> float:
        """`v` metres on 0–1 about `centre`, clamped."""
        u = 0.5 + (v - centre) / (2.0 * self.reach)
        return 0.0 if u < 0.0 else min(u, 1.0)


class JointsDevice(Base):
    """A body's joints as one fed vector under the role (module docstring)."""

    kind = "joints"
    kind_words = "joints"

    def __init__(self, role: str, entry: dict | None = None, ctx: Context | None = None, *,
                 io=None):
        super().__init__(role, entry, ctx, io=io)
        self.schemes, self.feeds, self._rows = self.publishes(role, self.entry)
        self.layout: Layout | None = None
        self.now = 0.0
        self.heard: float | None = None     # the frame clock at the last body read
        self.values = np.empty(0)
        self._names: dict[str, int] = {}
        self._reset()

    @classmethod
    def publishes(cls, role: str, entry: dict | None = None
                  ) -> tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
        """The role is the scheme, as an OSC device's is: its lanes are fed
        under it and it makes no rows."""
        return (role,), (role,), ()

    @property
    def rows(self) -> tuple[str, ...]:
        return self._rows

    def _reset(self) -> None:
        n = len(self.layout.names) if self.layout is not None else 0
        self.values = np.full(n, np.nan)
        self.heard = None

    # ---- the entry ----

    @property
    def timeout(self) -> float:
        return float(self.entry.get("timeout", TIMEOUT_S))

    @property
    def hold(self) -> bool:
        return self.entry.get("hold", True) is not False

    @property
    def watched(self) -> str:
        """The role of the device whose body is read."""
        return str(self.entry.get("device", ""))

    def open(self) -> None:
        from .routing import is_continuous

        role = self.role
        if not is_continuous(role) or role in BUILTIN_SCHEMES or role == CLOUD_SCHEME:
            raise ValueError(f"role {role!r} is a scheme the app already reads — "
                             "give the device another role")
        layout = Layout(self.entry)
        if not self.watched:
            raise ValueError('a joints entry needs device = "<a depth sensor\'s role>"')
        t = _number(self.entry, "timeout", TIMEOUT_S, positive=True)
        if t <= 0:
            raise ValueError(f"timeout = {t!r} is not a positive number of seconds")
        self.layout = layout
        self.io = self                      # open: there is nothing to close but the lanes
        self._reset()
        self._names = {n: i for i, n in enumerate(layout.names)}

    def close(self) -> None:
        router = self.__dict__.pop("_router", None)
        self.io = None
        self._reset()
        if router is not None:
            for d in (router.feeds, router.labels, router.rests, router.names):
                d.pop(self.role, None)

    # ---- the status line ----

    @property
    def status(self) -> str:
        if self.error or self.io is None:
            return super().status
        heard = self.heard
        return "connected" if heard is not None and self.now - heard <= self.timeout else "lost"

    @property
    def last(self) -> str:
        lay = self.layout
        if lay is None:
            return ""
        return f"{self.watched} {lay.source}  ·  {', '.join(lay.joints)}"

    @property
    def sources(self) -> tuple[Port, ...]:
        try:
            lay = self.layout or Layout(self.entry)
        except ValueError:
            return ()
        return tuple(Port(n, n, rest=0.5, group=n.rsplit(".", 1)[0].rsplit("/", 1)[1], scheme=self.role)
                     for n in lay.names)

    # ---- the frame ----

    def poll(self, dt: float, now: float) -> None:
        """Read the body the device sees now into the lanes: each joint seen
        lands its x and y, one not seen keeps its place (`hold`) or goes NaN."""
        self.now = now
        lay, devices = self.layout, getattr(self.ctx, "devices", None)
        if lay is None or devices is None:
            return
        body = devices.body(self.watched, lay.source)     # DEBT: joints-asks-every-frame
        if body is not None and float(getattr(body, "confidence", 1.0)) < lay.min_person:
            body = None
        seen = np.zeros(len(lay.joints), bool)
        if body is not None:
            self.heard = now
            conf = np.asarray(body.joint_confidence)
            for k, name in enumerate(lay.joints):
                p = np.asarray(body.joint(name), float)
                if conf[J[name]] < lay.min_confidence or not np.all(np.isfinite(p)):
                    continue
                self.values[2 * k] = lay.lane(p[0], lay.centre[0])
                self.values[2 * k + 1] = lay.lane(p[1], lay.centre[1])
                seen[k] = True
        if not self.hold:
            for k in np.flatnonzero(~seen):
                self.values[2 * k:2 * k + 2] = np.nan

    def feed(self, router) -> None:
        """The lanes' names and rests published once per open, then the vector
        (None until a joint has been seen)."""
        lay, role = self.layout, self.role
        self._router = router
        if lay is None:
            return
        if router.names.get(role) is not self._names:
            router.labels[role] = list(lay.names)
            router.rests[role] = [0.5] * len(lay.names)
            router.names[role] = self._names
        router.feed(role, None if np.all(np.isnan(self.values)) else self.values.copy())

    def targets(self) -> list[tuple]:
        return []
