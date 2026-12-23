"""A panel's read, asked 60 times a second from a process of its own, and how long each
answer took: the same message to either server.

``--folder`` finds a running engine's sockets and its owner's token
(`hyperspace/surface/wire/server.py`) and says hello as a panel; ``--addr`` is the spike's
Rust ROUTER, which knows no sessions."""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import zmq

HZ = 60.0
READ = ["tempo", [], {}]


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument("--addr", default="")
    p.add_argument("--folder", type=Path)
    p.add_argument("--seconds", type=float, default=5.0)
    p.add_argument("--out", type=Path, required=True)
    a = p.parse_args()
    s = zmq.Context().socket(zmq.DEALER)
    s.linger, s.rcvtimeo = 0, 2000
    if a.folder:
        own = json.loads((a.folder / "owner.json").read_text())
        s.connect(own["cmd"])
        s.send_json({"op": "hello", "ask": 0, "proto": own["proto"], "token": own["token"],
                     "role": "panel", "name": "timing"})
        while (got := s.recv_json()).get("op") != "welcome":
            if got.get("op") == "refused":
                raise SystemExit(str(got))
    else:
        s.connect(a.addr)
    took, lost, n = [], 0, 0
    end = time.monotonic() + a.seconds
    due = time.monotonic()
    while time.monotonic() < end:
        n += 1
        t = time.perf_counter()
        s.send_json({"op": "read", "ask": n, "reads": [READ]})
        try:
            while (got := s.recv_json()).get("ask") != n:
                pass
            if "v" not in (got.get("reads") or [{}])[0]:
                raise SystemExit(f"not an answer: {got}")
            took.append((time.perf_counter() - t) * 1000.0)
        except zmq.Again:
            lost += 1
        due = max(due + 1.0 / HZ, time.monotonic())
        time.sleep(max(0.0, due - time.monotonic()))
    a.out.write_text(json.dumps({"ms": took, "lost": lost}))


if __name__ == "__main__":
    main()
