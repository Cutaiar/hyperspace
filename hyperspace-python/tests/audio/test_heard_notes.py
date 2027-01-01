"""The note an analyzer hears: its pitch, how it settles, its `tone@<id>`
lanes, and a `keys` modifier turning it into a value for each key."""

from types import SimpleNamespace

import numpy as np
import pytest

from hyperspace import devices as D
from hyperspace import modifiers, routespec, tones
from hyperspace.audio import AudioEngine, Bus
from hyperspace.control import Control
from hyperspace.graphmodel import OUT, VNode, VPort, summary
from hyperspace.graphview import device_node, device_removal
from hyperspace.modifiers import Modifier
from hyperspace.params import build_meta, build_registry
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.routing_sources import FIXED_LANES, TONE_SCHEME, Sources
from hyperspace.view import ViewState

RATE = 48_000.0
DT = 1 / 60
HOP = 800


def hz(note: float) -> float:
    return 440.0 * 2 ** ((note - 69) / 12)


def brass(notes, seconds: float = 0.4, amp: float = 0.2, fundamental: float = 0.3) -> np.ndarray:
    """`notes` (MIDI; None a rest) played one after another without a break:
    ten harmonics, the first quieter than the second."""
    n = int(seconds * RATE)
    f = np.repeat([0.0 if m is None else hz(m) for m in notes], n)
    phase = 2 * np.pi * np.cumsum(f) / RATE
    loud = np.repeat([0.0 if m is None else 1.0 for m in notes], n)
    x = fundamental * np.sin(phase)
    for k in range(2, 11):
        x += 0.7 ** (k - 2) * np.sin(k * phase) * (k * f < RATE / 2)
    return amp * loud * x / 2


def engine() -> tuple[AudioEngine, Bus]:
    eng, bus = AudioEngine(), Bus(2, RATE)
    eng.attach_bus("scarlett", bus)
    eng.add_analyzer("horn", "scarlett", [[2, 1.0]])
    return eng, bus


def play(eng, bus, x, each=lambda: None) -> None:
    """`x` on input 2, a frame at a time."""
    for i in range(0, len(x) - HOP + 1, HOP):
        block = np.zeros((HOP, 2))
        block[:, 1] = x[i : i + HOP]
        bus.push(block)
        eng.step(DT)
        each()


@pytest.mark.parametrize("rate", [44_100.0, 48_000.0, 96_000.0, 192_000.0])
def test_pitch_is_within_a_few_cents_over_the_range_even_with_a_weak_fundamental(rate):
    t = np.arange(tones.window(rate)) / rate
    for note in range(40, 85):
        x = sum(a * np.sin(2 * np.pi * k * hz(note) * t + k)
                for k, a in ((1, 0.1), (2, 1.0), (3, 0.8), (4, 0.5), (5, 0.3)))
        heard, clear = tones.pitch(x, rate)
        assert 12 * np.log2(heard / hz(note)) == pytest.approx(0, abs=0.1), note
        assert clear > 0.9


@pytest.mark.parametrize("rate", [44_100.0, 48_000.0, 192_000.0])
def test_a_sound_over_the_range_is_no_note_rather_than_one_octaves_down(rate):
    t = np.arange(tones.window(rate)) / rate
    for note in range(90, 118):
        _hz, clear = tones.pitch(np.sin(2 * np.pi * hz(note) * t), rate)
        assert clear < tones.CLEAR, note


@pytest.mark.parametrize("note", [45, 63, 81])
@pytest.mark.parametrize("harmonic, strength", [(2, 4.0), (2, 6.0), (4, 5.0)])
def test_a_strong_harmonic_is_not_taken_for_the_note(note, harmonic, strength):
    t = 2 * np.pi * hz(note) * np.arange(tones.window(48_000.0)) / 48_000.0
    got, clear = tones.pitch(np.sin(t) + strength * np.sin(harmonic * t), 48_000.0)
    assert clear >= tones.CLEAR and got == pytest.approx(hz(note), rel=0.01)


@pytest.mark.parametrize("rate", [44_100.0, 48_000.0])
def test_a_bright_note_is_not_taken_for_one_whose_period_fits_the_samples(rate):
    """Its dips are narrow, and one between two samples must not look shallow."""
    t = 2 * np.pi * np.arange(tones.window(rate)) / rate
    for note in range(60, 88):
        partials = range(1, int(20_000 // hz(note)) + 1)
        got, clear = tones.pitch(sum(0.9 ** k * np.sin(k * hz(note) * t) for k in partials), rate)
        assert clear >= tones.CLEAR and got == pytest.approx(hz(note), rel=0.01), note


def test_an_analyzer_from_before_a_hot_reload_goes_on_and_can_hear_notes():
    eng, bus = engine()
    lst = eng.analyzer("horn")
    del lst.notes, lst.tone
    lst.on_reload()
    play(eng, bus, brass([63]))
    assert not lst.notes and lst.live
    lst.notes = True
    play(eng, bus, brass([63]))
    held = lst.tone
    lst.on_reload()
    assert lst.tone is held and held.note == 63, "a later reload keeps the note"


def test_a_low_note_is_heard_from_a_high_rate_interface():
    rate = 192_000.0
    eng, bus = AudioEngine(), Bus(1, rate)
    eng.attach_bus("fast", bus)
    eng.add_analyzer("bass", "fast", [[1, 1.0]])
    eng.analyzer("bass").notes = True
    x = 0.3 * np.sin(2 * np.pi * hz(40) * np.arange(int(rate / 2)) / rate)
    for block in x.reshape(-1, 3200):
        bus.push(block[:, None])
        eng.step(DT)
    assert eng.analyzer("bass").tone.note == 40


def test_silence_and_noise_are_no_note():
    assert tones.pitch(np.zeros(1920), RATE) == (0.0, 0.0)
    noise = 0.2 * np.random.default_rng(1).normal(size=int(RATE))
    tr = tones.NoteTracker()
    for i in range(0, len(noise) - 4096, HOP):
        assert tr.step(noise[i : i + 4096], RATE, DT).tolist() == list(tones.REST)


def test_each_note_of_a_slurred_line_is_named_once_and_quickly():
    eng, bus = engine()
    lst = eng.analyzer("horn")
    lst.notes = True
    line, seen = [58, 60, 63, 70, 69, 63], []
    play(eng, bus, brass(line), lambda: seen.append(lst.tone.note))
    frames = len(seen) // len(line)
    runs = [n for i, n in enumerate(seen) if n is not None and (i == 0 or seen[i - 1] != n)]
    assert runs == line, "no note between two notes, none twice"
    for k, note in enumerate(line):
        late = seen[k * frames :].index(note) + 1
        assert late * DT <= 0.1, f"note {note} took {late} frames"


def test_a_note_holds_through_vibrato_and_reports_the_bend():
    t = np.arange(int(RATE)) / RATE
    wobble = 0.4 * np.sin(2 * np.pi * 5 * t)
    x = 0.3 * np.sin(2 * np.pi * np.cumsum(hz(63 + wobble)) / RATE)
    tr, notes, bends = tones.NoteTracker(), set(), []
    for i in range(0, len(x) - 4096, HOP):
        lanes = tr.step(x[i : i + 4096], RATE, DT)
        if lanes[2]:
            notes.add(tr.note)
            bends.append(lanes[4])
    assert notes == {63}
    assert min(bends) < 0.4 and max(bends) > 0.6


@pytest.mark.parametrize("seconds", [0.25, 1.0, 3.0])
def test_the_pitch_follows_a_slide_without_a_jump(seconds):
    """Up a fifth: `note` steps, `pitch` moves through what is between."""
    n = int(seconds * RATE)
    line = np.concatenate([np.full(12_000, 60.0), np.linspace(60, 67, n), np.full(12_000, 67.0)])
    x = 0.3 * np.sin(2 * np.pi * np.cumsum(hz(line)) / RATE)
    tr, heard = tones.NoteTracker(), []
    for i in range(0, len(x) - 4096, HOP):
        lanes = tr.step(x[i : i + 4096], RATE, DT)
        if lanes[2]:
            heard.append(lanes[0] * tones.NOTE_TOP)
    most = 7 / (seconds / DT)
    assert max(np.abs(np.diff(heard))) < 2 * most + 0.05
    assert heard[0] == pytest.approx(60, abs=0.1) and heard[-1] == pytest.approx(67, abs=0.1)


def test_a_sound_under_the_floor_starts_no_note():
    quiet = brass([63], amp=0.001)
    tr = tones.NoteTracker(floor=-50.0)
    for i in range(0, len(quiet) - 4096, HOP):
        assert tr.step(quiet[i : i + 4096], RATE, DT)[2] == 0
    tr.floor = -80.0
    for i in range(0, len(quiet) - 4096, HOP):
        tr.step(quiet[i : i + 4096], RATE, DT)
    assert tr.note == 63


def test_the_lanes_are_fed_by_name_only_while_the_analyzer_hears_notes():
    eng, bus = engine()
    lst, src = eng.analyzer("horn"), Sources()
    play(eng, bus, brass([63]))
    eng.publish(src)
    assert src.feeds.get("tone@horn") is None
    lst.notes = True
    play(eng, bus, brass([63]))
    eng.publish(src)
    assert src.names["tone@horn"] == {"pitch": 0, "note": 1, "gate": 2, "level": 3, "bend": 4}
    pitch, note, gate, level, bend = src.feeds["tone@horn"]
    assert pitch * tones.NOTE_TOP == pytest.approx(63, abs=0.1)
    assert round(note * tones.NOTE_TOP) == 63 and gate == 1 and 0 < level < 1
    assert bend == pytest.approx(0.5, abs=0.05)
    lst.notes = False
    eng.publish(src)
    assert src.feeds["tone@horn"] is None and "tone@horn" not in src.names


def test_silence_ends_the_note():
    eng, bus = engine()
    lst = eng.analyzer("horn")
    lst.notes = True
    play(eng, bus, brass([63]))
    assert lst.tone.note == 63
    play(eng, bus, brass([None]))
    assert lst.tone.note is None and lst.tone.lanes.tolist() == list(tones.REST)
    play(eng, bus, brass([None], seconds=2.0))
    play(eng, bus, brass([58]))
    assert lst.tone.note == 58, "heard again after the channel's transform rested"


def test_the_switch_and_the_floor_are_the_analyzers_own_saved_settings():
    eng, _bus = engine()
    reg = build_meta(Control(eng), eng)
    lst = eng.analyzer("horn")
    reg["band.horn.notes"].set(True)
    reg["band.horn.floor"].set(-30.0)
    assert lst.notes and lst.tone.floor == pytest.approx(-30.0)
    for pid in ("band.horn.notes", "band.horn.floor"):
        assert pid in reg.snapshot() and not reg[pid].modulatable


def test_the_device_offers_its_note_lanes_while_it_hears_notes():
    eng, _bus = engine()
    dev = D.AnalyzerDevice("horn", {"source": "scarlett", "taps": [[2, 1.0]]}, D.Context(audio=eng))
    dev.open()
    bands = len(device_node(dev)[1])
    dev.listener.notes = True
    ports = device_node(dev)[1]
    assert [p.address for p in ports[bands:]] == [f"tone@horn:{n}" for n in tones.LANES]


def test_a_folded_analyzer_node_counts_its_bands_apart_from_its_note():
    ref = SimpleNamespace(kind="analyzer")
    ports = [VPort(a, a, OUT, addr=a) for a in ("lane@horn:0", "lane@horn:1")]
    node = VNode("device:horn", "device", "horn", ref=ref, ports=ports)
    assert summary(node)[0] == "2 bands · 0 patched"
    node.ports = ports + [VPort(a, a, OUT, addr=a) for a in ("tone@horn:note", "tone@horn:gate")]
    assert summary(node)[0] == "2 bands and its note · 0 patched"


def test_removing_an_analyzer_counts_the_rows_that_read_its_note():
    dev = D.AnalyzerDevice("horn", {"source": "mic"}, D.Context())
    rows = [Binding("tone@horn:note", "shape.1.scale", "push", 0.5)]
    assert device_removal([dev], "device:horn", rows).dormant == 1


def test_a_played_note_reaches_a_param_through_its_own_key():
    """Sound to picture: Eb is 0.9, Bb is 0.2, and the param follows."""
    eng, bus = engine()
    eng.analyzer("horn").notes = True
    view = ViewState()
    reg = build_registry(view, Control(eng), eng)
    src = Sources()
    router = Router(reg, Bindings(), sources=src)
    table = router.table
    table.add_modifier("keys", ("tone@horn:pitch",), reg)
    reg["mod.1.eb"].set(0.9)
    reg["mod.1.bb"].set(0.2)

    def frame():
        eng.publish(src)
        router.modulate(DT)
    for note, want in ((63, 0.9), (70, 0.2), (75, 0.9), (None, 0.9)):
        play(eng, bus, brass([note]), frame)
        assert router.feeds["mod"][1] == pytest.approx(want), f"after {note}"
    reg["mod.1.hold"].set(False)
    play(eng, bus, brass([None]), frame)
    assert router.feeds["mod"][1] == 0.0


def test_a_keys_modifier_forgets_its_held_note_when_its_input_changes():
    eng, bus = engine()
    eng.add_analyzer("quiet", "scarlett", [[1, 1.0]])
    for ident in ("horn", "quiet"):
        eng.analyzer(ident).notes = True
    reg = build_registry(ViewState(), Control(eng), eng)
    src = Sources()
    router = Router(reg, Bindings(), sources=src)
    router.table.add_modifier("keys", ("tone@horn:pitch",), reg)
    reg["mod.1.eb"].set(0.9)

    def frame():
        eng.publish(src)
        router.modulate(DT)
    play(eng, bus, brass([63, None]), frame)
    assert router.feeds["mod"][1] == pytest.approx(0.9)
    router.table.set_modifier_input("mod.1", 0, "tone@quiet:pitch")
    play(eng, bus, brass([None]), frame)
    assert router.feeds["mod"][1] == 0.0


def test_a_push_from_the_bend_is_centred_on_in_tune():
    eng, bus = engine()
    lst = eng.analyzer("horn")
    lst.notes = True
    reg = build_registry(ViewState(), Control(eng), eng)
    src = Sources()
    router = Router(reg, Bindings([Binding("tone@horn:bend", "shape.1.bright", "push", 0.5)]), sources=src)

    def pushed(note):
        play(eng, bus, brass([note]), lambda: eng.publish(src))
        router.modulate(DT)
        reg.apply()
        return reg["shape.1.bright"].eff_norm - reg["shape.1.bright"].norm
    assert pushed(None) == 0.0
    assert pushed(63) == pytest.approx(0.0, abs=0.02)
    lst.notes = False
    eng.publish(src)
    assert "tone@horn" not in src.rests


def test_following_loudness_scales_the_keys_value_and_silence_is_nothing():
    """The same Eb, loud then soft: the value follows, only while the switch is on."""
    eng, bus = engine()
    eng.analyzer("horn").notes = True
    reg = build_registry(ViewState(), Control(eng), eng)
    src = Sources()
    router = Router(reg, Bindings(), sources=src)
    router.table.add_modifier("keys", ("tone@horn:pitch",), reg)
    reg["mod.1.eb"].set(0.8)

    def heard(note, amp):
        def frame():
            eng.publish(src)
            router.modulate(DT)
        play(eng, bus, brass([note], amp=amp), frame)
        return router.feeds["mod"][1], src.feeds["tone@horn"][tones.LANES.index("level")]
    assert heard(63, 0.3)[0] == pytest.approx(0.8) == heard(63, 0.05)[0]
    reg["mod.1.loudness"].set(True)
    loud, soft = heard(63, 0.3), heard(63, 0.05)
    assert loud[0] == pytest.approx(0.8 * loud[1]) and soft[0] == pytest.approx(0.8 * soft[1])
    assert soft[0] < 0.8 * loud[0]
    assert heard(None, 0.0)[0] == 0.0, "hold keeps no sound going"


def test_an_input_that_says_no_loudness_plays_at_full():
    m = Modifier("mod.1", "keys", ["ext:0"], {"loudness": 1.0})
    assert modifiers.loudness(m) is None


def test_the_sources_know_the_note_lanes_as_the_tracker_has_them():
    lanes = FIXED_LANES[TONE_SCHEME]
    assert tuple(lanes) == tones.LANES and tuple(lanes.values()) == tones.REST


def test_the_pitch_lane_and_the_keys_modifier_count_notes_alike():
    assert routespec.NOTE_TOP == tones.NOTE_TOP
    assert len(modifiers.KEYS) == 12 and Modifier("mod.1", "keys").out == modifiers.VALUE
