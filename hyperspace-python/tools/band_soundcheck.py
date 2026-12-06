#!/usr/bin/env python3
"""Listen to the interface the band rig names and print what each analyzer would hear:
the level of its taps, in dBFS, once a second. Run it before loading the look to see
every mic or FL insert land on the right analyzer.

  uv run python tools/band_soundcheck.py --rehearse            # BlackHole 16ch, FL Studio playing
  uv run python tools/band_soundcheck.py                       # the Scarlett
  uv run python tools/band_soundcheck.py --device AudioBox --move vox=1,gtr=2 --seconds 20

An analyzer reads `-inf` while its input is silent and `--` when the interface has no
such channel. Stop with Ctrl-C.
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from hyperspace import bandrig
from tools.band_rig import moves


def level(block: np.ndarray, taps: list[list[float]]) -> tuple[float, float] | None:
    """The rms and peak, in dBFS, of `taps` of `block` (frames × channels) summed to mono;
    None when a tap names a channel the block lacks."""
    if any(int(c) > block.shape[1] for c, _ in taps):
        return None
    mono = sum(g * block[:, int(c) - 1] for c, g in taps)
    rms, peak = float(np.sqrt(np.mean(mono**2))), float(np.max(np.abs(mono)))
    return tuple(20 * math.log10(v) if v > 0 else -math.inf for v in (rms, peak))


def bar(db: float, width: int = 24) -> str:
    """A meter from -60 to 0 dBFS."""
    n = round(width * min(max((db + 60) / 60, 0.0), 1.0)) if math.isfinite(db) else 0
    return "#" * n + "." * (width - n)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--device", default=None, help="a part of the interface's name")
    ap.add_argument("--rehearse", action="store_true", help="BlackHole 16ch, FL Studio's inserts")
    ap.add_argument("--move", default="", help="analyzers onto other inputs: id=input,…")
    ap.add_argument("--seconds", type=float, default=0.0, help="stop after this long (0: Ctrl-C)")
    args = ap.parse_args(argv)
    import sounddevice as sd
    devs = bandrig.devices_of(bandrig.MICS, args.device, moves(args.move), args.rehearse)
    faces = {d["role"]: d["device"] for d in devs if d["kind"] == "audio-in"}
    sources = sorted({d["source"] for d in devs if d["kind"] == "analyzer"})
    if len(sources) > 1:
        raise SystemExit("the soundcheck listens to one interface: use --rehearse, or "
                         "--move onto the Scarlett's inputs and run it for the band alone")
    name = faces[sources[0]]
    found = [d for d in sd.query_devices()
             if name.lower() in d["name"].lower() and d["max_input_channels"] > 0]
    if not found:
        raise SystemExit(f"no input device holds {name!r}: tools/band_rig.py --list-devices")
    info = found[0]
    channels = int(info["max_input_channels"])
    blocks: list[np.ndarray] = []
    with sd.InputStream(device=info["name"], channels=channels,
                        samplerate=info["default_samplerate"],
                        callback=lambda data, *_: blocks.append(data.copy())):
        end = time.time() + args.seconds if args.seconds else math.inf
        print(f"{info['name']}: {channels} inputs")
        while time.time() < end:
            time.sleep(1.0)
            got, blocks[:] = blocks[:], []
            if not got:
                print("no audio arrived")
                continue
            block = np.concatenate(got)
            for d in devs:
                if d["kind"] != "analyzer":
                    continue
                lv = level(block, d["taps"])
                taps = "+".join(str(int(c)) for c, _ in d["taps"])
                shown = "  --" if lv is None else f"{lv[0]:6.1f} rms {lv[1]:6.1f} pk  {bar(lv[0])}"
                print(f"{d['role']:9} in {taps:6} {shown}")
            print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
