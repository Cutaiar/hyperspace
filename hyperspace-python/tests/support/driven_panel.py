"""A real panel process (`hyperspace.panelmain`: its window, imgui, its
pages drawn, its client over the wire) whose edits are made from inside its
frame, where a person's would be:

    python driven_panel.py --dir <control folder> --param ID --label WORDS [--frames N]

Each frame, in the host's key hook (`PanelHost.keys`), it shows output 1's
picture (so the engine holds it published for this session, `media.shared`)
and reads `--param`'s base; every `--every` frames it sends a ``set`` of
`--param`, alternately two norms, labelled `--label`. ``--supervised`` and
``--frames`` are `panelmain`'s. It prints a line every 60 frames: the frames
drawn, the reads answered and the edits heard."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from hyperspace import panelmain
from hyperspace.surface import Command


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--dir", required=True)
    p.add_argument("--param", required=True)
    p.add_argument("--label", required=True)
    p.add_argument("--every", type=int, default=10)
    p.add_argument("--frames", type=int, default=0)
    p.add_argument("--supervised", action="store_true")
    args = p.parse_args(argv)
    seen = {"frames": 0, "heard": 0, "read": 0}

    def edit(_win, panel) -> None:
        c = panel.client
        seen["frames"] += 1
        c.ask_pictures("canvas", ["on_air"])
        c.picture("canvas", "on_air")
        if c.base(args.param) is not None:
            seen["read"] += 1
        if seen["frames"] % args.every == 0:
            norm = 0.25 if (seen["frames"] // args.every) % 2 else 0.75
            c.send(Command("set", args.param, {"norm": norm}), label=args.label,
                   heard=lambda r: seen.__setitem__("heard", seen["heard"] + bool(r.ok)))
        if seen["frames"] % 60 == 0:
            print(f"driven: {seen['frames']} frames, {seen['read']} read, {seen['heard']} heard", flush=True)

    host = panelmain.PanelHost(Path(args.dir), supervised=args.supervised, keys=edit)
    return panelmain.main(["--dir", args.dir, "--frames", str(args.frames),
                           *(["--supervised"] if args.supervised else [])], host=host)


if __name__ == "__main__":
    sys.exit(main())
