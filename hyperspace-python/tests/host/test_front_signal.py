"""The app comes to the front when it is sent `FRONT_SIGNAL`: the handler
only notes the request, and the frame loop takes it once."""

import os
import signal
import time

import pytest

from hyperspace import controlwindow

needs_signal = pytest.mark.skipif(controlwindow.FRONT_SIGNAL is None, reason="no SIGURG on this platform")


@needs_signal
def test_a_front_signal_is_noted_and_taken_once():
    front = controlwindow.Front().install()
    try:
        assert front.take() is False
        os.kill(os.getpid(), controlwindow.FRONT_SIGNAL)
        until = time.monotonic() + 2.0
        while not front.asked and time.monotonic() < until:
            time.sleep(0.01)
        assert front.take() is True
        assert front.take() is False
    finally:
        front.restore()


@needs_signal
def test_restore_puts_back_the_handler_that_was_there():
    before = signal.getsignal(controlwindow.FRONT_SIGNAL)
    front = controlwindow.Front().install()
    assert signal.getsignal(controlwindow.FRONT_SIGNAL) == front._heard
    front.restore()
    assert signal.getsignal(controlwindow.FRONT_SIGNAL) == before

