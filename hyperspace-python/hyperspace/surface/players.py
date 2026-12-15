"""The players' reads and verbs, as a client in the ``panel`` role sends them:
who holds what and which deck each duty is on, what the Mac sees that no
entry reads, and the moves of the player select screen.

**Reads** (`players`, `loose`), as data:

- `players`: each player's number, duty, the controllers it holds, whether it
  holds a listed one, and the deck its duty is on; each duty's deck; the deck
  each controller's pointer is on; what the players' file said
  (`Players.error`); what ⌘Z over the board last said (`MetaPlayers.heard`)
  and how many presses have said something (``heard_n``: a new press, a new number); each listed controller as the
  board draws it (`device`), by the roles the players hold; and the shared list's state (`DeviceList`: its
  words, its roles and which are on here), None with no list.
- `loose`: the controllers the Mac sees that no entry reads: a MIDI port, a
  pad a hub reads, a pad GLFW sees. Each with the entry adopting it lists
  (`devicelist.midi_entry`, `pad_entry`) and the role it would be adopted as
  (`DeviceList.role_for`). Never raises: a look that fails costs the tray
  that look, and why MIDI could not be looked at is its ``midi_why``.

**Verbs**, each a batch of its own, named by the player's number as its id:

- ``move_player`` (`MetaController.move_player`): the player to ``duty``
  (``on_air`` or ``off_air``).
- ``register`` (`MetaController.register`): the player holds ``role``.
- ``adopt``: ``entry``, a controller from the tray, into the shared list
  (`DeviceList.adopt`), held by the player (`register`), the list applied
  (`DeviceRegistry.relist`).
- ``here``: ``role`` on or off on this Mac alone (``on``,
  `DeviceList.set_here`), the list applied. It names no player: its id is
  the role.

A move is one step on the meta controller's stack, the one
`MetaController.move_player` or `register` pushes and labels, closed when it
lands (`undo.landed`); ``here`` is no step. A move's result carries what the
board says of it: the decks it left and reached, what the player holds, the
players' file's error, whether ⌘Z would take it back (`undo.takes_back`), and
for a controller whether it reopened and the rows it answers.

The meta controller and the device registry are duck-typed."""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from typing import Any

from .. import apc40, devicelist, devices, undo
from ..midiports import port_names
from ..pads import models
from ..players import Duty
from ..pointer import deck_number
from .commands import Command
from .refusal import BAD_VALUE, NO_DEVICES, NO_PLAYERS, Refusal

VERBS = ("move_player", "register", "adopt", "here")
OURS = "hyperspace"      # a virtual port of our own is listed as an input too: never loose
NO_META = "no players here: this engine has no meta controller"
NO_LIST = "this panel has no device list to adopt into"

Landing = Callable[[], dict[str, Any]]


# ---------------------------------------------------------------- reading

def players(meta: Any, regs: Any) -> dict[str, Any] | None:
    """Who holds what, and where each is (see the module); None with no meta controller."""
    if meta is None:
        return None
    ps = meta.players
    known = set(getattr(ps, "known", ()))
    out, roles = [], []
    for p in ps:
        holds = list(ps.controllers_of(p.number))
        roles += holds
        out.append({"number": p.number, "duty": p.duty.value, "holds": holds,
                    "active": any(r in known for r in holds),
                    "deck": _deck_no(meta, meta.deck_of_player(p.number))})
    moves = getattr(getattr(meta, "undo", None), "moves", None)
    store = getattr(regs, "store", None)
    return {
        "players": out,
        "decks": {d.value: _deck_no(meta, meta.deck_for(d)) for d in Duty},
        "pointers": {r: _deck_no(meta, p.deck) for r, p in dict(meta.pointers).items()},
        "error": ps.error or "",
        "heard": getattr(moves, "heard", None),
        "heard_n": getattr(moves, "heard_n", 0),
        "devices": None if regs is None else {
            r: device(d, r) for r in roles if (d := regs.get(r)) is not None},
        "list": None if store is None else {
            "said": store.said, "roles": [str(e.get("role", "")) for e in store.raw],
            "on": {str(e.get("role", "")): store.is_on(str(e.get("role", ""))) for e in store.raw}},
    }


def device(d: Any, role: str) -> dict[str, Any]:
    """A listed controller, `role`, as the board draws it: its kind, its pad's model
    (by its own, else by the model its entry names), its entry, its status
    line ("error" for one that raises), and a pad's qualifier."""
    kind = getattr(d, "kind", "")
    entry = dict(getattr(d, "entry", None) or {})   # an `OffDevice` has only this to say what it is
    model = None
    if kind == "gamepad":
        model = getattr(d, "model", None)
        spec = models.parse_spec(entry.get("controller", "any"))
        if model is None and spec is not None:
            model = models.MODELS.get(spec)
    try:
        status = str(d.status)
    except Exception:  # noqa: BLE001 — a status line never takes the read down
        status = "error"
    pad = isinstance(d, devices.PadDevice)
    return {"role": role, "kind": kind, "entry": entry, "status": status,
            "model": _model(model), "pad": pad, "qualifier": d.qualifier if pad else None}


def _model(m: Any) -> dict[str, str] | None:
    return None if m is None else {"id": m.id, "name": m.name, "family": m.family}


def _deck_no(meta: Any, deck: Any) -> int:
    return deck_number(meta.decks, deck)


def _off(d: Any) -> bool:
    """A pad entry not connected: one a pad the Mac sees may be spoken for by."""
    try:
        return not str(d.status).startswith("connected")
    except Exception:  # noqa: BLE001 — as `device`
        return True


def loose(regs: Any) -> dict[str, Any]:
    """What the Mac sees that no entry reads (see the module): ``items``, each
    with its ``name``, ``kind`` (``midi`` or ``gamepad``), ``apc`` (an APC40's
    port), ``model``, ``entry`` and ``adopt_as``; and ``midi_why``, None when
    MIDI was not looked at. A pad an
    entry is off for, or is waiting to take, is that entry's: one pad each."""
    waiting = [d for d in (regs if regs is not None else ())
               if getattr(d, "kind", "") == "gamepad" and _off(d)]

    def spoken_for(model, vid=None, pid=None) -> bool:
        for d in waiting:
            spec = (getattr(d, "entry", None) or {}).get("controller", "any")
            if models.matches(spec, model, vid, pid):
                waiting.remove(d)
                return True
        return False
    store = getattr(regs, "store", None)
    claims = getattr(getattr(regs, "ctx", None), "pads", None)
    hub = getattr(claims, "hub", None)
    out: list[dict[str, Any]] = []
    why: str | None = None
    try:
        if regs is not None:
            got, why = _loose_midi(regs)
            out += got
    except Exception as e:  # noqa: BLE001 — see the docstring; the pads are still looked for
        why = f"MIDI: {type(e).__name__}: {e}"[:120]
    with contextlib.suppress(Exception):     # see the docstring: what was seen stays
        if hub is not None:
            for path, r in list(hub.readers.items()):
                vid, pid = getattr(r, "vid", None), getattr(r, "pid", None)
                if path not in hub.held and not spoken_for(r.model, vid, pid):
                    out.append(_pad(str(r.name), r.model, devicelist.pad_entry(r.model, vid, pid)))
        import glfw
        taken = getattr(claims, "taken", {})
        for j in range(glfw.JOYSTICK_1, glfw.JOYSTICK_LAST + 1):
            if j in taken or not glfw.joystick_present(j):
                continue
            vid, pid = models.glfw_ids(glfw.get_joystick_guid(j))
            model = models.by_ids(vid, pid)
            # a pad the hid road reads shows here as well: the hub says if it is free
            if model.road == "hid" and hub is not None:
                continue
            if not spoken_for(model, vid, pid):
                out.append(_pad(model.name, model, devicelist.pad_entry(model, vid, pid)))
    for item in out:
        item["adopt_as"] = _role_for(store, item["entry"])
    return {"items": out, "midi_why": why}


def _pad(name: str, model: Any, entry: dict) -> dict[str, Any]:
    return {"name": name, "kind": "gamepad", "apc": False, "model": _model(model), "entry": entry}


def _role_for(store: Any, entry: dict) -> str | None:
    try:
        return store.role_for(entry) if store is not None else None
    except Exception:  # noqa: BLE001 — a tooltip's words never take the tray down
        return None


def _loose_midi(regs: Any) -> tuple[list[dict[str, Any]], str | None]:
    """MIDI ports the Mac sees that no entry reads, when this Mac may look, and why
    it could not look (None: it did not look). A desk's entry, on or off, reads the one port `midi.find_port`
    gives it, so another port that it merely resembles is still loose. A sink's
    ports aren't controllers, and all they match stay out; a virtual one is our own."""
    store = getattr(regs, "store", None)
    if store is None or store.no_midi_look:
        return [], None
    from ..midi import find_port  # (late: midi is imported behind a device's entry)
    seen = port_names()
    read: set[str] = set()
    sinks: list[str] = []
    an_apc = False
    for d in regs:
        e = getattr(d, "entry", None) or {}
        if getattr(d, "kind", "") == "midi":
            apc = str(e.get("profile") or "apc40") == "apc40"
            an_apc = an_apc or apc
            match = e.get("port") or (apc40.PORT_MATCH if apc else None)
            port = find_port(seen.inputs, str(match)) if match else None
            if port is not None:
                read.add(port)
        else:
            sinks += [str(e[k]).lower() for k in ("port", "out", "in") if e.get(k)]
    out = []
    for port in seen.inputs:
        low = port.lower()
        if port in read or OURS in low or any(n in low for n in sinks):
            continue
        out.append({"name": port, "kind": "midi", "apc": apc40.PORT_MATCH.lower() in low,
                    "model": None, "entry": devicelist.midi_entry(port, another=an_apc)})
    return out, seen.in_why


# ---------------------------------------------------------------- the verbs

def check(meta: Any, regs: Any, cmd: Command) -> Landing | Refusal:
    """`cmd`, one of `VERBS`, checked: its landing, or why not."""
    if meta is None:
        return Refusal(NO_PLAYERS, NO_META)
    if cmd.verb == "here":
        return _here(meta, regs, cmd)
    try:
        number = int(cmd.id)
        meta.players.get(number)
    except ValueError:
        return Refusal(BAD_VALUE, f"{cmd.verb}: no player {cmd.id!r} (1 to 4)")
    if cmd.verb == "move_player":
        try:
            duty = Duty(cmd.args["duty"])
        except ValueError:
            return Refusal(BAD_VALUE, f"move_player {cmd.id}: a duty is "
                                      f"{' or '.join(d.value for d in Duty)}, not {cmd.args['duty']!r}")
        return lambda: _moved(meta, number, duty)
    if cmd.verb == "register":
        role = cmd.args["role"]
        if not _known(meta, regs, role):
            return Refusal(NO_DEVICES, f"register {cmd.id}: no controller {role!r} is listed or held")
        return lambda: _registered(meta, regs, role, number)
    entry = cmd.args["entry"]
    store = getattr(regs, "store", None)
    if store is None:
        return Refusal(NO_DEVICES, NO_LIST)
    if not isinstance(entry, dict) or not entry.get("kind"):
        return Refusal(BAD_VALUE, f"adopt {cmd.id}: an entry is a device list's entry, not {entry!r}")
    return lambda: _adopted(meta, regs, store, entry, number)


def _known(meta: Any, regs: Any, role: str) -> bool:
    """Is `role` a controller: one the players are told is listed or hold, or one
    the registry or its shared list names?"""
    ps, store = meta.players, getattr(regs, "store", None)
    return (role in getattr(ps, "known", ()) or role in getattr(ps, "held", {})
            or (regs is not None and regs.get(role) is not None)
            or (store is not None and any(e.get("role") == role for e in store.raw)))


def _closed(meta: Any, moved: bool) -> bool:
    """Would ⌘Z over the board take back the step just begun, which then closes:
    a move is a step of its own, however many land in a frame. A move that moved
    nothing began no step: it closes none, and promises nothing."""
    stack = getattr(meta, "undo", None)
    if not moved:
        return False
    back = undo.takes_back(stack, here_now=True) if isinstance(stack, undo.Undo) else False
    if isinstance(stack, undo.Undo):
        undo.landed(stack)
    return back


# DEBT: player-steps-unlabelled
def _moved(meta: Any, number: int, duty: Duty) -> dict[str, Any]:
    left = _deck_no(meta, meta.deck_of_player(number))
    moved = meta.players.get(number).duty != duty
    meta.move_player(number, duty)
    return {"verb": "move_player", "id": str(number), "duty": duty.value,
            "roles": list(meta.players.controllers_of(number)), "left": left,
            "reached": _deck_no(meta, meta.deck_of_player(number)),
            "error": meta.players.error or "", "takes_back": _closed(meta, moved)}


def _registered(meta: Any, regs: Any, role: str, number: int) -> dict[str, Any]:
    was = regs.get(role) if regs is not None else None
    moved = meta.players.player_of(role).number != number
    meta.register(role, number)
    back = _closed(meta, moved)
    now = regs.get(role) if regs is not None else None
    pad = isinstance(now, devices.PadDevice)
    pads = [d for d in regs if isinstance(d, devices.PadDevice)] if regs is not None else []
    return {"verb": "register", "id": str(number), "role": role,
            "deck": _deck_no(meta, meta.deck_of_player(number)),
            "reopened": now is not was and was is not None,
            "address": now.qualifier if pad else None,
            "no_first_pad": bool(pads) and all(d.qualifier for d in pads),
            "error": meta.players.error or "", "takes_back": back}


def _adopted(meta: Any, regs: Any, store: Any, entry: dict, number: int) -> dict[str, Any]:
    """Held before it's applied, so it opens under its right name the first time."""
    role = store.adopt(entry)
    moved = meta.players.player_of(role).number != number
    meta.register(role, number)
    _closed(meta, moved)
    regs.relist()
    return {"verb": "adopt", "id": str(number), "role": role,
            "deck": _deck_no(meta, meta.deck_of_player(number)), "said": store.said or "",
            "error": meta.players.error or ""}


def _here(meta: Any, regs: Any, cmd: Command) -> Landing | Refusal:
    store = getattr(regs, "store", None)
    if store is None:
        return Refusal(NO_DEVICES, "this panel has no device list to turn a controller on or off in")
    on = cmd.args["on"]
    if not isinstance(on, bool):
        return Refusal(BAD_VALUE, f"here {cmd.id} takes on as true or false, not {on!r}")
    if not any(e.get("role") == cmd.id for e in store.raw):
        return Refusal(NO_DEVICES, f"{cmd.id} is not on the device list")

    def land() -> dict[str, Any]:
        store.set_here(cmd.id, on)
        regs.relist()
        return {"verb": "here", "id": cmd.id, "on": on, "error": meta.players.error or ""}
    return land
