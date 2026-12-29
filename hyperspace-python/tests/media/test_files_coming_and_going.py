"""What a channel shows as files download, arrive, change and go, and what
the MEDIA banner names as missing."""

from __future__ import annotations

import pytest
from support.media_channels import EIGHT, FakeOpener, FakeSource, Here

from hyperspace.media import channels
from hyperspace.media.channels import MediaState
from hyperspace.media.folder import MediaFolder
from hyperspace.media.source import MISSING, READY


def state(*files, **kw):
    op = FakeOpener(**kw)
    return MediaState(Here(*files), opener=op, letters=EIGHT), op


class Fetching(Here):
    """A resolver whose `arriving` ids are still downloading: no path, the
    folder's status `fetching` (MediaFolder.path / status)."""

    def __init__(self, *files, arriving=()):
        super().__init__(*files)
        self.arriving = set(arriving)

    def status(self, sid):
        return "fetching" if sid in self.arriving else ("ready" if sid in self.files
                                                        else MISSING)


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


def test_a_file_still_downloading_is_black_until_it_lands_and_never_named_missing():
    from hyperspace.media import adapters

    here = Fetching(arriving={"shared:x.png"})
    opened = []

    def opener(sid, resolver):
        src = adapters.open_source(sid, resolver)
        if not isinstance(src, adapters.MissingSource):
            opened.append(sid)
            return FakeSource(sid, FakeOpener())
        return src
    m = MediaState(here, opener=opener, letters=EIGHT)
    m.assign("a", 0, "shared:x.png")
    m.poll(1 / 60, 0.0)
    assert m.status("a") == "fetching" and m.frame("a") is None and not opened
    assert m.missing() == []                   # on its way, not missing
    here.arriving.clear()
    here.files.add("shared:x.png")             # the download landed
    m.poll(1 / 60, channels.RECHECK_S + 0.1)
    assert opened == ["shared:x.png"] and m.status("a") == READY


def test_at_the_recheck_a_new_file_opens_a_replaced_one_reopens_and_a_gone_one_is_black():
    here = Here()
    here.stamps = {}
    here.stamp = lambda sid: here.stamps.get(sid)
    op = FakeOpener()
    m = MediaState(here, opener=op, letters=EIGHT)
    m.assign("a", 0, "shared:x.png")
    m.poll(1 / 60, 0.0)
    assert m.status("a") == MISSING
    here.files.add("shared:x.png")
    m.poll(1 / 60, 0.1)                       # within the recheck: not yet
    assert m.status("a") == MISSING
    m.poll(1 / 60, channels.RECHECK_S + 0.1)
    assert m.status("a") == READY and op.opens == 1
    here.stamps["shared:x.png"] = 2.0          # replaced on disk
    m.poll(1 / 60, 2 * channels.RECHECK_S + 0.2)
    assert m.drain(2.0)
    assert op.opens == 2 and op.closes == 1 and m.status("a") == READY
    here.files.discard("shared:x.png")         # deleted
    m.poll(1 / 60, 3 * channels.RECHECK_S + 0.3)
    assert m.drain(2.0)
    assert m.frame("a") is None and m.status("a") == MISSING and op.opens == op.closes


@pytest.mark.parametrize("resolver", ["fake", "folder"])
def test_missing_names_each_absent_id_once_in_bin_order(resolver, mk):
    if resolver == "fake":
        m, _ = state("shared:y.png")
        m.assign("a", 0, "local:x.png")
        m.assign("b", 3, "shared:y.png")
    else:
        f = mk()
        f.scan()
        m = MediaState(f, letters=EIGHT)
        m.from_json({"channels": {"a": ["local:x.png"]}})
        m.poll(0.016, 0.0)
    m.assign("c", 0, "local:x.png")            # listed once
    assert m.missing() == ["local:x.png"]
    if resolver == "fake":
        # a live id is asked of the resolver too: no feed, listed; a feed, not
        m.assign("e", 0, "camera:FaceTime HD Camera")
        assert m.missing() == ["local:x.png", "camera:FaceTime HD Camera"]
        m.resolver.feeds["camera:FaceTime HD Camera"] = object()
        assert m.missing() == ["local:x.png"]
    m.close()
