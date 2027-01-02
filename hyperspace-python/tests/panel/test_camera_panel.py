"""A camera node's panel: its knobs and switches write the camera's params,
and the flight controls and the target are folded until they are wanted."""

from __future__ import annotations

from support.ui_shell import _selected_frame, build_rig, frame
from ui_driver import Driver

from hyperspace.surface import Command

CAMERA = "camera.1"


def test_the_flight_controls_open_with_fly_and_the_target_on_its_header(tmp_path, monkeypatch):
    with build_rig(tmp_path) as r:
        frame(r.panel, "graph")
        assert r.panel.client.send(Command("add_node", "camera", {}))
        frame(r.panel)
        d = Driver(step=lambda: _selected_frame(r.panel, f"render:{CAMERA}"))
        d.record(monkeypatch.setattr)
        d.run(d.wait(2))
        for key in ("yaw", "pitch", "distance", "fov", "fly"):
            assert f"{CAMERA}.{key}" in d.rects
        for key in ("fly.roll", "fly.throttle", "target.x"):
            assert f"{CAMERA}.{key}" not in d.rects
        d.run(d.click(f"{CAMERA}.fly"))
        d.run(d.wait(3))
        assert r.reg[f"{CAMERA}.fly"].value
        for key in ("fly.roll", "fly.throttle", "fly.level", "fly.recall"):
            assert f"{CAMERA}.{key}" in d.rects
        d.run(d.click(f"section.{CAMERA}.aim"))
        d.run(d.wait(3))
        assert f"{CAMERA}.target.x" in d.rects
