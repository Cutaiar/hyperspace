"""The HANDS page's writes go through the panel's client: "mirror" copies an
axis's feel onto its twin as the setup's own `mirror` would, as one batch
of sets; a hand row's gate is the table's ``gate``; the solo chip and the
calibration buttons are the tracker's verb."""

from __future__ import annotations

import copy
from types import SimpleNamespace as NS

from support.local_client import local_client
from support.ui_shell import build_rig, landed, page_frame
from support.wire import heard

from hyperspace import ui_client
from hyperspace.hands import core
from hyperspace.hands import panel as hp
from hyperspace.routing import Binding

BRIGHT = "shape.1.bright"


def _frames(rig, n=2):
    for _ in range(n):
        page_frame(rig.panel, "hands")


def test_mirror_copies_the_feel_onto_the_twin_as_the_setup_would(tmp_path):
    with build_rig(tmp_path) as rig:
        settings = rig.panel.hand_settings
        src = settings.axes[0]
        for k, v in (("deadzone", 0.2), ("curve", -0.4), ("attack", 0.3), ("rest", "return"),
                     ("rest_value", 0.7), ("return_s", 1.5), ("bounce", 0.25), ("invert", True)):
            setattr(src, k, v)
        want = copy.deepcopy(settings)
        core.mirror(want, src.name)
        client = ui_client.of(rig.panel)
        _frames(rig)
        a = heard(client, client.hands)["axes"][0]
        hp._mirror(client, a)
        _frames(rig)
        assert settings.axes == want.axes


def test_a_hand_rows_gate_is_the_tables_gate_and_solo_the_trackers_verb(tmp_path):
    with build_rig(tmp_path) as rig:
        lay = rig.panel.hands.layout
        ro = rig.router
        ro.names["hand"], ro.labels["hand"], ro.gates["hand"] = lay.index, lay.names, lay.gates
        rig.router.table.set_routes([Binding("hand:right.y", BRIGHT, "position", 1.0)])
        client = ui_client.of(rig.panel)
        rows = [r for r in heard(client, lambda: client.rows(BRIGHT))["routes"] if r["scheme"] == "hand"]
        hp._gate(client, BRIGHT, rows, "hand:right.pinch.index")
        _frames(rig)
        assert rig.router.table.routes_to(BRIGHT)[0].when == "hand:right.pinch.index"
        h = heard(client, client.hands)
        hp._tell(client, h, "solo", axis=2)
        _frames(rig)
        assert rig.panel.hands.solo == 2


def test_a_panel_with_no_client_of_its_hosts_reads_the_hands_and_a_ghosts_error(tmp_path):
    with build_rig(tmp_path) as rig:
        local_client(rig.panel)                     # a tool's panel: a client over its handles
        rig.panel.renderer = NS(made_ghosts=lambda: {"hands.1": NS(error="ghost: no GL")})
        client = ui_client.of(rig.panel)
        h = heard(client, client.hands)
        assert h["role"] == "hands" and h["tracker"]["status"] == "tracking"
        assert heard(client, lambda: client.render_error("ghost:hands.1")) == "ghost: no GL"
        client.hands()                              # asked this frame, as the page asks it each frame
        rig.panel.hands = None
        landed(rig.panel)       # the tracker's going is read the frame after, as any read is
        assert client.hands()["tracker"] is None and client.hands()["axes"]
