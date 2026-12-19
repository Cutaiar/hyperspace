"""Check a group (a spawnable patch) without its devices present.

    uv run python tools/group_check.py patches/audio/scarlett-full-band.json [more.json …]

A group that passes spawns. What is checked, with no device plugged in
(`groupmeta.refusals`, the checks a spawn makes, its tuning's keys asked of an
analyzer the engine makes):

- the patch itself, as the app reads one (`patches.check`);
- every analyzer id is a role (lower case words joined by dashes, never a
  bare number) and none is said twice;
- every analyzer's ``source`` is an audio input's role as detection gives
  it (a catalog model's, which must have audio inputs, or the slug of an
  interface's name) or one of the engine's own sources, and every tap is
  ``[channel, gain]`` with the channel 1-based and, where the catalog knows
  the model, within its inputs, the gain a number from 0 to 1;
- ``name`` is text, and ``tuning`` maps the analyzer's own settings
  (``gain``, ``dyn``, ``trim``, ``<band>.atk`` …: what ``band.<id>.<key>``
  holds in the meta controller, read off an analyzer the engine makes) to
  numbers, with ``layout`` a band layout the analyzer takes
  (`analyzer.layout_refusal`).

Each file's reasons are printed under its name; the exit status is 0 when
every file passes, 1 when any does not, 2 when a file cannot be read.
"""

from __future__ import annotations

import argparse
import functools
import json
import sys
from collections.abc import Mapping
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from hyperspace import groupmeta, patches

ANALYZERS = patches.ANALYZERS


@functools.cache
def settings() -> tuple[frozenset[str], frozenset[str], int]:
    """(an analyzer's own settings, a band's settings, how many bands at
    most), read off an analyzer the engine makes: what ``band.<id>.…`` holds."""
    from hyperspace.analyzer import N_MAX
    from hyperspace.audio import AudioEngine
    from hyperspace.control import Control
    from hyperspace.params import build_meta
    eng = AudioEngine()
    reg = build_meta(Control(eng), eng)
    eng.add_analyzer("probe", "audio")
    keys = {k.split(".", 2)[2] for k in reg.snapshot() if k.startswith("band.probe.")}
    whole = frozenset(k for k in keys if not k.partition(".")[0].isdecimal())
    band = frozenset(k.partition(".")[2] for k in keys if k.partition(".")[0].isdecimal())
    return whole, band, N_MAX


def _setting(key: Any) -> bool:
    whole, band, most = settings()
    if not isinstance(key, str):
        return False
    n, dot, rest = key.partition(".")
    if dot and n.isdecimal():
        return int(n) < most and rest in band
    return key in whole


def analyzer_refusals(analyzers: Any) -> list[str]:
    """Why a group's ``analyzers`` would not land, in words; [] when they would:
    `groupmeta.refusals`, its tuning's keys asked of an analyzer the engine makes."""
    return groupmeta.refusals(analyzers, setting=_setting)


def refusals(doc: Any) -> list[str]:
    """Why `doc` is no group that spawns, in words; [] when it is one."""
    if not isinstance(doc, Mapping):
        return [f"a group is a JSON object, not {type(doc).__name__}"]
    out = patches.check(doc)
    if ANALYZERS in doc:
        out += analyzer_refusals(doc[ANALYZERS])
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("files", nargs="+", type=Path, help="the group files to check")
    args = ap.parse_args(argv)
    worst = 0
    for path in args.files:
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            print(f"{path}: not read ({e})")
            worst = 2
            continue
        why = refusals(doc)
        print(f"{path}: " + ("spawns" if not why else "does not spawn"))
        for line in why:
            print(f"  {line}")
        if why:
            worst = max(worst, 1)
    return worst


if __name__ == "__main__":
    sys.exit(main())
