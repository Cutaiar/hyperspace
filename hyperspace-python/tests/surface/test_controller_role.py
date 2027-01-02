"""A controller's session (`clients.CONTROLLER`): its commands land as a hand on a desk does, and no
client over the wire may be one."""

from __future__ import annotations

import pytest
from support.undo import boot

from hyperspace import routing, surface
from hyperspace.params import Kind
from hyperspace.surface.clients import CONTROLLER
from hyperspace.surface.commands import Batch, Command


@pytest.fixture()
def api(tmp_path):
    r = boot(tmp_path)
    r.undo.clear()
    s = surface.Surface(deck=r.deck)
    r.api, r.desk = s, s.hello("apc40", CONTROLLER)

    def do(verb, pid="", by=r.desk, **args):
        return s.land(Batch(by.id, (Command(verb, pid, args),)), by)
    r.do = do
    return r


def test_its_write_lands_with_no_step_pushed_and_no_event(api):
    p = api.reg["shape.1.bright"]
    seq = api.api.watched.seq
    assert api.do("set", p.id, norm=0.25).ok
    assert p.norm == pytest.approx(0.25, abs=1 / p.steps)
    assert not [e for e in api.api.watched.log if e["seq"] > seq and e["kind"] == "written"]
    assert api.undo.stack == []             # (undo's own look gathers it into one, a frame later)
    # it may write what only a panel may besides: a desk's controls are the meta controller's too
    assert api.do("set", "output.dim", norm=0.5).ok


def test_between_lands_a_norm_off_the_detents_and_without_it_on_one(api):
    p = api.reg["shape.1.bright"]
    u = 0.5 + 0.4 / p.steps
    api.do("set", p.id, norm=u, between=True)
    assert p.norm == pytest.approx(u, abs=1e-9)
    api.do("set", p.id, norm=u)
    assert p.norm == pytest.approx(round(u * p.steps) / p.steps, abs=1e-9)


def test_a_choice_by_its_place_and_one_that_is_not_there(api):
    p = next(q for q in api.reg if q.kind is Kind.ENUM and len(q.names) > 2 and q.has is None and not q.alias)
    assert api.do("set", p.id, at=2).ok and int(p.base) == 2
    for bad in (len(p.names), -1, True, "x"):
        assert not api.do("set", p.id, at=bad).ok
    assert not api.do("set", "shape.1.bright", at=0).ok and int(p.base) == 2


def test_touch_and_keep_live_say_whether_the_param_took_it(api):
    p = api.reg["shape.1.bright"]
    assert api.do("touch", p.id, norm=0.3).results[0] == {"id": p.id, "taken": False}
    heard = []
    p.touched = lambda u: heard.append(u) or True
    assert api.do("touch", p.id, norm=0.3).results[0]["taken"] and heard == [0.3]
    assert not api.do("keep_live", p.id, at=0).ok
    bank = next(q for q in api.reg if q.held is not None and q.save_into is not None)
    bank.held, bank.save_into = (lambda k: False), (lambda k: heard.append(k))
    assert api.do("keep_live", bank.id, at=1).results[0]["done"] is False
    assert api.do("keep_live", bank.id, at=1, over=True).results[0]["done"] is True and heard[-1] == 1


def test_it_has_its_own_verbs_alone(api):
    for verb, args in (("undo", {}), ("ramp", {"norm": 0.5}), ("reset", {})):
        got = api.do(verb, "" if verb == "undo" else "shape.1.bright", **args)
        assert not got.ok and got.refusal.code == "role", verb


def test_no_client_over_the_wire_may_say_it(tmp_path):
    from hyperspace.surface.clients import ROLES
    assert CONTROLLER not in ROLES
    with pytest.raises(ValueError, match="roles ="):
        surface_device(tmp_path).open()


def surface_device(folder):
    from hyperspace.surface.wire.server import ControlDevice
    return ControlDevice("control", {"dir": str(folder), "roles": [CONTROLLER]})


def _at_once(p, op, value):
    """`op` by the param's own writers."""
    if op == "step":
        p.step(value)
    elif op == "toggle":
        p.cycle(1) if p.kind is Kind.ENUM else p.toggle()
    elif p.kind is Kind.CONTINUOUS:
        p.set_norm(float(value))
    else:
        p.set(bool(value) if p.kind is Kind.TOGGLE else value)


def test_a_buttons_op_as_a_command_writes_what_the_op_itself_would(api):
    """`routing.move` says as a command what the param's own writer does, for every kind of param."""
    seen = set()
    for p in list(api.reg):
        shape = (p.kind, p.wrap, p.taper is None, p.has is None, p.integer, bool(p.alias), p.steps)
        if shape in seen or p.kind in (Kind.TEXT, Kind.TRIGGER):
            continue
        seen.add(shape)
        first = p.base
        starts = (0.0, 0.5, 1.0) if p.kind is Kind.CONTINUOUS else (False, True) if p.kind is Kind.TOGGLE \
            else (0, max(len(p.names) - 1, 0))
        for op, value in (("step", 1), ("step", -1), ("step", 3), ("toggle", 1), ("set", 1), ("set", 0)):
            if op == "set" and p.kind is Kind.ENUM and value >= len(p.names):
                _, args = routing.move(p, op, value)
                assert not api.do("set", p.id, **args).ok       # a choice that is not there is refused
                continue
            for start in starts:
                ends = []
                for how in ("act", "command"):
                    p.set_norm(start) if p.kind is Kind.CONTINUOUS else p.set(start)
                    if how == "act":
                        _at_once(p, op, value)
                    elif (made := routing.move(p, op, value)) is not None:
                        assert api.do(made[0], p.id, **made[1]).ok, (p.id, op, value)
                    ends.append(p.base)
                assert ends[0] == pytest.approx(ends[1], abs=1e-9), (p.id, op, value, start)
        p.set(first)
    assert {s[0] for s in seen} == {Kind.CONTINUOUS, Kind.TOGGLE, Kind.ENUM}
