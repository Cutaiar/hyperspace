"""A stand-in for the panel process (`hyperspace.panelmain`), as the engine's
supervisor starts it: ``python standin_panel.py --dir <control folder> --supervised``.

It says hello over the wire in the ``panel`` role with the owner's token
(``owner.json`` in ``--dir``), begins a gesture it never ends, then sends a
batch every `EVERY_S` (a ``set`` of `PARAM`, alternately two values) until it
is killed. With ``--supervised`` it goes at end of file on its stdin, as a
supervised panel does. ``--exit N`` exits N at once (a panel that will not
start), ``--close-after S`` exits 0 after S seconds (a panel closed by the
person at it). The wire client is loaded from its file, as the command line
loads it, so the stand-in starts in a fraction of a second."""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import sys
import threading
import time
from pathlib import Path

WIRE = Path(__file__).resolve().parents[2] / "hyperspace" / "surface" / "wire" / "client.py"
PARAM = "shape.1.speed"
EVERY_S = 0.01
GESTURE = "drag"


def _wire():
    spec = importlib.util.spec_from_file_location("standin_wire_client", WIRE)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod            # (its dataclasses look their module up)
    spec.loader.exec_module(mod)
    return mod


def _bye_on_eof() -> None:
    """Stdin read to its end on a thread of its own; then the process goes."""
    def watch() -> None:
        while sys.stdin.buffer.read(1024):
            pass
        os._exit(0)

    threading.Thread(target=watch, name="bye", daemon=True).start()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dir", required=True)
    p.add_argument("--supervised", action="store_true")
    p.add_argument("--exit", type=int, default=None)
    p.add_argument("--close-after", type=float, default=None)
    args = p.parse_args(argv)
    if args.exit is not None:
        return args.exit
    if args.supervised:
        _bye_on_eof()
    w = _wire()
    found = json.loads((Path(args.dir) / "owner.json").read_text())
    eng = w.Engine(found, name="panel", role="panel", read=False, timeout=10.0)
    batch = {"client": eng.id, "label": "drag", "commands": [w.command("set", PARAM, norm=0.5)],
             "gesture": GESTURE, "phase": "begin"}
    eng.ask({"op": "batch", "batch": batch})
    end = None if args.close_after is None else time.monotonic() + args.close_after
    k = 0
    while end is None or time.monotonic() < end:
        k += 1
        eng.batch([w.command("set", PARAM, norm=0.25 + 0.5 * (k % 2))], label="nudge", epoch=None)
        time.sleep(EVERY_S)
    eng.close()
    return 0


if __name__ == "__main__":
    code = main()
    sys.stdout.flush()
    os._exit(code)          # the stdin thread may be reading: no shutdown waits on it
