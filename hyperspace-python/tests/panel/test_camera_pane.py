"""The camera node's panel: its orbit yaw and pitch are knobs side by side."""

from __future__ import annotations

import math
from contextlib import contextmanager

from imgui_bundle import imgui
from support.ui_shell import _selected_frame, build_rig
from ui_driver import Driver

from hyperspace import graph as G
from hyperspace import ui_graph
from hyperspace.params import Widget
from panel._1 import TALL, WIDE

CAMERA_NODE = "render:camera.1"


def with_camera(loaded_patch) -> None:
    """The loaded patch's frame with camera 1 wired into the scene, landed: the
    deck then holds its `camera.1.*` params and the canvas its node."""
    gs = loaded_patch.graph
    doc = gs.spec.to_json()
    doc["nodes"] = [*doc.get("nodes", []), {"kind": "camera"}]
    doc["wires"] = [*doc.get("wires", []), {"from": "camera.1", "to": "scene.camera"}]
    spec = G.read_graph(doc)
    gs.land(spec, spec.to_json())


@contextmanager
def camera_pane(tmp_path, monkeypatch):
    """The panel with camera 1 selected, its panel in GRAPH's pane beside the
    canvas, driven by mouse and keys."""
    with build_rig(tmp_path) as r:
        r.panel.desk = False
        with_camera(r.loaded_patch)
        imgui.get_io().display_size = imgui.ImVec2(WIDE[0], TALL)
        d = Driver(step=lambda: _selected_frame(r.panel, CAMERA_NODE))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        ui_graph._state(r.panel)["side_w"] = ui_graph.SIDE_W
        d.run(d.wait(4))
        yield r, d


def test_the_camera_pane_draws_yaw_and_pitch_as_side_by_side_knobs(tmp_path, monkeypatch):
    with camera_pane(tmp_path, monkeypatch) as (r, d):
        assert r.reg["camera.1.yaw"].widget is Widget.KNOB
        assert r.reg["camera.1.pitch"].widget is Widget.KNOB
        assert r.reg["camera.1.distance"].widget is not Widget.KNOB
        yx0, yy0, yx1, yy1 = d.rect("camera.1.yaw")
        px0, py0, px1, py1 = d.rect("camera.1.pitch")
        assert yx1 <= px0 and abs(yy0 - py0) < 2          # one row, yaw left of pitch
        assert abs((yx1 - yx0) - (yy1 - yy0)) < 1         # a dial is square
        assert abs((px1 - px0) - (py1 - py0)) < 1
        sx0, _, sx1, _ = d.rect("camera.1.distance")
        assert sx1 - sx0 > 2 * (yx1 - yx0)                # distance stays a slider
        assert sx0 <= yx0 and px1 <= sx1                  # both knobs inside the pane's column


def test_turning_yaw_wraps_and_turning_pitch_stops_at_its_limits(tmp_path, monkeypatch):
    with camera_pane(tmp_path, monkeypatch) as (r, d):
        yaw, pitch = r.reg["camera.1.yaw"], r.reg["camera.1.pitch"]
        yaw.set(math.radians(170))
        d.run(d.wait(2))
        for _ in range(3):
            d.run(d.turn("camera.1.yaw", 60), d.park(), d.wait(2))
            if yaw.base < 0:
                break
        assert -math.pi <= yaw.base < 0                   # past +180° it came round
        for _ in range(8):
            d.run(d.turn("camera.1.pitch", 120), d.park(), d.wait(2))
        assert math.isclose(pitch.base, pitch.hi, abs_tol=1e-6)    # stopped, did not wrap
        for _ in range(16):
            d.run(d.turn("camera.1.pitch", -120), d.park(), d.wait(2))
        assert math.isclose(pitch.base, pitch.lo, abs_tol=1e-6)


def test_the_camera_cells_carry_short_labels_and_the_params_keep_theirs(tmp_path, monkeypatch):
    from hyperspace import ui_camera
    with camera_pane(tmp_path, monkeypatch) as (r, _d):
        assert [ui_camera.short_label(r.panel, f"camera.1.{k}")
                for k in ("yaw", "pitch", "distance", "target.x", "fov")] == [
            "Yaw", "Pitch", "Distance", "Target x", "Field of view"]
        assert r.reg["camera.1.yaw"].label == "Camera 1 yaw"
