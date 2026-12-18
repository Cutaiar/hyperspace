"""The body mask: the polygon a fitted body's joints make on screen, as a
mask (`graph.BodyMaskNode`, `graph.body_polygon`).

The body is the one the device fits to the points of the cloud node wired
into the mask (`DeviceRegistry.body`, read through the renderer's
`cloud_source`); its joints are carried as the cloud is drawn — its turn,
scale and first copy — through the view's eye to the frame's pixels. A
stand-in source holds the cloud and the body here; no tracker runs.
"""

from __future__ import annotations

from types import SimpleNamespace as NS

import numpy as np
from support.graph_resize import FACTORY_FRAME
from support.graph_wired import wired

from hyperspace import devices
from hyperspace import graph as G
from hyperspace.geometry import eye_matrix, turn_matrix
from hyperspace.outputs import OutputDraw, Switches
from hyperspace.view import BODYMASK_QUADS, SHAPE, BodyMaskState, CloudState, ShapeState, ViewState

CLOUD = {"kind": "cloud", "device": "rec"}
BODYMASK = {"kind": "bodymask"}
CUT = {"kind": "cut"}
FLAT = np.eye(4)
SIZE = (96, 64)

# a person's joints in the cloud's own units, hands out and feet apart
JOINTS = {"l_wrist": (-0.6, 0.3, 0.0), "r_wrist": (0.6, 0.3, 0.0),
          "l_ankle": (-0.3, -0.6, 0.0), "r_ankle": (0.3, -0.6, 0.0),
          "l_shoulder": (-0.2, 0.4, 0.0), "r_shoulder": (0.2, 0.4, 0.0),
          "l_hip": (-0.1, 0.0, 0.0), "r_hip": (0.1, 0.0, 0.0), "head": (0.0, 0.7, 0.0)}


def _body(confidence=1.0, joints=JOINTS):
    return NS(joint=lambda n: np.asarray(joints[n], np.float32), confidence=confidence)


class Source:
    """A device registry as the renderer reads one: a cloud device `rec`,
    its latest cloud, and the body fitted to it (asks counted)."""

    def __init__(self, body=None, points=None):
        self.devices = [NS(kind="cloud", role="rec")]
        pts = np.array(list(JOINTS.values()), np.float32) if points is None else points
        self.clouds = {"cloud:rec": devices.PointCloud(pts, 1.0, 0)}
        self._body, self.asked = body, []

    def __iter__(self):
        return iter(self.devices)

    def body(self, role, source="fit"):
        self.asked.append(role)
        self.sources = [*getattr(self, "sources", []), source]
        return self._body


def test_the_polygon_is_the_quads_joints_round_their_centre_through_the_clouds_copy():
    """The four joints of the chosen quad, carried by the cloud's copy (its
    turn, scale and centre) and the eye, in order round their centre; the
    strength is the fit's confidence times the copy's alpha."""
    assert BODYMASK_QUADS[0][0] == "hands and feet" and BodyMaskState().quad == 0
    pts, strength, why = G.body_polygon(_body(0.5), 0, FLAT, np.eye(3), (0, 0, 1, 1), (200, 100))
    assert why == "" and strength == 0.5
    want = {(40.0, 65.0), (160.0, 65.0), (70.0, 20.0), (130.0, 20.0)}
    assert set(map(tuple, pts.round(3).tolist())) == want
    angles = np.arctan2(pts[:, 1] - pts[:, 1].mean(), pts[:, 0] - pts[:, 0].mean())
    assert (np.diff(angles) > 0).all()
    # a half-size copy moved right, the cloud turned half round about y: x flips
    moved = G.body_polygon(_body(), 0, FLAT, turn_matrix(np.pi, 0.0), (0.5, 0.0, 0.5, 0.8),
                           (200, 100))
    assert moved[1] == 0.8
    assert set(map(tuple, moved[0].round(3).tolist())) == {
        (120.0, 57.5), (180.0, 57.5), (135.0, 35.0), (165.0, 35.0)}
    five = G.body_polygon(_body(), 3, FLAT, np.eye(3), (0, 0, 1, 1), (200, 100))[0]
    assert len(five) == 5
    behind = np.eye(4)
    behind[3] = (0.0, 0.0, -1.0, 0.0)
    got = G.body_polygon(_body(), 0, behind, np.eye(3), (0, 0, 1, 1), (10, 10))
    assert got == (None, 0.0, G.BODYMASK_BEHIND)


def _spec(*pairs, nodes=(CLOUD, BODYMASK)):
    spec = G.read_graph(wired(*pairs, *FACTORY_FRAME, nodes=list(nodes)))
    assert not spec.notes, spec.notes
    return spec


OUT = [("cloud.1", "bodymask.1.cloud"), ("bodymask.1", "output.2.image")]


def _renderer(ctx, source, pairs=OUT, nodes=(CLOUD, BODYMASK)):
    from hyperspace.render import Renderer

    r = Renderer(ctx)
    r.wiring = _spec(*pairs, nodes=nodes).wiring()
    r.cloud_source = source
    return r


def _s(**kw):
    return ViewState(nodes={SHAPE: ShapeState(lines=False, points=False, faces=False),
                            "cloud.1": CloudState(),
                            "bodymask.1": BodyMaskState(**kw)})


def _draw(ctx, r, s, frames=2):
    vs = [OutputDraw(Switches(), SIZE, target=ctx.framebuffer(
        color_attachments=[ctx.renderbuffer(SIZE, 4)])) for _ in range(2)]
    for k in range(frames):
        r.draw_outputs(s, *SIZE, 1.0, vs, t_now=2.0 + k / 10)
    assert ctx.error == "GL_NO_ERROR"
    return vs


def _mask(r):
    keys = [k for k in r._frames if isinstance(k, tuple) and k[0] == "bodymask.1#mask"]
    assert len(keys) == 1, keys
    tex = r._frames[keys[0]][0]
    w, h = tex.size
    return np.frombuffer(tex.read(), np.uint8).reshape(h, w).astype(int)   # first row bottom


def _node(r) -> G.BodyMaskNode:
    return next(n for n in r._graph.order if isinstance(n, G.BodyMaskNode))


def test_the_mask_passes_inside_the_bodys_polygon_where_the_cloud_is_drawn(ctx):
    """Wired from a cloud whose device has a body, the mask passes inside
    the polygon its hands and feet make where the shared camera draws the
    cloud (one copy at the cloud's scale), and asks the device for the body
    it follows: the first person found unless set to the fitted skeleton."""
    src = Source(_body())
    r = _renderer(ctx, src)
    _draw(ctx, r, _s(body=1), frames=1)
    assert src.sources[-1] == "fit"
    _draw(ctx, r, _s())
    assert "rec" in src.asked and src.sources[-1] == "people"
    m = _mask(r)
    scale = CloudState().scale
    vp = eye_matrix(*SIZE)
    q = np.array([JOINTS[n] for n in BODYMASK_QUADS[0][1]]) * scale
    c = np.c_[q, np.ones(4)] @ vp.T
    px = (c[:, :2] / c[:, 3:4] + 1) * 0.5 * np.array(SIZE)
    cx, cy = px.mean(axis=0).astype(int)
    assert m[cy, cx] == 255
    lo, hi = px.min(axis=0), px.max(axis=0)
    assert m[: max(int(lo[1]) - 2, 0)].max() == 0 and m[int(hi[1]) + 2:].max() == 0
    assert m[:, : max(int(lo[0]) - 2, 0)].max() == 0 and m[:, int(hi[0]) + 2:].max() == 0
    node = _node(r)
    assert node.refused == "" and node.said.startswith("hands and feet")

    shoulders = _renderer(ctx, Source(_body()))
    _draw(ctx, shoulders, _s(quad=1))
    assert 0 < (_mask(shoulders) > 127).sum() < (m > 127).sum()
    faint = _renderer(ctx, Source(_body(0.5)))
    _draw(ctx, faint, _s())
    assert _mask(faint).max() in (127, 128) and "50%" in _node(faint).said
    inv = _renderer(ctx, Source(_body()))
    _draw(ctx, inv, _s(invert=True))
    assert (_mask(inv) > 127).sum() == SIZE[0] * SIZE[1] - (m > 127).sum()


def test_with_no_body_or_no_cloud_it_passes_nothing_and_says_why(ctx):
    r = _renderer(ctx, Source(None))
    _draw(ctx, r, _s())
    assert _mask(r).max() == 0
    assert _node(r).said == G.BODYMASK_NO_BODY.format(role="rec")
    empty = _renderer(ctx, Source(_body(), points=np.zeros((0, 3), np.float32)))
    _draw(ctx, empty, _s())
    assert _node(empty).said == G.BODYMASK_NO_CLOUD.format(cloud="cloud.1")
    unwired = _renderer(ctx, Source(_body()), pairs=[("bodymask.1", "output.2.image")],
                        nodes=(BODYMASK,))
    _draw(ctx, unwired, _s())
    assert _mask(unwired).max() == 0 and _node(unwired).said == G.BODYMASK_UNWIRED
    none = _renderer(ctx, None)
    _draw(ctx, none, _s(invert=True))
    assert _mask(none).min() == 255                       # inverted: everything passes


def test_a_body_mask_round_trips_and_takes_only_a_cloud():
    spec = _spec(("cloud.1", "bodymask.1.cloud"), ("channel.a", "cut.1.image"),
                 ("bodymask.1", "cut.1.mask"), ("cut.1", "output.2.image"),
                 nodes=(CLOUD, BODYMASK, CUT))
    assert spec.bodymasks == (G.BodyMaskAt(1),)
    assert {"kind": "bodymask"} in spec.to_json()["nodes"]
    assert G.BodyMaskAt(2).to_json() == {"kind": "bodymask", "instance": 2}
    assert G.read_graph(spec.to_json()).bodymasks == spec.bodymasks
    bad = G.read_graph(wired(("hands.1", "bodymask.1.cloud"), ("bodymask.1", "output.2.image"),
                             *FACTORY_FRAME, nodes=[BODYMASK]))
    took = G.BODYMASK_TAKES_CLOUD.format(dst="bodymask.1.cloud")
    assert bad.notes == (f"wire hands.1 → bodymask.1.cloud — {took}",)
    assert not G._PLACE_EFFECT.fullmatch("bodymask")


def test_a_body_missing_some_joints_makes_its_polygon_of_those_found_and_none_under_three():
    """A person from the pose model may lack a joint (a wrist over the
    background): the polygon is made of the joints found, if three are."""
    body = _body()

    class Missing:
        confidence = body.confidence

        def __init__(self, gone):
            self.gone = gone

        def joint(self, name):
            return np.full(3, np.nan) if name in self.gone else body.joint(name)

    whole = G.body_polygon(body, 0, FLAT, np.eye(3), (0, 0, 1, 1), (200, 100))[0]
    one = G.body_polygon(Missing({"l_wrist"}), 0, FLAT, np.eye(3), (0, 0, 1, 1), (200, 100))
    assert one[0] is not None and len(one[0]) == len(whole) - 1 and one[2] == ""
    two = G.body_polygon(Missing({"l_wrist", "r_wrist"}), 0, FLAT, np.eye(3), (0, 0, 1, 1), (200, 100))
    assert two == (None, 0.0, G.BODYMASK_TOO_FEW)
