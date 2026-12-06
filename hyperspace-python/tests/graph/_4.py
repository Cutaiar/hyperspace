"""Helpers the scene, composite and point-cloud tests of this part share."""

from __future__ import annotations

import numpy as np
from support.cloud_node import registry
from support.outputs import H, W, px, rig, views

from hyperspace import graph as G
from hyperspace.geometry import eye_matrix
from hyperspace.view import CloudState, InstancesState, ViewState, shape_of

# the test shape (10, the 4D shape at the default view) lies inside |z| < 0.98
# in the world: a point nearer than this is in front of all of it
NEAR_Z = 1.1


def with_clouds(sec: dict, roles=("scan",)) -> G.Wiring:
    """Wired section `sec` with a cloud node per role (`cloud.1` the first
    role's device …), each wired into the scene ahead of its other geometry."""
    nodes = [{"kind": "cloud", **({"instance": k} if k > 1 else {}), "device": role}
             for k, role in enumerate(roles, 1)]
    wires = [{"from": f"cloud.{k}", "to": "scene.geometry"} for k in range(1, len(roles) + 1)]
    return G.read_graph({**sec, "nodes": [*sec.get("nodes", []), *nodes],
                         "wires": [*wires, *sec["wires"]]}).wiring()


# the instancing node a test's cloud 1 is copied by (`cloud_view`'s `copies`,
# `copied_cloud`), as the tool names cloud 1's copies
CLOUD_COPIES = "instances.2"


def cloud_view(cloud: dict | None = None, shape: dict | None = None, drawn: bool = False,
               copies: dict | None = None) -> ViewState:
    """A deck with cloud 1 (`cloud`, its state's fields) and the shape's
    state `shape`; the shape drawn only when `drawn` (by default it draws
    nothing — no faces, lines or points: the cloud alone on the ground).
    `copies`: cloud 1's copies' state (`CLOUD_COPIES`, its fields), for a
    renderer wired through it (`copied_cloud`)."""
    s = ViewState()
    if not drawn:
        sh = shape_of(s)
        sh.faces, sh.lines, sh.points = False, False, False
    for k, v in (shape or {}).items():
        setattr(shape_of(s), k, v)
    s.nodes["cloud.1"] = st = CloudState()
    for k, v in (cloud or {}).items():
        setattr(st, k, v)
    if copies is not None:
        s.nodes[CLOUD_COPIES] = InstancesState(**copies)
    return s


def copied_cloud(r) -> None:
    """`r` wired with cloud 1 through its instancing node (`CLOUD_COPIES`)
    into the scene, as the tool puts one."""
    from support.faces_view import copied

    r.wiring = copied(r.wiring, CLOUD_COPIES, "cloud.1")


def clouded(ctx, reg=None, roles=("scan",)):
    """A rig whose wiring draws a cloud node per role."""
    r = rig(ctx, effects=(), hands=False)
    r.wiring = with_clouds(r.frame, roles)
    import _eq  # TEMP-EQ
    from tools.migration import graphmigrate as M  # TEMP-EQ
    _eq.same(G.read_graph(M.thirteen({"graph": M.wired_of(G.Wiring(run=()))}, tuple(roles))[0]["graph"]).wiring(), r.wiring)  # TEMP-EQ
    r.cloud_source = reg
    return r


def cloud_draw(ctx, r, vs, s, reg=None, frames=3, t0=2.0, dt=0.0):
    """`frames` frames: the registry polled at the frame's clock (as the app
    does before drawing), then `draw_outputs`."""
    for k in range(frames):
        now = t0 + k * dt
        if reg is not None:
            reg.poll(1 / 60, now)
        r.draw_outputs(s, W, H, 1.0, vs, t_now=now)
    assert ctx.error == "GL_NO_ERROR"
    return px(ctx, vs[0].target)


def project(points: np.ndarray, scale: float) -> tuple[np.ndarray, np.ndarray]:
    """The shared camera on the CPU: (x, y) in pixels, top row first, and
    the clip w (> 0: in front of the eye)."""
    vp = eye_matrix(W, H)
    q = np.c_[points.astype(np.float64) * scale, np.ones(len(points))]
    c = q @ vp.T
    return np.c_[(c[:, 0] / c[:, 3] + 1) * W / 2, (1 - c[:, 1] / c[:, 3]) * H / 2], c[:, 3]


def lit(pic) -> np.ndarray:
    """The lit pixels' (x, y), as floats."""
    ys, xs = np.nonzero(pic[..., :3].sum(axis=2) > 0)
    return np.c_[xs, ys].astype(np.float64)


__all__ = [
    "NEAR_Z",
    "H",
    "W",
    "cloud_draw",
    "cloud_view",
    "clouded",
    "lit",
    "project",
    "px",
    "registry",
    "rig",
    "views",
    "with_clouds",
]


def wired_renderer(ctx, media=None, pairs=(), nodes=(), instances=None, values=None):
    """A renderer, hands off, whose wiring is the wired frame of exactly
    `pairs` and `nodes`; the section is read back from its own JSON equal."""
    from support.graph_wired import wired

    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.ghost_of("hands.1").state.on = False
    r.media = media
    st = r.fx.state
    if instances:
        st.set_instances(instances)
    for name, v in (values or {}).items():
        st.values[name if "." in name else f"{name}.1"].update(v)
    effects = set(st.specs)
    spec = G.read_graph(wired(*pairs, nodes=nodes), effects=effects)
    assert not spec.notes, spec.notes
    assert G.read_graph(spec.to_json(), effects=effects) == spec
    r.wiring = spec.wiring()
    return r
