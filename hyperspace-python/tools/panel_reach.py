"""List every place the control panel reaches into the engine, and every place
the engine reaches back into the panel, as one JSON document and a TSV of the
writes.

    .venv/bin/python tools/panel_reach.py OUT_DIR
    .venv/bin/python tools/panel_reach.py check       # the import wall: no reach but the named ones

The panel is `PANEL`: the `ui*.py` modules and `hands/panel.py`.
`graphview.py` is the engine's edit layer, so a call into it is an engine
site. The panel's own libraries (`LIBS`: `dkit`, `imgui_gl`,
`fonts`, and `pinch` and `multitouch`, the trackpad's input to the panel's
windows), the
control API (`API`: `surface`) and the leaves both sides call (`SHARED`:
`machinestore`, this Mac's one preference file, which the library reads
before a panel exists and the panel reads for its own settings; the standard
library alone, no engine object) are neither side. Every
other module of the package is the engine; of it, a leaf of pure functions
and constants (`PURE`: `motion`; the faces' patterns, `patterns`; a pad's
models, lanes, layout and gesture words in `pads`; a player's duty, `duty`; a band's
edges and curves, `bandshape`; the Kinects' numbers, `kinectspec` and `kinect2spec`; crop quads
as values, `cropquads`; a fitted body's joints and bounds, `bodyspec`; an
envelope's curve, `adsr`; the APC40's protocol numbers and layout,
`apc40spec`; the DDJ-FLX4's controls, `ddjflx4`; a display's surface as a value and its geometry, `surfaces`; a
control's taper, `tapers`; the instances' layouts, `field`; a group's words,
`groupwords`; a param's kind, widget and planes, `paramspec`; a node's kinds,
`nodespec`; the modulators' and the clock's words, `modspec`; the library's
kinds, `libraryspec`; the hands' words and numbers, `hands.spec`; media's
words, `media.spec`; GRAPH's model as values and the words on its pins,
`graphmodel`; Learn's wants and answers, `learnspec`; undo's settle time and
stack names, `undospec`; a route's ops and modifier kinds, `routespec`; the
supported device types, `devicecatalog`) is static to the panel, which may import it.
`engine_imports` lists every import a panel module makes of an engine module
that is none of these.

A **site** is one maximal expression the panel evaluates against the engine:
an attribute chain, a subscript or a call whose root is

- a name an import binds to an engine module or to a symbol of one
  (`routing.SCHEMA`, `Owned`);
- a handle the app hands the panel (`HANDLES`: `panel.router`,
  `self.reg`), read off a panel (`panel`, `self` inside `ui.Panel`, `p`);
- a function parameter whose name is an engine object's (`PARAMS`: `router`,
  `table`, `view`), unless its annotation names plain values alone
  (`plain`: `table: list[list[int]]` is the function's own data);
- a local bound from any of the above, in the same function (`p =
  panel.reg.get(pid)` makes `p.set(v)` a site of `p`'s class), but not
  one bound from a call into a function of the same module whose return
  annotation names plain values alone (`returns_values`: `-> list[int]`,
  never a bare `-> dict` or `-> Any`), which hands back no engine object
  whatever it was handed. The annotation is held to its body by the type
  ratchet's pyright run.

Inside a panel class other than `ui.Panel`, `self.reg` and its like
(`SELF_HANDLES`) stand for the engine object of that name, unless the class
binds the attribute itself and never from the engine (`self.seq = got["seq"]`
is the class's own number): then it is the class's own state and no site.

A site is a **write** when it is assigned, deleted, augmented or passed to
`setattr`, or when its call ends in a name `WRITE` matches; otherwise a
**read**. Its **class** comes from what its root stands for (`MODULE_CLASS`,
`HANDLE_CLASS`), refined by the attribute names on the chain (`REFINE`).
Both rules are name heuristics: a site's class and kind say what its words
say, not what it does, and the TSV lets a reader check every write.

Beside the engine sites the tool counts the panel's own flow state, the
attributes of `ui.Panel` and the module-level state the panel keeps for a
modal, a sheet, a question or a selection (`FLOW`), and every engine module
that imports the panel or reads a panel attribute (`back`).

The output is deterministic for a given tree.

**The wall** (`check`, `wall`; `tests/panel/test_import_walls.py`). The
panel reaches the engine only through the control API. No panel module
imports an engine module but `surface`, the panel's own libraries (`LIBS`),
the shared leaves (`SHARED`) and the pure leaves (`PURE`): `engine_imports` is empty. No panel module
pushes an undo step. And the panel's sites into the engine, every direct
site whose class is not ``static`` (a call into a panel helper that writes
is counted inside the helper), are exactly `EXCEPTIONS`: each a function by
its module and qualified name, how many sites it has, and the `docs/DEBT.md`
entry that says what it reads and what would end it. A new reach anywhere
breaks the wall; an exception resolved is deleted from `EXCEPTIONS`, which
the wall requires, so the list never names a reach that is gone.
"""

from __future__ import annotations

import ast
import json
import re
import sys
from collections import Counter, defaultdict, deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "hyperspace"
SCHEMA = "hyperspace.panel-reach/2"

LIBS = ("dkit", "imgui_gl", "fonts", "pinch", "multitouch")
# Leaves the engine and the panel both call, holding no engine object: neither side.
# Each is held to the standard library, the pure leaves and each other
# (tests/contracts/test_panel_reach.py).
SHARED = ("machinestore", "lights.rig")
# the control API: what the panel is meant to call, so a call into it is no reach
API = ("surface",)
# The panel's reaches into the engine the wall allows: (module, function) → (the DEBT
# entry that names it, how many sites it has). Nothing else reaches the engine.
EXCEPTIONS: dict[tuple[str, str], tuple[str, int]] = {}
# Engine leaves of pure functions and constants: every site into one is static. Each is
# held to the standard library, `PURE_LIBS` and the other leaves here
# (tests/contracts/test_panel_reach.py).
PURE = ("motion", "patterns", "pads.models", "pads.gesture", "pads.lanes", "pads.layout", "duty", "bandshape",
        "bodyspec", "cropquads", "kinectspec", "kinect2spec", "adsr", "apc40spec", "ddjflx4", "surfaces", "tapers", "field", "groupwords",
        "paramspec", "nodespec", "modspec", "libraryspec", "hands.spec", "media.spec", "graphmodel",
        "learnspec", "undospec", "routespec", "frametimes", "devicecatalog", "navtable",
        "lights.spec", "lights.params")
PURE_LIBS = ("numpy",)      # the outside libraries a pure leaf may import: no engine state


def panel_files(pkg: Path = PKG) -> list[Path]:
    return sorted(p for p in [*pkg.glob("ui*.py"), pkg / "hands" / "panel.py"] if p.exists())


def module_name(path: Path, pkg: Path = PKG) -> str:
    parts = path.relative_to(pkg).with_suffix("").parts
    return ".".join(parts[:-1] if parts[-1] == "__init__" else parts)


def is_panel(mod: str) -> bool:
    return mod.startswith("ui") and "." not in mod or mod == "hands.panel"


def is_lib(mod: str) -> bool:
    """The panel's own libraries, the control API and the shared leaves: neither side."""
    return mod.split(".")[0] in LIBS + API or mod in SHARED


# What a handle the app sets on the panel holds, by the engine area it stands for.
HANDLES = {
    "reg": "params", "registry": "params", "control": "control", "audio": "audio",
    "view": "view", "renderer": "render", "router": "routing", "learn": "learn",
    "undo": "undo", "meta_undo": "undo", "lfos": "lfo", "envs": "envelope", "seq": "sequencer",
    "deck": "deck", "meta": "deck", "pointer": "deck", "playing": "playlist",
    "library": "library", "bank": "library", "devices": "devices", "midi": "midi",
    "pad": "gamepad", "hands": "hands", "hand_settings": "hands", "media": "media",
    "canvas_tap": "outputs", "canvas": "outputs", "preview": "previews", "monitor": "previews",
    "recorder": "media", "output": "overlay", "outputs": "outputs", "displays": "displays",
    "clock": "tempo", "fade": "pacing", "watchdog": "watchdog", "render_watch": "watchdog",
    "reloader": "hotreload",
}
PANEL_ROOTS = ("panel", "pn")
# Handles any panel-side object may carry as its own attribute (`self.reg` in a panel class).
SELF_HANDLES = ("reg", "registry", "router", "table", "learn", "undo", "library", "lib",
                "deck", "meta", "clock", "lfos", "envs", "seq")
PANEL = "<panel>"   # a local that holds the panel itself

# Function parameters named for an engine object.
PARAMS = {
    "router": "routing", "table": "routing", "reg": "params", "registry": "params",
    "deck": "deck", "meta": "deck", "clock": "tempo", "lfos": "lfo",
    "envs": "envelope", "seq": "sequencer", "learn": "learn", "undo": "undo",
    "library": "library", "lib": "library", "renderer": "render",
    "devices": "devices", "media": "media", "audio": "audio", "control": "control",
    "param": "params", "prm": "params", "run": "displays",
}

CLASSES = (
    "param", "table/route", "graph", "library/file", "device", "learn", "modal/question",
    "selection/ui-state", "picture/texture", "stats/meters/lanes", "clock/tempo",
    "deck/crossfade", "undo", "static",
)

# The engine area a module stands for.
MODULE_CLASS = {
    "params": "param", "tapers": "param", "control": "param", "interfaces": "param",
    "interface_map": "param", "writes": "undo", "undo": "undo",
    "routing": "table/route", "routing_sources": "table/route", "modifiers": "table/route",
    "modbank": "table/route", "modgraph": "table/route", "lfo": "table/route",
    "envelope": "table/route", "sequencer": "table/route", "seq_page": "table/route",
    "patterns": "table/route", "bindings": "table/route", "groupwords": "table/route",
    "graph": "graph", "fx": "graph", "view": "graph", "render": "graph", "nodemode": "graph",
    "stack": "graph", "field": "graph", "fractal": "graph", "mandel": "graph", "world": "graph",
    "geometry": "graph", "surfaces": "graph", "surfacelist": "graph", "masks": "graph",
    "crops": "graph", "shapeframe": "graph", "shapestore": "graph", "placement": "graph", "framewords": "graph",
    "dream": "graph", "ghost": "graph", "hot_slots": "graph",
    "library": "library/file", "loadable": "library/file", "patches": "library/file",
    "playlist": "library/file", "filework": "library/file", "config": "library/file",
    "schema": "library/file", "offline": "library/file",
    "devices": "device", "midi": "device", "midiports": "device",
    "osc": "device", "ingest": "device", "hands": "device", "gamepad": "device", "kinect": "device",
    "apc40": "device", "poi": "device", "poi_guide": "device", "totem": "device",
    "bridge": "device", "pads": "device", "desk_heard": "device", "node_desk": "device",
    "generic": "device", "multitouch": "device", "displays": "device", "hotplug": "device",
    "bodytrack": "device", "skeleton": "device", "people": "device", "peopletrack": "device", "hwload": "device", "handmesh": "device", "handmodels": "device",
    "pinch": "device", "grip": "device", "segment": "device",
    "bandrig": "device", "idle_effects": "device", "idle_lights": "device",
    "learn": "learn",
    "outputs": "picture/texture", "previews": "picture/texture", "media_tex": "picture/texture",
    "replay": "picture/texture", "media": "picture/texture", "overlay": "picture/texture",
    "glsl": "picture/texture", "fractal_gl": "picture/texture", "copystamps": "picture/texture",
    "audio": "stats/meters/lanes", "analysis": "stats/meters/lanes",
    "analyzer": "stats/meters/lanes", "analyzer_pool": "stats/meters/lanes",
    "bands": "stats/meters/lanes", "watchdog": "stats/meters/lanes",
    "pacing": "stats/meters/lanes", "hotreload": "stats/meters/lanes",
    "tempo": "clock/tempo", "rekordboxlink": "clock/tempo",
    "deck": "deck/crossfade", "players": "deck/crossfade", "pointer": "deck/crossfade",
}
HANDLE_CLASS = {h: MODULE_CLASS.get(m, "param") for h, m in HANDLES.items()}
HANDLE_CLASS |= {"playing": "deck/crossfade", "output": "deck/crossfade"}

# Words on a chain that move a site to a narrower class, first match wins.
REFINE = (
    (re.compile(r"^(texture|tex|tex_id|thumb\w*|preview\w*|image|picture|fbo|inset)$"),
     "picture/texture"),
    (re.compile(r"^(gpu\w*|ms|fps|stats?|meter\w*|lanes?|level\w*|peak\w*|spectrum|history"
                r"|drops?|cost\w*|status|health|load)$"), "stats/meters/lanes"),
    (re.compile(r"^(bpm|beat\w*|bar\w*|phase|tempo|tap|link\w*|clock)$"), "clock/tempo"),
    (re.compile(r"^(xfade\w*|crossfade\w*|on_air|air|panel_pointer|take|swap)$"),
     "deck/crossfade"),
    (re.compile(r"^(question|ask\w*|answer\w*|modal|sheet|conflict\w*|confirm\w*)$"),
     "modal/question"),
    (re.compile(r"^(armed|arm|disarm|catch\w*)$"), "learn"),
    (re.compile(r"^(selected|selection|select\w*|page|focus)$"), "selection/ui-state"),
)

_VERBS = (
    "set", "put", "push", "pop", "add", "remove", "delete", "discard", "insert", "append",
    "extend", "clear", "update", "setdefault", "load", "save", "write", "land", "wire",
    "unwire", "arm", "disarm", "apply", "move", "rename", "toggle", "reset", "restore", "undo",
    "redo", "commit", "bind", "unbind", "spawn", "swap", "replace", "drop", "create", "new",
    "start", "stop", "play", "pause", "seek", "record", "take", "cut", "nudge", "tap", "mark",
    "step", "pick", "install", "import", "export", "copy", "paste", "duplicate", "attach",
    "detach", "enable", "disable", "resync", "rescan", "forget", "splice", "connect",
    "disconnect", "retake", "retarget", "assign", "claim", "release", "give", "grab", "hold",
    "let_go", "trigger", "fire", "send", "open", "close", "edit", "make", "declare",
    "register", "adopt", "accept", "answer", "resolve", "go", "jump", "restart", "reload",
    "sort", "reorder", "tidy", "fit", "follow", "calibrate", "press", "ride", "group",
    "ungroup", "show", "hide", "point", "park",
)
# A verb, alone or with a suffix after an underscore: `set`, `set_base`, `wire_as_saved`;
# never a longer word that starts with one (`startswith`, `settle`, `address`).
WRITE = re.compile(r"^(" + "|".join(_VERBS) + r")(_\w+)?$")
# A suffix that makes a verb a question: `wire_node_kind`, `wire_error`, `set_of`.
QUERY = re.compile(r"_(kind|kinds|of|error|errors|refusal|name|names|label|text|ok|able|for"
                   r"|key|keys|id|ids|words|why|note|notes|says|reason|takes|makes|type)$")
# Methods that change the container they are called on: a write only when the container
# is the engine's own (a chain, or a local that names one), not a copy the panel built.
CONTAINER = {"append", "add", "extend", "insert", "update", "pop", "clear", "setdefault",
             "remove", "discard", "replace", "split", "copy"}

# Panel-held flow state: a modal, a sheet, a question, a pending choice, a selection.
FLOW = re.compile(r"(modal|sheet|question|conflict|confirm|pending|picking|armed|selected"
                  r"|selection|_sel$|^page$|dialog|removal|drag|^prompt$|^pair$)")


def _pure(how: str) -> bool:
    """Whether a site's root is an import of a pure leaf (`PURE`)."""
    m = how.removeprefix("import:")
    return how.startswith("import:") and (m in PURE or m.split(".")[0] in PURE)


def _getattr(node: ast.AST) -> tuple[ast.expr, str] | None:
    """(object, name) for `getattr(object, "name"[, default])`, else None."""
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "getattr" and len(node.args) >= 2
            and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str)):
        return node.args[0], node.args[1].value
    return None


def _chain(node: ast.AST) -> tuple[ast.AST, list[str]]:
    """The root of an attribute/subscript/call chain and its attribute names, outermost
    last. `getattr(x, "name")` reads as `x.name`."""
    names: list[str] = []
    while True:
        got = _getattr(node)
        if got is not None:
            names.append(got[1])
            node = got[0]
        elif isinstance(node, ast.Attribute):
            names.append(node.attr)
            node = node.value
        elif isinstance(node, ast.Subscript):
            node = node.value
        elif isinstance(node, ast.Call):
            node = node.func
        else:
            return node, names[::-1]


# the return annotations' words that name plain values: a module's function annotated
# with these alone returns the panel's own value, whatever it was handed
SCALARS = frozenset({"int", "float", "str", "bool"})
CONTAINERS = frozenset({"list", "tuple", "dict", "set", "frozenset"})


def plain(node: ast.expr) -> bool:
    """Does annotation `node` name plain values alone: a scalar (`SCALARS`),
    None, a union of them, or a container (`CONTAINERS`) whose every element
    type is named and plain (`list[int]`, `dict[str, tuple[int, ...]]`)? A
    bare container (`dict`), `Any` or any other name could hold an engine
    object, so it is not plain."""
    if isinstance(node, ast.Name):
        return node.id in SCALARS
    if isinstance(node, ast.Constant):
        return node.value is None or node.value is Ellipsis
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return plain(node.left) and plain(node.right)
    if isinstance(node, ast.Subscript) and isinstance(node.value, ast.Name) \
            and node.value.id in CONTAINERS:
        args = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
        return all(plain(a) for a in args)
    return False


def returns_values(fn: ast.FunctionDef | ast.AsyncFunctionDef) -> bool:
    """Is `fn` annotated to return plain values alone (`plain`)?"""
    return fn.returns is not None and plain(fn.returns)


class Scan(ast.NodeVisitor):
    """One panel module's sites."""

    def __init__(self, path: Path, engine: set[str], pkg: Path = PKG):
        self.path = path
        self.mod = module_name(path, pkg)
        self.engine = engine
        self.imports: dict[str, str] = {}      # bound name -> engine module
        self.sites: list[dict] = []
        self.flow: Counter = Counter()
        self.scopes: list[dict[str, str]] = [{}]   # local name -> class
        self.aliases: list[set[str]] = [set()]     # locals bound to an engine object itself
        self.func: list[str] = ["<module>"]
        self.cls: list[str] = []
        # per open class: a `SELF_HANDLES` name the class binds on `self` → whether any
        # binding is the engine's; and the sites read through such a name
        self.own: list[dict[str, bool]] = []
        self.self_sites: list[list[tuple[str, dict]]] = []
        self.parents: dict[ast.AST, ast.AST] = {}
        self.taken: set[int] = set()
        self.panel_mods: dict[str, str] = {}   # name an import binds -> the panel module
        # ((module, name, lexical), line, caller): `lexical` for a bare name, resolved
        # against the caller's enclosing functions
        self.calls: list[tuple[tuple[str, str, bool], int, str]] = []
        self.valued: set[str] = set()          # the module's functions that return plain values

    # imports ------------------------------------------------------------
    def _engine_of(self, absolute: str) -> str | None:
        parts = absolute.split(".")
        for n in range(len(parts), 0, -1):
            cand = ".".join(parts[:n])
            if cand in self.engine:
                return cand
        return None

    def _absolute(self, mod: str | None, level: int) -> str:
        here = self.mod.split(".")[:-1]
        if level == 0:
            return (mod or "").removeprefix("hyperspace.").removeprefix("hyperspace")
        base = here[: len(here) - (level - 1)] if level > 1 else here
        return ".".join([*base, *(mod.split(".") if mod else [])])

    def visit_Import(self, node: ast.Import) -> None:
        for a in node.names:
            if a.name.split(".")[0] == "hyperspace":
                e = self._engine_of(a.name.removeprefix("hyperspace."))
                if e:
                    self.imports[a.asname or a.name.split(".")[0]] = e

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level == 0 and not (node.module or "").startswith("hyperspace"):
            return
        base = self._absolute(node.module, node.level)
        for a in node.names:
            full = f"{base}.{a.name}" if base else a.name
            if is_panel(full):
                self.panel_mods[a.asname or a.name] = full
                continue
            if is_panel(a.name) and not base:
                self.panel_mods[a.asname or a.name] = a.name
                continue
            if full in SHARED:      # a shared leaf in an engine package is not the package
                continue
            e = self._engine_of(full) or self._engine_of(base)
            if e:
                self.imports[a.asname or a.name] = e

    # scopes ---------------------------------------------------------------
    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self.cls.append(node.name)
        self.own.append({})
        self.self_sites.append([])
        self.generic_visit(node)
        own, through = self.own.pop(), self.self_sites.pop()
        mine = [site for attr, site in through if attr in own and not own[attr]]
        self.sites = [s for s in self.sites if not any(s is m for m in mine)]
        self.cls.pop()

    def _self_handle(self, names: list[str]) -> bool:
        """Is `self.<names[0]>` read through `SELF_HANDLES` in a class other than `ui.Panel`?"""
        return bool(self.cls and self.cls[-1] != "Panel" and names and names[0] in SELF_HANDLES)

    def visit_FunctionDef(self, node) -> None:
        scope: dict[str, str] = {}
        args = [*node.args.posonlyargs, *node.args.args, *node.args.kwonlyargs]
        for a in args:
            ann = ast.unparse(a.annotation) if a.annotation is not None else ""
            engine_ann = [w for w in re.findall(r"[A-Za-z_]\w*", ann)
                          if w in self.imports and not _pure("import:" + self.imports[w])]
            if "Panel" in ann:
                scope[a.arg] = PANEL
            elif engine_ann:
                m = self.imports[engine_ann[0]]
                scope[a.arg] = MODULE_CLASS.get(m) or MODULE_CLASS.get(m.split(".")[0], "param")
            elif a.arg in PARAMS and a.arg not in PANEL_ROOTS \
                    and not (a.annotation is not None and plain(a.annotation)):
                scope[a.arg] = MODULE_CLASS.get(PARAMS[a.arg], "param")
        self.scopes.append(scope)
        self.aliases.append(set(scope))
        outer = self.func[-1]
        self.func.append(f"{outer}.{node.name}" if outer != "<module>"
                         else ".".join([*self.cls, node.name]))
        for stmt in node.body:
            self.visit(stmt)
        self.func.pop()
        self.aliases.pop()
        self.scopes.pop()

    visit_AsyncFunctionDef = visit_FunctionDef

    def _local(self, name: str) -> str | None:
        for s in reversed(self.scopes):
            if name in s:
                return s[name]
        return None

    # roots -----------------------------------------------------------------
    def _root_class(self, node: ast.AST) -> tuple[str, str, list[str]] | None:
        """(how, class, names) if `node`'s chain reaches the engine."""
        root, names = _chain(node)
        if not isinstance(root, ast.Name):
            return None
        rid = root.id
        panelish = (rid in PANEL_ROOTS and self._local(rid) in (None, PANEL)) \
            or self._local(rid) == PANEL or (rid == "self" and self.cls[-1:] == ["Panel"])
        if panelish and names and names[0] in HANDLES:
            return "handle", HANDLE_CLASS[names[0]], names
        if rid == "self" and names and names[0] in SELF_HANDLES:
            return "handle", HANDLE_CLASS.get(names[0]) or MODULE_CLASS.get(
                PARAMS.get(names[0], ""), "param"), names
        if rid in ("reg", "registry") and self._local(rid) is None and rid not in self.imports:
            return "local", "param", names
        if rid in self.imports and self._local(rid) is None:
            m = self.imports[rid]
            top = m.split(".")[0]
            if m in PURE or top in PURE:
                return "import:" + m, "static", names
            cls = MODULE_CLASS.get(m) or MODULE_CLASS.get(top) or "param"
            return "import:" + m, cls, names
        loc = self._local(rid)
        if loc is not None and loc != PANEL:
            return "local", loc, names
        return None

    def _refine(self, cls: str, names: list[str], call: bool, name_used: str,
                handle: bool) -> str:
        """A narrower class from the words on the chain; a handle's own name is skipped
        (`panel.renderer` is not a picture, `r.thumbs` is)."""
        for n in names[1:] if handle else names:
            for pat, c in REFINE:
                # a device's `take` drains its input (`pinch.take`): it stays a device's
                if pat.match(n) and not (cls == "device" and c == "deck/crossfade"):
                    return c
        if not call and names and (names[-1].isupper() or names[-1][:1].isupper()):
            return "static" if cls != "picture/texture" else cls
        if not names and (name_used.isupper() or name_used[:1].isupper()) and not call:
            return "static"
        return cls

    def _record(self, node: ast.AST, write: bool, how_override: str | None = None) -> None:
        if id(node) in self.taken:
            return
        found = self._root_class(node)
        if not found:
            return
        how, cls, names = found
        root, _ = _chain(node)
        call = isinstance(node, ast.Call) and _getattr(node) is None
        last = names[-1] if names else root.id
        if write and how == "handle" and len(names) == 1 and isinstance(node, ast.Attribute):
            return   # the app handing the panel a handle: wiring, not a write
        if _pure(how):
            # a call into a pure leaf computes; assigning into the module, or changing what
            # it holds in place (`motion.SPRINGS.update`, `cache_clear`), writes it
            write = (write and not call) or (call and len(names) > 1 and (
                last in CONTAINER or last == "cache_clear"
                or bool(WRITE.match(last.lstrip("_")) and not QUERY.search(last))))
            self._site(node, how, "param" if write else "static", write, root, names, call)
            return
        if call and WRITE.match(last.lstrip("_")) and not QUERY.search(last):
            write = True
            if last in CONTAINER and how == "local" and root.id not in self.aliases[-1] \
                    and all(n in CONTAINER or n == "get" for n in names):
                write = False
        if call and not names and how.startswith("import:"):
            # a function an import binds: classify by its own name
            write = write or bool(WRITE.match(root.id.lstrip("_"))
                                  and not QUERY.search(root.id))
        cls = self._refine(cls, names, call, root.id, how == "handle")
        if cls == "static" and write:
            cls = MODULE_CLASS.get(how.removeprefix("import:"), "param")
        self._site(node, how, cls, write, root, names, call)

    def _site(self, node: ast.AST, how: str, cls: str, write: bool, root: ast.Name,
              names: list[str], call: bool) -> None:
        text = ".".join([root.id, *names]) + ("()" if call else "")
        site = {
            "module": self.mod, "line": node.lineno, "function": self.func[-1],
            "how": how, "kind": "write" if write else "read", "class": cls, "chain": text,
        }
        self.sites.append(site)
        if how == "handle" and root.id == "self" and self._self_handle(names):
            self.self_sites[-1].append((names[0], site))
        for sub in ast.walk(node):
            if sub is not node and isinstance(sub, (ast.Attribute, ast.Subscript, ast.Call)):
                r, _n = _chain(sub)
                if r is root:
                    self.taken.add(id(sub))
        self.taken.add(id(node))

    # expressions -------------------------------------------------------------
    def _outer(self, node: ast.expr) -> ast.expr:
        """The maximal chain `node` is part of."""
        cur = node
        while True:
            par = self.parents.get(cur)
            if (isinstance(par, (ast.Attribute, ast.Subscript)) and par.value is cur) or (
                    isinstance(par, ast.Call) and (par.func is cur or (
                        _getattr(par) is not None and par.args[0] is cur))):
                cur = par
            else:
                return cur

    def visit_Assign(self, node: ast.Assign) -> None:
        self.visit(node.value)
        for t in node.targets:
            self._target(t, node.value)

    def visit_AnnAssign(self, node: ast.AnnAssign) -> None:
        if node.value is not None:
            self.visit(node.value)
            self._target(node.target, node.value)

    def visit_AugAssign(self, node: ast.AugAssign) -> None:
        self.visit(node.value)
        self._target(node.target, None, aug=True)

    def visit_Delete(self, node: ast.Delete) -> None:
        for t in node.targets:
            self._target(t, None, aug=True)

    def visit_For(self, node: ast.For) -> None:
        self.visit(node.iter)
        found = self._root_class(node.iter)
        if found and _pure(found[0]):
            found = self._engine_in(node.iter)
        if found and isinstance(node.target, ast.Name):
            self.scopes[-1][node.target.id] = found[1]
        for s in [*node.body, *node.orelse]:
            self.visit(s)

    def visit_With(self, node: ast.With) -> None:
        for item in node.items:
            self.visit(item.context_expr)
        for s in node.body:
            self.visit(s)

    def _target(self, t: ast.expr, value: ast.expr | None, aug: bool = False) -> None:
        if isinstance(t, (ast.Tuple, ast.List)):
            paired = isinstance(value, ast.Tuple) and len(value.elts) == len(t.elts)
            for i, e in enumerate(t.elts):
                self._target(e, value.elts[i] if paired else
                             value if not isinstance(value, ast.Tuple) else None, aug)
            if isinstance(value, ast.Tuple) and len(value.elts) == len(t.elts):
                for e, v in zip(t.elts, value.elts):
                    self._bind(e, v)
            return
        if isinstance(t, ast.Name):
            if value is not None:
                self._bind(t, value)
            return
        if isinstance(t, (ast.Attribute, ast.Subscript)):
            root, names = _chain(t)
            if (isinstance(t, ast.Attribute) and isinstance(root, ast.Name) and root.id == "self"
                    and len(names) == 1 and self._self_handle(names) and not aug):
                own = self.own[-1]
                own[names[0]] = own.get(names[0], False) or value is None \
                    or self._engine_in(value) is not None
            if self._root_class(t):
                self._record(t, True)
            else:
                root, names = _chain(t)
                key = t.slice.value if isinstance(t, ast.Subscript) and isinstance(
                    t.slice, ast.Constant) and isinstance(t.slice.value, str) else None
                if key is not None and FLOW.search(key):
                    # a key of a state dict the panel keeps: `_state(panel)["prompt"]`
                    self.flow[key] += 1
                elif (isinstance(root, ast.Name) and (root.id in PANEL_ROOTS or root.id == "self")
                        and names and FLOW.search(names[-1])):
                    self.flow[names[-1]] += 1
            for sub in ast.walk(t):
                if isinstance(sub, ast.Subscript):
                    self.visit(sub.slice)

    def _engine_in(self, value: ast.expr) -> tuple[str, str, list[str]] | None:
        """What a name bound from `value` stands for: `value`'s own root, else the first
        root inside it. A pure leaf's root stands for nothing (what it returns is the
        panel's own value), so the search goes on past it; a call into a function of
        this module that returns plain values (`returns_values`) stands for nothing either,
        whatever it is handed, so the search skips it."""
        todo = deque([value])
        while todo:
            sub = todo.popleft()
            if (isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name)
                    and sub.func.id in self.valued and self._local(sub.func.id) is None):
                continue
            if isinstance(sub, ast.expr):
                found = self._root_class(sub)
                if found and not _pure(found[0]):
                    return found
            todo.extend(ast.iter_child_nodes(sub))
        return None

    def _bind(self, t: ast.expr, value: ast.expr) -> None:
        if not isinstance(t, ast.Name):
            return
        found = self._engine_in(value)
        if found:
            self.scopes[-1][t.id] = found[1]
            plain = isinstance(value, (ast.Attribute, ast.Subscript, ast.Name)) or (
                isinstance(value, ast.Call) and isinstance(value.func, ast.Attribute)
                and value.func.attr in ("get", "_real", "real", "param", "row", "find"))
            (self.aliases[-1].add if plain else self.aliases[-1].discard)(t.id)
        elif t.id in self.scopes[-1]:
            del self.scopes[-1][t.id]
            self.aliases[-1].discard(t.id)

    def _callee(self, f: ast.expr) -> tuple[str, str, bool] | None:
        """The panel function a call names, as (module, name, lexical): `panel._slider` is
        ("ui", "Panel._slider"), `ui_fields.row` ("ui_fields", "row"), a bare `_row`
        this module's, looked up from the caller outwards."""
        if isinstance(f, ast.Name):
            return (self.mod, f.id, True)
        if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
            rid = f.value.id
            if rid in self.panel_mods:
                return (self.panel_mods[rid], f.attr, False)
            panelish = (rid in PANEL_ROOTS and self._local(rid) in (None, PANEL)) \
                or self._local(rid) == PANEL or (rid == "self" and self.cls[-1:] == ["Panel"])
            if panelish and f.attr not in HANDLES:
                return ("ui", f"Panel.{f.attr}", False)
        return None

    def visit_Call(self, node: ast.Call) -> None:
        f = node.func
        callee = self._callee(f)
        if callee is not None:
            self.calls.append((callee, node.lineno, self.func[-1]))
        if isinstance(f, ast.Name) and f.id == "setattr" and node.args:
            tgt = node.args[0]
            if self._root_class(tgt):
                self._record(tgt, True)
        outer = self._outer(node)
        if outer is node or not isinstance(outer, ast.Call):
            self._record(outer if outer is not node else node, False)
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        self._record(self._outer(node), False)
        self.generic_visit(node)

    def visit_Subscript(self, node: ast.Subscript) -> None:
        self._record(self._outer(node), False)
        self.generic_visit(node)

    def visit_Compare(self, node: ast.Compare) -> None:
        # `pid in reg`: a membership test reads the engine object itself
        for op, right in zip(node.ops, node.comparators):
            if isinstance(op, (ast.In, ast.NotIn)) and isinstance(right, ast.Name):
                self._record(right, False)
        self.generic_visit(node)

    def visit_Name(self, node: ast.Name) -> None:
        par = self.parents.get(node)
        if isinstance(par, (ast.Attribute, ast.Subscript, ast.Call)) and \
                getattr(par, "value", getattr(par, "func", None)) is node:
            return
        if isinstance(node.ctx, ast.Load) and node.id in self.imports \
                and self._local(node.id) is None:
            self._record(node, False)

    def run(self) -> Scan:
        tree = ast.parse(self.path.read_text())
        for parent in ast.walk(tree):
            for child in ast.iter_child_nodes(parent):
                self.parents[child] = parent
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                self.visit(node)
        self.valued = {s.name for s in tree.body
                       if isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef)) and returns_values(s)}
        for stmt in tree.body:
            if not isinstance(stmt, (ast.Import, ast.ImportFrom)):
                self.visit(stmt)
        return self


def back_reaches(pkg: Path, engine: set[str]) -> list[dict]:
    """Engine modules that import the panel or read an attribute off a panel."""
    out = []
    for path in sorted(pkg.rglob("*.py")):
        mod = module_name(path, pkg)
        if mod not in engine:
            continue
        tree = ast.parse(path.read_text())
        panel_imports: Counter = Counter()
        attrs: Counter = Counter()
        for n in ast.walk(tree):
            if isinstance(n, ast.ImportFrom):
                if n.module and n.level == 0 and not n.module.startswith("hyperspace"):
                    continue
                names = ([n.module] if n.module else []) + [a.name for a in n.names]
                for nm in names:
                    leaf = nm.split(".")[-1]
                    if is_panel(leaf):
                        panel_imports[leaf] += 1
            elif isinstance(n, ast.Import):
                for a in n.names:
                    leaf = a.name.split(".")[-1]
                    if a.name.startswith("hyperspace") and is_panel(leaf):
                        panel_imports[leaf] += 1
            elif isinstance(n, ast.Attribute):
                on_panel = isinstance(n.value, ast.Name) and n.value.id == "panel"
                on_host = (isinstance(n.value, ast.Attribute) and n.value.attr == "panel"
                           and isinstance(n.value.value, ast.Name)
                           and n.value.value.id in ("h", "app"))
                if on_panel or on_host:
                    attrs[n.attr] += 1
        if panel_imports or attrs:
            out.append({"module": mod, "imports": dict(sorted(panel_imports.items())),
                        "panel_attrs": dict(sorted(attrs.items()))})
    return out


def _resolve(callee: tuple[str, str, bool], caller: str,
             writers: dict[tuple[str, str], Counter]) -> tuple[str, str] | None:
    """The writer a call names: a bare name from the caller's own scope outwards
    (a `rect` nested in one function is not another function's `rect`), a qualified
    one as written, then by its last part."""
    mod, name, lexical = callee
    tried = []
    if lexical:
        parts = caller.split(".") if caller != "<module>" else []
        tried += [".".join([*parts[:n], name]) for n in range(len(parts), -1, -1)]
    else:
        tried += [name, name.split(".")[-1]]
    for q in tried:
        if (mod, q) in writers:
            return (mod, q)
    return None


def widget_sites(scans: list[Scan], sites: list[dict]) -> list[dict]:
    """Calls into a panel function that writes the engine on the caller's behalf: a
    widget given a param id (`panel._slider("kaleido.1.zoom")`) is a write at the call,
    of the class the widget writes. Only a function that writes the engine itself is a
    writer: a page that calls a writer is not one, so a write counts once at the widget
    call and once inside the widget, and never again up the page's callers."""
    writers: dict[tuple[str, str], Counter] = defaultdict(Counter)
    for s in sites:
        if s["kind"] == "write" and s["class"] != "static":
            writers[(s["module"], s["function"])][s["class"]] += 1
    out: list[dict] = []
    seen: set[tuple] = set()
    for sc in scans:
        for callee, line, caller in sc.calls:
            hit = _resolve(callee, caller, writers)
            if hit is None or hit == (sc.mod, caller):
                continue
            key = (sc.mod, line, hit)
            if key in seen:
                continue
            seen.add(key)
            cls = writers[hit].most_common(1)[0][0]
            out.append({"module": sc.mod, "line": line, "function": caller,
                        "how": "widget", "kind": "write", "class": cls,
                        "chain": f"{hit[0]}.{hit[1]}()"})
    return out


def _imported_module(name: str, mods: set[str]) -> str:
    """The longest prefix of the dotted `name` that is a module or package of `mods`."""
    parts = name.split(".")
    for n in range(len(parts), 0, -1):
        cand = ".".join(parts[:n])
        if cand in mods:
            return cand
    return name


def allowed_import(mod: str) -> bool:
    """May a panel module import `mod`: another panel module, a panel library, the
    control API, a shared leaf or a pure leaf."""
    return is_panel(mod) or is_lib(mod) or mod in PURE


def engine_imports(pkg: Path = PKG) -> list[dict]:
    """Every import a panel module makes of an engine module that `allowed_import`
    refuses, nested imports included: one row per imported module per statement,
    with the names the statement takes from it."""
    allmods = {module_name(p, pkg) for p in pkg.rglob("*.py")} - {""}
    out: list[dict] = []
    for path in panel_files(pkg):
        mod = module_name(path, pkg)
        here = mod.split(".")[:-1]
        for n in ast.walk(ast.parse(path.read_text())):
            found: dict[str, list[str]] = defaultdict(list)
            if isinstance(n, ast.ImportFrom):
                if n.level:
                    base = ".".join([*here[: len(here) - (n.level - 1)],
                                     *(n.module.split(".") if n.module else [])])
                elif n.module == "hyperspace" or (n.module or "").startswith("hyperspace."):
                    base = (n.module or "").removeprefix("hyperspace").lstrip(".")
                else:
                    continue
                for a in n.names:
                    full = f"{base}.{a.name}" if base else a.name
                    target = _imported_module(full, allmods)
                    found[target].append("" if target == full else a.name)
            elif isinstance(n, ast.Import):
                for a in n.names:
                    if a.name.startswith("hyperspace."):
                        found[_imported_module(a.name.removeprefix("hyperspace."), allmods)].append("")
            for target, names in found.items():
                if not allowed_import(target):
                    out.append({"module": mod, "line": n.lineno, "imports": target,
                                "names": sorted(x for x in names if x)})
    return sorted(out, key=lambda r: (r["module"], r["line"], r["imports"]))


def scan(pkg: Path = PKG) -> dict:
    files = panel_files(pkg)
    allmods = {module_name(p, pkg): p for p in pkg.rglob("*.py")}
    engine = {m for m in allmods if not is_panel(m) and not is_lib(m) and m != "__init__"}
    # an engine package counts by its own name too (`media`, `hands`)
    engine |= {m.split(".")[0] for m in engine}
    engine -= {"hands.panel"}
    sites: list[dict] = []
    flow: dict[str, Counter] = {}
    imports: dict[str, list[str]] = {}
    lines: dict[str, int] = {}
    scans = []
    for f in files:
        s = Scan(f, engine, pkg).run()
        scans.append(s)
        sites += s.sites
        flow[s.mod] = s.flow
        imports[s.mod] = sorted(set(s.imports.values()))
        lines[s.mod] = len(f.read_text().splitlines())
    sites += widget_sites(scans, sites)
    sites.sort(key=lambda r: (r["module"], r["line"], r["chain"]))
    return {"sites": sites, "flow": flow, "imports": imports, "lines": lines,
            "back": back_reaches(pkg, engine)}


def summarise(res: dict) -> dict:
    sites = res["sites"]
    by_class: dict[str, Counter] = defaultdict(Counter)
    by_module: dict[str, Counter] = defaultdict(Counter)
    by_engine: Counter = Counter()
    by_how: Counter = Counter()
    func_classes: dict[str, set] = defaultdict(set)
    func_writes: Counter = Counter()
    for s in sites:
        by_class[s["class"]][s["kind"]] += 1
        by_module[s["module"]][s["class"]] += 1
        by_module[s["module"]]["_" + s["kind"]] += 1
        how = s["how"]
        by_how[how.split(":")[0]] += 1
        if how.startswith("import:"):
            by_engine[how.split(":")[1].split(".")[0]] += 1
        key = f'{s["module"]}:{s["function"]}'
        if s["class"] != "static":
            func_classes[key].add(s["class"])
        if s["kind"] == "write":
            func_writes[key] += 1
    engine_imported = sorted({m.split(".")[0] for ms in res["imports"].values() for m in ms})
    flow_total: Counter = Counter()
    for c in res["flow"].values():
        flow_total.update(c)
    wide = sorted(((len(v), k, sorted(v)) for k, v in func_classes.items()), reverse=True)[:25]
    return {
        "schema": SCHEMA,
        "panel_modules": len(res["lines"]),
        "panel_lines": sum(res["lines"].values()),
        "engine_modules_imported": engine_imported,
        "sites": len(sites),
        "reads": sum(1 for s in sites if s["kind"] == "read"),
        "writes": sum(1 for s in sites if s["kind"] == "write"),
        "by_class": {c: dict(sorted(by_class[c].items())) for c in CLASSES if c in by_class},
        "by_how": dict(sorted(by_how.items())),
        "by_engine_module": dict(sorted(by_engine.items(), key=lambda kv: (-kv[1], kv[0]))),
        "by_panel_module": {
            m: {"lines": res["lines"][m], "imports": len(res["imports"][m]),
                **dict(sorted(by_module[m].items()))}
            for m in sorted(res["lines"], key=lambda m: -sum(
                v for k, v in by_module[m].items() if not k.startswith("_")))
        },
        "widest_functions": [{"function": k, "classes": cs} for _n, k, cs in wide],
        "most_writes": [{"function": k, "writes": n}
                        for k, n in sorted(func_writes.items(), key=lambda kv: (-kv[1], kv[0]))[:25]],
        "panel_flow_state": dict(sorted(flow_total.items(), key=lambda kv: (-kv[1], kv[0]))),
        "engine_reaches_back": res["back"],
    }


def reaches(res: dict) -> Counter:
    """The panel's sites into the engine, counted by (module, function): every
    direct site whose class is not ``static``. A call into a panel function that
    writes (a ``widget`` site) is left out: the writes inside it are counted
    where they are."""
    return Counter((s["module"], s["function"]) for s in res["sites"]
                   if not s.get("how", "").startswith("widget") and s["class"] != "static")


def counts(res: dict) -> dict[str, dict[str, int]]:
    """Per panel module: its reaches (`reaches`) and its undo writes
    (`undo_writes`). A module with neither is left out."""
    out: dict[str, Counter] = defaultdict(Counter)
    for (mod, _fn), n in reaches(res).items():
        out[mod]["reaches"] += n
    for s in undo_writes(res):
        out[s["module"]]["undo"] += 1
    return {m: {"reaches": c["reaches"], "undo": c["undo"]} for m, c in sorted(out.items())}


def undo_writes(res: dict) -> list[dict]:
    """Every site where a panel module writes to undo itself. A call into a
    panel function that writes undo (a ``widget`` site) is left out: the
    write is counted inside that function."""
    return [s for s in res["sites"] if s["class"] == "undo" and s["kind"] == "write"
            and not s.get("how", "").startswith("widget")]


def wall(res: dict | None = None, pkg: Path = PKG) -> list[str]:
    """Every breach of the wall, in words; empty while it holds: an engine
    import (`engine_imports`), an undo write, a reach no exception names or
    more sites than it allows, and an exception with fewer sites than it
    names (resolved, or partly: lower or delete it)."""
    res = scan(pkg) if res is None else res
    out = [f"{r['module']}:{r['line']} imports {r['imports']}"
           + (f" ({', '.join(r['names'])})" if r["names"] else "") for r in engine_imports(pkg)]
    out += [f"{s['module']}:{s['line']} writes undo ({s['chain']})" for s in undo_writes(res)]
    got = reaches(res)
    for (mod, fn), n in sorted(got.items()):
        slug, allowed = EXCEPTIONS.get((mod, fn), (None, 0))
        if n > allowed:
            out.append(f"{mod}.{fn} reaches the engine at {n} site{'s' if n != 1 else ''}"
                       + (f", {allowed} allowed (DEBT {slug})" if slug else ", none allowed"))
    for (mod, fn), (slug, allowed) in sorted(EXCEPTIONS.items()):
        n = got.get((mod, fn), 0)
        if n < allowed:
            out.append(f"{mod}.{fn} reaches the engine at {n} of the {allowed} sites EXCEPTIONS "
                       f"allows (DEBT {slug}): lower it, or delete it once none is left")
    return out


def check() -> int:
    """The wall, said: 0 while it holds."""
    breaches = wall()
    if breaches:
        print("panel reach: the panel reaches the engine past the import wall:\n  "
              + "\n  ".join(breaches)
              + "\nreach the engine through the control API (`surface`) instead")
        return 1
    print(f"panel reach: the wall holds ({sum(n for _s, n in EXCEPTIONS.values())} reaches, "
          f"each a named exception)")
    return 0


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[1] == "check":
        return check()
    if len(argv) == 2 and argv[1] == "baseline":
        print("panel_reach.py has no baseline: the wall is `EXCEPTIONS`, exactly", file=sys.stderr)
        return 2
    if len(argv) != 2 or argv[1].startswith("-"):
        print("usage: panel_reach.py OUT_DIR | check", file=sys.stderr)
        return 2
    out = Path(argv[1])
    out.mkdir(parents=True, exist_ok=True)
    res = scan()
    summary = summarise(res)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, sort_keys=False) + "\n")
    rows = ["module\tline\tfunction\tclass\tchain"]
    rows += [f'{s["module"]}\t{s["line"]}\t{s["function"]}\t{s["class"]}\t{s["chain"]}'
             for s in res["sites"] if s["kind"] == "write"]
    (out / "writes.tsv").write_text("\n".join(rows) + "\n")
    print(f'{summary["sites"]} sites: {summary["reads"]} reads, {summary["writes"]} writes, '
          f'{len(summary["engine_modules_imported"])} engine modules imported')
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
