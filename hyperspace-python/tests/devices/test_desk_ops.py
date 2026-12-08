# ruff: noqa: F811 — fixtures are taken as each test's argument
"""Each desk op writes the base as it says, and every op is a scene-setter."""

from __future__ import annotations

import mido
import pytest
from support.analyzer import seat
from support.midi import cc, note, push, rig, shift  # noqa: F401
from support.undo import boot

from hyperspace import apc40
from hyperspace.midi import Binding
from hyperspace.params import CHASE_PARAM, Kind
from hyperspace.routing import ABS14
from hyperspace.view import pattern_of, shape_of


@pytest.fixture()
def chase_rig(tmp_path):
    return boot(tmp_path / "home")


def _note(on: bool, number: int = 94, channel: int = 0):
    kind = "note_on" if on else "note_off"
    return mido.Message(kind, channel=channel, note=number, velocity=127 if on else 0)


def _row_on_desk(rig, src: str = "note:0:94") -> Binding:
    """A person's row on a desk button, as `bindings.json` may hold one: no Learn
    lands one, and a file's patch-layer row on it drops with a note."""
    return rig.table.add(Binding(src, CHASE_PARAM, "momentary"))


def _abs14_rig(rig):
    """An abs14 row on CC 19 / 51 with no pickup, on a continuous param."""
    t = rig.midi.table
    pid = "instances.1.amplitude"
    t.add(Binding("cc:0:19", pid, ABS14, pickup=False))
    t.slew = 0.0
    return rig.reg[pid]


@pytest.mark.slow
def test_abs_rows_set_the_norm(rig):
    for x in rig.midi.bindings:
        if x.target == "output.xfade":
            x.pickup = False
    g = rig.reg["output.xfade"]
    push(rig, cc(apc40.CC_XFADE, 0))
    assert g.value == 0.0
    push(rig, cc(apc40.CC_XFADE, 127))
    assert g.norm == 1.0

    # an abs knob on the pattern enum lands every pattern, in order, its ring following
    # `pattern.1.mode` is an enum on an absolute knob. Turned from one end to the other
    # and back, it lands on every pattern, one step at a time, in order (never a skip,
    # never a jump back), each value where `set_norm` puts it, and the ring follows the
    # pattern the knob landed on. The knob smoothing never glides an enum (it is a
    # discrete target), so each turn lands at once.
    from hyperspace.params import PATTERNS

    m = rig.midi
    slew0 = m.table.slew
    m.table.slew = 0.12                               # smoothing on, as in the app
    (row,) = [b for b in m.table.desk() if b.source == "cc:*:19"]
    assert (row.target, row.op, row.feedback, row.layer) == ("pattern.1.mode", "abs", "ring",
                                                             "preset")
    p = rig.reg["pattern.1.mode"]
    n = len(PATTERNS)
    assert p.kind is Kind.ENUM and p.steps == n - 1
    for x in m.bindings:
        x.pickup = False
    seen: list[int] = []
    for v in [*range(128), *range(127, -1, -1)]:
        push(rig, cc(0x13, v))
        k = int(p.value)
        assert k == round(v / 127 * (n - 1)), v
        rings = [msg.value for msg in rig.out.sent
                 if msg.type == "control_change" and msg.control == 0x13]
        assert rings[-1] == round(k / (n - 1) * 127), v           # the ring: where it landed
        if not seen or seen[-1] != k:
            seen.append(k)
    up = seen[:n]
    assert up == list(range(n))                                   # every pattern, in order
    assert seen[n - 1:] == list(range(n - 1, -1, -1))             # and back down
    assert pattern_of(rig.view).mode == 0
    # a global-layer abs row sets each meta param's norm, unmodulated
    m.table.slew = slew0
    for i, pid in enumerate(["band.ctl.gain", "band.ctl.dyn", "band.ctl.trim", "band.ctl.0.post",
                             "band.ctl.0.f", "tempo.bpm", "tempo.nudge", "output.bg"]):
        q = rig.reg[pid]
        assert not q.modulatable
        m.table.add(Binding(f"cc:7:{99 + i}", pid, "abs", layer="global", pickup=False))
        m.table.set_layer("global")
        for v in (0, 127, 64):
            push(rig, cc(99 + i, v, channel=7))
            assert q.norm == pytest.approx(v / 127, abs=0.01), (pid, v)
        assert not q.modulated                  # set, not held: its base is the value
        m.table.set_layer("preset")


def test_the_factory_shift_faders_ride_the_controlled_analyzers_band_and_master(rig):
    """The APC itself, nothing added: SHIFT up, S1 is `band.ctl.0.post`, S7
    `band.ctl.dyn`, S8 `band.ctl.trim` — the analyzer node's `band.analyzer.0.post`,
    `.dyn`, `.trim` — each caught at its own value, then moved."""
    r = rig
    seat(r.reg, r.audio)
    shift(r)
    for channel, pid in ((0, "band.analyzer.0.post"), (6, "band.analyzer.dyn"),
                         (7, "band.analyzer.trim")):
        p = r.reg[pid]
        here = round(p.norm * 127)
        to = here + 5 if here < 100 else here - 5
        push(r, cc(apc40.CC_FADER, here, channel=channel),
             cc(apc40.CC_FADER, to, channel=channel))
        assert p.norm == pytest.approx(to / 127, abs=0.02), pid


def test_abs14_joins_the_msb_and_its_lsb(rig):
    p = _abs14_rig(rig)
    push(rig, cc(19, 64), cc(51, 5))
    assert p.norm == pytest.approx(((64 << 7) | 5) / 16383, abs=1e-6)
    push(rig, cc(51, 100))                       # an LSB alone: with the MSB it has
    assert p.norm == pytest.approx(((64 << 7) | 100) / 16383, abs=1e-6)
    push(rig, cc(19, 10))                        # an MSB alone: at the poll's end
    assert p.norm == pytest.approx(((10 << 7) | 100) / 16383, abs=1e-6)
    # an MSB with its LSB in one poll writes once, never a value in between
    push(rig, cc(19, 6), cc(51, 127))
    seen = []
    real = p.set
    p.set = lambda v: (real(v), seen.append(p.norm))[0]
    push(rig, cc(19, 7), cc(51, 0))
    assert seen == [pytest.approx((7 << 7) / 16383, abs=1e-6)]
    del p.set
    # the LSB of a 14-bit row reaches no other row
    other = rig.reg["shape.1.depth4"]
    rig.midi.table.add(Binding("cc:0:51", other.id, "abs", pickup=False))
    before = other.norm
    push(rig, cc(19, 64), cc(51, 127))
    assert other.norm == pytest.approx(before)
    assert p.norm == pytest.approx(((64 << 7) | 127) / 16383, abs=1e-6)
    # a 14-bit row rests between detents and a 7-bit row does not
    v = (64 << 7) | 5
    rig.midi.table.slew = 0.05                    # with smoothing: the glide lands there too
    now = [0.0]
    rig.midi.clock = lambda: now[0]
    push(rig, cc(19, 64), cc(51, 5))
    now[0] = 1.0
    rig.midi.poll()
    assert p.norm == pytest.approx(v / 16383, abs=1e-6)
    assert round(p.norm * 100) / 100 != pytest.approx(p.norm, abs=1e-6)   # not on a detent
    q = rig.reg["shape.1.depth4"]
    rig.midi.table.add(Binding("cc:0:2", q.id, "abs", pickup=False))
    push(rig, cc(2, 77))
    now[0] = 2.0
    rig.midi.poll()
    assert q.norm == pytest.approx(round(77 / 127 * q.steps) / q.steps, abs=1e-6)


def test_relative_step_and_pitch_bend_ops(rig):
    shape_of(rig.view).form = 5
    push(rig, cc(apc40.CC_CUE, 1))    # +1
    assert shape_of(rig.view).form == 6
    push(rig, cc(apc40.CC_CUE, 126))  # −2 in two's complement
    assert shape_of(rig.view).form == 4
    b = rig.reg["shape.1.bright"]
    p0 = b.position()
    push(rig, note(apc40.N_UP))
    assert b.position() == p0 + 3
    push(rig, note(apc40.N_LEFT))
    assert rig.control.selb == 0  # clamps at the first band
    push(rig, note(apc40.N_RIGHT))
    assert rig.control.selb == 1
    rig.midi.table.bind(Binding("pitch:0", "shape.1.orientation.x", "abs", pickup=False))
    rig.inp.queue.append(mido.Message("pitchwheel", channel=0, pitch=8191))
    rig.midi.poll()
    assert rig.reg["shape.1.orientation.x"].norm == pytest.approx(1.0, abs=1e-3)


def test_note_toggles_and_triggers_act_on_the_press(rig):
    assert not shape_of(rig.view).faces
    push(rig, note(apc40.N_SCENE[2]), note(apc40.N_SCENE[2], 0))
    assert shape_of(rig.view).faces
    last = [m for m in rig.out.sent if m.type == "note_on" and m.note == apc40.N_SCENE[2]][-1]
    assert last.velocity == 1
    push(rig, note(apc40.N_SCENE[2]), note(apc40.N_SCENE[2], 0))
    assert not shape_of(rig.view).faces
    last = [m for m in rig.out.sent if m.type == "note_on" and m.note == apc40.N_SCENE[2]][-1]
    assert last.velocity == 0
    shape_of(rig.view).orientation = [0.0, 1.0, 0.0]
    push(rig, note(apc40.N_SCENE[4]))
    assert shape_of(rig.view).orientation[1] == 0.0
    lit = [m for m in rig.out.sent if m.type == "note_on" and m.note == apc40.N_SCENE[4]]
    assert lit[-1].velocity == 1
    push(rig, note(apc40.N_SCENE[4], 0))
    lit = [m for m in rig.out.sent if m.type == "note_on" and m.note == apc40.N_SCENE[4]]
    assert lit[-1].velocity == 0


@pytest.mark.parametrize("change", ["unchanged", "removed", "retargeted", "switched off",
                                    "its rows forgotten"])
def test_a_momentary_desk_row_holds_the_chase_while_down(chase_rig, change):
    rig = chase_rig
    src = "note:0:94"
    _row_on_desk(rig, src)
    rows = [b for b in rig.table.bindings if b.source == src and b.target == CHASE_PARAM]
    assert [(b.target, b.op) for b in rows] == [(CHASE_PARAM, "momentary")]
    rig.inp.queue.append(_note(True))
    rig.midi.poll()
    assert rig.reg.chasing
    row = rows[0]
    if change == "removed":
        rig.table.remove(row)
    elif change == "retargeted":
        row.target = "shape.1.lines"               # as the desk rows' combo does
    elif change == "switched off":
        row.enabled = False
    elif change == "its rows forgotten":
        rig.midi._held.clear()                  # the release finds no rows of the press
        rig.table.remove(row)
    rig.inp.queue.append(_note(False))
    rig.midi.poll()
    assert not rig.reg.chasing and not rig.reg[CHASE_PARAM].__dict__["_pressed_by"]
