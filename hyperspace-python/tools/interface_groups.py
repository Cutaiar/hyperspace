#!/usr/bin/env python3
"""Write the interface groups the build knows (`hyperspace.interfaces`) into a
library's patches, so GRAPH's patch browser can spawn them: the Scarlett 18i20
and FL Studio via BlackHole 16, each one analyzer per input of the interface.

  uv run python tools/interface_groups.py --library <library>          # both
  uv run python tools/interface_groups.py --library <library> scarlett-18i20
  uv run python tools/interface_groups.py --list

A group already in the library with the same text is left as it is; a different
one is kept in the library's trash before it is written over (`Library.save_patch`).
"""

from __future__ import annotations

import argparse
from pathlib import Path

from hyperspace import interfaces
from hyperspace.library import Library


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("which", nargs="*", help="slugs (default: every interface)")
    ap.add_argument("--library", type=Path, help="the library folder to write into (without it, the interfaces are listed)")
    ap.add_argument("--list", action="store_true", help="say what there is and stop")
    args = ap.parse_args()
    if args.list or args.library is None:
        for face in interfaces.INTERFACES:
            print(f"{face.slug:28} {face.name}: {len(face.channels)} channels on {face.source}")
        return
    picked = [interfaces.by_slug(s) for s in args.which] if args.which else list(interfaces.INTERFACES)
    if None in picked:
        raise SystemExit(f"no such interface: {args.which[picked.index(None)]} (--list)")
    lib = Library(args.library.expanduser(), period=0.0)
    for face in picked:
        path = lib.save_patch(interfaces.group_doc(face))
        print(f"wrote {path}")


if __name__ == "__main__":
    main()
