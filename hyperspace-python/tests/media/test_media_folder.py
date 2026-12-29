"""The shared and local media folders: scan, cloud placeholders, twins, adding
and thumbnails."""

import os
import threading
import time

import pytest
from PIL import Image
from support.media_channels import EIGHT, FakeOpener, Here

from hyperspace.media import folder as mf
from hyperspace.media.channels import MediaState
from hyperspace.media.folder import MediaFolder


def png(path, color=(200, 30, 30), size=(40, 20)):
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", size, color).save(path)
    return path


@pytest.fixture
def mk(tmp_path):
    made = []

    def make(shared=True):
        f = MediaFolder(tmp_path / "lib" / "media" if shared else None,
                        tmp_path / "home" / "media", tmp_path / "home" / "media-cache")
        made.append(f)
        return f
    yield make
    for f in made:
        f.stop()


def wait_for(cond, t=3.0):
    end = time.monotonic() + t
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return cond()


def dataless(monkeypatch, state=None):
    """Every stat reports the cloud-dataless flag while `state["on"]` is true
    (always, when no state is given)."""
    real = os.stat

    class St:
        def __init__(self, st):
            self._st = st
            self.st_flags = mf.SF_DATALESS if state is None or state["on"] else 0

        def __getattr__(self, k):
            return getattr(self._st, k)
    monkeypatch.setattr(mf.os, "stat", lambda p, *a, **k: St(real(p, *a, **k)))


class Twinned(Here):
    """A resolver that offers `prefer_shared`, as `MediaFolder` does: the
    named basenames are in the shared folder too."""

    def __init__(self, *files, shared=()):
        super().__init__(*files)
        self.shared = set(shared)

    def prefer_shared(self, sid):
        kind, _, ref = sid.partition(":")
        if kind in ("local", "file") and ref.rpartition("/")[2] in self.shared:
            return f"shared:{ref.rpartition('/')[2]}"
        return sid


def test_the_scan_lists_shared_and_local_files_with_their_status(mk):
    f = mk()
    png(f.shared / "a" / "b.png")
    (f.local / "c.mp4").write_bytes(b"x" * 100)
    png(f.local / "d.png")
    png(f.local / "d (1).png")
    es = {e.sid: e for e in f.scan()}
    assert set(es) == {"shared:a/b.png", "local:c.mp4", "local:d.png", "local:d (1).png"}
    assert es["shared:a/b.png"].group == "a" and es["shared:a/b.png"].kind == "still"
    assert es["local:c.mp4"].group == "" and es["local:c.mp4"].kind == "video"
    assert es["shared:a/b.png"].status == "ready"
    assert f.path("shared:a/b.png") == f.shared / "a" / "b.png"
    assert f.live("camera:x") is None and f.proxy_cache == f.cache / "proxies"


def test_junk_never_stops_the_scan_and_is_never_ready(mk):
    f = mk()
    png(f.local / "good.png")
    (f.local / "note.txt").write_text("hi")
    (f.local / "empty.mp4").write_bytes(b"")
    (f.local / "x.png").mkdir()
    es = {e.sid: e for e in f.scan()}
    assert es["local:good.png"].status == "ready"
    assert es["local:empty.mp4"].status != "ready"
    assert "local:note.txt" not in es and "local:x.png" not in es
    allv = {e.sid: e for e in f.scan(all=True)}
    assert allv["local:note.txt"].status == "error: unsupported"


@pytest.mark.parametrize("change", ["dropped", "removed", "replaced"])
def test_the_scan_follows_files_dropped_removed_and_replaced(mk, change):
    f = mk()
    if change == "dropped":
        f.start(every=0.1)
        c0 = f.changed
        png(f.local / "new.png")
        assert wait_for(lambda: any(e.sid == "local:new.png" for e in f.entries), 1.0)
        assert f.changed > c0
    elif change == "removed":
        p = png(f.local / "a.png")
        f.scan()
        assert f.status("local:a.png") == "ready"
        p.unlink()
        f.scan()
        assert f.status("local:a.png") == "missing"
        assert f.path("local:a.png") is None
    else:
        p = png(f.local / "a.png")
        f.scan()
        m0 = f.entries[0].mtime
        png(p, color=(0, 255, 0))
        st = p.stat()
        os.utime(p, (st.st_atime, st.st_mtime + 5))
        f.scan()
        assert f.entries[0].mtime != m0


def test_a_file_still_downloading_has_no_path_until_a_scan_sees_it_ready(mk, monkeypatch):
    """A `fetching` (cloud-dataless) file has no path, so no channel opens it
    (a read would block until the download lands); once it is downloaded the
    next scan says `ready`, gives the path, and moves `changed`."""
    f = mk()
    (f.local / "a.png").write_bytes(b"x" * 1000)
    state = {"on": True}
    dataless(monkeypatch, state)
    f.scan()
    assert f.status("local:a.png") == "fetching" and f.path("local:a.png") is None
    was = f.changed
    state["on"] = False                        # the download landed
    # the read the first scan started (the one that asks for the download)
    # is done before the next looks: one still in flight reads `fetching`
    assert wait_for(lambda: not f._inflight)
    f.scan()
    assert f.status("local:a.png") == "ready" and f.path("local:a.png") == f.local / "a.png"
    assert f.changed == was + 1


def test_a_dataless_file_is_woken_once(mk, monkeypatch):
    f = mk()
    (f.local / "a.mp4").write_bytes(b"")
    gate, calls = threading.Event(), []
    monkeypatch.setattr(mf, "_probe", lambda p: (calls.append(p), gate.wait(10), 0.0)[2])
    dataless(monkeypatch)
    for _ in range(4):
        f.scan()
    assert wait_for(lambda: len(calls) >= 1)
    assert len(calls) == 1
    gate.set()


def test_a_slow_first_read_is_fetching(mk, monkeypatch):
    f = mk()
    png(f.local / "a.png")
    monkeypatch.setattr(mf, "_probe", lambda p: 0.6)
    f.scan()
    assert f.status("local:a.png") == "fetching"
    monkeypatch.undo()
    f.scan()
    assert f.status("local:a.png") == "ready"


def test_a_blocked_read_never_stalls_the_scan(mk, monkeypatch):
    f = mk()
    png(f.local / "a.png")
    png(f.local / "b.png")
    gate, calls = threading.Event(), []

    def stuck(p):
        calls.append(p)
        if p.name == "a.png":
            gate.wait(10)
        return 0.0
    monkeypatch.setattr(mf, "_probe", stuck)
    t = time.monotonic()
    f.scan()
    assert time.monotonic() - t < 1.0
    assert f.status("local:a.png") == "fetching" and f.status("local:b.png") == "ready"
    n = len([c for c in calls if c.name == "a.png"])
    f.scan()
    assert len([c for c in calls if c.name == "a.png"]) == n   # no second probe
    assert f.status("local:a.png") == "fetching"
    gate.set()
    assert wait_for(lambda: (f.scan(), f.status("local:a.png"))[1] == "ready")


def test_answers_come_from_the_last_scan_without_touching_disk(mk, monkeypatch):
    f = mk()
    png(f.local / "a.png")

    def boom(*a, **k):
        raise AssertionError("disk touched")
    monkeypatch.setattr(mf.Path, "is_file", boom)
    monkeypatch.setattr(mf.Path, "exists", boom)
    monkeypatch.setattr(mf.os, "stat", boom)
    assert f.path("local:a.png") is None
    assert f.status("local:a.png") == "missing"
    assert f.thumb("local:a.png") is None


def test_with_no_library_there_is_no_shared_folder(mk):
    f = mk(shared=False)
    assert f.shared is None and f.local.is_dir()
    png(f.local / "a.png")
    assert [e.sid for e in f.scan()] == ["local:a.png"]
    with pytest.raises(ValueError):
        f.copy_to_shared("local:a.png")
    assert f.path("shared:a.png") is None


@pytest.mark.parametrize("sid, name", [
    ("local:t.png", "t.png"),
    ("file:/Users/dallman/Downloads/the-look.png", "the-look.png"),
])
def test_an_id_this_mac_lacks_reads_through_its_shared_twin(mk, sid, name):
    """A patch saved on the other Mac names `local:t.png` or an absolute
    `file:` path; this Mac has the file only in the shared folder. The id
    falls back on its basename, opens anyway, and says `ready`."""
    f = mk()
    png(f.shared / name)
    f.scan()
    assert f.path(sid) == f.shared / name
    if sid.startswith("local:"):
        assert f.status(sid) == mf.READY
        e = f.entry(sid)
        assert e is not None and e.sid == f"shared:{name}"   # the stamp follows the file read


@pytest.mark.parametrize("case", ["ambiguous", "shared_id", "no_shared_folder"])
def test_there_is_no_twin_for_an_ambiguous_name_a_shared_id_or_no_shared_folder(mk, case):
    if case == "ambiguous":
        f = mk()
        png(f.shared / "a" / "t.png")      # one basename under two shared folders:
        png(f.shared / "b" / "t.png")      # guessing between them would be worse than black
        f.scan()
        assert f.shared_twin("local:t.png") is None
        assert f.path("local:t.png") is None
        assert f.status("local:t.png") == mf.MISSING
        assert f.prefer_shared("local:t.png") == "local:t.png"
    elif case == "shared_id":
        f = mk()
        png(f.shared / "t.png")
        f.scan()
        assert f.shared_twin("shared:t.png") is None
        assert f.path("shared:gone.png") is None
        assert f.status("shared:gone.png") == mf.MISSING
        assert f.prefer_shared("shared:gone.png") == "shared:gone.png"
    else:
        f = mk(shared=False)
        png(f.local / "t.png")
        f.scan()
        assert f.shared_twin("local:t.png") is None
        assert f.prefer_shared("local:t.png") == "local:t.png"


def test_this_macs_own_file_wins_over_the_twin(mk):
    f = mk()
    png(f.shared / "t.png")
    png(f.local / "t.png")
    f.scan()
    assert f.path("local:t.png") == f.local / "t.png"


def test_a_save_stores_the_shared_twin_and_leaves_other_ids_as_picked(mk):
    f = mk()
    png(f.shared / "both.png")
    png(f.local / "both.png")
    png(f.local / "mine.png")
    f.scan()
    assert f.prefer_shared("local:both.png") == "shared:both.png"
    assert f.prefer_shared("local:mine.png") == "local:mine.png"
    assert f.prefer_shared("shared:both.png") == "shared:both.png"
    assert f.prefer_shared("camera:0") == "camera:0"

    m = MediaState(Twinned("local:t.png", shared=("t.png",)), opener=FakeOpener(), letters=EIGHT)
    m.assign("a", 0, "local:t.png")
    assert m.channels["a"].bin[0] == "shared:t.png"          # what a save writes
    assert m.to_json()["channels"]["a"][0] == "shared:t.png"

    m = MediaState(Twinned("local:mine.png", shared=()), opener=FakeOpener(), letters=EIGHT)
    m.assign("a", 0, "local:mine.png")
    m.assign("a", 1, "camera:0")
    m.assign("a", 2, None)
    assert m.channels["a"].bin[:3] == ["local:mine.png", "camera:0", None]


def test_a_patch_naming_a_local_file_opens_from_the_shared_folder_and_the_banner_stays_quiet(mk):
    """`MediaFolder` is the resolver for file kinds, so a `MediaState` over it
    is what the app runs. The bins are set the way a load sets them, so
    nothing rewrites the id first. The channel must open the shared file, and
    `missing()` must not name it."""
    f = mk()
    png(f.shared / "t.png")
    f.scan()
    m = MediaState(f, letters=EIGHT)
    assert m.from_json({"channels": {"a": ["local:t.png"]}}) == []   # no note: the id parses
    assert m.channels["a"].bin[0] == "local:t.png"                   # stored as the patch had it

    m.poll(0.016, 0.0)
    src = m.channels["a"].source
    assert src is not None and src.kind == "still", f"opened {src!r}"
    assert src.path == f.shared / "t.png"            # the shared twin's file, not a `local:` guess
    assert wait_for(lambda: src.status == mf.READY), src.status
    assert m.missing() == []                         # the banner says nothing
    m.close()


def test_an_added_file_is_listed_and_goes_missing_when_removed(mk, tmp_path):
    f = mk()
    src = png(tmp_path / "away" / "p.png")
    sid = f.add_file(src)
    f.scan()
    e = next(e for e in f.entries if e.sid == sid)
    assert e.group == "added" and e.status == "ready"
    src.unlink()
    f.scan()
    assert f.status(sid) == "missing" and f.path(sid) is None


def test_copying_to_shared_lands_whole_and_renames_on_a_clash(mk, tmp_path):
    f = mk()
    src = png(tmp_path / "elsewhere" / "pic.png")
    sid = f.add_file(src)
    assert sid == f"file:{src.resolve()}"
    f.scan()
    assert f.status(sid) == "ready" and f.path(sid) == src.resolve()
    new = f.copy_to_shared(sid).result(5)
    assert new == "shared:pic.png"
    assert (f.shared / "pic.png").is_file()
    assert not list(f.shared.glob("*.part"))
    f.scan()
    assert f.status(new) == "ready"
    assert f.copy_to_shared(sid).result(5) == "shared:pic (1).png"
    assert {e.sid: e.group for e in f.entries}[sid] == "added"


@pytest.mark.parametrize("kind", ["png", "mp4"])
def test_a_thumbnail_is_made_off_thread_and_remade_when_the_file_changes(mk, kind):
    f = mk()
    if kind == "png":
        p = png(f.local / "a.png")
    else:
        av = pytest.importorskip("av")
        import numpy as np
        p = f.local / "a.mp4"
        with av.open(str(p), "w") as c:
            s = c.add_stream("mpeg4", rate=10)
            s.width, s.height, s.pix_fmt = 64, 48, "yuv420p"
            for _ in range(3):
                fr = av.VideoFrame.from_ndarray(np.full((48, 64, 3), 128, np.uint8),
                                                format="rgb24")
                for pk in s.encode(fr):
                    c.mux(pk)
            for pk in s.encode():
                c.mux(pk)
    sid = f"local:a.{kind}"
    f.scan()
    assert f.status(sid) == "ready"
    assert f.thumb(sid) is None
    assert wait_for(lambda: f.thumb(sid) is not None)
    t1 = f.thumb(sid)
    assert t1.parent == f.cache / "thumbs"
    with Image.open(t1) as im:
        assert max(im.size) <= 160
    st = p.stat()
    os.utime(p, (st.st_atime, st.st_mtime + 10))
    f.scan()
    assert f.thumb(sid) is None
    assert wait_for(lambda: f.thumb(sid) is not None)
    assert f.thumb(sid) != t1
