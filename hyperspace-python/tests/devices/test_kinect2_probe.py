"""The Kinect v2 probe's arithmetic and its reading of macOS's USB tree: no sensor."""

from __future__ import annotations

import numpy as np

from tools import kinect2_probe as P


def test_rates_and_gaps_are_read_off_the_arrival_times():
    stamps = [i / 30 for i in range(31)] + [1.0 + 0.2]
    assert P.rate(stamps) == round(31 / 1.2, 2)
    g = P.gaps_ms(stamps)
    assert g["p50"] == round(1000 / 30, 2) and g["max"] == 200.0
    assert P.rate([1.0]) is None and P.gaps_ms([])["p50"] is None


def test_a_reading_hanging_between_a_near_edge_and_the_wall_is_flying():
    d = np.full((20, 20), 3000, np.uint16)
    d[:, :8] = 1000                     # a near edge, and the wall behind it
    assert P.flying_share(d) == 0.0     # an edge alone is not flying
    d[10, 8] = 2000                     # one reading between the two
    assert P.flying_share(d) > 0.0
    d2 = np.zeros((10, 10), np.uint16)
    d2[5, 5] = 2000                     # alone among no readings: not flying
    assert P.flying_share(d2) == 0.0
    assert P.flying_share(np.zeros((10, 10), np.uint16)) is None


def test_temporal_noise_reads_only_the_pixels_that_always_read():
    rng = np.random.default_rng(1)
    frames = [np.full((8, 8), 2000, np.float32) + rng.normal(0, 3, (8, 8)) for _ in range(50)]
    frames[3][0, 0] = 0                 # one pixel drops out once: flicker, not noise
    got = P.temporal_noise(frames)
    assert 2.0 < got["std_p50_mm"] < 4.0
    assert got["flicker_share"] == round(1 / 64, 4)


def test_the_kinect2s_usb_devices_are_found_in_macoss_tree_with_their_speed():
    tree = [{"_name": "USB31Bus", "_items": [
        {"_name": "Xbox NUI Sensor", "vendor_id": "0x045e  (Microsoft Corporation)", "product_id": "0x02c4",
         "device_speed": "super_speed", "location_id": "0x01100000 / 1", "_items": [
             {"_name": "Xbox NUI Sensor", "vendor_id": "0x045e", "product_id": "0x02d8",
              "device_speed": "super_speed", "location_id": "0x01110000 / 2"}]},
        {"_name": "Keyboard", "vendor_id": "0x05ac", "product_id": "0x0250"}]}]
    found = P.usb_entries(tree)
    assert [(e["product"], e["speed"]) for e in found] == [("02c4", "super_speed"), ("02d8", "super_speed")]
    assert found[1]["path"] == "USB31Bus / Xbox NUI Sensor / Xbox NUI Sensor"


def test_the_centre_patch_is_the_pictures_middle():
    d = np.zeros((424, 512), np.uint16)
    d[212, 256] = 7
    p = P.centre_patch(d, 2)
    assert p.shape == (4, 4) and p[2, 2] == 7
