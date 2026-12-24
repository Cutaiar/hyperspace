"""The backfill tool takes a thumbnail for each loadable patch that has none, loading each
and asking with the ``retake`` verb, and writes no patch file."""

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import surface, undo
from hyperspace.library import LOADABLE, thumb_path
from hyperspace.surface import Batch, ClientsDevice
from hyperspace.surface.refusal import Refusal
from tools import backfill_thumbnails as tool

PNG = b"\x89PNG\r\n\x1a\n not really a picture"


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    r.lib = r.deck.loaded_patch.lib
    _frame(r, SETTLE)
    r.lib.take_thumb_wants()
    yield r
    undo.install(None)


class Stand:
    """The tool's engine in this process: its reads and commands land on a real
    `Surface`, and a picture asked for is written while the tool waits (none
    for a patch in `blind`)."""

    def __init__(self, rig, blind=(), written=None):
        self.rig, self.blind, self.written = rig, blind, written

    def read(self, name, *args, **kwargs):
        got = getattr(self.rig.api, name)(self.rig.panel, *args, **kwargs)
        assert not isinstance(got, Refusal), got
        return got

    def send(self, command):
        r, got = self.rig, []
        r.cd.send(r.panel, Batch(r.panel.id, (command,)), got.append)
        _frame(r)
        return "" if got[0].ok else got[0].refusal.words

    def wait(self, _seconds):
        for path, owner in self.rig.lib.take_thumb_wants():
            assert owner is self.rig.deck.loaded_patch
            if path.stem not in self.blind:
                if self.written is not None:
                    self.written(path)
                self.rig.lib.write_thumb(path, PNG + path.stem.encode())


def _run(rig, *, blind=(), written=None, folder=None, redo=False):
    """The tool's script over `Stand`. Returns the report and the patches
    loaded, in order."""
    loads = []
    listener = lambda *_: loads.append(rig.lib.current(LOADABLE))
    rig.deck.loaded_patch.listeners.append(listener)
    report = {"library": "", "pending": 0, "made": [], "failed": [], "changed": []}
    tool.script(Stand(rig, blind, written), report, folder, redo, 0.0)
    rig.deck.loaded_patch.listeners.remove(listener)
    return report, loads


def _saved(rig, *names):
    out = [rig.deck.loaded_patch.save_as(n) for n in names]
    rig.lib.take_thumb_wants()
    return out


def test_each_patch_without_a_picture_gets_one_and_no_patch_file_is_written(rig):
    lib = rig.lib
    base = lib.home / LOADABLE
    before_any = set(tool.digests(base))
    _saved(rig, "A", "party/B", "party/C")
    has = lib.path_of(LOADABLE, "party/B")
    lib.write_thumb(has, PNG)
    before = tool.digests(base)
    assert sorted(set(before) - before_any) == ["a.json", "party/b.json", "party/c.json"]
    report, loads = _run(rig)
    assert report["made"] == ["A", "party/C"] and report["pending"] == 2 and report["failed"] == []
    assert loads == ["A", "party/C"]
    assert report["library"] == str(lib.home)
    assert report["changed"] == [] and tool.digests(base) == before
    assert thumb_path(has).read_bytes() == PNG                       # the one there is left
    assert thumb_path(lib.path_of(LOADABLE, "A")).read_bytes() == PNG + b"a"
    assert not (lib.home / "trash").exists()
    # a second run finds nothing to do
    report, loads = _run(rig)
    assert report["pending"] == 0 and loads == []


def test_redo_retakes_the_ones_there_and_a_folder_keeps_to_its_own(rig):
    lib = rig.lib
    for path in _saved(rig, "A", "party/B", "partying/C"):
        lib.write_thumb(path, PNG)
    report, loads = _run(rig, folder="party", redo=True)
    assert report["made"] == ["party/B"] and loads == ["party/B"]
    assert thumb_path(lib.path_of(LOADABLE, "party/B")).read_bytes() == PNG + b"b"
    assert thumb_path(lib.path_of(LOADABLE, "A")).read_bytes() == PNG


def test_a_patch_that_will_not_load_or_makes_no_picture_is_listed_and_the_rest_go_on(
        rig, monkeypatch):
    lib = rig.lib
    _saved(rig, "A", "B", "C")
    lib.path_of(LOADABLE, "A").write_text("{ not json")       # listed by its file's name now
    monkeypatch.setattr(tool, "PATIENCE_S", 3 * tool.POLL_S)
    report, _ = _run(rig, blind=("b",))
    assert report["made"] == ["C"]
    assert [name for name, _ in report["failed"]] == ["a", "B"]
    assert "did not load" in report["failed"][0][1] and "no picture" in report["failed"][1][1]
    assert not thumb_path(lib.path_of(LOADABLE, "B")).exists()


def test_a_patch_file_that_differs_afterwards_is_reported(rig):
    _saved(rig, "A")

    def scribble(path):
        path.write_text(path.read_text() + "\n")

    report, _ = _run(rig, written=scribble)
    assert report["changed"] == ["a.json"]
