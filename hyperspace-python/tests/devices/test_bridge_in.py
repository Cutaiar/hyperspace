"""The DAW bridge's external lanes coming in."""

import pytest

from devices._2 import bridge, bridge_device, cc, pw, rig, table_rig
from hyperspace.bridge import FULL, Decoder, encode, quantize
from hyperspace.channelnative import DOWN
from hyperspace.routing import Binding, Bindings, Router
from hyperspace.sources import Said


def test_pitch_bend_and_a_cc_pair_land_on_the_same_ext_lane():
    d = Decoder(16, 2, 8)
    assert d.feed("pitch", 2 + 4, 0, 1000) == 4
    assert d.feed("cc", 2, 8 + 4, 3) == 4
    assert d.feed("cc", 2, 8 + 4 + 32, 3) == 4
    assert d.feed("pitch", 1, 0, 5) is None           # below the first channel
    assert d.values[4] * FULL == pytest.approx((3 << 7) | 3)

    d = Decoder(16, 0, 16)
    v = 0x2A5F
    d.feed("cc", 0, 16 + 32, v & 0x7F)             # LSB first
    d.feed("cc", 0, 16, v >> 7)
    assert d.values[0] * FULL == pytest.approx(v)
    d.feed("cc", 0, 17, 100)                       # a 7-bit sender: MSB only
    assert d.values[1] * FULL == pytest.approx(100 << 7)
    assert d.feed("cc", 3, 16, 1) is None            # wrong channel
    assert d.feed("cc", 0, 5, 1) is None                        # outside the block

    assert d.hear(Said("note:0:1", DOWN, (1.0,))) is None


@pytest.mark.parametrize("encoding", ["pitch", "cc14"])
@pytest.mark.parametrize("v", [0, 1, 127, 128, 8191, 8192, 16382, 16383])
def test_every_14_bit_value_round_trips_in_both_encodings(encoding, v):
    d = Decoder(16, 0, 16)
    for msg in encode(v, 3, encoding, 0, 16):
        d.feed(*(("pitch", msg.channel, 0, msg.pitch + 8192) if encoding == "pitch" else
                 ("cc", msg.channel, msg.control, msg.value)))
    assert d.values[3] * FULL == pytest.approx(v)
    assert d.live


def test_the_ext_vector_is_no_source_until_the_first_message_and_let_go_when_the_port_goes():
    r = rig()
    router = Router(r.reg, Bindings([Binding("ext:0", "shape.1.bright", "push", 0.2)]))
    p = r.reg["shape.1.bright"]
    p.set_norm(0.5)
    base = p.norm
    b, inp, _ = bridge(r.reg)
    b.step(None, router)                      # nothing in: not a source yet
    router.modulate()
    r.reg.apply()
    assert not p.modulated
    inp.queue.append(pw(0, FULL))
    b.step(None, router)
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base + 0.2, abs=1e-9)
    b.step(None, router)                      # held between messages
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base + 0.2, abs=1e-9)
    inp.queue.append(pw(0, quantize(0.5)))
    b.step(None, router)
    router.modulate()
    r.reg.apply()
    assert p.eff_norm == pytest.approx(base + 0.1, abs=1e-4)

    # the input vanishing lets the rows go
    r = rig()
    router = Router(r.reg, Bindings([Binding("ext:0", "shape.1.bright", "push", 0.2)]))
    b, inp, _ = bridge(r.reg)
    inp.queue.append(pw(0, FULL))
    b.step(None, router)
    assert router.feeds["ext"] is not None
    b.inbound.link.desk.ports.close()         # the port vanished
    b.step(None, router)
    assert router.feeds["ext"] is None


def test_the_bridge_publishes_ext_labels_with_rests_0(tmp_path):
    r = table_rig(tmp_path)
    d, _ = bridge_device(r, in_lanes=4)
    d.feed(r.router)
    assert r.router.labels["ext"] == ["ext 0", "ext 1", "ext 2", "ext 3"]
    assert r.router.rests["ext"] == [0.0] * 4
    assert [p.address for p in d.sinks][:3] == ["bridge:0", "bridge:1", "bridge:2"]
    assert d.sinks[3].label == "pitch ch4"


def test_a_cc_pair_comes_in_by_the_source_that_reads_the_port():
    r = rig()
    router = Router(r.reg, Bindings([]))
    b, inp, _ = bridge(r.reg, encoding="cc14")
    b.step(None, router)
    for lane, v in ((0, 0x2A5F), (1, 5)):
        inp.queue += [cc(16 + lane, v >> 7), cc(48 + lane, v & 0x7F)]
    b.step(None, router)
    assert [round(u * FULL) for u in router.feeds["ext"][:3]] == [0x2A5F, 5, 0]
    assert b.on
    b.close()
    assert not b.inbound.on
