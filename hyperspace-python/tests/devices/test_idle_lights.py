"""Idle lights: when they start, what counts as a touch, yield_to apps, ending dark.
No hardware: fake ports and a clock the test moves."""

from types import SimpleNamespace as NS

import mido
import pytest
from support.midi import FakeIn, FakeOut, cc, leds, note, rig  # noqa: F401

from hyperspace import apc40, idle_effects, idle_lights
from hyperspace.devices import MidiDevice
from hyperspace.idle_lights import AppWatch, IdleLights, Light, from_entry
from hyperspace.midi import MidiIO


class Clock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t


def _anim(after=10.0, watch=None, pattern=lambda light, t: 1.0):
    clock = Clock()
    lights = (Light("note", 7, 0), Light("note", 7, 1), Light("cc", 0, 2, levels=None))
    return IdleLights(lights, after=after, pattern=pattern, watch=watch, clock=clock), clock


def _desk(rig, profile, after=1.0, never=()):  # noqa: F811
    """A desk with an idle animation and a clock the test moves; nothing yields."""
    clock = Clock()
    inp, out = FakeIn(), FakeOut()
    if profile == "generic":
        rig.midi.table.midi_roles = ("apc40", "flx4")
        io = MidiIO(rig.reg, rig.midi.table, port="DDJ-FLX4", profile="generic", inp=inp,
                    out=out, learner=rig.midi.learner, role="flx4")
        name = "ddj-flx4"
    else:
        io, inp, out, name = rig.midi, rig.inp, rig.out, "apc40"
    entry = {"lights": name, "after": after, "yield_to": []}
    if never:
        entry["never"] = list(never)
    io.idle = from_entry(entry, clock=clock)
    return NS(io=io, inp=inp, out=out, clock=clock)


def _lights(msgs):
    return {(m.type, m.channel, getattr(m, "note", getattr(m, "control", None))):
            getattr(m, "velocity", getattr(m, "value", None)) for m in msgs}


# what the FLX4 sent in the probe's 120 s with no hand on it: its crossfader's
# 14-bit pair on channel 6, the MSB (CC 31) wandering a step, the LSB (CC 63) anywhere
FLX4_TWITCH = ["B6 1F 43", "B6 3F 1E", "B6 1F 42", "B6 3F 6B", "B6 1F 42", "B6 3F 37",
               "B6 1F 42", "B6 3F 03", "B6 1F 41", "B6 3F 4F", "B6 1F 41", "B6 3F 1B"]


def _twitch_msgs():
    return [mido.Message.from_hex(h) for h in FLX4_TWITCH]


def test_idle_starts_only_after_after_seconds_untouched(rig):  # noqa: F811
    a, clock = _anim(after=10.0)
    assert a.tick() == [] and not a.running
    clock.t = 9.9
    assert a.tick() == []
    clock.t = 10.0
    assert a.tick() == [("note", 7, 0, 127), ("note", 7, 1, 127), ("cc", 0, 2, 127)]
    assert a.running

    d = _desk(rig, "generic")
    d.io.poll()
    assert d.out.sent == []                     # generic: nothing is ever sent but this
    d.clock.t = 1.0
    d.io.poll()
    first = list(d.out.sent)
    assert first and d.io.idle.running
    assert all(m.type in ("note_on", "control_change") for m in first)
    d.out.sent.clear()
    d.inp.queue.append(note(0, 127, channel=7))     # a pad press
    d.io.poll()
    assert not d.io.idle.running
    dark = _lights(d.out.sent)
    lit = {k for k, v in _lights(first).items() if v}
    assert lit and lit <= set(dark) and set(dark.values()) == {0}


def test_a_touch_ends_it_and_every_light_it_drew_goes_dark(rig):  # noqa: F811
    lit = {"on": True}
    a, clock = _anim(after=5.0, pattern=lambda light, t: 1.0 if lit["on"] else 0.0)
    clock.t = 5.0
    a.tick()
    lit["on"] = False
    clock.t = 6.0
    a.tick()                                    # every light now 0: nothing to darken
    lit["on"] = True
    clock.t = 7.0
    a.tick()                                    # lit again
    a.touched()
    out = a.tick()
    assert sorted(out) == [("cc", 0, 2, 0), ("note", 7, 0, 0), ("note", 7, 1, 0)]
    assert a.ended and not a.running
    assert a.tick() == [] and not a.ended       # the next frame: quiet, waiting again
    clock.t = 12.0
    assert a.tick() and a.running               # untouched long enough: it starts again

    d = _desk(rig, "generic")
    d.clock.t = 1.0
    d.io.poll()
    d.out.sent.clear()
    d.io.close()
    assert d.out.sent and {m.velocity if m.type == "note_on" else m.value
                           for m in d.out.sent} == {0}


def _a_three_step_move_is_a_touch(_):
    a, clock = _anim()
    assert not a.is_touch("cc", 6, 31, 66)               # the first: only where it is
    clock.t = 1.0
    assert not a.is_touch("cc", 6, 31, 67)               # a twitch
    clock.t = 2.0
    assert a.is_touch("cc", 6, 31, 70)                   # three steps: moved
    assert a.is_touch("note", 7, 0, 127)                 # a pad
    assert a.is_touch("note", 7, 0, 0)
    assert a.is_touch("sysex", 0, 0, 0)


def _a_sysex_answer_is_a_touch(rig):  # noqa: F811
    d = _desk(rig, "generic")
    d.clock.t = 1.0
    d.io.poll()
    d.inp.queue.append(mido.Message("sysex", data=[0x00, 0x40, 0x05]))
    d.io.poll()
    assert not d.io.idle.running


def _a_jog_spin_is_a_touch_by_its_rate(_):
    a, clock = _anim()
    said = []
    for k in range(idle_lights.BURST_N):
        clock.t = 5.0 + k * 0.02
        said.append(a.is_touch("cc", 0, 0x22, 65))       # one value, over and over
    assert said[-1] and not any(said[:-1])


def _a_clock_tick_is_no_touch(rig):  # noqa: F811
    d = _desk(rig, "generic")
    d.clock.t = 1.0
    d.io.poll()
    d.inp.queue.append(mido.Message("clock"))
    d.clock.t = 2.0
    d.io.poll()
    assert d.io.idle.running


def _a_twitching_crossfader_is_no_touch(rig):  # noqa: F811
    d = _desk(rig, "generic")
    d.clock.t = 1.0
    d.io.poll()
    msgs = _twitch_msgs()
    for k in range(0, len(msgs), 2):
        d.clock.t = 1.0 + k * 0.22
        d.inp.queue.extend(msgs[k:k + 2])               # each pair in one poll
        d.io.poll()
    assert d.io.idle.running
    d.inp.queue.append(note(0, 127, channel=7))
    d.io.poll()
    assert not d.io.idle.running


@pytest.mark.parametrize("scenario", [
    _a_three_step_move_is_a_touch,
    _a_sysex_answer_is_a_touch,
    _a_jog_spin_is_a_touch_by_its_rate,
    _a_clock_tick_is_no_touch,
    _a_twitching_crossfader_is_no_touch,
])
def test_what_counts_as_a_touch(rig, scenario):  # noqa: F811
    scenario(rig)


def test_an_lsb_is_only_one_straight_after_its_msb():
    a, clock = _anim()
    a.is_touch("cc", 6, 31, 66)
    assert not a.is_touch("cc", 6, 63, 10)              # straight after: the LSB
    clock.t = 1.0
    a.is_touch("cc", 6, 31, 66)
    clock.t = 1.0 + 2 * idle_lights.PAIR_S
    a.is_touch("cc", 6, 63, 10)                         # too late: a control of its own
    clock.t = 2.0
    assert a.is_touch("cc", 6, 63, 90)

    a, clock = _anim()
    for k, v in enumerate((10, 30, 50)):                # device knob 1 (CC 16)
        clock.t = k * 1.0
        a.is_touch("cc", 0, 16, v)
    said = []
    for k, v in enumerate((20, 40, 60, 80)):            # track knob 1 (CC 48), later
        clock.t = 10.0 + k * 0.3
        said.append(a.is_touch("cc", 0, 48, v))
    assert said[1:] == [True, True, True]


def test_it_never_runs_while_a_yield_to_app_runs():
    procs = ["finder"]
    watch = AppWatch(["rekordbox"], look=lambda: procs, start=False)
    a, clock = _anim(after=0.0, watch=watch)
    watch.check()
    assert a.tick() and a.running
    procs.append("rekordbox")
    watch.check()
    assert a.tick() == [("note", 7, 0, 0), ("note", 7, 1, 0), ("cc", 0, 2, 0)]
    clock.t = 100.0
    assert a.tick() == [] and not a.running     # untouched for ages, still yielding
    procs.remove("rekordbox")
    watch.check()
    assert a.tick() and a.running

    w = AppWatch(["Rekordbox"], look=lambda: ["launchd", "rekordboxagent"], start=False)
    assert w.check()
    w = AppWatch(["rekordbox"], look=lambda: ["serato dj pro"], start=False)
    assert not w.check()
    assert AppWatch([], look=lambda: ["rekordbox"], start=False).check() is False

    seen = []
    w = AppWatch(["rekordbox"], look=lambda: seen.append(1) or ["rekordbox"])
    for _ in range(200):
        if w.running:
            break
        import time
        time.sleep(0.005)
    w.stop()
    assert w.running and seen


def test_an_idle_entry_reads_its_shorthands_and_a_bad_one_says_what_is_wrong():
    assert from_entry(None) is None and from_entry(False) is None
    a = from_entry("ddj-flx4", start_watch=False)
    assert a is not None and a.after == idle_lights.AFTER_S
    assert a.watch is not None and a.watch.names == ("rekordbox",)    # yields by default
    b = from_entry(True, default_set="apc40", start_watch=False)
    assert b is not None and len(b.lights) == 87       # every lit button, no ring
    c = from_entry({"lights": "ddj-flx4", "after": 5, "pattern": "breathe", "yield_to": [],
                    "never": ["note:0:11", "note@ddj-flx4:1:11", "cc:0:2"]}, start_watch=False)
    assert c is not None and c.after == 5.0 and c.watch is None
    keys = {lt.key for lt in c.lights}
    assert ("note", 0, 11) not in keys and ("note", 1, 11) not in keys
    assert ("cc", 0, 2) not in keys and ("cc", 1, 2) in keys

    for bad in ("nope", True, 7, {"lights": "ddj-flx4", "pattern": "spin"},
                {"lights": "apc40", "pattern": ["ripple", "spin"]},
                {"lights": "apc40", "pattern": []},
                {"lights": "apc40", "pattern": "zoom", "shape": "Blob"},
                {"lights": "apc40", "pattern": "all", "each": 0},
                {"lights": "apc40", "pattern": "all", "each": float("inf")},
                {"lights": "ddj-flx4", "after": -1},
                {"lights": "ddj-flx4", "after": float("nan")},
                {"lights": "ddj-flx4", "never": ["sysex:0:1"]},
                {"lights": "ddj-flx4", "never": ["note:a:1"]}):
        with pytest.raises(ValueError, match="idle"):
            from_entry(bad, start_watch=False)


@pytest.mark.parametrize("name", sorted(idle_lights.SETS))
@pytest.mark.parametrize("pattern", sorted(idle_lights.PATTERNS))
def test_every_set_and_pattern_stays_in_midi_range(name, pattern):
    lights = idle_lights.SETS[name]()
    assert len({lt.key for lt in lights}) == len(lights)       # no light twice
    for t in (0.0, 0.37, 1.2, 3.9):
        for lt in lights:
            v = lt.value(idle_lights.PATTERNS[pattern](lt, t))
            assert 0 <= v <= 127 and 0 <= lt.channel <= 15 and 0 <= lt.number <= 127


def test_the_apc40_holds_its_feedback_while_idle_and_redraws_it_after(rig):  # noqa: F811
    """A pad's own LED message is sent at start-up, held back while the animation
    runs (even as its param changes) and sent again, with the new state, once a
    touch ends it. The pad is on the `never` list so the animation never draws it.
    Every light the desk lit that the animation drew is redrawn to its own state
    after the animation's dark frame, though nothing about it changed."""
    pad = next(b for b in rig.midi.table.desk() if b.target == "shape.1.plane.ZW" and b.kind == "note")
    n, ch = pad.number, pad.channel or 0
    d = _desk(rig, "apc40", never=[f"note:{ch}:{n}"])
    d.io.poll()
    assert leds(rig, n, ch) == [0]                       # its own light, as the desk draws it
    drawn = {lt.key for lt in d.io.idle.lights}
    own = {("note", m.channel, m.note): m.velocity for m in rig.out.sent if m.type == "note_on"}
    own = {k: v for k, v in own.items() if v and k in drawn}
    assert own                                           # lit by the desk, drawn by the animation
    d.clock.t = 1.0
    d.io.poll()
    assert d.io.idle.running
    since = len(rig.out.sent)
    param = rig.reg["shape.1.plane.ZW"]
    param.set(not param.value)                           # the pad's param moves while idle
    d.io.poll()
    assert d.io.idle.running and leds(rig, n, ch, since=since) == []
    d.inp.queue.extend([cc(0x30, 64), cc(0x30, 70)])     # a track knob turned
    d.io.poll()
    assert not d.io.idle.running
    assert leds(rig, n, ch, since=since) == [pad.on]     # redrawn, in the new state
    for (_, c, k), v in own.items():                     # each ends in its own state again
        assert leds(rig, k, c, since=since)[-1:] == [v], (c, k)


def test_the_apc40_set_is_every_lit_button_at_its_place_on_the_face_and_no_ring():
    """Its positions are apc40.LAYOUT's centres, so an effect crosses the real
    desk; the knob rings are left out (a ring value re-bases its knob)."""
    lights = {lt.key: lt for lt in idle_lights.SETS["apc40"]()}
    grid = [c for c in apc40.LAYOUT if c.kind == "grid" and c.source.startswith("note:")]
    assert len(grid) == len(lights)
    for c in grid:
        _kind, ch, num = c.source.split(":")
        lt = lights[("note", 0 if ch == "*" else int(ch), int(num))]
        assert (lt.x, lt.y) == pytest.approx((c.x + c.w / 2, c.y + c.h / 2)), c.source
        assert bool(lt.colours) == (int(num) in apc40.N_CLIP)
    assert dict(lights[("note", 0, 0x35)].colours) == {
        "green": apc40.GREEN, "yellow": apc40.YELLOW, "red": apc40.RED}
    assert not any(k[0] == "cc" for k in lights)


@pytest.mark.parametrize("name", sorted(idle_lights.SETS))
@pytest.mark.parametrize("pattern", idle_lights.pattern_names())
def test_every_effect_on_every_set_sends_only_values_its_lights_take(name, pattern):
    a = from_entry({"lights": name, "pattern": pattern, "yield_to": []}, start_watch=False)
    assert a is not None
    for t in (0.0, 0.37, 1.2, 3.9, 11.0):
        for lt, (level, colour) in zip(a.lights, a._levels(t), strict=True):
            for d in (None, 0.125, 0.875):
                v = lt.show(level, colour, d)
                assert v in (lt.levels or range(128)), (lt, level, colour)


def test_an_effect_colours_the_clip_grid_and_lights_a_one_colour_button_on():
    pad = idle_lights.SETS["apc40"]()[0]
    button = Light("note", 0, 0x52, levels=(0, 1))
    assert [pad.show(0.9, c) for c in ("green", "yellow", "red")] == [1, 5, 3]
    assert pad.show(0.4, "red") == 0 and pad.show(0.9, None) == 3     # no colour: the ramp
    assert button.show(0.9, "red") == 1 and button.show(0.4, "red") == 0


def test_dither_moves_the_threshold_so_a_middling_level_comes_and_goes():
    pad = idle_lights.SETS["apc40"]()[0]
    assert {pad.show(0.5, "red", d) for d in (0.125, 0.625, 0.375, 0.875)} == {0, 3}
    assert {pad.show(1.0, "red", d) for d in (0.125, 0.875)} == {3}


def test_a_list_plays_each_in_turn_and_the_next_spell_starts_on_the_next():
    clock = Clock()
    a = from_entry({"lights": "apc40", "pattern": ["ripple", "hearts", "wave"], "each": 10,
                    "after": 0, "yield_to": []}, start_watch=False, clock=clock)
    assert a is not None and a.names == ("ripple", "hearts", "wave")
    a.tick()
    first = a._effect
    assert a.running and first is not None and first[1] == "ripple"
    clock.t = 10.5
    a.tick()
    assert a._effect is not None and a._effect[1] == "hearts"
    clock.t = 20.5
    a.tick()
    assert a.names[a._at] == "wave" and a._effect is None      # a per-light pattern
    a.touched()
    a.tick()                                    # ended on wave
    clock.t = 21.0
    a.tick()                                    # the next spell: round to ripple, made anew
    assert a._effect is not None and a._effect[1] == "ripple" and a._effect[2] is not first[2]


def test_all_is_every_pattern_and_a_spell_makes_its_effect_afresh():
    clock = Clock()
    a = from_entry({"lights": "apc40", "pattern": "all", "after": 0, "yield_to": []},
                   start_watch=False, clock=clock)
    assert a is not None and a.names == idle_lights.pattern_names()
    one = from_entry({"lights": "apc40", "pattern": "fireworks", "after": 0, "yield_to": []},
                     start_watch=False, clock=clock)
    assert one is not None
    one.tick()
    made = one._effect
    one.touched()
    one.tick()
    clock.t = 1.0
    one.tick()
    assert one._effect is not None and made is not None and one._effect[2] is not made[2]


def test_a_hot_reload_reaches_the_effect_that_is_playing():
    """The desk hands the reloader its running effect under the class's own name,
    for every effect, and none between spells."""
    for name in idle_effects.EFFECTS:
        a = from_entry({"lights": "apc40", "pattern": name, "after": 0, "yield_to": []},
                       start_watch=False, clock=Clock())
        assert a is not None
        desk = MidiDevice("apc40", io=NS(idle=a))
        assert not [t for t in desk.targets() if t[1] == "idle_effects"]
        a.tick()
        (obj, _mod, cls), = [t for t in desk.targets() if t[1] == "idle_effects"]
        assert obj is a.effect and getattr(idle_effects, cls) is type(obj)
