"""A device entry, checked: what the device registry opens a device behind.

Every entry the registry lists is one of these: a detected unit's
(`detected.Detector`), one of the app's own (`detected.OWN`), or one of the
meta controller's (its bridge, OSC, MIDI-out, clouds and analyzers). An entry
is ``{"role", "kind", "enabled", …}`` and the kind's own keys; `checked` fills
those from the kind's defaults (`kind_defaults`) and says, in words, what it
had to drop or change. Nothing here lists devices: which devices exist is
detection's, never stored.

A leaf: the standard library, and the package's pure tables it reads where it
is asked (`pads.models`, `hands.core`'s defaults).
"""

from __future__ import annotations

import contextlib
import copy
import io
import sys
from pathlib import Path

KEYS = ("role", "kind", "enabled")
JOYSTICKS = 16           # GLFW's joystick slots (JOYSTICK_1–16): a gamepad's `joystick` is 0–15
# a `gamepad` entry's own keys (gamepad.py, pads/): which roads read it and
# which controller it is (`pads.models.parse_spec`)
GAMEPAD: dict = {"usb": True, "hid": True, "controller": "any"}
# a `midi` entry's: its port (a part of the port's name; detection gives the
# whole name) and its profile (hyperspace/<profile>.py)
MIDI: dict = {"port": None, "profile": "apc40"}
# a `bridge` entry's (bridge.py): lanes out to a DAW, external lanes in
BRIDGE: dict = {"out": "IAC", "in": "", "encoding": "pitch", "channel": 0, "cc": 16,
                "rate": 100, "send": ["lane@analyzer:*"], "in_lanes": 16}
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
_TABLES = {"gamepad": GAMEPAD, "midi": MIDI, "bridge": BRIDGE, "midi-out": MIDI_OUT,
           "ndi": NDI, "audio-in": AUDIO_IN, "analyzer": ANALYZER}


def _say(notes: list[str], note: str) -> None:
    notes.append(note)
    print(note, file=sys.stderr)


def kind_defaults(kind: str) -> dict:
    """The keys a device entry of `kind` carries beyond role / kind / enabled,
    with their defaults (a hands entry's are `hands.core.DEFAULTS`, less
    `enabled`); {} for a kind with none."""
    if kind == "hands":
        from .hands.core import DEFAULTS as HANDS  # the hands entry's one table of defaults
        return {key: copy.deepcopy(v) for key, v in HANDS.items() if key != "enabled"}
    return copy.deepcopy(_TABLES.get(kind, {}))


def entry(n: int, e: dict, notes: list[str], roles: set[str], problems: list[str],
            pins: set[int] | None = None) -> dict | None:
    """One device entry, checked: a missing or bad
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
        _say(notes, f"{where} ({role}) enabled = {enabled!r} is not true or false — true")
        enabled = True
    roles.add(role)
    own = {k: v for k, v in e.items() if k not in KEYS}
    if kind == "gamepad":
        _pad_keys(notes, where, role, own)
    if kind == "gamepad" and "joystick" in own:
        # a pinned GLFW index, 0-based (GLFW has 16). Anything
        # else is a note, and the pad takes the next free joystick
        j = own["joystick"]
        if isinstance(j, bool) or not isinstance(j, int) or not 0 <= j < JOYSTICKS:
            _say(notes, f"{where} ({role}) joystick = {j!r} is not a GLFW index 0–"
                       f"{JOYSTICKS - 1} — the pad takes the next free joystick")
            del own["joystick"]
        elif pins is not None:
            pins.add(j)
    return {"role": role, "kind": kind, "enabled": enabled, **kind_defaults(kind), **own}


def _pad_keys(notes: list[str], where: str, role: str, own: dict) -> None:
    """A gamepad entry's keys, checked in place: ``controller``
    (pads.models.parse_spec: ``any``, a model, a family, ``vvvv:pppp``),
    ``light`` (``#rrggbb``), ``player`` (0–5). A bad one is a note and is
    dropped, so the pad takes its default (any pad; its place's colour
    and number)."""
    from .pads import models
    if "hid" in own and not isinstance(own["hid"], bool):
        _say(notes, f"{where} ({role}) hid = {own['hid']!r} is not true or false — true")
        own["hid"] = True
    tape = own.get("tape")
    if tape is not None and not isinstance(tape, str):
        _say(notes, f"{where} ({role}) tape = {tape!r} is not a file name — no tape")
        del own["tape"]
    if "controller" in own and models.parse_spec(own["controller"]) is None:
        _say(notes, f"{where} ({role}) controller = {own['controller']!r} names no pad — "
                   f"one of {', '.join(models.SPECS_WORDS)} or a USB id vvvv:pppp; any pad")
        own["controller"] = "any"
    elif "controller" in own:
        own["controller"] = models.parse_spec(own["controller"])
    light = own.get("light")
    if light is not None and not (isinstance(light, str) and len(light.strip().lstrip("#")) == 6
                                  and all(c in "0123456789abcdefABCDEF"
                                          for c in light.strip().lstrip("#"))):
        _say(notes, f"{where} ({role}) light = {light!r} is not a colour \"#rrggbb\" — "
                   "the pad's own")
        del own["light"]
    player = own.get("player")
    if player is not None and (isinstance(player, bool) or not isinstance(player, int)
                               or not 0 <= player <= 5):
        _say(notes, f"{where} ({role}) player = {player!r} is not 0–5 — by its place")
        del own["player"]


def daw(notes: list[str], entries: list[dict], wrote_out: set[str]) -> list[dict]:
    """The hands' DAW out as a sink: the first enabled hands
    entry whose `out` names a port gets a `midi-out` entry right after it
    — role `DAW_ROLE`, that port, ``carries`` its role — unless the entries
    hold a midi-out carrying that role already (or the role is taken). One
    note when the entry wrote `out` itself (`wrote_out`: the hands roles
    whose entry did); the default port makes its sink silently."""
    hands = next((e for e in entries if e["kind"] == "hands" and e["enabled"]), None)
    out = hands.get("out") if hands is not None else None
    if hands is None or not isinstance(out, str) or not out.strip():
        return entries
    role = hands["role"]
    if any(e["kind"] == "midi-out" and e.get("carries") == role for e in entries):
        return entries
    if any(e["role"] == DAW_ROLE for e in entries):
        _say(notes, f"devices: hands out = {out!r} not sent: the role {DAW_ROLE!r} is taken — "
                   f"give the meta controller a midi-out (meta.midi_out) carrying {role!r}")
        return entries
    daw = {"role": DAW_ROLE, "kind": "midi-out", "enabled": True,
           **copy.deepcopy(MIDI_OUT), "port": out.strip(), "carries": role}
    k = entries.index(hands)
    if role in wrote_out:
        _say(notes, f"devices: hands out is a midi-out entry (role = {DAW_ROLE!r}, "
                   f"kind = 'midi-out', port = {out.strip()!r}, carries = {role!r})")
    return [*entries[:k + 1], daw, *entries[k + 1:]]


def resolve(entries: list[dict], base: Path) -> None:
    """A relative `calibration` or `tape`, against `base`, in place."""
    for e in entries:
        for key in ("calibration", "tape"):
            v = e.get(key)
            if isinstance(v, str) and v and not Path(v).is_absolute():
                e[key] = str(base / v)


def checked(raw: list, base: Path, here: dict | None = None
                   ) -> tuple[list[dict], list[str], list[str]]:
    """Device entries `raw` checked (`entry`): (entries, problems, notes), printing
    nothing. `base` is the folder a relative path means on this Mac, and `here`
    (role → bool), when given, overrides each entry's `enabled`."""
    notes: list[str] = []
    problems: list[str] = []
    entries: list[dict] = []
    roles: set[str] = set()
    pins: set[int] = set()
    with contextlib.redirect_stderr(io.StringIO()):
        for i, e in enumerate(raw):
            got = entry(i + 1, e, notes, roles, problems, pins)
            if got is not None:
                # (on or off first: `daw` asks it of a hands entry)
                got["enabled"] = here.get(got["role"], got["enabled"]) if here else got["enabled"]
                entries.append(got)
        # (`wrote_out` only chooses a note: the sink is made either way)
        entries = daw(notes, entries, set())
    resolve(entries, base)
    return entries, problems, notes


