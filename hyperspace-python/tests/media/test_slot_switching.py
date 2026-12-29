"""Moving a slot switches the channel, off the frame thread."""

from __future__ import annotations

import threading
import time

import pytest
from support.loadable import boot, have_channels
from support.media_channels import EIGHT, FakeOpener, Here
from support.undo import boot as undo_boot
from support.undo import frames, settle

from hyperspace.media.channels import MediaState
from hyperspace.media.source import READY
from hyperspace.params import Kind


def state(*files, **kw):
    op = FakeOpener(**kw)
    return MediaState(Here(*files), opener=op, letters=EIGHT), op


@pytest.fixture()
def rig(tmp_path):
    return boot(tmp_path)


def test_moving_the_slot_opens_the_new_entry_and_hands_the_old_to_the_closer():
    m, op = state("shared:x.png", "shared:y.png")
    m.assign("a", 0, "shared:x.png")
    m.assign("a", 1, "shared:y.png")
    m.poll(1 / 60, 0.0)
    x = m.channels["a"].source
    assert x.sid == "shared:x.png" and (op.opens, op.closes) == (1, 0)
    assert m.frame("a") is x.frame and m.status("a") == READY
    m.channels["a"].slot = 1.0
    m.poll(1 / 60, 0.1)
    y = m.channels["a"].source
    assert m.drain(2.0)                    # x is closed on the closer, not here
    assert y.sid == "shared:y.png" and (op.opens, op.closes) == (2, 1)
    m.poll(1 / 60, 0.2)                     # unchanged: nothing reopened
    assert m.channels["a"].source is y and op.opens == 2
    m.channels["a"].slot = 0.6              # rounds to 1: still y
    m.poll(1 / 60, 0.3)
    assert m.channels["a"].source is y


@pytest.mark.slow
def test_a_slow_close_never_holds_the_frame_thread():
    close_s = 1.0
    m, op = state("shared:x.mp4", "shared:y.mp4", close_s=close_s)
    m.assign("a", 0, "shared:x.mp4")
    m.assign("a", 1, "shared:y.mp4")
    m.poll(1 / 60, 0.0)
    m.channels["a"].slot = 1.0
    t = time.perf_counter()
    m.poll(1 / 60, 0.1)
    assert time.perf_counter() - t < close_s / 4    # a poll that waited would take the whole close
    assert m.channels["a"].source.sid == "shared:y.mp4" and op.closes == 0
    closer = m.closer._thread
    assert closer is not None and closer.name == "media-closer" and closer.is_alive()
    assert m.drain(3.0) and op.closes == 1


def test_rapid_switching_leaks_no_source_and_no_thread():
    m, op = state("shared:x.png", "shared:y.png", thread=True)
    m.assign("a", 0, "shared:x.png")
    m.assign("a", 1, "shared:y.png")
    for k in range(500):
        m.channels["a"].slot = float(k % 2)
        m.poll(1 / 60, k / 60)
    assert m.drain(5.0)
    assert op.opens - op.closes == 1 and m.closer.done == 499
    alive = [t for t in threading.enumerate() if t.name.startswith("media-fake-")]
    assert len(alive) == 1                  # the one on the channel; every other joined
    assert m.close()
    assert op.opens == op.closes
    assert not [t for t in threading.enumerate() if t.name.startswith("media-fake-")]


def test_the_channel_params_drive_the_channels(rig):
    have_channels(rig, EIGHT)
    reg = rig.reg
    m = reg.media
    for c in EIGHT:
        slot = reg[f"channel.{c}.slot"]
        assert slot.kind is Kind.CONTINUOUS and slot.integer and (slot.lo, slot.hi) == (0, 15)
        assert reg[f"channel.{c}.fit"].choices == ["cover", "contain", "stretch"]
        assert (reg[f"channel.{c}.rate"].lo, reg[f"channel.{c}.rate"].hi) == (-4.0, 4.0)
        assert (reg[f"channel.{c}.pos"].lo, reg[f"channel.{c}.pos"].hi) == (0.0, 1.0)
        assert (reg[f"channel.{c}.jog"].lo, reg[f"channel.{c}.jog"].hi) == (-1.0, 1.0)
        assert reg[f"channel.{c}.loop"].choices == ["loop", "pingpong", "once"]
        assert all(reg[f"channel.{c}.{k}"].modulatable
                   for k in ("slot", "fit", "rate", "pos", "jog", "loop", "audio", "gain"))
        # each param writes its channel on the registry's own MediaState
        reg[f"channel.{c}.slot"].set(4)
        reg[f"channel.{c}.fit"].set(2)
        reg[f"channel.{c}.rate"].set(-2.0)
        reg[f"channel.{c}.pos"].set(0.25)
        reg[f"channel.{c}.jog"].set(0.5)
        reg[f"channel.{c}.loop"].set(1)
        reg[f"channel.{c}.audio"].set(True)
        reg[f"channel.{c}.gain"].set(0.5)
        ch = m.channels[c]
        assert (ch.slot, ch.fit, ch.rate, ch.pos, ch.jog) == (4, 2, -2.0, 0.25, 0.5)
        assert ch.loop == 1 and ch.play_audio is True and ch.gain == 0.5
    assert rig.loaded_patch.media is m


def test_undoing_a_slot_change_brings_the_old_source_back(tmp_path):
    r = undo_boot(tmp_path / "home")
    have_channels(r, "a")
    m = r.reg.media
    op = FakeOpener()
    m.resolver, m.opener = Here("shared:x.png", "shared:y.png"), op
    m.assign("a", 0, "shared:x.png")
    m.assign("a", 1, "shared:y.png")
    m.poll(1 / 60, 0.0)
    assert m.channels["a"].source.sid == "shared:x.png"
    settle(r)
    r.reg["channel.a.slot"].set(1)
    settle(r)
    m.poll(1 / 60, 1.0)
    assert m.channels["a"].source.sid == "shared:y.png"
    assert r.undo.undo()
    frames(r)
    m.poll(1 / 60, 2.0)
    assert r.reg["channel.a.slot"].value == 0
    assert m.channels["a"].source.sid == "shared:x.png"
