"""A pad's presses said to the meta table, for a client's own rows to hear."""

from __future__ import annotations

from support.presses import deliver

from hyperspace import gamepad
from hyperspace.pads import lanes
from hyperspace.params import Registry
from hyperspace.routing import Binding, Bindings, Router

from ._3 import FakePad


def test_every_button_and_direction_pressed_is_heard_but_a_skipped_one():
    table = Bindings([Binding("pad:S", "nothing.here", "toggle")])
    router = Router(Registry(), table)
    pad = FakePad()
    pad.hits = {gamepad.A, gamepad.MENU}
    pad.hat = lanes.HAT_UP
    deliver(router, pad, 0.0)
    assert sorted(table.meta_table.take_presses()) == [
        ("hat:N", None), ("pad:MENU", None), ("pad:S", None)]
    deliver(router, pad, 0.0, skip=frozenset({"pad:S"}))
    assert sorted(table.meta_table.take_presses()) == [("hat:N", None), ("pad:MENU", None)]
    deliver(router, pad, 0.0, buttons=False)              # a press that completed a learn
    assert table.meta_table.take_presses() == []


def test_a_second_pads_presses_carry_its_role():
    table = Bindings([])
    router = Router(Registry(), table)
    pad = FakePad()
    pad.hits = {gamepad.B}
    deliver(router, pad, 0.0, role="p2")
    assert table.meta_table.take_presses() == [("pad@p2:E", None)]
