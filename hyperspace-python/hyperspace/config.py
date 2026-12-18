"""This Mac's configuration: namespaces of its store, ``<home>/machine.json``.

The home is ``$HYPERSPACE_HOME`` (default ``~/Hyperspace``, library.py).
Each namespace below (`SECTIONS`: ``library``, ``output``, ``record``,
``dream``, ``trackpad``, ``totem``, ``segment``, ``poi``) is the store's
namespace of that name (`machinestore`), read at a launch (`load`) and
checked here: a value that is not one is a note, and its default stands.
Everything has a default, so a namespace holds only what differs on this
Mac. A hand edit of ``machine.json`` is for when the app is closed: its next
write of a namespace may go over one made while it runs. The SYSTEM page
shows the notes and edits none of the keys (DEBT
`config-keys-not-on-the-system-page`).

No namespace lists devices: they are detected (`detected`), and a unit's
options on this Mac are ``devices.<role>`` (`devicesettings`). The meta
controller's own devices (the bridge, OSC, MIDI out, recorded clouds) are
its own keys (`metastore`). `devices` gives the built-in entries
(`DEFAULT_DEVICES`) that the hands' and pads' launch settings are read from
and that a run with no detection opens.

    "library": {
      "path": ""            the one place patches live: a folder, typically the
                            cloud-synced one (Google Drive) shared with whoever you
                            trade loadable patches with. "" is no library — never the
                            home: nothing lists and every save is refused until it is set.
                            It holds the library: loadable/, patches/, playlists/ and
                            the module groups' patches. Machine files stay in the
                            home: machine.json, trash/, logs and weights/. `~` is
                            expanded; a relative path is relative to the home. If the
                            folder is missing at launch it is never created: a warning
                            says so, the SYSTEM page shows it in red, every save is
                            refused and nothing lists — fix the folder (or the path)
                            and restart. tools/move_library.py copies a library left in
                            the home into it, then moves the home's copy aside
                            (old-local-library-<date>/)
    }                       (the namespace's other keys, recent_patches and
                            launch_opens, are library.py's)

    "output": {             where the render window goes and how it looks
                            (overlay.py; app.py seeds the output.* params)
      "overlay": false      overlay mode exists at all: false, the render window is
                            always opaque — no transparent framebuffer, and T / MASTER
                            select / the panel cannot float it see-through; true for a
                            laptop demo
      "monitor": -1         which screen the RENDER window opens on, and the one
                            fullscreen covers: a screen's exact name ("MStar";
                            "MStar #2" for the second of two, left to right), a
                            screen index, or -1 = where it was last time (else
                            the primary screen)
      "control_monitor": -1 which screen the CONTROL window opens on: a name, an
                            index, or -1 = where it was last time (else the primary).
                            "Last time" is the "windows" namespace (placement.py),
                            written on quit and on restart; delete it to forget.
                            An index with no such screen is treated as -1, with a note
      "fullscreen": false   launch fullscreen on that screen.
                            monitor, control_monitor, fullscreen and the screens'
                            are a seed, read once per Mac into the display rows
                            (devices.displays, displays.py); from then on the rows say
      "render": "1080p"     the render cap: the most pixels a frame is drawn at,
                            every output showing it scaled — "full" (output 1's
                            whole framebuffer), "1440p", "1080p", "720p". A 2×
                            HiDPI screen that looks 1920×1080 is 3840×2160
                            under "full". output.render on the OUTPUT page
      "flip_x": false       mirror the picture left-right / top-bottom as its
      "flip_y": false       last step, for a Pepper's Ghost glass; one output. With
                            screens, each one's own flip_x / flip_y. output.N.flip_x /
                            .flip_y on the OUTPUT page; never saved in a loadable patch
      "keep_awake": true    while the app runs, the Mac does not idle into the
                            screensaver, display sleep or system sleep (macOS
                            `caffeinate -d -i`, app.Awake); false lets it
      "syphon": ""          publish output 1 as a Syphon server of this name, for
                            Resolume / TouchDesigner on this Mac: the frame's texture
                            handed over, no copy. "" = not
      "ndi": ""             …and/or as an NDI sender of this name, for another
                            machine on the network: read back a frame behind and sent
                            on its own thread. "" = not. Each is a line on the SYSTEM
                            page (fps, readback ms)
      "on_start": false     launch straight into overlay mode (needs overlay true)
      "passthrough": true   clicks go to the window underneath (G / pan toggles)
      "bg": 0.0             ground darkness in overlay: 0 see-through, 1 black
      "alpha": 1.0          whole-window opacity (bg and alpha: a value that is not
                            a number is the default, with a note — never a dead launch)
      "unplug_hold_s": 3.0  how long a window waits for its display to come back
                            (hotplug.py)
      "screens": {          optional: the render outputs by number, "1" up, one
                            window each, MAX_OUTPUTS (4) at most (a gap in the numbers
                            ends them, `numbered`). None: one output from monitor /
                            fullscreen above. With them, they win: output's monitor /
                            fullscreen are ignored (one note) and output 1's entry
                            says; overlay, on_start, passthrough, bg and alpha stay
                            above and are output 1's alone (every later output is
                            opaque)
        "1": {
          "name": "glass"   optional: the label on the OUTPUT page and in notes
          "monitor": 1      a screen's name, a screen index, or -1 = a plain window
                            where it was last. Output 1 always opens (a screen that
                            is not there is -1, with a note). A LATER output whose
                            screen is not there is NOT opened, with a note; a screen
                            plugged in after the launch is not picked up until the
                            next launch
          "fullscreen": true  a borderless cover of that screen at its current mode,
                            never a mode switch (output.monitor / output.fullscreen on
                            the OUTPUT page are output 1's only)
          "picture": true   optional launch values: this window's picture mute
                            (off, it shows its ground), and
          "dim": 1.0        its own dim, times the master's; under 0.1 is 0.1, with
                            a note — the config cannot launch an output black
          "flip_x": false   mirror this output left-right / top-bottom, its last
          "flip_y": false   step — for a Pepper's Ghost glass
          "syphon": "td"    publish this output as a Syphon server / an NDI
          "ndi": "td"       sender of that name ("" = not), as output's own
                            syphon / ndi say for output 1
          "window": true    false: a publish-only output — no window, no screen (its
                            monitor / fullscreen are not read); drawn offscreen at the
                            render cap's size and only published. One with neither
                            syphon nor ndi is not drawn, with a note. Output 1 holds
                            the GL context and paces the loop, so it always opens a
                            window (false there is a note)
        }                   Outputs are numbered by their key, opened or not.
      }                     Output 1 sets the frame's size and paces the loop (its
    }                       swap waits for its screen, the others' do not); a later
                            output of another shape shows the whole frame, letterboxed

    "record": {             the head's Record and record.on: output 1 to a video
                            file (media/record.py)
      "folder": ""          where the files go. "" is recordings/ in the library
                            path's folder (the cloud-synced one, so a recording
                            reaches every device). A path names another folder: `~`
                            is expanded, a relative path is relative to the home. A
                            file is made in <home>/recording/ and moved into the
                            folder once it is whole; with no folder (no library
                            either), or one that cannot be reached, it stays there,
                            and OUTPUT says so
    }                       The preset (Reel 9:16 or HD 16:9, both 60 fps) and the
                            sound are chosen on the OUTPUT page, and kept here as
                            preset and audio

    "dream": {              the look-back's Deep Dream worker (dream.py, torch, a
                            main dependency)
      "enabled": true       on by default; false keeps torch from ever being imported
      "device": "auto"      "auto" (MPS when there, else CPU), "mps", "cpu"
      "precision": "fp32"   or "fp16": ~10 % faster on VGG, more p99 outliers
      "weights_dir": ""     pretrained weights; "" = <library home>/weights
    }

    "trackpad": {           the GRAPH canvas's trackpad (multitouch.py)
      "multitouch": false   true reads every contact from the private
                            MultitouchSupport framework, so one gesture pans and
                            zooms the canvas at the same time — which the public API
                            refuses (a touch is a scroll or a pinch, never both). The
                            record layout is undocumented and version-fragile, so a
                            macOS that moves a field falls the trackpad back to
                            scroll and pinch for the rest of the run, with a line on
                            stderr. False is the two-finger scroll and the pinch
                            (DEBT private-multitouch)
    }

    "totem": {"on": false}  the Joy-Con totem at launch (totem.py)
    "segment": {            the person matte (segment.py)
      "backend": "auto"     "auto" (Vision on macOS, else torch), "vision", "torch"
      "weights_dir": ""     the torch backend's weights; "" = <library home>/weights
    }
    "poi": {...}            the poi dials' starting values: weight, length, spring,
                            gravity, drag, hand, depth, guide (poi.py)

A namespace that is not an object is not fatal: its defaults stand and
``cfg["error"]`` carries the message; ``cfg["notes"]`` carries what a
value that was not used fell back to. The SYSTEM page shows both.

An older build's TOML config (`FILE`) is read by `tools/migrate_library.py` alone
(`read_toml`, `loads`, DEBT `config-toml-reader`), which writes its sections
into these namespaces. Its older form — an ``[overlay]`` section, or a
``[midi]``, ``[gamepad]``, ``[hands]`` or ``[bridge]`` table — is refused
whole by `older_form`, naming the tool.
"""

from __future__ import annotations

import copy
import math
import sys
import tomllib
from pathlib import Path

from . import library, machinestore, placement

FILE = Path("config.toml")  # an older build's config, in the machine home: the migration's

DEFAULTS: dict = {
    "midi": {"enabled": True, "port": None, "profile": "apc40"},
    # overlay.py: the render window's placement and look; ground 0 = see-through.
    # overlay: off, the window is opaque and overlay cannot switch on
    # monitor / control_monitor: the screen each window opens on, by name or
    # index, −1 = where it was last time (placement.py)
    "output": {"overlay": False, "monitor": -1, "control_monitor": -1, "fullscreen": False,
               "on_start": False, "passthrough": True, "bg": 0.0, "alpha": 1.0,
               "keep_awake": True, "render": "1080p", "unplug_hold_s": 3.0,
               "flip_x": False, "flip_y": False,
               "syphon": "", "ndi": "", "window": True},
    # gamepad.py: the Xbox pad — on by default, inert when absent
    "gamepad": {"enabled": True, "usb": True, "hid": True, "controller": "any",
                "dial_left": "petal", "dial_right": "blend"},
    # bridge.py: the analyzer's lanes out to a DAW, external lanes in — off by default
    "bridge": {"enabled": False, "out": "IAC", "in": "", "encoding": "pitch", "channel": 0,
               "cc": 16, "rate": 100, "send": ["lane@analyzer:*"], "in_lanes": 16},
    # dream.py: the temporal Deep Dream behind the look-back — on by default
    # a worker that will not start is said on the panel
    "dream": {"enabled": True, "device": "auto", "precision": "fp32", "weights_dir": ""},
    # hands/: Ultraleap hands as MIDI CCs and hand lanes — off by default.
    # Its section is not here: load() fills it from hands/core.py's DEFAULTS,
    # the one table (every key documented there), read at call time so this
    # module imports no adapter
    # multitouch.py: every trackpad contact from a private framework, so the
    # GRAPH canvas pans and zooms from one gesture — off, and the public
    # scroll and pinch stand
    "trackpad": {"multitouch": False},
    # media/record.py: where a recording of output 1 is saved ("": the library's)
    "record": {"folder": ""},
    # library.py: library.path, the library root; "" = no library (never the home).
    # load() resolves it to an absolute path
    "library": {"path": ""},
}


# one output.screens entry's keys and their defaults; the
# switches are outputs.Switches' launch values
SCREEN: dict = {"name": "", "monitor": -1, "fullscreen": False,
                "picture": True, "dim": 1.0,
                "flip_x": False, "flip_y": False,
                "syphon": "", "ndi": "", "window": True}
# the keys that publish an output: a Syphon server's and an
# NDI sender's name ("" = not published)
PUBLISH_KEYS = ("syphon", "ndi")
ONE_WINDOW = ("whether output 1 has a window is the display rows' to say, on the output section "
              "(and --laptop always opens one), so this isn't read: publish it, and leave it no row")
DIM_FLOOR = 0.1          # the config cannot launch an output black
# an entry's `through` is the loadable patch's wiring — read, ignored, said once
THROUGH_IS_WIRING = ("config: output {n}: through is wiring — "
                     "GRAPH's starters ▸ hands over, on the cable before the effects")

# the kinds whose first device entry is folded into a key of the config
# (`take_devices`), so what reads ``cfg["midi"]`` reads what that entry
# says: (key, kind). The key's defaults are the kind's own keys
# beyond role / kind / enabled (`_kind_defaults`). A hands entry is read
# where it is used (`hands_entry`), never folded
DEVICE_TABLES = (("gamepad", "gamepad"), ("midi", "midi"), ("bridge", "bridge"))
DEVICE_KEYS = ("role", "kind", "enabled")
# the built-in device entries `load` gives (`devices`): what a run with no
# detection opens, and what the hands' and pads' launch settings are read from,
# with one analyzer on the source AUDIO picks (`audio.AUDIO_SOURCE`)
DEFAULT_ANALYZER = "analyzer"
DEFAULT_DEVICES: tuple[dict, ...] = (  # DEBT: config-default-device-list
    {"role": "pad", "kind": "gamepad"},
    {"role": "apc40", "kind": "midi"},
    {"role": "leap", "kind": "hands", "enabled": False},
    {"role": "bridge", "kind": "bridge", "enabled": False},
    {"role": DEFAULT_ANALYZER, "kind": "analyzer", "source": "audio"},
)
# sections of an older TOML config that the migration lifts by hand: the
# window's section before it was [output], and the single-device tables.
# A file holding one is refused whole (`older_form`)
OLDER_SECTIONS = ("overlay", *(section for section, _ in DEVICE_TABLES), "hands")
# keys of an older TOML config: the library's git switch
OLDER_KEYS = (("library", "git"),)
# an output entry's keys of an older TOML config: the picture mute's launch
# value under its older name, and a window's hands mute (the hands are a
# patch's own nodes)
OLDER_SCREEN_KEYS = ("scene", "hands")
MIGRATE_WORDS = ("config: {path} is an older form ({what}): not read, the defaults stand "
                 "and the file is left as it is — run tools/migrate_library.py --apply "
                 "to lift it")
JOYSTICKS = 16           # GLFW's joystick slots (JOYSTICK_1–16): a gamepad's `joystick` is 0–15
# a `midi-out` entry's own keys and their defaults: the port
# (a substring of an existing one, else a virtual port of that name unless
# `virtual` is false), the hands role whose DAW messages it carries, and
# its sink rows' wire — the bridge's encoding / channel / cc / rate
MIDI_OUT: dict = {"port": "", "virtual": True, "carries": "", "encoding": "pitch",
                  "channel": 0, "cc": 16, "rate": 100}
DAW_ROLE = "hands-daw"     # the entry a hands entry's `out` becomes
# an `ndi` entry's own keys: addresses of senders on another
# subnet, written into the app's NDI config (media/ndi.py)
NDI: dict = {"extra_ips": []}
# an `audio-in` entry's keys (devices.AudioInDevice): which input device by
# name, how many of its channels (0: all), at what rate (0: the capture rate)
AUDIO_IN: dict = {"device": "", "channels": 0, "rate": 0}
# an `analyzer` entry's (devices.AnalyzerDevice): its source, its taps on that
# source's channels ([channel, gain], 1-based), its name on screen ("": its role)
ANALYZER: dict = {"source": "", "taps": [[1, 1.0]], "name": ""}


def _note(cfg: dict, note: str) -> None:
    cfg.setdefault("notes", []).append(note)
    print(note, file=sys.stderr)


def number(v) -> float | None:
    """A finite number from the file, or None (a bool is not one)."""
    if isinstance(v, bool) or not isinstance(v, int | float):
        return None
    try:
        f = float(v)
    except OverflowError:
        return None
    return f if math.isfinite(f) else None


def _screen(n: int, e: dict, cfg: dict) -> dict:
    """One output.screens entry, every key checked: a value of the
    wrong kind is the default, with a note — never a dead launch."""
    out = dict(SCREEN)
    where = f"config: output {n}:"
    for key in e:
        if key == "through":
            _note(cfg, THROUGH_IS_WIRING.format(n=n))
        elif key not in SCREEN:
            _note(cfg, f"{where} unknown key {key!r} — ignored")
    name = e.get("name", "")
    out["name"] = name if isinstance(name, str) else str(name)
    if "monitor" in e:
        out["monitor"], bad = placement.kept("monitor", e["monitor"])
        if bad:
            _note(cfg, f"{where} monitor = {e['monitor']!r} is not a screen index — "
                       "using the last position")
    for key in ("fullscreen", "picture", "flip_x", "flip_y"):
        if key in e:
            if isinstance(e[key], bool):
                out[key] = e[key]
            else:
                _note(cfg, f"{where} {key} = {e[key]!r} is not true or false — "
                           f"{str(SCREEN[key]).lower()}")
    _publish_keys(out, e, where, cfg, first=n == 1)
    if "dim" in e:
        d = number(e["dim"])
        if d is None:
            _note(cfg, f"{where} dim = {e['dim']!r} is not a number — 1.0")
        elif d < DIM_FLOOR:
            out["dim"] = DIM_FLOOR
            _note(cfg, f"{where} dim = {d:g} would launch it black — {DIM_FLOOR:g}")
        else:
            out["dim"] = min(d, 1.0)
    return out


def _publish_keys(out: dict, e: dict, where: str, cfg: dict, first: bool) -> None:
    """An output's `syphon` / `ndi` names and its `window` switch,
    from `e` into `out`: a name that is not a string is not
    published, a window that is not true or false is a window, and output
    1 (`first`) always has one — each said."""
    for key in PUBLISH_KEYS:
        if key in e:
            if isinstance(e[key], str):
                out[key] = e[key].strip()
            else:
                out[key] = ""
                _note(cfg, f"{where} {key} = {e[key]!r} is not a name — not published")
    if "window" in e:
        if not isinstance(e["window"], bool):
            out["window"] = True
            _note(cfg, f"{where} window = {e['window']!r} is not true or false — true")
        elif not e["window"] and first:
            out["window"] = True
            _note(cfg, f"{where} window = false, but {ONE_WINDOW}")
        else:
            out["window"] = e["window"]


def _and(words: list[str]) -> str:
    return words[0] if len(words) == 1 else f"{', '.join(words[:-1])} and {words[-1]}"


def _screens(cfg: dict, file_output) -> None:
    """``output.screens``, read in place: a list of checked
    entries under ``cfg["output"]["screens"]``, and output 1's monitor and
    fullscreen put in the scalar keys, so everything that reads those for
    the first window reads the list's first entry. No list (or an empty
    one, or not a list — said): no ``screens`` key, and one output from
    output.monitor and output.fullscreen."""
    oc = cfg["output"]
    if "screens" not in oc:
        return
    from .outputs import MAX_OUTPUTS  # moderngl: only when there is a list

    raw = oc.pop("screens")
    if not isinstance(raw, list):
        _note(cfg, f"config: output.screens = {raw!r} is not a set of outputs — one output, "
                   "from output.monitor and output.fullscreen")
        return
    entries = []
    for i, e in enumerate(raw):
        if isinstance(e, dict):
            entries.append(e)
        else:
            _note(cfg, f"config: output.screens entry {i + 1} is not an object ({e!r}) — "
                       "dropped")
    if len(entries) > MAX_OUTPUTS:
        _note(cfg, f"config: output.screens lists {len(entries)} outputs, {MAX_OUTPUTS} at "
                   f"most — output {MAX_OUTPUTS + 1} on dropped")
        entries = entries[:MAX_OUTPUTS]
    if not entries:
        _note(cfg, "config: output.screens lists no output — one output, from output.monitor "
                   "and output.fullscreen")
        return
    out = [_screen(k + 1, e, cfg) for k, e in enumerate(entries)]
    file_output = file_output if isinstance(file_output, dict) else {}
    said = [k for k in ("monitor", "fullscreen", *PUBLISH_KEYS, "window") if k in file_output]
    if said:
        _note(cfg, f"config: output.screens is set, so output's {_and(said)} "
                   f"{'is' if len(said) == 1 else 'are'} ignored — output 1's entry says")
    oc["screens"] = out
    oc["monitor"], oc["fullscreen"] = out[0]["monitor"], out[0]["fullscreen"]


def screens(cfg: dict) -> list[dict]:
    """The render outputs, one dict per output with `SCREEN`'s keys: the
    config's list when it has one (`load` checked it), else one output
    from ``output.monitor`` / ``fullscreen`` with the default switches —
    the one window. Never raises, never empty."""
    oc = cfg.get("output", {}) if isinstance(cfg, dict) else {}
    oc = oc if isinstance(oc, dict) else {}
    lst = oc.get("screens")
    if isinstance(lst, list):
        got = [{**SCREEN, **e} for e in lst if isinstance(e, dict)]
        if got:
            return got
    return [{**SCREEN, "monitor": oc.get("monitor", -1),
             "fullscreen": bool(oc.get("fullscreen", False)),
             "flip_x": oc.get("flip_x", False) is True,
             "flip_y": oc.get("flip_y", False) is True,
             **{k: oc[k] for k in PUBLISH_KEYS if isinstance(oc.get(k), str)}}]


LAPTOP_NOTE = ("laptop: output 1 is a plain window on this screen — no fullscreen, no "
               "overlay at launch, no later outputs; the windows open at their default "
               "spots and where they are is not remembered, and the display rows are "
               "neither read nor written")


def laptop(cfg: dict) -> None:
    """`hyperspace --laptop`: the performance Mac's config read for a machine with no
    projector — one plain render window and the controls on the one
    screen, so a config made for the performance Mac cannot cover the laptop black.
    In place: output 1 neither fullscreen nor floated as the overlay at
    launch (T and the panel still can), both windows on the primary
    screen, every later output dropped. Publishing (syphon / ndi) and
    output 1's switches stand. Said once in the notes."""
    oc = cfg.get("output")
    if not isinstance(oc, dict):
        oc = cfg["output"] = {}
    first = screens(cfg)[0]
    if isinstance(oc.get("screens"), list):
        oc["screens"] = [{**first, "monitor": -1, "fullscreen": False, "window": True}]
    oc.update(monitor=-1, control_monitor=-1, fullscreen=False, on_start=False)
    _note(cfg, LAPTOP_NOTE)


def _kind_defaults(kind: str) -> dict:
    """The keys a device entry of `kind` carries beyond role / kind / enabled,
    with their defaults: its key's in DEFAULTS (the hands' own table),
    less `enabled`. A `midi-out` entry's are `MIDI_OUT`, an `ndi` entry's
    `NDI`."""
    if kind == "midi-out":
        return copy.deepcopy(MIDI_OUT)
    if kind == "ndi":
        return copy.deepcopy(NDI)
    if kind == "audio-in":
        return copy.deepcopy(AUDIO_IN)
    if kind == "analyzer":
        return copy.deepcopy(ANALYZER)
    if kind == "hands":
        from .hands.core import DEFAULTS as HANDS  # the hands entry's one table of defaults
        return {key: copy.deepcopy(v) for key, v in HANDS.items() if key != "enabled"}
    for section, k in DEVICE_TABLES:
        if k == kind:
            return {key: copy.deepcopy(v) for key, v in DEFAULTS[section].items()
                    if key != "enabled"}
    return {}


def hands_entry(cfg: dict) -> dict | None:
    """The first hands device's entry of `devices`, its
    keys beyond role and kind with their defaults and its paths resolved —
    what the hands setup reads (`HandSettings.from_config`); None with no
    hands device listed."""
    return next(({k: v for k, v in e.items() if k not in ("role", "kind")}
                 for e in devices(cfg) if e.get("kind") == "hands"), None)


def _device(n: int, e: dict, cfg: dict, roles: set[str], problems: list[str],
            pins: set[int] | None = None) -> dict | None:
    """One device entry, checked like `_screen`: a missing or bad
    role or kind drops the entry (a note, never a dead launch); `enabled`
    that is not true or false is true; a known kind's own keys are filled
    from its defaults. `problems` collects what was dropped."""
    where = f"devices: entry {n}:"
    role, kind = e.get("role"), e.get("kind")
    if not isinstance(role, str) or not role.strip() or ":" in role:
        problems.append(f"{where} role = {role!r} is not a name without ':' — dropped")
        return None
    role = role.strip()
    if role in roles:
        problems.append(f"{where} role {role!r} is listed twice — the second dropped")
        return None
    j = e.get("joystick")
    if (pins is not None and e.get("kind") == "gamepad" and isinstance(j, int)
            and not isinstance(j, bool) and j in pins):
        # one GLFW index, one pad — like a role listed twice
        problems.append(f"{where} ({role}) joystick = {j} is pinned by an earlier pad "
                        "— the second dropped")
        return None
    if not isinstance(kind, str) or not kind.strip():
        problems.append(f"{where} ({role}) kind = {kind!r} is not a kind — dropped")
        return None
    kind = kind.strip()
    enabled = e.get("enabled", True)
    if not isinstance(enabled, bool):
        _note(cfg, f"{where} ({role}) enabled = {enabled!r} is not true or false — true")
        enabled = True
    roles.add(role)
    own = {k: v for k, v in e.items() if k not in DEVICE_KEYS}
    if kind == "gamepad":
        _pad_keys(cfg, where, role, own)
    if kind == "gamepad" and "joystick" in own:
        # a pinned GLFW index, 0-based (GLFW has 16). Anything
        # else is a note, and the pad takes the next free joystick
        j = own["joystick"]
        if isinstance(j, bool) or not isinstance(j, int) or not 0 <= j < JOYSTICKS:
            _note(cfg, f"{where} ({role}) joystick = {j!r} is not a GLFW index 0–"
                       f"{JOYSTICKS - 1} — the pad takes the next free joystick")
            del own["joystick"]
        elif pins is not None:
            pins.add(j)
    return {"role": role, "kind": kind, "enabled": enabled, **_kind_defaults(kind), **own}


def _pad_keys(cfg: dict, where: str, role: str, own: dict) -> None:
    """A gamepad entry's keys, checked in place: ``controller``
    (pads.models.parse_spec: ``any``, a model, a family, ``vvvv:pppp``),
    ``light`` (``#rrggbb``), ``player`` (0–5). A bad one is a note and is
    dropped, so the pad takes its default (any pad; its place's colour
    and number)."""
    from .pads import models
    if "hid" in own and not isinstance(own["hid"], bool):
        _note(cfg, f"{where} ({role}) hid = {own['hid']!r} is not true or false — true")
        own["hid"] = True
    tape = own.get("tape")
    if tape is not None and not isinstance(tape, str):
        _note(cfg, f"{where} ({role}) tape = {tape!r} is not a file name — no tape")
        del own["tape"]
    if "controller" in own and models.parse_spec(own["controller"]) is None:
        _note(cfg, f"{where} ({role}) controller = {own['controller']!r} names no pad — "
                   f"one of {', '.join(models.SPECS_WORDS)} or a USB id vvvv:pppp; any pad")
        own["controller"] = "any"
    elif "controller" in own:
        own["controller"] = models.parse_spec(own["controller"])
    light = own.get("light")
    if light is not None and not (isinstance(light, str) and len(light.strip().lstrip("#")) == 6
                                  and all(c in "0123456789abcdefABCDEF"
                                          for c in light.strip().lstrip("#"))):
        _note(cfg, f"{where} ({role}) light = {light!r} is not a colour \"#rrggbb\" — "
                   "the pad's own")
        del own["light"]
    player = own.get("player")
    if player is not None and (isinstance(player, bool) or not isinstance(player, int)
                               or not 0 <= player <= 5):
        _note(cfg, f"{where} ({role}) player = {player!r} is not 0–5 — by its place")
        del own["player"]


def _daw(cfg: dict, entries: list[dict], wrote_out: set[str]) -> list[dict]:
    """The hands' DAW out as a sink: the first enabled hands
    entry whose `out` names a port gets a `midi-out` entry right after it
    — role `DAW_ROLE`, that port, ``carries`` its role — unless the entries
    hold a midi-out carrying that role already (or the role is taken). One
    note when an older config wrote `out` itself (`wrote_out`: the hands roles
    whose entry did); the default port makes its sink silently."""
    hands = next((e for e in entries if e["kind"] == "hands" and e["enabled"]), None)
    out = hands.get("out") if hands is not None else None
    if hands is None or not isinstance(out, str) or not out.strip():
        return entries
    role = hands["role"]
    if any(e["kind"] == "midi-out" and e.get("carries") == role for e in entries):
        return entries
    if any(e["role"] == DAW_ROLE for e in entries):
        _note(cfg, f"devices: hands out = {out!r} not sent: the role {DAW_ROLE!r} is taken — "
                   f"give the meta controller a midi-out (meta.midi_out) carrying {role!r}")
        return entries
    daw = {"role": DAW_ROLE, "kind": "midi-out", "enabled": True,
           **copy.deepcopy(MIDI_OUT), "port": out.strip(), "carries": role}
    k = entries.index(hands)
    if role in wrote_out:
        _note(cfg, f"devices: hands out is a midi-out entry (role = {DAW_ROLE!r}, "
                   f"kind = 'midi-out', port = {out.strip()!r}, carries = {role!r})")
    return [*entries[:k + 1], daw, *entries[k + 1:]]


def _devices(cfg: dict, data: dict, path: Path, problems: list[str]) -> None:  # DEBT: config-default-device-list
    """The device entries, read in place as ``cfg["devices"]``: `data`'s
    ``devices`` list checked (an older TOML config's, which only the migration
    reads), else `DEFAULT_DEVICES`. The first entry of each kind in
    `DEVICE_TABLES` is folded into its key (`take_devices`); a relative
    `calibration` or `tape` is resolved against `path`'s folder (`_resolve`)."""
    raw = data.get("devices")
    listed = raw is not None
    # whether `data` listed devices, and whether it may look for MIDI ports at all
    cfg["device_seed_listed"] = listed
    readable = not cfg.get("error")
    if not listed:
        raw = [dict(e) for e in DEFAULT_DEVICES]
    elif not isinstance(raw, list):
        problems.append(f"devices: {raw!r} is not a list of device entries")
        raw = []
    entries, roles, pins = [], set(), set()
    seed = []
    for i, e in enumerate(raw):
        if not isinstance(e, dict):
            problems.append(f"devices: entry {i + 1} is not an object ({e!r}) "
                            "— dropped")
            continue
        got = _device(i + 1, e, cfg, roles, problems, pins)
        if got is not None:
            entries.append(got)
            seed.append({**copy.deepcopy(e), "role": got["role"], "kind": got["kind"]})
    if readable:
        cfg["device_seed"] = seed
        cfg["device_here"] = ({e["role"]: e["enabled"] for e in seed
                               if isinstance(e.get("enabled"), bool)} if listed else {})
    # every MIDI entry `data` lists is off: this Mac has said it has no MIDI, and never looks
    midi = [e for e in entries if e["kind"] == "midi"]
    cfg["no_midi_look"] = listed and bool(midi) and not any(e["enabled"] for e in midi)
    wrote_out = {str(e.get("role", "")).strip() for e in raw
                 if isinstance(e, dict) and "out" in e} if listed else set()
    entries = _daw(cfg, entries, wrote_out)
    _resolve(entries, path.parent)
    take_devices(cfg, entries)


def _resolve(entries: list[dict], base: Path) -> None:
    """A relative `calibration` or `tape`, against `base`, in place."""
    for e in entries:
        for key in ("calibration", "tape"):
            v = e.get(key)
            if isinstance(v, str) and v and not Path(v).is_absolute():
                e[key] = str(base / v)


def take_devices(cfg: dict, entries: list[dict]) -> None:
    """`entries` are the device entries; the first of each kind in `DEVICE_TABLES` folds
    into its key (`_devices`' docstring)."""
    for section, kind in DEVICE_TABLES:
        first = next((e for e in entries if e["kind"] == kind), None)
        if first is None:
            cfg[section]["enabled"] = False
            continue
        cfg[section] = {**cfg[section], **{k: v for k, v in first.items() if k not in DEVICE_KEYS},
                        "enabled": first["enabled"]}
    cfg["devices"] = entries


def listed_devices(raw: list, base: Path, here: dict | None = None
                   ) -> tuple[list[dict], list[str], list[str]]:
    """Device entries `raw` checked (`_device`): (entries, problems, notes), printing
    nothing. `base` is the folder a relative path means on this Mac, and `here`
    (role → bool), when given, overrides each entry's `enabled`."""
    import contextlib
    import io

    scratch: dict = {"notes": []}
    problems: list[str] = []
    entries: list[dict] = []
    roles: set[str] = set()
    pins: set[int] = set()
    with contextlib.redirect_stderr(io.StringIO()):
        for i, e in enumerate(raw):
            got = _device(i + 1, e, scratch, roles, problems, pins)
            if got is not None:
                # (on or off first: `_daw` asks it of a hands entry)
                got["enabled"] = here.get(got["role"], got["enabled"]) if here else got["enabled"]
                entries.append(got)
        # (`wrote_out` only chooses a note: the sink is made either way)
        entries = _daw(scratch, entries, set())
    _resolve(entries, base)
    return entries, problems, scratch["notes"]


def devices(cfg: dict) -> list[dict]:
    """The checked device entries `load` put in the config, each with
    `role`, `kind`, `enabled` and the kind's own keys; never raises."""
    lst = cfg.get("devices") if isinstance(cfg, dict) else None
    return [dict(e) for e in lst if isinstance(e, dict)] if isinstance(lst, list) else []


def older_form(data: dict) -> str:
    """What makes parsed config `data` an older form than this build reads, in
    words naming its sections (`OLDER_SECTIONS`) and keys (`OLDER_KEYS`,
    `OLDER_SCREEN_KEYS`); "" for
    the current form."""
    found = [f"[{section}]" for section in OLDER_SECTIONS if section in data]
    found += [f"[{section}] {key}" for section, key in OLDER_KEYS
              if isinstance(data.get(section), dict) and key in data[section]]
    found += [f"[[output.screens]] {key}" for key in OLDER_SCREEN_KEYS
              if any(isinstance(e, dict) and key in e for e in _screen_entries(data))]
    return ", ".join(found)


def _screen_entries(data: dict) -> list:
    """Parsed config `data`'s output.screens entries, as they are."""
    out = data.get("output")
    got = out.get("screens") if isinstance(out, dict) else None
    return got if isinstance(got, list) else []


# the store's namespaces that are config sections (`load`)
SECTIONS = ("library", "output", "record", "dream", "trackpad", "totem", "segment", "poi")
LIBRARY_KEYS = ("path",)        # the `library` namespace's keys that are config's


def numbered(screens: dict) -> list:
    """The output namespace's ``screens`` (output number → its keys) as the
    list `_screens` checks, in output order: a key that is not a number from 1
    up is left out, and a gap in the numbers ends the list there."""
    got = {}
    for k, v in screens.items():
        try:
            n = int(k)
        except (TypeError, ValueError):
            continue
        if n >= 1:
            got[n] = v
    out = []
    while len(out) + 1 in got:
        out.append(got[len(out) + 1])
    return out


def load(home: Path | None = None) -> dict:
    """This Mac's config, defaults filled in: each of `SECTIONS` its store's
    namespace (the module's words). `home` defaults to the machine home; a
    relative path in a namespace is relative to it."""
    home = library.ensure_home() if home is None else Path(home)
    data: dict = {}
    for section in SECTIONS:
        got = machinestore.read(home, section)
        if section == "library":
            got = {k: v for k, v in got.items() if k in LIBRARY_KEYS}
        if section == "output" and isinstance(got.get("screens"), dict):
            got["screens"] = numbered(got["screens"])
        if got:
            data[section] = got
    return from_sections(data, home / machinestore.FILE)


def read_toml(path: Path) -> dict:  # DEBT: config-toml-reader
    """An older build's TOML config at `path`, read and checked as `load`
    reads the store: for `tools/migrate_library.py`, which lifts it."""
    text = None
    if path.exists():
        try:
            text = path.read_text()
        except (OSError, UnicodeError) as e:
            return loads("", path, error=f"config: {e}")
    return loads(text, path)


def loads(text: str | None, path: Path, *, error: str = "") -> dict:  # DEBT: config-toml-reader
    """The config TOML `text` says, defaults filled in, as if it were the file
    at `path` (a relative path in it is relative to that file's folder); None
    is no file. An older form (`older_form`) is refused whole: the defaults
    stand and ``cfg["error"]`` says why."""
    data: dict = {}
    if text is not None:
        try:
            data = tomllib.loads(text)
        except ValueError as e:
            error = error or f"config: {e}"
            data = {}
        what = older_form(data)
        if what:
            error = MIGRATE_WORDS.format(path=path, what=what)
            print(error, file=sys.stderr)
            data = {}
    return from_sections(data, path, error=error)


def from_sections(data: dict, path: Path, *, error: str = "") -> dict:
    """The config `data` (namespace → its keys) says, each key checked and the
    defaults filled in; `path` is where it was read (a relative path in it is
    relative to that folder). ``cfg["error"]`` is `error`, or why a namespace is
    not an object."""
    cfg = copy.deepcopy(DEFAULTS)                 # a section may append to a list
    if error:
        cfg["error"] = error
    if data:
        bad = []
        for section, values in data.items():
            if section == "devices":
                continue                  # an older config's entries: `_devices` reads them
            if isinstance(values, dict):
                cfg.setdefault(section, {}).update(values)
            else:
                # `"output": 3` in place of an object: that namespace's defaults
                # stand and the SYSTEM page says so
                bad.append(f"[{section}] must be a table, not {values!r}")
        if bad:
            cfg["error"] = "config: " + "; ".join(bad)
    # the render outputs: with a list, output 1's entry
    # becomes the scalar monitor / fullscreen read below
    _screens(cfg, data.get("output"))
    # the device entries (`_devices`); an entry that had to be dropped is a
    # note here and listed in `cfg["problems"]`
    problems: list[str] = []
    _devices(cfg, data, path, problems)
    for note in problems:
        _note(cfg, note)
    if problems:
        cfg["problems"] = problems
    # the ground and the opacity are numbers: anything else is the default
    # (a launch never dies on it), and the SYSTEM page says so
    for key in ("bg", "alpha"):
        v = cfg["output"].get(key, DEFAULTS["output"][key])
        if number(v) is None:
            cfg["output"][key] = DEFAULTS["output"][key]
            _note(cfg, f"config: output.{key} = {v!r} is not a number — "
                       f"{DEFAULTS['output'][key]}")
    # how long a window waits for its display to come back (hotplug.py)
    v = cfg["output"].get("unplug_hold_s", DEFAULTS["output"]["unplug_hold_s"])
    hold = number(v)
    if hold is None or hold < 0:
        cfg["output"]["unplug_hold_s"] = DEFAULTS["output"]["unplug_hold_s"]
        _note(cfg, f"config: output.unplug_hold_s = {v!r} is not a number of seconds — "
                   f"{DEFAULTS['output']['unplug_hold_s']}")
    # a screen is a whole number or a name: anything else is −1 from here
    # on (where the window was last time) and the SYSTEM page says so —
    # whether that screen exists is placement's to say, at the launch
    for key in ("monitor", "control_monitor"):
        cfg["output"][key], note = placement.kept(key, cfg["output"].get(key, -1))
        if note:
            cfg.setdefault("notes", []).append(note)
            print(note, file=sys.stderr)
    # output.render is one of the caps' names: anything else is 1080p, said
    from .overlay import RENDER_DEFAULT, RENDER_NAMES  # params only, no window system

    rc = cfg["output"].get("render", RENDER_DEFAULT)
    if rc not in RENDER_NAMES:
        cfg["output"]["render"] = RENDER_DEFAULT
        _note(cfg, f"config: output.render = {rc!r} is not one of {', '.join(RENDER_NAMES)} "
                   f"— {RENDER_DEFAULT}")
    # output.flip_x / flip_y (the one-output form) are
    # switches: anything else is off, said
    for key in ("flip_x", "flip_y"):
        v = cfg["output"].get(key, False)
        if not isinstance(v, bool):
            cfg["output"][key] = False
            _note(cfg, f"config: output.{key} = {v!r} is not true or false — false")
    # trackpad.multitouch is a switch, and a private framework is not asked
    # for by accident: anything that is not true or false is off, said
    v = cfg["trackpad"].get("multitouch", False)
    if not isinstance(v, bool):
        cfg["trackpad"]["multitouch"] = False
        _note(cfg, f"config: trackpad.multitouch = {v!r} is not true or false — false")
    # record.folder is a path or "": anything else is the default, said
    v = cfg["record"].get("folder", "")
    if not isinstance(v, str):
        cfg["record"]["folder"] = ""
        _note(cfg, f"config: record.folder = {v!r} is not a path — the default folder")
    # output.syphon / ndi / window (the one-output form):
    # output 1's publishing, checked as an entry's would be. With a list
    # the entries say (`_screens` noted these were ignored)
    if "screens" not in cfg["output"]:
        one = {k: cfg["output"][k] for k in (*PUBLISH_KEYS, "window") if k in cfg["output"]}
        checked = dict(SCREEN)
        _publish_keys(checked, one, "config: output", cfg, first=True)
        cfg["output"].update({k: checked[k] for k in (*PUBLISH_KEYS, "window")})
    # output.keep_awake is a switch: `"keep_awake": "no"` keeps the Mac awake
    # (a performance is safer awake), and the SYSTEM page says so
    awake = cfg["output"].get("keep_awake", True)
    if not isinstance(awake, bool):
        cfg["output"]["keep_awake"] = True
        _note(cfg, f"config: output.keep_awake = {awake!r} is not true or false — "
                   "the Mac is kept awake")
    # library.path: "" is no library; anything else is resolved
    # here — `~` expanded, relative to `path`'s folder — so app.main gets
    # an absolute path
    lp = cfg["library"].get("path", "")
    if not isinstance(lp, str):
        cfg["library"]["path"] = ""
        note = f"config: library.path = {lp!r} is not text — no library"
        _note(cfg, note)
        print(note, file=sys.stderr)
    elif lp.strip():
        q = Path(lp.strip()).expanduser()
        if not q.is_absolute():
            q = path.parent / q
        cfg["library"]["path"] = str(q.resolve())
    else:
        cfg["library"]["path"] = ""
    return cfg
