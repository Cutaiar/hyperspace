"""The Kinect v2 device (`kinect2.py`): its entry, the resample into the app's
pinhole, the sensor over a stand-in hs_freenect2, the device's cloud and
pictures, its requests, and its place among the kinds. No libfreenect2 and no
hardware; the last test loads the real hs_freenect2 where it has been built."""

from __future__ import annotations

import ctypes as C
import threading
import time

import numpy as np
import pytest

from devices._12 import program
from hyperspace import devices, graph, kinect, kinect2, kinect2spec, kinect2wire, sourcewatch
from hyperspace.kinect import Fault
from hyperspace.media import ids
from hyperspace.surface import Command
from hyperspace.surface import kinects as surface_kinects

W, H = kinect2spec.W, kinect2spec.H
FX, FY, CX, CY = 365.1, 365.1, 258.3, 205.4


def until(fn, s: float = 3.0) -> bool:
    end = time.monotonic() + s
    while time.monotonic() < end:
        if fn():
            return True
        time.sleep(0.005)
    return False


class Shim:
    """hs_f2_* functions over numpy pictures: libfreenect2's own frame (a mirror
    image, `depth` float mm, `ir` and `bgrx`), the calls recorded."""

    def __init__(self, abi=1, opens=True, said=""):
        self.calls: list[tuple] = []
        self.abi, self.opens, self.said = abi, opens, said
        self.depth = np.zeros((H, W), np.float32)
        self.ir = np.zeros((H, W), np.float32)
        self.bgrx = np.zeros((H, W, 4), np.uint8)
        self.waits = 0
        self.gone = False
        self.fresh = 1

    def hs_f2_abi(self):
        return self.abi

    def hs_f2_said(self, buf, n):
        buf.value = self.said.encode()
        return len(self.said)

    def hs_f2_open(self, serial, index, pipeline, color, near, far, bil, edge):
        self.calls.append(("open", serial, index, pipeline, color, round(near, 3), round(far, 3), bil, edge))
        return 1 if self.opens else None

    def hs_f2_info(self, dev, sn, sl, fw, fl, pl, pll):
        sn.value, fw.value, pl.value = b"012345678912", b"2.3.4", b"opencl"
        return 0

    def hs_f2_ir_params(self, dev, out):
        for i, v in enumerate((FX, FY, CX, CY, 0.09, -0.27, 0.09, 0.0, 0.0)):
            out[i] = v
        return 0

    def hs_f2_wait(self, dev, ms, depth, ir, color, full, fresh, seq, stamp):
        time.sleep(0.003)
        if self.gone:
            return -1
        self.waits += 1
        C.memmove(depth, self.depth.ctypes.data, self.depth.nbytes)
        if ir:
            C.memmove(ir, self.ir.ctypes.data, self.ir.nbytes)
        if color:
            C.memmove(color, self.bgrx.ctypes.data, self.bgrx.nbytes)
        fresh._obj.value = self.fresh
        return 1

    ms, gain = 16.6, 1.0           # the last manual setting

    def hs_f2_color_manual(self, dev, ms, gain):
        self.calls.append(("color_manual", ms, gain))
        self.ms, self.gain = ms, gain
        return 0

    def hs_f2_color_exposure_ms(self, dev):
        return self.ms + 13.0      # as the sensor does: not the time sent

    def hs_f2_color_gain(self, dev):
        return self.gain

    def __getattr__(self, name):
        if not name.startswith("hs_f2_"):
            raise AttributeError(name)

        def call(*a):
            self.calls.append((name.removeprefix("hs_f2_"), *a[1:]))
            return 0
        return call

    def named(self, *names):
        return [c for c in self.calls if c[0] in names]


@pytest.fixture()
def shim(monkeypatch):
    s = Shim()
    monkeypatch.setattr(kinect2wire, "_load", lambda: s)
    return s


def lf2_pixel(u: int, v: int) -> tuple[int, int]:
    """The libfreenect2 column and row the centred pixel (u, v) is read from."""
    i = int(kinect2wire.pinhole_map(FX, FY, CX, CY).index[v, u])
    return i % W, i // W


# ---------------------------------------------------------------- the entry

@pytest.mark.parametrize("entry", [
    {"near": 3, "far": 1}, {"near": -1}, {"step": 0}, {"index": True}, {"mirror": 1},
    {"serial": 12}, {"pipeline": "metal"}, {"pipeline": "opengl"}, {"filters": "yes"}, {"colors": 1}])
def test_a_bad_kinect2_entry_is_refused_by_name(entry):
    with pytest.raises(ValueError, match=next(iter(entry))):
        kinect2spec.Options.of(entry)


def test_an_empty_entry_is_the_sensors_working_range_on_the_first_pipeline_that_opens():
    o = kinect2spec.Options.of({})
    assert (o.near, o.far, o.pipeline, o.filters, o.video) == (0.5, 4.5, "auto", True, "off")


def test_a_kinect2_takes_only_its_own_requests_and_clamps_its_sliders():
    check = kinect2spec.check
    assert check("exposure", 500) == (kinect2spec.EXPOSURE_MAX, "")
    assert check("gain", 0) == (kinect2spec.GAIN_MIN, "")
    assert check("compensation", -9) == (-kinect2spec.COMPENSATION, "")
    assert check("led", 2) == (2, "")
    for kind, value in (("tilt", 0), ("ir", 30), ("white_balance", True), ("led", 9), ("video", "rgb")):
        assert check(kind, value)[1], (kind, value)


# ---------------------------------------------------------------- the picture

def test_the_centred_picture_looks_along_the_same_rays_as_libfreenect2s():
    # a pixel of the centred picture and the libfreenect2 pixel it is read from see the
    # same ray, to within half a pixel, mirrored back: libfreenect2's is a mirror image
    for u, v in ((256, 212), (10, 15), (500, 400), (300, 30)):
        c, r = lf2_pixel(u, v)
        x_centred, y_centred = (u - W / 2) / FX, (v - H / 2) / FX
        x_lf2, y_lf2 = (c + 0.5 - CX) / FX, (r + 0.5 - CY) / FY
        assert abs(-x_lf2 - x_centred) <= 0.5 / FX
        assert abs(y_lf2 - y_centred) <= 0.5 / FX


def test_a_pixel_off_libfreenect2s_picture_reads_nothing():
    m = kinect2wire.pinhole_map(FX, FY, 300.0, 250.0)       # well off centre: an edge falls outside
    src = np.full((H, W), 7, np.uint16)
    out = kinect2wire.resample(src, m)
    assert (out == 0).any() and (out[m.index >= 0] == 7).all()
    assert not m.index.flags.writeable


def test_a_four_byte_pixel_moves_whole():
    m = kinect2wire.pinhole_map(FX, FY, CX, CY)
    src = np.zeros((H, W, 4), np.uint8)
    c, r = lf2_pixel(100, 50)
    src[r, c] = (1, 2, 3, 4)
    out = kinect2wire.resample(src, m)
    assert out.shape == (H, W, 4) and out[50, 100].tolist() == [1, 2, 3, 4]


def test_depth_and_infrared_become_the_apps_millimetres_and_grey():
    assert kinect2wire.depth_mm(np.array([0.0, 1999.6, 70000.0])).tolist() == [0, 2000, 65535]
    g = kinect2wire.ir_grey(np.array([0.0, kinect2spec.IR_WHITE / 4, 65535.0]))
    assert g.tolist() == [0, 128, 255]


# ---------------------------------------------------------------- the sensor

def test_the_sensor_opens_as_its_entry_says_and_reads_its_calibration(shim):
    o = kinect2spec.Options.of({"serial": "0123", "colors": True, "pipeline": "cpu", "filters": False,
                                "near": 0.8, "far": 3.0})
    s = kinect2wire.Sensor(o)
    s.open()
    assert shim.named("open") == [("open", b"0123", 0, b"cpu", 1, 0.8, 3.0, 0, 0)]
    assert s.focal == pytest.approx(FX)
    assert "012345678912" in s.model and "opencl" in s.model
    assert s.exposure is None and s.gain == pytest.approx(1.0)   # automatic: no time to show; the gain read back


def test_an_open_and_a_close_take_turns_on_libfreenect2s_one_context(shim):
    """Two sensors' threads never use the shared context at once: a close of one
    while the other enumerates and opens is what crashed in ~hs_f2."""
    held = []
    real_open = shim.hs_f2_open
    shim.hs_f2_open = lambda *a: (held.append(("open", kinect2wire.CONTEXT.locked())), real_open(*a))[1]
    shim.hs_f2_close = lambda dev: held.append(("close", kinect2wire.CONTEXT.locked()))
    s = kinect2wire.Sensor(kinect2spec.Options())
    s.open()
    s.close()
    assert held == [("open", True), ("close", True)] and not kinect2wire.CONTEXT.locked()


def test_a_sensor_that_will_not_open_says_why(monkeypatch):
    for said, words in (("", "no Kinect v2 found"), ("LIBUSB_ERROR_ACCESS", "another app")):
        s = Shim(opens=False, said=said)
        monkeypatch.setattr(kinect2wire, "_load", lambda s=s: s)
        with pytest.raises(Fault, match=words):
            kinect2wire.Sensor(kinect2spec.Options()).open()


def test_a_shim_of_another_abi_is_refused(monkeypatch, tmp_path):
    lib = tmp_path / "libhs_freenect2.so"
    lib.write_bytes(b"")
    monkeypatch.setenv(kinect2wire.SHIM_ENV, str(lib))
    class Other:
        def __getattr__(self, name):
            return lambda *a: 2         # every call answers 2: an hs_f2_abi of 2

    monkeypatch.setattr(kinect2wire.C, "CDLL", lambda n: Other())
    with pytest.raises(Fault, match="ABI 2"):
        kinect2wire._load()


def test_no_shim_anywhere_says_how_to_build_it(monkeypatch):
    monkeypatch.setattr(kinect2wire, "shim_paths", list)
    with pytest.raises(Fault, match="build_freenect2"):
        kinect2wire._load()


def test_a_frame_is_resampled_and_its_video_follows_the_choice(shim):
    c, r = lf2_pixel(300, 200)
    shim.depth[r, c] = 2000.4
    shim.ir[r, c] = kinect2spec.IR_WHITE
    shim.bgrx[r, c] = (10, 20, 30, 0)
    s = kinect2wire.Sensor(kinect2spec.Options(infrared=True))
    s.open()
    depth, grey = s.read()
    assert depth.dtype == np.uint16 and depth.shape == (H, W) and depth[200, 300] == 2000
    assert grey.shape == (H, W) and grey[200, 300] == 255
    assert [c[4] for c in shim.named("open")] == [1]         # the colour stream starts with the sensor
    assert s.apply("video", "color") == ""
    _, rgb = s.read()
    assert rgb.shape == (H, W, 3) and rgb[200, 300].tolist() == [30, 20, 10]
    assert s.apply("video", "ir") == ""
    assert len(shim.named("open")) == 1 and shim.named("close") == []   # a switch opens and closes nothing


def test_the_colour_exposure_waits_for_colour_and_auto_off(shim):
    s = kinect2wire.Sensor(kinect2spec.Options())
    s.open()
    assert "needs the colour stream" in s.apply("exposure", 10.0)
    s.apply("video", "color")
    assert "auto exposure is on" in s.apply("exposure", 10.0)
    assert s.apply("compensation", 1.0) == ""
    assert shim.named("color_auto")[-1][1] == pytest.approx(1.0)
    assert s.apply("auto_exposure", False) == ""
    assert s.apply("exposure", 10.0) == "" and s.apply("gain", 2.0) == ""
    assert shim.named("color_manual")[-1][1:] == pytest.approx((10.0, 2.0))
    assert s.info()["exposure"] == 10000 and s.gain == pytest.approx(2.0)   # the time sent, in µs; the gain read back
    s.apply("auto_exposure", True)
    assert s.info()["exposure"] is None


def test_the_led_is_sent_only_when_asked(shim):
    s = kinect2wire.Sensor(kinect2spec.Options())
    s.open()
    assert shim.named("led") == []
    assert s.apply("led", 2) == ""
    assert shim.named("led") == [("led", 0, 1, kinect2spec.LED_MAX, 0, kinect2wire.BLINK_MS)]
    assert s.info()["led"] == "blink"


def test_a_sensor_that_goes_away_is_a_fault(shim):
    s = kinect2wire.Sensor(kinect2spec.Options())
    s.open()
    shim.gone = True
    with pytest.raises(Fault, match="went away"):
        s.read()


# ---------------------------------------------------------------- the device

def test_the_device_publishes_its_cloud_and_its_pictures_under_its_own_kind(shim):
    c, r = lf2_pixel(256, 212)
    shim.depth[r, c] = 2000.0
    d = kinect2.Kinect2Device("room", {"colors": True}, program("kinect2:#0"))
    d.open()
    try:
        assert until(lambda: (d.poll(0, time.monotonic()), d.cloud)[1] is not None)
        assert d.cloud.n == 1
        assert np.allclose(d.cloud.points[0], (0.0, 0.0, 0.0), atol=1e-3)   # on the axis, at `centre`
        assert set(d.media_sources()) == {"kinect2:room/depth", "kinect2:room/color",
                                         "kinect2:room/people"}
        assert d.sinks == ()
        assert d.telemetry.size == (W, H)
        assert until(lambda: (d.watch(), d.telemetry.focal)[1] == pytest.approx(FX))   # measured while watched
        assert threading.enumerate() and any(t.name == "kinect2-room" for t in threading.enumerate())
    finally:
        d.close()


def test_the_device_refuses_a_360s_request_and_queues_its_own(shim):
    d = kinect2.Kinect2Device("room", {}, program("kinect2:#0"))
    d.open()
    try:
        assert until(lambda: d.telemetry.live)
        assert "not a Kinect v2 request" in d.request("tilt", 5)
        assert d.request("led", 1) == ""
        assert until(lambda: shim.named("led"))
        assert d.place(far=3.0) == "" and d.options.far == 3.0
        assert "near" in d.place(near=5.0)
    finally:
        d.close()


def test_the_control_api_checks_a_request_against_the_devices_own_model(shim):
    d = kinect2.Kinect2Device("room", {}, program("kinect2:#0"))
    regs = devices.DeviceRegistry(devices=[d])
    d.open()
    try:
        assert until(lambda: d.telemetry.live)
        got = surface_kinects.check_command(regs, Command("request", "room", {"kind": "tilt", "value": 3}))
        assert "not a Kinect v2 request" in got.words
        got = surface_kinects.check_command(regs, Command("request", "room", {"kind": "gain", "value": 2}))
        assert callable(got)
    finally:
        d.close()


def test_a_kinect2_is_its_own_kind_and_a_cloud_device():
    assert devices.kind_class("kinect2") is kinect2.Kinect2Device
    assert devices.kind_class("kinect") is kinect.KinectDevice
    assert "kinect2" in graph.CLOUD_DEVICES
    assert "kinect2" in ids.KINDS


# ---------------------------------------------------------------- the real library

@pytest.mark.skipif(not kinect2wire.shim_paths(), reason="hs_freenect2 is not built here (tools/build_freenect2.sh)")
def test_the_built_shim_loads_and_says_no_sensor_is_there():
    lib = kinect2wire._load()
    assert "cpu" in kinect2wire._text(lib.hs_f2_pipelines).split(",")
    if lib.hs_f2_count() == 0:
        with pytest.raises(Fault, match="no Kinect v2"):
            kinect2wire.Sensor(kinect2spec.Options()).open()


def test_a_close_waits_longer_than_libfreenect2_takes_to_close_on_a_mac():
    # libfreenect2's close reboots the sensor on macOS: 4.1-4.3 s measured
    held = next(p for p in sourcewatch.PROGRAMS if p.entry.endswith("kinectsource"))
    assert held.stop_s[0] > 4.3


def test_a_manual_exposure_never_sends_a_gain_past_its_range(shim):
    shim.gain = 6.4                # automatic exposure's gain, read back in a dim room
    s = kinect2wire.Sensor(kinect2spec.Options(colors=True))
    s.open()
    assert s.apply("auto_exposure", False) == ""
    assert shim.named("color_manual")[-1][2] == pytest.approx(kinect2spec.GAIN_MAX)


# ---------------------------------------------------------------- people

def test_the_infrared_is_read_with_the_depth_only_while_the_people_want_it(shim):
    c, r = lf2_pixel(300, 200)
    shim.depth[r, c] = 2000.0
    shim.ir[r, c] = kinect2spec.IR_WHITE
    s = kinect2wire.Sensor(kinect2spec.Options())
    s.open()
    waits = []
    real = shim.hs_f2_wait
    shim.hs_f2_wait = lambda dev, ms, depth, ir, *a: (waits.append(bool(ir)), real(dev, ms, depth, ir, *a))[1]
    _, video = s.read()
    assert waits == [False] and s.ir is None and video is None
    s.ir_wanted = True
    depth, video = s.read()
    assert waits[-1] is True and video is None                 # read, not shown
    assert s.ir.shape == depth.shape and s.ir[200, 300] == 255 and depth[200, 300] == 2000
    s.ir_wanted = False
    s.read()
    assert waits[-1] is False and s.ir is None


def test_the_device_finds_people_on_the_infrared_whatever_video_is_shown():
    d = kinect2.Kinect2Device("room", {})
    s = kinect2wire.Sensor(kinect2spec.Options(colors=True))
    assert d.people_picture(s, None, False) == (None, "") and s.ir_wanted is False
    assert d.people_picture(s, None, True) == (None, kinect2.PEOPLE_IR_STARTING)
    assert s.ir_wanted is True
    s.ir = np.zeros((H, W), np.uint8)
    pic, why = d.people_picture(s, np.zeros((H, W, 3), np.uint8), True)
    assert pic is s.ir and why == ""


class _People:
    """A people tracker's face: asked for or not, and who it has."""

    def __init__(self, ps=()):
        self.people, self.asked = tuple(ps), 0

    def want(self):
        self.asked += 1


class _Fit:
    def __init__(self, body):
        self.body, self.asked = body, 0

    def want(self):
        self.asked += 1


def test_the_body_is_the_first_person_or_the_fit_as_the_asker_says(shim):
    from types import SimpleNamespace as NS
    d = kinect2.Kinect2Device("room", {})
    rig = devices.DeviceRegistry(devices=[d])
    rig.open_all()
    try:
        fitted = NS(state="tracking")
        first = NS(id=2, state="tracking", seen=30)
        d.tracker, d.people_tracker = _Fit(fitted), _People([NS(id=3, state="tracking", seen=30), first])
        assert rig.body("room", "fit") is fitted
        assert (d.tracker.asked, d.people_tracker.asked) == (1, 0)   # the people are never asked
        assert rig.body("room", "people") is first
        assert (d.tracker.asked, d.people_tracker.asked) == (1, 1)   # nor the fit
        assert rig.people("room") == d.people_tracker.people and d.people_tracker.asked == 2
        assert rig.people("nobody") == () and rig.body("nobody") is None
        d.people_tracker = None                                      # a device that finds no people (the 360)
        assert rig.body("room", "people") is fitted
    finally:
        d.tracker = d.people_tracker = None
        rig.close()
