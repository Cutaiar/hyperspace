"""The Mac app bundles the two windowed processes run in: ``Hyperspace Controls.app``
(the panel) and ``Hyperspace Engine.app`` (the engine, the app's own process),
which is what gives each its own name and icon in the Dock and ⌘-Tab.

``tools/make_apps.py`` builds them into the environment (`apps_dir`). Each
holds a launcher that is this environment's Python: it loads the interpreter
into its own process, so the process stays the bundle's, and marks itself with
``-X hyperspace_app=<kind>``. A console entry point calls `enter`, which
replaces a plain interpreter with the launcher, the same command line, pid and
pipes. Where no bundle is built, and off macOS, the process stays as it is.

``sys.executable`` under a launcher is the environment's own Python, so a
child is a plain Python until it enters a bundle of its own.

A leaf: the standard library alone."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ENGINE, PANEL = "engine", "panel"
NAMES = {ENGINE: "Hyperspace Engine", PANEL: "Hyperspace Controls"}
IDENTIFIERS = {ENGINE: "com.hyperspace.engine", PANEL: "com.hyperspace.panel"}
XOPTION = "hyperspace_app"


def apps_dir() -> Path:
    """Where this environment's bundles are. Named by the interpreter's version:
    a launcher loads that one version's library."""
    return Path(sys.prefix) / "apps" / "{}.{}.{}".format(*sys.version_info[:3])


def bundle(kind: str) -> Path:
    return apps_dir() / f"{NAMES[kind]}.app"


def launcher(kind: str) -> Path:
    return bundle(kind) / "Contents" / "MacOS" / NAMES[kind]


def inside() -> str | None:
    """The kind of bundle this process runs in; None for a plain interpreter."""
    got = sys._xoptions.get(XOPTION)
    return got if isinstance(got, str) and got in NAMES else None


def enter(kind: str) -> None:
    """Run this command line again inside `kind`'s bundle, in this process.
    Returns when it is there already, when there is none, off macOS, and when
    the launcher cannot be run."""
    if sys.platform != "darwin" or inside() == kind:
        return
    exe = launcher(kind)
    if not os.access(exe, os.X_OK):
        return
    sys.stdout.flush()
    sys.stderr.flush()
    try:
        os.execv(exe, [str(exe), *sys.orig_argv[1:]])
    except OSError as e:
        print(f"{exe} did not start ({e}): running without the app bundle", file=sys.stderr)
