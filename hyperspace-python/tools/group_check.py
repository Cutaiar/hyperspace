"""Check a group (a spawnable patch) without its devices present.

    uv run python tools/group_check.py patches/audio/scarlett-full-band.json [more.json …]

What is checked, with no device plugged in:

- the patch itself, as the app reads one (`patches.check`), less its
  ``analyzers``, which are the meta controller's;
- every analyzer id is a role (lower case words joined by dashes, never a
  bare number) and none is said twice;
- every analyzer's ``source`` is a catalog role whose device has audio
  inputs (`devicecatalog`), and every tap is ``[channel, gain]`` with the
  channel 1-based and within that model's inputs, the gain a number from 0
  to 1;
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

from hyperspace import devicecatalog as cat

ANALYZERS = "analyzers"
ENTRY_KEYS = ("source", "taps", "name", "tuning")


def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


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


def _tuning(aid: str, tuning: Any) -> list[str]:
    from hyperspace.analyzer import layout_refusal
    if not isinstance(tuning, Mapping):
        return [f"{aid}: tuning is a table of settings, not {type(tuning).__name__}"]
    out = []
    for key, value in tuning.items():
        if not _setting(key):
            out.append(f"{aid}: tuning {key!r} is no setting of an analyzer")
        elif key == "layout":
            why = layout_refusal(value)
            if why is not None:
                out.append(f"{aid}: tuning layout: {why}")
        elif not isinstance(value, (int, float)):
            out.append(f"{aid}: tuning {key} is a number, not {value!r}")
    return out


def analyzer_refusals(analyzers: Any) -> list[str]:
    """Why a group's ``analyzers`` would not spawn, in words; [] when they would."""
    if not isinstance(analyzers, Mapping):
        return [f"{ANALYZERS} is a table of analyzers by id, not {type(analyzers).__name__}"]
    out: list[str] = []
    for aid, entry in analyzers.items():
        if not isinstance(aid, str) or not cat.ROLE_RE.match(aid) or aid.isdecimal():
            out.append(f"{aid!r}: an analyzer id is lower case words joined by dashes")
            continue
        if not isinstance(entry, Mapping):
            out.append(f"{aid}: an analyzer is a table, not {type(entry).__name__}")
            continue
        extra = sorted(set(entry) - set(ENTRY_KEYS))
        if extra:
            out.append(f"{aid}: no key {', '.join(map(repr, extra))} in an analyzer")
        source = entry.get("source")
        model = next((m for m in cat.MODELS if m.role == source), None)
        if model is None:
            out.append(f"{aid}: source {source!r} is no device the catalog knows")
        elif model.bus != cat.AUDIO:
            out.append(f"{aid}: source {source} is a {model.name}, which has no audio inputs")
        taps = entry.get("taps", [[1, 1.0]])
        if not isinstance(taps, list) or not taps:
            out.append(f"{aid}: taps is a list of [channel, gain]")
            taps = []
        for tap in taps:
            if not (isinstance(tap, list) and len(tap) == 2 and isinstance(tap[0], int)
                    and not isinstance(tap[0], bool) and _number(tap[1])):
                out.append(f"{aid}: tap {tap!r} is not [channel, gain]")
                continue
            ch, gain = tap
            if ch < 1 or (model is not None and model.inputs and ch > model.inputs):
                limit = f"1 to {model.inputs}" if model is not None and model.inputs else "from 1"
                out.append(f"{aid}: channel {ch} is past the {source}'s inputs ({limit})")
            if not 0.0 <= gain <= 1.0:
                out.append(f"{aid}: a tap's gain is 0 to 1, not {gain}")
        if "name" in entry and not isinstance(entry["name"], str):
            out.append(f"{aid}: name is text")
        if "tuning" in entry:
            out += _tuning(aid, entry["tuning"])
    return out


def refusals(doc: Any) -> list[str]:
    """Why `doc` is no group that spawns, in words; [] when it is one."""
    from hyperspace import patches
    if not isinstance(doc, Mapping):
        return [f"a group is a JSON object, not {type(doc).__name__}"]
    out = patches.check({k: v for k, v in doc.items() if k != ANALYZERS})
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
