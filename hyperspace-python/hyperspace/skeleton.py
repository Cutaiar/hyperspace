"""One person's skeleton fitted to a point cloud: a stick figure of tubes,
puppeteered.

The skeleton is fifteen joints (`JOINTS`) and the tubes between them
(`TUBES`: capsules, a segment and a radius). It keeps its own state from
frame to frame — the pose, a damped velocity and its measurements — so each
cloud that comes in is a suggestion to it, not the answer:

1. **Predict.** The last pose advanced by the damped velocity.
2. **Reduce.** The cloud's floor dropped (`floor_height`), its largest
   connected blob kept (`largest_blob`), and that blob averaged into voxel
   centroids with counts (`reduce`): a few hundred points a body.
3. **Settle.** A fixed budget of damped Gauss–Newton steps from the
   prediction (`settle`) over the sum of the active terms. A fixed budget is
   a fixed cost: a frame is never late, only less settled.
4. **Update.** The velocity from how far the pose moved; the pose published
   as a `Body`.

**The pose is the joint positions.** The state is the fifteen joints'
positions in the cloud's frame (45 numbers), not angles: every term's
Jacobian is then a few unit vectors, and the bones keep their lengths by a
term of their own (`Links`), stiff enough that they hold. The torso is a
braced frame (neck, shoulders, pelvis, hips), so it moves as one piece.

**The terms** (`TERMS`, `Term`) share one interface: given the pose and the
frame's suggestions (`Suggestions`) each returns its weighted residuals and
their Jacobian; the settle sums them. Each has a weight in `Fit.weights`;
weight 0 is off. `Body.shares` says each one's part of the total cost after
the settle — which suggestion is winning.

**Frames.** Everything is in the cloud's frame (`kinect.deproject`): metres,
x right, y up, z towards the sensor, the origin `View.centre` in front of
it, x flipped when `View.mirror`. The joints' left and right are the
person's own: a person facing the sensor has their left hand at +x unmirrored
and at −x mirrored, and `Body.mirror` says which the cloud was.

**What it cannot tell.** With the back turned the cloud cannot say left from
right; the prediction carries identity through a turn, and a re-seed may
swap them. Crossed arms and fast swings lose the fit; a lost fit relaxes,
fades and re-seeds itself upright on the blob (`Skeleton.step`).

**Compiled where it can be.** `foreground`, `voxels`, `_near_tubes`,
`search_limbs`, `settle`, `_confidence` and `_weak_limbs` ask `bodynative` where it is
built. The Python beside each ask says the same rule, is what the tests hold
the library to and is what runs without it, so a rule is changed in both.

No state at module level: `Skeleton` is one person's tracker, `figure` and
`figure_depth` make synthetic people with exact joints."""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field, replace

import numpy as np

from . import bodynative
from .bodyspec import HEIGHT_DEFAULT, HEIGHT_MAX, HEIGHT_MIN, JOINTS, NJ, TUBES, J
from .bodyspec import TERMS as TERM_WORDS

# ---------------------------------------------------------------- the figure

# The rest pose in the body's frame (x the person's left, y up, z forward),
# in heights: feet on the ground at y = 0, the head's top near y = 1. Joint
# heights after Drillis & Contini's segment proportions; the arms hang
# slightly out (an A pose), so they rest clear of the torso.
REST = np.array([
    (0.0, 0.545, 0.0),       # pelvis
    (0.0, 0.870, 0.0),       # neck
    (0.0, 0.935, 0.005),     # head (its centre)
    (0.100, 0.818, 0.0),     # l_shoulder
    (0.165, 0.640, 0.0),     # l_elbow
    (0.225, 0.510, 0.010),   # l_wrist
    (-0.100, 0.818, 0.0),    # r_shoulder
    (-0.165, 0.640, 0.0),    # r_elbow
    (-0.225, 0.510, 0.010),  # r_wrist
    (0.055, 0.530, 0.0),     # l_hip
    (0.055, 0.285, 0.005),   # l_knee
    (0.055, 0.040, 0.0),     # l_ankle
    (-0.055, 0.530, 0.0),    # r_hip
    (-0.055, 0.285, 0.005),  # r_knee
    (-0.055, 0.040, 0.0),    # r_ankle
], np.float64)

TUBE_A = np.array([J[a] for _, a, _, _ in TUBES])
TUBE_B = np.array([J[b] for _, _, b, _ in TUBES])
TUBE_R = np.array([r for *_, r in TUBES], np.float64)
NT = len(TUBES)
_T = {name: i for i, (name, *_) in enumerate(TUBES)}

# Fixed distances, besides the tubes' own: the braces that make the torso
# one piece and hold the head over the shoulders. (joint, joint, stiffness)
BRACES = (
    ("neck", "l_shoulder", 1.0), ("neck", "r_shoulder", 1.0),
    ("pelvis", "l_hip", 1.0), ("pelvis", "r_hip", 1.0),
    ("l_shoulder", "r_hip", 1.0), ("r_shoulder", "l_hip", 1.0),
    ("pelvis", "l_shoulder", 1.0), ("pelvis", "r_shoulder", 1.0),
    ("neck", "l_hip", 1.0), ("neck", "r_hip", 1.0),
    ("head", "l_shoulder", 0.3), ("head", "r_shoulder", 0.3),
)
LINK_A = np.array([*TUBE_A, *(J[a] for a, _, _ in BRACES)])
LINK_B = np.array([*TUBE_B, *(J[b] for _, b, _ in BRACES)])
LINK_K = np.array([1.0] * NT + [k for *_, k in BRACES], np.float64)
LINK_LEN = np.linalg.norm(REST[LINK_A] - REST[LINK_B], axis=1)   # in heights

# Tube pairs that may not pass through each other: limbs against the torso
# and the head, and the limbs against each other where they can meet.
_ARMS = ("l_upper_arm", "l_forearm", "r_upper_arm", "r_forearm")
_TORSO = ("spine", "l_flank", "r_flank", "hips", "head")
COLLIDE = np.array(
    [(_T[a], _T[b]) for a in ("l_forearm", "r_forearm") for b in _TORSO]
    + [(_T[a], _T[b]) for a in ("l_upper_arm",) for b in ("spine", "r_flank", "head")]
    + [(_T[a], _T[b]) for a in ("r_upper_arm",) for b in ("spine", "l_flank", "head")]
    + [(_T["l_forearm"], _T["r_forearm"]), (_T["l_forearm"], _T["r_upper_arm"]),
       (_T["r_forearm"], _T["l_upper_arm"]),
       (_T["l_thigh"], _T["r_thigh"]), (_T["l_shin"], _T["r_shin"]),
       (_T["l_shin"], _T["r_thigh"]), (_T["r_shin"], _T["l_thigh"])]
    + [(_T[a], _T[b]) for a in ("l_forearm", "r_forearm") for b in
       ("l_thigh", "r_thigh")])

# Peak speeds a person reaches, m/s, by joint (hands swing fastest)
SPEED = np.array([3.0, 3.0, 3.5, 4.0, 7.0, 10.0, 4.0, 7.0, 10.0,
                  3.0, 5.0, 7.0, 3.0, 5.0, 7.0], np.float64)



def rest_pose(height: float, at=(0.0, 0.0, 0.0), yaw: float = 0.0,
              mirror: bool = False) -> np.ndarray:
    """The rest pose as (15, 3) joints in the cloud's frame: a person
    `height` metres tall standing with their feet's midpoint at `at` (on
    the ground: `at`'s y is the soles'), facing +z turned by `yaw` radians
    about +y; `mirror` puts their left at −x, as a mirrored cloud has it."""
    return place(REST * height, at, yaw, mirror)


def place(body: np.ndarray, at=(0.0, 0.0, 0.0), yaw: float = 0.0,
          mirror: bool = False) -> np.ndarray:
    """Points in the body's frame (x left, y up, z forward, metres) into the
    cloud's: turned by `yaw` about +y, x flipped when `mirror`, moved to `at`."""
    c, s = math.cos(yaw), math.sin(yaw)
    rot = np.array([[c, 0.0, s], [0.0, 1.0, 0.0], [-s, 0.0, c]])
    out = np.asarray(body, np.float64) @ rot.T
    if mirror:
        out[:, 0] = -out[:, 0]
    return out + np.asarray(at, np.float64)


def _swing(p: np.ndarray, root: int, chain: tuple[int, ...], axis, deg: float) -> None:
    """Turn the joints `chain` about joint `root` by `deg` degrees round `axis`
    (the body's frame), in place."""
    a = np.asarray(axis, np.float64)
    a = a / np.linalg.norm(a)
    t = math.radians(deg)
    k = np.array([[0, -a[2], a[1]], [a[2], 0, -a[0]], [-a[1], a[0], 0]])
    rot = np.eye(3) + math.sin(t) * k + (1 - math.cos(t)) * (k @ k)
    o = p[root].copy()
    for j in chain:
        p[j] = o + rot @ (p[j] - o)


def figure(height: float = HEIGHT_DEFAULT, at=(0.0, 0.0, 0.0), yaw: float = 0.0,
           mirror: bool = False, *, raise_l: float = 0.0, raise_r: float = 0.0,
           reach_l: float = 0.0, reach_r: float = 0.0, bend_l: float = 0.0,
           bend_r: float = 0.0, step_l: float = 0.0, step_r: float = 0.0,
           knee_l: float = 0.0, knee_r: float = 0.0, lean: float = 0.0) -> np.ndarray:
    """A posed person as (15, 3) joints in the cloud's frame — the truth a
    synthetic depth picture (`figure_depth`) is drawn from. Angles in
    degrees from the rest pose, whose arms hang 20° out: `raise_*` lifts an
    arm out to the side (70 level, 150 overhead), `reach_*` lifts it forward, `bend_*` bends its elbow forward, `step_*`
    swings a leg forward, `knee_*` bends its knee back, `lean` tips the whole
    body forward about the feet."""
    p = REST * height
    sh, el, wr = J["l_shoulder"], J["l_elbow"], J["l_wrist"]
    for side, rs, rf, b in ((1.0, raise_l, reach_l, bend_l), (-1.0, raise_r, reach_r, bend_r)):
        s, e, w = (sh, el, wr) if side > 0 else (J["r_shoulder"], J["r_elbow"], J["r_wrist"])
        _swing(p, e, (w,), (1, 0, 0), -b)
        _swing(p, s, (e, w), (0, 0, side), rs)
        _swing(p, s, (e, w), (1, 0, 0), -rf)
    for side, st, kn in ((1.0, step_l, knee_l), (-1.0, step_r, knee_r)):
        h, k, a = ((J["l_hip"], J["l_knee"], J["l_ankle"]) if side > 0
                   else (J["r_hip"], J["r_knee"], J["r_ankle"]))
        _swing(p, k, (a,), (1, 0, 0), kn)
        _swing(p, h, (k, a), (1, 0, 0), -st)
    if lean:
        _swing(p, J["l_ankle"], tuple(range(NJ)), (1, 0, 0), -lean)
    return place(p, at, yaw, mirror)


# ---------------------------------------------------------------- the view

@dataclass(frozen=True)
class View:
    """How a cloud was made from its depth picture (`kinect.deproject`): the
    focal length in pixels, the picture's size, the cloud's origin `centre`
    metres in front of the sensor, `mirror`, and the step it was taken at."""

    focal: float = 575.0
    width: int = 640
    height: int = 480
    centre: float = 2.0
    mirror: bool = True
    step: int = 2

    def sensor(self, p: np.ndarray) -> np.ndarray:
        """Cloud-frame points as the sensor's (x right, y up, z its depth)."""
        q = np.array(p, np.float64, copy=True)
        if self.mirror:
            q[..., 0] = -q[..., 0]
        q[..., 2] = self.centre - q[..., 2]
        return q

    def pixels(self, p: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Cloud-frame points' pixel columns, rows (floats) and depths in
        metres; a point at or behind the sensor has depth ≤ 0."""
        q = self.sensor(p)
        z = q[..., 2]
        k = self.focal / np.where(z > 1e-6, z, 1e-6)
        return q[..., 0] * k + self.width / 2, self.height / 2 - q[..., 1] * k, z

    def seen(self, p: np.ndarray) -> np.ndarray:
        """Whether each cloud-frame point lies inside the picture, in front
        of the sensor: a tube outside it is unseen, not in empty air."""
        u, w, z = self.pixels(p)
        return (z > 0.1) & (u >= 0) & (u < self.width) & (w >= 0) & (w < self.height)


# ---------------------------------------------------------------- synthetic depth

def figure_depth(joints: np.ndarray, view: View | None = None, *, floor: float | None = 0.0,
                 wall: float | None = None, radius_scale: float = 1.0,
                 height: float | None = None) -> np.ndarray:
    """A depth picture of the figure `joints` (cloud frame) as the sensor
    would see it: (view.height, view.width) uint16 millimetres, 0 where
    nothing is read. Each tube is drawn as a run of spheres along its axis
    (exact at its ends, within a few millimetres along it). `floor` is the
    ground's height in the cloud's frame (None: no floor), `wall` a wall's
    depth from the sensor in metres (None: none). `height` sizes the tubes
    (default: the figure's own, from its bones' lengths)."""
    view = view or View()
    w, h = view.width, view.height
    joints = np.asarray(joints, np.float64)
    if height is None:
        height = float(np.linalg.norm(joints[TUBE_B] - joints[TUBE_A], axis=1).sum()
                       / LINK_LEN[:NT].sum())
    cols = np.arange(w, dtype=np.float64)
    rows = np.arange(h, dtype=np.float64)
    dx = (cols - w / 2) / view.focal           # the ray's x and y per metre of depth
    dy = (h / 2 - rows) / view.focal
    depth = np.full((h, w), np.inf)
    if wall is not None:
        depth[:] = wall
    if floor is not None:
        # the ground plane y = floor (cloud frame), the sensor's y = the cloud's
        ray_y = np.broadcast_to(dy[:, None], (h, w))
        with np.errstate(divide="ignore"):
            t = floor / ray_y
        t = np.where((ray_y < 0) & (t > 0), t, np.inf)
        depth = np.minimum(depth, t)
    q = view.sensor(joints)
    for i in range(NT):
        a, b = q[TUBE_A[i]], q[TUBE_B[i]]
        r = TUBE_R[i] * height * radius_scale
        n = max(2, math.ceil(np.linalg.norm(b - a) / (r * 0.25)) + 1)
        for c in a + np.linspace(0.0, 1.0, n)[:, None] * (b - a):
            if c[2] <= r:
                continue
            # the sphere's box in pixels, then a ray–sphere hit in it
            u0 = int(max(0, math.floor((c[0] - r) / (c[2] + r) * view.focal + w / 2 - 2)))
            u1 = int(min(w, math.ceil((c[0] + r) / (c[2] - r) * view.focal + w / 2 + 2)))
            v0 = int(max(0, math.floor(h / 2 - (c[1] + r) / (c[2] - r) * view.focal - 2)))
            v1 = int(min(h, math.ceil(h / 2 - (c[1] - r) / (c[2] + r) * view.focal + 2)))
            if u0 >= u1 or v0 >= v1:
                continue
            rx = dx[None, u0:u1]
            ry = dy[v0:v1, None]
            aa = rx * rx + ry * ry + 1.0
            bb = -2.0 * (rx * c[0] + ry * c[1] + c[2])
            cc = c @ c - r * r
            disc = bb * bb - 4.0 * aa * cc
            hit = disc >= 0
            t = np.where(hit, (-bb - np.sqrt(np.where(hit, disc, 0.0))) / (2.0 * aa), np.inf)
            depth[v0:v1, u0:u1] = np.minimum(depth[v0:v1, u0:u1], t)
    out = np.where(np.isfinite(depth), np.round(depth * 1000.0), 0.0)
    return np.clip(out, 0, 65535).astype(np.uint16)


# ---------------------------------------------------------------- isolate and reduce

CELL = 0.045             # metres: the voxel the cloud is averaged into
FLOOR_BAND = 0.02        # metres: the floor's search bins
FLOOR_LOW = 0.45         # metres: the floor is looked for this far above the lowest point
FLOOR_CELLS = 25         # 10 cm cells a band must cover to be ground, not feet
FLOOR_CLEAR = 0.05       # metres above the floor's surface that are dropped with it
FLOOR_FIT = 0.03         # metres from the fitted floor plane a point is the floor's, refitting it
FLOOR_UNDER = 0.01       # a band with more than this share of the cloud below it is no floor


def up_from_accel(accel, mirror: bool) -> np.ndarray | None:
    """Up in the cloud's frame from the accelerometer's reading (m/s², the
    sensor's axes, `Telemetry.accel`), or None when there is none or it is
    more than 40° from the cloud's +y (the sensor tilts ±31° at most): the
    sign is taken so up is towards +y. The reading's x and z both run
    against the unmirrored cloud's (checked against the floor's plane on a
    model 1414 tilted to ±20°: x by the base's roll, z by the tilt), and its
    x flips again with the mirror."""
    if accel is None:
        return None
    a = np.asarray(accel, np.float64).reshape(3)
    n = float(np.linalg.norm(a))
    if not math.isfinite(n) or n < 1.0:
        return None
    u = a / n
    u = np.array([u[0] if mirror else -u[0], u[1], -u[2]])
    if u[1] < 0:
        u = -u
    return u if u[1] >= math.cos(math.radians(40.0)) else None


def floor_height(points: np.ndarray, up: np.ndarray) -> float | None:
    """The floor's surface height along `up`, or None when
    the lowest part of the cloud is not a floor: the densest
    `FLOOR_BAND` band within `FLOOR_LOW` of the lowest point, if it covers
    at least `FLOOR_CELLS` cells of 10 cm across — a pair of feet covers a
    handful — and has almost nothing under it (`FLOOR_UNDER`): a seat or a
    table with legs below it is not the floor."""
    if len(points) < 50:
        return None
    hgt = points @ up
    lo = float(hgt.min())
    near = hgt < lo + FLOOR_LOW
    bins = np.floor((hgt[near] - lo) / FLOOR_BAND).astype(np.int64)
    counts = np.bincount(bins)
    k = int(np.argmax(counts))
    band = near.copy()
    band[near] = (bins >= k - 1) & (bins <= k + 1)
    side = np.cross(up, (1.0, 0.0, 0.0) if abs(up[0]) < 0.9 else (0.0, 0.0, 1.0))
    side /= np.linalg.norm(side)
    fwd = np.cross(up, side)
    flat = np.floor(np.c_[points[band] @ side, points[band] @ fwd] / 0.1).astype(np.int64)
    cells = len(np.unique(flat[:, 0] * 100_003 + flat[:, 1]))
    if cells < FLOOR_CELLS:
        return None
    surface = lo + (k + 0.5) * FLOOR_BAND
    if np.count_nonzero(hgt < surface - 2 * FLOOR_BAND - FLOOR_CLEAR) > FLOOR_UNDER * len(hgt):
        return None
    return surface


def floor_plane(points: np.ndarray, up: np.ndarray, height: float) -> tuple[np.ndarray, np.ndarray]:
    """The floor as a plane fitted to its own points: seeded by the band
    `height` along `up` (`floor_height`), then refitted to every point within
    `FLOOR_FIT` of it, so a few degrees between the accelerometer's up and
    the floor's normal do not leave the far floor standing. Its unit normal
    (towards `up`) and a point on it; `up` and the band's height when the fit
    leans more than 10° from it."""
    seed = up * height
    n, c = up, seed
    sel = np.abs(points @ up - height) < 2 * FLOOR_BAND
    for _ in range(3):
        q = points[sel]
        if len(q) < 50:
            return up, seed
        c = q.mean(axis=0)
        n = np.linalg.svd(q - c, full_matrices=False)[2][-1]
        n = n if n @ up > 0 else -n
        if n @ up < math.cos(math.radians(10.0)):
            return up, seed
        sel = np.abs((points - c) @ n) < FLOOR_FIT
    return n, c


def _keys(cells: np.ndarray) -> np.ndarray:
    c = cells + (1 << 20)
    return (c[:, 0] << 42) | (c[:, 1] << 21) | c[:, 2]


_NEIGHBOURS = np.array([(i, j, k) for i in (-1, 0, 1) for j in (-1, 0, 1) for k in (-1, 0, 1)
                        if (i, j, k) != (0, 0, 0)], np.int64)


def largest_blob(cells: np.ndarray, counts: np.ndarray) -> np.ndarray:
    """Of the occupied voxels `cells` (k, 3 int, unique), those of the
    largest 26-connected component by point count, as a boolean (k,)."""
    k = len(cells)
    if k == 0:
        return np.zeros(0, bool)
    keys = _keys(cells)
    order = np.argsort(keys)
    sk = keys[order]
    nb = np.full((k, len(_NEIGHBOURS)), -1, np.int64)
    for i, off in enumerate(_NEIGHBOURS):
        q = _keys(cells + off)
        pos = np.searchsorted(sk, q)
        pos = np.minimum(pos, k - 1)
        found = sk[pos] == q
        nb[found, i] = order[pos[found]]
    lab = np.arange(k)
    for _ in range(4 * k):
        nl = np.where(nb >= 0, lab[np.maximum(nb, 0)], k)
        new = np.minimum(lab, nl.min(axis=1))
        new = new[new]                       # pointer jumping: a label's own label
        new = new[new]
        if np.array_equal(new, lab):
            break
        lab = new
    sums = np.bincount(lab, weights=counts, minlength=k)
    return lab == int(np.argmax(sums))


JUMP = 0.03              # metres: neighbouring pixels further apart than this…
RAMP = 0.10              # metres three steps may cover, plus this times depth squared, on one surface
RAMP_Z2 = 0.01
FRINGE = 2               # pixels the kept part grows back over its silhouette
JUMP_Z2 = 0.015          # …plus this times their depth squared (the sensor's own step) are two surfaces
FRONT = 0.5              # a part nearer than its neighbours along this share of its outline stands in front
AREA_MIN = 0.08          # m²: a part smaller than this (a speck, a hand alone) is not the person
EDGE_BAND = 0.03         # the share of the picture's width that counts as its edge
ROOM_RIM = 0.4           # a part along more than this share of the picture's border is the room
CUT_ROWS = 3             # a blob within this many cloud rows of the picture's edge runs off it


def _components(valid: np.ndarray, d: np.ndarray):
    """The depth grid `d` (h, w metres) split into parts at depth jumps:
    an edge is cut where its step is more than `JUMP` (+ `JUMP_Z2`·z²), or
    where the three steps across it cover more than `RAMP` (+ `RAMP_Z2`·z²) —
    the sensor's flying pixels, interpolated across a silhouette, make a
    ramp of small steps from a person to the wall behind. Each pixel's part
    label (h·w,), smallest pixel index of its part, and the grid's
    4-neighbour edges (i, j) between valid pixels with whether each is
    cut, and whether by its own step alone."""
    h, w = d.shape
    idx = np.arange(h * w).reshape(h, w)
    dv = d.ravel()
    vv = valid.ravel()
    ei = np.concatenate([idx[:, :-1].ravel(), idx[:-1, :].ravel()])
    ej = np.concatenate([idx[:, 1:].ravel(), idx[1:, :].ravel()])
    # each edge's span over three steps: the pixel before it to the one after
    # (each end's own pixel where the outer one reads nothing)
    dd = np.where(valid, d, np.nan)
    ha, hb = dd[:, :-1], dd[:, 1:]
    hoa = np.concatenate([dd[:, :1], dd[:, :-2]], axis=1)
    hob = np.concatenate([dd[:, 2:], dd[:, -1:]], axis=1)
    va, vb = dd[:-1, :], dd[1:, :]
    voa = np.concatenate([dd[:1, :], dd[:-2, :]], axis=0)
    vob = np.concatenate([dd[2:, :], dd[-1:, :]], axis=0)
    oa = np.concatenate([np.where(np.isnan(hoa), ha, hoa).ravel(), np.where(np.isnan(voa), va, voa).ravel()])
    ob = np.concatenate([np.where(np.isnan(hob), hb, hob).ravel(), np.where(np.isnan(vob), vb, vob).ravel()])
    both = vv[ei] & vv[ej]
    ei, ej, oa, ob = ei[both], ej[both], oa[both], ob[both]
    z = np.minimum(dv[ei], dv[ej])
    step = np.abs(dv[ei] - dv[ej]) > JUMP + JUMP_Z2 * z * z
    cut = step | (np.abs(ob - oa) > RAMP + RAMP_Z2 * z * z)
    li, lj = ei[~cut], ej[~cut]
    parent = np.arange(h * w)
    while True:
        pi, pj = parent[li], parent[lj]
        diff = pi != pj
        if not diff.any():
            break
        np.minimum.at(parent, np.maximum(pi, pj)[diff], np.minimum(pi, pj)[diff])
        while True:                       # every pixel straight to its root
            pp = parent[parent]
            if np.array_equal(pp, parent):
                break
            parent = pp
    return parent, ei, ej, cut, step


def foreground(points: np.ndarray, depth: np.ndarray, view: View,
               drop: np.ndarray | None = None) -> np.ndarray:
    """Which of a cloud's points (N, 3) are the person, from the depth
    picture they were made of: the picture split into parts at depth jumps
    (`_components`), and of the parts at least `AREA_MIN` across that stand
    in front of their neighbours along most of their outline (`FRONT`), the
    nearest kept — a person in a room hides the wall and the furniture round
    them; the wall and the furniture are hidden by the person. A part
    touching both sides of the picture, or along more than `ROOM_RIM` of its
    border, is the room (or a piece of it a raised arm cut off), never the
    person. Smaller parts in front of the kept
    one and touching it (an arm reached towards the sensor) join it. With
    no part in front of its surroundings — an empty room, or a person
    touching the furniture beside them, one surface with it — no point is
    kept. Points flagged in `drop` (the floor) are no part's. A boolean
    (N,)."""
    pts = np.asarray(points, np.float64)
    if len(pts) == 0 or depth.size == 0:
        return np.zeros(len(pts), bool)
    dw = depth.shape[1]
    sx = dw / view.width
    k = max(1, round(view.step * sx))           # one grid pixel a cloud point
    d = depth[::k, ::k].astype(np.float64) * 0.001
    gh, gw = d.shape
    # the picture's edges as bands a few pixels deep: the sensor reads
    # nothing in a strip along its own right edge
    m = max(2, round(EDGE_BAND * gw))
    if bodynative.built():
        return bodynative.foreground(_rules(), _eye(view), d, sx, k, m, pts, drop)
    u, w, _ = view.pixels(pts)
    col = np.clip(np.round(u * sx / k).astype(np.int64), 0, gw - 1)
    row = np.clip(np.round(w * sx / k).astype(np.int64), 0, gh - 1)
    cell = row * gw + col
    valid = d > 0
    if drop is not None and drop.any():
        valid.ravel()[cell[drop]] = False
    lab, ei, ej, cut, step = _components(valid, d)
    vv = valid.ravel()
    dv = d.ravel()
    n = gh * gw
    area = np.bincount(lab[vv], weights=(dv[vv] * k / sx / view.focal) ** 2, minlength=n)   # m²
    far = np.bincount(lab[vv], weights=dv[vv], minlength=n) / np.maximum(np.bincount(lab[vv], minlength=n), 1)
    ci, cj = ei[cut], ej[cut]
    near_i = dv[ci] < dv[cj]
    # only borders with parts of some size count: a person is not hidden by
    # their own hand held out in front of them
    big_i, big_j = area[lab[ci]] >= AREA_MIN, area[lab[cj]] >= AREA_MIN
    front = (np.bincount(lab[ci][near_i & big_j], minlength=n)
             + np.bincount(lab[cj][~near_i & big_i], minlength=n)).astype(np.float64)
    behind = (np.bincount(lab[ci][~near_i & big_j], minlength=n)
              + np.bincount(lab[cj][near_i & big_i], minlength=n)).astype(np.float64)
    share = (front + 1.0) / (front + behind + 1.0)
    lr = np.where(valid, lab.reshape(gh, gw), -1)
    sides = (lr[:, :m], lr[:, -m:], lr[:m, :].T, lr[-m:, :].T)     # each (positions, depth)
    along = np.zeros(n)
    present = []
    for band in sides:
        pos = np.repeat(np.arange(band.shape[0]), band.shape[1])
        lb = band.ravel()
        good = lb >= 0
        pairs = np.unique(pos[good] * n + lb[good])
        along += np.bincount(pairs % n, minlength=n)
        present.append(np.unique(lb[good]))
    room = along > ROOM_RIM * 2 * (gh + gw)
    room[np.intersect1d(present[0], present[1])] = True
    ok = (area >= AREA_MIN) & (share >= FRONT) & ~room
    if not ok.any():
        return np.zeros(len(pts), bool)
    keep = np.zeros(n, bool)
    keep[int(np.argmin(np.where(ok, far, np.inf)))] = True
    for _ in range(3):
        li, lj = lab[ci], lab[cj]
        a_in, b_in = keep[li], keep[lj]
        # parts touching the kept ones across a cut, nearer than them there
        out_a = b_in & ~a_in & near_i
        out_b = a_in & ~b_in & ~near_i
        cand = np.bincount(li[out_a], minlength=n) + np.bincount(lj[out_b], minlength=n)
        away = (np.bincount(li[b_in & ~a_in & ~near_i], minlength=n)
                + np.bincount(lj[a_in & ~b_in & near_i], minlength=n))
        add = (cand > away) & (share >= FRONT) & ~keep & ~room & (area < area[keep].sum())
        if not add.any():
            break
        keep |= add
    # the kept part grown back over its own silhouette, which the ramp test
    # trims where a rounded limb turns away: `FRINGE` pixels, by steps alone
    kg = keep[lab] & vv
    soft = ~step
    for _ in range(FRINGE):
        a, b = kg[ei], kg[ej]
        kg[ei[soft & b & ~a]] = True
        kg[ej[soft & a & ~b]] = True
    mine = kg[cell]
    if drop is not None:
        mine &= ~drop
    return mine


@dataclass(frozen=True)
class Reduced:
    """A cloud reduced for the fit: the blob's voxel `centroids` (k, 3) and
    `counts` (k,), the blob's own `points`, the floor's surface height
    along `up` (None: no floor seen), `extent` (lowest and highest point
    of the blob along `up`), `cut`: the blob runs off the picture's
    bottom edge, so its lowest point is not its soles, and `cut_top`: off
    its top edge, so its highest point is not the top of its head."""

    centroids: np.ndarray
    counts: np.ndarray
    points: np.ndarray
    up: np.ndarray
    floor: float | None
    extent: tuple[float, float]
    cut: bool = False
    cut_top: bool = False


def voxels(points: np.ndarray, cell: float) -> tuple[np.ndarray, np.ndarray]:
    """The mean of the points (N, 3) in each occupied cube of `cell` metres,
    (k, 3), and how many there are, (k,): the cubes in order of x, then y,
    then z."""
    if bodynative.built():
        return bodynative.voxels(points, cell)
    uk, inv, cnt = np.unique(_keys(np.floor(points / cell).astype(np.int64)), return_inverse=True,
                             return_counts=True)
    sums = np.zeros((len(uk), 3))
    np.add.at(sums, inv, points)
    return sums / cnt[:, None], cnt.astype(np.float64)


def _nothing(red: Reduced) -> Reduced:
    z = np.zeros((0, 3))
    return Reduced(z, np.zeros(0), z, red.up, red.floor, (0.0, 0.0))


def _near_tubes(points: np.ndarray, pose: np.ndarray, sizes: np.ndarray, reach: float) -> np.ndarray:
    """Which points (N, 3) lie within `reach` of the surface of a pose's tubes."""
    if bodynative.built():
        return bodynative.near_tubes(_rules(), points, pose, sizes, reach)
    return _gaps(points, pose[TUBE_A], pose[TUBE_B], sizes).min(axis=1) < reach


def _near_body(red: Reduced, pose: np.ndarray, height: float, cell: float = CELL) -> Reduced:
    """`red` cut to its points within `BODY_REACH` of a pose's tubes'
    surfaces, averaged into voxels again."""
    pts = red.points
    pts = pts[_near_tubes(pts, pose, TUBE_R * height, BODY_REACH)]
    if len(pts) == 0:
        return _nothing(red)
    cents, cnt = voxels(pts, cell)
    hgt = pts @ red.up
    return Reduced(cents, cnt, pts, red.up, red.floor,
                   (float(hgt.min()), float(hgt.max())), red.cut, red.cut_top)


def reduce(points: np.ndarray, up=(0.0, 1.0, 0.0), cell: float = CELL,
           depth: np.ndarray | None = None, view: View | None = None) -> Reduced:
    """The fit's points from a cloud (N, 3, cloud frame): the floor dropped
    (`floor_height`), one actor kept and averaged into `cell`-metre voxels.
    With the depth picture the cloud was made of (and its `view`), the actor
    is the part of the picture standing in front of the rest
    (`foreground`); without, the largest connected blob of voxels
    (`largest_blob`)."""
    up = np.asarray(up, np.float64)
    up = up / np.linalg.norm(up)
    pts = np.asarray(points, np.float64).reshape(-1, 3)
    pts = pts[np.isfinite(pts).all(axis=1)]
    fl = floor_height(pts, up)
    if depth is not None and view is not None and len(pts):
        low = None
        if fl is not None:
            fn, fc = floor_plane(pts, up, fl)
            low = (pts - fc) @ fn <= FLOOR_CLEAR
        pts = pts[foreground(pts, depth, view, low)]
        if len(pts) == 0:
            z = np.zeros((0, 3))
            return Reduced(z, np.zeros(0), z, up, fl, (0.0, 0.0))
        cents, cnt = voxels(pts, cell)
        hgt = pts @ up
        rows = view.pixels(pts)[1]
        edge = CUT_ROWS * view.step
        cut = fl is None and float(rows.max()) >= view.height - edge
        return Reduced(cents, cnt, pts, up, fl,
                       (float(hgt.min()), float(hgt.max())), cut, float(rows.min()) <= edge)
    if fl is not None:
        pts = pts[pts @ up > fl + FLOOR_CLEAR]
    if len(pts) == 0:
        z = np.zeros((0, 3))
        return Reduced(z, np.zeros(0), z, up, fl, (0.0, 0.0))
    cells = np.floor(pts / cell).astype(np.int64)
    keys = _keys(cells)
    uk, inv, cnt = np.unique(keys, return_inverse=True, return_counts=True)
    first = np.zeros(len(uk), np.int64)
    first[inv[::-1]] = np.arange(len(inv))[::-1]
    keep = largest_blob(cells[first], cnt.astype(np.float64))
    mine = keep[inv]
    sums = np.zeros((len(uk), 3))
    np.add.at(sums, inv, pts)
    cents = sums[keep] / cnt[keep, None]
    body = pts[mine]
    hgt = body @ up
    return Reduced(cents, cnt[keep].astype(np.float64), body, up, fl,
                   (float(hgt.min()), float(hgt.max())))


# ---------------------------------------------------------------- geometry

def _closest_on_segments(c: np.ndarray, a: np.ndarray, b: np.ndarray):
    """For points c (k, 3) against segments a→b (t, 3): the parameter
    (k, t) of each segment's point nearest each point, in [0, 1]."""
    ab = b - a
    ll = np.maximum(np.einsum("ij,ij->i", ab, ab), 1e-12)
    t = (np.einsum("kj,tj->kt", c, ab) - np.einsum("tj,tj->t", a, ab)[None]) / ll[None]
    return np.clip(t, 0.0, 1.0)


def _segment_pairs(a1, b1, a2, b2):
    """Closest points between segment pairs (n, 3 each): parameters s, t and
    the points p1, p2 (Ericson, Real-Time Collision Detection 5.1.9)."""
    d1, d2, r = b1 - a1, b2 - a2, a1 - a2
    aa = np.einsum("ij,ij->i", d1, d1)
    ee = np.einsum("ij,ij->i", d2, d2)
    ff = np.einsum("ij,ij->i", d2, r)
    cc = np.einsum("ij,ij->i", d1, r)
    bb = np.einsum("ij,ij->i", d1, d2)
    den = aa * ee - bb * bb
    s = np.where(den > 1e-12, np.clip((bb * ff - cc * ee) / np.maximum(den, 1e-12), 0, 1), 0.0)
    t = (bb * s + ff) / np.maximum(ee, 1e-12)
    lo, hi = t < 0, t > 1
    t = np.clip(t, 0, 1)
    s = np.where(lo, np.clip(-cc / np.maximum(aa, 1e-12), 0, 1), s)
    s = np.where(hi, np.clip((bb - cc) / np.maximum(aa, 1e-12), 0, 1), s)
    p1 = a1 + d1 * s[:, None]
    p2 = a2 + d2 * t[:, None]
    return s, t, p1, p2


def _rows(m: int) -> np.ndarray:
    return np.zeros((m, 3 * NJ))


def _put(jac: np.ndarray, rows: np.ndarray, joints: np.ndarray, vec: np.ndarray) -> None:
    """Add `vec` (m, 3) into the Jacobian's rows at each row's joint's columns."""
    cols = 3 * joints[:, None] + np.arange(3)[None]
    np.add.at(jac, (rows[:, None], cols), vec)


def _unseen(q: np.ndarray, s) -> np.ndarray:
    """Which points (…, 3) fall outside the picture (`View.seen`); none
    without a view."""
    if s.view is None:
        return np.zeros(q.shape[:-1], bool)
    return ~s.view.seen(q)


def _cauchy(e: np.ndarray, sigma: float) -> np.ndarray:
    """IRLS's square-root weight for a Cauchy loss: large errors count less."""
    return 1.0 / np.sqrt(1.0 + (e / sigma) ** 2)


# ---------------------------------------------------------------- the terms

@dataclass
class Suggestions:
    """What a frame offers the settle: the blob's centroids and counts, the
    depth picture and how the cloud was made from it (None: no picture), up,
    the prediction, the last pose and its time step, the person's height and
    rest pose (cloud frame) and the mirror's handedness (+1, −1 mirrored)."""

    centroids: np.ndarray
    counts: np.ndarray
    depth: np.ndarray | None
    view: View | None
    up: np.ndarray
    predicted: np.ndarray
    previous: np.ndarray
    dt: float
    height: float
    hand: float = 1.0
    sizes: np.ndarray = field(default_factory=lambda: np.zeros(0))


class Term:
    """One part of the fit's cost. `residuals(pose, s)` returns ``(r, J)``:
    the residuals (m,) and their Jacobian (m, 45) with respect to the joints'
    positions, unweighted by the term's weight (the settle scales both by its
    square root)."""

    name = ""

    def residuals(self, p: np.ndarray, s: Suggestions) -> tuple[np.ndarray, np.ndarray]:
        raise NotImplementedError


_DATA_N = 400.0          # the data terms are scaled as if this many centroids were seen


class CentroidsToTubes(Term):
    """Each centroid wants to lie on its nearest tube's surface, with a
    Cauchy loss (`sigma` metres) so stray points cannot drag the body."""

    name = "centroids"
    sigma = 0.04

    def residuals(self, p, s):
        c = s.centroids
        k = len(c)
        if k == 0:
            return np.zeros(0), _rows(0)
        a, b, rad = p[TUBE_A], p[TUBE_B], s.sizes
        t = _closest_on_segments(c, a, b)
        near = a[None] + t[..., None] * (b - a)[None]
        d = np.linalg.norm(c[:, None] - near, axis=2)
        gap = d - rad[None]
        i = np.argmin(np.abs(gap), axis=1)
        ar = np.arange(k)
        e, ti, di = gap[ar, i], t[ar, i], d[ar, i]
        n = (c - near[ar, i]) / np.maximum(di, 1e-9)[:, None]
        wt = np.sqrt(s.counts / max(float(s.counts.sum()), 1e-9) * _DATA_N) * _cauchy(e, self.sigma)
        jac = _rows(k)
        _put(jac, ar, TUBE_A[i], -(1 - ti)[:, None] * n * wt[:, None])
        _put(jac, ar, TUBE_B[i], -ti[:, None] * n * wt[:, None])
        return e * wt, jac


TUBE_SAMPLES = np.array([0.125, 0.375, 0.625, 0.875])


class TubesToData(Term):
    """Each tube wants points along its length: samples on its axis each
    want a centroid within its radius. Without it, a limb that drifts into
    empty air costs nothing. A sample outside the picture is unseen, not in
    empty air, and wants nothing."""

    name = "coverage"
    sigma = 0.12
    slack = 0.015
    gain = 1.5

    def residuals(self, p, s):
        c = s.centroids
        if len(c) == 0:
            return np.zeros(0), _rows(0)
        tt = np.tile(TUBE_SAMPLES, NT)
        ti = np.repeat(np.arange(NT), len(TUBE_SAMPLES))
        a, b = p[TUBE_A[ti]], p[TUBE_B[ti]]
        q = a + tt[:, None] * (b - a)
        diff = q[:, None] - c[None]
        dist = np.einsum("ijk,ijk->ij", diff, diff)
        j = np.argmin(dist, axis=1)
        m = len(q)
        ar = np.arange(m)
        d = np.sqrt(dist[ar, j])
        e = np.maximum(d - s.sizes[ti] - self.slack, 0.0)
        e[_unseen(q, s)] = 0.0
        u = diff[ar, j] / np.maximum(d, 1e-9)[:, None]
        wt = _cauchy(e, self.sigma) * math.sqrt(_DATA_N / m) * self.gain
        jac = _rows(m)
        on = e > 0
        _put(jac, ar[on], TUBE_A[ti][on], ((1 - tt) * wt)[on, None] * u[on])
        _put(jac, ar[on], TUBE_B[ti][on], (tt * wt)[on, None] * u[on])
        return e * wt, jac


class FreeSpace(Term):
    """A tube may not sit where the depth picture shows empty space: its
    surface nearer the sensor than the surface measured along the same ray.
    It pushes the tube back along the ray, and only out of empty space
    within `reach` of a measured surface — an arm in front of the torso it
    truly lies behind. A tube over the background is a tube beside the body,
    which a push along the ray cannot mend: the other terms move it. No
    picture, no term."""

    name = "free space"
    margin = 0.04
    reach = 0.25
    sigma = 0.15
    samples = np.linspace(0.0, 1.0, 6)

    def residuals(self, p, s):
        if s.depth is None or s.view is None:
            return np.zeros(0), _rows(0)
        v = s.view
        tt = np.tile(self.samples, NT)
        ti = np.repeat(np.arange(NT), len(self.samples))
        a, b = p[TUBE_A[ti]], p[TUBE_B[ti]]
        q = a + tt[:, None] * (b - a)
        u, w, z = v.pixels(q)
        h, wd = s.depth.shape
        sx, sy = wd / v.width, h / v.height
        col = np.round(u * sx).astype(np.int64)
        row = np.round(w * sy).astype(np.int64)
        inside = (col >= 0) & (col < wd) & (row >= 0) & (row < h) & (z > 0.1)
        meas = np.zeros(len(q))
        meas[inside] = s.depth[row[inside], col[inside]] * 0.001
        read = inside & (meas > 0)
        front = z - s.sizes[ti]
        e = np.where(read, np.maximum(meas - self.margin - front, 0.0), 0.0)
        e = np.where(e < self.reach, e, 0.0)
        m = len(q)
        ar = np.arange(m)
        wt = _cauchy(e, self.sigma) * math.sqrt(_DATA_N / m)
        # e = meas − margin − (centre − z) + r: ∂e/∂z = +1 in the cloud's frame
        g = np.zeros((m, 3))
        g[:, 2] = 1.0
        jac = _rows(m)
        on = e > 0
        _put(jac, ar[on], TUBE_A[ti][on], ((1 - tt) * wt)[on, None] * g[on])
        _put(jac, ar[on], TUBE_B[ti][on], (tt * wt)[on, None] * g[on])
        return e * wt, jac


class Links(Term):
    """The bones keep their lengths and the torso its shape: each link's
    length against the person's (`LINK_LEN` scaled by height)."""

    name = "bones"

    def residuals(self, p, s):
        a, b = p[LINK_A], p[LINK_B]
        d = b - a
        ln = np.linalg.norm(d, axis=1)
        u = d / np.maximum(ln, 1e-9)[:, None]
        k = np.sqrt(LINK_K)
        e = (ln - LINK_LEN * s.height) * k
        m = len(e)
        ar = np.arange(m)
        jac = _rows(m)
        _put(jac, ar, LINK_A, -u * k[:, None])
        _put(jac, ar, LINK_B, u * k[:, None])
        return e, jac


FOLD_MOST = math.cos(math.radians(150.0))    # an elbow or a knee bends 150° at most


def body_axes(p: np.ndarray, hand: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The torso's own axes from a pose: (left, up, forward) unit vectors.
    `hand` is −1 for a mirrored cloud, where left × up points backward."""
    left = (p[J["l_shoulder"]] + p[J["l_hip"]]) - (p[J["r_shoulder"]] + p[J["r_hip"]])
    up = p[J["neck"]] - p[J["pelvis"]]
    up = up / max(np.linalg.norm(up), 1e-9)
    left = left - up * (left @ up)
    left = left / max(np.linalg.norm(left), 1e-9)
    fwd = np.cross(left, up) * hand
    return left, up, fwd


class JointLimits(Term):
    """Soft walls at the joints' human range: knees bend only backward (the
    knee in front of the hip–ankle line), no elbow or knee folds past
    `FOLD_MOST`, and the head stays within 60° of the spine."""

    name = "limits"
    slack = 0.01             # in heights: a knee this far behind the line is straight
    cone = 0.5               # the cosine of the head's most from the spine
    gain = 3.0

    def residuals(self, p, s):
        _, up, fwd = body_axes(p, s.hand)
        rows: list[float] = []
        parts: list[tuple[int, int, np.ndarray]] = []
        slack = self.slack * s.height
        for hip, knee, ankle in (("l_hip", "l_knee", "l_ankle"), ("r_hip", "r_knee", "r_ankle")):
            h, k, a = J[hip], J[knee], J[ankle]
            off = (p[k] - (p[h] + p[a]) / 2) @ fwd + slack
            if off < 0:
                i = len(rows)
                rows.append(off)
                parts += [(i, k, fwd), (i, h, -fwd / 2), (i, a, -fwd / 2)]
        for a, m, b in (("l_shoulder", "l_elbow", "l_wrist"), ("r_shoulder", "r_elbow", "r_wrist"),
                        ("l_hip", "l_knee", "l_ankle"), ("r_hip", "r_knee", "r_ankle")):
            a, m, b = J[a], J[m], J[b]
            u, v = p[m] - p[a], p[b] - p[m]
            ll = max(float(np.linalg.norm(u) * np.linalg.norm(v)), 1e-9)
            fold = (u @ v) / ll - FOLD_MOST
            if fold < 0:
                i = len(rows)
                rows.append(fold * s.height)
                k = s.height / ll
                parts += [(i, a, -v * k), (i, b, u * k), (i, m, (v - u) * k)]
        hd, nk = J["head"], J["neck"]
        ln = LINK_LEN[_T["head"]] * s.height
        cone = (p[hd] - p[nk]) @ up - self.cone * ln
        if cone < 0:
            i = len(rows)
            rows.append(cone)
            parts += [(i, hd, up), (i, nk, -up)]
        jac = _rows(len(rows))
        for i, j, vec in parts:
            jac[i, 3 * j:3 * j + 3] += vec
        return np.asarray(rows, np.float64) * self.gain, jac * self.gain


class Collisions(Term):
    """Tubes may not pass through each other (`COLLIDE`: the limbs against
    the torso and against each other)."""

    name = "collisions"
    touch = 0.9              # of their radii's sum: nearer than this, two tubes collide
    gain = 3.0

    def residuals(self, p, s):
        i1, i2 = COLLIDE[:, 0], COLLIDE[:, 1]
        a1, b1, a2, b2 = p[TUBE_A[i1]], p[TUBE_B[i1]], p[TUBE_A[i2]], p[TUBE_B[i2]]
        sp, tp, p1, p2 = _segment_pairs(a1, b1, a2, b2)
        d = np.linalg.norm(p1 - p2, axis=1)
        want = (s.sizes[i1] + s.sizes[i2]) * self.touch
        e = np.minimum(d - want, 0.0)
        u = (p1 - p2) / np.maximum(d, 1e-9)[:, None]
        m = len(e)
        ar = np.arange(m)
        jac = _rows(m)
        on = e < 0
        _put(jac, ar[on], TUBE_A[i1][on], (1 - sp)[on, None] * u[on])
        _put(jac, ar[on], TUBE_B[i1][on], sp[on, None] * u[on])
        _put(jac, ar[on], TUBE_A[i2][on], -(1 - tp)[on, None] * u[on])
        _put(jac, ar[on], TUBE_B[i2][on], -tp[on, None] * u[on])
        return e * self.gain, jac * self.gain


class Prediction(Term):
    """Stay near the predicted pose: the weight is the skeleton's inertia."""

    name = "prediction"

    def residuals(self, p, s):
        return (p - s.predicted).ravel(), np.eye(3 * NJ)


class RestPose(Term):
    """A weak pull towards a neutral stance, held in the torso's own frame,
    so a skeleton that sees nothing relaxes rather than freezing oddly. The
    torso itself is left alone: only the limbs and the head are pulled."""

    name = "rest"
    joints = np.array([J[n] for n in JOINTS if n not in
                       ("pelvis", "neck", "l_shoulder", "r_shoulder", "l_hip", "r_hip")])

    def residuals(self, p, s):
        left, up, fwd = body_axes(p, s.hand)
        basis = np.stack([left, up, fwd])           # body → cloud: rest @ basis
        rest = (REST - REST[J["pelvis"]]) * s.height
        want = p[J["pelvis"]] + rest[self.joints] @ basis
        e = (p[self.joints] - want).ravel()
        jac = _rows(len(e))
        r = np.arange(len(e))
        jac[r, (3 * self.joints[:, None] + np.arange(3)).ravel()] = 1.0
        return e, jac


class SpeedLimit(Term):
    """Penalise joint speeds a person cannot reach (`SPEED`)."""

    name = "speed"

    def residuals(self, p, s):
        d = p - s.previous
        ln = np.linalg.norm(d, axis=1)
        e = np.maximum(ln - SPEED * max(s.dt, 1e-3), 0.0)
        u = d / np.maximum(ln, 1e-9)[:, None]
        jac = _rows(NJ)
        on = e > 0
        r = np.arange(NJ)
        _put(jac, r[on], r[on], u[on])
        return e, jac


TERMS: tuple[Term, ...] = (CentroidsToTubes(), TubesToData(), FreeSpace(), Links(),
                           JointLimits(), Collisions(), Prediction(), RestPose(),
                           SpeedLimit())
TERM_NAMES = tuple(t.name for t in TERMS)
assert TERM_NAMES == tuple(n for n, _ in TERM_WORDS)   # one vocabulary

# each term's weight unless the fit's are changed; 0 is off
WEIGHTS = {"centroids": 1.0, "coverage": 0.6, "free space": 0.5, "bones": 400.0,
           "limits": 30.0, "collisions": 30.0, "prediction": 2.0, "rest": 0.05,
           "speed": 5.0}


def settle(p0: np.ndarray, s: Suggestions, weights: dict[str, float], iterations: int,
           terms: tuple[Term, ...] = TERMS, damping: float = 1e-3,
           max_step: float = 0.15) -> tuple[np.ndarray, dict[str, float]]:
    """The pose from `p0` after `iterations` damped Gauss–Newton steps over
    the weighted sum of `terms`, and each term's cost (½ Σ r², weighted) at
    the pose returned. A step moves no joint further than `max_step` metres."""
    if terms is TERMS and _compiled(s):
        by = [float(weights.get(n, 0.0)) for n in TERM_NAMES]
        p, cost = bodynative.settle(_rules(), _scene(s), by, iterations, damping, max_step, p0)
        return p, {n: c for n, w, c in zip(TERM_NAMES, by, cost, strict=True) if w > 0}
    p = np.array(p0, np.float64, copy=True)
    for _ in range(iterations):
        hh = np.zeros((3 * NJ, 3 * NJ))
        g = np.zeros(3 * NJ)
        for t in terms:
            w = float(weights.get(t.name, 0.0))
            if w <= 0:
                continue
            r, jac = t.residuals(p, s)
            if len(r) == 0:
                continue
            hh += w * (jac.T @ jac)
            g += w * (jac.T @ r)
        hh[np.diag_indices_from(hh)] += damping * (1.0 + np.diag(hh))
        try:
            step = -np.linalg.solve(hh, g).reshape(NJ, 3)
        except np.linalg.LinAlgError:
            break
        ln = np.linalg.norm(step, axis=1, keepdims=True)
        step *= np.minimum(1.0, max_step / np.maximum(ln, 1e-12))
        p += step
    costs = {}
    for t in terms:
        w = float(weights.get(t.name, 0.0))
        if w <= 0:
            continue
        r, _ = t.residuals(p, s)
        costs[t.name] = 0.5 * w * float(r @ r)
    return p, costs


# ---------------------------------------------------------------- the limb search

# (root, middle, end joint; upper and lower tube) of each limb, as searched
LIMBS = tuple((J[a], J[b], J[c], _T[u], _T[w]) for a, b, c, u, w in (
    ("l_shoulder", "l_elbow", "l_wrist", "l_upper_arm", "l_forearm"),
    ("r_shoulder", "r_elbow", "r_wrist", "r_upper_arm", "r_forearm"),
    ("l_hip", "l_knee", "l_ankle", "l_thigh", "l_shin"),
    ("r_hip", "r_knee", "r_ankle", "r_thigh", "r_shin")))
_CORE = np.array([_T[n] for n in ("spine", "head", "shoulders", "l_flank", "r_flank", "hips")])


def _sphere(n: int) -> np.ndarray:
    """`n` directions spread evenly over the sphere (a Fibonacci lattice)."""
    i = np.arange(n) + 0.5
    phi = np.arccos(1 - 2 * i / n)
    th = math.pi * (1 + 5 ** 0.5) * i
    return np.c_[np.cos(th) * np.sin(phi), np.cos(phi), np.sin(th) * np.sin(phi)]


DIRECTIONS = _sphere(64)
SEARCH_KEEP = 6          # upper-limb directions carried to the lower limb's search
SEARCH_NEAR = 0.035      # metres off a tube's surface a centroid still counts as its
SEARCH_INSIDE = 0.02     # metres inside a tube's surface a centroid is swallowed
SEARCH_AIR = 0.07        # metres from any centroid a sample is in empty air
SEARCH_STAY = 2.0        # centroids' worth a metre of moving a limb costs, between equals
SEARCH_REST = 2.0        # …and a metre of its middle joint from where it hangs at rest
SEARCH_EMPTY = 1.5       # centroids' worth a sample in empty air costs
SEARCH_BENT = 1e-3       # …and the most a straight limb gains on a bent one


def _gaps(c: np.ndarray, a: np.ndarray, b: np.ndarray, r) -> np.ndarray:
    """Each point's distance (k, t) from each capsule's surface (outside > 0)."""
    t = _closest_on_segments(c, a, b)
    near = a[None] + t[..., None] * (b - a)[None]
    return np.linalg.norm(c[:, None] - near, axis=2) - np.asarray(r)[None]


def _air(q: np.ndarray, c: np.ndarray, r) -> np.ndarray:
    """Whether each axis sample (…, 3) is more than its radius plus
    `SEARCH_AIR` from every centroid."""
    flat = q.reshape(-1, 3)
    d2 = (flat * flat).sum(axis=1)[:, None] - 2.0 * (flat @ c.T) + (c * c).sum(axis=1)[None]
    d = np.sqrt(np.maximum(d2.min(axis=1), 0.0))
    return (d > np.broadcast_to(r, q.shape[:-1]).ravel() + SEARCH_AIR).reshape(q.shape[:-1])


def search_limbs(p: np.ndarray, s: Suggestions, limbs=None) -> np.ndarray:
    """The pose with each limb in `limbs` placed afresh: from its fixed root
    (shoulder or hip), its upper and lower bones tried over `DIRECTIONS`, and
    the pair kept that explains the most centroids no other part explains
    (on its surface, within `SEARCH_NEAR`), less the centroids it swallows
    (inside it: a tube in front of the surface that was seen) and the samples
    it leaves in empty air. A limb takes only the points nearer its own root
    than its twin's (the other arm's shoulder, the other leg's hip). Limbs
    are placed in turn, each taking its points from those left. `limbs`
    indexes `LIMBS` (None: all)."""
    limbs = range(len(LIMBS)) if limbs is None else limbs
    c, w = s.centroids, s.counts
    if len(c) < MIN_CENTROIDS:
        return p
    if _compiled(s):
        return bodynative.search_limbs(_rules(), _scene(s), DIRECTIONS, limbs, p)
    p = np.array(p, np.float64, copy=True)
    rad = s.sizes
    gap = _gaps(c, p[TUBE_A[_CORE]], p[TUBE_B[_CORE]], rad[_CORE]).min(axis=1)
    others = [k for k in range(len(LIMBS)) if k not in set(limbs)]
    for k in others:
        _, _, _, u, lo = LIMBS[k]
        tl = np.array([u, lo])
        gap = np.minimum(gap, _gaps(c, p[TUBE_A[tl]], p[TUBE_B[tl]], rad[tl]).min(axis=1))
    free = gap > SEARCH_NEAR
    basis = np.stack(body_axes(p, s.hand))
    air_w = float(w.mean()) * SEARCH_EMPTY
    samples = TUBE_SAMPLES
    for k in limbs:
        root, mid, end, u, lo = LIMBS[k]
        twin = LIMBS[k ^ 1][0]
        mine_side = (np.linalg.norm(c - p[root], axis=1) <= np.linalg.norm(c - p[twin], axis=1))
        ok = free & mine_side
        l1 = np.linalg.norm(p[mid] - p[root])
        l2 = np.linalg.norm(p[end] - p[mid])
        a = p[root]
        elb = a + DIRECTIONS * l1                       # (d, 3)
        g1 = _gaps(c, np.broadcast_to(a, elb.shape), elb, rad[u])        # (k, d)
        on1 = (g1 < SEARCH_NEAR) & (g1 >= -SEARCH_INSIDE) & ok[:, None]
        got1 = (w[:, None] * on1).sum(axis=0) - (w[:, None] * (g1 < -SEARCH_INSIDE)).sum(axis=0)
        q1 = a + samples[None, :, None] * (elb - a)[:, None]
        air1 = (_air(q1, c, rad[u]) & ~_unseen(q1, s)).sum(axis=1)
        # …and the elbow or knee nearer where it hangs at rest: an arm bent
        # towards the sensor shows the same points with elbow and wrist swapped
        rest_mid = p[J["pelvis"]] + (REST[mid] - REST[J["pelvis"]]) * s.height @ basis
        score1 = got1 - air_w * (air1 + SEARCH_REST * np.linalg.norm(elb - rest_mid, axis=1))
        best = np.argsort(-score1, kind="stable")[:SEARCH_KEEP]
        ends = elb[best][:, None] + DIRECTIONS[None] * l2            # (keep, d, 3)
        e0 = np.broadcast_to(elb[best][:, None], ends.shape).reshape(-1, 3)
        e1 = ends.reshape(-1, 3)
        g2 = _gaps(c, e0, e1, rad[lo])
        mine = np.repeat(on1[:, best], len(DIRECTIONS), axis=1)
        inside = np.repeat(g1[:, best] < -SEARCH_INSIDE, len(DIRECTIONS), axis=1)
        got = ((w[:, None] * (((g2 < SEARCH_NEAR) & (g2 >= -SEARCH_INSIDE) & ok[:, None]) | mine)).sum(axis=0)
               - (w[:, None] * ((g2 < -SEARCH_INSIDE) | inside)).sum(axis=0))
        q2 = e0[:, None] + samples[None, :, None] * (e1 - e0)[:, None]
        air2 = (_air(q2, c, rad[lo]) & ~_unseen(q2, s)).sum(axis=1)
        score = got - air_w * (air2 + np.repeat(air1[best], len(DIRECTIONS)))
        # a straight limb a hair ahead of a bent one with the same points: the
        # elbow or knee bent backwards is never preferred to straight
        bent = np.einsum("ij,ij->i", (e1 - e0) / l2,
                         np.repeat(DIRECTIONS[best], len(DIRECTIONS), axis=0))
        score = score + SEARCH_BENT * air_w * bent
        # between equals, the one nearest where the limb was: two legs side by
        # side explain the same points crossed or uncrossed
        score = score - SEARCH_STAY * air_w * (np.linalg.norm(e1 - p[end], axis=1)
                                               + np.linalg.norm(e0 - p[mid], axis=1))
        score = score - SEARCH_REST * air_w * np.linalg.norm(e0 - rest_mid, axis=1)
        i = int(np.argmax(score))
        p[mid], p[end] = e0[i], e1[i]
        taken = _gaps(c, p[[root, mid]], p[[mid, end]], rad[[u, lo]]).min(axis=1)
        free &= taken > SEARCH_NEAR
    return p


# ---------------------------------------------------------------- the compiled half

def _compiled(s: Suggestions) -> bool:
    """Whether the library is built and takes this frame's picture."""
    return bodynative.built() and (s.depth is None or s.depth.dtype == np.uint16)


def _eye(view: View) -> bodynative.View:
    return bodynative.View(view.focal, view.width, view.height, view.centre, view.mirror)


def _scene(s: Suggestions) -> bodynative.Scene:
    return bodynative.scene(s.centroids, s.counts, s.depth, None if s.view is None else _eye(s.view),
                            s.sizes, s.predicted, s.previous, s.dt, s.height, s.hand)


def _rules() -> bodynative.Rules:
    """This module's constants as the library takes them, made once."""
    global _RULES
    if _RULES is None:
        data, cover, free = CentroidsToTubes, TubesToData, FreeSpace
        limits, hits = JointLimits, Collisions
        _RULES = bodynative.rules(
            jump=JUMP, jump_z2=JUMP_Z2, ramp=RAMP, ramp_z2=RAMP_Z2, area_min=AREA_MIN, front=FRONT,
            room_rim=ROOM_RIM, search_near=SEARCH_NEAR, search_inside=SEARCH_INSIDE,
            search_air=SEARCH_AIR, search_empty=SEARCH_EMPTY, search_stay=SEARCH_STAY,
            search_rest=SEARCH_REST, search_bent=SEARCH_BENT, data_n=_DATA_N,
            centroids_sigma=data.sigma, coverage_sigma=cover.sigma, coverage_slack=cover.slack,
            coverage_gain=cover.gain, free_margin=free.margin, free_reach=free.reach,
            free_sigma=free.sigma, fold_most=FOLD_MOST, limits_slack=limits.slack,
            limits_cone=limits.cone, limits_gain=limits.gain, collisions_touch=hits.touch,
            collisions_gain=hits.gain, match_far=MATCH_FAR, match_good=MATCH_GOOD,
            match_span=MATCH_SPAN, match_near=MATCH_NEAR, limb_weak=LIMB_WEAK,
            limb_stray=LIMB_STRAY, stray_gap=STRAY_GAP, tube_samples=TUBE_SAMPLES,
            free_samples=free.samples, link_k=LINK_K, link_len=LINK_LEN, speed=SPEED, rest=REST,
            tube_a=TUBE_A, tube_b=TUBE_B, link_a=LINK_A, link_b=LINK_B, collide=COLLIDE,
            limbs=LIMBS, core=_CORE, rest_joints=RestPose.joints, pelvis=J["pelvis"],
            neck=J["neck"], head=J["head"], head_tube=_T["head"], fringe=FRINGE,
            search_keep=SEARCH_KEEP)
    return _RULES


_RULES: bodynative.Rules | None = None


# ---------------------------------------------------------------- one person

@dataclass(frozen=True, eq=False)
class Body:
    """One fitted pose, as published: `joints` (15, 3) float32 read-only in
    the cloud's frame (`JOINTS` order, the person's own left and right),
    `confidence` 0–1 (how well the skeleton matches; a lost fit fades to 0),
    `joint_confidence` (15,), `residual` (metres, the centroids' rms
    distance from the surface), `state` ("tracking", "lost" or "seeking"),
    `frame` (the cloud frame id it answers), `t` (the cloud's time),
    `shares` (term name → its part of the cost, summing to 1), `settle_ms`,
    `height` (metres) and `mirror` (whether the cloud was mirrored)."""

    joints: np.ndarray
    confidence: float
    joint_confidence: np.ndarray
    residual: float
    state: str
    frame: int
    t: float
    shares: dict
    settle_ms: float
    height: float
    mirror: bool
    centroids: int = 0

    def joint(self, name: str) -> np.ndarray:
        return self.joints[J[name]]


ITERATIONS = 6           # the settle's budget per frame
SEED_ITERATIONS = 30     # …and when it is placed anew
SEED_HEIGHTS = (1.0, 0.97, 0.91, 0.85)    # a fresh seed tries the blob's height times these
CUT_HEIGHTS = (1.0, 0.94, 1.06)            # …and a blob with no feet in view the default's
HEAD_TOP = 0.99          # the top of the rest pose's head, in heights
MIN_CENTROIDS = 25       # fewer: no blob, no body
CENTROIDS_MAX = 1500     # more: no one person (4.5 cm voxels of a body's surface come to 500–900)
BODY_REACH = 0.25        # metres from the body's tubes a point of an oversize blob still counts
LOST_FRAMES = 8          # this many frames below `LOST_BELOW`: lost
LOST_BELOW = 0.25
FOUND_ABOVE = 0.4
VELOCITY_KEEP = 0.6      # the rolling velocity's memory per frame
VELOCITY_DAMP = 0.85     # how much of it the prediction trusts
FADE = 0.75              # a lost body's confidence per frame
RESEED_FRAMES = 10       # seeking, a fresh seed this often; the frames between carry on
LIMB_WEAK = 0.5          # a limb whose end joints' confidence falls below this is searched
LIMB_STRAY = 0.02        # …or with this share of the body's points unexplained beside it
STRAY_GAP = 0.06         # metres off every tube's surface a point is unexplained
MATCH_FAR = 0.3          # metres: a centroid further off the surface counts as this far
MATCH_GOOD = 0.015       # metres rms: a fit this close is certain…
MATCH_SPAN = 0.06        # …and one this much further off is none
MATCH_NEAR = 0.06        # metres off a tube's surface a centroid covers its sample


def _confidence(p: np.ndarray, s: Suggestions) -> tuple[float, np.ndarray, float]:
    """How well a pose matches its frame: overall 0–1, per joint, and the
    centroids' rms distance from the nearest surface (metres)."""
    c = s.centroids
    if len(c) < MIN_CENTROIDS:
        return 0.0, np.zeros(NJ), float("inf")
    if _compiled(s):
        return bodynative.confidence(_rules(), _scene(s), p)
    a, b = p[TUBE_A], p[TUBE_B]
    t = _closest_on_segments(c, a, b)
    near = a[None] + t[..., None] * (b - a)[None]
    gap = np.abs(np.linalg.norm(c[:, None] - near, axis=2) - s.sizes[None]).min(axis=1)
    w = s.counts / s.counts.sum()
    rms = float(np.sqrt(w @ np.minimum(gap, MATCH_FAR) ** 2))
    tt = np.tile(TUBE_SAMPLES, NT)
    ti = np.repeat(np.arange(NT), len(TUBE_SAMPLES))
    q = p[TUBE_A[ti]] + tt[:, None] * (p[TUBE_B[ti]] - p[TUBE_A[ti]])
    d = np.sqrt(((q[:, None] - c[None]) ** 2).sum(axis=2).min(axis=1))
    seen = ~_unseen(q, s).reshape(NT, -1)
    hits = (d < s.sizes[ti] + MATCH_NEAR).reshape(NT, -1) & seen
    looked = seen.sum(axis=1)
    covered = hits.sum(axis=1) / np.maximum(looked, 1)
    fit = max(0.0, min(1.0, 1.0 - (rms - MATCH_GOOD) / MATCH_SPAN))
    overall = fit * float(np.mean(covered[looked > 0]) if looked.any() else 0.0) ** 0.5
    per = np.zeros(NJ)
    cnt = np.zeros(NJ)
    np.add.at(per, TUBE_A, covered)
    np.add.at(per, TUBE_B, covered)
    np.add.at(cnt, TUBE_A, 1)
    np.add.at(cnt, TUBE_B, 1)
    return overall, fit * per / np.maximum(cnt, 1), rms


def _weak_limbs(p: np.ndarray, s: Suggestions, per: np.ndarray) -> list[int]:
    """The limbs worth searching afresh: an end joint that lost its points
    (confidence below `LIMB_WEAK`) while the limb is in the picture — a limb
    below its edge has no points to find — or more than `LIMB_STRAY` of the
    body's points left unexplained nearest the limb's root."""
    # DEBT: skeleton-joint-confidence
    if _compiled(s):
        return bodynative.weak_limbs(_rules(), _scene(s), p, per)
    out = _unseen(p, s)
    weak = {i for i, (_, mid, end, _, _) in enumerate(LIMBS)
            if min(per[mid], per[end]) < LIMB_WEAK and not (out[mid] and out[end])}
    c, w = s.centroids, s.counts
    gap = _gaps(c, p[TUBE_A], p[TUBE_B], s.sizes).min(axis=1)
    stray = gap > STRAY_GAP
    if stray.any():
        roots = p[[lm[0] for lm in LIMBS]]
        near = np.argmin(np.linalg.norm(c[stray][:, None] - roots[None], axis=2), axis=1)
        mass = np.bincount(near, weights=w[stray], minlength=len(LIMBS)) / w.sum()
        weak |= {int(i) for i in np.nonzero(mass > LIMB_STRAY)[0]}
    return sorted(weak)


@dataclass
class Fit:
    """The settings a fit runs with (the pane's): each term's weight, the
    settle's budget, and the person's height (None: measured on seeding)."""

    weights: dict = field(default_factory=lambda: dict(WEIGHTS))
    iterations: int = ITERATIONS
    height: float | None = None


class Skeleton:
    """One person tracked across frames (see the module docstring). `step`
    takes a cloud and returns the `Body` it settles on, or None with no
    blob big enough to be a person and nothing to fade out."""

    def __init__(self, fit: Fit | None = None):
        self.fit = fit or Fit()
        self.pose: np.ndarray | None = None
        self.velocity = np.zeros((NJ, 3))
        self.height = HEIGHT_DEFAULT
        self.state = "seeking"
        self.low = 0
        self.confidence = 0.0
        self.t: float | None = None
        self.mirror = True
        self.tries = 0

    def reset(self) -> None:
        """Forget the person: the next blob is seeded anew."""
        self.pose, self.state, self.low, self.confidence, self.t = None, "seeking", 0, 0.0, None
        self.tries = 0
        self.velocity = np.zeros((NJ, 3))

    def _suggest(self, red: Reduced, depth, view, predicted, previous, dt) -> Suggestions:
        return Suggestions(red.centroids, red.counts, depth, view, red.up, predicted,
                           previous, dt, self.height, -1.0 if self.mirror else 1.0,
                           TUBE_R * self.height)

    def seed(self, red: Reduced, depth=None, view: View | None = None) -> np.ndarray:
        """A pose placed upright on the blob, facing the sensor, and settled
        (`_place`). It is sized by the fit's height when it has one; else the
        blob's height is tried as the person's and as `SEED_HEIGHTS` of it
        (raised hands make a blob taller than its person), and the closest
        fit kept. A blob cut by the picture's bottom or top edge
        (`Reduced.cut`, `cut_top`) says nothing of its height: `CUT_HEIGHTS`
        of `HEIGHT_DEFAULT` are tried, hung from the blob's top when only its
        feet are out of the picture, else stood on its soles."""
        lo, hi = red.extent
        soles = red.floor if red.floor is not None else lo - 0.02
        tall = (hi - soles) / HEAD_TOP
        if self.fit.height:
            sizes: tuple = (self.fit.height,)
        elif red.cut or red.cut_top:
            sizes = tuple(HEIGHT_DEFAULT * f for f in CUT_HEIGHTS)
        else:
            sizes = tuple(dict.fromkeys(min(max(tall * f, HEIGHT_MIN), HEIGHT_MAX)
                                        for f in SEED_HEIGHTS))
        tried = []
        for h in sizes:
            self.height = float(h)
            if red.cut and not red.cut_top:          # DEBT: skeleton-unseen-limbs
                soles = hi - h * HEAD_TOP
            p = self._place(self._upright(red, soles), red, depth, view,
                            SEED_ITERATIONS if len(sizes) == 1 else SEED_ITERATIONS // 2)
            conf, _, rms = _confidence(p, self._suggest(red, depth, view, p, p, 1 / 30))
            tried.append((conf, rms, p, self.height))
        # the closest fit among the confident: a skeleton too tall still covers
        # its points, with an arm folded, but lies further off their surface
        top = max(c for c, *_ in tried)
        best = min((t for t in tried if t[0] >= top - 0.1), key=lambda t: t[1])
        self.height = best[3]
        best = (best[0], best[2])
        if len(sizes) == 1:
            return best[1]
        return self._place(best[1], red, depth, view)

    def _upright(self, red: Reduced, soles: float) -> np.ndarray:
        """The rest pose at this height, standing on `soles` under the blob,
        facing the sensor, tilted to `red.up`."""
        up = red.up
        mid = red.points.mean(axis=0)
        mid = mid - up * (mid @ up) + up * soles
        # the visible surface is the front of the body: its axis is behind it
        mid = mid - np.array([0.0, 0.0, 0.06 * self.height])
        p = rest_pose(self.height, mid, 0.0, self.mirror)
        tilt = np.cross((0.0, 1.0, 0.0), up)
        if np.linalg.norm(tilt) > 1e-6:
            p = np.vstack([p, mid])
            _swing(p, NJ, tuple(range(NJ)), tilt,
                   math.degrees(math.asin(min(1.0, float(np.linalg.norm(tilt))))))
            p = p[:NJ]
        return p

    def _place(self, p, red: Reduced, depth, view, iterations: int = SEED_ITERATIONS) -> np.ndarray:
        """`p` settled with no memory of the last frame, its limbs searched
        afresh (`search_limbs`), and settled again: `iterations` in all."""
        s = self._suggest(red, depth, view, p, p, 1 / 30)
        w = dict(self.fit.weights)
        w["prediction"] = 0.0
        w["speed"] = 0.0
        p, _ = settle(p, s, w, iterations // 3)
        p = search_limbs(p, s)
        p, _ = settle(p, s, w, iterations - iterations // 3)
        return p

    def step(self, points: np.ndarray, t: float, frame: int = 0, *, depth=None,
             view: View | None = None, up=None, mirror: bool | None = None) -> Body | None:
        """One cloud (N, 3, cloud frame) at time `t` seconds: the pose it
        settles on. `depth` and `view` (both or neither) feed the free-space
        term; `up` is the cloud's up (default +y).

        Tracking, the pose is settled from its prediction, and a limb that
        lost its points is searched afresh. Seeking (no pose yet, or lost),
        the pose is placed: re-seeded upright on the blob every
        `RESEED_FRAMES`, else carried on from the last try."""
        t0 = time.perf_counter()
        bodynative.say_why_not()
        if mirror is not None:
            self.mirror = bool(mirror)
        elif view is not None:
            self.mirror = view.mirror
        red = reduce(points, (0.0, 1.0, 0.0) if up is None else up, depth=depth, view=view)
        dt = 1 / 30 if self.t is None else min(max(t - self.t, 1e-3), 0.5)
        self.t = t
        if len(red.centroids) > CENTROIDS_MAX:
            # more than a person: the blob runs into the room somewhere. Tracking,
            # the person is where the body just was; else there is none to seed
            red = (_near_body(red, self.pose + self.velocity * dt * VELOCITY_DAMP, self.height)
                   if self.pose is not None and self.state == "tracking" else _nothing(red))
        k = len(red.centroids)
        if k < MIN_CENTROIDS or red.extent[1] - red.extent[0] < HEIGHT_MIN * 0.6:
            return self._fade(t, frame, t0, k)
        if self.pose is None or self.state != "tracking":
            self.tries += 1
            if self.pose is None or self.tries % RESEED_FRAMES == 1:
                p = self.seed(red, depth, view)
            else:
                p = self._place(self.pose, red, depth, view)
            self.velocity = np.zeros((NJ, 3))
            s = self._suggest(red, depth, view, p, p, dt)
            conf, per, rms = _confidence(p, s)
            if conf >= FOUND_ABOVE:
                self.state, self.low, self.tries = "tracking", 0, 0
            else:
                self.state = "seeking" if self.state != "lost" else "lost"
            self.pose = p
            self.confidence = conf if self.state == "tracking" else self.confidence * FADE
            return self._body(p, self.confidence, per, rms, t, frame, {}, t0, k)
        prev = self.pose
        pred = prev + self.velocity * dt * VELOCITY_DAMP
        s = self._suggest(red, depth, view, pred, prev, dt)
        n = max(1, int(self.fit.iterations))
        p, costs = settle(pred, s, self.fit.weights, n)
        conf, per, rms = _confidence(p, s)
        weak = _weak_limbs(p, s, per)
        jumped: list[int] = []
        if weak:
            q = search_limbs(p, s, weak)
            # a limb placed afresh is a jump: held to where it was placed, not
            # pulled back by the prediction and the speed limit of the old pose
            sq = replace(s, predicted=q, previous=q)
            q, qc = settle(q, sq, self.fit.weights, n)
            c2, per2, rms2 = _confidence(q, sq)
            if c2 > conf:
                p, costs, conf, per, rms = q, qc, c2, per2, rms2
                jumped = [j for k in weak for j in LIMBS[k][1:3]]
        moved = (p - prev) / dt
        self.velocity = VELOCITY_KEEP * self.velocity + (1 - VELOCITY_KEEP) * moved
        self.velocity[jumped] = 0.0
        self.pose, self.confidence = p, conf
        self.low = self.low + 1 if conf < LOST_BELOW else 0
        if self.low >= LOST_FRAMES:
            self.state, self.tries = "lost", 0
        return self._body(p, conf, per, rms, t, frame, costs, t0, k)

    def _fade(self, t, frame, t0, k) -> Body | None:
        """No blob: a body that was there relaxes and fades, then is gone."""
        if self.pose is None:
            return None
        self.confidence *= FADE
        if self.state != "tracking" or self.confidence < LOST_BELOW:
            self.state = "lost"
        if self.confidence < 0.02:
            self.reset()
            return None
        return self._body(self.pose, self.confidence, np.zeros(NJ), float("inf"), t, frame,
                          {}, t0, k)

    def _body(self, p, conf, per, rms, t, frame, costs, t0, k) -> Body:
        joints = np.asarray(p, np.float32).copy()
        joints.flags.writeable = False
        per = np.asarray(per, np.float32).copy()
        per.flags.writeable = False
        total = sum(costs.values())
        shares = {n: (c / total if total > 0 else 0.0) for n, c in costs.items()}
        return Body(joints, float(conf), per, float(rms), self.state, int(frame), float(t),
                    shares, (time.perf_counter() - t0) * 1000.0, self.height, self.mirror, k)
