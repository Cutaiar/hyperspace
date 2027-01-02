"""Nothing moves the Kinect by itself: a request is checked and clamped, queued, and
served on the device's own thread; a sink row asks only when its reading moves. Over a
stand-in sensor and a stand-in libfreenect: no hardware, no libfreenect."""

from __future__ import annotations

import threading
import time

import pytest

from devices._12 import (
    MOVES,
    Lib,
    O,
    Reg,
    Steered,
    device,
    live,
    sink_device,
    sink_row,
    until,
)
from hyperspace import kinect, kinectspec, kinectwire


@pytest.fixture()
def lib(monkeypatch):
    lib = Lib()
    monkeypatch.setattr(kinectwire, "_load", lambda: lib)
    monkeypatch.setattr(kinectwire, "usb_cameras", lambda: [267])
    return lib


def test_nothing_is_sent_that_was_not_asked(lib):
    # opening reads the motor and the camera and moves nothing
    s = kinectwire.Sensor(O())
    s.open()
    assert lib.named(*MOVES) == []
    assert lib.subs == 0x03                       # camera and motor; never the audio (0x04)
    i = s.info()
    assert i["model"] == "1414" and i["motor_why"] == ""
    assert i["tilt"] == 1.0 and i["tilt_status"] == "stopped"
    assert i["accel"] == (-0.38, 9.44, 0.2)
    assert i["ir"] == 30 and i["exposure"] == 10000
    assert lib.named("start_depth") and not lib.named("start_video")

    # opening, streaming and polling the motor make no request
    s = Steered()
    d = device(s)
    d.open()
    try:
        live(d)
        assert until(lambda: s.polled > 2)
        time.sleep(0.1)
    finally:
        d.close()
    assert s.applied == []

    # no sink row, no request, and the pane keeps the hand on it
    d, s = sink_device()
    d.open()
    try:
        live(d)
        d.send(Reg(), None)
        time.sleep(0.05)
        assert s.applied == [] and d.driven == frozenset()
    finally:
        d.close()


def test_the_motor_is_only_a_1414s_and_only_read_slowly(monkeypatch, lib):
    # the motor part is selected only for a 1414: a camera whose bcdDevice is not 267 would
    # claim the audio interface to move the motor, and the audio is never opened
    for bcd, subs, why in ((267, 0x03, ""), (272, 0x02, "audio interface"), (None, 0x02, "could not be read")):
        lib.calls.clear()
        monkeypatch.setattr(kinectwire, "usb_cameras", lambda bcd=bcd: [] if bcd is None else [bcd])
        s = kinectwire.Sensor(O())
        s.open()
        assert [c[2] for c in lib.named("select_subdevices")] == [subs], bcd
        assert (why in s.motor_why) if why else s.motor_why == "", (bcd, s.motor_why)
        assert not any(c[2] & 0x04 for c in lib.named("select_subdevices"))     # never the audio bit
        assert "motor" in s.can()["tilt"] or not why                            # and the tilt says so

    # the motor is polled slowly and only read
    lib.calls.clear()
    monkeypatch.setattr(kinectwire, "usb_cameras", lambda: [267])
    s = kinectwire.Sensor(O())
    s.open()
    n = len(lib.named("update_tilt_state"))
    t = time.monotonic()
    s.poll(t + 0.01)                              # too soon
    assert len(lib.named("update_tilt_state")) == n
    s.poll(t + kinectwire.TILT_POLL_S + 0.01)
    assert len(lib.named("update_tilt_state")) == n + 1
    lib.status, lib.tilt = 4, 12.0
    s.poll(t + 2 * kinectwire.TILT_POLL_S + 0.1)
    assert s.info()["tilt_status"] == "moving" and s.info()["tilt"] == 12.0
    assert lib.named(*MOVES) == []


CLAMPS = [("tilt", 99, 31.0), ("tilt", -99, -31.0), ("tilt", 4.5, 4.5),
          ("ir", 0, 1), ("ir", 80, 50), ("ir", 29.6, 30), ("exposure", 5, 100), ("exposure", 1e9, 33333)]


def test_a_request_is_checked_and_clamped_before_it_is_queued(lib):
    s = Steered()
    d = device(s)
    assert d.request("tilt", 5) == "no Kinect is connected"        # not open
    d.open()
    try:
        live(d)
        assert "not a number" in d.request("tilt", "up")
        assert "not a number" in d.request("tilt", float("nan"))
        assert "not one of" in d.request("led", 5)                   # 5 is no LED colour
        assert "not off, color, ir" in d.request("video", "uv").replace("or ", "")
        assert "not on or off" in d.request("flicker", 1)
        assert "not a Kinect request" in d.request("yaw", 3)
        time.sleep(0.05)
    finally:
        d.close()
    assert s.applied == []
    assert d.request("tilt", 1) == "no Kinect is connected"        # closed

    # a drag that overshoots lands on the edge
    for kind, value, got in CLAMPS:
        assert kinect.check(kind, value) == (got, ""), (kind, value)

    # a tilt is clamped and sent only when asked
    s = kinectwire.Sensor(O())
    s.open()
    assert s.apply("tilt", 99) == ""
    assert lib.named("set_tilt_degs")[-1][2] == 31.0 and s.info()["target"] == 31.0
    assert s.apply("tilt", -3.5) == ""
    assert [c[2] for c in lib.named("set_tilt_degs")] == [31.0, -3.5]
    s.poll(time.monotonic() + 5)
    assert len(lib.named("set_tilt_degs")) == 2
    lib._set_tilt_degs = lambda dev, deg: -1
    assert "libfreenect said -1" in s.apply("tilt", 1)
    assert s.info()["target"] == -3.5               # a refused one is not the target

    # the LED has six colours and five is not one
    lib._set_tilt_degs = lambda dev, deg: 0
    sent = []
    for name, code in kinectspec.LEDS:
        assert s.apply("led", code) == ""
        sent.append((s.info()["led"], lib.named("set_led")[-1][2]))
    assert sent == [("off", 0), ("green", 1), ("red", 2), ("yellow", 3), ("blink green", 4),
                    ("blink red / yellow", 6)]


def test_requests_are_served_on_the_devices_thread_in_order():
    s = Steered()
    d = device(s)
    d.open()
    try:
        live(d)
        for kind, v in (("tilt", 10.0), ("led", 3), ("ir", 20), ("video", "ir")):
            assert d.request(kind, v) == ""
        assert until(lambda: len(s.applied) == 4)
    finally:
        d.close()
    assert [(k, v) for _, k, v in s.applied] == [("tilt", 10.0), ("led", 3), ("ir", 20), ("video", "ir")]
    assert {n for n, _, _ in s.applied} == {"kinect-room"}
    assert threading.current_thread().name not in {n for n, _, _ in s.applied}


@pytest.mark.slow
def test_waiting_requests_are_dropped_when_the_sensor_goes_or_the_device_closes(monkeypatch):
    # a reconnect does not send what was waiting to the next sensor
    monkeypatch.setattr(kinect, "RETRY_S", 0.05)
    first = Steered(fault=kinect.Fault("reconnecting, as asked"))
    second = Steered()
    d = device(first, second)
    d.open()
    try:
        live(d)
        d.request("reconnect")
        d.request("tilt", 20.0)
        d.request("led", 2)
        assert until(lambda: first.closed.is_set())
        assert until(lambda: d.telemetry.live and second.polled > 0)
        time.sleep(0.1)
        assert d.telemetry.reconnects == 1
    finally:
        d.close()
    assert [k for _, k, _ in first.applied] == ["reconnect"]
    assert second.applied == []

    # a close with requests waiting drops them
    gate = threading.Event()
    s = Steered(gate=gate)
    d = device(s)
    d.open()
    live(d)
    d.request("tilt", 1.0)
    assert s.entered.wait(2)                       # the thread is inside the first, held
    for k in (2.0, 3.0, 4.0):
        assert d.request("tilt", k) == ""
    closer = threading.Thread(target=d.close)
    closer.start()
    assert until(lambda: d._stop.is_set())
    gate.set()
    closer.join(5)
    assert not closer.is_alive() and s.closed.is_set()
    assert [v for _, _, v in s.applied] == [1.0]   # the others were never sent
    assert d.request("tilt", 5.0) == "no Kinect is connected"

    # a failed request is said and the stream goes on
    s = Steered(fail={"led"})
    d = device(s)
    d.open()
    try:
        live(d)
        d.request("led", 1)
        assert until(lambda: "led: libfreenect said -1" in d.telemetry.said)
        d.request("tilt", 3)
        assert until(lambda: d.telemetry.said == "sent tilt 3.0")
        n = d.telemetry.frames
        assert until(lambda: d.telemetry.frames > n) and d.status == "connected"
    finally:
        d.close()


def test_a_motor_or_call_that_is_missing_costs_the_camera_nothing(lib):
    # a libfreenect without a call disables that control only
    lib.missing = {"set_ir_brightness", "get_ir_brightness"}
    s = kinectwire.Sensor(O())
    s.open()
    assert "no freenect_set_ir_brightness" in s.can()["ir"] and s.can()["tilt"] == ""
    assert s.ir is None
    lib.missing = set()
    lib.calls.clear()

    # a motor that will not open costs the camera nothing
    lib.motor_opens = False
    s = kinectwire.Sensor(O())
    s.open()
    i = s.info()
    assert "motor would not open" in i["motor_why"] and "camera runs without it" in i["motor_why"]
    assert [c[2] for c in lib.named("select_subdevices")] == [0x03, 0x02]    # tried, then camera alone
    assert lib.named("start_depth") and s.focal > 0                          # and it streams
    assert i["tilt"] is None and i["accel"] is None
    assert "motor would not open" in s.can()["tilt"] and "motor would not open" in s.can()["led"]
    assert s.can()["ir"] == ""                                               # the camera's own stay
    assert "motor would not open" in s.apply("tilt", 5)
    assert lib.named(*MOVES) == []
    s.poll(time.monotonic() + 5)
    assert lib.named("update_tilt_state") == []                              # and is not asked

    # a camera that will not open is still the camera's fault
    lib._open_device = lambda ctx, dev, i: -1
    with pytest.raises(kinect.Fault, match="would not open"):
        kinectwire.Sensor(O()).open()


def test_exposure_waits_for_colour_with_auto_exposure_off(lib):
    s = kinectwire.Sensor(O())
    s.open()
    assert "colour stream" in s.apply("exposure", 5000)
    assert "colour stream" in s.apply("auto_exposure", False)
    s.apply("video", "color")
    assert "auto exposure is on" in s.apply("exposure", 5000)
    assert s.apply("auto_exposure", False) == ""
    assert lib.named("set_flag")[-1][2:] == (1 << 14, 0)
    assert s.apply("flicker", False) == "" and lib.named("set_flag")[-1][2:] == (1 << 7, 0)
    assert s.apply("white_balance", True) == "" and lib.named("set_flag")[-1][2:] == (1 << 1, 1)
    assert s.apply("exposure", 5000) == ""
    assert lib.named("set_exposure")[-1][2] == 5000
    assert s.info()["flags"] == {"auto_exposure": False, "flicker": False, "white_balance": True}


def test_a_video_mode_change_stops_and_starts_the_streams_and_the_pictures_follow(lib):
    s = kinectwire.Sensor(O())
    s.open()
    assert s.apply("video", "color") == ""
    names = [c[0] for c in lib.calls]
    tail = names[names.index("stop_depth"):]
    assert tail[:2] == ["stop_depth", "find_depth_mode"] or "stop_depth" in tail
    assert lib.named("find_depth_mode")[-1][2] == 4            # registered depth beside colour
    assert lib.named("find_video_mode")[-1][2] == 0 and lib.named("start_video")
    assert s.o.colors and not s.o.infrared and s.info()["restarts"] == 1
    assert s.apply("video", "ir") == ""
    assert lib.named("find_video_mode")[-1][2] == 2            # IR 8-bit, not both
    assert lib.named("find_depth_mode")[-1][2] == 5
    assert not s.o.colors and s.o.infrared and s._heard.keys() == {"depth", "video"}
    n = len(lib.calls)
    assert s.apply("video", "ir") == "" and len(lib.calls) == n    # already so: nothing sent
    assert s.apply("video", "off") == ""
    assert list(s._heard) == ["depth"]

    # a mode requested through the device reaches its options and its pictures
    class Chosen(Steered):
        def apply(self, kind, value):
            if kind == "video":
                self.o = O(infrared=value == "ir", colors=value == "color")
            return super().apply(kind, value)

    d = device(Chosen())
    d.open()
    try:
        live(d)
        assert set(d.media_sources()) == {"kinect:room/depth"}
        assert d.request("video", "ir") == ""
        assert until(lambda: d.options.infrared)
        assert set(d.media_sources()) == {"kinect:room/depth", "kinect:room/ir"}
        assert d.request("video", "color") == ""
        assert until(lambda: d.options.colors)
        assert not d.options.infrared and "kinect:room/color" in d.media_sources()
    finally:
        d.close()


@pytest.mark.slow
def test_infrared_and_exposure_sink_rows_are_requested_only_when_they_move(monkeypatch):
    # the sinks are the infrared and the exposure, and the numbers are kept
    d = kinect.KinectDevice("room", {})
    assert [p.address for p in d.sinks] == ["room:0", "room:1"]
    assert kinect.SINK_CHANNELS[0][0] == "ir" and kinect.SINK_CHANNELS[1][0] == "exposure"   # append-only
    assert kinect.sink_value("ir", 0.0) == 1 and kinect.sink_value("ir", 1.0) == 50
    assert kinect.sink_value("ir", 2) == 50 and kinect.sink_value("ir", float("nan")) == 1
    assert kinect.sink_value("exposure", 1.0) == kinect.EXPOSURE_MAX
    assert not any(p.name in ("tilt", "led") for p in d.sinks)          # the motor is not a modulator's

    # a row sends its reading as a request only when it moves
    monkeypatch.setattr(kinect, "SINK_S", 0.05)
    d, s = sink_device(sink_row("room", 0, "shape.1.bright"))
    d.open()
    try:
        live(d)
        d.send(Reg(**{"shape.1.bright": 1.0}), None)
        assert until(lambda: [k for _, k, _ in s.applied] == ["ir"])
        assert s.applied[0][2] == 50 and d.driven == {"ir"}
        for _ in range(5):
            d.send(Reg(**{"shape.1.bright": 1.0}), None)        # the same reading: not asked again
        time.sleep(0.1)
        assert len(s.applied) == 1
        d.send(Reg(**{"shape.1.bright": 0.0}), None)             # a rate limit: too soon after the last
        assert len(s.applied) == 1
        time.sleep(0.06)
        d.send(Reg(**{"shape.1.bright": 0.0}), None)
        assert until(lambda: [v for _, _, v in s.applied] == [50, 1])
    finally:
        d.close()

    # a refused request is asked again when the setting opens up
    monkeypatch.setattr(kinect, "SINK_S", 0.02)
    s = Steered(fail={"exposure"})
    d, s = sink_device(sink_row("room", 1, "p"), sensor=s)
    d.open()
    try:
        live(d)
        reg = Reg(p=1.0)
        for _ in range(4):
            d.send(reg, None)
            time.sleep(0.03)
        assert until(lambda: len([a for a in s.applied if a[1] == "exposure"]) >= 2)   # tried, refused, tried again
        assert d.telemetry.said.startswith("exposure:")
        s.fail.clear()                                      # auto exposure turned off
        n = len(s.applied)
        assert until(lambda: (d.send(reg, None) or True) and len(s.applied) > n and not d.telemetry.said.startswith("exposure:"))
        m = len(s.applied)
        for _ in range(5):
            d.send(reg, None)
            time.sleep(0.03)
        assert len(s.applied) == m                          # taken: not asked again
    finally:
        d.close()

    # a row with no sensor is tried again when one is there
    monkeypatch.setattr(kinect, "SINK_S", 0.0)
    d, s = sink_device(sink_row("room", 1, "p"))
    d.send(Reg(p=1.0), None)                                   # not open: refused, nothing queued
    assert d.driven == {"exposure"} and s.applied == []
    d.open()
    try:
        live(d)
        d.send(Reg(p=1.0), None)
        assert until(lambda: [(k, v) for _, k, v in s.applied] == [("exposure", kinect.EXPOSURE_MAX)])
    finally:
        d.close()

    # a route that stops driving a setting sends it again when it resumes
    monkeypatch.setattr(kinect, "SINK_S", 0.02)
    d, s = sink_device(sink_row("room", 0, "p"))
    d.open()
    try:
        live(d)
        d.send(Reg(p=1.0), None)
        assert until(lambda: [v for _, k, v in s.applied if k == "ir"] == [50])
        rows, d.ctx.table.rows = d.ctx.table.rows, ()       # the row deleted or disabled: not driven
        d.send(Reg(p=1.0), None)
        assert d.driven == frozenset()
        assert d.request("ir", 7) == ""                     # the pane's hand on it
        assert until(lambda: [v for _, k, v in s.applied if k == "ir"] == [50, 7])
        time.sleep(0.03)
        d.ctx.table.rows = rows
        d.send(Reg(p=1.0), None)                            # the same route back: it takes over again
        assert until(lambda: [v for _, k, v in s.applied if k == "ir"] == [50, 7, 50])
    finally:
        d.close()

    # a row on a channel the Kinect has not is ignored
    d, s = sink_device(sink_row("room", 7, "p"))
    d.open()
    try:
        live(d)
        d.send(Reg(p=1.0), None)
        time.sleep(0.05)
        assert s.applied == [] and d.driven == frozenset()
    finally:
        d.close()
