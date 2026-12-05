"""A standalone draw (the shape panel's wireframe) culls a fractal (sorted: its
cells made on the CPU) through the camera it draws with, never a camera of the
look; a pose with no camera given is the current scene's."""

from __future__ import annotations

from hyperspace import fractal, render, shapeframe
from hyperspace.geometry import SHAPES
from hyperspace.view import DEFAULT_CAMERA, SHAPE, CameraState, Orbit, ShapeState, ViewState

FRACTAL = next(i for i in range(len(SHAPES)) if fractal.spec_of(i) is not None)


def _far() -> CameraState:
    cam = CameraState(fov=110.0, orbit=Orbit(distance=40.0))
    cam.aim()
    return cam


def test_a_standalone_draw_culls_the_fractal_through_its_own_camera(ctx, monkeypatch):
    r = render.Renderer(ctx)
    plain = ViewState(nodes={SHAPE: ShapeState(form=FRACTAL, frac_additive=False)})
    live = ViewState(nodes={SHAPE: ShapeState(form=FRACTAL, frac_additive=False), "camera.1": _far()})
    seen = []
    real = shapeframe.frame

    def spy(s, w, h, offset=None, eye=None):
        seen.append(eye)
        return real(s, w, h, offset, eye)

    monkeypatch.setattr(shapeframe, "frame", spy)
    want = r.pose_shape(plain, 128, 128, camera=DEFAULT_CAMERA)
    got = r.pose_shape(live, 128, 128, camera=DEFAULT_CAMERA)
    assert seen == [DEFAULT_CAMERA, DEFAULT_CAMERA]
    assert got.sf.g["m"] == want.sf.g["m"]           # the same cells, whatever camera.1 is
    # with none given, a scene's pass culls through that scene's camera
    with r.scene_pass("scene.2") as sp:
        sp.camera = live.nodes["camera.1"]
        posed = r.pose_shape(live, 128, 128)
    assert seen[-1] is live.nodes["camera.1"]
    assert posed.sf.g["m"] != want.sf.g["m"]           # (it culls other cells)
    # ...and outside any scene's pass, the camera of the scene output 1 shows:
    # with no graph built, none, so the default camera
    r.pose_shape(live, 128, 128)
    assert seen[-1] is DEFAULT_CAMERA
    # and the panel's draw hands its camera to the pose as to the draw
    seen.clear()
    r.draw_scene(live, 64, 64, camera=DEFAULT_CAMERA)
    assert seen == [DEFAULT_CAMERA]
