"""The app's loadable patch half with no window, no audio and no GL: the registry,
the library, the router (with the LFO, envelope and sequencer banks) and
`loadable.LoadedPatch`, as app.main wires them — what the tests load and save
loadable patches through (tests/support/modulator_wiring.make_app) and what
tools/migrate_library.py rewrites a library with.

`resave` is the one road a file takes there: copied into a scratch library
as a user's loadable patch, loaded by the library, saved untouched under the name
it loaded as (`Library.save_as`, the strip's save), the bytes written read
back. Nothing here touches the library a file came from.

A resave writes the spin's pose only where the file had one (the app saves
one every time; the resave takes it back out of a file that had none, so a
migrated file keeps spinning and is a fixed point). It reads only what the
app reads: a file of an older schema is lifted first by tools/migration.
"""

from __future__ import annotations

import json
import os
import shutil
from pathlib import Path
from types import SimpleNamespace

from . import envelope, grip, lfo, loadable, routing, sequencer, tempo
from .audio import AudioEngine
from .config import DEFAULT_ANALYZER
from .control import Control
from .envelope import Envelopes
from .fx import FxState
from .lfo import LFOs
from .library import Library, slug
from .params import build_registry
from .sequencer import Sequencer
from .view import ViewState


def make_app(home: Path, env_seq: bool = True, *, machine: Path | None = None):
    """The app's registry, library, router and loadable patches over the library at
    `home` (`machine`: the home for this machine's files — bindings.json,
    last_install — default `home`); `env_seq` False builds
    without envelopes and sequencer. Its audio engine lists the default
    analyzer (`config.DEFAULT_ANALYZER`) on the ``audio`` source, as a fresh
    home does, so a route scaled by its drive keeps its scale."""
    home = Path(home)
    machine = home if machine is None else Path(machine)
    audio = AudioEngine()
    audio.add_analyzer(DEFAULT_ANALYZER, "audio")
    control = Control(audio)
    lib = Library(home, period=0.0) if machine == home else Library(
        home, machine=machine, period=0.0)
    reg = build_registry(ViewState(), control, audio, lib.install,
                         fx=FxState())
    control.library = lib
    clock = tempo.Clock(now=lambda: 0.0)
    lfos, envs, seq = LFOs(), Envelopes(), Sequencer()
    tempo.register(reg, clock)
    lfo.register(reg, lfos, clock)
    grip.register(reg, grip.GripState())     # a patch's own, as `Deck.build` registers it
    if env_seq:
        envelope.register(reg, envs, clock)
        sequencer.register(reg, seq, clock)
    table = routing.Bindings.load(routing.bindings_path(machine))
    routing.register_desk(reg, table)
    lib.attach(reg)
    router = routing.Router(reg, table)
    router.use_lfos(lfos, clock)
    if env_seq:
        router.use_bank(envs, clock)
        router.use_sequencer(seq, envs)
    loaded_patch = loadable.LoadedPatch(lib, reg, router)
    return SimpleNamespace(lib=lib, reg=reg, router=router, loaded_patch=loaded_patch, lfos=lfos,
                           envs=envs, seq=seq, clock=clock)


# the library folders copied beside a loadable patch for its load: the module
# loadable patches (a strip's defaults; a whole loadable patch's load reads
# no desk templates or labels, but the golden meta controller and the tools keep
# the library's module groups as the app has them).
# Every module preset is a patch of one group under `patches/<group>/`, so the
# one folder, every folder down (`copytree`) — the old `<group>/` folders are
# the migration's to move, never read
SHARED_FOLDERS = ("patches",)
def _link_or_copy(src, dst):
    """A hard link where the disk allows one, else a copy."""
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)
    return dst


def resave(path: Path, scratch: Path, *, library: Path | None = None,
           pose: bool | None = None) -> tuple[bytes, list[str], str, list[str]]:
    """Loadable patch file `path` loaded and saved untouched by the app
    (`make_app`) in a scratch library at `scratch` — `path` copied in as a
    loadable patch of its own, with `library`'s module presets beside it
    when given: (the bytes the save wrote, the load's notes, the name it
    loaded as, the ids it named that nothing has). `pose`: whether the save
    keeps the spin's pose (the app writes one every time); None keeps it
    where the file had one. Raises what the load raises (`LibraryError`)
    for a file that does not load — any schema but this build's among them.
    `scratch` is created; nothing outside it is written."""
    scratch = Path(scratch)
    home, machine = scratch / "library", scratch / "machine"
    (home / loadable.GROUP).mkdir(parents=True, exist_ok=True)
    machine.mkdir(parents=True, exist_ok=True)
    if library is not None:
        for folder in SHARED_FOLDERS:
            src = Path(library) / folder
            if src.is_dir():
                # (hard links where the disk allows: a library's folders are
                # read, never written, by a resave — one copy per run, not
                # one per loadable patch)
                shutil.copytree(src, home / folder, dirs_exist_ok=True,
                                ignore=shutil.ignore_patterns(".*", "Icon*"),
                                copy_function=_link_or_copy)
    before = os.environ.get("HYPERSPACE_HOME")
    os.environ["HYPERSPACE_HOME"] = str(machine)    # (nothing reaches ~/Hyperspace)
    try:
        # (copied under its slug: a file name the library would not write —
        # `factory--dial.json`, `My Look.json` — still loads by it)
        stem = slug(Path(path).stem)
        shutil.copyfile(path, home / loadable.GROUP / f"{stem}.json")
        app = make_app(home, machine=machine)
        unknown = list(app.lib.load(loadable.GROUP, stem) or [])
        name = app.lib.current(loadable.GROUP) or stem
        notes = list(app.loaded_patch.notes)
        out = app.loaded_patch.save_as(name)
        if pose is None:
            try:
                pose = any(loadable.POSE_KEY in own for own in loadable.shape_states(
                    json.loads(Path(path).read_text())).values())
            except (OSError, ValueError, TypeError):
                pose = True
        if not pose:
            doc = json.loads(out.read_text())
            took = False
            for sid, own in loadable.shape_states(doc).items():
                if own.pop(loadable.POSE_KEY, None) is not None:
                    took = True
                    if not own:
                        doc[loadable.STATE_KEY].pop(sid)
            if took:
                if not doc[loadable.STATE_KEY]:
                    doc.pop(loadable.STATE_KEY)
                out.write_text(loadable.dumps(doc))
        return out.read_bytes(), notes, name, unknown
    finally:
        if before is None:
            os.environ.pop("HYPERSPACE_HOME", None)
        else:
            os.environ["HYPERSPACE_HOME"] = before
