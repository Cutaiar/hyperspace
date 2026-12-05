"""A cloud node draws the latest points of the device its entry names, posed
and copied as the shape is, or draws nothing and says why."""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
from support.outputs import H, W, rig, views

from hyperspace import devices
from hyperspace import graph as G
from hyperspace import outputs as O
from hyperspace.field import SHAPE_EXTENT
from hyperspace.geometry import eye_matrix, model_matrix, turn_matrix

from ._4 import CLOUD_COPIES, cloud_draw, cloud_view, clouded, copied_cloud, lit, project, registry

S = O.Switches


def test_the_cloud_draws_its_points_where_the_shared_camera_puts_them(ctx, tmp_path):
    """A recorded cloud device listed: the scene gains the `cloud` node and
    every point of the frame the device published is drawn at its place
    through the eye (the CPU projection), in its own colour — each pixel
    under a point's centre is the colour of one of the points whose dot
    covers it — and the ground far from every point is untouched."""
    reg = registry(tmp_path)
    r = clouded(ctx, reg)
    vs = views(ctx, S())
    s = cloud_view()
    pic = cloud_draw(ctx, r, vs, s, reg)
    assert "cloud.1" in r._graph.nodes
    cloud = reg.clouds["cloud:scan"]
    assert r.stats["clouds"] == {"cloud.1": cloud.n} and cloud.n >= 96
    xy, cw = project(cloud.points, s.nodes["cloud.1"].scale)
    assert (cw > 0).all()
    inside = (xy[:, 0] > 3) & (xy[:, 0] < W - 3) & (xy[:, 1] > 3) & (xy[:, 1] < H - 3)
    assert inside.sum() > 0.9 * cloud.n
    cols = np.rint(np.clip(cloud.colors, 0, 1) * 255).astype(int)
    rad = s.nodes["cloud.1"].size
    checked = 0
    for k in np.flatnonzero(inside)[::7]:
        x, y = int(xy[k, 0]), int(xy[k, 1])
        centre = np.array([x + 0.5, y + 0.5])
        near = np.linalg.norm(xy - centre, axis=1) < rad + 0.75
        got = pic[y, x, :3]
        assert got.sum() > 0, (k, x, y)
        assert np.abs(cols[near] - got).max(axis=1).min() <= 2, (k, got, cols[near])
        checked += 1
    assert checked > 10
    # far from every point (more than a dot and a pixel away): the ground
    yy, xx = np.mgrid[0:H:5, 0:W:5]
    grid = np.c_[xx.ravel() + 0.5, yy.ravel() + 0.5]
    dist = np.min(np.linalg.norm(grid[:, None, :] - xy[None, :, :], axis=2), axis=1)
    far = grid[dist > rad + 2].astype(int)
    assert len(far) > 1000
    assert (pic[far[:, 1], far[:, 0], :3] == 0).all()
    # the colours switched off: every point white x the brightness
    pic2 = cloud_draw(ctx, r, vs, cloud_view({"colors": False, "bright": 0.5}), reg)
    x, y = (int(v) for v in xy[np.flatnonzero(inside)[0]])
    assert np.abs(pic2[y, x, :3] - 128).max() <= 1

    # the cloud's turn is the shape's turntable (yaw, then pitch) and its pan
    # moves it in world units, y down: each point drawn where the CPU's
    # projection of the posed point puts it
    pose = {"yaw": 0.7, "pitch": -0.4, "pan": [0.3, -0.2], "size": 1.0}
    pic = cloud_draw(ctx, r, vs, cloud_view(pose), reg)
    turned = cloud.points.astype(np.float64) @ turn_matrix(0.7, -0.4).T
    xy, _ = project(turned + np.array([0.3, 0.2, 0.0]) / 0.3, 0.3)
    drawn = lit(pic)
    # every point drawn is within a dot of a projected posed point, and the
    # other way round
    d = np.min(np.linalg.norm(drawn[:, None] - (xy[None] - 0.5), axis=2), axis=1)
    assert len(drawn) > 50 and np.percentile(d, 99) < 2.5
    inside = (xy[:, 0] > 2) & (xy[:, 0] < W - 2) & (xy[:, 1] > 2) & (xy[:, 1] < H - 2)
    d2 = np.min(np.linalg.norm(xy[inside][:, None] - 0.5 - drawn[None], axis=2), axis=1)
    assert np.percentile(d2, 99) < 2.5
    assert not (pic == cloud_draw(ctx, r, vs, cloud_view({"size": 1.0}), reg)).all()


def test_the_cloud_is_copied_and_fitted_as_the_shape_is(ctx, tmp_path):
    """An instancing node's copies of the cloud (cloud 1 wired through it,
    `copied_cloud`), at the shape's lattice: two copies draw the points
    twice, one copy at each row's centre and scale, about the cloud's pose; 0
    draws nothing. Fit gives each copy room for the cloud's own reach (its
    turned box), as it gives a shape room for any shape's: the fitted knot's
    every point is on screen, with its dot, where the shape's extent would
    push some off."""
    reg = registry(tmp_path)
    r = clouded(ctx, reg)
    copied_cloud(r)
    vs = views(ctx, S())
    eye = eye_matrix(W, H)
    one = cloud_draw(ctx, r, vs, cloud_view({"size": 1.0}, copies={}), reg)
    assert r.stats["clouds"]["cloud.1"] == reg.clouds["cloud:scan"].n
    two_s = cloud_view({"size": 1.0, "scale": 0.1}, copies={"count": 2})
    two = cloud_draw(ctx, r, vs, two_s, reg)
    n = reg.clouds["cloud:scan"].n
    assert r.stats["clouds"]["cloud.1"] == 2 * n
    st = two_s.nodes["cloud.1"]
    pose = model_matrix(st.zoom, st.pan)
    rows = r._copies_of(two_s.nodes[CLOUD_COPIES], W, H, np.zeros((0, 3)), eye, 1.0, pose, st)
    assert len(rows) == 2 and rows[0][0] != rows[1][0]
    drawn = lit(two)
    for cx, cy, k, _ in rows:          # each copy's points about its own centre, posed
        q = (reg.clouds["cloud:scan"].points.astype(np.float64) * k * st.zoom
             + np.array([cx * st.zoom, cy * st.zoom, 0.0]))
        xy, _ = project(q, 1.0)
        near = np.min(np.linalg.norm(xy[:, None] - 0.5 - drawn[None], axis=2), axis=1)
        assert np.percentile(near, 95) < 2.5
    assert not (one == two).all()
    none = cloud_draw(ctx, r, vs, cloud_view(copies={"count": 0}), reg)
    assert r.stats["clouds"]["cloud.1"] == 0 and not none[..., :3].any()

    s = cloud_view({"size": 1.0}, copies={"fit": True})
    cloud_draw(ctx, r, vs, s, reg)
    st, c = s.nodes["cloud.1"], s.nodes[CLOUD_COPIES]
    pose = model_matrix(st.zoom, st.pan)
    rows = r._copies_of(c, W, H, np.zeros((0, 3)), eye, 1.0, pose, st, 0.0)
    pts = reg.clouds["cloud:scan"].points.astype(np.float64)
    box = np.array([[x, y, z] for x in (pts[:, 0].min(), pts[:, 0].max())
                    for y in (pts[:, 1].min(), pts[:, 1].max())
                    for z in (pts[:, 2].min(), pts[:, 2].max())])
    extent = SHAPE_EXTENT * float(np.linalg.norm(box, axis=1).max())
    (cx, cy, k, _), = r._copies_of(c, W, H, box, eye, 1.0, pose, st, extent)
    # (about the cloud's pose: its scale on the row's centre and scale)
    cx, cy, k = cx * st.zoom, cy * st.zoom, k * st.zoom
    xy, cw = project(pts * k + np.array([cx, cy, 0.0]), 1.0)
    assert (cw > 0).all()
    assert ((xy[:, 0] >= 0) & (xy[:, 0] < W) & (xy[:, 1] >= 0) & (xy[:, 1] < H)).all()
    assert k < rows[0][2] * st.zoom          # smaller than a shape-sized copy's
    assert r.stats["clouds"]["cloud.1"] == reg.clouds["cloud:scan"].n


def test_a_missing_cloud_draws_nothing_raises_nothing_and_says_why(ctx, tmp_path):
    """A `cloud` entry whose file is not there: the node is in the graph
    (the device is listed) and the frame is the frame with no registry,
    byte for byte; a registry with no cloud device adds no node; a source
    whose `clouds` raises draws nothing either. A cloud naming no device or
    one not listed says so."""
    s = cloud_view(shape={"form": 10}, drawn=True)
    want = cloud_draw(ctx, rig(ctx, effects=(), hands=False), views(ctx, S()), s)
    missing = registry(tmp_path, copy=False)
    r = clouded(ctx, missing)
    got = cloud_draw(ctx, r, views(ctx, S()), s, missing)
    assert "cloud.1" in r._graph.nodes and r.stats["clouds"] == {"cloud.1": 0}
    assert "cloud_error" not in r.stats
    assert (got == want).all()

    r2 = clouded(ctx, devices.DeviceRegistry([], devices.Context(home=tmp_path)))
    got2 = cloud_draw(ctx, r2, views(ctx, S()), s)        # (a node whose device is not listed)
    assert r2.stats["clouds"] == {"cloud.1": 0} and (got2 == want).all()
    r4 = rig(ctx, effects=(), hands=False)              # no cloud node: the devices add none
    r4.cloud_source = registry(tmp_path)
    got4 = cloud_draw(ctx, r4, views(ctx, S()), s, r4.cloud_source)
    assert not any(n.KIND == G.CLOUD_KIND for n in r4._graph.order)
    assert (got4 == want).all()

    class Raising:
        def __iter__(self):
            return iter([NS(kind="cloud", role="scan")])

        @property
        def clouds(self):
            raise RuntimeError("the registry is mid-change")

    r3 = clouded(ctx, Raising())
    assert (cloud_draw(ctx, r3, views(ctx, S()), s) == want).all()

    assert G.cloud_said("", None) == G.CLOUD_NO_DEVICE
    devs = [NS(kind="cloud", role="scan")]
    assert G.cloud_said("lidar", devs) == G.CLOUD_NOT_LISTED.format(role="lidar")
    assert G.cloud_said("scan", devs) == G.CLOUD_WAITING.format(role="scan")
