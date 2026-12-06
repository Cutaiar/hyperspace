#!/usr/bin/env python3
"""Write the band rig (`hyperspace.bandrig`) into a library: node groups that
bring the interface and an analyzer per microphone, and the loadable patch
that drives the shape from them.

  uv run python tools/band_rig.py --list-devices                 # what is plugged in
  uv run python tools/band_rig.py                                # into [library] path
  uv run python tools/band_rig.py --library ~/Drive/Hyperspace
  uv run python tools/band_rig.py --device AudioBox --move vox=1,gtr=2
  uv run python tools/band_rig.py --rehearse                     # FL Studio via BlackHole
  uv run python tools/band_rig.py --sheet                        # FL insert → channel table

`--rehearse` writes the groups again as "(BlackHole)" ones whose analyzers listen to one
BlackHole 16ch, stereo inserts tapped on both sides: the same ids and look, so the
rows read them unchanged. `--device` is a part of the interface's name as `--list-devices` shows it, for
rehearsing on another interface; `--move` re-taps analyzers onto the inputs
that exist (id=input, 1-based), so two mics on a two-input interface can stand
in for the band. A group already in the library with the same text is left as
it is; a different one is kept in the library's trash before it is written
over. The look is never written over a file the library already has, unless
`--force`.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

from hyperspace import bandrig, config, library


def moves(text: str) -> dict[str, int]:
    """`kick=1,vox=2` → {"kick": 1, "vox": 2}; SystemExit for a word that is
    no analyzer of the rig or an input below 1."""
    held = {m.ident for m in bandrig.MICS}
    out: dict[str, int] = {}
    for part in filter(None, (p.strip() for p in text.split(","))):
        who, _, n = part.partition("=")
        if who not in held or not n.isdecimal() or int(n) < 1:
            raise SystemExit(f"--move {part!r}: want id=input, the id one of {', '.join(sorted(held))}")
        out[who] = int(n)
    return out


def library_root(given: Path | None) -> Path:
    """The library folder, or SystemExit saying why there is none."""
    root = given.expanduser() if given else (
        Path(config.load()["library"]["path"]).expanduser() if config.load()["library"]["path"]
        else None)
    if root is None:
        raise SystemExit("no library: give --library, or set [library] path in config.toml")
    if not root.is_dir():
        raise SystemExit(f"{root} is not there: not created, nothing written")
    if root.resolve() == library.home().resolve():
        raise SystemExit(f"{root} is this Mac's home, never a library: nothing written")
    return root


def write_look(root: Path, doc: dict, force: bool) -> str:
    """The look into ``<library>/loadable/<folder>/``: "written", "have" (the same text
    is there) or "KEPT THEIRS" (a different one is, and `force` is not given)."""
    target = root / library.LOADABLE / bandrig.FOLDER / f"{bandrig.LOOK}.json"
    text = json.dumps(doc, indent=1) + "\n"
    if target.exists():
        if target.read_text() == text:
            return "have"
        if not force:
            return "KEPT THEIRS"
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.parent / f".{target.name}.{os.getpid()}.tmp"
    tmp.write_text(text)
    os.replace(tmp, target)
    return "written"


def sheet() -> None:
    """FL Studio's side of the rehearsal: each mixer insert's BlackHole output, from `REHEARSAL`."""
    print(f"{'analyzer':10} {'FL mixer insert sends':36} BlackHole 16ch")
    sends = {"kick": "kick (stereo)", "snare": "snare (stereo)", "room-l": "room pair 5-6, hard left",
             "room-r": "room pair 5-6, hard right", "bass": "bass (stereo)", "gtr": "guitar (stereo)",
             "vox": "vocals (stereo)", "fl-mix": "pair 13-14, backing sum, hard left", "fl-drums": "pair 13-14, backing drums, hard right",
             "fl-bass": "pair 15-16, backing bass, hard left", "fl-lead": "pair 15-16, backing lead, hard right"}
    for m in bandrig.MICS:
        print(f"{m.ident:10} {sends[m.ident]:36} {', '.join(map(str, bandrig.REHEARSAL[m.ident]))}")


def list_devices() -> None:
    import sounddevice as sd
    for d in sd.query_devices():
        if d["max_input_channels"] > 0:
            print(f"{d['max_input_channels']:3} in  {d['name']}")


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--library", type=Path, help="the library folder (default: [library] path)")
    ap.add_argument("--device", default=None,
                    help="the band's interface, a part of its name (default: the Scarlett, "
                         "or BlackHole 16ch with --rehearse)")
    ap.add_argument("--rehearse", action="store_true",
                    help="every analyzer on one BlackHole 16ch, FL Studio's inserts")
    ap.add_argument("--sheet", action="store_true", help="print FL's routing table and stop")
    ap.add_argument("--move", default="", help="analyzers onto other inputs: id=input,…")
    ap.add_argument("--force", action="store_true", help="write the look over a different one")
    ap.add_argument("--list-devices", action="store_true", help="list the inputs and stop")
    args = ap.parse_args(argv)
    if args.list_devices:
        list_devices()
        return 0
    if args.sheet:
        sheet()
        return 0
    moved = moves(args.move)
    if args.rehearse and moved:
        raise SystemExit("--move is for the Scarlett: the rehearsal's inputs are REHEARSAL's")
    lib = library.Library(library_root(args.library), period=0.0)
    for section in (None, *bandrig.SECTIONS):
        print(f"wrote {lib.save_patch(bandrig.group_doc(section, args.device, moved, args.rehearse))}")
    print(f"{bandrig.LOOK}: {write_look(lib.home, bandrig.look_doc(), args.force)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
