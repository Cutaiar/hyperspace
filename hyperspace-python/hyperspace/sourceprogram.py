"""What every source's program is run by: its arguments, where its engine is, and its end, which
comes with what started it however that ends (`sourcewatch` holds its stdin open).

The engine is this computer's, found by its control folder (``--dir``), or the one this computer is
paired with (``--paired``, the machine home that says which: `computers`)."""

from __future__ import annotations

import argparse
import json
import sys
import threading
from collections.abc import Callable
from pathlib import Path
from typing import NamedTuple

from . import computers
from .channelnative import Keys, Source


class Engine(NamedTuple):
    """Where an engine is, and what lets a source in: a token, or its public key and `own` ones."""

    address: str
    token: str
    own: Keys | None = None

    def source(self, name: str) -> Source:
        return Source(self.address, name, self.token, self.own)


def here(folder: Path) -> Engine:
    """The engine serving from `folder`, and the token it lets this user's programs in by."""
    doc = json.loads((folder / "control.json").read_text())
    return Engine(doc["cmd"], doc["token"])


def afar(home: Path) -> Engine:
    """The engine on the computer that this one is paired with."""
    at = computers.engine(home)
    if at is None:
        raise SystemExit("this computer is paired with no engine: hyperspace sources pair")
    return Engine(f"tcp://{at.host}:{computers.PORT}", at.key, computers.own_keys(home))


def run(name: str, what: str, work: Callable[[Engine, threading.Event], None], argv: list[str] | None = None) -> int:
    """`work` for the engine until the event it is given is set."""
    p = argparse.ArgumentParser(prog=f"hyperspace.{name}", description=what)
    to = p.add_mutually_exclusive_group(required=True)
    to.add_argument("--dir", type=Path, help="the engine's control folder")
    to.add_argument("--paired", type=Path, metavar="HOME",
                    help="the engine on another computer that this machine home is paired with")
    p.add_argument("--supervised", action="store_true", help="go when stdin ends, as it does with the engine")
    args = p.parse_args(argv)
    engine = here(args.dir) if args.dir is not None else afar(args.paired)
    over = threading.Event()
    if args.supervised:
        def ended() -> None:
            sys.stdin.buffer.read()
            over.set()
        threading.Thread(target=ended, name="engine", daemon=True).start()
    try:
        work(engine, over)
    except KeyboardInterrupt:
        pass
    return 0
