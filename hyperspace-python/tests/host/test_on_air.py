"""On air and the crossfader: the side, a crossing, timed fades and hand moves, the meta
controls, and refusals between ends."""

from __future__ import annotations

from types import SimpleNamespace

import numpy as np
import pytest
from support.midi import cc, push
from support.undo import DT, boot

from hyperspace import apc40, lfo, undo
from hyperspace.deck import MIDDLE, Deck, MetaController, Mix, register_xfade


def _build(tmp_path):
    r = boot(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    return SimpleNamespace(r=r, meta=meta, one=r.deck, two=two, mix=r.mix, chain=r.chain)


@pytest.fixture()
def clean_undo():
    yield
    undo.install(None)


@pytest.fixture()
def rig(tmp_path, clean_undo):
    return _build(tmp_path)


def _playered(rig):
    """A desk and pad on air (player 1), a pad off air (player 2)."""
    meta = rig.meta
    meta.register("edge", 2)
    meta.move_player(2, "off_air")
    return meta.pointer("apc40"), meta.pointer("edge")


def test_on_air_follows_the_faders_side_and_never_flaps_at_the_middle(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    assert meta.on_air is one and meta.off_air is two and meta.parked == [two]
    assert one.meta_reg.on_air_reg is one.reg
    assert not meta.follow_fader()
    rig.mix.xfade = 0.5
    assert not meta.follow_fader() and meta.on_air is one
    rig.mix.xfade = 1.0
    assert meta.follow_fader()
    assert meta.on_air is two and meta.off_air is one and meta.parked == [one]
    assert one.meta_reg.on_air_reg is two.reg
    rig.mix.xfade = 0.0
    assert meta.follow_fader() and meta.on_air is one and one.meta_reg.on_air_reg is one.reg
    # 7-bit jitter of a few steps about the middle, either way it arrived
    wobble = [0.5 + k / 127 for k in (-3, 3, -2, 2, 0, 1, -1)]
    assert all(abs(x - 0.5) < MIDDLE for x in wobble)
    for x in wobble:
        rig.mix.xfade = x
        assert not meta.follow_fader() and meta.on_air is one
    rig.mix.xfade = 0.5 + MIDDLE
    assert meta.follow_fader() and meta.on_air is two
    for x in wobble:
        rig.mix.xfade = x
        assert not meta.follow_fader() and meta.on_air is two


def test_a_crossing_moves_players_keys_and_mouse_and_latches_undo(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    on, off = _playered(rig)
    keys, mouse = meta.pointer("window:keys"), meta.pointer("window:mouse")
    assert on.deck is one and off.deck is two
    moved = []
    meta.on_air_moved.append(moved.append)
    meta.point_panel(one)
    for x in np.linspace(0.0, 1.0, 200):
        rig.mix.xfade = float(x)
        meta.tick(rig.r.t, DT)
    assert moved == [two]                         # once
    assert on.deck is two                         # the performer stays on air
    assert off.deck is one                        # the other stays off air
    assert keys.deck is two and mouse.deck is two  # the picture's
    meta.pointers.pop("window:keys")               # asked for after the crossing: on air
    assert meta.pointer("window:keys").deck is two
    assert meta.panel is one                      # the panel is where it was put
    assert undo.installed() is one.undo
    assert meta.players.get(1).duty == "on_air" and meta.players.get(2).duty == "off_air"
    # keys pointed elsewhere, by hand ahead of the fade, go to the picture at a crossing
    rig.mix.xfade = 0.0
    meta.tick(rig.r.t, DT)
    keys = meta.pointer("window:keys")
    assert keys.deck is one
    meta.point("window:keys", two)
    rig.mix.xfade = 1.0
    meta.tick(rig.r.t, DT)
    assert keys.deck is two                        # never inverted off air


def test_a_held_chase_lets_go_on_the_deck_leaving_air(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    one.chase(True)
    assert one.reg.chasing
    steps = len(one.undo.stack)
    rig.mix.xfade = 1.0
    meta.tick(rig.r.t, DT)
    assert not one.reg.chasing and meta.on_air is two
    assert one.undo._kept is None
    assert len(one.undo.stack) <= steps + 1


def test_only_the_deck_on_air_lands_the_meta_after_a_crossing(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    assert one.reg.lands(one.reg["output.dim"]) and not two.reg.lands(one.reg["output.dim"])
    rig.mix.xfade = 1.0
    meta.tick(rig.r.t, DT)
    assert two.reg.lands(one.reg["output.dim"]) and not one.reg.lands(one.reg["output.dim"])


def test_a_desk_fader_on_a_meta_param_reads_on_across_the_middle(rig):
    """Over the MASTER's real row and fake ports: a crossing is a pointer's move, and
    the catch of a meta controller fader stays (`MidiIO._follow_pointer`)."""
    meta, one, two = rig.meta, rig.one, rig.two
    midi = rig.r.midi
    midi.point(meta.pointer("apc40"), meta.panel_pointer)
    gain = one.reg["output.dim"]
    gain.set_norm(0.5)
    midi.poll()
    row = next(b for b in midi.table.bindings if b.source == "cc:0:14")
    at = round(gain.norm * 127)
    rig.r.inp.queue.extend([cc(14, at), cc(14, at + 1)])
    midi.poll()
    midi._land_all()
    assert row.caught is True
    was = gain.norm
    rig.mix.xfade = 1.0
    meta.tick(rig.r.t, DT)
    assert meta.pointer("apc40").deck is two and midi.reg is two.reg
    midi.poll()
    assert row.caught is True and gain.norm == was
    rig.r.inp.queue.append(cc(14, at + 3))
    midi.poll()
    midi._land_all()
    assert gain.norm > was


def test_a_timed_fade_runs_over_its_seconds_and_crosses_once(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    rig.one.reg["output.xfade_s"].set(1.0)
    writes = []
    p = one.reg["output.xfade"]
    real = p.set
    p.set = lambda v: (writes.append(v), real(v))
    moved = []
    meta.on_air_moved.append(moved.append)
    meta.crossfade()
    t = 50.0
    seen = []
    for _ in range(70):
        t += DT
        meta.tick(t, DT)
        seen.append(rig.mix.xfade)
    assert seen[0] == pytest.approx(DT)           # the first frame already moves
    assert seen[29] == pytest.approx(0.5, abs=DT)
    assert seen == sorted(seen) and seen[-1] == 1.0 and meta.timed is None
    assert writes and writes[-1] == 1.0
    assert moved == [two] and meta.on_air is two
    meta.crossfade()                              # and home, from the far end
    for _ in range(70):
        t += DT
        meta.tick(t, DT)
    assert rig.mix.xfade == 0.0 and meta.on_air is one


def test_zero_seconds_cuts_and_adds_no_undo_step(rig):
    meta, one, two = rig.meta, rig.one, rig.two
    one.reg["output.xfade_s"].set(0.0)
    stacks = (one.undo, two.undo, meta.undo)

    def frames(t0):
        # the stacks see a change only on their own tick, and close a step after SETTLE_S
        for k in range(1, 4):
            for u in stacks:
                u.tick(t0 + k * undo.SETTLE_S)

    frames(0.0)
    steps = [len(u.stack) for u in stacks]
    meta.crossfade()
    assert rig.mix.xfade == 0.0 and meta.on_air is one      # nothing until the frame
    meta.tick(10.0, DT)
    assert rig.mix.xfade == 1.0 and meta.on_air is two and meta.timed is None
    frames(10.0)
    assert [len(u.stack) for u in stacks] == steps
    assert not any(u._open for u in stacks)


def _timed_rig(tmp_path):
    r = _build(tmp_path)
    r.r.midi.point(r.meta.pointer("apc40"), r.meta.panel_pointer)
    r.r.reg["output.xfade_s"].set(30.0)
    r.meta.crossfade()
    r.meta.tick(0.0, DT)
    r.meta.tick(10.0, DT)
    assert r.mix.xfade == pytest.approx(1 / 3, abs=0.01)
    r.r.midi.poll()                                    # the moved value uncatches the fader
    return r.r, r.meta


def _caught_at_zero(tmp_path):
    """A 30-second fade asked from 0 with the desk's fader caught at 0."""
    b = _build(tmp_path)
    r, meta = b.r, b.meta
    r.midi.point(meta.pointer("apc40"), meta.panel_pointer)
    push(r, cc(apc40.CC_XFADE, 0))
    (row,) = [x for x in r.midi.table.bindings if x.target == "output.xfade"]
    assert row.caught
    r.reg["output.xfade_s"].set(30.0)
    meta.crossfade()
    meta.tick(0.0, DT)
    return r, meta


def _by_hand(tmp_path):
    b = _build(tmp_path)
    meta = b.meta
    b.one.reg["output.xfade_s"].set(2.0)
    meta.crossfade()
    meta.tick(10.0, DT)
    meta.tick(10.0 + DT, DT)
    b.one.reg["output.xfade"].set(0.25)
    meta.tick(10.0 + 2 * DT, DT)
    assert meta.timed is None and b.mix.xfade == 0.25
    meta.tick(11.0, DT)
    assert b.mix.xfade == 0.25


def _desk_far_from_the_value(tmp_path):
    """Soft pickup alone would ignore it until it crossed the moving value."""
    r, meta = _timed_rig(tmp_path)
    xf = r.reg["output.xfade"]
    at = xf.value
    (row,) = [b for b in r.midi.table.bindings if b.target == "output.xfade"]
    assert not row.caught
    push(r, cc(apc40.CC_XFADE, 110), cc(apc40.CC_XFADE, 113))    # far above the value
    assert meta.timed is None and xf.value == pytest.approx(at)
    meta.tick(20.0, DT)
    assert xf.value == pytest.approx(at)                         # ended where it was
    push(r, cc(apc40.CC_XFADE, 30))                              # across it: caught
    assert row.caught


def _desk_several_steps(tmp_path):
    r, meta = _caught_at_zero(tmp_path)
    push(r, cc(apc40.CC_XFADE, 1), cc(apc40.CC_XFADE, 4))
    assert meta.timed is None


@pytest.mark.parametrize("scenario", [_by_hand, _desk_far_from_the_value, _desk_several_steps])
def test_a_real_hand_move_ends_a_timed_fade_where_it_is(tmp_path, clean_undo, scenario):
    scenario(tmp_path)


def _jitter_at_rest(tmp_path):
    r, meta = _timed_rig(tmp_path)
    for v in (0, 1, 0, 2, 1, 2, 0):
        push(r, cc(apc40.CC_XFADE, v + 110))
    assert meta.timed is not None
    meta.tick(40.0, DT)
    assert r.mix.xfade == 1.0


def _jitter_caught_at_the_end(tmp_path):
    """One step, even a caught one, is written by nobody, and `tick` runs on."""
    r, meta = _caught_at_zero(tmp_path)
    for step in (0, 1, 0, 2, 1):
        push(r, cc(apc40.CC_XFADE, step))
        meta.tick(0.1, DT)
        assert meta.timed is not None
    meta.tick(15.0, DT)
    assert r.mix.xfade == pytest.approx(0.5, abs=0.01)
    meta.tick(31.0, DT)
    assert r.mix.xfade == 1.0


def _fader_resting_where_the_fade_passes(tmp_path):
    """It would catch as the value crosses it, and end the fade between the ends."""
    r, meta = _timed_rig(tmp_path)
    (row,) = [b for b in r.midi.table.bindings if b.target == "output.xfade"]
    rest = 64
    push(r, cc(apc40.CC_XFADE, rest))
    for t, jitter in ((15.5, 65), (16.0, 64)):        # the value passes the pot's 0.5
        meta.tick(t, DT)
        r.midi.poll()
        push(r, cc(apc40.CC_XFADE, jitter))
        assert meta.timed is not None and not row.caught
    meta.tick(31.0, DT)
    assert r.mix.xfade == 1.0


@pytest.mark.parametrize("scenario", [_jitter_at_rest, _jitter_caught_at_the_end,
                                      _fader_resting_where_the_fade_passes])
def test_jitter_never_ends_a_timed_fade(tmp_path, clean_undo, scenario):
    scenario(tmp_path)


def test_the_mix_controls_are_clamped_unsaved_unmodulatable_meta_params():
    from hyperspace.params import Registry, part_of

    reg, mix = Registry(), Mix()
    assert register_xfade(reg, mix) == ["output.xfade", "output.xfade_s"]
    fade, secs = reg["output.xfade"], reg["output.xfade_s"]
    for p in (fade, secs):
        assert p.group == "output" and not p.persist and not p.modulatable
        assert part_of(p) == "shared_meta"
    fade.set(0.25)
    secs.set(3.0)
    assert (mix.xfade, mix.seconds) == (0.25, 3.0)
    fade.set(2.0)
    assert mix.xfade == 1.0
    assert reg.snapshot("output") == {}
