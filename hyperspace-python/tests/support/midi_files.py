"""A MIDI backend for `mido` whose ports are folders, for a program in another process: named by
``MIDO_BACKEND=support.midi_files``, it finds a port for each folder of ``FAKE_MIDI``. Each
message a test appends to a folder's ``in``, a line of hex, is received once by whoever has the port
open; each sent is appended to its ``out``."""

from __future__ import annotations

import os
from pathlib import Path

import mido


def _ports() -> list[Path]:
    return sorted(p for p in Path(os.environ["FAKE_MIDI"]).iterdir() if p.is_dir())


def get_devices(**_: object) -> list[dict]:
    return [{"name": p.name, "is_input": True, "is_output": True} for p in _ports()]


class _Port:
    def __init__(self, name: str, **_: object):
        self.at = Path(os.environ["FAKE_MIDI"]) / name
        self.name, self.read = name, (self.at / "in").stat().st_size

    def close(self) -> None:
        pass


class Input(_Port):
    def iter_pending(self) -> list[mido.Message]:
        with (self.at / "in").open() as f:
            f.seek(self.read)
            new = f.read()
        new = new[:new.rfind("\n") + 1]
        self.read += len(new)
        return [mido.Message.from_hex(line) for line in new.splitlines()]


class Output(_Port):
    def send(self, m: mido.Message) -> None:
        with (self.at / "out").open("a") as f:
            f.write(m.hex() + "\n")
