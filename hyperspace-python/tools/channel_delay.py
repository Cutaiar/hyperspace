"""How long a knob takes to reach the engine from another computer, alone and beside two pictures
at 30 Hz (369 Mbit/s as they are): the channel's real source and intake (`native/hs_channel/examples/delay.rs`)
in two network namespaces of this machine, joined by a link `tc` slows down.

    sudo python3 tools/channel_delay.py                    # Linux, about a minute
    python3 tools/channel_delay.py --loopback              # anywhere: no link, no slowing

Each line is one run: the link; the pictures (none; `whole`, each sent at once beside the channel;
or by the channel, of a `room`, which packs, or of `noise`, which does not); the knob's delay in ms
(from the source setting it to the intake having it); how far off the channel's clock put the moment it
was set; and how many of each picture came a second. `--rtt` adds a round trip.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

CRATE = Path(__file__).resolve().parents[1] / "native" / "hs_channel"
A, B = "hs-delay-a", "hs-delay-b"
HOST = "10.77.0.1"


def sh(*args: str) -> None:
    subprocess.run(args, check=True)


def down() -> None:
    for ns in (A, B):
        subprocess.run(["ip", "netns", "del", ns], check=False, capture_output=True)


def up(mbit: int, rtt_ms: float) -> None:
    """The two namespaces and a link of `mbit` each way between them."""
    down()
    sh("ip", "netns", "add", A)
    sh("ip", "netns", "add", B)
    sh("ip", "link", "add", "hs0", "netns", A, "type", "veth", "peer", "name", "hs0", "netns", B)
    for ns, ip in ((A, HOST), (B, "10.77.0.2")):
        on = ("ip", "netns", "exec", ns)
        sh(*on, "ip", "addr", "add", f"{ip}/24", "dev", "hs0")
        sh(*on, "ip", "link", "set", "hs0", "up")
        sh(*on, "ip", "link", "set", "lo", "up")
        # (segments as a wire has them, so that the rate is shared in packets)
        subprocess.run([*on, "ethtool", "-K", "hs0", "tso", "off", "gso", "off", "gro", "off"],
                       check=False, capture_output=True)
        sh(*on, "tc", "qdisc", "add", "dev", "hs0", "root", "handle", "1:", "tbf", "rate", f"{mbit}mbit",
           "burst", "32kb", "latency", "50ms")
        if rtt_ms:
            sh(*on, "tc", "qdisc", "add", "dev", "hs0", "parent", "1:1", "netem", "delay", f"{rtt_ms / 2}ms",
               "limit", "10000")


def run(binary: Path, how: str, seconds: float, inside: bool, keys: list[list[str]]) -> dict:
    def on(ns: str) -> list[str]:
        return ["ip", "netns", "exec", ns] if inside else []

    engine = subprocess.Popen([*on(A), str(binary), "engine", str(seconds), keys[0][1], keys[1][0]], stdout=subprocess.PIPE, text=True)
    time.sleep(0.2)
    source = subprocess.Popen([*on(B), str(binary), "source", HOST if inside else "127.0.0.1", str(seconds), how,
                               keys[0][0], *keys[1]])
    try:
        out, _ = engine.communicate(timeout=seconds + 20)
    finally:
        source.kill()
        engine.kill()
        source.wait()
    return json.loads(out)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--mbit", type=int, nargs="+", default=[1000, 400])
    ap.add_argument("--rtt", type=float, default=0.0, help="a round trip to add, ms")
    ap.add_argument("--seconds", type=float, default=4.0)
    ap.add_argument("--runs", type=int, default=2)
    ap.add_argument("--loopback", action="store_true")
    a = ap.parse_args()
    if not a.loopback and sys.platform != "linux":
        ap.error("the slowed link needs Linux: --loopback here")
    subprocess.run(["cargo", "build", "--release", "--locked", "--example", "delay", "--manifest-path",
                    str(CRATE / "Cargo.toml")], check=True, capture_output=True)
    binary = CRATE / "target" / "release" / "examples" / "delay"
    keys = [k.split() for k in subprocess.run([str(binary), "keys"], check=True, capture_output=True,
                                              text=True).stdout.splitlines()]
    print(f"{'link':<12}{'pictures':<10}{'p50':>7}{'p99':>8}{'max':>8}{'clock':>8}{'fps':>8}{'n':>7}")
    try:
        for mbit in [0] if a.loopback else a.mbit:
            if mbit:
                up(mbit, a.rtt)
            for how in ("none", "whole", "room", "noise"):
                for _ in range(a.runs):
                    r = run(binary, how, a.seconds, bool(mbit), keys)
                    link = f"{mbit} Mbit" if mbit else "loopback"
                    print(f"{link:<12}{how:<10}{r['p50']:>7.2f}{r['p99']:>8.2f}{r['max']:>8.2f}"
                          f"{r['clock_p99']:>8.2f}{r['fps']:>8.1f}{r['n']:>7}", flush=True)
    finally:
        if not a.loopback:
            down()
    return 0


if __name__ == "__main__":
    sys.exit(main())
