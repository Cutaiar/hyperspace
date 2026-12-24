"""A Kinect's side pane: every control asks through `request` with its value, the placement
goes through `place`, a control the device cannot use asks nothing, and the telemetry shows.
Over a stand-in device: no hardware."""

from __future__ import annotations

import pytest
from imgui_bundle import imgui
from support.graph_edit import panel_edit
from support.ui_shell import build_rig, frame
from ui_driver import Driver

from hyperspace import crops, devices, graphview, kinect, ui, ui_client, ui_graph, ui_kinect, undo
from hyperspace import graph as rgraph

# a window of its own: "side" is tests/panel/test_selection.py's, and a layout saved under it (imgui.ini) reaches that test
PANE_WINDOW = "kinect.pane.test"

OPEN = {k: "" for k in ("tilt", "led", "ir", "video", "restart", "reconnect", "auto_exposure",
                        "white_balance", "flicker")}


def radar_profile() -> tuple:
    """A radar profile: a person's width of readings at 2 m, a wall at 4 m, gaps."""
    p = [0] * kinect.RADAR_COLS
    for c in range(30, 42):
        p[c] = 2000
    for c in range(60, 80):
        p[c] = 4000
    p[5] = 9000                                   # past the radar's range
    return tuple(p)


class Dev:
    """What the pane reads of a KinectDevice."""

    role, kind = "room", "kinect"

    def __init__(self, **tele):
        base = {"live": True, "model": "1414", "depth_fps": 30.0, "video_fps": 29.0,
                "frames": 1234, "video_frames": 1200, "restarts": 2, "reconnects": 1,
                "share": 0.93, "nearest": 0.52, "median": 1.84, "points": 61234, "tilt": 1.0,
                "tilt_status": "stopped", "accel": (-0.38, 9.44, 0.2), "led": "green",
                "target": 0.0, "ir": 30, "exposure": 10000, "flags": {"auto_exposure": False},
                "video": "color", "log": "", "said": "", "can": {**OPEN, "exposure": ""}, "focal": 575.0,
                "radar": radar_profile()}
        self.telemetry = kinect.Telemetry(**{**base, **tele})
        self.status = "connected"
        self.options = kinect.Options()
        self.asked: list[tuple] = []
        self.placed: list[dict] = []

    def request(self, kind, value=None):
        self.asked.append((kind, value))
        return ""

    def place(self, **kw):
        self.placed.append(kw)
        return ""


def node(dev) -> graphview.VNode:
    """The device's node as the graph read hands it: its `ref` the device's words."""
    return graphview.VNode(f"device:{dev.role}", "device", dev.role, ref=graphview.node_ref(dev))


class Pane:
    """The side pane of the device's node (or of `shown`) drawn in a window of a width, a
    frame at a time."""

    def __init__(self, r, monkeypatch, dev, width, height=1800, shown=None):
        self.r, self.dev, self.size = r, dev, (width, height)
        r.api.devices = devices.DeviceRegistry(devices=[dev])     # what a request reaches it through
        r.panel.devices = r.api.devices                            # one list, as the app's
        self.shown = shown if shown is not None else node(dev)
        imgui.get_io().display_size = imgui.ImVec2(width + 40, height + 40)
        self.d = Driver(step=self.frame)
        self.d.record(monkeypatch.setattr)
        self.d.run(self.d.wait(3))

    def frame(self) -> None:
        r = self.r
        st = ui_graph._state(r.panel)
        ui_client.frame(r.panel)            # first, as `Panel._draw` runs it: what was sent lands
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(10, 10))
        imgui.set_next_window_size(imgui.ImVec2(*self.size))
        imgui.begin(PANE_WINDOW, None, imgui.WindowFlags_.no_move)
        ui_graph._side(r.panel, st, st["view"], ("node", self.shown))
        imgui.end()
        imgui.end_frame()


@pytest.fixture()
def rig(tmp_path):
    with build_rig(tmp_path) as r:
        imgui.get_io().set_ini_filename("")           # these tests save no layout (imgui.ini)
        r.panel.desk = False
        ui_graph._state(r.panel)               # (made by a frame, below)
        frame(r.panel, "graph")
        yield r


def _said_words(monkeypatch) -> list[str]:
    """Every wrapped line the pane draws from here on."""
    said = []
    real = imgui.text_wrapped
    monkeypatch.setattr(imgui, "text_wrapped", lambda s, *a: (said.append(s), real(s, *a))[1])
    return said


def test_tilt_is_sent_on_release_and_go_and_level_each_once(rig, monkeypatch):
    dev = Dev()
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W)
    d = p.d
    x0, y0, x1, y1 = d.rect("kinect.tilt")
    y = (y0 + y1) / 2
    d.run(d.move("kinect.tilt"), d.press(True))
    for i in range(1, 9):                                    # a drag, a frame at a time
        d.run(d.move((x0 + (x1 - x0) * i / 10, y)))
        assert dev.asked == [], f"sent while dragging, frame {i}"
    d.run(d.press(False))
    d.run(d.wait(2))
    assert [k for k, _ in dev.asked] == ["tilt"]
    _kind, target = dev.asked[0]
    assert -31.0 <= target <= 31.0 and target != 0.0
    d.run(d.enter("kinect.tilt", 12))
    assert dev.asked[-1] == ("tilt", 12.0)
    n = len(dev.asked)
    d.run(d.click("kinect.tilt.go"), d.park())
    assert dev.asked[n:] == [("tilt", 12.0)]
    d.run(d.click("kinect.tilt.level"), d.park())
    assert dev.asked[-1] == ("tilt", 0.0)
    d.run(d.wait(2))
    d.run(d.click("kinect.tilt.go"), d.park())
    assert dev.asked[-1] == ("tilt", 0.0)                    # the level is the target now


def _led_video_and_streams(d, dev):
    d.run(d.pick("kinect.led", 4))                           # blink green
    assert dev.asked[-1] == ("led", 4)
    d.run(d.pick("kinect.led", 5))
    assert dev.asked[-1] == ("led", 6)                       # blink red / yellow: libfreenect's 6
    d.run(d.click("kinect.video.ir"), d.park())
    assert dev.asked[-1] == ("video", "ir")
    d.run(d.click("kinect.video.color"), d.park())           # (it is already colour: not asked)
    assert dev.asked[-1] == ("video", "ir")
    d.run(d.click("kinect.restart"), d.park())
    assert dev.asked[-1] == ("restart", None)
    d.run(d.click("kinect.reconnect"), d.park())
    assert dev.asked[-1] == ("reconnect", None)
    d.run(d.click("kinect.flicker"), d.park())
    assert dev.asked[-1] == ("flicker", True)


def _infrared_and_exposure(d, dev):
    d.run(d.enter("kinect.ir", 42))
    assert dev.asked[-1] == ("ir", 42)
    d.run(d.enter("kinect.exposure", 5000))
    assert dev.asked[-1] == ("exposure", 5000)


def _auto_exposure_first_turns_off(d, dev):
    d.run(d.click("kinect.auto_exposure"), d.park())
    assert dev.asked[-1] == ("auto_exposure", False)


@pytest.mark.parametrize("tele,case", [
    ({}, _led_video_and_streams),
    ({}, _infrared_and_exposure),
    ({"flags": {}, "can": {**OPEN, "exposure": "auto exposure is on"}, "video": "color"},
     _auto_exposure_first_turns_off)],
    ids=["led-video-streams", "ir-exposure", "auto-exposure"])
def test_every_control_asks_through_request_with_its_value(rig, monkeypatch, tele, case):
    dev = Dev(**tele)
    case(Pane(rig, monkeypatch, dev, ui_graph.SIDE_W).d, dev)


def test_a_typed_value_that_is_not_a_number_sends_nothing(rig, monkeypatch):
    dev = Dev()
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W)
    for word in (float("nan"), float("inf"), 1e40):
        p.d.run(p.d.enter("kinect.ir", word), p.d.park())
    p.d.run(p.d.wait(2))
    assert [k for k, v in dev.asked if k == "ir" and not 1 <= v <= 50] == []


def test_drawing_asks_nothing_and_writes_no_param(rig, monkeypatch):
    dev = Dev()
    dev.watched = 0
    dev.watch = lambda: setattr(dev, "watched", dev.watched + 1)
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W)
    assert dev.watched >= 3, "told on each of the first three frames"
    p.d.run(p.d.wait(20))
    assert dev.asked == [] and dev.placed == []


def _a_control_the_device_cannot_use(rig, monkeypatch):
    said = _said_words(monkeypatch)
    why = "the motor would not open (x); the camera runs without it"
    dev = Dev(motor_why=why, tilt=None, tilt_status="", accel=None, flags={},
              video="off", can={**OPEN, "tilt": why, "led": why, "exposure": "needs the colour stream",
                                "auto_exposure": "needs the colour stream",
                                "white_balance": "needs the colour stream",
                                "flicker": "needs the colour stream"})
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_MIN)
    d = p.d
    assert said.count(why) >= 3                              # the tilt's, the LED's, the motor's line
    assert "auto settings: needs the colour stream" in said        # said once, not four times
    assert "exposure time: needs the colour stream" not in said
    n = len(dev.asked)
    d.run(d.click("kinect.tilt.go"), d.click("kinect.tilt.level"), d.click("kinect.flicker"),
          d.park())
    d.run(d.enter("kinect.exposure", 4000))
    assert dev.asked[n:] == []                               # a disabled control asks nothing
    d.run(d.click("kinect.restart"), d.park())               # the streams' own are not the motor's
    assert dev.asked[-1] == ("restart", None)


def _no_sensor(rig, monkeypatch):
    said = _said_words(monkeypatch)
    dev = Dev(live=False, can={})
    dev.status = "lost"
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_MIN)
    p.d.run(p.d.click("kinect.restart"), p.d.click("kinect.reconnect"), p.d.click("kinect.tilt.go"),
            p.d.park())
    assert dev.asked == [] and ui_kinect.NO_SENSOR in said


def _a_setting_a_sink_row_drives(rig, monkeypatch):
    said = _said_words(monkeypatch)
    dev = Dev()
    dev.driven = frozenset({"ir"})
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W)
    assert ui_kinect.DRIVEN in said
    p.d.run(p.d.enter("kinect.ir", 10))
    assert ("ir", 10) not in dev.asked                       # the slider is the route's now
    p.d.run(p.d.enter("kinect.exposure", 5000))
    assert dev.asked[-1] == ("exposure", 5000)               # …and only that one


@pytest.mark.parametrize("case", [_a_control_the_device_cannot_use, _no_sensor,
                                  _a_setting_a_sink_row_drives], ids=lambda f: f.__name__)
def test_a_control_that_cannot_act_asks_nothing(rig, monkeypatch, case):
    case(rig, monkeypatch)


def test_the_placement_is_this_run_only_and_says_so(rig, monkeypatch):
    dev = Dev()
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W)
    d = p.d
    said = _said_words(monkeypatch)
    d.run(d.enter("kinect.far", 3), d.click("kinect.mirror"), d.park())
    assert dev.placed[0] == {"far": 3.0} and dev.placed[-1] == {"mirror": False}
    assert ui_kinect.NOT_SAVED in said
    assert dev.asked == []                                   # a placement is no request


def test_the_telemetry_shows_the_snapshot(rig, monkeypatch):
    shown = []
    real = imgui.text_colored
    monkeypatch.setattr(imgui, "text_colored", lambda c, s: (shown.append(s), real(c, s))[1])
    p = Pane(rig, monkeypatch, Dev(log="usb_claim_interface failed"), ui_graph.SIDE_W)
    p.d.run(p.d.wait(1))
    text = "\n".join(shown)
    for want in ("1414", "0.52", "1.84", "61234", "1.0", "stopped", "1234", "93", "-0.38", "9.44",
                 "0.20"):
        assert want in text, want


def _with_body(dev, state="tracking"):
    """`dev` with a body tracker that has fitted a person (no thread runs)."""
    import numpy as np

    from hyperspace import bodytrack, skeleton

    tr = bodytrack.BodyTracker("room", start=False)
    joints = skeleton.figure(1.75, (0.0, -1.0, -0.5), mirror=True, raise_l=60).astype(np.float32)
    tr.body = skeleton.Body(joints, 0.9, np.full(skeleton.NJ, 0.9, np.float32), 0.012, state, 7,
                            1.0, {"centroids": 0.6, "prediction": 0.4}, 18.0, 1.75, True, 512)
    dev.tracker = tr
    return dev


def test_the_body_section_asks_for_the_body_only_while_on_and_sets_the_fit(rig, monkeypatch):
    """Fit a body: on, the pane asks the tracker each frame; off, it asks
    nothing. A term's weight set on its slider is the fit's (0 turns it
    off), the budget and the height too, and re-seed forgets the person.
    Nothing is asked of the sensor."""
    said = _said_words(monkeypatch)
    dev = _with_body(Dev())
    tr = dev.tracker
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W, height=2600)
    d = p.d
    d.run(d.click("kinect.body.fold"), d.park(), d.wait(1))
    assert not tr.wanted and "not fitting: nothing asks for the body" in said
    d.run(d.click("kinect.body.on"), d.park(), d.wait(2))
    assert tr.wanted
    d.run(d.enter("kinect.body.rest", 0))
    assert tr.fit.weights["rest"] == 0.0
    d.run(d.enter("kinect.body.bones", 250))
    assert tr.fit.weights["bones"] == pytest.approx(250.0)
    d.run(d.enter("kinect.body.iterations", 9))
    assert tr.fit.iterations == 9
    d.run(d.enter("kinect.body.height", 1.8))
    assert tr.fit.height == pytest.approx(1.8)
    d.run(d.click("kinect.body.reseed"), d.park())
    assert tr._forget
    assert dev.asked == [] and dev.placed == []
    assert ui_kinect.BODY_NOT_SAVED in said


def _patch_crop(rig) -> tuple:
    """The crop of the panel's loaded patch's cloud node naming the stand-in Kinect."""
    spec = panel_edit(rig.panel).graph.spec
    return next(c.crop for c in spec.clouds if c.device == Dev.role)


def test_with_no_cloud_naming_the_kinect_the_crop_says_how_to_add_one(rig, monkeypatch):
    said = _said_words(monkeypatch)
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    assert ui_kinect.CROP_NO_CLOUD.format(role=Dev.role) in said
    assert "kinect.crop.add" not in p.d.rects


def test_crop_quads_are_edits_of_the_loaded_patch(rig, monkeypatch):
    """Every crop control lands the patch's cloud node's crop with the one change (an
    undoable edit, saved with the patch); a slider lands when let go; nothing is placed
    on or asked of the device."""
    e = panel_edit(rig.panel)
    assert graphview.render_add(e, "cloud") is None
    assert graphview.set_cloud_device(panel_edit(rig.panel), e.added, Dev.role) is None
    said = _said_words(monkeypatch)
    dev = Dev()
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W, height=2600)
    d = p.d
    assert "kinect.crop.add" in d.rects and "kinect.crop.x" not in d.rects
    d.run(d.click("kinect.crop.add"), d.park(), d.wait(2))
    assert _patch_crop(rig) == (ui_kinect.CROP_NEW,)
    for ident in ("kinect.crop.pick.0", "kinect.crop.on", "kinect.crop.remove", "kinect.crop.view",
                  *(f"kinect.crop.{name}" for name, *_ in ui_kinect.CROP_ROWS)):
        assert ident in d.rects, ident
    d.run(d.enter("kinect.crop.x", 0.5))
    d.run(d.enter("kinect.crop.z", 2.2))
    d.run(d.enter("kinect.crop.yaw", 20))
    d.run(d.enter("kinect.crop.width", 3))
    (q,) = _patch_crop(rig)
    assert q.centre == pytest.approx((0.5, 0.0, 2.2)) and q.yaw == pytest.approx(20.0)
    assert q.width == pytest.approx(3.0) and q.height == 1.0
    d.run(d.click("kinect.crop.add"), d.park(), d.wait(2))
    assert len(_patch_crop(rig)) == 2 and "kinect.crop.pick.1" in d.rects
    d.run(d.click("kinect.crop.on"), d.park(), d.wait(2))            # the new one is the one edited
    assert _patch_crop(rig)[1].on is False and _patch_crop(rig)[0].on is True
    assert ui_kinect.CROP_WHICH.format(cloud=e.added) in said
    d.run(d.click("kinect.crop.pick.0"), d.park(), d.click("kinect.crop.remove"), d.park(), d.wait(2))
    assert len(_patch_crop(rig)) == 1 and _patch_crop(rig)[0].on is False
    assert dev.asked == [] and dev.placed == []


def test_a_crop_the_engine_refuses_is_said_under_the_crop_and_lands_nothing(rig, monkeypatch):
    """A crop while a step is held on the deck waits, refused in the engine's words: the
    pane says them under the crop until the next crop is heard."""
    e = panel_edit(rig.panel)
    assert graphview.render_add(e, "cloud") is None
    assert graphview.set_cloud_device(panel_edit(rig.panel), e.added, Dev.role) is None
    said = _said_words(monkeypatch)
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    u = undo.Undo(rig.reg, rig.router.table)
    undo.install(u)
    try:
        undo.keep_open("a dial held", u)
        p.d.run(p.d.click("kinect.crop.add"), p.d.park(), p.d.wait(2))
    finally:
        undo.install(None)
    assert _patch_crop(rig) == ()
    assert any("the graph's verbs wait until it is let go" in w for w in said[-5:])


def test_the_crop_quads_are_drawn_from_above_and_as_the_sensor_sees_them():
    q = crops.CropQuad((0.5, 0.0, 2.0), 1.0, 1.0)
    (line,) = ui_kinect.crop_footprints((q,), False, 100.0, 200.0, 400.0)
    # from above a square-on quad is a line at its depth, from x 0 to 1 m
    assert [round(x) for x, _ in line] == [200, 300, 300, 200] and {y for _, y in line} == {200.0}
    (mirrored,) = ui_kinect.crop_footprints((q,), True, 100.0, 200.0, 400.0)
    assert [round(x) for x, _ in mirrored] == [200, 100, 100, 200]
    (seen,) = ui_kinect.crop_images((q,), False, kinect.FOCAL, 0.0, 0.0, 640.0, 480.0)
    assert seen is not None
    assert seen[0] == pytest.approx((320.0, 240.0 - 0.5 * kinect.FOCAL / 2.0))       # top-left, in pixels
    (flipped,) = ui_kinect.crop_images((q,), True, kinect.FOCAL, 0.0, 0.0, 640.0, 480.0)
    assert flipped is not None and flipped[0][0] == pytest.approx(320.0) and flipped[1][0] < 320.0
    behind = crops.CropQuad((0.0, 0.0, 0.3), 1.0, 1.0, yaw=80.0)
    assert ui_kinect.crop_images((behind,), False, kinect.FOCAL, 0, 0, 640, 480) == [None]


def test_the_radar_colours_each_reading_by_whether_a_crop_hides_it():
    """With no crop every reading is kept; with one, a column whose nearest reading was
    hidden is a hidden dot there, and what the crop left behind it a kept one."""
    profile = radar_profile()                 # a person at 2 m (columns 30–41), a wall at 4 m
    runs, hidden = ui_kinect.radar_dots(profile, None, 575.0, False, 100.0, 0.0, 500.0)
    assert hidden == [] and sum(map(len, runs)) == 32
    kept = list(profile)
    for c in range(30, 36):
        kept[c] = 0                           # half the person hidden, nothing behind them
    for c in range(60, 70):
        kept[c] = 0                           # half the wall
    runs, hidden = ui_kinect.radar_dots(profile, tuple(kept), 575.0, False, 100.0, 0.0, 500.0)
    assert len(hidden) == 16 and sum(map(len, runs)) == 16
    assert {round(y) for _, y in hidden} == {300, 100}           # at 2 m and at 4 m
    kept[30] = 4000                           # the wall seen behind a hidden reading: both
    runs, hidden = ui_kinect.radar_dots(profile, tuple(kept), 575.0, False, 100.0, 0.0, 500.0)
    assert len(hidden) == 16 and sum(map(len, runs)) == 17


def test_the_radar_draws_the_crop_as_it_draws_near_and_far(rig, monkeypatch):
    """The patch's crop quads are red lines on the radar, as near and far; the hidden
    readings are dots of their own colour."""
    e = panel_edit(rig.panel)
    assert graphview.render_add(e, "cloud") is None
    edit = panel_edit(rig.panel)
    assert graphview.set_cloud_device(edit, e.added, Dev.role) is None
    assert graphview.set_cloud_crop(panel_edit(rig.panel), e.added,
                                    (crops.CropQuad((0.0, 0.0, 2.0), 1.0, 1.0),)) is None
    kept = list(radar_profile())
    for c in range(30, 42):
        kept[c] = 0
    lines, dots = [], []
    real_line, real_dot = imgui.ImDrawList.add_line, imgui.ImDrawList.add_circle_filled
    monkeypatch.setattr(imgui.ImDrawList, "add_line",
                        lambda self, a, b, col, th=1.0: (lines.append((col, th)), real_line(self, a, b, col, th))[1])
    monkeypatch.setattr(imgui.ImDrawList, "add_circle_filled",
                        lambda self, c, r, col, n=0: (dots.append(col), real_dot(self, c, r, col, n))[1])
    Pane(rig, monkeypatch, Dev(radar_kept=tuple(kept)), ui_graph.SIDE_W, height=2600)
    red = ui.u32(ui.RED)
    assert sum(1 for col, th in lines if col == red and th == 1.5) >= 4 + 4    # near, far, 2 edges; 4 quad edges
    assert dots.count(ui.u32(ui_kinect.CROPPED_DOT)) >= 12 and dots.count(ui.u32(ui.TEXT)) >= 20


def test_a_cloud_s_side_pane_picks_its_device(rig, monkeypatch):
    """The point cloud's pane has its device as a select over its params: a pick is the
    node's menu's edit, and none takes the device off again."""
    e = panel_edit(rig.panel)
    assert graphview.render_add(e, "cloud") is None
    name = e.added
    monkeypatch.setattr(rgraph, "cloud_roles", lambda source: (Dev.role,))
    frame(rig.panel, "graph")
    cloud = ui_graph._state(rig.panel)["view"].node(f"render:{name}")
    pane = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600, shown=cloud)
    d = pane.d
    assert ui_graph.CLOUD_DEVICE_KEY in d.rects
    assert graphview.cloud_device(panel_edit(rig.panel), name) == ""
    d.run(d.pick(ui_graph.CLOUD_DEVICE_KEY, 0))
    assert graphview.cloud_device(panel_edit(rig.panel), name) == Dev.role
    frame(rig.panel, "graph")                   # the next read names the device it draws
    pane.shown = ui_graph._state(rig.panel)["view"].node(f"render:{name}")
    assert pane.shown.words.device == Dev.role
    d.run(d.pick(ui_graph.CLOUD_DEVICE_KEY, 1))
    assert graphview.cloud_device(panel_edit(rig.panel), name) == ""


def _tops(d) -> dict[str, float]:
    """Each control's top, by id alone (the driver keeps whole labels too)."""
    return {k: r[1] for k, r in d.rects.items() if "#" not in k}


def test_the_body_fit_is_a_closed_fold_at_the_end_that_moves_nothing_when_opened(rig, monkeypatch):
    """The body fit is a fold below every other control, closed until opened;
    opening it leaves every control above where it was, and fit a body keeps
    asking while the fold is closed again. The 360 has no people fold."""
    dev = _with_body(Dev())
    tr = dev.tracker
    p = Pane(rig, monkeypatch, dev, ui_graph.SIDE_W, height=2600)
    d = p.d
    before = _tops(d)
    assert "kinect.body.on" not in before and "kinect.people.fold" not in before
    fold = before.pop("kinect.body.fold")
    assert before and all(y < fold for y in before.values())
    d.run(d.click("kinect.body.fold"), d.park(), d.wait(1))
    after = _tops(d)
    assert "kinect.body.on" in after
    assert all(after.get(k) == y for k, y in before.items())
    d.run(d.click("kinect.body.on"), d.park(), d.wait(1))
    tr._asked = float("-inf")                                   # forget the asks so far
    d.run(d.click("kinect.body.fold"), d.park(), d.wait(2))
    assert "kinect.body.on" not in d.rects and tr.wanted       # closed, still asked


def _with_quad(rig, quad) -> str:
    """A cloud naming the stand-in Kinect, cropped by `quad`: the cloud's name."""
    e = panel_edit(rig.panel)
    assert graphview.render_add(e, "cloud") is None
    assert graphview.set_cloud_device(panel_edit(rig.panel), e.added, Dev.role) is None
    assert graphview.set_cloud_crop(panel_edit(rig.panel), e.added, (quad,)) is None
    return e.added


def test_a_crop_drag_keeps_what_another_hand_set_on_the_quad_meanwhile(rig, monkeypatch):
    """A slider let go lands its own field over the quad as it stands then,
    not over the quad as it was when the drag began."""
    cloud = _with_quad(rig, crops.CropQuad((0.0, 0.0, 2.0), 1.0, 1.0))
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    d = p.d
    x0, y0, x1, y1 = d.rect("kinect.crop.width")
    y = (y0 + y1) / 2
    d.run(d.move("kinect.crop.width"), d.press(True), d.move((x0 + (x1 - x0) * 0.7, y)))
    other = crops.CropQuad((0.0, 0.0, 2.0), 1.0, 3.0)
    assert graphview.set_cloud_crop(panel_edit(rig.panel), cloud, (other,)) is None
    d.run(d.wait(3), d.press(False), d.wait(3))
    (q,) = _patch_crop(rig)
    assert q.height == 3.0 and q.width != 1.0


def test_an_added_quad_stays_the_one_edited_while_the_old_list_is_still_read(rig, monkeypatch):
    """A panel in its own process may draw the list from before an add for a
    frame or two: the added quad is still the one picked once it is read."""
    _with_quad(rig, crops.CropQuad((0.0, 0.0, 2.0), 1.0, 1.0))
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    d = p.d
    real = ui_client.PanelClient.cloud_crop
    old = real(ui_client.of(rig.panel), Dev.role)
    held = [True]
    monkeypatch.setattr(ui_client.PanelClient, "cloud_crop",
                        lambda self, role: old if held[0] else real(self, role))
    d.run(d.click("kinect.crop.add"), d.park(), d.wait(2))
    held[0] = False
    d.run(d.wait(3), d.click("kinect.crop.on"), d.park(), d.wait(3))
    assert [q.on for q in _patch_crop(rig)] == [True, False]


def test_the_crop_says_nothing_of_clouds_until_the_engine_has_answered(rig, monkeypatch):
    said = _said_words(monkeypatch)
    monkeypatch.setattr(ui_client.PanelClient, "cloud_crop", lambda self, role: {})
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    assert ui_kinect.CROP_NO_CLOUD.format(role=Dev.role) not in said
    assert "kinect.crop.add" not in p.d.rects


def test_the_pane_draws_over_the_view_state_a_hot_reload_left_it(rig, monkeypatch):
    """The pane's view state outlives a reload of its module, with whatever
    keys it was made with."""
    _with_quad(rig, crops.CropQuad((0.0, 0.0, 2.0), 1.0, 1.0))
    ui_kinect._state(rig.panel, Dev.role).clear()
    ui_kinect._state(rig.panel, Dev.role).update(
        tilt=None, ir=None, exposure=None, held=set(), body=False, crop=0,
        crop_drag=(crops.CropQuad((0.0, 0.0, 2.0), 2.0, 1.0),))
    p = Pane(rig, monkeypatch, Dev(), ui_graph.SIDE_W, height=2600)
    p.d.run(p.d.enter("kinect.crop.height", 2), p.d.wait(2))
    (q,) = _patch_crop(rig)
    assert q.height == 2.0 and q.width == 1.0
