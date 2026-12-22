"""People in a depth sensor's view: a 2D body-pose model's joints on a
picture aligned with the depth, lifted to 3D with that depth, filtered, and
kept by identity from frame to frame.

A pose model (`peopletrack.VisionPose`, or a test's fake) answers a picture
with one `Pose` a person: nineteen joints (`POSE_JOINTS`) at normalised
picture coordinates, x to the right and y **up from the bottom**, each with
a confidence (0 where it found none). Everything after that is here, in
plain numpy:

- **the lift** (`lift`): each joint's pixel is (x·W − ½, (1 − y)·H − ½) in
  the depth picture, its depth the median of the readings in a `window` ×
  `window` square round it (zeros are no reading and are skipped). A joint
  is dropped when its confidence is under `min_confidence`, its square holds
  no reading, its depth is outside the sensor's `near`…`far`, or it lies
  more than `depth_gate` metres in front of or behind the person's torso (a
  square that caught the wall behind a wrist). A person with fewer than
  `min_joints` joints left is not a person. A joint is placed as
  `kinect.deproject` places a pixel: x = (u − W/2)·z/f (negated when the
  cloud is mirrored), y = (H/2 − v)·z/f, and the cloud's z = `centre` − z.
  The crop reaches the people through the depth: what a crop quad hides
  reads as no reading.
- **identity** (`Tracks`): the model gives no ids and its order changes
  from frame to frame. Each person found is matched to the nearest track
  by the 3D centroid of its joints, greedily, nearest pair first, never
  across more than `gate` metres; one left over starts a new track (a new
  id, counting up); a track not matched coasts for `coast_s` and is then
  dropped. At most `max_people` are kept, the surest first.
- **the cut** (`cut_picture`): before the model looks, the picture is kept
  only where the depth under it, and every reading in a `kernel` × `kernel`
  square round it, is within `near`…the cut's far (0, no reading, is
  outside); the rest is set to a fill. The infrared and the depth are one
  camera's, pixel for pixel, so a busy background past the far, and
  whatever a crop quad hides, is never shown to the model. `lift` still
  reads the whole depth.
- **the joint filter**: each track's joints are smoothed by a one-euro
  filter (`min_cutoff` Hz at rest, opening with speed by `beta`), so a
  still person is steady and a moving one is not late. A joint the model
  missed this frame holds where it was last seen, its confidence 0.

What is published is a `Person` a track, in the body fit's fifteen joints
(`bodyspec.JOINTS`, the person's own left and right) and the cloud's frame:
anything that reads a fitted `skeleton.Body` by `joint(name)`,
`confidence`, `joints`, `joint_confidence` and `state` reads a person
the same way.

A leaf: numpy and `bodyspec`, no state at module level."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Protocol

import numpy as np

from .bodyspec import JOINTS, NJ, J

# the pose model's joints, in its order; "root" is the middle of the hips
POSE_JOINTS = ("nose", "l_eye", "r_eye", "l_ear", "r_ear", "neck",
               "l_shoulder", "r_shoulder", "l_elbow", "r_elbow", "l_wrist", "r_wrist",
               "root", "l_hip", "r_hip", "l_knee", "r_knee", "l_ankle", "r_ankle")
P = {name: i for i, name in enumerate(POSE_JOINTS)}
NP = len(POSE_JOINTS)

# each body joint from the pose model's: the first that was found
BODY_FROM: dict[str, tuple[str, ...]] = {
    "pelvis": ("root",), "neck": ("neck",), "head": ("nose", "l_ear", "r_ear", "l_eye", "r_eye"),
    **{n: (n,) for n in JOINTS if n not in ("pelvis", "neck", "head")},
}
_BODY_IDX = tuple(tuple(P[s] for s in BODY_FROM[n]) for n in JOINTS)
TORSO = tuple(P[n] for n in ("neck", "l_shoulder", "r_shoulder", "root", "l_hip", "r_hip"))


class Look(Protocol):
    """How the depth picture was made, as `skeleton.View` says it: the focal
    length in pixels, the picture's size, the cloud's `centre` and `mirror`."""

    @property
    def focal(self) -> float: ...
    @property
    def width(self) -> int: ...
    @property
    def height(self) -> int: ...
    @property
    def centre(self) -> float: ...
    @property
    def mirror(self) -> bool: ...


@dataclass(frozen=True)
class Pose:
    """One person as a pose model found them: `points` (19, 2) normalised
    picture coordinates (x right, y up from the bottom, `POSE_JOINTS` order)
    and `confidence` (19,), 0 for a joint not found."""

    points: np.ndarray
    confidence: np.ndarray


@dataclass
class Settings:
    """The cut's, the lift's and the tracks' settings (see the module)."""

    cut: bool = True             # the picture cut by the depth before the model sees it
    cut_far: float | None = None  # metres; None: the sensor's far
    kernel: int = 1              # pixels: the square every reading round a kept pixel must be in range over
    fill: str = "dark"           # what the cut leaves (`cut_fill`)
    window: int = 7              # pixels: the depth square round a joint, odd
    min_confidence: float = 0.3
    min_joints: int = 6          # joints over `min_confidence` with a depth
    depth_gate: float = 1.0      # metres from the torso's depth
    gate: float = 0.6            # metres a track's centroid may move between two frames
    coast_s: float = 0.5         # seconds a track not seen is kept
    max_people: int = 6
    smooth: bool = True
    min_cutoff: float = 1.5      # Hz, the filter's at rest
    beta: float = 0.6            # its cutoff's rise per m/s
    d_cutoff: float = 1.0        # Hz, its speed's own


@dataclass(frozen=True)
class Found:
    """One person lifted: `points` (19, 3) in the cloud's frame (NaN where
    dropped), `ok` (19,) which were kept, `confidence` (19,) the model's,
    `pixels` (19, 2) where each joint is in the picture (column, row)."""

    points: np.ndarray
    ok: np.ndarray
    confidence: np.ndarray
    pixels: np.ndarray

    @property
    def centroid(self) -> np.ndarray:
        """The mean of the torso's kept joints, else of every kept one."""
        torso = [i for i in TORSO if self.ok[i]]
        idx = torso if torso else np.flatnonzero(self.ok)
        return self.points[idx].mean(axis=0)

    @property
    def score(self) -> float:
        """How sure: the kept joints' summed confidence."""
        return float(self.confidence[self.ok].sum())


FILLS = ("dark", "black", "grey")


def in_range(depth: np.ndarray, near: float, far: float, kernel: int) -> np.ndarray:
    """H×W bool: where the reading (uint16 mm, 0 no reading) and every one in
    a `kernel` × `kernel` square round it (cut by the picture's edge) lie in
    `near`…`far` metres. The square is a separable erosion: rows, then
    columns."""
    # the limits as whole millimetres of the picture's own type: against a
    # float, numpy converts every pixel first, several times the cost
    lo = max(math.ceil(max(float(near), 0.0) * 1000.0), 1)       # 0 is no reading
    hi = math.floor(min(float(far) * 1000.0, 65535.0))
    if lo <= hi:
        m = (depth >= np.uint16(lo)) & (depth <= np.uint16(hi))
    else:
        m = np.zeros(depth.shape, bool)
    r = max(int(kernel), 1) // 2
    if r == 0:
        return m
    e = m.copy()
    for d in range(1, r + 1):
        e[d:] &= m[:-d]
        e[:-d] &= m[d:]
    out = e.copy()
    for d in range(1, r + 1):
        out[:, d:] &= e[:, :-d]
        out[:, :-d] &= e[:, d:]
    return out


def cut_picture(picture: np.ndarray, depth: np.ndarray, near: float, far: float,
                kernel: int = 1, fill: float = 0.0) -> np.ndarray:
    """A new picture: `picture` (H×W grey or H×W×C, aligned with `depth`)
    where `in_range` holds, `fill` everywhere else. `picture` is not
    changed."""
    keep = in_range(depth, near, far, kernel)
    if picture.ndim == 3:
        keep = keep[..., None]
    return np.where(keep, picture, np.asarray(fill).astype(picture.dtype))


def cut_fill(picture: np.ndarray, fill: str) -> float:
    """The value a cut leaves for `fill`: "dark" is half the picture's mean,
    "grey" its mean, "black" 0. A person far away is about as bright as the
    mean and is lost against it; against black, a limb's cut edge is lost."""
    return 0.0 if fill == "black" else float(picture.mean()) * (0.5 if fill == "dark" else 1.0)


def window_depths(depth: np.ndarray, cols: np.ndarray, rows: np.ndarray, window: int) -> np.ndarray:
    """The median reading (millimetres, float) in a `window` × `window` square
    round each pixel (`cols`, `rows`: whole numbers, any shape), zeros
    skipped, NaN where the square has none. A square past the picture's edge
    is cut by it."""
    h, w = depth.shape
    r = max(int(window), 1) // 2
    off = np.arange(-r, r + 1)
    rr = np.clip(rows[..., None, None] + off[:, None], 0, h - 1)
    cc = np.clip(cols[..., None, None] + off[None, :], 0, w - 1)
    sq = depth[rr, cc].reshape(*rows.shape, -1).astype(np.float32)
    sq[sq <= 0] = np.nan
    out = np.full(rows.shape, np.nan, np.float32)
    has = np.isfinite(sq).any(axis=-1)
    if has.any():
        out[has] = np.nanmedian(sq[has], axis=-1)
    return out


def lift(poses: list[Pose] | tuple[Pose, ...], depth: np.ndarray, look: Look, near: float,
         far: float, s: Settings | None = None) -> list[Found]:
    """Each pose with its joints placed in the cloud's frame by the depth
    picture `depth` (H×W uint16 millimetres, 0 no reading, aligned with the
    picture the poses were found on), filtered as the module says. A pose
    that keeps fewer than `min_joints` is left out."""
    s = s or Settings()
    h, w = depth.shape
    out: list[Found] = []
    if not poses:
        return out
    pts = np.stack([np.asarray(p.points, np.float64).reshape(NP, 2) for p in poses])
    conf = np.stack([np.asarray(p.confidence, np.float64).reshape(NP) for p in poses])
    u = pts[..., 0] * w - 0.5
    v = (1.0 - pts[..., 1]) * h - 0.5
    finite = np.isfinite(u) & np.isfinite(v)
    cols = np.clip(np.rint(np.where(finite, u, 0.0)), 0, w - 1).astype(np.int64)
    rows = np.clip(np.rint(np.where(finite, v, 0.0)), 0, h - 1).astype(np.int64)
    z = window_depths(depth, cols, rows, s.window).astype(np.float64) * 0.001   # DEBT: people-depth-from-a-window
    inside = finite & (u > -0.5) & (u < w - 0.5) & (v > -0.5) & (v < h - 0.5)
    ok = inside & (conf >= s.min_confidence) & np.isfinite(z) & (z >= near) & (z <= far)
    focal = float(look.focal)
    for k in range(len(poses)):
        keep = ok[k].copy()
        torso = [i for i in TORSO if keep[i]]
        ref = z[k, torso] if torso else z[k, keep]
        if ref.size:
            keep &= np.abs(np.nan_to_num(z[k], nan=1e9) - float(np.median(ref))) <= s.depth_gate
        if int(keep.sum()) < s.min_joints:
            continue
        zk = np.where(keep, z[k], np.nan)
        x = (u[k] - w / 2) * zk / focal
        p3 = np.empty((NP, 3), np.float64)
        p3[:, 0] = -x if look.mirror else x
        p3[:, 1] = (h / 2 - v[k]) * zk / focal
        p3[:, 2] = float(look.centre) - zk
        px = np.where(keep[:, None], np.stack([u[k], v[k]], -1), np.nan)
        out.append(Found(p3, keep, np.where(keep, conf[k], 0.0), px))
    return out


def body_joints(f: Found) -> tuple[np.ndarray, np.ndarray]:
    """A lifted person in the body fit's fifteen joints: (15, 3) positions
    (NaN where none) and (15,) confidences (0 where none), each from the
    first of its pose joints that was kept (`BODY_FROM`)."""
    pos = np.full((NJ, 3), np.nan)
    conf = np.zeros(NJ)
    for j, srcs in enumerate(_BODY_IDX):
        for i in srcs:
            if f.ok[i]:
                pos[j], conf[j] = f.points[i], f.confidence[i]
                break
    return pos, conf


@dataclass(frozen=True)
class Person:
    """One person as published (see the module): `id` (a track's, counting
    up from 1, never reused), `joints` (15, 3) float32 read-only in the
    cloud's frame (`bodyspec.JOINTS` order; NaN for a joint never seen),
    `joint_confidence` (15,) (0 for one not seen this frame), `confidence`
    0–1 (the joints' mean, fading while it coasts), `state` ("tracking", or
    "coasting" while unseen), `frame` and `t` (the picture's), `seen` (frames
    found), `pixels` (19, 2) float32 where the model's joints are in the
    picture (NaN where dropped or unseen) and `mirror` (the cloud's)."""

    id: int
    joints: np.ndarray
    joint_confidence: np.ndarray
    confidence: float
    state: str
    frame: int
    t: float
    seen: int
    pixels: np.ndarray
    mirror: bool

    def joint(self, name: str) -> np.ndarray:
        return self.joints[J[name]]


def first(people) -> Person | None:
    """The person in view now found in the most frames (a false person the
    model finds now and then keeps losing its number and never gathers
    them), the lower id on a tie; else the same among those coasting; else
    None."""
    ps = sorted(people, key=lambda p: (p.state != "tracking", -int(p.seen), p.id))
    return ps[0] if ps else None


def _alpha(cutoff: float, dt: float) -> float:
    tau = 1.0 / (2.0 * math.pi * max(cutoff, 1e-6))
    return 1.0 / (1.0 + tau / dt)


@dataclass
class _Track:
    id: int
    joints: np.ndarray                  # (15, 3) filtered, NaN never seen
    speed: np.ndarray                   # (15, 3) the filter's speed
    centroid: np.ndarray
    seen_t: float
    seen: int = 1
    confidence: np.ndarray = field(default_factory=lambda: np.zeros(NJ))
    pixels: np.ndarray = field(default_factory=lambda: np.full((NP, 2), np.nan))


class Tracks:
    """People kept by identity across frames (see the module). `step` takes
    one frame's lifted people and returns everyone kept, by id."""

    def __init__(self, s: Settings | None = None):
        self.s = s or Settings()
        self._tracks: list[_Track] = []
        self._next = 1

    def reset(self) -> None:
        """Forget everyone: the next frame's people get new ids."""
        self._tracks = []
        self._next = 1

    def _filter(self, tr: _Track, pos: np.ndarray, seen: np.ndarray, dt: float) -> None:
        """The one-euro filter's step for the joints seen; the rest hold."""
        s = self.s
        new = seen & ~np.isfinite(tr.joints).all(axis=1)
        tr.joints[new] = pos[new]
        tr.speed[new] = 0.0
        upd = seen & ~new
        if not upd.any():
            return
        if not s.smooth or dt <= 0:
            tr.speed[upd] = 0.0
            tr.joints[upd] = pos[upd]
            return
        raw = (pos[upd] - tr.joints[upd]) / dt
        a_d = _alpha(s.d_cutoff, dt)
        tr.speed[upd] = tr.speed[upd] + a_d * (raw - tr.speed[upd])
        cutoff = s.min_cutoff + s.beta * np.linalg.norm(tr.speed[upd], axis=1)
        tau = 1.0 / (2.0 * np.pi * np.maximum(cutoff, 1e-6))
        a = (1.0 / (1.0 + tau / dt))[:, None]
        tr.joints[upd] = tr.joints[upd] + a * (pos[upd] - tr.joints[upd])

    def step(self, found: list[Found], t: float, frame: int, mirror: bool = True
             ) -> tuple[Person, ...]:
        """This frame's people (`lift`'s) matched to the tracks, and every
        person kept now, lowest id first."""
        s = self.s
        cap = max(int(s.max_people), 0)
        found = sorted(found, key=lambda f: -f.score)[:cap]
        cents = np.array([f.centroid for f in found]).reshape(-1, 3)
        tracks = self._tracks
        pairs: list[tuple[int, int]] = []
        if tracks and len(found):     # DEBT: people-identity-by-nearest-centroid
            prev = np.array([tr.centroid for tr in tracks])
            d = np.linalg.norm(prev[:, None] - cents[None], axis=-1)
            used_t: set[int] = set()
            used_f: set[int] = set()
            for flat in np.argsort(d, axis=None, kind="stable"):
                i, k = divmod(int(flat), d.shape[1])
                if i in used_t or k in used_f or d[i, k] > s.gate:
                    continue
                pairs.append((i, k))
                used_t.add(i)
                used_f.add(k)
        matched_f = {k for _, k in pairs}
        for i, k in pairs:
            tr, f = tracks[i], found[k]
            pos, conf = body_joints(f)
            self._filter(tr, pos, np.isfinite(pos).all(axis=1), t - tr.seen_t)
            tr.centroid, tr.seen_t, tr.confidence, tr.pixels = cents[k], t, conf, f.pixels
            tr.seen += 1
        kept = [tr for tr in tracks if t - tr.seen_t <= s.coast_s]
        for k, f in enumerate(found):
            if k in matched_f or len(kept) >= cap:
                continue
            pos, conf = body_joints(f)
            kept.append(_Track(self._next, pos, np.zeros((NJ, 3)), cents[k], t,
                               confidence=conf, pixels=f.pixels))
            self._next += 1
        self._tracks = sorted(kept, key=lambda tr: tr.id)
        return tuple(self._person(tr, t, frame, mirror) for tr in self._tracks)

    def _person(self, tr: _Track, t: float, frame: int, mirror: bool) -> Person:
        s = self.s
        now = tr.seen_t == t
        joints = tr.joints.astype(np.float32)
        jc = (tr.confidence if now else np.zeros(NJ)).astype(np.float32)
        pixels = (tr.pixels if now else np.full((NP, 2), np.nan)).astype(np.float32)
        conf = float(tr.confidence.mean())
        if not now:
            conf *= max(0.0, 1.0 - (t - tr.seen_t) / s.coast_s) if s.coast_s > 0 else 0.0
        for a in (joints, jc, pixels):
            a.flags.writeable = False
        return Person(tr.id, joints, jc, min(max(conf, 0.0), 1.0),
                      "tracking" if now else "coasting", int(frame), float(t), tr.seen,
                      pixels, bool(mirror))
