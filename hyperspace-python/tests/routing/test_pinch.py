"""The trackpad pinch: summed, handed over once, never late."""

import sys

import pytest

from hyperspace import pinch


@pytest.fixture()
def clock(monkeypatch):
    """A clock the test moves, and the module's state at rest."""
    now = [100.0]
    monkeypatch.setattr(pinch.time, "monotonic", lambda: now[0])
    monkeypatch.setattr(pinch, "_sum", 0.0)
    monkeypatch.setattr(pinch, "_at", 0.0)
    monkeypatch.setattr(pinch, "_monitor", None)
    monkeypatch.setattr(pinch, "_natural", False)
    return now


def test_a_pinch_is_handed_over_once_and_a_stale_one_is_dropped(clock, monkeypatch):
    pinch._add(0.05)
    clock[0] += pinch.STALE_S / 4
    pinch._add(0.10)
    assert pinch.take() == pytest.approx(0.15)
    assert pinch.take() == 0.0                       # once per take

    pinch._add(0.2)
    clock[0] += pinch.STALE_S * 2                    # nothing took it
    assert pinch.take() == 0.0
    pinch._add(0.3)                                  # and a new one does not inherit it
    assert pinch.take() == pytest.approx(0.3)

    pinch._add(0.4)
    clock[0] += pinch.STALE_S * 2
    pinch._add(-0.1)                                 # the stale sum is dropped as the next lands
    assert pinch.take() == pytest.approx(-0.1)

    # off macOS, or without AppKit, nothing is listening
    monkeypatch.setattr(sys, "platform", "linux")
    assert pinch.install() is False
    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setitem(sys.modules, "AppKit", None)     # the import fails
    assert pinch.install() is False
    assert pinch.take() == 0.0


def test_the_last_scroll_says_whether_natural_scrolling_is_on(clock):
    assert pinch.natural() is False                  # nothing has said: the plain way
    pinch._scrolled(True)
    assert pinch.natural() is True
    pinch._scrolled(False)
    assert pinch.natural() is False
