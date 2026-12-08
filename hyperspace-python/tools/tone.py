"""Play sine tones into chosen output channels of a device, for testing analyzers with
real audio through a loopback (BlackHole 16ch plays output channel k back on input k).

    uv run python tools/tone.py --device "BlackHole 16ch" --ch 13=220 --ch 15=3000 --secs 2

Channels 1–12 are refused unless `--any-channel` is given: the live rig listens there,
and a loopback driver sums every client's output into each channel.

`play` is the same from Python. A process that captures from the device can't also play
into it (CoreAudio refuses the second stream: AUHAL -10863), so a test that listens runs
this script in a process of its own.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np
import sounddevice as sd

SAFE_FROM = 13          # the first channel played without --any-channel
LEVEL = 0.25            # each tone's peak
RAMP_S = 0.01           # a fade in and out, so the edges don't click


def parse_ch(text: str) -> tuple[int, float]:
    """``"13=220"`` → (13, 220.0): a channel from 1 and a frequency in Hz."""
    ch, eq, hz = text.partition("=")
    if not eq:
        raise argparse.ArgumentTypeError(f"{text!r}: a channel and a frequency, as 13=220")
    try:
        c, f = int(ch), float(hz)
    except ValueError as e:
        raise argparse.ArgumentTypeError(f"{text!r}: {e}") from e
    if c < 1 or not f > 0:
        raise argparse.ArgumentTypeError(f"{text!r}: a channel from 1 and a frequency over 0")
    return c, f


def refusal(tones: list[tuple[int, float]], any_channel: bool) -> str | None:
    """Why `tones` won't be played, or None."""
    if not tones:
        return "no tone: give at least one --ch"
    low = sorted({c for c, _ in tones if c < SAFE_FROM})
    if low and not any_channel:
        return (f"channel {', '.join(map(str, low))} is below {SAFE_FROM}: the live rig listens on "
                f"1–{SAFE_FROM - 1}; give --any-channel to play there anyway")
    return None


def find_output(name: str) -> dict:
    """The first output device whose name holds `name` (case folded), with its index."""
    key = name.lower()
    for i, d in enumerate(sd.query_devices()):
        if d["max_output_channels"] > 0 and key in d["name"].lower():
            return {**d, "index": i}
    raise LookupError(f"no output device named like {name!r}")


def signal(tones: list[tuple[int, float]], secs: float, rate: float, channels: int,
           level: float = LEVEL) -> np.ndarray:
    """`secs` of the tones at `rate`, `channels` wide (float32): each tone on its channel,
    the others silent."""
    n = max(1, int(secs * rate))
    t = np.arange(n) / rate
    ramp = np.minimum(1.0, np.minimum(t, t[::-1]) / RAMP_S)
    out = np.zeros((n, channels), dtype=np.float32)
    for ch, hz in tones:
        out[:, ch - 1] += (level * ramp * np.sin(2 * np.pi * hz * t)).astype(np.float32)
    return out


def play(device: str, tones: list[tuple[int, float]], secs: float, *, level: float = LEVEL,
         any_channel: bool = False, blocking: bool = True) -> None:
    """Play `tones` ([(channel, Hz)]) on the output device named like `device` for `secs`,
    at the device's own rate. A ValueError for a refusal, a LookupError for no device."""
    why = refusal(tones, any_channel)
    if why is not None:
        raise ValueError(why)
    info = find_output(device)
    top = max(c for c, _ in tones)
    if top > info["max_output_channels"]:
        raise ValueError(f"{info['name']} has {info['max_output_channels']} output channels, "
                         f"not {top}")
    rate = float(info["default_samplerate"])
    sd.play(signal(tones, secs, rate, top, level), samplerate=rate, device=info["index"],
            blocking=blocking)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--device", required=True, help="the output device, or part of its name")
    ap.add_argument("--ch", type=parse_ch, action="append", default=[], metavar="N=HZ",
                    help="a tone of HZ on channel N (from 1); give it again for more")
    ap.add_argument("--secs", type=float, default=2.0, help="how long (default 2)")
    ap.add_argument("--level", type=float, default=LEVEL, help=f"each tone's peak (default {LEVEL})")
    ap.add_argument("--any-channel", action="store_true",
                    help=f"allow channels below {SAFE_FROM}")
    args = ap.parse_args(argv)
    try:
        play(args.device, args.ch, args.secs, level=args.level, any_channel=args.any_channel)
    except (ValueError, LookupError) as e:
        print(f"tone: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
