"""The device list both Macs share: `<library>/devices.json`.

The meta controller's: what controllers there are, each with the role that rows name.
No loadable patch reaches this file, and nothing here reaches a patch. Who holds which
controller stays on each Mac (`players.json`), and so does whether it is on
(`devices.here.json`, below). A root file is safe in the library: `Library.groups` and
`tools/migrate_library.py` walk folders only, and this is kept out of `library.py`.

**A new controller waits.** Plugging one in adopts nothing: the player board's tray shows
it (`ui_players.loose`), and dragging it to a player calls `adopt`.

**A role never renumbers.** Roles are row addresses, so:

- A role, once in the list, is never renumbered or given to another controller by the
  list, and a new entry goes at the end, so no controller's place among its kind (which
  names its rows) moves. An entry's own fields (`EDITABLE`: `name`, `taps`, `source`,
  `device`, `channels`) can be changed (`update`), and an entry dropped (`remove`); the
  role stays what rows name, so a row of a removed role waits as a controller not set up.
- A new role comes from what the controller *is*, never from when it arrived: an APC40 is
  ``apc40``, a pad is its model's id, any other MIDI port the slug of its name. Both Macs
  get the same name for the same controller, in any order.
- The second pad of a model is ``xbox-2``. A pad entry takes any pad of its model
  (`pads.models.matches`), and two of one model are alike to a row, so these are seats,
  not units, and it doesn't matter which was plugged in first.
- **Two MIDI desks with one name are one, to us.** mido lists a name once and opens the
  first port of that name (`mido.backends.rtmidi`: `get_devices`, `_open_port`), and only
  `midiports` and `midi.Ports` may reach it, so no ordinal could open the second. A desk
  with a name of its own (``APC40 mkII`` beside ``Akai APC40``, ``Launch Control XL 2``)
  is its own controller, with a ``port`` naming it exactly. The tray's tip says so.

**What's in charge.** `[[devices]]` in config.toml is a seed, read once per Mac: the Mac
that finds no list writes one from it; a Mac that finds a list adds what its config names
and the list lacks, the first time, and the shared entry stands where a role is in both.
From then on the file is not read for the list, and a note says so. With no
`[[devices]]`, the seed is `DEFAULTS` (`config.DEFAULT_DEVICES`). **A config.toml that didn't
read seeds nothing and spends nothing:** the read waits for a launch that can do it, and
the board says so. With no list yet, nothing is made, as that would be the defaults: an adopt
waits in this Mac's copy, which marks its own list as only those.

**A config.toml that won't parse names no library either,** so the list is looked for where
this Mac's copy says the library last was (`sharedfile.library_root`), and with no copy that
says, the launch stays on its copy: an adopt waits there for a good launch.

**On or off is each Mac's.** One Mac may have no Leap, so `enabled` in the file is only
what a Mac that has never said goes by. `<home>/devices.here.json` holds what this Mac
said: seeded once from its config.toml, and set from the player board.

**So is an interface's hardware.** An `audio-in` entry names one `device`, but each Mac has
its own (BlackHole on one, a Volt on the other), while its role and its analyzers are
shared so a patch reads the same lanes on both. `devices.here.json`'s ``device`` table
(role → a device name, or part of one) says which this Mac opens; `checked` lays it over
the shared entry, and the shared file is never written for it (`set_device_here`, from the
interface's pane). A role with no word here opens what the list names.

**The library not there.** The Drive may be unmounted at launch: the show still starts, on
`<home>/devices.last.json`, the list as this Mac last saw it, else this Mac's seed. `said`
says so on the board and a note on the SYSTEM page. Nothing is created in a folder that
isn't there. An adopt then stands for this run and waits in that copy, and reaches the
shared file when it's back, with no restart.

**The other Mac.** Drive moves the file's mtime and can land an older copy over ours, so
every write is read, merge, write, and an adopt is held for `HOLD_S` after its write: if a
file arrives without it, it is written back in. An `update` and a `remove` are held the same
way (but see `EDIT_FIGHTS`), and nothing is stored for them in the file: the merge applies this Mac's pending edits
to the file's list first (a removed role is dropped, an updated role's fields are laid over
what the file holds, and a role the file lacks is left lacking), then adds what waits. So
an older file that still has a removed entry or the old field values is put right within
`HOLD_S`; a newer edit of the same role on the other Mac wins only if it lands after the
hold lapses, and within it ours does. Two Macs holding conflicting edits (two updates of one
field, a remove against an adopt) would take turns, and each turn reopens the device, so an
edit is put back over a differing file at most `EDIT_FIGHTS` times after it was written; then
it is dropped and the file's value stands. Both Macs converge on the union, and neither
writes when the file already says it. A list that
can't be read (half synced, a newer build's) is never written over: the old list stands, the
devices keep running, and it is read again. A role adopted on both Macs as two different
controllers keeps the file's, and ours takes the next free name (`renames`, which the meta
controller's holders follow).

**No disk on the frame thread.** A File Provider folder can block for seconds, which is a
frozen projector. Every touch of the shared folder runs in `_cycle` on a worker of its own,
and `look`, `adopt` and `role_for` only read memory: a stalled mount stalls that thread and
nothing else, and after `STALL_S` the board says so. It stats once per `LOOK_S`; what fails
is tried again at most every `RETRY_MAX_S`, backing off. This Mac's own files go on another
worker, so a stalled Drive never holds them up. The launch waits for the first read for
`LAUNCH_S`, then goes on with what it has, and the file lands when it answers.

Call everything from the main thread.
"""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import apc40, config, sharedfile
from .pads.models import Model
from .players import NAMES
from .sharedfile import Worker as _Worker
from .sharedfile import put as _put
from .sharedfile import stat as _stat

FILE = "devices.json"
COPY = "devices.last.json"      # in the home, beside players.json
HERE = "devices.here.json"      # …and what's on, on this Mac
SCHEMA = "devices/1"
HERE_SCHEMA = "devices.here/1"
AUDIO_IN = "audio-in"           # the kind whose `device` each Mac may name for itself
EDIT_FIGHTS = 2                 # times an edit is put back over a file that differs, after it was written
HOLD_S = 600.0                  # how long a written adopt or edit is put back if a file lacks it
EDITABLE = ("name", "taps", "source", "device", "channels")     # the fields `update` sets
LOOK_S = 1.0                    # the worker stats the file this often
RETRY_S = 2.0                   # what failed is tried again after this, doubling…
RETRY_MAX_S = 30.0              # …up to this
STALL_S = 5.0                   # a look unanswered this long is said on the board
LAUNCH_S = 3.0                  # how long a launch waits for the first read
CLOSE_S = 0.5                   # how long a quit waits for a write already under way, then writes anyway
SYNC_S = 60.0                   # `sync`'s ceiling: past it, an error, not a guess
# nothing listed and nothing in config.toml: the devices that are there with no config
DEFAULTS = config.DEFAULT_DEVICES

_OK, _ABSENT, _GONE, _BAD, _SAME = (sharedfile.OK, sharedfile.ABSENT, sharedfile.GONE, sharedfile.BAD,
                                    sharedfile.SAME)


def _gone_words(what: str) -> str:
    return (f"The shared library isn't there: controllers from {what}. A new one is kept on "
            "this Mac until it's back.")


# ---------------------------------------------------------------- what a controller is called

def slug(name: str) -> str:
    """`name` as a role: lower case, a dash for anything else. No ':' (a role can't
    hold one) and no '@' (rows use it to name a role)."""
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "controller"


def midi_entry(port: str, *, another: bool = False) -> dict:
    """The entry for a MIDI port the Mac sees. `another`: an APC40 already listed reads a
    different port, so this one names its own."""
    if apc40.PORT_MATCH.lower() in port.lower():
        own = {"port": port} if another else {}
        return {"role": "apc40", "kind": "midi", "profile": "apc40", **own}
    return {"role": slug(port), "kind": "midi", "profile": "generic", "port": port}


def pad_entry(model: Model | None, vid: int | None = None, pid: int | None = None) -> dict:
    """The entry for a pad the Mac sees: by its model; one the model table doesn't know,
    by its USB id."""
    if model is not None and model.id != "generic":
        return {"role": model.id, "kind": "gamepad", "controller": model.id}
    if vid is not None and pid is not None:
        return {"role": f"pad-{vid:04x}-{pid:04x}", "kind": "gamepad",
                "controller": f"{vid:04x}:{pid:04x}"}
    return {"role": "pad-generic", "kind": "gamepad", "controller": "generic"}


def free_role(entry: dict, raw: list[dict]) -> str:
    """The entry's role, or its first free ``-2``, ``-3``: not one in `raw`, nor a
    player's name (`@p2` always means player 2), nor the hands' DAW sink's."""
    taken = {str(e.get("role", "")) for e in raw} | NAMES | {config.DAW_ROLE}
    base, n = str(entry["role"]), 1
    role = base
    while role in taken:
        n += 1
        role = f"{base}-{n}"
    return role


def _midi_id(e: dict) -> tuple[str, str]:
    """A MIDI entry's profile and the port it asks for: an APC40's own, with none named."""
    profile = str(e.get("profile") or "apc40")
    port = e.get("port") or (apc40.PORT_MATCH if profile == "apc40" else "")
    return profile, str(port).lower()


def _same(a: dict, b: dict) -> bool:
    """The same controller, whatever each is called? What it answers to."""
    if a.get("kind") != b.get("kind"):
        return False
    if a.get("kind") == "midi":
        return _midi_id(a) == _midi_id(b)
    if a.get("kind") == "gamepad":
        return a.get("controller", "any") == b.get("controller", "any")
    return {k: v for k, v in a.items() if k != "role"} == {k: v for k, v in b.items() if k != "role"}


# ---------------------------------------------------------------- the file

def _parse(data: bytes) -> tuple[list[dict], dict]:
    """(the list, the whole document). Whatever is in the file, a ValueError at the worst."""
    try:
        doc = json.loads(data.decode("utf-8"))
    except RecursionError as e:
        raise ValueError("nested too deep") from e
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA:
        raise ValueError(f"schema {doc.get('schema')!r}" if isinstance(doc, dict) else "not a table")
    raw = doc.get("devices")
    if not isinstance(raw, list) or not all(isinstance(e, dict) for e in raw):
        raise ValueError("devices is not a list of tables")
    return raw, doc


def _text(raw: list[dict], **more) -> str:
    return json.dumps({"schema": SCHEMA, "devices": raw, **more}, indent=2, default=str) + "\n"


@dataclass
class _Waiting:
    """An entry the shared file may not say yet."""

    entry: dict
    until: float | None = None      # None: not written
    adopted: bool = True            # a seed's gives way to the file; an adopt takes a free name


@dataclass
class _Edit:
    """An edit of an entry the shared file may not say yet: `fields` laid over the entry,
    or None for the entry dropped."""

    fields: dict | None
    until: float | None = None      # None: not written
    fights: int = 0                 # times put back over a file that differed, once written


# ---------------------------------------------------------------- the worker's half

@dataclass
class _Job:
    """What a cycle needs, copied: nothing here is shared with the main thread."""

    fallback: list[dict]
    waiting: list[tuple[str, dict, bool]]
    edits: list[tuple[str, dict | None]]
    seen: tuple
    force: bool
    may_make: bool


@dataclass
class _Seen:
    """What a cycle found."""

    state: str
    why: str = ""
    stat: tuple = ()
    merged: list[dict] | None = None
    wrote: bool = False
    write_error: str = ""
    moved: list[tuple[str, dict]] = field(default_factory=list)
    differs: list[str] = field(default_factory=list)
    applied: list[tuple[str, dict | None]] = field(default_factory=list)   # the job's edits
    adopts: list[tuple[str, dict]] = field(default_factory=list)    # the job's waiting entries
    fought: list[str] = field(default_factory=list)     # roles whose edit changed the file's list


def _read(path: Path, root: Path) -> tuple[list[dict] | None, str, str]:
    """(the list or None, `_OK` / `_ABSENT` / `_GONE` / `_BAD`, why)."""
    try:
        data = path.read_bytes()
    except FileNotFoundError:
        return None, _ABSENT if root.is_dir() else _GONE, ""
    except OSError as e:
        return None, _BAD if root.is_dir() else _GONE, str(e)
    try:
        return _parse(data)[0], _OK, ""
    except (ValueError, TypeError) as e:     # (UnicodeDecodeError is a ValueError)
        return None, _BAD, str(e)[:120]


def _without_enabled(e: dict) -> dict:
    return {k: v for k, v in e.items() if k != "enabled"}


def _edited(raw: list[dict], edits: list[tuple[str, dict | None]]) -> list[dict]:
    """`raw` with the edits applied: a removed role dropped, an updated one's fields laid
    over the entry `raw` holds (a role `raw` lacks stays lacking). A new list."""
    out = [dict(e) for e in raw]
    for role, fields in edits:
        if fields is None:
            out = [e for e in out if str(e.get("role", "")) != role]
        else:
            for e in out:
                if str(e.get("role", "")) == role:
                    e.update(copy.deepcopy(fields))
    return out


def _union(doc: list[dict], waiting: list[tuple[str, dict, bool]],
           edits: Sequence[tuple[str, dict | None]] = ()
           ) -> tuple[list[dict], list[tuple[str, dict]], list[str]]:
    """`doc` with `edits` applied, and what waits: (the list, the adopts that had to move,
    the seeds that gave way). The file's stands on a role in both; an adopt of a different
    controller under a role the file gave away takes a free name. A role removed and
    adopted again is dropped from the file's list first, so the adopt is added anew."""
    out = _edited(doc, list(edits))
    moved: list[tuple[str, dict]] = []
    differs: list[str] = []
    for role, entry, adopted in waiting:
        have = next((e for e in out if str(e.get("role", "")) == role), None)
        if have is None:
            out.append(dict(entry))
        elif adopted and have != entry and not _same(have, entry):
            made = {**entry, "role": free_role(entry, out)}
            moved.append((role, made))
            out.append(dict(made))
        elif not adopted and _without_enabled(have) != _without_enabled(entry):
            differs.append(role)
    return out, moved, differs


def _same_text(path: Path, text: str) -> bool:
    """Does the file hold exactly `text`? (Not its size: two entries of one length differ.)"""
    try:
        return path.read_bytes() == text.encode()
    except OSError:
        return False


def _cycle(path: Path, root: Path, job: _Job, tmp_name: str) -> _Seen:
    """One look at the shared file: a stat; if it moved, or something must be written, a
    read, a merge and, only if the file doesn't say it, a write. On the worker. Whatever the
    disk does and whatever the file holds, a `_Seen`."""
    try:
        stat = _stat(path, root)
        if stat == job.seen and not job.force:
            return _Seen(_SAME, stat=stat)
        doc, state, why = _read(path, root)
        if doc is None and state != _ABSENT:
            return _Seen(state, why=why, stat=_stat(path, root))
        if state == _ABSENT and not job.may_make:
            return _Seen(state, stat=stat)      # (nor for an adopt: it would bring the defaults)
        merged, moved, differs = _union(doc if doc is not None else job.fallback, job.waiting,
                                        job.edits)
        seen = _Seen(state, merged=merged, moved=moved, differs=differs, applied=list(job.edits))
        seen.adopts = [(r, dict(e)) for r, e, _ in job.waiting]
        if doc is not None:
            seen.fought = [r for r, f in job.edits if _edited(doc, [(r, f)]) != doc]
        wrote_text = ""
        if merged == doc:
            seen.wrote = True
        else:
            try:
                text = _text(merged)
                _put(path, text, tmp_name)
                seen.wrote, wrote_text = True, text
            except OSError as e:
                seen.write_error = str(e)[:120]
        seen.stat = _stat(path, root)
        if wrote_text and not _same_text(path, wrote_text):
            seen.stat = stat        # another write landed over ours: read again
        return seen
    except Exception as e:  # noqa: BLE001 — nothing a disk does reaches the app
        return _Seen(_BAD, why=f"{type(e).__name__}: {e}"[:120])


# ---------------------------------------------------------------- the list

class DeviceList:
    """The list, on this Mac. `raw` is as the file holds it; `checked` is what the
    registry opens. `root` the library, `home` this Mac's folder (None: tests, no files of
    its own). `said` is what the board shows, "" when all's well. `hold_seed`: this launch
    could not read its config.toml. `here` is what this Mac has said of on and off;
    `said_here`, what its config.toml says of it now."""

    def __init__(self, root: Path, home: Path | None = None, *, seed=DEFAULTS, listed: bool = False,
                 said_here: dict[str, bool] | None = None, no_midi_look: bool = False,
                 hold_seed: bool = False, notes: list[str] | None = None,
                 clock: Callable[[], float] = time.monotonic, local_only: bool = False):
        self.root = Path(root)
        self.path = self.root / FILE
        self.base = Path(home) if home is not None else self.root
        self.has_home = home is not None
        # (the library in the home needs no copy of it, unless a launch that couldn't say left one)
        self.copy = (self.base / COPY if home is not None
                     and (self.base != self.root or local_only or (self.base / COPY).exists()) else None)
        self.local_only = local_only            # no library known: this Mac's copy alone
        self.here_path = self.base / HERE if home is not None else None
        self.no_midi_look = no_midi_look
        self.notes = notes if notes is not None else []
        self.clock = clock
        self.held = ""                          # what stands all run: the seed not read
        self.raw: list[dict] = []
        self.waiting: dict[str, _Waiting] = {}
        self.edits: dict[str, _Edit] = {}       # role -> an update or remove, held like `waiting`
        self.here: dict[str, bool] = {}
        self.here_device: dict[str, str] = {}   # role -> this Mac's hardware for that interface
        self.renames: list[tuple[str, str]] = []     # roles a rename moved: the holders follow
        self._said = ""
        self._unread = False
        self._dirty = False
        self._copy_text: str | None = None
        self._seen: tuple = ()
        self._from = ""
        self._tmp = f"{FILE}.{os.getpid()}.{id(self):x}.tmp"
        self._shared = _Worker("device list: library")
        self._local = _Worker("device list: this Mac")
        self._done: deque[_Seen] = deque()
        self._asked = False
        self._asked_at = 0.0
        self._next = float("-inf")
        self._delay = RETRY_S
        self._may_make = not hold_seed
        self._told: set[str] = set()
        self._hold = hold_seed
        self._here_text: str | None = None      # set this run, so a quit saves it
        self._local_lock = threading.Lock()     # one write of this Mac's files at a time
        self._closing = False
        self._copy_was_held = False
        self._held_list = False         # this run's list is only the defaults: not to be kept as one
        self._open([dict(e) for e in seed], listed, said_here or {}, hold_seed)

    @classmethod
    def open(cls, cfg: dict, home: Path) -> DeviceList:
        """This launch's list, and `cfg`'s device list taken from it. Called before the
        windows and before a `Library`: it reads the configured path itself, and waits for
        that `LAUNCH_S` at the most."""
        lp = cfg.get("library", {}).get("path", "")
        notes = cfg.setdefault("notes", [])
        hold = "device_seed" not in cfg
        root, local = sharedfile.library_root(lp, hold, home / COPY, home, FILE)
        out = cls(root, home, seed=cfg.get("device_seed", DEFAULTS),
                  listed=bool(cfg.get("device_seed_listed")), said_here=cfg.get("device_here"),
                  no_midi_look=bool(cfg.get("no_midi_look")), hold_seed=hold, notes=notes,
                  local_only=local)
        entries, problems, said = out.checked()
        notes += [*problems, *said]
        config.take_devices(cfg, entries)
        return out

    def checked(self) -> tuple[list[dict], list[str], list[str]]:
        """(entries, problems, notes): `config.listed_devices` over the list, and on or off
        as this Mac says. Whatever the list holds, it doesn't raise."""
        try:
            return config.listed_devices(self._as_here(self.raw), self.base, self.here)
        except Exception as e:  # noqa: BLE001 — a shared file never stops the show
            return [], [f"devices: {FILE} would not check: {type(e).__name__}: {e}"[:200]], []

    def _as_here(self, raw: list[dict]) -> list[dict]:
        """`raw` with each interface this Mac names its own hardware for opening that."""
        if not self.here_device:
            return raw
        return [{**e, "device": self.here_device[str(e.get("role", ""))]}
                if e.get("kind") == AUDIO_IN and str(e.get("role", "")) in self.here_device else e
                for e in raw]

    @property
    def said(self) -> str:
        return self._said or self.held

    # ---- the launch ----

    def _read_local(self, path: Path | None) -> dict | None:
        """One of this Mac's own files: its document, or None."""
        if path is None:
            return None
        try:
            doc = json.loads(path.read_bytes().decode("utf-8"))
            if not isinstance(doc, dict):
                raise TypeError("not a table")
            return doc
        except FileNotFoundError:
            return None
        except (OSError, ValueError, TypeError, RecursionError) as e:
            self._note(f"devices: {path.name} could not be read ({e}): not used")
            return None

    def _read_copy(self) -> tuple[list[dict], list[tuple[dict, bool]]] | None:
        doc = self._read_local(self.copy)
        if doc is None:
            return None
        self._copy_was_held = doc.get("held") is True
        raw = doc.get("devices")
        if doc.get("schema") != SCHEMA or not isinstance(raw, list):
            self._note(f"devices: {COPY} is not a list: not used")
            return None
        kept = [(w["entry"], w.get("adopted") is not False) for w in doc.get("unwritten", ())
                if isinstance(w, dict) and isinstance(w.get("entry"), dict) and "role" in w["entry"]]
        return [e for e in raw if isinstance(e, dict)], kept

    def _read_here(self) -> dict[str, bool] | None:
        """What this Mac has said of on and off; None: it has never been read from config.toml.
        Its interfaces' hardware lands in `here_device`."""
        doc = self._read_local(self.here_path)
        if doc is None or doc.get("schema") != HERE_SCHEMA or not isinstance(doc.get("on"), dict):
            return None
        dev = doc.get("device")
        self.here_device = ({str(r): v.strip() for r, v in dev.items() if isinstance(v, str) and v.strip()}
                            if isinstance(dev, dict) else {})
        return {str(r): v for r, v in doc["on"].items() if isinstance(v, bool)}

    def _open(self, seed: list[dict], listed: bool, said_here: dict[str, bool], hold: bool) -> None:
        last = self._read_copy()
        here = self._read_here()
        self._from = "this Mac's last list" if last is not None else "this Mac's config.toml"
        for e, adopted in last[1] if last is not None else ():
            self.waiting[str(e["role"])] = _Waiting(e, adopted=adopted)
        # a copy from a launch that read neither config.toml nor a list is only defaults
        usable = last is not None and not self._copy_was_held
        self.raw = [dict(e) for e in (last[0] if usable and last is not None else seed)]
        self._held_list = hold and not usable
        self.raw += [dict(w.entry) for role, w in self.waiting.items()
                     if not any(str(e.get("role", "")) == role for e in self.raw)]
        if hold:
            # no seed to read: a later launch reads it, so nothing here counts as that
            self.held = ("config.toml didn't read, so the controllers it lists weren't either: "
                         "fix it and relaunch. With no list yet, a new one is kept on this Mac until then.")
            self._note(f"devices: {self.held}")
            self.here = here or {}
        elif here is None and self.has_home:
            # this Mac's one read of its config.toml: what it says of on and off, and what
            # it adds. A role the list has keeps the list's. (The default list adds
            # nothing: a Mac that said nothing has nothing to add.)
            self.here = dict(said_here)
            self._save_here()
            for e in seed:
                if listed or e not in DEFAULTS:
                    self.waiting.setdefault(str(e.get("role", "")), _Waiting(e, adopted=False))
        else:
            self.here = here or {}
            if listed and self.has_home:
                self._note(f"devices: config.toml's [[devices]] is not read: {FILE} in the "
                           "library says, and it's set from the player board")
            for role, on in said_here.items():
                if self.here.get(role, on) != on:
                    self._note(f"devices: config.toml says {role} is {'on' if on else 'off'}, and this "
                               "Mac has it otherwise: it's set from the player board")
        self._give()
        if self._shared.wait(LAUNCH_S):
            self._take()
            self._dirty = False
        else:
            self._say(f"The shared library isn't answering: controllers from {self._from}.")

    # ---- keeping up ----

    def _job(self) -> _Job:
        unwritten = self._unwritten_adopts() or self._unwritten_edits()
        return _Job([dict(e) for e in self.raw],
                    [(r, dict(w.entry), w.adopted) for r, w in self.waiting.items()],
                    self._edit_list(), self._seen, bool(unwritten or self._unread or self._said), self._may_make)

    def _unwritten_adopts(self) -> bool:
        return any(w.until is None for w in self.waiting.values())

    def _unwritten_edits(self) -> bool:
        return any(e.until is None for e in self.edits.values())

    def _edit_list(self) -> list[tuple[str, dict | None]]:
        """The edits still held: one that has been put back `EDIT_FIGHTS` times is dropped."""
        for role in [r for r, e in self.edits.items() if e.fights >= EDIT_FIGHTS]:
            del self.edits[role]
            w = self.waiting.get(role)
            if w is not None and w.until is not None:
                del self.waiting[role]      # (held no more: the file's entry stands)
        return [(r, copy.deepcopy(e.fields)) for r, e in self.edits.items()]

    def _give(self) -> None:
        """A cycle, on the worker. At most one is out."""
        if self.local_only:
            return
        job = self._job()
        self._asked, self._asked_at = True, self.clock()
        path, root, tmp = self.path, self.root, self._tmp
        self._shared.give(lambda: self._done.append(_cycle(path, root, job, tmp)))

    def _take(self) -> None:
        while self._done:
            self._landed(self._done.popleft())

    def _backoff(self, now: float) -> None:
        self._next = now + self._delay
        self._delay = min(self._delay * 2, RETRY_MAX_S)

    def _landed(self, r: _Seen) -> None:
        """A cycle's answer, on the main thread."""
        now = self.clock()
        self._asked = False
        self._seen = r.stat
        if r.state == _SAME or (r.state == _ABSENT and r.merged is None):
            self._next, self._delay = now + LOOK_S, RETRY_S
            if self._said:
                self._said = ""
            self._keep_copy()
            return
        self._unread = r.state == _BAD
        if r.merged is None:
            words = (_gone_words(self._from) if r.state == _GONE else
                     f"{FILE} could not be read ({r.why}): controllers as they were, "
                     "and nothing is written over it.")
            self._say(words)
            self._keep_copy()
            self._backoff(now)
            return
        for old, made in r.moved:
            new = str(made["role"])
            self.waiting.pop(old, None)
            self.waiting[new] = _Waiting(made)
            self.renames.append((old, new))
            if old in self.here or old in self.here_device:     # what this Mac said of it
                if old in self.here:
                    self.here[new] = self.here.pop(old)
                if old in self.here_device:
                    self.here_device[new] = self.here_device.pop(old)
                self._save_here()
            self._note(f"devices: the other Mac named another controller {old}: this one is {new}")
        self._held_list = False
        merged = _edited(r.merged, self._edit_list())       # (edits made since the job went out)
        have = {str(e.get("role", "")) for e in merged}
        merged += [dict(w.entry) for role, w in self.waiting.items() if role not in have]   # since
        if merged != self.raw:
            self.raw, self._dirty = merged, True
        for role in r.differs:
            if role not in self._told:
                self._told.add(role)
                self._note(f"devices: config.toml says otherwise of {role}: {FILE} in the library stands")
        if r.state == _ABSENT:
            # just made here. The other Mac's may land on it, so held
            for e in r.merged:
                self.waiting.setdefault(str(e.get("role", "")), _Waiting(e, adopted=False))
            self._note(f"devices: {self.path} made from {self._from}: from now on it says "
                       "what controllers there are, on both Macs")
        if r.wrote:
            if self._said:
                self._note(f"devices: {FILE} is back")
            self._said, self._from = "", "this Mac's last list"
            until = now + HOLD_S
            written = {str(e.get("role", "")) for e in r.merged}
            for role, w in self.waiting.items():
                if w.until is None and role in written and (role, w.entry) in r.adopts:
                    w.until = until
            for role, e in self.edits.items():
                if (role, e.fields) not in r.applied:
                    continue
                if e.until is None:
                    e.until = until
                elif role in r.fought:
                    e.fights += 1
            self._next, self._delay = now + LOOK_S, RETRY_S
        else:
            self._say(f"{FILE} not written ({r.write_error}): kept on this Mac, and tried again.")
            self._backoff(now)
        self._keep_copy()

    def _copy_now(self) -> str:
        unwritten = [{"entry": w.entry, "adopted": w.adopted}
                     for w in self.waiting.values() if w.until is None]
        more: dict = {"held": True} if self._held_list else {}
        if not self.local_only:
            more["library"] = str(self.root)    # (for a launch whose config.toml doesn't say)
        return _text(self.raw, unwritten=unwritten, **more)

    def _keep_copy(self) -> None:
        if self.copy is None:
            return
        text = self._copy_now()
        if text == self._copy_text:
            return
        self._copy_text = text
        self._local.give(lambda path=self.copy, text=text: self._put_local(path, text))

    def _save_here(self) -> None:
        # (not on a launch that didn't read config.toml: the file is the mark of that read)
        if self.here_path is not None and not self._hold:
            doc: dict = {"schema": HERE_SCHEMA, "on": self.here}
            if self.here_device:
                doc["device"] = self.here_device
            text = json.dumps(doc, indent=2) + "\n"
            self._here_text = text
            self._local.give(lambda path=self.here_path, text=text: self._put_local(path, text))

    def _put_local(self, path: Path, text: str) -> None:
        with self._local_lock:
            if self._closing:
                return                      # a quit writes the newest itself
            try:
                _put(path, text, still=lambda: not self._closing)
            except OSError as e:
                self._note(f"devices: {path.name} not written: {e}")

    def look(self) -> bool:
        """Has the list changed? Called every `devices.WATCH_FRAMES`, and it reads memory:
        what the worker found, and it gives the worker its next cycle when one is due."""
        self._take()
        now = self.clock()
        for role, w in list(self.waiting.items()):
            if w.until is not None and now >= w.until:
                del self.waiting[role]
        for role, e in list(self.edits.items()):
            if e.until is not None and now >= e.until:
                del self.edits[role]
        if self._asked:
            if now - self._asked_at >= STALL_S:
                self._say("The shared library isn't answering: controllers as they are, and a "
                          "new one is kept on this Mac until it does.")
        elif now >= self._next:
            self._give()
        dirty, self._dirty = self._dirty, False
        return dirty

    def sync(self, timeout: float = SYNC_S) -> None:
        """Wait for a whole cycle, for what isn't the frame: the tests, and tools. A TimeoutError
        past `timeout`: going on would be a guess at what the disk holds."""
        def waited(worker: _Worker) -> None:
            if not worker.wait(timeout):
                raise TimeoutError(f"{worker.name}: nothing after {timeout} s")
        waited(self._shared)
        self._take()
        self._give()
        waited(self._shared)
        self._take()
        waited(self._local)

    def close(self) -> None:
        """A quit, which may block: this Mac's own files are written here and now, and a
        failure is said, as an adopt made with no library lives only in the copy. A write
        already under way gets `CLOSE_S`, and one that outlasts it won't land over this. With
        the library in the home there is no copy, so what's unwritten goes to the file. A stalled
        Drive holds up nothing."""
        self._take()
        self._closing = True
        got = self._local_lock.acquire(timeout=CLOSE_S)
        try:
            saves = [(self.copy, self._copy_now())] if self.copy is not None else []
            if self.here_path is not None and self._here_text is not None:
                saves.append((self.here_path, self._here_text))
            for path, text in saves:
                try:
                    _put(path, text, f"{path.name}.quit.tmp")
                except OSError as e:
                    words = f"devices: {path.name} not saved at quit ({e}): what only it held is lost"
                    self._note(words)
                    print(words, file=sys.stderr)
        finally:
            if got:
                self._local_lock.release()
        if self.copy is None and (self._unwritten_adopts() or self._unwritten_edits()):
            self._shared.wait(CLOSE_S)
            self._take()
            if self._unwritten_adopts() or self._unwritten_edits():
                self._landed(_cycle(self.path, self.root, self._job(), f"{self._tmp}.quit"))
        elif self._unwritten_edits() and not self.local_only:
            # an edit is in no copy: one last try at the library, for `CLOSE_S` at most
            self._shared.wait(CLOSE_S)
            self._take()
            if self._unwritten_edits():
                box: list[_Seen] = []
                job, tmp = self._job(), f"{self._tmp}.quit"
                t = threading.Thread(target=lambda: box.append(_cycle(self.path, self.root, job, tmp)),
                                     daemon=True)
                t.start()
                t.join(CLOSE_S)
                if box:
                    self._landed(box[0])
                if self._unwritten_edits():
                    self._note(f"devices: an edit of {FILE} was not written before quit: the "
                               "library's entry returns")
                    self.path.with_name(tmp).unlink(missing_ok=True)
        # DEBT: device-list-edit-lost-without-library

    # ---- adopting, and on or off ----

    def adopt(self, entry: dict) -> str:
        """`entry` into the list, at its end: a controller (`midi_entry`, `pad_entry`) or an
        analyzer (`interface_map.analyzer_entry`); its role, the entry's own when free, else the
        next free one (`free_role`). A MIDI port already listed, adopted a moment ago on the other Mac,
        keeps that entry. The caller applies the list. Memory only: the worker writes it,
        and if the file gave its name away meanwhile, `renames` says what it became."""
        self._take()
        role = self.role_for(entry)
        if any(str(e.get("role", "")) == role for e in self.raw):
            return role
        made = {**entry, "role": role}
        self.raw = [*self.raw, made]
        self.waiting[role] = _Waiting(made)
        self._keep_copy()
        self._next = float("-inf")          # (the next look gives it, if one is out now)
        if not self._asked:
            self._give()
        return role

    def update(self, role: str, /, **fields) -> bool:
        """Set the own fields of the entry `role` (`EDITABLE`) to `fields`; False when the
        list holds no such role. A ValueError for any other field, `role` included: the role
        is what rows name. Memory first, as `adopt`: the worker writes it, and the list is
        held to it for `HOLD_S` after (a file that arrives with the old values gets them
        changed again). The caller applies the list."""
        bad = [k for k in fields if k not in EDITABLE]
        if bad:
            raise ValueError(f"a device's {', '.join(sorted(bad))} can't be updated here "
                             f"(only {', '.join(EDITABLE)})")
        self._take()
        have = next((e for e in self.raw if str(e.get("role", "")) == role), None)
        if have is None:
            return False
        fields = copy.deepcopy(fields)
        if all(have.get(k) == v for k, v in fields.items()):
            return True
        self.raw = [{**e, **fields} if e is have else e for e in self.raw]
        w = self.waiting.get(role)
        if w is not None:
            w.entry = {**w.entry, **fields}
            w.until = None                  # (the file doesn't say it yet)
        before = self.edits.get(role)
        if before is None or before.fields is not None:     # (a pending remove stays one)
            sofar = (before.fields if before is not None else None) or {}
            self.edits[role] = _Edit({**sofar, **fields})
        self._edited_now()
        return True

    def remove(self, role: str) -> bool:
        """Drop the entry `role`; False when the list holds none. Held as `update` is: a
        file that arrives still listing it has it dropped again within `HOLD_S`. What waits
        to be written under that role goes with it, and an `adopt` of it again adds the
        controller anew. The caller applies the list."""
        return self.remove_many([role]) == [role]

    def remove_many(self, roles) -> list[str]:
        """Drop every entry of `roles` in one edit: one list in memory and one write, so
        the other Mac never reads a list with some of them gone and the rest left (an
        interface's analyzers with their interface, say). Each is held as `remove` holds
        it. Returns the roles the list held, in the order given. The caller applies the
        list."""
        self._take()
        held = {str(e.get("role", "")) for e in self.raw}
        gone = [r for r in dict.fromkeys(roles) if r in held]
        if not gone:
            return []
        self.raw = [e for e in self.raw if str(e.get("role", "")) not in gone]
        for role in gone:
            self.waiting.pop(role, None)
            self.edits[role] = _Edit(None)
            if role in self.here or role in self.here_device:   # (what this Mac said of it)
                self.here.pop(role, None)
                self.here_device.pop(role, None)
                self._save_here()
        self._edited_now()
        return gone

    def _edited_now(self) -> None:
        self._dirty = True
        self._keep_copy()
        self._next = float("-inf")
        if not self._asked:
            self._give()

    def role_for(self, entry: dict) -> str:
        """What adopting `entry` now would call it (the tray's tooltip)."""
        if entry.get("kind") == "midi":
            same = next((e for e in self.raw if _same(e, entry)), None)
            if same is not None:
                return str(same["role"])
        return free_role(entry, self.raw)

    def is_on(self, role: str) -> bool:
        """Is `role` on, on this Mac?"""
        if role in self.here:
            return self.here[role]
        entry = next((e for e in self.raw if e.get("role") == role), None)
        return entry is None or entry.get("enabled", True) is True

    def set_here(self, role: str, on: bool) -> None:
        """`role` on or off, on this Mac alone, from now on. The caller applies the list."""
        self.here[role] = bool(on)
        self._save_here()

    def device_here(self, role: str) -> str | None:
        """The hardware this Mac opens for interface `role` when it names its own; else None."""
        return self.here_device.get(role)

    def set_device_here(self, role: str, device: str | None) -> None:
        """Interface `role` opens `device` (a name, or part of one) on this Mac alone, from
        now on; None or blank: what the shared list names. The caller applies the list."""
        name = (device or "").strip()
        if name:
            self.here_device[role] = name
        else:
            self.here_device.pop(role, None)
        self._save_here()

    def take_renames(self) -> list[tuple[str, str]]:
        out, self.renames = self.renames, []
        return out

    # ---- saying ----

    def _note(self, note: str) -> None:
        self.notes.append(note[:200])

    def _say(self, words: str) -> None:
        if words != self._said:
            self._said = words
            self._note(f"devices: {words}")

