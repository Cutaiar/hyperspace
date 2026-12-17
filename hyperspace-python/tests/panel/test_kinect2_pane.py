"""A Kinect v2's side pane: GRAPH draws it for a ``kinect2`` device node, its
own controls ask through `request` with their value, it has no motor, the
colour exposure follows the video choice, and the shared sections (placement,
radar) work at its picture's size. Over a stand-in device: no hardware."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import (
    devices,
    graphview,
    kinect,
    kinect2spec,
    ui_client,
    ui_graph,
    ui_kinect,
    ui_kinect2,
)

PANE_WINDOW = "kinect2.pane.test"
OPEN = dict.fromkeys(("video", "restart", "reconnect", "led", "auto_exposure"), "")


class Dev:
    """What the pane reads of a Kinect2Device."""

    role, kind = "room2", "kinect2"

    def __init__(self, **tele):
        base = {"live": True, "model": "Kinect v2 012345678912 · firmware 2.3 · opencl",
                "depth_fps": 30.0, "video_fps": 15.0, "frames": 900, "video_frames": 450,
                "points": 40000, "led": "on", "exposure": 16600, "gain": 1.5,
                "flags": {"auto_exposure": False}, "video": "color",
                "can": {**OPEN, "compensation": "auto exposure is off", "exposure": "", "gain": ""},
                "focal": 365.0, "size": (kinect2spec.W, kinect2spec.H),
                "radar": (0,) * 40 + (2000,) * 10 + (0,) * 30}
        self.telemetry = kinect.Telemetry(**{**base, **tele})
        self.status = "connected"
        self.options = kinect2spec.Options()
        self.asked: list[tuple] = []
        self.placed: list[dict] = []

    def request(self, kind, value=None):
        self.asked.append((kind, value))
        return ""

    def place(self, **kw):
        self.placed.append(kw)
        return ""

    def check_request(self, kind, value):
        return kinect2spec.check(kind, value)

    def check_place(self, o, changes):
        return kinect2spec.placed(o, changes)


class Pane:
    """The device node's side pane drawn in a window, a frame at a time."""

    def __init__(self, r, monkeypatch, dev):
        self.r, self.dev = r, dev
        r.api.devices = devices.DeviceRegistry(devices=[dev])     # what a request reaches it through
        r.panel.devices = r.api.devices                            # one list, as the app's
        # the node as the graph read hands it: its `ref` the device's words
        self.shown = graphview.VNode(f"device:{dev.role}", "device", dev.role, ref=graphview.node_ref(dev))
        imgui.get_io().display_size = imgui.ImVec2(ui_graph.SIDE_W + 40, 1840)
        self.d = Driver(step=self.frame)
        self.d.record(monkeypatch.setattr)
        self.d.run(self.d.wait(3))

    def frame(self) -> None:
        r = self.r
        st = ui_graph._state(r.panel)
        ui_client.frame(r.panel)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10, 10))
        imgui.set_next_window_size(imgui.ImVec2(ui_graph.SIDE_W, 1800))
        imgui.begin(PANE_WINDOW, None, imgui.WindowFlags_.no_move)
        ui_graph._side(r.panel, st, st["view"], ("node", self.shown))
        imgui.end()
        imgui.end_frame()


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        imgui.get_io().set_ini_filename("")
        r.panel.desk = False
        ui_graph._state(r.panel)
        frame(r.panel, "graph")
        yield r


def test_a_kinect2_node_gets_its_own_pane_and_a_360s_does_not():
    dev = Dev()
    node = graphview.VNode("device:room2", "device", "room2", ref=dev)
    assert ui_kinect2.is_kinect2_node(node) and not ui_kinect.is_kinect_node(node)


def test_its_controls_ask_through_request_and_it_has_no_motor(rig, monkeypatch):
    dev = Dev()
    p = Pane(rig, monkeypatch, dev)
    d = p.d
    for gone in ("kinect.tilt", "kinect.ir", "kinect.flicker", "kinect.white_balance"):
        with pytest.raises(KeyError, match="no control"):
            d.rect(gone)
    d.run(d.pick("kinect.led", 2))
    d.run(d.click("kinect.video.ir"), d.park())
    d.run(d.enter("kinect.exposure", 20))
    d.run(d.enter("kinect.gain", 3))
    d.run(d.click("kinect.auto_exposure"), d.park())
    d.run(d.click("kinect.restart"), d.park())
    d.run(d.wait(2))
    assert dev.asked == [("led", 2), ("video", "ir"), ("exposure", 20.0), ("gain", 3.0),
                         ("auto_exposure", True), ("restart", None)]


def test_the_colour_exposure_is_shown_only_with_colour_on(rig, monkeypatch):
    dev = Dev(video="ir", can={**OPEN, "auto_exposure": "needs the colour stream"})
    p = Pane(rig, monkeypatch, dev)
    with pytest.raises(KeyError, match="no control"):
        p.d.rect("kinect.exposure")


def test_the_placement_goes_through_place(rig, monkeypatch):
    dev = Dev()
    p = Pane(rig, monkeypatch, dev)
    p.d.run(p.d.enter("kinect.far", 3), p.d.park(), p.d.wait(2))
    assert dev.placed == [{"far": 3.0}]


def test_the_radar_reads_its_columns_across_its_own_picture():
    # 512 pixels in RADAR_COLS columns: the middle column looks straight ahead
    k = ui_kinect._lateral(365.0, False, kinect2spec.W)
    step = kinect2spec.W // kinect.RADAR_COLS
    mid = (kinect2spec.W // 2 - step // 2) // step
    assert abs(k[mid]) <= step / 365.0
    assert k[0] < 0 < k[-1]
