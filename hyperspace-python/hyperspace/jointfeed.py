"""A body's joints as route lanes: what a depth sensor that finds people
publishes under its `people` scheme, so a route can drive any knob from a
wrist or a head (`people:first/r_wrist.x` lands on a Point's X by position).

The lanes are `first/<joint>.x` and `first/<joint>.y` for every joint of
`bodyspec.JOINTS` (the first person the pose model finds: `people.first`),
each 0–1: x to the right and y up in the cloud's frame (a mirrored cloud is
already turned), `centre` (metres) at 0.5 and `centre ± reach` at 1 and 0,
clamped. A lane no joint has reached reads NaN, its routes dormant.

A body under `MIN_PERSON` confidence is not read: the model finds false people
(0.02–0.07 where a person reads 0.3–0.7) and the first of them would peg the
lanes. A joint under `MIN_CONFIDENCE` is not seen. A joint not seen keeps the
place it was last seen.

`JointLanes` holds the values and reads a body into them; the device that owns
the people (`kinect2.Kinect2Device`) publishes them. A leaf: numpy and
`bodyspec`."""

from __future__ import annotations

import numpy as np

from .bodyspec import J, JOINTS
from .devices import Port

MIN_PERSON = 0.15       # a body under this confidence is not read
MIN_CONFIDENCE = 0.2    # a joint under this is not seen
WHO = "first"
AXES = ("x", "y")


class JointLanes:
    """The lanes' names and values for a `centre` (x, y metres) and `reach`
    (metres to either end of a lane)."""

    def __init__(self, centre: tuple[float, float] = (0.0, 0.0), reach: float = 1.0):
        self.centre = (float(centre[0]), float(centre[1]))
        self.reach = float(reach)
        self.names = [f"{WHO}/{j}.{a}" for j in JOINTS for a in AXES]
        self.index = {n: i for i, n in enumerate(self.names)}
        self.values = np.full(len(self.names), np.nan)

    def ports(self, scheme: str) -> tuple[Port, ...]:
        """One port a lane, folded by joint, under `scheme`."""
        return tuple(Port(n, n, rest=0.5, group=n.rsplit(".", 1)[0].rsplit("/", 1)[1],
                          scheme=scheme) for n in self.names)

    def lane(self, v: float, centre: float) -> float:
        u = 0.5 + (v - centre) / (2.0 * self.reach)
        return 0.0 if u < 0.0 else min(u, 1.0)

    def read(self, body) -> bool:
        """Land `body`'s joints (a `people.Person`, or None) in the lanes; True
        when a body was read."""
        if body is None or float(getattr(body, "confidence", 1.0)) < MIN_PERSON:
            return False
        conf = np.asarray(body.joint_confidence)
        for name in JOINTS:
            p = np.asarray(body.joint(name), float)
            if conf[J[name]] < MIN_CONFIDENCE or not np.all(np.isfinite(p)):
                continue
            k = 2 * J[name]
            self.values[k] = self.lane(p[0], self.centre[0])
            self.values[k + 1] = self.lane(p[1], self.centre[1])
        return True
