#!/usr/bin/env python3
"""Copy one of this repo's patch sets into the library.

    uv run python tools/copy_patches.py SET        # distort, kinetic, band …

The library is the folder ``[library] path`` names in ``~/Hyperspace/config.toml``,
read as desktop startup reads it (``config.load()``, `app.main`). A set of loadable
patches (``loadable/<SET>/``) goes into its own folder there,
``<library>/loadable/<SET>/``, never loose into ``loadable/``,
and lists as ``<SET>/<name>``. A set of module presets (``patches/<GROUP>/``: ``band``,
the analyzer's presets) goes where the library keeps that group's,
``<library>/patches/<GROUP>/`` (`library.group_folder`). A set of spawnable
patches (``spawnable/<SET>/``: ``mosh``) goes into ``<library>/patches/`` itself,
the one folder the library lists spawnable patches from (one level, no folders),
so each file's name says its set (``mosh-melt``).

It refuses, writing nothing, when no ``[library] path`` is set (no library),
when the folder it names is not there (a missing shared folder is never created: a
mistyped name would fill a folder the app never reads), and
when it is the machine home (never a library).

It never overwrites (as ``tools/move_library.py``): a file the library already
has is left alone — identical is ``have``, different is ``KEPT THEIRS``: the
library's own, perhaps edited and saved since the last copy, is kept and this
repo's is not copied. A patch lands whole or not at all (a temp file, then a
link that refuses a taken name), so a failed copy leaves nothing half-written
for a rerun to keep. Quit Hyperspace first or not: the app follows new files.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
SETS = HERE / "loadable"
GROUP_SETS = HERE / "patches"          # module presets, a folder per group
SPAWN_SETS = HERE / "spawnable"        # spawnable patches, a folder per set


def _app():
    """The app's `config` and `library`, imported late (the tool runs from
    anywhere): the repo put on ``sys.path`` once."""
    if str(HERE) not in sys.path:
        sys.path.insert(0, str(HERE))
    from hyperspace import config, library
    return config, library


def sets() -> list[str]:
    """The patch sets this repo has: each folder of ``loadable/``, ``patches/`` and
    ``spawnable/`` with a patch in it."""
    return sorted(d.name for top in (SETS, GROUP_SETS, SPAWN_SETS) if top.is_dir()
                  for d in top.iterdir() if d.is_dir() and any(d.glob("*.json")))


def library_root() -> Path:
    """The library's root, or SystemExit saying why there is none."""
    config, library = _app()
    raw = config.load()["library"]["path"]
    where = library.home() / "config.toml"
    if not raw:
        raise SystemExit(f"no [library] path in {where}: no library, nothing copied")
    root = Path(raw)
    if not root.is_dir():
        raise SystemExit(f"[library] path {root} is not there: not created, nothing copied "
                         f"(fix the path in {where})")
    if root.resolve() == library.home().resolve():
        raise SystemExit(f"[library] path {root} is this Mac's home, never a library: "
                         f"nothing copied (point it at the shared folder in {where})")
    return root


def destination() -> Path:
    """``<library>/loadable/``, or SystemExit saying why there is none."""
    _config, library = _app()
    return library_root() / library.LOADABLE


def source_and_target(name: str) -> tuple[Path, Path]:
    """Where set `name` is in this repo and where it goes in the library: a module
    presets' set (``patches/<group>/``) into ``<library>/patches/<group>/``, a loadable
    patches' set into ``<library>/loadable/<name>/``, a spawnable patches' set
    (``spawnable/<name>/``) into ``<library>/patches/``."""
    if (GROUP_SETS / name).is_dir():
        _config, library = _app()
        return GROUP_SETS / name, library_root() / library.group_folder(name)
    if (SPAWN_SETS / name).is_dir():
        _config, library = _app()
        return SPAWN_SETS / name, library_root() / library.PATCHES
    return SETS / name, destination() / name


def _write_all(fh, data: bytes) -> None:
    fh.write(data)


def _publish(target: Path, data: bytes) -> bool:
    """Put `data` at `target` whole or not at all, never over a file already
    there: True when written, False when `target` was there. As the library
    writes (`library._write_text`, `library._move`): the bytes go to a dot-named
    temp file beside it — no ``*.json``, so neither the library nor a cloud
    client lists it — then a hard link, which refuses a name that is taken.
    Where the disk makes no links (a cloud mount), an exclusive create of
    `target`, removed again if its write fails. OSError on a failure, with
    neither file left behind. A taken name is left before anything is staged,
    so a re-run into a library it may not write still says what it has."""
    if os.path.lexists(target):
        return False
    tmp = target.parent / f".{target.name}.{os.getpid()}.tmp"
    try:
        with open(tmp, "xb") as fh:
            _write_all(fh, data)
        try:
            os.link(tmp, target)
            return True
        except FileExistsError:
            return False
        except OSError:
            pass                                    # no links here: the exclusive copy
    finally:
        tmp.unlink(missing_ok=True)
    created = False
    try:
        with open(target, "xb") as fh:
            created = True
            _write_all(fh, data)
    except BaseException as e:
        if not created and isinstance(e, FileExistsError):
            return False                            # there before us: left alone
        if created:
            target.unlink(missing_ok=True)          # ours, half-written: never left
        raise
    return True


def copy(name: str, out=print) -> list[tuple[str, str]]:
    """Copy set `name` in; one ("copied" | "have" | "KEPT THEIRS", file) per patch."""
    if name not in sets():
        raise SystemExit(f"no patch set {name!r}: the sets are {', '.join(sets())}")
    src, dest = source_and_target(name)
    files = sorted(src.glob("*.json"))
    dest.mkdir(parents=True, exist_ok=True)
    done = []
    for f in files:
        target, data = dest / f.name, f.read_bytes()
        try:
            copied = _publish(target, data)
        except OSError as e:
            raise SystemExit(f"{f.name}: {e} — not copied, and nothing half-written left "
                             f"in {dest}; run again") from e
        what = ("copied" if copied else "have" if target.read_bytes() == data
                else "KEPT THEIRS")
        done.append((what, f.name))
        if what == "KEPT THEIRS":
            out(f"KEPT THEIRS {f.name} — the library's differs and is kept; "
                f"this repo's is not copied")
    counts = {w: sum(1 for d, _ in done if d == w) for w in ("copied", "have", "KEPT THEIRS")}
    out(f"{dest}: " + ", ".join(f"{n} {w}" for w, n in counts.items() if n))
    return done


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("set", help=f"the patch set: {', '.join(sets())}")
    copy(ap.parse_args(argv).set)
    return 0


if __name__ == "__main__":
    sys.exit(main())
