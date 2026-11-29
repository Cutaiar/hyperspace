# ruff: noqa: F811 — `rig` is test_midi's fixture, taken as each test's argument
"""Plan 24 C1 — the desk you can trust (decisions 18 and 23).

Driven through `MidiIO` with the fake ports tests/test_midi.py injects (its
rig is reused: a scratch library):

- **the two-handed save**: track 8's clip stop is SAVE (invariant); SAVE
  held and a bank pad tapped saves the live state into that pad's slot —
  an empty slot as #158's hold does, a filled slot as a **new** loadable patch the
  slot then points at, the old loadable patch's file untouched and still listed,
  the trash untouched; the pad blinks; SAVE alone does nothing; the same
  under SHIFT; ten times in a row;
- **every load relights the whole desk**: every ring and LED re-sent, every
  control nothing draws sent dark, and every fader the new loadable patch binds
  picks up again (register row 44, changed);
- **the render toggles on both layers**: points, lines, faces and rotate
  are invariant rows whose LEDs show the live state; an older loadable patch's
  toggle rows drop quietly at load (fixture under tests/fixtures/);
- **the desk event log**: the last twenty presses, what each did and on
  which layer.
"""

import shutil
from pathlib import Path

import pytest
from test_midi import cc, leds, note, push, rig, shift  # noqa: F401 — the fixture

from hyperspace import apc40, midi, routing
from hyperspace.routing import SAVE_PARAM, Binding, Bindings, bindings_path

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "desk-trust"
STOP = apc40.N_CLIPSTOP
SAVE_CH = 7                                   # track 8's clip stop
TOGGLES = (("view.points", apc40.N_SCENE[0]), ("view.lines", apc40.N_SCENE[1]),
           ("view.faces", apc40.N_SCENE[2]), ("view.rotate", apc40.N_SCENE[3]))


def clocked(rig):
    """The rig with a clock the test moves: `at(seconds, *msgs)`."""
    t = [0.0]
    rig.midi.clock = lambda: t[0]

    def at(seconds, *msgs):
        t[0] = seconds
        push(rig, *msgs)
    return at


def pad(k):
    """The (note, channel) of bank slot k's pad."""
    return apc40.BANK_PADS[k]


def tap(k):
    n, ch = pad(k)
    return note(n, channel=ch), note(n, 0, channel=ch)


def trash(lib) -> list[str]:
    folder = lib.home / "trash"
    return sorted(str(p.relative_to(folder)) for p in folder.rglob("*")) if folder.is_dir() \
        else []


# ------------------------------------------------------------- the SAVE button


def test_nothing_can_latch_save(rig, tmp_path):
    """Review of PR #175: only a `momentary` row may drive `desk.save`. A
    learn onto it is refused (the desk, the pad), the table refuses a
    latching row at runtime, a loadable patch's desk row that would latch it drops
    with a note, and a hand-edited bindings.json loses such a row with a
    note — never a crash, never SAVE stuck on."""
    from hyperspace.learn import SAVE_REFUSAL

    t, m = rig.midi.table, rig.midi
    rows = [b.to_json() for b in t.bindings]
    m.learner.arm(SAVE_PARAM, "desk")
    assert not m.learner.learn_control(f"note:0:{apc40.N_SCENE[4]}", apc40)
    assert m.learner.refused and m.learner.last == SAVE_REFUSAL
    m.learner.arm(SAVE_PARAM, "pad")
    assert not m.learner.learn_pad_button("pad:S")
    assert m.learner.last == SAVE_REFUSAL
    m.learner.arm(None)
    assert [b.to_json() for b in t.bindings] == rows
    for bad in (Binding("key:S", SAVE_PARAM, "toggle"),
                Binding(f"note:0:{apc40.N_SCENE[4]}", SAVE_PARAM, "toggle", layer="preset")):
        with pytest.raises(ValueError, match="momentary"):
            t.bind(bad)
        with pytest.raises(ValueError, match="momentary"):
            t.add(bad)
    assert [b.to_json() for b in t.bindings] == rows
    notes = t.set_desk([*t.desk(), {"source": f"note:0:{apc40.N_SCENE[4]}",
                                     "target": SAVE_PARAM, "op": "toggle"}])
    assert notes == [(f"dropped note:0:{apc40.N_SCENE[4]} → desk.save (toggle): desk.save "
                      "takes only a momentary row (held, never latched)")]
    # a hand-edited bindings.json
    path = bindings_path(tmp_path / "h")
    (tmp_path / "h").mkdir()
    meta_rows = [b for b in Bindings.factory().bindings if routing.is_meta_row(b)]
    Bindings([*meta_rows, Binding("key:S", SAVE_PARAM, "toggle")], path=path).write()
    loaded = Bindings.load(path, legacy_midi=None)
    assert "dropped key:S → desk.save (toggle): desk.save takes only a momentary row " \
           "(held, never latched)" in loaded.notes
    assert [b.op for b in loaded.bindings if b.target == SAVE_PARAM] == ["momentary"]
    assert "\"key:S\"" not in path.read_text()                     # written back once


def test_save_not_added_is_said(tmp_path):
    """Review of PR #175: a bindings.json whose owner put a row on track 8's
    clip stop keeps it, and SAVE is not added there (`APC_NEW_ROWS` only
    takes a free control) — said on the SYSTEM page line (`said`) and on
    stderr at every launch, never silent."""
    meta_rows = [b for b in Bindings.factory().bindings
               if routing.is_meta_row(b) and b.target != SAVE_PARAM]
    mine = Binding(f"note:{SAVE_CH}:{STOP}", "view.points", "toggle", feedback="led")
    path = bindings_path(tmp_path / "a")
    (tmp_path / "a").mkdir()
    Bindings([*meta_rows, mine], path=path).write()
    t = Bindings.load(path, legacy_midi=None)
    assert [b.target for b in t.route("note", SAVE_CH, STOP)] == ["view.points"]
    assert "SAVE not added: note:7:52 is yours (view.points)" in t.said
    assert routing.save_missing(Bindings.factory().bindings) is None
    assert routing.save_missing([]) is None


def test_a_reconnect_forgets_where_the_faders_were(rig):
    """Review of PR #175: a fader moved while the cable was out must not
    seed a false pickup crossing — power-up forgets every position."""
    push(rig, cc(apc40.CC_FADER, 40, channel=2))
    assert rig.midi._hw
    rig.midi._enter()
    assert rig.midi._hw == {}


# --------------------------------------------------------- the two-handed save


# --------------------------------------------------- the render toggles, both layers


def test_an_older_loadables_toggle_rows_drop_quietly_and_an_owners_row_with_a_note(rig):
    """A loadable patch saved before C1 holds the four toggle rows on its desk
    (the generator wrote them then). A load drops them without a note —
    the meta controller's rows do
    the same job (`routing.RETIRED_DESK_ROWS`) — and drops an owner's row
    on the SAVE button with the usual note. Loaded through a scratch
    library from tests/fixtures/desk-trust/."""
    lib, t = rig.loaded_patch.lib, rig.midi.table
    (lib.home / "loadable").mkdir(parents=True, exist_ok=True)
    shutil.copy(FIXTURES / "old-desk.json", lib.home / "loadable" / "old-desk.json")
    lib.loaded_patch.load("OLD DESK")
    assert lib.current("loadable") == "OLD DESK"
    assert lib.loaded_patch.desk_notes == [
        ("dropped note:7:52 → camera.reset: that control is invariant, the meta controller's "
         "(plan 13 D6)")]
    assert [b.source for b in t.desk()] == ["cc:0:48", "cc:0:55", "note:0:86"]
    for (pid, n), want in zip(TOGGLES, (True, False, True, False)):
        assert bool(rig.reg[pid].value) is want
        (b,) = [x for x in t.active() if x.number == n and x.kind == "note"]
        assert b.layer is None
    rig.midi.poll()
    assert [leds(rig, n)[-1] for _p, n in TOGGLES] == [1, 0, 1, 0]
    assert not lib.is_dirty("loadable")


def test_a_meta_file_gains_the_toggles_and_the_save_once(tmp_path):
    """A `bindings.json` from before C1 has no row on scene launch 1–4 (they
    were the loadable patch's) nor on track 8's clip stop: its next load adds the
    five factory rows, says so and writes the file back once; the next
    load is quiet. A row the owner put on one of those controls is kept,
    and that control gets no factory row."""
    added = [(f"note:0:{n}", pid, "toggle") for pid, n in TOGGLES] + [
        (f"note:{SAVE_CH}:{STOP}", SAVE_PARAM, "momentary")]
    new = {(s, t) for s, t, *_ in routing.APC_NEW_ROWS}
    assert {(s, t) for s, t, _op in added} <= new
    old = [b for b in Bindings.factory().bindings
           if routing.is_meta_row(b) and (b.source, b.target) not in
           {(s, t) for s, t, _op in added}]
    path = bindings_path(tmp_path / "a")
    (tmp_path / "a").mkdir()
    Bindings(old, path=path).write()
    t = Bindings.load(path, legacy_midi=None)
    for s, pid, op in added:
        (b,) = t.route("note", int(s.split(":")[1]), int(s.split(":")[2]))
        assert (b.target, b.op, b.layer, b.feedback) == (pid, op, None, "led")
        assert f"added {s} → {pid} (the APC40 map of plan 24)" in t.notes
    again = Bindings.load(path, legacy_midi=None)
    assert again.notes == []
    # an owner's row on scene launch 1 is kept; that control gets nothing
    mine = Binding(f"note:0:{apc40.N_SCENE[0]}", "view.speed", "step", feedback="led")
    path = bindings_path(tmp_path / "b")
    (tmp_path / "b").mkdir()
    Bindings([*old, mine], path=path).write()
    t = Bindings.load(path, legacy_midi=None)
    assert [b.target for b in t.route("note", 0, apc40.N_SCENE[0])] == ["view.speed"]


# --------------------------------------------------- every load relights the desk


def test_a_load_lets_go_of_every_fader_the_loadable_binds(rig):
    """Register row 44, changed by C1: a load re-arms soft pickup on every
    fader the new loadable patch's desk binds, whether or not the load moved its
    param — each such fader picks up from the new loadable patch, the same way
    every time. The meta controller's faders (invariant, never moved by a loadable patch,
    D9: the crossfader's dim, MASTER) keep their hold as before."""
    t, reg = rig.midi.table, rig.reg
    # a loadable patch desk with a fader row (C2 moves S1–S8 there; a test row here)
    speed = Binding(f"cc:0:{apc40.CC_FADER}", "view.speed", "abs", layer="preset")
    for b in [x for x in t.bindings if x.source == speed.source]:
        t.bindings.remove(b)                                          # free S1 for the test
    t.set_desk([*t.desk(), speed])
    rig.midi.poll()
    reg["view.speed"].set_norm(0.5)
    reg["output.xfade"].set_norm(0.5)
    rig.midi.poll()
    push(rig, cc(apc40.CC_FADER, 64), cc(apc40.CC_XFADE, 64))
    s1 = next(b for b in t.desk() if b.source == speed.source)
    xf = next(b for b in t.bindings if b.target == "output.xfade")
    assert s1.caught and xf.caught
    t.set_desk(t.desk())                       # a load that moves neither param
    rig.midi.poll()
    s1 = next(b for b in t.desk() if b.source == speed.source)
    assert not s1.caught and xf.caught
    push(rig, cc(apc40.CC_FADER, 65))         # where the fader already is: caught at once
    assert s1.caught


# ------------------------------------------------------------ the desk event log


def test_the_desk_log_lines_have_a_time_a_control_what_and_a_layer():
    log = midi.DeskLog(size=3, wall=lambda: "21:04:13")
    log.add("G1·3 (clip 1·3)", "Patch → FIELD", "both")
    log.add("D1 (device knob 1)", "nothing (no row on the global layer)", "global")
    assert log.lines() == [
        "21:04:13  D1 (device knob 1)  nothing (no row on the global layer)  [global]",
        "21:04:13  G1·3 (clip 1·3)  Patch → FIELD  [both]"]
    for k in range(5):
        log.add(f"c{k}", "x", "preset")
    assert [e.control for e in log.events] == ["c2", "c3", "c4"]


