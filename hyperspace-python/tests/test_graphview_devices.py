"""Plan 28 N5 — controllers as nodes; the APC40 as two nodes (decision 12).

Presentation only: the rows, their layers and their homes are what the
table holds (D1, D4–D6, D12); nothing in apc40.py or midi.py is touched.
The desk is a real `devices.MidiDevice` over a stand-in adapter that
carries the APC40 profile (its `LAYOUT` is the device's ports), on the
shell rig's factory table (tests/test_ui_shell.py), so the invariant, the
global and the patch layer are the factory's. (Plan 24 C3's desk templates are
retired, plan 44 D3.) Every loadable patch is made here in the rig's scratch library."""


import pytest
from test_ui_shell import rig as shell_rig  # noqa: F401 — the headless panel fixture

from hyperspace import apc40, devices, graphview

SHIFT = "note:0:98"


@pytest.fixture()
def rig(shell_rig):  # noqa: F811
    return shell_rig


class DeskIO:
    """What `MidiDevice` reads of a `midi.MidiIO`: the profile, on, no error."""

    def __init__(self):
        self.profile = apc40
        self.on, self.error, self.last, self.name, self.bindings = True, "", "", "APC40", ()


class FakeDevice(devices.Base):
    def __init__(self, role, kind, schemes, ports, *, connected=True):
        super().__init__(role, io=object() if connected else None)
        self.kind = kind
        self.schemes = self.feeds = schemes
        self._ports = ports

    @property
    def sources(self):
        return self._ports if self.io is not None else ()


def rig_devices(rig, *more, desk=True):
    """A device registry over the meta controller's table: the APC40 (first MIDI role,
    so it has the two layers) and any `more`."""
    ctx = devices.Context(table=rig.router.table)
    listed = ([devices.MidiDevice("apc40", {"profile": "apc40"}, ctx, io=DeskIO())]
              if desk else []) + list(more)
    return devices.DeviceRegistry(ctx=ctx, devices=listed)


def build(rig, devs):
    return graphview.build(rig.router.table, rig.reg, rig.router, devs, None, None)


def node_of(view, pin):
    hit = view.owner(pin)
    return None if hit is None else hit[0]


# ---------------------------------------------------------------- the two nodes


# ---------------------------------------------------------------- desk templates
# (plan 44 D3: retired — no library held one; a loadable patch names none)


# ---------------------------------------------------------------- roles, not serials


# ---------------------------------------------------------------- the hands

def test_the_hands_node_groups_axes_pinches_grab_and_dance(rig):
    """The hands device's node folds its ports as the design names them:
    axes, pinches, grab, dance (and presence) — `hands/device.py`'s groups,
    its ``switches`` told apart into the pinches and the grabs."""
    from hyperspace.hands.device import HandsDevice
    hands = HandsDevice("leap", io=rig.panel.hands)
    view = build(rig, rig_devices(rig, hands, desk=False))
    n = view.node("device:leap")
    groups = [p.group for p in n.ports]
    assert {"axes", "pinches", "grab", "dance"} <= set(groups)
    assert "switches" not in groups
    for p in n.ports:
        if ".pinch." in p.addr:
            assert p.group == "pinches", p.addr
        if p.addr.endswith(".grab"):
            assert p.group == "grab", p.addr
    # the order is the device's: the axes first
    assert groups[0] == "axes"
