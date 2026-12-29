#!/usr/bin/env python3
"""Build ``Hyperspace Controls.app`` (the panel) and ``Hyperspace Engine.app`` (the
engine) into this environment (`hyperspace.macapp`):

    uv run python tools/make_apps.py            # build both
    uv run python tools/make_apps.py --remove   # back to a plain python

Each bundle is an ``Info.plist``, an icon drawn here, and a launcher compiled
against this environment's libpython, so it needs a C compiler (the Xcode
command line tools) and an interpreter that ships that library, as uv's do.
A launcher that does not start is removed and the build fails. Built again
after the environment is made again or its Python version moves; it holds
absolute paths, so also after the checkout moves."""

from __future__ import annotations

import argparse
import contextlib
import json
import plistlib
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from hyperspace import macapp

LAUNCHER_C = """\
#include <Python.h>

int main(int argc, char **argv) {
    PyConfig config;
    PyStatus status;
    PyConfig_InitPythonConfig(&config);
    status = PyConfig_SetBytesArgv(&config, argc, argv);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesString(&config, &config.program_name, PYTHON);
    if (!PyStatus_Exception(status))
        status = PyConfig_SetBytesString(&config, &config.executable, PYTHON);
    if (!PyStatus_Exception(status))
        status = PyWideStringList_Append(&config.xoptions, XOPTION);
    if (!PyStatus_Exception(status))
        status = Py_InitializeFromConfig(&config);
    PyConfig_Clear(&config);
    if (PyStatus_Exception(status))
        Py_ExitStatusException(status);
    return Py_RunMain();
}
"""

# what macOS asks the person for when a bundle is the one answerable for the
# use; a bundle without the words is killed at the use instead
USES = {
    "NSCameraUsageDescription": "Hyperspace draws with live camera pictures.",
    "NSMicrophoneUsageDescription": "Hyperspace listens to the sound it moves with.",
    "NSBluetoothAlwaysUsageDescription": "Hyperspace talks to wireless controllers.",
    "NSLocalNetworkUsageDescription": "Hyperspace sends and receives pictures and control.",
}

ICON = 1024
FONT = Path(macapp.__file__).parent / "fonts" / "DejaVuSans.ttf"


def icon(kind: str) -> Image.Image:
    """The bundle's icon: a 2 x 2 matrix of x, y, z and ω for the engine, a
    tesseract for the panel."""
    img = Image.new("RGBA", (ICON, ICON), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((100, 100, 924, 924), radius=185, fill=(18, 18, 28, 255))
    cyan, magenta = (70, 214, 232, 255), (232, 84, 190, 255)
    if kind == macapp.ENGINE:
        for side, turn in ((236, 1), (788, -1)):     # the two square brackets
            d.line([(side + 70 * turn, 250), (side, 250), (side, 774), (side + 70 * turn, 774)],
                   fill=cyan, width=34, joint="curve")
        font = ImageFont.truetype(str(FONT), 230)
        for letter, x, y in (("x", 392, 390), ("y", 632, 390), ("z", 392, 634), ("ω", 632, 634)):
            d.text((x, y), letter, font=font, fill=magenta, anchor="mm")
    else:
        outer = [(262, 262), (762, 262), (762, 762), (262, 762)]
        inner = [(397, 397), (627, 397), (627, 627), (397, 627)]
        for a, b in zip(outer, inner, strict=True):
            d.line((a, b), fill=magenta, width=26)
        for square in (outer, inner):
            d.line([*square, square[0], square[1]], fill=cyan, width=34, joint="curve")
    return img


def info(kind: str) -> dict:
    name = macapp.NAMES[kind]
    return {
        "CFBundleName": name,
        "CFBundleDisplayName": name,
        "CFBundleIdentifier": macapp.IDENTIFIERS[kind],
        "CFBundleExecutable": name,
        "CFBundleIconFile": "icon",
        "CFBundlePackageType": "APPL",
        "CFBundleInfoDictionaryVersion": "6.0",
        "CFBundleVersion": "1",
        "NSHighResolutionCapable": True,
        **USES,
    }


def library() -> Path:
    """This interpreter's shared libpython."""
    lib = Path(sys.base_prefix) / "lib"
    suffix = "dylib" if sys.platform == "darwin" else "so"
    found = lib / f"libpython{sysconfig.get_config_var('LDVERSION')}.{suffix}"
    if not found.is_file():
        raise SystemExit(f"no {found}: the launcher needs an interpreter with a shared "
                         "libpython, as uv's managed ones have (`uv sync`)")
    return found


def _run(*cmd: object) -> str:
    got = subprocess.run([str(c) for c in cmd], capture_output=True, text=True, check=False)
    if got.returncode:
        raise SystemExit(f"{cmd[0]} failed:\n{got.stderr.strip()}")
    return got.stdout


def compile_launcher(kind: str, out: Path) -> None:
    lib = library()
    source = out.parent / "launcher.c"
    source.write_text(LAUNCHER_C)
    try:
        # json's escapes are C's, for the plain and the non-ASCII path alike
        python = json.dumps(sys.executable, ensure_ascii=False)
        _run(shutil.which("cc") or "cc", source, "-o", out,
             f"-I{sysconfig.get_path('include')}", f"-I{sysconfig.get_path('platinclude')}",
             f"-DPYTHON={python}", f'-DXOPTION=L"{macapp.XOPTION}={kind}"',
             lib, f"-Wl,-rpath,{lib.parent}")
    finally:
        source.unlink()
    if sys.platform == "darwin":
        # a relocatable interpreter names its library relative to its own
        # executable, which the launcher is not
        named = _run("otool", "-D", lib).splitlines()[-1].strip()
        _run("install_name_tool", "-change", named, lib, out)


def build(kind: str) -> Path:
    bundle, exe = macapp.bundle(kind), macapp.launcher(kind)
    shutil.rmtree(bundle, ignore_errors=True)
    resources = bundle / "Contents" / "Resources"
    resources.mkdir(parents=True)
    exe.parent.mkdir()
    try:
        (bundle / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info(kind)))
        icon(kind).save(resources / "icon.icns")
        compile_launcher(kind, exe)
        if sys.platform == "darwin":
            _run("codesign", "--force", "--sign", "-", bundle)
        got = _run(exe, "-c", "import sys, hyperspace.macapp as m; print(sys.prefix); "
                              "print(m.inside())").split("\n")[:2]
        if got != [sys.prefix, kind]:
            raise SystemExit(f"{exe} runs as {got}, not this environment's {kind}")
    except BaseException:
        shutil.rmtree(bundle, ignore_errors=True)   # a half-built bundle is never entered
        raise
    return bundle


def remove() -> None:
    """Remove the two bundles, every Python version's, and the folders that
    leaves empty. Whatever else is under ``apps`` stays."""
    apps = macapp.apps_dir().parent
    for name in macapp.NAMES.values():
        for found in apps.glob(f"*/{name}.app"):
            shutil.rmtree(found)
    for folder in [*apps.glob("*"), apps]:
        with contextlib.suppress(OSError):      # not empty, or not there
            folder.rmdir()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--remove", action="store_true", help="remove the bundles instead")
    args = p.parse_args(argv)
    if sys.prefix == sys.base_prefix:
        raise SystemExit("run it in the project's environment: uv run python tools/make_apps.py")
    remove()
    if args.remove:
        print("removed the app bundles")
        return 0
    for kind in macapp.NAMES:
        print(build(kind))
    return 0


if __name__ == "__main__":
    sys.exit(main())
