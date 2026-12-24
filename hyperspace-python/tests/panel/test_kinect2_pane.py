"""A Kinect v2's side pane: GRAPH draws it for a ``kinect2`` device node, its
own controls ask through `request` with their value, it has no motor, the
colour exposure follows the video choice, the shared sections (placement,
radar) work at its picture's size, and the body fit and the people are closed
folds at the end. Over a stand-in device: no hardware."""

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

    def __init__(self, r, monkeypatch, dev, height=1800):
        self.r, self.dev, self.height = r, dev, height
        r.api.devices = devices.DeviceRegistry(devices=[dev])     # what a request reaches it through
        r.panel.devices = r.api.devices                            # one list, as the app's
        # the node as the graph read hands it: its `ref` the device's words
        self.shown = graphview.VNode(f"device:{dev.role}", "device", dev.role, ref=graphview.node_ref(dev))
        imgui.get_io().display_size = imgui.ImVec2(ui_graph.SIDE_W + 40, height + 40)
        self.d = Driver(step=self.frame)
        self.d.record(monkeypatch.setattr)
        self.d.run(self.d.wait(3))

    def frame(self) -> None:
        r = self.r
        st = ui_graph._state(r.panel)
        ui_client.frame(r.panel)
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10, 10))
        imgui.set_next_window_size(imgui.ImVec2(ui_graph.SIDE_W, self.height))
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


def _with_trackers(dev):
    """`dev` with a body tracker that has fitted nobody and a people tracker
    that has found two people (no thread runs)."""
    import numpy as np

    from hyperspace import bodytrack, people, peopletrack, skeleton

    dev.tracker = bodytrack.BodyTracker("room2", start=False)
    pt = peopletrack.PeopleTracker("room2", backend=lambda: "unused", start=False)
    joints = skeleton.figure(1.75, (0.0, -1.0, -0.5), mirror=True).astype(np.float32)
    pix = np.zeros((people.NP, 2), np.float32)
    unseen = joints + np.float32(1.0)
    unseen[0] = np.nan                                  # a joint never seen
    pt.people = (people.Person(1, joints, np.full(skeleton.NJ, 0.8, np.float32), 0.8, "tracking",
                               7, 1.0, 30, pix, True),
                 people.Person(4, unseen, np.zeros(skeleton.NJ, np.float32), 0.3,
                               "coasting", 7, 1.0, 12, pix, True))
    pt.found, pt.ms, pt.device = 2, 6.4, "Neural Engine"
    dev.people_tracker = pt
    return dev


def _said_words(monkeypatch) -> list[str]:
    said = []
    real = imgui.text_wrapped
    monkeypatch.setattr(imgui, "text_wrapped", lambda s, *a: (said.append(s), real(s, *a))[1])
    return said


def test_the_body_fit_and_the_people_are_closed_folds_at_the_end_that_move_nothing(rig, monkeypatch):
    """The body fit's fold and then the people's sit below every other
    control, closed until opened; opening either leaves every control above
    it where it was."""
    p = Pane(rig, monkeypatch, _with_trackers(Dev()), height=3600)     # no scrollbar to narrow the radar
    d = p.d
    tops = {k: r[1] for k, r in d.rects.items() if "#" not in k}     # by id alone
    assert "kinect.body.on" not in tops and "kinect.people.on" not in tops
    body, people = tops.pop("kinect.body.fold"), tops.pop("kinect.people.fold")
    assert tops and all(y < body for y in tops.values()) and body < people
    d.run(d.click("kinect.people.fold"), d.park(), d.wait(1))
    assert "kinect.people.on" in d.rects
    assert d.rects["kinect.body.fold"][1] == body
    assert all(d.rects.get(k, (0, None))[1] == y for k, y in tops.items())
    d.run(d.click("kinect.body.fold"), d.park(), d.wait(1))
    assert "kinect.body.on" in d.rects
    assert all(d.rects.get(k, (0, None))[1] == y for k, y in tops.items())


def test_the_people_fold_asks_only_while_on_and_keeps_its_settings(
        rig, monkeypatch):
    """Find people: on, the pane asks the tracker each frame, the fold open
    or closed; off, it asks nothing. Each person is listed by number; the
    most kept is the tracker's, and forget starts the numbers again.
    Nothing is asked of the sensor. Which body a body mask follows is not
    the pane's."""
    said = _said_words(monkeypatch)
    shown = []
    real = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (shown.append(s), real(c, s))[1])
    dev = _with_trackers(Dev())
    pt = dev.people_tracker
    p = Pane(rig, monkeypatch, dev, height=2600)
    d = p.d
    d.run(d.click("kinect.people.fold"), d.park(), d.wait(1))
    assert not pt.wanted and "not finding: nothing asks for the people" in said
    d.run(d.click("kinect.people.on"), d.park(), d.wait(2))
    assert pt.wanted
    text = "\n".join(shown)
    assert "#1" in text and "#4" in text and "coasting" in text and "Neural Engine" in text
    assert "15 joints" in text and "14 joints" in text
    d.run(d.enter("kinect.people.max", 3))
    assert pt.settings.max_people == 3
    d.run(d.click("kinect.people.reset"), d.park())
    assert pt._forget
    assert dev.asked == [] and dev.placed == []
    assert ui_kinect2.PEOPLE_NOT_SAVED in said
    pt._asked = float("-inf")                                   # forget the asks so far
    d.run(d.click("kinect.people.fold"), d.park(), d.wait(2))
    assert "kinect.people.on" not in d.rects and pt.wanted       # closed, still asked


def test_the_people_fold_cuts_by_depth_at_the_clouds_far_until_moved(rig, monkeypatch):
    """Cut by depth is on; its far is the cloud's until the field moves it,
    and cloud's far gives it back. Off, the far is not shown. Nothing is
    asked of the sensor."""
    dev = _with_trackers(Dev())
    dev.options = kinect2spec.Options(far=3.2)
    s = dev.people_tracker.settings
    p = Pane(rig, monkeypatch, dev, height=2600)
    d = p.d
    d.run(d.click("kinect.people.fold"), d.park(), d.wait(1))
    assert s.cut and s.cut_far is None
    assert "kinect.people.cut_far" in d.rects and "kinect.people.cut_far_reset" not in d.rects
    d.run(d.enter("kinect.people.cut_far", 2.5))
    assert s.cut_far == pytest.approx(2.5)
    d.run(d.park(), d.wait(1))
    d.run(d.click("kinect.people.cut_far_reset"), d.park(), d.wait(1))
    assert s.cut_far is None
    d.run(d.click("kinect.people.cut"), d.park(), d.wait(1))
    assert not s.cut and "kinect.people.cut_far" not in d.rects
    assert dev.asked == [] and dev.placed == []
