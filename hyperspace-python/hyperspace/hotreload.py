"""Live-code the listed modules — the patterns.glsl contract, for Python.

Save a module named in MODULES while the app runs and it picks the change
up (a module not listed in MODULES needs a restart); a
broken save keeps the last good version running and surfaces the error,
never kills the app.

How it works: on a change, the changed module and everything after it in
MODULES (dependency order, leaves first) is re-executed with
importlib.reload, so downstream ``from x import y`` bindings rebind to the
fresh objects. Then every registered long-lived instance is re-classed in
place (``obj.__class__ = NewClass``) so it keeps all its state — GL
buffers, audio streams, fader positions — while its methods resolve
through the newly saved module's globals. app.py itself is the cold core:
its main loop is on the stack and cannot be reloaded, which is why it
stays tiny.

Contract for hot classes:
  - state in __init__, behaviour in methods; edits to methods land live
  - a class that must rebuild derived resources after a swap defines
    on_reload() — Renderer uses it to recompile its GL programs
  - dataclass instances get newly added fields backfilled from their
    defaults, so adding a ViewState field plus its slider is one save
  - a changed __init__ does NOT re-run on live instances; attributes it
    would have added are missing until restart (the frame guard in app.py
    catches the resulting error and shows it instead of crashing)
  - a hot class adds nothing to the layout over another hot class: a live
    instance can't be re-classed once the base was reloaded ("object layout
    differs"). So it declares no slots over one, and it isn't slotless
    over one that declares slots (it would gain a __dict__; `__slots__ = ()` is
    fine). A class that needs slots there takes them from a base in cold
    `hot_slots.py`, as the deck's views do; slots directly over `object` or a
    cold base re-class while the names stay the same.
    tests/contracts/test_kept_for_other_parts.py holds this on every class in a hot module.
  - a target that refuses (that error, or a hook that raises) never stands in
    the way of the others: all are re-classed that can be, `error` names every
    one that couldn't, and the next save tries them again.
  - an Enum defined in a reloaded module keeps its identity: the class the
    process first built is put back after the re-execution, so a live
    object's member still `is` the module's (params.Kind was the case that
    bit). A member added or removed in the edit needs a restart
    and `error` says so.

A watched module that was never imported (an optional adapter behind its
device entry — dream, bridge, midi) is skipped, not an error.

Data is watched the same way: `watchers` are objects with a ``poll(now)``
(the loadable patch library) that get polled on the same cadence, so a loadable patch
JSON saved in an editor lands like a module save does.

While `filewatch`'s process looks at the files, a poll stats none of them
until it says some moved; with no process every poll looks for itself.
"""

from __future__ import annotations

import dataclasses
import importlib
import sys
import time
from enum import Enum
from pathlib import Path

from . import filewatch

# dependency order, leaves first: a change reloads its module and every
# module after it, so cross-module imports always rebind fresh. Every
# module in the package but app (the cold core) and this one is here; a
# module that `from .x import Name`s another comes after it, and a
# subpackage's modules are named with a dot (tests/host/test_hot_reload.py
# holds both rules against the package's own imports).
MODULES = (
    "gpu.fence", "gpu.late", "gpu.upload", "gpu.budget", "gpu.defer", "gpu", "writes", "channelnative", "sources", "soundin", "filewatch", "glfwreads", "machinestore", "lights", "lights.spec", "lights.rig", "lights.params", "metastore", "frametimes", "paramspec", "nodespec", "modspec", "libraryspec", "learnspec", "actionlog", "undospec", "routespec", "graphmodel", "media.frame", "media.ids", "media.spec", "media.source", "media.pool", "media.still", "media.proxy", "media.video", "media.adapters", "media.thumbs", "media.folder", "media",
    "pointer", "duty", "players", "analysis", "tapers", "motion", "media.transport", "media.mixer", "media.channels", "modifiers", "groupwords", "undo", "placement", "geometry", "catalog", "glyphs", "pickpics", "bodyspec", "bodynative", "skeleton", "people", "world", "flight", "fractal", "shapestore", "fractal_gl", "copystamps", "ladder", "morph", "shapeframe", "grip", "bandshape", "bands", "analyzer_pool", "analyzer", "tones", "audio", "listening", "tempo", "rekordboxlink", "modbank", "adsr", "lfo", "envelope", "sequencer", "glsl", "masks", "stack", "patterns", "field", "view",
    "dreamhook", "dream", "mandelnative", "mandel", "flowhook", "accumhook", "pairhook", "stylehook", "transferhook", "fx", "previews", "handmesh", "ghost", "surfaces", "cropquads", "crops", "outputs", "pacing", "replay", "graph", "sandbox", "schema", "framewords", "routing_sources", "media_tex", "poi_guide", "render", "params", "library", "patchthumb", "playlist", "control", "config", "daemon", "panelwatch", "sourcewatch",
    "overlay", "pads.models", "pads.gesture", "pads.lanes", "pads.layout", "routing_sources", "poi", "totem", "pads.sony", "pads.nintendo", "pads.frames", "pads.tape", "pads", "computers", "padlink", "gamepad", "apc40spec", "kinectspec", "devicecatalog", "devicesettings", "deviceentry", "groupmeta", "apc40", "generic", "idle_effects", "idle_lights", "filework", "desk_heard", "displays", "surfacelist", "hotplug", "modgraph", "seq_page", "routing", "nodemode", "patches", "bandrig", "interface_map", "interfaces", "loadable", "learn", "deck", "midiports", "detected", "bridge",
    "hands.spec", "hands.signal", "hands.tape", "hands.frames", "hands.room", "hands.core", "hands", "handslink", "devices", "media.live", "media.panel", "media.feeds", "media.ndi", "media.iosurface", "media.syphon", "media.syphonservers", "media.syphonlist", "media.camera", "media.publish", "media.syphonclient", "media.shared", "media.remote", "kinectspec", "kinectlink", "kinect", "kinect2spec", "jointfeed", "kinect2", "hands.device", "node_desk", "oscin", "osc", "ingest", "graphview", "surface.refusal", "surface.commands", "surface.clients", "surface.glide", "surface.schema", "surface.tempo", "surface.streams", "surface.read", "surface.actions", "surface.questions", "surface.desks", "surface.players", "surface.learns", "surface.hands", "surface.analyzers", "surface.kinects", "surface.library", "surface.blob", "surface.media", "surface.onair", "surface.nodemodes", "surface.patchpics", "surface.pictures", "surface.effects", "surface.displays", "surface.gamepads", "surface.projection", "surface.listens", "surface.rows", "surface.patching", "surface.picks", "surface.seq", "surface.playlists", "surface.source", "surface.status", "surface.seen", "surface.outputs", "surface.graphread", "surface.nodes", "surface.cables", "surface.costs", "surface.engine", "surface.controller", "surface.keys", "surface.device", "surface", "midi", "surface.wire.client", "surface.wire.server", "surface.wire", "surface.wire.remote", "ui_client", "ui_dialog", "navtable", "ui_nav", "ui_browse", "ui_loadable", "ui_analyzers", "ui_interface", "ui_spectrogram", "ui_feel", "ui_routing", "ui_palette", "ui_sections", "ui_radio", "ui_clock", "ui_fx", "ui_pattern", "ui_camera",
    "ui_lfo", "ui_keywheel", "ui_block", "ui_tempo", "ui_record", "ui_lights", "ui_decks", "ui_media", "ui_macro", "ui_patch_browser", "ui_diagram", "ui_desk", "ui_pad_lab", "ui_pad_nvg", "ui_pad_views", "ui_pad", "hands.panel", "ui_players", "ui_surface", "ui_displays", "ui_playlist", "dkit.tokens", "dkit.ease", "dkit.icons", "dkit.rect", "dkit.flex", "dkit.tree", "dkit.box", "dkit.draw", "dkit.uictx", "dkit.wheel", "dkit.comp_button", "dkit.interact", "dkit.menu", "dkit.combobox_tokens", "dkit.combobox_items", "dkit.combobox_select", "dkit.combobox_measure", "dkit.layer", "dkit.comp_combobox", "dkit.comp_command", "dkit.comp_context_menu", "dkit", "ui_kit", "ui_menu", "ui_dial", "ui_ribbon", "ui_tray", "ui_fields", "ui_shape", "ui_instances", "ui_pane", "ui_switcher", "ui_strip", "ui_effect_picker", "ui_patch_picker", "ui_shape_map", "ui_kinect", "ui_kinect2", "ui_graph_layout", "ui_graph", "ui_env", "ui_seq", "ui_knobs", "ui_knob_lab", "ui_actions", "ui_computers", "ui_system", "ui_command", "ui", "ui_keys",
)
# (`masks` sits after `glsl`, whose QUAD_VS it binds, and before
# `render`, which binds its MaskPasses. `segment`, `stylework`, `stylenet`, `styleweights`, `transferwork`, `transfernet`, `transferweights`,
# `transferclip`, `rbscreen`, `rbgrid`, `rekordboxfollow`, `rekordboxsource` (a source's own process), `bodytrack`,
# `peopletrack`, `hwload` and `media.record` are left out — cold, as `app` is: a worker module whose
# threads outlive any reload, so a re-executed copy would be a second module
# beside the live workers. `cli`, `probe` and `probe_sample` are the command line's, never the app's.
# `glguard` is cold too: it wraps moderngl's classes, and a reload would wrap the wrappers.)


def _enums(mod) -> dict[str, type[Enum]]:
    """The Enum classes a module defines (not ones it imports)."""
    return {name: obj for name, obj in vars(mod).items()
            if isinstance(obj, type) and issubclass(obj, Enum) and obj is not Enum
            and obj.__module__ == mod.__name__}


def _keep_enums(mod, kept: dict[str, type[Enum]]) -> list[str]:
    """After a reload, put each kept Enum class back under its name so live
    members keep matching; returns the names whose members changed."""
    changed = []
    for name, old in kept.items():
        new = vars(mod).get(name)
        if new is old or not (isinstance(new, type) and issubclass(new, Enum)):
            continue
        if [(m.name, m.value) for m in new] != [(m.name, m.value) for m in old]:
            changed.append(name)
        setattr(mod, name, old)
    return changed


def _backfill_dataclass(obj) -> None:
    """Give a re-classed dataclass instance any newly added fields."""
    for f in dataclasses.fields(type(obj)):
        if hasattr(obj, f.name):
            continue
        if f.default is not dataclasses.MISSING:
            setattr(obj, f.name, f.default)
        elif f.default_factory is not dataclasses.MISSING:
            setattr(obj, f.name, f.default_factory())


class HotReloader:
    """Watches a package's modules and hot-swaps live instances.

    `targets` is a callable returning [(obj, module_name, class_name)];
    it is re-evaluated each reload so recreated objects (the chain after a
    source attach) are picked up. `error` holds the last failed reload,
    `runtime_error` the last frame-guard failure (app.py writes it),
    `status` the last successful swap — or a watcher's own `status` when
    one of those picked something up — and `restart` why the process
    needs restarting (an Enum whose members changed), kept until it is.
    """

    def __init__(self, targets, package: str = "hyperspace",
                 modules: tuple[str, ...] = MODULES, period: float = 0.5, watchers=()):
        self.targets = targets
        self.package = package
        self.modules = modules
        self.period = period
        self.watchers = list(watchers)
        self.error = ""
        self.runtime_error = ""
        self.status = ""
        self.restart = ""
        self._next = 0.0
        self._looked: filewatch.Serial | None = None     # where `filewatch` stood at the last look
        self._mtimes: dict[str, float] = {}
        for name, f in self._files():
            self._mtimes[name] = f.stat().st_mtime

    def _rel(self, f: Path) -> str:
        """A file's path from the package's parent (hyperspace/hands/core.py)."""
        pkg = sys.modules.get(self.package)
        root = Path(pkg.__file__).parent.parent if getattr(pkg, "__file__", None) else None
        try:
            return str(f.relative_to(root)) if root else f.name
        except ValueError:
            return f.name

    def _files(self):
        for name in self.modules:
            mod = sys.modules.get(f"{self.package}.{name}")
            if mod is not None and getattr(mod, "__file__", None):
                yield name, Path(mod.__file__)

    def _watched(self) -> filewatch.Entries:
        """The files `poll` stats, for `filewatch`: the modules imported by now."""
        mods = (sys.modules.get(f"{self.package}.{name}") for name in self.modules)
        return filewatch.files(f for m in mods if (f := getattr(m, "__file__", None)))

    def poll(self, now: float | None = None) -> bool:
        """Check for edits; returns True when a swap happened."""
        now = time.monotonic() if now is None else now
        if now < self._next:
            return False
        self._next = now + self.period
        for w in self.watchers:
            if w.poll(now) and getattr(w, "status", ""):
                self.status = w.status
        at = filewatch.serial("modules", self._watched)
        if at is not None and at == self._looked:
            return False
        self._looked = at
        changed = []
        for name, f in self._files():
            try:
                mtime = f.stat().st_mtime
            except OSError:
                continue
            if name not in self._mtimes:
                self._mtimes[name] = mtime  # imported since __init__: seen, not changed
            elif mtime != self._mtimes[name]:
                self._mtimes[name] = mtime  # a bad save must not re-error every poll
                changed.append((name, f))
        if not changed:
            return False

        # refuse to reload anything unless every changed file parses
        for name, f in changed:
            try:
                compile(f.read_bytes(), str(f), "exec")     # bytes: the file's own coding holds
            except SyntaxError as e:
                self.error = f"{self._rel(f)}:{e.lineno}: {e.msg}"[:160]
                return False
            except (OSError, ValueError) as e:            # unreadable, or text its coding cannot read
                self.error = f"{self._rel(f)}: {type(e).__name__}: {e}"[:160]
                return False

        first = min(self.modules.index(name) for name, _ in changed)
        # what a getter reads may be another class's after this: undo looks once
        writes = sys.modules.get(f"{self.package}.writes")
        if writes is not None:
            writes.mark()
        notes = []
        try:
            for name in self.modules[first:]:
                mod = sys.modules.get(f"{self.package}.{name}")
                if mod is None:
                    continue            # an optional adapter that is off
                kept = _enums(mod)
                importlib.reload(mod)
                notes += [f"{name}.{e} changed — restart to use its new members"
                          for e in _keep_enums(mod, kept)]   # sticky: self.restart
        except Exception as e:  # noqa: BLE001 — a bad edit must not kill the app
            self.error = f"{type(e).__name__}: {e}"[:160]
            return False

        refused: dict[str, int] = {}    # what each said → how many objects said it
        try:
            for obj, mod, clsname in self.targets():
                try:
                    newcls = getattr(sys.modules[f"{self.package}.{mod}"], clsname)
                    if type(obj) is newcls:
                        continue  # module untouched this round
                    obj.__class__ = newcls
                    if dataclasses.is_dataclass(newcls):
                        _backfill_dataclass(obj)
                    hook = getattr(obj, "on_reload", None)
                    if hook is not None:
                        hook()
                except Exception as e:  # noqa: BLE001 — one object must not strand the rest
                    said = f"{mod}.{clsname}: {type(e).__name__}: {e}"
                    refused[said] = refused.get(said, 0) + 1
        except Exception as e:  # noqa: BLE001 — the target list itself
            self.error = f"swap: {type(e).__name__}: {e}"[:160]
            return False
        if refused:
            self.error = "swap: " + "; ".join(
                said if n == 1 else f"{said} (x{n})" for said, n in refused.items())
            return False

        for note in notes:
            if note not in self.restart:
                self.restart = f"{self.restart}; {note}" if self.restart else note
        self.error = ""
        self.runtime_error = ""
        names = ", ".join(name for name, _ in changed)
        self.status = f"hot: {names} · {time.strftime('%H:%M:%S')}"
        return True
