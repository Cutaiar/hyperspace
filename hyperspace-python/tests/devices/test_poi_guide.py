"""The poi's guide (hyperspace/poi_guide.py): the handle, the string and the weight's marker
where they are in the world, drawn over each output that shows the hands, and nothing at all
with the poi or the guide off."""

from types import SimpleNamespace

import numpy as np
import pytest
from support.poi import circle, on, rig
from support.totem import FakePad

from hyperspace import geometry, poi, poi_guide
from hyperspace.render import Renderer
from hyperspace.view import CameraState, Orbit, orbit_pose, shape_of

W, H = 320, 240


def hanging(**dials):
    reg, state, view = rig(**dials)
    pad = FakePad()
    on(reg, state, pad, settle=120)
    return reg, state, view, pad


def project(p, fov=geometry.EYE_FOV, distance=geometry.EYE_DISTANCE):
    """A world point to (column, row) in a W×H picture, rows down."""
    clip = geometry.eye_matrix(W, H, orbit_pose(distance), fov) @ np.array([*p, 1.0])
    ndc = clip[:3] / clip[3]
    return (ndc[0] + 1) / 2 * W, (1 - ndc[1]) / 2 * H


def test_the_guide_shows_only_while_the_poi_hangs():
    reg, state, view = rig()
    assert poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom) is None          # off
    assert poi_guide.rows(None, shape_of(view).pan, shape_of(view).zoom) is None
    state.on = True
    assert poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom) is None          # no home yet
    reg, state, view, _ = hanging()
    assert poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom) is not None
    reg["poi.guide"].set(False)
    assert poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom) is None
    assert not reg["poi.guide"].persist and not reg["poi.guide"].modulatable


def test_the_guide_draws_handle_string_and_weight_where_they_are():
    reg, state, view, pad = hanging()
    circle(reg, state, pad, 1.3)                      # somewhere mid-swing
    spheres, tubes = poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom)
    wrist, tip, weight = (s[:3] for s in spheres)
    assert weight == pytest.approx((shape_of(view).pan[0], -shape_of(view).pan[1], 0.0))  # the shape's centre
    handle, string = tubes
    assert handle[:3] == pytest.approx(wrist) and handle[3:6] == pytest.approx(tip)
    assert string[:3] == pytest.approx(tip) and string[3:6] == pytest.approx(weight)
    home = state.pan_home
    assert tip == pytest.approx(tuple(np.add([home[0], -home[1], 0.0], state.tip())))
    assert spheres[2][4:7] == poi_guide.WEIGHT_COL

    # the handle follows the pan home and the marker grows with the depth zoom
    reg, state, view, pad = hanging(gravity=0.0, drag=0.0)
    reg["shape.1.position.x"].set(1.0)                      # a knob moves home
    state.ball = [0.0, 0.0, 1.0 + poi.HANDLE]         # toward the eye
    state.ball_v = [0.0, 0.0, 0.0]
    for _ in range(2):
        pad.frame()
        poi.step(state, pad, reg, 1 / 60)
    spheres, _ = poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom)
    assert spheres[0][0] == pytest.approx(1.0 + state.wrist[0])       # the wrist at home
    assert spheres[2][3] == pytest.approx(poi_guide.WEIGHT_R * 2 ** poi.DEPTH_OCTAVES,
                                          rel=0.02)

    # the string is bright taut and dim slack
    _, state, view, _ = hanging()
    _, tubes = poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom)
    assert tubes[1][7:10] == poi_guide.TAUT_COL       # hanging: the weight on it
    state.ball = list(np.add(state.tip(), [0.1, -0.1, 0.0]))
    _, tubes = poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom)
    assert tubes[1][7:10] == poi_guide.SLACK_COL


def _frame(ctx, r, view):
    fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4)])
    fbo.use()
    ctx.viewport = (0, 0, W, H)
    r.draw(view, W, H, t_now=1.0)
    out = np.frombuffer(fbo.read(components=4), dtype=np.uint8).reshape(H, W, 4)[::-1].copy()
    fbo.release()
    return out


@pytest.mark.slow
def test_the_renderer_lays_the_guide_over_the_output_and_mutes_it_with_the_hands_switch(ctx):
    _, state, view, _ = hanging()
    r = Renderer(ctx)
    before = _frame(ctx, r, view)                     # no poi handed over: as ever
    r.poi_source = state
    out = _frame(ctx, r, view)
    assert r.poi_guide is not None and r.poi_guide.error == ""
    spheres, _ = poi_guide.rows(state, shape_of(view).pan, shape_of(view).zoom)
    cx, cy = project(spheres[2][:3])
    red = out[int(cy), int(cx)]
    assert red[0] > 150 and red[1] < 90                # the weight's marker, the accent
    tx, ty = project(spheres[1][:3])                  # the handle (end-on at rest)
    assert out[int(ty), int(tx)][:3].astype(int).sum() > 120
    assert not np.array_equal(out[int(ty), int(tx)], before[int(ty), int(tx)])
    far = (5, 5)
    assert np.array_equal(out[far], before[far])       # the rest of the picture untouched
    state.on = False
    assert np.array_equal(_frame(ctx, r, view), before)

    # an output with its hands switch off renders as with no poi
    _, state, view, _ = hanging()
    r = Renderer(ctx)
    r.poi_source = state
    lit = _frame(ctx, r, view)
    r.poi_source = None
    plain = _frame(ctx, r, view)
    r.poi_source = state
    from hyperspace.outputs import Switches
    sw = Switches(hands=False)
    seen = []
    real = r._compose

    def compose(v, *a, **k):
        v.switches = sw
        seen.append(v)
        return real(v, *a, **k)
    r._compose = compose
    muted = _frame(ctx, r, view)
    assert seen and not np.array_equal(lit, plain)
    assert np.array_equal(muted[..., :3], plain[..., :3])


def test_the_renderer_tells_the_poi_what_the_frame_shows():
    """The box is the frame's, through the camera of the scene the main
    output shows (`Renderer.shown_camera`), with nothing drawn and no GL
    touched (the poi's guide switched off)."""
    state = poi.PoiState(on=True, guide=False)
    cam = CameraState(fov=50.0, orbit=Orbit(distance=6.0))
    cam.aim()
    view = SimpleNamespace(nodes={"camera.2": cam})
    host = SimpleNamespace(poi_source=state, poi_guide=None, deck_reg=None, ctx=None,
                           shown_camera=lambda s: s.nodes["camera.2"])
    Renderer._poi_layer(host, view, (1000, 500), None, None)
    assert state.box == poi.box_for(1000, 500, cam)
    assert state.box != poi.DEFAULT_BOX
