"""The GRAPH canvas's trackpad: the contacts-to-gesture geometry, the layout
check that guards it, and that the canvas is unchanged while the flag is off."""

from __future__ import annotations

import math
import struct

import pytest

from hyperspace import multitouch
from hyperspace.ui_graph import PAD_WHEEL, pad_pan, panned, scroll_pan

PAD_MM = (124.8, 76.8)                       # the pad this was measured on
ASPECT = PAD_MM[1] / PAD_MM[0]


def at(x_mm: float, y_mm: float) -> tuple[float, float]:
    """A point on the pad in millimetres, as the framework reports it: x over
    the pad's width and y over its height, each its own 0..1."""
    return x_mm / PAD_MM[0], y_mm / PAD_MM[1]


def pair(centre_mm, apart_mm: float, deg: float) -> dict[int, tuple[float, float]]:
    """Two contacts `apart_mm` apart, turned `deg` from straight across."""
    a = math.radians(deg)
    dx, dy = apart_mm / 2 * math.cos(a), apart_mm / 2 * math.sin(a)
    return {1: at(centre_mm[0] - dx, centre_mm[1] - dy),
            2: at(centre_mm[0] + dx, centre_mm[1] + dy)}


def record(frame: int, stamp: float, ident: int, x: float, y: float,
           stride: int = multitouch.STRIDE) -> bytes:
    """One contact's bytes as the framework lays them out."""
    b = bytearray(stride)
    struct.pack_into("<i", b, multitouch.AT_FRAME, frame)
    struct.pack_into("<d", b, multitouch.AT_STAMP, stamp)
    struct.pack_into("<i", b, multitouch.AT_IDENT, ident)
    struct.pack_into("<ff", b, multitouch.AT_POS, x, y)
    return bytes(b)


def frame_of(*contacts, frame: int = 7, stamp: float = 1234.5) -> bytes:
    return b"".join(record(frame, stamp, i, x, y) for i, x, y in contacts)


# --------------------------------------------------------------- the layout


def test_a_frame_reads_as_identity_to_position():
    blob = frame_of((4, 0.25, 0.50), (9, 0.75, 0.50))
    assert multitouch.contacts(blob, 2, 7, 1234.5) == {4: (0.25, 0.5), 9: (0.75, 0.5)}


def test_a_record_whose_frame_number_is_not_the_callbacks_is_refused():
    blob = frame_of((4, 0.25, 0.50)) + record(8, 1234.5, 9, 0.75, 0.50)
    assert multitouch.contacts(blob, 2, 7, 1234.5) is None


def test_a_record_whose_timestamp_is_not_the_callbacks_is_refused():
    blob = frame_of((4, 0.25, 0.50)) + record(7, 9999.0, 9, 0.75, 0.50)
    assert multitouch.contacts(blob, 2, 7, 1234.5) is None


def test_a_position_outside_the_pad_is_refused():
    assert multitouch.contacts(frame_of((4, 1.5, 0.5)), 1, 7, 1234.5) is None


def test_a_record_of_another_size_is_refused_rather_than_misread():
    # what a macOS that grew the record looks like from here
    blob = b"".join(record(7, 1234.5, i, x, y, stride=112)
                    for i, x, y in ((4, 0.25, 0.5), (9, 0.75, 0.5)))
    assert multitouch.contacts(blob, 2, 7, 1234.5) is None


def test_an_impossible_contact_count_is_refused():
    blob = frame_of((4, 0.25, 0.50))
    assert multitouch.contacts(blob, 0, 7, 1234.5) is None
    assert multitouch.contacts(blob, multitouch.CONTACTS + 1, 7, 1234.5) is None


def test_contacts_sharing_one_identity_are_refused():
    # what reading a constant field as the identity looks like: every contact
    # on one key, and a gesture that would never measure anything
    blob = frame_of((4, 0.25, 0.50), (4, 0.75, 0.50))
    assert multitouch.contacts(blob, 2, 7, 1234.5) is None


def test_too_few_bytes_for_the_count_is_refused():
    assert multitouch.contacts(frame_of((4, 0.25, 0.50)), 2, 7, 1234.5) is None


# -------------------------------------------------------------- the geometry


def test_sliding_both_fingers_is_a_pan_and_nothing_else():
    was = {1: (0.30, 0.50), 2: (0.70, 0.50)}
    now = {1: (0.20, 0.55), 2: (0.60, 0.55)}
    g = multitouch.between(was, now)
    assert g.dx == pytest.approx(-0.10)
    assert g.dy == pytest.approx(0.05)
    assert g.zoom == pytest.approx(0.0)
    assert g.turn == pytest.approx(0.0)


def test_spreading_the_fingers_is_a_zoom_and_nothing_else():
    was = {1: (0.40, 0.50), 2: (0.60, 0.50)}
    now = {1: (0.30, 0.50), 2: (0.70, 0.50)}
    g = multitouch.between(was, now)
    assert g.dx == pytest.approx(0.0)
    assert g.dy == pytest.approx(0.0)
    assert g.zoom == pytest.approx(math.log(2.0))
    assert g.turn == pytest.approx(0.0)


def test_the_zoom_is_a_log_so_two_halves_make_the_whole():
    a = multitouch.between({1: (0.45, 0.5), 2: (0.55, 0.5)}, {1: (0.40, 0.5), 2: (0.60, 0.5)})
    b = multitouch.between({1: (0.40, 0.5), 2: (0.60, 0.5)}, {1: (0.30, 0.5), 2: (0.70, 0.5)})
    whole = multitouch.between({1: (0.45, 0.5), 2: (0.55, 0.5)},
                               {1: (0.30, 0.5), 2: (0.70, 0.5)})
    assert a.zoom + b.zoom == pytest.approx(whole.zoom)


def test_turning_the_fingers_is_a_turn_and_nothing_else():
    was = {1: (0.40, 0.50), 2: (0.60, 0.50)}
    now = {1: (0.50 - 0.1 * math.cos(math.radians(30)), 0.50 - 0.1 * math.sin(math.radians(30))),
           2: (0.50 + 0.1 * math.cos(math.radians(30)), 0.50 + 0.1 * math.sin(math.radians(30)))}
    g = multitouch.between(was, now)
    assert g.turn == pytest.approx(30.0, abs=1e-6)
    assert g.zoom == pytest.approx(0.0, abs=1e-6)
    assert (g.dx, g.dy) == (pytest.approx(0.0), pytest.approx(0.0))


def test_pan_zoom_and_turn_come_out_of_one_gesture_together():
    was = {1: (0.40, 0.50), 2: (0.60, 0.50)}
    now = {1: (0.45, 0.35), 2: (0.75, 0.85)}
    g = multitouch.between(was, now)
    assert g.dx > 0 and g.dy > 0          # the hand moved right and away
    assert g.zoom > 0                     # and spread
    assert g.turn > 0                     # and turned


def test_a_turn_past_straight_up_is_small_not_most_of_a_circle():
    up = math.radians(89)
    over = math.radians(91)
    was = {1: (0.5 - 0.1 * math.cos(up), 0.5 - 0.1 * math.sin(up)),
           2: (0.5 + 0.1 * math.cos(up), 0.5 + 0.1 * math.sin(up))}
    now = {1: (0.5 - 0.1 * math.cos(over), 0.5 - 0.1 * math.sin(over)),
           2: (0.5 + 0.1 * math.cos(over), 0.5 + 0.1 * math.sin(over))}
    assert multitouch.between(was, now).turn == pytest.approx(2.0, abs=1e-4)


def test_one_contact_in_common_is_no_gesture():
    assert multitouch.between({1: (0.3, 0.5)}, {1: (0.4, 0.5)}) is None


def test_a_finger_put_down_starts_again_rather_than_jumping():
    # the new contact shares no identity, so there is nothing to measure yet
    assert multitouch.between({1: (0.3, 0.5)}, {2: (0.9, 0.1), 3: (0.1, 0.9)}) is None


def test_a_finger_lifted_leaves_the_pair_that_stayed_down():
    was = {1: (0.30, 0.50), 2: (0.70, 0.50), 3: (0.50, 0.90)}
    now = {1: (0.20, 0.50), 2: (0.60, 0.50)}
    g = multitouch.between(was, now)
    assert g.dx == pytest.approx(-0.10)
    assert g.zoom == pytest.approx(0.0)


def test_contacts_at_the_same_point_are_no_zoom_rather_than_a_divide():
    g = multitouch.between({1: (0.5, 0.5), 2: (0.5, 0.5)}, {1: (0.5, 0.5), 2: (0.6, 0.5)})
    assert g.zoom == pytest.approx(0.0)


# ------------------------------------------------- the gesture on the canvas


def test_the_centroid_pans_the_canvas_the_way_the_fingers_went():
    g = multitouch.Gesture(dx=0.25, dy=0.0, zoom=0.0, turn=0.0)
    wheel, wheel_h = pad_pan(g, natural=True)
    assert wheel_h == pytest.approx(0.25 * PAD_WHEEL)
    assert wheel == pytest.approx(0.0)
    st = {"pan": (0.0, 0.0)}
    assert scroll_pan(st, wheel, wheel_h, zoom=1.0, cmd=False)
    assert st["pan"][0] > 0


def test_pad_y_grows_away_from_the_hand_so_the_wheel_is_turned_round():
    # fingers towards the hand: pad y falls, and a scroll's wheel is positive
    assert pad_pan(multitouch.Gesture(0.0, -0.25, 0.0, 0.0), natural=True)[0] > 0


def test_natural_scrolling_off_pans_the_other_way():
    g = multitouch.Gesture(dx=0.25, dy=0.25, zoom=0.0, turn=0.0)
    on, off = pad_pan(g, natural=True), pad_pan(g, natural=False)
    assert on[0] == pytest.approx(-off[0])
    assert on[1] == pytest.approx(-off[1])


def test_a_pan_and_a_zoom_both_land_in_the_same_frame():
    st = {"pan": (0.0, 0.0)}
    g = multitouch.Gesture(dx=0.10, dy=0.10, zoom=math.log(1.21), turn=0.0)
    wheel, wheel_h = pad_pan(g, natural=True)
    assert scroll_pan(st, wheel, wheel_h, zoom=1.0, cmd=False)
    assert panned(st) != (0.0, 0.0)                  # panned
    assert math.expm1(g.zoom) == pytest.approx(0.21)  # and zoomed, out of one gesture


# --------------------------------------------- which path _scroll takes


class FakeIO:
    def __init__(self, wheel=0.0, wheel_h=0.0, cmd=False):
        self.mouse_wheel, self.mouse_wheel_h = wheel, wheel_h
        self.key_ctrl, self.key_super = False, cmd


class FakeAt:
    x = y = 50.0


@pytest.fixture
def canvas(monkeypatch):
    """`_scroll` over a canvas with no menu up and no editor open, so what it
    does with the wheel and the contacts is all that is left."""
    from hyperspace import ui_graph

    def rig(io, *, touching, gesture):
        monkeypatch.setattr(ui_graph, "_menu_up", lambda: False)
        monkeypatch.setattr(ui_graph.imgui, "get_io", lambda: io)
        monkeypatch.setattr(ui_graph.imgui, "get_mouse_pos", lambda: FakeAt())
        monkeypatch.setattr(ui_graph.pinch, "take", lambda: 0.0)
        monkeypatch.setattr(ui_graph.pinch, "natural", lambda: True)
        monkeypatch.setattr(ui_graph.multitouch, "touching", lambda: touching)
        monkeypatch.setattr(ui_graph.multitouch, "take", lambda: gesture)
        st = {"pan": (0.0, 0.0), "editor": None}
        ui_graph._scroll(st, (0.0, 0.0), (400.0, 400.0))
        return st
    return rig


def test_fingers_down_pan_and_zoom_the_canvas_together(canvas):
    io = FakeIO()
    g = multitouch.Gesture(dx=0.10, dy=0.0, zoom=math.log(1.21), turn=0.0)
    st = canvas(io, touching=True, gesture=g)
    assert panned(st)[0] > 0                      # panned
    assert io.mouse_wheel > 0                     # and zoomed, in the one frame


def test_cmd_held_leaves_the_wheel_to_the_editors_zoom(canvas):
    """⌘ and a two-finger slide is the editor's zoom, as it is with the flag
    off: the contacts must not pan on it and must not eat the wheel."""
    io = FakeIO(wheel=2.0, cmd=True)
    g = multitouch.Gesture(dx=0.0, dy=-0.20, zoom=0.0, turn=0.0)
    st = canvas(io, touching=True, gesture=g)
    assert panned(st) == (0.0, 0.0)               # the canvas stood still
    assert io.mouse_wheel == 2.0                  # the editor still has its zoom


def test_a_mouse_wheel_still_pans_while_no_finger_is_down(canvas):
    io = FakeIO(wheel=1.0)
    st = canvas(io, touching=False, gesture=None)
    assert panned(st)[1] > 0


def test_the_recognizers_own_reading_is_dropped_while_fingers_are_down(canvas):
    # the same fingers also reach imgui as a scroll; taking both moves twice
    io = FakeIO(wheel=5.0, wheel_h=5.0)
    st = canvas(io, touching=True, gesture=None)
    assert (io.mouse_wheel, io.mouse_wheel_h) == (0.0, 0.0)
    assert panned(st) == (0.0, 0.0)


# ------------------------------------------- the pad is not square


def test_turning_the_hand_is_not_a_zoom_on_a_pad_that_is_not_square():
    """A hand turned at a constant spread must not zoom. x is normalized by the
    pad's width and y by its height, so untouched this reads as a zoom of the
    pad's whole aspect."""
    for deg in (0, 15, 30, 45, 60, 75, 90):
        g = multitouch.between(pair((60.0, 40.0), 40.0, 0.0),
                               pair((60.0, 40.0), 40.0, deg), ASPECT)
        assert g.zoom == pytest.approx(0.0, abs=1e-6), f"{deg} deg turned into a zoom"


def test_without_the_aspect_a_right_angle_turn_reads_as_the_pads_whole_aspect():
    # what the bug looked like: 1.625x on this pad, five wheel units of zoom
    g = multitouch.between(pair((60.0, 40.0), 40.0, 0.0),
                           pair((60.0, 40.0), 40.0, 90.0))
    assert math.exp(g.zoom) == pytest.approx(1.0 / ASPECT, rel=1e-3)


def test_equal_travel_under_the_fingers_is_equal_travel_either_way():
    across = multitouch.between(pair((40.0, 40.0), 40.0, 0.0),
                                pair((80.0, 40.0), 40.0, 0.0), ASPECT)
    up = multitouch.between(pair((40.0, 20.0), 40.0, 0.0),
                            pair((40.0, 60.0), 40.0, 0.0), ASPECT)
    assert across.dx == pytest.approx(up.dy)


def test_spreading_the_fingers_is_the_same_zoom_whichever_way_they_lie():
    flat = multitouch.between(pair((60.0, 40.0), 30.0, 0.0),
                              pair((60.0, 40.0), 60.0, 0.0), ASPECT)
    steep = multitouch.between(pair((60.0, 40.0), 30.0, 90.0),
                               pair((60.0, 40.0), 60.0, 90.0), ASPECT)
    assert flat.zoom == pytest.approx(math.log(2.0))
    assert steep.zoom == pytest.approx(flat.zoom)


def test_a_square_pad_scales_nothing():
    was, now = {1: (0.3, 0.4), 2: (0.7, 0.6)}, {1: (0.3, 0.5), 2: (0.7, 0.7)}
    assert multitouch.between(was, now) == multitouch.between(was, now, 1.0)


# ------------------------------------------------- what a changed macOS does


@pytest.fixture
def reading():
    """The module as `install` leaves it, reading frames, without a trackpad."""
    multitouch._live, multitouch._bytes_at = True, lambda p, n: p
    multitouch._was, multitouch._down, multitouch._aspects = {}, {}, {}
    multitouch._frame_at = 0.0
    yield
    multitouch._live, multitouch._bytes_at = False, None
    multitouch._was, multitouch._down, multitouch._aspects = {}, {}, {}
    multitouch._frame_at = 0.0
    multitouch.take()


def test_a_gesture_reaches_take_while_the_layout_holds(reading):
    multitouch._seen(1, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    multitouch._seen(1, frame_of((1, 0.20, 0.50), (2, 0.60, 0.50), frame=8, stamp=1234.6),
                     2, 1234.6, 8)
    assert multitouch.live() is True
    g = multitouch.take()
    assert g.dx == pytest.approx(-0.10)


def test_a_frame_that_is_not_the_layout_gives_up_for_the_run(reading, capsys):
    # a macOS that moved a field: the record no longer carries the frame number
    multitouch._seen(1, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50), frame=99), 2, 1234.5, 7)
    assert multitouch.live() is False
    assert multitouch.touching() is False
    assert multitouch.take() is None
    assert "falls back" in capsys.readouterr().err


def test_a_later_good_frame_is_not_read_after_giving_up(reading):
    multitouch._seen(1, frame_of((1, 0.3, 0.5), (2, 0.7, 0.5), frame=99), 2, 1234.5, 7)
    multitouch._seen(1, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    multitouch._seen(1, frame_of((1, 0.20, 0.50), (2, 0.60, 0.50), frame=8, stamp=1234.6),
                     2, 1234.6, 8)
    assert multitouch.live() is False
    assert multitouch.take() is None


def test_the_hand_coming_off_the_pad_is_not_a_failure(reading):
    multitouch._seen(1, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    multitouch._seen(1, b"", 0, 1234.6, 8)               # no contacts
    assert multitouch.live() is True
    assert multitouch.touching() is False


# ------------------------------------------------ more than one trackpad


def frame_mm(centre_mm, apart_mm, deg, pad_mm, frame, stamp):
    """A two-contact frame on a pad of a given size, in millimetres."""
    a = math.radians(deg)
    dx, dy = apart_mm / 2 * math.cos(a), apart_mm / 2 * math.sin(a)
    pts = [(1, (centre_mm[0] - dx) / pad_mm[0], (centre_mm[1] - dy) / pad_mm[1]),
           (2, (centre_mm[0] + dx) / pad_mm[0], (centre_mm[1] + dy) / pad_mm[1])]
    return frame_of(*pts, frame=frame, stamp=stamp)


def test_each_pad_is_measured_by_its_own_shape(reading):
    """A built-in pad and a Magic Trackpad have different aspects. One pad's
    shape applied to the other's contacts turns a twist into a zoom."""
    pads = {11: (124.8, 76.8), 22: (160.0, 114.9)}
    multitouch._aspects.update({k: h / w for k, (w, h) in pads.items()})
    for pad, mm in pads.items():
        multitouch._seen(pad, frame_mm((60.0, 40.0), 40.0, 0.0, mm, 7, 1234.5), 2, 1234.5, 7)
        multitouch._seen(pad, frame_mm((60.0, 40.0), 40.0, 90.0, mm, 8, 1234.6), 2, 1234.6, 8)
        g = multitouch.take()
        assert g.zoom == pytest.approx(0.0, abs=1e-6), f"pad {pad} turned a twist into a zoom"


def test_one_pads_contacts_are_never_measured_against_anothers(reading):
    """Identities are each pad's own and may be the same number on both, so a
    frame from one pad must not be read as the next frame of the other."""
    multitouch._aspects.update({11: 1.0, 22: 1.0})
    multitouch._seen(11, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    # the same identities, far away, on the other pad: no gesture may come of it
    multitouch._seen(22, frame_of((1, 0.05, 0.95), (2, 0.95, 0.05), frame=8, stamp=1234.6),
                     2, 1234.6, 8)
    assert multitouch.take() is None


def test_a_hand_on_one_pad_is_touching_though_the_other_is_bare(reading):
    multitouch._seen(11, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    multitouch._seen(22, b"", 0, 1234.6, 8)              # nothing on the second pad
    assert multitouch.touching() is True


def test_fingers_resting_still_are_still_on_the_pad(reading, monkeypatch):
    """`touching` is the hand being there, not the hand moving: a pair held
    still moves nothing, and the wheel must stay suppressed."""
    multitouch._seen(11, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50)), 2, 1234.5, 7)
    multitouch._seen(11, frame_of((1, 0.30, 0.50), (2, 0.70, 0.50), frame=8, stamp=1234.6),
                     2, 1234.6, 8)
    assert multitouch.take() is None                     # nothing moved
    assert multitouch.touching() is True                 # but the hand is down


# ------------------------------------------------------------ the flag is off


def test_off_by_default():
    from hyperspace import config

    assert config.DEFAULTS["trackpad"]["multitouch"] is False


def test_nothing_is_live_until_install_is_asked():
    assert multitouch.live() is False
    assert multitouch.touching() is False
    assert multitouch.take() is None


def test_install_refused_while_the_flag_is_off():
    assert multitouch.install(False) is False
    assert multitouch.live() is False


def test_a_value_that_is_not_a_switch_leaves_the_private_framework_alone(tmp_path):
    from hyperspace import config

    path = tmp_path / "config.toml"
    path.write_text('[trackpad]\nmultitouch = "yes"\n')
    cfg = config.read_toml(path)
    assert cfg["trackpad"]["multitouch"] is False
    assert any("multitouch" in n for n in cfg.get("notes", []))
