"""A flying camera's sandbox: the sphere it may move in, the bounding sphere
of everything the scenes wired to that camera draw. Pure numpy, no GL.

`fit(graph, view, world, camera_name)` reads the live graph (each scene node
whose `camera` is `camera_name`), the view's node states and the world's
offsets, and returns a `flight.Sphere` in world units, or None when the
camera sees nothing to bound.

What each geometry wired into such a scene contributes (`members`), every
member a ball (x, y, z, radius) in world units:

- **a shape** (`view.ShapeState`): its world centre (its pose's position,
  the world's offset on its object after it: `geometry.posed_model`,
  `shapeframe.drawn_offset`) and its reach — the 4D divide's farthest point
  of a unit circumradius, `shape_reach`, plus a stroke's pad
  (`field.PAD_PX` at the reference screen, `geometry.PAN_REF_PX`), × its
  scale.
- **a point cloud** (`view.CloudState`): the cloud's farthest box corner
  from its own origin (its `bounds`, the device's frame, from `clouds`)
  × its scale, plus a point's radius. A cloud with no frame draws nothing
  and is no member.
- **an instancing node** (`view.InstancesState`) over either: one ball per
  copy, the copy's centre and scale from `field.field`'s rows taken into
  the geometry's frame as `render.Renderer._copies_of` takes them, then
  through the geometry's pose. The rows are laid out with the motion
  stilled and each copy's ball widened by the farthest the motion can move
  it (`MOTION_REACH` × `amplitude` cells, and for a 3D lattice the
  perspective's change across that move), so the bound does not move with
  the motion's phase. A fitted field is laid out through the default camera
  at `size`, never the camera being fitted, so flying never resizes the
  sandbox; a fitted field framed whole (a ring, a lattice) that moves adds
  its frame, every copy's room, as one more ball.

Any other geometry (a hands node) is no member: it is placed by its own
calibration to the reference eye. The members' enclosing ball (`enclose`)
is widened by `MARGIN` and never under `FLOOR`.

An instancing node's rows are cached on the inputs they are made from
(`_rows`): count, layout, fit, spacing, perspective, motion, amplitude, the
geometry's turn for a lattice, and its scale, position and the screen for a
fitted field. The pose, the offset and the shape's reach are applied after
the cache, every call.
"""

from __future__ import annotations

import math
from dataclasses import replace
from typing import Any

import numpy as np

from . import field as _field
from .flight import Sphere
from .geometry import PAN_REF_PX, SCALE, is_3d, posed_model
from .shapeframe import drawn_offset
from .view import ONE_COPY, CloudState, InstancesState, ShapeState
from .world import aligned

MARGIN = 1.25           # the sandbox's radius over the members' enclosing ball's
FLOOR = 1.5             # the least sandbox radius, world units
REF_SIZE = (1920, 1080)  # the screen a fitted field is laid out on, logical px
# the farthest any motion moves a copy, in cells per cell of amplitude: WAVE's
# (0.35, 1, 0.35) is the longest of the three (`field._motion`)
MOTION_REACH = math.sqrt(1.0 + 2.0 * 0.35 ** 2)
_CACHE_SIZE = 32

# (inputs) → the rows of an instancing node in its geometry's frame
_Rows = tuple[np.ndarray, np.ndarray, np.ndarray]
_ROWS: dict[tuple, _Rows] = globals().get("_ROWS", {})


def fit(graph: Any, view: Any, world: Any, camera_name: str | None, *,
        clouds: Any = None, size: tuple[int, int] = REF_SIZE) -> Sphere | None:
    """The sandbox of camera `camera_name`: the ball enclosing every member
    (`members`) of the scenes wired to it, its radius × `MARGIN` and at least
    `FLOOR`, world units. None when no scene in `graph` is wired to the
    camera, or those scenes draw nothing this module bounds (no geometry, a
    state missing, only hands, a cloud with no frame, no copies).

    `graph` any object with `nodes` (id → node; a scene is a node of
    `KIND` "scene"); `view` a `view.ViewState` (its `nodes`); `world` a
    `world.World` or None (no offsets); `clouds` the device registry's
    clouds (`DeviceRegistry.clouds`, a mapping ``cloud:<role>`` → frame, or
    an object holding one as `clouds`), None for none; `size` the screen a
    fitted field is laid out on. Never raises on absent data."""
    got = members(graph, view, world, camera_name, clouds=clouds, size=size)
    if not len(got):
        return None
    centre, radius = enclose(got[:, :3], got[:, 3])
    return Sphere((float(centre[0]), float(centre[1]), float(centre[2])),
                  max(float(radius) * MARGIN, FLOOR))


def members(graph: Any, view: Any, world: Any, camera_name: str | None, *,
            clouds: Any = None, size: tuple[int, int] = REF_SIZE) -> np.ndarray:
    """Every ball the scenes wired to `camera_name` draw, (m, 4) float64 rows
    of (x, y, z, radius), world units (module docstring); (0, 4) for none.
    A geometry two of those scenes draw is counted once."""
    nodes = _view_nodes(view)
    out: list[np.ndarray] = []
    seen: set[str] = set()
    for scene in _scenes(graph, camera_name):
        for g in _geometries(scene):
            name = getattr(g, "name", None)
            if not isinstance(name, str) or name in seen:
                continue
            seen.add(name)
            got = _member(g, nodes, world, clouds, size)
            if got is not None and len(got):
                out.append(got)
    return np.concatenate(out) if out else np.zeros((0, 4))


def enclose(centres, radii) -> tuple[np.ndarray, float]:
    """A ball enclosing every ball (`centres` (m, 3), `radii` (m,)): centred
    on the middle of their joint bounding box, its radius the farthest reach
    from there. Never smaller than any of them, the same for the same
    input; not the least such ball (within √3 of it)."""
    c = np.asarray(centres, dtype=np.float64).reshape(-1, 3)
    r = np.maximum(np.asarray(radii, dtype=np.float64).reshape(-1), 0.0)
    lo = (c - r[:, None]).min(axis=0)
    hi = (c + r[:, None]).max(axis=0)
    mid = (lo + hi) / 2.0
    return mid, float((np.linalg.norm(c - mid, axis=1) + r).max())


def shape_reach(form: int, depth4: float) -> float:
    """The farthest a vertex of shape `form` (unit circumradius in 4D) is
    from its centre after the 4D divide at `depth4` (`geometry._to3`): 1 for
    a 3D shape; for a 4D one d / √(d² − 1), the most of
    √(1 − w²) · d / (d − w), reached at w = 1 / d."""
    try:
        if is_3d(int(form)):
            return 1.0
    except (IndexError, TypeError, ValueError):
        pass
    d = max(float(depth4), 1.0 + 1e-3)
    return d / math.sqrt(d * d - 1.0)


# ---- the graph, read tolerantly ----

def _view_nodes(view: Any) -> dict:
    got = getattr(view, "nodes", None)
    return got if isinstance(got, dict) else {}


def _scenes(graph: Any, camera_name: str | None) -> list:
    """The scene nodes of `graph` wired to `camera_name`, by name."""
    nodes = getattr(graph, "nodes", None)
    if not isinstance(nodes, dict):
        return []
    found = [n for n in nodes.values()
             if getattr(n, "KIND", None) == "scene" and getattr(n, "camera", None) == camera_name]
    return sorted(found, key=lambda n: str(getattr(n, "name", "")))


def _geometries(scene: Any) -> list:
    inputs = getattr(scene, "inputs", None)
    if not isinstance(inputs, dict):
        return []
    return [g for _, g in sorted(inputs.items()) if g is not None]


def _member(g: Any, nodes: dict, world: Any, clouds: Any,
            size: tuple[int, int]) -> np.ndarray | None:
    """The balls geometry node `g` draws, or None for a kind not bounded."""
    st = nodes.get(g.name)
    if isinstance(st, InstancesState) or getattr(g, "KIND", None) == "instances":
        inner = (getattr(g, "inputs", None) or {}).get("geometry")
        if inner is None or not isinstance(getattr(inner, "name", None), str):
            return None
        copies = st if isinstance(st, InstancesState) else ONE_COPY
        return _geometry(inner, nodes, world, clouds, size, copies)
    return _geometry(g, nodes, world, clouds, size, ONE_COPY)


def _geometry(g: Any, nodes: dict, world: Any, clouds: Any, size: tuple[int, int],
              copies: InstancesState) -> np.ndarray | None:
    st = nodes.get(g.name)
    if isinstance(st, ShapeState):
        reach = shape_reach(st.form, st.depth4)
        pad = _field.PAD_PX / PAN_REF_PX
        if st.screen_strokes:
            own, fixed = reach, pad
        else:
            own, fixed = reach + pad, 0.0
        try:
            off = drawn_offset(st, world, g.name)
        except Exception:  # noqa: BLE001 — a world that cannot say is no offset
            off = None
        return _placed(copies, st, posed_model(st.pose, off), own, fixed,
                       _field.SHAPE_EXTENT, size)
    if isinstance(st, CloudState) or getattr(g, "KIND", None) == "cloud":
        st = st if isinstance(st, CloudState) else CloudState()
        reach = _cloud_reach(g, clouds)
        if reach is None:
            return None
        offset = None
        if world is not None and hasattr(world, "offset"):
            try:
                offset = world.offset(g.name)
            except Exception:  # noqa: BLE001 — a world that cannot say is no offset
                offset = None
        model = posed_model(st.pose, aligned(offset, st.pose.ql))
        return _placed(copies, st, model, reach, max(float(st.size), 0.0) / PAN_REF_PX,
                       _field.SHAPE_EXTENT * max(reach, 1e-3), size)
    return None


def _cloud_reach(g: Any, clouds: Any) -> float | None:
    """The farthest corner of cloud node `g`'s box from its own origin, its
    own units; None for no frame (or an empty one)."""
    source = getattr(clouds, "clouds", clouds)
    role = getattr(g, "role", "")
    if not role or source is None:
        return None
    try:
        frame = source.get(f"cloud:{role}")
    except Exception:  # noqa: BLE001 — a source that raises is a cloud not there
        return None
    if frame is None:
        return None
    if not getattr(frame, "n", len(getattr(frame, "points", ()))):
        return None
    box = getattr(frame, "bounds", None)
    if box is None:
        pts = getattr(frame, "points", None)
        if pts is None or not len(pts):
            return None
        pts = np.asarray(pts, dtype=np.float64)
        box = np.stack([pts.min(axis=0), pts.max(axis=0)])
    box = np.asarray(box, dtype=np.float64).reshape(2, 3)
    corners = np.array([[x, y, z] for x in box[:, 0] for y in box[:, 1] for z in box[:, 2]])
    return float(np.linalg.norm(corners, axis=1).max())


# ---- an instancing node's copies ----

def _placed(copies: InstancesState, place: Any, model: np.ndarray, own: float,
            fixed: float, extent: float, size: tuple[int, int]) -> np.ndarray:
    """The copies' balls in the world: each row of `_rows` (centre on the
    geometry's plane, the copy's largest scale, the motion's reach) through
    `model`; a copy's radius its scale × `own` (the geometry's reach at
    scale 1) plus the motion's reach, × the model's scale, plus `fixed`."""
    xy, k, reach = _rows(copies, place, extent, size)
    if not len(xy):
        return np.zeros((0, 4))
    m = np.asarray(model, dtype=np.float64)
    pts = np.c_[xy, np.zeros(len(xy))]
    out = np.empty((len(xy), 4))
    out[:, :3] = pts @ m[:3, :3].T + m[:3, 3]
    s = float(np.cbrt(abs(np.linalg.det(m[:3, :3]))))
    out[:, 3] = s * (k * own + reach) + fixed
    return out


def _rows(copies: InstancesState, place: Any, extent: float,
          size: tuple[int, int]) -> _Rows:
    """(xy (m, 2), k (m,), reach (m,)): each copy's centre in the geometry's
    own frame (x, y on its plane, y up, `Renderer._copies_of`'s), its
    largest scale over the motion and how far the motion moves it, in the
    geometry's units at scale 1. Cached on what they are made from."""
    n = max(0, int(copies.count))
    layout = int(copies.layout)
    fit = bool(copies.fit)
    amp = float(copies.amplitude) if int(copies.motion) and float(copies.amplitude) > 0 else 0.0
    w, h = (int(size[0]), int(size[1]))
    turn = np.asarray(place.turn(), dtype=np.float64)
    zoom = max(float(place.zoom), 1e-3)
    pan = (float(place.pan[0]), float(place.pan[1]))
    key = (_field.field, n, layout, fit, float(copies.spacing), float(copies.perspective),
           int(copies.motion) if amp else 0, amp,
           tuple(np.round(turn, 12).ravel()) if _field.is_3d(layout) else None,
           (zoom, pan, w, h, float(extent)) if fit else None)
    got = _ROWS.get(key)
    if got is None:
        got = _make_rows(copies, n, layout, fit, amp, turn, zoom, pan, w, h, extent)
        for a in got:
            a.setflags(write=False)
        while len(_ROWS) >= _CACHE_SIZE:
            _ROWS.pop(next(iter(_ROWS)))
        _ROWS[key] = got
    return got


class _Place:
    """A placement for `field.field`: scale, position in px and turn."""

    def __init__(self, zoom: float, pan: tuple[float, float], turn: np.ndarray):
        self.zoom, self.pan, self._turn = zoom, pan, turn

    def turn(self) -> np.ndarray:
        return self._turn


def _make_rows(copies, n, layout, fit, amp, turn, zoom, pan, w, h, extent) -> _Rows:
    empty: _Rows = (np.zeros((0, 2)), np.zeros(0), np.zeros(0))
    if n == 0:
        return empty
    # the default camera's px a unit: a fitted field is laid out through it
    ppu0 = SCALE * min(w, h)
    still = replace(copies, motion=0, phase=0.0)
    place = _Place(zoom, (pan[0] * ppu0, pan[1] * ppu0), turn) if fit else _Place(
        1.0, (0.0, 0.0), turn)
    rows = np.asarray(_field.field(still, w, h, place, extent=extent), dtype=np.float64)
    if not len(rows):
        return empty
    cell0 = _field.CELL * min(w, h)
    m = MOTION_REACH * amp
    k = rows[:, 2].copy()
    reach_px = np.zeros(len(rows))
    extra = None
    if m > 0.0 and (fit or n > 1):
        if not fit and _field.is_3d(layout):
            k, reach_px = _lattice_motion(rows, n, layout, float(copies.spacing),
                                          float(copies.perspective), m, w, h, cell0)
        elif not fit:
            reach_px[:] = m * cell0
        elif layout in _field.SNAPS:
            size = max(1.0, (float(extent) * cell0 + 2.0 * _field.PAD_PX) / cell0)
            room = k * cell0 * max(float(copies.spacing), size) + 2.0 * _field.EDGE_PX
            reach_px[:] = m * room
        else:
            # framed whole: the motion reframes it, every copy's room inside
            # the frame (`field._framed`)
            z = max(zoom, 1.0)
            off = (pan[0] * ppu0, pan[1] * ppu0) if z > 1.0 else (0.0, 0.0)
            half = math.hypot(w / 2.0 - _field.EDGE_PX, h / 2.0 - _field.EDGE_PX) * z
            extra = np.array([[w / 2.0 + off[0], h / 2.0 + off[1], half]])
    xy = np.empty((len(rows), 2))
    xy[:, 0] = (rows[:, 0] - w / 2.0) / ppu0
    xy[:, 1] = -(rows[:, 1] - h / 2.0) / ppu0
    reach = reach_px / ppu0
    if extra is not None:
        xy = np.vstack([xy, [[(extra[0, 0] - w / 2.0) / ppu0, -(extra[0, 1] - h / 2.0) / ppu0]]])
        k = np.r_[k, 0.0]
        reach = np.r_[reach, extra[0, 2] / ppu0]
    if fit:
        # laid out with the scale and position in it: into the geometry's frame
        xy[:, 0] = (xy[:, 0] - pan[0]) / zoom
        xy[:, 1] = (xy[:, 1] + pan[1]) / zoom
        k = k / zoom
        reach = reach / zoom
    return xy, k, reach


def _lattice_motion(rows, n, layout, spacing, persp, m, w, h, cell0):
    """A fit-off lattice's copies under a motion of at most `m` cells: each
    copy's largest scale (its perspective at its depth `m` nearer) and how
    far it can move on screen, px — its turned place moves `m` cells and its
    perspective between those at `m` farther and nearer (`field._field_3d`).
    A row's scale is its perspective (fit off, scale 1), which gives back
    its depth."""
    kp0 = rows[:, 2]
    g = _field.lattice(n, layout)
    radius = float(np.sqrt((g * g).sum(axis=1)).max()) * max(spacing, 0.05) + 0.5
    mag = 1.0 + 1.5 * max(persp, 0.0)
    if mag <= 1.0 + 1e-6:
        return kp0.copy(), np.full(len(rows), m * cell0)
    eye = radius * mag / (mag - 1.0)
    z = eye * (1.0 - 1.0 / np.maximum(kp0, 1e-6))
    hi = _field.perspective(z + m, radius, persp)
    lo = _field.perspective(z - m, radius, persp)
    flat = np.hypot(rows[:, 0] - w / 2.0, rows[:, 1] - h / 2.0) / cell0 / np.maximum(kp0, 1e-6)
    reach = m * hi + flat * np.maximum(hi - kp0, kp0 - lo)
    return np.maximum(hi, kp0), reach * cell0
