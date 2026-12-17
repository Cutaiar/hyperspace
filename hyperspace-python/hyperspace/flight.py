"""A flight camera's model: an aircraft's attitude, speed and a closed region
it cannot leave. Pure numpy, no GL, nothing from the package.

The model flies in a **unit sandbox**: a sphere of radius 1 about the origin.
Every length is in sandbox units and every speed in sandbox units a second,
so the flight feels the same however large the scene it flies through is.
`Sphere` is the one place a sandbox meets the world: a centre and a radius,
`world = centre + radius · unit`. A flight's position is held in sandbox
units, so a sandbox that grows or shrinks (a field gets more copies, a shape
is scaled) carries the aircraft with it, still inside.

Four controls and no more, the set of a stick and a throttle lever:

- `roll`, `pitch`, `yaw`, each −1…1: a rate command, the stick's deflection
  (a tilt of a handheld controller reads the same). +1 rolls right, pitches
  the nose up, yaws the nose right.
- `throttle`, 0…1: the speed asked for, between `Envelope.v_min` and
  `Envelope.v_max`. `brake`, 0…1, takes it back down toward `v_min`.

The aircraft never stops (`v_min`) and cannot leave the sphere, by three
layers:

1. **Free** inside `Envelope.soft_start` of the radius: the pilot's alone.
2. **Turn-back** from there to the wall: the more the aircraft is in the
   band and the more its nose points outward, the more of the pilot's turn
   is replaced by a turn toward the centre, and the lower the top speed.
   The band is wider than the turn the assist needs at the speed it allows
   (`Envelope.turn_radius_at_wall`), so the aircraft comes about inside it.
3. **Wall** at radius 1: the position is held on the sphere and the nose
   turned onto its tangent plane. Nothing the controls do reaches past it.

`Controls.recall` hands the aircraft to the turn-back whatever the band
says: it levels and flies at the centre until it is near it. `Controls.level`
rolls the wings back to the horizon whenever the roll stick is centred.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

# the quaternion (x, y, z, w) of no turn; a camera's own frame looks down −z, y up, x right
_ID = (0.0, 0.0, 0.0, 1.0)
_UP = np.array([0.0, 1.0, 0.0])


# ---- the sandbox in the world ----

@dataclass(frozen=True)
class Sphere:
    """A sandbox's place in the world: its `centre` (x, y, z) and `radius`,
    world units. The sandbox is turned about nothing: only moved and scaled."""

    centre: tuple[float, float, float] = (0.0, 0.0, 0.0)
    radius: float = 1.0

    def to_world(self, unit) -> np.ndarray:
        """A sandbox point (or points, rows) as world coordinates."""
        return np.asarray(self.centre, dtype=np.float64) + self.radius * np.asarray(unit, dtype=np.float64)

    def to_unit(self, world) -> np.ndarray:
        """A world point (or points, rows) as sandbox coordinates."""
        return (np.asarray(world, dtype=np.float64) - np.asarray(self.centre, dtype=np.float64)) / self.radius


# ---- quaternions (x, y, z, w) ----

def _qmul(a: np.ndarray, b: np.ndarray) -> np.ndarray:
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return np.array([aw * bx + ax * bw + ay * bz - az * by,
                     aw * by - ax * bz + ay * bw + az * bx,
                     aw * bz + ax * by - ay * bx + az * bw,
                     aw * bw - ax * bx - ay * by - az * bz])


def _qnorm(q: np.ndarray) -> np.ndarray:
    n = float(np.linalg.norm(q))
    return np.array(_ID) if n < 1e-12 else q / n


def _qexp(w: np.ndarray) -> np.ndarray:
    """The unit quaternion of the turn by the rotation vector `w` (radians, axis · angle)."""
    a = float(np.linalg.norm(w))
    if a < 1e-12:
        return np.array([w[0] / 2.0, w[1] / 2.0, w[2] / 2.0, 1.0])
    s = math.sin(a / 2.0) / a
    return np.array([w[0] * s, w[1] * s, w[2] * s, math.cos(a / 2.0)])


def _matrix(q: np.ndarray) -> np.ndarray:
    """The 3×3 rotation of the unit quaternion `q`: its columns are the body's
    right, up and back axes in the world's."""
    x, y, z, w = q
    return np.array([[1 - 2 * (y * y + z * z), 2 * (x * y - z * w), 2 * (x * z + y * w)],
                     [2 * (x * y + z * w), 1 - 2 * (x * x + z * z), 2 * (y * z - x * w)],
                     [2 * (x * z - y * w), 2 * (y * z + x * w), 1 - 2 * (x * x + y * y)]])


def _between(a: np.ndarray, b: np.ndarray, side: np.ndarray | None = None) -> np.ndarray:
    """The rotation vector of the shortest turn taking unit `a` onto unit `b`.
    Exactly opposite, every turn is as short as another: `side` (a unit vector
    across `a`) is the axis the half turn is made about, or none when it has
    no axis to give."""
    axis = np.cross(a, b)
    s = float(np.linalg.norm(axis))
    c = float(np.dot(a, b))
    if s < 1e-9:
        if c > 0.0 or side is None:
            return np.zeros(3)
        return side * math.pi
    return axis / s * math.atan2(s, c)


def look_at(position, target, up=_UP) -> np.ndarray:
    """The orientation (x, y, z, w) of a camera at `position` looking at
    `target`, y up as near as it can: a camera that looks straight along `up`
    keeps world z as its up's guide."""
    f = np.asarray(target, dtype=np.float64) - np.asarray(position, dtype=np.float64)
    n = float(np.linalg.norm(f))
    f = np.array([0.0, 0.0, -1.0]) if n < 1e-12 else f / n
    r = np.cross(f, up)
    if np.linalg.norm(r) < 1e-6:
        r = np.cross(f, np.array([0.0, 0.0, 1.0]))
    r /= np.linalg.norm(r)
    u = np.cross(r, f)
    m = np.stack([r, u, -f], axis=1)             # the body's right, up, back as columns
    return _qnorm(_from_matrix(m))


def _from_matrix(m: np.ndarray) -> np.ndarray:
    t = m[0, 0] + m[1, 1] + m[2, 2]
    if t > 0.0:
        s = math.sqrt(t + 1.0) * 2.0
        return np.array([(m[2, 1] - m[1, 2]) / s, (m[0, 2] - m[2, 0]) / s,
                         (m[1, 0] - m[0, 1]) / s, 0.25 * s])
    i = int(np.argmax([m[0, 0], m[1, 1], m[2, 2]]))
    j, k = (i + 1) % 3, (i + 2) % 3
    s = math.sqrt(m[i, i] - m[j, j] - m[k, k] + 1.0) * 2.0
    q = np.zeros(4)
    q[i] = 0.25 * s
    q[j] = (m[j, i] + m[i, j]) / s
    q[k] = (m[k, i] + m[i, k]) / s
    q[3] = (m[k, j] - m[j, k]) / s
    return q


def _smooth(t: float) -> float:
    t = min(max(t, 0.0), 1.0)
    return t * t * (3.0 - 2.0 * t)


# ---- the controls and the envelope ----

@dataclass
class Controls:
    """What the pilot asks for this frame. Rates −1…1 (the stick), throttle
    and brake 0…1, and the two assists. A value that is no finite number
    reads as its rest (`Flight.step`)."""

    roll: float = 0.0
    pitch: float = 0.0
    yaw: float = 0.0
    throttle: float = 0.5
    brake: float = 0.0
    level: bool = True
    recall: bool = False


@dataclass(frozen=True)
class Envelope:
    """How the aircraft handles, in sandbox units (radius 1) and seconds.

    `v_min`, `v_max` the speed range; `speed_tau`, `brake_tau` the time it
    takes to come to a new target, speeding up or slowing down. `roll_rate`,
    `pitch_rate`, `yaw_rate` the turn at full deflection, radians a second.
    `soft_start` where the turn-back begins, as a fraction of the radius;
    `assist_rate` the turn it makes toward the centre; `wall_speed` the share
    of top speed left at the wall; `level_gain` how fast the wings level a
    second; `home_radius` how near the centre a recall lets go."""

    v_min: float = 0.10
    v_max: float = 0.55
    speed_tau: float = 0.8
    brake_tau: float = 0.35
    roll_rate: float = 2.4
    pitch_rate: float = 1.3
    yaw_rate: float = 0.9
    soft_start: float = 0.62
    assist_rate: float = 2.0
    wall_speed: float = 0.55
    level_gain: float = 1.6
    home_radius: float = 0.18

    def turn_radius_at_wall(self) -> float:
        """The radius of the circle the turn-back flies at the speed it allows
        at the wall: what the band must be wider than."""
        return self.v_max * self.wall_speed / self.assist_rate

    def band(self) -> float:
        return 1.0 - self.soft_start


ENVELOPE = Envelope()


# ---- the aircraft ----

@dataclass
class Flight:
    """An aircraft: where it is in the unit sandbox (`p`), how it is turned
    (`q`, the unit quaternion (x, y, z, w) of a camera looking down its own −z
    with y up and x right: a `world.Pose`'s orientation) and how fast it
    flies (`speed`, units a second, along the nose)."""

    p: np.ndarray = field(default_factory=lambda: np.array([0.0, 0.0, 0.8]))
    q: np.ndarray = field(default_factory=lambda: np.array(_ID))
    speed: float = ENVELOPE.v_min

    def __post_init__(self) -> None:
        self.p = np.asarray(self.p, dtype=np.float64).copy()
        self.q = _qnorm(np.asarray(self.q, dtype=np.float64).copy())

    # ---- what it is ----
    def axes(self) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """The nose, up and right, unit vectors in the sandbox's axes."""
        m = _matrix(self.q)
        return -m[:, 2], m[:, 1], m[:, 0]

    def distance(self) -> float:
        """How far from the centre, as a fraction of the radius."""
        return float(np.linalg.norm(self.p))

    def band_depth(self, env: Envelope = ENVELOPE) -> float:
        """0 inside the free zone, 1 at the wall, smoothly between."""
        return _smooth((self.distance() - env.soft_start) / max(env.band(), 1e-9))

    # ---- placing it ----
    @classmethod
    def from_pose(cls, sphere: Sphere, position, q, env: Envelope = ENVELOPE,
                  endless: bool = False) -> Flight:
        """An aircraft at a world `position` turned `q` (a camera's pose), taken
        into `sphere`. One outside the sphere, or on the centre, is put just
        inside the free zone on the same side, its nose on the centre. With
        `endless` the sandbox is the tiled cube: the pose is kept as it is,
        its position brought into the cube by whole periods."""
        p = sphere.to_unit(position)
        if endless:
            f = cls(p, q, env.v_min + 0.4 * (env.v_max - env.v_min))
            f.wrap()
            return f
        r = float(np.linalg.norm(p))
        keep = 0.96 * env.soft_start
        if r > 1.0 or r < 1e-6:
            d = p / r if r > 1e-6 else np.array([0.0, 0.0, 1.0])
            p = d * keep
            q = look_at(p, np.zeros(3))
        return cls(p, q, env.v_min + 0.4 * (env.v_max - env.v_min))

    def pose(self, sphere: Sphere) -> tuple[np.ndarray, np.ndarray]:
        """Its world position and orientation (x, y, z, w)."""
        return sphere.to_world(self.p), self.q.copy()

    # ---- flying it ----
    def step(self, c: Controls, dt: float, env: Envelope = ENVELOPE, endless: bool = False) -> None:
        """Advance by `dt` seconds under `c`: turn, set the speed, fly along the
        nose, then hold the aircraft in the sphere. `endless`: the sandbox is
        the cube of half-width 1 instead, tiled without end: there is no
        turn-back and no wall, and a position that leaves the cube comes in
        at the opposite face, by exactly one period."""
        dt = float(dt)
        if not (dt > 0.0) or not math.isfinite(dt):
            return
        dt = min(dt, 0.1)                       # a stall of the frame loop is not a leap
        c = _steady(c)
        nose, _, right = self.axes()
        r = self.distance()
        depth = 0.0 if endless else _smooth((r - env.soft_start) / max(env.band(), 1e-9))

        # the pilot's turn, in the body's axes: x right (pitch), y up (yaw), z back (roll)
        sx = _clip1(c.pitch) * env.pitch_rate
        sy = -_clip1(c.yaw) * env.yaw_rate
        sz = -_clip1(c.roll) * env.roll_rate
        if c.level:
            centred = 1.0 - min(1.0, abs(_clip1(c.roll)) * 4.0)
            sz += -env.level_gain * float(np.dot(right, _UP)) * centred
        pilot = np.array([sx, sy, sz])

        # the turn-back: the pilot's yaw and pitch give way to a turn toward the centre
        want_in = -self.p / r if r > 1e-9 else -nose
        outward = max(0.0, float(np.dot(nose, -want_in)))
        weight = depth * (0.6 * depth + 0.4 * min(1.0, 4.0 * outward))
        if c.recall and not endless:
            weight = max(weight, _smooth((r - 0.5 * env.home_radius) / env.home_radius))
        w = pilot
        if weight > 0.0 and r > 1e-9:
            turn = _between(nose, want_in, right)       # sandbox axes
            m = _matrix(self.q)
            body = m.T @ turn
            body[2] = 0.0                         # the nose's own axis stays the pilot's
            size = float(np.linalg.norm(body))
            if size > 1e-9:
                body = body / size * min(size / max(dt, 1e-6), env.assist_rate)
            w = np.array([pilot[0], pilot[1], pilot[2]]) * (1.0 - weight)
            w[0] += weight * body[0]
            w[1] += weight * body[1]
            w[2] += pilot[2] * weight               # a roll is nobody's to take away
        self.q = _qnorm(_qmul(self.q, _qexp(w * dt)))

        # the speed: a lever, held down by the brake and by the wall
        top = env.v_max * (1.0 - (1.0 - env.wall_speed) * depth)
        want = env.v_min + (top - env.v_min) * min(max(c.throttle, 0.0), 1.0)
        want = env.v_min + (want - env.v_min) * (1.0 - min(max(c.brake, 0.0), 1.0))
        if c.recall and not endless:
            want = min(want, env.v_min + 0.4 * (env.v_max - env.v_min))
        tau = env.speed_tau if want >= self.speed else env.brake_tau
        self.speed += (want - self.speed) * (1.0 - math.exp(-dt / max(tau, 1e-3)))
        self.speed = min(max(self.speed, env.v_min), top)

        nose, _, _ = self.axes()
        self.p = self.p + nose * (self.speed * dt)
        if endless:
            self.wrap()
        else:
            self._hold()

    def wrap(self) -> None:
        """The position in the cube of half-width 1: each axis brought in by
        whole periods of 2. The nose and the speed are not touched."""
        self.p = np.mod(self.p + 1.0, 2.0) - 1.0

    def _hold(self) -> None:
        """The wall: the aircraft on or inside the sphere, its nose not pointing
        out of it."""
        r = self.distance()
        if r <= 1.0:
            return
        out = self.p / r
        self.p = out
        nose, _, _ = self.axes()
        if float(np.dot(nose, out)) > 0.0:
            tangent = nose - out * float(np.dot(nose, out))
            n = float(np.linalg.norm(tangent))
            if n < 1e-9:
                _, up, _ = self.axes()
                tangent = up - out * float(np.dot(up, out))
                n = float(np.linalg.norm(tangent))
            tangent /= max(n, 1e-12)
            self.q = _qnorm(_qmul(_qexp(_between(nose, tangent)), self.q))


def _clip1(v: float) -> float:
    return min(max(float(v), -1.0), 1.0)


def _steady(c: Controls) -> Controls:
    """`c` with each control that is no finite number read at its rest: a
    centred stick, the lever at half, no brake."""
    def ok(v, rest: float) -> float:
        try:
            v = float(v)
        except (TypeError, ValueError):
            return rest
        return v if math.isfinite(v) else rest
    return Controls(ok(c.roll, 0.0), ok(c.pitch, 0.0), ok(c.yaw, 0.0), ok(c.throttle, 0.5),
                    ok(c.brake, 0.0), bool(c.level), bool(c.recall))
