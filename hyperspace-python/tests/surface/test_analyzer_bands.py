"""An analyzer's bands through the control API: a panel reads every analyzer
the audio engine runs and one as its pane draws it, and adds, removes and
opens a band and saves a band patch through the control, in the engine's
words; a performer may do none of it, each is a batch of its own, a band
added or removed is one step on the analyzer's own stack, and a dry one
writes nothing."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

from hyperspace import surface, undo
from hyperspace.analyzer import N_MAX
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.deck import DeviceStacks
from hyperspace.library import LibraryError
from hyperspace.params import build_meta
from hyperspace.surface import Batch, Command
from hyperspace.surface import analyzers as A


class Library:
    """A band patch library that holds what it saves, or refuses in words."""

    def __init__(self, refuse: str = ""):
        self.refuse, self.saved, self.warnings = refuse, [], []

    def list(self, group):
        return [name for name, _v, _l in self.saved]

    def save_band(self, name, values, layout):
        if self.refuse:
            raise LibraryError(self.refuse)
        self.saved.append((name, values, layout))
        return name

    def say(self, status=None, *, warning=None):
        if warning is not None:
            self.warnings.append(warning)


@pytest.fixture()
def rig():
    eng = AudioEngine()
    bus = Bus(2, 48_000.0)
    eng.attach_bus("scarlett", bus)
    kick = eng.add_analyzer("kick", "scarlett", [[1, 1.0], [2, 0.5]], name="kick")
    eng.add_analyzer("vox", "scarlett", [2])
    control = Control(eng, Library())
    reg = build_meta(control, eng)
    devs = DeviceStacks(reg, eng)
    api = surface.Surface(deck=SimpleNamespace(reg=reg, control=control), audio=eng)
    r = SimpleNamespace(eng=eng, bus=bus, kick=kick, control=control, reg=reg, devs=devs, api=api,
                        panel=api.hello("panel", role=surface.PANEL), t=100.0)
    r.settle = lambda: _settle(r)
    r.settle()
    yield r
    for role in list(devs.stacks):
        undo.install_device(role, None)


def _settle(r) -> None:
    for _ in range(3):
        r.t += undo.SETTLE_S
        r.devs.tick(r.t)


def _land(r, *commands, by=None, dry=False):
    by = by or r.panel
    return r.api.land(Batch(by.id, tuple(commands), "bands", dry=dry), by)


# ---- reading ----

def test_the_analyzers_are_listed_by_id_and_label(rig):
    assert rig.api.analyzers(rig.panel) == [{"id": "kick", "label": "kick"},
                                            {"id": "vox", "label": "vox"}]


def test_an_analyzer_reads_as_its_pane_draws_it(rig):
    got = rig.api.analyzer(rig.panel, "kick")
    assert (got["id"], got["label"], got["source"]) == ("kick", "kick", "scarlett")
    assert got["taps"] == [[1, 1.0], [2, 0.5]] and got["live"] is False
    assert got["controls"] is True and rig.api.analyzer(rig.panel, "vox")["controls"] is False
    assert got["bands"] == rig.kick.chain.band_names and got["open"] == 0


def test_the_open_band_is_the_controls_and_kept_inside_the_bands(rig):
    rig.control.sel["kick"] = 99
    assert rig.api.analyzer(rig.panel, "kick")["open"] == rig.kick.chain.n - 1


def test_an_analyzer_that_does_not_run_and_no_audio_engine_read_none(rig):
    assert rig.api.analyzer(rig.panel, "gone") is None
    bare = surface.Surface(deck=SimpleNamespace(reg=rig.reg))
    by = bare.hello("panel", role=surface.PANEL)
    assert bare.analyzers(by) is None and bare.analyzer(by, "kick") is None
    assert bare.band_patches(by) is None


def test_the_band_patches_are_the_librarys(rig):
    rig.control.library.saved.append(("Balanced", {}, {}))
    assert rig.api.band_patches(rig.panel) == ["Balanced"]


def test_a_performer_may_read_none_of_it(rig):
    perf = rig.api.hello("t", role=surface.PERFORMER)
    for got in (rig.api.analyzers(perf), rig.api.analyzer(perf, "kick"),
                rig.api.band_patches(perf)):
        assert got.code == "role"


# ---- the verbs ----

def test_a_band_is_added_after_the_last_and_opened_and_no_number_moves(rig):
    rig.kick.chain.params[2].atk = 0.37
    reply = _land(rig, Command("add_band", "kick"))
    assert reply.ok and reply.results[0]["band"] == 6
    assert rig.kick.chain.n == 7 and rig.kick.chain.params[2].atk == 0.37
    assert json.loads(rig.reg["band.kick.layout"].value)["bands"][-1]["q"] == 1.0
    assert rig.control.sel["kick"] == 6 and "band.kick.6.atk" in rig.reg


def test_a_band_added_or_removed_is_one_step_on_the_analyzers_stack(rig):
    mine = rig.devs.stacks["kick"]
    assert _land(rig, Command("add_band", "kick")).ok
    rig.settle()
    assert len(mine.stack) == 1 and mine.undo() and rig.kick.chain.n == 6
    assert _land(rig, Command("remove_band", "kick", {"band": 2})).ok
    rig.settle()
    assert rig.kick.chain.n == 5 and mine.undo() and rig.kick.chain.n == 6


def test_the_last_band_stays_and_a_full_analyzer_takes_no_more(rig):
    while rig.kick.chain.n > 1:
        rig.kick.chain.remove_band(0)
    reply = _land(rig, Command("remove_band", "kick", {"band": 0}))
    assert reply.refusal.words == A.LAST and rig.kick.chain.n == 1
    while rig.kick.chain.n < N_MAX:
        rig.kick.chain.add_band()
    reply = _land(rig, Command("add_band", "kick"))
    assert reply.refusal.words == A.FULL.format(role="kick", n=N_MAX)


@pytest.mark.parametrize("band", [-1, 6, "2", True, 1.0])
def test_a_band_the_analyzer_lacks_is_refused_in_words(rig, band):
    for verb in ("remove_band", "open_band"):
        reply = _land(rig, Command(verb, "kick", {"band": band}))
        assert reply.refusal.code == "bad-value"
        assert reply.refusal.words == A.NO_BAND.format(role="kick", last=5, band=band)
    assert rig.kick.chain.n == 6 and rig.control.sel.get("kick", 0) == 0


def test_opening_a_band_sets_the_controls_open_band_and_is_no_step(rig):
    mine = rig.devs.stacks["kick"]
    assert _land(rig, Command("open_band", "kick", {"band": 3})).ok
    rig.settle()
    assert rig.control.sel["kick"] == 3 and len(mine.stack) == 0
    assert rig.api.analyzer(rig.panel, "kick")["open"] == 3


def test_a_band_patch_is_saved_from_the_analyzer_and_becomes_its_current_one(rig):
    reply = _land(rig, Command("save_band_patch", "kick", {"patch": "Tight"}))
    assert reply.ok and not reply.results[0].get("refused")
    name, _values, layout = rig.control.library.saved[0]
    assert name == "Tight" and len(layout["bands"]) == 6
    assert rig.control.current["kick"] == "Tight"


def test_a_band_patch_the_library_refuses_is_said_by_the_library(rig):
    rig.control.library.refuse = "the library is read-only"
    reply = _land(rig, Command("save_band_patch", "kick", {"patch": "Tight"}))
    assert reply.ok and reply.results[0]["refused"]
    assert reply.results[0]["said"] == "the library is read-only"
    assert rig.control.library.warnings == ["the library is read-only"]
    assert "kick" not in rig.control.current


def test_a_band_patch_needs_a_name(rig):
    reply = _land(rig, Command("save_band_patch", "kick", {"patch": "  "}))
    assert reply.refusal.code == "bad-value" and rig.control.library.saved == []


def test_an_analyzer_with_no_layout_param_takes_no_band(rig):
    rig.control.reg = None
    reply = _land(rig, Command("add_band", "kick"))
    assert reply.refusal.words == A.NO_BANDS.format(role="kick") and rig.kick.chain.n == 6


def test_the_analyzer_read_leaves_the_open_band_as_it_is(rig):
    rig.control.sel["kick"] = 99
    rig.api.analyzer(rig.panel, "kick")
    assert rig.control.sel["kick"] == 99


def test_an_analyzer_that_does_not_run_or_no_control_is_refused(rig):
    reply = _land(rig, Command("add_band", "gone"))
    assert reply.refusal.words == A.NO_ANALYZER.format(role="gone")
    rig.api.deck.control = None
    reply = _land(rig, Command("add_band", "kick"))
    assert reply.refusal.words == A.NO_BANDS.format(role="kick") and rig.kick.chain.n == 6


def test_a_dry_band_edit_writes_nothing(rig):
    for cmd in (Command("add_band", "kick"), Command("remove_band", "kick", {"band": 1}),
                Command("open_band", "kick", {"band": 2}),
                Command("save_band_patch", "kick", {"patch": "Tight"})):
        assert _land(rig, cmd, dry=True).ok
    assert rig.kick.chain.n == 6 and rig.control.sel.get("kick", 0) == 0
    assert rig.control.library.saved == []


def test_a_performer_may_send_none_of_them(rig):
    perf = rig.api.hello("t", role=surface.PERFORMER)
    reply = _land(rig, Command("add_band", "kick"), by=perf)
    assert reply.refusal.code == "role" and rig.kick.chain.n == 6


def test_each_is_a_batch_of_its_own(rig):
    reply = _land(rig, Command("add_band", "kick"), Command("open_band", "kick", {"band": 1}))
    assert reply.refusal.code == "bad-command" and rig.kick.chain.n == 6


def test_the_band_verbs_read_from_json_as_any_other():
    got = Command.from_json({"verb": "remove_band", "id": "kick", "band": 2})
    assert got == Command("remove_band", "kick", {"band": 2})
    assert Command.from_json({"verb": "open_band", "id": "kick"}).code == "bad-command"


def test_a_batch_that_lands_no_step_leaves_the_undo_focus_as_it_is(rig, monkeypatch):
    hands = []
    real = rig.api._push
    monkeypatch.setattr(rig.api, "_push", lambda *a: (hands.append(undo._hand), real(*a))[1])
    undo.by_hand(False)
    assert _land(rig, Command("open_band", "kick", {"band": 1})).ok
    assert _land(rig, Command("add_band", "kick")).ok
    assert hands == [False, True], "only the step the panel's change pushes takes the focus"
    undo.by_hand(False)


def test_a_panels_change_to_a_band_takes_the_focus_to_the_analyzers_stack(rig):
    mine = rig.devs.stacks["kick"]
    undo._focus(None)
    p = rig.reg["band.kick.2.atk"]
    assert _land(rig, Command("set", p.id, {"value": p.value * 0.5 + 0.01})).ok
    rig.settle()                    # the analyzer's stack opens its step at its tick
    assert len(mine.stack) == 1 and undo._focused is mine
    assert not undo.hand_kept()[0], "a later frame's tick lets the hand go"
    undo._focus(None)
    p.set(p.value * 0.5 + 0.02)     # a controller's change: no hand, no focus
    rig.settle()
    assert len(mine.stack) == 2 and undo._focused is not mine
