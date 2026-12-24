"""Recording output 1 to a file: the crop of a frame to a preset's shape,
the frames' slots on the file's 60 fps grid, the picture as NV12 in BT.709
limited range drawn on the GPU, a recording that never makes the frame
wait, the file a player reads back at the preset's size, rate and colour
tags with its sound, the sound choices, this Mac's choice kept, and the
folder a whole file is moved into."""

from __future__ import annotations

import queue
import threading
import time
from itertools import pairwise
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace import machinestore
from hyperspace.media import record
from hyperspace.media.record import PRESETS, Pace, Recorder, cover, preset_of

moderngl = pytest.importorskip("moderngl")


# ---- the reference: what the GPU pass must produce


def _nv12_reference(rgb: np.ndarray) -> np.ndarray:
    """NV12 of `rgb` (h × w × 3 floats 0–1, rows top first) at its own
    size, BT.709 limited range, chroma the 2×2 blocks' means."""
    h, w, _ = rgb.shape
    ky = np.array([0.2126, 0.7152, 0.0722])
    y = 16 + 219 * (rgb @ ky)
    blk = rgb.reshape(h // 2, 2, w // 2, 2, 3).mean(axis=(1, 3))
    by = blk @ ky
    u = 128 + 224 * (blk[..., 2] - by) / 1.8556
    v = 128 + 224 * (blk[..., 0] - by) / 1.5748
    uv = np.stack([u, v], axis=-1).reshape(h // 2, w)
    return np.clip(np.round(np.concatenate([y, uv])), 0, 255).astype(np.uint8)


def _texture(ctx, rgb_top_first: np.ndarray):
    """An RGBA8 texture holding `rgb_top_first` with GL's rows (bottom first)."""
    h, w, _ = rgb_top_first.shape
    a = np.concatenate([rgb_top_first, np.ones((h, w, 1))], axis=-1)
    data = np.round(a[::-1] * 255).astype(np.uint8)
    return ctx.texture((w, h), 4, data.tobytes())


def _blocks(w: int, h: int, seed: int = 3) -> np.ndarray:
    """A picture of flat 2×2 blocks, so every tap of a 1:1 pass reads one colour."""
    rng = np.random.default_rng(seed)
    small = rng.integers(0, 256, (h // 2, w // 2, 3)) / 255.0
    return small.repeat(2, axis=0).repeat(2, axis=1)


# ---- the crop and the grid


def test_the_crop_is_the_centred_rect_of_the_presets_shape():
    reel, hd = preset_of("reel"), preset_of("hd")
    assert reel.size == (1080, 1920) and hd.size == (1920, 1080)
    assert reel.fps == hd.fps == 60
    x, y, w, h = cover((1920, 1080), reel.size)
    assert (round(w), h) == (608, 1080) and abs(x - (1920 - w) / 2) < 1e-9 and y == 0
    assert cover((1920, 1080), hd.size) == (0.0, 0.0, 1920.0, 1080.0)
    x, y, w, h = cover((1000, 1000), hd.size)               # taller than 16:9: rows cut
    assert (x, w) == (0.0, 1000.0) and abs(h - 562.5) < 1e-9 and abs(y - 218.75) < 1e-9
    assert preset_of("nonsense").key == record.DEFAULT_PRESET


def test_the_note_says_the_crop_and_its_scale():
    rec = Recorder()
    rec.preset = preset_of("reel")
    assert rec.note((1920, 1080)) == "crop 608×1080 → 1080×1920, 1.8× up"
    assert rec.note((3840, 2160)) == "crop 1215×2160 → 1080×1920, 1.1× down"
    rec.preset = preset_of("hd")
    assert rec.note((1920, 1080)) == "1920×1080 → 1920×1080, 1:1"
    assert rec.note((0, 0)) == "" and rec.note(None) == ""     # no frame drawn yet


def test_a_steady_display_gives_one_slot_a_frame_whatever_its_jitter():
    p = Pace(60)
    rng = np.random.default_rng(1)
    ts = np.arange(600) / 60.0 + rng.uniform(-0.006, 0.006, 600)
    slots = [p.slot(t) for t in ts]
    assert slots == list(range(600))


def test_a_faster_display_skips_frames_and_a_slower_one_leaves_gaps():
    p = Pace(60)
    slots = [p.slot(k / 120.0) for k in range(240)]
    taken = [s for s in slots if s is not None]
    assert taken == list(range(len(taken))) and 119 <= len(taken) <= 121
    p = Pace(60)
    slots = [p.slot(k / 30.0) for k in range(60)]           # a 30 fps frame: every other slot
    assert slots[0] == 0 and slots[-1] == 118
    assert all(b - a == 2 for a, b in pairwise(slots[2:]))


def test_a_display_a_little_slow_fills_one_slot_now_and_then():
    p = Pace(60)
    slots = [p.slot(k / 59.94) for k in range(59 * 60)]     # a minute at 59.94
    gaps = sum(1 for a, b in pairwise(slots) if b - a > 1)
    assert slots[-1] - slots[0] == pytest.approx((len(slots) - 1) * 60 / 59.94, abs=2)
    assert 1 <= gaps <= 4                                   # ~3.5 slots a minute


# ---- the GPU pass


@pytest.mark.parametrize("size", [(64, 36), (36, 64)], ids=["landscape", "portrait"])
def test_the_pass_draws_bt709_limited_nv12_rows_top_first(ctx, size):
    """At 1:1 the pass is the reference conversion, to within one code."""
    w, h = size
    pic = _blocks(w, h)
    tex = _texture(ctx, pic)
    p = record.Nv12Pass(ctx, (w, h))
    p.draw(tex)
    got = np.frombuffer(p.tex.read(alignment=1), np.uint8).reshape(h * 3 // 2, w)
    want = _nv12_reference(pic)
    assert ctx.error == "GL_NO_ERROR"
    assert np.abs(got.astype(int) - want).max() <= 1
    # black, white: the ends of limited range
    for c, y, uv in ((0.0, 16, 128), (1.0, 235, 128)):
        p.draw(_texture(ctx, np.full((h, w, 3), c)))
        g = np.frombuffer(p.tex.read(alignment=1), np.uint8).reshape(h * 3 // 2, w)
        assert set(np.unique(g[:h])) == {y} and set(np.unique(g[h:])) == {uv}
    p.release()


def test_the_pass_crops_a_landscape_frame_to_the_centre_of_a_portrait_file(ctx):
    """A 16:9 frame whose centre third is red and the rest blue: a 9:16 file
    is all red, row 0 the frame's top."""
    w, h = 96, 54
    pic = np.zeros((h, w, 3))
    pic[..., 2] = 1.0
    pic[:, 24:72] = (1.0, 0.0, 0.0)          # the centre 48 columns, wider than the crop's 30
    pic[:2, 24:72] = (0.0, 1.0, 0.0)         # its top two rows green
    p = record.Nv12Pass(ctx, (18, 32))
    p.draw(_texture(ctx, pic))
    g = np.frombuffer(p.tex.read(alignment=1), np.uint8).reshape(48, 18)
    red_y = round(16 + 219 * 0.2126)
    green_y = round(16 + 219 * 0.7152)
    assert abs(int(g[0].mean()) - green_y) <= 30           # the top: green, scaled 32/54
    assert np.all(np.abs(g[4:32].astype(int) - red_y) <= 1)
    p.release()


# ---- recording: the frame never waits, the file is what was asked


class _Clock:
    def __init__(self):
        self.t = 100.0

    def __call__(self):
        return self.t


def _engine(blocks: dict, rates: dict | None = None):
    return SimpleNamespace(blocks=blocks, rates=rates or {k: 48_000.0 for k in blocks},
                           buses={}, on=False)


@pytest.fixture
def roomy(monkeypatch):
    """A pool no software encoder here runs dry: a file test drops nothing."""
    monkeypatch.setattr(record, "POOL", 400)


def _record(ctx, tmp_path, frames: int, *, preset="hd", fps_display=60.0, audio="",
            engine=None, src=(64, 36), every=None, codecs=("libx264",)):
    clock = _Clock()
    rec = Recorder(ctx, tmp_path / "out", clock=clock, codecs=codecs)
    rec.preset, rec.audio = preset_of(preset), audio
    rec.ask(True)
    assert rec.take(ctx) and rec.on
    rng = np.random.default_rng(0)
    tex = _texture(ctx, _blocks(*src))
    for k in range(frames):
        if every is not None:
            every(k, rec, tex)
        if engine is not None:
            rec.hear(engine)
        rec.publish(tex, clock.t)
        clock.t += 1.0 / fps_display + rng.uniform(-0.002, 0.002)
    rec.ask(False)
    assert rec.take(ctx) and not rec.on
    w = rec._finishing[0]
    w.thread.join(20)
    rec._reap()
    return rec, w


@pytest.mark.slow
def test_a_recording_is_a_60fps_file_of_the_presets_size_and_colour(ctx, tmp_path, roomy):
    av = pytest.importorskip("av")
    rec, w = _record(ctx, tmp_path, 90, preset="reel")
    assert not w.error, w.error
    assert w.path.exists() and not w.part.exists()
    assert rec.last.startswith("saved ") and str(w.path) in rec.last
    with av.open(str(w.path)) as f:
        s = f.streams.video[0]
        cc = s.codec_context
        assert (cc.width, cc.height) == (1080, 1920)
        assert s.average_rate == 60
        assert (cc.colorspace, cc.color_primaries, cc.color_trc, cc.color_range) == (1, 1, 1, 1)
        n = sum(1 for _ in f.decode(video=0))
    assert n == w.frames == 90 and w.filled == 0 and rec.dropped == 0
    assert not f.streams.audio


@pytest.mark.slow
def test_a_slow_frame_leaves_a_gap_filled_with_the_frame_before(ctx, tmp_path, roomy):
    av = pytest.importorskip("av")

    def stall(k, rec, tex):
        if k == 30:
            rec.clock.t += 0.05                       # three slots late
    rec, w = _record(ctx, tmp_path, 60, every=stall)
    with av.open(str(w.path)) as f:
        n = sum(1 for _ in f.decode(video=0))
    assert w.filled == 3 and n == 63 and rec.dropped == 0


@pytest.mark.slow
def test_the_chosen_sound_is_in_the_file_and_an_absent_one_is_silence(ctx, tmp_path, roomy):
    av = pytest.importorskip("av")
    t = np.arange(800) / 48_000.0
    tone = np.stack([np.sin(2 * np.pi * 440 * t), np.sin(2 * np.pi * 440 * t)], axis=1)
    eng = _engine({"mic": tone}, {"mic": 48_000.0})
    _rec, w = _record(ctx, tmp_path, 120, audio="bus:mic", engine=eng)
    assert not w.error, w.error
    with av.open(str(w.path)) as f:
        a = f.streams.audio[0]
        assert a.codec_context.sample_rate == 48_000 and a.codec_context.channels == 2
        pcm = np.concatenate([fr.to_ndarray() for fr in f.decode(audio=0)], axis=1)
    assert pcm.shape[1] == pytest.approx(120 * 800, abs=4096)
    assert np.abs(pcm).max() > 0.5
    # a source that is not there: as long, silent
    _rec, w = _record(ctx, tmp_path, 120, audio="bus:gone", engine=_engine({}))
    with av.open(str(w.path)) as f:
        pcm = np.concatenate([fr.to_ndarray() for fr in f.decode(audio=0)], axis=1)
    assert pcm.shape[1] == pytest.approx(48_000 * 119 / 60, abs=4096)
    assert np.abs(pcm).max() < 1e-3


@pytest.mark.slow
def test_a_writer_that_cannot_keep_up_drops_frames_and_the_frame_never_waits(
        ctx, tmp_path, monkeypatch):
    """With the writer held before it opens the file, every frame past the
    pool is dropped and counted, and the frame thread never waits on it;
    let go, the writer still finishes the file."""
    gate = threading.Event()
    real = record._Writer._open

    def held(self, av):
        gate.wait(10)
        return real(self, av)
    monkeypatch.setattr(record._Writer, "_open", held)
    clock = _Clock()
    rec = Recorder(ctx, tmp_path / "out", clock=clock, codecs=("libx264",))
    rec.preset = preset_of("hd")
    rec.ask(True)
    rec.take(ctx)
    tex = _texture(ctx, _blocks(64, 36))
    t0 = time.perf_counter()
    for _ in range(40):
        rec.publish(tex, clock.t)
        clock.t += 1 / 60
    spent = time.perf_counter() - t0
    assert rec.dropped == 40 - 1 - record.POOL          # the last frame read is still pending
    assert spent < 5                                    # the held writer cost the frames nothing
    gate.set()
    rec.ask(False)
    rec.take(ctx)
    rec._finishing[0].thread.join(20)
    rec._reap()
    assert rec._finishing == [] and rec.last.startswith("saved")


@pytest.mark.slow
def test_no_encoder_is_an_error_said_and_no_file(ctx, tmp_path, capsys):
    pytest.importorskip("av")
    rec, w = _record(ctx, tmp_path, 10, codecs=("no_such_encoder",))
    assert "no H.264 encoder opened" in w.error
    assert rec.last.startswith("error: ") and "no H.264 encoder" in capsys.readouterr().err
    assert not list((tmp_path / "out").glob("*.mp4"))


# ---- asking, choosing, the line


def test_an_ask_is_carried_out_on_the_next_frame_only(ctx, tmp_path):
    rec = Recorder(ctx, tmp_path, codecs=("libx264",))
    assert not rec.recording and not rec.take(ctx)
    rec.ask(True)
    assert rec.recording and not rec.on
    rec.take(ctx)
    assert rec.on and rec.line().startswith(f"REC {rec.preset.key} 00:00")
    rec.ask(True)
    assert rec.take(ctx) and rec.on                    # asked again: nothing changes
    rec.ask(False)
    rec.take(ctx)
    assert not rec.on
    rec.close()
    assert rec.last == "nothing recorded"


def test_the_choice_is_this_macs_and_stands_at_the_next_launch(tmp_path, monkeypatch):
    monkeypatch.setattr(record.pool, "submit", lambda fn, *a: fn(*a))
    rec = Recorder(home=tmp_path)
    assert rec.preset.key == "reel" and rec.audio == ""
    rec.choose(preset="hd", audio="device:BlackHole 2ch")
    again = Recorder(home=tmp_path)
    assert again.preset.key == "hd" and again.audio == "device:BlackHole 2ch"
    assert machinestore.read(tmp_path, machinestore.RECORD) == {
        "preset": "hd", "audio": "device:BlackHole 2ch"}
    machinestore.write(tmp_path, machinestore.RECORD, {"preset": 3})
    assert Recorder(home=tmp_path).preset.key == "reel"


def test_the_sound_choices_are_none_the_engines_sources_and_every_input_device():
    eng = SimpleNamespace(on=True, label="BlackHole 2ch", mode="mic",
                          buses={"mic": None, "desk": None})
    devices = [{"name": "BlackHole 2ch"}, {"name": "MacBook Pro Microphone"}]
    keys = [k for k, _ in record.audio_choices(eng, devices)]
    assert keys == ["", "bus:audio", "bus:desk", "bus:mic",
                    "device:BlackHole 2ch", "device:MacBook Pro Microphone"]
    assert record.audio_choices(None) == [("", "No sound")]
    assert record.choice_label("device:X") == "device: X"


def test_record_on_asks_and_is_never_saved():
    from hyperspace.params import Registry
    reg = Registry()
    rec = Recorder()
    record.register(reg, rec)
    p = reg[record.RECORD_ON]
    assert not p.persist and not p.modulatable
    p.set(True)
    assert rec.asked is True and p.value
    p.set(False)
    assert rec.asked is False


def test_every_preset_is_even_sized_at_60fps():
    for p in PRESETS:
        assert p.fps == 60 and p.size[0] % 2 == 0 and p.size[1] % 2 == 0


# ---- where the file goes


def test_the_folder_is_the_configs_else_the_librarys_else_this_macs(tmp_path):
    home, lib = tmp_path / "home", tmp_path / "drive"
    assert record.record_folder({"record": {"folder": "/x/clips"}}, home, lib) == Path("/x/clips")
    assert record.record_folder({"record": {"folder": "clips"}}, home, lib) == home / "clips"
    assert record.record_folder({"record": {"folder": ""}}, home, lib) == lib / record.SHARED
    assert record.record_folder({}, home, None) is None


def _written(tmp_path, folder: Path) -> record._Writer:
    """A writer whose file was written whole in `tmp_path/work`, bound for `folder`."""
    w = record._Writer(folder / "a.mp4", PRESETS[0], False, None, work=tmp_path / "work")
    w.jobs.put(("end",))
    w.thread.join(5)
    w.work.mkdir()
    w.part.write_bytes(b"whole")
    w.frames = 1
    w._finish(True)
    return w


def test_with_no_folder_a_recording_stays_where_it_was_made(ctx, tmp_path, capsys):
    rec = Recorder(ctx, None, codecs=("libx264",), work=tmp_path / "made")
    rec.ask(True)
    rec.take(ctx)
    assert rec.on and rec._writer.path.parent == rec._writer.work == tmp_path / "made"
    rec.ask(False)
    rec.take(ctx)
    none = Recorder(ctx, None)
    none.ask(True)
    none.take(ctx)
    assert not none.on and "no folder" in none.last and "no folder" in capsys.readouterr().err


def test_a_whole_file_is_moved_from_this_macs_disk_into_the_folder(tmp_path):
    w = _written(tmp_path, tmp_path / "drive" / "recordings")
    assert w.saved == w.path and w.path.read_bytes() == b"whole" and not w.kept
    assert list(w.work.iterdir()) == [] and [p.name for p in w.path.parent.iterdir()] == ["a.mp4"]


def test_a_folder_that_cannot_be_reached_leaves_the_file_where_it_was_written(tmp_path, capsys):
    (tmp_path / "gone").write_text("a file where the folder's parent should be")
    w = _written(tmp_path, tmp_path / "gone" / "recordings")
    assert w.saved == w.work / "a.mp4" and w.saved.read_bytes() == b"whole" and not w.error
    assert "could not reach" in w.kept
    rec = Recorder(folder=w.path.parent, work=w.work)
    rec.notes = []
    rec._finishing.append(w)
    rec._reap()
    assert rec.last.startswith(f"saved {w.saved}") and "could not reach" in rec.last
    assert rec.notes and "a.mp4" in rec.notes[0] and "could not reach" in capsys.readouterr().err


@pytest.mark.slow
def test_the_folder_holds_nothing_of_a_recording_until_the_file_is_whole(ctx, tmp_path, roomy):
    pytest.importorskip("av")
    clock = _Clock()
    rec = Recorder(ctx, tmp_path / "drive", clock=clock, codecs=("libx264",), work=tmp_path / "work")
    rec.preset = preset_of("hd")
    rec.ask(True)
    rec.take(ctx)
    tex = _texture(ctx, _blocks(64, 36))
    for _ in range(30):
        rec.publish(tex, clock.t)
        clock.t += 1.0 / 60.0
    w = rec._writer
    deadline = time.time() + 20
    while not w.part.exists() and time.time() < deadline:
        time.sleep(0.01)
    assert w.part.parent == tmp_path / "work" and not (tmp_path / "drive").exists()
    rec.ask(False)
    rec.take(ctx)
    w.thread.join(20)
    rec._reap()
    assert not w.error, w.error
    assert w.saved == w.path and w.path.parent == tmp_path / "drive"
    assert list((tmp_path / "work").iterdir()) == [] and str(w.path) in rec.last


@pytest.mark.slow
def test_a_recording_whose_encoder_still_loads_starts_when_it_is_in_and_drops_nothing(
        ctx, tmp_path, monkeypatch):
    pytest.importorskip("av")
    from hyperspace.media import live

    loaded, real = threading.Event(), live.need

    def need(lib):
        if lib == "av":
            loaded.wait(10)                      # its first import, warming in a child
        return real(lib)

    monkeypatch.setattr(live, "need", need)
    clock = _Clock()
    rec = Recorder(ctx, tmp_path / "out", clock=clock, codecs=("libx264",))
    rec.ask(True)
    assert rec.take(ctx)
    tex = _texture(ctx, _blocks(64, 36))
    for _ in range(40):                          # more frames than the pool holds
        rec.publish(tex, clock.t)
        clock.t += 1 / 60
    assert rec.status == record.STARTING and rec.dropped == 0 and rec.elapsed() > 0
    loaded.set()
    rec._writer.ready.wait(10)
    for _ in range(30):
        rec.publish(tex, clock.t)
        clock.t += 1 / 60
        time.sleep(0.002)
    assert rec.status == "recording" and rec.elapsed() == pytest.approx(30 / 60, abs=0.02)
    rec.ask(False)
    assert rec.take(ctx)
    w = rec._finishing[0]
    w.thread.join(20)
    assert not w.error and rec.dropped == 0 and 28 <= w.frames <= 31


def test_the_sound_heard_while_the_encoder_loads_is_no_part_of_the_clip():
    class Capture:
        def __init__(self):
            self.blocks = []

        def drain(self):
            got, self.blocks = self.blocks, []
            return np.concatenate(got) if got else np.empty((0, 1), np.float32), 48000.0

    rec = Recorder()
    cap = rec._capture = Capture()
    jobs = queue.Queue()
    rec._writer = SimpleNamespace(sound=True, ready=threading.Event(), preset=preset_of("hd"), jobs=jobs,
                                  error="")
    rec.on, rec.audio = True, "device:mic"
    for _ in range(3):
        cap.blocks.append(np.full((480, 1), 0.9, np.float32))     # a clap before the clip
        rec.hear(None)
    assert jobs.empty() and rec.status == record.STARTING
    cap.blocks.append(np.full((480, 1), 0.9, np.float32))
    rec._writer.ready.set()
    rec.hear(None)                                                 # the clip starts: the backlog goes
    assert jobs.empty() and rec.status == "recording"
    cap.blocks.append(np.full((480, 1), 0.1, np.float32))
    rec.hear(None)
    (kind, got, _rate) = jobs.get_nowait()
    assert kind == "a" and len(got) == 480 and float(got.max()) == pytest.approx(0.1)
