"""The media verbs and reads: a client fills and empties a channel's bin cells
through `Channels.assign` (one undo step with the slot it cues, whose undo
puts the bin back), puts files on the folder's books, copies one to the
shared folder, looks for NDI senders, sends an output over NDI, picks the
next recording's format and sound, and reads the channels, the folder, the
live feeds, the outputs and the recorder; pictures by name show a channel's
picture and a source's thumbnail. Every refusal is in the engine's words,
with nothing written, and each verb is the panel role's alone."""

from __future__ import annotations

from concurrent.futures import Future
from types import SimpleNamespace as NS

import pytest
from support.loadable import have_channels
from support.media_library import FakeDevices, FakeFolder, entry
from support.undo import DT, SETTLE, boot

from hyperspace import devicesettings, surface, undo
from hyperspace import graph as G
from hyperspace.media import publish, record
from hyperspace.media.channels import BIN
from hyperspace.outputs import Slot
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface import media as M
from hyperspace.surface.refusal import BAD_COMMAND, BAD_VALUE, BUSY, NOTHING, REFUSED, ROLE

CLIP = "shared:loops/tunnel.mp4"


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    have_channels(r, "ab")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    r.performer = r.api.hello("telephone", role=surface.PERFORMER)
    r.media = r.reg.media
    _frame(r, SETTLE)
    r.undo.clear()
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, *cmds, c=None, **kw):
    got = []
    who = c or r.panel
    r.cd.send(who, Batch(who.id, tuple(cmds), **kw), got.append)
    _frame(r)
    return got[0]


def _refused(r, cmd, code, c=None, **kw):
    got = _send(r, cmd, c=c, **kw)
    assert not got.ok and got.refusal.code == code, got.refusal
    return got.refusal.words


# ---- the bins ----

def test_a_pick_and_its_cue_are_one_undo_step_whose_undo_puts_the_bin_back(rig):
    got = _send(rig, Command("bin_add", "b", {"at": 5, "source": CLIP}),
                Command("set", "channel.b.slot", {"value": 5.0}), label="tunnel → B 6")
    assert got.ok and got.results[0] == {"verb": "bin_add", "id": "b", "at": 5, "source": CLIP}
    assert rig.media.channels["b"].bin[5] == CLIP and rig.reg["channel.b.slot"].base == 5
    _frame(rig, SETTLE)
    assert [s.label for s in rig.undo.stack] == ["panel: tunnel → B 6"]
    assert _send(rig, Command("bin_remove", "b", {"at": 5}), label="B 6 emptied").ok
    assert rig.media.channels["b"].bin[5] is None
    _frame(rig, SETTLE)
    assert rig.undo.undo() and rig.media.channels["b"].bin[5] == CLIP
    _frame(rig, SETTLE)
    assert rig.undo.undo() and rig.media.channels["b"].bin[5] is None
    assert rig.reg["channel.b.slot"].base == 0


def test_a_dropped_file_goes_on_the_folders_books_and_into_the_cell(rig):
    rig.api.folder = folder = FakeFolder()
    got = _send(rig, Command("bin_add", "a", {"at": 0, "file": "/x/y.png"}),
                Command("bin_add", "a", {"at": 1, "file": "/x/z.png"}))
    assert got.ok and folder.added == ["file:/x/y.png", "file:/x/z.png"]
    assert rig.media.channels["a"].bin[:2] == ["file:/x/y.png", "file:/x/z.png"]
    assert _send(rig, Command("file_add", "/x/w.mov")).results[0]["source"] == "file:/x/w.mov"
    assert rig.media.channels["a"].bin[2] is None


def test_a_bin_verb_is_refused_in_words_and_writes_nothing(rig):
    assert "no channel 'q'" in _refused(rig, Command("bin_add", "q", {"at": 0, "source": CLIP}),
                                        NOTHING)
    for at in (-1, BIN, 1.5, True):
        _refused(rig, Command("bin_add", "a", {"at": at, "source": CLIP}), BAD_VALUE)
    _refused(rig, Command("bin_add", "a", {"at": 0, "source": "tunnel.mp4"}), BAD_VALUE)
    _refused(rig, Command("bin_add", "a", {"at": 0, "file": "/x.png"}), REFUSED)  # no folder
    _refused(rig, Command("bin_add", "a", {"at": 0, "source": CLIP}), ROLE, c=rig.performer)
    assert Command.from_json({"verb": "bin_add", "id": "a", "at": 0, "source": CLIP,
                              "file": "/x"}).code == BAD_COMMAND
    _refused(rig, Command("bin_add", "a", {"at": 0, "source": CLIP}), BAD_COMMAND,
             gesture="g", phase="begin")
    undo.keep_open("a dial held", rig.undo)          # a held step carries no bins: wait
    assert "a bin edit waits" in _refused(rig, Command("bin_add", "a", {"at": 0, "source": CLIP}),
                                          BUSY)
    rig.undo.let_close()
    got = _send(rig, Command("bin_add", "a", {"at": 0, "source": CLIP}), dry=True)
    assert got.ok and got.dry
    assert all(ch.bin == [None] * BIN for ch in rig.media.channels.values())
    assert rig.undo.stack == []


# ---- the reads ----

def test_the_channels_read_says_each_bin_slot_status_and_what_is_missing(rig):
    rig.media.assign("a", 2, "local:gone.mp4")
    rig.media.channels["a"].slot = 2.0
    got = rig.api.media_channels(rig.panel)
    a = got["channels"]["a"]
    assert list(got["channels"]) == ["a", "b"]
    assert a["bin"][2] == "local:gone.mp4" and a["slot"] == 2 and a["status"] == "empty"
    assert a["missing"] == ["local:gone.mp4"] and got["channels"]["b"]["missing"] == []
    assert a["playhead"] is None and a["keyed"] is False
    assert a["node"] == G.channel_name("a") and a["key"] == f"{G.key_state_id(a['node'])}."
    assert rig.api.media_sound(rig.panel) == {"line": rig.media.mixer.line(), "failed": False}


def test_the_folder_read_lists_its_stills_and_clips_until_the_scan_moves(rig):
    assert rig.api.media_files(rig.panel) == {"folder": False, "shared": False, "key": None,
                                              "entries": None, "local": None}
    rig.api.folder = folder = FakeFolder([entry("shared:a.png"),
                                          entry("local:b.mov", kind="video"),
                                          entry("shared:notes.txt", kind="other")], shared=False)
    got = rig.api.media_files(rig.panel)
    assert got["folder"] and not got["shared"]
    assert got["entries"] == [["shared:a.png", "still", "ready", 1.0],
                              ["local:b.mov", "video", "ready", 1.0]]
    assert rig.api.media_files(rig.panel, got["key"])["entries"] is None
    folder.changed += 1
    assert rig.api.media_files(rig.panel, got["key"])["entries"] is not None
    for read in (rig.api.media_files, rig.api.media_feeds, rig.api.media_outputs,
                 rig.api.recorder_read):
        assert read(rig.performer).code == ROLE


def test_find_ndi_turns_the_apps_own_receiver_on_and_off_on_this_mac(rig, tmp_path):
    _refused(rig, Command("find_ndi", "", {"on": True}), REFUSED)      # no device settings
    rig.api.devices = devices = FakeDevices({"ndi:Resolume": NS(status="connected")}, tmp_path)
    assert rig.api.media_feeds(rig.panel) == {"feeds": [["ndi:Resolume", "connected"]],
                                              "ndi": True}
    got = _send(rig, Command("find_ndi", "", {"on": False}))
    assert got.ok and got.results[0]["said"] == "stopped looking for NDI senders"
    assert devicesettings.stored(tmp_path, "ndi") == {"enabled": False} and devices.relisted
    assert rig.api.media_feeds(rig.panel)["ndi"] is False
    got = _send(rig, Command("find_ndi", "", {"on": True}))
    assert got.ok and got.results[0]["said"].startswith("looking for NDI senders")
    assert rig.api.media_feeds(rig.panel)["ndi"] is True
    _refused(rig, Command("find_ndi", "", {"on": "yes"}), BAD_VALUE)
    _refused(rig, Command("find_ndi", "", {"on": True}), ROLE, c=rig.performer)


def test_an_output_sends_over_ndi_by_its_number(rig):
    rig.api.outputs = slots = [Slot(1), Slot(2, window=False, ndi="td")]
    assert [o["n"] for o in rig.api.media_outputs(rig.panel)] == [1]
    got = _send(rig, Command("send_ndi", "1", {"on": True}))
    assert got.ok and got.results[0]["name"] == publish.default_ndi_name(1)
    assert slots[0].ndi_asked == publish.default_ndi_name(1) and slots[1].ndi_asked is None
    assert rig.api.media_outputs(rig.panel)[0]["name"] == publish.default_ndi_name(1)
    _refused(rig, Command("send_ndi", "2", {"on": True}), REFUSED)     # no window: the config's
    _refused(rig, Command("send_ndi", "7", {"on": True}), NOTHING)


def test_an_output_publishes_over_syphon_by_its_number(rig, monkeypatch):
    rig.api.outputs = slots = [Slot(1), Slot(2, window=False, syphon="td")]
    monkeypatch.setattr(publish, "syphon_missing", lambda: "")
    got = _send(rig, Command("send_syphon", "1", {"on": True}))
    assert got.ok and got.results[0]["name"] == publish.default_syphon_name(1)
    assert slots[0].syphon_asked == publish.default_syphon_name(1) and slots[1].syphon_asked is None
    assert _send(rig, Command("send_syphon", "1", {"on": False})).results[0]["name"] == ""
    _refused(rig, Command("send_syphon", "2", {"on": True}), REFUSED)     # no window: the config's
    _refused(rig, Command("send_syphon", "7", {"on": True}), NOTHING)
    _refused(rig, Command("send_syphon", "1", {"on": "yes"}), BAD_VALUE)
    _refused(rig, Command("send_syphon", "1", {"on": True}), ROLE, c=rig.performer)
    monkeypatch.setattr(publish, "syphon_missing", lambda: publish.NO_SYPHON)
    assert _refused(rig, Command("send_syphon", "1", {"on": True}), REFUSED) == publish.NO_SYPHON
    assert slots[0].syphon_asked == ""                                   # the off above, untouched


def test_the_recorder_says_each_start_it_tries_and_when_its_file_is_finished(rig):
    rig.api.recorder = rec = FakeRecorder()
    _frame(rig, 2)
    seq = rig.api.watched.seq
    rec.on, rec.status, rec.starts = True, "recording", 1
    _frame(rig)
    rec.on, rec.status, rec.finished = False, "idle", 1
    _frame(rig, 2)
    for n in (2, 3):                     # a start that fails, twice in the same words
        rec.status, rec.starts = "error: could not start: no folder to record into", n
        _frame(rig)
    said = [e for e in rig.api.watched.log if e["seq"] > seq and e["kind"] == "recorder"]
    assert [(e["on"], e["made"]) for e in said] == [(True, 0), (False, 1), (False, 1), (False, 1)]


def test_the_recorders_events_name_its_file_and_the_files_it_finished(rig):
    rig.api.recorder = rec = FakeRecorder()
    rec.file, rec.done = "", []
    _frame(rig, 2)
    seq = rig.api.watched.seq
    rec.on, rec.starts, rec.file = True, 1, "b.mp4"
    _frame(rig)
    rec.finished, rec.done = 1, ["a.mp4"]          # an earlier file, finished while b records
    _frame(rig)
    said = [(e["file"], e["done"]) for e in rig.api.watched.log
            if e["seq"] > seq and e["kind"] == "recorder"]
    assert said == [("b.mp4", []), ("b.mp4", ["a.mp4"])]


class FakeRecorder:
    def __init__(self):
        self.preset, self.audio = record.PRESETS[0], record.NO_SOUND
        self.recording = self.on = False
        self.folder, self.src_size, self.asked = "/movies", None, None
        self.fps, self.dropped = 0.0, 0

    def choose(self, preset=None, audio=None):
        self.preset = record.preset_of(preset) if preset is not None else self.preset
        self.audio = audio if audio is not None else self.audio

    def ask(self, on):
        self.recording = on

    def line(self):
        return ""

    def elapsed(self):
        return 0.0

    def note(self, src=None):
        return f"from {src}"


def test_the_next_recordings_format_and_sound_are_chosen_and_read(rig):
    rig.api.recorder = rec = FakeRecorder()
    assert rig.api.recorder_read(rig.panel) is None              # no record.on on the deck
    record.register(rig.reg, rec)
    read = rig.api.recorder_read(rig.panel)
    assert read["preset"]["key"] == record.PRESETS[0].key and read["audio_label"] == "No sound"
    assert [p["key"] for p in read["presets"]] == [p.key for p in record.PRESETS]
    hd = record.PRESETS[1].key
    assert _send(rig, Command("record_as", "", {"preset": hd})).ok
    assert rec.preset.key == hd and rig.api.recorder_read(rig.panel)["preset"]["key"] == hd
    assert _send(rig, Command("record_as", "", {"audio": "device:Mic"})).ok
    assert rig.api.recorder_read(rig.panel)["audio_label"] == "device: Mic (not here)"
    _refused(rig, Command("record_as", "", {"preset": "imax"}), BAD_VALUE)
    _refused(rig, Command("record_as", ""), BAD_VALUE)
    assert rec.preset.key == hd


def test_a_copy_to_shared_runs_on_the_pool_and_is_taken_once(rig):
    rig.api.folder = folder = FakeFolder(shared=False)
    _refused(rig, Command("copy_shared", "local:a.png"), REFUSED)      # no shared folder
    folder.shared = "/shared"
    _refused(rig, Command("copy_shared", CLIP), REFUSED)               # already shared
    held = Future()
    folder.copy_to_shared = lambda sid: (folder.copied.append(sid), held)[1]
    assert _send(rig, Command("copy_shared", "local:a.png")).ok
    assert rig.api.take_copy(rig.panel) == {"id": "local:a.png", "running": True}
    _refused(rig, Command("copy_shared", "local:b.png"), REFUSED)      # one at a time
    held.set_result("shared:a.png")
    assert rig.api.take_copy(rig.panel) == {"id": "local:a.png", "to": "shared:a.png"}
    assert rig.api.take_copy(rig.panel) is None and folder.copied == ["local:a.png"]
    again = Future()
    again.set_result("shared:c.png")
    folder.copy_to_shared = lambda sid: again
    assert _send(rig, Command("copy_shared", "local:c.png")).ok
    assert _send(rig, Command("copy_shared", "local:d.png")).ok      # the last one ended, untaken
    folder.path = lambda sid: None
    assert "not on this Mac" in _refused(rig, Command("copy_shared", "local:e.png"), NOTHING)


# ---- pictures by name ----

def test_a_channels_picture_is_what_its_renderer_read_this_frame(rig):
    tex = NS(glo=7, size=(64, 36))
    rig.deck.renderer = r = NS(media_watch=set(),
                               media_shown=lambda c: (tex, False) if c == "a" else None)
    assert rig.api.ask_pictures(rig.panel, "channel", ["a"]) is None
    assert rig.api.ask_pictures(rig.panel, "channel", ["b"]) is None
    assert r.media_watch == {"a", "b"}                   # each ask adds to the frame's
    assert rig.api.ask_pictures(rig.performer, "channel", ["a"]).code == ROLE
    assert rig.api.ask_pictures(rig.performer, "thumb", ["x"]).code == ROLE
    assert rig.api.picture(rig.panel, "channel", "a") == {
        "glo": 7, "size": [64, 36], "uv0": (0, 1), "uv1": (1, 0)}
    assert rig.api.picture(rig.panel, "channel", "b") is None


def test_a_thumbnail_is_decoded_once_and_handed_to_the_renderer(rig, tmp_path):
    from PIL import Image

    png = tmp_path / "t.png"
    Image.new("RGB", (16, 9)).save(png)
    rig.api.folder = folder = FakeFolder([entry("shared:a.png")])
    folder.thumb = lambda sid: png
    uploads: dict = {}
    rig.deck.renderer = NS(ui_texture=uploads.get,
                           ui_upload=lambda key, size, data: uploads.setdefault(
                               key, NS(glo=3, size=size)))
    for _ in range(3):
        rig.api.ask_pictures(rig.panel, "thumb", ["shared:a.png"])
        M.wait_thumbs(rig.api)
    assert list(uploads) == [("shared:a.png", 1.0)]
    assert rig.api.picture(rig.panel, "thumb", "shared:a.png") == {
        "glo": 3, "size": [16, 9], "uv0": (0, 0), "uv1": (1, 1)}
    assert rig.api.picture(rig.panel, "thumb", "shared:b.png") is None
    assert rig.api.picture(rig.panel, "nope", "x").code == BAD_COMMAND
