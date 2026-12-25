"""How a distributed Hyperspace.app starts (``tools/make_dist.py`` copies this
into its ``Contents/Resources/app``): what the app carries is pointed at, the
output goes to ``<home>/app.log``, a Mac with one display runs ``--laptop``,
then the app runs."""

from __future__ import annotations

import os
import sys
from pathlib import Path

LOG = "app.log"


def carried(resources: Path) -> dict[str, str]:
    """The environment that finds what the app carries, for it and its children."""
    lib = resources / "lib"
    return {
        "TORCH_HOME": str(resources / "torch"),         # the Dream weights
        "HYPERSPACE_DREAM_NET": "GoogLeNet",
        "HYPERSPACE_FREENECT2": str(lib / "libhs_freenect2.dylib"),
        # ctypes.util.find_library reads this: libfreenect and libusb
        "DYLD_FALLBACK_LIBRARY_PATH": f"{lib}:/usr/local/lib:/usr/lib",
    }


def arguments(argv: list[str], displays: int) -> list[str]:
    """`argv`, with ``--laptop`` where there is one display."""
    if displays == 1 and not {"--laptop", "--single"} & set(argv):
        return [*argv, "--laptop"]
    return argv


def _displays() -> int:
    import Quartz

    error, _, count = Quartz.CGGetActiveDisplayList(16, None, None)
    return 0 if error else count


def _log() -> None:
    """Both streams into the log when there is no terminal to read them."""
    if sys.stdout is not None and sys.stdout.isatty():
        return
    home = Path(os.environ.get("HYPERSPACE_HOME") or "~/Hyperspace").expanduser()
    home.mkdir(parents=True, exist_ok=True)
    with open(home / LOG, "a") as out:
        os.dup2(out.fileno(), 1)
        os.dup2(out.fileno(), 2)


def main() -> None:
    os.environ.update(carried(Path(__file__).resolve().parents[1]))
    _log()
    os.environ["PYTHONUNBUFFERED"] = "1"
    sys.argv = [sys.argv[0], *arguments(sys.argv[1:], _displays())]
    from hyperspace.app import run

    run()


if __name__ == "__main__":
    main()
