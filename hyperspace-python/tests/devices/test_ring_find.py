"""The ring finder: LEDs a few pixels apart join one blob, its centre,
size and spots, its depth and 3D point, and the contrast."""

from __future__ import annotations

import json

import numpy as np

from tools import kinect_video_record as R
from tools import ring_find as F


def ring_picture(cx=300.0, cy=200.0, radius=12.0, leds=16, value=240, bg=30, shape=(480, 640, 3)):
    px = np.full(shape, bg, np.uint8)
    for k in range(leds):
        a = 2 * np.pi * k / leds
        px[round(cy + radius * np.sin(a)), round(cx + radius * np.cos(a))] = value
    return px


def test_leds_a_few_pixels_apart_are_one_blob_centred_on_the_ring_with_each_led_a_spot():
    g = F.grey(ring_picture())
    found = F.blobs(g, 200, 4, 4)
    assert len(found) == 1
    b = found[0]
    assert abs(b["cx"] - 300) < 0.5 and abs(b["cy"] - 200) < 0.5
    assert 10 < b["a"] < 14 and b["spots"] == 16


def test_two_rings_far_apart_are_two_blobs_and_a_dim_ring_is_none():
    px = ring_picture(cx=150)
    px[ring_picture(cx=450) > 100] = 250
    assert len(F.blobs(F.grey(px), 200, 4, 4)) == 2
    assert F.blobs(F.grey(ring_picture(value=120)), 200, 4, 4) == []


def test_depth_is_the_near_quartile_of_the_box_and_the_point_is_the_pinhole():
    depth = np.full((480, 640), 3000, np.uint16)
    depth[185:216, 285:316] = 2000
    assert F.depth_at(depth, [288, 188, 312, 212], 4) == 2.0
    assert F.point(320, 240, 2.0, 500.0, 640, 480) == [0.0, 0.0, 2.0]
    assert F.point(370, 190, 2.0, 500.0, 640, 480) == [0.2, 0.2, 2.0]


def test_a_recording_gives_a_line_a_frame_and_a_summary_per_segment(tmp_path):
    w = R.Writer(tmp_path / "rec", {"t0_monotonic": 10.0})
    w.note(10.0, json.dumps({"focal": 500.0}))
    for n in range(4):
        w.frame("depth", n, 10.0 + n / 30, n, np.full((480, 640), 2000, np.uint16), "color:2000", 2.0)
        w.frame("video", n, 10.0 + n / 30, n, ring_picture(), "color:2000", 2.0)
    w.close()
    out = tmp_path / "rings.jsonl"
    assert F.main([str(tmp_path / "rec"), "--out", str(out), "--summary", str(tmp_path / "s.json")]) == 0
    lines = [json.loads(x) for x in out.read_text().splitlines()]
    assert len(lines) == 4 and lines[0]["rings"][0]["xyz"][2] == 2.0
    s = json.loads((tmp_path / "s.json").read_text())["color:2000"]
    assert s["found_share"] == 1.0 and s["contrast_median"] == 8.0
