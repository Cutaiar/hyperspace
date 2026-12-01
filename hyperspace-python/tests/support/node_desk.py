"""The node-desk rig the node-mode tests share with other test files."""

import pytest

from hyperspace import devices, node_desk, nodemode, undo
from support.meta_controller import DESK, _pointed
from support.undo import boot

K1, K2, K3 = 0x30, 0x31, 0x32


@pytest.fixture()
def rig(tmp_path):
    p = _pointed(boot(tmp_path / "home"))
    ctx = devices.Context(reg=p.one.reg, table=p.one.table)
    p.midi = p.r.midi
    p.desk = devices.MidiDevice(DESK, {"profile": "apc40"}, ctx, io=p.midi)
    p.devs = devices.DeviceRegistry(devices=[p.desk], ctx=ctx)
    p.one.table.midi_roles = (DESK,)
    p.devs.point(p.meta.pointer, p.meta.panel_pointer)
    node_desk.install(p.meta, p.devs)
    p.nd1, p.nd2 = p.one.table.node_desk, p.two.table.node_desk

    def push(*msgs):
        p.r.inp.queue.extend(msgs)
        p.midi.poll()

    p.push = push
    p.push()
    yield p
    undo.install(None)


def pick_node(deck, want: int = 4) -> tuple[str, list[str]]:
    """A node of `deck`'s patch with at least `want` params to fill, on no row of the desk's."""
    patch = deck.loaded_patch
    for n in sorted(patch._pointable()):
        params = nodemode.fillable(deck.reg, patch.node_params(n))
        if len(params) >= want and not any(b.target in params for b in deck.table.bindings):
            return n, params
    raise AssertionError("no node with params in the patch")
