"""The control API's clients in the scene-setter slot: polled after every
listed device so their writes land last, capped per frame, bounded per
client; and the ramp, the engine's glide on a base."""

from __future__ import annotations

import pytest
from support.undo import DT, SETTLE, boot, labels

from hyperspace import devices, surface, undo
from hyperspace.surface import Batch, ClientsDevice, Command
from hyperspace.surface import device as client_device


@pytest.fixture()
def rig(tmp_path):
    r = boot(tmp_path / "home")
    r.table.set_routes([])
    r.api = surface.Surface(deck=r.deck)
    r.cd = ClientsDevice(r.api)
    yield r
    undo.install(None)


def _frame(r, n: int = 1) -> None:
    for _ in range(n):
        r.t += DT
        r.clock.tick(r.t)
        try:
            r.cd.poll(DT, r.t)
        except RuntimeError:
            pass                                    # the registry's guard's to say
        r.undo.tick(r.t)
        r.meta_undo.tick(r.t)
        r.reg.apply()


def _send(r, c, *cmds, answer=None, **kw):
    return r.cd.send(c, Batch(c.id, tuple(cmds), **kw), answer)


def _set(pid, **args):
    return Command("set", pid, args)


def _ramp(pid, **args):
    return Command("ramp", pid, args)


class _Desk:
    """A listed device whose rows write `pid` in the scene-setter slot."""

    role = kind = "desk"
    error = ""

    def __init__(self, reg, pid, norm):
        self.reg, self.pid, self.norm = reg, pid, norm
        self.io = object()

    def poll(self, dt, now):
        self.reg[self.pid].set_norm(self.norm)

    def learn(self, learn):
        pass

    def act(self, router):
        pass

    @property
    def status(self):
        return "connected"


def test_a_clients_write_lands_after_a_desks_in_the_same_frame(rig):
    reg = devices.DeviceRegistry(devices=[_Desk(rig.reg, "shape.1.bright", 0.2)])
    reg.clients = rig.cd
    t = rig.api.hello("telephone")
    _send(rig, t, _set("shape.1.bright", norm=0.8))
    reg.poll(DT, rig.t)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.8)


def test_between_clients_the_batch_that_arrived_last_lands_last(rig):
    a, b = rig.api.hello("telephone"), rig.api.hello("plugin", role=surface.PLUGIN)
    _send(rig, b, _set("shape.1.bright", norm=0.3))
    _send(rig, a, _set("shape.1.bright", norm=0.7))
    _frame(rig)
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.7)


def test_the_drain_stops_at_its_cap_and_the_rest_wait_for_the_next_frame(rig):
    t = rig.api.hello("telephone")
    got = []
    for i in range(client_device.MAX_BATCHES + 4):
        assert _send(rig, t, _set("shape.1.bright", norm=0.5), answer=got.append) is None
    _frame(rig)
    assert len(got) == client_device.MAX_BATCHES and len(rig.cd.waiting) == 4
    _frame(rig)
    assert len(got) == client_device.MAX_BATCHES + 4 and all(r.ok for r in got)


class _Spent:
    """A clock for the drain that moves `ms` with each batch landed."""

    def __init__(self, r, ms: float):
        self.t, land = 0.0, r.api.land

        def landing(batch, by):
            self.t += ms / 1000.0
            return land(batch, by)

        r.api.land = landing

    def __call__(self) -> float:
        return self.t


def test_once_the_drain_has_spent_its_time_only_a_panels_batches_land(rig, monkeypatch):
    monkeypatch.setattr(client_device, "_clock", _Spent(rig, client_device.BUDGET_MS * 0.6))
    t = rig.api.hello("telephone")
    panel = rig.api.hello("panel", role=surface.PANEL)
    got = []
    for _ in range(5):
        _send(rig, t, _set("shape.1.bright", norm=0.5), answer=lambda r: got.append("t"))
    for _ in range(3):
        _send(rig, panel, _set("shape.1.speed", norm=0.5), answer=lambda r: got.append("p"))
    _frame(rig)
    assert got == ["t", "p", "p", "p"]          # in turn while in budget, then the panel's alone
    assert len(rig.cd.waiting) == 4


def test_a_batch_that_alone_spends_more_than_the_budget_still_lands(rig, monkeypatch):
    monkeypatch.setattr(client_device, "_clock", _Spent(rig, client_device.BUDGET_MS * 5))
    t = rig.api.hello("telephone")
    got = []
    for _ in range(3):
        _send(rig, t, _set("shape.1.bright", norm=0.5), answer=got.append)
    for n in (1, 2, 3):
        _frame(rig)
        assert len(got) == n and got[-1].ok


def test_one_clients_backlog_never_holds_up_anothers_next_batch(rig, monkeypatch):
    monkeypatch.setattr(client_device, "_clock", _Spent(rig, client_device.BUDGET_MS * 2))
    flood, t = rig.api.hello("flood"), rig.api.hello("telephone")
    got = []
    for _ in range(client_device.QUEUE):
        _send(rig, flood, _set("shape.1.bright", norm=0.5), answer=lambda r: got.append("f"))
    _frame(rig)                                 # the flood's oldest spends the frame
    _send(rig, t, _set("shape.1.speed", norm=0.3), answer=lambda r: got.append("t"))
    _frame(rig)
    assert got == ["f", "t"]                    # its turn comes before the flood's next
    assert rig.reg["shape.1.speed"].norm == pytest.approx(0.3)


def test_clients_take_turns_and_each_lands_its_own_in_the_order_it_sent_them(rig):
    a, b = rig.api.hello("telephone"), rig.api.hello("plugin", role=surface.PLUGIN)
    got = []
    for v in (0.1, 0.2, 0.3):
        _send(rig, a, _set("shape.1.bright", norm=v), answer=lambda r, v=v: got.append(("a", v)))
    _send(rig, b, _set("shape.1.speed", norm=0.9), answer=lambda r: got.append(("b", 0.9)))
    _frame(rig)
    assert got == [("a", 0.1), ("b", 0.9), ("a", 0.2), ("a", 0.3)]
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.3)


def test_a_client_that_sends_faster_than_the_frame_lands_is_refused_busy(rig):
    t, other = rig.api.hello("telephone"), rig.api.hello("plugin", role=surface.PLUGIN)
    for _ in range(client_device.QUEUE):
        assert _send(rig, t, _set("shape.1.bright", norm=0.5)) is None
    full = _send(rig, t, _set("shape.1.bright", norm=0.5))
    assert full is not None and full.code == "busy"
    assert _send(rig, other, _set("shape.1.bright", norm=0.5)) is None


def test_an_answer_that_raises_is_the_devices_error_and_the_others_still_hear(rig):
    reg = devices.DeviceRegistry(devices=[])
    reg.clients = rig.cd
    t = rig.api.hello("telephone")
    heard = []
    _send(rig, t, _set("shape.1.bright", norm=0.4), answer=lambda r: 1 / 0)
    _send(rig, t, _set("shape.1.speed", norm=0.4), answer=heard.append)
    reg.poll(DT, rig.t)
    assert heard and heard[0].ok
    assert "telephone's answer raised ZeroDivisionError" in rig.cd.error and reg.error


def test_an_idle_client_slot_lands_nothing_and_marks_nothing(rig):
    from hyperspace import writes
    rig.api.hello("telephone")
    serial = writes.serial()
    rig.cd.poll(DT, rig.t)
    assert writes.serial() == serial


# ---- the ramp

def test_a_ramp_in_seconds_glides_the_base_and_lands_the_goal_exactly(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    got = []
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0), answer=got.append)
    _frame(rig)
    assert got[0].ok and got[0].results[0]["ramp"] == {"over": 1.0, "unit": "s"}
    _frame(rig, 29)
    assert 0.35 < p.norm < 0.65
    _frame(rig, 40)
    assert p.norm == pytest.approx(1.0) and rig.api.glides == []


def test_a_ramp_in_bars_follows_the_clock_and_its_meter(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    rig.clock.set_bpm(120.0)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1, unit="bars"))
    _frame(rig)
    g = rig.api.glides[0]
    assert g.unit == "beats" and g.length == rig.clock.beats_per_bar
    _frame(rig, 60)                                 # one second: two beats of four
    assert 0.4 < p.norm < 0.6
    _frame(rig, 61)
    assert p.norm == pytest.approx(1.0)


def test_anyone_elses_write_ends_a_ramp_and_it_writes_nothing_more(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0))
    _frame(rig, 10)
    p.set_norm(0.1)                                 # a desk's knob, say
    _frame(rig, 5)
    assert p.norm == pytest.approx(0.1) and rig.api.glides == []


def test_a_choice_ramps_by_switching_at_the_end(rig):
    t = rig.api.hello("telephone")
    form = rig.reg["shape.1.form"]
    was = form.text()
    _send(rig, t, _ramp("shape.1.form", choice="Cube", over=0.5))
    _frame(rig, 20)
    assert form.text() == was
    _frame(rig, 20)
    assert form.text() == "Cube"


def test_cancel_ends_a_ramp_where_it_is(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0))
    _frame(rig, 20)
    got = []
    _send(rig, t, Command("cancel", "shape.1.bright"), answer=got.append)
    _frame(rig)
    at = p.norm
    _frame(rig, 50)
    assert got[0].results[0]["cancelled"] == 1
    assert p.norm == at and 0.2 < at < 0.5


def test_a_new_ramp_on_the_same_param_takes_over_the_old(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0))
    _frame(rig, 10)
    _send(rig, t, _ramp("shape.1.bright", norm=0.0, over=0.2))
    _frame(rig, 30)
    assert p.norm == pytest.approx(0.0) and rig.api.glides == []


def test_a_ramp_is_one_undo_step_however_long_it_runs(rig):
    undo.install(rig.undo)
    _frame(rig, SETTLE)
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    was = p.norm
    _send(rig, t, _ramp("shape.1.bright", norm=1.0 if was < 0.5 else 0.0, over=2.0),
          _set("shape.1.speed", norm=0.9), label="fade it up")
    _frame(rig, 130 + SETTLE)
    assert labels(rig).count("telephone: fade it up") == 1
    assert labels(rig)[-1] == "telephone: fade it up"
    rig.undo.undo()
    assert p.norm == pytest.approx(was)


@pytest.mark.parametrize(("args", "code"), [
    ({"norm": 1.0, "over": 0}, "bad-value"),
    ({"norm": 1.0, "over": 1, "unit": "minutes"}, "bad-value"),
    ({"norm": 2.0, "over": 1}, "bad-value"),
    ({"norm": 1.0, "over": 1e308, "unit": "bars"}, "bad-value"),
])
def test_a_ramp_it_cannot_run_is_refused_in_words(rig, args, code):
    t = rig.api.hello("telephone")
    got = []
    _send(rig, t, _ramp("shape.1.bright", **args), answer=got.append)
    _frame(rig)
    assert not got[0].ok and got[0].refusal.code == code and rig.api.glides == []


def test_a_ramp_needs_its_time():
    got = Batch.from_json({"client": "t", "commands": [{"verb": "ramp", "id": "a", "norm": 1}]})
    assert isinstance(got, surface.Refusal) and got.words == "ramp a needs over"


def test_a_glide_that_raises_ends_alone_and_the_others_run_on(rig):
    t = rig.api.hello("telephone")
    a, b = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    a.set_norm(0.0)
    b.set_norm(0.0)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=0.5), _ramp("shape.1.speed", norm=1.0, over=0.5))
    _frame(rig)
    put = b.put
    b.put = lambda v: 1 / 0
    _frame(rig)
    assert "telephone's ramp on shape.1.speed raised ZeroDivisionError" in rig.cd.error
    b.put = put
    _frame(rig, 40)
    assert a.norm == pytest.approx(1.0) and rig.api.glides == []


def test_a_downbeat_triggered_mid_ramp_neither_snaps_it_back_nor_stalls_it(rig):
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    _frame(rig, 600)                                # the clock well past its downbeat
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=2, unit="beats"))
    _frame(rig, 30)
    halfway = p.norm
    rig.clock.trigger(rig.t)
    _frame(rig)
    assert p.norm >= halfway
    _frame(rig, 40)
    assert p.norm == pytest.approx(1.0)


def test_a_batch_that_ramps_and_cancels_one_param_stays_one_undo_step(rig):
    undo.install(rig.undo)
    _frame(rig, SETTLE)
    t = rig.api.hello("telephone")
    rig.reg["shape.1.bright"].set_norm(0.0)
    _frame(rig, SETTLE)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0), Command("cancel", "shape.1.bright"),
          _ramp("shape.1.bright", norm=0.5, over=0.5), _set("shape.1.speed", norm=0.9),
          label="settle it")
    _frame(rig, 40 + SETTLE)
    assert labels(rig).count("telephone: settle it") == 1 and labels(rig)[-1] == "telephone: settle it"
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.5)


def test_a_batch_leaves_a_step_a_held_control_keeps_open_to_that_control(rig):
    ended = []
    undo.keep_open("a dial held", rig.undo, on_end=lambda: ended.append(1))
    t = rig.api.hello("telephone")
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=0.2))
    _frame(rig, 20)
    assert ended == [] and rig.undo.keeping


def test_a_panels_ramp_on_a_meta_param_is_one_step_on_the_meta_stack(rig):
    _frame(rig, SETTLE)
    panel = rig.api.hello("panel", role=surface.PANEL)
    smooth = rig.reg["hands.smooth"]
    was = smooth.norm
    _send(rig, panel, _ramp("hands.smooth", norm=0.0 if was > 0.5 else 1.0, over=1.0), label="fade out")
    _frame(rig, 70 + SETTLE)
    assert [s.label for s in rig.meta_undo.stack].count("panel: fade out") == 1
    assert rig.meta_undo.stack[-1].label == "panel: fade out"


def test_a_batch_whose_landing_raises_is_answered_failed_and_the_queue_goes_on(rig):
    t = rig.api.hello("telephone")
    got = []
    land = rig.api.land
    calls = []

    def once(batch, by):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("a param's getter")
        return land(batch, by)
    rig.api.land = once
    _send(rig, t, _set("shape.1.bright", norm=0.4), answer=got.append)
    _send(rig, t, _set("shape.1.bright", norm=0.6), answer=got.append)
    _frame(rig)
    assert [r.ok for r in got] == [False, True] and got[0].refusal.code == "failed"
    assert rig.reg["shape.1.bright"].norm == pytest.approx(0.6)


def test_a_ramp_on_a_deck_and_a_meta_param_is_one_step_on_each_stack_closed_when_it_lands(rig):
    undo.install(rig.undo)
    _frame(rig, SETTLE)
    panel = rig.api.hello("panel", role=surface.PANEL)
    smooth = rig.reg["hands.smooth"]
    _send(rig, panel, _ramp("shape.1.bright", norm=1.0, over=0.5),
          _ramp("hands.smooth", norm=0.0 if smooth.norm > 0.5 else 1.0, over=0.5), label="both")
    _frame(rig)
    assert not rig.undo.keeping and not rig.meta_undo.keeping
    assert rig.undo._open is None and rig.meta_undo._open is None
    assert labels(rig)[-1] == "panel: both" and rig.meta_undo.stack[-1].label == "panel: both"
    _frame(rig, 40 + SETTLE)
    assert rig.api.glides == []
    assert labels(rig).count("panel: both") == 1 and labels(rig)[-1] == "panel: both"
    _send(rig, panel, _set("hands.smooth", norm=0.5), label="later")
    _frame(rig)
    assert [s.label for s in rig.meta_undo.stack][-2:] == ["panel: both", "panel: later"]


@pytest.mark.parametrize("during", ["set", "take-over", "cancel"])
def test_what_comes_during_a_ramp_is_a_step_of_its_own_and_undoes_alone(rig, during):
    undo.install(rig.undo)
    _frame(rig, SETTLE)
    t = rig.api.hello("telephone")
    bright, speed = rig.reg["shape.1.bright"], rig.reg["shape.1.speed"]
    alpha = rig.reg["shape.1.lines_alpha"]
    bright.set_norm(0.0)
    speed.set_norm(0.0)
    alpha_was = alpha.norm
    _frame(rig, SETTLE)
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=1.0), _ramp("shape.1.speed", norm=1.0, over=1.0),
          label="up")
    _frame(rig, 20)
    if during == "set":
        _send(rig, t, _set("shape.1.lines_alpha", norm=0.2 if alpha_was > 0.5 else 0.8), label="during")
    elif during == "take-over":
        _send(rig, t, _ramp("shape.1.bright", norm=0.5, over=0.5), label="during")
    else:
        _send(rig, t, Command("cancel", "shape.1.bright"), label="during")
    _frame(rig)
    held = bright.norm
    _frame(rig, 80 + SETTLE)
    assert rig.api.glides == [] and not rig.undo.keeping
    assert labels(rig)[-2:] == ["telephone: up", "telephone: during"]
    assert speed.norm == pytest.approx(1.0)
    assert bright.norm == pytest.approx({"set": 1.0, "take-over": 0.5, "cancel": held}[during])
    rig.undo.undo()                                 # the step sent during the ramp, alone
    assert alpha.norm == pytest.approx(alpha_was)
    assert (bright.norm, speed.norm) == pytest.approx((1.0, 1.0))
    rig.undo.undo()
    assert (bright.norm, speed.norm) == pytest.approx((0.0, 0.0), abs=1e-6)


def test_a_ramp_made_first_on_a_latched_stack_is_reached_by_the_undo_key(rig):
    undo.install(rig.undo)
    _frame(rig, SETTLE)
    assert rig.undo.latched
    t = rig.api.hello("telephone")
    p = rig.reg["shape.1.bright"]
    p.set_norm(0.0)
    rig.undo.stack.clear()
    _frame(rig, SETTLE)
    rig.undo.latched = True
    _send(rig, t, _ramp("shape.1.bright", norm=1.0, over=0.3))
    _frame(rig, 20 + SETTLE)
    assert p.norm == pytest.approx(1.0)
    undo.undo()
    assert p.norm == pytest.approx(0.0)


def test_cancel_and_take_over_reach_a_ramp_on_a_param_both_decks_share(tmp_path):
    from support.undo import boot as boot_deck

    from hyperspace import lfo
    from hyperspace.deck import Deck, MetaController
    r = boot_deck(tmp_path / "home")
    two = Deck.beside(r.deck, lfos=lfo.LFOs(seed=1))
    meta = MetaController(r.deck, two, mix=r.mix)
    try:
        shared = next(pid for pid in r.deck.reg.ids() if two.reg.get(pid) is r.deck.reg[pid]
                      and r.deck.reg[pid].kind is surface.engine.Kind.CONTINUOUS)
        api = surface.Surface(meta=meta)
        panel = api.hello("panel", role=surface.PANEL)
        p = r.deck.reg[shared]
        p.set_norm(0.0)
        assert api.land(Batch(panel.id, (_ramp(shared, norm=1.0, over=1.0),)), panel).ok
        panel.pointer.deck = two
        got = api.land(Batch(panel.id, (Command("cancel", shared),)), panel)
        assert got.ok and got.results[0]["cancelled"] == 1
        assert api.land(Batch(panel.id, (_ramp(shared, norm=0.5, over=1.0),)), panel).ok
        assert len([g for g in api.glides if not g.ended]) == 1
    finally:
        undo.install(None)
