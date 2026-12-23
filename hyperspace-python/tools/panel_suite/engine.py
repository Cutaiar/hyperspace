"""The suite's engine: the app as ``hyperspace`` runs it, cut off from what
belongs to the machine and to another engine on it.

    python tools/panel_suite/engine.py [--hidden-panel] --engine ...

It reaches no MIDI port, HID device, joystick or USB device (another engine or
app may hold them), opens no sound stream (nothing is played, no microphone
read), publishes its pictures under names of its own (two engines
on one Mac would otherwise read each other's), and with ``--hidden-panel``
starts its supervised panel through `hidden_panel.py`."""

from __future__ import annotations

import sys
from pathlib import Path

import glfw
import mido
import sounddevice

HERE = Path(__file__).resolve().parent
PREFIX = "hyperspace-suite"


def _closed(name: str | None = None, *a: object, **k: object) -> None:
    raise OSError(f"the suite's engine opens no MIDI port ({name})")


class _Silent:
    """A sound stream that opens nothing: its callback is never called."""

    latency = 0.0

    def __init__(self, *a: object, **k: object) -> None:
        self.samplerate = k.get("samplerate") or 48000.0
        self.channels = k.get("channels") or 1
        self.active = False

    def start(self) -> None:
        self.active = True

    def stop(self) -> None:
        self.active = False

    abort = close = stop


def isolate() -> None:
    sounddevice.InputStream = _Silent
    sounddevice.OutputStream = _Silent
    sounddevice.Stream = _Silent
    mido.get_input_names = list
    mido.get_output_names = list
    mido.open_input = _closed
    mido.open_output = _closed
    from hyperspace import detected, midiports
    from hyperspace.media import shared
    from hyperspace.pads import hid

    midiports._create_client = lambda: 0
    hid.available = lambda: False
    detected.usb_scan = list
    glfw.joystick_present = lambda j: False
    shared.PREFIX = PREFIX
    init = shared.Shared.__init__           # its `prefix` default was bound when it was defined
    assert init.__defaults__ is not None
    init.__defaults__ = tuple(PREFIX if v == "hyperspace" else v for v in init.__defaults__)


def hidden_panel() -> None:
    from hyperspace import panelwatch

    real = panelwatch.command_for

    def command(folder: Path | str, **kw: bool) -> list[str]:
        cmd = real(folder, **kw)
        return [cmd[0], str(HERE / "hidden_panel.py"), *cmd[3:]]

    panelwatch.command_for = command


def main() -> None:
    args = sys.argv[1:]
    if "--hidden-panel" in args:
        args.remove("--hidden-panel")
        hidden_panel()
    isolate()
    sys.argv = ["hyperspace", *args]
    from hyperspace.cli import run
    run()


if __name__ == "__main__":
    main()
