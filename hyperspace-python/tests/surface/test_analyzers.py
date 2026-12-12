"""An interface's analyzers through the control API: a panel reads the
shared device list's rows and each analyzer's band patch, and renames,
retaps, adds an analyzer and opens a band patch, each through the list's own
call and then a relist, in the engine's words; a performer may do none of
it, each is a batch of its own, and none is an undo step."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from support.undo import DT, SETTLE, boot

from hyperspace import interface_map, surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface import analyzers as A

KIT = [{"role": "scarlett", "kind": "audio-in", "device": "Scarlett 18i20"},
       {"role": "scarlett-1", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0]],
        "name": "kick"},
       {"role": "scarlett-2", "kind": "analyzer", "source": "scarlett", "taps": [[1, 1.0], [2, 1.0]],
        "name": ""},
       {"role": "vox", "kind": "analyzer", "source": "mic", "taps": [[1, 1.0]]}]


class Store:
    def __init__(self, raw):
        self.raw = [dict(e) for e in raw]
        self.calls = []

    def update(self, role, /, **fields):
        self.calls.append(("update", role, fields))
        return any(e["role"] == role for e in self.raw)

    def adopt(self, entry):
        self.calls.append(("adopt", entry))
        self.raw.append(entry)
        return entry["role"]


class Face:
    role = "scarlett"
    last = ""

    def __init__(self, channels):
        self.channels = channels

    def channel_names(self):
        return [f"scarlett:{k + 1}" for k in range(self.channels)]


class Registry:
    def __init__(self, store, channels=4):
        self.store, self.relists = store, 0
        self.devices = [Face(channels)]

    @property
    def entries(self):
        return self.store.raw if self.store is not None else KIT

    def relist(self):
        self.relists += 1


class Control:
    def __init__(self, ok=True, running=True):
        self.loaded, self.forgotten, self.ok = [], [], ok
        self.current, self.asked = {}, []
        self.audio = SimpleNamespace(analyzer=lambda role: object() if running else None)

    def load_preset(self, name, ident=None):
        self.loaded.append((name, ident))
        return self.ok

    def forget(self, ident):
        self.forgotten.append(ident)

    def moved(self, ident):
        self.asked.append(ident)
        return True


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    undo.install(r.undo)
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    r.panel = r.api.hello("panel", role=surface.PANEL)
    r.store = Store(KIT)
    r.api.devices, r.api.control = Registry(r.store), Control()
    for _ in range(SETTLE):
        r.t += DT
        r.cd.poll(DT, r.t)
        r.undo.tick(r.t)
    yield r
    undo.install(None)


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "analyzers", dry=dry), by)


def _said(reply):
    return reply.results[0]["said"]


# ---- reading ----

def test_the_interface_read_lists_its_analyzers_as_rows_with_its_channel_labels(rig):
    got = rig.api.interface(rig.panel, "scarlett")
    assert got["editable"] and got["patches"] and (got["channels"], got["last"]) == (4, "")
    assert got["labels"] == ["scarlett:1", "scarlett:2", "scarlett:3", "scarlett:4"]
    assert got["rows"] == [
        {"role": "scarlett-1", "name": "kick", "channels": [1], "overlap": ["scarlett-2"]},
        {"role": "scarlett-2", "name": "", "channels": [1, 2], "overlap": ["scarlett-1"]}]


def test_an_interface_with_no_channels_has_no_labels_and_no_list_is_not_editable(rig):
    rig.api.devices = Registry(None, channels=0)
    got = rig.api.interface(rig.panel, "scarlett")
    assert got["labels"] == [] and not got["editable"] and len(got["rows"]) == 2
    assert rig.api.editable(rig.panel) is False


def test_a_band_patch_read_asks_whether_it_moved_only_of_one_on_a_patch(rig):
    rig.api.control.current["scarlett-1"] = "Balanced"
    assert rig.api.band_patch(rig.panel, "scarlett-1") == {"patch": "Balanced", "moved": True}
    assert rig.api.band_patch(rig.panel, "scarlett-2") == {"patch": None, "moved": False}
    assert rig.api.control.asked == ["scarlett-1"]
    rig.api.control = None
    assert rig.api.band_patch(rig.panel, "scarlett-1") is None


def test_a_performer_reads_neither(rig):
    perf = rig.api.hello("t", role=surface.PERFORMER)
    assert rig.api.interface(perf, "scarlett").code == "role"
    assert rig.api.editable(perf).code == "role"
    assert rig.api.band_patch(perf, "scarlett-1").code == "role"


# ---- renaming ----

def test_a_rename_is_an_update_of_the_name_then_a_relist(rig):
    reply = _land(rig, Command("rename", "scarlett-1", {"name": "  snare "}))
    assert reply.ok and _said(reply) == ""
    assert rig.store.calls == [("update", "scarlett-1", {"name": "snare"})]
    assert rig.api.devices.relists == 1


def test_a_bad_name_is_refused_in_words_and_nothing_is_written(rig):
    reply = _land(rig, Command("rename", "scarlett-1", {"name": "a\tb"}))
    assert reply.refusal.code == "bad-value" and "print" in reply.refusal.words
    assert rig.store.calls == [] and rig.api.devices.relists == 0


def test_a_name_past_the_limit_is_cut_kept_and_said(rig):
    reply = _land(rig, Command("rename", "scarlett-1", {"name": "x" * 90}))
    assert reply.ok and _said(reply) == A.CUT.format(n=interface_map.NAME_MAX)
    assert rig.store.calls[0][2]["name"] == "x" * interface_map.NAME_MAX


# ---- retapping ----

def test_a_retap_is_an_update_of_the_taps_keeping_the_gains_that_stay(rig):
    assert _land(rig, Command("retap", "scarlett-2", {"channels": [2, 3]})).ok
    assert rig.store.calls == [("update", "scarlett-2", {"taps": [[2, 1.0], [3, 1.0]]})]


def test_a_retap_of_an_even_share_stays_even(rig):
    assert _land(rig, Command("retap", "scarlett-1", {"channels": [3, 1]})).ok
    assert rig.store.calls == [("update", "scarlett-1", {"taps": [[1, 0.5], [3, 0.5]]})]
    assert rig.api.devices.relists == 1


@pytest.mark.parametrize("channels, n, words", [([], 4, "at least one"), ([5], 4, "at least one"),
                                                ([1], 0, "no channels")])
def test_a_retap_the_map_refuses_is_said_and_writes_nothing(rig, channels, n, words):
    rig.api.devices.devices[0].channels = n
    reply = _land(rig, Command("retap", "scarlett-1", {"channels": channels}))
    assert reply.refusal.code == "bad-value" and words in reply.refusal.words
    assert rig.store.calls == [] and rig.api.devices.relists == 0


def test_a_retap_of_channels_that_are_not_numbers_is_refused(rig):
    reply = _land(rig, Command("retap", "scarlett-1", {"channels": ["1"]}))
    assert reply.refusal.code == "bad-value" and rig.store.calls == []


def test_an_analyzer_the_list_lacks_is_refused_in_the_lists_words(rig):
    reply = _land(rig, Command("rename", "ghost", {"name": "x"}))
    assert reply.refusal.code == "no-node" and reply.refusal.words == A.GONE.format(role="ghost")


# ---- adding ----

def test_an_add_adopts_the_next_free_role_on_the_first_untapped_channel_then_lands_the_patch(rig):
    reply = _land(rig, Command("add_analyzer", "scarlett", {"patch": "Balanced"}))
    assert reply.ok and reply.results[0]["role"] == "scarlett-3" and _said(reply) == ""
    (kind, entry), = rig.store.calls
    assert kind == "adopt"
    assert entry == interface_map.analyzer_entry("scarlett", "scarlett-3", "", (3,))
    assert rig.api.devices.relists == 1
    assert rig.api.control.loaded == [("Balanced", "scarlett-3")]
    assert rig.api.control.forgotten == ["scarlett-3"], "a new analyzer starts on no patch"


def test_an_add_takes_channel_one_when_every_channel_is_tapped_and_lands_no_patch_unasked(rig):
    rig.api.devices.devices[0].channels = 2
    assert _land(rig, Command("add_analyzer", "scarlett")).ok
    assert rig.store.calls[0][1]["taps"] == [[1, 1.0]] and rig.api.control.loaded == []


def test_a_patch_that_does_not_open_on_a_new_analyzer_is_said_and_the_add_stands(rig):
    rig.api.control.ok = False
    reply = _land(rig, Command("add_analyzer", "scarlett", {"patch": "Balanced"}))
    assert reply.ok and _said(reply) == "Balanced was not opened on scarlett-3"
    assert reply.results[0]["refused"]
    assert rig.store.raw[-1]["role"] == "scarlett-3"


def test_an_add_on_no_interface_is_refused(rig):
    reply = _land(rig, Command("add_analyzer", "vox"))
    assert reply.refusal.code == "no-node" and rig.store.calls == []


# ---- band patches ----

def test_a_band_patch_opens_on_the_analyzer(rig):
    reply = _land(rig, Command("band_patch", "scarlett-1", {"patch": "Balanced"}))
    assert reply.ok and _said(reply) == ""
    assert rig.api.control.loaded == [("Balanced", "scarlett-1")]


def test_a_band_patch_on_an_analyzer_that_is_not_running_is_refused_and_not_opened(rig):
    rig.api.control = Control(running=False)
    reply = _land(rig, Command("band_patch", "scarlett-1", {"patch": "Balanced"}))
    assert "scarlett-1 is not running" in reply.refusal.words
    assert rig.api.control.loaded == []


def test_a_band_patch_that_does_not_open_says_so(rig):
    rig.api.control.ok = False
    reply = _land(rig, Command("band_patch", "scarlett-1", {"patch": "Balanced"}))
    assert reply.ok and reply.results[0]["refused"]
    assert _said(reply) == "Balanced was not opened on scarlett-1"


# ---- every verb ----

def test_with_no_device_list_nothing_is_edited_and_it_is_said(rig):
    rig.api.devices = Registry(None)
    for cmd in (Command("add_analyzer", "scarlett"), Command("rename", "scarlett-1", {"name": "x"}),
                Command("retap", "scarlett-1", {"channels": [1]})):
        assert _land(rig, cmd).refusal.words == A.NO_LIST


def test_a_dry_edit_writes_nothing(rig):
    for cmd in (Command("add_analyzer", "scarlett"), Command("rename", "scarlett-1", {"name": "x"}),
                Command("retap", "scarlett-1", {"channels": [2]}),
                Command("band_patch", "scarlett-1", {"patch": "Balanced"})):
        assert _land(rig, cmd, dry=True).ok
    assert rig.store.calls == [] and rig.api.devices.relists == 0 and rig.api.control.loaded == []


def test_a_performer_may_send_none_of_them(rig):
    perf = rig.api.hello("t", role=surface.PERFORMER)
    reply = _land(rig, Command("rename", "scarlett-1", {"name": "x"}), by=perf)
    assert reply.refusal.code == "role" and rig.store.calls == []


def test_each_is_a_batch_of_its_own(rig):
    reply = _land(rig, Command("rename", "scarlett-1", {"name": "x"}),
                  Command("retap", "scarlett-1", {"channels": [2]}))
    assert reply.refusal.code == "bad-command" and rig.store.calls == []


def test_an_edit_is_no_undo_step(rig):
    before = len(rig.undo.stack)
    assert _land(rig, Command("rename", "scarlett-1", {"name": "x"})).ok
    assert _land(rig, Command("add_analyzer", "scarlett")).ok
    assert len(rig.undo.stack) == before


def test_the_verbs_read_from_json_as_any_other(rig):
    got = Command.from_json({"verb": "retap", "id": "scarlett-1", "channels": [1, 2]})
    assert got == Command("retap", "scarlett-1", {"channels": [1, 2]})
    assert Command.from_json({"verb": "rename", "id": "scarlett-1"}).code == "bad-command"
