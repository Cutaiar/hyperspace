"""The players' reads and verbs, as a client in the ``panel`` role sends them:
who holds what and which deck each duty is on, and the moves of the player
select screen.

**Reads** (`players`), as data:

- `players`: each player's number, duty, the controllers it holds, whether it
  holds a listed one, and the deck its duty is on; each duty's deck; the deck
  each controller's pointer is on; what the players' file said
  (`Players.error`); what ⌘Z over the board last said (`MetaPlayers.heard`)
  and how many presses have said something (``heard_n``: a new press, a new
  number); each listed controller as the
  board draws it (`device`), by the roles the players hold; and the device list's state (`detected.DeviceSet`:
  its words, its roles and which are on here), None with no list.

**Verbs**, each a batch of its own, named by the player's number as its id:

- ``move_player`` (`MetaController.move_player`): the player to ``duty``
  (``on_air`` or ``off_air``).
- ``register`` (`MetaController.register`): the player holds ``role``.

A move is one step on the meta controller's stack, the one
`MetaController.move_player` or `register` pushes and labels, closed when it
lands (`undo.landed`). A move's result carries what the
board says of it: the decks it left and reached, what the player holds, the
players' file's error, whether ⌘Z would take it back (`undo.takes_back`), and
for a controller whether it reopened and the rows it answers.

The meta controller and the device registry are duck-typed."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from .. import devices, undo
from ..pads import models
from ..players import Duty
from ..pointer import deck_number
from .commands import Command
from .refusal import BAD_VALUE, NO_DEVICES, NO_PLAYERS, Refusal

VERBS = ("move_player", "register")
NO_META = "no players here: this engine has no meta controller"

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


def check(meta: Any, regs: Any, cmd: Command) -> Landing | Refusal:
    """`cmd`, one of `VERBS`, checked: its landing, or why not."""
    if meta is None:
        return Refusal(NO_PLAYERS, NO_META)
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
    role = cmd.args["role"]
    if not _known(meta, regs, role):
        return Refusal(NO_DEVICES, f"register {cmd.id}: no controller {role!r} is listed or held")
    return lambda: _registered(meta, regs, role, number)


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
