"""Everything live enters the engine by one channel, and nothing goes round it.

The channel is the control API: a client's commands land through `surface`. A
road round it is a place that reads hardware, or writes a param, fires a trigger, feeds a
lane or completes a Learn, and is neither the channel nor a named internal of the engine (a
load, an undo, a macro: `INTERNAL`). The scan below finds them in the source, by name:

- a **write**: a call that has the shape of one of `Param`'s own (`WRITES`), or the function
  itself handed on uncalled (`HANDED_ON`), on an object that is not known to be something
  else (`OBJECTS`);
- a **feed** into the lanes routes read, or one of the router's own entrances (`ENTRANCES`);
- a **Learn** completed (`LEARNS`);
- a call to a module's function that does one of these, so a new caller of
  `routing.act` counts as much as a new `p.fire()` does;
- an import of a **library** that is not known to read no live input (`QUIET`), a library
  loaded by path, or a socket;
- a **class for one kind of device** (`devices.kinds`).

It refuses by default: a site in a function no list names fails, and so does a library
nothing here has judged. `ROADS`, `LIBRARIES` and `KINDS` are the exceptions
(DEBT ``roads-round-the-channel``). Their counts may fall, never rise, and one that fell
fails until its number here is lowered.

What it cannot see: an attribute of an engine object written directly where a param reads
it, a param reached by `getattr` with a computed name, and what a device class publishes for
others to read (a point cloud, a body), for which its class stands in `KINDS`. The panel
runs in another process and has a wall of its own (`tests/panel/test_import_walls.py`).
"""

from __future__ import annotations

import ast
import re
import sys
from collections import Counter
from collections.abc import Iterator
from collections.abc import Set as AbstractSet
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PKG = ROOT / "hyperspace"

# not the engine's process: the panel, its own libraries, the browser bridge, and a
# source's program (`SOURCES`, which no module of the engine may import)
SOURCES = ("rbscreen", "rbgrid", "rekordboxfollow", "rekordboxsource",
           "lights/source", "lights/udp", "lights/sacn", "lights/artnet", "lights/usbpro")
ELSEWHERE = re.compile(r"(ui(_\w+)?|panelmain|imgui_gl|pinch|multitouch|hands/panel|" + "|".join(SOURCES)
                       + r")\.py|(dkit|browser|fonts)/.*")
REGISTRY = "params.py"          # what the writes are made of

# `Param`'s writers, with how many arguments each takes
WRITES = {"set": (1, 1), "set_norm": (1, 1), "set_value": (1, 1), "set_position": (1, 1),
          "nudge": (1, 1), "scale": (1, 1), "step": (0, 1), "cycle": (0, 1), "toggle": (0, 0),
          "follow": (1, 1), "fire": (0, 0), "held": (1, 1), "save_into": (1, 1),
          "touched": (1, 1), "put": (1, 1), "restore": (1, 1)}
# …and those that count when handed on uncalled; the others are ordinary names of data too
HANDED_ON = ("set", "set_norm", "set_value", "set_position", "nudge", "toggle", "fire",
             "save_into", "touched")
FED = re.compile(r"\b(router|sources?|src)$")       # what `x.labels[…] =` publishes a lane on
LEARNS = ("learn_control", "learn_pad_button", "learn_source", "learn_pair")

# objects with a method of a writer's name that are no param: (receiver, method) as written
OBJECTS = {
    ("s", "follow"), ("meta_table", "follow"), ("src", "follow"),    # a table's session and sources
    ("declare_mirror(reg)", "follow"), ("st", "follow"),             # the hands' mirror; a follower
    ("room", "set"),                                                 # the mirror's own cell
    ("bank", "set"), ("self.banks()[scheme]", "set"),                # which modulators a patch has
    ("audio", "step"), ("chain", "step"), ("playing", "step"),
    ("self.surface", "step"), ("g", "step"),
    ("env", "fire"), ("clock", "nudge"),                             # a param's own declaration
    ("k", "held"),                                                   # a key source's clock
    ("self._q", "put"), ("self.asks", "put"), ("closer", "put"), ("self._closer()", "put"),
    ("self._jobs", "put"), ("w.jobs", "put"), ("self.free", "put"), ("self._free", "put"),
    ("self._requests", "put"),                                       # queues between threads
    ("self._latest", "put"), ("pic", "put"),                         # a picture handed over
    ("self.table.inputs", "put"), ("self.inputs", "put"),            # which lane each named input is
    ("rec", "put"), ("self.recorder", "put"), ("self.log", "put"), ("self._queue", "put"),   # the action log's
    ("gs", "put"), ("marks", "put"), ("self.aside", "put"), ("players", "put"),   # what an undo keeps
    ("F", "pad"),                                                    # torch's, a picture's edges
    ("fronting", "restore"),                                         # the window in front
    ("self.an", "feed"), ("an", "feed"), ("self._mixer()", "feed"), ("self.decoder", "feed"),
}


# ---- the lists ----

# the engine changing its own state, and the channel landing a command: function → what it is
INTERNAL: dict[str, str] = {
    "surface/engine.py:Surface._check": "a client's command", "surface/engine.py:Surface._glide": "a client's command",
    "surface/engine.py:_set": "a client's command", "surface/engine.py:_nudge": "a client's command",
    "surface/glide.py:Glide.step": "a client's ramp", "surface/learns.py:check": "a client's command",
    "undo.py:Undo._restore": "an undo", "deck.py:LayoutMarks.before": "an undo",
    "library.py:Library.restore": "a load", "library.py:MetaState._apply": "a load",
    "library.py:MetaState.remark": "a load", "loadable.py:LoadedPatch._land_fractal": "a load",
    "loadable.py:LoadedPatch._restore": "a load", "groupmeta.py:land": "a group's load",
    "app.py:main": "a launch flag", "app.py:run": "the launch",
    "app.py:_share_experiments": "the totem and the poi declared", "app.py:_step_world": "the grip's lanes", "control.py:Control._set": "an analyzer's reset",
    "control.py:Control.append_band": "a band added", "deck.py:MetaController._write_fader": "a timed crossfade",
    "displays.py:Running.tick": "a display's row", "mandel.py:declare": "a param that writes others",
    "graphview.py:Edit._setter": "a GRAPH edit", "graphview.py:Edit.bind_lane": "a GRAPH edit",
    "graphview.py:_set_after_landing": "a GRAPH edit", "graphview.py:_set_delay_after_landing": "a GRAPH edit",
    "graphview.py:_set_params_after_landing": "a GRAPH edit", "graphview.py:land_spawn_meta": "a GRAPH edit",
    "graphview.py:render_channel_switch": "a GRAPH edit", "graphview.py:Edit.switch_channels": "a GRAPH edit",
    "graphview.py:Edit._pair_step_row": "a GRAPH edit", "graphview.py:Edit.spawn": "a GRAPH edit",
    "graphview.py:_feedback_starter": "a GRAPH edit", "graphview.py:_hands_starter": "a GRAPH edit",
    "graphview.py:_switch_on": "a GRAPH edit", "graphview.py:add_picked": "a GRAPH edit",
    "graphview.py:render_starter": "a GRAPH edit",
    "fractal.py:_land": "a dive's own flight", "fractal.py:centre": "a dive's own flight",
    "fractal.py:fold_flight": "a dive's own flight", "fractal.py:go_inside": "a dive's own flight",
    "fractal.py:go_outside": "a dive's own flight", "fractal.py:step": "a dive's own flight",
    "routing.py:Router.follow_macros": "a macro", "routing.py:Router._turn": "a route",
    "routing.py:Router.feed": "the lanes' store", "modbank.py:Bank.publish": "a modulator's lanes",
    "tempo.py:Clock.publish": "the clock's lanes",
    "sequencer.py:Sequencer.publish": "the sequencer's lanes", "grip.py:publish": "the grip's lanes",
    "world.py:turn_params": "how a turn is put on three params: its callers count",
}

# the roads round the channel: function → how many sites, whose input it is
ROADS: dict[str, tuple[int, str]] = {
    "app.py:Mouse.poll": (4, "the output windows"),
    "app.py:_ride_depth": (1, "the output windows"),
    "app.py:_zoom_about": (3, "the output windows"),
    "app.py:frame": (3, "the output windows"),
    "audio.py:AudioEngine.publish": (3, "sound"),
    "bridge.py:Bridge.publish": (2, "a MIDI bridge"),
    "bridge.py:Bridge.receive": (2, "a MIDI bridge"),
    "devices.py:DeviceRegistry.feed": (1, "every device"),
    "devices.py:PadDevice._feed_extras": (4, "a pad"),
    "devices.py:PadDevice._totem": (2, "a pad"),
    "devices.py:PadDevice.act": (4, "a pad"),
    "devices.py:PadDevice.learn": (2, "a pad"),
    "gamepad.py:Pad.publish": (1, "a pad"),
    "gamepad.py:learn_from": (5, "a pad"),
    "gamepad.py:publish": (6, "a pad"),
    "gamepad.py:ride_depth": (1, "a pad"),
    "gamepad.py:steer": (4, "a pad"),
    "hands/core.py:HandsIO._learn": (1, "the hands"),
    "hands/core.py:HandsIO._publish": (4, "the hands"),
    "hands/core.py:HandsIO.poll": (2, "the hands"),
    "ingest.py:Lanes.learn": (1, "the DAW plugin"),
    "ingest.py:Lanes.publish": (4, "the DAW plugin"),
    "kinect2.py:Kinect2Device.feed": (4, "a Kinect"),
    "midi.py:MidiIO._apply": (11, "a MIDI desk"),
    "midi.py:MidiIO._fine_move": (2, "a MIDI desk"),
    "midi.py:MidiIO._fine_press": (2, "a MIDI desk"),
    "midi.py:MidiIO._fire_holds": (2, "a MIDI desk"),
    "midi.py:MidiIO._glide": (1, "a MIDI desk"),
    "midi.py:MidiIO._handle": (1, "a MIDI desk"),
    "midi.py:MidiIO._learned": (1, "a MIDI desk"),
    "midi.py:MidiIO._let_go_held": (2, "a MIDI desk"),
    "midi.py:MidiIO._rest": (2, "a MIDI desk"),
    "midi.py:MidiIO._save_tap": (1, "a MIDI desk"),
    "midi.py:MidiIO._settle_heard": (1, "a MIDI desk"),
    "osc.py:OscDevice._let_go": (1, "OSC"),
    "osc.py:OscDevice.act": (1, "OSC"),
    "osc.py:OscDevice.feed": (6, "OSC"),
    "osc.py:OscDevice.learn": (2, "OSC"),
    "osc.py:fire": (5, "OSC"),
    "poi.py:_buttons": (1, "the poi"),
    "poi.py:_release": (2, "the poi"),
    "poi.py:_write": (3, "the poi"),
    "poi.py:register": (2, "the poi"),
    "poi.py:step": (4, "the poi"),
    "routing.py:Router._let_go_pad": (1, "keys and pads"),
    "routing.py:Router._pair_step": (1, "keys and pads"),
    "routing.py:Router.keys": (1, "keys and pads"),
    "routing.py:Router.pad": (9, "keys and pads"),
    "routing.py:Router.pad_left": (1, "keys and pads"),
    "routing.py:Router.pad_lost": (3, "keys and pads"),
    "routing.py:act": (5, "keys and pads"),
    "routing.py:land": (4, "keys and pads"),
    "routing.py:let_go_lost": (1, "keys and pads"),
    "routing.py:press_momentary": (2, "keys and pads"),
    "surface/wire/server.py:Server._handle": (1, "a panel's keys, a plugin's lanes"),
    "surface/wire/server.py:Server._put": (1, "a panel's keys, a plugin's lanes"),
    "totem.py:_buttons": (2, "the totem"),
    "totem.py:_give_back_pan": (1, "the totem"),
    "totem.py:_pan": (1, "the totem"),
    "totem.py:_set": (1, "the totem"),
    "totem.py:keep_turn": (1, "the totem"),
    "totem.py:register": (3, "the totem"),
    "totem.py:reset": (3, "the totem"),
    "totem.py:step": (6, "the totem"),
}

# libraries that read no live input
QUIET = {"numpy", "moderngl", "OpenGL", "PIL", "pillow_heif", "fontTools", "soundfile", "orjson",
         "setproctitle", "torch", "torchvision", "imgui_bundle", "Foundation", "Vision"}
# …and those that could, in a file that reads none with them: file → libraries, what for
LOADS: dict[str, tuple[set[str], str]] = {
    "bodynative.py": ({"ctypes.CDLL"}, "our own compiled code"),
    "mandelnative.py": ({"ctypes.CDLL"}, "our own compiled code"),
    "gpu/fence.py": ({"ctypes.CDLL"}, "OpenGL"),
    "hwload.py": ({"ctypes.CDLL", "objc"}, "how busy the Mac is"),
    "overlay.py": ({"objc"}, "the output window's own look"),
    "peopletrack.py": ({"Quartz", "objc"}, "a picture handed to Vision"),
    "segment.py": ({"Quartz", "objc"}, "a picture handed to Vision"),
    "routing_sources.py": ({"glfw"}, "the keys' names"),
    "media/proxy.py": ({"av"}, "a file"), "media/thumbs.py": ({"av"}, "a file"),
    "media/video.py": ({"av"}, "a file"), "media/mixer.py": ({"sounddevice"}, "sound out"),
    "media/record.py": ({"av"}, "a recording written"),
    "media/publish.py": ({"cyndilib", "objc", "socket", "syphon"}, "pictures sent out"),
    "surface/wire/server.py": ({"zmq"}, "the channel"), "surface/wire/client.py": ({"zmq"}, "the channel"),
    "surface/wire/remote.py": ({"zmq"}, "the channel"),
}
# the engine's own readers of live input: file → libraries, whose input it is
LIBRARIES: dict[str, tuple[set[str], str]] = {
    "apc40.py": ({"mido"}, "a MIDI desk"),
    "app.py": ({"glfw"}, "the output windows"),
    "audio.py": ({"sounddevice"}, "sound"),
    "bridge.py": ({"mido"}, "a MIDI bridge"),
    "detected.py": ({"glfw", "libusb_package", "usb"}, "what is plugged in"),
    "gamepad.py": ({"glfw", "libusb_package", "usb"}, "a pad"),
    "glfwreads.py": ({"ctypes.CDLL"}, "the output windows"),
    "hands/core.py": ({"leap", "mido"}, "the hands"),
    "hands/signal.py": ({"mido"}, "the hands over MIDI"),
    "kinect.py": ({"ctypes.CDLL"}, "a Kinect"),
    "kinect2.py": ({"ctypes.CDLL"}, "a Kinect"),
    "linkfollow.py": ({"socket"}, "Link's tempo"),
    "media/camera.py": ({"AVFoundation", "av", "objc"}, "cameras"),
    "media/live.py": ({"import_module"}, "cameras, NDI and Syphon"),
    "media/ndi.py": ({"cyndilib"}, "NDI"),
    "media/record.py": ({"sounddevice"}, "a sound input recorded"),
    "media/syphon.py": ({"CoreFoundation", "objc", "syphon"}, "Syphon"),
    "midi.py": ({"mido"}, "a MIDI desk"),
    "midiports.py": ({"ctypes.CDLL", "mido"}, "MIDI ports"),
    "osc.py": ({"pythonosc", "socket"}, "OSC"),
    "pads/hid.py": ({"ctypes.CDLL", "hid"}, "a pad"),
}

# the device classes in the engine, by kind
KINDS = {"midi", "gamepad", "hands", "bridge", "midi-out", "osc", "cloud", "kinect", "kinect2", "ndi",
         "syphon", "camera", "audio-in", "analyzer", "control"}


# ---- the scan ----

@cache
def files() -> dict[str, ast.Module]:
    """The engine's modules, by path in the package."""
    out = {}
    for p in sorted(PKG.rglob("*.py")):
        rel = p.relative_to(PKG).as_posix()
        if not ELSEWHERE.fullmatch(rel):
            out[rel] = ast.parse(p.read_text(encoding="utf-8"))
    return out


def scoped(tree: ast.AST, inside: str = "") -> Iterator[tuple[str, ast.AST]]:
    """Every node with the outermost function (or method) it is in: `Router.pad`, `act`."""
    for n in ast.iter_child_nodes(tree):
        name = inside
        if isinstance(n, ast.ClassDef) and not (inside and not inside.endswith(".")):
            name = f"{inside}{n.name}."
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and (not inside or inside.endswith(".")):
            name = inside + n.name
        yield name.rstrip("."), n
        yield from scoped(n, name)


def imported(rel: str, tree: ast.Module) -> tuple[dict[str, tuple[str, str]], dict[str, str]]:
    """(name → the package's file and the name there, name → the package's file it is)."""
    here = rel.split("/")[:-1]
    names, mods = {}, {}
    for n in ast.walk(tree):
        if not isinstance(n, ast.ImportFrom) or not n.level:
            continue
        base = here[: len(here) - n.level + 1]
        for a in n.names:
            if n.module:
                names[a.asname or a.name] = ("/".join([*base, *n.module.split(".")]) + ".py", a.name)
            mods[a.asname or a.name] = "/".join([*base, *(n.module or "").split("."), a.name]).replace("//", "/").strip("/") + ".py"
    return names, mods


def _write(n: ast.AST, called: set[int]) -> bool:
    """Is `n` a write, a feed or a Learn, by its shape?"""
    if isinstance(n, ast.Assign):
        return any(isinstance(t, ast.Subscript) and isinstance(t.value, ast.Attribute)
                   and t.value.attr in ("feeds", "labels", "rests", "names")
                   and FED.search(ast.unparse(t.value.value)) for t in n.targets)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
        on, attr = n.func.value, n.func.attr
        called.add(id(n.func))
        mine = isinstance(on, ast.Name) and on.id == "self"      # (only params.py has a Param's self)
        if attr not in WRITES and attr not in LEARNS and attr not in ("feed", "pad", "keys"):
            return False
        if (ast.unparse(on), attr) in OBJECTS:
            return False
        if attr in LEARNS or attr == "feed":
            return not mine
        if attr in ("pad", "keys"):                              # `Router`'s, a panel's keys
            return bool(n.args) and not mine
        if attr == "put" and ast.unparse(on).endswith("lanes"):
            return True
        lo, hi = WRITES.get(attr, (1, 0))
        plain = not n.keywords or attr == "restore"
        return lo <= len(n.args) <= hi and plain and not mine
    if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Load) and n.attr in HANDED_ON:
        return (id(n) not in called and not (isinstance(n.value, ast.Name) and n.value.id == "self")
                and (ast.unparse(n.value), n.attr) not in OBJECTS)
    return False


def sites(trees: dict[str, ast.Module], roads: AbstractSet[str]) -> Counter[str]:
    """How many times each function goes round: ``midi.py:MidiIO._apply`` → n. A call to a
    module's function that has a site is one; so is, all the way up, one to one of `roads`."""
    got: Counter[str] = Counter()
    calls: list[tuple[str, str]] = []                      # (caller, callee) between our functions
    for rel, tree in trees.items():
        if rel == REGISTRY:
            continue
        names, mods = imported(rel, tree)
        own = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
        called: set[int] = set()
        for name, n in scoped(tree):
            where = f"{rel}:{name}"
            if _write(n, called):
                got[where] += 1
            f = n.func if isinstance(n, ast.Call) else None
            if isinstance(f, ast.Name) and f.id in names:
                calls.append((where, ":".join(names[f.id])))
            elif isinstance(f, ast.Name) and f.id in own:
                calls.append((where, f"{rel}:{f.id}"))
            elif isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name) and f.value.id in mods:
                calls.append((where, f"{mods[f.value.id]}:{f.attr}"))
    writers, done = set(got), set()
    while writers - done:
        new = writers - done
        done |= new
        for caller, callee in calls:
            if callee in new:
                got[caller] += 1
                if caller in roads:
                    writers.add(caller)
    return got


@cache
def engine() -> tuple[Counter[str], dict[str, set[str]]]:
    """The engine's own `sites` and `libraries`."""
    return sites(files(), set(ROADS)), libraries(files())


def libraries(trees: dict[str, ast.Module]) -> dict[str, set[str]]:
    """What each file reaches outside the package and the standard library; a library loaded
    by path is ``ctypes``, one named at run time ``import_module``, a socket ``socket``."""
    out: dict[str, set[str]] = {}
    for rel, tree in trees.items():
        got = set()
        for n in ast.walk(tree):
            if isinstance(n, ast.Import):
                got |= {a.name.split(".")[0] for a in n.names}
            elif isinstance(n, ast.ImportFrom) and not n.level and n.module:
                got.add(n.module.split(".")[0])
            elif isinstance(n, ast.Attribute) and n.attr in ("CDLL", "import_module"):
                got.add("ctypes.CDLL" if n.attr == "CDLL" else n.attr)
            elif (isinstance(n, ast.Call) and ast.unparse(n.func) == "live.need"
                    and isinstance(n.args[0], ast.Constant)):
                got.add(str(n.args[0].value))              # (a live source's, imported when it opens)
        got = {m for m in got if m in ("socket", "ctypes.CDLL", "import_module")
               or m not in sys.stdlib_module_names}
        if got:
            out[rel] = got
    return out


# ---- what must hold ----

def _reads(rel: str, libs: set[str]) -> set[str]:
    """`libs` but those known to read nothing live there."""
    return libs - QUIET - LOADS.get(rel, (set(), ""))[0]


ADVICE = ("Send it through the control API as a client's command, or a lane it declares "
          "(ARCHITECTURE, \"One way in\"); or, where the engine is changing its own state, "
          "name the function in INTERNAL with what it is.")


def test_nothing_new_goes_round_the_channel():
    got = {k: n for k, n in engine()[0].items() if k not in INTERNAL}
    new = {k: n for k, n in got.items() if k not in ROADS}
    grew = {k: (n, ROADS[k][0]) for k, n in got.items() if k in ROADS and n > ROADS[k][0]}
    assert not new, f"these write a param, fire a trigger, feed a lane or complete a Learn: {new}. {ADVICE}"
    assert not grew, f"more of it in a road that only shrinks (now, allowed): {grew}. {ADVICE}"


def test_nothing_new_reads_hardware_in_the_engine():
    got = {f: _reads(f, libs) for f, libs in engine()[1].items()}
    new = {f: sorted(libs - LIBRARIES.get(f, (set(), ""))[0]) for f, libs in got.items()}
    new = {f: libs for f, libs in new.items() if libs}
    assert not new, (f"libraries nothing has judged: {new}. One that reads a device belongs in a client "
                     "of the control API; one that reads no live input goes in QUIET or LOADS.")


def test_the_engine_imports_no_sources_program():
    theirs = {f"{s}.py" for s in SOURCES}
    got = {rel: sorted(theirs & {*(f for f, _ in names.values()), *mods.values()})
           for rel, tree in files().items() for names, mods in [imported(rel, tree)]}
    assert not {rel: g for rel, g in got.items() if g}


def test_no_new_class_for_one_device():
    from hyperspace import devices
    assert set(devices.kinds()) <= KINDS, "a new device is a client that declares ports, not a class here"


def test_the_roads_only_shrink():
    got, libs = engine()
    fell = {k: (got[k], n) for k, (n, _) in ROADS.items() if got[k] < n}
    assert not fell, f"lower these in ROADS, or take them out (now, allowed): {fell}"
    gone = {f: sorted(l - _reads(f, libs.get(f, set()))) for f, (l, _) in LIBRARIES.items()}
    assert not any(gone.values()), f"take these out of LIBRARIES: { {f: g for f, g in gone.items() if g} }"
    from hyperspace import devices
    assert set(devices.kinds()) >= KINDS, "take the kinds that are gone out of KINDS"


def test_what_is_named_internal_is_there():
    got, libs = engine()
    assert not [k for k in INTERNAL if not got[k]], "these write nothing now: take them out of INTERNAL"
    assert not [f for f, (l, _) in LOADS.items() if not l <= libs.get(f, set())], "LOADS names what is gone"
    assert not INTERNAL.keys() & ROADS.keys()


def test_the_roads_wait_on_a_debt_entry():
    debt = (ROOT / "docs" / "DEBT.md").read_text(encoding="utf-8")
    assert "### roads-round-the-channel\n" in debt or not (ROADS or LIBRARIES)


# ---- the scan itself: each way round is seen, and what is not one is not ----

def _scan(source: str, roads: AbstractSet[str] = frozenset(), **others: str) -> dict[str, int]:
    trees = {"new.py": ast.parse(source)} | {f"{k}.py": ast.parse(v) for k, v in others.items()}
    return dict(sites(trees, roads))


def test_the_scan_sees_each_way_round():
    for line in ("reg['a.b'].set(1.0)", "p.set_norm(u)", "p.nudge(d)", "p.fire()", "p.toggle()", "p.step()",
                 "p.put(v)", "reg.restore(values, trims=t)", "later(p.fire)", "go = p.set",
                 "router.feed('axis', v)", "sources.labels['axis'] = names", "learn.learn_source(s, fader=True)",
                 "router.pad(io)", "table.router.keys(k, beside=())", "self.lanes.put(o, p, n, v, at)"):
        assert _scan(f"class D:\n    def poll(self):\n        {line}\n") == {"new.py:D.poll": 1}, line


def test_the_scan_follows_a_call_into_another_module():
    helper = "def act(p):\n    p.fire()\n"
    for source in ("from .routing import act\ndef poll(p):\n    act(p)\n",
                   "from .routing import act as go\ndef poll(p):\n    go(p)\n",
                   "def poll(p):\n    from . import routing\n    routing.act(p)\n"):
        assert _scan(source, routing=helper)["new.py:poll"] == 1, source
    # through a road it goes all the way up; an internal function stops it
    chain = "def a(p):\n    p.fire()\ndef b(p):\n    a(p)\ndef c(p):\n    b(p)\n"
    assert _scan(chain) == {"new.py:a": 1, "new.py:b": 1}
    assert _scan(chain, {"new.py:b"}) == {"new.py:a": 1, "new.py:b": 1, "new.py:c": 1}


def test_the_scan_passes_what_is_no_write():
    for line in ("stop.set()", "self.set(v)", "reg.toggle('a', 'A', get, put, group=g)", "x = spec.scale",
                 "d.keys()", "lfo.step(dt, t)"):
        assert not _scan(f"class D:\n    def poll(self):\n        {line}\n"), line


def test_the_scan_sees_each_way_to_a_library():
    got = libraries({"new.py": ast.parse(
        "import os, mido.ports\nfrom hid import device\nimport socket\nimport ctypes\n"
        "ctypes.CDLL('x')\nlive.need('AVFoundation')\nfrom . import midi\n")})
    assert got == {"new.py": {"mido", "hid", "socket", "ctypes.CDLL", "AVFoundation"}}
