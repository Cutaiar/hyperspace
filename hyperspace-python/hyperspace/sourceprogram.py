"""What every source's program is run by: its arguments, where its engine is, and its end, which
comes with the engine's however that ends (`sourcewatch` holds its stdin open)."""

from __future__ import annotations

import argparse
import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path


def engine(folder: Path) -> tuple[str, str]:
    """Where the engine serving from `folder` is, and the token it lets this user's programs in by."""
    doc = json.loads((folder / "control.json").read_text())
    return doc["cmd"], doc["token"]


def run(name: str, what: str, work: Callable[[Path, threading.Event], None], argv: list[str] | None = None) -> int:
    """`work` on the engine's control folder until the event it is given is set."""
    p = argparse.ArgumentParser(prog=f"hyperspace.{name}", description=what)
    p.add_argument("--dir", type=Path, required=True, help="the engine's control folder")
    p.add_argument("--supervised", action="store_true", help="go when stdin ends, as it does with the engine")
    args = p.parse_args(argv)
    over = threading.Event()
    if args.supervised:
        def ended() -> None:
            sys.stdin.buffer.read()
            over.set()
        threading.Thread(target=ended, name="engine", daemon=True).start()
    try:
        work(args.dir, over)
    except KeyboardInterrupt:
        pass
    return 0
