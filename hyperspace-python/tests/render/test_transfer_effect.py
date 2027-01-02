"""The Transfer effect: footage and a live control go to its worker, each frame of
footage is prepared once, and the whole clip ahead while Prepare is on. Its prompt
is the patch's own, and its strip is knobs with what is played first."""

from __future__ import annotations

import hashlib
import http.server
import os
import threading
import time
from types import SimpleNamespace as NS

import numpy as np
import pytest
from support.graph_faces import _faces, _fbo, _px
from support.transfer_effect import Net, clip, job, net

from hyperspace import app, fx, gpu, transferhook
from hyperspace import graph as G
from hyperspace import transferclip as tc
from hyperspace import transferweights as tw
from hyperspace.deck import WANTS
from hyperspace.fx import FxState
from hyperspace.media.channels import Channels
from hyperspace.media.source import READY
from hyperspace.params import Registry
from hyperspace.transferwork import LIVE, PREPARED, Desk, TransferWorker

FOOTAGE = np.full((6, 8, 4), 7, np.uint8)
CONTROL = np.full((4, 4, 4), 200, np.uint8)
MOST = 1 << 30


def _at(path, seconds=0.0, duration=2.0, **over):
    return {"path": str(path), "at": seconds, "duration": duration, "fit": 0, **over}


@pytest.fixture
def film(tmp_path):
    return clip(tmp_path / "film.mp4")


# ---- the footage's file

def test_a_clips_picture_is_the_one_on_show_then_wherever_it_is_asked_from(film):
    read = tc.Reader(str(film))
    for k in (0, 5, 6, 15, 2, 99):
        assert abs(int(read.at(k / 8 + 0.01)[12, 16, 0]) - 10 * min(k, 15)) <= 4, k
    read.close()


def test_a_still_is_one_frame(tmp_path):
    from PIL import Image

    Image.new("RGB", (20, 10), (9, 90, 200)).save(tmp_path / "still.png")
    assert tc.Reader(str(tmp_path / "still.png")).at(3.0)[5, 5].tolist() == [9, 90, 200]
    assert tc.frames_of(0.0) == 1 and tc.frame_at(7.0, 0.0) == 0


def test_the_prepared_frames_cover_the_clip_to_its_end():
    assert tc.frames_of(2.0) == 16 and tc.frame_at(0.06, 2.0) == 0 and tc.frame_at(0.07, 2.0) == 1
    assert tc.frame_at(1.99, 2.0) == 15


def test_footage_fills_the_frame_as_its_channels_fit_does():
    a = np.zeros((10, 20, 3), np.uint8)
    a[:, :10] = 200                                     # its left half light
    cover, contain, stretch = (tc.fitted(a, (10, 10), f) for f in (tc.COVER, tc.CONTAIN, tc.STRETCH))
    assert cover.shape == contain.shape == stretch.shape == (10, 10, 3)
    assert contain[0].max() == 0 and contain[5, 1, 0] > 190         # bars over and under it
    assert stretch[0, 1, 0] > 190 and stretch[0, 8, 0] < 10
    assert cover[0, 1, 0] > 190 and cover[0, 8, 0] < 10             # the middle of it, half and half


def test_cover_takes_a_picture_of_any_shape_to_any_size():
    for w, h in ((1000, 1000), (853, 480), (101, 333), (1920, 1080)):
        for size in ((1152, 720), (1124, 720), (720, 1280), (33, 91)):
            for fit in (tc.COVER, tc.CONTAIN, tc.STRETCH):
                assert tc.fitted(np.zeros((h, w, 3), np.uint8), size, fit).shape == (size[1], size[0], 3)


def test_a_gif_moves_as_its_channel_plays_it(tmp_path):
    from PIL import Image

    one, two = (Image.new("RGB", (32, 32), c) for c in ((250, 0, 0), (0, 0, 250)))
    one.save(tmp_path / "a.gif", save_all=True, append_images=[two], duration=500)
    read = tc.Reader(str(tmp_path / "a.gif"))
    assert read.at(0.1)[9, 9, 0] > 200 and read.at(0.7)[9, 9, 2] > 200
    read.close()


# ---- what the process keeps

def test_a_frame_is_prepared_once_however_often_the_control_moves(film, tmp_path):
    n = Net()
    d = Desk(n, tmp_path / "cache", MOST)
    a = d.frame(FOOTAGE, CONTROL, job(clip=_at(film, 0.5)))
    b = d.frame(FOOTAGE, CONTROL // 2, job(clip=_at(film, 0.52)))
    assert n.prepared == 1 and abs(int(a[0, 0, 0]) - 40) <= 4       # the file's picture, not the one handed over
    assert a[0, 0, 1] == 200 and b[0, 0, 1] == 100
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film, 0.5), prompt="ferns"))
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film, 0.5), freedom=0.9))
    assert n.prepared == 3
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film, 0.5)))             # a setting turned back: still there
    assert n.prepared == 3


def test_live_footage_is_prepared_again_only_when_its_picture_changes(tmp_path):
    n = Net()
    d = Desk(n, tmp_path, MOST)
    for _ in range(3):
        assert d.frame(FOOTAGE, CONTROL, job(prepare=True))[0, 0, 0] == 7
    assert n.prepared == 1 and not d.busy() and d.words() == LIVE
    d.frame(FOOTAGE + 1, CONTROL, job())
    assert n.prepared == 2


def test_smoothing_keeps_some_of_the_last_push(tmp_path):
    d = Desk(Net(), tmp_path, MOST)
    d.frame(FOOTAGE, CONTROL, job())
    assert d.frame(FOOTAGE, CONTROL * 0, job(smoothing=0.75))[0, 0, 1] == 150
    d.forget()                                                      # another patch: nothing of the last
    assert d.frame(FOOTAGE, CONTROL * 0, job(smoothing=0.75))[0, 0, 1] == 0


def test_prepare_makes_the_whole_clip_ready_and_the_next_run_finds_it(film, tmp_path):
    n, cache = Net(), tmp_path / "cache"
    d = Desk(n, cache, MOST)
    ask = job(clip=_at(film, 1.0), prepare=True)
    d.frame(FOOTAGE, CONTROL, ask)
    assert d.busy() and d.words() == "preparing the clip: 0 of 16"
    d.ahead()
    d.ahead()
    assert d.have == {8, 9} and d.words() == "preparing the clip: 2 of 16"     # from where the footage is
    while d.busy():
        d.ahead()
    d.frame(FOOTAGE, CONTROL, ask)
    assert not d.busy() and d.words() == PREPARED and n.prepared == 16
    later = Net()
    d = Desk(later, cache, MOST)
    assert abs(int(d.frame(FOOTAGE, CONTROL, ask)[0, 0, 0]) - 80) <= 4
    assert later.prepared == 0 and d.words() == PREPARED


def test_turned_off_part_way_it_stops_and_says_how_far_it_came(film, tmp_path):
    d = Desk(Net(), tmp_path / "cache", MOST)
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film), prepare=True))
    d.ahead()
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film)))
    assert not d.busy() and d.words() == "1 of 16 frames prepared"


def test_a_file_cut_short_is_prepared_again(film, tmp_path):
    n, ask = Net(), job(clip=_at(film), prepare=True)
    d = Desk(n, tmp_path / "cache", MOST)
    d.frame(FOOTAGE, CONTROL, ask)
    d.ahead()
    next((tmp_path / "cache").rglob("000000.pt")).write_bytes(b"")
    n = Net()
    Desk(n, tmp_path / "cache", MOST).frame(FOOTAGE, CONTROL, ask)
    assert n.prepared == 1


def test_a_clip_larger_than_the_cache_is_prepared_as_far_as_it_goes(film, tmp_path):
    cache = tmp_path / "cache"
    d = Desk(Net(), cache, 5000)
    ask = job(clip=_at(film), prepare=True)
    for _ in range(3):
        d.frame(FOOTAGE, CONTROL, ask)
        while d.busy():
            d.ahead()
    assert d.have == {0, 1, 2, 3, 4} and "cache is full" in d.words()


def test_a_file_replaced_in_place_is_read_again(tmp_path):
    from PIL import Image

    d, at = Desk(Net(), tmp_path / "cache", MOST), tmp_path / "a.png"
    for i, grey in enumerate((40, 200)):
        Image.new("RGB", (32, 32), (grey,) * 3).save(at)
        os.utime(at, (i + 1, i + 1))
        ask = job(clip=_at(at, duration=0.0), prepare=True)
        assert d.frame(FOOTAGE, CONTROL, ask)[0, 0, 0] == grey
        d.ahead()
    later = Desk(Net(), tmp_path / "cache", MOST)
    assert later.frame(FOOTAGE, CONTROL, ask)[0, 0, 0] == 200 and later.net.prepared == 0


def test_the_first_clip_is_prepared_with_no_cache_there_yet(film, tmp_path):
    d = Desk(Net(), tmp_path / "home" / "media-cache" / "transfer", MOST)
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film), prepare=True))
    d.ahead()
    assert d.have == {0} and not d.full


def test_playing_a_clip_counts_as_using_it(film, tmp_path):
    cache = tmp_path / "cache"
    d, folders = Desk(Net(), cache, MOST), {}
    for i, prompt in enumerate(("a", "b")):
        d.frame(FOOTAGE, CONTROL, job(clip=_at(film), prepare=True, prompt=prompt))
        d.ahead()
        folders[prompt] = d.at[0]
        os.utime(d.at[0], (i, i))
    d.frame(FOOTAGE, CONTROL, job(clip=_at(film), prompt="a"))
    tc.make_room(cache, cache / "c", 1000, tc.size_of(folders["a"]) + 1000)
    assert folders["a"].exists() and not folders["b"].exists()


def test_the_clip_least_lately_used_makes_room(tmp_path):
    for i, name in enumerate(("old", "new", "mine")):
        (tmp_path / name).mkdir()
        (tmp_path / name / "000000.pt").write_bytes(b"x" * 100)
        os.utime(tmp_path / name, (i, i))
    assert tc.make_room(tmp_path, tmp_path / "mine", 150, 400) == 150
    assert not (tmp_path / "old").exists() and (tmp_path / "new").exists()


# ---- the process

def _wait(done, timeout=20.0):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if got := done():
            return got
        time.sleep(0.01)
    raise AssertionError("timed out")


@pytest.mark.slow
def test_the_process_draws_the_right_way_up_and_prepares_between_pictures(film, tmp_path):
    w = TransferWorker({"weights_dir": str(tmp_path), "cache_dir": str(tmp_path / "cache")}, make=net)
    try:
        a = np.zeros((10, 8, 4), np.uint8)
        a[5] = 90                                       # GL's rows run up: the footage's top one
        a[6:, :4] = 200
        ask = {k: v for k, v in job(clip=_at(film), prepare=True).items() if k != "run"}
        w.submit(a.tobytes(), 1, {**ask, "clip": None})
        out, index = _wait(w.latest)
        assert index == 1 and out.shape == (6, 8, 4) and out[0, 0].tolist()[:2] == [90, 200]
        assert LIVE in w.words() and "on the CPU" in w.words()
        for i in range(2, 400):
            w.submit(a.tobytes(), i, ask)
            _wait(lambda i=i: w.latest()[1] == i)
            if PREPARED in w.words():
                break
            time.sleep(0.01)
        assert PREPARED in w.words() and len(list((tmp_path / "cache").rglob("*.pt"))) == 16
    finally:
        w.close()


def test_the_worker_is_made_with_the_app_unless_it_is_off(tmp_path):
    assert app._open_transfer({}) is None and app._open_transfer({"transfer": {"enabled": False}}) is None
    w = app._open_transfer({"transfer": {"enabled": True, "weights_dir": str(tmp_path)}})
    assert isinstance(w, TransferWorker) and w.starts == 0 and w.cfg["cache_gb"] > 0
    w.close()
    assert "transfer" in WANTS


# ---- its params and its strip

def test_the_strip_plays_first_and_folds_what_prepares_again():
    spec = FxState().files["transfer"]
    rows = {s["title"]: s for s in fx.sections(spec)}
    assert list(rows) == ["Control", "Footage", "Setup"] and rows["Setup"]["folded"]
    assert [k for row in rows["Footage"]["rows"] for k in row] == ["prompt", "prepare"]
    assert all(p.knob or p.choices for p in spec.params)


def _declared(names=("transfer.1",)):
    state, reg = FxState(), Registry()
    state.hold(names)
    fx.declare(reg, state)
    return state, reg


def test_the_prompt_is_saved_with_the_patch_and_prepare_is_not():
    state, reg = _declared()
    reg["transfer.1.prompt"].set("  green ferns \n on a hillside ")
    reg["transfer.1.prepare"].set(True)
    got = transferhook.params_of(state.values["transfer.1"])
    assert got["prompt"] == "green ferns on a hillside" and got["prepare"] and got["quality"] == "normal"
    saved = reg.snapshot("fx")
    assert saved["transfer.1.prompt"] == "green ferns on a hillside" and "transfer.1.prepare" not in saved
    state2, reg2 = _declared()
    assert reg2.restore(saved) == []
    assert transferhook.params_of(state2.values["transfer.1"])["prompt"] == "green ferns on a hillside"


def test_another_patch_does_not_go_on_preparing():
    state, reg = _declared()
    reg["transfer.1.prompt"].set("a pier")
    reg["transfer.1.prepare"].set(True)
    transferhook.forget(NS(state=state))
    assert reg["transfer.1.prepare"].get() is False and reg["transfer.1.prompt"].get() == "a pier"


def test_the_prompt_stays_when_its_file_changes_shape():
    state, reg = _declared()
    reg["transfer.1.prompt"].set("a pier")
    state._adopt(state.specs["transfer.1"], "transfer.1")
    assert reg["transfer.1.prompt"].get() == "a pier"


# ---- the file behind a channel

def _playing(kind="video", **over):
    ch = Channels()
    ch.hold(["a"])
    a = ch.channels["a"]
    a.source = NS(kind=kind, path="/films/pier.mp4", status=READY, duration=12.0, **over)
    a.transport = NS(playhead=3.5)
    return ch


def test_a_channel_says_the_file_it_plays_and_where():
    assert _playing().clip("a") == {"path": "/films/pier.mp4", "at": 3.5, "duration": 12.0, "fit": 0}
    assert _playing("still").clip("a")["duration"] == 0.0
    assert _playing("camera").clip("a") is None and _playing().clip("b") is None
    lost = _playing()
    lost.channels["a"].source.status = "missing"
    assert lost.clip("a") is None


class _Source:
    """A worker that keeps the jobs it is handed and answers with flat green."""

    def __init__(self):
        self.jobs, self._latest = [], None

    def ready(self):
        return True

    def submit(self, pixels, index, job):
        self.jobs.append(job)
        w, h = job["size"]
        assert len(pixels) == w * (h + job["aux"][1]) * 4
        self._latest = (np.full((h, w, 4), (0, 255, 0, 255), np.uint8), index)

    def latest(self):
        return self._latest

    def words(self):
        return "fake"


@pytest.mark.slow
def test_the_clip_goes_with_the_picture_when_its_channel_is_wired_straight_in(ctx):
    from hyperspace.outputs import OutputDraw, Switches
    from hyperspace.render import Renderer
    size, source = (64, 48), _Source()
    nodes = [{"kind": "channel", "channel": "a"}, {"kind": "effect", "file": "colour"},
             {"kind": "effect", "file": "curve"}, {"kind": "effect", "file": "transfer"}]
    wires = {"straight": [("channel.a", "transfer.1.slot.1.image")],
             "through an effect": [("channel.a", "curve.1.slot.1.image"), ("curve.1.slot.1", "transfer.1.slot.1.image")]}
    for how, into in wires.items():
        r = Renderer(ctx)
        r.ghost_of("hands.1").state.on = False
        spec = G.read_graph({"frame": "wired", "nodes": nodes, "wires": [
            {"from": a, "to": b} for a, b in (*into, ("colour.1.slot.1", "transfer.1.slot.1.aux"),
                                              ("transfer.1.slot.1", "output.1.image"))]},
            effects=set(FxState().specs))
        assert not spec.notes, spec.notes
        r.wiring, r.media, r.fx.transfer_source = spec.wiring(), _playing(latest=lambda: None), source
        for n in ("colour.1", "curve.1", "transfer.1"):
            r.fx.state.values[n]["on"] = True

        def draw(i, r=r):
            v = OutputDraw(Switches(), size, target=_fbo(ctx, *size))
            r.draw_outputs(_faces(), *size, 1.0, [v], t_now=1.0 + i / 60)
            ctx.finish()
            gpu.tick_frame()
            return _px(v.target)[24, 32].astype(int)

        source.jobs.clear()
        for i in range(8):
            draw(i)
        assert source.jobs and (source.jobs[-1]["clip"] is not None) == (how == "straight")
        r.fx.state.values["transfer.1"]["amount"] = 0.0
        assert draw(20)[1] < 255 or how != "straight"           # the footage as it is, not the answer


# ---- its weights

@pytest.fixture
def web():
    """A server of one file that cuts its first answer short, and what was asked of it."""
    body, asked = bytes(range(256)) * 64, []

    class Serve(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.headers.get("Range"))
            at = int((self.headers.get("Range") or "bytes=0-")[6:-1])
            self.send_response(206 if at else 200)
            self.end_headers()
            self.wfile.write(body[at:] if at else body[:5000])

        def log_message(self, *a):
            pass

    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Serve)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield NS(body=body, asked=asked, host=f"http://127.0.0.1:{s.server_port}")
    s.shutdown()
    s.server_close()


def _file(body, sha=None):
    return (tw.File("unet", "who/what", "rev", "unet/net.bin", len(body), sha or hashlib.sha256(body).hexdigest()),)


def test_a_download_that_stops_goes_on_from_where_it_was(web, tmp_path):
    files, said = _file(web.body), []
    with pytest.raises(OSError, match="goes on from there"):
        tw.fetch(tmp_path, files=files, host=web.host)
    assert not tw.have(tmp_path, files)
    at = tw.fetch(tmp_path, said.append, files=files, host=web.host)
    assert (at["unet"] / "net.bin").read_bytes() == web.body and tw.have(tmp_path, files)
    assert web.asked == [None, "bytes=5000-"] and "downloading" in said[-1]
    tw.fetch(tmp_path, files=files, host=web.host)
    assert len(web.asked) == 2                          # there already


def test_a_file_that_is_not_the_one_named_is_refused(web, tmp_path):
    files = _file(web.body, "0" * 64)
    with pytest.raises(OSError):
        tw.fetch(tmp_path, files=files, host=web.host)
    with pytest.raises(ValueError, match="not the file"):
        tw.fetch(tmp_path, files=files, host=web.host)
    assert not list((tmp_path / "transfer" / "unet").iterdir())
