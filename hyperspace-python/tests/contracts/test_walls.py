"""The import walls of ARCHITECTURE, checked over the source: every module is on one side of
the patch/meta wall, a patch module reaches the meta controller only through the listed
surface, and the walls' glob keeps a split behind its wall."""

from __future__ import annotations

import ast
from pathlib import Path

import pytest
from walls import family, inside, module_of, reaches, shown

from hyperspace import app
from hyperspace.params import META_PARTS, PARTS

PKG = Path(app.__file__).resolve().parent

DECLARERS = {"continuous", "enum", "toggle", "trigger", "text", "Param"}


def _strings_of(tree: ast.Module) -> dict[str, str]:
    """`NAME = "text"` anywhere in a module: what a `group=NAME` can resolve to."""
    out = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.value, ast.Constant) \
                and isinstance(n.value.value, str):
            for t in n.targets:
                if isinstance(t, ast.Name):
                    out[t.id] = n.value.value
    return out


def declared_groups() -> set[str]:
    """Every group a declaration names in the package's source, for those no fixture
    reaches: a node that exists only once a graph names it, a device that is not here."""
    named: dict[str, str] = {}
    trees = {f: ast.parse(f.read_text()) for f in sorted(PKG.rglob("*.py"))}
    for tree in trees.values():
        for k, v in _strings_of(tree).items():
            if k.endswith("GROUP"):
                named.setdefault(k, v)
    strings = {_module_name(f): _strings_of(t) for f, t in trees.items()}
    out = set()
    for f, tree in trees.items():
        local = dict(named)
        for imported, names in _imports(f, _module_name(f)):
            got = strings.get(imported, {})
            local.update({n: got[n] for n in names if n in got})
        local.update(strings[_module_name(f)])
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            name = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if name not in DECLARERS:
                continue
            for k in n.keywords:
                if k.arg != "group":
                    continue
                if isinstance(k.value, ast.Constant) and isinstance(k.value.value, str):
                    out.add(k.value.value)
                elif isinstance(k.value, ast.Name) and k.value.id in local:
                    out.add(local[k.value.id])
    return out


def _mods(*names: str) -> set[str]:
    return set(names)


# what a patch is made of, and what draws one
PATCH_MODULES = _mods(
    "patches", "loadable", "nodemode", "graph", "schema", "framewords", "modgraph", "modifiers", "modbank",
    "lfo", "envelope", "adsr", "sequencer", "patterns", "fx", "mandel", "mandelnative", "ghost", "handmesh", "masks", "stack", "view",
    "field", "flight", "sandbox", "geometry", "catalog", "glyphs", "pickpics", "fractal", "fractal_gl", "copystamps", "ladder", "morph", "shapeframe", "shapestore", "glsl", "motion", "tapers", "render", "media_tex",
    "segment", "dream", "dreamhook", "flowhook", "accumhook", "pairhook", "stylehook", "stylework", "stylenet", "styleweights",
    "transferhook", "transferwork", "transfernet", "transferweights", "transferclip", "media", "previews", "crops", "cropquads", "paramspec", "nodespec",
    "filewatch", "gpu", "gpu.fence", "gpu.late", "gpu.upload", "gpu.budget", "gpu.defer", "glguard",
    "modspec", "routespec")
# what is set for a performance or an install
META_MODULES = _mods(
    "deck", "patchthumb", "playlist", "players", "duty", "pointer", "app", "devices", "devicecatalog", "devicesettings", "deviceentry", "groupmeta", "detected", "interface_map", "filework", "displays", "surfaces", "surfacelist", "hotplug", "control", "config", "placement", "machinestore", "metastore",
    "hotreload", "watchdog", "daemon", "panelwatch", "sourcewatch", "sources", "computers", "midisource", "apc40wire", "sourceprogram", "usbbus", "soundin", "audiosource", "kinectsource", "kinectlink", "kinectwire", "kinect2wire", "oscsource", "oscin", "leapsource", "handslink", "padsource", "padwire", "padlink", "navtable", "cli", "probe", "probe_sample", "controlwindow", "macapp", "glfwreads", "frametimes", "midiports", "midi", "actionlog", "apc40spec", "apc40", "generic", "ddjflx4", "desk_heard", "idle_effects", "idle_lights", "gamepad", "pads", "hands", "bridge",
    "osc", "ingest", "channelnative", "jointfeed", "kinect", "kinectspec", "kinect2", "kinect2spec", "skeleton", "bodynative", "bodyspec", "bodytrack", "people", "peopletrack", "hwload", "totem", "poi", "poi_guide", "overlay", "audio", "analysis", "analyzer", "analyzer_pool", "tones", "bands", "bandshape",
    "tempo", "rbscreen", "rbgrid", "rekordboxfollow", "rekordboxsource", "rekordboxlink", "feedsource", "camerasource", "ndisource", "syphonsource", "syphonsink", "lights", "lights.spec", "lights.rig", "lights.params",
    "ui_lights", "lights.source", "lights.udp", "lights.sacn", "lights.artnet", "lights.usbpro", "seq_page", "node_desk", "replay", "imgui_gl", "pinch", "multitouch", "pacing", "world", "grip",
    "interfaces", "bandrig")
# one module holding both layers' classes, which an import cannot tell apart. `META_NAMES`
# below stands guard over what a patch module takes from them. DEBT: both-layers-modules
BOTH_LAYERS = _mods("params", "routing", "routing_sources", "library", "undo", "learn",
                    "outputs", "groupwords", "hot_slots", "writes", "libraryspec",
                    "learnspec", "undospec", "listening")
# above both: the panel, the edit layer, the control API and the headless tools, which may
# read either (`dkit`: the panel's component kit, imported by the panel alone, importing nothing of
# the package's; `browser`: the browser bridge, a process of its own importing none of it;
# `panelmain`: the panel's own process, which reaches the engine over the wire alone)
ABOVE = _mods("ui", "graphview", "graphmodel", "headless", "offline", "dkit", "surface", "browser",
              "panelmain")

# The named surface: every way a patch module reaches a module of the meta controller's today,
# (module, what it imports, the names) and why. A new crossing fails the wall until it is named
# here, in review's sight
SURFACE = {
    ("nodemode", "players"): ({"NUMBERS"}, "a patch names a player, never a device (the glossary)"),
    ("ghost", "hands.core"): ({"SIDES", "default_range"},
                              "the shape of a hand: constants, read while drawing one"),
    ("ghost", "hands.spec"): ({"PALM_W"}, "likewise"),
    ("loadable", "apc40"): ({"*"}, "an old file's desk rows, spelled as the factory's (`_cc`)"),
    ("dream", "config"): ({"DEFAULTS"}, "the dream's model paths; lazily, on its worker"),
    ("stylework", "config"): ({"DEFAULTS"}, "the style's model paths; lazily, as its worker is made"),
    ("media.live", "devices"): ({"*"}, "a live source is a device kind (`Port`)"),
    ("media.feeds", "sources"): ({"*"}, "a live feed is a source of the channel's"),
    ("media.feeds", "channelnative"): ({"SAID"}, "likewise"),
    ("media.syphonservers", "sources"): ({"Hub"}, "the Syphon servers a program runs are reached as a source is"),
    ("media.syphonservers", "channelnative"): ({"SAID"}, "likewise"), ("media.publish", "sources"): ({"Hub"}, "likewise"),
    ("media.syphon", "sources"): ({"Link"}, "likewise"), ("media.syphon", "channelnative"): ({"SAID"}, "likewise"),
    ("media.record", "machinestore"): ({"*"}, "this Mac's preset and sound: the store's `record`"),
    ("media.publish", "machinestore"): ({"*"}, ("this Mac's NDI and Syphon choices per output: "
                                                 "the store's `publish` and `output.syphon_chosen`")),
    ("loadable", "graphview"): ({"*"}, "LISTED, should not cross: a new look's chain, the panel's model"),
    ("view", "world"): ({"Pose", "qmul", "rot3", "qexp", "qlog", "W_PLANES", "pair_matrix",
                         "pair_power", "pair_turn", "plane_turn", "three_part"},
                        ("a shape's placement is a world pose and its spin a quaternion pair: "
                         "the value, its quaternions and the pair's turns")),
    ("shapeframe", "world"): ({"aligned"},
                              "a shape is drawn at its world pose: the world's offset on it"),
    ("sandbox", "world"): ({"aligned"},
                           "a camera's sandbox bounds an object where it is drawn: its offset"),
    ("graph", "world"): ({"aligned"},
                         "a point cloud is drawn at its world pose: the world's offset on it"),
    ("ghost", "world"): ({"Pose", "quat_of"}, "the hands' calibration is their world pose"),
    ("ghost", "hands.room"): ({"MODES", "declare_mirror"},
                              ("the tracker's: its tracking modes' basis and the room's "
                               "mirror every hands node follows")),
    ("render", "poi"): ({"*"}, "LISTED, should not cross: the guide's state, an experiment's"),
    ("render", "poi_guide"): ({"PoiGuide"}, "LISTED, should not cross: drawn over the outputs"),
}
# The meta controller's names inside `BOTH_LAYERS`, and who may import them
META_NAMES = ("SHARED_META_", "PER_DECK_", "META_", "MetaRegistry", "MetaTable", "MetaMarks",
              "DeckMetaState", "is_shared_meta_", "is_meta_", "is_per_deck_", "meta_", "push_meta",
              "install_meta")
SURFACE_NAMES = {
    "loadable": {"SHARED_META_GROUPS": "which groups a file's values may not hold",
               "is_meta_id": "a route's row goes on to the referee, in its words",
               "meta_row_refusal": "a save filters a row no load would land"},
    "patches": {"meta_refusal": "a patch file naming a meta param is refused"},
    "nodemode": {"meta_refusal": "a node's meta params fill no degree of freedom"},
}
# …and the handles at run time.
META_ATTRS = {"meta", "decks", "meta_stack", "push_meta", "players", "session", "meta_reg", "meta_table"}
SURFACE_ATTRS = {
    ("dream", "w.meta"): "not ours: a model file's download record",
    ("segment", "w.meta"): "not ours: a model file's download record",
}


def _module_name(f: Path) -> str:
    return str(f.relative_to(PKG))[:-3].replace("/", ".").removesuffix(".__init__")


def _home(mod: str) -> str | None:
    """The classified name `mod` falls under (`media.live` under `media`; `ui_graph`
    under `ui`), or None when it is in no list."""
    head = mod.split(".")[0]
    if head.startswith("ui_"):
        head = "ui"
    every = PATCH_MODULES | META_MODULES | BOTH_LAYERS | ABOVE
    return head if head in every else None


def _modules() -> list[str]:
    return [m for m in map(_module_name, sorted(PKG.rglob("*.py"))) if m != "__init__"]


def _imports(f: Path, mod: str):
    """(module imported, [names]) for each relative import of `f`, lazy ones too; `from . import
    x` is `x`, with "*" as its names, since what is used of it is an attribute."""
    pkg = mod.split(".")[:-1]
    if f.name == "__init__.py":
        pkg = mod.split(".")
    for n in ast.walk(ast.parse(f.read_text())):
        if isinstance(n, ast.ImportFrom) and n.level > 0:
            base = pkg[: len(pkg) - (n.level - 1)]
            if n.module:
                yield ".".join([*base, n.module]), [a.name for a in n.names]
            else:
                for a in n.names:
                    yield ".".join([*base, a.name]), ["*"]


def test_every_module_is_on_one_side_of_the_patch_meta_wall():
    """A new module says which side it is on, or fails here; every declared group is in one
    part; the parts are the patch and meta layers and no others."""
    assert not [m for m in _modules() if _home(m) is None]
    sides = (PATCH_MODULES, META_MODULES, BOTH_LAYERS, ABOVE)
    assert sum(map(len, sides)) == len(set().union(*sides))
    seen: dict[str, str] = {}
    for name, groups in PARTS.items():
        for g in groups:
            assert g not in seen, f"{g} is in {seen[g]} and {name}"
            seen[g] = name
    assert {*META_PARTS, "patch"} == set(PARTS), "two layers and no others"
    groups = declared_groups()
    assert {"totem", "poi", "deck", "preset", "output", "hands", "switch"} <= groups
    every = {g for gs in PARTS.values() for g in gs}
    assert not groups - every, sorted(groups - every)


def test_a_patch_module_reaches_the_meta_controller_only_through_the_surface():
    """Fails on a crossing not listed, and on a listed one that has gone, so the lists stay
    what crosses today. `ABOVE` is walled too: no patch module imports the panel."""
    crossings: dict[tuple[str, str], set[str]] = {}
    taken: dict[str, set[str]] = {}
    handles = set()
    for f in sorted(PKG.rglob("*.py")):
        mod = _module_name(f)
        if _home(mod) not in PATCH_MODULES:
            continue
        for imported, names in _imports(f, mod):
            if _home(imported) in META_MODULES or _home(imported) in ABOVE:
                crossings.setdefault((mod, imported), set()).update(names)
            if _home(imported) in BOTH_LAYERS:
                hit = {n for n in names if n.startswith(META_NAMES)}
                if hit:
                    taken.setdefault(mod, set()).update(hit)
        for n in ast.walk(ast.parse(f.read_text())):
            if isinstance(n, ast.Attribute) and n.attr in META_ATTRS:
                handles.add((mod.split(".")[0], ast.unparse(n)))
    assert set(crossings) == set(SURFACE), set(crossings) ^ set(SURFACE)
    for key, names in crossings.items():
        allowed, why = SURFACE[key]
        assert why and ("*" in allowed or names <= allowed), (key, names)
    assert taken == {m: set(names) for m, names in SURFACE_NAMES.items()}
    assert handles == set(SURFACE_ATTRS), handles ^ set(SURFACE_ATTRS)


# ---- the walls' glob: a split stays behind its wall ----

@pytest.fixture
def pkg(tmp_path):
    for name in ("audio.py", "audio_capture.py", "audiobook.py", "audio/__init__.py",
                 "audio/deep/x.py", "other.py"):
        f = tmp_path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text("")
    return tmp_path


def test_the_import_scanner_reads_every_shape_of_import(pkg):
    f = pkg / "audio/deep/x.py"
    f.write_text(
        "import os\nimport hyperspace.ui.x\nfrom hyperspace import tapers\nfrom .. import sib\n"
        "from ...ui_pane import y\nfrom hyperspace.deck import d\n"
        "def later():\n    import glfw\n    from . import near\n"
        "class C:\n    from .kid import z\n")
    assert [(r.ours, r.lazy) for r in reaches(f, pkg)] == [
        (None, False), (("ui", "x"), False), (("tapers",), False), (("audio", "sib"), False),
        (("ui_pane",), False), (("deck",), False), (None, True), (("audio", "deep", "near"), True),
        (("audio", "deep", "kid"), False)]
    assert inside(pkg / "audio.py", "tapers", 1, pkg) == ("tapers",)
    assert inside(pkg / "audio_capture.py", "ui.x", 1, pkg) == ("ui", "x")
    assert inside(pkg / "audio/deep/x.py", "y", 1, pkg) == ("audio", "deep", "y")
    assert inside(pkg / "audio/deep/x.py", "ui", 3, pkg) == ("ui",)
    assert inside(pkg / "audio/__init__.py", "y", 1, pkg) == ("audio", "y")
    assert inside(pkg / "audio.py", "ui", 2, pkg) is None
    assert module_of(pkg / "audio/__init__.py", pkg) == ("audio",)


def test_a_wall_names_a_stem_its_splits_stay_behind_and_a_missing_one_fails_by_name(pkg):
    assert [shown(f, pkg) for f in family("audio", pkg)] == [
        "audio/__init__.py", "audio/deep/x.py", "audio.py", "audio_capture.py"]
    # family runs while pytest collects, so it can't raise: the tests reading it fail by name
    assert family("gone", pkg) == [pkg / "gone.py"]
    assert not family("gone", pkg)[0].is_file()
    for stem in ("audio", "analysis", "analyzer", "bands", "offline", "envelope",
                 "tempo", "lfo", "routing", "routing_sources", "library", "hands",
                 "schema", "framewords", "loadable", "patches"):
        assert all(f.is_file() for f in family(stem)), stem
