"""Pair addresses: two discrete controls of a pad read as one polarised lane,
through the real `Router.pad` with a scripted real `gamepad.Pad`."""

# ruff: noqa: F811

import pytest
from support.paired_axes import ScriptedPad, clear_pad_rows, rig  # noqa: F401
from support.presses import deliver

import hyperspace.gamepad as gp
from hyperspace import routing_sources
from hyperspace.pads import lanes
from hyperspace.pads.models import MODELS, Model
from hyperspace.routing import Binding, Sources

from ._4 import players_rig, swapped  # noqa: F401

UP, DOWN = lanes.HAT_UP, lanes.HAT_DOWN
HAT, FACE = "pair:hat.N/hat.S", "pair:RB/LB"


def lane(rig, source: str) -> float:
    scheme, i = rig.router.lane(source)
    return float(rig.router.feeds[scheme][i])


# each step: the pad's frame, the totem's skip, and the lanes read after it
SCRIPTS = [
    pytest.param([
        ({}, frozenset(), {HAT: 0.5}),
        ({"hat": UP}, frozenset(), {HAT: 1.0}),
        ({}, frozenset(), {HAT: 0.5}),
        ({"hat": DOWN}, frozenset(), {HAT: 0.0}),
        ({"held": {gp.RB}}, frozenset(), {HAT: 0.5, FACE: 1.0}),
    ], id="each-pole-then-release"),
    pytest.param([
        ({"hat": UP | DOWN, "held": {gp.LB, gp.RB}}, frozenset(), {HAT: 0.5, FACE: 0.5}),
    ], id="both-poles-held"),
    pytest.param([
        ({"hat": DOWN}, frozenset({"hat:S"}), {HAT: 0.5}),
    ], id="a-pole-the-totem-skips"),
]


@pytest.mark.parametrize("script", SCRIPTS)
def test_a_pair_lane_reads_its_poles_and_rests_at_half(rig, script):
    pad = ScriptedPad()
    for k, (frame, skip, reads) in enumerate(script):
        pad.frame(**frame)
        if skip:
            deliver(rig.router, pad, 0.1 * k, skip=skip)
        else:
            deliver(rig.router, pad, 0.1 * k)
        for source, want in reads.items():
            assert lane(rig, source) == want, (k, source)


@pytest.mark.parametrize("how", ["pad lost", "device closed"])
def test_a_lost_or_closed_pad_unfeeds_its_pairs_and_the_route_lets_go(rig, how):
    clear_pad_rows(rig.table)            # the factory `hat:N` row would step the base too
    p = rig.reg["shape.1.bright"]
    rig.table.add(Binding(HAT, p.id, "push", 0.5))
    pad, other = ScriptedPad(), ScriptedPad()
    pad.frame()
    deliver(rig.router, pad, 0.0)
    rig.router.modulate(dt=1 / 60)
    rig.reg.apply()
    rest = p.value
    pad.frame(hat=UP)
    other.frame(hat=UP)
    deliver(rig.router, pad, 0.1)
    deliver(rig.router, other, 0.1, role="p2")
    rig.router.modulate(dt=1 / 60)
    rig.reg.apply()
    assert p.value > rest
    assert rig.router.feeds["pair"] is not None
    if how == "pad lost":
        pad.lose()
        assert not pad.on
        deliver(rig.router, pad, 0.2)
    else:
        rig.router.pad_lost()
    assert rig.router.feeds["pair"] is None
    assert rig.router.feeds["pair@p2"] is not None      # the second pad's is its own
    rig.router.modulate(dt=1 / 60)
    rig.reg.apply()
    assert p.value == pytest.approx(rest)
    rig.router.pad_lost("p2")
    assert rig.router.feeds["pair@p2"] is None


def test_a_step_row_on_a_pair_acts_as_the_two_rows_it_stands_for(rig):
    """The step model, the neutral default: the same steps, in the same order,
    as `hat:N +3` and `hat:S −3`, the file's two rows."""
    p = rig.reg["shape.1.bright"]
    script = [{"hat": UP}, {}, {"hat": UP | DOWN}, {"hat": DOWN}, {}, {"hat": DOWN}]

    def run(rows) -> list[int]:
        clear_pad_rows(rig.table)
        for b in rig.table.of("pair"):
            rig.table.remove(b)
        for b in rows:
            rig.table.add(b)
        p.set_position(40)
        pad = ScriptedPad()
        pad.frame()
        deliver(rig.router, pad, 0.0)
        out = []
        for k, f in enumerate(script):
            pad.frame(**f)
            deliver(rig.router, pad, 0.1 * (k + 1))
            out.append(p.position())
        return out
    two = run([Binding("hat:N", p.id, "step", 3.0), Binding("hat:S", p.id, "step", -3.0)])
    one = run([Binding("pair:hat.N/hat.S", p.id, "step", 3.0)])
    assert one == two == [43, 43, 43, 43, 43, 40]      # both together cancel


def test_other_button_ops_on_a_pair_are_refused(rig):
    with pytest.raises(ValueError):
        rig.table.add(Binding("pair:hat.N/hat.S", "shape.1.faces", "toggle"))


def test_a_second_pads_pair_is_its_own(rig, players_rig):
    first, second = ScriptedPad(), ScriptedPad()
    first.frame()
    second.frame(hat=UP)
    deliver(rig.router, first, 0.0)
    deliver(rig.router, second, 0.0, role="p2")
    assert lane(rig, "pair:hat.N/hat.S") == 0.5
    assert lane(rig, "pair@p2:hat.N/hat.S") == 1.0
    p = rig.reg["shape.1.speed"]
    rig.table.add(Binding("pair@p2:hat.N/hat.S", p.id, "step", 1.0))
    was = p.position()
    first.frame(hat=UP)
    second.frame()
    deliver(rig.router, first, 0.1)
    deliver(rig.router, second, 0.1, role="p2")
    assert p.position() == was          # the first pad's UP is not the second's
    first.frame()
    second.frame(hat=UP)
    deliver(rig.router, first, 0.2)
    deliver(rig.router, second, 0.2, role="p2")
    assert p.position() == was + 1

    # two players' pads on two decks: a pair at p2 fires from player 2's pad only
    swapped(players_rig)
    rig = players_rig
    q = rig.one.reg["shape.1.bright"]
    rig.one.table.add(Binding("pair@p2:S/E", "shape.1.bright", "step", 1.0))
    rig.frame()
    was = q.value
    rig.pad2.press("S")                          # role `p2`: player 1's, the bare pad
    rig.frame()
    assert q.value == was
    rig.pad2.press()
    rig.pad1.press("S")                          # role `pad`: player 2's
    rig.frame()
    assert q.value != was


def test_the_d_pad_and_the_cluster_are_two_namespaces():
    """`pair:N/S` is the cluster; the D-pad's pair says so."""
    from hyperspace.routing_sources import pair_poles
    hat, face = pair_poles("hat.N/hat.S"), pair_poles("N/S")
    assert [p.source for p in hat] == ["hat:N", "hat:S"] and all(p.hat for p in hat)
    assert [p.source for p in face] == ["pad:N", "pad:S"] and not any(p.hat for p in face)


@pytest.mark.parametrize("addr, names", [
    ("hat.N/hat.S", ("hat.N", "hat.S")), ("N/S", ("N", "S")), ("hat.N/N", ("hat.N", "N")),
    ("LP/RP", ("LP", "RP")), ("N/N", None), ("hat.X/S", None), ("Q/S", None), ("N", None)])
def test_the_pads_words_and_the_router_agree_on_which_addresses_are_pairs(addr, names):
    from hyperspace.pads import models
    assert models.pair_of(addr) == names
    poles = routing_sources.pair_poles(addr)
    assert (poles is None) == (names is None)
    if poles is not None:
        assert tuple(models.pole_name(p.source) for p in poles) == names


@pytest.mark.parametrize("first", ["the row", "a lookup before the first frame"])
def test_a_pair_resolves_only_from_two_real_buttons(rig, first):
    pad = ScriptedPad()
    if first == "the row":
        # a pair no model has is declared by its row: the pass reads the row
        rig.table.add(Binding("pair:S/hat.N", "shape.1.bright", "push", 0.5))
        pad.frame()
        deliver(rig.router, pad, 0.0)
        rig.router.modulate(dt=1 / 60)
        pad.frame(hat=UP)
        deliver(rig.router, pad, 0.1)
        assert lane(rig, "pair:S/hat.N") == 0.0
    else:
        # naming a pair before the first frame leaves the natural ones working
        assert rig.router.lane("pair:S/hat.N")[1] >= 0
        pad.frame(hat=UP)
        deliver(rig.router, pad, 0.0)
        assert lane(rig, HAT) == 1.0
        assert lane(rig, "pair:S/hat.N") == 0.0
    pad.frame(held={gp.A})
    deliver(rig.router, pad, 0.2)
    assert lane(rig, "pair:S/hat.N") == 1.0
    # pairs that name no two controls are dormant
    for addr in ("pair:hat.N/hat.N", "pair:UP", "pair:UP/NOPE", "pair:DEADZONE/UP"):
        assert rig.router.lane(addr)[1] == -1, addr


def test_a_pad_publishes_only_the_pairs_it_has():
    src = Sources()
    gp.publish(src, "axis", MODELS["x360"])
    assert "RP/LP" not in src.names["pair"] and "RFN/LFN" not in src.names["pair"]
    gp.publish(src, "axis", MODELS["edge"])     # another pad comes: its lanes, its words
    assert src.labels["pair"][src.names["pair"]["RB/LB"]] == "R1 / L1"
    # the Edge's back and Fn buttons hold the base chase, so they are no pair of its
    assert "RP/LP" not in src.names["pair"] and "RFN/LFN" not in src.names["pair"]
    backed = Model("backed", "a pad with free back and Fn buttons", "generic", "glfw",
                   caps=frozenset({"back", "fn"}))
    gp.publish(src, "axis", backed)
    assert "RP/LP" in src.names["pair"] and "RFN/LFN" in src.names["pair"]


def test_with_no_window_system_a_pair_is_dormant_and_retried(monkeypatch, rig):
    import sys

    import hyperspace
    monkeypatch.setattr(routing_sources, "_POLES", {})
    monkeypatch.delattr(hyperspace, "gamepad")
    monkeypatch.setitem(sys.modules, "hyperspace.gamepad", None)
    assert routing_sources.pair_poles("hat.N/hat.S") is None
    assert Sources().resolve("pair:hat.N/hat.S")[2] == -1
    assert routing_sources._POLES == {}                 # asked again once it is there
