"""Rekordbox as a source: its own process, which reads Rekordbox's window
(`rekordboxfollow.Follower`) and says the tempo, the beat and the link's
words to the engine on the control API's ingest socket.

The engine starts it while a clock is linked (`sourcewatch.Source`) and holds
its stdin: it goes at end of file.

    python -m hyperspace.rekordboxsource --dir <the engine's control folder>
"""

from __future__ import annotations

import argparse
import sys
import threading
import time

from .rekordboxfollow import Follower
from .sourcewatch import REKORDBOX_NAME
from .surface.wire.client import Engine

SAY_S = 1.0 / 30            # between readings; the engine runs the beat on in between


def run(engine, follower, stop: threading.Event) -> None:
    """Say what `follower` reads until `stop`."""
    while not stop.is_set():
        got = follower.poll(time.perf_counter())
        bpm, beat = got if got is not None else (None, None)
        engine.tempo({"bpm": bpm, "beat": beat, "at": time.monotonic(), "words": follower.words()})
        engine.poll()
        stop.wait(SAY_S)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Say Rekordbox's tempo and beat to the engine.")
    ap.add_argument("--dir", required=True, help="the engine's control folder")
    args = ap.parse_args(argv)
    stop = threading.Event()

    def until_eof() -> None:
        sys.stdin.buffer.read()
        stop.set()

    threading.Thread(target=until_eof, name="engine-pipe", daemon=True).start()
    engine = Engine.connect(args.dir, name=REKORDBOX_NAME, read=False)
    follower = None
    try:
        follower = Follower()
        run(engine, follower, stop)
    finally:
        if follower is not None:
            follower.close()
        engine.close()


if __name__ == "__main__":
    main()
