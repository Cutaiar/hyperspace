#!/usr/bin/env python3
"""The one migration: a library to the schemas this build reads — every
loadable patch to ``hyperspace.loadable/27``, every patch to the current
``hyperspace.patch``, its shows and older install files to ``hyperspace.install/2``,
and this Mac's ``bindings.json`` to ``hyperspace.bindings/15``.

The app opens only those schemas and refuses an older file in words naming
this tool; every step that lifts an old file lives in `tools/migration/`,
which only this tool imports.

    uv run python tools/migrate_library.py [--library PATH] [--show NAME] [--install NAME]
                                           [--input NAME=DEVICE …] [--apply]
                                           [--force NAME …] [--jobs N] [-v]
    uv run python tools/migrate_library.py --library PATH --to FOLDER [--force NAME …]

**The default is a dry run: nothing is written anywhere but a scratch folder.** ``--apply``
refuses to run while Hyperspace is open on this Mac (it says if it can't tell, and it can
never see the other Mac: quit there first), then, in this order, because of what reads what:

1. **One backup** of the whole library, ``<home>/library-backup-<stamp>/``, never inside it.
2. **The trash is deleted, not converted**: ``<library>/trash`` and
   ``presets-backup-*``.
3. **The retaper,** a no-op after the first (`retaper_plan`); then this Mac's
   ``<home>/bindings.json`` to ``hyperspace.bindings/15`` (`migration.bindings`: kept beside
   itself as ``bindings.json.bak-v<schema>`` first; with no ``bindings.json``, an old
   ``<home>/midi_map.json`` is read into one, and left as it is); then module presets and
   older patches into the current one (`group_plan`, `migration.fragments`).
4. **Every loadable patch to** ``hyperspace.loadable/27``, in place: lifted by
   `migration.loadables.migrate` (the point clouds the patch's own nodes, one per cloud
   device this Mac lists that its scene drew; an old file takes the eye, looks and cuts of
   **the environment's show**: ``--show NAME``, else this Mac's last show, else the library's one
   show; and an analyzer node per analyzer id its rows read, set up as the device list had that
   analyzer, its tuning the installs', `migration.analyzernodes`), then loaded and saved by the app (`hyperspace.headless.resave`), and what the app
   saved is written. Three checks: it loads; it is a fixed point (loaded and saved untouched
   again, the same bytes); and the migrated file and the app's save of it draw the same on
   the golden-frame rig, every output's hash matching. The app no longer draws the old file,
   so nothing here compares against it: run this tool on the build before the one that
   refuses old files to check that. A file that fails a check is not written and stays as
   it is; it is listed at the end, and ``--force NAME`` writes it despite a picture or
   fixed-point difference (never one that doesn't load, or an old file whose section
   "was not read").
5. **Each show to** ``installs/<stem>.json`` (`migration.shows.install_doc`), last of the
   file rewrites, and it opens in the app's reader before its show goes. Each show becomes
   an install; merging by machine would guess. ``startup`` that names no file is cleared
   and said (``mine``'s ``MIGRATED``); bank slots that point at nothing are reported and
   left.
6. **Tidy:** ``.bak-v2-*`` and folders with nothing in them (a Drive ``Icon`` and
   ``.DS_Store`` count as nothing) are deleted, and what an older build left that no build
   reads (`migration.leftovers`): every install file as ``/2`` in today's ids, the retired module
   groups' folders deleted, this Mac's trash under its old folder names, its ``last_show``
   as its ``last_install``.
7. **The analyzers and interfaces out of the shared files**, only when no loadable patch was
   skipped (a second run still finds what it lifts them from): the library's ``devices.json``
   and this Mac's copy lose their ``analyzer`` and ``audio-in`` entries, each install its
   analyzers' tuning and their GRAPH positions, and this Mac's ``<home>/inputs.json`` gains an
   input per ``audio-in`` role the lists held, named by the role, opening the entry's
   ``device`` (``--input NAME=DEVICE`` names another; with no file, the ``in`` a first launch
   makes comes first). Each is copied into ``<home>/machine-backup-<stamp>/`` first. The
   other Mac's home is never written: its own run seeds its inputs, from the copy of the
   device list it kept (`fold_plan`, `migration.analyzernodes`).
8. **The folder move, last of all:** ``presets/`` to ``loadable/``, a rename, so a failure
   before it leaves today's paths.

**What each analyzer was is read before any step rewrites a file** (`migration.analyzernodes.rig_of`):
each analyzer's setup from the library's device list, else this Mac's copy, else a patch's
device members of that id (an id nothing names is a node on ``audio``, said); its tuning from
the installs, where every install that tunes it agrees, else the one ``--install NAME`` names.

**A rig that would merge two analyzers is not run at all**: a device list that already
holds a device of its own as ``analyzer`` while a file still names the old analyzer
(`migration.analyzerids.collision`) is said, and nothing is written.

**This Mac's machine files** come first, each lifted on its own (`migration.machine`):
``config.toml`` (as text, its comments kept), ``hands.json``, and ``surfaces.json`` with
this Mac's copy of it. ``--apply`` copies each into ``<home>/machine-backup-<stamp>/``
before writing it; ``--to`` leaves them alone. With no library there (the Drive
unmounted), this Mac's own files are still lifted, and the run then stops.

A second run does nothing, and makes no backup. A run after an old build saved into the old
folders takes those files as well; the app reads only ``loadable/`` and ``installs/``.

The checks of step 4 run ``--jobs N`` at a time, each in a process of its own (default:
half this Mac's cores; ``--jobs 1`` runs them one by one here). Whatever N, the results and
what is written are the same. While they run, one line counts them; the summary at the end
lists every file not written and why. ``--verbose`` says a line for each file as its check
ends, with its notes, and lets through what the app and the GL driver print as it loads.

``--to FOLDER`` writes each loadable patch that passed into FOLDER under its own file name:
the library is read, never written, and no backup is made.

The library is ``--library``, else the config's ``[library] path``, else the machine home.
Exit status: 0 when every file is (or would be) migrated or already was, 1 when any was (or
would be) skipped or left, 2 when there is no library, ``--show`` names no show, the app is
open on this Mac, or two analyzers would merge.
"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.migration import NOTHING_FILES  # what makes no folder worth keeping

LOADABLE = "loadable"
OLD_LOADABLE = "presets"
PROJECTS = "projects"
INSTALLS = "installs"
SHOW_SUFFIX = ".hyp.json"
BACKUP_PREFIX = "library-backup-"
NEWEST = "hyperspace.loadable/27"
NEW = "/" + NEWEST.rpartition("/")[2]     # how the words say it ("/17")
OLD_BACKUPS = "presets-backup-"           # a hand-made copy, deleted with the trash
TRASH = "trash"
# (OLD_LOADABLE too: a folder made under presets/ and left empty moves with it)
KEPT_FOLDERS = {"media", "media-cache", "weights", "trash", LOADABLE, OLD_LOADABLE, INSTALLS,
                "patches"}
# what a load note says of a graph section the build refused (loadable.py:
# `GraphSection.read`, `UNWIRED_SAID`)
NOT_READ = "not read — black"


@dataclass
class Result:
    """What one loadable patch's checks found."""

    file: str                       # the file's path under presets/ (party/trip.json), kept
    name: str = ""                  # the loadable patch's own name
    old: str = "?"                  # its schema as found
    new: str = ""                   # the schema it saves as
    notes: list[str] = field(default_factory=list)
    error: str = ""                 # it does not load (nothing to write)
    fixed: bool = False             # the newest re-saves as itself
    picture: str = ""               # the round trip: "same", "differs (k of n outputs)", or why not drawn
    unchanged: bool = False         # the save is the file's own bytes
    data: bytes = b""               # what a write puts there

    @property
    def ok(self) -> bool:
        return not self.error and self.fixed and self.picture == "same"


def machine_home() -> Path:
    """The machine's home (`$HYPERSPACE_HOME`, else ~/Hyperspace), read
    before anything that points HYPERSPACE_HOME at a scratch folder."""
    from hyperspace import library
    return Path(library.home())


def configured_library(home: Path) -> Path:
    """The config's ``[library] path`` (home/config.toml, an older form read as it is
    lifted), else `home`. A config.toml that won't parse raises LookupError: the run
    never falls back to the home then."""
    from hyperspace import config
    from tools.migration import machine
    cfg_path = home / config.FILE
    if cfg_path.is_file():
        cfg = machine.read_config(cfg_path)
        if cfg.get("error"):
            raise LookupError(f"{cfg_path} does not read ({cfg['error']}): fix it, or give "
                              "--library FOLDER")
        lp = cfg.get("library", {}).get("path", "")
        if lp:
            return Path(lp)
    return home


def cloud_roles_of(library: Path, home: Path, planned: bytes | None = None
                   ) -> tuple[str, ...]:
    """The cloud devices' roles this Mac draws, in list order — the
    shared device list's (``<library>/devices.json``, `devicelist`), checked as
    the app checks it (`config.listed_devices`: roles trimmed, a duplicate or a
    bad entry dropped), and authoritative once it reads, even empty; only with
    no list that reads, the config's ``[[devices]]`` seed (checked by
    `config.load`) — the kinds `graph.CLOUD_DEVICES` (a cloud, a Kinect): what a
    loadable patch from before ``/13`` drew a point cloud for in its scene
    (`graphmigrate.thirteen`). None found is none. `planned`: the device list
    this run would write there and hasn't (a dry run's seed), read in its place."""
    from hyperspace import config, devicelist
    from hyperspace.graph import CLOUD_DEVICES
    from tools.migration import machine
    entries: list[dict] | None = None
    listed = library / "devices.json"
    if planned is not None or listed.is_file():
        try:
            raw, _ = devicelist._parse(planned if planned is not None else listed.read_bytes())
            entries = config.listed_devices(raw, home)[0]
        except (OSError, ValueError):
            entries = None
    if entries is None:
        entries = (config.devices(machine.read_config(home / config.FILE))
                   if (home / config.FILE).is_file() else [])
    return tuple(str(e["role"]) for e in entries
                 if e.get("kind") in CLOUD_DEVICES and e.get("role"))


def loadable_files(library: Path) -> list[Path]:
    """The library's loadable patches: ``loadable/`` and ``presets/`` every folder down, as
    the library lists them (`library._walk`: hidden folders skipped, never
    through a link): a dot-file (a write's temp file), a backup (``.bak-``) and anything in
    ``trash/`` left out."""
    from hyperspace.library import _walk

    out: list[Path] = []
    for name in (LOADABLE, OLD_LOADABLE):
        folder = library / name
        if folder.is_dir():
            out += [p for p in _walk(folder)
                    if p.is_file() and not p.name.startswith(".") and ".bak-" not in p.name]
    return out


def under_folder(library: Path, path: Path) -> str:
    """`path` under whichever of the two folders holds it (``party/trip.json``)."""
    for name in (LOADABLE, OLD_LOADABLE):
        if path.is_relative_to(library / name):
            return path.relative_to(library / name).as_posix()
    return path.name


def app_running() -> tuple[bool | None, str]:
    """Is Hyperspace open on this Mac? (True, False, or None when it can't tell), in words.
    The other Mac is never seen: that one is a person's to quit."""
    try:
        out = subprocess.run(["ps", "-axo", "pid=,command="], capture_output=True, text=True,
                             timeout=10, check=True).stdout
    except (OSError, subprocess.SubprocessError) as e:
        return None, f"can't tell whether Hyperspace is open on this Mac ({e}): make sure it isn't"
    for row in out.splitlines():
        # the app names its own process (`app.run`); the other forms are its
        # command line in the moment before it has
        named = row.split(None, 1)[1:] == ["Hyperspace"]
        if named or "bin/hyperspace" in row or "-m hyperspace" in row or "hyperspace.app" in row:
            return True, f"Hyperspace is open on this Mac: {row.strip()[:100]}"
    return False, "Hyperspace is not open on this Mac (the other Mac can't be seen from here)"


def show_files(library: Path) -> list[Path]:
    """The library's shows: ``projects/*.hyp.json``, a dot-file and a backup
    left out."""
    folder = library / PROJECTS
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.glob(f"*{SHOW_SUFFIX}")
                  if p.is_file() and not p.name.startswith(".") and ".bak-" not in p.name)


def _read(path: Path) -> dict | None:
    try:
        doc = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def environment_show(library: Path, home: Path, name: str | None = None
             ) -> tuple[Path | None, object | None, str]:
    """The show whose eye and look the old loadable patches take: `name` (a
    file stem), else this Mac's last show if the library holds it, else the
    library's only show — (its path or None, what it hands an old patch
    (`migration.loadables.Show`, None for no show), a line saying which).
    A show that no longer holds the eye or the look (saved by an older build
    before the migration ran) gives what its ``.bak-v2-eye`` /
    ``.bak-v2-look`` kept. Raises LookupError for a `name` the library has
    no show of."""
    from hyperspace.library import LAST_INSTALL
    from tools.migration import shows as S
    from tools.migration.leftovers import LAST_SHOW

    shows = {p.name[: -len(SHOW_SUFFIX)]: p for p in show_files(library)}
    if name is not None:
        if name not in shows:
            raise LookupError(f"no show {name!r} under {library / PROJECTS}")
        path, how = shows[name], "--show"
    else:
        last = ""
        for file in (LAST_INSTALL, LAST_SHOW):
            try:
                last = last or (home / file).read_text().strip()
            except OSError:
                pass
        if last in shows:
            path, how = shows[last], "this Mac's last show"
        elif len(shows) == 1:
            path, how = next(iter(shows.values())), "the library's one show"
        else:
            why = "no show in the library" if not shows else (
                f"{len(shows)} shows and none is this Mac's last: name one with --show")
            return None, None, (f"show: none ({why}) — every loadable patch takes the build's "
                                "default eye, hands' and clouds' looks, and no bus cut")
    doc = _read(path)
    own_eye, _ = S.show_eye(doc)
    own_look, own_cuts = S.show_look(doc)
    show = S.show_of(doc, path)
    if show.eye and not own_eye:
        how += f", its eye from a backup of {path.name}"
    if (show.look or show.cuts.cut) and not (own_look or own_cuts.cut):
        how += f", its look from a backup of {path.name}"
    session = {**show.look, **show.eye}
    said = (", ".join(f"{k} {v:.4g}" for k, v in sorted(session.items())) if session
            else "no eye nor look (the build's defaults)")
    cut = show.cuts.to_json().get("cut", []) if show.cuts.cut else []
    said += (f"; {len(cut)} bus cut(s) into every loadable patch: "
             + ", ".join(f"{c['from']} → {c['to']}" for c in cut) if cut else "; no bus cut")
    return path, show, f"show: {path.name[: -len(SHOW_SUFFIX)]} ({how}) — {said}"


def _owed(path: Path) -> bool:
    """Whether loadable patch file `path` has migration to do: an older
    schema, or a current one that still names a retired word
    (`migration.loadables.migrate` changes it). One that does not read is
    owed too: its check says why."""
    from tools.migration import loadables

    doc = _read(path)
    if doc is None or doc.get("schema") != NEWEST:
        return True
    try:
        return loadables.migrate(doc).doc is not doc
    except (ValueError, KeyError, TypeError, AttributeError):
        return True


def _unknown_line(ids: list[str]) -> str:
    """The load's line for ids nothing has, as `LoadedPatch.load_doc` words it."""
    return f"{len(ids)} unknown id(s): " + ", ".join(ids[:4]) + ("…" if len(ids) > 4 else "")


def check(path: Path, library: Path, scratch: Path, *, picture=None,
          show=None, file: str | None = None, clouds: tuple[str, ...] = (),
          analyzers=None) -> Result:
    """Migrate, load, save, re-save and draw loadable patch file `path`.
    The old file is lifted to ``/17`` by the migration (`migration.loadables`,
    the environment's show `show` handing it its eye and look, `clouds` this Mac's
    cloud devices' roles, `analyzers` what its analyzer nodes are made of,
    `migration.analyzernodes.Rig`); the app then loads that and saves it, and what it
    saved is what a write puts there. Checked: it loads; it is a fixed point
    (loaded and saved untouched again, the same bytes); and the migrated file
    and the app's save of it draw the same (`picture`: the golden rig's,
    `golden_frames.picture`; a test may hand its own). An old file whose
    section the app did not read is an error: never written (`NOT_READ`).
    `file` is what the result calls it — its path under ``presets/``
    (``party/trip.json``), else its file name."""
    from hyperspace import headless, loadable
    from hyperspace.library import LibraryError
    from tools.migration import graphmigrate, loadables

    res = Result(file or path.name)
    original = path.read_bytes()
    try:
        doc = json.loads(original)
        res.old = str(doc.get("schema") or "?")
    except (ValueError, AttributeError) as e:
        res.error = f"not JSON: {e}"
        return res
    try:
        got = loadables.migrate(doc, show=show, clouds=clouds, analyzers=analyzers)
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        res.error = f"does not migrate: {e}"
        return res
    lifted = scratch / "lifted" / path.name
    lifted.parent.mkdir(parents=True, exist_ok=True)
    lifted.write_bytes(original if got.doc is doc else loadable.dumps(got.doc).encode())
    try:
        data, notes, name, unknown = headless.resave(lifted, scratch / "once", library=library)
    except (LibraryError, ValueError, KeyError, TypeError, OSError, RuntimeError) as e:
        res.error = f"does not load: {e}"
        return res
    # (an id the show handed on for a node this patch does not declare —
    # another patch's `ghost.2.*` — is the show's leftover, not the patch's)
    left = [k for k in unknown if k not in got.from_show]
    notes = [n for n in notes if not re.match(r"\d+ unknown id\(s\): ", n)]
    if left:
        notes.append(_unknown_line(left))
    res.data, res.notes, res.name = data, [*got.notes, *notes], name
    version = graphmigrate.schema_version(doc)
    if (version is None or version < graphmigrate.SEVEN) and any(NOT_READ in n for n in notes):
        res.error = ("its graph section was not read by this build (black) — writing its newest "
                     "would lose the migration for good")
        return res
    res.new = str(json.loads(data).get("schema"))
    res.unchanged = data == original
    nine = scratch / "nine" / path.name
    nine.parent.mkdir(parents=True, exist_ok=True)
    nine.write_bytes(data)
    try:
        again, _, _, _ = headless.resave(nine, scratch / "twice", library=library)
        res.fixed = again == data
    except (LibraryError, ValueError, KeyError, TypeError, OSError, RuntimeError) as e:
        res.fixed = False
        res.notes = [*res.notes, f"its {NEW} does not load: {e}"]
    if picture is None:
        picture = _golden_picture()
    try:
        before, _ = picture(lifted, library=library)
        after, _ = picture(nine, library=library)
    except Exception as e:  # noqa: BLE001 — a loadable patch the rig cannot draw is a skip, said
        res.picture = f"not drawn: {type(e).__name__}: {e}"
        return res
    moved = sum(1 for a, b in zip(before, after) if a != b) + abs(len(before) - len(after))
    res.picture = "same" if moved == 0 else f"differs ({moved} of {len(before)} outputs)"
    return res


def default_jobs() -> int:
    """How many checks run at once by default: half this Mac's cores. Each
    worker holds a whole app and the golden rig, so every core would
    crowd the memory and the GPU."""
    return max(1, (os.cpu_count() or 2) // 2)


def _check_one(path: Path, library: Path, scratch: Path, show, file: str,
               clouds: tuple[str, ...], analyzers) -> Result:
    """`check` as a worker process runs it, drawing on the golden rig."""
    return check(path, library, scratch, show=show, file=file, clouds=clouds,
                 analyzers=analyzers)


def _silence() -> None:
    """Points this process's file descriptors 1 and 2 at /dev/null: what a
    load says goes into its result's notes, and the GL driver writes its
    own lines past Python's streams."""
    sys.stdout.flush()
    sys.stderr.flush()
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.dup2(null, 2)
    os.close(null)


@contextlib.contextmanager
def _silenced(on: bool):
    """`_silence` for the block, and Python's own streams with it (a caller's
    may not be descriptors 1 and 2): all given back after it."""
    if not on:
        yield
        return
    kept = os.dup(1), os.dup(2)
    try:
        _silence()
        with open(os.devnull, "w") as null, contextlib.redirect_stdout(null), \
                contextlib.redirect_stderr(null):
            yield
    finally:
        sys.stdout.flush()
        sys.stderr.flush()
        os.dup2(kept[0], 1)
        os.dup2(kept[1], 2)
        os.close(kept[0])
        os.close(kept[1])


class Progress:
    """The one line a quiet run says while it checks: how many of `total`
    are done and how many failed, rewritten in place on a terminal and
    said once at the end anywhere else."""

    def __init__(self, total: int, out=None):
        self.total, self.done, self.failed = total, 0, 0
        self.out = out if out is not None else sys.stdout
        self.live = self.out.isatty()

    def words(self) -> str:
        failed = f", {self.failed} failed" if self.failed else ""
        return f"checked {self.done} of {self.total} loadable patches{failed}"

    def __call__(self, r: Result) -> None:
        self.done += 1
        self.failed += not r.ok
        if self.live:
            self.out.write("\r\x1b[K" + self.words() + " so far")
            self.out.flush()

    def end(self) -> None:
        self.out.write(("\r\x1b[K" if self.live else "") + self.words() + "\n")
        self.out.flush()


def check_all(files: list[Path], library: Path, read_from: Path, scratch: Path, *,
              picture=None, show=None, clouds: tuple[str, ...] = (), analyzers=None,
              jobs: int = 1,
              said=lambda r: None, quiet: bool = False) -> list[Result]:
    """`check` for every loadable patch in `files` (under `library`, the loads
    reading `read_from`), each in its own folder under `scratch`: the
    results in the order of `files`, `said` called with each as it ends.

    With `jobs` above 1 the checks run in that many processes, started with
    ``spawn``: `headless.resave` points ``HYPERSPACE_HOME`` at its scratch
    while it loads and the golden rig's GL context is the process's own, so
    two checks never share a process. A `picture` of the caller's own is not
    sent to a worker: the checks then run here, one by one. A check whose
    worker died is an error (nothing written), naming why. `quiet`: what the
    checks print themselves (the app's warnings, the GL driver's log) goes
    to /dev/null; the results keep the load's notes."""
    def job(k: int, path: Path) -> tuple:
        return (path, read_from, scratch / str(k), show, under_folder(library, path), clouds,
                analyzers)

    if jobs <= 1 or picture is not None or len(files) <= 1:
        out = []
        for k, path in enumerate(files):
            p, lib, where, sh, file, cl, an = job(k, path)
            with _silenced(quiet):
                r = check(p, lib, where, picture=picture, show=sh, file=file, clouds=cl,
                          analyzers=an)
            said(r)
            out.append(r)
        return out
    import multiprocessing
    from concurrent.futures import ProcessPoolExecutor, as_completed

    # (by its package name: a worker imports it so whether this module runs
    # as a script or was loaded from its file under another name)
    from tools.migrate_library import _check_one

    out: list[Result | None] = [None] * len(files)
    with ProcessPoolExecutor(max_workers=min(jobs, len(files)),
                             mp_context=multiprocessing.get_context("spawn"),
                             initializer=_silence if quiet else None) as pool:
        running = {pool.submit(_check_one, *job(k, path)): k for k, path in enumerate(files)}
        for done in as_completed(running):
            k = running[done]
            try:
                r = done.result()
            except Exception as e:  # noqa: BLE001 — a worker that died is that file's error, said
                r = Result(under_folder(library, files[k]),
                           error=f"its check did not finish: {type(e).__name__}: {e}")
            said(r)
            out[k] = r
    return [r for r in out if r is not None]


def _golden_picture():
    """tools/golden_frames.py's `picture` (imported late: the module points
    HYPERSPACE_HOME at a scratch folder unless one is set)."""
    sys.path.insert(0, str(ROOT / "tools"))
    import golden_frames

    def draw(path: Path, *, library: Path | None = None):
        # (prefixed: never a fixture's slug, which the rig draws its own way;
        # the windows as the rig ships, and a `/10` is drawn as it is wired)
        return golden_frames.picture(path, slug=f"lib-{_slug(path.stem)}", library=library,
                                     states=golden_frames.SHIPPED)
    return draw


def _slug(stem: str) -> str:
    from hyperspace.library import slug
    return slug(stem)


def _retaper_tool():
    """tools/retaper_routes.py as a module (it imports this one as
    `migrate_library` for the home, the file list, the backup and the write)."""
    if "retaper_routes" in sys.modules:
        return sys.modules["retaper_routes"]
    sys.modules.setdefault("migrate_library", sys.modules[__name__])
    spec = importlib.util.spec_from_file_location("retaper_routes",
                                                  ROOT / "tools" / "retaper_routes.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["retaper_routes"] = mod
    spec.loader.exec_module(mod)
    return mod


def retaper_plan(library: Path, home: Path) -> list[tuple[Path, object]]:
    """What the retaper would write first (one bump moves
    everything): every patch and this Mac's bindings.json
    still without the taper marker, each with its `retaper_routes.Change`.
    The loadable patches are retapered by their own resave."""
    from hyperspace import routing
    from hyperspace.fx import FxState

    rt = _retaper_tool()
    files = FxState().files
    out = [(p, rt.plan(p, files, kind="patch")) for p in rt.json_files(library / rt.PATCHES)]
    # (no desk templates — a `desk/` folder left over is never read,
    # never rewritten)
    # (a bindings.json the bindings step lifts is left to it: that step measures
    # its depths along the tapers, `migration.bindings.migrate`)
    from tools.migration import bindings as table_tool
    table = home / routing.FILE
    if table.is_file() and not table_tool.owed(_read(table)):
        out.append((table, rt.plan(table, files, kind="bindings")))
    return [(p, c) for p, c in out if c.changed]


def retaper_write(todo) -> list[str]:
    """Write `retaper_plan`'s documents (after the library's backup): the
    bindings table kept beside itself first, as the retaper keeps it."""
    from tools.migration.bindings import backup as bindings_backup
    said = []
    for path, c in todo:
        if c.kind == "bindings":
            schema = str(json.loads(path.read_text()).get("schema", "")).rpartition("/")[2] or "0"
            if bindings_backup(path, schema) is None:
                said.append(f"{path.name}: not retapered — no backup could be made")
                continue
        write(path, c.text.encode())
    return said


def shared_retapers(library: Path, todo) -> bool:
    """Whether `retaper_plan` would rewrite a document a loadable patch's load reads
    beside it (`headless.SHARED_FOLDERS`, the module presets — none today:
    the retaper rewrites patches and `bindings.json`, never desk
    templates) — else the library itself is what every loadable patch is
    computed against."""
    from hyperspace.headless import SHARED_FOLDERS
    for path, _c in todo:
        try:
            rel = path.relative_to(library)
        except ValueError:
            continue
        # (`patches/` is shared for its groups' folders — a module
        # group's patches; a top-level patch is spawned, never read by a load)
        if len(rel.parts) > 2 and rel.parts[0] in SHARED_FOLDERS:
            return True
    return False


def retapered_copy(library: Path, todo, dest: Path) -> Path:
    """The folders copied beside a loadable patch for its load (`headless.SHARED_FOLDERS`:
    the module presets) copied to `dest`, each document
    of `retaper_plan`'s that lives there written as the retaper writes it —
    what a dry run or --to computes every loadable patch's /10 against, so it is what
    --apply (which retapers the library itself first) writes."""
    from hyperspace.headless import SHARED_FOLDERS
    for folder in SHARED_FOLDERS:
        if (library / folder).is_dir():
            shutil.copytree(library / folder, dest / folder,
                            ignore=shutil.ignore_patterns(".*", "Icon*"))
    for path, c in todo:
        try:
            rel = path.relative_to(library)
        except ValueError:                    # (the machine's bindings.json)
            continue
        if rel.parts[0] in SHARED_FOLDERS:
            (dest / rel).write_text(c.text)
    dest.mkdir(parents=True, exist_ok=True)
    return dest


@dataclass
class InstallMove:
    """One show on its way to an install file."""

    src: Path
    dest: Path
    data: bytes
    said: list[str] = field(default_factory=list)


def install_plan(library: Path) -> tuple[list[InstallMove], list[str]]:
    """Every show (and an install file a Mac saved into ``projects/``) as its
    ``installs/<stem>.json`` (`library.install_doc`), each read back through the new reader;
    a bare name of a patch in a folder of ``presets/`` written as its one ``folder/NAME``
    (one it could be several of reported and left); ``startup`` naming no file cleared,
    bank slots naming nothing reported. Returns (the
    moves, words for what is left: a file that won't read, a place already holding others)."""
    from hyperspace.library import (
        LOADABLE as GROUP,
    )
    from hyperspace.library import (
        Library,
        LibraryError,
        _json_text,
        fold,
        split_name,
    )
    from tools.migration.analyzerids import band_layouts
    from tools.migration.shows import install_doc

    todo: list[InstallMove] = []
    left: list[str] = []
    shows = show_files(library)
    if not shows:
        return todo, left
    # (a `Library` makes its `installs/`: a plan leaves none it made behind)
    layouts = band_layouts(library)
    made = not (library / INSTALLS).exists()
    with tempfile.TemporaryDirectory(prefix="hyperspace-names-") as machine:
        names = Library(library, machine=Path(machine), period=0.0)
        # the loadable patches still in `presets/` are `loadable/`'s by the end of the
        # run (`folder_move`): a name is checked against both, the old folder read
        # through a scratch root whose `loadable` is it
        moved = None
        if (library / OLD_LOADABLE).is_dir():
            root = Path(machine) / "moved"
            root.mkdir()
            (root / LOADABLE).symlink_to((library / OLD_LOADABLE).resolve(),
                                         target_is_directory=True)
            moved = Library(root, machine=Path(machine), period=0.0)

        def found(n: str) -> bool:
            return (names.path_of(GROUP, n, loose=True) is not None
                    or (moved is not None and moved.path_of(GROUP, n, loose=True) is not None))

        # the old layout named a patch in a folder of `presets/` by its leaf alone; after
        # the move it is `folder/NAME`. A bare name that is no file takes the one
        # folder-qualified name whose leaf it is (`by_leaf`); none, or several, is left
        by_leaf: dict[str | None, list[str]] = {}
        for listed in (moved.list(GROUP) if moved is not None else []):
            folder, leaf = split_name(listed)
            if folder:
                by_leaf.setdefault(fold(leaf), []).append(listed)

        # the names `loadable/` lists, folded: a name that is one of them is that
        # patch, whatever a file key of `presets/` would also match
        current = {fold(x) for x in names.list(GROUP)}

        def blocked(n: str) -> str | None:
            """Why `n` would name another patch after the run: it is no name
            `loadable/` lists (`current`), and the patch of `presets/` it names has a place in
            `loadable/` that `folder_move` cannot move it to — another file there, or
            a folder, or one that cannot be read to compare (so `n` would open
            something else). None when it lands, or names no patch of `presets/`."""
            if moved is None or fold(n) in current:
                return None
            got = moved.path_of(GROUP, n) or moved.path_of(GROUP, n, loose=True)
            if got is None:
                return None
            rel = got.relative_to(Path(machine) / "moved" / LOADABLE).as_posix()
            src, dest = library / OLD_LOADABLE / rel, library / LOADABLE / rel
            head = f"{OLD_LOADABLE}/{rel} cannot move: {LOADABLE}/{rel}"
            if dest.is_dir():
                return f"{head} is a folder"
            try:
                if dest.exists() and dest.read_bytes() != src.read_bytes():
                    return f"{head} is another patch"
            except OSError as e:
                return f"{head} could not be compared ({e})"
            return None

        def lift(n: str, where: str, said: list[str]) -> str:
            """`n` as the run leaves it: itself when it names a file (or has a
            folder of its own), else its one folder-qualified name, said."""
            if found(n) or "/" in n:
                return n
            hits = by_leaf.get(fold(n), [])
            if len(hits) == 1:
                said.append(f"its {where} {n!r} is {hits[0]!r} now (the folder it is in)")
                return hits[0]
            if len(hits) > 1:
                said.append(f"its {where} {n!r} could be any of {', '.join(hits)}: left as it is")
            return n
        for path in shows:
            doc = _read(path)
            if doc is None:
                left.append(f"{path.name}: does not read — left as it is")
                continue
            try:
                new = install_doc(doc, layouts)
            except (LibraryError, ValueError, TypeError) as e:
                left.append(f"{path.name}: {e} — left as it is")
                continue
            said: list[str] = []
            if new.get("startup"):
                new["startup"] = lift(new["startup"], "startup", said)
            new["bank"] = [lift(n, f"slot {k + 1}", said) if n else n
                           for k, n in enumerate(new.get("bank") or [])]
            # a name that would land on another patch: the show is left for a run after the clash is resolved
            clash = sorted({why for n in [new.get("startup"), *new["bank"]] if n
                            for why in [blocked(n)] if why})
            if clash:
                left.append(f"{path.name}: {'; '.join(clash)} — the show is left as it is; "
                            "move or rename one of them, then run again")
                continue
            start = new.get("startup")
            if start and not found(start) and not by_leaf.get(fold(start)):
                said.append(f"its startup {start!r} names no file: cleared")
                new["startup"] = None
            empty = [str(k + 1) for k, n in enumerate(new.get("bank") or [])
                     if n and not found(n) and not by_leaf.get(fold(n))]
            if empty:
                said.append(f"bank slots naming nothing, left as they are: {', '.join(empty)}")
            if not new.get("tuning"):
                said.append("it holds no tuning: opening it changes none")
            stem = path.name.removesuffix(SHOW_SUFFIX)
            dest = library / INSTALLS / f"{stem}.json"
            data = _json_text(new).encode()
            if dest.exists() and dest.read_bytes() != data:
                left.append(f"{path.name}: installs/{dest.name} holds another file — left as it is")
                continue
            # it opens in the new reader, before its show goes
            try:
                names.install._take(json.loads(data), dest, dest.name)
            except (LibraryError, ValueError, TypeError) as e:
                left.append(f"{path.name}: its install file does not open ({e}) — left as it is")
                continue
            todo.append(InstallMove(path, dest, data, said))
    if made and (library / INSTALLS).is_dir() and not any((library / INSTALLS).iterdir()):
        (library / INSTALLS).rmdir()
    return todo, left


def install_docs(library: Path) -> list[tuple[str, dict]]:
    """The library's install files, (stem, document), by name; one that does not read left out."""
    folder = library / INSTALLS
    out = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else ():
        if not path.name.startswith(".") and ".bak-" not in path.name:
            doc = _read(path)
            if doc is not None:
                out.append((path.stem, doc))
    return out


def fold_plan(library: Path, home: Path, interfaces: dict[str, str], roles: set[str],
              given: dict[str, str], rig) -> tuple[list, list[str]]:
    """What the analyzer step writes once every loadable patch holds its own
    analyzer nodes (`migration.analyzernodes`), as `migration.machine.Lift`s:
    the library's device list and this Mac's copy without their analyzers
    and interfaces, each install without its analyzers' tuning and positions
    (`roles`: the analyzer and interface devices the lists held), and this
    Mac's ``inputs.json`` with an input per interface (`interfaces`: role →
    device; `given`, ``--input``, over it). Never the other Mac's home.
    Returns (the lifts, a line each, and a line per source an analyzer
    listens to that is neither the engine's nor an input here)."""
    from hyperspace import audio, devicelist, inputs
    from hyperspace.library import _json_text
    from tools.migration import analyzernodes as N
    from tools.migration.machine import Lift

    lifts: list[Lift] = []
    said: list[str] = []

    def lift(path: Path, where: str, new_doc, text, words: str) -> None:
        old = path.read_bytes() if path.is_file() else b""
        new = text(new_doc).encode()
        if new != old:
            lifts.append(Lift(path, old, new, where, [words]))
            said.append(f"write {path.name} ({where}): {words}")

    for path, where in ((library / devicelist.FILE, "library"), (home / devicelist.COPY, "home")):
        doc = _read(path)
        out = N.device_list(doc)
        if doc is not None and out is not doc:
            gone = [str(e.get("role")) for e in N._entries(doc) if N.retired(e)]
            lift(path, where, out, lambda d: json.dumps(d, indent=2, default=str) + "\n",
                 f"without the analyzers and interfaces {', '.join(gone)}")
    for stem, doc in install_docs(library):
        out = N.install(doc, roles)
        if out is not doc:
            n = sum(1 for k in (doc.get("tuning") or {}) if N.analyzer_param(k))
            at = sum(1 for k in (doc.get("layout") or {}) if k in {f"device:{r}" for r in roles})
            lift(library / INSTALLS / f"{stem}.json", "library", out, _json_text,
                 f"without its analyzers' tuning ({n} value(s), folded into the loadable "
                 f"patches) and {at} analyzer or interface position(s)")
    wanted = {**interfaces, **given}
    path = home / inputs.FILE
    doc = _read(path) if path.is_file() else None
    unread = path.is_file() and doc is None
    seed = None if path.is_file() else (inputs.SEED, audio.default_input() or "")
    new, words = (None, []) if unread else N.inputs(doc, wanted, seed)
    if unread:
        said.append(f"{path} does not read: left as it is; add the inputs on the AUDIO page")
    elif new is not None:
        lift(path, "home", new, lambda d: json.dumps(d, indent=2) + "\n", "; ".join(words))
    else:
        said += words
    held = (new or doc or {}).get("inputs") if not unread else None
    have = set(held) if isinstance(held, dict) else set()
    sources = {e["source"] for e in rig.entries.values()} | {
        e.get("source") for p in N.patch_files(library)
        for e in ((_read(p) or {}).get(N.DEVICES_KEY) or ()) if isinstance(e, dict)
        and e.get("kind") == N.ANALYZER_KIND}
    for name in sorted(s for s in sources if isinstance(s, str) and s
                       and s not in audio.INTERNAL_SOURCES and s not in have):
        said.append(f"input {name}: an analyzer listens to it and this Mac has no input of "
                    f"that name — add it on AUDIO ▸ inputs, or run with --input {name}=DEVICE")
    return lifts, said


def install_write(todo: list[InstallMove]) -> list[str]:
    """Write `install_plan`'s files, each show removed only after (the backup holds it)."""
    said = []
    for m in todo:
        try:
            m.dest.parent.mkdir(parents=True, exist_ok=True)
            write(m.dest, m.data)
            m.src.unlink()
        except OSError as e:
            said.append(f"{m.src.name}: not moved — {e}")
    return said


def _nothing_in(folder: Path) -> bool:
    """Does `folder` hold nothing a person put there, every folder down?"""
    try:
        return all((p.name in NOTHING_FILES) or (p.is_dir() and not p.is_symlink() and _nothing_in(p))
                   for p in folder.iterdir())
    except OSError:
        return False


def is_home(library: Path, home: Path) -> bool:
    """The library is this Mac's home: its `trash/` and its ``.bak-`` files are the Mac's."""
    try:
        return library.resolve() == home.resolve()
    except OSError:
        return False


def trash_plan(library: Path, home: Path) -> list[Path]:
    """What goes first, after the backup: the library's trash and the
    hand-made ``presets-backup-*``; deleted, never converted. A library that is the Mac's own
    home keeps its trash: that one is the Mac's."""
    if not library.is_dir():
        return []
    return [d for d in sorted(library.iterdir()) if d.is_dir() and not d.is_symlink()
            and ((d.name == TRASH and not is_home(library, home))
                 or d.name.startswith(OLD_BACKUPS))]


def tidy_plan(library: Path) -> list[Path]:
    """What the run deletes at the end (§7a): every ``.bak-v2-*`` the shows, installs
    and loadable patches kept. Empty folders: `empty_folders`."""
    out: list[Path] = []
    for name in (PROJECTS, INSTALLS, OLD_LOADABLE, LOADABLE, "patches"):
        if (library / name).is_dir():
            out += [p for p in sorted((library / name).rglob("*.bak-v2-*")) if p.is_file()]
    return out


def empty_folders(library: Path) -> list[Path]:
    """Folders with nothing in them, the deepest first; those of `KEPT_FOLDERS` are kept."""
    out = []
    for d in sorted((p for p in library.rglob("*") if p.is_dir() and not p.is_symlink()),
                    key=lambda p: len(p.parts), reverse=True):
        if not (set(d.relative_to(library).parts) & KEPT_FOLDERS) and _nothing_in(d):
            out.append(d)
    return out


def delete(todo: list[Path]) -> list[str]:
    """Delete each file or folder; what can't go is said."""
    said = []
    for path in todo:
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as e:
            said.append(f"{path.name}: not deleted — {e}")
    return said


def folder_move(library: Path) -> list[str]:
    """``presets/`` to ``loadable/``: a rename when there's no ``loadable/``. When there is,
    an old build saved into the old folder: file by file, never over one, what can't move
    said and left."""
    old, new = library / OLD_LOADABLE, library / LOADABLE
    if not old.is_dir():
        return []
    if not new.exists():
        old.rename(new)
        return []
    said = []
    for path in loadable_files(library):
        if not path.is_relative_to(old):
            continue
        dest = new / path.relative_to(old)
        if dest.exists():
            said.append(f"presets/{path.relative_to(old)}: loadable/ holds a file of that name "
                        "— left as it is")
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        path.rename(dest)
    if not said and _nothing_in(old):
        shutil.rmtree(old)
    return said


# the folders in a library root that hold no module presets — the
# document kinds', the shows', the trash, the old routing loadable patches
NOT_MODULES = (LOADABLE, OLD_LOADABLE, PROJECTS, INSTALLS, "patches", "playlists", "trash",
               "bindings", "media", "venues", "Docs")


def group_plan(library: Path) -> tuple[list[tuple[Path, Path, bytes]], list[str]]:
    """What moves to the patch's one shape — every
    module preset (``<library>/<group>/*.json``, ``hyperspace.preset/1``,
    one group's values) as a patch of that group,
    ``<library>/patches/<group>/<file>`` (the current ``hyperspace.patch``,
    a ``group`` key: `migration.fragments.forward`), and every older patch
    under ``<library>/patches/`` and its group folders as the current one,
    in place. A group patch's values that another group holds today move
    into a patch of that group of the same name (`migration.fragments.split`,
    ``<library>/patches/<that group>/<file>``: a view patch's faces pattern
    values, an fx patch's faces map, a view or cloud patch's copies; a name
    that group already holds is not
    written over: the patch takes the next free name, said).
    Returns ((from, to, the
    bytes) — a file it makes from where it comes from, `Made` —, the words for what is left: a file that will not read, a
    retired group's (`migration.shows.RETIRED_GROUPS`: deleted, `migration.leftovers`),
    a destination already holding other bytes). A dot-file and a backup are
    left out, as everywhere."""
    from hyperspace import patches
    from hyperspace.library import _json_text
    from tools.migration import fragments
    from tools.migration.shows import RETIRED_GROUPS
    todo: list[tuple[Path, Path, bytes]] = []
    said: list[str] = []
    if not library.is_dir():
        return todo, said

    files = _retaper_tool().json_files          # (review fix 4: the one file list)
    for folder in sorted(d for d in library.iterdir() if d.is_dir()):
        if folder.name in NOT_MODULES or folder.name.startswith((".", BACKUP_PREFIX, OLD_BACKUPS)):
            continue
        for path in files(folder):
            doc = _read(path)
            if doc is None or doc.get("schema") != "hyperspace.preset/1":
                said.append(f"{folder.name}/{path.name}: not a module preset — left as it is")
                continue
            if folder.name in RETIRED_GROUPS:
                said.append(f"{folder.name}/{path.name}: a retired group's — deleted")
                continue
            doc.setdefault(patches.GROUP_KEY, folder.name)
            lifted: list[str] = []
            try:
                new, moved = fragments.split(doc, notes=lifted)
            except ValueError as e:
                said.append(f"{folder.name}/{path.name}: {e} — left as it is")
                continue
            said += [f"{folder.name}/{path.name}: {n}" for n in lifted]
            for other in moved:
                _companion(library, path, folder.name, other, todo, said)
            # (under its group as named today: `cameraids.GROUPS`)
            group = _renamed_group(folder.name, new.get(patches.GROUP_KEY))
            try:
                dest = _group_folder(library, group) / path.name
            except ValueError as e:
                said.append(f"{folder.name}/{path.name}: {e} — left as it is")
                continue
            data = _json_text(new).encode()
            if not _takes(dest, data, todo):
                said.append(f"{folder.name}/{path.name}: patches/{group}/{path.name} "
                            "holds another file — left as it is")
                continue
            todo.append((path, dest, data))
    folders = [library / "patches"]
    if folders[0].is_dir():
        folders += sorted(d for d in folders[0].iterdir()
                          if d.is_dir() and not d.name.startswith("."))
    for folder in folders:
        for path in files(folder):
            where = path.relative_to(library).as_posix()
            doc = _read(path)
            if doc is None:
                said.append(f"{where}: does not read — left as it is")
                continue
            kind, _, v = str(doc.get("schema") or "").rpartition("/")
            if kind != patches.KIND or not v.isdigit() or int(v) > patches.VERSION:
                continue                         # (the next build's)
            lifted: list[str] = []
            try:
                new, moved = fragments.split(doc, notes=lifted)
            except ValueError as e:
                said.append(f"{where}: {e} — left as it is")
                continue
            said += [f"{where}: {n}" for n in lifted]
            for other in moved:
                _companion(library, path, str(doc.get(patches.GROUP_KEY) or ""), other,
                           todo, said)
            if new == doc:
                continue                         # (already current, in today's ids)
            dest = path
            data = _json_text(new).encode()
            group = _renamed_group(folder.name, new.get(patches.GROUP_KEY))
            if folder != folders[0] and group != folder.name:
                # a group renamed (`cameraids.GROUPS`): into today's group's folder
                try:
                    dest = _group_folder(library, group) / path.name
                except ValueError as e:
                    said.append(f"{where}: {e} — left as it is")
                    continue
                if not _takes(dest, data, todo):
                    said.append(f"{where}: patches/{group}/{path.name} holds another file — "
                                "left as it is")
                    continue
            todo.append((path, dest, data))
    return todo, said


def _renamed_group(folder: str, group) -> str:
    """The folder a group patch found in `folder` lands in: today's name of
    that folder's group when the patch's own group is it (`cameraids.GROUPS`),
    else the folder it is in. Only a rename the tool knows moves a file; a
    group a document names is never a path."""
    from tools.migration.cameraids import GROUPS
    renamed = GROUPS.get(folder)
    return renamed if renamed is not None and renamed == group else folder


def _group_folder(library: Path, group: str) -> Path:
    """``<library>/patches/<group>``, refused (ValueError) unless `group` is
    one plain path component and the folder stays under the library."""
    if (not group or group in (".", "..") or "/" in group or "\\" in group
            or Path(group).is_absolute()):
        raise ValueError(f"group {group!r} is no folder name")
    out = library / "patches" / group
    if not out.resolve().is_relative_to(library.resolve()):
        raise ValueError(f"group {group!r} leaves the library")
    return out


def _takes(dest: Path, data: bytes, todo) -> bool:
    """Whether `dest` may take `data` in `group_plan`'s list: no file there
    (or one the list moves away), or the same bytes; and no write the list
    already plans there of other bytes."""
    planned = [d for _src, to, d in todo if to == dest]
    if any(d != data for d in planned):
        return False
    return not dest.exists() or dest in _moved_away(todo) or dest.read_bytes() == data


def _moved_away(todo) -> set[Path]:
    """The files `group_plan`'s list moves elsewhere: a destination may be one."""
    return {src for src, dest, _ in todo if not isinstance(src, Made) and src != dest}


@dataclass(frozen=True)
class Made:
    """Where a file the migration makes comes from, in `group_plan`'s list
    in place of a file it moves: `of`, the group patch whose values it holds
    (`_companion`). Its `name` and `parent` are `of`'s, so a list that reads
    a move's source reads which preset it came from."""

    of: Path

    @property
    def name(self) -> str:
        return self.of.name

    @property
    def parent(self) -> Path:
        return self.of.parent


def _names_in(folder: Path, todo: list) -> tuple[set[str], set[Path]]:
    """What a patch to be written into `folder` may not be named: every name
    a file there or one the plan writes there (`group_plan`'s list) is listed or reached by (its own
    ``name``, its stem, and the slugs of both: `Library._index`), and their
    paths."""
    from hyperspace.library import slug
    names: set[str] = set()
    paths: set[Path] = set()
    # (any case of the extension: a Mac's volume lists `look.JSON` as a patch)
    found = ([(p, p.read_bytes()) for p in folder.iterdir()
              if p.suffix.lower() == ".json" and p.is_file()] if folder.is_dir() else [])
    found += [(d, data) for _, d, data in todo if d.parent == folder]
    for p, data in found:
        paths.add(p)
        try:
            doc = json.loads(data)
        except ValueError:
            doc = None
        own = doc.get("name") if isinstance(doc, dict) else None
        for n in (own, p.stem):
            if isinstance(n, str) and n:
                names |= {n, slug(n)}
    return names, paths


def _companion(library: Path, path: Path, src: str, doc: dict,
               todo: list[tuple[Path | Made, Path, bytes]], said: list[str]) -> None:
    """Group patch `doc` (`fragments.split`: values group patch `path`, of
    group `src`, held that `doc`'s group holds today) onto `group_plan`'s
    list, before `path`'s own move, as ``<library>/patches/<its group>/<slug
    of its name>.json``, its source `Made(path)`. Its name is the source's
    unless that group lists or reaches a patch by it already, on disk or in
    this run (`_names_in`): then the first free ``<name> (from <src>)``,
    ``<name> (from <src> 2)`` …, said."""
    from hyperspace import patches
    from hyperspace.library import _json_text, slug
    group = str(doc.get(patches.GROUP_KEY))
    folder = library / "patches" / group
    names, paths = _names_in(folder, todo)
    base = str(doc.get("name") or path.stem)
    name, k = base, 1
    # (and no path anything stands at: a case alias on a case-blind volume, a
    # dangling link)
    while (name in names or slug(name) in names or folder / f"{slug(name)}.json" in paths
           or os.path.lexists(folder / f"{slug(name)}.json")):
        k += 1
        name = f"{base} (from {src}{'' if k == 2 else f' {k - 1}'})"
    if k > 1:
        said.append(f"{path.name}: the {group} group holds {base!r} already — the values that "
                    f"moved there from {src} are its patch {name!r}")
    doc = {**doc, "name": name}
    todo.append((Made(path), folder / f"{slug(name)}.json", _json_text(doc).encode()))


def _patch_schema() -> str:
    from hyperspace import patches
    return patches.SCHEMA


def group_write(todo) -> list[str]:
    """Write `group_plan`'s files (after the run's backup): each to its
    place atomically (`write`), then a moved module preset's old file
    removed — the backup holds it. A file the migration makes (`Made`)
    comes before its source's own entry; one that is not written leaves its
    source as it is, unmoved and unrewritten, so running the tool again makes
    it. Returns what went wrong, in words, by the file it was for:
    nothing when all is written."""
    said = []
    kept: set[Path] = set()
    for src, dest, data in todo:
        if isinstance(src, Made):
            try:
                dest.parent.mkdir(parents=True, exist_ok=True)
                write(dest, data)
            except OSError as e:
                kept.add(src.of)
                said.append(f"{dest}: not written — {e}; {src.of} left as it is")
            continue
        if src in kept:
            continue
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            write(dest, data)
            if src != dest:
                src.unlink()
                try:
                    src.parent.rmdir()                  # an emptied group folder goes
                except OSError:
                    pass
        except OSError as e:
            said.append(f"{src}: not moved — {e}")
    return said


def backup(library: Path, home: Path) -> Path:
    """Copy the whole library folder to ``<home>/library-backup-<stamp>/``
    (a backup already there, or one inside the library, is not copied into
    the new one) and return where."""
    stamp = time.strftime("%Y%m%d-%H%M%S")
    dest = home / f"{BACKUP_PREFIX}{stamp}"
    k = 2
    while dest.exists():
        dest = home / f"{BACKUP_PREFIX}{stamp}-{k}"
        k += 1
    home.mkdir(parents=True, exist_ok=True)
    ignore = shutil.ignore_patterns(f"{BACKUP_PREFIX}*")
    shutil.copytree(library, dest, ignore=ignore)
    want, got = _file_count(library, ignore), _file_count(dest, ignore)
    if want != got:
        raise OSError(f"the backup at {dest} holds {got} files, the library {want}: "
                      "nothing was changed")
    return dest


def _file_count(root: Path, ignore) -> int:
    """Files under `root` as `shutil.copytree` walks it with `ignore` (links not followed)."""
    n = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=True):  # as copytree
        left = ignore(dirpath, dirnames + filenames)
        dirnames[:] = [d for d in dirnames if d not in left]
        n += sum(1 for f in filenames if f not in left)
    return n


def write(path: Path, data: bytes) -> None:
    """`data` over `path` atomically: a dot-named temp file beside it (no
    ``*.json``, so neither the library nor a cloud client takes it for a
    loadable patch), then renamed over the file."""
    tmp = path.parent / f".migrate-{os.getpid()}-{time.time_ns()}.tmp"
    try:
        with open(tmp, "xb") as f:
            f.write(data)
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def _forced(r: Result, forced: set[str], stems: dict[str, int]) -> bool:
    """Whether ``--force`` names `r`: by its file under ``presets/`` less
    ``.json`` (``party/trip``), or by its stem alone (``trip``) only when no
    other loadable patch of the library has that stem (`stems`: each stem's count;
    one name never forces a loadable patch in every folder)."""
    if r.file.removesuffix(".json") in forced:
        return True
    stem = Path(r.file).stem
    return stem in forced and stems.get(stem, 1) == 1


def stem_counts(results) -> dict[str, int]:
    """Each file stem's count over `results` — counted once (`main`) and
    handed to `ambiguous_forces` and `_forced`."""
    stems: dict[str, int] = {}
    for r in results:
        stems[Path(r.file).stem] = stems.get(Path(r.file).stem, 0) + 1
    return stems


def ambiguous_forces(results, forced: set[str], stems: dict[str, int]) -> list[str]:
    """The ``--force`` names that are no loadable patch's path but a stem more than
    one loadable patch has (`stems`, `stem_counts`): each forces none, said, so the
    owner gives the folder path."""
    paths = {r.file.removesuffix(".json") for r in results}
    return sorted(n for n in forced if n not in paths and stems.get(n, 0) > 1)


def line(r: Result) -> str:
    """One loadable patch's report line."""
    head = f"{r.file:40s} {r.name!r:36s} {r.old.rpartition('/')[2] or '?':>2} → "
    if r.error:
        return f"{r.file:40s} {'':36s} {r.old.rpartition('/')[2]:>2} → --  SKIP: {r.error}"
    state = (f"already {NEW}, untouched" if r.unchanged and r.ok else
             "ok" if r.ok else "SKIP")
    why = [] if r.ok else [w for w in (
        "" if r.fixed else f"its {NEW} is not a fixed point",
        "" if r.picture == "same" else f"round-trip picture {r.picture}") if w]
    out = f"{head}{r.new.rpartition('/')[2]}  round-trip picture: {r.picture}  fixed point: " \
          f"{'yes' if r.fixed else 'NO'}  {state}" + (f" ({'; '.join(why)})" if why else "")
    for n in r.notes:
        out += f"\n{'':44s}note: {n}"
    return out


def main(argv: list[str] | None = None, *, picture=None, running=app_running) -> int:
    from tools.migration import leftovers

    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--library", type=Path, default=None,
                    help="the library folder (default: the config's [library] path, "
                         "else the machine home)")
    ap.add_argument("--show", default=None, metavar="NAME",
                    help="the show whose eye, looks and bus cuts an old file takes (its file "
                         "stem; default: this Mac's last show, else the library's only show)")
    ap.add_argument("--install", default=None, metavar="NAME",
                    help="the install whose analyzer tuning the loadable patches' analyzer "
                         "nodes take (its file stem; default: each analyzer's tuning where "
                         "every install that tunes it agrees)")
    ap.add_argument("--input", action="append", default=[], metavar="NAME=DEVICE",
                    help="this Mac's input NAME opens DEVICE (a name, or part of one), in "
                         "place of the device the list's interface of that role named; "
                         "repeatable")
    ap.add_argument("--apply", action="store_true",
                    help="back the library up, then write: without it, nothing is written")
    ap.add_argument("--force", action="append", default=[], metavar="NAME",
                    help="write this loadable patch despite a picture or fixed-point difference: "
                         "its path under the folder less .json (party/trip), or its file "
                         "stem alone when no other folder has one of that stem; repeatable")
    ap.add_argument("--closed", action="store_true",
                    help="with --apply, when this Mac can't tell whether Hyperspace is open: "
                         "you've checked that it isn't")
    ap.add_argument("--to", type=Path, default=None, metavar="FOLDER",
                    help="write each loadable patch that passed into FOLDER (the library is "
                         "only read; no backup)")
    ap.add_argument("--jobs", type=int, default=default_jobs(), metavar="N",
                    help="check N loadable patches at once, each in a process of its own "
                         f"(default: {default_jobs()}, half this Mac's cores; 1 checks them "
                         "one by one in this process)")
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="a line for every loadable patch as its check ends, its notes, and "
                         "what the app and the GL driver print while it loads (default: one "
                         "line counting the checks, then the summary)")
    a = ap.parse_args(argv)
    if a.jobs < 1:
        ap.error("--jobs takes 1 or more")
    given: dict[str, str] = {}
    for words in a.input:
        name, eq, device = words.partition("=")
        if not eq or not name.strip():
            ap.error(f"--input {words!r}: NAME=DEVICE")
        given[name.strip()] = device.strip()
    if a.to is not None and a.apply:
        ap.error("--to writes elsewhere; --apply rewrites the library: one of the two")
    home = machine_home()
    try:
        library = (a.library if a.library is not None
                   else configured_library(home)).expanduser()
    except LookupError as e:
        print(str(e), file=sys.stderr)
        return 2
    library = library.resolve()
    has_library = any((library / d).is_dir()
                      for d in (LOADABLE, OLD_LOADABLE, PROJECTS, INSTALLS))
    is_open, words = running()
    print(words)
    if a.apply and is_open:
        print("not run: quit Hyperspace on both Macs first", file=sys.stderr)
        return 2
    if a.apply and is_open is None and not a.closed:
        print("not run: check that Hyperspace is closed on both Macs, then add --closed",
              file=sys.stderr)
        return 2
    if a.apply:
        print("the other Mac can't be seen from here: it must be closed too, and stay closed "
              "until this finishes")
    # a device of the person's own already named `analyzer`: refused before any file is written
    from hyperspace import config, devicelist
    from tools.migration import analyzerids
    merged = analyzerids.collision(home, library if has_library else None, devicelist.FILE,
                                   devicelist.COPY, config.FILE)
    if merged is not None:
        print(f"not run: {merged}", file=sys.stderr)
        return 2
    # what each analyzer and interface was, read before any step rewrites the
    # device list or an install
    from tools.migration import analyzernodes
    rig, interfaces, retired_roles, rig_said = analyzernodes.rig_of(
        library, home, devices_file=devicelist.FILE, copy_file=devicelist.COPY,
        installs=install_docs(library), install=a.install)
    if a.install is not None and a.install not in dict(install_docs(library)):
        print(f"no install {a.install!r} under {library / INSTALLS}", file=sys.stderr)
        return 2
    # this Mac's config.toml and hands.json, and the surfaces, each lifted on its own
    from tools.migration import machine
    lifts, machine_troubles = (machine.plan(home, library if has_library else None)
                               if a.to is None else ([], []))
    for words in machine.said(lifts):
        print(("migrate: " if a.apply else "would migrate: ") + words)
    if a.apply and lifts:
        kept, problems = machine.write(lifts, home)
        print(f"machine files backed up in {kept}")
        machine_troubles += problems
    for words in machine_troubles:
        print(words)
    if not has_library:
        print(f"no library at {library}: no {LOADABLE}/, {OLD_LOADABLE}/, {PROJECTS}/ or "
              f"{INSTALLS}/" + (" (this Mac's own files done)" if a.apply and lifts else ""),
              file=sys.stderr)
        return 2
    try:
        _show, show, said = environment_show(library, home, a.show)
    except LookupError as e:
        print(str(e), file=sys.stderr)
        return 2
    files = loadable_files(library)
    print(f"library: {library}  ({len(files)} loadable patches)"
          + ("" if a.apply else f"  — written to {a.to}" if a.to is not None
             else "  — dry run, nothing is written"))
    print(said)
    print(f"analyzers: {len(rig.entries)} set up ("
          + ", ".join(f"{i} on {e['source']}" for i, e in sorted(rig.entries.items()))
          + f"); {len({k.split('.')[1] for k in rig.tuning})} tuned from the installs")
    for words in rig_said:
        print(f"  {words}")
    print("(round-trip picture: the migrated file as this build loads it vs its saved "
          f"{NEW} — not parity with an older build; eyeball dream patches live)")
    # (every /11 is computed against the module presets as the retaper leaves
    # them; a dry run and --to read a retapered scratch copy, so they report what --apply writes)
    retapers = retaper_plan(library, home)
    installs, stayed = install_plan(library) if a.to is None else ([], [])
    trash = trash_plan(library, home) if a.to is None else []
    tidy = tidy_plan(library) if a.to is None else []
    empties = empty_folders(library) if a.to is None else []
    left_over = leftovers.plan(library, home) if a.to is None else []
    if retapers:
        print(f"retaper first: {len(retapers)} document(s) without the taper marker — "
              + ", ".join(f"{c.kind} {p.name}" for p, c in retapers))
    for m in installs:
        print(f"show {m.src.name} → installs/{m.dest.name}")
        for words in m.said:
            print(f"  {words}")
    for words in stayed:
        print(f"  {words}")
    # the module presets and the /1 patches into the one shape
    moves, left = group_plan(library) if a.to is None else ([], [])
    # this Mac's bindings.json, or its old MIDI map: a band preset's place is
    # read from the band presets as the moves above leave them
    from tools.migration import bindings as table_tool
    unmoved: list[str] = []                     # (a group patch left unmigrated: `group_write`)
    table, table_said, table_problems = (table_tool.survey(home, library, moves)
                                         if a.to is None else (None, [], []))
    for words in (*table_said, *table_problems):
        print(words)
    if moves:
        print(f"patches to write as {_patch_schema()}: {len(moves)} — "
              + ", ".join(f"{s.parent.name}/{s.name}" + (
                  f" → patches/{d.parent.name}/{d.name}" if s != d else "")
                  for s, d, _ in moves))
    for words in left:
        print(f"  {words}")
    for path in (*trash, *tidy):
        print(f"delete: {path.relative_to(library)}" + ("/" if path.is_dir() else ""))
    for path in empties:
        print(f"delete, nothing in it: {path.relative_to(library)}/")
    for step in left_over:
        print(step.said)
    old_folder = a.to is None and (library / OLD_LOADABLE).is_dir()
    if old_folder:
        print(f"move: {OLD_LOADABLE}/ → {LOADABLE}/, last of all")
    folds, fold_said = (fold_plan(library, home, interfaces, retired_roles, given, rig)
                        if a.to is None else ([], []))
    for words in fold_said:
        print(("would " if not a.apply and words.startswith("write ") else "") + words)
    if a.apply:
        stale = any(_owed(p) for p in files)
        if not (stale or retapers or installs or moves or trash or tidy or empties or old_folder
                or stayed or table or left_over or folds):
            print("nothing to do: this library is already moved")
            return 1 if table_problems or machine_troubles else 0
        try:
            where = backup(library, home)
        except OSError as e:
            print(f"not run: the backup failed ({e})", file=sys.stderr)
            return 2
        print(f"backup: {where}")
        for problem in delete(trash):
            print(problem)
        for problem in retaper_write(retapers):
            print(problem)
        if retapers:
            print(f"retapered {len(retapers)} document(s) along the effect tapers")
        moves, _ = group_plan(library)          # (over what the retaper wrote)
        unmoved = group_write(moves)
        for problem in unmoved:
            print(problem)
        if moves:
            print(f"wrote {len(moves)} patch(es) as {_patch_schema()}")
        table, _, _ = table_tool.survey(home, library)     # (over what both wrote)
        if table is not None:
            table_problems += table_tool.write(table)
            print(f"wrote {table.path}")
    # the clouds an old file's scene drew were this Mac's cloud devices
    # (a dry run reads the device list its seed would write, as --apply reads it written)
    planned = next((lf.new for lf in lifts if not a.apply
                    and lf.path == library / "devices.json"), None)
    clouds = cloud_roles_of(library, home, planned)
    if clouds:
        print(f"point clouds: {', '.join(clouds)} — an old file's scene gets a cloud node each")
    forced = set(a.force)
    with tempfile.TemporaryDirectory(prefix="hyperspace-migrate-") as scratch:
        # (a copy only when a document the loads read is retapered)
        read_from = (retapered_copy(library, retapers, Path(scratch) / "retapered")
                     if not a.apply and shared_retapers(library, retapers) else library)
        progress = Progress(len(files))
        results = check_all(files, library, read_from, Path(scratch), picture=picture,
                            show=show, clouds=clouds, analyzers=rig, jobs=a.jobs,
                            quiet=not a.verbose,
                            said=((lambda r: print(line(r), flush=True)) if a.verbose
                                  else progress))
        if not a.verbose:
            progress.end()
        paths = {r.file: path for r, path in zip(results, files)}
    counts: dict[str, int] = {}
    for r in results:
        counts[r.old] = counts.get(r.old, 0) + 1
    print("\nby schema found: " + ", ".join(f"{s}: {n}" for s, n in sorted(counts.items())))
    stems = stem_counts(results)
    for name in ambiguous_forces(results, forced, stems):
        print(f"--force {name}: {stems[name]} patches have that name in different folders — "
              f"give the folder path (party/{name}); none forced by it")
    writes = [r for r in results if not r.error and (not r.unchanged or a.to is not None)
              and (r.ok or _forced(r, forced, stems))]
    skipped = [r for r in results if not r.ok
               and (r.error or not _forced(r, forced, stems))]
    untouched = [r for r in results if r.ok and r.unchanged]
    troubles = list(stayed)
    if a.to is not None:
        a.to.mkdir(parents=True, exist_ok=True)
        for r in writes:
            (a.to / r.file).parent.mkdir(parents=True, exist_ok=True)
            write(a.to / r.file, r.data)
        print(f"wrote {len(writes)} as {NEW} into {a.to}, skipped {len(skipped)}")
    elif a.apply:
        for r in writes:
            write(paths[r.file], r.data)
        print(f"rewrote {len(writes)} as {NEW}, left {len(untouched)} untouched (already {NEW}), "
              f"skipped {len(skipped)}")
        if skipped:
            # (an old patch not written still takes the show's eye, looks
            # and bus cuts at load, from the show and its .bak-v2-* files: both stay)
            troubles = [(f"shows and .bak-v2-* files left as they are: {len(skipped)} "
                        "patch(es) not written still read them; --force or fix those, "
                        "then run again")]
            troubles += delete([p for p in tidy_plan(library) if ".bak-v2-" not in p.name])
        else:
            # the shows, last of the file rewrites: `install_plan` again, over what is
            # written now
            installs, stayed = install_plan(library)
            troubles = list(stayed)
            troubles += install_write(installs)
            print(f"wrote {len(installs)} install file(s)")
            troubles += delete(tidy_plan(library))
        troubles += leftovers.apply(leftovers.plan(library, home))
        if skipped:
            troubles.append("the device list's analyzers and interfaces, the installs' analyzer "
                            "tuning and this Mac's inputs left as they are: a loadable patch "
                            "not written still needs them; --force or fix it, then run again")
        else:
            # over what the steps above wrote: the installs' tuning, the lists' entries
            folds, _ = fold_plan(library, home, interfaces, retired_roles, given, rig)
            kept, problems = machine.write(folds, home)
            troubles += problems
            if folds:
                print(f"wrote {len(folds)} file(s) without analyzer devices; kept in {kept}")
        troubles += delete(empty_folders(library))
        troubles += folder_move(library)
        for words in troubles:
            print(words)
    else:
        print(f"would rewrite {len(writes)} as {NEW}, leave {len(untouched)} untouched "
              f"(already {NEW}), skip {len(skipped)}"
              + (f"; retaper {len(retapers)} first" if retapers else "")
              + f"; write {len(installs)} install file(s); delete {len(trash) + len(tidy)} and "
                f"{len(empties)} empty folder(s); {len(left_over)} leftover(s)"
              + (f"; write {len(moves)} patch(es) as {_patch_schema()}" if moves else ""))
        if skipped:
            print("with any patch skipped, --apply leaves the shows and the .bak-v2-* files "
                  "as they are")
    if skipped:
        print("\nnot written" + (" (rerun with --force NAME to write one anyway)"
                                 if any(not r.error for r in skipped) else "") + ":")
        for r in skipped:
            why = r.error or "; ".join(w for w in (
                "" if r.fixed else f"its {NEW} is not a fixed point",
                "" if r.picture == "same" else f"round-trip picture {r.picture}") if w)
            print(f"  {r.file.removesuffix('.json')}: {why}")
    return 1 if skipped or troubles or table_problems or machine_troubles or unmoved else 0


if __name__ == "__main__":
    raise SystemExit(main())
