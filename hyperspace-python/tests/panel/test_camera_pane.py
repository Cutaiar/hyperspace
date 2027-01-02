"""The camera node's panel: its view is knobs two to a row, inside the pane."""

from __future__ import annotations

import math
from contextlib import contextmanager

import pytest
from imgui_bundle import imgui
from support.ui_shell import _selected_frame, build_rig
from ui_driver import Driver

from hyperspace import graph as G
from hyperspace import ui_camera, ui_client, ui_fields, ui_graph
from hyperspace.params import Widget
from hyperspace.view import orbit_pose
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
        d.run(d.click("section.camera.1.aim"), d.park(), d.wait(4))
        yield r, d


def test_the_camera_pane_draws_its_view_as_knobs_two_to_a_row(tmp_path, monkeypatch):
    with camera_pane(tmp_path, monkeypatch) as (r, d):
        assert r.reg["camera.1.yaw"].widget is Widget.KNOB
        assert r.reg["camera.1.pitch"].widget is Widget.KNOB
        assert r.reg["camera.1.distance"].widget is Widget.KNOB
        assert r.reg["camera.1.fov"].widget is Widget.KNOB
        yx0, yy0, yx1, yy1 = d.rect("camera.1.yaw")
        px0, py0, px1, py1 = d.rect("camera.1.pitch")
        assert yx1 <= px0 and abs(yy0 - py0) < 2          # one row, yaw left of pitch
        assert abs((yx1 - yx0) - (yy1 - yy0)) < 1         # a dial is square
        assert abs((px1 - px0) - (py1 - py0)) < 1
        dx0, dy0, dx1, _ = d.rect("camera.1.distance")
        fx0, fy0, _, _ = d.rect("camera.1.fov")
        assert dx1 <= fx0 and abs(dy0 - fy0) < 2          # the next row, distance left of fov
        assert dy0 >= yy1
        assert abs(dx0 - yx0) < 2 and abs(fx0 - px0) < 2  # in the same two columns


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


def _watch_frames_and_words(monkeypatch):
    """Record each group frame (its rect, the pane's right edge) and each
    word the kit draws as text."""
    frames: list[tuple] = []
    words: list[str] = []
    real_frame, real_text = ui_fields._frame, ui_fields.text

    def frame(dl, x, y, w, h, r, g0, g1):
        win = imgui.get_window_pos().x + imgui.get_window_size().x
        frames.append((x, y, w, h, win))
        real_frame(dl, x, y, w, h, r, g0, g1)

    def text(dl, x, y, h, s, *a):
        words.append(s)
        return real_text(dl, x, y, h, s, *a)

    monkeypatch.setattr(ui_fields, "_frame", frame)
    monkeypatch.setattr(ui_fields, "text", text)
    return frames, words


def test_the_camera_cells_drop_the_nodes_name_and_the_params_keep_theirs(tmp_path, monkeypatch):
    _frames, words = _watch_frames_and_words(monkeypatch)
    with camera_pane(tmp_path, monkeypatch) as (r, _d):
        assert {"Yaw", "Pitch", "Distance", "Target", "Field of view"} <= set(words)
        assert not any(w.startswith("Camera 1 ") for w in words)
        assert r.reg["camera.1.yaw"].label == "Camera 1 yaw"


@pytest.mark.parametrize("width", [ui_graph.SIDE_MIN, ui_graph.SIDE_W])
def test_the_camera_group_is_titled_and_holds_its_controls_inside_the_pane(
        tmp_path, monkeypatch, width):
    frames, words = _watch_frames_and_words(monkeypatch)
    with camera_pane(tmp_path, monkeypatch) as (r, d):
        ui_graph._state(r.panel)["side_w"] = width
        frames.clear()
        words.clear()
        d.run(d.wait(4))
        assert "Camera 1" in words
        x, y, w, h, pane_right = frames[-1]
        assert x + w <= pane_right
        for pid in ("camera.1.fov", "camera.1.distance", "camera.1.yaw", "camera.1.pitch",
                    "camera.1.target.x", "camera.1.target.y", "camera.1.target.z"):
            x0, y0, x1, y1 = d.rect(pid)
            assert x < x0 and x1 < x + w and y < y0 and y1 < y + h, pid


@pytest.mark.parametrize("distance, yaw, pitch, target", [
    (0.0, 0.0, 0.0, (0.0, 0.0, 0.0)),
    (3.5, 0.0, 0.0, (0.0, 0.0, 0.0)),
    (2.0, math.pi / 2, 0.0, (1.0, -2.0, 0.5)),
    (4.0, -2.7, 1.2, (-3.0, 0.25, 7.0)),
    (1.5, 3.1, -1.4, (0.0, 5.0, -1.0)),
])
def test_the_pane_puts_the_camera_where_the_renderers_orbit_does(distance, yaw, pitch, target):
    want = orbit_pose(distance, yaw, pitch, target).position[:3]
    got = ui_camera.orbit_position(distance, yaw, pitch, target)
    assert all(math.isclose(a, b, abs_tol=1e-12) for a, b in zip(got, want, strict=True))


def _where(reg, node: str) -> str:
    v = {k: float(reg[f"{node}.{k}"].value)
         for k in ("distance", "yaw", "pitch", "target.x", "target.y", "target.z")}
    at = orbit_pose(v["distance"], v["yaw"], v["pitch"],
                    (v["target.x"], v["target.y"], v["target.z"])).position
    return f"stands at x {at[0]:+.2f}  y {at[1]:+.2f}  z {at[2]:+.2f}, looking at its target"


def test_the_pose_line_says_where_the_effective_orbit_stands_the_camera(tmp_path, monkeypatch):
    with camera_pane(tmp_path, monkeypatch) as (r, d):
        r.reg["camera.1.yaw"].set(0.6)
        r.reg["camera.1.target.y"].set(1.25)
        d.run(d.wait(2))
        assert ui_camera.pose_line(r.panel, "camera.1") == _where(r.reg, "camera.1")
        distance = r.reg["camera.1.distance"]
        base = distance.base
        distance.modulate(0.1)          # a lane's offset this frame, as the Router writes it
        r.reg.apply()
        ui_client.of(r.panel).frame()
        assert distance.modulated and distance.value != base
        assert ui_camera.pose_line(r.panel, "camera.1") == _where(r.reg, "camera.1")
