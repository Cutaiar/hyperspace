#!/usr/bin/env python3
"""Build ``Hyperspace.app`` and ``Hyperspace.dmg`` to give to someone else:
Python, the locked dependencies, the compiled helpers, the Kinect drivers and
the GoogLeNet weights all inside, signed ad hoc and not notarised.

    uv run python tools/make_dist.py --out ../dist

Needs an Apple Silicon Mac with the Xcode command line tools, uv, cargo and
Homebrew. It installs libfreenect with Homebrew and builds libfreenect2
(``tools/build_freenect2.sh``), then copies both with what they link to."""

from __future__ import annotations

import argparse
import os
import platform
import plistlib
import shutil
import subprocess
import sys
import sysconfig
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE / "tools"))

import make_apps

from hyperspace import __version__, macapp

DIST = HERE / "tools" / "dist"
NAME = "Hyperspace"
# a dependency under one of these is on the building Mac, not on a friend's
FOREIGN = ("/opt/", "/usr/local/", "/Users/")
# locked dependencies the app never imports, left out with what only they need:
# MLX is the benchmarks', Bumble is tools/wmr_bumble.py's
TOOLS_ONLY = ("mlx", "bumble")
# what a dependency carries for building against it, not for running
BUILD_FILES = {".c", ".cpp", ".h", ".hpp", ".pyx", ".pxd"}


def run(*cmd: object, **kw) -> None:
    print("+", *cmd, flush=True)
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def read(*cmd: object) -> str:
    return subprocess.run([str(c) for c in cmd], check=True, capture_output=True, text=True).stdout


def macho(path: Path) -> bool:
    if path.is_symlink() or not path.is_file():
        return False
    with path.open("rb") as f:
        head = f.read(8)
    if head[:4] == b"\xcf\xfa\xed\xfe":
        return True
    # a fat file; a Java class starts the same and has a far larger second word
    return head[:4] == b"\xca\xfe\xba\xbe" and int.from_bytes(head[4:], "big") < 20


def links(path: Path) -> list[str]:
    """What `path` loads, its own name left out."""
    own = set(read("otool", "-D", path).splitlines()[1:])
    deps = [line.split(" (compatibility")[0].strip()
            for line in read("otool", "-L", path).splitlines() if line.startswith("\t")]
    return [d for d in deps if d not in own]


def copy_python(root: Path) -> None:
    """This environment's base interpreter, then the locked dependencies into it."""
    shutil.copytree(Path(sys.base_prefix).resolve(), root, symlinks=True)
    requirements = root.parent / "requirements.txt"
    run("uv", "export", "--frozen", "--no-dev", "--no-group", "hands", "--no-hashes",
        "--no-emit-project", *(a for name in TOOLS_ONLY for a in ("--prune", name)),
        "-o", requirements, cwd=HERE)
    run("uv", "pip", "install", "--python", root / "bin" / "python3", "--break-system-packages",
        "--no-deps", "-r", requirements)
    requirements.unlink()


def trim(site: Path) -> None:
    """Delete from the installed dependencies what only a developer reads: C
    sources and headers, test folders, and PyTorch's headers and protobuf compiler."""
    shutil.rmtree(site / "torch" / "include", ignore_errors=True)
    for compiler in (site / "torch" / "bin").glob("protoc*"):
        compiler.unlink()
    for path in sorted(site.rglob("*"), reverse=True):
        if any(part.endswith(".framework") for part in path.relative_to(site).parts):
            continue
        if path.is_dir() and not path.is_symlink() and path.name == "tests":
            shutil.rmtree(path)
        elif path.is_file() and path.suffix in BUILD_FILES:
            path.unlink()


def site_packages(root: Path) -> Path:
    return next((root / "lib").glob("python3.*")) / "site-packages"


def copy_app(app: Path, root: Path) -> None:
    """The package and its compiled helpers, laid out as in the repository."""
    skip = shutil.ignore_patterns("__pycache__", "*.pyc", "dev", "target")
    shutil.copytree(HERE / "hyperspace", app / "hyperspace", ignore=skip)
    for crate in ("hs_body", "hs_mandel"):
        shutil.copytree(HERE / "native" / crate / "out", app / "native" / crate / "out")
    shutil.copy2(DIST / "hyperspace_boot.py", app)
    site = site_packages(root)
    # relative to site-packages, so it holds wherever the app is put
    (site / "hyperspace.pth").write_text(os.path.relpath(app, site) + "\n")


def build_native() -> None:
    for script in ("build_body.sh", "build_mandel.sh", "build_freenect2.sh"):
        run(HERE / "tools" / script)
    run("brew", "install", "libfreenect")


def bundle_libs(lib: Path) -> None:
    """The Kinect drivers and every library they load that macOS lacks, each
    finding the others beside itself."""
    lib.mkdir(parents=True)
    shim = HERE / "vendor" / "freenect2-shim" / "out" / "lib"
    brew = Path(read("brew", "--prefix").strip())
    queue = [("libhs_freenect2.dylib", shim / "libhs_freenect2.dylib"),
             ("libfreenect.dylib", brew / "lib" / "libfreenect.dylib"),
             ("libusb-1.0.dylib", brew / "opt" / "libusb" / "lib" / "libusb-1.0.dylib")]
    placed: dict[Path, str] = {}
    aliases: list[tuple[str, str]] = []
    while queue:
        name, source = queue.pop(0)
        real = source.resolve()
        if real in placed:
            if name != placed[real]:
                aliases.append((name, placed[real]))
            continue
        placed[real] = name
        out = lib / name
        shutil.copy2(real, out)
        out.chmod(0o755)
        for dep in links(real):
            if dep.startswith("@rpath/"):
                found = next((p for p in (real.parent / Path(dep).name, shim / Path(dep).name)
                              if p.exists()), None)
                if found is None:
                    raise SystemExit(f"{real} loads {dep}, which is nowhere")
            elif dep.startswith(FOREIGN):
                found = Path(dep)
            else:
                continue
            found_name = placed.get(found.resolve(), Path(dep).name)
            run("install_name_tool", "-change", dep, f"@loader_path/{found_name}", out)
            queue.append((found_name, found))
        run("install_name_tool", "-id", f"@rpath/{name}", out)
    for alias, name in aliases:
        if not (lib / alias).exists():
            (lib / alias).symlink_to(name)


def bundle(folder: Path, kind: str, name: str, root: Path) -> Path:
    """One app bundle: its plist, icon and launcher, loading the Python at `root`."""
    app = folder / f"{name}.app"
    resources = app / "Contents" / "Resources"
    resources.mkdir(parents=True, exist_ok=True)
    exe = app / "Contents" / "MacOS" / name
    exe.parent.mkdir()
    info = make_apps.info(kind) | {
        "CFBundleName": name, "CFBundleDisplayName": name, "CFBundleExecutable": name,
        "CFBundleShortVersionString": __version__, "LSMinimumSystemVersion": "14.0",
        "LSArchitecturePriority": ["arm64"],
    }
    (app / "Contents" / "Info.plist").write_bytes(plistlib.dumps(info))
    make_apps.icon(kind).save(resources / "icon.icns")
    lib = root / "lib" / f"libpython{sysconfig.get_config_var('LDVERSION')}.dylib"
    relative = os.path.relpath(root, exe.parent)
    run("cc", "-arch", "arm64", "-mmacosx-version-min=14.0", DIST / "launcher.c", "-o", exe,
        f"-I{sysconfig.get_path('include')}", f"-DROOT=\"{relative}\"",
        f'-DXOPTION=L"{macapp.XOPTION}={kind}"', lib)
    named = read("otool", "-D", lib).splitlines()[-1].strip()
    run("install_name_tool", "-change", named,
        f"@executable_path/{os.path.relpath(lib, exe.parent)}", exe)
    return app


def repair_framework(framework: Path) -> None:
    """A versioned framework's links made again where a wheel carried copies:
    codesign refuses the copies as neither an app nor a framework."""
    versions = framework / "Versions"
    version = versions / "A"
    if not version.is_dir():
        return
    for entry in list(framework.iterdir()):
        if entry == versions or entry.is_symlink():
            continue
        kept = version / entry.name
        if entry.is_dir():
            shutil.copytree(entry, kept, dirs_exist_ok=True)    # what only the copy has
            shutil.rmtree(entry)
        else:
            if not kept.exists():
                shutil.copy2(entry, kept)
            entry.unlink()
    current = versions / "Current"
    if current.is_dir() and not current.is_symlink():
        shutil.rmtree(current)
    if not current.is_symlink():
        current.symlink_to("A")
    for entry in version.iterdir():
        if entry.name != "_CodeSignature" and not (framework / entry.name).is_symlink():
            (framework / entry.name).symlink_to(Path("Versions") / "Current" / entry.name)


def check_self_contained(app: Path) -> None:
    bad = [f"{p.relative_to(app)} loads {d}" for p in app.rglob("*") if macho(p)
           for d in links(p) if d.startswith(FOREIGN)]
    if bad:
        raise SystemExit("not self-contained:\n" + "\n".join(bad))


def sign(app: Path, nested: Path) -> None:
    """Ad hoc, from the inside out."""
    frameworks = [p for p in app.rglob("*.framework") if p.is_dir()]
    for path in sorted(app.rglob("*")):
        # a bundle's own executables are signed with their bundle
        if macho(path) and path.parent.name != "MacOS" and not any(
                path.is_relative_to(f) for f in frameworks):
            run("codesign", "--force", "--sign", "-", path)
    for framework in frameworks:
        run("codesign", "--force", "--sign", "-", framework)
    run("codesign", "--force", "--sign", "-", nested)
    run("codesign", "--force", "--sign", "-", app)
    run("codesign", "--verify", "--deep", "--strict", app)


def dmg(app: Path, out: Path) -> Path:
    stage = out / "dmg"
    stage.mkdir()
    run("ditto", app, stage / app.name)
    (stage / "Applications").symlink_to("/Applications")
    image = out / f"{NAME}.dmg"
    run("hdiutil", "create", "-volname", NAME, "-srcfolder", stage, "-ov", "-format", "ULFO", image)
    shutil.rmtree(stage)
    return image


def build(out: Path) -> Path:
    build_native()
    shutil.rmtree(out, ignore_errors=True)
    app = out / f"{NAME}.app"
    resources = app / "Contents" / "Resources"
    resources.mkdir(parents=True)
    root = resources / "python"
    copy_python(root)
    trim(site_packages(root))
    copy_app(resources / "app", root)
    bundle_libs(resources / "lib")
    python = root / "bin" / "python3"
    # the weights, fetched by the app's own loader into the folder TORCH_HOME names
    run(python, "-B", "-c",
        "import sys; from pathlib import Path; from hyperspace import dream; "
        "dream.load_state('googlenet', Path(sys.argv[1]))",
        resources / "torch" / "hub" / "checkpoints")
    apps = root / "apps" / "{}.{}.{}".format(*sys.version_info[:3])
    nested = bundle(apps, macapp.PANEL, macapp.NAMES[macapp.PANEL], root)
    bundle(out, macapp.ENGINE, NAME, root)
    # hashes unchecked: a copy's new file times never make Python recompile
    compileall = (python, "-m", "compileall", "-q", "-j", "0",
                  "--invalidation-mode", "unchecked-hash")
    run(*compileall, resources / "app")
    # a dependency's own broken or template files fail there and are no matter
    subprocess.run([str(c) for c in (*compileall, "-qq", root / "lib")], check=False)
    check_self_contained(app)
    for framework in root.rglob("*.framework"):
        repair_framework(framework)
    sign(app, nested)
    return dmg(app, out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__,
                                formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--out", type=Path, default=HERE.parent / "dist",
                   help="the folder to build in, emptied first (default: <repository>/dist)")
    args = p.parse_args(argv)
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("an Apple Silicon Mac is needed")
    if sysconfig.get_config_var("PYTHONFRAMEWORK"):
        raise SystemExit(f"{sys.base_prefix} is a framework Python, which cannot be copied into "
                         "an app: use uv's own (`UV_PYTHON_PREFERENCE=only-managed uv sync`)")
    out = args.out.resolve()
    if out.exists() and not (out / f"{NAME}.app").exists() and any(out.iterdir()):
        raise SystemExit(f"{out} holds other files: it is emptied, so give an empty folder")
    print(build(out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
