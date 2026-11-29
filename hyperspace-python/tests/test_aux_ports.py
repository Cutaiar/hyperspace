"""Plan 65: GRAPH draws an effect's `aux` port only when its file reads one
(`fx.EffectSpec.aux`: Blend and Displace on this build), or when a saved
wire goes into it — that wire still loads, is drawn and can be deleted. A
copy follows the effect it copies."""

from __future__ import annotations

from hyperspace import graphview


def _ports(view, name):
    n = view.node(f"render:{name}")
    assert n is not None, name
    return {p.name for p in n.ports if p.direction == graphview.IN}


def test_with_no_effect_state_to_ask_every_port_is_drawn():
    assert graphview.aux_shown(object(), "wave")
