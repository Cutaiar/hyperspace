"""Hot reload: the watched list, what a save re-classes, a broken save, and
the target list.

The reloader semantics are driven against a throwaway package: mod_a is the
leaf, mod_b imports from it (the same shape as the real package), so the
rebind and partial-reload rules are exercised without touching hyperspace's
own modules on disk.
"""

import ast
import importlib
import importlib.util
import os
import sys
import textwrap
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from support.meta_controller import _pointed
from support.undo import boot

from hyperspace import deck as deckmod
from hyperspace import hotreload, undo
from hyperspace import library as librarymod
from hyperspace import players as playersmod
from hyperspace import pointer as pointermod
from hyperspace import undo as undomod
from hyperspace.deck import Deck
from hyperspace.hotreload import MODULES, HotReloader

PKG = Path(__file__).resolve().parents[2] / "hyperspace"

A_V1 = """
    from dataclasses import dataclass

    VALUE = 1

    class Thing:
        def __init__(self):
            self.count = 0

        def speak(self):
            return "old"

    @dataclass
    class State:
        a: int = 1
"""

A_V2 = """
    from dataclasses import dataclass, field

    VALUE = 2

    class Thing:
        def __init__(self):
            self.count = 0

        def speak(self):
            return "new"

        def on_reload(self):
            self.rebuilt = True

    @dataclass
    class State:
        a: int = 1
        b: float = 2.5
        c: list = field(default_factory=lambda: [1, 2])
"""

B_V1 = """
    from .mod_a import VALUE

    def get():
        return VALUE
"""

A_ENUM_V1 = """
    from enum import Enum

    VALUE = 1

    class Kind(Enum):
        A = "a"
        B = "b"

    class Holder:
        def __init__(self):
            self.kind = Kind.B

        def is_b(self):
            return self.kind is Kind.B
"""

A_ENUM_V2 = A_ENUM_V1.replace("return self.kind is Kind.B", "return self.kind is Kind.B  # edited")
A_ENUM_V3 = A_ENUM_V1.replace('B = "b"', 'B = "b"\n        C = "c"')

KIND_SCRIPT = """
import sys
from hyperspace.hotreload import HotReloader
from hyperspace import params as P
from hyperspace.params import Kind, Registry

reg = Registry()
st = {"on": False}
p = reg.toggle("x.on", "X", lambda: st["on"], lambda v: st.__setitem__("on", v))
r = HotReloader(lambda: [(reg, "params", "Registry"), (p, "params", "Param")],
                modules=("params",), period=0.0)
r._mtimes["params"] = 0.0                    # as if params.py had just been saved
assert r.poll(now=1.0), r.error
assert P.Kind is Kind, "Kind was re-created by the reload"
assert p.kind is P.Kind.TOGGLE
p.toggle()
assert st["on"] is True, "toggle() no longer recognises its own kind"
assert type(p) is P.Param and p.text()
print("ok")
"""

_clock = [1_000_000_000.0]


def write(root, name, src):
    """Write a module with a strictly increasing mtime (fs resolution safe)."""
    f = root / f"{name}.py"
    f.write_text(textwrap.dedent(src))
    _clock[0] += 2
    os.utime(f, (_clock[0], _clock[0]))


@pytest.fixture
def pkg(tmp_path, monkeypatch):
    root = tmp_path / "hotpkg"
    root.mkdir()
    (root / "__init__.py").write_text("")
    write(root, "mod_a", A_V1)
    write(root, "mod_b", B_V1)
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield root
    for name in ("hotpkg", "hotpkg.mod_a", "hotpkg.mod_b", "hotpkg.mod_opt",
                 "hotpkg.sub", "hotpkg.sub.leaf"):
        sys.modules.pop(name, None)


@pytest.fixture()
def rig(tmp_path):
    yield _pointed(boot(tmp_path / "home"))
    undo.install(None)


def _reloader(targets):
    return HotReloader(targets, package="hotpkg", modules=("mod_a", "mod_b"), period=0.0)


def _source(name: str) -> Path:
    """The file behind `hyperspace.<name>`, without importing it."""
    root = PKG / name.replace(".", "/")
    return root.with_suffix(".py") if root.with_suffix(".py").exists() else root / "__init__.py"


def _tree(name: str):
    return ast.parse(_source(name).read_text())


def _triples(node) -> set[tuple[str, str]]:
    """The (module, class) of every `(obj, "module", "Class")` tuple under `node`."""
    return {(t.elts[1].value, t.elts[2].value)
            for t in ast.walk(node)
            if isinstance(t, ast.Tuple) and len(t.elts) == 3
            and all(isinstance(e, ast.Constant) for e in t.elts[1:])}


def _app_swap_targets() -> set[tuple[str, str]]:
    """Every (module, class) pair app.py hands the reloader, read from the
    `HotReloader(targets=lambda: [...])` call itself, and the deck's own
    (`Deck.targets` and `MetaController.targets`, which that lambda splices in)."""
    tree = _tree("app")
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", "") == "HotReloader":
            (lam,) = [k.value for k in node.keywords if k.arg == "targets"]
            pairs = _triples(lam.body)
            assert pairs
            assert "deck.targets()" in ast.unparse(lam.body)
            assert "meta.targets()" in ast.unparse(lam.body)
            return pairs | _deck_swap_targets()
    raise AssertionError("app.py builds no HotReloader")


def _deck_swap_targets() -> set[tuple[str, str]]:
    pairs: set[tuple[str, str]] = set()
    for name in ("Deck", "MetaController"):
        (cls,) = [n for n in _tree("deck").body if isinstance(n, ast.ClassDef) and n.name == name]
        (fn,) = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "targets"]
        assert _triples(fn)
        pairs |= _triples(fn)
    return pairs


def _module_level_from_imports(name: str) -> set[str]:
    """The watched modules `hyperspace.<name>` binds names from at module
    level (`from .x import y`, `from ..x import y`). A bare `from . import
    x` binds the module object, which a reload re-executes in place, so it
    is not an ordering constraint."""
    pkg = name if _source(name).name == "__init__.py" else name.rpartition(".")[0]
    deps = set()
    for node in _tree(name).body:
        if not (isinstance(node, ast.ImportFrom) and node.level and node.module):
            continue
        base = pkg
        for _ in range(node.level - 1):                # `from ..x`: one package up
            base = base.rpartition(".")[0]
        target = f"{base}.{node.module}" if base else node.module
        deps.add(target)
        for alias in node.names:                      # `from .hands import panel`
            if f"{target}.{alias.name}" in MODULES:
                deps.add(f"{target}.{alias.name}")
    return deps


def test_every_package_module_but_the_cold_core_is_watched():
    """Everything under hyperspace/ except the cold core; a new module goes
    on the list the day it lands."""
    names = set()
    for f in PKG.rglob("*.py"):
        parts = list(f.relative_to(PKG).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        if parts:
            names.add(".".join(parts))
    # offline is the tests' oracle harness; watchdog is cold like app: it
    # must outlive whatever a reload does, being what diagnoses a freeze;
    # headless is the tests' and tools/migrate_library.py's app,
    # never the running app's
    # pinch and multitouch are cold too: each adds to the module its callback
    # was made in, so a reloaded copy would sum nothing
    # segment, bodytrack, peopletrack, hwload, stylework and media.record are cold: worker modules,
    # their threads outlive a reload; a worker's network and weights run in its process alone
    # hot_slots is what a hot class's slots stand on across a reload
    # imgui_gl holds the control window's backend: one live object, made at launch
    # cli, probe and probe_sample are the command line's process, never the running app's;
    # the *source programs, and what only they import, are the hardware's
    # browser is the browser bridge, a process of its own the app never imports
    # panelmain is the panel process's cold core (`hyperspace panel`), as app is
    # the engine's; surface.wire.remote, that process's side of the wire, is
    # watched: the panel runs the reloader over this same list
    # controlwindow holds the fronting signal's handler both hosts install once
    # glguard wraps moderngl's methods on their classes: a reload would wrap the wrappers
    # dkit.dev is the kit's workbench (its tests, gallery, oracles): the app
    # never imports it
    # lights.source and its protocols are the lights program's
    cold = {"lights.source", "lights.udp", "lights.sacn", "lights.artnet", "lights.usbpro",
            "app", "hotreload", "offline", "watchdog", "headless", "pinch", "multitouch",
            "segment", "stylework", "stylenet", "styleweights", "transferwork", "transfernet", "transferweights", "transferclip", "bodytrack", "peopletrack", "hwload", "media.record",
            "hot_slots",
            "imgui_gl", "cli", "probe", "probe_sample", "browser", "browser.bridge", "panelmain", "controlwindow", "glguard", "macapp",
            "midisource", "apc40wire", "kinectsource", "kinectwire", "kinect2wire", "audiosource", "sourceprogram",
            "oscsource", "leapsource", "hands.leapwire", "padsource", "padwire", "pads.hid", "usbbus", "rekordboxsource", "rekordboxfollow", "rbscreen", "rbgrid", "feedsource", "camerasource", "ndisource", "syphonsource", "syphonsink"}
    names = {n for n in names if n != "dkit.dev" and not n.startswith("dkit.dev.")}
    assert names - cold == set(MODULES), sorted((names - cold) ^ set(MODULES))


def test_the_watch_list_is_in_dependency_order():
    """A module that `from .x import Name`s another must come after it, or a
    save of x leaves the importer holding the stale Name."""
    order = {m: i for i, m in enumerate(MODULES)}
    late = []
    for name in MODULES:
        for dep in _module_level_from_imports(name):
            if dep in order and order[dep] > order[name]:
                late.append(f"{name} imports {dep} but comes first")
    assert not late, late


def test_a_dotted_name_reloads_a_subpackage_module(pkg):
    """`hands.core` in MODULES is sys.modules['hyperspace.hands.core']."""
    sub = pkg / "sub"
    sub.mkdir()
    (sub / "__init__.py").write_text("")
    write(sub, "leaf", "def get():\n    return 1\n")
    importlib.invalidate_caches()
    leaf = importlib.import_module("hotpkg.sub.leaf")
    r = HotReloader(list, package="hotpkg", modules=("sub.leaf",), period=0.0)
    write(sub, "leaf", "def get():\n    return 2\n")
    assert r.poll(now=1.0)
    assert leaf.get() == 2


def test_a_save_re_classes_live_objects_keeping_state_and_rebinds_downstream(pkg):
    mod_a = importlib.import_module("hotpkg.mod_a")
    mod_b = importlib.import_module("hotpkg.mod_b")
    t = mod_a.Thing()
    t.count = 7
    r = _reloader(lambda: [(t, "mod_a", "Thing")])

    write(pkg, "mod_a", A_V2)
    assert r.poll(now=1.0)
    assert t.speak() == "new"          # methods are the new code
    assert t.count == 7                # state survived the swap
    assert t.rebuilt is True           # on_reload hook ran
    assert mod_b.get() == 2            # downstream from-import rebound
    assert r.error == "" and "mod_a" in r.status


def test_a_saved_importer_reloads_only_itself_and_what_follows(pkg):
    mod_a = importlib.import_module("hotpkg.mod_a")
    mod_b = importlib.import_module("hotpkg.mod_b")
    t = mod_a.Thing()
    r = _reloader(lambda: [(t, "mod_a", "Thing")])

    write(pkg, "mod_b", "from .mod_a import VALUE\n\ndef get():\n    return VALUE + 10\n")
    assert r.poll(now=1.0)
    assert mod_b.get() == 11
    assert t.speak() == "old"          # mod_a was not reloaded
    assert not hasattr(t, "rebuilt")   # and its instances were not touched


def test_a_reloaded_dataclass_backfills_new_fields(pkg):
    mod_a = importlib.import_module("hotpkg.mod_a")
    importlib.import_module("hotpkg.mod_b")
    st = mod_a.State(a=9)
    r = _reloader(lambda: [(st, "mod_a", "State")])

    write(pkg, "mod_a", A_V2)
    assert r.poll(now=1.0)
    assert st.a == 9                   # existing state untouched
    assert st.b == 2.5                 # new field backfilled from default
    assert st.c == [1, 2]              # and from default_factory


def test_a_save_of_deck_py_re_classes_the_live_deck_and_backfills_a_new_field(
        tmp_path, monkeypatch):
    """The reloader over `Deck.targets()`: a save of deck.py that adds a
    field with a default re-classes the live deck to the new class and
    back-fills the field. The save is a copy of deck.py; the reloader's
    `importlib.reload` executes it into a fresh module object put in
    `sys.modules` (never re-executing the shared `hyperspace.deck` in place,
    which other tests and threads in the worker hold). Afterwards the deck's
    class and the back-filled attribute are put back, and monkeypatch
    restores the module entry, its `__file__` and the reloader's `importlib`."""
    r = boot(tmp_path / "home")
    deck = r.deck
    mod = sys.modules["hyperspace.deck"]
    copy = tmp_path / "deck.py"
    src = (PKG / "deck.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))     # the file the reloader watches

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.deck", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.deck", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    try:
        hot = HotReloader(deck.targets, modules=("deck",), period=0.0)
        assert "added" not in vars(deck)
        anchor = "    renderer: Any = None\n"
        assert src.count(anchor) == 1
        copy.write_text(src.replace(anchor, anchor + "    added: int = 7\n"))
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.deck"]
        assert fresh is not mod and type(deck) is fresh.Deck and type(deck) is not Deck
        assert deck.added == 7
        assert hot.status.startswith("hot: deck")
    finally:
        deck.__class__ = Deck
        vars(deck).pop("added", None)
    assert type(deck) is Deck and "added" not in vars(deck) and mod.Deck is Deck


@pytest.mark.slow
def test_an_enum_keeps_its_identity_across_a_reload(pkg):
    """Re-executing a module built a new Enum class, so every live member
    stopped matching `is`. The reloader puts the first class back; a member
    added in the edit is reported and needs a restart. The same rule on the
    real params.py, in a subprocess because a real reload of hyperspace.params
    would leave this process's other modules holding stale classes."""
    import subprocess

    write(pkg, "mod_a", A_ENUM_V1)
    mod_a = importlib.import_module("hotpkg.mod_a")
    importlib.import_module("hotpkg.mod_b")
    kind, h = mod_a.Kind, mod_a.Holder()
    r = _reloader(lambda: [(h, "mod_a", "Holder")])

    write(pkg, "mod_a", A_ENUM_V2)
    assert r.poll(now=1.0) and r.error == ""
    assert mod_a.Kind is kind and h.kind is mod_a.Kind.B and h.is_b()

    write(pkg, "mod_a", A_ENUM_V3)
    assert r.poll(now=2.0) and r.error == ""
    assert mod_a.Kind is kind and h.is_b()          # identity still held...
    assert "mod_a.Kind changed" in r.restart        # ...and the new member needs a restart

    write(pkg, "mod_a", A_ENUM_V2)                  # a clean save later
    assert r.poll(now=3.0) and r.error == ""
    assert "mod_a.Kind changed" in r.restart        # the note stays until the restart

    out = subprocess.run([sys.executable, "-c", KIND_SCRIPT], capture_output=True, text=True,
                         check=False, cwd=str(Path(__file__).parents[2]), timeout=120)
    assert out.returncode == 0, out.stderr
    assert out.stdout.strip() == "ok"


def test_a_module_never_or_late_imported_is_skipped_until_it_exists(pkg):
    """dream, bridge and midi are watched but only imported behind their
    config gates; a cascade through one that is off must not KeyError. A
    module that first lands in sys.modules after the reloader was built has
    no recorded mtime: the first poll records it and reloads nothing, and the
    next real edit to it reloads as usual."""
    mod_a = importlib.import_module("hotpkg.mod_a")
    write(pkg, "mod_opt", "VALUE = 0\n")            # on disk, never imported
    t = mod_a.Thing()
    r = HotReloader(lambda: [(t, "mod_a", "Thing")], package="hotpkg",
                    modules=("mod_a", "mod_opt", "mod_b"), period=0.0)
    mod_b = importlib.import_module("hotpkg.mod_b")   # after the reloader was built
    assert not r.poll(now=1.0)
    assert r.error == "" and r.status == ""
    assert not hasattr(t, "rebuilt")

    write(pkg, "mod_b", "from .mod_a import VALUE\n\ndef get():\n    return VALUE + 10\n")
    assert r.poll(now=2.0)
    assert mod_b.get() == 11
    assert not hasattr(t, "rebuilt")

    write(pkg, "mod_a", A_V2)             # a cascade through mod_opt, never imported
    assert r.poll(now=3.0), r.error
    assert t.speak() == "new"
    assert "hotpkg.mod_opt" not in sys.modules
    assert mod_b.get() == 12              # mod_b rebound to VALUE == 2


def test_the_library_watchers_are_polled_on_the_same_cadence():
    calls = []
    w = SimpleNamespace(poll=lambda now: calls.append(now) or True, status="library: x")
    r = HotReloader(list, package="hotpkg", modules=(), period=1.0, watchers=[w])
    assert not r.poll(now=10.0)                       # no module changed
    assert calls == [10.0] and r.status == "library: x"
    r.poll(now=10.5)
    assert calls == [10.0]                            # gated by the same period


def test_a_save_that_does_not_parse_is_refused_naming_file_and_line_until_fixed(pkg):
    mod_a = importlib.import_module("hotpkg.mod_a")
    importlib.import_module("hotpkg.mod_b")
    sub = pkg / "sub"
    sub.mkdir()
    (sub / "__init__.py").write_text("")
    write(sub, "leaf", "def get():\n    return 1\n")
    importlib.invalidate_caches()
    importlib.import_module("hotpkg.sub.leaf")
    t = mod_a.Thing()
    r = HotReloader(lambda: [(t, "mod_a", "Thing")], package="hotpkg",
                    modules=("mod_a", "mod_b", "sub.leaf"), period=0.0)

    write(pkg, "mod_a", "def (broken\n")
    assert not r.poll(now=1.0)
    assert "mod_a" in r.error
    assert t.speak() == "old"          # last good code still runs
    assert not r.poll(now=2.0)         # a bad save errors once, not every poll

    write(pkg, "mod_a", A_V2)
    assert r.poll(now=3.0)
    assert r.error == ""
    assert t.speak() == "new"

    # the file is named by its path: `hands/core.py:12`, not `hands.core.py:12`
    write(sub, "leaf", "def (broken\n")
    assert not r.poll(now=4.0)
    assert r.error.startswith("hotpkg/sub/leaf.py:1:")


_RAISING_HOOK = A_V2.replace("self.rebuilt = True", """self.rebuilt = True
            if self.count == 0:
                raise RuntimeError("no")""")


@pytest.mark.parametrize(("src", "bad", "named"), [
    # Python refuses: not a heap type's instance; the same refusal is said once with its count
    (A_V2, lambda: [(object(), "mod_a", "Thing"), (object(), "mod_a", "Thing")],
     ["swap: ", "mod_a.Thing: TypeError", "(x2)"]),
    (A_V2, lambda: [(SimpleNamespace(), "mod_a", "Gone")],        # no such class
     ["swap: ", "mod_a.Gone: AttributeError"]),
    (_RAISING_HOOK, list,
     ["mod_a.Thing: RuntimeError: no"]),
    # every refusal in one swap: each is named, the repeated one with its count
    (A_V2, lambda: [(object(), "mod_a", "Thing"), (object(), "mod_a", "Thing"),
                    (SimpleNamespace(), "mod_a", "Gone")],
     ["swap: ", "mod_a.Thing: TypeError", "(x2)", "mod_a.Gone: AttributeError"]),
], ids=["layout-refused", "missing-class", "raising-hook", "all-refused"])
def test_a_refused_target_or_raising_hook_strands_no_other(pkg, src, bad, named):
    """One object refusing must not leave every later target on its old class."""
    mod_a = importlib.import_module("hotpkg.mod_a")
    importlib.import_module("hotpkg.mod_b")
    first, later = mod_a.Thing(), mod_a.Thing()
    first.count, later.count = 0, 1
    r = _reloader(lambda: [(first, "mod_a", "Thing"), *bad(), (later, "mod_a", "Thing")])

    write(pkg, "mod_a", src)
    assert not r.poll(now=1.0)
    assert first.speak() == "new" and later.speak() == "new"
    assert first.rebuilt is True and later.rebuilt is True    # the hooks ran, either side
    for text in named:
        assert text in r.error
    if named[0] == "swap: ":
        assert r.error.startswith("swap: ")
    assert r.status == ""


def test_a_save_of_view_py_keeps_the_node_states_a_switch_picks_and_a_cloud_moves_by(
        tmp_path, monkeypatch):
    """A reload of view.py re-classes each node state in the view's store
    (`Deck.targets`): a switch keeps its pick in the renderer's picks
    (`ViewState.selects`), a cloud is re-classed, the faces pattern's media path
    keeps moving (`integrate`), the pattern's params still write it, a camera
    and its orbit are re-classed and its orbit params still write its pose, and an
    effect node's values stay the ones its params write and its chain reads.
    The reload is a copy of view.py executed into a fresh module (as the
    deck's own test does); the classes are put back afterwards."""
    from hyperspace import fx as fxmod
    from hyperspace import params as paramsmod
    from hyperspace import view as viewmod

    r = boot(tmp_path / "home")
    deck = r.deck
    fx = deck.reg.fx_state
    fxmod.declare(deck.reg, fx, fx.hold({"acid.1"}))
    deck.reg["acid.1.mix"].set(0.25)
    paramsmod.declare_nodes(deck.reg, "switch", ["switch.1"])
    paramsmod.declare_nodes(deck.reg, "cloud", ["cloud.1"])
    paramsmod.declare_nodes(deck.reg, "pattern", ["pattern.1"])
    paramsmod.declare_nodes(deck.reg, "camera", ["camera.1"])
    deck.reg["switch.1.select"].set(2)
    deck.reg["pattern.1.media_rate"].set(2.0)
    mod = sys.modules["hyperspace.view"]
    copy = tmp_path / "view.py"
    src = (PKG / "view.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.view", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.view", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    kept = [(o, type(o)) for o, m, _ in deck.targets() if m == "view"]
    try:
        hot = HotReloader(deck.targets, modules=("view",), period=0.0)
        copy.write_text(src + "\n")
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.view"]
        assert fresh is not mod and type(deck.view) is fresh.ViewState
        assert type(deck.view.nodes["switch.1"]) is fresh.SwitchState
        assert deck.view.selects() == {"switch.1": 2}
        assert type(deck.view.nodes["cloud.1"]) is fresh.CloudState
        deck.reg["switch.1.select"].set(3)
        assert deck.view.selects() == {"switch.1": 3}     # its param still writes it
        pattern = deck.view.nodes["pattern.1"]
        assert type(pattern) is fresh.PatternState and fresh.pattern_of(deck.view) is pattern
        before = pattern.media_phase
        deck.view.integrate(0.25)                           # its media path still moves
        assert pattern.media_phase == pytest.approx(before + 0.5)
        deck.reg["pattern.1.mode"].set(3)
        assert pattern.mode == 3                            # …and its params still write it
        camera = deck.view.nodes["camera.1"]
        assert type(camera) is fresh.CameraState and type(camera.orbit) is fresh.Orbit
        deck.reg["camera.1.yaw"].set(0.5)                   # its orbit still writes its pose
        assert camera.orbit.yaw == 0.5
        assert np.allclose(camera.pose.position, fresh.orbit_pose(camera.orbit.distance,
                                                                  0.5).position)
        acid = deck.view.nodes["acid.1"]
        assert type(acid) is fresh.EffectState and acid["mix"] == 0.25
        deck.reg["acid.1.mix"].set(0.5)
        assert fx.values["acid.1"] is acid and acid["mix"] == 0.5
    finally:
        for o, cls in kept:
            o.__class__ = cls
    assert type(deck.view.nodes["switch.1"]) is viewmod.SwitchState
    assert type(deck.view.nodes["acid.1"]) is viewmod.EffectState


def test_a_hot_reload_re_classes_the_renderers_own_pass_and_every_scenes(tmp_path, ctx):
    """`Deck.targets` lists the renderer's own scene pass and every scene's,
    each with its target and its cover, so a reload of render.py re-classes
    them all, the first scene's no differently from any other's."""
    from hyperspace.render import Renderer

    deck = boot(tmp_path / "home").deck
    deck.renderer = Renderer(ctx)
    own = deck.renderer.scene_pass_now()
    first, second = deck.renderer.scene_pass_of("scene"), deck.renderer.scene_pass_of("scene.2")
    got = {(id(o), m, c) for o, m, c in deck.targets()}
    for sp in (own, first, second):
        assert (id(sp), "render", "ScenePass") in got
        assert (id(sp.target), "render", "SceneTarget") in got
        assert (id(sp.cover), "render", "CoverTarget") in got


def test_a_hot_reload_keeps_every_shape_and_pattern_nodes_state_and_pictures(
        tmp_path, ctx, monkeypatch):
    """A second shape node and a second pattern node are as any: their
    states are in the view's store and their pictures in the renderer's
    targets (`Deck.targets`), so a reload of view.py re-classes each state,
    never replaces it, and its params still write it."""
    from hyperspace import params as paramsmod
    from hyperspace import view as viewmod
    from hyperspace.render import Renderer

    deck = boot(tmp_path / "home").deck
    deck.renderer = r = Renderer(ctx)
    paramsmod.declare_nodes(deck.reg, "shape", ["shape.1", "shape.2"])
    paramsmod.declare_nodes(deck.reg, "pattern", ["pattern.1", "pattern.2"])
    shape, pattern = deck.view.nodes["shape.2"], deck.view.nodes["pattern.2"]
    pics = (r.face_pics["shape.2"], r.pattern_pics["pattern.2"])
    got = {(id(o), m, c) for o, m, c in deck.targets()}
    assert {(id(shape), "view", "ShapeState"), (id(pattern), "view", "PatternState"),
            (id(r.face_pics), "render", "FaceTargets"),
            (id(r.pattern_pics), "render", "FaceTargets"),
            *((id(p), "render", "FaceTarget") for p in pics)} <= got
    deck.reg["shape.2.orientation.y"].set(0.3)
    mod = sys.modules["hyperspace.view"]
    copy = tmp_path / "view.py"
    src = (PKG / "view.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.view", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.view", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    kept = [(o, type(o)) for o, m, _ in deck.targets() if m == "view"]
    try:
        hot = HotReloader(deck.targets, modules=("view",), period=0.0)
        copy.write_text(src + "\n")
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.view"]
        assert deck.view.nodes["shape.2"] is shape and type(shape) is fresh.ShapeState
        assert deck.view.nodes["pattern.2"] is pattern and type(pattern) is fresh.PatternState
        assert shape.orientation[1] == 0.3
        deck.reg["shape.2.form"].set(5)
        deck.reg["pattern.2.mix"].set(0.25)
        assert shape.form == 5 and pattern.mix == 0.25      # …and their params still write them
    finally:
        for o, cls in kept:
            o.__class__ = cls
    assert type(shape) is viewmod.ShapeState


def test_a_save_of_view_py_keeps_an_instancing_nodes_copies_its_params_write(
        tmp_path, monkeypatch):
    """An instancing node's `InstancesState` is in the view's store
    (`Deck.targets`): a reload of view.py re-classes it, never replaces it —
    its motion still moves (`ViewState.integrate`) and its params still
    write it. The reload is a copy of view.py executed into a fresh module;
    the classes are put back afterwards."""
    from hyperspace import params as paramsmod
    from hyperspace import view as viewmod

    r = boot(tmp_path / "home")
    deck = r.deck
    paramsmod.declare_nodes(deck.reg, "instances", ["instances.1"])
    copies = deck.view.nodes["instances.1"]
    assert ("view", "InstancesState") in {(m, c) for o, m, c in deck.targets() if o is copies}
    deck.reg["instances.1.count"].set(7)
    deck.reg["instances.1.rate"].set(2.0)
    mod = sys.modules["hyperspace.view"]
    copy = tmp_path / "view.py"
    src = (PKG / "view.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.view", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.view", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    kept = [(o, type(o)) for o, m, _ in deck.targets() if m == "view"]
    try:
        hot = HotReloader(deck.targets, modules=("view",), period=0.0)
        copy.write_text(src + "\n")
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.view"]
        assert deck.view.nodes["instances.1"] is copies
        assert type(copies) is fresh.InstancesState and copies.count == 7
        before = copies.phase
        deck.view.integrate(0.25)                           # its motion still moves
        assert copies.phase == pytest.approx(before + 0.5)
        deck.reg["instances.1.layout"].set(3)
        assert copies.layout == 3                           # …and its params still write it
    finally:
        for o, cls in kept:
            o.__class__ = cls
    assert type(copies) is viewmod.InstancesState


def test_a_save_of_view_py_keeps_the_shapes_state_its_params_write(tmp_path, monkeypatch):
    """The shape node's `ShapeState` is in the view's store (`Deck.targets`):
    a reload of view.py re-classes it, never replaces it — its params still
    write it, its placement reads back what was set, and its spin still
    turns. The reload is a copy of view.py executed into a fresh module; the
    classes are put back afterwards."""
    from hyperspace import view as viewmod

    r = boot(tmp_path / "home")
    deck = r.deck
    shape = deck.view.nodes[viewmod.SHAPE]
    assert ("view", "ShapeState") in {(m, c) for o, m, c in deck.targets() if o is shape}
    deck.reg["shape.1.orientation.y"].set(0.3)
    deck.reg["shape.1.scale"].set(2.0)
    mod = sys.modules["hyperspace.view"]
    copy = tmp_path / "view.py"
    src = (PKG / "view.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.view", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.view", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    kept = [(o, type(o)) for o, m, _ in deck.targets() if m == "view"]
    try:
        hot = HotReloader(deck.targets, modules=("view",), period=0.0)
        copy.write_text(src + "\n")
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.view"]
        assert deck.view.nodes[viewmod.SHAPE] is shape and type(shape) is fresh.ShapeState
        assert shape.orientation[1] == 0.3 and shape.zoom == 2.0
        deck.reg["shape.1.position.x"].set(0.5)
        assert shape.pan == [0.5, 0.0] and shape.orientation[1] == 0.3
        deck.reg["shape.1.plane.XY"].set(True)
        before = shape.ang[0]
        deck.view.integrate(0.5)
        assert shape.ang[0] > before
    finally:
        for o, cls in kept:
            o.__class__ = cls
    assert type(shape) is viewmod.ShapeState


def test_a_save_of_ghost_py_keeps_each_hands_nodes_state_in_the_store(tmp_path, monkeypatch):
    """A hands node's `GhostState` is in the view's store (`Deck.targets`,
    by its class's module): a reload of ghost.py re-classes it, its param
    still writing it and the room's mirror still reaching it. The reload is
    a copy of ghost.py executed into a fresh module; the classes are put
    back afterwards."""
    from hyperspace import ghost as ghostmod
    from hyperspace import params as paramsmod

    r = boot(tmp_path / "home")
    deck = r.deck
    paramsmod.declare_nodes(deck.reg, "hands", ["hands.1", "hands.2"])
    deck.reg["hands.2.style"].set(2)
    assert ("ghost", "GhostState") in {(m, c) for o, m, c in deck.targets()
                                       if o is deck.view.nodes["hands.2"]}
    mod = sys.modules["hyperspace.ghost"]
    copy = tmp_path / "ghost.py"
    src = (PKG / "ghost.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.ghost", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.ghost", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    kept = [(o, type(o)) for o, m, _ in deck.targets() if m == "ghost"]
    try:
        hot = HotReloader(deck.targets, modules=("ghost",), period=0.0)
        copy.write_text(src + "\n")
        st = copy.stat()
        os.utime(copy, (st.st_atime, st.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.ghost"]
        two = deck.view.nodes["hands.2"]
        assert fresh is not mod and type(two) is fresh.GhostState and two.style == 2
        deck.reg["hands.2.style"].set(5)
        deck.reg["hands.mirror"].set(True)
        assert two.style == 5 and two.mirror and deck.view.nodes["hands.1"].mirror
    finally:
        for o, cls in kept:
            o.__class__ = cls
    assert type(deck.view.nodes["hands.2"]) is ghostmod.GhostState


def test_every_swap_target_lives_in_a_watched_module(tmp_path):
    """Over `Deck.targets()` and the app's own list: each (object, module,
    class) names a watched module that defines the class, and the object is
    of it; `deck` itself is first and watched after `learn` and before `midi`.
    A swap target whose module is not watched can never fire."""
    r = boot(tmp_path / "home")
    targets = r.deck.targets()
    assert targets[0] == (r.deck, "deck", "Deck")                     # the deck itself first
    assert targets[1] == (r.view, "view", "ViewState")                # headless: no renderer
    defined: dict[str, set[str]] = {}
    for obj, mod, cls in targets:
        assert mod in MODULES, f"{mod}.{cls} is a swap target but {mod} is not watched"
        if mod not in defined:
            defined[mod] = {n.name for n in ast.parse((PKG / f"{mod}.py").read_text()).body
                            if isinstance(n, ast.ClassDef)}
        assert cls in defined[mod], f"{cls} is not defined in {mod}"
        assert type(obj) is getattr(importlib.import_module(f"hyperspace.{mod}"), cls)
    assert MODULES.index("learn") < MODULES.index("deck") < MODULES.index("midi")
    ids = [id(o) for o, _, _ in targets]
    assert len(ids) == len(set(ids))                                   # each object once

    for mod, cls in sorted(_app_swap_targets()):
        assert mod in MODULES, f"{mod}.{cls} is a swap target but {mod} is not watched"
        defined_in = {n.name for n in _tree(mod).body if isinstance(n, ast.ClassDef)}
        assert cls in defined_in, f"{cls} is not defined in {mod}"


def test_the_meta_controller_and_its_pointers_are_swap_targets(rig):
    rig.meta.pointer("a role")
    targets = rig.meta.targets()
    assert targets[0] == (rig.meta, "deck", "MetaController")
    assert {id(o) for o, *_ in targets} >= {id(p) for p in rig.meta.pointers.values()}
    assert "pointer" in MODULES and MODULES.index("pointer") < MODULES.index("seq_page")
    for obj, mod, cls in targets:
        assert mod in MODULES
        assert type(obj) is getattr({"deck": deckmod, "pointer": pointermod, "undo": undomod,
                                     "players": playersmod,
                                     "library": librarymod}[mod], cls)


def test_a_save_of_view_py_keeps_every_placed_node_and_the_grip_in_the_world(
        tmp_path, monkeypatch):
    """The world places a node by the kind its id names (`app.placements`),
    whatever its state's class: after a reload of view.py re-classes the
    shape's, a point cloud's and a camera's states, the next sync still
    places all three and the grip's hold on the shape stays; and a cloud
    the reload left on the old class (a reload that failed partway) keeps
    its world object, its offset, its body and its joint."""
    from hyperspace import app, grip
    from hyperspace import view as viewmod
    from hyperspace import world as worlds

    r = boot(tmp_path / "home")
    deck = r.deck
    deck.view.nodes["cloud.1"] = viewmod.CloudState()
    deck.view.nodes["camera.1"] = viewmod.CameraState()
    deck.view.nodes["cloud.2"] = old = viewmod.CloudState()
    w = worlds.World.default()
    w.sync(app.placements(deck.view))
    placed = {"shape.1", "cloud.1", "camera.1"}
    assert placed | {"cloud.2"} <= set(w.objects)
    st = grip.GripState(on=True)
    grip.apply(w, st, lambda a: False)
    joint, body = w.joints["shape.1"], w.bodies["shape.1"]
    stray = w["cloud.2"]
    stray.offset = worlds.Pose((0.2, 0.0, 0.0))
    stray_body = w.body("cloud.2")
    stray_joint = w.joint("cloud.2", worlds.Joint("hand.right", "hand.left"))
    mod = sys.modules["hyperspace.view"]
    copy = tmp_path / "view.py"
    src = (PKG / "view.py").read_text()
    copy.write_text(src)
    monkeypatch.setattr(mod, "__file__", str(copy))

    def reload(m):
        spec = importlib.util.spec_from_file_location("hyperspace.view", copy)
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, "hyperspace.view", fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    states = [deck.view.nodes[n] for n in sorted(placed)]
    kept = [(o, type(o)) for o in states]
    try:
        hot = HotReloader(lambda: [(o, "view", type(o).__name__) for o in states],
                          modules=("view",), period=0.0)
        copy.write_text(src + "\n")
        stat = copy.stat()
        os.utime(copy, (stat.st_atime, stat.st_mtime + 5))
        assert hot.poll(now=1.0) and hot.error == "", hot.error
        fresh = sys.modules["hyperspace.view"]
        assert all(type(o).__module__ == fresh.__name__ and type(o) is not cls
                   for o, cls in kept)
        assert type(old) is not fresh.CloudState          # the stray, on the old class
        w.sync(app.placements(deck.view))
        assert placed <= set(w.objects)
        assert w["cloud.2"] is stray and stray.offset.position[0] == 0.2
        assert w.bodies["cloud.2"] is stray_body and w.joints["cloud.2"] is stray_joint
        grip.apply(w, st, lambda a: False)
        assert w.joints["shape.1"] is joint and w.bodies["shape.1"] is body
    finally:
        for o, cls in kept:
            o.__class__ = cls


def test_a_save_of_the_control_api_keeps_every_client_connected(tmp_path, monkeypatch):
    """The reloader over the control server's targets: a save of
    `surface/engine.py` re-executes it and the modules after it (the
    clients device, the server) and re-classes the live surface, device and
    server; a client connected before it keeps its session and its socket,
    and its next batch lands; the lane it fed keeps its value and takes its
    next one. Each module is re-executed from a copy, as
    for deck.py above, and the classes are put back afterwards."""
    from support.wire import Engine as Rig

    from hyperspace.surface.wire import server as wire_server  # imported, so it can be reloaded
    from hyperspace.surface.wire.client import Engine

    names = ("surface.engine", "surface.device", "surface.wire.server")
    assert wire_server.__name__ == "hyperspace.surface.wire.server"
    copies = {}
    for name in names:
        mod = sys.modules[f"hyperspace.{name}"]
        copy = tmp_path / f"{name}.py"
        copy.write_text(Path(mod.__file__).read_text())
        monkeypatch.setattr(mod, "__file__", str(copy))
        copies[f"hyperspace.{name}"] = copy

    def reload(m):
        spec = importlib.util.spec_from_file_location(m.__name__, copies[m.__name__])
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, m.__name__, fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    rig = Rig(tmp_path / "home")
    live = [(o, type(o)) for o, _, _ in rig.devices.targets()]
    try:
        hot = HotReloader(rig.devices.targets, modules=names, period=0.0)
        rig.start()
        eng = Engine.connect(rig.dir, name="telephone")
        server = rig.control.io

        def lane(r):
            vec = r.router.feeds.get("control")
            return None if vec is None else float(vec[r.router.names["control"]["telephone.x"]])

        eng.ingest("x", 0.25)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and rig.frames(1, lane) is None:
            time.sleep(0.01)
        with rig.held():
            st = copies["hyperspace.surface.engine"].stat()
            os.utime(copies["hyperspace.surface.engine"], (st.st_atime, st.st_mtime + 5))
            assert hot.poll(now=1.0) and hot.error == "", hot.error
            assert type(rig.api) is sys.modules["hyperspace.surface.engine"].Surface
            assert type(server) is sys.modules["hyperspace.surface.wire.server"].Server
            assert type(rig.clients) is sys.modules["hyperspace.surface.device"].ClientsDevice
        assert eng.set("shape.1.bright", value=2.0).ok
        with rig.held() as r:
            assert r.reg["shape.1.bright"].base == pytest.approx(2.0)
            assert rig.control.io is server and list(rig.api.clients) == ["telephone"]
        assert eng.snapshot()["client"] == "telephone"
        assert rig.frames(1, lane) == pytest.approx(0.25)
        eng.ingest("x", 0.75)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and rig.frames(1, lane) != pytest.approx(0.75):
            time.sleep(0.01)
        assert rig.frames(1, lane) == pytest.approx(0.75)
        eng.close()
    finally:
        rig.close()
        for o, cls in live:
            o.__class__ = cls


def test_a_save_of_the_control_api_keeps_a_panel_session_reading_and_landing(tmp_path, monkeypatch):
    """The reloader over the control server's targets with a panel connected
    over the wire (`surface.wire.remote`): after a save of `surface/engine.py`
    re-classes the surface, the clients device and the server, the panel's
    session is the same, its reads through the mirror still follow the
    engine and its next batch lands and is answered."""
    from support.wire import Engine as Served

    from hyperspace import ui_client
    from hyperspace.surface import Command
    from hyperspace.surface.wire import server as wire_server  # imported, so it can be reloaded
    from hyperspace.surface.wire.remote import Connection, RemoteDevice, RemoteSurface

    names = ("surface.engine", "surface.device", "surface.wire.server")
    assert wire_server.__name__ == "hyperspace.surface.wire.server"
    copies = {}
    for name in names:
        mod = sys.modules[f"hyperspace.{name}"]
        copy = tmp_path / f"{name}.py"
        copy.write_text(Path(mod.__file__).read_text())
        monkeypatch.setattr(mod, "__file__", str(copy))
        copies[f"hyperspace.{name}"] = copy

    def reload(m):
        spec = importlib.util.spec_from_file_location(m.__name__, copies[m.__name__])
        fresh = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fresh)
        monkeypatch.setitem(sys.modules, m.__name__, fresh)
        return fresh

    monkeypatch.setattr(hotreload, "importlib", SimpleNamespace(reload=reload))
    served = Served(tmp_path / "home", entry={"owner": True}, meta=True)
    live = [(o, type(o)) for o, _, _ in served.devices.targets()]
    conn = None
    try:
        hot = HotReloader(served.devices.targets, modules=names, period=0.0)
        served.start()
        conn = Connection.connect(served.dir)
        api = RemoteSurface(conn)
        pc = ui_client.PanelClient(api, RemoteDevice(conn), held=lambda: False)

        def panel_frame():
            api.tick()
            pc.frame()
            return pc.base("shape.1.bright")

        for _ in range(3):
            panel_frame()
        server, cid = served.control.io, conn.id
        with served.held():
            st = copies["hyperspace.surface.engine"].stat()
            os.utime(copies["hyperspace.surface.engine"], (st.st_atime, st.st_mtime + 5))
            assert hot.poll(now=1.0) and hot.error == "", hot.error
            assert type(server) is sys.modules["hyperspace.surface.wire.server"].Server
            assert served.control.io is server and cid in served.api.clients
        heard = []
        pc.send(Command("set", "shape.1.bright", {"value": 2.0}), heard=heard.append)
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and not (panel_frame() == pytest.approx(2.0) and heard):
            time.sleep(0.005)
        assert heard and heard[0].ok, heard
        assert pc.base("shape.1.bright") == pytest.approx(2.0)
        with served.held() as r:
            assert r.reg["shape.1.bright"].base == pytest.approx(2.0)
            assert list(served.api.clients) == [cid]
    finally:
        if conn is not None:
            conn.close()
        served.close()
        for o, cls in live:
            o.__class__ = cls


def _write_bytes(root, name, data: bytes):
    f = root / f"{name}.py"
    f.write_bytes(data)
    _clock[0] += 2
    os.utime(f, (_clock[0], _clock[0]))


def test_a_save_in_its_own_coding_reloads_and_one_its_coding_cannot_read_is_said_not_raised(pkg):
    mod_a = importlib.import_module("hotpkg.mod_a")
    t = mod_a.Thing()
    r = _reloader(lambda: [(t, "mod_a", "Thing")])
    latin = ("# -*- coding: latin-1 -*-\n" + textwrap.dedent(A_V2) + "\nNAME = 'caf\xe9'\n").encode("latin-1")
    _write_bytes(pkg, "mod_a", latin)
    assert r.poll(now=1.0), r.error                    # its cookie read, not utf-8
    assert t.speak() == "new" and importlib.import_module("hotpkg.mod_a").NAME == "caf\xe9"

    _write_bytes(pkg, "mod_a", b"X = '\xff'\n")         # no cookie, and not utf-8
    assert not r.poll(now=2.0)                          # nothing raised out of the poll
    assert "mod_a" in r.error and t.speak() == "new"   # said; the last good one runs on
