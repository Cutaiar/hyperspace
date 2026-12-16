"""A flying camera's sandbox (`sandbox.fit`): the ball enclosing everything
the scenes wired to that camera draw — shapes, point clouds and every copy
of an instancing node where the renderer places it — widened by a margin,
never under the floor, and the same whatever the motion's phase."""

from __future__ import annotations

import math
from types import SimpleNamespace as NS

import numpy as np
import pytest

from hyperspace import graph as G
from hyperspace import sandbox as S
from hyperspace.field import NAMES, PAD_PX
from hyperspace.flight import Sphere
from hyperspace.geometry import PAN_REF_PX, posed_model
from hyperspace.render import Renderer
from hyperspace.view import CloudState, InstancesState, ShapeState, ViewState
from hyperspace.world import Pose, World

CAM = "camera.1"
W, H = S.REF_SIZE
FLAT = ("grid", "hex", "ring")
LAYOUTS = (*FLAT, "cubic")


def _graph(*scenes) -> NS:
    """A live graph of `scenes` and every node wired into them."""
    nodes = {}
    for sc in scenes:
        todo = [sc]
        while todo:
            n = todo.pop()
            nodes[n.name] = n
            todo += [i for i in n.inputs.values() if i is not None]
    return NS(nodes=nodes)


def _shape_scene(*names, camera=CAM, scene="scene"):
    return G.Scene(scene, geometries=[G.Shape(n) for n in names], camera=camera)


def _view(**states) -> ViewState:
    v = ViewState()
    v.nodes.update({k.replace("_", "."): s for k, s in states.items()})
    return v


def _copies_rows(copies, st, model, extent=None):
    """The renderer's own copies for `copies` about `st`, the world balls'
    centres (m, 3) and the copies' scales (m,), through `Renderer._copies_of`
    with no cull and the default camera."""
    kw = {} if extent is None else {"extent": extent}
    stub = NS(_field=lambda *a, **k: Renderer._field(None, *a, **k))
    inst = np.asarray(Renderer._copies_of(stub, copies, W, H, np.zeros((0, 3)), None, 1.0,
                                          model, place=st, camera=None, **kw), dtype=np.float64)
    m = np.asarray(model, dtype=np.float64)
    pts = np.c_[inst[:, :2], np.zeros(len(inst))]
    return pts @ m[:3, :3].T + m[:3, 3], inst[:, 2]


def _inside(sphere: Sphere, centres, radii, tol=1e-6) -> bool:
    d = np.linalg.norm(np.asarray(centres) - np.asarray(sphere.centre), axis=1)
    return bool((d + np.asarray(radii) <= sphere.radius + tol).all())


def _shape_reach(st: ShapeState) -> float:
    return S.shape_reach(st.form, st.depth4) + PAD_PX / PAN_REF_PX


# ---- a shape ----

def test_the_default_shape_alone_is_the_floor_about_the_origin():
    v = _view(shape_1=ShapeState())
    got = S.fit(_graph(_shape_scene("shape.1")), v, World(), CAM)
    assert got == Sphere((0.0, 0.0, 0.0), S.FLOOR)
    assert S.shape_reach(3, 2.6) == pytest.approx(2.6 / 2.4)


def test_a_moved_and_scaled_shape_is_centred_on_it_and_grows_with_its_scale():
    st = ShapeState.at(zoom=4.0, pan=(3.0, -2.0))
    st.depth = 1.5
    got = S.fit(_graph(_shape_scene("shape.1")), _view(shape_1=st), None, CAM)
    assert got.centre == pytest.approx((3.0, 2.0, 1.5))
    assert got.radius == pytest.approx(4.0 * _shape_reach(st) * S.MARGIN)


def test_a_shapes_reach_is_its_farthest_vertex_after_the_4d_divide():
    from hyperspace.geometry import geom, project3
    rng = np.random.default_rng(3)
    for form in (0, 3, 7):
        V = np.asarray(geom(form)["V"])
        for d4 in (1.2, 2.6, 6.0):
            far = max(float(np.linalg.norm(project3(V, rng.uniform(-math.pi, math.pi, 6), d4),
                                           axis=1).max()) for _ in range(200))
            assert far <= S.shape_reach(form, d4) + 1e-9


def test_the_worlds_offset_on_a_shape_moves_its_ball():
    w = World()
    w.add("shape.1")
    w.objects["shape.1"].offset = Pose(position=(5.0, 0.0, 0.0))
    v = _view(shape_1=ShapeState.at(zoom=2.0))
    got = S.fit(_graph(_shape_scene("shape.1")), v, w, CAM)
    assert got.centre == pytest.approx((10.0, 0.0, 0.0))


def test_two_shapes_far_apart_are_both_inside_and_the_centre_is_between_them():
    a, b = ShapeState.at(pan=(-20.0, 0.0)), ShapeState.at(zoom=2.0, pan=(20.0, 0.0))
    got = S.fit(_graph(_shape_scene("shape.1", "shape.2")), _view(shape_1=a, shape_2=b),
                None, CAM)
    ra, rb = _shape_reach(a), 2.0 * _shape_reach(b)
    assert _inside(got, [(-20.0, 0.0, 0.0), (20.0, 0.0, 0.0)], [ra, rb])
    assert got.centre[0] == pytest.approx((-20.0 - ra + 20.0 + rb) / 2.0)
    assert got.radius == pytest.approx((40.0 + ra + rb) / 2.0 * S.MARGIN)


# ---- which scenes ----

def test_a_scene_wired_to_another_camera_or_none_is_left_out():
    v = _view(shape_1=ShapeState(), shape_2=ShapeState.at(pan=(50.0, 0.0)))
    g = _graph(_shape_scene("shape.1"),
               _shape_scene("shape.2", camera="camera.2", scene="scene.2"))
    assert S.fit(g, v, None, CAM).centre == (0.0, 0.0, 0.0)
    assert S.fit(g, v, None, "camera.2").centre == pytest.approx((50.0, 0.0, 0.0))
    assert S.fit(g, v, None, "camera.3") is None
    g = _graph(_shape_scene("shape.2", camera=None))
    assert S.fit(g, v, None, CAM) is None


def test_two_scenes_on_one_camera_are_one_union():
    v = _view(shape_1=ShapeState.at(pan=(-10.0, 0.0)), shape_2=ShapeState.at(pan=(10.0, 0.0)))
    g = _graph(_shape_scene("shape.1"), _shape_scene("shape.2", scene="scene.2"))
    got = S.fit(g, v, None, CAM)
    assert got.centre == pytest.approx((0.0, 0.0, 0.0), abs=1e-9)
    assert got.radius == pytest.approx((10.0 + _shape_reach(ShapeState())) * S.MARGIN)


@pytest.mark.parametrize("graph", [NS(nodes={}), NS(), None, NS(nodes={"x": object()})])
def test_no_scene_is_none(graph):
    assert S.fit(graph, _view(shape_1=ShapeState()), None, CAM) is None


def test_absent_data_is_none_never_an_error():
    sc = _shape_scene("shape.9")
    assert S.fit(_graph(sc), _view(), None, CAM) is None            # no state
    assert S.fit(_graph(G.Scene("scene", camera=CAM)), _view(), None, CAM) is None
    assert S.fit(_graph(sc), None, None, CAM) is None               # no view
    cloud = G.PointCloud("cloud.1", "scan")
    sc = G.Scene("scene", geometries=[cloud], camera=CAM)
    assert S.fit(_graph(sc), _view(), None, CAM) is None            # no cloud frame
    assert S.fit(_graph(sc), _view(), None, CAM, clouds={}) is None
    v = _view(shape_1=ShapeState(), instances_1=InstancesState(count=0))
    inst = G.Instances("instances.1", geometry=G.Shape("shape.1"))
    assert S.fit(_graph(G.Scene("scene", geometries=[inst], camera=CAM)), v, None, CAM) is None


def test_a_hands_node_is_left_out():
    hands = G.Hands("hands.1")
    v = _view(shape_1=ShapeState.at(pan=(4.0, 0.0)))
    g = _graph(G.Scene("scene", geometries=[hands, G.Shape("shape.1")], camera=CAM))
    assert S.fit(g, v, None, CAM).centre == pytest.approx((4.0, 0.0, 0.0))
    assert S.fit(_graph(G.Scene("scene", geometries=[hands], camera=CAM)), v, None, CAM) is None


# ---- a point cloud ----

def _cloud(points) -> NS:
    pts = np.asarray(points, dtype=np.float32)
    return NS(points=pts, n=len(pts), bounds=np.stack([pts.min(axis=0), pts.max(axis=0)]))


def test_a_cloud_is_its_boxs_farthest_corner_at_its_scale_plus_a_points_radius():
    cloud = G.PointCloud("cloud.1", "scan")
    st = CloudState()
    st.zoom, st.pan = 0.5, (2.0, 0.0)
    frame = _cloud([[-1.0, -2.0, 0.0], [3.0, 2.0, 1.0]])
    got = S.members(_graph(G.Scene("scene", geometries=[cloud], camera=CAM)),
                    _view(cloud_1=st), None, CAM, clouds={"cloud:scan": frame})
    corner = math.sqrt(9.0 + 4.0 + 1.0)
    assert got[0].tolist() == pytest.approx([2.0, 0.0, 0.0, 0.5 * corner + st.size / PAN_REF_PX])
    assert len(got) == 1
    # the registry itself (its `clouds`) does as well
    again = S.members(_graph(G.Scene("scene", geometries=[cloud], camera=CAM)),
                      _view(cloud_1=st), None, CAM, clouds=NS(clouds={"cloud:scan": frame}))
    assert again.tolist() == got.tolist()


def test_a_clouds_copies_are_where_the_renderer_puts_them():
    cloud = G.PointCloud("cloud.1", "scan")
    inst = G.Instances("instances.1", geometry=cloud)
    st = CloudState()
    copies = InstancesState(count=40, layout=1, spacing=1.5)
    frame = _cloud([[-1.0, -1.0, -1.0], [1.0, 1.0, 1.0]])
    v = _view(cloud_1=st, instances_1=copies)
    got = S.fit(_graph(G.Scene("scene", geometries=[inst], camera=CAM)), v, None, CAM,
                clouds={"cloud:scan": frame})
    centres, k = _copies_rows(copies, st, posed_model(st.pose))
    assert len(centres) == 40
    assert _inside(got, centres, k * st.zoom * math.sqrt(3.0))


# ---- an instancing node ----

def _field(copies: InstancesState, st: ShapeState | None = None):
    st = ShapeState() if st is None else st
    inst = G.Instances("instances.1", geometry=G.Shape("shape.1"))
    v = _view(shape_1=st, instances_1=copies)
    return _graph(G.Scene("scene", geometries=[inst], camera=CAM)), v, st


def _check_every_copy(copies: InstancesState, st: ShapeState | None = None,
                      phases=(0.0,)) -> Sphere:
    g, v, st = _field(copies, st)
    got = S.fit(g, v, None, CAM)
    for ph in phases:
        copies.phase = ph
        assert S.fit(g, v, None, CAM) == got, ph
        centres, k = _copies_rows(copies, st, posed_model(st.pose))
        assert len(centres) == copies.count
        assert _inside(got, centres, k * st.zoom * _shape_reach(st)), ph
    return got


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("count", [1, 2, 7, 50, 300])
def test_every_copy_of_a_still_field_is_inside(layout, count):
    copies = InstancesState(count=count, layout=NAMES.index(layout), spacing=1.0, motion=0)
    _check_every_copy(copies)


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("spacing", [0.4, 2.5])
def test_the_spacing_spreads_the_bound_with_the_copies(layout, spacing):
    copies = InstancesState(count=60, layout=NAMES.index(layout), spacing=spacing)
    got = _check_every_copy(copies)
    wider = _check_every_copy(InstancesState(count=60, layout=NAMES.index(layout),
                                             spacing=spacing * 2))
    assert wider.radius > got.radius


@pytest.mark.parametrize("layout", [*LAYOUTS, "fcc", "hcp", "diamond"])
@pytest.mark.parametrize("fit", [False, True])
@pytest.mark.parametrize("motion", [1, 2, 3])
def test_a_moving_field_is_inside_at_every_phase_and_the_bound_does_not_breathe(layout, fit,
                                                                                 motion):
    copies = InstancesState(count=90, layout=NAMES.index(layout), fit=fit, spacing=1.2,
                            motion=motion, amplitude=0.8, perspective=1.0)
    st = ShapeState.at(zoom=0.7, pan=(1.0, 0.5), yaw=0.4, pitch=0.3)
    _check_every_copy(copies, st, phases=np.linspace(0.0, 40.0, 61))


def test_a_larger_amplitude_gives_a_larger_bound():
    small = _check_every_copy(InstancesState(count=49, motion=1, amplitude=0.1))
    large = _check_every_copy(InstancesState(count=49, motion=1, amplitude=1.5))
    assert large.radius > small.radius


@pytest.mark.parametrize("layout", LAYOUTS)
@pytest.mark.parametrize("zoom", [0.5, 1.0, 2.5])
def test_a_fitted_field_is_inside_whatever_its_scale_and_place(layout, zoom):
    copies = InstancesState(count=37, layout=NAMES.index(layout), fit=True, spacing=1.0)
    st = ShapeState.at(zoom=zoom, pan=(0.6, -0.4))
    got = _check_every_copy(copies, st)
    off = _check_every_copy(InstancesState(count=37, layout=NAMES.index(layout), fit=False,
                                           spacing=1.0), st)
    assert got != off


def test_a_fitted_field_is_laid_out_through_the_default_camera_not_the_one_fitted():
    from hyperspace.view import CameraState
    g, v, _ = _field(InstancesState(count=30, fit=True))
    before = S.fit(g, v, None, CAM)
    cam = CameraState()
    cam.orbit.distance = 2.0
    cam.aim()
    v.nodes[CAM] = cam
    assert S.fit(g, v, None, CAM) == before


def test_the_field_moves_and_scales_with_the_geometrys_pose():
    copies = InstancesState(count=25, layout=0, spacing=1.0)
    home = _check_every_copy(copies)
    st = ShapeState.at(zoom=3.0, pan=(7.0, 2.0))
    st.depth = -4.0
    moved = _check_every_copy(InstancesState(count=25, layout=0, spacing=1.0), st)
    assert moved.centre == pytest.approx((home.centre[0] * 3 + 7.0, home.centre[1] * 3 - 2.0,
                                          -4.0), abs=1e-6)
    assert moved.radius == pytest.approx(home.radius * 3.0)


def test_a_change_of_count_changes_the_bound_at_once():
    g, v, _ = _field(InstancesState(count=9, spacing=1.0))
    first = S.fit(g, v, None, CAM)
    v.nodes["instances.1"].count = 100
    assert S.fit(g, v, None, CAM).radius > first.radius
    v.nodes["instances.1"].count = 9
    assert S.fit(g, v, None, CAM) == first
    for key, value in (("layout", 2), ("spacing", 3.0), ("fit", True), ("perspective", 0.0)):
        v.nodes["instances.1"] = InstancesState(count=40, layout=3)
        base = S.fit(g, v, None, CAM)
        setattr(v.nodes["instances.1"], key, value)
        assert S.fit(g, v, None, CAM) != base, key


def test_the_same_input_gives_the_same_sphere_cached_or_not():
    g, v, _ = _field(InstancesState(count=500, layout=3, motion=2, amplitude=0.5))
    first = S.fit(g, v, None, CAM)
    S._ROWS.clear()
    assert S.fit(g, v, None, CAM) == first
    assert S.fit(g, v, None, CAM) == first


def test_a_full_cubic_field_is_a_cheap_call_once_its_rows_are_cached():
    import time
    g, v, _ = _field(InstancesState(count=4096, layout=3, spacing=1.0, motion=1))
    S.fit(g, v, None, CAM)
    t = time.perf_counter()
    for _ in range(20):
        S.fit(g, v, None, CAM)
    assert (time.perf_counter() - t) / 20 < 0.01


# ---- the enclosing ball ----

def test_the_enclosing_ball_holds_every_member_and_is_never_smaller_than_one():
    rng = np.random.default_rng(7)
    for _ in range(200):
        m = int(rng.integers(1, 30))
        c = rng.normal(0.0, rng.uniform(0.1, 50.0), (m, 3))
        r = rng.uniform(0.0, 10.0, m)
        mid, rad = S.enclose(c, r)
        assert (np.linalg.norm(c - mid, axis=1) + r <= rad + 1e-9).all()
        assert rad >= r.max()
        assert S.enclose(c, r)[1] == rad


def test_random_compositions_are_inside_their_sandbox():
    rng = np.random.default_rng(11)
    for trial in range(40):
        geoms, states = [], {}
        for i in range(int(rng.integers(1, 4))):
            name = f"shape.{i + 1}"
            st = ShapeState.at(zoom=float(rng.uniform(0.2, 3.0)),
                               pan=tuple(rng.uniform(-10.0, 10.0, 2)),
                               yaw=float(rng.uniform(-1, 1)), pitch=float(rng.uniform(-1, 1)))
            st.depth = float(rng.uniform(-5.0, 5.0))
            st.depth4 = float(rng.uniform(1.1, 4.0))
            states[name] = st
            shape = G.Shape(name)
            if rng.random() < 0.6:
                iname = f"instances.{i + 1}"
                states[iname] = InstancesState(
                    count=int(rng.integers(1, 120)), layout=int(rng.integers(0, 9)),
                    fit=bool(rng.random() < 0.3), spacing=float(rng.uniform(0.2, 3.0)),
                    perspective=float(rng.uniform(0, 1)), motion=int(rng.integers(0, 4)),
                    amplitude=float(rng.uniform(0, 1.5)), phase=float(rng.uniform(0, 50)))
                geoms.append(G.Instances(iname, geometry=shape))
            else:
                geoms.append(shape)
        v = ViewState()
        v.nodes.update(states)
        g = _graph(G.Scene("scene", geometries=geoms, camera=CAM))
        got = S.fit(g, v, None, CAM)
        mem = S.members(g, v, None, CAM)
        assert _inside(got, mem[:, :3], mem[:, 3]), trial
        for gnode in geoms:
            if isinstance(gnode, G.Instances):
                st, copies = states[gnode.inputs["geometry"].name], states[gnode.name]
            else:
                st, copies = states[gnode.name], InstancesState()
            centres, k = _copies_rows(copies, st, posed_model(st.pose))
            assert _inside(got, centres, k * st.zoom * _shape_reach(st), tol=1e-4), trial
