"""Show safety, enforced in the engine: a performer's command reaches the
performance part only, less the knobs that can cost a frame; the meta
controller's params are refused in words; the panel's role reaches them."""

from __future__ import annotations

import pytest
from support.undo import boot

from hyperspace import surface, undo, writes
from hyperspace.surface import Batch, Command
from hyperspace.surface.clients import COST_KNOBS


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    yield r
    undo.install(None)


def _set(s, c, pid, **args):
    return s.land(Batch(c.id, (Command("set", pid, args),)), c)


@pytest.mark.parametrize("pid", ["output.dim", "output.xfade", "tempo.bpm", "preset.select",
                                 "deck.chase", "audio.mic", "hands.mirror"])
def test_a_performer_is_refused_every_meta_param_in_words(rig, pid):
    s = surface.Surface(deck=rig.deck)
    p = rig.reg[pid]
    was, serial = p.norm, writes.serial()
    reply = _set(s, s.hello("telephone"), pid, norm=0.0 if p.norm > 0.5 else 1.0)
    assert not reply.ok and reply.refusal.code == "meta"
    assert reply.refusal.words.startswith(f"{pid} is the meta controller's")
    assert "a performer's command may not write it" in reply.refusal.words
    assert p.norm == was and writes.serial() == serial


def test_a_performer_is_refused_a_knob_that_can_cost_a_frame(rig):
    s = surface.Surface(deck=rig.deck)
    reply = _set(s, s.hello("telephone"), "shape.1.frac_detail", norm=1.0)
    assert not reply.ok and reply.refusal.code == "cost"
    assert reply.refusal.words == "shape.1.frac_detail can cost a frame; a performer's command may not move it"


@pytest.mark.parametrize("pid", ["bloom.1.taps", "prism.2.taps", "zoomblur.1.taps", "mandel.1.iters",
                                 "mandel.1.tier", "mandel.1.skip", "mandel.1.dive_at", "mandel.1.dive_snap", "mandel.1.dive_next", "instances.3.count",
                                 "doublevision.1.copies", "octaves.2.octaves", "shape.1.frac_far",
                                 "delay.1.depth", "resize.1.size", "segment.1.quality",
                                 "dream.1.layer", "dream.1.steps", "dream.1.octaves",
                                 "flow.1.size", "flow.1.levels", "flow.1.window", "flow.1.steps",
                                 "flow.1.spread"])
def test_every_frame_cost_knob_is_named(pid):
    assert COST_KNOBS.match(pid)


@pytest.mark.parametrize("pid", ["bloom.1.mix", "instances.1.spread", "shape.1.bright", "delay.1.mix",
                                 "flow.1.hold", "mosh.1.block"])
def test_a_knob_that_costs_no_frame_is_not_named(pid):
    assert not COST_KNOBS.match(pid)


def test_a_performer_is_refused_an_alias(rig):
    s = surface.Surface(deck=rig.deck)
    reply = _set(s, s.hello("telephone"), "band.ctl.gain", norm=0.5)
    assert not reply.ok and reply.refusal.code == "alias"


def test_a_performer_writes_the_performance_part(rig):
    s = surface.Surface(deck=rig.deck)
    assert _set(s, s.hello("telephone"), "shape.1.bright", norm=0.3).ok


def test_the_panel_role_reaches_the_meta_controllers_params(rig):
    s = surface.Surface(deck=rig.deck)
    reply = _set(s, s.hello("panel", role=surface.PANEL), "output.dim", norm=0.5)
    assert reply.ok, reply.refusal
    assert rig.reg["output.dim"].norm == pytest.approx(0.5)


def test_a_verb_outside_the_role_is_refused(rig):
    s = surface.Surface(deck=rig.deck)
    c = s.hello("telephone")
    c.role = "plugin"
    assert c.may("set") is None
    surface.clients.VERBS_OF["probe"] = frozenset()
    try:
        c.role = "probe"
        why = c.may("set")
        assert why is not None and why.code == "role" and why.words == "a probe client may not set"
    finally:
        del surface.clients.VERBS_OF["probe"]


def test_the_plugin_role_has_the_performers_value_verbs_the_patch_blob_and_its_routes_alone():
    verbs = surface.clients.VERBS_OF
    assert verbs[surface.PLUGIN] == {"set", "nudge", "press", "ramp", "cancel", "undo", "redo",
                                     "select", "patch_out", "patch_in", "route", "unroute"}
    assert verbs[surface.PERFORMER] & {"patch_out", "patch_in"} == set()


@pytest.mark.parametrize("verb", ["wire", "load", "save", "enable", "move", "tune", "point", "crossfade"])
def test_the_plugin_is_refused_the_graph_the_library_and_the_decks(rig, verb):
    s = surface.Surface(deck=rig.deck)
    why = s.hello("daw", role=surface.PLUGIN).may(verb)
    assert why is not None and why.code == "role" and why.words == f"a plugin client may not {verb}"
