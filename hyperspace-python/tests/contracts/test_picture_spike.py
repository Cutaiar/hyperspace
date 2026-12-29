"""The picture spike's harness: the stamp a picture carries, shared memory
through the app's NDI readback, the driver's matrix and its numbers, and one
shared-memory cell end to end in real processes, and one over Syphon on
macOS. Raw IOSurface is not run here."""

from __future__ import annotations

import time
from itertools import pairwise
from types import SimpleNamespace

import numpy as np
import pytest

from tools.picture_spike import common as C
from tools.picture_spike import run as R
from tools.picture_spike import transports as T


def test_a_stamp_reads_back_from_every_corner_a_few_frames_late(ctx):
    tex = ctx.texture((64, 32), 4)
    fbo = ctx.framebuffer(color_attachments=[tex])
    fbo.clear(0.2, 0.3, 0.4, 1.0)
    C.stamp(fbo, (64, 32), 0x12A3F5)
    raw = np.frombuffer(fbo.read(components=4), np.uint8).reshape(32, 64, 4)
    for y, x in ((1, 1), (1, 62), (30, 1), (30, 62)):
        assert C.unstamp(bytes(raw[y, x])) == 0x12A3F5
    reader = C.StampReader(ctx)
    got = []
    for k in range(C.LAG + 2):
        C.stamp(fbo, (64, 32), 100 + k)
        got += reader.issue(tex, 1000 + k)
    assert got == [(100, 1000), (101, 1001)]


def test_an_unstamped_picture_reads_as_no_frame(ctx):
    tex = ctx.texture((16, 16), 4)
    ctx.framebuffer(color_attachments=[tex]).clear(0, 0, 0, 1)
    reader = C.StampReader(ctx)
    assert not any(reader.issue(tex, k) for k in range(C.LAG + 3))


def test_the_render_sides_scene_is_the_real_renderer_drawing_a_picture(ctx):
    scene = C.Scene(ctx, (160, 90))
    for _ in range(3):
        scene.step(1 / 60)
    raw = np.frombuffer(scene.fbo.read(components=4), np.uint8).reshape(90, 160, 4)
    assert (raw[..., :3].max(-1) > 20).mean() > 0.02, "the scene drew an empty frame"
    assert not scene.timed


def test_a_finish_timed_pass_counts_its_wall_time_and_an_untimed_one_zero(ctx):
    timer = C.FinishTimer(ctx)
    tex = ctx.texture((64, 32), 4)
    fbo = ctx.framebuffer(color_attachments=[tex])
    for _ in range(3):
        with timer.time("clear"):
            fbo.clear(0.2, 0.3, 0.4, 1.0)
            time.sleep(0.002)
        timer.end_frame(["clear", "idle"])
    assert len(timer._ms["clear"]) == 3 and min(timer._ms["clear"]) >= 2.0
    assert timer._ms["idle"] == [0.0, 0.0, 0.0]
    assert isinstance(C.timer(ctx, "finish"), C.FinishTimer)


def test_shared_memory_hands_the_newest_picture_top_row_first():
    name = f"ps-test-{time.monotonic_ns() % 10**9}"
    ring = C.ShmRing(name, (4, 2), create=True)
    try:
        other = C.ShmRing(name)
        assert other.size == (4, 2)
        assert other.read(0) == (0, None)
        ring.write(np.arange(32, dtype=np.uint8))
        ring.write(np.arange(32, dtype=np.uint8) + 1)
        seq, px = other.read(0)
        assert seq == 2 and px.shape == (2, 4, 4) and px[0, 0, 0] == 1
        assert other.read(seq) == (2, None)
        other.close()
    finally:
        ring.close()


def test_s3_sends_through_the_apps_readback_and_arrives_with_its_stamp(ctx):
    out = T.out("s3", f"ps-test-{time.monotonic_ns() % 10**9}", ctx, (64, 32))
    inp = None
    try:
        tex = ctx.texture((64, 32), 4)
        fbo = ctx.framebuffer(color_attachments=[tex])
        inp = T.inp("s3", out.desc, ctx)
        f = None
        for seq in range(1, 40):
            fbo.clear(0.1, 0.1, 0.1, 1.0)
            C.stamp(fbo, (64, 32), seq)
            out.publish(tex, fbo)
            time.sleep(0.01)
            f = inp.frame() or f
            if f is not None and C.unstamp(bytes(f.pixels[1, 1])) >= 2:
                break
        assert f is not None, "nothing arrived through shared memory"
        assert f.pixels.shape == (32, 64, 4)
        # the readback lands a publish late: the newest frame is an older stamp
        assert 1 <= C.unstamp(bytes(f.pixels[1, 1])) < seq
        assert out.readback_ms > 0
    finally:
        if inp is not None:
            inp.close()
        out.close()


@pytest.mark.skipif(not C.MACOS, reason="IOSurface needs macOS")
def test_s2_sends_two_pictures_from_one_context_and_a_lookup_reads_the_stamp(ctx):
    onair = T.out("s2", "a", ctx, (64, 32))
    thumbs = T.out("s2", "b", ctx, (32, 16), direct=True)
    tex = ctx.texture((64, 32), 4)
    fbo = ctx.framebuffer(color_attachments=[tex])
    C.stamp(fbo, (64, 32), 77)
    onair.publish(tex, fbo)
    C.stamp(thumbs.fbo, (32, 16), 78)
    thumbs.publish(None, thumbs.fbo)
    from hyperspace.media_tex import MediaTextures

    media, got = MediaTextures(ctx), []
    for desc in (onair.desc, thumbs.desc):
        f = T.inp("s2", desc, ctx).frame()
        reader = C.StampReader(ctx)
        out = media.texture(str(desc["iosurface"]), f)
        got += [seq for _ in range(C.LAG + 1) for seq, _t in reader.issue(out, 0)][:1]
    assert got == [77, 78]


# ---------------------------------------------------------------- the driver


def _log(option="s3", readers=1, first=8, frames=8):
    """An engine log as `producer` writes one: frames `first`… measured, a
    thumbnail every fourth, each picture seen 5 ms after it was sent."""
    span = range(first, first + frames)
    passes = {"scene": [0.1] * frames, "thumbs.draw": [0.0] * frames,
              "pub.onair": [0.5] * frames, "pub.thumbs": [0.0] * frames,
              "in.graph": [0.25] * frames}
    for i, n in enumerate(span):
        if n % C.THUMB_EVERY == 0:
            passes["pub.thumbs"][i] = 2.0
            passes["thumbs.draw"][i] = 1.0
    sent = {s: {str(n): n * 10**7 for n in span if s == "onair" or n % C.THUMB_EVERY == 0}
            for s in ("onair", "thumbs")}
    sent["onair"]["3"] = 3 * 10**7           # a warm-up frame: outside the measured ones
    reader = {"index": 0, "frames": 20, "cpu_ms": [1.0, 2.0],
              "passes": {"read.onair": [0.3, 0.3]},
              "seen": {s: {k: v + 5 * 10**6 for k, v in d.items()} for s, d in sent.items()},
              "graph_sent": {str(k): k * 10**7 for k in range(1, 10)}}
    reader["seen"]["onair"]["3"] = 0         # seen long before it was sent: never counted
    return {"option": option, "readers": readers, "first": first, "last": first + frames - 1,
            "passes": passes, "cpu_ms": [1.0] * frames, "wall_ms": [2.0] * frames, "late": 0,
            "process_cpu_ms_per_frame": 3.0, "renderer_gpu_ms": 4.0,
            "published": sent, "graph_seen": [[k, k * 10**7 + 8 * 10**6] for k in range(4, 10)],
            "readers_log": [reader] * readers, "gl": "test GPU"}


def test_a_cells_summary_spreads_the_thumbnails_and_joins_sent_to_seen():
    s = R.summarise(_log())
    r = s["render"]
    assert r["passes"]["pub.thumbs"]["per_thumb_frame"]["p50"] == 2.0
    assert r["passes"]["pub.thumbs"]["per_thumb_frame"]["n"] == 2
    # 0.5 + 0.25 a frame, and 2 ms every fourth frame spread over four
    assert r["transport_gpu_ms"]["mean"] == pytest.approx(0.75 + 0.5)
    assert r["frame_gpu_ms"]["p50"] == pytest.approx(4.0 + 0.1 + 0.75)
    lat = s["latency"]
    assert lat["onair@0"]["ms"]["p50"] == pytest.approx(5.0)
    assert lat["onair@0"]["seen"] == 1.0 and lat["onair@0"]["ms"]["n"] == 8
    assert lat["thumbs@0"]["ms"]["n"] == 2
    # the canvas counted from the first frame the engine saw: 8 ms each
    assert lat["graph"]["ms"]["p50"] == pytest.approx(8.0) and lat["graph"]["seen"] == 1.0


def test_a_cell_that_failed_is_said_and_left_out_of_the_tables():
    s = R.summarise({"option": "s1", "readers": 1, "error": "no Syphon server"})
    assert s["error"] == "no Syphon server" and "render" not in s


def _args(**kw):
    a = {"options": "none,s1,s2,s3", "readers": "1,2", "repeat": 2, "frames": 8, "warm": 2,
         "out": "64x36", "canvas": "64x36", "scene": "none", "window": "off", "timing": "query",
         "json": None,
         "report": None}
    a.update(kw)
    return SimpleNamespace(**a)


def test_the_matrix_runs_every_cell_and_skips_what_needs_macos_elsewhere(monkeypatch):
    monkeypatch.setattr(C, "MACOS", False)
    ran = []

    def fake(cell, a, work):
        ran.append((cell["option"], cell["readers"], cell["repeat"]))
        if cell["option"] == "s3" and cell["readers"] == 2 and cell["repeat"] == 1:
            return {"error": "the engine wrote no log"}
        log = _log(cell["option"], cell["readers"])
        if cell["option"] == "s3":
            log["passes"]["pub.onair"] = [1.5] * 8
        if cell["readers"] == 2:
            log["cpu_ms"] = [1.25] * 8
        return log

    doc = R.run(_args(), launch=fake)
    assert ran == [(o, r, k) for k in (0, 1) for o in ("none", "s3") for r in (1, 2)]
    skipped = [c for c in doc["cells"] if c.get("skipped")]
    assert {(c["option"], c["readers"]) for c in skipped} == {("s1", 1), ("s1", 2),
                                                              ("s2", 1), ("s2", 2)}
    rows = R.collapse(doc["cells"])
    assert rows[("s3", 2)]["repeats"] == 1 and rows[("s3", 1)]["repeats"] == 2
    assert rows[("s3", 1)]["onair"] == 1.5
    text = R.report(doc)
    assert "| s3 | 1 |" in text and "needs macOS" in text and "the engine wrote no log" in text
    # s3 against none: +1 ms of GPU a frame; the second panel: +0.25 ms of frame CPU
    assert "| s3 | 1 | +1.00 |" in text
    assert "| none | 2 | +0.00 | +0.00 | +0.00 | +0.00 | +0.00 | +0.25 |" in text


def test_an_unknown_option_is_refused():
    with pytest.raises(SystemExit):
        R.matrix(_args(options="none,s9"))


@pytest.mark.slow
def test_a_shared_memory_cell_runs_end_to_end_with_two_panels(tmp_path):
    doc = R.run(_args(options="none,s3", repeat=1, frames=20, warm=5,
                      out="160x90", canvas="160x90"))
    cells = {(c["option"], c["readers"]): c for c in doc["cells"]}
    for key, c in cells.items():
        assert not c.get("error"), (key, c.get("error"))
        assert [p["index"] for p in c["panels"]] == list(range(key[1]))
        assert all(not p.get("error") for p in c["panels"])
    s3 = cells[("s3", 2)]
    assert s3["render"]["passes"]["pub.onair"]["per_frame"]["n"] >= 20
    for s in ("onair@0", "onair@1", "graph"):
        assert s3["latency"][s]["seen"] > 0.3, (s, s3["latency"][s])
    assert s3["panels"][0]["uploads"] > 0
    # nothing crosses with none: nothing is ever seen
    assert all(v["seen"] == 0.0 for v in cells[("none", 1)]["latency"].values())


# ---- pacing: the panel's loop against a display


def test_shared_memory_says_when_each_of_its_newest_frames_landed():
    from tools.picture_spike import transports as T2

    name = f"ps-sig-{time.monotonic_ns() % 10**9}"
    ring = C.ShmRing(name, (4, 2), create=True)
    try:
        for k in range(C.SIGNALS + 3):
            ring.write(np.full(32, k, np.uint8))
        got = ring.signals(C.SIGNALS)
        assert [q for q, _, _ in got] == [C.SIGNALS + 1, C.SIGNALS + 2, C.SIGNALS + 3]
        assert [s for _, s, _ in got] == [C.unstamp(bytes([k] * 4)) for k in range(C.SIGNALS, C.SIGNALS + 3)]
        assert all(a <= b for (_, _, a), (_, _, b) in pairwise(got))
        heard = []
        reader = T2.ShmIn({"shm": name}, None, pace=SimpleNamespace(signal=heard.append))
        reader.frame()
        assert reader.signalled == C.SIGNALS + 3 and len(heard) == C.SIGNALS
        assert heard[-1] == pytest.approx(got[-1][2] / 1e9)
        assert reader.landed[got[-1][1]] == got[-1][2]
        reader.close()
    finally:
        ring.close()


def test_a_simulated_display_shows_the_newest_frame_at_each_refresh_and_waits_only_with_vsync():
    from tools.picture_spike import pacing as P

    d = P.SimDisplay(hz=100.0, seed=1)
    d.t0, d.period = 0.0, 0.01
    d.log = [(1, 1_000_000), (2, 3_000_000), (3, 12_000_000), (4, 25_000_000)]
    assert d.shown(40_000_000) == [(2, 10_000_000), (3, 20_000_000), (4, 30_000_000)]
    v = P.SimDisplay(hz=100.0, vrr=True)
    v.log = list(d.log)
    assert [k for k, _ in v.shown(40_000_000)] == [1, 2, 3, 4]      # following its content
    s = P.SimDisplay(hz=50.0)
    t0 = time.monotonic()
    s.swap(1)
    assert time.monotonic() - t0 < 0.01                              # interval 0: at once
    s.swap_interval(1)
    s.swap(2)
    assert abs((time.monotonic() - s.t0) / s.period - round((time.monotonic() - s.t0) / s.period)) < 0.2


def _pacing_log(shown_frames, frame_seq, pace="vsync"):
    pub = {q: q * 16_000_000 for q in range(1, 31)}
    reads = {k: k * 16_000_000 + 8_000_000 for k in range(1, 31)}
    return {"first": 1, "last": 30, "published": {"onair": {str(q): t for q, t in pub.items()}},
            "readers_log": [{"index": 0, "cpu_ms": [2.0] * 30,
                             "times": {"read": {str(k): t for k, t in reads.items()},
                                       "swapped": {str(k): t + 4_000_000 for k, t in reads.items()}},
                             "frame_seq": {str(k): q for k, q in frame_seq.items()},
                             "shown": shown_frames}]}


def test_a_pacing_cells_summary_counts_frames_seen_on_screen_and_the_rate():
    from tools.picture_spike import pacing as P

    every_other = {k: k - (k % 2) or 1 for k in range(1, 31)}       # 1, 2, 2, 4, 4, …
    log = _pacing_log([(k, k * 16_000_000 + 20_000_000) for k in range(1, 31)], every_other)
    cell = {"pace": "vsync", "inset": "on", "hz": 60.0}
    got = P.summarise(log, cell)
    assert got["seen"] == pytest.approx(16 / 30, abs=0.01)
    assert got["read_ms"][0] == pytest.approx(8.0)
    assert got["swap_ms"][0] == pytest.approx(12.0)
    assert got["on_screen"] == got["seen"]
    assert got["hz"] == pytest.approx(62.5)
    assert got["cpu_ms"] == 2.0 and got["missed"] == 0
    assert "| vsync | on | 53.3 %" in P.report({"args": vars(P.parse([])) | {"spike": 0}, "cells": [got]})


def test_a_pacing_cell_runs_end_to_end_with_shared_memory_and_a_simulated_display(tmp_path):
    from tools.picture_spike import pacing as P

    out = tmp_path / "pp.json"
    assert P.main(["--paces", "paced,late", "--seconds", "1", "--work", "1", "--option", "s3",
                   "--display", "sim", "--json", str(out)]) == 0
    import json

    cells = json.loads(out.read_text())["cells"]
    assert [c["pace"] for c in cells] == ["paced", "late"]
    for c in cells:
        assert not c.get("error"), c
        # frames published, read and shown, each only after it was published: how many
        # depends on what the runner gives the processes, which the live test below measures
        pub, seen, shown, ran = c["published"], c["seen_n"], c["on_screen_n"], c["frames_in"]
        assert pub > 0 and 0 < seen <= pub and 0 < shown <= seen and ran > 1, c
        assert c["read_ms"][0] >= 0 and c["screen_ms"][0] >= 0, c


@pytest.mark.live
def test_a_pacing_cell_on_a_calm_machine_reads_and_shows_most_frames_at_the_displays_rate(tmp_path):
    """How well it keeps pace: real processes on the machine's own clock, so
    a live test, one at a time and never beside a loaded run."""
    import json

    from tools.picture_spike import pacing as P

    out = tmp_path / "pp.json"
    assert P.main(["--paces", "paced,late", "--seconds", "3", "--work", "1", "--option", "s3",
                   "--display", "sim", "--json", str(out)]) == 0
    for c in json.loads(out.read_text())["cells"]:
        assert not c.get("error"), c
        assert c["seen"] > 0.5 and c["hz"] > 40 and c["on_screen"] > 0.5, c


@pytest.mark.live
@pytest.mark.skipif(not C.MACOS, reason="Syphon needs macOS")
def test_a_panel_over_syphon_reads_the_frames_the_engine_drew_not_ones_it_drew_before(gl_window_ok, tmp_path):
    """By the stamp drawn into each frame: a signal comes for a frame whose
    drawing never left the engine's context just the same."""
    import json

    from tools.picture_spike import pacing as P

    out = tmp_path / "pp.json"
    assert P.main(["--paces", "paced", "--seconds", "2", "--work", "1", "--option", "s1",
                   "--display", "sim", "--json", str(out)]) == 0
    (cell,) = json.loads(out.read_text())["cells"]
    assert not cell.get("error"), cell
    assert cell["seen"] > 0.8, cell
